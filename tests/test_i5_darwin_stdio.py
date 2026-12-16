"""Public controls for the Darwin stdio observation bridge."""

from contextlib import ExitStack, redirect_stdout
import ctypes as c
from dataclasses import replace
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools.i5_macos import darwin_stdio as bridge
from tools.i5_macos import preflight


class DarwinStdioTests(unittest.TestCase):
    def test_pipe_observations_require_correct_directions_and_reciprocal_peers(self):
        read, write = bridge._Pipe(1, 10, 20), bridge._Pipe(2, 20, 10)
        self.assertEqual(bridge._pair(read, write), {10, 20})
        for other, category in (
            (bridge._Pipe(1, 20, 10), "stdio_direction_mismatch"),
            (bridge._Pipe(2, 20, 30), "stdio_peer_mismatch"),
            (bridge._Pipe(2, 40, 10), "stdio_peer_mismatch"),
            (bridge._Pipe(2, 0, 10), "stdio_peer_mismatch"),
        ):
            with self.subTest(category=category), self.assertRaisesRegex(preflight.Refused, category):
                bridge._pair(read, other)

    def test_matching_endpoints_of_a_single_pipe_do_not_prove_two_stdio_channels(self):
        parent, child = os.getpid(), -1
        incoming = bridge._Pipe(1, 10, 20)
        outgoing = bridge._Pipe(2, 20, 10)
        by_fd = {(child, 0): incoming, (parent, 7): outgoing,
                 (parent, 8): incoming, (child, 1): outgoing}
        with self.assertRaisesRegex(preflight.Refused, "stdio_channels_not_independent"):
            bridge._stdio(PipeSamples(by_fd), child, 7, 8)

    def test_kernel_failures_wrong_types_and_short_fills_stop_structurally(self):
        observer = object.__new__(bridge._Darwin)
        for count in (0, c.sizeof(bridge._PipeFDInfo) - 1):
            observer._pidfdinfo = lambda *args, size=count: size
            with self.assertRaisesRegex(preflight.Refused, "native_pipe_observation_unavailable"):
                observer.pipe(os.getpid(), 0)

        def wrong_type(pid, fd, flavor, target, size):
            target._obj.file.type = 2
            return size

        observer._pidfdinfo = wrong_type
        with self.assertRaisesRegex(preflight.Refused, "native_pipe_required"):
            observer.pipe(os.getpid(), 0)

    def test_kernel_process_binding_requires_held_parent_arm_and_executable_path(self):
        observer = object.__new__(bridge._Darwin)
        binary = Path("/managed/public/bin/codex")

        def sample(pid, flavor, flag, target, size):
            info = target._obj
            info.pid, info.ppid = pid, os.getpid()
            info.uid = info.ruid = info.svuid = 501
            info.gid = info.rgid = info.svgid = 20
            info.start_sec, info.start_usec = 22, 17
            return size

        def sample_path(pid, path, size):
            path.value = os.fsencode(binary)
            return len(path.value)

        observer._pidinfo, observer._pidpath = sample, sample_path
        self.assertEqual(observer.process(7, 501, 20, binary), (22, 17))
        with self.assertRaisesRegex(preflight.Refused, "child_arm_identity_mismatch"):
            observer.process(7, 502, 20, binary)
        with self.assertRaisesRegex(preflight.Refused, "child_executable_path_mismatch"):
            observer.process(7, 501, 20, binary.with_name("other"))

    def test_prepare_uses_existing_plan_and_local_scope_gates(self):
        plan = {"version": 1, "codex_commit": preflight.CODEX_COMMIT, "root": "/managed/public",
                "binary_sha256": "a" * 64, "arms": {
                    arm: {"uid": uid, "gid": 20, "fixture_sha256": preflight.FIXTURES[arm]}
                    for arm, uid in (("A", 501), ("B", 502))}}
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "plan.json"
            raw = json.dumps(plan).encode()
            file.write_bytes(raw)
            digest = hashlib.sha256(raw).hexdigest()
            with patch.object(preflight, "check_local_inputs") as check:
                prepared = bridge.prepare_arm(file, digest, "B")
                check.assert_called_once_with(plan, "B")
                self.assertEqual((prepared.arm, prepared.uid, prepared.binary_sha256), ("B", 502, "a" * 64))
                file.write_bytes(raw + b"\n")
                alternate = bridge.prepare_arm(file, hashlib.sha256(file.read_bytes()).hexdigest(), "B")
                self.assertEqual(alternate, prepared)
                with self.assertRaisesRegex(preflight.Refused, "approval_digest_mismatch"):
                    bridge.prepare_arm(file, digest, "B")

    def test_sampled_child_binding_remains_pending_and_rechecks_after_file_checks(self):
        with ExitStack() as cleanup:
            req_read, req_write = os.pipe()
            res_read, res_write = os.pipe()
            cleanup.callback(os.close, req_read)
            cleanup.callback(os.close, res_write)
            request = cleanup.enter_context(os.fdopen(req_write, "wb"))
            response = cleanup.enter_context(os.fdopen(res_read, "rb"))
            # An unspawned fixture object; observations are explicit test doubles.
            child = object.__new__(subprocess.Popen)
            child.pid, child.stdin, child.stdout = 77777, request, response
            child.poll = lambda: None
            arm = bridge._Arm(Path("/managed/public"), "A", os.getuid(), os.getgid(),
                              (501, 502), "b" * 64)
            parent = os.getpid()
            samples = PipeSamples({
                (child.pid, 0): bridge._Pipe(1, 10, 20),
                (parent, req_write): bridge._Pipe(2, 20, 10),
                (parent, res_read): bridge._Pipe(1, 30, 40),
                (child.pid, 1): bridge._Pipe(2, 40, 30),
            })
            files = [(arm.binary_sha256, None), (preflight.FIXTURES["A"], b"x" * preflight.FIXTURE_SIZE)]
            with (
                patch.object(bridge, "_Darwin", return_value=samples),
                patch.object(preflight, "pinned_file", side_effect=files * 2),
            ):
                result = bridge.observe_owned_child(arm, child)
                injected = "public-unverified-plan-text"
                # The earlier context accepted this text without touching the child or pipes.
                with self.assertRaises(TypeError):
                    bridge.observe_owned_child(replace(arm, plan_sha256=injected), child)
                original_again = bridge.observe_owned_child(arm, child)
            self.assertEqual((result["category"], result["status"], result["formal_i5"]),
                             ("native_stdio_binding_observed", "PENDING", "NOT_RUN"))
            self.assertFalse(result["host_provenance_verified"])
            self.assertEqual(original_again, result)
            self.assertNotIn("plan_sha256", result)
            self.assertNotIn(injected, json.dumps(result))
            self.assertNotIn("pid", result)
            self.assertNotIn("channels", result)
            with patch.object(bridge, "_Darwin", return_value=samples),                  patch.object(samples, "process", side_effect=((22, 18), (22, 19))),                  patch.object(preflight, "pinned_file", side_effect=files):
                with self.assertRaisesRegex(preflight.Refused, "managed_child_binding_changed"):
                    bridge.observe_owned_child(arm, child)

    def test_cli_has_no_plan_config_path_process_or_fd_input(self):
        output = io.StringIO()
        with redirect_stdout(output), patch.object(bridge, "_Darwin") as observer:
            self.assertEqual(bridge.main(["--pid", "123"]), 2)
        observer.assert_not_called()
        self.assertEqual(json.loads(output.getvalue()), {
            "category": "native_child_not_accepted_by_cli", "status": "PENDING",
            "formal_i5": "NOT_RUN", "host_provenance_verified": False,
        })


class PipeSamples:
    def __init__(self, samples):
        self.samples = samples

    def pipe(self, pid, fd):
        return self.samples[pid, fd]

    def process(self, *_):
        return 22, 17
