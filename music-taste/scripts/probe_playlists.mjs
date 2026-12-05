// 用 UGC 歌单探测归属不明的歌曲：搜歌单 → 拉详情 → 看是否收录目标歌曲
// 输出每个目标歌曲命中的歌单名（歌单名是 IP 证据）
import { createRequire } from "module";
const require = createRequire("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api/package.json");
const api = require("@neteasecloudmusicapienhanced/api");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// 目标：song_id -> 备注（为什么需要探测）
const TARGETS = [
  [2137074704, "春雪 — 周深 (102次)"],
  [1971144922, "TruE — 黄龄,HOYO-MiX (86次)"],
  [1913873767, "一梦千宵 — 苏逸_Suyi,洛天依 (129次)"],
  [0, "RAIL⇄⅃IAЯ"], // name 搜索兜底
  [0, "Light in Abyss"],
  [0, "Hear me！"],
  [0, "下一个远方"],
  [0, "闭眼，我触碰幻想的边界"],
  [0, "亲爱的安徒生"],
  [0, "别忘记查收关心！"],
  [1983770741, "共溯潮汐 — 灵魂潮汐 (6次)"],
  [1345368792, "冠世一战 — 言和,litterzy (75次)"],
  [0, "打上花火"],
  [0, "クリスタライズ"],
  [0, "光与影的对白"],
];

async function findSid(name) {
  // 本地 meta 里查 song_id
  const fs = await import("fs");
  const meta = JSON.parse(fs.readFileSync("/home/dsy/Projects/temp/music-taste/rpi-logs/song_meta.json", "utf-8"));
  for (const [sid, m] of Object.entries(meta)) {
    if (m.name === name) return Number(sid);
  }
  return 0;
}

const meta = await import("fs").then((fs) =>
  JSON.parse(fs.readFileSync("/home/dsy/Projects/temp/music-taste/rpi-logs/song_meta.json", "utf-8")));

for (const [sid0, note] of TARGETS) {
  let sid = sid0;
  let name = note.split(" — ")[0].split(" ")[0];
  if (!sid) {
    // note 形如 "歌名（说明）" 或纯歌名
    name = note.replace(/（.*$/, "").trim();
    for (const [s, m] of Object.entries(meta)) {
      if ((m.name || "").includes(name)) { sid = Number(s); break; }
    }
  }
  if (!sid) { console.log(`\n## ${note}: 本地 meta 找不到 song_id，跳过`); continue; }

  try {
    const ps = await api.search({ keywords: name, type: 1000, limit: 8 });
    const playlists = ps.body?.result?.playlists || [];
    const hits = [];
    for (const p of playlists.slice(0, 6)) {
      await sleep(250);
      const d = await api.playlist_detail({ id: p.id });
      const ids = (d.body?.playlist?.trackIds || d.body?.trackIds || []).map((t) => t.id);
      if (ids.includes(sid)) hits.push(`${p.name}(播放${p.playCount||"?"})`);
    }
    console.log(`\n## ${note} [song_id=${sid}]`);
    console.log(hits.length ? "  收录歌单: " + hits.slice(0, 8).join(" / ") : "  未在搜索到的歌单中找到");
  } catch (e) {
    console.log(`\n## ${note} [song_id=${sid}] 出错: ${e.message || e}`);
  }
  await sleep(300);
}
