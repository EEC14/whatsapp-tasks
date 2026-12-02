import os
import sqlite3
import tempfile
import unittest

from models import Message
from store import Store


class StoreStateTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.msg = Message("m1", "c1", "Alice", "Please call Sam", "2026-01-01T00:00:00Z", "WhatsApp")
        self.store.save_message(self.msg)
        self.task_id, created = self.store.add_or_get_task("m1", "Call Sam", self.msg.text)
        self.assertTrue(created)

    def tearDown(self):
        self.store.close()

    def test_new_requires_explicit_route_before_open(self):
        with self.assertRaises(ValueError):
            self.store.update_task(self.task_id, status="open")
        self.store.update_task(self.task_id, status="open", route="human")
        self.assertEqual(self.store.get_task(self.task_id)["status"], "open")

    def test_done_is_terminal(self):
        self.store.update_task(self.task_id, status="open", route="human")
        self.store.update_task(self.task_id, status="done")
        with self.assertRaises(ValueError):
            self.store.update_task(self.task_id, status="open")

    def test_new_task_can_be_marked_done_through_declared_states(self):
        self.store.update_task(self.task_id, status="open", route="human")
        self.store.update_task(self.task_id, status="done")
        self.assertEqual(self.store.get_task(self.task_id)["status"], "done")

    def test_unknown_states_rejected_and_empty_filter_safe(self):
        with self.assertRaises(ValueError):
            self.store.update_task(self.task_id, status="waiting_on_someone")
        with self.assertRaises(ValueError):
            self.store.update_task(self.task_id, ticktick_sync_state="maybe")
        self.assertEqual(self.store.list_tasks([]), [])

    def test_sqlite_rejects_undeclared_states_even_if_bypassing_store(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.conn.execute("UPDATE tasks SET status='waiting' WHERE id=?", (self.task_id,))
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.conn.execute("UPDATE tasks SET ticktick_sync_state='maybe' WHERE id=?", (self.task_id,))
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.conn.execute("UPDATE tasks SET route='someone_else' WHERE id=?", (self.task_id,))
        self.store.conn.rollback()

    def test_ticktick_sync_claim_is_atomic_and_not_reclaimed(self):
        self.store.update_task(self.task_id, status="open", route="human")
        self.assertTrue(self.store.claim_ticktick_sync(self.task_id))
        self.assertFalse(self.store.claim_ticktick_sync(self.task_id))
        self.assertEqual(self.store.get_task(self.task_id)["ticktick_sync_state"], "syncing")

    def test_message_processing_flag_is_separate_and_recoverable(self):
        self.assertFalse(self.store.message_processed("m1"))
        self.store.mark_message_processed("m1")
        self.assertTrue(self.store.message_processed("m1"))

    def test_legacy_invalid_state_is_migrated(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "old.db")
            conn = sqlite3.connect(path)
            conn.executescript("""
                CREATE TABLE messages (id TEXT PRIMARY KEY, chat_id TEXT, sender TEXT, text TEXT,
                    timestamp TEXT, network TEXT, created_at TEXT);
                INSERT INTO messages VALUES ('old-m', 'c', 'A', 'x', '2026-01-01', 'WhatsApp', '2026-01-01');
                CREATE TABLE tasks (id INTEGER PRIMARY KEY AUTOINCREMENT, source_message_id TEXT,
                    title TEXT, details TEXT, route TEXT, status TEXT, draft TEXT, verdict_reason TEXT,
                    ticktick_id TEXT, created_at TEXT, updated_at TEXT, UNIQUE(source_message_id,title));
                INSERT INTO tasks VALUES (1, 'old-m', 'old task', 'x', 'weird-route', 'undeclared', NULL,
                    NULL, NULL, '2026-01-01', '2026-01-01');
            """)
            conn.commit(); conn.close()
            migrated = Store(path)
            task = migrated.get_task(1)
            self.assertEqual((task["route"], task["status"], task["ticktick_sync_state"]),
                             ("human", "open", "unknown"))
            self.assertIn("undeclared task status", task["verdict_reason"])
            self.assertEqual(migrated.conn.execute("PRAGMA foreign_key_check").fetchall(), [])
            migrated.close()


if __name__ == "__main__":
    unittest.main()
