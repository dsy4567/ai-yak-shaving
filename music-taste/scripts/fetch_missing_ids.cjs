// 对 add_netease_links.py 报告的未命中歌名，调用本地网易云 API 搜索补 ID。
// 精确同名唯一 → 记 id；同名多个版本 → 记 search；无 → 忽略。
// 结果写 scripts/netease_extra_ids.json，由 add_netease_links.py 读取。
const path = "/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api";
const { search } = require(path);
const fs = require("fs");

const NAMES = process.argv.slice(2);
const norm = (s) => s.replace(/（/g, "(").replace(/）/g, ")").trim().toLowerCase();

(async () => {
  const out = [];
  for (const name of NAMES) {
    try {
      const r = await search({ keywords: name, limit: 20 });
      const songs = (r.body && r.body.result && r.body.result.songs) || [];
      const hits = songs.filter((s) => norm(s.name) === norm(name));
      if (hits.length === 1) {
        out.push({ name, id: hits[0].id, artists: (hits[0].artists || []).map((a) => a.name) });
        console.log(`OK    ${name} -> ${hits[0].id} (${hits[0].artists.map((a) => a.name).join("/")})`);
      } else if (hits.length > 1) {
        out.push({ name, search: true });
        console.log(`MULTI ${name} -> ${hits.length} 个同名版本`);
      } else {
        console.log(`MISS  ${name}`);
      }
    } catch (e) {
      console.log(`ERR   ${name}: ${e.message}`);
    }
    await new Promise((r) => setTimeout(r, 300));
  }
  fs.writeFileSync(__dirname + "/netease_extra_ids.json", JSON.stringify(out, null, 1));
})();
