"""Bounded source-guided tasks retain scope, user artifacts and unresolved work."""
import copy
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

from agent_repo_kit import core as kit
from test_workflows import RepositoryCase
import test_behavior_quality as fixtures


class BehaviorWorkPacketTests(RepositoryCase):
    def prepare(self):
        self.write('app.py', 'def dispatch(value):\n    if value is None:\n        return False\n    return value\n')
        self.write('worker.py', 'def observe(value):\n    return value\n')
        p = self.initialize('existing')
        p['source_paths'] = ['app.py', 'worker.py']
        self.configure(p, [])
        capabilities = [
            {'id': 'beta', 'kind': 'business', 'status': 'pending', 'purpose': 'Observe dispatched values.',
             'sources': ['worker.py'], 'requirements': []},
            {'id': 'alpha', 'kind': 'business', 'status': 'pending', 'purpose': 'Dispatch supplied values.',
             'sources': ['app.py'], 'requirements': [], 'source_cases': [
                 {'id': 'absent', 'stimulus': 'dispatch(None)', 'path': 'app.py',
                  'reference': 'app.py:L2-L3', 'source_outcome': False}]}]
        self.write('docs/baseline/native-capabilities.json', kit.dump({'capabilities': capabilities, 'human_note': 'Preserve this exact prose.'}))
        kit.coverage_record(self.root, p, 'docs/baseline/native-capabilities.json', 'source reader')
        return p, capabilities

    def authored(self, **overrides):
        unit = {'id': 'OBS-ALPHA-1', 'capability': 'alpha', 'trigger': 'dispatch(value)',
                'condition': 'value is absent', 'outcome': 'False', 'owner': 'dispatch',
                'confidence': 'unknown', 'disposition': 'gap', 'reason': 'Caller not reviewed.',
                'evidence': [{'path': 'app.py', 'reference': 'app.py:L2-L3', 'role': 'branch',
                              'explains': 'The absent-value branch returns false.'}],
                'depends_on': [], 'human_note': {'keep': ['existing', 'custom']}}
        unit.update(overrides)
        self.write('docs/baseline/behavior-inventory.json', kit.dump({
            'schema_version': 1, 'scope': 'limited', 'scope_reason': 'Draft alpha while retaining beta.',
            'sources': ['app.py'], 'units': [unit], 'human_top': 'Native explanation survives.'}))
        return unit

    def files(self):
        return {path.relative_to(self.root).as_posix(): path.read_bytes()
                for path in self.root.rglob('*') if path.is_file()
                and not path.relative_to(self.root).as_posix().startswith('.ai/runtime/')}

    def test_deterministic_selection_reuses_native_map_and_is_read_only(self):
        p, _ = self.prepare()
        before = self.files()
        first = kit.baseline_work_packet(self.root, p)
        second = kit.baseline_work_packet(self.root, p)
        self.assertEqual(first, second)
        self.assertEqual(first['task']['capability'], 'alpha')
        self.assertEqual(first['scope']['pending_capability_ids'], ['alpha', 'beta'])
        self.assertEqual(first['scope']['counts']['pending_capability_ids'], 2)
        self.assertEqual(first['task']['source_cases'][0]['stimulus']['text'], 'dispatch(None)')
        self.assertNotIn('source_outcome', first['task']['source_cases'][0])
        self.assertEqual(before, self.files())
        self.assertFalse((self.root / '.ai/runtime/behavior-work.json').exists())
        self.assertEqual(first['status'], 'PENDING')
        self.assertEqual({item['id'] for item in first['task']['checklist']},
                         {'entry-registration', 'earlier-rejection', 'condition-overlap', 'caller-return', 'effect-observer', 'build-variants'})

    def test_explicit_capability_and_missing_id(self):
        p, _ = self.prepare()
        result = kit.baseline_work_packet(self.root, p, 'beta')
        self.assertEqual(result['task']['capability'], 'beta')
        self.assertEqual(result['task']['selection_reason'], 'explicit-capability')
        with self.assertRaisesRegex(kit.KitError, 'Unknown capability ID'):
            kit.baseline_work_packet(self.root, p, 'invented')

    def test_new_draft_advances_breadth_before_polishing_an_unresolved_unit(self):
        p, _ = self.prepare()
        first = kit.baseline_work_packet(self.root, p, record=True)
        self.assertEqual(first['task']['capability'], 'alpha')
        self.authored()
        next_work = kit.baseline_work_packet(self.root, p, record=True)
        self.assertEqual(next_work['task']['capability'], 'beta')
        self.assertIn('alpha', next_work['scope']['pending_capability_ids'])
        self.assertIn('OBS-ALPHA-1', next_work['scope']['pending_unit_ids'])

    def test_shared_file_does_not_steal_another_capabilitys_unit_or_draft(self):
        p, capabilities = self.prepare()
        capabilities[0]['sources'] = ['app.py']
        self.write('docs/baseline/native-capabilities.json', kit.dump({'capabilities': capabilities}))
        kit.coverage_record(self.root, p, 'docs/baseline/native-capabilities.json', 'source reader')
        self.authored()
        result = kit.baseline_work_packet(self.root, p)
        self.assertEqual(result['task']['capability'], 'beta')
        self.assertEqual(result['task']['unit_ids'], [])
        self.assertEqual(result['task']['source_related_unit_ids'], ['OBS-ALPHA-1'])
        self.assertEqual(result['task']['draft']['mode'], 'append-authored-unit')
        self.assertEqual(result['task']['draft']['unit_seed']['capability'], 'beta')
        self.assertIsNone(result['task']['draft']['unit_seed']['id'])

    def test_all_outline_units_advance_to_undrafted_spec_before_readback_debt(self):
        p, _ = self.prepare()
        alpha = self.authored()
        path = self.root / 'docs/baseline/behavior-inventory.json'
        data = kit.read_json(path)
        beta = copy.deepcopy(alpha)
        beta.update(id='OBS-BETA-1', capability='beta', evidence=[])
        data['units'].append(beta)
        path.write_text(kit.dump(data))
        self.assertEqual(kit.baseline_work_packet(self.root, p, record=True)['task']['capability'], 'alpha')
        spec = 'openspec/specs/alpha/spec.md'
        self.write(spec, '# Alpha\n## Requirements\n### Requirement: REQ-ALPHA-001 Dispatch\n'
                        'The dispatcher SHALL reject absent input.\n#### Scenario: Absent\n- WHEN input is absent\n- THEN return false\n')
        data['units'][0].update(requirement='REQ-ALPHA-001', spec_path=spec, disposition='current', confidence='verified')
        path.write_text(kit.dump(data))
        result = kit.baseline_work_packet(self.root, p, record=True)
        self.assertEqual(result['task']['capability'], 'beta')
        self.assertIn('alpha', result['scope']['pending_capability_ids'])

    def test_removed_live_capability_and_cases_remain_until_reviewed_disposition(self):
        p, capabilities = self.prepare()
        alpha = copy.deepcopy(capabilities[1])
        alpha['source_cases'] = []
        document = 'docs/baseline/native-capabilities.json'
        self.write(document, kit.dump({'capabilities': [alpha]}))
        result = kit.baseline_work_packet(self.root, p, 'beta')
        self.assertEqual(result['scope']['capability_ids'], ['alpha', 'beta'])
        self.assertEqual(result['scope']['removed_live_capability_ids'], ['beta'])
        self.assertEqual(result['scope']['removed_live_source_case_ids'], ['alpha/absent'])
        self.assertEqual(result['scope']['source_case_ids'], ['alpha/absent'])
        self.assertIn('beta', result['scope']['pending_capability_ids'])
        self.assertTrue(any('/capabilities/' in path and path.endswith('/map.json') for path in result['inputs']['files']))
        alpha['source_case_dispositions'] = {'absent': 'Retired sampled input after actual scope review.'}
        self.write(document, kit.dump({'capabilities': [alpha], 'capability_dispositions': {'beta': 'Retired responsibility after scope review.'}}))
        kit.coverage_record(self.root, p, document, 'source reader')
        result = kit.baseline_work_packet(self.root, p)
        self.assertEqual(result['scope']['removed_live_capability_ids'], [])
        self.assertEqual(result['scope']['removed_live_source_case_ids'], [])
        self.assertEqual(result['scope']['capability_ids'], ['alpha'])
        self.assertIn('worker.py', result['scope']['unmapped_source_paths'])

    def test_business_reclassification_cannot_hide_pending_work_before_review(self):
        p, capabilities = self.prepare()
        capabilities[1].update(kind='supporting', status='excluded', reason='Proposed exclusion pending review.')
        document = 'docs/baseline/native-capabilities.json'
        self.write(document, kit.dump({'capabilities': capabilities}))
        result = kit.baseline_work_packet(self.root, p)
        self.assertIn('alpha', result['scope']['pending_capability_ids'])
        self.assertEqual(result['scope']['unreviewed_reclassified_capability_ids'], ['alpha'])
        self.assertIn('capability-reclassified-since-review', result['remaining_work'][0]['reasons'])
        self.write(document, kit.dump({'capabilities': capabilities, 'capability_dispositions': {'alpha': 'Reviewed as supporting scope with explicit exclusion.'}}))
        kit.coverage_record(self.root, p, document, 'source reader')
        result = kit.baseline_work_packet(self.root, p)
        self.assertEqual(result['scope']['unreviewed_reclassified_capability_ids'], [])
        self.assertNotIn('alpha', result['scope']['pending_capability_ids'])

    def test_invalid_case_elements_and_late_packet_errors_do_not_consume_checkpoint(self):
        p, capabilities = self.prepare()
        kit.baseline_work_packet(self.root, p, record=True)
        checkpoint = self.root / '.ai/runtime/behavior-work.json'
        before = checkpoint.read_bytes()
        with patch.object(kit, 'work_packet_excerpts', side_effect=kit.KitError('source changed during assembly')):
            with self.assertRaisesRegex(kit.KitError, 'source changed'):
                kit.baseline_work_packet(self.root, p, record=True)
        self.assertEqual(checkpoint.read_bytes(), before)
        capabilities[1]['source_cases'] = [None]
        self.write('docs/baseline/native-capabilities.json', kit.dump({'capabilities': capabilities}))
        with self.assertRaisesRegex(kit.KitError, r'alpha.source_cases\[0\]'):
            kit.baseline_work_packet(self.root, p, record=True)
        self.assertEqual(checkpoint.read_bytes(), before)

    def test_removed_live_behavior_unit_remains_until_reviewed_disposition(self):
        p, data = fixtures.BehaviorQualityTests.prepare(self)
        sample = fixtures.BehaviorQualityTests.source_sample(self, [])
        fixtures.BehaviorQualityTests.record_sample(self, p, sample)
        second = copy.deepcopy(data['units'][0])
        second.update(id='OBS-SECOND', capability='send', disposition='baseline', requirement=None)
        data['units'].append(second)
        fixtures.BehaviorQualityTests.record(self, p, data)
        data['units'].pop()
        document = 'docs/baseline/behavior-inventory.json'
        self.write(document, kit.dump(data))
        result = kit.baseline_work_packet(self.root, p, 'send')
        self.assertEqual(result['scope']['removed_live_unit_ids'], ['OBS-SECOND'])
        self.assertIn('OBS-SECOND', result['scope']['pending_unit_ids'])
        self.assertIn('OBS-SECOND', result['task']['unit_ids'])
        data['removed_units'] = {'OBS-SECOND': 'Duplicated observation consolidated after review.'}
        fixtures.BehaviorQualityTests.record(self, p, data)
        self.assertEqual(kit.baseline_work_packet(self.root, p)['scope']['removed_live_unit_ids'], [])

    def test_partial_collection_nulls_get_actionable_diagnostics_without_rewrites(self):
        p, _ = self.prepare()
        for field in ('evidence', 'tests', 'depends_on', 'acceptance_cases', 'dimensions'):
            self.authored(**{field: None})
            before = self.files()
            with self.subTest(field=field), self.assertRaisesRegex(kit.KitError, 'Partial behavior draft OBS-ALPHA-1.' + field):
                kit.baseline_work_packet(self.root, p)
            self.assertEqual(before, self.files())

    def test_removed_requirement_heading_does_not_count_as_current_draft(self):
        p, capabilities = self.prepare()
        capabilities[1].update(status='specified', requirements=['REQ-OLD-001'])
        self.write('openspec/specs/old/spec.md', '# Old\n## REMOVED Requirements\n### Requirement: REQ-OLD-001 Old\nOld promise.\n')
        self.write('docs/baseline/native-capabilities.json', kit.dump({'capabilities': capabilities}))
        kit.coverage_record(self.root, p, 'docs/baseline/native-capabilities.json', 'source reader')
        result = kit.baseline_work_packet(self.root, p, 'alpha')
        alpha = next(row for row in result['remaining_work'] if row['id'] == 'alpha')
        self.assertIn('current-requirements-missing', alpha['reasons'])

    def test_scope_retains_unmapped_sources_outside_roots_and_all_draft_units(self):
        p, _ = self.prepare()
        p['source_paths'].append('third.py')
        self.configure(p, [])
        self.write('third.py', 'state = 3\n')
        self.write('Makefile', 'all:\n\tbuild\n')
        self.authored()
        result = kit.baseline_work_packet(self.root, p)
        scope = result['scope']
        self.assertEqual(scope['unmapped_source_paths'], ['third.py'])
        self.assertIn('Makefile', scope['outside_source_paths'])
        self.assertEqual(scope['inventory_scope'], 'limited')
        self.assertTrue(scope['source_scope_incomplete'])
        self.assertEqual(scope['pending_unit_ids'], ['OBS-ALPHA-1'])
        self.assertEqual(scope['inventory_missing_source_paths'], ['third.py', 'worker.py'])
        self.assertEqual(scope['semantic_completeness'], 'NOT_ASSESSED')

    def test_large_sources_and_human_prose_are_explicitly_bounded_and_hashed(self):
        p, _ = self.prepare()
        self.write('app.py', '开' * 100000 + '\n' + 'return_value = 1\n' * 100)
        self.authored(trigger='human prose ' * 10000)
        before = self.files()
        result = kit.baseline_work_packet(self.root, p, 'alpha', max_source_bytes=80, max_excerpts=1)
        self.assertLessEqual(result['context']['source_bytes_shown'], 80)
        self.assertLessEqual(len(result['context']['excerpts']), 1)
        self.assertTrue(result['context']['omitted'])
        reasons = {entry['reason'] for entry in result['context']['omitted']}
        self.assertTrue(reasons & {'line-exceeds-remaining-byte-budget', 'excerpt-budget', 'window-or-byte-budget'})
        trigger = result['context']['units'][0]['fields']['trigger']
        self.assertFalse(trigger['complete'])
        self.assertEqual(trigger['bytes'], len(('human prose ' * 10000).encode()))
        self.assertEqual(result['inputs']['files']['app.py'], kit.digest((self.root / 'app.py').read_bytes()))
        self.assertEqual(before, self.files())

    def test_stale_anchor_is_not_presented_as_current_evidence(self):
        p, _ = self.prepare()
        self.write('app.py', 'result = 1\n')
        result = kit.baseline_work_packet(self.root, p)
        self.assertIn('app.py', result['inputs']['changed_since_capability_review'])
        invalid = [item for item in result['context']['omitted'] if item['reason'] == 'invalid-or-stale-anchor']
        self.assertEqual(invalid[0]['reference'], 'app.py:L2-L3')
        self.assertTrue(result['scope']['source_scope_incomplete'])
        self.assertEqual(result['context']['excerpts'][0]['anchor_check'], 'unanchored-file-start')

    def test_windows_mark_every_unshown_line_and_do_not_rewrite_sources(self):
        p, _ = self.prepare()
        self.write('worker.py', ''.join(f'value_{index} = {index}\n' for index in range(90)))
        result = kit.baseline_work_packet(self.root, p, 'beta')
        window = result['context']['excerpts'][0]
        self.assertEqual(window['lines'], [1, 32])
        self.assertEqual(window['unshown_file_lines'], [[33, 90]])
        self.assertIn({'path': 'worker.py', 'reference': None, 'origin': 'capability-source',
                       'reason': 'window-or-byte-budget', 'lines': [33, 90]}, result['context']['omitted'])

    def test_exhausted_excerpt_budget_does_not_reread_large_file_per_anchor(self):
        requests = [{'path': 'large.py', 'reference': f'large.py:L{index}', 'origin': f'case/{index}'} for index in range(1, 201)]
        for newline in (b'\n', b'\r\n'):
            with self.subTest(newline=newline):
                content = (b'value' + newline) * 50000
                path = self.root / 'large.py'
                path.write_bytes(content)
                original, reads = Path.read_bytes, []
                def read_bytes(current):
                    reads.append(current)
                    return original(current)
                with patch.object(Path, 'read_bytes', read_bytes):
                    result = kit.work_packet_excerpts(self.root, requests, {'large.py': kit.digest(content)}, 16, 1)
                self.assertEqual(reads, [path])
                self.assertEqual(len(result['excerpts']), 1)
                self.assertEqual(len(result['omitted']), 199)
                self.assertEqual(result['source_bytes_shown'], len(b'value' + newline))

    def test_record_advances_unchanged_navigation_without_marking_work_complete(self):
        p, _ = self.prepare()
        before = self.files()
        first = kit.baseline_work_packet(self.root, p, record=True)
        self.write('.ai/runtime/last-check.json', '{"status":"PASS","calls":1000}\n')
        second = kit.baseline_work_packet(self.root, p, record=True)
        third = kit.baseline_work_packet(self.root, p, record=True)
        self.assertEqual([first['task']['capability'], second['task']['capability'], third['task']['capability']], ['alpha', 'beta', None])
        self.assertEqual(third['task']['selection_reason'], 'unchanged-inputs-exhausted')
        self.assertEqual(second['navigation']['observation'], 'same-input-no-progress')
        self.assertFalse(third['navigation']['progress_claimed'])
        self.assertEqual(third['scope']['pending_capability_ids'], ['alpha', 'beta'])
        self.assertEqual(third['status'], 'PENDING')
        self.assertEqual(before, self.files())
        # A changed input reopens work, without claiming the change was a semantic improvement.
        self.write('app.py', (self.root / 'app.py').read_text() + '# newly inspected context\n')
        changed = kit.baseline_work_packet(self.root, p, record=True)
        self.assertEqual(changed['task']['capability'], 'alpha')
        self.assertNotEqual(changed['inputs']['sha256'], first['inputs']['sha256'])
        self.assertFalse(changed['navigation']['progress_claimed'])

    def test_repeated_coverage_record_is_not_authored_progress(self):
        p, _ = self.prepare()
        first = kit.baseline_work_packet(self.root, p, record=True)
        with patch.object(kit, 'now', return_value='2099-01-01T00:00:00+00:00'):
            kit.coverage_record(self.root, p, 'docs/baseline/native-capabilities.json', 'source reader')
        second = kit.baseline_work_packet(self.root, p, record=True)
        self.assertNotEqual(first['inputs']['sha256'], second['inputs']['sha256'])
        self.assertEqual(first['navigation']['work_inputs_sha256'], second['navigation']['work_inputs_sha256'])
        self.assertEqual(second['task']['capability'], 'beta')
        self.assertEqual(second['navigation']['observation'], 'same-input-no-progress')

    def test_registered_unanswered_case_keeps_otherwise_specified_capability_pending(self):
        p, data = fixtures.BehaviorQualityTests.prepare(self)
        sample = fixtures.BehaviorQualityTests.source_sample(self, [
            {'id': 'success', 'stimulus': 'send("ok")', 'path': 'transport.py',
             'reference': 'transport.py:L2', 'source_outcome': True}])
        fixtures.BehaviorQualityTests.record_sample(self, p, sample)
        self.assertEqual(fixtures.BehaviorQualityTests.record(self, p, data)['status'], 'PASS')
        result = kit.baseline_work_packet(self.root, p)
        self.assertEqual(result['task']['capability'], 'send')
        self.assertEqual(result['scope']['pending_unit_ids'], [])
        self.assertEqual(result['scope']['source_case_ids'], ['send/success'])
        self.assertEqual(result['scope']['pending_source_case_ids'], ['send/success'])
        self.assertIn('source-case-unanswered', result['remaining_work'][0]['reasons'])

    def test_unavailable_capability_is_retained_while_accessible_work_is_selected(self):
        p, _ = self.prepare()
        (self.root / 'app.py').unlink()
        result = kit.baseline_work_packet(self.root, p)
        self.assertEqual(result['task']['capability'], 'beta')
        self.assertEqual(result['scope']['blocked_pending_ids'], ['alpha'])
        self.assertEqual(result['scope']['pending_capability_ids'], ['alpha', 'beta'])
        self.assertIsNone(result['inputs']['files']['app.py'])
        explicit = kit.baseline_work_packet(self.root, p, 'alpha')
        self.assertTrue(any(item['reason'] == 'source-unavailable' for item in explicit['context']['omitted']))

    def test_existing_user_data_and_unknown_fields_survive_draft_and_checkpoint(self):
        p, _ = self.prepare()
        self.authored(confidence='verified', disposition='current')
        before = self.files()
        result = kit.baseline_work_packet(self.root, p, 'alpha', record=True)
        draft = result['task']['draft']
        self.assertEqual(draft['mode'], 'fill-missing-fields')
        self.assertEqual(draft['unit_seed']['id'], 'OBS-ALPHA-1')
        self.assertNotIn('confidence', draft['unit_seed'])
        self.assertNotIn('outcome', draft['unit_seed'])
        self.assertIn('dimensions', draft['missing_fields'])
        self.assertFalse(draft['record_ready'])
        self.assertEqual(before, self.files())
        self.assertFalse((self.root / '.ai/behavior-review.json').exists())

    def test_new_draft_contains_no_fabricated_facts_or_verified_state(self):
        p, _ = self.prepare()
        draft = kit.baseline_work_packet(self.root, p)['task']['draft']
        seed = draft['unit_seed']
        self.assertEqual(seed['capability'], 'alpha')
        self.assertEqual((seed['confidence'], seed['disposition']), ('unknown', 'gap'))
        for name in ('id', 'trigger', 'condition', 'outcome', 'owner', 'reason'):
            self.assertIsNone(seed[name])
        self.assertEqual(seed['evidence'], [])
        self.assertFalse(draft['record_ready'])

    def test_unshown_units_and_unknown_dependencies_keep_identifiers(self):
        p, _ = self.prepare()
        unit = self.authored(depends_on=['OBS-ALPHA-9', 'EXTERNAL-UNKNOWN'])
        path = self.root / 'docs/baseline/behavior-inventory.json'
        data = kit.read_json(path)
        for index in range(2, 11):
            other = copy.deepcopy(unit)
            other.update(id=f'OBS-ALPHA-{index}', depends_on=[])
            data['units'].append(other)
        path.write_text(kit.dump(data))
        result = kit.baseline_work_packet(self.root, p, 'alpha')
        self.assertEqual(len(result['context']['units']), 8)
        self.assertEqual(len(result['context']['unshown_unit_ids']), 2)
        self.assertIn('OBS-ALPHA-9', result['context']['unshown_dependency_ids'])
        self.assertEqual(result['context']['unknown_dependency_ids'], ['EXTERNAL-UNKNOWN'])
        self.assertEqual(result['scope']['counts']['pending_unit_ids'], 10)

    def test_missing_map_offers_unmapped_source_work_without_claiming_a_capability(self):
        self.write('app.py', 'value = 1\n')
        p = self.initialize('existing')
        result = kit.baseline_work_packet(self.root, p)
        self.assertIsNone(result['task']['capability'])
        self.assertEqual(result['task']['kind'], 'source-scope-reconciliation')
        self.assertIn('app.py', result['scope']['unmapped_source_paths'])
        self.assertTrue(result['context']['excerpts'])

    def test_cli_consumer_packet_has_bounded_payload_and_no_review_write(self):
        p, _ = self.prepare()
        before = self.files()
        run = subprocess.run([sys.executable, str(self.root / 'hack/ai/ark.py'), '--repo', str(self.root),
                              'baseline', 'work-packet', '--capability', 'beta', '--max-source-bytes', '50',
                              '--max-excerpts', '1'], capture_output=True, text=True)
        self.assertEqual(run.returncode, 2, run.stderr)
        packet = json.loads(run.stdout)
        self.assertEqual(packet['task']['capability'], 'beta')
        self.assertLessEqual(packet['context']['source_bytes_shown'], 50)
        self.assertEqual(before, self.files())
        for size, count in ((0, 1), (262145, 1), (1, 0), (1, 65)):
            with self.assertRaises(kit.KitError):
                kit.baseline_work_packet(self.root, p, max_source_bytes=size, max_excerpts=count)
