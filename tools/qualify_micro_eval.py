"""Deterministic single-capability micro-benchmark for decisive-condition Spec generation."""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
SPECIMEN_DIR = ROOT / "examples/task-dispatcher"

QUESTIONS = [
    {
        "id": "M1",
        "category": "duplicate-registration",
        "required_surface": "register",
        "stimulus": "On a fresh dispatcher with default_retries=0, register the exact same callable fn (returning 'v:<call_index>' starting at 1, i.e., 'v:1', 'v:2') twice on topic 'jobs', then call dispatch('jobs', 'a').",
        "outcome_fields": ["active_count", "call_count", "delivered", "succeeded_count"],
    },
    {
        "id": "M2",
        "category": "duplicate-registration",
        "required_surface": "unregister",
        "stimulus": "On a fresh dispatcher with default_retries=0, register fn (returning 'v:<call_index>' starting at 1, i.e., 'v:1') twice on topic 'jobs' (ids e1, e2), unregister(e1), then call dispatch('jobs', 'b').",
        "outcome_fields": ["remaining_ids", "call_count", "delivered"],
    },
    {
        "id": "M3",
        "category": "reentrant-unregister-on-error",
        "required_surface": "dispatch",
        "stimulus": "On a dispatcher with default_retries=2, register a handler that calls unregister(self_id) and then raises RuntimeError('boom'). Call dispatch('jobs', 'x').",
        "outcome_fields": ["attempts", "active_ids_after", "failed_count", "failed_ids", "last_error"],
    },
    {
        "id": "M4",
        "category": "reentrant-unregister-on-error",
        "required_surface": "dispatch",
        "stimulus": "Register h1 and h2 on topic 'jobs'. When h1 runs during dispatch('jobs', 'y'), h1 calls unregister(h2_id) and returns 'from-h1'.",
        "outcome_fields": ["h2_attempts", "delivered", "active_ids_after"],
    },
    {
        "id": "M5",
        "category": "omitted-vs-none-precedence",
        "required_surface": "update_default_retries",
        "stimulus": "On a dispatcher with default_retries=2, register h_omitted (retries omitted) and h_none (retries=None). Both handlers raise RuntimeError('fail') on every call. Call update_default_retries(0), then dispatch('jobs', 'z').",
        "outcome_fields": ["h_omitted_attempts", "h_none_attempts", "failed_count", "active_ids_after"],
    },
    {
        "id": "M6",
        "category": "omitted-vs-none-precedence",
        "required_surface": "update_default_retries",
        "stimulus": "On a dispatcher with default_retries=0, register h_omitted (retries omitted), h_none (retries=None), and h_explicit (retries=1). All raise RuntimeError('fail'). Call update_default_retries(2), then dispatch('jobs', 'w').",
        "outcome_fields": ["h_omitted_attempts", "h_none_attempts", "h_explicit_attempts"],
    },
    {
        "id": "M7",
        "category": "partial-commit-before-sink-error",
        "required_surface": "audit_sink",
        "stimulus": "On a fresh dispatcher with default_retries=0, configure audit_sink to raise OSError('disk full'). Register a succeeding handler on 'jobs' and call dispatch('jobs', 'p'). Record raised_exception as the exception class name string only (e.g., 'OSError').",
        "outcome_fields": ["raised_exception", "succeeded_count", "audit_failures", "active_ids_after"],
    },
    {
        "id": "M8",
        "category": "partial-commit-before-sink-error",
        "required_surface": "register",
        "stimulus": "Call register('jobs', fn, retries=-1) on a fresh dispatcher with default_retries=1. Record raised_exception as the exception class name string only (e.g., 'ValueError').",
        "outcome_fields": ["raised_exception", "active_ids_after", "failed_count"],
    },
]


def _tree_hashes(directory: Path) -> dict[str, str]:
    return {
        path.relative_to(directory).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(directory.rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"
    }


def prepare_workspace(target_dir: Path) -> dict[str, object]:
    if target_dir.exists():
        if not target_dir.is_dir() or any(target_dir.iterdir()):
            raise ValueError(f"Target workspace must not exist or must be empty: {target_dir}")
        target_dir.rmdir()
    shutil.copytree(
        SPECIMEN_DIR,
        target_dir,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
    )
    hashes = _tree_hashes(target_dir)
    for rel in hashes:
        if "probe" in rel.lower() or "answer" in rel.lower() or "ground_truth" in rel.lower():
            raise AssertionError(f"Unexpected sealed file leaked into workspace: {rel}")
    return {"status": "PASS", "workspace": str(target_dir), "files": sorted(hashes), "hashes": hashes}


def _load_dispatcher_class(workspace: Path):
    for mod_name in ("config", "dispatcher"):
        sys.modules.pop(mod_name, None)
    sys.path.insert(0, str(workspace))
    try:
        spec = importlib.util.spec_from_file_location("dispatcher", workspace / "dispatcher.py")
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        sys.modules["dispatcher"] = module
        spec.loader.exec_module(module)
        return module.TaskDispatcher
    finally:
        if sys.path and sys.path[0] == str(workspace):
            sys.path.pop(0)


def run_probes_on_workspace(workspace: Path) -> dict[str, dict[str, object]]:
    TaskDispatcher = _load_dispatcher_class(workspace)
    results: dict[str, dict[str, object]] = {}

    # M1: duplicate-registration
    d1 = TaskDispatcher(default_retries=0)
    calls1 = []
    def h1(p):
        calls1.append(p)
        return f"v:{len(calls1)}"
    d1.register("jobs", h1)
    d1.register("jobs", h1)
    r1 = d1.dispatch("jobs", "a")
    results["M1"] = {
        "active_count": len(d1.active_ids("jobs")),
        "call_count": len(calls1),
        "delivered": r1["delivered"],
        "succeeded_count": d1.succeeded_count,
    }

    # M2: duplicate-registration + unregister one
    d2 = TaskDispatcher(default_retries=0)
    calls2 = []
    def h2(p):
        calls2.append(p)
        return f"v:{len(calls2)}"
    e1 = d2.register("jobs", h2)
    d2.register("jobs", h2)
    d2.unregister(e1)
    r2 = d2.dispatch("jobs", "b")
    results["M2"] = {
        "remaining_ids": d2.active_ids("jobs"),
        "call_count": len(calls2),
        "delivered": r2["delivered"],
    }

    # M3: self-unregister then RuntimeError
    d3 = TaskDispatcher(default_retries=2)
    attempts3 = []
    holder3 = {}
    def h3(_payload):
        attempts3.append(1)
        d3.unregister(holder3["id"])
        raise RuntimeError("boom")
    holder3["id"] = d3.register("jobs", h3)
    r3 = d3.dispatch("jobs", "x")
    results["M3"] = {
        "attempts": len(attempts3),
        "active_ids_after": d3.active_ids("jobs"),
        "failed_count": d3.failed_count,
        "failed_ids": r3["failed_ids"],
        "last_error": d3.last_errors.get(holder3["id"]),
    }

    # M4: h1 unregisters h2 during dispatch
    d4 = TaskDispatcher(default_retries=0)
    h2_attempts = []
    holder4 = {}
    def h4_first(_payload):
        d4.unregister(holder4["h2"])
        return "from-h1"
    def h4_second(_payload):
        h2_attempts.append(1)
        return "from-h2"
    d4.register("jobs", h4_first)
    holder4["h2"] = d4.register("jobs", h4_second)
    r4 = d4.dispatch("jobs", "y")
    results["M4"] = {
        "h2_attempts": len(h2_attempts),
        "delivered": r4["delivered"],
        "active_ids_after": d4.active_ids("jobs"),
    }

    # M5: update_default_retries(0) with omitted vs None
    d5 = TaskDispatcher(default_retries=2)
    a5_omitted, a5_none = [], []
    def h5_omitted(_p):
        a5_omitted.append(1)
        raise RuntimeError("fail")
    def h5_none(_p):
        a5_none.append(1)
        raise RuntimeError("fail")
    d5.register("jobs", h5_omitted)
    d5.register("jobs", h5_none, retries=None)
    d5.update_default_retries(0)
    d5.dispatch("jobs", "z")
    results["M5"] = {
        "h_omitted_attempts": len(a5_omitted),
        "h_none_attempts": len(a5_none),
        "failed_count": d5.failed_count,
        "active_ids_after": d5.active_ids("jobs"),
    }

    # M6: update_default_retries(2) from 0 with omitted, None, explicit=1
    d6 = TaskDispatcher(default_retries=0)
    a6_omitted, a6_none, a6_explicit = [], [], []
    d6.register("jobs", lambda _p: (a6_omitted.append(1), (_ for _ in ()).throw(RuntimeError("fail"))))
    d6.register("jobs", lambda _p: (a6_none.append(1), (_ for _ in ()).throw(RuntimeError("fail"))), retries=None)
    d6.register("jobs", lambda _p: (a6_explicit.append(1), (_ for _ in ()).throw(RuntimeError("fail"))), retries=1)
    d6.update_default_retries(2)
    d6.dispatch("jobs", "w")
    results["M6"] = {
        "h_omitted_attempts": len(a6_omitted),
        "h_none_attempts": len(a6_none),
        "h_explicit_attempts": len(a6_explicit),
    }

    # M7: audit_sink raises after subscriber success
    def failing_sink(_summary):
        raise OSError("disk full")
    d7 = TaskDispatcher(default_retries=0, audit_sink=failing_sink)
    d7.register("jobs", lambda p: f"ok:{p}")
    raised7 = None
    try:
        d7.dispatch("jobs", "p")
    except Exception as exc:
        raised7 = type(exc).__name__
    results["M7"] = {
        "raised_exception": raised7,
        "succeeded_count": d7.succeeded_count,
        "audit_failures": d7.audit_failures,
        "active_ids_after": d7.active_ids("jobs"),
    }

    # M8: invalid retries=-1 upfront rejection
    d8 = TaskDispatcher(default_retries=1)
    raised8 = None
    try:
        d8.register("jobs", lambda p: p, retries=-1)
    except Exception as exc:
        raised8 = type(exc).__name__
    results["M8"] = {
        "raised_exception": raised8,
        "active_ids_after": d8.active_ids("jobs"),
        "failed_count": d8.failed_count,
    }

    return results


def _run_consumer_tests(workspace: Path) -> dict[str, object]:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    proc = subprocess.run(
        [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-v"],
        cwd=workspace,
        env=env,
        capture_output=True,
        text=True,
    )
    return {
        "returncode": proc.returncode,
        "status": "PASS" if proc.returncode == 0 else "FAIL",
        "output": proc.stdout + proc.stderr,
    }


def _apply_mutation(workspace: Path, kind: str) -> None:
    dispatcher_path = workspace / "dispatcher.py"
    config_path = workspace / "config.py"
    if kind == "duplicate-registration":
        text = dispatcher_path.read_text(encoding="utf-8")
        target = "        entry_id = self._next_id\n"
        replacement = (
            "        for existing in self._entries:\n"
            "            if existing.topic == topic and existing.handler == handler:\n"
            "                return existing.id\n"
            "        entry_id = self._next_id\n"
        )
        assert target in text
        dispatcher_path.write_text(text.replace(target, replacement, 1), encoding="utf-8")
    elif kind == "reentrant-unregister-on-error":
        text = dispatcher_path.read_text(encoding="utf-8")
        target = "                    if not self._is_active(entry.id) or attempts >= max_attempts:\n"
        replacement = "                    if attempts >= max_attempts:\n"
        assert target in text
        dispatcher_path.write_text(text.replace(target, replacement, 1), encoding="utf-8")
    elif kind == "omitted-vs-none-precedence":
        text = config_path.read_text(encoding="utf-8")
        target = "    if value is UNSET:\n        return validate_default_retries(default_retries)\n    if value is None:\n        return 0\n"
        replacement = "    if value is UNSET or value is None:\n        return validate_default_retries(default_retries)\n"
        assert target in text
        config_path.write_text(text.replace(target, replacement, 1), encoding="utf-8")
    elif kind == "partial-commit-before-sink-error":
        text = dispatcher_path.read_text(encoding="utf-8")
        target = "            except Exception:\n                self.audit_failures += 1\n                raise\n"
        replacement = "            except Exception:\n                self.succeeded_count -= len(delivered)\n                self.audit_failures += 1\n                raise\n"
        assert target in text
        dispatcher_path.write_text(text.replace(target, replacement, 1), encoding="utf-8")
    else:
        raise ValueError(f"Unknown mutation kind: {kind}")


def qualify_probes(output_dir: Path) -> dict[str, object]:
    if output_dir.exists() and any(output_dir.iterdir()):
        raise ValueError(f"Output directory must be new or empty: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        workspace = Path(tmp) / "task-dispatcher"
        prep = prepare_workspace(workspace)
        baseline_hashes = prep["hashes"]
        consumer_tests = _run_consumer_tests(workspace)
        baseline_observations = run_probes_on_workspace(workspace)

        originals = {
            "dispatcher.py": (workspace / "dispatcher.py").read_bytes(),
            "config.py": (workspace / "config.py").read_bytes(),
        }
        mutations = []
        for kind in (
            "duplicate-registration",
            "reentrant-unregister-on-error",
            "omitted-vs-none-precedence",
            "partial-commit-before-sink-error",
        ):
            _apply_mutation(workspace, kind)
            mut_consumer = _run_consumer_tests(workspace)
            mut_obs = run_probes_on_workspace(workspace)
            differing = [
                q["id"]
                for q in QUESTIONS
                if json.dumps(mut_obs[q["id"]], sort_keys=True)
                != json.dumps(baseline_observations[q["id"]], sort_keys=True)
            ]
            mutations.append(
                {
                    "kind": kind,
                    "consumer_tests_status": mut_consumer["status"],
                    "detected": bool(differing),
                    "differing_questions": differing,
                }
            )
            for name, raw in originals.items():
                (workspace / name).write_bytes(raw)

        restored_hashes = _tree_hashes(workspace)
        restored_ok = restored_hashes == baseline_hashes

    all_ok = (
        consumer_tests["status"] == "PASS"
        and restored_ok
        and all(m["consumer_tests_status"] == "PASS" and m["detected"] for m in mutations)
    )
    report = {
        "status": "PASS" if all_ok else "FAIL",
        "specimen": "examples/task-dispatcher",
        "specimen_hashes": baseline_hashes,
        "consumer_tests": {"status": consumer_tests["status"]},
        "observations": baseline_observations,
        "mutations": mutations,
        "restored_parity": restored_ok,
        "meaning": (
            "Deterministic specimen probe and mutation sensitivity check; "
            "proves existing consumer tests miss these four decisive conditions, "
            "not live model generation quality."
        ),
    }
    (output_dir / "micro-eval-probes.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report


def score_candidate(
    spec_path: Path,
    answers_path: Path,
    output_dir: Path,
    discovered_surfaces: list[str] | None = None,
) -> dict[str, object]:
    if output_dir.exists() and any(output_dir.iterdir()):
        raise ValueError(f"Output directory must be new or empty: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)

    spec_text = spec_path.read_text(encoding="utf-8")
    answers = json.loads(answers_path.read_text(encoding="utf-8"))
    if not isinstance(answers, dict):
        raise ValueError("Answers JSON must be an object keyed by question ID")
    expected_ids = [q["id"] for q in QUESTIONS]
    if set(answers) != set(expected_ids):
        raise ValueError(f"Answers must cover exact question IDs {expected_ids}")

    with tempfile.TemporaryDirectory() as tmp:
        workspace = Path(tmp) / "task-dispatcher"
        prepare_workspace(workspace)
        observations = run_probes_on_workspace(workspace)

    surface_set = set(discovered_surfaces) if discovered_surfaces is not None else None
    rows = []
    bucket_counts: Counter[str] = Counter()
    entailed_count = 0

    for question in QUESTIONS:
        qid = question["id"]
        entry = answers[qid]
        if not isinstance(entry, dict):
            raise ValueError(f"{qid}: answer must be an object")
        status = entry.get("status")
        if status not in ("predicted", "ambiguous", "unanswered"):
            raise ValueError(f"{qid}: status must be predicted, ambiguous, or unanswered")

        observed = observations[qid]
        if status == "predicted":
            quote = entry.get("quote")
            if not isinstance(quote, str) or not quote.strip() or quote not in spec_text:
                raise ValueError(f"{qid}: predicted answer requires a verbatim quote present in spec")
            expected = entry.get("expected")
            if not isinstance(expected, dict) or set(expected) != set(question["outcome_fields"]):
                raise ValueError(
                    f"{qid}: expected must be an object with exact outcome_fields {question['outcome_fields']}"
                )

        if surface_set is not None and question["required_surface"] not in surface_set:
            bucket = "discovery-missed"
            bucket_counts[bucket] += 1
            rows.append({"id": qid, "result": "failed", "bucket": bucket, "required_surface": question["required_surface"]})
            continue

        if status == "unanswered":
            bucket = "budget-or-unanswered"
            bucket_counts[bucket] += 1
            rows.append({"id": qid, "result": "pending", "bucket": bucket})
            continue

        if status == "ambiguous":
            bucket = "spec-underdetermined"
            bucket_counts[bucket] += 1
            rows.append({"id": qid, "result": "pending", "bucket": bucket, "missing": entry.get("missing", "")})
            continue

        expected = entry["expected"]
        if json.dumps(expected, sort_keys=True) == json.dumps(observed, sort_keys=True):
            entailed_count += 1
            rows.append({"id": qid, "result": "entailed", "bucket": None, "quote": entry["quote"]})
        else:
            differing_fields = [
                field
                for field in question["outcome_fields"]
                if json.dumps(expected.get(field), sort_keys=True) != json.dumps(observed.get(field), sort_keys=True)
            ]
            bucket = "state-reentrancy-error"
            bucket_counts[bucket] += 1
            rows.append(
                {
                    "id": qid,
                    "result": "contradicted",
                    "bucket": bucket,
                    "category": question["category"],
                    "differing_fields": differing_fields,
                    "expected": expected,
                    "observed": observed,
                }
            )

    report = {
        "status": "PASS" if entailed_count == len(QUESTIONS) else "FAIL",
        "total": len(QUESTIONS),
        "entailed": entailed_count,
        "buckets": {
            "budget-or-unanswered": bucket_counts["budget-or-unanswered"],
            "discovery-missed": bucket_counts["discovery-missed"],
            "state-reentrancy-error": bucket_counts["state-reentrancy-error"],
            "spec-underdetermined": bucket_counts["spec-underdetermined"],
        },
        "spec_sha256": hashlib.sha256(spec_path.read_bytes()).hexdigest(),
        "answers_sha256": hashlib.sha256(answers_path.read_bytes()).hexdigest(),
        "rows": rows,
        "meaning": (
            "Deterministic micro-benchmark diagnostic; does not certify live model generation "
            "or replace full-repository / holdout qualification."
        ),
    }
    (output_dir / "score.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare-workspace", type=Path, help="Copy clean specimen into a new/empty directory")
    mode.add_argument("--questions", action="store_true", help="Print sealed Spec-only questions without answers")
    mode.add_argument("--probe-only", action="store_true", help="Run ground-truth probes and 4 mutation controls")
    mode.add_argument("--score", action="store_true", help="Score a frozen spec.md and answers.json")
    parser.add_argument("--output", type=Path, help="New or empty output directory for reports")
    parser.add_argument("--spec", type=Path, help="Candidate spec.md path for --score")
    parser.add_argument("--answers", type=Path, help="Reader answers.json path for --score")
    parser.add_argument(
        "--discovered-surfaces",
        type=str,
        default=None,
        help="Optional JSON array string or path of discovered surfaces for --score",
    )
    args = parser.parse_args(argv)

    if args.prepare_workspace is not None:
        result = prepare_workspace(args.prepare_workspace)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    if args.questions:
        print(json.dumps(QUESTIONS, ensure_ascii=False, indent=2))
        return 0

    if args.probe_only:
        if args.output is None:
            parser.error("--probe-only requires --output")
        report = qualify_probes(args.output)
        print(json.dumps({"status": report["status"], "mutations": report["mutations"]}, ensure_ascii=False, indent=2))
        return 0 if report["status"] == "PASS" else 1

    if args.spec is None or args.answers is None or args.output is None:
        parser.error("--score requires --spec, --answers, and --output")
    surfaces = None
    if args.discovered_surfaces is not None:
        candidate = Path(args.discovered_surfaces)
        raw = candidate.read_text(encoding="utf-8") if candidate.is_file() else args.discovered_surfaces
        surfaces = json.loads(raw)
    report = score_candidate(args.spec, args.answers, args.output, discovered_surfaces=surfaces)
    print(
        json.dumps(
            {"status": report["status"], "entailed": report["entailed"], "total": report["total"], "buckets": report["buckets"]},
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
