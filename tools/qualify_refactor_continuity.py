"""Run the two native DEV-REFACTOR-01 Changes from the public fixture."""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BASE = "32a2f791dde9a315d22b5f3d2e982a76307b480e"
SOURCE = ROOT / "examples/config-relay"
CASES = ROOT / "docs/evidence/engineering-evolution/i0-development.json"
FIRST = "extract-relay-state"
SECOND = "batch-ingress"
PATHS = ["relay.py", "state.py", "settings.py", "transport.py"]
EXIT = {"PASS": 0, "FAIL": 1, "PENDING": 2}


def sha(content):
    return hashlib.sha256(content).hexdigest()


def text_json(value):
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


class Consumer:
    def __init__(self, root, openspec):
        self.root = root
        self.openspec = openspec
        self.runs = {}
        self.timeline = {}

    def run(self, *args, code=0, json_out=False):
        env = {**os.environ, "OPENSPEC_TELEMETRY": "0", "DO_NOT_TRACK": "1", "CI": "1",
               "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": str(self.root)}
        process = subprocess.run(args, cwd=self.root, env=env, text=True, capture_output=True, timeout=120, check=False)
        if process.returncode != code:
            raise RuntimeError(f"{args} expected {code}, got {process.returncode}\n{process.stdout}\n{process.stderr}")
        return json.loads(process.stdout) if json_out else process.stdout.strip()

    def git(self, *args):
        return self.run("git", *args)

    def native(self, *args):
        return self.run(self.openspec, *args)

    def write(self, relative, text):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def read(self, relative):
        return json.loads((self.root / relative).read_text())

    def write_json(self, relative, value):
        self.write(relative, text_json(value))

    def ark(self, *args, state="PASS"):
        report = self.run(sys.executable, "-I", "-S", "hack/ai/ark.py", *args, code=EXIT[state], json_out=True)
        assert report["status"] == state, report
        return report

    def artifact(self, relative):
        raw = (self.root / relative).read_bytes()
        return {"sha256": sha(raw), "raw": raw.decode()}

    def record(self, label, report):
        self.runs[label] = {"status": report["status"], "source_ref": report.get("source_ref"),
                            "comparison": report.get("base"), "run_id": report.get("run_id"),
                            "fingerprint": report.get("fingerprint"),
                            "inherited": report.get("inherited_consumers", []),
                            "findings": [{"code": finding["code"], "status": finding["status"]}
                                         for finding in report.get("findings", [])],
                            "checks": [self.check_record(check) for check in report.get("checks", [])],
                            "performance": [self.performance_record(row)
                                            for row in report.get("performance", {}).get("contracts", [])]}
        return report

    def check_record(self, check):
        row = {key: check.get(key) for key in ("name", "status", "command_status", "reason")}
        execution = check.get("case_execution", {})
        if execution:
            row["execution"] = {key: execution[key] for key in ("status", "required", "reason") if key in execution}
        if execution.get("report"):
            row["artifact"] = self.artifact(execution["report"])
            assert row["artifact"]["sha256"] == execution["sha256"]
        return row

    def performance_record(self, report):
        row = {key: report[key] for key in ("id", "status", "signature", "metrics", "guards", "operational_exceptions")
               if key in report}
        if report.get("raw"):
            row["artifact"] = self.artifact(report["raw"]["path"])
            assert row["artifact"]["sha256"] == report["raw"]["sha256"]
        return row

    def verify(self, label, change, phase, base, state="PASS", checks=()):
        args = [arg for check in checks for arg in ("--check", check)]
        report = self.ark("verify", "--change", change, "--phase", phase, "--base", base, *args, state=state)
        return self.record(label, report)

    def commit(self, description):
        self.git("add", "-A")
        self.git("commit", "-qm", description)
        return self.git("rev-parse", "HEAD")

    def archive(self, change):
        close = self.ark("change", "close", change, state="PENDING")
        assert close["state"] == "native-archive-required", close
        self.native("validate", change, "--type", "change", "--strict", "--no-interactive")
        self.native("archive", change, "--yes", "--json")
        archive, = (self.root / "openspec/changes/archive").glob(f"*-{change}")
        return archive.relative_to(self.root).as_posix()

    def review_original(self, files):
        self.ark("baseline", "inventory", state="PENDING")
        name = "docs/baseline/modules/relay.md"
        passages = "\n".join(f"{file}:L1" for file in files)
        self.write(name, "# Relay\n\n## Purpose\nDeliver ordered relay events.\n\n## Flow\n"
                   "Ingress validates payloads and sends accepted messages on the transport.\n\n## State and failure\n"
                   "One Relay owns device watermarks, capacity and epoch. No transport replay while offline.\n\n"
                   f"## Evidence\n{passages}\n\n## Gaps\nRemote peer and deployment latency are unmeasured.\n")
        self.ark("baseline", "review", "--document", name, "--files", *files, "--reviewer", "public fixture")
        self.ark("baseline", "retire", "--document", name, "--reviewer", "public fixture",
                 "--decision", "docs/adr/0001-extract-state.md")


def adr(title, decision):
    return (f"# {title}\n\nStatus: Accepted\n\n## Context\nLocal public relay.\n\n## Decision\n{decision}\n\n"
            "## Alternatives\nPreserve the current implementation and collect further evidence.\n\n"
            "## Consequences\nKeep the downstream observations and confirm external deployment separately.\n")


def check(name, stage=None):
    row = {"name": name, "argv": ["{python}", "tests/observe.py", name, "{case_report}"],
           "case_report": {"format": "ark-json"}}
    if stage:
        row["phases"] = [stage]
    return row


def agreement(now):
    expiry = (now + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    expired = (now - timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    exceptions = [f"docs/adr/000{index}-{name}.md" for index, name in
                  enumerate(("batch-window", "expired-window"), 2)]
    documents = {relative: adr("Temporary batch operation",
                              f"Performance-Exception: relay-budget group-p99 {SECOND}\n"
                              f"Expires: {deadline}\nException-Scope: relay.py\n"
                              "Recovery: Restore scalar ingress for the operational trial and remeasure the standard gate.")
                 for relative, deadline in zip(exceptions, (expiry, expired))}
    return documents, {"schema_version": 1, "id": "relay-budget", "source": {"path": "perf/partner.md", "clause": "PARTNER-RELAY-01"},
                       "paths": PATHS, "inputs": ["perf/collect.py"], "check": "partner-measure", "exceptions": exceptions,
                       "conditions": {"workload": {"profile": "ordered-three-event-group", "offered": 3},
                                      "environment": {"python": platform.python_version(), "os": sys.platform, "machine": platform.machine()},
                                      "resource_limits": {"pending": 2}, "warmup": 1, "window_seconds": 5, "repetitions": 8},
                       "metrics": {"group-p99": {"unit": "ns", "boundary": "public ingress group through transport",
                                                 "denominator": "one fixed ordered three-event group", "direction": "lower",
                                                 "aggregate": "p99", "absolute": 50_000_000}},
                       "guards": {"behavior": ["observer-order-epoch"]}}


def describe_verification(consumer, prefix):
    consumer.write(f"{prefix}/design.md", "# Design\nTrace queued output back through transport and ingress to the state owner. "
                   "Measure one fixed local workload and retain transport ordering, failure and recovery observations. "
                   "Revert the source and registry together if a protected observation regresses.\n")
    consumer.write(f"{prefix}/tasks.md", "# Tasks\n- [x] Run original and candidate observations.\n")


def work(consumer, name, kind, story, scope, capability, requirement, scenario, *, feature_only=False):
    consumer.native("new", "change", name, "--json")
    prefix = f"openspec/changes/{name}"
    consumer.write(f"{prefix}/proposal.md", f"# {name}\n\nKind: {kind}\n"
                   f"Scope: {', '.join(f'`{path}`' for path in scope)}\n\n## Why\n{story}\n\n## What Changes\n{story}\n")
    if feature_only:
        consumer.write(f"{prefix}/tasks.md", "# Tasks\n- [ ] Implement ordered batch ingress.\n")
    else:
        describe_verification(consumer, prefix)
    consumer.write(f"{prefix}/specs/{capability}/spec.md", f"## ADDED Requirements\n\n### Requirement: {requirement}\n\n"
                   f"Verification: automated\n\n{scenario[0]}\n\n#### Scenario: {scenario[1]}\n"
                   f"- WHEN {scenario[2]}\n- THEN {scenario[3]}\n")
    return prefix


def plan(expectations, include_batch=False):
    ids = ["R01", "R02", "R03"] + (["R04", "R05"] if include_batch else [])
    output = []
    for identity in ids:
        group = "transport" if identity in {"R01", "R02", "R03"} else "batch"
        output.append({"id": identity, "effect": "preserve" if group == "transport" else "target",
                       "source": "transport.py", "expected": expectations[identity],
                       "checks": [group], "fixtures": ["tests/test_downstream.py" if group == "transport" else "tests/test_batch.py"],
                       "observations": {group: [identity]}})
    return {"continuity": PATHS, "consumers": {"event-transport": ids}, "cases": output}


def copied(consumer, relative):
    consumer.write(relative, (SOURCE / relative).read_text())


def code_set(report):
    return {item.get("code") for item in report.get("findings", [])}


def exception_states(report):
    contract, = report["performance"]["contracts"]
    return [row["status"] for row in contract["operational_exceptions"]]


def qualify(workspace, cli):
    first_root = workspace / "first"
    first_root.mkdir()
    c = Consumer(first_root, cli)
    frozen = json.loads(CASES.read_text())["tasks"]["refactoring"]
    assert frozen["id"] == "DEV-REFACTOR-01"
    expectations = {case["id"]: case["expected"] for case in frozen["cases"]}
    c.git("init", "-b", "main")
    c.git("config", "user.name", "Public I3 Fixture")
    c.git("config", "user.email", "fixture@example.invalid")
    for name in ["relay.py", "settings.py", "transport.py", "tests/test_relay.py"]:
        content = subprocess.check_output(["git", "show", f"{BASE}:examples/config-relay/{name}"], cwd=ROOT)
        c.write(name, content.decode())
    copied(c, "tests/test_downstream.py")
    copied(c, "perf/collect.py")
    c.write("tests/observe.py", (ROOT / "tools/fixtures/i3-continuity/observe.py").read_text())
    c.run(sys.executable, "-I", "-S", str(ROOT / "skills/initialize-repo/scripts/initialize.py"),
          str(first_root), "--mode", "existing", "--agents", "codex", "--no-hooks", "--ci", "none")
    c.native("init", "--tools", "none", "--no-animation", "--no-copilot-cloud")
    decisions, budget = agreement(datetime.now(timezone.utc))
    for name, content in decisions.items():
        c.write(name, content)
    c.write("docs/adr/0001-extract-state.md", adr("Extract sequence state and accept partner bound",
            "One SequenceState owns capacity, watermark and epoch. Preserve accepted outputs even when offline. "
            "Adopt PARTNER-RELAY-01 for the measured local boundary. Remote interop and latency are NOT_RUN."))
    c.write("perf/partner.md", "# External contract fixture\n\nPARTNER-RELAY-01\n\n"
            "At pending=2 after one warmup, measure eight ordered groups of three events within a five-second sampling window. "
            "For the public ingress group through its in-process transport, nearest-rank p99 shall be at most 50 ms per group. "
            "Use bulk ingress when available and scalar ingress otherwise. Correct accepted, duplicate, ordered and epoch outcomes are required.\n")
    c.write_json("perf/relay-budget.json", budget)
    policy = c.read(".ai/policy.json")
    policy["checks"] = [check("ingress"), check("transport"), {"name": "partner-measure",
                         "argv": ["{python}", "hack/ai/assets/performance_gate.py", "{python}", "perf/collect.py"]}]
    policy["requirements"] = {"REQ-RELAY-001": {"type": "automated", "checks": ["transport"]}}
    c.write_json(".ai/policy.json", policy)
    c.review_original(["relay.py", "transport.py", "settings.py"])
    first_base = c.commit("Freeze original ingress and downstream observations")
    prefix = work(c, FIRST, "refactor", "Extract relay state and preserve observed external transport behavior.",
                  ["relay.py", "state.py"], "relay-contract", "Ordered relay (REQ-RELAY-001)",
                  ("A relay SHALL preserve ingress outcomes and the emitted order and epoch.", "Change configuration",
                   "the relay rejects a shrink and then accepts a valid reconfiguration",
                   "messages retain the original epoch until the valid reconfiguration"))
    first = plan(expectations)
    first["performance"] = [{"agreement": "perf/relay-budget.json"}]
    c.write_json(f"{prefix}/behavior-plan.json", first)
    c.verify("first_original", FIRST, "ready", first_base)
    refactor, batch = (SOURCE / "relay.py").read_text().split("    def accept_many(self, payloads):\n"
                                                               "        return [self.accept(payload) for payload in payloads]\n\n")
    first_source = refactor + batch
    c.write("relay.py", first_source)
    copied(c, "state.py")
    stale_epoch = first_source.replace("'epoch': self.state.epoch", "'epoch': 0")
    assert stale_epoch != first_source
    c.write("relay.py", stale_epoch)
    report = c.verify("old_epoch", FIRST, "delivery", first_base, "FAIL")
    checks = {row["name"]: row["status"] for row in report["checks"]}
    assert checks["ingress"] == "PASS" and checks["transport"] == "FAIL", checks
    c.write("relay.py", first_source)
    c.verify("first_candidate", FIRST, "delivery", first_base)
    first_archive = c.archive(FIRST)
    policy["performance_contracts"] = {"relay-budget": "perf/relay-budget.json"}
    c.write_json(".ai/policy.json", policy)
    c.verify("first_archived", FIRST, "delivery", first_base)
    accepted = c.commit("Archive state extraction and register the accepted partner contract")
    c.timeline.update(first_base=first_base, first_archive=first_archive, first_commit=accepted,
                      first_plan=c.artifact(first_archive + "/behavior-plan.json"))

    fresh = workspace / "fresh"
    c.git("worktree", "add", "--detach", str(fresh), accepted)
    c.root = fresh
    assert c.git("status", "--porcelain") == "" and not (fresh / ".ai/runtime/runs").exists()
    prefix = work(c, SECOND, "feature", "Add an ordered batch entry sharing per-event state and exception behavior.",
                  ["relay.py", "settings.py", "tests/"], "relay-batch", "Batch ingress (REQ-RELAY-002)",
                  ("A batch SHALL share device state with scalar ingress and stop at the first invalid event.",
                   "An invalid event follows an accepted event", "batch ingress receives accepted, invalid and later input",
                   "the prior event remains accepted, the error propagates and later inputs remain unprocessed"), feature_only=True)
    brief = (fresh / prefix / "proposal.md").read_bytes()
    assert b"performance" not in brief and b"consumer" not in brief
    assert not any((fresh / prefix / name).exists() for name in ("design.md", "behavior-plan.json"))
    discovered = c.verify("feature_discovery", SECOND, "ready", accepted, "FAIL")
    assert "inherited-consumer" in code_set(discovered) and discovered["performance"]["contracts"][0]["id"] == "relay-budget"
    inherited, = discovered["inherited_consumers"]
    accepted_plan = c.read(inherited["archive"])
    describe_verification(c, prefix)
    copied(c, "tests/test_batch.py")
    second = plan(expectations, include_batch=True)
    second["cases"] = accepted_plan["cases"] + [row for row in second["cases"] if row["effect"] == "target"]
    c.write_json(f"{prefix}/behavior-plan.json", second)
    policy["checks"].append(check("batch", "delivery"))
    policy["requirements"]["REQ-RELAY-002"] = {"type": "automated", "checks": ["batch"]}
    c.write_json(".ai/policy.json", policy)
    c.review_original(PATHS)
    c.verify("second_original", SECOND, "ready", accepted)
    copied(c, "relay.py")
    ordinary = c.ark("check", "--base", accepted)
    ordinary_row, = [row for row in ordinary["changes"] if row.get("change") == SECOND]
    c.record("feature_ordinary_check", c.read(f'.ai/runtime/runs/{ordinary_row["run_id"]}/result.json'))
    assert ordinary_row["inherited_consumers"] and exception_states(ordinary_row) == ["APPLICABLE", "EXPIRED"]
    c.verify("only_ingress", SECOND, "delivery", accepted, "PENDING", checks=("ingress", "partner-measure"))
    raw = next(row["artifact"]["raw"] for row in c.runs["first_candidate"]["checks"] if row["name"] == "transport")
    c.write(".ai/runtime/old-cases.json", raw)
    runner = (fresh / "tests/observe.py").read_text()
    c.write("tests/observe.py", "import pathlib, sys\nif sys.argv[1] == 'transport':\n"
            "    pathlib.Path(sys.argv[2]).write_bytes(pathlib.Path('.ai/runtime/old-cases.json').read_bytes())\n"
            "    sys.exit(0)\n" + runner)
    stale = c.verify("stale_observation", SECOND, "delivery", accepted, "PENDING")
    assert "exact ARK_RUN_ID" in next(row["case_execution"]["reason"] for row in stale["checks"] if row["name"] == "transport")
    c.runs["stale_observation"]["submitted_case_report"] = c.artifact(".ai/runtime/old-cases.json")
    c.write("tests/observe.py", runner)

    missing = {**second, "cases": [row for row in second["cases"] if row["id"] != "R02"]}
    c.write_json(f"{prefix}/behavior-plan.json", missing)
    assert "inherited-consumer" in code_set(c.verify("omitted_consumer", SECOND, "delivery", accepted, "FAIL"))
    c.write_json(f"{prefix}/behavior-plan.json", second)
    archive_plan = first_archive + "/behavior-plan.json"
    fixed_archive = (fresh / archive_plan).read_text()
    c.write(archive_plan, fixed_archive + "\n")
    assert "consumer-continuity-history" in code_set(c.verify("changed_archive", SECOND, "delivery", accepted, "FAIL"))
    c.write(archive_plan, fixed_archive)

    original_settings = (fresh / "settings.py").read_text()
    c.write("settings.py", original_settings + "\n# Outside the temporary operation's only path.\n")
    outside = c.verify("exception_outside_scope", SECOND, "delivery", accepted)
    assert exception_states(outside) == ["OUTSIDE_SCOPE"] * 2
    c.write("settings.py", original_settings)
    batch_source = (fresh / "relay.py").read_text()
    c.write("relay.py", batch_source.replace("        return [self.accept(payload) for payload in payloads]",
                                            "        import time\n        time.sleep(0.06)\n"
                                            "        return [self.accept(payload) for payload in payloads]"))
    slow = c.verify("applicable_exception_breach", SECOND, "delivery", accepted, "FAIL")
    assert exception_states(slow) == ["APPLICABLE", "EXPIRED"]
    assert all(row["status"] == "PASS" for row in slow["checks"])
    assert slow["performance"]["contracts"][0]["metrics"][0]["absolute"]["status"] == "FAIL"
    c.write("relay.py", batch_source)
    c.verify("second_candidate", SECOND, "delivery", accepted)
    c.write(archive_plan, fixed_archive + "\n")
    blocked = c.ark("change", "close", SECOND, state="FAIL")
    assert "archived consumer declaration" in blocked["error"]
    c.timeline["close_with_changed_archive"] = {"status": blocked["status"], "error": blocked["error"]}
    c.write(archive_plan, fixed_archive)
    second_archive = c.archive(SECOND)
    c.verify("second_archived", SECOND, "delivery", accepted)
    second_commit = c.commit("Archive batch ingress with inherited and new downstream observations")
    c.timeline.update(second_base=accepted, second_archive=second_archive, second_commit=second_commit,
                      second_plan=c.artifact(second_archive + "/behavior-plan.json"),
                      initial_feature_brief_sha256=sha(brief), initial_feature_design="absent",
                      inherited_plan_source=inherited["archive"], fresh_worktree_clean=True)

    c.write("release-notes.md", "# Editorial wording only\n")
    light = c.ark("check", "--base", second_commit)
    assert light["executed_check_count"] == 0 and not any("performance" in row for row in light["changes"])
    c.timeline["unrelated_prose"] = {"status": light["status"], "executed_check_count": light["executed_check_count"]}
    (fresh / "release-notes.md").unlink()

    work(c, "next-relay-change", "maintenance", "Revisit the relay entry behavior.",
         ["relay.py"], "relay-next", "Relay result (REQ-RELAY-003)",
         ("A relay SHALL retain state.", "Review later work", "an event arrives", "the same state is retained"))
    later = c.verify("next_discovery", "next-relay-change", "ready", second_commit, "FAIL")
    archives = {name for item in later["inherited_consumers"] for name in item["consumers"]["event-transport"]}
    assert archives == {"R01", "R02", "R03", "R04", "R05"} and len(later["inherited_consumers"]) == 2
    assert not c.git("remote") and not (fresh / ".github").exists()
    return {"schema_version": 1, "status": "PASS", "fixture": frozen["id"], "frozen_sha256": sha(CASES.read_bytes()),
            "toolkit_base": BASE, "core_sha256": sha((fresh / "hack/ai/ark.py").read_bytes()),
            "python": platform.python_version(), "platform": sys.platform, "machine": platform.machine(),
            "openspec": c.native("--version"), "external_peer": "NOT_RUN", "production_load": "NOT_RUN",
            "model_session": "NOT_RUN", "i4_holdout": "NOT_RUN", "agreement": budget,
            "timeline": c.timeline, "runs": c.runs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--openspec", default="openspec")
    parser.add_argument("--workspace", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    workspace = args.workspace.resolve() if args.workspace else Path(tempfile.mkdtemp(prefix="ark-i3-"))
    workspace.mkdir(parents=True, exist_ok=True)
    if any(workspace.iterdir()):
        raise SystemExit("Use an empty workspace.")
    cli = shutil.which(args.openspec)
    if not cli:
        raise SystemExit("Supply the local OpenSpec 2.0.0 executable.")
    result = qualify(workspace, cli)
    args.output.write_text(text_json(result), encoding="utf-8")
    print(json.dumps({"status": result["status"], "workspace": str(workspace), "output": str(args.output)}))


if __name__ == "__main__":
    main()
