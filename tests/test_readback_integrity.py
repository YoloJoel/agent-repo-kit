"""Recorded prediction integrity and local evidence with global coverage gaps."""
from unittest.mock import patch
from agent_repo_kit import core as kit
from test_workflows import RepositoryCase
import test_quality_repairs as quality_fixtures
import test_evidence_authoring as evidence_fixtures
import test_behavior_quality as behavior_fixtures


class ReadbackIntegrityTests(RepositoryCase):
    prepare = quality_fixtures.FrozenReadbackTests.prepare

    def test_entailed_outcome_diagnostics_and_retry(self):
        p = self.prepare()
        prediction = kit.read_json(self.root / 'predictions.json')
        prediction['answers'][0]['expected'] = {'items': [{'code': 0, 'ok': True}]}
        self.write('predictions.json', kit.dump(prediction))
        kit.readback_record(self.root, p, 'first', 'predictions.json', 'reader')
        directory = kit.readback_directory(self.root, p, 'first')
        judgment = kit.read_json(self.root / 'judgment.json')
        for observed, detail in [
            ({'items': [{'exit_code': 0, 'ok': True}]},
             '$["items"][0]: missing fields ["code"], extra fields ["exit_code"]'),
            ({'items': [{'code': 2, 'ok': True}]}, '$["items"][0]["code"]: expected 0, observed 2'),
            ({'items': [{'code': 0, 'ok': 1}]}, '$["items"][0]["ok"]: expected true, observed 1'),
            ({'items': []}, '$["items"]: expected 1 items, observed 0'),
        ]:
            with self.subTest(observed=observed):
                judgment['answers'][0]['observed'] = observed
                self.write('judgment.json', kit.dump(judgment))
                with self.assertRaises(kit.KitError) as error:
                    kit.readback_record(self.root, p, 'first', 'judgment.json', 'judge', True)
                self.assertIn('Question read cannot be adjudicated entailed', str(error.exception))
                self.assertIn(detail, str(error.exception))
                self.assertFalse((directory / 'judgment.json').exists())
                self.assertFalse((directory / 'judgment-receipt.json').exists())
        judgment['answers'][0]['observed'] = {'items': [{'ok': True, 'code': 0}]}
        self.write('judgment.json', kit.dump(judgment))
        self.assertEqual(kit.readback_record(self.root, p, 'first', 'judgment.json', 'judge', True)['status'], 'PASS')

    def test_raw_reader_output_cannot_be_adjudicated_or_reported_frozen(self):
        p = self.prepare()
        directory = kit.readback_directory(self.root, p, 'first')
        draft = kit.read_json(self.root / 'predictions.json')
        draft['answers'][0]['premises'][0]['quote'] = 'A sentence absent from the frozen Spec.'
        self.write(str((directory / 'predictions.json').relative_to(self.root)), kit.dump(draft))
        original = (directory / 'predictions.json').read_bytes()
        with self.assertRaisesRegex(kit.KitError, 'envelope'):
            kit.readback_record(self.root, p, 'first', 'judgment.json', 'judge', True)
        state = kit.readback_status(self.root, p, 'first')
        self.assertEqual(state['status'], 'PENDING')
        self.assertFalse(state['runs'][0]['prediction_frozen'])
        self.assertFalse(state['runs'][0]['adjudicated'])
        self.assertEqual((directory / 'predictions.json').read_bytes(), original)
        self.assertFalse((directory / 'judgment.json').exists())

    def test_valid_legacy_records_remain_readable_but_invalid_premises_do_not(self):
        p = self.prepare()
        directory = kit.readback_directory(self.root, p, 'first')
        opened = kit.read_json(directory / 'open.json')
        opened['schema_version'] = 1
        kit.atomic(directory / 'open.json', kit.dump(opened))
        kit.readback_record(self.root, p, 'first', 'predictions.json', 'reader')
        self.assertEqual(kit.readback_record(self.root, p, 'first', 'judgment.json', 'judge', True)['status'], 'PASS')
        self.assertFalse((directory / 'predictions-receipt.json').exists())
        prediction = kit.read_json(directory / 'predictions.json')
        prediction['answers'][0]['premises'][0]['quote'] = 'This text was never in the Spec.'
        kit.atomic(directory / 'predictions.json', kit.dump(prediction))
        judgment = kit.read_json(directory / 'judgment.json')
        judgment['predictions_sha256'] = kit.digest((directory / 'predictions.json').read_bytes())
        kit.atomic(directory / 'judgment.json', kit.dump(judgment))
        state = kit.readback_status(self.root, p, 'first')
        self.assertEqual(state['status'], 'PENDING')
        self.assertIn('premise', state['runs'][0]['reason'])

    def test_missing_or_changed_receipt_cannot_be_used_for_adjudication(self):
        p = self.prepare()
        kit.readback_record(self.root, p, 'first', 'predictions.json', 'reader')
        directory = kit.readback_directory(self.root, p, 'first')
        receipt_path = directory / 'predictions-receipt.json'
        receipt = kit.read_json(receipt_path)
        for replacement in (None, {**receipt, 'record_sha256': '0' * 64}):
            with self.subTest(replacement=replacement):
                if replacement is None: receipt_path.unlink()
                else: kit.atomic(receipt_path, kit.dump(replacement))
                with self.assertRaisesRegex(kit.KitError, 'receipt'):
                    kit.readback_record(self.root, p, 'first', 'judgment.json', 'judge', True)
                self.assertEqual(kit.readback_status(self.root, p, 'first')['status'], 'PENDING')
                self.assertFalse((directory / 'judgment.json').exists())
        kit.atomic(receipt_path, kit.dump(receipt))
        self.assertEqual(kit.readback_record(self.root, p, 'first', 'judgment.json', 'judge', True)['status'], 'PASS')

    def test_receipt_write_failure_rolls_back_prediction_and_preserves_draft(self):
        p = self.prepare()
        directory = kit.readback_directory(self.root, p, 'first')
        draft = (self.root / 'predictions.json').read_bytes()
        original_atomic = kit.atomic
        def failing(path, data):
            if path.name == 'predictions-receipt.json': raise OSError('simulated receipt storage failure')
            return original_atomic(path, data)
        with patch.object(kit, 'atomic', side_effect=failing):
            with self.assertRaises(OSError): kit.readback_record(self.root, p, 'first', 'predictions.json', 'reader')
        self.assertFalse((directory / 'predictions.json').exists())
        self.assertFalse((directory / 'predictions-receipt.json').exists())
        self.assertEqual((self.root / 'predictions.json').read_bytes(), draft)

    def test_status_rechecks_recorded_question_set_and_actual_reader_identity(self):
        p = self.prepare()
        directory = kit.readback_directory(self.root, p, 'first')
        opened = kit.read_json(directory / 'open.json')
        opened.update(schema_version=1, mode='separate-context-attested')
        kit.atomic(directory / 'open.json', kit.dump(opened))
        kit.readback_record(self.root, p, 'first', 'predictions.json', 'reader')
        kit.readback_record(self.root, p, 'first', 'judgment.json', 'judge', True)
        original = kit.read_json(directory / 'predictions.json')
        variants = [dict(original, reviewer='examiner'), dict(original, answers=[]),
                    dict(original, answers=[original['answers'][0], original['answers'][0]])]
        for variant in variants:
            with self.subTest(variant=variant):
                kit.atomic(directory / 'predictions.json', kit.dump(variant))
                judgment = kit.read_json(directory / 'judgment.json')
                judgment['predictions_sha256'] = kit.digest((directory / 'predictions.json').read_bytes())
                kit.atomic(directory / 'judgment.json', kit.dump(judgment))
                self.assertEqual(kit.readback_status(self.root, p, 'first')['status'], 'PENDING')

    def test_draft_paths_do_not_collide_with_recorded_stages(self):
        p = self.prepare()
        opened = kit.readback_open(self.root, p, 'draft-paths', 'questions.json', 'examiner')
        directory = kit.readback_directory(self.root, p, 'draft-paths')
        self.assertNotEqual(opened['prediction_draft'], str((directory / 'predictions.json').relative_to(self.root)))
        self.write(opened['prediction_draft'], (self.root / 'predictions.json').read_text())
        kit.readback_record(self.root, p, 'draft-paths', opened['prediction_draft'], 'reader')
        original = (directory / 'predictions.json').read_bytes()
        with self.assertRaisesRegex(kit.KitError, 'prediction-draft'):
            kit.readback_record(self.root, p, 'draft-paths', opened['prediction_draft'], 'reader')
        self.assertEqual((directory / 'predictions.json').read_bytes(), original)

    def test_invalid_verification_preflight_preserves_active_round(self):
        p = self.prepare()
        path = next(iter(kit.spec_hashes(self.root, p)))
        spec = (self.root / path).read_text()
        active = (self.root / '.ai/readback-active.json').read_bytes()
        self.write(path, spec + '\nVerification: source-reviewed\n')
        with self.assertRaisesRegex(kit.KitError, 'Verification before freezing'):
            kit.readback_open(self.root, p, 'invalid-format', 'questions.json', 'examiner')
        self.assertFalse(kit.readback_directory(self.root, p, 'invalid-format').exists())
        self.assertEqual((self.root / '.ai/readback-active.json').read_bytes(), active)
        self.write(path, spec + '\n```text\nVerification: illustrative-value\n```\nVerification: manual\n')
        self.assertEqual(kit.readback_open(self.root, p, 'valid-format', 'questions.json', 'examiner')['status'], 'PENDING')

    def test_genuine_contradiction_remains_fail_and_missing_judgment_receipt_pending(self):
        p = self.prepare()
        kit.readback_record(self.root, p, 'first', 'predictions.json', 'reader')
        judgment = kit.read_json(self.root / 'judgment.json')
        judgment['answers'][0].update(status='contradicted', observed='different source outcome')
        self.write('judgment.json', kit.dump(judgment))
        self.assertEqual(kit.readback_record(self.root, p, 'first', 'judgment.json', 'judge', True)['status'], 'FAIL')
        directory = kit.readback_directory(self.root, p, 'first')
        (directory / 'judgment-receipt.json').unlink()
        state = kit.readback_status(self.root, p, 'first')
        self.assertEqual(state['status'], 'PENDING')
        self.assertTrue(state['runs'][0]['prediction_frozen'])
        self.assertFalse(state['runs'][0]['adjudicated'])

    def test_receipts_detect_single_file_open_manifest_drift(self):
        p = self.prepare()
        kit.readback_record(self.root, p, 'first', 'predictions.json', 'reader')
        kit.readback_record(self.root, p, 'first', 'judgment.json', 'judge', True)
        directory = kit.readback_directory(self.root, p, 'first')
        opened = kit.read_json(directory / 'open.json')
        for change in ({'mode': 'separate-context-attested'}, {'examiner': 'different examiner'},
                       {'id': 'different-round'}, {'sources': {}}, {'specs': {}}):
            with self.subTest(change=change):
                kit.atomic(directory / 'open.json', kit.dump(dict(opened, **change)))
                state = kit.readback_status(self.root, p, 'first')
                self.assertEqual(state['status'], 'PENDING')
                self.assertFalse(state['runs'][0]['prediction_frozen'])
                self.assertEqual(state['runs'][0]['id'], 'first')
        kit.atomic(directory / 'open.json', kit.dump(opened))
        self.assertEqual(kit.readback_status(self.root, p, 'first')['status'], 'PASS')

    def test_verification_preflight_respects_long_fences_and_comments(self):
        p = self.prepare()
        path = next(iter(kit.spec_hashes(self.root, p)))
        spec = (self.root / path).read_text()
        examples = '\n~~~~markdown\n~~~\nVerification: example\n~~~\n~~~~\n<!-- editor note\nVerification: draft-note\n-->\n'
        self.write(path, spec + examples + 'Verification: manual\n')
        self.assertEqual(kit.readback_open(self.root, p, 'literal-example', 'questions.json', 'examiner')['status'], 'PENDING')
        self.write(path, spec + examples + 'Verification: invalid\n')
        with self.assertRaisesRegex(kit.KitError, 'Verification before freezing'):
            kit.readback_open(self.root, p, 'real-invalid', 'questions.json', 'examiner')
        tricky = '````text\n```\n<!-- literal comment\n````\nVerification: invalid\n'
        self.write(path, spec + '\n' + tricky)
        with self.assertRaisesRegex(kit.KitError, 'Verification before freezing'):
            kit.readback_open(self.root, p, 'after-code', 'questions.json', 'examiner')
        for index, prefix in enumerate(('Literal `<!--` in documentation.\n',
                                         '<!-- example\n```\nVerification: example\n-->\n')):
            self.write(path, prefix + spec + '\nVerification: invalid\n')
            if index == 0:
                self.assertEqual(len(kit.spec_records(prefix + spec, 'capability')), len(kit.spec_records(spec, 'capability')))
            with self.assertRaisesRegex(kit.KitError, 'Verification before freezing'):
                kit.readback_open(self.root, p, 'after-literal-' + str(index), 'questions.json', 'examiner')


class ReadbackBindingScopeTests(RepositoryCase):
    document = evidence_fixtures.EvidenceAuthoringTests.document
    frozen = evidence_fixtures.EvidenceAuthoringTests.frozen

    def prepare(self):
        p, data = behavior_fixtures.BehaviorQualityTests.prepare(self)
        self.write('localclock.py', 'def day():\n    return 7\n')
        p['source_paths'].append('localclock.py')
        data['sources'].append('localclock.py')
        self.configure(p, p['checks'])
        return p, data

    def test_unasked_independent_capability_stays_pending_without_expiring_valid_case(self):
        p, data = self.frozen()
        kit.behavior_bind_readback(self.root, p, self.document, 'round')
        self.assertEqual(kit.behavior_record(self.root, p, self.document, 'reviewer')['status'], 'PASS')
        mapping = {'capabilities': [
            {'id': 'send', 'kind': 'business', 'purpose': 'Send input', 'sources': ['app.py', 'transport.py'],
             'status': 'specified', 'requirements': ['REQ-SEND-001'], 'source_cases': [
                 {'id': 'offline', 'stimulus': 'send("offline")', 'path': 'transport.py', 'reference': 'transport.py:L2', 'source_outcome': False}]},
            {'id': 'day', 'kind': 'business', 'purpose': 'Return day', 'sources': ['localclock.py'],
             'status': 'pending', 'requirements': [], 'source_cases': [
                 {'id': 'day', 'stimulus': 'day()', 'path': 'localclock.py', 'reference': 'localclock.py:L1-L2', 'source_outcome': 7}]}]}
        self.write('docs/baseline/capabilities.json', kit.dump(mapping))
        kit.coverage_record(self.root, p, 'docs/baseline/capabilities.json', 'source examiner')
        overall = kit.readback_status(self.root, p, 'round')
        self.assertEqual(overall['status'], 'PENDING')
        self.assertEqual(overall['runs'][0]['status'], 'PASS')
        self.assertEqual(kit.behavior_bind_readback(self.root, p, self.document, 'round')['status'], 'PASS')
        result = kit.behavior_record(self.root, p, self.document, 'reviewer')
        self.assertNotIn('behavior-readback-binding-stale', {f['code'] for f in result['findings']})
        self.assertEqual(kit.onboarding_status(self.root, p)['source_cases']['status'], 'PENDING')
        self.write('localclock.py', 'def day():\n    return 8\n')
        with self.assertRaises(kit.KitError):
            kit.behavior_bind_readback(self.root, p, self.document, 'round')
