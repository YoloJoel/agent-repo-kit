"""Replay identical readback drafts against two pinned source trees. Run from any checkout with both commits."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
REVISIONS = ("9530f1ada577a527c06efa7d2f28e0416e0da743", "78173e738d7da27b7075c0ef4f3dd83c429c2ef2")


def replay():
    from agent_repo_kit import core as kit
    from test_behavior_quality import BehaviorQualityTests

    fixture = BehaviorQualityTests()
    fixture.setUp()
    try:
        p, data = fixture.prepare()
        root = fixture.root
        unit = data["units"][0]
        unit.pop("acceptance_cases")
        document = "docs/baseline/behavior-inventory.json"
        ids = [f"offline-{i}" for i in range(1, 15)]
        unit["readback_bindings"] = [{"question": q, "scenarios": ["Failure"]} for q in ids]
        fixture.write(document, kit.dump(data))
        quote = kit.spec_scenarios((root / unit["spec_path"]).read_text())[0]["body"]
        premises = [{"path": unit["spec_path"], "quote": quote}]
        evidence = [unit["evidence"][-1]]
        results = {}
        inputs = []

        def draft(name, obj):
            fixture.write(name, kit.dump(obj))
            return name

        for name in ("control", "ambiguous", "field-name", "field-value", "declared-fields"):
            mixed = name == "ambiguous"
            questions = [{"id": q, "stimulus": f'send("offline") on call {i}'} for i, q in enumerate(ids, 1)] if mixed else [
                {"id": "offline", "stimulus": 'send("offline")'}]
            expected = False if name in ("control", "ambiguous") else {"delivered": name == "field-value"}
            predictions = [dict(id=q["id"], status="predicted", expected=expected, premises=premises) for q in questions]
            observed = expected
            if name in ("field-name", "field-value"):
                field = "result" if name == "field-name" else "delivered"
                observed = {field: False}
            judgments = [dict(id=q["id"], status="entailed", observed=observed, reason="Compare the propagated return value.",
                              evidence=evidence) for q in questions]
            if mixed:
                questions.append({"id": "diagnostic", "stimulus": "Which diagnostic accompanies failure?"})
                predictions.append({"id": "diagnostic", "status": "ambiguous", "missing": "No diagnostic specified."})
                judgments.append({"id": "diagnostic", "status": "ambiguous", "reason": "No diagnostic specified.", "evidence": evidence})
            if name == "declared-fields":
                questions[0]["outcome_fields"] = ["result"]
            inputs.append(kit.dump([name, questions, predictions, judgments]))
            row = results[name] = {}
            directory = kit.readback_directory(root, p, name)
            stage = "open"
            try:
                kit.readback_open(root, p, name, draft("q.json", {"questions": questions}), "examiner")
                stage = "predict"
                kit.readback_record(root, p, name, draft("p.json", {"answers": predictions}), "reader")
                stage = "judge"
                kit.readback_record(root, p, name, draft("j.json", {"answers": judgments}), "judge", True)
                if mixed:
                    stage = "bind"
                    kit.behavior_bind_readback(root, p, document, name)
            except kit.KitError as exc:
                row.update(blocked_at=stage, diagnostic=str(exc))
            row["round"] = kit.readback_status(root, p, name)["status"] if directory.exists() else "NOT_OPENED"
            row["frozen"] = sorted(f.name for f in directory.glob("*.json"))
            if mixed:
                cases = kit.read_json(root / document)["units"][0].get("acceptance_cases", [])
                row["saved_questions"] = [c["readback"]["question"] for c in cases]
            if name in ("field-name", "field-value"):
                judgments[0] = dict(judgments[0], status="contradicted", reason="Prediction and source observation differ.")
                row["after_corrected_judgment"] = kit.readback_record(root, p, name, draft("j2.json", {"answers": judgments}), "judge", True)["status"]
        return {"cases": results, "input_sha256": hashlib.sha256(kit.dump(inputs).encode()).hexdigest()}
    finally:
        fixture.doCleanups()


def compare():
    results = {}
    for revision in REVISIONS:
        with tempfile.TemporaryDirectory() as temp:
            # Unpack only the implementation and fixture under test, leaving the checkout untouched.
            archive = subprocess.check_output(["git", "archive", revision, "src", "tests"], cwd=ROOT)
            subprocess.run(["tar", "-x", "-C", temp], input=archive, check=True)
            env = dict(os.environ, PYTHONPATH=os.pathsep.join(str(Path(temp) / d) for d in ("src", "tests")))
            results[revision] = json.loads(subprocess.check_output([sys.executable, __file__, "--worker"], env=env, cwd=temp))
    if len({r["input_sha256"] for r in results.values()}) != 1:
        raise RuntimeError("Replay fixtures differ across versions")
    return results


if __name__ == "__main__":
    print(json.dumps(replay() if sys.argv[1:] == ["--worker"] else compare(), indent=2, sort_keys=True))
