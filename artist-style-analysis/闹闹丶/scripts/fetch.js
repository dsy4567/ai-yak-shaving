// 闹闹丶（网易云 artist id 12357233）曲风分析数据抓取
// 取热度前 N 首非伴奏单曲：元数据 + 歌词（含原始 LRC）+ 热评/最新评论，并下载 320k 音频
// 用法：node fetch.js [--top 20]
const fs = require("fs");
const path = require("path");
const https = require("https");
const http = require("http");

const api = require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");

const ARTIST_ID = 12357233;
const ROOT = path.resolve(__dirname, "..");
const DATA = path.join(ROOT, "data");
const AUDIO = path.join(ROOT, "audio");
const sleep = ms => new Promise(r => setTimeout(r, ms));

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

const EXCLUDE = /(伴奏|纯音乐版|instrumental|off\s*vocal|inst\.|karaoke|オフボーカル|インスト|demo|全曲试听|backing\s*track)/i;
const CREDIT = /^(作词|作曲|编曲|制作人|出品|发行|监制|混音|母带|录音|吉他|贝斯|和声|键盘|鼓|弦乐|OP|SP|词|曲|录音室|统筹|企划|封面|文案|策划|调教|调|绘|视|PV|后期|曲绘|分镜|特别感谢)\s*[:：]/;

function cleanLyric(raw) {
    if (!raw) return "";
    return raw
        .split(/\r?\n/)
        .map(l => l.replace(/^(\[[^\]]*\])+/, "").trim())
        .filter(l => l && !CREDIT.test(l))
        .join("\n");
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
    });
}

async function main() {
    const topArg = process.argv.indexOf("--top");
    const top = topArg > -1 ? Number(process.argv[topArg + 1]) : 20;

    fs.mkdirSync(DATA, { recursive: true });
    fs.mkdirSync(AUDIO, { recursive: true });

    // 注意：limit=200 时接口会返回无关的占位结果（实测为古典/有声书），上限取 100 才稳定
    const list = await call("artist_songs", { id: ARTIST_ID, limit: 100, offset: 0, order: "hot" });
    const all = list.songs || [];
    const excluded = [];
    const picked = [];
    for (const s of all) {
        if (picked.length >= top) break;
        const hay = `${s.name || ""} ${(s.alia || []).join(" ")}`;
        if (EXCLUDE.test(hay)) { excluded.push({ id: s.id, name: s.name, reason: "伴奏/纯音乐/Demo 等" }); continue; }
        picked.push(s);
    }

    const detail = await call("song_detail", { ids: picked.map(s => s.id).join(",") });
    const detailMap = new Map((detail.songs || []).map(s => [s.id, s]));

    const out = [];
    for (let i = 0; i < picked.length; i++) {
        const base = picked[i];
        const d = detailMap.get(base.id) || base;
        const item = {
            index: i + 1,
            id: base.id,
            name: d.name,
            alias: (d.alia || []).join("/"),
            artists: (d.ar || []).map(a => a.name),
            album: (d.al || {}).name || "",
            albumId: (d.al || {}).id,
            durationMs: d.dt || 0,
            publishTime: d.publishTime || 0,
            lyrics: "",
            lyricsRawLrc: "",
            hotComments: [],
            latestComments: [],
        };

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

        const file = path.join(AUDIO, `${String(i + 1).padStart(2, "0")}-${base.id}.mp3`);
        try {
            const su = await call("song_url", { id: base.id, level: "standard", br: 320000 });
            const data = Array.isArray(su.data) ? su.data[0] : su.data;
            if (!data || !data.url) throw new Error("无可用音频（可能版权限制）");
            item.audioUrl = data.url;
            item.audioBytes = data.size;
            item.audioBr = data.br;
            await download(data.url, file);
            item.audioFile = path.relative(ROOT, file);
        } catch (e) {
            item.audioError = e.message;
        }

        out.push(item);
        console.log(`[${i + 1}/${picked.length}] ${item.name} | ${item.artists.join("/")} | 歌词${item.lyrics ? "✓" : "✗"} 热评${item.hotComments.length} 音频${item.audioFile ? "✓" : "✗"}`);
        await sleep(400);
    }

    const result = {
        artist: { id: ARTIST_ID, name: "闹闹丶" },
        fetchedAt: new Date().toISOString(),
        count: out.length,
        excluded,
        songs: out,
    };
    fs.writeFileSync(path.join(DATA, "songs.json"), JSON.stringify(result, null, 2), "utf8");
    console.log(`完成：data/songs.json（${out.length} 首，排除 ${excluded.length} 首）`);
}

main().catch(e => {
    console.error(e);
    process.exit(1);
});
