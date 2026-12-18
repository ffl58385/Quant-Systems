#!/bin/bash
# Local macOS launcher. Uses a project-only environment and listens on loopback.
set -eu
cd "$(dirname "$0")"
python_bin=""
for candidate in python3.12 python3.11 python3.13 python3; do
    if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; sys.exit(not ((3,11) <= sys.version_info[:2] <= (3,13)))' >/dev/null 2>&1; then
        python_bin="$candidate"
        break
    fi
done
if [ -z "$python_bin" ]; then
    printf '%s\n' 'For the full lab, install Python 3.12 from python.org and reopen this file.' 'For the offline sample, open AXIOM_V47_Sample.html.'
    exit 1
fi
if [ ! -x .venv47/bin/python ]; then
    "$python_bin" -m venv .venv47
fi
if ! cmp -s requirements.txt .venv47/axiom-installed.txt; then
    printf '%s\n' 'Installing AXIOM libraries locally for this folder. The first launch needs internet.'
    .venv47/bin/python -m pip install --disable-pip-version-check -r requirements.txt
    cp requirements.txt .venv47/axiom-installed.txt
fi
.venv47/bin/python local_setup.py
exec .venv47/bin/python -m streamlit run app.py --server.address=127.0.0.1 --server.headless=false
