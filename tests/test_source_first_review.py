"""Synthetic source-first review fixtures, not a live-model quality benchmark."""
import json
import subprocess
import sys
from unittest.mock import patch

from agent_repo_kit import core as kit
from test_workflows import RepositoryCase


class SourceFirstReviewTests(RepositoryCase):
    def prepare(self):
        self.write('app.py', 'def dispatch(value):\n    if value is None:\n        return False\n    return value\n')
        self.write('worker.py', 'def observe(value):\n    return value\n')
        p = self.initialize('existing')
        p['source_paths'] = ['app.py', 'worker.py']
        self.configure(p, [])
        caps = [
            {'id': 'alpha','kind':'business','status':'pending','purpose':'Dispatch supplied values.',
             'sources':['app.py'],'requirements':[]},
            {'id':'beta','kind':'business','status':'pending','purpose':'Observe dispatched values.',
             'sources':['worker.py'],'requirements':[]}]
        self.write('docs/baseline/native-capabilities.json',kit.dump({'capabilities':caps}))
        kit.coverage_record(self.root,p,'docs/baseline/native-capabilities.json','source examiner')
        return p, caps

    def test_late_failure_and_cross_module_cues_precede_normal_only_spec(self):
        p, _ = self.prepare()
        self.write('app.py', 'from worker import observe\n' + '\n'*40 +
                   'def dispatch(value):\n    if value is None:\n        return False\n'
                   '    if value == 0:\n        return observe(value)\n    return value\n')
        self.write('worker.py', 'def observe(value):\n    raise ValueError("zero")\n')
        self.write('openspec/specs/alpha/spec.md', '# Alpha\n## Requirements\n### Requirement: REQ-ALPHA-001 Dispatch\n'
                   'Dispatcher SHALL return ordinary values.\n#### Scenario: Normal\n- WHEN supplied a nonzero value\n- THEN return it\n')
        packet = kit.baseline_work_packet(self.root, p, 'alpha', max_excerpts=4)
        review = packet['context']['source_review']
        self.assertEqual(review['semantic_completeness'], 'NOT_ASSESSED')
        self.assertTrue(any(c['kind']=='condition-false' and c['line']==45 for c in review['cues']))
        self.assertTrue(any(e['producer']=='worker.py' for e in review['cross_source_edges']))
        self.assertTrue(any('value == 0' in x['text'] for x in packet['context']['excerpts']))
        self.assertTrue(any(c['kind']=='return' and c['line']==46 and c['path']=='app.py' for c in review['cues']))
        probe = subprocess.run([sys.executable,'-B','-c',
                                'from app import dispatch; assert dispatch(None) is False; assert dispatch(2)==2; dispatch(0)'],
                               cwd=self.root,capture_output=True,text=True)
        self.assertNotEqual(probe.returncode,0)
        self.assertIn('ValueError: zero',probe.stderr)
        challenge=kit.baseline_challenge_packet(self.root,p,'alpha')
        self.assertEqual(challenge['status'],'READY')
        self.assertTrue(any(x['path']=='worker.py' and 'raise ValueError' in x['text'] for x in challenge['source_context']['excerpts']))
        self.assertEqual(challenge['inputs']['sources']['worker.py'],kit.digest((self.root/'worker.py').read_bytes()))
        self.assertTrue(all('source_outcome' not in x for x in challenge['stimuli']))
        self.assertTrue(any(c['kind']=='exception' and c['path']=='worker.py' for c in challenge['source_context']['source_review']['cues']))
        small=kit.baseline_challenge_packet(self.root,p,'alpha',max_source_bytes=4,max_excerpts=1)
        self.assertEqual(small['status'],'PENDING')
        self.assertEqual(small['source_context']['source_review']['cross_source_review'],'PENDING')
        self.assertEqual(small['source_context']['packaging']['missing_source_paths'], ['app.py','worker.py'])
        one=kit.baseline_challenge_packet(self.root,p,'alpha',max_excerpts=1)
        self.assertEqual(one['status'],'PENDING')
        self.assertEqual(len(one['source_context']['packaging']['missing_source_paths']),1)

    def test_pages_cover_all_clues_without_writes_and_preserve_source_hash(self):
        p,_=self.prepare()
        self.write('worker.py','def observe(value):\n'+''.join(f'    if value == {i}:\n        return {i}\n' for i in range(40)))
        all_ids=[];offset=0;identity=None
        while offset is not None:
            args=[sys.executable,'-B','hack/ai/ark.py','baseline','discover','--source','worker.py','--offset',str(offset),'--limit','17']
            if identity:args+=['--expected-index-sha256',identity]
            run=subprocess.run(args,cwd=self.root,capture_output=True,text=True)
            self.assertEqual(run.returncode,2,run.stderr)
            page=json.loads(run.stdout)
            self.assertEqual(page['index_sha256'],identity or page['index_sha256'])
            identity=page['index_sha256']
            self.assertLessEqual(len(page['cues']),17)
            self.assertEqual(page['status'],'PENDING')
            all_ids.extend(c['id'] for c in page['cues'])
            offset=page['next_offset']
        scan=kit.discovery_scan(self.root,p,['worker.py'])
        self.assertTrue({c['id'] for c in scan['candidates']+scan['decision_hazards']}<=set(all_ids))
        self.assertEqual(len(all_ids),len(set(all_ids)))
        self.assertFalse((self.root/'.ai/discovery-review.json').exists())

    def test_cross_language_navigation_and_inbound_package_caller(self):
        self.write('src/pkg/app.py','from pkg.worker import observe\ndef call():\n    return observe()\n')
        self.write('src/pkg/worker.py','def observe():\n    raise ValueError()\n')
        self.write('src/java/pkg/Caller.java','import pkg.Worker;\nclass Caller {}\n')
        self.write('src/java/pkg/Worker.java','package pkg;\nclass Worker {}\n')
        self.write('src/c/main.c','#include "worker.h"\nint main(void) {return 0;}\n')
        self.write('src/c/worker.h','int worker(void);\n')
        self.write('src/broken.py','def invalid(:\n')
        p=self.initialize('existing');p['source_paths']=['src'];self.configure(p,[])
        plan=kit.source_review_plan(self.root,p,['src/pkg/worker.py','src/java/pkg/Worker.java','src/c/worker.h','src/broken.py'])
        edges={(e['consumer'],e['producer'],e['kind']) for e in plan['cross_source_edges']}
        self.assertIn(('src/pkg/app.py','src/pkg/worker.py','python-import-candidate'),edges)
        self.assertIn(('src/java/pkg/Caller.java','src/java/pkg/Worker.java','java-import-candidate'),edges)
        self.assertIn(('src/c/main.c','src/c/worker.h','c-include-candidate'),edges)
        self.assertEqual(plan['counts_by_path']['src/broken.py'],0)
        self.assertTrue(any(x['path']=='src/broken.py' and 'parse' in x['reason'].lower() for x in plan['limitations']))
        first=kit.discovery_page(self.root,p,'src/pkg/worker.py',0,1)
        self.write('src/pkg/app.py','from pkg.worker import observe\ndef changed():\n    return observe()\n')
        with self.assertRaisesRegex(kit.KitError,'index changed'):
            kit.discovery_page(self.root,p,'src/pkg/worker.py',1,1,first['index_sha256'])

    def test_challenge_ambiguous_producers_and_page_race_are_pending(self):
        self.write('src/app.py','from worker import observe\ndef dispatch():\n    return observe()\n')
        self.write('src/first/worker.py','def observe():\n    return 1\n')
        self.write('src/second/worker.py','def observe():\n    return 2\n')
        p=self.initialize('existing');p['source_paths']=['src'];self.configure(p,[])
        self.write('openspec/specs/alpha/spec.md','# Alpha\n## Requirements\n### Requirement: REQ-ALPHA-001 Observe\nThe observer SHALL return a value.\n#### Scenario: Read\n- WHEN called\n- THEN return the value\n')
        cap={'id':'alpha','kind':'business','status':'specified','purpose':'Dispatch.','sources':['src/app.py'],'requirements':['REQ-ALPHA-001']}
        self.write('docs/baseline/capabilities.json',kit.dump({'capabilities':[cap]}));kit.coverage_record(self.root,p,'docs/baseline/capabilities.json','examiner')
        challenge=kit.baseline_challenge_packet(self.root,p,'alpha')
        packaging=challenge['source_context']['packaging']
        self.assertEqual(packaging['missing_source_paths'],[])
        self.assertEqual(challenge['status'],'PENDING')
        self.assertTrue(packaging['ambiguous_edge_ids'])
        original=kit.source_review_dependency_index
        def drift(*args,**kwargs):
            result=original(*args,**kwargs)
            self.write('src/first/worker.py','def observe():\n    return 3\n')
            return result
        with patch.object(kit,'source_review_dependency_index',side_effect=drift):
            with self.assertRaisesRegex(kit.KitError,'changed during page assembly'):
                kit.discovery_page(self.root,p,'src/app.py',0,4)

    def test_normal_only_source_case_does_not_close_frozen_contrast_readback(self):
        self.write('caller.py','from producer import send\ndef dispatch(value):\n    if value == 0:\n        return send(value)\n    return value\n')
        self.write('producer.py','attempts = 0\ndef send(value):\n    global attempts\n    attempts += 1\n    raise ValueError("zero")\n')
        p=self.initialize('existing');p['source_paths']=['caller.py','producer.py'];self.configure(p,[])
        oracle_script="""import json,producer
from caller import dispatch
rows=[]
for value in (2,0):
 before=producer.attempts
 try: result=dispatch(value); exc=None
 except Exception as error: result=None; exc=type(error).__name__
 rows.append({"result":result,"exception":exc,"attempt_delta":producer.attempts-before})
print(json.dumps(rows))
"""
        oracle=json.loads(subprocess.run([sys.executable,'-B','-c',oracle_script],cwd=self.root,text=True,capture_output=True,check=True).stdout)
        spec='openspec/specs/send/spec.md'
        normal='- WHEN dispatch(2) is called\n- THEN return 2, no exception, attempt count unchanged'
        contrast='- WHEN dispatch(0) is called\n- THEN raise ValueError without returning a value, after incrementing the attempt count by one'
        weak='# Dispatch\n## Requirements\n### Requirement: REQ-DISPATCH-001 Dispatch\nDispatch SHALL return ordinary nonzero values.\n#### Scenario: Normal\n'+normal+'\n'
        self.write(spec,weak)
        base_case={'id':'normal','stimulus':'dispatch(2)','path':'caller.py','reference':'caller.py:L5','outcome_fields':['result','exception','attempt_delta'],'source_outcome':oracle[0]}
        cap={'id':'send','kind':'business','purpose':'Dispatch values and report outcomes.','sources':['caller.py','producer.py'],'status':'specified','requirements':['REQ-DISPATCH-001'],'source_cases':[base_case]}
        doc='docs/baseline/capabilities.json';self.write(doc,kit.dump({'capabilities':[cap]}));kit.coverage_record(self.root,p,doc,'fixture-source-examiner')
        challenge=kit.baseline_challenge_packet(self.root,p,'send')
        self.assertTrue(any(c['path']=='producer.py' and c['kind']=='exception' and c['contrast_status']=='NO_LINKED_CASE_ANCHOR' for c in challenge['source_context']['source_review']['cues']))
        cap['source_cases'].append({**base_case,'id':'zero','stimulus':'dispatch(0)','path':'producer.py','reference':'producer.py:L4-L5','source_outcome':oracle[1]})
        self.write(doc,kit.dump({'capabilities':[cap]}));kit.coverage_record(self.root,p,doc,'fixture-source-examiner')
        questions=kit.readback_source_questions(self.root,p);self.write('questions.json',kit.dump({'questions':questions}))
        # Deterministic Spec-only fixture reader. It reads only the frozen reader file.
        reader_script="""import json,sys
r=json.load(open(sys.argv[1])); answers=[]
for q in r["questions"]:
 path,text=next(iter(r["specs"].items()))
 if q["stimulus"]=="dispatch(2)": quote="- THEN return 2, no exception, attempt count unchanged"; expected={"result":2,"exception":None,"attempt_delta":0}
 else: quote="- THEN raise ValueError without returning a value, after incrementing the attempt count by one"; expected={"result":None,"exception":"ValueError","attempt_delta":1}
 for section in text.split("#### Scenario: "):
  lines=section.splitlines()
  when=next((line for line in lines if line.startswith("- **WHEN** `")),None)
  if when and json.loads(when.split("`")[1])==q["stimulus"]:
   outcomes={}
   premises=[{"path":path,"quote":when}]
   for line in lines:
    if line.startswith(("- **THEN** `","- **AND** `")):
     pieces=line.split("`");outcomes[json.loads(pieces[1])]=json.loads(pieces[3]);premises.append({"path":path,"quote":line})
   if set(outcomes)==set(q["outcome_fields"]):
    answers.append({"id":q["id"],"status":"predicted","expected":outcomes,"premises":premises});break
 else:
  if quote in text: answers.append({"id":q["id"],"status":"predicted","expected":expected,"premises":[{"path":path,"quote":quote}]})
  else: answers.append({"id":q["id"],"status":"ambiguous","missing":"Decisive stimulus or observable outcomes absent from Spec"})
print(json.dumps({"answers":answers}))
"""
        def round_for(identity):
            opened=kit.readback_open(self.root,p,identity,'questions.json','source-examiner')
            preds=json.loads(subprocess.run([sys.executable,'-B','-c',reader_script,str(self.root/opened['reader'])],cwd=self.root,text=True,capture_output=True,check=True).stdout)
            self.write(opened['prediction_draft'],kit.dump(preds));kit.readback_record(self.root,p,identity,opened['prediction_draft'],'fixture-reader')
            actual={q['id']:oracle[0 if q['stimulus']=='dispatch(2)' else 1] for q in questions}
            judges=[{'id':a['id'],'status':'entailed' if a['status']=='predicted' and a['expected']==actual[a['id']] else 'ambiguous','observed':actual[a['id']],'reason':'Compare frozen textual premise with independently executed oracle.','evidence':[{'path':'producer.py','reference':'producer.py:L4-L5','role':'effect','explains':'Observable increment and exception.'},{'path':'caller.py','reference':'caller.py:L3-L5','role':'branch','explains':'Exact condition and return path.'}]} for a in preds['answers']]
            self.write(opened['judgment_draft'],kit.dump({'answers':judges}));return kit.readback_record(self.root,p,identity,opened['judgment_draft'],'source-examiner',True)
        self.assertEqual(round_for('weak')['status'],'PENDING')
        output=subprocess.run([sys.executable,"-B","hack/ai/ark.py","baseline","case-drafts","--capability","send"],
                              cwd=self.root,text=True,capture_output=True)
        self.assertEqual(output.returncode,2,output.stderr)
        drafts=json.loads(output.stdout)["cases"]
        corrected=weak.split("#### Scenario:")[0]+"".join(row["scenario_candidate"] for row in drafts)
        self.write(spec,corrected)
        parsed=kit.current_spec_records(self.root,p)
        self.assertEqual({r["name"] for r in kit.spec_scenarios(parsed[0]["raw"])},{row["scenario"] for row in drafts})
        units=[]
        for row in drafts:
            case=next(c for c in cap["source_cases"] if c["id"]==row["id"])
            units.append({"id":"BEH-"+row["id"],"capability":"send","owner":"dispatch","surface":"api",
                          "trigger":case["stimulus"],"condition":case["stimulus"],"outcome":kit.dump(case["source_outcome"]),
                          "confidence":"verified","disposition":"current","requirement":"REQ-DISPATCH-001",
                          "scenarios":[row["scenario"]],"readback_questions":[row["id"]],
                          "anchors":[{"reference":"caller.py:L3-L5","role":"branch","explains":"Caller decision"},
                                     {"reference":"producer.py:L4-L5","role":"effect","explains":"Downstream failure effect"}],
                          "challenge":{"counterexample":"Alternate branch","alternative":"Ignore effects","result":"supported","reason":"Fixture executed both branches."}})
        self.write("docs/baseline/transport-draft.json",kit.dump({"schema_version":1,"capability":"send","sources":["caller.py","producer.py"],"units":units}))
        compile_result=kit.baseline_behavior_compile(self.root,p,"docs/baseline/transport-draft.json",write=True)
        self.assertEqual(compile_result["status"],"PASS")
        self.assertEqual(round_for('corrected')['status'],'PASS')
        self.assertTrue((kit.readback_directory(self.root,p,'weak')/'judgment-receipt.json').is_file())

    def test_denominator_explains_excluded_and_outside_paths(self):
        p,_=self.prepare()
        self.write('vendor.py','x = 1\n')
        self.write('outside.py','y = 2\n')
        p['exclude'].append('vendor.py')
        report=kit.coverage_status(self.root,p)['source_denominator']
        self.assertEqual(report['production_paths'],['app.py','worker.py'])
        self.assertEqual(report['policy_excluded_observed_inputs'][-1],{'path':'vendor.py','policy_patterns':['vendor.py']})
        self.assertIn('outside.py',report['outside_source_roots'])
        self.assertEqual(report['pending_review_paths'],['app.py','worker.py'])

    def test_contiguous_source_and_case_draft_transport(self):
        from subprocess import run
        self.write("build/launch.py", "def launch(limit):\n    if limit == 0:\n        return False\n    return limit\n")
        self.write("tests/test_launch.py", "assert True\n")
        p=self.initialize("existing");p["source_paths"]=["build"];self.configure(p,[])
        def cli(*args):
            result=run([sys.executable,"-B","hack/ai/ark.py","baseline",*args],
                       cwd=self.root,text=True,capture_output=True)
            self.assertEqual(result.returncode,2,result.stderr)
            return json.loads(result.stdout)
        inventory=cli("coverage-status")["source_denominator"]
        self.assertEqual(inventory["production_paths"],["build/launch.py"])
        self.assertIn("tests/test_launch.py",inventory["test_inputs"])
        one=cli("source-slice","--source","build/launch.py","--lines","2")
        two=cli("source-slice","--source","build/launch.py","--start",str(one["next_start"]),"--expected-sha256",one["source_sha256"])
        self.assertEqual([r["text"] for r in one["lines"]+two["lines"]],(self.root/"build/launch.py").read_text().splitlines())
        oracle=json.loads(run([sys.executable,"-B","-c","import json; from build.launch import launch; print(json.dumps([launch(2),launch(0)]))"],cwd=self.root,text=True,capture_output=True,check=True).stdout)
        case=lambda name, stimulus, value, line: {"id":name,"stimulus":stimulus,"path":"build/launch.py","reference":f"build/launch.py:L{line}","outcome_fields":["result"],"source_outcome":{"result":value}}
        cap={"id":"launch","kind":"business","status":"pending","purpose":"Launch at a limit.","sources":["build/launch.py"],"requirements":[],"source_cases":[case("normal","launch(2)",oracle[0],4)]}
        path="docs/baseline/map.json";self.write(path,kit.dump({"capabilities":[cap]}));kit.coverage_record(self.root,p,path,"examiner")
        first=cli("case-drafts","--capability","launch")
        self.assertEqual([c["id"] for c in first["cases"]],["normal"])
        # First loss is extraction: source execution has a contrast absent from the reviewed map.
        self.assertIs(oracle[1],False)
        cap["source_cases"].append(case("boundary","launch(0)",oracle[1],3))
        self.write(path,kit.dump({"capabilities":[cap]}));kit.coverage_record(self.root,p,path,"examiner")
        draft=cli("case-drafts","--capability","launch")
        first_page=cli("case-drafts","--capability","launch","--limit","1")
        second_page=cli("case-drafts","--capability","launch","--offset","1","--expected-index-sha256",first_page["index_sha256"])
        self.assertEqual(first_page["cases"]+second_page["cases"],draft["cases"])
        self.assertIsNone(second_page["next_offset"])
        # Second loss is emission: a normal-only native spec has no boundary result.
        spec="# Launch\n## Requirements\n### Requirement: REQ-LAUNCH-001 Launch\nThe launcher SHALL process the limit.\n"+draft["cases"][0]["scenario_candidate"]
        self.assertNotIn("launch(0)",spec)
        corrected=spec+draft["cases"][1]["scenario_candidate"]
        # Deterministic fixture-only reader decodes emitted literal antecedent and observable field.
        import re
        observed={json.loads(stimulus):json.loads(value) for stimulus,value in re.findall(r'WHEN\*\* `([^`]+)`\n- \*\*THEN\*\* `"result"` is `([^`]+)`',corrected)}
        self.assertEqual(observed,{"launch(2)":oracle[0],"launch(0)":oracle[1]})
        self.assertIs(observed["launch(0)"],False)
        self.assertEqual(draft["status"],"PENDING")


    def test_visible_exclusions_and_explicit_output_policy(self):
        self.write("build/setup.sh","echo setup\n")
        self.write("target/generated.o","not a real binary\n")
        self.write("dist/runtime.py","x=1\n")
        self.write("vendor/node_modules/leaf.js","content\n")
        subprocess.run(["git","init","-q"],cwd=self.root,check=True)
        subprocess.run(["git","add","-f","build/setup.sh","target/generated.o","dist/runtime.py","vendor/node_modules/leaf.js"],cwd=self.root,check=True)
        p=self.initialize("existing")
        p["exclude"].append("target")
        d=kit.coverage_status(self.root,p)["source_denominator"]
        self.assertIn("build/setup.sh",d["production_paths"])
        self.assertIn("dist/runtime.py",d["production_paths"])
        self.assertIn({"path":"target/generated.o","policy_patterns":["target"]},d["policy_excluded_observed_inputs"])
        self.assertIn({"path":"vendor/node_modules/leaf.js","policy_patterns":[],"builtin_reason":"builtin-directory:node_modules"},d["other_excluded_observed_inputs"])

    def test_slice_physical_lines_and_no_repository_inventory(self):
        self.write("app.py",'def route(n):\n    marker = "left\u2028right"\n    if n == 0:\n        return False\n    return n\n')
        p=self.initialize("existing");p["source_paths"]=["app.py"];self.configure(p,[])
        with patch.object(kit,"inventory_files",side_effect=AssertionError("must not rescan repo")):
            sl=kit.baseline_source_slice(self.root,p,"app.py",1,3)
            self.assertEqual(sl["total_lines"],5)
            pair=next(row for row in sl["decision_hints"] if row["kind"]=="python-guard-pair")
            self.assertEqual((pair["line"],pair["true_body"],pair["following_in_same_block"]),(3,[4,4],[5,5]))
            page=kit.baseline_source_slice(self.root,p,"app.py",4,2,sl["source_sha256"])
            self.assertEqual(page["lines"][0]["line"],4)
        self.assertEqual(kit.document_check_paths({"also_on_paths":["build/setup.sh"],"type":"command"},self.root),frozenset({"build/setup.sh"}))

    def test_case_continuation_is_bound_to_reviewed_source_snapshot(self):
        p,caps=self.prepare()
        caps[0]["source_cases"]=[{"id":str(i),"stimulus":f"dispatch({i})","path":"app.py","reference":"app.py:L4","outcome_fields":["result"],"source_outcome":{"result":i}} for i in (1,2)]
        path="docs/baseline/native-capabilities.json"
        self.write(path,kit.dump({"capabilities":caps}));kit.coverage_record(self.root,p,path,"reviewer")
        first=kit.baseline_case_drafts(self.root,p,"alpha",limit=1)
        self.write("app.py","def dispatch(value):\n    if value is None:\n        return False\n    return value+100\n")
        kit.coverage_record(self.root,p,path,"reviewer")
        with self.assertRaisesRegex(kit.KitError,"changed"):
            kit.baseline_case_drafts(self.root,p,"alpha",offset=1,expected_index_sha256=first["index_sha256"])

    def test_case_draft_oversize_is_explicit_not_a_silent_empty_page(self):
        p,caps=self.prepare()
        caps[0]["source_cases"]=[{"id":"large","stimulus":"dispatch("+("x"*35000)+")","path":"app.py",
                                  "reference":"app.py:L4","outcome_fields":["result"],"source_outcome":{"result":False}}]
        path="docs/baseline/native-capabilities.json"
        self.write(path,kit.dump({"capabilities":caps}));kit.coverage_record(self.root,p,path,"reviewer")
        with self.assertRaisesRegex(kit.KitError,"exceeds output budget"):
            kit.baseline_case_drafts(self.root,p,"alpha")

    def test_physical_source_anchor_and_packet_preserve_unicode_separator(self):
        self.write("app.py",'def route(n):\n    marker = "left\u2028right"\n    return n\n')
        p=self.initialize("existing");p["source_paths"]=["app.py"];self.configure(p,[])
        content=(self.root/"app.py").read_bytes()
        self.assertTrue(kit.source_reference_valid("app.py:L3","app.py",content))
        self.assertFalse(kit.source_reference_valid("app.py:L4","app.py",content))
        self.assertEqual(kit.physical_source_lines("a\r\nb\rc\n",True),["a\r\n","b\r","c\n"])
        excerpts=kit.work_packet_excerpts(self.root,[{"path":"app.py","reference":"app.py:L3","origin":"fixture"}],{"app.py":kit.digest(content)},4096,4)
        self.assertEqual(excerpts["excerpts"][0]["text"],"    return n\n")
        self.assertEqual(excerpts["excerpts"][0]["file_lines"],3)

    def test_case_draft_refuses_mutation_after_readback_snapshot(self):
        p,caps=self.prepare()
        caps[0]["source_cases"]=[{"id":"one","stimulus":"dispatch(1)","path":"app.py","reference":"app.py:L4",
                                  "outcome_fields":["result"],"source_outcome":{"result":1}}]
        path="docs/baseline/native-capabilities.json";self.write(path,kit.dump({"capabilities":caps}));kit.coverage_record(self.root,p,path,"reviewer")
        original=kit.readback_source_questions
        def drift(*args,**kwargs):
            questions=original(*args,**kwargs)
            self.write("app.py","def dispatch(value):\n    if value is None:\n        return False\n    return value + 100\n")
            return questions
        with patch.object(kit,"readback_source_questions",side_effect=drift):
            with self.assertRaisesRegex(kit.KitError,"changed"):
                kit.baseline_case_drafts(self.root,p,"alpha")

    def test_legacy_phantom_case_receipt_is_retained_but_not_authoritative(self):
        self.write("app.py",'def route(n):\n    marker = "left\u2028right"\n    return n\n')
        p=self.initialize("existing");p["source_paths"]=["app.py"];self.configure(p,[])
        cap={"id":"route","kind":"business","status":"pending","purpose":"Route.","sources":["app.py"],"requirements":[],
             "source_cases":[{"id":"one","stimulus":"route(1)","path":"app.py","reference":"app.py:L4","outcome_fields":["result"],"source_outcome":{"result":1}}]}
        path="docs/baseline/map.json";self.write(path,kit.dump({"capabilities":[cap]}))
        # Reproduce rc.17's exact splitlines interpretation while generating the old receipt format.
        with patch.object(kit,"physical_source_lines",side_effect=lambda text,keepends=False:text.splitlines(keepends)):
            kit.coverage_record(self.root,p,path,"legacy-reviewer")
        receipt=self.root/".ai/capability-coverage-review.json";before=receipt.read_bytes()
        status=kit.coverage_status(self.root,p)
        self.assertTrue(any(f["code"]=="capability-map-stale" and f.get("capability")=="route" for f in status["findings"]))
        with self.assertRaisesRegex(kit.KitError,"Invalid capability source case anchor"):
            kit.readback_source_questions(self.root,p)
        with self.assertRaisesRegex(kit.KitError,"Invalid capability source case anchor"):
            kit.baseline_case_drafts(self.root,p,"route")
        self.assertEqual(receipt.read_bytes(),before)
        # Fix the physical anchor while retaining the same declared stimulus and outcome.
        cap["source_cases"][0]["reference"]="app.py:L3";self.write(path,kit.dump({"capabilities":[cap]}))
        kit.coverage_record(self.root,p,path,"new-reviewer")
        self.assertEqual(len(kit.readback_source_questions(self.root,p)),1)
        self.assertEqual(len(kit.baseline_case_drafts(self.root,p,"route")["cases"]),1)
