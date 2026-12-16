"""Plan and retain blocked I4/I5 acceptance receipts without dispatching Codex."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import stat
import subprocess
import sys


TARGET = {
    "commit": "05003cfe3602174f5a54d246222e222396d4fbea",
    "tree": "a228e271449ad7ca67e632008b77f97ef828585a",
    "engine_sha256": "3caa048c246d39572f36d399cfbbd2cc1c49437c69e5e0b11e7491373195e78e",
    "skills_tree": "6b2ed81cd29074c019632deec14ae8e5a1219950",
    "skill_main_bytes": 2198,
    "skill_main_sha256": "b5a1ba693dde7bca1b828d76f98748ee1c776181d6014e92abf98a93ec99fcbc",
}
MATRIX = {
    "i4": {
        "protocol_version": 2, "wall_seconds_per_arm": 2700, "calls_per_arm": 100,
        "arms": ["baseline", "kit"],
        "codex_commit": "2d42293d1d32079068f1e4ed8aa70fdbf146ec01",
    },
    "i5": {
        "arms": ["A", "B"], "first_turns_per_arm": 1,
        "codex_commit": "3abf31016e5dce07567454292571151829135df0",
    },
}
REQUIRED = {
    "i4": (
        "authorization", "target_install_identity", "fresh_v2_freeze", "independent_custody",
        "wide_budget_equivalence", "all_reachable_dispatch_routes", "deadline_and_tool_limit",
        "whole_arm_stop_and_reap", "independent_handler_and_effect_observation",
        "ledger_and_independent_scoring",
    ),
    "i5": (
        "authorization", "target_install_identity", "pinned_native_binary",
        "effective_arm_boundary_and_fresh_sessions", "a_no_target_and_inaccessible_b",
        "b_native_registration_and_install_binding", "frozen_first_prompt_and_capture",
        "raw_trace_payloads_and_complete_close", "first_turn_request_and_result_binding",
        "ordinary_change_performance_gate", "distribution_and_upgrade",
    ),
}
UNSUPPORTED = {
    "i4": ("independent_evaluator_adapter", "native_dispatch_and_whole_arm_stop_adapter"),
    "i5": ("trusted_macos_launcher_adapter", "pinned_raw_trace_reader"),
}
CLASSIFIER_BLOB = "dd9580f65b2e89ff95630b04192b22fab5ff5a39"
LIMIT = 64 * 1024
SHA1 = re.compile(r"[0-9a-f]{40}")
SHA256 = re.compile(r"[0-9a-f]{64}")
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


class Blocked(Exception):
    """A fixed category safe to include in the public summary."""


def require(condition, category):
    if not condition:
        raise Blocked(category)


def json_bytes(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def bounded(stream):
    data = stream.read(LIMIT + 1)
    require(len(data) <= LIMIT, "input_too_large")
    return data


def read_file(path, directory=None):
    with os.fdopen(os.open(path, FILE_FLAGS, dir_fd=directory), "rb") as stream:
        require(stat.S_ISREG(os.fstat(stream.fileno()).st_mode), "input_not_regular")
        return bounded(stream)


def load_json(raw, unique_object):
    try:
        return json.loads(raw.decode(), object_pairs_hook=unique_object)
    except (ValueError, RecursionError):
        raise Blocked("invalid_json") from None


def lanes(suite):
    return tuple(MATRIX) if suite == "all" else (suite,)


def plan_for(suite):
    return {
        "schema_version": 1, "target": TARGET, "suite": suite,
        "matrix": {lane: MATRIX[lane] for lane in lanes(suite)},
        "references": {lane: dict.fromkeys(REQUIRED[lane]) for lane in lanes(suite)},
    }


def check_plan(plan, suite):
    default = plan_for(suite)
    require(type(plan) is dict and plan.keys() == default.keys(), "invalid_plan_shape")
    require(type(plan["schema_version"]) is int and plan["schema_version"] == 1,
            "invalid_plan_version")
    require(json_bytes(plan["target"]) == json_bytes(TARGET), "wrong_product_identity")
    require(plan["suite"] == suite and json_bytes(plan["matrix"]) == json_bytes(default["matrix"]),
            "wrong_suite_or_matrix")
    refs = plan["references"]
    require(type(refs) is dict and refs.keys() == default["references"].keys(),
            "invalid_lane_references")
    for lane, values in refs.items():
        require(type(values) is dict and values.keys() <= set(REQUIRED[lane]),
                "invalid_evidence_reference")
        require(all(value is None or (type(value) is str and SHA256.fullmatch(value))
                    for value in values.values()), "invalid_evidence_reference")


def classifier(source=None):
    if source is None:
        source = read_file(Path(__file__).with_name("fixtures") / "cloud_preflight.py")
    header = f"blob {len(source)}\0".encode()
    require(hashlib.sha1(header + source).hexdigest() == CLASSIFIER_BLOB,
            "classifier_identity_unverified")
    namespace = {"__name__": "kit_acceptance_classifier"}
    exec(compile(source, "tools/fixtures/cloud_preflight.py", "exec"), namespace)
    return namespace


def runner_identity(source=None):
    if source is not None:
        return {"commit": None, "script_sha256": sha256(source)}
    script = Path(__file__).resolve()
    raw = read_file(script)
    commit = None
    if (script.parent.parent / ".git").exists():
        git = ["git", "--no-replace-objects", "--no-optional-locks", "-C", str(script.parent.parent)]
        env = {"PATH": os.defpath, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}
        try:
            found = subprocess.check_output(git + ["rev-parse", "--verify", "HEAD"],
                                            env=env, stderr=subprocess.DEVNULL, timeout=3)
            oid = found.decode("ascii").strip()
            if SHA1.fullmatch(oid):
                stored = subprocess.check_output(
                    git + ["cat-file", "blob", f"{oid}:tools/macos_acceptance.py"],
                    env=env, stderr=subprocess.DEVNULL, timeout=3,
                )
                if raw == stored:
                    commit = oid
        except (OSError, subprocess.SubprocessError, UnicodeError):
            pass
    return {"commit": commit, "script_sha256": sha256(raw)}


def empty_summary(command):
    return {
        "command": command, "status": "BLOCKED", "formal": {"i4": "NOT_RUN", "i5": "NOT_RUN"},
        "host_provenance_verified": False, "executed_arms": [], "phase": "before_dispatch",
        "release": "FAIL_DO_NOT_PROMOTE",
    }


def preflight(command, plan, raw, classify, runner, host):
    summary = empty_summary(command)
    summary.update({
        "suite": plan["suite"], "target": TARGET, "runner": runner,
        "host": host, "plan_sha256": sha256(raw),
        "common_blocking": ([] if host == "darwin_arm64" else ["native_macos_arm64_required"])
        + ([] if runner["commit"] else ["runner_commit_unverified"]),
        "lanes": {},
    })
    for lane in lanes(plan["suite"]):
        refs = plan["references"][lane]
        metadata = {"protocol_version": 2} if lane == "i4" else {}
        summary["lanes"][lane] = {
            "classification": classify(lane, metadata),
            "missing": [name for name in REQUIRED[lane] if not refs.get(name)],
            "submitted_not_verified": [name for name in REQUIRED[lane] if refs.get(name)],
            "unsupported": list(UNSUPPORTED[lane]),
        }
    return summary


def run_identity(fd):
    info = os.fstat(fd)
    require(info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) == 0o700,
            "run_directory_not_private")
    return [info.st_dev, info.st_ino, info.st_uid]


def write_new(fd, name, raw):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    with os.fdopen(os.open(name, flags, 0o600, dir_fd=fd), "wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def keep_run(out, raw, summary):
    require(out.name not in ("", ".", ".."), "invalid_run_directory")
    try:
        parent_path = out.parent.resolve(strict=True)
    except RuntimeError:
        # Python 3.11/3.12 can report a symlink loop as RuntimeError.
        raise Blocked("run_output_unavailable") from None
    parent = os.open(parent_path, DIR_FLAGS)
    try:
        os.mkdir(out.name, 0o700, dir_fd=parent)
        fd = os.open(out.name, DIR_FLAGS, dir_fd=parent)
        try:
            identity = run_identity(fd)
            write_new(fd, "plan.json", raw)
            receipt = {"schema_version": 1, "run_directory_identity": identity, "summary": summary}
            expected = json_bytes(receipt)
            write_new(fd, "receipt.json", expected)
            stored = read_file("receipt.json", fd)
            require(stored == expected, "run_receipt_write_mismatch")
            return sha256(stored)
        finally:
            os.close(fd)
    finally:
        os.close(parent)


def verify(run, logic, runner, expected_digest):
    require(expected_digest is None or SHA256.fullmatch(expected_digest), "invalid_receipt_sha256")
    fd = os.open(run, DIR_FLAGS)
    try:
        identity = run_identity(fd)
        require(set(os.listdir(fd)) == {"plan.json", "receipt.json"}, "incomplete_or_foreign_run")
        raw = read_file("plan.json", fd)
        receipt_raw = read_file("receipt.json", fd)
    finally:
        os.close(fd)
    if expected_digest is not None:
        require(sha256(receipt_raw) == expected_digest, "receipt_digest_mismatch")
    receipt = load_json(receipt_raw, logic["unique_object"])
    plan = load_json(raw, logic["unique_object"])
    require(type(plan) is dict and plan.get("suite") in ("i4", "i5", "all"), "invalid_plan_shape")
    check_plan(plan, plan["suite"])
    require(type(receipt) is dict and type(receipt.get("summary")) is dict,
            "invalid_or_unsupported_receipt")
    host = receipt["summary"].get("host")
    require(host in ("darwin_arm64", "unsupported"), "invalid_or_unsupported_receipt")
    expected = preflight("run", plan, raw, logic["classify"], runner, host)
    require(json_bytes(receipt) == json_bytes({
        "schema_version": 1, "run_directory_identity": identity, "summary": expected,
    }), "receipt_binding_mismatch")
    expected.update(command="verify", phase="verify")
    if expected_digest is None:
        expected.pop("host")
        expected.pop("common_blocking")
        expected.update(receipt="blocked_receipt_structure_only", receipt_integrity="UNVERIFIED")
    else:
        expected.update(receipt="blocked_receipt_matches", receipt_integrity="MATCHED_EXPECTED_SHA256")
    return expected


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Blocked("invalid_arguments")


def arguments():
    parser = Parser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True, parser_class=Parser)
    for name in ("plan", "preflight", "run"):
        command = commands.add_parser(name, allow_abbrev=False)
        command.add_argument("--suite", choices=("all", "i4", "i5"), required=True)
        command.add_argument("--target", required=True)
        if name != "plan":
            command.add_argument("--plan", required=True)
        if name == "run":
            command.add_argument("--out", type=Path, required=True)
    verifier = commands.add_parser("verify", allow_abbrev=False)
    verifier.add_argument("--run", type=Path, required=True)
    verifier.add_argument("--receipt-sha256", help="Expected digest retained independently at run time")
    return parser


def main(argv=None, *, script_source=None, classifier_source=None):
    summary = empty_summary("unknown")
    stage = "arguments"
    try:
        args = arguments().parse_args(argv)
        summary["command"] = args.command
        if args.command != "verify":
            require(args.target == TARGET["commit"], "wrong_target")
        if args.command == "plan":
            print(json_bytes(plan_for(args.suite)).decode(), end="")
            return 0
        stage = "local_input"
        logic = classifier(classifier_source)
        runner = runner_identity(script_source)
        if args.command == "verify":
            stage = "verify"
            summary = verify(args.run, logic, runner, args.receipt_sha256)
        else:
            raw = bounded(sys.stdin.buffer) if args.plan == "-" else read_file(args.plan)
            plan = load_json(raw, logic["unique_object"])
            check_plan(plan, args.suite)
            native = platform.system() == "Darwin" and platform.machine() == "arm64"
            summary = preflight(args.command, plan, raw, logic["classify"], runner,
                                "darwin_arm64" if native else "unsupported")
            if args.command == "run":
                stage = "write_receipt"
                digest = keep_run(args.out, raw, summary)
                summary.update(receipt="saved_blocked_receipt", receipt_sha256=digest)
    except Blocked as error:
        summary.update(category=str(error), failure_stage=stage)
    except FileExistsError:
        summary.update(category="run_directory_exists", failure_stage=stage)
    except OSError:
        category = {
            "write_receipt": "run_output_unavailable", "verify": "run_receipt_unavailable",
        }.get(stage, "local_input_unavailable")
        summary.update(category=category, failure_stage=stage)
    print(json_bytes(summary).decode(), end="")
    return 2


if __name__ == "__main__":
    sys.exit(main())
