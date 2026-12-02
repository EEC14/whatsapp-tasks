import unittest
from unittest.mock import patch

from main import run_bot
from store import Store


class StopLoop(Exception):
    pass


class FakeTelegram:
    def __init__(self):
        self.calls = []

    def get_updates(self, offset):
        self.calls.append(offset)
        if len(self.calls) == 1:
            return [{"update_id": 55, "message": {"chat": {"id": "42"}}}]  # non-text update
        raise RuntimeError("stop polling")


class Handler:
    def __init__(self, store):
        self.store = store

    def handle(self, chat_id, text):
        return None


class TelegramOffsetTests(unittest.TestCase):
    def test_non_text_update_advances_persistent_offset(self):
        store = Store(":memory:")
        telegram = FakeTelegram()
        with patch("main.time.sleep", side_effect=StopLoop):
            with self.assertRaises(StopLoop):
                run_bot(telegram, Handler(store))
        self.assertEqual(store.get_metadata("telegram_update_offset"), "56")
        self.assertEqual(telegram.calls, [None, 56])
        store.close()


if __name__ == "__main__":
    unittest.main()
