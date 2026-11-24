"""Tests for the single-capability task-dispatcher micro-benchmark scaffold."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import qualify_micro_eval as micro  # noqa: E402


REFERENCE_SPEC = """# Task Dispatcher Specification

## Requirements

### REQ-DISP-001 Registration and duplicate handling
- register(topic, handler, retries=UNSET) appends a new entry with a monotonic integer entry_id
  without deduplicating (topic, handler) pairs.
- unregister(entry_id) removes only the matching entry_id and returns True if removed, else False.
- Invalid retries (such as -1) raise ValueError upfront without mutating registered entries or counters.

### REQ-DISP-002 Reentrancy and retry cancellation
- dispatch(topic, payload) snapshots matching entries in registration order and skips an entry
  if it was unregistered before its turn starts.
- If a handler unregisters its own entry_id and then raises RuntimeError, dispatch stops retrying
  that entry immediately, records failed_count += 1, last_errors[entry_id], and keeps it removed.

### REQ-DISP-003 Retry precedence on default updates
- update_default_retries(n) dynamically changes retries for entries registered with retries omitted
  (UNSET), while entries with retries=None remain at 0 retries and explicit integer retries keep
  their explicit value.

### REQ-DISP-004 Audit sink partial commit
- After all matching subscribers finish, dispatch calls audit_sink if configured. If audit_sink
  raises an exception, audit_failures increments by 1 and the exception propagates without rolling
  back succeeded_count, failed_count, last_errors, or active entries.
"""


class MicroEvalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.workspace = Path(self.tmp.name)

    def test_workspace_preparation_excludes_answers_and_probes(self):
        target = self.workspace / "blind-copy"
        prep = micro.prepare_workspace(target)
        self.assertEqual(prep["status"], "PASS")
        self.assertEqual(
            prep["files"],
            ["README.md", "config.py", "dispatcher.py", "tests/test_dispatcher.py"],
        )
        proc = subprocess.run(
            [sys.executable, "-B", str(ROOT / "tools/qualify_micro_eval.py"), "--questions"],
            capture_output=True,
            text=True,
            check=True,
        )
        questions = json.loads(proc.stdout)
        self.assertEqual([q["id"] for q in questions], [f"M{i}" for i in range(1, 9)])
        for q in questions:
            self.assertIn("outcome_fields", q)
            self.assertNotIn("expected", q)
            self.assertNotIn("observed", q)
        by_id = {q["id"]: q for q in questions}
        self.assertIn("v:1", by_id["M1"]["stimulus"])
        self.assertIn("v:1", by_id["M2"]["stimulus"])
        self.assertIn("class name", by_id["M7"]["stimulus"])
        self.assertIn("class name", by_id["M8"]["stimulus"])

    def test_ground_truth_and_four_mutations_expose_existing_test_gaps(self):
        before = micro._tree_hashes(ROOT / "examples/task-dispatcher")
        out_dir = self.workspace / "probe-out"
        report = micro.qualify_probes(out_dir)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["consumer_tests"]["status"], "PASS")
        self.assertTrue(report["restored_parity"])
        self.assertEqual(len(report["mutations"]), 4)
        for mutation in report["mutations"]:
            self.assertEqual(mutation["consumer_tests_status"], "PASS")
            self.assertTrue(mutation["detected"], mutation)
            self.assertTrue(mutation["differing_questions"], mutation)
        self.assertTrue((out_dir / "micro-eval-probes.json").is_file())
        self.assertEqual(micro._tree_hashes(ROOT / "examples/task-dispatcher"), before)

    def test_reference_spec_scores_full_entailment_and_flawed_answers_bucket_accurately(self):
        spec_path = self.workspace / "spec.md"
        spec_path.write_text(REFERENCE_SPEC, encoding="utf-8")

        matching_answers = {
            "M1": {
                "status": "predicted",
                "quote": "without deduplicating (topic, handler) pairs.",
                "expected": {"active_count": 2, "call_count": 2, "delivered": ["v:1", "v:2"], "succeeded_count": 2},
            },
            "M2": {
                "status": "predicted",
                "quote": "unregister(entry_id) removes only the matching entry_id",
                "expected": {"remaining_ids": [2], "call_count": 1, "delivered": ["v:1"]},
            },
            "M3": {
                "status": "predicted",
                "quote": "dispatch stops retrying\n  that entry immediately, records failed_count += 1, last_errors[entry_id], and keeps it removed.",
                "expected": {
                    "attempts": 1,
                    "active_ids_after": [],
                    "failed_count": 1,
                    "failed_ids": [1],
                    "last_error": "boom",
                },
            },
            "M4": {
                "status": "predicted",
                "quote": "skips an entry\n  if it was unregistered before its turn starts.",
                "expected": {"h2_attempts": 0, "delivered": ["from-h1"], "active_ids_after": [1]},
            },
            "M5": {
                "status": "predicted",
                "quote": "while entries with retries=None remain at 0 retries",
                "expected": {"h_omitted_attempts": 1, "h_none_attempts": 1, "failed_count": 2, "active_ids_after": [1, 2]},
            },
            "M6": {
                "status": "predicted",
                "quote": "update_default_retries(n) dynamically changes retries for entries registered with retries omitted",
                "expected": {"h_omitted_attempts": 3, "h_none_attempts": 1, "h_explicit_attempts": 2},
            },
            "M7": {
                "status": "predicted",
                "quote": "without rolling\n  back succeeded_count, failed_count, last_errors, or active entries.",
                "expected": {"raised_exception": "OSError", "succeeded_count": 1, "audit_failures": 1, "active_ids_after": [1]},
            },
            "M8": {
                "status": "predicted",
                "quote": "raise ValueError upfront without mutating registered entries or counters.",
                "expected": {"raised_exception": "ValueError", "active_ids_after": [], "failed_count": 0},
            },
        }
        answers_path = self.workspace / "answers.json"
        answers_path.write_text(json.dumps(matching_answers, indent=2), encoding="utf-8")

        pass_report = micro.score_candidate(
            spec_path,
            answers_path,
            self.workspace / "score-pass",
            discovered_surfaces=["register", "unregister", "dispatch", "update_default_retries", "audit_sink"],
        )
        self.assertEqual(pass_report["status"], "PASS")
        self.assertEqual(pass_report["entailed"], 8)
        self.assertEqual(
            pass_report["buckets"],
            {
                "budget-or-unanswered": 0,
                "discovery-missed": 0,
                "state-reentrancy-error": 0,
                "spec-underdetermined": 0,
            },
        )

        forged = json.loads(json.dumps(matching_answers))
        forged["M1"]["quote"] = "forged text not in spec"
        forged_path = self.workspace / "forged.json"
        forged_path.write_text(json.dumps(forged), encoding="utf-8")
        with self.assertRaises(ValueError):
            micro.score_candidate(spec_path, forged_path, self.workspace / "score-forged")

        flawed = json.loads(json.dumps(matching_answers))
        flawed["M1"]["expected"]["active_count"] = 1
        flawed["M1"]["expected"]["call_count"] = 1
        flawed["M2"] = {"status": "ambiguous", "missing": "unregister semantics omitted"}
        flawed["M8"] = {"status": "unanswered"}
        flawed_path = self.workspace / "flawed.json"
        flawed_path.write_text(json.dumps(flawed), encoding="utf-8")

        flawed_report = micro.score_candidate(
            spec_path,
            flawed_path,
            self.workspace / "score-flawed",
            discovered_surfaces=["register", "unregister", "dispatch", "update_default_retries"],
        )
        self.assertEqual(flawed_report["status"], "FAIL")
        self.assertEqual(flawed_report["entailed"], 4)
        self.assertEqual(
            flawed_report["buckets"],
            {
                "budget-or-unanswered": 1,
                "discovery-missed": 1,
                "state-reentrancy-error": 1,
                "spec-underdetermined": 1,
            },
        )


if __name__ == "__main__":
    unittest.main()
