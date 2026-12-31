import json
import logging
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, HttpUrl, ValidationError, field_validator

from stage1_fetch.fetchers import (
    _extract_coupon_discount_label,
    _is_direct_campaign_url,
    _parse_coupon_discount_percent,
    fetch_all_sources,
)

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
HISTORY_SERIES_FILE = DATA_DIR / "price_history_series.json"
MAX_SERIES_POINTS = 16

NO_CODE_VALUES = {"", "NOT REQUIRED", "NONE", "N/A", "NO CODE", "AUTO", "-"}

COUPON_PERCENT_PATTERN = re.compile(
    r"(?:(?:save|up\s+to|get|extra|enjoy)\s*)?(\d{1,2})\s*%\s*(?:off|discount|savings?)?"
    r"|(?:save|up\s+to|extra)\s+(\d{1,2})\s*%",
    re.IGNORECASE,
)

COUPON_VALUE_OFFER_PATTERN = re.compile(
    r"(?:\$|€|£)\s*\d+(?:\.\d+)?\s*(?:off|discount)"
    r"|\b\d+(?:\.\d+)?\s*(?:eur|usd|gbp)\s*(?:off|discount)"
    r"|\bsave\s*(?:\$|€|£)\s*\d+(?:\.\d+)?"
    r"|\bfree\s+(?:trial|month|months|plan|gift|course|license|ai\s+minutes?|minutes?)\b"
    r"|\bbonus\s+months?\b"
    r"|\bbuy\s+\d+\s+get\s+\d+\b",
    re.IGNORECASE,
)

REGIONAL_TITLE_PREFIX_PATTERN = re.compile(
    r"^\s*[\[\(]?(?:AU|NZ|HU|IL|PL|IT|ES|FR|DE|BR|MX|JP|KR|TR|RU|UA|KZ|SA|AE|CL|CO|AR|CZ|RO|SK|PT|NL|BE|SE|NO|DK|FI|GR|BG|HR|IN)\b[\]\)]?(?:\s*[:\-–—|/]|\s+)"
)

GENERIC_JUNK_COUPON_PATTERNS = (
    r"home\s*page\s*\(\s*smart\s*links?\s*\)",
    r"\bsmart\s*links?\b",
    r"^\s*best\s+aliexpress\s*$",
    r"^\s*us\s+warehouse\s+products?!?\s*$",
    r"^\s*home\s*page\s*$",
)

OUTDATED_DEVICE_PATTERNS = (
    r"\bredmagic\s*[56789](?:\s*pro|\s*s|\+)?\b",
    r"\biphone\s*1[0-4](?:\s*pro|\s*max|\s*mini|\s*plus)?\b",
    r"\bgalaxy\s*s2[0-3](?:\s*ultra|\s*plus|\+)?\b",
    r"\bxiaomi\s*mi\s*(?:[89]|10|11)\b",
)

MAX_PRACTICE_TESTS_TOTAL = 1
MAX_MS_PRACTICE_TESTS = 1
MAX_MICROSOFT_COURSES = 4
DEFAULT_MAX_COUPONS_PER_STORE = 3

PRACTICE_TEST_PATTERN = re.compile(
    r"\b("
    r"practice\s+tests?|practice\s+exams?|exam\s+prep|"
    r"mock\s+tests?|mock\s+exams?|sample\s+questions?|"
    r"exam\s+questions?|\d+\+?\s+questions?"
    r")\b",
    re.IGNORECASE,
)

MICROSOFT_COURSE_PATTERN = re.compile(
    r"\b("
    r"microsoft|azure|power\s+platform|power\s+bi|microsoft\s+fabric|"
    r"(?:az|dp|pl|sc|ms|mb|md|ai)-\d{3}"
    r")\b",
    re.IGNORECASE,
)

LOCAL_COUPON_PATTERNS = (
    r"円",
    r"\bjpy\b",
    r"\bmx\$\b|\bmxn\b",
    r"₴|\buah\b",
    r"\bpln\b|\bzł\b",
    r"₪|\bils\b",
    r"₹|\binr\b",
    r"\br\$\b|\b(brl|rub|try|krw|clp|cop|ars|sar|aed)\b",
    r"\b(jp|mx|ua|kz|pl|il|br|es|fr|de|ru|it|tr|kr|cl|co|ar|sa|ae|hu)\s+(codes?|only|users?)\b",
    r"\b(?:first\s+order\s+in|only\s+in|valid\s+in)\s+(?:poland|turkey|brazil|mexico|russia|ukraine|israel|japan|korea|india|spain|italy|hungary)\b",
    r"\b(?:poland|polish|turkey|turkish|russia|russian|ukraine|ukrainian|brazil|brazilian)\b",
    r"\bonly\s+valid\s+in\s+specific\s+sites\b",
    r"\bspecific\s+(?:countries|regions|sites)\s+only\b",
    r"\bregion(?:al)?\s+only\b",
    r"\ball\s+vevor\s+eu\s+products\b",
)

NON_ENGLISH_TEXT_PATTERNS = (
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
    r"\bcurso\s+de\b|\baprende\s+a\b|\bespa[nñ]ol\b|\bportugu[eê]s\b|\bt[uü]rk[cç]e\b|\bdeutsch\b|\bfran[cç]ais\b",
    r"\bindirim(?:ler|leri|li)?\b",
    r"\bvaran\b",
    r"\bpromosyon(?:\s+kodu)?\b",
    r"\bgerekmez\b",
    r"\bücretsiz\b|\bucretsiz\b",
    r"\bs[uü]per\s+indirim",
    r"\bf[iı]rsat(?:lar)?\b",
    r"\bkupon(?:lar|u)?\b",
    r"%\s*\d+\s*['’`]?[ea]\s+varan",
    r"\bf[uü]r\b",
    r"\bprojektleiter\b",
    r"\bintelligenz\b",
    r"\bguia\s+pr[aá]tico\b",
    r"\bboas\s+pr[aá]ticas\b",
    r"\bseguran[cç]a\b",
    r"\bgest[aã]o\s+de\b",
    r"\bcom\s+ia\b",
    r"\bpara\s+o\b",
    r"\bh[oọ]c\s+ti[eế]ng\b",
    r"\bti[eế]ng\s+anh\b",
    r"\bth[uự]c\s+t[eế]\b",
    r"\bh[oộ]i\s+tho[aạ]i\b",
    r"\bbelajar\s+bahasa\b",
    r"\bbahasa\s+inggris\b",
    r"\bmelalui\b",
    r"\bdialog\s+nyata\b",
    r"[\u0102\u0103\u0110\u0111\u0128\u0129\u0168\u0169\u01A0\u01A1\u01AF\u01B0\u1EA0-\u1EF9]",
    r"[\u0900-\u097F]",
    r"\bkh[oó]a\s+h[oọ]c\b|\bmi[eễ]n\s+ph[ií]\b|\bl[aậ]p\s+tr[iì]nh\b|\bd[aà]nh\s+cho\b",
    r"\bkursus\b|\bpelatihan\b",
    r"\blernen\s+mit\b|\bechten\s+dialogen\b|\bchinesisch\b|\bt[uü]rkisch\b",
    r"\baprende\b|\bdi[aá]logos\s+reales\b|\bchino\s+mandar[ií]n\b",
    r"\bresposta\s+a\b|\bcom\s+a\b",
    r"\bapprenez\b|\bavec\s+des\b|\bmesurer\s+et\b|\bbiais\s+et\b|\bdi[aá]logues?\s+r[eé]els\b",
    r"\bimpara\b|\battraverso\b|\bdialoghi\b",
)

COURSE_TOPIC_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "AI & Data",
        (
            "ai",
            "chatgpt",
            "llm",
            "machine learning",
            "deep learning",
            "data science",
            "data analyst",
            "data engineer",
            "analytics",
            "power bi",
            "fabric",
            "tableau",
            "prompt",
            "generative",
            "openai",
            "nlp",
            "pytorch",
            "tensorflow",
            "copilot",
            "rag",
        ),
    ),
    (
        "Programming",
        (
            "python",
            "javascript",
            "typescript",
            "java",
            "c++",
            "c#",
            "react",
            "node",
            "sql",
            "postgresql",
            "psql",
            "mysql",
            "mongodb",
            "cosmos db",
            "database",
            "web dev",
            "html",
            "css",
            "coding",
            "programming",
            "django",
            "flutter",
            "git",
            "rust",
            "golang",
            "php",
            "laravel",
            "kotlin",
            "swift",
            "developer",
            "power platform",
            "api",
        ),
    ),
    (
        "Cybersecurity",
        (
            "cyber",
            "security",
            "ethical hacking",
            "penetration",
            "network",
            "linux",
            "aws",
            "azure",
            "cloud",
            "devops",
            "docker",
            "kubernetes",
            "comptia",
            "cissp",
        ),
    ),
    (
        "Design & Video",
        (
            "design",
            "photoshop",
            "figma",
            "ui",
            "ux",
            "canva",
            "video",
            "premiere",
            "blender",
            "3d",
            "illustrator",
            "after effects",
            "photography",
        ),
    ),
    (
        "Business & Marketing",
        (
            "marketing",
            "seo",
            "business",
            "finance",
            "excel",
            "accounting",
            "sales",
            "management",
            "pmp",
            "ecommerce",
            "shopify",
            "copywriting",
            "startup",
            "investing",
            "hr",
        ),
    ),
    (
        "Personal Growth",
        (
            "emotional intelligence",
            "marriage",
            "premarital",
            "relationship",
            "parenting",
            "mindset",
            "communication",
            "confidence",
            "productivity",
            "leadership",
            "wellness",
            "meditation",
            "psychology",
            "habits",
            "career",
            "interview",
            "coaching",
            "public speaking",
            "personal development",
            "self-improvement",
            "happiness",
            "english",
            "language",
        ),
    ),
    (
        "IT & Tech",
        (
            "microsoft",
            "office",
            "windows",
            "hardware",
            "helpdesk",
            "sap",
            "oracle",
            "itil",
            "system admin",
        ),
    ),
)

SOFTWARE_TOPIC_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "AI & Video",
        (
            "invideo",
            "filmora",
            "capcut",
            "retouch4me",
            "lumo",
            "ai",
            "video",
            "converter",
            "editor",
            "audio",
            "homestyler",
            "vectorstock",
            "3d",
            "design",
            "photo",
            "wondershare",
        ),
    ),
    (
        "VPN & Security",
        (
            "vpn",
            "nord",
            "nordvpn",
            "proton",
            "hide expert",
            "hidemyname",
            "turbovpn",
            "netwall",
            "clevguard",
            "norton",
            "antivirus",
            "keeper",
            "password",
            "privacy",
            "firewall",
            "malware",
            "security",
        ),
    ),
    (
        "Hosting & Cloud",
        (
            "hostinger",
            "hyperhost",
            "namecheap",
            "cloud",
            "pcloud",
            "hosting",
            "domain",
            "server",
        ),
    ),
    (
        "Backup & Utilities",
        (
            "parallels",
            "tapfiliate",
            "2ndnumber",
            "backup",
            "recovery",
            "cleaner",
            "partition",
            "driver",
            "disk",
            "pdf",
            "office",
            "wps",
            "utility",
            "system",
            "sync",
        ),
    ),
)


_TITLE_EMPTY_WRAPPERS_RE = re.compile(r"\(\s*\)|\[\s*\]|\"\s*\"|'\s*'|“\s*”|‘\s*’")
_TITLE_SPACE_BEFORE_PUNCT_RE = re.compile(r"\s+([,;:])")
_TITLE_GRAMMAR_FIXES: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"\ball\s+product\b(?!\s+(?:lines?|types?|pages?|tiers?|keys?|ranges?|reviews?|categories|bundles?|updates?|demos?|trials?|features?))",
            re.IGNORECASE,
        ),
        "all products",
    ),
    (re.compile(r"\bfor\s+all\s+plan\b", re.IGNORECASE), "for all plans"),
    (re.compile(r"\bon\s+all\s+order\b", re.IGNORECASE), "on all orders"),
    (re.compile(r"\bon\s+all\s+item\b", re.IGNORECASE), "on all items"),
)


def _match_phrase_case(match: re.Match[str], replacement: str) -> str:
    src = match.group(0)
    if src.isupper():
        return replacement.upper()
    if src and src[0].isupper():
        return replacement[0].upper() + replacement[1:]
    return replacement


_TITLE_TRAILING_PUNCT_RE = re.compile(r"[\s:\-–—|/,;]+$")


def clean_offer_title(value: Any) -> str:
    """Strip empty parentheses/quotes, collapse extra spaces, trim trailing punctuation, and fix minor pluralization typos."""
    cleaned = " ".join(str(value or "").split())
    if not cleaned:
        return ""
    cleaned = _TITLE_EMPTY_WRAPPERS_RE.sub(" ", cleaned)
    for pat, repl in _TITLE_GRAMMAR_FIXES:
        cleaned = pat.sub(lambda m, r=repl: _match_phrase_case(m, r), cleaned)
    cleaned = _TITLE_SPACE_BEFORE_PUNCT_RE.sub(r"\1", cleaned)
    cleaned = " ".join(cleaned.split())
    cleaned = _TITLE_TRAILING_PUNCT_RE.sub("", cleaned)
    while cleaned.endswith(".") and not re.search(r"\b[A-Z]\.$", cleaned):
        cleaned = _TITLE_TRAILING_PUNCT_RE.sub("", cleaned[:-1])
    return cleaned


class VerifiedItem(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    source: str = Field(min_length=1, max_length=32)
    category: str = Field(pattern=r"^(freebie|deal|coupon|course|software)$")
    title: str = Field(min_length=3, max_length=200)
    store: str = Field(min_length=2, max_length=120)
    url: HttpUrl
    image: str = ""
    original_price: float = Field(ge=0.0)
    sale_price: float = Field(ge=0.0)
    discount_percent: int = Field(ge=0, le=100)
    discount_label: str = ""
    coupon_code: str = ""
    end_date: str | None = None
    description: str = ""
    rating: int | None = Field(default=None, ge=0, le=100)
    is_historical_low: bool = False
    verified_at: str
    topic: str = ""
    extra_meta: str = ""
    price_delta: str = ""

    @field_validator("title", mode="before")
    @classmethod
    def clean_title(cls, value: Any) -> str:
        return clean_offer_title(value)[:195]

    @field_validator(
        "store", "coupon_code", "discount_label", "topic", "extra_meta", mode="before"
    )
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


def _extract_discount_from_text(text: str) -> int:
    best = 0
    for match in COUPON_PERCENT_PATTERN.finditer(text or ""):
        raw_val = match.group(1) or match.group(2)
        if not raw_val:
            continue
        val = int(raw_val)
        if 1 <= val <= 99 and val > best:
            best = val
    return best


def _is_strong_coupon(
    raw: dict[str, Any],
    effective_discount: int,
    min_coupon_discount: int,
    discount_label: str = "",
) -> bool:
    blob = f"{raw.get('title', '')} {raw.get('description', '')}"
    has_value_offer = bool(COUPON_VALUE_OFFER_PATTERN.search(blob))
    if effective_discount >= min_coupon_discount:
        return True
    if has_value_offer:
        return True
    if discount_label and not re.fullmatch(r"[1-4]%\s*OFF", discount_label, re.IGNORECASE):
        return True
    # Only keep a coded coupon with <min_coupon_discount if it at least offers >=5%
    if _has_real_code(raw.get("coupon_code")) and effective_discount >= 5:
        return True
    return False


def _is_generic_or_outdated_coupon(raw: dict[str, Any]) -> bool:
    if str(raw.get("category", "")) != "coupon":
        return False
    title = str(raw.get("title", "")).strip()
    desc = str(raw.get("description", "")).strip()
    blob = f"{title} {desc}"
    if any(re.search(pat, title, re.IGNORECASE) for pat in GENERIC_JUNK_COUPON_PATTERNS):
        return True
    if any(re.search(pat, blob, re.IGNORECASE) for pat in OUTDATED_DEVICE_PATTERNS):
        return True
    return False


def _store_key(raw_store: Any) -> str:
    cleaned = re.sub(
        r"\s+(?:Many\s+GEOs?|WW|Global|US|UK|EU)$",
        "",
        str(raw_store or "").strip(),
        flags=re.IGNORECASE,
    )
    return cleaned.strip().lower() or "official store"


def _content_signature(item: dict[str, Any]) -> tuple[Any, ...]:
    return (
        item.get("category", ""),
        item.get("title", ""),
        item.get("store", ""),
        str(item.get("url", "")),
        float(item.get("original_price", 0.0)),
        float(item.get("sale_price", 0.0)),
        int(item.get("discount_percent", 0)),
        item.get("discount_label", ""),
        item.get("coupon_code", ""),
        item.get("end_date") or "",
        item.get("description", ""),
        item.get("image", ""),
    )


def _is_practice_test_course(item: dict[str, Any]) -> bool:
    if str(item.get("category", "")) != "course":
        return False
    title = str(item.get("title", ""))
    return bool(PRACTICE_TEST_PATTERN.search(title))


def _is_microsoft_course(item: dict[str, Any]) -> bool:
    if str(item.get("category", "")) != "course":
        return False
    title = str(item.get("title", ""))
    return bool(MICROSOFT_COURSE_PATTERN.search(title))


def _is_unwanted_language(raw: dict[str, Any]) -> bool:
    cat = str(raw.get("category", ""))
    src = str(raw.get("source", "")).strip().lower()
    if cat not in {"coupon", "course", "software"} and src != "takedeals":
        return False
    title_str = str(raw.get("title", ""))
    blob = " ".join(
        [
            title_str,
            str(raw.get("description", "")),
        ]
    )
    if cat == "coupon":
        if REGIONAL_TITLE_PREFIX_PATTERN.search(title_str):
            return True
        if any(
            re.search(pat, blob, re.IGNORECASE) for pat in LOCAL_COUPON_PATTERNS
        ):
            return True
    return any(
        re.search(pat, blob, re.IGNORECASE) for pat in NON_ENGLISH_TEXT_PATTERNS
    )


def _infer_topic(raw: dict[str, Any]) -> str:
    cat = str(raw.get("category", ""))
    text = f"{raw.get('title', '')} {raw.get('topic', '')} {raw.get('store', '')}".lower()
    if cat == "course":
        for label, keys in COURSE_TOPIC_RULES:
            if any(
                re.search(rf"(?<!\w){re.escape(k)}(?!\w)", text) for k in keys
            ):
                return label
        return "General Skills"
    if cat == "software":
        for label, keys in SOFTWARE_TOPIC_RULES:
            if any(
                re.search(rf"(?<!\w){re.escape(k)}(?!\w)", text) for k in keys
            ):
                return label
        return "Productivity"
    if cat == "deal":
        return str(raw.get("topic") or "Games").strip()
    return str(raw.get("topic", "")).strip()


def _record_price_point(
    price_series: dict[str, list[dict[str, Any]]],
    hist_key: str,
    sale_price: float,
    now_iso: str,
) -> None:
    if sale_price <= 0:
        return
    rounded = round(float(sale_price), 2)
    pts = price_series.get(hist_key)
    if not isinstance(pts, list):
        pts = []
    day = now_iso[:10]
    if pts:
        last = pts[-1] if isinstance(pts[-1], dict) else {}
        last_p = round(float(last.get("p", -1.0)), 2)
        last_day = str(last.get("t", ""))[:10]
        if last_p == rounded and last_day == day:
            return
    pts.append({"t": now_iso, "p": rounded})
    price_series[hist_key] = pts[-MAX_SERIES_POINTS:]


def _build_price_delta_summary(
    raw_series: Any,
    sale_price: float,
) -> str:
    """Return a concise 1-line price-delta trust cue when 3+ distinct price points exist."""
    if not isinstance(raw_series, list):
        return ""
    prices: list[float] = []
    for entry in raw_series:
        raw_val = entry.get("p") if isinstance(entry, dict) else entry
        try:
            val = round(float(raw_val), 2)
        except (TypeError, ValueError):
            continue
        if val > 0:
            prices.append(val)
    if len(prices) < 3 or len(set(prices)) < 3:
        return ""
    low_p = min(prices)
    high_p = max(prices)
    if high_p <= low_p:
        return ""
    if round(float(sale_price), 2) <= low_p:
        return f"Down from ${high_p:.2f} · Lowest in {len(prices)} checks"
    return f"Low ${low_p:.2f} · High ${high_p:.2f} ({len(prices)} checks)"


_PERCENT_NUM_RE = re.compile(r"\b(\d{1,3})\s*%")
_CURRENCY_NUM_RE = re.compile(r"(?:[$€£]\s*(\d+(?:\.\d{1,2})?))")
NEAR_DUPLICATE_THRESHOLD = 88.0


def _fuzzy_title_score(norm_a: str, norm_b: str) -> float:
    try:
        from rapidfuzz import fuzz  # type: ignore[import-untyped]

        return float(fuzz.token_set_ratio(norm_a, norm_b))
    except ImportError:
        import difflib

        tokens_a = set(norm_a.split())
        tokens_b = set(norm_b.split())
        if not tokens_a or not tokens_b:
            return 0.0
        inter = " ".join(sorted(tokens_a & tokens_b))
        if not inter:
            return 0.0
        cand_a = " ".join(sorted(tokens_a))
        cand_b = " ".join(sorted(tokens_b))
        return 100.0 * max(
            difflib.SequenceMatcher(None, inter, cand_a).ratio(),
            difflib.SequenceMatcher(None, inter, cand_b).ratio(),
        )


def _is_near_duplicate_title(
    norm_a: str,
    norm_b: str,
    item_a: dict[str, Any],
    item_b: dict[str, Any],
) -> bool:
    if len(norm_a) < 12 or len(norm_b) < 12:
        return False
    if len(norm_a.split()) < 2 or len(norm_b.split()) < 2:
        return False
    raw_a = str(item_a.get("title", ""))
    raw_b = str(item_b.get("title", ""))
    pct_a = set(_PERCENT_NUM_RE.findall(raw_a))
    pct_b = set(_PERCENT_NUM_RE.findall(raw_b))
    if pct_a and pct_b and pct_a != pct_b:
        return False
    cur_a = set(_CURRENCY_NUM_RE.findall(raw_a))
    cur_b = set(_CURRENCY_NUM_RE.findall(raw_b))
    if cur_a and cur_b and cur_a != cur_b:
        return False
    return _fuzzy_title_score(norm_a, norm_b) >= NEAR_DUPLICATE_THRESHOLD


def _item_quality_rank(item: dict[str, Any]) -> tuple[Any, ...]:
    cat = str(item.get("category", ""))
    return (
        0 if (cat != "coupon" or _has_real_code(item.get("coupon_code"))) else 1,
        -int(item.get("discount_percent", 0) or 0),
        0 if str(item.get("discount_label", "")).strip() else 1,
        0 if str(item.get("description", "")).strip() else 1,
        0 if str(item.get("image", "")).strip() else 1,
        -int(item.get("rating") or 0),
        str(item.get("id", "")),
    )


def validate_and_filter(
    raw_items: list[dict[str, Any]],
    rules_cfg: dict[str, Any],
    price_history: dict[str, float],
    prev_items_by_id: dict[str, dict[str, Any]] | None = None,
    price_series: dict[str, list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    banned = rules_cfg.get("banned_keywords", [])
    min_discount = int(rules_cfg.get("min_discount_percent", 40))
    min_coupon_discount = int(rules_cfg.get("min_coupon_discount_percent", 15))
    min_course_rating = int(rules_cfg.get("min_course_rating", 84))
    max_coupons_per_store = int(
        rules_cfg.get("max_coupons_per_store", DEFAULT_MAX_COUPONS_PER_STORE)
    )
    now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    exact_idx: dict[tuple[str, str, str], int] = {}
    store_buckets: dict[tuple[str, str], list[tuple[str, int]]] = {}
    verified: list[dict[str, Any]] = []
    prev_map = prev_items_by_id or {}

    practice_tests_count = 0
    ms_practice_count = 0
    ms_courses_count = 0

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
        if _is_unwanted_language(raw):
            continue
        if _is_generic_or_outdated_coupon(raw):
            continue
        if not _is_direct_campaign_url(raw.get("url")):
            continue
        if is_expired(raw.get("end_date")):
            continue

        category = str(raw.get("category", ""))
        orig_price = float(raw.get("original_price", 0.0))
        sale_price = float(raw.get("sale_price", 0.0))
        discount = int(raw.get("discount_percent", 0))
        disc_label = str(raw.get("discount_label", "") or "").strip()

        if category == "deal" and (
            discount < min_discount or sale_price > orig_price
        ):
            continue
        if category == "course":
            if sale_price > 0.01:
                continue
            raw_rating = raw.get("rating")
            if raw_rating is not None and int(raw_rating) < min_course_rating:
                continue
        if category == "coupon":
            title_s = str(raw.get("title", ""))
            desc_s = str(raw.get("description", ""))
            # Defensively re-sanitize flat-currency / unit discounts
            discount = _parse_coupon_discount_percent(
                raw.get("discount_percent"), title_s, desc_s
            )
            if not disc_label:
                disc_label = _extract_coupon_discount_label(
                    "", title_s, desc_s, discount
                )
            if not _is_strong_coupon(
                raw, discount, min_coupon_discount, disc_label
            ):
                continue

        is_pt = _is_practice_test_course(raw)
        is_ms = _is_microsoft_course(raw)
        norm_title = re.sub(
            r"[^a-z0-9]+", " ", str(raw.get("title", "")).lower()
        ).strip()
        store_norm = str(raw.get("store", "")).strip().lower()
        dedup_key = (category, norm_title, store_norm)
        store_bucket_key = (category, _store_key(raw.get("store")))

        hist_key = f"{dedup_key[1]}::{dedup_key[2]}"
        price_delta = ""
        if sale_price == 0.0:
            is_low = True
        else:
            prev_low = price_history.get(hist_key)
            if prev_low is None or sale_price <= prev_low:
                is_low = True
                price_history[hist_key] = sale_price
            else:
                is_low = False
            if price_series is not None and category == "deal":
                _record_price_point(price_series, hist_key, sale_price, now_iso)
                price_delta = _build_price_delta_summary(
                    price_series.get(hist_key), sale_price
                )

        candidate = dict(raw)
        candidate["discount_percent"] = discount
        candidate["discount_label"] = disc_label
        candidate["is_historical_low"] = is_low
        candidate["verified_at"] = now_iso
        candidate["topic"] = _infer_topic(candidate)
        candidate["price_delta"] = price_delta

        try:
            item = VerifiedItem(**candidate)
        except ValidationError:
            continue

        item_dict = item.model_dump(mode="json")
        # Preserve previous verified_at when offer content is unchanged (protects sitemap lastmod)
        prev_item = prev_map.get(item_dict["id"])
        if prev_item and prev_item.get("verified_at"):
            if _content_signature(prev_item) == _content_signature(item_dict):
                item_dict["verified_at"] = str(prev_item["verified_at"])

        # Exact-title duplicate check (keep higher-value / better-verified entry)
        existing_pos = exact_idx.get(dedup_key)
        if existing_pos is not None:
            if _item_quality_rank(item_dict) < _item_quality_rank(verified[existing_pos]):
                verified[existing_pos] = item_dict
            continue

        # Cross-network near-duplicate title check (RapidFuzz token_set_ratio)
        matched_pos: int | None = None
        for other_norm, other_pos in store_buckets.get(store_bucket_key, ()):
            if _is_near_duplicate_title(
                norm_title, other_norm, item_dict, verified[other_pos]
            ):
                matched_pos = other_pos
                break
        if matched_pos is not None:
            if _item_quality_rank(item_dict) < _item_quality_rank(verified[matched_pos]):
                verified[matched_pos] = item_dict
                exact_idx[dedup_key] = matched_pos
            continue

        if category == "course":
            if is_pt and practice_tests_count >= MAX_PRACTICE_TESTS_TOTAL:
                continue
            if is_pt and is_ms and ms_practice_count >= MAX_MS_PRACTICE_TESTS:
                continue
            if is_ms and ms_courses_count >= MAX_MICROSOFT_COURSES:
                continue
            if is_pt:
                practice_tests_count += 1
                if is_ms:
                    ms_practice_count += 1
            if is_ms:
                ms_courses_count += 1

        new_pos = len(verified)
        verified.append(item_dict)
        exact_idx[dedup_key] = new_pos
        store_buckets.setdefault(store_bucket_key, []).append((norm_title, new_pos))

    priority = {"freebie": 0, "coupon": 1, "course": 2, "software": 3, "deal": 4}
    verified.sort(
        key=lambda x: (
            priority.get(x["category"], 9),
            0
            if (x["category"] != "coupon" or _has_real_code(x.get("coupon_code")))
            else 1,
            1 if _is_practice_test_course(x) else 0,
            -(x["rating"] or 0) if x["category"] == "course" else -x["discount_percent"],
            0 if x.get("discount_label") else 1,
            0 if x.get("description") else 1,
            -x["discount_percent"],
            -(x["rating"] or 0),
        )
    )

    if max_coupons_per_store > 0:
        store_counts: dict[str, int] = {}
        capped: list[dict[str, Any]] = []
        for entry in verified:
            if entry["category"] == "coupon":
                skey = _store_key(entry.get("store"))
                cnt = store_counts.get(skey, 0)
                if cnt >= max_coupons_per_store:
                    continue
                store_counts[skey] = cnt + 1
            capped.append(entry)
        verified = capped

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


MAX_FALLBACK_AGE_HOURS = 48
PER_SOURCE_DROP_THRESHOLD = 0.5
PER_SOURCE_MIN_PREV_ITEMS = 4


def _is_fresh_for_fallback(item: dict[str, Any], now_dt: datetime) -> bool:
    """Keep end_date-less fallback items only within MAX_FALLBACK_AGE_HOURS so dead offers age out."""
    if item.get("end_date"):
        return not is_expired(item.get("end_date"))
    verified_raw = str(item.get("verified_at") or "").strip()
    if not verified_raw:
        return True
    try:
        parsed = datetime.fromisoformat(verified_raw.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        age_hours = (now_dt - parsed.astimezone(UTC)).total_seconds() / 3600.0
        return age_hours <= MAX_FALLBACK_AGE_HOURS
    except ValueError:
        return True


def apply_per_source_fallback(
    verified_items: list[dict[str, Any]],
    prev_items: list[dict[str, Any]],
    banned_keywords: list[str],
    drop_ratio_threshold: float = PER_SOURCE_DROP_THRESHOLD,
    min_prev_items: int = PER_SOURCE_MIN_PREV_ITEMS,
    max_coupons_per_store: int = DEFAULT_MAX_COUPONS_PER_STORE,
    now_dt: datetime | None = None,
) -> list[dict[str, Any]]:
    """Log and preserve previous non-expired items per source on 0-item outages or >50% sharp drops."""
    if not prev_items:
        return verified_items
    ref_now = now_dt or datetime.now(UTC)
    result = list(verified_items)

    cur_counts: dict[str, int] = {}
    prev_by_src: dict[str, list[dict[str, Any]]] = {}
    seen_ids: set[str] = set()
    seen_keys: set[tuple[str, str, str]] = set()
    coupon_store_counts: dict[str, int] = {}

    for item in result:
        src = str(item.get("source") or "").strip().lower()
        if src:
            cur_counts[src] = cur_counts.get(src, 0) + 1
        iid = str(item.get("id") or "")
        if iid:
            seen_ids.add(iid)
        norm_title = re.sub(r"[^a-z0-9]+", " ", str(item.get("title", "")).lower()).strip()
        seen_keys.add((str(item.get("category", "")), norm_title, _store_key(item.get("store"))))
        if item.get("category") == "coupon":
            skey = _store_key(item.get("store"))
            coupon_store_counts[skey] = coupon_store_counts.get(skey, 0) + 1

    for prev in prev_items:
        if not isinstance(prev, dict):
            continue
        src = str(prev.get("source") or "").strip().lower()
        if src:
            prev_by_src.setdefault(src, []).append(prev)

    for src, prev_rows in sorted(prev_by_src.items()):
        prev_cnt = len(prev_rows)
        cur_cnt = cur_counts.get(src, 0)
        is_outage = cur_cnt == 0
        is_sharp_drop = (
            prev_cnt >= min_prev_items
            and cur_cnt < prev_cnt * (1.0 - drop_ratio_threshold)
        )
        if not (is_outage or is_sharp_drop):
            continue

        restored: list[dict[str, Any]] = []
        for cand in prev_rows:
            if not _is_fresh_for_fallback(cand, ref_now):
                continue
            blob = f"{cand.get('title', '')} {cand.get('description', '')} {cand.get('store', '')}"
            if contains_banned(blob, banned_keywords):
                continue
            if _is_unwanted_language(cand) or _is_generic_or_outdated_coupon(cand):
                continue
            iid = str(cand.get("id") or "")
            if iid and iid in seen_ids:
                continue
            norm_title = re.sub(r"[^a-z0-9]+", " ", str(cand.get("title", "")).lower()).strip()
            skey = _store_key(cand.get("store"))
            dedup_key = (str(cand.get("category", "")), norm_title, skey)
            if dedup_key in seen_keys:
                continue
            if cand.get("category") == "coupon" and max_coupons_per_store > 0:
                if coupon_store_counts.get(skey, 0) >= max_coupons_per_store:
                    continue
                coupon_store_counts[skey] = coupon_store_counts.get(skey, 0) + 1
            if iid:
                seen_ids.add(iid)
            seen_keys.add(dedup_key)
            restored.append(cand)

        if is_outage:
            LOGGER.warning(
                "Source '%s' returned 0 items (was %d); preserving %d non-expired previous items.",
                src,
                prev_cnt,
                len(restored),
            )
        else:
            LOGGER.warning(
                "Source '%s' dropped sharply (%d -> %d, >%d%% loss); preserving %d non-expired previous items.",
                src,
                prev_cnt,
                cur_cnt,
                int(drop_ratio_threshold * 100),
                len(restored),
            )
        result.extend(restored)

    return result


def run_pipeline() -> int:
    apis_cfg = _load_json(CONFIG_DIR / "apis.json")
    rules_cfg = _load_json(CONFIG_DIR / "rules.json")
    price_history = _load_json(HISTORY_FILE, default={})
    price_series = _load_json(HISTORY_SERIES_FILE, default={})
    if not isinstance(price_series, dict):
        price_series = {}
    prev_payload = _load_json(OUTPUT_FILE, default={})
    prev_items = prev_payload.get("items", []) if isinstance(prev_payload, dict) else []
    prev_items_by_id = {
        str(i.get("id")): i for i in prev_items if isinstance(i, dict) and i.get("id")
    }

    raw_items = fetch_all_sources(apis_cfg, rules_cfg)
    verified_items = validate_and_filter(
        raw_items,
        rules_cfg,
        price_history,
        prev_items_by_id=prev_items_by_id,
        price_series=price_series,
    )

    # Per-source drop/outage guard (prevents one source from masking another source's sharp drop)
    verified_items = apply_per_source_fallback(
        verified_items,
        prev_items,
        banned_keywords=rules_cfg.get("banned_keywords", []),
        max_coupons_per_store=int(
            rules_cfg.get("max_coupons_per_store", DEFAULT_MAX_COUPONS_PER_STORE)
        ),
    )

    # Last-known-good per-category fallback for transient upstream feed outages
    for cat in ("course", "software", "freebie", "coupon", "deal"):
        if any(i["category"] == cat for i in verified_items):
            continue
        fallback = [
            i
            for i in prev_items
            if i.get("category") == cat
            and not is_expired(i.get("end_date"))
            and not contains_banned(
                f"{i.get('title', '')} {i.get('description', '')} {i.get('store', '')}",
                rules_cfg.get("banned_keywords", []),
            )
        ]
        if fallback:
            LOGGER.warning(
                "Category '%s' returned 0 items; preserving %d non-expired previous items.",
                cat,
                len(fallback),
            )
            verified_items.extend(fallback)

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
            "courses": sum(
                1 for i in verified_items if i["category"] == "course"
            ),
            "software": sum(
                1 for i in verified_items if i["category"] == "software"
            ),
        },
        "items": verified_items,
    }

    _save_json(HISTORY_FILE, price_history)
    _save_json(HISTORY_SERIES_FILE, price_series)
    _save_json(OUTPUT_FILE, output_payload)
    LOGGER.info(
        "Success: saved %d verified items (%s).",
        len(verified_items),
        output_payload["counts"],
    )
    return 0


if __name__ == "__main__":
    sys.exit(run_pipeline())
