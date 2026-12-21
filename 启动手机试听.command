#!/usr/bin/env bash
# Local phone preview only. Never replace a service someone else started.
set -euo pipefail
cd "$(dirname "$0")"
export PATH="$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:$PATH"
export MOCK_MODE=true TASK_BACKEND=local NEXT_TELEMETRY_DISABLED=1
export LOCAL_MUSIC_ENGINE=sample
if [[ -f .data/ace/ready ]]; then
  export LOCAL_MUSIC_ENGINE=acestep
  export ACE_INSTRUMENTAL="${ACE_INSTRUMENTAL:-true}"
  if [[ -x .tools/ace/fast/bin/ace-synth && -x .tools/ace/fast/bin/ace-lm ]]; then
    export ACE_BIN_DIR="${ACE_BIN_DIR:-$PWD/.tools/ace/fast/bin}"
  fi
  if [[ -f .data/ace/paraformer/model.int8.onnx ]]; then export ACE_CHECK_ZH="${ACE_CHECK_ZH:-true}"; fi
  if [[ -x .tools/ace/hybrid/build/ace-synth && -f .data/ace/guide-ready ]]; then
    export ACE_GUIDE_SYNTH="${ACE_GUIDE_SYNTH:-$PWD/.tools/ace/hybrid/build/ace-synth}"
  fi
  export OMP_NUM_THREADS="${OMP_NUM_THREADS:-3}"
  for tool in ace-lm ace-synth; do
    [[ -x "${ACE_BIN_DIR:-.tools/ace/build}/$tool" ]] || { echo "本地音乐引擎缺少 $tool，请检查安装。"; exit 1; }
  done
fi
unset GEMINI_API_KEY GOOGLE_API_KEY
api_pid=""
web_pid=""
https_pid=""
ip="$(ipconfig getifaddr en0 2>/dev/null || true)"
if [[ -z "$ip" ]]; then
  iface="$(route -n get default 2>/dev/null | awk '/interface:/{print $2; exit}' || true)"
  ip="$(ipconfig getifaddr "${iface:-en0}" 2>/dev/null || true)"
fi
host=""
bind=0.0.0.0
if [[ -n "$ip" && -f ".data/lancert/registrations/${ip//./_}.json" ]]; then
  host="$(.venv/bin/python scripts/mobile_https.py --hostname-only "$ip")"
  bind=127.0.0.1
fi
cleanup_preview() {
  [[ -z "$https_pid" ]] || kill "$https_pid" 2>/dev/null || true
  [[ -z "$web_pid" ]] || kill "$web_pid" 2>/dev/null || true
  [[ -z "$api_pid" ]] || kill "$api_pid" 2>/dev/null || true
}
trap cleanup_preview EXIT
trap 'exit 0' INT TERM
demo_ready() {
  curl --noproxy '*' -fsS --max-time 4 "http://127.0.0.1:$1/api/v1/health" 2>/dev/null |
    grep -q '"mock_mode":true'
}
wait_for_demo() {
  for i in {1..35}; do
    if demo_ready "$1"; then return 0; fi
    sleep 1
  done
  echo "端口 $1 上的演示服务没有就绪，请检查上面的启动信息。"
  exit 1
}
if ! demo_ready 3001; then
  if lsof -nP -iTCP:3001 -sTCP:LISTEN >/dev/null; then
    echo "3001 已被其他服务占用，未改动正在运行的程序。"
    exit 1
  fi
  if ! demo_ready 8001; then
    if lsof -nP -iTCP:8001 -sTCP:LISTEN >/dev/null; then
      echo "8001 已被其他服务占用，请检查本地演示后端。"
      exit 1
    fi
    DATA_DIR="$PWD/.data" .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8001 --app-dir backend &
    api_pid=$!
    wait_for_demo 8001
  fi
  bundle=output/mobile/arranged/.next/standalone/server.js
  if [[ -f "$bundle" ]]; then
    PORT=3001 HOSTNAME="$bind" node "$bundle" &
  else
    API_INTERNAL_URL=http://127.0.0.1:8001 pnpm --dir frontend build
    PORT=3001 node frontend/node_modules/next/dist/bin/next start frontend --hostname "$bind" &
  fi
  web_pid=$!
  wait_for_demo 3001
fi
echo "本地试听已开启，音频引擎 ${LOCAL_MUSIC_ENGINE}，手机与 Mac 请使用同一个可信 Wi-Fi。"
if [[ -n "$host" ]]; then
  secure_ready() {
    curl --noproxy '*' --resolve "$host:3443:$ip" -fsS --max-time 4 "https://$host:3443/api/v1/health" 2>/dev/null |
      grep -q '"mock_mode":true'
  }
  if ! secure_ready; then
    options=(--trusted)
    if [[ -n "$web_pid" ]]; then options+=(--upgrade-http); fi
    .venv/bin/python scripts/mobile_https.py "$ip" "${options[@]}" &
    https_pid=$!
    for i in {1..12}; do
      if secure_ready; then break; fi
      sleep 1
    done
    secure_ready || { echo "手机 HTTPS 预览未能启动。"; exit 1; }
  fi
  echo "手机打开 https://$host:3443/"
else
  echo "此网络尚未配置 HTTPS，手机只能试听和导入音频。"
  if [[ -n "$ip" ]]; then echo "手机打开 http://$ip:3001/"; fi
fi
if [[ -n "$web_pid" ]]; then
  echo "请保持电脑唤醒和窗口开启，按 Ctrl+C 停止本次启动的服务。"
  wait "$web_pid"
elif [[ -n "$https_pid" ]]; then
  wait "$https_pid"
fi
