#!/usr/bin/env bash
set -euo pipefail
project_root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$project_root"
standalone_node="$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin"
if [[ -x "$standalone_node/node" ]]; then export PATH="$standalone_node:$PATH"; fi
if [[ -d "$project_root/.tools/node_modules/.bin" ]]; then export PATH="$project_root/.tools/node_modules/.bin:$PATH"; fi
if ! command -v npx >/dev/null; then echo '需要 Node.js 与 npm / npx。' >&2; exit 1; fi
exec npx --yes --package @playwright/cli@0.1.25 playwright-cli "$@"
