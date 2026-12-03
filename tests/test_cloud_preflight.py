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
I4_V2 = {
    "protocol_version": 2,
    "source": "evaluator_receipt", "owner": "independent_evaluator",
    "checks": dict.fromkeys((
        "authorization", "independent_roles", "frozen_inputs_and_budgets", "fresh_v2_freeze",
        "wall_clock_stop", "tool_pre_dispatch_stop",
        "equivalence_and_boundary_controls", "ledger_complete", "sealed_data_stays_with_evaluator",
    ), True),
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

    def test_v1_and_unversioned_are_classified_only_under_the_historical_contract(self):
        for fields in ({}, {"protocol_version": 1}):
            with self.subTest(fields=fields):
                code, output = self.run_cli({"i4": RECEIPTS["i4"] | fields})
                self.assertEqual(code, 0)
                row = output["receipts"]["i4"]
                self.assertEqual((row["protocol_version"], row["preflight"]), (1, "READY_FOR_REVIEW"))
                receipt = deepcopy(RECEIPTS["i4"] | fields)
                del receipt["checks"]["token_pre_dispatch_stop"]
                code, output = self.run_cli({"i4": receipt})
                self.assertEqual(code, 0)
                self.assertEqual(output["receipts"]["i4"]["missing"], ["token_pre_dispatch_stop"])
                self.assertEqual(output["receipts"]["i4"]["preflight"], "NOT_RUN")

    def test_v2_declared_receipt_and_simulation_leave_formal_state_unrun(self):
        for receipt, expected in (
            (I4_V2, "READY_FOR_REVIEW"),
            (I4_V2 | {"source": "simulation", "owner": "public_fixture"}, "NOT_RUN"),
        ):
            with self.subTest(source=receipt["source"]):
                code, output = self.run_cli({"i4": receipt, "i5": RECEIPTS["i5"]})
                self.assertEqual(code, 0)
                row = output["receipts"]["i4"]
                self.assertEqual((row["protocol_version"], row["preflight"]), (2, expected))
                self.assertEqual(output["receipts"]["i5"]["preflight"], "READY_FOR_REVIEW")
                self.assertNotIn("protocol_version", output["receipts"]["i5"])

    def test_v2_requires_all_gates_including_the_independently_issued_freeze(self):
        for gate, value in product(I4_V2["checks"], (None, False)):
            with self.subTest(gate=gate, value=value):
                receipt = deepcopy(I4_V2)
                if value is None:
                    del receipt["checks"][gate]
                else:
                    receipt["checks"][gate] = value
                code, output = self.run_cli({"i4": receipt})
                self.assertEqual(code, 0)
                row = output["receipts"]["i4"]
                self.assertEqual(row["preflight"], "NOT_RUN" if value is None else "BLOCKED")
                self.assertEqual(row["missing" if value is None else "blocking"], [gate])
        code, output = self.run_cli({"i4": I4_V2 | {"owner": "kit_author"}})
        self.assertEqual(code, 0)
        self.assertEqual(output["receipts"]["i4"]["preflight"], "BLOCKED")

    def test_unknown_or_mixed_protocol_shapes_are_refused(self):
        version_errors = [I4_V2 | {"protocol_version": version}
                          for version in (None, False, True, 0, 3, 2.0, "2")]
        mixed = [
            RECEIPTS["i4"] | {"protocol_version": 2},
            I4_V2 | {"protocol_version": 1},
            {field: value for field, value in I4_V2.items() if field != "protocol_version"},
            I4_V2 | {"generated_tokens": 0},
        ]
        for receipt in version_errors + mixed:
            with self.subTest(receipt=receipt):
                self.assertEqual(self.run_cli({"i4": receipt}), (2, {"error": "invalid_receipt_metadata"}))
        self.assertEqual(self.run_cli({"i5": RECEIPTS["i5"] | {"protocol_version": 2}}),
                         (2, {"error": "invalid_receipt_metadata"}))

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
