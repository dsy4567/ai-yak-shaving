// 执行写操作：创建歌单 + 关注 S 级 P 主（10 秒一次）
// 仅调用本地已登录服务 127.0.0.1:3000
const fs = require("fs");
const path = require("path");
const http = require("http");

const ROOT = "/home/dsy/Projects/temp/music-taste";
const OUT = path.join(ROOT, "rpi-logs");
const IDS = fs.readFileSync(path.join(OUT, "maybe_like_songs_ids.txt"), "utf-8")
    .split("\n").map(s => s.trim()).filter(Boolean);
const scored = JSON.parse(fs.readFileSync(path.join(OUT, "follow_candidates_scored.json"), "utf-8"));
const followed = new Set(JSON.parse(
    fs.readFileSync(path.join(ROOT, "raw/artist-sublist-2026-12-07.json"), "utf-8")
).data.map(a => a.id));

const S = scored.filter(x => x.grade === "S");
const targets = S.filter(x => !followed.has(x.artist_id));

const PLAYLIST_NAME = "补关注试听 200 · 2026-12-07";
const sleep = ms => new Promise(r => setTimeout(r, ms));

function get(url) {
    return new Promise((resolve, reject) => {
        http.get(url, res => {
            let buf = "";
            res.on("data", c => (buf += c));
            res.on("end", () => {
                try { resolve(JSON.parse(buf)); }
                catch (e) { reject(new Error(`bad json: ${buf.slice(0, 120)}`)); }
            });
        }).on("error", reject);
    });
}

const log = [];
async function call(desc, route, params, waitMs = 0) {
    const qs = new URLSearchParams(params).toString();
    const url = `http://127.0.0.1:3000${route}?${qs}`;
    const t = new Date().toISOString();
    let body, error;
    try {
        body = await get(url);
    } catch (e) {
        error = e.message;
    }
    log.push({
        time: t,
        desc,
        method: "GET",
        route,
        params: { ...params, ids: params.ids ? `${String(params.ids).split(",").length} 个 ID` : undefined },
        code: body && body.code,
        message: body && body.message,
        error,
        result: body && body.playlist ? { id: body.playlist.id, name: body.playlist.name } : undefined,
    });
    console.log(`[${t}] ${desc} -> code=${body && body.code} ${error || ""}`);
    if (waitMs) await sleep(waitMs);
    return body;
}

(async () => {
    // 1. 创建私密歌单
    const created = await call("创建歌单", "/playlist/create", {
        name: PLAYLIST_NAME,
        privacy: "10",
        type: "NORMAL",
    }, 2000);
    const pid = created && ((created.playlist && created.playlist.id) || created.id);
    if (!pid) {
        console.error("创建歌单失败，终止");
        fs.writeFileSync(path.join(OUT, "write_calls-2026-12-07.json"),
            JSON.stringify({ playlist: null, follows: [], log }, null, 1));
        process.exit(1);
    }
    console.log("playlist id", pid);

    // 2. 分批加歌（每批 80 首，间隔 3 秒）
    const batchSize = 80;
    for (let i = 0; i < IDS.length; i += batchSize) {
        const batch = IDS.slice(i, i + batchSize);
        await call(`加歌 ${i + 1}-${i + batch.length}`, "/playlist/track/add", {
            pid: String(pid),
            ids: batch.join(","),
        }, 3000);
    }

    // 3. 关注 S 级，10 秒一次
    const follows = [];
    for (let i = 0; i < targets.length; i++) {
        const a = targets[i];
        const body = await call(`关注 ${a.name}`, "/artist/sub", {
            id: String(a.artist_id),
            t: "1",
        }, i === targets.length - 1 ? 0 : 10000);
        follows.push({ name: a.name, artist_id: a.artist_id, code: body && body.code });
    }

    const result = {
        generated_at: new Date().toISOString(),
        playlist: { id: pid, name: PLAYLIST_NAME, privacy: 10, song_count: IDS.length },
        follows,
        log,
    };
    fs.writeFileSync(path.join(OUT, "write_calls-2026-12-07.json"),
        JSON.stringify(result, null, 1));
    console.log(`完成：歌单 ${pid}（${IDS.length} 首），关注 ${follows.length} 位`);
})();
