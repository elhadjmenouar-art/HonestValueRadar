import json
import logging
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, HttpUrl, ValidationError, field_validator

from stage1_fetch.fetchers import fetch_all_sources

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
LOGGER = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT_DIR / "config"
DATA_DIR = ROOT_DIR / "data"
OUTPUT_FILE = DATA_DIR / "verified_data.json"
HISTORY_FILE = DATA_DIR / "price_history.json"

NO_CODE_VALUES = {"", "NOT REQUIRED", "NONE", "N/A", "NO CODE", "AUTO", "-"}

LOCAL_COUPON_PATTERNS = (
    r"円",
    r"\bjpy\b",
    r"\bmx\$\b|\bmxn\b",
    r"₴|\buah\b",
    r"\bpln\b|\bzł\b",
    r"₪|\bils\b",
    r"₹|\binr\b",
    r"\br\$\b|\b(brl|rub|try|krw|clp|cop|ars|sar|aed)\b",
    r"\b(jp|mx|ua|kz|pl|il|br|es|fr|de|ru|it|tr|kr|cl|co|ar|sa|ae)\s+(codes?|only|users?)\b",
)

NON_ENGLISH_COUPON_PATTERNS = (
    r"[\u0400-\u04FF]",
    r"[\u3040-\u30FF\u4E00-\u9FFF\uAC00-\uD7AF]",
    r"[\u0590-\u05FF\u0600-\u06FF\u0370-\u03FF\u0E00-\u0E7F]",
    r"[¡¿]",
    r"\bsuper\s+ofertas\b",
    r"\bdescuentos?\b",
    r"\bmejores\s+marcas\b",
    r"\bprecio\s+m[aá]s\s+bajo\b",
    r"\benv[ií]o\s+gratis\b",
    r"\bcupones?\b|\bc[oó]digo\s+promocional\b",
    r"\bhasta\s+\d+%",
    r"\bdo\s+brasil\b|\bpara\s+o\s+brasil\b",
    r"\bvendedores\s+locais\b|\bentrega\s+expressa\b",
    r"\bfrete\s+gr[aá]tis\b|\bdesconto\b|\bcupom\b",
    r"\bcodes?\s+promo\b|\br[eé]duction\b|\blivraison\s+gratuite\b",
    r"\bjusqu['’][aà]\b|\bremise\b",
    r"\bgutschein\b|\brabatt(?:code)?\b|\bversandkostenfrei\b|\bbis\s+zu\s+\d+%",
    r"\bsconto\b|\bspedizione\s+gratuita\b|\bcodice\s+sconto\b",
)


class VerifiedItem(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    source: str = Field(min_length=1, max_length=32)
    category: str = Field(pattern=r"^(freebie|deal|coupon)$")
    title: str = Field(min_length=3, max_length=200)
    store: str = Field(min_length=2, max_length=120)
    url: HttpUrl
    image: str = ""
    original_price: float = Field(ge=0.0)
    sale_price: float = Field(ge=0.0)
    discount_percent: int = Field(ge=0, le=100)
    coupon_code: str = ""
    end_date: str | None = None
    description: str = ""
    rating: int | None = Field(default=None, ge=0, le=100)
    is_historical_low: bool = False
    verified_at: str

    @field_validator("title", mode="before")
    @classmethod
    def clean_title(cls, value: Any) -> str:
        return " ".join(str(value or "").split())[:195]

    @field_validator("store", "coupon_code", mode="before")
    @classmethod
    def clean_meta(cls, value: Any) -> str:
        return str(value or "").strip()[:115]

    @field_validator("image", mode="before")
    @classmethod
    def clean_image(cls, value: Any) -> str:
        img = str(value or "").strip()[:500]
        if img.startswith(("https://", "http://")):
            return img
        return ""

    @field_validator("description", mode="before")
    @classmethod
    def clean_description(cls, value: Any) -> str:
        return " ".join(str(value or "").split())[:240]


def is_expired(date_str: str | None) -> bool:
    if not date_str:
        return False
    cleaned = date_str.strip()
    if cleaned.upper() in {"N/A", "NONE", ""}:
        return False
    iso_str = cleaned.replace("Z", "+00:00")
    parsed: datetime | None = None
    try:
        parsed = datetime.fromisoformat(iso_str)
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                parsed = datetime.strptime(cleaned, fmt).replace(tzinfo=UTC)
                break
            except ValueError:
                continue
    if parsed is None:
        return False
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed < datetime.now(UTC)


def contains_banned(text: str, banned_words: list[str]) -> bool:
    lowered = text.lower()
    for word in banned_words:
        pattern = rf"\b{re.escape(word.lower())}\b"
        if re.search(pattern, lowered):
            return True
    return False


def _has_real_code(code: Any) -> bool:
    return str(code or "").strip().upper() not in NO_CODE_VALUES


def _is_unwanted_coupon(raw: dict[str, Any]) -> bool:
    if str(raw.get("category", "")) != "coupon":
        return False
    blob = " ".join(
        [
            str(raw.get("title", "")),
            str(raw.get("description", "")),
        ]
    )
    if any(re.search(pat, blob, re.IGNORECASE) for pat in LOCAL_COUPON_PATTERNS):
        return True
    return any(
        re.search(pat, blob, re.IGNORECASE)
        for pat in NON_ENGLISH_COUPON_PATTERNS
    )


def validate_and_filter(
    raw_items: list[dict[str, Any]],
    rules_cfg: dict[str, Any],
    price_history: dict[str, float],
) -> list[dict[str, Any]]:
    banned = rules_cfg.get("banned_keywords", [])
    min_discount = int(rules_cfg.get("min_discount_percent", 40))
    now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    seen_keys: set[tuple[str, str, str]] = set()
    verified: list[dict[str, Any]] = []

    for raw in raw_items:
        text_blob = " ".join(
            [
                str(raw.get("title", "")),
                str(raw.get("description", "")),
                str(raw.get("store", "")),
            ]
        )
        if contains_banned(text_blob, banned):
            continue
        if _is_unwanted_coupon(raw):
            continue
        if is_expired(raw.get("end_date")):
            continue

        category = str(raw.get("category", ""))
        orig_price = float(raw.get("original_price", 0.0))
        sale_price = float(raw.get("sale_price", 0.0))
        discount = int(raw.get("discount_percent", 0))

        if category == "deal" and (
            discount < min_discount or sale_price > orig_price
        ):
            continue

        dedup_key = (
            category,
            str(raw.get("title", "")).strip().lower(),
            str(raw.get("store", "")).strip().lower(),
        )
        if dedup_key in seen_keys:
            continue

        hist_key = f"{dedup_key[1]}::{dedup_key[2]}"
        if sale_price == 0.0:
            is_low = True
        else:
            prev_low = price_history.get(hist_key)
            if prev_low is None or sale_price <= prev_low:
                is_low = True
                price_history[hist_key] = sale_price
            else:
                is_low = False

        candidate = dict(raw)
        candidate["is_historical_low"] = is_low
        candidate["verified_at"] = now_iso

        try:
            item = VerifiedItem(**candidate)
        except ValidationError:
            continue

        seen_keys.add(dedup_key)
        verified.append(item.model_dump(mode="json"))

    priority = {"freebie": 0, "coupon": 1, "deal": 2}
    verified.sort(
        key=lambda x: (
            priority.get(x["category"], 9),
            0
            if (x["category"] != "coupon" or _has_real_code(x.get("coupon_code")))
            else 1,
            -x["discount_percent"],
        )
    )
    return verified


def _load_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default if default is not None else {}
    return json.loads(path.read_text(encoding="utf-8"))


def _save_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".tmp")
    tmp_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    tmp_path.replace(path)


def run_pipeline() -> int:
    apis_cfg = _load_json(CONFIG_DIR / "apis.json")
    rules_cfg = _load_json(CONFIG_DIR / "rules.json")
    price_history = _load_json(HISTORY_FILE, default={})

    raw_items = fetch_all_sources(apis_cfg, rules_cfg)
    verified_items = validate_and_filter(raw_items, rules_cfg, price_history)

    min_required = int(rules_cfg.get("min_valid_items_to_publish", 5))
    if len(verified_items) < min_required:
        LOGGER.error(
            "Guard triggered: only %d items (min %d). Keeping previous data.",
            len(verified_items),
            min_required,
        )
        return 1

    output_payload = {
        "updated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total_items": len(verified_items),
        "counts": {
            "freebies": sum(
                1 for i in verified_items if i["category"] == "freebie"
            ),
            "deals": sum(1 for i in verified_items if i["category"] == "deal"),
            "coupons": sum(
                1 for i in verified_items if i["category"] == "coupon"
            ),
        },
        "items": verified_items,
    }

    _save_json(HISTORY_FILE, price_history)
    _save_json(OUTPUT_FILE, output_payload)
    LOGGER.info(
        "Success: saved %d verified items (%s).",
        len(verified_items),
        output_payload["counts"],
    )
    return 0


if __name__ == "__main__":
    sys.exit(run_pipeline())
