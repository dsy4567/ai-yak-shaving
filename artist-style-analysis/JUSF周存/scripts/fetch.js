// JUSF周存（网易云 artist id 1066136）歌词 + 评论区抓取
// 样本：热度排序剔除伴奏/纯音乐/派生版本后取前 N（默认 20）
// 不下载音频（本次只做文本分析）
// 用法：node fetch.js [--top 20]
const fs = require("fs");
const path = require("path");

const api = require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");

const ARTIST_ID = 1066136;
const ROOT = path.resolve(__dirname, "..");
const DATA = path.join(ROOT, "data");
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

// 排他：伴奏/纯音乐/试听/remix/翻唱等派生版本
const EXCLUDE = /(伴奏|纯音乐版|纯音乐|instrumental|off\s*vocal|inst\.|karaoke|オフボーカル|インスト|demo|全曲试听|backing\s*track|remix|翻唱|钢琴版|吉他版|八音盒|音乐盒|cover|中文填词)/i;
const ROLE_TOKEN = "(?:作词|作曲|编曲|词曲编调|编调混|编调|调音|调教|混音母带|混音|母带|视频|曲绘|人设|演唱|出品|发行|制作人|音乐监制|监制|录音|中文录音|弦乐录制|弦乐录音棚|弦乐录音师|弦乐|吉他|贝斯|和声|键盘|鼓|策划|文案|间奏文案|封面|后期|统筹|协力|企划|动画|作画|鸣谢|特别感谢|PV|绘|视|词|曲|OP|SP|调|制作)";
const CREDIT = new RegExp("^" + ROLE_TOKEN + "(?:\\s*[/、&丨|·,，+\\s]\\s*" + ROLE_TOKEN + ")*\\s*[:：&丨|]");
// 括号内整段是制作名单、后面直接跟人名（如「【编调混绘视】JUSF周存」）也算名单行
const CREDIT_BRACKET = /^【\s*(?:编|调|混|绘|视|PV|曲|词|制作)(?:[^】]{0,24})】\s*\S/;

// 去重键：去掉括号内版本说明、-xxx ver. 后缀、空白与标点
function dedupeKey(name) {
    return (name || "")
        .replace(/[（(【\[].*?[）)】\]]/g, "")
        .replace(/[-－—_ ]\s*(?:洛天依|言和|星尘|心华|镜音\S*|GUMI|徵羽摩柯|乐正\S*|重音テト|诗岸)?\s*ver\..*$/i, "")
        .replace(/[-－—_ ]\s*(?:洛天依|言和|星尘|心华|镜音\S*|GUMI|徵羽摩柯|乐正\S*|重音テト|诗岸)\s*$/i, "")
        .replace(/[\s·・\-—_.,，。!！?？'"“”‘’]/g, "")
        .toLowerCase();
}

function cleanLyric(raw) {
    if (!raw) return "";
    return raw
        .split(/\r?\n/)
        .map(l => l.replace(/^(\[[^\]]*\])+/, "").trim())
        .filter(l => l && !CREDIT.test(l) && !CREDIT_BRACKET.test(l))
        .join("\n");
}

async function main() {
    const topArg = process.argv.indexOf("--top");
    const top = topArg > -1 ? Number(process.argv[topArg + 1]) : 20;

    fs.mkdirSync(DATA, { recursive: true });

    const artist = await call("artist_detail", { id: ARTIST_ID });
    // 注意：该接口 limit 超过 100 会返回别的歌手的歌（实测异常），固定 100
    const list = await call("artist_songs", { id: ARTIST_ID, limit: 100, offset: 0, order: "hot" });
    const all = list.songs || [];

    const excluded = [];
    const seen = new Map();
    const candidates = [];
    for (const s of all) {
        const label = `${s.name}${(s.alia || []).length ? "（" + (s.alia || []).join("/") + "）" : ""}`;
        const blob = s.name + " " + (s.alia || []).join(" ");
        if (EXCLUDE.test(blob)) {
            excluded.push({ id: s.id, name: label, reason: "伴奏/纯音乐/inst./remix 等派生版本" });
            continue;
        }
        const k = dedupeKey(s.name);
        if (seen.has(k)) {
            excluded.push({ id: s.id, name: label, reason: `与《${seen.get(k)}》同名不同版本` });
            continue;
        }
        seen.set(k, s.name);
        candidates.push(s);
    }
    // 歌词无效判定：官方纯音乐占位文本，或短到不可能成词
    const isInstrumental = t => !t || t.length < 30 || /纯音乐，请欣赏|此歌曲为没有填词的纯音乐/.test(t);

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
            publishTime: d.publishTime || (d.al && d.al.publishTime) || 0,
            pop: d.pop || 0,
            lyrics: "",
            lyricsRawLrc: "",
            hotComments: [],
            latestComments: [],
            totalComments: 0,
        };

        try {
            const l = await call("lyric", { id: base.id });
            item.lyricsRawLrc = (l.lrc && l.lrc.lyric) || "";
            item.lyrics = cleanLyric(item.lyricsRawLrc);
            if (l.tlyric && l.tlyric.lyric) item.translationLrc = l.tlyric.lyric;
        } catch (e) {
            item.lyricError = e.message;
        }

        if (isInstrumental(item.lyrics)) {
            excluded.push({ id: base.id, name: item.name, reason: "无有效歌词（纯音乐/占位文本）" });
            console.log(`[跳过] ${item.name}：无有效歌词`);
            await sleep(300);
            continue;
        }

        const pick = x => ({
            user: x.user && x.user.nickname,
            userId: x.user && x.user.userId,
            liked: x.likedCount,
            time: x.time,
            content: x.content,
        });

        try {
            const c = await call("comment_music", { id: base.id, limit: 50, offset: 0 });
            item.latestComments = (c.comments || []).slice(0, 50).map(pick);
            item.totalComments = c.total || 0;
            // 接口自带的热评位只给 15 条，先用它兜底
            item.hotComments = (c.hotComments || []).map(pick);
        } catch (e) {
            item.commentError = e.message;
        }

        try {
            const h = await call("comment_hot", { id: base.id, type: 0, limit: 20, offset: 0 });
            const hot = (h.hotComments || []).map(pick).filter(x => x.content);
            if (hot.length) item.hotComments = hot.slice(0, 20);
        } catch (e) {
            item.hotCommentError = e.message;
        }

        out.push(item);
        console.log(`[${out.length}/${top}] ${item.name} | 词${item.lyrics ? "✓" : "✗"}(${item.lyrics.length}字) 热评${item.hotComments.length} 最新${item.latestComments.length} 总${item.totalComments}`);
        await sleep(500);
    }

    const result = {
        artist: {
            id: ARTIST_ID,
            name: (artist.data && artist.data.artist && artist.data.artist.name) || "JUSF周存",
            briefDesc: (artist.data && artist.data.artist && artist.data.artist.briefDesc) || "",
            musicSize: (artist.data && artist.data.artist && artist.data.artist.musicSize) || 0,
        },
        fetchedAt: new Date().toISOString(),
        sampleRule: `artist_songs 热度排序，剔除伴奏/纯音乐/inst./同名派生版本后取前 ${top} 首；不下载音频`,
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
