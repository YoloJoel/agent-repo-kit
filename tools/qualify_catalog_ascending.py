"""Replay the approved Catalog order correction in two disposable installed consumers."""

import argparse
import json
from pathlib import Path
import re
import shutil

from qualify_catalog_delivery import CHECKS, CLAUSES, POLICY, SHA, SPEC, TEST, WORKER_CASES, digest, save, write
from qualify_catalog_order_audit import AUDIT_ID, AUTHOR, DECISION_ID, ORIGIN, RECEIPT, OrderAudit, QUOTE, REQ
from qualify_catalog_order_audit import WORKER as OLD_WORKER

KIT = "6a16c49ec3b61ded9f6ba1efc789c3f248ec40c1"
CHANGE = "correct-catalog-ascending-order"
PLAN = f"openspec/changes/{CHANGE}"
DELTA = f"{PLAN}/specs/catalog/spec.md"
AUDIT = f"{PLAN}/source-audit.json"
AUDIT_PASSES = ("source-first.json", "source-recheck.json")
CURRENT_AUDIT = "docs/baseline/catalog-current-order-audit"
CURRENT_REPORT = f"{CURRENT_AUDIT}/report.json"
CURRENT_MAP = f"{CURRENT_AUDIT}/check-map.json"
DECISION = "docs/decisions/dec-catalog-003.md"
QUESTIONS = "docs/baseline/questions.json"
HISTORICAL_LEDGER_SHA = "ea6ff6a00b69dd52f2c0c73387ed3a4bb710aaca7696a34b5884e43e3e59585e"
CONFLICT = "docs/evidence/catalog-order-audit.md"
CONFLICT_ORIGIN = "f70e2d7cfc02e0098364038818bd4d1f46da8055"
WORKER = "tests/ascending_promise.py"
CHECK = "catalog-approved-ascending"
CASE = "__main__.AscendingPromise.test_order_and_snapshot_isolation"
FIXTURE = Path(__file__).resolve().parent / "fixtures/catalog-delivery"
HEADING = b"## MODIFIED Requirements\n\n"
REQUIREMENT = rb"(?ms)^### Requirement: REQ-CATALOG-004[^\n]*\n.*?(?=^## |^### |\Z)"


class AscendingAudit(OrderAudit):
    kit_revision = KIT

    def prepare_accepted_fixture(self):
        frozen, promise = self.freeze_history()
        _, _, source, preserved = self.prepare()
        assert source == frozen and digest(source) == SHA
        root = self.work / "template"
        accepted = promise.split("\n案例：".encode(), 1)[0].strip() + b"\n"
        accepted = accepted.replace(b"Source: catalog.py:L19-L20\n",
                                    b"The Catalog MUST return a fresh descending snapshot.\n")
        ascending = (accepted.replace(b"descending", b"ascending").replace("降序".encode(), "升序".encode())
                     .replace(b'["b", "a", "A"]', b'["A", "a", "b"]'))
        delta = (FIXTURE / "ascending-spec-delta.md").read_bytes()
        assert delta == HEADING + ascending
        original_spec = (root / SPEC).read_bytes()
        # The #98 setup describes observed ascending behavior. Restore the accepted #11
        # target only in the disposable comparison base, keeping the other requirements.
        spec, count = re.subn(REQUIREMENT, lambda _: accepted + b"\n", original_spec)
        assert count == 1 and re.sub(REQUIREMENT, b"", spec) == re.sub(REQUIREMENT, b"", original_spec)
        write(root / SPEC, spec)
        write(root / QUOTE, promise)
        write(root / OLD_WORKER, (FIXTURE / "descending_promise.py").read_bytes())
        for revision, path in ((ORIGIN, RECEIPT), (CONFLICT_ORIGIN, CONFLICT)):
            frozen = self.kit_bytes(revision, path)
            assert frozen == self.kit_bytes(KIT, path)
            write(root / path, frozen)
        self.strict(root, "catalog", "spec")
        self.git(root, "add", "--", SPEC, QUOTE, OLD_WORKER, RECEIPT, CONFLICT)
        self.git(root, "commit", "-qm", "Freeze the accepted descending contract for comparison")
        base = self.git(root, "rev-parse", "HEAD")
        bundle = self.out / "accepted-consumer-base.bundle"
        self.git(root, "bundle", "create", bundle, "fixture")
        preserved.update({name: digest((root / name).read_bytes())
                          for name in (SPEC, QUOTE, OLD_WORKER, TEST, RECEIPT, CONFLICT)})
        return bundle, base, preserved, delta

    def register_decision(self, root, route, command):
        write(root / DECISION, (self.kit / DECISION).read_bytes())
        _, added = self.ark(f"{route}-decision-add", root, command, "decision", "add",
                            "--id", DECISION_ID, "--category", "behavior-decision", "--scope", "catalog.py",
                            "--question", "Which key order should the public Catalog promise?")
        assert added["state"] == "open"
        _, resolved = self.ark(f"{route}-decision-resolve", root, command, "decision", "resolve",
                               "--id", DECISION_ID, "--outcome", f"Retain ascending Python string order. See {DECISION}.",
                               "--reviewer", AUTHOR, "--evidence", DECISION, RECEIPT, CONFLICT)
        assert resolved["state"] == "resolved"
        return self.read_decision(root, route, command, "before")

    def read_decision(self, root, route, command, label):
        _, listing = self.ark(f"{route}-decision-{label}", root, command, "decision", "list")
        raw = (root / QUESTIONS).read_bytes()
        assert listing == {**json.loads(raw), "path": QUESTIONS}
        record, = [item for item in listing["questions"] if item["id"] == DECISION_ID]
        assert record["status"] == "resolved" and DECISION in record["outcome"]
        assert record["evidence"] == {path: digest((root / path).read_bytes()) for path in (DECISION, RECEIPT, CONFLICT)}
        refs = re.findall(r"\]\(([^)]+)\)", (root / DECISION).read_text())
        assert {(root / DECISION).parent.joinpath(path).resolve() for path in refs} == {
            root / RECEIPT, root / CONFLICT}
        receipt = json.loads((root / RECEIPT).read_bytes())
        historical, = receipt["parent_final_runtime_recheck"]["reports"]
        assert QUESTIONS in historical["artifacts"] and historical["inputs"][QUESTIONS] == HISTORICAL_LEDGER_SHA
        assert QUESTIONS not in receipt["artifacts"] and digest(raw) != HISTORICAL_LEDGER_SHA
        assert DECISION_ID in (root / CONFLICT).read_text() and "Delivery FAIL/1" in (root / CONFLICT).read_text()
        return {"path": QUESTIONS, "sha256": digest(raw), "record": record,
                "historical_ledger": {"path": QUESTIONS, "registered_sha256": HISTORICAL_LEDGER_SHA,
                                      "bytes_recovered": False}}

    def create_change(self, root, delta):
        self.run("native-new-change", root, self.native, "new", "change", CHANGE, "--json")
        write(root / PLAN / "proposal.md", f"""# Why
Apply {DECISION_ID} to the public Catalog ordering contract.

Kind: maintenance
Scope: `catalog.py`, `tests/`
Current-Requirements: {REQ}
Preserves: The original source, independent snapshots and all eight characterization cases.

## What Changes
Correct the documented order to Python string ascending.

## Capabilities
### New Capabilities
None.
### Modified Capabilities
- catalog: Align the ordering promise with the approved existing behavior.

## Impact
Only the public synthetic consumer contract changes.
""")
        write(root / PLAN / "design.md", "# Design\nRetain the same source and assertions. Apply only the order delta.\n")
        write(root / PLAN / "tasks.md", "# Tasks\n- [x] Register the direction-only delta and its delivery assertion.\n")
        write(root / DELTA, delta)
        preserve = [
            {"id": f"preserve-{i}", "effect": "preserve", "source": f"catalog.py:{lines}",
             "expected": clause, "checks": [check], "fixtures": [TEST], "observations": {check: cases}}
            for i, (lines, clause, check, cases) in enumerate(zip(
                ("L3-L4", "L6-L14", "L16-L17", "L19-L20"), CLAUSES, CHECKS, WORKER_CASES, strict=True), start=1)]
        save(root / PLAN / "behavior-plan.json", {"cases": [*preserve, {
            "id": "approved-ascending-order", "effect": "target", "source": DELTA,
            "expected": "Inserting b, a, A yields [A, a, b] before and after modifying the returned snapshot.",
            "checks": [CHECK], "observations": {CHECK: [CASE]}}]})
        self.strict(root, CHANGE, "change")

    def observe_approved(self, root, route, command, phase, label, base):
        code, report = self.ark(f"{route}-{label}", root, command, "verify", "--phase", phase,
                                "--change", CHANGE, "--base", base, code=None)
        run = report["run_id"]
        folder = root / ".ai/runtime/runs" / run
        shutil.copytree(folder, self.out / "runs" / route / label)
        assert json.loads((folder / "result.json").read_bytes()) == report
        assert report["base"] == report["comparison_ref"] == report["source_ref"] == base
        assert (report["change"], report["phase"], report["status"], code) == (CHANGE, phase, "PASS", 0)
        cases = dict(zip(CHECKS, WORKER_CASES, strict=True))
        if phase == "delivery":
            cases[CHECK] = [CASE]
        evidence = self.verify_cases(root, report, cases)
        return {"run_id": run, "fingerprint": report["fingerprint"], "status": report["status"],
                "exit_code": code, "executed_cases": sum(map(len, cases.values())),
                "ordering_evidence": evidence.get(CHECK, [])}

    @staticmethod
    def verify_cases(root, report, cases):
        run = report["run_id"]
        folder = root / ".ai/runtime/runs" / run
        assert [check["name"] for check in report["checks"]] == list(cases)
        evidence = {}
        for check in report["checks"]:
            name, execution = check["name"], check["case_execution"]
            log, payload = root / check["log"], root / execution["report"]
            assert log.parent == payload.parent == folder
            assert digest(log.read_bytes()) == check["log_sha256"]
            assert digest(payload.read_bytes()) == execution["sha256"]
            assert json.loads(payload.read_bytes())["run_id"] == execution["run_id"] == run
            assert json.loads(payload.read_bytes())["cases"] == execution["cases"]
            assert check["required"] and check["exit_code"] == 0 and check["status"] == execution["status"] == "PASS"
            assert set(execution["required"]) == set(cases[name]) and execution["executed"] == len(cases[name])
            assert {row["id"]: row["status"] for row in execution["cases"]} == dict.fromkeys(cases[name], "PASS")
            if name == CHECK:
                observed, = re.findall(r'(?m)(\{"observed_keys": [^\n]+\})$', log.read_text(encoding="utf-8"))
                assert json.loads(observed) == dict.fromkeys(("observed_keys", "after_mutating_snapshot"), ["A", "a", "b"])
            evidence[name] = [check["log"], execution["report"]]
        return evidence

    def scoped_audit(self, root, route, command, reviewed_run):
        notes = {
            SPEC: "The accepted comparison Spec retains the descending promise pending synchronization.",
            QUOTE: "The original #11 excerpt still states descending order and a separate snapshot.",
            OLD_WORKER: "The original descending assertion remains available as the historical negative control.",
            DELTA: "The direction and expected arrays change. Snapshot isolation is retained.",
            DECISION: f"The project owner approved ascending for this public fixture under {DECISION_ID}.",
            WORKER: "The new assertion checks the exact order, independent list and mutation isolation.",
            TEST: "The eight original cases still cover the other requirements and the observed snapshot.",
            QUESTIONS: "The official decision listing resolves the Catalog decision and its evidence paths.",
            RECEIPT: "The historical receipt binds the old ledger's path and digest, without its bytes.",
            CONFLICT: "The published negative control documents the actual failing descending assertion.",
        }
        execution = reviewed_run["ordering_evidence"]
        for path in execution:
            notes[path] = f"Verified actual order assertion execution in run {reviewed_run['run_id']}."
        log, cases = execution
        assert b'"after_mutating_snapshot": ["A", "a", "b"]' in (root / log).read_bytes()
        assert json.loads((root / cases).read_bytes())["run_id"] == reviewed_run["run_id"]
        assert b"sorted(self._records)" in (root / "catalog.py").read_bytes()
        finding = {"id": AUDIT_ID, "status": "open", "evidence": "catalog.py:L19-L20",
                   "issue": "The accepted #11 descending promise conflicts with the ascending source."}
        sources = [{"path": "catalog.py", "evidence": "catalog.py:L19-L20",
                    "checked": "keys uses ascending sorted and returns a new list."}]
        reviewed_paths = ["catalog.py", *notes]
        initial = {path: digest((root / path).read_bytes()) for path in reviewed_paths}
        artifacts = [{"path": path, "checked": note} for path, note in notes.items()]
        first = {"kind": "source-first", "sources": sources, "artifacts": artifacts, "findings": [finding]}
        first_file = root / PLAN / AUDIT_PASSES[0]
        save(first_file, first)
        first_raw = first_file.read_bytes()

        # Reread the complete scope after saving the first pass. The report embeds the
        # first pass from disk without retroactively adding any execution artifacts.
        assert initial == {path: digest((root / path).read_bytes()) for path in reviewed_paths}
        assert re.search(REQUIREMENT, (root / SPEC).read_bytes())[0].count(b'["b", "a", "A"]') == 2
        assert (root / DELTA).read_bytes().count(b'["A", "a", "b"]') == 2
        assert json.loads((root / cases).read_bytes())["cases"] == [{"id": CASE, "status": "PASS"}]
        assert b"assertIsNot" in (root / WORKER).read_bytes()
        assert DECISION_ID in (root / DECISION).read_text()
        second = {"kind": "source-recheck", "sources": sources, "artifacts": artifacts,
                  "findings": [{**finding, "status": "fixed",
                                "resolution": f"{DECISION_ID} authorizes the direction-only delta. "
                                              "The unchanged source and executed order/isolation assertion agree."}]}
        save(root / PLAN / AUDIT_PASSES[1], second)
        for name in AUDIT_PASSES:
            write(self.out / "audits" / route / name, (root / PLAN / name).read_bytes())
        save(root / AUDIT, {"review_mode": "same-agent-separate-pass", "passes": [json.loads(first_raw), second]})
        assert first_file.read_bytes() == first_raw
        self.ark(f"{route}-audit-record", root, command, "baseline", "audit-record", "--report", AUDIT,
                 "--files", "catalog.py", "--artifacts", *notes, "--reviewer", AUTHOR)
        return sorted(["catalog.py", AUDIT, *notes])

    def close_native(self, root, route, command, delta, delivery):
        _, close = self.ark(f"{route}-handoff-native", root, command, "change", "close", CHANGE, code=2)
        assert close["state"] == "native-archive-required"
        before = (root / SPEC).read_bytes()
        policy = (root / POLICY).read_bytes()
        active = root / PLAN
        change_files = {path.relative_to(active): digest(path.read_bytes()) for path in active.rglob("*") if path.is_file()}
        self.run(f"{route}-native-archive", root, self.native, "archive", CHANGE, "--yes", "--json")
        archive, = (root / "openspec/changes/archive").glob(f"*-{CHANGE}")
        assert not active.exists()
        assert change_files == {path.relative_to(archive): digest(path.read_bytes())
                                for path in archive.rglob("*") if path.is_file()}
        current = (root / SPEC).read_bytes()
        assert re.search(REQUIREMENT, current)[0].strip() == delta.removeprefix(HEADING).strip()
        assert re.sub(REQUIREMENT, b"", current).splitlines() == re.sub(REQUIREMENT, b"", before).splitlines()
        self.strict(root, "catalog", "spec")
        self.run(f"{route}-native-archived-validation", root, self.native, "validate", "--archived", "--strict", "--json")
        assert (root / POLICY).read_bytes() == policy
        _, mapping = self.ark(f"{route}-current-mapping", root, command, "baseline", "spec-status", "--scope", "catalog.py")
        assert mapping["specification_status"] == mapping["verification_status"] == "PASS"
        _, readback = self.ark(f"{route}-archived-audit", root, command, "baseline", "audit-status",
                               "--report", AUDIT, code=2)
        historical, = readback["historical_reports"]
        assert historical["status"] == "HISTORICAL" and not historical["open_findings"]
        assert historical["archived_report"] == (archive / "source-audit.json").relative_to(root).as_posix()
        assert [item["code"] for item in readback["findings"]] == ["source-audit-historical"]
        retained_passes = [(archive / name).read_bytes() for name in AUDIT_PASSES]
        assert retained_passes == [(self.out / "audits" / route / name).read_bytes() for name in AUDIT_PASSES]
        assert json.loads((archive / "source-audit.json").read_bytes())["passes"] == list(map(json.loads, retained_passes))
        verified = json.loads((archive / "verification.json").read_bytes())
        assert verified["run_id"] == delivery["run_id"] and verified["fingerprint"] == delivery["fingerprint"]
        saved_result = self.out / "runs" / route / "delivery/result.json"
        assert (archive / "verification.json").read_bytes() == saved_result.read_bytes()
        shutil.copytree(archive, self.out / "archived-change" / route)
        return {"path": archive.relative_to(root).as_posix(), "current_spec_sha256": digest(current),
                "files": len(change_files), "saved_delivery_run": verified["run_id"],
                "review_pass_sha256": dict(zip(AUDIT_PASSES, map(digest, retained_passes), strict=True)),
                "mapping_status": mapping["verification_status"], "audit_status": historical["status"]}

    def audit_current(self, root, route, command, archive, delivery):
        assert not (root / PLAN).exists()
        policy = json.loads((root / POLICY).read_bytes())
        cases = {**dict(zip(CHECKS, WORKER_CASES, strict=True)), CHECK: [CASE]}
        # This review artifact projects the existing flat policy mapping. The archived
        # target mapping and policy are left intact. All five baseline checks run.
        flat = {name: item["checks"] for name, item in policy["requirements"].items()}
        assert list(flat.values()) == [[check] for check in CHECKS]
        save(root / CURRENT_MAP, {"policy": POLICY, "requirements": flat, "baseline_cases": cases})
        _, run = self.ark(f"{route}-current-baseline", root, command, "baseline", "verify")
        assert run["status"] == "PASS" and run["phase"] == "baseline" and run["change"] is None
        assert run["run_id"] != delivery["run_id"] and run["selected_checks"] == sorted(cases)
        assert run["inputs"]["binding"] == "UNCHANGED_DURING_RUN" and not run["inputs"]["changed_paths"]
        assert digest((root / run["inputs"]["path"]).read_bytes()) == run["inputs"]["sha256"]
        assert json.loads((root / run["result"]).read_bytes()) == run
        executions = self.verify_cases(root, run, cases)
        shutil.copytree((root / run["result"]).parent, self.out / "runs" / route / "current-baseline")

        notes = {
            SPEC: "The current synchronized requirement promises ascending order and independent snapshots.",
            CURRENT_MAP: "The exported flat requirements and executed case mapping were checked against policy and the run.",
            POLICY: "The original flat requirement registrations and the archived target are still present.",
            TEST: "The original eight assertions still protect the existing Catalog behaviors.",
            WORKER: "The additional assertion exercises exact ordering and snapshot isolation.",
            DECISION: f"The scoped owner decision remains {DECISION_ID}.",
            run["inputs"]["path"]: "The current baseline run kept its frozen verification input binding.",
            run["result"]: "The fresh current baseline verified five checks and nine cases successfully.",
        }
        for check, paths in executions.items():
            for path in paths:
                notes[path] = f"Checked the current run {run['run_id']} evidence for {check}."
        reviewed = ["catalog.py", *notes]
        initial = {path: digest((root / path).read_bytes()) for path in reviewed}
        assert initial["catalog.py"] == SHA and initial[SPEC] == archive["current_spec_sha256"]
        assert b"sorted(self._records)" in (root / "catalog.py").read_bytes()
        coverage = {"sources": [{"path": "catalog.py", "evidence": "catalog.py:L1-L20",
                                 "checked": "Reviewed construction, insertion, reading and ascending snapshot behavior."}],
                    "artifacts": [{"path": path, "checked": note} for path, note in notes.items()], "findings": []}
        first_path = root / CURRENT_AUDIT / AUDIT_PASSES[0]
        save(first_path, {"kind": "source-first", **coverage})
        first_raw = first_path.read_bytes()
        assert initial == {path: digest((root / path).read_bytes()) for path in reviewed}
        assert re.search(REQUIREMENT, (root / SPEC).read_bytes())[0].count(b'["A", "a", "b"]') == 2
        assert json.loads((root / CURRENT_MAP).read_bytes())["requirements"] == {
            name: item["checks"] for name, item in json.loads((root / POLICY).read_bytes())["requirements"].items()}
        assert self.verify_cases(root, run, cases) == executions
        second_path = root / CURRENT_AUDIT / AUDIT_PASSES[1]
        save(second_path, {"kind": "source-recheck", **coverage})
        save(root / CURRENT_REPORT, {"review_mode": "same-agent-separate-pass",
                                     "passes": [json.loads(first_raw), json.loads(second_path.read_bytes())]})
        assert first_path.read_bytes() == first_raw
        expected = {**initial, CURRENT_REPORT: digest((root / CURRENT_REPORT).read_bytes())}
        self.ark(f"{route}-current-audit-record", root, command, "baseline", "audit-record", "--report", CURRENT_REPORT,
                 "--files", "catalog.py", "--artifacts", *notes, "--reviewer", AUTHOR)
        code, status = self.ark(f"{route}-current-audit-readback", root, command, "baseline", "audit-status",
                                "--report", CURRENT_REPORT)
        current, = status["reports"]
        assert status["status"] == "PASS" and current["inputs"] == expected and not current["open_findings"]
        controls = self.current_audit_controls(root, route, command, archive)
        shutil.copytree(root / CURRENT_AUDIT, self.out / "current-audit" / route)
        return {"report": CURRENT_REPORT, "status": status["status"], "exit_code": code, "run_id": run["run_id"],
                "input_sha256": run["inputs"]["sha256"], "checks": len(executions), "cases": sum(map(len, cases.values())),
                "review_pass_sha256": {path.name: digest(path.read_bytes()) for path in (first_path, second_path)},
                "inputs": expected, "stale_controls": controls}

    def current_audit_controls(self, root, route, command, archive):
        archive_dir = root / archive["path"]
        before = {path: digest(path.read_bytes()) for path in archive_dir.rglob("*") if path.is_file()}
        _, historical = self.ark(f"{route}-retained-archive", root, command, "baseline", "audit-status",
                                  "--report", AUDIT, code=2)
        assert [row["code"] for row in historical["findings"]] == ["source-audit-historical"]
        controls = {}
        for label, name in (("spec", SPEC), ("mapping", POLICY), ("original-test", TEST), ("new-test", WORKER)):
            path = root / name
            raw = path.read_bytes()
            try:
                if name == POLICY:
                    changed = json.loads(raw)
                    changed["requirements"][REQ]["checks"].append(CHECK)
                    save(path, changed)
                else:
                    write(path, raw + (b"\n# Audit freshness control\n" if name.endswith(".py")
                                       else b"\n<!-- Audit freshness control -->\n"))
                code, status = self.ark(f"{route}-stale-{label}", root, command, "baseline", "audit-status",
                                        "--report", CURRENT_REPORT, code=2)
                finding, = status["findings"]
                assert (status["status"], finding["code"], finding["changed"]) == ("PENDING", "source-audit-stale", [name])
                _, historical_control = self.ark(f"{route}-stale-{label}-archive", root, command, "baseline",
                                                  "audit-status", "--report", AUDIT, code=2)
                assert historical_control == historical
                controls[label] = {"path": name, "status": status["status"], "exit_code": code, "finding": finding["code"]}
            finally:
                write(path, raw)
        _, restored = self.ark(f"{route}-current-audit-restored", root, command, "baseline", "audit-status",
                               "--report", CURRENT_REPORT)
        assert restored["status"] == "PASS"
        assert before == {path: digest(path.read_bytes()) for path in archive_dir.rglob("*") if path.is_file()}
        return controls

    def route(self, route, command, bundle, base, preserved, delta):
        root = self.work / route
        root.mkdir()
        self.git(root, "init", "-b", "fixture")
        self.git(root, "fetch", bundle, "fixture")
        self.git(root, "reset", "--hard", "FETCH_HEAD")
        assert self.git(root, "rev-parse", "HEAD") == base and not self.git(root, "remote")
        assert digest((root / "catalog.py").read_bytes()) == SHA
        decision = self.register_decision(root, route, command)
        write(root / WORKER, (FIXTURE / "ascending_promise.py").read_bytes())
        policy = json.loads((root / POLICY).read_bytes())
        policy["checks"].append({"name": CHECK, "type": "command", "required": True, "phases": ["delivery"],
                                 "argv": ["{python}", "-m", "tests.ascending_promise"],
                                 "case_report": {"format": "ark-json", "required_cases": [CASE]}})
        policy["requirements"][REQ]["targets"] = {CHANGE: {"type": "automated", "checks": [CHECKS[-1], CHECK]}}
        save(root / POLICY, policy)
        self.create_change(root, delta)
        ready = self.observe_approved(root, route, command, "ready", "ready", base)
        reviewed = self.observe_approved(root, route, command, "delivery", "audit-input-delivery", base)
        bindings = self.scoped_audit(root, route, command, reviewed)
        delivery = self.observe_approved(root, route, command, "delivery", "delivery", base)
        code, status = self.ark(f"{route}-audit-readback", root, command, "baseline", "audit-status", "--report", AUDIT)
        audit, = status["reports"]
        assert status["status"] == "PASS" and not audit["open_findings"]
        assert audit["inputs"] == {name: digest((root / name).read_bytes()) for name in bindings}
        assert len({ready["run_id"], reviewed["run_id"], delivery["run_id"]}) == 3
        assert all(digest((root / name).read_bytes()) == sha for name, sha in preserved.items())
        archive = self.close_native(root, route, command, delta, delivery)
        current = self.audit_current(root, route, command, archive, delivery)
        assert decision == self.read_decision(root, route, command, "after")
        assert all(digest((root / name).read_bytes()) == sha for name, sha in preserved.items() if name != SPEC)
        assert not self.git(root, "remote") and self.git(root, "rev-parse", "HEAD") == base
        return {"ready": ready, "audit_input_delivery": reviewed, "delivery": delivery,
                "decision": decision, "archive": archive, "current_audit": current,
                "audit": {"status": status["status"], "exit_code": code, "inputs": audit["inputs"]}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--openspec", type=Path, required=True)
    parser.add_argument("--npm-cache", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    lab = AscendingAudit(parser.parse_args())
    bundle, base, preserved, delta = lab.prepare_accepted_fixture()
    skill = lab.route("skill", lab.skill_ark, bundle, base, preserved, delta)
    wheel = lab.route("wheel", [lab.wheel_ark], bundle, base, preserved, delta)
    assert skill["ready"]["fingerprint"] == wheel["ready"]["fingerprint"]
    save(lab.out / "qualification.json", {"base": base, "skill": skill, "wheel": wheel,
                                          "preserved_sha256": preserved, "delta_sha256": digest(delta)})


if __name__ == "__main__":
    main()
