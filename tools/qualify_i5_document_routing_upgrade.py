"""Qualify REQ-WORKFLOW-013 across two installed Skill kernels on one public fixture."""

import argparse
import json
from pathlib import Path
import shutil
import sys

from qualify_catalog_delivery import Rehearsal, digest, save, write

OLD = "ed21df0fa4ec8c8f4e177bb67cd83b999217fdad"
CURRENT = "f70e2d7cfc02e0098364038818bd4d1f46da8055"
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

    def doc_check(self, root, label, base, ledger, *, expected):
        code, report = self.ark(label, root, self.skill_ark, "check", "--base", base, code=None)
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

    def exercise(self):
        pin = json.loads(self.kit_bytes(CURRENT, ".claude-plugin/marketplace.json"))
        assert pin["plugins"][0]["source"]["sha"] == OLD
        assert self.run("native-version", self.work, self.native, "--version").stdout.strip() == b"2.0.0"
        old_helper, old_identity = self.install_skill("old", OLD, OLD_ENGINE)
        current_helper, current_identity = self.install_skill("current", CURRENT, CURRENT_ENGINE)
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

        write(root / DOC_WORKER, DOCUMENT)
        policy["checks"].append({"name": CHECK, "required": True, "phases": ["delivery"],
                                 "argv": ["{python}", DOC_WORKER], "also_on_paths": [PUBLISHER, SUBSCRIBER]})
        save(root / POLICY, policy)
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--openspec", type=Path, required=True)
    parser.add_argument("--npm-cache", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    DocumentUpgrade(parser.parse_args()).exercise()


if __name__ == "__main__":
    main()
