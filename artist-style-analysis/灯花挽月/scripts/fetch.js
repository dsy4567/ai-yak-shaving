// 下载「灯花挽月」主版本：元数据 + 歌词 + 热评 + 320k 音频
const fs = require("fs");
const path = require("path");
const https = require("https");
const http = require("http");
const { execFileSync } = require("child_process");

const api = require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");

const ID = 2757646601;
const ROOT = path.resolve(__dirname, "..");
const DATA = path.join(ROOT, "data");
const AUDIO = path.join(ROOT, "audio");
fs.mkdirSync(DATA, { recursive: true });
fs.mkdirSync(AUDIO, { recursive: true });

const sleep = ms => new Promise(r => setTimeout(r, ms));

async function call(name, params, retries = 3) {
    for (let i = 0; i < retries; i++) {
        try {
            const res = await api[name](params);
            if (!res.body || res.body.code !== 200) throw new Error("code " + (res.body && res.body.code));
            return res.body;
        } catch (e) {
            if (i === retries - 1) throw e;
            await sleep(1000 * (i + 1));
        }
    }
}

function download(url, dest, retries = 3) {
    return new Promise((resolve, reject) => {
        const attempt = n => {
            const mod = url.startsWith("https") ? https : http;
            const req = mod.get(url, {
                headers: { "User-Agent": "Mozilla/5.0", Referer: "https://music.163.com/" }
            }, res => {
                if (res.statusCode >= 300 && res.statusCode < 400 && res.headers.location)
                    return download(res.headers.location, dest, retries).then(resolve, reject);
                if (res.statusCode !== 200) {
                    res.resume();
                    return n > 0 ? setTimeout(() => attempt(n - 1), 1200) : reject(new Error("HTTP " + res.statusCode));
                }
                const f = fs.createWriteStream(dest);
                res.pipe(f);
                f.on("finish", () => f.close(() => resolve(dest)));
                f.on("error", err => { fs.unlink(dest, () => {}); reject(err); });
            });
            req.on("error", err => {
                fs.unlink(dest, () => {});
                n > 0 ? setTimeout(() => attempt(n - 1), 1200) : reject(err);
            });
        };
        attempt(retries);
    });
}

async function main() {
    const detail = (await api.song_detail({ ids: String(ID) })).body;
    const s = detail.songs[0];
    const album = (await api.album({ id: s.al.id })).body.album || {};

    let lrc = "", lrcRaw = "";
    try {
        const l = (await call("lyric", { id: ID })).lrc;
        lrcRaw = (l && l.lyric) || "";
        lrc = lrcRaw;
    } catch (e) { console.log("歌词失败", e.message); }

    let hot = [], total = 0;
    try {
        const c = await call("comment_music", { id: ID, limit: 30, offset: 0 });
        hot = c.hotComments || [];
        total = c.total || 0;
    } catch (e) { console.log("评论失败", e.message); }

    let audioFile = null, urlInfo = null;
    for (const level of ["exhigh", "higher", "standard"]) {
        const u = await api.song_url({ id: ID, level, br: 320000 });
        const d = u.body.data && u.body.data[0];
        if (!d || !d.url) continue;
        const ext = (d.type || "mp3");
        const dest = path.join(AUDIO, `01-${ID}.${ext}`);
        await download(d.url, dest);
        const probe = execFileSync("ffprobe", [
            "-v", "error", "-show_entries", "format=duration,bit_rate",
            "-of", "json", dest
        ]).toString();
        const fmt = JSON.parse(probe).format;
        const dur = parseFloat(fmt.duration);
        console.log(`[${level}] ${Math.round(dur)}s ${Math.round(fmt.bit_rate / 1000)}kbps ${(d.size / 1e6).toFixed(1)}MB`);
        if (dur >= s.dt / 1000 * 0.85) {
            audioFile = path.relative(ROOT, dest);
            urlInfo = { level, durationSec: dur, bitrateKbps: Math.round(fmt.bit_rate / 1000) };
            break;
        }
        fs.unlinkSync(dest);
        console.log("  时长不足，降档重试");
    }

    const out = {
        id: ID,
        name: s.name,
        artists: s.ar.map(a => a.name),
        artistsIds: s.ar.map(a => a.id),
        album: s.al.name,
        albumId: s.al.id,
        albumPublishTime: album.publishTime || 0,
        company: album.company || "",
        durationMs: s.dt,
        publishTime: s.publishTime || 0,
        fee: s.fee,
        popularity: s.popularity,
        lyricsRawLrc: lrcRaw,
        lyrics: lrc,
        hotComments: hot,
        totalComments: total,
        audioUrl: null,
        audioFile,
        urlInfo
    };
    fs.writeFileSync(path.join(DATA, "song.json"), JSON.stringify(out, null, 2));
    console.log("已保存 data/song.json，音频:", audioFile);
}

main().catch(e => { console.error("ERR", e.message); process.exit(1); });
