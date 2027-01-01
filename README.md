# Tape Deck

Paste links from X (Twitter), TikTok and Instagram into a Chrome extension and save the videos to watch later. For personal use: only save what you are allowed to, and respect the people who posted it.

## Install (once)
For Mac, Windows 10 and 11, and Linux, with Google Chrome. Nothing else is needed: Python, yt-dlp and ffmpeg come along (about 70 MB), in Tape Deck's own folder. You do not need to be an administrator.
1. Run the Tape Deck installer from this folder:
   - **Mac and Linux:** open Terminal here and run `bash helper/install.sh`.
   - **Windows:** open this folder in File Explorer, type `powershell` in the address bar and press Enter. Then run `powershell -ExecutionPolicy Bypass -File helper\install.ps1`.
2. Open `chrome://extensions`, turn on **Developer mode**, click **Load unpacked** and pick the `extension` folder.

On Linux, Chromium works too if it has been opened once before you run the installer.

To update, get the new code, run the installer again and reload Tape Deck in `chrome://extensions`.

To remove it, take it out of `chrome://extensions` and delete its folder. Your videos stay in Downloads.
- Mac: `~/Library/Application Support/Tape Deck`
- Windows: `%LOCALAPPDATA%\Tape Deck`
- Linux: `~/.local/share/tape-deck`

## Use
Click the Tape Deck icon, paste links one per line, press **Download**. Videos go to `Tape Deck` in your Downloads folder. Keep the tab open until they finish.

Type a name under the paste box to choose the file name. A post you already saved is not downloaded again, even if you renamed it here; the list is kept in `.saved.jsonl` in the videos folder. Press **Watch** on a saved tape to play it on the TV.

**Use my Chrome login** is for private or age-restricted posts. It lets `yt-dlp` read your Chrome cookies on this computer; macOS may ask you to allow it.

## If downloads start failing
The sites change often, and yt-dlp follows them. Run the installer again to get the latest one.

## What works
Posts on X, videos on TikTok (short links too), and posts and reels on Instagram. Not profiles, stories, live broadcasts or photo slideshows, and not Instagram's `/share/` links: open those first and copy the address.

## Tests
`node --test "tests/*.test.mjs"` and `python3 -m unittest discover tests`

`python3 -m unittest tests.real_install` installs for real in a temporary folder, saves a video made on the spot and starts the helper from Chrome. GitHub runs all of these on Linux and Windows for every pull request, and on a Mac too once it is on `main`.

## Notifications
Chrome shows one when a batch finishes. If none appears, allow notifications for Chrome in your system's settings.
