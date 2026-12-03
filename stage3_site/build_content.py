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

WIDGET_STYLE = """
<style>
:root{--main-width:1120px;--nav-width:1160px}
.main{max-width:calc(var(--main-width) + var(--gap) * 2)}
.hvr-hero-box{border:1px solid var(--border);border-radius:16px;padding:22px;margin:8px 0 24px;background:linear-gradient(135deg,var(--entry) 0%,var(--code-bg,var(--entry)) 100%)}
.hvr-hero-top{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:flex-start;gap:14px}
.hvr-hero-title{margin:0 0 6px;font-size:1.55rem;line-height:1.25;letter-spacing:-.01em}
.hvr-hero-sub{margin:0;opacity:.82;font-size:.95rem;max-width:680px}
.hvr-stats{display:flex;flex-wrap:wrap;gap:8px;margin:14px 0}
.hvr-stat{display:inline-flex;align-items:center;gap:6px;padding:5px 11px;border-radius:99px;border:1px solid var(--border);background:var(--theme);font-size:.82rem;font-weight:600}
.hvr-stat-dot{width:8px;height:8px;border-radius:50%;display:inline-block}
.hvr-dot-free{background:#22c55e}
.hvr-dot-deal{background:#3b82f6}
.hvr-dot-coupon{background:#a855f7}
.hvr-sec-head{display:flex;justify-content:space-between;align-items:center;gap:12px;margin:28px 0 12px;padding-bottom:8px;border-bottom:1px solid var(--border)}
.hvr-sec-head h2{margin:0;font-size:1.22rem;line-height:1.2}
.hvr-sec-link{font-size:.86rem;font-weight:600;text-decoration:none;color:var(--primary);padding:5px 11px;border:1px solid var(--border);border-radius:8px;white-space:nowrap}
.hvr-sec-link:hover{background:var(--entry)}
.hvr-grid{display:grid;gap:16px;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));margin:14px 0 20px}
.hvr-card{display:flex;flex-direction:column;overflow:hidden;border:1px solid var(--border);border-radius:14px;background:var(--entry);transition:transform .16s ease,box-shadow .16s ease,border-color .16s ease}
.hvr-card:hover{transform:translateY(-2px);box-shadow:0 10px 24px rgba(0,0,0,.22)}
.hvr-media{position:relative;width:100%;height:150px;overflow:hidden;background:#0f172a;border-bottom:1px solid var(--border)}
.hvr-thumb{width:100%;height:100%;object-fit:cover;display:block}
.hvr-coupon-stage{width:100%;height:100%;display:flex;align-items:center;justify-content:center;padding:18px;box-sizing:border-box;background:linear-gradient(135deg,#1e1b4b 0%,#312e81 55%,#4c1d95 100%)}
.hvr-logo-pill{display:flex;align-items:center;justify-content:center;background:#ffffff;border-radius:10px;padding:8px 16px;max-width:78%;max-height:66px;box-shadow:0 6px 18px rgba(0,0,0,.28)}
.hvr-logo-img{max-width:100%;max-height:46px;object-fit:contain;display:block}
.hvr-fallback,.hvr-fallback-inline{width:100%;height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;padding:14px;color:#fff;box-sizing:border-box}
.hvr-fb-freebie{background:linear-gradient(135deg,#064e3b,#15803d)}
.hvr-fb-deal{background:linear-gradient(135deg,#1e3a8a,#2563eb)}
.hvr-fb-coupon{background:linear-gradient(135deg,#1e1b4b,#5b21b6)}
.hvr-fb-store{font-size:1.05rem;font-weight:800;letter-spacing:.2px;line-height:1.25;max-width:92%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.hvr-fb-tag{margin-top:6px;padding:3px 10px;border-radius:99px;background:rgba(255,255,255,.18);font-size:.76rem;font-weight:700}
.hvr-media-badges{position:absolute;top:10px;left:10px;display:flex;flex-wrap:wrap;gap:6px;max-width:calc(100% - 20px)}
.hvr-body{padding:14px;display:flex;flex-direction:column;flex:1}
.hvr-title{margin:0 0 6px;font-size:1rem;font-weight:700;line-height:1.35;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.hvr-store{opacity:.76;font-size:.82rem;margin-bottom:8px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.hvr-price{margin:2px 0 12px;font-size:.96rem}
.hvr-price strong{font-size:1.05rem}
.hvr-actions{margin-top:auto;display:flex;flex-wrap:wrap;gap:6px;padding-top:4px}
.hvr-badge{display:inline-block;padding:3px 9px;border-radius:99px;font-size:.72rem;font-weight:700;letter-spacing:.01em;box-shadow:0 2px 6px rgba(0,0,0,.28)}
.hvr-free{background:#15803d;color:#fff}
.hvr-low{background:#1d4ed8;color:#fff}
.hvr-coupon{background:#6d28d9;color:#fff}
.hvr-warn{background:#b45309;color:#fff}
.hvr-btn{display:inline-flex;align-items:center;justify-content:center;padding:8px 13px;border-radius:8px;background:var(--primary);color:var(--theme);text-decoration:none;font-size:.83rem;font-weight:700;border:0;cursor:pointer;transition:opacity .15s ease,background .15s ease}
.hvr-btn:hover{opacity:.9}
.hvr-btn-cta{background:#16a34a;color:#fff}
.hvr-btn-alt{background:transparent;color:var(--primary);border:1px solid var(--border);font-weight:600}
.hvr-btn-copy{background:transparent;color:var(--primary);border:1px dashed var(--primary);font-weight:700}
.hvr-btn-copied{background:#15803d !important;color:#fff !important;border-color:#15803d !important}
.hvr-box{border:1px solid var(--border);border-radius:14px;padding:16px;margin:16px 0;background:var(--entry)}
.hvr-bar{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0;align-items:center}
.hvr-input{padding:9px 12px;border:1px solid var(--border);border-radius:9px;background:var(--theme);color:var(--primary);min-width:210px;flex:1;max-width:360px;font-size:.9rem}
.hvr-muted{opacity:.78;font-size:.84rem}
.hvr-ad{margin:18px 0;text-align:center}
.hvr-hero{margin:14px 0 18px;border-radius:14px;overflow:hidden;border:1px solid var(--border);max-height:280px;background:#0f172a}
.hvr-hero img{width:100%;max-height:280px;object-fit:cover;display:block}
.hvr-hero-coupon{padding:28px;display:flex;align-items:center;justify-content:center;background:linear-gradient(135deg,#1e1b4b 0%,#312e81 55%,#4c1d95 100%)}
.hvr-hero-coupon .hvr-logo-pill{max-height:84px;padding:12px 24px}
.hvr-hero-coupon .hvr-logo-img{max-height:58px}
@media (max-width:600px){
  .hvr-hero-box{padding:16px}
  .hvr-hero-title{font-size:1.3rem}
  .hvr-grid{grid-template-columns:1fr;gap:14px}
  .hvr-input{max-width:100%}
}
</style>
""".strip()

SAVINGS_SCRIPT = """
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
      return navigator.clipboard.writeText(txt);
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
      b.textContent='Saved +$'+add.toFixed(2)+' ✓';
      b.classList.add('hvr-btn-copied');
      b.disabled=true;
      show();
    }
    const c=ev.target.closest('[data-copy]');
    if(c){
      const code=c.dataset.copy||'';
      copyText(code).then(function(){
        const orig=c.dataset.origLabel||c.textContent;
        c.dataset.origLabel=orig;
        c.textContent='Copied: '+code+' ✓';
        c.classList.add('hvr-btn-copied');
        clearTimeout(c._t);
        c._t=setTimeout(function(){
          c.textContent=orig;
          c.classList.remove('hvr-btn-copied');
        },2500);
      });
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
    item: dict[str, Any], badges_html: str, disc: int, has_code: bool
) -> str:
    cat = item["category"]
    store = _esc(item["store"])
    title = _esc(item["title"])
    img = str(item.get("image", "")).strip()

    if cat == "freebie":
        fb_tag = "100% FREE GIVEAWAY"
    elif cat == "coupon":
        fb_tag = (
            f"{disc}% OFF PROMO CODE"
            if disc > 0 and has_code
            else (f"{disc}% OFF DEAL" if disc > 0 else "VERIFIED COUPON")
        )
    else:
        fb_tag = f"-{disc}% PRICE DROP" if disc > 0 else "VERIFIED DEAL"

    fb_cls = f"hvr-fallback hvr-fb-{cat}"
    if img.startswith(("https://", "http://")):
        if cat == "coupon":
            inner = (
                '<div class="hvr-coupon-stage">'
                '<div class="hvr-logo-pill">'
                f'<img class="hvr-logo-img" src="{_esc(img)}" alt="{store}" '
                'loading="lazy" decoding="async" '
                "onerror=\"this.parentElement.style.display='none';"
                "this.parentElement.nextElementSibling.style.display='flex';\">"
                "</div>"
                '<div class="hvr-fallback-inline" style="display:none">'
                f'<span class="hvr-fb-store">{store}</span>'
                f'<span class="hvr-fb-tag">{fb_tag}</span></div></div>'
            )
        else:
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
        f'<div class="hvr-media">{inner}'
        f'<div class="hvr-media-badges">{badges_html}</div></div>'
    )


def _card_html(item: dict[str, Any], slug: str) -> str:
    title = _esc(item["title"])
    store = _esc(item["store"])
    url = _esc(item["url"])
    cat = item["category"]
    orig = float(item.get("original_price", 0.0))
    sale = float(item.get("sale_price", 0.0))
    disc = int(item.get("discount_percent", 0))
    saved = max(0.0, orig - sale)
    code = str(item.get("coupon_code", "")).strip()
    has_code = _is_real_code(code)

    badges = []
    if cat == "freebie":
        badges.append('<span class="hvr-badge hvr-free">100% FREE</span>')
    elif cat == "coupon":
        label = "Verified Code ✓" if has_code else "Verified Deal ✓"
        badges.append(f'<span class="hvr-badge hvr-coupon">{label}</span>')
    elif item.get("is_historical_low"):
        badges.append(
            '<span class="hvr-badge hvr-low">Historical Low ✓</span>'
        )
    else:
        badges.append(
            '<span class="hvr-badge hvr-warn">Standard Drop</span>'
        )
    if disc > 0 and cat != "freebie":
        badges.append(f'<span class="hvr-badge hvr-free">-{disc}%</span>')

    if cat == "freebie":
        worth = (
            f' <s class="hvr-muted">${orig:.2f}</s>' if orig > 0 else ""
        )
        price_line = f'<p class="hvr-price"><strong>$0.00</strong>{worth}</p>'
    elif orig > 0:
        price_line = (
            f'<p class="hvr-price"><strong>${sale:.2f}</strong> '
            f'<s class="hvr-muted">${orig:.2f}</s></p>'
        )
    elif disc > 0:
        tag = "verified promo code" if has_code else "auto-applied deal"
        price_line = f'<p class="hvr-price"><strong>{disc}% OFF</strong> {tag}</p>'
    else:
        tag = "Verified promo code" if has_code else "Verified store offer"
        price_line = f'<p class="hvr-price"><strong>{tag}</strong></p>'

    copy_btn = ""
    if has_code:
        safe_code = _esc(code)
        copy_btn = (
            f'<button class="hvr-btn hvr-btn-copy" type="button" '
            f'data-copy="{safe_code}">Copy: {safe_code}</button>'
        )

    save_btn = ""
    if saved > 0:
        save_btn = (
            f'<button class="hvr-btn hvr-btn-alt" type="button" '
            f'data-save="{saved:.2f}">+${saved:.2f}</button>'
        )

    media_html = _media_html(item, "".join(badges), disc, has_code)
    low_flag = "1" if item.get("is_historical_low") else "0"
    search_key = _esc(f"{item['title']} {item['store']} {code}".lower())
    return (
        f'<div class="hvr-card" data-low="{low_flag}" '
        f'data-search="{search_key}">'
        f"{media_html}"
        f'<div class="hvr-body">'
        f'<h3 class="hvr-title">{title}</h3>'
        f'<div class="hvr-store">{store}</div>'
        f"{price_line}"
        f'<div class="hvr-actions">'
        f'<a class="hvr-btn hvr-btn-cta" href="{url}" target="_blank" '
        'rel="noopener noreferrer sponsored">Get Offer</a>'
        f"{copy_btn}"
        f'<a class="hvr-btn hvr-btn-alt" href="/offers/{slug}/">Details</a>'
        f"{save_btn}</div></div></div>"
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


def _home_section(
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


def _write_home(
    content_dir: Path,
    apis_cfg: dict[str, Any],
    data: dict[str, Any],
    slugs: list[tuple[dict[str, Any], str]],
) -> None:
    updated = data.get("updated_at", datetime.now(UTC).isoformat())
    human_time = _format_human_time(updated)
    counts = data.get("counts", {})

    freebie_cards = [
        _card_html(it, sl) for it, sl in slugs if it["category"] == "freebie"
    ]
    deal_cards = [
        _card_html(it, sl) for it, sl in slugs if it["category"] == "deal"
    ]
    coupon_cards = [
        _card_html(it, sl) for it, sl in slugs if it["category"] == "coupon"
    ]

    ad_html = _ad_slot(apis_cfg)
    sections_html = "\n".join(
        [
            _home_section(
                "100% Free Today",
                "/freebies/",
                freebie_cards[:4],
                len(freebie_cards),
            ),
            _home_section(
                "Top Verified Price Drops",
                "/deals/",
                deal_cards[:4],
                len(deal_cards),
            ),
            _home_section(
                "Verified Global Coupons",
                "/coupons/",
                coupon_cards[:4],
                len(coupon_cards),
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
      sec.querySelectorAll('.hvr-card').forEach(card=>{
        const ok=!t||card.dataset.search.includes(t);
        card.style.display=ok?'':'none';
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
                "HonestValueRadar — Verified Freebies, Deals & Coupons",
                "Automated radar for 100% freebies, historical-low drops, "
                "verified coupons, and honest reward guides.",
                updated,
            ),
            WIDGET_STYLE,
            '<div class="hvr-hero-box">',
            '<div class="hvr-hero-top">',
            "<div>",
            '<h1 class="hvr-hero-title">Verified Freebies, Price Drops &amp; Global Coupons</h1>',
            '<p class="hvr-hero-sub">Auto-checked every 12 hours from official stores. '
            "Expired codes purged automatically. Zero pop-ups.</p>",
            "</div>",
            '<div class="hvr-muted" style="text-align:left">'
            f"Updated: <strong>{_esc(human_time)}</strong><br>"
            'Your Tracked Savings: <strong class="hvr-saved-val">$0.00</strong>'
            "</div>",
            "</div>",
            '<div class="hvr-stats">'
            '<span class="hvr-stat"><span class="hvr-stat-dot hvr-dot-free"></span>'
            f"{counts.get('freebies', 0)} Freebies</span>"
            '<span class="hvr-stat"><span class="hvr-stat-dot hvr-dot-deal"></span>'
            f"{counts.get('deals', 0)} Price Drops</span>"
            '<span class="hvr-stat"><span class="hvr-stat-dot hvr-dot-coupon"></span>'
            f"{counts.get('coupons', 0)} Global Coupons</span>"
            "</div>",
            '<div class="hvr-bar">'
            '<input id="hvr-home-q" class="hvr-input" type="search" '
            'placeholder="Quick filter highlights (game, store, code)...">'
            '<a class="hvr-btn" href="/freebies/">100% Free</a>'
            '<a class="hvr-btn hvr-btn-alt" href="/deals/">Price Drops</a>'
            '<a class="hvr-btn hvr-btn-alt" href="/coupons/">Coupons</a>'
            '<a class="hvr-btn hvr-btn-alt" href="/earn/">Earn Hub</a>'
            "</div></div>",
            ad_html,
            sections_html,
            home_search_script,
            SAVINGS_SCRIPT,
        ]
    )
    (content_dir / "_index.md").write_text(body, encoding="utf-8")


def _write_list_page(
    path: Path,
    title: str,
    desc: str,
    updated: str,
    cards: list[str],
    extra_top: str = "",
    empty_msg: str = "No active items right now. Next auto-check soon.",
    show_low_btn: bool = True,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    grid = (
        f'<div class="hvr-grid" id="hvr-list">{"".join(cards)}</div>'
        if cards
        else f'<div class="hvr-box">{empty_msg}</div>'
    )
    low_btn_html = (
        '<button id="hvr-low-btn" class="hvr-btn hvr-btn-alt" type="button">'
        "Historical Low Only</button>"
        if show_low_btn
        else ""
    )
    filter_bar = f"""
<div class="hvr-bar">
  <input id="hvr-q" class="hvr-input" type="search" placeholder="Filter by title, store, or code...">
  {low_btn_html}
</div>
<script>
(function(){{
  const q=document.getElementById('hvr-q');
  const lb=document.getElementById('hvr-low-btn');
  let lowOnly=false;
  function run(){{
    const t=(q.value||'').toLowerCase().trim();
    document.querySelectorAll('#hvr-list .hvr-card').forEach(el=>{{
      const okT=!t||el.dataset.search.includes(t);
      const okL=!lowOnly||el.dataset.low==='1';
      el.style.display=(okT&&okL)?'':'none';
    }});
  }}
  if(q)q.addEventListener('input',run);
  if(lb)lb.addEventListener('click',function(){{
    lowOnly=!lowOnly;
    lb.textContent=lowOnly?'Showing Historical Lows ✓':'Historical Low Only';
    run();
  }});
}})();
</script>
""".strip()
    content = "\n".join(
        [
            _front_matter(title, desc, updated),
            WIDGET_STYLE,
            extra_top,
            filter_bar if cards else "",
            grid,
            SAVINGS_SCRIPT,
        ]
    )
    path.write_text(content, encoding="utf-8")


def _platform_btn(cfg: dict[str, Any], name: str) -> str:
    url = str(cfg.get("referral_url", "")).strip()
    bonus = _esc(cfg.get("bonus_label", "Welcome Bonus"))
    if url.startswith(("https://", "http://")):
        return (
            f'<a class="hvr-btn hvr-btn-cta" href="{_esc(url)}" target="_blank" '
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
            WIDGET_STYLE,
            '<div class="hvr-grid">',
            '<div class="hvr-card">'
            '<div class="hvr-media">'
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
            f'<div class="hvr-actions">{fc_btn}</div></div></div>',
            '<div class="hvr-card">'
            '<div class="hvr-media">'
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
            f'<div class="hvr-actions">{pw_btn}</div></div></div>',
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
            WIDGET_STYLE,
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
        title = item["title"]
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

        hero_html = ""
        if img.startswith(("https://", "http://")):
            if cat == "coupon":
                hero_html = (
                    '<div class="hvr-hero hvr-hero-coupon">'
                    '<div class="hvr-logo-pill">'
                    f'<img class="hvr-logo-img" src="{_esc(img)}" '
                    f'alt="{_esc(store)}" loading="lazy" '
                    "onerror=\"this.closest('.hvr-hero').style.display='none';\">"
                    "</div></div>"
                )
            else:
                hero_html = (
                    f'<div class="hvr-hero"><img src="{_esc(img)}" '
                    f'alt="{_esc(title)}" loading="lazy" '
                    "onerror=\"this.parentElement.style.display='none';\"></div>"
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
            table_lines.append(f"| Promo Code | `{code}` |")

        copy_btn = (
            f'<button class="hvr-btn hvr-btn-copy" type="button" '
            f'data-copy="{_esc(code)}">Copy Code: {_esc(code)}</button>'
            if has_code
            else ""
        )

        page = "\n".join(
            [
                _front_matter(
                    f"{title} ({store})",
                    f"Verified {disc}% off deal on {store}. Checked "
                    f"{human_checked}.",
                    item["verified_at"],
                ),
                WIDGET_STYLE,
                _offer_json_ld(item),
                hero_html,
                '<div class="hvr-bar">'
                f'<a class="hvr-btn hvr-btn-cta" href="{_esc(item["url"])}" '
                'target="_blank" rel="noopener noreferrer sponsored">'
                f"Claim Verified Offer on {_esc(store)}</a>{copy_btn}</div>",
                "",
                *table_lines,
                "",
                f"{desc}",
                "",
                "### Quick FAQ",
                f"**Is this {store} offer active?** Yes, checked automatically "
                f"on `{human_checked}` and removed automatically once it "
                "expires.",
                SAVINGS_SCRIPT,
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

    _write_home(content_dir, apis_cfg, data, slugs)

    freebies = [_card_html(it, sl) for it, sl in slugs if it["category"] == "freebie"]
    deals = [_card_html(it, sl) for it, sl in slugs if it["category"] == "deal"]
    coupons = [_card_html(it, sl) for it, sl in slugs if it["category"] == "coupon"]

    _write_list_page(
        content_dir / "freebies/_index.md",
        "100% Free Today",
        "Official limited-time paid games and software available for $0.00.",
        updated,
        freebies,
        show_low_btn=False,
    )
    _write_list_page(
        content_dir / "deals/_index.md",
        "Verified Price Drops",
        "Real price drops filtered by historical lows and trusted stores.",
        updated,
        deals,
        show_low_btn=True,
    )

    disc_calc = """
<div class="hvr-box">
  <h3>Instant Discount Calculator</h3>
  <div class="hvr-bar">
    <input id="dc-p" class="hvr-input" type="number" value="100" min="1" step="1">
    <input id="dc-d" class="hvr-input" type="number" value="25" min="1" max="99">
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
