"""Exhaustive finite-state checks corresponding to formal/TaskState.lean.

These complement (but do not substitute for) compiling the Lean proof.
"""
import unittest

from store import TASK_ROUTES, TASK_STATUSES, TRANSITIONS, TICKTICK_STATES


class StateModelTests(unittest.TestCase):
    def test_every_transition_stays_in_declared_states(self):
        for source, targets in TRANSITIONS.items():
            self.assertIn(source, TASK_STATUSES)
            self.assertTrue(targets <= TASK_STATUSES)

    def test_done_has_no_state_changing_outgoing_transition(self):
        self.assertEqual(TRANSITIONS["done"], set())

    def test_route_and_ticktick_enums_are_closed(self):
        self.assertEqual(TASK_ROUTES, {None, "agent", "human"})
        self.assertEqual(TICKTICK_STATES,
                         {"pending", "syncing", "synced", "unknown", "failed", "not_configured"})

    def test_all_status_route_combinations_are_classified(self):
        valid = {("new", None)} | {
            (status, route)
            for status in TASK_STATUSES - {"new"}
            for route in {"agent", "human"}
        }
        combinations = {(status, route) for status in TASK_STATUSES for route in TASK_ROUTES}
        self.assertEqual(len(valid), 7)
        for status, route in combinations:
            declared_by_invariant = (status == "new" and route is None) or (
                status != "new" and route in {"agent", "human"}
            )
            self.assertEqual((status, route) in valid, declared_by_invariant)
        self.assertNotIn(("new", "human"), valid)
        self.assertNotIn(("done", None), valid)


if __name__ == "__main__":
    unittest.main()
