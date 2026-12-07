"""Phoenix perps (Solana): PUBLIC market data only.

No wallet, no keys, no signing. Used by the paper portfolio to:
  - read each market's real taker fee (fees.takerFeeMicro),
  - mark positions at the order-book mid,
  - simulate every rebalance as a market order walking the live order book
    (so spread + depth = slippage are measured, not assumed),
  - charge Phoenix's own current funding rate every hour.
"""
import time

import requests

BASE = 'https://perp-api.phoenix.trade'
_s = requests.Session()


def _get(path):
    for attempt in range(4):
        try:
            r = _s.get(BASE + path, timeout=15)
            r.raise_for_status()
            return r.json()
        except requests.RequestException:
            if attempt == 3:
                raise
            time.sleep(2 * (attempt + 1))


def markets():
    """symbol -> {'taker_fee', 'maker_fee', 'status'} for every Phoenix market."""
    out = {}
    for m in _get('/v1/view/markets')['markets']:
        out[m['symbol']] = dict(taker_fee=m['fees']['takerFeeMicro'] / 1e6,
                                maker_fee=m['fees']['makerFeeMicro'] / 1e6,
                                status=m.get('marketStatus'))
    return out


def orderbook(symbol):
    """{'bids': [(price, size_base), ...] best first, 'asks': [...], 'mid': float}."""
    j = _get(f'/v1/view/orderbook/{symbol}')
    bids = [(float(p), float(q)) for p, q in j.get('bids', [])]
    asks = [(float(p), float(q)) for p, q in j.get('asks', [])]
    if not bids or not asks:
        raise ValueError(f'{symbol}: empty order book')
    return dict(bids=bids, asks=asks, mid=(bids[0][0] + asks[0][0]) / 2)


def funding_rate_hourly(symbol):
    """Current funding rate for the running 1-hour interval, as a fraction
    (positive = longs pay shorts)."""
    j = _get(f'/v1/market/{symbol}/funding-rate')
    per_interval_pct = float(j['currentFundingRatePercentage'])
    interval_h = float(j.get('fundingIntervalSeconds', 3600)) / 3600
    return per_interval_pct / 100 / interval_h


def simulate_market_order(book, base_qty):
    """Walk the book for a signed base quantity (+ buy, - sell).
    Returns (filled_qty_signed, avg_fill_price, slippage_usd_vs_mid, unfilled_qty)."""
    side = book['asks'] if base_qty > 0 else book['bids']
    remaining = abs(base_qty)
    qty = cost = 0.0
    for price, size in side:
        q = min(remaining, size)
        qty += q
        cost += q * price
        remaining -= q
        if remaining <= 1e-12:
            break
    if qty == 0:
        return 0.0, book['mid'], 0.0, abs(base_qty)
    avg = cost / qty
    slip = abs(avg - book['mid']) * qty
    sign = 1 if base_qty > 0 else -1
    return sign * qty, avg, slip, remaining
