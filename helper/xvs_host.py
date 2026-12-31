#!/usr/bin/env python3
"""Native Messaging host for X Video Saver: runs yt-dlp for the extension."""
import json, os, re, shutil, signal, struct, subprocess, sys, threading
from concurrent.futures import ThreadPoolExecutor

POST = re.compile(r'https://(?:x|twitter)\.com/[A-Za-z0-9_]{1,15}/status/\d+')
TEMPLATE = '%(uploader_id)s - %(display_id)s%(playlist_index& #{}|)s.%(ext)s'

write_lock = threading.Lock()
proc_lock = threading.Lock()
running = set()
closing = False


def valid_url(url):
    return isinstance(url, str) and POST.fullmatch(url) is not None


def build_args(url, out_dir, use_cookies):
    args = ['yt-dlp', '--ignore-config', '--no-quiet', '--newline', '--no-simulate',
            '--progress-template', 'download:XVS %(progress._percent_str)s',
            '--print', 'after_move:XVSFILE %(filepath)s',
            '-f', 'bv*+ba/b', '--merge-output-format', 'mp4', '-P', out_dir, '-o', TEMPLATE]
    if use_cookies:
        args += ['--cookies-from-browser', 'chrome']
    return args + ['--', url]


def classify(output):
    low = output.lower()
    if 'cookie' in low and ('error' in low or 'failed' in low):
        return 'Could not read Chrome cookies. Allow access when macOS asks, or switch off "Use my Chrome login".'
    if 'no video could be found' in low:
        return 'No video in this post'
    if re.search(r'authentication|log ?in|nsfw|\bage\b|age-restricted|protected', low):
        return 'This post needs a login. Switch on "Use my Chrome login" and try again.'
    errors = [line for line in output.splitlines() if line.startswith('ERROR:')]
    return errors[-1][6:].strip()[:200] if errors else 'Download failed'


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


def download(item, out_dir, use_cookies):
    def status(state, **extra):
        send({'type': 'status', 'id': item.get('id'), 'state': state, **extra})

    if not valid_url(item.get('url')):
        return status('failed', error='Not an X post link')
    with proc_lock:
        if closing:
            return
        try:
            proc = subprocess.Popen(build_args(item['url'], out_dir, use_cookies), stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                    errors='replace', start_new_session=True)
        except OSError:
            return status('failed', error='yt-dlp not found. Run helper/install.sh.')
        running.add(proc)
    status('downloading', percent=0)
    log, files, already = [], [], 0
    for line in proc.stdout:
        line = line.rstrip('\n')
        if line.startswith('XVS '):
            try:
                status('downloading', percent=float(line[4:].strip().rstrip('%')))
            except ValueError:
                pass
        elif line.startswith('XVSFILE '):
            files.append(line[8:])
        else:
            already += 'has already been downloaded' in line
            log.append(line)
    code = proc.wait()
    with proc_lock:
        running.discard(proc)
    if code == 0 and files:
        status('skipped' if already >= len(files) else 'saved', file=files[0])
    else:
        status('failed', error=classify('\n'.join(log)))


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


def main():
    signal.signal(signal.SIGTERM, shutdown)
    out_dir = os.environ.get('XVS_DIR') or os.path.expanduser('~/Downloads/X Videos')
    pool = ThreadPoolExecutor(2)
    while (msg := read_message(sys.stdin.buffer)) is not None:
        if msg.get('type') == 'ping':
            send({'type': 'ready', 'ytdlp': shutil.which('yt-dlp'), 'ffmpeg': bool(shutil.which('ffmpeg'))})
        elif msg.get('type') == 'download':
            for item in msg.get('items', []):
                send({'type': 'status', 'id': item.get('id'), 'state': 'queued'})
                pool.submit(download, item, out_dir, bool(msg.get('useCookies')))
    shutdown()


if __name__ == '__main__':
    main()
