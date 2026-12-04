"""Persistent characterization of the four published Catalog requirements."""
import json
import os
from pathlib import Path
import sys
import unittest

from catalog import Catalog


class Catalog001(unittest.TestCase):
    """REQ-CATALOG-001 / CASE-CATALOG-001."""

    def test_empty_and_instance_isolation(self):
        first, second = Catalog(), Catalog()
        self.assertEqual(first.keys(), [])
        self.assertEqual(second.keys(), [])
        value = object()
        self.assertIs(first.put("isolation", value), True)
        self.assertIs(first.get("isolation"), value)
        self.assertEqual(second.keys(), [])
        with self.assertRaises(KeyError) as missing:
            second.get("isolation")
        self.assertEqual(missing.exception.args, ("isolation",))
        self.assertEqual(second.keys(), [])


class Catalog002(unittest.TestCase):
    """REQ-CATALOG-002 / CASE-CATALOG-002 through CASE-CATALOG-005."""

    def test_invalid_keys_are_rejected_without_mutation(self):
        catalog = Catalog()
        for key in ("", None, 7, []):
            with self.subTest(key=key):
                with self.assertRaises(ValueError) as rejection:
                    catalog.put(key, object())
                self.assertEqual(str(rejection.exception), "key must be nonempty text")
                self.assertEqual(catalog.keys(), [])

    def test_new_text_and_space_accept_real_values(self):
        catalog = Catalog()
        for key in ("word", " "):
            with self.subTest(key=key):
                value = object()
                self.assertIs(catalog.put(key, value), True)
                self.assertIs(catalog.get(key), value)
        self.assertEqual(catalog.keys(), [" ", "word"])

    def test_equal_repeat_preserves_original_identity(self):
        catalog = Catalog()
        original = [1]
        equal = [1]
        self.assertIsNot(original, equal)
        catalog.put("equal", original)
        self.assertIs(catalog.put("equal", equal), False)
        self.assertIs(catalog.get("equal"), original)
        self.assertEqual(catalog.keys(), ["equal"])

    def test_conflict_raises_and_leaves_record_unchanged(self):
        catalog = Catalog()
        original = [1]
        catalog.put("clash", original)
        with self.assertRaises(ValueError) as rejection:
            catalog.put("clash", [2])
        self.assertEqual(str(rejection.exception), "conflict")
        self.assertIs(catalog.get("clash"), original)
        self.assertEqual(original, [1])
        self.assertEqual(catalog.keys(), ["clash"])


class Catalog003(unittest.TestCase):
    """REQ-CATALOG-003 / CASE-CATALOG-006 and CASE-CATALOG-007."""

    def test_get_returns_original_and_observes_value_mutation(self):
        catalog = Catalog()
        value = [1]
        catalog.put("read", value)
        self.assertIs(catalog.get("read"), value)
        value.append(2)
        self.assertEqual(catalog.get("read"), [1, 2])
        self.assertIs(catalog.get("read"), value)

    def test_missing_keys_raise_and_do_not_insert(self):
        catalog = Catalog()
        for missing in ("missing", ""):
            with self.subTest(key=missing):
                with self.assertRaises(KeyError) as failure:
                    catalog.get(missing)
                self.assertEqual(failure.exception.args, (missing,))
        self.assertEqual(catalog.keys(), [])


class Catalog004(unittest.TestCase):
    """REQ-CATALOG-004 / CASE-CATALOG-008."""

    def test_keys_are_sorted_independent_lists(self):
        catalog = Catalog()
        for key in ("b", "a", "A"):
            catalog.put(key, object())
        first = catalog.keys()
        second = catalog.keys()
        self.assertIsInstance(first, list)
        self.assertIsInstance(second, list)
        self.assertIsNot(first, second)
        self.assertEqual(first, ["A", "a", "b"])
        self.assertEqual(second, ["A", "a", "b"])
        first.append("x")
        second.clear()
        self.assertEqual(catalog.keys(), ["A", "a", "b"])


class CaseResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.observed = {}

    def addSuccess(self, test):
        super().addSuccess(test)
        self.observed[test.id()] = "PASS"

    def addFailure(self, test, error):
        super().addFailure(test, error)
        self.observed[test.id()] = "FAIL"

    def addError(self, test, error):
        super().addError(test, error)
        self.observed[test.id()] = "FAIL"

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.observed[test.id()] = "NOT_RUN"

    def addSubTest(self, test, subtest, error):
        super().addSubTest(test, subtest, error)
        if error is not None:
            self.observed[test.id()] = "FAIL"


def main():
    suite = unittest.defaultTestLoader.loadTestsFromName(f"tests.catalog_cases.{sys.argv[1]}")
    result = unittest.TextTestRunner(verbosity=2, resultclass=CaseResult).run(suite)
    data = {"schema_version": 1, "run_id": os.environ["ARK_RUN_ID"],
            "cases": [{"id": name, "status": state} for name, state in sorted(result.observed.items())]}
    Path(os.environ["ARK_CASE_REPORT"]).write_text(json.dumps(data) + "\n", encoding="utf-8")
    return 0 if result.wasSuccessful() and result.testsRun else 1


if __name__ == "__main__":
    raise SystemExit(main())
