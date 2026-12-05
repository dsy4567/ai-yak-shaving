#!/usr/bin/env python3
"""生成未归类专辑的交互勾选页 ip_candidates.html。

- 标签存在 localStorage（按专辑名），重新生成页面/刷新/筛选都不会丢
- 导出 JSON 保存为 rpi-logs/ip_labels.json，重跑 ip_analysis.py 合并
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path("/home/dsy/Projects/temp/music-taste")
OUT = ROOT / "rpi-logs"
sys.path.insert(0, str(ROOT / "scripts"))
from ip_analysis import classify_work_ip, WORK_IP_PATTERNS  # noqa: E402

MIN_PLAYS = 6

def main():
    meta = json.load(open(OUT / "song_meta.json", encoding="utf-8"))
    songs = [json.loads(l) for l in open(OUT / "songs.jsonl", encoding="utf-8")]
    album_meta = json.load(open(OUT / "album_meta.json", encoding="utf-8"))
    company_map = {int(k): (v.get("company") or "") for k, v in album_meta.items()}
    sub_path = OUT / "song_subtitle.json"
    subs = json.load(open(sub_path, encoding="utf-8")) if sub_path.exists() else {}

    alb = defaultdict(lambda: {"plays": 0, "songs": 0, "artist": "", "artist_id": 0,
                               "top": ("", 0), "album_id": 0, "subs": set()})
    for s in songs:
        m = meta.get(str(s["song_id"]))
        if not m:
            continue
        artists = ",".join(a for a in (m.get("artists") or []) if a)
        album = m.get("album") or "（无专辑）"
        ip = classify_work_ip(album, m.get("name") or "", artists,
                              company_map.get(m.get("album_id"), ""))
        if ip:
            continue
        b = alb[album]
        b["plays"] += s["plays"]
        b["songs"] += 1
        b["album_id"] = b["album_id"] or m.get("album_id") or 0
        b["subs"].update(subs.get(str(s["song_id"]), []))
        ids = m.get("artist_ids") or []
        if not b["artist"]:
            b["artist"] = artists.split(",")[0].strip() if artists else ""
            b["artist_id"] = ids[0] if ids else 0
        if s["plays"] > b["top"][1]:
            b["top"] = (s["name"], s["plays"], s["song_id"])

    rows = sorted(
        [{"album": a, "plays": b["plays"], "songs": b["songs"],
          "artist": b["artist"], "artist_id": b["artist_id"],
          "album_id": b["album_id"], "top": b["top"][0], "top_id": b["top"][2],
          "subs": sorted(b["subs"])[:4]}
         for a, b in alb.items() if b["plays"] >= MIN_PLAYS],
        key=lambda r: -r["plays"])
    ip_names = [name for name, _ in WORK_IP_PATTERNS]

    html = """<!DOCTYPE html>
<html lang="zh"><head><meta charset="utf-8"><title>IP 勾选页 · 未归类专辑</title>
<style>
body{font-family:system-ui,sans-serif;margin:20px;background:#111;color:#eee}
input,button{background:#222;color:#eee;border:1px solid #444;border-radius:4px;padding:4px}
table{border-collapse:collapse;width:100%}
td,th{padding:4px 8px;border-bottom:1px solid #333;text-align:left;font-size:14px}
tr:hover{background:#1c1c1c}
a{color:#9cf;text-decoration:none}a:hover{text-decoration:underline}
.plays{color:#8cf}.alb{font-weight:600}
input.lbl{width:180px}input#q,input#x{width:150px}
#bar{position:sticky;top:0;background:#111;padding:8px 0;border-bottom:1px solid #444}
#n{color:#8f8}.small{font-size:12px;color:#888}
</style></head><body>
<div id="bar">
<b>未归类专辑 IP 标注</b>（播放≥6次） — 已标 <span id="n">0</span> 张 <span class="small">（标签存在浏览器里，刷新/筛选不丢；页面重新生成也能恢复）</span><br>
筛选（支持正则）：<input id="q" placeholder="专辑/歌手/代表曲/副标题">
排除（正则）：<input id="x" placeholder="排除包含…的行">
排序：<select id="s" onchange="rerender()"><option value="plays">按播放</option><option value="songs">按专辑内歌曲数</option></select>
<label><input type="checkbox" id="h3" checked onchange="rerender()"> 含副标题的置顶</label>
<label><input type="checkbox" id="h1" checked onchange="rerender()"> 隐藏洛天依官方专辑</label>
<label><input type="checkbox" id="h2" onchange="rerender()"> 隐藏已标完的行</label>
<button onclick="exportJson()">导出 JSON</button>
<button onclick="if(confirm('清空所有已填标签？')){localStorage.removeItem(LSKEY);labels={};rerender();}">清空</button>
<br><span class="small">「IP名」框填它属于的作品 IP（留空=不管）；填完点导出，文件保存到 <code>music-taste/rpi-logs/ip_labels.json</code></span>
</div>
<table><thead><tr><th>播放</th><th>专辑</th><th>歌手</th><th>首数</th><th>代表曲</th><th>副标题</th><th>IP名</th></tr></thead>
<tbody id="tb"></tbody></table>
<script>
const LSKEY='ip_labels_v2';
const rows=ROWS;
let labels={};       // 行id -> 标签
try{const saved=JSON.parse(localStorage.getItem(LSKEY)||'{}');
rows.forEach(r=>{const v=saved[r.album==='（无专辑）'?'':r.album];if(v)labels[r.i]=v;});}catch(e){}
const tb=document.getElementById('tb');
const q=document.getElementById('q');
const x=document.getElementById('x');
function mkRe(s){if(!s)return null;try{return new RegExp(s,'i')}catch(e){const t=s.toLowerCase();return{test:v=>v.toLowerCase().includes(t)}}}
function rerender(){render();}
function render(){tb.innerHTML='';
const rq=mkRe(q.value),rx=mkRe(x.value);
const h1=document.getElementById('h1').checked,h2=document.getElementById('h2').checked,h3=document.getElementById('h3').checked;
const key=document.getElementById('s').value;
const vis=rows.filter(r=>{const ip=labels[r.i]||'';
if(h2&&ip)return false;
if(h1&&(r.artist==='洛天依Official'||r.artist==='洛天依'))return false;
const hay=r.album+' '+r.artist+' '+r.top+' '+(r.subs||[]).join(' ');
if(rq&&!rq.test(hay))return false;
if(rx&&rx.test(hay))return false;
return true;});
vis.sort((a,b)=>{const pa=(h3&&(a.subs||[]).length)?1:0,pb=(h3&&(b.subs||[]).length)?1:0;
if(pa!==pb)return pb-pa;
return b[key]-a[key];});
for(const r of vis){const ip=labels[r.i]||'';
const esc=s=>s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/"/g,'&quot;');
const albName=esc(r.album);
const albLink=r.album_id?`<a class="alb" href="https://music.163.com/#/album?id=${r.album_id}" target="_blank">${albName}</a>`:`<span class="alb">${albName}</span>`;
const artLink=(r.artist&&r.artist_id)?`<a href="https://music.163.com/#/artist?id=${r.artist_id}" target="_blank">${esc(r.artist)}</a>`:esc(r.artist);
const topLink=r.top?`<a href="https://music.163.com/#/song?id=${r.top_id}" target="_blank">${esc(r.top)}</a>`:'';
const subTxt=(r.subs||[]).length?`<span class="small">${esc(r.subs.join(' / '))}</span>`:'';
const tr=document.createElement('tr');
tr.innerHTML=`<td class="plays">${r.plays}</td><td>${albLink}</td>
<td>${artLink}</td><td>${r.songs}</td><td>${topLink}</td><td>${subTxt}</td>
<td><input class="lbl" list="ips" id="lb_${r.i}" value="${esc(ip)}" oninput="labels[${r.i}]=this.value;persist();updateCount()"></td>`;
tb.appendChild(tr);}
document.getElementById('n').textContent=countFilled();}
function persist(){const out={};
for(const r of rows){const v=(labels[r.i]||'').trim();
if(v)out[r.album==='（无专辑）'?'':r.album]=v;}
try{localStorage.setItem(LSKEY,JSON.stringify(out))}catch(e){}
return out;}
render();
q.oninput=()=>render();x.oninput=()=>render();
function countFilled(){return Object.values(labels).filter(v=>v&&v.trim()).length;}
function updateCount(){document.getElementById('n').textContent=countFilled();}
function exportJson(){const out=persist();
const a=document.createElement('a');
a.href=URL.createObjectURL(new Blob([JSON.stringify(out,null,1)],{type:'application/json'}));
a.download='ip_labels.json';a.click();}
</script>
<datalist id="ips">""" + "".join(f'<option value="{n}">' for n in ip_names) + """</datalist>
</body></html>"""

    payload = json.dumps(
        [{"i": i, **r} for i, r in enumerate(rows)], ensure_ascii=False)
    html = html.replace("const rows=ROWS;", "const rows=" + payload + ";")
    (ROOT / "ip_candidates.html").write_text(html, encoding="utf-8")
    print(f"候选专辑 {len(rows)} 张（播放≥{MIN_PLAYS}），已写 {ROOT/'ip_candidates.html'}")


if __name__ == "__main__":
    main()
