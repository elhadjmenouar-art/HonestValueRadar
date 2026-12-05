import html
import json
import logging
import os
import sys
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

PINTEREST_BOARD_MAP = {
    "freebie": "Free PC & Mobile Games",
    "course": "100% Free Online Courses",
    "software": "AI & SaaS Deals",
    "coupon": "Verified Coupons & Deals",
    "deal": "Verified Coupons & Deals",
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
    timeout: int = 20,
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
        raise RuntimeError(f"HTTP {exc.code}: {err_body[:300]}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Network error: {exc.reason}") from exc


def _has_real_code(code: Any) -> bool:
    return str(code or "").strip().upper() not in NO_CODE_VALUES


def _offer_url(item: dict[str, Any]) -> str:
    return f"{SITE_BASE_URL}/offers/{item['id']}/"


def _count_recent_posts(platform_history: dict[str, str], hours: int = 24) -> int:
    cutoff = datetime.now(UTC) - timedelta(hours=hours)
    count = 0
    for ts_str in platform_history.values():
        try:
            ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
            if ts >= cutoff:
                count += 1
        except ValueError:
            continue
    return count


def _select_items(
    items: list[dict[str, Any]],
    platform_history: dict[str, str],
    limit: int,
    require_image: bool = False,
) -> list[dict[str, Any]]:
    if limit <= 0:
        return []

    fresh: list[dict[str, Any]] = []
    evergreen: list[dict[str, Any]] = []
    evergreen_cutoff = datetime.now(UTC) - timedelta(days=EVERGREEN_DAYS)

    for item in items:
        item_id = str(item.get("id", "")).strip()
        if not item_id:
            continue
        if require_image and not str(item.get("image", "")).startswith("http"):
            continue

        last_posted = platform_history.get(item_id)
        if not last_posted:
            fresh.append(item)
        else:
            try:
                ts = datetime.fromisoformat(last_posted.replace("Z", "+00:00"))
                if ts <= evergreen_cutoff:
                    evergreen.append(item)
            except ValueError:
                continue

    selected = fresh[:limit]
    if len(selected) < limit:
        selected.extend(evergreen[: limit - len(selected)])
    return selected


def _format_price_line(item: dict[str, Any]) -> str:
    sale = float(item.get("sale_price", 0.0))
    orig = float(item.get("original_price", 0.0))
    disc = int(item.get("discount_percent", 0))
    if sale == 0.0:
        if orig > 0:
            return f"FREE (was ${orig:.2f})"
        return "100% FREE"
    if orig > sale:
        return f"${sale:.2f} (was ${orig:.2f} | -{disc}%)"
    if disc > 0:
        return f"Save {disc}%"
    return "Verified Deal"


def _build_telegram_message(item: dict[str, Any]) -> str:
    cat = str(item.get("category", "deal")).upper()
    title = html.escape(str(item.get("title", "")))
    store = html.escape(str(item.get("store", "")))
    price_line = html.escape(_format_price_line(item))
    url = _offer_url(item)

    lines = [
        f"🔥 <b>[{cat}] {title}</b>",
        f"🏪 Store: {store}",
        f"💰 Price: <b>{price_line}</b>",
    ]
    if _has_real_code(item.get("coupon_code")):
        code = html.escape(str(item["coupon_code"]).strip())
        lines.append(f"🎟 Code: <code>{code}</code>")
    if item.get("is_historical_low") and float(item.get("sale_price", 0.0)) > 0:
        lines.append("📉 Historical Low Price")
    lines.append(f'\n👉 <a href="{url}">Claim Deal on HonestValueRadar</a>')
    return "\n".join(lines)


def _build_x_text(item: dict[str, Any]) -> str:
    title = str(item.get("title", "")).strip()
    store = str(item.get("store", "")).strip()
    price_line = _format_price_line(item)
    url = _offer_url(item)

    code_part = ""
    if _has_real_code(item.get("coupon_code")):
        code_part = f" | Code: {str(item['coupon_code']).strip()}"

    body = f"{title} ({store}) — {price_line}{code_part}"
    if len(body) > 220:
        body = body[:217].rstrip() + "..."
    return f"{body}\n\n{url}"


def _build_pinterest_text(item: dict[str, Any]) -> str:
    title = str(item.get("title", "")).strip()
    store = str(item.get("store", "")).strip()
    price_line = _format_price_line(item)
    desc = str(item.get("description", "")).strip()
    url = _offer_url(item)

    parts = [f"{title} — {price_line} at {store}."]
    if _has_real_code(item.get("coupon_code")):
        parts.append(f"Use code: {str(item['coupon_code']).strip()}.")
    if desc:
        parts.append(desc[:180])
    parts.append(f"Get it here: {url}")
    return " ".join(parts)[:480]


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
        LOGGER.info("Telegram 24h limit reached (%d/%d).", recent, DAILY_LIMITS["telegram"])
        return 0

    candidates = _select_items(items, tg_hist, quota, require_image=False)
    if not candidates:
        LOGGER.info("No eligible items for Telegram.")
        return 0

    sent = 0
    now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    api_url = f"https://api.telegram.org/bot{token}/sendMessage"

    for item in candidates:
        payload = {
            "chat_id": chat_id,
            "text": _build_telegram_message(item),
            "parse_mode": "HTML",
            "disable_web_page_preview": False,
        }
        try:
            resp = _http_post_json(api_url, payload)
            if resp.get("ok"):
                tg_hist[item["id"]] = now_iso
                sent += 1
                LOGGER.info("Telegram published: %s", item["id"])
            else:
                LOGGER.warning("Telegram rejected %s: %s", item["id"], resp)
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


def _buffer_create_post(
    api_key: str,
    channel_id: str,
    text: str,
    image_url: str | None = None,
    link_url: str | None = None,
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
    post_input: dict[str, Any] = {
        "channelId": channel_id,
        "text": text,
        "schedulingType": "automatic",
        "mode": "addToQueue",
    }
    if image_url:
        post_input["assets"] = {"images": [{"url": image_url}]}
    if link_url:
        post_input["metadata"] = {"pinterest": {"url": link_url}}

    data = _buffer_graphql(api_key, mutation, {"input": post_input})
    result = data.get("createPost", {})
    if "message" in result:
        raise RuntimeError(f"Buffer createPost error: {result['message']}")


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
                _buffer_create_post(api_key, channels["x"], _build_x_text(item))
                x_hist[item["id"]] = now_iso
                sent += 1
                LOGGER.info("Buffer (X) queued: %s", item["id"])
            except RuntimeError as exc:
                LOGGER.error("Buffer (X) error for %s: %s", item["id"], exc)

    if pin_quota > 0 and "pinterest" in channels:
        for item in _select_items(items, pin_hist, pin_quota, require_image=True):
            try:
                _buffer_create_post(
                    api_key,
                    channels["pinterest"],
                    _build_pinterest_text(item),
                    image_url=str(item.get("image", "")),
                    link_url=_offer_url(item),
                )
                pin_hist[item["id"]] = now_iso
                sent += 1
                LOGGER.info(
                    "Buffer (Pinterest - %s) queued: %s",
                    PINTEREST_BOARD_MAP.get(item.get("category", ""), "General"),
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
        LOGGER.info("Done: Telegram=%d, Buffer=%d. History updated.", tg_sent, buf_sent)
    else:
        LOGGER.info("Early-exit: no new posts published.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
