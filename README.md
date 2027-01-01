# X Video Saver

Paste X (Twitter) post links into a Chrome extension and save the videos to watch later. For personal use: only save what you are allowed to, and respect the people who posted it.

## Install (once)
1. `brew install yt-dlp ffmpeg python`
2. `bash helper/install.sh` (run it again after updating the code)
3. Open `chrome://extensions`, turn on **Developer mode**, click **Load unpacked** and pick the `extension` folder.

## Use
Click the X Video Saver icon, paste links one per line, press **Download**. Videos go to `Downloads/X Videos`. Keep the tab open until they finish.

Type a name under the paste box to choose the file name. A post you already saved is not downloaded again, even if you renamed it here; the list is kept in `.saved.jsonl` in the videos folder. Press **Watch** on a saved tape to play it on the TV.

**Use my Chrome login** is for private or age-restricted posts. It lets `yt-dlp` read your Chrome cookies on this computer; macOS may ask you to allow it.

## If downloads start failing
X changes often. Run `brew upgrade yt-dlp`.

## Tests
`node --test tests/*.mjs` and `python3 -m unittest discover tests`

## Notifications
Chrome shows one when a batch finishes. If none appears, allow notifications for Chrome in macOS System Settings.
