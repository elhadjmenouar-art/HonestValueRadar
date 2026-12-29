import hashlib
import json
import logging
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
LOGGER = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = ROOT_DIR / "config/apis.json"
CONTENT_DIR = ROOT_DIR / "stage3_site/content"
STATE_FILE = ROOT_DIR / "data/indexnow_state.json"

_FM_DATE_RE = re.compile(r'^date:\s*"?([^"\n]+)"?', re.MULTILINE)


def _page_freshness_key(index_md: Path) -> str:
    try:
        head = index_md.read_text(encoding="utf-8")[:500]
        m = _FM_DATE_RE.search(head)
        return m.group(1).strip() if m else ""
    except OSError:
        return ""


def _compute_page_fingerprint(index_md: Path) -> str:
    """Return a stable SHA-256 fingerprint of a page's frontmatter + body content."""
    if not index_md.exists():
        return ""
    try:
        raw = index_md.read_text(encoding="utf-8")
    except OSError:
        return ""
    normalized = "\n".join(line.rstrip() for line in raw.splitlines()).strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


def _sorted_hub_entries(
    base: str, section_dir: Path, prefix: str
) -> list[tuple[str, Path]]:
    if not section_dir.exists():
        return []
    found: list[tuple[str, str, Path]] = []
    for entry in section_dir.iterdir():
        idx = entry / "_index.md"
        if entry.is_dir() and idx.exists():
            found.append((_page_freshness_key(idx), f"{base}/{prefix}/{entry.name}/", idx))
    # Newest updated hubs first; deterministic alphabetical tie-breaker
    found.sort(key=lambda tup: (tup[0], tup[1]), reverse=True)
    return [(u, idx) for _, u, idx in found]


def collect_url_fingerprints(
    base_url: str, content_dir: Path = CONTENT_DIR
) -> list[tuple[str, str]]:
    """Return ordered (canonical_url, content_hash) pairs without UTM or query params."""
    base = base_url.rstrip("/")
    pairs: list[tuple[str, Path]] = [
        (f"{base}/", content_dir / "_index.md"),
        (f"{base}/compare/", content_dir / "compare/_index.md"),
        *_sorted_hub_entries(base, content_dir / "compare", "compare"),
        (f"{base}/coupons/", content_dir / "coupons/_index.md"),
        (f"{base}/ai-saas/", content_dir / "ai-saas/_index.md"),
        (f"{base}/stores/", content_dir / "stores/_index.md"),
        *_sorted_hub_entries(base, content_dir / "stores", "stores"),
        (f"{base}/deals/", content_dir / "deals/_index.md"),
        (f"{base}/freebies/", content_dir / "freebies/_index.md"),
        (f"{base}/courses/", content_dir / "courses/_index.md"),
        (f"{base}/earn/", content_dir / "earn/_index.md"),
        (f"{base}/transparency/", content_dir / "transparency/_index.md"),
    ]
    return [(url, _compute_page_fingerprint(md_path)) for url, md_path in pairs]


def collect_indexable_urls(base_url: str, content_dir: Path = CONTENT_DIR) -> list[str]:
    return [url for url, _ in collect_url_fingerprints(base_url, content_dir)]


def _load_indexnow_state(state_file: Path = STATE_FILE) -> dict[str, str]:
    if not state_file.exists():
        return {}
    try:
        raw = json.loads(state_file.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return {str(k): str(v) for k, v in raw.items()}
    except (OSError, json.JSONDecodeError):
        pass
    return {}


def _save_indexnow_state(state: dict[str, str], state_file: Path = STATE_FILE) -> None:
    state_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = state_file.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")
    tmp.replace(state_file)


def filter_changed_urls(
    url_fingerprints: list[tuple[str, str]],
    prev_state: dict[str, str],
) -> list[str]:
    """Return only URLs that are new or whose content fingerprint changed since last submit."""
    changed: list[str] = []
    for url, fp in url_fingerprints:
        if not fp:
            if url not in prev_state:
                changed.append(url)
            continue
        if prev_state.get(url) != fp:
            changed.append(url)
    return changed


def submit_indexnow(
    config_file: Path = CONFIG_FILE,
    content_dir: Path = CONTENT_DIR,
    state_file: Path = STATE_FILE,
) -> int:
    if not config_file.exists():
        return 0
    cfg = json.loads(config_file.read_text(encoding="utf-8"))
    ix = cfg.get("indexing", {}).get("indexnow", {})
    if not ix.get("enabled"):
        LOGGER.info("IndexNow disabled in config/apis.json; skipping.")
        return 0
    env_name = str(ix.get("env_api_key") or "INDEXNOW_KEY")
    key = os.getenv(env_name, "").strip() or str(ix.get("default_key") or "").strip()
    if not key:
        LOGGER.info("IndexNow key missing; skipping.")
        return 0
    if not re.fullmatch(r"[A-Za-z0-9-]{8,128}", key):
        LOGGER.warning("IndexNow key format invalid (expected 8-128 alphanumeric/hyphen chars); skipping.")
        return 0
    key_filename = f"{key}.txt"
    has_key_file = (
        (ROOT_DIR / "stage3_site/public" / key_filename).exists()
        or (ROOT_DIR / "stage3_site/static" / key_filename).exists()
    )
    if not has_key_file:
        LOGGER.warning(
            "IndexNow key file not found in stage3_site/public/ or stage3_site/static/; "
            "ensure the deployed keyLocation matches %s.",
            env_name,
        )

    base_url = str(cfg.get("site_info", {}).get("base_url") or "https://honestvalueradar.com").rstrip("/")
    host = base_url.replace("https://", "").replace("http://", "").split("/", 1)[0]
    url_fps = collect_url_fingerprints(base_url, content_dir)
    prev_state = _load_indexnow_state(state_file)
    changed_urls = filter_changed_urls(url_fps, prev_state)
    if not changed_urls:
        LOGGER.info("IndexNow delta check: 0 changed URLs (of %d); skipping ping.", len(url_fps))
        return 0

    payload = {
        "host": host,
        "key": key,
        "keyLocation": f"{base_url}/{key_filename}",
        "urlList": changed_urls[:10000],
    }
    endpoint = str(ix.get("endpoint") or "https://api.indexnow.org/indexnow")
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            status = getattr(resp, "status", 200)
            LOGGER.info(
                "IndexNow submitted %d changed URLs (of %d total, HTTP %s).",
                len(changed_urls),
                len(url_fps),
                status,
            )
            if int(status) in {200, 202}:
                active_urls = {u for u, _ in url_fps}
                next_state = {u: fp for u, fp in url_fps if fp}
                # Preserve fingerprints only for currently active canonical URLs
                for old_u, old_fp in prev_state.items():
                    if old_u in active_urls and old_u not in next_state:
                        next_state[old_u] = old_fp
                _save_indexnow_state(next_state, state_file)
    except urllib.error.HTTPError as exc:
        body_snip = ""
        try:
            body_snip = exc.read(200).decode("utf-8", errors="ignore").strip()
        except OSError:
            pass
        LOGGER.warning("IndexNow submission rejected (HTTP %s): %s", exc.code, body_snip or exc.reason)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        LOGGER.warning("IndexNow submission skipped due to network error: %s", exc)
    return 0


if __name__ == "__main__":
    sys.exit(submit_indexnow())
