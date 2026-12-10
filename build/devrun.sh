#!/usr/bin/env bash
# 开发期自查：起服务 + 截图（Windows / Git Bash）
# 用法: bash build/devrun.sh <port> <url_path> <out.png> [宽] [高]
set -u
PORT="${1:-8790}"
PATHQ="${2:-/}"
OUT="${3:-/tmp/shot.png}"
W="${4:-1500}"
H="${5:-940}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

PID=$(netstat -ano | grep LISTENING | grep ":$PORT " | awk '{print $5}' | head -1)
if [ -n "${PID:-}" ]; then taskkill //PID "$PID" //F > /dev/null 2>&1; sleep 1; fi

cd "$ROOT"
python -m app.main --server-only --port "$PORT" > /tmp/lexi_dev.log 2>&1 &
for i in 1 2 3 4 5 6 7 8 9 10; do
  sleep 0.6
  if curl -s -o /dev/null "http://127.0.0.1:$PORT/api/health"; then break; fi
done
bash "$ROOT/build/shot.sh" "http://127.0.0.1:$PORT$PATHQ" "$OUT" "$W" "$H"
