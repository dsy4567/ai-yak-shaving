// 抓取《Mimukauwa Nice Try》的元数据、歌词（含翻译）与全量评论，并确保网易云 320k 音源存在
// 用法: node scripts/fetch.js
const fs = require('fs');
const path = require('path');
const https = require('https');
const http = require('http');
const api = require('/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api');

const ROOT = path.join(__dirname, '..');
const OUT = path.join(ROOT, 'data');
const AUDIO = path.join(ROOT, 'audio');
const SONG = { key: 'nice', id: 2650843590 };
const ALT_IDS = [3371728678];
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
  // 旧接口 offset 最多翻到 1100 条；超过后需用 before=上一页最后一条 time 做游标翻页。
  const hot = [];
  const latest = [];
  const seen = new Set();
  let total = 0;
  let before = null;
  for (let page = 0; page < 400; page++) {
    const params = { id, limit: 100 };
    if (before == null) params.offset = 0;
    else params.before = before;
    let r;
    for (let attempt = 0; attempt < 3; attempt++) {
      try {
        r = await api.comment_music(params);
        if (r && r.body && (Array.isArray(r.body.comments) || r.body.total != null)) break;
      } catch (e) {
        console.log('comment retry', page, e.message);
      }
      await sleep(1500);
    }
    const b = (r && r.body) || {};
    total = b.total ?? total;
    if (page === 0 && Array.isArray(b.hotComments)) hot.push(...b.hotComments);
    const arr = b.comments || [];
    if (arr.length === 0) break;
    let added = 0;
    for (const c of arr) {
      if (!seen.has(c.commentId)) {
        seen.add(c.commentId);
        latest.push(c);
        added++;
      }
    }
    const lastT = arr[arr.length - 1].time;
    if (page % 10 === 0 || latest.length >= limit) {
      console.log('comments', latest.length, '/', total, 'page', page + 1, 'lastT', lastT);
    }
    if (latest.length >= limit || arr.length < 100) break;
    if (added === 0 && before != null && lastT === before) break;
    before = lastT;
    await sleep(220);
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
  const comments = await fetchComments(SONG.id, 20000);

  const payload = {
    key: SONG.key,
    id: SONG.id,
    name: song.name,
    aliases: song.alia || [],
    artists: song.ar.map((a) => a.name),
    album: song.al.name,
    publishTime: song.publishTime,
    durationMs: song.dt,
    popularity: song.popularity,
    lyricRaw: lyric.body.lrc && lyric.body.lrc.lyric,
    tlyricRaw: lyric.body.tlyric && lyric.body.tlyric.lyric,
    yrcRaw: (lyricNew.body.yrc && lyricNew.body.yrc.lyric) || null,
    commentTotal: comments.total,
    hotComments: comments.hot,
    latestComments: comments.latest,
    fetchedAt: new Date().toISOString(),
  };
  fs.writeFileSync(path.join(OUT, `${SONG.key}.json`), JSON.stringify(payload, null, 2));
  fs.writeFileSync(path.join(OUT, `${SONG.key}.lrc`), payload.lyricRaw || '');
  fs.writeFileSync(path.join(OUT, `${SONG.key}.tlrc`), payload.tlyricRaw || '');
  console.log(SONG.key, SONG.id, 'duration', song.dt, 'comments', comments.total,
    'fetched', comments.latest.length, 'hot', comments.hot.length,
    'tlyric lines', (payload.tlyricRaw || '').split('\n').length, 'yrc', !!payload.yrcRaw);

  const alts = [];
  for (const id of ALT_IDS) {
    try {
      const d = await api.song_detail({ ids: String(id) });
      const s = d.body.songs && d.body.songs[0];
      if (s) {
        alts.push({ id, name: s.name, artists: s.ar.map((a) => a.name),
          album: s.al.name, durationMs: s.dt, publishTime: s.publishTime });
        console.log('alt', id, s.name, s.ar.map((a) => a.name).join('/'), s.dt);
      }
    } catch (e) {
      console.log('alt fail', id, e.message);
    }
    await sleep(300);
  }
  fs.writeFileSync(path.join(OUT, 'alt_songs.json'), JSON.stringify(alts, null, 2));

  const orig = path.join(AUDIO, 'original320.mp3');
  if (!fs.existsSync(orig) || fs.statSync(orig).size < 1000000) {
    const u = await api.song_url({ id: SONG.id, br: 320000 });
    const url = u.body.data && u.body.data[0] && u.body.data[0].url;
    if (!url) throw new Error('no url');
    await download(url, orig);
    console.log('downloaded original320', fs.statSync(orig).size);
  } else {
    console.log('original320 exists', fs.statSync(orig).size);
  }
})().catch((e) => { console.error('ERR', e); process.exit(1); });
