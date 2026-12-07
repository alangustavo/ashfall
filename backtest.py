"""
Reproduce the Ashfall backtest from public data (Binance hourly closes and
funding, 2020 -> today). Parameters were chosen on 2020-2023 only; 2024 onward
is the out-of-sample validation period.

    python backtest.py                  # 9 assets traded live, 2x
    python backtest.py --leverage 1
    python backtest.py --assets SOL,BTC,ETH

Costs: 0.035% Phoenix taker fee + 0.02% slippage per unit of turnover, and the
real historical funding paid/received hour by hour.
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from ashfall import binance
from ashfall.strategy import backtest_returns, target_weights

COST = 0.00035 + 0.0002
CACHE = Path('data/cache')


def load(assets):
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / f"panel_{'_'.join(sorted(set(assets) | {'BTC'}))}.pkl"
    if f.exists() and pd.Timestamp.now() - pd.Timestamp(f.stat().st_mtime, unit='s') < pd.Timedelta(hours=12):
        return pd.read_pickle(f)
    start = int(pd.Timestamp('2020-01-01', tz='UTC').timestamp() * 1000)
    print('downloading hourly data since 2020 (first run takes a few minutes)...', flush=True)
    panel = binance.panels(assets, start)
    pd.to_pickle(panel, f)
    return panel


def stats(r, start, end):
    d = r[start:end].resample('D').sum()
    eq = (1 + d).cumprod()
    years = len(d) / 365
    m = eq.resample('ME').last().pct_change().dropna()
    return dict(CAGR=f'{(eq.iloc[-1] ** (1 / years) - 1) * 100:.0f}%',
                max_drawdown=f'{(eq / eq.cummax() - 1).min() * 100:.0f}%',
                sharpe=round(d.mean() / d.std() * np.sqrt(365), 2),
                worst_month=f'{m.min() * 100:.0f}%', positive_months=f'{(m > 0).mean() * 100:.0f}%')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--assets', default='SOL,BTC,ETH,BNB,ADA,DOGE,AVAX,LINK,LTC')
    ap.add_argument('--leverage', type=float, default=2.0)
    a = ap.parse_args()
    assets = [x.strip() for x in a.assets.split(',')]
    close, funding = load(assets)
    w = target_weights(close, funding, a.leverage)
    cols = [c for c in close.columns if c in assets]
    r = backtest_returns(close[cols], funding[cols], w['total'][cols], COST)['2020-03-01':]

    rows = {'2020-2026 (all)': ('2020-03-01', None), 'train 2020-2023': ('2020-03-01', '2023-12-31'),
            'validation 2024-2026': ('2024-01-01', None)}
    table = pd.DataFrame({k: stats(r, s, e) for k, (s, e) in rows.items()}).T
    print(f'\nAshfall backtest -- {len(cols)} assets, leverage {a.leverage:g}x, costs and real funding included\n')
    print(table.to_string())
    yearly = {y: f'{((1 + r[str(y)].resample("D").sum()).prod() - 1) * 100:+.0f}%' for y in sorted(set(r.index.year))}
    print('\nby year:', '  '.join(f'{y} {v}' for y, v in yearly.items()))
    turnover = w['total'][cols].diff().abs().sum(axis=1)['2020-03-01':].sum() / (len(r) / 24 / 365)
    print(f'turnover: {turnover:.0f}x equity per year -> cost drag ~{turnover * COST * 100:.0f}%/year')
    out = Path('docs'); out.mkdir(exist_ok=True)
    (1 + r.resample('D').sum()).cumprod().rename('equity').round(5).to_csv(out / 'backtest_equity.csv', index_label='date')
    print('daily equity curve written to docs/backtest_equity.csv')


if __name__ == '__main__':
    main()
