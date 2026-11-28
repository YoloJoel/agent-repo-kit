"""Qualify relative performance evidence through the public Marketplace upgrade."""
import argparse
from pathlib import Path
import subprocess
import tarfile

from qualify_marketplace_compat import (
    AGREEMENT, CHANGE, ENGINE, KIT, Commands, Consumer, digest, distributions,
    file_digest, human_agents, json_file, json_read, snapshot,
)

POINTER = f"openspec/changes/{CHANGE}/performance-baselines.json"
LEGACY_ANCHOR = f"openspec/changes/{CHANGE}/baseline-anchor.json"
PERFORMANCE = "batch-budget"
METRIC = "digest-operations"
EXITS = {"PASS": 0, "FAIL": 1, "PENDING": 2}


class RelativeConsumer(Consumer):
    budget_clause = "At most 12 digest calls and at most 25 percent regression per fixed offered batch."
    metric_limits = {"absolute": 12, "relative_max_regression_pct": 25}
    collector_load_path = "fixtures/measurement-load.json"
    change_scope = (*Consumer.change_scope, collector_load_path)

    def checkpoint(self):
        old = json_read(self.evidence / "old.json")
        target = self.evidence / "pre-upgrade"
        target.mkdir()
        self.git("bundle", "create", str(target / "consumer.bundle"), "--branches", "HEAD")
        with tarfile.open(target / "working-files.tar.gz", "w:gz") as tar:
            for path in old["all_files"]:
                tar.add(self.root / path, arcname=path)
        json_file(target / "state.json", {"head": old["head"], "files": old["all_files"]})

    def observe(self, name, phase, base, status, *, ordinary=False):
        args = ("check", "--base", base) if ordinary else ("verify", "--phase", phase, "--change", CHANGE, "--base", base)
        reply = self.ark(name, *args, codes=(EXITS[status],))
        row = self.delivery(reply) if ordinary else reply
        assert reply["status"] == row["status"] == status, reply
        business = next(check for check in row["checks"] if check["name"] == "business")
        case = business["case_execution"]
        assert business["status"] == case["status"] == "PASS", row
        assert case["cases"] == [{"id": "batch-output", "status": "PASS"}]
        assert file_digest(self.root / case["report"]) == case["sha256"]
        result, = row["performance"]["contracts"]
        assert result["id"] == PERFORMANCE and result["status"] == status, row
        observed = {
            "status": status, "exit_code": EXITS[status], "run_id": row["run_id"], "business_case": case["cases"],
            "business_report": {"path": case["report"], "sha256": case["sha256"]},
            "findings": [finding["code"] for finding in row["findings"]],
        }
        if "raw" not in result:
            assert "collector" not in result and not list(self.run_path(row, "").glob("performance-*.json")), row
            return observed | {"sample_count": 0, "diagnostic": result.get("baseline_gap") or result["reason"]}
        raw = result["raw"]
        expected = f".ai/runtime/runs/{row['run_id']}/performance-{PERFORMANCE}.json"
        assert raw["path"] == expected and raw["run_id"] == row["run_id"]
        assert file_digest(self.root / expected) == raw["sha256"] and result["collector"]["exit_code"] == 0
        sample = json_read(self.root / expected)
        assert sample["run_id"] == row["run_id"] and sample["phase"] == ("baseline" if phase == "ready" else "candidate")
        assert sample["experiment"] == PERFORMANCE
        assert sample["conditions"] == json_read(self.root / AGREEMENT)["conditions"]
        assert sample["guards"]["behavior"]["complete-output"] == [True] * 3
        values = sample["samples"][METRIC]["values"]
        metric, = result["metrics"]
        assert metric["name"] == METRIC and len(values) == 3
        return observed | {"samples": values, "sample_count": len(values), "raw": raw, "metric": metric,
                           "baseline": result["baseline"]}

    def paired(self, name, base, original, count, delta, status, *, ordinary=False):
        observed = self.observe(name, "delivery", base, status, ordinary=ordinary)
        assert observed["samples"] == [count] * 3
        assert observed["baseline"] == original["baseline"]
        assert observed["run_id"] != original["run_id"]
        assert observed["metric"]["absolute"] == {"status": "PASS", "limit": 12, "value": count}
        assert observed["metric"]["relative"] == {"status": status, "limit_pct": 25, "regression_pct": delta, "original": 6}
        return observed

    def continue_upgrade(self):
        old = json_read(self.evidence / "old.json")
        assert snapshot(self.root) == old["all_files"] and self.git("rev-parse", "HEAD") == old["head"], "Restore the pre-upgrade checkpoint"
        self.install("candidate", "relative-explicit-upgrade", upgrade=True)
        self.identity("candidate")
        for path, sha in old["protected_sha256"].items():
            assert file_digest(self.root / path) == sha, path
        policy_path = ".ai/policy.json"
        assert file_digest(self.root / policy_path) == old["all_files"][policy_path]
        assert [digest(part) for part in human_agents(self.root / "AGENTS.md")] == old["human_agents_sha256"]
        after = snapshot(self.root)
        paths = sorted(old["all_files"].keys() | after.keys())
        changed = [path for path in paths if old["all_files"].get(path) != after.get(path)]
        compare = self.commit("Freeze the explicit relative-budget Kit upgrade", *changed)
        assert not (self.root / POINTER).exists()
        missing_original = self.observe("relative-missing-original", "delivery", compare, "PENDING", ordinary=True)
        assert missing_original["sample_count"] == 0 and "No original snapshot recorded" in missing_original["diagnostic"]

        upgraded = self.root
        clean = self.evidence / "confirmed-original"
        self.git("worktree", "add", "--detach", str(clean), compare)
        try:
            self.root = clean
            assert not self.git("status", "--porcelain") and not (clean / ".ai/runtime").exists()
            assert json_read(clean / "config/shared.json") == {"passes": 2, "profile": "fixed"}
            assert file_digest(clean / LEGACY_ANCHOR) == old["all_files"][LEGACY_ANCHOR]
            legacy = clean / "docs/compat-evidence/compatibility/marketplace-ready-anchor.json"
            legacy.parent.mkdir(parents=True)
            (clean / LEGACY_ANCHOR).rename(legacy)
            self.native("relative-spec-strict", "validate", "batch", "--type", "spec", "--strict", "--no-interactive")
            original = self.observe("relative-current-ready", "ready", compare, "PASS")
            assert original["samples"] == [6] * 3 and "relative" not in original["metric"]
            assert original["metric"]["baseline_absolute"] == {"status": "PASS", "limit": 12, "value": 6}
            receipt = original["baseline"]
            pointer = json_read(clean / POINTER)[PERFORMANCE]
            assert {key: pointer[key] for key in receipt} == receipt and receipt["source_ref"] == compare
            assert file_digest(clean / receipt["snapshot"]) == receipt["sha256"]
            frozen = json_read(clean / receipt["snapshot"])
            assert frozen["run_id"] == original["run_id"]
            assert frozen["raw"].encode() == (clean / original["raw"]["path"]).read_bytes()
            assert frozen["raw_sha256"] == original["raw"]["sha256"]
            ready = self.commit("Freeze the proven original and its measured READY")
            self.configure(3)
            above = self.paired("relative-over-budget", compare, original, 9, 50, "FAIL", ordinary=True)
            self.configure(1)
            below = self.paired("relative-within-budget", compare, original, 3, -50, "PASS", ordinary=True)
            delivery = self.paired("relative-delivery", compare, original, 3, -50, "PASS")
            (clean / self.collector_load_path).unlink()
            missing_input = self.observe("relative-missing-collector-input", "delivery", compare, "PENDING")
            assert missing_input["sample_count"] == 0 and "needs real input files" in missing_input["diagnostic"]
            assert file_digest(clean / receipt["snapshot"]) == receipt["sha256"]
            assert file_digest(clean / below["raw"]["path"]) == below["raw"]["sha256"]
            self.git("restore", "--source", ready, "--worktree", "--", self.collector_load_path)
            restored = self.paired("relative-restored-input", compare, original, 3, -50, "PASS", ordinary=True)
            assert restored["run_id"] != below["run_id"] and file_digest(legacy) == old["all_files"][LEGACY_ANCHOR]
        finally:
            self.root = upgraded
        old_run_dir = self.root / ".ai/runtime/runs" / old["old_mixed_run_id"]
        old_result = json_read(old_run_dir / "result.json")
        old_command = json_read(self.evidence / "commands/old-mixed-check/command.json")
        assert old_result["status"] == "PASS" and "performance" not in old_result and old_command["exit_code"] == 0
        preserved = {path: sha for path, sha in old["protected_sha256"].items() if path.startswith(".ai/runtime/runs/")}
        for path, sha in preserved.items():
            assert file_digest(self.root / path) == sha, path
        json_file(self.evidence / "relative-qualification.json", {
            "comparison": compare, "ready_commit": ready, "contract_sha256": file_digest(self.root / AGREEMENT),
            "old_business_pass": {"status": old_result["status"], "exit_code": old_command["exit_code"],
                                  "run_id": old["old_mixed_run_id"], "performance": "NOT_RUN", "sample_count": 0,
                                  "preserved_run_files": preserved},
            "missing_original": missing_original, "original": original, "over_budget": above,
            "within_budget": below, "delivery": delivery, "missing_collector_input": missing_input,
            "restored_input": restored,
        })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["old", "upgrade"])
    parser.add_argument("output", type=Path)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--openspec", required=True, type=Path)
    args = parser.parse_args()
    out, native = args.output.resolve(), args.openspec.absolute()
    if args.stage == "old":
        out.mkdir(parents=True)
    cmd = Commands(out / "setup", native)
    assert cmd.run(f"relative-openspec-{args.stage}", out, native, "--version") == "2.0.0"
    revision = subprocess.check_output(["git", "rev-parse", args.candidate + "^{commit}"], cwd=KIT, text=True).strip()
    assert revision == args.candidate
    if args.stage == "old":
        distributions(out, revision, cmd)
    else:
        assert json_read(out / "distributions.json")["candidate"]["revision"] == revision
    for provider in ("skill", "wheel"):
        consumer = RelativeConsumer(out, provider, native)
        if args.stage == "old":
            consumer.old()
            consumer.checkpoint()
        else:
            consumer.continue_upgrade()
        print(provider, args.stage, "relative evidence recorded", flush=True)


if __name__ == "__main__":
    main()
