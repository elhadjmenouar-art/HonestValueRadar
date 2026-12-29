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

_FM_DATE_RE = re.compile(r'^date:\s*"?([^"\n]+)"?', re.MULTILINE)


def _page_freshness_key(index_md: Path) -> str:
    try:
        head = index_md.read_text(encoding="utf-8")[:500]
        m = _FM_DATE_RE.search(head)
        return m.group(1).strip() if m else ""
    except OSError:
        return ""


def _sorted_hub_urls(base: str, section_dir: Path, prefix: str) -> list[str]:
    if not section_dir.exists():
        return []
    found: list[tuple[str, str]] = []
    for entry in section_dir.iterdir():
        idx = entry / "_index.md"
        if entry.is_dir() and idx.exists():
            found.append((_page_freshness_key(idx), f"{base}/{prefix}/{entry.name}/"))
    # Newest updated hubs first; deterministic alphabetical tie-breaker
    found.sort(key=lambda pair: (pair[0], pair[1]), reverse=True)
    return [u for _, u in found]


def collect_indexable_urls(base_url: str, content_dir: Path = CONTENT_DIR) -> list[str]:
    base = base_url.rstrip("/")
    urls = [
        f"{base}/",
        f"{base}/compare/",
        *_sorted_hub_urls(base, content_dir / "compare", "compare"),
        f"{base}/coupons/",
        f"{base}/ai-saas/",
        f"{base}/stores/",
        *_sorted_hub_urls(base, content_dir / "stores", "stores"),
        f"{base}/deals/",
        f"{base}/freebies/",
        f"{base}/courses/",
        f"{base}/earn/",
        f"{base}/transparency/",
    ]
    return urls


def submit_indexnow(config_file: Path = CONFIG_FILE) -> int:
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
    url_list = collect_indexable_urls(base_url)
    payload = {
        "host": host,
        "key": key,
        "keyLocation": f"{base_url}/{key_filename}",
        "urlList": url_list[:10000],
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
            LOGGER.info("IndexNow submitted %d URLs (HTTP %s).", len(url_list), getattr(resp, "status", 200))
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
