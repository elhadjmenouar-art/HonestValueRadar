import html
import json
import logging
import re
import sys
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

NO_CODE_VALUES = {"", "NOT REQUIRED", "NONE", "N/A", "NO CODE", "AUTO", "-"}

NON_ENGLISH_PROMO_PATTERNS = (
    r"[\u0400-\u04FF]",
    r"[\u4E00-\u9FFF]",
    r"[\u0600-\u06FF]",
    r"\bsuper\s+ofertas\b",
    r"\bdescuento\b",
    r"\bmejores\s+marcas\b",
    r"\bprecio\s+m[aá]s\s+bajo\b",
    r"\bdo\s+brasil\b",
    r"\bvendedores\s+locais\b",
    r"\bentrega\s+expressa\b",
    r"\bgutschein\b",
    r"\brabattcode\b",
    r"\bcodes?\s+promo\b",
    r"\br[eé]duction\b",
)

DESIGN_HEAD = """
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Plus+Jakarta+Sans:wght@600;700;800&display=swap" rel="stylesheet">
<script>
(function(){
  if (!localStorage.getItem("pref-theme")) {
    localStorage.setItem("pref-theme", "light");
    document.body.classList.remove("dark");
  }
})();
</script>
<style>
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
  --hvr-amber: #b45309;
  --hvr-amber-soft: #fffbeb;
  --hvr-amber-border: #fde68a;
  --hvr-shadow: 0 1px 2px rgba(15, 23, 42, .05), 0 6px 18px -6px rgba(15, 23, 42, .07);
  --hvr-shadow-hover: 0 18px 34px -12px rgba(15, 23, 42, .16);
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
  --hvr-accent-soft: rgba(99, 102, 241, .16);
  --hvr-green: #10b981;
  --hvr-green-hover: #34d399;
  --hvr-green-soft: rgba(16, 185, 129, .16);
  --hvr-amber: #fbbf24;
  --hvr-amber-soft: rgba(245, 158, 11, .12);
  --hvr-amber-border: rgba(245, 158, 11, .35);
  --hvr-shadow: 0 2px 12px rgba(0, 0, 0, .35);
  --hvr-shadow-hover: 0 18px 36px -10px rgba(0, 0, 0, .6);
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
}
h1, h2, h3, .logo a, .hvr-hero-title, .hvr-title, .hvr-c-title, .hvr-ft-brand {
  font-family: "Plus Jakarta Sans", "Inter", sans-serif;
}
.main { max-width: calc(var(--main-width) + var(--gap) * 2); padding-bottom: 12px; }
footer.footer { display: none !important; }
.header {
  position: sticky; top: 0; z-index: 60;
  background: rgba(248, 250, 252, .9);
  backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px);
  border-bottom: 1px solid var(--border);
}
.dark .header { background: rgba(9, 13, 22, .88); }
.nav { max-width: calc(var(--nav-width) + var(--gap) * 2); line-height: 64px; }
.logo { display: inline-flex; align-items: center; }
.logo a {
  display: inline-flex; align-items: center; gap: 9px;
  font-size: 1.3rem !important; font-weight: 800 !important; letter-spacing: -0.03em;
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
button#theme-toggle {
  display: inline-flex !important; align-items: center; justify-content: center;
  width: 36px; height: 36px; margin: auto 0 auto 12px !important; padding: 0;
  border-radius: 999px; border: 1.5px solid #cbd5e1;
  background: #ffffff; color: #0f172a;
  box-shadow: 0 2px 6px rgba(15, 23, 42, .08);
  cursor: pointer; transition: transform .18s ease, border-color .18s ease, background .18s ease, color .18s ease;
}
button#theme-toggle:hover {
  border-color: var(--hvr-accent); color: var(--hvr-accent); transform: scale(1.06);
}
button#theme-toggle svg { width: 18px; height: 18px; stroke: currentColor; stroke-width: 2.2; }
.dark button#theme-toggle {
  background: #1e293b; border-color: #334155; color: #fbbf24;
  box-shadow: 0 2px 10px rgba(0, 0, 0, .45);
}
.dark button#theme-toggle:hover { border-color: #fbbf24; }
#menu a {
  font-size: .9rem; font-weight: 600; color: var(--secondary);
  padding: 6px 11px; border-radius: 9px; transition: color .15s ease, background .15s ease;
}
#menu a:hover, #menu .active {
  color: var(--primary); background: var(--hvr-accent-soft); border-bottom: 0 !important;
}
.page-header { margin-bottom: 18px; }
.page-header h1 {
  font-size: clamp(1.65rem, 3vw, 2.2rem); font-weight: 800;
  letter-spacing: -0.03em; color: var(--primary); line-height: 1.18;
}
.post-description { color: var(--secondary); font-size: .96rem; margin-top: 6px; }
.post-content a[class*="hvr-"] { box-shadow: none !important; text-decoration: none !important; }
.post-content img.hvr-thumb, .post-content img.hvr-c-logo, .post-content img.hvr-hero-img { margin: 0 !important; }
.hvr-hero-box {
  position: relative; border: 1px solid var(--border);
  border-radius: 22px; padding: 32px 28px; margin: 6px 0 26px;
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
.hvr-pulse {
  width: 7px; height: 7px; border-radius: 50%; background: var(--hvr-green);
  animation: hvrRadarPulse 2.4s ease-in-out infinite;
}
.hvr-hero-title {
  margin: 0 0 10px !important; font-size: clamp(1.65rem, 3.2vw, 2.5rem);
  font-weight: 800; line-height: 1.15; letter-spacing: -0.035em; color: var(--primary); max-width: 820px;
}
.hvr-hero-title span {
  background: linear-gradient(120deg, #4f46e5, #059669, #2563eb);
  background-size: 200% 200%;
  -webkit-background-clip: text; background-clip: text; color: transparent;
  animation: hvrShimmer 6s ease-in-out infinite;
}
.hvr-hero-sub { margin: 0 0 22px !important; color: var(--secondary); font-size: .99rem; line-height: 1.58; max-width: 670px; }
.hvr-search-wrap { position: relative; display: flex; flex-wrap: wrap; gap: 12px; align-items: center; margin-bottom: 22px; }
.hvr-search-box { position: relative; flex: 1; min-width: 240px; max-width: 520px; }
.hvr-input {
  width: 100%; box-sizing: border-box; padding: 12px 16px;
  border: 1.5px solid var(--border); border-radius: 12px;
  background: var(--theme); color: var(--primary); font-size: .93rem; outline: none;
  transition: border-color .15s ease, box-shadow .15s ease;
}
.hvr-input:focus { border-color: var(--hvr-accent); box-shadow: 0 0 0 3px var(--hvr-accent-soft); }
.hvr-search-drop {
  position: absolute; top: calc(100% + 6px); left: 0; right: 0; z-index: 80;
  background: var(--entry); border: 1px solid var(--border); border-radius: 14px;
  box-shadow: 0 18px 40px -10px rgba(15, 23, 42, .22);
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
.hvr-s-pill {
  padding: 3px 8px; border-radius: 99px; font-size: .7rem; font-weight: 700;
  white-space: nowrap; background: var(--code-bg); color: var(--primary);
}
.hvr-meta-strip { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; font-size: .83rem; color: var(--secondary); }
.hvr-saved-pill {
  display: inline-flex; align-items: center; gap: 6px; padding: 7px 12px;
  border-radius: 10px; border: 1px solid var(--border); background: var(--theme);
  color: var(--primary); font-size: .82rem; font-weight: 700; cursor: pointer;
}
.hvr-saved-pill:hover { border-color: var(--hvr-accent); color: var(--hvr-accent); }
.hvr-cat-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin-top: 18px; }
.hvr-cat-card {
  display: flex; flex-direction: column; gap: 4px; padding: 15px 16px;
  border-radius: 14px; border: 1px solid var(--border); background: var(--theme);
  color: var(--primary) !important; transition: transform .15s ease, border-color .15s ease, box-shadow .15s ease;
}
.hvr-cat-card:hover { transform: translateY(-2px); border-color: var(--hvr-accent); box-shadow: var(--hvr-shadow); }
.hvr-cat-top { display: flex; justify-content: space-between; align-items: center; font-weight: 700; font-size: .93rem; }
.hvr-cat-count { padding: 2px 9px; border-radius: 99px; font-size: .74rem; font-weight: 700; background: var(--hvr-accent-soft); color: var(--hvr-accent); }
.hvr-cat-desc { font-size: .8rem; color: var(--secondary); line-height: 1.38; }
.hvr-sec-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin: 36px 0 16px; }
.hvr-sec-head h2 {
  display: inline-flex; align-items: center; gap: 10px;
  margin: 0 !important; font-size: 1.38rem; font-weight: 800; letter-spacing: -0.025em; color: var(--primary);
}
.hvr-sec-head h2::before {
  content: ""; width: 5px; height: 22px; border-radius: 99px;
  background: linear-gradient(180deg, #4f46e5, #059669); flex-shrink: 0;
}
.hvr-sec-link {
  display: inline-flex; align-items: center; gap: 5px; font-size: .85rem; font-weight: 700;
  color: var(--hvr-accent) !important; padding: 7px 14px; border-radius: 10px;
  background: var(--hvr-accent-soft); white-space: nowrap; transition: opacity .15s ease;
}
.hvr-sec-link:hover { opacity: .85; }
.hvr-layout { display: grid; grid-template-columns: 256px minmax(0, 1fr); gap: 22px; align-items: start; margin-top: 14px; }
.hvr-sidebar {
  position: sticky; top: 80px; background: var(--entry);
  border: 1px solid var(--border); border-radius: 18px; padding: 18px;
  box-shadow: var(--hvr-shadow);
}
.hvr-sb-head {
  display: flex; justify-content: space-between; align-items: center;
  margin-bottom: 14px; padding-bottom: 10px; border-bottom: 1px solid var(--border);
}
.hvr-sb-title { font-family: "Plus Jakarta Sans", sans-serif; font-size: .98rem; font-weight: 800; color: var(--primary); margin: 0; }
.hvr-sb-reset {
  background: transparent; border: 0; color: var(--hvr-accent);
  font-size: .78rem; font-weight: 700; cursor: pointer; padding: 2px 4px;
}
.hvr-sb-close {
  display: none; background: var(--code-bg); border: 0; border-radius: 8px;
  width: 30px; height: 30px; font-size: 1rem; color: var(--primary); cursor: pointer;
}
.hvr-fg { margin-bottom: 16px; }
.hvr-fg:last-child { margin-bottom: 0; }
.hvr-fg-label {
  display: block; font-size: .74rem; font-weight: 800; text-transform: uppercase;
  letter-spacing: .05em; color: var(--secondary); margin-bottom: 8px;
}
.hvr-chip-group { display: flex; flex-wrap: wrap; gap: 6px; }
.hvr-chip {
  padding: 6px 10px; border-radius: 9px; border: 1px solid var(--border);
  background: var(--theme); color: var(--content); font-size: .79rem; font-weight: 600;
  cursor: pointer; transition: all .14s ease;
}
.hvr-chip:hover { border-color: var(--hvr-accent); color: var(--hvr-accent); }
.hvr-chip.active { background: var(--hvr-accent); border-color: var(--hvr-accent); color: #ffffff; }
.hvr-store-list { display: flex; flex-direction: column; gap: 5px; max-height: 220px; overflow-y: auto; }
.hvr-store-opt {
  display: flex; justify-content: space-between; align-items: center; gap: 8px;
  width: 100%; padding: 7px 10px; border-radius: 9px; border: 1px solid transparent;
  background: transparent; color: var(--content); font-size: .82rem; font-weight: 600;
  cursor: pointer; text-align: left; transition: background .12s ease;
}
.hvr-store-opt:hover { background: var(--code-bg); }
.hvr-store-opt.active { background: var(--hvr-accent-soft); border-color: rgba(79, 70, 229, .28); color: var(--hvr-accent); }
.hvr-store-cnt { font-size: .73rem; padding: 1px 7px; border-radius: 99px; background: var(--code-bg); color: var(--secondary); }
.hvr-store-opt.active .hvr-store-cnt { background: var(--hvr-accent); color: #ffffff; }
.hvr-toggle-row {
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
  padding: 8px 10px; border-radius: 10px; border: 1px solid var(--border);
  background: var(--theme); font-size: .82rem; font-weight: 600; cursor: pointer;
}
.hvr-select {
  width: 100%; padding: 9px 11px; border-radius: 10px; border: 1.5px solid var(--border);
  background: var(--theme); color: var(--primary); font-size: .84rem; font-weight: 600;
}
.hvr-toolbar {
  display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
  gap: 10px; margin-bottom: 14px;
}
.hvr-mob-filter-btn { display: none; }
.hvr-count-txt { font-size: .86rem; font-weight: 600; color: var(--secondary); }
.hvr-drawer-bg {
  display: none; position: fixed; inset: 0; background: rgba(15, 23, 42, .52);
  backdrop-filter: blur(3px); z-index: 90;
}
.hvr-drawer-bg.open { display: block; }
.hvr-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 18px; margin: 0 0 22px; }
.hvr-card {
  display: flex; flex-direction: column; overflow: hidden; border: 1px solid var(--border);
  border-radius: 18px; background: var(--entry); box-shadow: var(--hvr-shadow);
  transition: transform .18s ease, box-shadow .18s ease, border-color .18s ease;
}
.hvr-card:hover { transform: translateY(-3px); box-shadow: var(--hvr-shadow-hover); border-color: rgba(79, 70, 229, .38); }
.hvr-media-wrap { position: relative; width: 100%; aspect-ratio: 16 / 9; overflow: hidden; background: #0f172a; }
.hvr-media-link { display: block; width: 100%; height: 100%; }
.hvr-thumb { width: 100%; height: 100%; object-fit: cover; object-position: center; display: block; border-radius: 0 !important; transition: transform .28s ease; }
.hvr-card:hover .hvr-thumb { transform: scale(1.04); }
.hvr-fallback {
  width: 100%; height: 100%; display: flex; flex-direction: column; align-items: center;
  justify-content: center; text-align: center; padding: 16px; color: #fff; box-sizing: border-box;
}
.hvr-fb-freebie { background: linear-gradient(135deg, #065f46, #10b981); }
.hvr-fb-deal { background: linear-gradient(135deg, #1e3a8a, #4f46e5); }
.hvr-fb-coupon { background: linear-gradient(135deg, #312e81, #7c3aed); }
.hvr-fb-store { font-size: 1.05rem; font-weight: 800; max-width: 90%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.hvr-fb-tag { margin-top: 6px; padding: 3px 10px; border-radius: 99px; background: rgba(255, 255, 255, .2); font-size: .74rem; font-weight: 700; }
.hvr-media-badges {
  position: absolute; bottom: 8px; left: 8px; display: flex; flex-wrap: wrap; gap: 5px; pointer-events: none;
}
.hvr-badge {
  display: inline-flex; align-items: center; padding: 3px 9px; border-radius: 8px;
  font-size: .69rem; font-weight: 800; letter-spacing: .02em;
  backdrop-filter: blur(8px); -webkit-backdrop-filter: blur(8px);
  box-shadow: 0 2px 8px rgba(0, 0, 0, .25);
}
.hvr-free { background: rgba(5, 150, 105, .92); color: #fff; }
.hvr-low { background: rgba(79, 70, 229, .92); color: #fff; }
.hvr-warn { background: rgba(217, 119, 6, .92); color: #fff; }
.hvr-bm-float {
  position: absolute; top: 8px; right: 8px; width: 32px; height: 32px;
  border-radius: 99px; border: 1px solid rgba(255, 255, 255, .28);
  background: rgba(15, 23, 42, .62); color: #ffffff;
  backdrop-filter: blur(8px); -webkit-backdrop-filter: blur(8px);
  display: inline-flex; align-items: center; justify-content: center;
  cursor: pointer; font-size: .9rem; transition: transform .15s ease, background .15s ease;
}
.hvr-bm-float:hover { transform: scale(1.08); background: rgba(15, 23, 42, .85); }
.hvr-bm-float.saved { background: #ef4444; border-color: #ef4444; color: #ffffff; }
.hvr-body { padding: 15px 16px 16px; display: flex; flex-direction: column; flex: 1; }
.hvr-store-row { display: flex; align-items: center; gap: 6px; margin-bottom: 7px; }
.hvr-store-tag {
  display: inline-block; max-width: 100%; padding: 3px 8px; border-radius: 7px;
  background: var(--code-bg); color: var(--secondary); font-size: .73rem; font-weight: 700;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.hvr-title-link { color: var(--primary) !important; display: block; margin-bottom: 12px; }
.hvr-title {
  margin: 0 !important; font-size: .99rem; font-weight: 700; line-height: 1.38;
  min-height: 2.76em;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
}
.hvr-title-link:hover .hvr-title { color: var(--hvr-accent); }
.hvr-card-foot {
  margin-top: auto; padding-top: 12px; border-top: 1px solid var(--border);
  display: flex; flex-direction: column; gap: 10px;
}
.hvr-price-row {
  display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: nowrap;
}
.hvr-price {
  margin: 0 !important; display: inline-flex; align-items: baseline; gap: 7px; white-space: nowrap;
}
.hvr-price-now { font-family: "Plus Jakarta Sans", sans-serif; font-size: 1.18rem; font-weight: 800; color: var(--primary); }
.hvr-price-free { font-family: "Plus Jakarta Sans", sans-serif; font-size: 1.1rem; font-weight: 800; color: var(--hvr-green); }
.hvr-price-was { font-size: .82rem; color: var(--secondary); text-decoration: line-through; }
.hvr-save-tag {
  padding: 2px 8px; border-radius: 7px; background: var(--hvr-green-soft); color: var(--hvr-green);
  font-size: .73rem; font-weight: 700; white-space: nowrap;
}
.hvr-card-actions { display: flex; align-items: center; gap: 7px; }
.hvr-card-cta { flex: 1; }
.hvr-coupon-list { display: flex; flex-direction: column; gap: 12px; margin: 0 0 22px; }
.hvr-coupon-row {
  display: grid; grid-template-columns: 112px minmax(0, 1fr) auto; align-items: center; gap: 16px;
  padding: 16px 18px; border: 1px solid var(--border); border-radius: 18px;
  background: var(--entry); box-shadow: var(--hvr-shadow);
  transition: transform .15s ease, border-color .15s ease, box-shadow .15s ease;
}
.hvr-coupon-row:hover { transform: translateY(-1px); border-color: rgba(79, 70, 229, .4); box-shadow: var(--hvr-shadow-hover); }
.hvr-c-left {
  display: flex; flex-direction: column; align-items: center; justify-content: center;
  text-align: center; padding: 12px 8px; border-radius: 13px;
  background: var(--hvr-accent-soft); border: 1px solid rgba(79, 70, 229, .16); min-height: 76px;
}
.hvr-c-disc { font-family: "Plus Jakarta Sans", sans-serif; font-size: 1.2rem; font-weight: 800; line-height: 1.1; color: var(--hvr-accent); }
.hvr-c-sub { margin-top: 4px; font-size: .66rem; font-weight: 700; letter-spacing: .05em; text-transform: uppercase; color: var(--secondary); }
.hvr-c-mid { min-width: 0; }
.hvr-c-top { display: flex; flex-wrap: wrap; align-items: center; gap: 7px; margin-bottom: 6px; }
.hvr-c-logo-wrap {
  display: inline-flex; align-items: center; justify-content: center;
  background: #ffffff; border: 1px solid #e2e8f0; border-radius: 6px; padding: 2px 7px; height: 24px;
}
.hvr-c-logo { max-height: 16px; max-width: 72px; object-fit: contain; display: block; }
.hvr-c-store { font-size: .8rem; font-weight: 700; color: var(--secondary); }
.hvr-verified-pill {
  display: inline-flex; align-items: center; gap: 4px; padding: 2px 8px; border-radius: 99px;
  background: var(--hvr-green-soft); color: var(--hvr-green); font-size: .71rem; font-weight: 700;
}
.hvr-fp-pill {
  display: inline-flex; align-items: center; padding: 2px 8px; border-radius: 99px;
  background: var(--hvr-amber-soft); color: var(--hvr-amber); border: 1px solid var(--hvr-amber-border);
  font-size: .7rem; font-weight: 700;
}
.hvr-c-title-link { color: var(--primary) !important; display: block; }
.hvr-c-title { margin: 0 !important; font-size: 1.03rem; font-weight: 700; line-height: 1.35; color: var(--primary); }
.hvr-c-title-link:hover .hvr-c-title { color: var(--hvr-accent); }
.hvr-c-meta { margin-top: 4px; font-size: .79rem; color: var(--secondary); }
.hvr-c-right { display: flex; align-items: center; gap: 7px; }
.hvr-reveal-btn {
  display: inline-flex; align-items: stretch; padding: 0;
  border: 1.5px dashed var(--hvr-accent); border-radius: 11px;
  background: var(--hvr-accent-soft); cursor: pointer; overflow: hidden;
  min-width: 176px; transition: transform .15s ease, box-shadow .15s ease;
}
.hvr-reveal-btn:hover { transform: translateY(-1px); box-shadow: 0 6px 16px rgba(79, 70, 229, .22); }
.hvr-reveal-label {
  flex: 1; display: flex; align-items: center; justify-content: center;
  padding: 10px 14px; background: var(--hvr-accent); color: #ffffff;
  font-size: .83rem; font-weight: 700; white-space: nowrap;
}
.hvr-reveal-btn:hover .hvr-reveal-label { background: var(--hvr-accent-hover); }
.hvr-reveal-peek {
  display: flex; align-items: center; justify-content: center; padding: 10px 10px;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: .79rem;
  font-weight: 700; color: var(--hvr-accent); letter-spacing: .04em; background: transparent;
}
.hvr-reveal-btn.is-revealed { border-style: solid; border-color: var(--hvr-green); background: var(--hvr-green-soft); }
.hvr-reveal-btn.is-revealed .hvr-reveal-label { background: var(--hvr-green); width: 100%; }
.hvr-reveal-btn.is-revealed .hvr-reveal-peek { display: none; }
.hvr-btn {
  display: inline-flex; align-items: center; justify-content: center; gap: 5px;
  padding: 9px 14px; border-radius: 10px; background: var(--hvr-accent);
  color: #ffffff !important; font-size: .83rem; font-weight: 700;
  border: 0; cursor: pointer; white-space: nowrap; transition: background .15s ease, transform .15s ease;
}
.hvr-btn:hover { background: var(--hvr-accent-hover); }
.hvr-btn-green { background: var(--hvr-green); }
.hvr-btn-green:hover { background: var(--hvr-green-hover); }
.hvr-btn-alt { background: transparent; color: var(--primary) !important; border: 1px solid var(--border); font-weight: 600; }
.hvr-btn-alt:hover { background: var(--code-bg); }
.hvr-btn-sq {
  width: 36px; height: 36px; padding: 0; border-radius: 10px;
  border: 1px solid var(--border); background: var(--theme); color: var(--secondary);
  display: inline-flex; align-items: center; justify-content: center; cursor: pointer; font-size: .88rem;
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
.hvr-earn-head {
  padding: 20px 22px; color: #ffffff; display: flex; flex-direction: column; gap: 10px;
}
.hvr-earn-head-top { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.hvr-earn-name { font-family: "Plus Jakarta Sans", sans-serif; font-size: 1.35rem; font-weight: 800; margin: 0; }
.hvr-earn-pills { display: flex; flex-wrap: wrap; gap: 6px; }
.hvr-earn-pill { padding: 3px 9px; border-radius: 99px; background: rgba(255, 255, 255, .18); font-size: .72rem; font-weight: 700; }
.hvr-steps { list-style: none; padding: 0 !important; margin: 12px 0 16px !important; display: flex; flex-direction: column; gap: 9px; }
.hvr-steps li { display: flex; align-items: flex-start; gap: 10px; font-size: .88rem; line-height: 1.45; color: var(--content); }
.hvr-step-num {
  width: 22px; height: 22px; border-radius: 99px; flex-shrink: 0;
  background: var(--hvr-accent-soft); color: var(--hvr-accent);
  font-size: .74rem; font-weight: 800; display: inline-flex; align-items: center; justify-content: center; margin-top: 1px;
}
.hvr-skip-box {
  border: 1px solid var(--hvr-amber-border); background: var(--hvr-amber-soft);
  border-radius: 18px; padding: 20px 22px; margin: 20px 0;
}
.hvr-skip-box h3 { margin: 0 0 12px !important; color: var(--hvr-amber); font-size: 1.08rem; font-weight: 800; }
.hvr-skip-list { list-style: none; padding: 0 !important; margin: 0 !important; display: flex; flex-direction: column; gap: 10px; }
.hvr-skip-list li { font-size: .9rem; line-height: 1.5; color: var(--content); }
.hvr-trust-hero {
  border: 1px solid var(--border); border-radius: 18px; padding: 22px 24px; margin: 14px 0 22px;
  background: linear-gradient(135deg, var(--hvr-accent-soft), var(--hvr-green-soft));
}
.hvr-trust-hero h2 { margin: 0 0 8px !important; font-size: 1.28rem; font-weight: 800; color: var(--primary); }
.hvr-trust-hero p { margin: 0 !important; font-size: .95rem; line-height: 1.6; color: var(--content); }
.hvr-rules-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; margin: 14px 0 24px; }
.hvr-rule-card {
  border: 1px solid var(--border); border-radius: 16px; padding: 18px 20px;
  background: var(--entry); box-shadow: var(--hvr-shadow);
}
.hvr-rule-num {
  display: inline-flex; align-items: center; justify-content: center;
  width: 28px; height: 28px; border-radius: 9px; margin-bottom: 10px;
  background: var(--hvr-accent-soft); color: var(--hvr-accent);
  font-family: "Plus Jakarta Sans", sans-serif; font-size: .85rem; font-weight: 800;
}
.hvr-rule-card h3 { margin: 0 0 6px !important; font-size: 1.02rem; font-weight: 800; color: var(--primary); }
.hvr-rule-card p { margin: 0 !important; font-size: .88rem; line-height: 1.55; color: var(--secondary); }
.hvr-hero-offer { margin: 14px 0 20px; border-radius: 18px; overflow: hidden; border: 1px solid var(--border); background: var(--entry); box-shadow: var(--hvr-shadow); }
.hvr-hero-img { width: 100%; max-height: 320px; object-fit: cover; display: block; }
.hvr-hero-coupon-banner {
  padding: 32px 20px; display: flex; align-items: center; justify-content: center; gap: 16px;
  background: linear-gradient(135deg, var(--hvr-accent-soft), var(--hvr-green-soft));
}
.hvr-hero-coupon-banner img {
  max-height: 54px; max-width: 180px; object-fit: contain;
  background: #ffffff; padding: 10px 18px; border-radius: 12px; box-shadow: var(--hvr-shadow);
}
.hvr-spec-table { width: 100%; border-collapse: collapse; margin: 16px 0; border-radius: 14px; overflow: hidden; border: 1px solid var(--border); background: var(--entry); }
.hvr-spec-table th, .hvr-spec-table td { padding: 11px 14px; text-align: left; border-bottom: 1px solid var(--border); font-size: .9rem; }
.hvr-spec-table th { width: 34%; color: var(--secondary); font-weight: 600; background: var(--code-bg); }
.hvr-spec-table tr:last-child th, .hvr-spec-table tr:last-child td { border-bottom: 0; }
.hvr-footer {
  margin-top: 48px; border-top: 1px solid var(--border); padding: 34px 0 24px;
}
.hvr-ft-grid { display: grid; grid-template-columns: 1.4fr 1fr 1fr; gap: 26px; margin-bottom: 24px; }
.hvr-ft-brand {
  display: inline-flex; align-items: center; gap: 8px; font-size: 1.15rem; font-weight: 800;
  background: linear-gradient(120deg, #4f46e5, #059669, #2563eb);
  background-size: 200% 200%; -webkit-background-clip: text; background-clip: text; color: transparent;
  animation: hvrShimmer 6s ease-in-out infinite; margin-bottom: 8px;
}
.hvr-ft-text { font-size: .84rem; line-height: 1.6; color: var(--secondary); margin: 0; }
.hvr-ft-head { font-family: "Plus Jakarta Sans", sans-serif; font-size: .82rem; font-weight: 800; text-transform: uppercase; letter-spacing: .06em; color: var(--primary); margin: 0 0 10px; }
.hvr-ft-links { list-style: none; padding: 0 !important; margin: 0 !important; display: flex; flex-direction: column; gap: 7px; }
.hvr-ft-links a { font-size: .85rem; font-weight: 600; color: var(--secondary) !important; }
.hvr-ft-links a:hover { color: var(--hvr-accent) !important; }
.hvr-ft-badges { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }
.hvr-ft-badge { padding: 4px 10px; border-radius: 99px; background: var(--code-bg); color: var(--secondary); font-size: .74rem; font-weight: 700; }
.hvr-ft-bottom {
  padding-top: 16px; border-top: 1px solid var(--border);
  display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 10px;
  font-size: .79rem; color: var(--secondary);
}
.hvr-toast {
  position: fixed; bottom: 22px; left: 50%; transform: translateX(-50%) translateY(20px);
  background: #0f172a; color: #ffffff; padding: 10px 18px; border-radius: 12px;
  font-size: .84rem; font-weight: 700; box-shadow: 0 12px 28px rgba(0, 0, 0, .28);
  opacity: 0; pointer-events: none; transition: opacity .2s ease, transform .2s ease; z-index: 120;
}
.hvr-toast.show { opacity: 1; transform: translateX(-50%) translateY(0); }
.hvr-modal-bg {
  display: none; position: fixed; inset: 0; background: rgba(15, 23, 42, .55);
  backdrop-filter: blur(4px); z-index: 110; align-items: center; justify-content: center; padding: 16px;
}
.hvr-modal-bg.open { display: flex; }
.hvr-modal {
  width: 100%; max-width: 520px; max-height: 78vh; overflow-y: auto;
  background: var(--entry); border: 1px solid var(--border); border-radius: 20px;
  padding: 20px 22px; box-shadow: 0 24px 48px rgba(0, 0, 0, .3);
}
.hvr-hidden { display: none !important; }
@media (max-width: 1024px) {
  .hvr-layout { grid-template-columns: 1fr; }
  .hvr-sidebar {
    position: fixed; top: 0; left: 0; bottom: 0; width: 290px; max-width: 85vw;
    z-index: 100; border-radius: 0 20px 20px 0; overflow-y: auto;
    transform: translateX(-110%); transition: transform .22s ease;
  }
  .hvr-sidebar.open { transform: translateX(0); }
  .hvr-sb-close { display: inline-flex; align-items: center; justify-content: center; }
  .hvr-mob-filter-btn { display: inline-flex; }
  .hvr-cat-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .hvr-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 680px) {
  .hvr-hero-box { padding: 20px 16px; border-radius: 18px; }
  .hvr-grid, .hvr-earn-grid, .hvr-rules-grid, .hvr-ft-grid { grid-template-columns: 1fr; gap: 14px; }
  .hvr-cat-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
  .hvr-coupon-row { grid-template-columns: 88px minmax(0, 1fr); gap: 12px; padding: 14px; }
  .hvr-c-left { min-height: 68px; padding: 10px 6px; }
  .hvr-c-disc { font-size: 1.02rem; }
  .hvr-c-right { grid-column: 1 / -1; width: 100%; }
  .hvr-reveal-btn { flex: 1; }
  .hvr-c-right > .hvr-btn { flex: 1; }
}
</style>
""".strip()

INTERACTIVE_SCRIPT = """
<div id="hvr-toast" class="hvr-toast" role="status" aria-live="polite"></div>
<script>
(function(){
  const SK='hvr_saved_total';
  const WK='hvr_watchlist';
  let toastT=null;
  function toast(msg){
    const t=document.getElementById('hvr-toast');
    if(!t)return;
    t.textContent=msg;t.classList.add('show');
    clearTimeout(toastT);
    toastT=setTimeout(function(){t.classList.remove('show');},2200);
  }
  function getS(){return parseFloat(localStorage.getItem(SK)||'0')||0;}
  function getW(){
    try{return JSON.parse(localStorage.getItem(WK)||'[]')||[];}
    catch(e){return [];}
  }
  function setW(arr){localStorage.setItem(WK,JSON.stringify(arr));}
  function syncUI(){
    const v=getS().toFixed(2);
    document.querySelectorAll('.hvr-saved-val').forEach(e=>{e.textContent='$'+v;});
    const w=getW();
    const wSet=new Set(w.map(x=>x.slug));
    document.querySelectorAll('.hvr-bm-count').forEach(e=>{e.textContent=String(w.length);});
    document.querySelectorAll('[data-bm-slug]').forEach(btn=>{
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
      const idx=w.findIndex(x=>x.slug===slug);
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
      if(firstClick&&url){
        window.open(url,'_blank','noopener,noreferrer');
      }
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
  window.__hvrWatchlist=getW;
  window.__hvrSyncUI=syncUI;
  syncUI();
})();
</script>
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
    cleaned = re.sub(r"\s+(WW|Global|US|UK|EU)$", "", str(raw_store or "").strip(), flags=re.I)
    return cleaned or "Official Store"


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


def _front_matter(title: str, desc: str, date_iso: str) -> str:
    return "\n".join(
        [
            "---",
            f"title: {json.dumps(title)}",
            f"description: {json.dumps(desc)}",
            f"date: {json.dumps(date_iso)}",
            "draft: false",
            "---",
            "",
        ]
    )


def _footer_html(human_time: str) -> str:
    year = datetime.now(UTC).year
    return (
        '<footer class="hvr-footer">'
        '<div class="hvr-ft-grid">'
        "<div>"
        '<div class="hvr-ft-brand">● HonestValueRadar</div>'
        '<p class="hvr-ft-text">Automated radar for verified promo codes, '
        "100% free official games, and historical-low price drops. Free to use "
        "with no accounts required; partner links may earn a referral "
        "commission at zero extra cost to you.</p>"
        "</div>"
        "<div>"
        '<div class="hvr-ft-head">Explore</div>'
        '<ul class="hvr-ft-links">'
        '<li><a href="/coupons/">Verified Global Coupons</a></li>'
        '<li><a href="/freebies/">100% Free Games &amp; Software</a></li>'
        '<li><a href="/deals/">Historical-Low Price Drops</a></li>'
        '<li><a href="/earn/">Earn Hub &amp; Guides</a></li>'
        '<li><a href="/transparency/">Trust Policy &amp; Disclosure</a></li>'
        "</ul>"
        "</div>"
        "<div>"
        '<div class="hvr-ft-head">Radar Status</div>'
        f'<p class="hvr-ft-text">Last auto-verification:<br><strong>{_esc(human_time)}</strong></p>'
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
    img = str(item.get("image", "")).strip()

    fb_tag = (
        "100% FREE GIVEAWAY"
        if cat == "freebie"
        else (f"-{disc}% PRICE DROP" if disc > 0 else "VERIFIED DEAL")
    )
    fb_cls = f"hvr-fallback hvr-fb-{cat}"

    if img.startswith(("https://", "http://")):
        inner = (
            f'<img class="hvr-thumb" src="{_esc(img)}" alt="{title}" '
            'loading="lazy" decoding="async" '
            "onerror=\"this.style.display='none';"
            "this.nextElementSibling.style.display='flex';\">"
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
    store = _esc(raw_store)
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
        price_left = f'<div class="hvr-price"><span class="hvr-price-free">FREE</span>{was_html}</div>'
        save_tag = f'<span class="hvr-save-tag">Save ${orig:.2f}</span>' if orig > 0 else ""
    elif orig > 0:
        price_left = (
            f'<div class="hvr-price"><span class="hvr-price-now">${sale:.2f}</span>'
            f'<span class="hvr-price-was">${orig:.2f}</span></div>'
        )
        save_tag = f'<span class="hvr-save-tag">-${saved:.2f}</span>' if saved > 0 else ""
    else:
        price_left = f'<div class="hvr-price"><span class="hvr-price-now">-{disc}% OFF</span></div>'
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
        f'<div class="hvr-store-row"><span class="hvr-store-tag">{store}</span></div>'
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

    if disc > 0:
        left_big = f"{disc}% OFF"
    else:
        left_big = "CODE" if has_code else "DEAL"
    left_sub = "Promo Code" if has_code else "Auto Deal"

    logo_html = ""
    if img.startswith(("https://", "http://")):
        logo_html = (
            '<span class="hvr-c-logo-wrap">'
            f'<img class="hvr-c-logo" src="{_esc(img)}" alt="{safe_store}" '
            'loading="lazy" decoding="async" '
            "onerror=\"this.parentElement.style.display='none';\">"
            "</span>"
        )

    badge_txt = "✓ Verified Code" if has_code else "✓ Verified Deal"
    fine_print_html = "".join(
        f'<span class="hvr-fp-pill">{_esc(tag)}</span>'
        for tag in _extract_fine_print(item)
    )
    meta_txt = (
        "Click Show Code to copy &amp; activate at checkout"
        if has_code
        else "Discount applies automatically through verified store link"
    )

    if has_code:
        safe_code = _esc(code)
        masked = _esc(_mask_code(code))
        action_html = (
            f'<button class="hvr-reveal-btn" type="button" '
            f'data-reveal-code="{safe_code}" data-reveal-url="{url}">'
            '<span class="hvr-reveal-label">Show Code</span>'
            f'<span class="hvr-reveal-peek">{masked}</span>'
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

    search_key = _esc(f"{clean_title} {store_norm}".lower())
    cls_str = f"hvr-coupon-row hvr-item {extra_cls}".strip()
    ctype = "code" if has_code else "deal"

    return (
        f'<div class="{cls_str}" data-idx="{idx}" data-slug="{_esc(slug)}" '
        f'data-low="1" data-type="{ctype}" data-store="{_esc(store_norm.lower())}" '
        f'data-disc="{disc}" data-search="{search_key}">'
        '<div class="hvr-c-left">'
        f'<span class="hvr-c-disc">{left_big}</span>'
        f'<span class="hvr-c-sub">{left_sub}</span>'
        "</div>"
        '<div class="hvr-c-mid">'
        '<div class="hvr-c-top">'
        f"{logo_html}"
        f'<span class="hvr-c-store">{safe_store}</span>'
        f'<span class="hvr-verified-pill">{badge_txt}</span>'
        f"{fine_print_html}"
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
        "seller": {"@type": "Organization", "name": item["store"]},
    }
    img = str(item.get("image", "")).strip()
    if img.startswith(("https://", "http://")):
        offer_ld["image"] = img
    faq_ld = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {
                "@type": "Question",
                "name": f"Is this {item['store']} offer verified?",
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
        "</script>\n"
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
    freebie_pairs: list[tuple[dict[str, Any], str]],
    deal_pairs: list[tuple[dict[str, Any], str]],
    coupon_pairs: list[tuple[dict[str, Any], str]],
) -> None:
    static_dir.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, Any]] = []
    for item, slug in coupon_pairs + freebie_pairs + deal_pairs:
        cat = item["category"]
        store = _normalize_store(item.get("store", ""))
        disc = int(item.get("discount_percent", 0))
        code = str(item.get("coupon_code", "")).strip()
        title = (
            _clean_coupon_title(item["title"], code, store, disc)
            if cat == "coupon"
            else str(item["title"])
        )
        if cat == "freebie":
            badge = "100% FREE"
        elif cat == "coupon":
            badge = f"{disc}% OFF" if disc > 0 else "COUPON"
        else:
            sale = float(item.get("sale_price", 0.0))
            badge = f"${sale:.2f}" if sale > 0 else f"-{disc}%"
        records.append(
            {
                "t": title,
                "s": store,
                "c": cat,
                "b": badge,
                "u": f"/offers/{slug}/",
                "k": f"{title} {store} {cat}".lower(),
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
) -> None:
    updated = data.get("updated_at", datetime.now(UTC).isoformat())
    human_time = _format_human_time(updated)

    freebie_cards = [_card_html(it, sl, i) for i, (it, sl) in enumerate(freebie_pairs)]
    deal_cards = [_card_html(it, sl, i) for i, (it, sl) in enumerate(deal_pairs)]
    coupon_rows = [_coupon_row_html(it, sl, i) for i, (it, sl) in enumerate(coupon_pairs)]

    ad_html = _ad_slot(apis_cfg)
    sections_html = "\n".join(
        [
            _home_coupon_section(
                "Trending Verified Coupons",
                "/coupons/",
                coupon_rows[:6],
                len(coupon_rows),
            ),
            _home_grid_section(
                "100% Free Games & Software Today",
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

    home_interactive = """
<div id="hvr-wl-modal" class="hvr-modal-bg" role="dialog" aria-modal="true" aria-label="Saved Watchlist">
<div class="hvr-modal">
<div class="hvr-sb-head">
<h3 class="hvr-sb-title">Your Saved Watchlist</h3>
<button id="hvr-wl-close" class="hvr-btn-sq" type="button" aria-label="Close">✕</button>
</div>
<div id="hvr-wl-body"></div>
</div>
</div>
<script>
(function(){
  const q=document.getElementById('hvr-home-q');
  const drop=document.getElementById('hvr-search-drop');
  let indexData=null;
  function loadIdx(){
    if(indexData)return Promise.resolve(indexData);
    return fetch('/search-index.json').then(r=>r.json()).then(d=>{indexData=d;return d;}).catch(()=>[]);
  }
  function renderDrop(term){
    if(!drop)return;
    if(!term){drop.classList.remove('open');drop.innerHTML='';return;}
    loadIdx().then(list=>{
      const hits=list.filter(x=>x.k.includes(term)).slice(0,8);
      if(!hits.length){
        drop.innerHTML='<div class="hvr-s-item"><span class="hvr-muted">No matching offers found.</span></div>';
      }else{
        drop.innerHTML=hits.map(x=>(
          '<a class="hvr-s-item" href="'+x.u+'">'
          +'<div><div class="hvr-s-title">'+x.t.replace(/</g,'&lt;')+'</div>'
          +'<div class="hvr-s-sub">'+x.s.replace(/</g,'&lt;')+'</div></div>'
          +'<span class="hvr-s-pill">'+x.b.replace(/</g,'&lt;')+'</span></a>'
        )).join('');
      }
      drop.classList.add('open');
    });
  }
  if(q){
    q.addEventListener('focus',function(){loadIdx();});
    q.addEventListener('input',function(){
      const t=(q.value||'').toLowerCase().trim();
      renderDrop(t);
    });
    document.addEventListener('click',function(ev){
      if(drop&&!ev.target.closest('.hvr-search-box')){drop.classList.remove('open');}
    });
  }
  const openBtn=document.getElementById('hvr-wl-open');
  const modal=document.getElementById('hvr-wl-modal');
  const closeBtn=document.getElementById('hvr-wl-close');
  const body=document.getElementById('hvr-wl-body');
  function renderWL(){
    if(!body)return;
    const list=(window.__hvrWatchlist?window.__hvrWatchlist():[]);
    if(!list.length){
      body.innerHTML='<p class="hvr-muted">No saved offers yet. Tap ♡ on any deal or coupon to bookmark it here.</p>';
      return;
    }
    body.innerHTML=list.map(x=>(
      '<a class="hvr-s-item" href="/offers/'+x.slug+'/">'
      +'<div><div class="hvr-s-title">'+String(x.title).replace(/</g,'&lt;')+'</div>'
      +'<div class="hvr-s-sub">'+String(x.store||'').replace(/</g,'&lt;')+'</div></div>'
      +'<span class="hvr-s-pill">Open →</span></a>'
    )).join('');
  }
  if(openBtn&&modal){
    openBtn.addEventListener('click',function(){renderWL();modal.classList.add('open');});
    if(closeBtn)closeBtn.addEventListener('click',function(){modal.classList.remove('open');});
    modal.addEventListener('click',function(ev){if(ev.target===modal)modal.classList.remove('open');});
  }
})();
</script>
""".strip()

    body = "\n".join(
        [
            _front_matter(
                "HonestValueRadar — Verified Coupons, Freebies & Price Drops",
                "Verified promo codes, 100% free official games, historical-low "
                "price drops, and honest reward guides updated every 12 hours.",
                updated,
            ),
            DESIGN_HEAD,
            '<div class="hvr-hero-box">',
            '<div class="hvr-pill-live"><span class="hvr-pulse"></span>'
            f"Auto-Verified Every 12 Hours · {_esc(human_time)}</div>",
            '<h1 class="hvr-hero-title">Stop Paying Full Price. '
            "<span>Verified Coupons, Freebies &amp; Real Drops.</span></h1>",
            '<p class="hvr-hero-sub">Every promo code, 100% free game giveaway, '
            "and historical-low price drop is pulled directly from official "
            "feeds—with expired offers purged automatically and zero pop-ups.</p>",
            '<div class="hvr-search-wrap">',
            '<div class="hvr-search-box">'
            '<input id="hvr-home-q" class="hvr-input" type="search" autocomplete="off" '
            'placeholder="Search all coupons, free games, or stores...">'
            '<div id="hvr-search-drop" class="hvr-search-drop"></div></div>',
            '<div class="hvr-meta-strip">'
            '<button id="hvr-wl-open" class="hvr-saved-pill" type="button">'
            '♥ Saved (<span class="hvr-bm-count">0</span>)</button>'
            '<span>Tracked Savings: <strong class="hvr-saved-val">$0.00</strong></span>'
            "</div></div>",
            '<div class="hvr-cat-grid">',
            '<a class="hvr-cat-card" href="/coupons/">'
            '<div class="hvr-cat-top"><span>Global Coupons</span>'
            f'<span class="hvr-cat-count">{len(coupon_rows)}</span></div>'
            '<span class="hvr-cat-desc">Working promo codes &amp; instant store discounts</span></a>',
            '<a class="hvr-cat-card" href="/freebies/">'
            '<div class="hvr-cat-top"><span>100% Free Today</span>'
            f'<span class="hvr-cat-count">{len(freebie_cards)}</span></div>'
            '<span class="hvr-cat-desc">Official paid PC &amp; mobile games at $0.00</span></a>',
            '<a class="hvr-cat-card" href="/deals/">'
            '<div class="hvr-cat-top"><span>Price Drops</span>'
            f'<span class="hvr-cat-count">{len(deal_cards)}</span></div>'
            '<span class="hvr-cat-desc">Real historical-low discounts on trusted stores</span></a>',
            '<a class="hvr-cat-card" href="/earn/">'
            '<div class="hvr-cat-top"><span>Earn Hub</span>'
            '<span class="hvr-cat-count">Guides</span></div>'
            '<span class="hvr-cat-desc">Zero-hype reward platforms &amp; skip lists</span></a>',
            "</div></div>",
            ad_html,
            sections_html,
            _footer_html(human_time),
            home_interactive,
            INTERACTIVE_SCRIPT,
        ]
    )
    (content_dir / "_index.md").write_text(body, encoding="utf-8")


def _build_store_options(
    counts: Counter[str], attr_name: str, all_label: str
) -> str:
    total = sum(counts.values())
    rows = [
        f'<button class="hvr-store-opt active" type="button" {attr_name}="all">'
        f'<span>{all_label}</span><span class="hvr-store-cnt">{total}</span></button>'
    ]
    for name, cnt in counts.most_common(14):
        rows.append(
            f'<button class="hvr-store-opt" type="button" {attr_name}="{_esc(name.lower())}">'
            f'<span>{_esc(name)}</span><span class="hvr-store-cnt">{cnt}</span></button>'
        )
    return "".join(rows)


def _write_filtered_page(
    path: Path,
    mode: str,
    title: str,
    desc: str,
    updated: str,
    human_time: str,
    pairs: list[tuple[dict[str, Any], str]],
    rendered_items: list[str],
    container_cls: str,
    page_size: int,
    extra_top: str = "",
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

    remaining = max(0, total - page_size)
    load_more_html = (
        '<div class="hvr-load-wrap" id="hvr-load-wrap">'
        '<button id="hvr-load-btn" class="hvr-btn hvr-btn-alt" type="button">'
        f"Load More ({remaining} remaining)</button></div>"
        if remaining > 0
        else ""
    )

    if rendered_items:
        main_block = (
            '<div id="hvr-drawer-bg" class="hvr-drawer-bg"></div>'
            '<div class="hvr-layout">'
            '<aside id="hvr-sidebar" class="hvr-sidebar" aria-label="Filters">'
            '<div class="hvr-sb-head">'
            '<h3 class="hvr-sb-title">Filters</h3>'
            '<div style="display:flex;align-items:center;gap:6px">'
            '<button id="hvr-sb-reset" class="hvr-sb-reset" type="button">Reset</button>'
            '<button id="hvr-sb-close" class="hvr-sb-close" type="button" aria-label="Close">✕</button>'
            "</div></div>"
            '<div class="hvr-fg"><span class="hvr-fg-label">Search</span>'
            '<input id="hvr-q" class="hvr-input" type="search" placeholder="Title or store..."></div>'
            f"{specific_filters}"
            '<div class="hvr-fg"><span class="hvr-fg-label">Sort By</span>'
            f'<select id="hvr-sort" class="hvr-select">{sort_options}</select></div>'
            '<div class="hvr-fg">'
            '<label class="hvr-toggle-row"><span>♥ Saved Only</span>'
            '<input id="hvr-f-saved" type="checkbox"></label></div>'
            "</aside>"
            "<div>"
            '<div class="hvr-toolbar">'
            '<button id="hvr-mob-filter" class="hvr-btn hvr-btn-alt hvr-mob-filter-btn" type="button">'
            '☰ Filters</button>'
            f'<span id="hvr-count" class="hvr-count-txt">Showing {min(total, page_size)} of {total} verified offers</span>'
            "</div>"
            f'<div class="{container_cls}" id="hvr-list">{"".join(rendered_items)}</div>'
            '<div id="hvr-empty" class="hvr-box hvr-hidden">'
            "No offers match your current filters. Try resetting filters on the side.</div>"
            f"{load_more_html}"
            "</div></div>"
        )
        filter_script = f"""
<script>
(function(){{
  const listEl=document.getElementById('hvr-list');
  if(!listEl)return;
  const items=Array.from(listEl.querySelectorAll('.hvr-item'));
  const q=document.getElementById('hvr-q');
  const sortEl=document.getElementById('hvr-sort');
  const lowEl=document.getElementById('hvr-f-low');
  const savedEl=document.getElementById('hvr-f-saved');
  const moreBtn=document.getElementById('hvr-load-btn');
  const moreWrap=document.getElementById('hvr-load-wrap');
  const countEl=document.getElementById('hvr-count');
  const emptyEl=document.getElementById('hvr-empty');
  const sb=document.getElementById('hvr-sidebar');
  const bg=document.getElementById('hvr-drawer-bg');
  const mobBtn=document.getElementById('hvr-mob-filter');
  const closeBtn=document.getElementById('hvr-sb-close');
  const resetBtn=document.getElementById('hvr-sb-reset');
  const step={page_size};
  let shown=step;
  const st={{type:'all',disc:0,store:'all',plat:'all',val:0,price:9999}};
  function openDrawer(on){{
    if(sb)sb.classList.toggle('open',on);
    if(bg)bg.classList.toggle('open',on);
  }}
  if(mobBtn)mobBtn.addEventListener('click',()=>openDrawer(true));
  if(closeBtn)closeBtn.addEventListener('click',()=>openDrawer(false));
  if(bg)bg.addEventListener('click',()=>openDrawer(false));
  function bindGroup(attr,key,isNum){{
    document.querySelectorAll('['+attr+']').forEach(btn=>{{
      btn.addEventListener('click',function(){{
        document.querySelectorAll('['+attr+']').forEach(b=>b.classList.remove('active'));
        btn.classList.add('active');
        const raw=btn.getAttribute(attr);
        st[key]=isNum?parseFloat(raw||'0'):raw;
        run();
      }});
    }});
  }}
  bindGroup('data-f-type','type',false);
  bindGroup('data-f-disc','disc',true);
  bindGroup('data-f-store','store',false);
  bindGroup('data-f-plat','plat',false);
  bindGroup('data-f-val','val',true);
  bindGroup('data-f-price','price',true);
  function run(){{
    const term=(q&&q.value||'').toLowerCase().trim();
    const lowOnly=Boolean(lowEl&&lowEl.checked);
    const savedOnly=Boolean(savedEl&&savedEl.checked);
    const sortVal=sortEl?sortEl.value:'default';
    const wSet=new Set((window.__hvrWatchlist?window.__hvrWatchlist():[]).map(x=>x.slug));
    const filtering=Boolean(term)||lowOnly||savedOnly||st.type!=='all'||st.disc>0||st.store!=='all'||st.plat!=='all'||st.val>0||st.price<9999;
    const ordered=items.slice().sort((a,b)=>{{
      if(sortVal==='disc-desc')return (parseInt(b.dataset.disc||'0',10)-parseInt(a.dataset.disc||'0',10));
      if(sortVal==='price-asc')return (parseFloat(a.dataset.price||'0')-parseFloat(b.dataset.price||'0'));
      if(sortVal==='val-desc')return (parseFloat(b.dataset.orig||'0')-parseFloat(a.dataset.orig||'0'));
      return (parseInt(a.dataset.idx||'0',10)-parseInt(b.dataset.idx||'0',10));
    }});
    ordered.forEach(el=>listEl.appendChild(el));
    let matched=0, visible=0;
    ordered.forEach(el=>{{
      const okT=!term||(el.dataset.search||'').includes(term);
      const okType=st.type==='all'||el.dataset.type===st.type;
      const okDisc=parseInt(el.dataset.disc||'0',10)>=st.disc;
      const okStore=st.store==='all'||el.dataset.store===st.store;
      const okPlat=st.plat==='all'||(el.dataset.platforms||'').split('|').includes(st.plat);
      const okVal=parseFloat(el.dataset.orig||'0')>=st.val;
      const okPrice=parseFloat(el.dataset.price||'0')<=st.price;
      const okLow=!lowOnly||el.dataset.low==='1';
      const okSaved=!savedOnly||wSet.has(el.dataset.slug);
      const match=okT&&okType&&okDisc&&okStore&&okPlat&&okVal&&okPrice&&okLow&&okSaved;
      if(match)matched++;
      const showIt=match&&(filtering||(matched<=shown));
      el.classList.toggle('hvr-hidden',!showIt);
      if(showIt)visible++;
    }});
    if(countEl)countEl.textContent='Showing '+visible+' of '+matched+' matching offers';
    if(emptyEl)emptyEl.classList.toggle('hvr-hidden',matched>0);
    if(moreWrap&&moreBtn){{
      const left=matched-shown;
      if(filtering||left<=0){{moreWrap.style.display='none';}}
      else{{moreWrap.style.display='flex';moreBtn.textContent='Load More ('+left+' remaining)';}}
    }}
  }}
  if(q)q.addEventListener('input',run);
  if(sortEl)sortEl.addEventListener('change',run);
  if(lowEl)lowEl.addEventListener('change',run);
  if(savedEl)savedEl.addEventListener('change',run);
  if(moreBtn)moreBtn.addEventListener('click',function(){{shown+=step;run();}});
  if(resetBtn)resetBtn.addEventListener('click',function(){{
    if(q)q.value='';
    if(sortEl)sortEl.value='default';
    if(lowEl)lowEl.checked=false;
    if(savedEl)savedEl.checked=false;
    st.type='all';st.disc=0;st.store='all';st.plat='all';st.val=0;st.price=9999;
    shown=step;
    ['data-f-type','data-f-disc','data-f-store','data-f-plat','data-f-val','data-f-price'].forEach(attr=>{{
      const btns=document.querySelectorAll('['+attr+']');
      btns.forEach((b,i)=>b.classList.toggle('active',i===0));
    }});
    run();
  }});
  document.addEventListener('hvr:watchlist-change',run);
  run();
}})();
</script>
""".strip()
    else:
        main_block = f'<div class="hvr-box">{empty_msg}</div>'
        filter_script = ""

    content = "\n".join(
        [
            _front_matter(title, desc, updated),
            DESIGN_HEAD,
            extra_top,
            main_block,
            _footer_html(human_time),
            filter_script,
            INTERACTIVE_SCRIPT,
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
    content_dir: Path, apis_cfg: dict[str, Any], updated: str, human_time: str
) -> None:
    aff = apis_cfg.get("affiliate_platforms", {})
    fc_btn = _platform_btn(aff.get("freecash", {}), "Freecash")
    pw_btn = _platform_btn(aff.get("pawns_app", {}), "Pawns.app")
    calc_and_check = """
<div class="hvr-box">
<h3>Honest Earnings Calculator (Zero Hype)</h3>
<div class="hvr-bar">
<select id="ec-reg" class="hvr-select" style="max-width:260px">
<option value="1.0">USA / Canada / UK (Tier-1)</option>
<option value="0.75">Western Europe (DE / FR / NL)</option>
<option value="0.45">Other Regions</option>
</select>
<select id="ec-min" class="hvr-select" style="max-width:200px">
<option value="15">15 min / day</option>
<option value="30" selected>30 min / day</option>
<option value="60">60 min / day</option>
</select>
</div>
<p style="margin:10px 0 0">Realistic Estimate: <strong id="ec-out" style="color:var(--hvr-green);font-size:1.1rem">$35 - $74 / month</strong>
<span class="hvr-muted">(varies by active offers; never guaranteed)</span></p>
</div>
<div class="hvr-box">
<h3>Interactive Starter Checklist (Saved in Browser)</h3>
<div style="display:flex;flex-direction:column;gap:8px;font-size:.9rem">
<label><input type="checkbox" class="hvr-chk" data-k="c1"> 1. Create a free account with one email (no VPN).</label>
<label><input type="checkbox" class="hvr-chk" data-k="c2"> 2. Complete one fast 5-minute app or survey task first.</label>
<label><input type="checkbox" class="hvr-chk" data-k="c3"> 3. Test a small $5 withdrawal early to confirm payout speed.</label>
<label><input type="checkbox" class="hvr-chk" data-k="c4"> 4. Skip impossible mobile game levels listed below.</label>
</div>
</div>
<div class="hvr-skip-box">
<h3>⚠ The Skip List (Tasks We Advise Avoiding)</h3>
<ul class="hvr-skip-list">
<li><strong>Impossible City-Builder Milestones:</strong> Offers asking for Level 30+ in 14 days usually require paid in-app purchases.</li>
<li><strong>Hidden Auto-Renewal Trials:</strong> Skip any offer requesting a credit card unless you know the exact cancel steps.</li>
<li><strong>VPN Usage:</strong> Never use a VPN on reward apps; platforms automatically ban masked IP addresses.</li>
</ul>
</div>
<script>
(function(){
  const r=document.getElementById('ec-reg');
  const m=document.getElementById('ec-min');
  const o=document.getElementById('ec-out');
  function calc(){
    const low=Math.round(parseFloat(r.value)*parseInt(m.value,10)*1.15);
    const hi=Math.round(low*2.1);
    o.textContent='$'+low+' - $'+hi+' / month';
  }
  r.addEventListener('change',calc);
  m.addEventListener('change',calc);
  calc();
  document.querySelectorAll('.hvr-chk').forEach(el=>{
    const key='hvr_'+el.dataset.k;
    el.checked=localStorage.getItem(key)==='1';
    el.addEventListener('change',()=>{localStorage.setItem(key,el.checked?'1':'0');});
  });
})();
</script>
""".strip()

    body = "\n".join(
        [
            _front_matter(
                "Easy Tasks & Honest Guides",
                "Verified reward platforms, realistic earnings calculator, "
                "step-by-step checklists, and tasks to skip.",
                updated,
            ),
            DESIGN_HEAD,
            '<div class="hvr-earn-grid">',
            '<div class="hvr-card">'
            '<div class="hvr-earn-head hvr-fb-freebie">'
            '<div class="hvr-earn-head-top"><h3 class="hvr-earn-name">Freecash</h3>'
            '<span class="hvr-earn-pill">Fast Tasks</span></div>'
            '<div class="hvr-earn-pills">'
            '<span class="hvr-earn-pill">PayPal</span>'
            '<span class="hvr-earn-pill">Crypto</span>'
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
            "</div></div>",
            '<div class="hvr-card">'
            '<div class="hvr-earn-head hvr-fb-deal">'
            '<div class="hvr-earn-head-top"><h3 class="hvr-earn-name">Pawns.app</h3>'
            '<span class="hvr-earn-pill">Passive + Polls</span></div>'
            '<div class="hvr-earn-pills">'
            '<span class="hvr-earn-pill">Min. $5</span>'
            '<span class="hvr-earn-pill">PayPal</span>'
            '<span class="hvr-earn-pill">Bitcoin</span>'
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
            "</div></div>",
            "</div>",
            calc_and_check,
            _footer_html(human_time),
            INTERACTIVE_SCRIPT,
        ]
    )
    earn_dir = content_dir / "earn"
    earn_dir.mkdir(parents=True, exist_ok=True)
    (earn_dir / "_index.md").write_text(body, encoding="utf-8")


def _write_transparency_page(
    content_dir: Path, updated: str, human_time: str
) -> None:
    body = "\n".join(
        [
            _front_matter(
                "Trust Policy & How We Make Money",
                "Our anti-scam verification standards, strict ethical filter, "
                "and affiliate disclosure.",
                updated,
            ),
            DESIGN_HEAD,
            '<div class="hvr-trust-hero">'
            "<h2>How HonestValueRadar Makes Money</h2>"
            "<p>HonestValueRadar is <strong>100% free to use</strong> with no accounts required. "
            "When you click a verified deal, coupon, or partner platform link, we may earn a small "
            "referral commission at <strong>zero extra cost to you</strong>.</p>"
            "</div>",
            '<div class="hvr-sec-head"><h2>Our 4 Non-Negotiable Rules</h2></div>',
            '<div class="hvr-rules-grid">',
            '<div class="hvr-rule-card"><span class="hvr-rule-num">01</span>'
            "<h3>No Pay-to-Rank</h3>"
            "<p>Stores cannot pay to boost fake discounts, hide better alternatives, or push expired promo codes to the top.</p></div>",
            '<div class="hvr-rule-card"><span class="hvr-rule-num">02</span>'
            "<h3>Automated 12-Hour Purge</h3>"
            "<p>Expired coupons and ended giveaways are automatically detected and removed every 12 hours to keep the feed clean.</p></div>",
            '<div class="hvr-rule-card"><span class="hvr-rule-num">03</span>'
            "<h3>Historical Price Tracking</h3>"
            "<p>We compare current sale prices against historical records so you can separate genuine drops from inflated anchor prices.</p></div>",
            '<div class="hvr-rule-card"><span class="hvr-rule-num">04</span>'
            "<h3>Zero Pop-Ups &amp; Ethical Filter</h3>"
            "<p>We strictly block gambling, alcohol, adult content, credit-card traps, and intrusive pop-up ads across the entire site.</p></div>",
            "</div>",
            _footer_html(human_time),
            INTERACTIVE_SCRIPT,
        ]
    )
    t_dir = content_dir / "transparency"
    t_dir.mkdir(parents=True, exist_ok=True)
    (t_dir / "_index.md").write_text(body, encoding="utf-8")


def _write_offer_pages(
    content_dir: Path,
    slugs: list[tuple[dict[str, Any], str]],
    updated: str,
    human_time: str,
) -> None:
    offers_dir = content_dir / "offers"
    offers_dir.mkdir(parents=True, exist_ok=True)
    for old_file in offers_dir.glob("*.md"):
        old_file.unlink()

    (offers_dir / "_index.md").write_text(
        _front_matter(
            "All Verified Offers",
            "Complete index of verified freebies, deals, and coupons.",
            updated,
        ),
        encoding="utf-8",
    )

    for item, slug in slugs:
        raw_store = str(item.get("store", "Official Store"))
        store = _normalize_store(raw_store) if item["category"] == "coupon" else raw_store
        cat = item["category"]
        orig = float(item.get("original_price", 0.0))
        sale = float(item.get("sale_price", 0.0))
        disc = int(item.get("discount_percent", 0))
        low_txt = "Yes ✓" if item.get("is_historical_low") else "Standard Drop"
        desc = item.get("description") or f"Verified offer on {store}."
        code = str(item.get("coupon_code", "")).strip()
        has_code = _is_real_code(code)
        img = str(item.get("image", "")).strip()
        human_checked = _format_human_time(item["verified_at"])
        title = (
            _clean_coupon_title(item["title"], code, store, disc)
            if cat == "coupon"
            else item["title"]
        )
        safe_url = _esc(item["url"])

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
                hero_html = (
                    '<div class="hvr-hero-offer">'
                    f'<img class="hvr-hero-img" src="{_esc(img)}" '
                    f'alt="{_esc(title)}" loading="lazy" '
                    "onerror=\"this.parentElement.style.display='none';\">"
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
            safe_code = _esc(code)
            masked = _esc(_mask_code(code))
            action_bar = (
                '<div class="hvr-bar">'
                f'<button class="hvr-reveal-btn" type="button" '
                f'data-reveal-code="{safe_code}" data-reveal-url="{safe_url}">'
                '<span class="hvr-reveal-label">Show Code &amp; Go</span>'
                f'<span class="hvr-reveal-peek">{masked}</span>'
                "</button>"
                f'<a class="hvr-btn hvr-btn-alt" href="{safe_url}" '
                'target="_blank" rel="noopener noreferrer sponsored">'
                f"Open {_esc(store)}</a>{bm_btn}{share_btn}</div>"
            )
        else:
            action_bar = (
                '<div class="hvr-bar">'
                f'<a class="hvr-btn hvr-btn-green" href="{safe_url}" '
                'target="_blank" rel="noopener noreferrer sponsored">'
                f"Claim Verified Offer on {_esc(store)} →</a>{bm_btn}{share_btn}</div>"
            )

        spec_rows = [
            f"<tr><th>Official Store</th><td>{_esc(store)}</td></tr>",
        ]
        if orig > 0:
            spec_rows.append(f"<tr><th>Original Price</th><td>${orig:.2f} USD</td></tr>")
            spec_rows.append(f"<tr><th>Current Price</th><td><strong>${sale:.2f} USD</strong></td></tr>")
        elif cat == "freebie":
            spec_rows.append("<tr><th>Current Price</th><td><strong>$0.00 (Free)</strong></td></tr>")
        if disc > 0:
            spec_rows.append(f"<tr><th>Discount</th><td><strong>{disc}% OFF</strong></td></tr>")
        if cat == "deal":
            spec_rows.append(f"<tr><th>Historical Low</th><td>{low_txt}</td></tr>")
        spec_rows.append(f"<tr><th>Last Checked</th><td>{_esc(human_checked)}</td></tr>")
        if has_code:
            spec_rows.append(
                "<tr><th>Promo Code</th><td>Verified — click <strong>Show Code</strong> above</td></tr>"
            )

        page = "\n".join(
            [
                _front_matter(
                    f"{title} ({store})",
                    f"Verified {disc}% off offer on {store}. Checked {human_checked}.",
                    item["verified_at"],
                ),
                DESIGN_HEAD,
                _offer_json_ld(item),
                hero_html,
                action_bar,
                f'<table class="hvr-spec-table"><tbody>{"".join(spec_rows)}</tbody></table>',
                f'<div class="hvr-box"><h3>Offer Details</h3><p style="margin:0;line-height:1.6">{_esc(desc)}</p></div>',
                '<div class="hvr-box"><h3>Quick FAQ</h3>'
                f'<p style="margin:0;line-height:1.6"><strong>Is this {_esc(store)} offer active?</strong> '
                f"Yes, checked automatically on <code>{_esc(human_checked)}</code> and removed automatically once it expires.</p></div>",
                _footer_html(human_time),
                INTERACTIVE_SCRIPT,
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
    slugs = [(item, _slug(item["id"], i)) for i, item in enumerate(items)]

    freebie_pairs = [(it, sl) for it, sl in slugs if it["category"] == "freebie"]
    deal_pairs = [(it, sl) for it, sl in slugs if it["category"] == "deal"]
    coupon_pairs = _sort_coupons(
        [(it, sl) for it, sl in slugs if it["category"] == "coupon"]
    )

    _write_search_index(
        content_dir.parent / "static", freebie_pairs, deal_pairs, coupon_pairs
    )
    _write_home(
        content_dir, apis_cfg, data, freebie_pairs, deal_pairs, coupon_pairs
    )

    freebies = [
        _card_html(it, sl, i, "hvr-hidden" if i >= 12 else "")
        for i, (it, sl) in enumerate(freebie_pairs)
    ]
    deals = [
        _card_html(it, sl, i, "hvr-hidden" if i >= 12 else "")
        for i, (it, sl) in enumerate(deal_pairs)
    ]
    coupons = [
        _coupon_row_html(it, sl, i, "hvr-hidden" if i >= 15 else "")
        for i, (it, sl) in enumerate(coupon_pairs)
    ]

    _write_filtered_page(
        content_dir / "freebies/_index.md",
        "freebies",
        "100% Free Today",
        "Official limited-time paid games and software available for $0.00.",
        updated,
        human_time,
        freebie_pairs,
        freebies,
        container_cls="hvr-grid",
        page_size=12,
    )
    _write_filtered_page(
        content_dir / "deals/_index.md",
        "deals",
        "Verified Price Drops",
        "Real price drops filtered by historical lows and trusted stores.",
        updated,
        human_time,
        deal_pairs,
        deals,
        container_cls="hvr-grid",
        page_size=12,
    )

    disc_calc = """
<div class="hvr-box">
<h3>Instant Discount Calculator</h3>
<div class="hvr-bar">
<input id="dc-p" class="hvr-input" style="max-width:170px" type="number" value="100" min="1" step="1" aria-label="Original Price">
<input id="dc-d" class="hvr-input" style="max-width:140px" type="number" value="25" min="1" max="99" aria-label="Discount Percent">
<span id="dc-res" style="font-weight:800;color:var(--hvr-green)"></span>
</div>
</div>
<script>
(function(){
  const p=document.getElementById('dc-p');
  const d=document.getElementById('dc-d');
  const r=document.getElementById('dc-res');
  function u(){
    const pv=parseFloat(p.value)||0, dv=parseFloat(d.value)||0;
    const sv=pv*(dv/100), fn=Math.max(0,pv-sv);
    r.textContent='Final: $'+fn.toFixed(2)+' (You save $'+sv.toFixed(2)+')';
  }
  p.addEventListener('input',u);d.addEventListener('input',u);u();
})();
</script>
""".strip()

    _write_filtered_page(
        content_dir / "coupons/_index.md",
        "coupons",
        "Verified Global Coupons",
        "Active promo codes checked every 12 hours with expired codes purged.",
        updated,
        human_time,
        coupon_pairs,
        coupons,
        container_cls="hvr-coupon-list",
        page_size=15,
        extra_top=disc_calc,
        empty_msg="Global coupon feed connects automatically once Admitad "
        "API credentials are activated in config/apis.json.",
    )
    _write_earn_page(content_dir, apis_cfg, updated, human_time)
    _write_transparency_page(content_dir, updated, human_time)
    _write_offer_pages(content_dir, slugs, updated, human_time)

    LOGGER.info("Generated Hugo content for %d verified offers.", len(slugs))
    return 0


if __name__ == "__main__":
    sys.exit(build_site())
