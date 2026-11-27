"""Installed decision writes and an exact-byte migration exercise."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import re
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

    def ark(self, *args, exit_code=0, root=None):
        result = subprocess.run((sys.executable, '-I', '-S', 'hack/ai/ark.py', *args), cwd=root or self.root,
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

    def test_protected_baseline_installs_without_opt_in_to_decision_writes(self):
        source = 'docs/decisions/evidence/questions.json'
        for explicit in (False, True):
            with self.subTest(explicit=explicit), TemporaryDirectory() as folder:
                original = self.root
                self.root = Path(folder)
                try:
                    self.write('app.py', 'VALUE = 2\n')
                    baseline = self.write('docs/decisions/evidence/note.md', 'Existing facts')
                    adr_text = ('# ADR-0001 Native decision\n\nStatus: Accepted\n\n## Context\nProject facts.\n\n'
                                '## Decision\nKeep review.\n\n## Alternatives\nInline.\n\n## Consequences\nRetain evidence.\n')
                    adr = self.write('architecture/adr/0001.md', adr_text)
                    mappings = ['--path', 'baseline=docs/decisions/evidence', '--path', 'adr=architecture/adr']
                    if explicit:
                        mappings += ['--path', 'questions=' + source]
                    self.install(*mappings)
                    self.assertEqual(baseline.read_bytes(), b'Existing facts')
                    self.assertEqual(adr.read_bytes(), adr_text.encode())
                    self.assertFalse((self.root / source).exists())
                    self.assertNotIn('decision_writer', kit.read_json(self.root / kit.MANIFEST))
                    self.assertEqual(self.ark('decision', 'list', exit_code=2)['path'], source)
                    self.assertIn('protected project asset', self.ark(*self.add, exit_code=1)['error'])
                finally:
                    self.root = original

    def test_cold_versioned_eol_uses_exact_checkout_bytes_and_rejects_an_edit(self):
        self.git_start()
        self.write('app.py', 'VALUE = 2\n')
        self.write('.gitattributes', '* text eol=crlf\n')
        self.run_git('add', '.')
        self.run_git('commit', '-qm', 'Version the checkout attributes')
        self.install()
        self.ark(*self.add)
        self.run_git('add', '.')
        self.run_git('commit', '-qm', 'Record decision')
        with TemporaryDirectory() as folder:
            cold = Path(folder) / 'cold'
            self.run_git('clone', '--quiet', '--no-local', str(self.root), str(cold))
            self.assertFalse((cold / '.ai/runtime').exists())
            self.assertEqual(subprocess.check_output(['git', '-C', str(cold), 'status', '--porcelain']), b'')
            summary = cold / self.roles[1]
            crlf = summary.read_bytes()
            self.assertIn(b'\r\n', crlf)
            plan = self.ark('decision', 'migrate', root=cold)
            self.assertFalse(plan['changed'])
            manifest = (cold / kit.MANIFEST).read_bytes()
            attrs = cold / '.gitattributes'
            original_attrs = attrs.read_bytes()
            attrs.write_bytes(original_attrs + b'# uncommitted policy\n')
            self.ark(*self.resolve, root=cold, exit_code=1)
            self.assertEqual(summary.read_bytes(), crlf)
            attrs.write_bytes(original_attrs)
            summary.write_bytes(crlf + b'Staged human edit\r\n')
            subprocess.run(['git', '-C', str(cold), 'add', self.roles[1]], check=True)
            summary.write_bytes(crlf)
            self.ark(*self.resolve, root=cold, exit_code=1)
            self.assertEqual(summary.read_bytes(), crlf)
            subprocess.run(['git', '-C', str(cold), 'reset', '--quiet', 'HEAD', '--', self.roles[1]], check=True)
            legacy = json.loads(manifest)
            legacy.pop('decision_writer')
            (cold / kit.MANIFEST).write_text(kit.dump(legacy), encoding='utf-8')
            adoption = self.ark('decision', 'migrate', root=cold)
            self.assertTrue(self.ark('decision', 'migrate', '--confirm', adoption['confirmation'], root=cold)['changed'])
            self.assertEqual(summary.read_bytes(), crlf)
            (cold / kit.MANIFEST).write_bytes(manifest)
            edited = crlf + b'Human edit\r\n'
            summary.write_bytes(edited)
            self.ark(*self.resolve, root=cold, exit_code=1)
            self.assertEqual(summary.read_bytes(), edited)
            summary.write_bytes(crlf)
            self.ark(*self.resolve, root=cold)
            self.assertEqual(self.ark('decision', 'list', root=cold)['questions'][0]['status'], 'resolved')

    def test_actual_displacement_and_rollback_never_discard_editor_bytes(self):
        self.write('app.py', 'VALUE = 2\n')
        p = self.initialize()
        kit.decision_record(self.root, p, 'Q-8', 'fact', 'Which order?', ['app.py'])
        before = self.snapshot()
        summary = self.root / self.roles[1]
        manifest = self.root / kit.MANIFEST
        manual = b'Editor saved at the publication boundary\r\n'
        real_replace = os.replace
        real_link = os.link

        for during_rollback in (False, True):
            with self.subTest(during_rollback=during_rollback):
                trace = []

                def edit_before_move(source, target):
                    if (summary in (Path(source), Path(target)) and 'edit' not in trace
                            and ('failed' in trace) == during_rollback):
                        summary.write_bytes(manual)
                        trace.append('edit')
                    if Path(target) == manifest and during_rollback and 'failed' not in trace:
                        trace.append('failed')
                        raise OSError('Injected manifest failure')
                    return real_replace(source, target)

                def fail_new_manifest(source, target, **kwargs):
                    if Path(target) == manifest and during_rollback and 'failed' not in trace:
                        trace.append('failed')
                        raise OSError('Injected manifest failure')
                    return real_link(source, target, **kwargs)

                with patch.object(kit.os, 'replace', side_effect=edit_before_move), \
                        patch.object(kit.os, 'link', side_effect=fail_new_manifest):
                    with self.assertRaisesRegex(kit.KitError, 'Concurrent|recovery'):
                        kit.decision_record(self.root, p, 'Q-8', outcome='Keep order', reviewer='fixture', evidence=['app.py'])
                self.assertEqual(trace, ['failed', 'edit'] if during_rollback else ['edit'])
                self.assertEqual(self.snapshot(), {**before, self.roles[1]: manual})
                recovery = list(summary.parent.glob('.ark-recovery-*/previous'))
                if during_rollback:
                    self.assertEqual([path.read_bytes() for path in recovery], [before[self.roles[1]]])
                else:
                    self.assertFalse(recovery)
                    reviewed, = summary.parent.glob('.ark-recovery-*/reviewed')
                    self.assertEqual(reviewed.read_bytes(), before[self.roles[1]])
                summary.write_bytes(before[self.roles[1]])
        kit.decision_record(self.root, p, 'Q-8', outcome='Keep order', reviewer='fixture', evidence=['app.py'])

    def test_new_editor_file_at_vacant_destination_keeps_both_versions(self):
        self.write('app.py', 'VALUE = 2\n')
        p = self.initialize()
        kit.decision_record(self.root, p, 'Q-8', 'fact', 'Which order?', ['app.py'])
        before = self.snapshot()
        summary = self.root / self.roles[1]
        manual = b'Editor recreated the vacant path\r\n'
        real_link = os.link

        def editor_creates(path, target, **kwargs):
            if Path(target) == summary and Path(path).name == 'candidate':
                self.assertFalse(summary.exists())
                summary.write_bytes(manual)
            return real_link(path, target, **kwargs)

        with patch.object(kit.os, 'link', side_effect=editor_creates):
            with self.assertRaisesRegex(kit.KitError, 'recover the displaced version'):
                kit.decision_record(self.root, p, 'Q-8', outcome='Keep order', reviewer='fixture', evidence=['app.py'])
        self.assertEqual(self.snapshot(), {**before, self.roles[1]: manual})
        recovery, = summary.parent.glob('.ark-recovery-*/previous')
        self.assertEqual(recovery.read_bytes(), before[self.roles[1]])

    def test_guarded_install_rollback_preserves_edits_to_other_install_assets(self):
        note = self.write('AGENTS.md', 'Original project instructions')
        real_link = os.link

        def failure_with_edit(source, target, **kwargs):
            if Path(target) == self.root / kit.MANIFEST:
                self.assertEqual(note.read_bytes(), b'Installed instructions')
                note.write_bytes(b'User saved new instructions\r\n')
                raise OSError('Injected manifest write failure')
            return real_link(source, target, **kwargs)

        writes = {'AGENTS.md': b'Installed instructions', kit.MANIFEST: b'New manifest'}
        with patch.object(kit.os, 'link', side_effect=failure_with_edit):
            with self.assertRaisesRegex(kit.KitError, 'recovery paths') as raised:
                kit.transact(self.root, writes, expected={kit.MANIFEST: None})
        self.assertEqual(note.read_bytes(), b'User saved new instructions\r\n')
        self.assertFalse((self.root / kit.MANIFEST).exists())
        reviewed, = self.root.glob('.ark-recovery-*/reviewed')
        self.assertIn(str(reviewed), str(raised.exception))
        self.assertEqual(reviewed.read_bytes(), b'Original project instructions')

    def test_open_editors_leave_hint_only_recovery_after_failed_publication(self):
        for scenario in ('final-verification', 'manifest-io', 'all-roles', 'competing-live-and-parked-edits'):
            with self.subTest(scenario=scenario), TemporaryDirectory() as folder:
                root = Path(folder)
                (root / 'app.py').write_bytes(b'VALUE = 2\n')
                kit.init_repo(root, agents=['codex'])
                p = kit.policy_at(root)
                kit.decision_record(root, p, 'Q-8', 'fact', 'Which order?', ['app.py'])
                kit.decision_record(root, p, 'Q-8', outcome='Keep order', reviewer='original board', evidence=['app.py'])
                files = [root / name for name in (*self.roles, kit.MANIFEST)]
                before = {path: path.read_bytes() for path in files}
                source, *_, manifest = files
                receipt = json.loads(before[manifest])['decision_writer']['files']
                edited = files[:3] if scenario == 'all-roles' else [source]
                manual = {path: before[path] + b'\r\n' for path in edited}
                manual[source] = before[source].replace(b'original board', b'editor board')
                real_link = os.link
                fired = False
                displaced_manual = b'Editor save to the newly published inode\r\n'
                live_manual = before[source].replace(b'original board', b'second editor')

                with ExitStack() as stack:
                    descriptors = {path: stack.enter_context(path.open('r+b')) for path in edited}

                    def edit_at_manifest(source_path, target, **kwargs):
                        nonlocal fired
                        if Path(target) == manifest and not fired:
                            fired = True
                            for path, editor in descriptors.items():
                                editor.seek(0)
                                editor.write(manual[path])
                                editor.truncate()
                                editor.flush()
                            if scenario == 'competing-live-and-parked-edits':
                                source.write_bytes(displaced_manual)
                                alternate = root / 'editor-save.json'
                                alternate.write_bytes(live_manual)
                                alternate.replace(source)
                            if scenario == 'manifest-io':
                                raise OSError('Injected manifest I/O failure')
                        return real_link(source_path, target, **kwargs)

                    stack.enter_context(patch.object(kit.os, 'link', side_effect=edit_at_manifest))
                    with self.assertRaises(kit.KitError) as raised:
                        kit.decision_record(root, p, 'Q-8', outcome='Keep order again', reviewer='next board', evidence=['app.py'])
                self.assertTrue(fired)
                diagnostic = str(raised.exception)
                if scenario == 'manifest-io':
                    self.assertIn('Injected manifest I/O failure', diagnostic)
                if scenario == 'competing-live-and-parked-edits':
                    retained = {path.read_bytes(): path for path in source.parent.glob('.ark-recovery-*/*')}
                    for data in (manual[source], displaced_manual):
                        self.assertIn(str(retained[data]), diagnostic)
                    manual[source] = live_manual
                self.assertEqual({path: path.read_bytes() for path in files}, {**before, **manual})
                self.assertTrue(all(path.stat().st_nlink == 1 for path in files))

                # Restore using only the command's hint and the project's still-current receipt.
                copies = re.findall(r'Reviewed copy for (.+?) is at (.+?) \(SHA-256 ([0-9a-f]{64})\)', diagnostic)
                self.assertEqual({Path(asset) for asset, _, _ in copies}, set(edited))
                hashes = {entry['path']: entry['sha256'] for entry in receipt.values()}
                for asset, copy, sha in copies:
                    asset, copy = Path(asset), Path(copy)
                    self.assertTrue(copy.is_relative_to(root))
                    self.assertTrue(copy.is_file())
                    self.assertNotEqual(copy.stat().st_ino, asset.stat().st_ino)
                    data = copy.read_bytes()
                    self.assertEqual(kit.digest(data), hashes[asset.relative_to(root).as_posix()])
                    self.assertEqual(kit.digest(data), sha)
                    shutil.copyfile(asset, asset.with_name(asset.name + '.manual'))
                    asset.write_bytes(data)
                kit.decision_record(root, p, 'Q-8', outcome='Keep order again', reviewer='next board', evidence=['app.py'])
                self.assertEqual(kit.read_json(source)['questions'][0]['history'][-1]['reviewer'], 'original board')

    def test_write_failure_and_concurrent_edit_can_recover(self):
        self.write('app.py', 'VALUE = 2\n')
        p = self.initialize()
        initial = self.snapshot()
        real_link = os.link

        def fail_first_view(source, target, **kwargs):
            if Path(target) == self.root / self.roles[2]:
                raise OSError('Injected first publication error')
            return real_link(source, target, **kwargs)

        with patch.object(kit.os, 'link', side_effect=fail_first_view), self.assertRaisesRegex(OSError, 'Injected'):
            kit.decision_record(self.root, p, 'Q-8', 'fact', 'Which order?', ['app.py'])
        self.assertEqual(self.snapshot(), initial)
        with kit.lock(self.root):
            self.assertIn('Another operation owns', self.ark(*self.add, exit_code=1)['error'])
        self.assertEqual(self.snapshot(), initial)
        kit.decision_record(self.root, p, 'Q-8', 'fact', 'Which order?', ['app.py'])
        before = self.snapshot()
        real_replace = os.replace

        def fail_manifest(source, target, **kwargs):
            if Path(target) == self.root / kit.MANIFEST and Path(source).name == 'candidate':
                raise OSError('Injected manifest replacement error')
            return real_link(source, target, **kwargs)

        with patch.object(kit.os, 'link', side_effect=fail_manifest), self.assertRaisesRegex(OSError, 'Injected'):
            kit.decision_record(self.root, p, 'Q-8', outcome='Keep order', reviewer='fixture', evidence=['app.py'])
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(list(self.root.rglob('.ark-recovery-*')))

        def edit_while_writing(source, target):
            if Path(source) == self.root / self.roles[0] and (self.root / self.roles[1]).read_bytes() == before[self.roles[1]]:
                (self.root / self.roles[1]).write_bytes(b'Concurrent editor\r\n')
            return real_replace(source, target)

        with patch.object(kit.os, 'replace', side_effect=edit_while_writing), self.assertRaisesRegex(kit.KitError, 'Concurrent'):
            kit.decision_record(self.root, p, 'Q-8', outcome='Keep order', reviewer='fixture', evidence=['app.py'])
        expected = {**before, self.roles[1]: b'Concurrent editor\r\n'}
        self.assertEqual(self.snapshot(), expected)
        (self.root / self.roles[1]).write_bytes(before[self.roles[1]])
        kit.decision_record(self.root, p, 'Q-8', outcome='Keep order', reviewer='fixture', evidence=['app.py'])
        self.assertEqual(kit.read_json(self.root / self.roles[0])['questions'][0]['status'], 'resolved')
