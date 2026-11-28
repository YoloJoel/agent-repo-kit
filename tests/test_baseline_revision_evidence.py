"""Characterize a specification-only revision using the public #10 Catalog evidence."""
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys

from agent_repo_kit import core as kit
from test_workflows import RepositoryCase


# This evidence blob and catalog.py are identical at the #10 and #79 merge commits.
EVIDENCE_INPUT = Path(__file__).resolve().parents[1] / "docs/evidence/baseline-spec-use.json"
EVIDENCE_SHA256 = "33bcc276432c043b2df2817468a48ee761c5d3e8be6ec5d6ab1463ff0a3eb061"
SOURCE_SHA256 = "053eea73bdb5851fea3b4a6c8ba6f0fb6acf764885ab08c8d6fdc1807e8e0372"
REQUIREMENT = "REQ-CATALOG-004"
CONTRACT = "docs/baseline/contracts/catalog.md"
SUPPORT = "docs/baseline/catalog-revision-evidence.json"
SPEC = "openspec/specs/catalog/spec.md"
TEST = "tests/test_catalog_boundary.py"
SOURCE_REF = "catalog.py:L19-L20"
TEST_PROGRAM = """import json
import unittest

from catalog import Catalog


class CatalogBoundary(unittest.TestCase):
    def test_sorted_snapshot(self):
        # REQ-CATALOG-004
        catalog = Catalog()
        self.assertEqual(catalog.keys(), [])
        inserted = ["b", "a", "A"]
        for key in inserted:
            self.assertIs(catalog.put(key, object()), True)
        result = catalog.keys()
        self.assertIsInstance(result, list)
        self.assertEqual(result, ["A", "a", "b"])
        self.assertIsNot(result, catalog.keys())
        observed = result.copy()
        result.append("x")
        self.assertEqual(catalog.keys(), observed)
        print(json.dumps({"inserted": inserted, "ordered": observed}))
"""


class BaselineRevisionEvidenceTests(RepositoryCase):
    def locate(self, reference):
        path, first, last = re.fullmatch(r"([a-z_./]+):L(\d+)-L(\d+)", reference).groups()
        lines = (self.root / path).read_bytes().splitlines(keepends=True)
        self.assertTrue(1 <= int(first) <= int(last) <= len(lines), reference)
        return b"".join(lines[int(first) - 1:int(last)])

    def run_fixture(self, *args):
        return subprocess.run([sys.executable, "-B", *args], cwd=self.root, text=True,
                              capture_output=True, timeout=20, check=False)

    def spec_status(self, exit_code):
        result = self.run_fixture("hack/ai/ark.py", "baseline", "spec-status", "--scope", "catalog.py")
        self.assertEqual(result.returncode, exit_code, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def observed_outcome(self):
        result = self.run_fixture("-m", "unittest", "discover", "-s", "tests", "-v")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Ran 1 test", result.stderr)
        return json.loads(result.stdout)

    def review_revision(self, spec, support, retained_spans, observed):
        self.assertEqual(set(support), {REQUIREMENT})
        locations = support[REQUIREMENT]
        for role, (reference, expected) in retained_spans.items():
            self.assertIn(role, locations, f"Missing {role} locator")
            entry = locations[role]
            self.assertEqual(entry["location"], reference, role)
            self.assertEqual(self.locate(entry["location"]), expected, role)
            self.assertEqual(entry["sha256"], sha256(expected).hexdigest(), role)
        contract = re.search(r"(?m)^Baseline: (.+)$", spec).group(1)
        self.assertEqual(contract, CONTRACT)
        self.assertTrue((self.root / contract).is_file())
        self.assertIn(SOURCE_REF, (self.root / contract).read_text(encoding="utf-8"))
        self.assertIn(f"Evidence: {SUPPORT}\n", spec)
        self.assertIn("- GIVEN an empty Catalog\n", spec)
        inserted = re.search(r"(?m)^- WHEN inserting (.+) in that order$", spec).group(1)
        ordered = re.search(r"(?m)^- THEN keys\(\) returns (.+)$", spec).group(1)
        self.assertEqual(json.loads(inserted), observed["inserted"], "precondition inputs")
        self.assertEqual(json.loads(ordered), observed["ordered"], "observable outcome")
        self.assertIn("- AND mutating the returned list leaves the stored keys unchanged\n", spec)

    def test_revision_preserves_boundary_and_both_evidence_locations(self):
        evidence_bytes = EVIDENCE_INPUT.read_bytes()
        self.assertEqual(sha256(evidence_bytes).hexdigest(), EVIDENCE_SHA256)
        historical = json.loads(evidence_bytes)
        self.assertEqual(historical["parent_recheck"]["report"]["verification_status"], "PENDING")
        fixtures = historical["model_artifacts"]
        original_source = fixtures["catalog.py"].encode("utf-8")
        self.assertEqual(len(original_source), 563)
        self.assertEqual(sha256(original_source).hexdigest(), SOURCE_SHA256)
        old_clause = fixtures[SPEC].split(f"### Requirement: {REQUIREMENT} ", 1)[1]
        self.assertIn(SOURCE_REF, old_clause)
        self.assertIn('["A", "a", "b"]', old_clause)
        self.assertIn("#### Scenario: 排序与隔离", old_clause)

        source = self.root / "catalog.py"
        source.write_bytes(original_source)
        deposited_source = source.read_bytes()
        self.assertEqual(deposited_source, original_source)
        self.assertEqual(sha256(deposited_source).hexdigest(), SOURCE_SHA256)
        p = self.initialize("existing")
        contract = self.write(CONTRACT, fixtures[CONTRACT])
        test = self.write(TEST, TEST_PROGRAM)
        test_lines = TEST_PROGRAM.splitlines()
        first = test_lines.index("    def test_sorted_snapshot(self):") + 1
        test_ref = f"{TEST}:L{first}-L{len(test_lines)}"
        promise = (
            "# Catalog\n\n## Purpose\nReturn independent ordered key snapshots.\n\n## Requirements\n\n"
            f"### Requirement: {REQUIREMENT} Sorted key snapshot\n"
            f"Verification: automated\nBaseline: {CONTRACT}\n"
            "The Catalog SHALL return a new list of ascending string keys.\n\n"
            "#### Scenario: 排序与隔离\n"
            "- GIVEN an empty Catalog\n"
            '- WHEN inserting ["b", "a", "A"] in that order\n'
            '- THEN keys() returns ["A", "a", "b"]\n'
            "- AND mutating the returned list leaves the stored keys unchanged\n"
        )
        inline = f"Source: {SOURCE_REF}\nTest: {test_ref}\n"
        header = f"Baseline: {CONTRACT}\n"
        before = promise.replace(header, header + inline)
        self.write(SPEC, before)
        decision = self.write("docs/baseline/revision-review.md",
                              "# Preserve sorted snapshot behavior\n\n"
                              "Retain the existing boundary and link only; no change to the observed promise.\n")
        kit.knowledge_record(self.root, p, "contract", CONTRACT, ["catalog.py"], "fixture")
        kit.knowledge_transition(self.root, p, CONTRACT, "fixture",
                                 decision.relative_to(self.root).as_posix(), [REQUIREMENT])
        untouched = {path: path.read_bytes() for path in (source, test, contract)}
        references = {"source": SOURCE_REF, "test": test_ref}
        spans = {role: self.locate(ref) for role, ref in references.items()}
        self.assertEqual(spans["source"], b"    def keys(self):\n        return sorted(self._records)\n")
        self.assertIn(b'self.assertEqual(result, ["A", "a", "b"])', spans["test"])
        retained = {role: (reference, spans[role]) for role, reference in references.items()}

        before_result = self.observed_outcome()
        structural_red = self.spec_status(1)
        self.assertEqual(structural_red["specification_status"], "FAIL")
        self.assertEqual(structural_red["verification_status"], "PASS")
        self.assertEqual(
            [(finding["path"], before.splitlines()[finding["line"] - 1], finding["code"])
             for finding in structural_red["findings"]],
            [(SPEC, line, "spec-source-line-reference") for line in inline.splitlines()],
        )

        support = {REQUIREMENT: {
            role: {"location": ref, "sha256": sha256(spans[role]).hexdigest()}
            for role, ref in references.items()
        }}
        support_path = self.write(SUPPORT, json.dumps(support, indent=2) + "\n")
        evidence_link = f"Evidence: {SUPPORT}\n"
        after = before.replace(inline, evidence_link)
        self.write(SPEC, after)
        self.assertEqual(after.replace(evidence_link, ""), before.replace(inline, ""))
        self.assertEqual(self.spec_status(0)["status"], "PASS")
        after_result = self.observed_outcome()
        self.assertEqual(after_result, before_result)
        self.review_revision(after, json.loads(support_path.read_bytes()), retained, after_result)

        with self.subTest(control="omitted persisted test locator"):
            incomplete = json.loads(support_path.read_bytes())
            del incomplete[REQUIREMENT]["test"]
            support_path.write_text(json.dumps(incomplete), encoding="utf-8")
            self.assertEqual(self.spec_status(0)["status"], "PASS")
            with self.assertRaisesRegex(AssertionError, "Missing test locator"):
                self.review_revision(after, json.loads(support_path.read_bytes()), retained, after_result)
            support_path.write_text(json.dumps(support, indent=2) + "\n", encoding="utf-8")

        with self.subTest(control="credible but changed boundary outcome"):
            changed = after.replace('- THEN keys() returns ["A", "a", "b"]',
                                    '- THEN keys() returns ["b", "a", "A"]')
            self.assertNotEqual(changed, after)
            changed_spec = self.write(SPEC, changed)
            self.assertEqual(self.spec_status(0)["status"], "PASS")
            with self.assertRaisesRegex(AssertionError, "observable outcome"):
                self.review_revision(changed_spec.read_text(encoding="utf-8"),
                                     json.loads(support_path.read_bytes()), retained, self.observed_outcome())
            self.write(SPEC, after)

        self.assertEqual(self.spec_status(0)["status"], "PASS")
        self.review_revision(after, json.loads(support_path.read_bytes()), retained, self.observed_outcome())
        self.assertEqual({path: path.read_bytes() for path in untouched}, untouched)
