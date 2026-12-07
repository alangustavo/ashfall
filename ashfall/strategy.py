"""
Ashfall strategy core: pure functions, no I/O.

The "Mix B" portfolio, chosen on 2020-2023 data and validated on 2024-2026:

1. Trend filter (daily, previous day closed): average sign of the 7/14/30/60-day
   returns of the asset, averaged with the same measure for BTC.
   > 0 allows LONG, < 0 allows SHORT.
2. Donchian breakout on hourly closes, two windows (72h and 120h, half weight
   each): go LONG when the close exceeds the highest close of the previous W
   hours (filter > 0); SHORT mirrored. Exit when the close breaks the opposite
   channel of W/2 hours.
3. Funding carry (weight 0.5): each day, SHORT the 3 assets with the highest
   3-day average funding and LONG the 3 with the lowest.
4. Sizing: each position = signal x (40% / 30-day annualised vol, capped at 4x)
   / number of assets, times LEVERAGE. Decided at the close of hour t, held
   during hour t+1.
"""
import numpy as np
import pandas as pd

WINDOWS = (72, 120)
CARRY_WEIGHT = 0.5
TARGET_VOL = 0.40
MAX_SCALE = 4.0
LOOKBACKS_DAYS = (7, 14, 30, 60)
N_CARRY = 3


def donchian(close, window, trend):
    """Position -1/0/+1 per hour, decided at the close of each hour."""
    hi_in = close.rolling(window).max().shift(1).values
    lo_in = close.rolling(window).min().shift(1).values
    hi_out = close.rolling(window // 2).max().shift(1).values
    lo_out = close.rolling(window // 2).min().shift(1).values
    c, f = close.values, trend.values
    out = np.zeros(c.shape)
    for j in range(c.shape[1]):
        s = 0
        for i in range(c.shape[0]):
            ci = c[i, j]
            if s == 1 and ci < lo_out[i, j]:
                s = 0
            elif s == -1 and ci > hi_out[i, j]:
                s = 0
            if s == 0:
                if ci > hi_in[i, j] and f[i, j] > 0:
                    s = 1
                elif ci < lo_in[i, j] and f[i, j] < 0:
                    s = -1
            out[i, j] = s
    return pd.DataFrame(out, index=close.index, columns=close.columns)


def _daily_to_hourly(sig_d, hourly_index):
    """A signal computed at the close of day D applies from the first hour of D+1."""
    return sig_d.shift(1).reindex(hourly_index, method='ffill')


def target_weights(close, funding, leverage=2.0):
    """close: hourly closes (index = hour open time, columns = assets, must include BTC).
    funding: hourly funding rate paid by longs (same shape; 0 where none).
    Returns a dict of DataFrames: 'total' (fraction of equity, signed, already
    leveraged), the components 'D72', 'D120', 'carry', the raw positions
    'pos_D72', 'pos_D120', 'pos_carry' (-1/0/1) and the 'trend' filter."""
    ret = close.pct_change(fill_method=None)
    vol = (ret.rolling(720, min_periods=240).std() * np.sqrt(24 * 365)).shift(1)
    scale = (TARGET_VOL / vol).clip(upper=MAX_SCALE)
    avail = close.notna() & vol.notna()
    n_assets = avail.sum(axis=1).clip(lower=1)

    daily = close.resample('D').last()
    own = sum(np.sign(daily / daily.shift(k) - 1) for k in LOOKBACKS_DAYS) / len(LOOKBACKS_DAYS)
    btc_d = daily['BTC']
    btc = sum(np.sign(btc_d / btc_d.shift(k) - 1) for k in LOOKBACKS_DAYS) / len(LOOKBACKS_DAYS)
    trend = _daily_to_hourly(own.add(btc, axis=0) / 2, close.index)

    fd = funding.resample('D').sum().reindex(daily.index).fillna(0)
    f3 = fd.rolling(3).mean()
    rank = f3.rank(axis=1)
    n = rank.notna().sum(axis=1)
    carry_d = pd.DataFrame(0.0, index=fd.index, columns=fd.columns)
    carry_d = (carry_d.where(~rank.ge(n - (N_CARRY - 1), axis=0), -1.0)
                      .where(~rank.le(N_CARRY, axis=0), 1.0)
                      .where(rank.notna(), 0))
    pos_carry = _daily_to_hourly(carry_d, close.index).fillna(0)

    def weight(pos):
        return (pos.fillna(0) * scale.fillna(0)).where(avail, 0).div(n_assets, axis=0) * leverage

    out, comps = {}, {}
    for w in WINDOWS:
        p = donchian(close, w, trend.fillna(0))
        out[f'pos_D{w}'] = p
        comps[f'D{w}'] = weight(p) / len(WINDOWS)
    out['pos_carry'] = pos_carry
    comps['carry'] = weight(pos_carry) * CARRY_WEIGHT
    out.update(comps)
    out['total'] = sum(comps.values())
    out['trend'] = trend
    return out


def backtest_returns(close, funding, weights, cost_per_unit_turnover):
    """Hourly portfolio returns for weights decided at the close of each hour:
    hold w[t-1] during hour t, pay turnover cost and funding (longs pay positive)."""
    w = weights.shift(1).fillna(0)
    ret = close.pct_change(fill_method=None).fillna(0)
    gross = (w * ret).sum(axis=1)
    cost = w.diff().abs().sum(axis=1) * cost_per_unit_turnover
    fund = (w * funding).sum(axis=1)
    return gross - cost - fund
