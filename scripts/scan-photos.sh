#!/usr/bin/env bash
# Run an article's original photos through vintage_scan.py.
#
#   scripts/scan-photos.sh <article-slug> [extra vintage_scan.py options]
#
# Reads   ../gregkosmo.github.io-photos/<slug>/   (originals, kept out of git)
# Writes  assets/articles/<slug>/                 (scanned .webp, committed)
#
# Photos that already have an up-to-date scan are skipped, so run it after
# dropping new originals into the folder. Extra options go to the script, e.g.
#   scripts/scan-photos.sh project-truck --preset hero
# Output is repeatable: the result is seeded from the file name.
set -euo pipefail

slug="${1:?usage: scripts/scan-photos.sh <article-slug> [vintage_scan.py options]}"
shift

root="$(cd "$(dirname "$0")/.." && pwd)"
src="$root/../gregkosmo.github.io-photos/$slug"
out="$root/assets/articles/$slug"
scan="$root/../vintage-scans/vintage_scan.py"
venv="$root/.venv-scan"

[ -d "$src" ] || { echo "No originals folder: $src" >&2; exit 1; }
[ -f "$scan" ] || { echo "Can't find $scan" >&2; exit 1; }

# vintage_scan.py needs Pillow 12.1+, which needs Python 3.10+
if [ ! -x "$venv/bin/python" ]; then
    py=""
    for c in python3.14 python3.13 python3.12 python3.11 python3.10 python3; do
        if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
            py="$c"; break
        fi
    done
    [ -n "$py" ] || { echo "Need Python 3.10 or newer" >&2; exit 1; }
    "$py" -m venv "$venv"
    "$venv/bin/pip" install -q pillow numpy
fi

mkdir -p "$out"
shopt -s nullglob nocaseglob
count=0
for f in "$src"/*.{jpg,jpeg,png,webp,avif,tif,tiff,bmp,heic}; do
    name="$(basename "$f")"
    dest="$out/${name%.*}.webp"
    if [ -e "$dest" ] && [ "$dest" -nt "$f" ]; then
        continue
    fi
    "$venv/bin/python" "$scan" "$f" -o "$out" --suffix "" "$@"
    count=$((count + 1))
done
echo "Scanned $count photo(s) -> assets/articles/$slug/"
