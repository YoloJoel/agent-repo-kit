"""Collect real digest-operation counts under the declared fixed workload."""
import hashlib
import json
import os
from pathlib import Path
import platform
import sys
import time

from batch import run_batch

config = json.loads(Path("config/shared.json").read_text())
load = json.loads(Path(sys.argv[1] if len(sys.argv) > 1 else "fixtures/load.json").read_text())
work = load[config["profile"]]
expected = [hashlib.sha256(value.encode()).hexdigest() for value in work]
run_batch(work, config["passes"])
started = time.monotonic()
trials = [run_batch(work, config["passes"]) for _ in range(3)]
elapsed = time.monotonic() - started
report = {
    "schema_version": 1,
    "run_id": os.environ["ARK_RUN_ID"],
    "experiment": os.environ["ARK_PERFORMANCE_ID"],
    "phase": os.environ["ARK_PERFORMANCE_PHASE"],
    "conditions": {
        "workload": {"profile": config["profile"], "inputs": work},
        "environment": {"python": platform.python_version(), "os": sys.platform, "machine": platform.machine()},
        "resource_limits": {"workers": 1},
        "warmup": 1, "window_seconds": 5 if elapsed <= 5 else "exceeded", "repetitions": len(trials),
    },
    "samples": {"digest-operations": {
        "unit": "calls", "boundary": "complete batch", "denominator": "fixed offered batch",
        "values": [count for _, count in trials],
    }},
    "guards": {"behavior": {"complete-output": [result == expected for result, _ in trials]}},
}
Path(os.environ["ARK_PERFORMANCE_REPORT"]).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
