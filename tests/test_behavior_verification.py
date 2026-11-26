"""Real old-version characterization, preserved regression and intended targets."""
from agent_repo_kit import core as kit
from test_workflows import RepositoryCase


class BehaviorVerificationTests(RepositoryCase):
    def prepare(self, mode="existing"):
        if mode == "new":
            p = self.initialize()
        self.write("app.py", "def double(x):\n    if x is None: raise ValueError('missing')\n    return x * 2\n")
        if mode == "existing":
            p = self.initialize("existing")
        self.write("tests/preserve.py", "from app import double\nassert double(-2) == -4\ntry:\n    double(None)\nexcept ValueError as error:\n    assert str(error) == 'missing'\nelse:\n    raise AssertionError('missing error')\n")
        self.write("tests/target.py", "from app import double\nassert double(3) == 6\n")
        self.configure(p, [{"name": "regression", "argv": ["{python}", "-c", "exec(open('tests/preserve.py').read())"]},
                           {"name": "target", "argv": ["{python}", "-c", "exec(open('tests/target.py').read())"]}])
        self.change(p, change="refactor", scope=["app.py", "tests"])
        self.write("openspec/changes/refactor/behavior-plan.json", kit.dump({"cases": [
            {"id": "DT-01", "effect": "preserve", "source": "app.py:L1-L3", "expected": "Negative values double; None raises ValueError missing", "checks": ["regression"], "fixtures": ["tests/preserve.py"]},
            {"id": "DT-02", "effect": "target", "source": "proposal: arithmetic refactor", "expected": "Three returns six", "checks": ["target"]}]}))
        kit.baseline_inventory(self.root, p)
        self.write("docs/baseline/modules/app.md", "# App\n## Purpose\nDouble values.\n## Flow\nReject None, return multiplication.\n## State and failure\nStateless; missing raises ValueError.\n## Evidence\napp.py:L1-L3\n## Gaps\nNo concurrency claim.\n")
        kit.baseline_review(self.root, p, "docs/baseline/modules/app.md", ["app.py"], "fixture")
        return p

    def strip_explicit_origin(self, change):
        directory = self.root / "openspec/changes" / change
        anchor_path = directory / "baseline-anchor.json"
        anchor = kit.read_json(anchor_path)
        record = kit.read_json(self.root / anchor["snapshot"])
        del record["comparison_ref"]
        snapshot = kit.dump(record)
        sha = kit.digest(snapshot.encode())
        anchor["snapshot"] = str((self.root / anchor["snapshot"]).parent.relative_to(self.root) / (sha + ".json"))
        anchor["snapshot_sha256"] = sha
        self.write(anchor["snapshot"], snapshot)
        anchor_path.write_text(kit.dump(anchor), encoding="utf-8")

    def test_real_prechange_then_refactor_and_mutation(self):
        p = self.prepare()
        ready = kit.verify(self.root, p, "ready", "refactor")
        self.assertEqual(ready["status"], "PASS", ready)
        self.assertEqual([x["name"] for x in ready["checks"]], ["regression"])
        anchor = self.root / "openspec/changes/refactor/baseline-anchor.json"
        original = anchor.read_bytes()
        self.write("app.py", "def double(x):\n    if x is None: raise ValueError('missing')\n    return x + x\n")
        stale = kit.verify(self.root, p, "delivery", "refactor")
        self.assertEqual(stale["status"], "PENDING", stale)
        self.assertIn("knowledge-stale", {item["code"] for item in stale["findings"]})
        snapshots = {path: path.read_bytes() for path in (self.root / "docs/baseline/raw").rglob("*") if path.is_file()}
        kit.baseline_inventory(self.root, p)
        self.write("docs/baseline/modules/app.md", "# App\n## Purpose\nDouble values.\n## Flow\nReject None, then add the value to itself.\n## State and failure\nStateless; missing raises ValueError.\n## Evidence\napp.py:L1-L3\n## Gaps\nNo concurrency claim.\n")
        kit.baseline_review(self.root, p, "docs/baseline/modules/app.md", ["app.py"], "fixture")
        self.assertTrue(all(path.read_bytes() == content for path, content in snapshots.items()))
        good = kit.verify(self.root, p, "delivery", "refactor")
        self.assertEqual(good["status"], "PASS", good)
        self.assertEqual(good["behavior"][0]["before"], {"regression": "PASS"})
        self.write("app.py", "def double(x):\n    if x is None: return 0\n    return abs(x) * 2\n")
        bad = kit.verify(self.root, p, "delivery", "refactor")
        self.assertEqual(bad["status"], "FAIL", bad)
        self.assertEqual(bad["checks"][0]["status"], "FAIL")
        self.assertEqual(bad["checks"][1]["status"], "PASS")
        self.assertEqual(anchor.read_bytes(), original)

    def test_baseline_cannot_be_established_after_source_mutation(self):
        p = self.prepare()
        self.write("app.py", "def double(x):\n    return 9\n")
        report = kit.verify(self.root, p, "ready", "refactor")
        self.assertIn("baseline-late", {x["code"] for x in report["findings"]})
        self.assertFalse((self.root / "openspec/changes/refactor/baseline-anchor.json").exists())

    def test_existing_without_git_compares_all_original_inputs(self):
        p = self.prepare()
        directory = self.root / "openspec/changes/refactor"
        metadata = kit.read_json(directory / "ark.json")
        metadata["scope"].append("inputs")
        self.write("openspec/changes/refactor/ark.json", kit.dump(metadata))
        self.write("tests/preserve.py",
                   "from pathlib import Path\nfrom app import double\n"
                   "override = Path('inputs/result.txt')\n"
                   "observed = int(override.read_text()) if override.exists() else double(3)\n"
                   "assert observed == 6\n")
        addition = self.write("inputs/result.txt", "6\n")
        kit.baseline_inventory(self.root, p)
        late = kit.verify(self.root, p, "ready", "refactor")
        self.assertEqual(late["status"], "PENDING", late)
        self.assertTrue(any(item["code"] == "baseline-late" and "inputs/result.txt" in item["message"]
                            for item in late["findings"]), late)
        self.assertEqual(late["checks"][0]["status"], "NOT_RUN")
        self.assertFalse((directory / "baseline-anchor.json").exists())
        addition.unlink()
        kit.baseline_inventory(self.root, p)
        ledger = self.root / ".ai/established.json"
        original_ledger = ledger.read_bytes()
        ledger.unlink()
        missing = kit.verify(self.root, p, "ready", "refactor")
        self.assertEqual(missing["status"], "PENDING", missing)
        self.assertFalse((directory / "baseline-anchor.json").exists())
        ledger.write_bytes(original_ledger)
        ready = kit.verify(self.root, p, "ready", "refactor")
        self.assertEqual(ready["status"], "PASS", ready)
        anchor = (directory / "baseline-anchor.json").read_bytes()
        delivery = kit.verify(self.root, p, "delivery", "refactor")
        self.assertEqual(delivery["status"], "PASS", delivery)
        self.assertEqual((directory / "baseline-anchor.json").read_bytes(), anchor)

    def test_delivered_deletion_is_preserved_for_the_next_change_without_git(self):
        config = self.write("inputs/config.json", '{"factor": 2}\n')
        self.write("elsewhere/unrelated.json", '{"keep": true}\n')
        p = self.prepare()
        first = self.root / "openspec/changes/refactor"
        (first / "ark.json").unlink()
        self.write("openspec/changes/refactor/proposal.md",
                   "# Retire config\nKind: maintenance\nPreserves: doubled output\n"
                   "Scope: `app.py`, `inputs/config.json` and `tests/`.\n")
        scope = kit.change_at(self.root, p, "refactor")[1]["scope"]
        self.assertIn("inputs/config.json", scope)
        self.write("docs/baseline/modules/config.md",
                   "# Config\n## Purpose\nOld factor.\n## Flow\nRead once.\n## State and failure\nStatic.\n## Evidence\ninputs/config.json:L1\n## Gaps\nNone known.\n")
        kit.baseline_review(self.root, p, "docs/baseline/modules/config.md", ["inputs/config.json"], "fixture")
        ledger_path = self.root / ".ai/established.json"
        before = kit.read_json(ledger_path)["files"]
        ready = kit.verify(self.root, p, "ready", "refactor")
        self.assertEqual(ready["status"], "PASS", ready)

        config.unlink()
        self.write("docs/retire-factor.md", "# Decision\nThe shipped default now owns the same factor.\n")
        kit.knowledge_transition(self.root, p, "docs/baseline/modules/config.md", "fixture",
                                 "docs/retire-factor.md", obsolete=True)
        kit.baseline_inventory(self.root, p)
        delivery = kit.verify(self.root, p, "delivery", "refactor")
        self.assertEqual(delivery["status"], "PASS", delivery)
        self.assertEqual(kit.change_at(self.root, p, "refactor")[1]["scope"], scope)
        archived = self.root / "openspec/changes/archive/2026-11-26-refactor"
        archived.parent.mkdir(exist_ok=True)
        first.rename(archived)
        archived_delivery = kit.verify(self.root, p, "delivery", "refactor")
        self.assertEqual(archived_delivery["status"], "PASS", archived_delivery)
        ledger = kit.read_json(ledger_path)["files"]
        self.assertEqual(ledger["elsewhere/unrelated.json"], before["elsewhere/unrelated.json"])
        self.assertIsNone(ledger["inputs/config.json"]["sha256"])
        self.assertEqual(ledger["inputs/config.json"]["previous"]["sha256"], before["inputs/config.json"]["sha256"])

        self.change(p, change="next", scope=scope)
        plan = (archived / "behavior-plan.json").read_text()
        self.write("openspec/changes/next/behavior-plan.json", plan)
        config = self.write("inputs/config.json", '{"factor": 2}\n')
        late = kit.verify(self.root, p, "ready", "next")
        self.assertIn("baseline-late", {item["code"] for item in late["findings"]}, late)
        self.assertFalse((self.root / "openspec/changes/next/baseline-anchor.json").exists())
        config.unlink()
        next_ready = kit.verify(self.root, p, "ready", "next")
        self.assertEqual(next_ready["status"], "PASS", next_ready)

    def test_proposal_parent_with_implementation_cannot_establish_original(self):
        self.git_start()
        p = self.prepare()
        self.run_git("add", "--all")
        self.run_git("reset", "--", "openspec/changes/refactor")
        self.run_git("commit", "-m", "Independent original")
        original = self.run_git("rev-parse", "HEAD")
        self.write("app.py", "def double(x):\n    if x is None: raise ValueError('missing')\n    return x + x\n")
        kit.baseline_inventory(self.root, p)
        self.review_app(p, "Return x + x.")
        self.run_git("add", "app.py", "docs/baseline")
        self.run_git("commit", "-m", "Implement before committing the proposal")
        implemented = self.run_git("rev-parse", "HEAD")
        self.commit()
        ready = kit.verify(self.root, p, "ready", "refactor")
        self.assertEqual(ready["status"], "PENDING", ready)
        self.assertFalse((self.root / "openspec/changes/refactor/baseline-anchor.json").exists())

        # Recreate an existing ledger-era snapshot with the valid checks of a late ready
        # run but without explicit Git provenance, as emitted before this repair.
        self.assertEqual(kit.verify(self.root, p, "ready", "refactor", implemented)["status"], "PASS")
        self.strip_explicit_origin("refactor")
        for base in (None, original):
            with self.subTest(base=base):
                delivery = kit.verify(self.root, p, "delivery", "refactor", base)
                self.assertIn("baseline-anchor", {item["code"] for item in delivery["findings"]}, delivery)
                self.assertNotEqual(delivery["status"], "PASS", delivery)
        check = kit.local_check(self.root, p, original)
        self.assertIn("baseline-anchor", {item["code"] for row in check["changes"] for item in row["findings"]}, check)
        self.assertNotEqual(check["status"], "PASS", check)

    def test_default_and_explicit_delivery_enforce_the_same_actual_scope(self):
        self.git_start()
        p = self.prepare("new")
        self.write("pool/config.json", '{"size": 2}\n')
        original = self.commit()
        self.assertEqual(kit.verify(self.root, p, "ready", "refactor", original)["status"], "PASS")
        self.write("app.py", "def double(x):\n    if x is None: raise ValueError('missing')\n    return x + x\n")
        kit.baseline_inventory(self.root, p)
        self.review_app(p, "Return x + x.")
        self.commit()
        self.assertEqual(kit.verify(self.root, p, "delivery", "refactor")["status"], "PASS")
        self.write("pool/config.json", '{"size": 3}\n')
        for committed in (False, True):
            if committed:
                self.commit()
            for base in (None, original):
                with self.subTest(committed=committed, base=base):
                    delivery = kit.verify(self.root, p, "delivery", "refactor", base)
                    self.assertEqual(delivery["status"], "FAIL", delivery)
                    self.assertTrue(any(item["code"] == "scope" and "pool/config.json" in item["message"]
                                        for item in delivery["findings"]), delivery)

        self.write("pool/config.json", '{"size": 2}\n')
        self.commit()
        self.run_git("mv", "pool/config.json", "tests/pool.json")
        for base in (None, original):
            with self.subTest(renamed_into_scope=True, base=base):
                delivery = kit.verify(self.root, p, "delivery", "refactor", base)
                self.assertEqual(delivery["status"], "FAIL", delivery)
                self.assertTrue(any(item["code"] == "scope" and "pool/config.json" in item["message"]
                                    for item in delivery["findings"]), delivery)

    def test_committed_candidate_cannot_anchor_original_comparison_base(self):
        # REQ-CHANGE-OBLIGATIONS-001
        self.git_start()
        p = self.prepare("new")
        original = self.commit()
        self.write("app.py", "def double(x):\n    if x is None: raise ValueError('missing')\n    return x + x\n")
        kit.baseline_inventory(self.root, p)
        self.review_app(p, "Return x + x.")
        self.commit()
        report = kit.verify(self.root, p, "ready", "refactor", original)
        self.assertEqual(report["status"], "PENDING", report)
        self.assertIn("baseline-late", {item["code"] for item in report["findings"]})
        self.assertFalse((self.root / "openspec/changes/refactor/baseline-anchor.json").exists())
        recorded_candidate = kit.digest((self.root / "app.py").read_bytes())
        self.write(".ai/established.json", kit.dump({"files": {"app.py": {"sha256": recorded_candidate}}}))
        report = kit.verify(self.root, p, "ready", "refactor", original)
        self.assertIn("baseline-late", {item["code"] for item in report["findings"]})
        self.assertFalse((self.root / "openspec/changes/refactor/baseline-anchor.json").exists())

    def test_ready_rejects_new_scoped_input_even_when_regression_would_pass(self):
        self.git_start()
        p = self.prepare("new")
        self.write("inputs/README.md", "Regression input directory.\n")
        plan_dir = self.root / "openspec/changes/refactor"
        metadata = kit.read_json(plan_dir / "ark.json")
        metadata["scope"].append("inputs")
        self.write("openspec/changes/refactor/ark.json", kit.dump(metadata))
        self.write("tests/preserve.py",
                   "from pathlib import Path\nfrom app import double\n"
                   "assert int(Path('inputs/result.txt').read_text()) == double(3)\n")
        original = self.commit()
        self.write("inputs/result.txt", "6\n")
        for committed in (False, True):
            if committed:
                self.commit()
            with self.subTest(committed=committed):
                report = kit.verify(self.root, p, "ready", "refactor", original)
                self.assertEqual(report["status"], "PENDING", report)
                self.assertIn("baseline-late", {item["code"] for item in report["findings"]})
                self.assertEqual(report["checks"][0]["status"], "NOT_RUN")
                self.assertFalse((plan_dir / "baseline-anchor.json").exists())

    def test_default_ready_cannot_turn_a_committed_candidate_into_an_original(self):
        self.git_start()
        p = self.prepare("new")
        original = self.commit()
        self.write("app.py", "def double(x):\n    if x is None: raise ValueError('missing')\n    return x + x\n")
        kit.baseline_inventory(self.root, p)
        self.review_app(p, "Return x + x.")
        self.commit()
        ready = kit.verify(self.root, p, "ready", "refactor")
        self.assertEqual(ready["status"], "PENDING", ready)
        self.assertIn("baseline-late", {item["code"] for item in ready["findings"]})
        self.assertFalse((self.root / "openspec/changes/refactor/baseline-anchor.json").exists())
        for base in (None, original):
            delivery = kit.verify(self.root, p, "delivery", "refactor", base)
            self.assertIn("baseline-anchor", {item["code"] for item in delivery["findings"]}, delivery)
        check = kit.local_check(self.root, p, original)
        self.assertIn("baseline-anchor", {item["code"] for change in check["changes"] for item in change["findings"]}, check)

    def test_older_explicit_comparison_does_not_trust_an_unproven_later_anchor(self):
        self.git_start()
        p = self.prepare("new")
        original = self.commit()
        self.write("app.py", "def double(x):\n    if x is None: raise ValueError('missing')\n    return x + x\n")
        kit.baseline_inventory(self.root, p)
        self.review_app(p, "Return x + x.")
        candidate = self.commit()
        # Model an anchor made by the old default-ready implementation on the candidate.
        self.assertEqual(kit.verify(self.root, p, "ready", "refactor", candidate)["status"], "PASS")
        self.strip_explicit_origin("refactor")
        for base in (None, original):
            delivery = kit.verify(self.root, p, "delivery", "refactor", base)
            self.assertIn("baseline-anchor", {item["code"] for item in delivery["findings"]}, delivery)
        check = kit.local_check(self.root, p, original)
        self.assertEqual(check["status"], "PENDING", check)

    def test_explicit_git_original_survives_outdated_initial_inventory(self):
        self.git_start()
        p = self.prepare()
        self.commit()
        self.write("app.py", "# Accepted change since initialization\n" + (self.root / "app.py").read_text())
        kit.baseline_inventory(self.root, p)
        self.review_app(p)
        original = self.commit()
        ready = kit.verify(self.root, p, "ready", "refactor", original)
        self.assertEqual(ready["status"], "PASS", ready)
        app = self.root / "app.py"
        self.write("app.py", app.read_text().replace("x * 2", "x + x"))
        kit.baseline_inventory(self.root, p)
        self.review_app(p, "Return x + x.")
        for committed in (False, True):
            if committed:
                self.commit()
            for base in (None, original):
                with self.subTest(committed=committed, base=base):
                    report = kit.verify(self.root, p, "delivery", "refactor", base)
                    self.assertEqual(report["status"], "PASS", report)

    def test_target_only_first_commit_is_candidate_then_retained_in_next_change(self):
        self.git_start()
        p = self.initialize()
        self.configure(p, [{"name": "unit", "argv": ["{python}", "-c", "from app import value; assert value == 2"]}])
        original = self.commit()
        self.change(p, change="first", scope=["."])
        self.write("openspec/changes/first/behavior-plan.json", kit.dump({"cases": [
            {"id": "FIRST", "effect": "target", "source": "proposal", "expected": "Value is two", "checks": ["unit"]}]}))
        ready = kit.verify(self.root, p, "ready", "first")
        self.assertEqual(ready["status"], "PASS", ready)
        self.assertEqual(ready["behavior"][0]["current"], {"unit": "NOT_RUN"})
        self.assertFalse((self.root / "openspec/changes/first/baseline-anchor.json").exists())
        self.write("app.py", "value = 2\n")
        self.commit()
        for base in (None, original, None):
            with self.subTest(base=base):
                report = kit.verify(self.root, p, "delivery", "first", base)
                self.assertEqual(report["status"], "PASS", report)
                self.assertEqual(report["behavior"][0]["current"], {"unit": "PASS"})
        self.change(p, change="next", scope=["app.py"])
        delivery = kit.verify(self.root, p, "delivery", "next")
        self.assertIn("behavior-plan", {item["code"] for item in delivery["findings"]}, delivery)

    def test_target_ready_origin_survives_first_commit_before_proposal_commit(self):
        self.git_start()
        p = self.initialize()
        self.configure(p, [{"name": "unit", "argv": ["{python}", "-c", "from app import value; assert value == 2"]}])
        self.change(p, change="first", scope=["app.py"])
        self.write("openspec/changes/first/behavior-plan.json", kit.dump({"cases": [
            {"id": "FIRST", "effect": "target", "source": "proposal", "expected": "Value is two", "checks": ["unit"]}]}))
        ready = kit.verify(self.root, p, "ready", "first")
        self.assertEqual(ready["status"], "PASS", ready)
        self.assertIsNone(ready["source_ref"])
        self.write("app.py", "value = 2\n")
        self.run_git("add", "app.py")
        for committed in (False, True):
            if committed:
                self.run_git("commit", "-m", "First implementation before staging proposal")
            with self.subTest(committed=committed):
                report = kit.verify(self.root, p, "delivery", "first")
                self.assertEqual(report["status"], "PASS", report)
                self.assertEqual(report["behavior"][0]["current"], {"unit": "PASS"})

    def test_native_target_scope_is_stable_before_and_after_first_implementation(self):
        self.git_start()
        p = self.initialize()
        self.configure(p, [{"name": "unit", "argv": ["{python}", "-c", "from app import value; assert value == 2"]}])
        self.write("README.md", "# Setup\n")
        original = self.commit()
        directory = "openspec/changes/first/"
        self.write(directory + "proposal.md",
                   "# New value\nKind: maintenance\nPreserves: repository setup\n"
                   "## In scope\nAdd `app.py` and update `README.md`.\n"
                   "## Out of scope\nKeep `pool/config.json` unchanged.\n")
        self.write(directory + "tasks.md", "- [x] Verify the first implementation.\n")
        self.write(directory + "behavior-plan.json", kit.dump({"cases": [
            {"id": "FIRST", "effect": "target", "source": "proposal", "expected": "Value is two", "checks": ["unit"]}]}))
        scope = ["README.md", "app.py"]
        self.assertEqual(kit.change_at(self.root, p, "first")[1]["scope"], scope)
        for base in (None, original):
            ready = kit.verify(self.root, p, "ready", "first", base)
            self.assertEqual(ready["status"], "PASS", ready)
            self.assertEqual(ready["target_origin"]["scope"], scope)
            self.assertEqual(ready["target_origin"]["ref"], original)
            self.assertEqual(ready["behavior"][0]["current"], {"unit": "NOT_RUN"})
        self.write("app.py", "value = 2\n")
        self.write("README.md", "# Run app.py\n")
        for committed in (False, True):
            if committed:
                self.run_git("add", "app.py", "README.md")
                self.run_git("commit", "-m", "Add first implementation before the proposal is tracked")
            with self.subTest(committed=committed):
                self.assertEqual(kit.change_at(self.root, p, "first")[1]["scope"], scope)
                for base in (None, original):
                    report = kit.verify(self.root, p, "delivery", "first", base)
                    self.assertEqual(report["status"], "PASS", report)
                    self.assertEqual(report["behavior"][0]["current"], {"unit": "PASS"})
                check = kit.local_check(self.root, p, original)
                self.assertEqual(check["status"], "PASS", check)
                self.assertEqual(check["executed_check_count"], 1)

    def test_implicit_legacy_anchor_for_real_git_original_survives_archive(self):
        self.git_start()
        p = self.prepare("new")
        original = self.commit()
        self.assertEqual(kit.verify(self.root, p, "ready", "refactor")["status"], "PASS")
        anchor_path = self.root / "openspec/changes/refactor/baseline-anchor.json"
        anchor_bytes = anchor_path.read_bytes()
        anchor = kit.read_json(anchor_path)
        self.assertNotIn("comparison_ref", kit.read_json(self.root / anchor["snapshot"]))
        self.write("app.py", "def double(x):\n    if x is None: raise ValueError('missing')\n    return x + x\n")
        kit.baseline_inventory(self.root, p)
        self.review_app(p, "Return x + x.")
        self.commit()
        self.assertEqual(kit.verify(self.root, p, "delivery", "refactor")["status"], "PASS")
        archived = kit.close_change(self.root, p, "refactor")
        self.commit()
        for base in (None, original):
            with self.subTest(base=base):
                report = kit.verify(self.root, p, "delivery", "refactor", base)
                self.assertEqual(report["status"], "PASS", report)
        self.assertEqual((self.root / archived["path"] / "baseline-anchor.json").read_bytes(), anchor_bytes)

    def test_legacy_anchor_remains_usable_with_a_narrower_effective_scope(self):
        self.git_start()
        p = self.prepare("new")
        directory = self.root / "openspec/changes/refactor"
        (directory / "ark.json").unlink()
        proposal = "# Refactor\nKind: maintenance\nPreserves: doubling\nScope: `app.py`, `settings/`, `tests/`.\n"
        self.write("openspec/changes/refactor/proposal.md", proposal)
        self.write("settings/retained.json", '{"flag": true}\n')
        kit.baseline_inventory(self.root, p)
        self.write("docs/baseline/modules/settings.md",
                   "# Settings\n## Purpose\nRecord the flag.\n## Flow\nRead the object.\n"
                   "## State and failure\nStatic.\n## Evidence\nsettings/retained.json:L1\n## Gaps\nNone.\n")
        kit.baseline_review(self.root, p, "docs/baseline/modules/settings.md", ["settings/retained.json"], "fixture")
        original = self.commit()
        self.assertEqual(kit.verify(self.root, p, "ready", "refactor", original)["status"], "PASS")
        anchor_path = directory / "baseline-anchor.json"
        anchor_bytes = anchor_path.read_bytes()
        anchor = kit.read_json(anchor_path)
        self.assertNotIn("scope_exclusions", anchor)
        snapshot = self.root / anchor["snapshot"]
        old_snapshot = snapshot.read_bytes()
        self.assertIn("settings/retained.json", kit.read_json(snapshot)["source_files"])
        self.write("openspec/changes/refactor/proposal.md", proposal + "## Out of scope\n- `settings/retained.json`\n")
        app = self.root / "app.py"
        self.write("app.py", app.read_text().replace("x * 2", "x + x"))
        kit.baseline_inventory(self.root, p)
        self.review_app(p, "Return x + x.")
        for base in (None, original):
            with self.subTest(base=base):
                result = kit.verify(self.root, p, "delivery", "refactor", base)
                self.assertEqual(result["status"], "PASS", result)
        self.assertEqual(anchor_path.read_bytes(), anchor_bytes)
        self.assertEqual(snapshot.read_bytes(), old_snapshot)

    def test_committed_prior_delivery_corroborates_next_implicit_origin(self):
        self.git_start()
        p = self.prepare("new")
        first_plan = (self.root / "openspec/changes/refactor/behavior-plan.json").read_text()
        earlier = self.commit()
        self.assertEqual(kit.verify(self.root, p, "ready", "refactor")["status"], "PASS")
        app = self.root / "app.py"
        self.write("app.py", app.read_text().replace("x * 2", "x + x"))
        kit.baseline_inventory(self.root, p)
        self.review_app(p, "Return x + x.")
        self.assertEqual(kit.verify(self.root, p, "delivery", "refactor")["status"], "PASS")
        kit.close_change(self.root, p, "refactor")
        previous = self.commit()
        self.change(p, change="second", scope=["app.py", "tests"])
        self.write("openspec/changes/second/behavior-plan.json", first_plan)
        self.commit()
        ready = kit.verify(self.root, p, "ready", "second")
        self.assertEqual(ready["status"], "PASS", ready)
        anchor = kit.read_json(self.root / "openspec/changes/second/baseline-anchor.json")
        self.assertEqual(anchor["source_ref"], previous)
        self.assertNotIn("comparison_ref", kit.read_json(self.root / anchor["snapshot"]))
        self.write("app.py", app.read_text().replace("x + x", "2 * x"))
        kit.baseline_inventory(self.root, p)
        self.review_app(p, "Return 2 * x.")
        self.commit()
        for base in (None, previous, earlier):
            with self.subTest(base=base):
                report = kit.verify(self.root, p, "delivery", "second", base)
                self.assertEqual(report["status"], "PASS", report)

    def test_matching_initial_bytes_cannot_displace_a_later_accepted_original(self):
        self.git_start()
        p = self.prepare("new")
        plan = (self.root / "openspec/changes/refactor/behavior-plan.json").read_text()
        initial_bytes = (self.root / "app.py").read_text()
        old_snapshot_path = "docs/baseline/raw/earlier-record.json"
        self.write(old_snapshot_path, "{}\n")
        earlier = self.commit()
        self.assertEqual(kit.verify(self.root, p, "ready", "refactor")["status"], "PASS")
        first_anchor = kit.read_json(self.root / "openspec/changes/refactor/baseline-anchor.json")
        self.write("app.py", initial_bytes.replace("x * 2", "x + x"))
        kit.baseline_inventory(self.root, p)
        self.review_app(p, "Return x + x.")
        self.assertEqual(kit.verify(self.root, p, "delivery", "refactor")["status"], "PASS")
        kit.close_change(self.root, p, "refactor")
        accepted = self.commit()

        self.change(p, change="second", scope=["app.py", "tests"])
        self.write("openspec/changes/second/behavior-plan.json", plan)
        self.write("app.py", initial_bytes)
        kit.baseline_inventory(self.root, p)
        self.review_app(p)
        anchor_path = self.root / "openspec/changes/second/baseline-anchor.json"
        for committed in (False, True):
            if committed:
                self.run_git("add", "app.py", "docs/baseline")
                self.run_git("commit", "-m", "Restore initial bytes after the accepted change")
                self.commit()
            for base in (None, earlier, accepted):
                with self.subTest(committed=committed, base=base):
                    blocked = kit.verify(self.root, p, "ready", "second", base)
                    self.assertEqual(blocked["status"], "PENDING", blocked)
                    self.assertTrue({"baseline-origin", "baseline-late"} &
                                    {item["code"] for item in blocked["findings"]})
                    self.assertEqual(blocked["checks"][0]["status"], "NOT_RUN")
                    self.assertFalse(anchor_path.exists())

        # Reuse a legacy snapshot of the identical first plan at the initial commit
        # to represent the original that the older ready implementation misattributed.
        self.write("openspec/changes/second/baseline-anchor.json", kit.dump(first_anchor))
        legacy = anchor_path.read_bytes()
        for base in (None, accepted, earlier):
            with self.subTest(legacy=True, base=base):
                blocked = kit.verify(self.root, p, "delivery", "second", base)
                self.assertEqual(blocked["status"], "PENDING", blocked)
                self.assertIn("baseline-anchor", {item["code"] for item in blocked["findings"]})
        self.assertEqual(anchor_path.read_bytes(), legacy)

        # An old path in Git cannot date newly written snapshot bytes.
        replaced = kit.read_json(anchor_path)
        self.write(old_snapshot_path, (self.root / replaced["snapshot"]).read_text())
        replaced["snapshot"] = old_snapshot_path
        anchor_path.write_text(kit.dump(replaced), encoding="utf-8")
        unverifiable = kit.verify(self.root, p, "delivery", "second", earlier)
        self.assertEqual(unverifiable["status"], "PENDING", unverifiable)
        self.assertIn("baseline-anchor", {item["code"] for item in unverifiable["findings"]})
        self.run_git("restore", "--", old_snapshot_path)

        # In a clean fixture state, use the actual original and then deliver the
        # same revert as a legitimate candidate.
        anchor_path.unlink()
        self.run_git("restore", "--source", accepted, "--", "app.py", "docs/baseline")
        original = kit.verify(self.root, p, "ready", "second", accepted)
        self.assertEqual(original["status"], "PASS", original)
        correct = anchor_path.read_bytes()
        self.run_git("restore", "--source", "HEAD", "--", "app.py", "docs/baseline")
        for base in (None, accepted, earlier):
            with self.subTest(legacy=False, base=base):
                delivered = kit.verify(self.root, p, "delivery", "second", base)
                self.assertEqual(delivered["status"], "PASS", delivered)
        self.assertEqual(anchor_path.read_bytes(), correct)

    def test_original_checkout_bytes_remain_valid_after_candidate_commit(self):
        self.git_start()
        self.run_git("config", "core.autocrlf", "true")
        p = self.prepare("new")
        source = self.root / "app.py"
        earlier = self.commit()
        source.write_bytes(b"# Earlier accepted change\r\n" + source.read_bytes().replace(b"\n", b"\r\n"))
        kit.baseline_inventory(self.root, p)
        self.review_app(p)
        original = self.commit()
        self.assertEqual(kit.verify(self.root, p, "ready", "refactor", original)["status"], "PASS")
        source.write_bytes(source.read_bytes().replace(b"x * 2", b"x + x"))
        kit.baseline_inventory(self.root, p)
        self.review_app(p, "Return x + x.")
        self.commit()
        for base in (None, original, earlier):
            with self.subTest(base=base):
                report = kit.verify(self.root, p, "delivery", "refactor", base)
                self.assertEqual(report["status"], "PASS", report)

    def test_git_index_flags_cannot_hide_source_from_ready_baseline(self):
        self.git_start()
        p = self.prepare("new")
        original = self.commit()
        self.write("app.py", "def double(x):\n    if x is None: raise ValueError('missing')\n    return x + x\n")
        kit.baseline_inventory(self.root, p)
        self.review_app(p, "Return x + x.")
        for flag in ("assume-unchanged", "skip-worktree"):
            with self.subTest(flag=flag):
                self.run_git("update-index", f"--{flag}", "app.py")
                self.assertEqual(self.run_git("diff", "--name-only", original, "--", "app.py"), "")
                report = kit.verify(self.root, p, "ready", "refactor", original)
                self.assertIn("baseline-late", {item["code"] for item in report["findings"]})
                self.assertFalse((self.root / "openspec/changes/refactor/baseline-anchor.json").exists())
                self.run_git("update-index", f"--no-{flag}", "app.py")

    def test_original_git_clean_lf_retains_its_anchor_with_autocrlf(self):
        self.git_start()
        self.run_git("config", "core.autocrlf", "true")
        p = self.prepare("new")
        source = self.root / "app.py"
        source.write_bytes(source.read_bytes().replace(b"\r\n", b"\n"))
        kit.baseline_inventory(self.root, p)
        self.review_app(p)
        original = self.commit()
        self.assertEqual(kit.verify(self.root, p, "ready", "refactor", original)["status"], "PASS")
        source.write_bytes(source.read_bytes().replace(b"x * 2", b"x + x"))
        kit.baseline_inventory(self.root, p)
        self.review_app(p, "Return x + x.")
        self.commit()
        for _ in range(2):
            report = kit.verify(self.root, p, "delivery", "refactor", original)
            self.assertEqual(report["status"], "PASS", report)

    def test_anchor_must_match_known_original_source_bytes(self):
        p = self.prepare()
        self.assertEqual(kit.verify(self.root, p, "ready", "refactor")["status"], "PASS")
        original = kit.digest(b"different previously retained implementation")
        self.write(".ai/established.json", kit.dump({"files": {"app.py": {"sha256": original}}}))
        report = kit.verify(self.root, p, "delivery", "refactor")
        self.assertEqual(report["status"], "PENDING", report)
        self.assertIn("baseline-anchor", {item["code"] for item in report["findings"]})

    def test_target_is_not_verified_by_shared_ready_check(self):
        p = self.prepare()
        path = "openspec/changes/refactor/behavior-plan.json"
        plan = kit.read_json(self.root / path)
        plan["cases"][1]["checks"] = ["regression"]
        self.write(path, kit.dump(plan))
        ready = kit.verify(self.root, p, "ready", "refactor")
        self.assertEqual(ready["status"], "PASS", ready)
        self.assertEqual(ready["behavior"][0]["current"], {"regression": "PASS"})
        self.assertEqual(ready["behavior"][1]["current"], {"regression": "NOT_RUN"})

    def test_declared_critical_consumer_requires_a_real_case_mapping(self):
        p = self.prepare()
        path = "openspec/changes/refactor/behavior-plan.json"
        plan = kit.read_json(self.root / path)
        plan["consumers"] = {"primary client": ["DT-01"], "downstream subscriber": [], "observer": ["missing-case"]}
        self.write(path, kit.dump(plan))
        ready = kit.verify(self.root, p, "ready", "refactor")
        self.assertEqual(ready["status"], "PENDING", ready)
        findings = [item["message"] for item in ready["findings"] if item["code"] == "consumer-verification"]
        self.assertEqual(len(findings), 2, findings)
        self.assertTrue(any("downstream subscriber" in message for message in findings))
        self.assertTrue(any("observer" in message and "missing-case" in message for message in findings))
        plan["consumers"] = {"primary client": ["DT-01"], "downstream subscriber": ["DT-02"]}
        self.write(path, kit.dump(plan))
        self.assertEqual(kit.verify(self.root, p, "ready", "refactor")["status"], "PASS")
        delivery = kit.verify(self.root, p, "delivery", "refactor", selected=["regression"])
        self.assertEqual(delivery["status"], "PENDING", delivery)
        self.assertEqual(delivery["consumers"], plan["consumers"])
        self.assertEqual(delivery["behavior"][1]["current"], {"target": "NOT_RUN"})
        self.assertEqual(kit.verify(self.root, p, "delivery", "refactor")["status"], "PASS")

    def test_changed_regression_fixture_does_not_reuse_original_pass(self):
        p = self.prepare()
        self.assertEqual(kit.verify(self.root, p, "ready", "refactor")["status"], "PASS")
        self.write("tests/preserve.py", "assert True\n")
        report = kit.verify(self.root, p, "delivery", "refactor")
        self.assertEqual(report["status"], "PENDING", report)
        self.assertIn("baseline-anchor", {x["code"] for x in report["findings"]})

    def test_missing_external_prechange_condition_is_pending(self):
        p = self.prepare()
        p["checks"][0] = {"name": "regression", "type": "external"}
        self.configure(p, p["checks"])
        report = kit.verify(self.root, p, "ready", "refactor")
        self.assertEqual(report["status"], "PENDING")
        self.assertEqual(report["checks"][0]["status"], "NOT_RUN")

    def test_initially_new_repo_acquires_old_behavior_without_git_or_ci(self):
        p = self.prepare("new")
        first = kit.verify(self.root, p, "delivery", "refactor")
        self.assertEqual(first["status"], "PASS", first)
        self.change(p, change="next", scope=["app.py"])
        report = kit.verify(self.root, p, "delivery", "next")
        self.assertEqual(report["status"], "PENDING", report)
        self.assertIn("behavior-plan", {x["code"] for x in report["findings"]})
        self.assertEqual(p["mode"], "new")
        self.assertFalse((self.root / ".git").exists())

    def test_handwritten_anchor_is_not_execution_evidence(self):
        p = self.prepare()
        self.write("openspec/changes/refactor/baseline-anchor.json", kit.dump({"scope": ["app.py", "tests"], "ready_fingerprint": "PASS", "reviewed_files": {"app.py": {}}}))
        report = kit.verify(self.root, p, "delivery", "refactor")
        self.assertEqual(report["status"], "PENDING")
        self.assertIn("baseline-anchor", {x["code"] for x in report["findings"]})

    def test_json_replay_keeps_business_differences_and_requires_explicit_normalization(self):
        p = self.initialize()
        self.write("before.json", kit.dump({"output": {"time": 1, "balance": 12}}))
        self.write("after.json", kit.dump({"output": {"time": 2, "balance": 12}}))
        self.assertEqual(kit.replay_compare(self.root, "before.json", "after.json")["status"], "FAIL")
        with self.assertRaises(kit.KitError):
            kit.replay_compare(self.root, "before.json", "after.json", ["/output/time"])
        self.assertEqual(kit.replay_compare(self.root, "before.json", "after.json", ["/output/time"], "Clock is outside this contract")["status"], "PASS")
        self.write("after.json", kit.dump({"output": {"time": 2, "balance": 99}}))
        self.assertEqual(kit.replay_compare(self.root, "before.json", "after.json", ["/output/time"], "Clock is outside this contract")["status"], "FAIL")
        with self.assertRaises(kit.KitError):
            kit.replay_compare(self.root, "before.json", "after.json", ["/output"], "Cannot remove everything")

    def test_excluded_target_check_is_not_delivery_pass(self):
        p = self.prepare()
        p["checks"][1]["phases"] = ["ready"]
        self.configure(p, p["checks"])
        self.assertEqual(kit.verify(self.root, p, "ready", "refactor")["status"], "PASS")
        report = kit.verify(self.root, p, "delivery", "refactor")
        self.assertEqual(report["status"], "PENDING")
        self.assertEqual(next(item for item in report["checks"] if item["name"] == "target")["status"], "NOT_RUN")

    def test_git_lf_storage_and_crlf_checkout_keep_real_original_fingerprints(self):
        self.git_start()
        self.run_git("config", "core.autocrlf", "true")
        p = self.initialize()
        path = self.root / "app.py"
        path.write_bytes(b"value = 1\r\n")
        self.commit()
        metadata = {"scope": ["app.py"]}
        before = kit.established_behavior(self.root, p, metadata, "edit")
        self.assertEqual(before["app.py"], kit.digest(path.read_bytes()))
        path.write_bytes(b"value = 2\r\n")
        self.assertNotEqual(kit.established_behavior(self.root, p, metadata, "edit")["app.py"], kit.digest(path.read_bytes()))
