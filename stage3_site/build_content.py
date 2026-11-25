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

WIDGET_STYLE = """
<style>
.hvr-grid{display:grid;gap:14px;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));margin:16px 0}
.hvr-card{border:1px solid var(--border);border-radius:10px;padding:14px;background:var(--entry)}
.hvr-badge{display:inline-block;padding:2px 8px;border-radius:99px;font-size:.78rem;font-weight:700;margin-right:6px}
.hvr-free{background:#15803d;color:#fff}
.hvr-low{background:#1d4ed8;color:#fff}
.hvr-warn{background:#b45309;color:#fff}
.hvr-btn{display:inline-block;padding:7px 12px;border-radius:7px;background:var(--primary);color:var(--theme);text-decoration:none;font-size:.86rem;font-weight:600;border:0;cursor:pointer;margin:4px 4px 0 0}
.hvr-btn-alt{background:transparent;color:var(--primary);border:1px solid var(--border)}
.hvr-box{border:1px solid var(--border);border-radius:10px;padding:16px;margin:16px 0;background:var(--entry)}
.hvr-bar{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0}
.hvr-input{padding:7px 10px;border:1px solid var(--border);border-radius:7px;background:var(--theme);color:var(--primary)}
.hvr-muted{opacity:.78;font-size:.85rem}
.hvr-ad{margin:18px 0;text-align:center}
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
  document.addEventListener('click',function(ev){
    const b=ev.target.closest('[data-save]');
    if(b&&!b.disabled){
      const add=parseFloat(b.dataset.save||'0')||0;
      localStorage.setItem(K,(getS()+add).toFixed(2));
      b.textContent='Saved +$'+add.toFixed(2)+' ✓';
      b.disabled=true;
      show();
    }
    const c=ev.target.closest('[data-copy]');
    if(c&&navigator.clipboard){
      navigator.clipboard.writeText(c.dataset.copy||'');
      c.textContent='Copied: '+c.dataset.copy+' ✓';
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


def _card_html(item: dict[str, Any], slug: str) -> str:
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
        badges.append(
            '<span class="hvr-badge hvr-low">Historical Low ✓</span>'
        )
    elif cat == "deal":
        badges.append(
            '<span class="hvr-badge hvr-warn">Standard Drop ⚠️</span>'
        )
    if disc > 0 and cat != "freebie":
        badges.append(f'<span class="hvr-badge hvr-free">-{disc}%</span>')

    price_line = (
        f"<p><strong>$0.00</strong> <s class=\"hvr-muted\">${orig:.2f}</s>"
        " (USD)</p>"
        if cat == "freebie"
        else (
            f"<p><strong>${sale:.2f}</strong> "
            f'<s class="hvr-muted">${orig:.2f}</s> (USD)</p>'
            if orig > 0
            else f"<p><strong>{disc}% OFF</strong> verified code</p>"
        )
    )

    code = str(item.get("coupon_code", "")).strip()
    copy_btn = ""
    if code:
        safe_code = _esc(code)
        copy_btn = (
            f'<button class="hvr-btn hvr-btn-alt" '
            f'data-copy="{safe_code}">Copy: {safe_code}</button>'
        )

    save_btn = ""
    if saved > 0:
        save_btn = (
            f'<button class="hvr-btn hvr-btn-alt" '
            f'data-save="{saved:.2f}">Track +${saved:.2f}</button>'
        )

    low_flag = "1" if item.get("is_historical_low") else "0"
    search_key = _esc(f"{item['title']} {item['store']}".lower())
    return (
        f'<div class="hvr-card" data-low="{low_flag}" '
        f'data-search="{search_key}">'
        f"<div>{''.join(badges)}</div>"
        f'<h3 style="margin:8px 0 4px">{title}</h3>'
        f'<div class="hvr-muted">Store: {store}</div>'
        f"{price_line}"
        f'<a class="hvr-btn" href="{url}" target="_blank" '
        'rel="noopener noreferrer sponsored">Get Offer</a>'
        f'<a class="hvr-btn hvr-btn-alt" href="/offers/{slug}/">Details</a>'
        f"{copy_btn}{save_btn}</div>"
    )


def _offer_json_ld(item: dict[str, Any]) -> str:
    offer_ld = {
        "@context": "https://schema.org",
        "@type": "Offer",
        "name": item["title"],
        "priceCurrency": "USD",
        "price": f"{float(item.get('sale_price', 0.0)):.2f}",
        "availability": "https://schema.org/InStock",
        "url": item["url"],
        "seller": {"@type": "Organization", "name": item["store"]},
    }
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


def _write_home(
    content_dir: Path,
    apis_cfg: dict[str, Any],
    data: dict[str, Any],
    slugs: list[tuple[dict[str, Any], str]],
) -> None:
    updated = data.get("updated_at", datetime.now(UTC).isoformat())
    counts = data.get("counts", {})
    top_cards = "".join(_card_html(it, sl) for it, sl in slugs[:6])
    ad_html = _ad_slot(apis_cfg)
    body = "\n".join(
        [
            _front_matter(
                "HonestValueRadar — Verified Freebies, Deals & Tasks",
                "Automated radar for 100% freebies, historical-low drops, "
                "verified coupons, and honest reward guides.",
                updated,
            ),
            WIDGET_STYLE,
            '<div class="hvr-box">',
            "<strong>Verified Today:</strong> "
            f"{counts.get('freebies', 0)} Freebies · "
            f"{counts.get('deals', 0)} Price Drops · "
            f"{counts.get('coupons', 0)} Coupons "
            f'<span class="hvr-muted">(Updated: {_esc(updated)})</span><br>',
            '<strong>Your Tracked Savings:</strong> '
            '<span class="hvr-saved-val">$0.00</span> '
            '<span class="hvr-muted">(Saved locally in your browser)</span>',
            '<div class="hvr-bar">'
            '<a class="hvr-btn" href="/freebies/">100% Free Today</a>'
            '<a class="hvr-btn" href="/deals/">Price Drops</a>'
            '<a class="hvr-btn" href="/coupons/">Verified Coupons</a>'
            '<a class="hvr-btn" href="/earn/">Easy Tasks & Guides</a>'
            "</div></div>",
            ad_html,
            "## Top Verified Highlights",
            f'<div class="hvr-grid">{top_cards}</div>',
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
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    grid = (
        f'<div class="hvr-grid" id="hvr-list">{"".join(cards)}</div>'
        if cards
        else f'<div class="hvr-box">{empty_msg}</div>'
    )
    filter_bar = """
<div class="hvr-bar">
  <input id="hvr-q" class="hvr-input" type="search" placeholder="Filter offers...">
  <button id="hvr-low-btn" class="hvr-btn hvr-btn-alt" type="button">
    Historical Low Only
  </button>
</div>
<script>
(function(){
  const q=document.getElementById('hvr-q');
  const lb=document.getElementById('hvr-low-btn');
  let lowOnly=false;
  function run(){
    const t=(q.value||'').toLowerCase();
    document.querySelectorAll('#hvr-list .hvr-card').forEach(el=>{
      const okT=el.dataset.search.includes(t);
      const okL=!lowOnly||el.dataset.low==='1';
      el.style.display=(okT&&okL)?'':'none';
    });
  }
  if(q)q.addEventListener('input',run);
  if(lb)lb.addEventListener('click',function(){
    lowOnly=!lowOnly;
    lb.textContent=lowOnly?'Showing Historical Lows ✓':'Historical Low Only';
    run();
  });
})();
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
            f'<a class="hvr-btn" href="{_esc(url)}" target="_blank" '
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
            '<span class="hvr-badge hvr-free">Fast Tasks</span>'
            "<h3>1. Freecash — Games & App Trials</h3>"
            "<p>Earn directly from official game milestones and short surveys. "
            "Withdraw via PayPal, Gift Cards, or Crypto directly from "
            "Freecash.</p>"
            "<ol><li>Sign up with Google or Email.</li>"
            "<li>Pick 1 high-rated app install or quick milestone.</li>"
            "<li>Cash out once you reach the low minimum threshold.</li></ol>"
            f"{fc_btn}</div>",
            '<div class="hvr-card">'
            '<span class="hvr-badge hvr-low">Passive + Surveys</span>'
            "<h3>2. Pawns.app — Background & Quick Polls</h3>"
            "<p>Share unused bandwidth safely in the background or answer "
            "short polls. Minimum payout is $5 via PayPal or Crypto.</p>"
            "<ol><li>Install the official app on PC or phone.</li>"
            "<li>Keep it running quietly in the background.</li>"
            "<li>Withdraw directly once your balance hits $5.</li></ol>"
            f"{pw_btn}</div>",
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
        orig = float(item.get("original_price", 0.0))
        sale = float(item.get("sale_price", 0.0))
        disc = int(item.get("discount_percent", 0))
        low_txt = "Yes ✓" if item.get("is_historical_low") else "Standard Drop"
        desc = item.get("description") or f"Verified offer on {store}."
        code = str(item.get("coupon_code", "")).strip()
        code_row = f"| Promo Code | `{code}` |\n" if code else ""
        page = "\n".join(
            [
                _front_matter(
                    f"{title} ({store})",
                    f"Verified {disc}% off deal on {store}. Checked "
                    f"{item['verified_at']}.",
                    item["verified_at"],
                ),
                WIDGET_STYLE,
                _offer_json_ld(item),
                f"## Verified Snapshot: {title}",
                "",
                "| Field | Verified Value |",
                "| :--- | :--- |",
                f"| Official Store | {store} |",
                f"| Original Price | ${orig:.2f} USD |",
                f"| Current Price | **${sale:.2f} USD** |",
                f"| Discount | **{disc}% OFF** |",
                f"| Historical Low | {low_txt} |",
                f"| Last Checked | {item['verified_at']} |",
                code_row.rstrip(),
                "",
                f"{desc}",
                "",
                f'<a class="hvr-btn" href="{_esc(item["url"])}" '
                'target="_blank" rel="noopener noreferrer sponsored">'
                f"Claim Verified Offer on {_esc(store)}</a>",
                "",
                "### Quick FAQ",
                f"**Is this {store} deal active?** Yes, checked automatically "
                f"on `{item['verified_at']}` and removed immediately once it "
                "expires.",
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
    )
    _write_list_page(
        content_dir / "deals/_index.md",
        "Verified Price Drops",
        "Real price drops filtered by historical lows and trusted stores.",
        updated,
        deals,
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
    )
    _write_earn_page(content_dir, apis_cfg, updated)
    _write_transparency_page(content_dir, updated)
    _write_offer_pages(content_dir, slugs, updated)

    LOGGER.info("Generated Hugo content for %d verified offers.", len(slugs))
    return 0


if __name__ == "__main__":
    sys.exit(build_site())
