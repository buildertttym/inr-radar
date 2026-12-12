"""
INR Theme Radar - builds the website in docs/ (index.html with all data inlined).

Every run fetches prices for everything in catalog.py plus anything added to watchlist.json,
computes the signals, and writes one page. Each visitor gets their own dashboard in their
browser: the page asks what they believe about the future, suggests ideas from the catalog,
and remembers their choices on their device (plus a personal link to move it elsewhere).

Runs anywhere Python runs; on GitHub Actions it updates for free every weekday.

Signals (research flags, not buy orders):
  BUY-ZONE    above 200DMA, fwd P/E <= 30 (profitable), RSI < 75
  EXTENDED    > 25% above 200DMA or fwd P/E > 30  -> don't chase
  SPECULATIVE above 200DMA but no profits (negative/no fwd P/E)   [stocks only]
  WAIT        below 200DMA -> wait for reclaim or scale in 1/3 at a time
ETFs, crypto, funds and indexes are judged on trend only.
Optional email (the original three themes + watchlist.json): set GMAIL_USER,
GMAIL_APP_PASSWORD, MAIL_TO and run with --email.
Not financial advice.
"""
import os, sys, math, json, datetime as dt, smtplib
from email.mime.text import MIMEText
import pandas as pd, yfinance as yf

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from catalog import CATALOG, ORIGINAL
DOCS = os.path.join(HERE, "docs")
OUT = os.path.join(DOCS, "index.html")
HIST = os.path.join(DOCS, "signals_history.json")
APP = os.path.join(HERE, "web", "app.html")
WATCHLIST = os.path.join(HERE, "watchlist.json")
REPO = os.environ.get("GITHUB_REPOSITORY", "buildertttym/inr-radar")
BENCH = "SPY"
KIND_MAP = {"Stock": "S", "Crypto": "C", "Fund": "U", "Index": "U"}

def picks():
    try: return json.load(open(WATCHLIST)).get("picks", [])
    except Exception: return []

def universe():
    """symbol -> metadata, from the catalog first, then watchlist.json additions."""
    u = {}
    for key, th in CATALOG.items():
        for tk, name, what, kind, risk, note in th["items"]:
            u.setdefault(tk, dict(name=name, what=what, kind=kind, risk=risk, note=note, themes=[]))["themes"].append(key)
    for p in picks():
        sym = p["symbol"]
        if sym in u: continue
        k = p.get("kind") or "Stock"
        kind = ("U" if "." in sym else "E") if k == "ETF" else KIND_MAP.get(k, "S")
        u[sym] = dict(name=p.get("name") or sym, what=k, kind=kind, risk=3 if kind == "C" else (1 if kind in "UE" else 2), note="", themes=[])
    return u

def rsi(s, n=14):
    d = s.diff(); up = d.clip(lower=0).rolling(n).mean(); dn = (-d.clip(upper=0)).rolling(n).mean()
    v = 100 - 100 / (1 + up / dn); return float(v.iloc[-1]) if len(v.dropna()) else None

def pct(a, b): return (a / b - 1) * 100 if b else None

def signal(vs200, fpe, r, trend_only=False):
    if vs200 is None: return "NO DATA"
    if vs200 < 0: return "WAIT"
    if vs200 > 25 or (fpe and fpe > 30): return "EXTENDED"
    if not trend_only and (not fpe or fpe <= 0): return "SPECULATIVE"
    return "BUY-ZONE" + (" (RSI hot)" if r and r >= 75 else "")

def rnd(v, d=2):
    if v is None or (isinstance(v, float) and (math.isnan(v) or math.isinf(v))): return None
    return round(float(v), d)

def load(U):
    px = yf.download(list(U) + [BENCH], period="2y", auto_adjust=True, progress=False, threads=True)["Close"]
    assets = {}
    for tk, m in U.items():
        a = dict(m); a["ok"] = False
        s = px[tk].dropna() if tk in px else pd.Series(dtype=float)
        if len(s) >= 60:
            p = float(s.iloc[-1]); fpe = None
            if m["kind"] == "S":
                try: fpe = (yf.Ticker(tk).info or {}).get("forwardPE")
                except Exception: pass
            g = lambda n: pct(p, float(s.iloc[-n - 1])) if len(s) > n else None
            vs200 = pct(p, float(s.iloc[-200:].mean())) if len(s) >= 200 else None
            r = rsi(s)
            sp = [float(x) for x in s.iloc[-126:]]
            a.update(ok=True, price=rnd(p, 4), date=s.index[-1].date().isoformat(),
                     d1=rnd(g(1)), w1=rnd(g(5)), m1=rnd(g(21)), m6=rnd(g(126)), vs200=rnd(vs200),
                     off_high=rnd(pct(p, float(s.iloc[-252:].max()))), rsi=rnd(r, 1), fpe=rnd(fpe, 1),
                     sig=signal(vs200, fpe, r, trend_only=m["kind"] != "S"),
                     spark=[rnd(x / sp[0] * 100, 2) for x in sp])
        assets[tk] = a
    spy = px[BENCH].dropna()
    return assets, spy

def changes_vs_last(assets):
    prev = {}
    try: prev = json.load(open(HIST))
    except Exception: pass
    now = {k: a["sig"] for k, a in assets.items() if a["ok"]}
    ch = [[k, prev[k], v] for k, v in now.items() if k in prev and prev[k] != v]
    os.makedirs(DOCS, exist_ok=True)
    json.dump(now, open(HIST, "w"), indent=1)
    return ch

def build_page(assets, spy, changes):
    spy_p = float(spy.iloc[-1]); sp = spy.iloc[-126:]
    data = {
        "updated": dt.datetime.now(dt.timezone.utc).strftime("%d %b %Y, %H:%M UTC"),
        "repo": REPO,
        "spy": {"price": rnd(spy_p), "m1": rnd(pct(spy_p, float(spy.iloc[-22]))), "m6": rnd(pct(spy_p, float(spy.iloc[-127]))),
                "spark": [rnd(float(x) / float(sp.iloc[0]) * 100, 2) for x in sp]},
        "themes": {k: {"title": t["title"], "belief": t["belief"], "blurb": t["blurb"], "notes": t.get("notes", ""),
                       "keywords": t.get("keywords", []), "items": [i[0] for i in t["items"]]} for k, t in CATALOG.items()},
        "original": ORIGINAL,
        "original_picks": [p["symbol"] for p in picks()],
        "aliases": {p["query"].lower(): p["symbol"] for p in picks() if p.get("query")},
        "assets": assets,
        "changes": changes,
    }
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return open(APP, encoding="utf-8").read().replace("__DATA__", blob)

def email(assets, changes):
    u, pw, to = os.environ.get("GMAIL_USER"), os.environ.get("GMAIL_APP_PASSWORD"), os.environ.get("MAIL_TO")
    if not (u and pw and to): print("email skipped (no GMAIL_USER / GMAIL_APP_PASSWORD / MAIL_TO)"); return
    url = os.environ.get("DASHBOARD_URL", "")
    groups = [(CATALOG[k]["title"], [i[0] for i in CATALOG[k]["items"]]) for k in ORIGINAL]
    groups.append(("My picks", [p["symbol"] for p in picks()]))
    mine = {t for _, ts in groups for t in ts}
    lines = [f"INR Theme Radar - {dt.date.today().isoformat()}", ""]
    lines += ["Signal changes:"] + ([f"- {k}: {a} -> {b}" for k, a, b in changes if k in mine] or ["- none"]) + [""]
    for title, tks in groups:
        if not tks: continue
        lines.append(title)
        for tk in tks:
            a = assets.get(tk, {})
            if a.get("ok"): lines.append(f"  {tk:9s} {a['sig']:12s} 1d {a['d1'] or 0:+5.1f}%  1m {a['m1'] or 0:+6.1f}%  vs200 {a['vs200'] or 0:+6.1f}%")
        lines.append("")
    if url: lines.append(f"Dashboard: {url}")
    lines.append("Research, not advice.")
    msg = MIMEText("\n".join(lines)); msg["Subject"] = f"INR Theme Radar - {dt.date.today().isoformat()}"; msg["From"] = u; msg["To"] = to
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s: s.login(u, pw); s.send_message(msg)
    print("email sent to", to)

def main():
    U = universe()
    assets, spy = load(U)
    changes = changes_vs_last(assets)
    os.makedirs(DOCS, exist_ok=True)
    open(OUT, "w", encoding="utf-8").write(build_page(assets, spy, changes))
    print("wrote", OUT, "|", sum(a["ok"] for a in assets.values()), "of", len(assets), "assets | changes:", changes)
    if "--email" in sys.argv: email(assets, changes)

if __name__ == "__main__":
    main()
