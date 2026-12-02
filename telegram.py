import requests

API = "https://api.telegram.org/bot{token}/{method}"


def _chunks(text, size=4000):
    return [text[i:i + size] for i in range(0, len(text), size)] or [""]


class TelegramClient:
    def __init__(self, token, chat_id, session=None, timeout=35):
        self.token = token
        self.chat_id = chat_id
        self.session = session or requests.Session()
        self.timeout = timeout

    def _call(self, method, **params):
        # The URL contains the bot token, so requests' own error text must not reach the logs.
        try:
            resp = self.session.post(API.format(token=self.token, method=method), json=params, timeout=self.timeout)
            resp.raise_for_status()
            data = resp.json()
        except requests.RequestException as exc:
            status = getattr(exc.response, "status_code", None)
            raise RuntimeError(f"Telegram {method} failed: {status or type(exc).__name__}") from None
        if not data.get("ok"):
            raise RuntimeError(f"Telegram {method} failed: {data.get('description')}")
        return data["result"]

    def send(self, text):
        for chunk in _chunks(text):
            self._call("sendMessage", chat_id=self.chat_id, text=chunk)

    def get_updates(self, offset=None, poll_seconds=25):
        return self._call("getUpdates", offset=offset, timeout=poll_seconds, allowed_updates=["message"])
