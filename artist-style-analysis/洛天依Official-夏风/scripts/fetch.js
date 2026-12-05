// 洛天依Official《夏风》（网易云 id 27908605）单曲抓取
// 产物：data/songs.json（元数据 + 原始 LRC + 清洗歌词 + 热评/最新评论 + 音频路径）、audio/01-27908605.mp3
// 用法：node fetch.js
const fs = require("fs");
const path = require("path");
const https = require("https");
const http = require("http");
const { execFileSync } = require("child_process");

const api = require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");

const SONG_ID = 27908605;
const ROOT = path.resolve(__dirname, "..");
const DATA = path.join(ROOT, "data");
const AUDIO = path.join(ROOT, "audio");
const sleep = ms => new Promise(r => setTimeout(r, ms));

const CREDIT = /^(作词|作曲|编曲|制作人|出品|发行|监制|混音|母带|录音|吉他|贝斯|和声|键盘|鼓|弦乐|OP|SP|词|曲|录音室|统筹|企划|封面|文案|策划|调教|调|绘|视|PV)\s*[:：]/;

function cleanLyric(raw) {
    if (!raw) return "";
    return raw
        .split(/\r?\n/)
        .map(l => l.replace(/^(\[[^\]]*\])+/, "").trim())
        .filter(l => l && !CREDIT.test(l))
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
            const out = fs.createWriteStream(dest);
            res.pipe(out);
            out.on("finish", () => out.close(resolve));
            out.on("error", reject);
        });
        req.on("error", reject);
        req.setTimeout(60000, () => req.destroy(new Error("timeout")));
    });
}

async function main() {
    fs.mkdirSync(DATA, { recursive: true });
    fs.mkdirSync(AUDIO, { recursive: true });

    const detail = await call("song_detail", { ids: String(SONG_ID) });
    const s = detail.songs[0];
    const album = await call("album", { id: s.al.id });
    const lyric = await call("lyric", { id: SONG_ID });
    const hot = await call("comment_music", { id: SONG_ID, limit: 30 });
    const latest = await call("comment_new", { id: SONG_ID, type: 0, sortType: 3, pageSize: 50, pageNo: 1 });

    const rawLrc = (lyric.lrc && lyric.lrc.lyric) || "";
    const transLrc = (lyric.tlyric && lyric.tlyric.lyric) || "";

    const audioFile = `audio/01-${SONG_ID}.mp3`;
    let audioUrl = "";
    for (const br of [320000, 192000, 128000]) {
        try {
            const u = await call("song_url", { id: SONG_ID, br });
            const item = (u.data || [])[0];
            if (item && item.url) { audioUrl = item.url; break; }
        } catch (e) { /* 降档重试 */ }
    }
    if (!audioUrl) throw new Error("拿不到音频地址");

    const dest = path.join(ROOT, audioFile);
    for (let i = 0; i < 4; i++) {
        try {
            if (fs.existsSync(dest)) fs.unlinkSync(dest);
            await downloadOnce(audioUrl, dest);
            const got = mediaDuration(dest);
            if (got >= s.dt / 1000 * 0.95) break;
            throw new Error(`时长不足 ${got}s`);
        } catch (e) {
            if (i === 3) throw e;
            await sleep(1500 * (i + 1));
        }
    }

    const record = {
        index: 1,
        id: SONG_ID,
        name: s.name,
        alias: s.alia || [],
        artists: s.ar.map(a => a.name),
        artistIds: s.ar.map(a => a.id),
        album: s.al.name,
        albumId: s.al.id,
        albumPublishTime: album.album && album.album.publishTime,
        durationMs: s.dt,
        publishTime: s.publishTime,
        lyrics: cleanLyric(rawLrc),
        lyricsRawLrc: rawLrc,
        lyricsTranslationLrc: transLrc,
        hotComments: (hot.hotComments || []).map(c => ({ user: c.user && c.user.nickname, liked: c.likedCount, content: c.content })),
        latestComments: (latest.comments || []).map(c => ({ user: c.user && c.user.nickname, liked: c.likedCount, content: c.content })),
        totalComments: hot.total,
        audioUrl,
        audioFile,
        audioDurationSec: mediaDuration(dest)
    };
    fs.writeFileSync(path.join(DATA, "songs.json"), JSON.stringify({ songs: [record] }, null, 2), "utf8");
    console.log(`OK ${s.name} / ${s.ar.map(a => a.name).join(",")} / ${record.audioDurationSec}s / 评论 ${record.totalComments}`);
}

main().catch(e => { console.error("ERR", e.message); process.exit(1); });
