import json
import unittest
from types import SimpleNamespace

from whatsapp_tasks.claude import ClaudeDrafter
from whatsapp_tasks.beeper import Message
from whatsapp_tasks.pipeline import Pipeline
from whatsapp_tasks.store import Store

MSG = Message(id="m1", chat_id="wa-1", sender="Anna", text="Can you confirm you got my note?",
              timestamp="2026-12-01T10:00:00", network="whatsapp")


ALWAYS_TASK = SimpleNamespace(task_from=lambda msg: (msg.text, msg.text))


class FakeClient:
    def __init__(self, can_complete=True, draft="Yes, got it!", stop_reason="end_turn"):
        self.payload = {"can_complete": can_complete, "draft": draft}
        self.stop_reason = stop_reason
        self.calls = []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(stop_reason=self.stop_reason, content=[
            SimpleNamespace(type="thinking", thinking=""),
            SimpleNamespace(type="text", text=json.dumps(self.payload))])


def run_pipeline(client):
    store, sent = Store(":memory:"), []
    Pipeline(store, SimpleNamespace(fetch_messages=lambda since=None, limit=20: [MSG]),
             ALWAYS_TASK, ClaudeDrafter(client, "claude-haiku-5-5"),
             SimpleNamespace(enabled=False), SimpleNamespace(send=sent.append)).run_once()
    return store.get_task(1), sent


class ClaudeDrafterTests(unittest.TestCase):
    def test_single_haiku_call_and_draft_for_approval(self):
        client = FakeClient()
        task, sent = run_pipeline(client)
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(client.calls[0]["model"], "claude-haiku-5-5")
        self.assertIn(MSG.text, client.calls[0]["messages"][0]["content"])
        self.assertEqual((task["status"], task["draft"]), ("draft_ready", "Yes, got it!"))
        self.assertIn("/approve 1", sent[0])

    def test_no_draft_possible_goes_to_human(self):
        task, sent = run_pipeline(FakeClient(can_complete=False, draft=""))
        self.assertEqual((task["status"], task["route"]), ("open", "human"))
        self.assertIn("1 new task(s) for you", sent[0])

    def test_no_key_means_no_drafter(self):
        self.assertIsNone(ClaudeDrafter.create("", "claude-haiku-5-5"))

    def test_refusal_and_truncation_go_to_human(self):
        for reason in ("refusal", "max_tokens"):
            task, _ = run_pipeline(FakeClient(stop_reason=reason))
            self.assertEqual(task["status"], "open")
            self.assertIn("draft failed", task["verdict_reason"])


if __name__ == "__main__":
    unittest.main()
