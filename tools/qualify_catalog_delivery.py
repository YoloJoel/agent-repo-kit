"""Replay the public #10 Catalog through both local, installed delivery paths."""

import argparse
import hashlib
import json
import os
import platform
from pathlib import Path
import re
import shutil
import subprocess
import sys

KIT = "637edb35ba7b3f0c7799d1a5719d0a71d58461fe"
ORIGIN = "bd49e8de698db920136359060df3a99bfeed995e"
RECEIPT = "docs/evidence/baseline-spec-use.json"
SHA = "053eea73bdb5851fea3b4a6c8ba6f0fb6acf764885ab08c8d6fdc1807e8e0372"
SPEC = "openspec/specs/catalog/spec.md"
CONTRACT = "docs/baseline/contracts/catalog.md"
POLICY = ".ai/policy.json"
CHANGE = "verify-public-catalog"
PLAN = f"openspec/changes/{CHANGE}"
TEST = "tests/catalog_cases.py"
CASES = (
    ("test_empty_and_instance_isolation",),
    ("test_invalid_keys_are_rejected_without_mutation", "test_new_text_and_space_accept_real_values",
     "test_equal_repeat_preserves_original_identity", "test_conflict_raises_and_leaves_record_unchanged"),
    ("test_get_returns_original_and_observes_value_mutation", "test_missing_keys_raise_and_do_not_insert"),
    ("test_keys_are_sorted_independent_lists",),
)
CLAUSES = (
    "A new catalog MUST start empty and isolate its records per instance.",
    "Catalog.put MUST enforce key validation, insertion, equality and conflict outcomes.",
    "Catalog.get MUST preserve object identity and raise KeyError for an absent key.",
    "Catalog.keys MUST return an independent sorted list.",
)
REQS = [f"REQ-CATALOG-{n:03}" for n in range(1, 5)]
CHECKS = [f"catalog-{n:03}" for n in range(1, 5)]
WORKER_CASES = [[f"tests.catalog_cases.Catalog{n:03}.{case}" for case in cases]
                for n, cases in enumerate(CASES, start=1)]
FAILED_CASE = WORKER_CASES[1][2]


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def write(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw.encode("utf-8") if isinstance(raw, str) else raw)


def save(path, value):
    write(path, json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n")


class Rehearsal:
    kit_revision = KIT

    def __init__(self, args):
        self.kit = args.kit.resolve()
        self.native = args.openspec.absolute()
        self.work = args.work.resolve()
        self.work.mkdir()
        self.out = self.work / "evidence"
        self.out.mkdir()
        self.env = {key: os.environ[key] for key in ("PATH", "LANG", "LC_ALL", "TZ") if key in os.environ}
        home = self.work / "home"
        home.mkdir()
        user_npmrc = self.work / "user.npmrc"
        global_npmrc = self.work / "global.npmrc"
        user_npmrc.touch()
        global_npmrc.touch()
        self.env.update(HOME=str(home), NO_COLOR="1", OPENSPEC_TELEMETRY="0",
                        DISABLE_TELEMETRY="1", PYTHONDONTWRITEBYTECODE="1",
                        GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_AUTHOR_NAME="Catalog fixture", GIT_AUTHOR_EMAIL="fixture@example.invalid",
                        GIT_COMMITTER_NAME="Catalog fixture", GIT_COMMITTER_EMAIL="fixture@example.invalid",
                        npm_config_offline="true", npm_config_cache=str(self.work / "npm-cache"),
                        npm_config_userconfig=str(user_npmrc), npm_config_globalconfig=str(global_npmrc),
                        npm_config_registry="https://registry.npmjs.org", npm_config_update_notifier="false")
        shutil.copytree(args.npm_cache, self.work / "npm-cache")
        self.wheel_ark = self.work / "venv/bin/ark"
        self.skill_ark = [sys.executable, "hack/ai/ark.py"]
        self.commands = 0

    def run(self, label, directory, *argv, code=0):
        self.commands += 1
        argv = [str(arg) for arg in argv]
        result = subprocess.run(argv, cwd=directory, env=self.env, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=120, check=False)
        path = self.out / "commands" / f"{self.commands:03}-{label}"
        save(path.with_suffix(".json"), {"argv": argv, "cwd": str(directory), "exit_code": result.returncode})
        write(path.with_suffix(".stdout"), result.stdout)
        write(path.with_suffix(".stderr"), result.stderr)
        if code is not None and result.returncode != code:
            raise RuntimeError(f"{label}: exit {result.returncode}, expected {code}; see {path}")
        return result

    def ark(self, name, root, command, *args, code=0):
        result = self.run(name, root, *command, "--repo", ".", *args, code=code)
        return result.returncode, json.loads(result.stdout)

    def git(self, root, *args):
        return self.run("git", root, "git", *args).stdout.strip().decode()

    def kit_bytes(self, revision, path):
        return self.run("kit-object", self.kit, "git", "show", f"{revision}:{path}").stdout

    def strict(self, root, label, kind):
        self.run("native-strict", root, self.native, "validate", label, "--type", kind,
                 "--strict", "--json", "--no-interactive")

    def prepare(self):
        assert self.git(self.kit, "rev-parse", self.kit_revision) == self.kit_revision
        assert self.run("native-version", self.work, self.native, "--version").stdout.strip() == b"2.0.0"
        frozen = self.kit_bytes(ORIGIN, RECEIPT)
        assert frozen == self.kit_bytes(self.kit_revision, RECEIPT)
        write(self.out / "frozen-original-receipt.json", frozen)
        doc = json.loads(frozen)
        historical = doc["parent_recheck"]
        assert historical["exit_code"] == 2 and historical["report"]["specification_status"] == "PASS"
        assert historical["report"]["verification_status"] == "PENDING"
        public = {path: value.encode("utf-8") for path, value in doc["model_artifacts"].items()}
        original = public["catalog.py"]
        assert (len(original), digest(original)) == (563, SHA)
        source = self.work / "skill-source"
        source.mkdir()
        archive = self.work / "skills.tar"
        self.run("skill-export", self.kit, "git", "archive", "--output", archive, self.kit_revision, "skills")
        self.run("skill-extract", source, "tar", "-xf", archive)
        installed = self.work / "skill-install"
        installed.mkdir()
        self.run("skill-install", installed, "npx", "skills@1.8.1", "add", source,
                 "--skill", "*", "-a", "codex", "--copy", "--yes")
        skill = installed / ".agents/skills/initialize-repo"
        assert skill.is_dir() and not skill.is_symlink()
        for path in ("SKILL.md", "scripts/initialize.py", "scripts/engine.py"):
            relative = f"skills/initialize-repo/{path}"
            assert (skill / path).read_bytes() == self.kit_bytes(self.kit_revision, relative)

        wheel_source = self.work / "wheel-source"
        wheel_source.mkdir()
        build_archive = self.work / "wheel-source.tar"
        self.run("wheel-export", self.kit, "git", "archive", "--output", build_archive, self.kit_revision)
        self.run("wheel-extract", wheel_source, "tar", "-xf", build_archive)
        dist = self.work / "dist"
        dist.mkdir()
        self.run("wheel-build", wheel_source, sys.executable, "-m", "pip", "--disable-pip-version-check",
                 "wheel", "--no-index", "--no-deps", "--no-build-isolation", "--wheel-dir", dist, ".")
        wheel, = dist.glob("*.whl")
        self.run("wheel-venv", self.work, sys.executable, "-m", "venv", self.wheel_ark.parent.parent)
        python = self.wheel_ark.with_name("python")
        self.run("wheel-install", self.work, python, "-m", "pip", "--disable-pip-version-check",
                 "install", "--no-index", "--no-deps", wheel)
        probe = ("import hashlib,importlib.metadata,json,sys;from pathlib import Path;"
                 "from agent_repo_kit import core;p=Path(core.__file__);"
                 "assert p.is_relative_to(sys.prefix);"
                 "print(json.dumps({'version':core.VERSION,'distribution':importlib.metadata.version('agent-repo-kit'),"
                 "'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}))")
        identity = json.loads(self.run("wheel-installed-identity", self.work, python, "-I", "-c", probe).stdout)
        core = self.kit_bytes(self.kit_revision, "src/agent_repo_kit/core.py")
        assert identity["sha256"] == digest(core)
        assert self.run("wheel-version", self.work, self.wheel_ark, "--version").stdout.decode().strip() == identity["version"]

        repo = self.work / "template"
        repo.mkdir()
        write(repo / "catalog.py", original)
        result = self.run("skill-initialize", repo, sys.executable, skill / "scripts/initialize.py",
                          ".", "--mode", "existing", "--agents", "codex", "--ci", "none", "--no-hooks")
        data = json.loads(result.stdout)
        assert data["status"] == "PASS" and data["entry"] == "installed-skill"
        assert (repo / "hack/ai/ark.py").read_bytes() == core
        self.run("native-init", repo, self.native, "init", "--tools", "none", "--no-animation", "--no-copilot-cloud")
        for path, raw in public.items():
            write(repo / path, raw)
        scope = json.loads((repo / POLICY).read_bytes())
        assert not scope["checks"] and not scope["requirements"]
        scope["source_paths"] = ["catalog.py"]
        save(repo / POLICY, scope)
        self.ark("baseline-inventory", repo, self.skill_ark, "baseline", "inventory", code=2)
        for kind, path in (("contract", CONTRACT), ("cases", "docs/baseline/cases/catalog.md"),
                           ("module", "docs/baseline/modules/catalog.md")):
            self.ark(f"register-{kind}", repo, self.skill_ark, "baseline", "register", "--kind", kind,
                     "--document", path, "--files", "catalog.py", "--reviewer", "Public fixture author")
        self.ark("promote-contract", repo, self.skill_ark, "baseline", "promote", "--document", CONTRACT,
                 "--requirements", *REQS, "--decision", "docs/baseline/preservation.md",
                 "--reviewer", "Public fixture author")
        derived, removed = re.subn(rb"(?m)^Source: catalog\.py:L[0-9]+-L[0-9]+\n", b"", public[SPEC])
        assert removed == 4
        spec = derived.decode().replace("## 范围", "## Purpose")
        for req, clause in zip(REQS, CLAUSES, strict=True):
            pattern = rf"(?m)(^### Requirement: {req} .*\n)"
            spec, count = re.subn(pattern, lambda m: m[1] + clause + "\n", spec)
            assert count == 1
        write(repo / SPEC, spec)
        self.strict(repo, "catalog", "spec")
        _, unmapped = self.ark("spec-no-mapping", repo, self.skill_ark, "baseline", "spec-status",
                               "--scope", "catalog.py", code=2)
        assert unmapped["specification_status"] == "PASS" and unmapped["verification_status"] == "PENDING"
        assert [item["message"].split()[0] for item in unmapped["findings"]] == REQS
        _, no_run = self.ark("baseline-no-mapping", repo, self.skill_ark, "baseline", "verify", code=2)
        assert no_run["status"] == "PENDING" and no_run["checks"] == []
        assert [item["code"] for item in no_run["findings"]] == ["baseline-verification-unconfigured"]
        unmapped_path = repo / no_run["result"]
        assert unmapped_path.parent.name == no_run["run_id"]
        assert json.loads(unmapped_path.read_bytes()) == no_run
        assert digest((repo / no_run["inputs"]["path"]).read_bytes()) == no_run["inputs"]["sha256"]
        shutil.copytree(unmapped_path.parent, self.out / "runs/baseline-unmapped")

        write(repo / "tests/__init__.py", b"")
        write(repo / TEST, (Path(__file__).parent / "fixtures/catalog-delivery/catalog_cases.py").read_bytes())
        for req, check, cases, index in zip(REQS, CHECKS, WORKER_CASES, range(1, 5), strict=True):
            scope["checks"].append({"name": check, "type": "command", "required": True,
                                   "phases": ["ready", "delivery"],
                                   "argv": ["{python}", "-m", "tests.catalog_cases", f"Catalog{index:03}"],
                                   "case_report": {"format": "ark-json", "required_cases": cases}})
            scope["requirements"][req] = {"type": "automated", "checks": [check]}
        save(repo / POLICY, scope)
        spec = spec.replace("案例与临时探针不是已建立的持续测试套件，Verification: automated 的映射尚缺失。",
                            "历史探针保留当时的范围。当前持久断言登记在 .ai/policy.json。")
        spec = spec.replace("自动化测试文件/required 检查映射 PENDING；本次探针 docs/baseline/execution.json。",
                            "历史临时探针见 docs/baseline/execution.json；当前持久断言见 tests/catalog_cases.py。")
        write(repo / SPEC, spec)
        _, mapped = self.ark("spec-mapped", repo, self.skill_ark, "baseline", "spec-status", "--scope", "catalog.py")
        assert mapped["specification_status"] == mapped["verification_status"] == "PASS"
        assert mapped["requirements"] == REQS
        self.git(repo, "init", "-b", "fixture")
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-m", "Freeze published Catalog and persistent characterization")
        base = self.git(repo, "rev-parse", "HEAD")
        assert not self.git(repo, "remote")
        bundle = self.out / "consumer-base.bundle"
        self.git(repo, "bundle", "create", str(bundle), "fixture")
        preserved = {path: digest(raw) for path, raw in public.items() if path != SPEC}
        assert all(digest((repo / path).read_bytes()) == sha for path, sha in preserved.items())
        save(self.out / "identity.json", {
            "kit_main": self.kit_revision, "kit_tree": self.git(self.kit, "rev-parse", f"{self.kit_revision}^{{tree}}"),
            "origin": ORIGIN, "public_receipt_sha256": digest(frozen), "catalog_sha256": SHA,
            "skill_version": data["kit_version"], "vendored_sha256": digest(core), "wheel": wheel.name,
            "wheel_sha256": digest(wheel.read_bytes()), "wheel_installed": identity,
            "native": "2.0.0", "native_sha256": digest(self.native.read_bytes()),
            "python": platform.python_version(), "platform": platform.platform(),
            "consumer_base": base, "preserved_sha256": preserved, "unmapped_run_id": no_run["run_id"],
        })
        return bundle, base, original, preserved

    def observe(self, root, route, command, phase, label, expected, base, source):
        code, report = self.ark(f"{route}-{label}", root, command, "verify", "--phase", phase,
                                "--change", CHANGE, "--base", base, code=None)
        run_id = report["run_id"]
        evidence = self.out / "runs" / route / label
        observed = root / ".ai/runtime/runs" / run_id
        assert observed.is_dir()
        shutil.copytree(observed, evidence)
        assert json.loads((evidence / "result.json").read_bytes()) == report
        assert report["phase"] == phase and report["change"] == CHANGE
        assert report["base"] == report["comparison_ref"] == report["source_ref"] == base
        assert digest((root / "catalog.py").read_bytes()) == source
        assert re.fullmatch(r"[a-f0-9]{64}", report["fingerprint"])
        assert len(report["checks"]) == 4 and [check["name"] for check in report["checks"]] == CHECKS
        expected_failure = expected == "FAIL"
        for check, required in zip(report["checks"], WORKER_CASES, strict=True):
            assert check["required"]
            log = (root / check["log"]).read_bytes()
            assert digest(log) == check["log_sha256"]
            cases = check["case_execution"]
            payload = (root / cases["report"]).read_bytes()
            assert digest(payload) == cases["sha256"]
            raw_cases = json.loads(payload)
            assert raw_cases["run_id"] == cases["run_id"] == run_id and raw_cases["cases"] == cases["cases"]
            assert set(cases["required"]) == set(required) and cases["executed"] == len(required)
            assert {row["id"]: row["status"] for row in cases["cases"]} == {
                name: "FAIL" if expected_failure and name == FAILED_CASE else "PASS" for name in required}
            fails = expected_failure and FAILED_CASE in required
            assert check["exit_code"] == int(fails)
            assert check["status"] == cases["status"] == ("FAIL" if fails else "PASS")
            if fails:
                assert b"AssertionError: True is not False" in log
        if (report["status"], code) != (expected, int(expected_failure)):
            raise RuntimeError(f"{route}/{label}: {report['status']}/{code}; see {evidence}")
        return {"run_id": run_id, "fingerprint": report["fingerprint"], "exit_code": code,
                "status": report["status"], "source_sha256": source, "source_ref": report["source_ref"],
                "checks": {item["name"]: item["status"] for item in report["checks"]},
                "findings": report["findings"]}

    def route(self, name, command, bundle, base, original, preserved):
        root = self.work / name
        root.mkdir()
        self.git(root, "init", "-b", "fixture")
        self.git(root, "fetch", str(bundle), "fixture")
        self.git(root, "reset", "--hard", "FETCH_HEAD")
        assert self.git(root, "rev-parse", "HEAD") == base and not self.git(root, "remote")
        assert not self.git(root, "status", "--porcelain")
        self.run("native-new-change", root, self.native, "new", "change", CHANGE, "--json")
        write(root / PLAN / "proposal.md", "# Why\nMake the published synchronous Catalog contract easier to replay.\n\n"
              "Kind: maintenance\nScope: `catalog.py`, `README.md`\nCurrent-Requirements: " + " ".join(REQS)
              + "\nPreserves: All Catalog outcomes, including False and identity on equal repeats.\n\n"
              "## What Changes\nSummarize the existing test-backed contract for consumers.\n\n"
              "## Capabilities\n### New Capabilities\nNone.\n### Modified Capabilities\n"
              "- catalog: Give an explicit example of key snapshot isolation.\n\n"
              "## Impact\nRepository README and Catalog scenario.\n")
        write(root / PLAN / "design.md", "# Design\nReuse the four required worker checks for the unchanged public contract.\n")
        tasks = root / PLAN / "tasks.md"
        write(tasks, "# Tasks\n- [ ] Document the preservation scope.\n")
        current = (root / SPEC).read_text(encoding="utf-8")
        last = current[current.index("### Requirement: REQ-CATALOG-004"):]
        write(root / PLAN / "specs/catalog/spec.md", "## MODIFIED Requirements\n\n" + last +
              "\n#### Scenario: Two returned snapshots\n"
              "- **WHEN** a caller retrieves two key lists and clears the first list\n"
              "- **THEN** the second list and the catalog's current keys retain their original sorted keys\n")
        save(root / PLAN / "behavior-plan.json", {"cases": [
            {"id": f"preserve-{i}", "effect": "preserve", "source": f"catalog.py:{lines}",
             "expected": clause, "checks": [check], "fixtures": [TEST], "observations": {check: cases}}
            for i, (lines, clause, check, cases) in enumerate(zip(
                ("L3-L4", "L6-L14", "L16-L17", "L19-L20"), CLAUSES, CHECKS, WORKER_CASES, strict=True), start=1)]})
        self.strict(root, CHANGE, "change")
        rows = {"ready": self.observe(root, name, command, "ready", "ready", "PASS", base, SHA)}
        tasks_raw = tasks.read_bytes()
        write(tasks, tasks_raw.replace(b"- [ ]", b"- [x]"))
        write(root / "README.md", "# Public Catalog fixture\n\n"
              "A new Catalog is empty. Equal repeats return False and keep the original value. "
              "Each keys() result is a fresh sorted list.\n")
        rows["normal"] = self.observe(root, name, command, "delivery", "normal", "PASS", base, SHA)
        before = self.git(root, "diff", "--", "catalog.py")
        assert not before and original.count(b"            return False\n") == 1
        mutant = original.replace(b"            return False\n", b"            return True\n")
        try:
            write(root / "catalog.py", mutant)
            write(self.out / f"{name}-control.diff", self.git(root, "diff", "--", "catalog.py") + "\n")
            rows["regression"] = self.observe(root, name, command, "delivery", "regression", "FAIL", base, digest(mutant))
        finally:
            write(root / "catalog.py", original)
        rows["restored"] = self.observe(root, name, command, "delivery", "restored", "PASS", base, SHA)
        assert not self.git(root, "diff", "--", "catalog.py")
        assert len({row["run_id"] for row in rows.values()}) == 4
        assert rows["normal"]["fingerprint"] == rows["restored"]["fingerprint"]
        assert rows["normal"]["fingerprint"] != rows["regression"]["fingerprint"]
        assert all(digest((root / path).read_bytes()) == sha for path, sha in preserved.items())
        paths = [path for path in (root / PLAN).rglob("*") if path.is_file()]
        for path in paths:
            write(self.out / "final-change" / name / path.relative_to(root / PLAN), path.read_bytes())
        save(self.out / f"{name}-matrix.json", rows)
        return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--openspec", type=Path, required=True, help="Path to native OpenSpec 2.0.0")
    parser.add_argument("--npm-cache", type=Path, required=True, help="Offline npm cache for npx skills@1.8.1")
    parser.add_argument("--work", type=Path, required=True, help="New scratch workspace")
    lab = Rehearsal(parser.parse_args())
    fixture = lab.prepare()
    skill = lab.route("skill", lab.skill_ark, *fixture)
    wheel = lab.route("wheel", [lab.wheel_ark], *fixture)
    for state in skill:
        assert skill[state]["fingerprint"] == wheel[state]["fingerprint"]
    print(json.dumps({"skill": skill, "wheel": wheel}, indent=2))


if __name__ == "__main__":
    main()
