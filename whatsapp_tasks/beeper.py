from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import requests

DEFAULT_LIMIT = 20  # Beeper's documented maximum per page.
INITIAL_LOOKBACK_HOURS = 24


@dataclass(frozen=True)
class Message:
    id: str
    chat_id: str
    sender: str
    text: str
    timestamp: str
    network: str
    from_me: bool = False
    context: tuple = ()  # earlier messages in the chat, oldest first, as (sender, text)
    chat_type: str = ""  # "single" or "group" when Beeper reports it


def parse_message(raw: dict, network: str = "", chat_type: str = ""):
    """Map a documented Beeper message object to our minimal internal model."""
    if not isinstance(raw, dict):
        return None
    msg_id = raw.get("id")
    text = raw.get("text") or ""
    if not msg_id or not isinstance(text, str) or not text.strip():
        return None
    return Message(
        id=str(msg_id),
        chat_id=str(raw.get("chatID") or ""),
        sender=str(raw.get("senderName") or raw.get("senderID") or ""),
        text=text,
        timestamp=str(raw.get("timestamp") or ""),
        network=network,
        from_me=raw.get("isSender") is True,
        chat_type=chat_type,
    )


class BeeperClient:
    """Reads paginated incoming WhatsApp text from the local Beeper Desktop API."""

    def __init__(self, base_url, token, session=None, timeout=15):
        base_url = base_url.rstrip("/")
        self.messages_url = base_url + "/v1/messages/search"
        self.accounts_url = base_url + "/v1/accounts"
        self.headers = {"Authorization": f"Bearer {token}"}
        self.session = session or requests.Session()
        self.timeout = timeout

    def _get_json(self, url, params=None):
        resp = self.session.get(url, headers=self.headers, params=params, timeout=self.timeout)
        resp.raise_for_status()
        data = resp.json()
        if not isinstance(data, (dict, list)):
            raise RuntimeError("Beeper API returned an unexpected JSON shape")
        return data

    def _whatsapp_accounts(self):
        data = self._get_json(self.accounts_url)
        items = data if isinstance(data, list) else data.get("items", [])
        accounts = []
        for account in items:
            if not isinstance(account, dict):
                continue
            bridge = account.get("bridge") or {}
            network = str(account.get("network") or "")
            bridge_type = str(bridge.get("type") or "") if isinstance(bridge, dict) else ""
            bridge_id = str(bridge.get("id") or "") if isinstance(bridge, dict) else ""
            aid = str(account.get("accountID") or "")
            if "whatsapp" in {network.lower(), bridge_type.lower()} or "whatsapp" in bridge_id.lower() or aid.lower().startswith("local-whatsapp"):
                if aid:
                    accounts.append((aid, network or "WhatsApp"))
        return accounts

    @staticmethod
    def _start_date(since):
        if since:
            try:
                start = datetime.fromisoformat(since.replace("Z", "+00:00"))
                if start.tzinfo is None:
                    start = start.replace(tzinfo=timezone.utc)
                # Small overlap makes strict dateAfter resilient to equal timestamps and indexing delay.
                start -= timedelta(minutes=10)
                return start.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
            except (TypeError, ValueError):
                raise ValueError("since must be an ISO-8601 datetime")
        start = datetime.now(timezone.utc) - timedelta(hours=INITIAL_LOOKBACK_HOURS)
        return start.isoformat(timespec="seconds").replace("+00:00", "Z")

    def fetch_messages(self, since=None, limit=DEFAULT_LIMIT):
        limit = min(int(limit), DEFAULT_LIMIT)
        if limit < 1:
            raise ValueError("limit must be at least 1")
        accounts = self._whatsapp_accounts()
        if not accounts:
            raise RuntimeError("No WhatsApp account was returned by GET /v1/accounts")
        date_after = self._start_date(since)
        found = {}
        for account_id, network in accounts:
            cursor = None
            seen_cursors = set()
            for _ in range(1000):  # defensive cap against a broken/repeating cursor
                params = {
                    "accountIDs": [account_id],
                    "dateAfter": date_after,
                    "sender": "others",
                    "excludeLowPriority": "false",
                    "limit": limit,
                }
                if cursor is not None:
                    params.update(cursor=cursor, direction="before")
                payload = self._get_json(self.messages_url, params)
                if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
                    raise RuntimeError("Beeper message search must return an object with an items array")
                chats = payload.get("chats") or {}
                if not isinstance(chats, dict):
                    chats = {}
                for raw in payload["items"]:
                    chat = chats.get(str(raw.get("chatID") or ""), {}) if isinstance(raw, dict) else {}
                    msg_network = str(chat.get("network") or network) if isinstance(chat, dict) else network
                    chat_type = str(chat.get("type") or "") if isinstance(chat, dict) else ""
                    message = parse_message(raw, msg_network, chat_type)
                    if message and not message.from_me and "whatsapp" in (message.network + account_id).lower():
                        found[message.id] = message
                if not payload.get("hasMore"):
                    break
                next_cursor = payload.get("oldestCursor")
                if not next_cursor or next_cursor == cursor or next_cursor in seen_cursors:
                    raise RuntimeError("Beeper says more results exist but supplied no new oldestCursor")
                seen_cursors.add(next_cursor)
                cursor = next_cursor
            else:
                raise RuntimeError("Beeper pagination exceeded the safety cap")
        return sorted(found.values(), key=lambda m: (m.timestamp, m.id))
