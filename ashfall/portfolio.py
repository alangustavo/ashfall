"""Paper portfolio with exchange-style accounting (no I/O, testable).

Positions are held in base units. Every hour:
  1. mark open positions to the Phoenix order-book mid  -> gross P&L
  2. charge Phoenix's current funding rate               -> funding
  3. rebalance toward the target weights with simulated market orders that
     walk the live order book                           -> fee + slippage
Each position (asset, from open to flat/flip) accumulates its own gross,
fee, slippage and funding, so  net = gross + fee + slippage + funding
(costs are negative numbers) and the sum over positions equals the equity change.
"""
from .phoenix import simulate_market_order

DUST_USD = 0.01


class Portfolio:
    def __init__(self, capital, min_trade_usd=5.0, state=None):
        s = state or {}
        self.equity = s.get('equity', capital)
        self.capital = s.get('capital', capital)
        self.peak = s.get('peak', self.equity)
        self.positions = s.get('positions', {})   # asset -> dict
        self.min_trade_usd = min_trade_usd

    def to_json(self):
        return dict(equity=self.equity, capital=self.capital, peak=self.peak, positions=self.positions)

    # ------------------------------------------------------------------ hour step
    def step(self, hour, weights, snaps):
        """weights: {asset: target fraction of equity (signed)}.
        snaps: {asset: {'book': orderbook dict, 'taker_fee': float, 'funding_h': float}}.
        Returns (fills, closed_positions, summary)."""
        fills, closed = [], []
        hour = str(hour)
        tot = dict(gross=0.0, fee=0.0, slippage=0.0, funding=0.0)

        # 1) mark and 2) funding, on what was held during the hour
        for a, p in self.positions.items():
            snap = snaps.get(a)
            if snap is None:
                continue
            mid = snap['book']['mid']
            g = p['units'] * (mid - p['last_mid'])
            f = -p['units'] * mid * snap['funding_h']          # longs pay positive funding
            p['gross'] += g; p['funding'] += f; p['last_mid'] = mid
            tot['gross'] += g; tot['funding'] += f
        self.equity += tot['gross'] + tot['funding']

        # 3) rebalance
        for a, w in weights.items():
            snap = snaps.get(a)
            if snap is None:
                continue
            book, mid = snap['book'], snap['book']['mid']
            p = self.positions.get(a)
            units = p['units'] if p else 0.0
            target_usd = w * self.equity
            current_usd = units * mid
            flip = p is not None and target_usd * current_usd < 0
            closing = p is not None and (abs(target_usd) < DUST_USD or flip)
            delta = target_usd - current_usd
            if not closing and abs(delta) < self.min_trade_usd:
                continue
            # legs in base units; closing uses the exact held quantity
            if flip:
                legs = [-units, target_usd / mid]
            elif closing:
                legs = [-units]
            else:
                legs = [delta / mid]
            for leg in legs:
                if abs(leg) * mid < DUST_USD:
                    continue
                qty, avg, slip, unfilled = simulate_market_order(book, leg)
                fee = abs(qty) * avg * snap['taker_fee']
                p = self.positions.get(a)
                if p is None:
                    p = self.positions[a] = dict(asset=a, side='LONG' if qty > 0 else 'SHORT', opened=hour,
                                                 entry_px=avg, units=0.0, last_mid=mid, gross=0.0, fee=0.0,
                                                 slippage=0.0, funding=0.0, fills=0, max_notional=0.0)
                elif p['units'] * qty > 0:                     # adding: average entry price
                    p['entry_px'] = (p['entry_px'] * abs(p['units']) + avg * abs(qty)) / (abs(p['units']) + abs(qty))
                p['units'] += qty
                p['fee'] -= fee; p['slippage'] -= slip; p['fills'] += 1
                p['max_notional'] = max(p['max_notional'], abs(p['units']) * mid)
                tot['fee'] -= fee; tot['slippage'] -= slip
                self.equity -= fee + slip
                fills.append(dict(hour=hour, asset=a, side='BUY' if qty > 0 else 'SELL', qty=qty, avg_px=avg,
                                  mid=mid, notional=abs(qty) * avg, fee=fee, slippage=slip,
                                  unfilled_usd=unfilled * mid))
                if abs(p['units']) * mid < DUST_USD:           # flat -> position closed
                    p['units'] = 0.0
                    p.update(closed=hour, exit_px=avg)
                    p['net'] = p['gross'] + p['fee'] + p['slippage'] + p['funding']
                    closed.append(self.positions.pop(a))

        self.peak = max(self.peak, self.equity)
        gross_exp = sum(abs(p['units']) * snaps[a]['book']['mid'] for a, p in self.positions.items() if a in snaps)
        net_exp = sum(p['units'] * snaps[a]['book']['mid'] for a, p in self.positions.items() if a in snaps)
        summary = dict(hour=hour, equity=self.equity, **tot,
                       gross_exposure=gross_exp / self.equity, net_exposure=net_exp / self.equity,
                       positions=len(self.positions))
        return fills, closed, summary
