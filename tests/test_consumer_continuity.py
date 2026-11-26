"""Path selection for durable consumer observations."""
import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory

from agent_repo_kit import core


class ConsumerContinuityTests(unittest.TestCase):
    def test_direct_python_entries_bind_project_files_without_importing_them(self):
        with TemporaryDirectory() as temporary, patch.dict("os.environ", {"PYTHONPATH": "", "PYTHONSAFEPATH": ""}):
            root = Path(temporary)
            (root / "observer").mkdir()
            for path in ("observer/__init__.py", "observer/__main__.py", "stream", "plain.py"):
                (root / path).write_text("raise AssertionError('must never import to determine identity')\n")
            def entry(*args):
                return core.consumer_command_inputs(root, {"argv": ["{python}", *args], "case_report": {"format": "ark-json"}})

            self.assertEqual(entry("-m", "observer"),
                             ({"observer/__init__.py", "observer/__main__.py"}, ["observer/__init__.py", "observer/__main__.py"], True))
            self.assertEqual(entry("-B", "-mplain"), ({"plain.py"}, ["plain.py"], True))
            self.assertEqual(entry("-B", "stream"), ({"stream"}, None, True))
            self.assertEqual(entry("-m", "unresolved"), (set(), None, False))
            self.assertEqual(entry("-I", "-m", "observer"), (set(), None, False))
            self.assertEqual(entry("-c", "import external"), (set(), None, True))
            (root / "observer" / "__main__.py").unlink()
            self.assertEqual(entry("-m", "observer"), (set(), None, False))

    def test_catalog_replays_forward_and_reverse_in_acceptance_order(self):
        def row(identity, previous=None):
            return {"id": identity, "identity": identity, "consumer": "subscriber",
                    **({"previous": ["subscriber", previous, previous]} if previous else {})}

        acceptances = {change: ({"change": change, "assertions": [record]}, None, True)
                       for change, record in (("first", row("A")), ("later", row("B", "A")),
                                              ("earlier-name", row("A", "B")))}
        key = ("subscriber", "A", "A")
        self.assertEqual(set(core.accepted_consumer_catalog(acceptances, set(acceptances))), {key})
        self.assertEqual(set(core.accepted_consumer_catalog(acceptances, {"first", "later"})), {("subscriber", "B", "B")})
        self.assertEqual(set(core.accepted_consumer_catalog(acceptances, {"first", "later"}, {"first"})),
                         {("subscriber", "B", "B")})
        self.assertEqual(set(core.accepted_consumer_catalog(acceptances, set(acceptances), {"first"})), {key})

    def test_offline_consumer_original_requires_the_accepted_full_inventory(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            policy = core.default_policy("existing", [])
            runtime = "config/channel.md"
            observer = "tests/observe"
            core.transact(root, {runtime: "mode: native\n", observer: "public observer\n"})
            initial, witness = core.file_identity(root, runtime), core.file_identity(root, observer)
            accepted = {"first": ({"plan": {"continuity": ["config"]}, "runtime_files": {runtime: initial}}, None, True)}
            transition = {"coverage": ["config"], "original_inputs": {observer: witness}, "original_checks": {}}

            def seal(entry):
                record = {"schema_version": 1, "adrs": {}, "agreements": {}, "files": {runtime: entry}}
                core.atomic(root / ".ai/established.json", core.dump({"governance": core.sealed_governance(record)}))

            def baseline():
                return core.consumer_transition_baseline(root, policy, "replacement", [transition], accepted, {"first"}, None)

            self.assertIsNone(baseline())
            seal(initial)
            original = baseline()
            self.assertTrue(core.consumer_original_worktree_matches(root, policy, original))
            core.atomic(root / runtime, "mode: alternate\n")
            self.assertEqual(baseline(), original)
            self.assertFalse(core.consumer_original_worktree_matches(root, policy, original))
            advanced = core.file_identity(root, runtime)
            seal({"sha256": advanced, "change": "update-input", "previous": {"sha256": initial}})
            self.assertEqual(baseline(), original)
            core.transact(root, {"openspec/changes/archive/2026-11-26-update-input/proposal.md": "# Update\n"})
            renewed = baseline()
            self.assertNotEqual(renewed, original)
            self.assertTrue(core.consumer_original_worktree_matches(root, policy, renewed))
            core.atomic(root / observer, "modified evidence input\n")
            self.assertFalse(core.consumer_original_worktree_matches(root, policy, renewed))

    def test_excluded_child_stays_excluded_from_inherited_obligation(self):
        metadata = {"scope": ["config/"], "scope_exclusions": ["config/other.json"]}
        self.assertFalse(core.continuity_scope(metadata, ["config/current.json"], ["config/other.json"]))
        self.assertTrue(core.continuity_scope(metadata, ["config/current.json"], ["config/current.json"]))
        self.assertTrue(core.continuity_scope(metadata, ["config/current.json"], ["config"]))

    def test_repository_fallback_uses_actual_diff(self):
        metadata = {"scope": ["."], "scope_source": "repository"}
        self.assertFalse(core.continuity_scope(metadata, ["README.md"], ["relay.py"]))
        self.assertTrue(core.continuity_scope(metadata, ["relay.py"], ["relay.py"]))

    def test_legacy_bare_scope_uses_only_the_selected_version_tree(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            policy = core.default_policy("existing", [])
            policy["source_paths"] = ["runtime"]
            core.git(root, "init")
            core.atomic(root / ".gitignore", "/editorial/\n")
            core.git(root, "add", ".gitignore")
            core.git(root, "-c", "user.name=Scope Fixture", "-c", "user.email=fixture@example.invalid",
                     "commit", "-m", "Initial configuration")
            original = core.native_scope_revision(root)
            proposal = "The label `editorial` appears in context.\n"
            fallback = {"scope": ["runtime"], "scope_source": "repository"}
            (root / "editorial").mkdir()
            self.assertEqual(core.file_change_scope(root, policy, proposal, original), fallback)
            core.atomic(root / "editorial" / "README.md", "# Independent wording\n")
            self.assertEqual(core.file_change_scope(root, policy, proposal, original), fallback)
            self.assertEqual(core.file_change_scope(root, policy, proposal), fallback)
            core.git(root, "add", "-f", "editorial/README.md")
            core.git(root, "-c", "user.name=Scope Fixture", "-c", "user.email=fixture@example.invalid",
                     "commit", "-m", "Record the legacy directory")
            declared = {"scope": ["editorial"], "scope_source": "proposal"}
            self.assertEqual(core.file_change_scope(root, policy, proposal, core.native_scope_revision(root)), declared)
            self.assertEqual(core.file_change_scope(root, policy, proposal, original), fallback)
            self.assertEqual(core.file_change_scope(root, policy, "Scope: `editorial`", original), declared)

    def test_consumer_junit_needs_emitter_run_identity(self):
        with TemporaryDirectory() as temporary:
            report = Path(temporary) / "cases.xml"
            template = '<testsuite{}><testcase classname="observer" name="ordered"/></testsuite>'
            report.write_text(template.format(""))
            self.assertEqual(core.execution_cases(report, "junit", "current")[0]["status"], "PASS")
            for field in ('', ' ark_run_id="older"'):
                report.write_text(template.format(field))
                with self.assertRaisesRegex(core.KitError, "exact ARK_RUN_ID"):
                    core.execution_cases(report, "junit", "current", bound=True)
            report.write_text(template.format(' ark_run_id="current"'))
            self.assertEqual(core.execution_cases(report, "junit", "current", bound=True),
                             [{"id": "observer::ordered", "status": "PASS"}])
