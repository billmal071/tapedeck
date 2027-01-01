# Tape Deck

Paste links from YouTube, X (Twitter), TikTok and Instagram into a Chrome extension and save the videos to watch later. For personal use: only save what you are allowed to, and respect the people who posted it.

The easy way to get it, with a demo to try first: https://tapedeck.godofshinobi.dev

## Install (once)
For Mac, Windows 10 and 11, and Linux, with Google Chrome. Nothing else is needed: Python, yt-dlp, ffmpeg and Deno come along, in Tape Deck's own folder. You do not need to be an administrator.
1. On GitHub press **Code**, then **Download ZIP**, and double-click the file (on Windows, right-click it and choose **Extract All**). Move the folder it makes to where it can stay, such as your home folder: Chrome runs Tape Deck from there.
2. Run the Tape Deck installer. It downloads about 100 MB on a Mac, 110 MB on Windows or 160 MB on Linux.
   - **Mac:** open Terminal (press ⌘ Space and type Terminal). Type `bash` and a space, drag `install.sh` from the `helper` folder onto the Terminal window, and press Return.
   - **Windows:** open the `helper` folder, click the address bar, type `powershell` and press Enter. Then type `powershell -ExecutionPolicy Bypass -File install.ps1` and press Enter. A work computer may not allow this.
   - **Linux:** open a terminal in the folder and run `bash helper/install.sh`. If you use Chromium, open it once first. Browsers from the Snap Store (such as Ubuntu's own Chromium) and Flathub cannot start helpers: use Google Chrome from [google.com/chrome](https://www.google.com/chrome/).
3. Open `chrome://extensions`, turn on **Developer mode**, click **Load unpacked** and pick the `extension` folder.

To update, put the new folder in place of the old one, run the installer again and reload Tape Deck in `chrome://extensions`. If the installer fails or you stop it, the helper you had stays as it was: run the installer again when you can.

To remove it, take it out of `chrome://extensions` and delete its folder, and the helper's. Your videos stay in Downloads.
- **Mac:** in Finder choose **Go**, then **Go to Folder**, and paste `~/Library/Application Support/Tape Deck`.
- **Windows:** paste `%LOCALAPPDATA%` in the address bar of File Explorer and delete the `Tape Deck` folder there.
- **Linux:** `~/.local/share/tapedeck`.

A note telling Chrome where the helper was stays behind, and does nothing without it. It is called `dev.godofshinobi.tapedeck`, in Chrome's `NativeMessagingHosts` folder, or in the registry on Windows.

## Use
Click the Tape Deck icon, paste links one per line, press **Download**. Videos go to `Tape Deck` in your Downloads folder. Keep the tab open until they finish.

Type a name under the paste box to choose the file name. A post you already saved is not downloaded again, even if you renamed it here; the list is kept in `.saved.jsonl` in the videos folder. Press **Watch** on a saved tape to play it on the TV. Videos over 500 MB are too big for it: open those from the folder.

**Best YouTube quality** saves YouTube videos in the sharpest version there is, up to 4K or 8K. Those files are much bigger and come in newer formats that QuickTime, for example, may not open. Without it you get 1080p, or the best below that, in the format that plays nearly everywhere. You can save the same video both ways.

**Use my Chrome login** is for private or age-restricted posts. The first time you switch it on, Chrome asks whether Tape Deck may use your data on X, TikTok and Instagram. It then passes along only the login for the site a video is on, and only to the helper on this computer. That login sits in a file only you can read while `yt-dlp` uses it, and is deleted straight after. Switching it off gives the permission back.

Tape Deck never uses your YouTube login, because YouTube can ban accounts that are used for downloading. So private, members-only and age-restricted YouTube videos can't be saved.

## If downloads start failing
The sites change often, and yt-dlp follows them. Run the installer again (step 2 above) to get the latest one.

## What works
Videos and Shorts on YouTube, posts on X, videos on TikTok (short links too), and posts and reels on Instagram. Not channels, playlists, profiles, stories, live broadcasts or photo slideshows, and not Instagram's `/share/` links: open those first and copy the address.

## Tests
`node --test "tests/*.test.mjs"` and `python3 -m unittest discover tests`

`python3 -m unittest tests.real_install` installs for real in a temporary folder, saves a video made on the spot and starts the helper from Chrome. GitHub runs all of these on Linux, Windows and a Mac for every pull request.

What reaches `main` is tested again and published to the website. Then, and every Monday, the public install line is tried on all three. GitHub pauses the Monday runs after 60 days without changes here.

## Notifications
Chrome shows one when a batch finishes. If none appears, allow notifications for Chrome in your system's settings.

## Licence
MIT. The fonts on the website have their own licences, in `site/public/fonts`.
