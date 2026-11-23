"""A source-free frozen packet explains its own draft protocol without supplying answers."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from agent_repo_kit import core as kit
from test_workflows import RepositoryCase
import test_behavior_quality as behavior_fixtures


class ReaderResponseContractTests(RepositoryCase):
    spec = 'openspec/specs/input/spec.md'
    source = 'logic.py'

    def prepare(self, identity='first', mode='separate-context-attested'):
        self.write(self.source, '# SOURCE_CANARY_NOT_READER_CONTEXT\n'
                   'def inspect_input(value):\n    if value is None:\n'
                   '        return {"accepted": False, "retry_after": None}\n    return value\n')
        p = self.initialize('existing')
        p['source_paths'] = [self.source]
        self.configure(p, [])
        self.write('tests/test_private.py', '# TEST_CANARY_NOT_READER_CONTEXT\n')
        self.write(self.spec, '# Input\n## Requirements\n### Requirement: REQ-INPUT-001 Inspect input\n'
                   'Baseline: docs/baseline/PRIVATE_BASELINE_CANARY.md\n'
                   'Verification: automated\nThe inspector SHALL reject absent input without a retry delay.\n'
                   '#### Scenario: Missing input\n- WHEN value is absent\n'
                   '  and no replacement value was supplied\n'
                   '| Condition | Selection |\n| --- | --- |\n| value absent | reject |\n'
                   '- THEN result is {"accepted":false,"retry_after":null}\n')
        self.write('docs/baseline/capabilities.json', kit.dump({'capabilities': [
            {'id': 'input', 'kind': 'business', 'status': 'pending', 'purpose': 'Inspect input.',
             'sources': [self.source], 'requirements': [], 'source_cases': [
                 {'id': 'absent', 'stimulus': 'inspect_input(None)', 'path': self.source,
                  'reference': self.source + ':L2-L4', 'source_outcome': {'accepted': False, 'retry_after': None}}],
             'human_review_note': 'EXAMINER_CANARY_NOT_READER_CONTEXT'}]}))
        kit.coverage_record(self.root, p, 'docs/baseline/capabilities.json', 'source-observer')
        self.write('extra-questions.json', kit.dump({'questions': [{'id': 'busy', 'stimulus': 'inspect_input during overload'}]}))
        questions = kit.readback_questions(self.root, p, 'extra-questions.json')
        self.write('questions.json', kit.dump(questions))
        opened = kit.readback_open(self.root, p, identity, 'questions.json', 'examiner', mode)
        reader = kit.read_json(self.root / opened['reader'])
        return p, opened, reader

    def draft(self, reader, selector=True):
        entry = reader['response_contract']['selector_catalog'][0]
        premise = {'path': entry['path'], 'requirement': entry['requirement'], 'scenario': entry['scenarios'][0]}
        if not selector:
            premise = {'path': entry['path'], 'quote': reader['specs'][entry['path']]}
        return {'answers': [
            {'id': reader['questions'][0]['id'], 'status': 'predicted',
             'expected': {'accepted': False, 'retry_after': None}, 'premises': [premise]},
            {'id': reader['questions'][1]['id'], 'status': 'ambiguous',
             'missing': 'The frozen Spec does not select an outcome during overload.'}]}

    def test_declared_fields_validate_both_stages_before_freezing(self):
        p, _, _ = self.prepare()
        document = kit.read_json(self.root / 'questions.json')
        question = document['questions'][0]
        question['outcome_fields'] = ['accepted', 'retry_after']
        document['questions'][1]['outcome_fields'] = ['busy']
        self.write('fields.json', kit.dump(document))
        opened = kit.readback_open(self.root, p, 'fields', 'fields.json', 'examiner')
        reader = kit.read_json(self.root / opened['reader'])
        self.assertEqual(reader['questions'], document['questions'])
        draft = self.draft(reader)
        answer = draft['answers'][0]
        answer['expected'] = {'accept': False, 'retry_after': None}
        self.write('prediction.json', kit.dump(draft))
        directory = kit.readback_directory(self.root, p, 'fields')
        with self.assertRaisesRegex(kit.KitError, 'expected: missing fields.*accepted.*extra fields.*accept'):
            kit.readback_record(self.root, p, 'fields', 'prediction.json', 'reader')
        self.assertFalse((directory / 'predictions-receipt.json').exists())
        answer['expected'] = {'accepted': False, 'retry_after': None}
        self.write('prediction.json', kit.dump(draft))
        kit.readback_record(self.root, p, 'fields', 'prediction.json', 'reader')
        judged = {'id': question['id'], 'status': 'contradicted', 'reason': 'Observed acceptance.',
                  'evidence': [{'path': self.source, 'reference': self.source + ':L2-L4',
                                'role': 'effect', 'explains': 'Observed return at the source anchor.'}]}
        rows = [judged, {'id': 'busy', 'status': 'source-unknown', 'reason': 'Unavailable.'}]
        judged['observed'] = {'accept': True, 'retry_after': None}
        self.write('judge.json', kit.dump({'answers': rows}))
        with self.assertRaisesRegex(kit.KitError, 'observed: missing fields.*accepted'):
            kit.readback_record(self.root, p, 'fields', 'judge.json', 'judge', True)
        self.assertFalse((directory / 'judgment-receipt.json').exists())
        judged['observed'] = {'accepted': True, 'retry_after': None}
        self.write('judge.json', kit.dump({'answers': rows}))
        self.assertEqual(kit.readback_record(self.root, p, 'fields', 'judge.json', 'judge', True)['status'], 'FAIL')

    def test_outcome_field_declarations_accept_names_only(self):
        p, _, _ = self.prepare()
        question = {'id': 'extra', 'stimulus': 'call twice', 'outcome_fields': ['return', 'calls']}
        self.write('extra.json', kit.dump({'questions': [question]}))
        self.assertIn(question, kit.readback_questions(self.root, p, 'extra.json')['questions'])
        for invalid in ([], ['return', 'return'], [' '], [None], {'return': 7}, None):
            question['outcome_fields'] = invalid
            self.write('extra.json', kit.dump({'questions': [question]}))
            with self.subTest(invalid=invalid), self.assertRaisesRegex(kit.KitError, 'outcome_fields'):
                kit.readback_open(self.root, p, 'invalid', 'extra.json', 'examiner', allow_partial=True)
            self.assertFalse(kit.readback_directory(self.root, p, 'invalid').exists())

    def test_fresh_consumer_uses_only_packet_to_write_predicted_and_ambiguous_envelope(self):
        p, opened, reader = self.prepare()
        # This separate process receives only a copied reader.json, no repository path or toolkit import.
        # It exercises protocol usability, not proof of isolation from a filesystem-capable writer.
        consumer = '''import json
from pathlib import Path
packet = json.loads(Path("reader.json").read_text())
contract = packet["response_contract"]
schema = contract["draft_schema"]
variants = {variant["properties"]["status"]["const"]: variant
            for variant in schema["properties"]["answers"]["items"]["oneOf"]}
entry = contract["selector_catalog"][0]
text = packet["specs"][entry["path"]]
value = json.loads(text.split("- THEN result is ", 1)[1].splitlines()[0])
predicted = {"id": packet["questions"][0]["id"], "status": "predicted", "expected": value,
             "premises": [{"path": entry["path"], "requirement": entry["requirement"], "scenario": entry["scenarios"][0]}]}
ambiguous = {"id": packet["questions"][1]["id"], "status": "ambiguous",
             "missing": "The frozen Spec does not select an outcome during overload."}
assert set(predicted) == set(variants["predicted"]["required"])
assert set(ambiguous) == set(variants["ambiguous"]["required"])
Path(contract["handoff"]["draft_filename"]).write_text(json.dumps({"answers": [predicted, ambiguous]}))
'''
        with tempfile.TemporaryDirectory() as folder:
            isolated = Path(folder)
            (isolated / 'reader.json').write_text(kit.dump(reader))
            run = subprocess.run([sys.executable, '-I', '-c', consumer], cwd=isolated, capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(sorted(path.name for path in isolated.iterdir()), ['prediction-draft.json', 'reader.json'])
            self.write(opened['prediction_draft'], (isolated / 'prediction-draft.json').read_text())
        draft = (self.root / opened['prediction_draft']).read_bytes()
        result = kit.readback_record(self.root, p, 'first', opened['prediction_draft'], 'actual-independent-reader')
        directory = kit.readback_directory(self.root, p, 'first')
        prediction = kit.read_json(directory / 'predictions.json')
        self.assertEqual(prediction['reviewer'], 'actual-independent-reader')
        self.assertEqual(prediction['answers'][0]['expected'], {'accepted': False, 'retry_after': None})
        self.assertEqual(prediction['answers'][1]['status'], 'ambiguous')
        self.assertNotIn('expected', prediction['answers'][1])
        self.assertEqual((self.root / opened['prediction_draft']).read_bytes(), draft)
        quotes = ''.join(premise['quote'] for premise in prediction['answers'][0]['premises'])
        self.assertIn('and no replacement value was supplied', quotes)
        self.assertIn('| value absent | reject |', quotes)
        self.assertIn('The inspector SHALL reject absent input without a retry delay.', quotes)
        self.assertEqual(result['status'], 'PENDING')
        self.assertTrue(result['runs'][0]['prediction_frozen'])
        self.assertFalse(result['runs'][0]['adjudicated'])

    def test_exact_quote_and_whole_requirement_options_use_frozen_text(self):
        p, opened, reader = self.prepare()
        original_reader = (self.root / opened['reader']).read_bytes()
        for identity, quote_mode in (('literal', True), ('whole', False)):
            round_open = kit.readback_open(self.root, p, identity, 'questions.json', 'examiner')
            draft = self.draft(reader, selector=not quote_mode)
            if not quote_mode: draft['answers'][0]['premises'][0].pop('scenario')
            self.write(round_open['prediction_draft'], kit.dump(draft))
            kit.readback_record(self.root, p, identity, round_open['prediction_draft'], 'reader')
            prediction = kit.read_json(kit.readback_directory(self.root, p, identity) / 'predictions.json')
            self.assertIn('#### Scenario: Missing input', prediction['answers'][0]['premises'][0]['quote'])
        self.assertEqual((self.root / opened['reader']).read_bytes(), original_reader)

    def test_unsupported_guesses_missing_fields_and_invalid_selectors_fail_without_freezing(self):
        p, opened, reader = self.prepare()
        original = self.draft(reader)
        invalid = []
        for omitted in ('expected', 'premises'):
            draft = copy.deepcopy(original)
            draft['answers'][0].pop(omitted)
            invalid.append(draft)
        for changes in ({'path': self.source}, {'requirement': 'REQ-INVENTED-001'}, {'scenario': 'Invented scenario'},
                        {'quote': 'An override is not a selector'}):
            draft = copy.deepcopy(original)
            draft['answers'][0]['premises'][0].update(changes)
            invalid.append(draft)
        draft = copy.deepcopy(original)
        draft['answers'][0]['premises'] *= 2
        invalid.append(draft)
        draft = copy.deepcopy(original)
        draft['answers'][0]['premises'] = [{'path': self.spec, 'quote': 'A plausible rule absent from the Spec.'}]
        invalid.append(draft)
        draft = copy.deepcopy(original)
        draft['answers'][1]['missing'] = ''
        invalid.append(draft)
        for extra in ({'expected': None}, {'premises': []}):
            draft = copy.deepcopy(original)
            draft['answers'][1].update(extra)
            invalid.append(draft)
        draft = copy.deepcopy(original)
        draft['answers'][0]['status'] = 'source-unknown'
        invalid.append(draft)
        invalid.append({'answers': original['answers'][:1]})
        invalid.append(original['answers'])
        directory = kit.readback_directory(self.root, p, 'first')
        for draft in invalid:
            with self.subTest(draft=draft):
                self.write(opened['prediction_draft'], kit.dump(draft))
                with self.assertRaises(kit.KitError):
                    kit.readback_record(self.root, p, 'first', opened['prediction_draft'], 'reader')
                self.assertFalse((directory / 'predictions.json').exists())
                self.assertFalse((directory / 'predictions-receipt.json').exists())

    def test_valid_selector_never_approves_a_wrong_prediction(self):
        p, opened, reader = self.prepare()
        draft = self.draft(reader)
        draft['answers'][0]['expected'] = {'accepted': True, 'retry_after': None}
        self.write(opened['prediction_draft'], kit.dump(draft))
        self.assertEqual(kit.readback_record(self.root, p, 'first', opened['prediction_draft'], 'reader')['status'], 'PENDING')
        judgment = {'answers': [
            {'id': reader['questions'][0]['id'], 'status': 'entailed', 'observed': {'accepted': False, 'retry_after': None},
             'reason': 'Actual absent-input outcome rejects the value.',
             'evidence': [{'path': self.source, 'reference': self.source + ':L3-L4', 'role': 'branch', 'explains': 'Absent input returns accepted false.'}]},
            {'id': reader['questions'][1]['id'], 'status': 'source-unknown', 'reason': 'Overload behavior is not established.'}]}
        self.write(opened['judgment_draft'], kit.dump(judgment))
        with self.assertRaisesRegex(kit.KitError, 'cannot be adjudicated entailed'):
            kit.readback_record(self.root, p, 'first', opened['judgment_draft'], 'judge', True)
        judgment['answers'][0]['status'] = 'contradicted'
        self.write(opened['judgment_draft'], kit.dump(judgment))
        self.assertEqual(kit.readback_record(self.root, p, 'first', opened['judgment_draft'], 'judge', True)['status'], 'FAIL')

    def test_packet_has_no_source_or_examiner_payload_and_metadata_proves_no_isolation(self):
        p, opened, reader = self.prepare()
        frozen = kit.dump(reader)
        for secret in ('SOURCE_CANARY_NOT_READER_CONTEXT', 'TEST_CANARY_NOT_READER_CONTEXT',
                       'PRIVATE_BASELINE_CANARY', 'EXAMINER_CANARY_NOT_READER_CONTEXT', self.source + ':L',
                       'source_outcome', 'source-observer'):
            self.assertNotIn(secret, frozen)
        self.assertEqual(set(reader), {'schema_version', 'questions', 'specs', 'response_contract'})
        contract = reader['response_contract']
        self.assertNotIn('answers', contract)
        self.assertNotIn('question', contract['selector_catalog'][0])
        self.assertIn('do not prove context isolation', contract['independence_limit'])
        self.assertIn('draft only', contract['handoff']['reader_action'])
        draft = self.draft(reader)
        draft['source_observer'] = {'independent': True, 'model': 'claimed-reader'}
        self.write(opened['prediction_draft'], kit.dump(draft))
        with self.assertRaisesRegex(kit.KitError, 'distinct reader identity'):
            kit.readback_record(self.root, p, 'first', opened['prediction_draft'], 'examiner')
        self.assertFalse((kit.readback_directory(self.root, p, 'first') / 'predictions.json').exists())

    def test_catalog_keeps_canonical_native_titles_and_does_not_offer_nonunique_selectors(self):
        text = ('## Requirements\n### Requirement: Emit `value` <!-- REQ-HIDDEN-001 -->\nThe emitter SHALL emit the value.\n'
                '#### Scenario: `value()` succeeds\n- WHEN called\n- THEN emit the value\n'
                '#### Scenario: Duplicate\n- WHEN one\n- THEN one\n'
                '#### Scenario: Duplicate\n- WHEN two\n- THEN two\n'
                '### Requirement: REQ-DUP-001 First\nOne.\n### Requirement: REQ-DUP-001 Second\nTwo.\n'
                '## REMOVED Requirements\n### Requirement: REQ-OLD-001 Old\nOld.\n')
        specs = {'openspec/specs/native/spec.md': text}
        contract = kit.readback_response_contract(specs)
        self.assertEqual(contract['selector_catalog'], [{'path': 'openspec/specs/native/spec.md',
                         'requirement': 'native::Emit `value`', 'scenarios': ['`value()` succeeds']}])
        packet = {'questions': [{'id': 'q', 'stimulus': 'call'}], 'specs': specs}
        entry = contract['selector_catalog'][0]
        row = {'id': 'q', 'status': 'predicted', 'expected': None,
               'premises': [{'path': entry['path'], 'requirement': entry['requirement'], 'scenario': entry['scenarios'][0]}]}
        expanded = kit.readback_expand_premises(packet, [row])
        kit.readback_prediction_rows(packet, expanded)
        self.assertIn('#### Scenario: `value()` succeeds', expanded[0]['premises'][1]['quote'])

    def test_legacy_reader_without_protocol_and_its_receipt_remain_unchanged(self):
        p, opened, reader = self.prepare(mode='same-agent-separate-pass')
        directory = kit.readback_directory(self.root, p, 'first')
        legacy = {key: value for key, value in reader.items() if key != 'response_contract'}
        kit.atomic(directory / 'reader.json', kit.dump(legacy))
        manifest = kit.read_json(directory / 'open.json')
        manifest['reader_sha256'] = kit.digest((directory / 'reader.json').read_bytes())
        kit.atomic(directory / 'open.json', kit.dump(manifest))
        self.write(opened['prediction_draft'], kit.dump(self.draft(reader)))
        kit.readback_record(self.root, p, 'first', opened['prediction_draft'], 'legacy-reader')
        saved = {path.name: path.read_bytes() for path in directory.iterdir() if path.is_file()}
        kit.readback_open(self.root, p, 'new', 'questions.json', 'examiner')
        state = kit.readback_status(self.root, p, 'first')
        self.assertTrue(state['runs'][0]['prediction_frozen'])
        self.assertEqual(saved, {path.name: path.read_bytes() for path in directory.iterdir() if path.is_file()})
        self.assertIn('response_contract', kit.read_json(kit.readback_directory(self.root, p, 'new') / 'reader.json'))

    def test_new_lowercase_baseline_filter_survives_prediction_judgment_and_binding(self):
        p, data = behavior_fixtures.BehaviorQualityTests.prepare(self)
        unit = data['units'][0]
        spec = self.root / unit['spec_path']
        text = spec.read_text().replace('Verification:', 'baseline: docs/baseline/LOWER_PRIVATE_CANARY.md\nVerification:')
        text = text.replace('- THEN return false', 'BASELINE: docs/baseline/UPPER_PRIVATE_CANARY.md\n- THEN return false')
        spec.write_text(text)
        self.write('questions.json', kit.dump({'questions': [{'id': 'offline', 'stimulus': 'send("offline")'}]}))
        opened = kit.readback_open(self.root, p, 'case-folded', 'questions.json', 'examiner')
        reader = kit.read_json(self.root / opened['reader'])
        self.assertNotIn('PRIVATE_CANARY', kit.dump(reader))
        self.write(opened['prediction_draft'], kit.dump({'answers': [
            {'id': 'offline', 'status': 'predicted', 'expected': False,
             'premises': [{'path': unit['spec_path'], 'requirement': unit['requirement']}]}]}))
        kit.readback_record(self.root, p, 'case-folded', opened['prediction_draft'], 'reader')
        self.write(opened['judgment_draft'], kit.dump({'answers': [
            {'id': 'offline', 'status': 'entailed', 'observed': False, 'reason': 'Offline branch returns false.',
             'evidence': [unit['evidence'][-1]]}]}))
        self.assertEqual(kit.readback_record(self.root, p, 'case-folded', opened['judgment_draft'], 'judge', True)['status'], 'PASS')
        unit.pop('acceptance_cases')
        unit['readback_bindings'] = [{'question': 'offline', 'scenarios': ['Failure']}]
        document = 'docs/baseline/behavior-inventory.json'
        self.write(document, kit.dump(data))
        kit.behavior_bind_readback(self.root, p, document, 'case-folded')
        self.assertEqual(kit.behavior_record(self.root, p, document, 'reviewer')['status'], 'PASS')

    def test_contractless_legacy_ambiguous_payload_keeps_its_original_protocol(self):
        p, opened, reader = self.prepare(mode='same-agent-separate-pass')
        directory = kit.readback_directory(self.root, p, 'first')
        reader.pop('response_contract')
        kit.atomic(directory / 'reader.json', kit.dump(reader))
        manifest = kit.read_json(directory / 'open.json')
        manifest['reader_sha256'] = kit.digest((directory / 'reader.json').read_bytes())
        kit.atomic(directory / 'open.json', kit.dump(manifest))
        draft = {'answers': [{'id': question['id'], 'status': 'ambiguous', 'missing': 'Legacy unresolved premise.',
                              'expected': None, 'premises': []} for question in reader['questions']]}
        self.write(opened['prediction_draft'], kit.dump(draft))
        state = kit.readback_record(self.root, p, 'first', opened['prediction_draft'], 'reader')
        self.assertEqual(state['status'], 'PENDING')
        self.assertTrue(state['runs'][0]['prediction_frozen'])

    def test_protocol_is_deterministic_and_does_not_bind_reader_input_to_round_identity(self):
        p, opened, _ = self.prepare()
        second = kit.readback_open(self.root, p, 'second', 'questions.json', 'different-examiner')
        self.assertEqual((self.root / opened['reader']).read_bytes(), (self.root / second['reader']).read_bytes())
