import email.utils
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

DEFAULT_COURSE_FEEDS = (
    ("CourseVania", "https://coursevania.com/feed/"),
    ("CouponScorpion", "https://couponscorpion.com/feed/"),
    ("StudyBullet", "https://studybullet.com/feed/"),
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


def _parse_price(value: Any) -> float:
    if isinstance(value, (int, float)):
        return max(0.0, float(value))
    match = re.search(r"(\d+(?:\.\d+)?)", str(value or ""))
    return float(match.group(1)) if match else 0.0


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


def _extract_direct_udemy_url(raw_url: str, timeout: int = 10) -> str:
    """Resolve an intermediary course link to a direct udemy.com/course/ URL."""
    url = str(raw_url or "").strip()
    if not url:
        return ""
    unquoted = urllib.parse.unquote(html.unescape(url))
    direct = UDEMY_URL_RE.search(unquoted)
    if direct:
        return direct.group(0).rstrip(".,;)")

    if not url.startswith(("https://", "http://")):
        return ""

    try:
        resp = requests.get(
            url, headers=FEED_HEADERS, timeout=min(timeout, 10), allow_redirects=True
        )
        final_url = urllib.parse.unquote(str(resp.url or ""))
        direct_final = UDEMY_URL_RE.search(final_url)
        if direct_final:
            return direct_final.group(0).rstrip(".,;)")

        body = urllib.parse.unquote(html.unescape(resp.text or ""))
        matches = UDEMY_URL_RE.findall(body)
        if not matches:
            return ""
        # Prefer links that explicitly include a couponCode parameter
        for m in matches:
            if "couponcode=" in m.lower():
                return m.rstrip(".,;)")
        return matches[0].rstrip(".,;)")
    except Exception:
        return ""


def _parse_rss_date(raw_date: str | None) -> datetime | None:
    if not raw_date:
        return None
    try:
        dt = email.utils.parsedate_to_datetime(raw_date.strip())
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
    except Exception:
        return None


def _extract_rss_image(item_el: ET.Element, raw_html: str) -> str:
    for child in item_el:
        tag = child.tag.split("}")[-1].lower()
        if tag in {"content", "thumbnail"}:
            url = (child.attrib.get("url") or "").strip()
            if url.startswith(("https://", "http://")):
                return html.unescape(url)
        if tag == "enclosure":
            url = (child.attrib.get("url") or "").strip()
            mime = (child.attrib.get("type") or "").lower()
            if url.startswith(("https://", "http://")) and (
                not mime or mime.startswith("image/")
            ):
                return html.unescape(url)
    img_match = re.search(
        r'<img[^>]+src=["\'](https?://[^"\']+)["\']', raw_html, re.I
    )
    if img_match:
        return html.unescape(img_match.group(1).strip())
    return ""


def _parse_rss_items(xml_text: str) -> list[dict[str, Any]]:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    entries: list[dict[str, Any]] = []
    for item_el in root.findall(".//item"):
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
                link = txt
            elif tag in {"pubdate", "published", "updated"} and not pub_date:
                pub_date = txt
            elif tag == "description" and not desc_raw:
                desc_raw = txt
            elif tag == "encoded" and not encoded_raw:
                encoded_raw = txt
            elif tag == "category" and txt:
                categories.append(_strip_html(txt))
        html_blob = f"{encoded_raw} {desc_raw}"
        entries.append(
            {
                "title": title,
                "link": link,
                "pub_dt": _parse_rss_date(pub_date),
                "description": _strip_html(desc_raw or encoded_raw),
                "image": _extract_rss_image(item_el, html_blob),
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
        payload = _http_get(
            endpoint,
            timeout=timeout,
            params={"limit": int(cfg.get("max_items", 150)), "offset": 0},
            headers={"Authorization": f"Bearer {token}"},
        )
        items = payload.get("results", []) if isinstance(payload, dict) else []
        results: list[dict[str, Any]] = []
        for item in items:
            url = item.get("goto_link")
            if not url:
                continue
            campaign = item.get("campaign") or {}
            store_name = campaign.get("name", "Global Store")
            coupon_img = item.get("image") or campaign.get("image") or ""
            results.append(
                {
                    "id": f"adm_{item.get('id', '')}",
                    "source": "admitad",
                    "category": "coupon",
                    "title": item.get("name", ""),
                    "store": store_name,
                    "url": url,
                    "image": coupon_img,
                    "original_price": 0.0,
                    "sale_price": 0.0,
                    "discount_percent": int(
                        round(_parse_price(item.get("discount")))
                    ),
                    "coupon_code": item.get("promocode") or "",
                    "end_date": item.get("date_end"),
                    "description": item.get("description", ""),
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
            raw_link = str(item.get("url") or "").strip()
            if raw_link.startswith("/"):
                raw_link = f"https://www.real.discount{raw_link}"
            direct_link = _extract_direct_udemy_url(raw_link, timeout=timeout)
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
                    "image": str(item.get("image") or "").strip(),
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
        LOGGER.info("Real.Discount fetched %d direct Udemy free courses.", len(results))
        return results
    except Exception as exc:
        LOGGER.warning("Real.Discount fetch skipped: %s", exc)
        return []


def fetch_free_courses(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    if cfg.get("enabled") is False:
        return []
    max_items = int(cfg.get("max_items", 30))
    timeout = int(cfg.get("timeout_seconds", 12))
    cutoff = datetime.now(UTC) - timedelta(hours=48)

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
                for idx, entry in enumerate(entries):
                    if len(results) >= max_items:
                        break
                    pub_dt = entry["pub_dt"]
                    if pub_dt and pub_dt < cutoff:
                        continue
                    title = _clean_promo_title(entry["title"])
                    if len(title) < 5 or title.lower() in seen_titles:
                        continue
                    direct_link = _extract_direct_udemy_url(
                        entry["link"], timeout=timeout
                    )
                    if not direct_link:
                        continue
                    cats = entry["categories"]
                    topic = cats[0] if cats else ""
                    end_iso = (
                        (pub_dt + timedelta(hours=48)).strftime(
                            "%Y-%m-%dT%H:%M:%SZ"
                        )
                        if pub_dt
                        else None
                    )
                    seen_titles.add(title.lower())
                    results.append(
                        {
                            "id": f"crs_{feed_name.lower()[:4]}_{idx}_{abs(hash(direct_link)) % 100000}",
                            "source": feed_name.lower(),
                            "category": "course",
                            "title": title,
                            "store": "Udemy",
                            "url": direct_link,
                            "image": entry["image"],
                            "original_price": 19.99,
                            "sale_price": 0.0,
                            "discount_percent": 100,
                            "coupon_code": "",
                            "end_date": end_iso,
                            "description": entry["description"]
                            or "100% free limited-time Udemy course coupon.",
                            "rating": None,
                            "topic": topic,
                            "extra_meta": "Direct Udemy Coupon · English",
                        }
                    )
                    added += 1
                LOGGER.info(
                    "Course RSS %s added %d direct Udemy courses.", feed_name, added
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
            for idx, entry in enumerate(entries):
                if len(results) >= max_items:
                    break
                pub_dt = entry["pub_dt"]
                if pub_dt and pub_dt < cutoff:
                    continue
                raw_title = _strip_html(entry["title"])
                low_blob = f"{raw_title} {' '.join(entry['categories'])}".lower()
                if "udemy" in low_blob or "ebook" in low_blob:
                    continue
                if require_free_word and not any(
                    k in low_blob
                    for k in ("free", "giveaway", "100% off", "license", "$0")
                ):
                    continue
                title = _clean_promo_title(raw_title)
                if len(title) < 4 or title.lower() in seen_titles:
                    continue
                link = entry["link"]
                if not link.startswith(("https://", "http://")):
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
                        "id": f"sw_{feed_name.lower()[:4]}_{idx}_{abs(hash(link)) % 100000}",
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


def fetch_all_sources(
    apis_cfg: dict[str, Any], rules_cfg: dict[str, Any]
) -> list[dict[str, Any]]:
    apis = apis_cfg.get("apis", {})
    store_map = rules_cfg.get("trusted_cheapshark_stores", {})
    collected: list[dict[str, Any]] = []
    collected.extend(fetch_gamerpower(apis.get("gamerpower", {})))
    collected.extend(fetch_cheapshark(apis.get("cheapshark", {}), store_map))
    collected.extend(fetch_admitad(apis.get("admitad", {})))
    collected.extend(fetch_free_courses(apis.get("courses", {})))
    collected.extend(
        fetch_software_giveaways(apis.get("software_giveaways", {}))
    )
    return collected
