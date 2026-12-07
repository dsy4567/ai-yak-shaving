// 查看「灯花挽月」候选版本详情、评论总量与可用音源
const api = require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");
const IDS = [2757646601, 2757646885];

async function main() {
    for (const id of IDS) {
        const d = (await api.song_detail({ ids: String(id) })).body;
        const s = d.songs && d.songs[0];
        if (!s) { console.log(id, "无详情"); continue; }
        const c = (await api.comment_music({ id, limit: 1, offset: 0 })).body;
        console.log(JSON.stringify({
            id, name: s.name, ar: s.ar.map(a => a.name), al: s.al.name,
            publish: new Date(s.publishTime).toISOString().slice(0, 10),
            dtSec: Math.round(s.dt / 1000), fee: s.fee, popularity: s.popularity, mv: s.mv,
            totalComments: c.total
        }, null, 1));
        for (const level of ["standard", "higher", "exhigh"]) {
            try {
                const u = (await api.song_url({ id, level, br: 320000 })).body;
                console.log(" ", level, "code=" + u.code, "url=" + (u.data && u.data[0] && u.data[0].url ? "有" : "无"),
                    "size=" + ((u.data && u.data[0] && u.data[0].size) || 0), "type=" + ((u.data && u.data[0] && u.data[0].type) || ""));
            } catch (e) { console.log(" ", level, "ERR", e.message); }
        }
    }
}
main().catch(e => { console.error("ERR", e.message); process.exit(1); });
