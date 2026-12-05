// 夜踊Yoodori（网易云 artist id 59371041）曲风分析数据抓取
// 样本：指定单曲 3316997112《滚！》、3376047489《Liar Game》+ 热度前 10 首（去重、去伴奏）
// 产物：data/songs.json（元数据 + 歌词含原始 LRC + 热评/最新评论 + 音频路径）、audio/*.mp3
// 用法：node fetch.js
const fs = require("fs");
const path = require("path");
const https = require("https");
const http = require("http");
const { execFileSync } = require("child_process");

const api = require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");

const ARTIST_ID = 59371041;
const ARTIST_NAME = "夜踊Yoodori";
const ROOT = path.resolve(__dirname, "..");
const DATA = path.join(ROOT, "data");
const AUDIO = path.join(ROOT, "audio");
const sleep = ms => new Promise(r => setTimeout(r, ms));

// 必选两首（用户指定）
const MUST = ["3316997112", "3376047489"];
// 其余按热度补齐到 12 首，这里留空 = 自动从 artist_songs 取
const EXTRA_IDS = [];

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
// 坑：歌手页里「伴奏」占了一半条目，不去重会把样本塞满伴奏
const EXCLUDE = /(伴奏|纯音乐版|纯音乐|instrumental|off\s*vocal|inst\.|karaoke|オフボーカル|インスト|demo|全曲试听|backing\s*track|remix|翻唱|钢琴版|吉他版|八音盒|音乐盒|cover|中文填词)/i;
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

// 坑：CDN 偶发 ECONNRESET / socket hang up，单次直连会整首失败，需要重试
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

async function download(url, dest, retries = 3) {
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

// 试听检测：接口有时只给 30s/60s 片段且 code 仍为 200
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

    const artist = await call("artist_detail", { id: ARTIST_ID });
    // 注意：limit 超过 100 会返回别的歌手的歌（实测异常），固定 100
    const list = await call("artist_songs", { id: ARTIST_ID, limit: 100, offset: 0, order: "hot" });
    const all = list.songs || [];

    const excluded = [];
    const seen = new Map();
    const picked = [];

    const want = new Set([...MUST, ...EXTRA_IDS]);
    // 先放必选
    for (const s of all) {
        if (want.has(String(s.id))) {
            picked.push(s);
            seen.set(dedupeKey(s.name), s.id);
            excluded.push({ id: s.id, name: s.name, reason: "用户指定必选，热度排序外" });
        }
    }
    // 再按热度补
    for (const s of all) {
        if (picked.length >= 12) break;
        if (picked.some(p => String(p.id) === String(s.id))) continue;
        const label = `${s.name}${(s.alia || []).length ? "（" + (s.alia || []).join("/") + "）" : ""}`;
        const blob = s.name + " " + (s.alia || []).join(" ");
        if (EXCLUDE.test(blob)) {
            excluded.push({ id: s.id, name: label, reason: "伴奏/纯音乐/试听/cover/填词等派生版本" });
            continue;
        }
        const k = dedupeKey(s.name);
        if (seen.has(k)) {
            excluded.push({ id: s.id, name: label, reason: `与 id=${seen.get(k)} 同名不同版本` });
            continue;
        }
        seen.set(k, s.id);
        picked.push(s);
    }
    // 热度排在 12 名之后、未入选的非伴奏曲目也记一笔，便于报告写清样本偏差
    const pickedIds = new Set(picked.map(s => String(s.id)));
    for (const s of all) {
        if (pickedIds.has(String(s.id))) continue;
        if (excluded.some(e => String(e.id) === String(s.id))) continue;
        if (EXCLUDE.test(s.name + " " + (s.alia || []).join(" "))) continue;
        excluded.push({ id: s.id, name: s.name, reason: `热度排序第 ${all.indexOf(s) + 1}，超出 12 首样本` });
    }

    const out = [];
    for (const base of picked) {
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
            publishTime: d.publishTime || (d.al && d.al.publishTime) || 0,
            pop: d.pop || 0,
            lyrics: "",
            lyricsRawLrc: "",
            hotComments: [],
            latestComments: [],
        };

        const file = path.join(AUDIO, `${String(i).padStart(2, "0")}-${base.id}.mp3`);
        const expectSec = (item.durationMs || 0) / 1000;
        let ok = false;

        // 已有合格音频则复用（重跑时避免重复下载；同时防止上次留下的半截试听被当成全曲）
        if (fs.existsSync(file) && mediaDuration(file) > expectSec * 0.85) {
            ok = true;
        } else {
            try {
                const a = await fetchAudio(base.id, file, expectSec);
                item.audioBytes = a.bytes;
                item.audioBr = a.br;
                item.audioLevel = a.level;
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
            if (l.tlyric && l.tlyric.lyric) item.translationLrc = l.tlyric.lyric;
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
        console.log(`[${out.length}/12] ${item.name} | ${item.artists.join("/")} | 歌词${item.lyrics ? "✓" : "✗"} 热评${item.hotComments.length} 音频✓`);
        await sleep(400);
    }

    const result = {
        artist: {
            id: ARTIST_ID,
            name: (artist.data && artist.data.artist && artist.data.artist.name) || ARTIST_NAME,
            briefDesc: (artist.data && artist.data.artist && artist.data.artist.briefDesc) || "",
            musicSize: (artist.data && artist.data.artist && artist.data.artist.musicSize) || 0,
            albumSize: (artist.data && artist.data.artist && artist.data.artist.albumSize) || 0,
        },
        fetchedAt: new Date().toISOString(),
        sampleRule: "必选 3316997112、3376047489；其余按 artist_songs 热度排序取非伴奏、非同名重复曲目前 10 首",
        count: out.length,
        excluded,
        songs: out,
    };
    fs.writeFileSync(path.join(DATA, "songs.json"), JSON.stringify(result, null, 2), "utf8");
    console.log(`完成：data/songs.json（${out.length} 首，排除记录 ${excluded.length} 条）`);
}

main().catch(e => {
    console.error(e);
    process.exit(1);
});
