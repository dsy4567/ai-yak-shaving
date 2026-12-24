// 预实验：抓抽样歌曲的歌词
// 用法: node fetch_lyrics_pilot.js
// 输入: data/song_month_plays.csv, data/pilot_sample.csv (由 python 侧生成)
// 输出: data/lyrics/pilot_lyrics.jsonl  {song_id, song_name, lrc, code}
const path = require('path');
const fs = require('fs');

const LIB = '/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api';
const api = require(LIB);
const BASE = path.resolve(__dirname, '..');
const OUT = path.join(BASE, 'data', 'lyrics');
fs.mkdirSync(OUT, { recursive: true });

async function main() {
  const ids = fs.readFileSync(path.join(BASE, 'data', 'pilot_sample.csv'), 'utf8')
    .trim().split('\n').map(l => l.trim()).filter(Boolean);
  const outFile = path.join(OUT, 'pilot_lyrics.jsonl');
  const done = new Set();
  if (fs.existsSync(outFile)) {
    for (const line of fs.readFileSync(outFile, 'utf8').split('\n')) {
      if (!line.trim()) continue;
      try { done.add(String(JSON.parse(line).song_id)); } catch (_) {}
    }
  }
  const todo = ids.filter(id => !done.has(id));
  console.log(`共 ${ids.length} 首，已完成 ${done.size}，待抓 ${todo.length}`);

  let ok = 0, fail = 0;
  for (const id of todo) {
    let wrote = false;
    for (let attempt = 0; attempt < 2 && !wrote; attempt++) {
      try {
        const r = await api.lyric({ id });
        const d = r.body || r;
        const lrc = (d.lrc && d.lrc.lyric) || '';
        fs.appendFileSync(outFile, JSON.stringify({ song_id: id, code: d.code, lrc }) + '\n');
        wrote = true;
        if (lrc.trim()) ok++; else fail++;
      } catch (e) {
        if (attempt === 1) {
          fs.appendFileSync(outFile, JSON.stringify({ song_id: id, code: -1, lrc: '', err: e.message }) + '\n');
          fail++;
        } else {
          await new Promise(res => setTimeout(res, 1500));
        }
      }
    }
    await new Promise(res => setTimeout(res, 120));
    if ((ok + fail) % 50 === 0) console.log(`进度 ${ok + fail}/${todo.length} (有词 ${ok} 无词/失败 ${fail})`);
  }
  console.log(`完成：有歌词 ${ok}，无歌词/失败 ${fail}`);
}

main().catch(e => { console.error(e); process.exit(1); });
