# Tape Deck

Paste links from X (Twitter), TikTok and Instagram into a Chrome extension and save the videos to watch later. For personal use: only save what you are allowed to, and respect the people who posted it.

The easy way to get it, with a demo to try first: https://tapedeck.godofshinobi.dev

## Install (once)
For Mac (and Linux, not tried yet), with Google Chrome. Nothing else is needed: Python, yt-dlp and ffmpeg come along, in Tape Deck's own folder.
1. On GitHub press **Code**, then **Download ZIP**, and double-click the file. Move the folder it makes to where it can stay, such as your home folder: Chrome runs Tape Deck from there.
2. Open Terminal (press ⌘ Space and type Terminal). Type `bash` and a space, drag `install.sh` from the `helper` folder onto the Terminal window, and press Return. It downloads about 60 MB.
3. Open `chrome://extensions`, turn on **Developer mode**, click **Load unpacked** and pick the `extension` folder.

To update, put the new folder in place of the old one, run the installer again and reload Tape Deck in `chrome://extensions`. If an update fails or you stop it, the version you had keeps working.

To remove it, take it out of `chrome://extensions` and delete its folder, and the helper's: in Finder choose **Go**, then **Go to Folder**, and paste `~/Library/Application Support/Tape Deck` (on Linux, `~/.local/share/tape-deck`). Your videos stay in Downloads.

## Use
Click the Tape Deck icon, paste links one per line, press **Download**. Videos go to `Downloads/Tape Deck`. Keep the tab open until they finish.

Type a name under the paste box to choose the file name. A post you already saved is not downloaded again, even if you renamed it here; the list is kept in `.saved.jsonl` in the videos folder. Press **Watch** on a saved tape to play it on the TV.

**Use my Chrome login** is for private or age-restricted posts. When you switch it on, Chrome asks whether Tape Deck may use your data on X, TikTok and Instagram. It then passes along only the login for the site a video is on, and only to the helper on this computer. That login sits in a file only you can read while `yt-dlp` uses it, and is deleted straight after. Switching it off gives the permission back.

## If downloads start failing
The sites change often, and yt-dlp follows them. Run `bash helper/install.sh` again to get the latest one.

## What works
Posts on X, videos on TikTok (short links too), and posts and reels on Instagram. Not profiles, stories, live broadcasts or photo slideshows, and not Instagram's `/share/` links: open those first and copy the address.

## Tests
`node --test tests/*.mjs` and `python3 -m unittest discover tests`

## Notifications
Chrome shows one when a batch finishes. If none appears, allow notifications for Chrome in macOS System Settings.

## Licence
MIT. The fonts on the website have their own licences, in `site/public/fonts`.
