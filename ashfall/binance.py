"""Public Binance data used for SIGNALS (long, clean hourly history since 2020).
Execution prices, fees and funding for the paper portfolio come from Phoenix
(see phoenix.py)."""
import time

import pandas as pd
import requests

SPOT = 'https://api.binance.com/api/v3/klines'
FUNDING = 'https://fapi.binance.com/fapi/v1/fundingRate'
_s = requests.Session()


def _get(url, params):
    for attempt in range(5):
        try:
            r = _s.get(url, params=params, timeout=30)
            r.raise_for_status()
            return r.json()
        except requests.RequestException:
            if attempt == 4:
                raise
            time.sleep(2 * (attempt + 1))


def hourly_closes(asset, start_ms):
    """Closed 1h candles from start_ms. Index = candle open time (UTC, naive)."""
    rows, now_ms = [], int(time.time() * 1000)
    while True:
        k = _get(SPOT, dict(symbol=f'{asset}USDT', interval='1h', startTime=start_ms, limit=1000))
        if not k:
            break
        rows += [(int(x[0]), float(x[4]), int(x[6])) for x in k]
        if len(k) < 1000:
            break
        start_ms = int(k[-1][0]) + 3_600_000
    df = pd.DataFrame(rows, columns=['t', 'c', 'close_ms']).drop_duplicates('t')
    df = df[df.close_ms < now_ms]
    return pd.Series(df.c.values, index=pd.to_datetime(df.t, unit='ms'), name=asset)


def funding_hourly(asset, start_ms):
    """Perp funding events, summed per hour (positive = longs pay)."""
    rows = []
    while True:
        r = _get(FUNDING, dict(symbol=f'{asset}USDT', startTime=start_ms, limit=1000))
        if not r:
            break
        rows += [(int(x['fundingTime']), float(x['fundingRate'])) for x in r]
        if len(r) < 1000:
            break
        start_ms = int(r[-1]['fundingTime']) + 1
    if not rows:
        return pd.Series(dtype=float, name=asset)
    df = pd.DataFrame(rows, columns=['t', 'f'])
    df['t'] = pd.to_datetime(df.t, unit='ms').dt.floor('h')
    return df.groupby('t').f.sum().rename(asset)


def panels(assets, start_ms):
    """Aligned hourly close and funding panels (BTC always included, for the filter).
    Ends at the last hour closed for ALL assets."""
    universe = list(dict.fromkeys(list(assets) + ['BTC']))
    closes = {a: hourly_closes(a, start_ms) for a in universe}
    end = min(s.index[-1] for s in closes.values())
    idx = pd.date_range(min(s.index[0] for s in closes.values()), end, freq='h')
    close = pd.DataFrame(closes).reindex(idx)
    funding = pd.DataFrame({a: funding_hourly(a, start_ms) for a in universe}).reindex(idx).fillna(0)
    return close, funding
