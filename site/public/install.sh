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

  local place="$HOME"
  if [ -e "$folder" ]; then place="$folder"; fi
  [ -w "$place" ] || stop "Tape Deck may not change $place. Nothing was changed."

  work="$(mktemp -d)"
  trap 'rm -rf "$work"' EXIT
  curl -fsSL --proto '=https' --retry 2 --connect-timeout 20 -o "$work/tape-deck.tar.gz" https://tapedeck.godofshinobi.dev/tape-deck.tar.gz \
    && tar -xzf "$work/tape-deck.tar.gz" -C "$work" 2>/dev/null \
    || stop "Could not download Tape Deck. Check your internet connection, then run this again. Nothing was changed."

  bash "$work/helper/install.sh" "$folder" < /dev/null

  # Last, so that a failed update leaves the extension and the helper matching. Over the old one, so that
  # nothing else someone keeps in that folder is lost.
  { mkdir -p "$folder" && cp -R "$work/extension/." "$folder"; } \
    || stop "The helper is ready, but the extension could not be copied to $folder. Check your free space, then run this again."
  if [ "$(uname -s)" = Darwin ]; then open -R "$folder" 2>/dev/null || true; else xdg-open "$HOME" >/dev/null 2>&1 || true; fi
}
main
