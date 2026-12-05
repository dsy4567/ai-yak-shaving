#!/usr/bin/env python3
"""Build a self-contained timeline page: rpi-logs/timeline.html

Three views, all built from the corrected timeline:

  1. 日历热力图 —— 每天的播放量（含无数据月份的空洞）
  2. 时段 × 月 热力图 —— 24 小时分布怎么随月份变化
  3. 每月数据可信度 —— jumped / synced / stale 三类 run 的播放占比

纯 HTML+CSS，无外部依赖，直接双击打开。
"""
import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path("/home/dsy/Projects/temp/music-taste")
OUT = ROOT / "rpi-logs"


def load_segments():
    seg = {}
    for line in open(OUT / "runs_timed.jsonl", encoding="utf-8"):
        r = json.loads(line)
        if not r.get("nominal_start"):
            continue
        seg[r["run_id"]] = (datetime.fromisoformat(r["nominal_start"]),
                            [(s["from_ms"], s["offset_s"]) for s in (r.get("segments") or [])],
                            r["state"])
    return seg


def real_time(seg, run, ms):
    base, pts, state = seg[run]
    off = 0
    for from_ms, offset_s in pts:
        if ms >= from_ms:
            off = offset_s
    return base + timedelta(milliseconds=ms, seconds=off), state


def main():
    seg = load_segments()
    daily = Counter()
    hourly = defaultdict(Counter)          # month -> hour
    states = defaultdict(Counter)          # month -> state

    for line in open(OUT / "actions.jsonl", encoding="utf-8"):
        a = json.loads(line)
        if a["action"] != "play_track":
            continue
        t, st = real_time(seg, a["run"], a["t_ms"])
        daily[t.strftime("%Y-%m-%d")] += 1
        hourly[t.strftime("%Y-%m")][t.hour] += 1
        states[t.strftime("%Y-%m")][st] += 1

    months = sorted({k[:7] for k in daily})
    max_day = max(daily.values())
    grid = {m: (month_grid(m, daily) if any(k.startswith(m) for k in daily) else None)
            for m in months}
    months_all = list(month_range(months[0], months[-1]))

    html = TEMPLATE.replace("__DAILY__", json.dumps(daily, ensure_ascii=False))
    html = html.replace("__GRID__", json.dumps(grid, ensure_ascii=False))
    html = html.replace("__MONTHS__", json.dumps(months_all))
    html = html.replace("__HOURLY__", json.dumps({k: [v.get(h, 0) for h in range(24)]
                                                  for k, v in hourly.items()}, ensure_ascii=False))
    html = html.replace("__STATES__", json.dumps({k: dict(v) for k, v in states.items()},
                                                 ensure_ascii=False))
    html = html.replace("__MAXDAY__", str(max_day))
    html = html.replace("__TOTAL__", f"{sum(daily.values()):,}")
    (OUT / "timeline.html").write_text(html, encoding="utf-8")
    print(f"days={len(daily)} months={len(months)} plays={sum(daily.values())} "
          f"max_day={max_day} -> {OUT/'timeline.html'}")


def daily_dates(daily):
    return [datetime.strptime(k, "%Y-%m-%d") for k in daily]


def month_range(a, b):
    y, m = int(a[:4]), int(a[5:7])
    ey, em = int(b[:4]), int(b[5:7])
    while (y, m) <= (ey, em):
        yield f"{y:04d}-{m:02d}"
        m += 1
        if m == 13:
            y, m = y + 1, 1


def month_grid(month, daily):
    """List of 42 cells (6 weeks x 7 days): day-of-month int or 0."""
    y, m = int(month[:4]), int(month[5:7])
    first = datetime(y, m, 1)
    lead = (first.weekday() + 1) % 7          # Monday=1 ... Sunday=0 -> Sunday first
    days = [(datetime(y, m, 1) + timedelta(days=i)).day
            for i in range((datetime(y + (m == 12), m % 12 + 1, 1) - first).days)]
    cells = [0] * lead + days
    cells += [0] * (42 - len(cells))
    return cells


TEMPLATE = """<!doctype html>
<html lang="zh"><head><meta charset="utf-8">
<title>rpi-tools 听歌时间轴</title>
<style>
  :root{--bg:#0f1216;--panel:#171b21;--fg:#e6e9ef;--dim:#8b93a1;--ink:#2f6feb;}
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--fg);
       font:14px/1.6 -apple-system,"PingFang SC","Noto Sans CJK SC",sans-serif;padding:28px}
  h1{font-size:20px;margin:0 0 4px}
  h2{font-size:15px;margin:34px 0 10px;color:var(--dim);font-weight:600;letter-spacing:.04em}
  .sub{color:var(--dim);font-size:13px;margin-bottom:22px}
  .wrap{max-width:1180px;margin:0 auto}
  .cal{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:14px}
  .m{background:var(--panel);border-radius:8px;padding:8px 9px 9px}
  .m .t{font-size:11px;color:var(--dim);margin-bottom:5px;display:flex;justify-content:space-between}
  .g{display:grid;grid-template-columns:repeat(7,1fr);gap:2px}
  .c{aspect-ratio:1;border-radius:2px;background:#20252c}
  .c.p{outline:1px solid #3a4350}
  .empty{opacity:.35}
  .hm{display:grid;grid-template-columns:64px repeat(24,1fr);gap:2px;align-items:center}
  .hm .lb{font-size:10px;color:var(--dim);text-align:right;padding-right:6px}
  .hm .hd{font-size:9px;color:var(--dim);text-align:center}
  .cell{height:15px;border-radius:2px;background:#20252c}
  .stk{display:flex;align-items:center;gap:8px;margin-bottom:3px}
  .stk .lb{font-size:10px;color:var(--dim);width:56px;text-align:right}
  .bar{flex:1;height:14px;display:flex;border-radius:2px;overflow:hidden;background:#20252c}
  .bar i{display:block;height:100%}
  .lg{display:flex;gap:16px;font-size:12px;color:var(--dim);margin-bottom:12px}
  .lg b{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:5px}
  footer{margin-top:40px;color:var(--dim);font-size:12px}
  code{background:#20252c;padding:1px 5px;border-radius:3px}
</style></head><body><div class="wrap">
<h1>rpi-tools 听歌时间轴</h1>
<div class="sub">__TOTAL__ 次播放 · 全部时间已按时钟跳变校正 · 单日最高 __MAXDAY__ 次</div>

<h2>1 · 日历热力图（每格 = 一天，颜色深浅 = 播放次数）</h2>
<div class="cal" id="cal"></div>

<h2>2 · 时段 × 月（一行一个月，横向 0–23 点）</h2>
<div class="hm" id="hm"></div>

<h2>3 · 每月数据可信度（播放量按 run 的时间状态分）</h2>
<div class="lg"><span><b style="background:#2f6feb"></b>精确（检测到跳变）</span>
<span><b style="background:#2f9e6f"></b>中等（有网未跳变）</span>
<span><b style="background:#6b5bd2"></b>只有区间</span></div>
<div id="st"></div>

<footer>数据：<code>rpi-logs/actions.jsonl</code> + <code>runs_timed.jsonl</code>；
生成：<code>scripts/make_viz.py</code>。空白月份代表当日志缺失，不是零播放。</footer>
</div>
<script>
const DAILY=__DAILY__, GRID=__GRID__, MONTHS=__MONTHS__, HOURLY=__HOURLY__, STATES=__STATES__;
const MAXD=__MAXDAY__;
const color=v=>{ if(!v) return '#20252c';
  const t=Math.min(1,Math.pow(v/MAXD,0.45));
  const r=Math.round(24+t*231), g=Math.round(29+t*82), b=Math.round(36+t*196);
  return `rgb(${r},${g},${b})`; };
// 1 日历
const cal=document.getElementById('cal');
for(const m of MONTHS){
  const d=document.createElement('div'); d.className='m';
  const cells=GRID[m];
  if(!cells){ d.classList.add('empty'); d.innerHTML=`<div class="t"><span>${m}</span><span>无数据</span></div>`; cal.appendChild(d); continue; }
  const tot=cells.reduce((s,v)=>s+(v? (DAILY[m+'-'+String(v).padStart(2,'0')]||0):0),0);
  d.innerHTML=`<div class="t"><span>${m}</span><span>${tot}</span></div>`;
  const g=document.createElement('div'); g.className='g';
  for(const v of cells){
    const c=document.createElement('div'); c.className='c';
    if(v){ const k=m+'-'+String(v).padStart(2,'0'); const n=DAILY[k]||0;
      c.style.background=color(n); c.className+=' p'; c.title=`${k}  ${n} 次`; }
    g.appendChild(c);
  }
  d.appendChild(g); cal.appendChild(d);
}
// 2 时段 x 月
const hm=document.getElementById('hm');
hm.innerHTML='<div></div>'+[...Array(24)].map((_,h)=>`<div class="hd">${h}</div>`).join('');
let hmax=0; for(const m in HOURLY) for(const v of HOURLY[m]) hmax=Math.max(hmax,v);
for(const m of MONTHS){
  const row=HOURLY[m];
  const lb=document.createElement('div'); lb.className='lb'; lb.textContent=m; hm.appendChild(lb);
  if(!row){ for(let h=0;h<24;h++){ const c=document.createElement('div'); c.className='cell'; hm.appendChild(c);} continue; }
  for(let h=0;h<24;h++){
    const c=document.createElement('div'); c.className='cell';
    const t=Math.pow((row[h]||0)/hmax,0.45);
    c.style.background=`rgb(${Math.round(24+t*231)},${Math.round(29+t*82)},${Math.round(36+t*196)})`;
    c.title=`${m} ${h}时  ${row[h]} 次`; hm.appendChild(c);
  }
}
// 3 可信度
const st=document.getElementById('st');
const COL={jumped:'#2f6feb',synced:'#2f9e6f',stale:'#6b5bd2'};
for(const m of MONTHS){
  const s=STATES[m]||{}; const tot=Object.values(s).reduce((a,b)=>a+b,0);
  const row=document.createElement('div'); row.className='stk';
  row.innerHTML=`<div class="lb">${m}</div><div class="bar">`+
    ['jumped','synced','stale'].map(k=>`<i style="width:${tot?(s[k]||0)/tot*100:0}%;background:${COL[k]}" title="${k} ${s[k]||0}"></i>`).join('')+
    `</div><div class="lb" style="width:56px;text-align:left">${tot||'—'}</div>`;
  st.appendChild(row);
}
</script></body></html>
"""

if __name__ == "__main__":
    main()
