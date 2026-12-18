#!/usr/bin/env bash
# Run an article's original photos through vintage_scan.py.
#
#   scripts/scan-photos.sh <article-slug> [extra vintage_scan.py options]
#
# Reads   ../gregkosmo.github.io-photos/<slug>/   (originals, kept out of git)
# Writes  assets/articles/<slug>/                 (scanned .webp, committed)
#
# Each photo gets two scans, because the halftone dots shimmer if the browser
# shrinks a big scan: <name>.webp (1600px, for big screens) and
# <name>-800.webp (800px, for phones). Use both in a srcset.
#
# Photos that already have an up-to-date scan are skipped, so run it after
# dropping new originals into the folder. Extra options go to the script, e.g.
#   scripts/scan-photos.sh project-truck --dots 0.3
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
    base="${name%.*}"
    # variant: output suffix, then the options that make it
    for variant in "|--preset web" "-800|--width 800 --cell 2.8"; do
        suffix="${variant%%|*}"
        opts="${variant#*|}"
        dest="$out/$base$suffix.webp"
        if [ -e "$dest" ] && [ "$dest" -nt "$f" ]; then
            continue
        fi
        # $opts is split on purpose; it comes after "$@" so it wins
        # shellcheck disable=SC2086
        "$venv/bin/python" "$scan" "$f" -o "$out" --suffix "$suffix" "$@" $opts
        count=$((count + 1))
    done
done
echo "Scanned $count image(s) -> assets/articles/$slug/"
