// 鸟爷ToriSama（网易云 artist id 1032272）全量抓取
// 样本：歌手页全部 13 条（含 off vocal / 伴奏 / 钢琴改编），不做去重
// 目的：保留伴奏轨，供「编曲 vs 人声」差分与调教特征分析
// 产物：data/songs.json、audio/*.mp3
// 用法：node fetch.js
const fs = require("fs");
const path = require("path");
const https = require("https");
const http = require("http");
const { execFileSync } = require("child_process");

const api = require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");

const ARTIST_ID = 1032272;
const ROOT = path.resolve(__dirname, "..");
const DATA = path.join(ROOT, "data");
const AUDIO = path.join(ROOT, "audio");
const sleep = ms => new Promise(r => setTimeout(r, ms));

const CREDIT = /^(作词|作曲|作编曲|编曲|制作人|出品|发行|监制|混音|母带|录音|吉他|贝斯|和声|键盘|鼓|弦乐|OP|SP|词|曲|录音室|统筹|企划|封面|文案|策划|调教|调校|曲绘|绘图|绘|映像|视|PV|演唱|协力|英译|音乐|画师|混音师)\s*[:：/·]/;

function cleanLyric(raw) {
    if (!raw) return "";
    return raw
        .split(/\r?\n/)
        .map(l => l.replace(/^(\[[^\]]*\])+/, "").trim())
        .filter(l => l && !CREDIT.test(l))
        .join("\n");
}

// 版本类型判定：用于后续把「原曲」与「伴奏」配对做差分
function classify(name) {
    if (/(off\s*vocal|伴奏|instrumental|inst\.?\b)/i.test(name)) return "offvocal";
    if (/piano/i.test(name)) return "piano-arrangement";
    return "original";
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
                return download(res.headers.location, dest).then(resolve, reject);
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

    let all = [];
    for (let off = 0; off < 300; off += 100) {
        const r = await call("artist_songs", { id: ARTIST_ID, limit: 100, offset: off, order: "hot" });
        const s = r.songs || [];
        all = all.concat(s);
        if (s.length < 100) break;
    }

    const excluded = [];
    const out = [];
    for (const base of all) {
        const i = out.length + 1;
        const d = (await call("song_detail", { ids: String(base.id) })).songs[0] || base;
        const item = {
            index: i,
            id: base.id,
            name: d.name,
            alias: (d.alia || []).join("/"),
            artists: (d.ar || []).map(a => a.name),
            album: (d.al || {}).name || "",
            albumId: d.al && d.al.id,
            type: classify(d.name),
            durationMs: d.dt || 0,
            publishTime: d.publishTime || (d.al && d.al.publishTime) || 0,
            popularity: base.pop,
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
            excluded.push({ id: base.id, name: item.name, reason: "音频不可得：" + item.audioError });
            console.log(`[跳过] ${item.name}：${item.audioError}`);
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
        console.log(`[${out.length}] ${item.name} | ${item.type} | ${item.artists.join("/")} | ${(item.durationMs / 1000).toFixed(0)}s | 歌词${item.lyrics ? "✓" : "✗"} 热评${item.hotComments.length} 音频✓`);
        await sleep(400);
    }

    const result = {
        artist: { id: ARTIST_ID, name: "鸟爷ToriSama" },
        fetchedAt: new Date().toISOString(),
        sampleRule: "歌手页全部条目，含 off vocal/伴奏/钢琴改编，不去重（用于编曲-人声差分）",
        count: out.length,
        excluded,
        songs: out,
    };
    fs.writeFileSync(path.join(DATA, "songs.json"), JSON.stringify(result, null, 2), "utf8");
    console.log(`完成：data/songs.json（${out.length} 条，排除 ${excluded.length} 条）`);
}

main().catch(e => {
    console.error(e);
    process.exit(1);
});
