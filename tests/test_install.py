import base64, hashlib, io, json, os, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(ROOT, 'helper'))
from xvs_host import read_message, write_message  # noqa: E402

class InstallTest(unittest.TestCase):
    def test_registers_a_helper_chrome_can_start(self):
        with tempfile.TemporaryDirectory() as home:
            subprocess.run(['bash', os.path.join(ROOT, 'helper', 'install.sh')], check=True,
                           capture_output=True, env=dict(os.environ, HOME=home))
            sub = ('Library/Application Support/Google/Chrome' if sys.platform == 'darwin'
                   else '.config/google-chrome')
            with open(os.path.join(home, sub, 'NativeMessagingHosts', 'dev.godofshinobi.xvs.json')) as f:
                host = json.load(f)
            with open(os.path.join(ROOT, 'extension', 'manifest.json')) as f:
                key = base64.b64decode(json.load(f)['key'])
            ext_id = ''.join(chr(ord('a') + int(c, 16)) for c in hashlib.sha256(key).hexdigest()[:32])
            self.assertEqual(host['allowed_origins'], [f'chrome-extension://{ext_id}/'])
            self.assertEqual((host['name'], host['type']), ('dev.godofshinobi.xvs', 'stdio'))

            # macOS can stop Chrome running scripts kept in Documents, so the helper must be copied out of the repo
            self.assertTrue(host['path'].startswith(home), host['path'])
            with open(host['path']) as f:
                self.assertNotIn(ROOT, f.read())

            ping = io.BytesIO(); write_message(ping, {'type': 'ping'})
            out = subprocess.run([host['path']], input=ping.getvalue(), capture_output=True,
                                 env={}, timeout=20).stdout
            reply = read_message(io.BytesIO(out))
            self.assertTrue(reply['ytdlp'])
            self.assertTrue(reply['ffmpeg'])

    OLD_APP = ('Library', 'Application Support', 'X Video Saver') if sys.platform == 'darwin' else ('.local', 'share', 'x-video-saver')

    def stopped(self, home):
        """Runs the installer, expects it to stop before changing anything, and returns what it said."""
        everything = lambda: sorted(os.path.join(d, n) for d, dirs, names in os.walk(home) for n in dirs + names)
        before = everything()
        done = subprocess.run(['bash', os.path.join(ROOT, 'helper', 'install.sh')], capture_output=True, text=True, env=dict(os.environ, HOME=home))
        self.assertNotEqual(done.returncode, 0)
        self.assertEqual(everything(), before)
        return done.stderr

    def test_waits_for_the_old_helper_to_finish(self):
        with tempfile.TemporaryDirectory() as home:
            self.put(home, 'Downloads', 'X Videos', 'a.mp4')
            self.put(home, *self.OLD_APP, 'xvs_host.py')
            helper = os.path.join(home, *self.OLD_APP, 'xvs_host.py')
            with open(helper, 'w') as f:
                f.write('import sys; print(1, flush=True); sys.stdin.read()')
            with subprocess.Popen([sys.executable, helper], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as running:
                running.stdout.readline()
                self.assertIn('Close the X Video Saver tab', self.stopped(home))
                running.stdin.close()
            self.install_over(home)
            self.assertEqual(os.listdir(os.path.join(home, 'Downloads')), ['Tape Deck'])

    def test_a_file_in_the_way_of_the_videos_folder_stops_it(self):
        with tempfile.TemporaryDirectory() as home:
            self.put(home, 'Downloads', 'Tape Deck')
            self.put(home, 'Downloads', 'X Videos', 'a.mp4')
            self.assertIn('Downloads/Tape Deck is a file', self.stopped(home))

    def test_a_move_that_fails_is_explained(self):
        with tempfile.TemporaryDirectory() as home:
            self.put(home, 'Downloads', 'X Videos', 'a.mp4')
            self.put(home, *self.OLD_APP)  # a file where the old helper's folder would be does not matter
            os.chmod(os.path.join(home, 'Downloads'), 0o500)
            try:
                done = subprocess.run(['bash', os.path.join(ROOT, 'helper', 'install.sh')], capture_output=True, text=True, env=dict(os.environ, HOME=home))
            finally:
                os.chmod(os.path.join(home, 'Downloads'), 0o700)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn('still in Downloads/X Videos', done.stderr)
            self.assertNotIn('are now in', done.stdout)

    def install_over(self, home):
        return subprocess.run(['bash', os.path.join(ROOT, 'helper', 'install.sh')], check=True, capture_output=True, text=True,
                              env=dict(os.environ, HOME=home)).stdout

    def put(self, *path):
        os.makedirs(os.path.join(*path[:-1]), exist_ok=True)
        with open(os.path.join(*path), 'w') as f:
            f.write(path[-1])

    def test_videos_and_helper_from_before_the_rename_move_over(self):
        with tempfile.TemporaryDirectory() as home:
            old_app = os.path.join(home, *(('Library', 'Application Support', 'X Video Saver') if sys.platform == 'darwin' else ('.local', 'share', 'x-video-saver')))
            for name in ('xvs_host.py', 'run.sh'):
                self.put(old_app, name)
            self.put(old_app, '.locks', '1.lock')
            for name in ('a.mp4', '.saved.jsonl'):
                self.put(home, 'Downloads', 'X Videos', name)
            self.assertIn('Downloads/Tape Deck', self.install_over(home))
            self.assertEqual(os.listdir(os.path.join(home, 'Downloads')), ['Tape Deck'])
            self.assertEqual(sorted(os.listdir(os.path.join(home, 'Downloads', 'Tape Deck'))), ['.saved.jsonl', 'a.mp4'])
            self.assertFalse(os.path.exists(old_app))

    def test_nothing_is_merged_or_deleted_when_both_folders_exist(self):
        with tempfile.TemporaryDirectory() as home:
            old_app = os.path.join(home, *(('Library', 'Application Support', 'X Video Saver') if sys.platform == 'darwin' else ('.local', 'share', 'x-video-saver')))
            self.put(old_app, 'mine.txt')
            self.put(home, 'Downloads', 'X Videos', 'a.mp4')
            self.put(home, 'Downloads', 'Tape Deck', 'b.mp4')
            self.assertIn('X Videos', self.install_over(home))
            self.assertEqual(os.listdir(os.path.join(home, 'Downloads', 'X Videos')), ['a.mp4'])
            self.assertEqual(os.listdir(os.path.join(home, 'Downloads', 'Tape Deck')), ['b.mp4'])
            self.assertEqual(os.listdir(old_app), ['mine.txt'])

    def install_with(self, *pythons, path=os.environ['PATH']):
        """Runs the installer with one fake yt-dlp per given Python, and returns its output and the PATH it chose."""
        with tempfile.TemporaryDirectory() as home:
            dirs = []
            for i, python in enumerate(pythons):
                d = os.path.join(home, f'bin{i}'); os.mkdir(d); dirs.append(d)
                with open(os.path.join(d, 'yt-dlp'), 'w') as f:
                    f.write(f'#!{home}/python-{python}\n')
                os.chmod(f.name, 0o755)
            for name, code in (('python-good', 0), ('python-broken', 1)):
                with open(os.path.join(home, name), 'w') as f:
                    f.write(f'#!/bin/sh\nexit {code}\n')
                os.chmod(f.name, 0o755)
            done = subprocess.run(['bash', os.path.join(ROOT, 'helper', 'install.sh')], capture_output=True, text=True, check=True,
                                  env=dict(os.environ, HOME=home, PATH=os.pathsep.join(dirs + [path])))
            app = 'Library/Application Support/Tape Deck' if sys.platform == 'darwin' else '.local/share/tape-deck'
            with open(os.path.join(home, app, 'run.sh')) as f:
                return done.stdout + done.stderr, f.read().replace('\\', '').split('PATH=')[1].split(':')[0].split('/')[-1]

    def test_a_yt_dlp_that_cannot_read_instagram_is_passed_over(self):
        out, chosen = self.install_with('broken', 'good')
        self.assertEqual(chosen, 'bin1')
        self.assertNotIn('Instagram', out)

    def test_it_says_so_when_no_yt_dlp_can_read_instagram(self):
        with tempfile.TemporaryDirectory() as tools:  # hides any healthy yt-dlp on this computer
            for tool in ('ffmpeg', 'python3'):
                os.symlink(shutil.which(tool), os.path.join(tools, tool))
            out, chosen = self.install_with('broken', path=tools + ':/usr/bin:/bin')
        self.assertEqual(chosen, 'bin0')
        self.assertIn('Instagram', out)
        self.assertIn('uv tool install yt-dlp', out)

    def test_a_working_yt_dlp_stays_first(self):
        self.assertEqual(self.install_with('good', 'broken')[1], 'bin0')

if __name__ == '__main__':
    unittest.main()
