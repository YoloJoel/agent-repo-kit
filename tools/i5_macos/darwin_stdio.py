"""Observe an already managed I5 arm's native stdio binding, without using it."""

from contextlib import ExitStack
import ctypes as c
from dataclasses import dataclass
import json
import os
from pathlib import Path
import platform
import stat
import subprocess
import sys

from . import preflight


# Public libproc ABI on Darwin arm64: proc_bsdinfo and pipe_fdinfo.
class _BSDInfo(c.Structure):
    _fields_ = [
        ("flags", c.c_uint32), ("status", c.c_uint32), ("exit_status", c.c_uint32),
        ("pid", c.c_uint32), ("ppid", c.c_uint32),
        ("uid", c.c_uint32), ("gid", c.c_uint32), ("ruid", c.c_uint32),
        ("rgid", c.c_uint32), ("svuid", c.c_uint32), ("svgid", c.c_uint32),
        ("reserved", c.c_uint32), ("comm", c.c_char * 16), ("name", c.c_char * 32),
        ("files", c.c_uint32), ("pgid", c.c_uint32), ("jobc", c.c_uint32),
        ("tdev", c.c_uint32), ("tpgid", c.c_uint32), ("nice", c.c_int32),
        ("start_sec", c.c_uint64), ("start_usec", c.c_uint64),
    ]


class _FileInfo(c.Structure):
    _fields_ = [
        ("flags", c.c_uint32), ("status", c.c_uint32), ("offset", c.c_int64),
        ("type", c.c_int32), ("guardflags", c.c_uint32),
    ]


class _VInfoStat(c.Structure):
    _fields_ = [
        ("dev", c.c_uint32), ("mode", c.c_uint16), ("nlink", c.c_uint16),
        ("ino", c.c_uint64), ("uid", c.c_uint32), ("gid", c.c_uint32),
        ("times", c.c_int64 * 8), ("size", c.c_int64), ("blocks", c.c_int64),
        ("blksize", c.c_int32), ("flags", c.c_uint32), ("gen", c.c_uint32),
        ("rdev", c.c_uint32), ("spare", c.c_int64 * 2),
    ]


class _PipeFDInfo(c.Structure):
    _fields_ = [
        ("file", _FileInfo), ("info", _VInfoStat), ("handle", c.c_uint64),
        ("peer", c.c_uint64), ("status", c.c_int32), ("reserved", c.c_int32),
    ]


_PROC_PIDTBSDINFO = 3
_PROC_PIDFDPIPEINFO = 6
_PROX_FDTYPE_PIPE = 6
_PROC_FLAG_INEXIT = 4
_FREAD, _FWRITE = 1, 2


@dataclass(frozen=True, slots=True)
class _Pipe:
    access: int
    handle: int
    peer: int


class _Darwin:
    def __init__(self):
        preflight.require(sys.platform == "darwin" and platform.machine() == "arm64",
                          "mac_arm64_required")
        try:
            lib = c.CDLL("/usr/lib/libproc.dylib")
            self._pidinfo = lib.proc_pidinfo
            self._pidfdinfo = lib.proc_pidfdinfo
            self._pidpath = lib.proc_pidpath
        except (OSError, AttributeError):
            raise preflight.Refused("native_observer_unavailable") from None
        self._pidinfo.argtypes = [c.c_int, c.c_int, c.c_uint64, c.c_void_p, c.c_int]
        self._pidfdinfo.argtypes = [c.c_int, c.c_int, c.c_int, c.c_void_p, c.c_int]
        self._pidpath.argtypes = [c.c_int, c.c_void_p, c.c_uint32]
        for api in (self._pidinfo, self._pidfdinfo, self._pidpath):
            api.restype = c.c_int

    def process(self, pid, uid, gid, binary):
        info = _BSDInfo()
        size = c.sizeof(info)
        count = self._pidinfo(pid, _PROC_PIDTBSDINFO, 0, c.byref(info), size)
        preflight.require(count == size, "child_process_observation_unavailable")
        preflight.require(info.pid == pid and info.ppid == os.getpid() and
                          not info.flags & _PROC_FLAG_INEXIT and info.start_sec > 0 and
                          info.start_usec < 1_000_000, "child_process_identity_mismatch")
        preflight.require((info.uid, info.ruid, info.svuid) == (uid,) * 3 and
                          (info.gid, info.rgid, info.svgid) == (gid,) * 3, "child_arm_identity_mismatch")
        path = c.create_string_buffer(4096)
        count = self._pidpath(pid, path, len(path))
        preflight.require(0 < count < len(path), "child_executable_path_unavailable")
        preflight.require(path.value == os.fsencode(binary), "child_executable_path_mismatch")
        return info.start_sec, info.start_usec

    def pipe(self, pid, fd):
        info = _PipeFDInfo()
        size = c.sizeof(info)
        count = self._pidfdinfo(pid, fd, _PROC_PIDFDPIPEINFO, c.byref(info), size)
        preflight.require(count == size, "native_pipe_observation_unavailable")
        preflight.require(info.file.type == _PROX_FDTYPE_PIPE and stat.S_ISFIFO(info.info.mode),
                          "native_pipe_required")
        return _Pipe(info.file.flags & (_FREAD | _FWRITE), info.handle, info.peer)


def _pair(read, write):
    # Reciprocal kernel tokens, not Darwin fstat inode comparisons.
    preflight.require(read.access == _FREAD and write.access == _FWRITE, "stdio_direction_mismatch")
    preflight.require(read.handle and write.handle and read.handle != write.handle and
                      read.peer == write.handle and write.peer == read.handle, "stdio_peer_mismatch")
    return frozenset((read.handle, write.handle))


def _stdio(observer, pid, write, read):
    parent = os.getpid()
    incoming = _pair(observer.pipe(pid, 0), observer.pipe(parent, write))
    outgoing = _pair(observer.pipe(parent, read), observer.pipe(pid, 1))
    preflight.require(incoming.isdisjoint(outgoing), "stdio_channels_not_independent")
    return incoming, outgoing


@dataclass(frozen=True, slots=True)
class _Arm:
    root: Path
    arm: str
    uid: int
    gid: int
    excluded_owners: tuple
    binary_sha256: str


def prepare_arm(plan_path, approved_digest, arm):
    """Use the existing plan and local gates before any managed launch."""
    preflight.require(arm in preflight.FIXTURES, "invalid_arm")
    plan = preflight.read_plan(plan_path, approved_digest)
    preflight.check_local_inputs(plan, arm)
    identity = plan["arms"][arm]
    return _Arm(Path(plan["root"]), arm, identity["uid"], identity["gid"],
                tuple(item["uid"] for item in plan["arms"].values()),
                plan["binary_sha256"])


def observe_owned_child(arm, process):
    """Validate the caller's held child without sending, receiving or spawning."""
    preflight.require(type(arm) is _Arm and type(process) is subprocess.Popen,
                      "managed_arm_and_child_required")
    preflight.require(os.getuid() == os.geteuid() == arm.uid and os.getgid() == os.getegid() == arm.gid,
                      "experimental_identity_mismatch")
    observer = _Darwin()
    request, response = process.stdin, process.stdout
    binary = arm.root / "bin" / "codex"
    pid = process.pid
    preflight.require(request is not None and response is not None and type(pid) is int and
                      pid > 0 and pid != os.getpid(), "managed_stdio_child_required")
    try:
        write, read = request.fileno(), response.fileno()
        preflight.require(write != read, "stdio_channels_not_independent")
        birth = observer.process(pid, arm.uid, arm.gid, binary)
        preflight.require(process.pid == pid and process.poll() is None, "managed_stdio_child_required")
        channels = _stdio(observer, pid, write, read)
        digest, _ = preflight.pinned_file(binary, preflight.MAX_BINARY, binary=True,
                                          identity=arm.excluded_owners)
        preflight.require(digest == arm.binary_sha256, "binary_digest_mismatch")
        digest, raw = preflight.pinned_file(arm.root / arm.arm / "fixture.txt", preflight.FIXTURE_SIZE,
                                           identity=arm.uid)
        preflight.require(len(raw) == preflight.FIXTURE_SIZE and digest == preflight.FIXTURES[arm.arm],
                          "fixture_digest_mismatch")
        preflight.require(process.pid == pid and process.stdin is request and process.stdout is response
                          and request.fileno() == write and response.fileno() == read and
                          _stdio(observer, pid, write, read) == channels and
                          observer.process(pid, arm.uid, arm.gid, binary) == birth and
                          process.poll() is None, "managed_child_binding_changed")
    except (OSError, ValueError):
        raise preflight.Refused("managed_child_observation_unavailable") from None
    return _receipt("native_stdio_binding_observed", arm=arm.arm,
                    codex_commit=preflight.CODEX_COMMIT, binary_sha256=arm.binary_sha256,
                    fixture_sha256=preflight.FIXTURES[arm.arm])


def _receipt(category, **fields):
    return {"category": category, "status": "PENDING", "formal_i5": "NOT_RUN",
            "host_provenance_verified": False, **fields}


def main(argv=None):
    """Public self capability check: only own pipes, no child and no bytes sent."""
    argv = sys.argv[1:] if argv is None else argv
    try:
        preflight.require(not argv, "native_child_not_accepted_by_cli")
        observer = _Darwin()
        with ExitStack() as cleanup:
            first = os.pipe()
            for fd in first:
                cleanup.callback(os.close, fd)
            second = os.pipe()
            for fd in second:
                cleanup.callback(os.close, fd)
            pid = os.getpid()
            left_read, left_write = (observer.pipe(pid, fd) for fd in first)
            right_read, right_write = (observer.pipe(pid, fd) for fd in second)
            left = _pair(left_read, left_write)
            right = _pair(right_read, right_write)
            preflight.require(left.isdisjoint(right), "stdio_channels_not_independent")
            try:
                _pair(left_read, right_write)
            except preflight.Refused as error:
                preflight.require(str(error) == "stdio_peer_mismatch", "unexpected_pipe_control")
            else:
                raise preflight.Refused("unexpected_pipe_control")
        result = _receipt("native_pipe_capability_observed", peer_substitution_refused=True)
    except preflight.Refused as error:
        result = _receipt(str(error))
    except OSError:
        result = _receipt("native_pipe_capability_unavailable")
    print(json.dumps(result, sort_keys=True))
    return 0 if result["category"] == "native_pipe_capability_observed" else 2


if __name__ == "__main__":
    sys.exit(main())
