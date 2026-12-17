const fs = require("fs");
const path = require("path");
const api = require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");
const sleep = ms => new Promise(r => setTimeout(r, ms));

const targets = [
  [3438968283, "花骨朵（洛天依×亚细亚）"],
  [3459752385, "花骨朵（亚细亚独唱）"],
  [3330630999, "反乌托邦Pt.2"],
];
const cutoff = new Date("2026-12-07T01:00:00+08:00").getTime();
const fmt = t => t ? new Date(t).toLocaleString("zh-CN", { timeZone: "Asia/Shanghai", hour12: false }) : "";

async function songState() {
  let out = "## 歌曲存续状态\n\n";
  try {
    const d = (await api.song_detail({ ids: targets.map(t => t[0]).join(",") })).body;
    for (const s of d.songs || []) {
      out += `- ${s.id} ${s.name} / 专辑《${(s.al || {}).name}》 / 时长 ${Math.round((s.dt || 0) / 1000)}s / 别名 ${JSON.stringify(s.alia || [])}\n`;
    }
    if (!(d.songs || []).length) out += `- song_detail 未返回任何歌曲（可能已下架）\n`;
  } catch (e) {
    out += `- song_detail 失败：${e.message}\n`;
  }
  await sleep(400);
  try {
    const r = (await api.cloudsearch({ keywords: "花骨朵", type: 1, limit: 30 })).body;
    const songs = (r.result && r.result.songs) || [];
    out += `\n### cloudsearch("花骨朵") 共 ${(r.result && r.result.songCount) || "?"} 条，前 ${songs.length} 条\n\n`;
    for (const s of songs) {
      out += `- ${s.id} ${s.name} — ${(s.ar || []).map(a => a.name).join("/")} —《${(s.al || {}).name}》\n`;
    }
  } catch (e) {
    out += `\n- cloudsearch 失败：${e.message}\n`;
  }
  return out + "\n";
}

(async () => {
  const state = await songState();
  let out = `# 2026-12-16 回访：2026-12-07 01:00 之后的新增评论\n\n` + state;
  const stats = [];
  for (const [id, name] of targets) {
    let all = [], total = 0, hot = [], before = null, page = 0, stop = false;
    const seen = new Set();
    while (!stop && page < 80) {
      let body;
      try {
        const params = { id, limit: 100 };
        if (before) params.before = before;
        body = (await api.comment_music(params)).body;
      } catch (e) {
        console.error(id, "page", page, e.message);
        await sleep(2000);
        page += 1;
        continue;
      }
      total = body.total || total;
      const cs = body.comments || [];
      if (page === 0) hot = [...(body.topComments || []), ...(body.hotComments || [])];
      for (const c of cs) {
        if (c.time > cutoff && !seen.has(c.commentId)) {
          seen.add(c.commentId);
          all.push(c);
        }
      }
      if (!cs.length) break;
      const last = cs[cs.length - 1].time;
      if (last <= cutoff) stop = true;
      before = last;
      page += 1;
      await sleep(350);
    }
    const times = all.map(c => c.time);
    const dayCount = {};
    for (const c of all) {
      const d = fmt(c.time).slice(0, 10);
      dayCount[d] = (dayCount[d] || 0) + 1;
    }
    stats.push({ id, name, total, newCount: all.length, earliest: times.length ? fmt(Math.min(...times)) : null, latest: times.length ? fmt(Math.max(...times)) : null, dayCount });
    out += `\n## ${name} id ${id}\n\n- 当前总评论：${total}\n- 12-07 01:00 后新增：${all.length}\n- 时间范围：${times.length ? fmt(Math.min(...times)) + " ~ " + fmt(Math.max(...times)) : "无"}\n- 按日：${Object.entries(dayCount).sort().map(([d, n]) => `${d} ${n}`).join("；")}\n\n### 新增评论全文\n\n`;
    for (const c of all) {
      const r = c.beReplied && c.beReplied[0];
      out += `[${fmt(c.time)}][赞${c.likedCount || 0}] ${(c.user && c.user.nickname) || "匿名"}${r ? `（回复 @${(r.user && r.user.nickname) || ""}）` : ""}: ${String(c.content || "").trim()}\n`;
    }
    out += `\n### 当前热门/置顶（背景）\n\n`;
    for (const c of hot) {
      out += `[${fmt(c.time)}][赞${c.likedCount || 0}] ${(c.user && c.user.nickname) || "匿名"}: ${String(c.content || "").trim()}\n`;
    }
  }
  fs.writeFileSync(path.join(__dirname, "huaguduo-1216-new.txt"), out, "utf8");
  fs.writeFileSync(path.join(__dirname, "huaguduo-1216-stats.json"), JSON.stringify(stats, null, 2), "utf8");
  console.log(JSON.stringify(stats, null, 2));
})().catch(e => { console.error(e); process.exit(1); });
