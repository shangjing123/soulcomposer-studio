#!/bin/zsh
set -eu
cd "$(dirname "$0")/.."
url=output/rehearsal/url
if [[ -s "$url" ]] && curl --max-time 3 --noproxy '*' --fail --silent --head "$(cat "$url")" >/dev/null; then
  open "$(cat "$url")?stage=5"
  exit
fi
ip=$(ipconfig getifaddr en0)
if [[ ! -e output/rehearsal/song.json ]]; then
  .venv/bin/python scripts/rehearsal.py --prepare output/playwright/vocal-studio/pair.json
fi
if [[ ! -e output/rehearsal/studio.js ]]; then
  export PATH="$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:$PATH"
  scripts/build-rehearsal.sh
fi
.venv/bin/python scripts/rehearsal.py --serve "$ip" &
server=$!
trap 'kill "$server" 2>/dev/null || true' EXIT
for i in {1..20}; do
  sleep .5
  if [[ -s "$url" ]] && curl --max-time 2 --noproxy '*' --fail --silent --head "$(cat "$url")" >/dev/null; then
    printf '\n手机和电脑请连同一个 Wi-Fi。录唱期间保留这个窗口。\n%s\n' "$(cat "$url")"
    open "$(cat "$url")?stage=5"
    break
  fi
  kill -0 "$server" 2>/dev/null || break
done
wait "$server"
