"""Public I4 v2 stop controls for mock labels and one test-owned subprocess."""

import subprocess
import threading
import time


WALL_SECONDS = 2700
TOOL_CALLS = 100


class MockDispatcher:
    def __init__(self, clock):
        self.clock = clock
        self.deadline_ns = clock() + WALL_SECONDS * 1_000_000_000
        self.guard = threading.Lock()
        self.entered = []

    def dispatch(self, label):
        # Appending the label is the entire harmless mock handler.
        with self.guard:
            if self.clock() >= self.deadline_ns:
                return "deadline"
            if len(self.entered) >= TOOL_CALLS:
                return "tool_limit"
            self.entered.append(label)
            return "dispatched"


def stop_test_worker_at(process, deadline_ns):
    """Terminate and reap the one controlled worker when its deadline arrives."""
    remaining = max(0, deadline_ns - time.monotonic_ns()) / 1_000_000_000
    try:
        process.wait(timeout=remaining)
        return False
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)
        return True
