"""Exercise real public entry points and kill one alternative rule per mapped counterexample."""
import json
import subprocess
import sys

from agent_repo_kit import core as kit
from test_workflows import RepositoryCase


SERVICE = """MISSING = object()


class Registry:
    def __init__(self):
        self.current = {}
        self.history = []
        self.calls = []
        self.failures = 0

    def register(self, key, value=MISSING):
        if key == '':
            return False
        if key in self.current:
            return False
        self.current[key] = 3 if value is MISSING else value
        return True

    def update(self, key, value):
        self.history.append(self.current[key])
        self.current[key] = value

    def send(self, transport):
        self.calls.append('start')
        ok = transport()
        self.calls.append('finish')
        if not ok:
            self.failures += 1
        return ok
"""

# Each mutant changes one production rule. The assertion, mapping and command stay fixed.
CASES = {
    'default': ("r.register('a'); r.register('b', None)", "assert r.current == {'a': 3, 'b': None}",
                'value is MISSING', 'value is MISSING or value is None'),
    'early': ("outcome = r.register('', 7)", "assert (outcome, r.current) == (False, {})",
              "if key == '':", "if key is None:"),
    'duplicate': ("r.register('a', 7); outcome = r.register('a', 9)",
                  "assert (outcome, r.current['a']) == (False, 7)", 'if key in self.current:', 'if False:'),
    'history': ("r.register('a', 1); r.update('a', 2); r.update('a', 3)",
                "assert (r.history, r.current['a']) == ([1, 2], 3)", 'append(self.current[key])', 'append(value)'),
    'order': ("r.send(lambda: r.calls.append('transport') or True)",
              "assert r.calls == ['start', 'transport', 'finish']",
              "self.calls.append('start')\n        ok = transport()", "ok = transport()\n        self.calls.append('start')"),
    'failure': ("outcome = r.send(lambda: False)", "assert (outcome, r.failures) == (False, 1)",
                'self.failures += 1', 'self.failures += 0'),
}


class ExecutableCounterexampleTests(RepositoryCase):
    def setUp(self):
        super().setUp()
        self.write('service.py', SERVICE)
        self.p = self.initialize('existing')
        self.p['test_paths'] = ['tests']
        self.units = []
        checks = []
        for key, (stimulus, assertion, original, mutant) in CASES.items():
            name = 'tests/' + key + '.py'
            self.write(name, f'from service import Registry\nr = Registry()\n{stimulus}\n{assertion}\n')
            ref = name + ':L4'
            checks.append({'name': key, 'argv': ['{python}', '-c', f'exec(open("{name}").read())']})
            self.units.append({'id': key, 'challenge': {'counterexample': stimulus, 'alternative': mutant},
                               'tests': [{'path': name, 'reference': ref, 'role': 'assertion', 'explains': stimulus,
                                          'input': stimulus, 'expected': assertion, 'assertion': assertion,
                                          'detects': original + ' replaced by ' + mutant,
                                          'checks': [key], 'counterexample_case': ref}]})
        self.configure(self.p, checks)
        self.document = self.p['paths']['baseline'] + '/behavior-inventory.json'
        self.save_units()

    def save_units(self):
        self.write(self.document, kit.dump({'schema_version': 1, 'units': self.units}))

    def cli(self, *args):
        completed = subprocess.run([sys.executable, str(self.root / 'hack/ai/ark.py'), '--repo',
                                    str(self.root), 'baseline', *args], capture_output=True, text=True)
        report = json.loads(completed.stdout)
        self.assertNotIn('error', report)
        self.assertEqual(completed.returncode, {'PASS': 0, 'PENDING': 2, 'FAIL': 1}[report['status']])
        return report

    def run_checks(self, *names):
        report = self.cli('verify', '--counterexamples', *(['--check', *names] if names else []))
        self.assertEqual(report, kit.read_json(self.root / report['result']))
        return report, {row['unit']: row for row in report['counterexamples']['rows']}

    def test_six_public_entry_counterexamples_kill_independent_mutants_and_recover(self):
        preview = self.cli('counterexamples')
        self.assertEqual(preview['status'], 'PENDING')
        self.assertEqual(len(preview['rows']), len(CASES))
        for row in preview['rows']:
            self.assertTrue(row['test_file_exists'] and row['assertion_present'] and row['mapped'])
            self.assertEqual(row['execution'], 'NOT_RUN')
        original, rows = self.run_checks()
        self.assertEqual(original['status'], 'PASS')
        self.assertEqual({r['execution'] for r in rows.values()}, {'PASS'})
        for key, (_, _, old, new) in CASES.items():
            with self.subTest(key=key):
                self.assertEqual(SERVICE.count(old), 1)
                self.write('service.py', SERVICE.replace(old, new))
                result, rows = self.run_checks(key)
                self.assertEqual(result['status'], 'FAIL')
                self.assertEqual(rows[key]['execution'], 'FAIL')
                self.assertEqual(rows[key]['case'], 'tests/' + key + '.py:L4')
                self.assertTrue(all(row['execution'] == 'NOT_RUN' for name, row in rows.items() if name != key))
        self.write('service.py', SERVICE)
        restored, rows = self.run_checks()
        self.assertEqual(restored['status'], 'PASS')
        self.assertEqual(original['inputs']['sha256'], restored['inputs']['sha256'])
        self.assertNotEqual(original['run_id'], restored['run_id'])

    def test_missing_unmapped_unreached_and_comment_only_stay_visible(self):
        (self.root / 'tests/default.py').unlink()
        del self.units[1]['tests'][0]['counterexample_case']
        self.units[2]['tests'][0]['counterexample_case'] = 'tests/duplicate.py:L3'
        path = self.root / 'tests/history.py'
        path.write_text(path.read_text().replace('assert ', '# assert '))
        # The exact assertion exists and is mapped but this configured command never reaches it.
        self.p['checks'][4]['argv'][-1] = 'pass'
        self.configure(self.p, self.p['checks'])
        self.units[-1]['tests'] = []
        self.save_units()
        result, rows = self.run_checks('order')
        self.assertFalse(rows['default']['test_file_exists'])
        self.assertTrue(rows['early']['assertion_present'])
        self.assertFalse(rows['early']['mapped'])
        self.assertFalse(rows['duplicate']['mapped'])
        self.assertFalse(rows['history']['assertion_present'])
        self.assertTrue(rows['order']['mapped'])
        self.assertFalse(rows['failure']['mapped'])
        self.assertEqual(result['status'], 'PENDING')
        self.assertEqual(result['checks'][4]['command_status'], 'PASS')
        self.assertEqual({row['execution'] for row in rows.values()}, {'NOT_RUN'})

    def test_native_case_is_scoped_to_check_and_inventory_edits_invalidate_run(self):
        self.units = self.units[:2]
        case = 'Registry::omitted'
        for unit in self.units:
            unit['tests'][0]['counterexample_case'] = case
        self.save_units()
        for i, check in enumerate(self.p['checks'][:2]):
            report = '<testsuite><testcase classname="Registry" name="omitted">' + ('<skipped/>' if i else '') + '</testcase></testsuite>'
            check['case_report'] = {'format': 'junit'}
            check['argv'][-1] = 'from pathlib import Path; import os; Path(os.environ["ARK_CASE_REPORT"]).write_text(' + repr(report) + ')'
        self.configure(self.p, self.p['checks'][:2])
        result, rows = self.run_checks()
        self.assertEqual((rows['default']['execution'], rows['early']['execution']), ('PASS', 'NOT_RUN'))
        self.p['checks'][0]['argv'][-1] += '; p=Path(' + repr(self.document) + '); p.write_text(p.read_text()+" ")'
        self.configure(self.p, self.p['checks'])
        result, rows = self.run_checks()
        self.assertEqual(result['status'], 'FAIL')
        self.assertEqual(result['counterexamples']['input_binding'], 'INVALIDATED')
        self.assertIn(self.document, result['inputs']['changed_paths'])
        self.assertEqual(result['checks'][1]['command_status'], 'NOT_RUN')

    def test_python_probe_waits_for_assertion_completion_and_respects_native_skips(self):
        generator = "def probe():\n    assert (yield 'ready') == 3\npending = probe()\nnext(pending)\n"
        resumed = "\ntry:\n    pending.send({})\nexcept StopIteration:\n    pass\n"
        skipped = ("import unittest\ndef read():\n    raise unittest.SkipTest('offline')\n"
                   "class Sample(unittest.TestCase):\n    def test_read(self):\n        {}\n"
                   "if __name__ == '__main__': unittest.main()\n")
        cases = [
            (generator, 'PASS', 'NOT_RUN'),
            (generator + resumed.format(3), 'PASS', 'PASS'),
            (generator + resumed.format(4), 'FAIL', 'FAIL'),
            (skipped.format('assert read() == 3'), 'PASS', 'NOT_RUN'),
            (skipped.format("assert 3 == 3\n        self.skipTest('offline')"), 'PASS', 'NOT_RUN'),
        ]
        self.units = self.units[:1]
        name = 'tests/probe.py'
        self.p['checks'][0]['argv'] = ['{python}', name]
        self.configure(self.p, self.p['checks'][:1])
        for code, command, execution in cases:
            with self.subTest(code=code):
                self.write(name, code)
                line, assertion = next((n, s.strip()) for n, s in enumerate(code.splitlines(), 1)
                                       if s.strip().startswith('assert '))
                ref = f'{name}:L{line}'
                self.units[0]['tests'][0].update(path=name, reference=ref, assertion=assertion, counterexample_case=ref)
                self.save_units()
                report, rows = self.run_checks()
                self.assertEqual(report['checks'][0]['command_status'], command)
                self.assertEqual(rows['default']['execution'], execution)
                self.assertEqual(report['status'], 'PENDING' if execution == 'NOT_RUN' else execution)
