import base64, hashlib, io, json, os, subprocess, sys, tempfile, unittest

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

if __name__ == '__main__':
    unittest.main()
