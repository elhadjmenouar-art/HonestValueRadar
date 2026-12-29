import hashlib
import html
import json
import logging
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
LOGGER = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
VERIFIED_FILE = DATA_DIR / "verified_data.json"
STATE_FILE = DATA_DIR / "social_state.json"
HISTORY_FILE = DATA_DIR / "social_history.json"  # Legacy migration source only

SITE_BASE_URL = "https://honestvalueradar.com"
PINTEREST_RSS_URL = f"{SITE_BASE_URL}/pinterest-feed.xml"
PINTEREST_BOARD_FEEDS: dict[str, dict[str, str]] = {
    "coupons": {
        "board": "Verified Coupons & Deals",
        "filename": "pinterest-coupons.xml",
        "url": f"{SITE_BASE_URL}/pinterest-coupons.xml",
    },
    "ai": {
        "board": "AI & SaaS Deals",
        "filename": "pinterest-ai.xml",
        "url": f"{SITE_BASE_URL}/pinterest-ai.xml",
    },
    "games": {
        "board": "Free PC & Mobile Games",
        "filename": "pinterest-games.xml",
        "url": f"{SITE_BASE_URL}/pinterest-games.xml",
    },
    "courses": {
        "board": "100% Free Online Courses",
        "filename": "pinterest-courses.xml",
        "url": f"{SITE_BASE_URL}/pinterest-courses.xml",
    },
}
BUFFER_API_URL = "https://api.buffer.com"
NO_CODE_VALUES = {"", "NOT REQUIRED", "NONE", "N/A", "NO CODE", "AUTO", "-"}

# Free-tier safe daily limits tuned for 6h cadence (4 runs/day)
DAILY_LIMITS = {
    "telegram": 12,
    "x": 6,
}

# Per-run caps (Telegram direct API is free/unlimited; Buffer X protects the 10-slot free queue)
PER_RUN_LIMITS = {
    "telegram": 3,
    "x": 2,
}

# Peak UTC posting slots for X (all strictly inside 13:00-22:00 UTC for Buffer free tier)
SCHEDULE_SLOTS_UTC: dict[str, tuple[tuple[int, int], ...]] = {
    "x": ((13, 30), (17, 30), (21, 0)),
}
MIN_SCHEDULE_LEAD_MINUTES = 15

# Anti-duplicate memory window (strictly prevent re-spamming within 30 days)
NEVER_REPEAT_DAYS = 30
STATE_RETENTION_DAYS = 60
EVERGREEN_DAYS = NEVER_REPEAT_DAYS
CATEGORY_ROTATION = ("coupon", "software", "freebie", "course", "deal")

TOP_CONVERTING_BRANDS = (
    "invideo",
    "capcut",
    "aliexpress",
    "redmagic",
    "hyperhost",
    "turbovpn",
    "nordvpn",
    "hostinger",
    "retouch4me",
    "wondershare",
    "homestyler",
)

RAW_AFFILIATE_DOMAINS = (
    "bednari.com",
    "rzekl.com",
    "yyczo.com",
    "admitad.com",
    "alitems.com",
    "fas.st",
    "epn.bz",
    "gdeslon",
    "ad.admitad",
    "sl.alitems",
)

_PROMO_JUNK_BRACKET_RE = re.compile(
    r"\[[^\]]*(?:selected|best\s+coupons?|hot\s+deal|promo|verified|exclusive|sale|discount|limited)[^\]]*\]",
    re.IGNORECASE,
)

_NON_ENGLISH_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pat, re.IGNORECASE)
    for pat in (
        r"[\u0400-\u04FF]",  # Cyrillic
        r"[\u3040-\u30FF\u4E00-\u9FFF\uAC00-\uD7AF]",  # CJK / Hangul
        r"[\u0590-\u05FF\u0600-\u06FF\u0370-\u03FF\u0E00-\u0E7F\u0900-\u097F]",  # Hebrew/Arabic/Greek/Thai/Devanagari
        r"[\u0102\u0103\u0110\u0111\u0128\u0129\u0168\u0169\u01A0\u01A1\u01AF\u01B0\u1EA0-\u1EF9]",  # Vietnamese diacritics
        r"[¡¿]",
        r"\b(?:kh[oó]a\s+h[oọ]c|h[oọ]c\s+ti[eế]ng|ti[eế]ng\s+anh|mi[eễ]n\s+ph[ií]|l[aậ]p\s+tr[iì]nh|d[aà]nh\s+cho)\b",
        r"\b(?:belajar\s+bahasa|bahasa\s+inggris|kursus|pelatihan|melalui|dialog\s+nyata)\b",
        r"\b(?:super\s+ofertas|descuentos?|mejores\s+marcas|env[ií]o\s+gratis|cupones?|c[oó]digo\s+promocional|curso\s+de|aprende\s+a)\b",
        r"\b(?:do\s+brasil|para\s+o\s+brasil|frete\s+gr[aá]tis|desconto|cupom|guia\s+pr[aá]tico|boas\s+pr[aá]ticas)\b",
        r"\b(?:codes?\s+promo|r[eé]duction|livraison\s+gratuite|remise)\b",
        r"\b(?:gutschein|rabatt(?:code)?|versandkostenfrei|projektleiter|intelligenz)\b",
        r"\b(?:sconto|spedizione\s+gratuita|codice\s+sconto)\b",
        r"\b(?:indirim(?:ler|leri|li)?|promosyon(?:\s+kodu)?|[uü]cretsiz|f[iı]rsat(?:lar)?|kupon(?:lar|u)?)\b",
    )
)


def _is_non_english_item(item: dict[str, Any], extra_text: str = "") -> bool:
    """Return True when title, description, or formatted copy contains non-English script or promo phrases."""
    blob = " ".join(
        [
            str(item.get("title") or ""),
            str(item.get("description") or ""),
            extra_text,
        ]
    )
    if not blob.strip():
        return False
    return any(pat.search(blob) for pat in _NON_ENGLISH_PATTERNS)

CATEGORY_STYLE: dict[str, dict[str, str]] = {
    "freebie": {
        "badge": "🎮 FREE GAME",
        "x_hook": "🎮 Free right now:",
        "btn": "🎁 Claim Free Offer ↗",
        "tag": "#FreeGames",
        "board": "Free PC & Mobile Games",
    },
    "course": {
        "badge": "🎓 100% FREE COURSE",
        "x_hook": "🎓 Free course:",
        "btn": "🎓 Enroll Free Now ↗",
        "tag": "#FreeCourses",
        "board": "100% Free Online Courses",
    },
    "coupon": {
        "badge": "🎟 VERIFIED COUPON",
        "x_hook": "🎟 Verified code:",
        "btn": "🎟 Reveal Promo Code ↗",
        "tag": "#VerifiedCoupons",
        "board": "Verified Coupons & Deals",
    },
    "software": {
        "badge": "💻 SOFTWARE DEAL",
        "x_hook": "💻 AI & SaaS deal:",
        "btn": "💻 Grab Software Deal ↗",
        "tag": "#SoftwareDeals",
        "board": "AI & SaaS Deals",
    },
    "deal": {
        "badge": "🔥 HOT DEAL",
        "x_hook": "🔥 Price drop:",
        "btn": "⚡ View Verified Deal ↗",
        "tag": "#TechDeals",
        "board": "Verified Coupons & Deals",
    },
    "compare": {
        "badge": "⚖️ COMPARISON GUIDE",
        "x_hook": "⚖️ Honest comparison:",
        "btn": "⚖️ Compare & Save ↗",
        "tag": "#ToolComparison",
        "board": "AI & SaaS Deals",
    },
}

_HOOK_POOL: dict[str, tuple[str, ...]] = {
    "coupon": (
        "Verified discount just checked:",
        "Don't check out full price — try this:",
        "Working promo spotted:",
    ),
    "software": (
        "Smart creator/SaaS saving:",
        "Cut your software bill today:",
        "Verified license drop:",
    ),
    "freebie": (
        "Claim it free while the window is open:",
        "$0.00 giveaway verified active:",
        "Grab this paid game for free:",
    ),
    "course": (
        "Learn a new skill for $0.00:",
        "100% off course coupon live:",
        "Free enrollment window open:",
    ),
    "deal": (
        "Big verified price drop:",
        "Rare discount spotted:",
        "Price just fell sharply:",
    ),
    "compare": (
        "Compare before you subscribe:",
        "Side-by-side breakdown + live codes:",
        "Which tool actually fits your budget?",
    ),
}

_CTA_POOL: dict[str, tuple[str, ...]] = {
    "coupon": (
        "Copy the code & check terms before paying",
        "Reveal the working code inside",
        "Open the store hub for live verified codes",
    ),
    "software": (
        "Lock in this partner discount today",
        "Check full license & offer terms",
        "Grab this verified software deal before reset",
    ),
    "freebie": (
        "Claim your official $0.00 copy before it ends",
        "Add it to your library while still free",
        "Don't miss this limited-time giveaway",
    ),
    "course": (
        "Enroll free before the coupon cap fills up",
        "Save this direct free course link",
        "Claim 100% off enrollment now",
    ),
    "deal": (
        "See the verified price drop & save",
        "Check historical-low pricing inside",
        "Grab the deal before the price resets",
    ),
    "compare": (
        "Read the verdict & grab live codes",
        "See features side-by-side before paying",
        "Pick the right option and save",
    ),
}

COMPARE_GUIDES: tuple[tuple[tuple[str, ...], str, str], ...] = (
    (("invideo", "capcut"), "invideo-vs-capcut", "InVideo vs CapCut"),
    (("turbovpn", "turbo vpn", "nordvpn"), "turbovpn-vs-nordvpn", "TurboVPN vs NordVPN"),
    (("hostinger", "hyperhost"), "hostinger-vs-hyperhost", "Hostinger vs HyperHost"),
    (("wondershare", "filmora", "retouch4me"), "best-ai-video-tools-deals", "Best AI Video Tools"),
)

_GQL_TYPE_CACHE: dict[str, dict[str, Any] | None] = {}
_WORKING_ASSET_INDEX: int | None = None


def _load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        LOGGER.warning("Failed to read %s: %s", path.name, exc)
        return default


def _save_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".tmp")
    tmp_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    tmp_path.replace(path)


def _http_post_json(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str] | None = None,
    timeout: int = 25,
) -> dict[str, Any]:
    req_headers = {"Content-Type": "application/json"}
    if headers:
        req_headers.update(headers)
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=req_headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code}: {err_body[:350]}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Network error: {exc.reason}") from exc


def _slug(raw_id: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "-", raw_id).strip("-").lower()


def _url_exists(url: str, timeout: int = 6) -> bool:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "HonestValueRadar/1.0"},
        method="HEAD",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return 200 <= getattr(resp, "status", 200) < 300
    except (urllib.error.URLError, TimeoutError, ValueError):
        return False


def _has_real_code(code: Any) -> bool:
    return str(code or "").strip().upper() not in NO_CODE_VALUES


def _valid_image_url(item: dict[str, Any]) -> str:
    img = str(item.get("image") or "").strip()
    if not img.startswith(("https://", "http://")):
        return ""
    if img.startswith("http://cdn.admitad.com/"):
        img = "https://" + img[len("http://"):]
    if "steamstatic.com" in img or "akamaihd.net" in img:
        img = re.sub(r"/capsule_(?:sm_120|184x69|231x87)\.jpg", "/header.jpg", img)
    if "udemycdn.com/course/" in img:
        img = re.sub(r"/(?:125_H|240x135|304x171)/", "/480x270/", img)
    return img


def _best_social_image_url(item: dict[str, Any], platform: str = "telegram") -> str:
    """Select the highest-quality image URL for Telegram or X/Buffer posts.

    For coupons (where Admitad often supplies only tiny store logos), prefer the
    generated v3 branded social card hosted at /pins/<slug>.jpg when available.
    For games, courses, deals, and software, prefer the upgraded real thumbnail.
    """
    cat = str(item.get("category") or "").strip().lower()
    raw_img = _valid_image_url(item)
    slug = _slug(str(item.get("id") or "").strip())
    pin_url = f"{SITE_BASE_URL}/pins/{slug}.jpg" if slug else ""

    if cat == "coupon" and pin_url:
        if _url_exists(pin_url):
            return pin_url
        return raw_img
    if raw_img:
        return raw_img
    if pin_url and _url_exists(pin_url):
        return pin_url
    return ""


def _pinterest_image_url(item: dict[str, Any]) -> str:
    item_id = str(item.get("id") or "").strip()
    slug = _slug(item_id)
    if slug:
        pin_url = f"{SITE_BASE_URL}/pins/{slug}.jpg"
        if _url_exists(pin_url):
            return pin_url
    return _valid_image_url(item)


def _normalize_store(raw_store: Any) -> str:
    cleaned = re.sub(
        r"\s+(?:Many\s+GEOs?|WW|Global|US|UK|EU)$",
        "",
        str(raw_store or "").strip(),
        flags=re.IGNORECASE,
    )
    return cleaned or "Official Store"


def _brand_slug(raw_store: Any) -> str:
    norm = _normalize_store(raw_store)
    cleaned = re.sub(r"[^a-z0-9]+", "-", norm.lower()).strip("-")
    return cleaned or "store"


def _add_utm(url: str, source: str, medium: str = "social", campaign: str = "daily_pipeline") -> str:
    if not source or not url:
        return url
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return url
    if parsed.path.startswith("/go/"):
        return url
    params = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
    params = [(k, v) for k, v in params if not k.lower().startswith("utm_")]
    params.extend(
        [
            ("utm_source", source),
            ("utm_medium", medium),
            ("utm_campaign", campaign),
        ]
    )
    return urllib.parse.urlunparse(parsed._replace(query=urllib.parse.urlencode(params)))


def _offer_url(item: dict[str, Any], utm_source: str = "") -> str:
    item_id = str(item.get("id") or "").strip()
    slug = _slug(item_id)
    base = f"{SITE_BASE_URL}/offers/{slug}/"
    if utm_source:
        campaign = "daily_pipeline" if utm_source in {"telegram", "x"} else "deals_feed"
        return _add_utm(base, utm_source, "social", campaign)
    return base


def _destination_url(item: dict[str, Any], platform: str) -> str:
    """Route social links to permanent Evergreen Hubs so older posts never hit expired offer URLs."""
    cat = str(item.get("category") or "").strip().lower()
    if platform in {"pinterest", "x", "telegram"}:
        if cat == "coupon":
            bslug = _brand_slug(item.get("store", ""))
            campaign = "daily_pipeline" if platform in {"telegram", "x"} else "store_hubs"
            return _add_utm(f"{SITE_BASE_URL}/stores/{bslug}/", platform, "social", campaign)
        hub_map = {
            "freebie": "/freebies/",
            "course": "/courses/",
            "deal": "/deals/",
            "software": "/ai-saas/",
        }
        if cat in hub_map:
            campaign = "daily_pipeline" if platform in {"telegram", "x"} else f"{cat}_hub"
            return _add_utm(f"{SITE_BASE_URL}{hub_map[cat]}", platform, "social", campaign)
    return _offer_url(item, utm_source=platform)


def _compare_guide_for(item: dict[str, Any], utm_source: str = "telegram") -> tuple[str, str] | None:
    """Return (label, utm_url) for a matching evergreen /compare/ guide, or None."""
    blob = f"{item.get('store', '')} {item.get('title', '')}".lower()
    for keywords, slug, label in COMPARE_GUIDES:
        if any(kw in blob for kw in keywords):
            url = f"{SITE_BASE_URL}/compare/{slug}/"
            if utm_source:
                campaign = "daily_pipeline" if utm_source in {"telegram", "x"} else "compare_guide"
                url = _add_utm(url, utm_source, "social", campaign)
            return (label, url)
    return None


def _parse_date(date_str: Any) -> datetime | None:
    cleaned = str(date_str or "").strip()
    if not cleaned or cleaned.upper() in {"N/A", "NONE"}:
        return None
    iso_str = cleaned.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(iso_str)
    except ValueError:
        parsed = None
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                parsed = datetime.strptime(cleaned, fmt).replace(tzinfo=UTC)
                break
            except ValueError:
                continue
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


def _is_expired(date_str: Any) -> bool:
    parsed = _parse_date(date_str)
    return parsed is not None and parsed < datetime.now(UTC)


def _format_expiry(date_str: Any) -> str:
    parsed = _parse_date(date_str)
    if parsed is None or parsed < datetime.now(UTC):
        return ""
    return parsed.strftime("Ends %b %d")


def _count_recent_posts(platform_history: dict[str, str], hours: int = 24) -> int:
    cutoff = datetime.now(UTC) - timedelta(hours=hours)
    count = 0
    for ts_str in platform_history.values():
        ts = _parse_date(ts_str)
        if ts is not None and ts >= cutoff:
            count += 1
    return count


def _prune_past_slots(slots: list[str]) -> list[str]:
    now = datetime.now(UTC)
    valid: list[tuple[datetime, str]] = []
    seen: set[str] = set()
    for raw in slots:
        ts = _parse_date(raw)
        if ts is None or ts <= now:
            continue
        canonical = ts.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        if canonical not in seen:
            seen.add(canonical)
            valid.append((ts, canonical))
    valid.sort(key=lambda pair: pair[0])
    return [pair[1] for pair in valid]


def _next_available_slot(platform: str, used_slots: list[str]) -> str:
    now = datetime.now(UTC)
    earliest = now + timedelta(minutes=MIN_SCHEDULE_LEAD_MINUTES)
    used_dts = [dt for dt in (_parse_date(s) for s in used_slots) if dt is not None]
    slots = sorted(SCHEDULE_SLOTS_UTC.get(platform, ((14, 0),)))

    for day_offset in range(0, 14):
        day_date = (now + timedelta(days=day_offset)).date()
        for hour, minute in slots:
            candidate = datetime(
                day_date.year,
                day_date.month,
                day_date.day,
                hour,
                minute,
                tzinfo=UTC,
            )
            if candidate < earliest:
                continue
            if any(abs((candidate - existing).total_seconds()) < 1800 for existing in used_dts):
                continue
            return candidate.strftime("%Y-%m-%dT%H:%M:%S.000Z")

    fallback = (now + timedelta(hours=2)).replace(second=0, microsecond=0)
    return fallback.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _get_rotated_categories(
    items: list[dict[str, Any]],
    platform_history: dict[str, str],
    last_cat_override: str = "",
) -> list[str]:
    id_to_cat = {
        str(i.get("id") or "").strip(): str(i.get("category") or "").strip()
        for i in items
    }
    latest_ts: datetime | None = None
    latest_cat = last_cat_override.strip()
    if not latest_cat:
        for item_id, ts_str in platform_history.items():
            ts = _parse_date(ts_str)
            if ts is not None and (latest_ts is None or ts > latest_ts):
                cat = id_to_cat.get(item_id, "")
                if cat:
                    latest_ts = ts
                    latest_cat = cat

    base = list(CATEGORY_ROTATION)
    if latest_cat in base:
        start = (base.index(latest_cat) + 1) % len(base)
        return base[start:] + base[:start]
    return base


def _pick_round_robin(
    buckets: dict[str, list[dict[str, Any]]],
    order: list[str],
    needed: int,
) -> list[dict[str, Any]]:
    if needed <= 0:
        return []
    full_order = list(order)
    for cat in buckets:
        if cat not in full_order:
            full_order.append(cat)

    picked: list[dict[str, Any]] = []
    while len(picked) < needed:
        progressed = False
        for cat in full_order:
            cat_items = buckets.get(cat)
            if cat_items:
                picked.append(cat_items.pop(0))
                progressed = True
                if len(picked) >= needed:
                    break
        if not progressed:
            break
    return picked


def _pick_variant(pool: tuple[str, ...], seed_key: str) -> str:
    idx = hashlib.sha256(seed_key.encode("utf-8")).digest()[0] % len(pool)
    return pool[idx]


def _sanitize_title(
    raw_title: Any,
    code: str = "",
    store: str = "",
    disc: int = 0,
    cat: str = "coupon",
    sale_price: float = 0.0,
) -> str:
    """Strip feed junk brackets, trailing asterisks, duplicate codes, and misleading 100% OFF tags."""
    cleaned = " ".join(str(raw_title or "").split())
    cleaned = _PROMO_JUNK_BRACKET_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\[([^\]]{1,24})\]", r"\1", cleaned)
    cleaned = re.sub(r"(?i)\bcoupon\s+codes?\s*:\s*[^:\n]{1,40}?\s+discount\s*:\s*", "", cleaned)
    cleaned = re.sub(r"(?i)\b(?:promo\s+)?codes?\s*:\s*", "", cleaned)
    if cat == "coupon" and sale_price >= 0.0:
        cleaned = re.sub(r"(?i)\b100%\s*(?:off|discount)\b", "Special Discount", cleaned)
    if code and _has_real_code(code):
        pat = re.compile(rf"(?i)(?:[\-–—:|/,\s]*)\b{re.escape(code.strip())}\b(?:[\-–—:|/,\s]*)")
        cleaned = pat.sub(" ", cleaned)
    cleaned = cleaned.replace("*", "")
    cleaned = re.sub(r"\s*[:\-–—|]+\s*[:\-–—|]+\s*", ": ", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" :-–—|/,.")
    if len(cleaned) < 4 and store:
        return f"{disc}% OFF verified offer at {store}" if disc > 0 else f"Verified offer at {store}"
    return cleaned


def _score_item(item: dict[str, Any]) -> float:
    """Value scoring brain: rank offers by expected conversion value and urgency."""
    cat = str(item.get("category") or "deal").strip().lower()
    disc = _safe_int(item.get("discount_percent"))
    orig = _safe_float(item.get("original_price"))
    sale = _safe_float(item.get("sale_price"))
    rating = _safe_float(item.get("rating"))
    store_low = _normalize_store(item.get("store", "")).lower()
    has_code = cat == "coupon" and _has_real_code(item.get("coupon_code"))
    score = 0.0

    if cat == "compare":
        score += 65.0
    elif cat == "coupon":
        score += 55.0 if has_code else 35.0
        if disc >= 10:
            score += min(40.0, disc * 0.7)
        elif disc > 0:
            score -= 18.0
        elif item.get("discount_label"):
            score += 22.0
        if any(b in store_low for b in TOP_CONVERTING_BRANDS):
            score += 18.0
    elif cat == "software":
        score += 48.0 if sale == 0.0 else 42.0
        score += min(20.0, orig * 0.4)
    elif cat == "freebie":
        score += 42.0 + min(20.0, orig * 0.5)
    elif cat == "course":
        score += 38.0 + (8.0 if rating >= 4.2 or rating >= 84 else 0.0)
    else:
        score += 30.0 + min(30.0, disc * 0.4)
        if item.get("is_historical_low"):
            score += 12.0

    if rating > 0:
        norm_5 = rating if rating <= 5.0 else rating / 20.0
        score += min(6.0, norm_5)

    exp_dt = _parse_date(item.get("end_date"))
    if exp_dt is not None:
        hours_left = (exp_dt - datetime.now(UTC)).total_seconds() / 3600.0
        if 1 <= hours_left <= 72:
            score += 10.0

    return round(score, 2)


def _x_weighted_len(text: str) -> int:
    """Compute X display character length counting URLs as 23 chars (t.co) while checking safety."""
    url_re = re.compile(r"https?://\S+")
    urls = url_re.findall(text)
    stripped = url_re.sub("", text)
    return len(stripped) + len(urls) * 23


def _validate_before_publish(
    platform: str,
    dest_url: str,
    text: str,
    item: dict[str, Any],
) -> tuple[bool, str]:
    """Pre-publish quality guard: English-only, valid site URL, zero raw affiliate leaks, and length caps."""
    if _is_non_english_item(item, text):
        return False, "Non-English title or copy blocked"
    if not dest_url or not dest_url.startswith(f"{SITE_BASE_URL}/"):
        return False, f"Invalid destination URL: {dest_url!r}"
    low_blob = f"{dest_url} {text}".lower()
    for bad_dom in RAW_AFFILIATE_DOMAINS:
        if bad_dom in low_blob:
            return False, f"Raw affiliate domain leak detected ({bad_dom})"
    raw_src_url = str(item.get("url") or "").strip()
    if (
        str(item.get("source") or "").lower() == "admitad"
        and raw_src_url.startswith("http")
        and raw_src_url.split("?", 1)[0].lower() in low_blob
    ):
        return False, "Raw Admitad URL leak detected"
    if platform == "x":
        if _x_weighted_len(text) > 280 or len(text) > 360:
            return False, f"X post exceeds length guard (weighted={_x_weighted_len(text)})"
    return True, "ok"


def _load_social_state(
    state_file: Path = STATE_FILE,
    legacy_file: Path = HISTORY_FILE,
) -> dict[str, Any]:
    """Load anti-duplicate social state, seamlessly migrating legacy social_history.json."""
    default_state: dict[str, Any] = {
        "telegram": {},
        "x": {},
        "last_categories": {},
        "scheduled_slots": {},
        "updated_at": "",
    }
    if state_file.exists():
        loaded = _load_json(state_file, default=default_state)
        if isinstance(loaded, dict):
            loaded.setdefault("telegram", {})
            loaded.setdefault("x", {})
            loaded.setdefault("last_categories", {})
            loaded.setdefault("scheduled_slots", {})
            return loaded

    if legacy_file.exists():
        legacy = _load_json(legacy_file, default={})
        if isinstance(legacy, dict):
            LOGGER.info("Migrating anti-duplicate state from %s to %s.", legacy_file.name, state_file.name)
            return {
                "telegram": dict(legacy.get("telegram") or {}),
                "x": dict(legacy.get("x") or {}),
                "last_categories": dict(legacy.get("last_categories") or {}),
                "scheduled_slots": {"x": list((legacy.get("scheduled_slots") or {}).get("x") or [])},
                "updated_at": "",
            }
    return default_state


def _prune_social_state(state: dict[str, Any]) -> None:
    cutoff = datetime.now(UTC) - timedelta(days=STATE_RETENTION_DAYS)
    for ch in ("telegram", "x"):
        ch_map = state.get(ch)
        if not isinstance(ch_map, dict):
            state[ch] = {}
            continue
        state[ch] = {
            k: v
            for k, v in ch_map.items()
            if (ts := _parse_date(v)) is None or ts >= cutoff
        }
    state["updated_at"] = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _select_items(
    items: list[dict[str, Any]],
    platform_history: dict[str, str],
    limit: int,
    require_image: bool = False,
    last_cat_override: str = "",
) -> list[dict[str, Any]]:
    if limit <= 0:
        return []

    fresh_by_cat: dict[str, list[dict[str, Any]]] = {}
    seen_keys: set[tuple[str, str, str]] = set()
    repeat_cutoff = datetime.now(UTC) - timedelta(days=NEVER_REPEAT_DAYS)

    for item in items:
        item_id = str(item.get("id") or "").strip()
        if not item_id or _is_expired(item.get("end_date")):
            continue
        if _is_non_english_item(item):
            continue
        if require_image and not _valid_image_url(item):
            continue
        last_posted = platform_history.get(item_id)
        if last_posted:
            ts = _parse_date(last_posted)
            if ts is None or ts > repeat_cutoff:
                continue
        cat = str(item.get("category") or "deal").strip().lower()
        norm_title = re.sub(r"[^a-z0-9]+", " ", str(item.get("title") or "").lower()).strip()
        norm_store = _brand_slug(item.get("store", ""))
        dedup_key = (cat, norm_title, norm_store)
        if norm_title and dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)
        fresh_by_cat.setdefault(cat, []).append(item)

    # Sort every category bucket strictly by value score descending
    for bucket in fresh_by_cat.values():
        bucket.sort(key=_score_item, reverse=True)

    order = _get_rotated_categories(
        items, platform_history, last_cat_override=last_cat_override
    )
    return _pick_round_robin(fresh_by_cat, order, limit)


def _style_for(item: dict[str, Any]) -> dict[str, str]:
    cat = str(item.get("category") or "deal").strip().lower()
    return CATEGORY_STYLE.get(cat, CATEGORY_STYLE["deal"])


def _safe_float(value: Any) -> float:
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _safe_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _format_rating(item: dict[str, Any]) -> str:
    val = _safe_float(item.get("rating"))
    if val <= 0:
        return ""
    if val <= 5.0:
        return f"★ {val:.1f}/5"
    if val <= 100.0:
        return f"★ {val / 20.0:.1f}/5"
    return ""


def _format_price_plain(item: dict[str, Any]) -> str:
    label = str(item.get("discount_label") or "").strip()
    if item.get("category") == "coupon" and label:
        return label
    sale = _safe_float(item.get("sale_price"))
    orig = _safe_float(item.get("original_price"))
    disc = _safe_int(item.get("discount_percent"))
    if sale == 0.0 and item.get("category") != "coupon":
        if orig > 0:
            return f"100% FREE (was ${orig:.2f})"
        return "100% FREE"
    if orig > sale:
        return f"${sale:.2f} (was ${orig:.2f} | -{disc}%)"
    if disc > 0:
        return f"Save {disc}%"
    return "Verified Deal"


def _format_price_html(item: dict[str, Any]) -> str:
    label = str(item.get("discount_label") or "").strip()
    if item.get("category") == "coupon" and label:
        return f"<b>{html.escape(label)}</b>"
    sale = _safe_float(item.get("sale_price"))
    orig = _safe_float(item.get("original_price"))
    disc = _safe_int(item.get("discount_percent"))
    if sale == 0.0 and item.get("category") != "coupon":
        if orig > 0:
            return f"<s>${orig:.2f}</s> ➔ <b>100% FREE</b>"
        return "<b>100% FREE</b>"
    if orig > sale:
        return f"<s>${orig:.2f}</s> ➔ <b>${sale:.2f}</b> (-{disc}%)"
    if disc > 0:
        return f"<b>Save {disc}%</b>"
    return "<b>Verified Deal</b>"


def _clean_hashtag(raw: str) -> str:
    tokens = re.findall(r"[A-Za-z0-9]+", raw)
    if not tokens:
        return ""
    joined = "".join(t[:1].upper() + t[1:] for t in tokens[:2])
    if len(joined) < 2 or len(joined) > 22:
        return ""
    return f"#{joined}"


def _build_hashtags(item: dict[str, Any], max_tags: int = 3) -> str:
    style = _style_for(item)
    tags: list[str] = [style["tag"]]
    seen = {style["tag"].lower()}

    store_raw = str(item.get("store") or "")
    topic_raw = str(item.get("topic") or "")
    candidates: list[str] = []

    store_lower = store_raw.lower()
    if "epic" in store_lower:
        candidates.append("EpicGames")
    if "steam" in store_lower:
        candidates.append("Steam")
    if "android" in store_lower or "ios" in store_lower:
        candidates.append("MobileGames")
    if "udemy" in store_lower:
        candidates.append("Udemy")
    if topic_raw:
        candidates.append(topic_raw)
    if store_raw:
        first_part = store_raw.split(",")[0].strip()
        candidates.append(first_part)

    for cand in candidates:
        if len(tags) >= max_tags:
            break
        tag = _clean_hashtag(cand)
        if tag and tag.lower() not in seen:
            tags.append(tag)
            seen.add(tag.lower())
    return " ".join(tags)


def _build_telegram_caption(item: dict[str, Any]) -> str:
    style = _style_for(item)
    cat = str(item.get("category") or "deal").strip().lower()
    store_clean = _normalize_store(item.get("store") or "")
    code_raw = str(item.get("coupon_code") or "").strip()
    disc = _safe_int(item.get("discount_percent"))
    sale = _safe_float(item.get("sale_price"))
    seed = str(item.get("id") or f"{store_clean}:{item.get('title', '')}")

    title = _sanitize_title(
        item.get("title", ""),
        code=code_raw if cat == "coupon" else "",
        store=store_clean,
        disc=disc,
        cat=cat,
        sale_price=sale,
    )[:150]
    hook = _pick_variant(_HOOK_POOL.get(cat, _HOOK_POOL["deal"]), f"tg_h:{seed}")
    cta_line = _pick_variant(_CTA_POOL.get(cat, _CTA_POOL["deal"]), f"tg_c:{seed}")
    price_html = _format_price_html(item)
    rating_txt = _format_rating(item)
    desc = str(item.get("description") or "").strip()
    expiry = _format_expiry(item.get("end_date"))
    hashtags = _build_hashtags(item, max_tags=3)

    lines = [
        f"<b>{style['badge']}</b>  •  <i>{html.escape(hook)}</i>",
        f"<b>{html.escape(title)}</b>",
        "",
        f"🏪 <b>Store:</b> {html.escape(store_clean[:60])}",
        f"💸 <b>Value:</b> {price_html}",
    ]

    if rating_txt:
        lines.append(f"⭐ <b>Rating:</b> {html.escape(rating_txt)}")

    if _has_real_code(code_raw):
        lines.append(f"🔑 <b>Code:</b> <code>{html.escape(code_raw)}</code> (tap to copy)")

    status_parts: list[str] = []
    if item.get("is_historical_low") and sale > 0:
        status_parts.append("📉 Historical Low")
    if expiry:
        status_parts.append(f"⏳ {expiry}")
    else:
        status_parts.append("✓ Verified active (6h check)")
    lines.append(" • ".join(status_parts))

    if desc and desc.lower() != str(item.get("title") or "").strip().lower():
        short_desc = desc[:125].rstrip()
        if len(desc) > 125:
            short_desc += "..."
        lines.append("")
        lines.append(f"<i>{html.escape(short_desc)}</i>")

    lines.append("")
    lines.append(f"👉 {html.escape(cta_line)}")

    if hashtags:
        lines.append(hashtags)

    cmp_guide = _compare_guide_for(item, utm_source="telegram")
    if cmp_guide:
        cmp_label, cmp_url = cmp_guide
        lines.append(
            f'⚖️ <b>Compare:</b> <a href="{html.escape(cmp_url, quote=True)}">{html.escape(cmp_label)} →</a>'
        )

    lines.append("")
    lines.append("📢 Fresh verified drops every 6h: @HonestValueRadarDeals")

    return "\n".join(lines)


def _x_number_lead(item: dict[str, Any]) -> str:
    """Lead X copy with the concrete number, code, or savings before the brand name."""
    cat = str(item.get("category") or "deal").strip().lower()
    code_raw = str(item.get("coupon_code") or "").strip()
    label = str(item.get("discount_label") or "").strip()
    disc = _safe_int(item.get("discount_percent"))
    sale = _safe_float(item.get("sale_price"))
    orig = _safe_float(item.get("original_price"))

    if cat == "coupon":
        if _has_real_code(code_raw):
            if disc > 0:
                return f"CODE: {code_raw} (-{disc}%)"
            if label:
                return f"CODE: {code_raw} ({label})"
            return f"CODE: {code_raw}"
        if disc > 0:
            return f"-{disc}% OFF"
        if label:
            return label
        return _format_price_plain(item)

    if sale == 0.0:
        if orig > 0:
            return f"$0 FREE (was ${orig:.2f})"
        return "$0 FREE"

    if orig > sale and disc > 0:
        return f"-{disc}% | ${sale:.2f} (was ${orig:.2f})"
    if orig > sale:
        return f"${sale:.2f} (was ${orig:.2f})"
    if disc > 0:
        return f"-{disc}% OFF"
    return _format_price_plain(item)


def _x_trust_cue(item: dict[str, Any]) -> str:
    """Return a factual, data-backed trust cue for X copy."""
    price_delta = str(item.get("price_delta") or "").strip()
    if price_delta:
        return price_delta
    sale = _safe_float(item.get("sale_price"))
    if bool(item.get("is_historical_low")) and sale > 0:
        return "Hist. low"
    return "Verified"


def _build_x_text(item: dict[str, Any]) -> str:
    cat = str(item.get("category") or "deal").strip().lower()
    store = _normalize_store(item.get("store") or "")
    code_raw = str(item.get("coupon_code") or "").strip()
    disc = _safe_int(item.get("discount_percent"))
    sale = _safe_float(item.get("sale_price"))

    title = _sanitize_title(
        item.get("title", ""),
        code=code_raw if cat == "coupon" else "",
        store=store,
        disc=disc,
        cat=cat,
        sale_price=sale,
    )
    lead = _x_number_lead(item)
    trust = _x_trust_cue(item)
    url = _destination_url(item, "x")
    tags = _build_hashtags(item, max_tags=2)

    header = f"{lead} — {store}" if store else lead
    footer = f"{trust} {tags}".strip() if not tags else f"{trust} · {tags}"

    # Leave generous room under X's 280 t.co-weighted limit (URL counts as 23 chars)
    max_body = 248
    body = f"{header}\n{title}\n{footer}".strip()
    if len(body) > max_body:
        allowed_title = max(24, len(title) - (len(body) - (max_body - 3)))
        trimmed = title[:allowed_title].rstrip() + "..."
        body = f"{header}\n{trimmed}\n{footer}".strip()
    if len(body) > max_body:
        body = body[: max_body - 3].rstrip() + "..."

    full_text = f"{body}\n\n{url}"
    # Double-safety t.co weighted check (always keep URL strictly last)
    while _x_weighted_len(full_text) > 278 and len(body) > 40:
        body = body[:-8].rstrip() + "..."
        full_text = f"{body}\n\n{url}"
    return full_text


def _build_pinterest_text(item: dict[str, Any]) -> str:
    cat = str(item.get("category") or "deal").strip().lower()
    store = _normalize_store(item.get("store") or "")
    code_raw = str(item.get("coupon_code") or "").strip()
    disc = _safe_int(item.get("discount_percent"))
    sale = _safe_float(item.get("sale_price"))
    seed = str(item.get("id") or f"{store}:{item.get('title', '')}")

    title = _sanitize_title(
        item.get("title", ""),
        code=code_raw if cat == "coupon" else "",
        store=store,
        disc=disc,
        cat=cat,
        sale_price=sale,
    )
    price_line = _format_price_plain(item)
    rating_txt = _format_rating(item)
    desc = str(item.get("description") or "").strip()
    expiry = _format_expiry(item.get("end_date"))
    tags = _build_hashtags(item, max_tags=4)
    cta = _pick_variant(_CTA_POOL.get(cat, _CTA_POOL["deal"]), f"p_c:{seed}")

    parts = [f"{title} — {price_line} at {store}."]
    if rating_txt:
        parts.append(f"Rated {rating_txt}.")
    if _has_real_code(code_raw):
        parts.append(f"Verified {store} promo code ready inside.")
    if expiry:
        parts.append(f"{expiry}.")
    if desc and desc.lower() != str(item.get("title") or "").strip().lower():
        parts.append(desc[:130])
    parts.append(f"{cta}.")
    if tags:
        parts.append(tags)
    return " ".join(parts)[:480]


def _send_telegram_card(
    token: str,
    chat_id: str,
    item: dict[str, Any],
) -> bool:
    style = _style_for(item)
    caption = _build_telegram_caption(item)
    url = _destination_url(item, "telegram")
    ok, reason = _validate_before_publish("telegram", url, caption, item)
    if not ok:
        LOGGER.warning("Telegram pre-publish guard blocked %s: %s", item.get("id"), reason)
        return False
    image_url = _best_social_image_url(item, "telegram")

    keyboard: list[list[dict[str, str]]] = [
        [{"text": style["btn"], "url": url}],
    ]
    cmp_guide = _compare_guide_for(item, utm_source="telegram")
    if cmp_guide:
        _, cmp_url = cmp_guide
        keyboard.append([{"text": "⚖️ Compare Alternatives", "url": cmp_url}])

    reply_markup = {
        "inline_keyboard": keyboard,
    }

    if image_url:
        photo_api = f"https://api.telegram.org/bot{token}/sendPhoto"
        photo_payload = {
            "chat_id": chat_id,
            "photo": image_url,
            "caption": caption,
            "parse_mode": "HTML",
            "reply_markup": reply_markup,
        }
        try:
            resp = _http_post_json(photo_api, photo_payload)
            if resp.get("ok"):
                return True
            LOGGER.warning(
                "Telegram sendPhoto rejected %s; falling back to text card: %s",
                item["id"],
                resp,
            )
        except RuntimeError as exc:
            LOGGER.warning(
                "Telegram sendPhoto failed for %s (%s); falling back to text card.",
                item["id"],
                exc,
            )

    msg_api = f"https://api.telegram.org/bot{token}/sendMessage"
    msg_payload = {
        "chat_id": chat_id,
        "text": caption,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
        "reply_markup": reply_markup,
    }
    resp = _http_post_json(msg_api, msg_payload)
    if resp.get("ok"):
        return True
    LOGGER.warning("Telegram sendMessage rejected %s: %s", item["id"], resp)
    return False


def publish_telegram(
    items: list[dict[str, Any]],
    history: dict[str, Any],
) -> int:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        LOGGER.info("Telegram secrets not configured; skipping Telegram.")
        return 0

    tg_hist: dict[str, str] = history.setdefault("telegram", {})
    recent = _count_recent_posts(tg_hist)
    remaining = max(0, DAILY_LIMITS["telegram"] - recent)
    quota = min(PER_RUN_LIMITS["telegram"], remaining)
    if quota <= 0:
        LOGGER.info(
            "Telegram 24h limit reached (%d/%d).",
            recent,
            DAILY_LIMITS["telegram"],
        )
        return 0

    last_cats: dict[str, str] = history.setdefault("last_categories", {})
    candidates = _select_items(
        items,
        tg_hist,
        quota,
        require_image=False,
        last_cat_override=str(last_cats.get("telegram") or ""),
    )
    if not candidates:
        LOGGER.info("No eligible items for Telegram.")
        return 0

    sent = 0
    now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    for idx, item in enumerate(candidates):
        if idx > 0:
            time.sleep(1.5)
        try:
            if _send_telegram_card(token, chat_id, item):
                tg_hist[item["id"]] = now_iso
                last_cats["telegram"] = str(item.get("category") or "deal")
                sent += 1
                LOGGER.info(
                    "Telegram published [%s]: %s",
                    item.get("category", "deal"),
                    item["id"],
                )
        except RuntimeError as exc:
            LOGGER.error("Telegram error for %s: %s", item["id"], exc)
    return sent


def _buffer_graphql(
    api_key: str,
    query: str,
    variables: dict[str, Any] | None = None,
) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {api_key}"}
    payload: dict[str, Any] = {"query": query}
    if variables:
        payload["variables"] = variables
    resp = _http_post_json(BUFFER_API_URL, payload, headers=headers)
    if resp.get("errors"):
        raise RuntimeError(f"Buffer GraphQL errors: {resp['errors']}")
    return resp.get("data", {})


def _unwrap_gql_type(type_ref: dict[str, Any] | None) -> tuple[str, str]:
    cur = type_ref
    while isinstance(cur, dict) and not cur.get("name") and cur.get("ofType"):
        cur = cur.get("ofType")
    if not isinstance(cur, dict):
        return ("", "")
    return (str(cur.get("kind") or ""), str(cur.get("name") or ""))


def _format_gql_type(type_ref: dict[str, Any] | None) -> str:
    if not isinstance(type_ref, dict):
        return "String"
    kind = type_ref.get("kind")
    if kind == "NON_NULL":
        return f"{_format_gql_type(type_ref.get('ofType'))}!"
    if kind == "LIST":
        return f"[{_format_gql_type(type_ref.get('ofType'))}]"
    return str(type_ref.get("name") or "String")


def _has_required_args(field_def: dict[str, Any]) -> bool:
    for arg in field_def.get("args") or []:
        if (arg.get("type") or {}).get("kind") == "NON_NULL":
            return True
    return False


def _introspect_type(api_key: str, type_name: str) -> dict[str, Any] | None:
    if not type_name:
        return None
    if type_name in _GQL_TYPE_CACHE:
        return _GQL_TYPE_CACHE[type_name]
    query = """
    query IntrospectType($name: String!) {
      __type(name: $name) {
        kind
        name
        fields {
          name
          args {
            name
            type {
              kind
              name
              ofType {
                kind
                name
                ofType {
                  kind
                  name
                }
              }
            }
          }
          type {
            kind
            name
            ofType {
              kind
              name
              ofType {
                kind
                name
                ofType {
                  kind
                  name
                }
              }
            }
          }
        }
        inputFields {
          name
          type {
            kind
            name
            ofType {
              kind
              name
              ofType {
                kind
                name
              }
            }
          }
        }
        possibleTypes {
          kind
          name
        }
        enumValues {
          name
        }
      }
    }
    """
    try:
        data = _buffer_graphql(api_key, query, {"name": type_name})
        result = data.get("__type")
    except RuntimeError:
        result = None
    _GQL_TYPE_CACHE[type_name] = result
    return result


def _discover_schedule_schema(api_key: str) -> dict[str, str]:
    schema = {
        "custom_mode": "customScheduled",
        "time_field": "dueAt",
    }
    create_type = _introspect_type(api_key, "CreatePostInput")
    if not create_type:
        return schema

    input_fields = {
        str(f["name"]): f
        for f in (create_type.get("inputFields") or [])
        if f.get("name")
    }
    for cand in ("dueAt", "scheduledAt", "scheduleAt", "publishAt"):
        if cand in input_fields:
            schema["time_field"] = cand
            break

    if "mode" in input_fields:
        _, mode_type_name = _unwrap_gql_type(input_fields["mode"].get("type"))
        mode_type = _introspect_type(api_key, mode_type_name)
        enum_names = [
            str(ev["name"])
            for ev in (mode_type or {}).get("enumValues") or []
            if ev.get("name")
        ]
        for ev_name in enum_names:
            ev_lower = ev_name.lower()
            if ev_lower in {"customscheduled", "custom_scheduled", "customschedule"}:
                schema["custom_mode"] = ev_name
                break
        else:
            for ev_name in enum_names:
                if "custom" in ev_name.lower():
                    schema["custom_mode"] = ev_name
                    break

    LOGGER.info(
        "Buffer schedule schema: mode=%s, time_field=%s",
        schema["custom_mode"],
        schema["time_field"],
    )
    return schema


def _board_leaf_selection(
    api_key: str,
    type_name: str,
    depth: int = 0,
) -> str:
    if depth > 3:
        return "id name"
    gql_type = _introspect_type(api_key, type_name)
    if not gql_type:
        return "id name"

    fields = {
        str(f["name"]): _unwrap_gql_type(f.get("type"))
        for f in (gql_type.get("fields") or [])
        if f.get("name") and not _has_required_args(f)
    }
    wanted = (
        "id",
        "serviceId",
        "boardId",
        "externalId",
        "pinterestBoardId",
        "name",
        "title",
    )
    chosen = [
        name
        for name in wanted
        if name in fields and fields[name][0] in {"SCALAR", "ENUM"}
    ]
    if chosen:
        return " ".join(chosen)

    for wrapper in ("boards", "subprofiles", "nodes", "items", "edges"):
        if wrapper not in fields:
            continue
        _, inner_name = fields[wrapper]
        if wrapper == "edges":
            edge_type = _introspect_type(api_key, inner_name)
            for ef in (edge_type or {}).get("fields") or []:
                if ef.get("name") == "node":
                    _, node_name = _unwrap_gql_type(ef.get("type"))
                    inner_sel = _board_leaf_selection(api_key, node_name, depth + 1)
                    return f"edges {{ node {{ {inner_sel} }} }}"
        else:
            inner_sel = _board_leaf_selection(api_key, inner_name, depth + 1)
            return f"{wrapper} {{ {inner_sel} }}"

    return "id name"


def _normalize_boards(raw_list: Any) -> list[dict[str, str]]:
    if not isinstance(raw_list, list):
        return []
    boards: list[dict[str, str]] = []
    seen: set[str] = set()
    for entry in raw_list:
        if not isinstance(entry, dict):
            continue
        node = entry.get("node") if isinstance(entry.get("node"), dict) else entry
        bid = str(node.get("id") or node.get("boardId") or "").strip()
        sid = str(
            node.get("serviceId")
            or node.get("externalId")
            or node.get("pinterestBoardId")
            or ""
        ).strip()
        name = str(node.get("name") or node.get("title") or "").strip()
        key = sid or bid
        if not key or key in seen:
            continue
        seen.add(key)
        boards.append({"id": bid, "serviceId": sid, "name": name})
    return boards


def _extract_boards_from_payload(obj: Any, depth: int = 0) -> list[dict[str, str]]:
    if depth > 4 or obj is None:
        return []
    if isinstance(obj, list):
        found = _normalize_boards(obj)
        if found:
            return found
        for item in obj:
            nested = _extract_boards_from_payload(item, depth + 1)
            if nested:
                return nested
        return []
    if isinstance(obj, dict):
        priority_keys = (
            "boards",
            "subprofiles",
            "pinterestBoards",
            "edges",
            "nodes",
            "items",
            "metadata",
            "pinterest",
        )
        for key in priority_keys:
            if key in obj:
                found = _extract_boards_from_payload(obj[key], depth + 1)
                if found:
                    return found
        for key, val in obj.items():
            if key not in priority_keys and isinstance(val, (dict, list)):
                found = _extract_boards_from_payload(val, depth + 1)
                if found:
                    return found
    return []


def _channel_board_selections(api_key: str, channel_type_name: str) -> list[str]:
    ch_type = _introspect_type(api_key, channel_type_name)
    if not ch_type:
        return []

    selections: list[str] = []
    for f in ch_type.get("fields") or []:
        fname = str(f.get("name") or "")
        if not fname or _has_required_args(f):
            continue
        lower = fname.lower()
        kind, tname = _unwrap_gql_type(f.get("type"))

        if "board" in lower or "subprofile" in lower:
            leaf = _board_leaf_selection(api_key, tname)
            selections.append(f"{fname} {{ {leaf} }}")
            continue

        if lower in {"metadata", "servicemetadata", "pinterest"} or "meta" in lower:
            meta_type = _introspect_type(api_key, tname)
            if not meta_type:
                continue
            if kind in {"UNION", "INTERFACE"}:
                for pt in meta_type.get("possibleTypes") or []:
                    pt_name = str(pt.get("name") or "")
                    if "pinterest" not in pt_name.lower():
                        continue
                    pt_type = _introspect_type(api_key, pt_name)
                    for pf in (pt_type or {}).get("fields") or []:
                        pf_name = str(pf.get("name") or "")
                        if _has_required_args(pf):
                            continue
                        if "board" in pf_name.lower() or "subprofile" in pf_name.lower():
                            _, btype = _unwrap_gql_type(pf.get("type"))
                            leaf = _board_leaf_selection(api_key, btype)
                            selections.append(
                                f"{fname} {{ ... on {pt_name} {{ {pf_name} {{ {leaf} }} }} }}"
                            )
            elif kind == "OBJECT":
                for mf in meta_type.get("fields") or []:
                    mf_name = str(mf.get("name") or "")
                    if _has_required_args(mf):
                        continue
                    ml = mf_name.lower()
                    _, mt_name = _unwrap_gql_type(mf.get("type"))
                    if "board" in ml or "subprofile" in ml:
                        leaf = _board_leaf_selection(api_key, mt_name)
                        selections.append(f"{fname} {{ {mf_name} {{ {leaf} }} }}")
                    elif "pinterest" in ml:
                        pt_type = _introspect_type(api_key, mt_name)
                        for pf in (pt_type or {}).get("fields") or []:
                            pf_name = str(pf.get("name") or "")
                            if _has_required_args(pf):
                                continue
                            if "board" in pf_name.lower() or "subprofile" in pf_name.lower():
                                _, btype = _unwrap_gql_type(pf.get("type"))
                                leaf = _board_leaf_selection(api_key, btype)
                                selections.append(
                                    f"{fname} {{ {mf_name} {{ {pf_name} {{ {leaf} }} }} }}"
                                )
    return selections


def _build_query_field_call(
    api_key: str,
    field_def: dict[str, Any],
    org_ids: list[str],
    pin_channel_id: str,
) -> tuple[str, dict[str, Any]] | None:
    fname = str(field_def.get("name") or "")
    args = field_def.get("args") or []
    var_defs: list[str] = []
    arg_uses: list[str] = []
    variables: dict[str, Any] = {}

    for arg in args:
        aname = str(arg.get("name") or "")
        atype = arg.get("type") or {}
        is_req = atype.get("kind") == "NON_NULL"
        ukind, uname = _unwrap_gql_type(atype)

        if aname == "input" and ukind == "INPUT_OBJECT":
            in_type = _introspect_type(api_key, uname)
            if not in_type:
                return None
            in_obj: dict[str, Any] = {}
            for inf in in_type.get("inputFields") or []:
                iname = str(inf.get("name") or "")
                il = iname.lower()
                ireq = (inf.get("type") or {}).get("kind") == "NON_NULL"
                if il in {"id", "channelid"}:
                    in_obj[iname] = pin_channel_id
                elif il == "organizationid" and org_ids:
                    in_obj[iname] = org_ids[0]
                elif ireq:
                    return None
            if not in_obj and is_req:
                return None
            var_defs.append(f"$input: {_format_gql_type(atype)}")
            arg_uses.append("input: $input")
            variables["input"] = in_obj
        else:
            al = aname.lower()
            if al in {"id", "channelid"}:
                var_defs.append(f"${aname}: {_format_gql_type(atype)}")
                arg_uses.append(f"{aname}: ${aname}")
                variables[aname] = pin_channel_id
            elif al == "organizationid" and org_ids:
                var_defs.append(f"${aname}: {_format_gql_type(atype)}")
                arg_uses.append(f"{aname}: ${aname}")
                variables[aname] = org_ids[0]
            elif is_req:
                return None

    header = f"query FetchPinterestBoards({', '.join(var_defs)})" if var_defs else "query FetchPinterestBoards"
    call_args = f"({', '.join(arg_uses)})" if arg_uses else ""
    return (f"{header} {{ {fname}{call_args} {{ {{SELECTION}} }} }}", variables)


def _discover_pinterest_boards(
    api_key: str,
    org_ids: list[str],
    pin_channel_id: str,
) -> list[dict[str, str]]:
    env_board = os.environ.get("BUFFER_PINTEREST_BOARD_ID", "").strip()
    if env_board:
        return [{"id": env_board, "serviceId": env_board, "name": "default"}]

    selections = _channel_board_selections(api_key, "Channel")
    if not selections:
        selections = [
            "metadata { ... on PinterestChannelMetadata { boards { id serviceId name } } }",
            "metadata { ... on PinterestChannelMetadata { boards { id name } } }",
            "subprofiles { id serviceId name }",
            "subprofiles { id name }",
            "boards { id serviceId name }",
            "boards { id name }",
        ]

    for sel in selections:
        query = f"""
        query GetChannelBoards($input: ChannelsInput!) {{
          channels(input: $input) {{
            id
            service
            {sel}
          }}
        }}
        """
        for org_id in org_ids:
            try:
                data = _buffer_graphql(
                    api_key,
                    query,
                    {"input": {"organizationId": org_id}},
                )
            except RuntimeError:
                break
            for ch in data.get("channels") or []:
                ch_id = str(ch.get("id") or "").strip()
                service = str(ch.get("service") or "").lower()
                if ch_id != pin_channel_id and "pinterest" not in service:
                    continue
                payload = {
                    k: v for k, v in ch.items() if k not in {"id", "service", "name"}
                }
                boards = _extract_boards_from_payload(payload)
                if boards:
                    LOGGER.info(
                        "Buffer Pinterest boards discovered (%d): %s",
                        len(boards),
                        [b.get("name") or b.get("serviceId") or b.get("id") for b in boards],
                    )
                    return boards

    q_type = _introspect_type(api_key, "Query")
    for qf in (q_type or {}).get("fields") or []:
        qname = str(qf.get("name") or "")
        ql = qname.lower()
        if not (ql == "channel" or "board" in ql or "subprofile" in ql):
            continue
        built = _build_query_field_call(api_key, qf, org_ids, pin_channel_id)
        if not built:
            continue
        template, variables = built
        _, ret_type_name = _unwrap_gql_type(qf.get("type"))
        if ql == "channel":
            sub_sels = _channel_board_selections(api_key, ret_type_name)
        else:
            sub_sels = [_board_leaf_selection(api_key, ret_type_name)]
        for sub_sel in sub_sels:
            try:
                data = _buffer_graphql(
                    api_key,
                    template.replace("{SELECTION}", sub_sel),
                    variables or None,
                )
            except RuntimeError:
                continue
            boards = _extract_boards_from_payload(data.get(qname))
            if boards:
                LOGGER.info(
                    "Buffer Pinterest boards discovered via %s (%d): %s",
                    qname,
                    len(boards),
                    [b.get("name") or b.get("serviceId") or b.get("id") for b in boards],
                )
                return boards

    return []


def _discover_pinterest_meta_schema(api_key: str) -> dict[str, Any]:
    default_schema: dict[str, Any] = {
        "board_fields": ["boardServiceId", "boardId"],
        "board_input_subfields": {},
        "supports_url": True,
        "supports_title": False,
    }
    create_type = _introspect_type(api_key, "CreatePostInput")
    if not create_type:
        return default_schema

    meta_type_name = ""
    for f in create_type.get("inputFields") or []:
        if f.get("name") == "metadata":
            _, meta_type_name = _unwrap_gql_type(f.get("type"))
            break
    meta_type = _introspect_type(api_key, meta_type_name)
    if not meta_type:
        return default_schema

    pin_type_name = ""
    for f in meta_type.get("inputFields") or []:
        if f.get("name") == "pinterest":
            _, pin_type_name = _unwrap_gql_type(f.get("type"))
            break
    pin_type = _introspect_type(api_key, pin_type_name)
    if not pin_type:
        return default_schema

    input_fields = pin_type.get("inputFields") or []
    field_map = {str(f["name"]): f for f in input_fields if f.get("name")}
    if not field_map:
        return default_schema

    board_fields = [name for name in field_map if "board" in name.lower()]
    priority = {"boardServiceId": 0, "boardId": 1, "board": 2}
    board_fields.sort(key=lambda n: (priority.get(n, 9), n))

    board_input_subfields: dict[str, str] = {}
    for bfield in board_fields:
        kind, tname = _unwrap_gql_type(field_map[bfield].get("type"))
        if kind == "INPUT_OBJECT":
            sub_type = _introspect_type(api_key, tname)
            sub_names = [
                str(sf["name"])
                for sf in (sub_type or {}).get("inputFields") or []
                if sf.get("name")
            ]
            for cand in ("serviceId", "id", "boardId", "externalId"):
                if cand in sub_names:
                    board_input_subfields[bfield] = cand
                    break

    LOGGER.info("Buffer Pinterest metadata fields: %s", list(field_map.keys()))
    return {
        "board_fields": board_fields or default_schema["board_fields"],
        "board_input_subfields": board_input_subfields,
        "supports_url": "url" in field_map,
        "supports_title": "title" in field_map,
    }


def _pick_board_for_item(
    item: dict[str, Any],
    boards: list[dict[str, str]],
) -> dict[str, str] | None:
    if not boards:
        return None
    target_name = _style_for(item)["board"].strip().lower()
    cat = str(item.get("category") or "deal").strip().lower()

    for board in boards:
        if board.get("name", "").strip().lower() == target_name:
            return board

    keywords_map = {
        "freebie": ("game", "freebie", "pc", "mobile"),
        "course": ("course", "learn", "education"),
        "software": ("saas", "ai", "software", "tool"),
        "coupon": ("coupon", "deal", "promo"),
        "deal": ("coupon", "deal", "discount"),
    }
    for kw in keywords_map.get(cat, ("deal",)):
        for board in boards:
            if kw in board.get("name", "").strip().lower():
                return board

    return boards[0]


def _build_pinterest_metadata_variants(
    item: dict[str, Any],
    board: dict[str, str],
    schema: dict[str, Any],
) -> list[dict[str, Any]]:
    variants: list[dict[str, Any]] = []
    subfields: dict[str, str] = schema.get("board_input_subfields") or {}
    title = str(item.get("title") or "").strip()[:100]
    url = _destination_url(item, "pinterest")

    for bfield in schema.get("board_fields") or ["boardServiceId", "boardId"]:
        prefer_service = "service" in bfield.lower() or "external" in bfield.lower()
        raw_ids = (
            (board.get("serviceId"), board.get("id"))
            if prefer_service
            else (board.get("id"), board.get("serviceId"))
        )
        seen_ids: set[str] = set()
        for bval in raw_ids:
            if not bval or bval in seen_ids:
                continue
            seen_ids.add(bval)
            pin_meta: dict[str, Any] = {}
            if bfield in subfields:
                pin_meta[bfield] = {subfields[bfield]: bval}
            else:
                pin_meta[bfield] = bval
            if schema.get("supports_url", True):
                pin_meta["url"] = url
            if schema.get("supports_title") and title:
                pin_meta["title"] = title
            variants.append({"pinterest": pin_meta})
    return variants


def _fetch_buffer_context(api_key: str) -> tuple[dict[str, str], list[str]]:
    """Dedicated X-only Buffer lookup (Pinterest is published via free RSS Auto-Publish)."""
    env_x = os.environ.get("BUFFER_X_CHANNEL_ID", "").strip()
    if env_x:
        return {"x": env_x}, []

    channels: dict[str, str] = {}
    org_query = """
    query GetOrganizations {
      account {
        organizations {
          id
        }
      }
    }
    """
    org_data = _buffer_graphql(api_key, org_query)
    orgs = (org_data.get("account") or {}).get("organizations") or []
    org_ids = [str(o.get("id") or "").strip() for o in orgs if o.get("id")]

    ch_query = """
    query GetChannels($input: ChannelsInput!) {
      channels(input: $input) {
        id
        service
        name
      }
    }
    """
    for org_id in org_ids:
        ch_data = _buffer_graphql(
            api_key,
            ch_query,
            {"input": {"organizationId": org_id}},
        )
        for ch in ch_data.get("channels") or []:
            service = str(ch.get("service") or "").lower()
            ch_id = str(ch.get("id") or "").strip()
            if ch_id and service in {"twitter", "x"} and "x" not in channels:
                channels["x"] = ch_id
                return channels, org_ids
    return channels, org_ids


def _execute_buffer_create_post(
    api_key: str,
    post_input: dict[str, Any],
) -> None:
    mutation = """
    mutation CreatePost($input: CreatePostInput!) {
      createPost(input: $input) {
        ... on PostActionSuccess {
          post {
            id
          }
        }
        ... on MutationError {
          message
        }
      }
    }
    """
    data = _buffer_graphql(api_key, mutation, {"input": post_input})
    result = data.get("createPost") or {}
    if "message" in result:
        raise RuntimeError(f"Buffer createPost error: {result['message']}")


def _is_schedule_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    tokens = (
        "dueat",
        "scheduledat",
        "scheduleat",
        "publishat",
        "customscheduled",
        "sharemode",
        "input.mode",
        '"mode"',
        "invalid mode",
        "schedule",
        "datetime",
        "in the past",
        "must be in the future",
    )
    return any(tok in msg for tok in tokens)


def _is_queue_full_error(exc: Exception) -> bool:
    """Detect Buffer free-tier queue-full (10-post cap) or rate/quota errors for graceful exit."""
    msg = str(exc).lower()
    tokens = (
        "queue is full",
        "queue limit",
        "10 posts",
        "maximum number of",
        "post limit",
        "quota",
        "too many scheduled",
        "upgrade your plan",
        "upgrade to",
        "limit reached",
        "rate limit",
        "429",
    )
    return any(tok in msg for tok in tokens)


def _buffer_create_post(
    api_key: str,
    channel_id: str,
    text: str,
    image_url: str | None = None,
    metadata_variants: list[dict[str, Any]] | None = None,
    allow_text_fallback: bool = False,
    scheduled_at: str | None = None,
    schedule_schema: dict[str, str] | None = None,
) -> str:
    global _WORKING_ASSET_INDEX

    meta_list: list[dict[str, Any] | None] = (
        list(metadata_variants) if metadata_variants else [None]
    )

    def _run_attempts(base_input: dict[str, Any]) -> None:
        global _WORKING_ASSET_INDEX
        if not image_url:
            last_err: RuntimeError | None = None
            for meta in meta_list:
                attempt = dict(base_input)
                if meta:
                    attempt["metadata"] = meta
                try:
                    _execute_buffer_create_post(api_key, attempt)
                    return
                except RuntimeError as exc:
                    last_err = exc
                    if _is_schedule_error(exc):
                        break
            if last_err is not None:
                raise last_err
            return

        asset_variants: list[dict[str, Any]] = [
            {"image": {"url": image_url}},
            {"image": image_url},
        ]
        asset_indices = (
            [_WORKING_ASSET_INDEX]
            + [i for i in range(len(asset_variants)) if i != _WORKING_ASSET_INDEX]
            if _WORKING_ASSET_INDEX is not None
            else list(range(len(asset_variants)))
        )

        last_err = None
        for meta in meta_list:
            schedule_failed = False
            for idx in asset_indices:
                attempt = dict(base_input)
                if meta:
                    attempt["metadata"] = meta
                attempt["assets"] = asset_variants[idx]
                try:
                    _execute_buffer_create_post(api_key, attempt)
                    _WORKING_ASSET_INDEX = idx
                    return
                except RuntimeError as exc:
                    last_err = exc
                    err_msg = str(exc)
                    if "AssetInput" in err_msg or "input.assets" in err_msg:
                        continue
                    if _is_schedule_error(exc):
                        schedule_failed = True
                    break
            if schedule_failed:
                break

        if allow_text_fallback and last_err is not None and not _is_schedule_error(last_err):
            LOGGER.warning(
                "Buffer image attachment skipped (%s); retrying as text + link.",
                last_err,
            )
            _execute_buffer_create_post(api_key, base_input)
            return

        if last_err is not None:
            raise last_err

    queue_input: dict[str, Any] = {
        "channelId": channel_id,
        "text": text,
        "schedulingType": "automatic",
        "mode": "addToQueue",
    }

    if scheduled_at and schedule_schema:
        scheduled_input: dict[str, Any] = {
            "channelId": channel_id,
            "text": text,
            "schedulingType": "automatic",
            "mode": schedule_schema["custom_mode"],
            schedule_schema["time_field"]: scheduled_at,
        }
        try:
            _run_attempts(scheduled_input)
            return "custom"
        except RuntimeError as exc:
            if not _is_schedule_error(exc):
                raise
            LOGGER.warning(
                "Buffer custom schedule (%s) not accepted (%s); falling back to queue.",
                scheduled_at,
                exc,
            )

    _run_attempts(queue_input)
    return "queue"


def publish_buffer(
    items: list[dict[str, Any]],
    history: dict[str, Any],
) -> int:
    """Publish top-scored posts exclusively to X via Buffer Free Tier.

    Pinterest is intentionally excluded from Buffer and published via free RSS Auto-Publish.
    """
    api_key = os.environ.get("BUFFER_API_KEY", "").strip()
    if not api_key:
        LOGGER.info("BUFFER_API_KEY not configured; skipping Buffer (X).")
        return 0

    x_hist: dict[str, str] = history.setdefault("x", {})
    sched_store: dict[str, list[str]] = history.setdefault("scheduled_slots", {})
    x_slots = _prune_past_slots(sched_store.get("x") or [])
    sched_store["x"] = x_slots

    x_quota = min(
        PER_RUN_LIMITS["x"],
        max(0, DAILY_LIMITS["x"] - _count_recent_posts(x_hist)),
    )
    if x_quota <= 0:
        LOGGER.info("Buffer (X) 24h limit reached (%d).", DAILY_LIMITS["x"])
        return 0

    try:
        channels, _ = _fetch_buffer_context(api_key)
    except RuntimeError as exc:
        LOGGER.error("Failed to fetch Buffer X channel: %s", exc)
        return 0

    x_channel_id = channels.get("x", "")
    if not x_channel_id:
        LOGGER.warning("No X/Twitter channel found in Buffer; set BUFFER_X_CHANNEL_ID.")
        return 0

    schedule_schema = _discover_schedule_schema(api_key)
    sent = 0
    now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    last_cats: dict[str, str] = history.setdefault("last_categories", {})

    for item in _select_items(
        items,
        x_hist,
        x_quota,
        require_image=False,
        last_cat_override=str(last_cats.get("x") or ""),
    ):
        dest_url = _destination_url(item, "x")
        x_text = _build_x_text(item)
        ok, reason = _validate_before_publish("x", dest_url, x_text, item)
        if not ok:
            LOGGER.warning("Buffer (X) pre-publish guard skipped %s: %s", item.get("id"), reason)
            continue

        slot_iso = _next_available_slot("x", x_slots)
        try:
            mode_used = _buffer_create_post(
                api_key,
                x_channel_id,
                x_text,
                image_url=_best_social_image_url(item, "x") or None,
                allow_text_fallback=True,
                scheduled_at=slot_iso,
                schedule_schema=schedule_schema,
            )
            x_hist[item["id"]] = now_iso
            last_cats["x"] = str(item.get("category") or "deal")
            if mode_used == "custom":
                x_slots.append(slot_iso)
                sched_store["x"] = _prune_past_slots(x_slots)
                LOGGER.info(
                    "Buffer (X) scheduled [%s] [score=%.1f] [%s]: %s",
                    slot_iso,
                    _score_item(item),
                    item.get("category", "deal"),
                    item["id"],
                )
            else:
                LOGGER.info(
                    "Buffer (X) queued [score=%.1f] [%s]: %s",
                    _score_item(item),
                    item.get("category", "deal"),
                    item["id"],
                )
            sent += 1
        except RuntimeError as exc:
            if _is_queue_full_error(exc):
                LOGGER.warning(
                    "Buffer (X) free queue is full (%s); stopping X posts cleanly for this cycle.",
                    exc,
                )
                break
            LOGGER.error("Buffer (X) error for %s: %s", item["id"], exc)

    return sent


def main() -> int:
    data = _load_json(VERIFIED_FILE, default={})
    items = data.get("items", [])
    if not items:
        LOGGER.info("Early-exit: no verified items found in %s.", VERIFIED_FILE.name)
        return 0

    LOGGER.info(
        "Pinterest RSS Auto-Publish feeds active (%d boards + combined %s; removed from Buffer).",
        len(PINTEREST_BOARD_FEEDS),
        PINTEREST_RSS_URL,
    )
    state = _load_social_state(STATE_FILE, HISTORY_FILE)

    tg_sent = 0
    buf_sent = 0

    try:
        tg_sent = publish_telegram(items, state)
    except Exception as exc:
        LOGGER.error("Isolated Telegram channel failure (continuing cleanly): %s", exc)

    try:
        buf_sent = publish_buffer(items, state)
    except Exception as exc:
        LOGGER.error("Isolated Buffer (X) channel failure (continuing cleanly): %s", exc)

    if tg_sent > 0 or buf_sent > 0 or not STATE_FILE.exists():
        _prune_social_state(state)
        _save_json(STATE_FILE, state)
        LOGGER.info(
            "Done: Telegram=%d, Buffer(X)=%d. State saved to %s.",
            tg_sent,
            buf_sent,
            STATE_FILE.name,
        )
    else:
        LOGGER.info("Early-exit: no new posts published.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
