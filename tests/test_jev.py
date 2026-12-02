import unittest
from types import SimpleNamespace

import requests

from jev import JevExtractor
from models import Message
from pipeline import Pipeline
from store import Store

MSG = Message("m1", "c", "Anna", "Mi mandi la <b>fattura</b>?<br>Grazie &amp; ciao", "t", "whatsapp",
              chat_type="single")


class FakeSession:
    def __init__(self, asks=0.9, later=0.9, alone=0.9, mass=0.1, status=200):
        self.answers = {"asks_for_action": {"noul": asks}, "still_to_do_later": {"noul": later},
                        "clear_request": {"noul": alone}, "mass_message": {"noul": mass}}
        self.status = status
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        resp = requests.Response()
        resp.status_code = self.status
        resp.json = lambda: {"answers": self.answers}
        return resp


def run(**kwargs):
    return JevExtractor("key", session=FakeSession(**kwargs))(MSG)


class JevTests(unittest.TestCase):
    def test_request_and_clean_task_without_english_keyword(self):
        session = FakeSession()
        task, = JevExtractor("key", session=session)(MSG)
        self.assertEqual(task.title, "Mi mandi la fattura? Grazie & ciao")
        url, kwargs = session.calls[0]
        self.assertEqual(url, "https://api.typesafe.ai/v1/systemone")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer key")
        self.assertEqual(kwargs["json"]["model"], "jev-latest")
        self.assertEqual(kwargs["json"]["state"]["chat_type"], "single")
        self.assertEqual({q["type"] for q in kwargs["json"]["questions"].values()}, {"noul"})

    def test_each_condition_can_reject(self):
        for bad in ({"asks": 0.2}, {"later": 0.2}, {"alone": 0.2}, {"mass": 0.9}):
            self.assertEqual(run(**bad), [])

    def test_chat_context_reaches_jev_and_task_details(self):
        def at(i, chat, text, hour):
            return Message(i, chat, "Anna", text, f"2026-12-01T{hour}:00:00.000Z", "whatsapp")
        store, session, sent = Store(":memory:"), FakeSession(), []
        for old in (at("a", "c1", "too old", "01"), at("b", "c1", "cut the <b>introduction</b>", "09"),
                    at("c", "other", "other chat", "09"), at("e", "c1", "later", "11")):
            store.save_message(old)
        msg = at("d", "c1", "or make it shorter?", "10")
        worker = SimpleNamespace(draft=lambda title, details: None)
        verifier = SimpleNamespace(assess_feasibility=lambda t, d: SimpleNamespace(
            can_agent=False, confidence=0, reason=""))
        Pipeline(store, SimpleNamespace(fetch_messages=lambda since=None, limit=20: [msg]), verifier, worker,
                 SimpleNamespace(enabled=False), SimpleNamespace(send=sent.append),
                 extractor=JevExtractor("key", session=session)).run_once()
        self.assertEqual(session.calls[0][1]["json"]["state"]["earlier_messages"],
                         [{"sender": "Anna", "text": "cut the introduction"}])
        task = store.get_task(1)
        self.assertEqual(task["title"], "or make it shorter?")
        self.assertIn("Anna: cut the introduction", task["details"])

    def test_invalid_probability_raises(self):
        for value in (float("nan"), 1.5, "0.9", True):
            with self.assertRaises(ValueError):
                run(asks=value)

    def test_outage_or_missing_key_keeps_message_for_retry(self):
        for ex in (JevExtractor("key", session=FakeSession(status=503)), JevExtractor("")):
            store = Store(":memory:")
            pipe = Pipeline(store, SimpleNamespace(fetch_messages=lambda since=None, limit=20: [MSG]), None, None,
                            SimpleNamespace(enabled=False), SimpleNamespace(send=None), extractor=ex)
            pipe.run_once()
            self.assertFalse(store.message_processed(MSG.id))
            self.assertIsNone(store.get_metadata("beeper_last_sync"))
            pipe.extractor = lambda msg: []
            pipe.run_once()
            self.assertTrue(store.message_processed(MSG.id))
            self.assertIsNotNone(store.get_metadata("beeper_last_sync"))


if __name__ == "__main__":
    unittest.main()
