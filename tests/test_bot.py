import unittest
from unittest.mock import patch

from whatsapp_tasks.bot import CommandHandler, run_bot
from whatsapp_tasks.store import Store

from .test_pipeline import MSG, make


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
        with patch("whatsapp_tasks.bot.time.sleep", side_effect=StopLoop):
            with self.assertRaises(StopLoop):
                run_bot(telegram, Handler(store))
        self.assertEqual(store.get_metadata("telegram_update_offset"), "56")
        self.assertEqual(telegram.calls, [None, 56])
        store.close()


class CommandTests(unittest.TestCase):
    def setUp(self):
        self.store, self.pipe, self.tt, self.tg = make([MSG])
        self.pipe.run_once()
        self.handler = CommandHandler(self.store, self.tt, allowed_chat_id="42")

    def test_approve_marks_done_and_completes_in_ticktick(self):
        reply = self.handler.handle("42", "/approve 1")
        self.assertIn("approved", reply)
        self.assertEqual(self.store.get_task(1)["status"], "done")
        self.assertEqual(self.tt.completed, ["tt-1"])

    def test_reject_returns_task_to_user(self):
        self.handler.handle("42", "/reject 1")
        task = self.store.get_task(1)
        self.assertEqual((task["status"], task["route"], task["draft"]), ("open", "human", None))

    def test_unauthorized_chat_is_ignored(self):
        self.assertIsNone(self.handler.handle("99", "/approve 1"))
        self.assertEqual(self.store.get_task(1)["status"], "draft_ready")

    def test_tasks_list_shows_open_items(self):
        self.assertIn("#1 [draft_ready]", self.handler.handle("42", "/tasks"))

    def test_done_handles_new_pending_task(self):
        new_id, _ = self.store.add_or_get_task("m1", "Pending task", "details")
        reply = self.handler.handle("42", f"/done {new_id}")
        self.assertIn("marked done", reply)
        self.assertEqual(self.store.get_task(new_id)["status"], "done")


if __name__ == "__main__":
    unittest.main()
