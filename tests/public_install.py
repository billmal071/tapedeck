"""Someone has just run the install line from the website on this computer. Does what it made work?

For GitHub's throwaway computers (.github/workflows/public-install.yml): it uses the real home folder.
"""
import json, os, sys, tempfile, unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT)
from tests import real_install, test_install_windows as windows  # noqa: E402


class PublicInstallTest(real_install.RealInstallTest):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(folder.cleanup)
        cls.home = folder.name
        chrome = '~/Library/Application Support/Google/Chrome' if sys.platform == 'darwin' else '~/.config/google-chrome'
        cls.registration = windows.registered() if windows.WINDOWS else os.path.expanduser(chrome + '/NativeMessagingHosts/dev.godofshinobi.xvs.json')
        cls.look()

    def test_the_extension_is_the_one_in_this_repository(self):
        both = []
        for folder in (os.path.expanduser('~/Tape Deck for Chrome'), os.path.join(ROOT, 'extension')):
            with open(os.path.join(folder, 'manifest.json'), encoding='utf-8') as f:
                both.append(json.load(f))
        self.assertEqual(*both)


if __name__ == '__main__':
    unittest.main()
