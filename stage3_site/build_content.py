import concurrent.futures
import hashlib
import html
import io
import json
import logging
import re
import sys
import textwrap
import urllib.error
import urllib.request
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
LOGGER = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = ROOT_DIR / "config/apis.json"
DATA_FILE = ROOT_DIR / "data/verified_data.json"
CONTENT_DIR = ROOT_DIR / "stage3_site/content"
TELEGRAM_CHANNEL_URL = "https://t.me/HonestValueRadarDeals"

NO_CODE_VALUES = {"", "NOT REQUIRED", "NONE", "N/A", "NO CODE", "AUTO", "-"}

NON_ENGLISH_PROMO_PATTERNS = (
    r"[\u0400-\u04FF]",
    r"[\u3040-\u30FF\u4E00-\u9FFF\uAC00-\uD7AF]",
    r"[\u0590-\u05FF\u0600-\u06FF\u0370-\u03FF\u0E00-\u0E7F]",
    r"[¡¿]",
    r"\bsuper\s+ofertas\b",
    r"\bdescuentos?\b",
    r"\bmejores\s+marcas\b",
    r"\bprecio\s+m[aá]s\s+bajo\b",
    r"\bdo\s+brasil\b",
    r"\bvendedores\s+locais\b",
    r"\bentrega\s+expressa\b",
    r"\bgutschein\b",
    r"\brabatt(?:code)?\b",
    r"\bcodes?\s+promo\b",
    r"\br[eé]duction\b",
)

AI_SAAS_KEYWORDS = (
    "invideo",
    "homestyler",
    "wondershare",
    "filmora",
    "nordvpn",
    "proton",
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
    "ai ",
    " ai",
)

SAAS_TOPIC_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("AI & Video", ("invideo", "filmora", "wondershare", "ai", "video", "audio", "voice", "editor")),
    ("3D & Design", ("homestyler", "design", "3d", "photo", "canva", "adobe", "graphic", "render", "xp-pen")),
    ("VPN & Security", ("vpn", "nord", "proton", "norton", "keeper", "antivirus", "security", "password", "privacy", "malware")),
    ("Hosting & Cloud", ("hostinger", "namecheap", "cloud", "pcloud", "hosting", "domain", "server", "backup")),
    ("Productivity", ("wps", "office", "pdf", "recovery", "cleaner", "utility", "notion", "grammarly", "disk", "driver")),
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
    ("NordVPN", ("nordvpn",), "nordvpn.com"),
    ("Proton VPN", ("proton",), "protonvpn.com"),
    ("Norton", ("norton",), "norton.com"),
    ("Keeper", ("keeper",), "keepersecurity.com"),
    ("WPS Office", ("wps",), "wps.com"),
    ("Hostinger", ("hostinger",), "hostinger.com"),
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

BANNER_SVGS: dict[str, str] = {
    "coupons": (
        '<svg class="hvr-bn-svg" viewBox="0 0 280 180" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
        '<defs>'
        '<linearGradient id="cg1" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#818cf8" stop-opacity=".46"/><stop offset="100%" stop-color="#34d399" stop-opacity=".26"/></linearGradient>'
        '<linearGradient id="cg2" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#34d399"/><stop offset="100%" stop-color="#059669"/></linearGradient>'
        '</defs>'
        '<circle cx="155" cy="92" r="72" fill="#4f46e5" fill-opacity=".2"/>'
        '<circle cx="195" cy="65" r="46" fill="#10b981" fill-opacity=".2"/>'
        '<g transform="rotate(-11 135 90)">'
        '<rect x="52" y="42" width="154" height="82" rx="16" fill="url(#cg1)" stroke="#ffffff" stroke-opacity=".42" stroke-width="1.6"/>'
        '<line x1="106" y1="48" x2="106" y2="118" stroke="#ffffff" stroke-opacity=".48" stroke-width="1.6" stroke-dasharray="5 5"/>'
        '<rect x="122" y="64" width="66" height="11" rx="5.5" fill="#ffffff" fill-opacity=".65"/>'
        '<rect x="122" y="85" width="44" height="8" rx="4" fill="#ffffff" fill-opacity=".38"/>'
        '<circle cx="79" cy="83" r="14" fill="#818cf8" fill-opacity=".5" stroke="#ffffff" stroke-opacity=".55"/>'
        '</g>'
        '<g transform="translate(154 78)">'
        '<rect x="0" y="18" width="68" height="62" rx="14" fill="#ffffff" fill-opacity=".18" stroke="#ffffff" stroke-opacity=".45" stroke-width="1.5"/>'
        '<path d="M20 22V14C20 6 26 2 34 2C42 2 48 6 48 14V22" stroke="#a5b4fc" stroke-width="3.5" stroke-linecap="round"/>'
        '</g>'
        '<circle cx="156" cy="94" r="24" fill="url(#cg2)" stroke="#ffffff" stroke-opacity=".7" stroke-width="2"/>'
        '<path d="M146 94L153 101L167 86" stroke="#ffffff" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>'
        '</svg>'
    ),
    "ai_saas": (
        '<svg class="hvr-bn-svg" viewBox="0 0 280 180" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
        '<defs>'
        '<linearGradient id="ag1" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#818cf8" stop-opacity=".5"/><stop offset="100%" stop-color="#38bdf8" stop-opacity=".28"/></linearGradient>'
        '<linearGradient id="ag2" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#34d399"/><stop offset="100%" stop-color="#0ea5e9"/></linearGradient>'
        '</defs>'
        '<circle cx="154" cy="90" r="70" fill="#6366f1" fill-opacity=".22"/>'
        '<rect x="132" y="24" width="104" height="72" rx="14" fill="#ffffff" fill-opacity=".14" stroke="#ffffff" stroke-opacity=".4" stroke-width="1.5"/>'
        '<circle cx="147" cy="37" r="3" fill="#34d399"/><circle cx="157" cy="37" r="3" fill="#38bdf8"/><circle cx="167" cy="37" r="3" fill="#a5b4fc"/>'
        '<rect x="146" y="52" width="72" height="9" rx="4.5" fill="#ffffff" fill-opacity=".55"/>'
        '<rect x="146" y="69" width="48" height="8" rx="4" fill="#ffffff" fill-opacity=".32"/>'
        '<rect x="74" y="64" width="92" height="92" rx="22" fill="url(#ag1)" stroke="#ffffff" stroke-opacity=".55" stroke-width="1.8"/>'
        '<path d="M120 83L126 102L145 108L126 114L120 133L114 114L95 108L114 102L120 83Z" fill="#ffffff" fill-opacity=".92"/>'
        '<circle cx="186" cy="126" r="24" fill="url(#ag2)" stroke="#ffffff" stroke-opacity=".7" stroke-width="2"/>'
        '<path d="M186 114L190 122L198 126L190 130L186 138L182 130L174 126L182 122L186 114Z" fill="#ffffff"/>'
        '</svg>'
    ),
    "courses": (
        '<svg class="hvr-bn-svg" viewBox="0 0 280 180" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
        '<defs>'
        '<linearGradient id="cr1" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#38bdf8" stop-opacity=".48"/><stop offset="100%" stop-color="#6366f1" stop-opacity=".28"/></linearGradient>'
        '<linearGradient id="cr2" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#34d399"/><stop offset="100%" stop-color="#059669"/></linearGradient>'
        '</defs>'
        '<circle cx="152" cy="92" r="70" fill="#0ea5e9" fill-opacity=".2"/>'
        '<rect x="74" y="42" width="144" height="96" rx="16" fill="url(#cr1)" stroke="#ffffff" stroke-opacity=".48" stroke-width="1.6"/>'
        '<path d="M146 66L200 84L146 102L92 84L146 66Z" fill="#ffffff" fill-opacity=".24" stroke="#ffffff" stroke-opacity=".7" stroke-width="1.6"/>'
        '<path d="M114 92V114C114 120 128 126 146 126C164 126 178 120 178 114V92" stroke="#a5b4fc" stroke-width="3" stroke-linecap="round"/>'
        '<circle cx="196" cy="122" r="24" fill="url(#cr2)" stroke="#ffffff" stroke-opacity=".7" stroke-width="2"/>'
        '<path d="M190 113L206 122L190 131V113Z" fill="#ffffff"/>'
        '</svg>'
    ),
    "freebies": (
        '<svg class="hvr-bn-svg" viewBox="0 0 280 180" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
        '<defs>'
        '<linearGradient id="fg1" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#34d399" stop-opacity=".48"/><stop offset="100%" stop-color="#6366f1" stop-opacity=".28"/></linearGradient>'
        '<linearGradient id="fg2" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#34d399"/><stop offset="100%" stop-color="#059669"/></linearGradient>'
        '</defs>'
        '<circle cx="155" cy="92" r="70" fill="#10b981" fill-opacity=".22"/>'
        '<rect x="136" y="24" width="96" height="68" rx="12" fill="#ffffff" fill-opacity=".16" stroke="#ffffff" stroke-opacity=".38" stroke-width="1.5"/>'
        '<circle cx="150" cy="36" r="3" fill="#34d399"/><circle cx="160" cy="36" r="3" fill="#fbbf24"/><circle cx="170" cy="36" r="3" fill="#818cf8"/>'
        '<rect x="150" y="50" width="66" height="8" rx="4" fill="#ffffff" fill-opacity=".5"/>'
        '<rect x="150" y="66" width="42" height="8" rx="4" fill="#ffffff" fill-opacity=".32"/>'
        '<rect x="148" y="88" width="58" height="54" rx="12" fill="url(#fg2)" stroke="#ffffff" stroke-opacity=".6" stroke-width="1.5"/>'
        '<line x1="177" y1="88" x2="177" y2="142" stroke="#ffffff" stroke-opacity=".8" stroke-width="4"/>'
        '<line x1="148" y1="112" x2="206" y2="112" stroke="#ffffff" stroke-opacity=".8" stroke-width="4"/>'
        '<path d="M177 88C171 76 158 76 160 85C162 90 172 88 177 88ZM177 88C183 76 196 76 194 85C192 90 182 88 177 88Z" stroke="#a7f3d0" stroke-width="3" fill="#34d399" fill-opacity=".45"/>'
        '<g transform="rotate(-8 100 118)">'
        '<path d="M62 104C62 92 72 84 84 84H120C132 84 142 92 142 104L147 132C149 142 140 150 131 146L117 136H87L73 146C64 150 55 142 57 132L62 104Z" fill="url(#fg1)" stroke="#ffffff" stroke-opacity=".52" stroke-width="1.6"/>'
        '<path d="M84 103V119M76 111H92" stroke="#ffffff" stroke-width="3.5" stroke-linecap="round"/>'
        '<circle cx="122" cy="105" r="4" fill="#34d399"/><circle cx="131" cy="113" r="4" fill="#a5b4fc"/>'
        '</g>'
        '</svg>'
    ),
    "deals": (
        '<svg class="hvr-bn-svg" viewBox="0 0 280 180" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
        '<defs>'
        '<linearGradient id="dg1" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#818cf8" stop-opacity=".45"/><stop offset="100%" stop-color="#f43f5e" stop-opacity=".28"/></linearGradient>'
        '<linearGradient id="dg2" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#34d399"/><stop offset="100%" stop-color="#10b981"/></linearGradient>'
        '</defs>'
        '<circle cx="156" cy="92" r="68" stroke="#34d399" stroke-opacity=".24" stroke-width="1.5"/>'
        '<circle cx="156" cy="92" r="48" stroke="#34d399" stroke-opacity=".36" stroke-width="1.5"/>'
        '<circle cx="156" cy="92" r="28" stroke="#34d399" stroke-opacity=".48" stroke-width="1.5"/>'
        '<g transform="rotate(-18 115 78)">'
        '<path d="M80 42H128L150 68V116H80V42Z" fill="url(#dg1)" stroke="#ffffff" stroke-opacity=".48" stroke-width="1.6"/>'
        '<circle cx="100" cy="60" r="6" fill="#0f172a" stroke="#ffffff" stroke-opacity=".65"/>'
        '</g>'
        '<path d="M76 58L128 96L158 76L214 130" stroke="url(#dg2)" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M194 130H214V110" stroke="#34d399" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/>'
        '<circle cx="128" cy="96" r="6" fill="#ffffff"/>'
        '<circle cx="158" cy="76" r="6" fill="#ffffff"/>'
        '</svg>'
    ),
    "earn": (
        '<svg class="hvr-bn-svg" viewBox="0 0 280 180" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
        '<defs>'
        '<linearGradient id="eg1" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#818cf8" stop-opacity=".48"/><stop offset="100%" stop-color="#10b981" stop-opacity=".3"/></linearGradient>'
        '<linearGradient id="eg2" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#34d399"/><stop offset="100%" stop-color="#059669"/></linearGradient>'
        '</defs>'
        '<circle cx="160" cy="90" r="68" fill="#4f46e5" fill-opacity=".22"/>'
        '<rect x="134" y="24" width="90" height="106" rx="14" fill="#ffffff" fill-opacity=".16" stroke="#ffffff" stroke-opacity=".38" stroke-width="1.5"/>'
        '<path d="M150 50L155 55L164 45M150 74L155 79L164 69M150 98L155 103L164 93" stroke="#34d399" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>'
        '<rect x="174" y="48" width="36" height="7" rx="3.5" fill="#ffffff" fill-opacity=".55"/>'
        '<rect x="174" y="72" width="32" height="7" rx="3.5" fill="#ffffff" fill-opacity=".42"/>'
        '<rect x="174" y="96" width="28" height="7" rx="3.5" fill="#ffffff" fill-opacity=".34"/>'
        '<rect x="64" y="76" width="100" height="70" rx="16" fill="url(#eg1)" stroke="#ffffff" stroke-opacity=".52" stroke-width="1.6"/>'
        '<rect x="128" y="99" width="42" height="24" rx="12" fill="#4f46e5" stroke="#ffffff" stroke-opacity=".55" stroke-width="1.5"/>'
        '<circle cx="141" cy="111" r="4.5" fill="#34d399"/>'
        '<circle cx="182" cy="128" r="24" fill="url(#eg2)" stroke="#ffffff" stroke-opacity=".7" stroke-width="2"/>'
        '<path d="M182 117V139M175 123C175 120 178 119 182 119C186 119 189 120.5 189 123C189 127 175 127 175 132C175 135 178 136 182 136C186 136 189 135 189 132" stroke="#ffffff" stroke-width="2.8" stroke-linecap="round"/>'
        '</svg>'
    ),
    "trust": (
        '<svg class="hvr-bn-svg" viewBox="0 0 280 180" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
        '<defs>'
        '<linearGradient id="tg1" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#34d399" stop-opacity=".46"/><stop offset="100%" stop-color="#6366f1" stop-opacity=".3"/></linearGradient>'
        '<linearGradient id="tg2" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#34d399"/><stop offset="100%" stop-color="#059669"/></linearGradient>'
        '</defs>'
        '<circle cx="154" cy="92" r="70" stroke="#34d399" stroke-opacity=".22" stroke-width="1.5"/>'
        '<circle cx="154" cy="92" r="50" stroke="#818cf8" stroke-opacity=".3" stroke-width="1.5"/>'
        '<path d="M154 26L208 46V94C208 128 184 148 154 158C124 148 100 128 100 94V46L154 26Z" fill="url(#tg1)" stroke="#ffffff" stroke-opacity=".58" stroke-width="2"/>'
        '<circle cx="154" cy="90" r="26" fill="url(#tg2)" stroke="#ffffff" stroke-opacity=".7" stroke-width="2"/>'
        '<path d="M143 90L151 98L166 82" stroke="#ffffff" stroke-width="4.2" stroke-linecap="round" stroke-linejoin="round"/>'
        '<rect x="70" y="102" width="40" height="34" rx="8" fill="#ffffff" fill-opacity=".2" stroke="#ffffff" stroke-opacity=".48" stroke-width="1.5"/>'
        '<path d="M80 102V93C80 87 84 83 90 83C96 83 100 87 100 93V102" stroke="#a5b4fc" stroke-width="3.2" stroke-linecap="round"/>'
        '</svg>'
    ),
}

CSS_BUNDLE = """
:root {
  --main-width: 1180px;
  --nav-width: 1200px;
  --theme: #f8fafc;
  --entry: #ffffff;
  --primary: #0f172a;
  --secondary: #475569;
  --tertiary: #e2e8f0;
  --content: #1e293b;
  --border: #e2e8f0;
  --code-bg: #f1f5f9;
  --hvr-accent: #4f46e5;
  --hvr-accent-hover: #4338ca;
  --hvr-accent-soft: #eef2ff;
  --hvr-green: #059669;
  --hvr-green-hover: #047857;
  --hvr-green-soft: #ecfdf5;
  --hvr-sky: #0284c7;
  --hvr-sky-soft: #e0f2fe;
  --hvr-price-deal: #e11d48;
  --hvr-price-deal-soft: #fff1f2;
  --hvr-price-free: #059669;
  --hvr-price-was: #94a3b8;
  --hvr-amber: #b45309;
  --hvr-amber-soft: #fffbeb;
  --hvr-amber-border: #fde68a;
  --hvr-shadow: 0 1px 3px rgba(15, 23, 42, .06), 0 8px 20px -8px rgba(15, 23, 42, .08);
  --hvr-shadow-hover: 0 18px 36px -12px rgba(15, 23, 42, .18);
}
.dark {
  --theme: #090d16;
  --entry: #111827;
  --primary: #f8fafc;
  --secondary: #94a3b8;
  --tertiary: #1e293b;
  --content: #e2e8f0;
  --border: #1f2937;
  --code-bg: #161f32;
  --hvr-accent: #6366f1;
  --hvr-accent-hover: #818cf8;
  --hvr-accent-soft: rgba(99, 102, 241, .18);
  --hvr-green: #10b981;
  --hvr-green-hover: #34d399;
  --hvr-green-soft: rgba(16, 185, 129, .18);
  --hvr-sky: #38bdf8;
  --hvr-sky-soft: rgba(56, 189, 248, .16);
  --hvr-price-deal: #fb7185;
  --hvr-price-deal-soft: rgba(244, 63, 94, .18);
  --hvr-price-free: #34d399;
  --hvr-price-was: #64748b;
  --hvr-amber: #fbbf24;
  --hvr-amber-soft: rgba(245, 158, 11, .14);
  --hvr-amber-border: rgba(245, 158, 11, .38);
  --hvr-shadow: 0 2px 14px rgba(0, 0, 0, .38);
  --hvr-shadow-hover: 0 20px 38px -10px rgba(0, 0, 0, .62);
}
@keyframes hvrShimmer {
  0% { background-position: 0% 50%; }
  50% { background-position: 100% 50%; }
  100% { background-position: 0% 50%; }
}
@keyframes hvrRadarPulse {
  0%, 100% { box-shadow: 0 0 0 0 rgba(16, 185, 129, .5); transform: scale(1); }
  50% { box-shadow: 0 0 0 6px rgba(16, 185, 129, 0); transform: scale(1.12); }
}
body {
  font-family: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  background: var(--theme);
  color: var(--content);
  -webkit-font-smoothing: antialiased;
  top: 0 !important;
}
.goog-te-banner-frame.skiptranslate, iframe.skiptranslate { display: none !important; }
h1, h2, h3, .logo a, .hvr-hero-title, .hvr-title, .hvr-c-title, .hvr-ft-brand, .hvr-bn-title, .hvr-cat-name {
  font-family: "Plus Jakarta Sans", "Inter", sans-serif;
}
.main { max-width: calc(var(--main-width) + var(--gap) * 2); padding-bottom: 12px; }
footer.footer { display: none !important; }
body:has(.hvr-sec-banner) .page-header { display: none !important; }
.header {
  position: sticky; top: 0; z-index: 60;
  background: rgba(248, 250, 252, .94);
  backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px);
  border-bottom: 1px solid var(--border);
}
.dark .header { background: rgba(9, 13, 22, .92); }
.nav { max-width: calc(var(--nav-width) + var(--gap) * 2); line-height: 64px; }
.logo { display: inline-flex; align-items: center; }
.logo a {
  display: inline-flex; align-items: center; gap: 9px;
  font-size: 1.26rem !important; font-weight: 800 !important; letter-spacing: -0.03em;
  background: linear-gradient(120deg, #4f46e5, #059669, #2563eb, #4f46e5);
  background-size: 240% 240%;
  -webkit-background-clip: text; background-clip: text; color: transparent !important;
  animation: hvrShimmer 5s ease-in-out infinite;
}
.dark .logo a {
  background: linear-gradient(120deg, #818cf8, #34d399, #60a5fa, #818cf8);
  background-size: 240% 240%;
  -webkit-background-clip: text; background-clip: text;
}
.logo a::before {
  content: ""; width: 11px; height: 11px; border-radius: 50%;
  background: linear-gradient(135deg, #4f46e5, #10b981);
  flex-shrink: 0;
  animation: hvrRadarPulse 2.4s ease-in-out infinite;
}
.logo-switches { display: inline-flex !important; align-items: center !important; height: auto !important; line-height: 1 !important; gap: 8px; }
button#theme-toggle {
  display: inline-flex !important; align-items: center !important; justify-content: center !important;
  width: 38px !important; height: 38px !important; min-width: 38px !important; min-height: 38px !important;
  max-height: 38px !important; flex: 0 0 38px !important; margin: 0 0 0 10px !important; padding: 0 !important;
  line-height: 1 !important; border-radius: 50% !important; border: 1.5px solid #cbd5e1 !important;
  background: #ffffff !important; color: #0f172a !important;
  box-shadow: 0 2px 6px rgba(15, 23, 42, .08) !important; cursor: pointer;
  transition: transform .18s ease, border-color .18s ease, color .18s ease;
}
button#theme-toggle:hover { border-color: var(--hvr-accent) !important; color: var(--hvr-accent) !important; transform: scale(1.06); }
button#theme-toggle svg { width: 18px !important; height: 18px !important; stroke: currentColor; stroke-width: 2.2; }
.dark button#theme-toggle { background: #1e293b !important; border-color: #475569 !important; color: #fbbf24 !important; box-shadow: 0 2px 10px rgba(0, 0, 0, .45) !important; }
.dark button#theme-toggle:hover { border-color: #fbbf24 !important; }
.hvr-lang-sel {
  height: 36px; padding: 0 10px; border-radius: 10px; border: 1.5px solid #cbd5e1;
  background: #ffffff; color: #0f172a; font-size: .78rem; font-weight: 800;
  cursor: pointer; outline: none; line-height: 1;
  box-shadow: 0 2px 6px rgba(15, 23, 42, .06);
  transition: border-color .15s ease, color .15s ease;
}
.hvr-lang-sel:hover, .hvr-lang-sel:focus { border-color: var(--hvr-accent); color: var(--hvr-accent); }
.dark .hvr-lang-sel { background: #1e293b; border-color: #475569; color: #f8fafc; }
#menu { gap: 4px; }
#menu li + li { margin-inline-start: 4px !important; }
#menu a {
  font-size: .86rem; font-weight: 600; color: var(--secondary);
  padding: 6px 10px; border-radius: 9px; white-space: nowrap; transition: color .15s ease, background .15s ease;
}
#menu a:hover, #menu .active { color: var(--primary); background: var(--hvr-accent-soft); border-bottom: 0 !important; }
.post-content a[class*="hvr-"] { box-shadow: none !important; text-decoration: none !important; }
.post-content img.hvr-thumb, .post-content img.hvr-c-logo, .post-content img.hvr-hero-img,
.post-content img.hvr-plat-ico, .post-content img.hvr-st-logo, .post-content img.hvr-saas-logo { margin: 0 !important; }

/* Top Disclosure & Offer Breadcrumb */
.hvr-disclosure {
  display: flex; align-items: center; gap: 8px;
  padding: 10px 14px; margin: 4px 0 14px; border-radius: 12px;
  background: var(--hvr-accent-soft); border: 1px solid rgba(79, 70, 229, .2);
  font-size: .8rem; line-height: 1.45; color: var(--secondary);
}
.hvr-disclosure a { color: var(--hvr-accent) !important; font-weight: 700; text-decoration: underline !important; }
.hvr-offer-crumb {
  display: flex; flex-wrap: wrap; align-items: center; gap: 6px;
  font-size: .82rem; font-weight: 600; color: var(--secondary); margin: 4px 0 10px;
}
.hvr-offer-crumb a { color: var(--hvr-accent) !important; }

/* Section Visual Hero Banners */
.hvr-sec-banner {
  position: relative; overflow: hidden; border-radius: 22px;
  padding: 28px 30px; margin: 8px 0 22px; color: #ffffff;
  display: grid; grid-template-columns: minmax(0, 1.35fr) minmax(200px, .85fr);
  align-items: center; gap: 20px;
  border: 1px solid rgba(255, 255, 255, .14);
  box-shadow: 0 18px 38px -14px rgba(15, 23, 42, .42);
}
.hvr-bn-coupons { background: radial-gradient(circle at 85% 25%, rgba(16, 185, 129, .28), transparent 48%), linear-gradient(125deg, #0b1120 0%, #1e1b4b 54%, #0f3a3a 100%); }
.hvr-bn-ai_saas { background: radial-gradient(circle at 85% 25%, rgba(56, 189, 248, .3), transparent 48%), linear-gradient(125deg, #090d1f 0%, #312e81 52%, #0c4a6e 100%); }
.hvr-bn-courses { background: radial-gradient(circle at 85% 25%, rgba(14, 165, 233, .32), transparent 48%), linear-gradient(125deg, #081226 0%, #0f3d5e 52%, #065f46 100%); }
.hvr-bn-freebies { background: radial-gradient(circle at 85% 25%, rgba(52, 211, 153, .3), transparent 48%), linear-gradient(125deg, #07171f 0%, #064e3b 56%, #1e293b 100%); }
.hvr-bn-deals { background: radial-gradient(circle at 85% 25%, rgba(244, 63, 94, .28), transparent 48%), linear-gradient(125deg, #0b1120 0%, #1e1b4b 52%, #311033 100%); }
.hvr-bn-earn { background: radial-gradient(circle at 85% 25%, rgba(99, 102, 241, .32), transparent 48%), linear-gradient(125deg, #0b1120 0%, #172554 55%, #064e3b 100%); }
.hvr-bn-trust { background: radial-gradient(circle at 85% 25%, rgba(16, 185, 129, .28), transparent 48%), linear-gradient(125deg, #090d16 0%, #0f172a 55%, #065f46 100%); }
.hvr-bn-crumb { display: inline-flex; align-items: center; gap: 6px; font-size: .78rem; font-weight: 600; color: rgba(226, 232, 240, .8); margin-bottom: 10px; }
.hvr-bn-crumb a { color: #a5b4fc !important; }
.hvr-bn-live {
  display: inline-flex; align-items: center; gap: 7px; padding: 4px 11px; border-radius: 99px;
  background: rgba(16, 185, 129, .22); border: 1px solid rgba(52, 211, 153, .42);
  color: #6ee7b7; font-size: .76rem; font-weight: 700; margin-bottom: 10px; margin-left: 8px;
}
.hvr-bn-title {
  margin: 0 0 8px !important; font-size: clamp(1.55rem, 3vw, 2.25rem);
  font-weight: 800; line-height: 1.15; letter-spacing: -0.03em; color: #ffffff !important;
}
.hvr-bn-sub { margin: 0 0 14px !important; font-size: .95rem; line-height: 1.55; color: rgba(226, 232, 240, .88); max-width: 580px; }
.hvr-bn-stats { display: flex; flex-wrap: wrap; gap: 8px; }
.hvr-bn-stat {
  display: inline-flex; align-items: center; gap: 6px; padding: 5px 12px; border-radius: 10px;
  background: rgba(255, 255, 255, .12); border: 1px solid rgba(255, 255, 255, .18);
  backdrop-filter: blur(8px); font-size: .8rem; font-weight: 700; color: #f8fafc;
}
.hvr-bn-art { display: flex; align-items: center; justify-content: center; }
.hvr-bn-svg { width: 100%; max-width: 280px; height: auto; filter: drop-shadow(0 12px 24px rgba(0, 0, 0, .35)); }

/* Home Hero & Enlarged 6 Category Cards */
.hvr-hero-box {
  position: relative; border: 1px solid var(--border);
  border-radius: 24px; padding: 32px 28px; margin: 6px 0 28px;
  background: radial-gradient(circle at top right, rgba(79, 70, 229, .1), transparent 46%),
              radial-gradient(circle at bottom left, rgba(16, 185, 129, .1), transparent 46%),
              var(--entry);
  box-shadow: var(--hvr-shadow);
}
.hvr-pill-live {
  display: inline-flex; align-items: center; gap: 7px; padding: 5px 13px;
  border-radius: 99px; background: var(--hvr-green-soft); color: var(--hvr-green);
  font-size: .78rem; font-weight: 700; margin-bottom: 14px;
}
.hvr-pulse { width: 7px; height: 7px; border-radius: 50%; background: var(--hvr-green); animation: hvrRadarPulse 2.4s ease-in-out infinite; }
.hvr-hero-title {
  margin: 0 0 10px !important; font-size: clamp(1.7rem, 3.2vw, 2.55rem);
  font-weight: 800; line-height: 1.15; letter-spacing: -0.035em; color: var(--primary); max-width: 820px;
}
.hvr-hero-title span {
  background: linear-gradient(120deg, #4f46e5, #059669, #2563eb); background-size: 200% 200%;
  -webkit-background-clip: text; background-clip: text; color: transparent;
  animation: hvrShimmer 6s ease-in-out infinite;
}
.hvr-hero-sub { margin: 0 0 22px !important; color: var(--secondary); font-size: 1rem; line-height: 1.58; max-width: 670px; }
.hvr-search-wrap { position: relative; display: flex; flex-wrap: wrap; gap: 12px; align-items: center; margin-bottom: 24px; }
.hvr-search-box { position: relative; flex: 1; min-width: 240px; max-width: 540px; }
.hvr-input {
  width: 100%; box-sizing: border-box; padding: 13px 16px;
  border: 1.5px solid var(--border); border-radius: 12px;
  background: var(--theme); color: var(--primary); font-size: .95rem; outline: none;
  transition: border-color .15s ease, box-shadow .15s ease;
}
.hvr-input:focus { border-color: var(--hvr-accent); box-shadow: 0 0 0 3px var(--hvr-accent-soft); }
.hvr-search-drop {
  position: absolute; top: calc(100% + 6px); left: 0; right: 0; z-index: 80;
  background: var(--entry); border: 1px solid var(--border); border-radius: 14px;
  box-shadow: 0 18px 40px -10px rgba(15, 23, 42, .24);
  max-height: 360px; overflow-y: auto; display: none; padding: 6px;
}
.hvr-search-drop.open { display: block; }
.hvr-s-item {
  display: flex; justify-content: space-between; align-items: center; gap: 10px;
  padding: 10px 12px; border-radius: 10px; color: var(--primary) !important;
  transition: background .12s ease;
}
.hvr-s-item:hover { background: var(--hvr-accent-soft); }
.hvr-s-title { font-size: .88rem; font-weight: 700; line-height: 1.3; }
.hvr-s-sub { font-size: .76rem; color: var(--secondary); margin-top: 2px; }
.hvr-s-pill { padding: 3px 8px; border-radius: 99px; font-size: .7rem; font-weight: 700; white-space: nowrap; background: var(--code-bg); color: var(--primary); }
.hvr-meta-strip { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; font-size: .85rem; color: var(--secondary); }
.hvr-saved-pill {
  display: inline-flex; align-items: center; gap: 6px; padding: 8px 14px;
  border-radius: 10px; border: 1.5px solid var(--border); background: var(--theme);
  color: var(--primary); font-size: .84rem; font-weight: 700; cursor: pointer;
}
.hvr-saved-pill:hover { border-color: var(--hvr-accent); color: var(--hvr-accent); }
.hvr-tg-pill {
  display: inline-flex; align-items: center; gap: 6px; padding: 8px 14px;
  border-radius: 10px; background: #0088cc; color: #ffffff !important;
  font-size: .84rem; font-weight: 700; transition: opacity .15s ease, transform .15s ease;
}
.hvr-tg-pill:hover { opacity: .92; transform: translateY(-1px); }

/* Enlarged 6 Category Showcase Grid */
.hvr-cat-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px; margin-top: 22px; }
.hvr-cat-card {
  display: flex; flex-direction: column; overflow: hidden;
  border-radius: 20px; border: 1.5px solid var(--border); background: var(--entry);
  color: var(--primary) !important; box-shadow: var(--hvr-shadow);
  transition: transform .18s ease, border-color .18s ease, box-shadow .18s ease;
}
.hvr-cat-card:hover { transform: translateY(-4px); border-color: var(--hvr-accent); box-shadow: var(--hvr-shadow-hover); }
.hvr-cat-vis {
  position: relative; height: 108px; padding: 14px 16px;
  display: flex; align-items: center; justify-content: space-between;
  color: #ffffff; overflow: hidden;
}
.hvr-cat-vis svg { width: 104px; height: 80px; flex-shrink: 0; filter: drop-shadow(0 8px 16px rgba(0, 0, 0, .35)); }
.hvr-cat-vis-badge {
  position: absolute; top: 12px; right: 12px;
  padding: 5px 11px; border-radius: 99px;
  background: rgba(255, 255, 255, .2); border: 1px solid rgba(255, 255, 255, .28);
  font-size: .78rem; font-weight: 800; color: #ffffff; backdrop-filter: blur(8px);
}
.hvr-cat-body { padding: 15px 18px 17px; display: flex; flex-direction: column; flex: 1; gap: 5px; }
.hvr-cat-name { font-weight: 800; font-size: 1.12rem; line-height: 1.25; color: var(--primary); }
.hvr-cat-desc { font-size: .84rem; color: var(--secondary); line-height: 1.45; }
.hvr-cat-go { margin-top: auto; padding-top: 8px; font-size: .83rem; font-weight: 800; color: var(--hvr-accent); display: inline-flex; align-items: center; gap: 4px; }

/* Section Headers */
.hvr-sec-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin: 36px 0 18px; }
.hvr-sec-head h2 {
  display: inline-flex; align-items: center; gap: 10px;
  margin: 0 !important; font-size: 1.4rem; font-weight: 800; letter-spacing: -0.025em; color: var(--primary);
}
.hvr-sec-head h2::before { content: ""; width: 5px; height: 22px; border-radius: 99px; background: linear-gradient(180deg, #4f46e5, #059669); flex-shrink: 0; }
.hvr-sec-link {
  display: inline-flex; align-items: center; gap: 5px; font-size: .86rem; font-weight: 700;
  color: var(--hvr-accent) !important; padding: 8px 14px; border-radius: 10px;
  background: var(--hvr-accent-soft); white-space: nowrap; transition: opacity .15s ease;
}
.hvr-sec-link:hover { opacity: .85; }

/* Store Strip */
.hvr-store-strip { display: flex; gap: 10px; overflow-x: auto; padding: 2px 2px 10px; margin: 0 0 14px; scrollbar-width: thin; }
.hvr-st-card {
  flex: 0 0 auto; display: inline-flex; align-items: center; gap: 10px;
  padding: 10px 14px; border-radius: 14px; border: 1.5px solid var(--border);
  background: var(--entry); color: var(--primary); cursor: pointer;
  box-shadow: var(--hvr-shadow); transition: all .15s ease;
}
.hvr-st-card:hover { border-color: var(--hvr-accent); transform: translateY(-1px); }
.hvr-st-card.active { border-color: var(--hvr-accent); background: var(--hvr-accent-soft); }
.hvr-st-logo-box {
  width: 36px; height: 36px; border-radius: 9px; background: #ffffff;
  border: 1px solid #e2e8f0; display: inline-flex; align-items: center; justify-content: center; padding: 3px; flex-shrink: 0;
}
.hvr-st-logo { max-width: 28px; max-height: 28px; object-fit: contain; display: block; }
.hvr-st-meta { display: flex; flex-direction: column; text-align: left; }
.hvr-st-name { font-size: .86rem; font-weight: 800; line-height: 1.2; color: var(--primary); }
.hvr-st-cnt { font-size: .74rem; font-weight: 600; color: var(--secondary); }

/* Solid Sidebar & Prominent Filter Toolbar */
.hvr-layout { display: grid; grid-template-columns: 268px minmax(0, 1fr); gap: 22px; align-items: start; margin-top: 8px; }
.hvr-sidebar {
  position: sticky; top: 80px; background: var(--entry) !important;
  color: var(--content); border: 1px solid var(--border); border-radius: 18px;
  padding: 18px; box-shadow: var(--hvr-shadow);
}
.hvr-sb-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px; padding-bottom: 10px; border-bottom: 1px solid var(--border); }
.hvr-sb-title { font-family: "Plus Jakarta Sans", sans-serif; font-size: 1.05rem; font-weight: 800; color: var(--primary); margin: 0; }
.hvr-sb-reset { background: transparent; border: 0; color: var(--hvr-accent); font-size: .82rem; font-weight: 700; cursor: pointer; padding: 4px 6px; }
.hvr-sb-close { display: none; background: var(--code-bg); border: 1px solid var(--border); border-radius: 9px; width: 34px; height: 34px; font-size: 1rem; font-weight: 700; color: var(--primary); cursor: pointer; }
.hvr-fg { margin-bottom: 16px; }
.hvr-fg:last-child { margin-bottom: 0; }
.hvr-fg-label { display: block; font-size: .75rem; font-weight: 800; text-transform: uppercase; letter-spacing: .05em; color: var(--secondary); margin-bottom: 8px; }
.hvr-chip-group { display: flex; flex-wrap: wrap; gap: 6px; }
.hvr-chip {
  padding: 7px 11px; border-radius: 9px; border: 1px solid var(--border);
  background: var(--theme); color: var(--content); font-size: .81rem; font-weight: 600;
  cursor: pointer; transition: all .14s ease;
}
.hvr-chip:hover { border-color: var(--hvr-accent); color: var(--hvr-accent); }
.hvr-chip.active { background: var(--hvr-accent); border-color: var(--hvr-accent); color: #ffffff; }
.hvr-store-list { display: flex; flex-direction: column; gap: 5px; max-height: 240px; overflow-y: auto; }
.hvr-store-opt {
  display: flex; justify-content: space-between; align-items: center; gap: 8px;
  width: 100%; padding: 8px 10px; border-radius: 10px; border: 1px solid transparent;
  background: transparent; color: var(--content); font-size: .84rem; font-weight: 600;
  cursor: pointer; text-align: left; transition: background .12s ease;
}
.hvr-store-opt:hover { background: var(--code-bg); }
.hvr-store-opt.active { background: var(--hvr-accent-soft); border-color: rgba(79, 70, 229, .3); color: var(--hvr-accent); }
.hvr-store-opt-l { display: inline-flex; align-items: center; gap: 8px; min-width: 0; }
.hvr-store-cnt { font-size: .74rem; padding: 2px 8px; border-radius: 99px; background: var(--code-bg); color: var(--secondary); }
.hvr-store-opt.active .hvr-store-cnt { background: var(--hvr-accent); color: #ffffff; }
.hvr-toggle-row {
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
  padding: 10px 12px; border-radius: 10px; border: 1px solid var(--border);
  background: var(--theme); color: var(--primary); font-size: .84rem; font-weight: 600; cursor: pointer;
}
.hvr-select {
  width: 100%; padding: 10px 12px; border-radius: 10px; border: 1.5px solid var(--border);
  background: var(--theme); color: var(--primary); font-size: .86rem; font-weight: 600;
}
.hvr-calc-det { margin-top: 16px; border: 1px solid var(--border); border-radius: 12px; background: var(--theme); padding: 11px 12px; }
.hvr-calc-det summary { font-size: .84rem; font-weight: 800; color: var(--primary); cursor: pointer; list-style: none; display: flex; justify-content: space-between; align-items: center; }
.hvr-calc-det summary::after { content: "▾"; color: var(--secondary); }
.hvr-calc-det[open] summary::after { content: "▴"; }

.hvr-toolbar {
  display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
  gap: 10px; margin-bottom: 16px; padding: 11px 14px;
  background: var(--entry); border: 1px solid var(--border); border-radius: 15px;
  box-shadow: var(--hvr-shadow);
}
.hvr-tb-left { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.hvr-mob-filter-btn {
  display: none; align-items: center; gap: 8px; padding: 10px 16px;
  border-radius: 11px; border: 0; background: var(--hvr-accent); color: #ffffff !important;
  font-size: .92rem; font-weight: 800; cursor: pointer;
  box-shadow: 0 4px 14px rgba(79, 70, 229, .28); transition: transform .15s ease, background .15s ease;
}
.hvr-mob-filter-btn:hover { background: var(--hvr-accent-hover); transform: translateY(-1px); }
.hvr-f-badge {
  display: inline-flex; align-items: center; justify-content: center;
  min-width: 20px; height: 20px; padding: 0 6px; border-radius: 99px;
  background: #10b981; color: #ffffff; font-size: .74rem; font-weight: 800;
}
.hvr-preset-bar { display: flex; flex-wrap: wrap; gap: 6px; }
.hvr-preset {
  padding: 7px 12px; border-radius: 99px; border: 1.5px solid var(--border);
  background: var(--theme); color: var(--content); font-size: .8rem; font-weight: 700;
  cursor: pointer; transition: all .14s ease;
}
.hvr-preset:hover { border-color: var(--hvr-accent); color: var(--hvr-accent); }
.hvr-preset.active { background: var(--hvr-accent); border-color: var(--hvr-accent); color: #ffffff; }
.hvr-count-txt { font-size: .84rem; font-weight: 700; color: var(--secondary); white-space: nowrap; }
.hvr-drawer-bg {
  display: none; position: fixed; inset: 0; background: rgba(15, 23, 42, .62);
  backdrop-filter: blur(4px); -webkit-backdrop-filter: blur(4px); z-index: 990;
}
.hvr-drawer-bg.open { display: block; }

/* Real Platform Logo Pills & Topic Badges */
.hvr-plat-row { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-bottom: 8px; }
.hvr-plat-pill {
  display: inline-flex; align-items: center; gap: 5px;
  padding: 3px 8px 3px 4px; border-radius: 8px;
  background: var(--code-bg); border: 1px solid var(--border);
  color: var(--content); font-size: .74rem; font-weight: 700; max-width: 100%;
}
.hvr-plat-ico-wrap {
  width: 18px; height: 18px; border-radius: 5px; background: #ffffff;
  border: 1px solid #e2e8f0; display: inline-flex; align-items: center; justify-content: center;
  padding: 1px; flex-shrink: 0;
}
.hvr-plat-ico { width: 14px; height: 14px; object-fit: contain; display: block; }
.hvr-topic-pill {
  display: inline-flex; align-items: center; padding: 3px 8px; border-radius: 8px;
  background: var(--hvr-sky-soft); color: var(--hvr-sky); font-size: .72rem; font-weight: 800;
}
.hvr-rating-pill {
  display: inline-flex; align-items: center; gap: 3px; padding: 3px 8px; border-radius: 8px;
  background: var(--hvr-amber-soft); color: var(--hvr-amber);
  border: 1px solid var(--hvr-amber-border); font-size: .72rem; font-weight: 800;
  letter-spacing: .01em;
}
.hvr-exp-pill {
  display: inline-flex; align-items: center; gap: 3px; padding: 3px 8px; border-radius: 8px;
  background: var(--hvr-price-deal-soft); color: var(--hvr-price-deal); font-size: .72rem; font-weight: 800;
}
.hvr-meta-line {
  display: flex; flex-wrap: wrap; align-items: center; gap: 8px;
  font-size: .78rem; font-weight: 600; color: var(--secondary); margin: 0 0 10px;
}

/* Offer, Course & AI/SaaS Cards */
.hvr-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 18px; margin: 0 0 22px; }
.hvr-card {
  display: flex; flex-direction: column; overflow: hidden; border: 1px solid var(--border);
  border-radius: 18px; background: var(--entry); box-shadow: var(--hvr-shadow);
  transition: transform .18s ease, box-shadow .18s ease, border-color .18s ease;
}
.hvr-card:hover { transform: translateY(-3px); box-shadow: var(--hvr-shadow-hover); border-color: rgba(79, 70, 229, .4); }
.hvr-media-wrap { position: relative; width: 100%; aspect-ratio: 16 / 9; max-height: 215px; overflow: hidden; background: #0f172a; }
.hvr-media-link { display: block; width: 100%; height: 100%; }
.hvr-thumb { width: 100%; height: 100%; object-fit: cover; object-position: center; display: block; border-radius: 0 !important; transition: transform .28s ease; }
.hvr-card:hover .hvr-thumb { transform: scale(1.03); }
.hvr-saas-media {
  width: 100%; height: 100%; display: flex; flex-direction: column; align-items: center;
  justify-content: center; gap: 8px; padding: 16px; box-sizing: border-box;
  background: radial-gradient(circle at 80% 20%, rgba(56, 189, 248, .28), transparent 52%),
              linear-gradient(135deg, #0f172a 0%, #312e81 55%, #0f3a3a 100%);
}
.hvr-saas-logo-tile {
  background: #ffffff; border-radius: 14px; padding: 10px 18px;
  box-shadow: 0 8px 22px rgba(0, 0, 0, .28); display: inline-flex; align-items: center; justify-content: center;
  max-width: 78%; height: 48px;
}
.hvr-saas-logo { max-height: 32px; max-width: 150px; object-fit: contain; display: block; }
.hvr-fallback {
  width: 100%; height: 100%; display: flex; flex-direction: column; align-items: center;
  justify-content: center; text-align: center; padding: 16px; color: #fff; box-sizing: border-box;
}
.hvr-fb-freebie { background: linear-gradient(135deg, #065f46, #10b981); }
.hvr-fb-deal { background: linear-gradient(135deg, #1e3a8a, #4f46e5); }
.hvr-fb-course { background: linear-gradient(135deg, #0c4a6e, #059669); }
.hvr-fb-software { background: linear-gradient(135deg, #312e81, #0284c7); }
.hvr-fb-coupon { background: linear-gradient(135deg, #312e81, #7c3aed); }
.hvr-fb-store { font-size: 1.05rem; font-weight: 800; max-width: 90%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.hvr-fb-tag { margin-top: 6px; padding: 3px 10px; border-radius: 99px; background: rgba(255, 255, 255, .2); font-size: .74rem; font-weight: 700; }
.hvr-media-badges { position: absolute; bottom: 8px; left: 8px; display: flex; flex-wrap: wrap; gap: 5px; pointer-events: none; }
.hvr-badge {
  display: inline-flex; align-items: center; padding: 3px 9px; border-radius: 8px;
  font-size: .7rem; font-weight: 800; letter-spacing: .02em;
  backdrop-filter: blur(8px); -webkit-backdrop-filter: blur(8px);
  box-shadow: 0 2px 8px rgba(0, 0, 0, .28);
}
.hvr-free { background: rgba(5, 150, 105, .94); color: #fff; }
.hvr-low { background: rgba(79, 70, 229, .94); color: #fff; }
.hvr-warn { background: rgba(217, 119, 6, .94); color: #fff; }
.hvr-sky-b { background: rgba(2, 132, 199, .94); color: #fff; }
.hvr-bm-float {
  position: absolute; top: 8px; right: 8px; width: 32px; height: 32px;
  border-radius: 99px; border: 1px solid rgba(255, 255, 255, .3);
  background: rgba(15, 23, 42, .68); color: #ffffff;
  backdrop-filter: blur(8px); -webkit-backdrop-filter: blur(8px);
  display: inline-flex; align-items: center; justify-content: center;
  cursor: pointer; font-size: .92rem; transition: transform .15s ease, background .15s ease;
}
.hvr-bm-float:hover { transform: scale(1.08); background: rgba(15, 23, 42, .88); }
.hvr-bm-float.saved { background: #ef4444; border-color: #ef4444; color: #ffffff; }
.hvr-body { padding: 15px 16px 16px; display: flex; flex-direction: column; flex: 1; }
.hvr-title-link { color: var(--primary) !important; display: block; margin-bottom: 10px; }
.hvr-title {
  margin: 0 !important; font-size: .99rem; font-weight: 700; line-height: 1.38; min-height: 2.76em;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
}
.hvr-title-link:hover .hvr-title { color: var(--hvr-accent); }
.hvr-card-foot { margin-top: auto; padding-top: 12px; border-top: 1px solid var(--border); display: flex; flex-direction: column; gap: 10px; }
.hvr-price-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: nowrap; }
.hvr-price { margin: 0 !important; display: inline-flex; align-items: baseline; gap: 7px; white-space: nowrap; }
.hvr-price-deal { font-family: "Plus Jakarta Sans", sans-serif; font-size: 1.22rem; font-weight: 800; color: var(--hvr-price-deal); letter-spacing: -0.02em; }
.hvr-price-free { font-family: "Plus Jakarta Sans", sans-serif; font-size: 1.02rem; font-weight: 800; color: var(--hvr-price-free); background: var(--hvr-green-soft); padding: 3px 9px; border-radius: 8px; }
.hvr-price-was { font-size: .83rem; font-weight: 600; color: var(--hvr-price-was); text-decoration: line-through; }
.hvr-save-tag { padding: 3px 8px; border-radius: 8px; background: var(--hvr-price-deal-soft); color: var(--hvr-price-deal); font-size: .74rem; font-weight: 800; white-space: nowrap; }
.hvr-save-tag-free { background: var(--hvr-green-soft); color: var(--hvr-price-free); }
.hvr-card-actions { display: flex; align-items: center; gap: 7px; }
.hvr-card-cta { flex: 1; }
.hvr-card-reveal { flex: 1; min-width: 0 !important; }

/* Visual Coupon Cards */
.hvr-coupon-list { display: flex; flex-direction: column; gap: 14px; margin: 0 0 22px; }
.hvr-coupon-row {
  display: grid; grid-template-columns: 205px minmax(0, 1fr) auto;
  align-items: center; gap: 18px; padding: 14px 18px;
  border: 1.5px solid var(--border); border-radius: 18px;
  background: var(--entry); box-shadow: var(--hvr-shadow);
  transition: transform .15s ease, border-color .15s ease, box-shadow .15s ease;
}
.hvr-coupon-row:hover { transform: translateY(-2px); border-color: rgba(79, 70, 229, .45); box-shadow: var(--hvr-shadow-hover); }
.hvr-coupon-top { border-color: rgba(79, 70, 229, .42); }
.hvr-c-visual {
  display: flex; align-items: center; gap: 10px; padding: 10px;
  border-radius: 14px; border: 1px solid var(--border);
  background: linear-gradient(135deg, var(--theme) 0%, var(--hvr-accent-soft) 100%);
  min-height: 76px; box-sizing: border-box;
}
.hvr-c-img-box {
  width: 68px; height: 56px; border-radius: 11px; background: #ffffff;
  border: 1px solid #e2e8f0; display: flex; align-items: center; justify-content: center;
  padding: 6px; flex-shrink: 0; box-shadow: 0 2px 6px rgba(15, 23, 42, .06);
}
.hvr-c-logo { max-width: 100%; max-height: 100%; object-fit: contain; display: block; }
.hvr-c-disc-col { display: flex; flex-direction: column; align-items: flex-start; justify-content: center; min-width: 0; }
.hvr-c-disc-badge {
  display: inline-flex; align-items: center; justify-content: center;
  padding: 4px 9px; border-radius: 9px; background: var(--hvr-price-deal); color: #ffffff;
  font-family: "Plus Jakarta Sans", sans-serif; font-size: .96rem; font-weight: 800;
  line-height: 1.1; white-space: nowrap; box-shadow: 0 3px 10px rgba(225, 29, 72, .24);
}
.hvr-coupon-top .hvr-c-disc-badge { background: var(--hvr-accent); box-shadow: 0 3px 10px rgba(79, 70, 229, .28); }
.hvr-c-sub { margin-top: 5px; font-size: .67rem; font-weight: 800; letter-spacing: .04em; text-transform: uppercase; color: var(--secondary); }
.hvr-c-mid { min-width: 0; }
.hvr-c-top { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-bottom: 6px; }
.hvr-c-store { font-size: .84rem; font-weight: 800; color: var(--primary); }
.hvr-verified-pill { display: inline-flex; align-items: center; gap: 4px; padding: 2px 8px; border-radius: 99px; background: var(--hvr-green-soft); color: var(--hvr-green); font-size: .71rem; font-weight: 700; }
.hvr-top-pill { display: inline-flex; align-items: center; gap: 3px; padding: 2px 8px; border-radius: 99px; background: var(--hvr-accent); color: #ffffff; font-size: .7rem; font-weight: 800; }
.hvr-fp-pill { display: inline-flex; align-items: center; padding: 2px 8px; border-radius: 99px; background: var(--hvr-amber-soft); color: var(--hvr-amber); border: 1px solid var(--hvr-amber-border); font-size: .7rem; font-weight: 700; }
.hvr-c-title-link { color: var(--primary) !important; display: block; }
.hvr-c-title { margin: 0 !important; font-size: 1.05rem; font-weight: 700; line-height: 1.35; color: var(--primary); }
.hvr-c-title-link:hover .hvr-c-title { color: var(--hvr-accent); }
.hvr-c-meta { margin-top: 5px; font-size: .78rem; color: var(--secondary); display: flex; flex-wrap: wrap; gap: 10px; }
.hvr-c-right { display: flex; align-items: center; gap: 7px; }
.hvr-reveal-btn {
  display: inline-flex; align-items: stretch; padding: 0;
  border: 1.5px dashed var(--hvr-accent); border-radius: 12px;
  background: var(--hvr-accent-soft); cursor: pointer; overflow: hidden;
  min-width: 184px; transition: transform .15s ease, box-shadow .15s ease;
}
.hvr-reveal-btn:hover { transform: translateY(-1px); box-shadow: 0 6px 16px rgba(79, 70, 229, .26); }
.hvr-reveal-label {
  flex: 1; display: flex; align-items: center; justify-content: center;
  padding: 10px 12px; background: var(--hvr-accent); color: #ffffff;
  font-size: .84rem; font-weight: 800; white-space: nowrap;
}
.hvr-reveal-btn:hover .hvr-reveal-label { background: var(--hvr-accent-hover); }
.hvr-reveal-peek {
  display: flex; align-items: center; justify-content: center; padding: 10px 10px;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: .78rem;
  font-weight: 800; color: var(--hvr-accent); letter-spacing: .04em; background: transparent;
}
.hvr-reveal-btn.is-revealed { border-style: solid; border-color: var(--hvr-green); background: var(--hvr-green-soft); }
.hvr-reveal-btn.is-revealed .hvr-reveal-label { background: var(--hvr-green); width: 100%; }
.hvr-reveal-btn.is-revealed .hvr-reveal-peek { display: none; }

/* Buttons, Boxes, Earn, Trust, Offer Detail, Footer */
.hvr-btn {
  display: inline-flex; align-items: center; justify-content: center; gap: 5px;
  padding: 10px 15px; border-radius: 11px; background: var(--hvr-accent);
  color: #ffffff !important; font-size: .85rem; font-weight: 700;
  border: 0; cursor: pointer; white-space: nowrap; transition: background .15s ease, transform .15s ease;
}
.hvr-btn:hover { background: var(--hvr-accent-hover); }
.hvr-btn-green { background: var(--hvr-green); }
.hvr-btn-green:hover { background: var(--hvr-green-hover); }
.hvr-btn-alt { background: transparent; color: var(--primary) !important; border: 1.5px solid var(--border); font-weight: 600; }
.hvr-btn-alt:hover { background: var(--code-bg); }
.hvr-btn-sq {
  width: 38px; height: 38px; padding: 0; border-radius: 11px;
  border: 1.5px solid var(--border); background: var(--theme); color: var(--secondary);
  display: inline-flex; align-items: center; justify-content: center; cursor: pointer; font-size: .92rem;
  transition: all .14s ease;
}
.hvr-btn-sq:hover { border-color: var(--hvr-accent); color: var(--hvr-accent); background: var(--hvr-accent-soft); }
.hvr-btn-sq.saved { background: #ef4444; border-color: #ef4444; color: #ffffff; }
.hvr-btn-copied { background: var(--hvr-green) !important; color: #fff !important; border-color: var(--hvr-green) !important; }
.hvr-box { border: 1px solid var(--border); border-radius: 18px; padding: 20px 22px; margin: 16px 0; background: var(--entry); box-shadow: var(--hvr-shadow); }
.hvr-box h3 { margin: 0 0 12px !important; font-size: 1.08rem; font-weight: 800; color: var(--primary); }
.hvr-bar { display: flex; flex-wrap: wrap; gap: 10px; margin: 12px 0; align-items: center; }
.hvr-muted { color: var(--secondary); font-size: .84rem; }
.hvr-load-wrap { display: flex; justify-content: center; margin: 22px 0 8px; }
.hvr-ad { margin: 20px 0; text-align: center; }
.hvr-earn-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px; margin: 14px 0 22px; }
.hvr-earn-head { padding: 20px 22px; color: #ffffff; display: flex; flex-direction: column; gap: 12px; }
.hvr-earn-head-top { display: flex; justify-content: space-between; align-items: center; gap: 10px; }
.hvr-earn-brand { display: inline-flex; align-items: center; gap: 10px; }
.hvr-earn-logo-box { width: 38px; height: 38px; border-radius: 10px; background: #ffffff; display: inline-flex; align-items: center; justify-content: center; padding: 4px; box-shadow: 0 4px 12px rgba(0, 0, 0, .2); }
.hvr-earn-logo-box img { width: 26px; height: 26px; object-fit: contain; display: block; margin: 0 !important; }
.hvr-earn-name { font-family: "Plus Jakarta Sans", sans-serif; font-size: 1.32rem; font-weight: 800; margin: 0; color: #ffffff; }
.hvr-earn-pills { display: flex; flex-wrap: wrap; gap: 6px; }
.hvr-earn-pill { display: inline-flex; align-items: center; gap: 5px; padding: 4px 10px; border-radius: 99px; background: rgba(255, 255, 255, .18); font-size: .73rem; font-weight: 700; color: #ffffff; }
.hvr-earn-pill img { width: 13px; height: 13px; object-fit: contain; background: #fff; border-radius: 3px; padding: 1px; margin: 0 !important; }
.hvr-steps { list-style: none; padding: 0 !important; margin: 12px 0 16px !important; display: flex; flex-direction: column; gap: 9px; }
.hvr-steps li { display: flex; align-items: flex-start; gap: 10px; font-size: .88rem; line-height: 1.45; color: var(--content); }
.hvr-step-num { width: 22px; height: 22px; border-radius: 99px; flex-shrink: 0; background: var(--hvr-accent-soft); color: var(--hvr-accent); font-size: .74rem; font-weight: 800; display: inline-flex; align-items: center; justify-content: center; margin-top: 1px; }
.hvr-skip-box { border: 1px solid var(--hvr-amber-border); background: var(--hvr-amber-soft); border-radius: 18px; padding: 20px 22px; margin: 20px 0; }
.hvr-skip-box h3 { margin: 0 0 12px !important; color: var(--hvr-amber); font-size: 1.08rem; font-weight: 800; }
.hvr-skip-list { list-style: none; padding: 0 !important; margin: 0 !important; display: flex; flex-direction: column; gap: 10px; }
.hvr-skip-list li { font-size: .9rem; line-height: 1.5; color: var(--content); }
.hvr-trust-hero { border: 1px solid var(--border); border-radius: 18px; padding: 22px 24px; margin: 14px 0 22px; background: linear-gradient(135deg, var(--hvr-accent-soft), var(--hvr-green-soft)); }
.hvr-trust-hero h2 { margin: 0 0 8px !important; font-size: 1.28rem; font-weight: 800; color: var(--primary); }
.hvr-trust-hero p { margin: 0 !important; font-size: .95rem; line-height: 1.6; color: var(--content); }
.hvr-rules-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; margin: 14px 0 24px; }
.hvr-rule-card { border: 1px solid var(--border); border-radius: 16px; padding: 18px 20px; background: var(--entry); box-shadow: var(--hvr-shadow); }
.hvr-rule-num { display: inline-flex; align-items: center; justify-content: center; width: 28px; height: 28px; border-radius: 9px; margin-bottom: 10px; background: var(--hvr-accent-soft); color: var(--hvr-accent); font-family: "Plus Jakarta Sans", sans-serif; font-size: .85rem; font-weight: 800; }
.hvr-rule-card h3 { margin: 0 0 6px !important; font-size: 1.02rem; font-weight: 800; color: var(--primary); }
.hvr-rule-card p { margin: 0 !important; font-size: .88rem; line-height: 1.55; color: var(--secondary); }
.hvr-hero-offer { margin: 14px 0 20px; border-radius: 18px; overflow: hidden; border: 1px solid var(--border); background: var(--entry); box-shadow: var(--hvr-shadow); }
.hvr-hero-img { width: 100%; max-height: 320px; object-fit: cover; display: block; }
.hvr-hero-coupon-banner { padding: 32px 20px; display: flex; align-items: center; justify-content: center; gap: 16px; background: linear-gradient(135deg, var(--hvr-accent-soft), var(--hvr-green-soft)); }
.hvr-hero-coupon-banner img { max-height: 54px; max-width: 180px; object-fit: contain; background: #ffffff; padding: 10px 18px; border-radius: 12px; box-shadow: var(--hvr-shadow); }
.hvr-spec-table { width: 100%; border-collapse: collapse; margin: 16px 0; border-radius: 14px; overflow: hidden; border: 1px solid var(--border); background: var(--entry); }
.hvr-spec-table th, .hvr-spec-table td { padding: 11px 14px; text-align: left; border-bottom: 1px solid var(--border); font-size: .9rem; }
.hvr-spec-table th { width: 34%; color: var(--secondary); font-weight: 600; background: var(--code-bg); }
.hvr-spec-table tr:last-child th, .hvr-spec-table tr:last-child td { border-bottom: 0; }
.hvr-footer { margin-top: 48px; border-top: 1px solid var(--border); padding: 34px 0 24px; }
.hvr-ft-grid { display: grid; grid-template-columns: 1.4fr 1fr 1fr; gap: 26px; margin-bottom: 24px; }
.hvr-ft-brand { display: inline-flex; align-items: center; gap: 8px; font-size: 1.15rem; font-weight: 800; background: linear-gradient(120deg, #4f46e5, #059669, #2563eb); background-size: 200% 200%; -webkit-background-clip: text; background-clip: text; color: transparent; animation: hvrShimmer 6s ease-in-out infinite; margin-bottom: 8px; }
.hvr-ft-text { font-size: .84rem; line-height: 1.6; color: var(--secondary); margin: 0; }
.hvr-ft-head { font-family: "Plus Jakarta Sans", sans-serif; font-size: .82rem; font-weight: 800; text-transform: uppercase; letter-spacing: .06em; color: var(--primary); margin: 0 0 10px; }
.hvr-ft-links { list-style: none; padding: 0 !important; margin: 0 !important; display: flex; flex-direction: column; gap: 7px; }
.hvr-ft-links a { font-size: .85rem; font-weight: 600; color: var(--secondary) !important; }
.hvr-ft-links a:hover { color: var(--hvr-accent) !important; }
.hvr-ft-badges { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }
.hvr-ft-badge { padding: 4px 10px; border-radius: 99px; background: var(--code-bg); color: var(--secondary); font-size: .74rem; font-weight: 700; }
.hvr-ft-bottom { padding-top: 16px; border-top: 1px solid var(--border); display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 10px; font-size: .79rem; color: var(--secondary); }
.hvr-toast { position: fixed; bottom: 22px; left: 50%; transform: translateX(-50%) translateY(20px); background: #0f172a; color: #ffffff; padding: 10px 18px; border-radius: 12px; font-size: .84rem; font-weight: 700; box-shadow: 0 12px 28px rgba(0, 0, 0, .28); opacity: 0; pointer-events: none; transition: opacity .2s ease, transform .2s ease; z-index: 1200; }
.hvr-toast.show { opacity: 1; transform: translateX(-50%) translateY(0); }
.hvr-modal-bg { display: none; position: fixed; inset: 0; background: rgba(15, 23, 42, .58); backdrop-filter: blur(4px); z-index: 1100; align-items: center; justify-content: center; padding: 16px; }
.hvr-modal-bg.open { display: flex; }
.hvr-modal { width: 100%; max-width: 520px; max-height: 78vh; overflow-y: auto; background: var(--entry); border: 1px solid var(--border); border-radius: 20px; padding: 20px 22px; box-shadow: 0 24px 48px rgba(0, 0, 0, .3); }
.hvr-hidden { display: none !important; }
@media (max-width: 1024px) {
  .hvr-layout { grid-template-columns: 1fr; }
  .hvr-sidebar {
    position: fixed; top: 0; left: 0; bottom: 0; width: 310px; max-width: 86vw;
    z-index: 1000; background: var(--entry) !important;
    border-radius: 0 20px 20px 0; border-right: 1px solid var(--border);
    box-shadow: 12px 0 36px rgba(0, 0, 0, .3); overflow-y: auto;
    transform: translateX(-110%); transition: transform .24s ease;
  }
  .hvr-sidebar.open { transform: translateX(0); }
  .hvr-sb-close { display: inline-flex; align-items: center; justify-content: center; }
  .hvr-mob-filter-btn { display: inline-flex; }
  .hvr-cat-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .hvr-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .hvr-coupon-row { grid-template-columns: 190px minmax(0, 1fr); }
  .hvr-c-right { grid-column: 1 / -1; }
}
@media (max-width: 680px) {
  .hvr-sec-banner { grid-template-columns: 1fr; padding: 20px 18px; border-radius: 18px; gap: 12px; }
  .hvr-bn-art { justify-content: flex-end; margin-top: -10px; }
  .hvr-bn-svg { max-width: 170px; }
  .hvr-hero-box { padding: 22px 16px; border-radius: 18px; }
  .hvr-grid, .hvr-earn-grid, .hvr-rules-grid, .hvr-ft-grid { grid-template-columns: 1fr; gap: 14px; }
  .hvr-cat-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
  .hvr-cat-vis { height: 92px; padding: 10px 12px; }
  .hvr-cat-vis svg { width: 80px; height: 62px; }
  .hvr-cat-body { padding: 13px 13px 15px; }
  .hvr-cat-name { font-size: .98rem; }
  .hvr-cat-desc { font-size: .79rem; }
  .hvr-coupon-row { grid-template-columns: 1fr; gap: 12px; padding: 14px; }
  .hvr-c-visual { width: 100%; justify-content: flex-start; min-height: 66px; }
  .hvr-c-right { width: 100%; }
  .hvr-reveal-btn, .hvr-c-right > .hvr-btn { flex: 1; }
  .hvr-toolbar { padding: 10px 12px; }
  .hvr-mob-filter-btn { width: 100%; justify-content: center; padding: 11px 16px; font-size: .94rem; }
}
""".strip()

JS_BUNDLE = r"""
(function(){
  const SK='hvr_saved_total';
  const WK='hvr_watchlist';
  let toastT=null;
  function ensureToast(){
    let t=document.getElementById('hvr-toast');
    if(!t){
      t=document.createElement('div');
      t.id='hvr-toast';
      t.className='hvr-toast';
      t.setAttribute('role','status');
      t.setAttribute('aria-live','polite');
      document.body.appendChild(t);
    }
    return t;
  }
  function toast(msg){
    const t=ensureToast();
    t.textContent=msg;
    t.classList.add('show');
    clearTimeout(toastT);
    toastT=setTimeout(function(){t.classList.remove('show');},2200);
  }

  // On-demand 5-Language Switcher (Zero load overhead for English / Googlebot)
  (function initLangSwitcher(){
    const sw=document.querySelector('.logo-switches');
    if(!sw||document.getElementById('hvr-lang-sel'))return;
    const sel=document.createElement('select');
    sel.id='hvr-lang-sel';
    sel.className='hvr-lang-sel notranslate';
    sel.setAttribute('aria-label','Language');
    sel.innerHTML='<option value="en">EN</option><option value="es">ES</option><option value="de">DE</option><option value="fr">FR</option><option value="ar">AR</option>';
    const m=document.cookie.match(/(?:^|; )googtrans=\/en\/([a-z]{2})/);
    const savedLang=(m&&m[1])||localStorage.getItem('hvr_lang')||'en';
    if(['en','es','de','fr','ar'].includes(savedLang)){sel.value=savedLang;}
    sw.appendChild(sel);
    function loadGT(){
      if(document.getElementById('hvr-gt-script'))return;
      const box=document.createElement('div');
      box.id='google_translate_element';
      box.style.display='none';
      document.body.appendChild(box);
      window.googleTranslateElementInit=function(){
        new window.google.translate.TranslateElement({pageLanguage:'en',includedLanguages:'en,es,de,fr,ar',autoDisplay:false},'google_translate_element');
      };
      const s=document.createElement('script');
      s.id='hvr-gt-script';
      s.src='https://translate.google.com/translate_a/element.js?cb=googleTranslateElementInit';
      document.body.appendChild(s);
    }
    if(sel.value!=='en'){loadGT();}
    sel.addEventListener('change',function(){
      const lang=sel.value;
      localStorage.setItem('hvr_lang',lang);
      const val=lang==='en'?'':'/en/'+lang;
      const exp=lang==='en'?'Thu, 01 Jan 1970 00:00:00 GMT':'';
      document.cookie='googtrans='+val+';path=/'+(exp?';expires='+exp:'');
      if(location.hostname.includes('.')){
        document.cookie='googtrans='+val+';path=/;domain=.'+location.hostname+(exp?';expires='+exp:'');
      }
      location.reload();
    });
  })();

  function getS(){return parseFloat(localStorage.getItem(SK)||'0')||0;}
  function getW(){
    try{return JSON.parse(localStorage.getItem(WK)||'[]')||[];}
    catch(e){return [];}
  }
  function setW(arr){localStorage.setItem(WK,JSON.stringify(arr));}
  function syncUI(){
    const v=getS().toFixed(2);
    document.querySelectorAll('.hvr-saved-val').forEach(function(e){e.textContent='$'+v;});
    const w=getW();
    const wSet=new Set(w.map(function(x){return x.slug;}));
    document.querySelectorAll('.hvr-bm-count').forEach(function(e){e.textContent=String(w.length);});
    document.querySelectorAll('[data-bm-slug]').forEach(function(btn){
      const on=wSet.has(btn.dataset.bmSlug);
      btn.classList.toggle('saved',on);
      btn.setAttribute('aria-pressed',on?'true':'false');
      btn.textContent=on?'♥':'♡';
    });
  }
  function copyText(txt){
    if(navigator.clipboard&&window.isSecureContext){
      return navigator.clipboard.writeText(txt).catch(function(){});
    }
    const ta=document.createElement('textarea');
    ta.value=txt;ta.style.position='fixed';ta.style.opacity='0';
    document.body.appendChild(ta);ta.select();
    try{document.execCommand('copy');}finally{document.body.removeChild(ta);}
    return Promise.resolve();
  }
  document.addEventListener('click',function(ev){
    const bm=ev.target.closest('[data-bm-slug]');
    if(bm){
      const slug=bm.dataset.bmSlug;
      const title=bm.dataset.bmTitle||'Saved Offer';
      const store=bm.dataset.bmStore||'';
      let w=getW();
      const idx=w.findIndex(function(x){return x.slug===slug;});
      if(idx>=0){
        w.splice(idx,1);
        toast('Removed from saved list');
      }else{
        w.unshift({slug:slug,title:title,store:store});
        toast('Saved to your watchlist ♥');
      }
      setW(w);syncUI();
      document.dispatchEvent(new CustomEvent('hvr:watchlist-change'));
      return;
    }
    const sh=ev.target.closest('[data-share-url]');
    if(sh){
      const rel=sh.dataset.shareUrl||location.pathname;
      const full=rel.startsWith('http')?rel:(location.origin+rel);
      const title=sh.dataset.shareTitle||document.title;
      if(navigator.share){
        navigator.share({title:title,url:full}).catch(function(){});
      }else{
        copyText(full);
        toast('Offer link copied ✓');
      }
      return;
    }
    const b=ev.target.closest('[data-save]');
    if(b&&!b.disabled){
      const add=parseFloat(b.dataset.save||'0')||0;
      localStorage.setItem(SK,(getS()+add).toFixed(2));
      b.textContent='✓';
      b.classList.add('hvr-btn-copied');
      b.disabled=true;
      syncUI();
      toast('Added $'+add.toFixed(2)+' to tracked savings');
      return;
    }
    const r=ev.target.closest('[data-reveal-code]');
    if(r){
      const code=r.dataset.revealCode||'';
      const url=r.dataset.revealUrl||'';
      const firstClick=!r.classList.contains('is-revealed');
      copyText(code);
      r.classList.add('is-revealed');
      const lbl=r.querySelector('.hvr-reveal-label');
      if(lbl){lbl.textContent=code+' · Copied ✓';}
      toast('Code '+code+' copied ✓');
      if(firstClick&&url){window.open(url,'_blank','noopener,noreferrer');}
      return;
    }
    const c=ev.target.closest('[data-copy]');
    if(c){
      const code=c.dataset.copy||'';
      copyText(code);
      const orig=c.dataset.origLabel||c.textContent;
      c.dataset.origLabel=orig;
      c.textContent='Copied: '+code+' ✓';
      c.classList.add('hvr-btn-copied');
      toast('Code '+code+' copied ✓');
      clearTimeout(c._t);
      c._t=setTimeout(function(){
        c.textContent=orig;
        c.classList.remove('hvr-btn-copied');
      },2500);
    }
  });

  // Home Instant Search + Watchlist Modal
  const homeQ=document.getElementById('hvr-home-q');
  const drop=document.getElementById('hvr-search-drop');
  let indexData=null;
  function loadIdx(){
    if(indexData)return Promise.resolve(indexData);
    return fetch('/search-index.json').then(function(r){return r.json();}).then(function(d){indexData=d;return d;}).catch(function(){return [];});
  }
  function renderDrop(term){
    if(!drop)return;
    if(!term){drop.classList.remove('open');drop.innerHTML='';return;}
    loadIdx().then(function(list){
      const hits=list.filter(function(x){return x.k.includes(term);}).slice(0,8);
      if(!hits.length){
        drop.innerHTML='<div class="hvr-s-item"><span class="hvr-muted">No matching offers found.</span></div>';
      }else{
        drop.innerHTML=hits.map(function(x){
          return '<a class="hvr-s-item" href="'+x.u+'">'
            +'<div><div class="hvr-s-title">'+x.t.replace(/</g,'&lt;')+'</div>'
            +'<div class="hvr-s-sub">'+x.s.replace(/</g,'&lt;')+'</div></div>'
            +'<span class="hvr-s-pill">'+x.b.replace(/</g,'&lt;')+'</span></a>';
        }).join('');
      }
      drop.classList.add('open');
    });
  }
  if(homeQ){
    homeQ.addEventListener('focus',function(){loadIdx();});
    homeQ.addEventListener('input',function(){renderDrop((homeQ.value||'').toLowerCase().trim());});
    document.addEventListener('click',function(ev){
      if(drop&&!ev.target.closest('.hvr-search-box')){drop.classList.remove('open');}
    });
  }
  const wlOpen=document.getElementById('hvr-wl-open');
  const wlModal=document.getElementById('hvr-wl-modal');
  const wlClose=document.getElementById('hvr-wl-close');
  const wlBody=document.getElementById('hvr-wl-body');
  function renderWL(){
    if(!wlBody)return;
    const list=getW();
    if(!list.length){
      wlBody.innerHTML='<p class="hvr-muted">No saved offers yet. Tap ♡ on any deal, course, or coupon to bookmark it here.</p>';
      return;
    }
    wlBody.innerHTML=list.map(function(x){
      return '<a class="hvr-s-item" href="/offers/'+x.slug+'/">'
        +'<div><div class="hvr-s-title">'+String(x.title).replace(/</g,'&lt;')+'</div>'
        +'<div class="hvr-s-sub">'+String(x.store||'').replace(/</g,'&lt;')+'</div></div>'
        +'<span class="hvr-s-pill">Open →</span></a>';
    }).join('');
  }
  if(wlOpen&&wlModal){
    wlOpen.addEventListener('click',function(){renderWL();wlModal.classList.add('open');});
    if(wlClose)wlClose.addEventListener('click',function(){wlModal.classList.remove('open');});
    wlModal.addEventListener('click',function(ev){if(ev.target===wlModal)wlModal.classList.remove('open');});
  }

  // Filtered List Page Controller
  const listEl=document.getElementById('hvr-list');
  if(listEl){
    const items=Array.from(listEl.querySelectorAll('.hvr-item'));
    const q=document.getElementById('hvr-q');
    const sortEl=document.getElementById('hvr-sort');
    const lowEl=document.getElementById('hvr-f-low');
    const savedEl=document.getElementById('hvr-f-saved');
    const moreBtn=document.getElementById('hvr-load-btn');
    const moreWrap=document.getElementById('hvr-load-wrap');
    const countEl=document.getElementById('hvr-count');
    const emptyEl=document.getElementById('hvr-empty');
    const badgeEl=document.getElementById('hvr-f-badge');
    const sb=document.getElementById('hvr-sidebar');
    const bg=document.getElementById('hvr-drawer-bg');
    const mobBtn=document.getElementById('hvr-mob-filter');
    const closeBtn=document.getElementById('hvr-sb-close');
    const resetBtn=document.getElementById('hvr-sb-reset');
    const step=parseInt(listEl.dataset.pageSize||'12',10)||12;
    let shown=step;
    const st={type:'all',disc:0,store:'all',plat:'all',topic:'all',val:0,price:9999,rating:0,newuser:false};
    function openDrawer(on){
      if(sb)sb.classList.toggle('open',on);
      if(bg)bg.classList.toggle('open',on);
      document.body.style.overflow=on?'hidden':'';
    }
    if(mobBtn)mobBtn.addEventListener('click',function(){openDrawer(true);});
    if(closeBtn)closeBtn.addEventListener('click',function(){openDrawer(false);});
    if(bg)bg.addEventListener('click',function(){openDrawer(false);});
    function syncStoreButtons(val){
      document.querySelectorAll('[data-f-store]').forEach(function(b){b.classList.toggle('active',b.getAttribute('data-f-store')===val);});
      document.querySelectorAll('[data-quick-store]').forEach(function(b){b.classList.toggle('active',b.getAttribute('data-quick-store')===val);});
    }
    function bindGroup(attr,key,isNum){
      document.querySelectorAll('['+attr+']').forEach(function(btn){
        btn.addEventListener('click',function(){
          document.querySelectorAll('['+attr+']').forEach(function(b){b.classList.remove('active');});
          btn.classList.add('active');
          const raw=btn.getAttribute(attr);
          st[key]=isNum?parseFloat(raw||'0'):raw;
          if(key==='store')syncStoreButtons(st.store);
          run();
        });
      });
    }
    bindGroup('data-f-type','type',false);
    bindGroup('data-f-disc','disc',true);
    bindGroup('data-f-store','store',false);
    bindGroup('data-f-plat','plat',false);
    bindGroup('data-f-topic','topic',false);
    bindGroup('data-f-val','val',true);
    bindGroup('data-f-price','price',true);
    document.querySelectorAll('[data-quick-store]').forEach(function(btn){
      btn.addEventListener('click',function(){
        st.store=btn.getAttribute('data-quick-store')||'all';
        syncStoreButtons(st.store);
        run();
      });
    });
    document.querySelectorAll('[data-preset]').forEach(function(btn){
      btn.addEventListener('click',function(){
        const p=btn.getAttribute('data-preset');
        const on=!btn.classList.contains('active');
        btn.classList.toggle('active',on);
        if(p==='codes'){st.type=on?'code':'all';document.querySelectorAll('[data-f-type]').forEach(function(b){b.classList.toggle('active',b.getAttribute('data-f-type')===st.type);});}
        if(p==='license'){st.type=on?'license':'all';document.querySelectorAll('[data-f-type]').forEach(function(b){b.classList.toggle('active',b.getAttribute('data-f-type')===st.type);});}
        if(p==='disc50'){st.disc=on?50:0;document.querySelectorAll('[data-f-disc]').forEach(function(b){b.classList.toggle('active',parseFloat(b.getAttribute('data-f-disc'))===st.disc);});}
        if(p==='disc75'){st.disc=on?75:0;document.querySelectorAll('[data-f-disc]').forEach(function(b){b.classList.toggle('active',parseFloat(b.getAttribute('data-f-disc'))===st.disc);});}
        if(p==='newuser'){st.newuser=on;}
        if(p==='under5'){st.price=on?5:9999;document.querySelectorAll('[data-f-price]').forEach(function(b){b.classList.toggle('active',parseFloat(b.getAttribute('data-f-price'))===st.price);});}
        if(p==='histlow'&&lowEl){lowEl.checked=on;}
        if(p==='steam'){st.plat=on?'steam':'all';document.querySelectorAll('[data-f-plat]').forEach(function(b){b.classList.toggle('active',b.getAttribute('data-f-plat')===st.plat);});}
        if(p==='epic'){st.plat=on?'epic games':'all';document.querySelectorAll('[data-f-plat]').forEach(function(b){b.classList.toggle('active',b.getAttribute('data-f-plat')===st.plat);});}
        if(p==='val10'){st.val=on?10:0;}
        if(p==='rated'){st.rating=on?80:0;}
        if(p.startsWith('topic:')){
          const val=p.slice(6);
          document.querySelectorAll('[data-preset^="topic:"]').forEach(function(b){if(b!==btn)b.classList.remove('active');});
          st.topic=on?val:'all';
          document.querySelectorAll('[data-f-topic]').forEach(function(b){b.classList.toggle('active',b.getAttribute('data-f-topic')===st.topic);});
        }
        run();
      });
    });
    function run(){
      const term=(q&&q.value||'').toLowerCase().trim();
      const lowOnly=Boolean(lowEl&&lowEl.checked);
      const savedOnly=Boolean(savedEl&&savedEl.checked);
      const sortVal=sortEl?sortEl.value:'default';
      const wSet=new Set(getW().map(function(x){return x.slug;}));
      let activeCnt=0;
      if(term)activeCnt++;if(lowOnly)activeCnt++;if(savedOnly)activeCnt++;
      if(st.type!=='all')activeCnt++;if(st.disc>0)activeCnt++;if(st.store!=='all')activeCnt++;
      if(st.plat!=='all')activeCnt++;if(st.topic!=='all')activeCnt++;if(st.val>0)activeCnt++;
      if(st.price<9999)activeCnt++;if(st.rating>0)activeCnt++;if(st.newuser)activeCnt++;
      if(badgeEl){badgeEl.textContent=String(activeCnt);badgeEl.classList.toggle('hvr-hidden',activeCnt===0);}
      const filtering=activeCnt>0;
      const ordered=items.slice().sort(function(a,b){
        if(sortVal==='disc-desc')return (parseInt(b.dataset.disc||'0',10)-parseInt(a.dataset.disc||'0',10));
        if(sortVal==='price-asc')return (parseFloat(a.dataset.price||'0')-parseFloat(b.dataset.price||'0'));
        if(sortVal==='val-desc')return (parseFloat(b.dataset.orig||'0')-parseFloat(a.dataset.orig||'0'));
        if(sortVal==='rating-desc')return (parseInt(b.dataset.rating||'0',10)-parseInt(a.dataset.rating||'0',10));
        return (parseInt(a.dataset.idx||'0',10)-parseInt(b.dataset.idx||'0',10));
      });
      ordered.forEach(function(el){listEl.appendChild(el);});
      let matched=0, visible=0;
      ordered.forEach(function(el){
        const okT=!term||(el.dataset.search||'').includes(term);
        const okType=st.type==='all'||el.dataset.type===st.type;
        const okDisc=parseInt(el.dataset.disc||'0',10)>=st.disc;
        const okStore=st.store==='all'||el.dataset.store===st.store;
        const okPlat=st.plat==='all'||(el.dataset.platforms||'').split('|').includes(st.plat);
        const okTopic=st.topic==='all'||(el.dataset.topic||'')===st.topic;
        const okVal=parseFloat(el.dataset.orig||'0')>=st.val;
        const okPrice=parseFloat(el.dataset.price||'0')<=st.price;
        const okRat=parseInt(el.dataset.rating||'0',10)>=st.rating;
        const okLow=!lowOnly||el.dataset.low==='1';
        const okSaved=!savedOnly||wSet.has(el.dataset.slug);
        const okNew=!st.newuser||el.dataset.newuser==='1';
        const match=okT&&okType&&okDisc&&okStore&&okPlat&&okTopic&&okVal&&okPrice&&okRat&&okLow&&okSaved&&okNew;
        if(match)matched++;
        const showIt=match&&(filtering||(matched<=shown));
        el.classList.toggle('hvr-hidden',!showIt);
        if(showIt)visible++;
      });
      if(countEl)countEl.textContent='Showing '+visible+' of '+matched;
      if(emptyEl)emptyEl.classList.toggle('hvr-hidden',matched>0);
      if(moreWrap&&moreBtn){
        const left=matched-shown;
        if(filtering||left<=0){moreWrap.style.display='none';}
        else{moreWrap.style.display='flex';moreBtn.textContent='Load More ('+left+' remaining)';}
      }
    }
    if(q)q.addEventListener('input',run);
    if(sortEl)sortEl.addEventListener('change',run);
    if(lowEl)lowEl.addEventListener('change',run);
    if(savedEl)savedEl.addEventListener('change',run);
    if(moreBtn)moreBtn.addEventListener('click',function(){shown+=step;run();});
    if(resetBtn)resetBtn.addEventListener('click',function(){
      if(q)q.value='';
      if(sortEl)sortEl.value='default';
      if(lowEl)lowEl.checked=false;
      if(savedEl)savedEl.checked=false;
      st.type='all';st.disc=0;st.store='all';st.plat='all';st.topic='all';st.val=0;st.price=9999;st.rating=0;st.newuser=false;
      shown=step;
      ['data-f-type','data-f-disc','data-f-store','data-f-plat','data-f-topic','data-f-val','data-f-price'].forEach(function(attr){
        document.querySelectorAll('['+attr+']').forEach(function(b,i){b.classList.toggle('active',i===0);});
      });
      document.querySelectorAll('[data-quick-store]').forEach(function(b,i){b.classList.toggle('active',i===0);});
      document.querySelectorAll('[data-preset]').forEach(function(b){b.classList.remove('active');});
      run();
    });
    document.addEventListener('hvr:watchlist-change',run);
    run();
  }

  // Earn Hub Calculator & Checklist
  const ecReg=document.getElementById('ec-reg');
  const ecMin=document.getElementById('ec-min');
  const ecOut=document.getElementById('ec-out');
  if(ecReg&&ecMin&&ecOut){
    function calcEarn(){
      const low=Math.round(parseFloat(ecReg.value)*parseInt(ecMin.value,10)*1.15);
      const hi=Math.round(low*2.1);
      ecOut.textContent='$'+low+' - $'+hi+' / month';
    }
    ecReg.addEventListener('change',calcEarn);
    ecMin.addEventListener('change',calcEarn);
    calcEarn();
    document.querySelectorAll('.hvr-chk').forEach(function(el){
      const key='hvr_'+el.dataset.k;
      el.checked=localStorage.getItem(key)==='1';
      el.addEventListener('change',function(){localStorage.setItem(key,el.checked?'1':'0');});
    });
  }

  // Coupons Sidebar Discount Calculator
  const dcP=document.getElementById('dc-p');
  const dcD=document.getElementById('dc-d');
  const dcR=document.getElementById('dc-res');
  if(dcP&&dcD&&dcR){
    function calcDisc(){
      const pv=parseFloat(dcP.value)||0, dv=parseFloat(dcD.value)||0;
      const sv=pv*(dv/100), fn=Math.max(0,pv-sv);
      dcR.textContent='Final: $'+fn.toFixed(2)+' (Save $'+sv.toFixed(2)+')';
    }
    dcP.addEventListener('input',calcDisc);
    dcD.addEventListener('input',calcDisc);
    calcDisc();
  }

  syncUI();
})();
""".strip()


def _esc(value: Any) -> str:
    return html.escape(str(value or ""), quote=True)


def _slug(raw_id: str, idx: int) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "-", raw_id).strip("-").lower()
    return cleaned or f"offer-{idx}"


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


def _is_ai_saas_coupon(item: dict[str, Any]) -> bool:
    blob = f" {item.get('store', '')} {item.get('title', '')} ".lower()
    return any(kw in blob for kw in AI_SAAS_KEYWORDS)


def _saas_topic(item: dict[str, Any]) -> str:
    existing = str(item.get("topic") or "").strip()
    if existing and existing != "Productivity":
        return existing
    blob = f"{item.get('store', '')} {item.get('title', '')} {item.get('description', '')}".lower()
    for label, keys in SAAS_TOPIC_RULES:
        if any(k in blob for k in keys):
            return label
    return existing or "Productivity"


def _favicon_url(domain: str) -> str:
    return f"https://www.google.com/s2/favicons?domain={domain}&sz=128"


def _upgrade_image_url(url: str) -> str:
    if not url:
        return ""
    if "steamstatic.com" in url or "akamaihd.net" in url:
        return re.sub(
            r"/capsule_(?:sm_120|184x69|231x87)\.jpg",
            "/header.jpg",
            url,
        )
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


def _clean_coupon_title(
    title: str, code: str, store: str, disc: int
) -> str:
    cleaned = " ".join(str(title or "").split())
    if _is_real_code(code):
        pat = re.compile(
            rf"(?i)(?:[\-–—:|/,\s]*)\b{re.escape(code.strip())}\b(?:[\-–—:|/,\s]*)"
        )
        cleaned = pat.sub(" ", cleaned)
    cleaned = re.sub(r"(?i)\bcodes?\s*:\s*", ": ", cleaned)
    cleaned = re.sub(r"\s*[:\-–—|]+\s*[:\-–—|]+\s*", ": ", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" :-–—|/")
    if len(cleaned) < 4:
        return (
            f"{disc}% OFF verified offer at {store}"
            if disc > 0
            else f"Verified offer at {store}"
        )
    return cleaned


def _format_human_time(iso_str: str) -> str:
    try:
        dt = datetime.fromisoformat(str(iso_str).replace("Z", "+00:00"))
        return dt.strftime("%b %d, %Y · %H:%M UTC")
    except ValueError:
        return str(iso_str)


def _front_matter(
    title: str,
    desc: str,
    date_iso: str,
    image_url: str = "",
) -> str:
    lines = [
        "---",
        f"title: {json.dumps(title)}",
        f"description: {json.dumps(desc)}",
        f"date: {json.dumps(date_iso)}",
        "draft: false",
    ]
    clean_img = str(image_url or "").strip()
    if clean_img.startswith(("https://", "http://", "/")):
        lines.append(f"images: [{json.dumps(clean_img)}]")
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


def _render_single_pin(item: dict[str, Any], out_path: Path) -> bool:
    from PIL import Image, ImageDraw, ImageOps

    width, height = 1000, 1500
    cat = str(item.get("category") or "deal").strip().lower()
    raw_store = str(item.get("store") or "Official Store").strip()
    store = _normalize_store(raw_store) if cat == "coupon" else raw_store
    orig = float(item.get("original_price") or 0.0)
    sale = float(item.get("sale_price") or 0.0)
    disc = int(item.get("discount_percent") or 0)
    code = str(item.get("coupon_code") or "").strip()
    has_code = cat == "coupon" and _is_real_code(code)
    title = (
        _clean_coupon_title(item.get("title", ""), code, store, disc)
        if cat == "coupon"
        else str(item.get("title") or "").strip()
    )

    palette = {
        "course": ((14, 165, 233), "100% FREE COURSE"),
        "freebie": ((16, 185, 129), "100% FREE GAME"),
        "software": ((99, 102, 241), "AI & SOFTWARE DEAL"),
        "coupon": ((124, 58, 237), "VERIFIED COUPON"),
        "deal": ((225, 29, 72), f"-{disc}% PRICE DROP" if disc > 0 else "VERIFIED DEAL"),
    }
    accent, badge_text = palette.get(cat, ((79, 70, 229), "VERIFIED DEAL"))

    canvas = Image.new("RGB", (width, height), (11, 17, 32))
    draw = ImageDraw.Draw(canvas)

    draw.rectangle([(0, 0), (width, 16)], fill=accent)
    draw.rounded_rectangle(
        [(48, 48), (width - 48, height - 48)],
        radius=36,
        fill=(17, 24, 39),
        outline=(38, 52, 77),
        width=3,
    )

    f_badge = _load_pil_font(34, bold=True)
    f_meta = _load_pil_font(30, bold=True)
    f_title = _load_pil_font(48, bold=True)
    f_price_big = _load_pil_font(66, bold=True)
    f_price_was = _load_pil_font(36, bold=False)
    f_brand = _load_pil_font(34, bold=True)
    f_cta = _load_pil_font(32, bold=True)

    draw.rounded_rectangle([(84, 88), (540, 158)], radius=24, fill=accent)
    draw.text((112, 104), badge_text, font=f_badge, fill=(255, 255, 255))

    expiry_txt = _format_expiry_label(item.get("end_date"))
    rating_txt = _format_rating_label(item)
    right_tag = expiry_txt or (rating_txt if rating_txt else "VERIFIED ACTIVE")
    draw.rounded_rectangle(
        [(565, 88), (916, 158)],
        radius=24,
        fill=(30, 41, 59),
        outline=(71, 85, 105),
        width=2,
    )
    draw.text((595, 106), right_tag[:18], font=f_meta, fill=(226, 232, 240))

    frame_box = (84, 198, 916, 666)
    draw.rounded_rectangle(
        frame_box,
        radius=26,
        fill=(15, 23, 42),
        outline=(51, 65, 85),
        width=3,
    )
    img_url = _upgrade_image_url(str(item.get("image") or "").strip())
    if img_url.startswith(("https://", "http://")) and not img_url.lower().split("?", 1)[0].endswith(".svg"):
        try:
            req = urllib.request.Request(
                img_url,
                headers={"User-Agent": "HonestValueRadar/1.0"},
            )
            with urllib.request.urlopen(req, timeout=7) as resp:
                raw_bytes = resp.read()
            with Image.open(io.BytesIO(raw_bytes)) as src_im:
                fitted = ImageOps.fit(
                    src_im.convert("RGB"),
                    (824, 460),
                    method=Image.Resampling.LANCZOS,
                )
                mask = Image.new("L", (824, 460), 0)
                ImageDraw.Draw(mask).rounded_rectangle(
                    [(0, 0), (824, 460)],
                    radius=22,
                    fill=255,
                )
                canvas.paste(fitted, (88, 202), mask)
        except Exception:
            draw.text((120, 405), store[:28], font=f_title, fill=(148, 163, 184))
    else:
        draw.text((120, 405), store[:28], font=f_title, fill=(148, 163, 184))

    sub_parts = [store[:32]]
    if rating_txt and right_tag != rating_txt:
        sub_parts.append(rating_txt)
    if cat == "deal" and item.get("is_historical_low"):
        sub_parts.append("Historical Low")
    draw.text((88, 700), "  •  ".join(sub_parts), font=f_meta, fill=(129, 140, 248))

    wrapped = textwrap.wrap(title, width=28)[:3]
    if len(wrapped) == 3 and len(title) > 84:
        wrapped[2] = wrapped[2][:25].rstrip() + "..."
    y_pos = 758
    for line in wrapped:
        draw.text((88, y_pos), line, font=f_title, fill=(248, 250, 252))
        y_pos += 64

    draw.rounded_rectangle(
        [(84, 1000), (916, 1210)],
        radius=28,
        fill=(15, 23, 42),
        outline=accent,
        width=3,
    )
    if sale == 0.0 and cat in {"freebie", "course", "software"}:
        main_price = "$0.00 FREE"
        price_color = (52, 211, 153)
        sub_price = f"Was ${orig:.2f} USD  •  100% OFF" if orig > 0 else "Limited-Time 100% Free Offer"
    elif cat == "coupon":
        main_price = f"{disc}% OFF" if disc > 0 else "VERIFIED DEAL"
        price_color = (251, 113, 133) if disc > 0 else (52, 211, 153)
        sub_price = "Verified Promo Code Available" if has_code else "Auto-Applied Official Discount"
    elif orig > sale:
        main_price = f"${sale:.2f} USD"
        price_color = (251, 113, 133)
        sub_price = f"Was ${orig:.2f} USD  •  Save {disc}%"
    else:
        main_price = f"-{disc}% OFF" if disc > 0 else "VERIFIED DEAL"
        price_color = (52, 211, 153)
        sub_price = f"Verified active at {store}"

    draw.text((120, 1032), main_price, font=f_price_big, fill=price_color)
    draw.text((120, 1130), sub_price[:42], font=f_price_was, fill=(203, 213, 225))

    draw.rounded_rectangle(
        [(84, 1260), (916, 1396)],
        radius=26,
        fill=accent,
    )
    draw.text((120, 1286), "HonestValueRadar.com", font=f_brand, fill=(255, 255, 255))
    draw.text((120, 1336), 'Tap "Visit" to Claim Verified Deal  ->', font=f_cta, fill=(241, 245, 249))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="JPEG", quality=86, optimize=True)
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

    active_names = {f"{slug}.jpg" for _, slug in slugs}
    for old_pin in pins_dir.glob("*.jpg"):
        if old_pin.name not in active_names:
            old_pin.unlink(missing_ok=True)

    tasks: list[tuple[dict[str, Any], Path]] = []
    for item, slug in slugs:
        img = str(item.get("image") or "").strip()
        if not img.startswith(("https://", "http://")):
            continue
        out_path = pins_dir / f"{slug}.jpg"
        if not out_path.exists():
            tasks.append((item, out_path))

    if not tasks:
        return

    created = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(_render_single_pin, it, p) for it, p in tasks]
        for fut in concurrent.futures.as_completed(futures):
            try:
                if fut.result():
                    created += 1
            except Exception as exc:
                LOGGER.warning("Pin card generation error: %s", exc)
    LOGGER.info("Generated %d Pinterest 2:3 vertical cards.", created)


def _write_assets(static_dir: Path) -> tuple[str, str]:
    css_dir = static_dir / "css"
    js_dir = static_dir / "js"
    css_dir.mkdir(parents=True, exist_ok=True)
    js_dir.mkdir(parents=True, exist_ok=True)
    (css_dir / "hvr.css").write_text(CSS_BUNDLE, encoding="utf-8")
    (js_dir / "hvr.js").write_text(JS_BUNDLE, encoding="utf-8")
    css_v = hashlib.md5(CSS_BUNDLE.encode("utf-8")).hexdigest()[:8]
    js_v = hashlib.md5(JS_BUNDLE.encode("utf-8")).hexdigest()[:8]
    head_tag = (
        f'<link rel="stylesheet" href="/css/hvr.css?v={css_v}">'
        '<script>if(!localStorage.getItem("pref-theme")){localStorage.setItem("pref-theme","light");document.body.classList.remove("dark");}</script>'
    )
    script_tag = f'<script defer src="/js/hvr.js?v={js_v}"></script>'
    return head_tag, script_tag


def _section_banner(
    mode: str,
    crumb: str,
    title: str,
    subtitle: str,
    live_badge: str,
    stats: list[str],
) -> str:
    svg = BANNER_SVGS.get(mode, BANNER_SVGS["coupons"])
    stats_html = "".join(f'<span class="hvr-bn-stat">{s}</span>' for s in stats)
    return (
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
    return (
        '<footer class="hvr-footer">'
        '<div class="hvr-ft-grid">'
        "<div>"
        '<div class="hvr-ft-brand">● HonestValueRadar</div>'
        '<p class="hvr-ft-text">Automated radar for verified promo codes, '
        "AI &amp; SaaS discounts, 100% free courses &amp; games, and "
        "historical-low price drops. Free to use with no accounts required; "
        "partner links may earn a referral commission at zero extra cost to you.</p>"
        "</div>"
        "<div>"
        '<div class="hvr-ft-head">Explore</div>'
        '<ul class="hvr-ft-links">'
        '<li><a href="/coupons/">Verified Global Coupons</a></li>'
        '<li><a href="/ai-saas/">AI, SaaS &amp; Software Deals</a></li>'
        '<li><a href="/courses/">100% Free Courses</a></li>'
        '<li><a href="/freebies/">100% Free Games</a></li>'
        '<li><a href="/deals/">Historical-Low Price Drops</a></li>'
        '<li><a href="/earn/">Earn Hub &amp; Guides</a></li>'
        '<li><a href="/transparency/">Trust Policy &amp; Disclosure</a></li>'
        "</ul>"
        "</div>"
        "<div>"
        '<div class="hvr-ft-head">Instant Alerts &amp; Status</div>'
        f'<p class="hvr-ft-text">Last auto-verification:<br><strong>{_esc(human_time)}</strong></p>'
        '<div style="margin:10px 0">'
        f'<a class="hvr-tg-pill" href="{TELEGRAM_CHANNEL_URL}" target="_blank" rel="noopener noreferrer">✈ Join Telegram Channel</a>'
        "</div>"
        '<div class="hvr-ft-badges">'
        '<span class="hvr-ft-badge">✓ 12h Auto-Purge</span>'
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


def _media_html(
    item: dict[str, Any], slug: str, badges_html: str, disc: int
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

    if img.startswith(("https://", "http://")):
        fb_attr = f' data-fb="{_esc(img_raw)}"' if img != img_raw else ""
        err_js = (
            "if(this.dataset.fb){var f=this.dataset.fb;delete this.dataset.fb;this.src=f;}"
            "else{this.style.display='none';this.nextElementSibling.style.display='flex';}"
        )
        inner = (
            f'<img class="hvr-thumb" src="{_esc(img)}"{fb_attr} alt="{title}" '
            f'loading="lazy" decoding="async" onerror="{err_js}">'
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


def _card_html(
    item: dict[str, Any], slug: str, idx: int = 0, extra_cls: str = ""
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
    media_html = _media_html(item, slug, "".join(badges), disc)
    plat_html = _platform_pills_html(
        raw_store,
        rating_txt=_format_rating_label(item, full_stars=True),
        expiry_txt=_format_expiry_label(item.get("end_date")),
    )
    low_flag = "1" if item.get("is_historical_low") else "0"
    platforms = "|".join(p.lower() for p in _extract_platforms(raw_store))
    search_key = _esc(f"{item['title']} {raw_store}".lower())
    cls_str = f"hvr-card hvr-item {extra_cls}".strip()

    return (
        f'<div class="{cls_str}" data-idx="{idx}" data-slug="{_esc(slug)}" '
        f'data-low="{low_flag}" data-store="{store_key}" '
        f'data-platforms="{_esc(platforms)}" data-price="{sale:.2f}" '
        f'data-orig="{orig:.2f}" data-disc="{disc}" data-search="{search_key}">'
        f"{media_html}"
        f'<div class="hvr-body">'
        f"{plat_html}"
        f'<a class="hvr-title-link" href="/offers/{slug}/">'
        f'<h3 class="hvr-title">{title}</h3></a>'
        f'<div class="hvr-card-foot">'
        f'<div class="hvr-price-row">{price_left}{save_tag}</div>'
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
    topic = str(item.get("topic") or "IT & Skills")
    extra_meta = str(item.get("extra_meta") or "Limited Coupon · English")
    url = _esc(item["url"])
    orig = float(item.get("original_price", 0.0))
    rating = int(item.get("rating") or 0)

    badges = (
        '<span class="hvr-badge hvr-free">100% FREE</span>'
        '<span class="hvr-badge hvr-sky-b">Limited Coupon</span>'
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
    item: dict[str, Any], slug: str, idx: int = 0, extra_cls: str = ""
) -> str:
    cat = item["category"]
    raw_store = str(item.get("store", "Software"))
    store_norm = _normalize_store(raw_store)
    topic = _saas_topic(item)
    url = _esc(item["url"])
    disc = int(item.get("discount_percent", 0))
    orig = float(item.get("original_price", 0.0))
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
        media_html = _media_html(item, slug, badges, 100)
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
        fallback_ico = _favicon_url(_brand_domain(store_norm))
        logo_src = img if img.startswith(("https://", "http://")) else fallback_ico
        logo_err = (
            f"if(!this.dataset.fb){{this.dataset.fb='1';this.src='{_esc(fallback_ico)}';}}"
            "else{this.style.display='none';}"
        )
        badge_txt = f"{disc}% OFF" if disc > 0 else ("PROMO CODE" if has_code else "VERIFIED DEAL")
        badge_cls = "hvr-low" if has_code else "hvr-free"
        bm_btn = (
            f'<button class="hvr-bm-float" type="button" '
            f'data-bm-slug="{_esc(slug)}" data-bm-title="{safe_title}" '
            f'data-bm-store="{safe_store}" title="Save offer" '
            'aria-label="Save offer">♡</button>'
        )
        media_html = (
            '<div class="hvr-media-wrap">'
            f'<a class="hvr-media-link" href="/offers/{slug}/">'
            '<div class="hvr-saas-media">'
            '<div class="hvr-saas-logo-tile">'
            f'<img class="hvr-saas-logo" src="{_esc(logo_src)}" alt="{safe_store}" '
            f'loading="lazy" decoding="async" onerror="{logo_err}">'
            "</div></div></a>"
            f'<div class="hvr-media-badges"><span class="hvr-badge {badge_cls}">{badge_txt}</span></div>'
            f"{bm_btn}</div>"
        )
        price_left = (
            f'<div class="hvr-price"><span class="hvr-price-deal">{disc}% OFF</span></div>'
            if disc > 0
            else '<div class="hvr-price"><span class="hvr-price-deal">Special Offer</span></div>'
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
                f'data-reveal-code="{_esc(code)}" data-reveal-url="{url}">'
                '<span class="hvr-reveal-label">Show Code</span>'
                f'<span class="hvr-reveal-peek">{_esc(_mask_code(code))}</span>'
                "</button>"
            )
        else:
            action_main = (
                f'<a class="hvr-btn hvr-card-cta" href="{url}" target="_blank" '
                'rel="noopener noreferrer sponsored">Activate Deal →</a>'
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
        f'data-topic="{_esc(topic.lower())}" data-orig="{orig:.2f}" '
        f'data-disc="{disc}" data-search="{search_key}">'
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
    item: dict[str, Any], slug: str, idx: int = 0, extra_cls: str = ""
) -> str:
    raw_store = str(item.get("store", "Global Store"))
    store_norm = _normalize_store(raw_store)
    url = _esc(item["url"])
    disc = int(item.get("discount_percent", 0))
    code = str(item.get("coupon_code", "")).strip()
    has_code = _is_real_code(code)
    img = str(item.get("image", "")).strip()

    clean_title = _clean_coupon_title(item["title"], code, store_norm, disc)
    safe_title = _esc(clean_title)
    safe_store = _esc(store_norm)

    disc_txt = f"{disc}% OFF" if disc > 0 else ("CODE" if has_code else "DEAL")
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
            f'data-reveal-code="{_esc(code)}" data-reveal-url="{url}">'
            '<span class="hvr-reveal-label">Show Code</span>'
            f'<span class="hvr-reveal-peek">{_esc(_mask_code(code))}</span>'
            "</button>"
        )
    else:
        action_html = (
            f'<a class="hvr-btn hvr-btn-green" href="{url}" target="_blank" '
            'rel="noopener noreferrer sponsored">Get Deal →</a>'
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
        f'<span class="hvr-c-store">{safe_store}</span>'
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


def _offer_json_ld(item: dict[str, Any]) -> str:
    offer_ld: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "Offer",
        "name": item["title"],
        "priceCurrency": "USD",
        "price": f"{float(item.get('sale_price', 0.0)):.2f}",
        "availability": "https://schema.org/InStock",
        "url": item["url"],
        "seller": {"@type": "Organization", "name": _normalize_store(item["store"])},
    }
    img = _upgrade_image_url(str(item.get("image", "")).strip())
    if img.startswith(("https://", "http://")):
        offer_ld["image"] = img
    faq_ld = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {
                "@type": "Question",
                "name": f"Is this {_normalize_store(item['store'])} offer verified?",
                "acceptedAnswer": {
                    "@type": "Answer",
                    "text": (
                        f"Yes. Verified automatically on {item['verified_at']}"
                        " from trusted official store feeds."
                    ),
                },
            }
        ],
    }
    return (
        '<script type="application/ld+json">'
        f"{json.dumps(offer_ld, ensure_ascii=False)}"
        "</script>"
        '<script type="application/ld+json">'
        f"{json.dumps(faq_ld, ensure_ascii=False)}"
        "</script>"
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


def _pick_balanced(items: list[str], target: int = 6) -> list[str]:
    if len(items) >= target:
        return items[:target]
    if len(items) >= 3:
        return items[:3]
    return items


def _sort_coupons(
    pairs: list[tuple[dict[str, Any], str]],
) -> list[tuple[dict[str, Any], str]]:
    filtered = [p for p in pairs if not _is_non_english_promo(p[0])]
    filtered.sort(
        key=lambda p: (
            0 if _is_real_code(p[0].get("coupon_code", "")) else 1,
            -int(p[0].get("discount_percent", 0)),
        )
    )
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
    deal_pairs: list[tuple[dict[str, Any], str]],
    coupon_pairs: list[tuple[dict[str, Any], str]],
    course_pairs: list[tuple[dict[str, Any], str]],
    ai_saas_pairs: list[tuple[dict[str, Any], str]],
    head_tag: str,
    script_tag: str,
) -> None:
    updated = data.get("updated_at", datetime.now(UTC).isoformat())
    human_time = _format_human_time(updated)

    freebie_cards = [_card_html(it, sl, i) for i, (it, sl) in enumerate(freebie_pairs)]
    deal_cards = [_card_html(it, sl, i) for i, (it, sl) in enumerate(deal_pairs)]
    coupon_rows = [_coupon_row_html(it, sl, i) for i, (it, sl) in enumerate(coupon_pairs)]
    course_cards = [_course_card_html(it, sl, i) for i, (it, sl) in enumerate(course_pairs)]
    saas_cards = [_saas_card_html(it, sl, i) for i, (it, sl) in enumerate(ai_saas_pairs)]

    ad_html = _ad_slot(apis_cfg)
    sections_html = "".join(
        [
            _home_coupon_section(
                "Trending Verified Coupons",
                "/coupons/",
                coupon_rows[:6],
                len(coupon_rows),
            ),
            _home_grid_section(
                "AI, SaaS & Free Software Deals",
                "/ai-saas/",
                _pick_balanced(saas_cards, 6),
                len(saas_cards),
            ),
            _home_grid_section(
                "100% Free Courses Today",
                "/courses/",
                _pick_balanced(course_cards, 6),
                len(course_cards),
            ),
            _home_grid_section(
                "100% Free Games Today",
                "/freebies/",
                _pick_balanced(freebie_cards, 6),
                len(freebie_cards),
            ),
            _home_grid_section(
                "Historical-Low Price Drops",
                "/deals/",
                _pick_balanced(deal_cards, 6),
                len(deal_cards),
            ),
        ]
    )

    wl_modal = (
        '<div id="hvr-wl-modal" class="hvr-modal-bg" role="dialog" aria-modal="true" aria-label="Saved Watchlist">'
        '<div class="hvr-modal">'
        '<div class="hvr-sb-head">'
        '<h3 class="hvr-sb-title">Your Saved Watchlist</h3>'
        '<button id="hvr-wl-close" class="hvr-btn-sq" type="button" aria-label="Close">✕</button>'
        "</div>"
        '<div id="hvr-wl-body"></div>'
        "</div></div>"
    )

    hero_html = (
        '<div class="hvr-hero-box">'
        '<div class="hvr-pill-live"><span class="hvr-pulse"></span>'
        f"Auto-Verified Every 12 Hours · {_esc(human_time)}</div>"
        '<h1 class="hvr-hero-title">Stop Paying Full Price. '
        "<span>Verified Coupons, AI Deals &amp; 100% Freebies.</span></h1>"
        '<p class="hvr-hero-sub">Every promo code, AI &amp; software deal, '
        "100% free course, game giveaway, and historical-low drop is pulled "
        "from official feeds—with expired offers purged automatically and zero pop-ups.</p>"
        '<div class="hvr-search-wrap">'
        '<div class="hvr-search-box">'
        '<input id="hvr-home-q" class="hvr-input" type="search" autocomplete="off" '
        'placeholder="Search coupons, AI tools, free courses, or games...">'
        '<div id="hvr-search-drop" class="hvr-search-drop"></div></div>'
        '<div class="hvr-meta-strip">'
        '<button id="hvr-wl-open" class="hvr-saved-pill" type="button">'
        '♥ Saved (<span class="hvr-bm-count">0</span>)</button>'
        f'<a class="hvr-tg-pill" href="{TELEGRAM_CHANNEL_URL}" target="_blank" rel="noopener noreferrer">✈ Join Telegram</a>'
        '<span>Tracked Savings: <strong class="hvr-saved-val">$0.00</strong></span>'
        "</div></div>"
        '<div class="hvr-cat-grid">'
        '<a class="hvr-cat-card" href="/coupons/">'
        f'<div class="hvr-cat-vis hvr-bn-coupons">{BANNER_SVGS["coupons"]}'
        f'<span class="hvr-cat-vis-badge">{len(coupon_rows)} Active</span></div>'
        '<div class="hvr-cat-body"><span class="hvr-cat-name">Global Coupons</span>'
        '<span class="hvr-cat-desc">Working promo codes &amp; instant store discounts</span>'
        '<span class="hvr-cat-go">Browse Coupons →</span></div></a>'
        '<a class="hvr-cat-card" href="/ai-saas/">'
        f'<div class="hvr-cat-vis hvr-bn-ai_saas">{BANNER_SVGS["ai_saas"]}'
        f'<span class="hvr-cat-vis-badge">{len(saas_cards)} Deals</span></div>'
        '<div class="hvr-cat-body"><span class="hvr-cat-name">AI &amp; SaaS Deals</span>'
        '<span class="hvr-cat-desc">AI subscriptions, VPN discounts &amp; free software licenses</span>'
        '<span class="hvr-cat-go">Explore AI &amp; SaaS →</span></div></a>'
        '<a class="hvr-cat-card" href="/courses/">'
        f'<div class="hvr-cat-vis hvr-bn-courses">{BANNER_SVGS["courses"]}'
        f'<span class="hvr-cat-vis-badge">{len(course_cards)} Free</span></div>'
        '<div class="hvr-cat-body"><span class="hvr-cat-name">Free Courses</span>'
        '<span class="hvr-cat-desc">100% off limited-time AI, coding &amp; career courses</span>'
        '<span class="hvr-cat-go">Enroll Free →</span></div></a>'
        '<a class="hvr-cat-card" href="/freebies/">'
        f'<div class="hvr-cat-vis hvr-bn-freebies">{BANNER_SVGS["freebies"]}'
        f'<span class="hvr-cat-vis-badge">{len(freebie_cards)} Free</span></div>'
        '<div class="hvr-cat-body"><span class="hvr-cat-name">100% Free Games</span>'
        '<span class="hvr-cat-desc">Official paid PC &amp; mobile games at $0.00</span>'
        '<span class="hvr-cat-go">Claim Games →</span></div></a>'
        '<a class="hvr-cat-card" href="/deals/">'
        f'<div class="hvr-cat-vis hvr-bn-deals">{BANNER_SVGS["deals"]}'
        f'<span class="hvr-cat-vis-badge">{len(deal_cards)} Drops</span></div>'
        '<div class="hvr-cat-body"><span class="hvr-cat-name">Price Drops</span>'
        '<span class="hvr-cat-desc">Real historical-low discounts on trusted stores</span>'
        '<span class="hvr-cat-go">Explore Drops →</span></div></a>'
        '<a class="hvr-cat-card" href="/earn/">'
        f'<div class="hvr-cat-vis hvr-bn-earn">{BANNER_SVGS["earn"]}'
        f'<span class="hvr-cat-vis-badge">Guides</span></div>'
        '<div class="hvr-cat-body"><span class="hvr-cat-name">Earn Hub</span>'
        '<span class="hvr-cat-desc">Zero-hype reward platforms &amp; skip lists</span>'
        '<span class="hvr-cat-go">Read Guides →</span></div></a>'
        "</div></div>"
    )

    body = "\n".join(
        [
            _front_matter(
                "HonestValueRadar — Verified Coupons, AI Deals, Free Courses & Drops",
                "Verified promo codes, AI & SaaS deals, 100% free courses & games, "
                "and historical-low price drops updated every 12 hours.",
                updated,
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
        topic_counts = Counter(str(it.get("topic") or "IT & Skills") for it, _ in pairs)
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
            '<option value="default">Newest Verified</option>'
            '<option value="rating-desc">Highest Rated</option>'
            '<option value="val-desc">Highest Original Price</option>'
        )
        presets_html = (
            '<button class="hvr-preset" type="button" data-preset="topic:ai & data">AI &amp; Data</button>'
            '<button class="hvr-preset" type="button" data-preset="topic:programming">Programming</button>'
            '<button class="hvr-preset" type="button" data-preset="topic:cybersecurity">Cybersecurity</button>'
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
        store_counts = Counter(_normalize_store(it.get("store", "")) for it, _ in pairs)
        specific_filters = (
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

    content = "\n".join(
        [
            _front_matter(title, desc, updated),
            head_tag,
            banner_html,
            main_block,
            _footer_html(human_time),
            script_tag,
        ]
    )
    path.write_text(content, encoding="utf-8")


def _platform_btn(cfg: dict[str, Any], name: str) -> str:
    url = str(cfg.get("referral_url", "")).strip()
    bonus = _esc(cfg.get("bonus_label", "Welcome Bonus"))
    if url.startswith(("https://", "http://")):
        return (
            f'<a class="hvr-btn hvr-btn-green hvr-card-cta" href="{_esc(url)}" target="_blank" '
            f'rel="noopener noreferrer sponsored">Start on {name} ({bonus}) →</a>'
        )
    return (
        f'<span class="hvr-badge hvr-warn">{name} Link Pending Setup '
        f"({bonus})</span>"
    )


def _write_earn_page(
    content_dir: Path,
    apis_cfg: dict[str, Any],
    updated: str,
    human_time: str,
    head_tag: str,
    script_tag: str,
) -> None:
    aff = apis_cfg.get("affiliate_platforms", {})
    fc_btn = _platform_btn(aff.get("freecash", {}), "Freecash")
    pw_btn = _platform_btn(aff.get("pawns_app", {}), "Pawns.app")
    banner = _section_banner(
        "earn",
        "Earn Hub",
        "Easy Tasks & Honest Reward Guides",
        "Zero-hype breakdown of verified reward platforms, realistic earnings estimates, starter checklists, and offers to avoid.",
        "Zero-Hype Verified",
        ["2 Vetted Platforms", "Low $5 Cashout", "Skip List Included"],
    )
    pp_ico = _esc(_favicon_url("paypal.com"))
    btc_ico = _esc(_favicon_url("bitcoin.org"))
    fc_ico = _esc(_favicon_url("freecash.com"))
    pw_ico = _esc(_favicon_url("pawns.app"))

    earn_cards = (
        '<div class="hvr-earn-grid">'
        '<div class="hvr-card">'
        '<div class="hvr-earn-head hvr-fb-freebie">'
        '<div class="hvr-earn-head-top">'
        f'<div class="hvr-earn-brand"><span class="hvr-earn-logo-box"><img src="{fc_ico}" alt="Freecash" loading="lazy"></span>'
        '<h3 class="hvr-earn-name">Freecash</h3></div>'
        '<span class="hvr-earn-pill">Fast Tasks</span></div>'
        '<div class="hvr-earn-pills">'
        f'<span class="hvr-earn-pill"><img src="{pp_ico}" alt="PayPal">PayPal</span>'
        f'<span class="hvr-earn-pill"><img src="{btc_ico}" alt="Crypto">Crypto</span>'
        '<span class="hvr-earn-pill">Gift Cards</span>'
        "</div></div>"
        '<div class="hvr-body">'
        '<h3 class="hvr-title">1. Freecash — Games &amp; App Trials</h3>'
        '<p class="hvr-muted" style="margin:6px 0 0">Earn directly from official game milestones and short surveys with fast, low-threshold cashouts.</p>'
        '<ol class="hvr-steps">'
        '<li><span class="hvr-step-num">1</span><span>Sign up with Google or Email (no VPN).</span></li>'
        '<li><span class="hvr-step-num">2</span><span>Pick 1 high-rated app install or quick milestone.</span></li>'
        '<li><span class="hvr-step-num">3</span><span>Cash out as soon as you reach the minimum threshold.</span></li>'
        "</ol>"
        f'<div class="hvr-card-foot"><div class="hvr-card-actions">{fc_btn}</div></div>'
        "</div></div>"
        '<div class="hvr-card">'
        '<div class="hvr-earn-head hvr-fb-deal">'
        '<div class="hvr-earn-head-top">'
        f'<div class="hvr-earn-brand"><span class="hvr-earn-logo-box"><img src="{pw_ico}" alt="Pawns.app" loading="lazy"></span>'
        '<h3 class="hvr-earn-name">Pawns.app</h3></div>'
        '<span class="hvr-earn-pill">Passive + Polls</span></div>'
        '<div class="hvr-earn-pills">'
        '<span class="hvr-earn-pill">Min. $5</span>'
        f'<span class="hvr-earn-pill"><img src="{pp_ico}" alt="PayPal">PayPal</span>'
        f'<span class="hvr-earn-pill"><img src="{btc_ico}" alt="Bitcoin">Bitcoin</span>'
        "</div></div>"
        '<div class="hvr-body">'
        '<h3 class="hvr-title">2. Pawns.app — Background &amp; Quick Polls</h3>'
        '<p class="hvr-muted" style="margin:6px 0 0">Share unused bandwidth safely in the background or answer short polls with a $5 minimum payout.</p>'
        '<ol class="hvr-steps">'
        '<li><span class="hvr-step-num">1</span><span>Install the official app on PC or phone.</span></li>'
        '<li><span class="hvr-step-num">2</span><span>Keep it running quietly in the background.</span></li>'
        '<li><span class="hvr-step-num">3</span><span>Withdraw directly once your balance hits $5.</span></li>'
        "</ol>"
        f'<div class="hvr-card-foot"><div class="hvr-card-actions">{pw_btn}</div></div>'
        "</div></div></div>"
    )

    tools_html = (
        '<div class="hvr-box">'
        "<h3>Honest Earnings Calculator (Zero Hype)</h3>"
        '<div class="hvr-bar">'
        '<select id="ec-reg" class="hvr-select" style="max-width:260px">'
        '<option value="1.0">USA / Canada / UK (Tier-1)</option>'
        '<option value="0.75">Western Europe (DE / FR / NL)</option>'
        '<option value="0.45">Other Regions</option>'
        "</select>"
        '<select id="ec-min" class="hvr-select" style="max-width:200px">'
        '<option value="15">15 min / day</option>'
        '<option value="30" selected>30 min / day</option>'
        '<option value="60">60 min / day</option>'
        "</select>"
        "</div>"
        '<p style="margin:10px 0 0">Realistic Estimate: <strong id="ec-out" style="color:var(--hvr-price-free);font-size:1.15rem">$35 - $74 / month</strong> '
        '<span class="hvr-muted">(varies by active offers; never guaranteed)</span></p>'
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
        ["No Pay-to-Rank", "12h Auto-Purge", "Zero Pop-Ups"],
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
        "<h3>Automated 12-Hour Purge</h3>"
        "<p>Expired coupons and ended giveaways are automatically detected and removed every 12 hours to keep the feed clean.</p></div>"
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
    updated: str,
    human_time: str,
    head_tag: str,
    script_tag: str,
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
        safe_url = _esc(item["url"])

        if cat == "coupon" and _is_ai_saas_coupon(item):
            sec_name, sec_url = "AI & SaaS Deals", "/ai-saas/"
        else:
            sec_name, sec_url = cat_nav_map.get(cat, ("All Offers", "/"))

        crumb_html = (
            '<nav class="hvr-offer-crumb" aria-label="Breadcrumb">'
            '<a href="/">Home</a> › '
            f'<a href="{sec_url}">{_esc(sec_name)}</a> › '
            f'<span>{_esc(store)}</span>'
            "</nav>"
        )

        hero_html = ""
        if img.startswith(("https://", "http://")):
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
                f'data-reveal-code="{_esc(code)}" data-reveal-url="{safe_url}">'
                '<span class="hvr-reveal-label">Show Code &amp; Go</span>'
                f'<span class="hvr-reveal-peek">{_esc(_mask_code(code))}</span>'
                "</button>"
                f'<a class="hvr-btn hvr-btn-alt" href="{safe_url}" '
                'target="_blank" rel="noopener noreferrer sponsored">'
                f"Open {_esc(store)}</a>{bm_btn}{share_btn}</div>"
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
                f'<a class="hvr-btn hvr-btn-green" href="{safe_url}" '
                'target="_blank" rel="noopener noreferrer sponsored">'
                f"{cta_txt}</a>{bm_btn}{share_btn}</div>"
            )

        store_cell = (
            f'<span style="display:inline-flex;align-items:center;gap:8px">'
            f"{_mini_logo_html(_brand_domain(raw_store), store)}<strong>{_esc(store)}</strong></span>"
        )
        spec_rows = [f"<tr><th>Platform / Store</th><td>{store_cell}</td></tr>"]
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
        if disc > 0:
            spec_rows.append(
                f'<tr><th>Discount</th><td><span class="hvr-save-tag">{disc}% OFF</span></td></tr>'
            )
        if cat == "deal":
            spec_rows.append(f"<tr><th>Historical Low</th><td>{low_txt}</td></tr>")
        spec_rows.append(f"<tr><th>Last Checked</th><td>{_esc(human_checked)}</td></tr>")
        if has_code:
            spec_rows.append(
                "<tr><th>Promo Code</th><td>Verified — click <strong>Show Code</strong> above</td></tr>"
            )

        # Related 1: More verified coupons from the same store
        same_store_coupons = [
            (c_it, c_sl)
            for c_it, c_sl in coupons_by_store.get(store.lower(), [])
            if c_sl != slug
        ][:4]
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
                '<a class="hvr-sec-link" href="/coupons/">All Coupons →</a>'
                "</div>"
                f'<div class="hvr-coupon-list">{"".join(c_rows)}</div>'
                "</section>"
            )

        # Related 2: Recommended deals matching visitor intent
        rec_cards: list[str] = []
        if cat in {"freebie", "deal"}:
            rec_pool = [(it, sl) for it, sl in deal_pairs if sl != slug][:3]
            rec_cards = [_card_html(it, sl, i) for i, (it, sl) in enumerate(rec_pool)]
            rec_title, rec_href = "Recommended Price Drops", "/deals/"
        else:
            rec_pool = [(it, sl) for it, sl in ai_saas_pairs if sl != slug][:3]
            rec_cards = [_saas_card_html(it, sl, i) for i, (it, sl) in enumerate(rec_pool)]
            rec_title, rec_href = "Recommended AI & Software Deals", "/ai-saas/"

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

        og_img = (
            img
            if img.startswith(("https://", "http://"))
            and not img.lower().split("?", 1)[0].endswith(".svg")
            else ""
        )

        page = "\n".join(
            [
                _front_matter(
                    f"{title} ({store})",
                    f"Verified {disc}% off offer on {store}. Checked {human_checked}.",
                    item["verified_at"],
                    image_url=og_img,
                ),
                head_tag,
                _offer_json_ld(item),
                crumb_html,
                disclosure_html,
                hero_html,
                action_bar,
                f'<table class="hvr-spec-table"><tbody>{"".join(spec_rows)}</tbody></table>',
                f'<div class="hvr-box"><h3>Offer Details</h3><p style="margin:0;line-height:1.6">{_esc(desc)}</p></div>',
                '<div class="hvr-box"><h3>Quick FAQ</h3>'
                f'<p style="margin:0;line-height:1.6"><strong>Is this {_esc(store)} offer active?</strong> '
                f"Yes, checked automatically on <code>{_esc(human_checked)}</code> and removed automatically once it expires.</p></div>",
                same_store_html,
                rec_html,
                _footer_html(human_time),
                script_tag,
            ]
        )
        (offers_dir / f"{slug}.md").write_text(page, encoding="utf-8")


def build_site(
    config_file: Path = CONFIG_FILE,
    data_file: Path = DATA_FILE,
    content_dir: Path = CONTENT_DIR,
) -> int:
    if not data_file.exists():
        LOGGER.error("Verified data file missing: %s", data_file)
        return 1

    apis_cfg = json.loads(config_file.read_text(encoding="utf-8"))
    data = json.loads(data_file.read_text(encoding="utf-8"))
    items: list[dict[str, Any]] = data.get("items", [])
    updated = str(
        data.get("updated_at", datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"))
    )
    human_time = _format_human_time(updated)

    content_dir.mkdir(parents=True, exist_ok=True)
    static_dir = content_dir.parent / "static"
    _generate_favicons(static_dir)
    head_tag, script_tag = _write_assets(static_dir)

    slugs = [(item, _slug(item["id"], i)) for i, item in enumerate(items)]
    _generate_pinterest_cards(static_dir, slugs)

    freebie_pairs = [(it, sl) for it, sl in slugs if it["category"] == "freebie"]
    deal_pairs = [(it, sl) for it, sl in slugs if it["category"] == "deal"]
    course_pairs = [(it, sl) for it, sl in slugs if it["category"] == "course"]
    software_pairs = [(it, sl) for it, sl in slugs if it["category"] == "software"]
    coupon_pairs = _sort_coupons(
        [(it, sl) for it, sl in slugs if it["category"] == "coupon"]
    )
    saas_coupon_pairs = [
        (it, sl) for it, sl in coupon_pairs if _is_ai_saas_coupon(it)
    ]
    ai_saas_pairs = saas_coupon_pairs + software_pairs

    _write_search_index(
        static_dir,
        coupon_pairs + course_pairs + software_pairs + freebie_pairs + deal_pairs,
    )
    _write_home(
        content_dir,
        apis_cfg,
        data,
        freebie_pairs,
        deal_pairs,
        coupon_pairs,
        course_pairs,
        ai_saas_pairs,
        head_tag,
        script_tag,
    )

    freebies = [
        _card_html(it, sl, i, "hvr-hidden" if i >= 12 else "")
        for i, (it, sl) in enumerate(freebie_pairs)
    ]
    deals = [
        _card_html(it, sl, i, "hvr-hidden" if i >= 12 else "")
        for i, (it, sl) in enumerate(deal_pairs)
    ]
    courses = [
        _course_card_html(it, sl, i, "hvr-hidden" if i >= 12 else "")
        for i, (it, sl) in enumerate(course_pairs)
    ]
    ai_saas_cards = [
        _saas_card_html(it, sl, i, "hvr-hidden" if i >= 12 else "")
        for i, (it, sl) in enumerate(ai_saas_pairs)
    ]
    coupons = [
        _coupon_row_html(it, sl, i, "hvr-hidden" if i >= 15 else "")
        for i, (it, sl) in enumerate(coupon_pairs)
    ]

    # 1. Free Courses Page
    course_val_total = sum(float(it.get("original_price", 0.0)) for it, _ in course_pairs)
    courses_banner = _section_banner(
        "courses",
        "Free Courses",
        "100% Free Online Courses & Certificates",
        "Limited-time 100% off English course coupons for AI, programming, cybersecurity, design, and business—verified and purged automatically.",
        f"{len(course_pairs)} Free Courses Today",
        [
            f"{len(course_pairs)} Active Courses",
            f"${course_val_total:.0f}+ Total Value" if course_val_total > 0 else "100% Free Coupons",
            "English Verified",
        ],
    )
    _write_filtered_page(
        content_dir / "courses/_index.md",
        "courses",
        "100% Free Courses Today",
        "Limited-time 100% off online courses in AI, programming, cybersecurity, and design.",
        updated,
        human_time,
        courses_banner,
        course_pairs,
        courses,
        container_cls="hvr-grid",
        page_size=12,
        head_tag=head_tag,
        script_tag=script_tag,
        empty_msg="Refreshing 100% free course feeds—new limited-time coupons appear automatically every 12 hours.",
    )

    # 2. AI & SaaS Deals Page
    free_sw_cnt = len(software_pairs)
    saas_code_cnt = sum(
        1 for it, _ in saas_coupon_pairs if _is_real_code(it.get("coupon_code", ""))
    )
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
        "AI Tools, SaaS Deals & Free Software",
        "Verified discounts on AI subscriptions, VPNs, software tools, and 100% free official licenses.",
        updated,
        human_time,
        ai_saas_banner,
        ai_saas_pairs,
        ai_saas_cards,
        container_cls="hvr-grid",
        page_size=12,
        head_tag=head_tag,
        script_tag=script_tag,
        top_strip_html=_coupon_store_strip(ai_saas_pairs),
        empty_msg="AI & SaaS offers sync automatically every 12 hours from verified software partners and giveaway feeds.",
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
        page_size=12,
        head_tag=head_tag,
        script_tag=script_tag,
    )

    # 4. Price Drops Page
    max_deal_disc = max((int(it.get("discount_percent", 0)) for it, _ in deal_pairs), default=0)
    hist_low_cnt = sum(1 for it, _ in deal_pairs if it.get("is_historical_low"))
    deals_banner = _section_banner(
        "deals",
        "Price Drops",
        "Verified Historical-Low Price Drops",
        "Genuine price drops tracked against historical records across Steam, GOG, Epic Games, and official digital stores.",
        f"Up to {max_deal_disc}% OFF" if max_deal_disc > 0 else "Live Price Radar",
        [
            f"{len(deal_pairs)} Verified Drops",
            f"{hist_low_cnt} Historical Lows",
            "Official Store Keys",
        ],
    )
    _write_filtered_page(
        content_dir / "deals/_index.md",
        "deals",
        "Verified Price Drops",
        "Real price drops filtered by historical lows and trusted stores.",
        updated,
        human_time,
        deals_banner,
        deal_pairs,
        deals,
        container_cls="hvr-grid",
        page_size=12,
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
        "Working English promo codes and instant store deals checked every 12 hours, with expired codes purged automatically.",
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

    _write_filtered_page(
        content_dir / "coupons/_index.md",
        "coupons",
        "Verified Global Coupons",
        "Active promo codes checked every 12 hours with expired codes purged.",
        updated,
        human_time,
        coupons_banner,
        coupon_pairs,
        coupons,
        container_cls="hvr-coupon-list",
        page_size=15,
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
        updated,
        human_time,
        head_tag,
        script_tag,
    )

    LOGGER.info("Generated Hugo content for %d verified offers.", len(slugs))
    return 0


if __name__ == "__main__":
    sys.exit(build_site())
