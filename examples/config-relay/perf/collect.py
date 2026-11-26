"""Measure one ordered three-event group through the local transport boundary."""
import json
import os
from pathlib import Path
import platform
import sys
from time import perf_counter_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from relay import Relay
from transport import Transport


def one_group():
    transport = Transport()
    relay = Relay(transport, {"pending": 2})
    relay.configure({"pending": 2})
    items = [{"device": device, "seq": seq} for device, seq in [("a", 1), ("a", 1), ("b", 1)]]
    batch = getattr(relay, "accept_many", None)
    start = perf_counter_ns()
    results = batch(items) if batch else [relay.accept(item) for item in items]
    elapsed = perf_counter_ns() - start
    output = [[topic, payload["device"], payload["seq"], payload["epoch"]] for topic, payload in transport.sent]
    return {"duration_ns": elapsed, "entry": "batch" if batch else "single", "results": results, "events": output}


def main():
    one_group()
    started = perf_counter_ns()
    trials = [one_group() for _ in range(8)]
    elapsed = perf_counter_ns() - started
    if elapsed > 5_000_000_000:
        raise RuntimeError("The eight groups exceeded the declared sampling window")
    payload = {
        "schema_version": 1, "run_id": os.environ["ARK_RUN_ID"], "experiment": os.environ["ARK_PERFORMANCE_ID"],
        "phase": os.environ["ARK_PERFORMANCE_PHASE"],
        "conditions": {
            "workload": {"profile": "ordered-three-event-group", "offered": 3},
            "environment": {"python": platform.python_version(), "os": sys.platform, "machine": platform.machine()},
            "resource_limits": {"pending": 2}, "warmup": 1, "window_seconds": 5, "repetitions": 8,
        },
        "samples": {"group-p99": {"unit": "ns", "boundary": "public ingress group through transport",
                                  "denominator": "one fixed ordered three-event group",
                                  "values": [row["duration_ns"] for row in trials]}},
        "guards": {"behavior": {"observer-order-epoch": [
            row["results"] == ["accepted", "duplicate", "accepted"]
            and row["events"] == [["events", "a", 1, 1], ["events", "b", 1, 1]] for row in trials]}},
        "trials": trials, "sample_window_elapsed_ns": elapsed,
    }
    Path(os.environ["ARK_PERFORMANCE_REPORT"]).write_text(json.dumps(payload) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
