# Ashfall

**Out-of-sample-validated trend-following + funding carry for Phoenix perps on Solana — running live in paper mode, with every rebalance simulated against the real Phoenix order book.**

**Live dashboard (updated hourly): https://ashfall.jornadio.com** (the old `alangustavo.github.io/ashfall` address redirects there).
**Video (1:48): https://youtu.be/eDxkgHK2eYI**

> Ashfall never sends an order. It has no wallet, reads no private key and signs nothing.
> It only reads public market data from Phoenix and Binance.

## Why this exists

Retail perp traders are mostly sold strategies that look great in a backtest and fall apart live. We learned that the hard way. Our first rule-based strategy for SOL perps showed **+3,426%** on the period we tuned it on. On data it had never seen it **lost 36–38%** while SOL itself went up.

Ashfall is the rebuild, done with a strict method:

- rules chosen on **2020–2023 only**, then validated untouched on **2024–2026**;
- every idea compared against **random entries**: a high hit rate with a short target and a wide stop is not an edge;
- a parameter is accepted only if its **neighbours also work**, so no isolated peaks;
- **costs, slippage and the real funding history are always included**.

Most ideas failed this filter and were dropped, and we publish that too (see [What did not survive](#what-did-not-survive)).

## The strategy

A diversified, volatility-targeted portfolio over 9 Phoenix markets: SOL, BTC, ETH, BNB, ADA, DOGE, AVAX, LINK, LTC.

| Component | Rule | Weight |
|---|---|---|
| Trend filter | Average sign of the 7/14/30/60-day returns of the asset, averaged with the same measure for BTC (previous day, closed) | gate |
| Breakout 72h | LONG when the hourly close exceeds the previous 72h high and the filter is positive (SHORT mirrored). Exit when the close breaks the opposite 36h channel | ½ |
| Breakout 120h | Same rule, 120h entry / 60h exit | ½ |
| Funding carry | Each day, SHORT the 3 assets with the highest 3-day funding and LONG the 3 with the lowest | 0.5 |
| Sizing | 40% annualised vol target per asset ÷ number of assets, × leverage 2 (average gross exposure ≈ 0.5× equity, peaks ≈ 2×) | |

The breakout is the engine. The carry component is weak on its own but uncorrelated with it (daily correlation −0.03), so it smooths the curve.

## Results

### Backtest (2x, costs and real funding included) — `python backtest.py`

| Period | CAGR | Max drawdown | Sharpe | Worst month | Positive months |
|---|---|---|---|---|---|
| 2020–2026 (all) | 57% | −43% | 1.19 | −21% | 56% |
| Train 2020–2023 (rules chosen here) | 69% | −43% | 1.34 | −21% | 62% |
| **Validation 2024–2026 (out-of-sample)** | **42%** | **−39%** | **0.99** | −16% | 49% |

By year: 2020 +68% · 2021 +157% · **2022 −12%** · 2023 +99% · 2024 +60% · 2025 +20% · 2026 +46% (to Dec 7).
At 1x leverage: 28% CAGR (22% in validation) with a −24% max drawdown.
Turnover is about 171× equity per year, so costs take roughly 9 points a year. Cutting them is on the roadmap.

Expect long flat or losing stretches (2022, most of 2025), a drawdown near −40% at some point, and only about half of the months positive. The edge comes from a few large trends.

### Paper trading

| Run | Prices used | Period | Result |
|---|---|---|---|
| First run | Binance closes; costs modelled (0.035% taker + 0.02% slippage) | Nov 15 → Dec 7, 2026 | $1,000 → $1,117.87 (peak $1,254.65, max drawdown −14.9%) |
| **Phoenix run (this repo)** | **Phoenix order book, Phoenix fees and Phoenix funding** | from Dec 7, 2026 | live — see the [dashboard](https://ashfall.jornadio.com) |

The first run happened in a falling market while the portfolio was mostly short. Three weeks prove nothing yet; the plan is 2–3 months of paper before any real capital.

## How the Phoenix paper trader works

Every hour, about 20 seconds after the candle closes:

1. Download the last 100 days of hourly closes and funding (Binance, signals only).
2. Compute the target weight of every asset for the hour that just closed.
3. Snapshot every Phoenix market: the **order book**, the market's **taker fee** (`fees.takerFeeMicro`) and its **current funding rate**.
4. Mark open positions to the Phoenix mid and charge Phoenix funding.
5. Rebalance with simulated **market orders that walk the live Phoenix book** level by level, so spread and depth become measured slippage.
6. Write `data/equity.csv`, `data/fills.csv` (every simulated fill: price, mid, fee, slippage) and `data/positions.csv` (every closed position: gross, fee, slippage, funding, net).

The accounting is exact: the sum of the net results of all positions equals the change in equity. A unit test checks this.

## Run it

```bash
pip install -r requirements.txt
python -m pytest -q          # offline tests: no look-ahead, order-book walk, accounting identity
python backtest.py           # downloads 2020→today once, prints the tables above
python -m ashfall.paper      # live paper trader (Ctrl-C to stop); state in data/
python -m ashfall.report     # builds docs/index.html from data/
```

With `ASHFALL_PAGES_REPO` set (and an SSH deploy key with write access to that repo only), the trader also republishes the dashboard to GitHub Pages every hour. `ASHFALL_PAGES_CNAME` serves it on a custom domain (ours: `ashfall.jornadio.com`).

We run it as a systemd service (`Restart=always`, 300 MB memory cap) on a small cloud VM in São Paulo. `run_paper.sh` is a cron-based alternative for machines without systemd (`@reboot` and every 5 minutes, with `flock`).

Configuration is optional and lives in environment variables (`.env.example`). The only secrets it can use are an optional Telegram bot token and chat id for notifications. **`.env` is git-ignored, and the project never needs a wallet.**

## What did not survive

Tested on 2020–2026 hourly data for 10 assets, chosen on 2020–2023 and validated on 2024–2026, with costs:

- **Fading tops and bottoms** (grids on 1–24h highs/lows, shorting a 6h high, "confirmed resistance"): lost money in every variant. In this data, breakouts tend to continue.
- **Range trading after ≥4 touches**: negative in our first test. That simulator had a fill bias against the strategy, so a corrected rerun is pending.
- **Funding as a contrarian signal**: negative. High funding marks strong trends, not tops.
- **Cross-sectional momentum** (buy the strongest assets): worked in 2020–23, then reversed in 2024–26.
- **Hour-of-day seasonality**: killed by costs.
- **A "BTC 14-day trend for everything" filter**: an isolated parameter peak (10 and 21 days both fail), so it was discarded.

## Roadmap

1. Keep the Phoenix paper run going for 2–3 months and compare it with the backtest for the same period.
2. Add a no-trade band to cut turnover. Hourly rebalancing costs about 9% a year in the backtest.
3. Implement execution with Phoenix's transaction-building API (`build-isolated-market-order-transaction`, signed locally) on a **dedicated wallet**, starting at the minimum size.

## Built during the hackathon

Ashfall started from our private research bot (Python, Phoenix market-data client, Telegram alerts) and the paper run that began on Nov 15, 2026. For the hackathon we built:

- **the Phoenix execution simulator**: order-book walk, per-market fees from the Phoenix API, Phoenix hourly funding;
- **exchange-style position accounting** that splits every position into gross, fee, slippage and funding;
- **the reproducible backtest script, the tests and the dashboard**;
- this clean, secret-free public repository, with the paper trader running 24/7 on a cloud VM and the dashboard republished every hour.

## Disclaimer

Research software, not financial advice. Leveraged perps can lose more than you expect. Past and paper results do not guarantee future results.

MIT licensed.
