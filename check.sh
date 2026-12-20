#!/usr/bin/env bash
# Run the test suite. Extra arguments are passed to pytest, e.g. ./check.sh -k 4255 -v
set -euo pipefail

cd "$(dirname "$0")"

python=""
for candidate in venv/Scripts/python.exe venv/bin/python python3 python; do
    if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c "import pytest, openpyxl, rich" >/dev/null 2>&1; then
        python="$candidate"
        break
    fi
done

if [ -z "$python" ]; then
    echo "No Python with pytest, openpyxl and rich found; install them with: pip install pytest openpyxl rich" >&2
    exit 1
fi

# Keep the tree clean: no __pycache__ or .pytest_cache.
export PYTHONDONTWRITEBYTECODE=1
exec "$python" -m pytest -p no:cacheprovider test "$@"
