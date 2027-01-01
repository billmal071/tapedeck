# Tape Deck: design

## Why
Save videos from X (Twitter) to watch later, several at a time, by pasting their links. For the owner's own use.

## Goals
- Paste one or more post links into a Chrome extension and save each video in the best quality available.
- Show each link's progress and, when it fails, why.
- Work for posts that need the owner's X login.

## Not doing
- No hosted service, web page or public downloader.
- No Chrome Web Store release, and no built-in video player.
- No buttons injected into x.com in this version.

## Approaches
1. Extension only, using the public embed endpoint. Nothing to install, but private and age-restricted posts fail and the endpoint can change.
2. **Extension plus a local helper that runs `yt-dlp` (chosen).** Handles more posts and login, and `yt-dlp` is maintained against X's changes. Costs a one-time install.

## Design
- **Extension** (Manifest V3, plain JS, no build step): a popup with a text box (one link per line), a "Download all" button and a list showing queued, downloading with percent, saved, or failed with the reason. A page (not the toolbar popup) is used if the popup closing would lose progress.
- **Helper:** a small Python script that Chrome starts through Native Messaging. No server and no open port. It accepts only `x.com` / `twitter.com` post links, passes them to `yt-dlp` as arguments (never through a shell), downloads two at a time, and reports progress.
- **Files:** `~/Downloads/Tape Deck/<author> - <post id>.mp4`. A post with several videos saves them all. An already saved post is skipped.
- **Login:** off by default. A "Use my Chrome login" switch makes `yt-dlp` read this computer's Chrome cookies for X. Cookies are not copied, stored or sent anywhere else.
- **Install:** one script that checks for `yt-dlp` and `ffmpeg` and registers the helper with Chrome. macOS first; Linux if it is free to add.
- **Missing pieces:** if the helper or `yt-dlp` is missing, the popup says what to run.

## Left to the builder
Message format, fixed extension ID, file layout, tests.

## Added after first use
The owner asked to name videos before saving and to watch them on the page's TV. This replaces "no built-in video player" above. The helper sends a saved file back in pieces over Native Messaging (no server, no new permission), and only `.mp4` files inside the videos folder.

## Added 2027-01-01: TikTok and Instagram
The goal is now any video from social media. TikTok and Instagram come first; other sites follow the same pattern.
- Each site is one entry in `SITES` (helper) and `KINDS` (extension): the links accepted, the only `yt-dlp` extractors allowed, and the file name. A link can never reach another site or a whole account.
- Post ids carry the site's name (`tiktok:123`), except X, so older records still match.
- Instagram needs a Python that can read XML. Homebrew's can be too new for the installed macOS, so the installer picks a `yt-dlp` that works and says what to do when there is none.
- Left out for now: stories, profiles, live broadcasts, slideshows and Instagram `/share/` links.

## Renamed 2027-01-01: Tape Deck
The app covers more than X now, so it is called Tape Deck and saves to `~/Downloads/Tape Deck`. The installer moves the old folder across. The internal name Chrome uses for the helper (`dev.godofshinobi.tapedeck`) stays, because nobody sees it and changing it would break installed copies.

## Added 2027-01-01: an installer that brings everything
Other people should be able to use this, so the installer no longer needs Homebrew.
- It puts a pinned, checksummed Python (python-build-standalone) in Tape Deck's own folder, then installs the latest yt-dlp and an ffmpeg into it from PyPI. Nothing else on the computer is touched or relied on.
- This also fixes Instagram on Macs where Homebrew's Python is newer than macOS supports.
- Running it again updates yt-dlp. Each run makes a complete new copy in `runtime-<version>.<random>/` and checks it. `run.sh`, the only file Chrome knows, is then replaced by a rename, so a run that fails or is stopped leaves the earlier copy working. Copies over an hour old that nothing is using are deleted.
- TikTok short links are followed to the full link first, so two links to one video are one post.
- Still to come: a download page, so nobody has to clone the repository, and the Chrome Web Store. YouTube will also need a JavaScript runtime for yt-dlp.

## Added 2027-01-01: the login comes from the extension
yt-dlp used to read Chrome's cookie store itself. On a Mac that asked for the keychain password once per video, and on Windows it cannot work, because Chrome encrypts the store for itself only. Now the extension passes the cookies along.
- `cookies` and the site permissions are optional: Chrome asks the first time the login is switched on, and they are given back when it is switched off. If Chrome stops sharing any of them, the switch goes off, says so, and gives back the rest.
- Only the cookies of the post's own site reach yt-dlp, in a file only the user can read. It is deleted after each video and when the helper stops. One left by a crash is deleted when the helper next starts, or a minute later if it was left just before that. If the tab is closed within that minute, it goes at the start after.

## Added 2027-01-01: Windows and Linux
The same extension and helper now run on Windows 10 and 11 and on Linux.
- The helper stays one file. How yt-dlp is found and stopped, how files are locked and opened, and where downloads go are the only parts that differ.
- On Windows the helper joins a job that ends everything in it, so yt-dlp and ffmpeg stop when the tab closes, even if the helper crashes.
- Videos go to the person's real Downloads folder, which may have been moved (Windows, often into OneDrive) or have a name in their own language (Linux).
- Names reserved by Windows, and dots or spaces at the ends of a name, are changed on every system. `< > " | ? *` are dropped on Windows only, because people do use them on a Mac.
- `install.ps1` follows `install.sh`, for the PowerShell that comes with Windows, without administrator rights.
- Browsers from the Snap Store (Ubuntu's own Chromium is one) and Flathub are shut off from other programs, so they cannot start the helper. The installer says so and points to Google Chrome.
- GitHub tests every pull request on real Linux and Windows machines, including one real install that Chrome itself starts. The sites are not contacted: they turn data centres away.

## Added 2027-01-01: YouTube
- Public videos and Shorts. A link into a playlist saves only that video.
- 1080p in H.264 and AAC is the standard, because it plays nearly everywhere. A switch asks for the best there is, up to 8K. The two are separate files with separate records.
- No login, ever: yt-dlp warns that YouTube can ban accounts used with it. Age-restricted, private and members-only videos are explained instead.
- yt-dlp needs Deno to run YouTube's own scripts. It comes from PyPI with yt-dlp, runs them without access to files or the network, and keeps its cache in the helper's folder. Windows on ARM gets the ordinary Windows version, which Windows 11 can run.
- Facebook is next.
