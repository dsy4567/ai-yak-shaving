// 对「漏计候选」按曲名搜网易云同名歌曲，找是否存在「同作者 + 初音署名」的版本
// 用途：元数据未署名初音时，用同曲其他版本的署名反推真实演唱声库
// 用法: node miku_verify_versions.mjs [输入json]
import { createRequire } from "module";
const require = createRequire("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api/package.json");
const api = require("@neteasecloudmusicapienhanced/api");
const fs = require("fs");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const OUT = "/home/dsy/Projects/temp/music-taste/rpi-logs";
const IN = process.argv[2] || `${OUT}/miku_lyric_verified.json`;
const src = JSON.parse(fs.readFileSync(IN, "utf-8"));
const cands = [...src.unknown, ...src.others];

const MIKU = /初音|ミク|miku|hatsune/i;
const VS = /洛天依|言和|乐正绫|乐正龙牙|徵羽摩柯|墨清弦|心华|星尘|鏡音|镜音|巡音|MEIKO|KAITO|flower|歌愛|歌爱|重音|テト|Teto|GUMI|可不|詩岸|诗岸|苍穹|海伊|赤羽|牧心|IA|音街ウナ|足立レイ|雨衣|弦巻マキ|羽累|绮萱|夏语遥|結月ゆかり|猫村いろは|WhiteCUL|京町セイカ|ずんだ|四国めたん|中性/i;
const norm = (s) => (s || "").toLowerCase().replace(/[\s\u3000()（）【】\[\]「」『』《》・·,，.。!！?？"'“”‘’\-—_~〜♪♡♥]/g, "");
const baseTitle = (s) => (s || "")
  .replace(/[\(（【\[][^\)）】\]]*(feat\.?|ft\.?|cover|ver\.?|remix|中文|日语|日文|原版|翻唱)[^\)）】\]]*[\)）】\]]/gi, "")
  .replace(/(feat\.?|ft\.?)\s*[^\s].*$/i, "")
  .trim();

const results = [];
for (const c of cands) {
  const base = baseTitle(c.name) || c.name;
  const candArtists = (c.artists || "").split(",").map((s) => s.trim()).filter(Boolean);
  let songs = [];
  try {
    const r = await api.search({ keywords: base, type: 1, limit: 30 });
    songs = r.body?.result?.songs || [];
  } catch (e) { console.error(`搜「${base}」失败: ${e.message}`); }
  await sleep(220);
  const same = songs.filter((s) => {
    const sn = norm(s.name), bn = norm(base), cn = norm(c.name);
    return sn === bn || sn === cn || (bn && (sn.startsWith(bn) || bn.startsWith(sn))) || (cn && (sn.startsWith(cn) || cn.startsWith(sn)));
  });
  const sameProd = (s) => (s.artists || []).some((a) => candArtists.includes(a.name));
  const mikuSame = same.filter((s) => MIKU.test((s.artists || []).map((a) => a.name).join(",")) && sameProd(s));
  const mikuOther = same.filter((s) => MIKU.test((s.artists || []).map((a) => a.name).join(",")) && !sameProd(s));
  const vsSame = same.filter((s) => VS.test((s.artists || []).map((a) => a.name).join(",")) && sameProd(s));
  let tier;
  if (mikuSame.length) tier = "A_同作者存在初音署名版本";
  else if (vsSame.length) tier = "B_同作者存在其他声库署名";
  else if (mikuOther.length) tier = "C_仅其他作者有初音署名版本";
  else tier = "D_无同名初音/声库版本";
  results.push({
    ...c, base, tier,
    mikuSame: mikuSame.slice(0, 3).map((s) => `${s.id} ${s.name} — ${(s.artists || []).map((a) => a.name).join(",")} | ${s.album?.name || ""}`),
    mikuOther: mikuOther.slice(0, 3).map((s) => `${s.id} ${s.name} — ${(s.artists || []).map((a) => a.name).join(",")} | ${s.album?.name || ""}`),
    vsSame: vsSame.slice(0, 3).map((s) => `${s.id} ${s.name} — ${(s.artists || []).map((a) => a.name).join(",")} | ${s.album?.name || ""}`),
  });
  console.error(`[${c.id}] ${c.name} → ${tier}`);
}

const sum = (a) => a.reduce((s, r) => s + r.plays, 0);
const tiers = {};
for (const r of results) (tiers[r.tier] ||= []).push(r);
console.log(`\n===== 同名版本核验（${results.length} 首 / ${sum(results)} 次）=====`);
for (const [t, arr] of Object.entries(tiers).sort()) {
  console.log(`${t}: ${arr.length} 首 / ${sum(arr)} 次`);
}
for (const [t, arr] of Object.entries(tiers).sort()) {
  console.log(`\n----- ${t} -----`);
  for (const r of arr.sort((a, b) => b.plays - a.plays)) {
    console.log(`${String(r.plays).padStart(4)}次${r.liked ? "♥" : " "} [${r.id}] ${r.name} — ${r.artists} | ${r.album}`);
    if (r.mikuSame.length) console.log(`      初音版本: ${r.mikuSame.join(" ;; ")}`);
    if (r.vsSame.length) console.log(`      其他声库版本: ${r.vsSame.join(" ;; ")}`);
    if (r.mikuOther.length) console.log(`      他人初音版本: ${r.mikuOther.join(" ;; ")}`);
  }
}
fs.writeFileSync(`${OUT}/miku_version_verified.json`, JSON.stringify({
  generated: new Date().toISOString(),
  summary: Object.fromEntries(Object.entries(tiers).map(([t, a]) => [t, { songs: a.length, plays: sum(a) }])),
  results,
}, null, 1));
console.log(`\n已写 ${OUT}/miku_version_verified.json`);
