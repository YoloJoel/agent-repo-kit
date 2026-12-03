"""Offline synthetic controls. No model, tool adapter, or live host is used."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest

from fixtures.i4_mock_budget import MockDispatcher, stop_test_worker_at


class MockClock:
    now_ns = 0

    def __call__(self):
        return self.now_ns


class I4BudgetPreflightTests(unittest.TestCase):
    def test_matched_arms_each_reserve_only_one_last_slot(self):
        for arm in ("baseline", "kit"):
            with self.subTest(arm=arm):
                dispatcher = MockDispatcher(MockClock())
                for index in range(99):
                    self.assertEqual(dispatcher.dispatch(f"initial-{index}"), "dispatched")
                labels = ("direct-mock", "nested-mock", "no-hook-mock")
                ready = threading.Barrier(len(labels), timeout=5)

                def compete(label):
                    ready.wait()
                    return label, dispatcher.dispatch(label)

                with ThreadPoolExecutor(max_workers=len(labels)) as pool:
                    outcomes = dict(pool.map(compete, labels))
                self.assertCountEqual(outcomes.values(), ["dispatched", "tool_limit", "tool_limit"])
                self.assertEqual(len(dispatcher.entered), 100)
                self.assertEqual(dispatcher.entered[-1], next(label for label in labels
                                                              if outcomes[label] == "dispatched"))
                self.assertEqual(dispatcher.dispatch("one-more"), "tool_limit")
                self.assertEqual(len(dispatcher.entered), 100)

    def test_waiting_call_checks_the_monotonic_deadline_at_dispatch(self):
        clock = MockClock()
        clock.now_ns = 99
        dispatcher = MockDispatcher(clock)
        deadline = 99 + 2700 * 1_000_000_000
        clock.now_ns = deadline - 1
        queued = "queued-in-time"
        self.assertEqual(dispatcher.dispatch("last-in-time"), "dispatched")
        clock.now_ns = deadline
        self.assertEqual(dispatcher.dispatch(queued), "deadline")
        clock.now_ns += 1
        self.assertEqual(dispatcher.dispatch("one-tick-late"), "deadline")
        self.assertEqual(dispatcher.entered, ["last-in-time"])

    def test_wall_deadline_terminates_the_in_flight_test_subprocess(self):
        with tempfile.TemporaryDirectory(prefix="i4-mock-stop-") as directory:
            entered, completed = Path(directory) / "entered", Path(directory) / "completed"
            code = ("from pathlib import Path; import sys, time; "
                    "Path(sys.argv[1]).touch(); time.sleep(60); Path(sys.argv[2]).touch()")
            process = subprocess.Popen([sys.executable, "-I", "-S", "-c", code, str(entered), str(completed)])
            try:
                ready_by = time.monotonic() + 5
                while not entered.exists() and process.poll() is None and time.monotonic() < ready_by:
                    time.sleep(0.01)
                self.assertTrue(entered.exists(), "worker never entered its controlled handler")
                self.assertIsNone(process.poll())
                deadline = time.monotonic_ns() + 50_000_000
                self.assertTrue(stop_test_worker_at(process, deadline))
                self.assertGreaterEqual(time.monotonic_ns(), deadline)
                self.assertNotIn(process.poll(), (None, 0))
                self.assertFalse(completed.exists())
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=5)
