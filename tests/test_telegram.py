import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from src.telegram import TelegramClient, Update


class TelegramTest(unittest.TestCase):
    def test_multiuser_mode_accepts_two_ids_and_surfaces_stranger_for_denial(self):
        client = TelegramClient(
            "123456:TEST_TOKEN_VALUE", {42, 77}, request=lambda *_: {},
            include_unauthorized=True,
        )
        owner = client.parse_update({
            "update_id": 1,
            "message": {"chat": {"id": 42}, "from": {"id": 42}, "text": "owner"},
        })
        admin = client.parse_update({
            "update_id": 2,
            "message": {"chat": {"id": 77}, "from": {"id": 77}, "text": "admin"},
        })
        stranger = client.parse_update({
            "update_id": 3,
            "message": {"chat": {"id": 99}, "from": {"id": 99}, "text": "stranger"},
        })
        self.assertTrue(owner.authorized)
        self.assertTrue(admin.authorized)
        self.assertFalse(stranger.authorized)
        self.assertEqual(99, stranger.sender_id)

    def test_accepts_largest_photo_with_caption(self):
        client = TelegramClient(
            "123456:TEST_TOKEN_VALUE", {42}, request=lambda *_: {},
        )
        update = client.parse_update({
            "update_id": 4,
            "message": {
                "chat": {"id": 42},
                "from": {"id": 42},
                "caption": "Сделай в этом стиле",
                "photo": [
                    {"file_id": "small", "file_size": 100, "width": 90, "height": 90},
                    {"file_id": "large", "file_size": 1000, "width": 1280, "height": 1280},
                ],
            },
        })
        self.assertEqual("large", update.photo_file_id)
        self.assertEqual(1000, update.photo_file_size)
        self.assertEqual("Сделай в этом стиле", update.text)

    def test_accepts_only_owner_text_messages(self):
        client = TelegramClient("123456:TEST_TOKEN_VALUE", 42, request=lambda *_: {})
        owner = client.parse_update({"update_id": 7, "message": {"chat": {"id": 42}, "from": {"id": 42}, "text": "Привет"}})
        stranger = client.parse_update({"update_id": 8, "message": {"chat": {"id": 99}, "from": {"id": 99}, "text": "Привет"}})
        self.assertEqual(Update(7, 42, "Привет", sender_id=42), owner)
        self.assertIsNone(stranger)

    def test_ignores_non_text_and_malformed_updates(self):
        client = TelegramClient("123456:TEST_TOKEN_VALUE", 42, request=lambda *_: {})
        self.assertIsNone(client.parse_update({"update_id": 1, "message": {"chat": {"id": 42}, "photo": []}}))
        self.assertIsNone(client.parse_update({}))

    def test_accepts_owner_voice_and_rejects_stranger_voice(self):
        client = TelegramClient("123456:TEST_TOKEN_VALUE", 42, request=lambda *_: {})
        owner = client.parse_update({
            "update_id": 10,
            "message": {
                "chat": {"id": 42},
                "from": {"id": 42},
                "voice": {"file_id": "voice-owner"},
            },
        })
        stranger = client.parse_update({
            "update_id": 11,
            "message": {
                "chat": {"id": 99},
                "from": {"id": 99},
                "voice": {"file_id": "voice-stranger"},
            },
        })
        self.assertEqual(Update(10, 42, "", "voice-owner", sender_id=42), owner)
        self.assertIsNone(stranger)

    def test_accepts_owner_document_with_caption_and_rejects_stranger(self):
        client = TelegramClient("123456:TEST_TOKEN_VALUE", 42, request=lambda *_: {})
        owner = client.parse_update({
            "update_id": 12,
            "message": {
                "chat": {"id": 42},
                "from": {"id": 42},
                "caption": "Сделай краткое резюме",
                "document": {
                    "file_id": "document-owner",
                    "file_name": "brief.pdf",
                    "mime_type": "application/pdf",
                    "file_size": 1234,
                },
            },
        })
        stranger = client.parse_update({
            "update_id": 13,
            "message": {
                "chat": {"id": 99},
                "from": {"id": 99},
                "document": {"file_id": "document-stranger", "file_name": "x.pdf"},
            },
        })
        self.assertEqual("document-owner", owner.document_file_id)
        self.assertEqual("brief.pdf", owner.document_file_name)
        self.assertEqual("Сделай краткое резюме", owner.text)
        self.assertEqual(1234, owner.document_file_size)
        self.assertIsNone(stranger)

    def test_download_voice_resolves_file_then_downloads_it(self):
        calls = []

        def request(method, params):
            calls.append((method, params))
            return {"ok": True, "result": {"file_path": "voice/file_1.oga"}}

        def download(remote_path, destination):
            calls.append(("download", remote_path, destination.name))
            destination.write_bytes(b"voice")

        client = TelegramClient(
            "123456:TEST_TOKEN_VALUE", 42, request=request, download=download
        )
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "voice.oga"
            client.download_voice("file-id", destination)
            self.assertEqual(b"voice", destination.read_bytes())
        self.assertEqual(("getFile", {"file_id": "file-id"}), calls[0])
        self.assertEqual(("download", "voice/file_1.oga", "voice.oga"), calls[1])

    def test_download_document_and_send_document_use_file_transport(self):
        calls = []

        def request(method, params):
            calls.append((method, params))
            return {"ok": True, "result": {"file_path": "documents/report.pdf"}}

        def download(remote_path, destination):
            calls.append(("download", remote_path, destination.name))
            destination.write_bytes(b"pdf")

        def upload(path, caption):
            calls.append(("upload", path.name, caption))

        client = TelegramClient(
            "123456:TEST_TOKEN_VALUE", 42, request=request, download=download,
            upload=upload,
        )
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "report.pdf"
            client.download_document("file-id", destination)
            client.send_document(destination, "Готово")
        self.assertEqual(("download", "documents/report.pdf", "report.pdf"), calls[1])
        self.assertEqual(("upload", "report.pdf", "Готово"), calls[2])

    def test_default_document_upload_builds_multipart_request(self):
        captured = {}

        def urlopen(request, timeout):
            captured["request"] = request
            captured["timeout"] = timeout
            return BytesIO(b'{"ok": true}')

        client = TelegramClient("123456:TEST_TOKEN_VALUE", 42, request=lambda *_: {})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "result.txt"
            path.write_text("hello", encoding="utf-8")
            with patch("src.telegram.urllib.request.urlopen", side_effect=urlopen):
                client.send_document(path, "Готово")
        body = captured["request"].data
        self.assertIn(b'name="chat_id"', body)
        self.assertIn(b"42", body)
        self.assertIn(b'filename="result.txt"', body)
        self.assertIn(b"hello", body)

    def test_poll_advances_offset_and_send_uses_owner(self):
        calls = []
        def request(method, params):
            calls.append((method, params))
            if method == "getUpdates":
                return {"ok": True, "result": [{"update_id": 4, "message": {"chat": {"id": 42}, "from": {"id": 42}, "text": "x"}}]}
            return {"ok": True}
        client = TelegramClient("123456:TEST_TOKEN_VALUE", 42, request=request)
        self.assertEqual([Update(4, 42, "x", sender_id=42)], client.poll(0))
        client.send("answer")
        self.assertEqual(("sendMessage", {"chat_id": 42, "text": "answer"}), calls[-1])

    def test_poll_tracks_stranger_update_so_it_is_not_downloaded_forever(self):
        def request(method, params):
            return {"ok": True, "result": [{"update_id": 9, "message": {"chat": {"id": 99}, "from": {"id": 99}, "text": "x"}}]}
        client = TelegramClient("123456:TEST_TOKEN_VALUE", 42, request=request)
        self.assertEqual([], client.poll(0))
        self.assertEqual(10, client.next_offset)

    def test_long_answers_are_split_below_telegram_limit(self):
        calls = []

        def request(method, params):
            calls.append((method, params))
            return {"ok": True}

        client = TelegramClient("123456:TEST_TOKEN_VALUE", 42, request=request)
        client.send("x" * 9001)

        messages = [params["text"] for method, params in calls if method == "sendMessage"]
        self.assertEqual([4000, 4000, 1001], [len(message) for message in messages])
        self.assertTrue(all(len(message) <= 4096 for message in messages))
