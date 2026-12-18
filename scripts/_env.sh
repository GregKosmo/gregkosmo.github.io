# Sourced by the other scripts: makes sure .venv-scan exists with what they need.
# vintage_scan.py needs Pillow 12.1+, which needs Python 3.10+.
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
venv="$root/.venv-scan"

if [ ! -x "$venv/bin/python" ]; then
    py=""
    for c in python3.14 python3.13 python3.12 python3.11 python3.10 python3; do
        if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
            py="$c"; break
        fi
    done
    [ -n "$py" ] || { echo "Need Python 3.10 or newer" >&2; exit 1; }
    "$py" -m venv "$venv"
fi
"$venv/bin/python" -c 'import PIL, numpy, markdown' 2>/dev/null \
    || "$venv/bin/pip" install -q pillow numpy markdown
