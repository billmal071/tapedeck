# X Video Saver Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Paste several X post links into a Chrome extension and save each video to disk.

**Architecture:** A Manifest V3 extension page talks over Native Messaging to a Python helper, which runs `yt-dlp` (two downloads at a time) and streams status back.

**Tech Stack:** Plain JS (no build step), Python 3 standard library, `yt-dlp`, `ffmpeg`, `node --test`, `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-31-x-video-saver-design.md`

## Global Constraints
- No server, no open port, no third-party JS or Python packages.
- Only `x.com` / `twitter.com` post links reach `yt-dlp`, as list arguments after `--`, never through a shell.
- Files: `~/Downloads/X Videos/<author> - <post id>.mp4`.
- "Use my Chrome login" is off by default; cookies are never copied or stored by us.
- Native host name: `dev.godofshinobi.xvs`. macOS first; Linux only if free.

## Review Focus
1. Chrome starts the helper with a minimal PATH: `yt-dlp` and `ffmpeg` must still be found (Task 4).
2. Messy paste (text around links, `?s=20`, `/video/1`, mobile host, duplicates): one row per post (Task 1).
3. Tab closed mid-download: page warns first; helper kills its `yt-dlp` children on disconnect (Tasks 2, 3).
4. Post with no video, private or restricted: a plain reason, and other links continue (Task 2).
5. Chrome cookie access denied: says to allow it or switch login off (Task 2).

---

### Task 1: Link parsing
**Files:** Create `extension/links.js` (ES module), `tests/links.test.mjs`, `.gitignore`, `package.json` (`{"type":"module"}`)

**Produces:** `parseLinks(text: string): {id: string, url: string}[]`, where `id` is the post id and `url` is `https://x.com/<user>/status/<id>`.

- [ ] **Step 1: Write the failing tests**
```js
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { parseLinks } from '../extension/links.js';

test('normalises and dedupes messy input', () => {
  const t = 'look https://twitter.com/ab/status/12?s=20\nhttps://mobile.twitter.com/ab/status/12/video/1 and https://x.com/i/status/34.';
  assert.deepEqual(parseLinks(t), [
    { id: '12', url: 'https://x.com/ab/status/12' },
    { id: '34', url: 'https://x.com/i/status/34' },
  ]);
});
test('ignores anything that is not a post on x or twitter', () => {
  assert.deepEqual(parseLinks('https://x.com/ab https://evilx.com/a/status/1 https://x.com.evil.io/a/status/1'), []);
});
```
- [ ] **Step 2:** `node --test tests/` fails (module not found).
- [ ] **Step 3: Implement `parseLinks`** with one global regex that requires `https?://`, an optional `www.` or `mobile.`, host exactly `x.com` or `twitter.com`, user `[A-Za-z0-9_]{1,15}`, `/status/<digits>`.
- [ ] **Step 4:** `node --test tests/` passes.
- [ ] **Step 5:** Commit `feat: parse pasted post links`.

### Task 2: Helper
**Files:** Create `helper/xvs_host.py`, `tests/test_host.py`

**Produces (protocol, 4-byte native-order length + JSON):**
- in `{"type":"ping"}` → out `{"type":"ready","ytdlp":str|null,"ffmpeg":bool}`
- in `{"type":"download","items":[{"id","url"}],"useCookies":bool}` → out per item `{"type":"status","id",state,"percent"?,"file"?,"error"?}` with `state` in `queued|downloading|saved|skipped|failed`

**Functions:** `valid_url(url) -> bool`, `build_args(url, out_dir, use_cookies) -> list[str]`, `classify(stderr: str) -> str`, `read_message(stream) -> dict|None`, `write_message(stream, obj)` (lock-guarded), `main()`.

- [ ] **Step 1: Write the failing tests**
```python
class HostTest(unittest.TestCase):
    def test_rejects_non_posts(self):
        for u in ['https://evil.com/a/status/1', 'file:///etc/passwd', '--exec=rm', 'https://x.com/a']:
            self.assertFalse(valid_url(u), u)

    def test_args(self):
        a = build_args('https://x.com/a/status/1', '/tmp/o', False)
        self.assertEqual(a[-2:], ['--', 'https://x.com/a/status/1'])
        self.assertIn('%(uploader_id)s - %(display_id)s%(playlist_index& #{}|)s.%(ext)s', a)
        self.assertNotIn('--cookies-from-browser', a)
        self.assertIn('--cookies-from-browser', build_args('https://x.com/a/status/1', '/tmp/o', True))

    def test_reasons(self):
        self.assertEqual(classify('ERROR: No video could be found in this tweet'), 'No video in this post')
        self.assertIn('Use my Chrome login', classify('ERROR: NSFW tweet requires authentication'))
        self.assertIn('switch', classify('ERROR: failed to decrypt cookies from chrome keychain'))

    def test_framing_round_trip(self):
        b = io.BytesIO(); write_message(b, {'type': 'ping'}); b.seek(0)
        self.assertEqual(read_message(b), {'type': 'ping'})
        self.assertIsNone(read_message(b))
```
Plus an end-to-end test that runs the host as a subprocess with a fake `yt-dlp` (a script in a temp dir put first on PATH) and `XVS_DIR` set to a temp dir, asserting: a good link ends `saved` with a `file`; a link the fake fails ends `failed` while the other still saves; an invalid URL ends `failed` without the fake being called; a fake that prints "has already been downloaded" ends `skipped`; closing stdin while the fake sleeps kills it.
- [ ] **Step 2:** `python3 -m unittest discover tests` fails (import error).
- [ ] **Step 3: Implement.** Output dir `XVS_DIR` or `~/Downloads/X Videos`. Args: `--ignore-config --no-quiet --newline --progress-template "download:XVS %(progress._percent_str)s" --no-simulate --print "after_move:XVSFILE %(filepath)s" -f "bv*+ba/b" --merge-output-format mp4 -P <dir> -o <template>` plus `--cookies-from-browser chrome` when asked. `ThreadPoolExecutor(2)`. `classify` checks cookie errors first, then no video, then login words (`authentication`, `log in`, `NSFW`, `age`, `protected`), else the last `ERROR:` line cut to 200 characters. On stdin EOF, terminate children and exit. Nothing but framed messages on stdout.
- [ ] **Step 4:** Tests pass.
- [ ] **Step 5:** Commit `feat: native helper that runs yt-dlp`.

### Task 3: Extension
**Files:** Create `extension/manifest.json`, `background.js`, `app.html`, `app.js`, `state.js`, `icons/`, `tests/state.test.mjs`

**Consumes:** `parseLinks`, the Task 2 protocol.
**Produces:** `applyStatus(rows: Map, msg): Map`, `isBusy(rows): boolean` in `state.js`.

- [ ] **Step 1: Failing tests:** `applyStatus` updates only the row with `msg.id` and keeps its `url`; `isBusy` is true for `queued`/`downloading`, false once every row is `saved|skipped|failed`.
- [ ] **Step 2:** `node --test tests/` fails.
- [ ] **Step 3: Implement.** Manifest: `permissions: ["nativeMessaging","storage"]`, a fixed `key` (generate an RSA key with `openssl`, keep only the base64 DER public key, delete the private key). `background.js`: toolbar click opens `app.html` in a tab. Page: textarea (one link per line), "Use my Chrome login" checkbox saved in `chrome.storage.local`, "Download all", a row per link with state, percent and reason. Failed rows are retried by pressing the button again. `beforeunload` warns while `isBusy`. If `connectNative` disconnects or `ready` reports no `yt-dlp`, show "Run helper/install.sh, then reload this page". Set text with `textContent`, never `innerHTML`.
- [ ] **Step 4:** Tests pass; load unpacked and screenshot the page.
- [ ] **Step 5:** Commit `feat: extension page`.

### Task 4: Installer, docs and a real run
**Files:** Create `helper/install.sh`, `README.md`, `tests/test_install.py`

- [ ] **Step 1: Failing test:** run `install.sh` with `HOME` set to a temp dir; assert the host manifest exists at `Library/Application Support/Google/Chrome/NativeMessagingHosts/dev.godofshinobi.xvs.json`, its `allowed_origins` is exactly the ID derived from the manifest `key`, its `path` is executable, and running that path with `env -i` answers `ping` with a non-null `ytdlp` and `ffmpeg: true`.
- [ ] **Step 2:** Test fails (no script).
- [ ] **Step 3: Implement.** Exit with the `brew install` command if `yt-dlp`, `ffmpeg` or `python3` is missing. Write a `run.sh` wrapper with absolute paths and a PATH holding their directories. ID = first 32 hex digits of SHA-256 of the DER key, mapped `0-f` to `a-p`. README: install, load unpacked, use, login switch, `brew upgrade yt-dlp` when downloads start failing, personal-use note.
- [ ] **Step 4:** Tests pass. Then download two real video posts the owner supplies and check both files play.
- [ ] **Step 5:** Commit `feat: installer and README`.
