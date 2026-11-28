"""Installed consumer acceptance for the derived capability index."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_native_distribution import ROOT, files_hash


class CapabilityIndexTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="capability-index-")
        self.addCleanup(temp.cleanup)
        self.workspace = Path(temp.name)
        self.root = self.workspace / "consumer"
        self.root.mkdir()
        self.commands = []
        self.installed = self.workspace / "installed"
        shutil.copytree(ROOT / "skills/initialize-repo", self.installed)
        self.git("init", "-q")
        self.git("config", "user.name", "Capability fixture")
        self.git("config", "user.email", "capability@example.invalid")
        for name in ("a", "b"):
            self.write(f"{name}.py", f"VALUE = {ord(name)}\n")
            self.write(f"tests/{name}.py", f"""import json
import os
from pathlib import Path
import runpy

actual = runpy.run_path('{name}.py')['VALUE']
passed = actual == {ord(name)}
report = {{'schema_version': 1, 'run_id': os.environ['ARK_RUN_ID'],
          'cases': [{{'id': '{name}-value', 'status': 'PASS' if passed else 'FAIL'}}]}}
Path(os.environ['ARK_CASE_REPORT']).write_text(json.dumps(report))
raise SystemExit(0 if passed else 1)
""")

    def run_command(self, *argv, codes=(0,), cwd=None):
        result = subprocess.run(argv, cwd=cwd or self.root, text=True, capture_output=True, timeout=60,
                                env={**os.environ, "OPENSPEC_TELEMETRY": "0", "DO_NOT_TRACK": "1"})
        self.commands.append({"argv": [str(arg) for arg in argv], "exit_code": result.returncode})
        self.assertIn(result.returncode, codes, f"{argv}\n{result.stdout}\n{result.stderr}")
        return result.stdout.strip()

    def git(self, *args):
        return self.run_command("git", *args)

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode() if isinstance(content, str) else content)

    def write_json(self, name, data):
        self.write(name, json.dumps(data, indent=2, sort_keys=True) + "\n")

    def read_json(self, name):
        return json.loads((self.root / name).read_bytes())

    def init(self, *args):
        report = json.loads(self.run_command(sys.executable, "-I", "-S", str(self.installed / "scripts/initialize.py"),
                                             str(self.root), "--no-hooks", *args))
        self.assertEqual(report["entry"], "installed-skill")
        return report

    def ark(self, *args, codes=(0,)):
        return json.loads(self.run_command(sys.executable, "-I", "-S", "hack/ai/ark.py", *args, codes=codes))

    def index(self, *args, codes=(0, 2)):
        return self.ark("baseline", "capability-index", *args, codes=codes)

    def policy(self, **updates):
        policy = self.read_json(".ai/policy.json")
        policy.update(updates)
        self.write_json(".ai/policy.json", policy)
        return policy

    def save_fixture_evidence(self, profile, **results):
        if not (destination := os.environ.get("ARK_CAPABILITY_TEST_EVIDENCE")):
            return
        path = Path(destination)
        data = {"profile": profile, "commands": self.commands, **results}
        path.with_name(f"{path.stem}-{profile}.json").write_text(json.dumps(data, indent=2) + "\n")

    def register(self, specs="openspec/specs", document="docs/baseline/capabilities.json", shared=False):
        checks, requirements, capabilities = [], {}, []
        purposes = {"a": "Provide the primary value that callers use when initializing the project.",
                    "b": "Expose a separate fallback value when consumers choose the secondary mode."}
        for name in ("b", "a"):
            requirement = f"REQ-{name.upper()}-001"
            self.write(f"{specs}/{name}/spec.md",
                       f"# {name}\n\n## Purpose\n{purposes[name]}\n\n"
                       f"## Requirements\n\n### Requirement: {requirement} Value\n"
                       f"The repository SHALL retain {name}'s value.\n\n#### Scenario: Read value\n"
                       f"- **WHEN** {name} is read\n- **THEN** its stable value is returned\n")
            checks.append({"name": f"check-{name}", "argv": ["{python}", f"tests/{name}.py"],
                           "case_report": {"format": "ark-json", "required_cases": [f"{name}-value"]}})
            requirements[requirement] = {"type": "automated", "checks": [f"check-{name}"]}
            capabilities.append({"id": name.upper(), "kind": "business", "status": "specified",
                                 "purpose": f"Provide {name} | [primary]", "requirements": [requirement],
                                 "sources": [f"{name}.py"] + (["shared.py"] if shared else [])})
        self.policy(checks=checks, requirements=requirements, source_paths=["a.py", "b.py", "shared.py"])
        if shared:
            self.write("shared.py", "MODE = 'normal'\n")
        self.write_json(document, {"capabilities": capabilities})
        self.ark("baseline", "coverage-record", "--document", document, "--reviewer", "fixture reviewer", codes=(0, 2))

    def document_binding(self, policy, host, original):
        self.write("native/verify_rules.py",
                   f"from pathlib import Path\nraise SystemExit(0 if Path({host!r}).read_bytes() == {original!r} else 1)\n")
        policy["checks"].append({"name": "native-rules", "argv": ["{python}", "native/verify_rules.py"],
                                 "also_on_paths": [host]})
        return policy

    def assert_document_host_protected(self, host, original, *args):
        result = self.index("--write", *args, codes=(1,))
        self.assertIn(host, result["error"])
        self.assertIn("native-rules", result["error"])
        self.assertIn("paths.capability_index", result["error"])
        self.assertEqual((self.root / host).read_bytes(), original)
        self.run_command(sys.executable, "native/verify_rules.py")

    def test_question_view_projects_exact_and_shared_files_without_query_writes(self):
        self.init()
        self.register(shared=True)
        empty = self.index()
        self.assertEqual((empty["decision_questions"]["status"], empty["decision_questions"]["open_count"]), ("known", 0))

        def ask(question, *scope):
            return self.ark("decision", "add", "--id", question, "--category", "behavior-decision",
                            "--question", "What must callers observe?", "--scope", *scope)

        ask("Q-ORDER-17", "a.py")
        ask("Q-SHARED", "shared.py")
        self.write("elsewhere/b.py", "Separate file.\n")
        ask("Q-PARTIAL", "b.py", "elsewhere/b.py")
        ask("Q-DIRECTORY", "elsewhere")
        before = files_hash(self.root)
        result = self.index()
        self.assertEqual(files_hash(self.root), before)
        a, b = result["rows"]
        self.assertEqual([q["id"] for q in a["open_questions"]], ["Q-ORDER-17", "Q-SHARED"])
        self.assertEqual([q["id"] for q in b["open_questions"]], ["Q-SHARED"])
        first = a["open_questions"][0]
        self.assertEqual((first["status"], first["path"], first["pointer"], first["matched_scope"]),
                         ("open", "docs/baseline/questions.json", "/questions/0", ["a.py"]))
        self.assertEqual([q["id"] for q in result["decision_questions"]["unattributed"]], ["Q-DIRECTORY", "Q-PARTIAL"])
        self.assertTrue(self.index("--write")["changed"])
        host = self.root / result["host"]
        self.assertEqual([name for name, sha in files_hash(self.root).items() if before.get(name) != sha],
                         [result["host"]])
        rows = [line for line in host.read_text().splitlines() if line.startswith(("| A ", "| B "))]
        self.assertIn("[Q-ORDER-17 (open)](baseline/questions.json)", rows[0])
        self.assertNotIn("Q-ORDER-17", rows[1])
        self.assertIn("Q-PARTIAL", host.read_text())
        first_refresh = files_hash(self.root)
        self.assertFalse(self.index("--write")["changed"])
        self.assertEqual(first_refresh, files_hash(self.root))

        self.ark("decision", "resolve", "--id", "Q-ORDER-17", "--outcome", "Preserve ordering",
                 "--reviewer", "Fixture owner", "--evidence", "a.py")
        self.assertFalse(any(q["id"] == "Q-ORDER-17" for row in self.index()["rows"] for q in row["open_questions"]))
        self.assertTrue(self.index("--write")["changed"])
        self.assertNotIn("Q-ORDER-17", host.read_text())
        self.commit("Preserve the original resolved ledger and the generated index")
        cold = self.workspace / "cold"
        self.git("clone", "-q", "--no-local", str(self.root), str(cold))
        self.root = cold
        self.assertFalse((cold / ".ai/runtime/runs").exists())
        self.assertFalse(self.index("--write")["changed"])
        original = self.ark("decision", "list")["questions"][0]
        self.assertEqual((original["id"], original["status"], original["history"][0]["status"]),
                         ("Q-ORDER-17", "resolved", "open"))

    def test_question_view_matches_reviewed_map_and_scope_path_spellings(self):
        self.write("shared.py", "MODE = 'normal'\n")
        self.init()
        self.register(shared=True)
        module = "docs/baseline/modules/shared.md"
        self.write(module, "# Module\n## Purpose\nProvide primary and secondary values with a declared normal mode.\n"
                   "## Flow\nEach entry reads its own literal.\n## State and failure\nNo persistent state.\n"
                   "## Evidence\na.py:L1\nb.py:L1\nshared.py:L1\n## Gaps\nStatic observation only.\n")
        self.ark("baseline", "review", "--document", module, "--files", "a.py", "b.py", "shared.py",
                 "--reviewer", "Fixture maintainer")
        document = "docs/baseline/capabilities.json"
        mapping = self.read_json(document)
        next(cap for cap in mapping["capabilities"] if cap["id"] == "B")["sources"] = ["b.py", "./shared.py"]
        self.write_json(document, mapping)
        registered = self.ark("baseline", "coverage-record", "--document", document, "--reviewer", "Fixture maintainer")
        self.assertEqual((registered["mapped_files"], registered["unmapped_files"], registered["findings"]), (3, 0, []))
        ledger = "docs/baseline/questions.json"
        spellings = {"Q-SHARED": ["shared.py"], "Q-SPELL": ["./shared.py"]}
        for identity, scope in spellings.items():
            self.ark("decision", "add", "--id", identity, "--category", "behavior-decision",
                     "--question", "What must callers observe?", "--scope", *scope)
        before = files_hash(self.root)
        result = self.index()
        self.assertEqual(files_hash(self.root), before)
        self.assertEqual(result["decision_questions"]["unattributed"], [])
        for row in result["rows"]:
            items = row["open_questions"]
            self.assertEqual([item["id"] for item in items], list(spellings))
            for number, item in enumerate(items):
                self.assertEqual((item["scope"], item["matched_scope"], item["path"], item["pointer"]),
                                 (spellings[item["id"]], ["shared.py"], ledger, f"/questions/{number}"))
        self.assertTrue(self.index("--write")["changed"])
        host = result["host"]
        after = files_hash(self.root)
        self.assertEqual({path for path in before.keys() | after.keys() if before.get(path) != after.get(path)}, {host})
        for line in (self.root / host).read_text().splitlines():
            if line.startswith(("| A ", "| B ")):
                self.assertTrue(all(f"[{identity} (open)](baseline/questions.json)" in line for identity in spellings))
        self.assertFalse(self.index("--write")["changed"])
        self.assertEqual(self.read_json(document), mapping)

        (self.root / "shared.py").unlink()
        missing = self.index()
        self.assertTrue(all(not row["open_questions"] for row in missing["rows"]))
        self.assertEqual([item["scope"] for item in missing["decision_questions"]["unattributed"]],
                         list(spellings.values()))

    def test_question_view_reports_unknown_sources_and_unreviewed_scopes(self):
        source = "manual/questions.json"
        self.write(source, '{"schema_version":"native","questions":[]}\n')
        self.init("--path", "questions=" + source)
        self.register()
        before = files_hash(self.root)
        preview = self.index()
        self.assertEqual(files_hash(self.root), before)
        self.assertEqual((preview["decision_questions"]["status"], preview["decision_questions"]["path"]),
                         ("unknown", source))
        self.assertIsNone(preview["decision_questions"]["open_count"])
        self.assertTrue(self.index("--write")["changed"])
        text = (self.root / preview["host"]).read_text()
        self.assertIn("Decision question mapping is unknown", text)
        self.assertNotIn("No registered open questions", text)
        self.assertEqual(files_hash(self.root)[source], before[source])

        (self.root / source).unlink()
        self.assertEqual(self.index()["decision_questions"]["provider"], "unavailable")
        record = {"id": "Q-EXACT", "question": "Is this still current?", "scope": ["a.py"], "status": "open"}
        self.write_json(source, {"schema_version": 1, "questions": [record, record]})
        self.assertEqual(self.index()["decision_questions"]["status"], "unknown")
        self.write_json(source, {"schema_version": 1, "questions": [record]})
        self.assertEqual(self.index()["rows"][0]["open_questions"][0]["id"], "Q-EXACT")
        document = self.root / "docs/baseline/capabilities.json"
        document.write_bytes(document.read_bytes() + b"\n")
        changed = self.index()
        self.assertFalse(any(row["open_questions"] for row in changed["rows"]))
        self.assertEqual(changed["decision_questions"]["unattributed"][0]["id"], "Q-EXACT")

    def test_adopted_refresh_compares_persistent_rendering_and_preserves_ordinary_runs(self):
        self.init()
        self.register()
        self.commit("Record a reviewed ordinary project")
        preview = self.index()
        host = preview["host"]
        target = self.root / host
        original = target.read_bytes()
        self.assertEqual(preview["refresh"]["status"], "not_adopted")
        self.assertFalse(preview["changed"])
        manifest = self.root / ".ai/manifest.json"
        valid = manifest.read_bytes()
        manifest.write_bytes(b"{")
        self.assertEqual(self.index()["refresh"]["status"], "comparison_unavailable")
        self.assertEqual(target.read_bytes(), original)
        manifest.write_bytes(valid)
        self.assertTrue(self.index("--write")["changed"])
        base = self.commit("Adopt the independent host")
        first = self.ark("baseline", "verify")
        self.assertEqual(self.index()["refresh"]["status"], "current")
        self.write("a.py", "VALUE = 0\n")
        adopted = target.read_bytes()
        changed = self.index()
        a, b = changed["rows"]
        self.assertEqual((a["candidate"]["status"], a["candidate"]["run_id"]), ("STALE", first["run_id"]))
        self.assertEqual((b["candidate"]["status"], b["candidate"]["run_id"]), ("PASS", first["run_id"]))
        self.assertEqual((changed["refresh"]["status"], changed["refresh"]["host"]), ("refresh_needed", host))
        self.assertFalse(changed["changed"])
        self.assertEqual(target.read_bytes(), adopted)
        checked = self.ark("check", "--base", base, codes=(1,))
        self.assertEqual(checked["capability_index_refresh"]["status"], "refresh_needed")
        self.assertEqual(checked["capability_index_refresh"]["host"], host)
        self.assertEqual(checked["capability_index_refresh"]["command"], ["ark", "baseline", "capability-index", "--write", "--base", base])
        self.assertFalse(checked["business_checks_executed"])
        self.assertEqual(target.read_bytes(), adopted)

        self.write("notes.md", "A separate documentation update.\n")
        note = self.ark("note", "--scope", "notes.md", "--kind", "docs", "--reason", "Documentation only.",
                        "--reviewer", "Fixture owner", "--base", base)
        checked = self.ark("check", "--base", base, codes=(1,))
        self.assertEqual((checked["status"], checked["executed_check_count"]), ("FAIL", 2))
        self.assertEqual({item["name"]: item["command_status"] for item in checked["lightweight_checks"]},
                         {"check-a": "FAIL", "check-b": "PASS"})
        self.assertEqual(checked["capability_index_refresh"]["status"], "refresh_needed")
        self.assertEqual(target.read_bytes(), adopted)
        (self.root / note["note"]).unlink()
        (self.root / "notes.md").unlink()
        failed = self.ark("baseline", "verify", codes=(1,))
        row = self.index()["rows"][0]
        self.assertEqual((row["candidate"]["status"], row["candidate"]["run_id"]), ("FAIL", failed["run_id"]))
        self.assertEqual(target.read_bytes(), adopted)

        stale_revision = self.commit("Keep the previously adopted rendering while one source changes")
        cold = self.workspace / "cold-stale"
        self.git("worktree", "add", "-q", "--detach", str(cold), stale_revision)
        live_root = self.root
        self.root = cold
        try:
            self.assertFalse((cold / ".ai/runtime/runs").exists())
            self.assertEqual(self.index()["refresh"]["status"], "refresh_needed")
        finally:
            self.root = live_root

        before = files_hash(self.root)
        refreshed = self.index("--write")
        self.assertTrue(refreshed["changed"])
        self.assertEqual({path for path, sha in files_hash(self.root).items() if before.get(path) != sha}, {host})
        self.assertTrue(target.read_bytes().startswith(original))
        self.assertIn(b"Review a.py", target.read_bytes())
        self.assertNotIn(first["run_id"].encode(), target.read_bytes())
        self.assertNotIn(failed["run_id"].encode(), target.read_bytes())
        self.assertEqual(self.index()["refresh"]["status"], "current")
        self.assertFalse(self.index("--write")["changed"])
        fresh_revision = self.commit("Persist the refreshed managed block")
        fresh = self.workspace / "cold-current"
        self.git("worktree", "add", "-q", "--detach", str(fresh), fresh_revision)
        self.root = fresh
        self.assertFalse((fresh / ".ai/runtime/runs").exists())
        self.assertEqual(self.index()["refresh"]["status"], "current")
        self.assertFalse(self.index("--write")["changed"])
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_refresh_reports_existing_conflicts_and_protections_without_writing(self):
        host = "manual/navigation.md"
        original = b"# Human navigation\r\n"
        self.write(host, original)
        self.init("--path", "capability_index=" + host)
        self.register()
        self.index("--write")
        base = self.commit("Adopt a versioned human entrance")
        target = self.root / host
        adopted = target.read_bytes()

        for variant, reason in ((adopted.replace(b"## Capability index", b"## Edited by hand"), "edited"),
                                (adopted + adopted, "duplicate"), (original, "removed")):
            with self.subTest(reason=reason):
                target.write_bytes(variant)
                preview = self.index()["refresh"]
                self.assertEqual((preview["status"], preview["host"], preview["command"]), ("conflict", host, None))
                self.assertIn(reason, preview["reason"])
                self.index("--write", codes=(1,))
                self.assertEqual(target.read_bytes(), variant)
        target.write_bytes(adopted)
        unavailable = self.index("--base", "missing-comparison")["refresh"]
        self.assertEqual((unavailable["status"], unavailable["host"], unavailable["command"]),
                         ("comparison_unavailable", host, None))
        self.assertIn("merge base", unavailable["reason"])
        self.assertEqual(target.read_bytes(), adopted)

        policy = self.read_json(".ai/policy.json")
        self.write("manual/other.md", "# Other entrance\n")
        self.write_json(".ai/policy.json", {**policy, "paths": {**policy["paths"], "capability_index": "manual/other.md"}})
        moved = self.index()["refresh"]
        self.assertEqual((moved["status"], moved["host"]), ("conflict", host))
        self.assertEqual(moved["configured_host"], "manual/other.md")
        self.assertEqual(target.read_bytes(), adopted)

        self.write_json(".ai/policy.json", self.document_binding(policy, host, adopted))
        guarded = self.index("--base", base)["refresh"]
        self.assertEqual((guarded["status"], guarded["host"], guarded["command"]), ("protected", host, None))
        self.assertIn("native-rules", guarded["reason"])
        self.assert_document_host_protected(host, adopted, "--base", base)

    def test_check_refresh_uses_final_diff_and_preserves_actual_native_failure(self):
        self.init()
        self.register()
        self.write("manual/trigger.md", "Trigger\n")
        counter = self.workspace / "calls"
        self.write("native/update.py", "from pathlib import Path\n"
                   f"with Path({str(counter)!r}).open('a') as mark: mark.write('ran\\n')\n"
                   "Path('a.py').write_text('VALUE = 0\\n')\nraise SystemExit(1)\n")
        policy = self.read_json(".ai/policy.json")
        policy["checks"].append({"name": "native-doc", "argv": ["{python}", "native/update.py"],
                                 "also_on_paths": ["manual/trigger.md"]})
        self.write_json(".ai/policy.json", policy)
        adopted = self.index("--write")
        host = self.root / adopted["host"]
        current = host.read_bytes()
        base = self.commit("Register the native validator and adopt the index")
        self.write("manual/trigger.md", "Check now\n")
        report = self.ark("check", "--base", base, codes=(1,))
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(counter.read_text(), "ran\n")
        self.assertEqual(report["document_checks"][0]["command_status"], "FAIL")
        self.assertFalse(report["business_checks_executed"])
        self.assertIn("a.py", report["behavior_files"])
        self.assertEqual(report["capability_index_refresh"]["status"], "refresh_needed")
        self.assertEqual(host.read_bytes(), current)

    def test_check_skips_unadopted_or_unrelated_index_projection(self):
        from agent_repo_kit import core

        self.init()
        self.register()
        base = self.commit("Record an ordinary unadopted index")
        self.write("a.py", "VALUE = 0\n")
        with patch.object(core, "capability_index", side_effect=AssertionError("Unexpected index reconstruction")):
            report = core.local_check(self.root, core.policy_at(self.root), base)
        self.assertNotIn("capability_index_refresh", report)
        self.git("restore", "--", "a.py")
        self.index("--write")
        base = self.commit("Adopt the independent host for the unrelated diff control")
        self.write("unrelated.md", "Unrelated documentation.\n")
        with patch.object(core, "capability_index", side_effect=AssertionError("Unexpected index reconstruction")):
            report = core.local_check(self.root, core.policy_at(self.root), base)
        self.assertEqual(report["status"], "PASS")
        self.assertNotIn("capability_index_refresh", report)

        review_path = ".ai/capability-coverage-review.json"
        older = self.read_json(review_path)
        del older["declared_sources"]
        self.write_json(review_path, older)
        old_base = self.commit("Capture the older map receipt shape")
        self.write("a.py", "VALUE = 0\n")
        with patch.object(core, "capability_index_local_runs", side_effect=AssertionError("Unexpected run projection")):
            report = core.local_check(self.root, core.policy_at(self.root), old_base)
        self.assertEqual(report["capability_index_refresh"]["status"], "refresh_needed")

    def test_check_advises_on_a_changed_copy_of_the_managed_block(self):
        self.init()
        self.register()
        adopted = self.index("--write")
        host = self.root / adopted["host"]
        raw = host.read_bytes()
        base = self.commit("Adopt the index before adding a second Markdown file")
        copy = "docs/navigation-copy.md"
        self.write(copy, "# Ordinary notes mention ark:capability-index:start inline.\n")
        self.assertNotIn("capability_index_refresh", self.ark("check", "--base", base))

        self.write(copy, raw)
        preview = self.index()["refresh"]
        report = self.ark("check", "--base", base)
        self.assertEqual(report["status"], "PASS")
        self.assertFalse(report["business_checks_executed"])
        self.assertEqual(report["capability_index_refresh"], preview)
        self.assertEqual(preview["status"], "conflict")
        self.assertIn(copy, preview["reason"])
        self.assertIsNone(preview["command"])
        self.assertEqual(host.read_bytes(), raw)
        self.assertEqual((self.root / copy).read_bytes(), raw)

    def test_check_routes_known_archive_members_and_skips_archive_notes(self):
        from agent_repo_kit import core

        self.init()
        self.register()
        self.index("--write")
        archive = "openspec/changes/archive"
        proposal = f"{archive}/2026-11-27-preserve-continuity/proposal.md"
        self.write(proposal, "# Preserve continuity\n")
        base = self.commit("Adopt the index and record the archived proposal")
        paths = [f"{archive}/reading-notes.md", f"{archive}/2026-11-27-not-a-change/reading-notes.md"]
        for path in paths:
            self.write(path, "# Human orientation only\n")
        with patch.object(core, "capability_index", side_effect=AssertionError("Unexpected index reconstruction")):
            check = core.local_check(self.root, core.policy_at(self.root), base)
        self.assertNotIn("capability_index_refresh", check)
        self.assertNotIn("capability_index_refresh", self.ark("check", "--base", base))

        self.write(proposal, "# Modify archived proposal\n")
        check = self.ark("check", "--base", base, codes=(0, 1, 2))
        self.assertIn("capability_index_refresh", check)
        self.git("rm", "--force", proposal)
        check = self.ark("check", "--base", base, codes=(0, 1, 2))
        self.assertIn("capability_index_refresh", check)

    def test_check_matches_only_changed_paths_under_nested_project_root(self):
        top = self.root
        component = top / "component"
        component.mkdir()
        for name in ("a.py", "b.py", "tests"):
            (top / name).rename(component / name)
        for outside in ("a.py", "component-extra/a.py"):
            self.write(outside, "VALUE = 1\n")
        self.root = component
        self.init()
        self.register()
        adopted = self.index("--write")
        base = self.commit("Adopt the index in a Git subdirectory")
        host = self.root / adopted["host"]
        original = host.read_bytes()

        (top / "a.py").write_text("VALUE = 9\n")
        (top / "component-extra/a.py").write_text("VALUE = 9\n")
        outside = self.ark("check", "--base", base, codes=(0, 1, 2))
        self.assertNotIn("capability_index_refresh", outside)
        self.run_command("git", "restore", "--", "a.py", "component-extra/a.py", cwd=top)
        self.write("a.py", "VALUE = 0\n")
        self.assertEqual(self.run_command("git", "diff", "--name-only", "HEAD", cwd=top), "component/a.py")
        preview = self.index("--base", base)["refresh"]
        self.assertEqual(preview["status"], "refresh_needed")
        result = self.ark("check", "--base", base, codes=(1,))
        self.assertEqual(result["status"], "FAIL")
        self.assertFalse(result["business_checks_executed"])
        self.assertEqual(result["capability_index_refresh"], preview)
        self.assertEqual(host.read_bytes(), original)

    def test_check_recovers_nested_advice_when_document_routing_has_no_diff(self):
        top = self.root
        self.root = top / "component"
        self.root.mkdir()
        for name in ("a.py", "b.py", "tests"):
            (top / name).rename(self.root / name)
        outside = ("a.py", "component-sibling/a.py")
        for path in outside:
            other = top / path
            other.parent.mkdir(exist_ok=True)
            other.write_text("VALUE = 1\n")

        self.init()
        self.register()
        guide = "docs/native-guide.md"
        self.write(guide, "# Maintainer guide\n")
        policy = self.read_json(".ai/policy.json")
        next(check for check in policy["checks"] if check["name"] == "check-a")["also_on_paths"] = [guide]
        self.write_json(".ai/policy.json", policy)
        host = self.index("--write")["host"]
        original = {path: (self.root / path).read_bytes() for path in (host, guide)}
        base = self.commit("Adopt the nested index with a separate native document binding")

        def check(code, status):
            result = self.ark("check", "--base", base, codes=(code,))
            self.assertEqual(result["status"], status)
            self.assertEqual(result["document_checks"], [])
            self.assertEqual([(item["status"], item["code"]) for item in result["document_check_findings"]],
                             [("PENDING", "document-check-comparison")])
            self.assertEqual(result["executed_check_count"], 0)
            self.assertFalse(result["business_checks_executed"])
            return result

        self.assertNotIn("capability_index_refresh", check(2, "PENDING"))
        for path in outside:
            with self.subTest(outside=path):
                (top / path).write_text("VALUE = 9\n")
                self.assertNotIn("capability_index_refresh", check(1, "FAIL"))
                self.run_command("git", "restore", "--", path, cwd=top)

        self.write("a.py", "VALUE = 0\n")
        self.assertEqual(self.run_command("git", "diff", "--name-only", "HEAD", cwd=top), "component/a.py")
        preview = self.index("--base", base)["refresh"]
        self.assertEqual(preview["status"], "refresh_needed")
        self.assertEqual(check(1, "FAIL")["capability_index_refresh"], preview)
        self.assertEqual({path: (self.root / path).read_bytes() for path in original}, original)

    def test_registered_document_input_protects_exact_host_and_an_independent_host_is_idempotent(self):
        host = "manual/route-policy.md"
        separate = "manual/navigation/route-policy.md"
        original = b"# Native routing rules\r\nallow=true\r\n"
        self.write(host, original)
        self.write(separate, b"# Human entrance\n")
        self.init("--path", "capability_index=" + host)
        self.register()
        policy = self.document_binding(self.read_json(".ai/policy.json"), host, original)
        self.write_json(".ai/policy.json", policy)
        base = self.commit("Review the native command and its exact input")
        inputs = [self.root / name for name in (host, separate, ".ai/policy.json")]
        before = [path.read_bytes() for path in inputs]
        self.assertFalse(self.index()["changed"])
        self.assertEqual([path.read_bytes() for path in inputs], before)
        self.assert_document_host_protected(host, original)
        self.assertEqual(self.git("status", "--porcelain"), "")
        checked = self.ark("check", "--base", base)
        self.assertEqual(checked["executed_check_count"], 0)
        self.assertFalse(checked["business_checks_executed"])

        policy["paths"]["capability_index"] = separate
        self.write_json(".ai/policy.json", policy)
        self.assertTrue(self.index("--write")["changed"])
        published = (self.root / separate).read_bytes()
        self.assertFalse(self.index("--write")["changed"])
        self.assertEqual((self.root / separate).read_bytes(), published)
        self.assertEqual((self.root / host).read_bytes(), original)
        self.run_command(sys.executable, "native/verify_rules.py")

    def test_adopted_host_stays_protected_after_candidate_removes_committed_binding(self):
        host = "manual/rules.md"
        self.write(host, b"# Routing rules\n")
        self.init("--path", "capability_index=" + host)
        self.register()
        self.assertTrue(self.index("--write")["changed"])
        adopted = (self.root / host).read_bytes()
        former = self.read_json(".ai/policy.json")
        self.write_json(".ai/policy.json", self.document_binding(self.read_json(".ai/policy.json"), host, adopted))
        self.commit("Review the native validator and its input after index adoption")
        self.write("a.py", "VALUE = 123\n")
        self.assert_document_host_protected(host, adopted)
        self.write_json(".ai/policy.json", former)
        self.assert_document_host_protected(host, adopted)
        self.git("add", ".ai/policy.json")
        self.assert_document_host_protected(host, adopted)

    def test_staged_only_registration_and_unreadable_index_binding_protect_the_host(self):
        host = "manual/rules.md"
        original = b"# Routing rules\n"
        self.write(host, original)
        self.init("--path", "capability_index=" + host)
        self.register()
        former = self.read_json(".ai/policy.json")
        self.commit("Ordinary project without a native document registration")
        self.write_json(".ai/policy.json", self.document_binding(self.read_json(".ai/policy.json"), host, original))
        self.git("add", ".ai/policy.json")
        self.write_json(".ai/policy.json", former)
        self.assert_document_host_protected(host, original)

        self.write(".ai/policy.json", "Not a policy\n")
        self.git("add", ".ai/policy.json")
        self.write_json(".ai/policy.json", former)
        preview = self.index(codes=(2,))
        self.assertFalse(preview["changed"])
        self.assertTrue(any(finding["code"] == "capability-input-registration" for finding in preview["findings"]))
        error = self.index("--write", codes=(1,))["error"]
        self.assertIn(host, error)
        self.assertIn("document check", error)
        self.assertEqual((self.root / host).read_bytes(), original)

    def test_active_comparison_protects_nested_project_and_requires_fresh_evidence(self):
        host = "manual/rules.md"
        original = b"# Native rules\r\nallow=true\r\n"
        sibling = "manual/other/rules.md"
        (self.root / ".git").rename(self.workspace / ".git")
        self.write(host, original)
        self.write(sibling, b"# Human entrance\n")
        self.init("--path", "capability_index=" + host)
        self.register()
        ordinary = self.read_json(".ai/policy.json")
        bound = self.document_binding(self.read_json(".ai/policy.json"), host, original)
        self.write_json(".ai/policy.json", bound)
        baseline = self.commit("Reviewed exact native registration")
        self.assertIn("native-rules", self.git("show", baseline + ":consumer/.ai/policy.json"))
        self.git("branch", "reviewed-input", baseline)
        self.git("switch", "-qc", "proposal")
        self.ark("change", "new", "route-input", "--kind", "maintenance", "--scope", ".")
        self.ark("change", "activate", "route-input")
        self.write_json(".ai/policy.json", ordinary)
        proposal = self.commit("Propose removing the binding")
        report = self.ark("verify", "--phase", "structure", "--change", "route-input", "--base", "reviewed-input",
                          codes=(0, 2))
        self.assertEqual(report["comparison_ref"], baseline)
        self.assertEqual(report["source_ref"], proposal)
        self.assertEqual(report["checks"], [])
        self.assertFalse(self.index()["changed"])
        self.assert_document_host_protected(host, original)
        self.assert_document_host_protected(host, original, "--base", baseline)
        disagreements = self.index("--write", "--base", "HEAD", codes=(1,))["error"]
        self.assertIn("disagrees with the current verification receipt", disagreements)

        # The index can still report other conflicts while fresh comparison evidence exists.
        bad_index = {**ordinary, "schema_version": 99}
        self.write_json(".ai/policy.json", bad_index)
        self.git("add", ".ai/policy.json")
        self.write_json(".ai/policy.json", ordinary)
        self.assertIn("Invalid index policy", self.index("--write", codes=(1,))["error"])
        self.git("restore", "--staged", ".ai/policy.json")

        runtime = f".ai/runtime/runs/{report['run_id']}/result.json"
        saved = (self.root / runtime).read_bytes()
        (self.root / runtime).unlink()
        preview = self.index(codes=(2,))
        self.assertIn("--base REV", preview["findings"][-1]["message"])
        self.assertFalse(preview["changed"])
        self.assertIn("Missing or stale", self.index("--write", codes=(1,))["error"])
        self.assert_document_host_protected(host, original, "--base", baseline)
        self.write(runtime, saved)
        self.git("branch", "-f", "reviewed-input", "HEAD")
        self.assertIn("Missing or stale", self.index("--write", codes=(1,))["error"])
        self.assert_document_host_protected(host, original, "--base", baseline)
        self.git("branch", "-f", "reviewed-input", baseline)
        self.write("README.md", "# New commit after verification\n")
        self.commit("Advance proposal beyond the verified revision")
        self.assertIn("Missing or stale", self.index("--write", codes=(1,))["error"])
        self.assert_document_host_protected(host, original, "--base", baseline)
        ordinary["paths"]["capability_index"] = sibling
        self.write_json(".ai/policy.json", ordinary)
        self.assertTrue(self.index("--write", "--base", baseline)["changed"])
        self.assertFalse(self.index("--write", "--base", baseline)["changed"])
        self.assertEqual((self.root / host).read_bytes(), original)

    def test_policy_schema_must_be_supported_in_every_visible_copy(self):
        host = "manual/rules.md"
        original = b"# Human entrance\n"
        self.write(host, original)
        self.init("--path", "capability_index=" + host)
        self.register()
        policy = self.read_json(".ai/policy.json")
        self.write_json(".ai/policy.json", policy)
        clean = self.commit("Supported v1 with empty bindings")
        cases = [("worktree", 99), ("index", None), ("HEAD", True), ("comparison", 1.0)]
        for source, schema in cases:
            with self.subTest(source=source, schema=schema):
                self.git("reset", "--hard", clean)
                unsupported = {**policy, "schema_version": schema}
                if schema is None:
                    unsupported.pop("schema_version")
                self.write_json(".ai/policy.json", unsupported)
                args = []
                if source == "index":
                    self.git("add", ".ai/policy.json")
                elif source in ("HEAD", "comparison"):
                    unsupported_revision = self.commit("Policy from unsupported schema")
                    if source == "comparison":
                        args = ["--base", unsupported_revision]
                if source != "worktree":
                    self.write_json(".ai/policy.json", policy)
                    if source == "HEAD":
                        self.git("add", ".ai/policy.json")
                    elif source == "comparison":
                        self.commit("Restore supported policy in candidate")
                    preview = self.index(*args, codes=(2,))
                    self.assertFalse(preview["changed"])
                    self.assertIn(f"Invalid {source} policy", preview["findings"][-1]["message"])
                else:
                    self.assertIn("Unsupported policy schema_version", self.index(codes=(1,))["error"])
                error = self.index("--write", *args, codes=(1,))["error"]
                self.assertIn("Unsupported policy schema_version", error)
                self.assertEqual((self.root / host).read_bytes(), original)
        self.assertTrue(self.index("--write", "--base", clean)["changed"])
        self.assertFalse(self.index("--write", "--base", clean)["changed"])

    def comparison_fixture(self, changes="openspec/changes"):
        host = "manual/route-policy.md"
        original = b"# Native routing rules\r\nallow=true\r\n"
        self.write(host, original)
        self.init("--path", "capability_index=" + host, "--path", "changes=" + changes)
        self.register()
        ordinary = self.read_json(".ai/policy.json")
        older = self.commit("Ordinary policy")
        bound = self.document_binding(self.read_json(".ai/policy.json"), host, original)
        self.write_json(".ai/policy.json", bound)
        reviewed = self.commit("Bind the native input")
        self.git("switch", "-qc", "proposal")
        self.write_json(".ai/policy.json", ordinary)
        change = "route-input"
        self.ark("change", "new", change, "--kind", "maintenance", "--scope", ".")
        pointer = self.ark("change", "activate", change)["pointer"]
        directory = f"{changes}/{change}"
        for name in ("proposal.md", "design.md", "tasks.md"):
            path = self.root / directory / name
            path.write_text(path.read_text().replace("<!-- ARK:FILL -->", "Retain exact native validation inputs."))
        head = self.commit("Propose a change to the registration")
        return host, original, change, directory, pointer, head, older, reviewed

    def test_comparison_uses_supported_phases_and_ordered_runtime_receipts(self):
        host, original, change, directory, _, head, older, reviewed = self.comparison_fixture()
        receipt = self.root / directory / "verification.json"
        document = self.root / directory / "verify-report.md"

        def verify(phase, base):
            report = self.ark("verify", "--phase", phase, "--change", change, "--base", base, codes=(0, 1, 2))
            self.assertEqual(report["source_ref"], head)
            return report

        previous = verify("structure", older)
        retired_result = self.root / ".ai/runtime/runs" / previous["run_id"] / "result.json"
        retired_document = document.read_bytes()
        for phase in ("specification", "ready", "delivery", "specification"):
            with self.subTest(phase=phase):
                current = verify(phase, reviewed)
                self.assertEqual(current["previous_verification_runs"], [previous["run_id"]])
                if phase == "specification":
                    self.assertEqual((current["status"], current["checks"]), ("PASS", []))
                self.assert_document_host_protected(host, original)
                self.assertIn("disagrees", self.index("--write", "--base", older, codes=(1,))["error"])
                previous = current
        newest_document = document.read_bytes()
        latest_result = self.root / ".ai/runtime/runs" / current["run_id"] / "result.json"

        # A valid older JSON mirror and edited timestamps cannot replace a later raw receipt.
        retired = json.loads(retired_result.read_bytes())
        retired["run_started"] = retired["run_finished"] = "2099-01-01T00:00:00+00:00"
        retired_result.write_text(json.dumps(retired))
        receipt.write_bytes(retired_result.read_bytes())
        self.assertFalse(self.index()["changed"])
        self.assert_document_host_protected(host, original, "--base", reviewed)
        self.assertIn("disagrees", self.index("--write", "--base", older, codes=(1,))["error"])
        for markdown, raw_present in ((retired_document, True), (newest_document, False)):
            with self.subTest(raw_present=raw_present):
                document.write_bytes(markdown)
                if not raw_present:
                    latest_result.unlink()
                preview = self.index(codes=(2,))
                self.assertIn("latest verification receipt", preview["findings"][-1]["message"])
                self.assertIn("latest verification receipt", self.index("--write", "--base", older, codes=(1,))["error"])
                self.assertEqual((self.root / host).read_bytes(), original)
                self.run_command(sys.executable, "native/verify_rules.py")

        # A fresh authorized verification can deliberately choose another base.
        verify("specification", older)
        separate = "manual/independent/route-policy.md"
        self.write(separate, "# Independent entrance\n")
        policy = self.read_json(".ai/policy.json")
        policy["paths"]["capability_index"] = separate
        self.write_json(".ai/policy.json", policy)
        self.assertTrue(self.index("--write", "--base", older)["changed"])
        self.assertFalse(self.index("--write", "--base", older)["changed"])
        self.assertEqual((self.root / host).read_bytes(), original)

    def test_mapped_archive_root_keeps_active_navigation_execution_and_pointer_identity(self):
        changes = "native/archive"
        host, original, change, directory, pointer, _, older, reviewed = self.comparison_fixture(changes)
        run = self.ark("verify", "--phase", "delivery", "--change", change, "--base", reviewed,
                       "--check", "check-a", codes=(0, 1, 2))
        self.assertTrue(any(check.get("name") == "check-a" and check.get("command_status") == "PASS"
                            for check in run["checks"]))
        self.assertEqual(self.ark("context")["active_change"], change)
        projection = self.index()
        self.assertEqual(projection["rows"][0]["latest_execution"]["run_id"], run["run_id"])
        self.assertEqual(projection["rows"][0]["latest_execution"]["change"], change)
        self.assertIn(directory, {item["path"] for item in projection["work"]["candidates"]})
        self.assert_document_host_protected(host, original)

        valid = self.read_json(pointer)
        for mutation in ({k: v for k, v in valid.items() if k != "change"},
                         {**valid, "session": "other"}, {**valid, "branch": "other"}):
            self.write_json(pointer, mutation)
            preview = self.index(codes=(2,))
            self.assertFalse(preview["changed"])
            self.assertIn("pointer", preview["findings"][-1]["message"])
            self.assertIn("pointer", self.index("--write", "--base", older, codes=(1,))["error"])
            self.assertEqual((self.root / host).read_bytes(), original)
        self.write_json(pointer, valid)
        self.run_command(sys.executable, "native/verify_rules.py")

        target = self.root / changes / "archive" / "2026-11-27-route-input"
        target.parent.mkdir()
        (self.root / directory).rename(target)
        archived = self.index()
        self.assertIsNone(self.ark("context")["active_change"])
        self.assertEqual(archived["work"]["candidates"], [])
        self.assertNotEqual(archived["rows"][0]["candidate"].get("run_id"), run["run_id"])
        self.assertEqual((self.root / host).read_bytes(), original)

    def test_document_binding_added_during_render_is_rechecked_before_publication(self):
        from agent_repo_kit import core

        host = "manual/rules.md"
        original = b"# Routing rules\n"
        self.write(host, original)
        self.init("--path", "capability_index=" + host)
        self.register()
        self.commit("Ordinary project without a native document registration")
        former = (self.root / ".ai/policy.json").read_bytes()
        registered = self.document_binding(self.read_json(".ai/policy.json"), host, original)
        p = core.policy_at(self.root)
        render = core.capability_index_markdown

        def stage_binding(*args):
            self.write_json(".ai/policy.json", registered)
            self.git("add", ".ai/policy.json")
            self.write(".ai/policy.json", former)
            return render(*args)

        with patch.object(core, "capability_index_markdown", side_effect=stage_binding):
            with self.assertRaisesRegex(core.KitError, r"manual/rules\.md.*native-rules"):
                core.capability_index(self.root, p, write=True)
        self.assertEqual((self.root / host).read_bytes(), original)

    def test_without_git_preserves_ordinary_adoption_and_current_document_binding(self):
        host = "manual/rules.md"
        self.write(host, b"# Routing rules\n")
        self.init("--path", "capability_index=" + host)
        self.register()
        (self.root / ".git").rename(self.workspace / "git-metadata")
        marker = self.workspace / ".git"
        marker.mkdir()
        self.assertTrue(self.index("--write")["changed"])
        adopted = (self.root / host).read_bytes()
        (marker / "HEAD").write_text("corrupt parent Git metadata\n")
        self.assertIn("Cannot read the project Git worktree", self.index("--write", codes=(1,))["error"])
        self.assertEqual((self.root / host).read_bytes(), adopted)
        (marker / "HEAD").unlink()
        self.write_json(".ai/policy.json", self.document_binding(self.read_json(".ai/policy.json"), host, adopted))
        self.assert_document_host_protected(host, adopted)

    def test_native_command_inputs_refuse_adoption_and_keep_exact_bytes(self):
        host = "manual/rules.md"
        original = b"# Production input\nallowed=true\n"
        self.write(host, original)
        self.init("--path", "capability_index=" + host)
        self.register()
        (self.root / "alias").symlink_to("manual", target_is_directory=True)
        (self.root / "manual/nested").mkdir()
        (self.root / "nested-alias").symlink_to("manual/nested", target_is_directory=True)
        self.write("tests/read_rules.py", """import json
import os
from pathlib import Path
import sys

path = sys.argv[-1].partition("=")[2] or sys.argv[-1]
passed = Path(path).read_bytes() == b"# Production input\\nallowed=true\\n"
report = {"schema_version": 1, "run_id": os.environ["ARK_RUN_ID"],
          "cases": [{"id": "a-value", "status": "PASS" if passed else "FAIL"}]}
Path(os.environ["ARK_CASE_REPORT"]).write_text(json.dumps(report))
raise SystemExit(0 if passed else 1)
""")
        forms = (
            (".", ["--rules=" + host]),
            (".", ["--rules", "./manual/./rules.md"]),
            ("tests", ["--rules=../manual/rules.md"]),
            (".", [str(self.root / host)]),
            (".", ["--rules=alias/rules.md"]),
            (".", ["--rules=nested-alias/../rules.md"]),
            (".", ["-r=manual/rules.md"]),
        )
        policy = self.read_json(".ai/policy.json")
        policy["exclude"].append("manual")
        check = next(item for item in policy["checks"] if item["name"] == "check-a")
        for cwd, arguments in forms:
            with self.subTest(cwd=cwd, arguments=arguments):
                check["cwd"] = cwd
                script = "read_rules.py" if cwd == "tests" else "tests/read_rules.py"
                check["argv"] = ["{python}", script, *arguments]
                self.write_json(".ai/policy.json", policy)
                run = self.ark("baseline", "verify", "--check", "check-a", codes=(2,))
                result = self.index("--write", codes=(1,))
                self.assertIn("runtime input", result["error"])
                self.assertEqual((self.root / host).read_bytes(), original)
                self.assertEqual(self.index()["rows"][0]["candidate"]["run_id"], run["run_id"])
                self.assertEqual(self.index()["rows"][0]["candidate"]["status"], "PASS")
                rerun = self.ark("baseline", "verify", "--check", "check-a", codes=(2,))
                a_result = next(item for item in rerun["checks"] if item["name"] == "check-a")
                self.assertEqual(a_result["command_status"], "PASS")
        self.write(host, b"# Change an excluded, explicitly invoked input\n")
        a = self.index()["rows"][0]
        self.assertEqual(a["candidate"]["status"], "STALE")
        self.assertIn(host, a["candidate"]["changed_inputs"])

    def test_missing_latest_binding_blocks_only_its_known_scope(self):
        self.init()
        self.register()
        script = (self.root / "tests/a.py").read_text()
        self.write("tests/a.py", script.replace("passed = actual == 97",
                   'passed = actual == 97 and os.environ.get("CAPABILITY_FIXTURE_SERVICE") == "up"'))
        revision = self.commit("Freeze inputs for distinct service outcomes")
        with patch.dict(os.environ, {"CAPABILITY_FIXTURE_SERVICE": "up"}):
            passed = self.ark("baseline", "verify", "--check", "check-a", codes=(2,))
            other = self.ark("baseline", "verify", "--check", "check-b", codes=(2,))
        with patch.dict(os.environ, {"CAPABILITY_FIXTURE_SERVICE": "down"}):
            failed = self.ark("baseline", "verify", "--check", "check-a", codes=(1,))
        a, b = self.index()["rows"]
        self.assertEqual((a["candidate"]["status"], a["candidate"]["source_ref"]), ("FAIL", revision))
        self.assertEqual(b["candidate"]["run_id"], other["run_id"])
        retained_b = b["latest_execution"]
        envelope = self.root / failed["inputs"]["path"]
        data = envelope.read_bytes()
        for binding in (None, b"{bad json", b"{}"):
            with self.subTest(binding=binding):
                envelope.unlink(missing_ok=True)
                if binding is not None:
                    envelope.write_bytes(binding)
                a, b = self.index()["rows"]
                self.assertEqual((a["candidate"]["status"], a["candidate"]["run_id"]), ("PENDING", failed["run_id"]))
                self.assertEqual(a["latest_execution"]["run_id"], passed["run_id"])
                self.assertEqual(b["candidate"]["status"], "PASS")
                self.assertEqual(b["latest_execution"], retained_b)
                self.assertEqual(b["freshness"]["status"], "current")
        envelope.write_bytes(data)
        result_path = self.root / failed["result"]
        result_bytes = result_path.read_bytes()
        result_path.unlink()
        a, b = self.index()["rows"]
        self.assertEqual((a["candidate"]["status"], b["candidate"]["status"]), ("PENDING", "PENDING"))
        self.assertEqual(b["latest_execution"], retained_b)
        self.assertEqual(b["freshness"]["status"], "current")
        result_path.write_bytes(result_bytes)
        with patch.dict(os.environ, {"CAPABILITY_FIXTURE_SERVICE": "up"}):
            fresh = self.ark("baseline", "verify", "--check", "check-a", codes=(2,))
        self.assertEqual(self.index()["rows"][0]["candidate"]["run_id"], fresh["run_id"])
        self.assertEqual(self.index()["rows"][0]["candidate"]["status"], "PASS")

    def test_each_current_requirement_needs_its_own_case_mapping(self):
        self.init()
        self.register()
        spec = "openspec/specs/a/spec.md"
        self.write(spec, (self.root / spec).read_text() + """
### Requirement: REQ-A-002 Notify the subscriber

The component SHALL notify its downstream subscriber.

#### Scenario: New value
- **WHEN** a new value arrives
- **THEN** it notifies the subscriber.
""")
        document = "docs/baseline/capabilities.json"
        mapping = self.read_json(document)
        next(item for item in mapping["capabilities"] if item["id"] == "A")["requirements"].append("REQ-A-002")
        self.write_json(document, mapping)
        self.ark("baseline", "coverage-record", "--document", document, "--reviewer", "fixture reviewer", codes=(0, 2))
        self.ark("baseline", "verify", "--check", "check-a", codes=(2,))
        a = self.index()["rows"][0]
        self.assertEqual(a["candidate"]["status"], "PENDING")
        self.assertEqual(a["candidate"]["cases"], [{"check": "check-a", "id": "a-value", "status": "PASS"}])
        self.assertEqual(a["missing_requirement_mappings"], ["REQ-A-002"])
        self.assertTrue(any("REQ-A-002" in gap for gap in a["gaps"]))
        policy = self.read_json(".ai/policy.json")
        policy["requirements"]["REQ-A-002"] = {"type": "automated", "checks": ["check-a"]}
        self.write_json(".ai/policy.json", policy)
        self.ark("baseline", "verify", "--check", "check-a", codes=(2,))
        self.assertEqual(self.index()["rows"][0]["candidate"]["status"], "PENDING")
        policy["requirements"]["REQ-A-002"]["checks"] = ["notify"]
        policy["checks"].append({"name": "notify", "argv": ["{python}", "tests/notify.py"],
                                 "case_report": {"format": "ark-json", "required_cases": ["notification"]}})
        self.write_json(".ai/policy.json", policy)
        script = (self.root / "tests/a.py").read_text()
        self.write("tests/notify.py", script.replace("a-value", "notification"))
        self.commit("Bind a native case to each requirement")
        self.ark("baseline", "verify", codes=(0,))
        self.assertEqual(self.index()["rows"][0]["candidate"]["status"], "PASS")
        self.write("tests/notify.py", script.replace("a-value", "notification").replace("actual == 97", "actual == 0"))
        self.ark("baseline", "verify", "--check", "notify", codes=(1,))
        a = self.index()["rows"][0]
        self.assertEqual(a["candidate"]["status"], "FAIL")
        self.assertEqual({case["id"]: case["status"] for case in a["candidate"]["cases"]},
                         {"a-value": "NOT_RUN", "notification": "FAIL"})

    def test_navigation_targets_the_existing_document_before_and_after_adoption(self):
        self.init()
        entry = self.root / "AGENTS.md"
        host = self.root / "docs/project-context.md"
        link = "[Capability index](docs/project-context.md)"
        self.assertIn(link, entry.read_text())
        self.assertNotIn("#capability-index", entry.read_text())
        self.assertNotIn("## Capability index", host.read_text())
        self.register()
        self.assertTrue(self.index("--write")["changed"])
        self.assertIn(link, entry.read_text())
        self.assertIn("## Capability index", host.read_text())

    def test_installed_projection_keeps_execution_and_input_currency_distinct(self):
        self.init()
        host = self.root / "docs/project-context.md"
        original = host.read_bytes()
        before = files_hash(self.root)
        empty = self.index("--write")
        self.assertEqual(empty["rows"], [])
        self.assertEqual(files_hash(self.root), before)
        self.register(shared=True)
        self.write_json("docs/baseline/knowledge.json", {"documents": {}})
        self.init()
        revision = self.commit("Freeze project checks and reviewed capability map")
        knowledge = self.ark("baseline", "status")
        self.assertEqual((knowledge["status"], knowledge["documents"]), ("PASS", []))
        structure = self.ark("spec", "validate")
        self.assertEqual(structure["status"], "PASS")
        self.assertFalse(structure["business_checks_executed"])
        self.assertTrue(all(r["candidate"]["status"] == "NOT_RUN" for r in self.index()["rows"]))
        result = self.ark("baseline", "verify", "--check", "check-a", codes=(2,))
        a, b = self.index()["rows"]
        self.assertEqual([a["id"], b["id"]], ["A", "B"])
        self.assertEqual(a["candidate"]["status"], "PASS")
        self.assertEqual(a["latest_execution"]["run_id"], result["run_id"])
        self.assertEqual(a["latest_execution"]["source_ref"], revision)
        self.assertEqual(b["candidate"]["status"], "NOT_RUN")
        self.assertIsNone(b["latest_execution"])
        self.index("--write")
        rendered = host.read_bytes()
        self.assertTrue(rendered.startswith(original))
        self.assertIn(b"../openspec/specs/a/spec.md#L8", rendered)
        self.assertNotIn(result["run_id"].encode(), rendered)
        self.assertEqual(self.index()["rows"][0]["candidate"]["status"], "PASS")
        self.assertFalse(self.index("--write")["changed"])
        self.init()
        self.assertEqual(host.read_bytes(), rendered)
        self.assertEqual(self.index()["rows"][0]["candidate"]["status"], "PASS")
        b_result = self.ark("baseline", "verify", "--check", "check-b", codes=(2,))
        b_observation = self.index()["rows"][1]["latest_execution"]
        self.write("a.py", "VALUE = 0\n")
        a, b = self.index()["rows"]
        self.assertEqual(a["freshness"]["changed"], ["a.py"])
        self.assertEqual(b["freshness"]["status"], "current")
        self.assertEqual(b["candidate"]["status"], "PASS")
        self.assertFalse(b["candidate"]["full_inputs_current"])
        self.assertEqual(b["latest_execution"], b_observation)
        self.assertEqual(a["candidate"]["status"], "STALE")
        self.assertEqual(a["latest_execution"]["source_ref"], revision)
        failed_revision = self.commit("Inject a failing value")
        failure = self.ark("baseline", "verify", "--check", "check-a", codes=(1,))
        a, b = self.index()["rows"]
        self.assertEqual(a["candidate"]["status"], "FAIL")
        self.assertEqual(a["latest_execution"]["source_ref"], failed_revision)
        self.assertEqual(a["latest_execution"]["run_id"], failure["run_id"])
        self.assertEqual(b["latest_execution"]["run_id"], b_result["run_id"])
        self.write("shared.py", "MODE = 'alternate'\n")
        self.assertEqual([r["freshness"]["changed"] for r in self.index()["rows"]],
                         [["a.py", "shared.py"], ["shared.py"]])
        case_proof = next(check for check in failure["checks"] if check["name"] == "check-a")["case_execution"]
        proof = case_proof["report"]
        old_proof = next(check["case_execution"]["report"] for check in result["checks"] if check["name"] == "check-a")
        (self.root / proof).unlink()
        self.assertNotIn(self.index()["rows"][0]["candidate"]["status"], {"PASS", "FAIL"})
        self.write(proof, (self.root / old_proof).read_bytes())
        forged = self.read_json(failure["result"])
        forged["status"] = "PASS"
        self.write_json(failure["result"], forged)
        self.assertNotIn(self.index()["rows"][0]["candidate"]["status"], {"PASS", "FAIL"})
        self.write("a.py", "VALUE = 97\n")
        self.write("shared.py", "MODE = 'normal'\n")
        policy = self.read_json(".ai/policy.json")
        policy["checks"][1]["case_report"]["required_cases"].append("a-unobserved")
        self.write_json(".ai/policy.json", policy)
        partial = self.ark("baseline", "verify", "--check", "check-a", codes=(2,))
        a = self.index()["rows"][0]
        self.assertEqual(a["candidate"]["run_id"], partial["run_id"])
        self.assertEqual(a["candidate"]["status"], "PENDING")
        self.assertEqual({case["id"]: case["status"] for case in a["candidate"]["cases"]},
                         {"a-unobserved": "PENDING", "a-value": "PASS"})
        self.save_fixture_evidence("ordinary", baseline=revision, failed_candidate=failed_revision,
                                   kernel_sha256=files_hash(self.root / "hack/ai")["ark.py"],
                                   knowledge=knowledge, structure=structure, a_run=result, b_run=b_result,
                                   failed_run=failure, partial_run=partial)

    def test_governed_host_preserves_native_bytes_and_rebuilds_without_runtime(self):
        host = "manual/entrance.md"
        original = b"# Native handbook\r\nReferences BQ-027.  "
        self.write(host, original)
        self.write("manual/decisions.md", "BQ-027: preserve public values. Approved by fixture owner.\n")
        self.write("governance/openspec/specs/archive-policy.md", "# Local specification rule\n")
        self.write("openspec/changes/archive/2026-11-26-original/proposal.md", "# Frozen native history\n")
        self.write("openspec/config.yaml", "schema: spec-driven\ncontext: Native rules retained\n")
        self.init("--path", "context=" + host, "--path", "questions=manual/decisions.md",
                  "--path", "specs=governance/openspec/specs")
        self.register(specs="governance/openspec/specs", document="manual/capabilities.json")
        baseline = self.commit("Set up native governance")
        self.write("manual/dirty.md", "Preserve uncommitted native notes.\n")
        before = files_hash(self.root)
        self.assertEqual(self.index()["host"], host)
        self.assertFalse(self.index("--write")["changed"])
        self.assertEqual(files_hash(self.root), before)
        policy = self.read_json(".ai/policy.json")
        policy["paths"]["capability_index"] = host
        self.write_json(".ai/policy.json", policy)
        self.assertTrue(self.index("--write")["changed"])
        rendered = (self.root / host).read_bytes()
        self.assertTrue(rendered.startswith(original))
        self.assertIn(b"../governance/openspec/specs/a/spec.md#L8", rendered)
        after = files_hash(self.root)
        for path in before.keys() - {host, ".ai/policy.json", ".git/index"}:
            self.assertEqual(after[path], before[path], path)
        self.assertFalse((self.root / "docs/baseline/questions.json").exists())
        self.assertFalse((self.root / "docs/project-context.md").exists())
        if cli := shutil.which("openspec"):
            for name in ("a", "b"):
                self.run_command(cli, "validate", name, "--type", "spec", "--strict", "--no-interactive",
                                 cwd=self.root / "governance")
        adopted = self.commit("Adopt one index in the native handbook")
        source = self.root
        clone = self.workspace / "clean"
        self.git("clone", "-q", str(source), str(clone))
        self.root = clone
        self.assertFalse((clone / ".ai/runtime").exists())
        for _ in range(2):
            self.assertFalse(self.index("--write")["changed"])
            self.assertEqual((clone / host).read_bytes(), rendered)
            self.assertEqual(self.git("status", "--porcelain"), "")
        self.root = source
        self.write(host, rendered.replace(b"primary", b"altered"))
        conflict = (source / host).read_bytes()
        self.assertIn("edited", self.index("--write", codes=(1,))["error"].lower())
        self.assertEqual((source / host).read_bytes(), conflict)
        self.write(host, rendered + rendered)
        self.assertIn("duplicate", self.index("--write", codes=(1,))["error"].lower())
        self.assertEqual((source / host).read_bytes(), rendered + rendered)
        self.write(host, rendered)
        self.write("manual/another.md", "# Alternate entrance\n")
        policy["paths"]["capability_index"] = "manual/another.md"
        self.write_json(".ai/policy.json", policy)
        self.assertIn("already belongs", self.index("--write", codes=(1,))["error"])
        self.assertEqual((source / "manual/another.md").read_bytes(), b"# Alternate entrance\n")
        for unsafe in ("governance/openspec/specs/a/spec.md", "manual/decisions.md", "outside.md"):
            if unsafe == "outside.md":
                (source / unsafe).symlink_to(source / host)
            policy["paths"]["capability_index"] = unsafe
            self.write_json(".ai/policy.json", policy)
            self.index("--write", codes=(1,))
            self.assertEqual((source / host).read_bytes(), rendered)
        policy["paths"]["capability_index"] = host
        policy["behavior_paths"] = [host]
        self.write_json(".ai/policy.json", policy)
        self.index("--write", codes=(1,))
        self.assertEqual((source / host).read_bytes(), rendered)
        self.save_fixture_evidence("governed", baseline=baseline, adopted=adopted,
                                   kernel_sha256=files_hash(self.root / "hack/ai")["ark.py"],
                                   host=host, business_checks_executed=0, clean_rebuilds=True)

    def add_independent_native_check(self):
        self.write("openspec/specs/independent/spec.md", """# Independent value

## Purpose
Expose a separate local value that does not depend on relay state or subscriber output.

## Requirements

### Requirement: REQ-INDEPENDENT-001 Return the configured value

The component SHALL return the configured value.

#### Scenario: Read the local value
- **WHEN** a caller reads the value
- **THEN** the independent value is returned
""")
        policy = self.read_json(".ai/policy.json")
        policy["checks"].append({"name": "check-b", "argv": ["{python}", "tests/b.py"],
                                 "case_report": {"format": "ark-json", "required_cases": ["b-value"]}})
        policy["requirements"]["REQ-INDEPENDENT-001"] = {"type": "automated", "checks": ["check-b"]}
        policy["requirements"]["REQ-RELAY-001"]["checks"] = ["ingress"]
        self.write_json(".ai/policy.json", policy)
        document = "docs/baseline/capabilities.json"
        mapping = self.read_json(document)
        mapping["capabilities"].append({"id": "z-independent", "kind": "business", "status": "specified",
                                        "purpose": "Return the local value", "sources": ["b.py"],
                                        "requirements": ["REQ-INDEPENDENT-001"]})
        self.write_json(document, mapping)
        self.ark("baseline", "coverage-record", "--document", document, "--reviewer", "fixture", codes=(0, 2))
        self.commit("Register independent behavior and the native entry check")

    @unittest.skipUnless(shutil.which("openspec"), "native OpenSpec executable unavailable")
    def test_incomplete_native_evidence_retains_obligations_and_attempts(self):
        self.test_two_native_changes_preserve_downstream_and_clean_handoff()
        source = self.root
        first = self.git("log", "-1", "--format=%H", "--grep=^Archive the accepted subscriber observation$")
        second = self.git("log", "-1", "--format=%H", "--grep=^Freeze the repaired batch candidate$")
        archived = self.workspace / "archive-evidence"
        self.git("worktree", "add", "--detach", str(archived), first)
        self.root = archived
        self.add_independent_native_check()
        receipt, = (archived / ".ai/consumer-acceptance").glob("*.json")
        archive, = (archived / "openspec/changes/archive").glob("*-extract-sequence-owner")
        with patch.dict(os.environ, {"PYTHONPATH": str(archived)}):
            complete = self.ark("baseline", "verify")
            both = self.index()["rows"]
            self.assertEqual([row["candidate"]["status"] for row in both], ["PASS", "PASS"])
            known = both[0]["consumers"][0]
            host = archived / self.index("--write")["host"]
            rendered = host.read_bytes()
            for path, variants in ((receipt, (None, b"{broken", b"{}")),
                                   (archive / "behavior-plan.json", (None, b"{}")),
                                   (archive / "native-delivery.json", (None, b"{}"))):
                recorded = path.read_bytes()
                for data in variants:
                    with self.subTest(file=path.name, data=data):
                        path.unlink(missing_ok=True)
                        if data is not None:
                            path.write_bytes(data)
                        index = self.index()
                        relay, independent = index["rows"]
                        self.assertEqual(relay["candidate"]["status"], "PENDING")
                        self.assertEqual(relay["candidate"]["run_id"], complete["run_id"])
                        self.assertEqual(relay["consumers"][0]["archives"], known["archives"])
                        self.assertEqual(independent["candidate"]["status"], "PASS")
                        self.assertTrue(index["findings"])
                        self.assertFalse(self.index("--write")["changed"])
                        self.assertEqual(host.read_bytes(), rendered)
                path.write_bytes(recorded)
                self.assertEqual(self.index()["rows"][0]["candidate"]["status"], "PASS")

            unknown = receipt.parent / "unreadable.json"
            unknown.write_bytes(b"{broken")
            index = self.index()
            self.assertEqual([row["candidate"]["status"] for row in index["rows"]], ["PENDING", "PENDING"])
            self.assertEqual(index["rows"][0]["consumers"][0]["archives"], known["archives"])
            self.assertFalse(self.index("--write")["changed"])
            self.assertEqual(host.read_bytes(), rendered)
            unknown.unlink()

            original_receipt = receipt.read_bytes()
            receipt.unlink()
            observer = archived / "tests/observe.py"
            observer.write_bytes(observer.read_bytes().replace(b"result = relay.output == [3, 1, 2]",
                                                               b"result = relay.output == [44]"))
            failed = self.ark("baseline", "verify", "--check", "transport", codes=(1,))
            relay, independent = self.index()["rows"]
            self.assertEqual((relay["candidate"]["status"], relay["candidate"]["run_id"]), ("FAIL", failed["run_id"]))
            self.assertEqual(independent["candidate"]["status"], "PASS")
            evidence = next(item for item in failed["checks"] if item["name"] == "transport")
            (archived / evidence["case_execution"]["report"]).unlink()
            self.assertEqual(self.index()["rows"][0]["candidate"]["status"], "FAIL")
            (archived / evidence["log"]).unlink()
            self.assertEqual(self.index()["rows"][0]["candidate"]["status"], "PENDING")
            receipt.write_bytes(original_receipt)

        self.root = source
        active = self.workspace / "active-evidence"
        self.git("worktree", "add", "--detach", str(active), second)
        self.root = active
        self.add_independent_native_check()
        change = "add-batch-ingress"
        args = ("verify", "--phase", "delivery", "--change", change, "--base", first)
        with patch.dict(os.environ, {"PYTHONPATH": str(active)}):
            before = self.ark("baseline", "verify")
            self.assertEqual([row["candidate"]["status"] for row in self.index()["rows"]], ["PASS", "PASS"])
            with patch.dict(os.environ, {"CAPABILITY_FIXTURE_REUSE": str(self.workspace / "first-case.json")}):
                newer = self.ark(*args, "--check", "ingress", "--check", "transport", "--check", "batch", codes=(2,))
            mirror = active / f"openspec/changes/{change}/verification.json"
            result = active / f".ai/runtime/runs/{newer['run_id']}/result.json"
            verified = mirror.read_bytes()
            self.assertEqual(result.read_bytes(), verified)
            altered = {**json.loads(verified), "fingerprint": "0" * 64}
            mismatch = json.dumps(altered).encode()
            for path in (mirror, result):
                for data in (None, b"{broken", b"{}", mismatch):
                    with self.subTest(evidence=path.name, data=data):
                        path.unlink(missing_ok=True)
                        if data is not None:
                            path.write_bytes(data)
                        relay, independent = self.index()["rows"]
                        self.assertEqual((relay["candidate"]["status"], relay["candidate"]["run_id"]),
                                         ("PENDING", newer["run_id"]))
                        self.assertEqual(relay["candidate"]["input_binding"], "UNVERIFIED")
                        self.assertEqual(relay["latest_execution"]["run_id"], before["run_id"])
                        self.assertEqual(independent["candidate"]["status"], "PASS")
                path.write_bytes(verified)
                self.assertEqual(self.index()["rows"][0]["candidate"]["run_id"], newer["run_id"])
            mirror.unlink()
            wrong_owner = {**json.loads(verified), "change": "extract-sequence-owner"}
            result.write_text(json.dumps(wrong_owner))
            relay, independent = self.index()["rows"]
            self.assertEqual([row["candidate"]["status"] for row in (relay, independent)], ["PENDING", "PENDING"])
            self.assertEqual(relay["candidate"]["run_id"], newer["run_id"])
            self.assertEqual(relay["candidate"]["scope"], "UNKNOWN")
            result.unlink()
            relay, independent = self.index()["rows"]
            self.assertEqual([row["candidate"]["status"] for row in (relay, independent)], ["PENDING", "PENDING"])
            self.assertEqual(independent["latest_execution"]["run_id"], before["run_id"])
            result.write_bytes(verified)
            fresh = self.ark(*args)
            row = self.index()["rows"][0]
            self.assertEqual((row["candidate"]["status"], row["candidate"]["run_id"]), ("PASS", fresh["run_id"]))

    @unittest.skipUnless(shutil.which("openspec"), "native OpenSpec executable unavailable")
    def test_two_native_changes_preserve_downstream_and_clean_handoff(self):
        from tools.qualify_refactor_continuity import Consumer, adr, check, work

        self.init()
        native = Consumer(self.root, shutil.which("openspec"))
        native.native("init", "--tools", "none", "--no-animation", "--no-copilot-cloud")
        self.write("docs/adr/0001-extract-state.md", adr("Extract sequence ownership",
                   "One state owner preserves deduplication and subscriber order."))
        self.write("relay.py", """class Relay:
    def __init__(self):
        self.seen = set()
        self.output = []

    def accept(self, sequence):
        if sequence in self.seen:
            return False
        self.seen.add(sequence)
        self.output.append(sequence)
        return True
""")
        self.write("tests/observe.py", """import json
import os
from pathlib import Path
import sys
from relay import Relay

name = sys.argv[1]
relay = Relay()
if name == "transport":
    for sequence in (3, 1, 3, 2):
        relay.accept(sequence)
    result = relay.output == [3, 1, 2]
elif name == "ingress":
    result = relay.accept(3) and not relay.accept(3)
else:
    result = relay.accept_many([3, 3, 2]) == [True, False, True]
case = {"id": name + "-case", "status": "PASS" if result else "FAIL"}
run_id = os.environ["ARK_RUN_ID"]
if os.environ.get("CAPABILITY_FIXTURE_REUSE"):
    Path(sys.argv[2]).write_bytes(Path(os.environ["CAPABILITY_FIXTURE_REUSE"]).read_bytes())
else:
    Path(sys.argv[2]).write_text(json.dumps({"schema_version": 1, "run_id": run_id, "cases": [case]}))
raise SystemExit(0 if result else 1)
""")
        self.write("tests/subscriber.md", "# Subscriber\nPreserve ordered, deduplicated delivery.\n")
        checks = [{**check(name), "case_report": {"format": "ark-json", "required_cases": [name + "-case"]}}
                  for name in ("ingress", "transport")]
        requirements = {"REQ-RELAY-001": {"type": "automated", "checks": ["transport"]}}
        self.policy(checks=checks, requirements=requirements, source_paths=["relay.py", "state.py", "a.py", "b.py"])
        native.review_original(["relay.py"])
        base = self.commit("Freeze original relay and subscriber observation")
        first = "extract-sequence-owner"
        first_path = work(native, first, "refactor", "Move sequence state into one owner.", ["relay.py", "state.py"],
                          "relay", "Ordered subscription (REQ-RELAY-001)",
                          ("The relay SHALL deliver distinct sequences in arrival order.", "Repeated sequences",
                           "sequences 3, 1, 3, 2 arrive", "the subscriber receives 3, 1, 2 in order"))
        delta = self.root / first_path / "specs/relay/spec.md"
        delta.write_text("## Purpose\nPreserve arrival order while removing duplicate sequences.\n\n" + delta.read_text())
        with (self.root / first_path / "proposal.md").open("a") as proposal:
            proposal.write("\nADR: docs/adr/0001-extract-state.md\n")
        case = {"id": "ORDER-01", "effect": "preserve", "source": "REQ-RELAY-001",
                "expected": "Subscriber retains arrival order after sequence deduplication.",
                "checks": ["transport"], "fixtures": ["tests/observe.py"],
                "observation_inputs": ["tests/subscriber.md"], "observations": {"transport": ["transport-case"]}}
        plan = {"continuity": ["relay.py", "state.py"], "consumers": {"subscriber": [case["id"]]}, "cases": [case]}
        self.write_json(first_path + "/behavior-plan.json", plan)
        original = native.verify("original", first, "ready", base)
        self.write("state.py", """class SequenceState:
    def __init__(self):
        self.seen = set()

    def accept(self, sequence):
        if sequence in self.seen:
            return False
        self.seen.add(sequence)
        return True
""")
        self.write("relay.py", """from state import SequenceState


class Relay:
    def __init__(self):
        self.state = SequenceState()
        self.output = []

    def accept(self, sequence):
        if not self.state.accept(sequence):
            return False
        self.output.append(sequence)
        return True
""")
        first_revision = self.commit("Freeze the state extraction candidate")
        first_run = native.verify("first candidate", first, "delivery", base)
        self.assertEqual(first_run["source_ref"], first_revision)
        self.assertNotEqual(first_run["run_id"], original["run_id"])
        first_raw = next(row["case_execution"]["report"] for row in first_run["checks"] if row["name"] == "transport")
        old_result = self.workspace / "first-case.json"
        old_result.write_bytes((self.root / first_raw).read_bytes())
        first_archive = native.archive(first)
        native.native("validate", "relay", "--type", "spec", "--strict", "--no-interactive")
        native.review_original(["relay.py", "state.py"])
        self.write_json("docs/baseline/capabilities.json", {"capabilities": [
            {"id": "relay", "kind": "business", "purpose": "Deliver ordered subscriptions",
             "status": "specified", "sources": ["relay.py", "state.py"], "requirements": ["REQ-RELAY-001"]}]})
        self.ark("baseline", "coverage-record", "--document", "docs/baseline/capabilities.json",
                 "--reviewer", "fixture owner", codes=(0, 2))
        old = self.commit("Archive the accepted subscriber observation")
        frozen_archive = files_hash(self.root / first_archive)
        clean = self.workspace / "second-worktree"
        self.git("worktree", "add", "--detach", str(clean), old)
        native.root = self.root = clean
        self.assertFalse((clean / ".ai/runtime").exists())
        relay, = self.index()["rows"]
        self.assertEqual(relay["consumers"][0]["id"], "subscriber")
        self.assertEqual(relay["history"][0]["run_id"], first_run["run_id"])
        self.assertEqual(relay["history"][0]["source_ref"], first_revision)
        self.assertNotEqual(relay["candidate"]["status"], "PASS")

        second = "add-batch-ingress"
        second_path = work(native, second, "feature", "Provide a batch entry over scalar ingress.", ["relay.py"],
                           "batch", "Batch observations (REQ-RELAY-002)",
                           ("The relay SHALL retain scalar decisions in a batch.", "A repeated sequence",
                            "a batch includes one duplicate", "the second input is rejected"), feature_only=True)
        delta = self.root / second_path / "specs/batch/spec.md"
        delta.write_text("## Purpose\nExpose ordered scalar outcomes when several inputs arrive through the batch interface.\n\n" + delta.read_text())
        discovery = native.ark("check", "--base", old)
        self.assertFalse(discovery["business_checks_executed"])
        self.assertEqual(self.index()["rows"][0]["history"][0]["run_id"], first_run["run_id"])
        self.assertNotEqual(self.index()["rows"][0]["candidate"]["status"], "PASS")
        self.assertEqual(self.ark("context")["active_change"], second)
        self.assertEqual(self.index()["work"]["candidates"][0]["next"], second_path + "/tasks.md")
        batch = {**check("batch", "delivery"), "case_report": {"format": "ark-json", "required_cases": ["batch-case"]}}
        requirements["REQ-RELAY-002"] = {"type": "automated", "checks": ["batch"]}
        self.policy(checks=[*checks, batch], requirements=requirements)
        target = {"id": "BATCH-01", "effect": "target", "source": "REQ-RELAY-002",
                  "expected": "Scalar decisions remain valid in a batch.", "checks": ["batch"],
                  "observations": {"batch": ["batch-case"]}}
        self.write_json(second_path + "/behavior-plan.json", {**plan, "cases": [case, target]})
        self.write(second_path + "/tasks.md", "## Implementation\n- [x] Run ingress and subscriber observations.\n")
        native.verify("second original", second, "ready", old)
        scalar = (clean / "relay.py").read_text()
        implemented = scalar + "\n    def accept_many(self, sequences):\n        return [self.accept(item) for item in sequences]\n"
        self.write("relay.py", implemented.replace("        self.output.append(sequence)", "        self.output.insert(0, sequence)"))
        regression = native.ark("check", "--base", old, state="FAIL")
        self.assertTrue(regression["business_checks_executed"])
        failed, = [item for item in regression["changes"] if item.get("change") == second]
        self.assertEqual({row["name"]: row["status"] for row in failed["checks"]},
                         {"ingress": "PASS", "transport": "FAIL", "batch": "PASS"})
        self.assertTrue(failed["inherited_consumers"])
        self.assertEqual(self.index()["rows"][0]["latest_execution"]["status"], "FAIL")
        self.write("relay.py", implemented)
        second_revision = self.commit("Freeze the repaired batch candidate")
        native.environment["CAPABILITY_FIXTURE_REUSE"] = str(old_result)
        stale = native.ark("check", "--base", old, state="PENDING")
        del native.environment["CAPABILITY_FIXTURE_REUSE"]
        stale_change, = [item for item in stale["changes"] if item.get("change") == second]
        self.assertNotEqual(stale_change["status"], "PASS")
        recovered = native.ark("check", "--base", old)
        fresh_run, = [item for item in recovered["changes"] if item.get("change") == second]
        self.assertNotIn(fresh_run["run_id"], {first_run["run_id"], failed["run_id"], stale_change["run_id"]})
        self.assertEqual(recovered["executed_check_count"], 3)
        self.assertEqual(self.read_json(second_path + "/verification.json")["source_ref"], second_revision)
        self.assertEqual(self.index()["rows"][0]["latest_execution"]["source_ref"], second_revision)
        second_archive = native.archive(second)
        native.native("validate", "batch", "--type", "spec", "--strict", "--no-interactive")
        self.assertEqual(files_hash(clean / first_archive), frozen_archive)
        archive_revision = self.commit("Archive the batch Change and its new downstream check")
        outputs = []
        for index in range(2):
            fresh = self.workspace / f"rebuild-{index}"
            self.git("worktree", "add", "--detach", str(fresh), archive_revision)
            self.root = fresh
            self.assertFalse((fresh / ".ai/runtime").exists())
            self.assertTrue(self.index("--write")["changed"])
            outputs.append((fresh / "docs/project-context.md").read_bytes())
            self.assertEqual(self.git("status", "--porcelain"), "M docs/project-context.md")
            self.root = clean
        self.assertEqual(outputs[0], outputs[1])
        self.index("--write")
        self.commit("Persist rebuildable capability navigation")
        clone = self.workspace / "handoff"
        self.git("clone", "-q", str(clean), str(clone))
        native.root = self.root = clone
        self.assertFalse((clone / ".ai/runtime").exists())
        relay, = self.index()["rows"]
        self.assertEqual([item["run_id"] for item in relay["history"]], [first_run["run_id"], fresh_run["run_id"]])
        self.assertTrue(any(path.startswith(second_archive) for path in relay["consumers"][0]["archives"]))
        self.assertIn("docs/adr/0001-extract-state.md", relay["evidence"])
        for _ in range(2):
            self.assertFalse(self.index("--write")["changed"])
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(files_hash(clone / first_archive), frozen_archive)
        obligations_root = self.workspace / "obligations"
        self.git("clone", "-q", str(clone), str(obligations_root))
        self.root = obligations_root
        policy = self.read_json(".ai/policy.json")
        policy["requirements"]["REQ-RELAY-001"]["checks"] = ["ingress"]
        self.write_json(".ai/policy.json", policy)
        self.ark("baseline", "coverage-record", "--document", "docs/baseline/capabilities.json",
                 "--reviewer", "fixture owner", codes=(0, 2))
        self.commit("Map the entry requirement separately from the accepted subscriber")
        with patch.dict(os.environ, {"PYTHONPATH": str(obligations_root)}):
            ingress_only = self.ark("baseline", "verify", "--check", "ingress", codes=(2,))
            row, = self.index()["rows"]
            self.assertEqual(row["candidate"]["status"], "PENDING")
            self.assertEqual(row["candidate"]["run_id"], ingress_only["run_id"])
            self.assertEqual({case["check"]: case["status"] for case in row["candidate"]["cases"]},
                             {"ingress": "PASS", "transport": "NOT_RUN"})
            self.assertEqual(row["history"], relay["history"])
            complete = self.ark("baseline", "verify")
            row, = self.index()["rows"]
            self.assertEqual((row["candidate"]["status"], row["candidate"]["run_id"]), ("PASS", complete["run_id"]))
        self.root = clone
        for name in ("overlap-first", "overlap-second"):
            native.native("new", "change", name, "--json")
            self.write(f"openspec/changes/{name}/proposal.md", "# Overlap\nKind: maintenance\nScope: `relay.py`\n")
        self.write("relay.py", implemented + "\n# In-scope working change.\n")
        work = self.index()["work"]
        self.assertTrue(work["ambiguous"])
        self.assertEqual(work["overlaps"]["relay.py"], ["overlap-first", "overlap-second"])
        if os.environ.get("ARK_CAPABILITY_TEST_EVIDENCE"):
            Path(os.environ["ARK_CAPABILITY_TEST_EVIDENCE"]).write_text(json.dumps({
                "baseline": base, "first_candidate": first_revision, "second_candidate": second_revision,
                "kernel_sha256": native.artifact("hack/ai/ark.py")["sha256"],
                "native_openspec": native.native("--version"), "first_archive": first_archive,
                "structure_before_candidate": discovery, "fixture_cli": self.commands,
                "second_archive": second_archive, "native_runs": native.runs, "regression": regression,
                "stale_report": stale, "recovery": recovered, "handoff": relay, "overlap": work,
            }, indent=2) + "\n")


if __name__ == "__main__":
    unittest.main()
