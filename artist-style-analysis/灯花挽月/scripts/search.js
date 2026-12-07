// 检索「灯花挽月」全部版本，输出候选列表便于挑选最流行版本
const api = require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");

async function main() {
    const res = await api.search({ keywords: "灯花挽月", type: 1, limit: 60, offset: 0 });
    const songs = (res.body.result && res.body.result.songs) || [];
    console.log("命中:", songs.length);
    for (const s of songs) {
        const ar = (s.artists || s.ar || []).map(a => a.name).join("/");
        const al = (s.album || s.al || {}).name || "";
        const dt = (s.duration || s.dt || 0) / 1000;
        console.log([s.id, s.name, ar, al, dt.toFixed(0) + "s", "fee=" + s.fee, "pop=" + (s.popularity ?? "-"), "alias=" + JSON.stringify(s.alias || [])].join(" | "));
    }
}

main().catch(e => { console.error("ERR", e.message); process.exit(1); });
