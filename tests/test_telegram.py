import unittest

import requests

from telegram import TelegramClient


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


if __name__ == "__main__":
    unittest.main()
