#!/bin/bash
set -eu
cd "$(dirname "$0")"
exec .venv/bin/python scripts/gemini_setup.py --start
