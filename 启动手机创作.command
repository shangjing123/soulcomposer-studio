#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export PATH="$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:$PWD/.tools/node_modules/.bin:$PATH"
export NEXT_TELEMETRY_DISABLED=1
address="$(ipconfig getifaddr en0)"
host="$(.venv/bin/python scripts/mobile_https.py "$address" --hostname-only)"
show_link(){
  if [[ -t 1 ]]; then echo "https://$host:3446/melody#arrange=$(cat .data/phone-studio/pass)"; fi
}
if curl --noproxy '*' -fsS --resolve "$host:3446:$address" --max-time 3 "https://$host:3446/api/v1/health" >/dev/null 2>&1; then
  show_link
  exit 0
fi
for port in 13126 18126 3446; do
  if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null; then echo "端口 $port 正在使用"; exit 1; fi
done
if [[ ! -f output/mobile/phone-studio/server.js ]];then bash scripts/build-melody-check.sh --studio; fi
PORT=13126 HOSTNAME=127.0.0.1 node output/mobile/phone-studio/server.js &
web=$!
.venv/bin/python scripts/phone_session.py "$address" &
api=$!
trap 'kill "$web" "$api" 2>/dev/null || true' EXIT
trap 'exit 0' INT TERM
for _ in {1..50};do
  if curl --noproxy '*' --max-time 2 -fsS http://127.0.0.1:13126/api/v1/health >/dev/null 2>&1; then
    show_link
    wait "$api"
    exit 0
  fi
  sleep 1
done
echo '连接超时，请检查本机网络'
exit 1
