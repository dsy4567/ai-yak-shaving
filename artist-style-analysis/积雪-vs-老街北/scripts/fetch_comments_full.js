// 阶段0 补充：把两首歌的评论尽量翻全（comment_new 翻页），并搜「纯白 / 闹闹」本人发言与「照着老街北写」线索
// 用法：node fetch_comments_full.js
const fs = require("fs");
const path = require("path");
const api = require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");

const ROOT = path.resolve(__dirname, "..");
const DATA = path.join(ROOT, "data");
const sleep = ms => new Promise(r => setTimeout(r, ms));
const SONGS = [
  { key: "jixue", id: 1821065178, name: "积雪" },
  { key: "laojiebei", id: 1299289240, name: "老街北" },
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
  const outPath = path.join(DATA, "comments-full.json");
  const out = fs.existsSync(outPath) ? JSON.parse(fs.readFileSync(outPath, "utf8")) : { songs: {} };

  for (const s of SONGS) {
    const rec = out.songs[s.key] || { id: s.id, name: s.name, comments: [] };
    const seen = new Set(rec.comments.map(c => c.time + "|" + (c.content || "")));
    let added = 0;
    for (let page = 1; page <= 40; page++) {
      let list = [];
      try {
        const c = await call("comment_new", { id: s.id, type: 0, pageNo: page, pageSize: 100, sortType: 3 });
        list = (c.data && c.data.comments) || [];
        rec.total = (c.data && c.data.totalCount) || rec.total;
      } catch (e) {
        rec.error = e.message;
        break;
      }
      if (!list.length) break;
      for (const c of list) {
        const n = norm(c);
        const k = n.time + "|" + (n.content || "");
        if (!seen.has(k)) { seen.add(k); rec.comments.push(n); added++; }
      }
      await sleep(350);
    }
    out.songs[s.key] = rec;
    console.log(`[${s.name}] 累计 ${rec.comments.length} 条（本次 +${added}），total=${rec.total || "?"}`);
    fs.writeFileSync(outPath, JSON.stringify(out, null, 2), "utf8");
  }

  // 顺带：搜「纯白」/「闹闹」是否有叫《新河南》的歌
  try {
    const r = await call("search", { keywords: "新河南", type: 1, limit: 20 });
    out.searchXinHeNan = (r.result && r.result.songs || []).map(x => ({
      id: x.id, name: x.name, artists: (x.artists || x.ar || []).map(a => a.name), album: x.album ? x.album.name : "",
    }));
    console.log("搜索「新河南」：", JSON.stringify(out.searchXinHeNan));
  } catch (e) {
    out.searchXinHeNanError = e.message;
    console.log("搜索失败：", e.message);
  }
  fs.writeFileSync(outPath, JSON.stringify(out, null, 2), "utf8");
}

main().catch(e => { console.error(e); process.exit(1); });
