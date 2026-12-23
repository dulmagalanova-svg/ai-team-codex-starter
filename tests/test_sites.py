import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from src.runtime import Runtime
from src.telegram import TelegramClient


class GoogleBundle(unittest.TestCase):
    @unittest.skipUnless(sys.platform.startswith("linux"), "Google v6 targets Ubuntu")
    def test_google_bundle_runtime_imports_in_isolation(self):
        import google_v6
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        bundle = Path(temp.name)
        for path, data in google_v6.code():
            target = bundle / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        result = subprocess.run(
            [sys.executable, "-IB", "-c",
             "import sys; sys.path.insert(0, '.'); from src.runtime import Runtime"],
            cwd=bundle, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


class Scenario(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.space = self.root/'workspace'
        self.space.mkdir()
        self.messages, self.files = [], []
        self.queue = []
        self.seq = 0

        def request(method, data):
            if method == 'getUpdates':
                return {'result': self.queue}
            self.messages.append(data['text'])
            return {'ok': True}
        self.tg = TelegramClient('unit', 42, request=request,
             upload=lambda path, caption: self.files.append((path.name, path.read_bytes())))
        self.restart()

    def restart(self):
        self.runtime = Runtime(self.tg, object(), self.root/'state', workspace=self.space)

    def send(self, line, owner=42, **fields):
        self.seq += 1
        self.queue = [{'update_id':self.seq, 'message':dict(
            {'chat':{'id':owner}, 'from':{'id':owner}, 'text':line}, **fields)}]
        before = len(self.messages)
        self.runtime.tick()
        return '\n'.join(self.messages[before:])

    def test_published_gap(self):
        self.assertIn('Coder Sites',self.send('/doctor'))
        self.assertIn('lime',self.send('/site new lime'))
        self.assertTrue(self.files[-1][0].endswith('.txt'))
        self.restart()
        self.assertIn('HTML',self.send('/site preview lime'))
        self.assertIn('Маникюр',self.files[-1][1].decode())
