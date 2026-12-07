// 洛天依官方生贺曲 2021–2026 评论区抓取
// 产物：data/comments.json
// 网易云：逐曲抓全部一级评论（分页 100/页）+ 热门评论
// B 站：官方 PV 的播放/互动数据 + 匿名可见的热门评论（接口限制，通常仅 3 条/页）
// 用法：node comments.js
const fs = require("fs");
const path = require("path");
const crypto = require("crypto");
const https = require("https");

const api = require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");

const ROOT = path.resolve(__dirname, "..");
const DATA = path.join(ROOT, "data");
const sleep = ms => new Promise(r => setTimeout(r, ms));

// 2025《珍珠》官方无网易云条目，取评论最多的非官方版本（ACE COVER）
const SONGS = [
  { year: 2021, id: 1979007507, name: "夏虫", bvid: "BV1Hf4y1L7MF" },
  { year: 2022, id: 1963053471, name: "光与影的对白", bvid: "BV1dZ4y1Y7bt" },
  { year: 2023, id: 2062921141, name: "月华舞", bvid: "BV19W4y1f7hz" },
  { year: 2024, id: 2604528476, name: "再声 Recall", bvid: "BV1JH4y1w7Ks",
    note: "网易云条目为日文版（官方），中文版仅在 B 站 PV" },
  { year: 2025, id: 2725335189, name: "珍珠（非官方最热 ACE COVER）", bvid: "BV1ZuGgzgENF",
    note: "官方无网易云条目；取搜索结果中评论数最高的非官方版本" },
  { year: 2026, id: 3402764238, name: "风之子", bvid: "BV1kfjR6uEye" },
];

const UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36";
const COOKIE = "buvid3=00000000-0000-0000-0000-000000000000infoc";

function httpJson(url, retries = 3) {
  return new Promise((resolve, reject) => {
    const req = https.get(url, { headers: { "User-Agent": UA, Referer: "https://www.bilibili.com/", Cookie: COOKIE } }, res => {
      let buf = "";
      res.setEncoding("utf8");
      res.on("data", d => (buf += d));
      res.on("end", () => {
        try { resolve(JSON.parse(buf)); } catch (e) { reject(e); }
      });
    });
    req.on("error", reject);
    req.setTimeout(30000, () => req.destroy(new Error("timeout")));
    req.on("error", reject);
  });
}

async function biliGet(url, retries = 3) {
  for (let i = 0; i < retries; i++) {
    try {
      const d = await httpJson(url);
      if (d.code !== 0) throw new Error("bili code " + d.code + " " + d.message);
      return d;
    } catch (e) {
      if (i === retries - 1) throw e;
      await sleep(600 * (i + 1));
    }
  }
}

// ---- B 站 wbi 签名 ----
const MIXIN_TAB = [46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35, 27, 43, 5, 49, 33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13, 37, 48, 7, 16, 24, 55, 40, 61, 26, 17, 0, 1, 60, 51, 30, 4, 22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11, 36, 20, 34, 44, 52];
let WBI_MIXIN = null;

async function getMixin() {
  if (WBI_MIXIN) return WBI_MIXIN;
  const nav = await biliGet("https://api.bilibili.com/x/web-interface/nav");
  const img = nav.data.wbi_img.img_url.split("/").pop().split(".")[0];
  const sub = nav.data.wbi_img.sub_url.split("/").pop().split(".")[0];
  const orig = img + sub;
  WBI_MIXIN = MIXIN_TAB.map(i => orig[i]).join("").slice(0, 32);
  return WBI_MIXIN;
}

function enc(v) {
  return encodeURIComponent(String(v)).replace(/[!'()*]/g, c =>
    "%" + c.charCodeAt(0).toString(16).toUpperCase());
}

async function biliWbi(url, params) {
  const mixin = await getMixin();
  const all = { ...params, wts: Math.floor(Date.now() / 1000) };
  const query = Object.keys(all).sort().map(k => `${k}=${enc(all[k])}`).join("&");
  const w = crypto.createHash("md5").update(query + mixin).digest("hex");
  return biliGet(`${url}?${query}&w_rid=${w}`);
}

async function fetchBili(bvid) {
  const view = await biliGet(`https://api.bilibili.com/x/web-interface/view?bvid=${bvid}`);
  const v = view.data;
  const seen = new Map();
  const add = r => {
    if (!r || !r.content) return;
    seen.set(r.rpid, {
      user: r.member && r.member.uname,
      liked: r.like,
      time: r.ctime * 1000,
      content: r.content.message,
    });
  };
  // 旧接口的热门 3 条
  try {
    const old = await biliGet(`https://api.bilibili.com/x/v2/reply?type=1&oid=${v.aid}&sort=2&ps=20&pn=1`);
    for (const r of (old.data && old.data.replies) || []) add(r);
  } catch (e) { /* 接口可能限流 */ }
  // 新版 wbi 热门/时间流
  for (const mode of ["3", "2"]) {
    try {
      const d = await biliWbi("https://api.bilibili.com/x/v2/reply/wbi/main", {
        oid: String(v.aid), type: "1", mode,
        pagination_str: JSON.stringify({ offset: "" }),
        plat: "1", seek_rpid: "", web_location: "1315875",
      });
      const x = d.data || {};
      for (const r of x.replies || []) add(r);
      for (const r of x.top_replies || []) add(r);
      for (const r of x.top || []) add(r);
    } catch (e) { /* 可选 */ }
    await sleep(250);
  }
  const hot = [...seen.values()].sort((a, b) => b.liked - a.liked);
  return {
    bvid, aid: v.aid, title: v.title, owner: v.owner && v.owner.name,
    pubdate: v.pubdate, duration: v.duration,
    stat: v.stat, hotComments: hot, fetchedComments: hot.length,
    note: "匿名接口仅返回少量热门评论；评论总数见 stat.reply",
  };
}

async function neteaseComments(id, name) {
  const detail = (await api.song_detail({ ids: String(id) })).body;
  const s = detail.songs[0];
  const first = (await api.comment_music({ id, limit: 100, offset: 0 })).body;
  const total = first.total || 0;
  const hotComments = (first.hotComments || []).map(c => ({
    user: c.user && c.user.nickname, liked: c.likedCount, time: c.time,
    content: c.content,
  }));
  const comments = [];
  const seen = new Set();
  const push = cs => {
    for (const c of cs || []) {
      if (seen.has(c.commentId)) continue;
      seen.add(c.commentId);
      comments.push({
        id: c.commentId,
        user: c.user && c.user.nickname,
        liked: c.likedCount,
        time: c.time,
        content: c.content,
      });
    }
  };
  push(first.comments);
  // 匿名接口 offset 只能取最新/最旧两段；用 before 时间游标连续翻页
  const cap = Math.min(total, 6000);
  let before = (first.comments && first.comments.length)
    ? first.comments[first.comments.length - 1].time : null;
  let stall = 0;
  while (before && comments.length < cap && stall < 2) {
    let got = null;
    for (let retry = 0; retry < 3; retry++) {
      try {
        const r = await api.comment_music({ id, limit: 100, before });
        got = r.body;
        break;
      } catch (e) {
        await sleep(800 * (retry + 1));
      }
    }
    if (!got || !got.comments || !got.comments.length) break;
    const n0 = comments.length;
    push(got.comments);
    stall = comments.length > n0 ? 0 : stall + 1;
    const lastTime = got.comments[got.comments.length - 1].time;
    if (lastTime >= before) break;
    before = lastTime;
    await sleep(120);
  }
  return {
    id, title: s.name, artists: s.ar.map(a => a.name), album: s.al.name,
    fee: s.fee, totalComments: total, fetchedComments: comments.length,
    hotComments, comments,
    note: name,
  };
}

(async () => {
  fs.mkdirSync(DATA, { recursive: true });
  const out = [];
  for (const s of SONGS) {
    console.log(`>>> ${s.year} ${s.name}`);
    const ne = await neteaseComments(s.id, s.note);
    console.log(`    网易云 ${ne.title} | 总评论 ${ne.totalComments} | 抓到 ${ne.fetchedComments}`);
    let bili = null;
    try {
      bili = await fetchBili(s.bvid);
      console.log(`    B站 ${bili.title} | 播放 ${bili.stat.view} | 评论 ${bili.stat.reply} | 热评 ${bili.fetchedComments}`);
    } catch (e) {
      console.log(`    B站失败：${e.message}`);
    }
    out.push({ year: s.year, name: s.name, note: s.note, netease: ne, bilibili: bili });
  }
  fs.writeFileSync(path.join(DATA, "comments.json"),
    JSON.stringify({ generatedAt: new Date().toISOString(), songs: out }, null, 1), "utf8");
  console.log("写出 data/comments.json");
})().catch(e => { console.error("ERR", e && e.stack); process.exit(1); });
