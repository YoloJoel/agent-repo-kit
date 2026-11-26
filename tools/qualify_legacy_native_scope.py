"""Recreate historical scope evidence with the installers that originally wrote it."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from qualify_refactor_continuity import (BASE, ROOT, Consumer, code_set, prepare_runtime_preservation,
                                        resolved_native_scope, sha, text_json)

SCRIPTS = "skills/initialize-repo/scripts"
TRANSITION = "ef7b8e9aef8969194bc0d0f10b426c2cb9808e5b"
PREVIOUS = "82c1901728033f0b10208b23a489efbce003caea"
R13 = "43a060556f7d15dd65f1603b4c0ddeff75fb38ee"
R14 = "db695ac4032fadec7c7cf9a2dd551b2609d15cd6"
BODY = "config/settings.md"
OBSERVER = """import json, os, sys
from pathlib import Path

assert Path("config/settings.md").read_text().startswith("# Settings")
Path(sys.argv[1]).write_text(json.dumps({"schema_version": 1, "run_id": os.environ["ARK_RUN_ID"],
                                       "cases": [{"id": "reads-settings", "status": "PASS"}]}))
"""
PLAN = {"continuity": ["config"], "consumers": {"settings-reader": ["SETTINGS"]},
        "cases": [{"id": "SETTINGS", "effect": "preserve", "source": BODY,
                   "expected": "The settings header remains readable.", "fixtures": ["tests/observe.py"],
                   "checks": ["observe"], "observations": {"observe": ["reads-settings"]}}]}
EMPTY_PLAN = {"consumers": {}, "cases": []}


def saved_installer(workspace, revision):
    path = workspace / revision[:7]
    path.mkdir()
    for name in ("engine.py", "initialize.py", "resources.json"):
        (path / name).write_bytes(subprocess.check_output(["git", "show", f"{revision}:{SCRIPTS}/{name}"], cwd=ROOT))
    return path


def install(c, path):
    c.run(sys.executable, "-I", "-S", str(path / "initialize.py"), str(c.root),
          "--mode", "new", "--agents", "codex", "--no-hooks", "--ci", "none")


def initialize(workspace, openspec, revision, runtime):
    installer = saved_installer(workspace, revision)
    root = workspace / f"consumer-{revision[:7]}"
    root.mkdir()
    c = Consumer(root, openspec)
    c.git("init", "-b", "main")
    c.git("config", "user.name", "Public scope fixture")
    c.git("config", "user.email", "fixture@example.invalid")
    install(c, installer)
    version = c.artifact("hack/ai/ark.py")["sha256"]
    c.native("init", "--tools", "none", "--no-animation", "--no-copilot-cloud")
    policy = c.read(".ai/policy.json")
    policy["source_paths"] = ["config" if runtime else "fallback"]
    checks = [{"name": "notes", "argv": ["{python}", "-c", "from pathlib import Path; assert Path('config/settings.md').is_file()"]}]
    if runtime:
        c.write("tests/observe.py", OBSERVER)
        checks = [{"name": "observe", "argv": ["{python}", "tests/observe.py", "{case_report}"],
                   "case_report": {"format": "ark-json"}}]
    policy["checks"] = checks
    c.write_json(".ai/policy.json", policy)
    bootstrap = c.commit("Record policy before the runtime path exists")
    c.write(BODY, "# Settings\n")
    for path in ("editorial", "fallback"):
        c.write(f"{path}/README.md", f"# {path}\n")
    return c, {"revision": revision, "engine_sha256": version}, bootstrap, c.commit("Record the original files")


def draft(c, name, body=(), exclusions=(), scope=None, plan=EMPTY_PLAN):
    directory = prepare_runtime_preservation(c, name, plan, scope)
    if "continuity" in plan:
        c.write_json(f"{directory}/behavior-plan.json", plan)
    with (c.root / directory / "proposal.md").open("a") as proposal:
        proposal.write("Preserves: Existing behavior.\n")
        if exclusions:
            proposal.write("Out of scope: " + ", ".join(f"`{path}`" for path in exclusions) + "\n")
        if body:
            proposal.write("Context references " + ", ".join(f"`{path}`" for path in body) + ".\n")
    return directory


def archived_replay(c, relative, change, base, state="PASS"):
    before = c.artifact(f"{relative}/proposal.md")
    report = c.verify(change, change, "delivery", base, state)
    assert c.artifact(f"{relative}/proposal.md") == before
    return {"status": report["status"], "findings": sorted(code_set(report))}


def scope(c, name):
    return {key: value for key, value in resolved_native_scope(c, name).items() if key != "scope_unverified"}


def scope_members(c, name):
    observed = scope(c, name)
    def covered(path):
        return any(prefix == "." or path == prefix or path.startswith(prefix + "/") for prefix in observed["scope"])
    return [path for path in (BODY, "editorial/README.md", "fallback/README.md")
            if covered(path) and not any(path == prefix or path.startswith(prefix + "/") for prefix in observed["exclusions"])]


def released_matrix(workspace, openspec, previous):
    c, origin, _, revision = initialize(workspace, openspec, BASE, False)
    rows = {}
    for label, body, exclusions, expected in (
        ("zero-none", [], [], ["fallback/README.md"]),
        ("zero-excluded", [], ["editorial"], ["fallback/README.md"]),
        ("zero-declared", ["config/"], [], ["fallback/README.md"]),
        ("one-none", ["editorial/"], [], ["editorial/README.md"]),
        ("one-all", ["editorial/"], ["editorial"], []),
        ("many-none", ["config/", "editorial/"], [], [BODY, "editorial/README.md"]),
        ("many-partial", ["config/", "editorial/"], ["editorial"], [BODY]),
        ("many-all", ["config/", "editorial/"], ["config", "editorial"], []),
    ):
        name = f"released-{label}"
        draft(c, name, body, exclusions, scope=[] if label == "zero-declared" else None)
        original = scope(c, name)
        assert scope_members(c, name) == expected
        result = c.verify(name, name, "delivery", revision)
        archive = c.archive(name)
        revision = c.commit("Publish archive from released main")
        rows[label] = {"change": name, "archive": archive, "body": body, "scope": original, "members": expected,
                       "original_delivery": result["status"], "proposal": c.artifact(f"{archive}/proposal.md")}

    worktree = workspace / "released-r12"
    c.git("worktree", "add", "--detach", str(worktree), revision)
    prior = Consumer(worktree, openspec)
    install(prior, previous)
    name = rows["one-all"]["change"]
    r12 = {"scope": scope(prior, name), "members": scope_members(prior, name)}
    assert r12["scope"]["scope_source"] == "repository" and r12["members"] == ["fallback/README.md"]
    rows["one-all"]["r12"] = r12

    install(c, ROOT / SCRIPTS)
    candidate = c.commit("Upgrade while preserving all released archives")
    for row in rows.values():
        archive, name = row["archive"], row["change"]
        assert not c.git("diff", "--name-only", revision, candidate, "--", archive)
        assert scope(c, name) == row["scope"] and scope_members(c, name) == row["members"]
        assert c.artifact(f"{archive}/proposal.md") == row["proposal"]
        row["replay"] = archived_replay(c, archive, name, candidate)
        c.git("restore", "--", f"{archive}/verification.json", f"{archive}/verify-report.md")
    return {"origin": origin, "published": revision, "upgraded": candidate, "rows": rows}


def transition_matrix(workspace, openspec, previous):
    c, origin, bootstrap, base = initialize(workspace, openspec, TRANSITION, True)
    enrollment = "enroll-settings-reader"
    draft(c, enrollment, scope=["config"], plan=PLAN)
    c.verify(enrollment, enrollment, "ready", base)
    c.verify(enrollment, enrollment, "delivery", base)
    c.archive(enrollment)
    accepted = c.commit("Publish the genuinely accepted downstream reader")
    rows = {}
    for relation in ("equal", "different"):
        worktree = workspace / f"transition-{relation}"
        c.git("worktree", "add", "--detach", str(worktree), accepted)
        old = Consumer(worktree, openspec)
        policy = old.read(".ai/policy.json")
        default = "config" if relation == "equal" else "fallback"
        policy["source_paths"] = [default]
        old.write_json(".ai/policy.json", policy)
        start = old.commit("Record the historical default for this installation") if relation == "different" else accepted
        name = f"transition-inferred-{relation}"
        draft(old, name, ["config"], plan=PLAN)
        old.verify(name, name, "ready", start)
        old.write(BODY, "# Settings\nPreserve the reviewed runtime input.\n")
        source = old.commit("Record the candidate revision before measuring")
        result = old.verify(name, name, "delivery", start)
        assert result["source_ref"] == source
        archive = old.archive(name)
        published = old.commit("Publish archive and the historical runtime receipt")
        receipt_path = f"{archive}/consumer-runtime.json"
        report_path = f"{archive}/verification.json"
        receipt = old.artifact(receipt_path)
        record = old.read(receipt_path)["record"]
        assert record["scope"] == {"scope": ["config"], "scope_source": "proposal", "scope_exclusions": []}
        assert set(record["inputs"]) == {BODY}
        for key in ("change", "run_id", "fingerprint"):
            assert record[key] == result[key]
        original_scope = scope(old, name)
        rows[relation] = row = {"change": name, "source": source, "default": default, "published": published,
                                "scope": original_scope, "receipt": receipt,
                                "verification": {key: result[key] for key in ("change", "run_id", "fingerprint", "source_ref", "status", "phase")},
                                "variants": {}}
        if relation == "equal":
            prior_root = workspace / "transition-r12"
            old.git("worktree", "add", "--detach", str(prior_root), published)
            prior = Consumer(prior_root, openspec)
            install(prior, previous)
            assert scope(prior, name)["scope_source"] == "repository"
            row["r12_scope"] = scope(prior, name)
        variants = {"valid": {}, "missing-report": None, "wrong-run": {"run_id": "20261126T000000-00000000"},
                    "wrong-fingerprint": {"fingerprint": "0" * 64}, "wrong-revision": {"source_ref": bootstrap}}
        for label, altered in variants.items():
            target = workspace / f"{name}-{label}"
            old.git("worktree", "add", "--detach", str(target), published)
            reader = Consumer(target, openspec)
            if label != "valid":
                if altered is None:
                    (target / report_path).unlink()
                else:
                    reader.write_json(report_path, {**reader.read(report_path), **altered})
                reader.git("add", "-A")
                reader.git("commit", "--amend", "--no-edit")
            install(reader, ROOT / SCRIPTS)
            updated = reader.commit("Install the archival reader")
            assert reader.artifact(receipt_path) == receipt
            expected = "PASS" if label == "valid" else "PENDING"
            readback = resolved_native_scope(reader, name)
            observed = archived_replay(reader, archive, name, updated, expected)
            if label == "valid":
                assert not readback["scope_unverified"] and scope(reader, name) == original_scope
            else:
                assert readback["scope_unverified"] and "native-scope-origin" in observed["findings"]
            row["variants"][label] = {**observed, "scope": readback, "report_edit": altered}
    return {"origin": origin, "rows": rows}


def clean_archive_clone(c, target, revision):
    c.git("clone", "--quiet", "--no-local", str(c.root), str(target))
    clone = Consumer(target, c.openspec)
    clone.git("checkout", "--quiet", "--detach", revision)
    clone.git("config", "user.name", "Public scope fixture")
    clone.git("config", "user.email", "fixture@example.invalid")
    assert not clone.git("status", "--porcelain") and not (target / ".ai/runtime/runs").exists()
    return clone


def released_fingerprint_matrix(workspace, openspec):
    c, origin, _, base = initialize(workspace, openspec, BASE, False)
    prior_installer = saved_installer(workspace, R13)
    rows = {}
    for label in ("bare", "slash", "archive-only", "source-only", "lost-input"):
        name = f"released-fingerprint-{label}"
        token = "editorial/" if label == "slash" else "editorial"
        active = draft(c, name, [token], ["editorial"])
        source = c.commit("Record the original accepted inputs") if label != "archive-only" else base
        if label == "lost-input":
            c.write("local-note.md", "# A verified working input that will be lost\n")
        assert scope_members(c, name) == []
        original = c.verify(name, name, "delivery", base)
        assert original["source_ref"] == source
        archive = c.archive(name)
        if label == "lost-input":
            (c.root / "local-note.md").unlink()
        if label == "source-only":
            c.write("after-acceptance.md", "# Unrelated wording published with the archive\n")
        published = c.commit("Publish the generic native archive and original delivery report")
        base = published
        old = clean_archive_clone(c, workspace / f"old-{label}", published)
        replay = old.verify(name, name, "delivery", published)
        assert scope_members(old, name) == []
        assert (replay["fingerprint"] == original["fingerprint"]) == (label not in {"source-only", "lost-input"})
        proof = c.artifact(f"{archive}/verification.json")
        candidate = clean_archive_clone(c, workspace / f"candidate-{label}", published)
        install(candidate, ROOT / SCRIPTS)
        adopted = resolved_native_scope(candidate, name)
        expected = "PENDING" if label == "lost-input" else "PASS"
        current = archived_replay(candidate, archive, name, published, expected)
        if expected == "PASS":
            assert not adopted["scope_unverified"] and scope_members(candidate, name) == []
            assert scope(candidate, name) == scope(old, name)
        else:
            assert adopted["scope_unverified"] and "native-scope-origin" in current["findings"]
        row = {"body": token, "source": source, "published": published, "accepted_report": proof,
               "old_replay": {"status": replay["status"], "fingerprint": replay["fingerprint"]},
               "candidate": {**current, "scope": adopted}, "name": name}
        if label in {"bare", "slash"}:
            before = clean_archive_clone(c, workspace / f"r13-{label}", published)
            install(before, prior_installer)
            row["r13"] = archived_replay(before, archive, name, published, "PENDING" if label == "bare" else "PASS")
            if label == "bare":
                assert "native-scope-origin" in row["r13"]["findings"]
        if label == "bare":
            row["negative"] = fingerprint_negative_controls(c, workspace, archive, name, published)
        if label == "archive-only":
            assert not c.git("ls-tree", source, "--", f"{active}/proposal.md")
        rows[label] = row
    return {"origin": origin, "rows": rows}


def fingerprint_negative_controls(c, workspace, archive, name, published):
    rows = {}
    report_path = f"{archive}/verification.json"
    variants = {"no-report": None, "wrong-fingerprint": {"fingerprint": "0" * 64},
                "wrong-phase": {"phase": "ready"}, "unavailable-source": {"source_ref": "f" * 40}}
    for label, edit in variants.items():
        target = clean_archive_clone(c, workspace / label, published)
        if edit is None:
            (target.root / report_path).unlink()
        else:
            target.write_json(report_path, {**target.read(report_path), **edit})
        target.git("add", "-A")
        target.git("commit", "--amend", "--no-edit")
        replaced = target.git("rev-parse", "HEAD")
        install(target, ROOT / SCRIPTS)
        result = archived_replay(target, archive, name, replaced, "PENDING")
        assert "native-scope-origin" in result["findings"] and resolved_native_scope(target, name)["scope_unverified"]
        rows[label] = {**result, "report_edit": edit}
    return rows


def configure_checkout_case(c, label):
    policy = c.read(".ai/policy.json")
    attributes, converted = "", None
    if label == "crlf":
        attributes = "editorial/README.md text eol=crlf\n"
        converted = "editorial/README.md"
    if label == "nested-attributes":
        attributes = "*.txt text eol=lf\neditorial/*.txt filter=historical-probe\n"
        c.write("editorial/.gitattributes", "*.txt text eol=crlf -filter\n")
        converted = "editorial/ordinary note.txt"
        c.write(converted, "Versioned nested rule\n")
    if label == "excluded-colon":
        c.write("editorial/excluded:notes.md", "# Outside the Proposal scope\n")
        policy["exclude"].append("unrelated")
        c.write("unrelated/excluded:notes.md", "# Outside the project inventory\n")
    if label in {"required-excluded", "filter-required", "filter-excluded"}:
        policy["exclude"].append("unrelated")
        c.write("unrelated/spare.md", "# Independent notes\n")
        if label == "required-excluded":
            converted = policy["paths"]["baseline"] + "/README.md"
            attributes = f"{converted} text eol=crlf\n"
        elif label == "filter-required":
            c.write(policy["paths"]["baseline"] + "/.gitattributes", "README.md filter=historical-probe\n")
        else:
            c.write("unrelated/.gitattributes", "spare.md filter=historical-probe\n")
    c.write_json(".ai/policy.json", policy)
    if attributes:
        c.write(".gitattributes", attributes)
    base = c.commit("Record path rules and the versioned Git inputs")
    if not converted:
        return base, None
    (c.root / converted).unlink()
    c.git("restore", "--", converted)
    blob = subprocess.check_output(["git", "show", f"{base}:{converted}"], cwd=c.root)
    checkout = (c.root / converted).read_bytes()
    assert blob.count(b"\r\n") == 0 and checkout == blob.replace(b"\n", b"\r\n") and checkout != blob
    return base, {"path": converted, "blob_sha256": sha(blob), "checkout_sha256": sha(checkout)}


def checkout_missing_object_controls(old, workspace, archive, name, published):
    rows = {}
    required = old.read(".ai/policy.json")["paths"]["baseline"] + "/README.md"
    for role, path, state in (("required", required, "PENDING"),
                              ("excluded", "unrelated/spare.md", "PASS")):
        target = workspace / f"checkout-missing-{role}"
        old.git("clone", "--quiet", "--no-hardlinks", str(old.root), str(target))
        c = Consumer(target, old.openspec)
        c.git("checkout", "--quiet", "--detach", published)
        install(c, ROOT / SCRIPTS)
        object_id = c.git("rev-parse", f"{published}:{path}")
        loose = target / ".git" / "objects" / object_id[:2] / object_id[2:]
        assert loose.is_file() and (target / path).is_file()
        loose.unlink()
        replay = archived_replay(c, archive, name, published, state)
        assert ("native-scope-origin" in replay["findings"]) == (state == "PENDING")
        rows[role] = {**replay, "path": path, "object": object_id}
    return rows


def checkout_fingerprint_matrix(workspace, openspec):
    original, origin, _, base = initialize(workspace, openspec, BASE, False)
    previous = saved_installer(workspace, R14)
    cases = ("crlf", "nested-attributes", "excluded-colon", "required-excluded", "filter-required", "filter-excluded")
    rows = {}
    for label in cases:
        root = workspace / f"checkout-{label}"
        original.git("worktree", "add", "--detach", str(root), base)
        old = Consumer(root, openspec)
        baseline, conversion = configure_checkout_case(old, label)
        name = f"checkout-proof-{label}"
        draft(old, name, ["editorial"], ["editorial"])
        source = old.commit("Preserve the original scope inputs")
        accepted = old.verify(name, name, "delivery", baseline)
        assert accepted["source_ref"] == source and scope_members(old, name) == []
        archive = old.archive(name)
        published = old.commit("Publish the old archive and original delivery report")
        clean = clean_archive_clone(old, workspace / f"old-clean-{label}", published)
        old_replay = clean.verify(name, name, "delivery", published)
        assert old_replay["fingerprint"] == accepted["fingerprint"] and scope_members(clean, name) == []
        candidate = clean_archive_clone(old, workspace / f"checkout-candidate-{label}", published)
        install(candidate, ROOT / SCRIPTS)
        marker = candidate.root / "filter-ran"
        if label.startswith("filter-"):
            # The controlled marker must stay absent. The original installed CLI runs without this driver.
            candidate.git("config", "filter.historical-probe.smudge", "touch filter-ran && cat")
        expected = "PENDING" if label == "filter-required" else "PASS"
        record = archived_replay(candidate, archive, name, published, expected)
        assert not marker.exists()
        if expected == "PASS":
            assert scope_members(candidate, name) == [] and scope(candidate, name) == scope(clean, name)
        else:
            assert "native-scope-origin" in record["findings"]
        row = {"conversion": conversion, "source": source, "published": published,
               "accepted_report": old.artifact(f"{archive}/verification.json"),
               "old_replay": {"status": old_replay["status"], "fingerprint": old_replay["fingerprint"]},
               "candidate": {**record, "scope": resolved_native_scope(candidate, name)}, "filter_ran": marker.exists()}
        if label in {"crlf", "excluded-colon"}:
            prior = clean_archive_clone(old, workspace / f"checkout-r14-{label}", published)
            install(prior, previous)
            row["r14"] = archived_replay(prior, archive, name, published, "PENDING")
            assert "native-scope-origin" in row["r14"]["findings"]
        if label == "crlf":
            row["report_controls"] = fingerprint_negative_controls(old, workspace, archive, name, published)
        if label == "required-excluded":
            row["object_controls"] = checkout_missing_object_controls(old, workspace, archive, name, published)
        rows[label] = row
    return {"origin": origin, "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--openspec", default="openspec")
    parser.add_argument("--output", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--fingerprint", action="store_true", help="Rebuild the released-main fingerprint comparisons.")
    mode.add_argument("--checkout-inputs", action="store_true", help="Replay versioned attributes and selective input reads.")
    args = parser.parse_args()
    openspec = shutil.which(args.openspec)
    if not openspec:
        parser.error("Supply a local OpenSpec executable")
    with tempfile.TemporaryDirectory(prefix="ark-i3-legacy-scope-") as directory:
        workspace = Path(directory)
        if args.checkout_inputs:
            artifact = {"comparison": R14, "checkout_replay": checkout_fingerprint_matrix(workspace, openspec)}
        elif args.fingerprint:
            artifact = {"comparison": R13, "fingerprint_replay": released_fingerprint_matrix(workspace, openspec)}
        else:
            previous = saved_installer(workspace, PREVIOUS)
            artifact = {"comparison": PREVIOUS, "released": released_matrix(workspace, openspec, previous),
                        "transition": transition_matrix(workspace, openspec, previous)}
    artifact.update(status="PASS", engine_sha256=sha((ROOT / SCRIPTS / "engine.py").read_bytes()))
    args.output.write_text(text_json(artifact), encoding="utf-8")
    print(f"Historical matrices passed ({args.output})")


if __name__ == "__main__":
    main()
