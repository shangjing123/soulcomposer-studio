#!/bin/bash
set -eu
cd "$(dirname "$0")"
exec .venv/bin/python scripts/chorus_review.py "$(ipconfig getifaddr en0)"
