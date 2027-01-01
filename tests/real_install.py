"""One real install in a home of its own, then the installed helper saves a video and Chrome talks to it.

Downloads 100 to 160 MB, so `unittest discover` leaves it out. Run: python3 -m unittest tests.real_install
"""
import base64, functools, http.server, json, os, re, shutil, subprocess, sys, tempfile, threading, unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'helper')]
from tests import test_install_windows as windows  # noqa: E402
from tapedeck import VERSION, build_args, read_message, write_message  # noqa: E402

WINDOWS = os.name == 'nt'
NAME = 'Café 日本 🎬'
# The installed helper, also taking links to this computer: the real sites turn away data centres.
WITH_LOCAL_LINKS = f'''
import re, sys
sys.path.insert(0, sys.argv[1])
import tapedeck
tapedeck.SITES.append(('local:', re.compile(r'http://127\\.0\\.0\\.1:\\d+/(\\w+)\\.m3u8'), 'generic', {NAME + ' - %(id)s'!r}, ()))
tapedeck.main()
'''


class Server(http.server.SimpleHTTPRequestHandler):
    extensions_map = {'.m3u8': 'application/vnd.apple.mpegurl', '.ts': 'video/mp2t'}

    def log_message(self, *_):
        pass


# One black second. The ffmpeg for Windows on ARM can copy VP9 but not make it.
SILENT_VP9 = '''
GkXfo59ChoEBQveBAULygQRC84EIQoKEd2VibUKHgQJChYECGFOAZwEAAAAAAAG7EU2bdLpNu4tTq4QVSalmU6yBoU27i1OrhBZUrmtTrIHGTbuMU6uEElTDZ1OsggEiTbuMU6uEHFO7a1OsggGl7A
EAAAAAAABZAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAVSalmoCrXsYMPQkBNgIRM
YXZmV0GETGF2ZkSJiECPQAAAAAAAFlSua9euAQAAAAAAAE7XgQFzxYgAAAAAAAAAAZyBACK1nIN1bmSIgQCGhVZfVlA5g4EBI+ODhDuaygDgkLCBELqBEJqBAlWwhFW5gQFV7oEA7AEAAAAAAAACAA
ASVMNn1HNz0WPAi2PFiAAAAAAAAAABZ8icRaOHRU5DT0RFUkSHj0xhdmMgbGlidnB4LXZwOWfIoUWjiERVUkFUSU9ORIeTMDA6MDA6MDEuMDAwMDAwMDAwAB9DtnWl54EAo6CBAACAgkmDQgAA8AD2
ADgkHBhKAAAwYAAAEL///UiMABxTu2uRu4+zgQC3iveBAfGCAXvwgQM='''


class RealInstallTest(unittest.TestCase):
    said = ''

    @classmethod
    def setUpClass(cls):
        home = tempfile.TemporaryDirectory(suffix=' Zoë 日本', ignore_cleanup_errors=True)
        cls.addClassCleanup(home.cleanup)
        cls.home = home.name
        if WINDOWS:
            cls.addClassCleanup(windows.register, windows.registered())
            windows.register(None)
            env = {k: v for k, v in os.environ.items() if k.upper() != 'PSMODULEPATH'}
            cls.install([windows.POWERSHELL, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', os.path.join(ROOT, 'helper', 'install.ps1')], {**env, 'LOCALAPPDATA': cls.home})
            cls.registration = windows.registered()
        else:
            cls.install(['bash', os.path.join(ROOT, 'helper', 'install.sh')], {'HOME': cls.home, 'PATH': '/usr/bin:/bin:/usr/sbin:/sbin'})
            cls.registration = os.path.join(cls.home, 'Library/Application Support/Google/Chrome' if sys.platform == 'darwin' else '.config/google-chrome',
                                            'NativeMessagingHosts', 'dev.godofshinobi.tapedeck.json')
        cls.look()

    @classmethod
    def install(cls, command, env):
        done = subprocess.run(command, env=env, stdout=subprocess.PIPE, text=True, errors='replace')
        print(ascii(done.stdout))
        done.check_returncode()
        cls.said = done.stdout

    @classmethod
    def look(cls):
        with open(cls.registration, encoding='utf-8') as f:
            cls.host = json.load(f)
        with open(cls.host['path'], encoding='utf-8') as f:
            cls.runtime = os.path.join(os.path.dirname(cls.host['path']), re.search(r'^(?:#|rem) runtime: (.+)$', f.read(), re.M)[1])

    def talk(self, command, *messages, **options):
        """Starts the helper, sends it messages, and gives back what it says to each until it is done with that one."""
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, **options) as running:
            said, too_long = [], threading.Timer(120, running.kill)
            too_long.start()
            self.addCleanup(too_long.cancel)
            for message in messages:
                write_message(running.stdin, message)
                while True:
                    reply = read_message(running.stdout)
                    self.assertIsNotNone(reply, 'the helper stopped')
                    said.append(reply)
                    if reply['type'] in ('ready', 'notice') or reply.get('last') or reply.get('state') in ('saved', 'skipped', 'failed'):
                        break
            running.stdin.close()
            self.assertEqual(running.wait(timeout=20), 0)
        return said

    def test_the_registered_helper_has_all_it_needs(self):
        command = windows.as_chrome_starts_it(self.host) if WINDOWS else [self.host['path']]
        ready, = self.talk(command, {'type': 'ping'}, env={k: os.environ[k] for k in ('SystemRoot', 'HOME') if k in os.environ})
        print(ascii(ready))
        self.assertEqual((ready['type'], ready['version'], ready['ffmpeg']), ('ready', VERSION, True))
        self.assertTrue(ready['ytdlp'].startswith(self.runtime), ready)

    def test_yt_dlp_has_its_engine_for_youtube(self):
        python = os.path.join(self.runtime, 'python', 'python.exe' if WINDOWS else 'bin/python3')
        system = os.path.join(os.environ['SystemRoot'], 'System32') if WINDOWS else '/usr/bin:/bin'
        said = subprocess.run([python, '-I', '-m', 'yt_dlp', '--ignore-config', '-v'], capture_output=True, encoding='utf-8', errors='replace',
                              env={**os.environ, 'PATH': os.path.join(self.runtime, 'bin') + os.pathsep + system}).stderr
        self.assertRegex(said, r'JS runtimes: deno-\d')
        self.assertRegex(said, r'yt_dlp_ejs-\d')
        self.assertNotIn('YouTube', self.said)

    def serve(self):
        """A new folder, and the address where its files can be fetched."""
        site = tempfile.mkdtemp(dir=self.home)
        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Server, directory=site))
        self.addCleanup(server.server_close); self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return site, f'http://127.0.0.1:{server.server_port}/'

    def test_youtube_videos_without_sound_are_mp4_files_with_names_that_fit(self):
        site, address = self.serve()
        ffmpeg = os.path.join(self.runtime, 'bin', 'ffmpeg')
        with open(os.path.join(site, 'silent.webm'), 'wb') as f:
            f.write(base64.b64decode(SILENT_VP9))
        formats = [{'format_id': name, 'url': address + 'silent.webm', 'ext': 'webm', 'vcodec': 'vp9', 'acodec': 'none', 'height': height}
                   for name, height in (('248', 1080), ('248-sr', 2160))]
        python = os.path.join(self.runtime, 'python', 'python.exe' if WINDOWS else 'bin/python3')

        def save(channel, uploader, title, formats=formats):
            """What yt-dlp says and makes, with made-up details so that YouTube is not asked."""
            out, details = tempfile.mkdtemp(dir=self.home), os.path.join(site, 'details.json')
            with open(details, 'w') as f:
                json.dump({'id': 'aqz-KE-bpKQ', 'extractor': 'youtube', 'extractor_key': 'Youtube', 'webpage_url': address + 'none',
                           'channel': channel, 'uploader': uploader, 'title': title, 'formats': formats}, f)
            args = build_args('https://www.youtube.com/watch?v=aqz-KE-bpKQ', out, best=True)[:-2]
            said = subprocess.run([python, '-I', '-X', 'utf8', '-m', 'yt_dlp', *args, '--load-info-json', details], capture_output=True, encoding='utf-8',
                                  env={**os.environ, 'PATH': os.path.join(self.runtime, 'bin')})
            return said.stdout + said.stderr, [os.path.join(out, name) for name in os.listdir(out)]

        for channel, uploader, title, name in ((None, '.hidden', '10:30, who won?', 'hidden - 10 30, who won'), ('...', '...', '???', 'YouTube - video'),
                                               ('a?' * 60, 'A', 'b:' * 90, 'a ' * 20 + ' - ' + 'b ' * 40)):
            with self.subTest(name):
                said, (path,) = save(channel, uploader, title)
                self.assertEqual(os.path.basename(path), name + ' [aqz-KE-bpKQ] best.mp4', said)
                self.assertLess(len(os.path.basename(path).encode()), 255)
                card = json.loads(re.search('^TAPEDECKINFO (.+)$', said, re.M)[1])
                self.assertEqual((card['uploader'], card['description']), (uploader, title))
                self.assertIn('format(s): 248\n', said)
                about = subprocess.run([ffmpeg, '-hide_banner', '-i', path], capture_output=True, encoding='utf-8', errors='replace').stderr
                self.assertRegex(about, r'(?s)Input #0, mov,mp4.*Video: vp9')
        said, made = save('C', 'C', 'T', formats[1:])  # only what AI made larger
        self.assertIn('Requested format is not available', said)
        self.assertEqual(made, [])

    def test_a_video_with_its_sound_apart_is_saved_and_sent_back(self):
        site, address = self.serve()
        out, tools = os.path.join(self.home, 'Vidéos 日本'), os.path.join(self.runtime, 'bin')
        ffmpeg = os.path.join(tools, 'ffmpeg')
        subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=duration=2:size=320x240:rate=10', '-f', 'lavfi', '-i', 'sine=duration=2',
                        '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-map', '0:v', '-map', '1:a', '-f', 'hls', '-hls_playlist_type', 'vod',
                        '-var_stream_map', 'v:0,agroup:sound a:0,agroup:sound', '-master_pl_name', 'clip.m3u8', 'part%v.m3u8'], cwd=site, check=True)

        python = os.path.join(self.runtime, 'python', 'python.exe' if WINDOWS else 'bin/python3')
        item = {'id': '1', 'url': address + 'clip.m3u8'}
        system = os.path.join(os.environ['SystemRoot'], 'System32') if WINDOWS else '/usr/bin:/bin'
        said = self.talk([python, '-I', '-c', WITH_LOCAL_LINKS, self.runtime], {'type': 'download', 'items': [item]}, {'type': 'read', 'name': f'{NAME} - clip.mp4', 'token': 1},
                         env={**os.environ, 'TAPEDECK_DIR': out, 'PATH': tools + os.pathsep + system})
        saved = next(m for m in said if m.get('state') in ('saved', 'failed'))
        self.assertEqual(saved.get('files'), [os.path.join(out, f'{NAME} - clip.mp4')], saved)
        sent = b''.join(base64.b64decode(m['data']) for m in said if m['type'] == 'chunk')
        with open(saved['files'][0], 'rb') as f:
            self.assertEqual(f.read(), sent)
        about = subprocess.run([ffmpeg, '-hide_banner', '-i', saved['files'][0]], capture_output=True, encoding='utf-8', errors='replace').stderr
        self.assertRegex(about, r'Video: h264')
        self.assertRegex(about, r'Audio: aac')
        self.assertEqual(sorted(os.listdir(out)), ['.saved.jsonl', f'{NAME} - clip.mp4'])

    def test_chrome_starts_it_for_the_extension(self):
        node = shutil.which('node')
        self.assertTrue(node, 'needs Node')
        done = subprocess.run([node, os.path.join(ROOT, 'tests', 'real_chrome.mjs'), self.registration], capture_output=True, encoding='utf-8', timeout=90)
        print(ascii(done.stdout), ascii(done.stderr))
        self.assertEqual(done.returncode, 0, done.stderr)
        ready = json.loads(done.stdout)
        self.assertEqual((ready.get('version'), ready.get('ffmpeg')), (VERSION, True), ready)
        self.assertTrue(ready['ytdlp'].startswith(self.runtime), ready)


if __name__ == '__main__':
    unittest.main()
