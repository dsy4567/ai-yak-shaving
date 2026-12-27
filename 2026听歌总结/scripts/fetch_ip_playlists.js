#!/usr/bin/env node
/**
 * 抓取「IP 与企划」专题所需的 UGC 歌单 → data/ip/playlists/<ip>__<pid>.json
 *
 * 匿名调用本地安装的 @neteasecloudmusicapienhanced/api（进程内 require，
 * 不走 3000 端口 HTTP，不涉及登录态），只读公开歌单。
 *
 * 歌单用途：
 * - 官方/官号维护的原声集 → 高置信召回（如终末地原声集 9163832393）
 * - 玩家整理的收录曲/精选 → 补召（命中即计入，质量人工评估过的才列进来）
 * - 东方同人歌单 → 用户听的是同人而非 ZUN 原曲，必须靠同人歌单
 *
 * 落盘字段只保留判定所需：id / name / originCoverType / al / ar / dt / alia，
 * 后续由 scripts/analyze_ip.py 做归属与统计。
 *
 * 用法：node scripts/fetch_ip_playlists.js [--only endfield,pjsk]
 */
const fs = require("fs");
const path = require("path");
const api = require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");

const OUT_DIR = path.resolve(__dirname, "..", "data", "ip", "playlists");
const PAGE = 1000;
const SLEEP = 700;

const PLAYLISTS = {
  endfield: [
    [9163832393, "《明日方舟：终末地》原声集", "哔哩哔哩官网"],
    [17892371641, "终末地 原声带（更新至 1.7 OST）", "咸鱼罐头_XY"],
    [17689769625, "终末地 | 干员EP（更新至小刻）", "荻原藍生"],
    [7339206594, "明日方舟：终末地【OST/EP全收录】", "偷摸灵感咕咕嘎"],
    [10155334336, "明日方舟/终末地 PV 曲（开服至今）", "万泽Wanza"],
  ],
  arknights: [
    [3230059189, "明日方舟原声带（已更新圣诞节日曲）", "_-DARKBLUE-_"],
    [7667652270, "塞壬唱片-MSR（明日方舟歌曲热度排行榜）", "宝藏音乐日推官"],
    [5028981524, "明日方舟角色曲（已更新莫菲丝）", "infiniteX986"],
    [7611214222, "明日方舟 | 干员EP（更新至莫菲丝）", "荻原藍生"],
    [7092469527, "【明日方舟】危机合约主题曲", "心樱星"],
    [7798258030, "明日方舟 boss 战专辑", "寻路者精锐狙击手"],
  ],
  hi3: [
    [4888496428, "崩坏3rd OST", "月-下-观-星"],
    [778063839, "崩坏3原声！", "我永远喜欢芽衣_jpg"],
    [3207470019, "为了世界上所有的美好而战！！", "我的挚爱是琪亚娜"],
    [2674629077, "崩坏3印象曲", "幻羽焰"],
    [2568853244, "崩坏3印象曲（2）", "想吃宵夜的你"],
  ],
  genshin: [
    [897784673, "《原神》游戏原声（七国+旅人全序收录）", "提瓦特的拾音者"],
    [5282201650, "原神 bgm 精选（至冬已更新）", "Ritabita"],
    [6817959304, "原神角色 PV 演示歌曲", "开心的安迪"],
    [8970592755, "原神超好听私藏音乐", "听到网易下架"],
    [14127483642, "原神 | 提瓦特大世界音乐精选", "云音乐游戏酱"],
    [6907955717, "【原神】新春会/生日会/二创 BGM", "卢姥爷的腿环"],
  ],
  starrail: [
    [8385275213, "星穹铁道官方音乐全收录（已更新至 4.3 版）", "显杏珠"],
    [8435268757, "【星穹铁道】热门音乐排行榜 Top100", "宝藏音乐日推官"],
    [10080087679, "星穹铁道 BOSS 战斗曲", "何物值得信赖与守护"],
    [17836323450, "崩坏星穹铁道翁法罗斯全流程音乐", "还有谁要构史"],
    [12431049430, "崩坏星穹铁道人声歌曲甄选", "henryfish"],
  ],
  zzz: [
    [12272695764, "《绝区零》官方音乐合集（已更至 3.3 版本）", "显杏珠"],
    [8747036252, "《绝区零》原声集", "哔哩哔哩官网"],
    [12462495175, "绝区零角色 EP", "空虚先生EmpNEsLr"],
    [13452973599, "绝区零角色歌曲（更新至 3.4）", "住网易云里的悦悦"],
    [13144079176, "绝区零 OST 3.4/战斗/抖腿/运动/ZZZ/摇摆", "我就是神嘿嘿"],
    [12248101223, "【绝区零】热门音乐排行榜 Top100", "宝藏音乐日推官"],
  ],
  pjsk: [
    [5372262073, "Project SEKAI/世界计划/PJSK 收录曲", "恐惧的噩梦_"],
    [4905861512, "初音未来 Project SEKAI / 世界计划 / pjsk", "Haro_M"],
    [6873848825, "(已恢复更新) Project Sekai 世界计划合集", "丨宵崎奏丨"],
    [13986031501, "[世界计划·25时] 歌曲大全", "消毒owo"],
    [13632201192, "世界计划-vbs 全曲", "椋沭"],
    [7495978701, "世界计划 pjsk 翻唱/原唱集（截至 26/12/17）", "米库daisuki"],
    [12614770265, "PJSK 世界计划书下曲（更新至 toya7）", "猫尾草寿司"],
    [12373716501, "project sekai 书下曲（世界.ver)", "怀抱繁星而眠"],
    [7249212447, "【25时ver收录】25時、ナイトコードで。", "Reta_VDfx"],
    [7001300523, "【仅BGM收录】世界计划 缤纷舞台/プロセカ OST", "Reta_VDfx"],
  ],
  zhongv_shimo: [
    [2719429067, "世末歌者系列", ""],
  ],
  zhongv_tianyi: [
    [18756816486, "天依游学记", ""],
  ],
  zhongv_zhonghua: [
    [418953816, "中华少女&百妖少女系列", ""],
  ],
  zhongv_wangxiang: [
    [14464613232, "妄想症系列", ""],
  ],
  touhou: [
    [939372483, "东方幻想乡精品同人曲", "辰莲"],
    [326163434, "【东方同人曲人声系列】东方同人音乐精选", "HaRVYoake"],
    [4922544784, "【东方】入坑必听！100首东方最人气同人曲", "RyohgiS"],
    [1444208, "東方同人名曲赏", "菜籽酱"],
    [2416955681, "东方Project-原曲", "被钓起来的鱼"],
    [977204775, "东方project 人气歌曲精选", "穿越电线Official"],
    [829520066, "评论超过5000的东方project神曲", "句号句号句号句号丶"],
    [434256234, "东方Project［经典的幻想乡神曲］", "十月夜咲枫"],
    [169929085, "「东方Project」东方音乐集 [Vocal&纯音]", "账号已注销"],
    [2262964863, "『东方』英文同人曲 谁说车万无英语神曲！", "_Haltija_"],
    [384057674, "【重!黑!狠!】东方同人金属", "AgapeSaudade"],
    [3033225719, "maimai 收录东方 project 曲", "默默被骑型老虎"],
  ],
};

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function nowShanghai() {
  const d = new Date(Date.now() + 8 * 3600 * 1000);
  return d.toISOString().replace(/\.\d{3}Z$/, "+08:00");
}

function slim(s) {
  return {
    id: s.id,
    name: s.name,
    originCoverType: s.originCoverType === undefined ? null : s.originCoverType,
    has_origin_simple: !!s.originSongSimpleData,
    dt: s.dt || null,
    publishTime: s.publishTime || null,
    album: s.al ? { id: s.al.id, name: s.al.name } : null,
    artists: (s.ar || []).map((a) => ({ id: a.id, name: a.name })),
    alia: s.alia || null,
  };
}

async function withRetry(fn, label) {
  for (let i = 0; i < 3; i++) {
    try {
      return await fn();
    } catch (e) {
      if (i === 2) throw e;
      console.log(`    重试 ${label}: ${e.message}`);
      await sleep(1500 * (i + 1));
    }
  }
}

async function main() {
  const onlyArg = process.argv.find((a) => a.startsWith("--only"));
  const only = onlyArg
    ? (onlyArg.includes("=") ? onlyArg.split("=")[1] : process.argv[process.argv.indexOf(onlyArg) + 1]).split(",")
    : null;
  fs.mkdirSync(OUT_DIR, { recursive: true });

  for (const [ip, list] of Object.entries(PLAYLISTS)) {
    if (only && !only.includes(ip)) continue;
    for (const [pid, expectName, expectCreator] of list) {
      const file = path.join(OUT_DIR, `${ip}__${pid}.json`);
      if (fs.existsSync(file)) {
        console.log(`跳过已存在 ${ip} ${pid}`);
        continue;
      }
      try {
        const detail = await withRetry(() => api.playlist_detail({ id: pid }), `detail ${pid}`);
        const pl = detail.body.playlist || {};
        let songs = [];
        let offset = 0;
        while (true) {
          const t = await withRetry(
            () => api.playlist_track_all({ id: pid, limit: PAGE, offset }),
            `tracks ${pid}@${offset}`
          );
          const page = t.body.songs || [];
          songs = songs.concat(page);
          if (page.length < PAGE) break;
          offset += PAGE;
          await sleep(SLEEP);
        }
        const rec = {
          ip,
          playlist_id: pid,
          playlist_name: pl.name || expectName,
          creator: pl.creator ? pl.creator.nickname : expectCreator,
          track_count: songs.length,
          fetched_at: nowShanghai(),
          songs: songs.map(slim),
        };
        fs.writeFileSync(file, JSON.stringify(rec, null, 0), "utf8");
        console.log(`${ip.padEnd(10)} ${pid}  ${String(songs.length).padStart(4)} 首  ${rec.playlist_name}`);
      } catch (e) {
        console.log(`${ip.padEnd(10)} ${pid}  失败: ${e.message}`);
      }
      await sleep(SLEEP);
    }
  }
}

main().then(() => console.log("done")).catch((e) => {
  console.error(e);
  process.exit(1);
});
