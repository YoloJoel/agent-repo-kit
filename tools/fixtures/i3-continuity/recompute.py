"""Recompute DEV-REFACTOR-01 decisions from recorded observations, without importing ARK."""
import base64
import hashlib
import json
import math
from pathlib import Path
import sys
from datetime import datetime
from xml.etree import ElementTree as ET


def artifact_bytes(artifact):
    raw = artifact["raw"].encode()
    assert hashlib.sha256(raw).hexdigest() == artifact["sha256"]
    return raw


def payload(artifact):
    return json.loads(artifact_bytes(artifact))


def events(*rows):
    return [["events", *row] for row in rows]


TRUTH = {
    "R01": {"ingress": ["accepted", "duplicate", "capacity", "accepted"], "events": events(("a", 1, 0), ("b", 1, 0))},
    "R02": {"ingress": ["accepted"] * 4, "configuration": [False, True],
            "events": events(("a", 0, 0), ("b", 0, 0), ("a", 1, 0), ("b", 1, 1))},
    "R03": {"ingress": ["accepted", "duplicate", "accepted"], "events": events(("a", 3, 0))},
    "R04": {"single": ["accepted", "duplicate"], "batch": ["duplicate", "accepted", "accepted"],
            "events": events(("a", 1, 0), ("b", 1, 0), ("a", 2, 0))},
    "R05": {"error": "ValueError", "before_retry": events(("a", 1, 0)),
            "retry": ["duplicate", "accepted"], "events": events(("a", 1, 0), ("b", 1, 0))},
}


def check(report, name):
    return next(row for row in report["checks"] if row["name"] == name)


def observations(report, name):
    return payload(check(report, name)["artifact"])["observations"]


def verify_observer(report, raw):
    assert raw["run_id"] == report["run_id"]
    for case in raw["cases"]:
        identity = case["id"]
        if identity not in TRUTH:
            continue
        assert case["status"] == ("PASS" if raw["observations"][identity] == TRUTH[identity] else "FAIL")


def verify_performance(report, agreement, row):
    raw = payload(row["artifact"])
    assert raw["run_id"] == report["run_id"] and raw["conditions"] == agreement["conditions"]
    trials = raw["trials"]
    assert len(trials) == agreement["conditions"]["repetitions"]
    samples = [probe["duration_ns"] for probe in trials]
    assert sum(samples) <= raw["sample_window_elapsed_ns"] <= agreement["conditions"]["window_seconds"] * 1_000_000_000
    assert raw["samples"]["group-p99"]["values"] == samples
    p99 = sorted(samples)[math.ceil(len(samples) * 0.99) - 1]
    observation_ok = [probe["results"] == ["accepted", "duplicate", "accepted"]
                      and probe["events"] == events(("a", 1, 1), ("b", 1, 1)) for probe in trials]
    assert raw["guards"]["behavior"]["observer-order-epoch"] == observation_ok
    limit = agreement["metrics"]["group-p99"]["absolute"]
    assert row["metrics"][0]["absolute"] == {"value": p99, "limit": limit, "status": "PASS" if p99 <= limit else "FAIL"}
    assert row["guards"][0]["status"] == ("PASS" if all(observation_ok) else "FAIL")
    assert row["status"] == ("PASS" if p99 <= limit and all(observation_ok) else "FAIL")


def verify_exceptions(runs):
    expected = {"first_candidate": ["OUTSIDE_CHANGE"] * 2,
                "second_candidate": ["APPLICABLE", "EXPIRED"],
                "exception_outside_scope": ["OUTSIDE_SCOPE"] * 2,
                "applicable_exception_breach": ["APPLICABLE", "EXPIRED"]}
    if "exception_rename" in runs:
        expected["exception_rename"] = ["OUTSIDE_SCOPE"] * 2
    for name, statuses in expected.items():
        exceptions = runs[name]["performance"][0]["operational_exceptions"]
        assert [row["status"] for row in exceptions] == statuses
        for row in exceptions:
            checked = datetime.fromisoformat(row["evaluated_at"])
            deadline = datetime.fromisoformat(row["expires"].replace("Z", "+00:00"))
            assert row["expired"] == (checked >= deadline)
            if row["status"] in {"APPLICABLE", "EXPIRED"}:
                assert row["expired"] == (row["status"] == "EXPIRED")
                assert row["matched_paths"] == ["relay.py"] and "relay.py" in row["scope"]
            if row["status"] == "OUTSIDE_SCOPE" and name != "exception_rename":
                assert "settings.py" in row["matched_paths"]
            if name == "exception_rename":
                assert {"perf/rename-source.md", "perf/rename-destination.md"} <= set(row["matched_paths"])
                assert "perf/rename-destination.md" not in row["scope"]
    breached = runs["applicable_exception_breach"]
    assert all(case["status"] == "PASS" for case in breached["checks"]) and breached["performance"][0]["status"] == "FAIL"


def recompute_observations(evidence):
    measured = 0
    for report in evidence["runs"].values():
        for row in report["checks"]:
            if "artifact" in row:
                if row["execution"].get("format") == "junit":
                    tree = ET.fromstring(artifact_bytes(row["artifact"]))
                    assert tree.get("ark_run_id") == report["run_id"]
                    assert {(node.get("classname"), node.get("name")) for node in tree.iter("testcase")} == {("transport", "revised_epoch")}
                else:
                    verify_observer(report, payload(row["artifact"]))
        for row in report["performance"]:
            if "artifact" in row:
                verify_performance(report, evidence["agreement"], row)
                measured += 1
    return measured


def recompute(evidence):
    assert evidence["fixture"] == "DEV-REFACTOR-01" and evidence["external_peer"] == "NOT_RUN"
    version = evidence["schema_version"]
    assert version in {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12}
    timeline, runs = evidence["timeline"], evidence["runs"]
    measured = recompute_observations(evidence)
    assert timeline["unrelated_prose"] == {"status": "PASS", "executed_check_count": 0}
    if evidence.get("kind") == "native-scope-contract":
        assert version >= 11 and len(runs) < evidence["full_run_count"]
        verify_native_scope_contract(timeline, runs, version)
        if version >= 12:
            verify_final_native_delivery(timeline, runs)
        return {"status": "PASS", "contract_runs": len(runs), "matrix_rows": len(timeline["native_scope_contract"])}
    if evidence.get("kind") == "ready-anchor-and-effective-scope":
        assert version >= 8 and len(runs) < evidence["full_run_count"]
        verify_runtime_rename_scope(timeline, runs)
        verify_ready_scope_resolution(timeline, runs, version)
        if version >= 9:
            verify_consistent_ready_and_scope(timeline, runs)
        if version >= 10:
            verify_scope_at_acceptance(timeline, runs)
        return {"status": "PASS", "incremental_runs": len(runs), "measured_runs": measured}
    assert timeline["second_base"] == timeline["first_commit"] and timeline["fresh_worktree_clean"]
    assert timeline["first_base"] != timeline["second_base"]
    assert timeline["initial_feature_design"] == "absent"
    assert timeline["inherited_plan_source"] == timeline["first_archive"] + "/behavior-plan.json"
    assert runs["feature_discovery"]["status"] == "FAIL" and runs["feature_discovery"]["inherited"][0]["archive"] == timeline["inherited_plan_source"]
    original = observations(runs["first_original"], "transport")
    assert original == {key: TRUTH[key] for key in ("R01", "R02", "R03")}
    for name in ("first_candidate", "first_archived", "second_candidate", "second_archived"):
        assert observations(runs[name], "transport") == original and runs[name]["status"] == "PASS"
    for name in ("feature_ordinary_check", "second_candidate", "second_archived"):
        assert observations(runs[name], "batch") == {key: TRUTH[key] for key in ("R04", "R05")}
        raw = payload(runs[name]["performance"][0]["artifact"])
        assert {trial["entry"] for trial in raw["trials"]} == {"batch"}
    stale_epoch = runs["old_epoch"]
    assert check(stale_epoch, "ingress")["status"] == "PASS" and stale_epoch["status"] == "FAIL"
    wrong = observations(stale_epoch, "transport")["R02"]
    assert wrong["ingress"] == TRUTH["R02"]["ingress"] and wrong["events"][-1] == ["events", "b", 1, 0]
    assert runs["only_ingress"]["status"] == "PENDING"
    stale = runs["stale_observation"]
    assert stale["status"] == "PENDING" and "exact ARK_RUN_ID" in check(stale, "transport")["execution"]["reason"]
    assert payload(stale["submitted_case_report"])["run_id"] == runs["first_candidate"]["run_id"] != stale["run_id"]
    for label, code in (("omitted_consumer", "inherited-consumer"), ("changed_archive", "consumer-continuity-history")):
        assert runs[label]["status"] == "FAIL" and {"code": code, "status": "FAIL"} in runs[label]["findings"]
    assert timeline["close_with_changed_archive"]["status"] == "FAIL"
    close_error = "archived Proposal and scope" if version >= 2 else "archived consumer declaration"
    assert close_error in timeline["close_with_changed_archive"]["error"]
    assert {name for item in runs["next_discovery"]["inherited"] for name in item["consumers"]["event-transport"]} == set(TRUTH)
    for num in ("first", "second"):
        accepted = timeline[f"{num}_plan"]
        assert "event-transport" in payload(accepted)["consumers"]
        assert any(row["sha256"] == accepted["sha256"] and row["revision"] == timeline[f"{num}_commit"]
                   for row in runs["next_discovery"]["inherited"])
    if version >= 2:
        verify_review_controls(timeline, runs)
    if version >= 3:
        verify_lifecycle_controls(timeline, runs)
    if version >= 4:
        verify_baseline_controls(timeline, runs)
    if version >= 5:
        verify_repeated_deliveries(timeline, runs)
    if version >= 6:
        verify_runtime_input_switch(timeline, runs)
    if version >= 7:
        verify_runtime_provenance(timeline, runs)
    if version >= 8:
        verify_ready_scope_resolution(timeline, runs, version)
    if version >= 9:
        verify_consistent_ready_and_scope(timeline, runs)
    if version >= 10:
        verify_scope_at_acceptance(timeline, runs)
    if version >= 11:
        verify_native_scope_contract(timeline, runs, version)
    if version >= 12:
        verify_final_native_delivery(timeline, runs)
    verify_exceptions(runs)
    return {"status": "PASS", "frozen_cases": 8, "measured_runs": measured, "external_peer": evidence["external_peer"]}


def runtime_receipt(artifact):
    envelope = payload(artifact)
    record = envelope["record"]
    encoded = (json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    assert hashlib.sha256(encoded).hexdigest() == envelope["sha256"]
    return record


def verify_runtime_rename_scope(timeline, runs):
    renamed = timeline["runtime_rename_scope"]
    for label, row in renamed.items():
        expect = "PASS" if label == "within" else "FAIL"
        assert row["git_rename"] == ["R100", row["source"], row["target"]]
        for mode in ("staged_full", "committed_default", "committed_narrow"):
            assert row[mode]["status"] == expect and set(row["git_rename"][1:]) <= set(row[mode]["paths"])
        for mode in ("staged", "default", "narrow"):
            report = runs[f"rename_runtime/{label}/{mode}"]
            assert report["status"] == expect
            assert ({"status": "FAIL", "code": "scope"} in report["findings"]) == (expect == "FAIL")
        close = row["close"]
        if label == "within":
            assert row["independent_prose"] == {"status": "PASS", "checks": 0}
            receipt = runtime_receipt(close["receipt"])
            before, after = (receipt["inputs"][row[key]] for key in ("source", "target"))
            assert close["status"] == "PENDING" and receipt["change"] == "rename-runtime-within"
            assert before["sha256"] is None and before["previous"]["sha256"] == after["sha256"]
            assert before["change"] == after["change"] == receipt["change"]
        else:
            assert close["status"] == "FAIL" and row["excluded"] in row["git_rename"][1:]


def verify_runtime_provenance(timeline, runs):
    verify_runtime_rename_scope(timeline, runs)
    for label, row in timeline["repeated_runtime_delivery"].items():
        receipt = runtime_receipt(row["receipt"])
        report = runs[f"{label}_repeat_check"]
        assert receipt["change"] == row["change"] and receipt["run_id"] == report["run_id"]
        assert receipt["fingerprint"] == report["fingerprint"]
        assert receipt["inputs"] == {path: entry for path, entry in row["archived"].items() if entry["change"] == row["change"]}
    rejected = timeline["switched_runtime_input"]["rejected_provenance"]
    assert set(rejected) == {"change", "previous", "sha256"}
    for result in rejected.values():
        assert result["status"] == "FAIL" and "runtime input record" in result["error"]
    latest = timeline["repeated_runtime_delivery"]["restore_runtime_input"]
    restored = latest["archived"]["config/relay/annotations.md"]
    rejected = timeline["runtime_archive_provenance"]
    assert set(rejected) == {"wrong_owner", "wrong_predecessor", "wrong_digest", "missing_receipt"}
    for label, row in rejected.items():
        assert row["file_sha256"] == restored["sha256"]
        assert (row["record"]["sha256"] == restored["sha256"]) == (label != "wrong_digest")
        if label == "wrong_owner":
            assert row["record"]["change"] != restored["change"]
        if label == "wrong_predecessor":
            assert row["record"]["previous"] != restored["previous"]
        report = runs[f"runtime_provenance/{label}"]
        assert report["comparison"] == row["comparison"] and report["status"] == "PENDING"
        assert {"status": "PENDING", "code": "consumer-original"} in report["findings"]


def verify_ready_scope_resolution(timeline, runs, version):
    renamed = timeline["runtime_rename_scope"]
    for label in ("late_outbound", "late_inbound"):
        row = renamed[label]
        assert row["proposal_ref"] != row["ready_ref"] == payload(row["anchor"])["source_ref"]
        assert row["ready_ref"] == runs[f"rename_runtime/{label}/ready"]["comparison"]
        assert row["older_diff"] and not any(line.startswith("R") for line in row["older_diff"])
        assert row["committed_ready_base"]["status"] == "FAIL"
        assert set(row["git_rename"][1:]) <= set(row["committed_ready_base"]["paths"])
        assert {"status": "FAIL", "code": "scope"} in runs[f"rename_runtime/{label}/ready_base"]["findings"]
    assert {"status": "FAIL", "code": "scope"} in runs["rename_runtime/late_inbound/clean"]["findings"]
    assert {"status": "PENDING", "code": "baseline-anchor"} in runs["rename_runtime/late_inbound/replaced_ready"]["findings"]
    assert {"status": "PENDING", "code": "baseline-anchor"} in runs["rename_runtime/late_inbound/replaced_clean"]["findings"]
    assert renamed["late_inbound"]["replaced_anchor_close"]["status"] == "FAIL"
    scopes = timeline["effective_archive_scope"]
    assert set(scopes) == {"fallback", "explicit"}
    profile = "config/relay/profile.md"
    for label, row in scopes.items():
        report = runs[f"archive_scope/{label}/delivery"]
        assert report["status"] == runs[f"archive_scope/{label}/narrow_delivery"]["status"] == "PASS"
        narrow = timeline[f"archive_scope/{label}/narrow_check"]
        assert narrow["status"] == "PASS" and narrow["executed_check_count"] > 0
        receipt = runtime_receipt(row["receipt"])
        assert receipt["run_id"] == report["run_id"] and receipt["fingerprint"] == report["fingerprint"]
        assert receipt["scope"] == {"scope": ["config/relay", "relay.py"], "scope_exclusions": [],
                                    "scope_source": "repository" if label == "fallback" else "proposal"}
        expected = {"valid", "unrelated", "wrong_scope", "missing_receipt"} if label == "fallback" else {"valid"}
        if label == "fallback" and version >= 10:
            expected |= {"split", "together", "missing_scope_inputs", "wrong_scope_revision"}
        assert set(row["successors"]) == expected
        for scenario, data in row["successors"].items():
            ready = runs[f"archive_scope/{label}/{scenario}/ready"]
            assert ready["comparison"] == data["ref"] and data["clean"]
            if scenario in {"valid", "unrelated", "split", "together"}:
                proof = payload(data["original"])["proof"]
                accepted = receipt["inputs"][profile]
                assert ready["status"] == "PASS"
                assert proof["baseline"]["runtime"][profile] == {key: accepted[key] for key in ("change", "sha256")}
            else:
                assert {"status": "PENDING", "code": "consumer-original"} in ready["findings"]
    assert scopes["fallback"]["readme"] == {"status": "PASS", "checks": 0}


def verify_scope_at_acceptance(timeline, runs):
    scopes = timeline["effective_archive_scope"]
    for mode, row in scopes.items():
        accepted = runtime_receipt(row["receipt"])
        certificate = payload(row["context"])
        delivered = runs[f"archive_scope/{mode}/delivery"]
        assert accepted["scope_acceptance_sha256"] == row["context"]["sha256"]
        assert certificate["phase"] == "delivery" and certificate["status"] == "PASS"
        assert certificate["change"] == accepted["change"]
        assert certificate["run_id"] == delivered["run_id"] and certificate["fingerprint"] == delivered["fingerprint"]
        assert certificate["scope_inputs"]["revision"] == delivered["source_ref"]
        assert certificate["scope_inputs"]["proposal_sha256"] == accepted["proposal_sha256"]
        assert certificate["scope_inputs"]["policy"]["source_paths"] == ["config/relay", "relay.py"]
    row = scopes["fallback"]
    sealed = payload(row["context"])["scope_inputs"]
    assert row["workspace_scope"] == [{"case": state, "scope_inputs": sealed} for state in ("empty", "ignored")]
    for state in ("empty", "ignored"):
        assert runs[f"archive_scope/fallback/{state}/delivery"]["status"] == "PASS"
    split, together = (row["publication"][key] for key in ("split", "together"))
    assert split["head"] != together["head"] and split["tree"] == together["tree"]
    for label, publication in (("split", split), ("together", together)):
        assert publication["receipt_sha256"] == row["receipt"]["sha256"]
        assert publication["context_sha256"] == row["context"]["sha256"]
        assert row["successors"][label]["ref"] == publication["head"]
    proof = [payload(row["successors"][label]["original"])["proof"]["baseline"] for label in ("valid", "split", "together")]
    assert proof[0] == proof[1] == proof[2]


def verify_final_scope_binding(witness, result):
    scope = payload(witness["scope"])
    final = payload(witness["final"])
    assert scope["schema_version"] == 2 and scope["phase"] == "delivery" and scope["status"] == "PASS"
    assert final == {"schema_version": 1, "change": scope["change"], "run_id": result["run_id"],
                     "fingerprint": result["fingerprint"], "source_ref": result["source_ref"],
                     "scope_acceptance_sha256": witness["scope"]["sha256"]}
    assert all(scope[key] == final[key] for key in ("run_id", "fingerprint", "change"))
    assert witness["attempt"] == {key: final[key] for key in ("run_id", "fingerprint", "change", "source_ref")}
    assert scope["scope_inputs"]["revision"] == final["source_ref"]
    if "proposal" in witness:
        assert scope["scope_inputs"]["proposal_sha256"] == witness["proposal"]["sha256"]
        artifact_bytes(witness["proposal"])
    return scope["scope_inputs"]


def verify_final_native_delivery(timeline, runs):
    outcomes = timeline["native_final_scope"]
    for mode, row in outcomes["legacy"].items():
        assert row["revision"] == "32a2f791dde9a315d22b5f3d2e982a76307b480e"
        assert row["core_sha256"] == "fad3206a08e697bc98d64f8c0cac45cbd0d83566b18af03f7372b552f18cacd3"
        assert row["path_present"] == (mode == "present")
        assert row["scope"] == {"scope": ["review-target"], "scope_source": "proposal", "scope_unverified": False,
                                "exclusions": ["editorial"]}
        assert b"Out of scope: `editorial`" in artifact_bytes(row["proposal"])
        assert runs[f"scope_contract/published_main/{mode}/delivery"]["status"] == "PASS"
        replay = runs[f"scope_contract/published_main/{mode}/replay"]
        assert replay["status"] == "PASS" and replay["source_ref"] == row["upgraded"]
    assert set(outcomes["legacy"]) == {"absent", "present"}
    revised = outcomes["changed_scope"]
    first = verify_final_scope_binding(revised["first"], runs["scope_contract/final_delivery/first"])
    final = verify_final_scope_binding(revised["final"], runs["scope_contract/final_delivery/again"])
    assert first["proposal_sha256"] != final["proposal_sha256"]
    assert revised["scope"] == {"scope": ["extra-notes", "review-target"], "scope_source": "proposal",
                                "scope_unverified": False, "exclusions": []}
    for variant in ("unbound", "stale"):
        rejected = runs[f"scope_contract/final_delivery/{variant}"]
        assert rejected["status"] == "PENDING"
        assert {"code": "native-scope-origin", "status": "PENDING"} in rejected["findings"]
    assert runs["scope_contract/final_delivery/replay"]["status"] == "PASS"
    default = outcomes["default_policy"]
    inputs = verify_final_scope_binding(default["accepted"], runs["scope_contract/default_policy/delivery"])
    assert inputs["policy"]["source_paths"] == ["review-target"]
    assert b"Scope:" not in artifact_bytes(default["accepted"]["proposal"])
    split, together = (default["publication"][mode] for mode in ("split", "together"))
    assert split["head"] != together["head"] and split["tree"] == together["tree"]
    for mode, row in (("split", split), ("together", together)):
        assert row["final_sha256"] == default["accepted"]["final"]["sha256"]
        assert row["scope"] == {"scope": inputs["policy"]["source_paths"], "scope_source": "repository",
                                "scope_unverified": False, "exclusions": []}
        replay = runs[f"scope_contract/default_policy/{mode}"]
        assert replay["status"] == "PASS" and replay["source_ref"] == row["head"]


def verify_native_scope_contract(timeline, runs, version):
    matrix = timeline["native_scope_contract"]
    assert set(matrix) == {f"{entry}/{mode}" for entry in ("ordinary", "consumer")
                           for mode in ("explicit", "default", "inferred")}
    for key, row in matrix.items():
        entry, mode = key.split("/")
        asset = "config" if entry == "consumer" else "review-notes"
        expects_witness = version >= 12 or mode == "inferred" or entry == "consumer"
        assert row["has_scope_evidence"] == expects_witness
        assert row["readme"] == {"status": "PASS", "checks": 0}
        assert set(row["rounds"]) == ({"first", "again"} if expects_witness else set())
        for label in ("ready", "first", "again", "archived"):
            assert runs[f"scope_contract/{key}/{label}"]["status"] == "PASS"
        if not expects_witness:
            continue
        first, again = (payload(row["rounds"][label]["scope"]) for label in ("first", "again"))
        assert first["run_id"] != again["run_id"]
        assert first["scope_inputs"]["revision"] != again["scope_inputs"]["revision"]
        assert first["scope_inputs"]["proposal_sha256"] == again["scope_inputs"]["proposal_sha256"]
        for label, scope in (("first", first), ("again", again)):
            result = runs[f"scope_contract/{key}/{label}"]
            witness = row["rounds"][label]
            assert scope["phase"] == "delivery" and scope["status"] == "PASS"
            assert scope["change"] == "scope-contract-" + key.replace("/", "-")
            assert scope["run_id"] == result["run_id"] and scope["fingerprint"] == result["fingerprint"]
            inputs = scope["scope_inputs"]
            assert inputs["revision"] == result["source_ref"] and inputs["policy"]["source_paths"] == [asset]
            assert inputs["inferred_paths"] == ([asset] if mode == "inferred" else [])
            assert inputs["inference_sources"] == ({asset: "tree"} if mode == "inferred" else {})
            if version >= 12:
                verify_final_scope_binding(witness, result)
            if entry == "consumer":
                delivery = runtime_receipt(witness["receipt"])["delivery"]
                runtime = runtime_receipt(witness["runtime"])
                for claim in (delivery, runtime):
                    assert claim["scope_acceptance_sha256"] == witness["scope"]["sha256"]
                    assert claim["run_id"] == result["run_id"] and claim["fingerprint"] == result["fingerprint"]
        if entry == "consumer":
            assert runtime_receipt(row["rounds"]["first"]["receipt"])["sequence"] == runtime_receipt(
                row["rounds"]["again"]["receipt"])["sequence"]


def verify_consistent_ready_and_scope(timeline, runs):
    late = timeline["runtime_rename_scope"]["late_inbound"]
    reopen = late["reopen"]
    witness = payload(reopen["ready"])
    original = runs["rename_runtime/late_inbound/ready"]
    anchor = payload(late["anchor"])
    assert witness == {"phase": "ready", "status": "PASS", "change": "rename-runtime-late-inbound",
                       "run_id": original["run_id"], "fingerprint": original["fingerprint"],
                       "baseline_origin_ref": late["ready_ref"], "baseline_snapshot_sha256": reopen["snapshot"]["sha256"]}
    assert anchor["snapshot_sha256"] == reopen["snapshot"]["sha256"]
    snapshot = payload(reopen["snapshot"])
    assert snapshot["source_ref"] == witness["baseline_origin_ref"] and snapshot["change"] == witness["change"]
    assert snapshot["ready_evidence_schema"] == 1
    assert set(reopen["cases"]) == {"missing", "wrong_source"}
    for variant, row in reopen["cases"].items():
        assert row["close"]["status"] == "FAIL"
        for stage in ("working", "reopened"):
            for comparison in ("default", "explicit"):
                report = runs[f"rename_runtime/ready_reopen/{variant}/{stage}/{comparison}"]
                assert report["status"] == "PENDING"
                assert {"status": "PENDING", "code": "baseline-anchor"} in report["findings"]
                assert report["comparison"] == (late["ready_ref"] if comparison == "explicit" else None)
                assert report["source_ref"] == (late["ready_ref"] if stage == "working" else row["candidate"])
    scopes = timeline["effective_archive_scope"]
    fallback = scopes["fallback"]
    profile = "config/relay/profile.md"
    previous = runtime_receipt(fallback["receipt"])["inputs"][profile]
    following = runtime_receipt(scopes["explicit"]["receipt"])["inputs"][profile]
    assert previous["sha256"] != following["sha256"]
    assert following["previous"] == {key: previous[key] for key in ("sha256", "change")}
    editorial = fallback["tree_view"]
    ready = runs["archive_scope/fallback/editorial/ready"]
    assert ready["status"] == "PASS" and ready["comparison"] == editorial["ref"] == fallback["archive"]
    assert ready["source_ref"] == editorial["tree"] and editorial["doc"] == "editorial/README.md"
    earlier = payload(fallback["successors"]["valid"]["original"])["proof"]["baseline"]
    assert payload(editorial["original"])["proof"]["baseline"] == earlier


def verify_review_controls(timeline, runs):
    for mode in ("missing", "wrong_digest"):
        assert timeline["close_observations"][mode]["status"] == "FAIL"
    accepted = payload(timeline["second_acceptance"])["record"]
    assert accepted["plan_source"] == timeline["effective_second_plan"] and accepted["archived_plan"] == "consumer-plan.json"
    assert accepted["plan_sha256"] == timeline["second_plan"]["sha256"]
    accepted_run = runs.get("archived_spec_restored_delivery", runs["second_candidate"])
    assert accepted["delivery"]["run_id"] == accepted_run["run_id"]
    assert all(proof["sha256"] == check(accepted_run, proof["check"])["artifact"]["sha256"]
               for proof in accepted["delivery"]["observations"])
    assert runs["override_archive_inconsistent"]["status"] == "PENDING"
    assert timeline["override_fresh_worktree_clean"]
    missing = runs["override_snapshot_missing"]
    assert {"code": "consumer-continuity-origin", "status": "PENDING"} in missing["findings"]
    assert {identity for item in missing["inherited"] for identity in item["consumers"]["event-transport"]} == set(TRUTH)
    assert timeline["untracked_markdown"] == {"status": "FAIL", "behavior_files": ["tests/consumer-contract.md"]}
    for label in ("changed_observation_input", "active_markdown", "replacement_unapproved"):
        assert runs[label]["status"] == "FAIL" and {"code": "inherited-consumer", "status": "FAIL"} in runs[label]["findings"]
    for label in ("archive_proposal_default", "archive_proposal_explicit"):
        assert runs[label]["status"] == "FAIL" and {"code": "consumer-continuity-history", "status": "FAIL"} in runs[label]["findings"]
    old_junit = runs["stale_junit"]
    before = ET.fromstring(artifact_bytes(old_junit["submitted_case_report"]))
    assert before.get("ark_run_id") == runs["replacement_delivery"]["run_id"] != old_junit["run_id"]
    assert old_junit["status"] == "PENDING" and "exact ARK_RUN_ID" in check(old_junit, "revised")["execution"]["reason"]
    assert timeline["approved_replacement"]["old"] != timeline["approved_replacement"]["new"]
    assert runs["replacement_current"]["status"] == runs["replacement_survives_archive"]["status"] == "PASS"


def normalized_digest(data):
    return hashlib.sha256((json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()).hexdigest()


def verify_original(timeline, runs, direction, accepted, old, new, observer, identity):
    artifact = timeline[f"{direction}_original"]
    wrapper = payload(artifact)
    proof = wrapper["proof"]
    ready = runs["replacement_original" if direction == "forward" else "reverse_original"]
    assert wrapper["sha256"] == normalized_digest(proof) and proof["phase"] == "ready"
    assert proof["run_id"] == ready["run_id"] and proof["fingerprint"] == ready["fingerprint"]
    transition, = proof["identity"]["transitions"]
    assert transition["old"][2] == old and transition["new"] == new
    report, = proof["checks"]
    raw = base64.b64decode(report["raw_base64"], validate=True)
    assert report["check"] == observer and report["cases"] == [identity]
    assert hashlib.sha256(raw).hexdigest() == report["sha256"] == check(ready, observer)["artifact"]["sha256"]
    assert accepted["delivery"]["original_observations_sha256"] == artifact["sha256"]
    return proof["identity"]["change"]


def verify_lifecycle_controls(timeline, runs):
    forward = payload(timeline["approved_replacement"]["receipt"])
    reverse = payload(timeline["restored_replacement"]["receipt"])
    for wrapper in (forward, reverse):
        assert normalized_digest(wrapper["record"]) == wrapper["sha256"]
    forward, reverse = forward["record"], reverse["record"]
    original = timeline["approved_replacement"]["old"]
    amended = timeline["approved_replacement"]["new"]
    assert forward["sequence"] < reverse["sequence"]
    assert verify_original(timeline, runs, "forward", forward, original, amended, "transport", "R02") == forward["change"]
    assert verify_original(timeline, runs, "reverse", reverse, amended, original, "revised", "transport::revised_epoch") == reverse["change"]
    restored = next(row for row in reverse["assertions"] if row["id"] == "R02")
    assert restored["identity"] == original and restored["previous"] == ["event-transport", "R02-revised", amended]
    revised = next(row for row in forward["assertions"] if row["id"] == "R02-revised")["assertion"]
    for path in revised["module_entries"]["revised"]:
        artifact_bytes(timeline["module_binding"][path])
        assert timeline["module_binding"][path]["sha256"] == revised["files"][path]
    assert timeline["close_missing_original"]["status"] == "FAIL"
    assert timeline["close_missing_archived_spec"]["status"] == "FAIL"
    second = payload(timeline["second_acceptance"])["record"]
    assert second["spec_files"] == {"specs/relay-batch/spec.md": timeline["sealed_batch_spec"]["sha256"]}
    artifact_bytes(timeline["sealed_batch_spec"])
    expected = {
        "module_entry_missing": ("PENDING", "consumer-continuity"),
        "module_implementation_drift": ("FAIL", "inherited-consumer"),
        "replacement_no_ready_default": ("PENDING", "consumer-original"),
        "replacement_no_ready_explicit": ("PENDING", "consumer-original"),
        "replacement_ready_on_modified_runtime": ("FAIL", "consumer-original"),
        "reverse_wrong_original": ("PENDING", "consumer-original"),
        "restored_next_omission": ("FAIL", "inherited-consumer"),
        "archived_spec_removed_default": ("FAIL", "consumer-continuity-history"),
        "archived_spec_added_explicit": ("FAIL", "consumer-continuity-history"),
        "late_base_spec_delivery": ("FAIL", "consumer-continuity-history"),
    }
    for label, (status, code) in expected.items():
        assert runs[label]["status"] == status and any(row["code"] == code for row in runs[label]["findings"])
    assert timeline["replacement_no_ready_check"]["status"] == "PENDING"
    assert timeline["late_base_spec_check"]["status"] == "FAIL" and timeline["late_base_spec_check"]["executed_check_count"] == 0
    assert timeline["restored_archive_prose_control"] == {"status": "PASS", "executed_check_count": 0, "changes": []}
    unrelated = timeline["unrelated_active_drift"]
    assert unrelated["status"] == "FAIL" and any(row.get("phase") == "delivery" and row["status"] == "PASS" for row in unrelated["changes"])
    assert any(row.get("paths") == ["tests/operator_observer/__init__.py"]
               for row in timeline["unrelated_active_input_drift"]["changes"])
    assert timeline["related_verified_drift"]["status"] == "PASS"
    assert runs["replacement_current_default"]["status"] == "PASS"
    assert observations(runs["restored_next_executes"], "transport")["R02"] == TRUTH["R02"]


def verify_baseline_controls(timeline, runs):
    assert timeline["markdown_output"] == {"original": "events", "changed": "alternate:events"}
    path = "config/relay/channel.md"
    earlier = payload(timeline["forward_previous_baseline"])["proof"]
    renewed = payload(timeline["forward_original"])["proof"]
    change = timeline["advanced_baseline"]
    assert earlier["schema_version"] == renewed["schema_version"] == 2
    assert earlier["identity"] == renewed["identity"]
    assert earlier["source_ref"] == change["previous"] and renewed["source_ref"] == change["current"]
    assert earlier["run_id"] != renewed["run_id"]
    assert earlier["baseline"]["observation_inputs"] == renewed["baseline"]["observation_inputs"]
    assert {"tests/observe.py", "tests/test_downstream.py", "tests/consumer-contract.md"} <= renewed["baseline"]["observation_inputs"].keys()
    assert earlier["baseline"]["runtime"][path]["sha256"] != renewed["baseline"]["runtime"][path]["sha256"]
    assert renewed["baseline"]["runtime"][path] == {"sha256": change["input"]["sha256"], "change": "advance-channel-generation"}
    artifact_bytes(change["input"])
    old_anchor = payload(timeline["refreshed_anchor"]["original"])
    new_anchor = payload(timeline["refreshed_anchor"]["renewed"])
    assert old_anchor["source_ref"] == earlier["source_ref"] and new_anchor["source_ref"] == renewed["source_ref"]
    for label in ("stale_baseline_default", "stale_baseline_explicit", "stale_baseline_previous_base", "ready_previous_baseline"):
        assert runs[label]["status"] == "PENDING" and {"code": "consumer-original", "status": "PENDING"} in runs[label]["findings"]
    for label in ("ready_rejects_markdown_runtime", "ready_rejects_observer", "ready_rejects_declared_input"):
        assert {"code": "consumer-original", "status": "PENDING"} in runs[label]["findings"]
        assert not any(check["status"] == "PASS" and "artifact" in check for check in runs[label]["checks"])
    assert timeline["stale_baseline_check"]["status"] == "PENDING"
    assert timeline["close_wrong_baseline"]["status"] == "FAIL"
    for label in ("independent_runtime_delivery", "same_baseline_worktree", "older_coverage_executes_replacement"):
        assert runs[label]["status"] == "PASS"
    successor = payload(timeline["approved_replacement"]["receipt"])["record"]
    assert successor["plan"]["continuity"] == ["relay.py"] and path not in successor["runtime_files"]
    assert runs["older_coverage_missing_replacement"]["status"] == "FAIL"
    assert {"code": "inherited-consumer", "status": "FAIL"} in runs["older_coverage_missing_replacement"]["findings"]
    assert check(runs["older_coverage_executes_replacement"], "revised")["execution"]["required"] == ["transport::revised_epoch"]
    assert timeline["narrow_replacement_prose"]["status"] == "PASS" and timeline["narrow_replacement_prose"]["executed_check_count"] == 0


def verify_repeated_deliveries(timeline, runs):
    annotation = "config/relay/annotations.md"
    channel = "config/relay/channel.md"
    rounds = timeline["repeated_runtime_delivery"]
    for label, row in rounds.items():
        assert not row["narrow_input_diff"] and row["before"] == row["after"] == row["archived"]
        assert row["candidate"] != row["archive_commit"]
        for mode in ("repeat_default", "repeat_narrowed", "repeat_check", "archive_recheck"):
            assert runs[f"{label}_{mode}"]["status"] == "PASS"
        assert runs[f"{label}_repeat_narrowed"]["comparison"] == row["candidate"]
        assert runs[f"{label}_repeat_check"]["comparison"] == row["candidate"]
        assert runs[f"{label}_archive_recheck"]["comparison"] == row["archive_commit"]
    first, second = rounds["independent_runtime"], rounds["restore_runtime_input"]
    rejected = runs["repeat_rejects_hidden_runtime_change"]
    assert rejected["status"] == "FAIL" and check(rejected, "transport")["status"] == "FAIL"
    assert first["archived"][channel] == second["archived"][channel]
    assert first["archived"][channel]["sha256"] == timeline["advanced_baseline"]["input"]["sha256"]
    assert first["annotations"] is None and first["archived"][annotation]["sha256"] is None
    restored = second["archived"][annotation]
    assert restored["change"] == second["change"]
    assert restored["previous"] == {"sha256": None, "change": first["change"]}
    assert restored["sha256"] == hashlib.sha256(artifact_bytes(second["annotations"])).hexdigest()
    baseline = payload(timeline["forward_original"])["proof"]["baseline"]["runtime"]
    assert baseline[annotation] == {key: restored[key] for key in ("sha256", "change")}


def verify_runtime_input_switch(timeline, runs):
    channel = "config/relay/channel.md"
    switched = timeline["switched_runtime_input"]
    assert switched["first"]["change"] == switched["accepted"]["change"] == "advance-channel-generation"
    assert runs["switch_first_input"]["status"] == "PASS"
    for name in ("uncommitted/full", "committed/default", "committed/narrow", "committed/verify"):
        rejected = runs[f"switch_{name}"]
        assert rejected["status"] == check(rejected, "transport")["status"] == "FAIL"
    for name in ("narrow", "verify"):
        assert runs[f"switch_committed/{name}"]["comparison"] == switched["rejected_commit"]
    assert runs["switch_recovered/narrow"]["comparison"] == switched["recovered_commit"]
    assert runs["switch_recovered/narrow"]["status"] == runs["switch_recovered/full"]["status"] == "PASS"
    assert switched["rejected_close"]["status"] == "FAIL" and "runtime input record" in switched["rejected_close"]["error"]
    assert switched["scope_control"] == [channel]
    archived = timeline["repeated_runtime_delivery"]["independent_runtime"]["archived"]
    assert archived[channel] == switched["accepted"]
    older = payload(timeline["forward_previous_baseline"])["proof"]["baseline"]["runtime"]
    newer = payload(timeline["forward_original"])["proof"]["baseline"]["runtime"]
    for unchanged in ("config/relay/profile.md", "config/relay/separate-profile.md"):
        assert older[unchanged] == newer[unchanged]
    assert newer[channel] == {key: switched["accepted"][key] for key in ("sha256", "change")}
    assert runs["same_baseline_worktree"]["status"] == "PASS"


if __name__ == "__main__":
    print(json.dumps(recompute(json.loads(Path(sys.argv[1]).read_text()))))
