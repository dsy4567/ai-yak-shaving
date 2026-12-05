// 阶段0：补数据
// 1) 积雪 / 老街北 专辑发行时间
// 2) 两首歌的评论分页抓取（热评 + 最新），用于找「纯白学闹闹风格」的原话线索
// 用法：node fetch_context.js
const fs = require("fs");
const path = require("path");
const api = require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");

const ROOT = path.resolve(__dirname, "..");
const DATA = path.join(ROOT, "data");
const sleep = ms => new Promise(r => setTimeout(r, ms));

const SONGS = [
  { key: "jixue", id: 1821065178, name: "积雪", albumId: 251674383 },
  { key: "laojiebei", id: 1299289240, name: "老街北", albumId: 72118172 },
];

async function call(name, params, retries = 3) {
  for (let i = 0; i < retries; i++) {
    try {
      const res = await api[name](params);
      if (!res.body || res.body.code !== 200) throw new Error("code " + (res.body && res.body.code));
      return res.body;
    } catch (e) {
      if (i === retries - 1) throw e;
      await sleep(800 * (i + 1));
    }
  }
}

function norm(c) {
  return {
    user: c.user && c.user.nickname,
    userId: c.user && c.user.userId,
    liked: c.likedCount,
    time: c.time,
    content: c.content,
    replied: c.beReplied ? c.beReplied.map(r => `${r.user && r.user.nickname}: ${r.content}`) : [],
  };
}

async function main() {
  fs.mkdirSync(DATA, { recursive: true });
  const out = { fetchedAt: new Date().toISOString(), songs: {} };

  for (const s of SONGS) {
    const rec = { id: s.id, name: s.name, albumId: s.albumId };

    try {
      const al = await call("album", { id: s.albumId });
      rec.album = al.album && al.album.name;
      rec.albumPublishTime = al.album && al.album.publishTime;
      rec.albumPublishDate = al.album && al.album.publishTime
        ? new Date(al.album.publishTime).toISOString().slice(0, 10) : null;
      rec.albumCompany = al.album && al.album.company;
      rec.albumDescription = (al.album && al.album.description) || "";
      rec.albumInfo = (al.album && al.album.info) || "";
    } catch (e) {
      rec.albumError = e.message;
    }

    // 热评（comment_music 分页）
    rec.hot = [];
    for (let off = 0; off < 600; off += 100) {
      try {
        const c = await call("comment_music", { id: s.id, limit: 100, offset: off });
        const hot = c.hotComments || [];
        rec.total = c.total || rec.total || 0;
        if (!hot.length) break;
        rec.hot.push(...hot.map(norm));
        if (hot.length < 100) break;
      } catch (e) {
        rec.hotError = e.message;
        break;
      }
      await sleep(400);
    }

    // 最新评论（comment_new 需要登录态；失败就记下来）
    rec.latest = [];
    for (let page = 1; page <= 10; page++) {
      try {
        const c = await call("comment_new", { id: s.id, type: 0, pageNo: page, pageSize: 100, sortType: 3 });
        const list = c.data && c.data.comments ? c.data.comments : [];
        if (!list.length) break;
        rec.latest.push(...list.map(norm));
        if (list.length < 100) break;
      } catch (e) {
        rec.latestError = e.message;
        break;
      }
      await sleep(400);
    }

    out.songs[s.key] = rec;
    console.log(`[${s.name}] 专辑发行 ${rec.albumPublishDate || rec.albumError} | 热评 ${rec.hot.length} | 最新 ${rec.latest.length}${rec.latestError ? "（" + rec.latestError + "）" : ""}`);
  }

  fs.writeFileSync(path.join(DATA, "context.json"), JSON.stringify(out, null, 2), "utf8");
  console.log("写入 data/context.json");
}

main().catch(e => {
  console.error(e);
  process.exit(1);
});
