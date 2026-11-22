"""Generic regressions derived from a real post-Skill acceptance report.

These public disposable cases reproduce failure classes, not private source behavior.
"""
import copy
from agent_repo_kit import core as kit
from test_workflows import RepositoryCase
import test_behavior_quality as behavior_fixtures


class DeliveryFeedbackTests(RepositoryCase):
    def test_current_links_detect_missing_targets_without_auditing_raw_history(self):
        p = self.initialize()
        self.write('docs/baseline/notes.md', '[valid](<nested/existing file.md>)\n'
                   '[missing](nested/absent.md)\n[external](https://example.invalid/doc)\n'
                   '[local](#heading)\n```md\n[example](not-created.md)\n```\n'
                   '[ref]: nested/absent-ref.md\n')
        self.write('docs/baseline/nested/existing file.md', '# Existing\n')
        self.write('docs/baseline/raw/old.md', '[historic](removed.md)\n')
        issues = kit.knowledge_link_findings(self.root, p)
        self.assertEqual({x['target'] for x in issues}, {'nested/absent.md', 'nested/absent-ref.md'})
        self.assertEqual(kit.onboarding_status(self.root, p)['artifact_link_status'], 'PENDING')

    def test_narrow_source_roots_do_not_hide_migrations_and_build_inputs(self):
        self.write('src/app.py', 'value = 1\n')
        self.write('migrations/001.sql', 'ALTER TABLE items ADD COLUMN active BOOLEAN;\n')
        self.write('deploy/launch.sh', 'exec ./service --mode edge\n')
        p = self.initialize()
        p['source_paths'] = ['src']
        self.configure(p, [])
        issues = kit.source_scope_findings(self.root, p)
        self.assertTrue({'migrations/001.sql', 'deploy/launch.sh'} <= set(issues[0]['paths']))
        self.assertTrue(kit.discovery_scan(self.root, p)['scope_findings'])
        self.assertIn('capability-source-roots-narrowed', {x['code'] for x in kit.coverage_status(self.root, p)['findings']})

    def test_native_discovery_keeps_effects_and_definitions_distinct(self):
        self.write('src/relay.c', '#define UNUSED_POOL 500\n#ifdef EDGE_MODE\n'
                   'void start(void) { SubscribeTopic(topic); AuditEvent(event); }\n#endif\n')
        p = self.initialize()
        kinds = {x['kind'] for x in kit.discovery_scan(self.root, p)['candidates'] if x['path'] == 'src/relay.c'}
        self.assertTrue({'build-selection', 'definition-needs-consumer', 'registration-or-effect'} <= kinds)

    def test_native_assertion_prefix_and_identifier_substring_are_not_evidence(self):
        text = 'EXPECT_EQ(actual, 7);\nMY_EXPECT_EQ(actual, 7);\n'
        self.write('tests/check.cpp', text)
        evidence = {'path': 'tests/check.cpp', 'reference': 'tests/check.cpp:L1-L2',
                    'role': 'assertion', 'explains': 'Verify the returned integer.',
                    'input': 'lookup()', 'expected': '7', 'detects': 'A different value fails.'}
        for fragment in ('EXPECT_EQ(actual,', 'EXPECT_EQ(actual, 7'):
            self.assertFalse(kit.behavior_assertion_valid(self.root, {**evidence, 'assertion': fragment}))
        self.assertTrue(kit.behavior_assertion_valid(self.root, {**evidence, 'assertion': 'EXPECT_EQ(actual, 7);'}))
        self.assertFalse(kit.behavior_assertion_valid(self.root, {**evidence, 'reference': 'tests/check.cpp:L2',
                                                                'assertion': 'EXPECT_EQ(actual, 7);'}))

    def test_suppressed_junit_cases_and_empty_ctest_wrappers_are_not_passes(self):
        path = self.write('reports/cases.xml', '<testsuite>'
                          '<testcase classname="Suite" name="Disabled" status="notrun" result="suppressed"/>'
                          '<testcase name="filtered-target"><system-out>[==========] Running 0 tests from 0 test suites.</system-out></testcase>'
                          '<testcase name="real-case" status="run" result="completed"/>'
                          '<testcase name="failed" status="notrun"><failure/></testcase>'
                          '</testsuite>')
        cases = {x['id']: x['status'] for x in kit.execution_cases(path, 'junit', 'run')}
        self.assertEqual(cases, {'Suite::Disabled': 'NOT_RUN', 'filtered-target': 'NOT_RUN',
                                 'real-case': 'PASS', 'failed': 'FAIL'})

    def test_zero_selection_cannot_be_a_successful_behavior_command(self):
        self.initialize()
        run_dir = self.root / '.ai/runtime/runs/empty-filter'
        run_dir.mkdir(parents=True)
        check = {'name': 'native-filter', 'argv': ['{python}', '-c',
                 'print("[==========] Running 0 tests from 0 test suites.")']}
        result = kit.run_check(self.root, check, run_dir)
        self.assertEqual(result['command_status'], 'PASS')
        self.assertEqual(result['status'], 'PENDING')
        self.assertTrue(result['empty_test_selection'])
        check['argv'][-1] = 'print("build completed")'
        self.assertEqual(kit.run_check(self.root, check, run_dir)['status'], 'PASS')


class CrossArtifactFactsTests(RepositoryCase):
    prepare = behavior_fixtures.BehaviorQualityTests.prepare
    record = behavior_fixtures.BehaviorQualityTests.record

    def test_verified_baseline_and_spec_facts_cannot_disagree(self):
        p, data = self.prepare()
        observation = copy.deepcopy(data['units'][0])
        observation.update(id='OBS-OTHER', disposition='baseline', requirement=None)
        observation['contract_facts'][0]['value'] = 4
        data['units'].append(observation)
        result = self.record(p, data)
        self.assertIn('behavior-contract-conflict', {x['code'] for x in result['findings']})
        self.assertEqual(result['status'], 'FAIL')
        observation['contract_facts'][0]['condition'] = 'separate optional mode'
        result = self.record(p, data)
        self.assertNotIn('behavior-contract-conflict', {x['code'] for x in result['findings']})

    def test_old_surface_maps_remain_readable_but_omit_operational_scope(self):
        p, data = self.prepare()
        for name in ('operations', 'observability', 'build'):
            del data['surfaces'][name]
        result = self.record(p, data)
        issues = [x for x in result['findings'] if x['code'] == 'behavior-surface-unreviewed']
        self.assertEqual(len(issues), 3)
        self.assertEqual(result['status'], 'PENDING')
