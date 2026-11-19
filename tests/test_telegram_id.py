import unittest

from telegram_id import find_user_ids


class TelegramIdTest(unittest.TestCase):
    def test_returns_only_private_matching_sender_and_chat_ids(self):
        payload = {"result": [
            {"message": {"from": {"id": 42}, "chat": {"id": 42}}},
            {"message": {"from": {"id": 42}, "chat": {"id": -100}}},
            {"edited_message": {"from": {"id": 99}, "chat": {"id": 99}}},
        ]}
        self.assertEqual([42], find_user_ids(payload))
