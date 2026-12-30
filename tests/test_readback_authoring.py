"""Frozen selection and literal question preparation preserve independent decisions."""
import ast
import copy
from unittest.mock import patch
from agent_repo_kit import core as kit
from test_workflows import RepositoryCase
import test_quality_repairs as readback_fixtures
import test_behavior_quality as behavior_fixtures


class ReadbackAuthoringTests(RepositoryCase):
    prepare = readback_fixtures.FrozenReadbackTests.prepare

    def coverage(self, p):
        data = {'capabilities': [{'id': 'value', 'kind': 'business', 'purpose': 'Read value',
            'sources': ['app.py'], 'status': 'pending', 'requirements': [], 'source_cases': [
                {'id': 'read', 'stimulus': 'value()', 'path': 'app.py', 'reference': 'app.py:L1-L2', 'source_outcome': 7},
                {'id': 'again', 'stimulus': 'value() twice', 'path': 'app.py', 'reference': 'app.py:L1-L2', 'source_outcome': [7, 7]}]}]}
        self.write('coverage.json', kit.dump(data))
        kit.coverage_record(self.root, p, 'coverage.json', 'examiner')
        return data

    def test_source_questions_preserve_text_and_ids_without_outcomes(self):
        p = self.prepare(); data = self.coverage(p)
        before = kit.readback_questions(self.root, p)
        self.assertEqual(set(before), {'questions'})
        self.assertEqual({q['stimulus'] for q in before['questions']}, {'value()', 'value() twice'})
        self.assertTrue(all(set(q) == {'id', 'stimulus'} for q in before['questions']))
        data['capabilities'][0]['source_cases'].reverse()
        self.write('coverage.json', kit.dump(data)); kit.coverage_record(self.root, p, 'coverage.json', 'examiner')
        self.assertEqual(before, kit.readback_questions(self.root, p))
        for extra in ([before['questions'][0]], [{'id': 'q', 'stimulus': 'call', 'expected': 7}]):
            self.write('extra.json', kit.dump({'questions': extra}))
            with self.assertRaises(kit.KitError): kit.readback_questions(self.root, p, 'extra.json')
        self.write('extra.json', kit.dump({'questions': [{'id': 'q', 'stimulus': 'call after reset'}]}))
        self.assertEqual(len(kit.readback_questions(self.root, p, 'extra.json')['questions']), 3)

    def test_declared_source_fields_survive_preparation_and_full_round_preflight(self):
        p = self.prepare()
        data = self.coverage(p)
        case = data['capabilities'][0]['source_cases'][0]
        case.update(outcome_fields=['value', 'writes'], source_outcome={'value': 'private observation', 'writes': 0})
        data['capabilities'][0]['source_case_dispositions'] = {'read': 'Record both observables.'}
        self.write('coverage.json', kit.dump(data))
        kit.coverage_record(self.root, p, 'coverage.json', 'examiner')
        questions = kit.readback_questions(self.root, p)
        self.assertNotIn('private observation', kit.dump(questions))
        q = next(q for q in questions['questions'] if q['stimulus'] == case['stimulus'])
        self.assertEqual(set(q), {'id', 'stimulus', 'outcome_fields'})
        self.assertEqual(q['outcome_fields'], ['value', 'writes'])
        self.write('prepared.json', kit.dump(questions))
        kit.readback_open(self.root, p, 'with-fields', 'prepared.json', 'examiner')
        q.pop('outcome_fields')
        self.write('prepared.json', kit.dump(questions))
        with self.assertRaisesRegex(kit.KitError, 'Unasked'):
            kit.readback_open(self.root, p, 'dropped-fields', 'prepared.json', 'examiner')
        for fields in (['value'], ['value', 'writes', 'extra'], ['value', 'value'], []):
            with self.subTest(fields=fields), self.assertRaises(kit.KitError):
                case['outcome_fields'] = fields
                self.write('coverage.json', kit.dump(data))
                kit.coverage_record(self.root, p, 'coverage.json', 'examiner')
        del case['outcome_fields']
        self.write('coverage.json', kit.dump(data))
        with self.assertRaisesRegex(kit.KitError, 'declared fields changed'):
            kit.coverage_record(self.root, p, 'coverage.json', 'examiner')

    def test_identical_stimuli_allocate_declared_fields_before_unconstrained_questions(self):
        legacy = {'id': 'old', 'stimulus': 'read()'}
        exact = {**legacy, 'id': 'structured', 'outcome_fields': ['value', 'writes']}
        other = {**legacy, 'id': 'extra', 'outcome_fields': ['value']}
        self.assertEqual(kit.readback_missing_questions([legacy, exact], [other, {**exact, 'outcome_fields': ['writes', 'value']}]), [])
        self.assertEqual(kit.readback_missing_questions([legacy, exact], [legacy, other]), ['read()'])
        self.assertEqual(kit.readback_missing_questions([legacy, exact], [exact]), ['read()'])

    def test_preflight_and_explicit_partial_round_preserve_active_and_global_gap(self):
        p = self.prepare(); self.coverage(p)
        active = (self.root / '.ai/readback-active.json').read_bytes()
        with self.assertRaisesRegex(kit.KitError, 'Unasked'):
            kit.readback_open(self.root, p, 'incomplete', 'questions.json', 'examiner')
        self.assertFalse(kit.readback_directory(self.root, p, 'incomplete').exists())
        self.assertEqual(active, (self.root / '.ai/readback-active.json').read_bytes())
        kit.readback_open(self.root, p, 'partial', 'questions.json', 'examiner', allow_partial=True)
        kit.readback_record(self.root, p, 'partial', 'predictions.json', 'reader')
        result = kit.readback_record(self.root, p, 'partial', 'judgment.json', 'judge', True)
        self.assertEqual(result['runs'][0]['status'], 'PASS'); self.assertEqual(result['status'], 'PENDING')
        self.write('all.json', kit.dump(kit.readback_questions(self.root, p)))
        kit.readback_open(self.root, p, 'complete', 'all.json', 'examiner')

    def test_mutable_map_cannot_remove_frozen_omissions(self):
        p = self.prepare(); data = self.coverage(p)
        kit.readback_open(self.root, p, 'partial', 'questions.json', 'examiner', allow_partial=True)
        kit.readback_record(self.root, p, 'partial', 'predictions.json', 'reader')
        kit.readback_record(self.root, p, 'partial', 'judgment.json', 'judge', True)
        data['capabilities'][0]['source_cases'].pop()
        self.write('coverage.json', kit.dump(data))
        state = kit.readback_status(self.root, p, 'partial')
        self.assertEqual(state['status'], 'PENDING')
        self.assertEqual({f['code'] for f in state['findings']}, {'readback-source-map-stale', 'readback-unasked-source-cases'})
        self.assertFalse(state['runs'][0]['allows_binding'])
        self.assertEqual(state['runs'][0]['status'], 'PENDING')
        with self.assertRaisesRegex(kit.KitError, 'current capability'): kit.readback_questions(self.root, p)

    def test_same_stimuli_in_distinct_capabilities_preserve_multiplicity(self):
        p = self.prepare(); data = self.coverage(p)
        other = copy.deepcopy(data['capabilities'][0]); other['id'] = 'other'; data['capabilities'].append(other)
        self.write('coverage.json', kit.dump(data)); kit.coverage_record(self.root, p, 'coverage.json', 'examiner')
        questions = kit.readback_questions(self.root, p)
        self.assertEqual(len(questions['questions']), 4)
        self.write('half.json', kit.dump({'questions': questions['questions'][:2]}))
        with self.assertRaisesRegex(kit.KitError, 'Unasked'): kit.readback_open(self.root, p, 'half', 'half.json', 'examiner')

    def test_selectors_preserve_actual_choices_exact_bytes_and_typed_prediction(self):
        p = self.prepare(); directory = kit.readback_directory(self.root, p, 'first')
        draft = {'answers': [{'id': 'read', 'status': 'predicted', 'expected': {'result': [7, False, None]},
            'premises': [{'path': self.spec, 'requirement': 'REQ-VALUE-001', 'scenario': 'Read'}]}]}
        self.write('selected.json', kit.dump(draft)); original = (self.root / 'selected.json').read_bytes()
        kit.readback_record(self.root, p, 'first', 'selected.json', 'reader')
        record = kit.read_json(directory / 'predictions.json')
        self.assertEqual(record['submitted_answers'], draft['answers'])
        self.assertEqual(record['answers'][0]['expected'], draft['answers'][0]['expected'])
        self.assertEqual(len(record['answers'][0]['premises']), 2)
        self.assertEqual(original, (self.root / 'selected.json').read_bytes())
        with self.assertRaises(kit.KitError): kit.readback_record(self.root, p, 'first', 'judgment.json', 'judge', True)

    def test_exact_leading_inline_titles_whitespace_and_no_filesystem_reads(self):
        self.prepare()
        text = '### Requirement: `value()` returns\nThe value SHALL be 7.  \n\n#### Scenario: `value()` succeeds\n- WHEN called\n- THEN return 7.  \n\n'
        reader = {'questions': [{'id': 'q', 'stimulus': 'call'}], 'specs': {self.spec: text}}
        selector = {'path': self.spec, 'requirement': 'value::`value()` returns', 'scenario': '`value()` succeeds'}
        row = {'id': 'q', 'status': 'predicted', 'expected': 'wrong', 'premises': [selector]}
        with patch.object(kit, 'safe', side_effect=AssertionError('Frozen packet only')):
            result = kit.readback_expand_premises(reader, [row])[0]
        self.assertEqual(result['expected'], 'wrong')
        self.assertEqual(''.join(q['quote'] for q in result['premises']), text)
        for changes in ({'scenario': 'succeeds'}, {'requirement': 'value::returns'}, {'path': 'app.py'}, {'quote': 'override'}):
            with self.assertRaises(kit.KitError): kit.readback_expand_premises(reader, [dict(row, premises=[dict(selector, **changes)])])
        for premises in ([selector, selector], [{'path': self.spec, 'quote': 'The value SHALL be 7.', 'scenario': 'fake'}]):
            with self.assertRaises(kit.KitError): kit.readback_expand_premises(reader, [dict(row, premises=premises)])
        for wrapped in ('```md\n' + text + '\n```', '<!--\n' + text + '\n-->', text + text):
            with self.assertRaises(kit.KitError): kit.readback_expand_premises(dict(reader, specs={self.spec: wrapped}), [row])

    def test_compact_navigation_keeps_status_and_all_counts(self):
        p = self.prepare()
        findings = [{'status': 'PENDING', 'code': 'discovery-candidate-unreviewed', 'candidate': str(i), 'message': 'x' * 3000, 'extra': ['large'] * 1000} for i in range(300)]
        findings.append({'status': 'FAIL', 'code': 'behavior-test-command', 'message': 'required failed'})
        with patch.object(kit, 'onboarding_status', return_value={'status': 'FAIL', 'findings': findings}):
            full, brief = kit.baseline_next(self.root, p), kit.baseline_next(self.root, p, compact=True)
        self.assertEqual(brief['status'], full['status']); self.assertEqual(brief['finding_count'], 301)
        self.assertEqual(sum(t['finding_count'] for t in brief['remaining_stages']), 301)
        self.assertEqual(len(brief['next']['examples']), 5); self.assertLess(len(kit.dump(brief)), 6000)

    def test_requirement_selection_uses_same_visible_canonical_identity(self):
        self.prepare()
        text = '### Requirement: Emit `value` <!-- REQ-HIDDEN-001 -->\nThe sender SHALL emit 7.\n#### Scenario: Read\n- WHEN called\n- THEN emit 7\n'
        reader = {'questions': [{'id': 'q', 'stimulus': 'call'}], 'specs': {self.spec: text}}
        identity = kit.spec_records(text, 'value')[0]['id']
        self.assertEqual(identity, 'value::Emit `value`')
        row = {'id': 'q', 'status': 'predicted', 'expected': 7,
               'premises': [{'path': self.spec, 'requirement': identity, 'scenario': 'Read'}]}
        self.assertEqual(len(kit.readback_expand_premises(reader, [row])[0]['premises']), 2)
        row['premises'][0]['requirement'] = 'REQ-HIDDEN-001'
        with self.assertRaises(kit.KitError): kit.readback_expand_premises(reader, [row])


class ReadbackAuthoringIntegrationTests(RepositoryCase):
    prepare = behavior_fixtures.BehaviorQualityTests.prepare

    def test_selected_raw_scenario_survives_binding_and_source_case_reconciliation(self):
        p, data = self.prepare(); unit = data['units'][0]; path = self.root / unit['spec_path']
        original = path.read_text()
        modified = original.replace('Verification:', 'Baseline: docs/baseline/contracts/send.md\nVerification:')
        modified = modified.replace('#### Scenario: Failure\n', '#### Scenario: Failure\n```text\n- THEN fake-code\n```\n<!--\n#### Scenario: Hidden\n- THEN fake-comment\n-->\n')
        modified = modified.replace('- THEN return false', 'Baseline: docs/baseline/other.md\n- THEN return false')
        path.write_text(modified + '\n```json\nfalse\n```\n')
        self.assertEqual(len(kit.spec_scenarios(path.read_text())), 1)
        unit.pop('acceptance_cases'); unit['readback_bindings'] = [{'question': 'q', 'scenarios': ['Failure']}]
        document = 'docs/baseline/inventory.json'; self.write(document, kit.dump(data))
        self.write('questions.json', kit.dump({'questions': [{'id': 'q', 'stimulus': 'send("offline")'}]}))
        kit.readback_open(self.root, p, 'round', 'questions.json', 'examiner')
        self.write('predictions.json', kit.dump({'answers': [{'id': 'q', 'status': 'predicted', 'expected': False,
            'premises': [{'path': unit['spec_path'], 'requirement': unit['requirement'], 'scenario': 'Failure'}]}]}))
        self.write('judgment.json', kit.dump({'answers': [{'id': 'q', 'status': 'entailed', 'observed': False,
            'reason': 'Offline branch returns false.', 'evidence': [unit['evidence'][-1]]}]}))
        kit.readback_record(self.root, p, 'round', 'predictions.json', 'reader')
        kit.readback_record(self.root, p, 'round', 'judgment.json', 'judge', True)
        kit.behavior_bind_readback(self.root, p, document, 'round')
        result = kit.behavior_record(self.root, p, document, 'reviewer')
        self.assertEqual(result['status'], 'PASS', result)
        authored = kit.read_json(self.root / document)
        self.assertEqual(authored['units'][0]['acceptance_cases'][0]['spec_quote'], '- THEN return false')
        self.assertFalse(list(kit.acceptance_readback_findings(authored['units'][0], path.read_text())))
        mapping = {'capabilities': [{'id': 'send', 'kind': 'business', 'purpose': 'Publish values',
            'status': 'specified', 'sources': data['sources'], 'requirements': [unit['requirement']],
            'source_cases': [{'id': 'offline', 'stimulus': 'send("offline")', 'path': 'transport.py',
                              'reference': 'transport.py:L1-L2', 'source_outcome': False}]}]}
        self.write('coverage.json', kit.dump(mapping)); kit.coverage_record(self.root, p, 'coverage.json', 'examiner')
        state = kit.source_case_status(self.root, p, kit.read_json(self.root / '.ai/capability-coverage-review.json'),
                                       kit.coverage_status(self.root, p), kit.behavior_status(self.root, p))
        self.assertEqual(state['status'], 'PASS', state)
        self.assertEqual(state['answered'], 1)

    def test_compare_raise_candidates_keep_full_construct_and_test_root_boundary(self):
        p, data = self.prepare()
        text = 'def compare(actual, expected):\n    if actual != expected:\n        raise AssertionError("mismatch")\n'
        self.write('tests/oracle.py', text)
        snippet = ast.get_source_segment(text, ast.parse(text).body[0].body[0])
        test = dict(data['units'][0]['tests'][0], path='tests/oracle.py', reference='tests/oracle.py:L2-L3', assertion=snippet)
        self.assertTrue(kit.behavior_assertion_valid(self.root, test))
        for changes in ({'reference': 'tests/oracle.py:L2'}, {'assertion': 'if actual != expected:'}, {'assertion': 'raise AssertionError("mismatch")'}):
            self.assertFalse(kit.behavior_assertion_valid(self.root, dict(test, **changes)))
        scope = {}; exec(text, scope); self.assertIsNone(scope['compare'](3, 3))
        with self.assertRaises(AssertionError): scope['compare'](3, 4)
        self.write('guard.py', text); data['units'][0]['tests'] = [dict(test, path='guard.py', reference='guard.py:L2-L3')]
        self.write('inventory.json', kit.dump(data))
        with self.assertRaisesRegex(kit.KitError, 'test roots'): kit.behavior_record(self.root, p, 'inventory.json', 'reviewer')
