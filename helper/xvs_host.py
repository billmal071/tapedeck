#!/usr/bin/env python3
"""Native Messaging host for Tape Deck: runs yt-dlp for the extension."""
import base64, http.client, json, os, re, shutil, signal, stat, struct, subprocess, sys, tempfile, threading, time, unicodedata
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

WINDOWS = os.name == 'nt'
if WINDOWS:
    import ctypes, msvcrt, uuid
else:
    import fcntl

# Per site: prefix of our post ids, accepted links (group 1 is the post), allowed yt-dlp extractors, file name, login domains.
SITES = [
    ('', re.compile(r'https://(?:x|twitter)\.com/[A-Za-z0-9_]{1,15}/status/(\d+)'),
     'twitter,twitter:(?!shortener).*', '%(uploader_id)s - %(display_id)s', ('x.com', 'twitter.com')),
    ('tiktok:', re.compile(r'https://(?:www\.tiktok\.com/(?:@[\w.-]*/video|t)|v[mt]\.tiktok\.com)/(\w+)', re.A),
     'TikTok,vm.tiktok', '%(uploader,channel|TikTok)s - %(id)s', ('tiktok.com',)),
    ('instagram:', re.compile(r'https://www\.instagram\.com/(?:p|tv|reel)/([\w-]+)', re.A),
     'Instagram', '%(channel,uploader|Instagram)s - %(playlist_id,id)s', ('instagram.com',)),
]
NUMBER_AND_TYPE = '%(playlist_index& #{}|)s.%(ext)s'  # numbered when a post has several videos

TRANSIENT = re.compile(r'timed? ?out|connection (reset|refused|aborted)|temporary failure|network is unreachable|'
                       r'remote end closed|incomplete ?read|unable to connect|http error (5\d\d|429)', re.I)
RETRY_SECONDS = 2
FOLLOW_SECONDS = 10
LOGIN_SECONDS = 60  # yt-dlp reads its login file when it starts, so an older one is not needed even if in use
# Ours, not shared /tmp. run.sh says where, since an older copy of this may be running too.
LOCKS = os.path.join(os.environ.get('TAPE_DECK') or os.path.dirname(os.path.abspath(__file__)), '.locks')
LOGINS = os.path.join(os.path.dirname(LOCKS), '.logins')  # each file is here only while yt-dlp uses it
CHUNK = 512 * 1024  # Chrome accepts at most 1 MB per message from a host
MAX_PLAY = 500 * 1024 * 1024
RECORD = '.saved.jsonl'  # in the videos folder: which files each post was saved as
LIVE = 'does not pass filter (!is_live)'
DEVICES = re.compile(r'(con|prn|aux|nul|conin\$|conout\$|(com|lpt)[1-9¹²³])\s*(\.|$)', re.I)  # Windows keeps these names for itself
VERSION = 12  # must match HELPER_VERSION in extension/state.js

write_lock = threading.Lock()
record_lock = threading.Lock()
proc_lock = threading.RLock()  # a signal can re-enter shutdown()
running = set()
logins = set()
closing = False
playing = None  # the latest request to send a video


def find_ytdlp():
    """The command that starts yt-dlp, or None. On Windows it is a Python script: a .bat would misread the % signs in our arguments."""
    if WINDOWS:
        script = shutil.which('yt-dlp.py', mode=os.F_OK)
        return script and [sys.executable, '-I', '-X', 'utf8', script]
    program = shutil.which('yt-dlp')
    return program and [program]


def end_downloads_with_us():
    """Windows cannot signal yt-dlp and its ffmpeg together, so join a job that ends all we start when we end, however that happens."""
    if WINDOWS:
        kernel = ctypes.WinDLL('kernel32')
        kernel.CreateJobObjectW.restype = ctypes.c_void_p
        job = ctypes.c_void_p(kernel.CreateJobObjectW(None, None))  # stays open until we exit
        limits = struct.pack('16xI124x', 0x2000)  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION with only KILL_ON_JOB_CLOSE
        kernel.SetInformationJobObject(job, 9, limits, len(limits))
        kernel.AssignProcessToJobObject(job, ctypes.c_void_p(-1))  # -1 is this process


def stop(proc):
    if WINDOWS:
        proc.kill()  # the job ends its ffmpeg
    else:
        os.killpg(proc.pid, signal.SIGTERM)  # yt-dlp and any ffmpeg it started


def wait_for_turn(file):
    """Hold this file until it is closed. Anyone else who wants it waits."""
    if not WINDOWS:
        return fcntl.flock(file, fcntl.LOCK_EX)
    while True:
        try:
            return msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        except PermissionError:
            time.sleep(0.1)


def open_ours(path, flags):
    """Open a file in a folder of ours, but never through a link that someone put there."""
    if not WINDOWS:
        return os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        if os.lstat(path).st_reparse_tag & 0x20000000:  # a symlink or junction; files kept in OneDrive lack this bit
            raise OSError('a link')
    except FileNotFoundError:
        pass
    return os.open(path, flags | os.O_BINARY, 0o600)


def downloads_folder():
    """Where this person keeps downloads: it may have been moved, or have a name in their own language."""
    found = ''
    if WINDOWS:
        path = ctypes.c_wchar_p()
        if ctypes.WinDLL('shell32').SHGetKnownFolderPath(uuid.UUID('374de290-123f-4565-9164-39c4925e467b').bytes_le, 0, None, ctypes.byref(path)) == 0:
            found = path.value
    elif sys.platform != 'darwin':
        try:
            found = os.fsdecode(subprocess.run(['xdg-user-dir', 'DOWNLOAD'], capture_output=True, timeout=5).stdout).removesuffix('\n')
        except (OSError, subprocess.SubprocessError):
            pass
    home = os.path.expanduser('~')
    # xdg-user-dir gives the home folder itself when it has no better answer.
    return found if os.path.isabs(found) and os.path.normpath(found) != os.path.normpath(home) else os.path.join(home, 'Downloads')


def find_site(url):
    """(our id for the post, allowed extractors, file name, login domains), or None for a link we do not accept."""
    for prefix, pattern, extractors, name, domains in SITES:
        match = pattern.fullmatch(url) if isinstance(url, str) else None
        if match:
            return prefix + match[1], extractors, name + NUMBER_AND_TYPE, domains
    return None


def valid_url(url):
    return find_site(url) is not None


def post_id(url):
    return find_site(url)[0]


def redirect_of(url):
    """Where a link leads, or '' if it leads nowhere or the site cannot be reached."""
    parts = urlsplit(url)
    try:
        site = http.client.HTTPSConnection(parts.hostname, timeout=FOLLOW_SECONDS)
        try:
            site.request('HEAD', parts.path, headers={'User-Agent': 'Mozilla/5.0'})
            return site.getresponse().getheader('Location') or ''
        finally:
            site.close()
    except (OSError, http.client.HTTPException):
        return ''


def full_link(url):
    """The full form of a TikTok short link, so that every link to a video counts as the same post."""
    if re.match(r'https://(?:v[mt]\.tiktok\.com|www\.tiktok\.com/t)/', url):
        answer = []  # from a thread, because the connection's own limit starts again for each address of the site
        asking = threading.Thread(target=lambda: answer.append(redirect_of(url)), daemon=True)
        asking.start()
        asking.join(FOLLOW_SECONDS)
        video = re.match(r'https://(?:www|m)\.tiktok\.com/(?:(@[\w.-]*)/video|v)/(\d+)', answer[0] if answer else '', re.A)
        if video:
            return f'https://www.tiktok.com/{video[1] or "@"}/video/{video[2]}'
    return url


def build_args(url, out_dir, login=None):
    _, extractors, template, _ = find_site(url)
    args = ['--ignore-config', '--no-quiet', '--newline', '--no-simulate',
            '--progress-template', 'download:XVS %(progress._percent_str)s|%(info.id)s|%(info.format_id)s',
            '--print', 'before_dl:XVSINFO %(.{uploader,uploader_id,description,thumbnail,duration_string})j',
            '--print', 'after_move:XVSFILE %(filepath)s',
            '--use-extractors', extractors,
            '--match-filters', '!is_live',  # a live broadcast would record without end
            '-f', 'bv*+ba/b', '--merge-output-format', 'mp4', '-P', out_dir, '-o', template]
    if login:
        args += ['--cookies', login]
    return args + ['--', url]


class LoginProblem(Exception):
    """The login could not be written down for yt-dlp."""


def write_login(url, cookies):
    """Put the cookies for this link's site in a file for yt-dlp. Returns its path, or None if there are none."""
    domains = find_site(url)[3]

    def line(c):
        if not isinstance(c, dict):
            return None
        domain, path, name, value = (c.get(k) for k in ('domain', 'path', 'name', 'value'))
        expires = c.get('expirationDate') or 0
        # Anything outside Latin-1 would make yt-dlp's whole request fail.
        if not all(isinstance(x, str) and not re.search(r'[\x00-\x1f\x7f]|[^\x00-\xff]', x) for x in (domain, path, name, value)):
            return None
        if not name or not isinstance(expires, (int, float)) or not 0 <= expires < 1e12 or not any(f'.{domain}'.endswith(f'.{d}') for d in domains):
            return None
        flag = lambda on: 'TRUE' if on else 'FALSE'
        return '\t'.join((domain, flag(domain.startswith('.')), path, flag(c.get('secure')), str(int(expires)), name, value))

    lines = [x for x in map(line, cookies if isinstance(cookies, list) else []) if x]
    if not lines:
        return None
    try:
        os.makedirs(LOGINS, mode=0o700, exist_ok=True)
        fd, login = tempfile.mkstemp(dir=LOGINS)  # only this user can read it
    except OSError as e:
        raise LoginProblem from e
    with proc_lock:
        logins.add(login)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write('# Netscape HTTP Cookie File\n' + '\n'.join(lines) + '\n')
    except OSError as e:
        delete_login(login)
        raise LoginProblem from e
    return login


def delete_login(login):
    for _ in range(20):
        try:
            os.remove(login)
        except PermissionError:
            time.sleep(0.05)  # Windows keeps a file while yt-dlp has it open
            continue
        except OSError:
            pass
        break
    logins.discard(login)


def clear_old_logins():
    """Delete what a crash left. One that may be just starting to be used gets another look later."""
    later = False
    try:
        for entry in os.scandir(LOGINS):
            if entry.path in logins:
                continue
            if time.time() - entry.stat(follow_symlinks=False).st_mtime > LOGIN_SECONDS:
                os.remove(entry.path)
            else:
                later = True
    except OSError:
        pass
    if later:
        again = threading.Timer(LOGIN_SECONDS, clear_old_logins)
        again.daemon = True
        again.start()


def trim(info):
    keys = ('uploader', 'uploader_id', 'description', 'thumbnail', 'duration_string')
    return {k: info[k] for k in keys if info.get(k)}


def classify(output, use_cookies=False):
    # Only ERROR lines: the rest of the log holds usernames and routine cookie messages.
    errors = [line[6:].strip() for line in output.splitlines() if line.startswith('ERROR:')]
    error = errors[-1] if errors else ''
    low = error.lower()
    if 'no suitable extractor found for url https://www.tiktok.com' in low:  # a dead short link, or a slideshow
        return 'This TikTok link does not lead to a video. It may have been removed.'
    if re.search(r'no video could be found|no video formats found|no suitable extractor|there is no video|requested format is not available', low):
        return 'No video in this post'
    if 'ip address is blocked' in low:
        return 'TikTok would not show this post. It may be private or removed, or TikTok may be blocked on your connection.'
    if 'no module named expat' in low:
        return 'yt-dlp on this computer cannot read this post. Run the Tape Deck installer again to fix it.'
    needs_login = re.search(r'authentication|\blog ?in\b|logged.in|nsfw|age-restricted|protected|--cookies', low)
    refused = 'http error 403' in low
    if (needs_login or refused) and use_cookies:
        return 'The site would not show this post, even with your Chrome login. Check that you are logged in and it opens in Chrome, or try again later.'
    if refused:
        return 'The site refused to show this post. Try again later.'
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


def attempt(url, out_dir, login, status):
    """One yt-dlp run: (exit code, files, already-there paths, log), or None when shutting down."""
    with proc_lock:
        if closing:
            return None
        proc = subprocess.Popen((find_ytdlp() or ['yt-dlp']) + build_args(url, out_dir, login), stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding='utf-8', errors='replace',
                                **({'creationflags': subprocess.CREATE_NO_WINDOW} if WINDOWS else {'start_new_session': True}))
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


def download(item, out_dir, cookies=None):
    info, login = {}, None

    def status(state, **extra):
        if not info:  # the first video's details stand for the post
            info.update(extra.get('info', {}))
        send({'type': 'status', 'id': item.get('id'), 'state': state, **extra})

    if not valid_url(item.get('url')):
        return status('failed', error='Not a link to a post on X, TikTok or Instagram')
    url = full_link(item['url'])
    post, name = post_id(url), safe_name(item.get('name'))
    # Two tabs fetching one post would share a .part file, so they take turns.
    try:
        os.makedirs(LOCKS, mode=0o700, exist_ok=True)
        lock = os.path.join(LOCKS, post.replace(':', '-') + '.lock')
        turn = os.fdopen(open_ours(lock, os.O_WRONLY | os.O_CREAT), 'w')
        wait_for_turn(turn)
        os.utime(turn.fileno() if os.utime in os.supports_fd else lock)  # in use, so not old
    except OSError:
        turn = None
    try:
        known = recall(out_dir, post)
        if not known['kept'] and item['url'] != url:  # saved when the short link could not be followed?
            short = recall(out_dir, post_id(item['url']))
            known = short if short['kept'] else known
        if known['whole']:
            files = rename([path for path, _ in known['kept']], name)
            remember(out_dir, post, files, [own for _, own in known['kept']], name or known['name'], known['info'])
            return status('skipped', files=files, info=known['info'])
        name = name or known['name']
        # Some of the post is missing. Give the rest the names yt-dlp expects, so it fetches only what is not here.
        moved = [(own, path) for path, own in known['kept'] if try_move(path, own)]
        try:
            login = write_login(url, cookies)
            result = attempt(url, out_dir, login, status)
            if result and result[0] != 0 and any(TRANSIENT.search(x) for x in result[3] if x.startswith('ERROR:')):
                status('downloading', retrying=True, percent=0)
                time.sleep(RETRY_SECONDS)
                saved_before = set(result[1])
                if login:  # another tab's helper may have cleared it by now
                    delete_login(login)
                    login = write_login(url, cookies)
                result = attempt(url, out_dir, login, status)
                if result:
                    result = (result[0], result[1], result[2] - saved_before, result[3])
            files = report(*result, cookies is not None, status, name) if result else None
            if files:
                live = any(LIVE in x for x in result[3])  # that part may be savable later
                remember(out_dir, post, files, result[1], name, info, whole=not live)
        finally:
            if login:
                delete_login(login)
            for own, path in moved:
                try_move(own, path)  # still there only if the download failed
    except LoginProblem:
        status('failed', error='Could not pass your login to yt-dlp. Free some disk space, or switch off "Use my Chrome login".')
    except OSError:
        status('failed', error='yt-dlp not found. Run the Tape Deck installer again.')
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
        error = classify('\n'.join(relevant), use_cookies)
        if not real and any(LIVE in x for x in log):
            error = "Live broadcasts can't be saved. Try again after it ends."

        if error == 'No video in this post' and not use_cookies:
            error += '. If you can see one yourself, switch on "Use my Chrome login".'
        status('failed', error=error)


def shutdown(*_):
    global closing
    with proc_lock:
        closing = True
        for proc in running:
            try:
                stop(proc)
            except OSError:
                pass
        for login in list(logins):
            delete_login(login)
    os._exit(0)


def remember(out_dir, post, files, own, name, info, whole=True):
    """Add a line saying what a post was saved as, and the names yt-dlp gave the same files."""
    line = json.dumps({'id': post, 'files': [os.path.basename(f) for f in files], 'own': [os.path.basename(f) for f in own],
                       'name': name, 'whole': whole, 'info': info})
    try:
        # Appending is not a single step on Windows, so two at once could overwrite each other.
        with record_lock, os.fdopen(open_ours(os.path.join(out_dir, RECORD), os.O_WRONLY | os.O_CREAT | os.O_APPEND), 'ab') as f:
            f.write(f'\n{line}\n'.encode())  # starts on a new line in case the last write was cut off
    except OSError:
        pass  # the video is saved; it would only be fetched again next time


def plain_name(name):
    """Is this only the name of a file, and not a way to another folder on any system?"""
    return isinstance(name, str) and name not in ('', '.', '..') and not re.search(r'[/\\:\x00]', name)


def recall(out_dir, post):
    """What an earlier download of this post left here: (path, yt-dlp's path) pairs, and whether that is all of it."""
    def plain(names):
        return isinstance(names, list) and names and all(plain_name(n) for n in names)

    def same(n):  # how Mac and Windows compare file names
        return unicodedata.normalize('NFC', n).casefold()

    entry, owner = None, {}
    try:
        with os.fdopen(open_ours(os.path.join(out_dir, RECORD), os.O_RDONLY), encoding='utf-8', errors='replace') as f:
            for line in f:
                try:
                    e = json.loads(line)
                    files = e['files']
                    own = e.get('own', files)
                    if not plain(files) or not plain(own) or len(own) != len(files):
                        continue
                    info = {k: v for k, v in trim(e['info']).items() if isinstance(v, str)}
                    for n in files:
                        owner[same(n)] = e['id']
                    if e['id'] == post:
                        entry = {'files': files, 'own': own, 'info': info, 'name': safe_name(e.get('name')), 'whole': e.get('whole', True) is True}
                except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
                    pass  # a damaged line
    except OSError:
        pass
    if not entry:
        return {'kept': [], 'whole': False, 'name': '', 'info': {}}
    # A name can since have gone to another post's video.
    kept = [(os.path.join(out_dir, n), os.path.join(out_dir, o)) for n, o in zip(entry['files'], entry['own'])
            if owner[same(n)] == post and os.path.isfile(os.path.join(out_dir, n))]
    return {'kept': kept, 'whole': entry['whole'] and len(kept) == len(entry['files']), 'name': entry['name'], 'info': entry['info']}


def safe_name(name):
    if not isinstance(name, str):
        return ''
    name = re.sub(r'[\x00-\x1f\x7f/\\:<>"|?*]+' if WINDOWS else r'[\x00-\x1f\x7f/\\:]+', ' ', name)
    name = re.sub(r'^[\s.]+|[\s.]+$', '', name.encode(errors='ignore').decode())
    return '_' + name if DEVICES.match(name) else name


def fit(stem, folder, ext):
    """Shorten a name to what can be stored, with room for a number."""
    stem = stem.encode()[:180].decode(errors='ignore')  # of the 255 bytes a name may have
    if WINDOWS:  # a whole path may have 259 UTF-16 units
        room = 259 - len(os.path.join(folder, ext).encode('utf-16-le')) // 2 - len(' #99 (99)')
        stem = stem.encode('utf-16-le')[:2 * max(room, 1)].decode('utf-16-le', errors='ignore')
    return stem.strip()


def move(path, target):
    """Rename without replacing anything: FileExistsError if the name is taken."""
    if WINDOWS:
        return os.rename(path, target)  # never replaces there, on any kind of drive
    try:
        os.link(path, target)
    except FileExistsError:
        # The same file means only upper and lower case differ. A symlink to it is not the same file.
        if not os.path.samestat(os.lstat(path), os.lstat(target)):
            raise
        os.rename(path, target)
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


def try_move(path, target):
    try:
        if path == target:
            return False
        move(path, target)
        return True
    except OSError:
        return False


def rename(files, name):
    """Give saved videos the chosen name without ever replacing another file."""
    result = []
    for number, path in enumerate(files, 1):
        folder, ext = os.path.dirname(path), os.path.splitext(path)[1]
        stem = name[:-len(ext)].rstrip() if ext and name.lower().endswith(ext.lower()) else name
        stem = fit(stem, folder, ext)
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

    if not plain_name(name) or not name.endswith(('.mp4', '.m4a')):
        return refuse("This kind of file can't play here. Open the videos folder instead.")
    try:
        with os.fdopen(open_ours(os.path.join(out_dir, name), os.O_RDONLY), 'rb') as f:
            info = os.fstat(f.fileno())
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
        if WINDOWS:
            os.startfile(out_dir)
        else:
            subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', out_dir],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        send({'type': 'notice', 'error': 'Could not open the videos folder'})


def handle(msg, pool, out_dir):
    global playing
    if msg.get('type') == 'ping':
        send({'type': 'ready', 'version': VERSION, 'ytdlp': (find_ytdlp() or [None])[-1], 'ffmpeg': bool(shutil.which('ffmpeg'))})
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
            pool.submit(download, item, out_dir, msg.get('cookies'))


def main():
    signal.signal(signal.SIGTERM, shutdown)
    end_downloads_with_us()
    clear_old_locks()
    clear_old_logins()
    out_dir = os.environ.get('XVS_DIR') or os.path.join(downloads_folder(), 'Tape Deck')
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
