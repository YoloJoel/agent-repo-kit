"""Tests for decision hazard surfacing and self-contained challenge-packet assembly."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

from agent_repo_kit import core as kit
from test_workflows import RepositoryCase

ROOT = Path(__file__).resolve().parents[1]


class DiscoveryHazardsAndChallengePacketTests(RepositoryCase):
    def _setup_dispatcher_repo(self):
        for name in ("dispatcher.py", "config.py"):
            self.write(name, (ROOT / "examples/task-dispatcher" / name).read_text(encoding="utf-8"))
        p = self.initialize("existing")
        p["source_paths"] = ["dispatcher.py", "config.py"]
        self.configure(p, [])
        return p

    def test_python_hazards_detect_all_four_task_dispatcher_archetypes_without_inflating_candidates(self):
        p = self._setup_dispatcher_repo()
        scan = kit.discovery_scan(self.root, p)
        hazards = scan["decision_hazards"]
        kinds = {item["kind"] for item in hazards}
        self.assertEqual(
            kinds,
            {"state-mutation", "callback-or-reentrancy", "exception-side-effect", "default-sentinel"},
        )

        # __init__ attribute assignments must not be flagged as runtime state mutations.
        self.assertFalse(any(h["kind"] == "state-mutation" and h["owner"].endswith(".__init__") for h in hazards))

        # Internal helper self._is_active must not be flagged as external callback;
        # entry.handler and self.audit_sink must be flagged.
        cb_exprs = [h["expression"] for h in hazards if h["kind"] == "callback-or-reentrancy"]
        self.assertFalse(any("_is_active" in expr for expr in cb_exprs), cb_exprs)
        self.assertTrue(any("entry.handler" in expr for expr in cb_exprs), cb_exprs)
        self.assertTrue(any("self.audit_sink" in expr for expr in cb_exprs), cb_exprs)

        # Reconciling only scan["candidates"] must pass discovery_status without hazard rows inflating obligations.
        rows = [
            {**row, "disposition": "baseline", "reason": "Static source candidate retained for test."}
            for row in scan["candidates"]
        ]
        self.write("docs/discovery.json", kit.dump({"schema_version": 1, "candidates": rows}))
        status = kit.discovery_record(self.root, p, "docs/discovery.json", "source reviewer")
        self.assertEqual(status["status"], "PASS")

    def test_work_packet_surfaces_scoped_decision_hazards_deterministically(self):
        p = self._setup_dispatcher_repo()
        capabilities = [
            {
                "id": "dispatch",
                "kind": "business",
                "status": "pending",
                "purpose": "Dispatch topic events.",
                "sources": ["dispatcher.py"],
                "requirements": [],
            },
            {
                "id": "config",
                "kind": "business",
                "status": "pending",
                "purpose": "Normalize retry defaults.",
                "sources": ["config.py"],
                "requirements": [],
            },
        ]
        self.write("docs/baseline/capabilities.json", kit.dump({"capabilities": capabilities}))
        kit.coverage_record(self.root, p, "docs/baseline/capabilities.json", "source reader")

        before = (self.root / ".ai/runtime/behavior-work.json").exists()
        first = kit.baseline_work_packet(self.root, p, "dispatch")
        second = kit.baseline_work_packet(self.root, p, "dispatch")
        self.assertEqual(first, second)
        self.assertFalse(before)
        self.assertFalse((self.root / ".ai/runtime/behavior-work.json").exists())

        hazards = first["context"]["decision_hazards"]
        self.assertTrue(hazards)
        self.assertEqual({h["path"] for h in hazards}, {"dispatcher.py"})
        self.assertEqual(first["context"]["unshown_decision_hazard_count"], 0)

    def test_challenge_packet_bundles_specs_and_hazards_while_stripping_self_grades_and_outcomes(self):
        p = self._setup_dispatcher_repo()
        capabilities = [
            {
                "id": "dispatch",
                "kind": "business",
                "status": "specified",
                "purpose": "Dispatch topic events.",
                "sources": ["dispatcher.py"],
                "requirements": ["REQ-DISP-001"],
                "source_cases": [
                    {
                        "id": "c1",
                        "stimulus": "dispatch('jobs', 'a')",
                        "path": "dispatcher.py",
                        "reference": "dispatcher.py:L22-L28",
                        "source_outcome": {"secret_val": 999},
                    }
                ],
            }
        ]
        self.write("docs/baseline/capabilities.json", kit.dump({"capabilities": capabilities}))
        kit.coverage_record(self.root, p, "docs/baseline/capabilities.json", "source reader")

        # Before specs exist, challenge-packet returns PENDING (exit code 2).
        pending_proc = subprocess.run(
            [sys.executable, "-I", "-S", str(self.root / "hack/ai/ark.py"), "baseline", "challenge-packet", "--capability", "dispatch"],
            cwd=self.root,
            capture_output=True,
            text=True,
        )
        self.assertEqual(pending_proc.returncode, 2, pending_proc.stdout + pending_proc.stderr)
        self.assertEqual(json.loads(pending_proc.stdout)["status"], "PENDING")

        spec_content = (
            "# Dispatch\n\n## Purpose\nDispatch topic events.\n\n## Requirements\n\n"
            "### Requirement: REQ-DISP-001 Register and dispatch\n"
            "Verification: automated\n"
            "Baseline: docs/baseline/contracts/dispatch.md\n\n"
            "The dispatcher SHALL append duplicate registrations.\n\n"
            "#### Scenario: Duplicate registration\n"
            "- WHEN register is called twice with the same handler\n"
            "- THEN both registrations execute on dispatch\n"
        )
        self.write("openspec/specs/dispatch/spec.md", spec_content)
        self.write(
            "docs/baseline/behavior-inventory.json",
            kit.dump({
                "schema_version": 1,
                "scope": "whole",
                "scope_reason": "Single capability.",
                "sources": ["dispatcher.py"],
                "units": [
                    {
                        "id": "BEH-DISP-1",
                        "capability": "dispatch",
                        "requirement": "REQ-DISP-001",
                        "spec_path": "openspec/specs/dispatch/spec.md",
                        "challenge": {"result": "supported", "reason": "SECRET_AUTHOR_SELF_GRADE"},
                    }
                ],
            }),
        )

        out_rel = ".ai/runtime/challenge-dispatch.json"
        ready_proc = subprocess.run(
            [
                sys.executable,
                "-I",
                "-S",
                str(self.root / "hack/ai/ark.py"),
                "baseline",
                "challenge-packet",
                "--capability",
                "dispatch",
                "--output",
                out_rel,
            ],
            cwd=self.root,
            capture_output=True,
            text=True,
        )
        self.assertEqual(ready_proc.returncode, 0, ready_proc.stdout + ready_proc.stderr)
        out_file = self.root / out_rel
        self.assertTrue(out_file.is_file())
        raw_json = out_file.read_text(encoding="utf-8")
        packet = json.loads(raw_json)
        self.assertEqual(packet["status"], "READY")
        self.assertEqual(json.loads(ready_proc.stdout)["output"], out_rel)
        self.assertNotIn("Baseline:", packet["specs"]["openspec/specs/dispatch/spec.md"])
        self.assertEqual(packet["requirements"][0]["id"], "REQ-DISP-001")
        self.assertEqual(packet["requirements"][0]["scenarios"], ["Duplicate registration"])
        self.assertTrue(packet["source_context"]["decision_hazards"])
        self.assertEqual(packet["stimuli"][0]["stimulus"]["text"], "dispatch('jobs', 'a')")
        self.assertNotIn("SECRET_AUTHOR_SELF_GRADE", raw_json)
        self.assertNotIn("secret_val", raw_json)
        self.assertNotIn("999", raw_json)

        # Refuse to overwrite protected source or Spec paths.
        for protected in ("dispatcher.py", "openspec/specs/dispatch/spec.md"):
            before_bytes = (self.root / protected).read_bytes()
            fail_proc = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-S",
                    str(self.root / "hack/ai/ark.py"),
                    "baseline",
                    "challenge-packet",
                    "--capability",
                    "dispatch",
                    "--output",
                    protected,
                ],
                cwd=self.root,
                capture_output=True,
                text=True,
            )
            self.assertEqual(fail_proc.returncode, 1, fail_proc.stdout + fail_proc.stderr)
            self.assertIn("Refusing to overwrite", fail_proc.stdout)
            self.assertEqual((self.root / protected).read_bytes(), before_bytes)

    def test_challenge_packet_allows_runtime_output_when_source_paths_is_repo_root(self):
        for name in ("dispatcher.py", "config.py"):
            self.write(name, (ROOT / "examples/task-dispatcher" / name).read_text(encoding="utf-8"))
        self.write("tests/test_dispatcher.py", "assert True\n")
        p = self.initialize("existing")
        p["source_paths"] = ["."]
        p["test_paths"] = ["tests"]
        self.configure(p, [])
        self.write(
            "docs/baseline/capabilities.json",
            kit.dump({"capabilities": [{"id": "dispatch", "kind": "business", "status": "specified", "purpose": "Dispatch.", "sources": ["dispatcher.py"], "requirements": ["REQ-DISP-001"]}]}),
        )
        kit.coverage_record(self.root, p, "docs/baseline/capabilities.json", "source reader")
        self.write(
            "openspec/specs/dispatch/spec.md",
            "# Dispatch\n\n## Purpose\nDispatch.\n\n## Requirements\n\n### Requirement: REQ-DISP-001 Register\nVerification: manual\nThe dispatcher SHALL register.\n",
        )
        packet = kit.baseline_challenge_packet(self.root, p, "dispatch", output=".ai/runtime/challenge.json")
        self.assertEqual(packet["status"], "READY")
        self.assertEqual(packet["output"], ".ai/runtime/challenge.json")
        self.assertTrue((self.root / ".ai/runtime/challenge.json").is_file())
        for protected in ("dispatcher.py", "tests/test_dispatcher.py", "openspec/specs/dispatch/spec.md"):
            with self.subTest(protected=protected), self.assertRaisesRegex(kit.KitError, "Refusing to overwrite"):
                kit.baseline_challenge_packet(self.root, p, "dispatch", output=protected)


if __name__ == "__main__":
    import unittest

    unittest.main()
