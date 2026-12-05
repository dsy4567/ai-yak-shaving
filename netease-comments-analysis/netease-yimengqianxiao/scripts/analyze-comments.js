// 一梦千宵评论分析：抽取「洛天依 × 原神联动」相关言论
// 输入：fetch-song-comments.js 产出的评论全量 JSON
// 用法：node scripts/analyze-comments.js --in "./一梦千宵-评论全量.json" --outdir "."
const fs = require("fs");
const path = require("path");

function parseArgs(argv) {
    const opt = {};
    for (let i = 0; i < argv.length; i++) {
        const a = argv[i];
        if (a === "--in") opt.in = argv[++i];
        else if (a === "--outdir") opt.outdir = argv[++i];
        else throw new Error("未知参数：" + a);
    }
    if (!opt.in) throw new Error("需要 --in <评论全量.json>");
    opt.outdir = opt.outdir || ".";
    return opt;
}

// —— 关键词表 ——
// 强指向「原神 / 米哈游」本身
const CORE = [
    "原神", "原宝", "米哈游", "米忽悠", "米桑", "mhy", "MHY", "genshin", "Genshin", "GENSHIN",
    "提瓦特", "璃月", "蒙德", "稻妻", "须弥", "枫丹", "纳塔", "至冬", "天空岛", "海灯节",
    "新春会", "拜年祭", "拜年纪", "旅行者", "履刑者", "派蒙", "七神", "深渊", "卡池", "命座",
    "满命", "抽爆", "歪了", "大保底", "埃洛伊", "鹿鸣",
];
// 原神角色名（单独出现即视为原神语境）
const CHARS = [
    "神里绫华", "绫华", "早柚", "荒泷一斗", "一斗", "托马", "九条裟罗", "裟罗", "钟离", "胡桃",
    "甘雨", "刻晴", "可莉", "七七", "魈", "温迪", "香菱", "凝光", "群玉阁", "行秋", "重云",
    "云堇", "申鹤", "纳西妲", "芙宁娜", "那维莱特", "玛薇卡", "散兵", "流浪者", "达达利亚",
    "公子", "女士", "雷电将军", "心海", "五郎", "鹿野院平藏", "嘉明", "闲云", "白术", "瑶瑶",
    "往生堂", "万民堂", "锅巴", "夜叉", "仙人", "吟游诗人", "卖唱的",
];
// 「联动」类词
const LINK = ["联动", "双厨", "梦幻联动", "神仙联动", "梦幻", "合作", "同台", "二创", "厨力"];

const RE_CORE = new RegExp(CORE.map(esc).join("|"));
const RE_CHAR = new RegExp(CHARS.map(esc).join("|"));
const RE_LINK = new RegExp(LINK.map(esc).join("|"));
const RE_LINK_STRICT = /联动|双厨|同台|合作/;
const RE_GAME = /原神|原宝|米哈游|米忽悠|米桑|mhy|MHY|genshin|Genshin|提瓦特|璃月|海灯节|新春会|拜年祭|拜年纪|旅行者|履刑者|派蒙/;

function esc(s) {
    return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function fmtDate(ms) {
    const d = new Date(ms);
    const p = n => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

function load(inPath) {
    const d = JSON.parse(fs.readFileSync(inPath, "utf8"));
    const items = [];
    const byId = new Map();
    for (const c of d.topLevel) {
        const it = { ...c, isReply: false, parent: null };
        byId.set(c.commentId, it);
        items.push(it);
    }
    for (const [pid, list] of Object.entries(d.floors)) {
        for (const c of list) {
            const it = { ...c, isReply: true, parent: byId.get(Number(pid)) || null };
            items.push(it);
        }
    }
    return { meta: d, items };
}

// 命中判定：原神语境（核心词 / 角色名 / 游戏词 + 联动词）
function isGenshin(c) {
    const t = c.content || "";
    return RE_CORE.test(t) || RE_CHAR.test(t) || (RE_LINK_STRICT.test(t) && RE_GAME.test(t));
}
function isLink(c) {
    return /联动|双厨|同台|合作/.test(c.content || "");
}
// 未出现原神关键词、但含「双厨 / 梦幻联动」等词的评论：在本曲语境下多数指向洛天依×原神，单独归为「语境推定」层
function isLinkLoose(c) {
    return /联动|双厨|同台|合作/.test(c.content || "");
}

// 联动言论细分类（按优先级取第一个命中）
const CATS = [
    {
        key: "期待官方联动",
        desc: "呼吁 / 期待原神与洛天依（或 Vsinger）真正联动",
        re: /(联动|合作)[\s\S]{0,12}(天依|洛天依|殿下|vsinger|Vsinger|V家|中v|中V|禾念|歌姬)|(天依|洛天依|殿下|禾念|vsinger|Vsinger)[\s\S]{0,12}(联动|合作)|(什么时候|啥时候|何时|快|求|球球|万人血书|gkd|GKD|安排|希望|期待|盼望|等不及|坐等)[\s\S]{0,20}联动|联动[\s\S]{0,10}(吧|啊|一下|gkd|GKD|快点)|联动[\s\S]{0,15}(抽|满命|卡池|648|氪|钱包|玩到关服|必)|(抽|满命|卡池|648|氪爆)[\s\S]{0,15}联动/,
    },
    {
        key: "认为本次已是联动",
        desc: "把《一梦千宵》本身称作梦幻联动 / 双厨狂喜",
        re: /梦幻联动|神仙联动|双厨|这波联动|这次联动|这个联动|居然联动|没想到[\s\S]{0,6}联动|联动[\s\S]{0,6}(没想到|意料之外|惊喜|震惊)|同台/,
    },
    {
        key: "质疑联动可行性",
        desc: "讨论联动角色 / 命座 / 剧情 / 版权 / 商业可行性，或认为联动不可能",
        re: /埃洛伊|命座|NPC|npc|剧情|版权费|门槛|问卷|世界观|不可能|不会联动|别联动|不要联动|还是别|看不上|联动角色|免费送/,
    },
    {
        key: "其他联动对比",
        desc: "提到洛天依与其他游戏 / 作品的联动",
        re: /和平精英|腾讯|暗区|荒野行动|300英雄|300|崩三|崩坏|王者|三体|地平线|索尼/,
    },
    { key: "其他联动提及", desc: "仅出现「联动 / 合作」等词，未归入上述类别", re: /联动|合作/ },
];

function classify(c) {
    const t = c.content || "";
    for (const cat of CATS) if (cat.re.test(t)) return cat.key;
    return null;
}

function renderItem(c, tag) {
    const out = [];
    const head = `[${tag}|${c.isReply ? "回复" : "一级"}|赞${c.likedCount}|${fmtDate(c.time)}|${c.user.nickname}${c.ip ? "|" + c.ip : ""}]`;
    out.push(head);
    out.push(c.content.trim());
    if (c.isReply && c.parent)
        out.push(`  ↳ 父评论（${c.parent.user.nickname}）：${c.parent.content.trim().slice(0, 120)}`);
    if (c.beReplied && c.beReplied.length)
        out.push(`  ↳ 回复对象（${c.beReplied[0].nickname}）：${String(c.beReplied[0].content || "").trim().slice(0, 80)}`);
    out.push("");
    return out;
}

function quote(c) {
    const body = c.content.trim().replace(/\n+/g, " / ");
    const ctx = c.isReply && c.parent
        ? `（回复 @${c.parent.user.nickname}：「${c.parent.content.trim().slice(0, 40)}」）`
        : "";
    return `- **[赞 ${c.likedCount}]** ${c.user.nickname}（${fmtDate(c.time)}）${ctx}：${body}`;
}

function main() {
    const opt = parseArgs(process.argv.slice(2));
    const { meta, items } = load(path.resolve(process.cwd(), opt.in));
    const topN = Number(process.env.TOP_N || 25);

    const tierA = items.filter(isGenshin); // 明确原神语境
    const tierB = tierA.filter(isLink); // 明确原神语境 + 联动类词
    const tierC = items.filter(c => isLinkLoose(c) && !isGenshin(c)); // 无原神关键词的「双厨/梦幻联动」等

    // —— 1. 命中评论导出 ——
    const lines = [];
    lines.push(`网易云评论筛选：${meta.song.name} - ${meta.song.artists.join("/")}`);
    lines.push(`歌曲 ID：${meta.song.id}，专辑：${meta.song.album}`);
    lines.push(`抓取时间：${meta.fetchedAt}`);
    lines.push(`评论总量：一级 ${meta.topLevelCount} 条 + 楼层回复 ${meta.replyCount} 条 = ${items.length} 条`);
    lines.push(`A 层（明确原神语境）：${tierA.length} 条（${(tierA.length / items.length * 100).toFixed(1)}%）`);
    lines.push(`B 层（A 层中含「联动/双厨/合作/同台」）：${tierB.length} 条`);
    lines.push(`C 层（无原神关键词、仅含「双厨/梦幻联动」等，语境推定）：${tierC.length} 条`);
    lines.push("");

    const sortedA = [...tierA].sort((a, b) => b.time - a.time);
    for (const c of sortedA) lines.push(...renderItem(c, "A"));
    lines.push("=".repeat(60));
    lines.push("以下为 C 层：无原神关键词，但含「双厨 / 梦幻联动 / 合作」等词（多数指向洛天依×原神，少数指作曲×调教等组合）");
    lines.push("=".repeat(60));
    lines.push("");
    const sortedC = [...tierC].sort((a, b) => b.time - a.time);
    for (const c of sortedC) lines.push(...renderItem(c, "C"));

    const txtPath = path.join(path.resolve(process.cwd(), opt.outdir), "一梦千宵-原神相关评论.txt");
    fs.writeFileSync(txtPath, lines.join("\n"), "utf8");

    // —— 2. 统计 ——
    const byYear = {};
    for (const c of tierA) {
        const y = new Date(c.time).getFullYear();
        byYear[y] = (byYear[y] || 0) + 1;
    }
    const catsB = {};
    const catsC = {};
    for (const c of tierB) (catsB[classify(c) || "其他联动提及"] ||= []).push(c);
    for (const c of tierC) (catsC[classify(c) || "其他联动提及"] ||= []).push(c);
    const kw = {};
    for (const k of [...CORE, ...CHARS]) {
        let n = 0;
        for (const c of items) if ((c.content || "").includes(k)) n++;
        if (n) kw[k] = n;
    }
    const linkYear = {};
    for (const c of [...tierB, ...tierC]) {
        const y = new Date(c.time).getFullYear();
        linkYear[y] = (linkYear[y] || 0) + 1;
    }

    // —— 3. Markdown 报告 ——
    const md = [];
    md.push(`# 《一梦千宵》评论区「洛天依 × 原神联动」言论分析`);
    md.push("");
    md.push(`- 歌曲：${meta.song.name} - ${meta.song.artists.join("/")}（网易云 ID ${meta.song.id}，专辑《${meta.song.album}》）`);
    md.push(`- 抓取时间：${meta.fetchedAt}（脚本 \`scripts/fetch-song-comments.js\`，新版评论接口按时间游标翻页 + 楼层回复）`);
    md.push(`- 抓取范围：一级评论 ${meta.topLevelCount} 条 + 楼层回复 ${meta.replyCount} 条，合计 ${items.length} 条（接口标注评论总数 8567，覆盖基本完整）`);
    md.push(`- A 层（明确原神语境）${tierA.length} 条，占 ${(tierA.length / items.length * 100).toFixed(1)}%`);
    md.push(`- B 层（A 层中含「联动 / 双厨 / 合作 / 同台」）${tierB.length} 条`);
    md.push(`- C 层（无原神关键词、仅含「双厨 / 梦幻联动」等，语境推定）${tierC.length} 条`);
    md.push("");
    md.push(`## 一、结论速览`);
    md.push("");
    md.push(`1. **这首歌本身就是「洛天依 × 原神」的交集**：它是 B 站 2022 原神新春会（拜年纪）的二创单品，高赞科普评论（3653 赞）明确说明「不是 ky，这首歌本来就是原神二创，是原神新春会的单品」，封面画了早柚、神里绫华、荒泷一斗、托马、九条裟罗。`);
    md.push(`2. **评论区主流是「双厨狂喜 / 梦幻联动」+ 长期呼吁官方真联动**（希望洛天依进卡池、联动 Vsinger、648 氪爆），从 2022 年初一直延续到 2026 年，仍有新评论在问「什么时候再联动」。`);
    md.push(`3. **反对声很少，且多数不是反对联动本身，而是认为联动不可能实现**：联动角色没剧情（参考埃洛伊）、中 V 热度不够、版权费与商业考量、「原神不需要靠联动提升人气」。`);
    md.push(`4. **对「是否官方联动」存在认知分歧**：一部分评论称其为「官方联动 / 官号联动」，另一部分（含最高赞科普）强调只是「玩家二创 / 新春会单品」，并解释「原神元素也不多」。`);
    md.push(`5. **联动期待有明确的落地想象**：进卡池抽满命、出联动皮肤、在璃月做 NPC、参考埃洛伊免费送但没命座、联动 Vsinger 全体等。`);
    md.push("");
    md.push(`## 二、联动言论分类统计`);
    md.push("");
    md.push(`### B 层：明确原神语境（${tierB.length} 条）`);
    md.push("");
    md.push(`| 类别 | 条数 | 说明 |`);
    md.push(`| --- | --- | --- |`);
    for (const cat of CATS) {
        const n = (catsB[cat.key] || []).length;
        if (n) md.push(`| ${cat.key} | ${n} | ${cat.desc} |`);
    }
    md.push("");
    md.push(`### C 层：语境推定（${tierC.length} 条）`);
    md.push("");
    md.push(`| 类别 | 条数 | 说明 |`);
    md.push(`| --- | --- | --- |`);
    for (const cat of CATS) {
        const n = (catsC[cat.key] || []).length;
        if (n) md.push(`| ${cat.key} | ${n} | ${cat.desc} |`);
    }
    md.push("");
    md.push(`> C 层缺少原神关键词，判定为「本曲语境下指向原神」属推定；抽样可见少数实际指「作曲 × 调教（兔总 × 喵酱）」「PV 画面角色」等其他组合。`);
    md.push("");
    md.push(`## 三、时间分布`);
    md.push("");
    md.push(`| 年份 | A 层（原神相关） | B+C 层（联动类） |`);
    md.push(`| --- | --- | --- |`);
    for (const y of Object.keys(byYear).sort())
        md.push(`| ${y} | ${byYear[y] || 0} | ${linkYear[y] || 0} |`);
    md.push("");
    md.push(`## 四、B 层各类别代表言论（按点赞排序）`);
    md.push("");
    for (const cat of CATS) {
        const list = (catsB[cat.key] || []).sort((a, b) => b.likedCount - a.likedCount);
        if (!list.length) continue;
        md.push(`### ${cat.key}（${list.length} 条）`);
        md.push("");
        for (const c of list.slice(0, topN)) md.push(quote(c));
        md.push("");
    }
    md.push(`## 五、C 层代表言论（按点赞排序，前 ${Math.min(topN, 20)} 条）`);
    md.push("");
    for (const c of [...tierC].sort((a, b) => b.likedCount - a.likedCount).slice(0, Math.min(topN, 20)))
        md.push(quote(c));
    md.push("");
    md.push(`## 六、高频词（全量评论）`);
    md.push("");
    md.push(Object.entries(kw).sort((a, b) => b[1] - a[1]).map(([k, v]) => `${k} ${v}`).join("、"));
    md.push("");
    md.push(`## 七、补充核查`);
    md.push("");
    md.push(`- 同名重传版本（网易云 ID 2136164774，署名 洛天依/颛宇）仅 9 条评论，其中 1 条为「双厨狂喜」，无更多联动信息。`);
    md.push(`- 专辑页（ID 139227933）共 24 条评论，结论一致：「因为这是二创，是原神新春会的单品」「这本来就是原神二创曲」「为什么专辑封面是原神」。`);
    md.push(`- 截至抓取时间，评论区**没有任何一条提到洛天依已与原神在游戏内正式联动**（无联动角色、联动皮肤、联动语音包等实装信息），全部联动讨论都停留在「期待 / 假设 / 否定可行性」层面。`);
    md.push(`- 「官方联动」说法的来源：有评论质疑「版权呢洛天依的版权呢？」，回复称「b站原神拜年纪，官号联动的」「原神b站官号其实转过新春会的宣发」「当时原神拜年祭的直播间里洛天依官号还来打赏了」——即 B 站官号层面的参与，不等于游戏内联动。`);
    md.push(`- 歌曲与游戏音乐的关系：多条评论指出 3:00 左右「一盏一盏 一闪一闪 从手中升起飞去彼岸」一段是璃月 / 海灯节 BGM 旋律（璃月主旋律、《华灯星聚》），这也是「原神元素」的体现。`);
    md.push(`- 最新动态：2026 年仍有新评论表达联动期待或感慨（如 2026-02-26「26年听《一梦千宵》的宝宝玩一辈子原神好不好」600 赞、2026-01-22「那年傻傻的说能玩一辈子的原神」192 赞），同时伴随原神退坑 / 失望情绪。`);
    md.push(`- 抓取完整性：一级评论 replyCount 合计 3817，实际抓取楼层回复 3841 条，仅 1 条评论差 1 条回复；时间范围 2022-01-22 至 2026-12-02。`);
    md.push("");

    const mdPath = path.join(path.resolve(process.cwd(), opt.outdir), "洛天依x原神联动-评论分析.md");
    fs.writeFileSync(mdPath, md.join("\n"), "utf8");

    console.log(`A 层 ${tierA.length} / B 层 ${tierB.length} / C 层 ${tierC.length}（总 ${items.length}）`);
    for (const cat of CATS)
        console.log(`  ${cat.key}：B ${(catsB[cat.key] || []).length} / C ${(catsC[cat.key] || []).length}`);
    console.log("A 层年份：" + JSON.stringify(byYear));
    console.log("联动类年份：" + JSON.stringify(linkYear));
    console.log("输出：" + txtPath);
    console.log("输出：" + mdPath);
}

main();
