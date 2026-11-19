import unittest

from src.telegram import TelegramClient, Update


class TelegramTest(unittest.TestCase):
    def test_accepts_only_owner_text_messages(self):
        client = TelegramClient("123456:TEST_TOKEN_VALUE", 42, request=lambda *_: {})
        owner = client.parse_update({"update_id": 7, "message": {"chat": {"id": 42}, "from": {"id": 42}, "text": "Привет"}})
        stranger = client.parse_update({"update_id": 8, "message": {"chat": {"id": 99}, "from": {"id": 99}, "text": "Привет"}})
        self.assertEqual(Update(7, 42, "Привет"), owner)
        self.assertIsNone(stranger)

    def test_ignores_non_text_and_malformed_updates(self):
        client = TelegramClient("123456:TEST_TOKEN_VALUE", 42, request=lambda *_: {})
        self.assertIsNone(client.parse_update({"update_id": 1, "message": {"chat": {"id": 42}, "photo": []}}))
        self.assertIsNone(client.parse_update({}))

    def test_poll_advances_offset_and_send_uses_owner(self):
        calls = []
        def request(method, params):
            calls.append((method, params))
            if method == "getUpdates":
                return {"ok": True, "result": [{"update_id": 4, "message": {"chat": {"id": 42}, "from": {"id": 42}, "text": "x"}}]}
            return {"ok": True}
        client = TelegramClient("123456:TEST_TOKEN_VALUE", 42, request=request)
        self.assertEqual([Update(4, 42, "x")], client.poll(0))
        client.send("answer")
        self.assertEqual(("sendMessage", {"chat_id": 42, "text": "answer"}), calls[-1])

    def test_poll_tracks_stranger_update_so_it_is_not_downloaded_forever(self):
        def request(method, params):
            return {"ok": True, "result": [{"update_id": 9, "message": {"chat": {"id": 99}, "from": {"id": 99}, "text": "x"}}]}
        client = TelegramClient("123456:TEST_TOKEN_VALUE", 42, request=request)
        self.assertEqual([], client.poll(0))
        self.assertEqual(10, client.next_offset)
