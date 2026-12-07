"""Exercise old and current installed audit commands on one synthetic consumer."""

import argparse
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


KIT = Path(__file__).resolve().parents[1]
LEGACY = "46c91b10e02d262d095ed153c6dd1233d47fe0be"
LEGACY_REPORT = "native/work/preserve-dictionary/review/audit.json"
LEGACY_VALID = "manual/legacy-valid-audit.json"
CURRENT_REPORT = "manual/audit.json"
OTHER_REPORT = "manual/unrelated-audit.json"
LEDGER = "review/baseline/audits.json"
EVIDENCE = "review/evidence/audits"


def run(root, *argv):
    env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
    return subprocess.run(argv, cwd=root, env=env, capture_output=True, timeout=120)


def write_report(root, path, report):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=4, ensure_ascii=False) + "\n", encoding="utf-8")
    return target.read_bytes()


def audit(root, command, operation, path, expected, observed, label):
    argv = [*command, "--repo", ".", "baseline", operation, "--report", path]
    if operation == "audit-record":
        argv += ["--files", "dictionary.py", "--artifacts", "manual/current.md", "--reviewer", "fixture reviewer"]
    proc = run(root, *argv)
    assert proc.returncode == expected, (label, proc.returncode, proc.stdout, proc.stderr)
    result = json.loads(proc.stdout)
    assert result["status"] == {0: "PASS", 1: "FAIL", 2: "PENDING"}[expected]
    observed[label] = {"exit": proc.returncode, "status": result["status"],
                       "findings": [item["code"] for item in result.get("findings", [])]}
    return result


def retained(root):
    paths = [root / LEDGER, *(root / EVIDENCE).rglob("*")]
    return {path: path.read_bytes() for path in paths if path.is_file()}


def fixture_report():
    source = [{"path": "dictionary.py", "evidence": "dictionary.py:L1-L2",
               "checked": "Existing key returns stored value. Missing key raises before mutation."}]
    artifacts = [{"path": "manual/current.md", "checked": "Checked present and absent key behavior."}]
    finding = {"id": "AUD-001", "status": "open", "issue": "Check the missing-key claim.",
               "evidence": "dictionary.py:L2"}
    return {"review_mode": "same-agent-separate-pass", "passes": [
        {"kind": "source-first", "sources": source, "artifacts": artifacts, "findings": [finding]},
        {"kind": "source-recheck", "sources": source, "artifacts": artifacts, "findings": [{**finding}]}]}


def prepare_consumer(work, skill):
    root = work / "consumer"
    root.mkdir()
    (root / "dictionary.py").write_text("def lookup(values, key):\n    return values[key]\n", encoding="utf-8")
    init = run(root, sys.executable, "-I", "-S", skill / "initialize.py", ".", "--mode", "existing",
               "--agents", "codex", "--no-hooks", "--ci", "none", "--path", "baseline=review/baseline",
               "--path", "evidence=review/evidence", "--path", "changes=native/work")
    assert init.returncode == 0, init.stderr
    vendored = root / "hack/ai/ark.py"
    assert vendored.read_bytes() == (skill / "engine.py").read_bytes()
    (root / "manual").mkdir()
    (root / "manual/current.md").write_text("# Lookup\nReturn the stored value or raise KeyError without writes.\n", encoding="utf-8")
    (root / "native/work/preserve-dictionary/review").mkdir(parents=True)
    (root / "native/work/preserve-dictionary/proposal.md").write_text("## Why\nPreserve dictionary lookup.\n")
    proof = run(root, sys.executable, "-c", "from dictionary import lookup; data={'key': 7}; "
                "assert lookup(data,'key') == 7\ntry: lookup(data,'missing')\nexcept KeyError: pass\n"
                "else: raise AssertionError('missing key must raise')\nassert data=={'key':7}")
    assert proof.returncode == 0, proof.stderr

    return root, vendored, proof.returncode


def stale_reads(root, command):
    actions = {
        "named": ["baseline", "audit-status", "--report", CURRENT_REPORT],
        "aggregate": ["baseline", "audit-status"],
        "onboarding": ["onboarding-status"],
    }
    results = {}
    for name, args in actions.items():
        proc = run(root, *command, "--repo", ".", *args)
        results[name] = (proc.returncode, json.loads(proc.stdout))
    return results


def check_unregistered_drafts(root, command, valid_report, observed):
    other = fixture_report()
    for review in other["passes"]:
        review["findings"][0]["id"] = "AUD-UNRELATED"
    other_bytes = write_report(root, OTHER_REPORT, other)
    audit(root, command, "audit-record", OTHER_REPORT, 2, observed, "other-open")
    kept = retained(root)
    path = root / CURRENT_REPORT
    original = path.read_bytes()
    draft = deepcopy(valid_report)
    draft["passes"][-1]["findings"][0] = {"status": "open"}
    for condition, raw in (("missing-id", (json.dumps(draft) + "\n").encode()), ("truncated-json", b'{"passes": [')):
        path.write_bytes(raw)
        for surface, (code, result) in stale_reads(root, command).items():
            items = result.get("findings", [])
            assert code == 2 and result["status"] == "PENDING", (condition, surface, code, result)
            stale = [f for f in items if f["code"] == "source-audit-stale" and f["path"] == CURRENT_REPORT]
            assert len(stale) == 1 and stale[0]["changed"] == [CURRENT_REPORT]
            if surface == "named":
                assert result["rounds"] == []
            else:
                assert any(f["code"] == "source-audit-open" and f["path"] == OTHER_REPORT
                           and f["ids"] == ["AUD-UNRELATED"] for f in items)
            observed[f"{condition}-{surface}"] = {"exit": code, "status": result["status"],
                                                   "stale_path": stale[0]["path"], "changed": stale[0]["changed"],
                                                   "unrelated_open_retained": surface != "named"}
        assert path.read_bytes() == raw and (root / OTHER_REPORT).read_bytes() == other_bytes
        assert retained(root) == kept
    path.write_bytes(original)
    audit(root, command, "audit-status", CURRENT_REPORT, 0, observed, "restored")
    assert path.read_bytes() == original and retained(root) == kept


def qualify(work, skill, wheel):
    root, vendored, dictionary_exit = prepare_consumer(work, skill)
    old = work / "legacy-ark.py"
    exported = run(KIT, "git", "show", f"{LEGACY}:skills/initialize-repo/scripts/engine.py")
    assert exported.returncode == 0, exported.stderr
    old.write_bytes(exported.stdout)
    historical = fixture_report()
    historical["passes"][-1]["findings"][0].update(status="fixed", resolution=None)
    old_report_bytes = write_report(root, LEGACY_REPORT, historical)
    old_result = {}
    legacy = audit(root, [sys.executable, "-I", "-S", old], "audit-record", LEGACY_REPORT, 0, old_result, "record")
    assert "pass_count" not in legacy["reports"][0]
    assert legacy["reports"][0]["inputs"][LEGACY_REPORT] == hashlib.sha256(old_report_bytes).hexdigest()
    legacy_files = retained(root)
    snapshots = [path for path in legacy_files if path.name == "report.json"]
    assert len(snapshots) == 1 and json.loads(snapshots[0].read_bytes()) == historical
    snapshot = snapshots[0].relative_to(root).as_posix()
    compatible = fixture_report()
    compatible["passes"][-1]["findings"][0].update(status="fixed", resolution="Rechecked both dictionary outcomes.")
    compatible_bytes = write_report(root, LEGACY_VALID, compatible)
    valid_old = audit(root, [sys.executable, "-I", "-S", old], "audit-record", LEGACY_VALID, 0, old_result, "valid")
    assert "pass_count" not in valid_old["reports"][0]
    legacy_files = retained(root)

    observations = {}
    for provider, command in (("skill", [sys.executable, "-I", "-S", vendored]), ("wheel", [wheel])):
        items = observations[provider] = {}
        report = fixture_report()
        write_report(root, CURRENT_REPORT, report)
        audit(root, command, "audit-record", CURRENT_REPORT, 2, items, "open")
        existing = retained(root)
        for disposition in ("fixed", "rejected"):
            for label, fields in (("missing", {}), ("null", {"resolution": None}),
                                  ("number", {"resolution": 5}), ("bool", {"resolution": True}),
                                  ("list", {"resolution": []}), ("object", {"resolution": {}}),
                                  ("blank", {"resolution": " \t\u2003\n"})):
                attempt = deepcopy(report)
                attempt["passes"][-1]["findings"][0].update(status=disposition, **fields)
                body = write_report(root, CURRENT_REPORT, attempt)
                rejected = audit(root, command, "audit-record", CURRENT_REPORT, 1, items, f"{disposition}-{label}")
                assert "resolution" in rejected["error"] and retained(root) == existing
                assert (root / CURRENT_REPORT).read_bytes() == body
        for disposition, reason in (("fixed", "  Corrected the missing-key claim.  "),
                                    ("rejected", "  已核对，原结论符合字典语义。  ")):
            report["passes"][-1]["findings"][0].update(status=disposition, resolution=reason)
            body = write_report(root, CURRENT_REPORT, report)
            audit(root, command, "audit-record", CURRENT_REPORT, 0, items, disposition)
            assert (root / CURRENT_REPORT).read_bytes() == body
        audit(root, command, "audit-status", CURRENT_REPORT, 0, items, "current")
        check_unregistered_drafts(root, command, report, items)
        before = retained(root)
        valid_now = audit(root, command, "audit-status", LEGACY_VALID, 0, items, "legacy-valid")
        assert valid_now["reports"] == valid_old["reports"]
        assert (root / LEGACY_VALID).read_bytes() == compatible_bytes
        now = audit(root, command, "audit-status", LEGACY_REPORT, 2, items, "legacy")
        assert now["findings"][0]["code"] == "source-audit-disposition"
        assert now["rounds"][-1]["closed"] == ["AUD-001"] and now["reports"] == legacy["reports"]
        assert audit(root, command, "audit-status", snapshot, 2, items, "snapshot")["findings"][0]["code"] == "source-audit-missing"
        write_report(root, LEGACY_REPORT, report)
        assert audit(root, command, "audit-status", LEGACY_REPORT, 2, items, "edited-legacy")["findings"][0]["code"] == "source-audit-stale"
        (root / LEGACY_REPORT).write_bytes(old_report_bytes)
        change = root / "native/work/preserve-dictionary"
        archived = root / "native/work/archive/2026-11-01-preserve-dictionary"
        archived.parent.mkdir(exist_ok=True)
        change.rename(archived)
        history = audit(root, command, "audit-status", LEGACY_REPORT, 2, items, "moved-legacy")
        assert history["findings"][0]["code"] == "source-audit-historical"
        assert history["historical_reports"][0]["status"] == "HISTORICAL"
        assert (archived / "review/audit.json").read_bytes() == old_report_bytes
        archived.rename(change)
        assert retained(root) == before
        for path, content in legacy_files.items():
            if path != root / LEDGER:
                assert path.read_bytes() == content

    return {"status": "PASS", "legacy_commit": LEGACY, "legacy_write": old_result,
            "dictionary_actual_exit": dictionary_exit, "legacy_snapshots_preserved": True,
            "installed": observations}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill-scripts", required=True, type=Path)
    parser.add_argument("--wheel-ark", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="ark-source-audit-fixture-") as directory:
        result = qualify(Path(directory), args.skill_scripts.resolve(), args.wheel_ark.resolve())
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("Installed source-audit disposition checks passed")


if __name__ == "__main__":
    main()
