"""Exercise the public receipt checklist through its stdin-only CLI."""

from copy import deepcopy
from itertools import product
import json
from pathlib import Path
import subprocess
import sys
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "tools/fixtures/cloud_preflight.py"
RECEIPTS = {
    "i4": {
        "source": "evaluator_receipt", "owner": "independent_evaluator",
        "checks": dict.fromkeys((
            "authorization", "independent_roles", "frozen_inputs_and_budgets",
            "wall_clock_stop", "tool_pre_dispatch_stop", "token_pre_dispatch_stop",
            "equivalence_and_boundary_controls", "ledger_complete", "sealed_data_stays_with_evaluator",
        ), True),
    },
    "i5": {
        "source": "raw_rollout_trace", "owner": "host_operator",
        "checks": dict.fromkeys((
            "authorization", "pinned_runtime_and_fixture", "capture_before_first_turn",
            "raw_bundle_complete", "first_turn_request_result_bound", "positive_and_negative_controls",
        ), True),
    },
}


class CloudPreflightTests(unittest.TestCase):
    def run_cli(self, evidence):
        payload = evidence if isinstance(evidence, bytes) else json.dumps(evidence).encode("utf-8")
        result = subprocess.run([sys.executable, str(SCRIPT)], input=payload, capture_output=True, check=False)
        self.assertEqual(result.stderr, b"")
        output = json.loads(result.stdout)
        if result.returncode == 0:
            self.assertEqual(output["formal"], {"i4": "NOT_RUN", "i5": "NOT_RUN"})
            self.assertIs(output["host_provenance_verified"], False)
        return result.returncode, output

    def test_missing_and_simulated_metadata_cannot_fill_native_gates(self):
        for evidence in ({}, {
            lane: receipt | {"source": "simulation", "owner": "public_fixture"}
            for lane, receipt in RECEIPTS.items()
        }):
            with self.subTest(evidence=bool(evidence)):
                code, output = self.run_cli(evidence)
                self.assertEqual(code, 0)
                self.assertEqual([row["preflight"] for row in output["receipts"].values()], ["NOT_RUN", "NOT_RUN"])
        for source in ("legacy_export", "reduced_trace"):
            with self.subTest(source=source):
                code, output = self.run_cli({"i5": RECEIPTS["i5"] | {"source": source}})
                self.assertEqual(code, 0)
                self.assertEqual(output["receipts"]["i5"]["preflight"], "NOT_RUN")
                self.assertEqual(output["receipts"]["i5"]["source"], source)

    def test_complete_metadata_is_only_ready_for_independent_review(self):
        code, output = self.run_cli(RECEIPTS)
        self.assertEqual(code, 0)
        for receipt in output["receipts"].values():
            self.assertEqual(receipt["preflight"], "READY_FOR_REVIEW")
            self.assertFalse(receipt["missing"])
            self.assertFalse(receipt["blocking"])

    def test_each_gate_and_the_owner_remain_separately_visible(self):
        for lane, receipt in RECEIPTS.items():
            code, output = self.run_cli({lane: receipt | {"owner": None}})
            self.assertEqual(code, 0)
            self.assertEqual(output["receipts"][lane]["missing"], ["owner"])
            self.assertEqual(output["receipts"][lane]["preflight"], "NOT_RUN")
            other = "host_operator" if lane == "i4" else "independent_evaluator"
            code, output = self.run_cli({lane: receipt | {"owner": other}})
            self.assertEqual(code, 0)
            self.assertEqual(output["receipts"][lane]["blocking"], ["owner_mismatch"])
            self.assertEqual(output["receipts"][lane]["preflight"], "BLOCKED")
            for gate, value in product(receipt["checks"], (None, False)):
                with self.subTest(lane=lane, gate=gate, value=value):
                    data = deepcopy(RECEIPTS)
                    data[lane]["checks"][gate] = value
                    code, output = self.run_cli(data)
                    self.assertEqual(code, 0)
                    row = output["receipts"][lane]
                    self.assertEqual(row["preflight"], "NOT_RUN" if value is None else "BLOCKED")
                    self.assertEqual(row["missing" if value is None else "blocking"], [gate])

    def test_extra_data_and_ambiguous_fields_are_rejected_without_echoing_input(self):
        for payload in (
            b'{"i5":{},"i5":{}}', b"[]", b"\xff", b" " * (16 * 1024 + 1),
            {"i5": {"source": "raw_rollout_trace", "trace": "do not echo"}},
            {"i4": {"source": "evaluator_receipt", "checks": {"authorization": "yes"}}},
            {"i4": {"owner": "independent_evaluator", "checks": {"budget": True}}},
        ):
            with self.subTest(payload=type(payload).__name__):
                self.assertEqual(self.run_cli(payload), (2, {"error": "invalid_receipt_metadata"}))
