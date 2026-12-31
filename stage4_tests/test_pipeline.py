import json
import re
from pathlib import Path

from stage1_fetch.fetchers import (
    DEFAULT_COURSE_FEEDS,
    _extract_coupon_discount_label,
    _extract_course_image_from_html,
    _extract_direct_udemy_url,
    _fetch_udemy_api_thumbnail,
    _http_get_with_403_fallback,
    _is_genuine_software_giveaway,
    _parse_coupon_discount_percent,
    _parse_rss_date,
    _parse_rss_items,
    _resolve_course_link_and_image,
    _stable_id,
)
from stage2_brain.processor import (
    OUTPUT_FILE,
    _build_price_delta_summary,
    _is_near_duplicate_title,
    _is_unwanted_language,
    _record_price_point,
    apply_per_source_fallback,
    clean_offer_title,
    contains_banned,
    is_expired,
    validate_and_filter,
)
from stage3_site.build_content import (
    _card_html,
    _classify_rss_board,
    _clean_coupon_title,
    _clean_offer_title,
    _course_card_html,
    _interleave_by_store,
    _is_ai_saas_coupon,
    _is_non_english_promo,
    _mark_duplicate_visuals,
    _media_html,
    _price_sparkline_html,
    _render_compare_pin,
    _render_fallback_brand_cover,
    _render_single_pin,
    _saas_card_html,
    _sanitize_promo_title,
    _sort_coupons,
    _upgrade_image_url,
    _wrap_text_to_width,
    _write_redirects_file,
    build_site,
)
from stage3_site.build_content import _slug as site_slug
from stage3_site.site_assets import CSS_BUNDLE, JS_BUNDLE
from stage3_site.submit_indexnow import (
    collect_indexable_urls,
    collect_url_fingerprints,
    filter_changed_urls,
    submit_indexnow,
)
from stage5_social.publisher import (
    SCHEDULE_SLOTS_UTC,
    _add_utm,
    _best_social_image_url,
    _build_pinterest_text,
    _build_telegram_caption,
    _build_x_text,
    _compare_guide_for,
    _destination_url,
    _fetch_buffer_context,
    _is_non_english_item,
    _is_queue_full_error,
    _load_social_state,
    _offer_url,
    _sanitize_title,
    _score_item,
    _select_items,
    _valid_image_url,
    _validate_before_publish,
    _x_weighted_len,
)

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
    assert apis["indexing"]["indexnow"]["enabled"] is True


def test_no_newline_in_site_filenames() -> None:
    for folder in (
        ROOT_DIR / "stage3_site/layouts",
        ROOT_DIR / "stage3_site/static",
    ):
        if not folder.exists():
            continue
        for entry in folder.rglob("*"):
            assert "\n" not in entry.name and "\r" not in entry.name, (
                f"Illegal newline in filename: {entry.name!r}"
            )
    assert (ROOT_DIR / "stage3_site/layouts/partials/extend_head.html").exists()
    assert (
        ROOT_DIR / "stage3_site/static/7f4c9a2e8b1d6f30a5e2c9d4b7a1e8f3.txt"
    ).exists()


def test_deterministic_ids() -> None:
    url = "https://www.udemy.com/course/python-bootcamp/?couponCode=FREE100"
    assert _stable_id("crs_stud", url) == _stable_id("crs_stud", url)
    assert _stable_id("crs_stud", url) != _stable_id("crs_stud", url + "&x=1")


def test_honest_coupon_discount_parsing() -> None:
    assert (
        _parse_coupon_discount_percent(
            "100EUR", "[100EUR OFF!] Roborock Dyad Smart Vacuum Cleaner"
        )
        == 0
    )
    assert (
        _extract_coupon_discount_label(
            "100EUR", "[100EUR OFF!] Roborock Dyad Smart Vacuum Cleaner", "", 0
        )
        == "€100 OFF"
    )
    assert (
        _parse_coupon_discount_percent(
            "80", "Global Version POCO F7 Ultra get $80 off"
        )
        == 0
    )
    assert (
        _extract_coupon_discount_label(
            "80", "Global Version POCO F7 Ultra get $80 off", "", 0
        )
        == "$80 OFF"
    )
    assert (
        _parse_coupon_discount_percent(
            "50", "50 free AI minutes for use in the first month"
        )
        == 0
    )
    assert (
        _extract_coupon_discount_label(
            "50", "50 free AI minutes for use in the first month", "", 0
        )
        == "50 Free AI Mins"
    )
    assert (
        _parse_coupon_discount_percent("25%", "Save 25% on ALL InVideo Plans!")
        == 25
    )
    assert (
        _parse_coupon_discount_percent("30", "30% off CapCut Pro") == 30
    )
    assert (
        _parse_coupon_discount_percent("10", "€10 OFF code*", "orders over €400")
        == 0
    )


def test_software_giveaway_rejects_paid_discounts() -> None:
    assert (
        _is_genuine_software_giveaway(
            "Microsoft Office Home & Business for Mac 2021: Lifetime License (54% discount)",
            "https://sharewareonsale.com/s/microsoft-office-mac-72-discount",
            ["Software"],
            True,
        )
        is False
    )
    assert (
        _is_genuine_software_giveaway(
            "MockGo Jailbreak-Free iPhone GPS Location Spoofer Deal (49% discount)",
            "https://sharewareonsale.com/s/mockgo-49-discount",
            ["iOS"],
            True,
        )
        is False
    )
    assert (
        _is_genuine_software_giveaway(
            "EaseUS Partition Master 100% OFF Giveaway",
            "https://winningpc.com/easeus-giveaway/",
            ["Windows"],
            True,
        )
        is True
    )
    assert (
        _is_genuine_software_giveaway(
            "Ashampoo COLOR #8",
            "https://www.giveawayoftheday.com/ashampoo-color-8/",
            [],
            False,
        )
        is True
    )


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


def test_validate_and_filter_guard_and_new_filters() -> None:
    rules = {
        "min_discount_percent": 40,
        "min_coupon_discount_percent": 15,
        "max_coupons_per_store": 2,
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
        {
            "id": "adm_tr",
            "source": "admitad",
            "category": "coupon",
            "title": "%70`e varan indirimler ve Süper indirimler",
            "store": "AliExpress WW",
            "url": "https://rzekl.com/g/tr/",
            "original_price": 0.0,
            "sale_price": 0.0,
            "discount_percent": 70,
            "end_date": None,
            "description": "Promosyon kodu gerekmez",
        },
        {
            "id": "adm_pl",
            "source": "admitad",
            "category": "coupon",
            "title": "30% discount for First Order in Poland",
            "store": "AliExpress WW",
            "url": "https://rzekl.com/g/pl/",
            "original_price": 0.0,
            "sale_price": 0.0,
            "discount_percent": 30,
            "end_date": None,
            "description": "",
        },
        {
            "id": "adm_smart",
            "source": "admitad",
            "category": "coupon",
            "title": "Home page (Smart links)",
            "store": "AliExpress WW",
            "url": "https://rzekl.com/g/smart/",
            "original_price": 0.0,
            "sale_price": 0.0,
            "discount_percent": 55,
            "end_date": None,
            "description": "promo code is not required",
        },
        {
            "id": "adm_rm9",
            "source": "admitad",
            "category": "coupon",
            "title": "$10 off on REDMAGIC 9 Pro with Gamepad Bundle",
            "store": "Redmagic WW",
            "url": "https://yyczo.com/g/rm9/",
            "original_price": 0.0,
            "sale_price": 0.0,
            "discount_percent": 10,
            "end_date": None,
            "description": "",
        },
        {
            "id": "adm_inv1",
            "source": "admitad",
            "category": "coupon",
            "title": "Save 40% on all InVideo plans",
            "store": "InVideo WW",
            "url": "https://bednari.com/g/1/",
            "original_price": 0.0,
            "sale_price": 0.0,
            "discount_percent": 40,
            "coupon_code": "SAVE40",
            "end_date": None,
            "description": "Applies to annual plans.",
        },
        {
            "id": "adm_inv2",
            "source": "admitad",
            "category": "coupon",
            "title": "Save 30% on InVideo Studio",
            "store": "InVideo WW",
            "url": "https://bednari.com/g/2/",
            "original_price": 0.0,
            "sale_price": 0.0,
            "discount_percent": 30,
            "coupon_code": "SAVE30",
            "end_date": None,
            "description": "Applies to monthly plans.",
        },
        {
            "id": "adm_inv3",
            "source": "admitad",
            "category": "coupon",
            "title": "Save 25% on InVideo",
            "store": "InVideo WW",
            "url": "https://bednari.com/g/3/",
            "original_price": 0.0,
            "sale_price": 0.0,
            "discount_percent": 25,
            "coupon_code": "SAVE25",
            "end_date": None,
            "description": "Third coupon should be capped.",
        },
    ]
    cleaned = validate_and_filter(sample, rules, history)
    ids = [c["id"] for c in cleaned]
    assert "1" in ids
    assert "2" in ids
    assert "adm_tr" not in ids
    assert "adm_pl" not in ids
    assert "adm_smart" not in ids
    assert "adm_rm9" not in ids
    # Per-store cap = 2 for InVideo
    invideo_kept = [c for c in cleaned if "invideo" in c["store"].lower()]
    assert len(invideo_kept) == 2

    # Verify stable verified_at when content signature is unchanged
    prev_item = dict(invideo_kept[0])
    prev_item["verified_at"] = "2026-12-01T00:00:00Z"
    cleaned_again = validate_and_filter(
        sample, rules, {}, prev_items_by_id={prev_item["id"]: prev_item}
    )
    refetched = next(c for c in cleaned_again if c["id"] == prev_item["id"])
    assert refetched["verified_at"] == "2026-12-01T00:00:00Z"


def test_social_url_slug_and_routing() -> None:
    cs_item = {
        "id": "cs_mwGjRgAKr%2B6Y4t",
        "category": "deal",
        "store": "Steam",
        "title": "Top RPG",
        "sale_price": 3.99,
        "original_price": 39.99,
        "discount_percent": 90,
    }
    expected_slug = site_slug(cs_item["id"], 0)
    assert f"/offers/{expected_slug}/" in _offer_url(cs_item)
    assert "utm_source=telegram" in _destination_url(cs_item, "telegram")

    coupon_item = {
        "id": "adm_853295",
        "category": "coupon",
        "store": "Capcut Many Geos",
        "title": "30% off CapCut Pro",
        "coupon_code": "CAPCUTPROMO",
        "discount_percent": 30,
        "discount_label": "30% OFF",
        "description": "Applies to monthly and yearly plans.",
    }
    pin_url = _destination_url(coupon_item, "pinterest")
    x_url = _destination_url(coupon_item, "x")
    assert "/stores/capcut/" in pin_url and "utm_source=pinterest" in pin_url
    assert "/stores/capcut/" in x_url and "utm_source=x" in x_url

    tg_caption = _build_telegram_caption(coupon_item)
    assert "@HonestValueRadarDeals" in tg_caption

    pin_text = _build_pinterest_text(coupon_item)
    assert "http://" not in pin_text and "https://" not in pin_text


def test_no_forced_window_open_in_js() -> None:
    assert "openCodeModal(" in JS_BUNDLE
    assert JS_BUNDLE.count("window.open(") == 1
    assert "if(!ev.isTrusted||isLikelyBot()){return;}" in JS_BUNDLE
    # Show Code reveal handler must only open the modal, never force-open an affiliate URL
    reveal_block = JS_BUNDLE.split("[data-reveal-code]", 1)[1].split("[data-copy]", 1)[0]
    assert "window.open(" not in reveal_block


def test_site_builder_unit(tmp_path: Path) -> None:
    sample_data = {
        "updated_at": "2026-12-24T12:00:00Z",
        "total_items": 2,
        "counts": {"freebies": 1, "deals": 0, "coupons": 1, "courses": 0, "software": 0},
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
                "discount_label": "",
                "coupon_code": "",
                "end_date": "N/A",
                "description": "Free game.",
                "rating": None,
                "is_historical_low": True,
                "verified_at": "2026-12-24T12:00:00Z",
            },
            {
                "id": "adm_777",
                "source": "admitad",
                "category": "coupon",
                "title": "InVideo Annual Discount",
                "store": "InVideo WW",
                "url": "https://bednari.com/g/abc123/?i=3",
                "original_price": 0.0,
                "sale_price": 0.0,
                "discount_percent": 0,
                "discount_label": "50 Free AI Mins",
                "coupon_code": "AI50",
                "end_date": None,
                "description": "Valid for new annual plans.",
                "rating": None,
                "is_historical_low": True,
                "verified_at": "2026-12-24T12:00:00Z",
            },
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
    assert (out_dir / "offers/adm_777.md").exists()

    # Phase 2 & 4 checks on offer page
    adm_page = (out_dir / "offers/adm_777.md").read_text(encoding="utf-8")
    assert "noindex: true" in adm_page
    assert "0% off" not in adm_page.lower()
    assert "/go/adm_777/" in adm_page
    assert "https://bednari.com/g/abc123/" not in adm_page
    assert '"@type": "BreadcrumbList"' in adm_page
    assert '"@type": "Offer"' not in adm_page
    assert "/css/hvr.css" not in adm_page
    assert "@HonestValueRadarDeals" in adm_page

    # Phase 2: _redirects masking + subid
    redirects = (tmp_path / "static/_redirects").read_text(encoding="utf-8")
    assert "/go/adm_777 " in redirects and "subid=site_card_adm_777" in redirects
    assert "/go/adm_777-modal " in redirects and "subid=site_modal_adm_777" in redirects

    # Phase 3: Evergreen Store Hubs
    for brand in ("invideo", "capcut", "aliexpress", "redmagic", "hyperhost", "turbovpn"):
        assert (out_dir / f"stores/{brand}/_index.md").exists()
    assert (out_dir / "stores/_index.md").exists()

    # Social safety check: no placeholder Pinterest/X links by default
    assets = json.loads((tmp_path / "data/hvr_assets.json").read_text(encoding="utf-8"))
    assert assets["same_as"] == ["https://t.me/HonestValueRadarDeals"]
    home_md = (out_dir / "_index.md").read_text(encoding="utf-8")
    assert "hvr-pin-pill" not in home_md
    assert "hvr-x-pill" not in home_md
    assert "HonestValueRdr" not in home_md


def test_course_rss_atom_and_html_hint() -> None:
    atom_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <title>100% Free Python Mastery Course</title>
        <link href="https://example.com/deal/python" />
        <updated>2026-12-24T12:00:00Z</updated>
        <category term="Programming" />
        <content><![CDATA[<p>Enroll at <a href="https://www.udemy.com/course/python-mastery/?couponCode=FREE2026">Udemy</a></p>]]></content>
      </entry>
    </feed>"""
    items = _parse_rss_items(atom_xml)
    assert len(items) == 1
    assert items[0]["link"] == "https://example.com/deal/python"
    assert items[0]["pub_dt"] is not None
    assert _parse_rss_date("2026-12-24T12:00:00Z") is not None
    direct = _extract_direct_udemy_url(
        items[0]["link"], html_hint=items[0]["html_blob"]
    )
    assert "udemy.com/course/python-mastery/" in direct
    assert "couponCode=FREE2026" in direct


def test_ui_polish_css_and_store_cards(tmp_path: Path) -> None:
    assert "white-space: nowrap !important;" in CSS_BUNDLE
    assert ".hvr-verified-pill" in CSS_BUNDLE
    assert ".hvr-pill-monitored" in CSS_BUNDLE
    assert ".hvr-store-card-brand-txt" in CSS_BUNDLE
    assert "border-radius: 22px 22px 0 0;" in CSS_BUNDLE

    data_file = tmp_path / "verified_data.json"
    data_file.write_text(
        json.dumps(
            {
                "updated_at": "2026-12-25T01:00:00Z",
                "items": [
                    {
                        "id": "adm_853295",
                        "source": "admitad",
                        "category": "coupon",
                        "title": "30% off CapCut Pro",
                        "store": "Capcut Many Geos",
                        "url": "https://example.com/g/capcut/?i=3",
                        "original_price": 0.0,
                        "sale_price": 0.0,
                        "discount_percent": 30,
                        "discount_label": "30% OFF",
                        "coupon_code": "CAPCUTPROMO",
                        "end_date": None,
                        "description": "Valid on monthly and yearly plans.",
                        "rating": None,
                        "is_historical_low": True,
                        "verified_at": "2026-12-25T01:00:00Z",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    out_dir = tmp_path / "content"
    assert build_site(ROOT_DIR / "config/apis.json", data_file, out_dir) == 0
    stores_md = (out_dir / "stores/_index.md").read_text(encoding="utf-8")
    assert "hvr-store-card-brand-txt" in stores_md
    assert "hvr-pill-monitored" in stores_md
    assert "1 active" in stores_md


def test_optional_social_profile_urls(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("PINTEREST_PROFILE_URL", "https://www.pinterest.com/RealAccount/")
    monkeypatch.setenv("X_PROFILE_URL", "https://x.com/RealAccount")
    data_file = tmp_path / "verified_data.json"
    data_file.write_text(
        json.dumps({"updated_at": "2026-12-24T12:00:00Z", "items": []}),
        encoding="utf-8",
    )
    out_dir = tmp_path / "content"
    assert build_site(ROOT_DIR / "config/apis.json", data_file, out_dir) == 0
    assets = json.loads((tmp_path / "data/hvr_assets.json").read_text(encoding="utf-8"))
    assert assets["same_as"] == [
        "https://t.me/HonestValueRadarDeals",
        "https://www.pinterest.com/RealAccount/",
        "https://x.com/RealAccount",
    ]
    home_md = (out_dir / "_index.md").read_text(encoding="utf-8")
    assert 'href="https://www.pinterest.com/RealAccount/"' in home_md
    assert 'href="https://x.com/RealAccount"' in home_md


def test_cro_home_empty_hiding_and_compare_hubs(tmp_path: Path) -> None:
    sample_data = {
        "updated_at": "2026-12-25T02:00:00Z",
        "counts": {"freebies": 1, "deals": 0, "coupons": 2, "courses": 0, "software": 0},
        "items": [
            {
                "id": "gp_101",
                "source": "gamerpower",
                "category": "freebie",
                "title": "Free Tactical Game",
                "store": "Epic Games",
                "url": "https://store.epicgames.com/",
                "original_price": 24.99,
                "sale_price": 0.0,
                "discount_percent": 100,
                "discount_label": "",
                "coupon_code": "",
                "end_date": "N/A",
                "description": "Free giveaway.",
                "rating": None,
                "is_historical_low": True,
                "verified_at": "2026-12-25T02:00:00Z",
            },
            {
                "id": "adm_inv_cmp",
                "source": "admitad",
                "category": "coupon",
                "title": "Save 25% on InVideo AI Plans",
                "store": "InVideo WW",
                "url": "https://bednari.com/g/invideo-secret/?i=3",
                "original_price": 0.0,
                "sale_price": 0.0,
                "discount_percent": 25,
                "discount_label": "25% OFF",
                "coupon_code": "INV25",
                "end_date": None,
                "description": "Valid on annual plans.",
                "rating": None,
                "is_historical_low": True,
                "verified_at": "2026-12-25T02:00:00Z",
            },
            {
                "id": "adm_vpn_cmp",
                "source": "admitad",
                "category": "coupon",
                "title": "TurboVPN 24-Month Special Deal",
                "store": "TurboVPN WW",
                "url": "https://turbovpn-aff.example/g/deal/?i=2",
                "original_price": 0.0,
                "sale_price": 0.0,
                "discount_percent": 60,
                "discount_label": "60% OFF",
                "coupon_code": "",
                "end_date": None,
                "description": "Auto-applied multi-year offer.",
                "rating": None,
                "is_historical_low": False,
                "verified_at": "2026-12-25T02:00:00Z",
            },
        ],
    }
    data_file = tmp_path / "verified_data.json"
    data_file.write_text(json.dumps(sample_data), encoding="utf-8")
    out_dir = tmp_path / "content"
    assert build_site(ROOT_DIR / "config/apis.json", data_file, out_dir) == 0

    # Homepage profit-first zones + smart empty-state hiding (courses == 0, deals == 0)
    home_md = (out_dir / "_index.md").read_text(encoding="utf-8")
    assert "hvr-zone-profit" in home_md
    assert "hvr-zone-community" in home_md
    assert "hvr-btn-compare" in home_md
    assert "0 Free" not in home_md
    assert "0 Drops" not in home_md
    assert "Free Courses</span>" not in home_md
    assert "100% Free Courses Today" not in home_md
    # Verify InVideo (25%) + TurboVPN (60%) populate 2 SaaS drops while courses (0) is hidden
    assert "2 Drops</span>" in home_md

    # All 5 /compare/ pages generated
    expected_cmp = (
        "invideo-vs-capcut",
        "turbovpn-vs-nordvpn",
        "hostinger-vs-hyperhost",
        "best-ai-video-tools-deals",
    )
    assert (out_dir / "compare/_index.md").exists()
    for cs in expected_cmp:
        p = out_dir / f"compare/{cs}/_index.md"
        assert p.exists(), f"Missing comparison page: {cs}"
        body = p.read_text(encoding="utf-8")
        assert '"@type": "BreadcrumbList"' in body
        assert '"@type": "FAQPage"' in body
        assert '"@type": "Offer"' not in body
        assert "bednari.com/g/invideo-secret" not in body
        assert "turbovpn-aff.example/g/deal" not in body
        assert "@HonestValueRadarDeals" in body

    # Masked comparison-placement redirects with subid=compare_...
    redirects = (tmp_path / "static/_redirects").read_text(encoding="utf-8")
    assert "/go/adm_inv_cmp-cmp-invideo-vs-capcut " in redirects
    assert "subid=compare_invideo-vs-capcut_adm_inv_cmp" in redirects
    assert "/go/adm_inv_cmp-cmp-best-ai-video-tools-deals " in redirects
    assert "subid=compare_best-ai-video-tools-deals_adm_inv_cmp" in redirects
    assert "/go/adm_vpn_cmp-cmp-turbovpn-vs-nordvpn " in redirects
    assert "subid=compare_turbovpn-vs-nordvpn_adm_vpn_cmp" in redirects

    # Store hub & offer page cross-link to matching /compare/ guides
    invideo_hub = (out_dir / "stores/invideo/_index.md").read_text(encoding="utf-8")
    assert "/compare/invideo-vs-capcut/" in invideo_hub
    invideo_offer = (out_dir / "offers/adm_inv_cmp.md").read_text(encoding="utf-8")
    assert "/compare/invideo-vs-capcut/" in invideo_offer

    # IndexNow includes /compare/ hub and all sub-pages
    ix_urls = collect_indexable_urls("https://honestvalueradar.com", out_dir)
    assert "https://honestvalueradar.com/compare/" in ix_urls
    for cs in expected_cmp:
        assert f"https://honestvalueradar.com/compare/{cs}/" in ix_urls

    # Pure CSS assertions for new CRO classes & reduced motion
    assert ".hvr-zone-profit" in CSS_BUNDLE
    assert ".hvr-btn-compare" in CSS_BUNDLE
    assert ".hvr-cmp-table" in CSS_BUNDLE
    assert "prefers-reduced-motion: reduce" in CSS_BUNDLE


def test_telegram_compare_guide_routing() -> None:
    capcut_item = {
        "id": "adm_853295",
        "category": "coupon",
        "store": "Capcut Many Geos",
        "title": "30% off CapCut Pro",
        "coupon_code": "CAPCUTPROMO",
        "discount_percent": 30,
        "discount_label": "30% OFF",
        "description": "Valid on monthly and yearly plans.",
    }
    guide = _compare_guide_for(capcut_item, utm_source="telegram")
    assert guide is not None
    assert guide[0] == "InVideo vs CapCut"
    assert "/compare/invideo-vs-capcut/" in guide[1]
    assert "utm_source=telegram" in guide[1]
    assert "utm_medium=social" in guide[1]
    assert "utm_campaign=daily_pipeline" in guide[1]

    caption = _build_telegram_caption(capcut_item)
    assert "/compare/invideo-vs-capcut/" in caption
    assert "InVideo vs CapCut" in caption

    ali_item = {
        "id": "adm_ali_1",
        "category": "coupon",
        "store": "AliExpress WW",
        "title": "$10 off orders over $80",
        "coupon_code": "ALI10",
        "discount_percent": 0,
        "discount_label": "$10 OFF",
        "description": "New user offer.",
    }
    assert _compare_guide_for(ali_item, utm_source="telegram") is None
    assert "/compare/" not in _build_telegram_caption(ali_item)


def test_social_utm_daily_pipeline_and_guards(tmp_path: Path) -> None:
    import urllib.parse

    def _qs(url: str) -> dict[str, list[str]]:
        return urllib.parse.parse_qs(urllib.parse.urlparse(url).query, keep_blank_values=True)

    sample_coupon = {"id": "adm_1", "category": "coupon", "store": "InVideo", "title": "20% Off"}
    sample_game = {"id": "gp_1", "category": "freebie", "store": "Steam", "title": "Free Game"}
    sample_course = {"id": "crs_1", "category": "course", "store": "Udemy", "title": "Free Course"}

    # 1. Telegram & X receive exact required UTM params across all broadcast URL helpers
    for platform in ("telegram", "x"):
        for item in (sample_coupon, sample_game, sample_course):
            q = _qs(_destination_url(item, platform))
            assert q["utm_source"] == [platform]
            assert q["utm_medium"] == ["social"]
            assert q["utm_campaign"] == ["daily_pipeline"]
        oq = _qs(_offer_url(sample_coupon, utm_source=platform))
        assert oq["utm_source"] == [platform]
        assert oq["utm_medium"] == ["social"]
        assert oq["utm_campaign"] == ["daily_pipeline"]
        guide = _compare_guide_for(sample_coupon, utm_source=platform)
        assert guide is not None
        gq = _qs(guide[1])
        assert gq["utm_source"] == [platform]
        assert gq["utm_medium"] == ["social"]
        assert gq["utm_campaign"] == ["daily_pipeline"]

    # 2. Existing query params & fragments are preserved, and UTM params are never duplicated
    raw = "https://honestvalueradar.com/stores/invideo/?tab=codes&ref=abc&utm_source=old&UTM_CAMPAIGN=stale#top"
    tagged = _add_utm(raw, "telegram", "social", "daily_pipeline")
    parsed = urllib.parse.urlparse(tagged)
    q = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
    assert parsed.fragment == "top"
    assert q["tab"] == ["codes"]
    assert q["ref"] == ["abc"]
    assert q["utm_source"] == ["telegram"]
    assert q["utm_medium"] == ["social"]
    assert q["utm_campaign"] == ["daily_pipeline"]
    assert tagged.count("utm_source=") == 1
    assert tagged.count("utm_medium=") == 1
    assert tagged.count("utm_campaign=") == 1

    # 3. Affiliate /go/ URLs and non-http URLs remain untouched
    go_url = "https://honestvalueradar.com/go/adm_1-modal/?subid=site_modal_adm_1"
    assert _add_utm(go_url, "x", "social", "daily_pipeline") == go_url
    assert _add_utm("/go/adm_1/", "telegram") == "/go/adm_1/"

    # 4. Canonical site / IndexNow URLs remain completely clean (no UTM params)
    for route in ("coupons", "ai-saas", "compare", "stores", "deals", "freebies", "courses", "earn"):
        d = tmp_path / route
        d.mkdir(parents=True, exist_ok=True)
        (d / "_index.md").write_text("---\ntitle: t\ndate: \"2026-12-29T00:00:00Z\"\n---\n", encoding="utf-8")
    for u in collect_indexable_urls("https://honestvalueradar.com", tmp_path):
        assert "utm_" not in u
        assert "?" not in u


def test_6h_cadence_seo_freshness_and_pinterest_rss(tmp_path: Path) -> None:
    import xml.etree.ElementTree as ET

    from stage5_social.publisher import PINTEREST_BOARD_FEEDS

    # Workflow cron updated to every 6 hours & all 5 Pinterest RSS feeds verified
    wf = (ROOT_DIR / ".github/workflows/daily_pipeline.yml").read_text(encoding="utf-8")
    assert 'cron: "0 */6 * * *"' in wf
    for fn in (
        "pinterest-feed.xml",
        "pinterest-coupons.xml",
        "pinterest-ai.xml",
        "pinterest-games.xml",
        "pinterest-courses.xml",
    ):
        assert fn in wf
    assert len(PINTEREST_BOARD_FEEDS) == 4

    social_wf = (ROOT_DIR / ".github/workflows/social_distribution.yml").read_text(encoding="utf-8")
    assert "BUFFER_X_CHANNEL_ID" in social_wf
    assert "data/social_state.json" in social_wf

    # Custom sitemap excludes noindex
    sm_tpl = (ROOT_DIR / "stage3_site/layouts/_default/sitemap.xml").read_text(encoding="utf-8")
    assert "not .Params.noindex" in sm_tpl

    sample_data = {
        "updated_at": "2026-12-25T03:00:00Z",
        "counts": {"freebies": 1, "deals": 1, "coupons": 2, "courses": 1, "software": 1},
        "items": [
            {
                "id": "adm_gshop_1",
                "source": "admitad",
                "category": "coupon",
                "title": "[Selected best coupons!] Coupon Code: 5gshopper Discount: Get 20% off*",
                "store": "Gshopper Many GEOs",
                "url": "https://bednari.com/g/gshop/?i=3",
                "image": "",
                "original_price": 0.0,
                "sale_price": 0.0,
                "discount_percent": 20,
                "discount_label": "20% OFF",
                "coupon_code": "5gshopper",
                "end_date": None,
                "description": "Valid on tech accessories.",
                "rating": None,
                "is_historical_low": False,
                "verified_at": "2026-12-25T03:00:00Z",
            },
            {
                "id": "adm_invideo_ai",
                "source": "admitad",
                "category": "coupon",
                "title": "Save 50% on InVideo AI Studio",
                "store": "InVideo WW",
                "url": "https://bednari.com/g/invideo/?i=3",
                "image": "",
                "original_price": 0.0,
                "sale_price": 0.0,
                "discount_percent": 50,
                "discount_label": "50% OFF",
                "coupon_code": "INV50",
                "end_date": None,
                "description": "AI video creation deal.",
                "rating": None,
                "is_historical_low": True,
                "verified_at": "2026-12-25T03:00:00Z",
            },
            {
                "id": "sw_give_1",
                "source": "sharewareonsale",
                "category": "software",
                "title": "Backup Pro Lifetime Giveaway",
                "store": "SharewareOnSale",
                "url": "https://sharewareonsale.com/s/backup-pro",
                "image": "",
                "original_price": 49.99,
                "sale_price": 0.0,
                "discount_percent": 100,
                "discount_label": "",
                "coupon_code": "",
                "end_date": "N/A",
                "description": "Free official license.",
                "rating": None,
                "is_historical_low": True,
                "verified_at": "2026-12-25T03:00:00Z",
            },
            {
                "id": "gp_free_1",
                "source": "gamerpower",
                "category": "freebie",
                "title": "Free Action Adventure",
                "store": "Steam",
                "url": "https://store.steampowered.com/",
                "image": "",
                "original_price": 19.99,
                "sale_price": 0.0,
                "discount_percent": 100,
                "discount_label": "",
                "coupon_code": "",
                "end_date": "N/A",
                "description": "Free to keep forever.",
                "rating": 4.5,
                "is_historical_low": True,
                "verified_at": "2026-12-25T03:00:00Z",
            },
            {
                "id": "cs_deal_1",
                "source": "cheapshark",
                "category": "deal",
                "title": "Indie RPG Historical Low",
                "store": "GOG",
                "url": "https://www.gog.com/game/indie",
                "image": "",
                "original_price": 29.99,
                "sale_price": 4.99,
                "discount_percent": 83,
                "discount_label": "",
                "coupon_code": "",
                "end_date": None,
                "description": "Verified historical low.",
                "rating": 4.7,
                "is_historical_low": True,
                "verified_at": "2026-12-25T03:00:00Z",
            },
            {
                "id": "crs_py_1",
                "source": "udemy",
                "category": "course",
                "title": "100% Free Python Mastery",
                "store": "Udemy",
                "url": "https://www.udemy.com/course/python/?couponCode=FREE",
                "image": "",
                "original_price": 89.99,
                "sale_price": 0.0,
                "discount_percent": 100,
                "discount_label": "",
                "coupon_code": "",
                "end_date": None,
                "description": "Direct free enrollment.",
                "rating": 4.6,
                "is_historical_low": True,
                "verified_at": "2026-12-25T03:00:00Z",
            },
        ],
    }
    data_file = tmp_path / "verified_data.json"
    data_file.write_text(json.dumps(sample_data), encoding="utf-8")
    out_dir = tmp_path / "content"
    assert build_site(ROOT_DIR / "config/apis.json", data_file, out_dir) == 0

    # 6h copy everywhere, zero leftover 12h copy
    home_md = (out_dir / "_index.md").read_text(encoding="utf-8")
    assert "Every 6 Hours" in home_md
    assert "6h Auto-Purge" in home_md
    assert "Every 12 Hours" not in home_md
    assert "12h Auto-Purge" not in home_md
    assert "priority: 1.00" in home_md

    # Dynamic SEO freshness on /stores/ and /compare/
    stores_md = (out_dir / "stores/_index.md").read_text(encoding="utf-8")
    assert "Updated December 2026" in stores_md
    assert "priority: 0.90" in stores_md
    cmp_md = (out_dir / "compare/invideo-vs-capcut/_index.md").read_text(encoding="utf-8")
    assert "Updated December 2026" in cmp_md
    assert "priority: 0.90" in cmp_md

    # IndexNow prioritizes /, /compare/ before /courses/ and /earn/
    ix_urls = collect_indexable_urls("https://honestvalueradar.com", out_dir)
    assert ix_urls[0] == "https://honestvalueradar.com/"
    assert ix_urls[1] == "https://honestvalueradar.com/compare/"
    assert ix_urls.index("https://honestvalueradar.com/stores/") < ix_urls.index("https://honestvalueradar.com/earn/")

    # Validate all 5 RSS 2.0 XML feeds: zero affiliate leaks, zero expiring /offers/ URLs, strict separation
    expected_feeds = {
        "pinterest-feed.xml": 10,
        "pinterest-coupons.xml": 1,   # STRICTLY non-AI retail/store coupons only
        "pinterest-ai.xml": 6,        # 1 AI coupon + 1 software + 4 compare guides
        "pinterest-games.xml": 2,     # 1 freebie + 1 game deal
        "pinterest-courses.xml": 1,   # 1 free course
    }
    feed_base_links: dict[str, set[str]] = {}
    for feed_name, min_count in expected_feeds.items():
        rss_path = tmp_path / "static" / feed_name
        assert rss_path.exists(), f"Missing RSS file: {feed_name}"
        raw_xml = rss_path.read_text(encoding="utf-8")
        assert "bednari.com" not in raw_xml
        assert "[Selected best coupons!]" not in raw_xml
        assert "/offers/" not in raw_xml, f"Expiring /offers/ link found in {feed_name}"
        assert "utm_source=pinterest&amp;utm_medium=rss" in raw_xml
        root_el = ET.fromstring(raw_xml)
        assert root_el.tag == "rss"
        items_el = root_el.findall("./channel/item")
        assert len(items_el) == min_count, f"{feed_name}: expected {min_count}, got {len(items_el)}"
        links_set: set[str] = set()
        for el in items_el:
            enc = el.find("enclosure")
            assert enc is not None and enc.attrib["url"].startswith("https://honestvalueradar.com/pins/")
            assert enc.attrib["type"] == "image/jpeg"
            link_txt = el.findtext("link") or ""
            assert link_txt.startswith("https://honestvalueradar.com/")
            assert el.findtext("guid")
            links_set.add(link_txt.split("?")[0])
        feed_base_links[feed_name] = links_set

    # Verify exact evergreen hub targets and zero cross-contamination on each specialized board feed
    assert feed_base_links["pinterest-games.xml"] == {
        "https://honestvalueradar.com/freebies/",
        "https://honestvalueradar.com/deals/",
    }
    assert feed_base_links["pinterest-courses.xml"] == {
        "https://honestvalueradar.com/courses/",
    }
    assert feed_base_links["pinterest-coupons.xml"] == {
        "https://honestvalueradar.com/stores/gshopper/",
    }
    ai_links = feed_base_links["pinterest-ai.xml"]
    assert "https://honestvalueradar.com/ai-saas/" in ai_links
    assert "https://honestvalueradar.com/stores/invideo/" in ai_links
    assert "https://honestvalueradar.com/compare/invideo-vs-capcut/" in ai_links
    assert "https://honestvalueradar.com/stores/gshopper/" not in ai_links
    assert "https://honestvalueradar.com/freebies/" not in ai_links
    assert "https://honestvalueradar.com/courses/" not in ai_links
    assert "https://honestvalueradar.com/deals/" not in ai_links
    # Strictly disjoint board link sets across all 4 specialized feeds
    board_names = [
        "pinterest-coupons.xml",
        "pinterest-ai.xml",
        "pinterest-games.xml",
        "pinterest-courses.xml",
    ]
    for i, b1 in enumerate(board_names):
        for b2 in board_names[i + 1 :]:
            overlap = feed_base_links[b1] & feed_base_links[b2]
            assert not overlap, f"Cross-board leak between {b1} and {b2}: {overlap}"

    assert _classify_rss_board({"category": "coupon", "store": "InVideo WW", "title": "50% off"}) == "ai"
    assert _classify_rss_board({"category": "coupon", "store": "Gshopper", "title": "20% off"}) == "coupons"
    assert _classify_rss_board({"category": "freebie", "store": "Steam"}) == "games"
    assert _classify_rss_board({"category": "course", "store": "Udemy"}) == "courses"


def test_social_card_v2_branded_fallback(tmp_path: Path) -> None:
    try:
        from PIL import Image
    except ImportError:
        return

    coupon_no_img = {
        "id": "adm_parallels_50",
        "category": "coupon",
        "store": "Parallels WW",
        "title": "[Selected best coupons!] Save 50% on Parallels Desktop Pro*",
        "discount_percent": 50,
        "discount_label": "50% OFF",
        "coupon_code": "PARA50",
        "image": "",
        "sale_price": 0.0,
        "original_price": 0.0,
    }
    pin_out = tmp_path / "parallels.jpg"
    assert _render_single_pin(coupon_no_img, pin_out) is True
    with Image.open(pin_out) as im:
        assert im.size == (1000, 1500)
        # Ensure rich branded hero (not blank dark flat box)
        extrema = im.convert("RGB").getextrema()
        assert any(hi - lo > 120 for lo, hi in extrema)

    cmp_out = tmp_path / "compare.jpg"
    assert _render_compare_pin(
        "invideo-vs-capcut",
        {"short_title": "InVideo vs CapCut", "subtitle": "Compare AI video tools.", "tag": "AI & Video"},
        4,
        cmp_out,
    ) is True
    with Image.open(cmp_out) as im:
        assert im.size == (1000, 1500)


def test_smart_promotion_brain_and_x_only_buffer(tmp_path: Path, monkeypatch) -> None:
    # Title sanitization strips junk brackets, trailing *, and misleading 100% OFF on coupons
    raw = "[Selected best coupons!] Coupon Code: SAVE50 Discount: Get 100% off Parallels*"
    clean_pub = _sanitize_title(raw, code="SAVE50", store="Parallels", disc=50, cat="coupon")
    clean_site = _sanitize_promo_title(raw, cat="coupon")
    assert "[Selected" not in clean_pub and "*" not in clean_pub and "100% off" not in clean_pub.lower()
    assert "[Selected" not in clean_site and "*" not in clean_site and "100% off" not in clean_site.lower()

    # Value scoring ranks coded top-brand coupon above weak 5% coupon
    top_coupon = {
        "id": "c_top",
        "category": "coupon",
        "store": "InVideo WW",
        "discount_percent": 50,
        "coupon_code": "INV50",
        "source": "admitad",
        "url": "https://bednari.com/g/secret/",
        "title": "50% off InVideo AI",
    }
    weak_coupon = {
        "id": "c_weak",
        "category": "coupon",
        "store": "RandomStore",
        "discount_percent": 5,
        "coupon_code": "NO CODE",
        "source": "admitad",
        "url": "https://example.com/weak",
        "title": "5% off sitewide",
    }
    assert _score_item(top_coupon) > _score_item(weak_coupon)

    # Anti-duplicate memory migrates legacy history and skips recently posted IDs
    legacy_file = tmp_path / "social_history.json"
    state_file = tmp_path / "social_state.json"
    legacy_file.write_text(
        json.dumps({"telegram": {"c_top": "2026-12-24T00:00:00Z"}, "x": {}, "pinterest": {"p1": "2026-12-24T00:00:00Z"}}),
        encoding="utf-8",
    )
    migrated = _load_social_state(state_file, legacy_file)
    assert "c_top" in migrated["telegram"]
    assert "pinterest" not in migrated
    picked = _select_items([top_coupon, weak_coupon], migrated["telegram"], limit=2)
    assert [p["id"] for p in picked] == ["c_weak"]

    # X text strictly respects <=280 weighted chars & zero raw affiliate leaks
    x_txt = _build_x_text({
        **top_coupon,
        "title": "Extremely Long Promotional Campaign Title About Annual AI Video Creation Plans With Extra Bonus Features For Creators Everywhere",
    })
    assert _x_weighted_len(x_txt) <= 280
    assert "bednari.com" not in x_txt
    ok, _ = _validate_before_publish("x", _destination_url(top_coupon, "x"), x_txt, top_coupon)
    assert ok is True

    bad_ok, bad_reason = _validate_before_publish(
        "x",
        "https://honestvalueradar.com/stores/invideo/",
        "Check https://bednari.com/g/secret/ now!",
        top_coupon,
    )
    assert bad_ok is False and "bednari.com" in bad_reason

    # Buffer X-only channel routing + graceful queue-full detection
    monkeypatch.setenv("BUFFER_X_CHANNEL_ID", "ch_x_12345")
    channels, orgs = _fetch_buffer_context("dummy_key")
    assert channels == {"x": "ch_x_12345"}
    assert orgs == []
    assert _is_queue_full_error(RuntimeError("Your Buffer queue is full (10 posts limit). Upgrade your plan.")) is True
    assert _is_queue_full_error(RuntimeError("Temporary 500 error")) is False


def test_no_stale_12h_cadence_and_brand_cover_overflow_guard(tmp_path: Path) -> None:
    import re

    stale_re = re.compile(
        r"\b(?:"
        r"every\s+12\s*(?:h|hrs?|hours?)"
        r"|automated\s+12[\s\-_]*(?:h|hrs?|hours?)"
        r"|12[\s\-_]*(?:h|hrs?|hours?)\s*(?:auto[\s\-]*)?(?:purge|refresh|check|verif|sync|update)"
        r"|twice\s*(?:a\s*)?(?:day|daily)"
        r"|2x\s*(?:a\s*)?(?:day|daily)"
        r")\b",
        re.IGNORECASE,
    )

    sample_data = {
        "updated_at": "2026-12-25T04:00:00Z",
        "counts": {"freebies": 0, "deals": 0, "coupons": 1, "courses": 0, "software": 0},
        "items": [
            {
                "id": "adm_2nd",
                "source": "admitad",
                "category": "coupon",
                "title": "Grab 20% off yearly virtual phone numbers",
                "store": "2ndNumber.tel Virtual SMS",
                "url": "https://bednari.com/g/2nd/?i=3",
                "image": "",
                "original_price": 0.0,
                "sale_price": 0.0,
                "discount_percent": 20,
                "discount_label": "20% OFF",
                "coupon_code": "GIVEME20",
                "end_date": None,
                "description": "Yearly virtual numbers.",
                "rating": None,
                "is_historical_low": False,
                "verified_at": "2026-12-25T04:00:00Z",
            }
        ],
    }
    data_file = tmp_path / "verified_data.json"
    data_file.write_text(json.dumps(sample_data), encoding="utf-8")
    out_dir = tmp_path / "content"
    assert build_site(ROOT_DIR / "config/apis.json", data_file, out_dir) == 0

    # Sweep EVERY generated markdown page for any stale 12-hour cadence copy
    offenders: list[tuple[str, str]] = []
    for md in out_dir.rglob("*.md"):
        txt = md.read_text(encoding="utf-8")
        m = stale_re.search(txt)
        if m:
            offenders.append((str(md.relative_to(out_dir)), m.group(0)))
    assert not offenders, f"Stale 12h cadence copy found: {offenders}"

    trust_md = (out_dir / "transparency/_index.md").read_text(encoding="utf-8")
    assert "Automated 6-Hour Purge" in trust_md
    assert "every 6 hours" in trust_md
    assert "6h Auto-Purge" in trust_md

    # CSS overflow/wrapping guards for pills and fallback cards
    assert ".hvr-plat-pill > span:last-child" in CSS_BUNDLE
    assert "-webkit-line-clamp: 2;" in CSS_BUNDLE
    assert "overflow-wrap: anywhere;" in CSS_BUNDLE

    # Verify Pillow fallback brand cover keeps long brand names strictly within bounds
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return
    cover_out = tmp_path / "2ndnumber.jpg"
    assert _render_fallback_brand_cover("2ndNumber.tel Virtual SMS", "2ndnumber.tel", "Productivity", cover_out) is True
    with Image.open(cover_out) as im:
        assert im.size == (800, 450)
        # Ensure wrapped lines respect safe 452px width
        probe = ImageDraw.Draw(im)
        from stage3_site.build_content import _load_pil_font

        f32 = _load_pil_font(32, bold=True)
        lines = _wrap_text_to_width(probe, "2ndNumber.tel Virtual SMS", f32, 452, max_lines=2)
        assert len(lines) <= 2
        for ln in lines:
            assert probe.textbbox((0, 0), ln, font=f32)[2] <= 452


def test_course_thumbnail_recovery_and_hotlink_guard(monkeypatch) -> None:
    import requests

    # StudyBullet (thumbnail-rich) must run ahead of CourseVania
    feed_names = [name for name, _ in DEFAULT_COURSE_FEEDS]
    assert feed_names.index("StudyBullet") < feed_names.index("CourseVania")

    # Rejects svg/gravatar/favicon; extracts og:image, udemycdn, and lazy data-lazy-src
    assert _extract_course_image_from_html('<img src="https://example.com/icon.svg">') == ""
    assert _extract_course_image_from_html('<img src="https://secure.gravatar.com/avatar/123">') == ""
    assert (
        _extract_course_image_from_html(
            '<meta property="og:image" content="https://img-c.udemycdn.com/course/480x270/12345_abc.jpg">'
        )
        == "https://img-c.udemycdn.com/course/480x270/12345_abc.jpg"
    )
    assert (
        _extract_course_image_from_html(
            '<img data-lazy-src="/wp-content/uploads/course.jpg" alt="c">',
            base_url="https://studybullet.com/course/python/",
        )
        == "https://studybullet.com/wp-content/uploads/course.jpg"
    )
    assert (
        _extract_course_image_from_html(
            '<script>var x = "https://img-c.udemycdn.com/course/480x270/98765_xyz.jpg";</script>'
        )
        == "https://img-c.udemycdn.com/course/480x270/98765_xyz.jpg"
    )

    # RSS parser extracts lazy data-src images cleanly
    rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><item>
      <title>Free Python Course</title>
      <link>https://coursevania.com/courses/free-python/</link>
      <description><![CDATA[<img data-src="https://coursevania.com/wp-content/uploads/python.jpg">]]></description>
    </item></channel></rss>"""
    parsed = _parse_rss_items(rss_xml)
    assert len(parsed) == 1
    assert parsed[0]["image"] == "https://coursevania.com/wp-content/uploads/python.jpg"

    # Single-fetch extraction returns BOTH direct Udemy link and og:image
    class _FakeResp:
        def __init__(self, url: str, text: str = "", status_code: int = 200, json_data=None):
            self.url = url
            self.text = text
            self.status_code = status_code
            self._json = json_data or {}

        def json(self):
            return self._json

    def _fake_get_page(url, **kwargs):
        return _FakeResp(
            url,
            text=(
                '<meta property="og:image" content="https://coursevania.com/wp-content/uploads/ai.jpg">'
                '<a href="https://www.udemy.com/course/ai-mastery/?couponCode=FREE2026">Enroll</a>'
            ),
        )

    monkeypatch.setattr(requests, "get", _fake_get_page)
    direct, img = _resolve_course_link_and_image("https://coursevania.com/courses/ai-mastery/")
    assert "udemy.com/course/ai-mastery/?couponCode=FREE2026" in direct
    assert img == "https://coursevania.com/wp-content/uploads/ai.jpg"

    # Udemy public API v2.0 fallback recovers 480x270 thumbnail when feed page has no image
    def _fake_get_api(url, **kwargs):
        if "api-2.0/courses/ai-mastery" in url:
            return _FakeResp(
                url,
                json_data={"image_480x270": "https://img-c.udemycdn.com/course/480x270/55555_aa.jpg"},
            )
        return _FakeResp(url, text="<html><body>no image</body></html>")

    monkeypatch.setattr(requests, "get", _fake_get_api)
    assert (
        _fetch_udemy_api_thumbnail("https://www.udemy.com/course/ai-mastery/")
        == "https://img-c.udemycdn.com/course/480x270/55555_aa.jpg"
    )
    direct2, img2 = _resolve_course_link_and_image(
        "https://www.udemy.com/course/ai-mastery/?couponCode=FREE", existing_image=""
    )
    assert "udemy.com/course/ai-mastery/" in direct2
    assert img2 == "https://img-c.udemycdn.com/course/480x270/55555_aa.jpg"

    # Card renderer uses real upgraded <img> with referrerpolicy="no-referrer" and only falls back when empty
    assert (
        _upgrade_image_url("https://img-c.udemycdn.com/course/240x135/12345_abc.jpg")
        == "https://img-c.udemycdn.com/course/480x270/12345_abc.jpg"
    )
    with_img_html = _course_card_html(
        {
            "id": "crs_1",
            "category": "course",
            "title": "Python Bootcamp",
            "store": "Udemy",
            "url": "https://www.udemy.com/course/python/",
            "image": "https://img-c.udemycdn.com/course/240x135/12345_abc.jpg",
            "original_price": 19.99,
            "sale_price": 0.0,
        },
        "crs_1",
    )
    assert 'src="https://img-c.udemycdn.com/course/480x270/12345_abc.jpg"' in with_img_html
    assert 'data-fb="https://img-c.udemycdn.com/course/240x135/12345_abc.jpg"' in with_img_html
    assert 'referrerpolicy="no-referrer"' in with_img_html
    assert 'class="hvr-fallback hvr-fb-course" style="display:none"' in with_img_html

    no_img_html = _media_html(
        {"category": "course", "store": "Udemy", "title": "No Img", "image": ""},
        "crs_2",
        "",
        100,
    )
    assert 'class="hvr-fallback hvr-fb-course"' in no_img_html
    assert "<img " not in no_img_html


def test_social_card_v3_real_image_and_fallback(tmp_path: Path, monkeypatch) -> None:
    try:
        from io import BytesIO

        from PIL import Image, ImageDraw
    except ImportError:
        return

    from stage3_site import build_content as bc

    # Build a bright synthetic landscape JPEG (750x422) like a Udemy/Steam thumbnail
    src = Image.new("RGB", (750, 422), (245, 130, 32))
    draw = ImageDraw.Draw(src)
    draw.rectangle([0, 0, 375, 422], fill=(20, 185, 220))
    buf = BytesIO()
    src.save(buf, format="JPEG", quality=92)
    synth_bytes = buf.getvalue()

    monkeypatch.setattr(bc, "_download_image_bytes", lambda url, timeout=10: synth_bytes)

    cases = [
        {
            "id": "gp_v3_game",
            "category": "freebie",
            "store": "Steam",
            "title": "Crimson Horizon: Deluxe Action Adventure Edition",
            "discount_percent": 100,
            "sale_price": 0.0,
            "original_price": 29.99,
            "image": "https://cdn.akamai.steamstatic.com/steam/apps/1234/header.jpg",
        },
        {
            "id": "cv_v3_course",
            "category": "course",
            "store": "Udemy",
            "title": "Complete Python & Generative AI Automation Masterclass for Builders",
            "discount_percent": 100,
            "sale_price": 0.0,
            "original_price": 89.99,
            "image": "https://img-c.udemycdn.com/course/750x422/999999_abcd.jpg",
        },
        {
            "id": "adm_v3_coupon",
            "category": "coupon",
            "store": "InVideo WW",
            "title": "Save 50% on InVideo AI Studio Annual Plan",
            "discount_percent": 50,
            "discount_label": "50% OFF",
            "coupon_code": "INV50",
            "sale_price": 0.0,
            "original_price": 0.0,
            "image": "http://cdn.admitad.com/campaign/images/invideo_banner.jpg",
        },
    ]
    for item in cases:
        out_path = tmp_path / f"{item['id']}.jpg"
        status: dict[str, bool] = {}
        assert _render_single_pin(item, out_path, photo_status=status) is True
        assert status.get("used_photo") is True, f"Expected real photo on {item['id']}"
        with Image.open(out_path) as im:
            assert im.size == (1000, 1500)
            # Sample top-left & top-right photo region to confirm vibrant image rendered
            left_px = im.convert("RGB").getpixel((200, 220))
            right_px = im.convert("RGB").getpixel((800, 220))
            assert left_px[2] > 140, f"Expected cyan photo on left, got {left_px}"
            assert right_px[0] > 180, f"Expected orange photo on right, got {right_px}"

    # Verify graceful fallback when image download returns None
    monkeypatch.setattr(bc, "_download_image_bytes", lambda url, timeout=10: None)
    fb_out = tmp_path / "fallback_coupon.jpg"
    fb_status: dict[str, bool] = {}
    assert _render_single_pin(cases[2], fb_out, photo_status=fb_status) is True
    assert fb_status.get("used_photo") is False
    with Image.open(fb_out) as im:
        assert im.size == (1000, 1500)


def test_round8_redirects_language_and_social_image_upgrades(tmp_path: Path, monkeypatch) -> None:
    from stage3_site import build_content as bc
    from stage5_social import publisher as pub

    # 1. Expired /offers/ redirects map to each item's proper evergreen hub
    offer_map_file = tmp_path / "offer_store_map.json"
    monkeypatch.setattr(bc, "OFFER_MAP_FILE", offer_map_file)
    static_dir = tmp_path / "static"
    first_slugs = [
        ({"id": "old_game", "category": "freebie", "store": "Steam", "source": "gamerpower"}, "old_game"),
        ({"id": "old_course", "category": "course", "store": "Udemy", "source": "coursevania"}, "old_course"),
        ({"id": "old_deal", "category": "deal", "store": "GOG", "source": "cheapshark"}, "old_deal"),
        ({"id": "old_sw", "category": "software", "store": "SharewareOnSale", "source": "sharewareonsale"}, "old_sw"),
        ({"id": "old_cpn", "category": "coupon", "store": "InVideo WW", "source": "admitad", "url": "https://bednari.com/g/x"}, "old_cpn"),
    ]
    _write_redirects_file(static_dir, first_slugs, persist_map=True)
    # Next build has zero active slugs -> all 5 become expired 301s
    _write_redirects_file(static_dir, [], persist_map=True)
    redir_txt = (static_dir / "_redirects").read_text(encoding="utf-8")
    assert "/offers/old_game/ /freebies/ 301" in redir_txt
    assert "/offers/old_course/ /courses/ 301" in redir_txt
    assert "/offers/old_deal/ /deals/ 301" in redir_txt
    assert "/offers/old_sw/ /ai-saas/ 301" in redir_txt
    assert "/offers/old_cpn/ /stores/invideo/ 301" in redir_txt

    # 2. Image URL upgrades in publisher.py + _best_social_image_url preference
    assert (
        _valid_image_url({"image": "http://cdn.admitad.com/campaign/logo.png"})
        == "https://cdn.admitad.com/campaign/logo.png"
    )
    assert (
        _valid_image_url({"image": "https://cdn.akamai.steamstatic.com/steam/apps/5/capsule_sm_120.jpg"})
        == "https://cdn.akamai.steamstatic.com/steam/apps/5/header.jpg"
    )
    assert (
        _valid_image_url({"image": "https://img-c.udemycdn.com/course/240x135/123_abc.jpg"})
        == "https://img-c.udemycdn.com/course/480x270/123_abc.jpg"
    )
    monkeypatch.setattr(pub, "_url_exists", lambda url, timeout=6: True)
    assert _best_social_image_url(
        {"id": "adm_test_1", "category": "coupon", "image": "http://cdn.admitad.com/logo.png"},
        "telegram",
    ) == "https://honestvalueradar.com/pins/adm_test_1.jpg"
    assert _best_social_image_url(
        {"id": "cv_test_1", "category": "course", "image": "https://img-c.udemycdn.com/course/240x135/123.jpg"},
        "x",
    ) == "https://img-c.udemycdn.com/course/480x270/123.jpg"

    # 3. PT/DE course leaks rejected while English courses pass
    leaks = [
        "NIST 800-53: controles de segurança e privacidade para TI",
        "Modelagem financeira com IA generativa: guia prático",
        "Sistema de gestão de documentos (DMS): boas práticas",
        "Emotionale Intelligenz für Projektleiter: EQ & EI",
    ]
    for title in leaks:
        assert _is_unwanted_language({"category": "course", "title": title, "description": ""}) is True, title

    english_ok = [
        "Practical Guide to AI Security and Privacy Controls",
        "Complete Python Bootcamp for Beginners",
        "NIST 800-53 Security Controls Masterclass",
    ]
    for title in english_ok:
        assert _is_unwanted_language({"category": "course", "title": title, "description": ""}) is False, title


def test_mylead_adapters_bot_shield_and_compare_ux(tmp_path: Path, monkeypatch) -> None:
    from stage1_fetch import fetchers as ft

    # 1. MyLead ownership verification tag present in <head> partial & CI guard
    head_html = (ROOT_DIR / "stage3_site/layouts/partials/extend_head.html").read_text(encoding="utf-8")
    assert '<meta name="mylead-verification" content="533f3754af5b207e5075a00a2a218709">' in head_html
    assert '{{ "<!-- mylead-verification: 533f3754af5b207e5075a00a2a218709 -->" | safeHTML }}' in head_html
    hugo_toml = (ROOT_DIR / "stage3_site/hugo.toml").read_text(encoding="utf-8")
    assert "keepComments = true" in hugo_toml
    wf = (ROOT_DIR / ".github/workflows/daily_pipeline.yml").read_text(encoding="utf-8")
    assert "MYLEAD_API_KEY" in wf and "mylead-verification" in wf
    assert "TAKEDEALS_EXPORT_URL" in wf and "INDOLEADS_API_KEY" in wf

    # 2. Bot protection in robots.txt and _headers
    robots = (ROOT_DIR / "stage3_site/layouts/robots.txt").read_text(encoding="utf-8")
    assert "Disallow: /go/" in robots and "AhrefsBot" in robots and "GPTBot" in robots
    headers = (ROOT_DIR / "stage3_site/static/_headers").read_text(encoding="utf-8")
    assert "X-Robots-Tag: noindex, nofollow" in headers
    assert "Referrer-Policy: no-referrer" in headers
    assert "X-Content-Type-Options: nosniff" in headers

    # 3. Affiliate adapter stubs safely return [] when unset/disabled
    monkeypatch.delenv("MYLEAD_API_KEY", raising=False)
    monkeypatch.delenv("TAKEDEALS_EXPORT_URL", raising=False)
    monkeypatch.delenv("INDOLEADS_API_KEY", raising=False)
    assert ft.fetch_mylead({"enabled": True, "env_api_key": "MYLEAD_API_KEY"}) == []
    assert ft.fetch_takedeals({"enabled": False, "status": "pending_approval"}) == []
    assert ft.fetch_indoleads({"enabled": False, "status": "optional_backup"}) == []
    assert ft.fetch_custom_affiliate({"enabled": False}) == []

    # 4. MyLead open-campaign, direct-URL, NSFW/locker rejection & real-only ratings
    monkeypatch.setenv("MYLEAD_API_KEY", "dummy-test-key")
    fake_payload = {
        "data": [
            {
                "id": "101",
                "name": "NordVPN 2-Year Deal",
                "brand": "NordVPN",
                "status": "active",
                "category": "VPN",
                "tracking_url": "https://track.example.com/nordvpn-direct",
                "discount": "68%",
                "rating": 4.7,
            },
            {
                "id": "102",
                "name": "Pending Software Offer",
                "status": "pending",
                "tracking_url": "https://track.example.com/pending",
                "discount": "30%",
            },
            {
                "id": "103",
                "name": "Random Smartlink Offer",
                "status": "active",
                "tracking_url": "https://track.example.com/smartlink/abc",
                "discount": "50%",
            },
            {
                "id": "104",
                "name": "Free iPhone Sweepstakes",
                "status": "active",
                "tracking_url": "https://track.example.com/sweep",
                "discount": "100%",
            },
            {
                "id": "105",
                "name": "Dating App Sign Up",
                "status": "active",
                "tracking_url": "https://track.example.com/date",
            },
        ]
    }
    monkeypatch.setattr(ft, "_http_get", lambda *a, **kw: fake_payload)
    ml_items = ft.fetch_mylead({"enabled": True, "env_api_key": "MYLEAD_API_KEY", "open_only": True})
    assert len(ml_items) == 1
    assert ml_items[0]["source"] == "mylead"
    assert ml_items[0]["rating"] == 94  # Official 4.7/5 normalized honestly
    assert ft._normalize_api_rating(None) is None  # Never fabricated

    # 5. False flat-price discount bug fixed + VN/ID courses blocked
    assert (
        _extract_coupon_discount_label(
            "",
            "MoniVisor Windows Monitoring Pricing & Plans: 1-Year Plan for $10.82",
            "",
            0,
        )
        == ""
    )
    assert _extract_coupon_discount_label("", "Save $15 off orders over $80", "", 0) == "$15 OFF"
    assert _is_unwanted_language({"category": "course", "title": "Học tiếng Anh qua hội thoại thực tế"}) is True
    assert _is_unwanted_language({"category": "course", "title": "Belajar bahasa Inggris melalui dialog nyata"}) is True

    # 6. Multi-network /go/ masking + ZERO raw <a href="/go/"> + Pros/Cons comparison UX
    sample_data = {
        "updated_at": "2026-12-27T12:00:00Z",
        "counts": {"freebies": 1, "deals": 0, "coupons": 2, "courses": 0, "software": 0},
        "items": [
            {
                "id": "adm_turbo_auto",
                "source": "admitad",
                "category": "coupon",
                "title": "Save 72% on TurboVPN 24-Month Plan",
                "store": "TurboVPN WW",
                "url": "https://rcpsj.com/g/turbo/?i=3",
                "image": "",
                "original_price": 0.0,
                "sale_price": 0.0,
                "discount_percent": 72,
                "discount_label": "72% OFF",
                "coupon_code": "NOT REQUIRED",
                "end_date": None,
                "description": "Auto-applied deal.",
                "rating": None,
                "is_historical_low": True,
                "verified_at": "2026-12-27T12:00:00Z",
            },
            {
                "id": "ml_nord_101",
                "source": "mylead",
                "category": "coupon",
                "title": "Save 68% on NordVPN 2-Year Plan",
                "store": "NordVPN",
                "url": "https://track.example.com/nordvpn-direct",
                "image": "",
                "original_price": 0.0,
                "sale_price": 0.0,
                "discount_percent": 68,
                "discount_label": "68% OFF",
                "coupon_code": "NOT REQUIRED",
                "end_date": None,
                "description": "Verified open partner offer.",
                "rating": 94,
                "is_historical_low": True,
                "verified_at": "2026-12-27T12:00:00Z",
            },
        ],
    }
    data_file = tmp_path / "vd.json"
    data_file.write_text(json.dumps(sample_data), encoding="utf-8")
    out_dir = tmp_path / "content"
    assert build_site(ROOT_DIR / "config/apis.json", data_file, out_dir) == 0

    redirects = (tmp_path / "static/_redirects").read_text(encoding="utf-8")
    assert "/go/adm_turbo_auto " in redirects and "subid=site_card_adm_turbo_auto" in redirects
    assert "/go/ml_nord_101 " in redirects and "subid=site_card_ml_nord_101" in redirects

    # Strictly zero crawlable <a href="/go/..."> anchors across ALL generated markdown pages
    for md in out_dir.rglob("*.md"):
        txt = md.read_text(encoding="utf-8")
        assert 'href="/go/' not in txt, f"Raw /go/ anchor leaked in {md}"

    # Comparison page has Pros & Cons grid, Trust Strip, CTA footer, and no duplicated meta phrase
    cmp_txt = (out_dir / "compare/invideo-vs-capcut/_index.md").read_text(encoding="utf-8")
    assert "Pros &amp; Cons at a Glance" in cmp_txt
    assert "hvr-cmp-trust" in cmp_txt
    assert "is-winner-col" in cmp_txt
    assert "<tfoot>" in cmp_txt
    assert "promo codes. Updated" not in cmp_txt.split("---", 2)[1]

    # Telegram & X social routing always uses permanent evergreen hubs
    assert _destination_url(sample_data["items"][0], "telegram").startswith(
        "https://honestvalueradar.com/stores/turbovpn/"
    )
    assert _destination_url(
        {"id": "gp_1", "category": "freebie", "store": "Steam"}, "telegram"
    ).startswith("https://honestvalueradar.com/freebies/")
    assert _destination_url(
        {"id": "crs_1", "category": "course", "store": "Udemy"}, "x"
    ).startswith("https://honestvalueradar.com/courses/")


def test_nav_streamline_and_earn_secrets_ux(tmp_path: Path, monkeypatch) -> None:
    # 1. Streamlined 5-item header nav in hugo.toml
    hugo_toml = (ROOT_DIR / "stage3_site/hugo.toml").read_text(encoding="utf-8")
    assert hugo_toml.count("[[menu.main]]") == 5
    for name in ('"Coupons"', '"AI & SaaS"', '"Compare"', '"Earn Hub"', '"Price Drops"'):
        assert f"name = {name}" in hugo_toml
    assert 'name = "Trust Policy"' not in hugo_toml
    assert 'name = "Stores"' not in hugo_toml
    # Sleek "More ▾" popover restores instant top-nav access to all 4 secondary categories
    assert "hvr-more-menu" in CSS_BUNDLE and "hvr-more-btn" in CSS_BUNDLE
    assert ".header-nav, .nav" in CSS_BUNDLE
    assert "querySelector('.header-nav, .nav')" in JS_BUNDLE
    for route in ("'/stores/'", "'/courses/'", "'/freebies/'", "'/transparency/'"):
        assert route in JS_BUNDLE
    assert "aria-controls','hvr-more-menu'" in JS_BUNDLE
    assert "ev.key==='Escape'" in JS_BUNDLE
    ext_head = (ROOT_DIR / "stage3_site/layouts/partials/extend_head.html").read_text(encoding="utf-8")
    assert '<script defer src="/js/hvr.js{{ if $jsV }}?v={{ $jsV }}{{ end }}"></script>' in ext_head
    assert ".hvr-earn-card .hvr-earn-honesty { margin-top: auto; margin-bottom: 14px;" in CSS_BUNDLE
    assert ".hvr-earn-card .hvr-card-foot { margin-top: 0; flex-shrink: 0; }" in CSS_BUNDLE
    assert ".hvr-inner-cats" in CSS_BUNDLE
    assert ".header-nav #menu, .nav #menu" in CSS_BUNDLE
    assert "body:not(:has(.hvr-hero-box)) .header-nav .logo a" in CSS_BUNDLE

    # 2. Zero hardcoded referral URLs in config/apis.json or source code; all 4 env secrets wired in CI without curl checks
    apis_raw = (ROOT_DIR / "config/apis.json").read_text(encoding="utf-8")
    for leaked in ("freecash.com/r/", "pawns.app/?r=", "sproutgigs.com/?", "timebucks.com/?"):
        assert leaked not in apis_raw, f"Hardcoded referral URL leaked: {leaked}"
    wf = (ROOT_DIR / ".github/workflows/daily_pipeline.yml").read_text(encoding="utf-8")
    for env_key in (
        "FREECASH_REFERRAL_URL",
        "PAWNS_REFERRAL_URL",
        "SPROUTGIGS_REFERRAL_URL",
        "TIMEBUCKS_REFERRAL_URL",
    ):
        assert env_key in wf
    assert "curl " not in wf

    sample_data = {
        "updated_at": "2026-12-28T00:00:00Z",
        "counts": {"freebies": 0, "deals": 0, "coupons": 0, "courses": 0, "software": 0},
        "items": [],
    }
    data_file = tmp_path / "vd.json"
    data_file.write_text(json.dumps(sample_data), encoding="utf-8")

    # 3. 0 secrets -> renders zero cards gracefully with empty-state message
    for env_key in ("FREECASH_REFERRAL_URL", "PAWNS_REFERRAL_URL", "SPROUTGIGS_REFERRAL_URL", "TIMEBUCKS_REFERRAL_URL"):
        monkeypatch.delenv(env_key, raising=False)
    out0 = tmp_path / "c0"
    assert build_site(ROOT_DIR / "config/apis.json", data_file, out0) == 0
    earn0 = (out0 / "earn/_index.md").read_text(encoding="utf-8")
    assert "hvr-earn-card" not in earn0
    assert "Platforms Pending Setup" in earn0
    home0 = (out0 / "_index.md").read_text(encoding="utf-8")
    assert 'hvr-cat-card hvr-cat-card-free' in home0
    assert 'hvr-cat-vis-badge">Guides</span>' in home0

    # 4. 2 secrets -> renders strictly 2 cards + dynamic count badges
    monkeypatch.setenv("FREECASH_REFERRAL_URL", "https://example.invalid/fc-test")
    monkeypatch.setenv("TIMEBUCKS_REFERRAL_URL", "https://example.invalid/tb-test")
    out2 = tmp_path / "c2"
    assert build_site(ROOT_DIR / "config/apis.json", data_file, out2) == 0
    earn2 = (out2 / "earn/_index.md").read_text(encoding="utf-8")
    assert earn2.count("hvr-earn-card") == 2
    assert "2 Vetted Platforms" in earn2
    assert "example.invalid/fc-test" in earn2
    assert "example.invalid/tb-test" in earn2
    assert "SproutGigs" not in earn2
    assert "Pawns.app" not in earn2
    home2 = (out2 / "_index.md").read_text(encoding="utf-8")
    assert 'hvr-cat-vis-badge">2 Vetted</span>' in home2

    # 5. All 4 secrets -> unified cards, honesty notes, filter bar & secondary links preserved in footer
    monkeypatch.setenv("PAWNS_REFERRAL_URL", "https://example.invalid/pw-test")
    monkeypatch.setenv("SPROUTGIGS_REFERRAL_URL", "https://example.invalid/sg-test")
    out4 = tmp_path / "c4"
    assert build_site(ROOT_DIR / "config/apis.json", data_file, out4) == 0
    earn4 = (out4 / "earn/_index.md").read_text(encoding="utf-8")
    assert earn4.count("hvr-earn-card") == 4
    assert "4 Vetted Platforms" in earn4
    assert 'id="hvr-earn-filters"' in earn4
    assert "ID-verified users" in earn4
    assert "vary by region" in earn4
    assert "tier and bonus rules" in earn4
    assert "Employer approval" in earn4
    assert "/stores/" in earn4 and "/transparency/" in earn4
    assert "hvr-earn-filters" in JS_BUNDLE

    # 6. Upgraded Honest Earnings Calculator (2 controls: 20 global countries + Global fallback, 5 daily options, no Algeria, no #ec-per)
    for opt_label in (
        "🇺🇸 United States",
        "🇨🇦 Canada",
        "🇬🇧 United Kingdom",
        "🇩🇪 Germany",
        "🇫🇷 France",
        "🇳🇱 Netherlands",
        "🇸🇪 Sweden",
        "🇳🇴 Norway",
        "🇩🇰 Denmark",
        "🇨🇭 Switzerland",
        "🇦🇺 Australia",
        "🇳🇿 New Zealand",
        "🇯🇵 Japan",
        "🇰🇷 South Korea",
        "🇸🇬 Singapore",
        "🇦🇪 United Arab Emirates",
        "🇸🇦 Saudi Arabia",
        "🇧🇷 Brazil",
        "🇲🇽 Mexico",
        "🇮🇳 India",
        "🌍 Other Regions / Global",
    ):
        assert opt_label in earn4, f"Missing calculator country option: {opt_label}"
    assert "Algeria" not in earn4
    assert 'id="ec-per"' not in earn4
    assert "ec-per" not in JS_BUNDLE
    for time_opt in (
        'value="15">15 min / day</option>',
        'value="30" selected>30 min / day</option>',
        'value="60">60 min / day</option>',
        'value="90">90 min / day (1.5 hrs)</option>',
        'value="120">120 min / day (2 hrs)</option>',
    ):
        assert time_opt in earn4, f"Missing calculator time option: {time_opt}"
    assert "never guaranteed" in earn4
    assert "$35 - $72 / month" in earn4
    assert 'class="hvr-inner-cats"' in earn4
    assert earn4.count('<a class="hvr-inner-cat') == 8
    assert "All Store Hubs" in earn4
    stores4 = (out4 / "stores/_index.md").read_text(encoding="utf-8")
    assert 'class="hvr-inner-cat active" href="/stores/"' in stores4

    # 7. Homepage FREEBIES & GUIDES 4-card 2x2 parity + 4-item section caps with full View All counts
    def _mk_item(iid: str, title: str, cat: str, store: str, sale: float, orig: float, code: str = "") -> dict[str, object]:
        return {
            "id": iid,
            "title": title,
            "category": cat,
            "store": store,
            "url": f"https://example.invalid/{iid}",
            "sale_price": sale,
            "original_price": orig,
            "discount_percent": 100 if sale == 0 and orig > 0 else 50,
            "discount_label": "100% Free" if sale == 0 else "50% Off",
            "coupon_code": code,
            "description": f"Verified test {cat} offer.",
            "end_date": "",
            "extra_meta": {},
            "image": "",
            "is_historical_low": cat == "deal",
            "rating": None,
            "source": "test",
            "topic": cat,
            "verified_at": "2026-12-28T00:00:00Z",
        }

    many_items = []
    for i in range(6):
        many_items.append(_mk_item(f"f{i}", f"Free Game {i}", "freebie", "Steam", 0, 20))
        many_items.append(_mk_item(f"d{i}", f"Deal Game {i}", "deal", "GOG", 5, 30))
        many_items.append(_mk_item(f"c{i}", f"Free Course {i}", "course", "Udemy", 0, 50))
        many_items.append(_mk_item(f"cp{i}", f"10% Off Code {i}", "coupon", f"Store{i}", 0, 0, code=f"SAVE1{i}"))
        many_items.append(_mk_item(f"s{i}", f"AI Tool Deal {i}", "software", f"SaaS{i}", 10, 20))
    full_data = {
        "updated_at": "2026-12-28T00:00:00Z",
        "counts": {"freebies": 6, "deals": 6, "coupons": 6, "courses": 6, "software": 6},
        "items": many_items,
    }
    full_file = tmp_path / "vd_full.json"
    full_file.write_text(json.dumps(full_data), encoding="utf-8")
    out_full = tmp_path / "cfull"
    assert build_site(ROOT_DIR / "config/apis.json", full_file, out_full) == 0
    home_full = (out_full / "_index.md").read_text(encoding="utf-8")
    assert "hvr-cat-mini" not in home_full
    assert "hvr-inner-cats" not in home_full
    assert home_full.count("hvr-cat-card hvr-cat-card-profit") == 4
    assert home_full.count("hvr-cat-card hvr-cat-card-free") == 4
    assert "More Categories &amp; Hubs" in home_full
    for href, banner_cls in (
        ('href="/coupons/"', "hvr-bn-coupons"),
        ('href="/ai-saas/"', "hvr-bn-ai_saas"),
        ('href="/compare/"', "hvr-bn-compare"),
        ('href="/stores/"', "hvr-bn-stores"),
        ('href="/freebies/"', "hvr-bn-freebies"),
        ('href="/deals/"', "hvr-bn-deals"),
        ('href="/courses/"', "hvr-bn-courses"),
        ('href="/earn/"', "hvr-bn-earn"),
    ):
        assert href in home_full and banner_cls in home_full
    assert home_full.count('class="hvr-cat-go"') == 8
    assert "All Coupons (6) →" in home_full
    assert home_full.count("View All (6) →") == 4
    assert len(re.findall(r'class="hvr-coupon-row(?:\s|")', home_full)) == 4
    assert len(re.findall(r'class="hvr-card(?:\s|")', home_full)) == 16
    assert "grid-template-columns: repeat(4, minmax(0, 1fr));" in CSS_BUNDLE
    assert ".hvr-cat-grid-profit, .hvr-cat-grid-secondary { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }" in CSS_BUNDLE
    assert ".hvr-inner-cats { grid-template-columns: repeat(2, minmax(0, 1fr));" in CSS_BUNDLE
    # Zero broken internal /stores/<slug>/ links on non-coupon offers & lychee gate enabled in CI
    assert "lycheeverse/lychee-action@v2" in wf
    valid_store_paths = {"/stores/"} | {
        f"/stores/{p.name}/" for p in (out_full / "stores").iterdir() if p.is_dir()
    }
    for offer_md in (out_full / "offers").glob("*.md"):
        otxt = offer_md.read_text(encoding="utf-8")
        for st_href in re.findall(r'href="(/stores/[^"#?]+)', otxt):
            assert st_href in valid_store_paths, f"Broken store link {st_href} in {offer_md.name}"
    # Explicit sitemap metadata on /earn/ + canonical IndexNow URLs for all 8 verticals
    assert "priority: 0.80" in earn4 and "changefreq: weekly" in earn4
    ix_urls = collect_indexable_urls("https://honestvalueradar.com", out_full)
    for route in ("/coupons/", "/ai-saas/", "/compare/", "/stores/", "/freebies/", "/deals/", "/courses/", "/earn/"):
        assert f"https://honestvalueradar.com{route}" in ix_urls
    for u in ix_urls:
        assert u.startswith("https://honestvalueradar.com/")
        assert "deals.honestvalueradar.com" not in u
        assert not u.endswith(".html")


def test_english_only_social_rss_and_price_sparklines(tmp_path: Path) -> None:
    import xml.etree.ElementTree as ET

    # 1. Language filtering across publisher + processor + Pinterest RSS helper
    foreign_samples = [
        {"id": "f_vi", "category": "course", "store": "Udemy", "title": "Khóa học lập trình Python miễn phí cho người mới", "description": "", "url": "https://www.udemy.com/course/vi/"},
        {"id": "f_id", "category": "course", "store": "Udemy", "title": "Kursus dan pelatihan Python dasar", "description": "", "url": "https://www.udemy.com/course/id/"},
        {"id": "f_ru", "category": "deal", "store": "Steam", "title": "Скидка 80% на игру", "description": "", "url": "https://store.steampowered.com/app/1/"},
        {"id": "f_zh", "category": "deal", "store": "Steam", "title": "限时特惠 Python 课程", "description": "", "url": "https://store.steampowered.com/app/2/"},
        {"id": "f_ar", "category": "coupon", "store": "AliExpress", "title": "خصم 50% لفترة محدودة", "description": "", "url": "https://bednari.com/g/ar/"},
        {"id": "f_hi", "category": "course", "store": "Udemy", "title": "पायथन प्रोग्रामिंग कोर्स", "description": "", "url": "https://www.udemy.com/course/hi/"},
        {"id": "f_es", "category": "coupon", "store": "Gshopper", "title": "Super ofertas y código promocional 20%", "description": "", "url": "https://bednari.com/g/es/"},
        {"id": "f_tr", "category": "coupon", "store": "Trendyol", "title": "Büyük indirim fırsatları kupon kodu", "description": "", "url": "https://bednari.com/g/tr/"},
        {"id": "f_de", "category": "coupon", "store": "Parallels", "title": "25% Gutschein und Rabattcode", "description": "", "url": "https://bednari.com/g/de/"},
    ]
    english_item = {
        "id": "en_ok_1",
        "source": "admitad",
        "category": "coupon",
        "store": "InVideo WW",
        "title": "Save 50% on InVideo AI Video Maker",
        "description": "Verified annual plan promo code.",
        "discount_percent": 50,
        "discount_label": "50% OFF",
        "coupon_code": "INV50",
        "url": "https://bednari.com/g/invideo/",
        "image": "",
        "original_price": 0.0,
        "sale_price": 0.0,
        "end_date": None,
        "rating": None,
        "is_historical_low": True,
        "verified_at": "2026-12-29T00:00:00Z",
    }
    english_dup = {
        **english_item,
        "id": "en_ok_2",
        "title": "Save 50% on InVideo AI Video Maker!",
    }
    for bad in foreign_samples:
        assert _is_non_english_item(bad) is True, f"Publisher missed non-English: {bad['title']}"
        assert _is_non_english_promo(bad) is True, f"RSS helper missed non-English: {bad['title']}"
        ok, reason = _validate_before_publish("telegram", "https://honestvalueradar.com/coupons/", bad["title"], bad)
        assert ok is False and "Non-English" in reason
    assert _is_non_english_item(english_item) is False
    assert _is_non_english_promo(english_item) is False

    # 2. _select_items filters non-English AND deduplicates same normalized (cat, title, store)
    picked = _select_items([*foreign_samples, english_item, english_dup], {}, limit=10)
    assert [p["id"] for p in picked] == ["en_ok_1"]

    # 3. PR #21 UTM tracking stays intact & /go/* URLs stay untouched
    tg_dest = _destination_url(english_item, "telegram")
    x_dest = _destination_url(english_item, "x")
    assert "utm_source=telegram&utm_medium=social&utm_campaign=daily_pipeline" in tg_dest
    assert "utm_source=x&utm_medium=social&utm_campaign=daily_pipeline" in x_dest
    go_url = "https://honestvalueradar.com/go/invideo-modal/?subid=site_modal_invideo"
    assert _add_utm(go_url, "telegram", "social", "daily_pipeline") == go_url

    # 4. _record_price_point deduplicates same-day identical prices and caps series length
    series: dict[str, list[dict[str, object]]] = {}
    _record_price_point(series, "game::steam", 19.99, "2026-12-26T00:00:00Z")
    _record_price_point(series, "game::steam", 19.99, "2026-12-26T06:00:00Z")
    _record_price_point(series, "game::steam", 14.99, "2026-12-27T00:00:00Z")
    _record_price_point(series, "game::steam", 9.99, "2026-12-28T00:00:00Z")
    assert len(series["game::steam"]) == 3
    for i in range(25):
        _record_price_point(series, "cap::steam", float(10 + i), f"2026-11-{(i % 28) + 1:02d}T00:00:00Z")
    assert len(series["cap::steam"]) == 16

    # 5. Sparkline thresholds: hidden on scalar, <3 pts, <3 distinct, or flat; shown on 3+ distinct drop
    deal_item = {
        "id": "cs_spark_1",
        "source": "cheapshark",
        "category": "deal",
        "store": "Steam",
        "title": "Hollow Knight",
        "description": "Verified price drop.",
        "url": "https://store.steampowered.com/app/367520/",
        "image": "",
        "original_price": 14.99,
        "sale_price": 5.99,
        "discount_percent": 60,
        "discount_label": "",
        "coupon_code": "",
        "end_date": None,
        "rating": 4.9,
        "is_historical_low": True,
        "verified_at": "2026-12-29T00:00:00Z",
    }
    key = "hollow knight::steam"
    assert _price_sparkline_html(deal_item, None) == ""
    assert _price_sparkline_html(deal_item, {key: [{"t": "2026-12-27T00:00:00Z", "p": 14.99}, {"t": "2026-12-28T00:00:00Z", "p": 9.99}]}) == ""
    assert _price_sparkline_html(deal_item, {key: [{"p": 10.0}, {"p": 10.0}, {"p": 10.0}]}) == ""
    assert _price_sparkline_html(deal_item, {key: [{"p": 14.99}, {"p": 9.99}, {"p": 9.99}]}) == ""
    # Scalar float (legacy price_history.json) never renders a sparkline
    assert _price_sparkline_html(deal_item, {key: 5.99}) == ""  # type: ignore[dict-item]

    drop_series = {
        key: [
            {"t": "2026-12-26T00:00:00Z", "p": 14.99},
            {"t": "2026-12-27T00:00:00Z", "p": 9.99},
            {"t": "2026-12-28T00:00:00Z", "p": 5.99},
        ]
    }
    spark = _price_sparkline_html(deal_item, drop_series)
    assert 'class="hvr-spark-row"' in spark
    assert "<svg " in spark and "<polyline " in spark and "<circle " in spark and "<title>" in spark
    assert "Low $5.99" in spark and "High $14.99" in spark and "Now $5.99" in spark

    # Card renders sparkline strictly between price row and actions row (and omits on flat/missing)
    card_with = _card_html(deal_item, "cs-spark-1", 0, price_series=drop_series)
    idx_price = card_with.index("hvr-price-row")
    idx_spark = card_with.index("hvr-spark-row")
    idx_act = card_with.index("hvr-card-actions")
    assert idx_price < idx_spark < idx_act
    card_without = _card_html(deal_item, "cs-spark-1", 0, price_series=None)
    assert "hvr-spark-row" not in card_without
    assert ".hvr-spark-row" in CSS_BUNDLE and "max-height: 28px;" in CSS_BUNDLE

    # 6. Full build_site check: all 5 Pinterest RSS feeds filter out non-English items & /deals/ shows sparkline
    en_course = {
        "id": "crs_en_1",
        "source": "udemy",
        "category": "course",
        "store": "Udemy",
        "title": "Free English Python Bootcamp",
        "description": "Direct enrollment.",
        "url": "https://www.udemy.com/course/en-py/?couponCode=FREE",
        "image": "",
        "original_price": 49.99,
        "sale_price": 0.0,
        "discount_percent": 100,
        "discount_label": "",
        "coupon_code": "",
        "end_date": None,
        "rating": 4.8,
        "is_historical_low": True,
        "verified_at": "2026-12-29T00:00:00Z",
    }
    vi_course = {
        **foreign_samples[0],
        "source": "udemy",
        "original_price": 49.99,
        "sale_price": 0.0,
        "discount_percent": 100,
        "discount_label": "",
        "coupon_code": "",
        "end_date": None,
        "rating": 4.8,
        "is_historical_low": True,
        "verified_at": "2026-12-29T00:00:00Z",
    }
    en_retail_coupon = {
        **english_item,
        "id": "en_retail_1",
        "store": "Gshopper",
        "title": "Save 20% on Gshopper Tech Accessories",
        "coupon_code": "GSHOP20",
        "discount_percent": 20,
        "discount_label": "20% OFF",
    }
    data_file = tmp_path / "verified_data.json"
    data_file.write_text(
        json.dumps(
            {
                "updated_at": "2026-12-29T01:00:00Z",
                "counts": {"freebies": 0, "deals": 1, "coupons": 3, "courses": 2, "software": 0},
                "items": [english_item, en_retail_coupon, deal_item, en_course, vi_course, foreign_samples[6] | {"source": "admitad", "original_price": 0.0, "sale_price": 0.0, "discount_percent": 20, "discount_label": "20% OFF", "coupon_code": "ES20", "end_date": None, "rating": None, "is_historical_low": False, "verified_at": "2026-12-29T00:00:00Z"}],
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "price_history_series.json").write_text(json.dumps(drop_series), encoding="utf-8")
    out_dir = tmp_path / "content"
    assert build_site(ROOT_DIR / "config/apis.json", data_file, out_dir) == 0

    deals_md = (out_dir / "deals/_index.md").read_text(encoding="utf-8")
    assert 'class="hvr-spark-row"' in deals_md
    assert "deals.honestvalueradar.com" not in deals_md
    assert "bednari.com" not in deals_md
    robots_txt = (ROOT_DIR / "stage3_site/layouts/robots.txt").read_text(encoding="utf-8")
    assert "Disallow: /go/" in robots_txt
    headers_txt = (ROOT_DIR / "stage3_site/static/_headers").read_text(encoding="utf-8")
    assert "/go/*" in headers_txt and "noindex" in headers_txt.lower()
    assert (tmp_path / "static/_redirects").exists()

    for feed_name in (
        "pinterest-feed.xml",
        "pinterest-coupons.xml",
        "pinterest-ai.xml",
        "pinterest-games.xml",
        "pinterest-courses.xml",
    ):
        xml_txt = (tmp_path / "static" / feed_name).read_text(encoding="utf-8")
        ET.fromstring(xml_txt)
        assert "Khóa học" not in xml_txt
        assert "Super ofertas" not in xml_txt
        assert "utm_source=pinterest&amp;utm_medium=rss" in xml_txt


def test_takedeals_api_auth_filtering_ranking_and_pipeline(
    tmp_path: Path, monkeypatch
) -> None:
    import xml.etree.ElementTree as ET
    from stage1_fetch import fetchers as ft

    # 1. Config & workflow expose TAKEDEALS_EXPORT_URL cleanly (no token-auth secrets required)
    apis_cfg = json.loads((ROOT_DIR / "config/apis.json").read_text(encoding="utf-8"))
    td_cfg = apis_cfg["apis"]["takedeals"]
    assert td_cfg["enabled"] is True
    assert td_cfg["type"] == "json_export"
    assert td_cfg["env_export_url"] == "TAKEDEALS_EXPORT_URL"
    wf = (ROOT_DIR / ".github/workflows/daily_pipeline.yml").read_text(encoding="utf-8")
    assert "TAKEDEALS_EXPORT_URL: ${{ secrets.TAKEDEALS_EXPORT_URL }}" in wf
    assert "TAKEDEALS_API_TOKEN" not in wf
    assert "TAKEDEALS_SOURCE_ID" not in wf

    # 2. Safe no-op when TAKEDEALS_EXPORT_URL is missing, empty, or invalid scheme (zero HTTP calls)
    calls: list[dict[str, object]] = []

    def fail_if_called(*args, **kwargs):
        calls.append({"args": args, "kwargs": kwargs})
        raise AssertionError("HTTP should not be called when TAKEDEALS_EXPORT_URL is unset/invalid")

    monkeypatch.setattr(ft, "_http_get_with_403_fallback", fail_if_called)
    monkeypatch.delenv("TAKEDEALS_EXPORT_URL", raising=False)
    assert ft.fetch_takedeals(td_cfg) == []
    monkeypatch.setenv("TAKEDEALS_EXPORT_URL", "   \n  ")
    assert ft.fetch_takedeals(td_cfg) == []
    monkeypatch.setenv("TAKEDEALS_EXPORT_URL", "ftp://cdn.takedeals.example/export.json")
    assert ft.fetch_takedeals(td_cfg) == []
    assert calls == []

    # 3. Valid periodic JSON export (bare list + no Authorization header + field mapping/filtering/ranking/caps)
    export_url = "https://cdn.takedeals.example/exports/coupons-en.json?sig=super-secret-sig-123"
    monkeypatch.setenv("TAKEDEALS_EXPORT_URL", f'  "{export_url}" \n')

    export_rows = [
        {
            "id": "td_top_ai",
            "title": "Save 50% on Annual AI Video Plan",
            "merchant": {"name": "CapCut WW", "logo": "https://cdn.example.com/capcut.png"},
            "trackingLink": "https://track.takeads.com/capcut-50",
            "promoCode": "SAVE50",
            "discount": "50%",
            "countryCodes": ["US", "GB"],
            "languageCodes": ["en"],
            "description": "Official creator plan discount.",
            "validTo": "2027-06-30T00:00:00Z",
            "rating": 4.8,
        },
        {
            "id": "td_top_ai_2",
            "title": "Save 35% on CapCut Creator Suite",
            "advertiser_name": "CapCut",
            "deep_link": "https://track.takeads.com/capcut-35",
            "promo_code": "CREATOR35",
            "discount_value": "35%",
            "countryCodes": ["WW"],
            "languageCodes": ["en"],
        },
        {
            # 3rd offer for same store (must be capped by max_per_store=2)
            "id": "td_top_ai_3",
            "title": "Save 20% on CapCut Templates",
            "merchantName": "CapCut US",
            "trackingLink": "https://track.takeads.com/capcut-20",
            "promoCode": "TPL20",
            "discount": "20%",
            "countryCodes": ["US"],
            "languageCodes": ["en"],
        },
        {
            # Duplicate normalized title for same store -> deduped
            "id": "td_dup",
            "title": "Save 50% on Annual AI Video Plan!",
            "merchantName": "CapCut WW",
            "trackingLink": "https://track.takeads.com/capcut-dup",
            "promoCode": "SAVE50",
            "discount": "50%",
            "countryCodes": ["US"],
            "languageCodes": ["en"],
        },
        {
            # Shipping-only weak promo -> excluded
            "id": "td_ship",
            "title": "Free Standard Shipping on All Orders",
            "merchantName": "SomeShop",
            "trackingLink": "https://track.takeads.com/ship",
            "valueCategory": "Free shipping",
            "countryCodes": ["US"],
            "languageCodes": ["en"],
        },
        {
            # Weak 5% discount -> excluded
            "id": "td_weak_pct",
            "title": "Get 5% off accessories",
            "merchantName": "SmallShop",
            "trackingLink": "https://track.takeads.com/weak5",
            "promoCode": "FIVE5",
            "discount": "5%",
            "countryCodes": ["US"],
            "languageCodes": ["en"],
        },
        {
            # Mismatched regional currency -> excluded
            "id": "td_pln",
            "title": "Save 50 PLN on Electronics",
            "merchantName": "EuroPL",
            "trackingLink": "https://track.takeads.com/pln",
            "promoCode": "PL50",
            "discount": "50 PLN",
            "countryCodes": ["US"],
            "languageCodes": ["en"],
        },
        {
            # Off-target country only -> excluded
            "id": "td_fr",
            "title": "Save 40% on Annual Plan",
            "merchantName": "FranceShop",
            "trackingLink": "https://track.takeads.com/fr",
            "promoCode": "FR40",
            "discount": "40%",
            "countryCodes": ["FR"],
            "languageCodes": ["en"],
        },
        {
            # Non-English language code -> excluded
            "id": "td_lang_vi",
            "title": "Save 50% on Coding Course",
            "merchantName": "VnStore",
            "trackingLink": "https://track.takeads.com/vi",
            "promoCode": "VI50",
            "discount": "50%",
            "countryCodes": ["US"],
            "languageCodes": ["vi"],
        },
        {
            # Non-English title despite en code -> excluded
            "id": "td_vi_title",
            "title": "Khóa học lập trình Python miễn phí",
            "merchantName": "EduStore",
            "trackingLink": "https://track.takeads.com/vititle",
            "discount": "50%",
            "countryCodes": ["US"],
            "languageCodes": ["en"],
        },
        {
            # Disallowed shortener URL -> excluded
            "id": "td_short",
            "title": "Save 40% on Hosting",
            "merchantName": "HostCo",
            "trackingLink": "https://bit.ly/bad-short",
            "promoCode": "HOST40",
            "discount": "40%",
            "countryCodes": ["US"],
        },
        {
            # Priced deal with snake_case export keys -> normalized as category='deal'
            "id": "td_priced_deal",
            "title": "Proton Pass Plus Annual Software Bundle",
            "merchantName": "Proton",
            "trackingLink": "https://track.takeads.com/proton-deal",
            "old_price": 59.88,
            "new_price": 29.88,
            "countryCodes": ["CA", "AU"],
            "languageCodes": ["en-US"],
            "conditions": "Verified annual software price drop.",
            "valid_until": "2027-05-01T00:00:00Z",
        },
        {
            # Meaningful flat USD discount >= $10 -> kept as coupon
            "id": "td_flat_usd",
            "title": "Save $25 off orders over $100",
            "merchantName": "TechGear",
            "trackingLink": "https://track.takeads.com/techgear-25",
            "voucher_code": "GEAR25",
            "countryCodes": ["AU"],
            "languageCodes": ["en"],
        },
    ]

    class _FakeExportResp:
        def __init__(self, payload=None, status_code: int = 200, json_err: Exception | None = None):
            self._payload = payload
            self.status_code = status_code
            self._json_err = json_err

        def raise_for_status(self):
            if self.status_code >= 400:
                err = RuntimeError(f"HTTP {self.status_code}")
                err.response = self  # type: ignore[attr-defined]
                raise err

        def json(self):
            if self._json_err is not None:
                raise self._json_err
            return self._payload

    seen_reqs: list[tuple[str, dict[str, str]]] = []

    def fake_fetch(url, timeout=20, params=None, headers=None):
        seen_reqs.append((url, dict(headers or {})))
        return _FakeExportResp(payload=export_rows)

    monkeypatch.setattr(ft, "_http_get_with_403_fallback", fake_fetch)
    td_items = ft.fetch_takedeals({**td_cfg, "max_per_store": 2, "max_items": 10})
    assert len(seen_reqs) == 1
    assert seen_reqs[0][0] == export_url
    assert "Authorization" not in seen_reqs[0][1]

    ids = [it["id"] for it in td_items]
    assert set(ids) == {"td_top_ai", "td_top_ai_2", "td_priced_deal", "td_flat_usd"}
    # Top-ranked item is the coded 50% AI/video deal
    assert td_items[0]["id"] == "td_top_ai"
    assert td_items[0]["source"] == "takedeals"
    assert td_items[0]["rating"] == 96
    deal_row = next(it for it in td_items if it["id"] == "td_priced_deal")
    assert deal_row["category"] == "deal"
    assert deal_row["discount_percent"] == 50
    assert deal_row["end_date"] == "2027-05-01T00:00:00Z"

    # Wrapped {"deals": [...]} JSON export also parses cleanly
    monkeypatch.setattr(
        ft,
        "_http_get_with_403_fallback",
        lambda *a, **kw: _FakeExportResp(payload={"deals": [export_rows[0]]}),
    )
    wrapped = ft.fetch_takedeals(td_cfg)
    assert [w["id"] for w in wrapped] == ["td_top_ai"]

    # 4. Safe fallbacks: timeout, HTTP error, invalid JSON, unexpected type, empty array (CDN generating)
    monkeypatch.setattr(
        ft,
        "_http_get_with_403_fallback",
        lambda *a, **kw: (_ for _ in ()).throw(TimeoutError("timed out")),
    )
    assert ft.fetch_takedeals(td_cfg) == []

    monkeypatch.setattr(
        ft,
        "_http_get_with_403_fallback",
        lambda *a, **kw: _FakeExportResp(status_code=503),
    )
    assert ft.fetch_takedeals(td_cfg) == []

    monkeypatch.setattr(
        ft,
        "_http_get_with_403_fallback",
        lambda *a, **kw: _FakeExportResp(json_err=json.JSONDecodeError("bad", "{", 1)),
    )
    assert ft.fetch_takedeals(td_cfg) == []

    monkeypatch.setattr(
        ft,
        "_http_get_with_403_fallback",
        lambda *a, **kw: _FakeExportResp(payload="not-json-list-or-dict"),
    )
    assert ft.fetch_takedeals(td_cfg) == []

    monkeypatch.setattr(
        ft,
        "_http_get_with_403_fallback",
        lambda *a, **kw: _FakeExportResp(payload=[]),
    )
    assert ft.fetch_takedeals(td_cfg) == []

    monkeypatch.setattr(
        ft,
        "_http_get_with_403_fallback",
        lambda *a, **kw: _FakeExportResp(payload={"coupons": []}),
    )
    assert ft.fetch_takedeals(td_cfg) == []

    # Redacted error summary never leaks signed query string
    class _FakeResp:
        status_code = 403

    class _FakeHttpErr(RuntimeError):
        response = _FakeResp()

    diag = ft._takedeals_error_summary(
        _FakeHttpErr("forbidden"),
        endpoint=export_url,
        secrets=(export_url,),
    )
    assert diag == "HTTP 403 at cdn.takedeals.example"
    assert "super-secret-sig-123" not in diag

    # 5. Normalized TakeDeals items flow through processor (English-only, dedupe, price history) & site (/go/*)
    rules = json.loads((ROOT_DIR / "config/rules.json").read_text(encoding="utf-8"))
    price_hist: dict[str, float] = {}
    price_series: dict[str, list[dict[str, object]]] = {}
    sneaky_vi_deal = {
        **deal_row,
        "id": "td_sneaky_vi",
        "title": "Khóa học Python giảm giá",
    }
    verified = validate_and_filter(
        [*td_items, td_items[0], sneaky_vi_deal],
        rules,
        price_hist,
        price_series=price_series,
    )
    ver_ids = {v["id"] for v in verified}
    assert "td_top_ai" in ver_ids
    assert "td_priced_deal" in ver_ids
    assert "td_sneaky_vi" not in ver_ids
    assert any("proton pass plus annual software bundle::proton" == k for k in price_hist)
    assert any("proton pass plus annual software bundle::proton" == k for k in price_series)

    data_file = tmp_path / "verified_data.json"
    data_file.write_text(
        json.dumps(
            {
                "updated_at": "2026-12-29T10:00:00Z",
                "counts": {
                    "freebies": 0,
                    "deals": sum(1 for v in verified if v["category"] == "deal"),
                    "coupons": sum(1 for v in verified if v["category"] == "coupon"),
                    "courses": 0,
                    "software": 0,
                },
                "items": verified,
            }
        ),
        encoding="utf-8",
    )
    out_dir = tmp_path / "content"
    assert build_site(ROOT_DIR / "config/apis.json", data_file, out_dir) == 0
    redirects = (tmp_path / "static/_redirects").read_text(encoding="utf-8")
    assert "track.takeads.com" in redirects and "/go/" in redirects
    coupons_md = (out_dir / "coupons/_index.md").read_text(encoding="utf-8")
    assert "track.takeads.com" not in coupons_md
    assert 'data-reveal-url="/go/' in coupons_md
    assert 'href="/go/' not in coupons_md
    for feed_name in (
        "pinterest-feed.xml",
        "pinterest-coupons.xml",
        "pinterest-ai.xml",
        "pinterest-games.xml",
        "pinterest-courses.xml",
    ):
        xml_txt = (tmp_path / "static" / feed_name).read_text(encoding="utf-8")
        ET.fromstring(xml_txt)
        assert "track.takeads.com" not in xml_txt
        assert "Khóa học" not in xml_txt


def test_parse_rss_items_feedparser_malformed_xml(monkeypatch) -> None:
    import sys
    import types

    malformed = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<rss version='2.0'><channel><title>Broken Feed & More</title>"
        "<item><title>100% Free Python & AI Course</title>"
        "<link>https://example.com/course-1</link>"
        "<pubDate>Tue, 29 Dec 2026 10:00:00 GMT</pubDate>"
        "<description>Hands-on Python &amp; AI basics</description>"
        '<media:content url="https://img-c.udemycdn.com/course/480x270/12345.jpg" />'
        "</item></channel></rss>"
    )
    try:
        import feedparser  # noqa: F401
        has_real_feedparser = True
    except ImportError:
        has_real_feedparser = False

    if has_real_feedparser:
        entries = _parse_rss_items(malformed)
        assert len(entries) == 1
        assert entries[0]["title"] == "100% Free Python & AI Course"
        assert entries[0]["link"] == "https://example.com/course-1"
        assert entries[0]["pub_dt"] is not None
        assert "12345.jpg" in entries[0]["image"]
    else:
        fake_fp = types.ModuleType("feedparser")

        def _fake_parse(_text: str) -> dict:
            return {
                "entries": [
                    {
                        "title": "100% Free Python & AI Course",
                        "link": "https://example.com/course-1",
                        "published": "Tue, 29 Dec 2026 10:00:00 GMT",
                        "summary": "<p>Hands-on Python &amp; AI basics</p>",
                        "content": [{"value": "<p>Extra content</p>"}],
                        "tags": [{"term": "Python"}],
                        "media_content": [
                            {"url": "https://img-c.udemycdn.com/course/480x270/12345.jpg"}
                        ],
                    }
                ]
            }

        fake_fp.parse = _fake_parse  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "feedparser", fake_fp)
        entries = _parse_rss_items(malformed)
        assert len(entries) == 1
        assert entries[0]["title"] == "100% Free Python & AI Course"
        assert entries[0]["link"] == "https://example.com/course-1"
        assert entries[0]["pub_dt"] is not None
        assert entries[0]["categories"] == ["Python"]
        assert "12345.jpg" in entries[0]["image"]

    # Always verify lazy-load & media tag recovery even when feedparser strips attributes from summary
    fake_sanitized = types.ModuleType("feedparser")

    def _fake_sanitized_parse(_text: str) -> dict:
        return {
            "entries": [
                {
                    "title": "Free Python Course",
                    "link": "https://coursevania.com/courses/free-python/",
                    "summary": "<img>",
                },
                {
                    "title": "Free AI Course",
                    "link": "https://studybullet.com/courses/free-ai/",
                    "summary": "<img alt='ai'>",
                },
                {
                    "title": "Free SQL Course",
                    "link": "https://couponscorpion.com/courses/free-sql/",
                    "summary": "",
                },
                {
                    "title": "Free Linux Course",
                    "link": "https://example.com/courses/free-linux/",
                    "summary": "",
                },
            ]
        }

    fake_sanitized.parse = _fake_sanitized_parse  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "feedparser", fake_sanitized)
    lazy_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/"><channel>
      <item>
        <title>Free Python Course</title>
        <link>https://coursevania.com/courses/free-python/</link>
        <description><![CDATA[<img data-src="https://coursevania.com/wp-content/uploads/python.jpg">]]></description>
      </item>
      <item>
        <title>Free AI Course</title>
        <link>https://studybullet.com/courses/free-ai/</link>
        <description>&lt;img data-lazy-src=&quot;/wp-content/uploads/ai.jpg&quot;&gt;</description>
      </item>
      <item>
        <title>Free SQL Course</title>
        <link>https://couponscorpion.com/courses/free-sql/</link>
        <media:content url="https://couponscorpion.com/wp-content/uploads/sql.jpg" />
      </item>
      <item>
        <title>Free Linux Course</title>
        <link>https://example.com/courses/free-linux/</link>
        <enclosure url="https://example.com/wp-content/uploads/linux.jpg" type="image/jpeg" />
      </item>
    </channel></rss>"""
    recovered = _parse_rss_items(lazy_xml)
    assert [e["image"] for e in recovered] == [
        "https://coursevania.com/wp-content/uploads/python.jpg",
        "https://studybullet.com/wp-content/uploads/ai.jpg",
        "https://couponscorpion.com/wp-content/uploads/sql.jpg",
        "https://example.com/wp-content/uploads/linux.jpg",
    ]


def test_curl_cffi_403_only_fallback(monkeypatch) -> None:
    import stage1_fetch.fetchers as fetchers_mod

    class _FakeResp:
        def __init__(self, status_code: int, text: str = "") -> None:
            self.status_code = status_code
            self.text = text

    calls: list[str] = []

    def _fake_cffi(url: str, timeout: int, params=None, headers=None):
        calls.append(url)
        return _FakeResp(200, "<rss><channel/></rss>")

    monkeypatch.setattr(fetchers_mod, "_curl_cffi_get", _fake_cffi)

    for status in (200, 401, 404, 500):
        monkeypatch.setattr(
            fetchers_mod.requests, "get", lambda *a, _s=status, **kw: _FakeResp(_s)
        )
        res = _http_get_with_403_fallback("https://example.com/feed", timeout=5)
        assert res.status_code == status
        assert calls == [], f"curl_cffi must NOT run on HTTP {status}"

    monkeypatch.setattr(
        fetchers_mod.requests, "get", lambda *a, **kw: _FakeResp(403, "blocked")
    )
    recovered = _http_get_with_403_fallback("https://example.com/feed", timeout=5)
    assert recovered.status_code == 200
    assert calls == ["https://example.com/feed"]

    # If fallback fails, preserve original HTTP 403 response cleanly
    monkeypatch.setattr(
        fetchers_mod,
        "_curl_cffi_get",
        lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("tls error")),
    )
    still_403 = _http_get_with_403_fallback("https://example.com/feed", timeout=5)
    assert still_403.status_code == 403


def test_rapidfuzz_near_duplicate_merging_and_price_delta() -> None:
    rules = {
        "banned_keywords": [],
        "min_discount_percent": 40,
        "min_coupon_discount_percent": 15,
        "min_course_rating": 80,
        "max_coupons_per_store": 5,
    }
    raw_items = [
        {
            "id": "adm_weak",
            "source": "admitad",
            "category": "coupon",
            "title": "Save 30% off annual plan on InVideo Studio",
            "store": "InVideo WW",
            "url": "https://ad.admitad.com/g/abc123/",
            "image": "",
            "original_price": 0.0,
            "sale_price": 0.0,
            "discount_percent": 30,
            "coupon_code": "",
            "description": "",
        },
        {
            "id": "td_coded",
            "source": "takedeals",
            "category": "coupon",
            "title": "InVideo Studio 30% off annual plan",
            "store": "InVideo",
            "url": "https://track.takeads.com/c/xyz999/",
            "image": "",
            "original_price": 0.0,
            "sale_price": 0.0,
            "discount_percent": 30,
            "coupon_code": "SAVE30",
            "description": "Verified promo code for annual plans.",
        },
        {
            "id": "ml_distinct_pct",
            "source": "mylead",
            "category": "coupon",
            "title": "InVideo Studio 50% off annual plan",
            "store": "InVideo",
            "url": "https://mylead.global/click/555/",
            "image": "",
            "original_price": 0.0,
            "sale_price": 0.0,
            "discount_percent": 50,
            "coupon_code": "HALF50",
            "description": "Half off annual plan.",
        },
    ]
    assert _is_near_duplicate_title(
        "save 30 off annual plan on invideo studio",
        "invideo studio 30 off annual plan",
        raw_items[0],
        raw_items[1],
    )
    assert not _is_near_duplicate_title(
        "invideo studio 30 off annual plan",
        "invideo studio 50 off annual plan",
        raw_items[1],
        raw_items[2],
    )
    verified = validate_and_filter(raw_items, rules, {})
    ids = {v["id"] for v in verified}
    assert "td_coded" in ids
    assert "adm_weak" not in ids
    assert "ml_distinct_pct" in ids

    # Price-delta trust summary requires 3+ distinct price points
    assert _build_price_delta_summary([], 5.99) == ""
    assert _build_price_delta_summary([{"p": 14.99}, {"p": 9.99}], 9.99) == ""
    assert _build_price_delta_summary([{"p": 9.99}, {"p": 9.99}, {"p": 9.99}], 9.99) == ""
    summary = _build_price_delta_summary(
        [{"p": 14.99}, {"p": 11.99}, {"p": 5.99}],
        5.99,
    )
    assert summary == "Down from $14.99 · Lowest in 3 checks"

    hist_key = "awesome indie rpg::pc (steam)"
    series = {
        hist_key: [
            {"t": "2026-12-26T00:00:00Z", "p": 19.99},
            {"t": "2026-12-27T00:00:00Z", "p": 14.99},
        ]
    }
    deals = validate_and_filter(
        [
            {
                "id": "cs_delta_1",
                "source": "cheapshark",
                "category": "deal",
                "title": "Awesome Indie RPG",
                "store": "PC (Steam)",
                "url": "https://www.cheapshark.com/redirect?dealID=abc",
                "image": "",
                "original_price": 29.99,
                "sale_price": 5.99,
                "discount_percent": 80,
                "coupon_code": "",
                "description": "Great RPG deal.",
            }
        ],
        rules,
        {},
        price_series=series,
    )
    assert len(deals) == 1
    assert deals[0]["price_delta"] == "Down from $19.99 · Lowest in 3 checks"


def test_indexnow_delta_only_tracking(tmp_path: Path, monkeypatch) -> None:
    import urllib.request

    content_dir = tmp_path / "content"
    base_pages = (
        "_index.md",
        "compare/_index.md",
        "coupons/_index.md",
        "ai-saas/_index.md",
        "stores/_index.md",
        "stores/invideo/_index.md",
        "deals/_index.md",
        "freebies/_index.md",
        "courses/_index.md",
        "earn/_index.md",
        "transparency/_index.md",
    )
    for rel in base_pages:
        p = content_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text('---\ndate: "2026-12-29T10:00:00Z"\n---\nHello\n', encoding="utf-8")

    fps = collect_url_fingerprints("https://honestvalueradar.com", content_dir)
    assert all("utm_" not in u and "?" not in u for u, _ in fps)
    changed_first = filter_changed_urls(fps, {})
    assert "https://honestvalueradar.com/deals/" in changed_first
    assert "https://honestvalueradar.com/stores/invideo/" in changed_first

    state = {u: fp for u, fp in fps if fp}
    assert filter_changed_urls(fps, state) == []

    # Modify only /deals/_index.md and verify only /deals/ is reported changed
    (content_dir / "deals/_index.md").write_text(
        '---\ndate: "2026-12-29T16:00:00Z"\n---\nUpdated\n', encoding="utf-8"
    )
    fps2 = collect_url_fingerprints("https://honestvalueradar.com", content_dir)
    assert filter_changed_urls(fps2, state) == ["https://honestvalueradar.com/deals/"]

    # End-to-end submit_indexnow persists state on HTTP 200 and skips POST when 0 URLs changed
    cfg_file = tmp_path / "apis.json"
    cfg_file.write_text(
        json.dumps(
            {
                "site_info": {"base_url": "https://honestvalueradar.com"},
                "indexing": {"indexnow": {"enabled": True, "endpoint": "https://api.indexnow.org/indexnow"}},
            }
        ),
        encoding="utf-8",
    )
    state_file = tmp_path / "indexnow_state.json"
    key_val = "abcdef1234567890abcdef1234567890"
    monkeypatch.setenv("INDEXNOW_KEY", key_val)
    monkeypatch.setattr("stage3_site.submit_indexnow.ROOT_DIR", tmp_path)
    s3_static = tmp_path / "stage3_site/static"
    s3_static.mkdir(parents=True, exist_ok=True)
    (s3_static / f"{key_val}.txt").write_text(key_val, encoding="utf-8")

    submitted_payloads: list[dict] = []

    class _FakeHttpResp:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def _fake_urlopen(req, timeout=15):
        submitted_payloads.append(json.loads(req.data.decode("utf-8")))
        return _FakeHttpResp()

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)

    assert submit_indexnow(cfg_file, content_dir, state_file) == 0
    assert len(submitted_payloads) == 1
    assert state_file.exists()

    # Second run with identical files skips ping completely
    submitted_payloads.clear()
    assert submit_indexnow(cfg_file, content_dir, state_file) == 0
    assert submitted_payloads == []

    # Updating only /deals/_index.md submits only that single canonical URL
    (content_dir / "deals/_index.md").write_text(
        '---\ndate: "2026-12-29T18:00:00Z"\n---\nUpdated again\n', encoding="utf-8"
    )
    assert submit_indexnow(cfg_file, content_dir, state_file) == 0
    assert len(submitted_payloads) == 1
    assert submitted_payloads[0]["urlList"] == ["https://honestvalueradar.com/deals/"]


def test_x_number_first_templates_peak_utc_and_deals_meta(tmp_path: Path) -> None:
    # All Buffer X slots sit strictly inside 13:00-22:00 UTC peak window
    x_slots = SCHEDULE_SLOTS_UTC["x"]
    assert len(x_slots) >= 2
    for hour, minute in x_slots:
        assert 13 <= hour <= 22
        assert not (hour == 22 and minute > 0)

    coupon_item = {
        "id": "c_num_1",
        "category": "coupon",
        "title": "Annual AI Video Studio Plan",
        "store": "InVideo WW",
        "url": "https://honestvalueradar.com/stores/invideo/",
        "discount_percent": 50,
        "discount_label": "50% OFF",
        "coupon_code": "SAVE50",
        "is_historical_low": False,
    }
    x_coupon = _build_x_text(coupon_item)
    assert x_coupon.startswith("CODE: SAVE50 (-50%) — InVideo")
    assert "Verified" in x_coupon
    assert x_coupon.count("#") <= 2
    assert x_coupon.strip().splitlines()[-1].startswith("https://honestvalueradar.com/stores/invideo/?")
    assert "utm_source=x" in x_coupon and "utm_medium=social" in x_coupon and "utm_campaign=daily_pipeline" in x_coupon
    assert _x_weighted_len(x_coupon) <= 278

    freebie_item = {
        "id": "f_num_1",
        "category": "freebie",
        "title": "Space Explorer Deluxe",
        "store": "Epic Games",
        "url": "https://honestvalueradar.com/freebies/",
        "original_price": 19.99,
        "sale_price": 0.0,
        "discount_percent": 100,
    }
    x_freebie = _build_x_text(freebie_item)
    assert x_freebie.startswith("$0 FREE (was $19.99) — Epic Games")
    assert x_freebie.strip().splitlines()[-1].startswith("https://honestvalueradar.com/freebies/?")

    deal_item = {
        "id": "cs_num_1",
        "category": "deal",
        "title": "Awesome Indie RPG",
        "store": "PC (Steam)",
        "url": "https://www.cheapshark.com/redirect?dealID=x",
        "original_price": 19.99,
        "sale_price": 5.99,
        "discount_percent": 70,
        "is_historical_low": True,
        "price_delta": "Down from $19.99 · Lowest in 4 checks",
    }
    x_deal = _build_x_text(deal_item)
    assert x_deal.startswith("-70% | $5.99 (was $19.99) — PC (Steam)")
    assert "Down from $19.99 · Lowest in 4 checks" in x_deal
    assert x_deal.count("#") <= 2
    assert x_deal.strip().splitlines()[-1].startswith("https://honestvalueradar.com/deals/?")

    # Verify /deals/_index.md meta description exposes price_delta cleanly
    data_file = tmp_path / "verified.json"
    data_file.write_text(
        json.dumps(
            {
                "updated_at": "2026-12-29T10:00:00Z",
                "counts": {"freebies": 0, "deals": 1, "coupons": 0, "courses": 0, "software": 0},
                "items": [
                    {
                        **deal_item,
                        "image": "",
                        "coupon_code": "",
                        "discount_label": "",
                        "description": "Great RPG.",
                        "rating": None,
                        "end_date": None,
                        "topic": "Games",
                        "extra_meta": "",
                        "verified_at": "2026-12-29T10:00:00Z",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    out_dir = tmp_path / "content"
    assert build_site(ROOT_DIR / "config/apis.json", data_file, out_dir) == 0
    deals_md = (out_dir / "deals/_index.md").read_text(encoding="utf-8")
    m_desc = re.search(r"^description:\s*(.+)$", deals_md, re.MULTILINE)
    assert m_desc is not None
    parsed_desc = json.loads(m_desc.group(1))
    assert "Top tracked drop: Down from $19.99 · Lowest in 4 checks." in parsed_desc


def test_volume_caps_banned_keywords_saas_and_per_source_fallback(tmp_path: Path) -> None:
    from datetime import UTC, datetime, timedelta

    apis_cfg = json.loads((ROOT_DIR / "config/apis.json").read_text(encoding="utf-8"))
    rules_cfg = json.loads((ROOT_DIR / "config/rules.json").read_text(encoding="utf-8"))

    # 1. Raised volume caps in apis.json & aligned metacritic threshold in rules.json
    assert apis_cfg["apis"]["admitad"]["max_items"] == 350
    assert apis_cfg["apis"]["cheapshark"]["params"]["pageSize"] == 100
    assert apis_cfg["apis"]["cheapshark"]["params"]["metacritic"] == 70
    assert rules_cfg["min_metacritic_score"] == 70
    assert apis_cfg["apis"]["gamerpower"]["max_items"] == 60
    assert apis_cfg["apis"]["takedeals"]["max_items"] == 80
    assert apis_cfg["apis"]["takedeals"]["max_per_store"] == 3

    # 2. Tightened banned_keywords block bingo/free spins/betfred/spirits/malt leaks
    banned = rules_cfg["banned_keywords"]
    for kw in ("bingo", "free spins", "betfred", "spirits", "malt"):
        assert kw in banned
    assert contains_banned("Master of Malt Prime — limited time 50% off", banned)
    assert contains_banned("£10 bonus + 100 free spins (Betfred Bingo)", banned)
    assert contains_banned("Craft Spirits Club 25% off", banned)

    # 3. Expanded AI_SAAS_KEYWORDS captures high-intent tech/SaaS/eSIM/security coupons
    for sample in (
        {"store": "Global YO eSIM+ AD", "title": "40% off 10 GB data plan"},
        {"store": "VaultGuard", "title": "Best Password Manager annual discount"},
        {"store": "CloudBox", "title": "Managed VPS Server & Domain Bundle"},
        {"store": "ClipAI", "title": "Video Editor & Photo Editor Pro Plan"},
        {"store": "FlowOps", "title": "Developer API Automation & Productivity Suite"},
        {"store": "DocuPro", "title": "PDF Editor & Cloud Backup"},
        {"store": "MeshLab", "title": "3D Design Studio license"},
        {"store": "NetShield", "title": "Cybersecurity Suite 50% off"},
    ):
        assert _is_ai_saas_coupon(sample), f"Expected AI/SaaS match for {sample}"
    # Word-boundary guard: 'api' must not match 'capital' or 'rapid'
    assert not _is_ai_saas_coupon({"store": "Capital Shop", "title": "Rapid home delivery"})

    # 4. Per-source drop/outage fallback preserves fresh Admitad items even when TakeDeals is non-empty
    now_dt = datetime(2026, 12, 29, 22, 0, tzinfo=UTC)
    fresh_ts = (now_dt - timedelta(hours=6)).strftime("%Y-%m-%dT%H:%M:%SZ")
    stale_ts = (now_dt - timedelta(hours=72)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def _mk_cpn(iid: str, src: str, store: str, title: str, ts: str = fresh_ts, end_date=None) -> dict:
        return {
            "id": iid,
            "source": src,
            "category": "coupon",
            "title": title,
            "store": store,
            "url": f"https://ad.admitad.com/g/{iid}/",
            "image": "",
            "original_price": 0.0,
            "sale_price": 0.0,
            "discount_percent": 30,
            "discount_label": "30% OFF",
            "coupon_code": f"CODE{iid}",
            "end_date": end_date,
            "description": "Verified offer.",
            "rating": None,
            "is_historical_low": False,
            "verified_at": ts,
            "topic": "",
            "extra_meta": "",
        }

    prev_items = [
        _mk_cpn("adm_1", "admitad", "InVideo WW", "InVideo 50% off annual"),
        _mk_cpn("adm_2", "admitad", "TurboVPN WW", "TurboVPN 72% off 2-year"),
        _mk_cpn("adm_3", "admitad", "CapCut WW", "CapCut Pro 30% off"),
        _mk_cpn("adm_4", "admitad", "HyperHost", "HyperHost 50% off VPS"),
        _mk_cpn("adm_stale", "admitad", "OldBrand", "Old stale coupon", ts=stale_ts),
        _mk_cpn("adm_exp", "admitad", "ExpBrand", "Expired coupon", end_date="2020-01-01T00:00:00Z"),
        _mk_cpn("adm_banned", "admitad", "Master of Malt UK", "50% off malt"),
        _mk_cpn("sw_1", "giveawayoftheday", "Giveaway of the Day", "Free Backup Tool"),
    ]
    cur_items = [
        _mk_cpn("adm_1", "admitad", "InVideo WW", "InVideo 50% off annual"),
        # TakeDeals returns coupons, which previously masked the Admitad drop!
        _mk_cpn("td_1", "takedeals", "Proton", "Proton 40% off VPN"),
        _mk_cpn("td_2", "takedeals", "Global YO", "Global YO 40% off eSIM"),
    ]
    merged = apply_per_source_fallback(
        cur_items,
        prev_items,
        banned_keywords=banned,
        now_dt=now_dt,
    )
    merged_ids = {i["id"] for i in merged}
    # Fresh Admitad items + 0-item source outage (giveawayoftheday) preserved
    assert {"adm_1", "adm_2", "adm_3", "adm_4", "sw_1", "td_1", "td_2"}.issubset(merged_ids)
    # Stale (>48h without end_date), expired, and newly banned items NOT restored
    assert "adm_stale" not in merged_ids
    assert "adm_exp" not in merged_ids
    assert "adm_banned" not in merged_ids

    # 5. Listing page_size=24 on coupons, ai-saas, deals, freebies while homepage keeps 4 cards/section
    data_items = [
        {
            **_mk_cpn(f"c_{idx}", "admitad", f"Brand {idx}", f"Save 30% on AI Tool {idx}"),
            "discount_percent": 30,
        }
        for idx in range(28)
    ] + [
        {
            "id": "d_1",
            "source": "cheapshark",
            "category": "deal",
            "title": "Top Indie Game",
            "store": "Steam",
            "url": "https://www.cheapshark.com/redirect?dealID=d1",
            "image": "",
            "original_price": 29.99,
            "sale_price": 5.99,
            "discount_percent": 80,
            "discount_label": "",
            "coupon_code": "",
            "end_date": None,
            "description": "Game drop.",
            "rating": 85,
            "is_historical_low": True,
            "verified_at": fresh_ts,
            "topic": "Games",
            "extra_meta": "",
        },
        {
            "id": "f_1",
            "source": "gamerpower",
            "category": "freebie",
            "title": "Free Epic Game",
            "store": "PC, Epic Games Store",
            "url": "https://www.gamerpower.com/open/free-epic-game",
            "image": "",
            "original_price": 19.99,
            "sale_price": 0.0,
            "discount_percent": 100,
            "discount_label": "",
            "coupon_code": "",
            "end_date": None,
            "description": "Free game.",
            "rating": None,
            "is_historical_low": True,
            "verified_at": fresh_ts,
            "topic": "",
            "extra_meta": "",
        },
    ]
    data_file = tmp_path / "verified_data.json"
    data_file.write_text(
        json.dumps(
            {
                "updated_at": fresh_ts,
                "counts": {"freebies": 1, "deals": 1, "coupons": 28, "courses": 0, "software": 0},
                "items": data_items,
            }
        ),
        encoding="utf-8",
    )
    out_dir = tmp_path / "content"
    assert build_site(ROOT_DIR / "config/apis.json", data_file, out_dir) == 0
    for rel in ("coupons/_index.md", "ai-saas/_index.md", "deals/_index.md", "freebies/_index.md"):
        txt = (out_dir / rel).read_text(encoding="utf-8")
        assert 'data-page-size="24"' in txt, f"Expected data-page-size=24 in {rel}"
    coupons_md = (out_dir / "coupons/_index.md").read_text(encoding="utf-8")
    assert "Showing 24 of 28" in coupons_md
    # Homepage keeps exactly 4 coupon rows and 4 AI & SaaS cards
    home_md = (out_dir / "_index.md").read_text(encoding="utf-8")
    assert home_md.count('class="hvr-coupon-row') == 4


def test_store_interleaving_and_duplicate_visual_fallback(tmp_path: Path) -> None:
    # 1. Round-robin interleaving preserves #1 top pick and prevents adjacent same-store cards
    def _mk(iid: str, store: str, cat: str = "coupon", disc: int = 30, img: str = "") -> dict:
        return {
            "id": iid,
            "source": "admitad",
            "category": cat,
            "title": f"{store} offer {iid}",
            "store": store,
            "url": f"https://ad.admitad.com/g/{iid}/",
            "image": img,
            "original_price": 0.0 if cat == "coupon" else 29.99,
            "sale_price": 0.0 if cat == "coupon" else 9.99,
            "discount_percent": disc,
            "discount_label": f"{disc}% OFF" if cat == "coupon" else "",
            "coupon_code": f"CODE{iid}" if cat == "coupon" else "",
            "end_date": None,
            "description": "Verified offer.",
            "rating": None,
            "is_historical_low": False,
            "verified_at": "2026-12-29T23:00:00Z",
            "topic": "",
            "extra_meta": "",
        }

    raw_pairs = [
        (_mk("iv_1", "InVideo WW", disc=50), "iv-1"),
        (_mk("iv_2", "InVideo WW", disc=40), "iv-2"),
        (_mk("iv_3", "InVideo", disc=30), "iv-3"),
        (_mk("hh_1", "HyperHost many GEOs", disc=50), "hh-1"),
        (_mk("hh_2", "HyperHost", disc=45), "hh-2"),
        (_mk("tv_1", "TurboVPN WW", disc=72), "tv-1"),
        (_mk("cc_1", "CapCut Many GEOs", disc=30), "cc-1"),
    ]
    interleaved = _interleave_by_store(raw_pairs)
    assert len(interleaved) == len(raw_pairs)
    # #1 highest-priority pick stays at index 0
    assert interleaved[0][1] == "iv-1"
    # Zero adjacent offers from the same normalized store
    for prev_pair, cur_pair in zip(interleaved, interleaved[1:], strict=False):
        assert prev_pair[0]["store"].split()[0].lower() != cur_pair[0]["store"].split()[0].lower()

    # 2. _mark_duplicate_visuals marks 2nd+ SaaS store cards and duplicate image URLs only
    covers = {"invideo": "/covers/invideo.jpg", "hyperhost": "/covers/hyperhost.jpg"}
    flags = _mark_duplicate_visuals(interleaved, brand_covers=covers)
    # First occurrence of each store gets False (shows cover banner); 2nd+ gets True (gradient + logo)
    assert flags[:4] == [False, False, False, False]
    assert flags[4:] == [True, True, True]

    # Game deals with distinct images stay False; repeated identical image becomes True
    deal_pairs = [
        (_mk("g1", "Steam", cat="deal", img="https://cdn.example.com/game1.jpg"), "g1"),
        (_mk("g2", "Steam", cat="deal", img="https://cdn.example.com/game2.jpg"), "g2"),
        (_mk("g3", "Steam", cat="deal", img="https://cdn.example.com/game1.jpg"), "g3"),
    ]
    assert _mark_duplicate_visuals(deal_pairs) == [False, False, True]

    # 3. _saas_card_html renders banner cover on 1st card and varied CSS gradient + logo badge on 2nd+
    first_card = _saas_card_html(raw_pairs[0][0], "iv-1", 0, brand_covers=covers, alt_visual=False)
    second_card = _saas_card_html(raw_pairs[1][0], "iv-2", 1, brand_covers=covers, alt_visual=True)
    assert 'src="/covers/invideo.jpg"' in first_card
    assert 'src="/covers/invideo.jpg"' not in second_card
    assert "hvr-saas-media hvr-alt-g" in second_card
    assert "hvr-saas-alt-store" in second_card
    assert "hvr-saas-logo-tile" in second_card
    # Both cards preserve reveal modal attributes (/go/ masking is verified in build_site below)
    assert 'data-reveal-code="CODEiv_1"' in first_card and 'data-reveal-url="' in first_card
    assert 'data-reveal-code="CODEiv_2"' in second_card and 'data-reveal-url="' in second_card

    # 4. CSS includes all 6 gradient accent variants & store label style
    for i in range(6):
        assert f".hvr-alt-g{i}" in CSS_BUNDLE
    assert ".hvr-saas-alt-store" in CSS_BUNDLE

    # 5. Full build_site check: all 7 offers preserved, /ai-saas/ interleaves stores & keeps /go/* intact
    data_file = tmp_path / "verified_data.json"
    data_file.write_text(
        json.dumps(
            {
                "updated_at": "2026-12-29T23:00:00Z",
                "counts": {"freebies": 0, "deals": 0, "coupons": 7, "courses": 0, "software": 0},
                "items": [p[0] for p in raw_pairs],
            }
        ),
        encoding="utf-8",
    )
    out_dir = tmp_path / "content"
    assert build_site(ROOT_DIR / "config/apis.json", data_file, out_dir) == 0
    ai_md = (out_dir / "ai-saas/_index.md").read_text(encoding="utf-8")
    assert "7 Verified Software Offers" in ai_md
    assert "hvr-alt-g" in ai_md
    assert "ad.admitad.com" not in ai_md
    assert 'data-reveal-url="/go/' in ai_md
    rendered_stores = re.findall(r'data-store="([^"]+)"', ai_md)
    assert len(rendered_stores) == 7
    for s1, s2 in zip(rendered_stores, rendered_stores[1:], strict=False):
        assert s1 != s2


def test_clean_offer_title_all_categories(tmp_path: Path) -> None:
    cases = [
        ("8% OFF for all product.", "8% OFF for all products"),
        ("All product  on  sale () \"\" ", "All products on sale"),
        ("ALL PRODUCT \" \" : ", "ALL PRODUCTS"),
        ("Save 20% for all plan on all order -", "Save 20% for all plans on all orders"),
        ("Discount on all product lines", "Discount on all product lines"),
        ("Doom (2016)  ", "Doom (2016)"),
        ("Learn C++ Basics '' []...", "Learn C++ Basics"),
        ("F.E.A.R.", "F.E.A.R."),
        ("Grab a 20% discount on yearly numbers.", "Grab a 20% discount on yearly numbers"),
    ]
    for raw, expected in cases:
        assert clean_offer_title(raw) == expected, f"processor failed on {raw!r}"
        assert _clean_offer_title(raw) == expected, f"build_content failed on {raw!r}"

    # Removing promo code inside parens/quotes must not leave empty "()" or '""'
    assert _clean_coupon_title("Email sign-up 15% off (WELCOME15)", "WELCOME15", "Aveda", 15) == "Email sign-up 15% off"
    assert _clean_coupon_title('Save 5% on all product "VVUSNEW".', "VVUSNEW", "Vevor", 5) == "Save 5% on all products"

    # End-to-end across all categories in processor + build_site
    rules = {"banned_keywords": [], "min_discount_percent": 40, "min_coupon_discount_percent": 15, "min_course_rating": 80}
    raw_items = [
        {
            "id": "c_t1",
            "source": "admitad",
            "category": "coupon",
            "title": "8% OFF for all product () .",
            "store": "Vevor",
            "url": "https://ad.admitad.com/g/ct1/",
            "original_price": 0.0,
            "sale_price": 0.0,
            "discount_percent": 15,
            "coupon_code": "VEVOR15",
            "description": "Promo.",
        },
        {
            "id": "d_t1",
            "source": "cheapshark",
            "category": "deal",
            "title": "Space Quest \"\"  .",
            "store": "Steam",
            "url": "https://www.cheapshark.com/redirect?dealID=dt1",
            "original_price": 29.99,
            "sale_price": 5.99,
            "discount_percent": 80,
            "description": "Drop.",
        },
        {
            "id": "f_t1",
            "source": "gamerpower",
            "category": "freebie",
            "title": "Indie Gift ( ) : ",
            "store": "PC, Steam",
            "url": "https://www.gamerpower.com/open/indie-gift",
            "original_price": 19.99,
            "sale_price": 0.0,
            "discount_percent": 100,
            "description": "Free.",
        },
        {
            "id": "crs_t1",
            "source": "coursevania",
            "category": "course",
            "title": "Python Mastery \" \" .",
            "store": "Udemy",
            "url": "https://www.udemy.com/course/python-mastery/",
            "original_price": 19.99,
            "sale_price": 0.0,
            "discount_percent": 100,
            "description": "Course.",
        },
        {
            "id": "sw_t1",
            "source": "giveawayoftheday",
            "category": "software",
            "title": "Backup Tool () .",
            "store": "Giveaway of the Day",
            "url": "https://www.giveawayoftheday.com/backup-tool/",
            "original_price": 39.99,
            "sale_price": 0.0,
            "discount_percent": 100,
            "description": "Tool.",
        },
    ]
    verified = validate_and_filter(raw_items, rules, {})
    assert len(verified) == 5
    by_id = {i["id"]: i["title"] for i in verified}
    assert by_id == {
        "c_t1": "8% OFF for all products",
        "d_t1": "Space Quest",
        "f_t1": "Indie Gift",
        "crs_t1": "Python Mastery",
        "sw_t1": "Backup Tool",
    }

    dirty_disk_items = [
        {**it, "verified_at": "2026-12-29T23:30:00Z"} for it in raw_items
    ]
    data_file = tmp_path / "verified_data.json"
    data_file.write_text(
        json.dumps(
            {
                "updated_at": "2026-12-29T23:30:00Z",
                "counts": {"freebies": 1, "deals": 1, "coupons": 1, "courses": 1, "software": 1},
                "items": dirty_disk_items,
            }
        ),
        encoding="utf-8",
    )
    out_dir = tmp_path / "content"
    assert build_site(ROOT_DIR / "config/apis.json", data_file, out_dir) == 0
    assert "8% OFF for all products" in (out_dir / "coupons/_index.md").read_text(encoding="utf-8")
    assert "Space Quest" in (out_dir / "deals/_index.md").read_text(encoding="utf-8")
    assert "Indie Gift" in (out_dir / "freebies/_index.md").read_text(encoding="utf-8")
    assert "Python Mastery" in (out_dir / "courses/_index.md").read_text(encoding="utf-8")
    assert "Backup Tool" in (out_dir / "ai-saas/_index.md").read_text(encoding="utf-8")
    assert "Indie Gift ( )" not in (out_dir / "freebies/_index.md").read_text(encoding="utf-8")


def test_source_diagnostics_non_en_courses_monetization_bridge_and_seo(tmp_path: Path) -> None:
    # 1. All 7 real non-English course leaks observed on main are now blocked; English AI/cloud courses pass
    leaked_courses = [
        "Mandarin-Chinesisch lernen mit echten Dialogen",
        "Türkisch lernen mit echten Dialogen",
        "Aprende chino mandarín con diálogos reales",
        "NIST SP 800-61 Rev. 3: resposta a incidentes com a CSF 2.0",
        "Biais et équité en IA générative: mesurer et corriger",
        "Apprenez le chinois mandarin avec des dialogues réels",
        "Impara il tedesco attraverso dialoghi realistici",
    ]
    for title in leaked_courses:
        assert _is_unwanted_language({"category": "course", "title": title, "description": ""}), (
            f"Expected non-English block for {title!r}"
        )
    assert not _is_unwanted_language(
        {"category": "course", "title": "CompTIA SecAI+ CY0-001 AI Security: Exam Skills Explained", "description": ""}
    )
    assert not _is_unwanted_language(
        {"category": "course", "title": "CCSP Cloud Security Professional: Exam Skills Explained", "description": ""}
    )

    # 2. Software giveaway filter accepts '100% Free' / 'Free for Windows' / 'for free' while still blocking paid % off
    assert _is_genuine_software_giveaway("Backup Pro (100% Free)", "https://example.com/b", [], True)
    assert _is_genuine_software_giveaway("Photo Editor Free for Windows & Mac", "https://example.com/p", [], True)
    assert _is_genuine_software_giveaway("Screen Recorder for Free", "https://example.com/s", [], True)
    assert not _is_genuine_software_giveaway("Backup Pro 50% off discount", "https://example.com/d", [], True)

    # 3. _sort_coupons ranks high-value AI/SaaS/VPN coupons (including strong auto-applied deals) above 0% retail promos
    sample_coupons = [
        ({"id": "ret_1", "category": "coupon", "store": "T-Mobile US", "title": "Up to $1,000 off iPhone", "discount_percent": 0, "coupon_code": "TMO1"}, "ret-1"),
        ({"id": "saas_auto", "category": "coupon", "store": "TurboVPN WW", "title": "Save 72% on 24 Months Plan", "discount_percent": 72, "coupon_code": ""}, "saas-auto"),
        ({"id": "saas_code", "category": "coupon", "store": "InVideo WW", "title": "InVideo AI 50% off", "discount_percent": 50, "coupon_code": "IV50"}, "saas-code"),
    ]
    ordered = [sl for _, sl in _sort_coupons(sample_coupons)]
    assert ordered == ["saas-code", "saas-auto", "ret-1"]

    # 4. Monetization bridge on course/freebie detail pages + active discount % in Store/Compare SEO metadata
    items = [
        {
            "id": "iv_seo",
            "source": "admitad",
            "category": "coupon",
            "title": "InVideo AI 50% off annual plan",
            "store": "InVideo WW",
            "url": "https://ad.admitad.com/g/ivseo/",
            "image": "",
            "original_price": 0.0,
            "sale_price": 0.0,
            "discount_percent": 50,
            "discount_label": "50% OFF",
            "coupon_code": "IV50",
            "end_date": None,
            "description": "Verified AI video promo.",
            "rating": None,
            "is_historical_low": False,
            "verified_at": "2026-12-30T23:00:00Z",
            "topic": "",
            "extra_meta": "",
        },
        {
            "id": "crs_br",
            "source": "coursevania",
            "category": "course",
            "title": "AI Governance Foundations",
            "store": "Udemy",
            "url": "https://www.udemy.com/course/ai-governance/",
            "image": "",
            "original_price": 19.99,
            "sale_price": 0.0,
            "discount_percent": 100,
            "discount_label": "",
            "coupon_code": "",
            "end_date": None,
            "description": "Free course.",
            "rating": None,
            "is_historical_low": True,
            "verified_at": "2026-12-30T23:00:00Z",
            "topic": "AI & Data",
            "extra_meta": "Direct Udemy Coupon · English",
        },
        {
            "id": "fr_br",
            "source": "gamerpower",
            "category": "freebie",
            "title": "Free Indie Action Game",
            "store": "PC, Steam",
            "url": "https://www.gamerpower.com/open/free-indie",
            "image": "",
            "original_price": 14.99,
            "sale_price": 0.0,
            "discount_percent": 100,
            "discount_label": "",
            "coupon_code": "",
            "end_date": None,
            "description": "Free Steam game.",
            "rating": None,
            "is_historical_low": True,
            "verified_at": "2026-12-30T23:00:00Z",
            "topic": "",
            "extra_meta": "",
        },
        {
            "id": "sw_br",
            "source": "giveawayoftheday",
            "category": "software",
            "title": "Backup Utility Free License",
            "store": "Windows",
            "url": "https://www.giveawayoftheday.com/backup-utility/",
            "image": "",
            "original_price": 29.99,
            "sale_price": 0.0,
            "discount_percent": 100,
            "discount_label": "",
            "coupon_code": "",
            "end_date": None,
            "description": "Free daily software license.",
            "rating": None,
            "is_historical_low": True,
            "verified_at": "2026-12-30T23:00:00Z",
            "topic": "",
            "extra_meta": "",
        },
        {
            "id": "dl_br",
            "source": "cheapshark",
            "category": "deal",
            "title": "Cyber Strategy Discount",
            "store": "PC (Steam)",
            "url": "https://www.cheapshark.com/redirect?dealID=cyber1",
            "image": "",
            "original_price": 39.99,
            "sale_price": 9.99,
            "discount_percent": 75,
            "discount_label": "",
            "coupon_code": "",
            "end_date": None,
            "description": "Discounted Steam game.",
            "rating": None,
            "is_historical_low": True,
            "verified_at": "2026-12-30T23:00:00Z",
            "topic": "",
            "extra_meta": "",
        },
    ]
    data_file = tmp_path / "verified_data.json"
    data_file.write_text(
        json.dumps(
            {
                "updated_at": "2026-12-30T23:00:00Z",
                "counts": {"freebies": 1, "deals": 1, "coupons": 1, "courses": 1, "software": 1},
                "items": items,
            }
        ),
        encoding="utf-8",
    )
    out_dir = tmp_path / "content"
    assert build_site(ROOT_DIR / "config/apis.json", data_file, out_dir) == 0

    offer_pages = [p for p in (out_dir / "offers").glob("*.md") if p.name != "_index.md"]
    course_page = next(p.read_text(encoding="utf-8") for p in offer_pages if "AI Governance Foundations" in p.read_text(encoding="utf-8"))
    assert "Top AI & Productivity Discounts for Learners" not in course_page
    assert "Verified VPN, AI & Software Deals" not in course_page
    assert "ad.admitad.com" not in course_page
    assert "/go/" not in course_page
    assert "data-reveal-url=" not in course_page
    assert 'class="hvr-subtle-crosslink"' in course_page

    freebie_page = next(p.read_text(encoding="utf-8") for p in offer_pages if "Free Indie Action Game" in p.read_text(encoding="utf-8"))
    assert "Verified VPN, AI & Software Deals" not in freebie_page
    assert "Recommended Price Drops" not in freebie_page
    assert "ad.admitad.com" not in freebie_page
    assert "/go/" not in freebie_page
    assert "data-reveal-url=" not in freebie_page
    assert 'class="hvr-subtle-crosslink"' in freebie_page

    software_page = next(p.read_text(encoding="utf-8") for p in offer_pages if "Backup Utility Free License" in p.read_text(encoding="utf-8"))
    assert "Recommended AI & Software Deals" not in software_page
    assert "Verified VPN, AI & Software Deals" not in software_page
    assert "ad.admitad.com" not in software_page
    assert "/go/" not in software_page
    assert "data-reveal-url=" not in software_page
    assert 'class="hvr-subtle-crosslink"' in software_page

    deal_page = next(p.read_text(encoding="utf-8") for p in offer_pages if "Cyber Strategy Discount" in p.read_text(encoding="utf-8"))
    assert "Verified VPN, AI & Software Deals" in deal_page
    assert "ad.admitad.com" not in deal_page
    assert 'data-reveal-url="/go/' in deal_page

    courses_idx = (out_dir / "courses/_index.md").read_text(encoding="utf-8")
    assert "/go/" not in courses_idx
    assert "data-reveal-url=" not in courses_idx
    assert 'class="hvr-subtle-crosslink"' in courses_idx

    freebies_idx = (out_dir / "freebies/_index.md").read_text(encoding="utf-8")
    assert "/go/" not in freebies_idx
    assert "data-reveal-url=" not in freebies_idx
    assert 'class="hvr-subtle-crosslink"' in freebies_idx

    store_md = (out_dir / "stores/invideo/_index.md").read_text(encoding="utf-8")
    assert "Up to 50% Off (Updated December 2026)" in store_md
    assert "up to 50% off" in store_md

    cmp_md = (out_dir / "compare/invideo-vs-capcut/_index.md").read_text(encoding="utf-8")
    assert "Up to 50% Off (Updated December 2026)" in cmp_md
    assert "up to 50% off" in cmp_md

    ai_md = (out_dir / "ai-saas/_index.md").read_text(encoding="utf-8")
    assert "Up to 50% Off (Updated December 2026)" in ai_md
    assert "1 working codes" in ai_md

    coupons_md = (out_dir / "coupons/_index.md").read_text(encoding="utf-8")
    assert "Up to 50% Off (Updated December 2026)" in coupons_md
    assert "1 working codes" in coupons_md


def test_admitad_js_click_telemetry_headers_and_rule_cap(tmp_path: Path) -> None:
    # 1. JS human-click rewrite + hardened /go/* headers
    assert r"rawTarget.match(/^\/go\/([A-Za-z0-9_-]+)\/?$/)" in JS_BUNDLE
    assert "target='/go/'+gm[1]+'-h/';" in JS_BUNDLE
    assert "if(!ev.isTrusted||isLikelyBot()){return;}" in JS_BUNDLE

    headers_txt = (ROOT_DIR / "stage3_site/static/_headers").read_text(encoding="utf-8")
    assert "X-Robots-Tag: noindex, nofollow, noarchive" in headers_txt
    assert "Vary: User-Agent" in headers_txt

    # 2. _write_redirects_file separates Admitad direct_hit vs js_click across rotating domains without leaking subid1 to TakeDeals
    static_dir = tmp_path / "static"
    slugs = [
        (
            {
                "id": "adm_rot_1",
                "source": "admitad",
                "category": "coupon",
                "store": "InVideo WW",
                "url": "https://vxrlm.com/g/abc123/?i=4",
            },
            "adm_rot_1",
        ),
        (
            {
                "id": "td_ext_1",
                "source": "takedeals",
                "category": "coupon",
                "store": "Global YO",
                "url": "https://track.takedeals.example/c?p=9",
            },
            "td_ext_1",
        ),
    ]
    _write_redirects_file(static_dir, slugs, persist_map=False)
    redir = (static_dir / "_redirects").read_text(encoding="utf-8")
    assert "/go/adm_rot_1/ https://vxrlm.com/g/abc123/?i=4&subid=site_card_adm_rot_1&subid1=direct_hit&subid2=card 302" in redir
    assert "/go/adm_rot_1-h/ https://vxrlm.com/g/abc123/?i=4&subid=site_card_adm_rot_1&subid1=js_click&subid2=card 302" in redir
    assert "/go/adm_rot_1-modal/ https://vxrlm.com/g/abc123/?i=4&subid=site_modal_adm_rot_1&subid1=direct_hit&subid2=modal 302" in redir
    assert "/go/adm_rot_1-modal-h/ https://vxrlm.com/g/abc123/?i=4&subid=site_modal_adm_rot_1&subid1=js_click&subid2=modal 302" in redir
    assert "subid1=direct_hit&subid2=cmp_invideo-vs-capcut" in redir
    assert "subid1=js_click&subid2=cmp_invideo-vs-capcut" in redir
    td_lines = [ln for ln in redir.splitlines() if ln.startswith("/go/td_ext_1")]
    assert td_lines and all("subid1=" not in ln and "subid2=" not in ln for ln in td_lines)

    # 3. Rule count stays safely under Cloudflare Pages 2,000-rule limit
    rule_lines = [ln for ln in redir.splitlines() if ln.strip() and not ln.startswith("#")]
    assert len(rule_lines) < 1950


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
            "ai-saas/index.html",
            "courses/index.html",
            "stores/index.html",
            "earn/index.html",
            "transparency/index.html",
            "_redirects",
            "_headers",
            "robots.txt",
        ]
        for rel in required_pages:
            page = PUBLIC_DIR / rel
            assert page.exists(), f"Missing built page: {rel}"
            assert page.stat().st_size > 20
