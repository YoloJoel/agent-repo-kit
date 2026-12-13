#!/usr/bin/env python3
"""Exercise I5 launcher receipt custody with a fixed synthetic child on Linux."""

from contextlib import ExitStack
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import select
import stat
import subprocess
import sys
from threading import Lock
import time


# This adapter has no native provider and accepts no executable, arguments,
# configuration, credentials, environment or file descriptors from a caller.
_FAKE_POLICY = object()
_FAKE_CHALLENGE_SIZE = 64
_FAKE_READY = b"kit-i5-fake-ready\n"
_FAKE_NOWRITE = b"0\n"
_FAKE_ECHO_PREFIX = b"echo:"
_FAKE_REPLY_LIMIT = len(_FAKE_ECHO_PREFIX) + _FAKE_CHALLENGE_SIZE + 1
_FAKE_CHILD = (
    "# Kit I5 public synthetic challenge echo and zero-input count. No RPC.\n"
    "import os, sys\n"
    f"os.write(1, {_FAKE_READY!r})\n"
    f"data = sys.stdin.buffer.read({_FAKE_CHALLENGE_SIZE + 1})\n"
    "if not data:\n"
    f"    reply = {_FAKE_NOWRITE!r}\n"
    f"elif len(data) == {_FAKE_CHALLENGE_SIZE}:\n"
    f"    reply = {_FAKE_ECHO_PREFIX!r} + data + b'\\n'\n"
    "else:\n"
    "    reply = b'invalid\\n'\n"
    "os.write(1, reply)\n"
)
_FAKE_ARGV = ("/proc/self/exe", "-I", "-S", "-B", "-c", _FAKE_CHILD)
_FAKE_CONFIG_SHA256 = hashlib.sha256(json.dumps((_FAKE_ARGV, {})).encode("ascii")).hexdigest()
_SHA256 = re.compile(r"[0-9a-f]{64}")
_RUN_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_CLAIM_WINDOW = 5.0
_WAIT_SECONDS = 1.0


class _Refused(Exception):
    """A fixed category for the synthetic receipt."""


def _require(condition, reason):
    if not condition:
        raise _Refused(reason)


@dataclass(frozen=True, slots=True)
class _Offer:
    run: str
    arm: str
    plan_sha256: str
    challenge: str


@dataclass(frozen=True, slots=True)
class _Identity:
    pid: int
    start_ticks: int
    uids: tuple[int, ...]
    gids: tuple[int, ...]
    image_sha256: str
    config_sha256: str


@dataclass(frozen=True, slots=True)
class _Binding:
    offer: _Offer
    process: subprocess.Popen
    request: object
    response: object
    identity: _Identity


def _image_sha256(path):
    with path.open("rb") as image:
        return hashlib.file_digest(image, "sha256").hexdigest()


def _pipe_key(metadata):
    _require(stat.S_ISFIFO(metadata.st_mode), "owned_endpoint_not_pipe")
    return metadata.st_dev, metadata.st_ino


def _parent_endpoint(stream, mode):
    import fcntl

    fd = stream.fileno()
    _require((fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_ACCMODE) == mode,
             "owned_endpoint_direction_mismatch")
    return _pipe_key(os.fstat(fd))


def _linux_fake_identity(process, request_key, response_key):
    """Observe only the retained direct fake child, using Linux procfs."""
    _require(process.poll() is None, "fake_child_not_live")
    proc = Path(f"/proc/{process.pid}")
    try:
        def birth():
            fields = (proc / "stat").read_text().rpartition(") ")[2].split()
            _require(fields[0] not in ("Z", "X") and int(fields[1]) == os.getpid(),
                     "fake_child_not_live")
            return int(fields[19])

        start_ticks = birth()
        with (proc / "status").open() as status:
            ids = {
                line.split(":", 1)[0]: tuple(map(int, line.split()[1:]))
                for line in status if line.startswith(("Uid:", "Gid:"))
            }
        _require(ids["Uid"] == (os.getuid(),) * 4 and ids["Gid"] == (os.getgid(),) * 4,
                 "fake_child_identity_mismatch")
        fixed_argv = b"\0".join(arg.encode("ascii") for arg in _FAKE_ARGV) + b"\0"
        with (proc / "cmdline").open("rb") as argv:
            _require(argv.read(len(fixed_argv) + 1) == fixed_argv, "fake_child_config_mismatch")
        image_digest = _image_sha256(proc / "exe")
        # These are per-endpoint Linux consistency checks. The two pipes are
        # independent by construction, not by comparing their inode numbers.
        _require(_pipe_key((proc / "fd/0").stat()) == request_key and
                 _pipe_key((proc / "fd/1").stat()) == response_key, "fake_child_endpoint_mismatch")
        _require(birth() == start_ticks and process.poll() is None, "fake_child_not_live")
    except (OSError, ValueError, IndexError, KeyError):
        raise _Refused("fake_child_observation_unavailable") from None

    return _Identity(process.pid, start_ticks, ids["Uid"], ids["Gid"], image_digest,
                     _FAKE_CONFIG_SHA256)


def _wait_fake_ready(response):
    # Synchronize with the fixed program's startup before sampling procfs.
    # This marker does not vouch for the process, pipe, image or config.
    fd = response.fileno()
    os.set_blocking(fd, False)
    readable, _, _ = select.select([fd], [], [], _WAIT_SECONDS)
    _require(bool(readable), "fake_child_ready_timeout")
    _require(os.read(fd, len(_FAKE_READY) + 1) == _FAKE_READY, "fake_child_ready_mismatch")


def _stop_fake(process):
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=_WAIT_SECONDS)
    except subprocess.TimeoutExpired:
        process.kill()
        try:
            process.wait(timeout=_WAIT_SECONDS)
        except subprocess.TimeoutExpired:
            raise _Refused("fake_child_cleanup_timeout") from None


class _FakeLaunch:
    """One private launcher-owned process and a single-use in-process claim."""

    def __init__(self, offer, process, request, response, expected_image):
        self._lock = Lock()
        self._process = process
        self._request = request
        self._response = response
        self._request_key = _parent_endpoint(request, os.O_WRONLY)
        self._response_key = _parent_endpoint(response, os.O_RDONLY)
        self._expected_image = expected_image
        identity = self._observe()
        self._binding = _Binding(offer, process, request, response, identity)
        self.offer = offer
        self._challenge = offer.challenge.encode("ascii")
        self._deadline = time.monotonic() + _CLAIM_WINDOW
        self._permit = None
        self._sent = False
        self._challenge_written = False
        self._closed = False

    def _observe(self):
        try:
            observed_request = _parent_endpoint(self._request, os.O_WRONLY)
            observed_response = _parent_endpoint(self._response, os.O_RDONLY)
        except (OSError, ValueError):
            raise _Refused("owned_endpoint_unavailable") from None
        _require((observed_request, observed_response) ==
                 (self._request_key, self._response_key), "owned_endpoint_changed")
        identity = _linux_fake_identity(self._process, self._request_key, self._response_key)
        _require(identity.image_sha256 == self._expected_image, "fake_child_image_mismatch")
        return identity

    def _verify_binding(self):
        binding = self._binding
        _require(binding.process is self._process, "substituted_fake_process")
        _require(binding.request is self._request and binding.response is self._response,
                 "substituted_owned_endpoint")
        _require(binding.identity == self._observe(), "fake_child_binding_changed")

    def claim(self, offer):
        with self._lock:
            _require(not self._closed and self._permit is None and not self._sent,
                     "synthetic_claim_unavailable")
            _require(time.monotonic() < self._deadline, "synthetic_claim_expired")
            expected = self._binding.offer
            _require(type(offer) is _Offer and (offer.run, offer.arm, offer.plan_sha256) ==
                     (expected.run, expected.arm, expected.plan_sha256), "synthetic_plan_mismatch")
            _require(type(offer.challenge) is str and _SHA256.fullmatch(offer.challenge)
                     and secrets.compare_digest(offer.challenge, expected.challenge),
                     "synthetic_challenge_mismatch")
            self._verify_binding()
            _require(time.monotonic() < self._deadline, "synthetic_claim_expired")
            self._permit = object()
            return self._permit

    def send_fake_challenge(self, permit):
        """Write only the bound fixed-length challenge, never an RPC."""
        with self._lock:
            _require(not self._closed and not self._sent and self._permit is not None and
                     permit is self._permit, "synthetic_challenge_send_refused")
            _require(time.monotonic() < self._deadline, "synthetic_claim_expired")
            self._verify_binding()
            _require(time.monotonic() < self._deadline, "synthetic_claim_expired")
            self._sent = True
            try:
                fd = self._request.fileno()
                os.set_blocking(fd, False)
                written = os.write(fd, self._challenge)
            except OSError:
                raise _Refused("synthetic_challenge_write_failed") from None
            _require(written == _FAKE_CHALLENGE_SIZE, "synthetic_challenge_write_failed")
            self._challenge_written = True

    def finish(self):
        """Verify the bounded echo or actual zero-byte report without exposing either."""
        with self._lock:
            _require(not self._closed, "synthetic_launch_closed")
            self._closed = True
            try:
                self._request.close()
                _require(self._process.wait(timeout=_WAIT_SECONDS) == 0, "fake_child_failed")
                _require(self._binding.response is self._response, "substituted_owned_endpoint")
                _require(_parent_endpoint(self._response, os.O_RDONLY) == self._response_key,
                         "owned_endpoint_changed")
                _require(not self._sent or self._challenge_written, "synthetic_challenge_write_failed")
                expected = (_FAKE_ECHO_PREFIX + self._challenge + b"\n"
                            if self._sent else _FAKE_NOWRITE)
                fd = self._response.fileno()
                reply = os.read(fd, _FAKE_REPLY_LIMIT + 1)
                _require(secrets.compare_digest(reply, expected) and os.read(fd, 1) == b"",
                         "fake_child_echo_mismatch" if self._sent else "fake_child_not_zero")
                return _FAKE_CHALLENGE_SIZE if self._sent else 0
            except (OSError, subprocess.TimeoutExpired):
                raise _Refused("fake_child_reply_unavailable") from None
            finally:
                self._cleanup()

    def _cleanup(self):
        with ExitStack() as stack:
            stack.callback(self._response.close)
            stack.callback(self._request.close)
            _stop_fake(self._process)

    def close(self):
        with self._lock:
            if not self._closed:
                self._closed = True
                self._cleanup()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def _make_pipe(cleanup):
    read_fd, write_fd = os.pipe()
    try:
        reader = os.fdopen(read_fd, "rb", buffering=0)
    except BaseException:
        os.close(read_fd)
        os.close(write_fd)
        raise
    cleanup.callback(reader.close)
    try:
        writer = os.fdopen(write_fd, "wb", buffering=0)
    except BaseException:
        os.close(write_fd)
        raise
    cleanup.callback(writer.close)
    return reader, writer


def _start_fake(run, arm, plan_sha256, *, policy=None):
    """Private test adapter. The sentinel authorizes only this fixed echo child."""
    _require(policy is _FAKE_POLICY, "synthetic_policy_not_bound")
    _require(sys.platform == "linux", "synthetic_linux_observer_required")
    _require(type(run) is str and _RUN_ID.fullmatch(run) and type(arm) is str and arm in ("A", "B")
             and type(plan_sha256) is str and _SHA256.fullmatch(plan_sha256),
             "invalid_synthetic_scope")
    # The arm prefix makes A and B distinct even if their random suffixes coincide.
    challenge = arm.lower() + secrets.token_hex(_FAKE_CHALLENGE_SIZE // 2)[1:]
    offer = _Offer(run, arm, plan_sha256, challenge)
    try:
        expected_image = _image_sha256(Path(_FAKE_ARGV[0]))
        with ExitStack() as cleanup:
            request_read, request_write = _make_pipe(cleanup)
            response_read, response_write = _make_pipe(cleanup)
            process = subprocess.Popen(_FAKE_ARGV, stdin=request_read, stdout=response_write,
                                       stderr=subprocess.DEVNULL, close_fds=True, env={})
            cleanup.callback(_stop_fake, process)
            request_read.close()
            response_write.close()
            _wait_fake_ready(response_read)
            launch = _FakeLaunch(offer, process, request_write, response_read, expected_image)
            cleanup.pop_all()  # The launch now owns the process and retained endpoints.
            return launch
    except OSError:
        raise _Refused("synthetic_launch_failed") from None


def main():
    print(json.dumps({
        "category": "independent_launcher_provider_required",
        "status": "PENDING", "formal_i5": "NOT_RUN", "host_provenance_verified": False,
    }))
    return 2


if __name__ == "__main__":
    sys.exit(main())
