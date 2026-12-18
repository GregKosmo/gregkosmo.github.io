#!/usr/bin/env bash
# Run an article's original photos through vintage_scan.py.
#
#   scripts/scan-photos.sh <article-slug> [extra vintage_scan.py options]
#
# Reads   ../gregkosmo.github.io-photos/<slug>/   (originals, kept out of git;
#         set PHOTO_SRC to read somewhere else)
# Writes  assets/articles/<slug>/                 (scanned .webp, committed)
#
# Each photo gets two scans, because the halftone dots shimmer if the browser
# shrinks a big scan: <name>.webp (1600px, for big screens) and
# <name>-800.webp (800px, for phones). Use both in a srcset.
#
# Photos that already have an up-to-date scan are skipped, so run it after
# dropping new originals into the folder (FORCE=1 rescans everything). Extra options go to the script, e.g.
#   scripts/scan-photos.sh project-truck --dots 0.3
# Output is repeatable: the result is seeded from the file name.
set -euo pipefail

slug="${1:?usage: scripts/scan-photos.sh <article-slug> [vintage_scan.py options]}"
shift

source "$(dirname "$0")/_env.sh"   # sets $root and $venv, creates the venv
# Originals: $PHOTO_SRC if set (the GitHub Action uses inbox/<slug>),
# otherwise the folder next to the site.
src="${PHOTO_SRC:-$root/../gregkosmo.github.io-photos/$slug}"
out="$root/assets/articles/$slug"
scan="$root/scripts/vintage_scan.py"

[ -d "$src" ] || { echo "No originals folder: $src" >&2; exit 1; }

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
        if [ -z "${FORCE:-}" ] && [ -e "$dest" ] && [ "$dest" -nt "$f" ]; then
            continue
        fi
        # $opts is split on purpose; it comes after "$@" so it wins
        # shellcheck disable=SC2086
        "$venv/bin/python" "$scan" "$f" -o "$out" --suffix "$suffix" "$@" $opts
        count=$((count + 1))
    done
done
echo "Scanned $count image(s) -> assets/articles/$slug/"
