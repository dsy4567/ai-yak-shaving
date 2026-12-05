// 阿良良木健（ALLMJ，网易云 artist id 964311）按专辑代表取样抓取
// 样本：18 首跨时期代表曲（每张主要专辑/系列取 1-2 首）+ 5 首同曲重编曲配对版本
// 产物：data/songs.json（元数据 + 歌词含原始 LRC + 热评/最新评论 + 音频路径）、audio/*.mp3
// 用法：node fetch.js
const fs = require("fs");
const path = require("path");
const https = require("https");
const http = require("http");
const { execFileSync } = require("child_process");

const api = require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");

const ARTIST_ID = 964311;
const ROOT = path.resolve(__dirname, "..");
const DATA = path.join(ROOT, "data");
const AUDIO = path.join(ROOT, "audio");
const sleep = ms => new Promise(r => setTimeout(r, ms));

// set: main = 专辑代表主样本；pair = 同曲重编曲配对版本
// pairId 把同一首曲的不同编曲版本串起来
const SAMPLE = [
  // ---- 2013 末日DISCO（出道概念专辑）----
  { id: 28830337, set: "main", albumTrackNo: 1, note: "末日DISCO 同名/主打时代" },
  { id: 28830335, set: "main", albumTrackNo: 2 },
  // ---- 2014 CONNECT ----
  { id: 28828055, set: "main", albumTrackNo: 3 },
  // ---- 2015 恋爱理论 序章 ----
  { id: 33933170, set: "main", albumTrackNo: 4, pairId: "依存症", pairName: "依存症" },
  // ---- 2016 恋爱理论 ----
  { id: 424496525, set: "main", albumTrackNo: 5 },
  { id: 427016438, set: "pair", albumTrackNo: 6, pairId: "ILOVEU", pairName: "I LOVE U" },
  { id: 430026359, set: "pair", albumTrackNo: 7, pairId: "依存症", pairName: "依存症" },
  // ---- 2017-2018 洛天依作品2号 L/O/E/V ----
  { id: 480243094, set: "main", albumTrackNo: 8, pairId: "春风来", pairName: "春风来" },
  { id: 490844034, set: "main", albumTrackNo: 9 },
  { id: 1329820082, set: "main", albumTrackNo: 10, pairId: "告别曲", pairName: "告别曲" },
  { id: 550059604, set: "main", albumTrackNo: 11, pairId: "绝体绝命", pairName: "绝体绝命" },
  // ---- 2019 奇爱人生 LOVE ELEGIA（13 首概念专辑，代表作）----
  { id: 1356379323, set: "main", albumTrackNo: 12 },
  { id: 1333394828, set: "main", albumTrackNo: 13 },
  { id: 1356382227, set: "pair", albumTrackNo: 14, pairId: "春风来", pairName: "春风来" },
  { id: 1356370987, set: "pair", albumTrackNo: 15, pairId: "告别曲", pairName: "告别曲" },
  { id: 1356379213, set: "pair", albumTrackNo: 16, pairId: "绝体绝命", pairName: "绝体绝命" },
  // ---- 2020-2025 异托邦 LOVETOPIA 单曲系列 ----
  { id: 1414173770, set: "main", albumTrackNo: 17 },
  { id: 2021110596, set: "main", albumTrackNo: 18 },
  { id: 2111166995, set: "main", albumTrackNo: 19 },
  { id: 2669093905, set: "main", albumTrackNo: 20 },
  // ---- 2024 最后DISCO ----
  { id: 2113907150, set: "main", albumTrackNo: 21 },
  // ---- 2026 新作 ----
  { id: 3448351066, set: "main", albumTrackNo: 22 },
  { id: 3423630509, set: "main", albumTrackNo: 23 },
];

const CREDIT = /^(作词|作曲|编曲|制作人|出品|发行|监制|混音|母带|录音|吉他|贝斯|和声|键盘|鼓|弦乐|OP|SP|词|曲|录音室|统筹|企划|封面|文案|策划|调教|调|绘|视|PV|演唱|原唱|翻唱|统筹|人声)\s*[:：]/;
const CREDIT_BRACKET = /^[\[【]?(作词|作曲|编曲|制作人|混音|母带|吉他|贝斯|和声|调教|绘|PV|曲绘|映像)[\]】]?\s*[:：]/;

function cleanLyric(raw) {
  if (!raw) return "";
  return raw
    .split(/\r?\n/)
    .map(l => l.replace(/^(\[[^\]]*\])+/, "").trim())
    .filter(l => l && !CREDIT.test(l) && !CREDIT_BRACKET.test(l))
    .join("\n");
}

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

function mediaDuration(file) {
  try {
    return Number(execFileSync("ffprobe", ["-v", "error", "-show_entries", "format=duration",
      "-of", "csv=p=0", file]).toString().trim());
  } catch {
    return 0;
  }
}

function downloadOnce(url, dest) {
  return new Promise((resolve, reject) => {
    const mod = url.startsWith("https") ? https : http;
    const req = mod.get(url, { headers: { "User-Agent": "Mozilla/5.0", Referer: "https://music.163.com/" } }, res => {
      if (res.statusCode >= 300 && res.statusCode < 400 && res.headers.location) {
        return downloadOnce(res.headers.location, dest).then(resolve, reject);
      }
      if (res.statusCode !== 200) return reject(new Error("HTTP " + res.statusCode));
      const f = fs.createWriteStream(dest);
      res.pipe(f);
      res.on("error", reject);
      f.on("finish", () => f.close(() => resolve(dest)));
      f.on("error", reject);
    });
    req.on("error", reject);
  });
}

async function download(url, dest, retries = 4) {
  for (let i = 0; i < retries; i++) {
    try {
      return await downloadOnce(url, dest);
    } catch (e) {
      fs.existsSync(dest) && fs.unlinkSync(dest);
      if (i === retries - 1) throw e;
      await sleep(1500 * (i + 1));
    }
  }
}

async function fetchAudio(id, file, expectSec) {
  for (const level of ["exhigh", "higher", "standard"]) {
    try {
      const su = await call("song_url", { id, level, br: 320000 });
      const data = Array.isArray(su.data) ? su.data[0] : su.data;
      if (!data || !data.url) throw new Error(`${level} 无可用音频（版权限制）`);
      await download(data.url, file);
      const got = mediaDuration(file);
      if (expectSec > 0 && got < expectSec * 0.85) {
        fs.existsSync(file) && fs.unlinkSync(file);
        throw new Error(`${level} 只拿到 ${got.toFixed(0)}s 试听（全曲 ${expectSec.toFixed(0)}s）`);
      }
      return { bytes: data.size, br: data.br, level };
    } catch (e) {
      if (e.message.startsWith(level)) continue;
      throw e;
    }
  }
  throw new Error("所有音质档位均不可用或只返回试听");
}

async function main() {
  fs.mkdirSync(DATA, { recursive: true });
  fs.mkdirSync(AUDIO, { recursive: true });

  const out = [];
  for (let p = 0; p < SAMPLE.length; p++) {
    const base = SAMPLE[p];
    const i = out.length + 1;
    const d = (await call("song_detail", { ids: String(base.id) })).songs[0];
    const item = {
      index: i,
      sampleSet: base.set,
      albumTrackNo: base.albumTrackNo,
      pairId: base.pairId || null,
      pairName: base.pairName || null,
      id: base.id,
      name: d.name,
      alias: (d.alia || []).join("/"),
      artists: (d.ar || []).map(a => a.name),
      album: (d.al || {}).name || "",
      albumId: d.al && d.al.id,
      durationMs: d.dt || 0,
      publishTime: d.publishTime || (d.al && d.al.publishTime) || 0,
      lyrics: "",
      lyricsRawLrc: "",
      hotComments: [],
      latestComments: [],
    };

    const file = path.join(AUDIO, `${String(i).padStart(2, "0")}-${base.id}.mp3`);
    const expectSec = (item.durationMs || 0) / 1000;
    let ok = false;
    if (fs.existsSync(file) && mediaDuration(file) > expectSec * 0.85) {
      ok = true;
    } else {
      try {
        const info = await fetchAudio(base.id, file, expectSec);
        item.audioBytes = info.bytes;
        item.audioLevel = info.level;
        ok = true;
      } catch (e) {
        item.audioError = e.message;
        fs.existsSync(file) && fs.unlinkSync(file);
      }
    }
    if (!ok) {
      console.log(`[失败] ${item.name}：${item.audioError}`);
      process.exitCode = 1;
      continue;
    }
    item.audioFile = path.relative(ROOT, file);

    try {
      const l = await call("lyric", { id: base.id });
      item.lyricsRawLrc = (l.lrc && l.lrc.lyric) || "";
      item.lyrics = cleanLyric(item.lyricsRawLrc);
    } catch (e) {
      item.lyricError = e.message;
    }

    try {
      const c = await call("comment_music", { id: base.id, limit: 50, offset: 0 });
      const pick = x => ({ user: x.user && x.user.nickname, liked: x.likedCount, time: x.time, content: x.content });
      item.hotComments = (c.hotComments || []).slice(0, 15).map(pick);
      item.latestComments = (c.comments || []).slice(0, 15).map(pick);
      item.totalComments = c.total || 0;
    } catch (e) {
      item.commentError = e.message;
    }

    out.push(item);
    const dur = (item.durationMs / 1000).toFixed(0);
    console.log(`[${String(item.index).padStart(2, "0")}] ${item.name} | ${item.artists.join("/")} | ${dur}s | 歌词${item.lyrics ? "✓" : "✗"}(${item.lyrics.length}字) 热评${item.hotComments.length} 评论${item.totalComments}`);
    await sleep(400);
  }

  const result = {
    artist: { id: ARTIST_ID, name: "阿良良木健", alias: ["ALLMJ"] },
    fetchedAt: new Date().toISOString(),
    sampleRule: "按专辑/系列代表取样：2013 末日DISCO 起每张主要专辑或单曲系列取 1-2 首（18 首），另取 5 首同曲不同编曲版本（恋爱理论/奇爱人生重编曲）作配对对照；排除伴奏、全专辑混成版、翻唱与 Short Ver.",
    count: out.length,
    songs: out,
  };
  fs.writeFileSync(path.join(DATA, "songs.json"), JSON.stringify(result, null, 2), "utf8");
  console.log(`完成：data/songs.json（${out.length} 首）`);
}

main().catch(e => {
  console.error(e);
  process.exit(1);
});
