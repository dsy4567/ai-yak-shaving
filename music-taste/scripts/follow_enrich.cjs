// 匿名补全候选 P 主：搜索艺人 ID、拉资料与全部作品
// 只调用读接口，不使用登录态。
const fs = require("fs");
const path = require("path");
const api = require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api/main.js");

const ROOT = "/home/dsy/Projects/temp/music-taste";
const IN = path.join(ROOT, "rpi-logs/follow_candidates_raw.json");
const OUT = path.join(ROOT, "rpi-logs/follow_enriched.json");
const LIMIT = Number(process.env.LIMIT || 120);
const sleep = ms => new Promise(r => setTimeout(r, ms));

const norm = s => (s || "").normalize("NFKC").toLowerCase()
    .replace(/[純樂鏡]/g, c => ({純: "纯", 樂: "乐", 鏡: "镜"}[c]))
    .replace(/[\s·\-—_]/g, "");

async function call(fn, params, retries = 3) {
    for (let i = 0; i < retries; i++) {
        try {
            const res = await fn(params);
            if (!res.body || ![200, 201].includes(res.body.code)) {
                throw new Error("code " + (res.body && res.body.code));
            }
            return res.body;
        } catch (e) {
            if (i === retries - 1) throw e;
            await sleep(700 * (i + 1));
        }
    }
}

async function matchArtist(name) {
    const body = await call(api.search, { keywords: name, type: 100, limit: 10 });
    const artists = (body.result && body.result.artists) || [];
    if (!artists.length) return null;
    const n = norm(name);
    let hit = artists.find(a => norm(a.name) === n);
    let confidence = "exact";
    if (!hit) {
        hit = artists.find(a => norm(a.name).includes(n) || n.includes(norm(a.name)));
        confidence = "partial";
    }
    if (!hit) return null;
    return { id: hit.id, name: hit.name, confidence, alternatives: artists.slice(0, 5).map(a => `${a.id}:${a.name}`) };
}

async function fetchWorks(id, cap = 400) {
    const songs = [];
    let offset = 0;
    while (songs.length < cap) {
        const body = await call(api.artist_songs, { id, order: "hot", limit: 100, offset });
        const batch = body.songs || [];
        songs.push(...batch);
        if (batch.length < 100 || songs.length >= (body.total || 0)) break;
        offset += batch.length;
        await sleep(250);
    }
    return songs.slice(0, cap).map(s => ({
        id: s.id,
        name: s.name,
        artists: (s.ar || []).map(a => ({ id: a.id, name: a.name })),
        album: s.al ? { id: s.al.id, name: s.al.name } : null,
        duration_ms: s.dt,
        pop: s.pop,
        fee: s.fee,
    }));
}

(async () => {
    const raw = JSON.parse(fs.readFileSync(IN, "utf-8"));
    const sub = JSON.parse(fs.readFileSync(path.join(ROOT, "raw/artist-sublist-2026-12-07.json"), "utf-8"))["data"];
    const followedIds = new Set(sub.map(a => a.id));
    const targets = raw.candidates.slice(0, LIMIT);

    const result = [];
    const seen = new Map();
    for (let i = 0; i < targets.length; i++) {
        const c = targets[i];
        let m = null;
        try {
            m = await matchArtist(c.name);
        } catch (e) {
            console.log(`[${i + 1}/${targets.length}] search fail ${c.name}: ${e.message}`);
            result.push({ ...c, match: null, error: "search_fail" });
            continue;
        }
        if (!m) {
            result.push({ ...c, match: null, error: "no_artist" });
            console.log(`[${i + 1}] ${c.name} -> 无艺人`);
            continue;
        }
        if (followedIds.has(m.id)) {
            result.push({ ...c, match: m, already_followed: true });
            console.log(`[${i + 1}] ${c.name} -> ${m.name}(${m.id}) 已关注，跳过`);
            continue;
        }
        if (seen.has(m.id)) {
            result.push({ ...c, match: m, duplicate_of: seen.get(m.id) });
            console.log(`[${i + 1}] ${c.name} -> ${m.name}(${m.id}) 与已处理重复`);
            continue;
        }
        seen.set(m.id, c.name);
        let detail = {}, works = [];
        try {
            const d = await call(api.artist_detail, { id: m.id });
            const a = (d.data && d.data.artist) || {};
            detail = { albumSize: a.albumSize, musicSize: a.musicSize, briefDesc: a.briefDesc || "", identities: a.identities };
            await sleep(200);
            works = await fetchWorks(m.id);
        } catch (e) {
            console.log(`[${i + 1}] ${c.name} -> ${m.name}(${m.id}) 作品拉取失败: ${e.message}`);
        }
        result.push({ ...c, match: m, detail, works });
        console.log(`[${i + 1}/${targets.length}] ${c.name} -> ${m.name}(${m.id}) ${m.confidence} works=${works.length}`);
        await sleep(250);
    }

    fs.writeFileSync(OUT, JSON.stringify({
        generated_at: "2026-12-07",
        limit: LIMIT,
        items: result,
    }, null, 1));
    console.log("done", result.length);
})();
