"""Dependency-free runtime. Also vendored as hack/ai/ark.py in consumer repos.

The runtime records observations and runs checks. It never claims to understand
source semantics or turn inventory into an approved specification by itself.
"""

from __future__ import annotations

import argparse
import ast
import base64
from bisect import bisect_left, bisect_right
from collections import Counter
from urllib.parse import quote
import posixpath
import contextlib
from contextvars import ContextVar
import fnmatch
from functools import lru_cache
import hashlib
import html
from importlib.machinery import BYTECODE_SUFFIXES, EXTENSION_SUFFIXES, FrozenImporter
import io
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import shlex
import signal
import statistics
import subprocess
import sys
import tempfile
import time
import tokenize
from datetime import date, datetime, timezone
import uuid
import xml.etree.ElementTree as ET
from urllib.parse import unquote

VERSION = "0.4.0-rc.18"
ASSETS = Path(__file__).parent / "assets"
POLICY = ".ai/policy.json"
MANIFEST = ".ai/manifest.json"
START = "<!-- agent-repo-kit:start -->"
END = "<!-- agent-repo-kit:end -->"
FILL = "<!-- ARK:FILL -->"
REQ = re.compile(r"\bREQ-[A-Z0-9]+(?:-[A-Z0-9]+)*\b")
DECLARED_ID = re.compile(r"\b[A-Z][A-Z0-9_]*(?:-[A-Z0-9_]+)*-\d+[A-Z0-9_]*\b")
VERIFY_START = "<!-- agent-repo-kit:verification:start -->"
VERIFY_END = "<!-- agent-repo-kit:verification:end -->"
VERIFICATION_PHASES = ("structure", "specification", "ready", "delivery")
RUN_ID = re.compile(r"[0-9]{8}T[0-9]{6}-[a-f0-9]{8}")
ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
SKILLS = ("initialize-repo", "baseline-repo", "optimize-performance")
AGENT_DIRS = {"codex": ".agents/skills", "claude": ".claude/skills", "opencode": ".opencode/skills"}
IGNORED_DIRS = {".git", ".hg", ".svn", "node_modules", ".venv", "venv", "__pycache__", ".pytest_cache", "target", "build", "dist"}
SOURCE_SUFFIXES = {".py", ".java", ".kt", ".go", ".rs", ".c", ".h", ".cpp", ".hpp", ".js", ".ts", ".tsx", ".jsx", ".cs", ".rb", ".php", ".sh", ".sql", ".yaml", ".yml", ".toml", ".xml", ".json"}
TEST_SOURCE_SUFFIXES = (SOURCE_SUFFIXES - {".yaml", ".yml", ".toml", ".xml", ".json"}) | {
    ".mjs", ".cjs", ".mts", ".cts", ".kts", ".cc", ".cxx", ".hh", ".hxx",
    ".swift", ".m", ".mm", ".scala", ".groovy", ".dart", ".lua", ".r", ".jl",
    ".pl", ".pm", ".ex", ".exs", ".erl", ".hs", ".lhs", ".ml", ".fs", ".fsx",
    ".f", ".f90", ".f95", ".bash", ".zsh", ".ps1", ".psm1", ".bat", ".cmd",
    ".feature", ".robot", ".phpt",
}
SPEC_CODE_SUFFIXES = SOURCE_SUFFIXES | TEST_SOURCE_SUFFIXES | {
    ".proto", ".gradle", ".cmake", ".vue", ".svelte", ".tcl", ".zig", ".ini", ".conf",
}
SPEC_CODE_LOCATION = re.compile(
    # Explicit source-host/editor anchors are unambiguous even for extensionless scripts.
    r"(?<![\w.-])(?:[\w.-]+\.[\w+-]+|[\w.-]+(?:/[\w.-]+)+|Makefile|Dockerfile|Jenkinsfile)`?"
    r"(?::L|#L|#lines?-)[0-9]+\b"
    # Bare numbers also occur in ports and prose; require a recognizable code/build filename.
    r"|(?<!://)(?<![\w.-])(?:[\w.-]+(?:" + "|".join(sorted(map(re.escape, SPEC_CODE_SUFFIXES))) +
    r")|Makefile|Dockerfile|Jenkinsfile|CMakeLists\.txt)`?"
    r"(?::\d+\b|[ \t]+L\d+\b|[ ,:(]+lines?\s+\d+\b"
    r"|[ ，,:：（(]*(?:的)?第\s*\d+(?:\s*[-–至到]\s*\d+)?\s*行)",
    re.IGNORECASE,
)
LOCAL_IGNORE = "# Agent Repo Kit local evidence, locks, and session pointers\n.ai/runtime/\n"


class KitError(Exception):
    """An actionable input or repository error, rather than a Python traceback."""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def dump(value):
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def physical_source_lines(text, keepends=False):
    """Split only CR/LF and preserve original line endings when requested."""
    rows = re.findall(r"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+$", text)
    if keepends:
        return rows
    return [row.removesuffix("\n").removesuffix("\r") for row in rows]


def repository_path(relative):
    if not isinstance(relative, str) or not relative or "\\" in relative:
        raise KitError(f"Expected a repository-relative POSIX path: {relative!r}")
    part = PurePosixPath(relative)
    if part.is_absolute() or ".." in part.parts or ":" in relative or part == PurePosixPath("."):
        raise KitError(f"Unsafe repository path: {relative}")
    return part


def safe(root, relative):
    """Reject traversal and symlinked components, including not-yet-existing leaves."""
    part = repository_path(relative)
    if isinstance(root, LegacyFingerprintTree):
        root.check_path(part)
        root = root.directory
    result = root
    for name in part.parts:
        result = result / name
        if result.is_symlink():
            raise KitError(f"Refusing a symlink in managed/evidence path: {relative}")
    if not result.resolve().is_relative_to(root.resolve()):
        raise KitError(f"Path escapes repository: {relative}")
    return result


def fingerprint_file(root, relative):
    path = safe(root, relative)
    if isinstance(root, LegacyFingerprintTree):
        root.materialize(path)
    return path


def read_json(path, default=None):
    if not path.exists():
        if default is not None:
            return default
        raise KitError(f"Missing {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeError) as exc:
        raise KitError(f"Invalid JSON in {path}: {exc}") from exc


def atomic(path, data, *, expected=None, no_clobber=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    content = data.encode("utf-8") if isinstance(data, str) else data
    fd, temporary = tempfile.mkstemp(prefix=".ark-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
        if expected is not None:
            if path.is_symlink() or not path.is_file() or path.read_bytes() != expected:
                raise KitError(f"Concurrent content change at {path.name}; retry after reviewing the host")
            os.chmod(temporary, path.stat().st_mode & 0o777)
        if no_clobber:
            # Link the complete file in one operation, even if a peer creates
            # the destination after it was resolved. Never replace its entry.
            os.link(temporary, path, follow_symlinks=False)
        else:
            os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


@contextlib.contextmanager
def lock(root, name="mutation"):
    path = safe(root, f".ai/runtime/locks/{name}.lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as exc:
        raise KitError(f"Another operation owns {path}; inspect its PID before removing a stale lock.") from exc
    try:
        with os.fdopen(fd, "w") as stream:
            stream.write(dump({"pid": os.getpid(), "started": now()}))
        yield
    finally:
        path.unlink(missing_ok=True)


class GuardedPublication:
    """Park the inode actually displaced, then fill the vacant path without clobbering."""

    def __init__(self, path, before, content):
        self.path = path
        self.before = before
        self.content = content
        path.parent.mkdir(parents=True, exist_ok=True)
        self.holding = Path(tempfile.mkdtemp(prefix=".ark-recovery-", dir=path.parent))
        self.reviewed = self.holding / "reviewed"
        self.previous = self.holding / "previous"
        self.outgoing = self.holding / "outgoing"
        self.candidate = self.holding / "candidate"
        self.staged = None
        self.keep = False

    def replace(self, expected, replacement, parked, *, generated=False):
        moved = False
        try:
            if expected is not None:
                os.replace(self.path, parked)
                moved = True
                if not self.matches(parked, expected):
                    raise KitError(f"Concurrent content change at {self.path}")
                if generated:
                    replacement.chmod(parked.stat().st_mode & 0o777)
            if replacement is not None:
                os.link(replacement, self.path, follow_symlinks=False)
        except BaseException as error:
            if moved:
                try:
                    os.link(parked, self.path, follow_symlinks=False)
                    parked.unlink()
                except OSError:
                    self.keep = True
                    raise KitError(f"Publication conflict at {self.path}; recover the displaced version from {parked}") from error
            if isinstance(error, (FileExistsError, FileNotFoundError)):
                raise KitError(f"Concurrent content change at {self.path}; review the current file") from error
            raise

    @staticmethod
    def matches(path, expected):
        if expected is None:
            return not os.path.lexists(path)
        return not path.is_symlink() and path.is_file() and path.read_bytes() == expected

    def stage(self, content):
        # The displaced inode can still be written through an editor's open descriptor.
        if self.before is not None:
            self.reviewed.write_bytes(self.before)
        if content is None:
            return None
        fd = os.open(self.candidate, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
        self.staged = content
        return self.candidate

    def publish(self):
        replacement = self.stage(self.content)
        self.replace(self.before, replacement, self.previous, generated=replacement is not None)

    def verify_displaced(self):
        if self.before is not None and not self.matches(self.previous, self.before):
            raise KitError(f"Concurrent edit to the displaced version of {self.path}; restoring it")

    def rollback(self):
        original = self.previous if self.before is not None else None
        self.replace(self.content, original, self.outgoing)

    def rollback_other(self):
        replacement = self.stage(self.before)
        self.replace(self.content, replacement, self.outgoing, generated=replacement is not None)

    def recovery_hint(self):
        versions = ((self.previous, self.before), (self.outgoing, self.content), (self.candidate, self.staged))
        parked = {path: expected for path, expected in versions
                  if os.path.lexists(path) and (path != self.candidate or self.staged is not None)}
        try:
            # A relinked edit lives at its original path. Leave it with a single name so a
            # maintainer can preserve it and restore in place without tripping the alias guard.
            if self.path.is_file() and not self.path.is_symlink():
                live = self.path.lstat()
                for path in tuple(parked):
                    if os.path.samestat(live, path.lstat()):
                        path.unlink()
                        del parked[path]
            restored = self.matches(self.path, self.before)
            saved = [path for path, expected in parked.items() if not self.matches(path, expected)]
            reviewed_available = self.before is not None and self.matches(self.reviewed, self.before)
        except OSError:
            self.keep = True
            return f"Check recovery files for {self.path} at {self.holding}. The reviewed SHA-256 is " + (
                digest(self.before) if self.before is not None else "unavailable because the reviewed path was absent")
        if restored and not saved and not self.keep:
            return None
        if self.keep:
            saved = [path for path in parked if path != self.candidate or path in saved]
        self.keep = self.keep or reviewed_available or bool(saved)
        if not restored and os.path.lexists(self.path):
            saved.insert(0, self.path)
        preserve = f" Preserve the file versions at {', '.join(map(str, saved))}." if saved else ""
        if reviewed_available:
            return (f"Reviewed copy for {self.path} is at {self.reviewed} (SHA-256 {digest(self.before)})."
                    f"{preserve} Verify and restore the reviewed copy before retrying.")
        if self.before is None:
            return f"The reviewed path {self.path} was absent.{preserve} Restore that absence before retrying."
        return f"Review the recovery files for {self.path} at {self.holding}.{preserve}"

    def close(self):
        if not self.keep:
            shutil.rmtree(self.holding)
        elif self.staged is not None and self.matches(self.candidate, self.staged):
            self.candidate.unlink()


def transact(root, writes, *, expected=None):
    """Preflight all destinations and restore only this operation on write failure."""
    paths = {relative: safe(root, relative) for relative in writes}
    guards = dict(expected or {})
    before = dict(guards)
    for relative, path in paths.items():
        if path.exists() and not path.is_file():
            raise KitError(f"Expected a file at {relative}")
        if relative not in before:
            before[relative] = path.read_bytes() if path.exists() else None
    changed = []
    publications = {}
    other_writes = {}

    def check_guards():
        for relative, content in guards.items():
            path = safe(root, relative)
            current = path.read_bytes() if path.is_file() else None
            if current != content or (current is None and path.exists()):
                raise KitError(f"Concurrent content change at {relative}; recheck the original files")

    try:
        check_guards()
        for relative, data in writes.items():
            if relative in guards:
                check_guards()
            content = data.encode("utf-8") if isinstance(data, str) else data
            if before[relative] != content:
                if relative in guards:
                    publication = publications[relative] = GuardedPublication(paths[relative], before[relative], content)
                    publication.publish()
                    guards[relative] = content
                elif content is None:
                    paths[relative].unlink(missing_ok=True)
                else:
                    atomic(paths[relative], content)
                if expected is not None and relative not in publications:
                    other_writes[relative] = content
                changed.append(relative)
        check_guards()
        for publication in publications.values():
            publication.verify_displaced()
    except BaseException as error:
        unresolved = []
        for relative in reversed(changed):
            try:
                if relative in publications:
                    safe(root, relative)
                    publications[relative].rollback()
                elif relative in other_writes:
                    recovery = publications[relative] = GuardedPublication(
                        safe(root, relative), before[relative], other_writes[relative])
                    recovery.rollback_other()
                elif before[relative] is None:
                    paths[relative].unlink(missing_ok=True)
                else:
                    atomic(paths[relative], before[relative])
            except (OSError, KitError) as recovery:
                if relative in publications:
                    publications[relative].keep = True
                unresolved.append(f"{relative} ({recovery})")
        hints = [hint for publication in publications.values() if (hint := publication.recovery_hint())]
        if unresolved or hints:
            details = "\n".join([*unresolved, *hints])
            raise KitError(f"Write failed ({error}); review these recovery paths:\n{details}") from error
        raise
    finally:
        for publication in publications.values():
            publication.close()
    return changed


def block(text, body):
    generated = f"{START}\n{body.strip()}\n{END}"
    if START not in text and END not in text:
        separator = ("\n" if text.endswith(("\n", "\r")) else "\n\n") if text else ""
        return text + separator + generated + "\n"
    if text.count(START) != 1 or text.count(END) != 1 or text.index(END) < text.index(START):
        raise KitError("Malformed or duplicate agent-repo-kit managed block; resolve it before initializing.")
    begin, finish = text.index(START), text.index(END) + len(END)
    return text[:begin] + generated + text[finish:]


LOCAL_CHECK_COMPARISON = ContextVar("local_check_comparison", default=False)


def git(root, *arguments, optional=False, env=None):
    if LOCAL_CHECK_COMPARISON.get() and (arguments[0] in {"diff", "diff-files"} or "--intent-to-add" in arguments
                                         or "--filters" in arguments):
        raw = git(root, "config", "--null", "--name-only", "--get-regexp",
                  r"^filter\..*\.(clean|smudge|process|required)$", optional=True, env=env) or b""
        drivers = {key.rsplit(".", 1)[0] for key in os.fsdecode(raw).split("\0") if key}
        arguments = tuple(item for name in sorted(drivers) for setting in ("clean=", "smudge=", "process=", "required=false")
                          for item in ("-c", f"{name}.{setting}")) + arguments
    try:
        result = subprocess.run(["git", "-C", str(root), *arguments], capture_output=True, timeout=20, check=False, env=env)
    except (OSError, subprocess.TimeoutExpired) as exc:
        if optional:
            return None
        raise KitError(f"Git is unavailable: {exc}") from exc
    if result.returncode:
        if optional:
            return None
        raise KitError(result.stderr.decode("utf-8", errors="replace").strip())
    return result.stdout


def root_at(start):
    path = Path(start).expanduser().resolve()
    if not path.is_dir():
        raise KitError(f"Not a directory: {path}")
    for candidate in (path, *path.parents):
        if (candidate / POLICY).is_file():
            return candidate
        if (candidate / ".git").exists():
            return candidate
    return path


def document_check_paths(check, root=None):
    if "also_on_paths" not in check:
        return frozenset()
    paths = check["also_on_paths"]
    if (check.get("type", "command") != "command" or performance_collector(check)
            or "delivery" not in check.get("phases", ["ready", "delivery"])):
        raise KitError("also_on_paths requires an ordinary delivery command")
    if not isinstance(paths, list) or not paths:
        raise KitError("also_on_paths must be a nonempty array of exact repository file paths")
    for path in paths:
        try:
            part = repository_path(path)
            target = safe(root, path) if root is not None else None
        except (KitError, ValueError) as exc:
            raise KitError(f"Invalid also_on_paths file: {exc}") from exc
        if (part.as_posix() != path or re.search(r"[\x00-\x1f\x7f*?\[\]{}]", path)
                or builtin_exclusion(path) or under(path, ".ai/runtime")):
            raise KitError(f"also_on_paths requires an exact non-cache repository file: {path!r}")
        if target is not None and target.exists() and not target.is_file():
            raise KitError(f"also_on_paths requires a file, not a directory: {path}")
    if len(set(paths)) != len(paths):
        raise KitError("also_on_paths must not contain duplicate paths")
    return frozenset(paths)


def require_policy_schema(p):
    if not isinstance(p, dict) or type(p.get("schema_version")) is not int or p["schema_version"] != 1:
        raise KitError("Unsupported policy schema_version; use a compatible toolkit/migration.")


def policy_at(root):
    p = read_json(safe(root, POLICY))
    require_policy_schema(p)
    if p.get("mode") not in {"new", "existing"}:
        raise KitError("policy.mode must be new or existing")
    if not isinstance(p.get("paths"), dict):
        raise KitError("policy.paths must be an object")
    if p.get("hook_mode", "advisory") not in {"advisory", "enforce"}:
        raise KitError("policy.hook_mode must be advisory or enforce")
    if p.get("skill_delivery", "repository") not in {"repository", "installed"}:
        raise KitError("policy.skill_delivery must be repository or installed")
    if not isinstance(p.get("agents", []), list) or any(a not in AGENT_DIRS for a in p.get("agents", [])):
        raise KitError("policy.agents must contain supported adapter IDs")
    for key in ("baseline", "specs", "changes", "adr", "templates", *[name for name in ("context", "standard", "questions", "decision_view", "decision_details", "evidence", "capability_index") if name in p["paths"]]):
        safe(root, p.get("paths", {}).get(key))
    for key in ("exclude", "test_paths", "checks", "source_paths"):
        if not isinstance(p.get(key), list):
            raise KitError(f"policy.{key} must be an array")
    rules = p.get("artifact_rules", {})
    if not isinstance(rules, dict):
        raise KitError("policy.artifact_rules must map project risk IDs to artifact requirements")
    for name, rule in rules.items():
        if not ID.fullmatch(name) or name == "none" or not isinstance(rule, dict):
            raise KitError(f"Invalid artifact rule: {name}")
        requires, paths = rule.get("requires"), rule.get("paths", [])
        if not isinstance(requires, list) or not requires or any(x not in ("spec", "design", "adr") for x in requires):
            raise KitError(f"Rule {name} requires spec, design or adr")
        if not isinstance(paths, list):
            raise KitError(f"Rule {name} paths must be repository paths or globs")
        for path in paths:
            if path != ".":
                safe(root, path)
        source = safe(root, rule.get("source"))
        if not source.is_file():
            raise KitError(f"Rule {name} needs a real repository policy source: {source.relative_to(root)}")
    performance_registry(root, p)
    names = set()
    for check in p["checks"]:
        if not isinstance(check, dict) or not ID.fullmatch(str(check.get("name", ""))):
            raise KitError("Every check needs a lowercase hyphenated name")
        if check["name"] in names:
            raise KitError(f"Duplicate check: {check['name']}")
        names.add(check["name"])
        if check.get("type", "command") not in {"command", "manual", "external"}:
            raise KitError(f"Unknown check type: {check['name']}")
        if check.get("type", "command") == "command":
            argv = check.get("argv")
            if not isinstance(argv, list) or not argv or any(not isinstance(a, str) or not a for a in argv):
                raise KitError(f"check {check['name']} requires nonempty argv, never a shell string")
        cwd = check.get("cwd", ".")
        if cwd != ".":
            safe(root, cwd)
        if not isinstance(check.get("timeout", 300), (int, float)) or not 0 < check.get("timeout", 300) <= 3600:
            raise KitError(f"Invalid check timeout: {check['name']}")
        if not isinstance(check.get("required", True), bool):
            raise KitError(f"check.required must be a boolean: {check['name']}")
        report = check.get("case_report")
        if report is not None and (not isinstance(report, dict) or report.get("format") not in {"junit", "ark-json"}
                                   or not isinstance(report.get("required_cases", []), list)
                                   or any(not isinstance(x, str) or not x for x in report.get("required_cases", []))):
            raise KitError("case_report needs junit/ark-json format and optional nonempty required case identities")
        phases = check.get("phases", ["ready", "delivery"])
        if not isinstance(phases, list) or not phases or any(phase not in {"ready", "delivery"} for phase in phases):
            raise KitError("check.phases must select ready and/or delivery")
        document_check_paths(check, root)
    for relative in p["test_paths"]:
        safe(root, relative)
    for relative in p.get("source_paths", ["."]):
        if relative != ".":
            safe(root, relative)
    if not isinstance(p.get("behavior_paths", []), list):
        raise KitError("policy.behavior_paths must be an array of repository paths or glob patterns")
    for relative in p.get("behavior_paths", []):
        if relative != ".":
            safe(root, relative)
    if any(not isinstance(x, str) or not x for x in p["exclude"]):
        raise KitError("policy.exclude must contain nonempty glob strings")
    if not isinstance(p.get("requirements", {}), dict):
        raise KitError("policy.requirements must be an object")
    for requirement, mapping in p.get("requirements", {}).items():
        if not isinstance(requirement, str) or not requirement.strip() or not isinstance(mapping, dict) or mapping.get("type") not in {"automated", "manual", "external"}:
            raise KitError(f"Invalid requirement verification mapping: {requirement}")
        if not isinstance(mapping.get("checks", []), list) or any(name not in names for name in mapping.get("checks", [])):
            raise KitError(f"Unknown requirement check mapping: {requirement}")
        if not isinstance(mapping.get("targets", {}),dict): raise KitError("Requirement targets must map actual Change IDs")
        for change,target in mapping.get("targets",{}).items():
            if not isinstance(change,str) or not ID.fullmatch(change) or not isinstance(target,dict) or target.get("type") not in {"automated","manual","external"} or not isinstance(target.get("checks"),list) or any(name not in names for name in target["checks"]):
                raise KitError(f"Invalid target verification mapping: {requirement}/{change}")
    associations = p.get("change_associations", {})
    if not isinstance(associations, dict):
        raise KitError("policy.change_associations must map concrete path prefixes to change IDs")
    for prefix, change in associations.items():
        safe(root, prefix)
        if not isinstance(change, str) or not ID.fullmatch(change):
            raise KitError("Change associations must name existing native-format change IDs")
    return p


def under(relative, prefix):
    return prefix == "." or relative == prefix or relative.startswith(prefix.rstrip("/") + "/")


def in_scope(path, scope, scope_exclusions=()):
    return any(under(path, prefix) for prefix in scope) and not any(under(path, prefix) for prefix in scope_exclusions)


def change_includes_path(metadata, path):
    return in_scope(path, metadata["scope"], metadata.get("scope_exclusions", ()))


def builtin_exclusion(relative):
    parts = PurePosixPath(relative).parts
    # Conventional output names are not evidence of generated content. Git's
    # ignore rules or explicit project policy exclude those directories instead.
    ignored = sorted(set(parts) & (IGNORED_DIRS - {"build", "target", "dist"}))
    if ignored:
        return "builtin-directory:" + ",".join(ignored)
    if any(part.endswith(".egg-info") for part in parts):
        return "builtin-package-metadata"
    if parts[-1] == ".env" or parts[-1].endswith((".p12", ".pfx", ".pyc")):
        return "builtin-sensitive-or-bytecode"
    return None


def excluded(relative, p):
    if builtin_exclusion(relative):
        return True
    if any(under(relative, p.get("paths", {}).get(key, "@none")) for key in ("baseline", "changes", "templates", "evidence")):
        return True
    return any(fnmatch.fnmatchcase(relative, pattern) or under(relative, pattern.rstrip("/")) for pattern in p.get("exclude", []))


