"""Real configured check execution without a Change, Git history or semantic promotion."""
import json
import os
import subprocess
import sys
from unittest.mock import patch

from agent_repo_kit import core as kit
from test_workflows import RepositoryCase


class BaselineExecutionTests(RepositoryCase):
    def prepare(self, checks):
        self.write('app.py', 'value = 7\n')
        p = self.initialize('existing')
        p['source_paths'] = ['app.py']
        self.configure(p, checks)
        return p

    def files(self):
        return {path.relative_to(self.root).as_posix(): path.read_bytes()
                for path in self.root.rglob('*') if path.is_file()}

    def test_vendored_no_change_run_persists_actual_command_logs_and_frozen_inputs(self):
        p = self.prepare([{'name': 'inspect', 'argv': ['{python}', '-c',
                           'import sys; print("actual stdout"); print("actual stderr", file=sys.stderr)']}])
        before = {name: value for name, value in self.files().items() if not name.startswith('.ai/runtime/')}
        run = subprocess.run([sys.executable, str(self.root / 'hack/ai/ark.py'), '--repo', str(self.root),
                              'baseline', 'verify'], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        report = json.loads(run.stdout)
        self.assertEqual(report['status'], 'PASS')
        self.assertEqual(report['phase'], 'baseline')
        self.assertIsNone(report['change'])
        self.assertFalse((self.root / '.git').exists())
        self.assertFalse(list((self.root / p['paths']['changes']).glob('*/verification.json')))
        self.assertFalse(report['onboarding_complete'])
        self.assertFalse(report['coverage_updated'])
        self.assertEqual(report['semantic_correctness'], 'NOT_ASSESSED')
        self.assertEqual(report, kit.read_json(self.root / report['result']))
        check = report['checks'][0]
        self.assertEqual(check['argv'][0], sys.executable)
        self.assertEqual(check['executed_argv'], check['argv'])
        self.assertEqual(check['cwd'], str(self.root))
        self.assertEqual(check['exit_code'], 0)
        self.assertIn('started_at', check)
        self.assertIn('finished_at', check)
        self.assertGreaterEqual(check['duration_seconds'], 0)
        self.assertEqual(check['case_execution']['status'], 'NOT_ASSESSED')
        log = (self.root / check['log']).read_bytes()
        self.assertIn(b'actual stdout', log)
        self.assertIn(b'actual stderr', log)
        self.assertEqual(kit.digest(log), check['log_sha256'])
        inputs = self.root / report['inputs']['path']
        self.assertEqual(kit.digest(inputs.read_bytes()), report['inputs']['sha256'])
        frozen = kit.read_json(inputs)
        self.assertEqual(frozen['files']['app.py'], kit.digest((self.root / 'app.py').read_bytes()))
        self.assertEqual(frozen['files'][kit.POLICY], kit.digest((self.root / kit.POLICY).read_bytes()))
        self.assertEqual(before, {name: value for name, value in self.files().items() if not name.startswith('.ai/runtime/')})

    def test_unknown_empty_duplicate_or_candidate_selection_does_not_mutate_or_execute(self):
        p = self.prepare([{'name': 'known', 'argv': ['{python}', '-c', 'raise AssertionError("must not run")']}])
        p['command_candidates'] = [{'name': 'candidate', 'argv': ['{python}', '-c', 'raise AssertionError("candidate")']}]
        self.configure(p, p['checks'])
        before = self.files()
        for selection in ([], ['unknown'], ['candidate'], ['known', 'known'], ['known', 'unknown']):
            with self.subTest(selection=selection), patch.object(kit, 'run_check', side_effect=AssertionError('No execution')):
                with self.assertRaisesRegex(kit.KitError, 'configured --check'):
                    kit.baseline_verify(self.root, p, selection)
                self.assertEqual(before, self.files())
        run = subprocess.run([sys.executable, str(self.root / 'hack/ai/ark.py'), '--repo', str(self.root),
                              'baseline', 'verify', '--check', 'unknown'], capture_output=True, text=True)
        self.assertEqual(run.returncode, 1)
        self.assertEqual(before, self.files())

    def test_no_configured_checks_does_not_execute_candidates_or_claim_pass(self):
        p = self.prepare([])
        p['command_candidates'] = [{'name': 'candidate', 'argv': ['{python}', '-c', 'raise AssertionError("candidate")']}]
        self.configure(p, [])
        report = kit.baseline_verify(self.root, p)
        self.assertEqual(report['status'], 'PENDING')
        self.assertEqual(report['checks'], [])
        self.assertEqual(report['selected_checks'], [])
        self.assertIn('baseline-verification-unconfigured', {finding['code'] for finding in report['findings']})
        self.assertTrue((self.root / report['result']).is_file())

    def test_named_selection_retains_unselected_manual_external_and_unavailable_checks(self):
        p = self.prepare([
            {'name': 'run', 'argv': ['{python}', '-c', 'print("selected")']},
            {'name': 'skip', 'argv': ['{python}', '-c', 'raise AssertionError("not selected")']},
            {'name': 'manual', 'type': 'manual'}, {'name': 'external', 'type': 'external'},
            {'name': 'missing', 'argv': ['ark-no-such-native-tool-10398']},
            {'name': 'cwd-missing', 'argv': ['{python}', '-c', 'pass'], 'cwd': 'missing-directory'}])
        report = kit.baseline_verify(self.root, p, ['run', 'manual', 'external', 'missing', 'cwd-missing'])
        self.assertEqual(report['status'], 'PENDING')
        checks = {check['name']: check for check in report['checks']}
        self.assertEqual(checks['run']['status'], 'PASS')
        for name in ('skip', 'manual', 'external', 'missing', 'cwd-missing'):
            self.assertEqual(checks[name]['status'], 'NOT_RUN')
        self.assertNotIn('log', checks['skip'])
        self.assertIsNone(checks['missing']['exit_code'])

    def test_failures_timeouts_and_optional_failures_remain_actual_failures(self):
        p = self.prepare([
            {'name': 'failed', 'required': False, 'argv': ['{python}', '-c', 'print("before failure"); raise SystemExit(7)']},
            {'name': 'timeout', 'timeout': 0.1, 'argv': ['{python}', '-c', 'import time; print("before timeout", flush=True); time.sleep(5)']},
            {'name': 'later', 'argv': ['{python}', '-c', 'print("ran after failure")']}])
        report = kit.baseline_verify(self.root, p)
        self.assertEqual(report['status'], 'FAIL')
        failed, timeout, later = report['checks']
        self.assertEqual(failed['exit_code'], 7)
        self.assertEqual(failed['command_status'], 'FAIL')
        self.assertEqual(timeout['status'], 'FAIL')
        self.assertEqual(timeout['reason'], 'timeout')
        self.assertIsNone(timeout['exit_code'])
        self.assertIn('before timeout', (self.root / timeout['log']).read_text())
        self.assertEqual(later['status'], 'PASS')
        self.assertEqual(report['inputs']['binding'], 'UNCHANGED_DURING_RUN')

    def test_source_or_policy_changes_invalidate_run_and_stop_remaining_commands(self):
        for target in ('app.py', kit.POLICY):
            with self.subTest(target=target):
                p = self.prepare([
                    {'name': 'changes-input', 'argv': ['{python}', '-c',
                        'from pathlib import Path; p=Path(' + repr(target) + '); p.write_text(p.read_text()+"\\n"); print("input changed")']},
                    {'name': 'later', 'argv': ['{python}', '-c', 'raise AssertionError("must stop before this")']}])
                report = kit.baseline_verify(self.root, p)
                self.assertEqual(report['status'], 'FAIL')
                self.assertEqual(report['checks'][0]['command_status'], 'PASS')
                self.assertEqual(report['checks'][0]['input_binding'], 'INVALIDATED')
                self.assertEqual(report['checks'][1]['status'], 'NOT_RUN')
                self.assertIn(target, report['inputs']['changed_paths'])
                self.assertEqual(report['inputs']['binding'], 'INVALIDATED')
                self.assertNotEqual(report['inputs']['sha256'], report['inputs']['after_sha256'])
                self.assertIn('input changed', (self.root / report['checks'][0]['log']).read_text())

    def test_test_input_additions_outside_curated_source_roots_are_bound(self):
        p = self.prepare([{'name': 'add-test', 'argv': ['{python}', '-c',
                            'from pathlib import Path; p=Path("tests/added.py"); p.parent.mkdir(exist_ok=True); p.write_text("assert False\\n")']}])
        report = kit.baseline_verify(self.root, p)
        self.assertEqual(report['status'], 'FAIL')
        self.assertIn('tests/added.py', report['inputs']['changed_paths'])

    def test_native_reports_preserve_observed_case_ids_and_zero_or_failed_cases(self):
        for cases, state in (([{'id': 'actual::assertion', 'status': 'PASS'}], 'PASS'),
                             ([], 'PENDING'), ([{'id': 'actual::assertion', 'status': 'NOT_RUN'}], 'PENDING'),
                             ([{'id': 'actual::assertion', 'status': 'FAIL'}], 'FAIL')):
            with self.subTest(cases=cases):
                code = ('import json,os; from pathlib import Path; '
                        'Path(os.environ["ARK_CASE_REPORT"]).write_text(json.dumps({"schema_version":1,'
                        '"run_id":os.environ["ARK_RUN_ID"],"cases":' + repr(cases) + '}))')
                p = self.prepare([{'name': 'native', 'argv': ['{python}', '-c', code],
                                   'case_report': {'format': 'ark-json', 'required_cases': ['actual::assertion']}}])
                report = kit.baseline_verify(self.root, p)
                check = report['checks'][0]
                self.assertEqual(check['command_status'], 'PASS')
                self.assertEqual(report['status'], state)
                self.assertEqual(check['case_execution']['cases'], cases)
                self.assertEqual(kit.digest((self.root / check['case_execution']['report']).read_bytes()), check['case_execution']['sha256'])

    def test_explicit_native_zero_test_summaries_never_become_pass(self):
        commands = [
            ['{python}', '-c', 'import unittest; suite=unittest.TestSuite(); unittest.TextTestRunner().run(suite)'],
            ['{python}', '-c', 'print("[==========] Running 0 tests from 0 test suites.")'],
            ['{python}', '-c', 'print("No tests were found!!!")']]
        for argv in commands:
            with self.subTest(argv=argv):
                p = self.prepare([{'name': 'empty-native', 'argv': argv}])
                report = kit.baseline_verify(self.root, p)
                check = report['checks'][0]
                self.assertEqual(check['command_status'], 'PASS')
                self.assertEqual(report['status'], 'PENDING')
                self.assertTrue(check['empty_test_selection'])
                self.assertIsNone(check['case_execution']['executed'])
                self.assertTrue(check['case_execution']['empty_selection_observed'])

    def test_mixed_native_suite_summaries_do_not_assert_zero_aggregate_execution(self):
        code = ('import unittest\nrunner=unittest.TextTestRunner()\nrunner.run(unittest.TestSuite())\n'
                'case=unittest.FunctionTestCase(lambda: unittest.TestCase().assertEqual(1,1))\n'
                'runner.run(unittest.TestSuite([case]))\n')
        p = self.prepare([{'name': 'mixed-suites', 'argv': ['{python}', '-c', code]}])
        report = kit.baseline_verify(self.root, p)
        check = report['checks'][0]
        log = (self.root / check['log']).read_text()
        self.assertIn('Ran 0 tests', log)
        self.assertIn('Ran 1 test', log)
        self.assertEqual(check['command_status'], 'PASS')
        self.assertEqual(report['status'], 'PENDING')
        self.assertTrue(check['case_execution']['empty_selection_observed'])
        self.assertIsNone(check['case_execution']['executed'])
        self.assertNotIn('cases', check['case_execution'])

    def test_recursive_or_changed_policy_is_rejected_before_new_run(self):
        p = self.prepare([{'name': 'run', 'argv': ['{python}', '-c', 'pass']}])
        before = self.files()
        with patch.dict(os.environ, {'ARK_VERIFY_ACTIVE': '1'}):
            with self.assertRaisesRegex(kit.KitError, 'Recursive'):
                kit.baseline_verify(self.root, p)
        self.assertEqual(before, self.files())
        p['checks'][0]['argv'][-1] = 'raise AssertionError("not configured")'
        with self.assertRaisesRegex(kit.KitError, 'Policy changed'):
            kit.baseline_verify(self.root, p)
        self.assertEqual(before, self.files())

    def test_policy_change_during_inventory_cannot_freeze_new_bytes_with_old_commands(self):
        p = self.prepare([{'name': 'removed', 'argv': ['{python}', '-c', 'raise AssertionError("must not execute")']}])
        original = kit.inventory_files
        changed = False
        def change_policy(root, configuration):
            nonlocal changed
            if not changed:
                changed = True
                current = kit.read_json(self.root / kit.POLICY)
                current['checks'] = []
                kit.atomic(self.root / kit.POLICY, kit.dump(current))
            return original(root, configuration)
        with patch.object(kit, 'inventory_files', side_effect=change_policy), patch.object(kit, 'run_check', side_effect=AssertionError('No command may start')):
            with self.assertRaisesRegex(kit.KitError, 'Policy changed while freezing'):
                kit.baseline_verify(self.root, p)
        self.assertFalse(list((self.root / '.ai/runtime/runs').glob('*/result.json')))
        self.assertFalse(list((self.root / '.ai/runtime/runs').glob('*/inputs.json')))

    def test_repeated_cli_selection_groups_execute_each_configured_check_once(self):
        self.prepare([{'name': name, 'argv': ['{python}', '-c', 'print(' + repr(name) + ')']}
                      for name in ('one', 'two', 'three')])
        run = subprocess.run([sys.executable, str(self.root / 'hack/ai/ark.py'), '--repo', str(self.root),
                              'baseline', 'verify', '--check', 'one', 'two', '--check', 'three'], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        report = json.loads(run.stdout)
        self.assertEqual([check['name'] for check in report['checks']], ['one', 'two', 'three'])
        self.assertEqual(report['status'], 'PASS')

    def test_diagnostic_write_failure_keeps_original_baseline_report(self):
        p = self.prepare([{'name': 'inspect', 'argv': ['{python}', '-c', 'pass']}])
        original = kit.atomic

        def fail_sidecar(path, data, **kwargs):
            if path.name == 'attribution.json':
                raise OSError("fixture cannot write optional sidecar")
            return original(path, data, **kwargs)

        with patch.object(kit, 'atomic', side_effect=fail_sidecar):
            report = kit.baseline_verify(self.root, p)
        self.assertEqual(report["status"], "PASS")
        self.assertNotIn("attribution", report)
        self.assertEqual(report, kit.read_json(self.root / report["result"]))

    def test_diagnostic_sidecar_exists_before_final_result_publication(self):
        p = self.prepare([{'name': 'inspect', 'argv': ['{python}', '-c', 'pass']}])
        original = kit.atomic

        def interrupt_result(path, data, **kwargs):
            if path.name == 'result.json':
                report = json.loads(data)
                pointer = report["attribution"]
                sidecar = self.root / pointer["path"]
                self.assertEqual(kit.digest(sidecar.read_bytes()), pointer["sha256"])
                raise KeyboardInterrupt
            return original(path, data, **kwargs)

        with patch.object(kit, 'atomic', side_effect=interrupt_result):
            with self.assertRaises(KeyboardInterrupt):
                kit.baseline_verify(self.root, p)
        [directory] = (self.root / ".ai/runtime/runs").iterdir()
        self.assertTrue((directory / "attribution.json").is_file())
        self.assertFalse((directory / "result.json").exists())
        self.assertFalse((self.root / ".ai/runtime/locks/verification.lock").exists())

    def test_diagnostic_collision_at_atomic_publish_retains_peer_file(self):
        from pathlib import Path

        p = self.prepare([{'name': 'inspect', 'argv': ['{python}', '-c', 'pass']}])
        original = kit.os.link

        def create_at_publication(source, destination, **kwargs):
            sidecar = Path(destination)
            self.assertEqual(sidecar.name, "attribution.json")
            self.assertFalse(sidecar.with_name("result.json").exists())
            sidecar.write_bytes(b"peer won the race")
            return original(source, destination, **kwargs)

        with patch.object(kit.os, 'link', side_effect=create_at_publication) as publish:
            report = kit.baseline_verify(self.root, p)
        publish.assert_called_once()
        self.assertEqual(report["status"], "PASS")
        self.assertNotIn("attribution", report)
        self.assertEqual(report, kit.read_json(self.root / report["result"]))
        directory = (self.root / report["result"]).parent
        self.assertEqual((directory / "attribution.json").read_bytes(), b"peer won the race")
        self.assertEqual(list(directory.glob(".ark-*")), [])

    def test_diagnostic_does_not_swallow_primary_publication_io_failure(self):
        p = self.prepare([{'name': 'inspect', 'argv': ['{python}', '-c', 'pass']}])
        original = kit.atomic

        def fail_result(path, data, **kwargs):
            if path.name == "result.json":
                self.assertTrue(path.with_name("attribution.json").is_file())
                raise OSError("fixture cannot publish the primary result")
            return original(path, data, **kwargs)

        with patch.object(kit, 'atomic', side_effect=fail_result):
            with self.assertRaisesRegex(OSError, "cannot publish the primary result"):
                kit.baseline_verify(self.root, p)
        [directory] = (self.root / ".ai/runtime/runs").iterdir()
        self.assertFalse((directory / "result.json").exists())
        self.assertFalse((self.root / ".ai/runtime/locks/verification.lock").exists())
