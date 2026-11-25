"""Tests for compact behavior-draft compilation without fabricated review."""

from __future__ import annotations

import json
import subprocess
import sys

from agent_repo_kit import core as kit
from test_workflows import RepositoryCase


class BehaviorCompileTests(RepositoryCase):
    def _setup_repo(self):
        self.write(
            "dispatcher.py",
            "class Dispatcher:\n"
            "    def __init__(self):\n"
            "        self.entries = []\n"
            "    def register(self, fn):\n"
            "        self.entries.append(fn)\n"
            "        return len(self.entries)\n",
        )
        self.write(
            "tests/test_disp.py",
            "from dispatcher import Dispatcher\n"
            "def test_dup():\n"
            "    d = Dispatcher()\n"
            "    d.register(lambda: 1)\n"
            "    assert d.register(lambda: 1) == 2\n",
        )
        p = self.initialize("existing")
        p["source_paths"] = ["dispatcher.py"]
        p["test_paths"] = ["tests/test_disp.py"]
        self.configure(p, [{"name": "unit", "argv": ["{python}", "-c", "import tests.test_disp as t; t.test_dup()"]}])
        self.write(
            "openspec/specs/dispatch/spec.md",
            "# Dispatch\n\n## Purpose\nManage registrations.\n\n## Requirements\n\n"
            "### Requirement: REQ-DISP-001 Register handlers\n"
            "Verification: automated\n\n"
            "The dispatcher SHALL append duplicate registrations.\n\n"
            "#### Scenario: Duplicate registration\n"
            "- WHEN register is called twice\n"
            "- THEN both registrations are retained\n",
        )
        return p

    def test_compact_draft_compiles_to_full_inventory_and_passes_behavior_record_with_over_60_percent_line_reduction(self):
        p = self._setup_repo()
        draft = {
            "schema_version": 1,
            "capability": "dispatch",
            "sources": ["dispatcher.py"],
            "not_applicable_surfaces": {
                name: "In-memory single-process helper; surface not used."
                for name in sorted(kit.BEHAVIOR_SURFACES - {"api"})
            },
            "units": [
                {
                    "id": "BEH-DISP-001",
                    "surface": "api",
                    "requirement": "REQ-DISP-001",
                    "scenarios": ["Duplicate registration"],
                    "trigger": "register(fn)",
                    "condition": "fn is callable",
                    "outcome": "Appends fn without deduplication.",
                    "confidence": "verified",
                    "disposition": "current",
                    "anchors": [
                        {
                            "reference": "dispatcher.py:L4-L6",
                            "role": "entry",
                            "explains": "Entry register appends fn unconditionally.",
                        },
                        {
                            "reference": "dispatcher.py:L5-L6",
                            "role": "effect",
                            "explains": "Appends to self.entries and returns count.",
                        },
                    ],
                    "applicable_dimensions": ["normal", "boundary"],
                    "not_applicable_dimensions_reason": {
                        "negative": "Validated in separate unit.",
                        "recovery": "No persistent state to recover.",
                        "concurrency": "Single-threaded.",
                        "resources": "Bounded in test.",
                        "compatibility": "Initial API.",
                    },
                    "challenge": {
                        "counterexample": "Register same fn twice.",
                        "alternative": "Second call could deduplicate.",
                        "result": "supported",
                        "reason": "self.entries.append executes unconditionally.",
                    },
                    "readback_questions": ["dup-q"],
                    "tests": [
                        {
                            "reference": "tests/test_disp.py:L5",
                            "input": "register twice",
                            "expected": "2",
                            "assertion": "assert d.register(lambda: 1) == 2",
                            "detects": "Deduplication returns 1.",
                            "checks": ["unit"],
                        }
                    ],
                }
            ],
        }
        draft_text = kit.dump(draft)
        self.write("docs/baseline/draft-dispatch.json", draft_text)

        # Preview does not write inventory or behavior-review.json.
        preview = kit.baseline_behavior_compile(self.root, p, "docs/baseline/draft-dispatch.json")
        self.assertEqual(preview["status"], "PASS")
        self.assertFalse(preview["written"])
        self.assertFalse((self.root / "docs/baseline/behavior-inventory.json").exists())
        self.assertFalse((self.root / ".ai/behavior-review.json").exists())

        proc = subprocess.run(
            [
                sys.executable,
                "-I",
                "-S",
                str(self.root / "hack/ai/ark.py"),
                "baseline",
                "behavior-compile",
                "--draft",
                "docs/baseline/draft-dispatch.json",
                "--write",
            ],
            cwd=self.root,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        compiled = kit.read_json(self.root / "docs/baseline/behavior-inventory.json")
        expanded_text = kit.dump(kit.behavior_expand(compiled))
        self.assertLess(len(draft_text.splitlines()), len(expanded_text.splitlines()) * 0.4)

        # Bind readback using the compiled readback_bindings, then record behavior review -> PASS.
        self.write("questions.json", kit.dump({"questions": [{"id": "dup-q", "stimulus": "register twice"}]}))
        kit.readback_open(self.root, p, "r1", "questions.json", "examiner")
        scen_body = kit.spec_scenarios((self.root / "openspec/specs/dispatch/spec.md").read_text(encoding="utf-8"))[0]["body"]
        self.write(
            "predictions.json",
            kit.dump({
                "answers": [
                    {
                        "id": "dup-q",
                        "status": "predicted",
                        "expected": 2,
                        "premises": [{"path": "openspec/specs/dispatch/spec.md", "quote": scen_body}],
                    }
                ]
            }),
        )
        self.write(
            "judgment.json",
            kit.dump({
                "answers": [
                    {
                        "id": "dup-q",
                        "status": "entailed",
                        "observed": 2,
                        "reason": "Both registrations are retained.",
                        "evidence": [
                            {
                                "path": "dispatcher.py",
                                "reference": "dispatcher.py:L5-L6",
                                "role": "effect",
                                "explains": "Appends unconditionally.",
                            }
                        ],
                    }
                ]
            }),
        )
        kit.readback_record(self.root, p, "r1", "predictions.json", "reader")
        kit.readback_record(self.root, p, "r1", "judgment.json", "judge", True)
        kit.behavior_bind_readback(self.root, p, "docs/baseline/behavior-inventory.json", "r1")
        recorded = kit.behavior_record(self.root, p, "docs/baseline/behavior-inventory.json", "author")
        self.assertEqual(recorded["status"], "PASS", recorded)

    def test_unstated_dimensions_and_surfaces_stay_unknown_pending_and_invalid_promises_fail(self):
        p = self._setup_repo()
        minimal_draft = {
            "schema_version": 1,
            "capability": "dispatch",
            "sources": ["dispatcher.py"],
            "units": [
                {
                    "id": "BEH-DISP-MIN",
                    "surface": "api",
                    "requirement": "REQ-DISP-001",
                    "scenarios": ["Duplicate registration"],
                    "trigger": "register(fn)",
                    "condition": "fn is callable",
                    "outcome": "Appends fn.",
                    "confidence": "verified",
                    "disposition": "current",
                    "anchors": [
                        {"reference": "dispatcher.py:L4", "role": "entry", "explains": "Entry."},
                        {"reference": "dispatcher.py:L5", "role": "effect", "explains": "Append."},
                    ],
                    "applicable_dimensions": ["normal"],
                    "challenge": {
                        "counterexample": "Register twice.",
                        "alternative": "Deduplicate.",
                        "result": "supported",
                        "reason": "Unconditional append.",
                    },
                }
            ],
        }
        self.write("docs/baseline/min-draft.json", kit.dump(minimal_draft))
        res = kit.baseline_behavior_compile(self.root, p, "docs/baseline/min-draft.json", write=True)
        self.assertEqual(res["inventory_status"], "PENDING")
        codes = {f["code"] for f in res["findings"]}
        self.assertIn("behavior-dimension-gap", codes)
        self.assertIn("behavior-surface-gap", codes)

        inv = kit.read_json(self.root / "docs/baseline/behavior-inventory.json")
        dims = inv["units"][0]["dimensions"]
        self.assertEqual(dims["normal"]["status"], "reviewed")
        for other in kit.BEHAVIOR_DIMENSIONS - {"normal"}:
            self.assertEqual(dims[other]["status"], "unknown")
        for surf in kit.BEHAVIOR_SURFACES - {"api"}:
            self.assertEqual(inv["surfaces"][surf]["status"], "unknown")

        bad_cases = [
            {"confidence": "inferred"},
            {"requirement": "REQ-UNKNOWN-999"},
            {"scenarios": ["Nonexistent Scenario"]},
            {"anchors": [{"reference": "dispatcher.py:L999", "role": "entry", "explains": "Bad line."}]},
        ]
        for idx, patch in enumerate(bad_cases):
            bad = json.loads(json.dumps(minimal_draft))
            bad["units"][0].update(patch)
            self.write(f"docs/baseline/bad-{idx}.json", kit.dump(bad))
            with self.subTest(patch=patch), self.assertRaises(kit.KitError):
                kit.baseline_behavior_compile(self.root, p, f"docs/baseline/bad-{idx}.json")

        with self.assertRaisesRegex(kit.KitError, "Refusing to overwrite"):
            kit.baseline_behavior_compile(self.root, p, "docs/baseline/min-draft.json", output="dispatcher.py", write=True)

    def test_incremental_compile_merges_second_capability_preserving_prior_units_and_custom_fields(self):
        p = self._setup_repo()
        self.write("worker.py", "def run(x):\n    return x + 1\n")
        p["source_paths"] = ["dispatcher.py", "worker.py"]
        self.configure(p, [])
        self.write(
            "openspec/specs/worker/spec.md",
            "# Worker\n\n## Purpose\nRun worker.\n\n## Requirements\n\n"
            "### Requirement: REQ-WORK-001 Increment\n"
            "Verification: manual\n\n"
            "The worker SHALL return x + 1.\n\n"
            "#### Scenario: Increment\n"
            "- WHEN run(1) is called\n"
            "- THEN return 2\n",
        )

        draft_a = {
            "schema_version": 1,
            "capability": "dispatch",
            "sources": ["dispatcher.py"],
            "units": [
                {
                    "id": "BEH-ALPHA-1",
                    "surface": "api",
                    "requirement": "REQ-DISP-001",
                    "scenarios": ["Duplicate registration"],
                    "trigger": "register(fn)",
                    "condition": "fn is callable",
                    "outcome": "Appends fn.",
                    "confidence": "verified",
                    "disposition": "current",
                    "anchors": [
                        {"reference": "dispatcher.py:L4", "role": "entry", "explains": "Entry."},
                        {"reference": "dispatcher.py:L5", "role": "effect", "explains": "Effect."},
                    ],
                    "challenge": {"counterexample": "c", "alternative": "a", "result": "supported", "reason": "r"},
                    "acceptance_cases": [
                        {
                            "stimulus": "register twice",
                            "spec_quote": "- THEN both registrations are retained",
                            "expected": 2,
                            "premises": ["The dispatcher SHALL append duplicate registrations.", "- THEN both registrations are retained"],
                            "source_outcome": 2,
                            "source_reference": "dispatcher.py:L5",
                            "scenarios": ["Duplicate registration"],
                            "status": "compared",
                        }
                    ],
                }
            ],
        }
        self.write("docs/baseline/draft-a.json", kit.dump(draft_a))
        kit.baseline_behavior_compile(self.root, p, "docs/baseline/draft-a.json", write=True)

        inv_path = self.root / "docs/baseline/behavior-inventory.json"
        inv_raw = kit.read_json(inv_path)
        inv_raw["human_note"] = "Keep this custom note."
        inv_path.write_text(kit.dump(inv_raw), encoding="utf-8")

        draft_b = {
            "schema_version": 1,
            "capability": "worker",
            "sources": ["worker.py"],
            "units": [
                {
                    "id": "BEH-BETA-1",
                    "surface": "computation",
                    "requirement": "REQ-WORK-001",
                    "scenarios": ["Increment"],
                    "trigger": "run(x)",
                    "condition": "x is int",
                    "outcome": "Returns x + 1.",
                    "confidence": "verified",
                    "disposition": "current",
                    "anchors": [
                        {"reference": "worker.py:L1", "role": "entry", "explains": "Entry."},
                        {"reference": "worker.py:L2", "role": "effect", "explains": "Returns x+1."},
                    ],
                    "challenge": {"counterexample": "c", "alternative": "a", "result": "supported", "reason": "r"},
                }
            ],
        }
        self.write("docs/baseline/draft-b.json", kit.dump(draft_b))
        merged = kit.baseline_behavior_compile(self.root, p, "docs/baseline/draft-b.json", write=True)
        self.assertEqual(merged["total_units"], 2)

        final_inv = kit.read_json(inv_path)
        self.assertEqual(final_inv["human_note"], "Keep this custom note.")
        self.assertEqual(final_inv["sources"], ["dispatcher.py", "worker.py"])
        by_id = {u["id"]: u for u in final_inv["units"]}
        self.assertEqual(set(by_id), {"BEH-ALPHA-1", "BEH-BETA-1"})
        self.assertEqual(by_id["BEH-ALPHA-1"]["acceptance_cases"][0]["expected"], 2)
        self.assertEqual(final_inv["surfaces"]["api"]["units"], ["BEH-ALPHA-1"])
        self.assertEqual(final_inv["surfaces"]["computation"]["units"], ["BEH-BETA-1"])

    def test_behavior_compile_allows_default_inventory_when_source_paths_is_repo_root(self):
        p = self._setup_repo()
        p["source_paths"] = ["."]
        p["test_paths"] = ["tests"]
        self.configure(p, [])
        draft = {
            "schema_version": 1,
            "capability": "dispatch",
            "sources": ["dispatcher.py"],
            "units": [
                {
                    "id": "BEH-DISP-ROOT",
                    "surface": "api",
                    "requirement": "REQ-DISP-001",
                    "scenarios": ["Duplicate registration"],
                    "trigger": "register(fn)",
                    "condition": "fn is callable",
                    "outcome": "Appends fn.",
                    "confidence": "verified",
                    "disposition": "current",
                    "anchors": [
                        {"reference": "dispatcher.py:L4", "role": "entry", "explains": "Entry."},
                        {"reference": "dispatcher.py:L5", "role": "effect", "explains": "Append."},
                    ],
                    "challenge": {"counterexample": "c", "alternative": "a", "result": "supported", "reason": "r"},
                }
            ],
        }
        self.write("docs/baseline/root-draft.json", kit.dump(draft))
        res = kit.baseline_behavior_compile(self.root, p, "docs/baseline/root-draft.json", write=True)
        self.assertEqual(res["status"], "PASS")
        self.assertTrue(res["written"])
        self.assertTrue((self.root / "docs/baseline/behavior-inventory.json").is_file())
        for protected in ("dispatcher.py", ".ai/policy.json"):
            with self.subTest(protected=protected), self.assertRaisesRegex(kit.KitError, "Refusing to overwrite"):
                kit.baseline_behavior_compile(self.root, p, "docs/baseline/root-draft.json", output=protected, write=True)

    def test_owner_inference_supports_classes_decorators_and_anchor_fallback_while_rejecting_module_only(self):
        self.write(
            "dispatcher.py",
            "DEFAULT_NAME = 'x'\n"
            "\n"
            "class DispatchError(Exception):\n"
            "    pass\n"
            "\n"
            "class Dispatcher:\n"
            "    def __init__(self):\n"
            "        self.entries = []\n"
            "    @property\n"
            "    def count(self):\n"
            "        return len(self.entries)\n"
            "    def register(self, fn):\n"
            "        self.entries.append(fn)\n"
            "        return len(self.entries)\n",
        )
        self.write("notes.txt", "plain text\n")
        p = self.initialize("existing")
        p["source_paths"] = ["dispatcher.py", "notes.txt"]
        self.configure(p, [])
        self.write(
            "openspec/specs/dispatch/spec.md",
            "# Dispatch\n\n## Purpose\nManage registrations.\n\n## Requirements\n\n"
            "### Requirement: REQ-DISP-001 Register handlers\n"
            "Verification: automated\n\n"
            "The dispatcher SHALL append duplicate registrations.\n\n"
            "#### Scenario: Duplicate registration\n"
            "- WHEN register is called twice\n"
            "- THEN both registrations are retained\n",
        )

        def make_draft(unit_id, anchors):
            return {
                "schema_version": 1,
                "capability": "dispatch",
                "sources": ["dispatcher.py"],
                "units": [
                    {
                        "id": unit_id,
                        "surface": "api",
                        "requirement": "REQ-DISP-001",
                        "scenarios": ["Duplicate registration"],
                        "trigger": "trigger",
                        "condition": "condition",
                        "outcome": "outcome",
                        "confidence": "verified",
                        "disposition": "current",
                        "anchors": anchors,
                        "challenge": {"counterexample": "c", "alternative": "a", "result": "supported", "reason": "r"},
                    }
                ],
            }

        # 1. Class-only anchor -> DispatchError
        self.write("docs/baseline/d-class.json", kit.dump(make_draft("BEH-CLS", [
            {"reference": "dispatcher.py:L3-L4", "role": "definition", "explains": "Exception class."},
        ])))
        kit.baseline_behavior_compile(self.root, p, "docs/baseline/d-class.json", output="docs/baseline/inv-class.json", write=True)
        self.assertEqual(kit.read_json(self.root / "docs/baseline/inv-class.json")["units"][0]["owner"], "DispatchError")

        # 2. Decorator line anchor -> Dispatcher.count
        self.write("docs/baseline/d-dec.json", kit.dump(make_draft("BEH-DEC", [
            {"reference": "dispatcher.py:L9", "role": "entry", "explains": "Property decorator line."},
        ])))
        kit.baseline_behavior_compile(self.root, p, "docs/baseline/d-dec.json", output="docs/baseline/inv-dec.json", write=True)
        self.assertEqual(kit.read_json(self.root / "docs/baseline/inv-dec.json")["units"][0]["owner"], "Dispatcher.count")

        # 3. Module-level anchor[0] + method anchor[1] -> falls back to Dispatcher.register
        self.write("docs/baseline/d-fb.json", kit.dump(make_draft("BEH-FB", [
            {"reference": "dispatcher.py:L1", "role": "config-use", "explains": "Module constant."},
            {"reference": "dispatcher.py:L12-L14", "role": "entry", "explains": "Register method."},
        ])))
        kit.baseline_behavior_compile(self.root, p, "docs/baseline/d-fb.json", output="docs/baseline/inv-fb.json", write=True)
        self.assertEqual(kit.read_json(self.root / "docs/baseline/inv-fb.json")["units"][0]["owner"], "Dispatcher.register")

        # 4. Module-level-only and non-Python anchors still reject missing owner
        self.write("docs/baseline/d-mod.json", kit.dump(make_draft("BEH-MOD", [
            {"reference": "dispatcher.py:L1", "role": "config-use", "explains": "Module constant only."},
        ])))
        with self.assertRaisesRegex(kit.KitError, "owner is required when it cannot be inferred from Python AST"):
            kit.baseline_behavior_compile(self.root, p, "docs/baseline/d-mod.json")

        bad_txt = make_draft("BEH-TXT", [
            {"reference": "notes.txt:L1", "role": "config-use", "explains": "Non-Python file."},
        ])
        bad_txt["sources"] = ["notes.txt"]
        self.write("docs/baseline/d-txt.json", kit.dump(bad_txt))
        with self.assertRaisesRegex(kit.KitError, "owner is required when it cannot be inferred from Python AST"):
            kit.baseline_behavior_compile(self.root, p, "docs/baseline/d-txt.json")

    def test_behavior_tasks_source_and_spec_stages_succeed_after_behavior_compile(self):
        p = self._setup_repo()
        self.write(
            "docs/baseline/capability-map.json",
            kit.dump({
                "capabilities": [
                    {
                        "id": "dispatch",
                        "kind": "business",
                        "status": "specified",
                        "purpose": "Manage registrations.",
                        "sources": ["dispatcher.py"],
                        "requirements": ["REQ-DISP-001"],
                        "source_cases": [
                            {
                                "id": "dup-q",
                                "stimulus": "register twice",
                                "path": "dispatcher.py",
                                "reference": "dispatcher.py:L4-L6",
                                "source_outcome": 2,
                            }
                        ],
                    }
                ]
            }),
        )
        kit.coverage_record(self.root, p, "docs/baseline/capability-map.json", "author")
        kit.generation_tasks(self.root, p, "open")

        started_src = kit.generation_tasks(self.root, p, "start", capability="dispatch", stage="source")
        src_attempt = started_src["attempt"]

        self.write(
            "docs/baseline/draft-dispatch.json",
            kit.dump({
                "schema_version": 1,
                "capability": "dispatch",
                "sources": ["dispatcher.py"],
                "units": [
                    {
                        "id": "BEH-DISP-001",
                        "surface": "api",
                        "requirement": "REQ-DISP-001",
                        "scenarios": ["Duplicate registration"],
                        "trigger": "register(fn)",
                        "condition": "fn is callable",
                        "outcome": "Appends fn without deduplication.",
                        "confidence": "verified",
                        "disposition": "current",
                        "anchors": [
                            {"reference": "dispatcher.py:L4-L6", "role": "entry", "explains": "Entry register."},
                            {"reference": "dispatcher.py:L5-L6", "role": "effect", "explains": "Appends fn."},
                        ],
                        "challenge": {"counterexample": "c", "alternative": "a", "result": "supported", "reason": "r"},
                    }
                ],
            }),
        )
        kit.baseline_behavior_compile(self.root, p, "docs/baseline/draft-dispatch.json", write=True)

        fin_src = kit.generation_tasks(self.root, p, "finish", capability="dispatch", stage="source", attempt=src_attempt)
        self.assertEqual(fin_src["status"], "RECORDED")

        started_spec = kit.generation_tasks(self.root, p, "start", capability="dispatch", stage="spec")
        fin_spec = kit.generation_tasks(self.root, p, "finish", capability="dispatch", stage="spec", attempt=started_spec["attempt"])
        self.assertEqual(fin_spec["status"], "RECORDED")

        status_after = kit.generation_tasks(self.root, p, "status")
        row = next(r for r in status_after["tasks"] if r["capability"] == "dispatch")
        self.assertEqual(row["next_stage"], "challenge")

    def test_readback_questions_resolves_capability_map_source_case_slugs_and_preserves_explicit_ids(self):
        p = self._setup_repo()
        self.write(
            "docs/baseline/capability-map.json",
            kit.dump({
                "capabilities": [
                    {
                        "id": "dispatch",
                        "kind": "business",
                        "status": "specified",
                        "purpose": "Manage registrations.",
                        "sources": ["dispatcher.py"],
                        "requirements": ["REQ-DISP-001"],
                        "source_cases": [
                            {
                                "id": "dup-reg",
                                "stimulus": "register twice",
                                "path": "dispatcher.py",
                                "reference": "dispatcher.py:L4-L6",
                                "source_outcome": 2,
                            }
                        ],
                    }
                ]
            }),
        )
        kit.coverage_record(self.root, p, "docs/baseline/capability-map.json", "author")
        expected_qid = kit.readback_questions(self.root, p)["questions"][0]["id"]
        self.assertTrue(expected_qid.startswith("source-"), expected_qid)

        draft = {
            "schema_version": 1,
            "capability": "dispatch",
            "sources": ["dispatcher.py"],
            "not_applicable_surfaces": {
                name: "In-memory single-process helper; surface not used."
                for name in sorted(kit.BEHAVIOR_SURFACES - {"api"})
            },
            "units": [
                {
                    "id": "BEH-DISP-SLUG",
                    "surface": "api",
                    "requirement": "REQ-DISP-001",
                    "scenarios": ["Duplicate registration"],
                    "trigger": "register(fn)",
                    "condition": "fn is callable",
                    "outcome": "Appends fn without deduplication.",
                    "confidence": "verified",
                    "disposition": "current",
                    "anchors": [
                        {"reference": "dispatcher.py:L4-L6", "role": "entry", "explains": "Entry register."},
                        {"reference": "dispatcher.py:L5-L6", "role": "effect", "explains": "Appends fn."},
                    ],
                    "applicable_dimensions": ["normal"],
                    "not_applicable_dimensions_reason": {
                        d: "Out of scope for unit." for d in sorted(kit.BEHAVIOR_DIMENSIONS - {"normal"})
                    },
                    "challenge": {"counterexample": "c", "alternative": "a", "result": "supported", "reason": "r"},
                    "readback_questions": ["dup-reg", expected_qid, "custom-q"],
                    "tests": [
                        {
                            "reference": "tests/test_disp.py:L5",
                            "input": "register twice",
                            "expected": "2",
                            "assertion": "assert d.register(lambda: 1) == 2",
                            "detects": "Deduplication returns 1.",
                            "checks": ["unit"],
                        }
                    ],
                }
            ],
        }
        self.write("docs/baseline/draft-slug.json", kit.dump(draft))
        kit.baseline_behavior_compile(self.root, p, "docs/baseline/draft-slug.json", write=True)
        inv = kit.read_json(self.root / "docs/baseline/behavior-inventory.json")
        self.assertEqual(
            [b["question"] for b in inv["units"][0]["readback_bindings"]],
            [expected_qid, expected_qid, "custom-q"],
        )

        # Verify full readback bind & behavior_record using the resolved slug binding (single expected_qid).
        draft["units"][0]["readback_questions"] = ["dup-reg"]
        self.write("docs/baseline/draft-slug.json", kit.dump(draft))
        kit.baseline_behavior_compile(self.root, p, "docs/baseline/draft-slug.json", write=True)
        self.write("questions.json", kit.dump(kit.readback_questions(self.root, p)))
        kit.readback_open(self.root, p, "r-slug", "questions.json", "examiner")
        scen_body = kit.spec_scenarios((self.root / "openspec/specs/dispatch/spec.md").read_text(encoding="utf-8"))[0]["body"]
        self.write(
            "predictions.json",
            kit.dump({
                "answers": [{
                    "id": expected_qid,
                    "status": "predicted",
                    "expected": 2,
                    "premises": [{"path": "openspec/specs/dispatch/spec.md", "quote": scen_body}],
                }]
            }),
        )
        self.write(
            "judgment.json",
            kit.dump({
                "answers": [{
                    "id": expected_qid,
                    "status": "entailed",
                    "observed": 2,
                    "reason": "Both registrations retained.",
                    "evidence": [{"path": "dispatcher.py", "reference": "dispatcher.py:L5-L6", "role": "effect", "explains": "Appends."}],
                }]
            }),
        )
        kit.readback_record(self.root, p, "r-slug", "predictions.json", "reader")
        kit.readback_record(self.root, p, "r-slug", "judgment.json", "judge", True)
        kit.behavior_bind_readback(self.root, p, "docs/baseline/behavior-inventory.json", "r-slug")
        recorded = kit.behavior_record(self.root, p, "docs/baseline/behavior-inventory.json", "author")
        self.assertEqual(recorded["status"], "PASS", recorded)


if __name__ == "__main__":
    import unittest

    unittest.main()
