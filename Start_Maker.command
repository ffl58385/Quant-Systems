#!/bin/bash
set -eu
cd "$(dirname "$0")"
for py in python3.13 python3.12 python3.11 python3; do
  if command -v "$py" >/dev/null 2>&1 && "$py" -c 'import tomllib' >/dev/null 2>&1; then
    exec "$py" app.py "$@"
  fi
done
echo "For data feeds, install Python 3.11 or later from python.org. Opening the offline desk."
open "AXIOM_Maker_V48.html"
