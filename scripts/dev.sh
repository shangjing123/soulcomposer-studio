#!/usr/bin/env bash
set -euo pipefail
project_root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$project_root"
python_bin="${SOULCOMPOSER_PYTHON:-$project_root/.venv/bin/python}"
if [[ ! -x "$python_bin" ]]; then
  echo "请先创建 .venv 并安装 backend/requirements.txt。详见 README.md。" >&2
  exit 1
fi
if ! command -v pnpm >/dev/null 2>&1; then
  echo "请安装 Node.js 20.9+ 和 pnpm，然后执行 pnpm --dir frontend install。" >&2
  exit 1
fi
# Let Settings apply shell > .env > built-in defaults consistently.
export NEXT_TELEMETRY_DISABLED=1
# A hardened app-embedded Node cannot load third-party native SWC modules.
# Prefer the existing standalone runtime only in that specific host environment.
current_node="$(command -v node || true)"
bundled_node_dir="$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin"
if [[ "$current_node" == /Applications/*.app/* && -x "$bundled_node_dir/node" ]]; then
  export PATH="$bundled_node_dir:$PATH"
fi
backend_pid=""
frontend_pid=""
cleanup() {
  [[ -z "$frontend_pid" ]] || kill "$frontend_pid" 2>/dev/null || true
  [[ -z "$backend_pid" ]] || kill "$backend_pid" 2>/dev/null || true
}
trap cleanup EXIT INT TERM
export API_INTERNAL_URL=http://127.0.0.1:8000
"$python_bin" -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 &
backend_pid=$!
env -u GEMINI_API_KEY -u GOOGLE_API_KEY -u KILO_API_KEY pnpm --dir frontend dev --port 3000 &
frontend_pid=$!
echo "声律工坊：http://localhost:3000；接口：http://localhost:8000/docs"
echo "首次试听：另开终端运行 .venv/bin/python scripts/demo.py"
while kill -0 "$backend_pid" 2>/dev/null && kill -0 "$frontend_pid" 2>/dev/null; do sleep 1; done
exit 1
