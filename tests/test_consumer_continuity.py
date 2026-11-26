"""Path selection for durable consumer observations."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from agent_repo_kit import core


class ConsumerContinuityTests(unittest.TestCase):
    def test_excluded_child_stays_excluded_from_inherited_obligation(self):
        metadata = {"scope": ["config/"], "scope_exclusions": ["config/other.json"]}
        self.assertFalse(core.continuity_scope(metadata, ["config/current.json"], ["config/other.json"]))
        self.assertTrue(core.continuity_scope(metadata, ["config/current.json"], ["config/current.json"]))
        self.assertTrue(core.continuity_scope(metadata, ["config/current.json"], ["config"]))

    def test_repository_fallback_uses_actual_diff(self):
        metadata = {"scope": ["."], "scope_source": "repository"}
        self.assertFalse(core.continuity_scope(metadata, ["README.md"], ["relay.py"]))
        self.assertTrue(core.continuity_scope(metadata, ["relay.py"], ["relay.py"]))

    def test_consumer_junit_needs_emitter_run_identity(self):
        with TemporaryDirectory() as temporary:
            report = Path(temporary) / "cases.xml"
            template = '<testsuite{}><testcase classname="observer" name="ordered"/></testsuite>'
            report.write_text(template.format(""))
            self.assertEqual(core.execution_cases(report, "junit", "current")[0]["status"], "PASS")
            for field in ('', ' ark_run_id="older"'):
                report.write_text(template.format(field))
                with self.assertRaisesRegex(core.KitError, "exact ARK_RUN_ID"):
                    core.execution_cases(report, "junit", "current", bound=True)
            report.write_text(template.format(' ark_run_id="current"'))
            self.assertEqual(core.execution_cases(report, "junit", "current", bound=True),
                             [{"id": "observer::ordered", "status": "PASS"}])
