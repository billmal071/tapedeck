import base64, contextlib, http.client, http.cookiejar, http.server, io, json, os, re, signal, struct, subprocess, sys, tempfile, threading, time, unittest
from unittest import mock

WINDOWS = os.name == 'nt'
if WINDOWS:
    import _winapi, ctypes, uuid

ROOT = os.path.join(os.path.dirname(__file__), '..')
HOST = os.path.join(ROOT, 'helper', 'tapedeck.py')
sys.path.insert(0, os.path.join(ROOT, 'helper'))
from tapedeck import (build_args, classify, clear_old_locks, clear_old_logins, delete_login, download, downloads_folder, full_link, open_folder, plain_name, post_id, recall,  # noqa: E402
                      read_message, redirect_of, remember, rename, safe_name, valid_url, write_login, write_message)

on_windows = unittest.skipUnless(WINDOWS, 'about Windows only')
INSTALL_AGAIN = 'Run the Tape Deck installer again'


def program(folder, name, text):
    """Puts a stand-in where the helper looks for programs: Windows runs yt-dlp as a Python script."""
    path = os.path.join(folder, name + '.py' * WINDOWS)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)
    os.chmod(path, 0o755)


def symlink(target, link):
    try:
        os.symlink(target, link)
    except OSError as e:
        if getattr(e, 'winerror', None) == 1314:
            raise unittest.SkipTest('Windows lets only some accounts make symlinks')
        raise


def alive(pid):
    if not WINDOWS:
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
    try:
        handle = _winapi.OpenProcess(0x100000, False, pid)  # SYNCHRONIZE
    except OSError:
        return False
    try:
        return _winapi.WaitForSingleObject(handle, 0) == _winapi.WAIT_TIMEOUT
    finally:
        _winapi.CloseHandle(handle)


@contextlib.contextmanager
def downloads_moved():
    """Moves this Windows account's Downloads to a folder of ours, as OneDrive does, and puts it back after."""
    if not os.environ.get('CI'):
        raise unittest.SkipTest('changes where this account keeps its downloads')
    folder, before = uuid.UUID('374de290-123f-4565-9164-39c4925e467b').bytes_le, downloads_folder()
    with tempfile.TemporaryDirectory(suffix=' OneDrive 日本') as moved:
        try:
            if ctypes.windll.shell32.SHSetKnownFolderPath(folder, 0, None, ctypes.c_wchar_p(moved)):
                raise OSError('Downloads could not be moved')
            yield moved
        finally:
            ctypes.windll.shell32.SHSetKnownFolderPath(folder, 0, None, ctypes.c_wchar_p(before))


FAKE = '''#!/usr/bin/env python3
import os, sys, time
url = sys.argv[-1]
out = sys.argv[sys.argv.index('-P') + 1]
arg = lambda name: sys.argv[sys.argv.index(name) + 1]
prog = arg('--progress-template').split(':', 1)[1]
done = [sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == '--print' and sys.argv[i + 1].startswith('after_move:')][0].split(':', 1)[1]
def progress(pct, fmt):
    print(prog.replace('%(progress._percent_str)s', pct).replace('%(info.id)s', 'v').replace('%(info.format_id)s', fmt), flush=True)
for i, a in enumerate(sys.argv):
    if a == '--print' and sys.argv[i + 1].startswith('before_dl:') and (url.endswith('/8') or '/status/77' in url):
        print(sys.argv[i + 1].split(':', 1)[1].replace('%(.{uploader,uploader_id,description,thumbnail,duration_string})j',
              '{"uploader": "A", "uploader_id": "a", "description": "hello https://t.co/x", "thumbnail": "https://pbs.twimg.com/t.jpg", "duration_string": "0:12", "other": 1}'), flush=True)
def finished(path):
    print(done.replace('%(filepath)s', path), flush=True)
def note(text):
    busy = os.environ['FAKE_LOG'] + '.busy'
    while True:
        try:
            os.mkdir(busy); break
        except (FileExistsError, PermissionError):
            time.sleep(0.01)  # on Windows two that append at once can overwrite each other
    with open(os.environ['FAKE_LOG'], 'a') as f:
        f.write(text + '\\n')
    os.rmdir(busy)
note(url)
if 'youtube' in url:
    import json
    with open(os.environ['FAKE_LOG'] + '.youtube', 'a', encoding='utf-8') as f:
        f.write(json.dumps({'args': sys.argv, 'deno': os.environ.get('DENO_DIR'), 'quiet': os.environ.get('DENO_NO_UPDATE_CHECK')}) + '\\n')
    path = os.path.join(out, 'best.mp4' if '-S' not in sys.argv else 'usual.mp4'); os.makedirs(out, exist_ok=True); open(path, 'w').close(); finished(path); sys.exit()
if url.endswith('/2'):
    sys.exit('ERROR: [twitter] 2: No video could be found in this tweet')
if url.endswith('/17'):
    sys.exit('ERROR: [twitter] 17: NSFW tweet requires authentication. Use --cookies')
if url.endswith('/3'):
    print('[download] ' + out + '/x.mp4 has already been downloaded'); finished(out + '/x.mp4'); sys.exit()
if url.split('/')[-1].startswith('4'):
    open(os.environ['FAKE_PID'], 'w').write(str(os.getpid())); time.sleep(30)
if url.endswith('/20'):
    import subprocess
    child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
    open(os.environ['FAKE_PID'], 'w').write(str(child.pid)); time.sleep(30)
if url.endswith('/18'):
    path = os.path.join(out, 'Café 日本 🎬 - 18.mp4'); os.makedirs(out, exist_ok=True); open(path, 'w').close(); finished(path); sys.exit()
if url.endswith('/19'):
    import ctypes
    sys.exit('ERROR: window %d' % ctypes.windll.kernel32.GetConsoleWindow())
if url.endswith('/5'):
    print('[download] ' + out + '/r.fhls-1.mp4 has already been downloaded'); finished(out + '/r.mp4'); sys.exit()
if url.endswith('/9'):
    finished(out + '/q - 1.mp4'); sys.exit('ERROR: No suitable extractor found for URL https://e.com')
if url.endswith('/10'):
    finished(out + '/q - 2.mp4'); sys.exit('ERROR: HTTP Error 404: Not Found\\nERROR: No suitable extractor found for URL https://e.com')
tries = open(os.environ['FAKE_LOG']).read().split().count(url)
if url.endswith('/11') and tries == 1:
    finished(out + '/one.mp4'); sys.exit('ERROR: Unable to download video data: HTTP Error 503: Unavailable')
if url.endswith('/11'):
    print('[download] ' + out + '/one.mp4 has already been downloaded'); finished(out + '/one.mp4'); sys.exit()
if url.endswith('/12'):
    sys.exit('ERROR: [twitter] 12: Read timed out.')
if url.endswith('/13'):
    print(sys.argv[[i for i, a in enumerate(sys.argv) if a == '--print' and sys.argv[i + 1].startswith('before_dl:')][0] + 1].split(':', 1)[1].split(' ')[0] + ' [1]', flush=True); finished(out + '/z.mp4'); sys.exit()
if url.split('/')[-1].startswith('77'):
    names = ['v #1.mp4', 'v #2.mp4'] if url.endswith(('/772', '/775')) else ['v.mp4']
    for n in names:
        path = os.path.join(out, url.split('/')[-1] + ' ' + n); os.makedirs(out, exist_ok=True)
        if os.path.exists(path):
            print('[download] ' + path + ' has already been downloaded')
        else:
            open(path, 'w').write(url + ' ' + n)
        finished(path)
    if url.endswith('/775') and tries > 1:
        sys.exit('ERROR: HTTP Error 404: Not Found')
    if url.endswith('/773'):
        print('[download] Title does not pass filter (!is_live), skipping ..')
    sys.exit()
if url.endswith('/16'):
    finished(out + '/q.mp4')
    sys.exit('ERROR: HTTP Error 404: Not Found\\n[download] Title does not pass filter (!is_live), skipping ..')
if url.endswith('/15'):
    assert sys.argv[sys.argv.index('--match-filters') + 1] == '!is_live'
    print('[download] Title does not pass filter (!is_live), skipping ..'); sys.exit()
if url.endswith('/14'):
    log = os.environ['FAKE_LOG'] + '.times'
    open(log, 'a').write('start\\n'); time.sleep(0.6); open(log, 'a').write('end\\n')
    finished(out + '/s.mp4'); sys.exit()
if url.endswith('/6'):
    finished(out + '/half.mp4'); sys.exit('ERROR: merge failed')
if url.endswith('/7'):
    for pct, fmt in (('60.0%', 'video'), ('55.0%', 'video'), ('10.0%', 'audio')):
        progress(pct, fmt)
    finished(out + '/m - 1.mp4'); finished(out + '/m - 2.mp4'); sys.exit()
progress(' 50.0%', 'video')
finished(out + '/a - 1.mp4')
'''

class UnitTest(unittest.TestCase):
    def test_a_video_is_on_record_before_it_is_called_saved(self):
        # Once it is, the tab may be closed or the next download may start, and either one relies on the record.
        with tempfile.TemporaryDirectory() as t:
            path, sent = os.path.join(t, 'a.mp4'), []
            open(path, 'w').close()
            def send(message):
                sent.append((message['state'], recall(t, '1')['whole']))
            with mock.patch.multiple('tapedeck', LOCKS=os.path.join(t, '.locks'), send=send, attempt=lambda *_: (0, [path], set(), [])):
                download({'id': '1', 'url': 'https://x.com/a/status/1'}, t)
            self.assertEqual(sent, [('saved', True)])

    def test_rejects_non_posts(self):
        for u in ['https://evil.com/a/status/1', 'file:///etc/passwd', '--exec=rm', 'https://x.com/a',
                  'https://x.com/a/status/1\n--exec=rm', None]:
            self.assertFalse(valid_url(u), u)
        self.assertTrue(valid_url('https://x.com/a/status/1'))

    def test_accepts_tiktok_and_instagram_posts_only(self):
        for u, post in [('https://www.tiktok.com/@some.one_1/video/698', 'tiktok:698'), ('https://vm.tiktok.com/ZMabc', 'tiktok:ZMabc'),
                        ('https://www.tiktok.com/t/ZTabc', 'tiktok:ZTabc'), ('https://www.instagram.com/reel/Ch-_8', 'instagram:Ch-_8'),
                        ('https://www.instagram.com/p/A', 'instagram:A'), ('https://x.com/a/status/12', '12')]:
            self.assertTrue(valid_url(u), u)
            self.assertEqual(post_id(u), post)
        for u in ['https://www.tiktok.com/@a', 'https://www.tiktok.com/@a/live', 'https://www.tiktok.com/music/x-1', 'https://www.instagram.com/a',
                  'https://www.instagram.com/stories/a/1', 'https://www.instagram.com/p/A/../../x', 'https://www.tiktok.com.evil.io/@a/video/1',
                  'https://www.instagram.com/p/A\n--exec=rm', 'http://www.instagram.com/p/A', 'https://www.youtube.com/watch?v=1', 'https://www.youtube.com/watch?v=aqz-KE-bpKQ&list=PL1', 'https://www.youtube.com/watch?v=aqz-KE-bpKQ2',
                  'https://youtu.be/aqz-KE-bpKQ', 'https://www.youtube.com/@Blender', 'https://www.youtube.com/watch?v=videoseries', 'https://www.youtube.com/watch?v=live_stream', 'https://www.youtube.com/watch?v=aqz-KE-bpK\u00e9']:
            self.assertFalse(valid_url(u), u)

    def test_does_not_suggest_the_chrome_login_when_it_is_already_on(self):
        said = 'ERROR: [Instagram] A: Requested content is not available, rate-limit reached or login required. Use --cookies'
        self.assertIn('Switch on', classify(said))
        self.assertNotIn('Switch on', classify(said, use_cookies=True))
        self.assertIn('Chrome login', classify(said, use_cookies=True))

    def test_short_links_are_followed_to_the_video(self):
        for leads_to, url in [('https://www.tiktok.com/@some.one/video/77?_r=1', 'https://www.tiktok.com/@some.one/video/77'),
                              ('https://www.tiktok.com/@/video/77?_r=1', 'https://www.tiktok.com/@/video/77'),
                              ('https://m.tiktok.com/v/77.html?x=1', 'https://www.tiktok.com/@/video/77')]:
            with mock.patch('tapedeck.redirect_of', return_value=leads_to):
                self.assertEqual(full_link('https://vm.tiktok.com/ZMabc'), url)
                self.assertEqual(full_link('https://www.tiktok.com/t/ZMabc'), url)
                self.assertTrue(valid_url(url))
        for leads_to in ['', 'https://www.tiktok.com/?_r=1', 'https://evil.io/@a/video/77', 'https://evil.io/?u=https://www.tiktok.com/@a/video/77']:
            with mock.patch('tapedeck.redirect_of', return_value=leads_to):
                self.assertEqual(full_link('https://vm.tiktok.com/ZMabc'), 'https://vm.tiktok.com/ZMabc', leads_to)
        with mock.patch('tapedeck.redirect_of', side_effect=AssertionError('asked')):
            for url in ['https://www.tiktok.com/@a/video/7', 'https://x.com/a/status/1', 'https://www.instagram.com/p/A']:
                self.assertEqual(full_link(url), url)

    def site(self, answer):
        """A local web server that answers one request, and a patch that makes the helper use it."""
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_HEAD(self):
                answer(self)
            def log_message(self, *_):
                pass
        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close); self.addCleanup(server.shutdown)
        return mock.patch('http.client.HTTPSConnection', lambda host, **k: http.client.HTTPConnection('127.0.0.1', server.server_port, **k))

    def test_asks_the_site_where_a_short_link_leads(self):
        def moved(request):
            request.send_response(301); request.send_header('Location', f'https://www.tiktok.com/@a/video/77?from={request.path}'); request.end_headers()
        with self.site(moved):
            self.assertEqual(redirect_of('https://vm.tiktok.com/ZMabc'), 'https://www.tiktok.com/@a/video/77?from=/ZMabc')
        def plain(request):
            request.send_response(200); request.end_headers()
        with self.site(plain):
            self.assertEqual(redirect_of('https://vm.tiktok.com/ZMabc'), '')
        for problem in (OSError('offline'), http.client.BadStatusLine('x')):
            with mock.patch('http.client.HTTPSConnection', side_effect=problem):
                self.assertEqual(redirect_of('https://vm.tiktok.com/ZMabc'), '')

    def test_a_silent_site_does_not_hold_up_a_short_link(self):
        with self.site(lambda request: time.sleep(5)), mock.patch('tapedeck.FOLLOW_SECONDS', 0.3):
            start = time.time()
            self.assertEqual(full_link('https://vm.tiktok.com/ZMabc'), 'https://vm.tiktok.com/ZMabc')
            self.assertLess(time.time() - start, 2)

    def test_a_site_with_many_silent_addresses_does_not_either(self):
        with mock.patch('tapedeck.redirect_of', side_effect=lambda url: time.sleep(3) or ''), mock.patch('tapedeck.FOLLOW_SECONDS', 0.3):
            start = time.time()
            self.assertEqual(full_link('https://vm.tiktok.com/ZMabc'), 'https://vm.tiktok.com/ZMabc')
            self.assertLess(time.time() - start, 2)

    def test_a_short_link_saved_before_it_could_be_followed_is_not_saved_again(self):
        def attempt(url, out_dir, *_):
            path = os.path.join(out_dir, 'a - 77.mp4'); open(path, 'w').close()
            return 0, [path], set(), []
        with tempfile.TemporaryDirectory() as d, mock.patch('tapedeck.send') as send, mock.patch('tapedeck.attempt', side_effect=attempt) as tries, \
                mock.patch('tapedeck.LOCKS', os.path.join(d, '.locks')):
            for leads_to in ('', 'https://www.tiktok.com/@a/video/77', 'https://www.tiktok.com/@a/video/77'):
                with mock.patch('tapedeck.redirect_of', return_value=leads_to):
                    download({'id': '1', 'url': 'https://vm.tiktok.com/ZMa', 'name': 'Birthday' if not leads_to else None}, d, False)
            self.assertEqual(tries.call_count, 1)
            self.assertEqual(send.call_args[0][0]['files'], [os.path.join(d, 'Birthday.mp4')])
            self.assertEqual([n for n in os.listdir(d) if n.endswith('.mp4')], ['Birthday.mp4'])
            with mock.patch('tapedeck.redirect_of', side_effect=AssertionError('asked')):  # the full link finds it too
                download({'id': '2', 'url': 'https://www.tiktok.com/@a/video/77'}, d, False)
            self.assertEqual(tries.call_count, 1)

    def test_two_short_links_to_one_video_save_it_once(self):
        def attempt(url, out_dir, *_):
            path = os.path.join(out_dir, 'a - 77.mp4')
            open(path, 'w').close()
            return 0, [path], set(), []
        with tempfile.TemporaryDirectory() as d, mock.patch('tapedeck.send') as send, mock.patch('tapedeck.attempt', side_effect=attempt) as tries, \
                mock.patch('tapedeck.LOCKS', os.path.join(d, '.locks')), mock.patch('tapedeck.redirect_of', return_value='https://www.tiktok.com/@a/video/77'):
            for code in ('ZMa', 'ZMb'):
                download({'id': code, 'url': f'https://vm.tiktok.com/{code}'}, d, False)
        self.assertEqual(tries.call_count, 1)
        last = send.call_args[0][0]
        self.assertEqual((last['id'], last['state']), ('ZMb', 'skipped'))

    def test_each_site_stays_on_its_own_extractors(self):
        def after(flag, url):
            a = build_args(url, '/tmp/o')
            return a[a.index(flag) + 1]
        self.assertEqual(after('--use-extractors', 'https://vm.tiktok.com/ZMabc'), 'TikTok,vm.tiktok')  # not tiktok:user: a whole account
        self.assertEqual(after('--use-extractors', 'https://www.instagram.com/p/A'), 'Instagram')
        # The same handle and link id a person would recognise, whichever field each site puts them in.
        self.assertTrue(after('-o', 'https://vm.tiktok.com/ZMabc').startswith('%(uploader,channel|TikTok)s - %(id)s'))
        self.assertTrue(after('-o', 'https://www.instagram.com/p/A').startswith('%(channel,uploader|Instagram)s - %(playlist_id,id)s'))

    YOUTUBE = 'https://www.youtube.com/watch?v=aqz-KE-bpKQ'

    def test_youtube_is_saved_in_1080p_unless_the_best_is_wanted(self):
        self.assertEqual(post_id(self.YOUTUBE), 'youtube:aqz-KE-bpKQ')
        usual, best = build_args(self.YOUTUBE, '/tmp/o'), build_args(self.YOUTUBE, '/tmp/o', best=True)
        for a in (usual, best):
            self.assertEqual(a[a.index('--use-extractors') + 1], 'youtube')  # not youtube:tab: a whole channel
            self.assertEqual(a[a.index('--parse-metadata') + 1], 'title:%(description)s')
            self.assertEqual([a[i + 1] for i, x in enumerate(a) if x == '-f'], ['bv*[format_id!*=-sr]+ba/b[format_id!*=-sr]'])  # not what AI made larger
            self.assertEqual(a[-2:], ['--', self.YOUTUBE])
        self.assertEqual(usual[usual.index('-S') + 1], 'res:1080,vcodec:h264,acodec:aac')
        self.assertNotIn('-S', best)
        names = [a[a.index('-o') + 1] for a in (usual, best)]
        self.assertEqual(names[0], '%(channel|YouTube).40B - %(title|video).80B [%(id)s]%(playlist_index& #{}|)s.%(ext)s')
        self.assertNotEqual(*names)  # or yt-dlp would take one for the other
        for url in ('https://x.com/a/status/1', 'https://vm.tiktok.com/ZMabc', 'https://www.instagram.com/p/A'):
            self.assertEqual(build_args(url, '/tmp/o', best=True), build_args(url, '/tmp/o'))
            for option in ('-S', '--replace-in-metadata'):
                self.assertNotIn(option, build_args(url, '/tmp/o'))

    def test_the_two_qualities_of_a_video_are_kept_apart(self):
        made = []
        def attempt(url, out_dir, login, status, best=False):
            made.append(best)
            path = os.path.join(out_dir, 'best.webm' if best else 'usual.mp4')
            open(path, 'w').close()
            return 0, [path], set(), []
        with tempfile.TemporaryDirectory() as d, mock.patch('tapedeck.attempt', attempt), mock.patch('tapedeck.send') as send, mock.patch('tapedeck.LOCKS', os.path.join(d, '.locks')):
            said = []
            for best in (False, True, True, False):
                download({'id': '1', 'url': self.YOUTUBE}, d, None, best)
                last = send.call_args[0][0]
                said.append((last['state'], os.path.basename(last['files'][0])))
            download({'id': '2', 'url': 'https://x.com/a/status/1'}, d, None, False)
            download({'id': '2', 'url': 'https://x.com/a/status/1'}, d, None, True)
            self.assertEqual(send.call_args[0][0]['state'], 'skipped')  # the other sites have one quality: the best
        self.assertEqual(said, [('saved', 'usual.mp4'), ('saved', 'best.webm'), ('skipped', 'best.webm'), ('skipped', 'usual.mp4')])
        self.assertEqual(made, [False, True, False])

    def test_youtubes_robot_check_gets_a_second_try(self):
        bot, captcha = ('ERROR: [youtube] aqz-KE-bpKQ: ' + said for said in (
            'Sign in to confirm you\u2019re not a bot. Use --cookies-from-browser or --cookies for the authentication.',
            'Video unavailable. YouTube is requiring a captcha challenge before playback'))
        for said, second, state in ((bot, (0, ['/d/a.mp4'], set(), []), 'saved'), (bot, (1, [], set(), [bot]), 'failed'), (captcha, (1, [], set(), [captcha]), 'failed')):
            with tempfile.TemporaryDirectory() as d, mock.patch('tapedeck.attempt', side_effect=[(1, [], set(), [said]), second]) as tries, \
                    mock.patch('tapedeck.send') as send, mock.patch('tapedeck.LOCKS', os.path.join(d, '.locks')), mock.patch('tapedeck.RETRY_SECONDS', 0):
                download({'id': '1', 'url': self.YOUTUBE}, d, best=True)
            self.assertEqual(([call.args[4] for call in tries.call_args_list], send.call_args[0][0]['state']), ([True, True], state))

    def test_reasons_from_youtube(self):
        def why(text, login=None):
            return classify('ERROR: ' + text, login)
        hint = ' Use --cookies-from-browser or --cookies for the authentication. See  https://github.com/yt-dlp/yt-dlp/wiki/FAQ  for how to manually pass cookies'
        for said, reason in (('Sign in to confirm your age. This video may be inappropriate for some users.' + hint, 'age-restricted'),
                             ('Sign in to confirm you\u2019re not a bot.' + hint, 'robot'),
                             ("Private video. Sign in if you've been granted access to this video." + hint, 'private'),
                             ('This video is private. If the owner of this video has granted you access, please sign in.' + hint, 'private'),
                             ("Join this channel to get access to members-only content like this video, and other exclusive perks.", 'members'),
                             ('This video is unavailable', 'removed'),
                             ('Video unavailable. The uploader has not made this video available in your country', 'country'),
                             ("Video unavailable. This content isn't available, try again later. The current session has been rate-limited by YouTube for up to an hour.", 'an hour'),
                             ('Premieres in 2 hours', 'not started'), ('This live event will begin in 3 days.', 'not started'),
                             ('Requested format is not available. Use --list-formats for a list of available formats', 'did not hand over'),
                             ('No video formats found!; please report this issue on  https://github.com/yt-dlp/yt-dlp/issues', 'did not hand over'),
                             ('The following content is not available on this app. Watch on the latest version of YouTube.', 'did not hand over'),
                             ('Video unavailable. YouTube is requiring a captcha challenge before playback', 'robot'),
                             ('Please sign in.' + hint, "wants a login for this video, so it can't be saved"),
                             ('Unable to download API page: HTTP Error 403: Forbidden (caused by <HTTPError 403: Forbidden>)', 'the site refused to show this post'),
                             ('Unable to download API page: HTTP Error 429: Too Many Requests (caused by <HTTPError 429: Too Many Requests>)', 'an hour'),
                             ('Failed to extract any player response; please report this issue on  https://github.com/yt-dlp/yt-dlp/issues?q= , filling out the '
                              'appropriate issue template. Confirm you are on the latest version using  yt-dlp -U', 'did not hand over'),
                             ('All player responses are invalid. Your IP is likely being blocked by Youtube', 'an hour'),
                             ('All player responses are invalid.', 'did not hand over'),
                             ('Unable to download API page: HTTP Error 503: Service Unavailable (caused by <HTTPError 503: Service Unavailable>)', 'did not hand over'),
                             ('Unable to download webpage: HTTP Error 500: Internal Server Error (caused by <HTTPError 500: Internal Server Error>)', 'did not hand over'),
                             ("Unable to download API page: HTTPSConnection(host='www.youtube.com', port=443): Failed to resolve 'www.youtube.com' "
                              '([Errno 8] nodename nor servname provided, or not known)', 'could not reach youtube'),
                             *(('Unable to download API page: ' + problem, 'could not reach youtube') for problem in (
                                 '[Errno 8] nodename nor servname provided, or not known', '[Errno -3] Temporary failure in name resolution', '[Errno 11001] getaddrinfo failed',
                                 "Failed to resolve 'www.youtube.com' ([Errno -2] Name or service not known)", '[Errno 51] Network is unreachable', 'Read timed out. (read timeout=20.0)',
                                 '[Errno 61] Connection refused', "('Connection aborted.', ConnectionResetError(54, 'Connection reset by peer'))", '[Errno 65] No route to host',
                                 "('Connection aborted.', RemoteDisconnected('Remote end closed connection without response'))",
                                 'Failed to perform, curl: (6) Could not resolve host: www.youtube.com',
                                 '[WinError 10061] No connection could be made because the target machine actively refused it',
                                 '[SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred in violation of protocol (_ssl.c:1028)',
                                 '[WinError 10053] An established connection was aborted by the software in your host machine',
                                 '[WinError 10054] An existing connection was forcibly closed by the remote host'))):
            for login in (None, True, False):
                with self.subTest(said, login=login):
                    got = why('[youtube] aqz-KE-bpKQ: ' + said, login)
                    self.assertIn(reason, got.lower())
                    self.assertNotIn('Chrome login', got)
                    self.assertNotIn('--', got)
                    self.assertEqual('private' in got, reason in ('private', 'members'), got)
        self.assertEqual(why('[youtube] aqz-KE-bpKQ: Something new'), 'Something new')
        self.assertIn('refused', why('unable to download video data: HTTP Error 403: Forbidden'))

    def test_no_login_goes_to_youtube_and_none_is_suggested(self):
        cookies = [{'domain': d, 'name': 'SID', 'value': 'v', 'path': '/', 'secure': True} for d in ('.youtube.com', '.google.com', '.x.com')]
        self.assertIsNone(self.login(self.YOUTUBE, cookies))
        for said in ('ERROR: unable to download video data: HTTP Error 403: Forbidden', 'ERROR: [youtube] aqz-KE-bpKQ: No video formats found!'):
            for given in (None, cookies):
                with tempfile.TemporaryDirectory() as d, mock.patch('tapedeck.attempt', return_value=(1, [], set(), [said])), mock.patch('tapedeck.send') as send, \
                        mock.patch('tapedeck.LOCKS', os.path.join(d, '.locks')):
                    download({'id': '1', 'url': self.YOUTUBE}, d, given)
                self.assertEqual(send.call_args[0][0]['state'], 'failed')
                self.assertNotIn('Chrome login', send.call_args[0][0]['error'])

    def test_reasons_from_tiktok_and_instagram(self):
        self.assertEqual(classify('ERROR: [Instagram] A: There is no video in this post'), 'No video in this post')
        self.assertEqual(classify('ERROR: [TikTok] 1: Requested format is not available. Use --list-formats for a list of available formats'), 'No video in this post')
        self.assertIn('does not lead to a video', classify('ERROR: No suitable extractor found for URL https://www.tiktok.com/?_r=1'))
        # yt-dlp says this for removed and private posts too, so the message must not blame the connection alone.
        blocked = classify('ERROR: [TikTok] 1: Your IP address is blocked from accessing this post')
        self.assertIn('removed', blocked)
        self.assertIn('private', blocked)
        self.assertIn('connection', blocked)
        self.assertIn('needs a login', classify('ERROR: [Instagram] A: This content is unreachable. Use --cookies, --cookies-from-browser, --username and --password to log in'))
        self.assertIn(INSTALL_AGAIN, classify('ERROR: No module named expat; use SimpleXMLTreeBuilder instead'))

    def test_args(self):
        a = build_args('https://x.com/a/status/1', '/tmp/o')
        self.assertEqual(a[-2:], ['--', 'https://x.com/a/status/1'])
        self.assertIn('%(uploader_id)s - %(display_id)s%(playlist_index& #{}|)s.%(ext)s', a)
        self.assertFalse([x for x in a if 'cookies' in x])
        a = build_args('https://x.com/a/status/1', '/tmp/o', '/app/login')
        self.assertEqual(a[a.index('--cookies') + 1], '/app/login')
        self.assertEqual(a[-2:], ['--', 'https://x.com/a/status/1'])

    COOKIES = [{'domain': '.x.com', 'name': 'auth', 'value': 'secret-x', 'path': '/', 'secure': True, 'expirationDate': 4102444800.5},
               {'domain': 'x.com', 'name': 'here', 'value': 'only', 'path': '/a', 'secure': False},
               {'domain': '.www.tiktok.com', 'name': 'sid', 'value': 'secret-t', 'path': '/', 'secure': True}]

    def login(self, url, cookies):
        """What yt-dlp would read from the login file for this link: {(domain, name): cookie}."""
        with tempfile.TemporaryDirectory() as d, mock.patch('tapedeck.LOGINS', os.path.join(d, '.logins')):
            path = write_login(url, cookies)
            if not path:
                return None
            if not WINDOWS:  # there, the folder's own permissions keep other people out
                self.assertEqual((os.stat(path).st_mode & 0o777, os.stat(os.path.dirname(path)).st_mode & 0o777), (0o600, 0o700))
            jar = http.cookiejar.MozillaCookieJar()
            jar.load(path, ignore_discard=True, ignore_expires=True)
            return {(c.domain, c.name): c for c in jar}

    def test_only_the_login_of_the_site_being_saved_is_used(self):
        got = self.login('https://x.com/a/status/1', self.COOKIES)
        self.assertEqual(sorted(got), [('.x.com', 'auth'), ('x.com', 'here')])
        auth = got['.x.com', 'auth']
        self.assertEqual((auth.value, auth.path, auth.secure, auth.expires), ('secret-x', '/', True, 4102444800))
        self.assertEqual(sorted(self.login('https://vm.tiktok.com/ZMa', self.COOKIES)), [('.www.tiktok.com', 'sid')])
        self.assertIsNone(self.login('https://www.instagram.com/p/A', self.COOKIES))

    def test_odd_login_details_are_left_out(self):
        bad = [{'domain': '.evilx.com'}, {'domain': '.x.com.evil.io'}, {'value': 'a\tb'}, {'value': 'a\n.x.com\tTRUE\t/\tTRUE\t0\tb\tc'}, {'name': ''},
               {'name': 7}, {'path': None}, {'expirationDate': 'soon'}, {'domain': 7},
               {'value': '\U0001f36a'}, {'value': '\ud800'}, {'expirationDate': float('inf')}, {'expirationDate': float('nan')}]
        cookies = [{'domain': '.x.com', 'name': f'n{i}', 'value': 'v', 'path': '/', 'secure': True, **b} for i, b in enumerate(bad)]
        self.assertEqual(list(self.login('https://x.com/a/status/1', cookies + ['x', None, self.COOKIES[0]])), [('.x.com', 'auth')])
        for cookies in (None, 'x', {}, []):
            self.assertIsNone(self.login('https://x.com/a/status/1', cookies))

    def test_the_login_is_deleted_after_each_video(self):
        for outcome in ('saved', 'failed', 'broken'):
            seen = []
            def attempt(url, out_dir, login, *_):
                with open(login) as f:
                    seen.append((login, 'secret-x' in f.read()))
                if outcome == 'broken':
                    raise ValueError
                return (0, [os.path.join(out_dir, 'a.mp4')], set(), []) if outcome == 'saved' else (1, [], set(), ['ERROR: HTTP Error 403: Forbidden'])
            with self.subTest(outcome), tempfile.TemporaryDirectory() as d, mock.patch('tapedeck.send') as send, mock.patch('tapedeck.attempt', side_effect=attempt), \
                    mock.patch('tapedeck.LOCKS', os.path.join(d, '.locks')), mock.patch('tapedeck.LOGINS', os.path.join(d, '.logins')):
                download({'id': '1', 'url': 'https://x.com/a/status/1'}, d, self.COOKIES)
                self.assertEqual([had for _, had in seen], [True])
                self.assertEqual(os.listdir(os.path.join(d, '.logins')), [])
                if outcome == 'failed':
                    self.assertIn('even with your Chrome login', send.call_args[0][0]['error'])

    def test_a_login_left_by_a_crash_is_deleted(self):
        with tempfile.TemporaryDirectory() as d, mock.patch('tapedeck.LOGINS', d):
            for name, age in (('old', 120), ('new', 0)):
                path = os.path.join(d, name); open(path, 'w').close()
                os.utime(path, (time.time() - age,) * 2)
            clear_old_logins()
            self.assertEqual(os.listdir(d), ['new'])  # yt-dlp may be about to read it

    def test_a_login_left_just_before_the_start_is_deleted_soon_after(self):
        with tempfile.TemporaryDirectory() as d, mock.patch('tapedeck.LOGINS', d), mock.patch('tapedeck.LOGIN_SECONDS', 0.3):
            ours = os.path.join(d, 'ours')
            for path in (os.path.join(d, 'left'), ours):
                open(path, 'w').close()
            with mock.patch('tapedeck.logins', {ours}):  # the retry may still need it
                clear_old_logins()
                self.assertEqual(len(os.listdir(d)), 2)
                for _ in range(60):
                    if len(os.listdir(d)) == 1:
                        break
                    time.sleep(0.05)
                self.assertEqual(os.listdir(d), ['ours'])
            clear_old_logins()  # leaves nothing waiting for the next test

    def test_starting_the_helper_deletes_a_login_left_by_a_crash(self):
        with tempfile.TemporaryDirectory() as d:
            left = os.path.join(d, '.logins', 'left')
            os.mkdir(os.path.dirname(left)); open(left, 'w').close(); os.utime(left, (time.time() - 120,) * 2)
            subprocess.run([sys.executable, HOST], stdin=subprocess.DEVNULL, env={**os.environ, 'TAPEDECK': d}, timeout=30)
            self.assertEqual(os.listdir(os.path.dirname(left)), [])

    def test_the_second_try_has_the_login_too(self):
        seen = []
        def attempt(url, out_dir, login, *_):
            with open(login) as f:
                seen.append('secret-x' in f.read())
            os.remove(login)  # another tab's helper may have cleared it after a minute
            return 1, [], set(), ['ERROR: Connection reset']
        with tempfile.TemporaryDirectory() as d, mock.patch('tapedeck.send'), mock.patch('tapedeck.attempt', side_effect=attempt), mock.patch('tapedeck.RETRY_SECONDS', 0), \
                mock.patch('tapedeck.LOCKS', os.path.join(d, '.locks')), mock.patch('tapedeck.LOGINS', os.path.join(d, '.logins')):
            download({'id': '1', 'url': 'https://x.com/a/status/1'}, d, self.COOKIES)
            self.assertEqual(os.listdir(os.path.join(d, '.logins')), [])
        self.assertEqual(seen, [True, True])

    def test_a_login_that_cannot_be_written_is_explained_and_leaves_nothing(self):
        with tempfile.TemporaryDirectory() as d, mock.patch('tapedeck.send') as send, mock.patch('tapedeck.attempt') as tries, \
                mock.patch('tapedeck.LOCKS', os.path.join(d, '.locks')), mock.patch('tapedeck.LOGINS', os.path.join(d, '.logins')):
            full = mock.Mock(side_effect=OSError(28, 'No space left on device'))
            real = os.fdopen
            def fdopen(fd, *a, **k):
                f = real(fd, *a, **k)
                return mock.MagicMock(__enter__=lambda _: mock.Mock(write=full), __exit__=lambda *_: f.close()) if k.get('encoding') else f
            with mock.patch('os.fdopen', fdopen):
                download({'id': '1', 'url': 'https://x.com/a/status/1'}, d, self.COOKIES)
            self.assertEqual(os.listdir(os.path.join(d, '.logins')), [])
            self.assertEqual(tries.call_count, 0)
            self.assertIn('login', send.call_args[0][0]['error'])
            self.assertIn('space', send.call_args[0][0]['error'])

    def test_a_login_that_is_still_open_is_deleted_once_it_is_closed(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'login'); opened = open(path, 'w')
            closing = threading.Timer(0.3, opened.close); closing.start(); self.addCleanup(closing.join)
            really = os.remove
            def windows(p):
                if not opened.closed:
                    raise PermissionError(13, 'in use')
                really(p)
            with mock.patch('os.remove', windows):
                delete_login(path)
            self.assertEqual(os.listdir(d), [])

    def test_reasons(self):
        self.assertEqual(classify('ERROR: No video could be found in this tweet'), 'No video in this post')
        self.assertIn('Use my Chrome login', classify('ERROR: NSFW tweet requires authentication'))
        self.assertIn('refused', classify('ERROR: [TikTok] 1: Unable to download webpage: HTTP Error 403: Forbidden (caused by <HTTPError 403: Forbidden>)'))
        self.assertEqual(classify('x\nERROR: something odd'), 'something odd')

    def test_reasons_from_real_yt_dlp_output(self):
        hint = ' Use --cookies, --cookies-from-browser, --username and --password to log in.'
        login = 'ERROR: [twitter] 1: NSFW tweet requires authentication.' + hint
        self.assertIn('needs a login', classify(login))
        self.assertEqual(classify('ERROR: [twitter] 2: No video could be found in this tweet'), 'No video in this post')
        self.assertEqual(classify('ERROR: [twitter] 3: No video formats found!; please report this issue on x'), 'No video in this post')
        self.assertIn('HTTP Error 404', classify('[twitter] Extracting loginov/status/1\nERROR: HTTP Error 404: Not Found'))

    def test_stays_on_x(self):
        a = build_args('https://x.com/a/status/1', '/tmp/o')
        self.assertEqual(a[a.index('--use-extractors') + 1], 'twitter,twitter:(?!shortener).*')
        self.assertEqual(classify('ERROR: No suitable extractor found for URL https://e.com'), 'No video in this post')

    def test_a_second_signal_during_shutdown_does_not_hang(self):
        code = 'import tapedeck as h\nwith h.proc_lock: h.shutdown()'
        subprocess.run([sys.executable, '-c', code], cwd=os.path.join(ROOT, 'helper'), timeout=5, check=True)

    def test_a_name_is_used_on_drives_without_hard_links(self):
        with tempfile.TemporaryDirectory() as d, mock.patch('os.link', side_effect=OSError('not supported')):
            path = os.path.join(d, 'a.mp4'); open(path, 'w').close()
            self.assertEqual(rename([path], 'Holiday'), [os.path.join(d, 'Holiday.mp4')])
            self.assertEqual(os.listdir(d), ['Holiday.mp4'])

    def test_a_taken_name_is_safe_on_drives_without_hard_links(self):
        with tempfile.TemporaryDirectory() as d, mock.patch('os.link', side_effect=OSError('not supported')):
            for name in ('a.mp4', 'Holiday.mp4'):
                with open(os.path.join(d, name), 'w') as f:
                    f.write(name)
            self.assertEqual(os.path.basename(rename([os.path.join(d, 'a.mp4')], 'Holiday')[0]), 'Holiday (2).mp4')
            with open(os.path.join(d, 'Holiday.mp4')) as f:
                self.assertEqual(f.read(), 'Holiday.mp4')

    def test_a_shortcut_to_a_video_never_replaces_it(self):
        with tempfile.TemporaryDirectory() as d:
            real, link = os.path.join(d, 'Holiday.mp4'), os.path.join(d, 'a - 50.mp4')
            with open(real, 'w') as f:
                f.write('video')
            symlink('Holiday.mp4', link)
            rename([link], 'Holiday')
            with open(real) as f:
                self.assertEqual(f.read(), 'video')

    def test_a_long_name_keeps_one_extension(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'a.mp4'); open(path, 'w').close()
            name = os.path.basename(rename([path], safe_name('あ' * 59 + '.mp4'))[0])
            self.assertEqual(name, 'あ' * 59 + '.mp4')
            self.assertLess(len(os.path.basename(rename([os.path.join(d, name)], safe_name('あ' * 100))[0]).encode()), 200)

    def test_an_ending_typed_in_the_name_is_not_kept_beside_the_real_one(self):
        with tempfile.TemporaryDirectory() as d:
            for typed, ext, name in (('clip.mp4', '.webm', 'clip.webm'), ('clip .WebM', '.mp4', 'clip.mp4'), ('clip.m4a', '.mp4', 'clip (2).mp4'), ('v1.2', '.webm', 'v1.2.webm'), ('.mp4', '.webm', 'x.webm')):
                path = os.path.join(d, 'x' + ext)
                open(path, 'w').close()
                self.assertEqual([os.path.basename(f) for f in rename([path], typed)], [name], typed)

    def test_many_renames_to_one_name_lose_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            paths = [os.path.join(d, 'v%d.mp4' % n) for n in range(30)]
            for p in paths:
                with open(p, 'w') as f:
                    f.write(p)
            threads = [threading.Thread(target=rename, args=([p], 'same')) for p in paths]
            for x in threads:
                x.start()
            for x in threads:
                x.join()
            found = [open(os.path.join(d, n)).read() for n in os.listdir(d)]
            self.assertEqual(sorted(found), sorted(paths))

    def test_changing_only_the_case_of_a_name_adds_no_number(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'holiday.mp4'); open(path, 'w').close()
            self.assertEqual(os.path.basename(rename([path], 'Holiday')[0]), 'Holiday.mp4')
            self.assertEqual(os.listdir(d), ['Holiday.mp4'])

    def test_names_windows_gives_to_devices_are_changed_everywhere(self):
        for name, used in [('CON', '_CON'), ('nul.mp4', '_nul.mp4'), ('Com1 .backup', '_Com1 .backup'), ('LPT\u00b9', '_LPT\u00b9'),
                           ('Conference', 'Conference'), ('my con', 'my con'), ('com', 'com'), ('COM10', 'COM10')]:
            self.assertEqual(safe_name(name), used)

    def test_dots_and_spaces_at_the_ends_of_a_name_are_dropped_everywhere(self):
        for name, used in [('Wait...', 'Wait'), (' a. . ', 'a'), ('.\u3000.hidden', 'hidden'), ('...', ''), ('v1.5 final', 'v1.5 final')]:
            self.assertEqual(safe_name(name), used)

    def test_characters_only_windows_forbids_are_dropped_only_there(self):
        for windows, used in [(True, 'Who won   A B'), (False, 'Who won? "A|B"*')]:
            with mock.patch('tapedeck.WINDOWS', windows):
                self.assertEqual(safe_name('Who won? "A|B"*'), used)
                self.assertEqual(safe_name('a<b>c:d'), 'a b c d' if windows else 'a<b>c d')

    def test_only_a_bare_file_name_is_plain(self):
        for name in ('a.mp4', 'Café 日本 🎬.mp4', 'a #1.mp4', '.saved.jsonl', 'a..b.mp4'):
            self.assertTrue(plain_name(name), name)
        for name in ('', '.', '..', '../a.mp4', 'b/a.mp4', '/a.mp4', '..\\a.mp4', 'b\\a.mp4', '\\\\pc\\b\\a.mp4', 'C:\\a.mp4', 'C:a.mp4',
                     'a.mp4:b.mp4', 'a\x00.mp4', None, 7, ['a.mp4']):
            self.assertFalse(plain_name(name), name)

    def test_linux_says_where_downloads_go(self):
        with tempfile.TemporaryDirectory() as home:
            usual = os.path.join(home, 'Downloads')
            for said, used in [(home + '/Téléchargements', home + '/Téléchargements'), (home, usual), (home + '/', usual), ('', usual), ('Downloads', usual)]:
                with mock.patch('tapedeck.WINDOWS', False), mock.patch('sys.platform', 'linux'), mock.patch.dict(os.environ, HOME=home, USERPROFILE=home), \
                        mock.patch('subprocess.run', return_value=mock.Mock(stdout=os.fsencode(said + '\n'))) as run:
                    self.assertEqual(downloads_folder(), used)
                self.assertEqual(run.call_args[0][0], ['xdg-user-dir', 'DOWNLOAD'])
                self.assertEqual(run.call_args[1]['stdin'], subprocess.DEVNULL)  # ours is the line to Chrome
            for problem in (FileNotFoundError(), subprocess.TimeoutExpired('xdg-user-dir', 5)):
                with mock.patch('tapedeck.WINDOWS', False), mock.patch('sys.platform', 'linux'), mock.patch.dict(os.environ, HOME=home, USERPROFILE=home), \
                        mock.patch('subprocess.run', side_effect=problem):
                    self.assertEqual(downloads_folder(), usual)

    @on_windows
    def test_windows_says_where_downloads_go(self):
        self.assertEqual(downloads_folder().lower(), os.path.expanduser(r'~\Downloads').lower())
        with downloads_moved() as moved:
            asked = subprocess.run([sys.executable, '-X', 'utf8', '-c', 'import tapedeck; print(tapedeck.downloads_folder())'],
                                   cwd=os.path.join(ROOT, 'helper'), capture_output=True, encoding='utf-8', check=True).stdout.strip()
            self.assertEqual(asked, moved)

    @on_windows
    def test_windows_opens_only_the_videos_folder(self):
        with tempfile.TemporaryDirectory() as d, mock.patch('os.startfile') as opened:
            open_folder(os.path.join(d, 'out'))
            opened.assert_called_once_with(os.path.join(d, 'out'))
            self.assertTrue(os.path.isdir(os.path.join(d, 'out')))

    @on_windows
    def test_a_long_name_in_a_deep_folder_still_fits_in_a_windows_path(self):
        with tempfile.TemporaryDirectory() as d:
            folder = os.path.join(d, 'f' * (200 - len(d))); os.mkdir(folder)
            paths = [os.path.join(folder, n) for n in ('a.mp4', 'b.mp4')]
            for path in paths:
                open(path, 'w').close()
            for name in ('x' * 180, '🎬' * 45):
                paths = rename(paths, name)
                for path in paths:
                    self.assertTrue(os.path.exists(path))
                    self.assertTrue(os.path.basename(path).startswith(name[:5]), path)
                    self.assertLess(len(path.encode('utf-16-le')) // 2, 260)

    def test_records_written_at_the_same_moment_are_all_kept(self):
        with tempfile.TemporaryDirectory() as d:
            def write(n):
                for i in range(200):
                    remember(d, f'{n}-{i}', ['a.mp4'], ['a.mp4'], '', {})
            threads = [threading.Thread(target=write, args=(n,)) for n in range(4)]
            for x in threads:
                x.start()
            for x in threads:
                x.join()
            with open(os.path.join(d, '.saved.jsonl'), encoding='utf-8') as f:
                posts = [json.loads(line)['id'] for line in f if line.strip()]
            self.assertEqual(len(set(posts)), 800)

    def test_tabs_that_save_at_the_same_moment_lose_no_record(self):
        code = ("import sys; from tapedeck import remember; print(1, flush=True); sys.stdin.readline()\n"
                "for i in range(50): remember(sys.argv[1], f'{sys.argv[2]}-{i}', ['a.mp4'], ['a.mp4'], '', {})")
        with tempfile.TemporaryDirectory() as d:
            tabs = [subprocess.Popen([sys.executable, '-c', code, d, str(n)], cwd=os.path.join(ROOT, 'helper'), env={**os.environ, 'TAPEDECK': d},
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE) for n in range(4)]
            for tab in tabs:
                tab.stdout.readline()
            for tab in tabs:
                tab.stdin.write(b'\n'); tab.stdin.flush()
            for tab in tabs:
                tab.communicate(timeout=60)
            with open(os.path.join(d, '.saved.jsonl'), encoding='utf-8') as f:
                posts = [json.loads(line)['id'] for line in f if line.strip()]
        self.assertEqual(len(set(posts)), 200)

    def test_a_missing_yt_dlp_says_what_to_do(self):
        with tempfile.TemporaryDirectory() as d, mock.patch('tapedeck.send') as send, mock.patch('tapedeck.LOCKS', os.path.join(d, '.locks')), \
                mock.patch.dict(os.environ, PATH=d):
            download({'id': '1', 'url': 'https://x.com/a/status/1'}, d, False)
        self.assertEqual(send.call_args[0][0]['error'], f'yt-dlp not found. {INSTALL_AGAIN}.')

    def test_half_an_emoji_in_a_name_is_dropped(self):
        self.assertEqual(safe_name('clip \ud83d'), 'clip')

    def test_framing_round_trip(self):
        b = io.BytesIO(); write_message(b, {'type': 'ping'}); b.seek(0)
        self.assertEqual(read_message(b), {'type': 'ping'})
        self.assertIsNone(read_message(b))

class HostProcessTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); t = self.tmp.name
        program(t, 'yt-dlp', FAKE)
        self.log, self.pid = os.path.join(t, 'log'), os.path.join(t, 'pid')
        for name in ('open', 'xdg-open'):
            program(t, name, '#!/bin/sh\necho "$1" > "$FAKE_LOG.opened"\n')
        self.env = dict(os.environ, PATH=t + os.pathsep + os.environ['PATH'], TAPEDECK_DIR=os.path.join(t, 'out'),
                        FAKE_LOG=self.log, FAKE_PID=self.pid)
        self.start()

    def start(self):
        self.p = subprocess.Popen([sys.executable, HOST], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=self.env,
                                  creationflags=subprocess.CREATE_NEW_CONSOLE if WINDOWS else 0)

    def end(self):
        self.p.kill(); self.p.wait(); self.p.stdin.close(); self.p.stdout.close()

    def tearDown(self):
        self.end(); self.tmp.cleanup()

    def test_videos_go_to_this_persons_own_downloads(self):
        home = os.path.join(self.tmp.name, 'home')
        program(self.tmp.name, 'xdg-user-dir', '#!/bin/sh\n[ "$1" = DOWNLOAD ] && echo "$HOME/Téléchargements"\n')
        usual = os.path.join(home, 'Downloads' if sys.platform == 'darwin' else 'Téléchargements')
        with downloads_moved() if WINDOWS else contextlib.nullcontext(usual) as downloads:
            self.end()
            del self.env['TAPEDECK_DIR']
            self.env['HOME'] = home
            self.start()
            self.send('https://x.com/a/status/18')
            path = os.path.join(downloads, 'Tape Deck', 'Café 日本 🎬 - 18.mp4')
            self.assertEqual(self.finish()[-1].get('files'), [path])
            self.assertTrue(os.path.isfile(path))
            self.end()

    def send(self, *urls):
        write_message(self.p.stdin, {'type': 'download',
                                     'items': [{'id': str(i), 'url': u} for i, u in enumerate(urls)]})

    def test_batch(self):
        self.send(*['https://x.com/a/status/%d' % n for n in (1, 2, 3)], 'https://evil.com/a/status/9')
        done = {}
        while len(done) < 4:
            m = read_message(self.p.stdout)
            if m['state'] in ('saved', 'skipped', 'failed'):
                done[m['id']] = m
        self.assertEqual([done[str(i)]['state'] for i in range(4)], ['saved', 'failed', 'skipped', 'failed'])
        self.assertTrue(done['0']['files'][0].endswith('a - 1.mp4'))
        self.assertTrue(done['1']['error'].startswith('No video in this post'))
        self.assertIn('Use my Chrome login', done['1']['error'])  # X hides some videos from logged-out visitors
        self.assertNotIn('evil.com', open(self.log).read())

    def test_the_best_quality_is_passed_on_and_the_engine_keeps_to_our_folder(self):
        for best in (True, False):
            write_message(self.p.stdin, {'type': 'download', 'best': best, 'items': [{'id': '1', 'url': 'https://www.youtube.com/watch?v=aqz-KE-bpKQ'}]})
            self.assertEqual(self.finish()[-1]['state'], 'saved')
        with open(self.log + '.youtube', encoding='utf-8') as f:
            best, usual = map(json.loads, f)
        self.assertNotIn('-S', best['args'])
        self.assertIn('-S', usual['args'])
        self.assertEqual(os.path.dirname(best['deno']), os.path.dirname(os.path.abspath(HOST)))  # where its .locks are too
        self.assertEqual(best['quiet'], '1')

    def test_resumed_download_counts_as_saved(self):
        self.send('https://x.com/a/status/5')
        while (m := read_message(self.p.stdout))['state'] in ('queued', 'downloading'):
            pass
        self.assertEqual(m['state'], 'saved')

    def finish(self):
        seen = []
        while not seen or seen[-1]['state'] in ('queued', 'downloading'):
            seen.append(read_message(self.p.stdout))
        return seen

    LOGIN = [{'domain': '.x.com', 'name': 'auth', 'value': 'stand-in-login', 'path': '/', 'secure': True}]

    def test_no_login_hint_when_already_using_the_login(self):
        write_message(self.p.stdin, {'type': 'download', 'cookies': self.LOGIN,
                                     'items': [{'id': '0', 'url': 'https://x.com/a/status/2'}]})
        self.assertEqual(self.finish()[-1]['error'], 'No video in this post')
        write_message(self.p.stdin, {'type': 'download', 'cookies': self.LOGIN, 'items': [{'id': '1', 'url': 'https://x.com/a/status/17'}]})
        self.assertIn('even with your Chrome login', self.finish()[-1]['error'])

    def test_post_details_are_sent_for_the_card(self):
        self.send('https://x.com/a/status/8')
        infos = [m['info'] for m in self.finish() if 'info' in m]
        self.assertEqual(infos, [{'uploader': 'A', 'uploader_id': 'a', 'description': 'hello https://t.co/x',
                                  'thumbnail': 'https://pbs.twimg.com/t.jpg', 'duration_string': '0:12'}])

    def test_saved_video_with_an_unfollowed_card_link_counts_as_saved(self):
        self.send('https://x.com/a/status/9')
        self.assertEqual(self.finish()[-1]['state'], 'saved')

    def test_a_failed_video_is_not_hidden_by_a_later_card_error(self):
        self.send('https://x.com/a/status/10')
        last = self.finish()[-1]
        self.assertEqual(last['state'], 'failed')
        self.assertIn('HTTP Error 404', last['error'])

    def attempts(self, n):
        return open(self.log).read().split().count('https://x.com/a/status/%d' % n)

    def test_a_dropped_connection_is_tried_once_more(self):
        self.send('https://x.com/a/status/11')
        seen = self.finish()
        self.assertTrue(any(m.get('retrying') for m in seen))
        self.assertEqual(seen[-1]['state'], 'saved')  # not "already taped": this batch saved it
        self.assertEqual(self.attempts(11), 2)

    def test_retry_gives_up_after_one_more_try(self):
        self.send('https://x.com/a/status/12')
        self.assertEqual(self.finish()[-1]['state'], 'failed')
        self.assertEqual(self.attempts(12), 2)

    def test_a_post_with_no_video_is_not_retried(self):
        self.send('https://x.com/a/status/2')
        self.finish()
        self.assertEqual(self.attempts(2), 1)

    def test_an_unexpected_error_fails_the_row_instead_of_hanging(self):
        write_message(self.p.stdin, {'type': 'download', 'items': [{'id': '0', 'url': 'https://x.com/a/status/13'}]})
        self.assertEqual(self.finish()[-1]['state'], 'failed')

    @unittest.skipIf(WINDOWS, 'Windows opens a folder itself, not through a program that a test can stand in for')
    def test_open_shows_only_the_videos_folder(self):
        write_message(self.p.stdin, {'type': 'open', 'path': '/etc'})
        for _ in range(400):
            if os.path.exists(self.log + '.opened') and open(self.log + '.opened').read():
                break
            time.sleep(0.05)
        self.assertEqual(open(self.log + '.opened').read().strip(), os.path.join(self.tmp.name, 'out'))

    def test_a_live_broadcast_is_refused_with_a_reason(self):
        self.send('https://x.com/a/status/15')
        self.assertIn('Live', self.finish()[-1]['error'])

    def test_a_live_card_does_not_hide_a_real_error(self):
        self.send('https://x.com/a/status/16')
        self.assertIn('404', self.finish()[-1]['error'])

    def test_a_planted_symlink_is_not_followed(self):
        target = os.path.join(self.tmp.name, 'precious'); open(target, 'w').write('keep me')
        locks = os.path.join(ROOT, 'helper', '.locks'); os.makedirs(locks, exist_ok=True)
        link = os.path.join(locks, '99001.lock')
        if os.path.lexists(link):
            os.remove(link)
        symlink(target, link)
        self.addCleanup(os.remove, link)
        self.send('https://x.com/a/status/99001')
        self.assertEqual(self.finish()[-1]['state'], 'saved')
        with open(target) as f:
            self.assertEqual(f.read(), 'keep me')

    def test_a_reused_lock_counts_as_new(self):
        lock = os.path.join(ROOT, 'helper', '.locks', '88003.lock'); os.makedirs(os.path.dirname(lock), exist_ok=True)
        write_message(self.p.stdin, {'type': 'ping'}); read_message(self.p.stdout)  # past its start-up clearing
        open(lock, 'w').close(); os.utime(lock, (0, 0))
        self.addCleanup(os.remove, lock)
        self.send('https://x.com/a/status/88003')
        self.assertEqual(self.finish()[-1]['state'], 'saved')
        self.assertLess(time.time() - os.path.getmtime(lock), 60)  # or clearing would remove a lock in use

    def test_old_lock_files_are_cleared_at_start(self):
        locks = os.path.join(ROOT, 'helper', '.locks'); os.makedirs(locks, exist_ok=True)
        old, new = os.path.join(locks, '88001.lock'), os.path.join(locks, '88002.lock')
        for path in (old, new):
            open(path, 'w').close()
        self.addCleanup(os.remove, new)
        os.utime(old, (0, 0))
        clear_old_locks()
        self.assertEqual((os.path.exists(old), os.path.exists(new)), (False, True))

    def test_the_helper_says_which_version_it_is(self):
        write_message(self.p.stdin, {'type': 'ping'})
        with open(os.path.join(ROOT, 'extension', 'state.js'), encoding='utf-8') as f:
            wanted = int(re.search(r'HELPER_VERSION = (\d+)', f.read())[1])
        self.assertEqual(read_message(self.p.stdout)['version'], wanted)

    def test_a_folder_that_cannot_open_does_not_stop_the_helper(self):
        open(os.path.join(self.tmp.name, 'out'), 'w').close()  # a file where the folder should be
        write_message(self.p.stdin, {'type': 'open'})
        self.assertEqual(read_message(self.p.stdout)['type'], 'notice')
        write_message(self.p.stdin, {'type': 'ping'})
        self.assertEqual(read_message(self.p.stdout)['type'], 'ready')

    def test_nonsense_messages_are_ignored(self):
        for junk in ([1], {'type': 'download', 'items': None}, {'type': 'download', 'items': [None]}):
            write_message(self.p.stdin, junk)
        bad = b'{not json'
        self.p.stdin.write(struct.pack('=I', len(bad)) + bad); self.p.stdin.flush()
        write_message(self.p.stdin, {'type': 'ping'})
        self.assertEqual(read_message(self.p.stdout)['type'], 'ready')

    def test_the_same_post_is_never_downloaded_twice_at_once(self):
        self.send('https://x.com/a/status/14', 'https://x.com/a/status/14')
        done = 0
        while done < 2:
            done += read_message(self.p.stdout)['state'] == 'saved'
        with open(self.log + '.times') as f:
            self.assertEqual(f.read().split(), ['start', 'end', 'start', 'end'])

    def named(self, post, name):
        write_message(self.p.stdin, {'type': 'download', 'items': [{'id': post, 'url': 'https://x.com/a/status/' + post, 'name': name}]})
        return self.finish()[-1]

    def test_a_chosen_name_is_used(self):
        last = self.named('771', 'Lagos sunset')
        self.assertEqual([os.path.basename(f) for f in last['files']], ['Lagos sunset.mp4'])
        self.assertTrue(os.path.exists(last['files'][0]))

    def test_several_videos_are_numbered(self):
        last = self.named('772', 'match')
        self.assertEqual([os.path.basename(f) for f in last['files']], ['match #1.mp4', 'match #2.mp4'])

    def test_a_taken_name_never_overwrites(self):
        first = self.named('771', 'same')['files'][0]
        second = self.named('773', 'same')['files'][0]
        self.assertEqual(os.path.basename(second), 'same (2).mp4')
        with open(first) as f:
            self.assertIn('/771', f.read())

    def test_a_name_cannot_leave_the_folder(self):
        out = os.path.join(self.tmp.name, 'out')
        for bad in ('../../escape', '/etc/passwd', '.hidden', 'a\x00b', 'x' * 400, '%(id)s'):
            path = self.named('771', bad)['files'][0]
            self.assertEqual(os.path.dirname(path), out, bad)
            self.assertFalse(os.path.basename(path).startswith('.'), bad)

    def test_sites_with_the_same_number_are_not_mixed_up(self):
        self.named('771', 'from x')
        write_message(self.p.stdin, {'type': 'download', 'items': [{'id': 'tiktok:771', 'url': 'https://www.tiktok.com/@a/video/771', 'name': 'from tiktok'}]})
        self.assertEqual(self.finish()[-1]['state'], 'saved')
        self.assertEqual(self.in_folder(), ['from tiktok.mp4', 'from x.mp4'])

    def in_folder(self):
        return sorted(n for n in os.listdir(os.path.join(self.tmp.name, 'out')) if not n.startswith('.'))

    def test_a_renamed_post_is_not_downloaded_again(self):
        first = self.named('771', 'Holiday')
        again = self.named('771', 'Holiday')
        plain = self.named('771', None)
        self.assertEqual([m['state'] for m in (first, again, plain)], ['saved', 'skipped', 'skipped'])
        self.assertEqual(plain['files'], first['files'])
        self.assertEqual(plain['info']['uploader'], 'A')  # the tape still shows whose post it is
        self.assertEqual(self.in_folder(), ['Holiday.mp4'])
        self.assertEqual(self.attempts(771), 1)

    def test_a_saved_post_can_be_given_another_name(self):
        self.named('772', 'match')
        self.assertEqual(self.named('772', 'final')['state'], 'skipped')
        self.assertEqual(self.in_folder(), ['final #1.mp4', 'final #2.mp4'])
        self.assertEqual(self.named('772', None)['state'], 'skipped')
        self.assertEqual(self.attempts(772), 1)

    def test_a_deleted_video_is_downloaded_again(self):
        os.remove(self.named('771', 'Holiday')['files'][0])
        self.assertEqual(self.named('771', 'Holiday')['state'], 'saved')
        self.assertEqual(self.attempts(771), 2)

    def test_a_damaged_record_is_ignored(self):
        self.named('771', 'Holiday')
        for _ in range(40):  # written just after the video is reported
            record = [n for n in os.listdir(os.path.join(self.tmp.name, 'out')) if n.startswith('.')]
            if record:
                break
            time.sleep(0.05)
        self.assertEqual(len(record), 1)
        with open(os.path.join(self.tmp.name, 'out', record[0]), 'a') as f:
            f.write('{broken\n[1]\n{"id": "771", "files": ["../../etc/passwd"]}\n')
        again = self.named('771', 'Holiday')
        self.assertEqual(again['state'], 'skipped')
        self.assertEqual(again['files'], [os.path.join(self.tmp.name, 'out', 'Holiday.mp4')])

    def test_a_post_that_was_partly_live_is_checked_again(self):
        self.named('773', 'game')
        self.assertEqual(self.named('773', 'game')['state'], 'skipped')
        self.assertEqual(self.named('773', None)['state'], 'skipped')
        self.assertEqual(self.attempts(773), 3)
        self.assertEqual(self.in_folder(), ['game.mp4'])

    def read_file(self, name):
        with open(os.path.join(self.tmp.name, 'out', name)) as f:
            return f.read()

    def test_a_name_reused_by_another_post_is_not_mistaken_for_the_first(self):
        os.remove(self.named('771', 'clip')['files'][0])
        self.named('774', 'Clip')
        again = self.named('771', 'beach')
        self.assertEqual(again['state'], 'saved')
        self.assertIn('/771', self.read_file('beach.mp4'))
        self.assertIn('/774', self.read_file('Clip.mp4'))

    def test_only_the_missing_video_of_a_post_is_fetched(self):
        self.named('772', 'match')
        os.remove(os.path.join(self.tmp.name, 'out', 'match #1.mp4'))
        self.assertEqual(self.named('772', None)['state'], 'saved')
        self.assertEqual(self.in_folder(), ['match #1.mp4', 'match #2.mp4'])
        self.assertIn('v #1', self.read_file('match #1.mp4'))
        self.assertIn('v #2', self.read_file('match #2.mp4'))

    def test_names_survive_a_failed_second_try(self):
        self.named('775', 'match')
        os.remove(os.path.join(self.tmp.name, 'out', 'match #1.mp4'))
        self.assertEqual(self.named('775', None)['state'], 'failed')
        for _ in range(40):  # the names go back just after the failure is reported
            if 'match #2.mp4' in self.in_folder():
                break
            time.sleep(0.05)
        self.assertIn('match #2.mp4', self.in_folder())
        self.assertIn('v #2', self.read_file('match #2.mp4'))

    def test_a_record_cut_off_mid_line_does_not_spoil_the_next(self):
        out = os.path.join(self.tmp.name, 'out'); os.makedirs(out)
        with open(os.path.join(out, '.saved.jsonl'), 'w') as f:
            f.write('{"id": "9", "fi')
        self.named('771', 'Holiday')
        self.assertEqual(self.named('771', 'Holiday')['state'], 'skipped')

    def test_a_symlinked_record_is_neither_read_nor_written(self):
        out, outside = os.path.join(self.tmp.name, 'out'), os.path.join(self.tmp.name, 'outside')
        os.makedirs(out)
        line = '{"id": "771", "files": ["x.mp4"], "info": {}}\n'
        for path, text in ((outside, line), (os.path.join(out, 'x.mp4'), '')):
            with open(path, 'w') as f:
                f.write(text)
        symlink(outside, os.path.join(out, '.saved.jsonl'))
        self.assertEqual(self.named('771', None)['state'], 'saved')
        with open(outside) as f:
            self.assertEqual(f.read(), line)

    def test_a_typed_extension_is_not_doubled(self):
        self.assertEqual(os.path.basename(self.named('771', 'clip.MP4')['files'][0]), 'clip.mp4')

    def until_quiet(self):
        """Everything the helper sends until it has been silent for a while."""
        seen = []

        def listen():
            while (m := read_message(self.p.stdout)) is not None:
                seen.append(m)
        threading.Thread(target=listen, daemon=True).start()
        before = -1
        while len(seen) != before:
            before = len(seen)
            time.sleep(0.5)
        return seen

    def big_video(self):
        out = os.path.join(self.tmp.name, 'out'); os.makedirs(out)
        with open(os.path.join(out, 'big.mp4'), 'wb') as f:
            f.truncate(40 * 1024 * 1024)
        write_message(self.p.stdin, {'type': 'ping'}); read_message(self.p.stdout)  # it has started
        write_message(self.p.stdin, {'type': 'read', 'name': 'big.mp4', 'token': 1})
        return out

    def test_a_newer_video_stops_the_older_one_being_sent(self):
        with open(os.path.join(self.big_video(), 'small.mp4'), 'w') as f:
            f.write('hello')
        write_message(self.p.stdin, {'type': 'read', 'name': 'small.mp4', 'token': 2})
        time.sleep(0.3)
        tokens = []
        while 2 not in tokens:
            tokens.append(read_message(self.p.stdout)['token'])
        tokens += [m['token'] for m in self.until_quiet()]
        self.assertEqual(tokens.count(2), 1)
        self.assertLess(tokens.count(1), 10)  # of 80

    def test_sending_can_be_stopped(self):
        self.big_video()
        write_message(self.p.stdin, {'type': 'stop'})
        time.sleep(0.3)
        self.assertLess(len(self.until_quiet()), 10)

    def test_saved_audio_and_silent_video_play_and_other_files_say_why_not(self):
        out = os.path.join(self.tmp.name, 'out'); os.makedirs(out)
        for name in ('space.m4a', 'silent.webm', 'odd.mkv'):
            with open(os.path.join(out, name), 'w') as f:
                f.write('hello')
        self.assertEqual(self.read_back('space.m4a'), b'hello')
        self.assertEqual(self.read_back('silent.webm'), b'hello')
        refused = self.read_back('odd.mkv')
        self.assertEqual(refused['token'], 7)
        self.assertNotIn('no longer', refused['error'])

    def read_back(self, name):
        write_message(self.p.stdin, {'type': 'read', 'name': name, 'token': 7})
        data = b''
        while True:
            m = read_message(self.p.stdout)
            if m['type'] != 'chunk':
                return m
            self.assertEqual(m['token'], 7)
            data += base64.b64decode(m['data'])
            if m['last']:
                return data

    def test_a_saved_video_is_sent_back_in_pieces(self):
        out = os.path.join(self.tmp.name, 'out'); os.makedirs(out)
        content = os.urandom(1_300_000)
        with open(os.path.join(out, 'big.mp4'), 'wb') as f:
            f.write(content)
        self.assertEqual(self.read_back('big.mp4'), content)

    def test_only_videos_in_the_folder_can_be_read(self):
        out = os.path.join(self.tmp.name, 'out'); os.makedirs(out)
        secret = os.path.join(self.tmp.name, 'secret.mp4'); open(secret, 'w').write('no')
        symlink(secret, os.path.join(out, 'link.mp4'))
        open(os.path.join(out, 'notes.txt'), 'w').write('no')
        for name in ('../secret.mp4', secret, 'link.mp4', 'notes.txt', 'gone.mp4', None):
            self.assertEqual(self.read_back(name)['type'], 'notice', name)

    def test_a_path_out_of_the_folder_is_refused_however_it_is_written(self):
        out = os.path.join(self.tmp.name, 'out'); os.makedirs(os.path.join(out, 'in'))
        for path in (os.path.join(self.tmp.name, 'secret.mp4'), os.path.join(out, 'in', 'clip.mp4'), os.path.join(out, 'clip.mp4')):
            with open(path, 'w') as f:
                f.write('no')
        for name in ('..\\secret.mp4', 'in\\clip.mp4', self.tmp.name + '\\secret.mp4', os.path.splitdrive(out)[0] + 'clip.mp4' if WINDOWS else 'C:clip.mp4',
                     'clip.mp4:clip.mp4', 'NUL.mp4', 'a\x00.mp4'):
            self.assertEqual(self.read_back(name)['type'], 'notice', name)

    @on_windows
    def test_a_junction_is_neither_read_nor_used_as_the_record(self):
        out, outside = os.path.join(self.tmp.name, 'out'), os.path.join(self.tmp.name, 'outside')
        os.makedirs(out); os.makedirs(outside)
        for name in ('link.mp4', '.saved.jsonl'):
            _winapi.CreateJunction(outside, os.path.join(out, name))
        self.assertEqual(self.read_back('link.mp4')['type'], 'notice')
        self.assertEqual(self.named('771', None)['state'], 'saved')
        self.assertEqual(os.listdir(outside), [])

    def test_a_message_can_have_any_length(self):
        # A stream in Windows text mode would change or stop at these bytes in the length.
        for size in (0x1A, 0x0A0D, 0x0D0A, 0x1A1A):
            pad = 'x' * (size - len(json.dumps({'type': 'ping', 'pad': ''})))
            write_message(self.p.stdin, {'type': 'ping', 'pad': pad})
            self.assertEqual(read_message(self.p.stdout)['type'], 'ready')
        for size in range(256):
            write_message(self.p.stdin, {'type': 'read', 'name': 'gone.mp4', 'token': 'x' * size})
            self.assertEqual(read_message(self.p.stdout)['token'], 'x' * size)

    def test_emoji_and_other_alphabets_in_file_names(self):
        path = os.path.join(self.tmp.name, 'out', 'Café 日本 🎬 - 18.mp4')
        self.send('https://x.com/a/status/18')
        self.assertEqual(self.finish()[-1]['files'], [path])
        self.assertTrue(os.path.exists(path))
        self.assertEqual([os.path.basename(f) for f in self.named('18', 'Ọjọ́ 🎉')['files']], ['Ọjọ́ 🎉.mp4'])
        self.assertEqual(self.in_folder(), ['Ọjọ́ 🎉.mp4'])
        self.assertEqual(self.named('18', None)['state'], 'skipped')

    @on_windows
    def test_yt_dlp_gets_no_window_of_its_own(self):
        self.send('https://x.com/a/status/19')
        self.assertEqual(self.finish()[-1]['error'], 'window 0')

    def test_nonzero_exit_is_a_failure(self):
        self.send('https://x.com/a/status/6')
        self.assertEqual(self.finish()[-1]['state'], 'failed')

    def test_every_saved_video_is_reported(self):
        self.send('https://x.com/a/status/7')
        last = self.finish()[-1]
        self.assertEqual([os.path.basename(f) for f in last['files']], ['m - 1.mp4', 'm - 2.mp4'])

    def test_percent_never_goes_back_within_a_part(self):
        self.send('https://x.com/a/status/7')
        seen = [(m['part'], m['percent']) for m in self.finish() if m['state'] == 'downloading' and 'part' in m]
        self.assertEqual(seen, [(1, 60.0), (1, 60.0), (2, 10.0)])

    def test_two_at_a_time(self):
        self.send(*['https://x.com/a/status/4%d' % n for n in range(3)])
        started = lambda: len(open(self.log).read().split()) if os.path.exists(self.log) else 0
        for _ in range(100):
            if started() >= 2:
                break
            time.sleep(0.05)
        time.sleep(0.5)  # long enough for a third to start, if it were going to
        self.assertEqual(started(), 2)
        self.p.stdin.close(); self.p.wait(timeout=10)

    def test_sigterm_kills_downloads(self):
        self.send('https://x.com/a/status/4')
        for _ in range(100):
            if os.path.exists(self.pid) and open(self.pid).read():
                break
            time.sleep(0.05)
        pid = int(open(self.pid).read())
        self.p.send_signal(signal.SIGTERM)
        self.p.wait(timeout=10)
        time.sleep(0.2)
        self.assertFalse(alive(pid))

    def test_the_login_does_not_outlive_the_helper(self):
        logins = os.path.join(ROOT, 'helper', '.logins')
        def kept():
            found = []
            for name in os.listdir(logins) if os.path.isdir(logins) else []:
                try:
                    with open(os.path.join(logins, name)) as f:
                        found += [name] if self.tmp.name in f.read() else []
                except FileNotFoundError:
                    pass
            return found
        write_message(self.p.stdin, {'type': 'download', 'cookies': [{**self.LOGIN[0], 'value': self.tmp.name}], 'items': [{'id': '0', 'url': 'https://x.com/a/status/4'}]})
        for _ in range(100):
            if os.path.exists(self.pid) and open(self.pid).read():
                break
            time.sleep(0.05)
        self.assertEqual(len(kept()), 1)
        if WINDOWS:  # where Chrome closes the pipe first, and a signal would end the helper on the spot
            self.p.stdin.close()
        else:
            self.p.send_signal(signal.SIGTERM)
        self.p.wait(timeout=10)
        self.assertEqual(kept(), [])

    def test_closing_stdin_kills_downloads(self):
        self.send('https://x.com/a/status/4')
        for _ in range(100):
            if os.path.exists(self.pid) and open(self.pid).read():
                break
            time.sleep(0.05)
        pid = int(open(self.pid).read())
        self.p.stdin.close()
        self.p.wait(timeout=10)
        time.sleep(0.2)
        self.assertFalse(alive(pid))

    def test_closing_stdin_also_ends_what_yt_dlp_started(self):
        self.send('https://x.com/a/status/20')
        for _ in range(100):
            if os.path.exists(self.pid) and open(self.pid).read():
                break
            time.sleep(0.05)
        pid = int(open(self.pid).read())
        self.assertTrue(alive(pid))
        self.p.stdin.close()
        self.p.wait(timeout=10)
        time.sleep(0.2)
        self.assertFalse(alive(pid))

if __name__ == '__main__':
    unittest.main()
