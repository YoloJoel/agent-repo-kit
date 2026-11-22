"""REQ-SOURCE-AUDIT-001: missing/stale/open semantic audit declarations cannot close onboarding."""
import copy
import json
import shutil
import subprocess
import sys

from agent_repo_kit import core as kit
from test_workflows import RepositoryCase


class SourceAuditTests(RepositoryCase):
    def prepare(self):
        self.write('app.py', 'def lookup(values, key):\n    return values[key]\n')
        p = self.initialize('existing')
        self.write('manual/current.md', '# Current behavior\nMissing keys raise KeyError without changing values.\n')
        source = [{'path': 'app.py', 'evidence': 'app.py:L1-L2', 'checked': 'Direct dictionary lookup; absent key raises KeyError before any write.'}]
        artifacts = [{'path': 'manual/current.md', 'checked': 'Checked existing-key result and missing-key error/no-write claim.'}]
        finding = {'id': 'AUD-001', 'issue': 'Generated description previously claimed None for a missing key.', 'evidence': 'app.py:L2', 'status': 'open'}
        report = {'review_mode': 'same-agent-separate-pass', 'passes': [
            {'kind': 'source-first', 'sources': source, 'artifacts': artifacts, 'findings': [finding]},
            {'kind': 'source-recheck', 'sources': copy.deepcopy(source), 'artifacts': copy.deepcopy(artifacts),
             'findings': [{**finding, 'status': 'fixed', 'resolution': 'Corrected to KeyError; reread direct indexing and checked no state mutation.'}]}]}
        return p, report

    def record(self, p, report):
        self.write('manual/audit.json', kit.dump(report))
        return kit.baseline_audit_record(self.root, p, 'manual/audit.json', ['app.py'], ['manual/current.md'], 'agent')

    def test_missing_or_only_one_source_pass_cannot_complete(self):
        p, report = self.prepare()
        self.assertEqual(kit.baseline_audit_status(self.root, p)['status'], 'PENDING')
        report['passes'].pop()
        with self.assertRaisesRegex(kit.KitError, 'source-recheck'):
            self.record(p, report)

    def test_dropped_findings_or_unreviewed_artifacts_are_rejected(self):
        p, report = self.prepare()
        report['passes'][1]['findings'] = []
        with self.assertRaisesRegex(kit.KitError, 'retain every'):
            self.record(p, report)
        p, report = self.prepare()
        report['passes'][1]['artifacts'] = []
        with self.assertRaisesRegex(kit.KitError, 'complete selected'):
            self.record(p, report)

    def test_open_findings_stay_pending_and_resolved_snapshot_is_immutable(self):
        p, report = self.prepare()
        report['passes'][1]['findings'][0]['status'] = 'open'
        self.assertEqual(self.record(p, report)['status'], 'PENDING')
        snapshots = {path: path.read_bytes() for path in (self.root / kit.evidence_root(p) / 'audits').rglob('*') if path.is_file()}
        report['passes'][1]['findings'][0]['status'] = 'fixed'
        result = self.record(p, report)
        self.assertEqual(result['status'], 'PASS')
        self.assertEqual(result['reports'][0]['review_mode'], 'same-agent-separate-pass')
        for path, content in snapshots.items():
            self.assertEqual(path.read_bytes(), content)
        self.assertIn('cannot prove', result['meaning'])

    def test_each_input_change_invalidates_the_record_and_recheck_restores_currency(self):
        p, report = self.prepare()
        self.record(p, report)
        for name in ('app.py', 'manual/current.md', 'manual/audit.json'):
            original = (self.root / name).read_bytes()
            (self.root / name).write_bytes(original + b'\n')
            result = kit.baseline_audit_status(self.root, p, 'manual/audit.json')
            self.assertEqual(result['status'], 'PENDING')
            self.assertIn(name, result['findings'][0]['changed'])
            (self.root / name).write_bytes(original)
        self.assertEqual(self.record(p, report)['status'], 'PASS')

    def test_invalid_source_evidence_or_empty_disposition_is_not_accepted(self):
        p, report = self.prepare()
        report['passes'][1]['sources'][0]['evidence'] = 'app.py:L99'
        with self.assertRaisesRegex(kit.KitError, 'source evidence'):
            self.record(p, report)
        p, report = self.prepare()
        report['passes'][1]['findings'][0]['resolution'] = ''
        with self.assertRaisesRegex(kit.KitError, 'resolution'):
            self.record(p, report)

    def test_new_recheck_findings_cannot_be_silently_closed_without_another_review(self):
        p, report = self.prepare()
        report['passes'][1]['findings'].append({**report['passes'][1]['findings'][0], 'id': 'AUD-002'})
        with self.assertRaisesRegex(kit.KitError, 'New recheck findings'):
            self.record(p, report)
        report['passes'][1]['findings'][1]['status'] = 'open'
        self.assertEqual(self.record(p, report)['status'], 'PENDING')

    def test_further_rechecks_preserve_discoveries_through_closure(self):
        p, report = self.prepare()
        second = report['passes'][1]
        new_issue = {'id': 'AUD-002', 'status': 'open', 'evidence': 'app.py:L2',
                     'issue': 'Missing-key case did not check that the mapping stays unchanged.'}
        second['findings'].append(new_issue)
        self.assertEqual(self.record(p, report)['reports'][0]['open_findings'], ['AUD-002'])
        shortened = copy.deepcopy(report)
        shortened['passes'][1]['findings'].pop()
        with self.assertRaisesRegex(kit.KitError, 'previously recorded open findings: AUD-002'):
            self.record(p, shortened)
        third = copy.deepcopy(second)
        report['passes'].append(third)
        third['findings'].pop()
        with self.assertRaisesRegex(kit.KitError, 'retain every'):
            self.record(p, report)
        third['findings'].append({**new_issue, 'status': 'fixed',
                                  'resolution': 'Reread direct indexing and verified no write on error.'})
        new_subject = {**new_issue, 'id': 'AUD-003', 'issue': 'Recheck the stored-key return value.'}
        third['findings'].append({**new_subject, 'status': 'rejected', 'resolution': 'Already correct.'})
        with self.assertRaisesRegex(kit.KitError, 'New recheck findings'):
            self.record(p, report)
        third['findings'][-1] = new_subject
        self.assertEqual(self.record(p, report)['reports'][0]['open_findings'], ['AUD-003'])
        fourth = copy.deepcopy(third)
        report['passes'].append(fourth)
        fourth['findings'][-1].update(status='rejected', resolution='Existing-key example returns its stored value.')
        result = self.record(p, report)
        self.assertEqual(result['status'], 'PASS')
        self.assertEqual(result['reports'][0]['pass_count'], 4)
        fourth['artifacts'] = []
        with self.assertRaisesRegex(kit.KitError, 'complete selected'):
            self.record(p, report)

    def test_clean_two_pass_vendored_cli_and_scoped_report_selection(self):
        p, report = self.prepare()
        for audit in report['passes']:
            audit['findings'] = []
        self.write('manual/audit.json', kit.dump(report))
        engine = str(self.root / 'hack/ai/ark.py')
        result = subprocess.run([sys.executable, engine, '--repo', str(self.root), 'baseline', 'audit-record', '--report', 'manual/audit.json', '--files', 'app.py', '--artifacts', 'manual/current.md', '--reviewer', 'agent'], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(json.loads(result.stdout)['status'], 'PASS')
        self.assertEqual(kit.baseline_audit_status(self.root, p, 'manual/absent.json')['status'], 'PENDING')

    def archive_audit(self, p, report):
        change = p['paths']['changes'] + '/preserve-lookup'
        path = change + '/review/source-audit.json'
        self.write(change + '/proposal.md', '## Why\nPreserve lookup behavior.\nKind: refactor\n')
        self.write(path, kit.dump(report))
        kit.baseline_audit_record(self.root, p, path, ['app.py'], ['manual/current.md'], 'agent')
        archived = self.root / p['paths']['changes'] / 'archive/2026-11-22-preserve-lookup'
        archived.parent.mkdir(parents=True, exist_ok=True)
        (self.root / change).rename(archived)
        return path, archived

    def test_closed_native_archive_is_history_and_does_not_stale_a_current_audit(self):
        p, report = self.prepare()
        path, archived = self.archive_audit(p, report)
        self.assertEqual(self.record(p, report)['status'], 'PASS')
        before = {f: f.read_bytes() for folder in (archived, self.root / kit.evidence_root(p))
                  for f in folder.rglob('*') if f.is_file()}
        ledger = self.root / p['paths']['baseline'] / 'audits.json'
        original_ledger = ledger.read_bytes()
        result = kit.baseline_audit_status(self.root, p)
        self.assertEqual(result['status'], 'PASS')
        self.assertEqual([r['report'] for r in result['reports']], ['manual/audit.json'])
        history, = result['historical_reports']
        self.assertEqual(history['report'], path)
        self.assertEqual(history['status'], 'HISTORICAL')
        self.assertEqual(history['archived_report'], (archived / 'review/source-audit.json').relative_to(self.root).as_posix())
        self.assertEqual(ledger.read_bytes(), original_ledger)
        self.assertTrue(all(f.read_bytes() == content for f, content in before.items()))
        self.write('app.py', 'def lookup(values, key):\n    return values.get(key)\n')
        stale = kit.baseline_audit_status(self.root, p)
        self.assertEqual(stale['status'], 'PENDING')
        self.assertEqual(stale['findings'][0]['path'], 'manual/audit.json')

    def test_history_alone_or_explicit_historical_selection_cannot_approve_current_inputs(self):
        p, report = self.prepare()
        p['paths']['changes'] = 'native/work'
        path, archived = self.archive_audit(p, report)
        result = kit.baseline_audit_status(self.root, p)
        self.assertEqual(result['status'], 'PENDING')
        self.assertEqual(result['findings'][0]['code'], 'source-audit-missing')
        self.assertEqual(len(result['historical_reports']), 1)
        explicit = kit.baseline_audit_status(self.root, p, path)
        self.assertEqual(explicit['status'], 'PENDING')
        self.assertEqual(explicit['findings'][0]['code'], 'source-audit-historical')
        self.assertEqual(explicit['reports'], [])

    def test_native_archive_cannot_hide_unresolved_source_findings(self):
        p, report = self.prepare()
        report['passes'][-1]['findings'][0]['status'] = 'open'
        path, archived = self.archive_audit(p, report)
        clean = copy.deepcopy(report)
        clean['passes'][-1]['findings'][0].update(status='fixed', resolution='Corrected the current claim.')
        self.record(p, clean)
        result = kit.baseline_audit_status(self.root, p)
        self.assertEqual(result['status'], 'PENDING')
        self.assertEqual(result['historical_reports'], [])
        self.assertTrue(any(f['code'] == 'source-audit-open' and f['path'] == path for f in result['findings']))
        self.assertTrue(any(r['open'] == ['AUD-001'] for r in result['rounds'] if r['report'] == path))

    def test_missing_modified_ambiguous_or_reused_archive_is_not_silently_retired(self):
        p, report = self.prepare()
        path, archived = self.archive_audit(p, report)
        self.record(p, report)
        moved = archived / 'review/source-audit.json'
        content = moved.read_bytes()
        for condition in ('missing', 'modified', 'ambiguous', 'active', 'not-native'):
            with self.subTest(condition=condition):
                duplicate = archived.parent / '2026-11-23-preserve-lookup'
                active = self.root / p['paths']['changes'] / 'preserve-lookup'
                proposal = archived / 'proposal.md'
                original_proposal = proposal.read_bytes()
                if condition == 'missing': moved.unlink()
                elif condition == 'modified': moved.write_bytes(content + b'\n')
                elif condition == 'ambiguous': shutil.copytree(archived, duplicate)
                elif condition == 'active': active.mkdir()
                else: proposal.unlink()
                result = kit.baseline_audit_status(self.root, p)
                self.assertEqual(result['status'], 'PENDING')
                self.assertEqual(result['historical_reports'], [])
                self.assertTrue(any(f['code'] == 'source-audit-stale' and f['path'] == path for f in result['findings']))
                moved.write_bytes(content)
                proposal.write_bytes(original_proposal)
                if duplicate.exists(): shutil.rmtree(duplicate)
                if active.exists(): active.rmdir()
