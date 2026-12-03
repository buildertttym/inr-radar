# INR Theme Radar: self-updating dashboard

This page rebuilds itself every weekday after the US market closes, on GitHub's free servers. It doesn't need Claude, a paid plan, or your computer being on.

**Themes:** AI power & bottlenecks, cybersecurity, quantum & post-quantum.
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

## Changing the stocks

Edit the `THEMES` list at the top of `dashboard.py` on GitHub (click the pencil icon). Each line is
`("TICKER", "Name", "what it is", "INR note")`. Use Yahoo Finance tickers, such as `ASML`, `HO.PA` or `6501.T`.

## Good to know

- Prices come from Yahoo Finance through `yfinance`, a free unofficial source. If Yahoo changes something, a run can fail. GitHub will email you, and running `pip install -U yfinance` or re-running the workflow usually fixes it.
- GitHub pauses scheduled workflows on repos with no activity for 60 days. The bot's daily commit counts as activity, so this shouldn't happen. If it does, click **Enable workflow** in the Actions tab.
- Without Claude, you get the numbers and signals but not the written analysis (news checks, verdicts, top pick). The theme notes on the page are fixed text from 3 Dec 2026 until you edit them.

Not financial advice.
