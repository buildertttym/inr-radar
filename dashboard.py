"""
INR theme dashboard - builds one self-contained HTML page (docs/index.html).

Runs anywhere Python runs: in a Claude scheduled task, on your laptop, or for free
on GitHub Actions (see README.md) - so it keeps updating without a Claude subscription.

Themes: AI power & bottlenecks, Cybersecurity, Quantum & post-quantum.
Signals use the same rules as watchlist.py (research flags, not buy orders):
  BUY-ZONE    above 200DMA, fwd P/E <= 30 (profitable), RSI < 75
  EXTENDED    > 25% above 200DMA or fwd P/E > 30  -> don't chase
  SPECULATIVE above 200DMA but no profits (negative/no fwd P/E)
  WAIT        below 200DMA -> wait for reclaim or scale in 1/3 at a time
Optional email: set GMAIL_USER, GMAIL_APP_PASSWORD, MAIL_TO env vars and run with --email.
Not financial advice.
"""
import os, sys, math, html, json, datetime as dt, smtplib
from email.mime.text import MIMEText
import pandas as pd, yfinance as yf

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "docs", "index.html")
HIST = os.path.join(HERE, "docs", "signals_history.json")
WATCHLIST = os.path.join(HERE, "watchlist.json")
REPO = os.environ.get("GITHUB_REPOSITORY", "buildertttym/inr-radar")
NO_PE_KINDS = ("Crypto", "Fund", "Index")  # judged on trend only, like ETFs

# theme -> list of (ticker, name, what it is, INR note)
THEMES = {
    "AI power & bottlenecks": {
        "blurb": "Power, grid and chips that AI build-outs are short of. Basket from the monthly bottleneck scoreboard.",
        "notes": "3 Dec scoreboard: power / permitted data-center sites is the #1 constraint; memory is amber (glut fears).",
        "names": [
            ("NVDA", "Nvidia", "AI chips (bellwether)", "✅ Nasdaq"),
            ("GEV", "GE Vernova", "Gas turbines / grid", "✅ NYSE"),
            ("VST", "Vistra", "Power generation", "✅ NYSE"),
            ("CEG", "Constellation", "Nuclear power", "✅ Nasdaq"),
            ("BE", "Bloom Energy", "Fuel cells", "✅ NYSE"),
            ("6501.T", "Hitachi", "Grid equipment", "✅ Tokyo"),
            ("PWR", "Quanta Services", "Grid contractors", "✅ NYSE"),
            ("IBE.MC", "Iberdrola", "Power + networks", "✅ Madrid"),
            ("ASML", "ASML", "Chip-making machines", "✅ Nasdaq/AMS"),
            ("SNDK", "SanDisk", "NAND flash (amber)", "✅ Nasdaq"),
        ],
    },
    "Cybersecurity": {
        "blurb": "Security software. Breaches and the Dec 2026 post-quantum warning push budgets up.",
        "notes": "2 Dec: NSA/CISA plus Anthropic, OpenAI, Google, Microsoft and others urged a fast move to post-quantum encryption. The sector jumped 7-16% in one day, so most names are EXTENDED.",
        "names": [
            ("CRWD", "CrowdStrike", "Endpoint security", "✅ Nasdaq"),
            ("PANW", "Palo Alto Networks", "Network / platform", "✅ Nasdaq"),
            ("ZS", "Zscaler", "Zero-trust cloud", "✅ Nasdaq"),
            ("NET", "Cloudflare", "Edge network + PQC", "✅ NYSE"),
            ("FTNT", "Fortinet", "Firewalls", "✅ Nasdaq"),
            ("CHKP", "Check Point", "Firewalls (Israel)", "✅ Nasdaq"),
            ("S", "SentinelOne", "Endpoint security", "✅ NYSE"),
            ("HO.PA", "Thales", "Defence + encryption (EU)", "✅ Paris"),
            ("WCBR.L", "WisdomTree Cybersecurity UCITS", "Sector ETF", "✅ UCITS - check KID"),
        ],
    },
    "Quantum & post-quantum": {
        "blurb": "Quantum computers and the companies selling quantum-safe encryption. Early stage: most have no profits yet.",
        "notes": "These are pure-play lottery tickets: big revenue multiples, no profits, 50-70% below highs. Post-quantum crypto names (LAES, ARQQ) spiked 27-49% on the news.",
        "names": [
            ("IONQ", "IonQ", "Trapped-ion quantum", "✅ NYSE"),
            ("RGTI", "Rigetti", "Superconducting quantum", "✅ Nasdaq"),
            ("QBTS", "D-Wave", "Quantum annealing", "✅ NYSE"),
            ("INFQ", "Infleqtion", "Neutral-atom quantum", "✅ NYSE"),
            ("IBM", "IBM", "Quantum + profitable core", "✅ NYSE"),
            ("HON", "Honeywell", "Owns most of Quantinuum", "✅ Nasdaq"),
            ("LAES", "SEALSQ", "Post-quantum chips (CH)", "✅ Nasdaq"),
            ("ARQQ", "Arqit", "Quantum-safe encryption (UK)", "✅ Nasdaq"),
            ("QNTM.L", "VanEck Quantum UCITS", "Sector ETF", "⚠ check KID for TSMC/non-OECD"),
        ],
    },
}
BENCH = "SPY"
PICKS = "My picks"

def themes():
    """The fixed themes plus your own picks from watchlist.json (added with the + button)."""
    try: picks = json.load(open(WATCHLIST)).get("picks", [])
    except Exception: picks = []
    out = {PICKS: {"blurb": "Anything you added with the search box: stocks, ETFs or crypto. Same signals and daily report as the themes.",
                   "notes": "", "pick": True,
                   "names": [(p["symbol"], p.get("name") or p["symbol"], p.get("kind") or "Stock", "Your pick") for p in picks]}}
    out.update(THEMES)
    return out

def no_pe(what): return "ETF" in what or what in NO_PE_KINDS

def rsi(s, n=14):
    d = s.diff(); up = d.clip(lower=0).rolling(n).mean(); dn = (-d.clip(upper=0)).rolling(n).mean()
    v = 100 - 100 / (1 + up / dn); return float(v.iloc[-1]) if len(v.dropna()) else None

def pct(a, b): return (a / b - 1) * 100 if b else None

def signal(vs200, fpe, r, etf=False):
    if vs200 is None: return "NO DATA"
    if vs200 < 0: return "WAIT"
    if vs200 > 25 or (fpe and fpe > 30): return "EXTENDED"
    if not etf and (not fpe or fpe <= 0): return "SPECULATIVE"
    return "BUY-ZONE" + (" (RSI hot)" if r and r >= 75 else "")

def load(TH):
    tickers = list(dict.fromkeys([t for th in TH.values() for t, *_ in th["names"]] + [BENCH]))
    px = yf.download(tickers, period="2y", auto_adjust=True, progress=False, threads=True)["Close"]
    rows = {}
    for th, cfg in TH.items():
        for tk, name, what, inr in cfg["names"]:
            if tk in rows: continue
            s = px[tk].dropna() if tk in px else pd.Series(dtype=float)
            if len(s) < 60:
                rows[tk] = dict(theme=th, tk=tk, name=name, what=what, inr=inr, ok=False); continue
            p = float(s.iloc[-1]); fpe = None
            if not no_pe(what):
                try: fpe = (yf.Ticker(tk).info or {}).get("forwardPE")
                except Exception: pass
            g = lambda n: pct(p, float(s.iloc[-n - 1])) if len(s) > n else None
            vs200 = pct(p, float(s.iloc[-200:].mean())) if len(s) >= 200 else None
            r = rsi(s)
            rows[tk] = dict(theme=th, tk=tk, name=name, what=what, inr=inr, ok=True, price=p,
                            date=s.index[-1].date().isoformat(), d1=g(1), w1=g(5), m1=g(21), m6=g(126),
                            vs200=vs200, vs50=pct(p, float(s.iloc[-50:].mean())), rsi=r,
                            off_high=pct(p, float(s.iloc[-252:].max())), fpe=fpe,
                            sig=signal(vs200, fpe, r, etf=no_pe(what)), spark=[float(x) for x in s.iloc[-126:]])
    spy = px[BENCH].dropna()
    return rows, spy

# ---------- rendering ----------
def f(v, suf="%", dec=1):
    if v is None or (isinstance(v, float) and math.isnan(v)): return '<span class="muted">–</span>'
    cls = "pos" if v > 0 else ("neg" if v < 0 else "")
    return f'<span class="{cls}">{v:+.{dec}f}{suf}</span>'

def spark(vals, w=120, h=32):
    if not vals or len(vals) < 2: return ""
    lo, hi = min(vals), max(vals); rng = (hi - lo) or 1
    pts = " ".join(f"{i*(w-4)/(len(vals)-1)+2:.1f},{h-2-(v-lo)/rng*(h-4):.1f}" for i, v in enumerate(vals))
    up = vals[-1] >= vals[0]; ex, ey = pts.split()[-1].split(",")
    return (f'<svg class="spark" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="6-month trend">'
            f'<polyline fill="none" stroke="var(--{"up" if up else "down"})" stroke-width="1.5" points="{pts}"/>'
            f'<circle cx="{ex}" cy="{ey}" r="2.2" fill="var(--{"up" if up else "down"})"/></svg>')

def theme_chart(rows, spy, th, tks):
    """Equal-weight 6-month index of the theme vs SPY, both rebased to 100."""
    series = [pd.Series(rows[t]["spark"]) / rows[t]["spark"][0] * 100 for t in tks if rows[t]["ok"] and len(rows[t]["spark"]) == 126]
    if not series: return ""
    idx = pd.concat(series, axis=1).mean(axis=1).tolist()
    sp = (spy.iloc[-126:] / spy.iloc[-126] * 100).tolist()
    W, H, L, B = 560, 170, 40, 22
    lo, hi = min(min(idx), min(sp)), max(max(idx), max(sp)); pad = (hi - lo) * .08 or 1; lo -= pad; hi += pad
    X = lambda i, n: L + i * (W - L - 8) / (n - 1); Y = lambda v: 8 + (hi - v) / (hi - lo) * (H - 8 - B)
    line = lambda vals: " ".join(f"{X(i,len(vals)):.1f},{Y(v):.1f}" for i, v in enumerate(vals))
    ticks = []
    step = 10 if hi - lo < 120 else 25
    t = math.ceil(lo / step) * step
    while t <= hi:
        ticks.append(f'<line x1="{L}" x2="{W-8}" y1="{Y(t):.1f}" y2="{Y(t):.1f}" class="grid"/><text x="{L-6}" y="{Y(t)+3:.1f}" class="ax" text-anchor="end">{t:.0f}</text>')
        t += step
    e1, e2 = idx[-1] - 100, sp[-1] - 100
    return (f'<figure class="chart"><svg viewBox="0 0 {W} {H}" role="img" aria-label="{html.escape(th)} equal-weight index vs S&P 500, 6 months">'
            + "".join(ticks)
            + f'<line x1="{L}" x2="{W-8}" y1="{Y(100):.1f}" y2="{Y(100):.1f}" class="base"/>'
            f'<polyline points="{line(sp)}" class="l-spy"/><polyline points="{line(idx)}" class="l-th"/>'
            f'<circle cx="{X(len(idx)-1,len(idx)):.1f}" cy="{Y(idx[-1]):.1f}" r="3.5" class="dot-th"/>'
            f'<text x="{L}" y="{H-6}" class="ax">6 months ago</text><text x="{W-8}" y="{H-6}" class="ax" text-anchor="end">today</text></svg>'
            f'<figcaption><span class="key k-th"></span>Theme (equal weight) {e1:+.1f}% <span class="key k-spy"></span>S&amp;P 500 {e2:+.1f}%</figcaption></figure>')

SIG_CLASS = {"BUY-ZONE": "s-buy", "WAIT": "s-wait", "EXTENDED": "s-ext", "SPECULATIVE": "s-spec", "NO DATA": "s-wait"}

def changes_vs_last(rows):
    prev = {}
    try: prev = json.load(open(HIST))
    except Exception: pass
    now = {k: r.get("sig") for k, r in rows.items() if r["ok"]}
    ch = [(k, prev[k], v) for k, v in now.items() if k in prev and prev[k] != v]
    os.makedirs(os.path.dirname(HIST), exist_ok=True)
    json.dump(now, open(HIST, "w"), indent=1)
    return ch

def render(TH, rows, spy, changes):
    now = dt.datetime.now(dt.timezone.utc).strftime("%d %b %Y, %H:%M UTC")
    spy_p = float(spy.iloc[-1]); spy_1m = pct(spy_p, float(spy.iloc[-22])); spy_6m = pct(spy_p, float(spy.iloc[-127]))
    counts = {}
    for th, cfg in TH.items():
        for tk, *_ in cfg["names"]:
            r = rows[tk]
            if r["ok"]: k = r["sig"].split(" ")[0]; counts.setdefault(th, {}); counts[th][k] = counts[th].get(k, 0) + 1
    buyz = [r for r in rows.values() if r["ok"] and r["sig"].startswith("BUY-ZONE")]
    summary = ", ".join(f'<b>{r["tk"]}</b>' for r in sorted(buyz, key=lambda r: r["vs200"])) or "none"
    ch_html = "".join(f'<li><b>{k}</b> {a} → <b>{b}</b></li>' for k, a, b in changes) or '<li class="muted">No signal changes since the last update.</li>'
    sections = []
    for th, cfg in TH.items():
        trs = []
        pick = cfg.get("pick")
        for tk, name, what, inr in cfg["names"]:
            r = rows[tk]
            note = f'<button class="rm" type="button" data-sym="{html.escape(tk)}" title="Stop tracking {html.escape(tk)}" aria-label="Remove {html.escape(tk)}">×</button>' if pick else html.escape(inr)
            if not r["ok"]:
                trs.append(f'<tr><td class="tk"><b>{html.escape(tk)}</b><small>{html.escape(name)}</small></td><td colspan="10" class="muted">no price data yet</td><td class="inr">{note}</td></tr>'); continue
            s0 = r["sig"].split(" ")[0]
            rsi_s = "–" if r["rsi"] is None else f'{r["rsi"]:.0f}'
            pe_s = "–" if not r["fpe"] or r["fpe"] <= 0 else f'{r["fpe"]:.0f}'
            trs.append(
                f'<tr><td class="tk"><b>{html.escape(tk)}</b><small>{html.escape(name)} · {html.escape(what)}</small></td>'
                f'<td><span class="sig {SIG_CLASS.get(s0,"")}">{r["sig"]}</span></td>'
                f'<td class="num">{r["price"]:,.2f}</td><td class="num">{f(r["d1"])}</td><td class="num">{f(r["m1"])}</td>'
                f'<td class="num">{f(r["m6"])}</td><td class="num">{f(r["vs200"])}</td><td class="num">{f(r["off_high"])}</td>'
                f'<td class="num">{rsi_s}</td><td class="num">{pe_s}</td>'
                f'<td>{spark(r["spark"])}</td><td class="inr">{note}</td></tr>')
        c = counts.get(th, {})
        if pick and not cfg["names"]:
            sections.append(f'''<section class="theme" id="my"><div><h2>{PICKS}</h2><p class="blurb">{html.escape(cfg["blurb"])}</p></div>
  <p class="note muted">Nothing here yet. Search for a stock, ETF or crypto above and press <b>+</b>.</p></section>'''); continue
        chips = "".join(f'<span class="sig {SIG_CLASS.get(k,"")}">{v} {k}</span>' for k, v in sorted(c.items()))
        sections.append(f'''<section class="theme" id="{th.split()[0].lower()}">
  <div class="theme-head"><div><h2>{html.escape(th)}</h2><p class="blurb">{html.escape(cfg["blurb"])}</p><div class="chips">{chips}</div></div>{theme_chart(rows, spy, th, [t for t, *_ in cfg["names"]])}</div>
  {f'<p class="note">{html.escape(cfg["notes"])}</p>' if cfg["notes"] else ""}
  <div class="tablewrap"><table>
    <thead><tr><th>Stock</th><th>Signal</th><th class="num">Price</th><th class="num">1d</th><th class="num">1m</th><th class="num">6m</th><th class="num">vs 200DMA</th><th class="num">Off 1y high</th><th class="num">RSI</th><th class="num">Fwd P/E</th><th>6m trend</th><th>{"" if pick else "INR"}</th></tr></thead>
    <tbody>{"".join(trs)}</tbody></table></div>
</section>''')
    return TEMPLATE.format(repo=html.escape(REPO), suggest=SUGGEST_HTML, now=now, spy=f"{spy_p:,.2f}", spy1m=f(spy_1m), spy6m=f(spy_6m), summary=summary,
                           changes=ch_html, sections="\n".join(sections)) + SCRIPT.replace("__REPO__", json.dumps(REPO))

TEMPLATE = r'''<title>INR Theme Radar</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@500;700&family=Inter:wght@400;600&family=JetBrains+Mono:wght@400;600&display=swap">
<style>
/* Layout: one column of theme sections; each opens with its thesis + 6-month index vs S&P, then a scannable table. */
:root {{
  --bg:#f3f5f8; --panel:#ffffff; --fg:#141a24; --muted:#5d6878; --line:#dde3ec; --accent:#2f5bd3;
  --up:#14804a; --down:#c23a2b; --amber:#a86a00; --spec:#7a4fc9;
  --display:"Space Grotesk",system-ui,sans-serif; --body:"Inter",system-ui,sans-serif; --mono:"JetBrains Mono",ui-monospace,monospace;
}}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{
  --bg:#0e131b; --panel:#161d28; --fg:#e6ebf2; --muted:#93a0b3; --line:#263142; --accent:#7f9dff;
  --up:#3fbf7f; --down:#ff6f5e; --amber:#f0b44c; --spec:#b59cff; color-scheme:dark }} }}
:root[data-theme="dark"] {{ --bg:#0e131b; --panel:#161d28; --fg:#e6ebf2; --muted:#93a0b3; --line:#263142; --accent:#7f9dff;
  --up:#3fbf7f; --down:#ff6f5e; --amber:#f0b44c; --spec:#b59cff; color-scheme:dark }}
* {{ box-sizing:border-box }}
html, body {{ background:var(--bg); color:var(--fg) }}
body {{ font:14px/1.5 var(--body); margin:0 }}
.wrap {{ max-width:1180px; margin:0 auto; padding-block:28px 48px; padding-left:max(16px, env(safe-area-inset-left, 0px)); padding-right:max(16px, env(safe-area-inset-right, 0px)); display:grid; gap:28px }}
header {{ display:grid; gap:14px }}
h1 {{ font:700 clamp(26px,4vw,38px)/1.1 var(--display); margin:0; letter-spacing:-.01em }}
h2 {{ font:700 22px/1.2 var(--display); margin:0; text-wrap:balance }}
.eyebrow {{ font:600 11px var(--mono); letter-spacing:.12em; text-transform:uppercase; color:var(--accent) }}
.muted {{ color:var(--muted) }}
.top {{ display:flex; flex-wrap:wrap; gap:10px 24px; align-items:baseline; color:var(--muted); font-size:13px }}
.top b {{ color:var(--fg); font-family:var(--mono); font-weight:600 }}
.summary {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(260px,1fr)); gap:14px }}
.box {{ background:var(--panel); border:1px solid var(--line); border-radius:10px; padding:14px 16px; min-width:0 }}
.box h3 {{ font:600 11px var(--mono); letter-spacing:.1em; text-transform:uppercase; color:var(--muted); margin:0 0 6px }}
.box ul {{ margin:0; padding-left:18px }}
.theme {{ display:grid; gap:12px; border-top:1px solid var(--line); padding-top:22px }}
.theme-head {{ display:grid; grid-template-columns:minmax(0,1fr) minmax(0,560px); gap:18px; align-items:start }}
@media (max-width:820px) {{ .theme-head {{ grid-template-columns:minmax(0,1fr) }} }}
.blurb {{ margin:6px 0 10px; color:var(--muted); max-width:60ch }}
.note {{ margin:0; padding:10px 14px; border-left:3px solid var(--accent); background:var(--panel); border-radius:0 8px 8px 0; max-width:95ch }}
.chips {{ display:flex; flex-wrap:wrap; gap:6px }}
.chart {{ margin:0; background:var(--panel); border:1px solid var(--line); border-radius:10px; padding:10px 12px 8px; min-width:0 }}
.chart svg {{ width:100%; height:auto; display:block }}
.chart .grid {{ stroke:var(--line); stroke-width:1 }} .chart .base {{ stroke:var(--muted); stroke-dasharray:3 3; stroke-width:1 }}
.chart .ax {{ fill:var(--muted); font:10px var(--mono) }}
.l-th {{ fill:none; stroke:var(--accent); stroke-width:2.2 }} .l-spy {{ fill:none; stroke:var(--muted); stroke-width:1.4; stroke-dasharray:4 3 }}
.dot-th {{ fill:var(--accent) }}
figcaption {{ font:12px var(--mono); color:var(--muted); display:flex; flex-wrap:wrap; gap:4px 8px; align-items:center }}
.key {{ display:inline-block; width:14px; height:3px; border-radius:2px; margin-left:6px }} .k-th {{ background:var(--accent) }} .k-spy {{ background:var(--muted) }}
.tablewrap {{ overflow-x:auto; background:var(--panel); border:1px solid var(--line); border-radius:10px }}
table {{ border-collapse:collapse; width:100%; min-width:980px }}
th {{ font:600 11px var(--mono); letter-spacing:.06em; text-transform:uppercase; color:var(--muted); text-align:left; padding:10px 10px; border-bottom:1px solid var(--line); white-space:nowrap }}
td {{ padding:8px 10px; border-bottom:1px solid var(--line); vertical-align:middle }}
tr:last-child td {{ border-bottom:0 }}
.num {{ text-align:right; font-family:var(--mono); font-variant-numeric:tabular-nums; white-space:nowrap }}
.tk b {{ font-family:var(--mono); display:block }} .tk small {{ color:var(--muted); font-size:12px }}
.inr {{ font-size:12px; color:var(--muted); white-space:nowrap }}
.pos {{ color:var(--up) }} .neg {{ color:var(--down) }}
.sig {{ display:inline-block; font:600 11px var(--mono); padding:3px 8px; border-radius:999px; border:1px solid currentColor; white-space:nowrap }}
.s-buy {{ color:var(--up) }} .s-wait {{ color:var(--muted) }} .s-ext {{ color:var(--amber) }} .s-spec {{ color:var(--spec) }}
.spark {{ display:block }}
.add {{ background:var(--panel); border:1px solid var(--line); border-radius:10px; padding:14px 16px; display:grid; gap:8px }}
.add h3 {{ font:600 11px var(--mono); letter-spacing:.1em; text-transform:uppercase; color:var(--muted); margin:0 }}
.add form {{ display:flex; gap:8px; flex-wrap:wrap }}
.add input {{ flex:1 1 260px; min-width:0; font:14px var(--body); color:var(--fg); background:var(--bg); border:1px solid var(--line); border-radius:8px; padding:10px 12px }}
.add input:focus-visible, .add button:focus-visible, .rm:focus-visible {{ outline:2px solid var(--accent); outline-offset:2px }}
.add button {{ font:700 15px var(--display); color:var(--bg); background:var(--accent); border:0; border-radius:8px; padding:10px 18px; cursor:pointer; min-height:44px }}
.add .hint {{ margin:0; font-size:12px; color:var(--muted) }}
.add .msg {{ margin:0; font-size:13px }} .add .msg:empty {{ display:none }}
.rm {{ font:600 16px var(--mono); color:var(--muted); background:none; border:1px solid var(--line); border-radius:6px; width:30px; height:30px; cursor:pointer }}
.rm:hover {{ color:var(--down); border-color:var(--down) }}
footer {{ color:var(--muted); font-size:12px; border-top:1px solid var(--line); padding-top:14px; max-width:95ch }}
</style>
<div class="wrap">
<header>
  <span class="eyebrow">INR long-term account · theme watch</span>
  <h1>INR Theme Radar</h1>
  <div class="top"><span>Updated <b>{now}</b></span><span>S&amp;P 500 (SPY) <b>{spy}</b> · 1m {spy1m} · 6m {spy6m}</span></div>
</header>
<div class="summary">
  <div class="box"><h3>In the buy zone now</h3><div>{summary}</div><p class="muted" style="margin:6px 0 0;font-size:12px">Above 200DMA, profitable, not overheated. Still needs the full entry checklist.</p></div>
  <div class="box"><h3>Changed since last update</h3><ul>{changes}</ul></div>
  <div class="box"><h3>How to read the signals</h3><div style="display:flex;flex-wrap:wrap;gap:6px"><span class="sig s-buy">BUY-ZONE</span><span class="sig s-ext">EXTENDED</span><span class="sig s-spec">SPECULATIVE</span><span class="sig s-wait">WAIT</span></div><p class="muted" style="margin:6px 0 0;font-size:12px">EXTENDED = &gt;25% above 200DMA or P/E &gt;30 (don't chase). SPECULATIVE = no profits. WAIT = below 200DMA.</p></div>
</div>
<div class="add" id="add">
  <h3>Track something new</h3>
  <form id="addform" autocomplete="off">
    <input id="q" list="suggest" placeholder="Ticker or name: NVDA, VWCE.DE, bitcoin, vanguard all-world…" aria-label="Stock, ETF or crypto to track" maxlength="60">
    <datalist id="suggest">{suggest}</datalist>
    <button type="submit" aria-label="Add to my picks">+ Add</button>
  </form>
  <p class="msg" id="msg" role="status"></p>
  <p class="hint">Opens a pre-filled request on GitHub ({repo}); press <b>Create</b> there. The robot finds the symbol, adds it to <b>My picks</b> and rebuilds this page in about 2 minutes. Only requests from the repo owner are accepted.</p>
</div>
{sections}
<footer>Prices: Yahoo Finance (yfinance), daily closes; non-US tickers in local currency. Signals are mechanical research flags with the same rules as the INR watchlist, not buy orders. Real-money rules still apply: max 5% per stock, buy in thirds, no entry within 5 trading days of earnings. Not financial advice.</footer>
</div>'''

# autocomplete hints; any Yahoo Finance ticker or plain name works, these are just shortcuts
SUGGEST = [
    ("BTC-EUR", "Bitcoin (EUR)"), ("ETH-EUR", "Ethereum (EUR)"), ("SOL-EUR", "Solana (EUR)"), ("XRP-EUR", "XRP (EUR)"),
    ("BTC-USD", "Bitcoin (USD)"), ("ETH-USD", "Ethereum (USD)"),
    ("VWCE.DE", "Vanguard FTSE All-World UCITS (acc)"), ("IWDA.AS", "iShares Core MSCI World UCITS"), ("EUNL.DE", "iShares Core MSCI World UCITS (Xetra)"),
    ("SXR8.DE", "iShares Core S&P 500 UCITS"), ("CSPX.L", "iShares Core S&P 500 UCITS (London)"), ("EQQQ.DE", "Invesco Nasdaq-100 UCITS"),
    ("IS3N.DE", "iShares Core MSCI EM IMI UCITS"), ("SMH", "VanEck Semiconductor ETF"), ("VUSA.AS", "Vanguard S&P 500 UCITS"),
    ("SPY", "SPDR S&P 500 ETF"), ("QQQ", "Invesco QQQ"), ("VT", "Vanguard Total World"), ("GLD", "SPDR Gold"), ("IBIT", "iShares Bitcoin Trust"),
    ("AAPL", "Apple"), ("MSFT", "Microsoft"), ("AMZN", "Amazon"), ("GOOGL", "Alphabet"), ("META", "Meta"), ("TSLA", "Tesla"),
    ("AVGO", "Broadcom"), ("TSM", "TSMC"), ("AMD", "AMD"), ("PLTR", "Palantir"), ("SAP.DE", "SAP"), ("NOVO-B.CO", "Novo Nordisk"),
]
SUGGEST_HTML = "".join(f'<option value="{html.escape(t)}">{html.escape(n)}</option>' for t, n in SUGGEST)

# plain string (not .format) so JS braces stay single
SCRIPT = r'''<script>
(() => {
  const REPO = __REPO__;
  const issue = (title, body) => "https://github.com/" + REPO + "/issues/new?title=" + encodeURIComponent(title) + "&body=" + encodeURIComponent(body);
  const msg = document.getElementById("msg");
  document.getElementById("addform").addEventListener("submit", e => {
    e.preventDefault();
    const q = document.getElementById("q").value.trim();
    if (!q) { msg.textContent = "Type a ticker or a name first."; return; }
    window.open(issue("Add: " + q, "Requested from the INR Theme Radar dashboard. Just press Create — the robot does the rest and replies here."), "_blank", "noopener");
    msg.textContent = "GitHub opened in a new tab: press Create there. \u201c" + q + "\u201d appears under My picks in about 2 minutes (reload this page).";
  });
  document.querySelectorAll(".rm").forEach(b => b.addEventListener("click", () => {
    const s = b.dataset.sym;
    if (!confirm("Stop tracking " + s + "? This opens GitHub; press Create there.")) return;
    window.open(issue("Remove: " + s, "Requested from the INR Theme Radar dashboard."), "_blank", "noopener");
  }));
})();
</script>'''

def email(TH, rows, changes):
    u, pw, to = os.environ.get("GMAIL_USER"), os.environ.get("GMAIL_APP_PASSWORD"), os.environ.get("MAIL_TO")
    if not (u and pw and to): print("email skipped (no GMAIL_USER / GMAIL_APP_PASSWORD / MAIL_TO)"); return
    url = os.environ.get("DASHBOARD_URL", "")
    lines = [f"INR Theme Radar - {dt.date.today().isoformat()}", ""]
    lines += ["Signal changes:"] + ([f"- {k}: {a} -> {b}" for k, a, b in changes] or ["- none"]) + [""]
    for th, cfg in TH.items():
        if not cfg["names"]: continue
        lines.append(th)
        for tk, *_ in cfg["names"]:
            r = rows[tk]
            if r["ok"]: lines.append(f"  {tk:7s} {r['sig']:12s} 1d {r['d1']:+5.1f}%  1m {r['m1']:+6.1f}%  vs200 {r['vs200'] if r['vs200'] is not None else 0:+6.1f}%")
        lines.append("")
    if url: lines.append(f"Dashboard: {url}")
    lines.append("Research, not advice.")
    msg = MIMEText("\n".join(lines)); msg["Subject"] = f"INR Theme Radar - {dt.date.today().isoformat()}"; msg["From"] = u; msg["To"] = to
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s: s.login(u, pw); s.send_message(msg)
    print("email sent to", to)

def main():
    TH = themes()
    rows, spy = load(TH)
    changes = changes_vs_last(rows)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    page = render(TH, rows, spy, changes)
    # standalone file (GitHub Pages / your browser) gets a real document head; Claude artifact uses the body as-is
    open(OUT, "w").write('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"></head><body>' + page + "</body></html>")
    open(os.path.join(HERE, "docs", "artifact.html"), "w").write(page)
    print("wrote", OUT, "| changes:", changes)
    if "--email" in sys.argv: email(TH, rows, changes)

if __name__ == "__main__":
    main()
