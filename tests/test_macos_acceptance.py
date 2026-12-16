"""Public controls for the real macOS acceptance command and blocked receipts."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
TARGET = "05003cfe3602174f5a54d246222e222396d4fbea"


class MacosAcceptanceTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.run_path = self.root / "run"
        self.plan = self.invoke("plan", suite="all", code=0)

    def invoke(self, command, *args, suite=None, code=2, data=None, target=TARGET):
        argv = [sys.executable, "-IB", str(ROOT / "tools/macos_acceptance.py"), command]
        if suite:
            argv.extend(["--suite", suite, "--target", target])
        result = subprocess.run(argv + [str(arg) for arg in args], cwd=self.root,
                                input=data, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, code, result.stderr.decode())
        self.assertEqual(result.stderr, b"")
        return json.loads(result.stdout)

    def plan_call(self, command="preflight", suite="all", plan=None, target=TARGET):
        args = ["--plan", "-"]
        if command == "run":
            args.extend(["--out", self.run_path])
        raw = json.dumps(self.plan if plan is None else plan).encode()
        return self.invoke(command, *args, suite=suite, data=raw, target=target)

    def assert_no_dispatch(self, receipt):
        self.assertEqual(receipt["executed_arms"], [])
        self.assertEqual(receipt["status"], "BLOCKED")
        self.assertEqual(receipt["formal"], {"i4": "NOT_RUN", "i5": "NOT_RUN"})
        self.assertFalse(receipt["host_provenance_verified"])
        self.assertEqual(receipt["release"], "FAIL_DO_NOT_PROMOTE")

    def test_plan_freezes_product_and_i4_v2_budgets(self):
        self.assertEqual(self.plan["target"]["commit"], TARGET)
        self.assertEqual(self.plan["target"]["tree"], "a228e271449ad7ca67e632008b77f97ef828585a")
        self.assertEqual(self.plan["matrix"]["i4"]["protocol_version"], 2)
        self.assertEqual(self.plan["matrix"]["i4"]["wall_seconds_per_arm"], 2700)
        self.assertEqual(self.plan["matrix"]["i4"]["calls_per_arm"], 100)
        self.assertNotIn("token_limit", self.plan["matrix"]["i4"])

    def test_all_is_blocked_before_first_dispatch_and_reports_both_adapters(self):
        result = self.plan_call()
        self.assert_no_dispatch(result)
        self.assertIn("authorization", result["lanes"]["i4"]["missing"])
        self.assertIn("independent_evaluator_adapter", result["lanes"]["i4"]["unsupported"])
        self.assertIn("trusted_macos_launcher_adapter", result["lanes"]["i5"]["unsupported"])
        self.assertIn("pinned_raw_trace_reader", result["lanes"]["i5"]["unsupported"])
        self.assertEqual(result["lanes"]["i4"]["classification"]["protocol_version"], 2)
        self.assertFalse(self.run_path.exists())

    def test_single_lane_keeps_formal_status_and_never_reads_other_arm(self):
        plan = self.invoke("plan", suite="i5", code=0)
        result = self.plan_call(suite="i5", plan=plan)
        self.assert_no_dispatch(result)
        self.assertEqual(set(result["lanes"]), {"i5"})
        self.assertEqual(self.plan_call(suite="i4", plan=plan)["category"], "wrong_suite_or_matrix")

    def test_wrong_cli_target_and_wrong_plan_tree_leave_no_output(self):
        wrong = self.plan_call("run", target="0" * 40)
        self.assertEqual(wrong["category"], "wrong_target")
        self.plan["target"]["tree"] = "a" * 40
        self.assertEqual(self.plan_call("run")["category"], "wrong_product_identity")
        self.assertFalse(self.run_path.exists())

    def test_crossed_arms_and_bool_budget_are_rejected(self):
        self.plan["matrix"]["i5"]["arms"].reverse()
        self.assertEqual(self.plan_call()["category"], "wrong_suite_or_matrix")
        self.plan["matrix"]["i5"]["arms"].reverse()
        self.plan["matrix"]["i5"]["first_turns_per_arm"] = True
        self.assertEqual(self.plan_call()["category"], "wrong_suite_or_matrix")

    def test_claimed_ready_flags_commands_or_refs_are_not_executed(self):
        for value in (True, "/not/a/receipt", {"verified": True}):
            with self.subTest(value=value):
                self.plan["references"]["i5"]["authorization"] = value
                result = self.plan_call("run")
                self.assert_no_dispatch(result)
                self.assertEqual(result["category"], "invalid_evidence_reference")
        self.plan["references"]["i5"]["authorization"] = None
        self.plan["command"] = ["sh", "-c", "touch forbidden"]
        self.assertEqual(self.plan_call("run")["category"], "invalid_plan_shape")
        self.assertFalse((self.root / "forbidden").exists())
        self.assertFalse(self.run_path.exists())

    def test_valid_digest_claims_never_supply_trust_or_dispatch(self):
        for refs in self.plan["references"].values():
            for name in refs:
                refs[name] = "a" * 64
        result = self.plan_call("run")
        self.assert_no_dispatch(result)
        self.assertEqual(result["receipt"], "saved_blocked_receipt")
        for lane in ("i4", "i5"):
            self.assertEqual(result["lanes"][lane]["missing"], [])
            self.assertIn("authorization", result["lanes"][lane]["submitted_not_verified"])
            self.assertTrue(result["lanes"][lane]["unsupported"])

    def test_missing_trace_close_and_independent_effects_remain_unproven(self):
        self.plan["references"]["i4"]["ledger_and_independent_scoring"] = "b" * 64
        self.plan["references"]["i5"]["first_turn_request_and_result_binding"] = "b" * 64
        result = self.plan_call()
        self.assertIn("raw_trace_payloads_and_complete_close", result["lanes"]["i5"]["missing"])
        self.assertIn("independent_handler_and_effect_observation", result["lanes"]["i4"]["missing"])
        self.assertIn("whole_arm_stop_and_reap", result["lanes"]["i4"]["missing"])
        self.assert_no_dispatch(result)

    def test_private_blocked_receipt_verifies_without_claiming_readiness(self):
        result = self.plan_call("run")
        self.assert_no_dispatch(result)
        self.assertEqual(result["receipt"], "saved_blocked_receipt")
        self.assertEqual(self.run_path.stat().st_mode & 0o777, 0o700)
        for name in ("plan.json", "receipt.json"):
            self.assertEqual((self.run_path / name).stat().st_mode & 0o777, 0o600)
        receipt = (self.run_path / "receipt.json").read_bytes()
        digest = hashlib.sha256(receipt).hexdigest()
        self.assertEqual(result["receipt_sha256"], digest)
        self.assertNotIn("receipt_sha256", json.loads(receipt)["summary"])
        checked = self.invoke("verify", "--run", self.run_path, "--receipt-sha256", digest)
        self.assert_no_dispatch(checked)
        self.assertEqual(checked["receipt"], "blocked_receipt_matches")
        self.assertEqual(checked["receipt_integrity"], "MATCHED_EXPECTED_SHA256")
        self.assertEqual(checked["runner"]["script_sha256"], result["runner"]["script_sha256"])

    def test_host_and_blockers_rewritten_together_fail_external_digest_then_restore(self):
        result = self.plan_call("run")
        path = self.run_path / "receipt.json"
        original = path.read_bytes()
        forged = json.loads(original)
        summary = forged["summary"]
        if summary["host"] == "unsupported":
            summary["host"] = "darwin_arm64"
            summary["common_blocking"].remove("native_macos_arm64_required")
        else:
            summary["host"] = "unsupported"
            summary["common_blocking"].insert(0, "native_macos_arm64_required")
        path.write_text(json.dumps(forged))

        without = self.invoke("verify", "--run", self.run_path)
        self.assert_no_dispatch(without)
        self.assertEqual(without["receipt"], "blocked_receipt_structure_only")
        self.assertEqual(without["receipt_integrity"], "UNVERIFIED")
        self.assertNotIn("host", without)
        self.assertNotIn("common_blocking", without)

        args = ("--run", self.run_path, "--receipt-sha256", result["receipt_sha256"])
        rejected = self.invoke("verify", *args)
        self.assertEqual(rejected["category"], "receipt_digest_mismatch")
        self.assertNotIn("host", rejected)

        path.write_bytes(original)
        restored = self.invoke("verify", *args)
        self.assert_no_dispatch(restored)
        self.assertEqual(restored["receipt"], "blocked_receipt_matches")
        self.assertEqual(restored["host"], result["host"])

    def test_invalid_external_digest_is_redacted(self):
        refused = self.invoke("verify", "--run", self.run_path, "--receipt-sha256", "not-a-digest")
        self.assertEqual(refused["category"], "invalid_receipt_sha256")
        self.assertNotIn("not-a-digest", json.dumps(refused))

    def test_normal_entry_reads_plan_from_explicit_file(self):
        path = self.root / "approved.json"
        path.write_text(json.dumps(self.plan), encoding="utf-8")
        result = self.invoke("run", "--plan", path, "--out", self.run_path, suite="all")
        self.assert_no_dispatch(result)
        self.assertEqual((self.run_path / "plan.json").read_bytes(), path.read_bytes())
        alias = self.root / "symlink-plan.json"
        alias.symlink_to(path)
        refused = self.invoke("preflight", "--plan", alias, suite="all")
        self.assertEqual(refused["category"], "local_input_unavailable")

    def test_replay_and_existing_output_do_not_replace_receipt(self):
        self.plan_call("run")
        copy = self.root / "copy"
        shutil.copytree(self.run_path, copy)
        self.assertEqual(self.invoke("verify", "--run", copy)["category"], "receipt_binding_mismatch")
        before = (self.run_path / "receipt.json").read_bytes()
        self.assertEqual(self.plan_call("run")["category"], "run_directory_exists")
        self.assertEqual((self.run_path / "receipt.json").read_bytes(), before)

    def test_partial_or_forged_receipt_and_modified_plan_are_refused(self):
        self.run_path.mkdir(mode=0o700)
        (self.run_path / "plan.json").write_text(json.dumps(self.plan))
        self.assertEqual(self.invoke("verify", "--run", self.run_path)["category"],
                         "incomplete_or_foreign_run")
        shutil.rmtree(self.run_path)
        self.plan_call("run")
        path = self.run_path / "receipt.json"
        receipt = json.loads(path.read_bytes())
        forged = json.loads(path.read_bytes())
        forged["summary"]["executed_arms"] = ["B"]
        path.write_text(json.dumps(forged))
        self.assertEqual(self.invoke("verify", "--run", self.run_path)["category"],
                         "receipt_binding_mismatch")
        path.write_text(json.dumps(receipt))
        plan_path = self.run_path / "plan.json"
        plan_path.write_bytes(plan_path.read_bytes() + b"\n")
        self.assertEqual(self.invoke("verify", "--run", self.run_path)["category"],
                         "receipt_binding_mismatch")

    def test_bad_paths_and_symlinks_fail_without_following_leaf(self):
        os.symlink(self.root / "none", self.run_path)
        self.assertEqual(self.plan_call("run")["category"], "run_directory_exists")
        self.assertEqual(self.invoke("verify", "--run", self.run_path)["category"],
                         "run_receipt_unavailable")
        self.run_path.unlink()
        self.run_path = self.root / "missing" / "run"
        result = self.plan_call("run")
        self.assert_no_dispatch(result)
        self.assertEqual(result["category"], "run_output_unavailable")
        self.assertFalse(self.run_path.parent.exists())

    def test_looped_output_parent_fails_structured_without_writes_or_path_leak(self):
        loop = self.root / "synthetic-loop"
        loop.symlink_to(loop.name)
        self.run_path = loop / "run"
        before = list(self.root.iterdir())
        result = self.plan_call("run")
        self.assert_no_dispatch(result)
        self.assertEqual(result["category"], "run_output_unavailable")
        self.assertEqual(result["failure_stage"], "write_receipt")
        self.assertNotIn(str(loop), json.dumps(result))
        self.assertNotIn("receipt_sha256", result)
        self.assertEqual(list(self.root.iterdir()), before)

    def test_duplicate_fields_invalid_arguments_and_large_stdin(self):
        raw = b'{"schema_version":1,"schema_version":1}'
        for data, category in ((raw, "invalid_json"), (b"x" * 65537, "input_too_large")):
            result = self.invoke("preflight", "--plan", "-", suite="all", data=data)
            self.assertEqual(result["category"], category)
        result = self.invoke("preflight", "--plan", "-", "--surprise-secret", suite="all")
        self.assertEqual(result["category"], "invalid_arguments")
        self.assertNotIn("surprise-secret", json.dumps(result))


if __name__ == "__main__":
    unittest.main()
