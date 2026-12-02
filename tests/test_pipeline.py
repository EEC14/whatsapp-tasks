import unittest

from whatsapp_tasks.beeper import Message
from whatsapp_tasks.pipeline import Pipeline
from whatsapp_tasks.store import Store


class FakeBeeper:
    def __init__(self, messages):
        self.messages = messages

    def fetch_messages(self, since=None, limit=20):
        return list(self.messages)


class FakeFilter:
    """Treats questions as tasks."""

    def task_from(self, msg):
        return (msg.text, msg.text) if "?" in msg.text else None


class FakeDrafter:
    def __init__(self, text="Invoice PDF attached (draft)."):
        self.text = text

    def draft(self, title, details):
        return self.text


class FakeTickTick:
    enabled = True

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


MSG = Message(id="m1", chat_id="wa-1", sender="Anna",
              text="Hi! Can you send me the invoice PDF?", timestamp="2026-10-21T10:00:00",
              network="whatsapp")


def make(messages, drafter=FakeDrafter()):
    store = Store(":memory:")
    tt, tg = FakeTickTick(), FakeTelegram()
    return store, Pipeline(store, FakeBeeper(messages), FakeFilter(), drafter, tt, tg), tt, tg


class PipelineTests(unittest.TestCase):
    def test_draft_is_sent_for_review(self):
        store, pipe, tt, tg = make([MSG])
        summary = pipe.run_once()
        task = store.get_task(1)
        self.assertEqual(summary["agent_drafts"], 1)
        self.assertEqual(task["status"], "draft_ready")
        self.assertEqual(task["route"], "agent")
        self.assertEqual(len(tg.sent), 1)
        self.assertIn("/approve 1", tg.sent[0])
        self.assertEqual(tt.created, [MSG.text])

    def test_without_a_draft_the_task_goes_to_human(self):
        for drafter in (None, FakeDrafter(None), FakeDrafter("  ")):
            store, pipe, _, tg = make([MSG], drafter)
            pipe.run_once()
            task = store.get_task(1)
            self.assertEqual((task["status"], task["route"]), ("open", "human"))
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
        store, pipe, _, tg = make([MSG], drafter=None)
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


if __name__ == "__main__":
    unittest.main()
