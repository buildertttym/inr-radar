"""
INR Theme Radar - builds the website in docs/.

  python dashboard.py                full build: prices, signals, fundamentals, news, deep dives
  python dashboard.py --email        same, and send the owner's daily email (if secrets are set)
  python dashboard.py --quick        price refresh only (every 15 min in market hours); reuses the
                                     fundamentals/news from the live site, so it takes ~30 seconds

Outputs: docs/index.html (page with today's data inlined), docs/data.json (same data, the open
page re-reads it every few minutes), docs/detail.json (deep-dive data for every symbol).

Every visitor builds their own radar in the browser (onboarding in web/app.html); their choices
stay on their device. Signals are research flags, not buy orders:
  BUY-ZONE    above 200DMA, fwd P/E <= 30 (profitable), RSI < 75
  EXTENDED    > 25% above 200DMA or fwd P/E > 30  -> don't chase
  SPECULATIVE above 200DMA but no profits (negative/no fwd P/E)   [stocks only]
  WAIT        below 200DMA -> wait for reclaim or scale in 1/3 at a time
ETFs, crypto, funds and indexes are judged on trend only. Not financial advice.
"""
import os, sys, re, math, json, html, smtplib, datetime as dt
from concurrent.futures import ThreadPoolExecutor
from email.mime.text import MIMEText
import pandas as pd, requests, yfinance as yf

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from catalog import CATALOG, ORIGINAL
DOCS = os.path.join(HERE, "docs")
OUT = os.path.join(DOCS, "index.html")
HIST = os.path.join(DOCS, "signals_history.json")
APP = os.path.join(HERE, "web", "app.html")
WATCHLIST = os.path.join(HERE, "watchlist.json")
REPO = os.environ.get("GITHUB_REPOSITORY", "buildertttym/inr-radar")
OWNER, NAME = REPO.split("/")
SITE = os.environ.get("DASHBOARD_URL") or f"https://{OWNER.lower()}.github.io/{NAME}/"
BENCH = "SPY"
KIND_MAP = {"Stock": "S", "Crypto": "C", "Fund": "U", "Index": "U"}
NOW = dt.datetime.now(dt.timezone.utc)

# ---------- universe ----------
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

# ---------- maths ----------
def rnd(v, d=2):
    if v is None: return None
    try: v = float(v)
    except Exception: return None
    return None if math.isnan(v) or math.isinf(v) else round(v, d)

def sig4(v):
    """4 significant digits, enough for charts and much smaller JSON."""
    if v is None or v == 0: return v
    return float(f"{v:.4g}")

def pct(a, b): return (a / b - 1) * 100 if b else None

def rsi_series(s, n=14):
    d = s.diff(); up = d.clip(lower=0).rolling(n).mean(); dn = (-d.clip(upper=0)).rolling(n).mean()
    return 100 - 100 / (1 + up / dn)

def last(x):
    x = x.dropna(); return float(x.iloc[-1]) if len(x) else None

def signal(vs200, fpe, r, trend_only=False):
    if vs200 is None: return "NO DATA"
    if vs200 < 0: return "WAIT"
    if vs200 > 25 or (fpe and fpe > 30): return "EXTENDED"
    if not trend_only and (not fpe or fpe <= 0): return "SPECULATIVE"
    return "BUY-ZONE" + (" (RSI hot)" if r and r >= 75 else "")

# ---------- fundamentals, news, fund holdings (full mode) ----------
INFO_KEYS = ["sector", "industry", "country", "website", "fullTimeEmployees", "marketCap", "currency", "exchange", "quoteType",
             "trailingPE", "forwardPE", "priceToBook", "trailingPegRatio", "revenueGrowth", "earningsGrowth", "grossMargins",
             "operatingMargins", "profitMargins", "returnOnEquity", "debtToEquity", "freeCashflow", "totalRevenue", "totalCash",
             "totalDebt", "dividendRate", "beta", "recommendationKey", "recommendationMean", "numberOfAnalystOpinions",
             "targetMeanPrice", "targetHighPrice", "targetLowPrice", "shortPercentOfFloat", "earningsTimestamp",
             "totalAssets", "netExpenseRatio", "fundFamily", "category", "circulatingSupply", "volume24Hr"]

def clean_text(s, n):
    s = re.sub(r"<[^>]+>", " ", html.unescape(s or "")); s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0] + "…"

def fetch_extra(tk, kind):
    out = {"info": {}, "news": [], "holdings": []}
    t = yf.Ticker(tk)
    try:
        i = t.info or {}
        out["info"] = {k: i.get(k) for k in INFO_KEYS if i.get(k) not in (None, "", "Infinity")}
        out["info"]["summary"] = clean_text(i.get("longBusinessSummary") or i.get("description"), 900)
    except Exception as e: print("info failed", tk, e)
    try:
        for n in (t.news or [])[:12]:
            c = n.get("content", n)
            title = c.get("title")
            url = ((c.get("canonicalUrl") or {}).get("url") or (c.get("clickThroughUrl") or {}).get("url") or c.get("link"))
            if not title or not url: continue
            when = c.get("pubDate") or c.get("displayTime")
            if not when and c.get("providerPublishTime"): when = dt.datetime.fromtimestamp(c["providerPublishTime"], dt.timezone.utc).isoformat()
            out["news"].append({"t": clean_text(title, 200), "p": ((c.get("provider") or {}).get("displayName") or c.get("publisher") or ""),
                                "u": url, "d": when, "s": clean_text(c.get("summary") or c.get("description"), 260)})
            if len(out["news"]) >= 8: break
    except Exception as e: print("news failed", tk, e)
    if kind in "UE":
        try:
            h = t.funds_data.top_holdings
            out["holdings"] = [[str(r.get("Name") or idx), rnd(r.get("Holding Percent", 0) * 100, 2)] for idx, r in h.head(10).iterrows()]
        except Exception: pass
    return tk, out

# ---------- deep dive: technicals + the good and the bad ----------
def technicals(s, kind, spy):
    d = 365 if kind == "C" else 252  # trading days per year
    p = float(s.iloc[-1])
    sma = lambda n: last(s.rolling(n).mean()) if len(s) >= n else None
    ema12, ema26 = s.ewm(span=12).mean(), s.ewm(span=26).mean(); macd = ema12 - ema26; sigl = macd.ewm(span=9).mean()
    r = s.pct_change().dropna()
    y = s.iloc[-d:]
    dd = (y / y.cummax() - 1).min() * 100
    s50, s200 = s.rolling(50).mean(), s.rolling(200).mean()
    cross = None
    diff = (s50 - s200).dropna().iloc[-d:]
    if len(diff) > 1:
        pos = diff > 0; flip = pos.ne(pos.shift()).iloc[1:]; idx = flip[flip].index
        if len(idx): cross = {"type": "golden" if pos[idx[-1]] else "death", "date": idx[-1].date().isoformat()}
    look = {"w1": 7 if kind == "C" else 5, "m1": 30 if kind == "C" else 21, "m3": 91 if kind == "C" else 63,
            "m6": 182 if kind == "C" else 126, "y1": d}
    ret = {k: rnd(pct(p, float(s.iloc[-n - 1]))) if len(s) > n else None for k, n in look.items()}
    ys = s[s.index.year == s.index[-1].year]
    ret["ytd"] = rnd(pct(p, float(ys.iloc[0]))) if len(ys) > 1 else None
    spy6 = pct(float(spy.iloc[-1]), float(spy.iloc[-127])) if len(spy) > 127 else None
    w = s.iloc[-60:]
    return {"price": rnd(p, 4), "sma20": rnd(sma(20), 4), "sma50": rnd(sma(50), 4), "sma200": rnd(sma(200), 4),
            "rsi": rnd(last(rsi_series(s)), 1), "macd": rnd(last(macd), 4), "macd_signal": rnd(last(sigl), 4),
            "macd_hist": rnd(last(macd - sigl), 4), "vol": rnd(r.iloc[-30:].std() * math.sqrt(d) * 100, 1),
            "max_dd": rnd(dd, 1), "high52": rnd(float(y.max()), 4), "low52": rnd(float(y.min()), 4),
            "support": rnd(float(w.min()), 4), "resistance": rnd(float(w.max()), 4), "cross": cross, "ret": ret,
            "rel_spy6": rnd(ret["m6"] - spy6) if ret["m6"] is not None and spy6 is not None else None}

def money(v, ccy=""):
    if v is None: return "–"
    a = abs(v); sfx = ""
    for lim, s_ in ((1e12, "T"), (1e9, "B"), (1e6, "M")):
        if a >= lim: v, sfx = v / lim, s_; break
    return f"{v:,.1f}{sfx} {ccy}".strip()

def good_bad(a, t, info, holdings):
    """Plain-language checklist. Every line is a rule on real numbers, nothing is invented."""
    g, b = [], []
    kind, p = a["kind"], t["price"]
    # trend & momentum (everything)
    if t["sma200"]:
        v = pct(p, t["sma200"])
        if v >= 0 and t["sma50"] and t["sma50"] > t["sma200"]: g.append(f"Uptrend: {v:+.0f}% above its 200-day average, and the 50-day is above the 200-day.")
        elif v >= 0: g.append(f"Above its 200-day average ({v:+.0f}%), but the shorter trend is still catching up.")
        else: b.append(f"Downtrend: {-v:.0f}% below its 200-day average.")
        if v > 25: b.append(f"Stretched: {v:.0f}% above the 200-day average; pullbacks are common from here.")
    if t["cross"]:
        c = t["cross"]
        (g if c["type"] == "golden" else b).append(f"{'Golden' if c['type'] == 'golden' else 'Death'} cross on {c['date']} (50-day crossed {'above' if c['type'] == 'golden' else 'below'} the 200-day).")
    if t["rsi"] is not None:
        if t["rsi"] >= 70: b.append(f"Overbought short-term (RSI {t['rsi']:.0f}); buying after a sharp run often means waiting through a dip.")
        elif t["rsi"] <= 30: g.append(f"Oversold short-term (RSI {t['rsi']:.0f}); such dips often bounce, but not always.")
    if t["macd_hist"] is not None:
        (g if t["macd_hist"] > 0 else b).append(f"Momentum (MACD) is {'rising' if t['macd_hist'] > 0 else 'falling'}.")
    if t["rel_spy6"] is not None:
        if t["rel_spy6"] >= 10: g.append(f"Beat the S&P 500 by {t['rel_spy6']:.0f} points over 6 months.")
        elif t["rel_spy6"] <= -10: b.append(f"Lagged the S&P 500 by {-t['rel_spy6']:.0f} points over 6 months.")
    if t["max_dd"] is not None and t["max_dd"] <= -40: b.append(f"Fell as much as {-t['max_dd']:.0f}% from a peak in the past year.")
    if t["vol"] is not None:
        if t["vol"] >= 60: b.append(f"Very volatile: swings of about {t['vol']:.0f}% a year are normal for it.")
        elif t["vol"] <= 18 and kind != "C": g.append(f"Calm: volatility around {t['vol']:.0f}% a year.")
    # company fundamentals
    if kind == "S":
        rg, eg, pm = info.get("revenueGrowth"), info.get("earningsGrowth"), info.get("profitMargins")
        if rg is not None:
            if rg >= .15: g.append(f"Sales growing fast: {rg*100:+.0f}% year on year.")
            elif rg < 0: b.append(f"Sales shrinking: {rg*100:+.0f}% year on year.")
        if eg is not None:
            if eg >= .15: g.append(f"Profits growing: {eg*100:+.0f}% year on year.")
            elif eg <= -.10: b.append(f"Profits falling: {eg*100:+.0f}% year on year.")
        if pm is not None:
            if pm >= .20: g.append(f"Very profitable: keeps {pm*100:.0f} cents of profit from every 1 of sales.")
            elif pm < 0: b.append("Loses money at the moment.")
        roe = info.get("returnOnEquity")
        if roe is not None and roe >= .20: g.append(f"High return on shareholders' money ({roe*100:.0f}% ROE).")
        fpe = info.get("forwardPE")
        if fpe is None or fpe <= 0: b.append("No expected profits yet, so the price rests on hopes for the future.")
        elif fpe <= 15: g.append(f"Cheap versus expected profits (forward P/E {fpe:.0f}).")
        elif fpe >= 40: b.append(f"Expensive versus expected profits (forward P/E {fpe:.0f}).")
        de = info.get("debtToEquity")
        if de is not None:
            if de >= 150: b.append(f"Carries a lot of debt (debt is {de/100:.1f}× equity).")
            elif de <= 40: g.append("Little debt.")
        fcf = info.get("freeCashflow")
        if fcf is not None:
            (g if fcf > 0 else b).append(f"{'Generates' if fcf > 0 else 'Burns'} cash: free cash flow {money(fcf, info.get('currency', ''))} a year.")
        dr = info.get("dividendRate")
        if dr and p and dr / p >= .02: g.append(f"Pays a dividend of about {dr/p*100:.1f}% a year.")
        n, rm, tg = info.get("numberOfAnalystOpinions"), info.get("recommendationMean"), info.get("targetMeanPrice")
        if n and n >= 5 and tg and p:
            up = pct(tg, p)
            if up >= 10: g.append(f"{n} analysts' average target is {up:+.0f}% above today's price.")
            elif up <= -5: b.append(f"{n} analysts' average target is {up:+.0f}% below today's price.")
        if n and n >= 5 and rm:
            if rm <= 2: g.append(f"Analysts mostly say buy (average rating {rm:.1f} on a 1–5 scale, 1 = strong buy).")
            elif rm >= 3: b.append(f"Analysts are lukewarm (average rating {rm:.1f} on a 1–5 scale).")
        sf = info.get("shortPercentOfFloat")
        if sf and sf >= .10: b.append(f"{sf*100:.0f}% of shares are sold short: many professionals bet on a fall.")
        beta = info.get("beta")
        if beta and beta >= 1.8: b.append(f"Moves about {beta:.1f}× as much as the market.")
        et = info.get("earningsTimestamp")
        if et:
            ed = dt.datetime.fromtimestamp(et, dt.timezone.utc)
            days = (ed - NOW).days
            if 0 <= days <= 14: b.append(f"Reports results on {ed.date().isoformat()} (in {days} days); prices can jump either way. INR rule: no new entry within 5 trading days.")
    # funds
    if kind in "UE":
        ta, er = info.get("totalAssets"), info.get("netExpenseRatio")
        if ta:
            if ta >= 1e9: g.append(f"Large, liquid fund ({money(ta)} invested).")
            elif ta < 1e8: b.append(f"Small fund ({money(ta)}); small funds are more often closed or merged.")
        if er is not None:
            if er <= .3: g.append(f"Cheap to hold: {er:.2f}% a year in fees.")
            elif er >= .6: b.append(f"Pricey to hold: {er:.2f}% a year in fees.")
        if holdings:
            top = sum(h[1] or 0 for h in holdings)
            if top >= 50: b.append(f"Concentrated: the top {len(holdings)} holdings are {top:.0f}% of the fund.")
            elif top <= 25: g.append(f"Well spread: the top {len(holdings)} holdings are only {top:.0f}% of the fund.")
        if kind == "E": b.append("US-listed fund: EU retail investors usually can't buy it (no KID). Look for a UCITS version.")
        else: g.append("European (UCITS) listing: buyable from the EU.")
    if kind == "C":
        b.append("No company, profits or cash flow behind it: the price is set only by supply and demand.")
    return g, b

def load(U, extras):
    px = yf.download(list(U) + [BENCH], period="2y", auto_adjust=True, progress=False, threads=True)["Close"]
    spy = px[BENCH].dropna()
    assets, details = {}, {}
    for tk, m in U.items():
        a = dict(m); a["ok"] = False
        s = px[tk].dropna() if tk in px else pd.Series(dtype=float)
        ex = extras.get(tk) or {"info": {}, "news": [], "holdings": []}
        info = ex["info"]
        if len(s) >= 60:
            p = float(s.iloc[-1]); fpe = info.get("forwardPE") if m["kind"] == "S" else None
            g = lambda n: pct(p, float(s.iloc[-n - 1])) if len(s) > n else None
            vs200 = pct(p, float(s.iloc[-200:].mean())) if len(s) >= 200 else None
            r = last(rsi_series(s))
            sp = [float(x) for x in s.iloc[-126:]]
            a.update(ok=True, price=rnd(p, 4), date=s.index[-1].date().isoformat(), ccy=info.get("currency"),
                     d1=rnd(g(1)), w1=rnd(g(5)), m1=rnd(g(21)), m6=rnd(g(126)), vs200=rnd(vs200),
                     off_high=rnd(pct(p, float(s.iloc[-252:].max()))), rsi=rnd(r, 1), fpe=rnd(fpe, 1),
                     sig=signal(vs200, fpe, r, trend_only=m["kind"] != "S"),
                     spark=[rnd(x / sp[0] * 100, 2) for x in sp])
            t = technicals(s, m["kind"], spy)
            good, bad = good_bad(a, t, info, ex["holdings"])
            tail = s.iloc[-450:]
            details[tk] = {"asof": NOW.strftime("%d %b %Y, %H:%M UTC"), "info": info, "news": ex["news"], "holdings": ex["holdings"],
                           "tech": t, "good": good, "bad": bad, "d0": tail.index[0].date().isoformat(),
                           "closes": [sig4(float(x)) for x in tail]}
        assets[tk] = a
    return assets, details, spy

# ---------- history / page ----------
def changes_vs_last(assets, write):
    prev = {}
    try: prev = json.load(open(HIST))
    except Exception: pass
    now = {k: a["sig"] for k, a in assets.items() if a["ok"]}
    ch = [[k, prev[k], v] for k, v in now.items() if k in prev and prev[k] != v]
    if write:
        os.makedirs(DOCS, exist_ok=True); json.dump(now, open(HIST, "w"), indent=1)
    return ch

def page_data(assets, spy, changes, mode):
    spy_p = float(spy.iloc[-1]); sp = spy.iloc[-126:]
    return {
        "updated": NOW.strftime("%d %b %Y, %H:%M UTC"), "updated_ts": int(NOW.timestamp()), "mode": mode,
        "repo": REPO,
        "spy": {"price": rnd(spy_p), "d1": rnd(pct(spy_p, float(spy.iloc[-2]))), "m1": rnd(pct(spy_p, float(spy.iloc[-22]))), "m6": rnd(pct(spy_p, float(spy.iloc[-127]))),
                "spark": [rnd(float(x) / float(sp.iloc[0]) * 100, 2) for x in sp]},
        "themes": {k: {"title": t["title"], "belief": t["belief"], "blurb": t["blurb"], "notes": t.get("notes", ""),
                       "keywords": t.get("keywords", []), "items": [i[0] for i in t["items"]]} for k, t in CATALOG.items()},
        "original": ORIGINAL,
        "original_picks": [p["symbol"] for p in picks()],
        "aliases": {p["query"].lower(): p["symbol"] for p in picks() if p.get("query")},
        "assets": assets,
        "changes": changes,
    }

def dumps(o): return json.dumps(o, ensure_ascii=False, separators=(",", ":"))

def email(assets, changes):
    u, pw, to = os.environ.get("GMAIL_USER"), os.environ.get("GMAIL_APP_PASSWORD"), os.environ.get("MAIL_TO")
    if not (u and pw and to): print("email skipped (no GMAIL_USER / GMAIL_APP_PASSWORD / MAIL_TO)"); return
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
    lines += [f"Dashboard: {SITE}", "Research, not advice."]
    msg = MIMEText("\n".join(lines)); msg["Subject"] = f"INR Theme Radar - {dt.date.today().isoformat()}"; msg["From"] = u; msg["To"] = to
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s: s.login(u, pw); s.send_message(msg)
    print("email sent to", to)

def previous_extras():
    """Quick mode: reuse fundamentals/news/holdings from the live site instead of re-fetching them."""
    try:
        r = requests.get(SITE.rstrip("/") + "/detail.json", params={"t": int(NOW.timestamp())}, timeout=30); r.raise_for_status()
        prev = r.json()
        return {k: {"info": v.get("info", {}), "news": v.get("news", []), "holdings": v.get("holdings", [])} for k, v in prev.items()}
    except Exception as e:
        print("could not reuse the live deep-dive data:", e); return None

def main():
    quick = "--quick" in sys.argv
    U = universe()
    extras = previous_extras() if quick else None
    if extras is None:
        if quick: print("falling back to a full build")
        quick, extras = False, {}
    missing = [tk for tk in U if tk not in extras]  # quick mode: only symbols new since the last full build
    if missing:
        with ThreadPoolExecutor(max_workers=6) as ex:
            extras.update(ex.map(lambda tk: fetch_extra(tk, U[tk]["kind"]), missing))
    assets, details, spy = load(U, extras)
    changes = changes_vs_last(assets, write=not quick)
    data = page_data(assets, spy, changes, "quick" if quick else "full")
    os.makedirs(DOCS, exist_ok=True)
    blob = dumps(data)
    open(os.path.join(DOCS, "data.json"), "w", encoding="utf-8").write(blob)
    open(os.path.join(DOCS, "detail.json"), "w", encoding="utf-8").write(dumps(details))
    open(OUT, "w", encoding="utf-8").write(open(APP, encoding="utf-8").read().replace("__DATA__", blob.replace("</", "<\\/")))
    print("wrote docs/ |", "quick" if quick else "full", "|", sum(a["ok"] for a in assets.values()), "of", len(assets), "assets |",
          sum(bool(d["news"]) for d in details.values()), "with news | changes:", changes)
    if "--email" in sys.argv and not quick: email(assets, changes)

if __name__ == "__main__":
    main()
