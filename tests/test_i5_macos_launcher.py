"""Public receipt controls for the fixed challenge echo child. No native runner."""

from concurrent.futures import ThreadPoolExecutor
import contextlib
from dataclasses import replace
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Barrier
import unittest
from unittest.mock import patch

from tools.i5_macos import launcher


PLAN = hashlib.sha256(b"kit-public-synthetic-plan").hexdigest()
OTHER_PLAN = hashlib.sha256(b"kit-other-public-synthetic-plan").hexdigest()


def start(arm="A", run="public-test"):
    return launcher._start_fake(run, arm, PLAN, policy=launcher._FAKE_POLICY)


class LauncherGateTests(unittest.TestCase):
    def test_public_cli_still_blocks_before_even_creating_pipes(self):
        captured = io.StringIO()
        with (patch.object(launcher.os, "pipe", side_effect=AssertionError("pipe created")),
              patch.object(launcher.subprocess, "Popen", side_effect=AssertionError("child spawned")),
              contextlib.redirect_stdout(captured)):
            self.assertEqual(launcher.main(), 2)
        self.assertEqual(json.loads(captured.getvalue()), {
            "category": "independent_launcher_provider_required",
            "status": "PENDING", "formal_i5": "NOT_RUN", "host_provenance_verified": False,
        })

    def test_actual_launcher_and_existing_preflight_entrypoints_still_block(self):
        directory = Path(launcher.__file__).resolve().parent
        commands = [
            (directory / "launcher.py", (), "independent_launcher_provider_required"),
            (directory / "preflight.py",
             ("probe", "--plan", "not-read.json", "--approval-sha256", PLAN, "--arm", "A"),
             "independent_launcher_receipt_required"),
        ]
        for script, args, category in commands:
            with self.subTest(script=script.name):
                result = subprocess.run([sys.executable, str(script), *args],
                                        capture_output=True, text=True, timeout=5, check=False)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stderr, "")
                receipt = json.loads(result.stdout)
                self.assertEqual(receipt["category"], category)
                self.assertEqual(receipt["status"], "PENDING")
                self.assertEqual(receipt["formal_i5"], "NOT_RUN")

    def test_absent_or_claimed_only_policy_spawns_no_child(self):
        for policy in (None, True, "approved", {"attested": True}, object()):
            with self.subTest(policy=type(policy).__name__):
                with (patch.object(launcher.os, "pipe") as pipe,
                      patch.object(launcher.subprocess, "Popen") as spawn,
                      patch.object(launcher.os, "write") as write,
                      self.assertRaisesRegex(launcher._Refused, "^synthetic_policy_not_bound$")):
                    launcher._start_fake("public-test", "A", PLAN, policy=policy)
                pipe.assert_not_called()
                spawn.assert_not_called()
                write.assert_not_called()

    def test_external_executable_or_endpoints_are_not_accepted(self):
        with patch.object(launcher.subprocess, "Popen") as spawn:
            for extra in ({"argv": ["/bin/false"]}, {"stdin": 0}, {"stdout": 1}, {"env": {}}):
                with self.subTest(argument=next(iter(extra))):
                    with self.assertRaises(TypeError):
                        launcher._start_fake("public-test", "A", PLAN,
                                             policy=launcher._FAKE_POLICY, **extra)
            spawn.assert_not_called()


@unittest.skipUnless(sys.platform == "linux", "synthetic process observation uses Linux procfs")
class SyntheticReceiptTests(unittest.TestCase):
    def assert_refused_before_input(self, fake, action, reason):
        with (patch.object(launcher.os, "write", side_effect=AssertionError("input written")),
              self.assertRaisesRegex(launcher._Refused, f"^{reason}$")):
            action()
        self.assertEqual(fake.finish(), 0)

    def test_live_arms_send_and_verify_distinct_echoes_on_their_owned_pipes(self):
        real_popen = subprocess.Popen
        with patch.object(launcher.subprocess, "Popen", wraps=real_popen) as spawn:
            with start("A") as arm_a, start("B") as arm_b:
                self.assertTrue(arm_a.offer.challenge != arm_b.offer.challenge)
                arms = (("A", arm_a), ("B", arm_b))
                writes = {}
                for arm, fake in arms:
                    binding = fake._binding
                    self.assertEqual(binding.offer.arm, arm)
                    self.assertEqual(binding.offer.plan_sha256, PLAN)
                    self.assertEqual(binding.identity.pid, binding.process.pid)
                    self.assertGreater(binding.identity.start_ticks, 0)
                    self.assertEqual(binding.identity.uids, (os.getuid(),) * 4)
                    self.assertEqual(binding.identity.gids, (os.getgid(),) * 4)
                    self.assertIsNone(binding.process.poll())
                    writes[fake._request.fileno()] = fake.offer.challenge.encode("ascii")

                real_write = os.write
                observed_writes = set()

                def verify_write(fd, data):
                    self.assertIn(fd, writes)
                    self.assertTrue(data == writes[fd], "unbound input on owned request pipe")
                    self.assertEqual(len(data), launcher._FAKE_CHALLENGE_SIZE)
                    observed_writes.add(fd)
                    return real_write(fd, data)

                with patch.object(launcher.os, "write", side_effect=verify_write):
                    for _, fake in arms:
                        fake.send_fake_challenge(fake.claim(fake.offer))
                self.assertEqual(observed_writes, set(writes))
                for _, fake in arms:
                    self.assertIsNone(fake._process.poll())

                real_read = os.read
                responses = {
                    fake._response.fileno(): launcher._FAKE_ECHO_PREFIX
                    + fake.offer.challenge.encode("ascii") + b"\n"
                    for _, fake in arms
                }
                observed_replies = set()

                def verify_read(fd, size):
                    self.assertIn(fd, responses)
                    reply = real_read(fd, size)
                    if reply:
                        self.assertTrue(reply == responses[fd], "wrong echo on owned response pipe")
                        observed_replies.add(fd)
                    return reply

                with patch.object(launcher.os, "read", side_effect=verify_read):
                    for _, fake in arms:
                        self.assertEqual(fake.finish(), launcher._FAKE_CHALLENGE_SIZE)
                        self.assertTrue(fake._binding.request.closed)
                        self.assertTrue(fake._binding.response.closed)
                self.assertEqual(observed_replies, set(responses))

            self.assertEqual(spawn.call_count, 2)
            for call in spawn.call_args_list:
                self.assertEqual(call.args, (launcher._FAKE_ARGV,))
                self.assertEqual(call.kwargs["env"], {})
                self.assertTrue(call.kwargs["close_fds"])
                self.assertEqual(call.kwargs["stderr"], subprocess.DEVNULL)

    def test_fixed_child_ready_precedes_procfs_observation_without_input(self):
        real_ready = launcher._wait_fake_ready
        real_observe = launcher._linux_fake_identity
        observed = []

        def ready(response):
            real_ready(response)
            observed.append("child_ready")

        def observe(*args):
            self.assertEqual(observed, ["child_ready"])
            observed.append("procfs")
            return real_observe(*args)

        with (patch.object(launcher, "_wait_fake_ready", side_effect=ready),
              patch.object(launcher, "_linux_fake_identity", side_effect=observe),
              patch.object(launcher.os, "write", side_effect=AssertionError("input written")),
              start() as fake):
            self.assertEqual(observed, ["child_ready", "procfs"])
            self.assertEqual(fake.finish(), 0)

    def test_early_or_forged_challenge_send_keeps_actual_input_at_zero(self):
        for claimed in (False, True):
            with self.subTest(claimed=claimed), start() as fake:
                if claimed:
                    fake.claim(fake.offer)
                self.assert_refused_before_input(
                    fake, lambda: fake.send_fake_challenge(object()), "synthetic_challenge_send_refused"
                )

    def test_other_arm_plan_or_run_are_refused_in_both_directions(self):
        for arm, other in (("A", "B"), ("B", "A")):
            for override in ({"arm": other}, {"plan_sha256": OTHER_PLAN}, {"run": "other-run"}):
                with self.subTest(arm=arm, override=override), start(arm) as fake:
                    self.assert_refused_before_input(
                        fake, lambda: fake.claim(replace(fake.offer, **override)),
                        "synthetic_plan_mismatch"
                    )

    def test_closed_or_restarted_launch_cannot_use_old_challenge(self):
        with start() as old:
            offer = old.offer
            self.assertEqual(old.finish(), 0)
            with self.assertRaisesRegex(launcher._Refused, "^synthetic_claim_unavailable$"):
                old.claim(offer)
        with start() as new:
            self.assertTrue(new.offer.challenge != offer.challenge, "stale challenge reused")
            self.assert_refused_before_input(
                new, lambda: new.claim(offer), "synthetic_challenge_mismatch"
            )

    def test_claim_expires_before_claim_and_between_claim_and_first_input(self):
        for claimed in (False, True):
            with self.subTest(claimed=claimed), start() as fake:
                permit = fake.claim(fake.offer) if claimed else None
                expiry = fake._deadline
                if claimed:
                    refuse = lambda: fake.send_fake_challenge(permit)
                else:
                    refuse = lambda: fake.claim(fake.offer)
                with patch.object(launcher.time, "monotonic", return_value=expiry):
                    with self.assertRaisesRegex(launcher._Refused, "^synthetic_claim_expired$"):
                        refuse()
                self.assertEqual(fake.finish(), 0)

    def test_deadline_rechecked_after_identity_observation(self):
        with start() as fake:
            deadline = fake._deadline
            with patch.object(launcher.time, "monotonic", side_effect=[deadline - 1, deadline]):
                with self.assertRaisesRegex(launcher._Refused, "^synthetic_claim_expired$"):
                    fake.claim(fake.offer)
            self.assertIsNone(fake._permit)
            self.assertEqual(fake.finish(), 0)

    def test_only_one_concurrent_claim_and_blocked_claimants_supply_zero_input(self):
        with start() as fake:
            contend = Barrier(8)

            def claim(_):
                contend.wait(timeout=5)
                try:
                    return fake.claim(fake.offer)
                except launcher._Refused as error:
                    self.assertEqual(str(error), "synthetic_claim_unavailable")
                    with self.assertRaisesRegex(launcher._Refused, "^synthetic_challenge_send_refused$"):
                        fake.send_fake_challenge(object())
                    return None

            with patch.object(launcher.os, "write", side_effect=AssertionError("input written")):
                with ThreadPoolExecutor(max_workers=8) as pool:
                    permits = [value for value in pool.map(claim, range(8)) if value is not None]
                self.assertEqual(len(permits), 1)
                with self.assertRaisesRegex(launcher._Refused, "^synthetic_claim_unavailable$"):
                    fake.claim(fake.offer)
                self.assertEqual(fake.finish(), 0)

    def test_successful_claim_cannot_be_replayed_or_send_twice(self):
        with start() as fake:
            permit = fake.claim(fake.offer)
            fake.send_fake_challenge(permit)
            with self.assertRaisesRegex(launcher._Refused, "^synthetic_challenge_send_refused$"):
                fake.send_fake_challenge(permit)
            with self.assertRaisesRegex(launcher._Refused, "^synthetic_claim_unavailable$"):
                fake.claim(fake.offer)
            self.assertEqual(fake.finish(), launcher._FAKE_CHALLENGE_SIZE)

    def _assert_wrong_reply_refused(self, fake, inject):
        fd = fake._response.fileno()
        real_read = os.read
        observed = []

        def read(response, size):
            data = real_read(response, size)
            if response != fd or size != launcher._FAKE_REPLY_LIMIT + 1:
                return data
            observed.append(response)
            return inject(data)

        with (patch.object(launcher.os, "read", side_effect=read),
              self.assertRaisesRegex(launcher._Refused, "^fake_child_echo_mismatch$")):
            fake.finish()
        self.assertEqual(observed, [fd])
        self.assertTrue(fake._response.closed)
        self.assertIsNotNone(fake._process.poll())

    def test_actual_opposite_arm_echo_cannot_satisfy_own_challenge(self):
        for arm, peer in (("A", "B"), ("B", "A")):
            with self.subTest(arm=arm), start(arm) as own, start(peer) as other:
                own.send_fake_challenge(own.claim(own.offer))
                other.send_fake_challenge(other.claim(other.offer))
                other_fd = other._response.fileno()
                read = os.read
                echo = None

                def capture(response, size):
                    nonlocal echo
                    data = read(response, size)
                    if response == other_fd and size == launcher._FAKE_REPLY_LIMIT + 1:
                        echo = data
                    return data

                with patch.object(launcher.os, "read", side_effect=capture):
                    self.assertEqual(other.finish(), launcher._FAKE_CHALLENGE_SIZE)
                self.assertIsNotNone(echo)
                self._assert_wrong_reply_refused(own, lambda _: echo)

    def test_same_length_wrong_and_malformed_echoes_are_refused(self):
        invalid = {
            "same length": lambda reply: reply[:-2] + (b"0" if reply[-2:-1] != b"0" else b"1") + b"\n",
            "empty": lambda _: b"",
            "truncated": lambda reply: reply[:-1],
            "malformed": lambda reply: b"data:" + reply[5:],
            "trailing data": lambda reply: reply + b"x",
            "zero after send": lambda _: b"0\n",
        }
        for kind, inject in invalid.items():
            with self.subTest(kind=kind), start() as fake:
                fake.send_fake_challenge(fake.claim(fake.offer))
                self._assert_wrong_reply_refused(fake, inject)

    def test_response_pipe_rebinding_is_refused_after_challenge_send(self):
        with start("A") as a, start("B") as b:
            a.send_fake_challenge(a.claim(a.offer))
            a._binding = replace(a._binding, response=b._response)
            with (patch.object(launcher.os, "read", side_effect=AssertionError("response read")),
                  self.assertRaisesRegex(launcher._Refused, "^substituted_owned_endpoint$")):
                a.finish()
            self.assertFalse(b._response.closed)
            self.assertEqual(b.finish(), 0)

    def test_same_direction_endpoint_from_other_arm_is_refused(self):
        for endpoint in ("request", "response"):
            with self.subTest(endpoint=endpoint), start("A") as a, start("B") as b:
                original = a._binding
                substitute = getattr(b._binding, endpoint)
                a._binding = replace(original, **{endpoint: substitute})
                with (patch.object(launcher.os, "write", side_effect=AssertionError("input written")),
                      self.assertRaisesRegex(launcher._Refused, "^substituted_owned_endpoint$")):
                    a.claim(a.offer)
                a._binding = original
                self.assertEqual(a.finish(), 0)
                self.assertFalse(substitute.closed)
                self.assertIsNone(b._process.poll())
                self.assertEqual(b.finish(), 0)

    def test_same_direction_dup_rebinding_cannot_keep_an_owned_endpoint(self):
        for endpoint in ("request", "response"):
            with self.subTest(endpoint=endpoint), start("A") as a, start("B") as b:
                active = getattr(a._binding, endpoint).fileno()
                replacement = getattr(b._binding, endpoint).fileno()
                saved = os.dup(active)
                try:
                    os.dup2(replacement, active, inheritable=False)
                    with (patch.object(launcher.os, "write") as write,
                          self.assertRaisesRegex(launcher._Refused, "^owned_endpoint_changed$")):
                        a.claim(a.offer)
                    write.assert_not_called()
                finally:
                    os.dup2(saved, active, inheritable=False)
                    os.close(saved)
                self.assertEqual(a.finish(), 0)
                self.assertEqual(b.finish(), 0)

    def test_substitute_pipe_is_refused_even_after_claim(self):
        with start() as fake:
            permit = fake.claim(fake.offer)
            read_fd, write_fd = os.pipe()
            self.addCleanup(os.close, read_fd)
            with os.fdopen(write_fd, "wb", buffering=0) as substitute:
                fake._binding = replace(fake._binding, request=substitute)
                self.assert_refused_before_input(
                    fake, lambda: fake.send_fake_challenge(permit), "substituted_owned_endpoint"
                )
                self.assertFalse(substitute.closed)

    def test_substituted_process_fails_before_reading_or_cleaning_it(self):
        with start("A") as a, start("B") as b:
            a._binding = replace(a._binding, process=b._process)
            with patch.object(launcher, "_linux_fake_identity") as read_process:
                self.assert_refused_before_input(
                    a, lambda: a.claim(a.offer), "substituted_fake_process"
                )
            read_process.assert_not_called()
            self.assertIsNone(b._process.poll())
            self.assertEqual(b.finish(), 0)

    def test_image_profile_birth_uid_gid_mismatches_refuse_input(self):
        for field, value, reason in (
            ("image_sha256", "0" * 64, "fake_child_image_mismatch"),
            ("config_sha256", "0" * 64, "fake_child_binding_changed"),
            ("start_ticks", 0, "fake_child_binding_changed"),
            ("uids", (65534,) * 4, "fake_child_binding_changed"),
            ("gids", (65534,) * 4, "fake_child_binding_changed"),
        ):
            with self.subTest(field=field), start() as fake:
                changed = replace(fake._binding.identity, **{field: value})
                with patch.object(launcher, "_linux_fake_identity", return_value=changed):
                    self.assert_refused_before_input(fake, lambda: fake.claim(fake.offer), reason)

    def test_exit_before_claim_is_not_a_live_receipt(self):
        with start() as fake:
            # End the exact synthetic child normally and retain its observed zero-byte output.
            fake._request.close()
            self.assertEqual(fake._process.wait(timeout=2), 0)
            self.assertEqual(fake._response.read(8), b"0\n")
            with patch.object(launcher, "_parent_endpoint",
                              side_effect=[fake._request_key, fake._response_key]):
                with self.assertRaisesRegex(launcher._Refused, "^fake_child_not_live$"):
                    fake.claim(fake.offer)

    def test_failed_second_pipe_allocation_closes_only_owned_descriptors(self):
        pair = os.pipe()
        with (patch.object(launcher.os, "pipe", side_effect=[pair, OSError("synthetic failure")]),
              patch.object(launcher.subprocess, "Popen") as spawn,
              self.assertRaisesRegex(launcher._Refused, "^synthetic_launch_failed$")):
            start()
        spawn.assert_not_called()
        for fd in pair:
            with self.assertRaises(OSError):
                os.fstat(fd)


if __name__ == "__main__":
    unittest.main()
