"""Path-triggered checks through the installed consumer entry point."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_native_distribution import ROOT


class DocumentCheckTests(unittest.TestCase):
    paths = ('manual/events.md', 'manual/subscribers.md')
    validator = '''from pathlib import Path
import os
import sys
Path(os.environ['MARKER']).open('a').write(os.environ['ARK_RUN_ID'] + '\\n')
a = Path('manual/events.md')
b = Path('manual/subscribers.md')
print(f'checking {a} against {b}')
raise SystemExit(0 if a.is_file() and b.is_file() and a.read_bytes() == b.read_bytes() else 1)
'''

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='ark-document-check-')
        self.addCleanup(temporary.cleanup)
        self.workspace = Path(temporary.name)
        self.repo = self.workspace / 'consumer'
        self.repo.mkdir()
        self.marker = self.workspace / 'executions'
        self.git('init', '-q')
        self.git('config', 'user.name', 'Document fixture')
        self.git('config', 'user.email', 'document@example.invalid')
        self.write('service.py', 'VALUE = 1\n')
        self.write('README.md', '# Unrelated\n')
        for path in self.paths:
            self.write(path, 'accepted\n')
        self.write('native/verify_docs.py', self.validator)
        self.write('tests/service.py', 'print("service executed")\n')
        self.commit('Project with a native documentation validator')
        installer = self.workspace / 'initialize-repo'
        shutil.copytree(ROOT / 'skills/initialize-repo', installer)
        setup = self.run_command(sys.executable, '-I', '-S', installer / 'scripts/initialize.py', self.repo,
                                 '--mode', 'existing', '--no-hooks', '--ci', 'none')
        self.assertEqual(json.loads(setup.stdout)['entry'], 'installed-skill')
        self.register()
        self.base = self.commit('Confirm two existing project commands and explicit paths')

    def run_command(self, *argv, codes=(0,)):
        run = subprocess.run(argv, cwd=self.repo, capture_output=True, text=True, timeout=60,
                             env={**os.environ, 'MARKER': str(self.marker), 'OPENSPEC_TELEMETRY': '0', 'DO_NOT_TRACK': '1'})
        self.assertIn(run.returncode, codes, f'{argv}\n{run.stdout}\n{run.stderr}')
        return run

    def git(self, *args):
        return self.run_command('git', *args).stdout.strip()

    def commit(self, message):
        self.git('add', '-A')
        self.git('commit', '-qm', message)
        return self.git('rev-parse', 'HEAD')

    def write(self, name, body):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding='utf-8')

    def register(self, paths=paths, **command):
        policy = json.loads((self.repo / '.ai/policy.json').read_bytes())
        policy['checks'] = [{'name': 'verify-docs', 'argv': ['{python}', 'native/verify_docs.py'], **command},
                            {'name': 'verify-service', 'argv': ['{python}', 'tests/service.py']}]
        if paths is not None:
            policy['checks'][0]['also_on_paths'] = list(paths)
        self.write('.ai/policy.json', json.dumps(policy))

    def ark(self, *args, codes=(0,)):
        run = self.run_command(sys.executable, '-I', '-S', 'hack/ai/ark.py', *args, codes=codes)
        return json.loads(run.stdout)

    def check(self, state='PASS', *, base=None):
        result = self.ark('check', '--base', base or self.base, codes=({'PASS': 0, 'FAIL': 1, 'PENDING': 2}[state],))
        self.assertEqual(result['status'], state)
        return result

    def executions(self):
        return self.marker.read_text().splitlines() if self.marker.is_file() else []

    def change(self, name, *paths, kind='docs'):
        self.write(f'openspec/changes/{name}/proposal.md', '# Handbook change\n\n## Why\nAlign the handbook.\n\n'
                   f'## What Changes\nUpdate the handbook.\n\nKind: {kind}\nScope: '
                   + ' and '.join(f'`{path}`' for path in paths) + '\nPreserves: Existing contracts\n')
        self.write(f'openspec/changes/{name}/tasks.md', '## 1. Work\n- [x] 1.1 Update the handbook.\n')

    def document_row(self, result, status):
        row, = result['document_checks']
        self.assertEqual((row['name'], row['status']), ('verify-docs', status))
        if row.get('exit_code') is not None:
            log = (self.repo / row['log']).read_bytes()
            self.assertIn(b'checking manual/events.md', log)
            self.assertEqual(row['log_sha256'], hashlib.sha256(log).hexdigest())
            self.assertIn(row['run_id'], self.executions())
        return row

    def test_installed_docs_failure_fresh_repair_and_unrelated_fast_path(self):
        self.write('README.md', '# Unrelated change\n')
        self.assertEqual(self.check()['executed_check_count'], 0)
        self.assertEqual(self.executions(), [])
        self.change('handbook', *self.paths)
        self.write(self.paths[1], 'changed\n')
        failed = self.check('FAIL')
        row = self.document_row(failed, 'FAIL')
        self.assertEqual(row['matched_paths'], [self.paths[1]])
        self.assertEqual(row['exit_code'], 1)
        self.assertEqual(self.executions(), [row['run_id']])
        self.assertEqual(failed['executed_check_count'], 0)
        self.assertFalse(failed['business_checks_executed'])
        self.assertEqual(json.loads((self.repo / '.ai/runtime/last-check.json').read_bytes())['document_checks'],
                         failed['document_checks'])
        self.write(self.paths[0], 'changed\n')
        repaired = self.document_row(self.check(), 'PASS')
        self.assertEqual(repaired['matched_paths'], list(self.paths))
        self.assertEqual(self.executions(), [row['run_id'], repaired['run_id']])
        self.assertNotEqual(row['run_id'], repaired['run_id'])

    def test_unadopted_policy_keeps_old_fast_path(self):
        self.register(None)
        self.base = self.commit('Use the original policy schema')
        self.write(self.paths[1], 'changed\n')
        result = self.check()
        self.assertNotIn('document_checks', result)
        self.assertEqual(result['executed_check_count'], 0)
        self.assertEqual(self.executions(), [])

    def test_removed_and_widened_bindings_cannot_authorize_execution(self):
        self.write(self.paths[1], 'changed\n')
        self.register(None)
        row = self.document_row(self.check('PENDING'), 'PENDING')
        self.assertEqual(row['matched_paths'], [self.paths[1]])
        self.register((*self.paths, 'README.md'))
        self.write('README.md', '# changed\n')
        row = self.document_row(self.check('PENDING'), 'PENDING')
        self.assertIn('README.md', row['matched_paths'])
        self.assertEqual(self.executions(), [])

    def test_deletion_and_rename_report_exact_paths(self):
        self.git('mv', self.paths[1], 'manual/moved.md')
        row = self.document_row(self.check('FAIL'), 'FAIL')
        self.assertEqual(row['matched_paths'], [self.paths[1]])
        self.assertEqual(row['renames'], [[self.paths[1], 'manual/moved.md']])
        self.git('reset', '--hard', self.base)
        (self.repo / self.paths[0]).unlink()
        row = self.document_row(self.check('FAIL'), 'FAIL')
        self.assertEqual(row['matched_paths'], [self.paths[0]])
        self.assertEqual(len(self.executions()), 2)

    def test_committed_and_untracked_endpoints_are_combined(self):
        source = 'manual/legacy.md'
        self.write(source, (self.repo / self.paths[0]).read_text())
        self.register((*self.paths, source))
        self.base = self.commit('Confirm the legacy file')
        self.git('rm', source)
        self.commit('Remove the old filename')
        self.write('manual/moved.md', 'accepted\n')
        row = self.document_row(self.check(), 'PASS')
        self.assertEqual(row['renames'], [[source, 'manual/moved.md']])
        self.assertEqual(row['matched_paths'], [source])
        self.assertIsNone(row['inputs']['files'][source])

    def test_new_command_or_enrollment_cannot_execute_in_candidate(self):
        self.register(None)
        unenrolled = self.commit('Keep the existing command without adoption')
        self.write(self.paths[1], 'changed\n')
        self.register()
        self.document_row(self.check('PENDING', base=unenrolled), 'PENDING')
        self.register(argv=['{python}', '-c', 'print("unreviewed command")'])
        self.document_row(self.check('PENDING', base=self.base), 'PENDING')
        self.assertEqual(self.executions(), [])

    def test_invalid_paths_and_command_types_are_rejected(self):
        for paths, options in ((['../outside'], {}), (['/etc/example'], {}), (['manual/*.md'], {}),
                               (['manual/./events.md'], {}), (['manual'], {}), (['.ai/runtime/result.json'], {}),
                               (['node_modules/file.md'], {}), ([self.paths[0]] * 2, {}),
                               (self.paths, {'type': 'manual'}), (self.paths, {'phases': ['ready']})):
            with self.subTest(paths=paths, options=options):
                self.register(paths, **options)
                result = self.run_command(sys.executable, '-I', '-S', 'hack/ai/ark.py', 'check', codes=(1,))
                self.assertIn('also_on_paths', json.loads(result.stdout)['error'])
        self.assertEqual(self.executions(), [])

    def test_missing_comparison_and_tool_remain_pending(self):
        no_base = self.check('PENDING', base='nonexistent-base')
        self.assertEqual(no_base['document_check_findings'][0]['code'], 'document-check-comparison')
        self.register(argv=['no-such-doc-validator-for-this-fixture'])
        self.base = self.commit('Review unavailable native command')
        self.write(self.paths[1], 'changed\n')
        row = self.document_row(self.check('PENDING'), 'NOT_RUN')
        self.assertNotIn('exit_code', row)
        self.assertEqual(self.executions(), [])

    def test_checkout_without_git_does_not_infer_a_diff(self):
        (self.repo / '.git').rename(self.workspace / 'git-backup')
        self.write(self.paths[1], 'changed\n')
        report = self.ark('check', codes=(1,))
        self.assertEqual(report['document_checks'], [])
        self.assertEqual(report['document_check_findings'][0]['code'], 'document-check-comparison')
        self.assertIn('untracked-behavior-change', {row.get('code') for row in report['changes']})
        self.assertEqual(self.executions(), [])

    def test_input_mutation_during_success_invalidates_the_execution(self):
        command, _ = self.validator.rsplit('raise SystemExit', 1)
        self.write('native/verify_docs.py', command + "b.write_text('changed in flight')\nraise SystemExit(0)\n")
        self.base = self.commit('Confirm a validator that writes a bound file')
        self.write(self.paths[1], 'modified before invocation\n')
        row = self.document_row(self.check('PENDING'), 'PENDING')
        self.assertEqual(row['exit_code'], 0)
        self.assertEqual(row['command_status'], 'PASS')
        self.assertIn('changed during', row['binding_reason'])
        self.assertIn('native/verify_docs.py', row['inputs']['files'])

    def test_registration_removed_during_execution_has_no_fresh_pass(self):
        command, _ = self.validator.rsplit('raise SystemExit', 1)
        self.write('native/verify_docs.py', command + "import json\np = Path('.ai/policy.json')\n"
                   "policy = json.loads(p.read_text())\npolicy['checks'][0].pop('also_on_paths')\n"
                   "p.write_text(json.dumps(policy))\nraise SystemExit(0)\n")
        self.base = self.commit('Register a command that changes its own policy binding')
        self.write(self.paths[1], 'modified before invocation\n')
        row = self.document_row(self.check('PENDING'), 'PENDING')
        self.assertEqual(row['exit_code'], 0)
        self.assertIn('changed during', row['binding_reason'])
        self.document_row(self.check('PENDING'), 'PENDING')
        self.assertEqual(self.executions(), [row['run_id']])

    def test_mixed_delivery_reuses_one_bound_run_without_masking_other_failure(self):
        self.write('tests/service.py', "from pathlib import Path\nimport json\nimport os\n"
                   "Path(os.environ['MARKER']).open('a').write('service:' + os.environ['ARK_RUN_ID'] + '\\n')\n"
                   "passed = 'VALUE = 2' in Path('feature.py').read_text()\n"
                   "row = {'id': 'subscriber', 'status': 'PASS' if passed else 'FAIL'}\n"
                   "Path(os.environ['ARK_CASE_REPORT']).write_text(json.dumps({'schema_version': 1,\n"
                   "    'run_id': os.environ['ARK_RUN_ID'], 'cases': [row]}))\n"
                   "raise SystemExit(0 if passed else 1)\n")
        policy = json.loads((self.repo / '.ai/policy.json').read_bytes())
        policy['checks'][1]['case_report'] = {'format': 'ark-json', 'required_cases': ['subscriber']}
        self.write('.ai/policy.json', json.dumps(policy))
        self.base = self.commit('Confirm the separate project check')
        self.change('mixed', 'feature.py', *self.paths, kind='maintenance')
        self.write('openspec/changes/mixed/behavior-plan.json', json.dumps({
            'consumers': {'subscriber': ['DELIVERY']},
            'cases': [{'id': 'DELIVERY', 'effect': 'target', 'source': 'proposal',
                       'expected': 'The subscriber observes value 2', 'checks': ['verify-service'],
                       'observations': {'verify-service': ['subscriber']}}]}))
        for path in self.paths:
            self.write(path, 'changed\n')
        self.write('feature.py', 'VALUE = 3\n')
        result = self.check('FAIL')
        row = self.document_row(result, 'PASS')
        delivery, = [change for change in result['changes'] if change.get('phase') == 'delivery']
        self.assertEqual(delivery['checks'][1]['status'], 'FAIL')
        self.assertEqual(delivery['checks'][1]['case_execution']['cases'], [{'id': 'subscriber', 'status': 'FAIL'}])
        self.assertEqual(self.executions(), [row['run_id'], 'service:' + row['run_id']])
        self.assertEqual(row['run_id'], delivery['run_id'])
        self.assertTrue(result['business_checks_executed'])
        self.write('feature.py', 'VALUE = 2\n')
        ledger_path = self.repo / '.ai/established.json'
        before = ledger_path.read_bytes()
        before_diff = self.git('status', '--short')
        repaired = self.document_row(self.check(), 'PASS')
        self.assertNotEqual(row['run_id'], repaired['run_id'])
        self.assertEqual(self.executions()[-2:], [repaired['run_id'], 'service:' + repaired['run_id']])
        self.assertEqual(ledger_path.read_bytes(), before)
        self.assertEqual(self.git('status', '--short'), before_diff)
        self.write('README.md', '# Unrelated reviewed note\n')
        self.ark('note', '--scope', 'README.md', '--kind', 'docs', '--reason', 'copy edit', '--reviewer', 'fixture')
        combined = self.check()
        current = self.document_row(combined, 'PASS')
        light = next(check for check in combined['lightweight_checks'] if check['name'] == 'verify-docs')
        self.assertEqual(light['reused_run_id'], current['run_id'])
        self.assertEqual(self.executions().count(current['run_id']), 1)
        self.write('unowned.py', 'VALUE = 1\n')
        unowned = self.check('FAIL')
        self.assertIn('untracked-behavior-change', {row.get('code') for row in unowned['changes']})
        self.change('overlap', 'feature.py', kind='maintenance')
        count = len(self.executions())
        ambiguous = self.check('PENDING')
        self.assertEqual(ambiguous['code'], 'ambiguous-change')
        self.assertEqual(len(self.executions()), count)

    def test_two_native_archives_with_a_clean_second_worktree(self):
        native = os.environ.get('ARK_I2_NATIVE_OPENSPEC')
        if not native:
            self.skipTest('This check requires the explicitly configured native OpenSpec CLI')
        self.assertEqual(self.run_command(native, '--version').stdout.strip(), '2.0.0')
        first_run = None
        for number in (1, 2):
            change = f'handbook-{number}'
            self.change(change, *self.paths)
            self.write(self.paths[1], f'subscriber-{number}\n')
            broken = self.document_row(self.check('FAIL'), 'FAIL')
            self.write(self.paths[0], f'subscriber-{number}\n')
            fixed = self.document_row(self.check(), 'PASS')
            self.assertNotEqual(broken['run_id'], fixed['run_id'])
            self.assertNotEqual(first_run, fixed['run_id'])
            if number == 2:
                self.assertEqual({p.relative_to(self.repo).as_posix(): p.read_bytes()
                                  for p in (self.repo / 'openspec/changes/archive').rglob('*') if p.is_file()}, published)
            self.run_command(native, 'archive', change, '--yes', '--skip-specs', '--json')
            self.base = self.commit(f'Archive repaired handbook {number} with its native tool')
            if number == 1:
                worktree = self.workspace / 'clean-consumer'
                self.git('worktree', 'add', '--detach', worktree, self.base)
                self.repo = worktree
                self.assertFalse((self.repo / '.ai/runtime').exists())
                published = {p.relative_to(self.repo).as_posix(): p.read_bytes()
                             for p in (self.repo / 'openspec/changes/archive').rglob('*') if p.is_file()}
                self.assertTrue(published)
                first_run = fixed['run_id']

    def test_index_and_worktree_are_distinct_candidate_views(self):
        path = self.paths[1]
        for action in ('edit', 'delete', 'rename'):
            with self.subTest(action=action):
                if action == 'edit':
                    self.write(path, 'staged breakage\n')
                    self.git('add', path)
                elif action == 'delete':
                    self.git('rm', path)
                else:
                    self.git('mv', path, 'manual/renamed.md')
                self.write(path, 'accepted\n')
                row = self.document_row(self.check('PENDING'), 'PENDING')
                self.assertIn(path, row['index_divergent_paths'])
                self.assertIn(path, row['matched_paths'])
                if action == 'rename':
                    self.assertIn([path, 'manual/renamed.md'], row['renames'])
                self.assertEqual(self.executions(), [])
                self.git('reset', '--hard', self.base)
        self.write('README.md', '# Independent staged change\n')
        self.git('add', 'README.md')
        self.write('README.md', '# Independent worktree change\n')
        for path in self.paths:
            self.write(path, 'matching current candidate\n')
        self.document_row(self.check(), 'PASS')
        checker = 'native/verify_docs.py'
        self.write(checker, 'raise SystemExit(1)\n')
        self.git('add', checker)
        self.write(checker, self.validator)
        row = self.document_row(self.check('PENDING'), 'PENDING')
        self.assertEqual(row['index_divergent_paths'], [*self.paths, checker])
        self.assertEqual(len(self.executions()), 1)

    def test_running_command_cannot_create_an_unchecked_new_match(self):
        other = 'manual/retention.md'
        self.write(other, 'accepted\n')
        self.write('native/verify_docs.py', self.validator.partition('raise SystemExit')[0]
                   + "Path('manual/retention.md').write_text('invalid')\n")
        self.write('native/check_retention.py', "from pathlib import Path\n"
                   "raise SystemExit(Path('manual/retention.md').read_text() == 'invalid')\n")
        path = self.repo / '.ai/policy.json'
        policy = json.loads(path.read_bytes())
        policy['checks'].append({'name': 'verify-retention', 'argv': ['{python}', 'native/check_retention.py'],
                                 'also_on_paths': [other]})
        self.write('.ai/policy.json', json.dumps(policy))
        self.base = self.commit('Authorize independent document registrations')
        self.write(self.paths[0], 'changed\n')
        first = self.check('PENDING')
        rows = {row['name']: row for row in first['document_checks']}
        self.assertEqual(rows['verify-docs']['exit_code'], 0)
        self.assertEqual(rows['verify-retention']['status'], 'PENDING')
        self.assertEqual(rows['verify-retention']['matched_paths'], [other])
        self.assertNotIn('log', rows['verify-retention'])
        self.assertFalse(first['business_checks_executed'])
        second = self.check('FAIL')
        self.assertEqual({r['name']: r['status'] for r in second['document_checks']}['verify-retention'], 'FAIL')

        self.git('reset', '--hard', self.base)
        self.write('native/verify_docs.py', self.validator)
        self.write('tests/service.py', "from pathlib import Path\n"
                   "Path('manual/retention.md').write_text('invalid')\n")
        policy['checks'][1], policy['checks'][2] = policy['checks'][2], policy['checks'][1]
        policy['exclude'].append(other)
        self.write('.ai/policy.json', json.dumps(policy))
        self.base = self.commit('Validator runs before the business command that changes its input')
        self.change('late-match', 'feature.py', kind='maintenance')
        self.write('feature.py', 'VALUE = 2\n')
        ledger = (self.repo / '.ai/established.json').read_bytes()
        result = self.check('PENDING')
        delivery, = result['changes']
        self.assertEqual(delivery['status'], 'PENDING')
        self.assertIn('document-check-selection', {f['code'] for f in delivery['findings']})
        self.assertEqual((self.repo / '.ai/established.json').read_bytes(), ledger)
        self.assertFalse((self.repo / 'openspec/changes/late-match/verification.json').exists())

    def test_no_git_business_failure_and_success_still_execute(self):
        from test_portable_workflows import PortableWorkflowTests

        fixture = PortableWorkflowTests('test_local_directory_without_git_still_executes_business_checks')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        policy, _, _ = fixture.native()
        original_repo = self.repo
        self.repo = fixture.root
        self.addCleanup(setattr, self, 'repo', original_repo)
        self.write('manual/topic.md', 'native documents\n')
        policy['checks'].append({'name': 'verify-docs', 'argv': ['{python}', '-c', 'print("docs consistency")'],
                                 'also_on_paths': ['manual/topic.md']})
        self.write('.ai/policy.json', json.dumps(policy))
        (self.repo / '.git').rename(self.workspace / 'detached-git')
        for number, exit_code, state, unit, args in ((4, 1, 'FAIL', 'FAIL', ('--base', 'unavailable')),
                                                     (3, 2, 'PENDING', 'PASS', ())):
            with self.subTest(number=number):
                self.write('app.py', f'def scale(value):\n    return value * {number}\n')
                result = self.ark('check', *args, codes=(exit_code,))
                self.assertEqual(result['status'], state)
                self.assertTrue(result['business_checks_executed'])
                self.assertGreaterEqual(result['executed_check_count'], 1)
                outcomes = [c['status'] for row in result['changes'] for c in row.get('checks', []) if c['name'] == 'unit']
                self.assertEqual(outcomes, [unit])
                self.assertEqual(result['document_check_findings'][0]['code'], 'document-check-comparison')

    def test_equivalent_encoded_prior_binding_cannot_be_silently_removed(self):
        raw = (self.repo / '.ai/policy.json').read_text()
        self.write('.ai/policy.json', raw.replace('also_on_paths', r'also_on_\u0070aths'))
        self.base = self.commit('Confirm the escaped but semantically identical JSON key')
        self.write(self.paths[1], 'invalid\n')
        first = self.document_row(self.check('FAIL'), 'FAIL')
        self.register(None)
        self.document_row(self.check('PENDING'), 'PENDING')
        self.assertEqual(self.executions(), [first['run_id']])
        ambiguous = (self.repo / '.ai/policy.json').read_text().replace(
            '"name": "verify-docs"', '"name": "verify-docs", "also_on_paths": ["manual/events.md"], '
            r'"also_on_\u0070aths": ["manual/subscribers.md"]')
        self.write('.ai/policy.json', ambiguous)
        self.base = self.commit('Fixture with ambiguous equivalent keys')
        self.register(None)
        self.write(self.paths[1], 'changed again\n')
        invalid = self.check('PENDING')
        self.assertIn('duplicate policy key', invalid['document_check_findings'][0]['message'])
        self.assertEqual(self.executions(), [first['run_id']])

    def test_required_case_evidence_remains_readable_and_bound(self):
        self.write('native/verify_docs.py', self.validator.partition('raise SystemExit')[0]
                   + "import json\nstatus = 'FAIL' if b.read_text() == 'failed' else 'PASS'\n"
                   "Path(os.environ['ARK_CASE_REPORT']).write_text(json.dumps({'schema_version': 1,\n"
                   "    'run_id': os.environ['ARK_RUN_ID'], 'cases': [{'id': 'agreement', 'status': status}]}))\n"
                   "raise SystemExit(status == 'FAIL')\n")
        self.write('native/finalizer.py', "import json, os\nfrom pathlib import Path\n"
                   "path = Path(os.environ['ARK_CASE_REPORT']).with_name('verify-docs.cases.json')\n"
                   "mode = Path('manual/mode.md').read_text()\n"
                   "if mode == 'remove': path.unlink()\n"
                   "if mode == 'replace':\n"
                   "    data = json.loads(path.read_bytes())\n    data['run_id'] = 'prior'\n"
                   "    path.write_text(json.dumps(data))\n")
        self.register(case_report={'format': 'ark-json', 'required_cases': ['agreement']})
        policy = json.loads((self.repo / '.ai/policy.json').read_bytes())
        policy['checks'].append({'name': 'verify-retention', 'argv': ['{python}', 'native/finalizer.py'],
                                 'also_on_paths': [self.paths[0]]})
        self.write('manual/mode.md', 'retain')
        self.write('.ai/policy.json', json.dumps(policy))
        self.base = self.commit('Confirm the original mandatory case-report protocol')
        self.write(self.paths[0], 'changed\n')
        for mode, value, state in (('retain', 'fine', 'PASS'), ('remove', 'fine', 'PENDING'),
                                   ('replace', 'fine', 'PENDING'), ('remove', 'failed', 'FAIL')):
            with self.subTest(mode=mode, value=value):
                self.write('manual/mode.md', mode)
                self.write(self.paths[1], value)
                report = self.check(state)
                row = next(row for row in report['document_checks'] if row['name'] == 'verify-docs')
                self.assertEqual(row['status'], state)
                self.assertEqual(row['exit_code'], int(value == 'failed'))
                self.assertEqual(row['log_sha256'], hashlib.sha256((self.repo / row['log']).read_bytes()).hexdigest())
                self.assertEqual(row['case_execution']['status'], 'PASS' if mode == 'retain' else 'PENDING')

    def test_staging_checks_the_complete_bound_checkout(self):
        a, b = self.paths
        support = 'native/validator-data.json'
        self.write(support, '{}\n')
        self.register(argv=['{python}', 'native/verify_docs.py', '--rules=' + support])
        self.base = self.commit('Register direct checker input')
        for path in self.paths:
            self.write(path, 'candidate\n')
        self.document_row(self.check(), 'PASS')
        self.git('add', a)
        row = self.document_row(self.check('PENDING'), 'PENDING')
        self.assertEqual(row['index_divergent_paths'], [b])
        self.assertEqual(len(self.executions()), 1)
        self.git('add', b)
        self.document_row(self.check(), 'PASS')
        self.write('native/verify_docs.py', self.validator + '\n# Unstaged checker implementation.\n')
        row = self.document_row(self.check('FAIL'), 'PENDING')
        self.assertEqual(row['index_divergent_paths'], ['native/verify_docs.py'])
        (self.repo / b).unlink()
        row = self.document_row(self.check('FAIL'), 'PENDING')
        self.assertEqual(row['index_divergent_paths'], [b, 'native/verify_docs.py'])
        self.assertEqual(len(self.executions()), 2)
        self.write(b, 'candidate\n')
        self.write('native/verify_docs.py', self.validator)
        (self.repo / a).chmod(0o755)
        row = self.document_row(self.check('PENDING'), 'PENDING')
        self.assertEqual(row['index_divergent_paths'], [a])
        (self.repo / a).chmod(0o644)
        (self.repo / support).unlink()
        row = self.document_row(self.check('FAIL'), 'PENDING')
        self.assertEqual(row['index_divergent_paths'], [support])

    def test_staged_checkout_uses_versioned_attributes_without_running_filters(self):
        self.write('.gitattributes', 'manual/*.md text eol=crlf\n')
        self.base = self.commit('Review repository checkout attributes')
        self.git('checkout-index', '-af')
        for path in self.paths:
            (self.repo / path).write_bytes(b'candidate\r\n')
        self.git('add', *self.paths)
        self.assertEqual(self.git('diff', '--name-only'), '')
        index = self.repo / '.git/index'
        before = index.read_bytes()
        self.document_row(self.check(), 'PASS')
        self.assertEqual(index.read_bytes(), before)

        self.write('.gitattributes', 'manual/*.md text eol=lf filter=unreviewed\n')
        self.git('config', 'filter.unreviewed.clean', f'touch {self.workspace / "filter-ran"}; cat')
        self.git('config', 'filter.unreviewed.smudge', f'touch {self.workspace / "filter-ran"}; cat')
        row = self.document_row(self.check('FAIL'), 'PENDING')
        self.assertIn('.gitattributes', row['index_divergent_paths'])
        self.assertFalse((self.workspace / 'filter-ran').exists())
        self.assertEqual(index.read_bytes(), before)
        self.git('-c', 'filter.unreviewed.clean=', 'add', '.gitattributes')
        self.assertFalse((self.workspace / 'filter-ran').exists())
        staged = index.read_bytes()
        row = self.document_row(self.check('FAIL'), 'PENDING')
        self.assertEqual(row['index_divergent_paths'], list(self.paths))
        self.assertFalse((self.workspace / 'filter-ran').exists())
        self.assertEqual(index.read_bytes(), staged)

    def test_staged_checkout_does_not_certify_machine_local_conversions(self):
        original = self.base
        fixed = '*.py text eol=lf\n*.json text eol=lf\n'
        cases = (
            ('autocrlf only', {'core.autocrlf': 'true'}, '', '', b'candidate\r\n', 'PENDING'),
            ('eol only', {'core.eol': 'crlf'}, 'manual/*.md text\n', '', b'candidate\r\n', 'PENDING'),
            ('versioned CRLF', {'core.autocrlf': 'true'}, 'manual/*.md text eol=crlf\n', '', b'candidate\r\n', 'PASS'),
            ('unrelated attrs', {}, 'manual/*.md text eol=lf\n', 'elsewhere/*.md text eol=crlf\n', b'candidate\n', 'PASS'),
            ('harmless local attrs', {}, '', 'manual/*.md text eol=lf\n', b'candidate\n', 'PASS'),
            ('local attrs alter bytes', {}, '', 'manual/*.md text eol=crlf\n', b'candidate\r\n', 'PENDING'),
            ('local setting, same actual bytes', {'core.autocrlf': 'true'}, '', '', b'candidate\n', 'PASS'),
        )
        attrs = self.repo / '.git/info/attributes'
        index = self.repo / '.git/index'
        for label, config, versioned, local, content, status in cases:
            with self.subTest(label=label):
                for name in ('core.autocrlf', 'core.eol'):
                    self.run_command('git', 'config', '--local', '--unset-all', name, codes=(0, 5))
                attrs.unlink(missing_ok=True)
                self.git('reset', '--hard', original)
                self.write('.gitattributes', fixed + versioned)
                self.base = self.commit('Review checkout attributes and checker inputs')
                for name, value in config.items():
                    self.git('config', '--local', name, value)
                attrs.write_text(local, encoding='utf-8')
                for path in self.paths:
                    (self.repo / path).write_bytes(content)
                self.git('add', *self.paths)
                before, runs = index.read_bytes(), len(self.executions())
                row = self.document_row(self.check(status), status)
                self.assertEqual(index.read_bytes(), before)
                self.assertEqual(len(self.executions()), runs + (status == 'PASS'))
                self.assertEqual(row.get('index_divergent_paths', []), list(self.paths) if status == 'PENDING' else [])

        self.git('config', '--local', 'core.filemode', 'false')
        (self.repo / 'native/verify_docs.py').chmod(0o755)
        row = self.document_row(self.check('PENDING'), 'PENDING')
        self.assertEqual(row['index_divergent_paths'], ['native/verify_docs.py'])

    def test_final_diff_reapplies_existing_business_gates_without_rerunning(self):
        for path, state in (('generated-notes.md', 'PASS'), ('generated.py', 'FAIL')):
            with self.subTest(path=path):
                self.git('reset', '--hard', self.base)
                self.write('native/verify_docs.py', self.validator.partition('raise SystemExit')[0]
                           + f"Path({path!r}).write_text('VALUE = 2\\n')\n")
                self.base = self.commit('Review generator used by the documentation validator')
                self.write(self.paths[0], 'changed\n')
                before = len(self.executions())
                result = self.check(state)
                row = self.document_row(result, 'PASS')
                self.assertEqual(row['exit_code'], 0)
                self.assertEqual(len(self.executions()), before + 1)
                self.assertEqual(result['executed_check_count'], 0)
                if state == 'FAIL':
                    self.assertIn(path, result['behavior_files'])
                    self.assertTrue(any(f['code'] == 'untracked-behavior-change' and path in f['message']
                                        for f in result['changes']))
