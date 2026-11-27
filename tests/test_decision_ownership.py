"""Installed decision writes and an exact-byte migration exercise."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from agent_repo_kit import core as kit
from test_native_distribution import ROOT
from test_workflows import RepositoryCase


class DecisionOwnershipTests(RepositoryCase):
    roles = ('docs/baseline/questions.json', 'docs/baseline/questions.md', 'docs/baseline/decision-details.md')
    add = ('decision', 'add', '--id', 'Q-8', '--category', 'fact', '--question', 'Where is the order defined?',
           '--scope', 'app.py')
    resolve = ('decision', 'resolve', '--id', 'Q-8', '--outcome', 'Keep the inspected order', '--reviewer',
               'fixture operator', '--evidence', 'app.py')

    def install(self, *args):
        with TemporaryDirectory(prefix='installed-decision-skill-') as directory:
            target = Path(directory) / 'fixture-installer'
            shutil.copytree(ROOT / 'skills/initialize-repo', target)
            result = subprocess.run((sys.executable, '-I', '-S', str(target / 'scripts/initialize.py'),
                                     str(self.root), '--no-hooks', '--ci', 'none', *args),
                                    cwd=self.root, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(json.loads(result.stdout)['entry'], 'installed-skill')

    def ark(self, *args, exit_code=0):
        result = subprocess.run((sys.executable, '-I', '-S', 'hack/ai/ark.py', *args), cwd=self.root,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, exit_code, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def snapshot(self, paths=None):
        return {path: (self.root / path).read_bytes() if (self.root / path).is_file() else None
                for path in (paths or (*self.roles, kit.MANIFEST))}

    def test_native_approval_and_view_bytes_are_read_only(self):
        self.write('app.py', 'VALUE = 2\n')
        paths = ('govern/choices.json', 'govern/summary.md', 'govern/cards.md')
        source = {'format': 'team-v3', 'questions': [{'id': 'Q-8', 'status': 'accepted',
                   'reviewer': 'native-board', 'approval_ref': 'BOARD-17'}]}
        self.write(paths[0], json.dumps(source))
        self.write(paths[1], '# Human summary').write_bytes(b'# Human summary\r\nBoard-17')
        self.write(paths[2], '# Human narrative without final newline')
        before = self.snapshot(paths)
        self.install(*(arg for role, path in zip(('questions', 'decision_view', 'decision_details'), paths)
                       for arg in ('--path', role + '=' + path)))
        self.assertEqual(self.snapshot(paths), before)
        found = self.ark('decision', 'list')
        self.assertEqual((found['path'], found['data']), (paths[0], source))
        for command in (self.add, self.resolve):
            denied = self.ark(*command, exit_code=1)
            self.assertIn(paths[0], denied['error'])
            self.assertEqual(self.snapshot(paths), before)
        self.assertFalse((self.root / self.roles[0]).exists())
        source['questions'][0]['approval_ref'] = 'BOARD-18'
        self.write(paths[0], json.dumps(source))
        self.assertEqual(self.ark('decision', 'list')['data'], source)
        self.assertEqual(self.snapshot(paths[1:]), {key: before[key] for key in paths[1:]})

    def test_unknown_v1_and_opaque_json_are_readable_without_implicit_adoption(self):
        self.write('app.py', 'VALUE = 2\n')
        self.write(self.roles[0], '{"schema_version":1,"questions":[]}')
        self.install()
        before = self.snapshot()
        self.ark(*self.add, exit_code=1)
        self.install()
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.ark('decision', 'list')['questions'], [])
        self.write(self.roles[0], '{unfamiliar format')
        read = self.ark('decision', 'list')
        self.assertEqual(read['path'], self.roles[0])
        self.assertEqual(read['content'], '{unfamiliar format')
        self.ark(*self.resolve, exit_code=1)

    def test_first_view_conflict_and_later_source_or_view_edit_preserve_group(self):
        self.write('app.py', 'VALUE = 2\n')
        self.install()
        self.assertEqual(self.ark('decision', 'list')['questions'], [])
        summary = self.write(self.roles[1], 'Human draft')
        before = self.snapshot()
        self.ark(*self.add, exit_code=1)
        self.assertEqual(self.snapshot(), before)
        summary.rename(self.root / 'preserved-draft.md')
        self.ark(*self.add)
        owned = self.snapshot()
        for path in (self.roles[0], self.roles[1], self.roles[2]):
            with self.subTest(path=path):
                (self.root / path).write_bytes(owned[path] + b'\r\n')
                edited = self.snapshot()
                self.ark(*self.resolve, exit_code=1)
                self.assertEqual(self.snapshot(), edited)
                (self.root / path).write_bytes(owned[path])
        self.ark(*self.resolve)
        ledger = self.ark('decision', 'list')['questions'][0]
        self.assertEqual((ledger['id'], ledger['status'], ledger['history'][0]['status']),
                         ('Q-8', 'resolved', 'open'))
        self.assertEqual(ledger['evidence']['app.py'], kit.digest((self.root / 'app.py').read_bytes()))

    def test_legacy_migration_binds_paths_and_contents_without_rewriting(self):
        self.write('app.py', 'VALUE = 2\n')
        self.install()
        self.ark(*self.add)
        self.ark(*self.resolve)
        manifest = kit.read_json(self.root / kit.MANIFEST)
        manifest.pop('decision_writer', None)
        self.write(kit.MANIFEST, kit.dump(manifest))
        before = self.snapshot()
        self.install()
        self.assertEqual(self.snapshot(), before)
        self.ark(*self.resolve, exit_code=1)
        plan = self.ark('decision', 'migrate')
        self.assertEqual(self.snapshot(), before)
        token = plan['confirmation']
        self.assertEqual(plan['files']['source']['path'], self.roles[0])

        policy = kit.policy_at(self.root)
        original_policy = (self.root / kit.POLICY).read_bytes()
        policy['paths']['decision_details'] = 'manual/alternate.md'
        self.write(kit.POLICY, kit.dump(policy))
        self.ark('decision', 'migrate', '--confirm', token, exit_code=1)
        (self.root / kit.POLICY).write_bytes(original_policy)

        (self.root / self.roles[0]).write_bytes(before[self.roles[0]] + b'\n')
        self.ark('decision', 'migrate', '--confirm', token, exit_code=1)
        (self.root / self.roles[0]).write_bytes(before[self.roles[0]])
        result = self.ark('decision', 'migrate', '--confirm', token)
        self.assertTrue(result['changed'])
        self.assertEqual(self.snapshot(self.roles), {path: before[path] for path in self.roles})
        self.assertFalse(self.ark('decision', 'migrate', '--confirm', token)['changed'])
        self.ark(*self.resolve)
        self.ark('decision', 'migrate', '--confirm', token, exit_code=1)
        self.assertEqual(len(self.ark('decision', 'list')['questions'][0]['history']), 2)
        (self.root / kit.MANIFEST).unlink()
        self.assertEqual(len(self.ark('decision', 'list')['questions']), 1)
        self.ark(*self.resolve, exit_code=1)
        self.ark('decision', 'migrate', exit_code=1)

    def test_approved_writer_rejects_aliases_and_authoritative_mappings(self):
        self.write('app.py', 'VALUE = 2\n')
        self.install()
        self.ark(*self.add)
        policy = kit.policy_at(self.root)
        initial = (self.root / kit.POLICY).read_bytes()
        for path in (self.roles[1], 'openspec/specs/example/spec.md', 'docs/adr/0001.md',
                     'openspec/changes/archive/2026-01-01-example/record.md'):
            with self.subTest(path=path):
                policy['paths']['decision_details'] = path
                self.write(kit.POLICY, kit.dump(policy))
                before = self.snapshot((*self.roles, kit.MANIFEST, path))
                self.ark(*self.resolve, exit_code=1)
                self.assertEqual(self.snapshot((*self.roles, kit.MANIFEST, path)), before)
        (self.root / kit.POLICY).write_bytes(initial)
        alias = self.root / 'hardlinked.md'
        os.link(self.root / self.roles[1], alias)
        before = self.snapshot()
        self.ark(*self.resolve, exit_code=1)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(alias.read_bytes(), before[self.roles[1]])

    def test_legacy_manual_views_are_preserved_when_using_an_empty_alternate(self):
        self.write('app.py', 'VALUE = 2\n')
        self.install()
        self.ark(*self.add)
        manifest = kit.read_json(self.root / kit.MANIFEST)
        manifest.pop('decision_writer')
        self.write(kit.MANIFEST, kit.dump(manifest))
        manual = b'# Maintainer notes\r\nCurrent approval'
        (self.root / self.roles[1]).write_bytes(manual)
        before = self.snapshot()
        self.ark('decision', 'migrate', exit_code=1)
        self.assertEqual(self.snapshot(), before)

        alternate = 'manual/kit-summary.md'
        policy = kit.policy_at(self.root)
        policy['paths']['decision_view'] = alternate
        self.write(kit.POLICY, kit.dump(policy))
        token = self.ark('decision', 'migrate')['confirmation']
        self.ark('decision', 'migrate', '--confirm', token)
        self.assertFalse((self.root / alternate).exists())
        self.ark(*self.resolve)
        self.assertIn('Q-8', (self.root / alternate).read_text())
        self.assertEqual((self.root / self.roles[1]).read_bytes(), manual)

    def test_write_failure_and_concurrent_edit_can_recover(self):
        self.write('app.py', 'VALUE = 2\n')
        p = self.initialize()
        initial = self.snapshot()
        real_link = os.link

        def fail_first_view(source, target):
            if Path(target) == self.root / self.roles[2]:
                raise OSError('Injected first publication error')
            return real_link(source, target)

        with patch.object(kit.os, 'link', side_effect=fail_first_view), self.assertRaisesRegex(OSError, 'Injected'):
            kit.decision_record(self.root, p, 'Q-8', 'fact', 'Which order?', ['app.py'])
        self.assertEqual(self.snapshot(), initial)
        with kit.lock(self.root):
            self.assertIn('Another operation owns', self.ark(*self.add, exit_code=1)['error'])
        self.assertEqual(self.snapshot(), initial)
        kit.decision_record(self.root, p, 'Q-8', 'fact', 'Which order?', ['app.py'])
        before = self.snapshot()
        real_replace = os.replace

        def fail_manifest(source, target):
            if Path(target) == self.root / kit.MANIFEST:
                raise OSError('Injected manifest replacement error')
            return real_replace(source, target)

        with patch.object(kit.os, 'replace', side_effect=fail_manifest), self.assertRaisesRegex(OSError, 'Injected'):
            kit.decision_record(self.root, p, 'Q-8', outcome='Keep order', reviewer='fixture', evidence=['app.py'])
        self.assertEqual(self.snapshot(), before)

        real_atomic = kit.atomic

        def edit_while_writing(path, *args, **kwargs):
            if path == self.root / self.roles[0] and (self.root / self.roles[1]).read_bytes() == before[self.roles[1]]:
                (self.root / self.roles[1]).write_bytes(b'Concurrent editor\r\n')
            return real_atomic(path, *args, **kwargs)

        with patch.object(kit, 'atomic', side_effect=edit_while_writing), self.assertRaisesRegex(kit.KitError, 'Concurrent'):
            kit.decision_record(self.root, p, 'Q-8', outcome='Keep order', reviewer='fixture', evidence=['app.py'])
        expected = {**before, self.roles[1]: b'Concurrent editor\r\n'}
        self.assertEqual(self.snapshot(), expected)
        (self.root / self.roles[1]).write_bytes(before[self.roles[1]])
        kit.decision_record(self.root, p, 'Q-8', outcome='Keep order', reviewer='fixture', evidence=['app.py'])
        self.assertEqual(kit.read_json(self.root / self.roles[0])['questions'][0]['status'], 'resolved')
