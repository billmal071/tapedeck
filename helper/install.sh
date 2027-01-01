#!/usr/bin/env bash
# Sets up Tape Deck's helper. Everything it needs goes in its own folder, and Chrome is told where that is.
# Run it again to update: a new copy is made beside the old one, and Chrome moves to it once it works.
set -euo pipefail
unset CDPATH  # it makes cd print
here="$(cd "$(dirname "$0")" && pwd)"
folder="${1:-$(cd "$here/../extension" && pwd)}"  # where the person will find the extension

# A Python that runs from any folder: https://github.com/astral-sh/python-build-standalone
python_version=3.13.18+20261215
case "$(uname -s)-$(uname -m)" in
  Darwin-arm64) build=aarch64-apple-darwin; sum=d48c41b0e03bb060c3a87e18b00e4b1947671fb0286fa6c9066e1637f40c82c8 ;;
  Darwin-x86_64) build=x86_64-apple-darwin; sum=f42a1c210e73a27dcbecb5bafc0ef6733b5d9f2606c73fc714ecef3e3428cfc0 ;;
  Linux-aarch64) build=aarch64-unknown-linux-gnu; sum=6ba18019c976442543df14609e3c8d32943a85dff417900cea3fc9290a61748d ;;
  Linux-x86_64) build=x86_64-unknown-linux-gnu; sum=ff74eb4cbfedf13968cb04545b4626bbcd1c05bf976f7dbaa625cb5143ef44b7 ;;
  *) echo "This installer is for Mac and Linux, on a 64-bit computer. On Windows, run helper\\install.ps1 in PowerShell." >&2; exit 1 ;;
esac
downloads="$HOME/Downloads"
size="60 MB"
case "$(uname -s)" in
  Darwin)
    app="$HOME/Library/Application Support/Tape Deck"
    old_app="$HOME/Library/Application Support/X Video Saver"
    chrome="$HOME/Library/Application Support/Google/Chrome" ;;
  *)
    app="$HOME/.local/share/tape-deck"
    old_app="$HOME/.local/share/x-video-saver"
    chrome="${XDG_CONFIG_HOME:-$HOME/.config}/google-chrome"
    chromium="${XDG_CONFIG_HOME:-$HOME/.config}/chromium"
    size="120 MB"
    # As downloads_folder in xvs_host.py: the home folder itself means there is no better answer.
    case "$(xdg-user-dir DOWNLOAD 2>/dev/null || true)" in
      "$HOME" | "$HOME/") ;;
      /*) downloads="$(xdg-user-dir DOWNLOAD)" ;;
    esac ;;
esac
old_videos="$HOME/Downloads/X Videos"
videos="$downloads/Tape Deck"

stop() { echo "$1" >&2; exit 1; }
no_download="Could not get what Tape Deck needs. Check your internet connection and free space, then run this again. Nothing was changed."

if [ -e "$videos" ] && [ ! -d "$videos" ]; then
  stop "Downloads/Tape Deck is a file, so videos cannot be saved there. Rename it, then run this again. Nothing was changed."
fi
# Moving the videos folder would break downloads the old helper still has running.
commands() {  # everything that is running, with accents in folder names as they are
  if [ "$(uname -s)" = Darwin ]; then env -u LC_ALL LC_CTYPE=UTF-8 ps -axwwo args=
  elif command -v ps >/dev/null; then LC_ALL=C.UTF-8 ps -axwwo args=
  else cat /proc/[0-9]*/cmdline 2>/dev/null | LC_ALL=C tr '\0' ' '; fi
}
old_tab_open() { case "$(commands)" in *"$old_app/xvs_host.py"*) ;; *) return 1 ;; esac; }
if old_tab_open; then
  stop "Let any downloads finish, close the X Video Saver tab in Chrome, then run this again. Nothing was changed."
fi

if command -v curl >/dev/null; then fetch() { curl -fL --progress-bar --proto '=https' --retry 2 --connect-timeout 20 -o "$2" "$1"; }
elif command -v wget >/dev/null; then fetch() { wget -nv --tries=3 --connect-timeout=20 -O "$2" "$1"; }  # all that a new Ubuntu has
else stop "Tape Deck needs curl to download the rest. Install it (on Ubuntu: sudo apt install curl), then run this again. Nothing was changed."; fi

matches() {  # is file $2 the one with checksum $1?
  if command -v shasum >/dev/null; then echo "$1  $2" | shasum -a 256 -c - >/dev/null 2>&1
  else echo "$1  $2" | sha256sum -c - >/dev/null 2>&1; fi
}

current="$(sed -n 's/^# runtime: //p' "$app/run.sh" 2>/dev/null | head -1)" || true
mkdir -p "$app"
runtime="$(mktemp -d "$app/runtime-$python_version.XXXXXX")"
python="$runtime/python/bin/python3"
switched() { grep -qxF "# runtime: ${runtime##*/}" "$app/run.sh" 2>/dev/null; }  # does Chrome use the new copy?
discard() {
  switched || rm -rf "$runtime"
  rmdir "$app" 2>/dev/null || true
}
stopped() {
  if switched; then echo "Stopped. Run this again to finish." >&2; else echo "Stopped. Nothing was changed." >&2; fi
  exit 130
}
trap discard EXIT
trap stopped INT HUP TERM

download_python() {
  echo "Downloading what Tape Deck needs (about $size)."
  fetch "https://github.com/astral-sh/python-build-standalone/releases/download/${python_version#*+}/cpython-${python_version/+/%2B}-$build-install_only_stripped.tar.gz" \
    "$runtime/python.tar.gz" || stop "$no_download"
  matches "$sum" "$runtime/python.tar.gz" || stop "The download was not the file it should be, so it was not used. Run this again."
  tar -xzf "$runtime/python.tar.gz" -C "$runtime" || stop "$no_download"
  rm "$runtime/python.tar.gz"
}

pip_install() {
  PIP_CONFIG_FILE=/dev/null "$python" -I -m pip install --isolated --quiet --disable-pip-version-check --no-input --no-cache-dir --retries 2 --only-binary :all: "$@"
}

add_tools() {  # the latest yt-dlp and ffmpeg. If they do not work, $problem says why.
  echo "Getting the latest yt-dlp and ffmpeg. This can take a minute or two."
  problem="$no_download"
  # Without internet pip keeps the version it has and calls that a success, so yt-dlp is always fetched again.
  pip_install --force-reinstall --no-deps yt-dlp && pip_install --upgrade 'yt-dlp[default,curl-cffi]' imageio-ffmpeg || return 1
  problem="yt-dlp or ffmpeg does not run on this computer. Nothing was changed."
  local ffmpeg
  ffmpeg="$(env -u IMAGEIO_FFMPEG_EXE "$python" -I -c 'import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())' 2>/dev/null)" || return 1
  mkdir -p "$runtime/bin" && ln -sf "$ffmpeg" "$runtime/bin/ffmpeg" \
    && printf '#!/bin/bash\nexec %q -I -m yt_dlp "$@"\n' "$python" > "$runtime/bin/yt-dlp" && chmod +x "$runtime/bin/yt-dlp" \
    && "$runtime/bin/yt-dlp" --version >/dev/null && "$runtime/bin/ffmpeg" -version >/dev/null && "$python" -I -c 'import pyexpat'
}

reuse() {  # the Python of the copy in use, if it still works
  [[ "$current" == "runtime-$python_version."* && "$current" != */* ]] && "$app/$current/python/bin/python3" -I -m pip --version >/dev/null 2>&1 \
    && cp -R "$app/$current/python" "$runtime/python" && add_tools
}
if ! reuse; then
  rm -rf "$runtime/python" "$runtime/bin"
  download_python
  add_tools || stop "$problem"
fi

# macOS can stop Chrome running scripts kept in Documents or Desktop, so run a copy.
cp "$here/xvs_host.py" "$runtime/xvs_host.py"
printf '#!/bin/bash\n# runtime: %s\nexport PATH=%q TAPE_DECK=%q\nexec %q -I %q\n' \
  "${runtime##*/}" "$runtime/bin:/usr/bin:/bin" "$app" "$python" "$runtime/xvs_host.py" > "$runtime/run.sh"
chmod +x "$runtime/run.sh"

registration=dev.godofshinobi.xvs.json
mkdir -p "$chrome/NativeMessagingHosts"
"$python" -I - "$here" "$runtime/$registration" "$app/run.sh" <<'PY'
import base64, hashlib, json, sys
here, target, run = sys.argv[1:]
with open(here + '/../extension/manifest.json') as f:
    key = base64.b64decode(json.load(f)['key'])
ext_id = ''.join(chr(ord('a') + int(c, 16)) for c in hashlib.sha256(key).hexdigest()[:32])
with open(target, 'w') as f:
    json.dump({'name': 'dev.godofshinobi.xvs', 'description': 'Tape Deck helper', 'path': run,
               'type': 'stdio', 'allowed_origins': [f'chrome-extension://{ext_id}/']}, f, indent=2)
PY
[ -d "${chromium:-}" ] && mkdir -p "$chromium/NativeMessagingHosts" || chromium=

mv -f "$runtime/run.sh" "$app/run.sh"  # the switch
if [ -n "$chromium" ]; then
  cp "$runtime/$registration" "$runtime/chromium.json"
  mv -f "$runtime/chromium.json" "$chromium/NativeMessagingHosts/$registration"
fi
mv -f "$runtime/$registration" "$chrome/NativeMessagingHosts/$registration"
trap - EXIT INT HUP TERM
rm -f "$app/xvs_host.py"  # where the first version kept it

# An open tab may still use an older copy, and another installer may be making a new one.
in_use="$(commands)" || true
for other in "$app"/runtime-*; do
  if [ -n "$in_use" ] && [ "$other" != "$runtime" ] && [ -n "$(find "$other" -maxdepth 0 -mmin +60)" ] && [[ "$in_use" != *"$other/"* ]]; then
    rm -rf "$other" || true
  fi
done

# This was called X Video Saver at first. Bring its videos along, and clear away only what its installer made.
if old_tab_open; then
  echo "An X Video Saver tab was opened meanwhile, so your older videos are still in Downloads/X Videos. Close it, then run this again to move them." >&2
else
  if [ -d "$old_videos" ] && [ ! -e "$videos" ]; then
    if mv "$old_videos" "$videos"; then
      echo "Your saved videos are now in Downloads/Tape Deck (it was Downloads/X Videos)."
    elif [ -d "$old_videos" ]; then
      echo "Could not move your saved videos. They are still in Downloads/X Videos. New ones go to Downloads/Tape Deck." >&2
    fi
  elif [ -d "$old_videos" ]; then
    echo "Older videos are still in Downloads/X Videos. New ones go to Downloads/Tape Deck."
  fi
  if [ -d "$old_app" ]; then
    rm -f "$old_app/xvs_host.py" "$old_app/run.sh" "$old_app"/.locks/*.lock
    rmdir "$old_app/.locks" "$old_app" 2>/dev/null || true
  fi
fi

# These browsers are shut off from the programs on the computer.
sealed=
note() { [ ! -d "$HOME/$1" ] || sealed="${sealed:+$sealed and }$2"; }
note snap/chromium "Chromium from the Snap Store"
note .var/app/com.google.Chrome "Google Chrome from Flathub"
note .var/app/org.chromium.Chromium "Chromium from Flathub"
advice="$sealed cannot start helpers, so Tape Deck does not work there. Google Chrome from google.com/chrome works."
if [ -n "$sealed" ] && [ -z "$chromium" ] && [ ! -e "$chrome/Local State" ] && ! command -v google-chrome google-chrome-stable >/dev/null; then
  echo "$advice"
  echo "Once you have it, open chrome://extensions there, turn on Developer mode, click Load unpacked and choose this folder:"
else
  echo "Tape Deck's helper is ready. Next, in Chrome: open chrome://extensions and reload Tape Deck."
  [ -z "$sealed" ] || echo "Note: $advice"
  echo "First time? Turn on Developer mode there, click Load unpacked and choose this folder:"
fi
echo "$folder"
