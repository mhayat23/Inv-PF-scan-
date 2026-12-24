"""Builds docs/index.html (one self-contained page) and docs/results.json."""
from __future__ import annotations

import html
import json
from datetime import datetime, timezone
from pathlib import Path

CSS = """
*{box-sizing:border-box;margin:0}
body{background:#0d1117;color:#e6edf3;font:14px/1.45 -apple-system,Segoe UI,Helvetica,Arial,sans-serif;padding:26px 30px;max-width:1360px;margin:0 auto}
.top{display:flex;justify-content:space-between;align-items:flex-end;gap:16px;flex-wrap:wrap;margin-bottom:14px}
h1{font-size:22px;font-weight:650} h1 small{display:block;font-size:12px;color:#8b949e;font-weight:500;letter-spacing:.08em;text-transform:uppercase;margin-bottom:4px}
.scan{color:#8b949e;font-size:13px;text-align:right}
.tabs{display:flex;gap:6px;margin-bottom:16px;border-bottom:1px solid #30363d}
.tab{padding:9px 18px;color:#8b949e;border:0;border-bottom:2px solid transparent;font-weight:600;background:none;cursor:pointer;font-size:14px}
.tab.active{color:#e6edf3;border-color:#2f81f7}
.panel{display:none}.panel.active{display:block}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:18px}
.k{background:#161b22;border:1px solid #30363d;border-radius:10px;padding:12px 16px}
.k b{font-size:26px;display:block;line-height:1.1}.k span{color:#8b949e;font-size:12px}
.pk b{color:#ff7eb6}.gr b{color:#3fb950}
h2{font-size:13px;text-transform:uppercase;letter-spacing:.08em;color:#8b949e;margin:6px 0 10px;font-weight:600}
.slots{display:grid;grid-template-columns:repeat(5,1fr);gap:10px;margin-bottom:20px}
.slot{border-radius:9px;padding:9px 13px;border:1px solid #30363d;min-height:56px}
.slot b{display:block;font-size:15px}.slot span{font-size:12px;color:#8b949e}
.slot.full{background:#0f2036;border-color:#1f6feb}.slot.full b{color:#79c0ff}
.slot.plan{background:#12261a;border-color:#238636;border-style:dashed}.slot.plan b{color:#56d364}
.slot.empty{border-style:dashed}.slot.empty b{color:#6e7681;font-weight:500}
.card{background:#161b22;border:1px solid #30363d;border-radius:10px;padding:6px 0;margin-bottom:20px;overflow-x:auto}
table{width:100%;border-collapse:collapse}
th{text-align:left;font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:#8b949e;padding:10px 12px;border-bottom:1px solid #30363d;font-weight:600;white-space:nowrap}
td{padding:11px 12px;border-bottom:1px solid #21262d;white-space:nowrap;vertical-align:top}tr:last-child td{border-bottom:0}
td.n{color:#6e7681}td.tk{font-weight:650}td.tk small,td small{display:block;font-weight:400;color:#8b949e;font-size:11.5px}
.num{text-align:right;font-variant-numeric:tabular-nums}.sl{color:#ff7b72}.tg{color:#56d364}
.pips i{display:inline-block;width:9px;height:9px;border-radius:50%;background:#30363d;margin-right:3px}.pips i.on{background:#2f81f7}
.tag{padding:3px 9px;border-radius:20px;font-size:12px;font-weight:600;white-space:nowrap}
.tag.buy{background:#12261a;color:#56d364;border:1px solid #238636}
.tag.wait{background:#2d2208;color:#e3b341;border:1px solid #9e6a03}
.tag.held{background:#0c2d6b33;color:#79c0ff;border:1px solid #1f6feb}
.tag.warn{background:#3a1216;color:#ff7b72;border:1px solid #da3633}
.sh{display:block;width:fit-content;max-width:230px;white-space:normal;line-height:1.35;margin-top:4px;padding:2px 8px;border-radius:12px;font-size:11.5px;font-weight:600;border:1px solid}.sh.yes{background:#10281a;border-color:#2e7d46;color:#56d364}.sh.chk{background:#2e2511;border-color:#9a7b20;color:#e3b341}.sh.no{background:#2d1517;border-color:#9a3a3a;color:#ff7b72}
.lt{display:block;width:fit-content;margin-top:4px;padding:2px 8px;border-radius:12px;background:#3b2a12;border:1px solid #9a6a20;color:#ffa657;font-size:11.5px;font-weight:600}
.lt2{display:block;color:#8b949e;font-size:11px;margin-top:2px}
.lc{color:#e3b341;font-size:11.5px}
.two{display:grid;grid-template-columns:1.1fr 1fr;gap:16px}
.srow{display:flex;align-items:center;gap:12px;padding:6px 16px}.srow span{width:170px;font-size:13px}.srow em{color:#8b949e;font-style:normal;font-size:12px}
.sbar{display:flex;gap:4px}.sbar i{width:34px;height:10px;border-radius:3px;background:#30363d}.sbar i.on{background:#2f81f7}.sbar i.plan{background:#3fb950}
.rules{padding:10px 16px;color:#8b949e;font-size:12.5px}.rules div{margin:3px 0}.rules b{color:#e6edf3;font-weight:600}
details{background:#161b22;border:1px solid #30363d;border-radius:10px;padding:10px 16px;margin-bottom:12px}
summary{cursor:pointer;color:#c9d1d9;font-weight:600}
details p,details li{color:#8b949e;font-size:13px;margin-top:6px}
.chip{display:inline-block;padding:2px 8px;border-radius:12px;background:#21262d;margin:2px 3px 2px 0;font-size:12px;color:#c9d1d9}
.empty-msg{padding:18px;color:#8b949e}
.foot{color:#6e7681;font-size:12px;margin-top:14px}
@media(max-width:760px){.kpis{grid-template-columns:repeat(2,1fr)}.slots{grid-template-columns:repeat(2,1fr)}.two{grid-template-columns:1fr}body{padding:16px}}
"""

JS = """
document.querySelectorAll('.tab').forEach(function(t){t.addEventListener('click',function(){
document.querySelectorAll('.tab').forEach(function(x){x.classList.remove('active')});
document.querySelectorAll('.panel').forEach(function(x){x.classList.remove('active')});
t.classList.add('active');document.getElementById(t.dataset.p).classList.add('active');
try{location.hash=t.dataset.p}catch(e){}});});
var h=(location.hash||'').slice(1);var tb=document.querySelector('.tab[data-p="'+h+'"]');if(tb){tb.click()}
"""


def esc(x) -> str:
    return html.escape(str(x))


def num(x) -> str:
    if x is None:
        return "-"
    x = float(x)
    if abs(x) >= 1000:
        return f"{x:,.1f}"
    if abs(x) >= 100:
        return f"{x:,.2f}"
    return f"{x:,.2f}" if abs(x) >= 1 else f"{x:,.3f}"


def pips(k: int, n: int) -> str:
    return '<span class="pips">' + "".join(f'<i class="{"on" if i < k else ""}"></i>' for i in range(n)) + f"</span> {k}/{n}"


def chips(items) -> str:
    return "".join(f'<span class="chip">{esc(i)}</span>' for i in items) or '<span class="chip">none</span>'


def panel(market: str, m: dict, active: bool) -> str:
    cfg, alloc = m["cfg"], m["alloc"]
    slots, cap = cfg["slots"], cfg["max_per_sector"]
    cur = cfg.get("currency", "")
    asset = cfg.get("asset_word", "stock")
    Asset = asset.capitalize()
    rows = alloc["rows"]
    buys = [r for r in rows if r["action_kind"] == "buy"]
    waits = [r for r in rows if r["action_kind"] == "wait"]
    helds = [r for r in rows if r["action_kind"] == "held"]
    held_n = alloc["used_before"]

    kpi = f"""<div class="kpis">
<div class="k"><b>{held_n} / {slots}</b><span>slots used ({slots - held_n} open; {len(buys)} planned from this scan)</span></div>
<div class="k"><b>{len(rows)}</b><span>shortlisted setups &middot; {m['n_scanned']} of {m['n_total']} {asset}s scanned</span></div>
<div class="k pk"><b>{m['n_pink']}</b><span>Pink &middot; waiting for zone / breakout</span></div>
<div class="k gr"><b>{m['n_green']}</b><span>Green &middot; at zone / breakout / engulf</span></div></div>"""
    if m.get("max_per_stock"):
        kpi += f'<p class="foot" style="margin:-8px 0 14px">Maximum per {asset} (10% rule): <b>{cur} {m["max_per_stock"]:,.0f}</b></p>'

    if cfg.get("panel_note"):
        kpi += f'<p class="foot" style="margin:-4px 0 14px">{esc(cfg["panel_note"])}</p>'

    held_tickers = [h["ticker"] for h in m["holdings"]]
    slot_html = ""
    for t in held_tickers:
        slot_html += f'<div class="slot full"><b>{esc(t)}</b><span>in your portfolio</span></div>'
    for r in buys:
        slot_html += f'<div class="slot plan"><b>{esc(r["ticker"])}</b><span>planned: {esc(r["sector"])}</span></div>'
    for _ in range(max(0, slots - len(held_tickers) - len(buys))):
        slot_html += '<div class="slot empty"><b>Open</b><span>waiting for a setup</span></div>'

    hold_html = ""
    if m["holdings"]:
        body = ""
        for h in m["holdings"]:
            alert = f'<span class="tag {h.get("alert_kind", "warn")}">{esc(h["alert"])}</span>' if h.get("alert") else ""
            body += (f'<tr><td class="tk">{esc(h["ticker"])}<small>{esc(h["status"])}</small></td>'
                     f'<td class="num">{esc(h.get("entry") or "-")}</td><td class="num sl">{esc(h.get("stop") or "-")}</td>'
                     f'<td class="num">{num(h.get("last_close"))}</td><td class="num">{h.get("pnl_pct", "-")}</td>'
                     f'<td class="num">{h.get("r_multiple", "-")}</td><td>{alert}</td></tr>')
        hold_html = (f'<h2>Your holdings</h2><div class="card"><table><thead><tr><th>{Asset}</th><th class="num">Entry</th>'
                     '<th class="num">Stop</th><th class="num">Last close</th><th class="num">P/L %</th>'
                     f'<th class="num">R</th><th>Alert</th></tr></thead><tbody>{body}</tbody></table></div>')

    def table(rs, title):
        if not rs:
            return f'<h2>{title}</h2><div class="card"><div class="empty-msg">Nothing here in this scan.</div></div>'
        body = ""
        for i, r in enumerate(rs, 1):
            s = r["signal"]
            z = s.get("zone")
            lc = '<span class="lc">short history, lower confidence</span>' if s.get("lower_confidence") else ""
            sector_note = "" if r["sector_known"] else "<small>sector unknown</small>"
            if r.get("near_atl"):
                d = r.get("atl_dist_pct") or 0
                sector_note += f'<span class="lt">&#9660; Near lifetime low &middot; {d:.0f}% above</span>'
                if r.get("short_history"):
                    sector_note += '<span class="lt2">since listing (under 24 months)</span>'

            if r.get("note"):
                nl = r["note"].lower()
                nk = "no" if nl.startswith("non") or "not" in nl else "chk" if "check" in nl else "yes"
                sector_note += f'<span class="sh {nk}">{esc(r["note"])}</span>'

            rr = "-" if s["rr"] is None else f'{s["rr"]:.1f}:1'
            final = s["targets"][-1] if len(s["targets"]) > 1 else s["t1"]
            kind = r["action_kind"]
            body += (f'<tr><td class="n">{i}</td><td class="tk">{esc(r["ticker"])}<small>{esc(r["sector"])}</small>{sector_note}</td>'
                     f'<td>{esc(s["setup_name"])}<small>{esc(s["tf_name"])} candle &middot; zone {esc(s["zone_tf_name"])}</small>{lc}</td>'
                     f'<td class="num">{num(s["entry"])}<small>{esc(s["order"].replace("_", " "))}</small></td>'
                     f'<td class="num sl">{num(s["stop"])}<small>risk {s["risk_pct"]:.1f}%</small></td>'
                     f'<td class="num tg">{num(s["t1"])}<small>final {num(final)}</small></td>'
                     f'<td class="num">{rr}<small>{esc(s["mode"])}</small></td>'
                     f'<td>{pips(s["enh_k"], s["enh_n"])}</td><td class="num">{r["score"]:.0f}</td>'
                     f'<td><span class="tag {kind}">{esc(r["action"])}</span></td></tr>')
        return (f'<h2>{title}</h2><div class="card"><table><thead><tr><th>#</th><th>{Asset}</th><th>Setup</th>'
                f'<th class="num">Entry</th><th class="num">Stop</th><th class="num">Target 1 (2:1)</th>'
                f'<th class="num">Room to zone</th><th>Enhancers</th><th class="num">Score</th><th>Action</th></tr></thead>'
                f'<tbody>{body}</tbody></table></div>')

    sec = ""
    for name, c in alloc["sector_counts"]:
        pre = sum(1 for r in buys if r["sector"] == name)
        have = c - pre
        sec += (f'<div class="srow"><span>{esc(name)}</span><div class="sbar">'
                + "".join(f'<i class="{"on" if k < have else "plan" if k < c else ""}"></i>' for k in range(cap))
                + f'</div><em>{c}/{cap}</em></div>')
    if not sec:
        sec = '<div class="empty-msg">No sector has a holding yet.</div>'

    failed = ""
    for g in m["green_failed"]:
        items = "".join(f'<li><b>{esc(x["setup"])}</b> ({esc(x["tf"])}): {esc(x["reason"])}</li>' for x in g["rejected"]) \
            or f'<li>{esc(g["flag_reason"])}: no setup was complete yet</li>'
        failed += f'<p><b>{esc(g["ticker"])}</b> &middot; {esc(g["flag_reason"])}</p><ul>{items}</ul>'
    cov = m["coverage"]
    details = (
        f'<details><summary>Green list ({m["n_green"]}): {esc(", ".join(m["green"][:12]))}{"..." if len(m["green"]) > 12 else ""}</summary>'
        f'<p>{chips(m["green"])}</p></details>'
        f'<details><summary>Pink list ({m["n_pink"]})</summary><p>{chips(m["pink"])}</p></details>'
        f'<details><summary>Green but not shortlisted ({len(m["green_failed"])}): why</summary>{failed or "<p>None.</p>"}</details>'
        f'<details><summary>Data coverage: {cov["ok"]} ok, {len(cov["missing"])} no data, {len(cov["short_history"])} short history, '
        f'{len(cov["too_short"])} not enough data</summary>'
        f'<p><b>No data from the provider</b> (fix the "yahoo" column in the watchlist): {chips(cov["missing"])}</p>'
        f'<p><b>Short history</b> (controlling Weekly zones only): {chips(cov["short_history"])}</p>'
        f'<p><b>Not enough data</b> (skipped): {chips(cov["too_short"])}</p></details>')

    rules = ('<div class="card rules"><div><b>Long only.</b> Supply zones are used only for room and targets.</div>'
             '<div><b>Weekly zones:</b> controlling only. <b>Monthly / 3-Month:</b> controlling, or near the monthly EMA 20.</div>'
             '<div><b>Min 2:1</b> to the opposing strong higher-time-frame supply zone, else a deeper entry, else rejected.</div>'
             '<div><b>Breakout:</b> valid line (3 / 4 points), volume up, wick 20% or less, stop below the candle.</div>'
             '<div><b>Engulf:</b> inside the zone, body covers 70% or more, wick 20% or less.</div>'
             '<div><b>Exit:</b> 25% at each of 4 targets, stop to cost after 2:1.</div></div>')

    return (f'<section class="panel{" active" if active else ""}" id="{market}">{kpi}'
            f'<h2>Portfolio slots</h2><div class="slots">{slot_html}</div>{hold_html}'
            f'{table(buys, f"Buy list: best high-probability setups ({cur})")}'
            f'{table(waits + helds, "Waiting list and held")}'
            f'<div class="two"><div><h2>Sector count (max {cap} per sector)</h2><div class="card" style="padding:8px 0">{sec}</div></div>'
            f'<div><h2>Rules applied</h2>{rules}</div></div>{details}</section>')


def render(markets: dict, meta: dict, out_dir: str):
    tabs, panels = "", ""
    for i, (name, m) in enumerate(markets.items()):
        tabs += f'<button class="tab{" active" if i == 0 else ""}" data-p="{name}">{esc(m["cfg"].get("label", name))} &middot; {m["cfg"]["slots"]} slots</button>'
        panels += panel(name, m, i == 0)
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Trading Setup: investment Setup</title><style>{CSS}</style></head><body>
<div class="top"><h1><small>Trading Setup &middot; investment Setup</small>Portfolio scan results</h1>
<div class="scan">Weekly &middot; Monthly &middot; 3-Month candles &middot; long only<br>Scan of {esc(meta["asof"])} ({esc(meta["why"])})</div></div>
<div class="tabs">{tabs}</div>{panels}
<div class="foot">Generated {esc(meta["generated"])} UTC. This page is a rule-based screen, not financial advice. Check the chart before you place any order.</div>
<script>{JS}</script></body></html>"""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(page, encoding="utf-8")
    slim = {k: {"alloc": v["alloc"], "holdings": v["holdings"], "green": v["green"], "pink": v["pink"],
                "coverage": v["coverage"]} for k, v in markets.items()}
    (out / "results.json").write_text(json.dumps({"meta": meta, "markets": slim}, indent=1, default=str), encoding="utf-8")
    (out / ".nojekyll").write_text("")
