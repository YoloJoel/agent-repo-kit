"""Exercise the historical REQ-CATALOG-004 promise on the untouched fixture."""

import json
import os
from pathlib import Path
import unittest

from catalog import Catalog
from tests.catalog_cases import CaseResult


class DescendingPromise(unittest.TestCase):
    def test_accepted_descending_order(self):
        catalog = Catalog()
        for key in ("b", "a", "A"):
            catalog.put(key, object())
        actual = catalog.keys()
        expected = ["b", "a", "A"]
        print(json.dumps({"observed_keys": actual, "accepted_keys": expected}), flush=True)
        self.assertEqual(actual, expected)


def main():
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(DescendingPromise)
    result = unittest.TextTestRunner(verbosity=2, resultclass=CaseResult).run(suite)
    report = {"schema_version": 1, "run_id": os.environ["ARK_RUN_ID"],
              "cases": [{"id": name, "status": state} for name, state in result.observed.items()]}
    Path(os.environ["ARK_CASE_REPORT"]).write_text(json.dumps(report) + "\n", encoding="utf-8")
    return 0 if result.wasSuccessful() and result.testsRun == 1 else 1


if __name__ == "__main__":
    raise SystemExit(main())
