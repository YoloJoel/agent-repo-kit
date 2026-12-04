"""Qualify REQ-WORKFLOW-013 from an installed Skill to a newer Skill or wheel."""

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
from zipfile import ZipFile

from qualify_catalog_delivery import Rehearsal, digest, save, write

OLD = "ed21df0fa4ec8c8f4e177bb67cd83b999217fdad"
CURRENT = "f70e2d7cfc02e0098364038818bd4d1f46da8055"
WHEEL_SOURCE = "6a47c6c82674ae8650db6be72d3c55e043ead56b"
OLD_ENGINE = "33ecf46319adbe46df4dbd443104bdf1c146a7cfc65956c0ee05dc3334ba5d46"
CURRENT_ENGINE = "358b8f3c638cfe54eb6fe65fbc66371f1c7138c74d8b0e36c51ba31cf862a0d9"
ENGINE = "hack/ai/ark.py"
POLICY = ".ai/policy.json"
CHECK = "verify-subscriber-contract"
PUBLISHER = "manual/publisher.md"
SUBSCRIBER = "manual/subscriber.md"
DOC_WORKER = "native/verify_docs.py"
VALID = b"event-order: stable\n"
DRIFT = b"event-order: reversed\n"
ALIGNED = b"event-order: documented-stable\n"

BUSINESS = '''import json
import os
from pathlib import Path

from service import event_order

assert event_order() == ["created", "confirmed"]
print("baseline-business: created, confirmed")
Path(os.environ["ARK_CASE_REPORT"]).write_text(json.dumps({
    "schema_version": 1, "run_id": os.environ["ARK_RUN_ID"],
    "cases": [{"id": "preserved-event-order", "status": "PASS"}],
}))
'''

DOCUMENT = '''import json
import os
from pathlib import Path

publisher = Path("manual/publisher.md").read_text(encoding="utf-8")
subscriber = Path("manual/subscriber.md").read_text(encoding="utf-8")
run = os.environ["ARK_RUN_ID"]
event = {"run_id": run, "publisher": publisher.strip(), "subscriber": subscriber.strip()}
with Path(os.environ["QUALIFICATION_DOC_EXECUTIONS"]).open("a", encoding="utf-8") as output:
    output.write(json.dumps(event) + "\\n")
print(json.dumps(event), flush=True)
raise SystemExit(0 if publisher == subscriber else 1)
'''


class DocumentUpgrade(Rehearsal):
    def install_skill(self, role, revision, expected):
        self.git(self.kit, "rev-parse", revision)
        source = self.work / f"{role}-source"
        source.mkdir()
        archive = self.work / f"{role}-skills.tar"
        self.run(f"{role}-skill-export", self.kit, "git", "archive", "--output", archive, revision, "skills")
        self.run(f"{role}-skill-extract", source, "tar", "-xf", archive)
        target = self.work / f"{role}-installed"
        target.mkdir()
        self.run(f"{role}-skill-install", target, "npx", "skills@1.8.1", "add", source,
                 "--skill", "*", "-a", "codex", "--copy", "--yes")
        skills = target / ".agents/skills"
        assert not skills.is_symlink()
        files = self.git(self.kit, "ls-tree", "-r", "--name-only", revision, "skills").splitlines()
        installed = {path.relative_to(skills).as_posix(): path for path in skills.rglob("*") if path.is_file()}
        assert installed.keys() == {name.removeprefix("skills/") for name in files}
        for name in files:
            target_file = installed[name.removeprefix("skills/")]
            assert not target_file.is_symlink()
            assert target_file.read_bytes() == (source / name).read_bytes()
        engine = skills / "initialize-repo/scripts/engine.py"
        assert digest(engine.read_bytes()) == expected
        return skills / "initialize-repo/scripts/initialize.py", {
            "kit_commit": revision, "kernel_sha256": expected,
            "installed_skill_sha256": {name: digest(path.read_bytes()) for name, path in installed.items()},
        }

    def init(self, root, role, helper, expected, *, upgrade=False):
        flags = ["--upgrade"] if upgrade else ["--mode", "existing"]
        process = self.run(f"{role}-initialize", root, sys.executable, helper, ".",
                           "--agents", "codex", "--no-hooks", "--ci", "none", *flags)
        receipt = json.loads(process.stdout)
        assert receipt["entry"] == "installed-skill" and receipt["status"] == "PASS"
        assert digest((root / ENGINE).read_bytes()) == expected
        version = self.run(f"{role}-version", root, *self.skill_ark, "--version").stdout.strip().decode()
        assert version == receipt["kit_version"] == "0.4.0-rc.13"
        return version

    def commit(self, root, message):
        self.git(root, "add", "-A")
        self.git(root, "commit", "-qm", message)
        return self.git(root, "rev-parse", "HEAD")

    def old_history(self, root):
        _, report = self.ark("old-baseline-business", root, self.skill_ark, "baseline", "verify")
        assert report["status"] == "PASS" and report["phase"] == "baseline" and report["change"] is None
        check, = report["checks"]
        assert check["name"] == "baseline-business" and check["exit_code"] == 0
        observed = check["case_execution"]
        assert observed["cases"] == [{"id": "preserved-event-order", "status": "PASS"}]
        raw_cases = (root / observed["report"]).read_bytes()
        assert json.loads(raw_cases)["run_id"] == report["run_id"] and observed["executed"] == 1
        assert digest(raw_cases) == observed["sha256"]
        log = (root / check["log"]).read_bytes()
        assert b"baseline-business: created, confirmed" in log and digest(log) == check["log_sha256"]
        assert report["inputs"]["binding"] == "UNCHANGED_DURING_RUN"
        assert digest((root / report["inputs"]["path"]).read_bytes()) == report["inputs"]["sha256"]
        result = root / report["result"]
        assert json.loads(result.read_bytes()) == report and result.parent.name == report["run_id"]
        shutil.copytree(result.parent, self.out / "historical-run")
        return report, {p.relative_to(root).as_posix(): digest(p.read_bytes())
                        for p in result.parent.iterdir() if p.is_file()}

    def doc_check(self, root, label, base, ledger, *, expected, command=None):
        code, report = self.ark(label, root, command or self.skill_ark, "check", "--base", base, code=None)
        rows = report.get("document_checks", [])
        events = [json.loads(line) for line in ledger.read_text().splitlines()] if ledger.exists() else []
        if expected == "NOT_RUN":
            assert (report["status"], code) == ("PASS", 0)
            assert not rows and report["executed_check_count"] == 0 and not events
            return {"raw_status": report["status"], "exit_code": code, "new_obligation": "NOT_RUN",
                    "reason": "No current bound document check or worker execution."}
        wanted = int(expected == "FAIL")
        assert (report["status"], code) == (expected, wanted)
        row, = rows
        bound, = row["runs"]
        paths = [SUBSCRIBER] if wanted else [PUBLISHER, SUBSCRIBER]
        assert row["required"] and row["name"] == CHECK and row["matched_paths"] == paths
        assert row["base"] == row["comparison"] == row["inputs"]["comparison"] == base
        assert row["inputs"]["candidate"] == base and not row["inputs"]["index_divergent_paths"]
        for name in (PUBLISHER, SUBSCRIBER, DOC_WORKER, POLICY):
            assert row["inputs"]["files"][name]["sha256"] == digest((root / name).read_bytes())
        assert row["status"] == bound["status"] == expected and row["exit_code"] == bound["exit_code"] == wanted
        assert report["executed_check_count"] == 0 and report["business_checks_executed"] is False
        assert not report["document_check_findings"]
        assert row["run_id"] == bound["run_id"] and row["input_sha256"] == bound["input_sha256"]
        assert digest((json.dumps(row["inputs"], ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()) == row["input_sha256"]
        log = root / row["log"]
        assert log.parent.name == row["run_id"] and digest(log.read_bytes()) == row["log_sha256"]
        event = {"run_id": row["run_id"], "publisher": (VALID if wanted else ALIGNED).decode().strip(),
                 "subscriber": (DRIFT if wanted else ALIGNED).decode().strip()}
        assert json.loads(log.read_text()) == event == events[-1]
        assert len(events) == (1 if wanted else 2)
        shutil.copytree(log.parent, self.out / label)
        return {"raw_status": report["status"], "exit_code": code, "new_obligation": row["status"],
                "run_id": row["run_id"], "input_sha256": row["input_sha256"],
                "log_sha256": row["log_sha256"], "event": event}

    def check_prerequisites(self, revision):
        pin = json.loads(self.kit_bytes(revision, ".claude-plugin/marketplace.json"))
        assert pin["plugins"][0]["source"]["sha"] == OLD
        assert self.run("native-version", self.work, self.native, "--version").stdout.strip() == b"2.0.0"

    def prepare_consumer(self, old_helper, old_identity):
        root = self.work / "consumer"
        root.mkdir()
        self.git(root, "init", "-b", "fixture")
        write(root / "service.py", 'def event_order():\n    return ["created", "confirmed"]\n')
        write(root / "tests/__init__.py", b"")
        write(root / "tests/check_order.py", BUSINESS)
        write(root / PUBLISHER, VALID)
        write(root / SUBSCRIBER, VALID)
        write(root / "AGENTS.md", "# Human project instructions\n\nKeep the public event ordering stable.\n")
        old_identity["installed_version"] = self.init(root, "old", old_helper, OLD_ENGINE)
        policy = json.loads((root / POLICY).read_bytes())
        policy["source_paths"] = ["service.py"]
        policy["checks"] = [{"name": "baseline-business", "required": True,
                             "argv": ["{python}", "-m", "tests.check_order"],
                             "case_report": {"format": "ark-json", "required_cases": ["preserved-event-order"]}}]
        save(root / POLICY, policy)
        historical_base = self.commit(root, "Prepare public consumer on released Skill")
        history, history_bytes = self.old_history(root)
        assert history["source_ref"] == historical_base
        return root, history, history_bytes, historical_base

    def register_document_check(self, root):
        write(root / DOC_WORKER, DOCUMENT)
        policy = json.loads((root / POLICY).read_bytes())
        policy["checks"].append({"name": CHECK, "required": True, "phases": ["delivery"],
                                 "argv": ["{python}", DOC_WORKER], "also_on_paths": [PUBLISHER, SUBSCRIBER]})
        save(root / POLICY, policy)

    def exercise(self):
        self.check_prerequisites(CURRENT)
        old_helper, old_identity = self.install_skill("old", OLD, OLD_ENGINE)
        current_helper, current_identity = self.install_skill("current", CURRENT, CURRENT_ENGINE)
        root, history, history_bytes, historical_base = self.prepare_consumer(old_helper, old_identity)
        self.register_document_check(root)
        base = self.commit(root, "Review the explicit subscriber path and required native command")
        write(root / SUBSCRIBER, DRIFT)
        ledger = self.out / "document-executions.jsonl"
        self.env["QUALIFICATION_DOC_EXECUTIONS"] = str(ledger)
        old = self.doc_check(root, "old-after-adoption", base, ledger, expected="NOT_RUN")

        protected = {name: (root / name).read_bytes()
                     for name in ("service.py", "tests/check_order.py", PUBLISHER, SUBSCRIBER, POLICY, DOC_WORKER)}
        current_identity["installed_version"] = self.init(root, "current", current_helper, CURRENT_ENGINE, upgrade=True)
        assert all((root / name).read_bytes() == raw for name, raw in protected.items())
        assert self.git(root, "rev-parse", "HEAD") == base and not self.git(root, "remote")
        assert all(digest((root / name).read_bytes()) == sha for name, sha in history_bytes.items())
        assert json.loads((root / history["result"]).read_bytes()) == history
        current_negative = self.doc_check(root, "current-same-drift", base, ledger, expected="FAIL")

        # A legitimate edit still matches the registered path and makes a second current execution necessary.
        write(root / PUBLISHER, ALIGNED)
        write(root / SUBSCRIBER, ALIGNED)
        positive = self.doc_check(root, "current-aligned-documents", base, ledger, expected="PASS")
        assert positive["run_id"] != current_negative["run_id"] != history["run_id"]
        assert positive["run_id"] != history["run_id"]
        assert positive["input_sha256"] != current_negative["input_sha256"]
        assert all(digest((root / name).read_bytes()) == sha for name, sha in history_bytes.items())
        assert self.git(root, "rev-parse", "HEAD") == base and not self.git(root, "remote")
        self.git(root, "bundle", "create", str(self.out / "synthetic-base.bundle"), "fixture")
        save(self.out / "qualification.json", {
            "requirement": "REQ-WORKFLOW-013", "old_install": old_identity, "current_install": current_identity,
            "consumer_base": base, "history_base": historical_base,
            "original_business": {"status": history["status"], "exit_code": 0, "run_id": history["run_id"],
                                  "inputs_sha256": history["inputs"]["sha256"], "files": history_bytes},
            "old_new_obligation": old, "current_negative": current_negative, "current_positive": positive,
        })


class WheelUpgrade(DocumentUpgrade):
    def install_wheel(self):
        source = self.work / "wheel-source"
        source.mkdir()
        archive = self.work / "wheel-source.tar"
        self.run("wheel-export", self.kit, "git", "archive", "--output", archive, WHEEL_SOURCE)
        self.run("wheel-extract", source, "tar", "-xf", archive)
        dist = self.work / "dist"
        dist.mkdir()
        self.env.update(PIP_CONFIG_FILE=os.devnull, SOURCE_DATE_EPOCH=self.git(
            self.kit, "show", "-s", "--format=%ct", WHEEL_SOURCE))
        self.run("wheel-build", source, sys.executable, "-m", "pip", "--disable-pip-version-check", "wheel",
                 "--no-index", "--no-deps", "--no-build-isolation", "--no-cache-dir", "--wheel-dir", dist, ".")
        wheel, = dist.glob("*.whl")
        self.run("wheel-venv", self.work, sys.executable, "-m", "venv", self.wheel_ark.parent.parent)
        python = self.wheel_ark.with_name("python")
        self.run("wheel-install", self.work, python, "-m", "pip", "--disable-pip-version-check", "install",
                 "--no-index", "--no-deps", wheel)
        probe = ("import importlib.metadata as metadata, json, sys; from pathlib import Path; "
                 "from agent_repo_kit import core; p = Path(core.__file__); "
                 "assert sys.prefix != sys.base_prefix and p.is_relative_to(sys.prefix); "
                 "print(json.dumps(dict(import_path=str(p), version=core.VERSION, "
                 "distribution=metadata.version('agent-repo-kit'))))")
        identity = json.loads(self.run("wheel-import", self.work, python, "-I", "-c", probe).stdout)
        core = self.kit_bytes(WHEEL_SOURCE, "src/agent_repo_kit/core.py")
        with ZipFile(wheel) as package:
            assert package.read("agent_repo_kit/core.py") == core
        assert Path(identity["import_path"]).read_bytes() == core and digest(core) == CURRENT_ENGINE
        version = self.run("wheel-version", self.work, self.wheel_ark, "--version").stdout.strip().decode()
        assert identity["version"] == version == "0.4.0-rc.13" and identity["distribution"] == "0.4.0rc13"
        return {**identity, "kit_commit": WHEEL_SOURCE, "wheel": wheel.name, "wheel_bytes": wheel.stat().st_size,
                "wheel_sha256": digest(wheel.read_bytes()), "kernel_sha256": digest(core)}

    def register_index_control(self, root):
        write(root / "openspec/specs/event-order/spec.md", """# Event order

## Purpose
Keep the subscriber's documented event order consistent with the publisher.

## Requirements

### Requirement: REQ-ORDER-001 Stable business order

Verification: automated

The service SHALL emit created before confirmed.

#### Scenario: Event order is read
- WHEN the event order is read
- THEN it lists created before confirmed

### Requirement: REQ-ORDER-002 Matching subscriber contract

Verification: automated

The subscriber contract SHALL document the same event order as the publisher contract.

#### Scenario: The contract changes
- WHEN a maintainer edits either registered document
- THEN the required contract command verifies that their contents agree
""")
        policy = json.loads((root / POLICY).read_bytes())
        policy["test_paths"].append(DOC_WORKER)
        policy["requirements"] = {"REQ-ORDER-001": {"type": "automated", "checks": ["baseline-business"]},
                                  "REQ-ORDER-002": {"type": "automated", "checks": [CHECK]}}
        save(root / POLICY, policy)
        module = "docs/baseline/modules/service.md"
        write(root / module, "# Event service\n\n## Purpose\nProvide stable event order.\n"
              "## Flow\nReturn created before confirmed.\n## State and failure\nThe order is fixed.\n"
              "## Evidence\nservice.py:L1\n## Gaps\nNone in this fixture.\n")
        self.ark("review-existing-source", root, self.skill_ark, "baseline", "review", "--document", module,
                 "--files", "service.py", "--reviewer", "fixture reviewer")
        document = "docs/baseline/capabilities.json"
        save(root / document, {"capabilities": [{"id": "event-order", "kind": "business", "status": "specified",
             "purpose": "Preserve event ordering and keep its published contract aligned.",
             "requirements": ["REQ-ORDER-001", "REQ-ORDER-002"], "sources": ["service.py"]}]})
        _, report = self.ark("review-index-map", root, self.skill_ark, "baseline", "coverage-record",
                             "--document", document, "--reviewer", "fixture reviewer", code=None)
        assert report["status"] == "PASS"
        return document

    def wheel_init(self, label, root, *, code=0):
        _, result = self.ark(label, root, [self.wheel_ark], "init", "--upgrade", code=code)
        return result

    def exercise(self):
        self.check_prerequisites(WHEEL_SOURCE)
        old_helper, old_identity = self.install_skill("old", OLD, OLD_ENGINE)
        root, history, history_bytes, historical_base = self.prepare_consumer(old_helper, old_identity)
        wheel = self.install_wheel()
        self.register_document_check(root)
        document = self.register_index_control(root)
        base = self.commit(root, "Review required subscriber command and capability map")
        write(root / SUBSCRIBER, DRIFT)
        ledger = self.out / "document-executions.jsonl"
        self.env["QUALIFICATION_DOC_EXECUTIONS"] = str(ledger)
        old = self.doc_check(root, "old-after-adoption", base, ledger, expected="NOT_RUN")

        rejected = self.work / "modified-engine"
        shutil.copytree(root, rejected)
        write(rejected / ENGINE, (rejected / ENGINE).read_bytes() + b"\n# Fixture owner edit\n")

        def snapshot(directory):
            return {p.relative_to(directory).as_posix(): digest(p.read_bytes())
                    for p in directory.rglob("*") if p.is_file()}

        before = snapshot(rejected)
        error = self.wheel_init("modified-engine-upgrade", rejected, code=1)
        after = snapshot(rejected)
        save(self.out / "modified-engine-file-digests.json", {"before": before, "after": after})
        assert error["error"] == f"Managed-file conflict at {ENGINE}; preserve/merge it before retrying."
        assert before == after and not ledger.exists()

        protected = {name: (root / name).read_bytes() for name in
                     ("service.py", "tests/check_order.py", PUBLISHER, SUBSCRIBER, POLICY, DOC_WORKER, document,
                      ".ai/capability-coverage-review.json")}
        assert digest((root / ENGINE).read_bytes()) == OLD_ENGINE
        result = self.wheel_init("wheel-upgrade", root)
        assert result["status"] == "PASS" and result["kit_version"] == wheel["version"]
        assert digest((root / ENGINE).read_bytes()) == wheel["kernel_sha256"]
        assert json.loads((root / ".ai/manifest.json").read_bytes())["files"][ENGINE] == wheel["kernel_sha256"]
        assert all((root / name).read_bytes() == raw for name, raw in protected.items())
        assert all(digest((root / name).read_bytes()) == sha for name, sha in history_bytes.items())
        assert self.git(root, "rev-parse", "HEAD") == base and not self.git(root, "remote")
        assert self.git(root, "status", "--porcelain", "--", SUBSCRIBER) == f"M {SUBSCRIBER}"

        wheel_ark = [self.wheel_ark]
        snapshot_before = snapshot(root)
        index_code, index = self.ark("before-document-run-index", root, wheel_ark, "baseline", "capability-index",
                                     "--base", base, code=None)
        row, = index["rows"]
        assert index["map"]["reviewed_bytes_current"] and row["id"] == "event-order" and not index["changed"]
        assert row["candidate"]["status"] in {"PENDING", "STALE"}
        assert row["candidate"]["run_id"] == history["run_id"] and not row["candidate"]["full_inputs_current"]
        assert row["missing_requirement_mappings"] == ["REQ-ORDER-002"] and row["latest_execution"] is None
        assert snapshot(root) == snapshot_before and not ledger.exists()

        negative = self.doc_check(root, "wheel-same-drift", base, ledger, expected="FAIL", command=wheel_ark)
        # Correct both documents so the same registered command is still required against the fixed base.
        write(root / PUBLISHER, ALIGNED)
        write(root / SUBSCRIBER, ALIGNED)
        positive = self.doc_check(root, "wheel-aligned-documents", base, ledger, expected="PASS", command=wheel_ark)
        assert len({negative["run_id"], positive["run_id"], history["run_id"]}) == 3
        assert negative["input_sha256"] != positive["input_sha256"]
        assert all(digest((root / name).read_bytes()) == sha for name, sha in history_bytes.items())
        assert json.loads((root / history["result"]).read_bytes()) == history
        self.git(root, "bundle", "create", str(self.out / "synthetic-base.bundle"), "fixture")
        save(self.out / "qualification.json", {
            "requirement": "REQ-WORKFLOW-013", "old_install": old_identity, "wheel_install": wheel,
            "consumer_base": base, "history_base": historical_base,
            "old_business": {"status": "PASS", "exit_code": 0, "run_id": history["run_id"],
                             "input_sha256": history["inputs"]["sha256"], "files": history_bytes},
            "old_new_obligation": {**old, "worker_executions": 0},
            "modified_engine": {"exit_code": 1, "error": error["error"], "unchanged_files": len(before),
                                "sha256": before[ENGINE]},
            "wheel_upgrade": {"exit_code": 0, "unchanged_inputs": {name: digest(raw) for name, raw in protected.items()}},
            "precheck_index": {"exit_code": index_code, "status": index["status"], "candidate": row["candidate"],
                               "missing_requirement_mappings": row["missing_requirement_mappings"]},
            "wheel_negative": {**negative, "worker_executions": 1, "business_executions": 0},
            "wheel_positive": {**positive, "worker_executions": 1, "business_executions": 0},
        })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--openspec", type=Path, required=True)
    parser.add_argument("--npm-cache", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--target", choices=("skill", "wheel"), default="skill")
    args = parser.parse_args()
    experiment = WheelUpgrade if args.target == "wheel" else DocumentUpgrade
    experiment(args).exercise()


if __name__ == "__main__":
    main()
