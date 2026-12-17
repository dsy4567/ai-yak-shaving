const fs = require("fs");
const path = require("path");

const raw = fs.readFileSync(path.join(__dirname, "huaguduo-1216-new.txt"), "utf8");
const blocks = raw.split(/\n## /).slice(1);
const targets = {};

for (const b of blocks) {
  const title = b.split("\n")[0];
  const name = title.replace(/\s*id\s*\d+\s*$/, "");
  const m = title.match(/id (\d+)/);
  const body = b.split("### 新增评论全文")[1] || "";
  const main = body.split("### 当前热门/置顶")[0];
  const hot = body.split("### 当前热门/置顶")[1] || "";
  const parse = t => t.split("\n").filter(l => l.startsWith("[")).map(l => {
    const mm = l.match(/^\[(.+?)\]\[赞(\d+)\] (.*)$/);
    return mm ? { time: mm[1], like: +mm[2], text: mm[3] } : null;
  }).filter(Boolean);
  targets[name] = { id: m && m[1], list: parse(main), hot: parse(hot) };
}

const groups = {
  "抄袭/洗歌/版权/授权/编曲": /(抄袭|洗歌|抄|版权|授权|授权费|beat|编曲|署名|原创|偷|搬运|补票|商用)/i,
  "换源/新旧版/原版": /(换源|换伴奏|改版|新版|旧版|原版|原音源|原曲|改的|改得|重编|重制|新版编曲|换掉)/,
  "难听/毁了/失望": /(难听|难顶|毁了|毁歌|失望|厕|辣耳|听不下去|什么鬼|不如|糟蹋|可惜)/,
  "好听/支持/辩护": /(好听|好汀|喜欢|支持|最佳|封神|yyds|神曲|还行|能听|接受)/,
  "良心/画地为牢": /(良心|画地为牢|值多少钱)/,
  "神偷/旷世奇才": /(神偷|偷子|搬运工|黄金矿工|旷世奇|盐细盐|亚偷)/,
  "825/litterzy": /(825|82\.5|82w|litterzy|李特基|舒芙蕾)/,
  "天依/锦依卫/禾念": /(天依|锦依卫|禾念|稔|官方|运营|Vsinger)/,
  "闪P/企划/比赛": /(闪P|闪p|企划|比赛|原创榜|投稿)/,
  "下架/删除/下掉": /(下架|删除|下掉|撤下|摘出|移出)/,
  "道歉/声明/回应": /(道歉|声明|回应|解释|公告|装死|冷处理)/,
  "起诉/律师/维权": /(起诉|律师|法律|维权|诉讼|赔偿)/,
  "演唱会/生日会/现场": /(演唱会|生日会|现场|live|巡演)/,
  "AI/声库争论": /(ai|AI|声库|假唱|虚拟歌手|vocaloid|初音)/,
  "音质/缓存/下载": /(缓存|下载|音质|b站|B站|网盘|邮箱|私信)/,
  "乐子/玩梗": /(乐子|玩梗|纳尼|懂你意思|点开最新|Never Gonna|哈哈哈|笑死|绷)/,
  "沉默/退圈/离开": /(退圈|脱粉|再见|卸载|不听|最后一次|留个脚印|退订)/,
};

console.log("=== 分组统计 ===");
for (const [name, t] of Object.entries(targets)) {
  const n = t.list.length;
  const likes = t.list.reduce((a, c) => a + c.like, 0);
  console.log(`\n## ${name} — ${n} 条 / ${likes} 赞 / 均 ${(likes / (n || 1)).toFixed(1)} 赞`);
  const rows = Object.entries(groups).map(([k, re]) => {
    const hit = t.list.filter(c => re.test(c.text));
    return [k, hit.length, hit.reduce((a, c) => a + c.like, 0)];
  }).sort((a, b) => b[1] - a[1]);
  for (const [k, c, l] of rows) if (c) console.log(`  ${k}: ${c} 条 / ${l} 赞`);
  const top = [...t.list].sort((a, b) => b.like - a.like).slice(0, 15);
  console.log("  -- 最高赞 --");
  for (const c of top) if (c.like >= 5) console.log(`  [${c.like}] ${c.time} ${c.text.replace(/\n/g, " ").slice(0, 160)}`);
  console.log("  -- 当前热评(前8) --");
  for (const c of t.hot.slice(0, 8)) console.log(`  [${c.like}] ${c.time} ${c.text.replace(/\n/g, " ").slice(0, 120)}`);
}

// 时间分布（洛天依版）
const main = targets["花骨朵（洛天依×亚细亚）"];
if (main) {
  const hours = {};
  for (const c of main.list) {
    const h = c.time.split(" ")[1].split(":")[0];
    hours[h] = (hours[h] || 0) + 1;
  }
  console.log("\n=== 洛天依版按小时（全部10天累计） ===");
  console.log(Object.entries(hours).sort().map(([h, n]) => `${h}时 ${n}`).join(" | "));
  const days = {};
  for (const c of main.list) {
    const d = c.time.split(" ")[0];
    days[d] = days[d] || { n: 0, l: 0 };
    days[d].n++; days[d].l += c.like;
  }
  console.log("\n=== 洛天依版按日 ===");
  console.log(Object.entries(days).sort().map(([d, v]) => `${d}: ${v.n}条/${v.l}赞`).join("\n"));
}
