// 网易云单曲评论全量抓取（新版评论接口 + 楼层回复）
// 通过 @neteasecloudmusicapienhanced/api 库直接调用接口，不依赖本地 3000 端口服务。
//
// 用法：
//   node scripts/fetch-song-comments.js --id 1913873767 --out "./评论全量.json"
//
// 选项：
//   --id <id>        歌曲 ID（必填）
//   --out <file>     输出 JSON 路径
//   --no-floor       不抓取楼层回复
//   --floor-max <n>  单条评论最多翻多少页楼层回复（默认 20）
const fs = require("fs");
const path = require("path");

const api = require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");

const sleep = ms => new Promise(r => setTimeout(r, ms));

async function call(name, params, retries = 4) {
    for (let i = 0; i < retries; i++) {
        try {
            const res = await api[name](params);
            if (!res.body || res.body.code !== 200)
                throw new Error("code " + (res.body && res.body.code));
            return res.body.data || res.body;
        } catch (e) {
            if (i === retries - 1) throw e;
            await sleep(1200 * (i + 1));
        }
    }
}

function slim(c) {
    return {
        commentId: c.commentId,
        parentCommentId: c.parentCommentId || 0,
        content: c.content,
        time: c.time,
        timeStr: c.timeStr,
        likedCount: c.likedCount || 0,
        replyCount: c.replyCount || 0,
        user: {
            id: c.user && c.user.userId,
            nickname: c.user && c.user.nickname,
        },
        ip: (c.ipLocation && c.ipLocation.location) || "",
        beReplied: (c.beReplied || []).map(r => ({
            nickname: r.user && r.user.nickname,
            content: r.content,
        })),
        source: c.source || "",
    };
}

// 按时间序（sortType=3）游标翻页，抓全部一级评论
async function fetchAllByTime(id) {
    const map = new Map();
    let cursor;
    let pageNo = 1;
    for (let page = 0; page < 400; page++) {
        const params = { id, type: 0, sortType: 3, pageSize: 100, pageNo };
        if (cursor) params.cursor = cursor;
        const d = await call("comment_new", params);
        const list = d.comments || [];
        for (const c of list) map.set(c.commentId, slim(c));
        process.stdout.write(`\r时间序 第${page + 1}页 +${list.length} 累计${map.size}   `);
        if (!d.hasMore || list.length === 0) break;
        const next = d.cursor;
        if (!next || next === cursor) break;
        cursor = next;
        pageNo++;
        await sleep(300);
    }
    process.stdout.write("\n");
    return map;
}

// 按热度序（sortType=2）翻页，补齐可能不在时间序里的热门评论
async function fetchAllByHot(id) {
    const map = new Map();
    for (let pageNo = 1; pageNo <= 60; pageNo++) {
        const d = await call("comment_new", { id, type: 0, sortType: 2, pageSize: 100, pageNo });
        const list = d.comments || [];
        for (const c of list) map.set(c.commentId, slim(c));
        process.stdout.write(`\r热度序 第${pageNo}页 +${list.length} 累计${map.size}   `);
        if (!d.hasMore || list.length === 0) break;
        await sleep(300);
    }
    process.stdout.write("\n");
    return map;
}

// 抓取某条一级评论下的楼层回复
async function fetchFloor(id, parentCommentId, maxPages) {
    const map = new Map();
    let time;
    for (let page = 0; page < maxPages; page++) {
        const params = { parentCommentId, id, type: 0, limit: 100 };
        if (time) params.time = time;
        const d = await call("comment_floor", params);
        const list = d.comments || [];
        for (const c of list) map.set(c.commentId, slim(c));
        if (!d.hasMore || list.length === 0) break;
        const next = d.time;
        if (!next || next === time) break;
        time = next;
        await sleep(300);
    }
    return [...map.values()];
}

function parseArgs(argv) {
    const opt = { floorMax: 20 };
    for (let i = 0; i < argv.length; i++) {
        const a = argv[i];
        if (a === "--id") opt.id = argv[++i];
        else if (a === "--out") opt.out = argv[++i];
        else if (a === "--floor-max") opt.floorMax = Number(argv[++i]);
        else if (a === "--no-floor") opt.noFloor = true;
        else throw new Error("未知参数：" + a);
    }
    if (!opt.id) throw new Error("需要 --id <歌曲ID>");
    return opt;
}

async function main() {
    const opt = parseArgs(process.argv.slice(2));
    const id = String(opt.id);

    const detail = await call("song_detail", { ids: id });
    const song = (detail.songs || [])[0] || {};
    const info = await call("comment_info_list", { type: 0, ids: id });
    const meta = ((info.data || [])[0]) || {};

    const byTime = await fetchAllByTime(id);
    const byHot = await fetchAllByHot(id);

    const all = new Map(byTime);
    let hotOnly = 0;
    for (const [cid, c] of byHot) {
        if (!all.has(cid)) {
            all.set(cid, c);
            hotOnly++;
        }
    }
    const topLevel = [...all.values()].sort((a, b) => b.time - a.time);
    console.log(`一级评论：时间序 ${byTime.size}，热度序补齐 ${hotOnly}，合计 ${topLevel.length}`);

    const floors = {};
    if (!opt.noFloor) {
        const withReplies = topLevel.filter(c => c.replyCount > 0);
        console.log(`需抓楼层回复的一级评论：${withReplies.length}`);
        let done = 0;
        let replyTotal = 0;
        for (const c of withReplies) {
            try {
                const list = await fetchFloor(id, c.commentId, opt.floorMax);
                if (list.length) floors[c.commentId] = list;
                replyTotal += list.length;
            } catch (e) {
                console.warn(`\n楼层失败 ${c.commentId}: ${e.message}`);
            }
            done++;
            if (done % 20 === 0 || done === withReplies.length)
                process.stdout.write(`\r楼层 ${done}/${withReplies.length} 回复累计 ${replyTotal}   `);
            await sleep(250);
        }
        process.stdout.write("\n");
    }

    const out = {
        song: {
            id: song.id,
            name: song.name,
            artists: (song.ar || []).map(a => a.name),
            album: song.al && song.al.name,
            albumId: song.al && song.al.id,
        },
        commentCountApi: meta.commentCount,
        fetchedAt: new Date().toLocaleString("zh-CN", { timeZone: "Asia/Shanghai" }),
        topLevelCount: topLevel.length,
        replyCount: Object.values(floors).reduce((s, l) => s + l.length, 0),
        topLevel,
        floors,
    };

    const outPath = path.resolve(process.cwd(), opt.out || `${id}-评论全量.json`);
    fs.mkdirSync(path.dirname(outPath), { recursive: true });
    fs.writeFileSync(outPath, JSON.stringify(out, null, 1), "utf8");
    console.log(`完成：${outPath}`);
    console.log(`一级评论 ${out.topLevelCount} 条，回复 ${out.replyCount} 条（接口标注评论总数 ${meta.commentCount}）`);
}

main().catch(e => {
    console.error(e);
    process.exit(1);
});
