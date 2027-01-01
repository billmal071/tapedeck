#!/usr/bin/env python3
"""Native Messaging host for X Video Saver: runs yt-dlp for the extension."""
import base64, fcntl, json, os, re, shutil, signal, stat, struct, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor

POST = re.compile(r'https://(?:x|twitter)\.com/[A-Za-z0-9_]{1,15}/status/\d+')
TEMPLATE = '%(uploader_id)s - %(display_id)s%(playlist_index& #{}|)s.%(ext)s'

TRANSIENT = re.compile(r'timed? ?out|connection (reset|refused|aborted)|temporary failure|network is unreachable|'
                       r'remote end closed|incomplete ?read|unable to connect|http error (5\d\d|429)', re.I)
RETRY_SECONDS = 2
LOCKS = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.locks')  # ours, not shared /tmp
CHUNK = 512 * 1024  # Chrome accepts at most 1 MB per message from a host
MAX_PLAY = 500 * 1024 * 1024
RECORD = '.saved.jsonl'  # in the videos folder: which files each post was saved as
LIVE = 'does not pass filter (!is_live)'
VERSION = 5  # must match HELPER_VERSION in extension/state.js

write_lock = threading.Lock()
proc_lock = threading.RLock()  # a signal can re-enter shutdown()
running = set()
closing = False
playing = None  # the latest request to send a video


def valid_url(url):
    return isinstance(url, str) and POST.fullmatch(url) is not None


def build_args(url, out_dir, use_cookies):
    args = ['yt-dlp', '--ignore-config', '--no-quiet', '--newline', '--no-simulate',
            '--progress-template', 'download:XVS %(progress._percent_str)s|%(info.id)s|%(info.format_id)s',
            '--print', 'before_dl:XVSINFO %(.{uploader,uploader_id,description,thumbnail,duration_string})j',
            '--print', 'after_move:XVSFILE %(filepath)s',
            '--use-extractors', 'twitter,twitter:(?!shortener).*',  # never follow a post's links off X
            '--match-filters', '!is_live',  # a live broadcast would record without end
            '-f', 'bv*+ba/b', '--merge-output-format', 'mp4', '-P', out_dir, '-o', TEMPLATE]
    if use_cookies:
        args += ['--cookies-from-browser', 'chrome']
    return args + ['--', url]


def trim(info):
    keys = ('uploader', 'uploader_id', 'description', 'thumbnail', 'duration_string')
    return {k: info[k] for k in keys if info.get(k)}


def classify(output):
    # Only ERROR lines: the rest of the log holds usernames and routine cookie messages.
    errors = [line[6:].strip() for line in output.splitlines() if line.startswith('ERROR:')]
    error = errors[-1] if errors else ''
    low = error.lower()
    if 'no video could be found' in low or 'no video formats found' in low or 'no suitable extractor' in low:
        return 'No video in this post'
    # Reading cookies started but never reported how many it got.
    unread = 'Extracting cookies from' in output and not re.search(r'Extracted \d+ cookies', output)
    needs_login = re.search(r'authentication|\blog ?in\b|logged.in|nsfw|age-restricted|protected|--cookies', low)
    undecrypted = re.search(r'[1-9]\d* could not be decrypted', output)
    if re.search(r'cookies? database|decrypt|keyring|keychain', low) or (needs_login and undecrypted) or unread:
        return 'Could not read Chrome cookies. Allow access when macOS asks, or switch off "Use my Chrome login".'
    if needs_login:
        return 'This post needs a login. Switch on "Use my Chrome login" and try again.'
    return error[:200] or 'Download failed'


def read_message(stream):
    head = stream.read(4)
    if len(head) < 4:
        return None
    return json.loads(stream.read(struct.unpack('=I', head)[0]))


def write_message(stream, obj):
    data = json.dumps(obj).encode()
    with write_lock:
        stream.write(struct.pack('=I', len(data)) + data)
        stream.flush()


def send(obj):
    try:
        write_message(sys.stdout.buffer, obj)
    except OSError:
        pass  # the extension has gone away


def attempt(url, out_dir, use_cookies, status):
    """One yt-dlp run: (exit code, files, already-there paths, log), or None when shutting down."""
    with proc_lock:
        if closing:
            return None
        proc = subprocess.Popen(build_args(url, out_dir, use_cookies), stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                errors='replace', start_new_session=True)
        running.add(proc)
    status('downloading', percent=0)
    log, files, already = [], [], set()
    part, key, best = 0, None, 0.0
    for line in proc.stdout:
        line = line.rstrip('\n')
        if line.startswith('XVS '):
            percent, _, current = line[4:].strip().partition('|')
            try:
                percent = float(percent.rstrip('%'))
            except ValueError:
                continue
            if current != key:  # video, audio and each extra video download separately
                part, key, best = part + 1, current, 0.0
            best = max(best, percent)
            status('downloading', part=part, percent=best)
        elif line.startswith('XVSINFO '):
            try:
                status('downloading', info=trim(json.loads(line[8:])))
            except ValueError:
                pass
        elif line.startswith('XVSFILE '):
            files.append(line[8:])
        else:
            if line.startswith('[download] ') and line.endswith(' has already been downloaded'):
                already.add(line[len('[download] '):-len(' has already been downloaded')])
            log.append(line)
    code = proc.wait()
    with proc_lock:
        running.discard(proc)
    return code, files, already, log


def download(item, out_dir, use_cookies):
    info = {}

    def status(state, **extra):
        if not info:  # the first video's details stand for the post
            info.update(extra.get('info', {}))
        send({'type': 'status', 'id': item.get('id'), 'state': state, **extra})

    if not valid_url(item.get('url')):
        return status('failed', error='Not an X post link')
    post, name = item['url'].rsplit('/', 1)[1], safe_name(item.get('name'))
    # Two tabs fetching one post would share a .part file, so they take turns.
    try:
        os.makedirs(LOCKS, mode=0o700, exist_ok=True)
        fd = os.open(os.path.join(LOCKS, post + '.lock'),
                     os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        turn = os.fdopen(fd, 'w')
        fcntl.flock(turn, fcntl.LOCK_EX)
        os.utime(fd)  # in use, so not old
    except OSError:
        turn = None
    try:
        # yt-dlp only knows its own file names, so a renamed video needs looking up.
        files, details = recall(out_dir, post)
        if files:
            files = rename(files, name)
            remember(out_dir, post, files, details)
            return status('skipped', files=files, info=details)
        result = attempt(item['url'], out_dir, use_cookies, status)
        if result and result[0] != 0 and any(TRANSIENT.search(x) for x in result[3] if x.startswith('ERROR:')):
            status('downloading', retrying=True, percent=0)
            time.sleep(RETRY_SECONDS)
            saved_before = set(result[1])
            result = attempt(item['url'], out_dir, use_cookies, status)
            if result:
                result = (result[0], result[1], result[2] - saved_before, result[3])
        if result:
            files = report(*result, use_cookies, status, name)
            if files and not any(LIVE in x for x in result[3]):  # a live part may be savable later
                remember(out_dir, post, files, info)
    except OSError:
        status('failed', error='yt-dlp not found. Run helper/install.sh.')
    except Exception as e:  # a row must never be left spinning
        status('failed', error=f'Unexpected problem: {type(e).__name__}')
    finally:
        if turn:
            turn.close()


def report(code, files, already, log, use_cookies, status, name=''):
    # A quoted video can be saved while the post's own link card, which we do not follow, errors.
    # Any other error means a video is missing, even if a card error came after it.
    real = [x for x in log if x.startswith('ERROR:') and classify(x) != 'No video in this post']
    if files and (code == 0 or (not real and classify('\n'.join(log)) == 'No video in this post')):
        state = 'skipped' if already.issuperset(files) else 'saved'
        files = rename(files, name)
        status(state, files=files)
        return files
    else:
        # Drop the card errors so the message describes what actually went wrong.
        relevant = [x for x in log if not x.startswith('ERROR:') or x in real] if real else log
        error = classify('\n'.join(relevant))
        if not real and any(LIVE in x for x in log):
            error = "Live broadcasts can't be saved. Try again after it ends."

        if error == 'No video in this post' and not use_cookies:
            error += '. If you can see one on X, switch on "Use my Chrome login".'
        status('failed', error=error)


def shutdown(*_):
    global closing
    with proc_lock:
        closing = True
        for proc in running:
            try:
                os.killpg(proc.pid, signal.SIGTERM)  # yt-dlp and any ffmpeg it started
            except OSError:
                pass
    os._exit(0)


def remember(out_dir, post, files, info):
    line = json.dumps({'id': post, 'files': [os.path.basename(f) for f in files], 'info': info}) + '\n'
    try:
        fd = os.open(os.path.join(out_dir, RECORD), os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        with os.fdopen(fd, 'ab') as f:
            f.write(line.encode())
    except OSError:
        pass  # the video is saved; it would only be fetched again next time


def recall(out_dir, post):
    """Files an earlier download of this post left here, if all are still there, and its details."""
    found = [], {}
    try:
        fd = os.open(os.path.join(out_dir, RECORD), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, encoding='utf-8', errors='replace') as f:
            for line in f:
                try:
                    entry = json.loads(line)
                    names = entry['files']
                    if entry['id'] == post and names and all(n == os.path.basename(n) and n not in ('', '.', '..') for n in names):
                        info = {k: v for k, v in trim(entry['info']).items() if isinstance(v, str)}
                        found = [os.path.join(out_dir, n) for n in names], info
                except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
                    pass  # a damaged line
    except OSError:
        pass
    return found if all(os.path.isfile(f) for f in found[0]) else ([], {})


def safe_name(name):
    if not isinstance(name, str):
        return ''
    name = re.sub(r'[\x00-\x1f\x7f/\\:]+', ' ', name).strip().lstrip('. ')
    return name.encode(errors='ignore')[:180].decode(errors='ignore').strip()


def move(path, target):
    """Rename without replacing anything: FileExistsError if the name is taken."""
    try:
        os.link(path, target)
    except FileExistsError:
        if not os.path.samefile(path, target):
            raise
        os.rename(path, target)  # only upper and lower case differ
        return
    except OSError:  # this drive has no hard links: claim the name, then replace our own claim
        os.close(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        try:
            os.replace(path, target)
        except OSError:
            os.remove(target)
            raise
        return
    os.remove(path)


def rename(files, name):
    """Give saved videos the chosen name without ever replacing another file."""
    result = []
    for number, path in enumerate(files, 1):
        folder, ext = os.path.dirname(path), os.path.splitext(path)[1]
        stem = name[:-len(ext)].rstrip() if ext and name.lower().endswith(ext.lower()) else name
        if not stem:
            return files
        if len(files) > 1:
            stem += f' #{number}'
        target, copy = os.path.join(folder, stem + ext), 1
        while target != path:
            try:
                move(path, target)
                break
            except FileExistsError:
                copy += 1
                target = os.path.join(folder, f'{stem} ({copy}){ext}')
            except OSError:
                target = path
        result.append(target)
    return result


def send_video(name, token, out_dir, request):
    def refuse(error):
        send({'type': 'notice', 'token': token, 'error': error})

    if not isinstance(name, str) or name != os.path.basename(name) or not name.endswith(('.mp4', '.m4a')):
        return refuse("This kind of file can't play here. Open the videos folder instead.")
    try:
        fd = os.open(os.path.join(out_dir, name), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as f:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode):
                raise OSError('not a file')
            if info.st_size > MAX_PLAY:
                return refuse('Too big to play here. Open the videos folder instead.')
            left = info.st_size
            while playing is request:  # stop as soon as another video is wanted
                data = f.read(CHUNK)
                left -= len(data)
                last = left <= 0 or not data
                send({'type': 'chunk', 'token': token, 'size': info.st_size, 'data': base64.b64encode(data).decode(), 'last': last})
                if last:
                    return
    except OSError:
        refuse('That video is no longer in the videos folder.')


def clear_old_locks():
    # Only old ones: removing a lock in use would let two downloads of a post collide.
    try:
        for entry in os.scandir(LOCKS):
            if time.time() - entry.stat(follow_symlinks=False).st_mtime > 7 * 86400:
                os.remove(entry.path)
    except OSError:
        pass


def open_folder(out_dir):
    # Always our own folder, never a path from the page.
    try:
        os.makedirs(out_dir, exist_ok=True)
        subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', out_dir],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        send({'type': 'notice', 'error': 'Could not open the videos folder'})


def handle(msg, pool, out_dir):
    global playing
    if msg.get('type') == 'ping':
        send({'type': 'ready', 'version': VERSION, 'ytdlp': shutil.which('yt-dlp'), 'ffmpeg': bool(shutil.which('ffmpeg'))})
    elif msg.get('type') == 'read':
        # Its own thread: sending a video must not hold up status messages or downloads.
        playing = object()
        threading.Thread(target=send_video, args=(msg.get('name'), msg.get('token'), out_dir, playing), daemon=True).start()
    elif msg.get('type') == 'stop':
        playing = None
    elif msg.get('type') == 'open':
        open_folder(out_dir)
    elif msg.get('type') == 'download':
        for item in [i for i in msg.get('items') or [] if isinstance(i, dict)]:
            send({'type': 'status', 'id': item.get('id'), 'state': 'queued'})
            pool.submit(download, item, out_dir, bool(msg.get('useCookies')))


def main():
    signal.signal(signal.SIGTERM, shutdown)
    clear_old_locks()
    out_dir = os.environ.get('XVS_DIR') or os.path.expanduser('~/Downloads/X Videos')
    pool = ThreadPoolExecutor(2)
    while True:
        try:
            msg = read_message(sys.stdin.buffer)
            if msg is None:
                break
            handle(msg, pool, out_dir)
        except (ValueError, TypeError, AttributeError, RecursionError):
            pass  # a message we cannot understand is not worth stopping for
    shutdown()


if __name__ == '__main__':
    main()
