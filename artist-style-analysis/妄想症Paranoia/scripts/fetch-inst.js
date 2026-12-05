// 妄想症Paranoia 主线伴奏抓取（专辑 3411281 的 off-vocal 版本）
// 用途：与正片配对做编曲本体测量 + 人声版/伴奏版统计对比
// 范围：主线剧情曲（零重、一重至九重，含前传泠重；二重变革仅有伴奏）
// 产物：audio-inst/NN-<id>.mp3、data/songs-inst.json
const fs = require("fs");
const path = require("path");
const https = require("https");
const http = require("http");
const { execFileSync } = require("child_process");

const api = require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");

const ALBUM_ID = 3411281;
const PLAYLIST_ID = 14464613232;
const ROOT = path.resolve(__dirname, "..");
const DATA = path.join(ROOT, "data");
const INST = path.join(ROOT, "audio-inst");
const sleep = ms => new Promise(r => setTimeout(r, ms));

// 主线曲目（按剧情顺序）；二重变革正片不在专辑内，仅收其伴奏
const MAINLINE = [
    "零重祈愿", "泠重乞愿", "一重加害", "二重变革", "三重爱恋", "四重罪孽",
    "五重空洞", "六重不忠", "七重痼病", "八重回归", "八重回归·伪", "九重现实", "十重告别",
];

function norm(name) {
    return String(name || "").replace(/[（(【\[].*?[）)】\]]/g, "").replace(/\s+/g, "").toLowerCase();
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
            if (res.statusCode >= 300 && res.statusCode < 400 && res.headers.location)
                return download(res.headers.location, dest).then(resolve, reject);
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
            if (!data || !data.url) throw new Error(`${level} 无可用音频`);
            await download(data.url, file);
            const got = mediaDuration(file);
            if (expectSec > 0 && got < expectSec * 0.85) {
                fs.existsSync(file) && fs.unlinkSync(file);
                throw new Error(`${level} 只拿到 ${got.toFixed(0)}s/${expectSec.toFixed(0)}s`);
            }
            return { br: data.br, level };
        } catch (e) {
            if (e.message.startsWith(level)) continue;
            throw e;
        }
    }
    throw new Error("所有音质档位均不可用");
}

async function main() {
    fs.mkdirSync(DATA, { recursive: true });
    fs.mkdirSync(INST, { recursive: true });

    const songs = JSON.parse(fs.readFileSync(path.join(DATA, "songs.json"), "utf8")).songs;
    const album = (await call("album", { id: ALBUM_ID })).songs || [];
    const pl = (await call("playlist_track_all", { id: PLAYLIST_ID, limit: 1000 })).songs || [];

    // 正片查找表：专辑 + 歌单（补二重变革正片）
    const full = new Map();
    for (const s of [...songs.map(s => ({ id: s.id, name: s.name })), ...pl.map(s => ({ id: s.id, name: s.name }))]) {
        if (/(伴奏|纯音乐)/.test(s.name)) continue;
        if (!full.has(norm(s.name))) full.set(norm(s.name), s);
    }

    const instTracks = album.filter(s => /伴奏/.test(s.name));
    const out = [];
    for (const it of instTracks) {
        const base = norm(it.name.replace(/[（(]?伴奏[）)]?/g, ""));
        const pair = full.get(base);
        if (!pair || !MAINLINE.includes(pair.name)) {
            console.log(`[跳过] ${it.name}：不在主线配对范围（匹配到 ${pair ? pair.name : "无"}）`);
            continue;
        }
        const i = out.length + 1;
        const item = {
            index: i, id: it.id, name: it.name.replace(/\s*[（(]伴奏[）)]\s*/, ""),
            artists: (it.ar || []).map(a => a.name),
            durationMs: it.dt || 0,
            pairId: pair.id, pairName: pair.name,
        };
        const file = path.join(INST, `${String(i).padStart(2, "0")}-${pair.name}-${it.id}.mp3`);
        const expectSec = (it.dt || 0) / 1000;
        if (!(fs.existsSync(file) && mediaDuration(file) > expectSec * 0.85)) {
            try {
                Object.assign(item, await fetchAudio(it.id, file, expectSec));
            } catch (e) {
                item.audioError = e.message;
                console.log(`[失败] ${it.name}：${e.message}`);
                continue;
            }
        }
        item.audioFile = path.relative(ROOT, file);
        out.push(item);
        console.log(`[${i}] ${item.name}（伴奏）→ 正片 id ${pair.id} ${pair.name} | ${(item.durationMs / 1000).toFixed(0)}s ✓`);
        await sleep(400);
    }

    fs.writeFileSync(path.join(DATA, "songs-inst.json"), JSON.stringify({ count: out.length, songs: out }, null, 2), "utf8");
    console.log(`完成：${out.length} 首伴奏`);
}

main().catch(e => {
    console.error(e);
    process.exit(1);
});
