"""Publish actual unittest case outcomes for the current installed CLI run."""
import importlib
import json
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class CaseResults(unittest.TextTestResult):
    def __init__(self, *args):
        super().__init__(*args)
        self.cases = []
        self.observations = {}

    def record(self, test, status):
        identity = test.id().split(".")[-1].removeprefix("test_")
        self.cases.append({"id": identity, "status": status})
        if hasattr(test, "observation"):
            self.observations[identity] = test.observation

    def addSuccess(self, test):
        super().addSuccess(test)
        self.record(test, "PASS")

    def addFailure(self, test, error):
        super().addFailure(test, error)
        self.record(test, "FAIL")

    def addError(self, test, error):
        super().addError(test, error)
        self.record(test, "FAIL")

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.record(test, "NOT_RUN")


if __name__ == "__main__":
    group, output = sys.argv[1:]
    # Controlled fixture for testing stale-report rejection without changing the accepted command.
    frozen = os.environ.get("ARK_I3_FIXTURE_CASE_SAMPLE")
    if group == "transport" and frozen:
        Path(output).write_bytes(Path(frozen).read_bytes())
        sys.exit(0)
    module = importlib.import_module({"ingress": "test_relay", "transport": "test_downstream", "batch": "test_batch"}[group])
    results = unittest.TextTestRunner(resultclass=CaseResults).run(unittest.defaultTestLoader.loadTestsFromModule(module))
    Path(output).write_text(json.dumps({"schema_version": 1, "run_id": os.environ["ARK_RUN_ID"],
                                      "cases": results.cases, "observations": results.observations}) + "\n", encoding="utf-8")
    sys.exit(0 if results.wasSuccessful() else 1)
