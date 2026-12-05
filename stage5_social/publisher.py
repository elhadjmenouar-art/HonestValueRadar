import html
import json
import logging
import os
import re
import sys
import time
import urllib.error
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
HISTORY_FILE = DATA_DIR / "social_history.json"

SITE_BASE_URL = "https://honestvalueradar.com"
BUFFER_API_URL = "https://api.buffer.com"
NO_CODE_VALUES = {"", "NOT REQUIRED", "NONE", "N/A", "NO CODE", "AUTO", "-"}

# حدود يومية آمنة (خلال آخر 24 ساعة) لحماية الحسابات
DAILY_LIMITS = {
    "telegram": 6,
    "pinterest": 3,
    "x": 2,
}

# الحد الأقصى لكل تشغيل واحد (يعمل النظام مرتين يومياً)
PER_RUN_LIMITS = {
    "telegram": 3,
    "pinterest": 2,
    "x": 1,
}

EVERGREEN_DAYS = 14
CATEGORY_ROTATION = ("freebie", "course", "coupon", "software", "deal")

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
        "x_hook": "🎟 Verified coupon:",
        "btn": "🎟 Get Coupon Code ↗",
        "tag": "#VerifiedCoupons",
        "board": "Verified Coupons & Deals",
    },
    "software": {
        "badge": "💻 SOFTWARE DEAL",
        "x_hook": "💻 Software deal:",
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
}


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


def _has_real_code(code: Any) -> bool:
    return str(code or "").strip().upper() not in NO_CODE_VALUES


def _valid_image_url(item: dict[str, Any]) -> str:
    img = str(item.get("image") or "").strip()
    if img.startswith(("https://", "http://")):
        return img
    return ""


def _offer_url(item: dict[str, Any]) -> str:
    item_id = str(item.get("id") or "").strip()
    return f"{SITE_BASE_URL}/offers/{item_id}/"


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


def _get_rotated_categories(
    items: list[dict[str, Any]],
    platform_history: dict[str, str],
) -> list[str]:
    id_to_cat = {
        str(i.get("id") or "").strip(): str(i.get("category") or "").strip()
        for i in items
    }
    latest_ts: datetime | None = None
    latest_cat = ""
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


def _select_items(
    items: list[dict[str, Any]],
    platform_history: dict[str, str],
    limit: int,
    require_image: bool = False,
) -> list[dict[str, Any]]:
    if limit <= 0:
        return []

    fresh_by_cat: dict[str, list[dict[str, Any]]] = {}
    evergreen_by_cat: dict[str, list[dict[str, Any]]] = {}
    evergreen_cutoff = datetime.now(UTC) - timedelta(days=EVERGREEN_DAYS)

    for item in items:
        item_id = str(item.get("id") or "").strip()
        if not item_id or _is_expired(item.get("end_date")):
            continue
        if require_image and not _valid_image_url(item):
            continue

        cat = str(item.get("category") or "deal").strip()
        last_posted = platform_history.get(item_id)
        if not last_posted:
            fresh_by_cat.setdefault(cat, []).append(item)
        else:
            ts = _parse_date(last_posted)
            if ts is not None and ts <= evergreen_cutoff:
                evergreen_by_cat.setdefault(cat, []).append(item)

    order = _get_rotated_categories(items, platform_history)
    selected = _pick_round_robin(fresh_by_cat, order, limit)
    if len(selected) < limit:
        selected.extend(
            _pick_round_robin(evergreen_by_cat, order, limit - len(selected))
        )
    return selected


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


def _format_price_plain(item: dict[str, Any]) -> str:
    sale = _safe_float(item.get("sale_price"))
    orig = _safe_float(item.get("original_price"))
    disc = _safe_int(item.get("discount_percent"))
    if sale == 0.0:
        if orig > 0:
            return f"100% FREE (was ${orig:.2f})"
        return "100% FREE"
    if orig > sale:
        return f"${sale:.2f} (was ${orig:.2f} | -{disc}%)"
    if disc > 0:
        return f"Save {disc}%"
    return "Verified Deal"


def _format_price_html(item: dict[str, Any]) -> str:
    sale = _safe_float(item.get("sale_price"))
    orig = _safe_float(item.get("original_price"))
    disc = _safe_int(item.get("discount_percent"))
    if sale == 0.0:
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
    title = html.escape(str(item.get("title") or "").strip()[:160])
    store = html.escape(str(item.get("store") or "").strip()[:80])
    price_html = _format_price_html(item)
    desc = str(item.get("description") or "").strip()
    expiry = _format_expiry(item.get("end_date"))
    hashtags = _build_hashtags(item, max_tags=3)

    lines = [
        f"<b>{style['badge']}</b>",
        f"<b>{title}</b>",
        "",
        f"🏪 <b>Platform:</b> {store}",
        f"💸 <b>Price:</b> {price_html}",
    ]

    if _has_real_code(item.get("coupon_code")):
        code = html.escape(str(item["coupon_code"]).strip())
        lines.append(f"🔑 <b>Code:</b> <code>{code}</code> (tap to copy)")

    status_parts: list[str] = []
    if item.get("is_historical_low") and _safe_float(item.get("sale_price")) > 0:
        status_parts.append("📉 Historical Low")
    if expiry:
        status_parts.append(f"⏳ {expiry}")
    else:
        status_parts.append("⏳ Limited time • Verified active")
    lines.append(" • ".join(status_parts))

    if desc and desc.lower() != str(item.get("title") or "").strip().lower():
        short_desc = desc[:135].rstrip()
        if len(desc) > 135:
            short_desc += "..."
        lines.append("")
        lines.append(f"<i>{html.escape(short_desc)}</i>")

    if hashtags:
        lines.append("")
        lines.append(hashtags)

    return "\n".join(lines)


def _build_x_text(item: dict[str, Any]) -> str:
    style = _style_for(item)
    title = str(item.get("title") or "").strip()
    store = str(item.get("store") or "").strip()
    price_line = _format_price_plain(item)
    url = _offer_url(item)
    tags = _build_hashtags(item, max_tags=2)

    code_part = ""
    if _has_real_code(item.get("coupon_code")):
        code_part = f" | Code: {str(item['coupon_code']).strip()}"

    header = f"{style['x_hook']} {title}"
    meta = f"{store} — {price_line}{code_part}"
    body = f"{header}\n{meta}\n{tags}".strip()

    # يترك مساحة آمنة لرابط X (يُحتسب كـ 23 حرفاً) ضمن حد 280 حرفاً
    if len(body) > 235:
        max_title = max(40, len(title) - (len(body) - 232))
        trimmed_title = title[:max_title].rstrip() + "..."
        body = f"{style['x_hook']} {trimmed_title}\n{meta}\n{tags}".strip()
        if len(body) > 235:
            body = body[:232].rstrip() + "..."

    return f"{body}\n\n{url}"


def _build_pinterest_text(item: dict[str, Any]) -> str:
    style = _style_for(item)
    title = str(item.get("title") or "").strip()
    store = str(item.get("store") or "").strip()
    price_line = _format_price_plain(item)
    desc = str(item.get("description") or "").strip()
    expiry = _format_expiry(item.get("end_date"))
    tags = _build_hashtags(item, max_tags=3)
    url = _offer_url(item)

    parts = [f"{title} — {price_line} at {store}."]
    if _has_real_code(item.get("coupon_code")):
        parts.append(f"Verified code: {str(item['coupon_code']).strip()}.")
    if expiry:
        parts.append(f"{expiry}.")
    if desc:
        parts.append(desc[:150])
    parts.append(f"Claim verified deal: {url}")
    parts.append(f"[{style['board']}] {tags}")
    return " ".join(parts)[:480]


def _send_telegram_card(
    token: str,
    chat_id: str,
    item: dict[str, Any],
) -> bool:
    style = _style_for(item)
    caption = _build_telegram_caption(item)
    url = _offer_url(item)
    image_url = _valid_image_url(item)

    reply_markup = {
        "inline_keyboard": [
            [{"text": style["btn"], "url": url}],
        ],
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
    history: dict[str, dict[str, str]],
) -> int:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        LOGGER.info("Telegram secrets not configured; skipping Telegram.")
        return 0

    tg_hist = history.setdefault("telegram", {})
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

    candidates = _select_items(items, tg_hist, quota, require_image=False)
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


def _fetch_buffer_channels(api_key: str) -> dict[str, str]:
    channels: dict[str, str] = {}
    env_x = os.environ.get("BUFFER_X_CHANNEL_ID", "").strip()
    env_pin = os.environ.get("BUFFER_PINTEREST_CHANNEL_ID", "").strip()
    if env_x:
        channels["x"] = env_x
    if env_pin:
        channels["pinterest"] = env_pin
    if "x" in channels and "pinterest" in channels:
        return channels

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

    ch_query = """
    query GetChannels($input: ChannelsInput!) {
      channels(input: $input) {
        id
        service
        name
      }
    }
    """
    for org in orgs:
        org_id = str(org.get("id", "")).strip()
        if not org_id:
            continue
        ch_data = _buffer_graphql(
            api_key,
            ch_query,
            {"input": {"organizationId": org_id}},
        )
        for ch in ch_data.get("channels") or []:
            service = str(ch.get("service", "")).lower()
            ch_id = str(ch.get("id", "")).strip()
            if not ch_id:
                continue
            if "pinterest" in service and "pinterest" not in channels:
                channels["pinterest"] = ch_id
            elif service in {"twitter", "x"} and "x" not in channels:
                channels["x"] = ch_id
    return channels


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


def _buffer_create_post(
    api_key: str,
    channel_id: str,
    text: str,
    image_url: str | None = None,
    link_url: str | None = None,
    allow_text_fallback: bool = False,
) -> None:
    base_input: dict[str, Any] = {
        "channelId": channel_id,
        "text": text,
        "schedulingType": "automatic",
        "mode": "addToQueue",
    }
    if link_url:
        base_input["metadata"] = {"pinterest": {"url": link_url}}

    if not image_url:
        _execute_buffer_create_post(api_key, base_input)
        return

    # صيغة AssetInput الرسمية (المفرد image) مع تحقق تلقائي من البنية المقبولة
    asset_variants: list[dict[str, Any]] = [
        {"image": {"url": image_url}},
        {"image": image_url},
    ]

    last_exc: RuntimeError | None = None
    for idx, asset_payload in enumerate(asset_variants):
        attempt = dict(base_input)
        attempt["assets"] = asset_payload
        try:
            _execute_buffer_create_post(api_key, attempt)
            return
        except RuntimeError as exc:
            last_exc = exc
            err_msg = str(exc)
            if idx == 0 and ("AssetInput" in err_msg or "input.assets" in err_msg):
                continue
            break

    if allow_text_fallback:
        LOGGER.warning(
            "Buffer image attachment skipped (%s); retrying as text + link.",
            last_exc,
        )
        _execute_buffer_create_post(api_key, base_input)
        return

    if last_exc is not None:
        raise last_exc


def publish_buffer(
    items: list[dict[str, Any]],
    history: dict[str, dict[str, str]],
) -> int:
    api_key = os.environ.get("BUFFER_API_KEY", "").strip()
    if not api_key:
        LOGGER.info("BUFFER_API_KEY not configured; skipping Buffer.")
        return 0

    x_hist = history.setdefault("x", {})
    pin_hist = history.setdefault("pinterest", {})

    x_quota = min(
        PER_RUN_LIMITS["x"],
        max(0, DAILY_LIMITS["x"] - _count_recent_posts(x_hist)),
    )
    pin_quota = min(
        PER_RUN_LIMITS["pinterest"],
        max(0, DAILY_LIMITS["pinterest"] - _count_recent_posts(pin_hist)),
    )

    if x_quota <= 0 and pin_quota <= 0:
        LOGGER.info("Buffer 24h limits reached for both X and Pinterest.")
        return 0

    try:
        channels = _fetch_buffer_channels(api_key)
    except RuntimeError as exc:
        LOGGER.error("Failed to fetch Buffer channels: %s", exc)
        return 0

    if not channels:
        LOGGER.warning("No X or Pinterest channels found in Buffer account.")
        return 0

    sent = 0
    now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    if x_quota > 0 and "x" in channels:
        for item in _select_items(items, x_hist, x_quota, require_image=False):
            try:
                _buffer_create_post(
                    api_key,
                    channels["x"],
                    _build_x_text(item),
                    image_url=_valid_image_url(item) or None,
                    allow_text_fallback=True,
                )
                x_hist[item["id"]] = now_iso
                sent += 1
                LOGGER.info(
                    "Buffer (X) queued [%s]: %s",
                    item.get("category", "deal"),
                    item["id"],
                )
            except RuntimeError as exc:
                LOGGER.error("Buffer (X) error for %s: %s", item["id"], exc)

    if pin_quota > 0 and "pinterest" in channels:
        for item in _select_items(items, pin_hist, pin_quota, require_image=True):
            try:
                _buffer_create_post(
                    api_key,
                    channels["pinterest"],
                    _build_pinterest_text(item),
                    image_url=_valid_image_url(item),
                    link_url=_offer_url(item),
                    allow_text_fallback=False,
                )
                pin_hist[item["id"]] = now_iso
                sent += 1
                LOGGER.info(
                    "Buffer (Pinterest - %s) queued [%s]: %s",
                    _style_for(item)["board"],
                    item.get("category", "deal"),
                    item["id"],
                )
            except RuntimeError as exc:
                LOGGER.error("Buffer (Pinterest) error for %s: %s", item["id"], exc)

    return sent


def main() -> int:
    data = _load_json(VERIFIED_FILE, default={})
    items = data.get("items", [])
    if not items:
        LOGGER.info("Early-exit: no verified items found in %s.", VERIFIED_FILE.name)
        return 0

    history = _load_json(
        HISTORY_FILE,
        default={"telegram": {}, "pinterest": {}, "x": {}},
    )

    tg_sent = publish_telegram(items, history)
    buf_sent = publish_buffer(items, history)

    if tg_sent > 0 or buf_sent > 0:
        _save_json(HISTORY_FILE, history)
        LOGGER.info(
            "Done: Telegram=%d, Buffer=%d. History updated.",
            tg_sent,
            buf_sent,
        )
    else:
        LOGGER.info("Early-exit: no new posts published.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
