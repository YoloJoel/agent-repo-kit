"""Recompute frozen neutral-fixture judgments without importing the Kit runtime."""
import hashlib
import json
import math
from pathlib import Path
import statistics
import sys


def sha(data):
    return hashlib.sha256(data.encode()).hexdigest()


def canonical(data):
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def aggregate(values, mode):
    if mode == "p99":
        return sorted(values)[math.ceil(99 * len(values) / 100) - 1]
    return {"max": max, "min": min, "mean": statistics.mean, "median": statistics.median}[mode](values)


def required_outcome(states):
    return next((status for status in ("FAIL", "PENDING") if status in states), "PASS")


def verify_run(name, run, agreement, original, original_signature, check):
    record = run["observation"]
    recalculated_signature = sha(canonical({"agreement": agreement, "collector": check, "inputs": record["input_sha256"]}))
    assert recalculated_signature == record["signature"]
    if name == "stale" and run["raw"] is None:
        assert record["signature"] != original_signature and "fingerprint" in record["baseline_gap"]
        assert "collector" not in record and run["status"] == record["status"] == "PENDING"
        return "PENDING"
    raw = json.loads(run["raw"])
    assert sha(run["raw"]) == record["raw"]["sha256"]
    assert raw["run_id"] == run["run_id"] and raw["experiment"] == agreement["id"]
    assert raw["phase"] == ("baseline" if name == "original" else "candidate")
    assert record["collector"]["exit_code"] == 0 and sha(record["collector"]["log"]) == record["collector"]["log_sha256"]
    agreed = agreement["conditions"]
    if raw["conditions"] != agreed:
        assert name == "wrong-load" and run["status"] == record["status"] == "PENDING"
        return "PENDING"
    scope = ("unit", "boundary", "denominator")
    compatible = record["signature"] == original_signature
    samples = raw["samples"]
    trials = raw["trials"]
    assert len(trials) == agreed["repetitions"]
    times = [trial["elapsed_ns"] for trial in trials]
    latency = samples["batch-p99"]["values"]
    assert latency == (times[:-1] if name == "short" else times)
    worked = [trial["completed"] for trial in trials]
    assert samples["unsuccessful-jobs"]["values"] == [agreed["workload"]["offered"] - count for count in worked]
    expected_throughput = [count * 1_000_000_000 / elapsed for count, elapsed in zip(worked, times, strict=True)]
    assert samples["completed-throughput"]["values"] == expected_throughput
    measured = {row["name"]: row for row in record["metrics"]}
    states = []
    for metric, rule in agreement["metrics"].items():
        data = samples[metric]
        output = measured[metric]
        repetitions = agreed["repetitions"]
        if len(data["values"]) != repetitions or any(data[field] != rule[field] for field in scope):
            assert output["status"] == "PENDING"
            if rule.get("required", True):
                states.append("PENDING")
            continue
        value = aggregate(data["values"], rule["aggregate"])
        assert math.isclose(value, output["value"])
        sign = 1 if rule["direction"] == "lower" else -1
        original_value = aggregate(original["samples"][metric]["values"], rule["aggregate"])
        substates = []
        if "absolute" in rule:
            original_status = "PASS" if sign * (original_value - rule["absolute"]) <= 0 else "FAIL"
            if name == "original" or compatible:
                assert output["baseline_absolute"]["status"] == original_status
            if name != "original":
                status = "PASS" if sign * (value - rule["absolute"]) <= 0 else "FAIL"
                assert output["absolute"]["status"] == status
                substates.append(status)
        if "relative_max_regression_pct" in rule and name != "original":
            if compatible:
                delta = 100 * sign * (value - original_value) / abs(original_value)
                status = "PASS" if delta <= rule["relative_max_regression_pct"] else "FAIL"
                assert math.isclose(output["relative"]["regression_pct"], delta)
            else:
                status = "PENDING"
            assert output["relative"]["status"] == status
            substates.append(status)
        assert output["status"] == required_outcome(substates)
        if rule.get("required", True):
            states.append(output["status"])
    guards = {(row["domain"], row["id"]): row["status"] for row in record["guards"]}
    for domain, identities in agreement["guards"].items():
        for identity in identities:
            values = raw["guards"][domain][identity]
            assert len(values) == agreed["repetitions"] and all(type(item) is bool for item in values)
            status = "PASS" if all(values) else "FAIL"
            assert guards[(domain, identity)] == status
            states.append(status)
    verdict = required_outcome(states)
    assert run["status"] == record["status"] == verdict
    if name == "stale":
        assert not compatible and "fingerprint" in record["baseline_gap"]
    if name == "contention-leak":
        assert all(trial["contention"] == {"exhausted": True, "reentered": False} for trial in trials)
        assert min(worked) == agreed["workload"]["offered"]
        assert guards[("resource", "exhausted-and-reentered")] == "FAIL"
    elif name == "candidate" and "contention" in trials[0]:
        assert all(trial["contention"] == {"exhausted": True, "reentered": True} for trial in trials)
    if name == "omit":
        assert max(samples["batch-p99"]["values"]) < max(original["samples"]["batch-p99"]["values"])
        assert min(trial["completed"] for trial in raw["trials"]) < agreed["workload"]["offered"]
    return verdict


def read_capture(path):
    return json.loads(path.read_text(encoding="utf-8"))


def verify_approval(path):
    packet = read_capture(path)
    old_hash = sha(canonical(packet["old"]))
    target_hash = sha(canonical(packet["target"]))
    assert old_hash == packet["old_sha256"] and target_hash == packet["target_sha256"]
    assert f"Performance-Transition: batch-budget {old_hash} {target_hash}" in packet["decision"]
    assert any(row["code"] == "performance-decision" and row["status"] == "PENDING" for row in packet["unapproved_findings"])
    for name, agreement, expected in (("before_approval", packet["old"], "FAIL"), ("after_approval", packet["target"], "PASS"),
                                      ("after_archive", packet["target"], "PASS")):
        run = packet[name]
        assert sha(run["raw"]) == run["observation"]["raw"]["sha256"]
        raw = json.loads(run["raw"])
        assert raw["conditions"] == agreement["conditions"]
        rule = agreement["metrics"]["batch-p99"]
        measured = aggregate(raw["samples"]["batch-p99"]["values"], rule["aggregate"])
        assert run["status"] == ("PASS" if measured <= rule["absolute"] else "FAIL") == expected


def verify_currency(path):
    packet = read_capture(path)
    original, changed = packet["original_agreement"], packet["changed_agreement"]
    assert original["id"] == changed["id"] == "investigation"
    assert original["metrics"]["batch-p99"]["absolute"] != changed["metrics"]["batch-p99"]["absolute"]
    states = {}
    for name, run in packet["runs"].items():
        record = run["observation"]
        agreement = changed if name == "stale" else original
        if run["raw"] is None:
            assert name == "stale" and "collector" not in record
        else:
            assert sha(run["raw"]) == record["raw"]["sha256"]
            assert json.loads(run["raw"])["conditions"] == agreement["conditions"]
        assert record["input_sha256"][record["agreement"]] == sha(canonical(agreement))
        states[name] = run["status"]
    assert states == {"original": "PASS", "comparable": "PASS", "stale": "PENDING"}
    runs = packet["runs"]
    assert runs["original"]["observation"]["signature"] == runs["comparable"]["observation"]["signature"]
    assert runs["original"]["observation"]["signature"] != runs["stale"]["observation"]["signature"]


def main(path):
    bundle = json.loads(path.read_text(encoding="utf-8"))
    runs = bundle["runs"]
    original = json.loads(runs["original"]["raw"])
    judgments = {name: verify_run(name, run, bundle["agreement"], original,
                                  runs["original"]["observation"]["signature"], bundle["collector_definition"])
                 for name, run in runs.items()}
    assert bundle["unrelated_document"] == {"status": "PASS", "executed_check_count": 0}
    if "contention-leak" in runs:
        assert judgments.pop("contention-leak") == "FAIL"
        extra = {"contention-leak": "FAIL"}
    else:
        extra = {}
    assert judgments == {"original": "PASS", "candidate": "PASS", "ordinary": "PASS", "slow": "FAIL",
                         "wrong-load": "PENDING", "wrong-boundary": "PENDING", "wrong-denominator": "PENDING",
                         "short": "PENDING", "stale": "PENDING", "omit": "FAIL", "leak": "FAIL", "bleed": "FAIL", "fault": "FAIL"}
    verify_approval(path.with_name("absolute-and-approval.json"))
    verify_currency(path.with_name("threshold-currency.json"))
    print(json.dumps({"status": "PASS", "recomputed": judgments | extra, "approval": "PASS", "threshold_currency": "PASS"}, sort_keys=True))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
