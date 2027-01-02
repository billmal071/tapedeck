import base64, hashlib, io, json, os, re, shutil, subprocess, sys, tarfile, tempfile, time, unittest, zipfile

WINDOWS = os.name == 'nt'
if WINDOWS:
    import pip._vendor.distlib, winreg

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(ROOT, 'helper'))
from tapedeck import read_message, write_message  # noqa: E402

KEY = r'Software\Google\Chrome\NativeMessagingHosts\dev.godofshinobi.tapedeck'
SYSTEM = os.environ.get('SystemRoot', '')
POWERSHELL = SYSTEM + r'\System32\WindowsPowerShell\v1.0\powershell.exe'


def extension_id():
    with open(os.path.join(ROOT, 'extension', 'manifest.json')) as f:
        key = base64.b64decode(json.load(f)['key'])
    return ''.join(chr(ord('a') + int(c, 16)) for c in hashlib.sha256(key).hexdigest()[:32])


def python_version(installer):
    with open(os.path.join(ROOT, 'helper', installer), encoding='utf-8') as f:
        return re.search(r'''^\$?python_version ?= ?'?([\d.+]+)'?$''', f.read(), re.M)[1]


def registered():
    try:
        return winreg.QueryValue(winreg.HKEY_CURRENT_USER, KEY)
    except OSError:
        return None


def register(path):
    if path is not None:
        winreg.SetValue(winreg.HKEY_CURRENT_USER, KEY, winreg.REG_SZ, path)
    elif registered() is not None:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, KEY)


def as_chrome_starts_it(host):
    """Chrome hands a .bat to cmd, with the page's address as an argument."""
    return f'"{SYSTEM}\\System32\\cmd.exe" /d /s /c ""{host["path"]}" {host["allowed_origins"][0]} --parent-window=0"'


def exe(path, code):
    """A real .exe that runs Python code, made the way pip makes yt-dlp.exe."""
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, 'w') as z:
        z.writestr('__main__.py', code)
    with open(os.path.join(os.path.dirname(pip._vendor.distlib.__file__), 't64.exe'), 'rb') as f:
        launcher = f.read()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(launcher + f'#!"{sys.executable}"\n'.encode() + packed.getvalue())


# Stands in for the Python the installer downloads, so that these tests stay off the network.
# A file beside it tells it to fail, to hang, to be broken, to lack XML or to be offline.
FAKE_PYTHON = r'''
import os, shutil, subprocess, sys, time
here, said = os.path.dirname(os.path.abspath(sys.argv[0])), ' '.join(sys.argv[1:])
told = lambda what: os.path.exists(os.path.join(here, what))
if '-m pip --version' in said:
    sys.exit(told('broken'))
elif '-m pip' in said:
    with open(os.path.join(here, 'pip.log'), 'a') as f:
        f.write(said + ' settings=' + os.environ.get('PIP_CONFIG_FILE', '') + '\n')
    if told('hang'):
        open(os.path.join(here, 'hanging'), 'w').close(); time.sleep(20)
    if '--target deno' in said:
        os.makedirs(r'deno\bin'); shutil.copy(os.path.join(here, 'Scripts', 'deno.exe'), r'deno\bin')
    if told('offline') and '--force-reinstall' in said:  # without it, pip is content with the version it has
        sys.exit('ERROR: No matching distribution found for yt-dlp')
    sys.exit('ERROR: No space left on device' if told('fail') else 0)
elif 'yt-dlp.py' in said and '--version' in said:
    print('2026.12.12')
elif 'pyexpat' in said:
    open(os.path.join(here, 'checked'), 'w').close()
    sys.exit(told('noxml'))
else:
    sys.exit(subprocess.call([sys.executable, *sys.argv[1:]]))
'''


def fake_python(folder):
    exe(os.path.join(folder, 'python.exe'), FAKE_PYTHON)
    exe(os.path.join(folder, 'Lib', 'site-packages', 'imageio_ffmpeg', 'binaries', 'ffmpeg-win-x86_64-v7.1.exe'), 'print("ffmpeg")')
    exe(os.path.join(folder, 'Scripts', 'deno.exe'), 'print("deno")')


class BothInstallersTest(unittest.TestCase):
    def test_every_system_gets_the_same_python(self):
        self.assertEqual(python_version('install.ps1'), python_version('install.sh'))


@unittest.skipUnless(WINDOWS, 'install.ps1 is for Windows')
class WindowsInstallTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(register, registered())
        register(None)
        for name in ('home', 'tools', 'repo'):
            folder = tempfile.TemporaryDirectory(suffix=' José 日本 & co')
            self.addCleanup(folder.cleanup)
            setattr(self, name, folder.name)
        self.app = os.path.join(self.home, 'Tape Deck')
        for name in ('helper', 'extension'):
            shutil.copytree(os.path.join(ROOT, name), os.path.join(self.repo, name), ignore=shutil.ignore_patterns('.locks', '__pycache__'))
        self.script = os.path.join(self.repo, 'helper', 'install.ps1')
        fake_python(os.path.join(self.tools, 'python'))
        self.pack()
        self.curl()

    def pack(self, flag=None):
        """Puts the stand-in Python in the archive, and its checksum in our copy of the installer."""
        if flag:
            open(os.path.join(self.tools, 'python', flag), 'w').close()
        self.archive = os.path.join(self.tools, 'python.tar.gz')
        with tarfile.open(self.archive, 'w:gz') as tar:
            tar.add(os.path.join(self.tools, 'python'), 'python')
        with open(self.archive, 'rb') as f:
            self.change(r'\b[0-9a-f]{64}\b', hashlib.sha256(f.read()).hexdigest(), 2)

    def change(self, pattern, text, times=1):
        with open(self.script, encoding='ascii') as f:
            script, found = re.subn(pattern, lambda _: text, f.read())
        self.assertEqual(found, times)
        with open(self.script, 'w', encoding='ascii') as f:
            f.write(script)

    def curl(self, code=None):
        """Stands in for curl: notes what it was asked for, then hands over our archive or does as told."""
        exe(os.path.join(self.tools, 'curl.exe'), f'''
import os, shutil, sys, time
with open({os.path.join(self.tools, 'asked')!r}, 'a') as f:
    f.write(' '.join(sys.argv[1:]) + '\\n')
target = sys.argv[sys.argv.index('-o') + 1]
{code or f'shutil.copy({self.archive!r}, target)'}
''')

    def asked(self):
        path = os.path.join(self.tools, 'asked')
        if not os.path.exists(path):
            return []
        with open(path) as f:
            return f.read().splitlines()

    def command(self, **env):
        env = {**{k: v for k, v in os.environ.items() if k.upper() != 'PSMODULEPATH'}, 'LOCALAPPDATA': self.home,
               'PATH': os.pathsep.join([self.tools, SYSTEM + r'\System32', SYSTEM]), **env}
        return {'args': [POWERSHELL, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', self.script],
                'stdin': subprocess.DEVNULL, 'text': True, 'errors': 'replace', 'env': env}

    def install(self, **env):
        done = subprocess.run(**self.command(**env), capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done.stdout

    def refused(self, **env):
        done = subprocess.run(**self.command(**env), capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertNotIn('CategoryInfo', done.stdout + done.stderr)  # plain words, not PowerShell's own report
        self.assertNotIn('helper is ready', done.stdout)
        return done.stdout + done.stderr

    def files(self):
        return sorted(os.path.relpath(os.path.join(d, n), self.app) for d, folders, names in os.walk(self.app) for n in folders + names)

    def nothing_was_made(self):
        # PowerShell keeps a folder of its own there.
        self.assertEqual([n for n in os.listdir(self.home) if n != 'Microsoft'], [])

    def runtimes(self):
        return sorted(n for n in os.listdir(self.app) if n.startswith('runtime-'))

    def current(self):
        with open(os.path.join(self.app, 'run.bat'), encoding='ascii') as f:
            return os.path.join(self.app, re.fullmatch(r'rem runtime: (.+)', f.read().splitlines()[1])[1])

    def tell(self, what):
        open(os.path.join(self.current(), 'python', what), 'w').close()

    def host(self):
        with open(registered(), encoding='utf-8') as f:
            return json.load(f)

    def start(self, **options):
        running = subprocess.Popen(as_chrome_starts_it(self.host()), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   env={'SystemRoot': SYSTEM, 'TAPEDECK_DIR': os.path.join(self.home, 'videos')}, **options)
        for stream in (running.stdin, running.stdout, running.stderr):
            self.addCleanup(stream.close)
        return running

    def ping(self, running):
        write_message(running.stdin, {'type': 'ping'})
        return read_message(running.stdout)

    def stop(self, running):
        running.stdin.close()
        self.assertEqual((running.wait(timeout=20), running.stdout.read(), running.stderr.read()), (0, b'', b''))

    def works(self, **options):
        running = self.start(**options)
        reply = self.ping(running)
        self.assertEqual(reply['ytdlp'], os.path.join(self.current(), 'bin', 'yt-dlp.py'))
        self.assertTrue(reply['ffmpeg'])
        self.stop(running)

    def test_registers_a_helper_chrome_can_start(self):
        said = self.install()
        self.assertIn('chrome://extensions', said)
        self.assertTrue(registered().startswith(self.app), registered())
        host = self.host()
        self.assertEqual(host['allowed_origins'], [f'chrome-extension://{extension_id()}/'])
        self.assertEqual((host['name'], host['type'], host['path']), ('dev.godofshinobi.tapedeck', 'stdio', os.path.join(self.app, 'run.bat')))
        with open(host['path'], encoding='ascii') as f:
            self.assertNotIn(self.repo, f.read())
        self.works()

    def test_a_program_in_the_folder_it_is_started_from_is_not_used(self):
        self.install()
        for name in ('yt-dlp.py', 'ffmpeg.exe'):
            open(os.path.join(self.tools, name), 'w').close()
        self.works(cwd=self.tools)

    def test_everything_is_in_one_runtime_folder(self):
        self.install()
        self.assertEqual(self.runtimes(), [os.path.basename(self.current())])
        self.assertTrue(self.runtimes()[0].startswith(f"runtime-{python_version('install.ps1')}."))
        self.assertEqual(sorted(os.listdir(self.current())), ['bin', 'python', 'tapedeck.py'])
        self.assertEqual(sorted(os.listdir(self.app)), ['dev.godofshinobi.tapedeck.json', 'run.bat', *self.runtimes()])

    def test_an_update_downloads_python_only_once(self):
        self.install()
        first = self.current()
        self.install()
        self.assertNotEqual(self.current(), first)
        self.assertEqual(len(self.asked()), 1, self.asked())
        self.assertRegex(self.asked()[0], r'https://github\.com/astral-sh/python-build-standalone/releases/download/\d+/cpython-[\d.]+%2B\d+-x86_64-pc-windows-msvc-')
        with open(os.path.join(self.current(), 'python', 'pip.log')) as f:
            updates = f.read().splitlines()
        self.assertEqual(len(updates), 4)
        for option in ('-I', '--isolated', '--only-binary :all:', '--upgrade', 'yt-dlp[default,curl-cffi,deno]', 'imageio-ffmpeg deno settings=nul'):
            self.assertIn(option, updates[1])
        with open(os.path.join(first, 'python', 'pip.log')) as f:
            self.assertEqual(len(f.read().splitlines()), 2)
        self.works()

    def test_an_open_tape_deck_tab_survives_an_update(self):
        self.install()
        running = self.start()
        self.ping(running)
        self.install()
        self.assertEqual(self.ping(running)['type'], 'ready')
        with open(os.path.join(self.app, 'run.bat'), 'a') as f:
            f.write('echo> "%~dp0read-on"\n')
        self.stop(running)
        self.assertNotIn('read-on', os.listdir(self.app))
        self.works()

    def test_two_copies_take_turns_with_one_post(self):
        self.install()
        running = self.start()
        write_message(running.stdin, {'type': 'download', 'items': [{'id': '1', 'url': 'https://x.com/a/status/1'}]})
        while read_message(running.stdout)['state'] in ('queued', 'downloading'):
            pass
        self.stop(running)
        self.assertEqual(os.listdir(os.path.join(self.app, '.locks')), ['1.lock'])
        self.assertNotIn('.locks', os.listdir(self.current()))

    def test_only_old_runtimes_that_nothing_uses_are_cleared_away(self):
        self.install()
        old, used, new = (os.path.join(self.app, n) for n in ('runtime-3.12.0.old', 'runtime-3.12.0.used', 'runtime-3.12.0.new'))
        for folder in (old, used, new):
            os.makedirs(os.path.join(folder, 'bin'))
        script = os.path.join(used, 'tapedeck.py')
        with open(script, 'w') as f:
            f.write('import sys; print(1, flush=True); sys.stdin.read()')
        for folder in (old, used):
            os.utime(folder, (time.time() - 7200,) * 2)
        with subprocess.Popen([sys.executable, script], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as running:
            running.stdout.readline()
            self.install()
            self.assertEqual([os.path.exists(f) for f in (old, used, new)], [False, True, True])
            running.stdin.close()

    def test_a_computer_with_an_arm_chip_gets_its_own_python(self):
        said = self.install(PROCESSOR_ARCHITECTURE='ARM64')
        self.assertNotIn('YouTube', said)
        self.assertIn('-aarch64-pc-windows-msvc-', self.asked()[0])
        with open(os.path.join(self.current(), 'python', 'pip.log')) as f:
            _, rest, deno = f.read().splitlines()
        self.assertIn(' yt-dlp[default,curl-cffi] ', rest)
        self.assertIn('--platform win_amd64', deno)  # there is none for this chip
        self.assertTrue(os.path.isfile(os.path.join(self.current(), 'bin', 'deno.exe')))

    def test_a_computer_where_deno_does_not_run_is_told_about_youtube(self):
        self.assertNotIn('YouTube', self.install())
        for name, harm in (('broken', lambda path: open(path, 'w').close()), ('refuses', lambda path: exe(path, 'raise SystemExit(1)')),
                           ('hangs', lambda path: exe(path, 'import time; time.sleep(20)')), ('missing', os.remove)):
            with self.subTest(name):
                harm(os.path.join(self.current(), 'python', 'Scripts', 'deno.exe'))
                done = subprocess.run(**self.command(TAPEDECK_DENO_SECONDS='1' if name == 'hangs' else ''), capture_output=True, timeout=60)
                self.assertEqual([x for x in done.stdout.splitlines() if 'YouTube' in x], ['Note: YouTube may not work on this computer. Everything else does.'])
                self.assertIn('helper is ready', done.stdout)
                self.assertNotIn('Traceback', done.stderr)
                self.works()

    def test_an_old_kind_of_computer_is_told_so(self):
        self.assertIn('64-bit', self.refused(PROCESSOR_ARCHITECTURE='x86'))
        self.nothing_was_made()

    def test_a_download_that_was_tampered_with_is_refused(self):
        self.curl("open(target, 'w').write('junk')")
        self.assertIn('not the file it should be', self.refused())
        self.nothing_was_made()
        self.assertIsNone(registered())

    def test_a_switch_that_fails_half_way_is_undone(self):
        self.install()
        before = self.files()
        # As Windows can: the old file is set aside and the new one never comes.
        self.change(re.escape('[IO.File]::Replace($from, $to, "$from.old")'), '[IO.File]::Move($to, "$from.old"); throw "half way"')
        self.assertIn('Nothing was changed', self.refused())
        self.assertEqual(self.files(), before)
        self.works()

    def test_a_folder_that_cannot_be_made_is_explained_once(self):
        said = self.refused(LOCALAPPDATA=r'Q:\nowhere')
        self.assertIn('Nothing was changed', said)
        self.assertNotIn('CategoryInfo', said)

    def test_no_internet_leaves_an_earlier_install_working(self):
        self.install()
        before = self.files()
        self.change(re.escape(python_version('install.ps1')), '3.13.99+20270101')
        self.curl('sys.exit(6)')
        self.assertIn('internet connection', self.refused())
        self.assertEqual(self.files(), before)
        self.works()

    def test_an_update_without_internet_does_not_claim_to_have_worked(self):
        self.install()
        self.tell('offline')
        self.curl('sys.exit(6)')
        before = self.files()
        self.assertIn('internet connection', self.refused())
        self.assertEqual(self.files(), before)
        self.works()

    def test_a_failed_update_says_so_and_leaves_the_install_working(self):
        self.install()
        self.tell('fail')
        self.pack('fail')
        before = self.files()
        said = self.refused()
        self.assertIn('ERROR: No space left on device', said)
        self.assertIn('Check your internet connection and free space', said)
        self.assertEqual(self.files(), before)
        self.works()

    def test_an_update_that_does_not_run_is_not_used(self):
        self.install()
        self.tell('noxml')
        self.pack('noxml')
        before = self.files()
        self.assertIn('does not run on this computer', self.refused())
        self.assertEqual(self.files(), before)
        self.works()

    def test_a_damaged_python_is_downloaded_again(self):
        self.install()
        for damage in (b'', b'not a program'):
            with open(os.path.join(self.current(), 'python', 'python.exe'), 'wb') as f:
                f.write(damage)
            self.install()
            self.works()
        self.tell('broken')
        self.install()
        self.assertEqual(len(self.asked()), 4)

    def test_a_damaged_copy_is_replaced_by_a_fresh_one(self):
        self.install()
        damage = [lambda: self.tell('fail'), lambda: self.tell('noxml'),
                  lambda: shutil.rmtree(os.path.join(self.current(), 'python', 'Lib', 'site-packages', 'imageio_ffmpeg'))]
        for times, harm in enumerate(damage, 2):
            with self.subTest(times):
                harm()
                self.install()
                self.assertEqual(len(self.asked()), times)
                self.works()

    def test_a_copy_that_cannot_be_deleted_does_not_keep_the_others(self):
        self.install()
        locked, other = (os.path.join(self.app, 'runtime-3.12.0.' + n) for n in 'ab')
        for folder in (locked, other):
            os.makedirs(folder)
            open(os.path.join(folder, 'file'), 'w').close()
            os.utime(folder, (time.time() - 7200,) * 2)
        with open(os.path.join(locked, 'file')):
            self.assertIn('helper is ready', self.install())
        self.assertEqual([os.path.exists(f) for f in (locked, other)], [True, False])

    def test_a_run_bat_in_use_stops_it_and_nothing_changes(self):
        self.install()
        before = self.files()
        with open(os.path.join(self.app, 'run.bat')):
            said = self.refused()
        self.assertIn('Nothing was changed', said)
        self.assertIn('run this again', said)
        self.assertEqual(self.files(), before)
        self.works()

    def test_a_run_bat_in_use_for_a_moment_is_no_problem(self):
        self.install()
        first = self.current()
        os.remove(os.path.join(first, 'python', 'checked'))
        with subprocess.Popen(**self.command(), stdout=subprocess.PIPE, stderr=subprocess.PIPE) as running:
            with open(os.path.join(self.app, 'run.bat')):
                while not any(n.endswith('checked') for n in self.files()) and running.poll() is None:
                    time.sleep(0.05)
                time.sleep(1.5)
            said = running.communicate(timeout=30)
        self.assertEqual(running.returncode, 0, said)
        self.assertNotEqual(self.current(), first)
        self.assertNotIn('.old', ' '.join(self.files()))
        self.works()

    def test_a_failure_after_the_switch_keeps_the_new_copy(self):
        in_the_way = os.path.join(self.app, 'dev.godofshinobi.tapedeck.json')
        os.makedirs(in_the_way)
        said = self.refused()
        self.assertNotIn('Nothing was changed', said)
        self.assertIn('again to finish', said)
        self.assertTrue(os.path.exists(os.path.join(self.current(), 'tapedeck.py')))
        self.assertIsNone(registered())
        os.rmdir(in_the_way)
        self.install()
        self.works()

    def test_two_installers_at_once_keep_each_others_copies(self):
        with subprocess.Popen(**self.command(), stdout=subprocess.PIPE, stderr=subprocess.PIPE) as running:
            path = os.path.join(self.app, 'run.bat')
            while not os.path.exists(path) and running.poll() is None:
                time.sleep(0.01)
            with open(path + '.other', 'w') as f:
                f.write('@echo off\nrem runtime: runtime-of-the-other\n')
            os.replace(path + '.other', path)
            said = ''.join(running.communicate(timeout=30))
        self.assertEqual(running.returncode, 0, said)
        self.assertIn('helper is ready', said)
        self.assertNotIn('Nothing was changed', said)
        self.assertEqual(len(self.runtimes()), 1)
        self.assertEqual(os.path.basename(self.current()), 'runtime-of-the-other')

    def test_a_computer_that_limits_powershell_is_told_so(self):
        limited = self.command()
        limited['args'] = [POWERSHELL, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command',
                           f"$ExecutionContext.SessionState.LanguageMode = 'ConstrainedLanguage'; & '{self.script}'; exit $LASTEXITCODE"]
        done = subprocess.run(**limited, capture_output=True, timeout=60)
        said = done.stdout + done.stderr
        self.assertEqual(done.returncode, 1, said)
        self.assertIn('This computer does not let the installer run', said)
        self.assertIn('Nothing was changed', said)
        self.assertNotIn('CategoryInfo', said)
        self.nothing_was_made()

    def test_stopping_it_by_hand_cleans_up_and_does_not_blame_the_internet(self):
        self.install()
        self.tell('hang')
        before = self.files()
        with subprocess.Popen(**self.command(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=subprocess.CREATE_NEW_CONSOLE) as running:
            for _ in range(200):
                if any(n.endswith('hanging') for n in self.files()):
                    break
                time.sleep(0.1)
            press = ('import ctypes, sys; k = ctypes.windll.kernel32; k.FreeConsole(); k.AttachConsole(int(sys.argv[1])); '
                     'k.SetConsoleCtrlHandler(None, True); sys.exit(not k.GenerateConsoleCtrlEvent(0, 0))')
            subprocess.run([sys.executable, '-c', press, str(running.pid)], check=True, timeout=20)
            said = ''.join(running.communicate(timeout=20))
        self.assertIn('Stopped. Nothing was changed.', said)
        self.assertNotIn('internet', said)
        self.assertEqual(self.files(), before)
        self.works()

    @unittest.skipUnless(os.environ.get('CI'), 'uses the real Downloads folder')
    def test_a_file_in_the_way_of_the_videos_folder_stops_it(self):
        path = os.path.expanduser(r'~\Downloads\Tape Deck')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, 'x').close()
        self.addCleanup(os.remove, path)
        self.assertIn('Tape Deck is a file', self.refused())
        self.nothing_was_made()


if __name__ == '__main__':
    unittest.main()
