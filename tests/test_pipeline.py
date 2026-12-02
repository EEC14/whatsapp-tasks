import unittest

from bot import CommandHandler
from models import Message
from pipeline import Pipeline
from store import Store
from verifier import Correctness, Feasibility


class FakeBeeper:
    def __init__(self, messages):
        self.messages = messages

    def fetch_messages(self, since=None, limit=200):
        return list(self.messages)


class FakeVerifier:
    def __init__(self, feas, check):
        self.feas, self.check_result = feas, check

    def assess_feasibility(self, title, details):
        return self.feas

    def check_correctness(self, title, draft, details=None):
        return self.check_result


class FakeWorker:
    def draft(self, title, details):
        return "Invoice PDF attached (draft)."


class FakeTickTick:
    def __init__(self):
        self.created, self.completed = [], []

    def create_task(self, title, content):
        self.created.append(title)
        return f"tt-{len(self.created)}"

    def complete_task(self, task_id):
        self.completed.append(task_id)


class FakeTelegram:
    def __init__(self):
        self.sent = []

    def send(self, text):
        self.sent.append(text)


GOOD = Feasibility(can_agent=True, confidence=0.9, reason="document retrieval")
PASS = Correctness(correct=True, confidence=0.95, reason="matches source")
FAIL = Correctness(correct=False, confidence=0.4, reason="unverifiable")
MSG = Message(id="m1", chat_id="wa-1", sender="Anna",
              text="Hi! Can you send me the invoice PDF?", timestamp="2026-10-21T10:00:00",
              network="whatsapp")


def make(messages, feas=GOOD, check=PASS, worker=None):
    store = Store(":memory:")
    tt, tg = FakeTickTick(), FakeTelegram()
    pipe = Pipeline(store, FakeBeeper(messages), FakeVerifier(feas, check),
                    worker or FakeWorker(), tt, tg, threshold=0.8)
    return store, pipe, tt, tg


class PipelineTests(unittest.TestCase):
    def test_agent_draft_that_passes_check_notifies(self):
        store, pipe, tt, tg = make([MSG])
        summary = pipe.run_once()
        task = store.get_task(1)
        self.assertEqual(summary["agent_drafts"], 1)
        self.assertEqual(task["status"], "draft_ready")
        self.assertEqual(task["route"], "agent")
        self.assertEqual(len(tg.sent), 1)
        self.assertIn("/approve 1", tg.sent[0])
        self.assertEqual(tt.created, ["Can you send me the invoice PDF?"])

    def test_failed_check_routes_to_human_without_notification(self):
        store, pipe, _, tg = make([MSG], check=FAIL)
        pipe.run_once()
        task = store.get_task(1)
        self.assertEqual(task["status"], "open")
        self.assertEqual(task["route"], "human")
        self.assertEqual(len(tg.sent), 1)
        self.assertIn("#1 ", tg.sent[0])
        self.assertNotIn("/approve", tg.sent[0])

    def test_unverified_feasibility_routes_to_human(self):
        store, pipe, _, tg = make([MSG], feas=Feasibility(False, 0.0, "needs physical action"))
        pipe.run_once()
        self.assertEqual(store.get_task(1)["route"], "human")
        self.assertEqual(len(tg.sent), 1)
        self.assertIn("#1 ", tg.sent[0])
        self.assertNotIn("/approve", tg.sent[0])

    def test_rerun_does_not_duplicate_messages_or_tasks(self):
        store, pipe, _, _ = make([MSG])
        pipe.run_once()
        summary = pipe.run_once()
        self.assertEqual(summary["messages"], 0)
        self.assertEqual(len(store.list_all()), 1)

    def test_open_task_notified_once_across_reruns(self):
        store, pipe, _, tg = make([MSG], check=FAIL)
        pipe.run_once()
        pipe.run_once()
        self.assertEqual(len(tg.sent), 1)
        self.assertIn("1 new task(s) for you", tg.sent[0])

    def test_non_task_message_creates_nothing(self):
        chatter = Message(id="m2", chat_id="wa-1", sender="Anna", text="Good morning everyone",
                          timestamp="2026-10-21T09:00:00", network="whatsapp")
        store, pipe, _, tg = make([chatter])
        pipe.run_once()
        self.assertEqual(store.list_all(), [])
        self.assertEqual(tg.sent, [])

    def test_saved_but_unprocessed_message_is_recovered(self):
        store, pipe, _, _ = make([MSG])
        store.save_message(MSG)  # Simulate a crash after persistence but before task creation.
        summary = pipe.run_once()
        self.assertEqual(summary["tasks"], 1)
        self.assertEqual(store.get_task(1)["status"], "draft_ready")
        self.assertTrue(store.message_processed(MSG.id))

    def test_nan_confidence_routes_to_human(self):
        import math
        store, pipe, _, tg = make([MSG], feas=Feasibility(True, math.nan, "invalid"))
        pipe.run_once()
        self.assertEqual(store.get_task(1)["route"], "human")
        self.assertEqual(len(tg.sent), 1)
        self.assertIn("#1 ", tg.sent[0])
        self.assertNotIn("/approve", tg.sent[0])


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
