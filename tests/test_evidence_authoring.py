"""REQ-EVIDENCE-AUTHORING-001 / REQ-ONBOARDING-PROGRESS-001: preserve real review."""
import copy
import json
import subprocess
import sys
from unittest.mock import patch
from agent_repo_kit import core as kit
from test_workflows import RepositoryCase
import test_behavior_quality as behavior_fixtures


class EvidenceAuthoringTests(RepositoryCase):
    prepare = behavior_fixtures.BehaviorQualityTests.prepare
    record = behavior_fixtures.BehaviorQualityTests.record
    document = 'docs/baseline/behavior-inventory.json'

    def compact(self, p, data):
        self.write(self.document, kit.dump(data))
        return kit.behavior_compact(self.root, p, self.document, True)

    def test_compaction_preserves_exact_facts_and_different_explanations(self):
        p, data = self.prepare()
        data['units'][0]['evidence'].append({**data['units'][0]['evidence'][0], 'explains': 'A different observation at the same lines.'})
        before = copy.deepcopy(data)
        report = self.compact(p, data)
        self.assertGreater(report['references'], 10)
        authored = kit.read_json(self.root / self.document)
        expanded = kit.behavior_expand(authored)
        expanded.pop('evidence_catalog')
        self.assertEqual(expanded, before)
        self.assertIn('explains', authored['units'][0]['evidence'][-1])
        self.assertEqual(kit.behavior_record(self.root, p, self.document, 'reviewer')['status'], 'PASS')
        snapshot = kit.read_json(self.root / '.ai/behavior-review.json')
        self.assertTrue(snapshot)

    def test_preview_does_not_change_authored_file_or_record_review(self):
        p, data = self.prepare()
        path = self.write(self.document, kit.dump(data))
        original = path.read_bytes()
        result = kit.behavior_compact(self.root, p, self.document)
        self.assertFalse(result['written'])
        self.assertEqual(path.read_bytes(), original)
        self.assertFalse((self.root / '.ai/behavior-review.json').exists())
        self.assertEqual(kit.behavior_status(self.root, p)['status'], 'PENDING')

    def test_dangling_chained_and_overridden_references_are_rejected(self):
        p, data = self.prepare()
        for catalog, ref in [({}, {'ref': 'missing'}),
                             ({'one': {'ref': 'two'}}, {'ref': 'one'}),
                             ({'one': data['units'][0]['evidence'][0]}, {'ref': 'one', 'explains': 'override'})]:
            with self.subTest(ref=ref), self.assertRaises(kit.KitError):
                kit.behavior_expand({**data, 'evidence_catalog': catalog,
                                     'units': [{**data['units'][0], 'evidence': [ref]}]})

    def test_shared_anchor_edits_reopen_record_without_refreshing_snapshots(self):
        p, data = self.prepare()
        self.compact(p, data)
        kit.behavior_record(self.root, p, self.document, 'reviewer')
        original = (self.root / '.ai/behavior-review.json').read_bytes()
        data = kit.read_json(self.root / self.document)
        next(iter(data['evidence_catalog'].values()))['explains'] += ' Changed interpretation.'
        self.write(self.document, kit.dump(data))
        self.assertEqual(kit.behavior_status(self.root, p)['status'], 'PENDING')
        self.assertEqual((self.root / '.ai/behavior-review.json').read_bytes(), original)

    def frozen(self, incomplete_premise=False, bold=False):
        p, data = self.prepare()
        unit = data['units'][0]
        unit.pop('acceptance_cases')
        unit['readback_bindings'] = [{'question': 'offline', 'scenarios': ['Failure']}]
        path = self.root / unit['spec_path']
        if bold:
            path.write_text(path.read_text().replace('- WHEN', '- **WHEN**').replace('- THEN', '- **THEN**'))
        premise = '- THEN return false' if incomplete_premise else kit.spec_scenarios(path.read_text())[0]['body']
        if incomplete_premise and bold: premise = '- **THEN** return false'
        self.write(self.document, kit.dump(data))
        self.write('questions.json', kit.dump({'questions': [{'id': 'offline', 'stimulus': 'send("offline")'}]}))
        kit.readback_open(self.root, p, 'round', 'questions.json', 'examiner')
        self.write('predictions.json', kit.dump({'answers': [{'id': 'offline', 'status': 'predicted', 'expected': False,
                    'premises': [{'path': unit['spec_path'], 'quote': premise}]}]}))
        self.write('judgment.json', kit.dump({'answers': [{'id': 'offline', 'status': 'entailed', 'observed': False,
                    'reason': 'Offline returns false through the caller.', 'evidence': [unit['evidence'][-1]]}]}))
        kit.readback_record(self.root, p, 'round', 'predictions.json', 'reader')
        kit.readback_record(self.root, p, 'round', 'judgment.json', 'judge', True)
        return p, data

    def test_binding_copies_frozen_typed_observations_and_actual_scenario_hash(self):
        p, data = self.frozen(bold=True)
        result = kit.behavior_bind_readback(self.root, p, self.document, 'round')
        self.assertEqual(result['cases'], 1)
        authored = kit.read_json(self.root / self.document)
        case = authored['units'][0]['acceptance_cases'][0]
        self.assertIs(case['expected'], False)
        self.assertIs(case['source_outcome'], False)
        self.assertEqual(case['scenarios'][0]['sha256'], kit.spec_scenarios((self.root / data['units'][0]['spec_path']).read_text())[0]['sha256'])
        self.assertFalse((self.root / '.ai/behavior-review.json').exists())
        result = kit.behavior_record(self.root, p, self.document, 'unit reviewer')
        self.assertEqual(result['status'], 'PASS', result)

    def test_unselected_ambiguous_question_preserves_verified_bindings(self):
        p, data = self.frozen()
        unit = data['units'][0]
        ids = [f'offline-{i}' for i in range(1, 15)]
        bindings = [{'question': q, 'scenarios': ['Failure']} for q in ids]
        unit['readback_bindings'] = bindings
        path = self.write(self.document, kit.dump(data))
        questions = [{'id': q, 'stimulus': f'send("offline") on call {i}'}
                     for i, q in enumerate(ids, 1)]
        questions.append({'id': 'diagnostic', 'stimulus': 'Which diagnostic accompanies failure?'})
        self.write('questions.json', kit.dump({'questions': questions}))
        kit.readback_open(self.root, p, 'mixed', 'questions.json', 'examiner')
        for filename, reviewer, unresolved in [
            ('predictions.json', 'reader', {'status': 'ambiguous', 'missing': 'No diagnostic specified.'}),
            ('judgment.json', 'judge', {'status': 'ambiguous', 'reason': 'The Spec gives no diagnostic.',
                                        'evidence': [unit['evidence'][-1]]}),
        ]:
            template = kit.read_json(self.root / filename)['answers'][0]
            answers = [dict(template, id=q) for q in ids] + [dict(unresolved, id='diagnostic')]
            self.write(filename, kit.dump({'answers': answers}))
            kit.readback_record(self.root, p, 'mixed', filename, reviewer, reviewer == 'judge')

        kit.behavior_bind_readback(self.root, p, self.document, 'mixed')
        saved = kit.read_json(path)['units'][0]['acceptance_cases']
        self.assertEqual([case['readback']['question'] for case in saved], ids)
        self.assertEqual(kit.behavior_record(self.root, p, self.document, 'reviewer')['status'], 'PASS')
        self.assertEqual(kit.readback_status(self.root, p, 'mixed')['status'], 'PENDING')

        authored = kit.read_json(path)
        authored['units'][0]['readback_bindings'].append({'question': 'diagnostic', 'scenarios': ['Failure']})
        self.write(self.document, kit.dump(authored))
        before = path.read_bytes()
        with self.assertRaisesRegex(kit.KitError, 'source-agreeing'):
            kit.behavior_bind_readback(self.root, p, self.document, 'mixed')
        self.assertEqual(path.read_bytes(), before)

    def test_output_only_reader_quote_cannot_bind_an_unreviewed_condition(self):
        p, _ = self.frozen(incomplete_premise=True)
        original = (self.root / self.document).read_bytes()
        with self.assertRaisesRegex(kit.KitError, 'complete deciding'):
            kit.behavior_bind_readback(self.root, p, self.document, 'round')
        self.assertEqual((self.root / self.document).read_bytes(), original)

    def test_stale_readback_and_hand_authored_cases_are_preserved(self):
        p, data = self.frozen()
        data['units'][0]['acceptance_cases'] = [{'stimulus': 'human observation'}]
        self.write(self.document, kit.dump(data))
        original = (self.root / self.document).read_bytes()
        with self.assertRaisesRegex(kit.KitError, 'hand-authored'):
            kit.behavior_bind_readback(self.root, p, self.document, 'round')
        self.write('transport.py', 'def publish(value):\n    return True\n')
        with self.assertRaisesRegex(kit.KitError, 'current readback'):
            kit.behavior_bind_readback(self.root, p, self.document, 'round')
        self.assertEqual((self.root / self.document).read_bytes(), original)

    def test_ambiguous_source_anchor_requires_explicit_selection(self):
        p, data = self.frozen()
        # A unit's own evidence cannot substitute for the frozen judge's decisive evidence.
        data['units'][0]['readback_bindings'][0]['source_reference'] = 'app.py:L3-L4'
        self.write(self.document, kit.dump(data))
        with self.assertRaisesRegex(kit.KitError, 'shared'):
            kit.behavior_bind_readback(self.root, p, self.document, 'round')

    def test_copied_answers_cannot_be_changed_together_to_manufacture_agreement(self):
        p, _ = self.frozen()
        kit.behavior_bind_readback(self.root, p, self.document, 'round')
        authored = kit.read_json(self.root / self.document)
        case = authored['units'][0]['acceptance_cases'][0]
        case.update(expected=True, source_outcome=True)
        self.write(self.document, kit.dump(authored))
        result = kit.behavior_record(self.root, p, self.document, 'unit reviewer')
        self.assertIn('behavior-readback-binding-stale', {f['code'] for f in result['findings']})
        self.assertEqual(result['status'], 'PENDING')

    def test_frozen_judgment_file_is_part_of_behavior_currency(self):
        p, _ = self.frozen()
        kit.behavior_bind_readback(self.root, p, self.document, 'round')
        kit.behavior_record(self.root, p, self.document, 'unit reviewer')
        path = kit.readback_directory(self.root, p, 'round') / 'judgment.json'
        path.write_text(path.read_text() + '\n')
        self.assertEqual(kit.behavior_status(self.root, p)['status'], 'PENDING')

    def test_malformed_binding_and_forged_scenario_are_not_closed(self):
        p, data = self.frozen()
        data['units'][0]['readback_bindings'][0]['question'] = ['offline']
        self.write(self.document, kit.dump(data))
        with self.assertRaises(kit.KitError):
            kit.behavior_bind_readback(self.root, p, self.document, 'round')
        data['units'][0]['readback_bindings'][0]['question'] = 'offline'
        self.write(self.document, kit.dump(data))
        kit.behavior_bind_readback(self.root, p, self.document, 'round')
        data = kit.read_json(self.root / self.document)
        data['units'][0]['acceptance_cases'][0]['readback'] = []
        self.write(self.document, kit.dump(data))
        result = kit.behavior_record(self.root, p, self.document, 'reviewer')
        self.assertIn('behavior-readback-binding-invalid', {f['code'] for f in result['findings']})

    def test_next_separates_verification_debt_and_checkpoints_repeated_observations(self):
        p, data = self.prepare()
        self.record(p, data)
        report = {'status': 'PENDING', 'findings': [
            {'status': 'PENDING', 'code': 'behavior-assertion-missing', 'message': 'missing assertion'},
            {'status': 'PENDING', 'code': 'behavior-spec-gap', 'message': 'missing behavior'}]}
        with patch.object(kit, 'onboarding_status', return_value=report):
            plain = kit.baseline_next(self.root, p)
            self.assertEqual(plain['next']['stage'], 'specify')
            self.assertEqual(plain['remaining_stages'][-1]['stage'], 'verification')
            self.assertFalse((self.root / '.ai/runtime/onboarding-progress.json').exists())
            for expected in range(3):
                result = kit.baseline_next(self.root, p, True)
                self.assertEqual(result['progress']['consecutive_unchanged'], expected)
            self.assertTrue(result['progress']['diagnostic'])
            self.assertEqual(result['status'], 'PENDING')
            self.write('transport.py', 'def publish(value):\n    return False\n')
            self.assertEqual(kit.baseline_next(self.root, p, True)['progress']['consecutive_unchanged'], 0)

    def test_onboarding_returns_each_identical_finding_once(self):
        p, data = self.prepare()
        data['units'][0]['tests'] = []
        self.record(p, data)
        report = kit.onboarding_status(self.root, p)
        entries = [kit.dump(x) for x in report['findings']]
        self.assertEqual(len(entries), len(set(entries)))

    def test_vendored_commands_use_the_same_safe_authoring_protocol(self):
        p, _ = self.frozen()
        for arguments in (['behavior-compact', '--document', self.document, '--write'],
                          ['behavior-bind-readback', '--document', self.document, '--id', 'round'],
                          ['next', '--record']):
            result = subprocess.run([sys.executable, str(self.root / 'hack/ai/ark.py'), '--repo', str(self.root),
                                     'baseline', *arguments], capture_output=True, text=True)
            data = json.loads(result.stdout)
            self.assertEqual(data['status'], 'PENDING' if arguments[0] == 'next' else 'PASS', result.stderr)
        self.assertFalse((self.root / '.ai/behavior-review.json').exists())
