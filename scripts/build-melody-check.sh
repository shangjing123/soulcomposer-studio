#!/usr/bin/env bash
# Separate Next build so the normal workstation and its configured engine are untouched.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:$PWD/.tools/node_modules/.bin:$PATH"
export MELODY_REVIEW_ONLY=true NEXT_TELEMETRY_DISABLED=1 API_INTERNAL_URL=http://127.0.0.1:18120
target=melody-check
if [[ "${1:-}" == "--studio" ]]; then
  target=phone-studio
  export API_INTERNAL_URL=http://127.0.0.1:18126
elif [[ "${1:-}" == "--guest" ]]; then
  target=guest-studio
fi
if [[ "${2:-}" == "--stage" ]]; then target=phone-study-build; fi
mkdir -p output/mobile
work="$(mktemp -d "$PWD/output/mobile/melody-build-XXXXXX")"
trap 'rm -rf "$work"' EXIT
cp -R frontend/{next.config.mjs,next-env.d.ts,package.json,pnpm-lock.yaml,pnpm-workspace.yaml,postcss.config.mjs,public,scripts,src,tailwind.config.ts,tsconfig.json,node_modules} "$work/"
(cd "$work" && node scripts/prepare-audio.cjs && node node_modules/next/dist/bin/next build)
cp -R "$work/public" "$work/.next/standalone/"
cp -R "$work/.next/static" "$work/.next/standalone/.next/"
if [[ -e "output/mobile/$target" ]]; then
  mv "output/mobile/$target" "$work/previous"
fi
mv "$work/.next/standalone" "output/mobile/$target"
