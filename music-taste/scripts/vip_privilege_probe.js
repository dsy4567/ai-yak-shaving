#!/usr/bin/env node
/**
 * 匿名复核单曲的播放/下载权限，不登录、不经过 127.0.0.1:3000。
 *
 * 用法：
 *   node scripts/vip_privilege_probe.js 347230 1963053471 1461644515
 *
 * 输出一行一首：
 *   id  name  fee  st  播放码/码率/试听区间  下载码/码率
 *
 * 说明（2026-12 实测）：
 *   fee=1 非会员播放返回 30–45 秒试听；fee=4 直接 -110；fee=8 播放 320k、下载 -105。
 */
const MODULE =
  process.env.NETEASE_API_MODULE ||
  "/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api";

const api = require(MODULE);
const ids = process.argv.slice(2).map(Number).filter(Boolean);
if (!ids.length) {
  console.error("用法: node scripts/vip_privilege_probe.js <song_id...>");
  process.exit(2);
}

const bodyOf = (resp) => {
  const body = resp && resp.body !== undefined ? resp.body : resp;
  if (typeof body === "string") {
    try {
      return JSON.parse(body);
    } catch {
      return {};
    }
  }
  return body || {};
};

async function main() {
  const detail = bodyOf(await api.song_detail({ ids: ids.join(",") }));
  const info = new Map();
  for (const s of detail.songs || []) {
    info.set(Number(s.id), {
      name: s.name,
      fee: s.fee,
      st: s.st,
      h: s.h && s.h.br,
      sq: s.sq && s.sq.br,
    });
  }

  const play = bodyOf(await api.song_url({ id: ids.join(","), level: "exhigh" }));
  const playMap = new Map();
  for (const d of play.data || []) {
    playMap.set(Number(d.id), d);
  }

  for (const id of ids) {
    const meta = info.get(id) || {};
    const p = playMap.get(id) || {};
    const trial = p.freeTrialInfo
      ? `${p.freeTrialInfo.start}-${p.freeTrialInfo.end}s`
      : "-";
    let dl = {};
    try {
      dl = bodyOf(await api.song_download_url({ id, br: 320000 })).data || {};
    } catch (err) {
      dl = { code: String(err.message || err) };
    }
    console.log(
      [
        id,
        String(meta.name || "?").padEnd(28),
        `fee=${meta.fee}`,
        `st=${meta.st}`,
        `播放 ${p.code}/${p.br || 0}br 试听=${trial}`,
        `下载 ${dl.code}/${dl.br || 0}br`,
        `h=${meta.h || 0} sq=${meta.sq || 0}`,
      ].join("  ")
    );
  }
}

main().catch((err) => {
  console.error(err && err.stack ? err.stack : err);
  process.exit(1);
});
