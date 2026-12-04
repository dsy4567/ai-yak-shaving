#!/usr/bin/env bash
# rime-sync.sh — 电脑(fcitx5-rime) 与 手机(fcitx5-android) 之间同步 Rime 用户词库
#
# 只交换 sync/<installation_id>/*.userdb.txt（用户学习数据），
# 不动 build/、*.userdb、词库、方案等程序层文件。
#
# 用法：
#   ./rime-sync.sh status      查看两端同步目录状态
#   ./rime-sync.sh pull        把手机的学习数据取到电脑并合并（含部署）
#   ./rime-sync.sh push        把电脑的学习数据推到手机（手机上需再点一次「部署」）
#   ./rime-sync.sh all         pull + 部署电脑 + push
#
# 依赖：adb、rime_deployer、fcitx5-remote

set -euo pipefail

ADB="${ADB:-adb}"
DESK="${DESK:-$HOME/.local/share/fcitx5/rime}"
PHONE="${PHONE:-/sdcard/Android/data/org.fcitx.fcitx5.android/files/data/rime}"
SHARED_DATA="${SHARED_DATA:-/usr/share/rime-data}"

die() { echo "错误：$*" >&2; exit 1; }

need_adb() {
  "$ADB" get-state >/dev/null 2>&1 || die "手机未连接或未授权 adb"
}

desk_id() {
  sed -n 's/^installation_id:[[:space:]]*//p' "$DESK/installation.yaml" | tr -d '"\r '
}

phone_id() {
  need_adb
  "$ADB" shell "cat '$PHONE/installation.yaml'" 2>/dev/null \
    | sed -n 's/^installation_id:[[:space:]]*//p' | tr -d '"\r '
}

count_txt() { find "$1" -maxdepth 1 -name '*.userdb.txt' 2>/dev/null | wc -l | tr -d ' '; }

latest_txt() {
  find "$1" -maxdepth 1 -name '*.userdb.txt' -printf '%T+ %s %f\n' 2>/dev/null \
    | sort | tail -1
}

cmd_status() {
  local did pid
  did=$(desk_id); pid=$(phone_id)
  echo "电脑 installation_id: $did"
  echo "  目录: $DESK/sync/$did"
  echo "  txt 数: $(count_txt "$DESK/sync/$did")"
  echo "  最新: $(latest_txt "$DESK/sync/$did")"
  echo
  echo "手机 installation_id: $pid"
  echo "  目录: $PHONE/sync/$pid"
  echo "  txt 数: $(count_txt_phone "$pid")"
  echo "  最新: $(latest_txt_phone "$pid")"
}

count_txt_phone() {
  "$ADB" shell "ls '$PHONE/sync/$1'/*.userdb.txt 2>/dev/null | wc -l" | tr -d '\r '
}

latest_txt_phone() {
  "$ADB" shell "ls -lt '$PHONE/sync/$1'/*.userdb.txt 2>/dev/null | head -1" | tr -d '\r'
}

cmd_pull() {
  local pid tmp n
  pid=$(phone_id)
  [[ -n "$pid" ]] || die "读不到手机 installation_id"
  mkdir -p "$DESK/sync/$pid"
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' RETURN
  "$ADB" pull "$PHONE/sync/$pid/." "$tmp/" >/dev/null 2>&1 || true
  n=0
  while IFS= read -r -d '' f; do
    cp -p "$f" "$DESK/sync/$pid/"
    n=$((n + 1))
  done < <(find "$tmp" -maxdepth 1 -name '*.userdb.txt' -print0)
  echo "已取回手机用户词库 $n 个文件 -> $DESK/sync/$pid"
}

cmd_deploy() {
  local did mark f i
  did=$(desk_id)
  f="$DESK/sync/$did/wanxiang.userdb.txt"
  mark=$(stat -c %Y "$f" 2>/dev/null || echo 0)
  echo "部署电脑端（导入手机词库）..."
  rime_deployer --build "$DESK" "$SHARED_DATA" || die "部署失败"
  fcitx5-remote -r || true

  # 部署只负责导入；导出 txt 由 fcitx5-rime 重载/重启触发，需要等待其刷新
  for i in $(seq 1 15); do
    sleep 2
    [ "$(stat -c %Y "$f" 2>/dev/null || echo 0)" -gt "$mark" ] && break
  done
  if [ "$(stat -c %Y "$f" 2>/dev/null || echo 0)" -le "$mark" ]; then
    echo "未检测到自动导出，重启 fcitx5 触发导出..."
    fcitx5 -r -d >/dev/null 2>&1 || true
    for i in $(seq 1 10); do
      sleep 2
      [ "$(stat -c %Y "$f" 2>/dev/null || echo 0)" -gt "$mark" ] && break
    done
  fi
  echo "电脑端已部署，用户词库导出时间：$(date -d @"$(stat -c %Y "$f")" '+%F %T')"
}

cmd_push() {
  need_adb
  local did n=0
  did=$(desk_id)
  "$ADB" shell "mkdir -p '$PHONE/sync/$did'"
  while IFS= read -r -d '' f; do
    "$ADB" push "$f" "$PHONE/sync/$did/" >/dev/null
    n=$((n + 1))
  done < <(find "$DESK/sync/$did" -maxdepth 1 -name '*.userdb.txt' -print0)
  echo "已推送电脑用户词库 $n 个文件 -> 手机 sync/$did"
  echo "请在手机上打开 fcitx5-android 的 Rime 设置，点一次「部署」以合并。"
}

case "${1:-status}" in
  status) cmd_status ;;
  pull)   cmd_pull; cmd_deploy ;;
  push)   cmd_push ;;
  all)    cmd_pull; cmd_deploy; cmd_push ;;
  *)      sed -n '2,16p' "$0" ;;
esac
