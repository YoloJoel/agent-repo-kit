"""REQ-WORKFLOW-001: a routed Change has the same obligations at all entry points."""
from agent_repo_kit import core as kit
from test_workflows import RepositoryCase


class ProjectObligationsTests(RepositoryCase):
    change = "openspec/changes/add-store/"
    spec = ("## ADDED Requirements\n### Requirement: REQ-STORE-001 Empty store\n"
            "The service SHALL create an empty store.\n#### Scenario: First open\n"
            "- WHEN a new store opens\n- THEN it contains no rows.\n")

    def setUp(self):
        super().setUp()
        self.git_start()
        self.p = self.initialize()
        self.write("README.md", "Storage schema changes require design, spec and an accepted decision.\n")
        self.p["artifact_rules"] = {"storage": {"paths": ["store.py"], "source": "README.md", "requires": ["spec", "design", "adr"]}}
        self.configure(self.p, [{"name": "unit", "argv": ["{python}", "-c", "import runpy; runpy.run_path('tests/test_store.py')"]}])
        kit.rule_record(self.root, self.p, 'project rule reviewer')
        self.base = self.commit()
        self.write("store.py", "import sqlite3\n\ndef open_store(path):\n    with sqlite3.connect(path) as db:\n        db.execute('create table if not exists events (id integer primary key)')\n    db.close()\n")
        self.write("tests/test_store.py", "# REQ-STORE-001\nimport sqlite3, tempfile\nfrom pathlib import Path\nfrom store import open_store\nwith tempfile.TemporaryDirectory() as directory:\n    path = Path(directory) / 'log.db'\n    open_store(path)\n    with sqlite3.connect(path) as reopened:\n        assert reopened.execute('select id from events').fetchall() == []\n    reopened.close()\n")
        self.write(self.change + "proposal.md", "# Open a store\n## Impact\nUpdate `store.py` and `tests/`.\n")
        self.write(self.change + "tasks.md", "- [x] Verify opening a new store.\n")

    def report(self):
        return kit.local_check(self.root, kit.policy_at(self.root), self.base)

    def codes(self):
        return {f["code"] for result in self.report()["changes"] for f in result.get("findings", [])}

    def test_incomplete_change_does_not_default_to_maintenance(self):
        self.p.pop("artifact_rules")
        self.configure(self.p, self.p["checks"])
        self.assertIn("change-intent", self.codes())
        self.write(self.change + "proposal.md", "# Feature\nKind: feature\n## Impact\nUpdate `store.py` and `tests/`.\n")
        self.assertIn("required-delta", self.codes())

    def test_scoped_project_policy_applies_to_actual_diff_and_reuses_accepted_adr(self):
        proposal = self.write(self.change + "proposal.md", "# Storage\n## Impact\nUpdate `store.py` and `tests/`.\nRisks: none\nRisk-Reason: reviewed by developer\n")
        self.assertTrue({"required-delta", "required-design", "required-adr"}.issubset(self.codes()))
        self.write(self.change + "specs/store/spec.md", self.spec)
        self.write(self.change + "design.md", "# Storage layout\nUse a single local empty table.\n")
        adr = self.write("docs/adr/0001-storage.md", "# Storage\nStatus: Proposed\n## Context\nLocal records.\n## Decision\nKeep durable state.\n## Alternatives\nMemory only.\n## Consequences\nUse disk.\n")
        proposal.write_text(proposal.read_text() + "ADR: docs/adr/0001-storage.md\n")
        self.assertIn("required-adr", self.codes())
        adr.write_text(adr.read_text().replace("Status: Proposed", "Status: Accepted"))
        report = self.report()
        self.assertEqual(report["status"], "PASS", report)

    def test_current_requirement_can_cover_restorative_fix(self):
        self.p.pop("artifact_rules")
        self.configure(self.p, self.p["checks"])
        self.write("openspec/specs/store/spec.md", self.spec.split("\n",1)[1])
        proposal = self.write(self.change + "proposal.md", "# Restore empty store\nKind: fix\nCurrent-Requirements: REQ-STORE-001\n## Impact\nUpdate `store.py` and `tests/`.\n")
        report = self.report()
        self.assertEqual(report["status"], "PASS", report)
        proposal.write_text(proposal.read_text().replace("REQ-STORE-001","REQ-STORE-999"))
        self.assertIn("unknown-current-requirement", self.codes())

    def test_semantic_rule_requires_assessment_and_named_rule_enforces_assets(self):
        self.p["artifact_rules"]["storage"].pop("paths")
        self.configure(self.p, self.p["checks"])
        self.write(self.change + "specs/store/spec.md", self.spec)
        self.assertIn("risk-assessment", self.codes())
        self.write(self.change + "proposal.md", "# Change\nRisks: storage\n## Impact\nUpdate `store.py` and `tests/`.\n")
        self.assertTrue({"required-design","required-adr"}.issubset(self.codes()))

    def test_matching_policy_paths_keep_lightweight_notes_from_waiving_requirements(self):
        kit.note_change(self.root,self.p,["store.py"],"mechanical","Preserve existing schema.","reviewer",self.base)
        report=self.report()
        self.assertNotIn("store.py", report["lightweight_files"])
        self.assertIn("required-adr", self.codes())

    def test_handoff_follows_original_superpowers_plan_and_binds_its_content(self):
        self.write(self.change + "specs/store/spec.md", self.spec)
        self.write(self.change + "proposal.md", "# Feature\n## Impact\nUpdate `store.py` and `tests/`.\n")
        self.p.pop("artifact_rules")
        self.configure(self.p, self.p["checks"])
        plan = self.write("docs/superpowers/plans/store.md", "# Implementation\n- [ ] Test opening twice.\n")
        self.write(self.change + "tasks.md", "# Tasks\nWorkflow-Source: docs/superpowers/plans/store.md\n")
        self.write("docs/superpowers/specs/store-design.md", "# Design\nKeep durable rows in one local table.\n")
        self.write(self.change + "design.md", "# Design\nWorkflow-Source: docs/superpowers/specs/store-design.md\n")
        self.assertIn("unfinished-tasks", self.codes())
        first = kit.fingerprint(self.root, self.p, "add-store")
        plan.write_text(plan.read_text().replace("[ ]", "[x]"))
        self.assertNotEqual(first, kit.fingerprint(self.root, self.p, "add-store"))
        report = self.report()
        self.assertEqual(report["status"], "PASS", report)
        self.assertFalse((self.root / self.change / "ark.json").exists())
        self.assertFalse((self.root / "openspec/specs/store/spec.md").exists())

    def test_committed_broad_scope_delivery_checks_actual_path_rules(self):
        # The proposal names no concrete production files, so the ADR rule is diff-driven.
        self.write(self.change + "proposal.md", "# Storage\nKind: maintenance\nPreserves: public interface\n")
        self.write(self.change + "design.md", "# Design\nRetain the project storage interface.\n")
        self.write(self.change + "specs/store/spec.md", self.spec)
        for committed in (False, True):
            if committed:
                self.commit()
            for base in (None, self.base):
                with self.subTest(committed=committed, base=base):
                    report = kit.verify(self.root, self.p, "delivery", "add-store", base)
                    self.assertIn("required-adr", {finding["code"] for finding in report["findings"]}, report)

    def test_docs_fast_path_honors_declared_consumers_and_keeps_plain_copy_light(self):
        self.run_git("reset", "--hard", self.base)
        self.run_git("clean", "-fd")
        self.configure(self.p, [{"name": "unit", "argv": ["{python}", "-c", "print('guide verification')"]}])
        self.write("notes.md", "# Clarify the storage guide\n")
        light = kit.local_check(self.root, self.p, self.base)
        self.assertEqual(light["status"], "PASS", light)
        self.assertEqual(light["executed_check_count"], 0)
        self.assertEqual(light["changes"], [])

        directory = "openspec/changes/update-guide/"
        self.write(directory + "proposal.md", "# Clarify the storage guide\nKind: docs\n")
        self.write(directory + "tasks.md", "- [x] Update the guide.\n")
        self.write(directory + "behavior-plan.json", kit.dump({"cases": [], "consumers": {"guide reader": ["missing"]}}))
        for phase in ("ready", "delivery"):
            report = kit.verify(self.root, self.p, phase, "update-guide")
            self.assertEqual(report["status"], "PENDING", report)
            self.assertIn("consumer-verification", {item["code"] for item in report["findings"]}, report)
        for base in (None, self.base):
            report = kit.local_check(self.root, self.p, base)
            self.assertEqual(report["status"], "PENDING", report)
            self.assertIn("consumer-verification", {item["code"] for change in report["changes"] for item in change["findings"]}, report)

        self.write(directory + "behavior-plan.json", kit.dump({"cases": [
            {"id": "GUIDE", "effect": "target", "source": "proposal", "expected": "Guide can be rendered", "checks": ["unit"]}
        ], "consumers": {"guide reader": ["GUIDE"]}}))
        self.write("tests/test_guide.py", "from pathlib import Path\nassert Path('notes.md').read_text().startswith('# Clarify')\n")
        self.run_git("add", "tests/test_guide.py")
        self.run_git("commit", "-m", "Guide assertion fixture")
        self.configure(self.p, [{"name": "unit", "argv": ["{python}", "-c", "exec(open('tests/test_guide.py').read())"]}])
        report = kit.local_check(self.root, self.p)
        self.assertEqual(report["status"], "PASS", report)
        self.assertEqual(report["executed_check_count"], 1)

    def test_committed_docs_scope_routes_subsequent_document_diff(self):
        for scope in ("docs/usage/", "docs/usage/guide.md"):
            with self.subTest(scope=scope):
                self.check_committed_document_scope(scope)

    def check_committed_document_scope(self, scope):
        self.run_git("reset", "--hard")
        self.run_git("checkout", "--detach", self.base)
        self.run_git("clean", "-fd")
        guide = self.write("docs/usage/guide.md", "# Start here\n")
        self.write("tests/test_guide.py", "from pathlib import Path\nassert Path('docs/usage/guide.md').read_text().startswith('# Start')\n")
        self.configure(self.p, [{"name": "guide", "argv": ["{python}", "-c", "exec(open('tests/test_guide.py').read())"]}])
        directory = "openspec/changes/update-guide/"
        self.write(directory + "proposal.md", f"# Guide\nKind: docs\nUpdate `{scope}`.\n")
        self.write(directory + "tasks.md", "- [x] Update the guide.\n")
        self.write(directory + "behavior-plan.json", kit.dump({"cases": [
            {"id": "GUIDE", "effect": "target", "source": "proposal", "expected": "Start heading", "checks": ["guide"]}
        ], "consumers": {"guide reader": ["GUIDE"]}}))
        docs_base = self.commit()
        self.write("README.md", "Storage schema changes require design, spec and an accepted decision.\n")
        self.write("other-readme.md", "# Typo corrected outside the guide\n")
        light = kit.local_check(self.root, self.p, docs_base)
        self.assertEqual(light["status"], "PASS", light)
        self.assertEqual(light["executed_check_count"], 0)

        self.write("docs/usage/guide.md", "# Broken heading\n")
        for committed in (False, True):
            if committed:
                self.commit()
            with self.subTest(committed=committed):
                broken = kit.local_check(self.root, self.p, docs_base)
                self.assertEqual(broken["status"], "FAIL", broken)
                self.assertEqual(broken["changes"][0]["checks"][0]["status"], "FAIL")
                self.assertEqual(broken["executed_check_count"], 1)
                for base in (None, docs_base):
                    direct = kit.verify(self.root, self.p, "delivery", "update-guide", base)
                    self.assertEqual(direct["status"], "FAIL", direct)
                    self.assertEqual(direct["checks"][0]["status"], "FAIL")
        guide.unlink()
        guide.parent.rmdir()
        deleted = kit.local_check(self.root, self.p, docs_base)
        self.assertEqual(deleted["status"], "FAIL", deleted)
        self.assertEqual(deleted["executed_check_count"], 1)
        self.write("docs/usage/guide.md", "# Start again\n")
        restored = kit.local_check(self.root, self.p, docs_base)
        self.assertEqual(restored["status"], "PASS", restored)
        self.assertEqual(restored["executed_check_count"], 1)

    def test_out_of_scope_document_does_not_route_a_consumer_check(self):
        self.run_git("reset", "--hard", self.base)
        self.run_git("clean", "-fd")
        self.p.pop("artifact_rules")
        self.configure(self.p, [{"name": "guide", "argv": ["{python}", "-c", "assert False"]}])
        self.write("docs/usage/guide.md", "# Guide\n")
        self.write("docs/usage/ignored.md", "# Ignored\n")
        directory = "openspec/changes/update-guide/"
        self.write(directory + "proposal.md",
                   "# Guide\nKind: docs\n## In scope\nUpdate `docs/usage/guide.md`.\n"
                   "## Out of scope\n- `README.md`\n### Also excluded\n- `docs/usage/ignored.md`\n"
                   "## Context\nSee `README.md` for project background.\n")
        self.write(directory + "tasks.md", "- [x] Review guide.\n")
        self.write(directory + "behavior-plan.json", kit.dump({"cases": [
            {"id": "GUIDE", "effect": "target", "source": "proposal", "expected": "Guide policy", "checks": ["guide"]}
        ], "consumers": {"guide reader": ["GUIDE"]}}))
        self.assertEqual(kit.change_at(self.root, self.p, "update-guide")[1]["scope"], ["docs/usage/guide.md"])
        # A line declaration and legacy prose preserve the same exclusion.
        for opening in ("Scope: `docs/usage/guide.md`", "Update `docs/usage/guide.md`."):
            self.write(directory + "proposal.md",
                       f"# Guide\nKind: docs\n{opening}\n"
                       "- **Out of scope:** `README.md`\n"
                       "See `README.md` for context.\n"
                       "~~~markdown\nScope: `docs/usage/ignored.md`\n~~~\n")
            self.assertEqual(kit.change_at(self.root, self.p, "update-guide")[1]["scope"], ["docs/usage/guide.md"])
        base = self.commit()
        self.write("README.md", "# Typo only\n")
        for committed in (False, True):
            if committed:
                self.commit()
            with self.subTest(committed=committed):
                report = kit.local_check(self.root, self.p, base)
                self.assertEqual(report["status"], "PASS", report)
                self.assertEqual(report["executed_check_count"], 0)
                self.assertEqual(report["changes"], [])
        self.write("docs/usage/guide.md", "# Changed guide\n")
        report = kit.local_check(self.root, self.p, base)
        self.assertEqual(report["status"], "FAIL", report)
        self.assertEqual(report["executed_check_count"], 1)

    def test_directory_scope_honors_path_exclusions_across_delivery_entries(self):
        self.run_git("reset", "--hard", self.base)
        self.run_git("clean", "-fd")
        self.p.pop("artifact_rules")
        self.configure(self.p, [{"name": "service", "argv": ["{python}", "-c", "from pkg.service import value; assert value == 2"]}])
        self.write("pkg/README.md", "# Guide\n")
        self.write("pkg/sibling.md", "# Existing sibling\n")
        self.write("pkg/blocked.json", '{"mode": "stable"}\n')
        self.write("pkg/private/config.json", '{"mode": "stable"}\n')
        change = "scoped-service"
        directory = f"openspec/changes/{change}/"
        self.write(directory + "proposal.md",
                   "# Service\nKind: maintenance\nPreserves: default setup\n"
                   "Scope: `pkg/`\n## Out of scope\n"
                   "- `pkg/blocked.json`, `pkg/private/` and `pkg/README.md`\n")
        self.write(directory + "design.md", "# Design\nWorkflow-Source: pkg/README.md\n")
        self.write(directory + "tasks.md", "- [x] Verify the service.\n")
        self.write(directory + "behavior-plan.json", kit.dump({"cases": [
            {"id": "SERVICE", "effect": "target", "source": "proposal", "expected": "Value is two", "checks": ["service"]}
        ], "consumers": {"service reader": ["SERVICE"]}}))
        declared = self.commit()
        ready = kit.verify(self.root, self.p, "ready", change, declared)
        self.assertEqual(ready["status"], "PASS", ready)
        control = self.commit()

        self.write("pkg/README.md", "# Typo only\n")
        for committed in (False, True):
            if committed:
                self.commit()
            with self.subTest(case="excluded prose", committed=committed):
                for base in ((control,) if committed else (None, control)):
                    report = kit.local_check(self.root, self.p, base)
                    self.assertEqual(report["status"], "PASS", report)
                    self.assertEqual(report["executed_check_count"], 0)
                    self.assertEqual(report["changes"], [])
        self.run_git("reset", "--hard", control)
        self.write("pkg/service.py", "value = 2\n")
        for base in (None, control):
            allowed = kit.verify(self.root, self.p, "delivery", change, base)
            self.assertEqual(allowed["status"], "PASS", allowed)
        report = kit.local_check(self.root, self.p, control)
        self.assertEqual(report["status"], "PASS", report)
        self.assertEqual(report["executed_check_count"], 1)
        files = kit.read_json(self.root / ".ai/established.json")["files"]
        self.assertIn("pkg/service.py", files)
        self.assertNotIn("pkg/blocked.json", files)
        self.assertNotIn("pkg/private/config.json", files)
        self.run_git("reset", "--hard", control)
        self.run_git("clean", "-fd")

        scenarios = [
            ("pkg/blocked.json", None),
            ("pkg/private/config.json", None),
            ("pkg/blocked.json", "pkg/allowed.json"),
            ("pkg/sibling.md", "pkg/private/moved.json"),
        ]
        for source, destination in scenarios:
            self.write("pkg/service.py", "value = 2\n")
            if destination:
                self.run_git("add", source)
                self.run_git("mv", source, destination)
            else:
                self.write(source, '{"mode": "changed"}\n')
            blocked_path = destination if destination and "/private/" in destination else source
            for committed in (False, True):
                if committed:
                    self.commit()
                with self.subTest(source=source, destination=destination, committed=committed):
                    for base in (None, control):
                        failed = kit.verify(self.root, self.p, "delivery", change, base)
                        self.assertEqual(failed["status"], "FAIL", failed)
                        self.assertTrue(any(f["code"] == "scope" and blocked_path in f["message"]
                                            for f in failed["findings"]), failed)
                    for base in ((control,) if committed else (None, control)):
                        check = kit.local_check(self.root, self.p, base)
                        self.assertEqual(check["status"], "FAIL", check)
                        self.assertTrue(any(blocked_path in f.get("message", "")
                                            for row in check["changes"] for f in [row, *row.get("findings", [])]), check)
            self.run_git("reset", "--hard", control)
            self.run_git("clean", "-fd")

    def test_mixed_type_renames_enforce_scope_for_both_paths(self):
        self.run_git("reset", "--hard", self.base)
        self.run_git("clean", "-fd")
        self.p.pop("artifact_rules")
        self.configure(self.p, [{"name": "settings", "argv": ["{python}", "-c", "exec(open('tests/settings.py').read())"]}])
        self.write("tests/settings.py",
                   "import json\nfrom pathlib import Path\n"
                   "paths = ['pkg/live.json', 'pkg/renamed.md', 'pkg/hidden/config.md']\n"
                   "settings = next(Path(p) for p in paths if Path(p).exists())\n"
                   "assert json.loads(settings.read_text())['value'] == 2\n")
        self.write("pkg/live.json", '{"value": 2, "route": "service-setting"}\n')
        self.write("pkg/hidden/guide.md", '{"manual": "setup instructions"}\n')
        self.write("pkg/allowed.md", '{"manual": "ordinary usage"}\n')
        change = "move-config"
        directory = f"openspec/changes/{change}/"
        self.write(directory + "proposal.md",
                   "# Move config\nKind: maintenance\nPreserves: the configured value\n"
                   "Scope: `pkg/` and `tests/`\n## Out of scope\n- `pkg/hidden/`\n")
        self.write(directory + "tasks.md", "- [x] Verify the preserved value.\n")
        self.write(directory + "behavior-plan.json", kit.dump({"cases": [
            {"id": "VALUE", "effect": "preserve", "source": "pkg/live.json", "expected": "Configured value is two",
             "checks": ["settings"], "fixtures": ["tests/settings.py"]}
        ], "consumers": {"service reader": ["VALUE"]}}))
        kit.baseline_inventory(self.root, self.p)
        self.write("docs/baseline/modules/settings.md",
                   "# Settings\n## Purpose\nSet value.\n## Flow\nRead JSON.\n"
                   "## State and failure\nStatic.\n## Evidence\npkg/live.json:L1\n## Gaps\nNone.\n")
        kit.baseline_review(self.root, self.p, "docs/baseline/modules/settings.md", ["pkg/live.json"], "fixture")
        self.write("docs/settings-transition.md", "# Decision\nThe config location may move while the value is preserved.\n")
        kit.knowledge_transition(self.root, self.p, "docs/baseline/modules/settings.md", "fixture",
                                 "docs/settings-transition.md", obsolete=True)
        original = self.commit()
        ready = kit.verify(self.root, self.p, "ready", change, original)
        self.assertEqual(ready["status"], "PASS", ready)
        control = self.commit()
        anchor = self.root / directory / "baseline-anchor.json"
        original_anchor = anchor.read_bytes()

        scenarios = [
            ("pkg/hidden/guide.md", "pkg/guide.json", "pkg/hidden/guide.md"),
            ("pkg/live.json", "pkg/hidden/config.md", "pkg/hidden/config.md"),
            ("pkg/live.json", "pkg/renamed.md", None),
        ]
        for source, destination, blocked in scenarios:
            for mode in ("worktree", "staged", "committed"):
                self.run_git("reset", "--hard", control)
                self.run_git("clean", "-fd")
                if mode == "worktree":
                    moved = (self.root / source).rename(self.root / destination)
                    moved.write_text(moved.read_text() + "\n", encoding="utf-8")
                else:
                    self.run_git("mv", source, destination)
                    if mode == "committed":
                        self.commit()
                with self.subTest(source=source, destination=destination, mode=mode):
                    index = self.run_git("ls-files", "--stage")
                    objects = self.run_git("cat-file", "--batch-all-objects", "--batch-check=%(objectname)")
                    wanted = "FAIL" if blocked else "PASS"
                    for base in ((control,) if mode == "committed" else (None, control)):
                        report = kit.local_check(self.root, self.p, base)
                        self.assertEqual(report["status"], wanted, report)
                        self.assertTrue({source, destination}.issubset(report["behavior_files"]), report)
                        if blocked:
                            self.assertTrue(any(blocked in f.get("message", "") for row in report["changes"]
                                                for f in [row, *row.get("findings", [])]), report)
                    for base in (None, control):
                        report = kit.verify(self.root, self.p, "delivery", change, base)
                        self.assertEqual(report["status"], wanted, report)
                        if blocked:
                            self.assertTrue(any(f["code"] == "scope" and blocked in f["message"]
                                                for f in report["findings"]), report)
                    self.assertEqual(anchor.read_bytes(), original_anchor)
                    self.assertEqual(self.run_git("ls-files", "--stage"), index)
                    self.assertEqual(self.run_git("cat-file", "--batch-all-objects", "--batch-check=%(objectname)"), objects)

        self.run_git("reset", "--hard", control)
        self.run_git("clean", "-fd")
        self.run_git("mv", "pkg/hidden/guide.md", "pkg/hidden/renamed.md")
        light_rename = kit.local_check(self.root, self.p, control)
        self.assertEqual(light_rename["status"], "PASS", light_rename)
        self.assertEqual(light_rename["executed_check_count"], 0)
        self.run_git("reset", "--hard", control)
        self.write("pkg/hidden/guide.md", "# Independent copy edit\n")
        for base in (None, control):
            light = kit.local_check(self.root, self.p, base)
            self.assertEqual(light["status"], "PASS", light)
            self.assertEqual(light["executed_check_count"], 0)
        (self.root / "pkg/hidden/guide.md").unlink()
        self.write("pkg/unrelated.json", '{"new": [15, 38, 54], "unrelated": true}\n')
        for base in (None, control):
            separate = kit.local_check(self.root, self.p, base)
            self.assertEqual(separate["status"], "PASS", separate)
            self.assertNotIn("pkg/hidden/guide.md", separate["behavior_files"])
            self.assertEqual(separate["executed_check_count"], 1)

    def test_broken_or_recursive_workflow_document_cannot_be_delivered(self):
        self.write(self.change + "tasks.md", "Workflow-Source: docs/superpowers/plans/store.md\n")
        with self.assertRaisesRegex(kit.KitError, "Workflow-Source"):
            self.report()
        self.write("docs/superpowers/plans/store.md", "Workflow-Source: openspec/changes/add-store/tasks.md\n")
        with self.assertRaisesRegex(kit.KitError, "Workflow-Source"):
            self.report()
