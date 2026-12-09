"""Path selection for durable consumer observations."""
import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory

from agent_repo_kit import core


class ConsumerContinuityTests(unittest.TestCase):
    def test_legacy_scope_policy_compares_the_original_version_number(self):
        policy = core.default_policy("existing", [])
        policy["legacy_metadata"] = {"scale": 0.1}
        original = core.dump(policy)
        marker = '\n  "schema_version": 1,'
        self.assertEqual(original.count(marker), 1)
        accepted = ("1", "1.0", "1.00000", "100e-2", "0.10e1", "10000000000000000e-16")
        rejected = ("1.0000000000000001", "0.99999999999999999", "10000000000000001e-16",
                    "1e999999999999999999999", "1e-999999999999999999999", "NaN", "Infinity",
                    "true", '"1.0"')
        for token in accepted + rejected:
            with self.subTest(token=token):
                raw = original.replace(marker, f'\n  "schema_version": {token},').encode()
                recovered = core.legacy_scope_policy(raw)
                if token in accepted:
                    self.assertEqual(recovered, policy)
                    self.assertIs(type(recovered["legacy_metadata"]["scale"]), float)
                else:
                    self.assertIsNone(recovered)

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

    def test_python_module_entries_accept_repository_root_alias_only(self):
        with TemporaryDirectory() as temporary, patch.dict("os.environ", {"PYTHONPATH": "", "PYTHONSAFEPATH": ""}):
            container = Path(temporary).resolve()
            physical_parent = container / "physical"
            root = physical_parent / "project"
            package = root / "observer"
            package.mkdir(parents=True)
            for source in ("__init__.py", "__main__.py"):
                (package / source).write_text("raise AssertionError('must never import to determine identity')\n")
            alias = container / "alias"
            try:
                alias.symlink_to(physical_parent, target_is_directory=True)
            except OSError as exc:
                self.skipTest(f"Directory symlink unavailable: {exc}")

            def entry(repository, module="observer", **options):
                check = {"argv": ["{python}", "-m", module], "case_report": {"format": "ark-json"}}
                return core.consumer_command_inputs(repository, check, **options)

            aliased_root = alias / "project"
            paths = ["observer/__init__.py", "observer/__main__.py"]
            expected = (set(paths), paths, True)
            unresolved = (set(), None, False)
            self.assertEqual(entry(root), expected)
            for resolve_aliases in (False, True):
                with self.subTest(resolve_aliases=resolve_aliases):
                    self.assertEqual(entry(aliased_root, resolve_aliases=resolve_aliases), expected)
            self.assertEqual(entry(aliased_root, "missing_observer"), unresolved)

            outside = physical_parent / "outside"
            outside.mkdir()
            external_module = outside / "external_observer.py"
            external_module.write_text("raise AssertionError('must never import external code')\n")
            with patch.dict("os.environ", {"PYTHONPATH": str(alias / "outside")}):
                self.assertEqual(entry(aliased_root, "external_observer"), unresolved)

            (package / "__main__.py").unlink()
            self.assertEqual(entry(aliased_root), unresolved)
            for target in (external_module, package / "__init__.py"):
                with self.subTest(target=target.name):
                    (package / "__main__.py").symlink_to(target)
                    self.assertEqual(entry(aliased_root), unresolved)
                    (package / "__main__.py").unlink()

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

    def test_native_scope_closure_is_idempotent_for_one_delivery(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            policy = core.default_policy("existing", [])
            change = root / "openspec/changes/scope-probe"
            proposal = b"Scope: `docs/review.md`\n"
            core.transact(root, {".ai/policy.json": core.dump(policy),
                                 "openspec/changes/scope-probe/proposal.md": proposal})
            metadata = core.file_change_scope(root, policy, proposal.decode(), details=True)
            result = {"schema_version": 1, "change": change.name, "phase": "delivery", "status": "PASS",
                      "run_id": "20261126T000000-00000001", "fingerprint": "a" * 64, "source_ref": None,
                      "scope_inputs": core.native_scope_inputs(policy, metadata, None, proposal)}
            first, raw = core.prepare_native_scope_acceptance(root, policy, change, metadata, result)
            core.atomic(change / core.NATIVE_SCOPE_ACCEPTANCE, raw)
            verification = change / "verification.json"
            core.atomic(verification, core.dump({"native_delivery_attempt": core.native_delivery_identity(result)}))
            self.assertEqual(core.native_scope_acceptance(root, change, proposal), (None, None))
            core.atomic(change / core.NATIVE_DELIVERY, core.dump(core.native_delivery_record(result, first)))
            self.assertEqual(core.native_scope_acceptance(root, change, proposal), (metadata, first))
            self.assertEqual(core.prepare_native_scope_acceptance(root, policy, change, metadata, result), (first, None))
            newer = {**result, "run_id": "20261126T000000-00000002", "fingerprint": "b" * 64}
            core.atomic(verification, core.dump({"native_delivery_attempt": core.native_delivery_identity(newer)}))
            self.assertEqual(core.native_scope_acceptance(root, change, proposal), (None, None))
            second, raw = core.prepare_native_scope_acceptance(root, policy, change, metadata, newer)
            self.assertNotEqual(first, second)
            core.atomic(change / core.NATIVE_SCOPE_ACCEPTANCE, raw)
            self.assertEqual(core.native_scope_acceptance(root, change, proposal), (None, None))
            core.atomic(change / core.NATIVE_DELIVERY, core.dump(core.native_delivery_record(newer, second)))
            self.assertEqual(core.native_scope_acceptance(root, change, proposal, delivery=result), (None, None))
            self.assertEqual(core.native_scope_acceptance(root, change, proposal, delivery=newer), (metadata, second))

    def test_legacy_native_scope_requires_evidence_for_contextual_inference(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            policy = core.default_policy("existing", [])
            policy["source_paths"] = ["runtime"]
            directory = root / "openspec/changes/archive/2026-11-26-scope-probe"
            core.git(root, "init")
            core.transact(root, {".ai/policy.json": core.dump(policy), "editorial/README.md": "# Notes\n"})
            core.git(root, "add", "-A")
            core.git(root, "-c", "user.name=Scope Fixture", "-c", "user.email=fixture@example.invalid",
                     "commit", "-m", "Record the original policy and contextual path")
            historical = core.native_scope_revision(root)
            proposal = b"The label `editorial` appears in context.\n"
            claim = {"change": "scope-probe", "run_id": "20261126T000001-00000001", "fingerprint": "a" * 64}
            fallback = {"scope": ["runtime"], "scope_source": "repository", "scope_exclusions": []}
            for raw in (b"Pure default.\n", b"Scope: `runtime`\n"):
                self.assertEqual(core.legacy_native_scope(root, directory, raw, historical, claim)["scope"], ["runtime"])
            self.assertIsNone(core.legacy_native_scope(root, directory, proposal, historical, claim))
            self.assertEqual(core.runtime_scope_identity(core.legacy_native_scope(
                root, directory, proposal, historical, {**claim, "scope": fallback})), fallback)
            recorded = {"scope": ["editorial"], "scope_source": "proposal", "scope_exclusions": []}
            inferred = {**claim, "scope": recorded}
            self.assertIsNone(core.legacy_native_scope(root, directory, proposal, historical, inferred))
            core.atomic(directory / "verification.json", core.dump({
                **claim, "phase": "delivery", "status": "PASS", "source_ref": historical}))
            core.git(root, "add", "-A")
            core.git(root, "-c", "user.name=Scope Fixture", "-c", "user.email=fixture@example.invalid",
                     "commit", "-m", "Publish the historical delivery result")
            publication = core.native_scope_revision(root)
            self.assertEqual(core.runtime_scope_identity(core.legacy_native_scope(
                root, directory, proposal, publication, inferred)), recorded)

    def test_legacy_runtime_receipt_requires_matching_archive_evidence_and_bytes(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            policy = core.default_policy("existing", [])
            policy["source_paths"] = ["config"]
            core.git(root, "init")

            def commit(message):
                core.git(root, "add", "-A")
                core.git(root, "-c", "user.name=Scope Fixture", "-c", "user.email=fixture@example.invalid",
                         "commit", "-m", message)
                return core.native_scope_revision(root)

            core.atomic(root / ".ai/policy.json", core.dump(policy))
            source = commit("Record the historical scope policy")
            ledger = {}
            cases = ("missing", "recorded", "other-owner", "no-inputs", "other-phase", "current-format")
            for name in cases:
                archive = root / f"openspec/changes/archive/2026-11-26-{name}"
                relative = f"config/{name}.md"
                entry = {"change": name, "sha256": "b" * 64, "previous": None}
                ledger[relative] = {**entry, "change": "unrelated"} if name == "other-owner" else entry
                report = {"schema_version": 1, "change": name, "phase": "delivery", "status": "PASS",
                          "run_id": "20261126T000000-00000001", "fingerprint": "a" * 64,
                          "source_ref": source, "consumer_runtime_inputs": {relative: entry}}
                if name == "no-inputs":
                    report.pop("consumer_runtime_inputs")
                if name == "other-phase":
                    report["phase"] = "ready"
                if name == "current-format":
                    report["native_scope_version"] = core.NATIVE_SCOPE_VERSION
                core.atomic(archive / "proposal.md", "# Fixture\n\nKind: maintenance\nScope: `config`\n")
                core.atomic(archive / "verification.json", core.dump(report))
                if name == "recorded":
                    record = {"schema_version": 1, "change": name, "inputs": {relative: entry}}
                    core.atomic(archive / core.CONSUMER_RUNTIME_RECEIPT, core.dump(core.sealed_governance(record)))
            core.atomic(root / ".ai/established.json", core.dump({"consumer_inputs": ledger}))
            published = commit("Publish the isolated archives and original ledger")

            for name in cases:
                with self.subTest(change=name):
                    archive = root / f"openspec/changes/archive/2026-11-26-{name}"
                    self.assertEqual(core.legacy_runtime_receipt_unverified(root, archive, name, published),
                                     name == "missing")
            missing = root / "openspec/changes/archive/2026-11-26-missing"
            # Current copies of the ledger, report, or receipt cannot replace publication evidence.
            (root / ".ai/established.json").unlink()
            (missing / "verification.json").unlink()
            core.atomic(missing / core.CONSUMER_RUNTIME_RECEIPT, "{}\n")
            findings = core.change_findings(root, policy, "missing", "structure", refs=(None, None, False),
                                            diff=([], []))
            finding, = findings
            self.assertEqual((finding["status"], finding["code"]), ("PENDING", "native-scope-origin"))
            self.assertIn("Archived Change missing has a missing or mismatched consumer-runtime.json", finding["message"])
            self.assertIn("openspec/changes/archive/2026-11-26-missing/consumer-runtime.json", finding["message"])
            self.assertIn("explicit Scope", finding["message"])

            receipt = (root / "openspec/changes/archive/2026-11-26-recorded" / core.CONSUMER_RUNTIME_RECEIPT)
            original = receipt.read_bytes()
            receipt.unlink()
            self.assertTrue(core.legacy_runtime_receipt_unverified(root, receipt.parent, "recorded", published))
            for data in (b"", original[:len(original) // 2], original + b"\n"):
                with self.subTest(receipt=data):
                    receipt.write_bytes(data)
                    self.assertTrue(core.legacy_runtime_receipt_unverified(root, receipt.parent, "recorded", published))
                    self.assertEqual(receipt.read_bytes(), data)
            core.git(root, "restore", "--", receipt.relative_to(root).as_posix())
            self.assertEqual(receipt.read_bytes(), original)
            self.assertFalse(core.legacy_runtime_receipt_unverified(root, receipt.parent, "recorded", published))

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
