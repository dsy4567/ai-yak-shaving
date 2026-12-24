#!/usr/bin/env node
/**
 * 抓取「我喜欢的音乐」歌单（specialType=5）的完整曲目顺序，落盘 data/annual/。
 *
 * 走获取歌单曲目接口（playlist_detail 的 trackIds：一次全量、顺序 = 歌单实际排序，
 * 用户未手动拖动时即点赞时间序）；不使用 likelist 等不保证顺序的接口。
 * 匿名调用本地 @neteasecloudmusicapienhanced/api（进程内 require，不走 3000 端口）。
 * 若匿名不可见，脚本会报错退出，届时再与用户确认是否启用登录态。
 *
 * 用法：node scripts/fetch_liked_playlist.js
 */
const fs = require("fs");
const path = require("path");
const api = require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");

const OUT_DIR = path.resolve(__dirname, "..", "data", "annual");
const PID = 7968016922; // 「我喜欢的音乐」（specialType=5，见 music-taste/raw/playlists-meta.json）

function nowShanghai() {
  const d = new Date(Date.now() + 8 * 3600 * 1000);
  return d.toISOString().replace(/\.\d{3}Z$/, "+08:00");
}

(async () => {
  fs.mkdirSync(OUT_DIR, { recursive: true });
  const detail = await api.playlist_detail({ id: PID });
  const pl = detail.body.playlist;
  if (!pl) throw new Error("playlist 为空（可能匿名不可见或接口受限）");
  const out = path.join(OUT_DIR, "liked_playlist_tracks.json");
  fs.writeFileSync(
    out,
    JSON.stringify(
      {
        fetched_at: nowShanghai(),
        playlist_id: PID,
        name: pl.name,
        special_type: pl.specialType,
        track_count: pl.trackCount,
        update_time: pl.updateTime,
        order_note:
          "trackIds 顺序为服务端返回序（头部≈最新、尾部≈最早，中部经实证存在乱序，不可依赖）；" +
          "每个元素自带 at（addTime，最后生效点赞的毫秒时间戳），统计一律用 at 而非顺序",
        track_ids: (pl.trackIds || []).map((t) => ({ id: t.id, at: t.at })),
      },
      null,
      2
    ) + "\n",
    "utf-8"
  );
  console.log(`${pl.name} trackCount=${pl.trackCount} trackIds=${(pl.trackIds || []).length} -> ${out}`);
})();
