import json
from pathlib import Path

from stage2_brain.processor import (
    OUTPUT_FILE,
    contains_banned,
    is_expired,
    validate_and_filter,
)
from stage3_site.build_content import build_site

ROOT_DIR = Path(__file__).resolve().parent.parent
PUBLIC_DIR = ROOT_DIR / "stage3_site/public"


def test_config_files_valid() -> None:
    apis = json.loads(
        (ROOT_DIR / "config/apis.json").read_text(encoding="utf-8")
    )
    rules = json.loads(
        (ROOT_DIR / "config/rules.json").read_text(encoding="utf-8")
    )
    assert "apis" in apis
    assert "banned_keywords" in rules
    assert len(rules["banned_keywords"]) > 0


def test_ethical_filter_precision() -> None:
    banned = ["casino", "bet", "adult"]
    assert contains_banned("Best Online Casino Bonus", banned) is True
    assert contains_banned("Sports Bet Offer", banned) is True
    assert contains_banned("Bethesda Action Game", banned) is False


def test_expiration_checker() -> None:
    assert is_expired("2020-01-01 00:00:00") is True
    assert is_expired("2099-12-31 23:59:59") is False
    assert is_expired("N/A") is False
    assert is_expired(None) is False


def test_validate_and_filter_guard() -> None:
    rules = {
        "min_discount_percent": 40,
        "banned_keywords": ["casino", "alcohol"],
    }
    history: dict[str, float] = {}
    sample = [
        {
            "id": "1",
            "source": "gamerpower",
            "category": "freebie",
            "title": "Free Indie Puzzle Game",
            "store": "Steam",
            "url": "https://store.steampowered.com/app/1",
            "original_price": 19.99,
            "sale_price": 0.0,
            "discount_percent": 100,
            "end_date": "N/A",
            "description": "Free to keep forever.",
        },
        {
            "id": "2",
            "source": "cheapshark",
            "category": "deal",
            "title": "Top Strategy Game",
            "store": "GOG",
            "url": "https://www.gog.com/game/1",
            "original_price": 30.0,
            "sale_price": 9.0,
            "discount_percent": 70,
            "end_date": None,
            "description": "Verified drop.",
        },
        {
            "id": "3",
            "source": "admitad",
            "category": "coupon",
            "title": "Casino Free Spins",
            "store": "BadSite",
            "url": "https://example.com/bad",
            "original_price": 0.0,
            "sale_price": 0.0,
            "discount_percent": 50,
            "end_date": None,
            "description": "Banned content.",
        },
        {
            "id": "4",
            "source": "cheapshark",
            "category": "deal",
            "title": "Broken URL Deal",
            "store": "Steam",
            "url": "not-a-valid-url",
            "original_price": 20.0,
            "sale_price": 5.0,
            "discount_percent": 75,
            "end_date": None,
            "description": "Should drop.",
        },
    ]
    cleaned = validate_and_filter(sample, rules, history)
    assert len(cleaned) == 2
    assert cleaned[0]["category"] == "freebie"
    assert cleaned[1]["is_historical_low"] is True


def test_site_builder_unit(tmp_path: Path) -> None:
    sample_data = {
        "updated_at": "2026-11-25T12:00:00Z",
        "total_items": 1,
        "counts": {"freebies": 1, "deals": 0, "coupons": 0},
        "items": [
            {
                "id": "gp_99",
                "source": "gamerpower",
                "category": "freebie",
                "title": "Test: Free Puzzle",
                "store": "Steam",
                "url": "https://store.steampowered.com/",
                "original_price": 15.0,
                "sale_price": 0.0,
                "discount_percent": 100,
                "coupon_code": "",
                "end_date": "N/A",
                "description": "Free game.",
                "rating": None,
                "is_historical_low": True,
                "verified_at": "2026-11-25T12:00:00Z",
            }
        ],
    }
    data_file = tmp_path / "verified_data.json"
    data_file.write_text(json.dumps(sample_data), encoding="utf-8")
    out_dir = tmp_path / "content"
    rc = build_site(ROOT_DIR / "config/apis.json", data_file, out_dir)
    assert rc == 0
    assert (out_dir / "_index.md").exists()
    assert (out_dir / "earn/_index.md").exists()
    assert (out_dir / "offers/gp_99.md").exists()


def test_generated_data_and_site_if_present() -> None:
    if not OUTPUT_FILE.exists():
        return
    rules = json.loads(
        (ROOT_DIR / "config/rules.json").read_text(encoding="utf-8")
    )
    data = json.loads(OUTPUT_FILE.read_text(encoding="utf-8"))
    min_items = int(rules.get("min_valid_items_to_publish", 5))
    assert data["total_items"] >= min_items
    banned = rules["banned_keywords"]
    for item in data["items"]:
        blob = f"{item['title']} {item['description']} {item['store']}"
        assert not contains_banned(blob, banned)

    if PUBLIC_DIR.exists():
        required_pages = [
            "index.html",
            "freebies/index.html",
            "deals/index.html",
            "coupons/index.html",
            "earn/index.html",
            "transparency/index.html",
        ]
        for rel in required_pages:
            page = PUBLIC_DIR / rel
            assert page.exists(), f"Missing built page: {rel}"
            assert page.stat().st_size > 500
