# Trading Setup: investment Setup scanner

Scans your PSX list (132 stocks, 10 portfolio slots), your UAE Shariah list (30 stocks, 6 slots) and your US list (50 stocks, 6 slots), plus a Crypto & Commodities list (8 instruments, 3 slots) after the
close, and publishes a results page with only the best
high-probability setups. **Long only. No shorts.**

This repo is the **investment Setup** only. The Swing Setup (six deck strategies) lives in its own repo.

## How often it updates

The page is rebuilt after **every weekday close** (14:00 UTC for PSX and UAE, 22:00 UTC for the US; crypto and commodities are included in both). That refreshes prices, the Pink and Green flags and your holdings alerts. It does **not** change the zones: a controlling Weekly zone is confirmed only by a *finished* weekly candle (the Friday close), a Monthly or 3-Month zone by a finished monthly or quarterly candle, so a zone can appear or disappear only after those closes. To go back to full scans only on the last day of a week, month or quarter, set `scan_every_weekday: false` in `config.yml`.

## What it does

1. Finds **demand zones** on Weekly, Monthly and 3-Month charts (1 to 5 candle halt, then a strong move up).
   - **Weekly:** only **controlling** zones count. Every other Weekly zone is ignored.
   - **Monthly / 3-Month:** controlling zones, or zones near the monthly EMA 20.
   - **Controlling** = the move out of the halt closed above the highest high of the 20 candles before the halt, the zone has not been broken, and it is fresh or tested only once.
2. Looks for the four setups: demand zone entry, bullish engulf inside a zone, trendline breakout, rectangle breakout.
   - A **direct demand-zone entry** needs a **fresh** zone (never tested). A bullish engulf or a breakout may use a zone that was tested once. (`zone_entry_max_tests` and `max_tests` in `config.yml`.)
3. Needs **2:1 or better** to the nearest opposing strong supply zone. If not, it plans a **deeper entry**; if that still fails, the trade is rejected.
4. Scores each setup by the deck's probability enhancers (shown as dots) and ranks them.
5. Fills your slots **gradually**: only setups that pass every rule, never more than **3 per sector (PSX)**, **2 per sector (UAE)** or **2 per sector (US)**. Extra setups wait on the **Waiting list**.

Shortlisted stocks within 10% of their lifetime low show an orange tag reading **Near lifetime low · X% above** (information only; it does not change the score or the action). "Lifetime" means since the first price Yahoo has. For a stock with under 24 months of history, a small grey line "since listing (under 24 months)" appears under the tag, because its lifetime low is only the low since it started trading.

Flags: **Pink** = waiting (price not at a zone / breakout yet). **Green** = at a zone, breakout, or engulf formed. Green is "go and look at the chart"; it becomes a Buy only if every rule passes.

Stocks with fewer than 24 monthly candles use **controlling Weekly zones only** and are marked "short history, lower confidence".

## Set it up (about 10 minutes, no coding)

1. On GitHub create a **new public repository** (GitHub Pages is free only for public repos).
2. Upload everything in this folder (drag and drop the files and folders, including the `.github` folder).
   - If GitHub skips the hidden `.github` folder: click **Add file > Create new file**, type `.github/workflows/scan.yml` as the name, and paste the text from `workflow-copy/scan.yml`.
3. Go to **Settings > Pages** and set **Source** to **GitHub Actions**.
4. Go to the **Actions** tab, open **investment Setup scan**, click **Run workflow**.
5. When it finishes (a few minutes), your page is at `https://<your-user>.github.io/<repo-name>/`.

After that it runs by itself every weekday at 14:00 UTC (19:00 Pakistan, 18:00 UAE) and again at 22:00 UTC, after the US market has closed. The 14:00 run shows the US tab from the last completed US candles, so the 22:00 run is the one that updates it. Every weekday it rebuilds the page (see "How often it updates" above); the zones only change when a weekly, monthly or quarterly candle finishes.

## Your portfolio file: `portfolio.csv`

The scanner cannot see your broker account. You tell it what you hold by editing `portfolio.csv` on GitHub (pencil icon):

```
market,ticker,status,entry,stop,date,note
PSX,OGDC,open,100,92,2026-12-22,
PSX,MEBL,pending,,,,limit order placed
UAE,EMAAR,open,60,55,2026-12-22,
US,NVDA,open,150,138,2026-12-22,
```

- `status`: `open` = bought, `pending` = limit order placed but not filled, `closed` = sold (or just delete the line).
- `open` and `pending` both use a slot and count toward the sector limit.
- `entry` and `stop` are optional. With them the page shows profit, R multiple, "2:1 reached, move stop to cost", and "stop breached".
- When you close a position, set it to `closed`. The next scan lets a waiting setup in, **if it is still valid**.
- Saving the file refreshes the page automatically.

**The repo is public, so this file is public too.** Anyone who finds the repo can read your holdings. Leave out `entry`/`stop`/`date`/`note` if that matters to you.

## Settings: `config.yml`

Slots, sector limits, risk appetite (`max_risk_pct`), zone strictness, minimum score and more. Each setting has a comment.
`max_risk_pct: 12` is **my default for your risk appetite**; change it to yours. `capital` lets you enter your amount to see the 10% per-stock limit.

## Data and symbols: read this

Prices come from Yahoo Finance through the `yfinance` library (free). The `yahoo` column in the two watchlist files holds the symbol
(`OGDC.KA` for PSX, and `.AE` for every UAE stock, DFM and ADX alike). **These symbols were not checked against live data when the repo was built.**
After the first run open the page and expand **Data coverage**: it lists every symbol with no data. Fix those in the CSV
(search the stock on finance.yahoo.com to find the right symbol) and run again.
If a stock is not on Yahoo at all, put a daily file `data/manual/<SYMBOL>.csv` (columns `Date,Open,High,Low,Close,Volume`) and set `provider: csv_dir` in `config.yml`
(this switches all stocks to files, so use it only if you keep files for all of them).

Sectors: PSX sectors for the first 43 stocks come from your list, the rest are my tags from company names; six PSX stocks and one UAE stock have no sector
(they share one "Unclassified" bucket for the sector limit). Edit the `sector` column any time.

## What this is and is not

- It applies the deck's rules mechanically. Zones, trendlines and rectangles are found by code, so they will sometimes differ from what you would draw by hand. **Always look at the chart before ordering.**
- It has **not been back-tested**, and it does not claim any win rate. The only numbers from the deck are the 2:1 minimum and the 18-36% yearly expectation.
- The score is the share of probability enhancers met (60%), the room to the opposing zone (20%), zone freshness (10%) and the zone showing on more than one time frame (10%).
- Not financial advice.

## Files

| Path | What it is |
|---|---|
| `config.yml` | all settings |
| `portfolio.csv` | what you hold (you edit this) |
| `data/watchlist_psx.csv`, `data/watchlist_uae.csv` | the stock lists |
| `scanner/` | the code |
| `tests/` | automatic checks (`python -m pytest tests`) |
| `docs/` | the generated results page |
| `.github/workflows/scan.yml` | the schedule |

## Crypto and commodities tab (3 slots)

`data/watchlist_crypto.csv` holds BTCUSD, ETHUSD, BNBUSD, SOLUSD, NEARUSD, GOLD, SILVER and WTI. The tab is "Crypto & Commodities", 3 slots, prices in USD. In `portfolio.csv` and in the settings this market is called `CRYPTO`, for example `CRYPTO,BTCUSD,open,72000,66000,2026-12-23,`.
- **Limit per sector:** I set 2 (my default, you did not give one). The groups are Crypto, Precious Metals and Oil, so at most 2 crypto positions. Change `max_per_sector` under `CRYPTO` in `config.yml`.
- **Data:** Yahoo Finance. Gold, Silver and WTI are the continuous futures contracts (`GC=F`, `SI=F`, `CL=F`), not spot, so they can differ slightly and show a small gap when the contract rolls. If a symbol is missing, the Data coverage panel names it.
- **Crypto never closes**, so this tab uses `calendar_247: true`: the Weekly candle closes on Sunday (UTC), the Monthly and 3-Month candles close on their real last calendar day, and today's unfinished daily candle is ignored.
- **When it scans:** besides the last weekday of a week, month or quarter, the scanner also runs on Mondays and on the first weekday of a month, because that is when a crypto week or month has just finished. A Friday run uses the previous week's finished candle for this tab.
- **Short history:** a coin with under 24 months of Monthly candles uses controlling Weekly zones only and is flagged "short history".
- **Its own risk setting:** crypto zones are wide, so this tab uses `max_risk_pct: 25` (my default; the other tabs use 12). It is set under `CRYPTO` > `strategy` in `config.yml`. Any setting from the `strategy` block can be overridden for one tab the same way.

## US stocks and the Shariah note

`data/watchlist_us.csv` holds 50 US stocks (plain Yahoo symbols such as `AAPL`, prices in USD). The `note` column shows a small label under each stock on the page:
- **Shariah** (green) for the 24 stocks you named on 2026-12-25 (AAPL, NVDA, AVGO, TSLA, LLY, MU, AMD, XOM, JNJ, CSCO, PG, CVX, KO, MRK, HD, INTC, AMAT, LRCX, ARM, VRT, ANET, ALAB, CRWD, INOD), and **Non-Shariah** (red) for all the others.
- Debt and interest-income ratios change every quarter, so re-check a stock on Zoya or Musaffa before you buy. To change a label, edit the `note` column in the CSV (text containing "check" shows amber, text starting with "Non" shows red, anything else green).
- The UAE tab uses the same label: all 30 UAE stocks are on your Shariah list, so each shows the green **Shariah** tag.
- US stocks are tagged by sector with my own tags, so you can edit them in the CSV. Crypto miners share one sector ("Bitcoin Mining"), so the 2-per-sector limit stops you holding more than two of them.


### Quarterly Shariah refresh (automatic)

The workflow `Shariah quarterly refresh (US tab)` runs on the 20th of February, May, August and November (when almost every US company has filed its quarterly report). You can also press **Run workflow** on it in the Actions tab. It re-screens every US stock and saves the new labels in `data/watchlist_us.csv`. Every change is written to `data/shariah_log.csv` (date, stock, old label, new label, reason), so you can see what flipped.

How it decides, from Yahoo Finance numbers (my approximation of the AAOIFI financial screens, not Musaffa or Zoya):
- debt under 30% of market cap, cash and deposits under 30% of market cap, interest income under 5% of revenue. A stock that passes all three is **Shariah**; one that fails any is **Non-Shariah**.
- **Business activity can't be read from numbers**, so it comes from the `business` column in the CSV: `yes` (permissible, the numbers decide), `no` (always Non-Shariah: UNH insurance, RTX defense) or `manual` (never changed automatically: V, MA and the six bitcoin miners, where scholars differ). Change it by hand if you disagree.
- If Yahoo has no number for a stock, its label is left exactly as it is. Nothing is ever guessed.
- It uses the current market cap, while AAOIFI uses a 36-month average, and Yahoo's interest income is sometimes missing, so a result can differ from Musaffa or Zoya. **The first quarterly run will probably flip some of your hand-set labels.** Read `data/shariah_log.csv` after it, and put a stock on `manual` if you want to keep your own label.
- The labels saved by this workflow show on the page after the next scan (a push by the workflow does not start one by itself; press **Run workflow** on the scan, or wait for the next scheduled scan).