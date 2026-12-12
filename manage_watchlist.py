"""
Add or remove extra symbols on the radar (beyond catalog.py) in watchlist.json.
The original owner's email also reports these as "My picks".

Used by .github/workflows/watchlist.yml when you press "+" or "×" on the dashboard
(that opens a GitHub issue titled "Add: <query>" or "Remove: <ticker>").
You can also run it by hand:   python manage_watchlist.py "Add: bitcoin"

<query> can be a Yahoo ticker (NVDA, VWCE.DE, BTC-USD) or a plain name ("vanguard all-world").
Writes a short result message to $RESULT_FILE (or prints it) for the issue comment.
"""
import os, re, sys, json
import yfinance as yf

HERE = os.path.dirname(os.path.abspath(__file__))
WL = os.path.join(HERE, "watchlist.json")
OK_TYPES = {"EQUITY": "Stock", "ETF": "ETF", "CRYPTOCURRENCY": "Crypto", "MUTUALFUND": "Fund", "INDEX": "Index"}
TICKER_RE = re.compile(r"^[A-Za-z0-9.\-=^]{1,20}$")

def load():
    try: return json.load(open(WL))
    except Exception: return {"picks": []}

def save(wl):
    json.dump(wl, open(WL, "w"), indent=2); open(WL, "a").write("\n")

def has_prices(sym):
    try: return len(yf.Ticker(sym).history(period="1mo")) > 0
    except Exception: return False

def resolve(query):
    """Return (symbol, name, kind) or None. Exact ticker first, then Yahoo search."""
    q = query.strip()
    quotes = []
    try: quotes = yf.Search(q, max_results=8).quotes or []
    except Exception: pass
    usable = [x for x in quotes if x.get("quoteType") in OK_TYPES and x.get("symbol")]
    if TICKER_RE.match(q):
        sym = q.upper()
        hit = next((x for x in usable if x["symbol"].upper() == sym), None)
        if hit or has_prices(sym):
            name = (hit or {}).get("shortname") or (hit or {}).get("longname")
            kind = OK_TYPES.get((hit or {}).get("quoteType"), "")
            if not name or not kind:
                try:
                    info = yf.Ticker(sym).info or {}
                    name = name or info.get("shortName") or info.get("longName")
                    kind = kind or OK_TYPES.get(info.get("quoteType"), "Stock")
                except Exception: pass
            return sym, name or sym, kind or "Stock"
    for x in usable:
        if has_prices(x["symbol"]):
            return x["symbol"].upper(), x.get("shortname") or x.get("longname") or x["symbol"], OK_TYPES[x["quoteType"]]
    return None

def run(title):
    m = re.match(r"^\s*(add|remove)\s*:\s*(.+?)\s*$", title or "", re.I)
    if not m: return False, "Title must look like `Add: <ticker or name>` or `Remove: <ticker>`."
    action, arg = m.group(1).lower(), m.group(2)[:80]
    wl = load(); picks = wl.setdefault("picks", [])
    if action == "remove":
        sym = arg.upper()
        if not any(p["symbol"] == sym for p in picks): return False, f"`{sym}` is not in your picks, nothing removed."
        wl["picks"] = [p for p in picks if p["symbol"] != sym]; save(wl)
        return True, f"Removed **{sym}** from your picks. The dashboard refreshes in about 2 minutes."
    found = resolve(arg)
    if not found: return False, f"Couldn't find anything with price data for `{arg}`. Try the exact Yahoo Finance ticker (e.g. `VWCE.DE`, `BTC-EUR`, `NVDA`)."
    sym, name, kind = found
    if any(p["symbol"] == sym for p in picks): return False, f"**{sym}** ({name}) is already on the radar. On the dashboard, search for it and press **+**."
    picks.append({"symbol": sym, "name": name, "kind": kind, "query": arg}); save(wl)
    return True, f"Added **{sym}** — {name} ({kind}). In about 2 minutes it's on the radar: anyone who asked for it sees it under *My picks*, and everyone else can find it in the search box. It's in every daily update (and the owner's email) from now on."

if __name__ == "__main__":
    title = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("ISSUE_TITLE", "")
    changed, msg = run(title)
    out = os.environ.get("RESULT_FILE")
    if out: open(out, "w").write(msg)
    print(msg)
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out: open(gh_out, "a").write(f"changed={'true' if changed else 'false'}\n")
