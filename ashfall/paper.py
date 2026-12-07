"""
Ashfall paper trader: runs the strategy live, hour by hour, against Phoenix
market data. It NEVER sends an order: no wallet, no private key, no signing.

    python -m ashfall.paper

Each hour, ~20 s after the candle closes:
  1. download the last 100 days of hourly closes + funding (Binance, signals);
  2. compute the target weights for the hour that just closed;
  3. snapshot every Phoenix market (order book, taker fee, funding rate);
  4. mark, charge funding and rebalance the paper portfolio on Phoenix prices;
  5. append to data/equity.csv, data/fills.csv, data/positions.csv and save
     data/state.json; optionally notify Telegram (sendMessage only).

Configuration (environment variables, all optional; see .env.example):
  ASHFALL_ASSETS, ASHFALL_LEVERAGE, ASHFALL_CAPITAL, ASHFALL_MIN_TRADE_USD,
  ASHFALL_DATA_DIR, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID,
  ASHFALL_PAGES_REPO / ASHFALL_PAGES_KEY (publish the dashboard to GitHub Pages)
"""
import csv
import json
import logging
import os
import time
from pathlib import Path

import pandas as pd
import requests

from . import binance, phoenix, site
from .portfolio import Portfolio
from .strategy import target_weights

ASSETS = [a.strip() for a in os.getenv('ASHFALL_ASSETS', 'SOL,BTC,ETH,BNB,ADA,DOGE,AVAX,LINK,LTC').split(',') if a.strip()]
LEVERAGE = float(os.getenv('ASHFALL_LEVERAGE', '2'))
CAPITAL = float(os.getenv('ASHFALL_CAPITAL', '1000'))
MIN_TRADE_USD = float(os.getenv('ASHFALL_MIN_TRADE_USD', '5'))
DATA = Path(os.getenv('ASHFALL_DATA_DIR', 'data'))
BUFFER_HOURS = 2400
LOOP_S = 60

log = logging.getLogger('ashfall')


def _append(path, row):
    new = not path.exists()
    with open(path, 'a', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)


def _round(d):
    return {k: (round(v, 6) if isinstance(v, float) else v) for k, v in d.items()}


def notify(text):
    token, chat = os.getenv('TELEGRAM_BOT_TOKEN'), os.getenv('TELEGRAM_CHAT_ID')
    if not token or not chat:
        return
    try:
        requests.post(f'https://api.telegram.org/bot{token}/sendMessage',
                      json=dict(chat_id=chat, text=text, parse_mode='HTML'), timeout=10)
    except requests.RequestException:
        log.warning('telegram notification failed')


def snapshot(assets):
    fees = phoenix.markets()
    snaps = {}
    for a in assets:
        if a not in fees:
            log.warning(f'{a} is not listed on Phoenix; skipped')
            continue
        snaps[a] = dict(book=phoenix.orderbook(a), taker_fee=fees[a]['taker_fee'],
                        funding_h=phoenix.funding_rate_hourly(a))
    return snaps


def run_hour(pf, state):
    start = int(time.time() * 1000) - BUFFER_HOURS * 3_600_000
    close, funding = binance.panels(ASSETS, start)
    hour = close.index[-1]
    last = pd.Timestamp(state['last_hour']) if state.get('last_hour') else None
    if last is not None and hour <= last:
        return False
    w = target_weights(close, funding, LEVERAGE)
    weights = w['total'].loc[hour, ASSETS].fillna(0).to_dict()
    snaps = snapshot(ASSETS)
    fills, closed, summary = pf.step(hour, weights, snaps)

    _append(DATA / 'equity.csv', _round(summary))
    for f in fills:
        _append(DATA / 'fills.csv', _round(f))
    for p in closed:
        _append(DATA / 'positions.csv', _round({k: p[k] for k in (
            'asset', 'side', 'opened', 'closed', 'entry_px', 'exit_px', 'max_notional', 'fills',
            'gross', 'fee', 'slippage', 'funding', 'net')}))
    state.update(last_hour=str(hour), started=state.get('started') or str(hour),
                 portfolio=pf.to_json(), weights=weights,
                 trend={a: float(w['trend'].loc[hour, a]) for a in ASSETS})
    tmp = DATA / 'state.json.tmp'
    tmp.write_text(json.dumps(state, indent=2), encoding='utf-8')
    os.replace(tmp, DATA / 'state.json')

    opened = [f for f in fills if f['asset'] in pf.positions and pf.positions[f['asset']]['fills'] == 1]
    if opened or closed:
        lines = [f'🔥 <b>Ashfall paper</b> {hour:%d/%m %H}h UTC']
        lines += [f"OPEN {pf.positions[f['asset']]['side']} {f['asset']} @ {f['avg_px']:.5g} (${f['notional']:.0f})"
                  for f in opened]
        lines += [f"CLOSE {p['side']} {p['asset']} {p['entry_px']:.5g} → {p['exit_px']:.5g} | net ${p['net']:+.2f}"
                  for p in closed]
        lines.append(f'equity ${pf.equity:.2f} ({(pf.equity / pf.capital - 1) * 100:+.2f}%)')
        notify('\n'.join(lines))
    log.info(f"{hour} equity ${pf.equity:.2f} | fills {len(fills)} | closed {len(closed)} | "
             f"exposure {summary['gross_exposure']:.2f}x")
    return True


def _publish():
    try:
        site.publish(DATA)
    except Exception:                             # never let the dashboard stop the trader
        log.exception('dashboard publish failed')


def main():
    DATA.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s',
                        handlers=[logging.FileHandler(DATA / 'paper.log', encoding='utf-8'), logging.StreamHandler()])
    state_file = DATA / 'state.json'
    state = json.loads(state_file.read_text(encoding='utf-8')) if state_file.exists() else {}
    pf = Portfolio(CAPITAL, MIN_TRADE_USD, state.get('portfolio'))
    log.info(f'Ashfall paper started: {ASSETS}, {LEVERAGE}x, equity ${pf.equity:.2f}. No orders are ever sent.')
    errors = 0
    while True:
        try:
            last = pd.Timestamp(state['last_hour']) if state.get('last_hour') else None
            now = pd.Timestamp.now(tz='UTC').tz_localize(None)
            if last is None or now >= last + pd.Timedelta(hours=2, seconds=20):
                if run_hour(pf, state):
                    _publish()
            errors = 0
        except Exception as e:                      # network hiccups: back off and retry
            errors += 1
            log.exception(f'loop error #{errors}')
            if errors == 3:
                notify(f'⚠️ Ashfall paper: persistent error -- {type(e).__name__}')
            time.sleep(min(LOOP_S * 2 ** errors, 600))
            continue
        time.sleep(LOOP_S)


if __name__ == '__main__':
    main()
