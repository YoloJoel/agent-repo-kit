"""REQ-PERFORMANCE-001 through the installed initializer and consumer CLI."""
import copy
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tools/fixtures/i2-performance"


class PerformanceVerificationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        workspace = Path(temporary.name).resolve()
        self.repo = workspace / "consumer"
        self.repo.mkdir()
        installed = workspace / "installed-skills"
        shutil.copytree(ROOT / "skills", installed)
        self.assertTrue((installed / "optimize-performance/SKILL.md").is_file())
        self.assertEqual(self.command([sys.executable, "-I", "-S", str(installed / "initialize-repo/scripts/initialize.py"),
                                      str(self.repo), "--mode", "new", "--agents", "codex", "--no-hooks", "--ci", "none"])["entry"], "installed-skill")
        shutil.rmtree(installed)
        self.assertEqual(self.ark("doctor")["capabilities"]["performance_protocol"], 1)
        self.git("init", "-b", "main")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "user.name", "Neutral Performance Fixture")
        for name in ("worker.py", "collect.py"):
            self.write("service/" + name, (FIXTURE / name).read_text())
        self.write("tests/check.py", "assert 2 + 2 == 4  # REQ-BATCH-002 smoke check\n")
        self.write("contracts/authority.md", "# Budget\nBUDGET-WORK: bounded complete jobs in the batch profile.\n")
        # Ordinary tests check governance and report interpretation, not host speed.
        # Evidence export retains the original wall-clock benchmark and report profile.
        profile = "bounded-fixture" if os.environ.get("ARK_I2_EVIDENCE_DIR") else "synthetic-governance-fixture"
        self.load = {"profile": profile, "domains": {"left": [2, 3, 4, 2, 3, 4] * 5, "right": [5, 6, 7, 5, 6, 7] * 5},
                     "warmup": 1, "window_seconds": 5, "repetitions": 4,
                     "expected": {str(value): sum(hashlib.sha256(f"{value}:{part}".encode()).digest()[0] for part in range(1400))
                                  for value in (2, 3, 4, 5, 6, 7, 17)}}
        self.json("fixtures/load.json", self.load)
        self.mode("original")
        self.agreement = {"schema_version": 1, "id": "batch-budget", "source": {"path": "contracts/authority.md", "clause": "BUDGET-WORK"},
                          "paths": ["service/worker.py", "config/shared.json"], "inputs": ["service/collect.py", "fixtures/load.json"], "check": "measure",
                          "conditions": {"workload": {"profile": self.load["profile"], "domains": ["left", "right"], "offered": 60},
                                         "environment": {"python": platform.python_version(), "os": sys.platform, "machine": platform.machine()},
                                         "resource_limits": {"pool_capacity": 1}, "warmup": 1, "window_seconds": 5, "repetitions": 4},
                          "metrics": {"batch-p99": {"unit": "ns", "boundary": "complete service batch", "denominator": "fixed offered batch",
                                                    "direction": "lower", "aggregate": "p99", "absolute": 60_000_000, "relative_max_regression_pct": -30},
                                      "completed-throughput": {"unit": "jobs/s", "boundary": "complete service batch", "denominator": "successful jobs per second",
                                                               "direction": "higher", "aggregate": "median", "relative_max_regression_pct": -20},
                                      "unsuccessful-jobs": {"unit": "jobs", "boundary": "complete service batch", "denominator": "fixed offered batch",
                                                            "direction": "lower", "aggregate": "max", "absolute": 0}},
                          "guards": {"behavior": ["complete-output", "isolated-state"], "resource": ["released", "exhausted-and-reentered"], "fault": ["neighbor-progress"]}}
        policy = self.read(".ai/policy.json")
        policy["checks"] = [{"name": "business", "argv": ["{python}", "tests/check.py"]},
                            {"name": "measure", "argv": ["{python}", "hack/ai/assets/performance_gate.py", "{python}", "service/collect.py"]}]
        policy["performance_contracts"] = {"batch-budget": "contracts/batch.json"}
        self.json(".ai/policy.json", policy)
        self.json("contracts/batch.json", self.agreement)
        self.write("README.md", "# Fixture\n")
        self.ark("baseline", "inventory", expected="PENDING")
        self.write("docs/baseline/modules/service.md", "# Service\n## Purpose\nProcess bounded batches.\n## Flow\nAcquire, work, release.\n## State and failure\nOne shared pool.\n## Evidence\nservice/worker.py:L1\nservice/collect.py:L1\nconfig/shared.json:L1\n## Gaps\nNone for this fixture.\n")
        self.ark("baseline", "review", "--document", "docs/baseline/modules/service.md", "--files", "service/worker.py", "service/collect.py", "config/shared.json", "--reviewer", "fixture")
        self.write("docs/transition.md", "# Comparative investigation\nRecord a scoped change and preserve the original evidence.\n")
        self.ark("baseline", "retire", "--document", "docs/baseline/modules/service.md", "--reviewer", "fixture", "--decision", "docs/transition.md")
        self.commit()
        self.original = self.git("rev-parse", "HEAD").strip()
        self.prefix = "openspec/changes/tune-service/"
        self.write(self.prefix + "proposal.md", "# Tune service\nKind: maintenance\nScope: `config/shared.json` and `service/collect.py`\nPreserves: successful batch outputs\n")
        self.write(self.prefix + "design.md", "# Plan\nOne owner per resource. Compare domain failures and release on exit before adopting.\n")
        self.write(self.prefix + "tasks.md", "- [x] Run same load and guards.\n")
        self.json(self.prefix + "behavior-plan.json", {"cases": [{"id": "BUSINESS", "effect": "preserve", "source": "config/shared.json",
                                                                   "expected": "smoke assertion runs", "checks": ["business"], "fixtures": ["tests/check.py"]}]})

    def command(self, args, expected="PASS"):
        run = subprocess.run(args, cwd=self.repo, capture_output=True, text=True, check=False)
        try:
            data = json.loads(run.stdout)
        except ValueError:
            self.fail(f"{args}\n{run.stdout}\n{run.stderr}")
        self.assertEqual(data["status"], expected, data)
        self.assertEqual(run.returncode, {"PASS": 0, "FAIL": 1, "PENDING": 2}[expected], (data, run.stderr))
        return data

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo, text=True)

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "Fixture freeze")

    def ark(self, *args, expected="PASS"):
        return self.command([sys.executable, "-I", "-S", str(self.repo / "hack/ai/ark.py"), *args], expected)

    def verify(self, phase, expected="PASS", *, explicit=True):
        base = ("--base", self.original) if explicit else ()
        return self.ark("verify", "--phase", phase, "--change", "tune-service", *base, expected=expected)

    def write(self, name, content):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def read(self, name):
        return json.loads((self.repo / name).read_text(encoding="utf-8"))

    def json(self, name, data):
        self.write(name, json.dumps(data, indent=2, sort_keys=True) + "\n")

    def mode(self, name):
        self.json("config/shared.json", {"capacity": 1, "mode": name})

    def observation(self, report, identity="batch-budget"):
        row = copy.deepcopy(next(row for row in report["performance"]["contracts"] if row["id"] == identity))
        if "collector" in row:
            collector = row["collector"]
            row["collector"] = {key: collector[key] for key in ("name", "exit_code", "started_at", "finished_at", "environment", "log_sha256")}
            row["collector"]["log"] = (self.repo / collector["log"]).read_text(encoding="utf-8")
        output = self.repo / ".ai/runtime/runs" / report["run_id"] / f"performance-{identity}.json"
        raw = output.read_text(encoding="utf-8") if output.is_file() else None
        return {"run_id": report["run_id"], "fingerprint": report.get("fingerprint"), "status": report["status"], "observation": row,
                "business": [{"name": row["name"], "status": row["status"]} for row in report["checks"]], "raw": raw}

    def test_pair_shared_configuration_positive_and_negative_controls(self):
        ready = self.verify("ready")
        baseline = ready["performance"]["contracts"][0]
        limits = {metric["name"]: metric for metric in baseline["metrics"]}
        self.assertEqual(limits["batch-p99"]["baseline_absolute"]["status"], "FAIL", baseline)
        receipt_path = self.prefix + "performance-baselines.json"
        legacy_receipt = self.read(receipt_path)
        legacy_receipt["batch-budget"].pop("explicit")
        self.json(receipt_path, legacy_receipt)
        self.commit()
        self.mode("candidate")
        direct = self.verify("delivery")
        implicit = self.verify("delivery", explicit=False)
        selected = self.ark("check", "--base", self.original)
        default_check = self.ark("check")
        self.assertEqual(next(row for row in default_check["changes"] if row.get("change") == "tune-service")["performance"]["status"], "PASS")
        ordinary = next(row for row in selected["changes"] if row.get("change") == "tune-service")
        for report in (direct, implicit, ordinary):
            verdict = report["performance"]["contracts"][0]
            self.assertEqual(verdict["status"], "PASS", report)
            self.assertEqual(next(row for row in verdict["metrics"] if row["name"] == "batch-p99")["relative"]["status"], "PASS")
        observed = {"original": self.observation(ready), "candidate": self.observation(direct), "ordinary": self.observation(ordinary)}
        for mode, expected, guard in [("slow", "FAIL", None), ("wrong-load", "PENDING", None), ("wrong-boundary", "PENDING", None),
                                      ("wrong-denominator", "PENDING", None), ("short", "PENDING", None),
                                      ("omit", "FAIL", "complete-output"), ("leak", "FAIL", "released"),
                                      ("contention-leak", "FAIL", "exhausted-and-reentered"), ("bleed", "FAIL", "isolated-state"), ("fault", "FAIL", "neighbor-progress")]:
            with self.subTest(mode=mode):
                self.mode(mode)
                report = self.verify("delivery", expected)
                result = report["performance"]["contracts"][0]
                self.assertEqual(result["status"], expected, result)
                self.assertEqual(report["checks"][0]["status"], "PASS", report)
                if guard:
                    self.assertEqual(next(row for row in result["guards"] if row["id"] == guard)["status"], "FAIL", result)
                observed[mode] = self.observation(report)
                if mode == "contention-leak":
                    raw = json.loads(observed[mode]["raw"])
                    self.assertTrue(all(trial["contention"] == {"exhausted": True, "reentered": False} for trial in raw["trials"]))
                    self.assertTrue(all(trial["completed"] == 60 for trial in raw["trials"]))
        if self.load["profile"] == "synthetic-governance-fixture":
            self.mode("over-window")
            result = self.verify("delivery", "PENDING")["performance"]["contracts"][0]
            self.assertEqual(result["status"], "PENDING", result)
            self.assertIn("sampling conditions differ", result["reason"])
            raw = self.read(result["raw"]["path"])
            self.assertEqual(raw["conditions"]["window_seconds"], "exceeded")

        self.mode("candidate")
        self.write("service/collect.py", (FIXTURE / "collect.py").read_text() + "\n# same-path collector edit\n")
        stale = self.verify("delivery", "PENDING")
        self.assertIn("fingerprint", stale["performance"]["contracts"][0]["baseline_gap"])
        observed["stale"] = self.observation(stale)
        self.git("restore", "service/collect.py", "config/shared.json", self.prefix)
        self.write("README.md", "# Independent copy edit\n")
        plain = self.ark("check")
        self.assertEqual(plain["executed_check_count"], 0, plain)
        self.assertFalse(any("performance" in row for row in plain["changes"]), plain)
        if out := os.environ.get("ARK_I2_EVIDENCE_DIR"):
            path = Path(out)
            path.mkdir(parents=True, exist_ok=True)
            snapshot = self.read(baseline["baseline"]["snapshot"])
            data = {"schema_version": 1, "scope": "author-owned neutral development fixture", "agreement": self.agreement,
                    "original_git_ref": self.original, "snapshot_sha256": baseline["baseline"]["sha256"],
                    "original_inputs": snapshot["signature"]["inputs"], "source_files": snapshot["source_files"],
                    "collector_definition": snapshot["signature"]["collector"], "load": self.load,
                    "runs": observed, "unrelated_document": {"status": plain["status"], "executed_check_count": plain["executed_check_count"]}}
            (path / "qualification.json").write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    def test_absolute_only_and_no_silent_replacement(self):
        absolute = copy.deepcopy(self.agreement)
        absolute["metrics"].pop("completed-throughput")
        absolute["metrics"]["batch-p99"].pop("relative_max_regression_pct")
        # The fixture's accepted starting state is established before the Change.
        self.json("contracts/batch.json", absolute)
        self.git("add", "contracts/batch.json")
        self.git("commit", "--amend", "--no-edit", "-q")
        self.original = self.git("rev-parse", "HEAD").strip()
        ready = self.verify("ready")
        self.assertNotIn("raw", ready["performance"]["contracts"][0])
        self.commit()
        self.mode("slow")
        breach = self.verify("delivery", "FAIL")
        contract = breach["performance"]["contracts"][0]
        latency = next(metric for metric in contract["metrics"] if metric["name"] == "batch-p99")
        self.assertEqual(latency["absolute"]["status"], "FAIL")
        self.assertTrue(all(guard["status"] == "PASS" for guard in contract["guards"]))
        self.ark("check", "--base", self.original, expected="FAIL")
        self.mode("candidate")
        self.verify("delivery")
        relaxed = copy.deepcopy(absolute)
        relaxed["metrics"]["batch-p99"]["absolute"] = 2_000_000_000
        target = self.prefix + "target-performance.json"
        self.json(target, relaxed)
        plan = self.read(self.prefix + "behavior-plan.json")
        plan["performance"] = [{"agreement": target, "replaces": "batch-budget", "decision": "docs/adr/0001-budget.md"}]
        self.json(self.prefix + "behavior-plan.json", plan)
        unapproved = self.verify("delivery", "PENDING")
        self.assertIn("performance-decision", [item["code"] for item in unapproved["findings"]])
        self.json("contracts/batch.json", relaxed)
        self.assertIn("performance-current-policy", [item["code"] for item in self.verify("delivery", "FAIL")["findings"]])
        self.git("restore", "contracts/batch.json")
        old_sha, target_sha = [hashlib.sha256((self.repo / path).read_bytes()).hexdigest()
                               for path in ("contracts/batch.json", target)]
        self.write("docs/adr/0001-budget.md", "# Decision\n\nStatus: Accepted\n\n## Context\nBatch budget.\n\n## Decision\n"
                   f"Performance-Transition: batch-budget {old_sha} {target_sha}\n\n"
                   "## Alternatives\nKeep current limit.\n\n## Consequences\nAllow more latency for this workload.\n")
        self.write(self.prefix + "specs/batch/spec.md", "## ADDED Requirements\n\n### Requirement: Bounded batch (REQ-BATCH-002)\n\n"
                   "Verification: automated\n\nThe service SHALL complete a bounded batch under the approved budget.\n\n"
                   "#### Scenario: Batch completes\n\n- GIVEN the supported load\n- WHEN the batch runs\n- THEN the complete result respects the limit\n")
        # Freeze the approved target against the genuine original; the previous behavior anchor is immutable.
        self.git("restore", "config/shared.json")
        (self.repo / self.prefix / "baseline-anchor.json").rename(self.repo / "docs/baseline/raw/old-anchor.json")
        self.verify("ready")
        self.commit()
        self.mode("slow")
        approved_run = self.verify("delivery")
        approved = approved_run["performance"]["contracts"][0]
        self.assertEqual(approved["agreement"], target)
        self.assertEqual(next(row for row in approved["metrics"] if row["name"] == "batch-p99")["absolute"]["limit"], 2_000_000_000)
        self.verify("delivery", explicit=False)
        self.ark("check", "--base", self.original)
        accepted_decision = (self.repo / "docs/adr/0001-budget.md").read_text()
        self.write("docs/adr/0001-budget.md", accepted_decision.replace(target_sha, "0" * 64))
        for explicit in (False, True):
            rejected = self.verify("delivery", "FAIL", explicit=explicit)
            self.assertTrue({"accepted-adr", "performance-decision"} <= {row["code"] for row in rejected["findings"]})
        self.ark("check", expected="FAIL")
        self.ark("check", "--base", self.original, expected="FAIL")
        self.write("docs/adr/0001-budget.md", accepted_decision)
        self.verify("delivery")
        close = self.ark("change", "close", "tune-service", expected="PENDING")
        self.assertEqual(close["state"], "native-archive-required")
        archive = self.repo / "openspec/changes/archive/2026-11-26-tune-service"
        archive.parent.mkdir(exist_ok=True)
        (self.repo / self.prefix).rename(archive)
        policy = self.read(".ai/policy.json")
        policy["performance_contracts"]["batch-budget"] = (archive / "target-performance.json").relative_to(self.repo).as_posix()
        self.json(".ai/policy.json", policy)
        delta = (archive / "specs/batch/spec.md").read_text().split("\n", 1)[1]
        self.write("openspec/specs/batch/spec.md", "# Batch\n\n## Purpose\nBounded work.\n\n## Requirements\n" + delta)
        archived_run = self.verify("delivery")
        self.assertEqual(archived_run["performance"]["contracts"][0]["status"], "PASS")
        self.commit()
        self.ark("baseline", "inventory", expected="PENDING")
        review_path = "docs/baseline/modules/accepted-config.md"
        self.write(review_path, "# Accepted configuration\n## Purpose\nSet the batch limit.\n## Flow\nRead shared config.\n"
                   "## State and failure\nGoverned by the archived Change.\n## Evidence\nconfig/shared.json:L1\n## Gaps\nFixture only.\n")
        self.ark("baseline", "review", "--document", review_path, "--files", "config/shared.json", "--reviewer", "fixture")
        self.ark("baseline", "retire", "--document", review_path, "--reviewer", "fixture", "--decision", "docs/adr/0001-budget.md")
        self.commit()
        follow_base = self.git("rev-parse", "HEAD").strip()
        follow = "openspec/changes/follow-up/"
        for name in ("design.md", "tasks.md"):
            self.write(follow + name, (archive / name).read_text())
        self.write(follow + "proposal.md", "# Follow-up\nKind: maintenance\nScope: `config/shared.json`\nPreserves: complete outputs\n")
        self.json(follow + "behavior-plan.json", {"cases": plan["cases"]})
        self.ark("verify", "--phase", "ready", "--change", "follow-up", "--base", follow_base)
        self.commit()
        self.mode("original")
        after = self.ark("verify", "--phase", "delivery", "--change", "follow-up")
        self.assertEqual(after["performance"]["contracts"][0]["agreement"], policy["performance_contracts"]["batch-budget"])
        if out := os.environ.get("ARK_I2_EVIDENCE_DIR"):
            destination = Path(out)
            destination.mkdir(parents=True, exist_ok=True)
            data = {"schema_version": 1, "old": absolute, "target": relaxed, "old_sha256": old_sha, "target_sha256": target_sha,
                    "decision": accepted_decision, "unapproved_findings": unapproved["findings"],
                    "before_approval": self.observation(breach), "after_approval": self.observation(approved_run),
                    "after_archive": self.observation(archived_run)}
            (destination / "absolute-and-approval.json").write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    def test_same_path_threshold_change_invalidates_comparison(self):
        target = self.prefix + "target-performance.json"
        experiment = copy.deepcopy(self.agreement)
        experiment["id"] = "investigation"
        self.json(target, experiment)
        plan = self.read(self.prefix + "behavior-plan.json")
        plan["performance"] = [{"agreement": target}]
        self.json(self.prefix + "behavior-plan.json", plan)
        original_agreement = copy.deepcopy(experiment)
        original = self.verify("ready")
        self.commit()
        self.mode("candidate")
        comparable = self.verify("delivery")
        experiment["metrics"]["batch-p99"]["absolute"] += 1
        self.json(target, experiment)
        stale = self.verify("delivery", "PENDING")
        results = {row["id"]: row for row in stale["performance"]["contracts"]}
        self.assertEqual(results["batch-budget"]["status"], "PASS")
        self.assertEqual(results["investigation"]["status"], "PENDING")
        self.assertIn("fingerprint", results["investigation"]["baseline_gap"])
        dropped = copy.deepcopy(original_agreement)
        dropped["metrics"].pop("completed-throughput")
        dropped["metrics"]["batch-p99"].pop("relative_max_regression_pct")
        self.json(target, dropped)
        denied = self.verify("delivery", "PENDING")
        row = next(row for row in denied["performance"]["contracts"] if row["id"] == "investigation")
        self.assertNotIn("raw", row)
        self.assertIn("fingerprint", row["baseline_gap"])
        plan.pop("performance")
        self.json(self.prefix + "behavior-plan.json", plan)
        removed = self.verify("delivery", "PENDING")
        self.assertIn("performance-frozen-plan", {row["code"] for row in removed["findings"]})
        (self.repo / self.prefix / "performance-baselines.json").unlink()
        removed_receipt = self.verify("delivery", "PENDING")
        self.assertTrue(any("published receipt" in row["message"] for row in removed_receipt["findings"]))
        self.git("restore", "config/shared.json")
        ordinary = self.ark("check", expected="PENDING")
        self.assertTrue(any(finding.get("code") == "performance-frozen-plan" for row in ordinary["changes"]
                            for finding in row.get("findings", [])))
        if out := os.environ.get("ARK_I2_EVIDENCE_DIR"):
            destination = Path(out)
            destination.mkdir(parents=True, exist_ok=True)
            data = {"schema_version": 1, "original_agreement": original_agreement, "changed_agreement": experiment,
                    "runs": {name: self.observation(report, "investigation") for name, report in
                             (("original", original), ("comparable", comparable), ("stale", stale))}}
            (destination / "threshold-currency.json").write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


    def set_initial_agreement(self, agreement, extra_files=()):
        self.json("contracts/batch.json", agreement)
        self.git("add", "contracts/batch.json", *extra_files)
        self.git("commit", "--amend", "--no-edit", "-q")
        self.original = self.git("rev-parse", "HEAD").strip()

    def test_accepted_agreement_survives_late_behavior_comparison(self):
        self.commit()
        relaxed = copy.deepcopy(self.agreement)
        relaxed["metrics"]["batch-p99"]["absolute"] = 2_000_000_000
        self.json("contracts/batch.json", relaxed)
        self.git("add", "contracts/batch.json")
        self.git("commit", "-qm", "Edit registry after proposal")
        late = self.git("rev-parse", "HEAD").strip()
        ready = self.ark("verify", "--phase", "ready", "--change", "tune-service", "--base", late, expected="FAIL")
        self.assertIn("performance-current-policy", {row["code"] for row in ready["findings"]})
        self.mode("slow")
        routes = [("verify", "--phase", "delivery", "--change", "tune-service"),
                  ("verify", "--phase", "delivery", "--change", "tune-service", "--base", late),
                  ("check",), ("check", "--base", self.original)]
        for args in routes:
            result = self.ark(*args, expected="FAIL")
            findings = result.get("findings", []) + [item for active in result.get("changes", []) for item in [active, *active.get("findings", [])]]
            self.assertIn("performance-current-policy", {row.get("code") for row in findings}, result)
        self.git("restore", "config/shared.json", self.prefix)
        policy = self.read(".ai/policy.json")
        policy.pop("performance_contracts")
        self.json(".ai/policy.json", policy)
        self.write("docs/notes.md", "# Unrelated notes\n")
        self.write("openspec/changes/edit-notes/proposal.md", "# Edit notes\nKind: docs\nScope: `docs/notes.md`\n")
        self.write("openspec/changes/edit-notes/tasks.md", "- [x] Edit notes.\n")
        rejected = self.ark("check", expected="FAIL")
        self.assertIn("performance-current-policy", {item.get("code") for item in rejected["changes"]})

    def test_absolute_experiment_freezes_without_measuring_original(self):
        target = self.prefix + "target-performance.json"
        experiment = copy.deepcopy(self.agreement)
        experiment["id"] = "absolute-investigation"
        experiment["metrics"].pop("completed-throughput")
        experiment["metrics"]["batch-p99"].pop("relative_max_regression_pct")
        self.json(target, experiment)
        plan = self.read(self.prefix + "behavior-plan.json")
        plan["performance"] = [{"agreement": target}]
        self.json(self.prefix + "behavior-plan.json", plan)
        ready = self.verify("ready")
        row = next(row for row in ready["performance"]["contracts"] if row["id"] == experiment["id"])
        self.assertIn("protocol", row)
        self.assertNotIn("raw", row)
        self.commit()
        self.mode("candidate")
        self.verify("delivery")
        experiment["metrics"]["batch-p99"]["absolute"] *= 2
        self.json(target, experiment)
        delivered = self.verify("delivery", "PENDING")
        row = next(row for row in delivered["performance"]["contracts"] if row["id"] == experiment["id"])
        self.assertIn("fingerprint", row["baseline_gap"])
        self.assertNotIn("collector", row)

    def test_unlisted_direct_collector_needs_declared_input(self):
        agreement = copy.deepcopy(self.agreement)
        agreement["inputs"].remove("service/collect.py")
        self.set_initial_agreement(agreement)
        ready = self.verify("ready", "PENDING")
        row = ready["performance"]["contracts"][0]
        self.assertIn("service/collect.py", row["reason"])
        self.assertNotIn("collector", row)

    def test_close_recomputes_available_candidate_samples(self):
        self.verify("ready")
        self.commit()
        self.mode("candidate")
        delivered = self.verify("delivery")
        row = delivered["performance"]["contracts"][0]
        raw = self.repo / row["raw"]["path"]
        original = raw.read_bytes()
        raw.unlink()
        missing = self.ark("change", "close", "tune-service", expected="FAIL")
        self.assertIn("Performance evidence", missing["error"])
        raw.write_bytes(original + b" ")
        damaged = self.ark("change", "close", "tune-service", expected="FAIL")
        self.assertIn("digest", damaged["error"])
        changed = json.loads(original)
        changed["samples"]["batch-p99"]["values"][0] *= 1000
        raw.write_text(json.dumps(changed), encoding="utf-8")
        tampered_receipt = copy.deepcopy(delivered)
        tampered_receipt["performance"]["contracts"][0]["raw"]["sha256"] = hashlib.sha256(raw.read_bytes()).hexdigest()
        paths = [self.prefix + "verification.json", f".ai/runtime/runs/{delivered['run_id']}/result.json"]
        for path in paths:
            self.json(path, tampered_receipt)
        inconsistent = self.ark("change", "close", "tune-service", expected="FAIL")
        self.assertIn("reproduce", inconsistent["error"])
        for path in paths:
            self.json(path, delivered)
        raw.write_bytes(original)
        intact = self.ark("change", "close", "tune-service", expected="PENDING")
        self.assertEqual(intact["state"], "native-archive-required")

    def test_governed_document_rename_checks_both_paths(self):
        self.write("docs/inside/source.md", "# Managed document\n")
        self.write("docs/outside/original.md", "# Unmanaged document\n")
        agreement = copy.deepcopy(self.agreement)
        agreement["paths"].append("docs/inside/")
        self.set_initial_agreement(agreement, ("docs/inside/source.md", "docs/outside/original.md"))
        self.write(self.prefix + "proposal.md", "# Tune service\nKind: maintenance\nScope: `config/shared.json` and `docs/`\n"
                   "Preserves: complete outputs\n## Out of scope\n- `docs/outside/`\n")
        self.verify("ready")
        self.commit()
        control = self.git("rev-parse", "HEAD").strip()
        for source, target in (("docs/inside/source.md", "docs/outside/moved.md"),
                               ("docs/outside/original.md", "docs/inside/moved.md")):
            for committed in (False, True):
                with self.subTest(source=source, committed=committed):
                    self.git("reset", "--hard", control)
                    self.git("clean", "-fd")
                    if committed:
                        self.git("mv", source, target)
                        self.commit()
                    else:
                        (self.repo / source).rename(self.repo / target)
                    for explicit in (False, True):
                        result = self.verify("delivery", "FAIL", explicit=explicit)
                        self.assertIn("scope", {row["code"] for row in result["findings"]})
                    result = self.ark("check", "--base", self.original, expected="FAIL")
                    self.assertTrue({source, target} <= set(result["behavior_files"]), result)
                    if not committed:
                        self.ark("check", expected="FAIL")
        self.git("reset", "--hard", control)
        self.git("clean", "-fd")
        self.git("mv", "docs/inside/source.md", "docs/inside/renamed.md")
        self.mode("candidate")
        self.verify("delivery")
        self.git("reset", "--hard", control)
        self.write("docs/outside/original.md", "# Revised unrelated prose\n")
        result = self.ark("check")
        self.assertEqual(result["executed_check_count"], 0)
        self.assertFalse(any("performance" in row for row in result["changes"]))

    def offline_existing(self, *, absolute=True, extra_files=None):
        source = self.repo
        self.repo = source.parent / "offline-project"
        self.repo.mkdir()
        for name in ("service", "config", "fixtures", "contracts", "tests", "openspec"):
            shutil.copytree(source / name, self.repo / name)
        self.write("README.md", "# Offline fixture\n")
        self.write("docs/adr/0001-existing.md", self.adr_text("Document existing ownership."))
        for path, text in (extra_files or {}).items():
            self.write(path, text)
        policy = json.loads((source / ".ai/policy.json").read_text())
        policy["mode"] = "existing"
        self.json(".ai/policy.json", policy)
        if absolute:
            self.agreement["metrics"].pop("completed-throughput")
            self.agreement["metrics"]["batch-p99"].pop("relative_max_regression_pct")
        self.json("contracts/batch.json", self.agreement)
        self.initialize_offline()
        text = (source / "docs/baseline/modules/service.md").read_text()
        self.write("docs/baseline/modules/service.md", text)
        self.ark("baseline", "review", "--document", "docs/baseline/modules/service.md", "--files",
                 "service/worker.py", "service/collect.py", "config/shared.json", "--reviewer", "fixture")
        self.ark("baseline", "retire", "--document", "docs/baseline/modules/service.md", "--reviewer", "fixture",
                 "--decision", "docs/adr/0001-existing.md")

    def initialize_offline(self):
        installer = ROOT / "skills/initialize-repo/scripts/initialize.py"
        self.command([sys.executable, "-I", "-S", str(installer), str(self.repo), "--mode", "existing",
                      "--agents", "codex", "--no-hooks", "--ci", "none"])

    def archive_offline_change(self, change, *, spec=None):
        archives = self.repo / "openspec/changes/archive"
        cli = os.environ.get("ARK_I2_NATIVE_OPENSPEC")
        if cli is not None:
            self.assertTrue(cli, "ARK_I2_NATIVE_OPENSPEC must name an executable when set")
            result = subprocess.run([cli, "archive", change, "--yes", "--json"], cwd=self.repo,
                                    capture_output=True, text=True, timeout=45)
            self.assertEqual(result.returncode, 0, (result.stdout, result.stderr))
            archive, = archives.glob(f"*-{change}")
            return archive
        archive = archives / f"2026-11-26-{change}"
        archives.mkdir(exist_ok=True)
        (archives.parent / change).rename(archive)
        if spec is not None:
            capability, purpose = spec
            delta = (archive / f"specs/{capability}/spec.md").read_text().split("\n", 1)[1]
            self.write(f"openspec/specs/{capability}/spec.md",
                       f"# Batch\n\n## Purpose\n{purpose}\n\n## Requirements\n" + delta)
        return archive

    @staticmethod
    def adr_text(decision):
        return ("# Ownership\n\nStatus: Accepted\n\n## Context\nOne service.\n\n## Decision\n" + decision
                + "\n\n## Alternatives\nUse separate workers.\n\n## Consequences\nKeep an ownership record.\n")

    @staticmethod
    def findings(report):
        nodes = report.get("findings", []) + report.get("changes", [])
        return {item.get("code") for node in nodes for item in (node, *node.get("findings", []))}

    def test_offline_ordinary_change_uses_original_authority_and_reports_missing_receipt(self):
        self.offline_existing()
        self.verify("ready", explicit=False)
        self.mode("candidate")
        delivery = self.verify("delivery", explicit=False)
        self.assertEqual(delivery["performance"]["contracts"][0]["metrics"][0]["absolute"]["limit"], 60_000_000)
        checked = self.ark("check")
        self.assertTrue(any(row.get("performance", {}).get("status") == "PASS" for row in checked["changes"]))
        self.mode("slow")
        self.verify("delivery", "FAIL", explicit=False)
        self.ark("check", expected="FAIL")
        relaxed = copy.deepcopy(self.agreement)
        relaxed["metrics"]["batch-p99"]["absolute"] = 2_000_000_000
        self.json("contracts/batch.json", relaxed)
        self.assertIn("performance-current-policy", self.findings(self.verify("delivery", "FAIL", explicit=False)))
        self.assertIn("performance-current-policy", self.findings(self.ark("check", expected="FAIL")))
        self.json("contracts/batch.json", self.agreement)
        ledger = self.read(".ai/established.json")
        legacy = copy.deepcopy(ledger)
        legacy.pop("governance")
        self.json(".ai/established.json", legacy)
        self.initialize_offline()
        self.assertNotIn("governance", self.read(".ai/established.json"))
        self.mode("candidate")
        missing = self.verify("delivery", "PENDING", explicit=False)
        self.assertIn("performance-origin", self.findings(missing))
        self.assertNotIn("collector", missing["performance"]["contracts"][0])
        self.assertIn("performance-origin", self.findings(self.ark("check", expected="PENDING")))
        (self.repo / ".ai/established.json").unlink()
        self.assertIn("performance-origin", self.findings(self.verify("delivery", "PENDING", explicit=False)))
        self.assertIn("performance-origin", self.findings(self.ark("check", expected="PENDING")))
        self.json(".ai/established.json", ledger)
        self.verify("delivery", explicit=False)

    def test_offline_accepted_adr_identity_and_real_new_decision(self):
        self.offline_existing()
        self.verify("ready", explicit=False)
        self.mode("candidate")
        existing = "docs/adr/0001-existing.md"
        original = (self.repo / existing).read_text()
        self.write(existing, self.adr_text("Rewrite the accepted decision in place."))
        self.assertIn("accepted-adr", self.findings(self.verify("delivery", "FAIL", explicit=False)))
        self.assertIn("accepted-adr", self.findings(self.ark("check", expected="FAIL")))
        self.write(existing, original)
        fresh = "docs/adr/0002-new.md"
        body = self.adr_text("Approve the candidate workflow and retain the original contract.")
        self.write(fresh, body)
        proposal = self.prefix + "proposal.md"
        self.write(proposal, (self.repo / proposal).read_text() + f"\nADR: {fresh}\n")
        # The new decision predates the actual candidate, then becomes immutable on verified delivery.
        (self.repo / self.prefix / "baseline-anchor.json").unlink()
        self.mode("original")
        self.verify("ready", explicit=False)
        self.mode("candidate")
        self.verify("delivery", explicit=False)
        self.ark("check")
        self.write(fresh, self.adr_text("Change the later accepted decision after delivery."))
        self.assertIn("accepted-adr", self.findings(self.verify("delivery", "FAIL", explicit=False)))
        self.assertIn("accepted-adr", self.findings(self.ark("check", expected="FAIL")))

    def test_offline_approved_archive_advances_only_its_accepted_agreement(self):
        self.offline_existing()
        target = copy.deepcopy(self.agreement)
        target["metrics"]["batch-p99"]["absolute"] = 2_000_000_000
        target_path = self.prefix + "successor.json"
        self.json(target_path, target)
        old_sha = hashlib.sha256((self.repo / "contracts/batch.json").read_bytes()).hexdigest()
        target_sha = hashlib.sha256((self.repo / target_path).read_bytes()).hexdigest()
        decision = "docs/adr/0002-new.md"
        self.write(decision, self.adr_text(f"Accept the new measured limit.\n\nPerformance-Transition: batch-budget {old_sha} {target_sha}"))
        plan_path = self.prefix + "behavior-plan.json"
        plan = self.read(plan_path)
        plan["performance"] = [{"agreement": target_path, "replaces": "batch-budget", "decision": decision}]
        self.json(plan_path, plan)
        self.write(self.prefix + "specs/batch/spec.md", "## ADDED Requirements\n\n### Requirement: Bounded batch (REQ-BATCH-002)\n\n"
                   "Verification: automated\n\nThe service SHALL complete a batch under the approved limit.\n\n"
                   "#### Scenario: Batch completes\n- GIVEN the supported workload\n- WHEN the batch runs\n- THEN the result respects the limit\n")
        self.verify("ready", explicit=False)
        receipt_path = self.repo / ".ai/established.json"
        before_delivery = receipt_path.read_bytes()
        self.mode("slow")
        self.verify("delivery", explicit=False)
        verified_delivery = receipt_path.read_bytes()
        original_ledger = self.read(".ai/established.json")
        original = original_ledger["governance"]["record"]
        self.assertEqual(original["agreements"]["batch-budget"]["sha256"], old_sha)
        archive = self.archive_offline_change(
            "tune-service", spec=("batch", "Complete a batch within its approved performance limit."))
        policy = self.read(".ai/policy.json")
        policy["performance_contracts"]["batch-budget"] = (archive / "successor.json").relative_to(self.repo).as_posix()
        self.json(".ai/policy.json", policy)
        receipt_path.write_bytes(before_delivery)
        self.assertIn("performance-origin", self.findings(self.verify("delivery", "PENDING", explicit=False)))
        self.assertEqual(receipt_path.read_bytes(), before_delivery)
        receipt_path.write_bytes(verified_delivery)
        self.verify("delivery", explicit=False)
        accepted_ledger = self.read(".ai/established.json")
        accepted = accepted_ledger["governance"]["record"]
        self.assertEqual(accepted["agreements"]["batch-budget"]["sha256"], target_sha)
        self.assertEqual(accepted["adrs"], original["adrs"])
        self.assertEqual(accepted["files"], original["files"])
        self.assertEqual(accepted_ledger["files"], original_ledger["files"])
        accepted_receipt = receipt_path.read_bytes()
        self.write("README.md", "# Independent copy edit after in-archive registration\n")
        self.assertEqual(self.ark("check")["executed_check_count"], 0)
        self.json("config/shared.json", {"capacity": 1, "mode": "slow", "revision": "unverified"})
        self.verify("delivery", explicit=False)
        self.assertEqual(receipt_path.read_bytes(), accepted_receipt)
        self.assertIn("untracked-behavior-change", self.findings(self.ark("check", expected="FAIL")))

    def test_offline_archive_publication_accepts_only_the_registered_project_file(self):
        original_path = "contracts/batch.json"
        extra_path = "contracts/unverified.json"
        self.offline_existing(extra_files={"config/shared.json": '{"capacity": 1, "mode": "candidate"}\n',
                                           "tests/check.py": "assert 2 + 2 == 4  # REQ-BATCH-002 REQ-BATCH-003\n"})
        review = "docs/baseline/modules/service.md"
        document = (self.repo / review).read_text().replace("## Gaps", f"{original_path}:L1\n## Gaps")
        self.write(review, document)
        self.ark("baseline", "review", "--document", review, "--files", "service/worker.py", "service/collect.py",
                 "config/shared.json", original_path, "--reviewer", "fixture")
        self.ark("baseline", "retire", "--document", review, "--reviewer", "fixture", "--decision", "docs/adr/0001-existing.md")

        established = ".ai/established.json"
        receipt_path = self.repo / established
        first_archive = None
        for rev, (change, published_path, purpose) in enumerate((
            ("tune-service", original_path, "Apply the approved batch limit at the existing agreement path."),
            ("follow-up", "contracts/next-batch.json", "Publish the follow-up batch limit at a new agreement path."),
        ), 2):
            with self.subTest(change=change, published_path=published_path):
                args = ("verify", "--phase", "delivery", "--change", change)
                prefix = f"openspec/changes/{change}/"
                if first_archive:
                    for name in ("design.md", "tasks.md"):
                        self.write(prefix + name, (first_archive / name).read_text())
                self.write(prefix + "proposal.md", f"# Adopt batch agreement\nKind: maintenance\n"
                           f"Scope: `config/shared.json`, `{published_path}` and `{extra_path}`\n"
                           "Preserves: complete batch outputs\n")
                target = copy.deepcopy(self.agreement)
                target["metrics"]["batch-p99"]["absolute"] *= rev
                staged = prefix + "successor.json"
                self.json(staged, target)
                raw = (self.repo / staged).read_text()
                target_sha = hashlib.sha256(raw.encode()).hexdigest()
                before = self.read(established)["governance"]["record"]
                old = before["agreements"]["batch-budget"]
                decision = f"docs/adr/000{rev}-budget.md"
                self.write(decision, self.adr_text(f"Accept the verified batch agreement.\n\n"
                           f"Performance-Transition: batch-budget {old['sha256']} {target_sha}"))
                source = first_archive.relative_to(self.repo).as_posix() + "/" if first_archive else prefix
                plan = self.read(source + "behavior-plan.json")
                plan["performance"] = [{"agreement": staged, "replaces": "batch-budget", "decision": decision}]
                self.json(prefix + "behavior-plan.json", plan)
                capability = f"batch-revision-{rev}"
                self.write(prefix + f"specs/{capability}/spec.md",
                           f"## ADDED Requirements\n\n### Requirement: Bounded batch (REQ-BATCH-00{rev})\n\n"
                           "Verification: automated\n\nThe service SHALL complete a batch under its approved limit.\n\n"
                           "#### Scenario: Batch completes\n- GIVEN a supported workload\n- WHEN the batch runs\n"
                           "- THEN the result respects the limit\n")
                self.ark("verify", "--phase", "ready", "--change", change)
                receipt_before_delivery = receipt_path.read_bytes()
                self.ark(*args)
                ledger_before_sync = self.read(established)
                receipt_before_sync = receipt_path.read_bytes()
                self.assertEqual(self.ark("change", "close", change, expected="PENDING")["state"], "native-archive-required")
                archive = self.archive_offline_change(change, spec=(capability, purpose))
                first_archive = first_archive or archive

                policy = self.read(".ai/policy.json")
                policy["performance_contracts"]["batch-budget"] = published_path
                self.json(".ai/policy.json", policy)
                self.write(published_path, raw + "\n")
                self.assertIn("performance-current-policy", self.findings(self.ark(*args, expected="FAIL")))
                self.assertEqual(receipt_path.read_bytes(), receipt_before_sync)
                self.write(published_path, raw)
                if published_path == original_path:
                    receipt_path.write_bytes(receipt_before_delivery)
                    self.assertIn("performance-origin", self.findings(self.ark(*args, expected="PENDING")))
                    self.assertEqual(receipt_path.read_bytes(), receipt_before_delivery)
                    receipt_path.write_bytes(receipt_before_sync)
                self.json(extra_path, {"state": "unverified"})
                self.ark(*args)
                synced = receipt_path.read_bytes()
                self.ark(*args)
                self.assertEqual(receipt_path.read_bytes(), synced)
                self.write("README.md", f"# Independent copy edit {rev}\n")
                unverified = self.ark("check", expected="FAIL")
                self.assertIn("untracked-behavior-change", self.findings(unverified))
                (self.repo / extra_path).unlink()
                light = self.ark("check")
                self.assertEqual(light["executed_check_count"], 0)
                self.assertFalse(any("performance" in row for row in light["changes"]))
                self.assertEqual(unverified["behavior_files"], [extra_path])
                accepted = self.read(established)
                governance = accepted["governance"]["record"]
                self.assertEqual(governance["agreements"]["batch-budget"]["sha256"], target_sha)
                self.assertEqual(governance["agreements"]["batch-budget"]["path"], published_path)
                for previous, accepted_files in ((ledger_before_sync["files"], accepted["files"]),
                        (ledger_before_sync["governance"]["record"]["files"], governance["files"])):
                    self.assertEqual({k: v for k, v in accepted_files.items() if k != published_path},
                                     {k: v for k, v in previous.items() if k != published_path})
                    published = accepted_files[published_path]
                    self.assertEqual(published["sha256"], target_sha)
                    self.assertEqual(published["change"], change)
                    if published_path == original_path:
                        self.assertEqual(published["previous"]["sha256"], old["sha256"])
                    else:
                        self.assertIsNone(published["previous"])
                self.assertEqual(governance["adrs"], ledger_before_sync["governance"]["record"]["adrs"])
                if change == "follow-up":
                    early = self.verify("delivery", "PENDING", explicit=False)
                    self.assertIn("performance-decision", self.findings(early))
                self.assertEqual(receipt_path.read_bytes(), synced)

    def test_shallow_visible_registry_remains_pending_until_history_is_restored(self):
        self.verify("ready")
        self.commit()
        origin = self.repo
        self.repo = origin.parent / "shallow-clone"
        subprocess.run(["git", "clone", "--quiet", "--depth", "1", origin.as_uri(), str(self.repo)], check=True)
        visible = self.git("rev-parse", "HEAD").strip()
        self.mode("candidate")
        for args in (("verify", "--phase", "delivery", "--change", "tune-service"),
                     ("verify", "--phase", "delivery", "--change", "tune-service", "--base", visible),
                     ("check",), ("check", "--base", visible)):
            report = self.ark(*args, expected="PENDING")
            self.assertIn("performance-origin", self.findings(report))
        self.git("fetch", "--quiet", "--unshallow", "origin")
        self.verify("delivery")
        self.ark("check", "--base", self.original)

    def test_shallow_removal_retains_visible_obligation_until_full_history(self):
        self.verify("ready")
        self.commit()
        registered = self.git("rev-parse", "HEAD").strip()
        policy = self.read(".ai/policy.json")
        without_registry = copy.deepcopy(policy)
        without_registry.pop("performance_contracts")
        self.json(".ai/policy.json", without_registry)
        self.commit()
        origin = self.repo
        self.repo = origin.parent / "shallow-removal"
        subprocess.run(["git", "clone", "--quiet", "--depth", "2", origin.as_uri(), str(self.repo)], check=True)
        entries = (("verify", "--phase", "delivery", "--change", "tune-service"),
                   ("verify", "--phase", "delivery", "--change", "tune-service", "--base", registered),
                   ("check",), ("check", "--base", registered))
        for args in entries:
            report = self.ark(*args, expected="PENDING")
            self.assertIn("performance-origin", self.findings(report))
        self.git("fetch", "--quiet", "--unshallow", "origin")
        rejected = self.ark("check", "--base", registered, expected="FAIL")
        self.assertIn("performance-current-policy", self.findings(rejected))
        self.json(".ai/policy.json", policy)
        self.mode("candidate")
        self.verify("delivery")
        self.ark("check", "--base", self.original)

    def test_shallow_same_registration_uses_both_sides_of_a_scope_change(self):
        old_input = "config/shared.json"
        new_input = "config/replacement.json"
        self.agreement["paths"] = [old_input]
        self.json("contracts/batch.json", self.agreement)
        self.json(new_input, {"capacity": 1, "mode": "original"})
        self.git("add", "contracts/batch.json", new_input)
        self.git("commit", "--amend", "--no-edit", "-q")
        self.git("commit", "--allow-empty", "-qm", "Visible comparison")
        comparison = self.git("rev-parse", "HEAD").strip()
        replacement = copy.deepcopy(self.agreement)
        replacement["paths"] = [new_input]
        replacement["metrics"]["batch-p99"]["absolute"] *= 2
        self.json("contracts/batch.json", replacement)
        self.git("add", "contracts/batch.json")
        self.git("commit", "-qm", "Change the scope of the same registration")
        self.write(self.prefix + "proposal.md", f"# Tune service\nKind: maintenance\nScope: `{old_input}`, `{new_input}` and `contracts/batch.json`\n"
                   "Preserves: successful batch outputs\n")
        self.commit()
        origin = self.repo
        self.repo = origin.parent / "shallow-replacement"
        subprocess.run(["git", "clone", "--quiet", "--depth", "3", origin.as_uri(), str(self.repo)], check=True)
        tip = self.git("rev-parse", "HEAD").strip()
        self.write("README.md", "# Independent copy edit\n")
        for args in (("check",), ("check", "--base", tip)):
            light = self.ark(*args)
            self.assertEqual(light["executed_check_count"], 0, light)
            self.assertFalse(any("performance" in row for row in light["changes"]))
        for base in ((), ("--base", comparison)):
            ready = self.ark("verify", "--phase", "ready", "--change", "tune-service", *base, expected="PENDING")
            self.assertIn("performance-origin", self.findings(ready))
        entries = ([("verify", "--phase", "delivery", "--change", "tune-service", *base)
                    for base in ((), ("--base", tip), ("--base", comparison))]
                   + [("check",), ("check", "--base", tip), ("check", "--base", comparison)])
        for changed in (old_input, new_input):
            self.json(changed, {"capacity": 1, "mode": "candidate"})
            for args in entries:
                with self.subTest(changed=changed, args=args):
                    result = self.ark(*args, expected="PENDING")
                    self.assertIn("performance-origin", self.findings(result))
                    reports = [result, *result.get("changes", [])]
                    self.assertFalse(any("collector" in row for report in reports
                                         for row in report.get("performance", {}).get("contracts", [])))
            self.git("restore", changed)
        self.mode("candidate")
        self.git("fetch", "--quiet", "--unshallow", "origin")
        for args in entries:
            with self.subTest(full_history=True, args=args):
                report = self.ark(*args, expected="FAIL")
                self.assertIn("performance-current-policy", self.findings(report))

    def test_offline_consumer_carries_only_accepted_files_and_adrs_through_two_changes(self):
        tuning = "config/tuning.md"
        excluded = "config/excluded.md"
        first_adr = "docs/adr/0002-accepted.md"
        second_adr = "docs/adr/0003-accepted.md"
        old, first, second = (f"# Service tuning\n{mode}\nRevision {rev}\n"
                              for mode, rev in (("original", 0), ("candidate", 1), ("candidate", 2)))
        private = "# Separate tuning\nCurrent control\n"
        collector = (FIXTURE / "collect.py").read_text().replace(
            '    config = json.loads(Path("config/shared.json").read_text())',
            '    config = json.loads(Path("config/shared.json").read_text())\n'
            '    config["mode"] = Path("config/tuning.md").read_text().splitlines()[1]')
        self.agreement["paths"].extend([tuning, excluded])
        self.offline_existing(extra_files={tuning: old, excluded: private, "service/collect.py": collector})

        def write_proposal(prefix, adr):
            self.write(prefix + "proposal.md", f"# Adjust consumer tuning\nKind: maintenance\nScope: `config/` and `{adr}`\n"
                       "Preserves: complete outputs\n## Out of scope\n- `config/excluded.md`\n")

        def governance():
            return self.read(".ai/established.json")["governance"]["record"]

        def receipt():
            return (self.repo / ".ai/established.json").read_bytes()

        def sha(text):
            return hashlib.sha256(text.encode()).hexdigest()

        write_proposal(self.prefix, first_adr)
        self.verify("ready", explicit=False)
        initial = governance()
        adr_body = self.adr_text("Approve the first accepted configuration.")
        self.write(first_adr, adr_body)
        self.write(tuning, first)
        self.write(excluded, "# Separate tuning\nUnapproved edit\n")
        self.assertIn("scope", self.findings(self.verify("delivery", "FAIL", explicit=False)))
        self.assertIn("untracked-behavior-change", self.findings(self.ark("check", expected="FAIL")))
        self.assertEqual(governance(), initial)
        self.write(excluded, private)
        self.write(tuning, old)
        only_adr = self.ark("check")
        self.assertTrue(any(row.get("change") == "tune-service" and row.get("phase") == "delivery" for row in only_adr["changes"]))
        self.assertIn(first_adr, governance()["adrs"])
        self.write(tuning, first)
        self.write("README.md", "# Independent prose edit\n")
        accepted = self.ark("check")
        self.assertTrue(any(row.get("performance", {}).get("status") == "PASS" for row in accepted["changes"]))
        self.assertEqual(self.verify("delivery", explicit=False)["performance"]["status"], "PASS")
        self.assertEqual(governance()["files"][tuning]["sha256"], sha(first))
        self.assertIn(first_adr, governance()["adrs"])
        self.assertEqual(governance()["files"]["README.md"], initial["files"]["README.md"])
        self.assertEqual(governance()["files"][excluded], initial["files"][excluded])
        self.assertEqual(self.ark("change", "close", "tune-service", expected="PENDING")["state"], "native-archive-required")
        archive = self.archive_offline_change("tune-service")
        first_receipt = receipt()
        self.assertEqual(self.verify("delivery", explicit=False)["performance"]["status"], "PASS")
        self.assertEqual(receipt(), first_receipt)
        light = self.ark("check")
        self.assertEqual(light["executed_check_count"], 0)
        self.assertFalse(any("performance" in row for row in light["changes"]))
        self.assertNotIn(tuning, light["behavior_files"])

        follow = "openspec/changes/follow-up/"
        for name in ("design.md", "tasks.md", "behavior-plan.json"):
            self.write(follow + name, (archive / name).read_text())
        write_proposal(follow, second_adr)
        self.ark("verify", "--phase", "ready", "--change", "follow-up")
        untouched = self.ark("check")
        self.assertEqual(untouched["executed_check_count"], 0)
        self.assertNotIn(tuning, untouched["behavior_files"])
        self.write(first_adr, self.adr_text("Rewrite the earlier accepted decision."))
        self.assertIn("accepted-adr", self.findings(self.ark("verify", "--phase", "delivery", "--change", "follow-up", expected="FAIL")))
        self.assertIn("accepted-adr", self.findings(self.ark("check", expected="FAIL")))
        self.write(first_adr, adr_body)
        self.write(second_adr, self.adr_text("Approve the second accepted configuration."))
        self.write(tuning, second)
        self.write(excluded, "# Separate tuning\nUnapproved follow-up\n")
        before_failure = governance()
        self.assertIn("scope", self.findings(self.ark("verify", "--phase", "delivery", "--change", "follow-up", expected="FAIL")))
        self.assertIn("untracked-behavior-change", self.findings(self.ark("check", expected="FAIL")))
        self.assertEqual(governance(), before_failure)
        self.write(excluded, private)
        self.ark("verify", "--phase", "delivery", "--change", "follow-up")
        self.ark("check")
        final = governance()
        self.assertTrue({first_adr, second_adr} <= final["adrs"].keys())
        self.assertEqual(final["files"][tuning], {"sha256": sha(second), "change": "follow-up",
                                                    "previous": {"sha256": sha(first), "change": "tune-service"}})
        self.assertEqual(final["files"]["README.md"], initial["files"]["README.md"])
        self.assertEqual(final["files"][excluded], initial["files"][excluded])
        self.assertEqual(self.ark("change", "close", "follow-up", expected="PENDING")["state"], "native-archive-required")
        self.archive_offline_change("follow-up")
        latest_receipt = receipt()
        latest = ("verify", "--phase", "delivery", "--change", "follow-up")
        self.assertEqual(self.ark(*latest)["performance"]["status"], "PASS")
        self.assertEqual(receipt(), latest_receipt)
        self.verify("delivery", explicit=False)
        self.assertEqual(receipt(), latest_receipt)

        self.write(tuning, second.replace("Revision 2", "Revision 3, still under review"))
        new_config = "config/shared.json"
        prior_config = (self.repo / new_config).read_text()
        self.mode("candidate")
        self.assertIn("untracked-behavior-change", self.findings(self.ark("check", expected="FAIL")))
        for args in (("verify", "--phase", "delivery", "--change", "tune-service"), latest):
            with self.subTest(archived_change=args[-1]):
                replay = self.ark(*args)
                self.assertEqual(replay["performance"]["status"], "PASS")
                self.assertIsNotNone(self.observation(replay)["raw"])
                self.assertEqual(receipt(), latest_receipt)
                self.assertIn("untracked-behavior-change", self.findings(self.ark("check", expected="FAIL")))
        self.write(tuning, second)
        self.write(new_config, prior_config)
        light = self.ark("check")
        self.assertEqual(light["executed_check_count"], 0)
        self.assertFalse(any("performance" in row for row in light["changes"]))
        self.assertEqual(receipt(), latest_receipt)

    def test_replay_skips_incomplete_versions_and_retains_the_accepted_contract(self):
        agreement_path = "contracts/batch.json"
        source_path = "contracts/authority.md"
        original_authority = (self.repo / source_path).read_text()
        self.git("rm", agreement_path, source_path)
        self.git("commit", "--amend", "--no-edit", "-q")
        self.json(agreement_path, self.agreement)
        self.git("add", agreement_path)
        self.git("commit", "-qm", "Register agreement before authority is complete")
        self.write(source_path, original_authority)
        self.git("add", source_path)
        self.git("commit", "-qm", "Complete governing authority only")
        self.original = self.git("rev-parse", "HEAD").strip()
        self.verify("ready")
        self.commit()
        self.git("rm", agreement_path)
        self.git("commit", "-qm", "Missing agreement revision")
        self.mode("candidate")
        for args in (("verify", "--phase", "delivery", "--change", "tune-service"), ("check",)):
            result = self.ark(*args, expected="FAIL")
            self.assertIn("missing", result["error"])
        weakened = copy.deepcopy(self.agreement)
        weakened["metrics"]["batch-p99"]["absolute"] *= 2
        self.json(agreement_path, weakened)
        self.git("add", agreement_path)
        self.git("commit", "-qm", "Project restores a different version")
        self.assertIn("performance-current-policy", self.findings(self.verify("delivery", "FAIL", explicit=False)))
        self.json(agreement_path, self.agreement)
        self.git("add", agreement_path)
        self.git("commit", "-qm", "Restore the original accepted agreement")
        self.verify("delivery", explicit=False)
        self.verify("delivery")
        self.ark("check", "--base", self.original)

    def test_specialized_plan_path_renames_use_common_scope(self):
        self.write("docs/inside/source.md", "# Specialized source\n")
        self.write("docs/outside/original.md", "# Outside source\n")
        self.set_initial_agreement(self.agreement, ("docs/inside/source.md", "docs/outside/original.md"))
        experiment = copy.deepcopy(self.agreement)
        experiment["id"] = "scope-experiment"
        experiment["paths"].append("docs/inside/")
        target = self.prefix + "experiment.json"
        self.json(target, experiment)
        plan_name = self.prefix + "behavior-plan.json"
        plan = self.read(plan_name)
        plan["performance"] = [{"agreement": target}]
        self.json(plan_name, plan)
        self.write(self.prefix + "proposal.md", "# Tune service\nKind: maintenance\nScope: `config/shared.json` and `docs/`\n"
                   "Preserves: complete outputs\n## Out of scope\n- `docs/outside/`\n")
        self.verify("ready")
        self.commit()
        control = self.git("rev-parse", "HEAD").strip()
        for location in ("worktree", "staged", "committed"):
            for source, destination in (("docs/inside/source.md", "docs/outside/moved.md"),
                                        ("docs/outside/original.md", "docs/inside/moved.md")):
                with self.subTest(location=location, source=source):
                    self.git("reset", "--hard", control)
                    self.git("clean", "-fd")
                    if location == "worktree":
                        (self.repo / source).rename(self.repo / destination)
                    else:
                        self.git("mv", source, destination)
                        if location == "committed":
                            self.commit()
                    for explicit in (True, False):
                        self.assertIn("scope", self.findings(self.verify("delivery", "FAIL", explicit=explicit)))
                    checked = self.ark("check", "--base", self.original, expected="FAIL")
                    self.assertTrue({source, destination} <= set(checked["behavior_files"]))
                    if location != "committed":
                        self.assertIn("untracked-behavior-change", self.findings(self.ark("check", expected="FAIL")))
        self.git("reset", "--hard", control)
        self.git("clean", "-fd")
        self.git("mv", "docs/inside/source.md", "docs/inside/renamed.md")
        self.mode("candidate")
        self.verify("delivery", explicit=False)
        self.git("reset", "--hard", control)
        self.write("docs/outside/original.md", "# Unrelated edit\n")
        ordinary = self.ark("check")
        self.assertEqual(ordinary["executed_check_count"], 0)
        self.assertFalse(any("performance" in item for item in ordinary["changes"]))

    def test_legacy_invocation_cannot_report_performance_pass(self):
        gate = self.repo / "hack/ai/assets/performance_gate.py"
        env = {key: value for key, value in os.environ.items() if not key.startswith("ARK_PERFORMANCE_")}
        result = subprocess.run([sys.executable, str(gate), sys.executable, "-c", "raise AssertionError('unexpected collection')"],
                                cwd=self.repo, capture_output=True, text=True, env=env, check=False)
        self.assertEqual(result.returncode, 2)
        self.assertIn("Upgrade the vendored Kit", result.stderr)
