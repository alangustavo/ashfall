"""
Build a static, self-contained dashboard: docs/index.html

    python -m ashfall.report

Reads data/ (live Phoenix paper run), docs/backtest_equity.csv (from
backtest.py) and docs/prior_paper_run.csv (the first paper run, marked on
Binance prices). No external scripts, fonts or network calls in the page.
"""
import csv
import json
import os
from pathlib import Path

DATA = Path(os.getenv('ASHFALL_DATA_DIR', 'data'))
DOCS = Path('docs')


def _csv(path):
    if not path.exists():
        return []
    with open(path, encoding='utf-8') as f:
        return list(csv.DictReader(f))


def _series(rows, x, y):
    return [[r[x], round(float(r[y]), 4)] for r in rows]


def build(data_dir=None, out_dir=None):
    """Inputs: data_dir (live run) and the repo's docs/ (backtest and first run).
    Output: out_dir/index.html (default docs/)."""
    DATA = Path(data_dir) if data_dir else globals()['DATA']
    out = Path(out_dir) if out_dir else DOCS
    state = json.loads((DATA / 'state.json').read_text(encoding='utf-8')) if (DATA / 'state.json').exists() else {}
    pf = state.get('portfolio', {})
    payload = dict(
        live=_series(_csv(DATA / 'equity.csv'), 'hour', 'equity'),
        prior=_series(_csv(DOCS / 'prior_paper_run.csv'), 'hour', 'equity'),
        backtest=_series(_csv(DOCS / 'backtest_equity.csv'), 'date', 'equity'),
        open=[{k: p.get(k) for k in ('asset', 'side', 'opened', 'entry_px', 'last_mid', 'units', 'gross', 'fee',
                                     'slippage', 'funding')} for p in pf.get('positions', {}).values()],
        closed=_csv(DATA / 'positions.csv')[-40:],
        fills=_csv(DATA / 'fills.csv')[-40:],
        capital=pf.get('capital', 1000), equity=pf.get('equity'), peak=pf.get('peak'),
        started=state.get('started'), last_hour=state.get('last_hour'),
        leverage=float(os.getenv('ASHFALL_LEVERAGE', '2')),
    )
    html = TEMPLATE.replace('__DATA__', json.dumps(payload).replace('</', '<\\/'))
    out.mkdir(parents=True, exist_ok=True)
    (out / 'index.html').write_text(html, encoding='utf-8')
    here = Path(__file__).resolve().parent
    for icon in ('favicon.svg', 'apple-touch-icon.png'):                   # tab and home-screen icons
        (out / icon).write_bytes((here / icon).read_bytes())
    return out / 'index.html'


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Ashfall — paper trading on Phoenix perps</title>
<link rel="icon" href="favicon.svg" type="image/svg+xml"><link rel="apple-touch-icon" href="apple-touch-icon.png">
<style>
.viz-root{color-scheme:light;--surface-1:#ffffff;--surface-2:#f6f6f4;--text-primary:#191919;--text-secondary:#666666;
--grid:#e6e6e6;--series-1:#257de0;--good:#008a17;--critical:#d03b3b;--marker:#666666}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .viz-root{color-scheme:dark;--surface-1:#191919;
--surface-2:#222222;--text-primary:#efefef;--text-secondary:#9c9c9c;--grid:#333333;--series-1:#338ced;--good:#0aac23;--critical:#eb6263;--marker:#9c9c9c}}
body{margin:0;font:15px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
.viz-root{background:var(--surface-2);color:var(--text-primary);min-height:100vh;padding:28px 20px}
main{max-width:1040px;margin:0 auto}
h1{font-size:26px;margin:0 0 4px}h2{font-size:17px;margin:0 0 2px}
.sub{color:var(--text-secondary);margin:0 0 18px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin-bottom:18px}
.tile,.card{background:var(--surface-1);border-radius:10px;padding:14px 16px}
.tile .k{color:var(--text-secondary);font-size:13px}.tile .v{font-size:26px;font-weight:650;font-variant-numeric:tabular-nums}
.card{margin-bottom:16px}.note{color:var(--text-secondary);font-size:13px;margin:2px 0 8px}
svg{display:block;width:100%;height:auto;overflow:visible}
.axis text{fill:var(--text-secondary);font-size:11px}.grid line{stroke:var(--grid)}
.tip{position:fixed;pointer-events:none;background:var(--surface-1);border:1px solid var(--grid);border-radius:8px;
padding:6px 10px;font-size:13px;box-shadow:0 2px 8px rgba(0,0,0,.15);display:none}
.tip b{font-variant-numeric:tabular-nums}
table{width:100%;border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums}
th,td{text-align:right;padding:5px 6px;border-bottom:1px solid var(--grid)}th:first-child,td:first-child,th:nth-child(2),td:nth-child(2){text-align:left}
th{color:var(--text-secondary);font-weight:600}.pos{color:var(--good)}.neg{color:var(--critical)}
.empty{color:var(--text-secondary);font-size:13px}
</style></head>
<body><div class="viz-root"><main>
<h1>Ashfall</h1>
<p class="sub">Out-of-sample-validated trend-following + funding carry on Phoenix perps (Solana).
Paper trading: every rebalance is simulated against the live Phoenix order book with Phoenix fees and funding.
No wallet, no keys, no orders sent.</p>
<div class="tiles" id="tiles"></div>
<div class="card"><h2>Live paper run on Phoenix prices</h2><p class="note" id="live-note"></p><div id="live"></div></div>
<div class="card"><h2>First paper run (Nov 15 → Dec 7, 2026, marked on Binance prices)</h2>
<p class="note">Same strategy and sizing; costs modelled (0.035% taker + 0.02% slippage) and real funding.</p><div id="prior"></div></div>
<div class="card"><h2>Backtest 2020 → today (log scale, 2x, costs and funding included)</h2>
<p class="note">Rules chosen on 2020–2023 only; the shaded area (2024 onward) is out-of-sample validation.</p><div id="bt"></div></div>
<div class="card"><h2>Open positions</h2><p class="note" id="open-note"></p><div id="open"></div></div>
<div class="card"><h2>Closed positions</h2><div id="closed"></div></div>
<div class="card"><h2>Latest simulated fills (Phoenix order book)</h2><div id="fills"></div></div>
<div class="tip" id="tip"></div>
</main></div>
<script>
const D=__DATA__;
const fmt$=v=>{const a=Math.abs(v).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});return (v<0&&a!=='0.00'?'-$':'$')+a};
const pct=v=>{const t=Math.abs(v*100).toFixed(1);return (t==='0.0'?'':v>0?'+':'-')+t+'%'};
function niceTicks(a,b,n){const span=b-a,raw=span/n,mag=10**Math.floor(Math.log10(raw)),f=raw/mag;
 const step=(f<1.5?1:f<3?2:f<7?5:10)*mag,out=[];for(let v=Math.ceil(a/step)*step;v<=b+1e-9;v+=step)out.push(+v.toFixed(10));return out}
const SVG_TAGS=new Set(['svg','g','line','path','rect','circle','text']);
function el(tag,attrs,parent,text){const e=SVG_TAGS.has(tag)?document.createElementNS('http://www.w3.org/2000/svg',tag):document.createElement(tag);
 for(const k in attrs||{})e.setAttribute(k,attrs[k]);if(text!==undefined)e.textContent=text;if(parent)parent.appendChild(e);return e}
const size=r=>Math.abs(r.units*r.last_mid);
const GROSS=D.open.reduce((s,r)=>s+size(r),0),NET=D.open.reduce((s,r)=>s+r.units*r.last_mid,0);
function tiles(){const t=document.getElementById('tiles');const eq=D.equity,cap=D.capital;
 const prior=D.prior.length?D.prior[D.prior.length-1][1]:null;
 const items=[['Live paper equity',eq!=null?fmt$(eq):'starting…'],[eq!=null?`In positions now (${(GROSS/eq).toFixed(2)}x equity)`:'In positions now',eq!=null?fmt$(GROSS):'—'],
 ['Live return',eq!=null?pct(eq/cap-1):'—'],
 ['Drawdown from peak',eq!=null?pct(eq/D.peak-1):'—'],['First run (3 weeks)',prior?pct(prior/1000-1):'—']];
 for(const [k,v] of items){const d=el('div',{class:'tile'},t);el('div',{class:'k'},d,k);el('div',{class:'v'},d,v)}}
function line(id,pts,opts){const host=document.getElementById(id);if(pts.length<2){el('p',{class:'empty'},host,
 pts.length?`First hour recorded (${fmt$(pts[0][1])}); the curve appears after the second hour.`:'No data yet.');return}
 const W=1000,H=opts.h||260,m={l:64,r:16,t:10,b:26};const xs=pts.map(p=>new Date(p[0].replace(' ','T')+(p[0].length>10?'Z':'T00:00:00Z')).getTime());
 const ys=pts.map(p=>p[1]);const ty=opts.log?Math.log10:(v=>v);let y0=Math.min(...ys.map(ty)),y1=Math.max(...ys.map(ty));const pad=(y1-y0)*0.08||1;y0-=pad;y1+=pad;
 const X=t=>m.l+(t-xs[0])/(xs[xs.length-1]-xs[0]||1)*(W-m.l-m.r),Y=v=>m.t+(1-(ty(v)-y0)/(y1-y0))*(H-m.t-m.b);
 const svg=el('svg',{viewBox:`0 0 ${W} ${H}`,role:'img','aria-label':opts.label},host);
 if(opts.shadeFrom){const s=new Date(opts.shadeFrom).getTime();if(s>xs[0])el('rect',{x:X(s),y:m.t,width:W-m.r-X(s),height:H-m.t-m.b,fill:'var(--grid)',opacity:.45},svg)}
 const g=el('g',{class:'grid axis'},svg);const ticks=opts.log?[1,2,5,10,20,50,100].filter(v=>ty(v)>=y0&&ty(v)<=y1):niceTicks(y0,y1,4);
 for(const v of ticks){const yv=opts.log?v:v;const yy=opts.log?Y(v):m.t+(1-(v-y0)/(y1-y0))*(H-m.t-m.b);el('line',{x1:m.l,x2:W-m.r,y1:yy,y2:yy},g);
  el('text',{x:m.l-8,y:yy+4,'text-anchor':'end'},g,opts.log?(v+'x'):'$'+v.toLocaleString('en-US'))}
 const n=6;for(let i=0;i<=n;i++){const t=xs[0]+(xs[xs.length-1]-xs[0])*i/n;el('text',{x:X(t),y:H-6,'text-anchor':'middle'},g,
  new Date(t).toLocaleDateString('en-US',opts.long?{year:'numeric',month:'short'}:{month:'short',day:'numeric'}))}
 if(opts.base){const yy=opts.log?Y(opts.base):Y(opts.base);el('line',{x1:m.l,x2:W-m.r,y1:yy,y2:yy,stroke:'var(--marker)','stroke-dasharray':'3 4'},svg)}
 el('path',{d:pts.map((p,i)=>(i?'L':'M')+X(xs[i]).toFixed(1)+','+Y(p[1]).toFixed(1)).join(''),fill:'none',stroke:'var(--series-1)','stroke-width':2,'stroke-linejoin':'round'},svg);
 const hair=el('line',{y1:m.t,y2:H-m.b,stroke:'var(--marker)','stroke-width':1,visibility:'hidden'},svg);
 const dot=el('circle',{r:4,fill:'var(--series-1)',stroke:'var(--surface-1)','stroke-width':2,visibility:'hidden'},svg);
 const tip=document.getElementById('tip');
 svg.addEventListener('pointermove',ev=>{const r=svg.getBoundingClientRect();const x=(ev.clientX-r.left)/r.width*W;let lo=0,hi=xs.length-1;
  const t=xs[0]+(x-m.l)/(W-m.l-m.r)*(xs[xs.length-1]-xs[0]);while(hi-lo>1){const mid=(lo+hi)>>1;if(xs[mid]<t)lo=mid;else hi=mid}
  const i=Math.abs(xs[lo]-t)<Math.abs(xs[hi]-t)?lo:hi;hair.setAttribute('x1',X(xs[i]));hair.setAttribute('x2',X(xs[i]));hair.setAttribute('visibility','visible');
  dot.setAttribute('cx',X(xs[i]));dot.setAttribute('cy',Y(pts[i][1]));dot.setAttribute('visibility','visible');
  tip.replaceChildren();const b=document.createElement('b');b.textContent=opts.log?pts[i][1].toFixed(2)+'x':fmt$(pts[i][1]);tip.appendChild(b);
  const s=document.createElement('div');s.textContent=pts[i][0];s.style.color='var(--text-secondary)';tip.appendChild(s);
  tip.style.display='block';tip.style.left=(ev.clientX+14)+'px';tip.style.top=(ev.clientY-10)+'px'});
 svg.addEventListener('pointerleave',()=>{hair.setAttribute('visibility','hidden');dot.setAttribute('visibility','hidden');tip.style.display='none'})}
function table(id,rows,cols){const host=document.getElementById(id);if(!rows.length){el('p',{class:'empty'},host,'None yet.');return}
 const t=el('table',{},host),h=el('tr',{},el('thead',{},t));for(const c of cols)el('th',{},h,c[0]);const b=el('tbody',{},t);
 for(const r of rows.slice().reverse()){const tr=el('tr',{},b);for(const c of cols){const v=c[1](r);const td=el('td',{},tr,v.text??v);if(v.cls)td.className=v.cls}}}
const money=v=>{v=+v;return{text:fmt$(v),cls:v>0.005?'pos':v<-0.005?'neg':''}};const px=v=>(+v).toPrecision(5);
tiles();
document.getElementById('live-note').textContent=D.started?`Started ${D.started} UTC with ${fmt$(D.capital)}; last update ${D.last_hour} UTC.`:'Waiting for the first hour.';
line('live',D.live,{label:'Live paper equity',base:D.capital});
line('prior',D.prior,{label:'First paper run equity',base:1000});
line('bt',D.backtest,{label:'Backtest equity, log scale',log:true,long:true,h:300,shadeFrom:'2024-01-01',base:1});
if(D.equity!=null)document.getElementById('open-note').textContent=
 `Paper money: ${fmt$(D.equity)} of equity. ${D.open.length} positions hold ${fmt$(GROSS)} in total (${(GROSS/D.equity).toFixed(2)}x equity; `+
 `${NET<0?'net short':'net long'} ${fmt$(Math.abs(NET))}). Size = units × mark; each target is a share of equity, capped at ${D.leverage}x gross.`;
table('open',D.open,[['Asset',r=>r.asset],['Side',r=>r.side],['Opened',r=>r.opened],['Size',r=>fmt$(size(r))],
 ['% equity',r=>(size(r)/D.equity*100).toFixed(1)+'%'],['Entry',r=>px(r.entry_px)],['Mark',r=>px(r.last_mid)],
 ['Gross',r=>money(r.gross)],['Fees',r=>money(r.fee)],['Slippage',r=>money(r.slippage)],['Funding',r=>money(r.funding)],
 ['Net',r=>money(r.gross+r.fee+r.slippage+r.funding)]]);
table('closed',D.closed,[['Asset',r=>r.asset],['Side',r=>r.side],['Opened',r=>r.opened],['Closed',r=>r.closed],['Max size',r=>r.max_notional!=null&&r.max_notional!==''?fmt$(+r.max_notional):'—'],['Entry',r=>px(r.entry_px)],
 ['Exit',r=>px(r.exit_px)],['Gross',r=>money(r.gross)],['Fees',r=>money(r.fee)],['Slippage',r=>money(r.slippage)],['Funding',r=>money(r.funding)],['Net',r=>money(r.net)]]);
table('fills',D.fills,[['Hour',r=>r.hour],['Asset',r=>r.asset],['Side',r=>r.side],['Fill',r=>px(r.avg_px)],['Mid',r=>px(r.mid)],
 ['Notional',r=>fmt$(+r.notional)],['Fee',r=>fmt$(+r.fee)],['Slippage',r=>fmt$(+r.slippage)]]);
</script></body></html>
"""

if __name__ == '__main__':
    print('wrote', build())
