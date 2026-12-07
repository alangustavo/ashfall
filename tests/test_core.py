"""Offline tests (synthetic data, no network):  python -m pytest -q"""
import numpy as np
import pandas as pd

from ashfall.phoenix import simulate_market_order
from ashfall.portfolio import Portfolio
from ashfall.strategy import target_weights

ASSETS = ['SOL', 'BTC', 'ETH', 'ADA']


def synthetic(hours=24 * 150, seed=7):
    rng = np.random.default_rng(seed)
    idx = pd.date_range('2025-01-01', periods=hours, freq='h')
    drift = np.linspace(-0.0004, 0.0004, len(ASSETS))
    rets = rng.normal(drift, 0.01, size=(hours, len(ASSETS)))
    close = pd.DataFrame(100 * np.exp(np.cumsum(rets, axis=0)), index=idx, columns=ASSETS)
    funding = pd.DataFrame(0.0, index=idx, columns=ASSETS)
    funding.iloc[::8] = rng.normal(0.0001, 0.0002, size=(len(idx[::8]), len(ASSETS)))
    return close, funding


def book(mid, spread=0.0004, levels=20, size=50.0):
    step = mid * spread / 2
    return dict(mid=mid,
                bids=[(mid - step * (i + 1), size) for i in range(levels)],
                asks=[(mid + step * (i + 1), size) for i in range(levels)])


def test_no_lookahead():
    """Weights up to hour t must not change when future data is appended."""
    close, funding = synthetic()
    cut = len(close) - 300
    full = target_weights(close, funding)['total']
    past = target_weights(close.iloc[:cut], funding.iloc[:cut])['total']
    pd.testing.assert_frame_equal(full.iloc[:cut], past, check_exact=False, atol=1e-12)


def test_order_walks_the_book():
    b = book(100.0, size=1.0)
    qty, avg, slip, unfilled = simulate_market_order(b, 2.5)      # crosses 3 levels
    assert qty == 2.5 and unfilled == 0
    assert avg > b['asks'][0][0] and slip > 0
    qty, avg, slip, unfilled = simulate_market_order(b, -100.0)   # deeper than the book
    assert qty == -20.0 and unfilled == 80.0


def test_accounting_identity_and_exact_close():
    """Sum of per-position net results == equity change; closing leaves no residue."""
    close, _ = synthetic(hours=400)
    rng = np.random.default_rng(1)
    pf = Portfolio(1000.0, min_trade_usd=1.0)
    closed_all = []
    for i, t in enumerate(close.index):
        targets = {a: float(rng.choice([-0.3, -0.1, 0.0, 0.0, 0.2, 0.4])) if i % 5 == 0 else
                   (pf.positions[a]['units'] * close.loc[t, a] / pf.equity if a in pf.positions else 0.0)
                   for a in ASSETS}
        snaps = {a: dict(book=book(close.loc[t, a]), taker_fee=0.00035, funding_h=0.00001) for a in ASSETS}
        _, closed, _ = pf.step(t, targets, snaps)
        closed_all += closed
        for p in closed:
            assert p['units'] == 0.0
    open_net = sum(p['gross'] + p['fee'] + p['slippage'] + p['funding'] for p in pf.positions.values())
    closed_net = sum(p['net'] for p in closed_all)
    assert abs((pf.equity - 1000.0) - (open_net + closed_net)) < 1e-6
    assert closed_all, 'the scenario should close positions'
