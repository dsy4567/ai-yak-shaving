// 对少量「待复核」曲目爬评论区 + 歌曲别名，找初音/声库相关证据
// 用法: node miku_verify_comments.mjs <id,id,...> [每首评论页数=3]
import { createRequire } from "module";
const require = createRequire("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api/package.json");
const api = require("@neteasecloudmusicapienhanced/api");
const fs = require("fs");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const OUT = "/home/dsy/Projects/temp/music-taste/rpi-logs";
const IDS = (process.argv[2] || "").split(",").map((s) => Number(s.trim())).filter(Boolean);
const PAGES = Number(process.argv[3] || 3);
if (!IDS.length) { console.log("用法: node miku_verify_comments.mjs <id,...> [页数]"); process.exit(1); }

const MIKU = /初音|ミク|miku|hatsune/i;
const VS = /洛天依|言和|乐正绫|鏡音|镜音|巡音|MEIKO|KAITO|GUMI|IA|可不|重音|テト|Teto|歌愛|歌爱|flower|足立レイ|雨衣|音街ウナ|弦巻マキ|羽累|v flower|結月ゆかり|猫村いろは|WhiteCUL|京町セイカ|ずんだ|四国めたん/i;
const CTX = /调教|调声|声库|虚拟歌手|虚拟歌姬|VOCALOID|ボカロ|术力口|原唱|演唱|翻唱|cover|feat|主唱|歌手|合成音声|歌声合成/i;

const out = [];
for (const id of IDS) {
  const rec = { id, name: "", artists: "", album: "", alias: [], transNames: [],
    commentTotal: 0, scanned: 0, mikuHits: [], vsHits: [], ctxHits: [] };
  try {
    const d = await api.song_detail({ ids: String(id) });
    const s = d.body?.songs?.[0];
    if (s) {
      rec.name = s.name;
      rec.artists = (s.artists || []).map((a) => a.name).join(",");
      rec.album = s.album?.name || "";
      rec.alias = s.alias || s.alia || [];
      rec.transNames = s.transNames || [];
    }
  } catch (e) { console.error(`[${id}] detail 失败: ${e.message}`); }
  await sleep(200);

  const comments = [];
  for (let p = 0; p < PAGES; p++) {
    try {
      const r = await api.comment_music({ id, limit: 100, offset: p * 100 });
      const body = r.body || {};
      if (p === 0) rec.commentTotal = body.total || 0;
      const batch = [...(body.hotComments || []), ...(body.comments || [])];
      comments.push(...batch);
      if (!batch.length) break;
    } catch (e) { console.error(`[${id}] 评论 p${p} 失败: ${e.message}`); break; }
    await sleep(250);
  }
  const seen = new Set();
  for (const c of comments) {
    const txt = (c.content || "").trim();
    if (!txt || seen.has(txt)) continue;
    seen.add(txt);
    rec.scanned++;
    const item = { like: c.likedCount || 0, user: c.user?.nickname || "", text: txt.slice(0, 160) };
    if (MIKU.test(txt)) rec.mikuHits.push(item);
    else if (VS.test(txt)) rec.vsHits.push(item);
    else if (CTX.test(txt)) rec.ctxHits.push(item);
  }
  const sortL = (a) => a.sort((x, y) => y.like - x.like);
  sortL(rec.mikuHits); sortL(rec.vsHits); sortL(rec.ctxHits);
  out.push(rec);
  console.error(`[${id}] ${rec.name} — 评论${rec.commentTotal} 扫描${rec.scanned} 初音命中${rec.mikuHits.length} 其他声库${rec.vsHits.length} 语境${rec.ctxHits.length}`);
}

console.log(`\n===== 评论区核验（${out.length} 首）=====\n`);
for (const r of out) {
  console.log(`■ [${r.id}] ${r.name} — ${r.artists} | ${r.album}`);
  if (r.alias.length || r.transNames.length) console.log(`   别名: ${[...r.alias, ...r.transNames].join(" / ")}`);
  console.log(`   评论总数 ${r.commentTotal}，扫描 ${r.scanned} 条`);
  for (const h of r.mikuHits.slice(0, 6)) console.log(`   [初音][赞${h.like}] ${h.user}: ${h.text}`);
  for (const h of r.vsHits.slice(0, 4)) console.log(`   [其他声库][赞${h.like}] ${h.user}: ${h.text}`);
  for (const h of r.ctxHits.slice(0, 4)) console.log(`   [语境][赞${h.like}] ${h.user}: ${h.text}`);
  console.log("");
}
fs.writeFileSync(`${OUT}/miku_comment_verified.json`, JSON.stringify({ generated: new Date().toISOString(), results: out }, null, 1));
console.log(`已写 ${OUT}/miku_comment_verified.json`);
