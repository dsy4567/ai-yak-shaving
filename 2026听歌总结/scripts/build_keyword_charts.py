#!/usr/bin/env python3
"""生成歌词关键词月度占比的可视化图表页（自包含 HTML，ECharts CDN）。

输入：
- data/lyrics/monthly_keyword_shares.csv  月度 × 类别占比长表
- data/lyrics/song_categories.csv         歌级命中表（含月度播放）
- data/song_month_plays.csv               歌曲 × 月度播放

输出：图表-歌词关键词月度占比.html
"""
import csv
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / 'data'
OUT = BASE / '图表-歌词关键词月度占比.html'

MONTHS = [f'2026-{m:02d}' for m in range(1, 13)]
MONTH_LABELS = [f'{m}月' for m in range(1, 13)]

# ---- 读月度占比长表 ----
shares = {}   # cat -> [12 个 share（0-1），7/8 月为 None]
cats_order = []
for r in csv.DictReader(open(DATA / 'lyrics' / 'monthly_keyword_shares.csv')):
    c = r['category']
    if c not in shares:
        shares[c] = [None] * 12
        cats_order.append(c)
    v = r['share']
    shares[c][MONTHS.index(r['month'])] = round(float(v) * 100, 1) if v else None

# ---- 读歌级表算覆盖（命中/未命中/无歌词） ----
plays = {r['song_id']: r for r in csv.DictReader(open(DATA / 'song_month_plays.csv')) if r['song_id']}
song_cats = {}
has_lyric = set()
for r in csv.DictReader(open(DATA / 'lyrics' / 'song_categories.csv')):
    song_cats[r['song_id']] = r['cats']
    if r['has_lyric'] == '1':
        has_lyric.add(r['song_id'])

cov_hit = [0] * 12
cov_nohit = [0] * 12
cov_nolyric = [0] * 12
for sid, p in plays.items():
    for i, m in enumerate(MONTHS):
        n = int(p[m])
        if not n:
            continue
        if sid in has_lyric and song_cats.get(sid):
            cov_hit[i] += n
        elif sid in has_lyric:
            cov_nohit[i] += n
        else:
            cov_nolyric[i] += n

# ---- 考前/考后均值（考前=1-5月，6月样本太小不入均值；考后=9-12月） ----
def mean(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 1) if xs else None

pre_post = []
for c in cats_order:
    vals = shares[c]
    pre = mean(vals[0:5])
    post = mean(vals[8:12])
    pre_post.append((c, pre, post, (round(post - pre, 1) if pre is not None and post is not None else None)))
pre_post.sort(key=lambda x: -(x[3] if x[3] is not None else -99))

# 热力图行按全年均值降序
cats_by_avg = sorted(cats_order, key=lambda c: -(mean(shares[c]) or 0))

# ---- 对照实验数据（analyze_word_freq_compare.py 产出） ----
cat_comp = list(csv.DictReader(open(DATA / 'lyrics' / 'category_compare.csv')))
cat_strat = list(csv.DictReader(open(DATA / 'lyrics' / 'category_compare_stratified.csv')))
words_all = list(csv.DictReader(open(DATA / 'lyrics' / 'word_freq_compare.csv')))
featA = sorted([r for r in words_all if r['tag'] == 'A特征'], key=lambda r: -float(r['log2ratio']))[:15]
featB = sorted([r for r in words_all if r['tag'] == 'B1特征'], key=lambda r: float(r['log2ratio']))[:15]
# CSV 里 log2ratio 列名统一为 log2ratio（JS 侧用 log2r 字段）
for r in featA + featB:
    r['log2r'] = r['log2ratio']

chart_data = {
    'months': MONTH_LABELS,
    'cats': cats_order,
    'heatCats': cats_by_avg,
    'shares': {c: shares[c] for c in cats_order},
    'coverage': {'hit': cov_hit, 'nohit': cov_nohit, 'nolyric': cov_nolyric},
    'prePost': [{'cat': c, 'pre': p, 'post': q, 'delta': d} for c, p, q, d in pre_post],
    'catCompare': cat_comp,
    'catStrat': cat_strat,
    'featA': featA,
    'featB': featB,
}

HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>2026 歌词关键词月度占比</title>
<script src="https://cdn.jsdelivr.net/npm/echarts@5.5.0/dist/echarts.min.js"></script>
<style>
  :root { --bg:#0f1115; --card:#171a21; --fg:#e8eaf0; --sub:#9aa3b2; --line:#2a2f3a;
          --accent:#5b8cff; --warm:#ff9f6e; }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { background: var(--bg); color: var(--fg); font-family: "PingFang SC","Microsoft YaHei","Noto Sans CJK SC",sans-serif; padding: 28px 4vw 60px; }
  h1 { font-size: 22px; margin-bottom: 6px; }
  .sub { color: var(--sub); font-size: 13px; line-height: 1.7; margin-bottom: 24px; }
  .sub b { color: var(--fg); }
  .card { background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 18px 18px 8px; margin-bottom: 22px; }
  .card h2 { font-size: 15px; margin-bottom: 4px; }
  .card .note { color: var(--sub); font-size: 12px; margin-bottom: 8px; line-height: 1.6; }
  .chart { width: 100%; height: 520px; }
  .chart.small { height: 420px; }
  .tag { display:inline-block; background:#233047; color:#9fc0ff; border-radius:4px; padding:1px 8px; font-size:12px; margin-right:6px;}
  .footer { color: var(--sub); font-size: 12px; line-height: 1.8; margin-top: 30px; }
  a { color: var(--accent); }
</style>
</head>
<body>
<h1>2026 年歌词关键词月度占比</h1>
<div class="sub">
  <span class="tag">15 类 · 歌级二值命中</span><span class="tag">播放加权</span><span class="tag">精确词匹配</span>
  数据截止 <b>2026-12-20</b> · 有效播放 <b>13,634 次 / 3,538 首</b>（空 song_id 假桶 2,744 次已剔除）
  · 多标签占比加总可 &gt;100% · <b>7–8 月无逐条数据</b>（仅锚点粗估，标 S2）<br>
  口径详见 <a href="报告-歌词关键词月度占比.md">报告-歌词关键词月度占比.md</a> ·
  词表与计算见 <a href="scripts/analyze_lyric_keywords.py">analyze_lyric_keywords.py</a>
</div>

<div class="card">
  <h2>① 全类别 × 月份热力图</h2>
  <div class="note">行按全年均值降序；空白 = 无逐条数据（7–8 月）。颜色越深占比越高。</div>
  <div id="heat" class="chart" style="height:640px"></div>
</div>

<div class="card">
  <h2>② 重点类别月度趋势</h2>
  <div class="note">8 条关键线：考后转向相关（记忆/失去/思念/成长/梦境）+ 底色类（时间/光暗）+ 自由远方。点击图例可开关。</div>
  <div id="trend" class="chart"></div>
</div>

<div class="card">
  <h2>③ 考前（1–5 月均值）vs 考后（9–12 月均值）</h2>
  <div class="note">按差值降序。6 月因样本过小（251 次）不入均值。</div>
  <div id="prepost" class="chart small"></div>
</div>

<div class="card">
  <h2>④ 每月播放覆盖构成</h2>
  <div class="note">每月有效播放 = 命中≥1类 + 有歌词未命中 + 无歌词（多为纯音乐）。12 月无歌词占比 24.3% 为全年最高。</div>
  <div id="cover" class="chart small"></div>
</div>

<div class="card">
  <h2>⑤ 词频对照：2026 实际听的（A）vs 未播放库存（B1）vs 全部库存（B0）—— 15 类 DF 占比</h2>
  <div class="note">歌级文档频口径（不按播放加权）；三系列并列，按 A−B1 差值降序。数据来自 <a href="报告-歌词词频对照实验.md">对照实验报告</a>。</div>
  <div id="catcmp" class="chart" style="height:520px"></div>
</div>

<div class="card">
  <h2>⑥ 特征词对照（log2 比值比，DF≥40 联合过滤）</h2>
  <div class="note">蓝 = A 特征词（实际听的歌更常用，词长即 log2 倍差）；橙 = B1 特征词（库存特有，多为未播放日语歌的汉字词）。</div>
  <div id="feat" class="chart" style="height:760px"></div>
</div>

<div class="card">
  <h2>⑦ 语言分层对照：A中文 vs B1中文 vs B1日语 —— 「全面抬升」的主因验证</h2>
  <div class="note">按含假名行占比 ≥15% 判定日语歌（A 中文 2,511 / 日语 533；B1 中文 2,149 / 日语 696）。B1 日语档（灰）命中率趋近零且占比更高，稀释了 B1；剔除后 A中文 仍 14 类正差（词表内生偏差 + VC 歌词密度），古风意象持平。详见 <a href="报告-歌词词频对照实验.md">对照实验报告 §3.1</a>。</div>
  <div id="strat" class="chart" style="height:520px"></div>
</div>

<div class="footer">
  局限：关键词 ≠ 情绪；类别占比变化可能是曲风切换而非心情变化；多义词不做歧义消解；词表为 v0.1。
  与行为证据（单曲循环、复听报告）互读更可靠。
</div>

<script>
const D = __DATA__;
const FG = '#e8eaf0', SUB = '#9aa3b2', LINE = '#2a2f3a';
const axis = { axisLine:{lineStyle:{color:LINE}}, axisLabel:{color:SUB}, splitLine:{lineStyle:{color:'#1c2029'}} };
const tooltip = { trigger:'axis', backgroundColor:'#1b1f27', borderColor:LINE, textStyle:{color:FG, fontSize:12} };

// ① 热力图
const heatData = [];
D.heatCats.forEach((c, i) => D.shares[c].forEach((v, j) => { if (v !== null) heatData.push([j, i, v]); }));
echarts.init(document.getElementById('heat')).setOption({
  tooltip: { position:'top', backgroundColor:'#1b1f27', borderColor:LINE, textStyle:{color:FG, fontSize:12},
    formatter: p => `${D.heatCats[p.value[1]]}<br>${D.months[p.value[0]]}：<b>${p.value[2]}%</b>` },
  grid: { left: 90, right: 20, top: 10, bottom: 60 },
  xAxis: { type:'category', data: D.months, ...axis, splitArea:{show:true, areaStyle:{color:['#151820','#171a21']}} },
  yAxis: { type:'category', data: D.heatCats, ...axis, inverse: true, axisLabel:{color:FG, fontSize:12} },
  visualMap: { min: 10, max: 85, calculable: true, orient:'horizontal', left:'center', bottom: 0,
    textStyle:{color:SUB}, inRange:{ color:['#1d2a4a','#3b5fc0','#6fa8ff','#ffd166','#ff6b6b'] } },
  series: [{ type:'heatmap', data: heatData, label:{ show:true, color:'#0f1115', fontSize:10, formatter: p => p.value[2].toFixed(1) },
    itemStyle:{ borderRadius:3, borderColor:'#0f1115', borderWidth:1 },
    emphasis:{ itemStyle:{ shadowBlur:8, shadowColor:'rgba(0,0,0,0.5)' } } }]
});

// ② 趋势线
const TREND = ['时间与存在','光与暗','记忆与遗忘','失去与告别','思念与羁绊','梦境与幻想','少年与成长','自由与远方'];
const COLORS = ['#8fa7ff','#ff8fab','#ffd166','#ff6b6b','#c792ea','#6fe7dd','#a2e05a','#ff9f6e'];
echarts.init(document.getElementById('trend')).setOption({
  tooltip, legend: { top: 0, textStyle:{color:SUB, fontSize:12}, itemWidth:14 },
  grid: { left: 50, right: 30, top: 40, bottom: 60 },
  xAxis: { type:'category', data: D.months, ...axis, boundaryGap:false },
  yAxis: { type:'value', min: 10, max: 85, ...axis, axisLabel:{color:SUB, formatter:'{value}%'} },
  series: TREND.map((c, i) => ({
    name: c, type:'line', smooth:true, symbolSize:6,
    data: D.shares[c], connectNulls: false,
    lineStyle:{ width: 2.5, color: COLORS[i] }, itemStyle:{ color: COLORS[i] },
    markArea: i === 0 ? { silent:true, itemStyle:{color:'rgba(255,159,110,0.07)'},
      label:{color:'#ff9f6e', fontSize:11, position:'insideTop'},
      data: [[{name:'空档期（无逐条数据，S2）', xAxis:'7月'},{xAxis:'8月'}]] } : undefined
  }))
});

// ③ 考前 vs 考后
const pp = D.prePost;
echarts.init(document.getElementById('prepost')).setOption({
  tooltip: { trigger:'axis', backgroundColor:'#1b1f27', borderColor:LINE, textStyle:{color:FG, fontSize:12},
    formatter: ps => ps.map(p => `${p.seriesName}：<b>${p.value}%</b>`).join('<br>') + `<br>差值：<b>${pp[p[0].dataIndex].delta > 0 ? '+' : ''}${pp[p[0].dataIndex].delta}%</b>` },
  legend: { top: 0, textStyle:{color:SUB} },
  grid: { left: 90, right: 40, top: 30, bottom: 30 },
  xAxis: { type:'value', ...axis, axisLabel:{color:SUB, formatter:'{value}%'} },
  yAxis: { type:'category', data: pp.map(x => x.cat), ...axis, axisLabel:{color:FG}, inverse: true },
  series: [
    { name:'考前 1–5月', type:'bar', data: pp.map(x => x.pre), itemStyle:{color:'#4c6ef5', borderRadius:[3,3,0,0]}, barGap:'20%' },
    { name:'考后 9–12月', type:'bar', data: pp.map(x => x.post), itemStyle:{color:'#ff9f6e', borderRadius:[3,3,0,0]} }
  ]
});

// ④ 覆盖构成
echarts.init(document.getElementById('cover')).setOption({
  tooltip: { ...tooltip, formatter: params =>
    (Array.isArray(params) ? params : [params]).map(p => `${p.marker}${p.seriesName}：<b>${p.value} 次</b>`).join('<br>') },
  legend: { top: 0, textStyle:{color:SUB} },
  grid: { left: 50, right: 30, top: 30, bottom: 40 },
  xAxis: { type:'category', data: D.months, ...axis },
  yAxis: { type:'value', ...axis, axisLabel:{color:SUB} },
  series: [
    { name:'命中≥1类', type:'bar', stack:'a', data: D.coverage.hit, itemStyle:{color:'#5b8cff'} },
    { name:'有歌词未命中', type:'bar', stack:'a', data: D.coverage.nohit, itemStyle:{color:'#3a4152'} },
    { name:'无歌词（纯音乐为主）', type:'bar', stack:'a', data: D.coverage.nolyric, itemStyle:{color:'#8b5e5e'} }
  ]
});

// ⑤ 类别对照（A vs B1，按差值降序）
const CC = D.catCompare.map(r => ({...r, a:+r.rateA, b1:+r.rateB1, b0:+r.rateB0, d:+r.diff_A_B1}));
echarts.init(document.getElementById('catcmp')).setOption({
  tooltip: { trigger:'axis', backgroundColor:'#1b1f27', borderColor:LINE, textStyle:{color:FG, fontSize:12},
    formatter: ps => ps.map(p => `${p.seriesName}：<b>${p.value}%</b>`).join('<br>') +
      `<br>A−B1 差值：<b>${CC[ps[0].dataIndex].d > 0 ? '+' : ''}${CC[ps[0].dataIndex].d}%</b>` },
  legend: { top: 0, textStyle:{color:SUB} },
  grid: { left: 80, right: 40, top: 30, bottom: 20 },
  xAxis: { type:'value', ...axis, axisLabel:{color:SUB, formatter:'{value}%'} },
  yAxis: { type:'category', data: CC.map(r => r.category), ...axis, axisLabel:{color:FG}, inverse: true },
  series: [
    { name:'A 实际听的', type:'bar', data: CC.map(r => r.a), itemStyle:{color:'#5b8cff', borderRadius:[3,3,0,0]} },
    { name:'B1 未播放库存', type:'bar', data: CC.map(r => r.b1), itemStyle:{color:'#ff9f6e', borderRadius:[3,3,0,0]} },
    { name:'B0 全部库存', type:'bar', data: CC.map(r => r.b0), itemStyle:{color:'#8b8fa8', borderRadius:[3,3,0,0]} }
  ]
});

// ⑥ 特征词对照（单系列，按组着色；A 特征词在上、B1 在下）
const FA = D.featA.map(r => ({...r, v:+r.log2ratio})).sort((x, y) => y.v - x.v);
const FB = D.featB.map(r => ({...r, v:+r.log2ratio})).sort((x, y) => x.v - y.v);
const FEAT = [...FB.map(r => ({...r, g:'B1'})), ...FA.map(r => ({...r, g:'A'}))];
echarts.init(document.getElementById('feat')).setOption({
  tooltip: { trigger:'item', backgroundColor:'#1b1f27', borderColor:LINE, textStyle:{color:FG, fontSize:12},
    formatter: p => {
      const d = p.data;
      return `${d.word}<br>A：${d.dfA} 首（${(d.rateA*100).toFixed(1)}%）<br>B1：${d.dfB1} 首（${(d.rateB1*100).toFixed(1)}%）<br>B0：${d.dfB0} 首（${(d.rateB0*100).toFixed(1)}%）<br>log2 倍差：<b>${d.g === 'A' ? '+' : ''}${d.log2r}</b>（${d.g} 特征词，vs B1）`;
    } },
  grid: { left: 70, right: 50, top: 10, bottom: 20 },
  xAxis: { type:'value', ...axis, axisLabel:{color:SUB} },
  yAxis: { type:'category', data: FEAT.map(r => r.word), ...axis, axisLabel:{color:FG} },
  series: [{
    name:'log2 倍差', type:'bar',
    data: FEAT.map(r => ({
      value: Math.abs(r.v), word: r.word, g: r.g, log2r: r.log2r,
      dfA: +r.dfA, dfB1: +r.dfB1, dfB0: +r.dfB0, rateA: +r.rateA, rateB1: +r.rateB1, rateB0: +r.rateB0,
      itemStyle: { color: r.g === 'A' ? '#5b8cff' : '#ff9f6e', borderRadius:[0,3,3,0] }
    })),
    barCategoryGap: '40%'
  }]
});

// ⑦ 语言分层对照（A中文 / B1中文 / B1日语，按 |A−B1中文| 差值降序）
const ST = D.catStrat.map(r => ({...r, az:+r.rateA_zh, bz:+r.rateB1_zh, bj:+r.rateB1_ja, d:+r.diff_A_B1zh}));
echarts.init(document.getElementById('strat')).setOption({
  tooltip: { trigger:'axis', backgroundColor:'#1b1f27', borderColor:LINE, textStyle:{color:FG, fontSize:12},
    formatter: ps => ps.map(p => `${p.marker}${p.seriesName}：<b>${p.value}%</b>`).join('<br>') +
      `<br>A−B1中文 差值：<b>${ST[ps[0].dataIndex].d > 0 ? '+' : ''}${ST[ps[0].dataIndex].d}%</b>` },
  legend: { top: 0, textStyle:{color:SUB} },
  grid: { left: 80, right: 40, top: 30, bottom: 20 },
  xAxis: { type:'value', ...axis, axisLabel:{color:SUB, formatter:'{value}%'} },
  yAxis: { type:'category', data: ST.map(r => r.category), ...axis, axisLabel:{color:FG}, inverse: true },
  series: [
    { name:'A 中文', type:'bar', data: ST.map(r => r.az), itemStyle:{color:'#5b8cff', borderRadius:[3,3,0,0]} },
    { name:'B1 中文', type:'bar', data: ST.map(r => r.bz), itemStyle:{color:'#ff9f6e', borderRadius:[3,3,0,0]} },
    { name:'B1 日语（稀释源）', type:'bar', data: ST.map(r => r.bj), itemStyle:{color:'#8b8fa8', borderRadius:[3,3,0,0]} }
  ]
});

window.addEventListener('resize', () => {
  document.querySelectorAll('.chart, #heat').forEach(el => {
    const inst = echarts.getInstanceByDom(el); if (inst) inst.resize();
  });
});
</script>
</body>
</html>
"""

html = HTML.replace('__DATA__', json.dumps(chart_data, ensure_ascii=False))
OUT.write_text(html, encoding='utf-8')
print(f'已生成 {OUT}（{len(html)//1024} KB）')
print('考前→考后 差值 top:', [(x['cat'], x['delta']) for x in chart_data['prePost'][:5]])
print('覆盖 hit/nohit/nolyric 合计:', sum(cov_hit), sum(cov_nohit), sum(cov_nolyric))
