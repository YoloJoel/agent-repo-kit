"""Tests for critical-path workflow budget and end-to-end Phase 1 pipeline."""

from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import qualify_micro_eval as micro  # noqa: E402


class WorkflowDietTests(unittest.TestCase):
    def test_critical_path_skill_budget_stays_under_280_lines_and_all_referenced_docs_exist(self):
        skill_path = ROOT / "skills/baseline-repo/SKILL.md"
        core_path = ROOT / "skills/baseline-repo/references/authoring-core.md"
        skill_text = skill_path.read_text(encoding="utf-8")
        core_text = core_path.read_text(encoding="utf-8")

        combined_lines = len(skill_text.splitlines()) + len(core_text.splitlines())
        self.assertLessEqual(combined_lines, 280, f"Critical-path docs grew to {combined_lines} lines")

        for token in ("authoring-core.md", "behavior-compile", "challenge-packet", "decision_hazards", "verify --counterexamples"):
            self.assertIn(token, skill_text)

        refs = set(re.findall(r"references/[A-Za-z0-9_.-]+\.md", skill_text))
        self.assertTrue(refs)
        for rel in refs:
            self.assertTrue((ROOT / "skills/baseline-repo" / rel).is_file(), f"Missing referenced doc: {rel}")

    def test_task_dispatcher_end_to_end_cli_pipeline_with_behavior_compile_and_challenge_packet(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "task-dispatcher"
            micro.prepare_workspace(workspace)

            init_proc = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-S",
                    str(ROOT / "skills/initialize-repo/scripts/initialize.py"),
                    str(workspace),
                    "--agents",
                    "codex",
                    "--no-hooks",
                    "--ci",
                    "none",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(init_proc.returncode, 0, init_proc.stdout + init_proc.stderr)

            def ark(*args, check=True):
                proc = subprocess.run(
                    [sys.executable, "-I", "-S", str(workspace / "hack/ai/ark.py"), *args],
                    cwd=workspace,
                    capture_output=True,
                    text=True,
                )
                if check:
                    self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                return proc

            policy_path = workspace / ".ai/policy.json"
            policy = json.loads(policy_path.read_text(encoding="utf-8"))
            policy["source_paths"] = ["dispatcher.py", "config.py"]
            policy["test_paths"] = ["tests/test_dispatcher.py"]
            policy["checks"] = [
                {
                    "name": "unit",
                    "type": "command",
                    "required": True,
                    "phases": ["ready", "delivery"],
                    "argv": ["{python}", "-m", "unittest", "discover", "-s", "tests"],
                }
            ]
            policy_path.write_text(json.dumps(policy, indent=2) + "\n", encoding="utf-8")

            cap_map = {
                "capabilities": [
                    {
                        "id": "task-dispatch",
                        "kind": "business",
                        "status": "specified",
                        "purpose": "Register, unregister, configure retries, and dispatch topic handlers.",
                        "sources": ["dispatcher.py", "config.py"],
                        "requirements": ["REQ-DISP-001"],
                        "source_cases": [
                            {
                                "id": "dup-reg",
                                "stimulus": "Register fn twice on 'jobs' then dispatch('jobs', 'a').",
                                "path": "dispatcher.py",
                                "reference": "dispatcher.py:L29-L40",
                                "source_outcome": 2,
                            }
                        ],
                    }
                ]
            }
            (workspace / "docs/baseline/capability-map.json").write_text(json.dumps(cap_map, indent=2) + "\n", encoding="utf-8")
            ark("baseline", "coverage-record", "--document", "docs/baseline/capability-map.json", "--reviewer", "author", check=False)
            q_proc = ark("baseline", "readback-questions")
            q_id = json.loads(q_proc.stdout)["questions"][0]["id"]

            spec_text = (
                "# Task Dispatch\n\n## Purpose\nManage topic registrations and dispatch.\n\n## Requirements\n\n"
                "### Requirement: REQ-DISP-001 Duplicate registration\n"
                "Verification: automated\n\n"
                "The dispatcher SHALL append duplicate (topic, handler) registrations.\n\n"
                "#### Scenario: Duplicate registration\n"
                "- WHEN register is called twice with the same handler\n"
                "- THEN both registrations execute on dispatch (2 calls)\n"
            )
            (workspace / "openspec/specs/task-dispatch").mkdir(parents=True, exist_ok=True)
            (workspace / "openspec/specs/task-dispatch/spec.md").write_text(spec_text, encoding="utf-8")

            # Append an executable counterexample assertion to tests/test_dispatcher.py.
            test_file = workspace / "tests/test_dispatcher.py"
            orig_test = test_file.read_text(encoding="utf-8")
            extra = (
                "\n    def test_duplicate_registration_runs_twice(self):\n"
                "        d = TaskDispatcher(default_retries=0)\n"
                "        calls = []\n"
                "        fn = lambda p: calls.append(p) or len(calls)\n"
                "        d.register('jobs', fn)\n"
                "        d.register('jobs', fn)\n"
                "        assert d.dispatch('jobs', 'a')['delivered'] == [1, 2]\n"
            )
            test_file.write_text(
                orig_test.replace('\nif __name__ == "__main__":', extra + '\n\nif __name__ == "__main__":'),
                encoding="utf-8",
            )
            assert_line = next(
                idx for idx, line in enumerate(test_file.read_text(encoding="utf-8").splitlines(), 1)
                if "assert d.dispatch('jobs', 'a')['delivered'] == [1, 2]" in line
            )

            draft = {
                "schema_version": 1,
                "capability": "task-dispatch",
                "sources": ["dispatcher.py", "config.py"],
                "not_applicable_surfaces": {
                    s: "In-memory single-process dispatcher; surface not used."
                    for s in ("background", "build", "computation", "configuration", "lifecycle", "messages", "observability", "operations", "storage", "upgrade")
                },
                "units": [
                    {
                        "id": "BEH-DISP-001",
                        "surface": "api",
                        "requirement": "REQ-DISP-001",
                        "scenarios": ["Duplicate registration"],
                        "trigger": "register(topic, handler)",
                        "condition": "same (topic, handler) registered twice",
                        "outcome": "Appends two distinct entries and executes both on dispatch.",
                        "confidence": "verified",
                        "disposition": "current",
                        "anchors": [
                            {"reference": "dispatcher.py:L29-L40", "role": "entry", "explains": "register appends entry."},
                            {"reference": "dispatcher.py:L39", "role": "effect", "explains": "Appends _Entry unconditionally."},
                        ],
                        "applicable_dimensions": ["normal", "boundary"],
                        "not_applicable_dimensions_reason": {
                            "negative": "Checked in separate unit.",
                            "recovery": "No persistent storage.",
                            "concurrency": "Single-threaded.",
                            "resources": "In-memory.",
                            "compatibility": "Initial API.",
                        },
                        "challenge": {
                            "counterexample": "Register same fn twice.",
                            "alternative": "Could deduplicate.",
                            "result": "supported",
                            "reason": "Unconditional append.",
                        },
                        "readback_questions": [q_id],
                        "tests": [
                            {
                                "reference": f"tests/test_dispatcher.py:L{assert_line}",
                                "input": "register fn twice and dispatch",
                                "expected": "[1, 2]",
                                "assertion": "assert d.dispatch('jobs', 'a')['delivered'] == [1, 2]",
                                "detects": "Deduplication returns [1].",
                                "checks": ["unit"],
                                "counterexample_case": f"tests/test_dispatcher.py:L{assert_line}",
                            }
                        ],
                    }
                ],
            }
            (workspace / "docs/baseline/draft.json").write_text(json.dumps(draft, indent=2) + "\n", encoding="utf-8")
            ark("baseline", "behavior-compile", "--draft", "docs/baseline/draft.json", "--write")

            chal = json.loads(ark("baseline", "challenge-packet", "--capability", "task-dispatch", "--output", ".ai/runtime/chal.json").stdout)
            self.assertEqual(chal["status"], "READY")

            verify_res = json.loads(ark("baseline", "verify", "--counterexamples").stdout)
            self.assertEqual(verify_res["status"], "PASS", verify_res)
            self.assertEqual(verify_res["counterexamples"]["status"], "PASS", verify_res)
            self.assertEqual(verify_res["counterexamples"]["rows"][0]["execution"], "PASS", verify_res)

            (workspace / "questions.json").write_text(q_proc.stdout, encoding="utf-8")
            ark("baseline", "readback-open", "--id", "r1", "--document", "questions.json", "--reviewer", "examiner", check=False)

            scen_body = (
                "#### Scenario: Duplicate registration\n"
                "- WHEN register is called twice with the same handler\n"
                "- THEN both registrations execute on dispatch (2 calls)"
            )
            (workspace / "pred.json").write_text(
                json.dumps({
                    "answers": [
                        {
                            "id": q_id,
                            "status": "predicted",
                            "expected": 2,
                            "premises": [{"path": "openspec/specs/task-dispatch/spec.md", "quote": scen_body}],
                        }
                    ]
                }),
                encoding="utf-8",
            )
            (workspace / "judge.json").write_text(
                json.dumps({
                    "answers": [
                        {
                            "id": q_id,
                            "status": "entailed",
                            "observed": 2,
                            "reason": "Both registrations execute.",
                            "evidence": [
                                {
                                    "path": "dispatcher.py",
                                    "reference": "dispatcher.py:L39",
                                    "role": "effect",
                                    "explains": "Appends unconditionally.",
                                }
                            ],
                        }
                    ]
                }),
                encoding="utf-8",
            )
            pred_proc = ark("baseline", "readback-predict", "--id", "r1", "--document", "pred.json", "--reviewer", "reader", check=False)
            self.assertIn(pred_proc.returncode, (0, 2), pred_proc.stdout + pred_proc.stderr)
            judge_proc = ark("baseline", "readback-judge", "--id", "r1", "--document", "judge.json", "--reviewer", "judge", check=False)
            self.assertEqual(judge_proc.returncode, 0, judge_proc.stdout + judge_proc.stderr)
            ark("baseline", "behavior-bind-readback", "--document", "docs/baseline/behavior-inventory.json", "--id", "r1")
            recorded = json.loads(ark("baseline", "behavior-record", "--document", "docs/baseline/behavior-inventory.json", "--reviewer", "author").stdout)
            self.assertEqual(recorded["status"], "PASS", recorded)


if __name__ == "__main__":
    unittest.main()
