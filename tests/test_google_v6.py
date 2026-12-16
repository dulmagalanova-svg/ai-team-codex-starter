import tempfile,unittest,importlib.util,os
import contextlib
import io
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

    def service(self):
        system = self.old.parent / "system"
        folder = system / "ai-agent.service.d"
        folder.mkdir(parents=True)
        conf = folder / "90-gbrain.conf"
        env = self.old.parent / "gbrain/ai-agent.env"
        env.parent.mkdir()
        env.write_text("GBRAIN_BEARER=test-only\n")
        env.chmod(0o600)
        conf.write_text(f"[Service]\nEnvironmentFile={env}\n")
        props = dict(LoadState="loaded", User="", ActiveState="active",
                     WorkingDirectory=str(self.old), FragmentPath=str(system/"ai-agent.service"),
                     DropInPaths=str(conf), EnvironmentFiles=f"{env} (ignore_errors=no)",
                     ExecStartPre="", ExecStartPost="", ExecStart=str(self.old/"start.sh"),
                     NeedDaemonReload="no")
        overrides = patch.multiple(self.u, SYSTEM=system, OLD=self.old, NEW=self.new,
                                   DROP=folder/"90-google-v6.conf", GBRAIN_ENV=env,
                                   show=props.__getitem__)
        overrides.start()
        self.addCleanup(overrides.stop)
        binaries = patch.object(self.u.shutil, "which", return_value="/usr/bin/test")
        binaries.start()
        self.addCleanup(binaries.stop)
        return props, conf, env

    def test_check_accepts_only_existing_gbrain_and_keeps_files(self):
        props, conf, env = self.service()
        before = (conf.read_bytes(), env.read_bytes())
        self.assertTrue(self.u.check())
        self.assertEqual(before, (conf.read_bytes(), env.read_bytes()))
        self.assertFalse(self.u.DROP.exists())

    def test_plain_service_needs_no_gbrain(self):
        props, conf, env = self.service()
        props.update(DropInPaths="", EnvironmentFiles="")
        conf.unlink()
        env.unlink()
        self.assertFalse(self.u.check())

    def test_switch_and_rollback_leave_gbrain_in_place(self):
        props, conf, env = self.service()
        before = (conf.read_bytes(), env.read_bytes())
        enabled = self.u.check()
        def show(key, unit=None):
            if unit == self.u.SOCK:
                return "active"
            return props[key]
        def ctl(*args):
            if args == ("daemon-reload",):
                active = self.u.DROP.exists()
                props.update(User="ai-lesson" if active else "", MainPID="123",
                             WorkingDirectory=str(self.new if active else self.old),
                             DropInPaths=str(conf)+(" "+str(self.u.DROP) if active else ""))
        with patch.object(self.u, "show", show), patch.object(self.u, "ctl", ctl), \
             patch.object(self.u.time, "sleep"):
            self.u.switch(lambda: self.u.transfer(self.old,self.new,os.getuid(),os.getgid()), enabled)
            self.assertTrue(self.u.DROP.is_file())
            self.assertNotIn("test-only", (self.new/".env").read_text())
            self.assertEqual(before, (conf.read_bytes(), env.read_bytes()))
            with contextlib.redirect_stdout(io.StringIO()):
                self.u.revert()
            self.assertFalse(self.u.DROP.exists())
            self.assertEqual(before, (conf.read_bytes(), env.read_bytes()))

    def test_reload_cannot_silently_drop_gbrain(self):
        props, conf, env = self.service()
        props.update(User="ai-lesson", WorkingDirectory=str(self.new), MainPID="123",
                     DropInPaths=str(self.u.DROP), EnvironmentFiles="")
        self.u.DROP.touch()
        def show(key, unit=None):
            return props[key]
        with patch.object(self.u, "show", show), patch.object(self.u,"ctl"), \
             patch.object(self.u.time,"sleep"), self.assertRaises(ValueError):
            self.u.start(expect_gbrain=True)

    def test_reject_other_effective_service_settings(self):
        props, conf, env = self.service()
        for key, value in (("DropInPaths", str(conf)+" /other.conf"),
                           ("EnvironmentFiles", str(env)+" (ignore_errors=yes)"),
                           ("EnvironmentFiles", str(env)+" (ignore_errors=no) /other"),
                           ("DropInPaths", ""), ("EnvironmentFiles", ""),
                           ("ExecStartPre", "custom"), ("ExecStartPost", "custom"),
                           ("NeedDaemonReload", "yes")):
            with self.subTest(key=key, value=value), patch.dict(props, {key:value}):
                with self.assertRaises(ValueError):
                    self.u.check()

    def test_reject_unexpected_directives_and_secret_files(self):
        _, conf, env = self.service()
        for path, data in ((conf, " Environment=EXTRA=1\n"), (conf, "User=root\n"),
                           (env, " PATH=/tmp\n"), (env, "GBRAIN_BEARER=duplicate\n")):
            original = path.read_text()
            path.write_text(original+data)
            with self.subTest(data=data), self.assertRaises(ValueError) as err:
                self.u.check()
            self.assertNotIn("test-only", str(err.exception))
            path.write_text(original)
        for mode in (0o644, 0o700, 0o200):
            env.chmod(mode)
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                self.u.check()
        env.chmod(0o600)
        real = env.rename(env.with_suffix(".other"))
        env.symlink_to(real)
        with self.assertRaises(ValueError):
            self.u.check()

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
        def start(expect_gbrain=None):
            calls.append(conf.exists())
            if conf.exists():
                raise RuntimeError()
        with patch.object(self.u,"DROP",conf),patch.object(self.u,"start",start),patch.object(self.u,"ctl"), \
             contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(RuntimeError):
                self.u.switch(lambda:None, False)
        self.assertEqual([True,False],calls)
        self.assertFalse(conf.exists())
