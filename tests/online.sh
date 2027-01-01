#!/usr/bin/env bash
# Waits until this computer gets version $1 of the website or a newer one, and no part of an older one from a cache.
# Then prints the version it gets. Any version will do when $1 is empty.
set -euo pipefail

site=https://tapedeck.godofshinobi.dev
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

get() { curl -fsSL --connect-timeout 20 "$site/$1"; }

complete() {
  online="$(get commit.txt)" && [[ "$online" =~ ^[0-9a-f]{40}$ ]] || return 1
  git fetch -q origin main && git merge-base --is-ancestor "${1:-$online}" "$online" || return 1
  rm -rf "$work/ours" "$work/theirs" && mkdir -p "$work/ours" "$work/theirs/site/public" || return 1
  git -c core.autocrlf=false archive "$online" extension helper site/public/install.sh site/public/install.ps1 | tar -xf - -C "$work/ours" || return 1
  get tape-deck.tar.gz | tar -xzf - -C "$work/theirs" || return 1
  get install.sh > "$work/theirs/site/public/install.sh" && get install.ps1 > "$work/theirs/site/public/install.ps1" || return 1
  diff -rq "$work/ours" "$work/theirs" >&2
}

for _ in $(seq 60); do
  if complete "${1:-}"; then echo "$online"; exit; fi
  sleep 15
done
echo "The website does not have this version, or not all of it." >&2
exit 1
