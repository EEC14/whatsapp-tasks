import tempfile
import unittest
from pathlib import Path

import requests

from whatsapp_tasks.beeper import BeeperClient
from whatsapp_tasks.config import save_env
from whatsapp_tasks.telegram import TelegramClient
from whatsapp_tasks.ticktick import BASE_URL, TickTickClient
from whatsapp_tasks.ticktick_auth import code_from


class Response:
    def __init__(self, data=None, status=200, text=""):
        self.data = data
        self.status_code = status
        self.text = text

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code), response=self)

    def json(self):
        if self.data is None:
            raise ValueError("empty body")
        return self.data


class FakeSession:
    def __init__(self, gets=None, posts=None):
        self.gets = list(gets or [])
        self.posts = list(posts or [])
        self.get_calls = []
        self.post_calls = []

    def get(self, url, **kwargs):
        self.get_calls.append((url, kwargs))
        return self.gets.pop(0)

    def post(self, url, **kwargs):
        self.post_calls.append((url, kwargs))
        return self.posts.pop(0)


class BeeperClientTests(unittest.TestCase):
    def test_api_filtering_and_cursor_pagination(self):
        accounts = Response([
            {"accountID": "local-whatsapp_1", "network": "WhatsApp", "bridge": {"type": "whatsapp"}},
            {"accountID": "telegram", "network": "Telegram", "bridge": {"type": "telegram"}},
        ])
        page1 = Response({
            "items": [{"id": "m1", "chatID": "c1", "senderName": "A", "text": "Please send invoice",
                       "timestamp": "2026-01-01T10:00:00Z", "isSender": False}],
            "chats": {"c1": {"network": "WhatsApp"}},
            "hasMore": True, "oldestCursor": "older-1",
        })
        page2 = Response({
            "items": [{"id": "m2", "chatID": "c1", "senderName": "Me", "text": "ignored",
                       "timestamp": "2026-01-01T09:00:00Z", "isSender": True}],
            "chats": {"c1": {"network": "WhatsApp"}},
            "hasMore": False, "oldestCursor": "older-2",
        })
        session = FakeSession(gets=[accounts, page1, page2])
        client = BeeperClient("http://localhost:23373", "secret", session=session)
        messages = client.fetch_messages(since="2026-01-01T10:00:00Z", limit=200)
        self.assertEqual([m.id for m in messages], ["m1"])
        self.assertEqual(len(session.get_calls), 3)  # accounts + both pages
        first_params = session.get_calls[1][1]["params"]
        second_params = session.get_calls[2][1]["params"]
        self.assertEqual(session.get_calls[1][0], "http://localhost:23373/v1/messages/search")
        self.assertEqual(first_params["accountIDs"], ["local-whatsapp_1"])
        self.assertEqual(first_params["sender"], "others")
        self.assertEqual(first_params["limit"], 20)
        self.assertIn("dateAfter", first_params)
        self.assertNotIn("after", first_params)
        self.assertEqual(second_params["cursor"], "older-1")
        self.assertEqual(second_params["direction"], "before")

    def test_no_whatsapp_account_is_explicit_error(self):
        client = BeeperClient("http://localhost:23373", "secret", session=FakeSession(gets=[Response([])]))
        with self.assertRaises(RuntimeError):
            client.fetch_messages()


class TickTickClientTests(unittest.TestCase):
    def test_create_task_path_body_and_id(self):
        session = FakeSession(posts=[Response({"id": "tt-1"})])
        client = TickTickClient("token", "project-7", session=session)
        self.assertEqual(client.create_task("Title", "Details"), "tt-1")
        url, kwargs = session.post_calls[0]
        self.assertEqual(url, f"{BASE_URL}/task")
        self.assertEqual(kwargs["json"], {"title": "Title", "content": "Details", "projectId": "project-7"})

    def test_create_task_handles_documented_empty_created_response(self):
        session = FakeSession(posts=[Response(None, status=201)])
        client = TickTickClient("token", "project-7", session=session)
        self.assertIsNone(client.create_task("Title", "Details"))

    def test_completion_requires_project_and_task_in_path(self):
        session = FakeSession(posts=[Response(None)])
        client = TickTickClient("token", "project-7", session=session)
        client.complete_task("task-4")
        url, kwargs = session.post_calls[0]
        self.assertEqual(url, f"{BASE_URL}/project/project-7/task/task-4/complete")
        self.assertNotIn("json", kwargs)

    def test_unconfigured_client_makes_no_http_call(self):
        session = FakeSession()
        client = TickTickClient("", "", session=session)
        self.assertIsNone(client.create_task("title", "content"))
        with self.assertRaises(RuntimeError):
            client.complete_task("id")
        self.assertEqual(session.post_calls, [])


class FailingSession:
    def __init__(self, status):
        self.status = status

    def post(self, url, **kwargs):
        if self.status is None:
            raise requests.ConnectionError(f"could not reach {url}")
        resp = requests.Response()
        resp.status_code, resp.url = self.status, url
        return resp


class TelegramErrorTests(unittest.TestCase):
    def test_errors_never_contain_the_token(self):
        for status, expected in ((None, "ConnectionError"), (401, "401")):
            with self.assertRaises(RuntimeError) as caught:
                TelegramClient("SECRET", "1", session=FailingSession(status)).send("hi")
            self.assertNotIn("SECRET", str(caught.exception))
            self.assertIn(expected, str(caught.exception))
            self.assertTrue(caught.exception.__suppress_context__)


class TickTickAuthTests(unittest.TestCase):
    def test_code_requires_matching_state(self):
        self.assertEqual(code_from("http://localhost:8080/?code=abc&state=s\n", "s"), "abc")
        for bad in ("http://localhost:8080/?code=abc&state=other", "http://localhost:8080/?state=s", "abc"):
            with self.assertRaises(SystemExit):
                code_from(bad, "s")

    def test_save_env_replaces_only_its_own_line(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / ".env"
            path.write_text("# note\nA=1\nTOKEN=old\nB=2\n")
            save_env("TOKEN", "new", path)
            save_env("C", "3", path)
            self.assertEqual(path.read_text(), "# note\nA=1\nTOKEN=new\nB=2\nC=3\n")



if __name__ == "__main__":
    unittest.main()
