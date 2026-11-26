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
CHANNEL_SCOPE = "config/relay"
CHANNEL = f"{CHANNEL_SCOPE}/channel.md"
ANNOTATIONS = f"{CHANNEL_SCOPE}/annotations.md"
ANNOTATIONS_ORIGINAL = "# Transport annotations\nKeep both device streams observable.\n"
PROFILE = f"{CHANNEL_SCOPE}/profile.md"
PROFILE_ORIGINAL = "# Relay profile\nUse the ordinary relay workload.\n"
EXCLUDED_PROFILE = f"{CHANNEL_SCOPE}/separate-profile.md"
SIDE_PROFILE = "docs/side-profile.md"
SCOPE_WORDING = "docs/scope-wording.md"
CHANNEL_ORIGINAL = "# Transport channel\nmode: native\ngeneration: 1\n"
CHANNEL_ADVANCED = "# Transport channel\nmode: native\ngeneration: 2\n"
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
        self.environment = {}

    def run(self, *args, code=0, json_out=False):
        env = {**os.environ, "OPENSPEC_TELEMETRY": "0", "DO_NOT_TRACK": "1", "CI": "1",
               "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": str(self.root), **self.environment}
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
            row["execution"] = {key: execution[key] for key in ("status", "required", "reason", "format", "run_id") if key in execution}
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
                              f"Expires: {deadline}\nException-Scope: relay.py, perf/rename-source.md\n"
                              "Recovery: Restore scalar ingress for the operational trial and remeasure the standard gate.")
                 for relative, deadline in zip(exceptions, (expiry, expired))}
    return documents, {"schema_version": 1, "id": "relay-budget", "source": {"path": "perf/partner.md", "clause": "PARTNER-RELAY-01"},
                       "paths": [*PATHS, "perf/rename-source.md"], "inputs": ["perf/collect.py"], "check": "partner-measure", "exceptions": exceptions,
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
                       **({"observation_inputs": ["tests/consumer-contract.md"]} if group == "transport" else {}),
                       "observations": {group: [identity]}})
    return {"continuity": [*PATHS, CHANNEL_SCOPE], "consumers": {"event-transport": ids}, "cases": output}


def copied(consumer, relative):
    consumer.write(relative, (SOURCE / relative).read_text())


def code_set(report):
    return {item.get("code") for item in report.get("findings", [])}


def exception_states(report):
    contract, = report["performance"]["contracts"]
    return [row["status"] for row in contract["operational_exceptions"]]



def ordinary_evidence(c, label, base=(), state="PASS"):
    report = c.ark("check", *base, state=state)
    c.timeline[label] = {"status": report["status"], "executed_check_count": report["executed_check_count"],
                         "changes": [{key: row[key] for key in ("status", "code", "change", "phase", "paths") if key in row}
                                     for row in report["changes"]]}
    return report


def qualify_approved_replacement(c, base, policy, workspace):
    replacement = "revise-observation"
    c.native("new", "change", replacement, "--json")
    directory = f"openspec/changes/{replacement}"
    c.write(f"{directory}/proposal.md", "# Revise the accepted observation\nKind: maintenance\nScope: `tests/operator_observer/`\n")
    describe_verification(c, directory)
    observer = "tests/operator_observer/__main__.py"
    implementation = "tests/operator_observer/__init__.py"
    c.write(implementation, '"""Reviewed local transport observer."""\n')
    c.write(observer, (ROOT / "tools/fixtures/i3-continuity/revised_observe.py").read_text())
    revised_check = {"name": "revised", "cwd": "tests", "argv": ["{python}", "-m", "operator_observer", "{case_report}"],
                     "case_report": {"format": "junit"}}
    policy["checks"].append(revised_check)
    c.write_json(".ai/policy.json", policy)
    receipt = c.read(f".ai/consumer-acceptance/{SECOND}.json")["record"]
    old = next(row for row in receipt["assertions"] if row["id"] == "R02")
    kept = [{**case, "effect": "preserve"} for case in receipt["plan"]["cases"] if case["id"] != "R02"]
    decision = "docs/adr/0004-revised-observer.md"
    revised = {"id": "R02-revised", "effect": "target", "source": "transport.py",
               "expected": "A rejected shrink preserves state, a valid change emits epoch 1, and a retry emits nothing.",
               "replaces": "R02", "decision": decision, "before_checks": ["transport"],
               "before_expected": old["assertion"]["expected"], "checks": ["revised"], "fixtures": ["tests/test_downstream.py"],
               "observation_inputs": ["tests/observe.py"],
               "observations": {"transport": ["R02"], "revised": ["transport::revised_epoch"]}}
    new = {"continuity": ["relay.py"], "consumers": {"event-transport": [case["id"] for case in [*kept, revised]]},
           "cases": [*kept, revised]}
    c.write_json(f"{directory}/behavior-plan.json", new)
    c.write(decision, adr("Review revised observation", "A review of both observations is required."))
    c.review_original(PATHS)
    observer_text = (c.root / observer).read_text()
    (c.root / observer).unlink()
    unresolved = c.verify("module_entry_missing", replacement, "ready", base, "PENDING")
    assert "consumer-continuity" in code_set(unresolved) and "revised" not in {row["name"] for row in unresolved["checks"]}
    c.write(observer, observer_text)
    blocked = c.verify("replacement_unapproved", replacement, "ready", base, "FAIL")
    assert "inherited-consumer" in code_set(blocked)
    target = next(row for row in blocked["consumer_acceptance"]["assertions"] if row["id"] == revised["id"])
    for relative in (implementation, observer):
        assert target["assertion"]["files"][relative] == c.artifact(relative)["sha256"]
    assert target["assertion"]["module_entries"] == {"revised": [implementation, observer]}
    c.timeline["module_binding"] = {path: c.artifact(path) for path in (implementation, observer)}
    c.write(decision, adr("Review revised observation", "Agree to retain the stronger transport assertion.\n\n"
            f"Consumer-Transition: event-transport R02 {old['identity']} {target['identity']}"))
    for mode, args in (("default", ()), ("explicit", ("--base", base))):
        missing = c.ark("verify", "--change", replacement, "--phase", "delivery", *args, state="PENDING")
        assert "consumer-original" in code_set(missing)
        c.record(f"replacement_no_ready_{mode}", missing)
    missing_check = ordinary_evidence(c, "replacement_no_ready_check", ("--base", base), "PENDING")
    assert any(row.get("change") == replacement and "consumer-original" in code_set(row) for row in missing_check["changes"])
    original_runtime = (c.root / "relay.py").read_text()
    c.write("relay.py", original_runtime + "\n# The affected runtime already changed before test-only characterization.\n")
    late = c.verify("replacement_ready_on_modified_runtime", replacement, "ready", base, "FAIL")
    assert "consumer-original" in code_set(late)
    c.write("relay.py", original_runtime)
    proof = f"{directory}/consumer-original.json"
    qualify_original_inputs(c, replacement, base, proof)
    c.write(f"{directory}/proposal.md", "# Revise the accepted observation\nKind: maintenance\n"
            f"Scope: `tests/operator_observer/`, `relay.py` and `{CHANNEL}`\n")
    base = advance_consumer_baseline(c, replacement, base, proof, workspace)
    first = c.verify("replacement_delivery", replacement, "delivery", base)
    raw = next(row["case_execution"]["report"] for row in first["checks"] if row["name"] == "revised")
    c.environment["ARK_I3_FIXTURE_JUNIT_SAMPLE"] = str(c.root / raw)
    try:
        stale = c.verify("stale_junit", replacement, "delivery", base, "PENDING")
    finally:
        del c.environment["ARK_I3_FIXTURE_JUNIT_SAMPLE"]
    stale_row = next(row for row in stale["checks"] if row["name"] == "revised")
    assert "exact ARK_RUN_ID" in stale_row["case_execution"]["reason"]
    c.runs["stale_junit"]["submitted_case_report"] = c.artifact(raw)
    c.verify("replacement_current", replacement, "delivery", base)
    c.record("replacement_current_default", c.ark("verify", "--change", replacement, "--phase", "delivery"))
    c.write(proof, c.timeline["forward_previous_baseline"]["raw"])
    blocked_close = c.ark("change", "close", replacement, state="FAIL")
    assert "original consumer observation proof" in blocked_close["error"]
    c.timeline["close_wrong_baseline"] = blocked_close
    (c.root / proof).unlink()
    blocked_close = c.ark("change", "close", replacement, state="FAIL")
    assert "original consumer observation proof" in blocked_close["error"]
    c.timeline["close_missing_original"] = blocked_close
    c.write(proof, c.timeline["forward_original"]["raw"])
    assert c.ark("change", "close", replacement, state="PENDING")["state"] == "native-archive-required"
    c.native("archive", replacement, "--yes", "--json")
    outcome = c.commit("Accept the explicitly reviewed downstream observation")
    c.timeline["approved_replacement"] = {"old": old["identity"], "new": target["identity"], "commit": outcome,
                                          "receipt": c.artifact(f".ai/consumer-acceptance/{replacement}.json")}
    following = workspace / "following-replacement"
    c.git("worktree", "add", "--detach", str(following), outcome)
    c.root = following
    assert c.git("status", "--porcelain") == "" and not (following / ".ai/runtime/runs").exists()
    next_id = "verify-revised-future"
    c.native("new", "change", next_id, "--json")
    prefix = f"openspec/changes/{next_id}"
    c.write(f"{prefix}/proposal.md", f"# Later continuation\nKind: maintenance\nScope: `{CHANNEL}`\n")
    describe_verification(c, prefix)
    preserved = [{**case, "effect": "preserve"} for case in new["cases"]]
    narrow = {**new, "cases": [case for case in preserved if case["id"] != revised["id"]],
              "consumers": {"event-transport": [case["id"] for case in preserved if case["id"] != revised["id"]]}}
    c.write_json(f"{prefix}/behavior-plan.json", narrow)
    missing = c.verify("older_coverage_missing_replacement", next_id, "ready", outcome, "FAIL")
    assert any(row["code"] == "inherited-consumer" and "case R02-revised" in row["message"] for row in missing["findings"])
    c.write_json(f"{prefix}/behavior-plan.json", {**new, "cases": preserved})
    c.verify("replacement_survives_archive", next_id, "ready", outcome)
    c.write(CHANNEL, CHANNEL_ADVANCED + "<!-- Checked through the original runtime-only path. -->\n")
    continuation = c.ark("check", "--base", outcome)
    row, = [row for row in continuation["changes"] if row.get("change") == next_id]
    observed = c.read(f'.ai/runtime/runs/{row["run_id"]}/result.json')
    assert any(check["name"] == "revised" and check["case_execution"]["required"] == ["transport::revised_epoch"]
               for check in observed["checks"])
    c.record("older_coverage_executes_replacement", observed)
    c.write(CHANNEL, CHANNEL_ADVANCED)
    c.write(implementation, (c.root / implementation).read_text() + "# Modified the executed package initialization.\n")
    assert "inherited-consumer" in code_set(c.verify("module_implementation_drift", next_id, "delivery", outcome, "FAIL"))
    c.write(implementation, c.timeline["module_binding"][implementation]["raw"])
    shutil.rmtree(c.root / prefix)
    c.write("filing-notes.md", "# Ordinary text after the archived replacement\n")
    assert ordinary_evidence(c, "narrow_replacement_prose", ("--base", outcome))["executed_check_count"] == 0
    (c.root / "filing-notes.md").unlink()
    qualify_reverse_replacement(c, outcome, policy)


def qualify_original_inputs(c, replacement, base, proof):
    sample = (sys.executable, "-c", "from transport import Transport; peer = Transport(); "
              "peer.publish('events', {'epoch': 1}); print(peer.sent[0][0])")
    ordinary = c.run(*sample)
    c.write(CHANNEL, CHANNEL_ORIGINAL.replace("mode: native", "mode: alternate"))
    altered = c.run(*sample)
    assert (ordinary, altered) == ("events", "alternate:events")
    c.timeline["markdown_output"] = {"original": ordinary, "changed": altered}
    cases = [("markdown_runtime", CHANNEL, None), ("observer", "tests/observe.py", "# Revised observer bytes.\n"),
             ("declared_input", "tests/consumer-contract.md", "Different declared input.\n")]
    for label, path, edit in cases:
        prior = CHANNEL_ORIGINAL if edit is None else (c.root / path).read_text()
        if edit is not None:
            c.write(path, prior + edit)
        report = c.verify(f"ready_rejects_{label}", replacement, "ready", base, "FAIL")
        assert "consumer-original" in code_set(report) and not (c.root / proof).exists()
        assert not any(row["status"] == "PASS" and "case_execution" in row for row in report["checks"])
        c.write(path, prior)


def advance_consumer_baseline(c, replacement, base, proof, workspace):
    c.verify("replacement_original_previous_baseline", replacement, "ready", base)
    c.timeline["forward_previous_baseline"] = c.artifact(proof)
    anchor = str(Path(proof).parent / "baseline-anchor.json")
    prior_anchor = c.read(anchor)
    draft_ref = c.commit("Save the reviewed observer plan and its original sample")
    draft = c.root
    newer = workspace / "advance-accepted-baseline"
    c.git("worktree", "add", "--detach", str(newer), base)
    c.root = newer
    previous = c.read(f".ai/consumer-acceptance/{SECOND}.json")["record"]["plan"]
    acceptance = {}
    for label, change, scope in (
        ("independent_runtime", "advance-channel-generation", [CHANNEL, ANNOTATIONS]),
        ("restore_runtime_input", "restore-channel-annotations", [ANNOTATIONS]),
    ):
        starting = c.git("rev-parse", "HEAD")
        archived = qualify_repeated_runtime_delivery(c, label, change, scope, starting, previous)
        acceptance[label] = archived
    accepted = acceptance["restore_runtime_input"]["archive_commit"]
    c.timeline["repeated_runtime_delivery"] = acceptance
    c.timeline["advanced_baseline"] = {"previous": base, "current": accepted, "input": c.artifact(CHANNEL)}
    qualify_runtime_archive_provenance(c, replacement, base, draft_ref, accepted, workspace)
    qualify_effective_archive_scope(c, base, draft_ref, workspace)
    c.root = draft
    c.git("rebase", "--onto", accepted, base)
    for mode, args in (("default", ()), ("explicit", ("--base", accepted)), ("previous_base", ("--base", base))):
        old = c.ark("verify", "--change", replacement, "--phase", "delivery", *args, state="PENDING")
        assert "consumer-original" in code_set(old)
        c.record(f"stale_baseline_{mode}", old)
    checked = ordinary_evidence(c, "stale_baseline_check", ("--base", accepted), "PENDING")
    assert any(row.get("change") == replacement and "consumer-original" in code_set(row) for row in checked["changes"])
    wrong_ready = c.verify("ready_previous_baseline", replacement, "ready", base, "PENDING")
    assert "consumer-original" in code_set(wrong_ready) and c.artifact(proof) == c.timeline["forward_previous_baseline"]
    c.verify("replacement_original", replacement, "ready", accepted)
    c.timeline["forward_original"] = c.artifact(proof)
    current_anchor = c.read(anchor)
    assert prior_anchor["snapshot"] != current_anchor["snapshot"] and (c.root / prior_anchor["snapshot"]).is_file()
    c.timeline["refreshed_anchor"] = {"original": c.artifact(prior_anchor["snapshot"]),
                                     "renewed": c.artifact(current_anchor["snapshot"])}
    assert c.timeline["forward_original"]["sha256"] != c.timeline["forward_previous_baseline"]["sha256"]
    prepared = c.commit("Carry the changed accepted baseline and newly executed proof")
    handoff = workspace / "proof-handoff"
    c.git("worktree", "add", "--detach", str(handoff), prepared)
    c.root = handoff
    assert c.git("status", "--porcelain") == "" and not (handoff / ".ai/runtime/runs").exists()
    c.record("same_baseline_worktree", c.ark("verify", "--change", replacement, "--phase", "delivery", "--base", prepared))
    return accepted


def qualify_runtime_archive_provenance(c, replacement, base, draft_ref, accepted, workspace):
    original = c.root
    results = {}
    for label in ("wrong_owner", "wrong_predecessor", "wrong_digest", "missing_receipt"):
        c.git("worktree", "add", "--detach", str(workspace / label), accepted)
        c.root = workspace / label
        published = c.read(".ai/established.json")
        row = published["consumer_inputs"][ANNOTATIONS]
        if label == "wrong_owner":
            row["change"] = FIRST
        elif label == "wrong_predecessor":
            row["previous"] = {"change": FIRST, "sha256": row["sha256"]}
        elif label == "wrong_digest":
            row["sha256"] = "f" * 64
        else:
            receipt, = (c.root / "openspec/changes/archive").glob("*-restore-channel-annotations/consumer-runtime.json")
            receipt.unlink()
        c.write_json(".ai/established.json", published)
        actual_sha = c.artifact(ANNOTATIONS)["sha256"]
        assert (row["sha256"] == actual_sha) == (label != "wrong_digest")
        c.git("add", "-A")
        c.git("commit", "--amend", "--no-edit")
        candidate = c.git("rev-parse", "HEAD")
        c.git("worktree", "add", "--detach", str(workspace / (label + "-successor")), draft_ref)
        c.root = workspace / (label + "-successor")
        c.git("rebase", "--onto", candidate, base)
        report = c.verify(f"runtime_provenance/{label}", replacement, "ready", candidate, "PENDING")
        assert "consumer-original" in code_set(report)
        results[label] = {"record": row, "file_sha256": actual_sha, "comparison": candidate}
    c.root = original
    c.timeline["runtime_archive_provenance"] = results


def qualify_effective_archive_scope(c, base, draft, workspace):
    original = c.root
    plan = c.read(f".ai/consumer-acceptance/{SECOND}.json")["record"]["plan"]
    scope = [CHANNEL_SCOPE, "relay.py"]
    observations = {}
    for mode in ("fallback", "explicit"):
        c.root = original
        change = f"archive-scope-{mode}"
        directory = workspace / change
        prior = observations["fallback"]["archive"] if mode == "explicit" else base
        c.git("worktree", "add", "--detach", str(directory), prior)
        c.root = directory
        policy = c.read(".ai/policy.json")
        policy["source_paths"] = scope
        c.write_json(".ai/policy.json", policy)
        if mode == "fallback":
            with (directory / ".gitignore").open("a") as ignore:
                ignore.write("\n/editorial/\n")
        c.review_original(["relay.py"])
        configured = c.commit("Set the effective source paths before accepting a Change")
        prepared = prepare_runtime_preservation(c, change, plan, scope if mode == "explicit" else None)
        with (directory / prepared / "proposal.md").open("a") as proposal:
            proposal.write("\nThe neutral `editorial` label describes documentation context.\n")
        c.verify(f"archive_scope/{mode}/original", change, "ready", configured)
        c.commit("Record the original report")
        c.write(PROFILE, PROFILE_ORIGINAL + f"Preserve the local relay workload in the {mode} scope control.\n")
        candidate = c.commit("Commit the managed input before the first delivery")
        checked = ordinary_evidence(c, f"archive_scope/{mode}/narrow_check", ("--base", candidate))
        assert [PROFILE] == checked["behavior_files"]
        c.verify(f"archive_scope/{mode}/narrow_delivery", change, "delivery", candidate)
        workspace_scope = []
        if mode == "fallback":
            (directory / "editorial").mkdir()
            for case in ("empty", "ignored"):
                if case == "ignored":
                    c.write("editorial/README.md", "# Independent wording\n")
                    assert c.git("check-ignore", "editorial/README.md") == "editorial/README.md"
                probe = c.verify(f"archive_scope/fallback/{case}/delivery", change, "delivery", candidate)
                workspace_scope.append({"case": case, "scope_inputs": probe["scope_inputs"]})
            shutil.rmtree(directory / "editorial")
        report = c.record(f"archive_scope/{mode}/delivery", c.ark("verify", "--phase", "delivery", "--change", change))
        archive = c.archive(change)
        archived = c.commit("Publish the verified runtime change and receipt")
        receipt_rel = f"{archive}/consumer-runtime.json"
        context_rel = f"{archive}/consumer-scope.json"
        summary = {"archive": archived, "receipt": c.artifact(receipt_rel), "context": c.artifact(context_rel)}
        receipt = c.read(receipt_rel)["record"]
        assert receipt["inputs"] == report["consumer_runtime_inputs"]
        assert receipt["scope_acceptance_sha256"] == summary["context"]["sha256"]
        assert c.read(context_rel)["scope_inputs"] == report["scope_inputs"]
        if mode == "explicit":
            previous = json.loads(observations["fallback"]["receipt"]["raw"])["record"]["inputs"][PROFILE]
            assert receipt["inputs"][PROFILE]["previous"] == {key: previous[key] for key in ("change", "sha256")}
        refs = {"valid": archived}
        if mode == "fallback":
            assert all(row["scope_inputs"] == report["scope_inputs"] for row in workspace_scope)
            summary["workspace_scope"] = workspace_scope
            prepare_runtime_preservation(c, "archive-scope-unrelated", plan, None, PROFILE)
            c.record("archive_scope/unrelated/verify",
                     c.ark("verify", "--phase", "ready", "--change", "archive-scope-unrelated"))
            c.commit("Record the unrelated draft before editorial work")
            with (c.root / "README.md").open("a") as readme:
                readme.write("\nStand-alone relay wording.\n")
            light = c.ark("check")
            assert light["executed_check_count"] == 0
            summary["readme"] = {"status": light["status"], "checks": light["executed_check_count"]}
            c.verify("archive_scope/unrelated/delivery", "archive-scope-unrelated", "delivery", archived)
            unrelated_archive = c.archive("archive-scope-unrelated")
            assert not (c.root / unrelated_archive / "consumer-runtime.json").exists()
            refs["unrelated"] = c.commit("Archive independent wording without a runtime receipt")
            summary["publication"] = qualify_scope_publications(c, workspace, archived, receipt_rel, context_rel)
            refs.update({label: value["head"] for label, value in summary["publication"].items()})
            for defect in ("wrong_scope", "missing_receipt", "missing_scope_inputs", "wrong_scope_revision"):
                bad = workspace / f"archive-scope-{defect}"
                c.root = directory
                c.git("worktree", "add", "--detach", str(bad), archived)
                c.root = bad
                if defect == "missing_receipt":
                    (bad / receipt_rel).unlink()
                elif defect == "wrong_scope":
                    incorrect = {**receipt, "scope": {**receipt["scope"], "scope": ["relay.py"]}}
                elif defect == "missing_scope_inputs":
                    (bad / context_rel).unlink()
                else:
                    proof = c.read(context_rel)
                    proof["scope_inputs"]["revision"] = "f" * 40
                    c.write_json(context_rel, proof)
                    incorrect = {**receipt, "scope_acceptance_sha256": c.artifact(context_rel)["sha256"]}
                if defect in {"wrong_scope", "wrong_scope_revision"}:
                    c.write_json(receipt_rel, {"record": incorrect, "sha256": sha(text_json(incorrect).encode())})
                c.git("add", "-A")
                c.git("commit", "--amend", "--no-edit")
                refs[defect] = c.git("rev-parse", "HEAD")
        summary["successors"] = {}
        for scenario, ref in refs.items():
            repo = directory if scenario in {"valid", "unrelated"} else workspace / f"archive-scope-{scenario}"
            c.root = repo
            # Transfer a detached local HEAD as a complete clone, including refs and all evidence.
            c.git("update-ref", "refs/heads/continuity-fixture", ref)
            clone = workspace / f"archive-scope-{mode}-{scenario}-successor"
            c.git("clone", "--no-local", "--branch", "continuity-fixture", str(repo), str(clone))
            c.root = clone
            c.git("remote", "remove", "origin")
            c.git("config", "user.email", "fixture@local.invalid")
            c.git("config", "user.name", "Relay fixture")
            assert c.git("status", "--porcelain") == "" and not (clone / ".ai/runtime/runs").exists()
            copied = workspace / f"archive-scope-{mode}-{scenario}-draft"
            c.run("git", "-C", str(original), "worktree", "add", "--detach", str(copied), draft)
            prefix = "openspec/changes/revise-observation"
            for relative in [f"{prefix}/{name}" for name in ("proposal.md", "design.md", "tasks.md", "behavior-plan.json")] + [
                    "docs/adr/0004-revised-observer.md", "tests/operator_observer/__main__.py", "tests/operator_observer/__init__.py"]:
                c.write(relative, (copied / relative).read_text())
            c.write_json(".ai/policy.json", {**c.read(".ai/policy.json"), "source_paths": PATHS,
                                             "checks": json.loads((copied / ".ai/policy.json").read_text())["checks"]})
            c.review_original(PATHS)
            draft_ref = None
            if mode == "fallback" and scenario == "valid":
                draft_ref = c.commit("Keep the same successor inputs for both tree views")
            state = "PASS" if scenario in {"valid", "unrelated", "split", "together"} else "PENDING"
            ready = c.verify(f"archive_scope/{mode}/{scenario}/ready", "revise-observation", "ready", ref, state)
            assert ("consumer-original" in code_set(ready)) == (state == "PENDING")
            result = {"ref": ref, "clean": True}
            if state == "PASS":
                proof = c.artifact(f"{prefix}/consumer-original.json")
                runtime = json.loads(proof["raw"])["proof"]["baseline"]["runtime"]
                accepted = receipt["inputs"][PROFILE]
                assert runtime[PROFILE] == {key: accepted[key] for key in ("change", "sha256")}
                result["original"] = proof
                if draft_ref:
                    summary["tree_view"] = qualify_scope_tree_view(c, workspace, ref, draft_ref, prefix, proof)
            summary["successors"][scenario] = result
        observations[mode] = summary
    c.root = original
    c.timeline["effective_archive_scope"] = observations


def qualify_scope_publications(c, workspace, archived, receipt, context):
    original = c.root
    results = {}
    path = "editorial/README.md"
    for label in ("split", "together"):
        c.root = original
        checkout = workspace / f"archive-scope-{label}"
        c.git("worktree", "add", "--detach", str(checkout), archived)
        c.root = checkout
        c.write(path, "# Independent wording\n")
        c.git("add", "-f", path)
        if label == "split":
            head = c.commit("Publish independent wording after acceptance")
        else:
            c.git("commit", "--amend", "--no-edit")
            head = c.git("rev-parse", "HEAD")
        results[label] = {"head": head, "tree": c.git("rev-parse", head + "^{tree}"),
                          "receipt_sha256": c.artifact(receipt)["sha256"], "context_sha256": c.artifact(context)["sha256"]}
    assert results["split"]["head"] != results["together"]["head"]
    assert {key: value for key, value in results["split"].items() if key != "head"} == {
        key: value for key, value in results["together"].items() if key != "head"}
    c.root = original
    return results


def qualify_native_scope_contract(c, accepted, workspace):
    original = c.root
    enrolled = c.read(f".ai/consumer-acceptance/{SECOND}.json")["record"]["plan"]
    rows = {}
    for entry in ("ordinary", "consumer"):
        asset = "review-notes" if entry == "ordinary" else "config"
        for mode in ("explicit", "default", "inferred"):
            c.root = original
            name = f"scope-contract-{entry}-{mode}"
            label = f"scope_contract/{entry}/{mode}"
            checkout = workspace / name
            c.git("worktree", "add", "--detach", str(checkout), accepted)
            c.root = checkout
            policy = c.read(".ai/policy.json")
            policy["source_paths"] = [asset]
            c.write_json(".ai/policy.json", policy)
            if entry == "ordinary":
                c.write(f"{asset}/README.md", "# Review notes\n")
            base = c.commit("Set a versioned source directory and its policy")
            plan = enrolled if entry == "consumer" else {"cases": [], "consumers": {}}
            directory = prepare_runtime_preservation(c, name, plan, [asset] if mode == "explicit" else None)
            with (c.root / directory / "proposal.md").open("a") as proposal:
                proposal.write("Preserves: Relay outputs, event order, and failure handling.\n")
                if mode == "inferred":
                    proposal.write(f"Record changes in `{asset}`.\n")
            if entry == "consumer":
                path = f"{directory}/behavior-plan.json"
                c.write_json(path, {**c.read(path), "continuity": [CHANNEL_SCOPE]})
            c.verify(f"{label}/ready", name, "ready", base)
            if entry == "consumer":
                c.write(PROFILE, PROFILE_ORIGINAL + f"Preserved runtime for {mode}.\n")
            else:
                c.write(f"{asset}/manual.md", "# Local documentation\n")
            c.commit("Record candidate inputs before verification")
            scope = f"{directory}/consumer-scope.json"
            receipt = f".ai/consumer-acceptance/{name}.json"
            runtime = f"{directory}/consumer-runtime.json"
            row = {"has_scope_evidence": True, "rounds": {}}
            for iteration in ("first", "again"):
                current = c.git("rev-parse", "HEAD")
                result = c.verify(f"{label}/{iteration}", name, "delivery", current)
                close = c.ark("change", "close", name, state="PENDING")
                assert close["state"] == "native-archive-required"
                evidence = c.artifact(scope)
                proof = json.loads(evidence["raw"])
                assert proof["run_id"] == result["run_id"] and proof["fingerprint"] == result["fingerprint"]
                assert proof["scope_inputs"]["revision"] == current
                assert proof["scope_inputs"]["inferred_paths"] == ([asset] if mode == "inferred" else [])
                final = f"{directory}/native-delivery.json"
                item = {"scope": evidence, "final": c.artifact(final), "attempt": result["native_delivery_attempt"]}
                assert c.ark("change", "close", name, state="PENDING")["state"] == "native-archive-required"
                assert c.artifact(scope) == evidence and c.artifact(final) == item["final"]
                if entry == "consumer":
                    item.update(receipt=c.artifact(receipt), runtime=c.artifact(runtime))
                    assert c.read(receipt)["record"]["delivery"]["scope_acceptance_sha256"] == evidence["sha256"]
                    assert c.read(runtime)["record"]["scope_acceptance_sha256"] == evidence["sha256"]
                row["rounds"][iteration] = item
                if iteration == "first":
                    c.write("README.md", "# Independent revision between deliveries\n")
                    c.commit("Commit the first verified handoff before the next delivery")
            archive = c.archive(name)
            published = c.commit("Publish the final native archive")
            reopened = workspace / f"{name}-reopened"
            c.git("worktree", "add", "--detach", str(reopened), published)
            c.root = reopened
            assert not (reopened / ".ai/runtime/runs").exists()
            verification = c.verify(f"{label}/archived", name, "delivery", published)
            assert verification["specification_state"] == "current-after-archive"
            assert c.artifact(f"{archive}/consumer-scope.json") == row["rounds"]["again"]["scope"]
            assert c.artifact(f"{archive}/native-delivery.json") == row["rounds"]["again"]["final"]
            assert verification["native_delivery_attempt"] == row["rounds"]["again"]["attempt"]
            c.git("restore", "--", f"{archive}/verification.json", f"{archive}/verify-report.md")
            c.write("README.md", "# Unrelated editorial wording\n")
            light = c.ark("check")
            assert light["executed_check_count"] == 0
            row["readme"] = {"status": light["status"], "checks": light["executed_check_count"]}
            rows[f"{entry}/{mode}"] = row
    c.root = original
    c.timeline["native_scope_contract"] = rows


def resolved_native_scope(c, change):
    script = ('import json, runpy; from pathlib import Path; root = Path.cwd(); '
              'ark = runpy.run_path("hack/ai/ark.py"); '
              '_, metadata = ark["change_at"](root, ark["policy_at"](root), __import__("sys").argv[1]); '
              'print(json.dumps({key: metadata.get(key) for key in ("scope", "scope_source", "scope_unverified")} '
              '| {"exclusions": metadata.get("scope_exclusions", [])}))')
    return c.run(sys.executable, "-I", "-S", "-c", script, change, json_out=True)


def qualify_final_native_delivery(c, workspace):
    original = c.root
    scripts = "skills/initialize-repo/scripts"
    installer = workspace / "released-main-installer"
    installer.mkdir()
    for name in ("engine.py", "initialize.py", "resources.json"):
        (installer / name).write_bytes(subprocess.check_output(["git", "show", f"{BASE}:{scripts}/{name}"], cwd=ROOT))

    def install(installer_path):
        c.run(sys.executable, "-I", "-S", str(installer_path / "initialize.py"), str(c.root),
              "--mode", "new", "--agents", "codex", "--no-hooks", "--ci", "none")

    def handoff(directory):
        return {"proposal": c.artifact(f"{directory}/proposal.md"), "scope": c.artifact(f"{directory}/consumer-scope.json"),
                "final": c.artifact(f"{directory}/native-delivery.json"),
                "attempt": c.read(f"{directory}/verification.json")["native_delivery_attempt"]}

    def draft(name, scope=None, exclusion=None):
        directory = prepare_runtime_preservation(c, name, {"cases": [], "consumers": {}}, scope, exclusion)
        with (c.root / directory / "proposal.md").open("a") as proposal:
            proposal.write("Preserves: Existing behavior.\n")
        return directory

    legacy = {}
    for mode in ("absent", "present"):
        c.root = workspace / f"released-main-{mode}"
        c.root.mkdir()
        c.git("init", "-b", "main")
        c.git("config", "user.name", "Public scope fixture")
        c.git("config", "user.email", "fixture@example.invalid")
        install(installer)
        released_core = c.artifact("hack/ai/ark.py")["sha256"]
        c.native("init", "--tools", "none", "--no-animation", "--no-copilot-cloud")
        c.write("review-target/README.md", "# Review target\n")
        if mode == "present":
            c.write("editorial/README.md", "# Editorial context\n")
        policy = c.read(".ai/policy.json")
        policy["source_paths"] = ["review-target"]
        policy["checks"] = [{"name": "notes", "argv": ["{python}", "-c",
                             "from pathlib import Path; assert Path('review-target/README.md').is_file()"]}]
        c.write_json(".ai/policy.json", policy)
        base = c.commit("Install published main and record the source tree")
        name = f"released-scope-{mode}"
        directory = draft(name, exclusion="editorial")
        with (c.root / directory / "proposal.md").open("a") as proposal:
            proposal.write("Reference `review-target/` and the unrelated `editorial` notes.\n")
        prearchive = resolved_native_scope(c, name)
        c.write("review-target/notes.md", "# Accepted notes\n")
        c.verify(f"scope_contract/published_main/{mode}/delivery", name, "delivery", base)
        archive = c.archive(name)
        published = c.commit("Publish a native archive made by released main")
        assert not any((c.root / archive / file).exists() for file in ("consumer-scope.json", "native-delivery.json"))
        install(ROOT / scripts)
        upgraded = c.commit("Upgrade the installation without changing the native archive")
        scope = resolved_native_scope(c, name)
        assert prearchive["scope"] == scope["scope"] == ["review-target"]
        assert scope == {"scope": ["review-target"], "scope_source": "proposal", "scope_unverified": False,
                         "exclusions": ["editorial"]}
        c.verify(f"scope_contract/published_main/{mode}/replay", name, "delivery", upgraded)
        c.git("restore", "--", f"{archive}/verification.json", f"{archive}/verify-report.md")
        legacy[mode] = {"revision": BASE, "core_sha256": released_core, "archive": published, "upgraded": upgraded,
                        "path_present": bool(c.git("ls-tree", published, "--", "editorial")),
                        "proposal": c.artifact(f"{archive}/proposal.md"), "scope": scope}

    c.write("extra-notes/README.md", "# Supplementary review\n")
    base = c.commit("Add a second review directory")
    name = "ordinary-scope-revision"
    directory = draft(name, ["review-target"])
    c.verify("scope_contract/final_delivery/first", name, "delivery", base)
    assert c.ark("change", "close", name, state="PENDING")["state"] == "native-archive-required"
    first = handoff(directory)
    first_commit = c.commit("Publish the first approved handoff before the scope revision")
    path = f"{directory}/proposal.md"
    c.write(path, first["proposal"]["raw"].replace("Scope: `review-target`", "Scope: `review-target`, `extra-notes`"))
    c.write("extra-notes/supplement.md", "# Accepted supplement\n")
    c.verify("scope_contract/final_delivery/again", name, "delivery", first_commit)
    assert c.artifact(f"{directory}/consumer-scope.json") == first["scope"]
    assert not (c.root / directory / "native-delivery.json").exists()
    unclosed = c.commit("Retain the proposal of the unclosed second delivery for comparison")
    installed = c.root
    for variant in ("unbound", "stale"):
        c.root = installed
        incomplete = workspace / f"native-{variant}-final-delivery"
        c.git("worktree", "add", "--detach", str(incomplete), unclosed)
        c.root = incomplete
        if variant == "stale":
            c.write(path, first["proposal"]["raw"])
            c.write(f"{directory}/native-delivery.json", first["final"]["raw"])
        c.native("archive", name, "--yes", "--json")
        rejected = c.commit(f"Publish the {variant} archive in the scratch control")
        report = c.verify(f"scope_contract/final_delivery/{variant}", name, "delivery", rejected, "PENDING")
        assert "native-scope-origin" in code_set(report)
    c.root = installed
    archive = c.archive(name)
    final = handoff(archive)
    published = c.commit("Publish the second, fully bound native archive")
    scope = resolved_native_scope(c, name)
    assert scope["scope"] == ["extra-notes", "review-target"] and not scope["scope_unverified"]
    c.verify("scope_contract/final_delivery/replay", name, "delivery", published)
    c.git("restore", "--", f"{archive}/verification.json", f"{archive}/verify-report.md")

    name = "ordinary-policy-default"
    draft(name)
    c.verify("scope_contract/default_policy/delivery", name, "delivery", published)
    archive = c.archive(name)
    accepted = handoff(archive)
    ref = c.commit("Publish the ordinary default-scope archive")
    variants = {}
    for variant in ("split", "together"):
        c.root = installed
        checkout = workspace / f"ordinary-policy-{variant}"
        c.git("worktree", "add", "--detach", str(checkout), ref)
        c.root = checkout
        policy = c.read(".ai/policy.json")
        policy["source_paths"] = ["extra-notes"]
        c.write_json(".ai/policy.json", policy)
        c.git("add", ".ai/policy.json")
        if variant == "split":
            c.commit("Change the default policy after publishing the archive")
        else:
            c.git("commit", "--amend", "--no-edit")
        head = c.git("rev-parse", "HEAD")
        tree = c.git("rev-parse", "HEAD^{tree}")
        used = resolved_native_scope(c, name)
        assert used["scope"] == ["review-target"] and used["scope_source"] == "repository" and not used["scope_unverified"]
        assert handoff(archive) == accepted
        c.verify(f"scope_contract/default_policy/{variant}", name, "delivery", head)
        variants[variant] = {"head": head, "tree": tree, "scope": used, "final_sha256": accepted["final"]["sha256"]}
    assert variants["split"]["tree"] == variants["together"]["tree"]
    c.root = original
    c.timeline["native_final_scope"] = {"legacy": legacy, "changed_scope": {"first": first, "final": final, "scope": scope},
                                        "default_policy": {"accepted": accepted, "publication": variants}}


def qualify_scope_tree_view(c, workspace, archive, draft, prefix, proof):
    original = c.root
    checkout = workspace / "archive-scope-editorial-worktree"
    assert not c.git("ls-tree", archive, "--", "editorial")
    c.git("worktree", "add", "--detach", str(checkout), draft)
    c.root = checkout
    assert not (checkout / ".ai/runtime/runs").exists()
    c.write("editorial/README.md", "# Independent wording\n")
    c.git("add", "-f", "editorial/README.md")
    changed = c.commit("Record independent wording after the predecessor archive")
    report = c.verify("archive_scope/fallback/editorial/ready", "revise-observation", "ready", archive)
    rebound = c.artifact(f"{prefix}/consumer-original.json")
    assert json.loads(rebound["raw"])["proof"]["baseline"] == json.loads(proof["raw"])["proof"]["baseline"]
    assert report["source_ref"] == changed and not c.git("diff", "--name-only", draft, changed, "--", CHANNEL_SCOPE)
    c.root = original
    return {"ref": archive, "tree": changed, "doc": "editorial/README.md", "original": rebound}


def qualify_switched_runtime_input(c, change, base):
    def inputs():
        return c.read(".ai/established.json").get("consumer_inputs", {})

    def ordinary(label, *args, state="PASS"):
        checked = c.ark("check", *args, state=state)
        found, = [row for row in checked["changes"] if row.get("change") == change]
        assert found["phase"] == "delivery" and CHANNEL in checked["behavior_files"]
        return c.record(label, c.read(f'.ai/runtime/runs/{found["run_id"]}/result.json'))

    c.write(PROFILE, PROFILE_ORIGINAL + "This revision is provisional.\n")
    c.verify("switch_first_input", change, "delivery", base)
    provisional = inputs()[PROFILE]
    assert CHANNEL not in inputs() and provisional["change"] == change
    c.write(PROFILE, PROFILE_ORIGINAL)
    c.write(CHANNEL, CHANNEL_ADVANCED.replace("mode: native", "mode: alternate"))
    ordinary("switch_uncommitted/full", "--base", base, state="FAIL")
    rejected = c.commit("Commit a switched candidate to exercise a narrowed comparison")
    assert not c.git("diff", "--name-only", rejected, "--", CHANNEL_SCOPE)
    ordinary("switch_committed/default", state="FAIL")
    ordinary("switch_committed/narrow", "--base", rejected, state="FAIL")
    c.verify("switch_committed/verify", change, "delivery", rejected, "FAIL")
    assert inputs()[PROFILE] == provisional and CHANNEL not in inputs()

    c.write(CHANNEL, CHANNEL_ADVANCED)
    recovered = c.commit("Restore correct downstream behavior on the second input")
    assert not c.git("diff", "--name-only", recovered, "--", CHANNEL_SCOPE)
    ordinary("switch_recovered/narrow", "--base", recovered)
    ledger = inputs()
    assert PROFILE not in ledger and ledger[CHANNEL]["change"] == change
    assert ledger[CHANNEL]["sha256"] == sha(CHANNEL_ADVANCED.encode())
    c.verify("switch_recovered/full", change, "delivery", base)
    assert inputs() == ledger

    established = ".ai/established.json"
    recorded = (c.root / established).read_text()
    missing = c.read(established)
    del missing["consumer_inputs"][CHANNEL]
    c.write_json(established, missing)
    rejected_close = c.ark("change", "close", change, state="FAIL")
    assert "runtime input record" in rejected_close["error"]
    c.write(established, recorded)
    rejected_provenance = {}
    for field, value in (("change", FIRST), ("previous", {"change": FIRST, "sha256": ledger[CHANNEL]["sha256"]}),
                         ("sha256", "f" * 64)):
        stale = c.read(established)
        stale["consumer_inputs"][CHANNEL][field] = value
        c.write_json(established, stale)
        rejected_provenance[field] = c.ark("change", "close", change, state="FAIL")
        assert "runtime input record" in rejected_provenance[field]["error"]
        c.write(established, recorded)

    original = c.root
    side = original.parent / "switch-excluded-and-unrelated"
    scoped = c.commit("Keep the verified switched input record for the scope control")
    c.git("worktree", "add", "--detach", str(side), scoped)
    c.root = side
    c.write(EXCLUDED_PROFILE, "# Editorial text for a different Change\n")
    c.write("switch-editorial.md", "# Independent prose\n")
    comparison = c.commit("Observe an excluded peer and unrelated prose at the comparison point")
    checked = c.ark("check", "--base", comparison)
    assert checked["behavior_files"] == [CHANNEL]
    assert inputs() == ledger
    c.root = original
    c.timeline["switched_runtime_input"] = {"rejected_commit": rejected, "recovered_commit": recovered,
                                           "first": provisional, "accepted": ledger[CHANNEL],
                                           "rejected_close": rejected_close, "scope_control": checked["behavior_files"],
                                           "rejected_provenance": rejected_provenance}


def qualify_repeated_runtime_delivery(c, label, change, scope, base, previous):
    c.native("new", "change", change, "--json")
    prefix = f"openspec/changes/{change}"
    paths = ", ".join(f"`{path}`" for path in scope)
    if CHANNEL in scope:
        paths = f"`{CHANNEL_SCOPE}/`\nOut of scope: `{EXCLUDED_PROFILE}`"
    c.write(f"{prefix}/proposal.md", f"# Verify registered runtime inputs\nKind: maintenance\nScope: {paths}\n")
    native_config = f"{prefix}/.openspec.yaml"
    c.write(native_config, (c.root / native_config).read_text() + "\nskip_specs: true\n")
    describe_verification(c, prefix)
    # An ordinary preservation delivery may advance an existing registered input.
    c.write_json(f"{prefix}/behavior-plan.json", {"consumers": previous["consumers"],
                 "cases": [{**case, "effect": "preserve"} for case in previous["cases"]]})
    c.verify(f"{label}_original", change, "ready", base)
    if CHANNEL in scope:
        qualify_switched_runtime_input(c, change, base)
        (c.root / ANNOTATIONS).unlink()
    else:
        c.write(ANNOTATIONS, ANNOTATIONS_ORIGINAL)
    c.verify(f"{label}_delivery", change, "delivery", base)
    def sampled_inputs():
        files = c.read(".ai/established.json").get("consumer_inputs", {})
        return {path: files.get(path) for path in (CHANNEL, ANNOTATIONS)}

    first = sampled_inputs()
    assert all(first[path]["change"] == change for path in scope)
    assert first[ANNOTATIONS]["sha256"] == (None if CHANNEL in scope else sha(ANNOTATIONS_ORIGINAL.encode()))
    if CHANNEL in scope:
        c.write(CHANNEL, CHANNEL_ADVANCED.replace("mode: native", "mode: alternate"))
        rejected = c.commit("Record an unverified channel mode for the negative control")
        assert not c.git("diff", "--name-only", rejected, "--", *scope)
        ordinary = c.ark("check", "--base", rejected, state="FAIL")
        failed, = [row for row in ordinary["changes"] if row.get("change") == change]
        assert any(check["name"] == "transport" and check["status"] == "FAIL" for check in failed["checks"])
        c.record("repeat_rejects_hidden_runtime_change", c.read(f'.ai/runtime/runs/{failed["run_id"]}/result.json'))
        assert sampled_inputs() == first, "A failing observation replaced accepted inputs"
        c.write(CHANNEL, CHANNEL_ADVANCED)
    c.record(f"{label}_repeat_default", c.ark("verify", "--change", change, "--phase", "delivery"))
    assert sampled_inputs() == first, "A default retry changed the accepted records"
    candidate = c.commit("Commit the already verified runtime bytes before native archive")
    narrow = c.git("diff", "--name-only", candidate, "--", *scope).splitlines()
    assert not narrow
    c.verify(f"{label}_repeat_narrowed", change, "delivery", candidate)
    repeated = sampled_inputs()
    assert repeated == first, "A narrowed comparison changed the accepted records"
    ordinary = c.ark("check", "--base", candidate)
    delivered, = [row for row in ordinary["changes"] if row.get("change") == change]
    assert delivered["phase"] == "delivery" and sampled_inputs() == first
    c.record(f"{label}_repeat_check", c.read(f'.ai/runtime/runs/{delivered["run_id"]}/result.json'))
    native = c.archive(change)
    receipt = c.artifact(f"{native}/consumer-runtime.json")
    archive = c.commit("Publish the verified runtime inputs with the native archive")
    assert sampled_inputs() == first
    archived = json.loads(c.git("show", f"{archive}:.ai/established.json"))["consumer_inputs"]
    assert PROFILE not in archived and EXCLUDED_PROFILE not in archived
    verified = {path: archived.get(path) for path in (CHANNEL, ANNOTATIONS)}
    assert verified == first
    c.record(f"{label}_archive_recheck", c.ark("verify", "--change", change, "--phase", "delivery", "--base", archive))
    assert sampled_inputs() == first, "Revalidating the archive changed the accepted records"
    return {"change": change, "candidate": candidate, "archive_commit": archive, "before": first, "after": repeated,
            "archived": verified, "narrow_input_diff": narrow, "receipt": receipt,
            "annotations": c.artifact(ANNOTATIONS) if (c.root / ANNOTATIONS).is_file() else None}


def qualify_reverse_replacement(c, forward, policy):
    accepted = c.read(".ai/consumer-acceptance/revise-observation.json")["record"]
    original = c.read(f".ai/consumer-acceptance/{SECOND}.json")["record"]
    new = accepted["plan"]
    revised = next(case for case in new["cases"] if case.get("replaces"))
    target = next(row for row in accepted["assertions"] if row["id"] == revised["id"])
    old = next(row for row in original["assertions"] if row["id"] == revised["replaces"])
    kept = [case for case in new["cases"] if case["id"] != revised["id"]]
    check = next(row for row in policy["checks"] if row["name"] == "revised")
    accepted_argv = check["argv"]
    changed_argv = [accepted_argv[0], "-B", *accepted_argv[1:]]
    policy_path = ".ai/policy.json"

    check["argv"] = changed_argv
    c.write_json(policy_path, policy)
    unrelated, unrelated_file = "document-ingress-example", "docs/independent-ingress.md"
    c.native("new", "change", unrelated, "--json")
    prefix = f"openspec/changes/{unrelated}"
    c.write(f"{prefix}/proposal.md", f"# Independent sample\nKind: docs\nScope: `{unrelated_file}`\n")
    c.write(unrelated_file, "# Independently documented input example\n")
    describe_verification(c, prefix)
    doc_case = {"id": "DOC1", "effect": "preserve", "source": unrelated_file, "expected": "The ingress example is accepted.",
                "checks": ["ingress"], "fixtures": ["tests/test_relay.py"], "observations": {"ingress": ["effective_limit"]}}
    c.write_json(f"{prefix}/behavior-plan.json", {"consumers": {"docs": ["DOC1"]}, "cases": [doc_case]})
    unrelated_report = ordinary_evidence(c, "unrelated_active_drift", ("--base", forward), "FAIL")
    assert any(row.get("change") == unrelated and row["phase"] == "delivery" and row["status"] == "PASS"
               for row in unrelated_report["changes"])
    assert any(row.get("code") == "inherited-consumer" and row["paths"] == [policy_path] for row in unrelated_report["changes"])
    check["argv"] = accepted_argv
    c.write_json(policy_path, policy)
    module_file = "tests/operator_observer/__init__.py"
    text = (c.root / module_file).read_text()
    c.write(module_file, text + "# Changed indirect behavior of the direct observer package.\n")
    input_drift = ordinary_evidence(c, "unrelated_active_input_drift", state="FAIL")
    assert any(row.get("code") == "inherited-consumer" and row["paths"] == [module_file] for row in input_drift["changes"])
    c.write(module_file, text)
    shutil.rmtree(c.root / prefix)
    (c.root / unrelated_file).unlink()

    reverse = "restore-original-observer"
    c.native("new", "change", reverse, "--json")
    prefix = f"openspec/changes/{reverse}"
    c.write(f"{prefix}/proposal.md", "# Restore the original observation\nKind: maintenance\nScope: `tests/`\n")
    native_config = f"{prefix}/.openspec.yaml"
    c.write(native_config, (c.root / native_config).read_text() + "\nskip_specs: true\n")
    describe_verification(c, prefix)
    reverse_adr = "docs/adr/0005-restore-observer.md"
    original_case = next(case for case in original["plan"]["cases"] if case["id"] == old["id"])
    restored = {**original_case, "effect": "target", "replaces": revised["id"], "decision": reverse_adr,
                "before_checks": ["revised"], "before_expected": revised["expected"],
                "observations": {**original_case["observations"], "revised": revised["observations"]["revised"]}}
    reverted = {**new, "consumers": {"event-transport": [case["id"] for case in [*kept, restored]]},
                "cases": [*kept, restored]}
    c.write_json(f"{prefix}/behavior-plan.json", reverted)
    c.write(reverse_adr, adr("Restore the original observation", "Review the exact same original transport assertion.\n\n"
            f"Consumer-Transition: event-transport {revised['id']} {target['identity']} {old['identity']}"))
    reverse_proof = f"{prefix}/consumer-original.json"
    c.write(reverse_proof, c.timeline["forward_original"]["raw"])
    wrong = c.verify("reverse_wrong_original", reverse, "delivery", forward, "PENDING")
    assert "consumer-original" in code_set(wrong)
    (c.root / reverse_proof).unlink()
    c.verify("reverse_original", reverse, "ready", forward)
    c.timeline["reverse_original"] = c.artifact(reverse_proof)
    pending = c.commit("Prepare exact reverse observation and its ready evidence")
    check["argv"] = changed_argv
    c.write_json(policy_path, policy)
    related = ordinary_evidence(c, "related_verified_drift")
    row, = [row for row in related["changes"] if row.get("change") == reverse]
    assert row["status"] == "PASS" and row["phase"] == "delivery"
    c.record("reverse_related_check", c.read(f'.ai/runtime/runs/{row["run_id"]}/result.json'))
    c.verify("reverse_current", reverse, "delivery", pending)
    reverse_archive = c.archive(reverse)
    reversed_commit = c.commit("Accept the exact restoration of the original consumer observation")
    c.timeline["restored_replacement"] = {"commit": reversed_commit, "archive": reverse_archive,
                                          "receipt": c.artifact(f".ai/consumer-acceptance/{reverse}.json")}

    next_id = "verify-restored-future"
    c.native("new", "change", next_id, "--json")
    prefix = f"openspec/changes/{next_id}"
    c.write(f"{prefix}/proposal.md", "# Observe the restored consumer\nKind: maintenance\nScope: `tests/`\n")
    describe_verification(c, prefix)
    final_plan = {**reverted, "cases": [*kept, original_case]}
    c.write_json(f"{prefix}/behavior-plan.json", {**final_plan, "cases": kept})
    omitted = c.verify("restored_next_omission", next_id, "ready", reversed_commit, "FAIL")
    assert any(row["code"] == "inherited-consumer" and "case R02" in row["message"] for row in omitted["findings"])
    c.write_json(f"{prefix}/behavior-plan.json", final_plan)
    c.verify("restored_next_executes", next_id, "ready", reversed_commit)


def qualify_committed_archive_specs(c, second_archive, workspace):
    canonical = second_archive + "/specs/relay-batch/spec.md"
    original = (c.root / canonical).read_text()
    c.timeline["sealed_batch_spec"] = c.artifact(canonical)
    c.write(canonical, original + "\n<!-- A later commit altered the accepted archived specification. -->\n")
    later = c.commit("Change archived Spec content for the independent negative control")
    review = workspace / "recheck-retrospective"
    c.git("worktree", "add", "--detach", str(review), later)
    before = c.root
    c.root = review
    assert c.git("status", "--porcelain") == ""
    blocked = ordinary_evidence(c, "late_base_spec_check", ("--base", later), "FAIL")
    assert any(row.get("code") == "consumer-continuity-history" and "archived Spec" in row["message"]
               for row in blocked["changes"])
    verified = c.verify("late_base_spec_delivery", SECOND, "delivery", later, "FAIL")
    assert any(row["code"] == "consumer-continuity-history" and "archived Spec" in row["message"]
               for row in verified["findings"])
    c.root = before
    c.write(canonical, original)
    restored = c.commit("Restore the accepted archived Spec bytes")
    c.write("spec-editorial-notes.md", "# Independent wording after recovery\n")
    report = ordinary_evidence(c, "restored_archive_prose_control", ("--base", restored))
    assert report["executed_check_count"] == 0
    (c.root / "spec-editorial-notes.md").unlink()
    return restored

def qualify_runtime_rename_scope(c, accepted, workspace):
    original = c.root
    plan = c.read(f".ai/consumer-acceptance/{SECOND}.json")["record"]["plan"]
    results = {}
    for label, source, target, exclusion in (
        ("outbound", PROFILE, "docs/moved-profile.md", "docs/moved-profile.md"),
        ("inbound", SIDE_PROFILE, f"{CHANNEL_SCOPE}/inbound-profile.md", SIDE_PROFILE),
        ("within", PROFILE, f"{CHANNEL_SCOPE}/renamed-profile.md", SCOPE_WORDING),
        ("late_outbound", PROFILE, SIDE_PROFILE, SIDE_PROFILE),
        ("late_inbound", "docs/late-side.md", f"{CHANNEL_SCOPE}/late-profile.md", "docs/late-side.md"),
    ):
        change = f"rename-runtime-{label.replace('_', '-')}"
        c.git("worktree", "add", "--detach", str(workspace / change), accepted)
        c.root = workspace / change
        scope = [CHANNEL_SCOPE + "/", "docs/"]
        late = label.startswith("late_")
        if late:
            c.review_original(PATHS)
            scope.append("relay.py")
        prefix = prepare_runtime_preservation(c, change, plan, scope, exclusion)
        comparison = accepted
        row = {"source": source, "target": target, "excluded": exclusion}
        if late:
            row["proposal_ref"] = c.commit("Record the proposal before an independent excluded edit")
            if label == "late_inbound":
                c.write(source, "# Extra local profile\nUnique excluded text.\n")
            else:
                (c.root / target).unlink()
            comparison = c.commit("Commit the independent excluded edit")
            row["ready_ref"] = comparison
        c.verify(f"rename_runtime/{label}/ready", change, "ready", comparison)
        if late:
            row["anchor"] = c.artifact(f"{prefix}/baseline-anchor.json")
            assert c.read(f"{prefix}/baseline-anchor.json")["source_ref"] == comparison
        c.commit("Save the original relay observations before the move")
        if label == "within":
            with (c.root / SCOPE_WORDING).open("a") as output:
                output.write("\nA standalone editorial revision.\n")
            light = c.ark("check")
            assert light["executed_check_count"] == 0 and not light["behavior_files"]
            row["independent_prose"] = {"status": light["status"], "checks": light["executed_check_count"]}
            c.git("restore", "--", SCOPE_WORDING)

        (c.root / target).parent.mkdir(parents=True, exist_ok=True)
        c.git("mv", source, target)
        state = "PASS" if label == "within" else "FAIL"

        def check(mode, *args):
            report = c.ark("check", *args, state=state)
            assert {source, target} <= set(report["behavior_files"])
            row[mode] = {"status": report["status"], "paths": report["behavior_files"]}

        check("staged_full", "--base", comparison)
        staged = c.verify(f"rename_runtime/{label}/staged", change, "delivery", comparison, state)
        assert ("scope" in code_set(staged)) == (state == "FAIL")
        candidate = c.commit("Commit the linked runtime rename")
        row["git_rename"] = c.git("diff", "--name-status", "-M", comparison, candidate, "--", source, target).split("\t")
        assert row["git_rename"] == ["R100", source, target]
        assert not c.git("diff", "--name-only", candidate, "--", source, target)
        check("committed_default")
        check("committed_narrow", "--base", candidate)
        for mode, args in (("default", ()), ("narrow", ("--base", candidate))):
            report = c.ark("verify", "--change", change, "--phase", "delivery", *args, state=state)
            assert ("scope" in code_set(report)) == (state == "FAIL")
            c.record(f"rename_runtime/{label}/{mode}", report)
        if label == "within":
            archive = c.archive(change)
            row["close"] = {"status": "PENDING", "archive": archive,
                            "receipt": c.artifact(f"{archive}/consumer-runtime.json")}
            c.commit("Archive the relayed runtime path rename")
        else:
            row["close"] = c.ark("change", "close", change, state="FAIL")
        if late:
            row["older_diff"] = c.git("diff", "--name-status", "-M", accepted, candidate, "--", source, target).splitlines()
            assert not any(line.startswith("R") for line in row["older_diff"])
            check("committed_ready_base", "--base", comparison)
            committed = c.verify(f"rename_runtime/{label}/ready_base", change, "delivery", comparison, "FAIL")
            assert "scope" in code_set(committed)
        if label == "late_inbound":
            check_renamed_ready_witness(c, change, prefix, candidate, workspace, row)
        results[label] = row
    c.root = original
    c.timeline["runtime_rename_scope"] = results


def prepare_runtime_preservation(c, change, plan, scope=None, exclusion=None):
    c.native("new", "change", change, "--json")
    prefix = f"openspec/changes/{change}"
    fields = []
    if scope is not None:
        fields.append("Scope: " + ", ".join(f"`{path}`" for path in scope))
    if exclusion:
        fields.append(f"Out of scope: `{exclusion}`")
    c.write(f"{prefix}/proposal.md", "# Preserve relay observations\nKind: maintenance\n" +
            "".join(field + "\n" for field in fields))
    config = f"{prefix}/.openspec.yaml"
    c.write(config, (c.root / config).read_text() + "\nskip_specs: true\n")
    describe_verification(c, prefix)
    c.write_json(f"{prefix}/behavior-plan.json", {"consumers": plan["consumers"],
                 "cases": [{**case, "effect": "preserve"} for case in plan["cases"]]})
    return prefix


def check_renamed_ready_witness(c, change, prefix, candidate, workspace, row):
    proven = c.root
    checkout = workspace / "late-ready-clean-worktree"
    c.git("worktree", "add", "--detach", str(checkout), candidate)
    c.root = checkout
    assert not (checkout / ".ai/runtime/runs").exists()
    report = c.verify("rename_runtime/late_inbound/clean", change, "delivery", candidate, "FAIL")
    assert "scope" in code_set(report)
    c.root = proven

    path = f"{prefix}/baseline-anchor.json"
    anchor = c.read(path)
    snapshot = c.read(anchor["snapshot"])
    row["reopen"] = qualify_ready_reopen(c, change, path, anchor, row, workspace)
    snapshot.update(source_ref=candidate, comparison_ref=candidate)
    raw = text_json(snapshot)
    forged = sha(raw.encode())
    alternate = (Path(anchor["snapshot"]).parent / (forged + ".json")).as_posix()
    c.write(alternate, raw)
    c.write_json(path, {**anchor, "source_ref": candidate, "snapshot": alternate, "snapshot_sha256": forged})
    refused = c.verify("rename_runtime/late_inbound/replaced_ready", change, "delivery", candidate, "PENDING")
    assert "baseline-anchor" in code_set(refused)
    row["replaced_anchor_close"] = c.ark("change", "close", change, state="FAIL")
    replaced = c.commit("Record the substituted anchor without a matching ready run")
    checkout = workspace / "late-ready-replaced-worktree"
    c.git("worktree", "add", "--detach", str(checkout), replaced)
    c.root = checkout
    assert not (checkout / ".ai/runtime/runs").exists()
    refused = c.verify("rename_runtime/late_inbound/replaced_clean", change, "delivery", replaced, "PENDING")
    assert "baseline-anchor" in code_set(refused)
    c.root = proven


def qualify_ready_reopen(c, change, anchor_path, anchor, row, workspace):
    original = c.root
    snapshot = (original / anchor["snapshot"]).read_text()
    report_path = Path(anchor["snapshot"]).with_suffix(".ready.json").as_posix()
    ready = c.read(report_path)
    controls = {"ready": c.artifact(report_path), "snapshot": c.artifact(anchor["snapshot"]), "cases": {}}
    for variant in ("missing", "wrong_source"):
        c.root = original
        checkout = workspace / f"ready-{variant}"
        c.git("worktree", "add", "--detach", str(checkout), row["ready_ref"])
        c.root = checkout
        c.write_json(anchor_path, anchor)
        c.write(anchor["snapshot"], snapshot)
        if variant == "wrong_source":
            c.write_json(report_path, {**ready, "baseline_origin_ref": row["proposal_ref"]})

        def evaluate(stage):
            for comparison, argv in (("default", ()), ("explicit", ("--base", row["ready_ref"]))):
                label = f"rename_runtime/ready_reopen/{variant}/{stage}/{comparison}"
                report = c.ark("verify", "--change", change, "--phase", "delivery", *argv, state="PENDING")
                assert "baseline-anchor" in code_set(report)
                c.record(label, report)

        evaluate("working")
        saved = c.commit("Save the ready evidence with its independent outcome still absent or invalid")
        clean = workspace / f"ready-{variant}-reopened"
        c.git("worktree", "add", "--detach", str(clean), saved)
        c.root = clean
        assert c.git("status", "--porcelain") == "" and not (clean / ".ai/runtime/runs").exists()
        evaluate("reopened")
        controls["cases"][variant] = {"candidate": saved, "close": c.ark("change", "close", change, state="FAIL")}
    c.root = original
    return controls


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
    transport = (first_root / "transport.py").read_text()
    c.write("transport.py", "from pathlib import Path\n\n" + transport.replace(
        "        self.sent.append((topic, dict(payload)))",
        f"        modes = (Path(__file__).parent / {CHANNEL!r}).read_text().splitlines()\n"
        "        mode = next(line.partition(':')[2].strip() for line in modes if line.startswith('mode:'))\n"
        "        self.sent.append((topic if mode == 'native' else f'{mode}:{topic}', dict(payload)))"))
    c.write(CHANNEL, CHANNEL_ORIGINAL)
    c.write(ANNOTATIONS, ANNOTATIONS_ORIGINAL)
    c.write(PROFILE, PROFILE_ORIGINAL)
    c.write(SIDE_PROFILE, "# Existing stand-alone profile\nOutside the relay runtime inputs.\n")
    c.write(SCOPE_WORDING, "# Editing guidance\nStart with the local guide.\n")
    c.write(EXCLUDED_PROFILE, "# Profile maintained independently\n")
    copied(c, "tests/test_downstream.py")
    c.write("tests/consumer-contract.md", "# Observer input\nPreserve the current epoch at transport.\n")
    c.write("perf/rename-source.md", "# Measurement configuration path\nThe relay active-device profile uses pending=2.\n")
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
    markdown = "tests/consumer-contract.md"
    original_markdown = (fresh / markdown).read_text()
    c.write(markdown, original_markdown + "Changed input.\n")
    untracked = c.ark("check", state="FAIL")
    assert markdown in untracked["behavior_files"] and any(
        row.get("code") == "untracked-behavior-change" for row in untracked["changes"])
    c.timeline["untracked_markdown"] = {"status": untracked["status"], "behavior_files": untracked["behavior_files"]}
    c.write(markdown, original_markdown)
    prefix = work(c, SECOND, "feature", "Add an ordered batch entry sharing per-event state and exception behavior.",
                  ["relay.py", "settings.py", "tests/", "perf/rename-source.md", "perf/rename-destination.md"],
                  "relay-batch", "Batch ingress (REQ-RELAY-002)",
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
    effective = ".ai/plans/batch-reviewed.json"
    c.write_json(effective, second)
    c.write_json(f"{prefix}/behavior-plan.json", {"cases": []})
    policy["behavior_plans"] = {SECOND: effective}
    policy["checks"].append(check("batch"))
    policy["requirements"]["REQ-RELAY-002"] = {"type": "automated", "checks": ["batch"]}
    c.write_json(".ai/policy.json", policy)
    c.review_original(PATHS)
    fixture = "tests/test_downstream.py"
    original_fixture = (fresh / fixture).read_text()
    c.write(fixture, original_fixture + "\n# Changed accepted assertion input.\n")
    assert "inherited-consumer" in code_set(c.verify("changed_observation_input", SECOND, "ready", accepted, "FAIL"))
    c.write(fixture, original_fixture)
    c.verify("second_original", SECOND, "ready", accepted)
    copied(c, "relay.py")
    ordinary = c.ark("check", "--base", accepted)
    ordinary_row, = [row for row in ordinary["changes"] if row.get("change") == SECOND]
    c.record("feature_ordinary_check", c.read(f'.ai/runtime/runs/{ordinary_row["run_id"]}/result.json'))
    assert ordinary_row["inherited_consumers"] and exception_states(ordinary_row) == ["APPLICABLE", "EXPIRED"]
    c.write(markdown, original_markdown + "Changed input.\n")
    affected = c.ark("check", "--base", accepted, state="FAIL")
    assert markdown in affected["behavior_files"]
    row, = [row for row in affected["changes"] if row.get("change") == SECOND]
    assert "inherited-consumer" in code_set(row)
    c.record("active_markdown", c.read(f'.ai/runtime/runs/{row["run_id"]}/result.json'))
    c.write(markdown, original_markdown)
    c.verify("only_ingress", SECOND, "delivery", accepted, "PENDING", checks=("ingress", "partner-measure"))
    raw = next(row["artifact"]["raw"] for row in c.runs["first_candidate"]["checks"] if row["name"] == "transport")
    c.write(".ai/runtime/old-cases.json", raw)
    c.environment["ARK_I3_FIXTURE_CASE_SAMPLE"] = ".ai/runtime/old-cases.json"
    try:
        stale = c.verify("stale_observation", SECOND, "delivery", accepted, "PENDING")
    finally:
        del c.environment["ARK_I3_FIXTURE_CASE_SAMPLE"]
    assert "exact ARK_RUN_ID" in next(row["case_execution"]["reason"] for row in stale["checks"] if row["name"] == "transport")
    c.runs["stale_observation"]["submitted_case_report"] = c.artifact(".ai/runtime/old-cases.json")

    missing = {**second, "cases": [row for row in second["cases"] if row["id"] != "R02"]}
    c.write_json(effective, missing)
    assert "inherited-consumer" in code_set(c.verify("omitted_consumer", SECOND, "delivery", accepted, "FAIL"))
    c.write_json(effective, second)
    archive_plan = first_archive + "/behavior-plan.json"
    fixed_archive = (fresh / archive_plan).read_text()
    c.write(archive_plan, fixed_archive + "\n")
    assert "consumer-continuity-history" in code_set(c.verify("changed_archive", SECOND, "delivery", accepted, "FAIL"))
    c.write(archive_plan, fixed_archive)
    archive_proposal = first_archive + "/proposal.md"
    original_proposal = (fresh / archive_proposal).read_text()
    c.write(archive_proposal, original_proposal.replace("\u0060relay.py\u0060", "\u0060elsewhere.py\u0060"))
    for label, base in (("default", ()), ("explicit", ("--base", accepted))):
        checked = c.ark("verify", "--change", SECOND, "--phase", "delivery", *base, state="FAIL")
        assert "consumer-continuity-history" in code_set(checked)
        c.record(f"archive_proposal_{label}", checked)
        ordinary = c.ark("check", *base, state="FAIL")
        assert any("consumer-continuity-history" in code_set(item) or item.get("code") == "consumer-continuity-history"
                   for item in ordinary["changes"])
    c.write(archive_proposal, original_proposal)

    renamed = "perf/rename-destination.md"
    c.git("mv", "perf/rename-source.md", renamed)
    rename = c.verify("exception_rename", SECOND, "delivery", accepted)
    assert exception_states(rename) == ["OUTSIDE_SCOPE"] * 2
    assert all({"perf/rename-source.md", renamed} <= set(row["matched_paths"])
               for row in rename["performance"]["contracts"][0]["operational_exceptions"])
    c.git("mv", renamed, "perf/rename-source.md")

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
    current = c.verify("second_candidate", SECOND, "delivery", accepted)
    observation = next(row["case_execution"]["report"] for row in current["checks"] if row["name"] == "transport")
    original_raw = (fresh / observation).read_text()
    (fresh / observation).unlink()
    missing_report = c.ark("change", "close", SECOND, state="FAIL")
    assert "Current consumer observations" in missing_report["error"]
    c.write(observation, original_raw + "\n")
    wrong_report = c.ark("change", "close", SECOND, state="FAIL")
    assert "report digest differs" in wrong_report["error"]
    c.timeline["close_observations"] = {"missing": missing_report, "wrong_digest": wrong_report}
    c.write(observation, original_raw)
    c.write(archive_proposal, original_proposal + "\n")
    blocked = c.ark("change", "close", SECOND, state="FAIL")
    assert "archived Proposal and scope" in blocked["error"]
    c.timeline["close_with_changed_archive"] = {"status": blocked["status"], "error": blocked["error"]}
    c.write(archive_proposal, original_proposal)

    first_spec = first_archive + "/specs/relay-contract/spec.md"
    first_spec_text = (fresh / first_spec).read_text()
    (fresh / first_spec).unlink()
    missing_spec_close = c.ark("change", "close", SECOND, state="FAIL")
    assert "archived Spec files" in missing_spec_close["error"]
    c.timeline["close_missing_archived_spec"] = missing_spec_close
    missing_spec = c.ark("verify", "--change", SECOND, "--phase", "delivery", state="FAIL")
    assert "consumer-continuity-history" in code_set(missing_spec)
    c.record("archived_spec_removed_default", missing_spec)
    c.write(first_spec, first_spec_text)
    extra_spec = first_archive + "/specs/relay-contract/unaccepted.md"
    c.write(extra_spec, "# Unaccepted additional file\n")
    extra = c.verify("archived_spec_added_explicit", SECOND, "delivery", accepted, "FAIL")
    assert "consumer-continuity-history" in code_set(extra)
    (fresh / extra_spec).unlink()
    c.verify("archived_spec_restored_delivery", SECOND, "delivery", accepted)
    second_archive = c.archive(SECOND)
    snapshot = second_archive + "/consumer-plan.json"
    original_snapshot = (fresh / snapshot).read_text()
    c.write(snapshot, text_json({"cases": []}))
    assert "consumer-continuity-origin" in code_set(c.verify("override_archive_inconsistent", SECOND, "delivery", accepted, "PENDING"))
    c.write(snapshot, original_snapshot)
    policy.pop("behavior_plans")
    c.write_json(".ai/policy.json", policy)
    c.verify("second_archived", SECOND, "delivery", accepted)
    second_commit = c.commit("Archive batch ingress with inherited and new downstream observations")
    c.timeline.update(second_base=accepted, second_archive=second_archive, second_commit=second_commit,
                      second_plan=c.artifact(snapshot), effective_second_plan=effective,
                      second_acceptance=c.artifact(f".ai/consumer-acceptance/{SECOND}.json"),
                      initial_feature_brief_sha256=sha(brief), initial_feature_design="absent",
                      inherited_plan_source=inherited["archive"], fresh_worktree_clean=True)
    future = workspace / "future"
    c.git("worktree", "add", "--detach", str(future), second_commit)
    c.root = fresh = future
    assert c.git("status", "--porcelain") == "" and not (fresh / ".ai/runtime/runs").exists()
    c.timeline["override_fresh_worktree_clean"] = True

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
    (fresh / snapshot).unlink()
    lost = c.verify("override_snapshot_missing", "next-relay-change", "ready", second_commit, "FAIL")
    assert "consumer-continuity-origin" in code_set(lost)
    assert {identity for item in lost["inherited_consumers"] for identity in item["consumers"]["event-transport"]} == archives
    c.write(snapshot, original_snapshot)
    shutil.rmtree(fresh / "openspec/changes/next-relay-change")
    restored_archive = qualify_committed_archive_specs(c, second_archive, workspace)
    qualify_runtime_rename_scope(c, restored_archive, workspace)
    qualify_approved_replacement(c, restored_archive, policy, workspace)
    qualify_native_scope_contract(c, restored_archive, workspace)
    qualify_final_native_delivery(c, workspace)
    assert not c.git("remote") and not (fresh / ".github").exists()
    return {"schema_version": 12, "status": "PASS", "fixture": frozen["id"], "frozen_sha256": sha(CASES.read_bytes()),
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
    parser.add_argument("--increment-output", type=Path, help="Also save the ready-anchor and effective-scope review evidence.")
    parser.add_argument("--scope-contract-output", type=Path, help="Also save the native scope contract matrix.")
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
    if args.scope_contract_output:
        contract = {**result, "kind": "native-scope-contract", "full_run_count": len(result["runs"]),
                    "timeline": {key: result["timeline"][key] for key in ("native_scope_contract", "native_final_scope", "unrelated_prose")},
                    "runs": {name: row for name, row in result["runs"].items() if name.startswith("scope_contract/")}}
        args.scope_contract_output.write_text(text_json(contract), encoding="utf-8")
    if args.increment_output:
        timeline = result["timeline"]
        keys = ("runtime_rename_scope", "effective_archive_scope", "archive_scope/fallback/narrow_check",
                "archive_scope/explicit/narrow_check", "unrelated_prose")
        increment = {**result, "kind": "ready-anchor-and-effective-scope", "full_run_count": len(result["runs"]),
                     "timeline": {key: timeline[key] for key in keys},
                     "runs": {name: report for name, report in result["runs"].items()
                              if name.startswith(("rename_runtime/", "archive_scope/"))}}
        args.increment_output.write_text(text_json(increment), encoding="utf-8")
    print(json.dumps({"status": result["status"], "workspace": str(workspace), "output": str(args.output)}))


if __name__ == "__main__":
    main()
