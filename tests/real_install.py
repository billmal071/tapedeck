"""One real install in a home of its own, then the installed helper saves a video and Chrome talks to it.

Downloads 100 to 160 MB, so `unittest discover` leaves it out. Run: python3 -m unittest tests.real_install
"""
import base64, functools, http.server, json, os, re, shutil, subprocess, sys, tempfile, threading, unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'helper')]
from tests import test_install_windows as windows  # noqa: E402
from tapedeck import VERSION, read_message, write_message  # noqa: E402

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


class RealInstallTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        home = tempfile.TemporaryDirectory(suffix=' Zoë 日本', ignore_cleanup_errors=True)
        cls.addClassCleanup(home.cleanup)
        cls.home = home.name
        if WINDOWS:
            cls.addClassCleanup(windows.register, windows.registered())
            windows.register(None)
            env = {k: v for k, v in os.environ.items() if k.upper() != 'PSMODULEPATH'}
            subprocess.run([windows.POWERSHELL, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', os.path.join(ROOT, 'helper', 'install.ps1')],
                           env={**env, 'LOCALAPPDATA': cls.home}, check=True)
            cls.registration = windows.registered()
        else:
            subprocess.run(['bash', os.path.join(ROOT, 'helper', 'install.sh')], env={'HOME': cls.home, 'PATH': '/usr/bin:/bin:/usr/sbin:/sbin'}, check=True)
            cls.registration = os.path.join(cls.home, 'Library/Application Support/Google/Chrome' if sys.platform == 'darwin' else '.config/google-chrome',
                                            'NativeMessagingHosts', 'dev.godofshinobi.tapedeck.json')
        cls.look()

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

    def test_a_video_with_its_sound_apart_is_saved_and_sent_back(self):
        site, out, tools = os.path.join(self.home, 'site'), os.path.join(self.home, 'Vidéos 日本'), os.path.join(self.runtime, 'bin')
        os.makedirs(site)
        ffmpeg = os.path.join(tools, 'ffmpeg')
        subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=duration=2:size=320x240:rate=10', '-f', 'lavfi', '-i', 'sine=duration=2',
                        '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-map', '0:v', '-map', '1:a', '-f', 'hls', '-hls_playlist_type', 'vod',
                        '-var_stream_map', 'v:0,agroup:sound a:0,agroup:sound', '-master_pl_name', 'clip.m3u8', 'part%v.m3u8'], cwd=site, check=True)
        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Server, directory=site))
        self.addCleanup(server.server_close); self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()

        python = os.path.join(self.runtime, 'python', 'python.exe' if WINDOWS else 'bin/python3')
        item = {'id': '1', 'url': f'http://127.0.0.1:{server.server_port}/clip.m3u8'}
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
