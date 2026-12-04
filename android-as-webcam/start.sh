#!/usr/bin/env bash
# 一键：安卓手机摄像头 → /dev/videoN（虚拟摄像头），手机麦克风 → 虚拟输入源
#
# 用法：
#   ./start.sh                     # 默认 1080p30 前置，含麦克风
#   CAM_FACING=back ./start.sh     # 用后置
#   CAM_SIZE=1280x720 CAM_FPS=60 ./start.sh
#   WITH_AUDIO=0 ./start.sh        # 只要画面
#   DEVICE=<序列号> ./start.sh     # 多台设备时指定
# 结束后 Ctrl+C，会清理 scrcpy 和临时音频模块。
set -euo pipefail

VIDEO_NR=${VIDEO_NR:-10}
CAM_SIZE=${CAM_SIZE:-1920x1080}
CAM_FPS=${CAM_FPS:-30}
CAM_FACING=${CAM_FACING:-front}   # front | back | external | none
WITH_AUDIO=${WITH_AUDIO:-1}
DEVICE=${DEVICE:-}
LABEL=${LABEL:-PhoneCam}
NULL_SINK=${NULL_SINK:-phone_aout}
MIC_SRC=${MIC_SRC:-PhoneMic}
MODPROBE_OPTS="exclusive_caps=1 max_buffers=2 video_nr=${VIDEO_NR} card_label=${LABEL}"

log()  { printf '\033[32m[+]\033[0m %s\n' "$*"; }
warn() { printf '\033[33m[!]\033[0m %s\n' "$*"; }
die()  { printf '\033[31m[x]\033[0m %s\n' "$*" >&2; exit 1; }

PID=""; NULL_MOD=""; REMAP_MOD=""
cleanup() {
  trap - EXIT INT TERM
  if [[ -n $PID ]]; then kill "$PID" 2>/dev/null || true; wait "$PID" 2>/dev/null || true; fi
  [[ -n $REMAP_MOD ]] && pactl unload-module "$REMAP_MOD" 2>/dev/null || true
  [[ -n $NULL_MOD ]] && pactl unload-module "$NULL_MOD" 2>/dev/null || true
  log "已退出"
}
trap cleanup EXIT INT TERM

for c in adb scrcpy pactl; do command -v "$c" >/dev/null || die "缺少 $c"; done

# ---- 选设备 ----
adb start-server >/dev/null
if [[ -z $DEVICE ]]; then
  mapfile -t ONLINE < <(adb devices | awk 'NR>1 && $2=="device"{print $1}')
  ((${#ONLINE[@]})) || die "没有在线设备，检查 USB 调试授权（手机弹窗要点允许）"
  if ((${#ONLINE[@]} > 1)); then
    printf '在线设备：\n'; printf '  %s\n' "${ONLINE[@]}"
    die "用 DEVICE=<序列号> 指定其中一台"
  fi
  DEVICE=${ONLINE[0]}
fi
MODEL=$(adb -s "$DEVICE" shell getprop ro.product.model 2>/dev/null | tr -d '\r')
VER=$(adb -s "$DEVICE" shell getprop ro.build.version.release 2>/dev/null | tr -d '\r')
log "设备: $MODEL (Android $VER)  $DEVICE"

# ---- 虚拟摄像头 ----
if [[ ! -e /dev/video$VIDEO_NR ]]; then
  modinfo v4l2loopback >/dev/null 2>&1 \
    || die "v4l2loopback 未就绪：sudo apt install v4l2loopback-dkms \"linux-headers-\$(uname -r)\" && sudo dkms autoinstall"
  log "加载 v4l2loopback ..."
  sudo modprobe -r v4l2loopback 2>/dev/null || true
  sudo modprobe v4l2loopback $MODPROBE_OPTS
fi
[[ -e /dev/video$VIDEO_NR ]] || die "/dev/video$VIDEO_NR 未创建"

# ---- 虚拟麦克风 ----
if [[ $WITH_AUDIO == 1 ]]; then
  if ! pactl list short modules | grep -q "sink_name=${NULL_SINK}"; then
    NULL_MOD=$(pactl load-module module-null-sink sink_name="$NULL_SINK" \
                 sink_properties=device.description=PhoneAudio)
  fi
  if ! pactl list short sources | awk '{print $2}' | grep -qx "$MIC_SRC"; then
    REMAP_MOD=$(pactl load-module module-remap-source master="$NULL_SINK.monitor" \
                  source_name="$MIC_SRC" source_properties=device.description="$MIC_SRC")
  fi
fi

# ---- 启动 scrcpy ----
ARGS=(-s "$DEVICE" --video-source=camera
      --camera-size="$CAM_SIZE" --camera-fps="$CAM_FPS"
      --v4l2-sink="/dev/video$VIDEO_NR" --no-video-playback)
[[ $CAM_FACING != none ]] && ARGS+=(--camera-facing="$CAM_FACING")
[[ $WITH_AUDIO == 1 ]] && ARGS+=(--audio-source=mic)

log "推流: ${CAM_SIZE}@${CAM_FPS} ${CAM_FACING} → /dev/video${VIDEO_NR} (${LABEL})"
scrcpy "${ARGS[@]}" &
PID=$!

# 显式把 scrcpy 的音频流移到 null sink：改默认输出并不可靠，
# PipeWire/stream-restore 可能仍把流放回原设备。
if [[ $WITH_AUDIO == 1 ]]; then
  SID=""
  for _ in $(seq 1 50); do
    SID=$(pactl list sink-inputs 2>/dev/null | awk '
      /^Sink Input #[0-9]+/ { id=$3; sub(/^#/, "", id) }
      /application\.name = "scrcpy"/ { print id; exit }')
    [[ -n $SID ]] && break
    sleep 0.2
  done
  if [[ -n $SID ]] && pactl move-sink-input "$SID" "$NULL_SINK" 2>/dev/null; then
    log "手机麦克风已接入 ${MIC_SRC}"
  else
    warn "未能找到 scrcpy 音频流，麦克风可能没有声音"
  fi
fi

log "就绪：会议软件里摄像头选 ${LABEL}，麦克风选 ${MIC_SRC}；Ctrl+C 结束"
wait "$PID" || true
