// 初音ミク UGC 歌单交集挖掘：搜歌单 → 拉 trackIds → 与本地曲库求交集
// 目的：找出「元数据未署名初音、但确实由初音演唱」的漏计曲目
// 用法: node miku_ugc_mine.mjs [每关键词页数=2] [每页歌单数=30]
import { createRequire } from "module";
const require = createRequire("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api/package.json");
const api = require("@neteasecloudmusicapienhanced/api");
const fs = require("fs");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const ROOT = "/home/dsy/Projects/temp/music-taste";
const OUT = `${ROOT}/rpi-logs`;
const PAGES = Number(process.argv[2] || 2);
const PER = Number(process.argv[3] || 30);

const KWS = [
  "初音ミク", "初音未来", "初音", "miku", "Hatsune Miku",
  "VOCALOID", "ボカロ", "术力口", "V家", "日V",
  "初音ミク 精选", "初音ミク 神曲", "初音ミク 良曲", "初音ミク 同人",
  "初音ミク 翻唱", "初音ミク 合唱", "千本桜", "Project DIVA", "虚拟歌手 初音",
  "初音ミク 专辑", "ボカロ 定番", "VOCALOID 经典",
];

// 与 ip_analysis.py 一致的声库名单（用于判断「当前是否已计入」）
const VSINGERS = [
  "洛天依", "言和", "乐正绫", "乐正龙牙", "徵羽摩柯", "墨清弦",
  "心华", "星尘", "初音未来", "初音ミク", "鏡音", "镜音", "巡音",
  "巡音ルカ", "MEIKO", "KAITO", "flower", "歌爱雪", "歌愛ユイ",
  "重音Teto", "重音テト", "GUMI", "诗岸", "苍穹", "海伊", "赤羽", "牧心",
];
const MIKU = /初音|ミク|miku|hatsune/i;
const MIKU_STRICT = /初音未来|初音ミク/;

const meta = JSON.parse(fs.readFileSync(`${OUT}/song_meta.json`, "utf-8"));
const libPlays = {};      // song_id -> plays
const nameOnly = [];      // 无 song_id 的条目
for (const l of fs.readFileSync(`${OUT}/songs.jsonl`, "utf-8").split("\n")) {
  if (!l.trim()) continue;
  const s = JSON.parse(l);
  if (s.song_id) libPlays[s.song_id] = { plays: s.plays, name: s.name, liked: s.liked };
  else nameOnly.push({ name: s.name, plays: s.plays, liked: s.liked });
}
const libIds = new Set([...Object.keys(meta).map(Number), ...Object.keys(libPlays).map(Number)]);
const norm = (s) => (s || "").toLowerCase().replace(/[\s\u3000()（）【】\[\]「」『』・·,，.。!！?？"'“”‘’\-—_]/g, "");

// ---- 搜歌单 + 拉详情 ----
const seenPl = new Set();
const evById = new Map();     // trackId -> {pls:Set, info}
const nameIndex = new Map();  // 归一化曲名 -> Set(trackId)
let reqCount = 0;
for (const kw of KWS) {
  for (let page = 0; page < PAGES; page++) {
    let pls = [];
    try {
      const ps = await api.search({ keywords: kw, type: 1000, limit: PER, offset: page * PER });
      pls = ps.body?.result?.playlists || [];
    } catch (e) { console.error(`搜「${kw}」p${page} 失败: ${e.message}`); break; }
    reqCount++;
    if (!pls.length) break;
    for (const p of pls) {
      if (seenPl.has(p.id)) continue;
      seenPl.add(p.id);
      await sleep(250);
      try {
        const d = await api.playlist_detail({ id: p.id });
        reqCount++;
        const pl = d.body?.playlist;
        if (!pl) continue;
        const ids = (pl.trackIds || []).map((t) => t.id);
        const tracks = pl.tracks || [];
        const tinfo = new Map(tracks.map((t) => [t.id, t]));
        let hit = 0;
        for (const id of ids) {
          const t = tinfo.get(id);
          if (t) {
            const n = norm(t.name);
            if (!nameIndex.has(n)) nameIndex.set(n, new Set());
            nameIndex.get(n).add(id);
          }
          if (!libIds.has(id)) continue;
          hit++;
          if (!evById.has(id)) evById.set(id, { pls: new Set(), info: t || null });
          evById.get(id).pls.add(`${pl.name}(${pl.playCount || 0})`);
        }
        console.error(`「${kw}」[${pl.id}] ${pl.name} — ${ids.length}曲 库内命中 ${hit}`);
      } catch (e) { console.error(`  [${p.id}] 详情失败: ${e.message}`); }
    }
  }
}
console.error(`\n歌单数 ${seenPl.size}  请求数 ${reqCount}  库内命中曲目 ${evById.size}`);

// ---- 分类 ----
const rows = [];
for (const [sid, ev] of evById) {
  const m = meta[String(sid)];
  const t = ev.info;
  const name = (m && m.name) || (t && t.name) || (libPlays[sid] && libPlays[sid].name) || "";
  const artists = m ? (m.artists || []).filter(Boolean).join(",") : (t ? (t.artists || []).map((a) => a.name).join(",") : "");
  const album = m ? m.album || "" : (t && t.album ? t.album.name : "");
  const hasMeta = !!m;
  const inArtists = MIKU.test(artists);
  const inTitle = MIKU.test(name);
  const anyVsinger = VSINGERS.some((v) => artists.includes(v));
  // 当前 ip_analysis.py 口径：歌手栏任一声库命中 → 出现口径；否则标题兜底
  const countedArtist = MIKU_STRICT.test(artists) || (inArtists && MIKU_STRICT.test(artists));
  const countedTitle = !anyVsinger && MIKU_STRICT.test(name);
  rows.push({
    id: sid, name, artists, album, hasMeta,
    plays: (libPlays[sid] && libPlays[sid].plays) || 0,
    liked: !!(libPlays[sid] && libPlays[sid].liked),
    inArtists, inTitle, counted: countedArtist || countedTitle,
    countedBy: countedArtist ? "artists" : countedTitle ? "title" : null,
    mikuInArtistsStrict: MIKU_STRICT.test(artists),
    latinMikuInArtists: /miku|hatsune/i.test(artists),
    evidence: [...ev.pls],
    evidenceCount: ev.pls.size,
  });
}
// name-only 条目：按曲名匹配
const nameOnlyHits = [];
for (const s of nameOnly) {
  const ids = nameIndex.get(norm(s.name));
  if (!ids) continue;
  const evs = new Set();
  const infos = [];
  for (const id of ids) {
    if (evById.has(id)) for (const e of evById.get(id).pls) evs.add(e);
    infos.push(id);
  }
  nameOnlyHits.push({ name: s.name, plays: s.plays, ids: infos, evidence: [...evs] });
}

const missed = rows.filter((r) => !r.counted).sort((a, b) => b.plays - a.plays);
const counted = rows.filter((r) => r.counted);
const sum = (a) => a.reduce((s, r) => s + r.plays, 0);

console.log(`\n===== 交集汇总 =====`);
console.log(`库内命中 ${rows.length} 首 / ${sum(rows)} 次`);
console.log(`  当前口径已计入初音: ${counted.length} 首 / ${sum(counted)} 次 (歌手栏 ${counted.filter((r) => r.countedBy === "artists").length} 首, 标题兜底 ${counted.filter((r) => r.countedBy === "title").length} 首)`);
console.log(`  当前口径未计入(漏计候选): ${missed.length} 首 / ${sum(missed)} 次`);
console.log(`  其中歌手栏含拉丁 miku/Hatsune 但未被现名单识别: ${missed.filter((r) => r.latinMikuInArtists).length} 首 / ${sum(missed.filter((r) => r.latinMikuInArtists))} 次`);
console.log(`  其中仅标题含初音但因歌手栏已有其他声库而未计: ${missed.filter((r) => r.inTitle).length} 首 / ${sum(missed.filter((r) => r.inTitle))} 次`);
console.log(`\n===== 漏计候选明细（按播放降序）=====`);
for (const r of missed) {
  console.log(`${String(r.plays).padStart(4)}次 ${r.liked ? "♥" : " "} [${r.id}] ${r.name} — ${r.artists} | ${r.album} | 证据${r.evidenceCount}: ${r.evidence.slice(0, 3).join(" / ")}`);
}
console.log(`\n===== 无 song_id 条目按曲名命中 =====`);
for (const h of nameOnlyHits.sort((a, b) => b.plays - a.plays)) {
  console.log(`${String(h.plays).padStart(4)}次 ${h.name} → ids ${h.ids.join(",")} | 证据: ${h.evidence.slice(0, 3).join(" / ")}`);
}

fs.writeFileSync(`${OUT}/miku_ugc_candidates.json`, JSON.stringify({
  generated: new Date().toISOString(),
  keywords: KWS, playlists: seenPl.size,
  summary: {
    hits: rows.length, hitPlays: sum(rows),
    counted: counted.length, countedPlays: sum(counted),
    missed: missed.length, missedPlays: sum(missed),
  },
  missed, counted, nameOnlyHits,
}, null, 1));
console.log(`\n已写 ${OUT}/miku_ugc_candidates.json`);
