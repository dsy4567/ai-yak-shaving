const fs = require("fs");
const path = require("path");
const api = require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");
const sleep = ms => new Promise(r => setTimeout(r, ms));

const targets = [
  [3438968283, "花骨朵（洛天依×亚细亚）"],
  [3459752385, "花骨朵（亚细亚独唱）"],
  [3330630999, "反乌托邦Pt.2"],
];
const cutoff = new Date("2026-11-25T11:00:00+08:00").getTime();
const fmt = t => t ? new Date(t).toLocaleString("zh-CN", { timeZone: "Asia/Shanghai", hour12: false }) : "";
const RE = /(花骨朵|亚细亚|亞細亞|yxy|良心|画地为牢|切割|抄袭|偷|beat|授权|825|82\.5|12w|下架|回应|道歉|声明|起诉|律师)/i;

(async () => {
  let out = `# 2026-12-07 回访：2026-11-25 11:00 之后的新增评论\n\n`;
  const stats = [];
  for (const [id, name] of targets) {
    let all = [], total = 0, hot = [], before = null, page = 0, stop = false;
    const seen = new Set();
    while (!stop && page < 60) {
      let body;
      try {
        const params = { id, limit: 100 };
        if (before) params.before = before;
        body = (await api.comment_music(params)).body;
      } catch (e) {
        console.error(id, "page", page, e.message);
        await sleep(1500);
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
    out += `\n\n## ${name} id ${id}\n\n- 当前总评论：${total}\n- 11-25 11:00 后新增：${all.length}\n- 时间范围：${times.length ? fmt(Math.min(...times)) + " ~ " + fmt(Math.max(...times)) : "无"}\n- 按日：${Object.entries(dayCount).map(([d, n]) => `${d} ${n}`).join("；")}\n\n### 新增评论全文\n\n`;
    for (const c of all) {
      const r = c.beReplied && c.beReplied[0];
      out += `[${fmt(c.time)}][赞${c.likedCount || 0}] ${(c.user && c.user.nickname) || "匿名"}${r ? `（回复 @${(r.user && r.user.nickname) || ""}）` : ""}: ${String(c.content || "").trim()}\n`;
    }
    out += `\n### 当前热门/置顶（背景）\n\n`;
    for (const c of hot) {
      out += `[${fmt(c.time)}][赞${c.likedCount || 0}] ${(c.user && c.user.nickname) || "匿名"}: ${String(c.content || "").trim()}\n`;
    }
  }
  fs.writeFileSync(path.join(__dirname, "huaguduo-1207-new.txt"), out, "utf8");
  fs.writeFileSync(path.join(__dirname, "huaguduo-1207-stats.json"), JSON.stringify(stats, null, 2), "utf8");
  console.log(JSON.stringify(stats, null, 2));
})().catch(e => { console.error(e); process.exit(1); });
