// 抓取两版歌曲的元数据、歌词与评论样本
// 用法: node scripts/fetch.js
const fs = require('fs');
const path = require('path');
const api = require('/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api');

const OUT = path.join(__dirname, '..', 'data');
const SONGS = [
  { key: 'original2016', id: 41602869, commentLimit: 1000 },
  { key: 'symphonic2021', id: 1818805863, commentLimit: 1000 },
];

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
  for (const s of SONGS) {
    const detail = await api.song_detail({ ids: String(s.id) });
    const song = detail.body.songs[0];
    const lyric = await api.lyric({ id: s.id });
    const comments = await fetchComments(s.id, s.commentLimit);
    const payload = {
      key: s.key,
      id: s.id,
      name: song.name,
      artists: song.ar.map((a) => a.name),
      album: song.al.name,
      publishTime: song.publishTime,
      durationMs: song.dt,
      popularity: song.popularity,
      lyricRaw: lyric.body.lrc && lyric.body.lrc.lyric,
      translationRaw: lyric.body.tlyric && lyric.body.tlyric.lyric,
      commentTotal: comments.total,
      hotComments: comments.hot,
      latestComments: comments.latest,
      fetchedAt: new Date().toISOString(),
    };
    fs.writeFileSync(path.join(OUT, `${s.key}.json`), JSON.stringify(payload, null, 2));
    fs.writeFileSync(path.join(OUT, `${s.key}.lrc`), payload.lyricRaw || '');
    console.log(
      s.key, s.id, 'duration', song.dt, 'comments', comments.total,
      'latest fetched', comments.latest.length
    );
    await sleep(500);
  }
})();
