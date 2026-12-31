#!/usr/bin/env bash
# Registers the helper with Chrome. Run again if you move this folder.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"

missing=()
for tool in yt-dlp ffmpeg python3; do
  command -v "$tool" >/dev/null || missing+=("$tool")
done
if [ ${#missing[@]} -gt 0 ]; then
  echo "Missing: ${missing[*]}. Install with: brew install ${missing[*]/python3/python}" >&2
  exit 1
fi

# Chrome starts the helper with a bare PATH, so record where the tools are.
path="$(dirname "$(command -v yt-dlp)"):$(dirname "$(command -v ffmpeg)"):/usr/bin:/bin"
printf '#!/bin/bash\nexport PATH=%q\nexec %q %q\n' "$path" "$(command -v python3)" "$here/xvs_host.py" > "$here/run.sh"
chmod +x "$here/run.sh"

case "$(uname)" in
  Darwin) dir="$HOME/Library/Application Support/Google/Chrome/NativeMessagingHosts" ;;
  *) dir="$HOME/.config/google-chrome/NativeMessagingHosts" ;;
esac
mkdir -p "$dir"

python3 - "$here" "$dir/dev.godofshinobi.xvs.json" <<'PY'
import base64, hashlib, json, sys
here, target = sys.argv[1:]
with open(here + '/../extension/manifest.json') as f:
    key = base64.b64decode(json.load(f)['key'])
ext_id = ''.join(chr(ord('a') + int(c, 16)) for c in hashlib.sha256(key).hexdigest()[:32])
with open(target, 'w') as f:
    json.dump({'name': 'dev.godofshinobi.xvs', 'description': 'X Video Saver helper', 'path': here + '/run.sh',
               'type': 'stdio', 'allowed_origins': [f'chrome-extension://{ext_id}/']}, f, indent=2)
print(f'Helper registered for extension {ext_id}')
PY
