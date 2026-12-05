// Soda纯白（純白P，网易云 artist id 12057017）曲风分析数据抓取
// 取热度前 N 首（去重后）：元数据 + 歌词（含原始 LRC）+ 热评，并下载 320k 音频
// 用法：node fetch.js [--top 20]
const fs = require("fs");
const path = require("path");
const https = require("https");
const http = require("http");
const { execFileSync } = require("child_process");

const api = require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");

const ARTIST_ID = 12057017;
const ARTIST_NAME = "Soda纯白";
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

// 排他：伴奏/纯音乐/试听/翻唱/remix 等派生版本
const EXCLUDE = /(伴奏|纯音乐版|纯音乐|instrumental|off\s*vocal|inst\.|karaoke|オフボーカル|インスト|demo|全曲试听|backing\s*track|remix|翻唱|钢琴版|吉他版|八音盒|音乐盒|cover)/i;
const CREDIT = /^(作词|作曲|编曲|制作人|出品人|制片人|执行制片|导演|监制|混音|母带|录音|吉他|贝斯|和声|键盘|鼓|弦乐|笛子|琵琶|二胡|古筝|人设|曲绘|作画|动画|PV|制作统筹|后期|协力|统筹|企划|封面|文案|策划|调教|调|绘|视|词|曲|OP|SP|鸣谢|特别感谢)\s*[:：&丨|]/;

// 去重键：去掉括号内版本说明、空白与标点
function dedupeKey(name) {
    return (name || "")
        .replace(/[（(【\[].*?[）)】\]]/g, "")
        .replace(/[\s·・\-—_.,，。!！?？'"“”‘’]/g, "")
        .toLowerCase();
}

function cleanLyric(raw) {
    if (!raw) return "";
    return raw
        .split(/\r?\n/)
        .map(l => l.replace(/^(\[[^\]]*\])+/, "").trim())
        .filter(l => l && !CREDIT.test(l))
        .join("\n");
}

function mediaDuration(file) {
    try {
        return Number(execFileSync("ffprobe", ["-v", "error", "-show_entries", "format=duration",
            "-of", "csv=p=0", file]).toString().trim());
    } catch {
        return 0;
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
    });
}

async function main() {
    const topArg = process.argv.indexOf("--top");
    const top = topArg > -1 ? Number(process.argv[topArg + 1]) : 20;

    fs.mkdirSync(DATA, { recursive: true });
    fs.mkdirSync(AUDIO, { recursive: true });

    // 注意：该接口 limit 超过 100 会返回别的歌手的歌（实测异常），固定用 100
    const list = await call("artist_songs", { id: ARTIST_ID, limit: 100, offset: 0, order: "hot" });
    const all = list.songs || [];

    const excluded = [];
    const seen = new Map();
    const candidates = [];
    for (const s of all) {
        const label = `${s.name}${(s.alia || []).length ? "（" + (s.alia || []).join("/") + "）" : ""}`;
        const nameBlob = s.name + " " + (s.alia || []).join(" ");
        if (EXCLUDE.test(nameBlob)) {
            excluded.push({ name: label, reason: "伴奏/纯音乐/试听/remix/翻唱等派生版本" });
            continue;
        }
        const k = dedupeKey(s.name);
        if (seen.has(k)) {
            excluded.push({ name: label, reason: `与《${seen.get(k)}》重复（同名不同版本）` });
            continue;
        }
        seen.set(k, s.name);
        candidates.push(s);
    }

    const out = [];

    for (const base of candidates) {
        if (out.length >= top) break;
        const i = out.length + 1;
        const detail = await call("song_detail", { ids: String(base.id) });
        const d = (detail.songs || [])[0] || base;
        const item = {
            index: i,
            id: base.id,
            name: d.name,
            alias: (d.alia || []).join("/"),
            artists: (d.ar || []).map(a => a.name),
            album: (d.al || {}).name || "",
            albumId: (d.al || {}).id,
            durationMs: d.dt || 0,
            publishTime: d.publishTime || 0,
            pop: d.pop || 0,
            lyrics: "",
            lyricsRawLrc: "",
            hotComments: [],
            latestComments: [],
        };

        const file = path.join(AUDIO, `${String(i).padStart(2, "0")}-${base.id}.mp3`);
        const expectSec = (item.durationMs || 0) / 1000;
        let ok = false;

        // 已有合格音频则复用
        if (fs.existsSync(file) && mediaDuration(file) > expectSec * 0.9) {
            ok = true;
        } else {
            try {
                const su = await call("song_url", { id: base.id, level: "exhigh", br: 320000 });
                const data = Array.isArray(su.data) ? su.data[0] : su.data;
                if (!data || !data.url) throw new Error("无可用音频（版权限制）");
                item.audioUrl = data.url;
                item.audioBytes = data.size;
                await download(data.url, file);
                const got = mediaDuration(file);
                if (expectSec > 0 && got < expectSec * 0.85) {
                    throw new Error(`只拿到 ${got.toFixed(0)}s 试听片段（全曲 ${expectSec.toFixed(0)}s）`);
                }
                ok = true;
            } catch (e) {
                item.audioError = e.message;
                fs.existsSync(file) && fs.unlinkSync(file);
            }
        }

        if (!ok) {
            excluded.push({ name: `${item.name}`, reason: item.audioError });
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
            const c = await call("comment_music", { id: base.id, limit: 30, offset: 0 });
            item.hotComments = (c.hotComments || []).slice(0, 12).map(x => ({
                user: x.user && x.user.nickname,
                liked: x.likedCount,
                content: x.content,
            }));
            item.totalComments = c.total || 0;
        } catch (e) {
            item.commentError = e.message;
        }

        out.push(item);
        console.log(`[${out.length}/${top}] ${item.name} | 歌词${item.lyrics ? "✓" : "✗"} 热评${item.hotComments.length} 音频✓`);
        await sleep(400);
    }

    const result = {
        artist: { id: ARTIST_ID, name: ARTIST_NAME, alias: ["纯白P", "純白P"] },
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
