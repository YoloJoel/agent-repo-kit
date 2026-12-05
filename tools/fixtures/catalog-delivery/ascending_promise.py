"""Assert the newly approved order and snapshot isolation on the frozen Catalog."""

import json
import os
from pathlib import Path
import unittest

from catalog import Catalog
from tests.catalog_cases import CaseResult


class AscendingPromise(unittest.TestCase):
    def test_order_and_snapshot_isolation(self):
        catalog = Catalog()
        for key in ("b", "a", "A"):
            catalog.put(key, object())
        snapshot = catalog.keys()
        observed = list(snapshot)
        snapshot.append("x")
        reread = catalog.keys()
        print(json.dumps({"observed_keys": observed, "after_mutating_snapshot": reread}), flush=True)
        self.assertIsNot(reread, snapshot)
        self.assertEqual(observed, ["A", "a", "b"])
        self.assertEqual(reread, observed)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(AscendingPromise)
    result = unittest.TextTestRunner(verbosity=2, resultclass=CaseResult).run(suite)
    report = {"schema_version": 1, "run_id": os.environ["ARK_RUN_ID"],
              "cases": [{"id": name, "status": state} for name, state in result.observed.items()]}
    Path(os.environ["ARK_CASE_REPORT"]).write_text(json.dumps(report) + "\n", encoding="utf-8")
    raise SystemExit(0 if result.wasSuccessful() and result.testsRun == 1 else 1)
