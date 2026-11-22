"""REQ-BEHAVIOR-VIEW-001: canonical observations and actual review boundaries."""
import copy
import html
import json
import subprocess
import sys
from agent_repo_kit import core as kit
from test_workflows import RepositoryCase
import test_behavior_quality as fixtures


class BehaviorViewTests(RepositoryCase):
    prepare = fixtures.BehaviorQualityTests.prepare
    record = fixtures.BehaviorQualityTests.record
    inventory = 'docs/baseline/behavior-inventory.json'

    def test_both_views_register_without_inventing_callers_or_case_execution(self):
        p, data = self.prepare()
        self.record(p, data)
        for kind in ('contract', 'cases'):
            output = 'docs/baseline/' + kind + '-view.md'
            kit.behavior_view(self.root, p, self.inventory, output, kind, write=True)
            text = (self.root / output).read_text()
            self.assertIn('transport.py:L1-L2', text)
            self.assertIn('current' if kind == 'contract' else 'Execution not assessed here', text)
            self.assertNotIn('PASS', text)
            self.assertNotIn('Approved', text)
            result = kit.knowledge_record(self.root, p, kind, output, data['sources'], 'reviewer')
            self.assertEqual(result['status'], 'PASS')
        self.assertEqual(kit.behavior_view_findings(self.root, p, {'docs/baseline/contract-view.md', 'docs/baseline/cases-view.md'}), [])

    def test_current_review_required_but_missing_assertions_are_not_waived(self):
        p, data = self.prepare()
        self.write(self.inventory, kit.dump(data))
        with self.assertRaisesRegex(kit.KitError, 'record the current'):
            kit.behavior_view(self.root, p, self.inventory, 'docs/baseline/view.md', 'contract', write=True)
        data['units'][0]['tests'] = []
        self.assertEqual(self.record(p, data)['status'], 'PENDING')
        kit.behavior_view(self.root, p, self.inventory, 'docs/baseline/view.md', 'contract', write=True)
        self.assertIn('No automated assertion mapped for', (self.root / 'docs/baseline/view.md').read_text())
        self.assertEqual(kit.behavior_status(self.root, p)['status'], 'PENDING')

    def test_canonical_change_reopens_view_and_refresh_preserves_surrounding_notes(self):
        p, data = self.prepare()
        self.record(p, data)
        output = 'docs/baseline/view.md'
        kit.behavior_view(self.root, p, self.inventory, output, 'contract', write=True)
        path = self.root / output
        path.write_text('Human preface.\n' + path.read_text() + '\nHuman follow-up.\n')
        data['units'][0]['reason'] = 'Keep the reviewed synchronous failure signal; no new delivery guarantee.'
        self.write(self.inventory, kit.dump(data))
        self.assertIn('behavior-view-stale', {f['code'] for f in kit.knowledge_link_findings(self.root, p)})
        before = path.read_bytes()
        with self.assertRaises(kit.KitError):
            kit.behavior_view(self.root, p, self.inventory, output, 'contract', write=True)
        self.assertEqual(before, path.read_bytes())
        self.record(p, data)
        kit.behavior_view(self.root, p, self.inventory, output, 'contract', write=True)
        self.assertTrue(path.read_text().startswith('Human preface.'))
        self.assertTrue(path.read_text().endswith('Human follow-up.\n'))
        self.assertEqual(kit.behavior_view_findings(self.root, p, {output}), [])

    def test_human_block_edits_and_unmanaged_documents_are_preserved(self):
        p, data = self.prepare()
        self.record(p, data)
        output = 'docs/baseline/native.md'
        path = self.write(output, '# Existing native contract\nHuman evidence and decisions.\n')
        original = path.read_bytes()
        with self.assertRaisesRegex(kit.KitError, 'human/native'):
            kit.behavior_view(self.root, p, self.inventory, output, 'contract', write=True)
        self.assertEqual(path.read_bytes(), original)
        output = 'docs/baseline/view.md'
        kit.behavior_view(self.root, p, self.inventory, output, 'contract', write=True)
        path = self.root / output
        path.write_text(path.read_text().replace('Observed outcome', 'Human correction'))
        original = path.read_bytes()
        with self.assertRaisesRegex(kit.KitError, 'Human edits'):
            kit.behavior_view(self.root, p, self.inventory, output, 'contract', write=True)
        self.assertEqual(path.read_bytes(), original)
        self.assertTrue(kit.behavior_view_findings(self.root, p, {output}))

    def test_source_specs_and_history_cannot_be_overwritten(self):
        p, data = self.prepare()
        self.record(p, data)
        for output in ('app.py', data['units'][0]['spec_path'], 'docs/baseline/raw/old.md'):
            with self.subTest(output=output), self.assertRaises(kit.KitError):
                kit.behavior_view(self.root, p, self.inventory, output, 'contract', write=True)

    def test_subset_and_unknown_selection_keep_actual_unit_scope(self):
        p, data = self.prepare()
        other = copy.deepcopy(data['units'][0])
        other.update(id='OBS-OTHER', disposition='baseline', requirement=None, owner='Transport effect observation')
        data['units'].append(other)
        self.record(p, data)
        result = kit.behavior_view(self.root, p, self.inventory, 'docs/baseline/view.md', 'contract', ['BEH-SEND-001'])
        self.assertNotIn('Transport effect observation', result['view'])
        self.assertFalse((self.root / 'docs/baseline/view.md').exists())
        with self.assertRaisesRegex(kit.KitError, 'missing units'):
            kit.behavior_view(self.root, p, self.inventory, 'docs/baseline/view.md', 'contract', ['missing'])

    def test_rendered_cells_keep_typed_values_and_safe_source_references(self):
        p, data = self.prepare()
        data['units'][0]['condition'] = '<script>x</script>|_edge_'
        data['units'][0]['acceptance_cases'][0].update(expected='false', source_outcome='false')
        view = kit.behavior_view_block(p, data, self.inventory, 'cases', [])
        self.assertNotIn('<script>', view)
        self.assertIn('&#124;', view)
        self.assertIn('&quot;false&quot;', view)
        self.assertTrue(kit.source_reference_valid('module&#95;one.py:L1', 'module_one.py', b'value=1\n'))
        self.assertIn('tests/test_send.py:L2-L4', html.unescape(view))

    def test_vendored_view_command_writes_current_artifact_without_registration(self):
        p, data = self.prepare()
        self.record(p, data)
        output = 'docs/baseline/view.md'
        result = subprocess.run([sys.executable, str(self.root / 'hack/ai/ark.py'), '--repo', str(self.root), 'baseline',
                                 'behavior-view', '--document', self.inventory, '--output', output,
                                 '--kind', 'cases', '--write'], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)['written'])
        self.assertEqual(kit.behavior_view_findings(self.root, p, {output}), [])
        registry = kit.read_json(self.root / 'docs/baseline/knowledge.json', {'documents': {}})
        self.assertNotIn(output, registry['documents'])

    def test_fenced_examples_are_not_current_derived_views(self):
        p, data = self.prepare()
        block = kit.behavior_view_block(p, data, self.inventory, 'contract', [])
        path = 'docs/baseline/examples.md'
        self.write(path, 'Example only.\n```md\n' + block.replace('Observed outcome', 'Changed example') + '\n```\n')
        self.assertEqual(kit.behavior_view_findings(self.root, p, {path}), [])
