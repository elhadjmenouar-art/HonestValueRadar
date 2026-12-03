import logging
import os
import re
import time
from typing import Any

import requests
from tenacity import retry, stop_after_attempt, wait_exponential

LOGGER = logging.getLogger(__name__)
HEADERS = {"User-Agent": "HonestValueRadarBot/1.0 (+https://github.com)"}

BLOCKED_PROGRAM_TERMS = (
    "casino",
    "gambl",
    "betting",
    "poker",
    "slot",
    "adult",
    "erotic",
    "dating",
    "18+",
    "alcohol",
    "wine",
    "beer",
    "vodka",
    "whisky",
    "liquor",
    "tobacco",
    "vape",
    "cbd",
    "loan",
    "payday",
    "credit card",
    "forex",
    "binary",
)


def _parse_price(value: Any) -> float:
    if isinstance(value, (int, float)):
        return max(0.0, float(value))
    match = re.search(r"(\d+(?:\.\d+)?)", str(value or ""))
    return float(match.group(1)) if match else 0.0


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


def _is_clean_program(camp: dict[str, Any]) -> bool:
    cats = camp.get("categories") or []
    cat_names = " ".join(
        str(c.get("name", "")) for c in cats if isinstance(c, dict)
    )
    haystack = " ".join(
        [
            str(camp.get("name", "")),
            str(camp.get("description", "")),
            cat_names,
        ]
    ).lower()
    return not any(term in haystack for term in BLOCKED_PROGRAM_TERMS)


def _fetch_coupon_campaigns(
    token_url: str,
    client_id: str,
    secret: str,
    timeout: int,
) -> dict[int, dict[str, Any]]:
    try:
        token_resp = requests.post(
            token_url,
            auth=(client_id, secret),
            data={
                "grant_type": "client_credentials",
                "client_id": client_id,
                "scope": "coupons",
            },
            headers=HEADERS,
            timeout=timeout,
        )
        token_resp.raise_for_status()
        token = token_resp.json().get("access_token")
        if not token:
            return {}
        payload = _http_get(
            "https://api.admitad.com/coupons/",
            timeout=timeout,
            params={"limit": 100, "offset": 0},
            headers={"Authorization": f"Bearer {token}"},
        )
        items = payload.get("results", []) if isinstance(payload, dict) else []
        found: dict[int, dict[str, Any]] = {}
        for item in items:
            camp = item.get("campaign")
            if isinstance(camp, dict) and camp.get("id"):
                camp_id = int(camp["id"])
                if camp_id not in found and _is_clean_program(camp):
                    found[camp_id] = camp
        LOGGER.info(
            "Admitad live coupons scan found %d clean programs with coupons.",
            len(found),
        )
        return found
    except Exception as exc:
        LOGGER.info("Admitad public coupons scan skipped: %s", exc)
        return {}


def _auto_join_admitad_programs(
    token_url: str,
    client_id: str,
    secret: str,
    website_id: str,
    timeout: int,
    max_joins: int = 5,
    max_attempts: int = 8,
    max_active: int = 25,
) -> int:
    try:
        token_resp = requests.post(
            token_url,
            auth=(client_id, secret),
            data={
                "grant_type": "client_credentials",
                "client_id": client_id,
                "scope": (
                    "advcampaigns advcampaigns_for_website "
                    "manage_advcampaigns"
                ),
            },
            headers=HEADERS,
            timeout=timeout,
        )
        token_resp.raise_for_status()
        token = token_resp.json().get("access_token")
        if not token:
            return 0
        auth_headers = {"Authorization": f"Bearer {token}"}
        connected_url = (
            f"https://api.admitad.com/advcampaigns/website/{website_id}/"
        )
        connected_payload = _http_get(
            connected_url,
            timeout=timeout,
            params={"limit": 100, "offset": 0},
            headers=auth_headers,
        )
        connected_list = (
            connected_payload.get("results", [])
            if isinstance(connected_payload, dict)
            else []
        )
        connected_ids = {
            int(c["id"])
            for c in connected_list
            if isinstance(c, dict) and c.get("id")
        }
        active_count = sum(
            1
            for c in connected_list
            if str(c.get("connection_status") or "").lower() == "active"
        )
        if active_count >= max_active or len(connected_ids) >= max_active * 2:
            LOGGER.info(
                "Admitad already has %d active (%d total) programs; "
                "auto-join skipped.",
                active_count,
                len(connected_ids),
            )
            return 0

        coupon_camps = _fetch_coupon_campaigns(
            token_url, client_id, secret, timeout
        )
        catalog_payload = _http_get(
            "https://api.admitad.com/advcampaigns/",
            timeout=timeout,
            params={"limit": 100, "offset": 0},
            headers=auth_headers,
        )
        campaigns = (
            catalog_payload.get("results", [])
            if isinstance(catalog_payload, dict)
            else []
        )
        LOGGER.info(
            "Admitad catalog scanned %d programs (%d active, %d connected).",
            len(campaigns),
            active_count,
            len(connected_ids),
        )

        candidates: list[dict[str, Any]] = []
        seen_ids: set[int] = set()
        for camp in campaigns:
            raw_id = camp.get("id")
            if not raw_id:
                continue
            camp_id = int(raw_id)
            if camp_id in connected_ids or camp_id in seen_ids:
                continue
            if str(camp.get("status") or "active").lower() != "active":
                continue
            conn_status = str(camp.get("connection_status") or "").lower()
            if conn_status in {"active", "pending", "declined"}:
                continue
            if not _is_clean_program(camp):
                continue
            seen_ids.add(camp_id)
            candidates.append(camp)

        # Add clean programs with active coupons even if outside first 100
        for camp_id, camp in coupon_camps.items():
            if camp_id in connected_ids or camp_id in seen_ids:
                continue
            seen_ids.add(camp_id)
            candidates.append(camp)

        # Priority: has live coupons first, then instant approval
        candidates.sort(
            key=lambda c: (
                int(c.get("id", 0)) not in coupon_camps,
                bool(c.get("moderation", False)),
            )
        )

        budget = min(max_joins, max_active - active_count)
        joined = 0
        attempts = 0
        req_headers = {**HEADERS, **auth_headers}
        for camp in candidates:
            if joined >= budget or attempts >= max_attempts:
                break
            camp_id = int(camp["id"])
            if attempts > 0:
                time.sleep(2.0)
            attempts += 1
            attach_url = (
                f"https://api.admitad.com/advcampaigns/"
                f"{camp_id}/attach/{website_id}/"
            )
            resp = requests.post(
                attach_url, headers=req_headers, timeout=timeout
            )
            if resp.ok:
                joined += 1
                LOGGER.info(
                    "Admitad attached program %s (%s).",
                    camp_id,
                    camp.get("name", ""),
                )
            elif resp.status_code == 429:
                LOGGER.warning(
                    "Admitad rate limit (HTTP 429) hit on %s; "
                    "stopping attach loop: %s",
                    camp_id,
                    resp.text[:160],
                )
                break
            else:
                LOGGER.warning(
                    "Admitad attach failed for %s: HTTP %s (%s)",
                    camp_id,
                    resp.status_code,
                    resp.text[:160],
                )
        LOGGER.info(
            "Admitad auto-joined %d clean programs in %d attempts.",
            joined,
            attempts,
        )
        if joined > 0:
            time.sleep(2.0)
        return joined
    except Exception as exc:
        LOGGER.warning("Admitad auto-join skipped due to error: %s", exc)
        return 0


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
                        f"Verified price drop on {store_map[store_id]}."
                    ),
                    "rating": rating,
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
    _auto_join_admitad_programs(
        cfg["token_url"], client_id, secret, website_id, timeout
    )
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
            results.append(
                {
                    "id": f"adm_{item.get('id', '')}",
                    "source": "admitad",
                    "category": "coupon",
                    "title": item.get("name", ""),
                    "store": store_name,
                    "url": url,
                    "image": item.get("image") or "",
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


def fetch_all_sources(
    apis_cfg: dict[str, Any], rules_cfg: dict[str, Any]
) -> list[dict[str, Any]]:
    apis = apis_cfg.get("apis", {})
    store_map = rules_cfg.get("trusted_cheapshark_stores", {})
    collected: list[dict[str, Any]] = []
    collected.extend(fetch_gamerpower(apis.get("gamerpower", {})))
    collected.extend(fetch_cheapshark(apis.get("cheapshark", {}), store_map))
    collected.extend(fetch_admitad(apis.get("admitad", {})))
    return collected
