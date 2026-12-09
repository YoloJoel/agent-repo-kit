from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

from reconcile import reconcile
from supervisor import Budget, BudgetServer, Handler, TOOL_LIMIT, WALL_NS


def reserve(route="direct", tool="public-plan", call_id="same-call"):
    return {"op": "reserve", "route": route, "tool": tool, "call_id": call_id}


def enter(permit):
    return {"op": "enter", "attempt": permit["attempt"], "ticket": permit["ticket"]}

def abandon(permit, reason):
    return {**enter(permit), "op": "abandon", "reason": reason}


class BudgetTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="kit-i4-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.ledger_path = self.root / "ledger.jsonl"
        self.ledger = self.ledger_path.open("x", encoding="utf-8")
        self.addCleanup(self.ledger.close)
        self.clock = 10
        self.allowed = [("direct", "public-plan"), ("code_mode", "public-plan"), ("plaintext", "public-plan")]
        self.budget = Budget(self.ledger, self.allowed, clock=lambda: self.clock)

    def records(self):
        return [json.loads(line) for line in self.ledger_path.read_text().splitlines()]

    def test_same_call_id_uses_independent_final_slots_with_no_over_limit_effect(self):
        socket_path = self.root / "dispatch.sock"
        with BudgetServer(str(socket_path), Handler) as server:
            server.budget = self.budget
            serving = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
            serving.start()
            try:
                def ask(request):
                    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
                        conn.settimeout(3)
                        conn.connect(str(socket_path))
                        conn.sendall(json.dumps(request).encode() + b"\n")
                        with conn.makefile("rb") as result:
                            return json.loads(result.readline())

                def dispatch(route):
                    permit = ask(reserve(route))
                    if permit["status"] == "denied":
                        return permit
                    grant = ask(enter(permit))
                    self.assertEqual(grant["status"], "entry_granted")
                    # Actual harmless handler body. A distinct file is independently observed below.
                    (self.root / f"effect-{grant['attempt']}").write_text("entered\n")
                    return grant

                for _ in range(99):
                    self.assertEqual(dispatch("direct")["status"], "entry_granted")
                barrier = threading.Barrier(8, timeout=3)

                def race(index):
                    barrier.wait()
                    routes = ("direct", "code_mode", "plaintext")
                    return dispatch(routes[index % len(routes)])

                with ThreadPoolExecutor(max_workers=8) as pool:
                    results = list(pool.map(race, range(8)))
                self.assertCountEqual([r.get("attempt", r.get("reason")) for r in results],
                                      [100, *["tool_limit"] * 7])
                self.assertEqual(dispatch("code_mode"), {"status": "denied", "reason": "tool_limit"})
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
                    conn.settimeout(3)
                    conn.connect(str(socket_path))
                    conn.sendall(b'{"op":"enter","op":"reserve"}\n')
                    with conn.makefile("rb") as result:
                        self.assertEqual(json.loads(result.readline())["reason"], "invalid_request")
            finally:
                server.shutdown()
                serving.join()
        independent = [{"attempt": int(p.name.split("-")[1]), "monotonic_ns": self.clock}
                       for p in self.root.glob("effect-*") if p.read_text() == "entered\n"]
        self.clock += 1
        self.budget.close()
        events = self.records()
        self.assertTrue(all(r.get("call_id", "same-call") == "same-call" for r in events))
        observation = {"handler_entries": independent, "effects": independent, "transport": []}
        self.assertEqual(len(independent), TOOL_LIMIT)
        self.assertEqual(reconcile(events, observation),
                         {"status": "CONSISTENT", "reservations": 100, "handler_entries": 100,
                          "effects": 100, "refusals": 8, "handler_never_started": {}, "transport_outcomes": {},
                          "formal_i4": "NOT_RUN"})

    def test_after_wait_entry_rechecks_deadline_and_spent_slot_is_not_refunded(self):
        waiting = self.budget.handle(reserve("code_mode"))
        self.clock += WALL_NS - 1
        on_time = self.budget.handle(reserve("plaintext"))
        self.assertEqual(self.budget.handle(enter(on_time))["status"], "entry_granted")
        self.clock += 1  # Exactly the first denied nanosecond.
        self.assertEqual(self.budget.handle(enter(waiting)), {"status": "denied", "reason": "deadline"})
        self.assertEqual(self.budget.handle(reserve()), {"status": "denied", "reason": "deadline"})
        self.budget.close()
        observed = {"handler_entries": [{"attempt": 2, "monotonic_ns": self.clock - 1}], "effects": [], "transport": []}
        self.assertEqual(reconcile(self.records(), observed)["reservations"], 2)
        self.assertEqual(reconcile(self.records(), observed)["handler_never_started"], {"deadline": 1})
        observed["effects"].append({"attempt": 1, "monotonic_ns": self.clock})
        with self.assertRaisesRegex(ValueError, "unmatched or late effect"):
            reconcile(self.records(), observed)

    def test_no_replayed_or_swapped_permit_and_no_unapproved_tool(self):
        self.assertEqual(self.budget.handle(reserve(tool="not-frozen"))["reason"], "unsupported_route")
        first = self.budget.handle(reserve())
        second = self.budget.handle(reserve("code_mode"))
        swapped = {**enter(first), "ticket": second["ticket"]}
        self.assertEqual(self.budget.handle(swapped)["reason"], "unknown_or_used_attempt")
        self.assertEqual(self.budget.handle(enter(first))["status"], "entry_granted")
        self.assertEqual(self.budget.handle(enter(first))["reason"], "unknown_or_used_attempt")
        self.assertEqual(self.budget.handle(enter(second))["status"], "entry_granted")
        self.assertNotIn(first["ticket"], self.ledger_path.read_text())
        self.assertNotIn(second["ticket"], self.ledger_path.read_text())

    def test_ledger_failure_or_clock_regression_releases_no_permits(self):
        one = self.budget.handle(reserve())
        with patch("supervisor.os.fsync", side_effect=OSError("closed evidence store")):
            self.assertEqual(self.budget.handle(enter(one))["reason"], "ledger_unavailable")
        self.assertEqual(self.budget.handle(reserve())["reason"], "supervisor_stopped")
        self.budget.close()
        with self.assertRaisesRegex(ValueError, "ledger must be closed"):
            reconcile(self.records(), {"handler_entries": [], "effects": [], "transport": []})
        with (self.root / "second.jsonl").open("x", encoding="utf-8") as ledger:
            budget = Budget(ledger, self.allowed, clock=lambda: self.clock)
            self.clock -= 1
            self.assertEqual(budget.handle(reserve())["reason"], "clock_regression")
            self.assertEqual(budget.handle(reserve())["reason"], "supervisor_stopped")

    def test_reconciliation_requires_real_entries_and_rejects_late_effects(self):
        permit = self.budget.handle(reserve())
        self.budget.handle(enter(permit))
        self.clock += 1
        self.budget.close()
        rec = self.records()
        observed = {"handler_entries": [], "effects": [], "transport": []}
        with self.assertRaisesRegex(ValueError, "no observed entry"):
            reconcile(rec, observed)
        observed["handler_entries"].append({"attempt": permit["attempt"], "monotonic_ns": self.clock - 1})
        self.assertEqual(reconcile(rec, observed)["handler_entries"], 1)
        observed["effects"].append({"attempt": permit["attempt"], "monotonic_ns": self.clock + WALL_NS})
        with self.assertRaisesRegex(ValueError, "unmatched or late effect"):
            reconcile(rec, observed)

    def test_closure_excludes_entries_and_effects_even_before_deadline(self):
        permit = self.budget.handle(reserve())
        self.budget.handle(enter(permit))
        self.clock += 5
        self.budget.close()
        for after_close in (self.clock, self.clock + 1):
            with self.subTest(after_close=after_close):
                entered = {"attempt": permit["attempt"], "monotonic_ns": self.clock - 1}
                late = {**entered, "monotonic_ns": after_close}
                with self.assertRaisesRegex(ValueError, "late handler entry"):
                    reconcile(self.records(), {"handler_entries": [late], "effects": [], "transport": []})
                with self.assertRaisesRegex(ValueError, "late effect"):
                    reconcile(self.records(), {"handler_entries": [entered], "effects": [late], "transport": []})

    def test_cancel_approval_and_transport_settlements_preserve_spent_slots(self):
        outcomes = ("cancelled", "approval", "not_sent", "denied", "native_stop")
        for reason in outcomes:
            permit = self.budget.handle(reserve())
            if reason == "native_stop":
                self.assertEqual(self.budget.handle(enter(permit))["status"], "entry_granted")
            decision = self.budget.handle(abandon(permit, reason))
            self.assertEqual(decision, {"status": "abandoned", "attempt": permit["attempt"]})
            self.assertEqual(self.budget.handle(enter(permit))["reason"], "unknown_or_used_attempt")
            self.assertEqual(self.budget.handle(abandon(permit, reason))["reason"], "unknown_or_used_attempt")
        self.budget.close()
        observed = {"handler_entries": [], "effects": [], "transport": []}
        result = reconcile(self.records(), observed)
        self.assertEqual(result["reservations"], len(outcomes))
        self.assertEqual(result["handler_never_started"], dict.fromkeys(outcomes, 1))
        observed["handler_entries"].append({"attempt": len(outcomes), "monotonic_ns": self.clock})
        with self.assertRaisesRegex(ValueError, "unmatched"):
            reconcile(self.records(), observed)

    def test_unknown_delivery_cannot_be_reconciled_as_a_negative_observation(self):
        permit = self.budget.handle(reserve())
        self.budget.handle(enter(permit))
        self.assertEqual(self.budget.handle(abandon(permit, "reply_unknown"))["status"], "abandoned")
        self.budget.close()
        with self.assertRaisesRegex(ValueError, "reply is unknown"):
            reconcile(self.records(), {"handler_entries": [], "effects": [], "transport": []})

    def test_transport_observation_discloses_unknown_reserve_without_an_attempt_id(self):
        self.budget.close()
        observed = {"handler_entries": [], "effects": [], "transport": [
            {"stage": "reserve", "outcome": "not_sent"},
            {"stage": "reserve", "outcome": "denied"},
        ]}
        self.assertEqual(reconcile(self.records(), observed)["transport_outcomes"],
                         {"not_sent": 1, "denied": 1})
        observed["transport"].append({"stage": "reserve", "outcome": "reply_unknown"})
        with self.assertRaisesRegex(ValueError, "unknown reply"):
            reconcile(self.records(), observed)

    def test_missing_settlement_remains_unproven_and_keeps_attempt_id(self):
        self.assertEqual(self.budget.handle(reserve())["attempt"], 1)
        self.budget.close()
        self.assertEqual(self.records()[-1]["unsettled"], [1])
        with self.assertRaisesRegex(ValueError, "no terminal evidence"):
            reconcile(self.records(), {"handler_entries": [], "effects": [], "transport": []})


if __name__ == "__main__":
    unittest.main()
