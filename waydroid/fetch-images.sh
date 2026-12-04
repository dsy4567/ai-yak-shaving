#!/usr/bin/env bash
# 下载 Waydroid 官方 OTA 镜像（SourceForge）到 ./images 并校验 sha256
# 用法: ./fetch-images.sh [gapps|vanilla]
# 需要代理时: https_proxy=http://127.0.0.1:7890 ./fetch-images.sh gapps
set -euo pipefail
cd "$(dirname "$0")"

VARIANT="${1:-gapps}"
case "${VARIANT,,}" in
  gapps)
    SYS_NAME="lineage-20.0-20260927-GAPPS-waydroid_x86_64-system.zip"
    SYS_SHA="1d79df0b17ab8f79d66fd3b5f94500cc02f1abe149cf8caa391380092ede6e2a"
    ;;
  vanilla)
    SYS_NAME="lineage-20.0-20260927-VANILLA-waydroid_x86_64-system.zip"
    SYS_SHA="053552725bf4ae25e2d3f7e6f1947203294aa9d73dc17fe1f3abe646e5d3bd8a"
    ;;
  *)
    echo "用法: $0 [gapps|vanilla]" >&2
    exit 1
    ;;
esac

VND_NAME="lineage-20.0-20261022-MAINLINE-waydroid_x86_64-vendor.zip"
VND_SHA="91663c337013145208b6c533d7e1fa2a915a9864ddc8fc56966f40cd759648ac"

SYS_URL="https://sourceforge.net/projects/waydroid/files/images/system/lineage/waydroid_x86_64/${SYS_NAME}/download"
VND_URL="https://sourceforge.net/projects/waydroid/files/images/vendor/waydroid_x86_64/${VND_NAME}/download"

mkdir -p images

dl() {
  local url="$1" out="images/$2"
  echo ">>> 下载 $2"
  if command -v aria2c >/dev/null 2>&1; then
    aria2c -x 16 -s 16 -c -k 1M --console-log-level=warn --summary-interval=10 \
      -d images -o "$2" "$url"
  else
    curl -L --retry 5 --retry-delay 3 -C - -o "$out" "$url"
  fi
}

verify() {
  local name="$1" sha="$2"
  echo ">>> 校验 $name"
  echo "$sha  images/$name" | sha256sum -c - || {
    echo "校验失败：images/$name（下载不完整或被篡改），重跑本脚本会断点续传" >&2
    exit 1
  }
}

dl "$SYS_URL" "$SYS_NAME"
verify "$SYS_NAME" "$SYS_SHA"
dl "$VND_URL" "$VND_NAME"
verify "$VND_NAME" "$VND_SHA"

cat <<EOF

下载完成。接下来手工放置镜像（需要 root）：
  sudo mkdir -p /etc/waydroid-extra/images
  sudo unzip -o images/$SYS_NAME -d /etc/waydroid-extra/images
  sudo unzip -o images/$VND_NAME -d /etc/waydroid-extra/images
  ls -lh /etc/waydroid-extra/images

保留 images/ 里的 zip，以后重装/换镜像不用再下。
EOF
