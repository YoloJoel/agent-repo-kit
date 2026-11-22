"""Evidence recognition and narrow native directory-marker classification."""
import ast
import os
from unittest.mock import patch
from agent_repo_kit import core as kit
from test_workflows import RepositoryCase
import test_behavior_quality as fixtures


class ValidationRecognitionTests(RepositoryCase):
    prepare = fixtures.BehaviorQualityTests.prepare
    record = fixtures.BehaviorQualityTests.record
    codes = fixtures.BehaviorQualityTests.codes

    def assertion(self, content, snippet, reference):
        self.write('tests/context.py', content)
        return kit.behavior_assertion_valid(self.root, {
            'path': 'tests/context.py', 'reference': 'tests/context.py:' + reference,
            'role': 'assertion', 'explains': 'Exception assertion surrounds the actual operation.',
            'input': 'invalid value', 'expected': 'ValueError', 'assertion': snippet,
            'detects': 'Returning normally fails the context assertion.',
        })

    def test_context_assertions_require_complete_body_and_selected_lines(self):
        content = 'def test_invalid(self):\n    with self.assertRaisesRegex(ValueError, "invalid"):\n        operation(-1)\n'
        snippet = ast.get_source_segment(content, ast.parse(content).body[0].body[0])
        self.assertTrue(self.assertion(content, snippet, 'L2-L3'))
        self.assertFalse(self.assertion(content, snippet, 'L2'))
        self.assertFalse(self.assertion(content, 'with self.assertRaisesRegex(ValueError, "invalid"):', 'L2-L3'))
        self.assertFalse(self.assertion(content, 'self.assertRaisesRegex(ValueError, "invalid")', 'L2-L3'))

    def test_context_assertions_keep_multiple_contexts_and_nested_operations(self):
        for method, args in (('assertRaises', 'ValueError'), ('assertWarns', 'UserWarning'),
                             ('assertWarnsRegex', 'UserWarning, "example"'), ('assertLogs', '"example"'),
                             ('assertNoLogs', '"example"')):
            with self.subTest(method=method):
                content = 'with self.subTest(label="negative"), self.' + method + '(' + args + '):\n    with resource():\n        operation(-1)\n'
                self.assertTrue(self.assertion(content, content.strip(), 'L1-L3'))

    def test_context_names_in_literals_or_non_asserting_contexts_do_not_count(self):
        snippet = 'with self.assertRaises(ValueError):\n    operation(-1)'
        self.assertFalse(self.assertion('"""' + snippet + '"""\n', snippet, 'L1-L2'))
        for method in ('open', 'subTest', 'assertTrue'):
            content = f'with self.{method}("data"):\n    operation(-1)\n'
            self.assertFalse(self.assertion(content, content.strip(), 'L1-L2'))

    def test_literal_normative_words_do_not_add_obligations_but_real_prose_does(self):
        p, data = self.prepare()
        spec = self.root / data['units'][0]['spec_path']
        original = spec.read_text()
        for literal in ('`value must be positive`', '``literal ` MUST be intact``', '`SHALL`'):
            with self.subTest(literal=literal):
                spec.write_text(original + '\nA diagnostic example is ' + literal + '.\n')
                self.assertNotIn('behavior-clause-unmapped', self.codes(self.record(p, data)))
                spec.write_text(original + '\nThe sender must preserve ' + literal + '.\n')
                self.assertIn('behavior-clause-unmapped', self.codes(self.record(p, data)))
        spec.write_text(original + '\nThe sender SHALL emit `value must be positive`.\n')
        self.assertIn('behavior-clause-unmapped', self.codes(self.record(p, data)))

    def test_literal_mask_preserves_unclosed_code_and_original_clause_offsets(self):
        text = 'Line one.\nThe sender SHALL emit ``text ` MUST stay``.\nThe sender must stop.\n'
        masked = kit.markdown_prose(text)
        self.assertEqual(len(text), len(masked))
        self.assertIn('SHALL emit', masked)
        self.assertNotIn('MUST stay', masked)
        self.assertTrue(masked.endswith('The sender must stop.\n'))
        self.assertIn('MUST', kit.markdown_prose('Unclosed `example MUST remain checked.'))

    def test_literal_cannot_supply_missing_normative_statement_or_readback_outcome(self):
        p, data = self.prepare()
        unit = data['units'][0]
        spec = self.root / unit['spec_path']
        original = spec.read_text()
        spec.write_text(original.replace(unit['normative_quote'], '`' + unit['normative_quote'] + '`'))
        self.assertIn('requirement-wording', {f['code'] for f in kit.specification_findings(self.root, p)})
        diagnostic = 'Diagnostic text: `MUST retry`.'
        spec.write_text(original + '\n' + diagnostic + '\n')
        unit['acceptance_cases'][0]['spec_quote'] = diagnostic
        self.assertIn('behavior-case-spec-evidence', self.codes(self.record(p, data)))

    def marker_fixture(self):
        self.git_start()
        p = self.initialize()
        self.commit()
        return p, p['paths']['specs'] + '/.gitkeep'

    def test_empty_spec_root_marker_is_setup_without_executing_or_waiving_checks(self):
        p, marker = self.marker_fixture()
        self.write(marker, '')
        with patch.object(kit, 'run_check', side_effect=AssertionError('No product execution for a directory marker')):
            result = kit.local_check(self.root, p)
        self.assertEqual(result['status'], 'PASS', result)
        self.assertFalse(result['business_checks_executed'])
        self.assertNotIn(marker, result['behavior_files'])
        self.write('runtime.flag', '')
        result = kit.local_check(self.root, p)
        self.assertEqual(result['status'], 'FAIL')
        self.assertIn('runtime.flag', result['behavior_files'])

    def test_marker_content_explicit_behavior_and_other_locations_still_need_scope(self):
        p, marker = self.marker_fixture()
        for name, content in ((marker, 'active\n'), ('docs/.gitkeep', ''), (p['paths']['specs'] + '/nested/.gitkeep', '')):
            with self.subTest(name=name):
                path = self.write(name, content)
                result = kit.local_check(self.root, p)
                self.assertIn(name, result['behavior_files'])
                self.assertEqual(result['status'], 'FAIL')
                path.unlink()
        self.write(marker, '')
        p['behavior_paths'] = [marker]
        self.configure(p, p['checks'])
        self.assertIn(marker, kit.local_check(self.root, p)['behavior_files'])

    def test_clearing_or_deleting_existing_marker_content_stays_behavior(self):
        p, marker = self.marker_fixture()
        path = self.write(marker, 'existing deployment flag\n')
        self.commit()
        path.write_text('')
        self.assertIn(marker, kit.local_check(self.root, p)['behavior_files'])
        path.unlink()
        self.assertIn(marker, kit.local_check(self.root, p)['behavior_files'])

    def test_executable_marker_is_not_setup(self):
        if os.name == 'nt':
            self.skipTest('Windows does not expose POSIX executable bits for this file')
        p, marker = self.marker_fixture()
        path = self.write(marker, '')
        path.chmod(0o755)
        self.assertIn(marker, kit.local_check(self.root, p)['behavior_files'])
        self.commit()
        path.chmod(0o644)
        self.assertIn(marker, kit.local_check(self.root, p)['behavior_files'])
