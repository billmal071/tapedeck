#!/usr/bin/env bash
# Installs or updates Tape Deck: curl -fsSL https://tapedeck.godofshinobi.dev/install.sh | bash
# The code is at https://github.com/billmal071/x-video-saver
set -euo pipefail

stop() { echo "$1" >&2; exit 1; }

# In a function, so that a script cut off while downloading does nothing.
main() {
  local folder="$HOME/Tape Deck for Chrome"
  if [ -e "$folder" ] && ! grep -q '"Tape Deck"' "$folder/manifest.json" 2>/dev/null; then
    stop "Your home folder already has something else called Tape Deck for Chrome. Rename it, then run this again. Nothing was changed."
  fi

  work="$(mktemp -d)"
  trap 'rm -rf "$work"' EXIT
  curl -fsSL --proto '=https' --retry 2 --connect-timeout 20 -o "$work/tape-deck.tar.gz" https://tapedeck.godofshinobi.dev/tape-deck.tar.gz \
    && tar -xzf "$work/tape-deck.tar.gz" -C "$work" 2>/dev/null \
    || stop "Could not download Tape Deck. Check your internet connection, then run this again. Nothing was changed."

  bash "$work/helper/install.sh" "$folder" < /dev/null

  # Last, so that a failed update leaves the extension and the helper matching.
  if [ -e "$folder" ]; then mv "$folder" "$work/old"; fi
  mv "$work/extension" "$folder"
  if [ "$(uname -s)" = Darwin ]; then open -R "$folder"; else xdg-open "$HOME" >/dev/null 2>&1 || true; fi
}
main
