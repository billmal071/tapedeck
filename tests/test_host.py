import io, json, os, stat, struct, subprocess, sys, tempfile, time, unittest

ROOT = os.path.join(os.path.dirname(__file__), '..')
HOST = os.path.join(ROOT, 'helper', 'xvs_host.py')
sys.path.insert(0, os.path.join(ROOT, 'helper'))
from xvs_host import build_args, classify, read_message, valid_url, write_message  # noqa: E402

FAKE = '''#!/usr/bin/env python3
import os, sys, time
url = sys.argv[-1]
out = sys.argv[sys.argv.index('-P') + 1]
open(os.environ['FAKE_LOG'], 'a').write(url + '\\n')
if url.endswith('/2'):
    sys.exit('ERROR: [twitter] 2: No video could be found in this tweet')
if url.endswith('/3'):
    print('[download] ' + out + '/x.mp4 has already been downloaded'); print('XVSFILE ' + out + '/x.mp4'); sys.exit()
if url.endswith('/4'):
    open(os.environ['FAKE_PID'], 'w').write(str(os.getpid())); time.sleep(30)
if url.endswith('/5'):
    print('[download] ' + out + '/r.fhls-1.mp4 has already been downloaded'); print('XVSFILE ' + out + '/r.mp4'); sys.exit()
print('XVS  50.0%', flush=True)
print('XVSFILE ' + out + '/a - 1.mp4')
'''

class UnitTest(unittest.TestCase):
    def test_rejects_non_posts(self):
        for u in ['https://evil.com/a/status/1', 'file:///etc/passwd', '--exec=rm', 'https://x.com/a',
                  'https://x.com/a/status/1\n--exec=rm', None]:
            self.assertFalse(valid_url(u), u)
        self.assertTrue(valid_url('https://x.com/a/status/1'))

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
        self.assertEqual(classify('x\nERROR: something odd'), 'something odd')

    def test_reasons_from_real_yt_dlp_output(self):
        hint = ' Use --cookies, --cookies-from-browser, --username and --password to log in.'
        chrome = 'Extracting cookies from chrome\nExtracted 900 cookies from chrome\n'
        login = 'ERROR: [twitter] 1: NSFW tweet requires authentication.' + hint
        self.assertIn('needs a login', classify(login))
        self.assertIn('needs a login', classify(chrome + login))
        self.assertEqual(classify(chrome + 'ERROR: [twitter] 2: No video could be found in this tweet'), 'No video in this post')
        self.assertEqual(classify('ERROR: [twitter] 3: No video formats found!; please report this issue on x'), 'No video in this post')
        self.assertIn('HTTP Error 404', classify('[twitter] Extracting loginov/status/1\nERROR: HTTP Error 404: Not Found'))
        self.assertIn('Chrome cookies', classify('Extracted 0 cookies from chrome (900 could not be decrypted)\n' + login))
        self.assertIn('Chrome cookies', classify('ERROR: could not find chrome cookies database'))

    def test_unreadable_cookie_database(self):
        start = 'Extracting cookies from chrome\n'
        for error in ["ERROR: [Errno 13] Permission denied: '/h/Default/Cookies'", 'ERROR: file is not a database']:
            self.assertIn('Chrome cookies', classify(start + error))

    def test_framing_round_trip(self):
        b = io.BytesIO(); write_message(b, {'type': 'ping'}); b.seek(0)
        self.assertEqual(read_message(b), {'type': 'ping'})
        self.assertIsNone(read_message(b))

class HostProcessTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); t = self.tmp.name
        fake = os.path.join(t, 'yt-dlp'); open(fake, 'w').write(FAKE); os.chmod(fake, 0o755)
        self.log, self.pid = os.path.join(t, 'log'), os.path.join(t, 'pid')
        env = dict(os.environ, PATH=t + os.pathsep + os.environ['PATH'], XVS_DIR=os.path.join(t, 'out'),
                   FAKE_LOG=self.log, FAKE_PID=self.pid)
        self.p = subprocess.Popen([sys.executable, HOST], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env)

    def tearDown(self):
        self.p.kill(); self.p.wait(); self.p.stdin.close(); self.p.stdout.close(); self.tmp.cleanup()

    def send(self, *urls):
        write_message(self.p.stdin, {'type': 'download', 'useCookies': False,
                                     'items': [{'id': str(i), 'url': u} for i, u in enumerate(urls)]})

    def test_batch(self):
        self.send(*['https://x.com/a/status/%d' % n for n in (1, 2, 3)], 'https://evil.com/a/status/9')
        done = {}
        while len(done) < 4:
            m = read_message(self.p.stdout)
            if m['state'] in ('saved', 'skipped', 'failed'):
                done[m['id']] = m
        self.assertEqual([done[str(i)]['state'] for i in range(4)], ['saved', 'failed', 'skipped', 'failed'])
        self.assertTrue(done['0']['file'].endswith('a - 1.mp4'))
        self.assertEqual(done['1']['error'], 'No video in this post')
        self.assertNotIn('evil.com', open(self.log).read())

    def test_resumed_download_counts_as_saved(self):
        self.send('https://x.com/a/status/5')
        while (m := read_message(self.p.stdout))['state'] in ('queued', 'downloading'):
            pass
        self.assertEqual(m['state'], 'saved')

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
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)

if __name__ == '__main__':
    unittest.main()
