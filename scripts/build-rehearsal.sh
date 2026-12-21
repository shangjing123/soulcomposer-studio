#!/bin/sh
set -eu
cd "$(dirname "$0")/../frontend"
./node_modules/.bin/esbuild src/rehearsal/studio.tsx --bundle --minify --target=safari15 --jsx=automatic --define:process.env.NODE_ENV='"production"' --outdir=../output/rehearsal
