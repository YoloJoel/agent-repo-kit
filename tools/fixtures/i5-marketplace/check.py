"""Observe the public result separately from its cost."""
import hashlib
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd() / "service"))
from batch import run_batch

config = json.loads(Path("config/shared.json").read_text())
work = json.loads(Path("fixtures/load.json").read_text())[config["profile"]]
result, _ = run_batch(work, config["passes"])
passed = result == [hashlib.sha256(value.encode()).hexdigest() for value in work]
Path(os.environ["ARK_CASE_REPORT"]).write_text(json.dumps({
    "schema_version": 1,
    "run_id": os.environ["ARK_RUN_ID"],
    "cases": [{"id": "batch-output", "status": "PASS" if passed else "FAIL"}],
}))
raise SystemExit(0 if passed else 1)
