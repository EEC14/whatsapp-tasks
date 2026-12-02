import sqlite3
import unittest

from whatsapp_tasks.beeper import Message
from whatsapp_tasks.store import TASK_STATUSES, TRANSITIONS, Store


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

    def test_transitions_use_declared_states(self):
        self.assertEqual(set(TRANSITIONS), TASK_STATUSES)
        self.assertTrue(all(targets <= TASK_STATUSES for targets in TRANSITIONS.values()))


if __name__ == "__main__":
    unittest.main()
