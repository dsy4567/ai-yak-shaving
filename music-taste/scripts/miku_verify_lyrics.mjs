// 对歌单交集里的「漏计候选」逐首拉歌词署名，判定是否真由初音演唱
// 用法: node miku_verify_lyrics.mjs [输入json=../rpi-logs/miku_playlist_review.json]
import { createRequire } from "module";
const require = createRequire("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api/package.json");
const api = require("@neteasecloudmusicapienhanced/api");
const fs = require("fs");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const OUT = "/home/dsy/Projects/temp/music-taste/rpi-logs";
const IN = process.argv[2] || `${OUT}/miku_playlist_review.json`;
const src = JSON.parse(fs.readFileSync(IN, "utf-8"));
const cands = src.missed;

const MIKU = /初音|ミク|miku|hatsune/i;
const OTHER_VS = /洛天依|言和|乐正绫|乐正龙牙|徵羽摩柯|墨清弦|心华|星尘|鏡音|镜音|巡音|MEIKO|KAITO|flower|歌愛|歌爱|重音|テト|Teto|GUMI|可不|詩岸|诗岸|苍穹|海伊|赤羽|牧心|IA|音街ウナ|足立レイ|雨衣|弦巻マキ|羽累|绮萱|夏语遥|ノイ|中性|ずんだ|四国めたん|ずんだもん|AI|結月ゆかり|猫村いろは|WhiteCUL|京町セイカ|ずんだ/i;
const CREDIT = /(作词|作曲|编曲|制作人|调教|调声|混音|演唱|歌手|歌|Vocal|VOCAL|Vo|和声|吉他|贝斯|鼓|弦乐|母带|监制|出品|编曲|Arranger|Guitar|Bass|Drums|Mix|Master)/i;

const out = [];
for (const c of cands) {
  let lrc = "";
  try {
    const r = await api.lyric({ id: c.id });
    lrc = r.body?.lrc?.lyric || "";
  } catch (e) { lrc = ""; }
  await sleep(200);
  const lines = lrc.split("\n");
  const creditLines = lines.filter((l) => CREDIT.test(l)).slice(0, 20);
  const creditText = creditLines.join(" \n ");
  const mikuInCredit = MIKU.test(creditText);
  const otherInCredit = OTHER_VS.test(creditText);
  const mikuInBody = MIKU.test(lrc.replace(creditText, ""));
  out.push({
    ...c,
    lyricCredits: creditLines.map((l) => l.replace(/^\[[\d:.]+\]/, "").trim()),
    mikuInCredit, otherInCredit, mikuInBody,
    hasLyric: !!lrc.trim(),
  });
  console.error(`[${c.id}] ${c.name} — credit初音:${mikuInCredit} 其他声库:${otherInCredit}`);
}

const confirmed = out.filter((r) => r.mikuInCredit);
const others = out.filter((r) => !r.mikuInCredit && r.otherInCredit);
const unknown = out.filter((r) => !r.mikuInCredit && !r.otherInCredit);
const sum = (a) => a.reduce((s, r) => s + r.plays, 0);

console.log(`\n===== 歌词署名核验结果（候选 ${out.length} 首 / ${sum(out)} 次）=====`);
console.log(`A 署名含初音（确认漏计）: ${confirmed.length} 首 / ${sum(confirmed)} 次`);
console.log(`B 署名含其他声库、无初音: ${others.length} 首 / ${sum(others)} 次`);
console.log(`C 署名无任何声库（待人工）: ${unknown.length} 首 / ${sum(unknown)} 次`);

const show = (title, arr) => {
  console.log(`\n----- ${title} -----`);
  for (const r of arr.sort((a, b) => b.plays - a.plays)) {
    console.log(`${String(r.plays).padStart(4)}次${r.liked ? "♥" : " "} [${r.id}] ${r.name} — ${r.artists} | ${r.album}`);
    if (r.lyricCredits.length) console.log(`      署名: ${r.lyricCredits.slice(0, 6).join(" / ")}`);
  }
};
show("A 确认初音演唱但元数据未署名", confirmed);
show("C 署名无初音也无其他声库（需人工判断）", unknown);
show("B 其他声库（非初音）", others);

fs.writeFileSync(`${OUT}/miku_lyric_verified.json`, JSON.stringify({
  generated: new Date().toISOString(),
  summary: { candidates: out.length, confirmed: confirmed.length, confirmedPlays: sum(confirmed),
    otherVsinger: others.length, otherPlays: sum(others), unknown: unknown.length, unknownPlays: sum(unknown) },
  confirmed, unknown, others,
}, null, 1));
console.log(`\n已写 ${OUT}/miku_lyric_verified.json`);
