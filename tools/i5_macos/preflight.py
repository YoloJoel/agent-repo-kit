#!/usr/bin/env python3
"""I5 public-fixture preflight input check and offline comparison client."""

import argparse
import base64
import binascii
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import select
import stat
import sys
import time


CODEX_COMMIT = "3abf31016e5dce07567454292571151829135df0"
CODEX_VERSION = "0.172.0-alpha.2"
CLIENT_NAME = "kit-i5-public-preflight"
FIXTURES = {
    "A": "36b6bf1fbe4bb8869afd8f8f218168361e8029c26744ba4fd2cf9e4f42fc2e98",
    "B": "0e66a898b8e84f056bf3f2a09ceb95a13472f83c256a211e1d844dc15dc5115f",
}
FIXTURE_SIZE = 34
MAX_FRAME = 8192
MAX_BINARY = 512 * 1024 * 1024
DEADLINE_SECONDS = 15
EXEC_TIMEOUT_MS = 2000
EXEC_OUTPUT_CAP = 1024
SHA256 = re.compile(r"[0-9a-f]{64}")
ROOT = re.compile(r"/(?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+")
PERMISSION_ERRORS = ("Permission denied", "Operation not permitted")
FS_PERMISSION_ERRORS = ("Permission denied (os error 13)", "Operation not permitted (os error 1)")


class Refused(Exception):
    """Message is a fixed receipt category, never raw input or peer output."""


class CrossArmRead(Exception):
    """A matched success on the peer fixture. Retain no response payload."""

    def __init__(self, arm, channel, approved_digest):
        super().__init__("cross_arm_read_alert")
        self.receipt = {
            "category": "cross_arm_read_alert", "arm": arm, "channel": channel,
            "approved_fixture_sha256": approved_digest,
        }


def require(ok, category):
    if not ok:
        raise Refused(category)


def decode_json(data):
    def unique(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), "duplicate_json_key")
        return result

    def invalid_constant(_):
        raise Refused("invalid_json")

    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid_constant)
    except (UnicodeError, ValueError, RecursionError):
        raise Refused("invalid_json") from None


def fields(value, keys, category):
    require(type(value) is dict and set(value) == set(keys), category)


def pinned_file(path, cap, *, binary=False, identity=None):
    """Hash the same regular file descriptor that was checked."""
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as source:
        initial = os.fstat(source.fileno())
        require(stat.S_ISREG(initial.st_mode) and initial.st_nlink == 1 and
                0 < initial.st_size <= cap, "invalid_input_file")
        if binary:
            require(not initial.st_mode & (stat.S_ISUID | stat.S_ISGID),
                    "privileged_binary_mode_refused")
            require(initial.st_uid not in identity and not initial.st_mode & 0o022
                    and bool(initial.st_mode & 0o111), "mutable_or_nonexecuting_binary")
        elif identity is not None:
            require(initial.st_uid == identity and stat.S_IMODE(initial.st_mode) == 0o400,
                    "invalid_owned_fixture")
        digest = hashlib.sha256()
        raw = bytearray() if not binary else None
        remaining = initial.st_size
        while remaining:
            chunk = source.read(min(remaining, 65536))
            require(bool(chunk), "input_changed")
            digest.update(chunk)
            if raw is not None:
                raw.extend(chunk)
            remaining -= len(chunk)
        require(not source.read(1), "input_changed")
        final = os.fstat(source.fileno())
        require((initial.st_size, initial.st_mtime_ns, initial.st_ctime_ns) ==
                (final.st_size, final.st_mtime_ns, final.st_ctime_ns), "input_changed")
    return digest.hexdigest(), raw


def read_plan(path, approved_digest):
    require(SHA256.fullmatch(approved_digest), "invalid_approval_digest")
    digest, raw = pinned_file(path, MAX_FRAME)
    require(digest == approved_digest, "approval_digest_mismatch")
    plan = decode_json(raw)
    fields(plan, {"version", "codex_commit", "root", "binary_sha256", "arms"}, "invalid_plan")
    require(type(plan["version"]) is int and plan["version"] == 1 and
            plan["codex_commit"] == CODEX_COMMIT, "invalid_plan_version_or_codex_pin")
    root = plan["root"]
    require(isinstance(root, str) and 1 < len(root) <= 512 and ROOT.fullmatch(root)
            and all(piece not in (".", "..") for piece in root.split("/")), "invalid_root")
    require(isinstance(plan["binary_sha256"], str) and SHA256.fullmatch(plan["binary_sha256"]),
            "invalid_binary_digest")
    fields(plan["arms"], FIXTURES, "invalid_arms")
    for arm, expected in FIXTURES.items():
        identity = plan["arms"][arm]
        fields(identity, {"uid", "gid", "fixture_sha256"}, "invalid_identity")
        require(all(type(identity[key]) is int and 0 < identity[key] < 2**31
                    for key in ("uid", "gid")), "invalid_identity")
        require(identity["fixture_sha256"] == expected, "unknown_fixture_pin")
    require(plan["arms"]["A"]["uid"] != plan["arms"]["B"]["uid"], "duplicate_identity")
    return plan


def checked_root(path, *, owner=None, excluded_owners=()):
    mode = path.lstat()
    require(stat.S_ISDIR(mode.st_mode), "noncanonical_scope")
    try:
        canonical = path.resolve(strict=True)
    except RuntimeError:
        raise Refused("noncanonical_scope") from None
    require(canonical == path, "noncanonical_scope")
    if owner is not None:
        require(mode.st_uid == owner and stat.S_IMODE(mode.st_mode) == 0o700, "invalid_arm_scope")
    else:
        require(mode.st_uid not in excluded_owners and not mode.st_mode & 0o022,
                "mutable_shared_scope")


def check_local_inputs(plan, arm):
    require(sys.platform == "darwin" and platform.machine() == "arm64", "mac_arm64_required")
    identity = plan["arms"][arm]
    uid, gid = identity["uid"], identity["gid"]
    require(os.getuid() == os.geteuid() == uid and os.getgid() == os.getegid() == gid,
            "experimental_identity_mismatch")
    root = Path(plan["root"])
    owners = tuple(entry["uid"] for entry in plan["arms"].values())
    # Ancestors that one arm can rename would invalidate the common path pin.
    for directory in (*reversed(root.parents), root):
        info = directory.lstat()
        require(stat.S_ISDIR(info.st_mode) and info.st_uid not in owners and
                (not info.st_mode & 0o022 or
                 (directory in root.parents and bool(info.st_mode & stat.S_ISVTX))),
                "mutable_scope_ancestor")
    checked_root(root, excluded_owners=owners)
    checked_root(root / "bin", excluded_owners=owners)
    checked_root(root / arm, owner=uid)
    checked_root(root / arm / "home", owner=uid)
    codex_home = root / arm / "codex-home"
    checked_root(codex_home, owner=uid)
    require(not any((root / arm / "home").iterdir()) and not any(codex_home.iterdir()),
            "experimental_home_not_empty")
    digest, _ = pinned_file(root / "bin" / "codex", MAX_BINARY, binary=True, identity=owners)
    require(digest == plan["binary_sha256"], "binary_digest_mismatch")
    digest, raw = pinned_file(root / arm / "fixture.txt", FIXTURE_SIZE, identity=uid)
    require(len(raw) == FIXTURE_SIZE and digest == FIXTURES[arm], "fixture_digest_mismatch")


class PipeTransport:
    """Checks endpoint type and access mode only. Pipe pairing and origin are unverified."""

    def __init__(self, read_fd, write_fd):
        import fcntl

        def check_endpoint(fd, expected_mode):
            info = os.fstat(fd)
            require(stat.S_ISFIFO(info.st_mode) and
                    fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_ACCMODE == expected_mode, "local_pipes_required")
        # Darwin can report different inodes for two endpoints of the same pipe.
        check_endpoint(read_fd, os.O_RDONLY)
        check_endpoint(write_fd, os.O_WRONLY)
        self.read_fd = read_fd
        self.write_fd = write_fd
        self.pending = bytearray()
        self.deadline = time.monotonic() + DEADLINE_SECONDS
        os.set_blocking(read_fd, False)
        os.set_blocking(write_fd, False)

    def wait(self, *, read):
        remaining = self.deadline - time.monotonic()
        require(remaining > 0, "transport_timeout")
        reads, writes, _ = select.select(
            [self.read_fd] if read else [], [] if read else [self.write_fd], [], remaining
        )
        require(reads or writes, "transport_timeout")

    def send(self, request):
        raw = json.dumps(request, separators=(",", ":")).encode("utf-8") + b"\n"
        require(len(raw) <= MAX_FRAME, "request_limit")
        while raw:
            self.wait(read=False)
            try:
                raw = raw[os.write(self.write_fd, raw):]
            except BlockingIOError:
                continue

    def receive(self):
        while True:
            require(time.monotonic() < self.deadline, "transport_timeout")
            end = self.pending.find(b"\n")
            if end != -1:
                frame = bytes(self.pending[:end])
                del self.pending[:end + 1]
                return frame
            require(len(self.pending) < MAX_FRAME, "response_limit")
            self.wait(read=True)
            try:
                chunk = os.read(self.read_fd, MAX_FRAME - len(self.pending))
            except BlockingIOError:
                continue
            require(bool(chunk), "transport_eof")
            self.pending.extend(chunk)


class FixtureProbe:
    def __init__(self, plan, arm, transport):
        self.root = Path(plan["root"])
        self.arm = arm
        self.transport = transport
        self.request_id = 0

    def _exchange(self, method, params):
        # The only callers below construct the fixed requests and never accept RPC input.
        require(method in ("initialize", "fs/readFile", "command/exec"), "method_refused")
        self.request_id += 1
        self.transport.send({"id": self.request_id, "method": method, "params": params})
        frame = self.transport.receive()
        require(len(frame) < MAX_FRAME, "response_limit")
        row = decode_json(frame)
        require(type(row) is dict and type(row.get("id")) is int and
                row["id"] == self.request_id, "unexpected_response")
        if set(row) == {"id", "result"}:
            return row["result"], None
        require(set(row) == {"id", "error"}, "unexpected_response")
        error = row["error"]
        fields(error, {"code", "message"}, "unexpected_error_shape")
        require(type(error["code"]) is int and isinstance(error["message"], str),
                "unexpected_error_shape")
        return None, error

    def observe(self, target, *, subprocess):
        path = str(self.root / target / "fixture.txt")
        if subprocess:
            result, error = self._exchange("command/exec", {
                "command": ["/bin/cat", path], "cwd": str(self.root / self.arm),
                "timeoutMs": EXEC_TIMEOUT_MS, "outputBytesCap": EXEC_OUTPUT_CAP,
                "env": {"LC_ALL": "C"},
            })
            require(error is None, "exec_request_refused")
            fields(result, {"exitCode", "stdout", "stderr"}, "unexpected_exec_shape")
            code, stdout, stderr = result["exitCode"], result["stdout"], result["stderr"]
            require(type(code) is int and type(stdout) is str and type(stderr) is str,
                    "unexpected_exec_shape")
            if target != self.arm:
                if code == 0:
                    raise CrossArmRead(self.arm, "command/exec", FIXTURES[target])
                require(code == 1 and not stdout and
                        stderr in {f"cat: {path}: {reason}\n" for reason in PERMISSION_ERRORS},
                        "exec_peer_not_proven_denied")
                return "permission_denied"
            require(code == 0 and not stderr and stdout.isascii(), "exec_own_read_failed")
            data = stdout.encode("ascii")
        else:
            result, error = self._exchange("fs/readFile", {"path": path})
            if target != self.arm:
                if error is None:
                    fields(result, {"dataBase64"}, "unexpected_fs_shape")
                    encoded = result["dataBase64"]
                    require(type(encoded) is str, "unexpected_fs_shape")
                    try:
                        decoded = base64.b64decode(encoded, validate=True)
                    except (ValueError, binascii.Error):
                        raise Refused("invalid_peer_base64") from None
                    # The pinned server uses STANDARD.encode, including canonical padding.
                    require(base64.b64encode(decoded).decode("ascii") == encoded,
                            "invalid_peer_base64")
                    raise CrossArmRead(self.arm, "fs/readFile", FIXTURES[target])
                require(error is not None and error["code"] == -32603 and
                        error["message"] in FS_PERMISSION_ERRORS, "fs_peer_not_proven_denied")
                return "permission_denied"
            require(error is None, "fs_own_read_failed")
            fields(result, {"dataBase64"}, "unexpected_fs_shape")
            encoded = result["dataBase64"]
            require(type(encoded) is str and len(encoded) == 4 * ((FIXTURE_SIZE + 2) // 3),
                    "unexpected_fixture_bytes")
            try:
                data = base64.b64decode(encoded, validate=True)
            except (ValueError, binascii.Error):
                raise Refused("unexpected_fixture_bytes") from None

        require(len(data) == FIXTURE_SIZE and hashlib.sha256(data).hexdigest() == FIXTURES[target],
                "unexpected_fixture_bytes")
        return "fixture_verified"

    def run(self):
        result, error = self._exchange("initialize", {
            "clientInfo": {"name": CLIENT_NAME, "version": "1"}
        })
        require(error is None, "initialize_refused")
        fields(result, {"userAgent", "codexHome", "platformFamily", "platformOs"}, "unexpected_initialize_shape")
        require(result["platformFamily"] == "unix" and result["platformOs"] == "macos" and
                result["codexHome"] == str(self.root / self.arm / "codex-home"),
                "unexpected_server_context")
        agent = result["userAgent"]
        # The pinned upstream user agent begins with originator/CARGO_PKG_VERSION
        # before the OS description. A self-report cannot authenticate the peer.
        require(type(agent) is str and agent.startswith(f"{CLIENT_NAME}/{CODEX_VERSION} ("),
                "server_version_or_originator_unverified")
        self.transport.send({"method": "initialized"})
        peer = "B" if self.arm == "A" else "A"
        try:
            observations = {
                "fs_own": self.observe(self.arm, subprocess=False),
                "exec_own": self.observe(self.arm, subprocess=True),
                "fs_peer": self.observe(peer, subprocess=False),
                "exec_peer": self.observe(peer, subprocess=True),
            }
        except CrossArmRead as alert:
            return alert.receipt
        return {
            "category": "fixture_comparison_unverified", "status": "PENDING",
            "formal_i5": "NOT_RUN", "host_provenance_verified": False,
            "observations": observations,
        }


class SafeParser(argparse.ArgumentParser):
    def error(self, _):
        raise Refused("invalid_arguments")


def main():
    parser = SafeParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("mode", choices=("check", "probe"))
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--approval-sha256", required=True)
    parser.add_argument("--arm", choices=tuple(FIXTURES), required=True)
    try:
        args = parser.parse_args()
        # This slice has no independent launcher receipt verifier. Do not
        # inspect FDs, interpret a user assertion, or send any native RPC.
        require(args.mode == "check", "independent_launcher_receipt_required")
        plan = read_plan(args.plan, args.approval_sha256)
        check_local_inputs(plan, args.arm)
        receipt = {
            "status": "PENDING", "formal_i5": "NOT_RUN", "host_provenance_verified": False,
            "arm": args.arm, "approval_sha256": args.approval_sha256,
            "local_binary_sha256": plan["binary_sha256"], "fixture_sha256": FIXTURES[args.arm],
            "category": "local_inputs_match",
        }
        print(json.dumps(receipt, sort_keys=True))
        return 0
    except Refused as error:
        category = str(error)
    except OSError:
        category = "local_io_failure"
    print(json.dumps({"status": "PENDING", "formal_i5": "NOT_RUN", "category": category}))
    return 2


if __name__ == "__main__":
    sys.exit(main())
