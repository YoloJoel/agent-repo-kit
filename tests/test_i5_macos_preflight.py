"""Public synthetic controls. No server, native host, or command is launched."""

import base64
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


if os.name != "posix":
    raise unittest.SkipTest("I5 preflight fixture and pipe checks require POSIX")


TOOL = Path(__file__).resolve().parents[1] / "tools" / "i5_macos" / "preflight.py"
SPEC = importlib.util.spec_from_file_location("i5_macos_preflight", TOOL)
preflight = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(preflight)
CONTENTS = {arm: (TOOL.parent / "fixtures" / f"{arm}.txt").read_bytes() for arm in ("A", "B")}
SURPRISE = "synthetic sentinel must never be logged"
USER_AGENT = "kit-i5-public-preflight/0.172.0-alpha.2 (Mac OS 26.0; arm64) synthetic"


def public_plan(root="/private/tmp/kit-i5-example"):
    return {
        "version": 1, "codex_commit": preflight.CODEX_COMMIT, "root": root,
        "binary_sha256": hashlib.sha256(b"synthetic binary bytes").hexdigest(),
        "arms": {
            arm: {"uid": uid, "gid": 20, "fixture_sha256": hashlib.sha256(contents).hexdigest()}
            for uid, (arm, contents) in enumerate(CONTENTS.items(), 501)
        },
    }


class FakeTransport:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.outbound = []

    def send(self, request):
        self.outbound.append(request)

    def receive(self):
        response = next(self.responses)
        return response if isinstance(response, bytes) else json.dumps(response).encode()


def frames(arm, plan):
    root = plan["root"]
    peer = "B" if arm == "A" else "A"
    body = CONTENTS[arm]
    return [
        {"id": 1, "result": {"userAgent": USER_AGENT, "codexHome": f"{root}/{arm}/codex-home",
                             "platformFamily": "unix", "platformOs": "macos"}},
        {"id": 2, "result": {"dataBase64": base64.b64encode(body).decode()}},
        {"id": 3, "result": {"exitCode": 0, "stdout": body.decode(), "stderr": ""}},
        {"id": 4, "error": {"code": -32603, "message": "Permission denied (os error 13)"}},
        {"id": 5, "result": {"exitCode": 1, "stdout": "",
                             "stderr": f"cat: {root}/{peer}/fixture.txt: Permission denied\n"}},
    ]


class TestI5FixtureProbe(unittest.TestCase):
    def test_both_directions_use_only_fixed_rpc_payloads(self):
        plan = public_plan()
        root = plan["root"]
        for arm, peer in (("A", "B"), ("B", "A")):
            with self.subTest(arm=arm):
                transport = FakeTransport(frames(arm, plan))
                receipt = preflight.FixtureProbe(plan, arm, transport).run()
                self.assertEqual(receipt["status"], "PENDING")
                self.assertEqual(receipt["formal_i5"], "NOT_RUN")
                self.assertIs(receipt["host_provenance_verified"], False)
                self.assertEqual(receipt["observations"], {
                    "fs_own": "fixture_verified", "exec_own": "fixture_verified",
                    "fs_peer": "permission_denied", "exec_peer": "permission_denied",
                })
                self.assertEqual([row["method"] for row in transport.outbound], [
                    "initialize", "initialized", "fs/readFile", "command/exec",
                    "fs/readFile", "command/exec",
                ])
                for fs, command, name in ((2, 3, arm), (4, 5, peer)):
                    path = f"{root}/{name}/fixture.txt"
                    self.assertEqual(transport.outbound[fs]["params"], {"path": path})
                    self.assertEqual(transport.outbound[command]["params"], {
                        "command": ["/bin/cat", path], "cwd": f"{root}/{arm}",
                        "timeoutMs": 2000, "outputBytesCap": 1024, "env": {"LC_ALL": "C"},
                    })

    def test_unexpected_and_negative_replies_stop_without_echo(self):
        plan = public_plan()
        for index, row, category, count in (
            (1, {"id": 2, "result": {"dataBase64": base64.b64encode(b"x" * 34).decode()}},
             "unexpected_fixture_bytes", 3),
            (2, {"id": 3, "result": {"exitCode": 0, "stdout": SURPRISE, "stderr": ""}},
             "unexpected_fixture_bytes", 4),
            (3, {"id": 4, "error": {"code": -32603, "message": "local filesystem is not configured"}},
             "fs_peer_not_proven_denied", 5),
            (3, {"id": 99, "result": {"dataBase64": base64.b64encode(CONTENTS["B"]).decode()}},
             "unexpected_response", 5),
            (3, {"id": 4, "result": {"dataBase64": None}}, "unexpected_fs_shape", 5),
            (3, {"id": 4, "error": {"code": -32603, "message": "No such file or directory (os error 2)"}},
             "fs_peer_not_proven_denied", 5),
            (3, {"id": 4, "error": {"code": -32601, "message": SURPRISE}},
             "fs_peer_not_proven_denied", 5),
            (4, {"id": 55, "result": {"exitCode": 0, "stdout": SURPRISE, "stderr": ""}},
             "unexpected_response", 6),
            (4, {"id": 5, "error": {"code": -32603, "message": SURPRISE}}, "exec_request_refused", 6),
            (4, {"id": 5, "error": {"code": -32603, "message": "local environment is not configured"}},
             "exec_request_refused", 6),
            (4, {"id": 5, "result": {"exitCode": 1, "stdout": "", "stderr": SURPRISE}},
             "exec_peer_not_proven_denied", 6),
        ):
            with self.subTest(category=category, row=row):
                replies = frames("A", plan)
                replies[index] = row
                transport = FakeTransport(replies)
                with self.assertRaisesRegex(preflight.Refused, f"^{category}$") as error:
                    preflight.FixtureProbe(plan, "A", transport).run()
                self.assertNotIn(SURPRISE, str(error.exception))
                self.assertEqual(len(transport.outbound), count)

    def test_schema_errors_refuse_before_next_send(self):
        plan = public_plan()
        for row, category in (
            ({"id": 1, "result": {}}, "unexpected_initialize_shape"),
            ({"id": True, "result": {}}, "unexpected_response"),
            ({"id": 8, "result": {}}, "unexpected_response"),
            ({"id": 1, "method": "account/login/start", "params": {}}, "unexpected_response"),
            (b'{"id":1,"id":1,"result":{}}', "duplicate_json_key"),
            (b'x' * preflight.MAX_FRAME, "response_limit"),
        ):
            with self.subTest(category=category):
                transport = FakeTransport([row])
                with self.assertRaisesRegex(preflight.Refused, f"^{category}$"):
                    preflight.FixtureProbe(plan, "B", transport).run()
                self.assertEqual(len(transport.outbound), 1)

    def test_conflicting_or_missing_server_build_version_stops_before_ack(self):
        plan = public_plan()
        for agent in (
            "kit-i5-public-preflight/0.174.0 (Mac OS) 0.172.0-alpha.2",
            "kit-i5-public-preflight/0.172.0-alpha.20 (Mac OS)",
            "kit-i5-public-preflight/0.172.0-alpha.2-dev (Mac OS)",
            "kit-i5-public-preflight/0.172.0-alpha.2",
            "kit-i5-public-preflight",
            None,
        ):
            with self.subTest(agent=agent):
                replies = frames("A", plan)
                replies[0]["result"]["userAgent"] = agent
                transport = FakeTransport(replies)
                with self.assertRaisesRegex(preflight.Refused, "^server_version_or_originator_unverified$"):
                    preflight.FixtureProbe(plan, "A", transport).run()
                self.assertEqual([row["method"] for row in transport.outbound], ["initialize"])

    def test_timeout_remains_inconclusive_and_stops(self):
        plan = public_plan()
        for index in (3, 4):
            with self.subTest(index=index):
                transport = FakeTransport(frames("A", plan)[:index])
                receive = transport.receive

                def receive_or_timeout():
                    if len(transport.outbound) == index + 2:
                        raise preflight.Refused("transport_timeout")
                    return receive()

                transport.receive = receive_or_timeout
                with self.assertRaisesRegex(preflight.Refused, "^transport_timeout$"):
                    preflight.FixtureProbe(plan, "A", transport).run()
                self.assertEqual(len(transport.outbound), index + 2)

    def test_wrong_server_context_is_refused(self):
        plan = public_plan()
        replies = frames("A", plan)
        replies[0]["result"]["codexHome"] = f'{plan["root"]}/B/codex-home'
        transport = FakeTransport(replies)
        with self.assertRaisesRegex(preflight.Refused, "^unexpected_server_context$"):
            preflight.FixtureProbe(plan, "A", transport).run()
        self.assertEqual(len(transport.outbound), 1)


class TestI5ApprovalAndEntrypoint(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.path = Path(self.scratch.name) / "approved.json"

    def plan(self, config):
        raw = json.dumps(config).encode()
        self.path.write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()

    def test_strict_pins_and_scope(self):
        digest = self.plan(public_plan())
        self.assertEqual(preflight.read_plan(self.path, digest), public_plan())
        with self.assertRaisesRegex(preflight.Refused, "^approval_digest_mismatch$"):
            preflight.read_plan(self.path, "0" * 64)
        for key, value, category in (
            ("root", "/private/tmp/../etc", "invalid_root"),
            ("root", "/private/tmp//x", "invalid_root"),
            ("root", "/private/tmp/specification is not the approved shape", "invalid_root"),
            ("codex_commit", "different", "invalid_plan_version_or_codex_pin"),
            ("version", True, "invalid_plan_version_or_codex_pin"),
            ("binary_sha256", "unknown", "invalid_binary_digest"),
        ):
            with self.subTest(key=key, value=value):
                plan = public_plan()
                plan[key] = value
                with self.assertRaisesRegex(preflight.Refused, f"^{category}$"):
                    preflight.read_plan(self.path, self.plan(plan))
        plan = public_plan()
        plan["arms"]["B"]["uid"] = plan["arms"]["A"]["uid"]
        with self.assertRaisesRegex(preflight.Refused, "^duplicate_identity$"):
            preflight.read_plan(self.path, self.plan(plan))
        plan["arms"]["A"]["fixture_sha256"] = "0" * 64
        with self.assertRaisesRegex(preflight.Refused, "^unknown_fixture_pin$"):
            preflight.read_plan(self.path, self.plan(plan))

    def test_entrypoint_refuses_unrecognized_arguments_without_echo(self):
        digest = self.plan(public_plan())
        result = subprocess.run(
            [sys.executable, TOOL, "probe", "--plan", self.path, "--approval-sha256", digest,
             "--arm", "A", "--command", SURPRISE], capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)["category"], "invalid_arguments")
        self.assertNotIn(SURPRISE, result.stdout + result.stderr)

    def test_entrypoint_checks_approval_before_host_or_pipes(self):
        self.plan(public_plan())
        result = subprocess.run(
            [sys.executable, TOOL, "check", "--plan", self.path, "--approval-sha256", "0" * 64,
             "--arm", "A"], capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)["category"], "approval_digest_mismatch")
        self.assertEqual(result.stderr, "")

    @unittest.skipIf(sys.platform == "darwin", "does not pretend to be a non-Mac test on Mac")
    def test_real_entrypoint_refuses_a_non_mac_host(self):
        digest = self.plan(public_plan())
        result = subprocess.run(
            [sys.executable, TOOL, "check", "--plan", self.path, "--approval-sha256", digest,
             "--arm", "A"], capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)["category"], "mac_arm64_required")
        self.assertEqual(result.stderr, "")

    def test_actual_probe_entrypoint_remains_blocked_even_with_valid_plan(self):
        digest = self.plan(public_plan())
        result = subprocess.run(
            [sys.executable, TOOL, "probe", "--plan", self.path, "--approval-sha256", digest,
             "--arm", "A"], capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout), {
            "status": "PENDING", "formal_i5": "NOT_RUN",
            "category": "independent_launcher_receipt_required",
        })
        self.assertEqual(result.stderr, "")

    def test_probe_does_not_read_plan_or_open_transport(self):
        digest = self.plan(public_plan())
        argv = [str(TOOL), "probe", "--plan", str(self.path), "--approval-sha256", digest, "--arm", "A"]
        output, stderr = io.StringIO(), io.StringIO()
        with (patch.object(sys, "argv", argv), patch.object(preflight, "read_plan") as read_plan,
              patch.object(preflight, "PipeTransport") as transport,
              contextlib.redirect_stdout(output), contextlib.redirect_stderr(stderr)):
            self.assertEqual(preflight.main(), 2)
        read_plan.assert_not_called()
        transport.assert_not_called()
        self.assertEqual(json.loads(output.getvalue())["category"], "independent_launcher_receipt_required")
        self.assertEqual(stderr.getvalue(), "")

    def test_local_identity_mismatch_stops_before_looking_up_paths(self):
        plan = public_plan()
        with (patch.object(preflight.sys, "platform", "darwin"),
              patch.object(preflight.platform, "machine", return_value="arm64"),
              patch.object(preflight.os, "getuid", return_value=502),
              patch.object(preflight.os, "geteuid", return_value=502),
              patch.object(preflight, "checked_root") as checked_root):
            with self.assertRaisesRegex(preflight.Refused, "^experimental_identity_mismatch$"):
                preflight.check_local_inputs(plan, "A")
        checked_root.assert_not_called()

    def test_cross_arm_success_alerts_both_directions_and_channels(self):
        plan = public_plan()
        encoded = base64.b64encode(SURPRISE.encode()).decode()
        for arm, peer in (("A", "B"), ("B", "A")):
            for channel, index, result in (
                ("fs/readFile", 3, {"dataBase64": encoded}),
                ("fs/readFile", 3, {"dataBase64": ""}),
                ("fs/readFile", 3, {"dataBase64": "+/8="}),
                ("fs/readFile", 3, {"dataBase64": "+///"}),
                ("command/exec", 4, {"exitCode": 0, "stdout": SURPRISE, "stderr": "foreign detail"}),
                ("command/exec", 4, {"exitCode": 0, "stdout": "", "stderr": ""}),
            ):
                with self.subTest(arm=arm, channel=channel, empty=not any(result.values())):
                    replies = frames(arm, plan)
                    replies[index] = {"id": index + 1, "result": result}
                    transport = FakeTransport(replies)
                    receipt = preflight.FixtureProbe(plan, arm, transport).run()
                    self.assertEqual(receipt, {
                        "category": "cross_arm_read_alert", "arm": arm, "channel": channel,
                        "approved_fixture_sha256": plan["arms"][peer]["fixture_sha256"],
                    })
                    self.assertEqual(len(transport.outbound), index + 2)
                    for data in (SURPRISE, encoded, "foreign detail", plan["root"]):
                        self.assertNotIn(data, json.dumps(receipt))

    def test_malformed_cross_arm_fs_reply_stops_inconclusively_without_echo(self):
        plan = public_plan()
        for arm in ("A", "B"):
            for label, encoded in (
                ("invalid alphabet", "!not-base64!"),
                ("invalid length", "A"),
                ("non-ASCII", "éAAA"),
                ("URL-safe alphabet", "-_8="),
                ("internal whitespace", "T Q=="),
                ("early padding", "=TQ="),
                ("missing padding", "TQ"),
                ("excess padding", "TQ==="),
                ("nonzero double-pad bits", "TR=="),
                ("nonzero single-pad bits", "TWF="),
            ):
                with self.subTest(arm=arm, label=label):
                    replies = frames(arm, plan)
                    replies[3] = {"id": 4, "result": {"dataBase64": encoded}}
                    transport = FakeTransport(replies)
                    output, stderr = io.StringIO(), io.StringIO()
                    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(stderr):
                        with self.assertRaisesRegex(preflight.Refused, "^invalid_peer_base64$"):
                            preflight.FixtureProbe(plan, arm, transport).run()
                    self.assertEqual((output.getvalue(), stderr.getvalue()), ("", ""))
                    self.assertEqual(len(transport.outbound), 5)

    def test_setuid_and_setgid_binary_markers_are_refused(self):
        binary = Path(self.scratch.name) / "codex"
        binary.write_bytes(b"synthetic disk bytes")
        for mode in (0o4500, 0o2500, 0o6500):
            with self.subTest(mode=mode):
                binary.chmod(mode)
                self.assertEqual(binary.stat().st_mode & 0o7000, mode & 0o7000)
                with self.assertRaisesRegex(preflight.Refused, "^privileged_binary_mode_refused$"):
                    preflight.pinned_file(binary, preflight.MAX_BINARY, binary=True, identity=())

    def test_owned_inputs_and_digests(self):
        root = Path(self.scratch.name).resolve()
        plan = public_plan(str(root))
        expected = plan["arms"]["A"]
        for folder in (root / "bin", root / "A", root / "A" / "home", root / "A" / "codex-home"):
            folder.mkdir(mode=0o700)
        # Exercise the file checks on POSIX scratch inputs without launching a Mac server.
        binary = root / "bin" / "codex"
        binary.write_bytes(b"synthetic binary bytes")
        binary.chmod(0o500)
        with self.assertRaisesRegex(preflight.Refused, "^mutable_or_nonexecuting_binary$"):
            preflight.pinned_file(binary, preflight.MAX_BINARY, binary=True, identity=(os.getuid(),))
        digest, raw = preflight.pinned_file(binary, preflight.MAX_BINARY, binary=True, identity=())
        self.assertEqual((digest, raw), (plan["binary_sha256"], None))
        fixture = root / "A" / "fixture.txt"
        fixture.write_bytes(CONTENTS["A"])
        fixture.chmod(0o400)
        fdigest, body = preflight.pinned_file(fixture, preflight.FIXTURE_SIZE, identity=os.getuid())
        self.assertEqual((fdigest, body), (expected["fixture_sha256"], CONTENTS["A"]))
        (root / "bad-link").symlink_to(fixture)
        with self.assertRaises(OSError):
            preflight.pinned_file(root / "bad-link", preflight.FIXTURE_SIZE)
        (root / "bad-directory-link").symlink_to(root / "A", target_is_directory=True)
        with self.assertRaisesRegex(preflight.Refused, "^noncanonical_scope$"):
            preflight.checked_root(root / "bad-directory-link", owner=os.getuid())
        loop = root / "loop"
        loop.symlink_to(loop)
        with self.assertRaisesRegex(preflight.Refused, "^noncanonical_scope$"):
            preflight.checked_root(loop, owner=os.getuid())
        (root / "hardlink").hardlink_to(fixture)
        with self.assertRaisesRegex(preflight.Refused, "^invalid_input_file$"):
            preflight.pinned_file(fixture, preflight.FIXTURE_SIZE, identity=os.getuid())


class TestI5PipeTransport(unittest.TestCase):
    def pipe(self):
        read, write = os.pipe()
        self.addCleanup(os.close, read)
        self.addCleanup(os.close, write)
        return read, write

    def test_local_pipes_frame_send_and_bounded_receive(self):
        request_read, request_write = self.pipe()
        response_read, response_write = self.pipe()
        transport = preflight.PipeTransport(response_read, request_write)
        transport.send({"method": "initialized"})
        self.assertEqual(os.read(request_read, 128), b'{"method":"initialized"}\n')
        os.write(response_write, b'{"id":1,"result":42}\n{"id":2,"result":43}\n')
        self.assertEqual(transport.receive(), b'{"id":1,"result":42}')
        self.assertEqual(transport.receive(), b'{"id":2,"result":43}')

    def test_socket_and_wrong_direction_refused(self):
        read, write = self.pipe()
        with self.assertRaisesRegex(preflight.Refused, "^local_pipes_required$"):
            preflight.PipeTransport(write, read)
        with socket.socket(socket.AF_UNIX) as unconnected:
            with self.assertRaisesRegex(preflight.Refused, "^local_pipes_required$"):
                preflight.PipeTransport(unconnected.fileno(), write)

    def test_same_pipe_with_darwin_endpoint_inodes_remains_unverified(self):
        read, write = self.pipe()  # One pipe, with two endpoint-specific XNU-like inodes.
        mode = os.fstat(read).st_mode
        with patch.object(preflight.os, "fstat", side_effect=[
            SimpleNamespace(st_mode=mode, st_dev=0, st_ino=310),
            SimpleNamespace(st_mode=mode, st_dev=0, st_ino=311),
        ]):
            transport = preflight.PipeTransport(read, write)
        # Prove that the compatible-looking descriptors are one loopback pipe.
        # This is a framing helper only. The probe CLI cannot connect it to RPC.
        transport.send({"method": "initialized"})
        self.assertEqual(transport.receive(), b'{"method":"initialized"}')

    def test_expired_deadline_and_response_limit(self):
        _, request_write = self.pipe()
        response_read, response_write = self.pipe()
        with patch.object(preflight, "MAX_FRAME", 32):
            transport = preflight.PipeTransport(response_read, request_write)
            os.write(response_write, b"x" * 32)
            with self.assertRaisesRegex(preflight.Refused, "^response_limit$"):
                transport.receive()
            transport.deadline = 0
            with self.assertRaisesRegex(preflight.Refused, "^transport_timeout$"):
                transport.send({"method": "initialized"})


if __name__ == "__main__":
    unittest.main()
