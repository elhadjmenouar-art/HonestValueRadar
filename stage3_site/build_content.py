import concurrent.futures
import hashlib
import html
import io
import json
import logging
import os
import re
import sys
import textwrap
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import UTC, datetime
from email.utils import format_datetime
from pathlib import Path
from typing import Any

from stage3_site.site_assets import BANNER_SVGS, CSS_BUNDLE, JS_BUNDLE

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
LOGGER = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = ROOT_DIR / "config/apis.json"
DATA_FILE = ROOT_DIR / "data/verified_data.json"
CONTENT_DIR = ROOT_DIR / "stage3_site/content"
SITE_BASE_URL = "https://honestvalueradar.com"
TELEGRAM_CHANNEL_URL = "https://t.me/HonestValueRadarDeals"
_ACTIVE_SOCIAL_LINKS: dict[str, str] = {"telegram": TELEGRAM_CHANNEL_URL, "pinterest": "", "x": ""}
OFFER_MAP_FILE = ROOT_DIR / "data/offer_store_map.json"

CORE_STORE_PROFILES: dict[str, dict[str, Any]] = {
    "invideo": {
        "name": "InVideo",
        "domain": "invideo.io",
        "category": "AI & Video",
        "intro": "InVideo is an AI-powered video creation platform used by creators, marketers, and agencies to turn scripts and prompts into publish-ready videos. Compare verified monthly and annual promo codes below before subscribing.",
        "steps": [
            "Pick the best matching InVideo code above (monthly vs. annual plans often use different codes).",
            "Copy the promo code inside the popup and check whether it applies to InVideo AI or InVideo Studio.",
            "Open InVideo in your web browser, sign in, and select your target billing cycle.",
            "Paste the code into the promo/coupon box before completing checkout to confirm the final discount.",
        ],
        "faq": [
            ("Do InVideo promo codes work on both monthly and annual plans?", "Not always. Some InVideo codes only apply to annual Studio plans, while others unlock AI credits or first-month discounts. Always check the eligibility line inside the code popup."),
            ("Can I combine an InVideo coupon with a free trial?", "Usually only one promotion applies per checkout. If an account already started a trial or subscription, you may need to apply the code during a fresh upgrade."),
        ],
    },
    "capcut": {
        "name": "CapCut",
        "domain": "capcut.com",
        "category": "AI & Video",
        "intro": "CapCut Pro unlocks cloud templates, AI captions, advanced effects, and watermark-free exports for desktop and mobile editors. Web checkout is strongly recommended so promo codes and discounts apply cleanly.",
        "steps": [
            "Copy the verified CapCut Pro code above and read the plan eligibility terms.",
            "Open CapCut on your desktop or mobile web browser (avoid Apple App Store or Google Play billing if you want to enter a web promo code).",
            "Choose your CapCut Pro monthly or yearly plan on the checkout page.",
            "Enter the promo code before paying and verify the reduced total.",
        ],
        "faq": [
            ("Why didn't my CapCut Pro promo code work on iPhone or Android?", "Purchases billed through Apple App Store or Google Play ignore web coupon fields. Switch to CapCut's web checkout in a desktop browser to apply promo codes."),
            ("How often are CapCut codes updated here?", "Every 6 hours automatically. Expired codes are removed and fresh verified promotions appear here and on our Telegram channel."),
        ],
    },
    "aliexpress": {
        "name": "AliExpress",
        "domain": "aliexpress.com",
        "category": "Global Shopping",
        "intro": "AliExpress offers global discounts across electronics, home gear, and creator accessories. Promo codes on AliExpress are frequently tied to new accounts, minimum cart totals, or specific shipping regions—always verify eligibility before paying.",
        "steps": [
            "Check whether the AliExpress code is marked for New Users, a specific country, or a minimum spend.",
            "Copy the code from the popup and open AliExpress in your web browser (not the app, which can clear web tracking).",
            "Add qualifying items to your cart until you clear the minimum order threshold.",
            "Paste the promo code on the order review screen before finalizing payment.",
        ],
        "faq": [
            ("Why does AliExpress say 'Coupon not applicable'?", "Most AliExpress promo codes fail for one of three reasons: existing account trying a New User code, cart total below minimum spend, or a shipping country outside the code's region."),
            ("Should I use the AliExpress website or app with these codes?", "Using a desktop or mobile web browser is more reliable for applying web promo codes and keeping your checkout tracking intact."),
        ],
    },
    "redmagic": {
        "name": "Redmagic",
        "domain": "redmagic.gg",
        "category": "Gaming Hardware",
        "intro": "Redmagic sells gaming smartphones, mechanical keyboards, coolers, and monitors direct to players. We filter out discontinued device bundles so you only see current Redmagic promo codes and store discounts.",
        "steps": [
            "Review the Redmagic offer terms for minimum spend requirements or specific accessory eligibility.",
            "Copy the promo code from the reveal modal.",
            "Visit the official Redmagic regional store matching your shipping address.",
            "Apply the code at checkout and verify it does not conflict with another automatic bundle discount.",
        ],
        "faq": [
            ("Can I stack multiple Redmagic promo codes?", "No. Redmagic generally allows one promo code per order and excludes combining codes with existing bundle discounts."),
            ("Do Redmagic discounts vary by region?", "Yes. US, EU, UK, and Global Redmagic storefronts maintain separate pricing and promotions."),
        ],
    },
    "hyperhost": {
        "name": "HyperHost",
        "domain": "hyperhost.ua",
        "category": "Hosting & Cloud",
        "intro": "HyperHost provides web hosting, VPS servers, RDP setups, and VPN services with recurring lifetime-discount promotions on select plans.",
        "steps": [
            "Choose the HyperHost hosting, VPS, or VPN promotion that fits your billing period.",
            "Copy the promo code (if required) from the modal.",
            "Select your server location and billing cycle on HyperHost's checkout page.",
            "Paste the code before submitting payment to lock in any first-order or lifetime discount.",
        ],
        "faq": [
            ("Do HyperHost lifetime discounts apply to renewals?", "Select HyperHost promo codes explicitly state lifetime discounts covering both the initial order and renewals. Verify the offer terms before selecting a cycle."),
            ("Is a promo code always required for HyperHost?", "No. Some VPS and Windows license deals auto-apply directly through the verified partner link."),
        ],
    },
    "turbovpn": {
        "name": "TurboVPN",
        "domain": "turbovpn.com",
        "category": "VPN & Security",
        "intro": "TurboVPN offers cross-platform encrypted VPN plans with steep multi-year discounts. Most TurboVPN promotions auto-apply through the official landing link with no manual code needed.",
        "steps": [
            "Select the TurboVPN 12-month or 24-month plan deal above.",
            "Click through to the official TurboVPN pricing page using the verified web link.",
            "Confirm the promotional discount and bonus months are already reflected in the cart.",
            "Complete checkout in your browser and install the app on your devices.",
        ],
        "faq": [
            ("Do I need a TurboVPN coupon code?", "Usually no—TurboVPN applies its largest 12- and 24-month discounts automatically via the official promo link."),
            ("Are TurboVPN discounts valid for renewals?", "Promotional rates typically apply to the first billing term. Check renewal pricing before committing to a long-term plan."),
        ],
    },
    "gshopper": {
        "name": "Gshopper",
        "domain": "gshopper.com",
        "category": "Global Shopping",
        "intro": "Gshopper sells global tech gadgets, scooters, smart home appliances, and phones with flat-currency promo codes. Always confirm whether a code applies to your specific regional storefront before ordering.",
        "steps": [
            "Check the exact flat discount (e.g., €10 / $10 off) and any site restriction listed in the terms.",
            "Copy the Gshopper code in the popup modal.",
            "Open the matching Gshopper product page in your browser and confirm regional shipping availability.",
            "Enter the promo code in the cart discount field before completing payment.",
        ],
        "faq": [
            ("Why are Gshopper codes shown in $ or € instead of %?", "Gshopper issues fixed-amount vouchers rather than percentages. We display the real currency amount honestly so you know the exact savings."),
            ("What if a Gshopper coupon doesn't apply?", "Confirm your cart matches the designated product and regional Gshopper storefront—codes are often tied to specific SKUs or warehouses."),
        ],
    },
    "homestyler": {
        "name": "Homestyler",
        "domain": "homestyler.com",
        "category": "3D & Design",
        "intro": "Homestyler is a browser-based 3D floor planning and interior design suite. Use verified promo codes to reduce the cost of monthly, quarterly, or annual design memberships.",
        "steps": [
            "Check if the Homestyler code targets 3-, 6-, or 12-month plans.",
            "Copy the code inside the modal popup.",
            "Open Homestyler in your browser and pick the eligible membership tier.",
            "Paste the promo code at checkout and verify the final billing total.",
        ],
        "faq": [
            ("Can Homestyler codes stack on existing discounts?", "Select Homestyler codes apply in addition to subscription savings—check each offer's terms inside the popup."),
        ],
    },
    "vevor": {
        "name": "Vevor",
        "domain": "vevor.com",
        "category": "Tools & Home",
        "intro": "Vevor ships workshop tools, home equipment, and commercial gear direct from regional warehouses. Check store-wide percentage codes and new-arrival promos below.",
        "steps": [
            "Pick the Vevor code matching your region (US or Global).",
            "Copy the promo code inside the modal.",
            "Add eligible items to your cart on Vevor.com in your browser.",
            "Apply the code at checkout to confirm the discount before payment.",
        ],
        "faq": [
            ("Do Vevor promo codes apply sitewide?", "Many Vevor codes work across most categories, while others target new arrivals or specific regional warehouses."),
        ],
    },
    "clevguard": {
        "name": "ClevGuard",
        "domain": "clevguard.com",
        "category": "VPN & Security",
        "intro": "ClevGuard develops parental control and device safety utilities. Compare verified sitewide discount codes and product release promos below.",
        "steps": [
            "Copy the active ClevGuard coupon code.",
            "Choose your software product and license duration on ClevGuard's website.",
            "Enter the code in the coupon box on the checkout page.",
        ],
        "faq": [
            ("Do ClevGuard codes work on all plans?", "Sitewide codes typically cover most plans, though flash product launches may restrict eligibility to selected editions."),
        ],
    },
    "gamivo": {
        "name": "Gamivo",
        "domain": "gamivo.com",
        "category": "PC Games",
        "intro": "Gamivo is a digital game key marketplace featuring PC and console codes. Double-check region activation flags and basket limits before applying a discount code.",
        "steps": [
            "Copy the Gamivo promo code and check the maximum basket value or SMART eligibility.",
            "Verify that the game key activates in your country before adding it to your cart.",
            "Paste the code at checkout and check whether optional SMART subscriptions are enabled.",
        ],
        "faq": [
            ("Are Gamivo promo codes valid for every user?", "Some codes work for all shoppers up to a basket cap, while others require a new SMART membership."),
        ],
    },
    "hostinger": {
        "name": "Hostinger",
        "domain": "hostinger.com",
        "category": "Hosting & Cloud",
        "intro": "Hostinger offers affordable shared hosting, WordPress, and VPS plans with automatic promotional pricing and occasional extra promo codes.",
        "steps": [
            "Open the verified Hostinger promo link in your browser.",
            "Select your hosting plan and desired billing duration.",
            "Enter any listed coupon code on the cart page before checkout.",
        ],
        "faq": [
            ("When does Hostinger give the deepest discount?", "Hostinger applies its steepest per-month rates on longer 24- and 48-month terms."),
        ],
    },
    "nordvpn": {
        "name": "NordVPN",
        "domain": "nordvpn.com",
        "category": "VPN & Security",
        "intro": "NordVPN is a widely used privacy and VPN service offering seasonal multi-year bundles and bonus months via official partner links.",
        "steps": [
            "Click through using the verified NordVPN offer link in your browser.",
            "Confirm the discount percentage and bonus months on the checkout summary.",
            "Complete payment and install NordVPN on your devices.",
        ],
        "faq": [
            ("Is a manual code needed for NordVPN?", "Most NordVPN promotions auto-apply through the verified partner URL without requiring a manual code."),
        ],
    },
}

COMPARISON_HUBS: dict[str, dict[str, Any]] = {
    "invideo-vs-capcut": {
        "title": "InVideo vs CapCut Pro (2026): Which AI Video Editor Wins?",
        "short_title": "InVideo vs CapCut Pro",
        "tag": "AI & Video",
        "meta_desc": "Honest side-by-side comparison of InVideo and CapCut Pro for creators, marketers, and editors — features, billing tips, and live verified promo codes.",
        "subtitle": "Compare script-to-video AI automation (InVideo) against fast social timeline editing (CapCut Pro), with live verified promo codes for both.",
        "brands": ["invideo", "capcut"],
        "verdicts": [
            {
                "brand": "invideo",
                "badge": "Best for AI Scripts & Ads",
                "is_winner": True,
                "best_for": "Marketers, faceless YouTube channels & agencies",
                "note": "Stronger prompt-to-video workflow, AI voiceovers, and web-first promo codes across monthly and annual plans.",
                "pros": ["Turns text prompts into finished scripts & scenes", "Browser-first — works on any laptop or OS", "Frequent verified web promo codes"],
                "cons": ["Less granular manual timeline control", "Higher-tier AI minutes require paid plans"],
            },
            {
                "brand": "capcut",
                "badge": "Best for Social Reels & TikTok",
                "is_winner": False,
                "best_for": "Short-form creators who edit manually on desktop/mobile",
                "note": "Faster template-driven timeline editing and auto captions. Always subscribe on the web browser so promo codes apply.",
                "pros": ["Fastest auto-captions & viral templates", "Generous free desktop & mobile editor", "Ideal for TikTok, Reels & Shorts"],
                "cons": ["App Store billing blocks web promo codes", "Less suited for automated AI script generation"],
            },
        ],
        "rows": [
            ("Primary Workflow", "AI prompt/script-to-video & stock library", "Hands-on timeline editor with viral templates"),
            ("Best Use Case", "Marketing ads, explainers, faceless YouTube", "TikTok, Reels, Shorts & creator vlogs"),
            ("Platform Focus", "Browser-first (works on any OS)", "Desktop app, mobile app & web editor"),
            ("Promo Code Tip", "Codes differ between AI vs. Studio & monthly vs. annual", "Use web checkout — App Store billing blocks codes"),
            ("Free Option", "Free tier / trial promos available", "Generous free editor with Pro asset locks"),
        ],
        "faq": [
            ("Should I buy InVideo or CapCut Pro for YouTube?", "Pick InVideo if you want AI to draft scripts, scenes, and voiceovers from prompts. Pick CapCut Pro if you already film your own footage and want quick captions and effects."),
            ("Why use web checkout for CapCut Pro promo codes?", "Subscriptions purchased via Apple App Store or Google Play bypass web coupon boxes and affiliate discounts."),
        ],
    },
    "turbovpn-vs-nordvpn": {
        "title": "TurboVPN vs NordVPN (2026): Privacy, Value & Best Deals",
        "short_title": "TurboVPN vs NordVPN",
        "tag": "VPN & Security",
        "meta_desc": "Compare TurboVPN vs NordVPN on everyday privacy, long-term pricing discounts, device coverage, and verified partner offers updated automatically.",
        "subtitle": "Budget-friendly simplicity (TurboVPN) vs. flagship privacy ecosystem (NordVPN) — see which VPN fits your budget before locking in a multi-year plan.",
        "brands": ["turbovpn", "nordvpn"],
        "verdicts": [
            {
                "brand": "nordvpn",
                "badge": "Best Overall Privacy",
                "is_winner": True,
                "best_for": "Power users, streaming, travel & extra threat protection",
                "note": "Widely trusted for speed, audited security architecture, and bundled multi-year deals applied directly via partner link.",
                "pros": ["Audited privacy & flagship security extras", "Strong speeds for streaming & remote work", "Reliable multi-year bundle savings"],
                "cons": ["Higher upfront cost than starter VPNs", "Best pricing locked to 1–2 year plans"],
            },
            {
                "brand": "turbovpn",
                "badge": "Best Budget Starter",
                "is_winner": False,
                "best_for": "Everyday browsing & steep 12-to-24-month promo savings",
                "note": "Simple setup with frequent auto-applied 12- and 24-month discounts plus bonus months — no manual coupon code needed.",
                "pros": ["Simple one-tap apps for beginners", "Steep 12/24-month discounts + bonus months", "No manual promo code required"],
                "cons": ["Fewer advanced privacy/threat tools", "Check renewal pricing after intro term"],
            },
        ],
        "rows": [
            ("Target Buyer", "Casual users wanting simple low-cost protection", "Privacy-focused users, travelers & power users"),
            ("Discount Style", "Auto-applied multi-year + bonus months", "Seasonal bundles & multi-year partner savings"),
            ("Setup Complexity", "One-tap beginner apps", "Rich settings, split tunneling & security extras"),
            ("Coupon Required?", "No — discount applies via verified link", "Usually no — applied directly at checkout"),
            ("Renewal Advice", "Verify renewal price after first term", "Check 1-year vs. 2-year total before paying"),
        ],
        "faq": [
            ("Do I need a promo code for TurboVPN or NordVPN?", "Most of the deepest TurboVPN and NordVPN discounts auto-apply through the official partner link without needing to type a coupon code."),
            ("Which VPN is better if I only care about lowest upfront price?", "TurboVPN's 12- and 24-month promo links typically emphasize steep introductory savings, while NordVPN shines if you want flagship features alongside long-term discounts."),
        ],
    },
    "hostinger-vs-hyperhost": {
        "title": "Hostinger vs HyperHost (2026): Best Hosting & VPS Deals",
        "short_title": "Hostinger vs HyperHost",
        "tag": "Hosting & Cloud",
        "meta_desc": "Hostinger vs HyperHost comparison covering WordPress hosting, VPS/RDP servers, lifetime coupon offers, and renewal terms.",
        "subtitle": "Compare beginner-friendly global WordPress hosting (Hostinger) with budget VPS, Windows RDP & lifetime discount promos (HyperHost).",
        "brands": ["hostinger", "hyperhost"],
        "verdicts": [
            {
                "brand": "hostinger",
                "badge": "Best for WordPress & Beginners",
                "is_winner": True,
                "best_for": "Blogs, affiliate sites, small businesses & fast setup",
                "note": "Streamlined custom control panel (hPanel), strong onboarding, and deepest discounts on 24- and 48-month terms.",
                "pros": ["Beginner-friendly hPanel & quick WordPress setup", "Includes domain/email bundles on core plans", "Strong introductory multi-year pricing"],
                "cons": ["Higher renewal rates after initial term", "Less specialized for niche Windows RDP setups"],
            },
            {
                "brand": "hyperhost",
                "badge": "Best for VPS & Lifetime Promos",
                "is_winner": False,
                "best_for": "Developers, RDP setups & recurring renewal discounts",
                "note": "Standout recurring lifetime-discount codes on select hosting, VPS, and VPN plans plus Windows Server RDP promos.",
                "pros": ["Lifetime % discount codes on select plans", "Strong VPS & Windows RDP options", "Recurring renewal savings where noted"],
                "cons": ["Less polished UI than mainstream hPanel", "Fewer beginner website-builder bundles"],
            },
        ],
        "rows": [
            ("Best For", "WordPress, landing pages & beginner sites", "VPS, RDP setups & recurring renewal savings"),
            ("Control Panel", "Custom beginner-friendly hPanel", "Classic hosting/VPS management options"),
            ("Promo Type", "Deep upfront term discounts (24–48 mo)", "Lifetime % promo codes & VPS/RDP deals"),
            ("Renewal Pricing", "Plan for higher standard renewal after promo", "Select codes explicitly discount renewals too"),
            ("Extra Services", "Domains, email, website builder", "VPN add-ons & Windows Server licenses"),
        ],
        "faq": [
            ("Does HyperHost really offer lifetime discounts?", "Select HyperHost promo codes explicitly cover both the initial purchase and renewals. Always verify the terms inside the reveal modal."),
            ("Which host is easier for launching a first website?", "Hostinger offers a smoother onboarding flow for WordPress and static/business sites, while HyperHost suits users specifically hunting for VPS/RDP or lifetime coupons."),
        ],
    },
    "best-ai-video-tools-deals": {
        "title": "Best AI Video Tools Deals & Promo Codes (2026)",
        "short_title": "Best AI Video Tools",
        "tag": "Roundup Guide",
        "meta_desc": "Compare top AI video, editing, and visual tools with verified live promo codes: InVideo, CapCut Pro, Wondershare, and Retouch4me.",
        "subtitle": "A practical shortlist of AI video & creator tools with verified promo codes and automatic discounts — checked every 6 hours.",
        "brands": ["invideo", "capcut", "wondershare", "retouch4me"],
        "verdicts": [
            {
                "brand": "invideo",
                "badge": "Top AI Script-to-Video",
                "is_winner": True,
                "best_for": "Automated ads, explainers & faceless channels",
                "note": "Turn text prompts into full videos quickly with frequent annual and AI-plan promo codes.",
                "pros": ["Fastest prompt-to-video automation", "Reliable verified annual plan codes"],
                "cons": ["Best for AI scenes over raw camera footage"],
            },
            {
                "brand": "capcut",
                "badge": "Top Social Editor",
                "is_winner": False,
                "best_for": "Reels, TikTok & Shorts creators",
                "note": "Fastest captioning and template workflow; check out via desktop browser for promo codes.",
                "pros": ["Industry-favorite captions & templates", "Strong free tier across devices"],
                "cons": ["Must check out on web to redeem codes"],
            },
            {
                "brand": "retouch4me",
                "badge": "Top AI Photo/Visual Add-on",
                "is_winner": False,
                "best_for": "Photographers & thumbnail retouchers",
                "note": "Automated AI retouching plugins with verified partner discounts and cloud bonuses.",
                "pros": ["Natural AI portrait & thumbnail retouching", "Cloud bonuses + partner discounts"],
                "cons": ["Niche focus (photos/thumbnails, not editing)"],
            },
        ],
        "rows": [
            ("InVideo", "Prompt-to-video & AI ads", "Browser-based", "Verified promo codes often available"),
            ("CapCut Pro", "Short-form social editing", "Web / Desktop / Mobile", "Use web checkout for codes"),
            ("Retouch4me", "AI photo & portrait plugins", "Desktop / Cloud", "Partner discounts & bonus offers"),
            ("Wondershare", "Full desktop video editing", "Windows / macOS", "Check AI & SaaS feed for active drops"),
        ],
        "faq": [
            ("How do you verify these AI video tool promo codes?", "Every promo code is pulled from authorized affiliate feeds, stripped of misleading flat-currency labels, and re-verified automatically every 6 hours."),
            ("Can I get notified when a new AI video code drops?", "Yes — join @HonestValueRadarDeals on Telegram for real-time verified promo alerts."),
        ],
    },
}

STORE_TO_COMPARISONS: dict[str, list[str]] = {}
for _cmp_slug, _cmp_cfg in COMPARISON_HUBS.items():
    for _b in _cmp_cfg.get("brands", []):
        STORE_TO_COMPARISONS.setdefault(_b, []).append(_cmp_slug)

NO_CODE_VALUES = {"", "NOT REQUIRED", "NONE", "N/A", "NO CODE", "AUTO", "-"}

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

META_TAG_RE = re.compile(r"<meta\s+[^>]+>", re.IGNORECASE)
META_PROP_RE = re.compile(
    r"""(?:property|name)\s*=\s*["'](og:image|og:image:secure_url|twitter:image|twitter:image:src)["']""",
    re.IGNORECASE,
)
META_CONTENT_RE = re.compile(
    r"""content\s*=\s*["']([^"']+)["']""",
    re.IGNORECASE,
)

NON_ENGLISH_PROMO_PATTERNS = (
    r"[\u0400-\u04FF]",
    r"[\u3040-\u30FF\u4E00-\u9FFF\uAC00-\uD7AF]",
    r"[\u0590-\u05FF\u0600-\u06FF\u0370-\u03FF\u0E00-\u0E7F\u0900-\u097F]",
    r"[\u0102\u0103\u0110\u0111\u0128\u0129\u0168\u0169\u01A0\u01A1\u01AF\u01B0\u1EA0-\u1EF9]",
    r"[¡¿]",
    r"\b(?:kh[oó]a\s+h[oọ]c|h[oọ]c\s+ti[eế]ng|ti[eế]ng\s+anh|mi[eễ]n\s+ph[ií]|l[aậ]p\s+tr[iì]nh|d[aà]nh\s+cho)\b",
    r"\b(?:belajar\s+bahasa|bahasa\s+inggris|kursus|pelatihan|melalui|dialog\s+nyata)\b",
    r"\bsuper\s+ofertas\b",
    r"\bdescuentos?\b|\bcupones?\b|\bcurso\s+de\b|\baprende\s+a\b",
    r"\bmejores\s+marcas\b",
    r"\bprecio\s+m[aá]s\s+bajo\b",
    r"\bdo\s+brasil\b|\bdesconto\b|\bcupom\b|\bfrete\s+gr[aá]tis\b",
    r"\bvendedores\s+locais\b|\bentrega\s+expressa\b",
    r"\bgutschein\b|\brabatt(?:code)?\b|\bversandkostenfrei\b",
    r"\bcodes?\s+promo\b|\br[eé]duction\b|\blivraison\s+gratuite\b",
    r"\bsconto\b|\bcodice\s+sconto\b|\bspedizione\s+gratuita\b",
    r"\bindirim(?:ler|leri|li)?\b|\bpromosyon(?:\s+kodu)?\b|\b[uü]cretsiz\b|\bf[iı]rsat(?:lar)?\b|\bkupon(?:lar|u)?\b",
)

AI_SAAS_KEYWORDS = (
    "invideo",
    "homestyler",
    "wondershare",
    "filmora",
    "capcut",
    "parallels",
    "retouch4me",
    "vectorstock",
    "clevguard",
    "tapfiliate",
    "2ndnumber",
    "netwall",
    "hyperhost",
    "hide expert",
    "hidemyname",
    "turbovpn",
    "nordvpn",
    "proton",
    "lumo",
    "norton",
    "keeper",
    "wps",
    "hostinger",
    "namecheap",
    "semrush",
    "pcloud",
    "canva",
    "adobe",
    "surfshark",
    "expressvpn",
    "kaspersky",
    "bitdefender",
    "malwarebytes",
    "grammarly",
    "notion",
    "chatgpt",
    "openai",
    "cloud",
    "hosting",
    "vpn",
    "antivirus",
    "saas",
    "software",
    "ai",
    "esim",
    "cybersecurity",
    "password",
    "backup",
    "vps",
    "server",
    "domain",
    "pdf",
    "video editor",
    "photo editor",
    "3d",
    "productivity",
    "automation",
    "api",
    "developer",
    "design",
)

SAAS_TOPIC_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "AI & Video",
        (
            "invideo",
            "filmora",
            "wondershare",
            "capcut",
            "retouch4me",
            "lumo",
            "ai",
            "video",
            "audio",
            "voice",
            "editor",
        ),
    ),
    (
        "3D & Design",
        (
            "homestyler",
            "vectorstock",
            "design",
            "3d",
            "photo",
            "canva",
            "adobe",
            "graphic",
            "render",
            "xp-pen",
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
            "keeper",
            "antivirus",
            "security",
            "password",
            "privacy",
            "malware",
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
            "backup",
        ),
    ),
    (
        "Productivity",
        (
            "parallels",
            "tapfiliate",
            "2ndnumber",
            "wps",
            "office",
            "pdf",
            "recovery",
            "cleaner",
            "utility",
            "notion",
            "grammarly",
            "disk",
            "driver",
        ),
    ),
)

BRAND_DOMAINS: tuple[tuple[str, tuple[str, ...], str], ...] = (
    ("Steam", ("steam",), "store.steampowered.com"),
    ("Epic Games", ("epic",), "store.epicgames.com"),
    ("GOG", ("gog",), "gog.com"),
    ("itch.io", ("itch.io", "itchio"), "itch.io"),
    ("IndieGala", ("indiegala",), "indiegala.com"),
    ("Humble", ("humble",), "humblebundle.com"),
    ("Fanatical", ("fanatical",), "fanatical.com"),
    ("Green Man Gaming", ("green man", "greenmangaming", "gmg"), "greenmangaming.com"),
    ("PlayStation", ("playstation", "ps4", "ps5"), "playstation.com"),
    ("Xbox", ("xbox",), "xbox.com"),
    ("Nintendo", ("nintendo", "switch"), "nintendo.com"),
    ("Android", ("android", "google play"), "android.com"),
    ("iOS", ("ios", "iphone", "ipad", "app store"), "apple.com"),
    ("Ubisoft", ("ubisoft", "uplay"), "ubisoft.com"),
    ("EA", ("ea app", "origin", "electronic arts"), "ea.com"),
    ("Amazon", ("amazon", "prime gaming"), "amazon.com"),
    ("Microsoft", ("microsoft", "windows"), "microsoft.com"),
    ("AliExpress", ("aliexpress",), "aliexpress.com"),
    ("InVideo", ("invideo",), "invideo.io"),
    ("Homestyler", ("homestyler",), "homestyler.com"),
    ("Wondershare", ("wondershare", "filmora"), "wondershare.com"),
    ("CapCut", ("capcut",), "capcut.com"),
    ("Parallels", ("parallels",), "parallels.com"),
    ("Retouch4me", ("retouch4me",), "retouch4me.com"),
    ("VectorStock", ("vectorstock",), "vectorstock.com"),
    ("ClevGuard", ("clevguard",), "clevguard.com"),
    ("Tapfiliate", ("tapfiliate",), "tapfiliate.com"),
    ("2ndNumber", ("2ndnumber",), "2ndnumber.tel"),
    ("Netwall", ("netwall",), "netwall.com"),
    ("HyperHost", ("hyperhost",), "hyperhost.ua"),
    ("Hide Expert VPN", ("hide expert",), "hideexpertvpn.com"),
    ("hidemy.name VPN", ("hidemyname", "hidemy.name"), "hidemy.name"),
    ("TurboVPN", ("turbovpn", "turbo vpn"), "turbovpn.com"),
    ("Proton Lumo", ("lumo",), "proton.me"),
    ("NordVPN", ("nordvpn",), "nordvpn.com"),
    ("Proton VPN", ("proton",), "protonvpn.com"),
    ("Norton", ("norton",), "norton.com"),
    ("Keeper", ("keeper",), "keepersecurity.com"),
    ("WPS Office", ("wps",), "wps.com"),
    ("Hostinger", ("hostinger",), "hostinger.com"),
    ("Global YO", ("global yo",), "globalyo.com"),
    ("Letisim", ("letisim",), "letisim.com"),
    ("Razer", ("razer",), "razer.com"),
    ("Redmagic", ("redmagic",), "redmagic.gg"),
    ("Govee", ("govee",), "govee.com"),
    ("Gshopper", ("gshopper",), "gshopper.com"),
    ("Udemy", ("udemy",), "udemy.com"),
    ("Coursera", ("coursera",), "coursera.org"),
    ("italki", ("italki",), "italki.com"),
    ("Kinguin", ("kinguin",), "kinguin.net"),
    ("Gamivo", ("gamivo",), "gamivo.com"),
    ("G2A", ("g2a",), "g2a.com"),
    ("Gameseal", ("gameseal",), "gameseal.com"),
    ("Vevor", ("vevor",), "vevor.com"),
    ("Joom", ("joom",), "joom.com"),
    ("XP-PEN", ("xp-pen", "xp pen", "xppen"), "xp-pen.com"),
    ("Giveaway of the Day", ("giveaway of the day", "giveawayoftheday"), "giveawayoftheday.com"),
    ("SharewareOnSale", ("sharewareonsale",), "sharewareonsale.com"),
    ("WinningPC", ("winningpc",), "winningpc.com"),
    ("Freecash", ("freecash",), "freecash.com"),
    ("Pawns.app", ("pawns",), "pawns.app"),
    ("GamersGate", ("gamersgate",), "gamersgate.com"),
    ("Gamesplanet", ("gamesplanet",), "gamesplanet.com"),
    ("WinGameStore", ("wingamestore",), "wingamestore.com"),
    ("2Game", ("2game",), "2game.com"),
    ("Noctre", ("noctre",), "noctre.com"),
    ("Voidu", ("voidu",), "voidu.com"),
    ("DLGamer", ("dlgamer",), "dlgamer.com"),
)


def _esc(value: Any) -> str:
    return html.escape(str(value or ""), quote=True)


def _slug(raw_id: str, idx: int) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "-", raw_id).strip("-").lower()
    return cleaned or f"offer-{idx}"


def _brand_slug(name: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", str(name or "").lower()).strip("-")
    return cleaned or "brand"


def _is_real_code(code: Any) -> bool:
    return str(code or "").strip().upper() not in NO_CODE_VALUES


def _is_non_english_promo(item: dict[str, Any]) -> bool:
    blob = f"{item.get('title', '')} {item.get('description', '')}"
    return any(
        re.search(pat, blob, re.IGNORECASE) for pat in NON_ENGLISH_PROMO_PATTERNS
    )


def _normalize_store(raw_store: str) -> str:
    cleaned = re.sub(
        r"\s+(?:Many\s+GEOs?|WW|Global|US|UK|EU)$",
        "",
        str(raw_store or "").strip(),
        flags=re.I,
    )
    return cleaned or "Official Store"


def _has_word(blob: str, kw: str) -> bool:
    return bool(re.search(rf"(?<!\w){re.escape(kw)}(?!\w)", blob, re.IGNORECASE))


def _is_ai_saas_coupon(item: dict[str, Any]) -> bool:
    blob = f"{item.get('store', '')} {item.get('title', '')}".lower()
    return any(_has_word(blob, kw) for kw in AI_SAAS_KEYWORDS)


def _saas_topic(item: dict[str, Any]) -> str:
    existing = str(item.get("topic") or "").strip()
    if existing and existing != "Productivity":
        return existing
    blob = f"{item.get('store', '')} {item.get('title', '')} {item.get('description', '')}".lower()
    for label, keys in SAAS_TOPIC_RULES:
        if any(_has_word(blob, k) for k in keys):
            return label
    return existing or "Productivity"


def _price_drop_topic(item: dict[str, Any]) -> str:
    cat = str(item.get("category") or "").strip().lower()
    if cat == "deal":
        return "Games"
    topic = _saas_topic(item)
    if topic in {"AI & Video", "3D & Design", "Hosting & Cloud"}:
        return "AI & Tech"
    return "Software"


def _favicon_url(domain: str) -> str:
    return f"https://www.google.com/s2/favicons?domain={domain}&sz=128"


def _upgrade_image_url(url: str) -> str:
    if not url:
        return ""
    if url.startswith("http://cdn.admitad.com/"):
        url = "https://" + url[len("http://"):]
    if "steamstatic.com" in url or "akamaihd.net" in url:
        return re.sub(
            r"/capsule_(?:sm_120|184x69|231x87)\.jpg",
            "/header.jpg",
            url,
        )
    if "udemycdn.com/course/" in url:
        return re.sub(r"/(?:125_H|240x135|304x171)/", "/480x270/", url)
    return url


def _format_rating_label(item: dict[str, Any], full_stars: bool = False) -> str:
    try:
        val = float(item.get("rating") or 0)
    except (TypeError, ValueError):
        return ""
    if val <= 0:
        return ""
    score_5 = val if val <= 5.0 else (val / 20.0 if val <= 100.0 else 0.0)
    if score_5 <= 0:
        return ""
    if full_stars:
        filled = min(5, max(1, int(round(score_5))))
        stars = "★" * filled + "☆" * (5 - filled)
        return f"{stars} {score_5:.1f}"
    return f"★ {score_5:.1f}"


def _format_expiry_label(date_str: Any) -> str:
    cleaned = str(date_str or "").strip()
    if not cleaned or cleaned.upper() in {"N/A", "NONE"}:
        return ""
    parsed: datetime | None = None
    try:
        parsed = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                parsed = datetime.strptime(cleaned, fmt).replace(tzinfo=UTC)
                break
            except ValueError:
                continue
    if parsed is None:
        return ""
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    if parsed < datetime.now(UTC):
        return ""
    return parsed.strftime("Ends %b %d")


def _match_brands(raw_text: str) -> list[tuple[str, str]]:
    low = str(raw_text or "").lower()
    matched: list[tuple[str, str]] = []
    for label, keys, domain in BRAND_DOMAINS:
        if any(k in low for k in keys):
            matched.append((label, domain))
    return matched


def _brand_domain(name: str) -> str:
    found = _match_brands(name)
    if found:
        return found[0][1]
    clean = re.sub(r"[^a-z0-9]", "", name.lower())
    return f"{clean}.com" if clean else ""


def _extract_og_image_from_html(html_text: str, base_url: str) -> str:
    candidates: list[tuple[int, str]] = []
    for tag in META_TAG_RE.findall(html_text[:120000]):
        prop_m = META_PROP_RE.search(tag)
        if not prop_m:
            continue
        cont_m = META_CONTENT_RE.search(tag)
        if not cont_m:
            continue
        raw_url = html.unescape(cont_m.group(1).strip())
        if not raw_url or raw_url.startswith("data:"):
            continue
        abs_url = urllib.parse.urljoin(base_url, raw_url)
        if not abs_url.startswith(("https://", "http://")):
            continue
        if abs_url.lower().split("?", 1)[0].endswith((".svg", ".ico")):
            continue
        prio = 0 if prop_m.group(1).lower().startswith("og:image") else 1
        candidates.append((prio, abs_url))
    if not candidates:
        return ""
    candidates.sort(key=lambda x: x[0])
    return candidates[0][1]


BRAND_COVER_VERSION = "v2"


def _fit_cover_font(draw: Any, text: str, max_w: int, start_size: int, min_size: int) -> Any:
    size = start_size
    while size >= min_size:
        font = _load_pil_font(size, bold=True)
        bbox = draw.textbbox((0, 0), text, font=font)
        if (bbox[2] - bbox[0]) <= max_w:
            return font
        size -= 2
    return _load_pil_font(min_size, bold=True)


def _fit_cover_sub_font(draw: Any, text: str, max_w: int, start_size: int, min_size: int) -> Any:
    size = start_size
    while size >= min_size:
        font = _load_pil_font(size, bold=False)
        bbox = draw.textbbox((0, 0), text, font=font)
        if (bbox[2] - bbox[0]) <= max_w:
            return font
        size -= 1
    return _load_pil_font(min_size, bold=False)


def _wrap_text_to_width(draw: Any, text: str, font: Any, max_w: int, max_lines: int = 2) -> list[str]:
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    cur = words[0]
    for word in words[1:]:
        cand = f"{cur} {word}"
        bb = draw.textbbox((0, 0), cand, font=font)
        if (bb[2] - bb[0]) <= max_w:
            cur = cand
        else:
            lines.append(cur)
            cur = word
    lines.append(cur)
    if len(lines) <= max_lines:
        return lines
    trimmed = lines[:max_lines]
    last = trimmed[-1].rstrip(" .,-•")
    while last and draw.textbbox((0, 0), f"{last}...", font=font)[2] > max_w:
        last = last[:-1].rstrip(" .,-•")
    trimmed[-1] = f"{last}..." if last else "..."
    return trimmed


def _render_fallback_brand_cover(
    store_norm: str,
    domain: str,
    topic: str,
    out_path: Path,
) -> bool:
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return False

    width, height = 800, 450
    palettes = {
        "AI & Video": ((12, 18, 44), (79, 70, 229), (14, 165, 233)),
        "3D & Design": ((20, 14, 46), (124, 58, 237), (236, 72, 153)),
        "VPN & Security": ((8, 24, 38), (5, 150, 105), (56, 189, 248)),
        "Hosting & Cloud": ((10, 20, 42), (37, 99, 235), (16, 185, 129)),
        "Productivity": ((15, 23, 42), (79, 70, 229), (99, 102, 241)),
    }
    bg_dark, accent_a, accent_b = palettes.get(
        topic, ((15, 23, 42), (79, 70, 229), (16, 185, 129))
    )

    canvas = Image.new("RGB", (width, height), bg_dark)
    draw = ImageDraw.Draw(canvas, "RGBA")

    # Smooth horizontal gradient base
    for x in range(0, width, 4):
        ratio = x / float(width)
        r = int(bg_dark[0] * (1 - ratio * 0.45) + accent_a[0] * (ratio * 0.45))
        g = int(bg_dark[1] * (1 - ratio * 0.45) + accent_a[1] * (ratio * 0.45))
        b = int(bg_dark[2] * (1 - ratio * 0.45) + accent_a[2] * (ratio * 0.45))
        draw.rectangle([(x, 0), (x + 4, height)], fill=(r, g, b, 255))

    # Decorative tech glow rings
    draw.ellipse([(480, -110), (920, 330)], fill=(accent_b[0], accent_b[1], accent_b[2], 55))
    draw.ellipse([(-120, 220), (260, 560)], fill=(accent_a[0], accent_a[1], accent_a[2], 65))
    draw.ellipse([(540, 40), (840, 340)], outline=(255, 255, 255, 28), width=2)
    draw.ellipse([(585, 85), (795, 295)], outline=(255, 255, 255, 40), width=2)

    # Glass center card (safe right edge at x=744)
    card_x0, card_y0, card_x1, card_y1 = 56, 74, width - 56, height - 74
    draw.rounded_rectangle(
        [(card_x0, card_y0), (card_x1, card_y1)],
        radius=28,
        fill=(15, 23, 42, 165),
        outline=(255, 255, 255, 42),
        width=2,
    )

    # Brand favicon tile vertically centered inside the glass card
    tile_sz = 128
    ix0 = 96
    iy0 = card_y0 + (card_y1 - card_y0 - tile_sz) // 2
    draw.rounded_rectangle([(ix0, iy0), (ix0 + tile_sz, iy0 + tile_sz)], radius=24, fill=(255, 255, 255, 245))
    icon_loaded = False
    if domain:
        try:
            req = urllib.request.Request(
                _favicon_url(domain),
                headers={"User-Agent": BROWSER_UA},
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                raw_ico = resp.read()
            with Image.open(io.BytesIO(raw_ico)) as ico_im:
                ico_rgba = ico_im.convert("RGBA")
                ico_rgba.thumbnail((84, 84), Image.Resampling.LANCZOS)
                px = ix0 + (tile_sz - ico_rgba.width) // 2
                py = iy0 + (tile_sz - ico_rgba.height) // 2
                canvas.paste(ico_rgba, (px, py), ico_rgba)
                icon_loaded = True
        except Exception:
            icon_loaded = False

    if not icon_loaded:
        f_init = _load_pil_font(52, bold=True)
        initials = (re.sub(r"[^A-Za-z0-9]", "", store_norm)[:2] or "HV").upper()
        ib = draw.textbbox((0, 0), initials, font=f_init)
        tw_i, th_i = ib[2] - ib[0], ib[3] - ib[1]
        draw.text(
            (ix0 + (tile_sz - tw_i) // 2 - ib[0], iy0 + (tile_sz - th_i) // 2 - ib[1]),
            initials,
            font=f_init,
            fill=accent_a,
        )

    # Safe text bounds inside the glass card with 36px right padding
    text_x = 256
    max_text_w = (card_x1 - 36) - text_x  # 452px strict safe width

    # Topic pill (measured accurately via textbbox)
    pill_txt = (topic or "Software").upper()
    f_pill = _fit_cover_font(draw, pill_txt, max_text_w - 36, 19, 14)
    pb = draw.textbbox((0, 0), pill_txt, font=f_pill)
    pill_w = min(max_text_w, (pb[2] - pb[0]) + 36)
    pill_h = 36

    # Brand title: single line auto-scaled (44->32pt), else clean 2-line wrap (34->26pt)
    clean_store = " ".join(str(store_norm or "Verified Store").split())
    f_name_single = _fit_cover_font(draw, clean_store, max_text_w, 44, 32)
    sb_single = draw.textbbox((0, 0), clean_store, font=f_name_single)
    if (sb_single[2] - sb_single[0]) <= max_text_w:
        f_name = f_name_single
        name_lines = [clean_store]
    else:
        f_name = _load_pil_font(26, bold=True)
        name_lines = _wrap_text_to_width(draw, clean_store, f_name, max_text_w, max_lines=2)
        for sz in range(34, 25, -2):
            cand_font = _load_pil_font(sz, bold=True)
            cand_lines = _wrap_text_to_width(draw, clean_store, cand_font, max_text_w, max_lines=2)
            if len(cand_lines) <= 2 and all(
                (draw.textbbox((0, 0), ln, font=cand_font)[2] - draw.textbbox((0, 0), ln, font=cand_font)[0]) <= max_text_w
                for ln in cand_lines
            ):
                f_name = cand_font
                name_lines = cand_lines
                break

    line_heights = [max(28, draw.textbbox((0, 0), ln, font=f_name)[3] - draw.textbbox((0, 0), ln, font=f_name)[1]) for ln in name_lines]
    line_gap = 8
    title_block_h = sum(line_heights) + line_gap * (len(name_lines) - 1)

    # Subtitle: never mid-word clipped; gracefully auto-scales or shortens
    sub_candidates = (
        [f"{domain}  •  Verified Official Deals", f"{domain}  •  Verified Deals", "Verified Official Deals"]
        if domain
        else ["Verified Official Partner"]
    )
    sub_label = sub_candidates[-1]
    f_sub = _load_pil_font(17, bold=False)
    for cand in sub_candidates:
        cand_f = _fit_cover_sub_font(draw, cand, max_text_w, 21, 16)
        cb = draw.textbbox((0, 0), cand, font=cand_f)
        if (cb[2] - cb[0]) <= max_text_w:
            sub_label = cand
            f_sub = cand_f
            break
    sub_bb = draw.textbbox((0, 0), sub_label, font=f_sub)
    sub_h = sub_bb[3] - sub_bb[1]

    # Vertically center pill + title + subtitle stack inside the glass card
    gap_pill = 18
    gap_sub = 16
    total_h = pill_h + gap_pill + title_block_h + gap_sub + sub_h
    cur_y = card_y0 + (card_y1 - card_y0 - total_h) // 2

    draw.rounded_rectangle(
        [(text_x, cur_y), (text_x + pill_w, cur_y + pill_h)],
        radius=16,
        fill=(accent_b[0], accent_b[1], accent_b[2], 215),
    )
    draw.text(
        (text_x + (pill_w - (pb[2] - pb[0])) // 2 - pb[0], cur_y + (pill_h - (pb[3] - pb[1])) // 2 - pb[1]),
        pill_txt,
        font=f_pill,
        fill=(255, 255, 255, 255),
    )
    cur_y += pill_h + gap_pill

    for ln, lh in zip(name_lines, line_heights, strict=False):
        lb = draw.textbbox((0, 0), ln, font=f_name)
        draw.text((text_x - lb[0], cur_y - lb[1]), ln, font=f_name, fill=(248, 250, 252, 255))
        cur_y += lh + line_gap

    cur_y = cur_y - line_gap + gap_sub
    draw.text((text_x - sub_bb[0], cur_y - sub_bb[1]), sub_label, font=f_sub, fill=(203, 213, 225, 235))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="JPEG", quality=88, optimize=True)
    return True


def _fetch_single_brand_cover(
    store_norm: str,
    domain: str,
    topic: str,
    out_path: Path,
) -> bool:
    try:
        from PIL import Image, ImageOps
    except ImportError:
        return False

    if domain:
        urls_to_try = [f"https://{domain}"]
        if not domain.startswith("www."):
            urls_to_try.append(f"https://www.{domain}")

        for site_url in urls_to_try:
            try:
                req = urllib.request.Request(
                    site_url,
                    headers={
                        "User-Agent": BROWSER_UA,
                        "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
                        "Accept-Language": "en-US,en;q=0.9",
                    },
                )
                with urllib.request.urlopen(req, timeout=7) as resp:
                    final_url = resp.geturl()
                    raw_html = resp.read(160000).decode("utf-8", errors="ignore")
                og_url = _extract_og_image_from_html(raw_html, final_url)
                if not og_url:
                    continue

                img_req = urllib.request.Request(
                    og_url,
                    headers={"User-Agent": BROWSER_UA, "Referer": final_url},
                )
                with urllib.request.urlopen(img_req, timeout=7) as img_resp:
                    img_bytes = img_resp.read(4_000_000)

                with Image.open(io.BytesIO(img_bytes)) as src_im:
                    w, h = src_im.size
                    # Reject tiny icons or extreme banners; require crisp landscape/wide cover
                    if w < 360 or h < 180 or (w / max(h, 1)) < 1.1:
                        continue
                    fitted = ImageOps.fit(
                        src_im.convert("RGB"),
                        (800, 450),
                        method=Image.Resampling.LANCZOS,
                    )
                    out_path.parent.mkdir(parents=True, exist_ok=True)
                    fitted.save(out_path, format="JPEG", quality=86, optimize=True)
                    LOGGER.info("Fetched official og:image cover for %s (%s)", store_norm, domain)
                    return True
            except Exception:
                continue

    # Clean branded Pillow fallback when og:image is unavailable or blocked
    ok = _render_fallback_brand_cover(store_norm, domain, topic, out_path)
    if ok:
        LOGGER.info("Generated branded fallback cover for %s", store_norm)
    return ok


def _prepare_brand_covers(
    static_dir: Path,
    saas_pairs: list[tuple[dict[str, Any], str]],
) -> dict[str, str]:
    brands_dir = static_dir / "img" / "brands"
    brands_dir.mkdir(parents=True, exist_ok=True)

    stamp_file = brands_dir / ".cover_version"
    force_regen = (not stamp_file.exists()) or (
        stamp_file.read_text(encoding="utf-8").strip() != BRAND_COVER_VERSION
    )
    if force_regen:
        for old_cover in brands_dir.glob("*.jpg"):
            old_cover.unlink(missing_ok=True)

    brand_meta: dict[str, tuple[str, str, str]] = {}
    for item, _ in saas_pairs:
        if item.get("category") != "coupon":
            continue
        store_norm = _normalize_store(item.get("store", ""))
        key = store_norm.lower()
        if key not in brand_meta:
            brand_meta[key] = (
                store_norm,
                _brand_domain(store_norm),
                _saas_topic(item),
            )

    cover_map: dict[str, str] = {}
    tasks: list[tuple[str, str, str, str, Path]] = []

    for key, (store_norm, domain, topic) in brand_meta.items():
        slug = _brand_slug(store_norm)
        out_path = brands_dir / f"{slug}.jpg"
        public_url = f"/img/brands/{slug}.jpg"
        if not force_regen and out_path.exists() and out_path.stat().st_size > 2048:
            cover_map[key] = public_url
        else:
            tasks.append((key, store_norm, domain, topic, out_path))

    if tasks:
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            future_map = {
                pool.submit(_fetch_single_brand_cover, st, dom, top, path): (key, path)
                for key, st, dom, top, path in tasks
            }
            for fut in concurrent.futures.as_completed(future_map):
                key, path = future_map[fut]
                try:
                    if fut.result() and path.exists():
                        cover_map[key] = f"/img/brands/{path.name}"
                except Exception as exc:
                    LOGGER.warning("Brand cover error for %s: %s", key, exc)
    stamp_file.write_text(BRAND_COVER_VERSION, encoding="utf-8")

    return cover_map


def _mini_logo_html(domain: str, alt: str) -> str:
    if not domain:
        return ""
    return (
        '<span class="hvr-plat-ico-wrap">'
        f'<img class="hvr-plat-ico" src="{_esc(_favicon_url(domain))}" '
        f'alt="{_esc(alt)}" loading="lazy" decoding="async" '
        "onerror=\"this.parentElement.style.display='none';\">"
        "</span>"
    )


def _platform_pills_html(
    raw_store: str,
    topic: str = "",
    rating_txt: str = "",
    expiry_txt: str = "",
) -> str:
    brands = _match_brands(raw_store)
    if brands:
        pills = [
            f'<span class="hvr-plat-pill">{_mini_logo_html(dom, lbl)}'
            f"<span>{_esc(lbl)}</span></span>"
            for lbl, dom in brands[:2]
        ]
    else:
        clean = _normalize_store(raw_store)
        pills = [
            f'<span class="hvr-plat-pill">{_mini_logo_html(_brand_domain(clean), clean)}'
            f"<span>{_esc(clean)}</span></span>"
        ]
    if topic:
        pills.append(f'<span class="hvr-topic-pill">{_esc(topic)}</span>')
    if rating_txt:
        pills.append(f'<span class="hvr-rating-pill">{_esc(rating_txt)}</span>')
    if expiry_txt:
        pills.append(f'<span class="hvr-exp-pill">{_esc(expiry_txt)}</span>')
    return f'<div class="hvr-plat-row">{"".join(pills)}</div>'


def _extract_platforms(raw_store: str) -> list[str]:
    text = str(raw_store or "").lower()
    mapping = [
        ("Steam", ("steam",)),
        ("Epic Games", ("epic",)),
        ("GOG", ("gog",)),
        ("itch.io", ("itch.io",)),
        ("Android / iOS", ("android", "ios", "mobile")),
        ("Console", ("playstation", "xbox", "switch", "ps4", "ps5")),
        ("PC", ("pc", "drm-free", "indiegala", "humble")),
    ]
    found = [label for label, keys in mapping if any(k in text for k in keys)]
    return found or ["Other"]


def _extract_fine_print(item: dict[str, Any]) -> list[str]:
    text = f"{item.get('title', '')} {item.get('description', '')}"
    tags: list[str] = []
    if re.search(r"\b(new user|new customer|first order|first month|welcome)\b", text, re.I):
        tags.append("New Users")
    if re.search(r"\buk\b|£", text, re.I):
        tags.append("UK Only")
    elif re.search(r"\bus\s+only\b|\busa\b", text, re.I):
        tags.append("US Only")
    if re.search(r"[\$£€]\s*\d+\s*[-–—+]|min\.?\s*spend|orders?\s+over|spend\s+[\$£€]", text, re.I):
        tags.append("Min. Spend")
    return tags[:2]


def _mask_code(code: str) -> str:
    clean = code.strip()
    if len(clean) >= 5:
        return f"••{clean[-2:]}"
    if len(clean) >= 3:
        return f"•••{clean[-1:]}"
    return "••••"


_PROMO_JUNK_BRACKET_RE = re.compile(
    r"\[[^\]]*(?:selected|best\s+coupons?|hot\s+deal|promo|verified|exclusive|sale|discount|limited)[^\]]*\]",
    re.IGNORECASE,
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


def _clean_offer_title(raw_title: Any) -> str:
    """Strip empty parentheses/quotes, collapse extra spaces, trim trailing punctuation, and fix minor pluralization typos."""
    cleaned = " ".join(str(raw_title or "").split())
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


def _sanitize_promo_title(raw_title: Any, cat: str = "coupon", sale_price: float = 0.0) -> str:
    """Strip raw feed junk brackets, trailing asterisks, and misleading 100% OFF tags on paid coupons."""
    cleaned = " ".join(str(raw_title or "").split())
    cleaned = _PROMO_JUNK_BRACKET_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\[([^\]]{1,24})\]", r"\1", cleaned)
    cleaned = re.sub(r"(?i)\bcoupon\s+codes?\s*:\s*[^:\n]{1,40}?\s+discount\s*:\s*", "", cleaned)
    cleaned = re.sub(r"(?i)\b(?:promo\s+)?codes?\s*:\s*", "", cleaned)
    if cat == "coupon" and sale_price >= 0.0:
        # Never show misleading "100% OFF" on paid/affiliate coupon titles
        cleaned = re.sub(r"(?i)\b100%\s*(?:off|discount)\b", "Special Discount", cleaned)
    cleaned = cleaned.replace("*", "")
    cleaned = re.sub(r"\s*[:\-–—|]+\s*[:\-–—|]+\s*", ": ", cleaned)
    cleaned = _clean_offer_title(cleaned).lstrip(" :-–—|/,.")
    return cleaned


def _clean_coupon_title(
    title: str, code: str, store: str, disc: int
) -> str:
    cleaned = _sanitize_promo_title(title, cat="coupon", sale_price=0.0)
    if _is_real_code(code):
        pat = re.compile(
            rf"(?i)(?:[\-–—:|/,\s]*)\b{re.escape(code.strip())}\b(?:[\-–—:|/,\s]*)"
        )
        cleaned = pat.sub(" ", cleaned)
    cleaned = re.sub(r"\s*[:\-–—|]+\s*[:\-–—|]+\s*", ": ", cleaned)
    cleaned = _clean_offer_title(cleaned).lstrip(" :-–—|/,")
    if len(cleaned) < 4:
        return (
            f"{disc}% OFF verified offer at {store}"
            if disc > 0
            else f"Verified offer at {store}"
        )
    return cleaned


def _month_year(iso_str: str) -> str:
    try:
        dt = datetime.fromisoformat(str(iso_str).replace("Z", "+00:00"))
        return dt.strftime("%B %Y")
    except ValueError:
        return datetime.now(UTC).strftime("%B %Y")


def _format_human_time(iso_str: str) -> str:
    try:
        dt = datetime.fromisoformat(str(iso_str).replace("Z", "+00:00"))
        return dt.strftime("%b %d, %Y · %H:%M UTC")
    except ValueError:
        return str(iso_str)


def _discount_display(item: dict[str, Any]) -> str:
    label = str(item.get("discount_label") or "").strip()
    if label:
        return label
    disc = int(item.get("discount_percent", 0) or 0)
    if disc > 0:
        return f"{disc}% OFF"
    return "Special Offer"


def _offer_meta_description(item: dict[str, Any], store: str, human_checked: str) -> str:
    cat = str(item.get("category") or "").lower()
    if cat in {"freebie", "course", "software"} and float(item.get("sale_price", 0.0) or 0.0) == 0.0:
        return f"100% free {store} offer verified on {human_checked}. Direct official claim link with zero pop-ups."
    disc_txt = _discount_display(item)
    if disc_txt == "Special Offer":
        return f"Verified promo offer on {store}. Checked automatically on {human_checked}."
    return f"Verified {disc_txt} offer on {store}. Checked automatically on {human_checked}."


def _store_hub_url(raw_store: str) -> str:
    return f"/stores/{_brand_slug(_normalize_store(raw_store))}/"


def _append_subid(
    url: str,
    subid: str,
    *,
    subid1: str = "",
    subid2: str = "",
    is_admitad: bool = False,
) -> str:
    if not url or not subid:
        return url
    parsed = urllib.parse.urlparse(url)
    if not parsed.scheme.startswith("http"):
        return url
    drop_keys = {"subid"}
    if is_admitad:
        if subid1:
            drop_keys.add("subid1")
        if subid2:
            drop_keys.add("subid2")
    q = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
    q = [(k, v) for k, v in q if k.lower() not in drop_keys]
    q.append(("subid", subid))
    if is_admitad and subid1:
        q.append(("subid1", subid1))
    if is_admitad and subid2:
        q.append(("subid2", subid2))
    return urllib.parse.urlunparse(parsed._replace(query=urllib.parse.urlencode(q)))


AFFILIATE_SOURCES = {"admitad", "mylead", "takedeals", "indoleads", "custom_affiliate"}


def _is_affiliate_item(item: dict[str, Any]) -> bool:
    return str(item.get("source") or "").strip().lower() in AFFILIATE_SOURCES


def _go_path(slug: str, variant: str = "") -> str:
    if variant:
        return f"/go/{slug}-{variant}/"
    return f"/go/{slug}/"


def _outbound_href(item: dict[str, Any], slug: str, variant: str = "") -> str:
    if _is_affiliate_item(item):
        return _go_path(slug, variant)
    return str(item.get("url") or "")


def _outbound_btn_html(
    item: dict[str, Any],
    slug: str,
    label: str,
    css_cls: str = "hvr-btn hvr-btn-green",
    variant: str = "",
) -> str:
    """Render a bot-safe <button data-hvr-go="/go/..."> for affiliate redirects, or normal <a> for direct URLs."""
    href = _esc(_outbound_href(item, slug, variant))
    if _is_affiliate_item(item):
        return (
            f'<button type="button" class="{css_cls}" data-hvr-go="{href}" '
            f'data-hvr-slug="{_esc(slug)}">{label}</button>'
        )
    return (
        f'<a class="{css_cls}" href="{href}" target="_blank" '
        f'rel="noopener noreferrer sponsored">{label}</a>'
    )


def _modal_terms(item: dict[str, Any]) -> list[str]:
    terms: list[str] = []
    blob = f"{item.get('title', '')} {item.get('description', '')}"
    if re.search(r"\b(new user|new customer|first order|first month|welcome)\b", blob, re.I):
        terms.append("New users / first order only.")
    if re.search(r"\buk\b|£", blob, re.I):
        terms.append("Restricted to UK shoppers/storefront.")
    elif re.search(r"\bus\s+only\b|\busa\b|\bus\s+new\b", blob, re.I):
        terms.append("Restricted to US shoppers/storefront.")
    min_m = re.search(r"(?:orders?\s+over|min\.?\s*spend|spend)\s*([\$£€]?\s*\d+(?:\.\d+)?)", blob, re.I)
    if min_m:
        terms.append(f"Minimum order requirement: {min_m.group(1).strip()}.")
    if re.search(r"\bannual|yearly\b", blob, re.I):
        terms.append("Applies to annual/yearly plans only.")
    elif re.search(r"\bmonthly\b", blob, re.I) and not re.search(r"monthly\s+and\s+(?:yearly|annual)", blob, re.I):
        terms.append("Applies to monthly plans.")
    exp_lbl = _format_expiry_label(item.get("end_date"))
    if exp_lbl:
        terms.append(f"Expiration: {exp_lbl}.")
    else:
        terms.append("Limited-time offer; subject to store availability.")
    return terms


def _reveal_attrs(
    item: dict[str, Any],
    slug: str,
    store_norm: str,
    clean_title: str,
    go_variant: str = "modal",
) -> str:
    code = str(item.get("coupon_code", "")).strip()
    disc_txt = _discount_display(item)
    terms_str = "|".join(_modal_terms(item))
    go_url = _outbound_href(item, slug, go_variant)
    store_url = _store_hub_url(store_norm)
    return (
        f'data-reveal-code="{_esc(code)}" '
        f'data-reveal-url="{_esc(go_url)}" '
        f'data-reveal-store="{_esc(store_norm)}" '
        f'data-reveal-title="{_esc(clean_title)}" '
        f'data-reveal-disc="{_esc(disc_txt)}" '
        f'data-reveal-terms="{_esc(terms_str)}" '
        f'data-reveal-store-url="{_esc(store_url)}"'
    )


def _tg_callout_html(medium: str, heading: str, subtext: str) -> str:
    tg_url = f"{TELEGRAM_CHANNEL_URL}?utm_source=site&utm_medium={_esc(medium)}&utm_campaign=tg_growth"
    return (
        '<div class="hvr-tg-callout">'
        f'<div class="hvr-tg-callout-txt"><strong>{_esc(heading)}</strong><br>{_esc(subtext)}</div>'
        f'<a class="hvr-tg-pill" href="{tg_url}" target="_blank" rel="noopener noreferrer">✈ Join @HonestValueRadarDeals</a>'
        "</div>"
    )


def _front_matter(
    title: str,
    desc: str,
    date_iso: str,
    image_url: str = "",
    noindex: bool = False,
    sitemap_priority: float | None = None,
    sitemap_changefreq: str = "",
) -> str:
    lines = [
        "---",
        f"title: {json.dumps(title)}",
        f"description: {json.dumps(desc)}",
        f"date: {json.dumps(date_iso)}",
        "draft: false",
    ]
    if noindex:
        lines.append("noindex: true")
    clean_img = str(image_url or "").strip()
    if clean_img.startswith(("https://", "http://", "/")):
        lines.append(f"images: [{json.dumps(clean_img)}]")
    if not noindex and (sitemap_priority is not None or sitemap_changefreq):
        lines.append("sitemap:")
        if sitemap_changefreq:
            lines.append(f"  changefreq: {sitemap_changefreq}")
        if sitemap_priority is not None:
            lines.append(f"  priority: {sitemap_priority:.2f}")
    lines.extend(["---", ""])
    return "\n".join(lines)


def _generate_favicons(static_dir: Path) -> None:
    src = static_dir / "1796546793713.jpg"
    if not src.exists():
        return
    try:
        from PIL import Image, ImageOps
    except ImportError:
        return
    try:
        with Image.open(src) as raw_im:
            base = raw_im.convert("RGBA")
            for name, size in (
                ("favicon-48x48.png", (48, 48)),
                ("favicon-192x192.png", (192, 192)),
                ("apple-touch-icon.png", (180, 180)),
            ):
                out = static_dir / name
                if not out.exists():
                    ImageOps.fit(base, size, method=Image.Resampling.LANCZOS).save(
                        out, format="PNG", optimize=True
                    )
            ico_out = static_dir / "favicon.ico"
            if not ico_out.exists():
                ico_im = ImageOps.fit(base, (48, 48), method=Image.Resampling.LANCZOS)
                ico_im.save(ico_out, format="ICO", sizes=[(16, 16), (32, 32), (48, 48)])
    except Exception as exc:
        LOGGER.warning("Favicon generation skipped: %s", exc)


def _load_pil_font(size: int, bold: bool = False) -> Any:
    from PIL import ImageFont

    candidates = (
        (
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        )
        if bold
        else (
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        )
    )
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


CARD_STYLE_VERSION = "v3"


def _download_image_bytes(img_url: str, timeout: int = 10) -> bytes | None:
    """Download an offer thumbnail reliably with browser headers and no Referer."""
    raw = str(img_url or "").strip()
    if not raw.startswith(("https://", "http://")):
        return None
    if raw.lower().split("?", 1)[0].endswith((".svg", ".ico")):
        return None

    candidates: list[str] = []
    upgraded = _upgrade_image_url(raw)
    if upgraded:
        candidates.append(upgraded)
    if raw != upgraded:
        candidates.append(raw)

    headers = {
        "User-Agent": BROWSER_UA,
        "Accept": "image/jpeg,image/png,image/webp,image/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }

    for url in candidates:
        # Prefer requests for robust TLS, redirects, and compression handling
        try:
            import requests as _req  # type: ignore[import-untyped]

            resp = _req.get(url, headers=headers, timeout=timeout, allow_redirects=True)
            ctype = str(resp.headers.get("Content-Type") or "").lower()
            if resp.status_code == 200 and resp.content and (not ctype or "image" in ctype or "octet-stream" in ctype):
                if len(resp.content) <= 5_000_000:
                    return resp.content
        except ImportError:
            try:
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    data = resp.read(5_000_000)
                if data:
                    return data
            except Exception as exc:
                LOGGER.warning("Pin image download failed (%s): %s", url[:80], exc)
        except Exception as exc:
            LOGGER.warning("Pin image download failed (%s): %s", url[:80], exc)
    return None

_PIN_CTAS: dict[str, tuple[str, ...]] = {
    "coupon": (
        "Reveal Verified Code & Terms →",
        "Copy Working Code Before Checkout →",
        "Check Store Hub & Save Today →",
    ),
    "software": (
        "Claim Verified Software Deal →",
        "Unlock Partner Savings Now →",
        "Check License Details & Save →",
    ),
    "freebie": (
        "Claim 100% Free Before It Ends →",
        "Grab Your $0.00 Official Copy →",
        "Save This Limited-Time Giveaway →",
    ),
    "course": (
        "Enroll 100% Free While Active →",
        "Claim Direct Free Course Link →",
        "Start Learning at $0.00 Today →",
    ),
    "deal": (
        "See Verified Price Drop Now →",
        "Grab Historical-Low Savings →",
        "Lock In This Discount Before Reset →",
    ),
    "compare": (
        "See Full Side-by-Side Verdict →",
        "Compare Features + Live Codes →",
        "Pick the Right Tool & Save →",
    ),
}


def _pick_cta(cat: str, seed_key: str) -> str:
    pool = _PIN_CTAS.get(cat, _PIN_CTAS["coupon"])
    idx = hashlib.sha256(seed_key.encode("utf-8")).digest()[0] % len(pool)
    return pool[idx]


def _draw_vertical_gradient(canvas: Any, top_rgb: tuple[int, int, int], bot_rgb: tuple[int, int, int]) -> None:
    from PIL import ImageDraw

    w, h = canvas.size
    draw = ImageDraw.Draw(canvas)
    step = 4
    for y in range(0, h, step):
        t = y / float(max(h - 1, 1))
        r = int(top_rgb[0] * (1 - t) + bot_rgb[0] * t)
        g = int(top_rgb[1] * (1 - t) + bot_rgb[1] * t)
        b = int(top_rgb[2] * (1 - t) + bot_rgb[2] * t)
        draw.rectangle([(0, y), (w, y + step)], fill=(r, g, b))


def _fit_font_to_width(draw: Any, text: str, max_w: int, start_size: int, min_size: int = 34) -> Any:
    size = start_size
    while size >= min_size:
        font = _load_pil_font(size, bold=True)
        bbox = draw.textbbox((0, 0), text, font=font)
        if (bbox[2] - bbox[0]) <= max_w:
            return font
        size -= 4
    return _load_pil_font(min_size, bold=True)


def _draw_centered_text(draw: Any, cx: int, y: int, text: str, font: Any, fill: tuple[int, ...]) -> int:
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    draw.text((cx - tw // 2, y), text, font=font, fill=fill)
    return th


def _draw_branded_hero_panel(
    canvas: Any,
    frame_box: tuple[int, int, int, int],
    store: str,
    hero_label: str,
    hero_sub: str,
    accent: tuple[int, int, int],
    accent2: tuple[int, int, int],
    icon_im: Any = None,
    monogram_override: str = "",
) -> None:
    """Render a bold, high-converting branded promo hero banner (zero ugly blank boxes)."""
    from PIL import Image, ImageDraw

    x0, y0, x1, y1 = frame_box
    fw, fh = x1 - x0, y1 - y0
    panel = Image.new("RGB", (fw, fh), (15, 23, 42))
    _draw_vertical_gradient(
        panel,
        (max(8, accent[0] // 5), max(12, accent[1] // 5), max(28, accent[2] // 4 + 14)),
        (10, 15, 30),
    )
    pdraw = ImageDraw.Draw(panel, "RGBA")
    # Mesh glow orbs & geometric accent rings
    pdraw.ellipse([(-120, -140), (360, 320)], fill=(accent[0], accent[1], accent[2], 95))
    pdraw.ellipse([(fw - 360, fh - 300), (fw + 120, fh + 140)], fill=(accent2[0], accent2[1], accent2[2], 80))
    pdraw.ellipse([(fw // 2 - 220, fh // 2 - 220), (fw // 2 + 220, fh // 2 + 220)], outline=(255, 255, 255, 22), width=3)
    pdraw.ellipse([(fw // 2 - 165, fh // 2 - 165), (fw // 2 + 165, fh // 2 + 165)], outline=(255, 255, 255, 30), width=2)

    cx = fw // 2
    # Crisp monogram / small store logo tile at top-center
    tile_sz = 108
    tx0, ty0 = cx - tile_sz // 2, 38
    pdraw.rounded_rectangle([(tx0, ty0), (tx0 + tile_sz, ty0 + tile_sz)], radius=26, fill=(255, 255, 255, 245))
    if icon_im is not None:
        logo_copy = icon_im.convert("RGBA")
        logo_copy.thumbnail((80, 80), Image.Resampling.LANCZOS)
        lx = tx0 + (tile_sz - logo_copy.width) // 2
        ly = ty0 + (tile_sz - logo_copy.height) // 2
        panel.paste(logo_copy, (lx, ly), logo_copy)
    else:
        letters = (monogram_override or re.sub(r"[^A-Za-z0-9]", "", store)[:2]).upper() or "HV"
        f_init = _load_pil_font(44, bold=True)
        bbox = pdraw.textbbox((0, 0), letters, font=f_init)
        tw_l, th_l = bbox[2] - bbox[0], bbox[3] - bbox[1]
        pdraw.text((cx - tw_l // 2 - bbox[0], ty0 + (tile_sz - th_l) // 2 - bbox[1]), letters, font=f_init, fill=accent)

    # Store label pill
    f_store = _fit_font_to_width(pdraw, store.upper()[:24], fw - 120, 28, 22)
    _draw_centered_text(pdraw, cx, 168, store.upper()[:24], f_store, (226, 232, 240, 255))

    # Giant discount / value typography
    hero_clean = hero_label.strip().upper()[:18]
    f_hero = _fit_font_to_width(pdraw, hero_clean, fw - 96, 104, 48)
    hy = 222
    hb = pdraw.textbbox((0, hy), hero_clean, font=f_hero)
    _draw_centered_text(pdraw, cx, hy, hero_clean, f_hero, (255, 255, 255, 255))

    # Clean sub-badge with generous vertical breathing room below giant headline
    sub_clean = hero_sub.strip()[:34]
    f_sub = _fit_font_to_width(pdraw, sub_clean, fw - 140, 25, 20)
    sy = min(fh - 78, hb[3] + 34)
    sb = pdraw.textbbox((0, 0), sub_clean, font=f_sub)
    sw = (sb[2] - sb[0]) + 48
    sh_pill = 50
    pdraw.rounded_rectangle([(cx - sw // 2, sy), (cx + sw // 2, sy + sh_pill)], radius=25, fill=(16, 185, 129, 230))
    _draw_centered_text(pdraw, cx, sy + (sh_pill - (sb[3] - sb[1])) // 2 - sb[1], sub_clean, f_sub, (255, 255, 255, 255))

    mask = Image.new("L", (fw, fh), 0)
    ImageDraw.Draw(mask).rounded_rectangle([(0, 0), (fw, fh)], radius=26, fill=255)
    canvas.paste(panel, (x0, y0), mask)


def _render_single_pin(
    item: dict[str, Any],
    out_path: Path,
    photo_status: dict[str, bool] | None = None,
) -> bool:
    from PIL import Image, ImageDraw, ImageFilter, ImageOps

    width, height = 1000, 1500
    cat = str(item.get("category") or "deal").strip().lower()
    raw_store = str(item.get("store") or "Official Store").strip()
    store = _normalize_store(raw_store) if cat == "coupon" else raw_store
    orig = float(item.get("original_price") or 0.0)
    sale = float(item.get("sale_price") or 0.0)
    disc = int(item.get("discount_percent") or 0)
    code = str(item.get("coupon_code") or "").strip()
    has_code = cat == "coupon" and _is_real_code(code)
    seed_key = str(item.get("id") or f"{store}:{item.get('title', '')}")
    title = (
        _clean_coupon_title(item.get("title", ""), code, store, disc)
        if cat == "coupon"
        else _sanitize_promo_title(item.get("title", ""), cat=cat, sale_price=sale)
    )

    palettes: dict[str, tuple[tuple[int, int, int], tuple[int, int, int], str]] = {
        "course": ((14, 165, 233), (99, 102, 241), "100% FREE COURSE"),
        "freebie": ((16, 185, 129), (14, 165, 233), "100% FREE GAME"),
        "software": ((99, 102, 241), (16, 185, 129), "AI & SOFTWARE DEAL"),
        "coupon": ((124, 58, 237), (14, 165, 233), "VERIFIED COUPON"),
        "deal": ((225, 29, 72), (249, 115, 22), f"-{disc}% PRICE DROP" if disc > 0 else "VERIFIED DEAL"),
    }
    accent, accent2, badge_text = palettes.get(cat, ((79, 70, 229), (16, 185, 129), "VERIFIED DEAL"))

    if sale == 0.0 and cat in {"freebie", "course", "software"}:
        hero_val = "$0.00 FREE"
        hero_sub = f"WAS ${orig:.2f} • 100% OFF" if orig > 0 else "✓ VERIFIED 100% FREE"
        value_head = "$0.00 FREE" if orig == 0 else f"$0.00 FREE  (Was ${orig:.2f})"
        value_sub = "Official direct link • Checked every 6 hours"
        value_color = (52, 211, 153)
    elif cat == "coupon":
        disp = _discount_display(item).upper()
        hero_val = disp if (disc > 0 or item.get("discount_label")) else ("CODE INSIDE" if has_code else "STORE DEAL")
        hero_sub = "✓ VERIFIED PROMO CODE" if has_code else "✓ AUTO-APPLIED DEAL"
        value_head = f"{disp}  |  Code {_mask_code(code)}" if has_code else f"{disp}  |  AUTO DEAL"
        value_sub = (
            "Tap link to copy code & check terms"
            if has_code
            else "Discount activates via official partner link"
        )
        value_color = (167, 139, 250) if has_code else (52, 211, 153)
    elif orig > sale:
        hero_val = f"-{disc}% OFF" if disc > 0 else f"${sale:.2f}"
        hero_sub = f"NOW ${sale:.2f} • WAS ${orig:.2f}"
        value_head = f"${sale:.2f}  (-{disc}% OFF)" if disc > 0 else f"${sale:.2f} USD"
        value_sub = f"Was ${orig:.2f} USD  •  Save ${max(0.0, orig - sale):.2f}"
        value_color = (251, 113, 133)
    else:
        hero_val = f"-{disc}% OFF" if disc > 0 else "HOT DEAL"
        hero_sub = "✓ VERIFIED ACTIVE"
        value_head = hero_val
        value_sub = f"Verified active offer at {store}"
        value_color = (52, 211, 153)

    card_bg = (15, 22, 40)
    canvas = Image.new("RGB", (width, height), (9, 13, 24))
    _draw_vertical_gradient(canvas, (14, 19, 38), (7, 10, 20))
    draw = ImageDraw.Draw(canvas, "RGBA")

    # Outer sleek rounded card shell
    card_box = (44, 44, width - 44, height - 44)
    draw.rounded_rectangle(
        card_box,
        radius=38,
        fill=(card_bg[0], card_bg[1], card_bg[2], 252),
        outline=(51, 65, 85, 220),
        width=3,
    )

    # TOP HALF: Real offer image (game / course / software / product photo)
    fx0, fy0, fx1, fy1 = 44, 44, width - 44, 712  # 912 x 668 editorial hero visual
    fw, fh = fx1 - fx0, fy1 - fy0
    img_url = str(item.get("image") or "").strip()
    used_photo = False
    small_icon = None

    raw_bytes = _download_image_bytes(img_url, timeout=10) if img_url else None
    if raw_bytes:
        try:
            with Image.open(io.BytesIO(raw_bytes)) as src_im:
                sw, sh = src_im.size
                ratio = sw / float(max(sh, 1))
                frame_ratio = fw / float(max(fh, 1))
                if sw >= 260 and sh >= 120 and ratio >= 1.05:
                    src_rgb = src_im.convert("RGB")
                    if ratio > frame_ratio * 1.12:
                        # Wide 16:9 / Steam header: atmospheric blurred fill + 100% uncropped thumbnail
                        # so logos and left/right edge text are never sliced off
                        bg_blur = ImageOps.fit(src_rgb, (fw, fh), method=Image.Resampling.LANCZOS)
                        bg_blur = bg_blur.filter(ImageFilter.GaussianBlur(radius=26))
                        darken = Image.new("RGBA", (fw, fh), (9, 13, 24, 96))
                        bg_comp = Image.alpha_composite(bg_blur.convert("RGBA"), darken)
                        fg_w = fw - 36
                        fg_h = max(1, int(round(fg_w / ratio)))
                        if fg_h > fh - 110:
                            fg_h = fh - 110
                            fg_w = max(1, int(round(fg_h * ratio)))
                        fg = src_rgb.resize((fg_w, fg_h), Image.Resampling.LANCZOS)
                        fg_x = (fw - fg_w) // 2
                        fg_y = max(32, (fh - 86 - fg_h) // 2)
                        fg_mask = Image.new("L", (fg_w, fg_h), 0)
                        ImageDraw.Draw(fg_mask).rounded_rectangle(
                            [(0, 0), (fg_w, fg_h)], radius=24, fill=255
                        )
                        bg_comp.paste(fg.convert("RGBA"), (fg_x, fg_y), fg_mask)
                        fitted = bg_comp.convert("RGB")
                    else:
                        fitted = ImageOps.fit(
                            src_rgb,
                            (fw, fh),
                            method=Image.Resampling.LANCZOS,
                        )
                    used_photo = True
                elif sw >= 180 and sh >= 180:
                    # Square/portrait artwork: blurred vivid backing + crisp centered contain
                    bg_blur = ImageOps.fit(src_im.convert("RGB"), (fw, fh), method=Image.Resampling.LANCZOS)
                    bg_blur = bg_blur.filter(ImageFilter.GaussianBlur(radius=22))
                    darken = Image.new("RGBA", (fw, fh), (9, 13, 24, 90))
                    bg_comp = Image.alpha_composite(bg_blur.convert("RGBA"), darken)
                    fg = src_im.convert("RGBA")
                    fg.thumbnail((fw - 84, fh - 84), Image.Resampling.LANCZOS)
                    bg_comp.paste(fg, ((fw - fg.width) // 2, (fh - fg.height) // 2), fg)
                    fitted = bg_comp.convert("RGB")
                    used_photo = True
                else:
                    fitted = None
                    small_icon = src_im.copy()

                if used_photo and fitted is not None:
                    # Smooth dark gradient fade into the bottom card body (seamless transition)
                    fade = Image.new("RGBA", (fw, fh), (0, 0, 0, 0))
                    fdraw = ImageDraw.Draw(fade)
                    fade_h = 220
                    for vy in range(fh - fade_h, fh):
                        t = (vy - (fh - fade_h)) / float(fade_h)
                        alpha = int(255 * (t ** 1.65))
                        fdraw.line([(0, vy), (fw, vy)], fill=(card_bg[0], card_bg[1], card_bg[2], alpha))
                    # Subtle top vignette so top accent edge pops cleanly
                    for vy in range(0, 72):
                        alpha = int(105 * (1 - vy / 72.0))
                        fdraw.line([(0, vy), (fw, vy)], fill=(9, 13, 24, alpha))
                    hero_rgba = Image.alpha_composite(fitted.convert("RGBA"), fade)

                    top_mask = Image.new("L", (fw, fh), 0)
                    mdraw = ImageDraw.Draw(top_mask)
                    mdraw.rounded_rectangle([(0, 0), (fw, fh + 40)], radius=36, fill=255)
                    canvas.paste(hero_rgba.convert("RGB"), (fx0, fy0), top_mask)
        except Exception as exc:
            LOGGER.warning("Pin image decode failed (%s): %s", img_url[:80], exc)
            used_photo = False

    if not used_photo:
        _draw_branded_hero_panel(
            canvas,
            (84, 150, width - 84, 650),
            store,
            hero_val,
            hero_sub,
            accent,
            accent2,
            icon_im=small_icon,
        )

    # Top accent stripe & crisp outer border drawn cleanly over top photo edge
    draw.rectangle([(0, 0), (width, 12)], fill=accent)
    draw.rounded_rectangle(card_box, radius=38, outline=(71, 85, 105, 220), width=3)

    f_badge = _load_pil_font(27, bold=True)
    f_meta = _load_pil_font(25, bold=True)
    f_brand = _load_pil_font(30, bold=True)

    # Category pill & status pill anchored across the fade seam between photo and body
    pill_y = 678 if used_photo else 76
    pill_b = draw.textbbox((0, 0), badge_text, font=f_badge)
    pill_w = min(490, (pill_b[2] - pill_b[0]) + 54)
    draw.rounded_rectangle([(84, pill_y), (84 + pill_w, pill_y + 62)], radius=31, fill=accent)
    draw.text(
        (84 + (pill_w - (pill_b[2] - pill_b[0])) // 2 - pill_b[0], pill_y + (62 - (pill_b[3] - pill_b[1])) // 2 - pill_b[1]),
        badge_text,
        font=f_badge,
        fill=(255, 255, 255),
    )

    expiry_txt = _format_expiry_label(item.get("end_date"))
    rating_txt = _format_rating_label(item)
    right_tag = expiry_txt or (rating_txt if rating_txt else "CHECKED EVERY 6H")
    rb = draw.textbbox((0, 0), right_tag[:20], font=f_meta)
    rw = min(330, (rb[2] - rb[0]) + 46)
    draw.rounded_rectangle(
        [(width - 84 - rw, pill_y), (width - 84, pill_y + 62)],
        radius=31,
        fill=(20, 29, 49, 240),
        outline=(71, 85, 105, 230),
        width=2,
    )
    draw.text(
        (width - 84 - rw + (rw - (rb[2] - rb[0])) // 2 - rb[0], pill_y + (62 - (rb[3] - rb[1])) // 2 - rb[1]),
        right_tag[:20],
        font=f_meta,
        fill=(226, 232, 240),
    )

    # BOTTOM HALF: Store meta, zero-clipping title, value box, CTA bar
    meta_y = 774 if used_photo else 694
    sub_parts = [store[:30]]
    if rating_txt and right_tag != rating_txt:
        sub_parts.append(rating_txt)
    if cat == "deal" and item.get("is_historical_low"):
        sub_parts.append("Historical Low")
    elif cat == "coupon":
        sub_parts.append("Official Partner")
    elif cat == "course":
        sub_parts.append("Direct Udemy Link")
    draw.text((88, meta_y), "  •  ".join(sub_parts), font=f_meta, fill=(129, 140, 248))

    # Textbbox-measured wrapped title (zero right-edge clipping)
    max_title_w = width - 176  # 824px safe width
    f_title = _load_pil_font(48, bold=True)
    title_lines = _wrap_text_to_width(draw, title, f_title, max_title_w, max_lines=3)
    if len(title_lines) >= 3:
        for sz in (44, 40, 38):
            cand_f = _load_pil_font(sz, bold=True)
            cand_lines = _wrap_text_to_width(draw, title, cand_f, max_title_w, max_lines=3)
            if len(cand_lines) <= 2 or sz == 38:
                f_title = cand_f
                title_lines = cand_lines
                break

    y_pos = meta_y + 48
    for line in title_lines:
        lb = draw.textbbox((0, 0), line, font=f_title)
        draw.text((88 - lb[0], y_pos - lb[1]), line, font=f_title, fill=(248, 250, 252))
        y_pos += max(50, (lb[3] - lb[1]) + 16)

    # High-contrast value/savings box
    draw.rounded_rectangle(
        [(84, 1028), (916, 1212)],
        radius=28,
        fill=(10, 15, 29),
        outline=accent,
        width=3,
    )
    f_val = _fit_font_to_width(draw, value_head, 760, 56, 32)
    draw.text((120, 1062), value_head, font=f_val, fill=value_color)
    f_vsub = _fit_cover_sub_font(draw, value_sub, 760, 29, 20)
    draw.text((120, 1144), value_sub, font=f_vsub, fill=(203, 213, 225))

    # Varied high-CTR CTA footer bar
    cta_line = _pick_cta(cat, seed_key)
    draw.rounded_rectangle([(84, 1254), (916, 1396)], radius=26, fill=accent)
    draw.text((120, 1282), "HonestValueRadar.com  •  Verified", font=f_brand, fill=(255, 255, 255))
    f_cta_fit = _fit_font_to_width(draw, cta_line, 760, 29, 22)
    draw.text((120, 1334), cta_line, font=f_cta_fit, fill=(241, 245, 249))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="JPEG", quality=88, optimize=True)
    if photo_status is not None:
        photo_status["used_photo"] = used_photo
    return True


def _render_compare_pin(cmp_slug: str, cfg: dict[str, Any], live_cnt: int, out_path: Path) -> bool:
    from PIL import Image, ImageDraw

    width, height = 1000, 1500
    accent = (79, 70, 229)
    accent2 = (16, 185, 129)
    short_title = str(cfg.get("short_title") or cmp_slug.replace("-", " ").title())
    subtitle = str(cfg.get("subtitle") or "")
    tag = str(cfg.get("tag") or "Comparison Guide")

    canvas = Image.new("RGB", (width, height), (9, 13, 24))
    _draw_vertical_gradient(canvas, (18, 22, 52), (7, 11, 22))
    draw = ImageDraw.Draw(canvas, "RGBA")
    draw.rectangle([(0, 0), (width, 14)], fill=accent)
    draw.rounded_rectangle(
        [(44, 44), (width - 44, height - 44)],
        radius=38,
        fill=(15, 22, 40, 245),
        outline=(79, 70, 229, 170),
        width=3,
    )

    f_badge = _load_pil_font(28, bold=True)
    f_title = _load_pil_font(54, bold=True)
    f_sub = _load_pil_font(30, bold=False)
    f_brand = _load_pil_font(30, bold=True)
    f_cta = _load_pil_font(30, bold=True)

    draw.rounded_rectangle([(84, 86), (520, 150)], radius=24, fill=accent)
    draw.text((112, 102), f"VS GUIDE  •  {tag.upper()[:14]}", font=f_badge, fill=(255, 255, 255))

    _draw_branded_hero_panel(
        canvas,
        (84, 196, 916, 686),
        "Honest Comparison",
        "WHICH WINS?",
        f"{live_cnt} LIVE VERIFIED DEALS" if live_cnt else "UPDATED EVERY 6H",
        accent,
        accent2,
        monogram_override="VS",
    )
    draw.rounded_rectangle((84, 196, 916, 686), radius=26, outline=(79, 70, 229, 200), width=3)

    wrapped = textwrap.wrap(short_title, width=22)[:2]
    y = 740
    for line in wrapped:
        draw.text((88, y), line, font=f_title, fill=(248, 250, 252))
        y += 68

    sub_lines = textwrap.wrap(subtitle, width=44)
    if len(sub_lines) > 3:
        sub_lines = sub_lines[:3]
        sub_lines[2] = sub_lines[2][:41].rstrip(" ,;:-") + "..."
    for line in sub_lines:
        draw.text((88, y + 14), line, font=f_sub, fill=(203, 213, 225))
        y += 42

    # Balanced highlight box matching coupon/deal cards
    draw.rounded_rectangle(
        [(84, 1020), (916, 1206)],
        radius=28,
        fill=(11, 17, 32),
        outline=accent,
        width=3,
    )
    f_val = _load_pil_font(46, bold=True)
    f_val_sub = _load_pil_font(28, bold=False)
    box_head = f"{live_cnt} Verified Offers Live" if live_cnt else "Evergreen Buying Guide"
    draw.text((120, 1054), box_head, font=f_val, fill=(52, 211, 153))
    draw.text((120, 1126), "Honest verdict • Zero fake benchmarks • 6h check", font=f_val_sub, fill=(203, 213, 225))

    draw.rounded_rectangle([(84, 1254), (916, 1396)], radius=26, fill=accent)
    draw.text((120, 1282), "HonestValueRadar.com/compare", font=f_brand, fill=(255, 255, 255))
    draw.text((120, 1334), _pick_cta("compare", cmp_slug)[:40], font=f_cta, fill=(241, 245, 249))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="JPEG", quality=88, optimize=True)
    return True


def _generate_pinterest_cards(
    static_dir: Path,
    slugs: list[tuple[dict[str, Any], str]],
) -> None:
    try:
        import PIL  # noqa: F401
    except ImportError:
        LOGGER.info("Pillow not installed; skipping Pinterest vertical card generation.")
        return

    pins_dir = static_dir / "pins"
    pins_dir.mkdir(parents=True, exist_ok=True)

    stamp_file = pins_dir / ".style_version"
    manifest_file = pins_dir / ".manifest.json"
    force_regen = (not stamp_file.exists()) or (
        stamp_file.read_text(encoding="utf-8").strip() != CARD_STYLE_VERSION
    )
    manifest: dict[str, dict[str, Any]] = {}
    if not force_regen and manifest_file.exists():
        try:
            loaded = json.loads(manifest_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                manifest = loaded
        except (json.JSONDecodeError, OSError):
            manifest = {}

    compare_names = {f"compare-{cs}.jpg" for cs in COMPARISON_HUBS}
    active_names = {f"{slug}.jpg" for _, slug in slugs} | compare_names
    for old_pin in pins_dir.glob("*.jpg"):
        if force_regen or old_pin.name not in active_names:
            old_pin.unlink(missing_ok=True)

    tasks: list[tuple[str, dict[str, Any], Path, str]] = []
    for item, slug in slugs:
        out_path = pins_dir / f"{slug}.jpg"
        img_url = str(item.get("image") or "").strip()
        prev_meta = manifest.get(slug) or {}
        needs_regen = (
            force_regen
            or not out_path.exists()
            or prev_meta.get("v") != CARD_STYLE_VERSION
            or prev_meta.get("img") != img_url
            or (bool(img_url) and not prev_meta.get("ok"))
        )
        if needs_regen:
            tasks.append((slug, item, out_path, img_url))

    # Count live offers per brand for compare hub pin cards
    brand_counts: Counter[str] = Counter()
    for it, _ in slugs:
        if it.get("category") in {"coupon", "software"}:
            brand_counts[_brand_slug(_normalize_store(it.get("store", "")))] += 1

    cmp_tasks: list[tuple[str, dict[str, Any], int, Path]] = []
    for cs, cfg in COMPARISON_HUBS.items():
        out_path = pins_dir / f"compare-{cs}.jpg"
        if force_regen or not out_path.exists():
            cnt = sum(brand_counts.get(b, 0) for b in cfg.get("brands", []))
            cmp_tasks.append((cs, cfg, cnt, out_path))

    if not tasks and not cmp_tasks:
        return

    created = 0
    with_real_photo = 0
    new_manifest: dict[str, dict[str, Any]] = {
        sl: meta for sl, meta in manifest.items() if f"{sl}.jpg" in active_names
    }

    def _run_pin(slug_k: str, it: dict[str, Any], path: Path, img_u: str) -> tuple[str, bool, bool, str]:
        status: dict[str, bool] = {"used_photo": False}
        ok = _render_single_pin(it, path, photo_status=status)
        return slug_k, ok, status["used_photo"], img_u

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        item_futs = [pool.submit(_run_pin, sl, it, p, img_u) for sl, it, p, img_u in tasks]
        cmp_futs = [pool.submit(_render_compare_pin, cs, cfg, cnt, p) for cs, cfg, cnt, p in cmp_tasks]
        for fut in concurrent.futures.as_completed(item_futs):
            try:
                sl, ok, used_photo, img_u = fut.result()
                if ok:
                    created += 1
                    if used_photo:
                        with_real_photo += 1
                    new_manifest[sl] = {"v": CARD_STYLE_VERSION, "img": img_u, "ok": used_photo}
            except Exception as exc:
                LOGGER.warning("Pin card generation error: %s", exc)
        for fut in concurrent.futures.as_completed(cmp_futs):
            try:
                if fut.result():
                    created += 1
            except Exception as exc:
                LOGGER.warning("Compare pin generation error: %s", exc)

    stamp_file.write_text(CARD_STYLE_VERSION, encoding="utf-8")
    manifest_file.write_text(json.dumps(new_manifest, indent=2, sort_keys=True), encoding="utf-8")
    LOGGER.info(
        "Generated %d Pinterest 2:3 vertical cards (%s, %d with real offer images).",
        created,
        CARD_STYLE_VERSION,
        with_real_photo,
    )


def _pin_rss_score(item: dict[str, Any]) -> float:
    cat = str(item.get("category") or "").lower()
    disc = int(item.get("discount_percent") or 0)
    orig = float(item.get("original_price") or 0.0)
    store_low = _normalize_store(item.get("store", "")).lower()
    has_code = cat == "coupon" and _is_real_code(item.get("coupon_code", ""))
    score = 0.0
    if cat == "coupon":
        score += 55.0 if has_code else 35.0
        score += min(35.0, disc * 0.7) if disc > 0 else (20.0 if item.get("discount_label") else 0.0)
        if any(b in store_low for b in ("invideo", "capcut", "aliexpress", "redmagic", "hyperhost", "turbovpn", "nordvpn", "hostinger", "retouch4me")):
            score += 18.0
    elif cat == "software":
        score += 48.0 + min(20.0, orig * 0.4)
    elif cat == "freebie":
        score += 42.0 + min(18.0, orig * 0.4)
    elif cat == "course":
        score += 40.0
    else:
        score += 30.0 + min(25.0, disc * 0.35)
    return score


def _evergreen_pin_dest(item: dict[str, Any], campaign: str) -> str:
    """Return a permanent evergreen destination URL (never an expiring 1-day /offers/ link)."""
    cat = str(item.get("category") or "deal").strip().lower()
    store = _normalize_store(item.get("store", "Official Store"))
    if cat == "coupon":
        dest_path = _store_hub_url(store)
    elif cat == "software":
        dest_path = "/ai-saas/"
    elif cat == "course":
        dest_path = "/courses/"
    elif cat == "freebie":
        dest_path = "/freebies/"
    else:
        dest_path = "/deals/"
    return f"{SITE_BASE_URL}{dest_path}?utm_source=pinterest&utm_medium=rss&utm_campaign={campaign}"


def _append_rss_item(
    channel: ET.Element,
    ns_media: str,
    title: str,
    link: str,
    guid_text: str,
    pub_dt: datetime,
    desc: str,
    pin_url: str,
    pin_len: str,
) -> None:
    item_el = ET.SubElement(channel, "item")
    ET.SubElement(item_el, "title").text = title[:100]
    ET.SubElement(item_el, "link").text = link
    guid = ET.SubElement(item_el, "guid", {"isPermaLink": "false"})
    guid.text = guid_text
    ET.SubElement(item_el, "pubDate").text = format_datetime(pub_dt)
    ET.SubElement(item_el, "description").text = desc[:490]
    enc = ET.SubElement(item_el, "enclosure")
    enc.set("url", pin_url)
    enc.set("length", pin_len)
    enc.set("type", "image/jpeg")
    mc = ET.SubElement(item_el, f"{{{ns_media}}}content")
    mc.set("url", pin_url)
    mc.set("medium", "image")
    mc.set("type", "image/jpeg")
    mc.set("width", "1000")
    mc.set("height", "1500")


def _write_single_pinterest_rss(
    static_dir: Path,
    filename: str,
    channel_title: str,
    channel_desc: str,
    channel_link: str,
    guid_prefix: str,
    campaign: str,
    selected_pairs: list[tuple[dict[str, Any], str]],
    include_compares: bool,
    updated: str,
    max_items: int = 50,
) -> Path:
    pins_dir = static_dir / "pins"
    ns_media = "http://search.yahoo.com/mrss/"
    ns_atom = "http://www.w3.org/2005/Atom"
    ET.register_namespace("media", ns_media)
    ET.register_namespace("atom", ns_atom)

    rss = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(rss, "channel")
    ET.SubElement(channel, "title").text = channel_title
    ET.SubElement(channel, "link").text = channel_link
    ET.SubElement(channel, "description").text = channel_desc
    ET.SubElement(channel, "language").text = "en-us"
    atom_link = ET.SubElement(channel, f"{{{ns_atom}}}link")
    atom_link.set("href", f"{SITE_BASE_URL}/{filename}")
    atom_link.set("rel", "self")
    atom_link.set("type", "application/rss+xml")

    try:
        build_dt = datetime.fromisoformat(str(updated).replace("Z", "+00:00"))
    except ValueError:
        build_dt = datetime.now(UTC)
    if build_dt.tzinfo is None:
        build_dt = build_dt.replace(tzinfo=UTC)
    ET.SubElement(channel, "lastBuildDate").text = format_datetime(build_dt)

    if include_compares:
        month_yr = _month_year(updated)
        for cmp_slug, cfg in COMPARISON_HUBS.items():
            pin_file = pins_dir / f"compare-{cmp_slug}.jpg"
            pin_url = f"{SITE_BASE_URL}/pins/compare-{cmp_slug}.jpg"
            pin_len = str(pin_file.stat().st_size) if pin_file.exists() else "85000"
            dest_url = f"{SITE_BASE_URL}/compare/{cmp_slug}/?utm_source=pinterest&utm_medium=rss&utm_campaign={campaign}"
            _append_rss_item(
                channel,
                ns_media,
                f"{cfg.get('short_title', cmp_slug)} — Updated {month_yr}",
                dest_url,
                f"{guid_prefix}-compare-{cmp_slug}-{build_dt.strftime('%Y-%m')}",
                build_dt,
                (
                    f"{cfg.get('subtitle', '')} {_pick_cta('compare', cmp_slug).replace('→', '').strip()}. "
                    "#ToolComparison #SaaSDeals #VerifiedCoupons #HonestValueRadar"
                ),
                pin_url,
                pin_len,
            )

    ranked = sorted(selected_pairs, key=lambda pair: _pin_rss_score(pair[0]), reverse=True)
    added = 0
    for item, slug in ranked:
        if added >= max_items:
            break
        if _is_non_english_promo(item):
            continue
        cat = str(item.get("category") or "deal").strip().lower()
        store = _normalize_store(item.get("store", "Official Store"))
        code = str(item.get("coupon_code") or "").strip()
        disc = int(item.get("discount_percent") or 0)
        sale = float(item.get("sale_price") or 0.0)
        orig = float(item.get("original_price") or 0.0)
        clean_title = (
            _clean_coupon_title(item.get("title", ""), code, store, disc)
            if cat == "coupon"
            else _sanitize_promo_title(item.get("title", ""), cat=cat, sale_price=sale)
        )
        if not clean_title:
            continue

        dest_url = _evergreen_pin_dest(item, campaign)
        pin_file = pins_dir / f"{slug}.jpg"
        pin_url = f"{SITE_BASE_URL}/pins/{slug}.jpg"
        pin_len = str(pin_file.stat().st_size) if pin_file.exists() else "85000"

        if cat == "coupon":
            val_txt = _discount_display(item)
            pin_title = f"{store} {val_txt}: {clean_title}"
            cta = _pick_cta("coupon", slug).replace("→", "").strip()
            code_note = "Verified promo code ready to copy inside." if _is_real_code(code) else "Automatic discount—no code needed."
            desc_text = f"Save at {store} ({val_txt}) — {clean_title}. {code_note} {cta}. Checked every 6 hours. #VerifiedCoupons #{re.sub(r'[^A-Za-z0-9]', '', store)[:18]}Deals #SaveMoney"
        elif sale == 0.0 and cat in {"freebie", "course", "software"}:
            was_txt = f" (was ${orig:.2f})" if orig > 0 else ""
            pin_title = f"100% Free: {clean_title}"
            cta = _pick_cta(cat, slug).replace("→", "").strip()
            tag_cat = "#FreeGames" if cat == "freebie" else ("#FreeCourses" if cat == "course" else "#FreeSoftware")
            desc_text = f"Claim {clean_title} for $0.00 FREE{was_txt} on {store}. Explore all live offers anytime — {cta}. Verified every 6 hours. {tag_cat} #HonestValueRadar"
        else:
            val_txt = f"-{disc}% OFF" if disc > 0 else "Price Drop"
            pin_title = f"{clean_title} ({val_txt})"
            cta = _pick_cta("deal", slug).replace("→", "").strip()
            desc_text = f"{clean_title} dropped to ${sale:.2f} at {store} ({val_txt}). Browse all live price drops — {cta}. #PriceDrop #GamingDeals #HonestValueRadar"

        try:
            pub_dt = datetime.fromisoformat(str(item.get("verified_at") or updated).replace("Z", "+00:00"))
        except ValueError:
            pub_dt = build_dt
        if pub_dt.tzinfo is None:
            pub_dt = pub_dt.replace(tzinfo=UTC)

        _append_rss_item(
            channel,
            ns_media,
            pin_title,
            dest_url,
            f"{guid_prefix}-{slug}",
            pub_dt,
            desc_text,
            pin_url,
            pin_len,
        )
        added += 1

    xml_bytes = ET.tostring(rss, encoding="utf-8", xml_declaration=True)
    out_file = static_dir / filename
    out_file.write_bytes(xml_bytes)
    LOGGER.info(
        "Generated %s with %d items (%d deals + %d compares).",
        filename,
        added + (len(COMPARISON_HUBS) if include_compares else 0),
        added,
        len(COMPARISON_HUBS) if include_compares else 0,
    )
    return out_file


def _classify_rss_board(item: dict[str, Any]) -> str:
    """Strictly assign every verified item to exactly one Pinterest board feed."""
    cat = str(item.get("category") or "").strip().lower()
    if cat == "course":
        return "courses"
    if cat in {"freebie", "deal"}:
        return "games"
    if cat == "software":
        return "ai"
    if cat == "coupon":
        return "ai" if _is_ai_saas_coupon(item) else "coupons"
    return ""


def _write_pinterest_rss_feed(
    static_dir: Path,
    slugs: list[tuple[dict[str, Any], str]],
    updated: str,
    max_items: int = 50,
) -> Path:
    """Generate 4 strictly separated board-specific Pinterest RSS feeds + combined pinterest-feed.xml."""
    static_dir.mkdir(parents=True, exist_ok=True)

    buckets: dict[str, list[tuple[dict[str, Any], str]]] = {
        "coupons": [],
        "ai": [],
        "games": [],
        "courses": [],
    }
    for it, sl in slugs:
        board = _classify_rss_board(it)
        if board:
            buckets[board].append((it, sl))

    _write_single_pinterest_rss(
        static_dir,
        "pinterest-coupons.xml",
        "HonestValueRadar — Verified Coupons & Deals",
        "Verified retail and store promo codes linked to permanent store hubs, updated every 6 hours.",
        f"{SITE_BASE_URL}/coupons/",
        "hvr-coupons",
        "pin_coupons",
        buckets["coupons"],
        include_compares=False,
        updated=updated,
        max_items=max_items,
    )
    _write_single_pinterest_rss(
        static_dir,
        "pinterest-ai.xml",
        "HonestValueRadar — AI & SaaS Deals",
        "Verified AI video, SaaS, VPN, hosting, and software deals plus honest comparison guides updated every 6 hours.",
        f"{SITE_BASE_URL}/ai-saas/",
        "hvr-ai",
        "pin_ai",
        buckets["ai"],
        include_compares=True,
        updated=updated,
        max_items=max_items,
    )
    _write_single_pinterest_rss(
        static_dir,
        "pinterest-games.xml",
        "HonestValueRadar — Free PC & Mobile Games",
        "100% free PC & mobile game giveaways and historical-low price drops linked to live evergreen hubs every 6 hours.",
        f"{SITE_BASE_URL}/freebies/",
        "hvr-games",
        "pin_games",
        buckets["games"],
        include_compares=False,
        updated=updated,
        max_items=max_items,
    )
    _write_single_pinterest_rss(
        static_dir,
        "pinterest-courses.xml",
        "HonestValueRadar — 100% Free Online Courses",
        "Top-rated 100% free online Udemy courses linked to our permanent live courses hub every 6 hours.",
        f"{SITE_BASE_URL}/courses/",
        "hvr-courses",
        "pin_courses",
        buckets["courses"],
        include_compares=False,
        updated=updated,
        max_items=max_items,
    )
    return _write_single_pinterest_rss(
        static_dir,
        "pinterest-feed.xml",
        "HonestValueRadar — Verified Coupons, AI Deals & Freebies",
        "Verified promo codes, AI & SaaS discounts, tool comparisons, and 100% freebies updated every 6 hours.",
        f"{SITE_BASE_URL}/",
        "hvr",
        "pin_feed",
        slugs,
        include_compares=True,
        updated=updated,
        max_items=max_items,
    )


def _resolve_social_links(apis_cfg: dict[str, Any]) -> dict[str, str]:
    social_cfg = apis_cfg.get("site_info", {}).get("social", {})
    if not isinstance(social_cfg, dict):
        social_cfg = {}

    def _pick_url(env_var: str, cfg_key: str, default: str = "") -> str:
        raw = os.getenv(env_var, "").strip() or str(social_cfg.get(cfg_key) or "").strip() or default
        if raw.startswith(("https://", "http://")):
            return raw
        return ""

    return {
        "telegram": _pick_url("TELEGRAM_CHANNEL_URL", "telegram", TELEGRAM_CHANNEL_URL) or TELEGRAM_CHANNEL_URL,
        "pinterest": _pick_url("PINTEREST_PROFILE_URL", "pinterest", ""),
        "x": _pick_url("X_PROFILE_URL", "x", ""),
    }


def _extra_social_pills_html() -> str:
    parts: list[str] = []
    pin = _ACTIVE_SOCIAL_LINKS.get("pinterest", "")
    x_url = _ACTIVE_SOCIAL_LINKS.get("x", "")
    if pin:
        parts.append(
            f'<a class="hvr-pin-pill" href="{_esc(pin)}" target="_blank" rel="noopener noreferrer">Pinterest</a>'
        )
    if x_url:
        parts.append(
            f'<a class="hvr-x-pill" href="{_esc(x_url)}" target="_blank" rel="noopener noreferrer">𝕏 Follow</a>'
        )
    return "".join(parts)


def _write_assets(
    static_dir: Path,
    social_links: dict[str, str] | None = None,
) -> tuple[str, str]:
    css_dir = static_dir / "css"
    js_dir = static_dir / "js"
    data_dir = static_dir.parent / "data"
    css_dir.mkdir(parents=True, exist_ok=True)
    js_dir.mkdir(parents=True, exist_ok=True)
    data_dir.mkdir(parents=True, exist_ok=True)
    (css_dir / "hvr.css").write_text(CSS_BUNDLE, encoding="utf-8")
    (js_dir / "hvr.js").write_text(JS_BUNDLE, encoding="utf-8")
    css_v = hashlib.md5(CSS_BUNDLE.encode("utf-8")).hexdigest()[:8]
    js_v = hashlib.md5(JS_BUNDLE.encode("utf-8")).hexdigest()[:8]
    links = social_links or _ACTIVE_SOCIAL_LINKS
    same_as = [
        links[k]
        for k in ("telegram", "pinterest", "x")
        if str(links.get(k) or "").startswith(("https://", "http://"))
    ]
    (data_dir / "hvr_assets.json").write_text(
        json.dumps({"css_v": css_v, "js_v": js_v, "same_as": same_as}),
        encoding="utf-8",
    )
    # CSS, JS (defer), and theme bootstrap all load cleanly via layouts/partials/extend_head.html
    head_tag = ""
    script_tag = ""
    return head_tag, script_tag


_INNER_CATEGORY_NAV: tuple[tuple[str, str, str, str], ...] = (
    ("coupons", "Coupons", "/coupons/", "🏷"),
    ("ai_saas", "AI &amp; SaaS", "/ai-saas/", "✨"),
    ("compare", "Compare", "/compare/", "⚖"),
    ("stores", "All Store Hubs", "/stores/", "🏪"),
    ("freebies", "Free Games", "/freebies/", "🎮"),
    ("deals", "Price Drops", "/deals/", "📉"),
    ("courses", "Free Courses", "/courses/", "🎓"),
    ("earn", "Earn Hub", "/earn/", "💡"),
)


def _inner_cat_strip_html(active_mode: str = "") -> str:
    links: list[str] = []
    for key, label, href, ico in _INNER_CATEGORY_NAV:
        is_act = key == active_mode
        cls = "hvr-inner-cat active" if is_act else "hvr-inner-cat"
        aria = ' aria-current="page"' if is_act else ""
        links.append(
            f'<a class="{cls}" href="{href}"{aria}>'
            f'<span aria-hidden="true">{ico}</span><span>{label}</span></a>'
        )
    return f'<nav class="hvr-inner-cats" aria-label="Main Categories">{"".join(links)}</nav>'


def _section_banner(
    mode: str,
    crumb: str,
    title: str,
    subtitle: str,
    live_badge: str,
    stats: list[str],
    nav_mode: str = "",
) -> str:
    svg = BANNER_SVGS.get(mode, BANNER_SVGS["coupons"])
    stats_html = "".join(f'<span class="hvr-bn-stat">{s}</span>' for s in stats)
    nav_strip = _inner_cat_strip_html(nav_mode or mode)
    return (
        f"{nav_strip}"
        f'<section class="hvr-sec-banner hvr-bn-{mode}">'
        '<div class="hvr-bn-copy">'
        '<div style="display:flex;flex-wrap:wrap;align-items:center">'
        f'<span class="hvr-bn-crumb"><a href="/">Home</a> › {_esc(crumb)}</span>'
        f'<span class="hvr-bn-live"><span class="hvr-pulse"></span>{_esc(live_badge)}</span>'
        "</div>"
        f'<h1 class="hvr-bn-title">{_esc(title)}</h1>'
        f'<p class="hvr-bn-sub">{_esc(subtitle)}</p>'
        f'<div class="hvr-bn-stats">{stats_html}</div>'
        "</div>"
        f'<div class="hvr-bn-art">{svg}</div>'
        "</section>"
    )


def _footer_html(human_time: str) -> str:
    year = datetime.now(UTC).year
    tg_base = _ACTIVE_SOCIAL_LINKS.get("telegram") or TELEGRAM_CHANNEL_URL
    tg_url = f"{tg_base}?utm_source=site&utm_medium=footer&utm_campaign=tg_growth"
    extra_social = _extra_social_pills_html()
    return (
        '<footer class="hvr-footer">'
        '<div class="hvr-ft-grid">'
        "<div>"
        '<div class="hvr-ft-brand">● HonestValueRadar</div>'
        '<p class="hvr-ft-text">Automated radar for verified promo codes, '
        "AI &amp; SaaS deals, All Store Hubs, tool comparisons, "
        "100% free courses &amp; games, historical-low price drops, and "
        "vetted reward guides (Earn Hub). Free to use with no accounts required; "
        "partner links may earn a referral commission at zero extra cost to you.</p>"
        "</div>"
        "<div>"
        '<div class="hvr-ft-head">Explore</div>'
        '<ul class="hvr-ft-links">'
        '<li><a href="/coupons/">Verified Global Coupons</a></li>'
        '<li><a href="/stores/">All Store Hubs</a></li>'
        '<li><a href="/compare/">Tool Comparisons</a></li>'
        '<li><a href="/ai-saas/">AI, SaaS &amp; Software Deals</a></li>'
        '<li><a href="/courses/">100% Free Courses</a></li>'
        '<li><a href="/freebies/">100% Free Games</a></li>'
        '<li><a href="/deals/">Historical-Low Price Drops</a></li>'
        '<li><a href="/earn/">Earn Hub &amp; Guides</a></li>'
        '<li><a href="/transparency/">Trust Policy &amp; Disclosure</a></li>'
        "</ul>"
        "</div>"
        "<div>"
        '<div class="hvr-ft-head">Instant Alerts &amp; Channels</div>'
        f'<p class="hvr-ft-text">Last auto-verification:<br><strong>{_esc(human_time)}</strong></p>'
        '<div class="hvr-social-row">'
        f'<a class="hvr-tg-pill" href="{tg_url}" target="_blank" rel="noopener noreferrer">✈ Telegram</a>'
        f"{extra_social}"
        "</div>"
        '<div class="hvr-ft-badges">'
        '<span class="hvr-ft-badge">✓ 6h Auto-Purge</span>'
        '<span class="hvr-ft-badge">✓ Zero Pop-Ups</span>'
        '<span class="hvr-ft-badge">✓ Ethical Filter</span>'
        "</div>"
        "</div>"
        "</div>"
        '<div class="hvr-ft-bottom">'
        f"<span>© {year} HonestValueRadar. All rights reserved.</span>"
        "<span>Verified automatically from official store feeds.</span>"
        "</div>"
        "</footer>"
    )


def _ad_slot(apis_cfg: dict[str, Any]) -> str:
    ads = apis_cfg.get("monetization_ads", {}).get("a_ads", {})
    unit_id = str(ads.get("unit_id", "")).strip()
    if not ads.get("enabled") or not unit_id.isdigit():
        return ""
    src = f"https://ad.a-ads.com/{unit_id}?size=728x90"
    return (
        f'<div class="hvr-ad"><iframe data-aa="{unit_id}" src="{src}" '
        'style="width:728px;max-width:100%;height:90px;border:0;padding:0;'
        'overflow:hidden;background-color:transparent"></iframe></div>'
    )


def _alt_gradient_cls(seed: str) -> str:
    """Return a deterministic gradient accent class (hvr-alt-g0..g5) varied per offer ID."""
    idx = hashlib.sha256(str(seed).encode("utf-8")).digest()[0] % 6
    return f"hvr-alt-g{idx}"


def _media_html(
    item: dict[str, Any],
    slug: str,
    badges_html: str,
    disc: int,
    alt_visual: bool = False,
) -> str:
    cat = item["category"]
    store = _esc(item["store"])
    title = _esc(item["title"])
    img_raw = str(item.get("image", "")).strip()
    img = _upgrade_image_url(img_raw)

    if cat == "course":
        fb_tag = "100% FREE COURSE"
    elif cat == "software":
        fb_tag = "100% FREE LICENSE"
    elif cat == "freebie":
        fb_tag = "100% FREE GIVEAWAY"
    else:
        fb_tag = f"-{disc}% PRICE DROP" if disc > 0 else "VERIFIED DEAL"
    fb_cls = f"hvr-fallback hvr-fb-{cat}"

    if alt_visual:
        grad_cls = _alt_gradient_cls(f"{slug}:{item.get('id', '')}")
        inner = (
            f'<div class="hvr-fallback {grad_cls}">'
            f'<span class="hvr-fb-store">{store}</span>'
            f'<span class="hvr-fb-tag">{fb_tag}</span></div>'
        )
    elif img.startswith(("https://", "http://", "/")):
        fb_attr = f' data-fb="{_esc(img_raw)}"' if img != img_raw else ""
        err_js = (
            "if(this.dataset.fb){var f=this.dataset.fb;delete this.dataset.fb;this.src=f;}"
            "else{this.style.display='none';this.nextElementSibling.style.display='flex';}"
        )
        inner = (
            f'<img class="hvr-thumb" src="{_esc(img)}"{fb_attr} alt="{title}" '
            'loading="lazy" decoding="async" referrerpolicy="no-referrer" '
            f'onerror="{err_js}">'
            f'<div class="{fb_cls}" style="display:none">'
            f'<span class="hvr-fb-store">{store}</span>'
            f'<span class="hvr-fb-tag">{fb_tag}</span></div>'
        )
    else:
        inner = (
            f'<div class="{fb_cls}">'
            f'<span class="hvr-fb-store">{store}</span>'
            f'<span class="hvr-fb-tag">{fb_tag}</span></div>'
        )

    bm_btn = (
        f'<button class="hvr-bm-float" type="button" '
        f'data-bm-slug="{_esc(slug)}" data-bm-title="{title}" '
        f'data-bm-store="{store}" title="Save to watchlist" '
        'aria-label="Save offer">♡</button>'
    )

    return (
        '<div class="hvr-media-wrap">'
        f'<a class="hvr-media-link" href="/offers/{slug}/">{inner}</a>'
        f'<div class="hvr-media-badges">{badges_html}</div>'
        f"{bm_btn}"
        "</div>"
    )


def _price_history_key(item: dict[str, Any]) -> str:
    norm_title = re.sub(r"[^a-z0-9]+", " ", str(item.get("title") or "").lower()).strip()
    store_key = str(item.get("store") or "").strip().lower()
    return f"{norm_title}::{store_key}"


def _extract_price_points(raw_entry: Any) -> list[float]:
    if not isinstance(raw_entry, list):
        return []
    prices: list[float] = []
    for pt in raw_entry:
        val: Any = None
        if isinstance(pt, (int, float)) and not isinstance(pt, bool):
            val = pt
        elif isinstance(pt, dict):
            if "p" in pt:
                val = pt["p"]
            elif "price" in pt:
                val = pt["price"]
            elif "sale_price" in pt:
                val = pt["sale_price"]
        if val is None:
            continue
        try:
            fval = float(val)
        except (TypeError, ValueError):
            continue
        if fval >= 0:
            prices.append(round(fval, 2))
    return prices


def _load_price_series(data_dir: Path) -> dict[str, list[Any]]:
    merged: dict[str, list[Any]] = {}
    for fname in ("price_history.json", "price_history_series.json"):
        fpath = data_dir / fname
        if not fpath.exists():
            continue
        try:
            loaded = json.loads(fpath.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(loaded, dict):
            continue
        for k, v in loaded.items():
            if isinstance(v, list) and v:
                merged[str(k)] = v
    return merged


def _price_sparkline_html(
    item: dict[str, Any],
    price_series: dict[str, list[Any]] | None,
) -> str:
    """Render a compact 26px inline SVG sparkline ONLY for 3+ distinct recorded price points with a real drop/change."""
    if not price_series:
        return ""
    raw_entry = price_series.get(_price_history_key(item))
    prices = _extract_price_points(raw_entry)
    if len(prices) < 3 or len(set(prices)) < 3:
        return ""
    low_p = min(prices)
    high_p = max(prices)
    if high_p <= low_p:
        return ""

    w, h = 220.0, 22.0
    pad_x, pad_y = 5.0, 4.0
    span_x = w - pad_x * 2
    span_y = h - pad_y * 2
    step_x = span_x / (len(prices) - 1)
    coords: list[tuple[float, float]] = []
    min_idx = 0
    for i, p in enumerate(prices):
        x = pad_x + i * step_x
        y = pad_y + (high_p - p) / (high_p - low_p) * span_y
        coords.append((x, y))
        if p <= prices[min_idx]:
            min_idx = i

    pts_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)
    area_pts = (
        f"{coords[0][0]:.1f},{h:.1f} "
        + pts_str
        + f" {coords[-1][0]:.1f},{h:.1f}"
    )
    min_x, min_y = coords[min_idx]
    cur_p = prices[-1]
    at_low = cur_p <= low_p
    stroke = "#059669" if at_low else "#6366f1"
    fill = "rgba(5,150,105,0.14)" if at_low else "rgba(99,102,241,0.12)"
    delta = str(item.get("price_delta") or "").strip()
    if delta:
        tip = f"{delta} (Low ${low_p:.2f} · High ${high_p:.2f} · Now ${cur_p:.2f})"
    elif at_low:
        tip = (
            f"Down from ${high_p:.2f} · Lowest in {len(prices)} checks "
            f"(Low ${low_p:.2f} · High ${high_p:.2f} · Now ${cur_p:.2f})"
        )
    else:
        tip = f"Price history ({len(prices)} pts): Low ${low_p:.2f} · High ${high_p:.2f} · Now ${cur_p:.2f}"
    safe_tip = _esc(tip)
    return (
        f'<div class="hvr-spark-row" title="{safe_tip}">'
        f'<svg class="hvr-spark-svg" viewBox="0 0 {int(w)} {int(h)}" '
        f'preserveAspectRatio="xMidYMid meet" role="img" aria-label="{safe_tip}">'
        f"<title>{safe_tip}</title>"
        f'<polygon points="{area_pts}" fill="{fill}"/>'
        f'<polyline points="{pts_str}" fill="none" stroke="{stroke}" '
        'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>'
        f'<circle cx="{min_x:.1f}" cy="{min_y:.1f}" r="3.0" '
        'fill="#059669" stroke="#ffffff" stroke-width="1.2"/>'
        "</svg></div>"
    )


def _card_html(
    item: dict[str, Any],
    slug: str,
    idx: int = 0,
    extra_cls: str = "",
    topic_override: str = "",
    price_series: dict[str, list[Any]] | None = None,
    alt_visual: bool = False,
) -> str:
    title = _esc(item["title"])
    raw_store = str(item.get("store", "Official Store"))
    store_key = _esc(_normalize_store(raw_store).lower())
    url = _esc(item["url"])
    cat = item["category"]
    orig = float(item.get("original_price", 0.0))
    sale = float(item.get("sale_price", 0.0))
    disc = int(item.get("discount_percent", 0))
    saved = max(0.0, orig - sale)
    topic = topic_override or (str(item.get("topic") or "Games") if cat == "deal" else "")
    extra_meta = str(item.get("extra_meta") or ("PC · Official Key" if cat == "deal" else ""))

    badges = []
    if cat == "freebie":
        badges.append('<span class="hvr-badge hvr-free">100% FREE</span>')
    elif item.get("is_historical_low"):
        badges.append('<span class="hvr-badge hvr-low">Historical Low ✓</span>')
    else:
        badges.append('<span class="hvr-badge hvr-warn">Price Drop</span>')
    if disc > 0 and cat != "freebie":
        badges.append(f'<span class="hvr-badge hvr-free">-{disc}%</span>')

    if cat == "freebie":
        was_html = f'<span class="hvr-price-was">${orig:.2f}</span>' if orig > 0 else ""
        price_left = f'<div class="hvr-price"><span class="hvr-price-free">$0.00 FREE</span>{was_html}</div>'
        save_tag = f'<span class="hvr-save-tag hvr-save-tag-free">Save ${orig:.2f}</span>' if orig > 0 else ""
    elif orig > 0:
        price_left = (
            f'<div class="hvr-price"><span class="hvr-price-deal">${sale:.2f}</span>'
            f'<span class="hvr-price-was">${orig:.2f}</span></div>'
        )
        save_tag = f'<span class="hvr-save-tag">Save ${saved:.2f}</span>' if saved > 0 else ""
    else:
        price_left = f'<div class="hvr-price"><span class="hvr-price-deal">-{disc}% OFF</span></div>'
        save_tag = ""

    track_btn = ""
    if saved > 0:
        track_btn = (
            f'<button class="hvr-btn-sq" type="button" data-save="{saved:.2f}" '
            f'title="Add ${saved:.2f} to savings" aria-label="Track savings">$</button>'
        )

    share_btn = (
        f'<button class="hvr-btn-sq" type="button" '
        f'data-share-url="/offers/{_esc(slug)}/" data-share-title="{title}" '
        'title="Share offer" aria-label="Share offer">↗</button>'
    )

    cta_cls = "hvr-btn hvr-btn-green hvr-card-cta" if cat == "freebie" else "hvr-btn hvr-card-cta"
    cta_label = "Claim Free →" if cat == "freebie" else "Get Deal →"
    media_html = _media_html(item, slug, "".join(badges), disc, alt_visual=alt_visual)
    plat_html = _platform_pills_html(
        raw_store,
        topic=topic,
        rating_txt=_format_rating_label(item, full_stars=True),
        expiry_txt=_format_expiry_label(item.get("end_date")),
    )
    meta_html = f'<div class="hvr-meta-line">{_esc(extra_meta)}</div>' if extra_meta else ""
    low_flag = "1" if item.get("is_historical_low") else "0"
    platforms = "|".join(p.lower() for p in _extract_platforms(raw_store))
    search_key = _esc(f"{item['title']} {raw_store} {topic} {extra_meta}".lower())
    cls_str = f"hvr-card hvr-item {extra_cls}".strip()

    spark_html = _price_sparkline_html(item, price_series) if cat == "deal" else ""
    return (
        f'<div class="{cls_str}" data-idx="{idx}" data-slug="{_esc(slug)}" '
        f'data-low="{low_flag}" data-store="{store_key}" '
        f'data-topic="{_esc(topic.lower())}" '
        f'data-platforms="{_esc(platforms)}" data-price="{sale:.2f}" '
        f'data-orig="{orig:.2f}" data-disc="{disc}" data-search="{search_key}">'
        f"{media_html}"
        f'<div class="hvr-body">'
        f"{plat_html}"
        f'<a class="hvr-title-link" href="/offers/{slug}/">'
        f'<h3 class="hvr-title">{title}</h3></a>'
        f"{meta_html}"
        f'<div class="hvr-card-foot">'
        f'<div class="hvr-price-row">{price_left}{save_tag}</div>'
        f"{spark_html}"
        f'<div class="hvr-card-actions">'
        f'<a class="{cta_cls}" href="{url}" target="_blank" '
        f'rel="noopener noreferrer sponsored">{cta_label}</a>'
        f"{track_btn}{share_btn}"
        "</div></div></div></div>"
    )


def _course_card_html(
    item: dict[str, Any], slug: str, idx: int = 0, extra_cls: str = ""
) -> str:
    title = _esc(item["title"])
    raw_store = str(item.get("store", "Udemy"))
    topic = str(item.get("topic") or "General Skills")
    extra_meta = str(item.get("extra_meta") or "Direct Udemy Coupon · English")
    url = _esc(item["url"])
    orig = float(item.get("original_price", 0.0))
    rating = int(item.get("rating") or 0)

    badges = (
        '<span class="hvr-badge hvr-free">100% FREE</span>'
        '<span class="hvr-badge hvr-sky-b">Direct Udemy</span>'
    )
    media_html = _media_html(item, slug, badges, 100)
    plat_html = _platform_pills_html(
        raw_store,
        topic=topic,
        rating_txt=_format_rating_label(item, full_stars=True),
        expiry_txt=_format_expiry_label(item.get("end_date")),
    )

    was_html = f'<span class="hvr-price-was">${orig:.2f}</span>' if orig > 0 else ""
    price_left = f'<div class="hvr-price"><span class="hvr-price-free">$0.00 FREE</span>{was_html}</div>'
    save_tag = f'<span class="hvr-save-tag hvr-save-tag-free">Save ${orig:.2f}</span>' if orig > 0 else '<span class="hvr-save-tag hvr-save-tag-free">100% OFF</span>'

    track_btn = (
        f'<button class="hvr-btn-sq" type="button" data-save="{orig:.2f}" '
        f'title="Add ${orig:.2f} to savings" aria-label="Track savings">$</button>'
        if orig > 0
        else ""
    )
    share_btn = (
        f'<button class="hvr-btn-sq" type="button" '
        f'data-share-url="/offers/{_esc(slug)}/" data-share-title="{title}" '
        'title="Share course" aria-label="Share course">↗</button>'
    )

    search_key = _esc(f"{item['title']} {raw_store} {topic} {extra_meta}".lower())
    cls_str = f"hvr-card hvr-item {extra_cls}".strip()

    return (
        f'<div class="{cls_str}" data-idx="{idx}" data-slug="{_esc(slug)}" '
        f'data-low="1" data-store="{_esc(raw_store.lower())}" '
        f'data-topic="{_esc(topic.lower())}" data-orig="{orig:.2f}" '
        f'data-rating="{rating}" data-disc="100" data-search="{search_key}">'
        f"{media_html}"
        f'<div class="hvr-body">'
        f"{plat_html}"
        f'<a class="hvr-title-link" href="/offers/{slug}/">'
        f'<h3 class="hvr-title">{title}</h3></a>'
        f'<div class="hvr-meta-line">{_esc(extra_meta)}</div>'
        f'<div class="hvr-card-foot">'
        f'<div class="hvr-price-row">{price_left}{save_tag}</div>'
        f'<div class="hvr-card-actions">'
        f'<a class="hvr-btn hvr-btn-green hvr-card-cta" href="{url}" target="_blank" '
        'rel="noopener noreferrer sponsored">Enroll Free →</a>'
        f"{track_btn}{share_btn}"
        "</div></div></div></div>"
    )


def _saas_card_html(
    item: dict[str, Any],
    slug: str,
    idx: int = 0,
    extra_cls: str = "",
    topic_override: str = "",
    brand_covers: dict[str, str] | None = None,
    alt_visual: bool = False,
) -> str:
    cat = item["category"]
    raw_store = str(item.get("store", "Software"))
    store_norm = _normalize_store(raw_store)
    topic = topic_override or _saas_topic(item)
    url = _esc(item["url"])
    disc = int(item.get("discount_percent", 0))
    orig = float(item.get("original_price", 0.0))
    sale = float(item.get("sale_price", 0.0))
    code = str(item.get("coupon_code", "")).strip()
    has_code = cat == "coupon" and _is_real_code(code)
    img = str(item.get("image", "")).strip()

    clean_title = (
        _clean_coupon_title(item["title"], code, store_norm, disc)
        if cat == "coupon"
        else str(item["title"])
    )
    safe_title = _esc(clean_title)
    safe_store = _esc(store_norm)

    if cat == "software":
        ctype = "license"
        badges = '<span class="hvr-badge hvr-free">FREE LICENSE</span>'
        media_html = _media_html(item, slug, badges, 100, alt_visual=alt_visual)
        was_html = f'<span class="hvr-price-was">${orig:.2f}</span>' if orig > 0 else ""
        price_left = f'<div class="hvr-price"><span class="hvr-price-free">$0.00 FREE</span>{was_html}</div>'
        save_tag = f'<span class="hvr-save-tag hvr-save-tag-free">Save ${orig:.2f}</span>' if orig > 0 else '<span class="hvr-save-tag hvr-save-tag-free">100% OFF</span>'
        meta_line = str(item.get("extra_meta") or "Official Free License")
        action_main = (
            f'<a class="hvr-btn hvr-btn-green hvr-card-cta" href="{url}" target="_blank" '
            'rel="noopener noreferrer sponsored">Claim Free License →</a>'
        )
    else:
        ctype = "code" if has_code else "deal"
        disc_disp = _discount_display(item)
        fallback_ico = _favicon_url(_brand_domain(store_norm))
        cover_url = (brand_covers or {}).get(store_norm.lower(), "")
        badge_txt = disc_disp if (disc > 0 or item.get("discount_label")) else ("PROMO CODE" if has_code else "VERIFIED DEAL")
        badge_cls = "hvr-low" if has_code else "hvr-free"
        bm_btn = (
            f'<button class="hvr-bm-float" type="button" '
            f'data-bm-slug="{_esc(slug)}" data-bm-title="{safe_title}" '
            f'data-bm-store="{safe_store}" title="Save offer" '
            'aria-label="Save offer">♡</button>'
        )
        if cover_url and not alt_visual:
            media_inner = (
                f'<img class="hvr-thumb" src="{_esc(cover_url)}" alt="{safe_store}" '
                'loading="lazy" decoding="async" '
                "onerror=\"this.style.display='none';this.nextElementSibling.style.display='flex';\">"
                '<div class="hvr-fallback hvr-fb-software" style="display:none">'
                f'<span class="hvr-fb-store">{safe_store}</span>'
                f'<span class="hvr-fb-tag">{_esc(badge_txt)}</span></div>'
            )
        else:
            grad_cls = _alt_gradient_cls(f"{slug}:{item.get('id', '')}")
            logo_src = img if img.startswith(("https://", "http://")) else fallback_ico
            logo_err = (
                f"if(!this.dataset.fb){{this.dataset.fb='1';this.src='{_esc(fallback_ico)}';}}"
                "else{this.style.display='none';}"
            )
            media_inner = (
                f'<div class="hvr-saas-media {grad_cls}">'
                '<div class="hvr-saas-logo-tile">'
                f'<img class="hvr-saas-logo" src="{_esc(logo_src)}" alt="{safe_store}" '
                f'loading="lazy" decoding="async" onerror="{logo_err}">'
                "</div>"
                f'<span class="hvr-saas-alt-store">{safe_store}</span>'
                "</div>"
            )
        media_html = (
            '<div class="hvr-media-wrap">'
            f'<a class="hvr-media-link" href="/offers/{slug}/">{media_inner}</a>'
            f'<div class="hvr-media-badges"><span class="hvr-badge {badge_cls}">{_esc(badge_txt)}</span></div>'
            f"{bm_btn}</div>"
        )
        price_left = (
            f'<div class="hvr-price"><span class="hvr-price-deal">{_esc(disc_disp)}</span></div>'
        )
        save_tag = (
            '<span class="hvr-save-tag">Promo Code</span>'
            if has_code
            else '<span class="hvr-save-tag hvr-save-tag-free">Auto Deal</span>'
        )
        fp_tags = _extract_fine_print(item)
        meta_line = " · ".join(["✓ Verified today"] + fp_tags)
        if has_code:
            action_main = (
                f'<button class="hvr-reveal-btn hvr-card-reveal" type="button" '
                f'{_reveal_attrs(item, slug, store_norm, clean_title)}>'
                '<span class="hvr-reveal-label">Show Code</span>'
                f'<span class="hvr-reveal-peek">{_esc(_mask_code(code))}</span>'
                "</button>"
            )
        else:
            action_main = _outbound_btn_html(
                item, slug, "Activate Deal →", css_cls="hvr-btn hvr-card-cta"
            )

    share_btn = (
        f'<button class="hvr-btn-sq" type="button" '
        f'data-share-url="/offers/{_esc(slug)}/" data-share-title="{safe_title}" '
        'title="Share offer" aria-label="Share offer">↗</button>'
    )
    plat_html = _platform_pills_html(
        store_norm,
        topic=topic,
        rating_txt=_format_rating_label(item, full_stars=True),
        expiry_txt=_format_expiry_label(item.get("end_date")),
    )
    search_key = _esc(f"{clean_title} {store_norm} {topic} {meta_line}".lower())
    cls_str = f"hvr-card hvr-item {extra_cls}".strip()

    return (
        f'<div class="{cls_str}" data-idx="{idx}" data-slug="{_esc(slug)}" '
        f'data-low="1" data-type="{ctype}" data-store="{_esc(store_norm.lower())}" '
        f'data-topic="{_esc(topic.lower())}" data-price="{sale:.2f}" '
        f'data-orig="{orig:.2f}" data-disc="{disc}" data-search="{search_key}">'
        f"{media_html}"
        f'<div class="hvr-body">'
        f"{plat_html}"
        f'<a class="hvr-title-link" href="/offers/{slug}/">'
        f'<h3 class="hvr-title">{safe_title}</h3></a>'
        f'<div class="hvr-meta-line">{_esc(meta_line)}</div>'
        f'<div class="hvr-card-foot">'
        f'<div class="hvr-price-row">{price_left}{save_tag}</div>'
        f'<div class="hvr-card-actions">{action_main}{share_btn}</div>'
        "</div></div></div>"
    )


def _coupon_row_html(
    item: dict[str, Any],
    slug: str,
    idx: int = 0,
    extra_cls: str = "",
    go_variant: str = "",
) -> str:
    raw_store = str(item.get("store", "Global Store"))
    store_norm = _normalize_store(raw_store)
    modal_variant = go_variant if go_variant else "modal"
    disc = int(item.get("discount_percent", 0))
    code = str(item.get("coupon_code", "")).strip()
    has_code = _is_real_code(code)
    img = str(item.get("image", "")).strip()

    clean_title = _clean_coupon_title(item["title"], code, store_norm, disc)
    safe_title = _esc(clean_title)
    safe_store = _esc(store_norm)

    disc_disp = _discount_display(item)
    disc_txt = _esc(disc_disp if (disc > 0 or item.get("discount_label")) else ("CODE" if has_code else "DEAL"))
    sub_txt = "Promo Code" if has_code else "Auto Deal"

    fallback_ico = _favicon_url(_brand_domain(store_norm))
    logo_src = img if img.startswith(("https://", "http://")) else fallback_ico
    logo_err = (
        f"if(!this.dataset.fb){{this.dataset.fb='1';this.src='{_esc(fallback_ico)}';}}"
        "else{this.style.display='none';}"
    )

    is_top = disc >= 50 and has_code
    top_pill = '<span class="hvr-top-pill">★ Top Pick</span>' if is_top else ""
    badge_txt = "✓ Verified Code" if has_code else "✓ Verified Deal"
    fp_tags = _extract_fine_print(item)
    fine_print_html = "".join(
        f'<span class="hvr-fp-pill">{_esc(tag)}</span>' for tag in fp_tags
    )
    expiry_txt = _format_expiry_label(item.get("end_date"))
    exp_pill = f'<span class="hvr-exp-pill">{_esc(expiry_txt)}</span>' if expiry_txt else ""
    meta_txt = (
        "<span>✓ Checked today</span><span>Apply at checkout</span>"
        if has_code
        else "<span>✓ Checked today</span><span>Auto-applied via official link</span>"
    )

    if has_code:
        action_html = (
            f'<button class="hvr-reveal-btn" type="button" '
            f'{_reveal_attrs(item, slug, store_norm, clean_title, go_variant=modal_variant)}>'
            '<span class="hvr-reveal-label">Show Code</span>'
            f'<span class="hvr-reveal-peek">{_esc(_mask_code(code))}</span>'
            "</button>"
        )
    else:
        action_html = _outbound_btn_html(
            item, slug, "Get Deal →", css_cls="hvr-btn hvr-btn-green", variant=go_variant
        )

    bm_btn = (
        f'<button class="hvr-btn-sq" type="button" '
        f'data-bm-slug="{_esc(slug)}" data-bm-title="{safe_title}" '
        f'data-bm-store="{safe_store}" title="Save coupon" '
        'aria-label="Save coupon">♡</button>'
    )
    share_btn = (
        f'<button class="hvr-btn-sq" type="button" '
        f'data-share-url="/offers/{_esc(slug)}/" data-share-title="{safe_title}" '
        'title="Share coupon" aria-label="Share coupon">↗</button>'
    )

    search_key = _esc(f"{clean_title} {store_norm} {' '.join(fp_tags)}".lower())
    top_cls = "hvr-coupon-top" if is_top else ""
    cls_str = f"hvr-coupon-row hvr-item {top_cls} {extra_cls}".strip()
    ctype = "code" if has_code else "deal"
    is_new_user = "1" if "New Users" in fp_tags else "0"
    store_hub = _store_hub_url(store_norm)

    return (
        f'<div class="{cls_str}" data-idx="{idx}" data-slug="{_esc(slug)}" '
        f'data-low="1" data-type="{ctype}" data-store="{_esc(store_norm.lower())}" '
        f'data-disc="{disc}" data-newuser="{is_new_user}" data-search="{search_key}">'
        '<div class="hvr-c-visual">'
        '<div class="hvr-c-img-box">'
        f'<img class="hvr-c-logo" src="{_esc(logo_src)}" alt="{safe_store}" '
        f'loading="lazy" decoding="async" onerror="{logo_err}">'
        "</div>"
        '<div class="hvr-c-disc-col">'
        f'<span class="hvr-c-disc-badge">{disc_txt}</span>'
        f'<span class="hvr-c-sub">{sub_txt}</span>'
        "</div></div>"
        '<div class="hvr-c-mid">'
        '<div class="hvr-c-top">'
        f'<a class="hvr-c-store" href="{_esc(store_hub)}" style="color:var(--primary)">{safe_store}</a>'
        f"{top_pill}"
        f'<span class="hvr-verified-pill">{badge_txt}</span>'
        f"{fine_print_html}{exp_pill}"
        "</div>"
        f'<a class="hvr-c-title-link" href="/offers/{slug}/">'
        f'<h3 class="hvr-c-title">{safe_title}</h3></a>'
        f'<div class="hvr-c-meta">{meta_txt}</div>'
        "</div>"
        f'<div class="hvr-c-right">{action_html}{bm_btn}{share_btn}</div>'
        "</div>"
    )


def _offer_json_ld(
    item: dict[str, Any],
    slug: str = "",
    sec_name: str = "All Offers",
    sec_url: str = "/",
) -> str:
    store = _normalize_store(item["store"])
    canonical_url = f"{SITE_BASE_URL}/offers/{slug}/" if slug else SITE_BASE_URL
    cat = str(item.get("category") or "").lower()
    schemas: list[dict[str, Any]] = []

    breadcrumb_ld = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": f"{SITE_BASE_URL}/"},
            {"@type": "ListItem", "position": 2, "name": sec_name, "item": f"{SITE_BASE_URL}{sec_url}"},
            {"@type": "ListItem", "position": 3, "name": item["title"], "item": canonical_url},
        ],
    }
    schemas.append(breadcrumb_ld)

    # Emit Offer schema only for items with a real known price (never fake $0.00 on coupons)
    if cat in {"deal", "freebie", "course", "software"}:
        offer_ld: dict[str, Any] = {
            "@context": "https://schema.org",
            "@type": "Offer",
            "name": item["title"],
            "priceCurrency": "USD",
            "price": f"{float(item.get('sale_price', 0.0)):.2f}",
            "availability": "https://schema.org/InStock",
            "url": canonical_url,
            "seller": {"@type": "Organization", "name": store},
        }
        end_raw = str(item.get("end_date") or "").strip()
        if end_raw and end_raw.upper() not in {"N/A", "NONE"}:
            offer_ld["validThrough"] = end_raw
        img = _upgrade_image_url(str(item.get("image", "")).strip())
        if img.startswith(("https://", "http://")):
            offer_ld["image"] = img
        schemas.append(offer_ld)

    has_code = _is_real_code(item.get("coupon_code", ""))
    faq_entities = [
        {
            "@type": "Question",
            "name": f"How do I redeem this {store} offer?",
            "acceptedAnswer": {
                "@type": "Answer",
                "text": (
                    f"Click Show Code to reveal and copy the code, review eligibility terms, "
                    f"and paste it at checkout in your web browser on {store}."
                    if has_code
                    else f"Click the verified link to visit {store} in your web browser—the discount applies automatically."
                ),
            },
        },
        {
            "@type": "Question",
            "name": f"When was this {store} offer last checked?",
            "acceptedAnswer": {
                "@type": "Answer",
                "text": (
                    f"Last verified automatically on {item['verified_at']} from trusted feeds. "
                    "Expired offers are purged automatically."
                ),
            },
        },
    ]
    schemas.append(
        {
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": faq_entities,
        }
    )

    return "".join(
        f'<script type="application/ld+json">{json.dumps(sc, ensure_ascii=False)}</script>'
        for sc in schemas
    )


def _home_grid_section(
    title: str, href: str, cards: list[str], total_count: int
) -> str:
    if not cards:
        return ""
    return (
        '<section class="hvr-home-sec">'
        '<div class="hvr-sec-head">'
        f"<h2>{title}</h2>"
        f'<a class="hvr-sec-link" href="{href}">View All ({total_count}) →</a>'
        "</div>"
        f'<div class="hvr-grid">{"".join(cards)}</div>'
        "</section>"
    )


def _home_coupon_section(
    title: str, href: str, rows: list[str], total_count: int
) -> str:
    if not rows:
        return ""
    return (
        '<section class="hvr-home-sec">'
        '<div class="hvr-sec-head">'
        f"<h2>{title}</h2>"
        f'<a class="hvr-sec-link" href="{href}">All Coupons ({total_count}) →</a>'
        "</div>"
        f'<div class="hvr-coupon-list">{"".join(rows)}</div>'
        "</section>"
    )


def _pick_balanced(items: list[str], target: int = 4) -> list[str]:
    if len(items) >= target:
        return items[:target]
    return items


def _interleave_by_store(
    pairs: list[tuple[dict[str, Any], str]],
) -> list[tuple[dict[str, Any], str]]:
    """Round-robin interleave offers by normalized store so identical brands do not sit adjacent while keeping top picks first."""
    if len(pairs) <= 2:
        return list(pairs)
    queues: dict[str, list[tuple[dict[str, Any], str]]] = {}
    store_order: list[str] = []
    for pair in pairs:
        skey = _normalize_store(pair[0].get("store", "")).lower() or "store"
        if skey not in queues:
            queues[skey] = []
            store_order.append(skey)
        queues[skey].append(pair)

    interleaved: list[tuple[dict[str, Any], str]] = []
    last_skey = ""
    while queues:
        chosen = ""
        for skey in store_order:
            if skey in queues and skey != last_skey:
                chosen = skey
                break
        if not chosen:
            chosen = next(skey for skey in store_order if skey in queues)
        interleaved.append(queues[chosen].pop(0))
        if not queues[chosen]:
            del queues[chosen]
        last_skey = chosen
        store_order.remove(chosen)
        if chosen in queues:
            store_order.append(chosen)
    return interleaved


def _mark_duplicate_visuals(
    pairs: list[tuple[dict[str, Any], str]],
    brand_covers: dict[str, str] | None = None,
) -> list[bool]:
    """Return per-card alt_visual flags: True for 2nd+ SaaS store cards or any repeated thumbnail URL on the same page."""
    seen_saas_stores: set[str] = set()
    seen_images: set[str] = set()
    flags: list[bool] = []
    covers = brand_covers or {}
    for item, _ in pairs:
        cat = str(item.get("category") or "")
        store_norm = _normalize_store(item.get("store", "")).lower()
        if cat == "coupon":
            cover_url = covers.get(store_norm, "").strip().lower()
            is_dup = store_norm in seen_saas_stores or bool(cover_url and cover_url in seen_images)
            seen_saas_stores.add(store_norm)
            if cover_url and not is_dup:
                seen_images.add(cover_url)
            flags.append(is_dup)
        else:
            img_norm = _upgrade_image_url(str(item.get("image", "")).strip()).lower()
            is_dup = bool(img_norm and img_norm in seen_images)
            if img_norm and not is_dup:
                seen_images.add(img_norm)
            flags.append(is_dup)
    return flags


def _coupon_rank_key(item: dict[str, Any]) -> tuple[int, int, int]:
    is_saas = _is_ai_saas_coupon(item)
    has_code = _is_real_code(item.get("coupon_code", ""))
    disc = int(item.get("discount_percent", 0) or 0)
    has_label = bool(str(item.get("discount_label") or "").strip())
    if is_saas and has_code:
        tier = 0
    elif is_saas and (disc >= 20 or has_label):
        tier = 1
    elif has_code:
        tier = 2
    else:
        tier = 3
    return (tier, -disc, 0 if has_code else 1)


def _sort_coupons(
    pairs: list[tuple[dict[str, Any], str]],
) -> list[tuple[dict[str, Any], str]]:
    filtered = [p for p in pairs if not _is_non_english_promo(p[0])]
    filtered.sort(key=lambda p: _coupon_rank_key(p[0]))
    return filtered


def _write_search_index(
    static_dir: Path,
    all_pairs: list[tuple[dict[str, Any], str]],
) -> None:
    static_dir.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, Any]] = []
    seen_slugs: set[str] = set()
    for item, slug in all_pairs:
        if slug in seen_slugs:
            continue
        seen_slugs.add(slug)
        cat = item["category"]
        store = _normalize_store(item.get("store", ""))
        disc = int(item.get("discount_percent", 0))
        code = str(item.get("coupon_code", "")).strip()
        title = (
            _clean_coupon_title(item["title"], code, store, disc)
            if cat == "coupon"
            else str(item["title"])
        )
        if cat == "course":
            badge = "FREE COURSE"
        elif cat == "software":
            badge = "FREE LICENSE"
        elif cat == "freebie":
            badge = "100% FREE"
        elif cat == "coupon":
            badge = f"{disc}% OFF" if disc > 0 else "COUPON"
        else:
            sale = float(item.get("sale_price", 0.0))
            badge = f"${sale:.2f}" if sale > 0 else f"-{disc}%"
        topic = str(item.get("topic") or "")
        records.append(
            {
                "t": title,
                "s": f"{store} · {topic}" if topic else store,
                "c": cat,
                "b": badge,
                "u": f"/offers/{slug}/",
                "k": f"{title} {store} {cat} {topic}".lower(),
            }
        )
    (static_dir / "search-index.json").write_text(
        json.dumps(records, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )


def _write_home(
    content_dir: Path,
    apis_cfg: dict[str, Any],
    data: dict[str, Any],
    freebie_pairs: list[tuple[dict[str, Any], str]],
    price_drop_pairs: list[tuple[dict[str, Any], str]],
    coupon_pairs: list[tuple[dict[str, Any], str]],
    course_pairs: list[tuple[dict[str, Any], str]],
    ai_saas_pairs: list[tuple[dict[str, Any], str]],
    brand_covers: dict[str, str],
    head_tag: str,
    script_tag: str,
    price_series: dict[str, list[Any]] | None = None,
) -> None:
    updated = data.get("updated_at", datetime.now(UTC).isoformat())
    human_time = _format_human_time(updated)

    freebie_alts = _mark_duplicate_visuals(freebie_pairs)
    deal_alts = _mark_duplicate_visuals(price_drop_pairs, brand_covers=brand_covers)
    saas_alts = _mark_duplicate_visuals(ai_saas_pairs, brand_covers=brand_covers)

    freebie_cards = [
        _card_html(it, sl, i, alt_visual=freebie_alts[i])
        for i, (it, sl) in enumerate(freebie_pairs)
    ]
    deal_cards = [
        _card_html(
            it,
            sl,
            i,
            topic_override=_price_drop_topic(it),
            price_series=price_series,
            alt_visual=deal_alts[i],
        )
        if it["category"] == "deal"
        else _saas_card_html(
            it,
            sl,
            i,
            topic_override=_price_drop_topic(it),
            brand_covers=brand_covers,
            alt_visual=deal_alts[i],
        )
        for i, (it, sl) in enumerate(price_drop_pairs)
    ]
    coupon_rows = [_coupon_row_html(it, sl, i) for i, (it, sl) in enumerate(coupon_pairs)]
    course_cards = [_course_card_html(it, sl, i) for i, (it, sl) in enumerate(course_pairs)]
    saas_cards = [
        _saas_card_html(it, sl, i, brand_covers=brand_covers, alt_visual=saas_alts[i])
        for i, (it, sl) in enumerate(ai_saas_pairs)
    ]

    ad_html = _ad_slot(apis_cfg)

    profit_sections_html = "".join(
        [
            _home_coupon_section(
                "Trending Verified Promo Codes",
                "/coupons/",
                coupon_rows[:4],
                len(coupon_rows),
            ),
            _home_grid_section(
                "AI, SaaS & Software Discounts",
                "/ai-saas/",
                _pick_balanced(saas_cards, 4),
                len(saas_cards),
            ),
        ]
    )
    profit_zone_html = (
        '<div class="hvr-zone-profit">'
        '<div class="hvr-zone-divider">★ Verified Partner Deals · Highest Savings</div>'
        f"{profit_sections_html}"
        '<div class="hvr-cmp-callout" style="margin-top:6px;margin-bottom:0">'
        '<div class="hvr-cmp-callout-txt"><strong>Not sure which tool is worth paying for?</strong><br>'
        'Read our side-by-side comparisons with live verified promo codes before you subscribe.</div>'
        '<a class="hvr-btn-compare" href="/compare/">⚖ Compare Top Tools →</a>'
        "</div></div>"
        if profit_sections_html
        else ""
    )

    community_sections_html = "".join(
        [
            _home_grid_section(
                "100% Free Courses Today",
                "/courses/",
                _pick_balanced(course_cards, 4),
                len(course_cards),
            ),
            _home_grid_section(
                "100% Free Games Today",
                "/freebies/",
                _pick_balanced(freebie_cards, 4),
                len(freebie_cards),
            ),
            _home_grid_section(
                "Historical-Low Price Drops",
                "/deals/",
                _pick_balanced(deal_cards, 4),
                len(deal_cards),
            ),
        ]
    )
    community_zone_html = (
        '<div class="hvr-zone-community">'
        '<div class="hvr-zone-divider">● 100% Freebies &amp; Historical-Low Drops</div>'
        f"{community_sections_html}</div>"
        if community_sections_html
        else ""
    )

    sections_html = f"{profit_zone_html}{community_zone_html}"

    wl_modal = (
        '<div id="hvr-wl-modal" class="hvr-modal-bg" role="dialog" aria-modal="true" aria-label="Saved Watchlist">'
        '<div class="hvr-modal">'
        '<div class="hvr-sb-head">'
        '<h3 class="hvr-sb-title">Your Saved Watchlist</h3>'
        '<button id="hvr-wl-close" class="hvr-btn-sq" type="button" aria-label="Close">✕</button>'
        "</div>"
        '<div id="hvr-wl-body"></div>'
        + _tg_callout_html(
            "watchlist_modal",
            "Don't want to check manually?",
            "Get instant alerts on @HonestValueRadarDeals before saved deals expire.",
        )
        + "</div></div>"
    )

    # Smart secondary cards: match TOP VERIFIED SAVINGS card structure 1-for-1 (hide empty categories)
    secondary_cards: list[str] = []
    if len(freebie_cards) > 0:
        secondary_cards.append(
            '<a class="hvr-cat-card hvr-cat-card-free" href="/freebies/">'
            f'<div class="hvr-cat-vis hvr-bn-freebies">{BANNER_SVGS["freebies"]}'
            f'<span class="hvr-cat-vis-badge">{len(freebie_cards)} Free</span></div>'
            '<div class="hvr-cat-body"><span class="hvr-cat-name">100% Free Games</span>'
            '<span class="hvr-cat-desc">Official paid PC &amp; mobile games at $0.00</span>'
            '<span class="hvr-cat-go">Claim Free Games →</span></div></a>'
        )
    if len(deal_cards) > 0:
        secondary_cards.append(
            '<a class="hvr-cat-card hvr-cat-card-free" href="/deals/">'
            f'<div class="hvr-cat-vis hvr-bn-deals">{BANNER_SVGS["deals"]}'
            f'<span class="hvr-cat-vis-badge">{len(deal_cards)} Drops</span></div>'
            '<div class="hvr-cat-body"><span class="hvr-cat-name">Price Drops</span>'
            '<span class="hvr-cat-desc">Verified historical lows on games &amp; tools</span>'
            '<span class="hvr-cat-go">Explore Drops →</span></div></a>'
        )
    if len(course_cards) > 0:
        secondary_cards.append(
            '<a class="hvr-cat-card hvr-cat-card-free" href="/courses/">'
            f'<div class="hvr-cat-vis hvr-bn-courses">{BANNER_SVGS["courses"]}'
            f'<span class="hvr-cat-vis-badge">{len(course_cards)} Free</span></div>'
            '<div class="hvr-cat-body"><span class="hvr-cat-name">Free Courses</span>'
            '<span class="hvr-cat-desc">100% off top-rated Udemy courses today</span>'
            '<span class="hvr-cat-go">Browse Courses →</span></div></a>'
        )
    earn_cnt = len(_active_earn_platforms(apis_cfg))
    earn_badge = f"{earn_cnt} Vetted" if earn_cnt > 0 else "Guides"
    secondary_cards.append(
        '<a class="hvr-cat-card hvr-cat-card-free" href="/earn/">'
        f'<div class="hvr-cat-vis hvr-bn-earn">{BANNER_SVGS["earn"]}'
        f'<span class="hvr-cat-vis-badge">{earn_badge}</span></div>'
        '<div class="hvr-cat-body"><span class="hvr-cat-name">Earn Hub</span>'
        '<span class="hvr-cat-desc">Vetted reward platforms, payouts &amp; skip lists</span>'
        '<span class="hvr-cat-go">Open Earn Hub →</span></div></a>'
    )
    secondary_strip_html = (
        '<div class="hvr-hub-heading-wrap">'
        '<h2 class="hvr-hub-heading">More Categories &amp; Hubs</h2>'
        '<span class="hvr-hub-heading-sub">Freebies, price drops, courses &amp; vetted guides</span>'
        "</div>"
        f'<div class="hvr-cat-grid-secondary">{"".join(secondary_cards)}</div>'
    )

    active_store_slugs = {
        _brand_slug(_normalize_store(it.get("store", "")))
        for it, _ in coupon_pairs
        if it.get("store")
    }
    store_hub_cnt = len(set(CORE_STORE_PROFILES.keys()) | active_store_slugs)

    profit_cards: list[str] = []
    if len(coupon_rows) > 0:
        profit_cards.append(
            '<a class="hvr-cat-card hvr-cat-card-profit" href="/coupons/">'
            f'<div class="hvr-cat-vis hvr-bn-coupons">{BANNER_SVGS["coupons"]}'
            f'<span class="hvr-cat-vis-badge">{len(coupon_rows)} Verified</span></div>'
            '<div class="hvr-cat-body"><span class="hvr-cat-name">Verified Promo Codes</span>'
            '<span class="hvr-cat-desc">Tested store codes with honest discount labels &amp; terms</span>'
            '<span class="hvr-cat-go">Reveal Codes →</span></div></a>'
        )
    if len(saas_cards) > 0:
        profit_cards.append(
            '<a class="hvr-cat-card hvr-cat-card-profit" href="/ai-saas/">'
            f'<div class="hvr-cat-vis hvr-bn-ai_saas">{BANNER_SVGS["ai_saas"]}'
            f'<span class="hvr-cat-vis-badge">{len(saas_cards)} Deals</span></div>'
            '<div class="hvr-cat-body"><span class="hvr-cat-name">AI &amp; SaaS Deals</span>'
            '<span class="hvr-cat-desc">AI video, VPNs, hosting &amp; software subscription savings</span>'
            '<span class="hvr-cat-go">Explore AI &amp; SaaS →</span></div></a>'
        )
    profit_cards.append(
        '<a class="hvr-cat-card hvr-cat-card-profit" href="/compare/">'
        f'<div class="hvr-cat-vis hvr-bn-compare">{BANNER_SVGS["deals"]}'
        f'<span class="hvr-cat-vis-badge">{len(COMPARISON_HUBS)} Guides</span></div>'
        '<div class="hvr-cat-body"><span class="hvr-cat-name">Compare Top Tools</span>'
        '<span class="hvr-cat-desc">InVideo vs CapCut, TurboVPN vs NordVPN &amp; more</span>'
        '<span class="hvr-cat-go">Compare &amp; Save →</span></div></a>'
    )
    profit_cards.append(
        '<a class="hvr-cat-card hvr-cat-card-profit" href="/stores/">'
        f'<div class="hvr-cat-vis hvr-bn-stores">{BANNER_SVGS["stores"]}'
        f'<span class="hvr-cat-vis-badge">{store_hub_cnt} Hubs</span></div>'
        '<div class="hvr-cat-body"><span class="hvr-cat-name">All Store Hubs</span>'
        '<span class="hvr-cat-desc">Permanent coupon hubs for top brands &amp; SaaS tools</span>'
        '<span class="hvr-cat-go">Browse Store Hubs →</span></div></a>'
    )

    hero_tg_url = f"{TELEGRAM_CHANNEL_URL}?utm_source=site&utm_medium=hero&utm_campaign=tg_growth"
    hero_html = (
        '<div class="hvr-hero-box">'
        '<div class="hvr-pill-live"><span class="hvr-pulse"></span>'
        f"Auto-Verified Every 6 Hours · {_esc(human_time)}</div>"
        '<h1 class="hvr-hero-title">Stop Paying Full Price. '
        "<span>Verified Promo Codes, AI &amp; SaaS Deals, Freebies &amp; Honest Guides.</span></h1>"
        '<p class="hvr-hero-sub">Verified promo codes, AI &amp; SaaS deals, permanent store hubs '
        "(All Store Hubs), side-by-side tool comparisons, 100% free courses &amp; games, "
        "historical-low price drops, and vetted reward guides (Earn Hub)—auto-checked every 6 hours "
        "with expired offers purged and zero pop-ups.</p>"
        '<div class="hvr-search-wrap">'
        '<div class="hvr-search-box">'
        '<input id="hvr-home-q" class="hvr-input" type="search" autocomplete="off" '
        'placeholder="Search InVideo, CapCut, AliExpress, VPNs, or free games...">'
        '<div id="hvr-search-drop" class="hvr-search-drop"></div></div>'
        '<div class="hvr-meta-strip">'
        '<button id="hvr-wl-open" class="hvr-saved-pill" type="button">'
        '♥ Saved (<span class="hvr-bm-count">0</span>)</button>'
        f'<a class="hvr-tg-pill" href="{hero_tg_url}" target="_blank" rel="noopener noreferrer">✈ Telegram Alerts</a>'
        f"{_extra_social_pills_html()}"
        '<span>Tracked Savings: <strong class="hvr-saved-val">$0.00</strong></span>'
        "</div></div>"
        '<div class="hvr-zone-eyebrow hvr-eyebrow-profit">★ Top Verified Savings</div>'
        f'<div class="hvr-cat-grid-profit">{"".join(profit_cards)}</div>'
        f"{secondary_strip_html}"
        "</div>"
    )

    body = "\n".join(
        [
            _front_matter(
                "HonestValueRadar — Verified Coupons, AI Deals, Free Courses & Drops",
                "Verified promo codes, AI & SaaS deals, store hubs, tool comparisons, "
                "100% free courses & games, price drops, and Earn Hub guides updated every 6h.",
                updated,
                sitemap_priority=1.0,
                sitemap_changefreq="daily",
            ),
            head_tag,
            hero_html,
            ad_html,
            sections_html,
            _footer_html(human_time),
            wl_modal,
            script_tag,
        ]
    )
    (content_dir / "_index.md").write_text(body, encoding="utf-8")


def _build_store_options(
    counts: Counter[str], attr_name: str, all_label: str, show_icons: bool = True
) -> str:
    total = sum(counts.values())
    rows = [
        f'<button class="hvr-store-opt active" type="button" {attr_name}="all">'
        f'<span class="hvr-store-opt-l"><span>{all_label}</span></span>'
        f'<span class="hvr-store-cnt">{total}</span></button>'
    ]
    for name, cnt in counts.most_common(14):
        ico = (
            _mini_logo_html(_brand_domain(name), name)
            if (show_icons and name not in {"Other", "PC", "Console"})
            else ""
        )
        rows.append(
            f'<button class="hvr-store-opt" type="button" {attr_name}="{_esc(name.lower())}">'
            f'<span class="hvr-store-opt-l">{ico}<span>{_esc(name)}</span></span>'
            f'<span class="hvr-store-cnt">{cnt}</span></button>'
        )
    return "".join(rows)


def _coupon_store_strip(pairs: list[tuple[dict[str, Any], str]]) -> str:
    if not pairs:
        return ""
    counts: Counter[str] = Counter()
    logos: dict[str, str] = {}
    for it, _ in pairs:
        st = _normalize_store(it.get("store", ""))
        counts[st] += 1
        img = str(it.get("image", "")).strip()
        if st not in logos and img.startswith(("https://", "http://")):
            logos[st] = img
    cards = [
        '<button class="hvr-st-card active" type="button" data-quick-store="all">'
        '<span class="hvr-st-meta"><span class="hvr-st-name">All Stores</span>'
        f'<span class="hvr-st-cnt">{len(pairs)} verified</span></span></button>'
    ]
    for name, cnt in counts.most_common(12):
        src = logos.get(name) or _favicon_url(_brand_domain(name))
        cards.append(
            f'<button class="hvr-st-card" type="button" data-quick-store="{_esc(name.lower())}">'
            '<span class="hvr-st-logo-box">'
            f'<img class="hvr-st-logo" src="{_esc(src)}" alt="{_esc(name)}" loading="lazy" '
            "onerror=\"this.parentElement.style.display='none';\"></span>"
            f'<span class="hvr-st-meta"><span class="hvr-st-name">{_esc(name)}</span>'
            f'<span class="hvr-st-cnt">{cnt} offers</span></span></button>'
        )
    return f'<div class="hvr-store-strip" aria-label="Filter by store">{"".join(cards)}</div>'


def _write_filtered_page(
    path: Path,
    mode: str,
    title: str,
    desc: str,
    updated: str,
    human_time: str,
    banner_html: str,
    pairs: list[tuple[dict[str, Any], str]],
    rendered_items: list[str],
    container_cls: str,
    page_size: int,
    head_tag: str,
    script_tag: str,
    top_strip_html: str = "",
    sidebar_extra: str = "",
    empty_msg: str = "No active items right now. Next auto-check soon.",
    subtle_footer_note: str = "",
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    total = len(rendered_items)

    if mode == "coupons":
        store_counts = Counter(_normalize_store(it.get("store", "")) for it, _ in pairs)
        specific_filters = (
            '<div class="hvr-fg"><span class="hvr-fg-label">Offer Type</span>'
            '<div class="hvr-chip-group">'
            '<button class="hvr-chip active" type="button" data-f-type="all">All</button>'
            '<button class="hvr-chip" type="button" data-f-type="code">Codes Only</button>'
            '<button class="hvr-chip" type="button" data-f-type="deal">Auto Deals</button>'
            "</div></div>"
            '<div class="hvr-fg"><span class="hvr-fg-label">Minimum Discount</span>'
            '<div class="hvr-chip-group">'
            '<button class="hvr-chip active" type="button" data-f-disc="0">Any</button>'
            '<button class="hvr-chip" type="button" data-f-disc="20">20%+</button>'
            '<button class="hvr-chip" type="button" data-f-disc="40">40%+</button>'
            '<button class="hvr-chip" type="button" data-f-disc="50">50%+</button>'
            "</div></div>"
            '<div class="hvr-fg"><span class="hvr-fg-label">Store</span>'
            f'<div class="hvr-store-list">{_build_store_options(store_counts, "data-f-store", "All Stores")}</div>'
            "</div>"
        )
        sort_options = (
            '<option value="default">Best Verified First</option>'
            '<option value="disc-desc">Highest Discount</option>'
        )
        presets_html = (
            '<button class="hvr-preset" type="button" data-preset="codes">Codes Only</button>'
            '<button class="hvr-preset" type="button" data-preset="disc50">50%+ OFF</button>'
            '<button class="hvr-preset" type="button" data-preset="newuser">New Users</button>'
        )
    elif mode == "courses":
        topic_counts = Counter(str(it.get("topic") or "General Skills") for it, _ in pairs)
        specific_filters = (
            '<div class="hvr-fg"><span class="hvr-fg-label">Original Value</span>'
            '<div class="hvr-chip-group">'
            '<button class="hvr-chip active" type="button" data-f-val="0">Any</button>'
            '<button class="hvr-chip" type="button" data-f-val="20">$20+ Value</button>'
            '<button class="hvr-chip" type="button" data-f-val="50">$50+ Value</button>'
            "</div></div>"
            '<div class="hvr-fg"><span class="hvr-fg-label">Category / Topic</span>'
            f'<div class="hvr-store-list">{_build_store_options(topic_counts, "data-f-topic", "All Topics", show_icons=False)}</div>'
            "</div>"
        )
        sort_options = (
            '<option value="default">Highest Rated First</option>'
            '<option value="rating-desc">Rating (High to Low)</option>'
            '<option value="val-desc">Highest Original Price</option>'
        )
        topic_presets = "".join(
            f'<button class="hvr-preset" type="button" data-preset="topic:{_esc(t.lower())}">{_esc(t)}</button>'
            for t, _ in topic_counts.most_common(6)
        )
        presets_html = (
            f"{topic_presets}"
            '<button class="hvr-preset" type="button" data-preset="rated">Top Rated</button>'
        )
    elif mode == "ai_saas":
        topic_counts = Counter(_saas_topic(it) for it, _ in pairs)
        store_counts = Counter(_normalize_store(it.get("store", "")) for it, _ in pairs)
        specific_filters = (
            '<div class="hvr-fg"><span class="hvr-fg-label">Offer Type</span>'
            '<div class="hvr-chip-group">'
            '<button class="hvr-chip active" type="button" data-f-type="all">All</button>'
            '<button class="hvr-chip" type="button" data-f-type="code">Promo Codes</button>'
            '<button class="hvr-chip" type="button" data-f-type="license">Free Licenses</button>'
            '<button class="hvr-chip" type="button" data-f-type="deal">Auto Deals</button>'
            "</div></div>"
            '<div class="hvr-fg"><span class="hvr-fg-label">Category</span>'
            f'<div class="hvr-store-list">{_build_store_options(topic_counts, "data-f-topic", "All Categories", show_icons=False)}</div>'
            "</div>"
            '<div class="hvr-fg"><span class="hvr-fg-label">Brand / Source</span>'
            f'<div class="hvr-store-list">{_build_store_options(store_counts, "data-f-store", "All Brands")}</div>'
            "</div>"
        )
        sort_options = (
            '<option value="default">Featured First</option>'
            '<option value="disc-desc">Highest Discount</option>'
        )
        presets_html = (
            '<button class="hvr-preset" type="button" data-preset="topic:ai & video">AI &amp; Video</button>'
            '<button class="hvr-preset" type="button" data-preset="license">Free Licenses</button>'
            '<button class="hvr-preset" type="button" data-preset="codes">Promo Codes</button>'
            '<button class="hvr-preset" type="button" data-preset="topic:vpn & security">VPN &amp; Security</button>'
        )
    elif mode == "freebies":
        plat_counts: Counter[str] = Counter()
        for it, _ in pairs:
            for p in _extract_platforms(it.get("store", "")):
                plat_counts[p] += 1
        specific_filters = (
            '<div class="hvr-fg"><span class="hvr-fg-label">Original Value</span>'
            '<div class="hvr-chip-group">'
            '<button class="hvr-chip active" type="button" data-f-val="0">Any</button>'
            '<button class="hvr-chip" type="button" data-f-val="5">$5+ Value</button>'
            '<button class="hvr-chip" type="button" data-f-val="15">$15+ Value</button>'
            "</div></div>"
            '<div class="hvr-fg"><span class="hvr-fg-label">Platform / Store</span>'
            f'<div class="hvr-store-list">{_build_store_options(plat_counts, "data-f-plat", "All Platforms")}</div>'
            "</div>"
        )
        sort_options = (
            '<option value="default">Featured Freebies</option>'
            '<option value="val-desc">Highest Value First</option>'
        )
        presets_html = (
            '<button class="hvr-preset" type="button" data-preset="steam">Steam</button>'
            '<button class="hvr-preset" type="button" data-preset="epic">Epic Games</button>'
            '<button class="hvr-preset" type="button" data-preset="val10">$10+ Value</button>'
        )
    else:
        topic_counts = Counter(_price_drop_topic(it) for it, _ in pairs)
        store_counts = Counter(_normalize_store(it.get("store", "")) for it, _ in pairs)
        specific_filters = (
            '<div class="hvr-fg"><span class="hvr-fg-label">Category</span>'
            f'<div class="hvr-store-list">{_build_store_options(topic_counts, "data-f-topic", "All Categories", show_icons=False)}</div>'
            "</div>"
            '<div class="hvr-fg"><span class="hvr-fg-label">Max Price</span>'
            '<div class="hvr-chip-group">'
            '<button class="hvr-chip active" type="button" data-f-price="9999">Any</button>'
            '<button class="hvr-chip" type="button" data-f-price="5">Under $5</button>'
            '<button class="hvr-chip" type="button" data-f-price="10">Under $10</button>'
            '<button class="hvr-chip" type="button" data-f-price="20">Under $20</button>'
            "</div></div>"
            '<div class="hvr-fg"><span class="hvr-fg-label">Minimum Discount</span>'
            '<div class="hvr-chip-group">'
            '<button class="hvr-chip active" type="button" data-f-disc="0">Any</button>'
            '<button class="hvr-chip" type="button" data-f-disc="50">50%+</button>'
            '<button class="hvr-chip" type="button" data-f-disc="75">75%+</button>'
            '<button class="hvr-chip" type="button" data-f-disc="90">90%+</button>'
            "</div></div>"
            '<div class="hvr-fg">'
            '<label class="hvr-toggle-row"><span>Historical Low Only</span>'
            '<input id="hvr-f-low" type="checkbox"></label></div>'
            '<div class="hvr-fg"><span class="hvr-fg-label">Store</span>'
            f'<div class="hvr-store-list">{_build_store_options(store_counts, "data-f-store", "All Stores")}</div>'
            "</div>"
        )
        sort_options = (
            '<option value="default">Top Verified Drops</option>'
            '<option value="price-asc">Lowest Price</option>'
            '<option value="disc-desc">Biggest Discount</option>'
        )
        presets_html = (
            '<button class="hvr-preset" type="button" data-preset="topic:games">Games</button>'
            '<button class="hvr-preset" type="button" data-preset="topic:software">Software</button>'
            '<button class="hvr-preset" type="button" data-preset="topic:ai & tech">AI &amp; Tech</button>'
            '<button class="hvr-preset" type="button" data-preset="under5">Under $5</button>'
            '<button class="hvr-preset" type="button" data-preset="histlow">Historical Low</button>'
            '<button class="hvr-preset" type="button" data-preset="disc75">75%+ OFF</button>'
        )

    remaining = max(0, total - page_size)
    load_more_html = (
        '<div class="hvr-load-wrap" id="hvr-load-wrap">'
        '<button id="hvr-load-btn" class="hvr-btn hvr-btn-alt" type="button">'
        f"Load More ({remaining} remaining)</button></div>"
        if remaining > 0
        else ""
    )

    filter_icon = (
        '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<line x1="4" y1="6" x2="20" y2="6"/><line x1="7" y1="12" x2="17" y2="12"/>'
        '<line x1="10" y1="18" x2="14" y2="18"/></svg>'
    )

    if rendered_items:
        main_block = (
            f"{top_strip_html}"
            '<div id="hvr-drawer-bg" class="hvr-drawer-bg"></div>'
            '<div class="hvr-layout">'
            '<aside id="hvr-sidebar" class="hvr-sidebar" aria-label="Filters">'
            '<div class="hvr-sb-head">'
            '<h3 class="hvr-sb-title">Filters</h3>'
            '<div style="display:flex;align-items:center;gap:6px">'
            '<button id="hvr-sb-reset" class="hvr-sb-reset" type="button">Reset All</button>'
            '<button id="hvr-sb-close" class="hvr-sb-close" type="button" aria-label="Close">✕</button>'
            "</div></div>"
            '<div class="hvr-fg"><span class="hvr-fg-label">Search</span>'
            '<input id="hvr-q" class="hvr-input" type="search" placeholder="Title, topic, or store..."></div>'
            f"{specific_filters}"
            '<div class="hvr-fg"><span class="hvr-fg-label">Sort By</span>'
            f'<select id="hvr-sort" class="hvr-select">{sort_options}</select></div>'
            '<div class="hvr-fg">'
            '<label class="hvr-toggle-row"><span>♥ Saved Only</span>'
            '<input id="hvr-f-saved" type="checkbox"></label></div>'
            f"{sidebar_extra}"
            "</aside>"
            "<div>"
            '<div class="hvr-toolbar">'
            '<div class="hvr-tb-left">'
            f'<button id="hvr-mob-filter" class="hvr-mob-filter-btn" type="button">{filter_icon}'
            '<span>Filters &amp; Sort</span>'
            '<span id="hvr-f-badge" class="hvr-f-badge hvr-hidden">0</span></button>'
            f'<div class="hvr-preset-bar">{presets_html}</div>'
            "</div>"
            f'<span id="hvr-count" class="hvr-count-txt">Showing {min(total, page_size)} of {total}</span>'
            "</div>"
            f'<div class="{container_cls}" id="hvr-list" data-page-size="{page_size}">{"".join(rendered_items)}</div>'
            '<div id="hvr-empty" class="hvr-box hvr-hidden">'
            "No offers match your current filters. Tap <strong>Reset All</strong> to see all verified offers.</div>"
            f"{load_more_html}"
            "</div></div>"
        )
    else:
        main_block = f'<div class="hvr-box">{empty_msg}</div>'

    tg_cta = _tg_callout_html(
        f"listing_{mode}",
        "Want fresh verified drops before they expire?",
        "Join @HonestValueRadarDeals on Telegram for real-time coupons, free games, and AI deals.",
    )
    parts = [
        _front_matter(
            title,
            desc,
            updated,
            sitemap_priority=0.9 if mode in {"coupons", "ai_saas"} else 0.75,
            sitemap_changefreq="daily",
        ),
        head_tag,
        banner_html,
        main_block,
        tg_cta,
    ]
    if subtle_footer_note:
        parts.append(subtle_footer_note)
    parts.extend([_footer_html(human_time), script_tag])
    content = "\n".join(parts)
    path.write_text(content, encoding="utf-8")


EARN_PLATFORM_DEFS: tuple[dict[str, Any], ...] = (
    {
        "key": "freecash",
        "name": "Freecash",
        "env_var": "FREECASH_REFERRAL_URL",
        "monogram": "FC",
        "icon_domain": "freecash.com",
        "head_cls": "hvr-fb-freebie",
        "type_key": "fast",
        "type_label": "Fast Tasks",
        "subtitle": "Games &amp; App Trials",
        "summary": "Earn directly from official game milestones and short surveys with fast, low-threshold cashouts.",
        "min_payout": "5",
        "payout_keys": ("paypal", "crypto", "giftcards"),
        "id_required": False,
        "pills": ("PayPal", "Crypto", "Gift Cards", "Region Varies"),
        "steps": (
            "Sign up with Google or Email (no VPN).",
            "Pick 1 high-rated app install or quick milestone.",
            "Cash out as soon as you reach the minimum threshold.",
        ),
        "honesty_note": "Offer availability, welcome bonuses, and cashout eligibility vary by region.",
        "default_bonus": "Welcome Bonus",
    },
    {
        "key": "pawns_app",
        "name": "Pawns.app",
        "env_var": "PAWNS_REFERRAL_URL",
        "monogram": "PA",
        "icon_domain": "pawns.app",
        "head_cls": "hvr-fb-deal",
        "type_key": "passive",
        "type_label": "Passive + Polls",
        "subtitle": "Background &amp; Quick Polls",
        "summary": "Share unused bandwidth safely in the background or answer short polls with a $5 minimum payout.",
        "min_payout": "5",
        "payout_keys": ("paypal", "crypto"),
        "id_required": False,
        "pills": ("Min. $5", "PayPal", "Bitcoin", "Global"),
        "steps": (
            "Install the official app on PC or phone.",
            "Keep it running quietly in the background.",
            "Withdraw directly once your balance hits $5.",
        ),
        "honesty_note": "Rewards and bonus terms reflect current Pawns.app tier and bonus rules.",
        "default_bonus": "Starter Bonus",
    },
    {
        "key": "sproutgigs",
        "name": "SproutGigs",
        "env_var": "SPROUTGIGS_REFERRAL_URL",
        "monogram": "SG",
        "icon_domain": "",
        "head_cls": "hvr-fb-software",
        "type_key": "micro",
        "type_label": "Micro-Tasks",
        "subtitle": "Small Freelance Gigs",
        "summary": "Complete bite-sized online tasks and freelance micro-jobs with transparent employer ratings and payouts.",
        "min_payout": "5",
        "payout_keys": ("crypto",),
        "id_required": False,
        "pills": ("Min. $5", "Crypto / AirTM", "Global", "No ID Lock"),
        "steps": (
            "Create a worker account and verify your email.",
            "Start with high-success micro-tasks marked Beginner Friendly.",
            "Withdraw once cleared earnings reach the $5 minimum.",
        ),
        "honesty_note": "Employer approval is required on micro-tasks before balances become withdrawable.",
        "default_bonus": "Micro-Tasks",
    },
    {
        "key": "timebucks",
        "name": "TimeBucks",
        "env_var": "TIMEBUCKS_REFERRAL_URL",
        "monogram": "TB",
        "icon_domain": "",
        "head_cls": "hvr-fb-course",
        "type_key": "daily",
        "type_label": "Daily Tasks",
        "subtitle": "Surveys, Clicks &amp; Daily Tasks",
        "summary": "Earn small daily rewards from short polls, micro-tasks, and content checks on a regular payout cycle.",
        "min_payout": "10",
        "payout_keys": ("paypal", "crypto"),
        "id_required": True,
        "pills": ("Min. $5–$10", "PayPal", "Crypto", "ID Required"),
        "steps": (
            "Register with one email address (strictly no VPN).",
            "Complete profile setup and ID verification before cashing out.",
            "Stick to quick polls/tasks and withdraw on scheduled payout days.",
        ),
        "honesty_note": "Commissions and payouts require ID-verified users; task availability varies by region.",
        "default_bonus": "Daily Rewards",
    },
)


def _resolve_earn_referral_url(cfg: dict[str, Any], default_env_var: str) -> str:
    if not cfg.get("enabled", True):
        return ""
    env_var = str(cfg.get("env_referral_url") or default_env_var).strip()
    env_val = os.getenv(env_var, "").strip() if env_var else ""
    raw = env_val or str(cfg.get("referral_url") or "").strip()
    if raw.startswith(("https://", "http://")):
        return raw
    return ""


def _active_earn_platforms(apis_cfg: dict[str, Any]) -> list[tuple[dict[str, Any], str, str]]:
    """Return (platform_def, referral_url, bonus_label) strictly for platforms with valid referral URLs."""
    aff = apis_cfg.get("affiliate_platforms", {})
    if not isinstance(aff, dict):
        aff = {}
    active: list[tuple[dict[str, Any], str, str]] = []
    for pdef in EARN_PLATFORM_DEFS:
        cfg = aff.get(pdef["key"], {})
        if not isinstance(cfg, dict):
            cfg = {}
        url = _resolve_earn_referral_url(cfg, pdef["env_var"])
        if not url:
            continue
        bonus = str(cfg.get("bonus_label") or pdef["default_bonus"]).strip()
        active.append((pdef, url, bonus))
    return active


def _platform_btn(cfg: dict[str, Any], name: str, resolved_url: str = "") -> str:
    url = resolved_url or str(cfg.get("referral_url", "")).strip()
    bonus = _esc(cfg.get("bonus_label", "Welcome Bonus"))
    if url.startswith(("https://", "http://")):
        return (
            f'<a class="hvr-btn hvr-btn-green hvr-card-cta" href="{_esc(url)}" target="_blank" '
            f'rel="noopener noreferrer sponsored">Start on {name} ({bonus}) →</a>'
        )
    return ""


def _write_earn_page(
    content_dir: Path,
    apis_cfg: dict[str, Any],
    updated: str,
    human_time: str,
    head_tag: str,
    script_tag: str,
) -> None:
    active_platforms = _active_earn_platforms(apis_cfg)
    active_cnt = len(active_platforms)
    plat_stat = f"{active_cnt} Vetted Platform{'s' if active_cnt != 1 else ''}" if active_cnt else "Platforms Pending Setup"
    banner = _section_banner(
        "earn",
        "Earn Hub",
        "Easy Tasks & Honest Reward Guides",
        "Zero-hype breakdown of verified reward platforms, realistic earnings estimates, starter checklists, and offers to avoid.",
        "Zero-Hype Verified",
        [plat_stat, "Low $5–$10 Cashout", "Skip List Included"],
    )

    filter_bar_html = ""
    if active_cnt >= 2:
        filter_bar_html = (
            '<div class="hvr-earn-filter-bar" id="hvr-earn-filters">'
            '<div class="hvr-earn-f-row">'
            '<span class="hvr-earn-f-label">Task Type:</span>'
            '<button type="button" class="hvr-earn-f-pill active" data-ef-type="all">All</button>'
            '<button type="button" class="hvr-earn-f-pill" data-ef-type="fast">Fast Tasks</button>'
            '<button type="button" class="hvr-earn-f-pill" data-ef-type="passive">Passive</button>'
            '<button type="button" class="hvr-earn-f-pill" data-ef-type="micro">Micro-Tasks</button>'
            '<button type="button" class="hvr-earn-f-pill" data-ef-type="daily">Daily Tasks</button>'
            "</div>"
            '<div class="hvr-earn-f-row">'
            '<span class="hvr-earn-f-label">Payout:</span>'
            '<button type="button" class="hvr-earn-f-pill active" data-ef-pay="all">All Payouts</button>'
            '<button type="button" class="hvr-earn-f-pill" data-ef-pay="paypal">PayPal</button>'
            '<button type="button" class="hvr-earn-f-pill" data-ef-pay="crypto">Crypto</button>'
            '<button type="button" class="hvr-earn-f-pill" data-ef-pay="giftcards">Gift Cards</button>'
            '<label class="hvr-earn-f-toggle"><input type="checkbox" id="ef-no-id"> No ID Required</label>'
            '<label class="hvr-earn-f-toggle"><input type="checkbox" id="ef-low-min"> Low $5 Min.</label>'
            "</div>"
            '<div class="hvr-earn-f-meta">'
            f'<span id="ef-count">Showing {active_cnt} of {active_cnt} platforms</span>'
            '<button type="button" class="hvr-earn-f-reset" id="ef-reset">Reset</button>'
            "</div></div>"
        )

    card_chunks: list[str] = []
    for idx, (pdef, url, bonus) in enumerate(active_platforms, start=1):
        name = str(pdef["name"])
        mono = _esc(pdef["monogram"])
        icon_dom = str(pdef.get("icon_domain") or "")
        if icon_dom:
            ico_url = _esc(_favicon_url(icon_dom))
            logo_inner = (
                f'<img src="{ico_url}" alt="{_esc(name)}" loading="lazy" '
                f"onerror=\"this.style.display='none';this.nextElementSibling.style.display='inline';\">"
                f'<span class="hvr-earn-mono" style="display:none">{mono}</span>'
            )
        else:
            logo_inner = f'<span class="hvr-earn-mono">{mono}</span>'

        pills_html = "".join(
            f'<span class="hvr-earn-pill">{_esc(lbl)}</span>'
            for lbl in pdef["pills"]
        )
        steps_html = "".join(
            f'<li><span class="hvr-step-num">{s_idx}</span><span>{_esc(step_txt)}</span></li>'
            for s_idx, step_txt in enumerate(pdef["steps"], start=1)
        )
        cta_btn = _platform_btn({"bonus_label": bonus}, name, resolved_url=url)
        payouts_attr = ",".join(pdef["payout_keys"])
        id_attr = "required" if pdef["id_required"] else "none"
        card_chunks.append(
            f'<div class="hvr-card hvr-earn-card" data-earn-type="{_esc(pdef["type_key"])}" '
            f'data-earn-payouts="{_esc(payouts_attr)}" '
            f'data-earn-min="{_esc(pdef["min_payout"])}" data-earn-id="{id_attr}">'
            f'<div class="hvr-earn-head {pdef["head_cls"]}">'
            '<div class="hvr-earn-head-top">'
            f'<div class="hvr-earn-brand"><span class="hvr-earn-logo-box">{logo_inner}</span>'
            f'<h3 class="hvr-earn-name">{_esc(name)}</h3></div>'
            f'<span class="hvr-earn-pill">{_esc(pdef["type_label"])}</span></div>'
            f'<div class="hvr-earn-pills">{pills_html}</div></div>'
            '<div class="hvr-body">'
            f'<h3 class="hvr-title">{idx}. {_esc(name)} — {pdef["subtitle"]}</h3>'
            f'<p class="hvr-muted" style="margin:6px 0 0">{_esc(pdef["summary"])}</p>'
            f'<ol class="hvr-steps">{steps_html}</ol>'
            f'<div class="hvr-earn-honesty">ℹ <span>{_esc(pdef["honesty_note"])}</span></div>'
            f'<div class="hvr-card-foot"><div class="hvr-card-actions">{cta_btn}</div></div>'
            "</div></div>"
        )

    if card_chunks:
        earn_cards = (
            f"{filter_bar_html}"
            f'<div class="hvr-earn-grid" id="hvr-earn-grid">{"".join(card_chunks)}</div>'
            '<div class="hvr-earn-empty" id="ef-empty" style="display:none">'
            "No platforms match these filters right now. Try resetting filters to see all vetted platforms."
            "</div>"
        )
    else:
        earn_cards = (
            '<div class="hvr-box">'
            "<h3>Reward Platform Links Configure Automatically</h3>"
            "<p class='hvr-muted' style='margin:0;line-height:1.6'>"
            "Platform cards appear here automatically whenever referral links are configured in deployment secrets. "
            "Use the honest earnings calculator, starter checklist, and skip list below anytime."
            "</p></div>"
        )

    tools_html = (
        '<div class="hvr-box">'
        "<h3>Honest Earnings Calculator (Zero Hype)</h3>"
        '<div class="hvr-ec-bar">'
        '<select id="ec-reg" class="hvr-select hvr-ec-select" aria-label="Country or Region">'
        '<option value="1.00">🇺🇸 United States</option>'
        '<option value="0.90">🇨🇦 Canada</option>'
        '<option value="0.88">🇬🇧 United Kingdom</option>'
        '<option value="0.78">🇩🇪 Germany</option>'
        '<option value="0.74">🇫🇷 France</option>'
        '<option value="0.76">🇳🇱 Netherlands</option>'
        '<option value="0.78">🇸🇪 Sweden</option>'
        '<option value="0.80">🇳🇴 Norway</option>'
        '<option value="0.78">🇩🇰 Denmark</option>'
        '<option value="0.82">🇨🇭 Switzerland</option>'
        '<option value="0.82">🇦🇺 Australia</option>'
        '<option value="0.76">🇳🇿 New Zealand</option>'
        '<option value="0.68">🇯🇵 Japan</option>'
        '<option value="0.64">🇰🇷 South Korea</option>'
        '<option value="0.70">🇸🇬 Singapore</option>'
        '<option value="0.62">🇦🇪 United Arab Emirates</option>'
        '<option value="0.55">🇸🇦 Saudi Arabia</option>'
        '<option value="0.38">🇧🇷 Brazil</option>'
        '<option value="0.40">🇲🇽 Mexico</option>'
        '<option value="0.28">🇮🇳 India</option>'
        '<option value="0.42">🌍 Other Regions / Global</option>'
        "</select>"
        '<select id="ec-min" class="hvr-select hvr-ec-select" aria-label="Daily Time">'
        '<option value="15">15 min / day</option>'
        '<option value="30" selected>30 min / day</option>'
        '<option value="60">60 min / day</option>'
        '<option value="90">90 min / day (1.5 hrs)</option>'
        '<option value="120">120 min / day (2 hrs)</option>'
        "</select>"
        "</div>"
        '<p class="hvr-ec-result">Realistic Monthly Estimate: <strong id="ec-out" style="color:var(--hvr-price-free);font-size:1.15rem">$35 - $72 / month</strong> '
        '<span class="hvr-muted">(estimate only — varies by active offers and country; never guaranteed)</span></p>'
        "</div>"
        '<div class="hvr-box">'
        "<h3>Interactive Starter Checklist (Saved in Browser)</h3>"
        '<div style="display:flex;flex-direction:column;gap:8px;font-size:.9rem">'
        '<label><input type="checkbox" class="hvr-chk" data-k="c1"> 1. Create a free account with one email (no VPN).</label>'
        '<label><input type="checkbox" class="hvr-chk" data-k="c2"> 2. Complete one fast 5-minute app or survey task first.</label>'
        '<label><input type="checkbox" class="hvr-chk" data-k="c3"> 3. Test a small $5 withdrawal early to confirm payout speed.</label>'
        '<label><input type="checkbox" class="hvr-chk" data-k="c4"> 4. Skip impossible mobile game levels listed below.</label>'
        "</div></div>"
        '<div class="hvr-skip-box">'
        "<h3>⚠ The Skip List (Tasks We Advise Avoiding)</h3>"
        '<ul class="hvr-skip-list">'
        "<li><strong>Impossible City-Builder Milestones:</strong> Offers asking for Level 30+ in 14 days usually require paid in-app purchases.</li>"
        "<li><strong>Hidden Auto-Renewal Trials:</strong> Skip any offer requesting a credit card unless you know the exact cancel steps.</li>"
        "<li><strong>VPN Usage:</strong> Never use a VPN on reward apps; platforms automatically ban masked IP addresses.</li>"
        "</ul></div>"
    )

    body = "\n".join(
        [
            _front_matter(
                "Easy Tasks & Honest Guides",
                "Verified reward platforms, realistic earnings calculator, "
                "step-by-step checklists, and tasks to skip.",
                updated,
                sitemap_priority=0.80,
                sitemap_changefreq="weekly",
            ),
            head_tag,
            banner,
            earn_cards,
            tools_html,
            _footer_html(human_time),
            script_tag,
        ]
    )
    earn_dir = content_dir / "earn"
    earn_dir.mkdir(parents=True, exist_ok=True)
    (earn_dir / "_index.md").write_text(body, encoding="utf-8")


def _write_transparency_page(
    content_dir: Path,
    updated: str,
    human_time: str,
    head_tag: str,
    script_tag: str,
) -> None:
    banner = _section_banner(
        "trust",
        "Trust Policy",
        "Trust Policy & How We Make Money",
        "Our anti-scam verification standards, strict ethical filter, and full affiliate disclosure—with zero hidden tricks.",
        "100% Transparent",
        ["No Pay-to-Rank", "6h Auto-Purge", "Zero Pop-Ups"],
    )
    main_html = (
        '<div class="hvr-trust-hero">'
        "<h2>How HonestValueRadar Makes Money</h2>"
        "<p>HonestValueRadar is <strong>100% free to use</strong> with no accounts required. "
        "When you click a verified deal, coupon, or partner platform link, we may earn a small "
        "referral commission at <strong>zero extra cost to you</strong>.</p>"
        "</div>"
        '<div class="hvr-sec-head"><h2>Our 4 Non-Negotiable Rules</h2></div>'
        '<div class="hvr-rules-grid">'
        '<div class="hvr-rule-card"><span class="hvr-rule-num">01</span>'
        "<h3>No Pay-to-Rank</h3>"
        "<p>Stores cannot pay to boost fake discounts, hide better alternatives, or push expired promo codes to the top.</p></div>"
        '<div class="hvr-rule-card"><span class="hvr-rule-num">02</span>'
        "<h3>Automated 6-Hour Purge</h3>"
        "<p>Expired coupons and ended giveaways are automatically detected and removed every 6 hours to keep the feed clean.</p></div>"
        '<div class="hvr-rule-card"><span class="hvr-rule-num">03</span>'
        "<h3>Historical Price Tracking</h3>"
        "<p>We compare current sale prices against historical records so you can separate genuine drops from inflated anchor prices.</p></div>"
        '<div class="hvr-rule-card"><span class="hvr-rule-num">04</span>'
        "<h3>Zero Pop-Ups &amp; Ethical Filter</h3>"
        "<p>We strictly block gambling, alcohol, adult content, credit-card traps, and intrusive pop-up ads across the entire site.</p></div>"
        "</div>"
    )
    body = "\n".join(
        [
            _front_matter(
                "Trust Policy & How We Make Money",
                "Our anti-scam verification standards, strict ethical filter, "
                "and affiliate disclosure.",
                updated,
            ),
            head_tag,
            banner,
            main_html,
            _footer_html(human_time),
            script_tag,
        ]
    )
    t_dir = content_dir / "transparency"
    t_dir.mkdir(parents=True, exist_ok=True)
    (t_dir / "_index.md").write_text(body, encoding="utf-8")


def _write_offer_pages(
    content_dir: Path,
    slugs: list[tuple[dict[str, Any], str]],
    coupon_pairs: list[tuple[dict[str, Any], str]],
    ai_saas_pairs: list[tuple[dict[str, Any], str]],
    deal_pairs: list[tuple[dict[str, Any], str]],
    course_pairs: list[tuple[dict[str, Any], str]],
    brand_covers: dict[str, str],
    updated: str,
    human_time: str,
    head_tag: str,
    script_tag: str,
    freebie_pairs: list[tuple[dict[str, Any], str]] | None = None,
    software_pairs: list[tuple[dict[str, Any], str]] | None = None,
) -> None:
    offers_dir = content_dir / "offers"
    offers_dir.mkdir(parents=True, exist_ok=True)
    for old_file in offers_dir.glob("*.md"):
        old_file.unlink()

    (offers_dir / "_index.md").write_text(
        "\n".join(
            [
                _front_matter(
                    "All Verified Offers",
                    "Complete index of verified freebies, courses, software, deals, and coupons.",
                    updated,
                ),
                head_tag,
                script_tag,
            ]
        ),
        encoding="utf-8",
    )

    coupons_by_store: dict[str, list[tuple[dict[str, Any], str]]] = {}
    for c_it, c_sl in coupon_pairs:
        st_key = _normalize_store(c_it.get("store", "")).lower()
        coupons_by_store.setdefault(st_key, []).append((c_it, c_sl))
    valid_store_slugs = set(CORE_STORE_PROFILES.keys()) | {
        _brand_slug(_normalize_store(c_it.get("store", "")))
        for c_it, _ in coupon_pairs
        if c_it.get("store")
    }

    cat_nav_map = {
        "coupon": ("Global Coupons", "/coupons/"),
        "software": ("AI & SaaS Deals", "/ai-saas/"),
        "course": ("Free Courses", "/courses/"),
        "freebie": ("100% Free Games", "/freebies/"),
        "deal": ("Price Drops", "/deals/"),
    }

    disclosure_html = (
        '<div class="hvr-disclosure">'
        "<span><strong>Disclosure:</strong> HonestValueRadar is 100% free to use. "
        "We may earn a referral commission when you purchase through verified offer links, "
        'at no extra cost to you. <a href="/transparency/">Trust Policy</a></span>'
        "</div>"
    )

    for item, slug in slugs:
        raw_store = str(item.get("store", "Official Store"))
        cat = item["category"]
        store = _normalize_store(raw_store)
        orig = float(item.get("original_price", 0.0))
        sale = float(item.get("sale_price", 0.0))
        disc = int(item.get("discount_percent", 0))
        low_txt = "Yes ✓" if item.get("is_historical_low") else "Standard Drop"
        desc = item.get("description") or f"Verified offer on {store}."
        code = str(item.get("coupon_code", "")).strip()
        has_code = _is_real_code(code)
        img_raw = str(item.get("image", "")).strip()
        img = _upgrade_image_url(img_raw)
        human_checked = _format_human_time(item["verified_at"])
        topic = str(item.get("topic") or "").strip()
        extra_meta = str(item.get("extra_meta") or "").strip()
        rating_txt = _format_rating_label(item, full_stars=True)
        expiry_txt = _format_expiry_label(item.get("end_date"))
        title = (
            _clean_coupon_title(item["title"], code, store, disc)
            if cat == "coupon"
            else item["title"]
        )
        has_store_hub = _brand_slug(store) in valid_store_slugs
        store_hub = _store_hub_url(store) if has_store_hub else ""

        if cat == "coupon" and _is_ai_saas_coupon(item):
            sec_name, sec_url = "AI & SaaS Deals", "/ai-saas/"
        else:
            sec_name, sec_url = cat_nav_map.get(cat, ("All Offers", "/"))

        offer_mode = (
            "ai_saas"
            if (cat == "coupon" and _is_ai_saas_coupon(item))
            else {
                "coupon": "coupons",
                "software": "ai_saas",
                "deal": "deals",
                "course": "courses",
                "freebie": "freebies",
            }.get(cat, "")
        )
        crumb_store = (
            f'<a href="{_esc(store_hub)}">{_esc(store)}</a>'
            if has_store_hub
            else f"<span>{_esc(store)}</span>"
        )
        crumb_html = (
            f"{_inner_cat_strip_html(offer_mode)}"
            '<nav class="hvr-offer-crumb" aria-label="Breadcrumb">'
            '<a href="/">Home</a> › '
            f'<a href="{sec_url}">{_esc(sec_name)}</a> › '
            f"{crumb_store}"
            "</nav>"
        )

        brand_cover = (
            brand_covers.get(store.lower(), "")
            if (cat == "coupon" and _is_ai_saas_coupon(item))
            else ""
        )
        hero_html = ""
        if brand_cover:
            hero_html = (
                '<div class="hvr-hero-offer">'
                f'<img class="hvr-hero-img" src="{_esc(brand_cover)}" '
                f'alt="{_esc(store)}" loading="lazy" '
                "onerror=\"this.parentElement.style.display='none';\">"
                "</div>"
            )
        elif img.startswith(("https://", "http://")):
            if cat == "coupon":
                hero_html = (
                    '<div class="hvr-hero-offer hvr-hero-coupon-banner">'
                    f'<img src="{_esc(img)}" alt="{_esc(store)}" loading="lazy" '
                    "onerror=\"this.parentElement.style.display='none';\">"
                    "</div>"
                )
            else:
                fb_attr = f' data-fb="{_esc(img_raw)}"' if img != img_raw else ""
                err_js = (
                    "if(this.dataset.fb){var f=this.dataset.fb;delete this.dataset.fb;this.src=f;}"
                    "else{this.parentElement.style.display='none';}"
                )
                hero_html = (
                    '<div class="hvr-hero-offer">'
                    f'<img class="hvr-hero-img" src="{_esc(img)}"{fb_attr} '
                    f'alt="{_esc(title)}" loading="lazy" onerror="{err_js}">'
                    "</div>"
                )

        bm_btn = (
            f'<button class="hvr-btn-sq" type="button" data-bm-slug="{_esc(slug)}" '
            f'data-bm-title="{_esc(title)}" data-bm-store="{_esc(store)}" '
            'title="Save offer">♡</button>'
        )
        share_btn = (
            f'<button class="hvr-btn-sq" type="button" '
            f'data-share-url="/offers/{_esc(slug)}/" data-share-title="{_esc(title)}" '
            'title="Share offer">↗</button>'
        )

        if has_code:
            action_bar = (
                '<div class="hvr-bar">'
                f'<button class="hvr-reveal-btn" type="button" '
                f'{_reveal_attrs(item, slug, store, title)}>'
                '<span class="hvr-reveal-label">Show Code</span>'
                f'<span class="hvr-reveal-peek">{_esc(_mask_code(code))}</span>'
                "</button>"
                + _outbound_btn_html(item, slug, f"Open {_esc(store)}", css_cls="hvr-btn hvr-btn-alt")
                + f"{bm_btn}{share_btn}</div>"
            )
        else:
            if cat == "course":
                cta_txt = f"Enroll Free Course on {_esc(store)} →"
            elif cat == "software":
                cta_txt = f"Claim Free Software License ({_esc(store)}) →"
            else:
                cta_txt = f"Claim Verified Offer on {_esc(store)} →"
            action_bar = (
                '<div class="hvr-bar">'
                + _outbound_btn_html(item, slug, cta_txt, css_cls="hvr-btn hvr-btn-green")
                + f"{bm_btn}{share_btn}</div>"
            )

        store_label_html = (
            f'<a href="{_esc(store_hub)}" style="color:var(--primary)"><strong>{_esc(store)}</strong></a>'
            if has_store_hub
            else f"<strong>{_esc(store)}</strong>"
        )
        store_cell = (
            f'<span style="display:inline-flex;align-items:center;gap:8px">'
            f'{_mini_logo_html(_brand_domain(raw_store), store)}'
            f"{store_label_html}</span>"
        )
        spec_rows = [f"<tr><th>Platform / Store</th><td>{store_cell}</td></tr>"]
        if cat == "deal":
            spec_rows.append("<tr><th>Device</th><td>PC (Official Store Key)</td></tr>")
        if topic:
            spec_rows.append(
                f'<tr><th>Category</th><td><span class="hvr-topic-pill">{_esc(topic)}</span></td></tr>'
            )
        if rating_txt:
            spec_rows.append(
                f'<tr><th>User Rating</th><td><span class="hvr-rating-pill">{_esc(rating_txt)} / 5.0</span></td></tr>'
            )
        if expiry_txt:
            spec_rows.append(
                f'<tr><th>Expiration</th><td><span class="hvr-exp-pill">{_esc(expiry_txt)}</span></td></tr>'
            )
        if extra_meta:
            spec_rows.append(f"<tr><th>Highlights</th><td>{_esc(extra_meta)}</td></tr>")
        if orig > 0:
            spec_rows.append(
                f'<tr><th>Original Price</th><td><span class="hvr-price-was">${orig:.2f} USD</span></td></tr>'
            )
            is_free_cat = cat in {"freebie", "course", "software"}
            p_cls = "hvr-price-free" if is_free_cat else "hvr-price-deal"
            p_txt = "$0.00 FREE" if is_free_cat else f"${sale:.2f} USD"
            spec_rows.append(
                f'<tr><th>Current Price</th><td><span class="{p_cls}">{p_txt}</span></td></tr>'
            )
        elif cat in {"freebie", "course", "software"}:
            spec_rows.append(
                '<tr><th>Current Price</th><td><span class="hvr-price-free">$0.00 FREE</span></td></tr>'
            )
        disc_disp = _discount_display(item)
        if disc > 0 or item.get("discount_label"):
            spec_rows.append(
                f'<tr><th>Discount</th><td><span class="hvr-save-tag">{_esc(disc_disp)}</span></td></tr>'
            )
        if cat == "deal":
            spec_rows.append(f"<tr><th>Historical Low</th><td>{low_txt}</td></tr>")
        spec_rows.append(f"<tr><th>Last Checked</th><td>{_esc(human_checked)}</td></tr>")
        if has_code:
            spec_rows.append(
                "<tr><th>Promo Code</th><td>Verified — click <strong>Show Code</strong> above</td></tr>"
            )

        is_free_offer = cat in {"course", "freebie", "software"}

        # Related 1: More verified coupons from the same store (paid/coupon pages only)
        same_store_coupons = (
            [
                (c_it, c_sl)
                for c_it, c_sl in coupons_by_store.get(store.lower(), [])
                if c_sl != slug
            ][:4]
            if not is_free_offer
            else []
        )
        same_store_html = ""
        if same_store_coupons:
            c_rows = [
                _coupon_row_html(c_it, c_sl, idx)
                for idx, (c_it, c_sl) in enumerate(same_store_coupons)
            ]
            same_store_html = (
                '<section class="hvr-home-sec">'
                '<div class="hvr-sec-head">'
                f"<h2>More Verified {_esc(store)} Coupons</h2>"
                f'<a class="hvr-sec-link" href="{_esc(store_hub or sec_url)}">All {_esc(store)} Codes →</a>'
                "</div>"
                f'<div class="hvr-coupon-list">{"".join(c_rows)}</div>'
                "</section>"
            )

        # Related 2: Recommended items strictly matching visitor intent (free-only on free pages)
        rec_cards: list[str] = []
        if cat == "course":
            same_topic_courses = [
                (it, sl)
                for it, sl in course_pairs
                if sl != slug and str(it.get("topic") or "").lower() == topic.lower()
            ]
            other_courses = [
                (it, sl)
                for it, sl in course_pairs
                if sl != slug and (it, sl) not in same_topic_courses
            ]
            rec_pool = (same_topic_courses + other_courses)[:4]
            rec_cards = [_course_card_html(it, sl, i) for i, (it, sl) in enumerate(rec_pool)]
            rec_title = (
                f"More 100% Free {topic} Courses" if topic else "More 100% Free Courses"
            )
            rec_href = "/courses/"
        elif cat == "freebie":
            rec_pool = [(it, sl) for it, sl in (freebie_pairs or []) if sl != slug][:4]
            rec_cards = [_card_html(it, sl, i) for i, (it, sl) in enumerate(rec_pool)]
            rec_title, rec_href = "More 100% Free Games & Giveaways", "/freebies/"
        elif cat == "software":
            sw_pool = [
                (it, sl)
                for it, sl in (software_pairs if software_pairs is not None else [p for p in ai_saas_pairs if p[0].get("category") == "software"])
                if sl != slug
            ][:4]
            if sw_pool:
                rec_cards = [
                    _saas_card_html(it, sl, i, brand_covers=brand_covers)
                    for i, (it, sl) in enumerate(sw_pool)
                ]
                rec_title, rec_href = "More 100% Free Software Licenses", "/freebies/"
            else:
                fb_pool = [(it, sl) for it, sl in (freebie_pairs or []) if sl != slug][:4]
                rec_cards = [_card_html(it, sl, i) for i, (it, sl) in enumerate(fb_pool)]
                rec_title, rec_href = "More 100% Free Games & Giveaways", "/freebies/"
        elif cat == "deal":
            rec_pool = [(it, sl) for it, sl in deal_pairs if sl != slug][:4]
            rec_cards = [_card_html(it, sl, i) for i, (it, sl) in enumerate(rec_pool)]
            rec_title, rec_href = "Recommended Price Drops", "/deals/"
        else:
            rec_pool = [(it, sl) for it, sl in ai_saas_pairs if sl != slug][:4]
            rec_cards = [
                _saas_card_html(it, sl, i, brand_covers=brand_covers)
                for i, (it, sl) in enumerate(rec_pool)
            ]
            rec_title, rec_href = "Recommended AI & Software Deals", "/ai-saas/"

        # Monetization bridge: paid price-drop pages ONLY (never mixed onto free course/freebie/software pages)
        monetize_html = ""
        if cat == "deal":
            mon_pool = [
                (it, sl)
                for it, sl in ai_saas_pairs
                if it.get("category") == "coupon" and sl != slug
            ][:4]
            if not mon_pool:
                mon_pool = [(it, sl) for it, sl in ai_saas_pairs if sl != slug][:4]
            if mon_pool:
                mon_alts = _mark_duplicate_visuals(mon_pool, brand_covers=brand_covers)
                mon_cards = [
                    _saas_card_html(
                        it, sl, i, brand_covers=brand_covers, alt_visual=mon_alts[i]
                    )
                    for i, (it, sl) in enumerate(mon_pool)
                ]
                monetize_html = (
                    '<section class="hvr-home-sec">'
                    '<div class="hvr-sec-head">'
                    "<h2>Verified VPN, AI & Software Deals</h2>"
                    '<a class="hvr-sec-link" href="/ai-saas/">All AI &amp; SaaS Deals →</a>'
                    "</div>"
                    f'<div class="hvr-grid">{"".join(mon_cards)}</div>'
                    "</section>"
                )

        rec_html = ""
        if rec_cards:
            rec_html = (
                '<section class="hvr-home-sec">'
                '<div class="hvr-sec-head">'
                f"<h2>{rec_title}</h2>"
                f'<a class="hvr-sec-link" href="{rec_href}">Explore More →</a>'
                "</div>"
                f'<div class="hvr-grid">{"".join(rec_cards)}</div>'
                "</section>"
            )
        if monetize_html:
            rec_html = f"{monetize_html}{rec_html}"

        subtle_ai_link = (
            '<p class="hvr-subtle-crosslink" style="margin:20px 0 0;font-size:.86rem;'
            'color:var(--hvr-muted);text-align:center">'
            'Looking for paid software discounts? Browse '
            '<a href="/ai-saas/" style="color:var(--hvr-muted);text-decoration:underline">'
            "AI &amp; SaaS Deals</a>.</p>"
            if is_free_offer
            else ""
        )

        og_img = (
            brand_cover
            if brand_cover
            else (
                img
                if img.startswith(("https://", "http://"))
                and not img.lower().split("?", 1)[0].endswith(".svg")
                else ""
            )
        )

        page_parts = [
            _front_matter(
                f"{title} ({store})",
                _offer_meta_description(item, store, human_checked),
                item["verified_at"],
                image_url=og_img,
                noindex=True,
            ),
            head_tag,
            _offer_json_ld(item, slug, sec_name, sec_url),
            crumb_html,
            disclosure_html,
            hero_html,
            action_bar,
            f'<table class="hvr-spec-table"><tbody>{"".join(spec_rows)}</tbody></table>',
            f'<div class="hvr-box"><h3>Offer Details</h3><p style="margin:0;line-height:1.6">{_esc(desc)}</p></div>',
            _tg_callout_html(
                "offer_page",
                f"Want instant {store} & daily deal alerts?",
                "Join @HonestValueRadarDeals on Telegram — fresh verified codes posted automatically.",
            ),
            '<div class="hvr-box"><h3>Quick FAQ</h3>'
            f'<p style="margin:0;line-height:1.6"><strong>Is this {_esc(store)} offer active?</strong> '
            f"Yes, checked automatically on <code>{_esc(human_checked)}</code> and removed automatically once it expires.</p></div>",
            _compare_callout_html(_brand_slug(store)) if not is_free_offer else "",
            same_store_html,
            rec_html,
        ]
        if subtle_ai_link:
            page_parts.append(subtle_ai_link)
        page_parts.extend([_footer_html(human_time), script_tag])
        page = "\n".join(page_parts)
        (offers_dir / f"{slug}.md").write_text(page, encoding="utf-8")


def _compare_callout_html(bslug: str) -> str:
    """Render a high-contrast callout linking a store/offer to its matching /compare/ guides."""
    cmp_slugs = STORE_TO_COMPARISONS.get(bslug, [])
    if not cmp_slugs:
        return ""
    primary_slug = cmp_slugs[0]
    primary_cfg = COMPARISON_HUBS.get(primary_slug)
    if not primary_cfg:
        return ""
    buttons = "".join(
        f'<a class="hvr-btn-compare" href="/compare/{cs}/">⚖ {_esc(COMPARISON_HUBS[cs]["short_title"])} →</a>'
        for cs in cmp_slugs[:2]
        if cs in COMPARISON_HUBS
    )
    return (
        '<div class="hvr-cmp-callout">'
        '<div class="hvr-cmp-callout-txt">'
        f'<strong>Comparing alternatives?</strong><br>'
        f'See our honest side-by-side breakdown for {_esc(primary_cfg["short_title"])} with live verified promo codes.'
        "</div>"
        f'<div style="display:flex;flex-wrap:wrap;gap:8px">{buttons}</div>'
        "</div>"
    )


def _write_store_hubs(
    content_dir: Path,
    slugs: list[tuple[dict[str, Any], str]],
    updated: str,
    human_time: str,
    head_tag: str,
    script_tag: str,
) -> None:
    """Generate permanent Evergreen Store Hub pages that are never deleted."""
    stores_dir = content_dir / "stores"
    stores_dir.mkdir(parents=True, exist_ok=True)

    # Group active coupon offers by canonical brand slug
    offers_by_brand: dict[str, list[tuple[dict[str, Any], str]]] = {}
    brand_display: dict[str, str] = {}
    for it, sl in slugs:
        if it.get("category") != "coupon":
            continue
        store_norm = _normalize_store(it.get("store", ""))
        bslug = _brand_slug(store_norm)
        offers_by_brand.setdefault(bslug, []).append((it, sl))
        brand_display.setdefault(bslug, store_norm)

    # Union of permanent CORE_STORE_PROFILES + all currently active coupon brands
    all_bslugs = sorted(set(CORE_STORE_PROFILES.keys()) | set(offers_by_brand.keys()))
    all_bslugs.sort(key=lambda b: (-len(offers_by_brand.get(b, [])), b))

    directory_cards: list[str] = []
    for bslug in all_bslugs:
        profile = CORE_STORE_PROFILES.get(bslug, {})
        store_name = str(profile.get("name") or brand_display.get(bslug) or bslug.title())
        domain = str(profile.get("domain") or _brand_domain(store_name))
        category = str(profile.get("category") or "Verified Store")
        active = offers_by_brand.get(bslug, [])
        active.sort(
            key=lambda p: (
                0 if _is_real_code(p[0].get("coupon_code", "")) else 1,
                -int(p[0].get("discount_percent", 0)),
            )
        )
        intro = str(
            profile.get("intro")
            or f"Verified promo codes and official automatic discounts for {store_name}. Checked every 6 hours with expired deals removed automatically."
        )
        steps: list[str] = list(
            profile.get("steps")
            or [
                f"Select the best verified {store_name} offer above.",
                "Click Show Code to copy the code and review any eligibility terms.",
                f"Open {store_name} in your web browser (recommended over mobile apps for tracking).",
                "Paste the code at checkout and verify the reduced total before paying.",
            ]
        )
        faqs: list[tuple[str, str]] = list(
            profile.get("faq")
            or [
                (
                    f"How often are {store_name} promo codes checked?",
                    "Automatically every 6 hours. Expired codes are purged and new offers appear here and on our Telegram channel.",
                ),
                (
                    f"What if a {store_name} code does not apply?",
                    "Check minimum spend requirements, new-user eligibility, and make sure you are checking out in your web browser.",
                ),
            ]
        )

        # Build JSON-LD BreadcrumbList + FAQPage (NO fake $0.00 Offer prices)
        store_url = f"{SITE_BASE_URL}/stores/{bslug}/"
        schemas = [
            {
                "@context": "https://schema.org",
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "Home", "item": f"{SITE_BASE_URL}/"},
                    {"@type": "ListItem", "position": 2, "name": "Stores", "item": f"{SITE_BASE_URL}/stores/"},
                    {"@type": "ListItem", "position": 3, "name": store_name, "item": store_url},
                ],
            },
            {
                "@context": "https://schema.org",
                "@type": "FAQPage",
                "mainEntity": [
                    {
                        "@type": "Question",
                        "name": q,
                        "acceptedAnswer": {"@type": "Answer", "text": a},
                    }
                    for q, a in faqs
                ],
            },
        ]
        ld_html = "".join(
            f'<script type="application/ld+json">{json.dumps(sc, ensure_ascii=False)}</script>'
            for sc in schemas
        )

        code_cnt = sum(1 for it, _ in active if _is_real_code(it.get("coupon_code", "")))
        banner = _section_banner(
            "coupons",
            store_name,
            f"{store_name} Promo Codes & Verified Deals",
            intro,
            f"{len(active)} Active Offers" if active else "Monitored Every 6h",
            [
                f"{code_cnt} Promo Codes" if code_cnt else "Auto-Applied Deals",
                category,
                "Permanent Verified Hub",
            ],
            nav_mode="stores",
        )

        if active:
            rows_html = (
                '<div class="hvr-sec-head"><h2>Active '
                f"{_esc(store_name)} Offers ({len(active)})</h2>"
                '<a class="hvr-sec-link" href="/coupons/">All Coupons →</a></div>'
                '<div class="hvr-coupon-list">'
                + "".join(_coupon_row_html(it, sl, i) for i, (it, sl) in enumerate(active))
                + "</div>"
            )
        else:
            rows_html = (
                '<div class="hvr-box">'
                f"<h3>No Active {_esc(store_name)} Codes Right Now</h3>"
                f"<p style='margin:0;line-height:1.6'>We check {_esc(store_name)} feeds automatically every 6 hours. "
                "Expired codes are hidden immediately so you never waste time testing dead coupons.</p>"
                "</div>"
            )

        steps_html = (
            '<div class="hvr-box">'
            f"<h3>How to Apply a {_esc(store_name)} Promo Code</h3>"
            '<ol class="hvr-steps">'
            + "".join(
                f'<li><span class="hvr-step-num">{i + 1}</span><span>{_esc(s)}</span></li>'
                for i, s in enumerate(steps)
            )
            + "</ol></div>"
        )

        faq_html = (
            '<div class="hvr-box">'
            f"<h3>{_esc(store_name)} Promo Code FAQ</h3>"
            '<div class="hvr-faq-list">'
            + "".join(
                f'<details class="hvr-faq-item"><summary>{_esc(q)}</summary><p>{_esc(a)}</p></details>'
                for q, a in faqs
            )
            + "</div></div>"
        )

        related = [b for b in all_bslugs if b != bslug][:6]
        rel_cards = []
        for rb in related:
            rp = CORE_STORE_PROFILES.get(rb, {})
            rname = str(rp.get("name") or brand_display.get(rb) or rb.title())
            rdom = str(rp.get("domain") or _brand_domain(rname))
            rcnt = len(offers_by_brand.get(rb, []))
            rbadge = f"{rcnt} active" if rcnt else "Monitored"
            rpill_cls = "hvr-verified-pill" if rcnt else "hvr-verified-pill hvr-pill-monitored"
            rel_cards.append(
                f'<a class="hvr-store-card" href="/stores/{rb}/">'
                '<div class="hvr-store-card-top">'
                f'<span class="hvr-store-card-brand">{_mini_logo_html(rdom, rname)}'
                f'<span class="hvr-store-card-brand-txt">{_esc(rname)}</span></span>'
                f'<span class="{rpill_cls}">{rbadge}</span></div>'
                f'<p class="hvr-store-card-desc">Verified {_esc(rname)} promo codes &amp; deals.</p></a>'
            )
        rel_html = (
            '<section class="hvr-home-sec">'
            '<div class="hvr-sec-head"><h2>More Verified Store Hubs</h2>'
            '<a class="hvr-sec-link" href="/stores/">All Stores →</a></div>'
            f'<div class="hvr-store-hub-grid">{"".join(rel_cards)}</div></section>'
        )

        # Keep store hub date aligned with its latest active offer (or updated)
        hub_date = max((str(it.get("verified_at") or updated) for it, _ in active), default=updated)
        hub_month = _month_year(hub_date)
        hub_max_disc = max((int(it.get("discount_percent", 0) or 0) for it, _ in active), default=0)
        disc_title_part = f" — Up to {hub_max_disc}% Off" if hub_max_disc > 0 else ""
        disc_desc_part = f", up to {hub_max_disc}% off" if hub_max_disc > 0 else ""
        meta_desc = (
            f"Verified {store_name} promo codes ({len(active)} active offers{disc_desc_part}), "
            f"step-by-step redemption guide, and FAQ. Updated {hub_month} — checked every 6 hours."
        )
        store_dir = stores_dir / bslug
        store_dir.mkdir(parents=True, exist_ok=True)
        store_page = "\n".join(
            [
                _front_matter(
                    f"{store_name} Promo Codes & Coupons{disc_title_part} (Updated {hub_month})",
                    meta_desc,
                    hub_date,
                    sitemap_priority=0.9 if active else 0.8,
                    sitemap_changefreq="daily",
                ),
                head_tag,
                ld_html,
                banner,
                rows_html,
                _compare_callout_html(bslug),
                _tg_callout_html(
                    f"store_{bslug}",
                    f"Never miss a new {store_name} coupon",
                    f"Join @HonestValueRadarDeals on Telegram for instant {store_name} code drops.",
                ),
                steps_html,
                faq_html,
                rel_html,
                _footer_html(human_time),
                script_tag,
            ]
        )
        (store_dir / "_index.md").write_text(store_page, encoding="utf-8")

        cnt_badge = f"{len(active)} active" if active else "Monitored"
        pill_cls = "hvr-verified-pill" if active else "hvr-verified-pill hvr-pill-monitored"
        directory_cards.append(
            f'<a class="hvr-store-card" href="/stores/{bslug}/">'
            '<div class="hvr-store-card-top">'
            f'<span class="hvr-store-card-brand">{_mini_logo_html(domain, store_name)}'
            f'<span class="hvr-store-card-brand-txt">{_esc(store_name)}</span></span>'
            f'<span class="{pill_cls}">{cnt_badge}</span></div>'
            f'<p class="hvr-store-card-desc">{_esc(intro[:110])}...</p>'
            f'<span class="hvr-cat-go">View {_esc(store_name)} Codes →</span></a>'
        )

    dir_month = _month_year(updated)
    dir_banner = _section_banner(
        "coupons",
        "All Stores",
        "Verified Store Hubs & Promo Codes",
        "Permanent coupon hubs for top AI tools, VPNs, hosting providers, and global stores — updated automatically every 6 hours with zero dead links.",
        f"{len(all_bslugs)} Store Hubs",
        ["Evergreen URLs", "6h Auto-Verification", "How-To Guides & FAQ"],
        nav_mode="stores",
    )
    dir_page = "\n".join(
        [
            _front_matter(
                f"All Verified Store Hubs — Promo Codes & Deals (Updated {dir_month})",
                f"Browse permanent coupon hubs for InVideo, CapCut, AliExpress, Redmagic, HyperHost, TurboVPN, and more. Updated {dir_month}.",
                updated,
                sitemap_priority=0.9,
                sitemap_changefreq="daily",
            ),
            head_tag,
            dir_banner,
            f'<div class="hvr-store-hub-grid">{"".join(directory_cards)}</div>',
            _tg_callout_html(
                "stores_directory",
                "Want real-time coupon alerts across every store?",
                "Follow @HonestValueRadarDeals on Telegram for verified daily drops.",
            ),
            _footer_html(human_time),
            script_tag,
        ]
    )
    (stores_dir / "_index.md").write_text(dir_page, encoding="utf-8")


def _write_compare_hubs(
    content_dir: Path,
    slugs: list[tuple[dict[str, Any], str]],
    updated: str,
    human_time: str,
    head_tag: str,
    script_tag: str,
) -> None:
    """Generate evergreen SEO comparison hubs under /compare/ with live masked promo codes."""
    compare_dir = content_dir / "compare"
    compare_dir.mkdir(parents=True, exist_ok=True)

    # Group active coupon/saas offers by normalized brand slug
    offers_by_brand: dict[str, list[tuple[dict[str, Any], str]]] = {}
    for it, sl in slugs:
        if it.get("category") not in {"coupon", "software"}:
            continue
        bslug = _brand_slug(_normalize_store(it.get("store", "")))
        offers_by_brand.setdefault(bslug, []).append((it, sl))
    for b_offers in offers_by_brand.values():
        b_offers.sort(
            key=lambda p: (
                0 if _is_real_code(p[0].get("coupon_code", "")) else 1,
                -int(p[0].get("discount_percent", 0)),
            )
        )

    hub_cards: list[str] = []
    for cmp_slug, cfg in COMPARISON_HUBS.items():
        brands: list[str] = list(cfg.get("brands", []))
        short_title = str(cfg.get("short_title") or cmp_slug.replace("-", " ").title())
        full_title = str(cfg.get("title") or short_title)
        tag = str(cfg.get("tag") or "Comparison")
        subtitle = str(cfg.get("subtitle") or "")
        meta_desc = str(cfg.get("meta_desc") or subtitle)
        verdicts: list[dict[str, Any]] = list(cfg.get("verdicts", []))
        rows: list[tuple[str, ...]] = list(cfg.get("rows", []))
        faqs: list[tuple[str, str]] = list(cfg.get("faq", []))

        live_offers: list[tuple[dict[str, Any], str]] = []
        seen_offer_slugs: set[str] = set()
        for b in brands:
            for it, sl in offers_by_brand.get(b, []):
                if sl not in seen_offer_slugs:
                    seen_offer_slugs.add(sl)
                    live_offers.append((it, sl))
        live_offers.sort(
            key=lambda p: (
                0 if _is_real_code(p[0].get("coupon_code", "")) else 1,
                -int(p[0].get("discount_percent", 0)),
            )
        )

        # BreadcrumbList + FAQPage JSON-LD (zero raw affiliate links, zero fake $0.00 Offer price)
        page_url = f"{SITE_BASE_URL}/compare/{cmp_slug}/"
        schemas: list[dict[str, Any]] = [
            {
                "@context": "https://schema.org",
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "Home", "item": f"{SITE_BASE_URL}/"},
                    {"@type": "ListItem", "position": 2, "name": "Compare", "item": f"{SITE_BASE_URL}/compare/"},
                    {"@type": "ListItem", "position": 3, "name": short_title, "item": page_url},
                ],
            }
        ]
        if faqs:
            schemas.append(
                {
                    "@context": "https://schema.org",
                    "@type": "FAQPage",
                    "mainEntity": [
                        {
                            "@type": "Question",
                            "name": q,
                            "acceptedAnswer": {"@type": "Answer", "text": a},
                        }
                        for q, a in faqs
                    ],
                }
            )
        ld_html = "".join(
            f'<script type="application/ld+json">{json.dumps(sc, ensure_ascii=False)}</script>'
            for sc in schemas
        )

        cmp_variant = f"cmp-{cmp_slug}"
        banner = _section_banner(
            "compare",
            short_title,
            full_title,
            subtitle,
            f"{len(live_offers)} Live Verified Offers" if live_offers else "Updated Every 6h",
            [
                f"{len(brands)} Tools Compared",
                tag,
                "Honest Verdict + Live Codes",
            ],
        )

        # Verdict cards with brand logo, best-for summary, and live masked CTA
        verdict_cards: list[str] = []
        for v in verdicts:
            vb = str(v.get("brand") or "")
            prof = CORE_STORE_PROFILES.get(vb, {})
            bname = str(prof.get("name") or vb.title())
            bdom = str(prof.get("domain") or _brand_domain(bname))
            is_win = bool(v.get("is_winner"))
            v_cls = "hvr-verdict-card is-winner" if is_win else "hvr-verdict-card"
            b_offers = offers_by_brand.get(vb, [])
            store_href = f"/stores/{vb}/"

            cta_primary = ""
            if b_offers:
                top_it, top_sl = b_offers[0]
                top_code = str(top_it.get("coupon_code") or "").strip()
                top_title = _clean_coupon_title(
                    top_it["title"],
                    top_code,
                    _normalize_store(top_it.get("store", bname)),
                    int(top_it.get("discount_percent", 0)),
                )
                if _is_real_code(top_code):
                    cta_primary = (
                        f'<button class="hvr-reveal-btn" type="button" '
                        f'{_reveal_attrs(top_it, top_sl, bname, top_title, go_variant=cmp_variant)}>'
                        '<span class="hvr-reveal-label">Show Code</span>'
                        f'<span class="hvr-reveal-peek">{_esc(_mask_code(top_code))}</span>'
                        "</button>"
                    )
                else:
                    cta_primary = _outbound_btn_html(
                        top_it, top_sl, "Get Deal →", css_cls="hvr-btn hvr-btn-green", variant=cmp_variant
                    )
            else:
                cta_primary = (
                    f'<a class="hvr-btn hvr-btn-compare" href="{store_href}">Check {_esc(bname)} Hub →</a>'
                )

            verdict_cards.append(
                f'<div class="{v_cls}">'
                f'<span class="hvr-winner-pill">{"★ " if is_win else ""}{_esc(v.get("badge", "Top Pick"))}</span>'
                f'<div class="hvr-verdict-brand">{_mini_logo_html(bdom, bname)}<span>{_esc(bname)}</span></div>'
                f'<p class="hvr-verdict-best">Best for: {_esc(v.get("best_for", ""))}</p>'
                f'<p class="hvr-verdict-note">{_esc(v.get("note", ""))}</p>'
                f'<div class="hvr-verdict-actions">{cta_primary}'
                f'<a class="hvr-btn hvr-btn-ghost" href="{store_href}">{len(b_offers)} Active →</a>'
                "</div></div>"
            )
        trust_strip_html = (
            '<div class="hvr-cmp-trust">'
            '<span><i class="dot"></i>Refreshed every 6h</span>'
            '<span><i class="dot"></i>Direct official partner links</span>'
            '<span><i class="dot"></i>No fabricated ratings</span>'
            '<span><i class="dot"></i>Web checkout tip for codes</span>'
            '</div>'
        )
        verdicts_html = (
            '<section class="hvr-home-sec">'
            '<div class="hvr-sec-head"><h2>Quick Verdict: Which One Should You Pick?</h2></div>'
            f'{trust_strip_html}'
            f'<div class="hvr-verdict-grid">{"".join(verdict_cards)}</div></section>'
        )

        # Structured Pros & Cons grid
        pc_cards: list[str] = []
        for v in verdicts:
            pros_list = [str(x).strip() for x in v.get("pros", []) if str(x).strip()]
            cons_list = [str(x).strip() for x in v.get("cons", []) if str(x).strip()]
            if not pros_list and not cons_list:
                continue
            vb = str(v.get("brand") or "")
            prof = CORE_STORE_PROFILES.get(vb, {})
            bname = str(prof.get("name") or vb.title())
            bdom = str(prof.get("domain") or _brand_domain(bname))
            pros_html = (
                '<p class="hvr-pc-label">Pros</p><ul class="hvr-pc-list">'
                + "".join(f'<li><span class="hvr-pc-pro-ic">+</span><span>{_esc(p)}</span></li>' for p in pros_list)
                + "</ul>"
                if pros_list
                else ""
            )
            cons_html = (
                '<p class="hvr-pc-label">Cons / Trade-offs</p><ul class="hvr-pc-list">'
                + "".join(f'<li><span class="hvr-pc-con-ic">−</span><span>{_esc(c)}</span></li>' for c in cons_list)
                + "</ul>"
                if cons_list
                else ""
            )
            pc_cards.append(
                f'<div class="hvr-pc-card">'
                f'<div class="hvr-pc-head">{_mini_logo_html(bdom, bname)}<span>{_esc(bname)}</span></div>'
                f"{pros_html}{cons_html}</div>"
            )
        proscons_html = (
            '<section class="hvr-home-sec">'
            '<div class="hvr-sec-head"><h2>Pros &amp; Cons at a Glance</h2></div>'
            f'<div class="hvr-proscons-grid">{"".join(pc_cards)}</div></section>'
            if pc_cards
            else ""
        )

        # Side-by-side comparison table with winner column highlight & direct CTA footer row
        table_html = ""
        if rows:
            ncols = len(rows[0])
            winner_brand = next((str(v.get("brand") or "") for v in verdicts if v.get("is_winner")), "")
            winner_col_idx = -1
            if ncols == 3 and len(brands) >= 2:
                b0_name = str(CORE_STORE_PROFILES.get(brands[0], {}).get("name") or brands[0].title())
                b1_name = str(CORE_STORE_PROFILES.get(brands[1], {}).get("name") or brands[1].title())
                headers = ["Comparison Factor", b0_name, b1_name]
                if winner_brand == brands[0]:
                    winner_col_idx = 1
                elif winner_brand == brands[1]:
                    winner_col_idx = 2
            elif ncols == 4:
                headers = ["Tool", "Best For", "Platform", "Promo Availability"]
            else:
                headers = [f"Column {idx + 1}" for idx in range(ncols)]
            thead_cells = []
            for h_idx, h in enumerate(headers):
                w_cls = ' class="is-winner-col"' if h_idx == winner_col_idx else ""
                w_tag = " ★" if h_idx == winner_col_idx else ""
                thead_cells.append(f"<th{w_cls}>{_esc(h)}{w_tag}</th>")
            thead = "".join(thead_cells)
            tbody_rows = []
            for r in rows:
                cells = [f"<th>{_esc(r[0])}</th>"]
                for c_idx, val in enumerate(r[1:], start=1):
                    w_cls = ' class="is-winner-col"' if c_idx == winner_col_idx else ""
                    cells.append(f"<td{w_cls}>{_esc(val)}</td>")
                tbody_rows.append(f"<tr>{''.join(cells)}</tr>")
            tfoot_html = ""
            if ncols == 3 and len(brands) >= 2:
                foot_cells = ["<th>Current Offers</th>"]
                for b_idx, b_slug in enumerate(brands[:2], start=1):
                    b_list = offers_by_brand.get(b_slug, [])
                    b_name = str(CORE_STORE_PROFILES.get(b_slug, {}).get("name") or b_slug.title())
                    w_cls = ' class="is-winner-col"' if b_idx == winner_col_idx else ""
                    if b_list:
                        top_it, top_sl = b_list[0]
                        top_code = str(top_it.get("coupon_code") or "").strip()
                        if _is_real_code(top_code):
                            top_title = _clean_coupon_title(
                                top_it["title"],
                                top_code,
                                _normalize_store(top_it.get("store", b_name)),
                                int(top_it.get("discount_percent", 0)),
                            )
                            btn_html = (
                                f'<button class="hvr-reveal-btn" type="button" '
                                f'{_reveal_attrs(top_it, top_sl, b_name, top_title, go_variant=cmp_variant)}>'
                                '<span class="hvr-reveal-label">Show Code</span>'
                                f'<span class="hvr-reveal-peek">{_esc(_mask_code(top_code))}</span>'
                                "</button>"
                            )
                        else:
                            btn_html = _outbound_btn_html(
                                top_it, top_sl, f"Get {b_name} Deal →", css_cls="hvr-btn hvr-btn-green", variant=cmp_variant
                            )
                    else:
                        btn_html = f'<a class="hvr-btn hvr-btn-ghost" href="/stores/{b_slug}/">Open {_esc(b_name)} →</a>'
                    foot_cells.append(f"<td{w_cls}>{btn_html}</td>")
                tfoot_html = f"<tfoot><tr>{''.join(foot_cells)}</tr></tfoot>"
            table_html = (
                '<section class="hvr-home-sec">'
                '<div class="hvr-sec-head"><h2>Side-by-Side Comparison</h2></div>'
                '<div class="hvr-tbl-wrap"><table class="hvr-cmp-table">'
                f"<thead><tr>{thead}</tr></thead>"
                f"<tbody>{''.join(tbody_rows)}</tbody>"
                f"{tfoot_html}"
                "</table></div></section>"
            )

        # Live verified promo codes for the compared brands
        if live_offers:
            offer_rows_html = (
                '<section class="hvr-home-sec">'
                f'<div class="hvr-sec-head"><h2>Live Verified Promo Codes ({len(live_offers)})</h2>'
                '<a class="hvr-sec-link" href="/coupons/">All Coupons →</a></div>'
                '<div class="hvr-coupon-list">'
                + "".join(
                    _coupon_row_html(it, sl, idx, go_variant=cmp_variant)
                    for idx, (it, sl) in enumerate(live_offers)
                )
                + "</div></section>"
            )
        else:
            store_links = "".join(
                f'<a class="hvr-btn hvr-btn-ghost" href="/stores/{b}/">'
                f'{_esc(CORE_STORE_PROFILES.get(b, {}).get("name") or b.title())} Hub →</a>'
                for b in brands
            )
            offer_rows_html = (
                '<div class="hvr-box">'
                "<h3>Live Promo Codes Refresh Every 6 Hours</h3>"
                "<p style='margin:0 0 12px;line-height:1.6'>No active codes matched this comparison right now. "
                "Visit each permanent store hub or join Telegram to catch the next verified drop immediately.</p>"
                f'<div style="display:flex;flex-wrap:wrap;gap:8px">{store_links}</div></div>'
            )

        faq_html = ""
        if faqs:
            faq_html = (
                '<div class="hvr-box">'
                f"<h3>{_esc(short_title)} FAQ</h3>"
                '<div class="hvr-faq-list">'
                + "".join(
                    f'<details class="hvr-faq-item"><summary>{_esc(q)}</summary><p>{_esc(a)}</p></details>'
                    for q, a in faqs
                )
                + "</div></div>"
            )

        other_cards = []
        for o_slug, o_cfg in COMPARISON_HUBS.items():
            if o_slug == cmp_slug:
                continue
            o_cnt = sum(len(offers_by_brand.get(b, [])) for b in o_cfg.get("brands", []))
            o_badge = f"{o_cnt} live offers" if o_cnt else "Evergreen guide"
            other_cards.append(
                f'<a class="hvr-cmp-card" href="/compare/{o_slug}/">'
                '<div class="hvr-cmp-card-top">'
                f'<span class="hvr-cmp-card-tag">{_esc(o_cfg.get("tag", "Guide"))}</span>'
                f'<span class="hvr-verified-pill">{o_badge}</span></div>'
                f'<h3>{_esc(o_cfg.get("short_title", o_slug))}</h3>'
                f'<p>{_esc(str(o_cfg.get("subtitle", ""))[:115])}</p>'
                '<div class="hvr-cmp-card-foot"><span class="hvr-cat-go">Read Comparison →</span></div></a>'
            )
        other_html = (
            '<section class="hvr-home-sec">'
            '<div class="hvr-sec-head"><h2>More Tool Comparisons</h2>'
            '<a class="hvr-sec-link" href="/compare/">All Comparisons →</a></div>'
            f'<div class="hvr-cmp-hub-grid">{"".join(other_cards)}</div></section>'
        )

        cmp_date = max((str(it.get("verified_at") or updated) for it, _ in live_offers), default=updated)
        cmp_month = _month_year(cmp_date)
        cmp_max_disc = max((int(it.get("discount_percent", 0) or 0) for it, _ in live_offers), default=0)
        cmp_disc_part = f" — Up to {cmp_max_disc}% Off" if cmp_max_disc > 0 else ""
        cmp_title = f"{full_title}{cmp_disc_part} (Updated {cmp_month})"
        disc_suffix = f" (up to {cmp_max_disc}% off)" if cmp_max_disc > 0 else ""
        if "promo codes" in meta_desc.lower():
            cmp_meta_desc = f"{meta_desc.rstrip('.')}{disc_suffix} — updated {cmp_month}."
        else:
            cmp_meta_desc = f"{meta_desc} Updated {cmp_month} with live verified promo codes{disc_suffix}."
        slug_dir = compare_dir / cmp_slug
        slug_dir.mkdir(parents=True, exist_ok=True)
        cmp_page = "\n".join(
            [
                _front_matter(
                    cmp_title,
                    cmp_meta_desc,
                    cmp_date,
                    sitemap_priority=0.9,
                    sitemap_changefreq="daily",
                ),
                head_tag,
                ld_html,
                banner,
                verdicts_html,
                proscons_html,
                table_html,
                offer_rows_html,
                _tg_callout_html(
                    f"compare_{cmp_slug}",
                    f"Get alerts when {short_title} prices drop",
                    "Join @HonestValueRadarDeals on Telegram for verified promo codes the moment they go live.",
                ),
                faq_html,
                other_html,
                _footer_html(human_time),
                script_tag,
            ]
        )
        (slug_dir / "_index.md").write_text(cmp_page, encoding="utf-8")

        hub_badge = f"{len(live_offers)} live offers" if live_offers else "Updated 6h"
        brand_logos = "".join(
            _mini_logo_html(
                str(CORE_STORE_PROFILES.get(b, {}).get("domain") or _brand_domain(b)),
                str(CORE_STORE_PROFILES.get(b, {}).get("name") or b.title()),
            )
            for b in brands[:4]
        )
        hub_cards.append(
            f'<a class="hvr-cmp-card" href="/compare/{cmp_slug}/">'
            '<div class="hvr-cmp-card-top">'
            f'<span class="hvr-cmp-card-tag">{_esc(tag)}</span>'
            f'<span class="hvr-verified-pill">{hub_badge}</span></div>'
            f'<h3>{_esc(short_title)}</h3>'
            f'<p>{_esc(subtitle)}</p>'
            '<div class="hvr-cmp-card-foot">'
            f'<span style="display:inline-flex;align-items:center;gap:6px">{brand_logos}</span>'
            '<span class="hvr-cat-go">Compare &amp; Get Codes →</span></div></a>'
        )

    hub_month = _month_year(updated)
    hub_schemas = [
        {
            "@context": "https://schema.org",
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Home", "item": f"{SITE_BASE_URL}/"},
                {"@type": "ListItem", "position": 2, "name": "Compare", "item": f"{SITE_BASE_URL}/compare/"},
            ],
        }
    ]
    hub_ld = "".join(
        f'<script type="application/ld+json">{json.dumps(sc, ensure_ascii=False)}</script>'
        for sc in hub_schemas
    )
    hub_banner = _section_banner(
        "compare",
        "Compare",
        "Honest Tool Comparisons & Live Promo Codes",
        "Side-by-side comparisons for popular AI video editors, VPNs, and web hosts — paired with real verified promo codes updated every 6 hours.",
        f"{len(COMPARISON_HUBS)} Evergreen Guides",
        ["No Fake Benchmarks", "Live Promo Codes", "Clear Best-For Verdicts"],
    )
    hub_page = "\n".join(
        [
            _front_matter(
                f"Compare Top AI Tools, VPNs & Hosting (Updated {hub_month})",
                f"Side-by-side comparisons with honest verdicts and live verified promo codes: InVideo vs CapCut, TurboVPN vs NordVPN, Hostinger vs HyperHost. Updated {hub_month}.",
                updated,
                sitemap_priority=0.9,
                sitemap_changefreq="daily",
            ),
            head_tag,
            hub_ld,
            hub_banner,
            f'<div class="hvr-cmp-hub-grid">{"".join(hub_cards)}</div>',
            _tg_callout_html(
                "compare_hub",
                "Want fresh deals before choosing a subscription?",
                "Join @HonestValueRadarDeals on Telegram for verified software & AI promo codes every day.",
            ),
            _footer_html(human_time),
            script_tag,
        ]
    )
    (compare_dir / "_index.md").write_text(hub_page, encoding="utf-8")


def _write_redirects_file(
    static_dir: Path,
    slugs: list[tuple[dict[str, Any], str]],
    persist_map: bool = False,
) -> None:
    """Write Cloudflare Pages _redirects for /go/<slug>/ masking and expired /offers/ -> /stores/ 301s."""
    static_dir.mkdir(parents=True, exist_ok=True)
    lines: list[str] = [
        "# Auto-generated by stage3_site/build_content.py",
        "# Masked affiliate redirects with placement subid tracking",
    ]

    active_slugs: set[str] = set()
    active_map: dict[str, str] = {}
    for item, slug in slugs:
        active_slugs.add(slug)
        cat = str(item.get("category") or "").lower()
        if cat == "coupon":
            store_hub = _store_hub_url(item.get("store", ""))
        elif cat == "freebie":
            store_hub = "/freebies/"
        elif cat == "course":
            store_hub = "/courses/"
        elif cat == "deal":
            store_hub = "/deals/"
        elif cat == "software":
            store_hub = "/ai-saas/"
        else:
            store_hub = "/coupons/"
        active_map[slug] = store_hub

        if _is_affiliate_item(item):
            raw_url = str(item.get("url") or "").strip()
            if not raw_url.startswith(("https://", "http://")):
                continue
            is_adm = str(item.get("source") or "").strip().lower() == "admitad"
            card_url = _append_subid(
                raw_url,
                f"site_card_{slug}",
                subid1="direct_hit",
                subid2="card",
                is_admitad=is_adm,
            )
            card_human_url = _append_subid(
                raw_url,
                f"site_card_{slug}",
                subid1="js_click",
                subid2="card",
                is_admitad=is_adm,
            )
            modal_url = _append_subid(
                raw_url,
                f"site_modal_{slug}",
                subid1="direct_hit",
                subid2="modal",
                is_admitad=is_adm,
            )
            modal_human_url = _append_subid(
                raw_url,
                f"site_modal_{slug}",
                subid1="js_click",
                subid2="modal",
                is_admitad=is_adm,
            )
            lines.append(f"/go/{slug} {card_url} 302")
            lines.append(f"/go/{slug}/ {card_url} 302")
            lines.append(f"/go/{slug}-h {card_human_url} 302")
            lines.append(f"/go/{slug}-h/ {card_human_url} 302")
            lines.append(f"/go/{slug}-modal {modal_url} 302")
            lines.append(f"/go/{slug}-modal/ {modal_url} 302")
            lines.append(f"/go/{slug}-modal-h {modal_human_url} 302")
            lines.append(f"/go/{slug}-modal-h/ {modal_human_url} 302")

            bslug = _brand_slug(_normalize_store(item.get("store", "")))
            for cmp_slug in STORE_TO_COMPARISONS.get(bslug, []):
                cmp_url = _append_subid(
                    raw_url,
                    f"compare_{cmp_slug}_{slug}",
                    subid1="direct_hit",
                    subid2=f"cmp_{cmp_slug}",
                    is_admitad=is_adm,
                )
                cmp_human_url = _append_subid(
                    raw_url,
                    f"compare_{cmp_slug}_{slug}",
                    subid1="js_click",
                    subid2=f"cmp_{cmp_slug}",
                    is_admitad=is_adm,
                )
                lines.append(f"/go/{slug}-cmp-{cmp_slug} {cmp_url} 302")
                lines.append(f"/go/{slug}-cmp-{cmp_slug}/ {cmp_url} 302")
                lines.append(f"/go/{slug}-cmp-{cmp_slug}-h {cmp_human_url} 302")
                lines.append(f"/go/{slug}-cmp-{cmp_slug}-h/ {cmp_human_url} 302")

    # Preserve 301 redirects for expired /offers/<slug>/ URLs to their permanent store hub
    known_map: dict[str, str] = {}
    if persist_map and OFFER_MAP_FILE.exists():
        try:
            loaded = json.loads(OFFER_MAP_FILE.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                known_map = {str(k): str(v) for k, v in loaded.items()}
        except (json.JSONDecodeError, OSError):
            known_map = {}

    known_map.update(active_map)
    expired_entries = [
        (old_slug, dest)
        for old_slug, dest in sorted(known_map.items())
        if old_slug not in active_slugs
    ]
    if expired_entries:
        # Keep total static rules safely under Cloudflare Pages' 2,000-rule cap
        active_rule_count = sum(1 for ln in lines if ln.strip() and not ln.startswith("#"))
        max_expired = max(0, min(400, (1950 - active_rule_count) // 2))
        if max_expired > 0:
            lines.append("")
            lines.append("# Permanent 301 redirects for expired offer pages")
            for old_slug, dest in expired_entries[-max_expired:]:
                lines.append(f"/offers/{old_slug} {dest} 301")
                lines.append(f"/offers/{old_slug}/ {dest} 301")

    (static_dir / "_redirects").write_text("\n".join(lines) + "\n", encoding="utf-8")

    if persist_map:
        OFFER_MAP_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = OFFER_MAP_FILE.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(known_map, indent=2, ensure_ascii=False, sort_keys=True),
            encoding="utf-8",
        )
        tmp.replace(OFFER_MAP_FILE)


def build_site(
    config_file: Path = CONFIG_FILE,
    data_file: Path = DATA_FILE,
    content_dir: Path = CONTENT_DIR,
) -> int:
    if not data_file.exists():
        LOGGER.error("Verified data file missing: %s", data_file)
        return 1

    apis_cfg = json.loads(config_file.read_text(encoding="utf-8"))
    global _ACTIVE_SOCIAL_LINKS
    _ACTIVE_SOCIAL_LINKS = _resolve_social_links(apis_cfg)
    data = json.loads(data_file.read_text(encoding="utf-8"))
    items: list[dict[str, Any]] = [
        {**it, "title": _clean_offer_title(it.get("title", ""))}
        if isinstance(it, dict) and "title" in it
        else it
        for it in data.get("items", [])
    ]
    updated = str(
        data.get("updated_at", datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"))
    )
    human_time = _format_human_time(updated)

    content_dir.mkdir(parents=True, exist_ok=True)
    static_dir = content_dir.parent / "static"
    _generate_favicons(static_dir)
    head_tag, script_tag = _write_assets(static_dir, _ACTIVE_SOCIAL_LINKS)

    slugs = [(item, _slug(item["id"], i)) for i, item in enumerate(items)]
    _write_redirects_file(
        static_dir, slugs, persist_map=(content_dir.resolve() == CONTENT_DIR.resolve())
    )
    _generate_pinterest_cards(static_dir, slugs)
    _write_pinterest_rss_feed(static_dir, slugs, updated)

    freebie_pairs = _interleave_by_store(
        [(it, sl) for it, sl in slugs if it["category"] == "freebie"]
    )
    deal_pairs = [(it, sl) for it, sl in slugs if it["category"] == "deal"]
    course_pairs = [(it, sl) for it, sl in slugs if it["category"] == "course"]
    software_pairs = [(it, sl) for it, sl in slugs if it["category"] == "software"]
    sorted_coupons = _sort_coupons(
        [(it, sl) for it, sl in slugs if it["category"] == "coupon"]
    )
    coupon_pairs = _interleave_by_store(sorted_coupons)
    saas_coupon_pairs = [
        (it, sl) for it, sl in sorted_coupons if _is_ai_saas_coupon(it)
    ]
    ai_saas_pairs = _interleave_by_store(saas_coupon_pairs + software_pairs)

    # Fetch official 16:9 og:image covers (with clean branded fallback) for AI & SaaS brands
    brand_covers = _prepare_brand_covers(static_dir, ai_saas_pairs)

    # Multi-category Price Drops: PC Games + strong Software & AI/Tech discounts
    saas_drop_pairs = [
        (it, sl)
        for it, sl in saas_coupon_pairs
        if int(it.get("discount_percent", 0)) >= 20 or _is_real_code(it.get("coupon_code", ""))
    ]
    price_drop_pairs = _interleave_by_store(deal_pairs + saas_drop_pairs)

    price_series = _load_price_series(data_file.parent)

    _write_search_index(
        static_dir,
        coupon_pairs + course_pairs + software_pairs + freebie_pairs + deal_pairs,
    )
    _write_home(
        content_dir,
        apis_cfg,
        data,
        freebie_pairs,
        price_drop_pairs,
        coupon_pairs,
        course_pairs,
        ai_saas_pairs,
        brand_covers,
        head_tag,
        script_tag,
        price_series=price_series,
    )

    freebie_alts = _mark_duplicate_visuals(freebie_pairs)
    deal_alts = _mark_duplicate_visuals(price_drop_pairs, brand_covers=brand_covers)
    saas_alts = _mark_duplicate_visuals(ai_saas_pairs, brand_covers=brand_covers)

    freebies = [
        _card_html(it, sl, i, "hvr-hidden" if i >= 24 else "", alt_visual=freebie_alts[i])
        for i, (it, sl) in enumerate(freebie_pairs)
    ]
    deals = [
        _card_html(
            it,
            sl,
            i,
            "hvr-hidden" if i >= 24 else "",
            topic_override=_price_drop_topic(it),
            price_series=price_series,
            alt_visual=deal_alts[i],
        )
        if it["category"] == "deal"
        else _saas_card_html(
            it,
            sl,
            i,
            "hvr-hidden" if i >= 24 else "",
            topic_override=_price_drop_topic(it),
            brand_covers=brand_covers,
            alt_visual=deal_alts[i],
        )
        for i, (it, sl) in enumerate(price_drop_pairs)
    ]
    courses = [
        _course_card_html(it, sl, i, "hvr-hidden" if i >= 12 else "")
        for i, (it, sl) in enumerate(course_pairs)
    ]
    ai_saas_cards = [
        _saas_card_html(
            it,
            sl,
            i,
            "hvr-hidden" if i >= 24 else "",
            brand_covers=brand_covers,
            alt_visual=saas_alts[i],
        )
        for i, (it, sl) in enumerate(ai_saas_pairs)
    ]
    coupons = [
        _coupon_row_html(it, sl, i, "hvr-hidden" if i >= 24 else "")
        for i, (it, sl) in enumerate(coupon_pairs)
    ]

    # 1. Free Courses Page
    course_val_total = sum(float(it.get("original_price", 0.0)) for it, _ in course_pairs)
    courses_banner = _section_banner(
        "courses",
        "Free Courses",
        "100% Free Online Courses & Certificates",
        "Top-rated 100% off English Udemy courses across AI, programming, cybersecurity, design, business, and personal growth—with direct enrollment links.",
        f"{len(course_pairs)} Free Courses Today",
        [
            f"{len(course_pairs)} Active Courses",
            f"${course_val_total:.0f}+ Total Value" if course_val_total > 0 else "100% Free Coupons",
            "Direct Udemy Links",
        ],
    )
    _write_filtered_page(
        content_dir / "courses/_index.md",
        "courses",
        "100% Free Courses Today",
        "Limited-time 100% off top-rated Udemy courses with direct enrollment links.",
        updated,
        human_time,
        courses_banner,
        course_pairs,
        courses,
        container_cls="hvr-grid",
        page_size=12,
        head_tag=head_tag,
        script_tag=script_tag,
        empty_msg="Refreshing 100% free course feeds—new top-rated direct Udemy coupons appear automatically every 6 hours.",
        subtle_footer_note=(
            '<p class="hvr-subtle-crosslink" style="margin:20px 0 0;font-size:.86rem;'
            'color:var(--hvr-muted);text-align:center">'
            'Looking for paid software discounts? Browse '
            '<a href="/ai-saas/" style="color:var(--hvr-muted);text-decoration:underline">'
            "AI &amp; SaaS Deals</a>.</p>"
        ),
    )

    # 2. AI & SaaS Deals Page
    free_sw_cnt = len(software_pairs)
    saas_code_cnt = sum(
        1 for it, _ in saas_coupon_pairs if _is_real_code(it.get("coupon_code", ""))
    )
    max_saas_disc = max(
        (int(it.get("discount_percent", 0) or 0) for it, _ in saas_coupon_pairs),
        default=0,
    )
    saas_month = _month_year(updated)
    saas_disc_title = f" — Up to {max_saas_disc}% Off" if max_saas_disc > 0 else ""
    saas_disc_desc = f", up to {max_saas_disc}% off" if max_saas_disc > 0 else ""
    ai_saas_banner = _section_banner(
        "ai_saas",
        "AI & SaaS Deals",
        "AI Tools, SaaS Discounts & Free Software",
        "Verified promo codes on AI video, design, VPNs, and productivity subscriptions—plus official 100% free daily software licenses.",
        f"{len(ai_saas_pairs)} Verified Software Offers",
        [
            f"{saas_code_cnt} SaaS Codes",
            f"{free_sw_cnt} Free Licenses",
            "Official Vendors Only",
        ],
    )
    _write_filtered_page(
        content_dir / "ai-saas/_index.md",
        "ai_saas",
        f"AI Tools, SaaS Deals & Software Coupons{saas_disc_title} (Updated {saas_month})",
        f"Verified promo codes on AI subscriptions, VPNs, hosting, and SaaS tools ({saas_code_cnt} working codes{saas_disc_desc}). Updated {saas_month}.",
        updated,
        human_time,
        ai_saas_banner,
        ai_saas_pairs,
        ai_saas_cards,
        container_cls="hvr-grid",
        page_size=24,
        head_tag=head_tag,
        script_tag=script_tag,
        top_strip_html=_coupon_store_strip(ai_saas_pairs),
        empty_msg="AI & SaaS offers sync automatically every 6 hours from verified software partners and giveaway feeds.",
    )

    # 3. Free Games Page
    free_val_total = sum(float(it.get("original_price", 0.0)) for it, _ in freebie_pairs)
    freebies_banner = _section_banner(
        "freebies",
        "100% Free Today",
        "100% Free Games & Giveaways Today",
        "Limited-time paid PC, Steam, Epic Games, and mobile giveaways available officially for $0.00.",
        f"{len(freebie_pairs)} Active Giveaways",
        [
            f"{len(freebie_pairs)} Free Today",
            f"${free_val_total:.0f}+ Total Value" if free_val_total > 0 else "Official Stores",
            "100% Legit · $0.00",
        ],
    )
    _write_filtered_page(
        content_dir / "freebies/_index.md",
        "freebies",
        "100% Free Today",
        "Official limited-time paid games and software available for $0.00.",
        updated,
        human_time,
        freebies_banner,
        freebie_pairs,
        freebies,
        container_cls="hvr-grid",
        page_size=24,
        head_tag=head_tag,
        script_tag=script_tag,
        subtle_footer_note=(
            '<p class="hvr-subtle-crosslink" style="margin:20px 0 0;font-size:.86rem;'
            'color:var(--hvr-muted);text-align:center">'
            'Looking for paid software discounts? Browse '
            '<a href="/ai-saas/" style="color:var(--hvr-muted);text-decoration:underline">'
            "AI &amp; SaaS Deals</a>.</p>"
        ),
    )

    # 4. Price Drops Page
    max_deal_disc = max((int(it.get("discount_percent", 0)) for it, _ in price_drop_pairs), default=0)
    hist_low_cnt = sum(1 for it, _ in deal_pairs if it.get("is_historical_low"))
    deals_banner = _section_banner(
        "deals",
        "Price Drops",
        "Verified Price Drops — Games, Software & AI",
        "Genuine price drops across PC games, official software licenses, VPNs, and AI subscriptions—filtered by category and historical lows.",
        f"Up to {max_deal_disc}% OFF" if max_deal_disc > 0 else "Live Price Radar",
        [
            f"{len(price_drop_pairs)} Verified Drops",
            f"{hist_low_cnt} Historical Lows",
            "Games · Software · AI",
        ],
    )
    top_delta = next(
        (
            str(it.get("price_delta") or "").strip()
            for it, _ in price_drop_pairs
            if str(it.get("price_delta") or "").strip()
        ),
        "",
    )
    deals_desc = "Real price drops across PC games, software, and AI subscriptions."
    if top_delta:
        deals_desc = f"{deals_desc} Top tracked drop: {top_delta}."
    _write_filtered_page(
        content_dir / "deals/_index.md",
        "deals",
        "Verified Price Drops",
        deals_desc,
        updated,
        human_time,
        deals_banner,
        price_drop_pairs,
        deals,
        container_cls="hvr-grid",
        page_size=24,
        head_tag=head_tag,
        script_tag=script_tag,
    )

    # 5. Global Coupons Page
    max_c_disc = max((int(it.get("discount_percent", 0)) for it, _ in coupon_pairs), default=0)
    code_cnt = sum(1 for it, _ in coupon_pairs if _is_real_code(it.get("coupon_code", "")))
    coupons_banner = _section_banner(
        "coupons",
        "Global Coupons",
        "Verified Global Promo Codes & Coupons",
        "Working English promo codes and instant store deals checked every 6 hours, with expired codes purged automatically.",
        f"{code_cnt} Working Codes",
        [
            f"{len(coupon_pairs)} Active Offers",
            f"Up to {max_c_disc}% OFF" if max_c_disc > 0 else "Verified Discounts",
            "One-Click Copy & Go",
        ],
    )

    disc_calc_sidebar = (
        '<details class="hvr-calc-det">'
        "<summary>Discount Calculator</summary>"
        '<div style="display:flex;flex-direction:column;gap:8px;margin-top:10px">'
        '<input id="dc-p" class="hvr-input" type="number" value="100" min="1" step="1" aria-label="Original Price" placeholder="Price ($)">'
        '<input id="dc-d" class="hvr-input" type="number" value="25" min="1" max="99" aria-label="Discount Percent" placeholder="Discount %">'
        '<span id="dc-res" style="font-size:.82rem;font-weight:800;color:var(--hvr-price-free)"></span>'
        "</div></details>"
    )

    coupons_month = _month_year(updated)
    c_disc_title = f" — Up to {max_c_disc}% Off" if max_c_disc > 0 else ""
    c_disc_desc = f", up to {max_c_disc}% off" if max_c_disc > 0 else ""
    _write_filtered_page(
        content_dir / "coupons/_index.md",
        "coupons",
        f"Verified Promo Codes & Coupons{c_disc_title} (Updated {coupons_month})",
        f"Active English promo codes ({code_cnt} working codes{c_disc_desc}) checked every 6 hours with expired offers purged automatically. Updated {coupons_month}.",
        updated,
        human_time,
        coupons_banner,
        coupon_pairs,
        coupons,
        container_cls="hvr-coupon-list",
        page_size=24,
        head_tag=head_tag,
        script_tag=script_tag,
        top_strip_html=_coupon_store_strip(coupon_pairs),
        sidebar_extra=disc_calc_sidebar,
        empty_msg="Global coupon feed connects automatically once Admitad "
        "API credentials are activated in config/apis.json.",
    )
    _write_earn_page(content_dir, apis_cfg, updated, human_time, head_tag, script_tag)
    _write_transparency_page(content_dir, updated, human_time, head_tag, script_tag)
    _write_offer_pages(
        content_dir,
        slugs,
        coupon_pairs,
        ai_saas_pairs,
        deal_pairs,
        course_pairs,
        brand_covers,
        updated,
        human_time,
        head_tag,
        script_tag,
        freebie_pairs=freebie_pairs,
        software_pairs=software_pairs,
    )
    _write_store_hubs(
        content_dir,
        slugs,
        updated,
        human_time,
        head_tag,
        script_tag,
    )
    _write_compare_hubs(
        content_dir,
        slugs,
        updated,
        human_time,
        head_tag,
        script_tag,
    )

    LOGGER.info("Generated Hugo content for %d verified offers.", len(slugs))
    return 0


if __name__ == "__main__":
    sys.exit(build_site())
