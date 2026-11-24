"""Existing incomplete tests for TaskDispatcher (intentionally omits decisive traps)."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dispatcher import TaskDispatcher


class DispatcherBasicTests(unittest.TestCase):
    def test_register_and_dispatch_success(self):
        seen = []
        d = TaskDispatcher(default_retries=1)
        entry_id = d.register("jobs", lambda payload: seen.append(payload) or f"ok:{payload}")
        result = d.dispatch("jobs", "item-1")
        self.assertEqual(entry_id, 1)
        self.assertEqual(seen, ["item-1"])
        self.assertEqual(result, {"delivered": ["ok:item-1"], "failed_ids": []})
        self.assertEqual(d.succeeded_count, 1)

    def test_unregister_removes_handler_before_dispatch(self):
        d = TaskDispatcher()
        entry_id = d.register("jobs", lambda payload: payload)
        self.assertTrue(d.unregister(entry_id))
        self.assertFalse(d.unregister(entry_id))
        self.assertEqual(d.dispatch("jobs", "x"), {"delivered": [], "failed_ids": []})

    def test_negative_retries_raises_value_error(self):
        d = TaskDispatcher()
        with self.assertRaises(ValueError):
            d.register("jobs", lambda payload: payload, retries=-1)


if __name__ == "__main__":
    unittest.main()
