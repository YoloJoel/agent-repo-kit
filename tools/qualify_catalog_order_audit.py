"""Exercise the unresolved public Catalog source/spec conflict through named delivery."""

import argparse
import json
from pathlib import Path
import re
import shutil

from qualify_catalog_delivery import (CHECKS, CLAUSES, POLICY, SHA, SPEC, TEST, WORKER_CASES,
                                      Rehearsal, digest, save, write)

KIT = "8250f8bab94dd03fd209d1e0c70f1342a3a93e5f"
ORIGIN = "46c91b10e02d262d095ed153c6dd1233d47fe0be"
RECEIPT = "docs/evidence/source-first-audit-use.json"
RECEIPT_SHA = "391424044b5d8f5811d4ba19fd5d33d35fb1bb91383891ec373da132bb30f055"
PROMISE_SHA = "c6ab9542baf959464868dd7832954f8ae8582cb2ff2bdf21a811ee8ec1f049de"
REQ = "REQ-CATALOG-004"
AUDIT_ID = "AUD-CATALOG-003"
DECISION_ID = "DEC-CATALOG-003"
CHANGE = "audit-catalog-order"
PLAN = f"openspec/changes/{CHANGE}"
DELTA = f"{PLAN}/specs/catalog/spec.md"
AUDIT = f"{PLAN}/source-audit.json"
QUOTE = "docs/evidence/accepted-descending.md"
WORKER = "tests/descending_promise.py"
CHECK = "catalog-descending-promise"
CASE = "__main__.DescendingPromise.test_accepted_descending_order"
AUTHOR = "Public Catalog fixture author"


class OrderAudit(Rehearsal):
    kit_revision = KIT

    def freeze_history(self):
        receipt = self.kit_bytes(ORIGIN, RECEIPT)
        assert digest(receipt) == RECEIPT_SHA and receipt == self.kit_bytes(KIT, RECEIPT)
        write(self.out / "frozen-source-audit-receipt.json", receipt)
        data = json.loads(receipt)
        assets = data["artifacts"]
        source = assets["catalog.py"].encode()
        assert (len(source), digest(source)) == (563, SHA)
        frozen_spec = assets[SPEC].encode()
        promise = re.search(rb"(?ms)^### Requirement: REQ-CATALOG-004[^\n]*\n.*?(?=^## |^### |\Z)",
                            frozen_spec)[0]
        assert digest(promise) == PROMISE_SHA
        historical = json.loads(assets["docs/baseline/source-audit.json"])
        finding = next(row for row in historical["passes"][-1]["findings"] if row["id"] == AUDIT_ID)
        assert finding["status"] == "open" and DECISION_ID in finding["resolution"]
        assert data["parent_final_runtime_recheck"]["findings"][0]["ids"] == [AUDIT_ID]
        write(self.out / "frozen-descending-requirement.md", promise)
        self.historical_finding = finding
        return source, promise

    def shared_fixture(self, promise):
        bundle, _, source, preserved = self.prepare()
        assert digest(source) == SHA
        root = self.work / "template"
        test = Path(__file__).with_name("fixtures") / "catalog-delivery/descending_promise.py"
        worker = test.read_bytes()
        write(root / WORKER, worker)
        write(root / QUOTE, promise)
        policy = json.loads((root / POLICY).read_bytes())
        policy["checks"].append({"name": CHECK, "type": "command", "required": True, "phases": ["delivery"],
                                 "argv": ["{python}", "-m", "tests.descending_promise"],
                                 "case_report": {"format": "ark-json", "required_cases": [CASE]}})
        # Keep the accepted #98 fixture mapping, and bind only this native Change to the new assertion.
        policy["requirements"][REQ]["targets"] = {
            CHANGE: {"type": "automated", "checks": [CHECKS[-1], CHECK]}}
        save(root / POLICY, policy)
        self.git(root, "add", "--", WORKER, QUOTE, POLICY)
        self.git(root, "commit", "-m", "Freeze the unresolved #11 order contract and delivery-only worker")
        base = self.git(root, "rev-parse", "HEAD")
        audit_bundle = self.out / "consumer-audit-base.bundle"
        self.git(root, "bundle", "create", str(audit_bundle), "fixture")
        save(self.out / "frozen-inputs.json", {
            "base": base, "original_fixture_bundle_sha256": digest(bundle.read_bytes()),
            "audit_fixture_bundle_sha256": digest(audit_bundle.read_bytes()),
            "requirement_sha256": digest(promise), "catalog_sha256": SHA,
            "worker_sha256": digest(worker), "original_worker_sha256": digest((root / TEST).read_bytes()),
            "frozen_receipt_sha256": RECEIPT_SHA, "historical_finding": self.historical_finding})
        return audit_bundle, base, source, preserved

    def create_change(self, root, promise):
        self.run("native-new-change", root, self.native, "new", "change", CHANGE, "--json")
        write(root / PLAN / "proposal.md", f"""# Why
Expose the unresolved order conflict with an executable public test.

Kind: maintenance
Scope: `catalog.py`, `tests/`
Current-Requirements: {REQ}
Preserves: The original Catalog source and all eight characterization cases.

## What Changes
Observe the #11 descending promise alongside the ascending source fact.
{DECISION_ID} remains open. The fixture makes no compatibility decision.

## Capabilities
### New Capabilities
None.
### Modified Capabilities
- catalog: Exercise the historical order promise as an explicit target assertion.

## Impact
Disposable fixture evidence only.
""")
        write(root / PLAN / "design.md", "# Design\nUse the eight original observations for ready and "
              "the extra named order assertion for delivery. Keep both results and the unresolved source audit.\n")
        write(root / PLAN / "tasks.md", "# Tasks\n- [x] Prepare the isolated comparison and register its checks.\n")
        # The byte-frozen source is a separate artifact. The operational delta adds native
        # syntax and points line evidence to the contract rather than inline Spec prose.
        normalized = promise.decode().split("\n案例：", 1)[0].strip() + "\n"
        normalized = normalized.replace("Source: catalog.py:L19-L20\n",
                                        "The Catalog MUST return a fresh descending snapshot.\n")
        write(root / DELTA, "## MODIFIED Requirements\n\n" + normalized)
        preserve = [
            {"id": f"preserve-{i}", "effect": "preserve", "source": f"catalog.py:{lines}",
             "expected": clause, "checks": [check], "fixtures": [TEST], "observations": {check: cases}}
            for i, (lines, clause, check, cases) in enumerate(zip(
                ("L3-L4", "L6-L14", "L16-L17", "L19-L20"), CLAUSES, CHECKS, WORKER_CASES, strict=True), start=1)]
        target = {"id": "accepted-descending-order", "effect": "target", "source": QUOTE,
                  "expected": "Inserting b, a, A must produce [b, a, A].",
                  "checks": [CHECK], "observations": {CHECK: [CASE]}}
        save(root / PLAN / "behavior-plan.json", {"cases": [*preserve, target]})
        self.strict(root, CHANGE, "change")

    def audit(self, root, route, command):
        artifacts = {
            QUOTE: "Read the preserved #11 clause and its [b, a, A] scenario.",
            DELTA: "Compared the operational target with the frozen descending promise.",
            SPEC: "Read #98 current ascending characterization; it still describes the source.",
            TEST: "Checked the original eight assertions, including the ascending snapshot.",
            WORKER: "Checked the real Catalog invocation and exact descending list assertion.",
        }
        source = {"path": "catalog.py", "evidence": "catalog.py:L19-L20",
                  "checked": "Catalog.keys calls sorted without reverse, yielding ascending Python string order."}
        finding = {"id": AUDIT_ID, "status": "open", "evidence": "catalog.py:L19-L20",
                   "issue": f"The observed ascending order conflicts with the frozen descending {REQ} promise."}
        first = {"kind": "source-first", "sources": [source],
                 "artifacts": [{"path": path, "checked": note} for path, note in artifacts.items()],
                 "findings": [finding]}
        files = ["catalog.py", *artifacts]
        first_inputs = {name: digest((root / name).read_bytes()) for name in files}
        save(self.out / "audits" / route / "source-first.json", {"pass": first, "inputs": first_inputs})
        recheck = {name: digest((root / name).read_bytes()) for name in files}
        assert recheck == first_inputs
        assert recheck["catalog.py"] == SHA and recheck[QUOTE] == PROMISE_SHA
        second = {**first, "kind": "source-recheck",
                  "findings": [{**finding, "resolution": f"{DECISION_ID} remains unresolved; no ordering decision was taken."}]}
        save(root / AUDIT, {"review_mode": "same-agent-separate-pass", "passes": [first, second]})
        self.ark(f"{route}-audit-record", root, command, "baseline", "audit-record", "--report", AUDIT,
                 "--files", "catalog.py", "--artifacts", *artifacts, "--reviewer", AUTHOR, code=2)
        return self.audit_status(root, route, command, "before-delivery")

    def audit_status(self, root, route, command, label):
        code, status = self.ark(f"{route}-audit-{label}", root, command,
                                "baseline", "audit-status", "--report", AUDIT, code=2)
        assert status["status"] == "PENDING"
        assert [(item["code"], item["ids"]) for item in status["findings"]] == [("source-audit-open", [AUDIT_ID])]
        report, = status["reports"]
        assert report["open_findings"] == [AUDIT_ID]
        assert all(digest((root / name).read_bytes()) == value for name, value in report["inputs"].items())
        save(self.out / "audits" / route / f"{label}.json", status)
        return {"exit_code": code, "status": status["status"], "finding": AUDIT_ID, "inputs": report["inputs"]}

    def verify(self, root, route, command, phase, base):
        expected = "PASS" if phase == "ready" else "FAIL"
        result = self.run(f"{route}-{phase}", root, *command, "--repo", ".", "verify", "--phase", phase,
                          "--change", CHANGE, "--base", base, code=None)
        report = json.loads(result.stdout)
        run = report.get("run_id")
        if not run:
            raise RuntimeError(f"{route}/{phase} stopped before a bound run; inspect captured command output")
        folder = root / ".ai/runtime/runs" / run
        evidence = self.out / "runs" / route / phase
        shutil.copytree(folder, evidence)
        assert json.loads((evidence / "result.json").read_bytes()) == report
        assert report["base"] == report["comparison_ref"] == report["source_ref"] == base
        assert report["change"] == CHANGE and report["phase"] == phase
        assert re.fullmatch(r"[a-f0-9]{64}", report["fingerprint"])
        expected_cases = dict(zip(CHECKS, WORKER_CASES, strict=True))
        if phase == "delivery":
            expected_cases[CHECK] = [CASE]
        assert [item["name"] for item in report["checks"]] == list(expected_cases), evidence
        observed = None
        for item in report["checks"]:
            name = item["name"]
            outcome = "FAIL" if name == CHECK else "PASS"
            case = item["case_execution"]
            log = root / item["log"]
            payload = root / case["report"]
            assert log.parent == payload.parent == folder
            assert digest(log.read_bytes()) == item["log_sha256"]
            assert digest(payload.read_bytes()) == case["sha256"]
            assert json.loads(payload.read_bytes())["run_id"] == case["run_id"] == run
            assert json.loads(payload.read_bytes())["cases"] == case["cases"]
            identities = expected_cases[name]
            assert item["required"] and item["status"] == case["status"] == outcome
            assert item["exit_code"] == int(name == CHECK)
            assert set(case["required"]) == set(identities) and case["executed"] == len(identities)
            assert {row["id"]: row["status"] for row in case["cases"]} == dict.fromkeys(identities, outcome)
            if name == CHECK:
                transcript = log.read_text(encoding="utf-8")
                # unittest prints the case name on stderr before the worker prints its JSON on stdout.
                record, = re.findall(r'(?m)(\{"observed_keys": [^\n]+\})$', transcript)
                observed = json.loads(record)
                assert observed == {"observed_keys": ["A", "a", "b"], "accepted_keys": ["b", "a", "A"]}
                assert "AssertionError: Lists differ" in transcript
        assert (report["status"], result.returncode) == (expected, int(phase == "delivery"))
        return {"run_id": run, "status": report["status"], "exit_code": result.returncode,
                "fingerprint": report["fingerprint"], "findings": report["findings"],
                "executed_cases": sum(item["case_execution"]["executed"] for item in report["checks"]),
                "descending_observation": observed}

    def exercise(self, route, command, bundle, base, source, preserved, promise):
        root = self.work / route
        root.mkdir()
        self.git(root, "init", "-b", "fixture")
        self.git(root, "fetch", str(bundle), "fixture")
        self.git(root, "reset", "--hard", "FETCH_HEAD")
        assert self.git(root, "rev-parse", "HEAD") == base and not self.git(root, "remote")
        assert not self.git(root, "status", "--porcelain")
        self.create_change(root, promise)
        ready = self.verify(root, route, command, "ready", base)
        before = self.audit(root, route, command)
        delivery = self.verify(root, route, command, "delivery", base)
        after = self.audit_status(root, route, command, "after-delivery")
        assert before == after and ready["run_id"] != delivery["run_id"]
        assert source == (root / "catalog.py").read_bytes()
        assert all(digest((root / name).read_bytes()) == sha for name, sha in preserved.items())
        assert not self.git(root, "remote")
        shutil.copytree(root / PLAN, self.out / "final-change" / route)
        write(self.out / "audits" / route / "registered-ledger.json",
              (root / "docs/baseline/audits.json").read_bytes())
        summary = {"ready": ready, "audit_before": before, "delivery": delivery, "audit_after": after}
        save(self.out / f"{route}-matrix.json", summary)
        return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--openspec", type=Path, required=True)
    parser.add_argument("--npm-cache", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    lab = OrderAudit(parser.parse_args())
    source, promise = lab.freeze_history()
    bundle, base, original, preserved = lab.shared_fixture(promise)
    assert source == original
    fixture = bundle, base, source, preserved, promise
    skill = lab.exercise("skill", lab.skill_ark, *fixture)
    wheel = lab.exercise("wheel", [lab.wheel_ark], *fixture)
    for phase in ("ready", "delivery"):
        assert skill[phase]["fingerprint"] == wheel[phase]["fingerprint"]
    print(json.dumps({"skill": skill, "wheel": wheel}, indent=2))


if __name__ == "__main__":
    main()
