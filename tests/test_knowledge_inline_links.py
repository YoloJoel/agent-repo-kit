"""Installed CLI regressions for current knowledge links in a synthetic consumer."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CASES = [
    ("balanced-present", "[指南](guide(v2).md)", ["guide(v2).md"], []),
    ("truncated-decoy", "[指南](guide(v2).md)", ["guide(v2"], ["guide(v2).md"]),
    ("balanced-missing", "[指南](guide(v2).md)", [], ["guide(v2).md"]),
    ("nested", "[valid](guide(v2(draft)).md)\n[missing](guide(v3(draft)).md)",
     ["guide(v2(draft)).md"], ["guide(v3(draft)).md"]),
    ("escaped", r"[valid](guide\(v2\).md)" "\n" r"[missing](guide\(v3\).md)",
     ["guide(v2).md"], ["guide(v3).md"]),
    ("titles", '[valid](guide(v2).md "Current guide")\n[missing](guide(v3).md \'Draft\')',
     ["guide(v2).md"], ["guide(v3).md"]),
    ("unfinished-double-title", '[bad](guide(v2).md "unfinished) [live](missing.md "Guide")',
     ["guide(v2).md"], ["missing.md"]),
    ("single-title-with-literal-link",
     """[a](guide(v2).md 'Los Angeles (the "City of Angels") [sample](literal.md)') [live](ok.md)""",
     ["guide(v2).md", "ok.md"], []),
    ("double-title-with-literal-link",
     """[a](guide(v2).md "A city (the 'City of Angels') [sample](literal.md)") [live](missing.md)""",
     ["guide(v2).md"], ["missing.md"]),
    ("escaped-title-quotes",
     r"""[a](guide(v2).md "escaped \") [sample](first.md)") """
     r"""[b](guide(v2).md 'escaped \') [sample](second.md)') [live](ok.md)""",
     ["guide(v2).md", "ok.md"], []),
    ("even-title-backslashes", r"""[a](<guide(v2).md> 'ends in \\') [live](missing.md)""",
     ["guide(v2).md"], ["missing.md"]),
    ("valid-before-unfinished-single-title",
     """[a](guide(v2).md "Guide") [bad](bad.md 'unfinished) [live](missing.md 'Later')""",
     ["guide(v2).md"], ["missing.md"]),
    ("plain-angle-reference-safety",
     "[plain](plain.md)\n[angle](<nested/reader notes.md>)\n[escape](../../../outside.md)\n[ref]: missing-ref.md",
     ["plain.md", "nested/reader notes.md"], ["../../../outside.md", "missing-ref.md"]),
    ("excluded-syntax",
     "[remote](https://example.invalid/guide(v2).md)\n[anchor](#heading)\n"
     "[protocol](//example.invalid/guide(v3).md)\n"
     "```md\n[example](ignored(v4).md)\n```\n`[example](ignored(v5).md)`\n"
     "<!-- [example](ignored(v6).md) -->", [], []),
    ("historical-exclusions", "[current](guide(v2).md#heading)", ["guide(v2).md"], []),
    ("independent-onboarding-gap", "[current](guide(v2).md)", ["guide(v2).md"], []),
]


class KnowledgeInlineLinkTests(unittest.TestCase):
    @staticmethod
    def write(root, relative, text):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n", encoding="utf-8")

    @staticmethod
    def command(root, argv):
        return subprocess.run(argv, cwd=root, text=True, encoding="utf-8", capture_output=True,
                              check=False, timeout=60,
                              env={**os.environ, "OPENSPEC_TELEMETRY": "0", "DO_NOT_TRACK": "1"})

    def initialize(self, root, mode):
        result = self.command(root, [sys.executable, "-I", "-S", str(self.installed / "scripts/initialize.py"),
                                     str(root), "--mode", mode, "--no-hooks"])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(json.loads(result.stdout)["entry"], "installed-skill")

    def review_new_project(self, root, ark):
        self.write(root, "app.py", "def value():\n    return 1")
        self.write(root, ".ai/project-entry.json", json.dumps({
            "language": "en", "purpose": "Expose the default integer value.",
            "stack": "Python standard library.", "boundaries": "app.py has no service dependencies.",
            "constraints": "value() returns 1 without side effects.",
            "workflow": "Validate current documentation against app.py.",
            "precedence": "Current behavior is specified in the project specs.",
            "source_evidence": {"app.py": "app.py:L1-L2"}, "reviewer": "fixture reviewer",
        }))
        self.write(root, "openspec/config.yaml",
                   "schema: spec-driven\ncontext: |\n  app.py exposes the default integer 1.\n"
                   "rules:\n  proposal:\n    - State any change to the default.\n"
                   "  specs:\n    - Describe the return value.\n  design:\n    - Preserve the absence of side effects.\n"
                   "  tasks:\n    - Check the returned integer.")
        for args in (("entry", "refresh"), ("openspec", "record", "--reviewer", "fixture reviewer")):
            result = self.command(root, [*ark, *args])
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_knowledge_link_matrix_through_installed_cli(self):
        observations = []
        if output := os.environ.get("ARK_KNOWLEDGE_LINK_MATRIX"):
            # Capture all rows even when an individual red subtest fails.
            self.addCleanup(lambda: Path(output).write_text(json.dumps(observations, indent=2, ensure_ascii=False)
                                                            + "\n", encoding="utf-8"))
        with tempfile.TemporaryDirectory(prefix="knowledge-links-") as temporary:
            work = Path(temporary)
            self.installed = work / "installed"
            shutil.copytree(ROOT / "skills/initialize-repo", self.installed)
            for name, link, present, missing in CASES:
                for args in (("spec", "validate"), ("onboarding-status", "--record")):
                    with self.subTest(case=name, command=" ".join(args)):
                        root = work / (name + "-" + args[0])
                        root.mkdir()
                        existing = name == "independent-onboarding-gap"
                        if existing:
                            self.write(root, "app.py", "def value():\n    return 1")
                        self.initialize(root, "existing" if existing else "new")
                        self.assertEqual((root / "hack/ai/ark.py").read_bytes(),
                                         (ROOT / "skills/initialize-repo/scripts/engine.py").read_bytes())
                        ark = [sys.executable, "-I", "-S", "hack/ai/ark.py"]
                        if not existing and args[0] == "onboarding-status":
                            self.review_new_project(root, ark)
                        self.write(root, "docs/baseline/notes.md", link)
                        for relative in present:
                            self.write(root, "docs/baseline/" + relative, "# Heading")
                        if name == "historical-exclusions":
                            for relative in ("docs/baseline/raw/old.md", "docs/evidence/old.md",
                                             "openspec/changes/archive/2026-01-01-old/specs/old/spec.md"):
                                self.write(root, relative, "[historic](ignored(v2).md)")
                        run = self.command(root, [*ark, *args])
                        data = json.loads(run.stdout)
                        broken = [item for item in data["findings"] if item["code"] == "knowledge-broken-link"]
                        status = "PENDING" if missing or existing and args[0] == "onboarding-status" else "PASS"
                        observed = {"case": name, "command": "ark " + " ".join(args), "exit": run.returncode,
                                    "status": data["status"], "artifact_link_status": data.get("artifact_link_status"),
                                    "broken_links": broken,
                                    "other_codes": sorted({item["code"] for item in data["findings"]
                                                           if item["code"] != "knowledge-broken-link"})}
                        observations.append(observed)
                        if args[0] == "onboarding-status":
                            snapshot = root / ".ai/runtime/final-onboarding.json"
                            recorded = json.loads(snapshot.read_text(encoding="utf-8"))["result"]
                            observed["receipt_matches_stdout"] = recorded == data
                            self.assertEqual(recorded, data)
                        self.assertEqual(sorted(item["target"] for item in broken), sorted(missing), observed)
                        self.assertTrue(all(item["path"] == "docs/baseline/notes.md" and item["status"] == "PENDING"
                                            for item in broken))
                        self.assertEqual((data["status"], run.returncode), (status, 2 if status == "PENDING" else 0),
                                         observed)
                        if args[0] == "onboarding-status":
                            self.assertEqual(data["artifact_link_status"], "PENDING" if missing else "PASS")
                            if existing:
                                self.assertIn("onboarding-artifacts-unaudited", observed["other_codes"])
                        else:
                            self.assertIs(data["business_checks_executed"], False)
