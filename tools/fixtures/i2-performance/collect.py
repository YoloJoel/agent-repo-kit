"""Run the neutral service and report wall-clock or explicitly synthetic samples."""
import json
import os
from pathlib import Path
import platform
import sys
import time

from worker import Pool, calculate


SYNTHETIC_PROFILE = "synthetic-governance-fixture"


def synthetic_elapsed_ns(mode):
    # Deliberate test inputs, not timings of the miniature service. Keep the original
    # above 60 ms, candidate below it, slow between 60 ms and 2 s, and all ordinary
    # samples within the 5 s window. The gate still decides from measurements.
    return {
        "original": 180_000_000,
        "slow": 700_000_000,
        "omit": 5_000_000,
        "over-window": 5_100_000_000,
    }.get(mode, 12_000_000)


def observed(load, config):
    return {"workload": {"profile": load["profile"], "domains": sorted(load["domains"]),
                         "offered": sum(map(len, load["domains"].values()))},
            "environment": {"python": platform.python_version(), "os": sys.platform, "machine": platform.machine()},
            "resource_limits": {"pool_capacity": config["capacity"]},
            "warmup": load["warmup"], "window_seconds": load["window_seconds"], "repetitions": load["repetitions"]}


def exercise(load, config):
    capacity, mode = config["capacity"], config["mode"]
    service = Pool(capacity)
    calculate.cache_clear()
    offered = [(domain, value) for domain, values in load["domains"].items() for value in values]
    expected = [load["expected"][str(value)] for _, value in offered]
    calculate.cache_clear()
    synthetic = load["profile"] == SYNTHETIC_PROFILE
    started = None if synthetic else time.perf_counter_ns()
    outputs = [service.emit(domain, value, mode) for domain, value in offered]
    elapsed = synthetic_elapsed_ns(mode) if started is None else time.perf_counter_ns() - started
    domains = {domain: expected[index] for index, (domain, _) in enumerate(offered)}
    isolated = service.state == domains
    clean = service.emit("release-probe", 17, mode) == load["expected"]["17"]
    probe = Pool(capacity)
    refused = []

    def fill(slot):
        if slot == capacity:
            refused.append(probe.emit("overflow", 17, mode) is None)
            return
        probe.emit(f"owner-{slot}", 17, mode, while_holding=lambda: fill(slot + 1))

    fill(0)
    exhausted = refused == [True]
    reentered = probe.emit("overflow", 17, mode) == load["expected"]["17"]
    incident = Pool(capacity)
    try:
        incident.emit("left", 1, mode, incident=True)
    except RuntimeError:
        released_after_failure = incident.emit("left", 17, mode) == load["expected"]["17"]
    survived = incident.emit("right", 17, mode) == load["expected"]["17"]
    done = sum(value is not None for value in outputs)
    assertions = {"behavior": {"complete-output": outputs == expected and done == len(offered),
                               "isolated-state": isolated},
                  "resource": {"released": clean and released_after_failure,
                               "exhausted-and-reentered": exhausted and reentered},
                  "fault": {"neighbor-progress": survived}}
    return elapsed, done, assertions, {"exhausted": exhausted, "reentered": reentered}


def main():
    load = json.loads(Path("fixtures/load.json").read_text())
    config = json.loads(Path("config/shared.json").read_text())
    conditions = observed(load, config)
    for _ in range(load["warmup"]):
        exercise(load, config)
    trials = [exercise(load, config) for _ in range(load["repetitions"])]
    if config["mode"] == "wrong-load":
        conditions["workload"]["profile"] = "different-trace"
    if any(elapsed > load["window_seconds"] * 1_000_000_000 for elapsed, _, _, _ in trials):
        conditions["window_seconds"] = "exceeded"
    latency = {"unit": "ns", "boundary": "complete service batch", "denominator": "fixed offered batch",
               "values": [elapsed for elapsed, _, _, _ in trials]}
    throughput = {"unit": "jobs/s", "boundary": "complete service batch", "denominator": "successful jobs per second",
                  "values": [done * 1e9 / elapsed for elapsed, done, _, _ in trials]}
    incomplete = {"unit": "jobs", "boundary": "complete service batch", "denominator": "fixed offered batch",
                  "values": [conditions["workload"]["offered"] - done for _, done, _, _ in trials]}
    if config["mode"] == "wrong-boundary":
        latency["boundary"] = "single worker"
    if config["mode"] == "wrong-denominator":
        throughput["denominator"] = "offered jobs per second"
    if config["mode"] == "short":
        latency["values"].pop()
    guards = {domain: {name: [sample[domain][name] for _, _, sample, _ in trials] for name in names}
              for domain, names in trials[0][2].items()}
    report = {"schema_version": 1, "run_id": os.environ["ARK_RUN_ID"], "experiment": os.environ["ARK_PERFORMANCE_ID"],
              "phase": os.environ["ARK_PERFORMANCE_PHASE"], "conditions": conditions,
              "samples": {"batch-p99": latency, "completed-throughput": throughput, "unsuccessful-jobs": incomplete}, "guards": guards,
              "trials": [{"elapsed_ns": elapsed, "completed": done, "contention": contention}
                         for elapsed, done, _, contention in trials]}
    Path(os.environ["ARK_PERFORMANCE_REPORT"]).write_text(json.dumps(report, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
