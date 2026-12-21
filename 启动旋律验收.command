#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export PATH="$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:$PWD/.tools/node_modules/.bin:$PATH"
export MOCK_MODE=true TASK_BACKEND=local LOCAL_MUSIC_ENGINE=sample MELODY_REVIEW_ONLY=true NEXT_TELEMETRY_DISABLED=1
export DATA_DIR="$PWD/.data/melody-review"
unset GEMINI_API_KEY GOOGLE_API_KEY
backend="" web="" proxy=""
finish() {
  for pid in "$proxy" "$web" "$backend"; do
    if [[ -n "$pid" ]]; then kill "$pid" 2>/dev/null || true; fi
  done
}
trap finish EXIT
trap 'exit 0' INT TERM
healthy() {
  curl --noproxy '*' -fsS --max-time 4 "$@" 2>/dev/null | grep -q '"melody_review_only":true'
}
wait_until_ready() {
  for i in {1..40}; do
    if healthy "$@"; then return 0; fi
    sleep 1
  done
  echo "旋律分析服务没有就绪，请检查端口或证书。"
  exit 1
}
local_url=http://127.0.0.1:13120
if ! healthy "$local_url/api/v1/health"; then
  for port in 13120 18120; do
    if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null; then echo "端口 $port 已被占用。"; exit 1; fi
  done
  if [[ ! -f output/mobile/melody-check/server.js ]]; then bash scripts/build-melody-check.sh; fi
  .venv/bin/python scripts/songwriter_session.py "$@" &
  backend=$!
  wait_until_ready http://127.0.0.1:18120/api/v1/health
  PORT=13120 HOSTNAME=127.0.0.1 node output/mobile/melody-check/server.js &
  web=$!
  wait_until_ready "$local_url/api/v1/health"
fi
ticket=""
if [[ "${1:-}" == "--gemini" && -f "$DATA_DIR/session-link" ]]; then
  if [[ -t 1 ]]; then ticket="$(cat "$DATA_DIR/session-link")"; fi
  if [[ -z "$backend" ]]; then
    pid="$(lsof -nP -t -iTCP:18120 -sTCP:LISTEN | head -1)"
    if [[ "$(ps -p "$pid" -o command=)" == *"scripts/songwriter_session.py"* ]]; then kill -USR1 "$pid"; fi
  fi
fi
echo "电脑预览 $local_url/melody$ticket"
ip="$(ipconfig getifaddr en0 2>/dev/null || true)"
if [[ -n "$ip" && -f ".data/lancert/registrations/${ip//./_}.json" ]] && host="$(.venv/bin/python scripts/mobile_https.py "$ip" --hostname-only)"; then
  check=(--resolve "$host:3444:$ip" "https://$host:3444/api/v1/health")
  if ! healthy "${check[@]}"; then
    .venv/bin/python scripts/mobile_https.py "$ip" --trusted --melody &
    proxy=$!
    wait_until_ready "${check[@]}"
  fi
  echo "同一 Wi-Fi 手机验收 https://$host:3444/melody$ticket"
else
  echo "当前 Wi-Fi 没有可复用的证书，仅限电脑预览。"
fi
if [[ -n "$web" || -n "$proxy" ]]; then
  echo "保持电脑唤醒，按 Ctrl+C 结束本次服务。"
  wait "${web:-$proxy}"
fi
