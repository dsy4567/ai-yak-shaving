// 洛天依官方生贺曲 2021–2026 元数据 / 歌词抓取
// 产物：data/series.json
// 用法：node fetch.js
const fs = require("fs");
const path = require("path");

const api = require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");

const ROOT = path.resolve(__dirname, "..");
const DATA = path.join(ROOT, "data");
const LOCAL_LYRICS = "/home/dsy/Downloads/洛天依_蝴蝶_珍珠_风之子_歌词合集.txt";

const SONGS = [
  { year: 2021, id: 1979007507, audioFile: "audio/2021-夏虫.m4s", fmt: "AAC 48kHz ~133kbps" },
  { year: 2022, id: 1963053471, audioFile: "audio/2022-光与影的对白.mp3", fmt: "MP3 48kHz 128kbps" },
  { year: 2023, id: 2062921141, audioFile: "audio/2023-月华舞.mp3", fmt: "MP3 44.1kHz 128kbps" },
  { year: 2024, id: 2604528476, audioFile: "audio/2024-再声Recall-中文版.mp3", fmt: "MP3 44.1kHz 192kbps（osu 谱面包 audio.mp3，中文版）", localLyrics: "data/再声Recall-中文版-歌词.txt", chineseVersion: true },
  { year: 2025, id: null, name: "珍珠", audioFile: "audio/2025-珍珠.flac", fmt: "FLAC 48kHz ~1786kbps（用户提供无损）" },
  { year: 2026, id: 3402764238, audioFile: "audio/2026-风之子.flac", fmt: "FLAC 48kHz ~1767kbps（云盘）" },
];

const CREDIT_WORDS = /(作词|作曲|编曲|制作人|出品|发行|监制|混音|母带|录音|吉他|贝斯|Bass|和声|键盘|鼓|弦乐|钢琴|弦乐编写|OP|SP|录音室|统筹|企划|封面|文案|策划|调教|调声|PV|视频|音乐监制|视频监制|版权|翻译|Lyricist|Composer|Arrange|Mixing|Mastering|Production|Supervisor|Producer|Publisher|Translator)/i;

function isCredit(line) {
  if (CREDIT_WORDS.test(line) || /^版权声明/.test(line)) return true;
  // 形如「笛萧 : 某某」的短署名行
  return /^[^，。！？；\s]{1,14}\s*[:：]/.test(line);
}

function cleanLyric(raw) {
  if (!raw) return "";
  return raw
    .split(/\r?\n/)
    .map(l => l.replace(/^(\[[^\]]*\])+/, "").trim())
    .filter(l => l && !isCredit(l))
    .join("\n");
}

// 从本地合集里抽取《珍珠》歌词正文
function localPearlLyrics() {
  const txt = fs.readFileSync(LOCAL_LYRICS, "utf8").replace(/\r/g, "");
  const m = txt.split(/【第二首】珍珠/)[1].split(/【第三首】/)[0];
  const body = m.split(/─{5,}/)[1] || "";
  return {
    lyrics: body.split("\n").map(s => s.trim())
      .filter(s => s && !/^[═─]{5,}$/.test(s)).join("\n"),
    creditsRaw: body,
  };
}

// 解析中文版歌词文件：STAFF 头 + 正文
function parseChineseLyrics(file) {
  const txt = fs.readFileSync(file, "utf8").replace(/\r/g, "");
  const staffPart = txt.split(/——STAFF（中文版）——/)[1].split(/——正文——/)[0] || "";
  const staff = {};
  for (const line of staffPart.split("\n")) {
    const m = line.match(/^([^：:]+)[：:]\s*(.+)$/);
    if (m) staff[m[1].trim()] = m[2].trim();
  }
  const body = txt.split(/——正文——/)[1] || "";
  const lyrics = body.split("\n")
    .map(x => x.trim())
    .filter(x => x && !/^[（(].*[）)]$/.test(x))
    .join("\n");
  return { staff, lyrics };
}

function beijing(dateStr) {
  if (!dateStr) return null;
  // 网易云 publishTime 为 UTC 毫秒；统一显示为 Asia/Shanghai 日期
  const d = new Date(dateStr);
  return new Date(d.getTime() + 8 * 3600 * 1000).toISOString().slice(0, 19).replace("T", " ");
}

async function one(s) {
  if (!s.id) {
    const local = localPearlLyrics();
    return {
      year: s.year, id: null, name: "珍珠",
      artists: ["洛天依Official"], artistIds: [],
      album: "珍珠（单曲）", albumId: null, albumPublishTime: "2025-07-12",
      durationMs: 201429, publishTime: "2025-07-12 00:00:00",
      fee: null,
      lyrics: local.lyrics,
      lyricsRawLrc: null,
      lyricsSource: "本地歌词合集（QQ 音乐官方版署名），无 LRC 时间戳",
      hotComments: [], totalComments: null,
      audioFile: s.audioFile, audioFormat: s.fmt,
      note: "网易云无官方条目，仅有翻唱/搬运；官方版见 QQ 音乐",
    };
  }
  const detail = (await api.song_detail({ ids: String(s.id) })).body;
  const d = detail.songs[0];
  const lyric = (await api.lyric({ id: s.id })).body;
  let hot = { hotComments: [], total: null };
  try {
    const h = (await api.comment_music({ id: s.id, limit: 10 })).body;
    hot = { hotComments: h.hotComments || [], total: h.total };
  } catch (e) { /* 评论可选 */ }

  const rawLrc = (lyric.lrc && lyric.lrc.lyric) || "";
  if (s.localLyrics) {
    const local = parseChineseLyrics(path.join(ROOT, s.localLyrics));
    return {
      year: s.year, id: s.id, name: "再声 Recall（中文版）",
      neteaseName: d.name,
      artists: d.ar.map(a => a.name), artistIds: d.ar.map(a => a.id),
      album: d.al.name, albumId: d.al.id,
      albumPublishTime: beijing(d.publishTime || d.al.publishTime),
      durationMs: 223760,
      publishTime: "2024-07-05",
      fee: d.fee,
      lyrics: local.lyrics,
      lyricsRawLrc: null,
      lyricsSource: "B 站官方 PV 中文版（词 举烛），无官方 LRC；行时间需估算",
      lyricsAnchorRawLrc: rawLrc,
      lyricsAnchorSource: "网易云同曲日文版 LRC（词曲 石井伸昂），仅借作段落时间锚点",
      staff: local.staff,
      hotComments: hot.hotComments.map(c => ({ user: c.user && c.user.nickname, liked: c.likedCount, content: c.content })),
      totalComments: hot.total,
      audioFile: s.audioFile, audioFormat: s.fmt,
      note: "中文版为十二周年生贺 PV 口径；网易云/QQ 官方条目为日文版，故音频与歌词改用 osz 中文版 + 用户提供文本",
    };
  }
  return {
    year: s.year, id: s.id, name: d.name,
    artists: d.ar.map(a => a.name), artistIds: d.ar.map(a => a.id),
    album: d.al.name, albumId: d.al.id,
    albumPublishTime: beijing(d.publishTime || d.al.publishTime),
    durationMs: d.dt,
    publishTime: beijing(d.publishTime),
    fee: d.fee,
    lyrics: cleanLyric(rawLrc),
    lyricsRawLrc: rawLrc,
    lyricsSource: "网易云 LRC",
    hotComments: hot.hotComments.map(c => ({ user: c.user && c.user.nickname, liked: c.likedCount, content: c.content })),
    totalComments: hot.total,
    audioFile: s.audioFile, audioFormat: s.fmt,
  };
}

(async () => {
  fs.mkdirSync(DATA, { recursive: true });
  const songs = [];
  for (const s of SONGS) {
    const rec = await one(s);
    songs.push(rec);
    console.log(`OK ${rec.year} ${rec.name} / ${rec.album} / ${(rec.durationMs / 1000).toFixed(1)}s / LRC ${rec.lyricsRawLrc ? "有" : "无"}`);
  }
  fs.writeFileSync(path.join(DATA, "series.json"),
    JSON.stringify({ generatedAt: new Date().toISOString(), songs }, null, 2), "utf8");
  console.log("写出 data/series.json");
})().catch(e => { console.error("ERR", e && e.message); process.exit(1); });
