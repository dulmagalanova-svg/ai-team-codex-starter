import tempfile,unittest,importlib.util,os
from pathlib import Path
from unittest.mock import patch

@unittest.skipUnless(os.name == "posix" and os.uname().sysname == "Linux", "Ubuntu installer")
class UpgradeTests(unittest.TestCase):
    def test_only_runtime_files(self):
        files = dict(self.u.code())
        self.assertIn(Path("src/google_read.py"), files)
        self.assertIn(Path("google_workspace_setup.py"), files)
        self.assertIn(Path("src/main.py"), files)
        self.assertFalse(any(path.parts[0] in {".env", ".state", "agent-workspace", ".git"} for path in files))
        for path, content in files.items():
            if path.suffix == ".py":
                compile(content, str(path), "exec")

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.old=Path(tmp.name)/"old"
        self.new=self.old.parent/"new"
        self.new.mkdir()
        (self.old/"agent-workspace/.agents").mkdir(parents=True)
        (self.old/".state/attachments").mkdir(parents=True)
        (self.old/"agent-workspace/AGENTS.md").write_text("Личность")
        (self.old/".state/offset.txt").write_text("125")
        (self.old/".state/history.jsonl").write_text("Тест")
        (self.old/".env").write_text(f"AGENT_WORKSPACE={self.old}/agent-workspace\nAGENT_STATE_DIR={self.old}/.state\nAGENT_ATTACHMENTS_DIR={self.old}/.state/attachments\nAGENT_NAME=Demo\nTELEGRAM_OWNER_ID=123\nTELEGRAM_BOT_TOKEN=123456:example_only_123\nGROQ_API_KEY=demo\n")
        self.assertIsNotNone(importlib.util.find_spec("google_v6"))
        import google_v6 as upgrade
        self.u=upgrade

    def test_preserve(self):
        old=(self.old/".env").read_bytes()
        self.u.transfer(self.old,self.new,os.getuid(),os.getgid())
        self.assertEqual((self.old/".env").read_bytes(),old)
        self.assertEqual((self.new/".state/history.jsonl").read_text(),"Тест")
        self.assertEqual((self.new/"agent-workspace/AGENTS.md").read_text(),"Личность")
        self.assertEqual((self.new/".state/offset.txt").read_text(),"125")
        self.assertIn("GROQ_API_KEY=demo",(self.new/".env").read_text())
        self.assertIn(str(self.new),(self.new/".env").read_text())
        self.assertEqual((self.new/".env").stat().st_mode & 0o777,0o600)
        with self.assertRaises(Exception):
            self.u.transfer(self.old,self.new,os.getuid(),os.getgid())

    def test_symlink(self):
        (self.old/".state/foreign").symlink_to(self.old/".env")
        with self.assertRaises(ValueError):
            self.u.validate(self.old)
    def test_custom_path(self):
        file=self.old/".env"
        file.write_text(file.read_text().replace("/agent-workspace","/another"))
        with self.assertRaises(ValueError):
            self.u.validate(self.old)
    def test_rollback(self):
        folder=self.old/"overrides"
        folder.mkdir()
        conf=folder/"override.conf"
        calls=[]
        def start():
            calls.append(conf.exists())
            if conf.exists():
                raise RuntimeError()
        with patch.object(self.u,"DROP",conf),patch.object(self.u,"start",start),patch.object(self.u,"ctl"):
            with self.assertRaises(RuntimeError):
                self.u.switch(lambda:None)
        self.assertEqual([True,False],calls)
        self.assertFalse(conf.exists())
