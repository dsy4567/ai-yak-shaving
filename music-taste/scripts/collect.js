// 采集网易云数据（匿名接口 + 仅登录必要的听歌排行）
// 用法：node scripts/collect.js
const fs = require("fs");
const path = require("path");
const http = require("http");

const api = require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");

const UID = 8223493733;
const OUT = path.join(__dirname, "..", "raw");
const sleep = ms => new Promise(r => setTimeout(r, ms));

function get(url) {
    return new Promise((resolve, reject) => {
        http.get(url, res => {
            let buf = "";
            res.on("data", c => (buf += c));
            res.on("end", () => {
                try { resolve(JSON.parse(buf)); } catch (e) { reject(e); }
            });
        }).on("error", reject);
    });
}

async function call(name, params, retries = 3) {
    for (let i = 0; i < retries; i++) {
        try {
            const res = await api[name](params);
            if (!res.body || ![200, 201].includes(res.body.code)) throw new Error("code " + (res.body && res.body.code));
            return res.body;
        } catch (e) {
            if (i === retries - 1) throw e;
            await sleep(800 * (i + 1));
        }
    }
}

// 歌单完整曲目，按 limit=1000 分页
async function fetchAllTracks(id, total) {
    const songs = [];
    let offset = 0;
    while (true) {
        const body = await call("playlist_track_all", { id, limit: 1000, offset });
        const batch = body.songs || [];
        songs.push(...batch);
        if (batch.length === 0 || songs.length >= total) break;
        offset += batch.length;
        await sleep(300);
    }
    return songs;
}

const slim = s => ({
    id: s.id,
    name: s.name,
    artists: (s.ar || []).map(a => ({ id: a.id, name: a.name })),
    album: s.al ? { id: s.al.id, name: s.al.name } : null,
    duration: s.dt,
    fee: s.fee,
    pop: s.pop,
    publishTime: s.publishTime || null,
    version: s.version || 0,
    mv: s.mv || 0,
});

(async () => {
    fs.mkdirSync(OUT, { recursive: true });

    const detail = await call("user_detail", { uid: UID });
    fs.writeFileSync(path.join(OUT, "user-detail.json"), JSON.stringify(detail, null, 2));

    const plBody = await call("user_playlist", { uid: UID, limit: 1000, offset: 0 });
    const own = (plBody.playlist || []).filter(p => p.creator && p.creator.userId === UID);
    fs.writeFileSync(
        path.join(OUT, "playlists-meta.json"),
        JSON.stringify(
            own.map(p => ({
                id: p.id,
                name: p.name,
                trackCount: p.trackCount,
                createTime: p.createTime,
                updateTime: p.updateTime,
                specialType: p.specialType,
                description: p.description || "",
            })),
            null,
            2
        )
    );
    console.log("own playlists:", own.length);

    for (const p of own) {
        const songs = await fetchAllTracks(p.id, p.trackCount);
        fs.writeFileSync(
            path.join(OUT, `playlist-${p.id}.json`),
            JSON.stringify({ id: p.id, name: p.name, createTime: p.createTime, updateTime: p.updateTime, songs: songs.map(slim) }, null, 2)
        );
        console.log("fetched", p.id, p.name, songs.length);
        await sleep(400);
    }

    // 听歌排行：需要登录态，仅这两次走本地已登录服务
    const all = await get(`http://127.0.0.1:3000/user/record?uid=${UID}&type=0`);
    fs.writeFileSync(path.join(OUT, "record-all.json"), JSON.stringify(all, null, 2));
    await sleep(500);
    const week = await get(`http://127.0.0.1:3000/user/record?uid=${UID}&type=1`);
    fs.writeFileSync(path.join(OUT, "record-week.json"), JSON.stringify(week, null, 2));
    console.log("record all/week:", all.allData?.length, week.weekData?.length);
})();
