"""Path selection for durable consumer observations."""
import unittest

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
