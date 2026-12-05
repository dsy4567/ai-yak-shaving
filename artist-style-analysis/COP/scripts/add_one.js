// 补录单曲：霜雪千年 (官方重置版) id 2158558246 → 追加为第 21 首
const fs = require("fs");
const path = require("path");
const https = require("https");
const http = require("http");
const { execFileSync } = require("child_process");
const api = require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");

const ROOT = "/home/dsy/Projects/temp/artist-style-analysis/COP";
const ID = 2158558246;
const sleep = ms => new Promise(r => setTimeout(r, ms));
const CREDIT = /^(作词|作曲|编曲|制作人|出品|发行|监制|混音|母带|录音|吉他|贝斯|和声|键盘|鼓|弦乐|古筝|二胡|竹笛|琵琶|OP|SP|词|曲|录音室|统筹|企划|封面|文案|策划|调教|调|人声调校|绘|视|PV|混音师|母带师)\s*[:：]/;

const clean = raw => !raw ? "" : raw.split(/\r?\n/)
    .map(l => l.replace(/^(\[[^\]]*\])+/, "").trim())
    .filter(l => l && !CREDIT.test(l)).join("\n");

async function call(name, params, retries = 5) {
    for (let i = 0; i < retries; i++) {
        try {
            const r = await api[name](params);
            if (!r.body || r.body.code !== 200) throw new Error("code " + (r.body && r.body.code));
            return r.body;
        } catch (e) {
            if (i === retries - 1) throw e;
            console.log(`  retry ${name} (${i + 1})`);
            await sleep(1500 * (i + 1));
        }
    }
}

function dl(url, dest, retries = 4) {
    return new Promise((resolve, reject) => {
        const attempt = n => {
            const m = url.startsWith("https") ? https : http;
            const rq = m.get(url, { headers: { "User-Agent": "Mozilla/5.0", Referer: "https://music.163.com/" } }, r => {
                if (r.statusCode !== 200) return n-- > 0 ? attempt(n) : reject(new Error("HTTP " + r.statusCode));
                const f = fs.createWriteStream(dest);
                r.pipe(f);
                f.on("finish", () => f.close(() => resolve(dest)));
                f.on("error", reject);
            });
            rq.on("error", e => {
                fs.existsSync(dest) && fs.unlinkSync(dest);
                n-- > 0 ? setTimeout(() => attempt(n), 1500) : reject(e);
            });
        };
        attempt(retries);
    });
}

(async () => {
    const db = JSON.parse(fs.readFileSync(path.join(ROOT, "data/songs.json"), "utf8"));
    if (db.songs.some(s => s.id === ID)) { console.log("已存在，跳过"); return; }
    const d = (await call("song_detail", { ids: String(ID) })).songs[0];
    const idx = db.songs.length + 1;
    const file = path.join(ROOT, "audio", `${String(idx).padStart(2, "0")}-${ID}.mp3`);
    const su = (await call("song_url", { id: ID, level: "exhigh", br: 320000 })).data[0];
    await dl(su.url, file);
    const got = Number(execFileSync("ffprobe", ["-v", "error", "-show_entries", "format=duration",
        "-of", "csv=p=0", file]).toString().trim());
    const l = await call("lyric", { id: ID });
    const c = await call("comment_music", { id: ID, limit: 50, offset: 0 });
    const pick = x => ({ user: x.user && x.user.nickname, liked: x.likedCount, time: x.time, content: x.content });

    const item = {
        index: idx, id: ID, name: d.name, alias: (d.alia || []).join("/"),
        artists: (d.ar || []).map(a => a.name), album: d.al.name, albumId: d.al.id,
        durationMs: d.dt, publishTime: d.publishTime || d.al.publishTime || 0,
        lyrics: clean(l.lrc && l.lrc.lyric), lyricsRawLrc: (l.lrc && l.lrc.lyric) || "",
        hotComments: (c.hotComments || []).slice(0, 15).map(pick),
        latestComments: (c.comments || []).slice(0, 15).map(pick),
        totalComments: c.total || 0,
        audioFile: path.relative(ROOT, file), audioBytes: su.size, audioLevel: "exhigh",
        note: "用户指定补入；原版 id 34923862（专辑《洛天依作品集》）st=-200 已下架，无可用音源",
    };
    db.songs.push(item);
    db.count = db.songs.length;
    db.supplement = "按用户要求补入《霜雪千年 (官方重置版)》作为第 21 首；原版无版权不可下载。";
    fs.writeFileSync(path.join(ROOT, "data/songs.json"), JSON.stringify(db, null, 2), "utf8");
    console.log(`[${idx}] ${item.name} | ${item.artists.join("/")} | ${got.toFixed(0)}s (meta ${(d.dt / 1000).toFixed(0)}s) | 歌词${item.lyrics ? "✓" : "✗"} 热评${item.hotComments.length} | ${(su.size / 1048576).toFixed(1)}MB`);
})().catch(e => { console.error(e); process.exit(1); });
