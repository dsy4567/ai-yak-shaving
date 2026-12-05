// 补全专辑发行时间：song.publishTime 为 0 时取专辑 publishTime
// 用法：node fill_publish.js
const fs = require("fs");
const path = require("path");
const api = require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");

const ROOT = path.resolve(__dirname, "..");
const DATA = path.join(ROOT, "data");
const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
    const p = path.join(DATA, "songs.json");
    const d = JSON.parse(fs.readFileSync(p, "utf8"));
    const albumIds = [...new Set(d.songs.map(s => s.albumId).filter(Boolean))];
    const cache = {};
    for (const id of albumIds) {
        try {
            const r = await api.album({ id });
            const a = r.body.album || {};
            cache[id] = { publishTime: a.publishTime || 0, company: a.company || "", description: a.description || "" };
        } catch (e) {
            cache[id] = { publishTime: 0, error: e.message };
        }
        await sleep(300);
    }
    for (const s of d.songs) {
        const a = cache[s.albumId] || {};
        s.albumPublishTime = a.publishTime || 0;
        s.albumCompany = a.company || "";
        s.publishDate = s.albumPublishTime ? new Date(s.albumPublishTime).toISOString().slice(0, 10) : "";
    }
    d.albums = cache;
    fs.writeFileSync(p, JSON.stringify(d, null, 2), "utf8");
    for (const s of d.songs) console.log(`${String(s.index).padStart(2)} ${s.name} | ${s.album} | ${s.publishDate}`);
})();
