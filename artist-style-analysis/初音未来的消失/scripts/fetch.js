// 单曲抓取：搜索「初音未来的消失」→ 取热度最高版本 → 元数据/LRC/歌词/热评 + 320k 音频
// 用法：node fetch.js
const fs = require("fs");
const path = require("path");
const https = require("https");
const http = require("http");

const api = require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");

const ROOT = path.resolve(__dirname, "..");
const DATA = path.join(ROOT, "data");
const AUDIO = path.join(ROOT, "audio");
const KEYWORD = "初音未来的消失";
const sleep = ms => new Promise(r => setTimeout(r, ms));

async function call(name, params, retries = 3) {
    for (let i = 0; i < retries; i++) {
        try {
            const res = await api[name](params);
            if (!res.body) throw new Error("empty body");
            return res.body;
        } catch (e) {
            if (i === retries - 1) throw e;
            await sleep(800 * (i + 1));
        }
    }
}

function download(url, dest) {
    return new Promise((resolve, reject) => {
        const mod = url.startsWith("https") ? https : http;
        const req = mod.get(url, { headers: { "User-Agent": "Mozilla/5.0", Referer: "https://music.163.com/" } }, res => {
            if (res.statusCode >= 300 && res.statusCode < 400 && res.headers.location) {
                return download(res.headers.location, dest).then(resolve, reject);
            }
            if (res.statusCode !== 200) return reject(new Error("HTTP " + res.statusCode));
            const f = fs.createWriteStream(dest);
            res.pipe(f);
            f.on("finish", () => f.close(() => resolve(dest)));
            f.on("error", reject);
        });
        req.on("error", reject);
        req.setTimeout(60000, () => req.destroy(new Error("timeout")));
    });
}

function cleanLyric(raw) {
    return (raw || "")
        .split(/\r?\n/)
        .filter(l => !/^\[[^\]]*\]\s*$/.test(l))
        .map(l => l.replace(/^(\[[^\]]*\])+/, "").trim())
        .filter(Boolean)
        .join("\n");
}

async function main() {
    fs.mkdirSync(DATA, { recursive: true });
    fs.mkdirSync(AUDIO, { recursive: true });

    const search = await call("cloudsearch", { keywords: KEYWORD, limit: 30, type: 1 });
    const candidates = (search.result && search.result.songs) || [];
    const picked = candidates
        .filter(s => /初音ミクの消失|初音未来的消失/.test(s.name))
        .sort((a, b) => (b.pop || 0) - (a.pop || 0))[0];
    if (!picked) throw new Error("未找到曲目");

    const detail = await call("song_detail", { ids: String(picked.id) });
    const song = detail.songs[0];

    const lyric = await call("lyric", { id: picked.id });
    const hot = await call("comment_music", { id: picked.id, limit: 30 });
    const latest = await call("comment_new", { id: picked.id, limit: 20 });

    const urlBody = await call("song_url", { id: String(picked.id), level: "exhigh" });
    const audio = urlBody.data[0];
    if (!audio.url) throw new Error("无可用音频地址");

    const audioFile = path.join(AUDIO, `${picked.id}.mp3`);
    await download(audio.url, audioFile);

    const out = {
        query: KEYWORD,
        selection: {
            rule: "cloudsearch 结果中 pop 最高且歌名匹配",
            pop: picked.pop,
            candidates: candidates
                .filter(s => /初音ミクの消失|初音未来的消失/.test(s.name))
                .map(s => ({ id: s.id, name: s.name, artists: (s.ar || []).map(a => a.name), album: (s.al || {}).name, pop: s.pop, fee: s.fee, durationMs: s.dt }))
        },
        song: {
            id: song.id,
            name: song.name,
            alias: song.alia || [],
            artists: (song.ar || []).map(a => a.name),
            album: song.al && song.al.name,
            albumId: song.al && song.al.id,
            durationMs: song.dt,
            publishTime: song.publishTime || (song.al && song.al.publishTime) || 0,
            mvid: song.mv
        },
        lyric: {
            plain: cleanLyric(lyric.lrc && lyric.lrc.lyric),
            rawLrc: (lyric.lrc && lyric.lrc.lyric) || "",
            translated: (lyric.tlyric && lyric.tlyric.lyric) || ""
        },
        hotComments: (hot.hotComments || []).map(c => ({ user: c.user && c.user.nickname, liked: c.likedCount, content: c.content })),
        totalComments: hot.total || 0,
        latestComments: (latest.comments || []).map(c => ({ user: c.user && c.user.nickname, liked: c.likedCount, content: c.content })),
        audio: {
            file: path.relative(ROOT, audioFile),
            urlLevel: audio.level,
            type: audio.type,
            sr: audio.sr,
            size: audio.size,
            timeMs: audio.time
        }
    };

    fs.writeFileSync(path.join(DATA, "song.json"), JSON.stringify(out, null, 2));
    console.log(`picked ${picked.id} ${picked.name} pop=${picked.pop} album=${out.song.album}`);
    console.log(`audio ${audioFile} ${audio.size} bytes, sr=${audio.sr}`);
}

main().catch(e => { console.error(e); process.exit(1); });
