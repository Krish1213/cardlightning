#!/usr/bin/env bash
# 开发期自查：用无头 Edge 截图指定 URL（Windows）
# 用法: bash build/shot.sh <url> <outfile> [宽] [高]
set -u
URL="${1:?url}"
OUT="${2:?out}"
W="${3:-1500}"
H="${4:-940}"
EDGE="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
case "$OUT" in /*|[A-Za-z]:*) ;; *) OUT="$PWD/$OUT" ;; esac
rm -f "$OUT"
for i in 1 2 3 4; do
  P="/tmp/ep_shot_${RANDOM}_$i"
  rm -rf "$P"
  timeout -s KILL 90 "$EDGE" --headless=new --no-sandbox --disable-gpu \
    --hide-scrollbars --force-prefers-reduced-motion --force-device-scale-factor=1 \
    --window-size="${W},${H}" --screenshot="$OUT" \
    --virtual-time-budget=15000 --no-first-run --user-data-dir="$P" "$URL" \
    > /tmp/shot_last.log 2>&1
  if [ -s "$OUT" ]; then echo "shot ok: $OUT"; exit 0; fi
  echo "retry $i"
done
echo "shot failed"; tail -5 /tmp/shot_last.log; exit 1
