// 抓取《躬行仙事记》的元数据、逐字/逐行歌词、全量评论，并下载原曲/伴奏音源
// 用法: node scripts/fetch.js
const fs = require('fs');
const path = require('path');
const https = require('https');
const http = require('http');
const api = require('/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api');

const ROOT = path.join(__dirname, '..');
const OUT = path.join(ROOT, 'data');
const AUDIO = path.join(ROOT, 'audio');
const SONG = { key: 'gongxing', id: 2076157583 };
const INSTRUMENTAL_ID = 2076520384;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function download(url, dest) {
  return new Promise((resolve, reject) => {
    const mod = url.startsWith('https') ? https : http;
    const req = mod.get(url, { headers: { 'User-Agent': 'Mozilla/5.0' } }, (res) => {
      if (res.statusCode >= 300 && res.statusCode < 400 && res.headers.location) {
        return download(res.headers.location, dest).then(resolve, reject);
      }
      if (res.statusCode !== 200) return reject(new Error('HTTP ' + res.statusCode));
      const f = fs.createWriteStream(dest);
      res.pipe(f);
      f.on('finish', () => f.close(() => resolve(dest)));
      f.on('error', reject);
    });
    req.on('error', reject);
  });
}

async function fetchComments(id, limit) {
  const hot = [];
  const latest = [];
  let total = 0;
  for (let offset = 0; offset < limit; offset += 100) {
    const r = await api.comment_music({ id, limit: 100, offset });
    const b = r.body || {};
    total = b.total ?? total;
    if (offset === 0 && Array.isArray(b.hotComments)) hot.push(...b.hotComments);
    if (!Array.isArray(b.comments) || b.comments.length === 0) break;
    latest.push(...b.comments);
    if (b.comments.length < 100) break;
    await sleep(300);
  }
  return { total, hot, latest };
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  fs.mkdirSync(AUDIO, { recursive: true });

  const detail = await api.song_detail({ ids: String(SONG.id) });
  const song = detail.body.songs[0];
  const lyric = await api.lyric({ id: SONG.id });
  const lyricNew = await api.lyric_new({ id: SONG.id });
  const comments = await fetchComments(SONG.id, 400);

  const payload = {
    key: SONG.key,
    id: SONG.id,
    name: song.name,
    artists: song.ar.map((a) => a.name),
    album: song.al.name,
    publishTime: song.publishTime,
    durationMs: song.dt,
    popularity: song.popularity,
    lyricRaw: lyric.body.lrc && lyric.body.lrc.lyric,
    yrcRaw: lyricNew.body.yrc && lyricNew.body.yrc.lyric,
    commentTotal: comments.total,
    hotComments: comments.hot,
    latestComments: comments.latest,
    fetchedAt: new Date().toISOString(),
  };
  fs.writeFileSync(path.join(OUT, `${SONG.key}.json`), JSON.stringify(payload, null, 2));
  fs.writeFileSync(path.join(OUT, `${SONG.key}.lrc`), payload.lyricRaw || '');
  fs.writeFileSync(path.join(OUT, `${SONG.key}.yrc`), payload.yrcRaw || '');
  console.log(SONG.key, SONG.id, 'duration', song.dt, 'comments', comments.total,
    'latest fetched', comments.latest.length, 'yrc lines', (payload.yrcRaw || '').split('\n').length);

  for (const [id, name] of [[SONG.id, 'original320'], [INSTRUMENTAL_ID, 'instrumental']]) {
    try {
      const d = await api.song_detail({ ids: String(id) });
      const s = d.body.songs && d.body.songs[0];
      if (s) {
        fs.writeFileSync(path.join(OUT, `song_${id}.json`),
          JSON.stringify({ id, name: s.name, artists: s.ar.map((a) => a.name),
            album: s.al.name, durationMs: s.dt, publishTime: s.publishTime }, null, 2));
        console.log('detail', id, s.name, s.ar.map((a) => a.name).join('/'), s.dt);
      }
      const u = await api.song_url({ id, br: 320000 });
      const url = u.body.data && u.body.data[0] && u.body.data[0].url;
      if (!url) throw new Error('no url');
      const dest = path.join(AUDIO, `${name}.mp3`);
      await download(url, dest);
      console.log('downloaded', name, fs.statSync(dest).size);
    } catch (e) {
      console.log('audio fail', id, e.message);
    }
    await sleep(500);
  }
})();
