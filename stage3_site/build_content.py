import html
import json
import logging
import re
import sys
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
    r"\bsuper\s+ofertas\b",
    r"\bdescuento\b",
    r"\bmejores\s+marcas\b",
    r"\bprecio\s+más\s+bajo\b",
    r"\bdo\s+brasil\b",
    r"\bvendedores\s+locais\b",
    r"\bentrega\s+expressa\b",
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
  --main-width: 1140px;
  --nav-width: 1180px;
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
  --hvr-shadow: 0 1px 2px rgba(15, 23, 42, .05), 0 4px 14px rgba(15, 23, 42, .04);
  --hvr-shadow-hover: 0 14px 30px -8px rgba(15, 23, 42, .12);
}
.dark {
  --theme: #090d16;
  --entry: #111827;
  --primary: #f8fafc;
  --secondary: #94a3b8;
  --tertiary: #1e293b;
  --content: #e2e8f0;
  --border: #1e293b;
  --code-bg: #161f32;
  --hvr-accent: #6366f1;
  --hvr-accent-hover: #818cf8;
  --hvr-accent-soft: rgba(99, 102, 241, .14);
  --hvr-green: #10b981;
  --hvr-green-hover: #34d399;
  --hvr-green-soft: rgba(16, 185, 129, .14);
  --hvr-shadow: 0 2px 10px rgba(0, 0, 0, .28);
  --hvr-shadow-hover: 0 16px 32px -8px rgba(0, 0, 0, .5);
}
body {
  font-family: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  background: var(--theme);
  color: var(--content);
  -webkit-font-smoothing: antialiased;
}
h1, h2, h3, .logo a, .hvr-hero-title, .hvr-title, .hvr-c-title {
  font-family: "Plus Jakarta Sans", "Inter", sans-serif;
}
.main { max-width: calc(var(--main-width) + var(--gap) * 2); }
.header {
  position: sticky; top: 0; z-index: 50;
  background: rgba(248, 250, 252, .88);
  backdrop-filter: blur(12px); -webkit-backdrop-filter: blur(12px);
  border-bottom: 1px solid var(--border);
}
.dark .header { background: rgba(9, 13, 22, .86); }
.nav { max-width: calc(var(--nav-width) + var(--gap) * 2); line-height: 62px; }
.logo a {
  display: inline-flex; align-items: center; gap: 9px;
  font-size: 1.25rem !important; font-weight: 800 !important; letter-spacing: -0.03em;
  background: linear-gradient(135deg, #4f46e5 0%, #059669 100%);
  -webkit-background-clip: text; background-clip: text; color: transparent !important;
}
.dark .logo a {
  background: linear-gradient(135deg, #818cf8 0%, #34d399 100%);
  -webkit-background-clip: text; background-clip: text;
}
.logo a::before {
  content: ""; width: 11px; height: 11px; border-radius: 50%;
  background: linear-gradient(135deg, #4f46e5, #10b981);
  box-shadow: 0 0 0 4px rgba(16, 185, 129, .2); flex-shrink: 0;
}
#menu a {
  font-size: .9rem; font-weight: 600; color: var(--secondary);
  padding: 6px 10px; border-radius: 8px; transition: color .15s ease, background .15s ease;
}
#menu a:hover, #menu .active {
  color: var(--primary); background: var(--hvr-accent-soft); border-bottom: 0 !important;
}
.page-header h1 { font-size: 2rem; font-weight: 800; letter-spacing: -0.025em; color: var(--primary); }
.post-content a[class*="hvr-"] { box-shadow: none !important; text-decoration: none !important; }
.post-content img.hvr-thumb, .post-content img.hvr-c-logo, .post-content img.hvr-hero-img { margin: 0 !important; }
.hvr-hero-box {
  position: relative; overflow: hidden; border: 1px solid var(--border);
  border-radius: 20px; padding: 32px 28px; margin: 6px 0 26px;
  background: radial-gradient(circle at top right, rgba(79, 70, 229, .09), transparent 45%),
              radial-gradient(circle at bottom left, rgba(16, 185, 129, .09), transparent 45%),
              var(--entry);
  box-shadow: var(--hvr-shadow);
}
.hvr-pill-live {
  display: inline-flex; align-items: center; gap: 7px; padding: 5px 12px;
  border-radius: 99px; background: var(--hvr-green-soft); color: var(--hvr-green);
  font-size: .78rem; font-weight: 700; margin-bottom: 14px;
}
.hvr-pulse { width: 7px; height: 7px; border-radius: 50%; background: var(--hvr-green); }
.hvr-hero-title {
  margin: 0 0 10px !important; font-size: clamp(1.55rem, 3vw, 2.35rem);
  font-weight: 800; line-height: 1.18; letter-spacing: -0.03em; color: var(--primary); max-width: 780px;
}
.hvr-hero-title span {
  background: linear-gradient(135deg, #4f46e5 0%, #059669 100%);
  -webkit-background-clip: text; background-clip: text; color: transparent;
}
.hvr-hero-sub { margin: 0 0 20px !important; color: var(--secondary); font-size: .98rem; line-height: 1.55; max-width: 650px; }
.hvr-search-wrap { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin-bottom: 22px; }
.hvr-input {
  flex: 1; min-width: 220px; max-width: 480px; padding: 12px 16px;
  border: 1.5px solid var(--border); border-radius: 12px;
  background: var(--theme); color: var(--primary); font-size: .94rem; outline: none;
  transition: border-color .15s ease, box-shadow .15s ease;
}
.hvr-input:focus { border-color: var(--hvr-accent); box-shadow: 0 0 0 3px var(--hvr-accent-soft); }
.hvr-meta-strip { display: flex; flex-wrap: wrap; gap: 14px; align-items: center; font-size: .83rem; color: var(--secondary); }
.hvr-cat-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin-top: 18px; }
.hvr-cat-card {
  display: flex; flex-direction: column; gap: 4px; padding: 14px 16px;
  border-radius: 14px; border: 1px solid var(--border); background: var(--theme);
  color: var(--primary) !important; transition: transform .15s ease, border-color .15s ease, box-shadow .15s ease;
}
.hvr-cat-card:hover { transform: translateY(-2px); border-color: var(--hvr-accent); box-shadow: var(--hvr-shadow); }
.hvr-cat-top { display: flex; justify-content: space-between; align-items: center; font-weight: 700; font-size: .92rem; }
.hvr-cat-count { padding: 2px 8px; border-radius: 99px; font-size: .74rem; font-weight: 700; background: var(--hvr-accent-soft); color: var(--hvr-accent); }
.hvr-cat-desc { font-size: .8rem; color: var(--secondary); line-height: 1.35; }
.hvr-sec-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin: 34px 0 16px; }
.hvr-sec-head h2 { margin: 0 !important; font-size: 1.35rem; font-weight: 800; letter-spacing: -0.02em; color: var(--primary); }
.hvr-sec-link {
  display: inline-flex; align-items: center; gap: 5px; font-size: .86rem; font-weight: 700;
  color: var(--hvr-accent) !important; padding: 7px 14px; border-radius: 10px;
  background: var(--hvr-accent-soft); white-space: nowrap; transition: opacity .15s ease;
}
.hvr-sec-link:hover { opacity: .85; }
.hvr-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 18px; margin: 14px 0 22px; }
.hvr-card {
  display: flex; flex-direction: column; overflow: hidden; border: 1px solid var(--border);
  border-radius: 16px; background: var(--entry); box-shadow: var(--hvr-shadow);
  transition: transform .18s ease, box-shadow .18s ease, border-color .18s ease;
}
.hvr-card:hover { transform: translateY(-3px); box-shadow: var(--hvr-shadow-hover); border-color: rgba(79, 70, 229, .35); }
.hvr-media-link { display: block; position: relative; width: 100%; aspect-ratio: 16 / 9; overflow: hidden; background: #0f172a; }
.hvr-thumb { width: 100%; height: 100%; object-fit: cover; display: block; border-radius: 0 !important; transition: transform .25s ease; }
.hvr-card:hover .hvr-thumb { transform: scale(1.03); }
.hvr-fallback {
  width: 100%; height: 100%; display: flex; flex-direction: column; align-items: center;
  justify-content: center; text-align: center; padding: 16px; color: #fff; box-sizing: border-box;
}
.hvr-fb-freebie { background: linear-gradient(135deg, #065f46, #10b981); }
.hvr-fb-deal { background: linear-gradient(135deg, #1e3a8a, #4f46e5); }
.hvr-fb-coupon { background: linear-gradient(135deg, #312e81, #7c3aed); }
.hvr-fb-store { font-size: 1.05rem; font-weight: 800; max-width: 90%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.hvr-fb-tag { margin-top: 6px; padding: 3px 10px; border-radius: 99px; background: rgba(255, 255, 255, .2); font-size: .74rem; font-weight: 700; }
.hvr-media-badges { position: absolute; top: 10px; left: 10px; display: flex; flex-wrap: wrap; gap: 6px; }
.hvr-badge {
  display: inline-flex; align-items: center; padding: 4px 10px; border-radius: 99px;
  font-size: .72rem; font-weight: 700; letter-spacing: .01em; box-shadow: 0 2px 8px rgba(0, 0, 0, .2);
}
.hvr-free { background: #059669; color: #fff; }
.hvr-low { background: #4f46e5; color: #fff; }
.hvr-warn { background: #d97706; color: #fff; }
.hvr-body { padding: 15px 16px 16px; display: flex; flex-direction: column; flex: 1; }
.hvr-store-row { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 6px; }
.hvr-store { font-size: .78rem; font-weight: 600; color: var(--secondary); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.hvr-title-link { color: var(--primary) !important; display: block; margin-bottom: 10px; }
.hvr-title {
  margin: 0 !important; font-size: 1rem; font-weight: 700; line-height: 1.38;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
}
.hvr-title-link:hover .hvr-title { color: var(--hvr-accent); }
.hvr-card-foot {
  margin-top: auto; padding-top: 10px; border-top: 1px solid var(--border);
  display: flex; justify-content: space-between; align-items: center; gap: 10px;
}
.hvr-price { margin: 0 !important; display: flex; align-items: baseline; gap: 6px; }
.hvr-price strong { font-size: 1.08rem; font-weight: 800; color: var(--primary); }
.hvr-price s { font-size: .82rem; color: var(--secondary); }
.hvr-card-btns { display: flex; align-items: center; gap: 6px; }
.hvr-coupon-list { display: flex; flex-direction: column; gap: 12px; margin: 14px 0 22px; }
.hvr-coupon-row {
  display: grid; grid-template-columns: 118px 1fr auto; align-items: center; gap: 18px;
  padding: 16px 20px; border: 1px solid var(--border); border-radius: 16px;
  background: var(--entry); box-shadow: var(--hvr-shadow);
  transition: transform .15s ease, border-color .15s ease, box-shadow .15s ease;
}
.hvr-coupon-row:hover { transform: translateY(-1px); border-color: rgba(79, 70, 229, .4); box-shadow: var(--hvr-shadow-hover); }
.hvr-c-left {
  display: flex; flex-direction: column; align-items: center; justify-content: center;
  text-align: center; padding: 12px 10px; border-radius: 12px;
  background: var(--hvr-accent-soft); border: 1px solid rgba(79, 70, 229, .14); min-height: 78px;
}
.hvr-c-disc { font-family: "Plus Jakarta Sans", sans-serif; font-size: 1.25rem; font-weight: 800; line-height: 1.1; color: var(--hvr-accent); }
.hvr-c-sub { margin-top: 3px; font-size: .68rem; font-weight: 700; letter-spacing: .05em; text-transform: uppercase; color: var(--secondary); }
.hvr-c-mid { min-width: 0; }
.hvr-c-top { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 5px; }
.hvr-c-logo-wrap {
  display: inline-flex; align-items: center; justify-content: center;
  background: #ffffff; border: 1px solid #e2e8f0; border-radius: 6px; padding: 2px 7px; height: 24px;
}
.hvr-c-logo { max-height: 16px; max-width: 72px; object-fit: contain; display: block; }
.hvr-c-store { font-size: .8rem; font-weight: 700; color: var(--secondary); }
.hvr-verified-pill {
  display: inline-flex; align-items: center; gap: 4px; padding: 2px 8px; border-radius: 99px;
  background: var(--hvr-green-soft); color: var(--hvr-green); font-size: .72rem; font-weight: 700;
}
.hvr-c-title-link { color: var(--primary) !important; display: block; }
.hvr-c-title { margin: 0 !important; font-size: 1.04rem; font-weight: 700; line-height: 1.35; color: var(--primary); }
.hvr-c-title-link:hover .hvr-c-title { color: var(--hvr-accent); }
.hvr-c-meta { margin-top: 4px; font-size: .8rem; color: var(--secondary); }
.hvr-c-right { display: flex; flex-direction: column; align-items: flex-end; gap: 6px; }
.hvr-reveal-btn {
  display: inline-flex; align-items: stretch; padding: 0;
  border: 1.5px dashed var(--hvr-accent); border-radius: 11px;
  background: var(--hvr-accent-soft); cursor: pointer; overflow: hidden;
  min-width: 184px; transition: transform .15s ease, box-shadow .15s ease;
}
.hvr-reveal-btn:hover { transform: translateY(-1px); box-shadow: 0 6px 16px rgba(79, 70, 229, .22); }
.hvr-reveal-label {
  flex: 1; display: flex; align-items: center; justify-content: center;
  padding: 10px 14px; background: var(--hvr-accent); color: #ffffff;
  font-size: .84rem; font-weight: 700; white-space: nowrap;
}
.hvr-reveal-btn:hover .hvr-reveal-label { background: var(--hvr-accent-hover); }
.hvr-reveal-peek {
  display: flex; align-items: center; justify-content: center; padding: 10px 10px;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: .8rem;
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
.hvr-btn-icon { padding: 8px 10px; font-size: .78rem; }
.hvr-btn-copied { background: var(--hvr-green) !important; color: #fff !important; border-color: var(--hvr-green) !important; }
.hvr-box { border: 1px solid var(--border); border-radius: 16px; padding: 18px 20px; margin: 16px 0; background: var(--entry); box-shadow: var(--hvr-shadow); }
.hvr-bar { display: flex; flex-wrap: wrap; gap: 10px; margin: 14px 0; align-items: center; }
.hvr-muted { color: var(--secondary); font-size: .84rem; }
.hvr-load-wrap { display: flex; justify-content: center; margin: 20px 0 8px; }
.hvr-ad { margin: 20px 0; text-align: center; }
.hvr-hero-offer { margin: 14px 0 20px; border-radius: 16px; overflow: hidden; border: 1px solid var(--border); background: var(--entry); box-shadow: var(--hvr-shadow); }
.hvr-hero-img { width: 100%; max-height: 300px; object-fit: cover; display: block; }
.hvr-hero-coupon-banner {
  padding: 32px 20px; display: flex; align-items: center; justify-content: center; gap: 16px;
  background: linear-gradient(135deg, var(--hvr-accent-soft), var(--hvr-green-soft));
}
.hvr-hero-coupon-banner img {
  max-height: 54px; max-width: 180px; object-fit: contain;
  background: #ffffff; padding: 10px 18px; border-radius: 12px; box-shadow: var(--hvr-shadow);
}
.hvr-hidden { display: none !important; }
@media (max-width: 960px) {
  .hvr-cat-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .hvr-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 640px) {
  .hvr-hero-box { padding: 20px 16px; border-radius: 16px; }
  .hvr-grid { grid-template-columns: 1fr; gap: 14px; }
  .hvr-cat-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
  .hvr-coupon-row { grid-template-columns: 88px 1fr; gap: 12px; padding: 14px; }
  .hvr-c-left { min-height: 68px; padding: 10px 6px; }
  .hvr-c-disc { font-size: 1.05rem; }
  .hvr-c-right { grid-column: 1 / -1; width: 100%; align-items: stretch; }
  .hvr-reveal-btn, .hvr-c-right .hvr-btn { width: 100%; }
  .hvr-input { max-width: 100%; }
}
</style>
""".strip()

INTERACTIVE_SCRIPT = """
<script>
(function(){
  const K='hvr_saved_total';
  function getS(){return parseFloat(localStorage.getItem(K)||'0')||0;}
  function show(){
    const v=getS().toFixed(2);
    document.querySelectorAll('.hvr-saved-val').forEach(e=>{e.textContent='$'+v;});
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
    const b=ev.target.closest('[data-save]');
    if(b&&!b.disabled){
      const add=parseFloat(b.dataset.save||'0')||0;
      localStorage.setItem(K,(getS()+add).toFixed(2));
      b.textContent='Saved ✓';
      b.classList.add('hvr-btn-copied');
      b.disabled=true;
      show();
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
      clearTimeout(c._t);
      c._t=setTimeout(function(){
        c.textContent=orig;
        c.classList.remove('hvr-btn-copied');
      },2500);
    }
  });
  show();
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
    blob = f"{item.get('title', '')} {item.get('description', '')}".lower()
    return any(re.search(pat, blob) for pat in NON_ENGLISH_PROMO_PATTERNS)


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

    return (
        f'<a class="hvr-media-link" href="/offers/{slug}/">'
        f"{inner}"
        f'<div class="hvr-media-badges">{badges_html}</div></a>'
    )


def _card_html(
    item: dict[str, Any], slug: str, extra_cls: str = ""
) -> str:
    title = _esc(item["title"])
    store = _esc(item["store"])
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
        worth = f"<s>${orig:.2f}</s>" if orig > 0 else ""
        price_html = f'<p class="hvr-price"><strong>$0.00</strong>{worth}</p>'
    elif orig > 0:
        price_html = (
            f'<p class="hvr-price"><strong>${sale:.2f}</strong>'
            f"<s>${orig:.2f}</s></p>"
        )
    else:
        price_html = f'<p class="hvr-price"><strong>-{disc}% OFF</strong></p>'

    save_btn = ""
    if saved > 0:
        save_btn = (
            f'<button class="hvr-btn hvr-btn-alt hvr-btn-icon" type="button" '
            f'data-save="{saved:.2f}" title="Track savings">+${saved:.2f}</button>'
        )

    cta_cls = "hvr-btn hvr-btn-green" if cat == "freebie" else "hvr-btn"
    cta_label = "Claim Free" if cat == "freebie" else "Get Deal"
    media_html = _media_html(item, slug, "".join(badges), disc)
    low_flag = "1" if item.get("is_historical_low") else "0"
    search_key = _esc(f"{item['title']} {item['store']}".lower())
    cls_str = f"hvr-card hvr-item {extra_cls}".strip()

    return (
        f'<div class="{cls_str}" data-low="{low_flag}" '
        f'data-search="{search_key}">'
        f"{media_html}"
        f'<div class="hvr-body">'
        f'<div class="hvr-store-row"><span class="hvr-store">{store}</span></div>'
        f'<a class="hvr-title-link" href="/offers/{slug}/">'
        f'<h3 class="hvr-title">{title}</h3></a>'
        f'<div class="hvr-card-foot">'
        f"{price_html}"
        f'<div class="hvr-card-btns">'
        f"{save_btn}"
        f'<a class="{cta_cls}" href="{url}" target="_blank" '
        f'rel="noopener noreferrer sponsored">{cta_label}</a>'
        "</div></div></div></div>"
    )


def _coupon_row_html(
    item: dict[str, Any], slug: str, extra_cls: str = ""
) -> str:
    store = str(item.get("store", "Global Store"))
    url = _esc(item["url"])
    disc = int(item.get("discount_percent", 0))
    code = str(item.get("coupon_code", "")).strip()
    has_code = _is_real_code(code)
    img = str(item.get("image", "")).strip()

    clean_title = _clean_coupon_title(item["title"], code, store, disc)
    safe_title = _esc(clean_title)
    safe_store = _esc(store)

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

    search_key = _esc(f"{clean_title} {store}".lower())
    cls_str = f"hvr-coupon-row hvr-item {extra_cls}".strip()

    return (
        f'<div class="{cls_str}" data-low="1" data-search="{search_key}">'
        '<div class="hvr-c-left">'
        f'<span class="hvr-c-disc">{left_big}</span>'
        f'<span class="hvr-c-sub">{left_sub}</span>'
        "</div>"
        '<div class="hvr-c-mid">'
        '<div class="hvr-c-top">'
        f"{logo_html}"
        f'<span class="hvr-c-store">{safe_store}</span>'
        f'<span class="hvr-verified-pill">{badge_txt}</span>'
        "</div>"
        f'<a class="hvr-c-title-link" href="/offers/{slug}/">'
        f'<h3 class="hvr-c-title">{safe_title}</h3></a>'
        f'<div class="hvr-c-meta">{meta_txt}</div>'
        "</div>"
        f'<div class="hvr-c-right">{action_html}</div>'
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

    freebie_cards = [_card_html(it, sl) for it, sl in freebie_pairs]
    deal_cards = [_card_html(it, sl) for it, sl in deal_pairs]
    coupon_rows = [_coupon_row_html(it, sl) for it, sl in coupon_pairs]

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

    home_search_script = """
<script>
(function(){
  const q=document.getElementById('hvr-home-q');
  if(!q)return;
  q.addEventListener('input',function(){
    const t=(q.value||'').toLowerCase().trim();
    document.querySelectorAll('.hvr-home-sec').forEach(sec=>{
      let visible=0;
      sec.querySelectorAll('.hvr-item').forEach(el=>{
        const ok=!t||el.dataset.search.includes(t);
        el.style.display=ok?'':'none';
        if(ok)visible++;
      });
      sec.style.display=visible>0?'':'none';
    });
  });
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
            '<input id="hvr-home-q" class="hvr-input" type="search" '
            'placeholder="Search featured games, stores, or deals...">',
            '<div class="hvr-meta-strip">'
            '<span>Your Tracked Savings: <strong class="hvr-saved-val">$0.00</strong></span>'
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
            home_search_script,
            INTERACTIVE_SCRIPT,
        ]
    )
    (content_dir / "_index.md").write_text(body, encoding="utf-8")


def _write_list_page(
    path: Path,
    title: str,
    desc: str,
    updated: str,
    rendered_items: list[str],
    container_cls: str = "hvr-grid",
    page_size: int = 12,
    extra_top: str = "",
    empty_msg: str = "No active items right now. Next auto-check soon.",
    show_low_btn: bool = True,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    total = len(rendered_items)
    container = (
        f'<div class="{container_cls}" id="hvr-list">{"".join(rendered_items)}</div>'
        if rendered_items
        else f'<div class="hvr-box">{empty_msg}</div>'
    )

    remaining = max(0, total - page_size)
    load_more_html = (
        '<div class="hvr-load-wrap" id="hvr-load-wrap">'
        '<button id="hvr-load-btn" class="hvr-btn hvr-btn-alt" type="button">'
        f"Load More ({remaining} remaining)</button></div>"
        if remaining > 0
        else ""
    )

    low_btn_html = (
        '<button id="hvr-low-btn" class="hvr-btn hvr-btn-alt" type="button">'
        "Historical Low Only</button>"
        if show_low_btn
        else ""
    )

    filter_and_pager = f"""
<div class="hvr-bar">
<input id="hvr-q" class="hvr-input" type="search" placeholder="Filter by title or store...">
{low_btn_html}
</div>
<script>
(function(){{
const q=document.getElementById('hvr-q');
const lb=document.getElementById('hvr-low-btn');
const moreBtn=document.getElementById('hvr-load-btn');
const moreWrap=document.getElementById('hvr-load-wrap');
const items=Array.from(document.querySelectorAll('#hvr-list .hvr-item'));
const step={page_size};
let shown=step;
let lowOnly=false;
function update(){{
const t=(q&&q.value||'').toLowerCase().trim();
const filtering=Boolean(t)||lowOnly;
items.forEach((el,idx)=>{{
const okT=!t||el.dataset.search.includes(t);
const okL=!lowOnly||el.dataset.low==='1';
const match=okT&&okL;
const showIt=filtering?match:(idx<shown);
el.classList.toggle('hvr-hidden',!showIt);
}});
if(moreWrap&&moreBtn){{
const left=items.length-shown;
if(filtering||left<=0){{
moreWrap.style.display='none';
}}else{{
moreWrap.style.display='flex';
moreBtn.textContent='Load More ('+left+' remaining)';
}}
}}
}}
if(q)q.addEventListener('input',update);
if(lb)lb.addEventListener('click',function(){{
lowOnly=!lowOnly;
lb.textContent=lowOnly?'Showing Historical Lows ✓':'Historical Low Only';
lb.classList.toggle('hvr-btn-copied',lowOnly);
update();
}});
if(moreBtn)moreBtn.addEventListener('click',function(){{
shown+=step;
update();
}});
update();
}})();
</script>
""".strip()

    content = "\n".join(
        [
            _front_matter(title, desc, updated),
            DESIGN_HEAD,
            extra_top,
            filter_and_pager if rendered_items else "",
            container,
            load_more_html,
            INTERACTIVE_SCRIPT,
        ]
    )
    path.write_text(content, encoding="utf-8")


def _platform_btn(cfg: dict[str, Any], name: str) -> str:
    url = str(cfg.get("referral_url", "")).strip()
    bonus = _esc(cfg.get("bonus_label", "Welcome Bonus"))
    if url.startswith(("https://", "http://")):
        return (
            f'<a class="hvr-btn hvr-btn-green" href="{_esc(url)}" target="_blank" '
            f'rel="noopener noreferrer sponsored">Start on {name} ({bonus})'
            "</a>"
        )
    return (
        f'<span class="hvr-badge hvr-warn">{name} Link Pending Setup '
        f"({bonus})</span>"
    )


def _write_earn_page(
    content_dir: Path, apis_cfg: dict[str, Any], updated: str
) -> None:
    aff = apis_cfg.get("affiliate_platforms", {})
    fc_btn = _platform_btn(aff.get("freecash", {}), "Freecash")
    pw_btn = _platform_btn(aff.get("pawns_app", {}), "Pawns.app")
    calc_and_check = """
<div class="hvr-box">
<h3>Honest Earnings Calculator (Zero Hype)</h3>
<div class="hvr-bar">
<select id="ec-reg" class="hvr-input">
<option value="1.0">USA / Canada / UK (Tier-1)</option>
<option value="0.75">Western Europe (DE/FR/NL)</option>
<option value="0.45">Other Regions</option>
</select>
<select id="ec-min" class="hvr-input">
<option value="15">15 min / day</option>
<option value="30" selected>30 min / day</option>
<option value="60">60 min / day</option>
</select>
</div>
<p>Realistic Estimate: <strong id="ec-out">$35 - $75 / month</strong>
<span class="hvr-muted">(varies by active offers; never guaranteed)</span></p>
</div>
<div class="hvr-box">
<h3>Interactive Starter Checklist (Saved in Browser)</h3>
<label><input type="checkbox" class="hvr-chk" data-k="c1">
1. Create free account with one email (no VPN).</label><br>
<label><input type="checkbox" class="hvr-chk" data-k="c2">
2. Complete one fast 5-minute app or survey task first.</label><br>
<label><input type="checkbox" class="hvr-chk" data-k="c3">
3. Test a small $5 withdrawal early to confirm payout speed.</label><br>
<label><input type="checkbox" class="hvr-chk" data-k="c4">
4. Skip impossible mobile game levels listed below.</label>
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
el.addEventListener('change',()=>{
localStorage.setItem(key,el.checked?'1':'0');
});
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
            '<div class="hvr-grid" style="grid-template-columns:repeat(auto-fit,minmax(300px,1fr))">',
            '<div class="hvr-card">'
            '<div class="hvr-media-link">'
            '<div class="hvr-fallback hvr-fb-freebie">'
            '<span class="hvr-fb-store">Freecash</span>'
            '<span class="hvr-fb-tag">GAMES &amp; APP TRIALS</span></div>'
            '<div class="hvr-media-badges">'
            '<span class="hvr-badge hvr-free">Fast Tasks</span></div></div>'
            '<div class="hvr-body">'
            '<h3 class="hvr-title">1. Freecash — Games &amp; App Trials</h3>'
            "<p>Earn directly from official game milestones and short surveys. "
            "Withdraw via PayPal, Gift Cards, or Crypto directly from "
            "Freecash.</p>"
            "<ol><li>Sign up with Google or Email.</li>"
            "<li>Pick 1 high-rated app install or quick milestone.</li>"
            "<li>Cash out once you reach the low minimum threshold.</li></ol>"
            f'<div class="hvr-card-foot">{fc_btn}</div></div></div>',
            '<div class="hvr-card">'
            '<div class="hvr-media-link">'
            '<div class="hvr-fallback hvr-fb-deal">'
            '<span class="hvr-fb-store">Pawns.app</span>'
            '<span class="hvr-fb-tag">PASSIVE + QUICK POLLS</span></div>'
            '<div class="hvr-media-badges">'
            '<span class="hvr-badge hvr-low">Passive + Surveys</span></div></div>'
            '<div class="hvr-body">'
            '<h3 class="hvr-title">2. Pawns.app — Background &amp; Quick Polls</h3>'
            "<p>Share unused bandwidth safely in the background or answer "
            "short polls. Minimum payout is $5 via PayPal or Crypto.</p>"
            "<ol><li>Install the official app on PC or phone.</li>"
            "<li>Keep it running quietly in the background.</li>"
            "<li>Withdraw directly once your balance hits $5.</li></ol>"
            f'<div class="hvr-card-foot">{pw_btn}</div></div></div>',
            "</div>",
            calc_and_check,
            "## The Skip List (Tasks We Advise Avoiding)",
            "- **Impossible City-Builder Milestones:** Offers asking for Level "
            "30+ in 14 days usually require paid in-app purchases.",
            "- **Hidden Auto-Renewal Trials:** Skip any offer requesting a "
            "credit card unless you know the exact cancel steps.",
            "- **VPN Usage:** Never use a VPN on reward apps; platforms ban "
            "masked IPs automatically.",
        ]
    )
    earn_dir = content_dir / "earn"
    earn_dir.mkdir(parents=True, exist_ok=True)
    (earn_dir / "_index.md").write_text(body, encoding="utf-8")


def _write_transparency_page(content_dir: Path, updated: str) -> None:
    body = "\n".join(
        [
            _front_matter(
                "Trust Policy & How We Make Money",
                "Our anti-scam verification standards, strict ethical filter, "
                "and affiliate disclosure.",
                updated,
            ),
            DESIGN_HEAD,
            "## How HonestValueRadar Makes Money",
            "HonestValueRadar is 100% free to use with no accounts required. "
            "When you click a verified deal, coupon, or partner platform link, "
            "we may earn a referral commission at **zero extra cost to you**.",
            "",
            "## Our 4 Non-Negotiable Rules",
            "1. **No Pay-to-Rank:** Stores cannot pay to boost fake discounts "
            "or push expired codes to the top.",
            "2. **Automated 12-Hour Purge:** Expired coupons and ended "
            "giveaways are automatically removed every 12 hours.",
            "3. **Historical Price Tracking:** We track historical prices so "
            "you can tell real drops from inflated anchor prices.",
            "4. **Zero Pop-Ups & Ethical Filter:** We strictly block gambling, "
            "alcohol, adult content, and intrusive pop-up ads.",
        ]
    )
    t_dir = content_dir / "transparency"
    t_dir.mkdir(parents=True, exist_ok=True)
    (t_dir / "_index.md").write_text(body, encoding="utf-8")


def _write_offer_pages(
    content_dir: Path,
    slugs: list[tuple[dict[str, Any], str]],
    updated: str,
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
        store = item["store"]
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
                    f'<img src="{_esc(img)}" alt="{_esc(store)}" '
                    'loading="lazy" '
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
                f"Open {_esc(store)}</a></div>"
            )
        else:
            action_bar = (
                '<div class="hvr-bar">'
                f'<a class="hvr-btn hvr-btn-green" href="{safe_url}" '
                'target="_blank" rel="noopener noreferrer sponsored">'
                f"Claim Verified Offer on {_esc(store)} →</a></div>"
            )

        table_lines = [
            "| Field | Verified Value |",
            "| :--- | :--- |",
            f"| Official Store | {store} |",
        ]
        if orig > 0:
            table_lines.append(f"| Original Price | ${orig:.2f} USD |")
            table_lines.append(f"| Current Price | **${sale:.2f} USD** |")
        elif cat == "freebie":
            table_lines.append("| Current Price | **$0.00 (Free)** |")
        if disc > 0:
            table_lines.append(f"| Discount | **{disc}% OFF** |")
        if cat == "deal":
            table_lines.append(f"| Historical Low | {low_txt} |")
        table_lines.append(f"| Last Checked | {human_checked} |")
        if has_code:
            table_lines.append(
                "| Promo Code | Verified — click **Show Code** above |"
            )

        page = "\n".join(
            [
                _front_matter(
                    f"{title} ({store})",
                    f"Verified {disc}% off offer on {store}. Checked "
                    f"{human_checked}.",
                    item["verified_at"],
                ),
                DESIGN_HEAD,
                _offer_json_ld(item),
                hero_html,
                action_bar,
                "",
                *table_lines,
                "",
                f"{desc}",
                "",
                "### Quick FAQ",
                f"**Is this {store} offer active?** Yes, checked automatically "
                f"on `{human_checked}` and removed automatically once it "
                "expires.",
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

    content_dir.mkdir(parents=True, exist_ok=True)
    slugs = [(item, _slug(item["id"], i)) for i, item in enumerate(items)]

    freebie_pairs = [(it, sl) for it, sl in slugs if it["category"] == "freebie"]
    deal_pairs = [(it, sl) for it, sl in slugs if it["category"] == "deal"]
    coupon_pairs = _sort_coupons(
        [(it, sl) for it, sl in slugs if it["category"] == "coupon"]
    )

    _write_home(
        content_dir, apis_cfg, data, freebie_pairs, deal_pairs, coupon_pairs
    )

    freebies = [
        _card_html(it, sl, "hvr-hidden" if i >= 12 else "")
        for i, (it, sl) in enumerate(freebie_pairs)
    ]
    deals = [
        _card_html(it, sl, "hvr-hidden" if i >= 12 else "")
        for i, (it, sl) in enumerate(deal_pairs)
    ]
    coupons = [
        _coupon_row_html(it, sl, "hvr-hidden" if i >= 15 else "")
        for i, (it, sl) in enumerate(coupon_pairs)
    ]

    _write_list_page(
        content_dir / "freebies/_index.md",
        "100% Free Today",
        "Official limited-time paid games and software available for $0.00.",
        updated,
        freebies,
        container_cls="hvr-grid",
        page_size=12,
        show_low_btn=False,
    )
    _write_list_page(
        content_dir / "deals/_index.md",
        "Verified Price Drops",
        "Real price drops filtered by historical lows and trusted stores.",
        updated,
        deals,
        container_cls="hvr-grid",
        page_size=12,
        show_low_btn=True,
    )

    disc_calc = """
<div class="hvr-box">
<h3>Instant Discount Calculator</h3>
<div class="hvr-bar">
<input id="dc-p" class="hvr-input" type="number" value="100" min="1" step="1" aria-label="Original Price">
<input id="dc-d" class="hvr-input" type="number" value="25" min="1" max="99" aria-label="Discount Percent">
<span id="dc-res" style="align-self:center;font-weight:700"></span>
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

    _write_list_page(
        content_dir / "coupons/_index.md",
        "Verified Global Coupons",
        "Active promo codes checked every 12 hours with expired codes purged.",
        updated,
        coupons,
        container_cls="hvr-coupon-list",
        page_size=15,
        extra_top=disc_calc,
        empty_msg="Global coupon feed connects automatically once Admitad "
        "API credentials are activated in config/apis.json.",
        show_low_btn=False,
    )
    _write_earn_page(content_dir, apis_cfg, updated)
    _write_transparency_page(content_dir, updated)
    _write_offer_pages(content_dir, slugs, updated)

    LOGGER.info("Generated Hugo content for %d verified offers.", len(slugs))
    return 0


if __name__ == "__main__":
    sys.exit(build_site())
