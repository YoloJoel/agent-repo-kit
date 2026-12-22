"""Resumable source, Spec and counterexample tasks for the default baseline workflow."""
import json
import subprocess
import sys

from agent_repo_kit import core as kit
import test_behavior_work_packet as fixtures
from test_workflows import RepositoryCase

class BehaviorTaskTests(RepositoryCase):
    prepare = fixtures.BehaviorWorkPacketTests.prepare
    spec = 'openspec/specs/dispatch/spec.md'

    def setup_tasks(self):
        self.p, self.caps = self.prepare()
        self.caps[0]["source_cases"] = [{"id": "absent", "stimulus": "observe(None)", "path": "worker.py",
                                        "reference": "worker.py:L2", "source_outcome": None}]
        self.write("docs/baseline/native-capabilities.json", kit.dump({"capabilities": self.caps}))
        kit.coverage_record(self.root, self.p, "docs/baseline/native-capabilities.json", "source reader")
        self.units = []
        for name, path in [('alpha', 'app.py'), ('beta', 'worker.py')]:
            self.units.append({
                'id': 'OBS-' + name, 'capability': name, 'trigger': 'dispatch(None)' if name == 'alpha' else 'observe(None)',
                'condition': 'None input', 'outcome': 'Observe returned value.',
                'requirement': 'REQ-' + name.upper() + '-001', 'spec_path': self.spec,
                'evidence': [{'path': path, 'reference': path + ':L2', 'role': 'branch',
                              'explains': 'Inspect the branch deciding the result.'}],
                'challenge': {'counterexample': 'Compare None with a supplied value.',
                              'alternative': 'A nonempty value can be returned unchanged.',
                              'result': 'supported', 'reason': 'Traced both source paths.'}})
        self.save_units()
        self.write(self.spec, '# Dispatch\n## Requirements\n' + ''.join(
            '### Requirement: ' + u['requirement'] + '\nThe operation SHALL return the observed value.\n'
            '#### Scenario: Empty input\n- WHEN input is absent\n- THEN return ' + outcome + '\n'
            for u, outcome in zip(self.units, ('false', 'None'))))
        self.cli = [sys.executable, str(self.root / 'hack/ai/ark.py'), '--repo', str(self.root),
                    'baseline', 'behavior-tasks']
        self.assertEqual(self.call('open')['denominator'], 2)

    def save_units(self):
        self.write('docs/baseline/behavior-inventory.json', kit.dump({'units': self.units}))

    def call(self, action='status', cap=None, stage=None, attempt=None):
        return kit.generation_tasks(self.root, self.p, action, cap, stage, attempt)

    def complete(self, cap, stage):
        token = self.call('start', cap, stage)['attempt']
        return self.call('finish', cap, stage, token)

    def test_partial_queue_routes_cli_before_global_closure(self):
        self.setup_tasks()
        for stage in ('source', 'spec', 'challenge'):
            self.complete('alpha', stage)
        next_cli = [*self.cli[:-1], 'next']
        q = self.root / kit.GENERATION_TASKS
        frozen = q.read_bytes()
        for flags in ([], ['--compact']):
            result = subprocess.run([*next_cli, *flags], capture_output=True, text=True)
            report = json.loads(result.stdout)
            self.assertEqual(report['next']['stage'], 'l2-generation')
            self.assertEqual(report['next']['work'], {'capability': 'beta', 'stage': 'source'})
            self.assertFalse(any(x['stage'] in ('readback', 'audit') for x in report['remaining_stages']))
        report = kit.onboarding_status(self.root, self.p, record=True)
        self.assertEqual(report['generation']['status'], 'PENDING')
        self.assertIn('onboarding-l2-incomplete', {f['code'] for f in report['findings']})
        self.assertEqual(q.read_bytes(), frozen)
        for stage in ('source', 'spec', 'challenge'):
            self.complete('beta', stage)
        report = kit.onboarding_status(self.root, self.p)
        self.assertEqual(report['generation']['status'], 'DRAFTS_COMPLETE')
        self.assertNotIn('onboarding-l2-incomplete', {f['code'] for f in report['findings']})
        self.assertIn('onboarding-final-check-stale', {f['code'] for f in report['findings']})

    def test_large_frozen_queue_continues_past_completed_and_running_work(self):
        self.setup_tasks()
        third = dict(self.caps[0], id='gamma', purpose='Confirm another observable stage.')
        extra = [dict(third, id=f'pending-{i:02}', purpose=f'Pending capability {i}.') for i in range(48)]
        excluded = [dict(third, id=f'support-{i:02}', kind='supporting', status='excluded',
                         reason=f'Synthetic supporting item {i} outside semantic scope.') for i in range(11)]
        self.caps.extend([third, *extra, *excluded])
        self.units.append(dict(self.units[1], id='OBS-gamma', capability='gamma',
                               requirement='REQ-GAMMA-001'))
        self.save_units()
        spec_path = self.root / self.spec
        spec_path.write_text(spec_path.read_text() + '### Requirement: REQ-GAMMA-001\n'
                             'The operation SHALL return the observed value.\n'
                             '#### Scenario: Empty input\n- WHEN input is absent\n- THEN return None\n')
        map_path = 'docs/baseline/native-capabilities.json'
        self.write(map_path, kit.dump({'capabilities': self.caps}))
        kit.coverage_record(self.root, self.p, map_path, 'reviewed synthetic scope')
        self.assertEqual(self.call('open')['denominator'], 62)
        for cap in ('alpha', 'beta', 'gamma'):
            for stage in ('source', 'spec', 'challenge'):
                self.complete(cap, stage)
        ticket = self.call('start', 'pending-00', 'source')['attempt']
        q = self.root / kit.GENERATION_TASKS
        frozen = q.read_bytes()
        report = kit.baseline_next(self.root, self.p, compact=True)
        self.assertEqual(report['next']['work'], {'capability': 'pending-01', 'stage': 'source'})
        self.assertEqual(report['next']['running'][0]['attempt'], ticket)
        summary = kit.generation_admission(self.root, self.p)
        self.assertEqual((summary['denominator'], summary['complete'], summary['excluded']), (62, 3, 11))
        self.assertEqual(q.read_bytes(), frozen)

    def test_partial_readback_with_all_current_questions_stays_diagnostic(self):
        self.setup_tasks()
        questions = kit.readback_source_questions(self.root, self.p)
        self.assertTrue(questions)
        self.write('questions.json', kit.dump({'questions': questions}))
        with self.assertRaisesRegex(kit.KitError, 'frozen L2 queue is incomplete'):
            kit.readback_open(self.root, self.p, 'early', 'questions.json', 'examiner')
        self.assertFalse((self.root / '.ai/readback-active.json').exists())
        result = kit.readback_open(self.root, self.p, 'debug', 'questions.json', 'examiner', allow_partial=True)
        opened = kit.read_json((self.root / result['reader']).with_name('open.json'))
        self.assertTrue(opened['partial_round'])
        self.assertFalse(opened['unasked_source_stimuli'])
        self.assertIn('readback-partial-l2', {f['code'] for f in kit.readback_status(self.root, self.p)['findings']})

    def test_fresh_author_persists_stage_outputs_before_next_cli_stage(self):
        self.setup_tasks()
        case = self.caps[0]['source_cases'].pop()
        draft = self.units.pop(1)
        self.save_units()
        path = self.root / self.spec
        alpha, beta = path.read_text().split('### Requirement: REQ-BETA-001')
        path.write_text(alpha)
        # Freeze an empty authored queue as a new setup would, before any stage output.
        (self.root / kit.GENERATION_TASKS).unlink()
        (self.root / '.ai/capability-coverage-review.json').unlink()  # reset only the fresh test setup
        map_path = 'docs/baseline/native-capabilities.json'
        def record_map():
            self.write(map_path, kit.dump({'capabilities': self.caps}))
            kit.coverage_record(self.root, self.p, map_path, 'reviewed source')
        record_map()
        self.call('open')
        for stage in ('source', 'spec', 'challenge'):
            self.complete('alpha', stage)
        def stage_cli(action, stage, attempt=None):
            args = [*self.cli, action, '--capability', 'beta', '--stage', stage]
            if attempt:
                args += ['--attempt', attempt]
            return json.loads(subprocess.check_output(args, text=True))
        initial = stage_cli('start', 'source')['attempt']
        challenge = draft.pop('challenge')
        self.units.append(draft)
        self.save_units()
        self.caps[0]['source_cases'].append(case)
        record_map()
        stage_cli('finish', 'source', initial)
        self.assertEqual(self.call()['next'], {'capability': 'beta', 'stage': 'spec'})
        spec = stage_cli('start', 'spec')['attempt']
        path.write_text(alpha + '### Requirement: REQ-BETA-001' + beta)
        stage_cli('finish', 'spec', spec)
        self.assertEqual(self.call()['next'], {'capability': 'beta', 'stage': 'challenge'})
        token = stage_cli('start', 'challenge')['attempt']
        draft['challenge'] = challenge
        self.save_units()
        stage_cli('finish', 'challenge', token)
        self.assertEqual(self.call()['status'], 'DRAFTS_COMPLETE')
        self.assertFalse((self.root / '.ai/readback-active.json').exists())

    def test_killed_worker_other_capability_finishes_and_resume_keeps_current_stages(self):
        self.setup_tasks()
        spec_path = self.root / self.spec
        complete_spec = spec_path.read_text()
        alpha_draft, beta_draft = complete_spec.split('### Requirement: REQ-BETA-001')
        spec_path.write_text('# Dispatch\n## Requirements\n')
        challenges = [unit.pop('challenge') for unit in self.units]
        self.save_units()
        self.complete('alpha', 'source')
        # Kill the author after its start receipt is durable, between two normal CLI invocations.
        worker = ('import subprocess, sys, time; '
                  'r = subprocess.run(sys.argv[1:], capture_output=True, text=True, check=True); '
                  'print(r.stdout.strip().replace(chr(10), " "), flush=True); time.sleep(90)')
        with subprocess.Popen([sys.executable, '-c', worker, *self.cli, 'start', '--capability', 'alpha',
                               '--stage', 'spec'], stdout=subprocess.PIPE, text=True) as child:
            try:
                token = json.loads(child.stdout.readline())['attempt']
            finally:
                child.kill()
                child.wait(timeout=10)
        self.assertEqual(self.call()['next'], {'capability': 'beta', 'stage': 'source'})
        self.complete('beta', 'source')
        beta_ticket = self.call('start', 'beta', 'spec')['attempt']
        spec_path.write_text('# Dispatch\n## Requirements\n### Requirement: REQ-BETA-001' + beta_draft)
        self.call('finish', 'beta', 'spec', beta_ticket)
        beta_ticket = self.call('start', 'beta', 'challenge')['attempt']
        self.units[1]['challenge'] = challenges[1]
        self.save_units()
        self.call('finish', 'beta', 'challenge', beta_ticket)
        paused = self.call()
        self.assertEqual((paused['complete'], paused['denominator'], paused['next']), (1, 2, None))
        self.assertEqual(paused['running'], [{'capability': 'alpha', 'stage': 'spec', 'attempt': token}])
        resumed = self.call('resume', 'alpha', 'spec', token)['attempt']
        with self.assertRaisesRegex(kit.KitError, 'Attempt changed'):
            self.call('finish', 'alpha', 'spec', token)
        spec_path.write_text(alpha_draft + '### Requirement: REQ-BETA-001' + beta_draft)
        done = self.call('finish', 'alpha', 'spec', resumed)
        self.assertEqual(self.call('finish', 'alpha', 'spec', resumed)['elapsed_seconds'], done['elapsed_seconds'])
        challenge_ticket = self.call('start', 'alpha', 'challenge')['attempt']
        self.units[0]['challenge'] = challenges[0]
        self.save_units()
        self.call('finish', 'alpha', 'challenge', challenge_ticket)
        final = self.call()
        self.assertEqual((final['status'], final['complete'], final['denominator']), ('DRAFTS_COMPLETE', 2, 2))
        a, b = final['tasks']
        self.assertEqual(b, paused['tasks'][1])
        self.assertEqual(a['attempts']['source'], paused['tasks'][0]['attempts']['source'])
        self.assertIsNone(a['attempts']['spec'][0]['elapsed_seconds'])
        self.assertEqual(a['attempts']['spec'][0]['state'], 'interrupted')
        for task in final['tasks']:
            for stage in kit.GENERATION_STAGES:
                self.assertGreaterEqual(task['attempts'][stage][-1]['elapsed_seconds'], 0)
        self.assertEqual(kit.behavior_status(self.root, self.p)['status'], 'PENDING')

    def test_stage_scoped_refresh_and_frozen_denominator(self):
        self.setup_tasks()
        for cap in ('alpha', 'beta'):
            for stage in kit.GENERATION_STAGES:
                self.complete(cap, stage)
        original = self.call()['tasks'][0]
        path = self.root / self.spec
        path.write_text(path.read_text().replace('return None', 'return the supplied None'))
        result = self.call()
        self.assertEqual(result['tasks'][0], original)
        self.assertEqual(result['next'], {'capability': 'beta', 'stage': 'spec'})
        for stage in ('spec', 'challenge'):
            self.complete('beta', stage)
        self.units[1]['challenge']['reason'] += ' Rechecked both branches.'
        self.save_units()
        self.assertEqual(self.call()['next'], {'capability': 'beta', 'stage': 'challenge'})
        self.complete('beta', 'challenge')
        self.write('worker.py', 'def observe(value):\n    return value or False\n')
        self.assertEqual(self.call()['next'], {'capability': 'beta', 'stage': 'source'})
        ticket = self.call('start', 'beta', 'source')['attempt']
        self.write('worker.py', 'def observe(value):\n    return value or None\n')
        with self.assertRaisesRegex(kit.KitError, 'Inputs changed'):
            self.call('finish', 'beta', 'source', ticket)
        self.assertEqual(self.call()['tasks'][0], original)
        self.write('docs/baseline/native-capabilities.json', kit.dump({
            'capabilities': [c for c in self.caps if c['id'] != 'beta'],
            'capability_dispositions': {'beta': 'Temporarily removed upstream.'}}))
        kit.coverage_record(self.root, self.p, 'docs/baseline/native-capabilities.json', 'scope reviewer')
        state = self.call('open')
        self.assertEqual(state['denominator'], 2)
        self.assertEqual(state['tasks'][1]['state'], 'blocked')
        self.assertEqual(state['status'], 'PENDING')

    def test_invalid_evidence_cannot_finish_or_block_another_capability(self):
        self.setup_tasks()
        self.units[0]['evidence'] = [{'ref': 'unknown'}]
        self.save_units()
        result = self.call()
        self.assertEqual(result['tasks'][0]['state'], 'blocked')
        self.complete('beta', 'source')
        self.write(self.spec, '# Empty draft\n')
        attempt = self.call('start', 'beta', 'spec')['attempt']
        with self.assertRaisesRegex(kit.KitError, 'incomplete'):
            self.call('finish', 'beta', 'spec', attempt)

    def test_declared_cross_capability_dependency_reopens_on_source_change(self):
        self.setup_tasks()
        self.units[0]['depends_on'] = [self.units[1]['id']]
        self.save_units()
        for stage in kit.GENERATION_STAGES:
            self.complete('alpha', stage)
        self.write('worker.py', 'def observe(value):\n    return value or None\n')
        self.assertEqual(self.call()['tasks'][0]['next_stage'], 'source')

    def test_kill_inside_receipt_lock_releases_the_vendored_command(self):
        self.setup_tasks()
        program = ('import importlib.util, sys, time; from pathlib import Path; '
                   'spec = importlib.util.spec_from_file_location("ark", sys.argv[1]); '
                   'ark = importlib.util.module_from_spec(spec); spec.loader.exec_module(ark); '
                   'guard = ark.generation_lock(Path(sys.argv[2])); guard.__enter__(); '
                   'print("locked", flush=True); time.sleep(90)')
        with subprocess.Popen([sys.executable, '-c', program, self.cli[1], str(self.root)],
                              stdout=subprocess.PIPE, text=True) as child:
            try:
                self.assertEqual(child.stdout.readline().strip(), 'locked')
            finally:
                child.kill()
                child.wait(timeout=10)
        result = subprocess.run([*self.cli, 'start', '--capability', 'beta', '--stage', 'source'],
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(json.loads(result.stdout)['attempt'])

    def _setup_executable_counterexample(self, test_body=None):
        self.setup_tasks()
        self.write('tests/test_alpha.py', test_body or (
            'import unittest\n\n'
            'class AlphaProbeTests(unittest.TestCase):\n'
            '    def test_absent(self):\n'
            '        from app import dispatch\n'
            '        assert dispatch(None) is False\n'
        ))
        self.configure(self.p, [{'name': 'unit', 'type': 'command', 'required': True,
                                 'argv': [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-v']}])
        self.units[0]['tests'] = [{
            'path': 'tests/test_alpha.py',
            'reference': 'tests/test_alpha.py:L6',
            'role': 'assertion',
            'explains': 'Asserts dispatch(None) returns False.',
            'input': 'dispatch(None)',
            'expected': 'False',
            'assertion': 'assert dispatch(None) is False',
            'detects': 'None returns truthy instead of False.',
            'checks': ['unit'],
            'counterexample_case': 'tests/test_alpha.py:L6',
        }]
        self.save_units()
        for stage in ('source', 'spec'):
            self.complete('alpha', stage)

    def test_mapped_counterexample_requires_fresh_verify_before_challenge_finish(self):
        self._setup_executable_counterexample()
        ticket = self.call('start', 'alpha', 'challenge')['attempt']
        with self.assertRaisesRegex(kit.KitError, 'baseline verify --counterexamples'):
            self.call('finish', 'alpha', 'challenge', ticket)

        # Running baseline verify WITHOUT --counterexamples cannot satisfy the challenge gate.
        plain_verify = kit.baseline_verify(self.root, self.p, counterexamples=False)
        self.assertEqual(plain_verify['status'], 'PASS')
        with self.assertRaisesRegex(kit.KitError, 'baseline verify --counterexamples'):
            self.call('finish', 'alpha', 'challenge', ticket)

        # Running baseline verify --counterexamples passes and unblocks finish --stage challenge.
        ce_verify = kit.baseline_verify(self.root, self.p, counterexamples=True)
        self.assertEqual(ce_verify['counterexamples']['rows'][0]['execution'], 'PASS')
        done = self.call('finish', 'alpha', 'challenge', ticket)
        self.assertEqual(done['status'], 'RECORDED')
        self.assertEqual(self.call()['tasks'][0]['state'], 'complete')

        # Unrelated capability edits in behavior-inventory.json keep alpha's challenge stage current.
        self.units[1]['challenge']['reason'] += ' Confirmed independent edit.'
        self.save_units()
        self.assertEqual(self.call()['tasks'][0]['stages']['challenge'], 'current')

        # Mutating the mapped test file reopens alpha's challenge stage and blocks until re-verified.
        self.write('tests/test_alpha.py', (
            'import unittest\n\n'
            'class AlphaProbeTests(unittest.TestCase):\n'
            '    def test_absent(self):\n'
            '        from app import dispatch\n'
            '        assert dispatch(None) is False\n'
            '    def test_extra(self):\n'
            '        self.assertTrue(True)\n'
        ))
        self.assertEqual(self.call()['tasks'][0]['stages']['challenge'], 'stale')
        new_ticket = self.call('start', 'alpha', 'challenge')['attempt']
        with self.assertRaisesRegex(kit.KitError, 'baseline verify --counterexamples'):
            self.call('finish', 'alpha', 'challenge', new_ticket)
        re_verify = kit.baseline_verify(self.root, self.p, counterexamples=True)
        self.assertEqual(re_verify['counterexamples']['rows'][0]['execution'], 'PASS')
        self.assertEqual(self.call('finish', 'alpha', 'challenge', new_ticket)['status'], 'RECORDED')

    def test_skipped_or_failing_counterexample_cannot_finish_challenge(self):
        self._setup_executable_counterexample(
            'import unittest\n\n'
            'class AlphaProbeTests(unittest.TestCase):\n'
            '    @unittest.skip("deferred")\n'
            '    def test_absent(self):\n'
            '        from app import dispatch\n'
            '        assert dispatch(None) is False\n'
        )
        self.units[0]['tests'][0]['reference'] = 'tests/test_alpha.py:L7'
        self.units[0]['tests'][0]['counterexample_case'] = 'tests/test_alpha.py:L7'
        self.save_units()
        ticket = self.call('start', 'alpha', 'challenge')['attempt']
        report = kit.baseline_verify(self.root, self.p, counterexamples=True)
        self.assertEqual(report['counterexamples']['rows'][0]['execution'], 'NOT_RUN')
        with self.assertRaisesRegex(kit.KitError, 'baseline verify --counterexamples'):
            self.call('finish', 'alpha', 'challenge', ticket)

        # A failing counterexample probe also blocks finish --stage challenge.
        self.write('tests/test_alpha.py', (
            'import unittest\n\n'
            'class AlphaProbeTests(unittest.TestCase):\n'
            '    def test_absent(self):\n'
            '        from app import dispatch\n'
            '        assert dispatch(None) is True\n'
        ))
        self.units[0]['tests'][0]['reference'] = 'tests/test_alpha.py:L6'
        self.units[0]['tests'][0]['counterexample_case'] = 'tests/test_alpha.py:L6'
        self.units[0]['tests'][0]['assertion'] = 'assert dispatch(None) is True'
        self.save_units()
        fail_report = kit.baseline_verify(self.root, self.p, counterexamples=True)
        self.assertEqual(fail_report['counterexamples']['rows'][0]['execution'], 'FAIL')
        with self.assertRaisesRegex(kit.KitError, 'baseline verify --counterexamples'):
            self.call('finish', 'alpha', 'challenge', ticket)
