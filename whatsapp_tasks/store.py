import sqlite3
from datetime import datetime, timedelta, timezone

from .beeper import Message

TASK_STATUSES = {"new", "open", "draft_ready", "done"}
TASK_ROUTES = {None, "agent", "human"}
TICKTICK_STATES = {"pending", "syncing", "synced", "unknown", "failed", "not_configured"}
TRANSITIONS = {
    "new": {"open", "draft_ready"},
    "open": {"done"},
    "draft_ready": {"open", "done"},
    "done": set(),
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    chat_id TEXT,
    sender TEXT,
    text TEXT,
    timestamp TEXT,
    network TEXT,
    created_at TEXT NOT NULL,
    processed_at TEXT
);
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_message_id TEXT NOT NULL REFERENCES messages(id),
    title TEXT NOT NULL,
    details TEXT,
    route TEXT CHECK (route IS NULL OR route IN ('agent', 'human')),
    status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'open', 'draft_ready', 'done')),
    draft TEXT,
    verdict_reason TEXT,
    ticktick_id TEXT,
    ticktick_sync_state TEXT NOT NULL DEFAULT 'pending'
        CHECK (ticktick_sync_state IN ('pending', 'syncing', 'synced', 'unknown', 'failed', 'not_configured')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (source_message_id, title),
    CHECK ((status = 'new' AND route IS NULL) OR (status <> 'new' AND route IS NOT NULL))
);
CREATE TABLE IF NOT EXISTS metadata (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

ALLOWED_FIELDS = {"route", "status", "draft", "verdict_reason", "ticktick_id", "ticktick_sync_state"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str):
        self.conn = sqlite3.connect(path, timeout=30)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA busy_timeout = 30000")
        self.conn.executescript(SCHEMA)

    def save_message(self, msg: Message) -> None:
        self.conn.execute(
            "INSERT OR IGNORE INTO messages (id, chat_id, sender, text, timestamp, network, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (msg.id, msg.chat_id, msg.sender, msg.text, msg.timestamp, msg.network, _now()),
        )
        self.conn.commit()

    def recent_messages(self, msg: Message, limit=6, hours=6):
        """Earlier incoming messages from the same chat, oldest first, as (sender, text)."""
        try:
            start = datetime.fromisoformat(msg.timestamp.replace("Z", "+00:00")) - timedelta(hours=hours)
        except ValueError:
            return ()
        rows = self.conn.execute(
            "SELECT sender, text, timestamp FROM messages WHERE chat_id=? AND id<>? "
            "AND (timestamp<? OR (timestamp=? AND id<?)) ORDER BY timestamp DESC, id DESC LIMIT ?",
            (msg.chat_id, msg.id, msg.timestamp, msg.timestamp, msg.id, limit),
        ).fetchall()
        recent = []
        for sender, text, timestamp in rows:
            try:
                if datetime.fromisoformat(timestamp.replace("Z", "+00:00")) >= start:
                    recent.append((sender, text))
            except (TypeError, ValueError):
                continue
        return tuple(reversed(recent))

    def message_processed(self, message_id: str) -> bool:
        row = self.conn.execute("SELECT processed_at FROM messages WHERE id=?", (message_id,)).fetchone()
        return bool(row and row[0])

    def mark_message_processed(self, message_id: str) -> None:
        self.conn.execute("UPDATE messages SET processed_at=? WHERE id=?", (_now(), message_id))
        self.conn.commit()

    def add_or_get_task(self, source_message_id: str, title: str, details: str):
        """Return (id, created); existing pending tasks remain recoverable after a crash."""
        now = _now()
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO tasks (source_message_id, title, details, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (source_message_id, title, details, now, now),
        )
        self.conn.commit()
        row = self.conn.execute(
            "SELECT id FROM tasks WHERE source_message_id=? AND title=?", (source_message_id, title)
        ).fetchone()
        return int(row[0]), cur.rowcount == 1

    def update_task(self, task_id: int, **fields) -> None:
        unknown = set(fields) - ALLOWED_FIELDS
        if unknown:
            raise ValueError(f"unknown task fields: {sorted(unknown)}")
        if not fields:
            return
        if "status" in fields and fields["status"] not in TASK_STATUSES:
            raise ValueError(f"invalid task status: {fields['status']!r}")
        if "route" in fields and fields["route"] not in TASK_ROUTES:
            raise ValueError(f"invalid task route: {fields['route']!r}")
        if "ticktick_sync_state" in fields and fields["ticktick_sync_state"] not in TICKTICK_STATES:
            raise ValueError(f"invalid TickTick sync state: {fields['ticktick_sync_state']!r}")

        current = self.get_task(task_id)
        if current is None:
            raise KeyError(f"task {task_id} does not exist")
        new_status = fields.get("status", current["status"])
        new_route = fields.get("route", current["route"])
        if new_status != current["status"] and new_status not in TRANSITIONS[current["status"]]:
            raise ValueError(f"illegal task transition: {current['status']} -> {new_status}")
        if (new_status == "new") != (new_route is None):
            raise ValueError("new tasks must have no route; routed tasks must declare 'agent' or 'human'")
        assignments = ", ".join(f"{name} = ?" for name in fields)
        self.conn.execute(
            f"UPDATE tasks SET {assignments}, updated_at = ? WHERE id = ?",
            (*fields.values(), _now(), task_id),
        )
        self.conn.commit()

    def claim_ticktick_sync(self, task_id: int) -> bool:
        """Atomically claim a safe-to-attempt create, preventing concurrent duplicates."""
        cur = self.conn.execute(
            "UPDATE tasks SET ticktick_sync_state='syncing', updated_at=? "
            "WHERE id=? AND ticktick_sync_state IN ('pending', 'not_configured')",
            (_now(), task_id),
        )
        self.conn.commit()
        return cur.rowcount == 1

    def mark_ticktick_not_configured(self, task_id: int) -> None:
        self.conn.execute(
            "UPDATE tasks SET ticktick_sync_state='not_configured', updated_at=? "
            "WHERE id=? AND ticktick_sync_state IN ('pending', 'not_configured')",
            (_now(), task_id),
        )
        self.conn.commit()

    def get_task(self, task_id: int):
        row = self.conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return dict(row) if row else None

    def list_tasks(self, statuses):
        statuses = list(statuses)
        if not statuses:
            return []
        if any(s not in TASK_STATUSES for s in statuses):
            raise ValueError("unknown task status in filter")
        placeholders = ",".join("?" for _ in statuses)
        rows = self.conn.execute(
            f"SELECT * FROM tasks WHERE status IN ({placeholders}) ORDER BY id", statuses
        ).fetchall()
        return [dict(r) for r in rows]

    def list_all(self):
        return [dict(r) for r in self.conn.execute("SELECT * FROM tasks ORDER BY id").fetchall()]

    def get_metadata(self, key: str):
        row = self.conn.execute("SELECT value FROM metadata WHERE key=?", (key,)).fetchone()
        return row[0] if row else None

    def set_metadata(self, key: str, value: str):
        self.conn.execute(
            "INSERT INTO metadata(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
        self.conn.commit()

    def close(self):
        self.conn.close()

    def __del__(self):
        try:
            self.conn.close()
        except Exception:
            pass
