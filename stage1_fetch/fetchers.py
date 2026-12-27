import email.utils
import hashlib
import html
import logging
import os
import re
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta
from typing import Any

import requests
from tenacity import retry, stop_after_attempt, wait_exponential

LOGGER = logging.getLogger(__name__)
HEADERS = {"User-Agent": "HonestValueRadarBot/1.0 (+https://github.com)"}
FEED_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/rss+xml, application/xml, application/json, text/xml;q=0.9, */*;q=0.8",
}
HTML_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

DEFAULT_COURSE_FEEDS = (
    ("StudyBullet", "https://studybullet.com/feed/"),
    ("CouponScorpion", "https://couponscorpion.com/feed/"),
    ("CourseVania", "https://coursevania.com/feed/"),
)

DEFAULT_SOFTWARE_FEEDS = (
    ("Giveaway of the Day", "https://www.giveawayoftheday.com/feed/", False),
    ("SharewareOnSale", "https://sharewareonsale.com/feed", True),
    ("WinningPC", "https://winningpc.com/feed/", True),
)

UDEMY_URL_RE = re.compile(
    r"https?://(?:www\.)?udemy\.com/course/[a-zA-Z0-9_-]+/?(?:\?[^\s\"'<>\\]+)?",
    re.IGNORECASE,
)

NON_PERCENT_DISCOUNT_RE = re.compile(
    r"(?:[$€£¥₹₴₪zł]|(?<!\w)(?:eur|usd|gbp|pln|rub|try|jpy|mxn|brl|cad|aud|inr|ils|uah)(?!\w)"
    r"|(?<!\w)(?:minutes?|mins?|hours?|days?|months?|years?|gb|mb|points?|credits?|bonus|trials?)(?!\w))",
    re.IGNORECASE,
)

PERCENT_TOKEN_RE = re.compile(r"(\d{1,3})\s*%")

FLAT_AMOUNT_RE = re.compile(
    r"(?:([$€£])\s*(\d+(?:\.\d{1,2})?)|(\d+(?:\.\d{1,2})?)\s*(EUR|USD|GBP|€|\$|£))\s*(?:off|discount|voucher|code)?",
    re.IGNORECASE,
)

HYPHEN_FREE_RE = re.compile(
    r"\b(?:jailbreak|ad|ads|virus|risk|royalty|watermark|subscription|drm|hassle|sugar|gluten|error|hands|bug|spam|stress|worry|debt|tax|duty|toll|gluten|dairy|fat|smoke|maintenance|trouble|clutter|lag)-free\b",
    re.IGNORECASE,
)

PAID_SOFTWARE_RE = re.compile(
    r"(?:\b(?:[1-9]|[1-9]\d)\s*%\s*(?:off|discount)\b|\b\d{1,2}-discount\b|\bdiscount\b|\bdeal\b|\bsale\b|\bsave\s+\d+%)",
    re.IGNORECASE,
)


def _stable_id(prefix: str, unique_value: str) -> str:
    """Return a deterministic short ID unaffected by PYTHONHASHSEED."""
    digest = hashlib.sha256(unique_value.strip().encode("utf-8")).hexdigest()[:12]
    return f"{prefix}_{digest}"


def _parse_price(value: Any) -> float:
    if isinstance(value, (int, float)):
        return max(0.0, float(value))
    match = re.search(r"(\d+(?:\.\d+)?)", str(value or ""))
    return float(match.group(1)) if match else 0.0


def _parse_coupon_discount_percent(
    raw_discount: Any, title: str = "", description: str = ""
) -> int:
    """Extract a true percentage discount for coupons; never convert currency or units to %."""
    raw_str = str(raw_discount or "").strip()
    blob = f"{title} {description}".strip()

    if raw_str:
        # Explicit percentage in raw API discount field (e.g. "25%" or "Up to 40%")
        pct_match = PERCENT_TOKEN_RE.search(raw_str)
        if pct_match:
            val = int(pct_match.group(1))
            if 1 <= val <= 99:
                return val
            return 0
        # Reject currency or non-percentage units outright
        if NON_PERCENT_DISCOUNT_RE.search(raw_str):
            return 0

    # Check if the numeric raw value is actually a percentage confirmed by text
    if raw_str and re.fullmatch(r"\d+(?:\.\d+)?", raw_str):
        val = int(round(float(raw_str)))
        if val <= 0 or val >= 100:
            return 0
        # If title/desc explicitly uses this number as a flat currency or unit, it is NOT a %
        if re.search(
            rf"(?:[$€£]\s*{val}\b|\b{val}\s*(?:eur|usd|gbp|minutes?|mins?|free\s+(?:ai\s+)?minutes?|months?|days?|hours?)\b)",
            blob,
            re.IGNORECASE,
        ):
            return 0
        if re.search(rf"(?<!\w){val}\s*%|%\s*{val}(?!\w)", blob, re.IGNORECASE):
            return val
        # Bare numeric discount without confirmation in title: treat cautiously only if
        # title does NOT contain flat currency amounts or "free trial"/"bonus months"
        if FLAT_AMOUNT_RE.search(title) or re.search(
            r"\b(?:free\s+(?:trial|ai\s+minutes|minutes|mouse\s+pad|gift)|bonus\s+months?)\b",
            title,
            re.IGNORECASE,
        ):
            return 0
        return val

    # Fallback: parse explicit "%" in title/description
    for m in PERCENT_TOKEN_RE.finditer(blob):
        val = int(m.group(1))
        if 1 <= val <= 99:
            return val
    return 0


def _extract_coupon_discount_label(
    raw_discount: Any, title: str, description: str, discount_percent: int
) -> str:
    """Return an honest display label for coupons (e.g. '25% OFF', '€100 OFF', '50 Free AI Mins')."""
    if 5 <= discount_percent <= 99:
        return f"{discount_percent}% OFF"

    blob = f"{raw_discount or ''} {title} {description}".strip()
    # Handle "£7-£4" or "$20-$5" threshold-minus-discount format (discount is the second amount)
    thresh_match = re.search(
        r"([$€£])\s*\d+(?:\.\d{1,2})?\s*[-–—]\s*([$€£])?\s*(\d+(?:\.\d{1,2})?)",
        blob,
    )
    if thresh_match:
        sym = thresh_match.group(2) or thresh_match.group(1)
        amt = thresh_match.group(3)
        return f"{sym}{amt} OFF"

    mins_match = re.search(
        r"(\d+)\s+free\s+(ai\s+)?minutes?", blob, re.IGNORECASE
    )
    if mins_match:
        tag = "AI Mins" if mins_match.group(2) else "Mins"
        return f"{mins_match.group(1)} Free {tag}"

    bonus_match = re.search(r"\+?(\d+)\s+(?:bonus|free)\s+months?", blob, re.IGNORECASE)
    if bonus_match:
        return f"+{bonus_match.group(1)} Free Months"

    trial_match = re.search(r"(\d+)-day\s+free\s+trial", blob, re.IGNORECASE)
    if trial_match:
        return f"{trial_match.group(1)}-Day Free Trial"

    flat_source = str(raw_discount or "").strip()
    if flat_source and NON_PERCENT_DISCOUNT_RE.search(flat_source):
        m = FLAT_AMOUNT_RE.search(flat_source)
        if m:
            sym = m.group(1) or m.group(4) or ""
            num = m.group(2) or m.group(3) or ""
            sym_norm = {"EUR": "€", "USD": "$", "GBP": "£"}.get(sym.upper(), sym)
            if sym_norm and num:
                return f"{sym_norm}{num} OFF"

    m_title = FLAT_AMOUNT_RE.search(title)
    if m_title:
        prefix = title[max(0, m_title.start() - 18) : m_title.start()].lower()
        is_price_context = bool(
            re.search(
                r"\b(?:for|from|at|just|only|starts?\s+at|starting\s+at|price|pricing|cost|costs)\s*$",
                prefix,
            )
        )
        suffix = title[m_title.end() : m_title.end() + 14].lower()
        has_off_context = bool(re.match(r"^\s*(?:off|discount|cashback|back|save|rebate)\b", suffix))
        if not is_price_context or has_off_context:
            sym = m_title.group(1) or m_title.group(4) or ""
            num = m_title.group(2) or m_title.group(3) or ""
            sym_norm = {"EUR": "€", "USD": "$", "GBP": "£"}.get(sym.upper(), sym)
            if sym_norm and num:
                return f"{sym_norm}{num} OFF"

    return ""


def _is_genuine_software_giveaway(
    raw_title: str, link: str, categories: list[str], require_free_word: bool
) -> bool:
    """Reject paid software discounts misclassified as 100% free giveaways."""
    cleaned_title = HYPHEN_FREE_RE.sub(" ", raw_title)
    cleaned_blob = f"{cleaned_title} {' '.join(categories)} {link}".lower()

    if "udemy" in cleaned_blob or "ebook" in cleaned_blob:
        return False

    has_100_off = bool(
        re.search(r"\b100%\s*(?:off|discount|free)\b|\$0(?:\.00)?\b", cleaned_blob)
    )
    if PAID_SOFTWARE_RE.search(cleaned_title) and not has_100_off:
        return False
    if re.search(r"-(?:[1-9]|[1-9]\d)-discount\b", link.lower()) and not has_100_off:
        return False

    if not require_free_word:
        return True

    return bool(
        re.search(
            r"\b(?:100%\s*off|giveaway|freebie|free\s+(?:license|full\s+version|software|key|download)|\$0(?:\.00)?)\b",
            cleaned_title,
            re.IGNORECASE,
        )
    )


def _strip_html(text: Any) -> str:
    unescaped = html.unescape(str(text or ""))
    cleaned = re.sub(r"<[^>]+>", " ", unescaped)
    return " ".join(cleaned.split())


def _clean_promo_title(raw_title: str) -> str:
    title = _strip_html(raw_title)
    title = re.sub(
        r"^\s*(?:\[|\()?(?:100%\s*off|free|udemy\s*free|giveaway)(?:\]|\))?\s*[:\-–—|]*\s*",
        "",
        title,
        flags=re.I,
    )
    title = re.sub(
        r"\s*[\-–—|]\s*(?:free\s+udemy\s+course|100%\s*off\s+udemy.*|free\s+course.*)$",
        "",
        title,
        flags=re.I,
    )
    return title.strip(" -–—|:")


def _extract_udemy_from_blob(text: str) -> str:
    unquoted = urllib.parse.unquote(html.unescape(str(text or "")))
    matches = UDEMY_URL_RE.findall(unquoted)
    if not matches:
        return ""
    for m in matches:
        if "couponcode=" in m.lower():
            return m.rstrip(".,;)")
    return matches[0].rstrip(".,;)")


_META_TAG_RE = re.compile(r"<meta\s+[^>]+>", re.IGNORECASE)
_META_IMG_PROP_RE = re.compile(
    r"""(?:property|name)\s*=\s*["'](og:image|og:image:secure_url|twitter:image|twitter:image:src)["']""",
    re.IGNORECASE,
)
_META_CONTENT_RE = re.compile(r"""content\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
_UDEMY_CDN_IMG_RE = re.compile(
    r"""https?://img-[a-z0-9]+\.udemycdn\.com/course/(?:750x422|480x270|304x171|240x135)/[A-Za-z0-9_.\-%]+""",
    re.IGNORECASE,
)
_UDEMY_SLUG_RE = re.compile(
    r"https?://(?:www\.)?udemy\.com/course/([a-zA-Z0-9_-]+)",
    re.IGNORECASE,
)
_BAD_THUMB_TOKENS = (
    ".svg",
    ".ico",
    "gravatar",
    "avatar",
    "emoji",
    "1x1",
    "spacer",
    "pixel",
    "blank.gif",
    "site-logo",
    "favicon",
)


def _is_valid_course_thumb_url(url: str) -> bool:
    cleaned = str(url or "").strip()
    if not cleaned.startswith(("https://", "http://")):
        return False
    low = cleaned.lower().split("?", 1)[0]
    if any(tok in low for tok in _BAD_THUMB_TOKENS):
        return False
    return True


def _extract_course_image_from_html(raw_html: str, base_url: str = "") -> str:
    """Extract a high-quality course thumbnail from HTML (og:image, twitter:image, udemycdn, lazy img)."""
    if not raw_html:
        return ""
    snippet = raw_html[:180000]

    # 1. Open Graph / Twitter Card image metadata (highest reliability on CourseVania/CouponScorpion/Udemy)
    candidates: list[tuple[int, str]] = []
    for tag in _META_TAG_RE.findall(snippet):
        prop_m = _META_IMG_PROP_RE.search(tag)
        if not prop_m:
            continue
        cont_m = _META_CONTENT_RE.search(tag)
        if not cont_m:
            continue
        raw_url = html.unescape(cont_m.group(1).strip())
        if not raw_url or raw_url.startswith("data:"):
            continue
        abs_url = urllib.parse.urljoin(base_url, raw_url) if base_url else raw_url
        if not _is_valid_course_thumb_url(abs_url):
            continue
        prio = 0 if prop_m.group(1).lower().startswith("og:image") else 1
        candidates.append((prio, abs_url))
    if candidates:
        candidates.sort(key=lambda pair: pair[0])
        return candidates[0][1]

    # 2. Official Udemy CDN course image URL embedded anywhere in HTML
    cdn_m = _UDEMY_CDN_IMG_RE.search(urllib.parse.unquote(html.unescape(snippet)))
    if cdn_m and _is_valid_course_thumb_url(cdn_m.group(0)):
        return cdn_m.group(0)

    # 3. Lazy-loaded or standard <img> attributes (data-lazy-src, data-src, data-original, src, srcset)
    for attr in ("data-lazy-src", "data-src", "data-original", "src", "srcset"):
        for m in re.finditer(rf"""<img[^>]+{attr}=["']([^"']+)["']""", snippet, re.IGNORECASE):
            val = html.unescape(m.group(1).strip())
            if attr == "srcset":
                val = val.split(",", 1)[0].strip().split(" ", 1)[0].strip()
            if not val or val.startswith("data:"):
                continue
            abs_url = urllib.parse.urljoin(base_url, val) if base_url else val
            if _is_valid_course_thumb_url(abs_url):
                return abs_url

    return ""


def _fetch_udemy_api_thumbnail(udemy_url: str, timeout: int = 8) -> str:
    """Fetch official 480x270 course thumbnail from Udemy's public unauthenticated API."""
    m = _UDEMY_SLUG_RE.search(str(udemy_url or ""))
    if not m:
        return ""
    slug = m.group(1).strip()
    if not slug or slug.isdigit():
        return ""
    api_url = f"https://www.udemy.com/api-2.0/courses/{slug}/"
    try:
        resp = requests.get(
            api_url,
            params={"fields[course]": "image_480x270,image_240x135"},
            headers={"User-Agent": HTML_HEADERS["User-Agent"], "Accept": "application/json"},
            timeout=min(timeout, 6),
        )
        if resp.status_code != 200:
            return ""
        payload = resp.json()
        for key in ("image_480x270", "image_240x135"):
            cand = str(payload.get(key) or "").strip()
            if _is_valid_course_thumb_url(cand):
                return cand
    except Exception:
        return ""
    return ""


def _resolve_course_link_and_image(
    raw_url: str,
    timeout: int = 10,
    html_hint: str = "",
    existing_image: str = "",
) -> tuple[str, str]:
    """Resolve an intermediary course link to (direct_udemy_url, thumbnail_url) in minimal HTTP calls."""
    url = str(raw_url or "").strip()
    image = existing_image if _is_valid_course_thumb_url(existing_image) else ""

    direct_url = _extract_udemy_from_blob(url) if url else ""
    if not direct_url and html_hint:
        direct_url = _extract_udemy_from_blob(html_hint)
    if not image and html_hint:
        image = _extract_course_image_from_html(html_hint, base_url=url)

    # Fetch intermediary page if we still need either the direct Udemy URL OR the thumbnail image
    if url.startswith(("https://", "http://")) and (not direct_url or not image):
        if "udemy.com/course/" not in url.lower():
            try:
                resp = requests.get(
                    url, headers=HTML_HEADERS, timeout=min(timeout, 10), allow_redirects=True
                )
                page_url = str(resp.url or url)
                page_html = resp.text or ""
                if not direct_url:
                    direct_url = _extract_udemy_from_blob(page_url) or _extract_udemy_from_blob(page_html)
                if not image:
                    image = _extract_course_image_from_html(page_html, base_url=page_url)
            except Exception:
                pass

    # Fallback 1: official Udemy public API v2.0 (returns clean img-c.udemycdn.com 480x270 URL)
    if not image and direct_url:
        image = _fetch_udemy_api_thumbnail(direct_url, timeout=timeout)

    # Fallback 2: og:image / twitter:image from the direct Udemy course page
    if not image and direct_url and direct_url.startswith(("https://", "http://")):
        try:
            resp = requests.get(
                direct_url, headers=HTML_HEADERS, timeout=min(timeout, 8), allow_redirects=True
            )
            image = _extract_course_image_from_html(resp.text or "", base_url=str(resp.url or direct_url))
        except Exception:
            pass

    return direct_url, image


def _extract_direct_udemy_url(
    raw_url: str, timeout: int = 10, html_hint: str = ""
) -> str:
    """Resolve an intermediary course link to a direct udemy.com/course/ URL."""
    url = str(raw_url or "").strip()
    if url:
        direct_url = _extract_udemy_from_blob(url)
        if direct_url:
            return direct_url

    if html_hint:
        direct_hint = _extract_udemy_from_blob(html_hint)
        if direct_hint:
            return direct_hint

    if not url.startswith(("https://", "http://")):
        return ""

    try:
        resp = requests.get(
            url, headers=HTML_HEADERS, timeout=min(timeout, 10), allow_redirects=True
        )
        direct_final = _extract_udemy_from_blob(str(resp.url or ""))
        if direct_final:
            return direct_final
        return _extract_udemy_from_blob(resp.text or "")
    except Exception:
        return ""


def _parse_rss_date(raw_date: str | None) -> datetime | None:
    if not raw_date:
        return None
    cleaned = raw_date.strip()
    try:
        dt = email.utils.parsedate_to_datetime(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
    except Exception:
        pass
    try:
        dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
    except ValueError:
        return None


def _extract_rss_image(item_el: ET.Element, raw_html: str, base_url: str = "") -> str:
    for child in item_el:
        tag = child.tag.split("}")[-1].lower()
        if tag in {"content", "thumbnail"}:
            url = html.unescape((child.attrib.get("url") or "").strip())
            if _is_valid_course_thumb_url(url):
                return url
        if tag == "enclosure":
            url = html.unescape((child.attrib.get("url") or "").strip())
            mime = (child.attrib.get("type") or "").lower()
            if _is_valid_course_thumb_url(url) and (
                not mime or mime.startswith("image/")
            ):
                return url
    return _extract_course_image_from_html(raw_html, base_url=base_url)


def _parse_rss_items(xml_text: str) -> list[dict[str, Any]]:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    nodes = [
        el
        for el in root.iter()
        if el.tag.split("}")[-1].lower() in {"item", "entry"}
    ]
    entries: list[dict[str, Any]] = []
    for item_el in nodes:
        title = ""
        link = ""
        pub_date = ""
        desc_raw = ""
        encoded_raw = ""
        categories: list[str] = []
        for child in item_el:
            tag = child.tag.split("}")[-1].lower()
            txt = (child.text or "").strip()
            if tag == "title" and not title:
                title = txt
            elif tag == "link" and not link:
                href = (child.attrib.get("href") or "").strip()
                link = txt or href
            elif tag in {"pubdate", "published", "updated"} and not pub_date:
                pub_date = txt
            elif tag in {"description", "summary"} and not desc_raw:
                desc_raw = txt
            elif tag in {"encoded", "content"} and not encoded_raw:
                encoded_raw = txt
            elif tag == "category":
                cat_txt = txt or (child.attrib.get("term") or "").strip()
                if cat_txt:
                    categories.append(_strip_html(cat_txt))
        html_blob = f"{encoded_raw} {desc_raw}"
        entries.append(
            {
                "title": title,
                "link": link,
                "pub_dt": _parse_rss_date(pub_date),
                "description": _strip_html(desc_raw or encoded_raw),
                "html_blob": html_blob,
                "image": _extract_rss_image(item_el, html_blob, base_url=link),
                "categories": categories,
            }
        )
    return entries


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=8),
    reraise=True,
)
def _http_get(
    url: str,
    timeout: int,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> Any:
    req_headers = dict(HEADERS)
    if headers:
        req_headers.update(headers)
    response = requests.get(
        url, params=params, headers=req_headers, timeout=timeout
    )
    response.raise_for_status()
    return response.json()


def fetch_gamerpower(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    if not cfg.get("enabled"):
        return []
    try:
        payload = _http_get(
            cfg["endpoint"],
            timeout=int(cfg.get("timeout_seconds", 15)),
        )
        if not isinstance(payload, list):
            return []
        max_items = int(cfg.get("max_items", 40))
        results: list[dict[str, Any]] = []
        for item in payload:
            if item.get("status", "Active") != "Active":
                continue
            url = item.get("open_giveaway_url") or item.get("giveaway_url")
            if not url:
                continue
            results.append(
                {
                    "id": f"gp_{item.get('id', '')}",
                    "source": "gamerpower",
                    "category": "freebie",
                    "title": item.get("title", ""),
                    "store": item.get("platforms", "Official Store"),
                    "url": url,
                    "image": item.get("thumbnail") or item.get("image") or "",
                    "original_price": _parse_price(item.get("worth")),
                    "sale_price": 0.0,
                    "discount_percent": 100,
                    "coupon_code": "",
                    "end_date": item.get("end_date"),
                    "description": item.get("description", ""),
                    "rating": None,
                }
            )
            if len(results) >= max_items:
                break
        LOGGER.info("GamerPower fetched %d active freebies.", len(results))
        return results
    except Exception as exc:
        LOGGER.warning("GamerPower fetch skipped due to error: %s", exc)
        return []


def fetch_cheapshark(
    cfg: dict[str, Any], store_map: dict[str, str]
) -> list[dict[str, Any]]:
    if not cfg.get("enabled"):
        return []
    try:
        payload = _http_get(
            cfg["endpoint"],
            timeout=int(cfg.get("timeout_seconds", 15)),
            params=cfg.get("params", {}),
        )
        if not isinstance(payload, list):
            return []
        results: list[dict[str, Any]] = []
        for item in payload:
            store_id = str(item.get("storeID", ""))
            if store_id not in store_map:
                continue
            deal_id = item.get("dealID")
            if not deal_id:
                continue
            raw_score = str(item.get("metacriticScore", ""))
            rating = int(raw_score) if raw_score.isdigit() else None
            if rating == 0:
                rating = None
            savings = int(round(_parse_price(item.get("savings"))))
            results.append(
                {
                    "id": f"cs_{deal_id[:16]}",
                    "source": "cheapshark",
                    "category": "deal",
                    "title": item.get("title", ""),
                    "store": store_map[store_id],
                    "url": f"https://www.cheapshark.com/redirect?dealID={deal_id}",
                    "image": item.get("thumb") or "",
                    "original_price": _parse_price(item.get("normalPrice")),
                    "sale_price": _parse_price(item.get("salePrice")),
                    "discount_percent": min(100, max(0, savings)),
                    "coupon_code": "",
                    "end_date": None,
                    "description": (
                        f"Verified PC game price drop on {store_map[store_id]}."
                    ),
                    "rating": rating,
                    "topic": "Games",
                    "extra_meta": "PC · Official Key",
                }
            )
        LOGGER.info("CheapShark fetched %d trusted deals.", len(results))
        return results
    except Exception as exc:
        LOGGER.warning("CheapShark fetch skipped due to error: %s", exc)
        return []


def fetch_admitad(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    if not cfg.get("enabled"):
        return []
    client_id = os.getenv(
        cfg.get("env_client_id", "ADMITAD_CLIENT_ID"), ""
    ).strip()
    secret = os.getenv(
        cfg.get("env_client_secret", "ADMITAD_CLIENT_SECRET"), ""
    ).strip()
    website_id = os.getenv(
        cfg.get("env_website_id", "ADMITAD_WEBSITE_ID"), ""
    ).strip()
    if not (client_id and secret and website_id):
        LOGGER.info("Admitad credentials not set yet; skipping.")
        return []
    timeout = int(cfg.get("timeout_seconds", 20))
    try:
        token_resp = requests.post(
            cfg["token_url"],
            auth=(client_id, secret),
            data={
                "grant_type": "client_credentials",
                "client_id": client_id,
                "scope": "coupons_for_website",
            },
            headers=HEADERS,
            timeout=timeout,
        )
        token_resp.raise_for_status()
        token = token_resp.json().get("access_token")
        if not token:
            return []
        endpoint = cfg["coupons_endpoint"].format(website_id=website_id)
        max_items = int(cfg.get("max_items", 150))
        page_limit = min(max_items, 100)
        items: list[dict[str, Any]] = []
        offset = 0
        while len(items) < max_items:
            payload = _http_get(
                endpoint,
                timeout=timeout,
                params={"limit": page_limit, "offset": offset},
                headers={"Authorization": f"Bearer {token}"},
            )
            batch = payload.get("results", []) if isinstance(payload, dict) else []
            if not batch:
                break
            items.extend(batch)
            if len(batch) < page_limit:
                break
            offset += page_limit
        items = items[:max_items]
        results: list[dict[str, Any]] = []
        for item in items:
            url = item.get("goto_link")
            if not _is_direct_campaign_url(url):
                continue
            campaign = item.get("campaign") or {}
            store_name = campaign.get("name", "Global Store")
            coupon_img = item.get("image") or campaign.get("image") or ""
            title = str(item.get("name", "") or "")
            desc = str(item.get("description", "") or "")
            raw_disc = item.get("discount")
            disc_pct = _parse_coupon_discount_percent(raw_disc, title, desc)
            disc_label = _extract_coupon_discount_label(
                raw_disc, title, desc, disc_pct
            )
            results.append(
                {
                    "id": f"adm_{item.get('id', '')}",
                    "source": "admitad",
                    "category": "coupon",
                    "title": title,
                    "store": store_name,
                    "url": url,
                    "image": coupon_img,
                    "original_price": 0.0,
                    "sale_price": 0.0,
                    "discount_percent": disc_pct,
                    "discount_label": disc_label,
                    "coupon_code": item.get("promocode") or "",
                    "end_date": item.get("date_end"),
                    "description": desc,
                    "rating": None,
                }
            )
        LOGGER.info("Admitad fetched %d coupons.", len(results))
        return results
    except Exception as exc:
        LOGGER.warning("Admitad fetch skipped due to error: %s", exc)
        return []


def _fetch_realdiscount_courses(
    max_items: int, timeout: int
) -> list[dict[str, Any]]:
    url = "https://www.real.discount/api-web/all-courses/"
    params = {
        "store": "Udemy",
        "page": 1,
        "per_page": max(max_items * 2, 40),
        "orderby": "date",
        "free": 1,
        "language": "English",
    }
    try:
        resp = requests.get(
            url, params=params, headers=FEED_HEADERS, timeout=timeout
        )
        resp.raise_for_status()
        payload = resp.json()
        raw_list = (
            payload.get("results", [])
            if isinstance(payload, dict)
            else (payload if isinstance(payload, list) else [])
        )
        results: list[dict[str, Any]] = []
        for idx, item in enumerate(raw_list):
            if item.get("expired"):
                continue
            sale_price = _parse_price(item.get("sale_price"))
            if sale_price > 0.01:
                continue
            lang = str(item.get("language") or "English").strip()
            if lang and "english" not in lang.lower():
                continue
            raw_link = str(
                item.get("udemy_url")
                or item.get("coupon_url")
                or item.get("url")
                or ""
            ).strip()
            if raw_link.startswith("/"):
                raw_link = f"https://www.real.discount{raw_link}"
            raw_img = str(item.get("image") or "").strip()
            direct_link, course_img = _resolve_course_link_and_image(
                raw_link, timeout=timeout, existing_image=raw_img
            )
            if not direct_link:
                continue
            title = _clean_promo_title(str(item.get("name") or ""))
            if len(title) < 4:
                continue
            orig_price = _parse_price(item.get("price"))
            raw_rating = _parse_price(item.get("rating"))
            rating_100 = (
                min(100, int(round(raw_rating * 20)))
                if 0.5 <= raw_rating <= 5.0
                else None
            )
            hours = _parse_price(item.get("duration") or item.get("lectures"))
            meta_parts: list[str] = []
            if 0.5 <= raw_rating <= 5.0:
                meta_parts.append(f"★ {raw_rating:.1f}")
            if hours > 0:
                meta_parts.append(f"{hours:g}h")
            meta_parts.append("English")
            topic = str(
                item.get("category") or item.get("subcategory") or ""
            ).strip()
            desc = _strip_html(
                item.get("shoer_description")
                or item.get("short_description")
                or item.get("description")
                or f"Limited-time 100% free Udemy course ({topic or 'Online Learning'})."
            )
            course_id = str(item.get("id") or item.get("slug") or idx)[:48]
            results.append(
                {
                    "id": f"rd_{course_id}",
                    "source": "realdiscount",
                    "category": "course",
                    "title": title,
                    "store": "Udemy",
                    "url": direct_link,
                    "image": course_img,
                    "original_price": orig_price if orig_price > 0 else 19.99,
                    "sale_price": 0.0,
                    "discount_percent": 100,
                    "coupon_code": "",
                    "end_date": None,
                    "description": desc,
                    "rating": rating_100,
                    "topic": topic,
                    "extra_meta": " · ".join(meta_parts),
                }
            )
            if len(results) >= max_items:
                break
        LOGGER.info(
            "Real.Discount fetched %d/%d direct Udemy free courses.",
            len(results),
            len(raw_list),
        )
        return results
    except Exception as exc:
        LOGGER.warning("Real.Discount fetch skipped: %s", exc)
        return []


def fetch_free_courses(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    if cfg.get("enabled") is False:
        return []
    max_items = int(cfg.get("max_items", 30))
    timeout = int(cfg.get("timeout_seconds", 12))
    cutoff = datetime.now(UTC) - timedelta(hours=96)

    results = _fetch_realdiscount_courses(max_items, timeout)
    seen_titles = {r["title"].lower() for r in results}

    if len(results) < max_items:
        for feed_name, feed_url in DEFAULT_COURSE_FEEDS:
            if len(results) >= max_items:
                break
            try:
                resp = requests.get(
                    feed_url, headers=FEED_HEADERS, timeout=timeout
                )
                resp.raise_for_status()
                entries = _parse_rss_items(resp.text)
                added = 0
                fallback_added = 0
                for entry in entries:
                    if len(results) >= max_items:
                        break
                    pub_dt = entry["pub_dt"]
                    if pub_dt and pub_dt < cutoff:
                        continue
                    raw_title = _strip_html(entry["title"])
                    title = _clean_promo_title(raw_title)
                    if len(title) < 5 or title.lower() in seen_titles:
                        continue
                    html_hint = str(entry.get("html_blob") or "")
                    direct_link, course_img = _resolve_course_link_and_image(
                        entry["link"],
                        timeout=timeout,
                        html_hint=html_hint,
                        existing_image=entry["image"],
                    )
                    is_direct = bool(direct_link)
                    course_url = direct_link
                    if not course_url:
                        cand_link = str(entry.get("link") or "").strip()
                        title_low = f"{raw_title} {' '.join(entry['categories'])}".lower()
                        if cand_link.startswith(("https://", "http://")) and any(
                            k in title_low
                            for k in ("udemy", "free", "100%", "course", "coupon")
                        ):
                            course_url = cand_link
                        else:
                            continue
                    cats = entry["categories"]
                    topic = cats[0] if cats else ""
                    end_iso = (
                        (pub_dt + timedelta(hours=96)).strftime(
                            "%Y-%m-%dT%H:%M:%SZ"
                        )
                        if pub_dt
                        else None
                    )
                    seen_titles.add(title.lower())
                    results.append(
                        {
                            "id": _stable_id(
                                f"crs_{feed_name.lower()[:4]}", course_url
                            ),
                            "source": feed_name.lower(),
                            "category": "course",
                            "title": title,
                            "store": "Udemy",
                            "url": course_url,
                            "image": course_img,
                            "original_price": 19.99,
                            "sale_price": 0.0,
                            "discount_percent": 100,
                            "coupon_code": "",
                            "end_date": end_iso,
                            "description": entry["description"]
                            or "100% free limited-time Udemy course coupon.",
                            "rating": None,
                            "topic": topic,
                            "extra_meta": (
                                "Direct Udemy Coupon · English"
                                if is_direct
                                else f"Official Course Coupon · {feed_name}"
                            ),
                        }
                    )
                    added += 1
                    if not is_direct:
                        fallback_added += 1
                LOGGER.info(
                    "Course RSS %s (%d entries) added %d courses (%d via feed page fallback).",
                    feed_name,
                    len(entries),
                    added,
                    fallback_added,
                )
            except Exception as exc:
                LOGGER.warning("Course RSS %s skipped: %s", feed_name, exc)

    return results


def fetch_software_giveaways(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    if cfg.get("enabled") is False:
        return []
    max_items = int(cfg.get("max_items", 24))
    timeout = int(cfg.get("timeout_seconds", 12))
    cutoff = datetime.now(UTC) - timedelta(hours=72)

    results: list[dict[str, Any]] = []
    seen_titles: set[str] = set()

    for feed_name, feed_url, require_free_word in DEFAULT_SOFTWARE_FEEDS:
        if len(results) >= max_items:
            break
        try:
            resp = requests.get(feed_url, headers=FEED_HEADERS, timeout=timeout)
            resp.raise_for_status()
            entries = _parse_rss_items(resp.text)
            added = 0
            for entry in entries:
                if len(results) >= max_items:
                    break
                pub_dt = entry["pub_dt"]
                if pub_dt and pub_dt < cutoff:
                    continue
                raw_title = _strip_html(entry["title"])
                link = entry["link"]
                if not link.startswith(("https://", "http://")):
                    continue
                if not _is_genuine_software_giveaway(
                    raw_title, link, entry["categories"], require_free_word
                ):
                    continue
                low_blob = f"{raw_title} {' '.join(entry['categories'])}".lower()
                title = _clean_promo_title(raw_title)
                if len(title) < 4 or title.lower() in seen_titles:
                    continue
                price_match = re.search(
                    r"\$(\d+(?:\.\d{1,2})?)",
                    f"{raw_title} {entry['description']}",
                )
                orig_val = float(price_match.group(1)) if price_match else 0.0
                if orig_val > 500:
                    orig_val = 0.0
                platform = "Windows / Mac"
                if "android" in low_blob:
                    platform = "Android"
                elif "ios" in low_blob or "iphone" in low_blob:
                    platform = "iOS"
                elif "mac" in low_blob and "win" not in low_blob:
                    platform = "macOS"
                elif "win" in low_blob:
                    platform = "Windows"

                end_iso = (
                    (pub_dt + timedelta(hours=72)).strftime(
                        "%Y-%m-%dT%H:%M:%SZ"
                    )
                    if pub_dt
                    else None
                )
                seen_titles.add(title.lower())
                results.append(
                    {
                        "id": _stable_id(
                            f"sw_{feed_name.lower()[:4]}", link
                        ),
                        "source": feed_name.lower().replace(" ", ""),
                        "category": "software",
                        "title": title,
                        "store": feed_name,
                        "url": link,
                        "image": entry["image"],
                        "original_price": orig_val,
                        "sale_price": 0.0,
                        "discount_percent": 100,
                        "coupon_code": "",
                        "end_date": end_iso,
                        "description": entry["description"]
                        or f"Official 100% free software license giveaway via {feed_name}.",
                        "rating": None,
                        "topic": entry["categories"][0]
                        if entry["categories"]
                        else "",
                        "extra_meta": f"Free License · {platform}",
                    }
                )
                added += 1
            LOGGER.info(
                "Software RSS %s added %d giveaways.", feed_name, added
            )
        except Exception as exc:
            LOGGER.warning("Software RSS %s skipped: %s", feed_name, exc)

    return results


BLOCKED_AFFILIATE_URL_PATTERNS = (
    "smartlink",
    "smart-link",
    "content-locker",
    "content_locker",
    "file-locker",
    "linkvertise",
    "adf.ly",
    "bit.ly",
    "tinyurl.com",
    "clck.ru",
    "shorturl.at",
    "/locker/",
)

DISALLOWED_CAMPAIGN_TEXT_RE = re.compile(
    r"\b("
    r"adult|nsfw|porn|hentai|dating|hookup|escort|webcam|erotica|onlyfans|"
    r"casino|gambling|betting|poker|slots|roulette|blackjack|"
    r"sweepstakes?|content\s+locker|survey\s+wall|file\s+locker|link\s+locker|"
    r"smart\s*link|binary\s+option|forex\s+signal|crypto\s+signal"
    r")\b",
    re.IGNORECASE,
)


def _is_direct_campaign_url(url: Any) -> bool:
    """Reject empty, non-HTTP, smartlink, locker, or shortened redirect URLs."""
    u = str(url or "").strip()
    if not u.startswith(("https://", "http://")):
        return False
    low = u.lower()
    return not any(pat in low for pat in BLOCKED_AFFILIATE_URL_PATTERNS)


def _normalize_api_rating(raw_rating: Any) -> int | None:
    """Normalize an officially supplied 0-5 or 0-100 rating; return None if absent/invalid."""
    if raw_rating is None or str(raw_rating).strip() == "":
        return None
    val = _parse_price(raw_rating)
    if val <= 0:
        return None
    if val <= 5.0:
        return min(100, int(round(val * 20)))
    if val <= 100.0:
        return int(round(val))
    return None


def _is_open_campaign(item: dict[str, Any], open_only: bool = True) -> bool:
    """Keep active/open campaigns; reject pending/closed/disabled or approval-gated offers."""
    status = str(item.get("status") or item.get("state") or "active").strip().lower()
    if status in {"inactive", "paused", "closed", "rejected", "disabled", "expired", "archived"}:
        return False
    if not open_only:
        return True
    if status in {"pending", "awaiting_approval", "approval_required", "private"}:
        return False
    if item.get("requires_approval") is True or item.get("approval_required") is True:
        return False
    access = str(item.get("access_type") or item.get("join_type") or "").strip().lower()
    if access in {"approval", "manual", "private", "restricted"}:
        return False
    return True


def _map_generic_affiliate_item(
    item: dict[str, Any],
    source_name: str,
    prefix: str,
    open_only: bool = True,
) -> dict[str, Any] | None:
    """Normalize a campaign/offer dict from MyLead, TakeDeals, Indoleads, or future networks."""
    if not isinstance(item, dict) or not _is_open_campaign(item, open_only=open_only):
        return None
    url = str(
        item.get("tracking_url")
        or item.get("goto_link")
        or item.get("affiliate_url")
        or item.get("offer_url")
        or item.get("link")
        or item.get("url")
        or ""
    ).strip()
    if not _is_direct_campaign_url(url):
        return None

    title = _strip_html(item.get("name") or item.get("title") or "")
    desc = _strip_html(item.get("description") or item.get("short_description") or "")
    cat_blob = " ".join(
        str(item.get(k) or "")
        for k in ("category", "categories", "vertical", "type", "tags")
    )
    if not title or DISALLOWED_CAMPAIGN_TEXT_RE.search(f"{title} {desc} {cat_blob}"):
        return None

    store = _strip_html(
        item.get("brand")
        or item.get("merchant")
        or item.get("program_name")
        or item.get("store")
        or (item.get("campaign") or {}).get("name")
        or source_name.title()
    )
    raw_id = str(item.get("id") or item.get("campaign_id") or "")
    item_id = f"{prefix}_{raw_id}" if raw_id else _stable_id(prefix, f"{source_name}:{url}")
    raw_disc = item.get("discount") or item.get("discount_label") or ""
    disc_pct = _parse_coupon_discount_percent(raw_disc, title, desc)
    disc_label = _extract_coupon_discount_label(raw_disc, title, desc, disc_pct)
    orig_price = _parse_price(item.get("original_price") or item.get("price"))
    sale_price = _parse_price(item.get("sale_price"))
    cat_low = cat_blob.lower()
    if any(k in cat_low for k in ("software", "saas", "vpn", "ai", "cloud", "hosting", "tool")):
        category = "software" if not (item.get("promocode") or item.get("coupon_code")) else "coupon"
    else:
        category = "coupon"

    return {
        "id": item_id,
        "source": source_name,
        "category": category,
        "title": title,
        "store": store,
        "url": url,
        "image": str(item.get("image") or item.get("logo") or item.get("thumbnail") or "").strip(),
        "original_price": orig_price,
        "sale_price": sale_price,
        "discount_percent": disc_pct,
        "discount_label": disc_label,
        "coupon_code": str(item.get("promocode") or item.get("coupon_code") or item.get("code") or "").strip(),
        "end_date": item.get("end_date") or item.get("date_end") or item.get("expires_at"),
        "description": desc,
        "rating": _normalize_api_rating(item.get("rating")),
    }


def _extract_payload_rows(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [r for r in payload if isinstance(r, dict)]
    if isinstance(payload, dict):
        for key in ("results", "data", "campaigns", "offers", "items"):
            val = payload.get(key)
            if isinstance(val, list):
                return [r for r in val if isinstance(r, dict)]
    return []


def fetch_mylead(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Fetch open/active direct campaigns from MyLead when MYLEAD_API_KEY is configured."""
    if not cfg.get("enabled"):
        return []
    api_key = os.getenv(cfg.get("env_api_key", "MYLEAD_API_KEY"), "").strip()
    if not api_key:
        LOGGER.info("MyLead MYLEAD_API_KEY not set yet; skipping cleanly.")
        return []
    endpoint = str(
        os.getenv("MYLEAD_API_URL", "").strip()
        or cfg.get("endpoint")
        or "https://api.mylead.global/api/external/v1/campaigns"
    ).strip()
    timeout = int(cfg.get("timeout_seconds", 20))
    max_items = int(cfg.get("max_items", 100))
    open_only = bool(cfg.get("open_only", True))
    try:
        payload = _http_get(
            endpoint,
            timeout=timeout,
            params={"limit": min(max_items, 100)},
            headers={"Authorization": f"Bearer {api_key}"},
        )
        results: list[dict[str, Any]] = []
        for row in _extract_payload_rows(payload)[:max_items]:
            mapped = _map_generic_affiliate_item(row, "mylead", "ml", open_only=open_only)
            if mapped:
                results.append(mapped)
        LOGGER.info("MyLead fetched %d clean open campaigns.", len(results))
        return results
    except Exception as exc:
        LOGGER.warning("MyLead fetch skipped due to error: %s", exc)
        return []


def fetch_generic_affiliate_network(
    cfg: dict[str, Any],
    default_source: str,
    prefix: str,
) -> list[dict[str, Any]]:
    """Reusable adapter for TakeDeals, Indoleads, or any future network added via GitHub Secrets."""
    if not cfg.get("enabled"):
        LOGGER.info("%s adapter disabled (%s); skipping.", default_source, cfg.get("status", "standby"))
        return []
    api_key = os.getenv(cfg.get("env_api_key", ""), "").strip()
    endpoint = (
        os.getenv(cfg.get("env_endpoint", ""), "").strip()
        or str(cfg.get("endpoint") or "").strip()
    )
    if not (api_key and endpoint):
        LOGGER.info("%s credentials/endpoint not configured; skipping cleanly.", default_source)
        return []
    timeout = int(cfg.get("timeout_seconds", 20))
    max_items = int(cfg.get("max_items", 100))
    open_only = bool(cfg.get("open_only", True))
    source_name = str(cfg.get("source_name") or default_source).strip().lower()
    try:
        payload = _http_get(
            endpoint,
            timeout=timeout,
            headers={"Authorization": f"Bearer {api_key}"},
        )
        results: list[dict[str, Any]] = []
        for row in _extract_payload_rows(payload)[:max_items]:
            mapped = _map_generic_affiliate_item(row, source_name, prefix, open_only=open_only)
            if mapped:
                results.append(mapped)
        LOGGER.info("%s fetched %d clean direct campaigns.", source_name, len(results))
        return results
    except Exception as exc:
        LOGGER.warning("%s fetch skipped due to error: %s", source_name, exc)
        return []


def fetch_takedeals(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Adapter stub for TakeDeals (pending approval). Safe no-op until enabled + secrets set."""
    return fetch_generic_affiliate_network(cfg, "takedeals", "td")


def fetch_indoleads(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Adapter stub for Indoleads (optional/backup). Safe no-op until enabled + secrets set."""
    return fetch_generic_affiliate_network(cfg, "indoleads", "il")


def fetch_custom_affiliate(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Future-ready generic affiliate adapter driven purely by GitHub Secrets."""
    return fetch_generic_affiliate_network(cfg, "custom_affiliate", "ca")


AFFILIATE_ADAPTER_REGISTRY: dict[str, Any] = {
    "admitad": fetch_admitad,
    "mylead": fetch_mylead,
    "takedeals": fetch_takedeals,
    "indoleads": fetch_indoleads,
    "custom_affiliate": fetch_custom_affiliate,
}


def fetch_all_sources(
    apis_cfg: dict[str, Any], rules_cfg: dict[str, Any]
) -> list[dict[str, Any]]:
    apis = apis_cfg.get("apis", {})
    store_map = rules_cfg.get("trusted_cheapshark_stores", {})
    collected: list[dict[str, Any]] = []
    collected.extend(fetch_gamerpower(apis.get("gamerpower", {})))
    collected.extend(fetch_cheapshark(apis.get("cheapshark", {}), store_map))
    for net_key, adapter in AFFILIATE_ADAPTER_REGISTRY.items():
        net_cfg = apis.get(net_key, {})
        if not net_cfg:
            continue
        collected.extend(adapter(net_cfg))
    collected.extend(fetch_free_courses(apis.get("courses", {})))
    collected.extend(
        fetch_software_giveaways(apis.get("software_giveaways", {}))
    )
    return collected
