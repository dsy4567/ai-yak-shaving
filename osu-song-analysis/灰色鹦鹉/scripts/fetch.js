// 抓取《灰色鹦鹉》的元数据、逐字/逐行歌词、翻译与评论样本
// 用法: node scripts/fetch.js
const fs = require('fs');
const path = require('path');
const api = require('/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api');

const OUT = path.join(__dirname, '..', 'data');
const SONG = { key: 'grey_parrot', id: 1994065859, commentLimit: 1000 };
const INSTRUMENTAL_CANDIDATES = [1994061193];

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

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
  const detail = await api.song_detail({ ids: String(SONG.id) });
  const song = detail.body.songs[0];
  const lyric = await api.lyric({ id: SONG.id });
  const lyricNew = await api.lyric_new({ id: SONG.id });
  const comments = await fetchComments(SONG.id, SONG.commentLimit);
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
    translationRaw: lyric.body.tlyric && lyric.body.tlyric.lyric,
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

  // 尝试找伴奏版（用于人声/伴奏对比）
  for (const id of INSTRUMENTAL_CANDIDATES) {
    try {
      const d = await api.song_detail({ ids: String(id) });
      const s = d.body.songs && d.body.songs[0];
      if (s) {
        fs.writeFileSync(path.join(OUT, `instrumental_${id}.json`),
          JSON.stringify({ id, name: s.name, artists: s.ar.map((a) => a.name),
            album: s.al.name, durationMs: s.dt, publishTime: s.publishTime }, null, 2));
        console.log('instrumental', id, s.name, s.ar.map((a) => a.name).join('/'), s.dt);
      }
    } catch (e) {
      console.log('instrumental candidate fail', id, e.message);
    }
    await sleep(300);
  }
})();
