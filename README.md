# INR Theme Radar: self-updating dashboard

This page rebuilds itself every weekday after the US market closes, on GitHub's free servers. It doesn't need Claude, a paid plan, or your computer being on.

**Themes:** 16 beliefs about the future (AI, defence, healthcare, gold, crypto…), including the original three: AI power & bottlenecks, cybersecurity, quantum & post-quantum. Everyone who opens the link builds their own radar.
**Signals:** same rules as the INR watchlist (BUY-ZONE, EXTENDED, SPECULATIVE, WAIT). These are research flags, not buy orders.

## One-time setup (~10 minutes)

1. Create a free account at github.com if you don't have one.
2. Click **New repository**. Name it `inr-radar`, set it to **Public** (Pages is free only on public repos), and click **Create**.
3. On the new repo page, click **uploading an existing file**. Drag in everything from this folder, including the hidden `.github` folder. If your file browser hides it, upload `dashboard.py`, `requirements.txt` and `README.md` first. Then click **Add file → Create new file**, type `.github/workflows/update.yml` as the name, and paste in the contents of `update.yml`.
4. Go to **Settings → Pages**. Under *Build and deployment → Source*, choose **GitHub Actions**.
5. Go to **Actions**. If asked, click **I understand, enable workflows**. Then open **Update INR Theme Radar**, click **Run workflow**, and wait about 2 minutes.
6. Your dashboard is now live at `https://<your-username>.github.io/inr-radar/`. Bookmark it or add it to your phone's home screen.

## Optional: daily email without Claude

1. Turn on 2-step verification for your Google account. Then go to <https://myaccount.google.com/apppasswords>, create an app password named "INR radar", and copy the 16 letters.
2. In the repo, go to **Settings → Secrets and variables → Actions → New repository secret** and add three secrets:
   - `GMAIL_USER`: your Gmail address
   - `GMAIL_APP_PASSWORD`: the 16-letter app password
   - `MAIL_TO`: where the email should go (for example, the same address)
3. Next weekday you'll get a short email with every signal and a link to the dashboard.

## How fresh are the prices?

- **Stocks and funds:** rebuilt about every 15 minutes, 07:00-22:00 UTC on weekdays (European and US market hours), and every 2 hours at weekends. An open page re-reads the new prices every 3 minutes without reloading. Yahoo's data for some exchanges is itself ~15 minutes delayed, and GitHub sometimes starts scheduled runs a few minutes late. It isn't tick-by-tick: free tick-by-tick stock data needs a paid data feed.
- **Crypto:** live. The page asks Binance directly every 20 seconds.
- **Full refresh** (fundamentals, analysts, news, deep dives): 06:30, 13:30 and 22:30 UTC on weekdays. **Actions → Update INR Theme Radar → Run workflow** forces one (choose *quick* for prices only).

## Deep dives

Tap any name (in My picks, a theme, the search results or the buy-zone box) to open its deep dive: a "good vs bad" checklist built from real numbers with fixed rules, a price chart with 50- and 200-day averages, technicals (RSI, MACD, trend crosses, support/resistance, volatility, drawdown, returns), business and valuation numbers, analyst ratings and targets, fund facts and top holdings, and the latest headlines. Deep-dive links can be shared: `…/inr-radar/#a=NVDA`.

## Sharing it: everyone gets their own radar

Send the link to anyone (use **Share with someone** on the page). The first time they open it, a short onboarding asks:

1. their first name,
2. what they think the world looks like in 10 years, in their own words. The page reads it with clear rules: beliefs ("Europe will re-arm"), doubts ("I don't believe in AI", "crypto is a scam"), companies they like or dislike, and hints about risk, funds vs stocks and where they live. It pre-fills the next steps and shows exactly which words it used,
3. which beliefs about the future they share (AI, defence, healthcare, gold, crypto, clean energy, nuclear, robots, space, emerging markets, water, chips, cybersecurity, quantum, or "just the whole market"),
4. how much risk they can stomach, funds vs single companies, and whether they invest from Europe (then only UCITS funds they can actually buy are suggested).

They then see ideas scored for them personally: risk fit, funds vs stocks, ideas that fit several of their beliefs, companies they mentioned, European listings for EU investors, and today's signals. Doubted themes and disliked companies rank lower or are left out. Each idea says why it was picked. They tick what they want and get their own dashboard. They can add or remove anything, add more themes, and search the whole list of ~110 stocks, ETFs and coins.

- **Private and separate:** each person's setup is stored only in their own browser. Nothing is sent anywhere, and nobody sees anyone else's picks.
- **Other devices:** **My link** copies a personal link that contains their whole setup. Opening it on a phone or another computer loads the same radar. Bookmark it.
- **Same computer, several people:** the drop-down at the top switches between people, and **+ Add a person on this device** starts a new onboarding.
- **Your original setup** (the three INR themes + your picks): open `https://buildertttym.github.io/inr-radar/#preset=original` once, or choose "Use the original INR setup instead" on the first screen.

## Adding something that isn't on the list yet

Search first: everything in `catalog.py` (and everything added before) is there. If it isn't, press **Request it**. It's put on that person's list as "waiting", and:

- **You (the repo owner):** press **Open request on GitHub**, then **Create**. The *Update my picks* workflow looks it up on Yahoo Finance (ticker or plain name), adds it to `watchlist.json`, replies on the issue, closes it and rebuilds the site. About 2 minutes later it has data, and the "waiting" entry turns into the real symbol automatically.
- **Anyone else with a GitHub account (e.g. your dad):** they press **Open request on GitHub** and **Create**. GitHub notifies you, the bot labels it **needs approval** and asks you on the issue. Open it (the **Issues** tab, filter by the *needs approval* label, or the notification on your phone) and reply **`approve`** to add it, or **`reject`** to close it. Nothing from anyone else is ever processed without your reply.
- **Anyone without a GitHub account:** they press **Copy request link to send** and send it to you; you open it and press **Create**.

Your daily email (if set up) covers the three original themes plus everything in `watchlist.json`.

## Changing the ideas and themes

All themes, beliefs and starting ideas are in `catalog.py`. Each line is `("TICKER", "Name", "what it is", kind, risk, "note")`: kind `S` stock, `U` European (UCITS) fund, `E` US-listed fund, `C` crypto; risk 1-3. Use Yahoo Finance tickers. The page layout is in `web/app.html`; `dashboard.py` fills it with the day's data.

## Good to know

- Prices come from Yahoo Finance through `yfinance`, a free unofficial source. If Yahoo changes something, a run can fail. GitHub will email you, and running `pip install -U yfinance` or re-running the workflow usually fixes it.
- GitHub pauses scheduled workflows on repos with no activity for 60 days. The bot's daily commit counts as activity, so this shouldn't happen. If it does, click **Enable workflow** in the Actions tab.
- Without Claude, you get the numbers and signals but not the written analysis (news checks, verdicts, top pick). The theme notes on the page are fixed text from 3 Dec 2026 until you edit them.

Not financial advice.
