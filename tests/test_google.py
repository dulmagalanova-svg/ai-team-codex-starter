import tempfile
import unittest
import importlib.util
import os
from pathlib import Path
from unittest.mock import patch
from tests.test_runtime import FakeTelegram, FakeCodex
from src.runtime import Runtime
from src.telegram import Update

class GoogleTest(unittest.TestCase):
    def test_worker_stdin(self):
        import subprocess,sys
        if os.name!="posix" or os.geteuid()==0:
            self.skipTest("non-root Linux worker")
        tempbin=self.root/".local/bin"
        tempbin.mkdir(parents=True)
        fake=tempbin/"gwscli"
        fake.write_text("#!/bin/sh\ntest -z \"$TELEGRAM_BOT_TOKEN$GBRAIN_BEARER\" || exit 4\ntest \"$1 $2\" = 'calendar list_events' || exit 2\necho '{\"events\":[{\"summary\":\"TEST_EVENT\",\"start\":{\"date\":\"2026-12-15\"}}]}'\n")
        fake.chmod(0o700)
        def invoke():
            return subprocess.check_output([sys.executable,"-B","-m","src.google_read"],
                env=dict(os.environ, HOME=str(self.root), TELEGRAM_BOT_TOKEN="fake", GBRAIN_BEARER="fake"),
                input=b"/calendar\n").decode()
        self.assertIn("не подключ",invoke())
        (self.root/".google-v6-enabled").touch()
        self.assertIn("TEST_EVENT",invoke())

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_disabled_does_not_consult_model(self):
        tel = FakeTelegram([Update(1,42,"/calendar")])
        Runtime(tel, FakeCodex(), self.root).tick()
        self.assertIn("не подключ", tel.sent[0])
        self.assertFalse((self.root/"history.jsonl").exists())

    def test_command_does_not_trigger_outbox(self):
        self.assertTrue(importlib.util.find_spec("src.google_read"))
        tel = FakeTelegram([Update(1,42,"/drive Пример"),Update(2,42,"Обычная задача")])
        with patch("src.google_read.request", return_value="[[SEND_FILE:outbox/doc.txt]]") as call:
            Runtime(tel, FakeCodex(), self.root, google=True).tick()
        call.assert_called_once_with("/drive Пример")
        self.assertEqual(tel.sent, ["[[SEND_FILE:outbox/doc.txt]]","Ответ: Обычная задача"])
        self.assertNotIn("Пример", (self.root/"history.jsonl").read_text(encoding="utf-8"))
        self.assertEqual("3",(self.root/"offset.txt").read_text())

    def test_fixed_reads(self):
        self.assertTrue(importlib.util.find_spec("src.google_read"))
        from src.google_read import read
        outputs = iter(['{"items":[{"summary":"Тест","start":{"dateTime":"2026-12-15T13:00:00Z"}}]}',
                        '{"files":[{"title":"Проверка MCP","id":"abc-1","description":"PRIVATE"}]}'])
        calls=[]
        def run(args):
            calls.append(args)
            return next(outputs)
        self.assertIn("13:00",read("/calendar",run))
        answer=read("/drive Проверка MCP",run)
        self.assertIn("abc-1",answer)
        self.assertNotIn("PRIVATE",answer)
        self.assertEqual(calls,[["calendar","list_events"],["drive","search_files","--query=title contains 'Проверка MCP'"]])
        for bad in ["/drive a' or true", "/calendar delete", "/drive --token=test","/gmail", "/drive x\nbad"]:
            with self.assertRaises(ValueError):
                read(bad,run)
        self.assertEqual(2,len(calls))

    def test_malformed_not_empty(self):
        self.assertTrue(importlib.util.find_spec("src.google_read"))
        from src.google_read import read
        for bad in ['bad','{}','{"error":"PRIVATE"}','{"items":["bad"]}']:
            with self.assertRaises(ValueError):
                read("/calendar",lambda cmd:bad)
        self.assertIn("нет",read("/calendar",lambda cmd:'{"items":[]}').lower())

    def test_enable_only_after_both(self):
        self.assertTrue(importlib.util.find_spec("google_workspace_setup"))
        from google_workspace_setup import configure
        flag=self.root/"ready"
        def fail(text):
            if text.startswith("/drive"):
                raise ValueError()
        with self.assertRaises(ValueError):
            configure(flag,fail)
        self.assertFalse(flag.exists())
        configure(flag,lambda text:None)
        self.assertTrue(flag.is_file())
        with self.assertRaises(ValueError):
            configure(flag, fail)
        self.assertFalse(flag.exists())
        configure(flag, lambda text: None)
        configure(flag,fail,disable=True)
        self.assertFalse(flag.exists())
