// 阶段0：抓 B 站《积雪2.0》(aid 844137885) 与《老街北》(BV1K4411A7Yc) 的评论/回复
// 目的：找純白(mid 123372) / 闹闹丶(mid 11870424) 本人发言，以及「参考/抄袭/风格」相关讨论
// 用法：node fetch_bili_replies.js
const fs = require("fs");
const path = require("path");
const https = require("https");

const ROOT = path.resolve(__dirname, "..");
const DATA = path.join(ROOT, "data");
const sleep = ms => new Promise(r => setTimeout(r, ms));
const UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36";

const VIDEOS = [
  { key: "jixue", title: "积雪2.0", bvid: "BV1A54y1Y73b" },
  { key: "laojiebei", title: "老街北", bvid: "BV1K4411A7Yc" },
];

function get(url) {
  return new Promise((resolve, reject) => {
    https.get(url, { headers: { "User-Agent": UA, Referer: "https://www.bilibili.com/" } }, res => {
      let buf = "";
      res.on("data", d => (buf += d));
      res.on("end", () => {
        try { resolve(JSON.parse(buf)); } catch (e) { reject(new Error("bad json: " + buf.slice(0, 200))); }
      });
    }).on("error", reject);
  });
}

function flat(replies, out, parent) {
  for (const r of replies || []) {
    out.push({
      rpid: r.rpid_str || String(r.rpid),
      mid: r.member && r.member.mid,
      user: r.member && r.member.uname,
      like: r.like,
      time: r.ctime,
      content: (r.content && r.content.message) || "",
      parent: parent || null,
    });
    if (r.replies && r.replies.length) flat(r.replies, out, r.rpid_str || String(r.rpid));
  }
}

async function main() {
  fs.mkdirSync(DATA, { recursive: true });
  const out = { fetchedAt: new Date().toISOString(), videos: {} };

  for (const v of VIDEOS) {
    const view = await get(`https://api.bilibili.com/x/web-interface/view?bvid=${v.bvid}`);
    if (view.code !== 0) throw new Error("view failed " + JSON.stringify(view).slice(0, 200));
    const aid = view.data.aid;
    const rec = {
      bvid: v.bvid, aid, title: view.data.title, owner: view.data.owner,
      pubdate: view.data.pubdate, desc: view.data.desc, stat: view.data.stat, replies: [],
    };

    for (const sort of [2, 0]) {   // 2=热度 0=时间
      for (let pn = 1; pn <= 12; pn++) {
        const r = await get(`https://api.bilibili.com/x/v2/reply?type=1&oid=${aid}&pn=${pn}&ps=20&sort=${sort}`);
        if (r.code !== 0) { rec.error = `${r.code} ${r.message}`; break; }
        const list = (r.data && r.data.replies) || [];
        if (!list.length) break;
        const tmp = [];
        flat(list, tmp, null);
        rec.replies.push(...tmp);
        await sleep(350);
      }
    }
    // 去重
    const seen = new Set();
    rec.replies = rec.replies.filter(x => {
      const k = x.rpid + "|" + x.content;
      if (seen.has(k)) return false;
      seen.add(k);
      return true;
    });
    out.videos[v.key] = rec;
    console.log(`[${v.title}] aid=${aid} 评论 ${rec.replies.length} 条${rec.error ? "（" + rec.error + "）" : ""}`);
  }

  fs.writeFileSync(path.join(DATA, "bili-replies.json"), JSON.stringify(out, null, 2), "utf8");
  console.log("写入 data/bili-replies.json");
}

main().catch(e => { console.error(e); process.exit(1); });
