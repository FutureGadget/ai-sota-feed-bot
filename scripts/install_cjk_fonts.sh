#!/usr/bin/env bash
# Share cards draw Chinese text with Noto Sans CJK from apt (pipeline/og_cards.py).
# Without it a Chinese card keeps its committed image, so a broken package
# source must not stop a feed run or a deploy. `apt-get update` exits 0 when it
# reads no Ubuntu archive, and the install then cannot locate the packages
# (one feed run on 2026-12-09; a deploy on the same runner image passed).
set -uo pipefail

for attempt in 1 2 3; do
  if sudo apt-get update && sudo apt-get install -y fonts-nanum fonts-noto-cjk; then
    echo "cjk_fonts_installed=true attempt=$attempt"
    exit 0
  fi
  sleep $((attempt * 20))
done

echo "::warning title=CJK fonts not installed::apt could not install fonts-noto-cjk. Chinese share cards keep their committed image in this run."
echo "cjk_fonts_installed=false"
