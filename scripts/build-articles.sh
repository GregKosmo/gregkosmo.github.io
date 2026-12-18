#!/usr/bin/env bash
# Build the HTML pages from articles/*.md.
#   scripts/build-articles.sh              # all articles
#   scripts/build-articles.sh project-truck
set -euo pipefail
source "$(dirname "$0")/_env.sh"
exec "$venv/bin/python" "$root/scripts/build_articles.py" "$@"
