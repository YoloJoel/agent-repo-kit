"""Exercise the public Marketplace-to-candidate upgrade in disposable repositories."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile

KIT = Path(__file__).resolve().parents[1]
FIXTURE = KIT / "tools/fixtures/i5-marketplace"
ORIGINAL = "ed21df0fa4ec8c8f4e177bb67cd83b999217fdad"
CHANGE = "tune-compatibility"
GATE = "hack/ai/assets/performance_gate.py"
ENGINE = "hack/ai/ark.py"
AGREEMENT = "contracts/batch.json"
LOAD = {"fixed": ["first", "second", "third"], "alternate": ["first", "different", "third"]}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def file_digest(path):
    return digest(path.read_bytes())


def json_file(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def json_read(path):
    return json.loads(path.read_bytes())


def snapshot(root, paths=None):
    paths = paths if paths is not None else (
        p.relative_to(root).as_posix() for p in root.rglob("*")
        if p.is_file() and ".git" not in p.relative_to(root).parts
    )
    return {name: file_digest(root / name) for name in sorted(paths)}


def human_agents(path):
    prefix, sep, body = path.read_bytes().partition(b"<!-- agent-repo-kit:start -->")
    assert sep
    _, sep, suffix = body.partition(b"<!-- agent-repo-kit:end -->")
    assert sep
    return prefix, suffix


class Commands:
    def __init__(self, evidence, openspec):
        self.dir = evidence
        self.dir.mkdir(parents=True, exist_ok=True)
        self.openspec = openspec
        self.env = {key: value for key, value in os.environ.items()
                    if not key.startswith("ARK_") and key != "PYTHONPATH"}
        self.env.update(ARK_I2_NATIVE_OPENSPEC=str(openspec), PATH=str(openspec.parent) + os.pathsep + self.env["PATH"],
                        PYTHONDONTWRITEBYTECODE="1", DO_NOT_TRACK="1", OPENSPEC_TELEMETRY="0",
                        PIP_DISABLE_PIP_VERSION_CHECK="1")

    def run(self, name, cwd, *argv, codes=(0,), runtime=None):
        args = [str(arg) for arg in argv]
        record = self.dir / name
        record.mkdir()
        result = subprocess.run(args, cwd=cwd, env=self.env, capture_output=True, check=False, timeout=120)
        (record / "stdout").write_bytes(result.stdout)
        (record / "stderr").write_bytes(result.stderr)
        json_file(record / "command.json", {"argv": args, "cwd": str(cwd), "exit_code": result.returncode,
                                           "runtime": runtime})
        if result.returncode not in codes:
            raise RuntimeError(f"{name}: expected exit {codes}, got {result.returncode}. See {record}")
        return result.stdout.decode().strip()


def distributions(out, candidate, cmd):
    assert json.loads(subprocess.check_output(
        ["git", "show", f"{candidate}:.claude-plugin/marketplace.json"], cwd=KIT
    ))["plugins"][0]["source"]["sha"] == ORIGINAL
    registry = {}
    for role, ref in (("marketplace", ORIGINAL), ("candidate", candidate)):
        source = out / role
        source.mkdir()
        archive = out / f"{role}-source.tar"
        with archive.open("wb") as stream:
            subprocess.run(["git", "archive", ref], cwd=KIT, stdout=stream, check=True)
        with tarfile.open(archive) as bundle:
            bundle.extractall(source, filter="data")
        cmd.run(f"{role}-wheel-build", out, sys.executable, "-m", "pip", "wheel", "--no-index",
                "--no-build-isolation", "--no-deps", "--no-cache-dir", "--wheel-dir", source / "wheels", source)
        wheel, = (source / "wheels").glob("*.whl")
        env = source / "venv"
        cmd.run(f"{role}-venv", out, sys.executable, "-m", "venv", env)
        cmd.run(f"{role}-wheel-install", out, env / "bin/python", "-m", "pip", "install", "--no-index", "--no-deps", wheel)
        installed, = env.glob("lib/python*/site-packages/agent_repo_kit/core.py")
        engine = source / "skills/initialize-repo/scripts/engine.py"
        kernel = file_digest(engine)
        assert file_digest(installed) == file_digest(source / "src/agent_repo_kit/core.py") == kernel
        skill = source / "installed-skill"
        shutil.copytree(source / "skills", skill)
        manifest = json_read(source / ".claude-plugin/plugin.json")
        registry[role] = {"revision": ref, "version": manifest["version"], "wheel_sha256": file_digest(wheel),
                          "kernel_sha256": kernel, "skills": sorted(path.parent.name for path in skill.glob("*/SKILL.md"))}
    assert registry["marketplace"]["version"] == "0.4.0-rc.13"
    assert registry["marketplace"]["kernel_sha256"] != registry["candidate"]["kernel_sha256"]
    assert registry["candidate"]["skills"] == ["baseline-repo", "initialize-repo", "optimize-performance"]
    json_file(out / "distributions.json", registry)


class Consumer:
    budget_clause = "No more than six digest calls per fixed offered batch."
    metric_limits = {"absolute": 6}
    collector_load_path = "fixtures/load.json"
    change_scope = ("config/shared.json",)

    def __init__(self, out, provider, openspec):
        self.out = out
        self.provider = provider
        self.root = out / provider / "consumer"
        self.cmd = Commands(out / provider / "commands", openspec)
        self.evidence = out / provider
        self.registry = json_read(out / "distributions.json")

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, text=True).strip()

    def commit(self, message, *paths):
        self.git("add", "-A", "--", *(paths or (".",)))
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def write(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data.encode() if isinstance(data, str) else data)

    def policy(self):
        return json_read(self.root / ".ai/policy.json")

    def configure(self, passes, profile="fixed"):
        json_file(self.root / "config/shared.json", {"passes": passes, "profile": profile})

    def runtime(self, role, entry):
        info = self.registry[role]
        return {"entry": entry, **{key: info[key] for key in ("revision", "version", "kernel_sha256")}}

    def install(self, role, name, *, upgrade=False, codes=(0,)):
        source = self.out / role
        if self.provider == "skill":
            prefix = [sys.executable, "-I", "-S", source / "installed-skill/initialize-repo/scripts/initialize.py"]
            options = ["--no-hooks", "--ci", "none"]
        else:
            prefix = [source / "venv/bin/ark", "init"]
            options = []
        options += (["--upgrade"] if upgrade else ["--mode", "new", "--path", "evidence=docs/compat-evidence"])
        return json.loads(self.cmd.run(name, self.root, *prefix, self.root, "--agents", "codex", *options, codes=codes,
                                       runtime=self.runtime(role, self.provider + "-initializer")))

    def ark(self, name, *args, codes=(0,)):
        path = self.root / ENGINE
        kernel = file_digest(path)
        role, = (key for key, info in self.registry.items() if info["kernel_sha256"] == kernel)
        return json.loads(self.cmd.run(name, self.root, sys.executable, "-I", "-S", path, *args,
                                       codes=codes, runtime=self.runtime(role, "consumer-vendored")))

    def identity(self, role):
        expected = self.registry[role]
        kernel = file_digest(self.root / ENGINE)
        assert kernel == expected["kernel_sha256"]
        version = self.cmd.run(f"{role}-consumer-version", self.root, sys.executable, "-I", "-S",
                               self.root / ENGINE, "--version", runtime=self.runtime(role, "consumer-vendored"))
        assert version == expected["version"]
        report = self.ark(f"{role}-doctor", "doctor", codes=(0, 2))
        assert report.get("capabilities", {}).get("performance_protocol") == (1 if role == "candidate" else None)
        source = self.out / role / "installed-skill"
        installed = source if self.provider == "skill" else self.root / ".agents/skills"
        skills = {path.parent.name: file_digest(path) for path in installed.glob("*/SKILL.md")}
        assert sorted(skills) == expected["skills"]
        assert all(file_digest(source / name / "SKILL.md") == sha for name, sha in skills.items())
        json_file(self.evidence / f"{role}-installed-skills.json", {"provider": self.provider, "skills_sha256": skills})

    def native(self, name, *args):
        return self.cmd.run(name, self.root, self.cmd.openspec, *args)

    def run_path(self, result, name):
        return self.root / ".ai/runtime/runs" / result["run_id"] / name

    def delivery(self, result):
        change, = [item for item in result["changes"] if item.get("change") == CHANGE]
        return change

    def seed(self):
        self.root.mkdir(parents=True)
        self.git("init", "-b", "main")
        self.git("config", "user.name", "Compatibility Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.write("AGENTS.md", "# Human project guide\n\nKeep the public batch output stable.\n")
        self.write("README.md", b"# Synthetic batch\r\nMaintain the current result order.\r\n")
        self.install("marketplace", "marketplace-init")
        self.identity("marketplace")
        self.write("service/batch.py", (FIXTURE / "batch.py").read_bytes())
        self.write("service/collect.py", (FIXTURE / "collect.py").read_bytes())
        self.write("tests/check.py", (FIXTURE / "check.py").read_bytes())
        self.configure(2)
        json_file(self.root / "fixtures/load.json", LOAD)
        if self.collector_load_path != "fixtures/load.json":
            json_file(self.root / self.collector_load_path, LOAD)
        self.write("openspec/specs/batch/spec.md", """# Batch specification

## Purpose
Provide deterministic ordered output for a fixed synthetic batch and preserve the result for callers.

## Requirements

### Requirement: Ordered batch outputs (REQ-BATCH-001)
The batch SHALL return SHA-256 digests in the offered input order.

#### Scenario: Read ordered digests
- **WHEN** the caller requests a batch
- **THEN** each input produces its digest in order
""")
        self.native("old-spec-strict", "validate", "batch", "--type", "spec", "--strict", "--no-interactive")
        self.native("old-native-change", "new", "change", "record-budget-context", "--json")
        notes = "openspec/changes/record-budget-context/"
        self.write(notes + "proposal.md", "# Record the budget context\nKind: docs\nScope: `contracts/authority.md`\n")
        self.write(notes + "tasks.md", "- [x] Record the accepted cost target.\n")
        self.native("old-native-archive", "archive", "record-budget-context", "--yes", "--skip-specs", "--json")
        self.write("contracts/authority.md", f"# Accepted batch budget\nBUDGET-OPERATIONS: {self.budget_clause}\n")
        json_file(self.root / AGREEMENT, {
            "schema_version": 1, "id": "batch-budget",
            "source": {"path": "contracts/authority.md", "clause": "BUDGET-OPERATIONS"},
            "paths": ["config/shared.json"], "inputs": ["service/collect.py", "service/batch.py", self.collector_load_path],
            "check": "measure", "conditions": {
                "workload": {"profile": "fixed", "inputs": LOAD["fixed"]},
                "environment": {"python": platform.python_version(), "os": sys.platform, "machine": platform.machine()},
                "resource_limits": {"workers": 1}, "warmup": 1, "window_seconds": 5, "repetitions": 3,
            },
            "guards": {"behavior": ["complete-output"]},
            "metrics": {"digest-operations": {"unit": "calls", "boundary": "complete batch",
                                               "denominator": "fixed offered batch", "direction": "lower",
                                               "aggregate": "max", **self.metric_limits}},
        })
        policy = self.policy()
        policy["checks"] = [{"name": "business", "argv": ["{python}", "tests/check.py"],
                             "case_report": {"format": "ark-json", "required_cases": ["batch-output"]}}]
        policy["requirements"] = {"REQ-BATCH-001": {"type": "automated", "checks": ["business"]}}
        policy["performance_contracts"] = {"batch-budget": AGREEMENT}
        json_file(self.root / ".ai/policy.json", policy)
        self.ark("old-inventory", "baseline", "inventory", codes=(2,))
        review_sources = ("service/batch.py", "service/collect.py", *self.change_scope)
        review_evidence = "\n".join(f"{path}:L1" for path in review_sources)
        self.write("docs/baseline/modules/batch.md", f"""# Batch
## Purpose
Return the ordered digest results.
## Flow
Each input produces one result.
## State and failure
The configuration sets the number of digest passes.
## Evidence
{review_evidence}
## Gaps
The Marketplace kernel does not provide performance measurements.
""")
        self.ark("old-baseline-review", "baseline", "review", "--document", "docs/baseline/modules/batch.md",
                 "--files", *review_sources, "--reviewer", "fixture")
        self.write("docs/transition.md", "# Batch transition\nReview costs while preserving the existing result.\n")
        self.ark("old-baseline-retire", "baseline", "retire", "--document", "docs/baseline/modules/batch.md",
                 "--reviewer", "fixture", "--decision", "docs/transition.md")
        return self.commit("Freeze the public case and adopted batch budget")

    def old(self):
        base = self.seed()
        change = f"openspec/changes/{CHANGE}/"
        scope = ", ".join(f"`{path}`" for path in self.change_scope)
        self.write(change + "proposal.md", f"# Tune batch cost\nKind: maintenance\nScope: {scope}\nPreserves: ordered digests.\n")
        self.write(change + "design.md", "# Plan\nCompare digest cost and preserve its public output.\n")
        self.write(change + "tasks.md", "- [x] Run the fixed batch and compare observations.\n")
        json_file(self.root / (change + "behavior-plan.json"), {
            "cases": [{"id": "BATCH", "effect": "preserve", "source": "config/shared.json",
                       "expected": "Ordered outputs match the expected digest", "checks": ["business"],
                       "fixtures": ["tests/check.py"], "observations": {"business": ["batch-output"]}}],
        })
        self.ark("old-ready", "verify", "--phase", "ready", "--change", CHANGE, "--base", base)
        self.commit("Freeze the ordinary Change baseline")
        self.configure(3)
        mixed = self.delivery(self.ark("old-mixed-check", "check", "--base", base))
        assert mixed["status"] == "PASS" and "performance" not in mixed
        case = next(row for row in mixed["checks"] if row["name"] == "business")
        assert case["status"] == "PASS" and case["case_execution"]["status"] == "PASS"
        assert not list(self.run_path(mixed, "").glob("performance-*.json"))
        original = (self.root / "config/shared.json").read_bytes()
        policy = self.policy()
        collector = ["{python}", GATE, "{python}", "service/collect.py"]
        if self.collector_load_path != "fixtures/load.json":
            collector.append(self.collector_load_path)
        policy["checks"].append({"name": "measure", "argv": collector})
        json_file(self.root / ".ai/policy.json", policy)
        gate = self.out / "candidate/src/agent_repo_kit/assets/performance_gate.py"
        self.write(GATE, gate.read_bytes())
        legacy = self.ark("old-required-gate", "baseline", "verify", "--check", "measure", codes=(1,))
        measure = next(row for row in legacy["checks"] if row["name"] == "measure")
        assert measure["status"] == "FAIL" and measure["exit_code"] == 2
        assert "Upgrade the vendored Kit" in (self.root / measure["log"]).read_text()
        assert not list(self.run_path(legacy, "").glob("performance-*.json"))
        self.commit("Install the public compatibility guard as a project check", GATE, ".ai/policy.json", change)
        assert (self.root / "config/shared.json").read_bytes() == original
        self.write("README.md", b"# Synthetic batch\r\nUnsaved human draft.\r\n")
        self.write("scratch/human-notes.md", b"# Untracked human notes\r\n")
        guide = (self.root / "AGENTS.md").read_bytes()
        self.write("AGENTS.md", guide + b"\nHuman appendix kept across upgrade.\n")
        with (self.evidence / "old-status.txt").open("w") as stream:
            stream.write(self.git("status", "--short") + "\n")
        protected = ["README.md", "scratch/human-notes.md", "config/shared.json", AGREEMENT, "contracts/authority.md",
                     "openspec/specs/batch/spec.md", change + "verification.json", change + "verify-report.md"]
        archive = self.root / "openspec/changes/archive"
        protected.extend(path.relative_to(self.root).as_posix() for path in archive.rglob("*") if path.is_file())
        for run in (mixed, legacy):
            protected.extend(path.relative_to(self.root).as_posix() for path in self.run_path(run, "").rglob("*") if path.is_file())
        json_file(self.evidence / "old.json", {
            "comparison": base, "head": self.git("rev-parse", "HEAD"), "old_mixed_run_id": mixed["run_id"],
            "old_status": "PASS", "new_protocol_at_old_pass": "NOT_RUN", "old_required_gate": measure,
            "protected_sha256": snapshot(self.root, protected),
            "human_agents_sha256": [digest(raw) for raw in human_agents(self.root / "AGENTS.md")],
            "policy": self.policy(), "all_files": snapshot(self.root),
        })

    def sample(self, name, comparison, *, code, status, count):
        result = self.delivery(self.ark(name, "check", "--base", comparison, codes=(code,)))
        assert result["status"] == status
        business = next(row for row in result["checks"] if row["name"] == "business")
        assert business["status"] == business["case_execution"]["status"] == "PASS"
        row, = result["performance"]["contracts"]
        assert row["status"] == status and row["collector"]["exit_code"] == 0
        artifact = self.root / row["raw"]["path"]
        raw = json_read(artifact)
        assert file_digest(artifact) == row["raw"]["sha256"]
        assert raw["run_id"] == result["run_id"] and raw["samples"]["digest-operations"]["values"] == [count] * 3
        assert raw["guards"]["behavior"]["complete-output"] == [True] * 3
        if status == "PENDING":
            assert "Observed workload" in row["reason"]
        else:
            metric, = row["metrics"]
            assert metric["absolute"] == {"limit": 6, "value": count, "status": status}
        return {"run_id": result["run_id"], "performance": status, "sample_sha256": row["raw"]["sha256"],
                "samples": [count] * 3, "exit_code": code,
                "findings": [item["code"] for item in result["findings"]]}

    def candidate_controls(self, comparison, earlier):
        original_repo = self.root
        confirmed = self.evidence / "confirmed-original"
        self.git("worktree", "add", "--detach", str(confirmed), comparison)
        try:
            self.root = confirmed
            assert not self.git("status", "--porcelain") and not (confirmed / ".ai/runtime").exists()
            assert self.git("rev-parse", "HEAD") == comparison
            assert json_read(confirmed / "config/shared.json") == {"passes": 2, "profile": "fixed"}
            legacy = f"openspec/changes/{CHANGE}/baseline-anchor.json"
            assert file_digest(confirmed / legacy) == earlier["all_files"][legacy]
            preserved = confirmed / "docs/compat-evidence/compatibility/marketplace-ready-anchor.json"
            preserved.parent.mkdir(parents=True)
            (confirmed / legacy).rename(preserved)
            ready = self.ark("candidate-ready", "verify", "--phase", "ready", "--change", CHANGE, "--base", comparison)
            assert ready["status"] == "PASS"
            ready_ref = self.commit("Freeze candidate evidence on the confirmed original")
            cases = (("over-budget", 3, "fixed", 1, "FAIL", 9),
                     ("incomparable", 2, "alternate", 2, "PENDING", 6),
                     ("within-budget", 1, "fixed", 0, "PASS", 3))
            results = {}
            for name, passes, profile, code, status, count in cases:
                self.configure(passes, profile)
                results[name] = self.sample(f"candidate-{name}", comparison, code=code, status=status, count=count)
                assert "baseline-anchor" not in results[name]["findings"]
            delivery = self.ark("performance-skill-delivery", "verify", "--phase", "delivery", "--change", CHANGE,
                                "--base", comparison)
            row, = delivery["performance"]["contracts"]
            raw = json_read(confirmed / row["raw"]["path"])
            assert delivery["performance"]["status"] == "PASS" and raw["samples"]["digest-operations"]["values"] == [3] * 3
            assert file_digest(preserved) == earlier["all_files"][legacy]
            docs = self.evidence / "docs-control"
            self.git("worktree", "add", "--detach", str(docs), ready_ref)
            self.root = docs
            self.write("README.md", "# Unrelated copy edit\n")
            unrelated = self.ark("candidate-docs-control", "check", "--base", ready_ref)
            assert unrelated["executed_check_count"] == 0 and not any("performance" in row for row in unrelated["changes"])
            assert not list(docs.glob(".ai/runtime/runs/**/performance-*.json"))
        finally:
            self.root = original_repo
        return results, ready_ref, delivery["run_id"]

    def upgraded(self):
        earlier = json_read(self.evidence / "old.json")
        assert earlier["all_files"] == snapshot(self.root), "Restore the exact pre-upgrade checkpoint"
        assert earlier["head"] == self.git("rev-parse", "HEAD")
        original = (self.root / ENGINE).read_bytes()
        self.write(ENGINE, original + b"\n# Human conflict control.\n")
        before = snapshot(self.root)
        conflict = self.install("candidate", "upgrade-managed-conflict", upgrade=True, codes=(1,))
        assert "Managed-file conflict" in conflict["error"] and "hack/ai/ark.py" in conflict["error"]
        assert snapshot(self.root) == before
        json_file(self.evidence / "conflict-unchanged.json", before)
        self.write(ENGINE, original)
        self.install("candidate", "explicit-upgrade", upgrade=True)
        repeated_before = snapshot(self.root)
        repeat = self.install("candidate", "repeat-upgrade", upgrade=True)
        repeated_after = snapshot(self.root)
        changed_by_repeat = {path for path in repeated_before.keys() | repeated_after.keys()
                             if repeated_before.get(path) != repeated_after.get(path)}
        # The public initializer refreshes its dated setup report outside the managed change list.
        assert repeat["changed"] == [] and changed_by_repeat <= {".ai/init-report.json"}
        for path, sha in earlier["protected_sha256"].items():
            assert file_digest(self.root / path) == sha, path
        assert [digest(raw) for raw in human_agents(self.root / "AGENTS.md")] == earlier["human_agents_sha256"]
        assert self.policy() == earlier["policy"]
        self.identity("candidate")
        self.native("candidate-spec-strict", "validate", "batch", "--type", "spec", "--strict", "--no-interactive")
        before = earlier["all_files"]
        paths = sorted(path for path in before.keys() | repeated_after.keys()
                       if before.get(path) != repeated_after.get(path))
        comparison = self.commit("Freeze only the explicit Kit upgrade", *paths)
        assert json_read(self.root / "config/shared.json") == {"passes": 3, "profile": "fixed"}
        immediately = self.sample("candidate-same-old-input", comparison, code=1, status="FAIL", count=9)
        results, ready_ref, skill_run = self.candidate_controls(comparison, earlier)
        for path, sha in earlier["protected_sha256"].items():
            if path.startswith(".ai/runtime/"):
                assert file_digest(self.root / path) == sha, path
        json_file(self.evidence / "qualification.json", {
            "old_pass_scope": "Observed business case only", "new_protocol_on_old_pass": "NOT_RUN",
            "candidate_comparison": comparison, "established_contract_sha256": file_digest(self.root / AGREEMENT),
            "same_old_input_after_upgrade": immediately, "candidate_ready_commit": ready_ref,
            "ordinary_change": results, "skill_workflow_delivery": skill_run, "unrelated_samples": 0,
            "managed_conflict_preserved": True, "repeat_upgrade_changed": [], "original_files_preserved_at_upgrade": earlier["protected_sha256"],
            "repeat_setup_report_refresh": sorted(changed_by_repeat),
        })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["old", "upgrade"])
    parser.add_argument("output", type=Path)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--openspec", type=Path, required=True)
    args = parser.parse_args()
    root = args.output.resolve()
    if args.stage == "old":
        root.mkdir(parents=True)
    native = args.openspec.absolute()
    cmd = Commands(root / "setup", native)
    assert cmd.run("openspec-version-" + args.stage, root, native, "--version") == "2.0.0"
    commit = subprocess.check_output(["git", "rev-parse", args.candidate + "^{commit}"], cwd=KIT, text=True).strip()
    assert commit == args.candidate
    if args.stage == "old":
        distributions(root, commit, cmd)
    else:
        assert json_read(root / "distributions.json")["candidate"]["revision"] == commit
    for provider in ("skill", "wheel"):
        fixture = Consumer(root, provider, native)
        if args.stage == "old":
            fixture.old()
        else:
            fixture.upgraded()
        print(provider, args.stage, "evidence recorded", flush=True)


if __name__ == "__main__":
    main()
