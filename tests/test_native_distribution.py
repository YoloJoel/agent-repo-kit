"""Native distribution contracts, including an installed-folder-only execution path."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest

import agent_repo_kit
from agent_repo_kit import core as kit

ROOT = Path(__file__).resolve().parents[1]


def files_hash(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts}


class NativeDistributionTests(unittest.TestCase):
    """REQ-NATIVE-001: platform installation is separate from project initialization."""

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.workspace = Path(self.temporary.name).resolve()
        self.target = self.workspace / "business repository"
        self.target.mkdir()
        self.installed = self.workspace / "installed skills"
        shutil.copytree(ROOT / "skills", self.installed)

    def run_initializer(self, *args):
        path = self.installed / "initialize-repo/scripts/initialize.py"
        return subprocess.run([sys.executable, "-I", "-S", str(path), str(self.target), "--agents", "codex,claude", *args],
                              cwd=self.workspace, capture_output=True, encoding="utf-8")

    def test_claude_manifest_marketplace_and_standard_skill_layout(self):
        plugin = json.loads((ROOT / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
        market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual(plugin["name"], "agent-repo-kit")
        self.assertEqual(market["plugins"][0]["name"], plugin["name"])
        release = market["plugins"][0]
        self.assertEqual(release["source"]["source"], "url")
        self.assertEqual(release["source"]["url"], "https://github.com/YoloJoel/agent-repo-kit.git")
        self.assertRegex(release["source"]["sha"], r"^[0-9a-f]{40}$")
        self.assertRegex(release["version"], r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$")
        self.assertFalse((ROOT / "CLAUDE.md").exists(), "Claude does not load root CLAUDE as plugin instructions")
        names = sorted(p.parent.name for p in (ROOT / "skills").glob("*/SKILL.md"))
        self.assertEqual(names, ["baseline-repo", "initialize-repo", "optimize-performance"])
        for path in (ROOT / "skills").rglob("*"):
            self.assertFalse(path.is_symlink(), str(path))

    def test_copied_skill_only_initializes_without_repository_or_packages(self):
        shutil.rmtree(self.installed / "baseline-repo")
        shutil.rmtree(self.installed / "optimize-performance")
        (self.target / "app.py").write_text("def double(x):\n    return x * 2\n")
        (self.target / "README.md").write_text("Uncommitted user note\n")
        original = b"# Existing human rule\r\nPreserve API.  \r\n"
        (self.target / "AGENTS.md").write_bytes(original)
        result = self.run_initializer()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["entry"], "installed-skill")
        self.assertEqual(data["skill_delivery"], "installed")
        self.assertEqual(data["mode"], "existing")
        self.assertEqual(data["baseline"], "PENDING")
        self.assertTrue((self.target / "AGENTS.md").read_bytes().startswith(original))
        self.assertEqual((self.target / "README.md").read_text(encoding="utf-8"), "Uncommitted user note\n")
        self.assertFalse((self.target / ".agents/skills").exists())
        self.assertFalse((self.target / ".claude/skills").exists())
        self.assertTrue(all(item["skill_files"] is None for item in data["diagnostics"]["adapters"]))
        shutil.rmtree(self.installed)
        command = [sys.executable, "-I", "-S", str(self.target / "hack/ai/ark.py"), "doctor"]
        run = subprocess.run(command, cwd=self.target, capture_output=True, encoding="utf-8")
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def test_native_upgrade_keeps_legacy_unbacked_receipt_pending(self):
        for name in ('a.py', 'b.py', 'config.py'):
            (self.target/name).write_text('value = 1\n')
        self.assertEqual(self.run_initializer().returncode, 0)
        policy = self.target / '.ai/policy.json'
        p = json.loads(policy.read_text())
        p['source_paths'] = ['a.py', 'b.py', 'config.py']
        policy.write_text(json.dumps(p))
        def ark(*args, codes=(0,)):
            result = subprocess.run([sys.executable, '-I', '-S', str(self.target/'hack/ai/ark.py'), *args],
                                    cwd=self.target, capture_output=True, encoding='utf-8')
            self.assertIn(result.returncode, codes, result.stdout + result.stderr)
            return json.loads(result.stdout)
        ark('baseline', 'inventory', codes=(2,))
        document = 'docs/baseline/module.md'
        doc = self.target / document
        doc.write_text('# Module\n## Purpose\nExplain support.\n## Flow\nRead values.\n'
                       '## State and failure\nNo changes.\n## Evidence\na.py:L1\nb.py:L1\nconfig.py:L1\n## Gaps\nNo runtime.\n')
        for name in ('a.py', 'b.py'):
            ark('baseline', 'review', '--document', document, '--files', name, '--reviewer', name + ' reader')
        # Model rc.15's partial write after knowledge_record rejected the source.
        coverage = self.target/'docs/baseline/coverage.json'
        data = json.loads(coverage.read_text())
        data['files']['config.py'].update(status='reviewed', reviewer='legacy reader', document=document,
            document_sha256=hashlib.sha256(doc.read_bytes()).hexdigest(), level='static')
        coverage.write_text(json.dumps(data))
        mapping = 'docs/baseline/map.json'
        (self.target/mapping).write_text(json.dumps({'capabilities': [{'id': 'support', 'kind': 'supporting',
            'purpose': 'Support configuration.', 'status': 'excluded', 'reason': 'No standalone promise.',
            'sources': ['a.py', 'b.py', 'config.py']}]}))
        ark('baseline','coverage-record','--document',mapping,'--reviewer','reviewer',codes=(2,))
        snapshot_root = self.target / 'docs/baseline/raw/reviews'
        before = files_hash(snapshot_root)
        old_rows = json.loads(coverage.read_text())['files']
        self.assertEqual(self.run_initializer('--upgrade').returncode, 0)
        self.assertEqual(files_hash(snapshot_root), before)
        self.assertEqual(json.loads(coverage.read_text())['files'], old_rows)
        report = ark('baseline','coverage-status',codes=(2,))
        self.assertEqual((report['production_files'],report['reviewed_production_files'],report['source_review_pending']), (3,2,1))
        ark('baseline', 'review', '--document', document, '--files', 'config.py', '--reviewer', 'actual reader')
        report = ark('baseline','coverage-status')
        self.assertEqual((report['production_files'],report['reviewed_production_files'],report['source_review_pending']), (3,3,0))

    def test_installer_lock_does_not_turn_an_empty_repository_into_legacy_code(self):
        (self.target / "skills-lock.json").write_text('{"version": 1, "skills": {}}\n')
        result = self.run_initializer()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(json.loads(result.stdout)["mode"], "new")

    def test_project_installed_skills_are_preserved_without_duplicate_copy(self):
        installed = self.target / ".agents/skills"
        shutil.copytree(self.installed, installed)
        self.installed = installed
        before = files_hash(installed)
        first = self.run_initializer()
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertEqual(files_hash(installed), before)
        second = self.run_initializer()
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertEqual(json.loads(second.stdout)["changed"], [])
        self.assertEqual(files_hash(installed), before)

    def test_first_use_reuses_native_ledger_and_machine_evidence_paths(self):
        ledger = self.target / "docs/native/questions.md"
        ledger.parent.mkdir(parents=True)
        ledger.write_text("# Human native ledger\nKeep existing identifiers.\n", encoding="utf-8")
        args = ("--no-hooks", "--path", "questions=docs/native/questions.md", "--path", "evidence=docs/review-evidence")
        run = self.run_initializer(*args)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        policy = json.loads((self.target / ".ai/policy.json").read_text(encoding="utf-8"))
        self.assertEqual(policy["paths"]["questions"], "docs/native/questions.md")
        self.assertEqual(policy["paths"]["evidence"], "docs/review-evidence")
        self.assertFalse((self.target / "docs/baseline/questions.json").exists())
        self.assertEqual(ledger.read_text(encoding="utf-8"), "# Human native ledger\nKeep existing identifiers.\n")
        repeat = self.run_initializer(*args)
        self.assertEqual(repeat.returncode, 0, repeat.stdout + repeat.stderr)
        self.assertEqual(json.loads(repeat.stdout)["changed"], [])

    def test_bundle_corruption_fails_before_target_changes(self):
        resource = self.installed / "initialize-repo/scripts/resources.json"
        data = json.loads(resource.read_text(encoding="utf-8"))
        data["files"]["agents.md"] += "\nUnexpected change\n"
        resource.write_text(json.dumps(data))
        result = self.run_initializer()
        self.assertEqual(result.returncode, 1)
        self.assertIn("resources changed", json.loads(result.stdout)["error"])
        self.assertFalse((self.target / ".ai").exists())

    def test_resource_traversal_is_rejected_even_with_updated_checksum(self):
        resource = self.installed / "initialize-repo/scripts/resources.json"
        data = json.loads(resource.read_text(encoding="utf-8"))
        data["files"]["../escape.py"] = "raise RuntimeError('outside')\n"
        canonical = json.dumps(data["files"], ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        data["resources_sha256"] = hashlib.sha256(canonical).hexdigest()
        resource.write_text(json.dumps(data))
        result = self.run_initializer()
        self.assertEqual(result.returncode, 1)
        self.assertIn("Unsafe repository path", json.loads(result.stdout)["error"])
        self.assertFalse((self.target / ".ai").exists())

    def test_generated_native_bundle_drift_check(self):
        clone = self.workspace / "build-check"
        for name in ("src", "skills", "tools", ".claude-plugin"):
            shutil.copytree(ROOT / name, clone / name, ignore=shutil.ignore_patterns("__pycache__", "*.egg-info"))
        command = [sys.executable, str(clone / "tools/build_native.py"), "--check"]
        good = subprocess.run(command, capture_output=True, encoding="utf-8")
        self.assertEqual(good.returncode, 0, good.stdout + good.stderr)
        path = clone / "skills/initialize-repo/scripts/engine.py"
        path.write_text(path.read_text(encoding="utf-8") + "\n# stale emitted artifact\n", encoding="utf-8")
        bad = subprocess.run(command, capture_output=True, encoding="utf-8")
        self.assertEqual(bad.returncode, 1)
        self.assertIn("skills/initialize-repo/scripts/engine.py", json.loads(bad.stdout)["stale"])

    def test_package_runtime_and_plugin_versions_match(self):
        pyproject_version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
        plugin_version = json.loads((ROOT / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))["version"]
        resources_version = json.loads(
            (ROOT / "skills/initialize-repo/scripts/resources.json").read_text(encoding="utf-8")
        )["version"]
        self.assertEqual(
            {
                "package": agent_repo_kit.__version__,
                "core": kit.VERSION,
                "pyproject": pyproject_version,
                "plugin": plugin_version,
                "resources": resources_version,
            },
            {
                "package": kit.VERSION,
                "core": kit.VERSION,
                "pyproject": kit.VERSION,
                "plugin": kit.VERSION,
                "resources": kit.VERSION,
            },
        )

    def test_runtime_modules_parse_cleanly_and_detect_core_and_engine_drift(self):
        import ast

        runtime_dir = ROOT / "src/agent_repo_kit/runtime"
        modules = sorted(runtime_dir.glob("[0-9][0-9]_*.py"))
        self.assertGreaterEqual(len(modules), 9)
        for mod in modules:
            text = mod.read_text(encoding="utf-8")
            ast.parse(text)
            self.assertLessEqual(len(text.splitlines()), 1500, f"{mod.name} exceeded 1500 lines")

        clone = self.workspace / "runtime-drift"
        for name in ("src", "skills", "tools", ".claude-plugin"):
            shutil.copytree(ROOT / name, clone / name, ignore=shutil.ignore_patterns("__pycache__", "*.egg-info"))
        first_mod = sorted((clone / "src/agent_repo_kit/runtime").glob("[0-9][0-9]_*.py"))[0]
        first_mod.write_text(first_mod.read_text(encoding="utf-8") + "\n# runtime drift probe\n", encoding="utf-8")

        check_cmd = [sys.executable, str(clone / "tools/build_native.py"), "--check"]
        build_cmd = [sys.executable, str(clone / "tools/build_native.py")]
        bad = subprocess.run(check_cmd, capture_output=True, encoding="utf-8")
        self.assertEqual(bad.returncode, 1)
        stale = json.loads(bad.stdout)["stale"]
        self.assertIn("src/agent_repo_kit/core.py", stale)
        self.assertIn("skills/initialize-repo/scripts/engine.py", stale)

        rebuilt = subprocess.run(build_cmd, capture_output=True, encoding="utf-8")
        self.assertEqual(rebuilt.returncode, 0, rebuilt.stdout + rebuilt.stderr)
        good = subprocess.run(check_cmd, capture_output=True, encoding="utf-8")
        self.assertEqual(good.returncode, 0, good.stdout + good.stderr)


if __name__ == "__main__":
    unittest.main()
