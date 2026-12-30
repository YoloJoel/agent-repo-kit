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

VERSION = "0.4.0-rc.17"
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


def inventory_files(root, p, exclusion_report=None):
    """Prefer Git's ignore-aware inventory; never traverse symlinks."""
    listed = None if isinstance(root, LegacyFingerprintTree) else git(root, "ls-files", "-co", "--exclude-standard", "-z", optional=True)
    if isinstance(root, LegacyFingerprintTree):
        candidates = root.entries
    elif listed is None:
        candidates = []
        for parent, directories, files in os.walk(root, followlinks=False):
            directories[:] = sorted(d for d in directories if not builtin_exclusion((Path(parent) / d).relative_to(root).as_posix()) and not (Path(parent) / d).is_symlink())
            candidates.extend((Path(parent) / name).relative_to(root).as_posix() for name in files)
    else:
        candidates = [x.decode("utf-8", errors="strict") for x in listed.split(b"\0") if x]
    answer = {}
    for relative in sorted(set(candidates)):
        if excluded(relative, p):
            if exclusion_report is not None:
                # Describe only policy-matched paths; never read excluded bytes.
                patterns = [pattern for pattern in p.get("exclude", [])
                            if fnmatch.fnmatchcase(relative, pattern) or under(relative, pattern.rstrip("/"))]
                if is_behavior(relative, p):
                    builtin = builtin_exclusion(relative)
                    layout = [key for key in ("baseline", "changes", "templates", "evidence")
                              if under(relative, p.get("paths", {}).get(key, "@none"))]
                    if patterns:
                        exclusion_report.append({"path": relative, "policy_patterns": patterns})
                    elif builtin or layout:
                        exclusion_report.append({"path": relative, "policy_patterns": [],
                                                 "builtin_reason": builtin or "managed-layout:" + ",".join(layout)})
            continue
        try:
            path = safe(root, relative)
        except KitError:
            continue
        if isinstance(root, LegacyFingerprintTree):
            root.materialize(path)
        if not path.is_file():
            continue
        content = path.read_bytes()
        answer[relative] = {"sha256": digest(content), "bytes": len(content)}
    return answer


def is_behavior(relative, p=None):
    """Unknown inputs require impact review; an extension allowlist cannot prove safety."""
    if any(fnmatch.fnmatchcase(relative, pattern) or under(relative, pattern.rstrip("/"))
           for pattern in (p or {}).get("behavior_paths", [])):
        return True
    path = PurePosixPath(relative)
    if path.suffix.lower() in SOURCE_SUFFIXES or path.name in {"Dockerfile", "Makefile", "Jenkinsfile", "CMakeLists.txt"}:
        return True
    if path.suffix.lower() in {".md", ".rst", ".adoc", ".asciidoc"}:
        return False
    if path.suffix.lower() == ".txt" and (path.parts[0] in {"docs", "doc"} or path.stem.upper() in {"README", "CHANGELOG", "LICENSE", "COPYING", "NOTICE", "AUTHORS"}):
        return False
    return path.name not in {"README", "LICENSE", "COPYING", "NOTICE", "AUTHORS"}


def default_policy(mode, agents):
    return {
        "$schema": "../hack/ai/assets/policy.schema.json", "schema_version": 1, "kit_version": VERSION, "mode": mode,
        "agents": sorted(set(agents)), "source_paths": ["."], "test_paths": ["tests", "src/test"],
        "paths": {"baseline": "docs/baseline", "specs": "openspec/specs", "changes": "openspec/changes", "adr": "docs/adr", "templates": "docs/templates", "context": "docs/project-context.md", "standard": "docs/engineering-standard.md"},
        "exclude": [".ai", "hack/ai", ".agents/skills", ".claude/skills", ".opencode/skills", ".codex/hooks.json", ".claude/settings.json", "skills-lock.json", "openspec/config.yaml", "docs/baseline", "docs/templates", "openspec/changes"],
        "checks": [], "requirements": {}, "command_candidates": [], "hook_mode": "advisory", "behavior_paths": [],
    }


def project_profile(root, p):
    """Observed project facts only. Build markers are not executed or treated as proof."""
    inventory = inventory_files(root, p)
    owned = set(read_json(safe(root, MANIFEST), {}).get("files", {}))
    inventory = {name: record for name, record in inventory.items() if name not in owned and name not in {".codex/hooks.json", ".claude/settings.json"}}
    suffixes = {".java": "Java", ".kt": "Kotlin", ".py": "Python", ".c": "C", ".h": "C/C++ headers", ".cpp": "C++", ".go": "Go", ".rs": "Rust", ".js": "JavaScript", ".ts": "TypeScript", ".tsx": "TypeScript"}
    languages = sorted({suffixes[Path(name).suffix] for name in inventory if Path(name).suffix in suffixes})
    markers = {"pom.xml", "build.gradle", "build.gradle.kts", "package.json", "pyproject.toml", "go.mod", "Cargo.toml", "CMakeLists.txt", "Makefile"}
    manifests = [name for name in inventory if Path(name).name in markers]
    versions, unknown = {}, []
    for name in manifests:
        path = safe(root, name)
        if path.stat().st_size > 1024 * 1024:
            unknown.append(f"Inspect oversized build manifest: {name}")
            continue
        if path.name == "pom.xml":
            try:
                node = ET.fromstring(path.read_text(encoding="utf-8"))
                def child(parent, label):
                    return next((x for x in parent if x.tag.rsplit('}', 1)[-1] == label), None) if parent is not None else None
                properties = child(node, "properties")
                for label in ("java.version", "maven.compiler.release", "maven.compiler.source"):
                    value = child(properties, label)
                    if value is not None and value.text:
                        versions[name + ":" + label] = value.text.strip()
                parent = child(node, "parent")
                artifact, version = child(parent, "artifactId"), child(parent, "version")
                if artifact is not None and version is not None and version.text:
                    versions[name + ":parent:" + (artifact.text or "unknown")] = version.text.strip()
            except (ET.ParseError, UnicodeError):
                unknown.append(f"Could not parse build facts: {name}")
    source_roots = [name for name in ("src/main", "src", "app", "lib", "source") if (root / name).is_dir()]
    test_roots = [name for name in p["test_paths"] if (root / name).is_dir()]
    # Initialization appends its local-runtime ignore rule. It is not a project
    # language/build fact; delivery fingerprints and diff checks still include it.
    behavior = {name: item["sha256"] for name, item in inventory.items() if name != ".gitignore" and is_behavior(name, p)}
    return {"schema_version": 1, "languages": languages, "build_manifests": manifests,
            "source_roots": source_roots, "test_roots": test_roots, "declared_versions": versions,
            "source_fingerprint": digest(dump(behavior).encode()),
            "unknowns": unknown + ["Runtime topology, external contracts and semantic boundaries require source-grounded analysis.", "Candidate build/test commands require actual confirmation; no business check has been assumed to pass."]}


def project_context(profile):
    lines = ["# Project context", "", "Observed facts; maintain this explanation with source evidence. Unknown dimensions remain explicit.", "",
             "## Languages", ", ".join(profile["languages"]) or "Not established; no product stack is assumed.", "", "## Build evidence"]
    lines += [f"- `{name}`" for name in profile["build_manifests"]] or ["- No supported build manifest observed."]
    lines += ["", "## Declared versions"] + [f"- `{name}`: `{value}` (declared, not executed)" for name, value in profile["declared_versions"].items()]
    lines += ["", "## Source and test roots", f"Source candidates: {', '.join(profile['source_roots']) or 'not established'}.", f"Observed tests: {', '.join(profile['test_roots']) or 'not established'}.", "", "## Unknowns"]
    lines += ["- " + item for item in profile["unknowns"]]
    lines += ["", "## Evidence", "Current observed build/source fingerprint: `" + profile["source_fingerprint"] + "`.", "Machine observations: `.ai/project.json`. Confirm runtime facts and architecture separately.", ""]
    return "\n".join(lines)


def project_entry(root, p, profile, existing=""):
    """Render a project entrance; never dump the build inventory into AGENTS."""
    data = read_json(safe(root, ".ai/project-entry.json"), {})
    if not isinstance(data, dict):
        raise KitError("Project entry facts must be an object")
    context = p["paths"].get("context", "docs/project-context.md")
    standard = p["paths"].get("standard", "docs/engineering-standard.md")
    defaults = {
        "purpose": f"`{root.name}`. Project purpose requires source review; see `{context}`.",
        "stack": ", ".join(profile["languages"]) or "Not established; inspect actual source and build configuration.",
        "boundaries": "Observed source roots: " + (", ".join(profile["source_roots"]) or "not established") + f". Confirm actual module/runtime boundaries in `{context}`.",
        "constraints": "Preserve observable contracts and accepted decisions. Project-specific constraints require source review.",
        "workflow": f"Read current specs before behavior changes; record scope, design when needed, tests and actual verification. Project branch/review/release rules must be established from existing evidence in `{standard}`.",
        "precedence": "Explicit user instructions apply first. Current specs govern behavior, accepted ADRs decisions, the engineering standard process, and this file navigation. Record conflicts; do not invent or silently change accepted promises.",
    }
    values = {key: data.get(key, value) for key, value in defaults.items()}
    if any(not isinstance(value, str) for value in values.values()):
        raise KitError("Project entry sections must be text")
    commands = []
    for check in p["checks"]:
        argv = check.get("argv")
        command = " ".join(argv) if isinstance(argv, list) else "outside evidence"
        commands.append(f"- `{check['name']}`: `{command}` ({check.get('type', 'command')}; execution results are recorded separately)")
    values["commands"] = "\n".join(commands) or "No confirmed project checks yet. Candidate commands are unverified; do not claim compilation or tests passed."
    rows = [("Current behavior", p["paths"]["specs"]), ("Changes", p["paths"]["changes"]), ("Decisions", p["paths"]["adr"]),
            ("Source-backed knowledge", p["paths"]["baseline"]), ("Engineering standard", standard), ("Project context", context), ("Checks", "hack/ai/ark.py")]
    values["assets"] = "| Asset | Location |\n| --- | --- |\n" + "\n".join(f"| {name} | `{path}` |" for name, path in rows)
    text = (ASSETS / "agents.md").read_text(encoding="utf-8")
    for key, value in values.items():
        text = text.replace("{{" + key.upper() + "}}", value)
    if data.get("language") == "zh":
        for old, new in (("AI engineering entry", "AI 工程规则入口"), ("Project and stack", "项目定位与技术栈"), ("Architecture constraints", "架构约束"),
                         ("Asset navigation", "资产导航"), ("Source boundaries", "代码与模块边界"), ("Project commands", "工程命令"), ("Development workflow", "开发流程"), ("Rule precedence", "规则优先级")):
            text = text.replace(old, new)
        text = text.replace("Use the user's language. This is the project entrance; detailed procedures belong in the engineering standard.", "使用用户的语言。本文件是项目入口；详细流程以工程规范为准。")
        text = text.replace("execution results are recorded separately", "实际执行结果另行记录")
        for old, new in (("Asset | Location", "资产 | 位置"), ("Current behavior", "当前规格"), ("Changes", "变更"), ("Decisions", "决策"), ("Source-backed knowledge", "源码基线"), ("Engineering standard", "工程规范"), ("Project context", "项目上下文"), ("Checks", "检查入口")):
            text = text.replace("| " + old, "| " + new)
    outside = existing
    generated_project_entry = False
    if START in existing and END in existing:
        managed = existing[existing.index(START):existing.index(END)]
        generated_project_entry = bool(re.search(r"(?m)^## 1\. (?:Project and stack|项目定位与技术栈)$", managed))
        outside = existing[:existing.index(START)] + existing[existing.index(END) + len(END):]
    if outside.strip() and not generated_project_entry:
        # Existing human/native entry stays authoritative. Do not append a second
        # project outline or tool manual underneath it.
        text = f"## Engineering integration\n\nUse the user's language. Preserve the project rules above.\nRead `{standard}` and `{context}`; paths/checks are mapped in `.ai/policy.json`.\nLocal check: `python hack/ai/ark.py check`. Initialization is not onboarding completion.\n"
        if data.get("language") == "zh":
            text = f"## 工程工具接入\n\n保留以上项目规则。详细流程见 `{standard}`，项目上下文见 `{context}`。\n路径与确认后的命令见 `.ai/policy.json`；本地检查：`python hack/ai/ark.py check`。初始化不等于接入完成。\n"
    routing_note = ("通过 OpenSpec、Superpowers 或普通对话开发时，沿用同一 Change、当前规格、ADR 与仓内检查。"
                    "见 `hack/ai/assets/engineering-standard.md` 的跨工具流程；交付前运行 `python hack/ai/ark.py check`。"
                    if data.get("language") == "zh" else
                    "OpenSpec, Superpowers and direct requests share the same Change, current specs and ADRs. "
                    "See `hack/ai/assets/engineering-standard.md` for design and plan references. Verify delivery with `python hack/ai/ark.py check`.")
    host = p["paths"].get("capability_index", context)
    index_label = "能力索引" if data.get("language") == "zh" else "Capability index"
    index_link = (capability_index_link(index_label, host, "AGENTS.md")
                  if host == context or safe(root, host).is_file()
                  else f"{index_label} · `python hack/ai/ark.py baseline capability-index`")
    return text.rstrip() + "\n\n" + routing_note + "\n\n" + index_link + "\n"


def entry_refresh(root, p):
    path = safe(root, ".ai/project-entry.json")
    data = read_json(path)
    for key in ("purpose", "stack", "boundaries", "constraints", "workflow", "precedence", "reviewer"):
        if not isinstance(data.get(key), str) or not data[key].strip() or FILL in data[key]:
            raise KitError("Project entry needs source-backed " + key)
    evidence = data.get("source_evidence", {})
    if not isinstance(evidence, dict) or not evidence:
        raise KitError("Project entry needs actual source/config evidence")
    if not isinstance(data.get("gaps", []), list):
        raise KitError("Project entry gaps must be an explicit list")
    for name, reference in evidence.items():
        source = safe(root, name)
        if not source.is_file() or not isinstance(reference, str) or not source_reference_valid(reference, name, source.read_bytes()):
            raise KitError("Invalid project-entry source evidence: " + name)
    manifest = read_json(safe(root, MANIFEST))
    existing = safe(root, "AGENTS.md").read_bytes().decode("utf-8")
    old = existing[existing.index(START):existing.index(END) + len(END)]
    if digest(old.encode()) != manifest.get("agents_block"):
        raise KitError("AGENTS.md managed block was edited; explicitly merge human changes before refresh")
    updated = block(existing, project_entry(root, p, project_profile(root, p), existing))
    manifest["agents_block"] = digest(updated[updated.index(START):updated.index(END) + len(END)].encode())
    rule_sources = {rule["source"] for rule in p.get("artifact_rules", {}).values()}
    record = {"reviewer": data["reviewer"], "inputs": {name: digest(updated.encode()) if name == "AGENTS.md" else digest(safe(root, name).read_bytes()) for name in [".ai/project-entry.json", POLICY, *evidence, *rule_sources]},
              "rule_sources": {name: digest(safe(root, name).read_bytes()) for name in rule_sources},
              "agents_sha256": digest(updated.encode()), "gaps": data.get("gaps", []), "recorded_at": now(), "level": "agent-declared-project-entry"}
    transact(root, {"AGENTS.md": updated, MANIFEST: dump(manifest), ".ai/project-entry-review.json": dump(record)})
    return entry_status(root, p)


def entry_status(root, p):
    record = read_json(safe(root, ".ai/project-entry-review.json"), {})
    findings = []
    if not record:
        findings.append({"status": "PENDING", "code": "project-entry-unreviewed", "message": "Project entrance is setup only; curate real project purpose/boundaries/constraints/commands/workflow and run entry refresh."})
    else:
        changed = [name for name, sha in record["inputs"].items() if not safe(root, name).is_file() or digest(safe(root, name).read_bytes()) != sha]
        if digest(safe(root, "AGENTS.md").read_bytes()) != record["agents_sha256"]:
            changed.append("AGENTS.md")
        if changed:
            findings.append({"status": "PENDING", "code": "project-entry-stale", "changed": changed, "message": "Recheck project entrance against current inputs and confirmed checks."})
        if record.get("gaps"):
            findings.append({"status": "PENDING", "code": "project-entry-gaps", "message": "Project-specific facts remain unresolved.", "gaps": record["gaps"]})
    return {"status": overall(findings, []), "findings": findings, "meaning": "Declared project-specific entry review and currency, not semantic certification."}


def fingerprint(root, p, change=None, *, legacy_context=None):
    files = inventory_files(root, p)
    directory, metadata = (legacy_context or change_at(root, p, change)) if change else (None, None)
    plan = behavior_plan(root, p, change, directory=directory, legacy=legacy_context is not None) if change else None
    # Configuration/contract inputs are always bound, even if excluded from inventory.
    required = [POLICY, MANIFEST, "AGENTS.md", ".ai/project-entry.json", ".ai/project-entry-review.json", ".ai/capability-coverage-review.json", "openspec/config.yaml", ".ai/openspec-review.json", ".ai/rule-review.json", ".ai/external-review.json", p["paths"]["baseline"] + "/README.md"]
    files["@external"] = external_status(root, p)
    required.extend(rule["source"] for rule in p.get("artifact_rules", {}).values())
    required.extend(performance_binding_files(root, p, change, directory, plan, legacy=legacy_context is not None))
    behavior_review = read_json(fingerprint_file(root, ".ai/behavior-review.json"), {})
    required += [".ai/behavior-review.json", *behavior_review.get("inputs", {})]
    spec_root = safe(root, p["paths"]["specs"])
    if spec_root.exists():
        required += [f.relative_to(root).as_posix() for f in spec_root.rglob("*.md") if f.is_file()]
    if change:
        for name in ("design.md", "tasks.md"):
            content, source = workflow_document(root, directory, name)
            if source:
                files["@workflow/" + name] = digest(content.encode("utf-8"))
        for name in ("proposal.md", "design.md"):
            if (directory / name).is_file():
                data = (directory / name).read_bytes()
                files["@change/" + name] = {"sha256": digest(data), "bytes": len(data)}
        for path in directory.glob("specs/**/*.md"):
            data = safe(root, path.relative_to(root).as_posix()).read_bytes()
            files["@change/" + path.relative_to(directory).as_posix()] = {"sha256": digest(data), "bytes": len(data)}
        files["@behavior-plan"] = plan
        files["@behavior-fixtures"] = behavior_fixtures(root, plan)
        files["@change"] = {k: metadata.get(k) for k in ("id", "kind", "scope", "requirements", "removed_requirements")}
        if metadata.get("scope_exclusions") and metadata.get("origin") != "files":
            files["@change"]["scope_exclusions"] = metadata["scope_exclusions"]
    files["@knowledge"] = knowledge_status(root, p, metadata["scope"] if change else None,
                                           metadata.get("scope_exclusions", ()) if change else ())["documents"]
    for relative in required:
        path = fingerprint_file(root, relative)
        if path.is_file():
            files[relative] = {"sha256": digest(path.read_bytes()), "bytes": path.stat().st_size}
    return digest(dump(files).encode())


def hook_command(action, agent):
    """A repository-relative launcher: no installed ark or toolkit checkout required."""
    interpreter = "python" if os.name == "nt" else "python3"
    code = (
        "import pathlib,runpy,sys;agent_repo_kit_hook_v1=True;"
        "p=pathlib.Path.cwd();"
        "r=next((q for q in (p,*p.parents) if (q/'.ai/policy.json').is_file()),None);"
        "r is None and sys.exit(0);"
        "sys.argv=[str(r/'hack/ai/ark.py'),*sys.argv[1:]];"
        "runpy.run_path(sys.argv[0],run_name='__main__')"
    )
    return f'{interpreter} -X utf8 -c "{code}" hook {action} --agent {agent}'


def is_kit_hook(command, action, agent):
    if not isinstance(command, str):
        return False
    return command == f"ark hook {action} --agent {agent}" or (
        "agent_repo_kit_hook_v1=True" in command
        and command.endswith(f" hook {action} --agent {agent}")
    )


def parse_paths(values):
    result = {}
    for item in values or []:
        if "=" not in item:
            raise KitError("Path mappings use KEY=repository-relative-path")
        key, value = item.split("=", 1)
        if key in result or not value:
            raise KitError("Path mappings must have unique keys and nonempty paths")
        result[key] = value
    return result


def init_repo(root, mode="auto", agents=None, hooks=False, ci=False, upgrade=False, copy_skills=None, path_overrides=None):
    root.mkdir(parents=True, exist_ok=True)
    if agents is not None and (not agents or any(a not in AGENT_DIRS for a in agents)):
        raise KitError("Supported adapters: codex, claude, opencode")
    with lock(root):
        manifest_path = safe(root, MANIFEST)
        first_install = not manifest_path.exists() and not safe(root, POLICY).exists()
        old_manifest = read_json(manifest_path, {})
        if old_manifest and old_manifest.get("kit_version") != VERSION and not upgrade:
            raise KitError("Toolkit version differs; explicitly run init --upgrade after reviewing the migration.")
        if safe(root, POLICY).exists():
            p = policy_at(root)
            if mode != "auto" and mode != p["mode"]:
                raise KitError("Existing mode is preserved; change policy explicitly after reviewing its implications.")
            p["agents"] = sorted(set(p.get("agents", [])) | set(agents or []))
            p["kit_version"] = VERSION
        else:
            agents = agents or ["codex", "claude", "opencode"]
            probe = default_policy("new", agents)
            observed = inventory_files(root, probe)
            detected = "existing" if any(is_behavior(x, probe) for x in observed) else "new"
            p = default_policy(detected if mode == "auto" else mode, agents)
            candidates = []
            for marker, argv in (("pom.xml", ["mvn", "test"]), ("build.gradle", ["./gradlew", "test"]), ("go.mod", ["go", "test", "./..."]), ("package.json", ["npm", "test"]), ("pyproject.toml", ["python", "-m", "unittest", "discover", "-s", "tests"])):
                if (root / marker).is_file():
                    candidates.append({"marker": marker, "argv": argv, "confirmed": False})
            p["command_candidates"] = candidates
        for key, value in (path_overrides or {}).items():
            if key not in {"baseline", "specs", "changes", "adr", "templates", "context", "standard", "questions", "decision_view", "decision_details", "evidence", "capability_index"}:
                raise KitError("Unknown managed asset path key: " + key)
            safe(root, value)
            if old_manifest and key != "capability_index" and p["paths"].get(key) != value:
                raise KitError("Set path mappings before first initialization; existing asset relocation requires an explicit migration with preserved history")
            p["paths"][key] = value
        if copy_skills is None:
            copy_skills = p.get("skill_delivery", "repository") == "repository"
        p["skill_delivery"] = "repository" if copy_skills else "installed"
        writes = {POLICY: dump(p)}
        if not safe(root, ".ai/established.json").exists():
            ledger = {"files": {path: {"sha256": sha, "change": None} for path, sha in scoped_sources(root, p, p["source_paths"]).items()}}
            if not old_manifest and governance_source(root) == "local":
                ledger["governance"] = local_governance_capture(root, p)
            writes[".ai/established.json"] = dump(ledger)
        owned = dict(old_manifest.get("files", {}))
        retired, preserved_custom = [], []
        if upgrade:
            for relative, expected in list(owned.items()):
                old_skill = any(under(relative, prefix + "/deliver-change") for prefix in [*AGENT_DIRS.values(), "hack/ai/assets/skills"])
                old_asset_entry = relative.startswith("hack/ai/assets/skills/") and relative.endswith("/SKILL.md")
                if old_skill or old_asset_entry:
                    owned.pop(relative)
                    target = safe(root, relative)
                    if target.is_file():
                        if digest(target.read_bytes()) == expected:
                            writes[relative] = None
                            retired.append(relative)
                        else:
                            preserved_custom.append(relative)
        profile = project_profile(root, p)
        writes[".ai/project.json"] = dump(profile)

        def managed(relative, content):
            path = safe(root, relative)
            data = content.encode() if isinstance(content, str) else content
            if path.exists():
                previous = owned.get(relative)
                current = digest(path.read_bytes())
                if current != digest(data) and (not previous or current != previous):
                    raise KitError(f"Managed-file conflict at {relative}; preserve/merge it before retrying.")
            writes[relative] = data
            owned[relative] = digest(data)

        managed("hack/ai/ark.py", Path(__file__).read_bytes())
        for path in sorted(ASSETS.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts and path.suffix not in {".pyc", ".pyo"}:
                managed("hack/ai/assets/" + path.relative_to(ASSETS).as_posix(), path.read_bytes())
        context_path = p["paths"].get("context", "docs/project-context.md")
        standard_path = p["paths"].get("standard", "docs/engineering-standard.md")
        agent_path = safe(root, "AGENTS.md")
        existing = agent_path.read_bytes().decode("utf-8") if agent_path.exists() else ""
        routing = project_entry(root, p, profile, existing)
        previous_block = old_manifest.get("agents_block")
        if START in existing and previous_block:
            old_block = existing[existing.index(START):existing.index(END) + len(END)]
            if digest(old_block.encode()) != previous_block:
                raise KitError("AGENTS.md managed block was edited; merge its changes before reinitializing.")
        merged = block(existing, routing)
        writes["AGENTS.md"] = merged
        block_text = merged[merged.index(START):merged.index(END) + len(END)]
        ignore_path = safe(root, ".gitignore")
        ignore_text = ignore_path.read_bytes().decode("utf-8") if ignore_path.exists() else ""
        if ".ai/runtime/" not in ignore_text.splitlines():
            writes[".gitignore"] = ignore_text + ("\n" if ignore_text and not ignore_text.endswith("\n") else "") + LOCAL_IGNORE
        if copy_skills:
            for agent in p["agents"]:
                for skill in SKILLS:
                    for path in sorted((ASSETS / "skills" / skill).rglob("*")):
                        if path.is_file():
                            relative = path.relative_to(ASSETS / "skills" / skill).as_posix()
                            if relative == "WORKFLOW.md":
                                relative = "SKILL.md"
                            managed(f"{AGENT_DIRS[agent]}/{skill}/{relative}", path.read_bytes())
        if "claude" in p["agents"]:
            path = safe(root, "CLAUDE.md")
            text = path.read_bytes().decode("utf-8") if path.exists() else ""
            if "@AGENTS.md" not in text.splitlines():
                writes["CLAUDE.md"] = text + ("\n" if text and not text.endswith("\n") else "") + "\n@AGENTS.md\n"
        for path in sorted((ASSETS / "templates").rglob("*")):
            if path.is_file():
                destination = p["paths"]["templates"] + "/" + path.relative_to(ASSETS / "templates").as_posix()
                if not safe(root, destination).exists() or destination in owned:
                    managed(destination, path.read_bytes())
        config_path = safe(root, "openspec/config.yaml")
        if openspec_applicable(root, p) and (not config_path.exists() or not config_path.read_bytes().strip()):
            config = openspec_config_text(root, p, read_json(safe(root, ".ai/project-entry.json"), {"stack": ", ".join(profile["languages"])}))
            writes["openspec/config.yaml"] = config
            writes[".ai/openspec-generated.json"] = dump({"sha256": digest(config.encode())})
        defaults = {
            context_path: project_context(profile),
            standard_path: (ASSETS / "engineering-standard.md").read_text(encoding="utf-8").replace("docs/project-context.md", context_path),
            p["paths"]["baseline"] + "/README.md": "# Baseline\n\n" + ("Existing repository: inventory is pending review. Use baseline-repo; inventory alone is not an approved baseline.\n" if p["mode"] == "existing" else "New repository: no historical system is asserted. Build specifications from real requirements.\n"),
            p["paths"]["adr"] + "/README.md": "# Architecture decisions\n\nRecord consequential, long-lived choices using docs/templates/adr.md. Preserve accepted history and link superseding decisions.\n",
        }
        for relative, content in defaults.items():
            if relative == p["paths"]["adr"] + "/README.md" and any(safe(root, p["paths"]["adr"]).glob("[0-9]*.md")):
                continue
            if not safe(root, relative).exists():
                writes[relative] = content
        if hooks or old_manifest.get("hooks_requested", False):
            for agent, relative in (("codex", ".codex/hooks.json"), ("claude", ".claude/settings.json")):
                if agent not in p["agents"]:
                    continue
                config = read_json(safe(root, relative), {})
                if not isinstance(config, dict) or not isinstance(config.get("hooks", {}), dict):
                    raise KitError(f"Cannot merge hook configuration: {relative}")
                hooks_map = config.setdefault("hooks", {})
                for event, action in (("SessionStart", "session"), ("Stop", "stop")):
                    command = hook_command(action, agent)
                    entries = hooks_map.setdefault(event, [])
                    if not isinstance(entries, list):
                        raise KitError(f"{relative}: hooks.{event} must be an array")
                    found = False
                    merged_entries = []
                    for entry in entries:
                        handlers = []
                        for handler in entry.get("hooks", []):
                            if is_kit_hook(handler.get("command"), action, agent):
                                if not found:
                                    handlers.append({**handler, "command": command})
                                    found = True
                            else:
                                handlers.append(handler)
                        if handlers or not entry.get("hooks"):
                            merged_entries.append({**entry, "hooks": handlers})
                    if not found:
                        merged_entries.append({"hooks": [{"type": "command", "command": command, "timeout": 15}]})
                    hooks_map[event] = merged_entries
                writes[relative] = dump(config)
        if ci:
            managed(".github/workflows/ark-verify.yml", (ASSETS / "consumer-ci.yml").read_bytes())
        manifest = {"schema_version": 1, "kit_version": VERSION, "files": owned, "agents_block": digest(block_text.encode()), "hooks_requested": hooks or old_manifest.get("hooks_requested", False), "ci_requested": ci or old_manifest.get("ci_requested", False)}
        if context_path in writes:
            manifest["context_scaffold"] = {"path": context_path, "sha256": digest(writes[context_path].encode())}
        elif "context_scaffold" in old_manifest:
            manifest["context_scaffold"] = old_manifest["context_scaffold"]
        migrations = list(old_manifest.get("migrations", []))
        if retired or preserved_custom:
            migrations.append({"from": old_manifest.get("kit_version"), "to": VERSION, "retired": retired, "preserved_custom": preserved_custom})
        if migrations:
            manifest["migrations"] = migrations
        roles = decision_paths(p)
        installing = writes.keys() | {MANIFEST}
        conflict = {path for path in roles.values()
                    if any(under(path, asset) or under(asset, path) for asset in installing)}
        if conflict:
            raise KitError(f"Decision source or view overlaps an installation asset: {', '.join(sorted(conflict))}")
        guards = None
        if DECISION_WRITER in old_manifest:
            manifest[DECISION_WRITER] = old_manifest[DECISION_WRITER]
        elif (first_install and not {"questions", "decision_view", "decision_details"}.intersection(p["paths"])
              and not any(safe(root, path).exists() for path in roles.values())):
            eligible = decision_destinations(root, p, optional=True)
            if eligible is not None:
                guards = dict.fromkeys((*eligible.values(), POLICY, MANIFEST))
                empty = dump({"schema_version": 1, "questions": []})
                writes[eligible["source"]] = empty
                manifest[DECISION_WRITER] = decision_manifest_record(
                    "installation", eligible, {**guards, eligible["source"]: empty.encode("utf-8")})
        writes[MANIFEST] = dump(manifest)
        changed = transact(root, writes, expected=guards)
        if p["mode"] == "existing":
            baseline_inventory(root, p)
        baseline_status = "NOT_APPLICABLE" if p["mode"] == "new" else ("PENDING" if baseline_findings(root, p) else "STATIC_REVIEW_CURRENT")
        report = {"status": "PASS", "report_kind": "initialization_snapshot", "created_at": now(), "meaning": "Historical setup snapshot, not current onboarding/verification status. Scaffolding installed; no semantic baseline or runtime hook trust is asserted.", "mode": p["mode"], "changed": changed, "changed_scope": "Installation/configuration assets; excludes this generated report and baseline/runtime observations.", "baseline": baseline_status, "checks": "NOT_RUN", "hook_trust": "NOT_VERIFIED", "branch_protection": "NOT_VERIFIED", "kit_version": VERSION}
        atomic(safe(root, ".ai/init-report.json"), dump(report))
        return report


def onboard_repo(root, mode="auto", agents=None, hooks=True, ci="none", upgrade=False, copy_skills=None, path_overrides=None):
    """Shared first-use operation for installed Skills and the compatibility entry."""
    # A GitHub remote says nothing about whether this project wants hosted CI.
    enable_ci = ci == "github"
    result = init_repo(root, mode, agents, hooks, enable_ci, upgrade, copy_skills, path_overrides)
    p = policy_at(root)
    health = doctor(root, p)
    result["scaffold_status"] = result["status"]
    result["status"] = health["status"]
    result["setup"] = "No package or global command installation required; use the vendored runtime after initialization."
    result["skill_delivery"] = p["skill_delivery"]
    result["local_command"] = [sys.executable, "hack/ai/ark.py"]
    result["diagnostics"] = health
    result["agent_next_step"] = (
        "Continue initialize-repo and baseline-repo: inspect actual source/config/tests, confirm real checks, explain behavior and record coverage/gaps. Scaffolding PASS is not semantic completion."
        if result["mode"] == "existing" else
        "Continue initialize-repo; retain historical Baseline as not applicable and establish real requirements only when goals are known."
    )
    return result


def evidence_root(p):
    return p["paths"].get("evidence", p["paths"]["baseline"] + "/raw")


def baseline_inventory(root, p):
    path = p["paths"]["baseline"] + "/coverage.json"
    old = read_json(safe(root, path), {"files": {}})
    files = inventory_files(root, p)
    reviewed = {}
    for relative, details in files.items():
        if not any(under(relative, prefix) for prefix in p.get("source_paths", ["."])):
            continue
        previous = old.get("files", {}).get(relative, {})
        state = previous.get("status", "unreviewed") if previous.get("sha256") == details["sha256"] else ("stale" if previous else "unreviewed")
        reviewed[relative] = {**details, "status": state, "document": previous.get("document"), "document_sha256": previous.get("document_sha256"), "reviewer": previous.get("reviewer"), "reviewed_at": previous.get("reviewed_at"), "level": previous.get("level"), "module": relative.split("/")[0] if "/" in relative else "root"}
    source = git(root, "rev-parse", "HEAD", optional=True)
    coverage = {"schema_version": 1, "source_ref": source.decode().strip() if source else None, "source_fingerprint": digest(dump(files).encode()), "files": reviewed, "removed": sorted(set(old.get("files", {})) - set(reviewed))}
    snapshot = evidence_root(p) + "/inventory-" + coverage["source_fingerprint"][:16] + ".json"
    writes = {path: dump(coverage)}
    if not safe(root, snapshot).exists():
        writes[snapshot] = dump(coverage)
    transact(root, writes)
    return {"status": "PENDING", "files": len(reviewed), "reviewed": sum(x["status"] == "reviewed" for x in reviewed.values()), "coverage": path, "meaning": "Inventory is evidence navigation, not semantic approval."}


def source_line_count(content):
    try:
        return len(physical_source_lines(content.decode("utf-8"))) if b"\0" not in content else 0
    except UnicodeError:
        return 0


def source_reference_valid(text, relative, content, lines=None):
    text = html.unescape(text)
    if lines is None:
        lines = source_line_count(content)
    if not lines:
        return bool(re.search(r"(?<![\w./-])" + re.escape(relative + "@sha256:" + digest(content)) + r"(?![a-f0-9])", text))
    refs = re.findall(r"(?<![\w./-])" + re.escape(relative) + r":L(\d+)(?:-L?(\d+))?\b", text)
    return bool(refs) and all(1 <= int(a) <= int(b or a) <= lines for a, b in refs)


def baseline_review(root, p, document, files, reviewer):
    if not isinstance(reviewer, str) or not reviewer.strip() or not files:
        raise KitError("Module review needs a reviewer identity and actual source scope")
    path = safe(root, document)
    if not path.is_file():
        raise KitError("Write the module explanation before recording a review.")
    text = path.read_text(encoding="utf-8")
    if FILL in text or not knowledge_sections_present(p, "module", text):
        raise KitError("Module explanation must fill the module template: Purpose, Flow, State and failure, Evidence, Gaps.")
    coverage_path = safe(root, p["paths"]["baseline"] + "/coverage.json")
    coverage_before = coverage_path.read_bytes()
    coverage = read_json(coverage_path)
    for relative in files:
        source = safe(root, relative)
        if (relative not in coverage["files"] or not source.is_file() or excluded(relative, p)
                or not any(under(relative, prefix) for prefix in p.get("source_paths", ["."]))):
            raise KitError(f"File is not in the current inventory: {relative}")
        if digest(source.read_bytes()) != coverage["files"][relative]["sha256"]:
            raise KitError(f"Inventory is stale for {relative}; refresh it first.")
        if not source_reference_valid(text, relative, source.read_bytes()):
            raise KitError(f"Provide valid file:L1-LN evidence for {relative}; empty/binary inputs use file@sha256:<actual digest>")
    # Publish the knowledge receipt (and its navigation) before advancing coverage.
    # A later coverage publication failure cannot create an unbacked reviewed row.
    raw_document = path.read_bytes()
    document_sha = digest(raw_document)
    normalized_sha = digest(raw_document.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n").encode("utf-8"))
    expected_sources = {relative: coverage["files"][relative]["sha256"] for relative in files}
    knowledge = knowledge_record(root, p, "module", document, files, reviewer)
    # A retry may have retained an identical knowledge receipt after a failed
    # index publication. Refresh any outstanding navigation before coverage.
    if not knowledge.get("navigation_refreshed") and baseline_index_findings(root, p):
        baseline_index_refresh(root, p)
    receipt = read_json(safe(root, p["paths"]["baseline"] + "/knowledge.json"))["documents"].get(document, {})
    if (receipt.get("document_sha256") != document_sha or receipt.get("sources") != expected_sources
            or receipt.get("reviewer") != reviewer or receipt.get("kind") != "module"):
        raise KitError("Module review inputs changed; recheck knowledge evidence before advancing coverage")
    targets = {(relative, source_sha, document, document_sha, reviewer) for relative, source_sha in expected_sources.items()}
    if verified_module_review_receipts(root, p, targets, {document: (document_sha, normalized_sha)}) != targets:
        raise KitError("Missing or invalid immutable module review receipt; preserve historical evidence and reconcile it before advancing coverage")
    for relative in files:
        coverage["files"][relative].update(status="reviewed", document=document, document_sha256=document_sha, reviewer=reviewer, level="static", reviewed_at=now())
    atomic(coverage_path, dump(coverage), expected=coverage_before)
    return {"status": "PASS", "meaning": "Static review declaration recorded; semantic correctness still requires review and behavioral verification.", "files": files}


def knowledge_sections_present(p, kind, text):
    aliases = {
        "module": {"purpose": ["## Purpose", "## 职责", "## 模块职责"], "flow": ["## Flow", "## 流程", "## 业务流程", "## 处理流程"], "state": ["## State and failure", "## 状态与异常"], "evidence": ["## Evidence", "## 证据", "## 源码证据"], "gaps": ["## Gaps", "## 缺口", "## 未核实项"]},
        "contract": {"evidence": ["## Source version and evidence", "## 来源与证据"], "interface": ["## Inputs and outputs", "## 输入与输出"], "failure": ["## Timing and failure", "## 时序与异常"], "promotion": ["## Compatibility and promotion", "## 兼容与晋升"]},
        "cases": {"scope": ["## Scope and source", "## 范围与来源"], "cases": ["## Cases", "## 用例"]},
    }
    if kind not in aliases:
        return False
    mapped = p.get("knowledge_sections", {}).get(kind, {})
    return all(any(heading in text for heading in ([mapped[role]] if role in mapped else names)) for role, names in aliases[kind].items())


def knowledge_record(root, p, kind, document, files, reviewer):
    """Record an explained artifact with immutable source/document snapshots, not approval."""
    if not reviewer.strip() or not files:
        raise KitError("Knowledge needs a reviewer identity and actual source scope")
    headings = {
        "module": ("## Purpose", "## Flow", "## State and failure", "## Evidence", "## Gaps"),
        "contract": ("## Source version and evidence", "## Inputs and outputs", "## Timing and failure", "## Compatibility and promotion"),
        "cases": ("## Scope and source", "## Cases"),
    }
    if kind not in headings:
        raise KitError("Knowledge kind must be module, contract or cases")
    path = safe(root, document)
    text = path.read_text(encoding="utf-8")
    if FILL in text or not knowledge_sections_present(p, kind, text):
        raise KitError(f"Fill the {kind} explanation before recording it")
    sources = {}
    for relative in files:
        source = safe(root, relative)
        if not source.is_file() or excluded(relative, p):
            raise KitError(f"Knowledge source is absent or excluded: {relative}")
        if not source_reference_valid(text, relative, source.read_bytes()):
            raise KitError(f"Provide valid source evidence for {relative}; empty/binary inputs use file@sha256:<actual digest>")
        sources[relative] = digest(source.read_bytes())
    cases = []
    if kind == "cases":
        for line in text.splitlines():
            cells = [cell.strip() for cell in line.strip().strip('|').split('|')]
            if line.startswith('|') and len(cells) >= 6 and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]*", cells[0]) and any(x.isdigit() for x in cells[0]):
                if any(not cell for cell in cells[:6]):
                    raise KitError("Each behavior case needs preconditions, input, expected result, evidence and verification")
                cases.append(cells[0])
        if not cases or len(cases) != len(set(cases)):
            raise KitError("Behavior cases need actual, uniquely identified scenarios")
    base = p["paths"]["baseline"]
    index_path = safe(root, base + "/knowledge.json")
    index = read_json(index_path, {"schema_version": 1, "documents": {}})
    record = {"kind": kind, "document": document, "document_sha256": digest(path.read_bytes()), "sources": sources,
              "reviewer": reviewer, "level": "static-declared", "state": "reviewed", "cases": cases, "promoted_to": []}
    identity = digest(dump(record).encode())
    snapshot = evidence_root(p) + "/reviews/" + identity
    record.update(snapshot=snapshot, source_ref=(git(root, "rev-parse", "HEAD", optional=True) or b"").decode().strip() or None)
    previous = index["documents"].get(document)
    if previous and previous.get("snapshot") == snapshot:
        return {"status": "PASS", "meaning": "Unchanged static declaration retained", "document": document, "snapshot": snapshot, "navigation_refreshed": False}
    index["documents"][document] = record
    writes = {base + "/knowledge.json": dump(index)}
    if not safe(root, snapshot + "/record.json").exists():
        writes[snapshot + "/record.json"] = dump(record)
        writes[snapshot + "/document.md"] = text
    transact(root, writes)
    baseline_index_refresh(root, p)
    return {"status": "PASS", "meaning": "Static declaration recorded; case execution and semantic review are separate", "document": document, "snapshot": snapshot, "navigation_refreshed": True}


def knowledge_status(root, p, scope=None, scope_exclusions=()):
    index = read_json(fingerprint_file(root, p["paths"]["baseline"] + "/knowledge.json"), {"documents": {}})
    documents = []
    for name, item in index["documents"].items():
        if scope and not any(path and in_scope(path, scope, scope_exclusions)
                             for path in [name, item.get("decision"), *item["sources"]]):
            continue
        stale = []
        if item.get("state") != "obsolete":
            evidence = {name: item["document_sha256"], **item["sources"]}
            if item.get("decision"):
                evidence[item["decision"]] = item["decision_sha256"]
            for relative, expected in evidence.items():
                path = fingerprint_file(root, relative)
                if not path.is_file() or digest(path.read_bytes()) != expected:
                    stale.append(relative)
            if not stale and item["kind"] in {"contract", "cases"} and behavior_view_findings(root, p, {name}):
                stale.append(name)
        documents.append({**item, "freshness": "stale" if stale else "historical" if item.get("state") == "obsolete" else "current", "changed": stale})
    return {"status": "PENDING" if any(item["freshness"] == "stale" for item in documents) else "PASS", "documents": documents,
            "meaning": "Source/document currency and declared coverage, not certified semantic completeness or executed cases"}


def audit_report_bytes(path):
    try:
        return path.read_bytes() if path.is_file() else None
    except FileNotFoundError:
        return None


def decode_audit_report(raw, path):
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeError) as exc:
        raise KitError(f"Invalid JSON in {path}: {exc}") from exc


def audit_has_resolution(finding):
    reason = finding.get("resolution")
    return isinstance(reason, str) and bool(reason.strip())


def baseline_audit_record(root, p, report, files, artifacts, reviewer):
    """Bind a source-first audit and its rechecks to exact inputs, without certifying semantics."""
    if not reviewer.strip() or not files or not artifacts:
        raise KitError("A source audit needs an actual reviewer, source scope and reviewed artifacts")
    if set(files) & set(artifacts) or report in files or report in artifacts:
        raise KitError("Keep source, generated artifacts and audit report distinct")
    paths = sorted(set(files + artifacts + [report]))
    for relative in paths:
        if not safe(root, relative).is_file():
            raise KitError(f"Audit input missing: {relative}")
    report_path = safe(root, report)
    raw = audit_report_bytes(report_path)
    if raw is None:
        raise KitError(f"Audit input missing: {report}")
    data = decode_audit_report(raw, report_path)
    report_sha256 = digest(raw)
    if not isinstance(data, dict) or data.get("review_mode") not in {"same-agent-separate-pass", "independent-reviewer"}:
        raise KitError("Declare actual same-agent-separate-pass or independent-reviewer mode")
    passes = data.get("passes", [])
    if not isinstance(passes, list) or len(passes) < 2:
        raise KitError("Record source-first and source-recheck passes in order")
    previous_ids = set()
    for index, audit in enumerate(passes):
        expected_kind = "source-first" if index == 0 else "source-recheck"
        if not isinstance(audit, dict) or audit.get("kind") != expected_kind:
            raise KitError("Record source-first followed by source-recheck passes in order")
        sources, reviewed = audit.get("sources", []), audit.get("artifacts", [])
        if not isinstance(sources, list) or not isinstance(reviewed, list):
            raise KitError("Audit passes need explicit source and artifact coverage")
        if not all(isinstance(item, dict) and isinstance(item.get("path"), str) for item in sources + reviewed):
            raise KitError("Audit coverage entries need actual paths")
        if {item.get("path") for item in sources} != set(files) or {item.get("path") for item in reviewed} != set(artifacts):
            raise KitError("Every audit pass must account for the complete selected source and artifact scope")
        for item in sources:
            if not isinstance(item.get("checked"), str) or not item["checked"].strip() or not source_reference_valid(item.get("evidence", ""), item["path"], safe(root, item["path"]).read_bytes()):
                raise KitError("Describe actual source branches checked with valid source evidence in each pass")
        if any(not isinstance(item.get("checked"), str) or not item["checked"].strip() for item in reviewed):
            raise KitError("Describe the claims or omissions checked in every artifact")
        findings = audit.get("findings")
        if not isinstance(findings, list):
            raise KitError("Each pass needs actual findings (an empty list means none found)")
        ids = set()
        for finding in findings:
            if not isinstance(finding, dict):
                raise KitError("Audit findings must be objects")
            identity = finding.get("id")
            if not isinstance(identity, str) or not identity.strip() or identity in ids:
                raise KitError("Audit findings need unique stable IDs within each pass")
            ids.add(identity)
            if not all(isinstance(finding.get(key), str) and finding[key].strip() for key in ("issue", "evidence")):
                raise KitError("Findings need an actual issue and source evidence")
            if not any(source_reference_valid(finding["evidence"], name, safe(root, name).read_bytes()) for name in files):
                raise KitError(f"Audit pass {index + 1}, finding {identity}: Finding evidence must reference actual scoped source; got {finding['evidence']!r}. Use complete repository-relative paths from the selected source scope.")
            if finding.get("status") not in {"open", "fixed", "rejected"}:
                raise KitError("Finding status must be open, fixed or rejected")
            if index == 0 and finding["status"] != "open":
                raise KitError("Persist first-pass findings as open before fixes/dispositions")
            if index > 0 and identity not in previous_ids and finding["status"] != "open":
                raise KitError("New recheck findings stay open until a further scoped source review")
            if finding["status"] != "open" and not audit_has_resolution(finding):
                raise KitError("Fixed/rejected findings need a nonblank string resolution with recheck reasoning")
        if not previous_ids.issubset(ids):
            raise KitError("Recheck must retain every prior finding with its actual disposition")
        previous_ids = ids
    open_ids = sorted(finding["id"] for finding in passes[-1]["findings"] if finding["status"] == "open")
    record = {"report": report, "reviewer": reviewer, "files": sorted(set(files)), "artifacts": sorted(set(artifacts)),
              "review_mode": data["review_mode"], "pass_count": len(passes),
              "inputs": {name: report_sha256 if name == report else digest(safe(root, name).read_bytes())
                         for name in paths}, "open_findings": open_ids,
              "level": "agent-declared-source-audit", "recorded_at": now()}
    base = p["paths"]["baseline"]
    ledger = read_json(safe(root, base + "/audits.json"), {"schema_version": 1, "reports": {}})
    earlier_open = set(ledger["reports"].get(report, {}).get("open_findings", []))
    missing = earlier_open - previous_ids
    if missing:
        raise KitError("Retain previously recorded open findings: " + ", ".join(sorted(missing)))
    ledger["reports"][report] = record
    snapshot = evidence_root(p) + "/audits/" + digest(dump(record).encode())
    transact(root, {base + "/audits.json": dump(ledger), snapshot + "/record.json": dump(record),
                    snapshot + "/report.json": dump(data)})
    return baseline_audit_status(root, p, report)


def archived_audit_report(root, p, original, expected):
    """Locate an unchanged audit moved by native archive, without rebasing its evidence."""
    changes = safe(root, p["paths"]["changes"])
    try:
        parts = original.relative_to(changes).parts
    except ValueError:
        return None
    if len(parts) < 2 or parts[0] == "archive" or (changes / parts[0]).exists():
        return None
    archive = changes / "archive"
    matches = [path for path in archive.iterdir() if path.is_dir()
               and re.fullmatch(r"\d{4}-\d{2}-\d{2}-" + re.escape(parts[0]), path.name)] if archive.is_dir() else []
    if len(matches) != 1 or not any((matches[0] / name).is_file() for name in ("proposal.md", "ark.json")):
        return None
    moved = safe(root, matches[0].joinpath(*parts[1:]).relative_to(root).as_posix())
    raw = audit_report_bytes(moved)
    if raw is not None and digest(raw) == expected:
        return moved.relative_to(root).as_posix(), raw
    return None


def audit_report_rounds(data, report):
    passes = data.get("passes") if isinstance(data, dict) else None
    if not isinstance(passes, list) or len(passes) < 2:
        raise KitError("Recorded report lacks source-first and source-recheck passes")
    rounds, previous_open, unsupported = [], set(), set()
    for number, review_pass in enumerate(passes, 1):
        kind = "source-first" if number == 1 else "source-recheck"
        if not isinstance(review_pass, dict) or review_pass.get("kind") != kind:
            raise KitError("Recorded report has an invalid review pass")
        reported = review_pass.get("findings")
        if not isinstance(reported, list) or any(
                not isinstance(finding, dict)
                or not isinstance(finding.get("id"), str) or not finding["id"].strip()
                or finding.get("status") not in ("open", "fixed", "rejected")
                for finding in reported):
            raise KitError("Recorded report has an invalid finding ID or status")
        open_ids = {finding["id"] for finding in reported if finding["status"] == "open"}
        unsupported.update(finding["id"] for finding in reported
                           if finding["status"] != "open" and not audit_has_resolution(finding))
        rounds.append({"report": report, "round": number, "kind": kind,
                       "open": sorted(open_ids), "new_or_reopened": sorted(open_ids - previous_open),
                       "closed": sorted(previous_open - open_ids),
                       "diagnostic": "Repeated unresolved findings; inspect missing evidence/root cause and checkpoint if blocked." if open_ids and open_ids == previous_open else None})
        previous_open = open_ids
    return rounds, unsupported


def baseline_audit_status(root, p, report=None, *, current_reports=None):
    ledger = read_json(safe(root, p["paths"]["baseline"] + "/audits.json"), {"reports": {}})
    records = [item for name, item in ledger["reports"].items() if report is None or name == report]
    findings, rounds, current, historical = [], [], [], []
    for item in records:
        name = item["report"]
        path = safe(root, name)
        expected_report = item["inputs"].get(name)
        archive_match = archived_audit_report(root, p, path, expected_report)
        if archive_match and not item["open_findings"]:
            archived, _ = archive_match
            historical.append({**item, "archived_report": archived, "status": "HISTORICAL",
                               "meaning": "Closed native Change audit retained as history; it does not establish current baseline freshness."})
            if report is not None:
                findings.append({"status": "PENDING", "code": "source-audit-historical", "path": name,
                                 "archived_report": archived, "message": "This closed audit belongs to an archived Change; review current inputs for a current audit."})
            continue
        current.append(item)
        raw = audit_report_bytes(path)
        report_sha256 = digest(raw) if raw is not None else None
        unsupported, verified_data = set(), None
        # A draft can be partial. Interpret only the bytes bound by this ledger entry.
        if archive_match or (report_sha256 is not None and report_sha256 == expected_report):
            checked_path, checked_raw = archive_match if archive_match else (name, raw)
            try:
                data = decode_audit_report(checked_raw, checked_path)
                observed_rounds, unsupported = audit_report_rounds(data, name)
                rounds.extend(observed_rounds)
                verified_data = data
            except KitError as exc:
                findings.append({"status": "PENDING", "code": "source-audit-invalid", "path": checked_path,
                                 "message": f"{exc}; recheck and record fresh evidence."})
        changed = []
        for relative, expected in item["inputs"].items():
            if relative == name:
                actual = report_sha256
            else:
                input_path = safe(root, relative)
                actual = digest(input_path.read_bytes()) if input_path.is_file() else None
            if actual is None or actual != expected:
                changed.append(relative)
        if name not in item["inputs"]:
            changed.append(name)
        if current_reports is not None and verified_data is not None and not changed:
            current_reports[name] = verified_data
        if changed:
            findings.append({"status": "PENDING", "code": "source-audit-stale", "path": item["report"], "changed": changed,
                             "message": "Source, generated artifacts or audit report changed; recheck the affected scope and record fresh evidence."})
        elif unsupported:
            findings.append({"status": "PENDING", "code": "source-audit-disposition", "path": item["report"],
                             "ids": sorted(unsupported),
                             "message": "Recorded fixed/rejected findings lack nonblank string resolutions; recheck and record fresh evidence."})
        if item["open_findings"]:
            findings.append({"status": "PENDING", "code": "source-audit-open", "path": item["report"], "ids": item["open_findings"],
                             "message": "Unresolved source-audit findings remain; do not claim audit closure."})
    if not current and not findings:
        findings.append({"status": "PENDING", "code": "source-audit-missing", "message": "Run the source-first audit and post-fix source recheck; structural checks and historical Change audits do not replace a current audit."})
    return {"status": overall(findings, []), "findings": findings, "reports": current, "historical_reports": historical, "rounds": rounds,
            "meaning": "Checks declared source-first/recheck coverage, dispositions and freshness; cannot prove rereading occurred or certify semantic correctness/zero defects."}


def capability_sources(root, p, exclusion_report=None):
    return {name: item["sha256"] for name, item in inventory_files(root, p, exclusion_report).items()
            if is_behavior(name, p) and any(under(name, prefix) for prefix in p["source_paths"])
            and not any(under(name, prefix) for prefix in p["test_paths"])}


def source_scope_findings(root, p):
    """A curated source root must not silently define the whole-repository denominator."""
    review_documents = {read_json(safe(root, name), {}).get("document") for name in
                        (".ai/capability-coverage-review.json", ".ai/discovery-review.json", ".ai/behavior-review.json")}
    outside = sorted(name for name in inventory_files(root, p)
                     if name != ".gitignore" and name not in review_documents and is_behavior(name, p)
                     and not any(under(name, prefix) for prefix in p["test_paths"])
                     and not any(under(name, prefix) for prefix in p["source_paths"]))
    return ([{"status": "PENDING", "code": "capability-source-roots-narrowed", "paths": outside,
              "message": "Production/build/config inputs remain outside source_paths. Reconcile them or report limited scope; mapped files alone cannot establish whole-repository coverage."}]
            if outside else [])


def validate_source_cases(root, item, production_sources, source_cache=None):
    cases = item.get("source_cases", [])
    if not isinstance(cases, list):
        raise KitError("Capability source cases must be a list")
    if not isinstance(item.get("source_case_dispositions", {}), dict):
        raise KitError("source_case_dispositions must map case IDs to reasons")
    ids, stimuli = set(), set()
    source_cache = {} if source_cache is None else source_cache
    for case in cases:
        if not isinstance(case, dict) or not all(isinstance(case.get(k), str) and case[k].strip()
                                                for k in ("id", "stimulus", "path", "reference")) or "source_outcome" not in case:
            raise KitError("Each source case needs an ID, concrete stimulus, source anchor and typed outcome")
        if case["id"] in ids or case["stimulus"] in stimuli:
            raise KitError("Each source case within a capability needs a distinct ID and stimulus")
        if "outcome_fields" in case:
            validate_readback_question({k: case[k] for k in ("id", "stimulus", "outcome_fields")})
            check_readback_outcome_fields(case, case["source_outcome"], "source_outcome")
        ids.add(case["id"])
        stimuli.add(case["stimulus"])
        path = case["path"]
        if path not in production_sources or path not in item["sources"]:
            raise KitError(f"Invalid capability source case anchor: {case['id']}")
        if path not in source_cache:
            raw = safe(root, path).read_bytes()
            if digest(raw) != production_sources[path]:
                raise KitError(f"Source changed while validating capability cases: {path}")
            source_cache[path] = (raw, source_line_count(raw))
        raw, lines = source_cache[path]
        if not source_reference_valid(case["reference"], path, raw, lines):
            raise KitError(f"Invalid capability source case anchor: {case['id']}")


def source_case_map_findings(root, items, production_sources):
    """Legacy source receipts keep their bytes, but invalid current anchors cannot be reused."""
    findings, cache = [], {}
    for item in items:
        try:
            validate_source_cases(root, item, production_sources, cache)
        except (KitError, OSError, TypeError, ValueError, KeyError) as exc:
            findings.append({"status": "PENDING", "code": "capability-map-stale",
                             "capability": item.get("id"), "message": "Reconcile and re-record source cases: " + str(exc)})
    return findings


def coverage_record(root, p, document, reviewer):
    data = read_json(safe(root, document))
    if not reviewer.strip() or not isinstance(data, dict) or not isinstance(data.get("capabilities"), list) or not data["capabilities"]:
        raise KitError("Map actual business/supporting capabilities with a reviewer before recording coverage")
    identities, source_cache = set(), {}
    inputs = capability_sources(root, p)
    for item in data["capabilities"]:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"].strip() or item["id"] in identities:
            raise KitError("Capability map needs unique stable IDs")
        identities.add(item["id"])
        if item.get("kind") not in {"business", "supporting"} or item.get("status") not in {"specified", "pending", "excluded"}:
            raise KitError("Declare business/supporting kind and specified/pending/excluded status")
        if not isinstance(item.get("purpose"), str) or not item["purpose"].strip() or not isinstance(item.get("sources"), list) or not item["sources"]:
            raise KitError("Every capability needs actual responsibility and source files")
        for name in item["sources"]:
            if not isinstance(name, str) or not safe(root, name).is_file():
                raise KitError("Capability source is missing or unsafe")
        if item["status"] == "excluded" and not str(item.get("reason", "")).strip():
            raise KitError("Exclusions need a concrete scope/supporting/generated/vendor rationale")
        if not isinstance(item.get("requirements", []), list) or any(not isinstance(identity, str) for identity in item.get("requirements", [])):
            raise KitError("Requirements must be actual declared IDs/titles")
        validate_source_cases(root, item, inputs, source_cache)
    ledger = ".ai/capability-coverage-review.json"
    previous = read_json(safe(root, ledger), {})
    if previous:
        # Compare with the reviewed bytes, including snapshots written by older versions.
        # The live map is normally already being edited at this point.
        prior_path = evidence_root(p) + "/capabilities/" + digest(dump(previous).encode()) + "/map.json"
        prior_file = safe(root, prior_path)
        if not prior_file.is_file():
            prior_file = safe(root, previous["document"])
            if not prior_file.is_file() or digest(prior_file.read_bytes()) != previous["sha256"]:
                raise KitError("Previous capability snapshot unavailable; restore the recorded map before replacing its scope")
        by_id = {item["id"]: item for item in data["capabilities"]}
        dispositions = data.get("capability_dispositions", {})
        if not isinstance(dispositions, dict):
            raise KitError("capability_dispositions must map prior capability IDs to their review reasons")
        for prior in read_json(prior_file)["capabilities"]:
            key = prior["id"]
            current = by_id.get(key)
            if current is None or (prior["kind"] == "business" and current["kind"] == "supporting"):
                if not isinstance(dispositions.get(key), str) or not dispositions[key].strip():
                    raise KitError(f"Capability {key} was removed or reclassified; retain it as pending or record its disposition")
                continue
            cases = {case["id"]: case for case in current.get("source_cases", [])}
            reasons = current.get("source_case_dispositions", {})
            for old in prior.get("source_cases", []):
                case = cases.get(old["id"])
                if (case is None or case["stimulus"] != old["stimulus"]
                        or dump(case["source_outcome"]) != dump(old["source_outcome"])
                        or ("outcome_fields" in old and "outcome_fields" not in case)):
                    reason = reasons.get(old["id"])
                    if not isinstance(reason, str) or not reason.strip() or reason == prior.get("source_case_dispositions", {}).get(old["id"]):
                        raise KitError(f"Record why source case {key}/{old['id']} was retired or its input, outcome or declared fields changed")
    record = {"document": document, "sha256": digest(safe(root, document).read_bytes()), "sources": inputs,
              "reviewer": reviewer, "recorded_at": now(), "level": "agent-declared-capability-map",
              "map_sha256": digest(dump(data).encode()),
              "declared_sources": {name: file_identity(root, name)
                                   for name in sorted({name for item in data["capabilities"] for name in item["sources"]})}}
    snapshot = evidence_root(p) + "/capabilities/" + digest(dump(record).encode())
    transact(root, {ledger: dump(record), snapshot + "/record.json": dump(record), snapshot + "/map.json": dump(data)})
    return coverage_status(root, p)


def coverage_status(root, p, *, reviewed=None, current=None):
    record = read_json(safe(root, ".ai/capability-coverage-review.json"), {})
    excluded_inputs = []
    current_sources = capability_sources(root, p, excluded_inputs)
    findings, capabilities, mapped = source_scope_findings(root, p), [], set()
    if current is None:
        current = current_requirement_ids(root, p)
    if not record:
        findings.append({"status": "PENDING", "code": "capability-map-missing", "message": "Build a source-derived business capability map, not just a few lifecycle/cross-cutting specs."})
    else:
        path = safe(root, record["document"])
        if not path.is_file() or digest(path.read_bytes()) != record["sha256"] or record["sources"] != current_sources:
            findings.append({"status": "PENDING", "code": "capability-map-stale", "message": "Map or production-source inventory changed; reconcile scope before re-recording."})
        data = (read_json(path, {"capabilities": []}) if path.is_file() else {}) if reviewed is None else reviewed
        if not any(f["code"] == "capability-map-stale" for f in findings):
            findings += source_case_map_findings(root, data.get("capabilities", []), current_sources)
        for item in data.get("capabilities", []):
            sources = set(item["sources"]) & set(current_sources)
            mapped |= sources
            capabilities.append({"id": item["id"], "kind": item["kind"], "status": item["status"], "source_files": len(sources), "requirements": item.get("requirements", []),
                                 **({"exclusion_reason": item.get("reason"), "excluded_capability_sources": sorted(sources)} if item["status"] == "excluded" else {})})
            if item["status"] == "pending" or item["status"] == "excluded" and item["kind"] == "business":
                findings.append({"status": "PENDING", "code": "capability-incomplete", "message": f"Business scope is not fully specified: {item['id']}"})
            if item["kind"] == "business" and item["status"] == "specified" and (not item.get("requirements") or not set(item["requirements"]).issubset(current)):
                findings.append({"status": "PENDING", "code": "capability-spec-missing", "message": f"{item['id']} needs real current requirements; a baseline link or future uncreated owner is not a spec."})
    # Excluding a standalone capability does not exempt its production input from
    # source review. Account for the independently inventoried denominator.
    source_review = baseline_findings(root, p, sorted(current_sources)) if current_sources else []
    findings += source_review
    pending_current_sources = {f.get("path") for f in source_review} & set(current_sources)
    missing = sorted(set(current_sources) - mapped)
    if missing:
        findings.append({"status": "PENDING", "code": "capability-unmapped-sources", "count": len(missing), "sample": missing[:10], "message": "Production/build/config sources are outside the declared capability coverage."})
    return {"status": overall(findings, []), "production_files": len(current_sources), "mapped_files": len(mapped),
            "unmapped_files": len(missing), "source_review_pending": len(pending_current_sources),
            "reviewed_production_files": len(current_sources) - len(pending_current_sources),
            "capabilities": capabilities, "findings": findings,
            "source_denominator": {"production_paths": sorted(current_sources), "pending_review_paths": sorted(pending_current_sources),
                                   "unmapped_paths": missing, "policy_excluded_observed_inputs": [item for item in excluded_inputs if item["policy_patterns"]],
                                   "other_excluded_observed_inputs": [item for item in excluded_inputs if not item["policy_patterns"]],
                                   "test_inputs": sorted(name for name in inventory_files(root, p)
                                                         if any(under(name, prefix) for prefix in p["test_paths"])),
                                   "test_input_meaning": "Inventory only; directory membership is not assertion review or execution.",
                                   "outside_source_roots": sorted({path for f in findings if f["code"] == "capability-source-roots-narrowed" for path in f["paths"]}),
                                   "meaning": "Observed Git-visible or filesystem-walk inputs; ignored untracked files, pruned built-in directories in filesystem mode and unsafe paths are not enumerated. Conventional build/target/dist names require Git ignore or explicit policy exclusion. Policy exclusion is not semantic approval. Excluded supporting capabilities still count their production inputs."},
            "meaning": "Declared source/capability/current-requirement coverage; counts and mappings do not prove semantic completeness or assertion quality."}


def immutable_module_review_record(root, p, relative):
    """Read the immutable identity encoded in a module-review snapshot directory."""
    review_root = evidence_root(p) + "/reviews"
    if not isinstance(relative, str) or not re.fullmatch(re.escape(review_root) + r"/[0-9a-f]{64}", relative):
        return None
    try:
        receipt = read_json(fingerprint_file(root, relative + "/record.json"))
        if (not isinstance(receipt, dict) or receipt.get("kind") != "module"
                or receipt.get("state") != "reviewed" or receipt.get("snapshot") != relative
                or not isinstance(receipt.get("reviewer"), str) or not receipt["reviewer"].strip()
                or not isinstance(receipt.get("sources"), dict) or not receipt["sources"]
                or not isinstance(receipt.get("document"), str) or not isinstance(receipt.get("document_sha256"), str)):
            return None
        values = {key: value for key, value in receipt.items() if key not in {"snapshot", "source_ref"}}
        if digest(dump(values).encode()) != relative.rsplit("/", 1)[-1]:
            return None
        return receipt
    except (KitError, OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def module_snapshot_matches_document(root, receipt, document_hashes):
    # Older knowledge writers stored text with universal-newline conversion.
    # The record binds the raw original doc SHA; accept the exact raw or its
    # normalized UTF-8 document snapshot, not arbitrary replacement bytes.
    hashes = document_hashes.get(receipt["document"], ())
    if not hashes or receipt["document_sha256"] != hashes[0]:
        return False
    try:
        snapshot = fingerprint_file(root, receipt["snapshot"] + "/document.md")
        return snapshot.is_file() and digest(snapshot.read_bytes()) in hashes
    except (KitError, OSError):
        return False


def verified_module_retirements(root, p, registry, documents, document_hashes):
    """An authorized retirement preserves static evidence, never a current knowledge promise."""
    retired = {name for name in documents if isinstance(registry.get(name), dict)
               and registry[name].get("kind") == "module" and registry[name].get("state") == "obsolete"}
    accepted = set()
    if not retired:
        return accepted
    transition_root = evidence_root(p) + "/transitions"
    try:
        if isinstance(root, LegacyFingerprintTree):
            paths = (path for path in root.entries
                     if re.fullmatch(re.escape(transition_root) + r"/[0-9a-f]{64}\.json", path))
        else:
            directory = safe(root, transition_root)
            paths = (transition_root + "/" + path.name for path in directory.iterdir()
                     if re.fullmatch(r"[0-9a-f]{64}\.json", path.name) and not path.is_symlink()) if directory.is_dir() else ()
        for name in paths:
            try:
                event = read_json(fingerprint_file(root, name))
                if not isinstance(event, dict) or event.get("document") not in retired:
                    continue
                document = event["document"]
                record = registry[document]
                if (event.get("record") != record or digest(dump(event).encode()) != PurePosixPath(name).stem
                        or not isinstance(record.get("decision_reviewer"), str)
                        or not record["decision_reviewer"].strip()):
                    continue
                # A retirement transition may only change lifecycle/decision
                # metadata. It cannot bless corrupted original reviewer, source,
                # document, or snapshot fields after a prior substantive review.
                origin = immutable_module_review_record(root, p, record.get("snapshot"))
                original_fields = {key: value for key, value in record.items()
                                   if key not in {"decision", "decision_sha256", "decision_reviewer"}}
                original_fields.update(state="reviewed", promoted_to=[])
                if origin != original_fields or not module_snapshot_matches_document(root, origin, document_hashes):
                    continue
                decision = fingerprint_file(root, record["decision"])
                if (not decision.is_file() or not decision.read_bytes().strip()
                        or digest(decision.read_bytes()) != record.get("decision_sha256")
                        or decision.read_text(encoding="utf-8") != event.get("decision_text")):
                    continue
                accepted.add(document)
                retired.remove(document)
                if not retired:
                    break
            except (KitError, OSError, ValueError, KeyError, TypeError, AttributeError):
                continue
    except (KitError, OSError):
        pass
    return accepted


def verified_module_review_receipts(root, p, targets, document_hashes):
    """Match current rows to immutable module receipts; historical batches may share a document."""
    remaining = set(targets)
    if not remaining:
        return set()
    review_root = evidence_root(p) + "/reviews"
    try:
        registry = read_json(fingerprint_file(root, p["paths"]["baseline"] + "/knowledge.json"),
                             {"documents": {}})["documents"]
    except (KitError, OSError, KeyError, TypeError):
        return set()
    if not isinstance(registry, dict):
        return set()
    checked = set()
    retired = verified_module_retirements(root, p, registry, {target[2] for target in remaining}, document_hashes)

    def inspect(relative):
        if not isinstance(relative, str) or relative in checked:
            return
        checked.add(relative)
        if not re.fullmatch(re.escape(review_root) + r"/[0-9a-f]{64}", relative):
            return
        try:
            receipt = immutable_module_review_record(root, p, relative)
            if receipt is None:
                return
            document = receipt["document"]
            current = registry.get(document, {})
            if (not isinstance(current, dict) or current.get("kind") != "module"
                    or (current.get("state") not in {"reviewed", "promoted"} and document not in retired)):
                return
            sources = receipt.get("sources")
            reviewer, doc_sha = receipt.get("reviewer"), receipt.get("document_sha256")
            if not isinstance(sources, dict) or not isinstance(reviewer, str) or not isinstance(doc_sha, str):
                return
            matches = {(path, source_sha, document, doc_sha, reviewer)
                       for path, source_sha in sources.items() if isinstance(source_sha, str)} & remaining
            if not matches:
                return
            if not module_snapshot_matches_document(root, receipt, document_hashes):
                return
            remaining.difference_update(matches)
        except (KitError, OSError, ValueError, KeyError, TypeError, AttributeError):
            return

    # The common case is one current snapshot per document. Only scan historical
    # receipts once if a batch was superseded; do not walk the archive for each file.
    for document in sorted({target[2] for target in remaining}):
        item = registry.get(document)
        if isinstance(item, dict):
            inspect(item.get("snapshot"))
    if remaining:
        try:
            if isinstance(root, LegacyFingerprintTree):
                snapshots = (path.rsplit("/", 1)[0] for path in root.entries
                             if re.fullmatch(re.escape(review_root) + r"/[0-9a-f]{64}/record.json", path))
            else:
                directory = safe(root, review_root)
                snapshots = (review_root + "/" + path.name for path in directory.iterdir()
                             if path.is_dir() and not path.is_symlink()) if directory.is_dir() else ()
            for snapshot in snapshots:
                inspect(snapshot)
                if not remaining:
                    break
        except (KitError, OSError):
            pass
    return set(targets) - remaining


def baseline_findings(root, p, scope=None):
    if p["mode"] == "new" and not safe(root, p["paths"]["baseline"] + "/coverage.json").exists():
        return []
    coverage = read_json(safe(root, p["paths"]["baseline"] + "/coverage.json"), {"files": {}})
    findings, targets, document_hashes = [], set(), {}
    current = inventory_files(root, p)
    for relative in sorted(set(current) - set(coverage.get("files", {}))):
        if is_behavior(relative, p) and (not scope or any(under(relative, prefix) for prefix in scope)) and any(under(relative, prefix) for prefix in p.get("source_paths", ["."])):
            findings.append({"status": "PENDING", "code": "baseline-uninventoried", "path": relative, "message": f"No baseline inventory record for {relative}; inspect its origin and refresh scope."})
    for relative, item in coverage.get("files", {}).items():
        if scope and not any(under(relative, prefix) for prefix in scope):
            continue
        if not is_behavior(relative, p):
            continue
        detail = current.get(relative)
        if not detail:
            findings.append({"status": "PENDING", "code": "baseline-removed", "path": relative, "message": f"Historical behavior was removed at {relative}; record its compatibility decision before refreshing inventory."})
            continue
        document, reviewer = item.get("document"), item.get("reviewer")
        if isinstance(document, str) and document not in document_hashes:
            document_path = fingerprint_file(root, document)
            if document_path.is_file():
                raw = document_path.read_bytes()
                try:
                    normalized = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
                except UnicodeError:
                    normalized = raw
                document_hashes[document] = (digest(raw), digest(normalized))
            else:
                document_hashes[document] = ()
        hashes = document_hashes.get(document, ()) if isinstance(document, str) else ()
        if (item.get("status") != "reviewed" or not isinstance(reviewer, str) or not reviewer.strip()
                or item.get("sha256") != detail["sha256"] or not hashes
                or item.get("document_sha256") != hashes[0]):
            findings.append({"status": "PENDING", "code": "baseline-unverified", "path": relative, "message": f"Baseline needs source/document review: {relative}"})
        else:
            targets.add((relative, detail["sha256"], document, hashes[0], reviewer))
    verified = verified_module_review_receipts(root, p, targets, document_hashes)
    for relative, _, _, _, _ in sorted(targets - verified):
        findings.append({"status": "PENDING", "code": "baseline-unverified", "path": relative,
                         "message": f"Baseline needs a matching immutable module review receipt for {relative}; re-review without deleting historical evidence."})
    return findings
BEHAVIOR_DIMENSIONS = {"normal", "negative", "boundary", "recovery", "concurrency", "resources", "compatibility"}
BEHAVIOR_SURFACES = {"api", "messages", "configuration", "lifecycle", "computation", "upgrade", "storage", "background",
                     "operations", "observability", "build"}


def behavior_data(root, p):
    record = read_json(safe(root, ".ai/behavior-review.json"), {})
    data = read_json(safe(root, record["document"]), {}) if record and safe(root, record["document"]).is_file() else {}
    return record, behavior_expand(data)


def behavior_expand(data):
    """Resolve named, exact anchors without inferring evidence or changing old inventories."""
    catalog = data.get("evidence_catalog", {}) if isinstance(data, dict) else {}
    if not isinstance(catalog, dict) or any(not isinstance(k, str) or not k.strip() or not isinstance(v, dict) or "ref" in v
                                            for k, v in catalog.items()):
        raise KitError("evidence_catalog must map names to complete anchors; chained references are not supported")
    def anchors(items):
        if not isinstance(items, list): return items
        result = []
        for item in items:
            if isinstance(item, dict) and "ref" in item:
                if set(item) != {"ref"} or not isinstance(item["ref"], str) or item["ref"] not in catalog:
                    raise KitError("An evidence ref must name one catalog entry without local overrides")
                item = catalog[item["ref"]]
            result.append(dict(item) if isinstance(item, dict) else item)
        return result
    if not isinstance(data, dict): return data
    result = dict(data)
    if isinstance(data.get("units"), list):
        result["units"] = [{**unit, **{field: anchors(unit[field]) for field in ("evidence", "tests") if field in unit}}
                           if isinstance(unit, dict) else unit for unit in data["units"]]
    if isinstance(data.get("surfaces"), dict):
        result["surfaces"] = {name: {**surface, "evidence": anchors(surface.get("evidence"))}
                              if isinstance(surface, dict) else surface for name, surface in data["surfaces"].items()}
    return result


def behavior_compact(root, p, document, write=False):
    """Factor identical anchors only. Never merge different explanations at the same source line."""
    data = behavior_expand(read_json(safe(root, document)))
    groups = [unit[field] for unit in data.get("units", []) for field in ("evidence", "tests") if isinstance(unit.get(field), list)]
    groups += [surface["evidence"] for surface in data.get("surfaces", {}).values() if isinstance(surface.get("evidence"), list)]
    counts, values = {}, {}
    for group in groups:
        for anchor in group:
            if not behavior_anchor(root, anchor): raise KitError("Compact actual source/test anchors, not placeholder evidence")
            key = dump(anchor)
            counts[key], values[key] = counts.get(key, 0) + 1, anchor
    catalog = dict(data.get("evidence_catalog", {}))
    names = {dump(value): key for key, value in catalog.items()}
    for key in sorted(counts):
        if counts[key] > 1 and key not in names:
            name = "EV-" + digest(key.encode())[:20]
            if name in catalog and dump(catalog[name]) != key: raise KitError("Evidence name collision; preserve existing entries")
            names[key], catalog[name] = name, values[key]
    replacements = 0
    for group in groups:
        for index, anchor in enumerate(group):
            key = dump(anchor)
            if key in names:
                group[index] = {"ref": names[key]}
                replacements += 1
    if catalog: data["evidence_catalog"] = catalog
    if write: atomic(safe(root, document), dump(data))
    return {"status": "PASS", "document": document, "written": write, "references": replacements,
            "catalog_entries": len(catalog), "inventory": None if write else data,
            "meaning": "Lossless authoring transformation only; no semantic review, freshness refresh or test execution is asserted."}


def _extract_normative_preamble(spec_body):
    preamble_raw = re.split(r"(?m)^#### Scenario:", spec_body, maxsplit=1)[0]
    lines = preamble_raw.splitlines()
    if lines and lines[0].lstrip().startswith("### Requirement:"):
        lines = lines[1:]
    while lines and (not lines[0].strip() or re.match(r"^\s*(?:Verification|Baseline|Depends-On):", lines[0], re.I)):
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    preamble = "\n".join(lines).strip()
    if not preamble or preamble not in spec_body or not re.search(r"\b(?:SHALL|MUST)\b", markdown_prose(preamble), re.I):
        raise KitError("Could not extract a normative SHALL/MUST preamble; supply normative_quote explicitly or add a normative clause to the Requirement")
    return preamble


def _infer_python_owner(root, path, ref):
    if Path(path).suffix != ".py":
        return ""
    file_path = safe(root, path)
    if not file_path.is_file():
        return ""
    match = re.search(r":L(\d+)", ref)
    if not match:
        return ""
    target_line = int(match.group(1))
    try:
        tree = ast.parse(file_path.read_text(encoding="utf-8", errors="replace"))
    except SyntaxError:
        return ""
    best = ("", 10**9)

    def walk(node, prefix):
        nonlocal best
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                name = ".".join([*prefix, child.name])
                start = min([child.lineno, *(d.lineno for d in getattr(child, "decorator_list", ()))])
                end = getattr(child, "end_lineno", child.lineno) or child.lineno
                if start <= target_line <= end:
                    span = end - start
                    if span <= best[1]:
                        best = (name, span)
                    walk(child, [*prefix, child.name])

    walk(tree, [])
    return best[0]


def _is_protected_output_path(root, p, out_path):
    rel = out_path.relative_to(root).as_posix()
    protected_roots = [
        prefix
        for prefix in list(p.get("source_paths", [])) + list(p.get("test_paths", []))
        if isinstance(prefix, str) and prefix.strip("/") not in {"", "."}
    ]
    if (
        under(rel, p["paths"]["specs"])
        or rel in set(capability_sources(root, p))
        or rel in {POLICY, MANIFEST}
        or any(under(rel, prefix) for prefix in protected_roots)
    ):
        return True
    if out_path.exists() and not rel.startswith(".ai/runtime/"):
        code_suffixes = (SOURCE_SUFFIXES | TEST_SOURCE_SUFFIXES) - {".json"}
        if out_path.suffix.lower() in code_suffixes or out_path.suffix.lower() == ".md":
            return True
    return False


def baseline_behavior_compile(root, p, draft_path, output=None, write=False):
    """Compile a compact author draft into a full behavior inventory without fabricating review."""
    draft = read_json(safe(root, draft_path))
    if not isinstance(draft, dict) or draft.get("schema_version") != 1:
        raise KitError("Behavior draft requires schema_version 1")
    target_doc = output or (p["paths"]["baseline"] + "/behavior-inventory.json")
    out_path = safe(root, target_doc)
    rel_doc = out_path.relative_to(root).as_posix()
    if _is_protected_output_path(root, p, out_path):
        raise KitError("Refusing to overwrite production source, tests, policy or specification with compiled behavior inventory")

    draft_sources = draft.get("sources")
    if not isinstance(draft_sources, list) or not draft_sources or not all(isinstance(s, str) and safe(root, s).is_file() for s in draft_sources):
        raise KitError("Behavior draft sources must be a non-empty list of existing repository files")
    draft_units = draft.get("units")
    if (
        not isinstance(draft_units, list)
        or not draft_units
        or not all(isinstance(u, dict) and isinstance(u.get("id"), str) and u["id"].strip() for u in draft_units)
    ):
        raise KitError("Behavior draft units must be a non-empty list of objects with unique IDs")
    draft_ids = [u["id"].strip() for u in draft_units]
    if len(draft_ids) != len(set(draft_ids)):
        raise KitError("Duplicate unit ID in behavior draft")

    existing_raw = read_json(out_path, {}) if out_path.is_file() else {}
    if existing_raw and not isinstance(existing_raw, dict):
        raise KitError("Existing behavior inventory must be a JSON object")
    existing = behavior_expand(existing_raw) if existing_raw else {}
    existing_units = existing.get("units", []) if isinstance(existing.get("units"), list) else []
    existing_units_by_id = {
        u["id"]: u for u in existing_units if isinstance(u, dict) and isinstance(u.get("id"), str)
    }
    merged_sources = sorted(set(existing.get("sources", [])) | set(draft_sources))
    if not all(safe(root, s).is_file() for s in merged_sources):
        raise KitError("All merged inventory sources must exist in the repository")

    spec_by_id = {rec["id"]: rec for rec in current_spec_records(root, p)}
    source_case_ids = {}
    cov_review = read_json(safe(root, ".ai/capability-coverage-review.json"), {})
    cov_doc = cov_review.get("document") if isinstance(cov_review, dict) else None
    if isinstance(cov_doc, str) and cov_doc.strip() and safe(root, cov_doc).is_file():
        cov_data = read_json(safe(root, cov_doc), {})
        for cap_entry in cov_data.get("capabilities", []) if isinstance(cov_data, dict) else []:
            if isinstance(cap_entry, dict) and isinstance(cap_entry.get("id"), str):
                cid = cap_entry["id"]
                source_case_ids[cid] = {
                    case["id"]: "source-" + digest(dump([cid, case["id"]]).encode())[:24]
                    for case in cap_entry.get("source_cases", [])
                    if isinstance(case, dict) and isinstance(case.get("id"), str) and case["id"].strip()
                }
    compiled_by_id = {}

    for raw_unit in draft_units:
        uid = raw_unit["id"].strip()
        prior = existing_units_by_id.get(uid, {})
        cap = str(raw_unit.get("capability") or draft.get("capability") or prior.get("capability") or "").strip()
        if not cap:
            raise KitError(f"{uid}: capability is required")
        surface_name = str(raw_unit.get("surface") or prior.get("surface") or "").strip()
        if surface_name not in BEHAVIOR_SURFACES:
            raise KitError(f"{uid}: surface must be one of {sorted(BEHAVIOR_SURFACES)}")
        for field in ("trigger", "condition", "outcome"):
            if not isinstance(raw_unit.get(field), str) or not raw_unit[field].strip():
                raise KitError(f"{uid}: {field} must be a non-empty string")

        raw_anchors = raw_unit.get("anchors") if "anchors" in raw_unit else raw_unit.get("evidence")
        if not isinstance(raw_anchors, list) or not raw_anchors:
            raise KitError(f"{uid}: anchors must be a non-empty list")
        evidence = []
        for item in raw_anchors:
            if not isinstance(item, dict):
                raise KitError(f"{uid}: each anchor must be an object")
            ref = str(item.get("reference") or item.get("anchor") or "").strip()
            apath = str(item.get("path") or (ref.split(":L", 1)[0] if ":L" in ref else "")).strip()
            role = str(item.get("role") or "").strip()
            explains = str(item.get("explains") or "").strip()
            if role not in {"entry", "branch", "call", "effect", "definition", "config-use"}:
                raise KitError(f"{uid}: invalid anchor role {role!r}")
            anchor_obj = {"path": apath, "reference": ref, "role": role, "explains": explains}
            if apath not in merged_sources or not behavior_anchor(root, anchor_obj):
                raise KitError(f"{uid}: invalid or out-of-scope source anchor {ref!r}")
            evidence.append(anchor_obj)

        owner = str(raw_unit.get("owner") or prior.get("owner") or "").strip()
        if not owner:
            for ev in evidence:
                owner = _infer_python_owner(root, ev["path"], ev["reference"])
                if owner:
                    break
        if not owner:
            raise KitError(f"{uid}: owner is required when it cannot be inferred from Python AST")

        confidence = raw_unit.get("confidence")
        disposition = raw_unit.get("disposition")
        if confidence not in {"verified", "inferred", "unknown", "defect"} or disposition not in {"current", "baseline", "gap"}:
            raise KitError(f"{uid}: invalid confidence or disposition")
        if disposition == "current" and confidence != "verified":
            raise KitError(f"{uid}: current promises require verified confidence; keep inferred/unknown/defect units as baseline or gap")
        reason = str(raw_unit.get("reason") or "").strip()
        if not reason and disposition == "current" and confidence == "verified":
            reason = "Preserved current source-verified behavior."
        if not reason:
            raise KitError(f"{uid}: reason is required")

        if isinstance(prior.get("dimensions"), dict) and set(prior["dimensions"]) == BEHAVIOR_DIMENSIONS:
            dimensions = {d: dict(prior["dimensions"][d]) for d in sorted(BEHAVIOR_DIMENSIONS)}
        else:
            dimensions = {d: {"status": "unknown", "reason": "Dimension not yet reviewed."} for d in sorted(BEHAVIOR_DIMENSIONS)}
        if "dimensions" in raw_unit:
            explicit_dims = raw_unit["dimensions"]
            if not isinstance(explicit_dims, dict) or not set(explicit_dims).issubset(BEHAVIOR_DIMENSIONS):
                raise KitError(f"{uid}: explicit dimensions must use valid BEHAVIOR_DIMENSIONS keys")
            for k, v in explicit_dims.items():
                if not isinstance(v, dict) or v.get("status") not in {"reviewed", "not-applicable", "unknown"} or not str(v.get("reason", "")).strip():
                    raise KitError(f"{uid}: dimension {k} needs valid status and reason")
                dimensions[k] = {"status": v["status"], "reason": str(v["reason"]).strip()}

        app_dims = raw_unit.get("applicable_dimensions")
        app_keys = set()
        if app_dims is not None:
            if isinstance(app_dims, dict):
                if not set(app_dims).issubset(BEHAVIOR_DIMENSIONS):
                    raise KitError(f"{uid}: unknown dimension in applicable_dimensions")
                for k, v in app_dims.items():
                    if not isinstance(v, str) or not v.strip():
                        raise KitError(f"{uid}: applicable_dimensions[{k!r}] needs a non-empty reason")
                    dimensions[k] = {"status": "reviewed", "reason": v.strip()}
                    app_keys.add(k)
            elif isinstance(app_dims, list):
                if not all(isinstance(k, str) and k in BEHAVIOR_DIMENSIONS for k in app_dims):
                    raise KitError(f"{uid}: unknown dimension in applicable_dimensions")
                for k in app_dims:
                    dimensions[k] = {
                        "status": "reviewed",
                        "reason": f"Reviewed in {uid}: {raw_unit['condition'].strip()} -> {raw_unit['outcome'].strip()}.",
                    }
                    app_keys.add(k)
            else:
                raise KitError(f"{uid}: applicable_dimensions must be a list or object")

        na_reason = raw_unit.get("not_applicable_dimensions_reason")
        na_list = raw_unit.get("not_applicable_dimensions")
        if isinstance(na_reason, dict):
            if not set(na_reason).issubset(BEHAVIOR_DIMENSIONS):
                raise KitError(f"{uid}: unknown dimension in not_applicable_dimensions_reason")
            if set(na_reason) & app_keys:
                raise KitError(f"{uid}: dimension cannot be both applicable and not-applicable")
            for k, v in na_reason.items():
                if not isinstance(v, str) or not v.strip():
                    raise KitError(f"{uid}: not_applicable_dimensions_reason[{k!r}] needs a non-empty reason")
                dimensions[k] = {"status": "not-applicable", "reason": v.strip()}
        elif isinstance(na_list, list) and na_list:
            if not isinstance(na_reason, str) or not na_reason.strip() or not all(isinstance(k, str) and k in BEHAVIOR_DIMENSIONS for k in na_list):
                raise KitError(f"{uid}: not_applicable_dimensions requires valid dimension keys and a non-empty reason")
            if set(na_list) & app_keys:
                raise KitError(f"{uid}: dimension cannot be both applicable and not-applicable")
            for k in na_list:
                dimensions[k] = {"status": "not-applicable", "reason": na_reason.strip()}
        elif na_reason is not None and na_reason != {}:
            raise KitError(f"{uid}: not_applicable_dimensions_reason must be a dict mapping dimension names to reasons, or paired with not_applicable_dimensions list")

        chal = raw_unit.get("challenge")
        if (
            not isinstance(chal, dict)
            or not all(isinstance(chal.get(k), str) and chal[k].strip() for k in ("counterexample", "alternative", "reason"))
            or chal.get("result") not in {"supported", "contradicted", "unknown"}
        ):
            raise KitError(f"{uid}: challenge needs counterexample, alternative, reason and result")

        compiled_unit = {
            "id": uid,
            "capability": cap,
            "surface": surface_name,
            "owner": owner,
            "trigger": raw_unit["trigger"].strip(),
            "condition": raw_unit["condition"].strip(),
            "outcome": raw_unit["outcome"].strip(),
            "confidence": confidence,
            "disposition": disposition,
            "reason": reason,
            "depends_on": list(raw_unit.get("depends_on", prior.get("depends_on", []))),
            "evidence": evidence,
            "dimensions": dimensions,
            "challenge": {
                "counterexample": chal["counterexample"].strip(),
                "alternative": chal["alternative"].strip(),
                "result": chal["result"],
                "reason": chal["reason"].strip(),
            },
        }

        spec = None
        if disposition == "current":
            req_id = str(raw_unit.get("requirement") or "").strip()
            if req_id not in spec_by_id:
                raise KitError(f"{uid}: unknown current requirement {req_id!r}")
            spec = spec_by_id[req_id]
            spec_path = spec["path"]
            if raw_unit.get("normative_quote"):
                nquote = str(raw_unit["normative_quote"]).strip()
                if not nquote or nquote not in spec["body"]:
                    raise KitError(f"{uid}: normative_quote not found verbatim in {req_id}")
            else:
                nquote = _extract_normative_preamble(spec["body"])
            avail_scenarios = {s["name"]: s for s in spec_scenarios(spec["raw"])}
            scenario_names = raw_unit.get("scenarios", [])
            if not isinstance(scenario_names, list) or any(not isinstance(s, str) or s not in avail_scenarios for s in scenario_names):
                raise KitError(f"{uid}: unknown Scenario in {req_id}; available: {sorted(avail_scenarios)}")
            compiled_unit["requirement"] = req_id
            compiled_unit["spec_path"] = spec_path
            compiled_unit["normative_quote"] = nquote
            if raw_unit.get("readback_questions"):
                if not scenario_names:
                    raise KitError(f"{uid}: readback_questions requires at least one bound Scenario name")
                cap_cases = source_case_ids.get(cap, {})
                compiled_unit["readback_bindings"] = [
                    {"question": cap_cases.get(q, q), "scenarios": list(scenario_names)}
                    for q in raw_unit["readback_questions"]
                ]
            elif "readback_bindings" in raw_unit:
                compiled_unit["readback_bindings"] = raw_unit["readback_bindings"]
            elif "readback_bindings" in prior and prior.get("requirement") == req_id and prior.get("spec_path") == spec_path:
                compiled_unit["readback_bindings"] = prior["readback_bindings"]

            if "acceptance_cases" in raw_unit:
                raw_cases = raw_unit["acceptance_cases"]
                if not isinstance(raw_cases, list):
                    raise KitError(f"{uid}: acceptance_cases must be a list")
                expanded_cases = []
                for case in raw_cases:
                    if not isinstance(case, dict):
                        raise KitError(f"{uid}: each acceptance_case must be an object")
                    case_copy = dict(case)
                    if isinstance(case_copy.get("scenarios"), list):
                        new_scens = []
                        for s in case_copy["scenarios"]:
                            if isinstance(s, str):
                                if s not in avail_scenarios:
                                    raise KitError(f"{uid}: unknown Scenario {s!r} in acceptance_cases")
                                new_scens.append({"name": avail_scenarios[s]["name"], "sha256": avail_scenarios[s]["sha256"]})
                            else:
                                new_scens.append(s)
                        case_copy["scenarios"] = new_scens
                    expanded_cases.append(case_copy)
                compiled_unit["acceptance_cases"] = expanded_cases
            elif "acceptance_cases" in prior and prior.get("requirement") == req_id and prior.get("spec_path") == spec_path:
                compiled_unit["acceptance_cases"] = prior["acceptance_cases"]
        else:
            if raw_unit.get("requirement"):
                raise KitError(f"{uid}: baseline/gap units must not bind a current requirement")

        raw_tests = raw_unit.get("tests", [])
        if not isinstance(raw_tests, list):
            raise KitError(f"{uid}: tests must be a list")
        compiled_tests = []
        for t in raw_tests:
            if not isinstance(t, dict):
                raise KitError(f"{uid}: each test entry must be an object")
            tref = str(t.get("reference") or t.get("anchor") or "").strip()
            tpath = str(t.get("path") or (tref.split(":L", 1)[0] if ":L" in tref else "")).strip()
            if not all(isinstance(t.get(k), str) and t[k].strip() for k in ("input", "expected", "assertion", "detects")):
                raise KitError(f"{uid}: test entry needs input, expected, assertion and detects")
            if not isinstance(t.get("checks"), list) or not t["checks"]:
                raise KitError(f"{uid}: test entry needs non-empty checks list")
            test_obj = {
                "path": tpath,
                "reference": tref,
                "role": "assertion",
                "explains": str(t.get("explains") or f"Assertion for {t['input'].strip()} -> {t['expected'].strip()}.").strip(),
                "input": t["input"].strip(),
                "expected": t["expected"].strip(),
                "assertion": t["assertion"].strip(),
                "detects": t["detects"].strip(),
                "checks": list(t["checks"]),
            }
            if "counterexample_case" in t:
                test_obj["counterexample_case"] = t["counterexample_case"]
            if not behavior_anchor(root, test_obj):
                raise KitError(f"{uid}: invalid test anchor {tref!r}")
            compiled_tests.append(test_obj)

        verification = raw_unit.get("verification")
        if verification is not None:
            if verification not in {"automated", "manual", "external", "unverified"}:
                raise KitError(f"{uid}: unknown verification mode {verification!r}")
        elif disposition == "current" and spec is not None:
            declared = re.search(r"(?im)^Verification:\s*(automated|manual|external)\b", spec["body"])
            verification = declared.group(1).lower() if declared else ("automated" if compiled_tests else "unverified")
        else:
            verification = "unverified"
        compiled_unit["verification"] = verification
        compiled_unit["tests"] = compiled_tests

        for optional_key in ("contract_facts", "source_case_refs", "verification_reason", "checks", "verification_change"):
            if optional_key in raw_unit:
                compiled_unit[optional_key] = raw_unit[optional_key]
            elif optional_key in prior:
                compiled_unit[optional_key] = prior[optional_key]

        compiled_by_id[uid] = compiled_unit

    merged_units = []
    seen_units = set()
    for u in existing_units:
        if isinstance(u, dict) and isinstance(u.get("id"), str) and u["id"] in compiled_by_id:
            merged_units.append(compiled_by_id[u["id"]])
            seen_units.add(u["id"])
        else:
            merged_units.append(u)
            if isinstance(u, dict) and isinstance(u.get("id"), str):
                seen_units.add(u["id"])
    for raw_unit in draft_units:
        uid = raw_unit["id"].strip()
        if uid not in seen_units:
            merged_units.append(compiled_by_id[uid])
            seen_units.add(uid)

    default_anchor = next(
        (dict(e) for u in merged_units if isinstance(u, dict) for e in u.get("evidence", [])
         if isinstance(e, dict) and e.get("path") in merged_sources),
        None,
    )
    if default_anchor is None:
        raise KitError("Compiled behavior inventory needs at least one valid in-scope source anchor")

    na_surfaces = draft.get("not_applicable_surfaces", {})
    if not isinstance(na_surfaces, dict) or not set(na_surfaces).issubset(BEHAVIOR_SURFACES) or any(
        not isinstance(v, str) or not v.strip() for v in na_surfaces.values()
    ):
        raise KitError("not_applicable_surfaces must map valid surface names to non-empty reasons")
    explicit_surfaces = draft.get("surfaces", {})
    if not isinstance(explicit_surfaces, dict) or not set(explicit_surfaces).issubset(BEHAVIOR_SURFACES):
        raise KitError("surfaces must map valid BEHAVIOR_SURFACES names")

    existing_surfaces = existing.get("surfaces", {}) if isinstance(existing.get("surfaces"), dict) else {}
    existing_unit_surface = {}
    for sname, sbody in existing_surfaces.items():
        if isinstance(sbody, dict) and isinstance(sbody.get("units"), list):
            for uid in sbody["units"]:
                existing_unit_surface[uid] = sname

    surfaces = {}
    for sname in sorted(BEHAVIOR_SURFACES):
        linked_ids = []
        for u in merged_units:
            if not isinstance(u, dict) or not isinstance(u.get("id"), str):
                continue
            uid = u["id"]
            if uid in compiled_by_id:
                if u.get("surface") == sname:
                    linked_ids.append(uid)
            elif u.get("surface") == sname or (not u.get("surface") and existing_unit_surface.get(uid) == sname):
                linked_ids.append(uid)

        if linked_ids:
            if sname in na_surfaces:
                raise KitError(f"Surface {sname!r} has mapped units {linked_ids} and cannot be marked not-applicable")
            surf_evidence = []
            seen_ev = set()
            for uid in linked_ids:
                uobj = next((u for u in merged_units if isinstance(u, dict) and u.get("id") == uid), None)
                if uobj and uobj.get("evidence"):
                    ev0 = dict(uobj["evidence"][0])
                    if ev0.get("path") in merged_sources:
                        key = dump(ev0)
                        if key not in seen_ev:
                            seen_ev.add(key)
                            surf_evidence.append(ev0)
            if not surf_evidence:
                surf_evidence = [dict(default_anchor)]
            exp = explicit_surfaces.get(sname, {}) if isinstance(explicit_surfaces.get(sname), dict) else {}
            prev_s = existing_surfaces.get(sname, {}) if isinstance(existing_surfaces.get(sname), dict) else {}
            s_reason = str(exp.get("reason") or "").strip()
            if not s_reason and prev_s.get("status") == "applicable":
                s_reason = str(prev_s.get("reason") or "").strip()
            if not s_reason:
                s_reason = f"Mapped observable behavior units: {', '.join(linked_ids)}."
            surfaces[sname] = {"status": "applicable", "reason": s_reason, "evidence": surf_evidence, "units": linked_ids}
        elif sname in na_surfaces:
            surfaces[sname] = {
                "status": "not-applicable",
                "reason": na_surfaces[sname].strip(),
                "evidence": [dict(default_anchor)],
                "units": [],
            }
        elif sname in explicit_surfaces and isinstance(explicit_surfaces[sname], dict):
            exp = explicit_surfaces[sname]
            if exp.get("status") not in {"not-applicable", "unknown"} or not str(exp.get("reason", "")).strip():
                raise KitError(f"Explicit surface {sname!r} without units requires status not-applicable/unknown and reason")
            ev_list = exp.get("evidence") or [dict(default_anchor)]
            surfaces[sname] = {"status": exp["status"], "reason": str(exp["reason"]).strip(), "evidence": [dict(e) for e in ev_list], "units": []}
        elif sname in existing_surfaces and isinstance(existing_surfaces[sname], dict) and existing_surfaces[sname].get("status") in {"not-applicable", "unknown"}:
            prev_s = existing_surfaces[sname]
            prev_ev = [dict(e) for e in prev_s.get("evidence", []) if isinstance(e, dict) and e.get("path") in merged_sources]
            surfaces[sname] = {
                "status": prev_s["status"],
                "reason": str(prev_s.get("reason") or "Surface applicability retained.").strip(),
                "evidence": prev_ev or [dict(default_anchor)],
                "units": [],
            }
        else:
            surfaces[sname] = {
                "status": "unknown",
                "reason": "Surface applicability not yet reviewed.",
                "evidence": [dict(default_anchor)],
                "units": [],
            }

    prod_sources = set(capability_sources(root, p))
    scope = draft.get("scope") or existing.get("scope") or ("whole" if set(merged_sources) == prod_sources else "limited")
    if scope == "whole" and set(merged_sources) != prod_sources and not draft.get("scope"):
        scope = "limited"
    scope_reason = str(
        draft.get("scope_reason")
        or existing.get("scope_reason")
        or ("Covers all current repository production inputs." if scope == "whole" else "Compiled capability subset; whole-repository behavior coverage remains pending.")
    ).strip()
    discovery_meta = draft.get("discovery") or existing.get("discovery") or {
        "method": "source-guided-draft",
        "source_first": "Inspected source paths, call chains and decision hazards before compiling.",
        "independence": "same-agent-authoring-draft",
    }

    compiled = {
        k: v
        for k, v in existing_raw.items()
        if k not in {"schema_version", "scope", "scope_reason", "discovery", "sources", "surfaces", "units", "evidence_catalog"}
    }
    compiled.update({
        "schema_version": 1,
        "scope": scope,
        "scope_reason": scope_reason,
        "discovery": discovery_meta,
        "sources": merged_sources,
        "surfaces": surfaces,
        "units": merged_units,
    })

    # Lossless anchor factoring identical to behavior_compact.
    groups = [u[field] for u in compiled["units"] if isinstance(u, dict) for field in ("evidence", "tests") if isinstance(u.get(field), list)]
    groups += [s["evidence"] for s in compiled["surfaces"].values() if isinstance(s.get("evidence"), list)]
    counts, values = {}, {}
    for group in groups:
        for anchor in group:
            key = dump(anchor)
            counts[key], values[key] = counts.get(key, 0) + 1, anchor
    catalog = dict(existing_raw.get("evidence_catalog", {})) if isinstance(existing_raw.get("evidence_catalog"), dict) else {}
    names = {dump(value): key for key, value in catalog.items()}
    for key in sorted(counts):
        if counts[key] > 1 and key not in names:
            name = "EV-" + digest(key.encode())[:20]
            if name in catalog and dump(catalog[name]) != key:
                raise KitError("Evidence name collision; preserve existing entries")
            names[key], catalog[name] = name, values[key]
    for group in groups:
        for index, anchor in enumerate(group):
            key = dump(anchor)
            if key in names:
                group[index] = {"ref": names[key]}
    if catalog:
        compiled["evidence_catalog"] = catalog

    findings = behavior_inventory_findings(root, p, behavior_expand(compiled))
    if write:
        atomic(out_path, dump(compiled))
    return {
        "status": "PASS",
        "document": rel_doc,
        "written": bool(write),
        "compiled_unit_ids": draft_ids,
        "total_units": len(merged_units),
        "catalog_entries": len(catalog),
        "inventory_status": overall(findings, []),
        "finding_count": len(findings),
        "findings": findings,
        "inventory": None if write else compiled,
        "meaning": "Deterministic compilation of author draft into behavior inventory; unstated dimensions/surfaces remain unknown and review is not recorded.",
    }


def behavior_bind_readback(root, p, document, identity):
    """Materialize explicitly selected, already adjudicated cases; do not generate answers."""
    status = readback_status(root, p, identity)
    if not readback_allows_binding(status, identity): raise KitError("Binding requires a current readback with verified stage records and no contradicted judgment")
    directory = readback_directory(root, p, identity)
    reader = read_json(directory / "reader.json")
    predictions = read_json(directory / "predictions.json")
    judgment = read_json(directory / "judgment.json")
    questions = {q["id"]: q for q in reader["questions"]}
    predicted = {q["id"]: q for q in predictions["answers"]}
    judged = {q["id"]: q for q in judgment["answers"]}
    data = read_json(safe(root, document))
    expanded = behavior_expand(data)
    requirements = {r["id"]: {**r, "path": path.relative_to(root).as_posix()}
                    for path in safe(root, p["paths"]["specs"]).rglob("*.md")
                    for r in spec_records(path.read_text(encoding="utf-8"), path.parent.name)}
    count, changed_units = 0, []
    for authored, unit in zip(data.get("units", []), expanded.get("units", [])):
        bindings = unit.get("readback_bindings")
        if bindings is None: continue
        if not isinstance(bindings, list) or not bindings or unit.get("disposition") != "current":
            raise KitError("readback_bindings must select questions for a current unit")
        if any(not isinstance(case, dict) or "readback" not in case for case in authored.get("acceptance_cases", [])):
            raise KitError("Preserve hand-authored acceptance cases; review their migration before using generated bindings")
        requirement = requirements.get(unit.get("requirement"))
        if not requirement or requirement["path"] != unit.get("spec_path"):
            raise KitError("Bind an existing requirement in the unit's actual Spec")
        scenarios = {s["name"]: s for s in spec_scenarios(requirement["raw"])}
        cases, seen = [], set()
        for binding in bindings:
            question = binding.get("question") if isinstance(binding, dict) else None
            names = binding.get("scenarios", []) if isinstance(binding, dict) else []
            if not isinstance(question, str) or question not in questions or question in seen or not isinstance(names, list) or not names or any(not isinstance(n, str) or n not in scenarios for n in names):
                raise KitError("Select distinct frozen question IDs and actual Scenario names per unit")
            seen.add(question)
            prediction, answer = predicted.get(question, {}), judged.get(question, {})
            if prediction.get("status") != "predicted" or answer.get("status") != "entailed" or "observed" not in answer or dump(prediction.get("expected")) != dump(answer["observed"]):
                raise KitError("Only source-agreeing, adjudicated predictions can be materialized")
            premises = [q["quote"] for q in prediction.get("premises", [])
                        if q.get("path") == unit["spec_path"] and q.get("quote")
                        and q["quote"] in readback_spec_text(requirement["raw"], "response_contract" in reader)]
            quoted_lines = {line.strip() for quote in premises for line in quote.splitlines()}
            selected_texts = [readback_spec_text(scenarios[name]["body"], "response_contract" in reader) for name in names]
            selecting = [line.strip() for text in selected_texts for line in text.splitlines()[1:] if line.strip()]
            if not selecting or not set(selecting).issubset(quoted_lines):
                raise KitError("The reader must cite the selected Scenario's complete deciding and outcome steps")
            outcomes = [line.strip() for text in selected_texts
                        for line, prose in zip(text.splitlines(), markdown_prose(text).splitlines())
                        if re.match(r"^\s*(?:[-*]\s+)?(?:\*\*|__)?THEN(?=\b|__)", prose, re.I)]
            if not outcomes: raise KitError("A selected Scenario needs an actual THEN outcome")
            for outcome in outcomes:
                if outcome not in premises: premises.append(outcome)
            refs = {e["reference"] for e in unit.get("evidence", []) if e.get("role") in {"branch", "effect"}}
            refs &= {e["reference"] for e in answer.get("evidence", []) if e.get("role") in {"branch", "effect"} and behavior_anchor(root, e)}
            source = binding.get("source_reference") or (next(iter(refs)) if len(refs) == 1 else None)
            if not isinstance(source, str) or source not in refs: raise KitError("Select a decisive source anchor shared by the unit and the frozen judgment")
            cases.append({"status": "compared", "stimulus": questions[question]["stimulus"],
                          "expected": prediction["expected"], "source_outcome": answer["observed"],
                          "spec_quote": outcomes[0], "premises": premises, "source_reference": source,
                          "scenarios": [{"name": name, "sha256": scenarios[name]["sha256"]} for name in names],
                          "readback": {"id": identity, "question": question,
                                       "judgment_sha256": digest((directory / "judgment.json").read_bytes())}})
        authored["acceptance_cases"] = cases
        count += len(cases)
        changed_units.append(unit["id"])
    if not changed_units: raise KitError("Add explicit readback_bindings to the reviewed current units first")
    atomic(safe(root, document), dump(data))
    return {"status": "PASS", "document": document, "units": changed_units, "cases": count,
            "meaning": "Copied frozen observations and bindings only; review unit associations and record behavior evidence separately."}


BEHAVIOR_VIEW_START = "<!-- ARK:BEHAVIOR-VIEW "
BEHAVIOR_VIEW_END = "<!-- /ARK:BEHAVIOR-VIEW -->"
BEHAVIOR_VIEW_PATTERN = re.compile(r"(?ms)^<!-- ARK:BEHAVIOR-VIEW (\{[^\n]*\}) -->\n(.*?)^<!-- /ARK:BEHAVIOR-VIEW -->")


def linked_source_cases(root, p, data):
    """Resolve optional, explicit behavior-to-source-case links against the reviewed map."""
    units = [u for u in data["units"] if "source_case_refs" in u]
    if not units:
        return {}
    record = read_json(fingerprint_file(root, ".ai/capability-coverage-review.json"), {})
    cases = {}
    if record:
        path = fingerprint_file(root, record["document"])
        current = (path.is_file() and digest(path.read_bytes()) == record["sha256"]
                   and capability_sources(root, p) == record["sources"])
        if current:
            cases = {(cap["id"], case["id"]): (cap, case) for cap in read_json(path)["capabilities"]
                     for case in cap.get("source_cases", [])}
    bodies = {(r["path"], r["id"]): r["raw"] for r in current_spec_records(root, p)}
    rows = {}
    for unit in units:
        refs = unit["source_case_refs"]
        if not isinstance(refs, list) or not refs:
            raise KitError("source_case_refs must list stable capability and case IDs")
        selected = rows[unit["id"]] = []
        seen = set()
        for ref in refs:
            if not isinstance(ref, dict) or not all(isinstance(ref.get(k), str) and ref[k].strip() for k in ("capability", "case")):
                raise KitError("Each source_case_refs entry needs capability and case IDs")
            key = ref["capability"], ref["case"]
            if key in seen:
                raise KitError("Duplicate source case reference in " + unit["id"])
            seen.add(key)
            cap, case = cases.get(key, ({}, None))
            row = {"capability": key[0], "case": key[1], "observation": case, "review": "PENDING"}
            selected.append(row)
            if not case or unit.get("requirement") not in cap.get("requirements", []):
                row["reason"] = "Review the current capability map and requirement link."
                continue
            body = bodies.get((unit.get("spec_path"), unit.get("requirement")), "")
            evidence = [(e, record["sources"].get(e["path"])) for e in unit["evidence"]]
            signature = digest(dump([key, case, unit.get("requirement"), body, evidence]).encode())
            row["sha256"] = signature
            answers = [answer for answer in unit.get("acceptance_cases", []) if isinstance(answer, dict)
                       and answer.get("stimulus") == case["stimulus"]]
            matches = answers and all(
                dump(answer.get("source_outcome")) == dump(case["source_outcome"])
                and not any(acceptance_readback_findings({**unit, "acceptance_cases": [answer]}, body))
                for answer in answers)
            if not matches:
                row["reason"] = "Reconcile the independent Spec prediction with the current source observation."
            elif ref.get("reviewed_sha256") != signature:
                row["reason"] = "Review the affected clause, source observation and deciding evidence before recording reviewed_sha256."
            else:
                row["review"] = "reviewed"
    return rows


def source_clause_findings(data, rows, identities=None):
    return [{"status": "PENDING", "code": "behavior-spec-review-required", "unit": u["id"],
             "requirement": u.get("requirement"), "path": u.get("spec_path"),
             **{k: v for k, v in row.items() if k in {"capability", "case", "sha256"}},
             "message": row["reason"]}
            for u in data["units"] if not identities or u["id"] in identities
            for row in rows.get(u["id"], []) if row["review"] == "PENDING"]


def behavior_view_block(p, data, document, kind, identities, source_rows=None):
    """Render declared fields only. Never infer callers, approvals or case-level execution."""
    if kind not in {"contract", "cases"} or not isinstance(identities, list) or any(not isinstance(i, str) for i in identities):
        raise KitError("Behavior views need contract/cases kind and explicit unit IDs (or an empty list for all units)")
    data = behavior_expand(data)
    available = {u["id"]: u for u in data["units"]}
    if len(set(identities)) != len(identities) or not set(identities).issubset(available):
        raise KitError("Behavior view selection has duplicate or missing units; preserve the actual scope")
    units = [u for u in data["units"] if not identities or u["id"] in identities]
    if not units: raise KitError("A behavior view needs actual declared units")
    def cell(value):
        value = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True)
        return html.escape(value).replace("|", "&#124;").replace("\n", "<br>").replace("`", "&#96;").replace("*", "&#42;").replace("_", "&#95;") or "—"
    def table(headers, rows):
        return ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"] + [
            "| " + " | ".join(cell(value) for value in row) + " |" for row in rows] + [""]
    def heading(role, default):
        return p.get("knowledge_sections", {}).get(kind, {}).get(role, default)
    lines = ["",
             "Derived view of declared behavior evidence. Edit the inventory and re-review affected inputs before refreshing; do not hand-edit this block.", "",
             heading("evidence" if kind == "contract" else "scope", "## Source version and evidence" if kind == "contract" else "## Scope and source"), "",
             "Inventory: " + cell(document) + ". Unit evidence below preserves actual roles and observations; no additional caller relationships are inferred.", ""]
    lines += table(["Unit", "Role", "Reference", "Observation"],
                   [[u["id"], e["role"], e["reference"], e["explains"]] for u in units for e in u.get("evidence", [])])
    source_rows = source_rows or {}
    linked = [(u, row) for u in units for row in source_rows.get(u["id"], [])]
    if linked:
        lines += ["### Linked source observations", ""]
        rows = []
        for u, row in linked:
            case = row["observation"] or {}
            sample_id = "SRC-0" + digest(dump([u["id"], row["capability"], row["case"]]).encode())[:16]
            rows.append([sample_id, u["id"], row["capability"], row["case"], u["trigger"], u["condition"],
                         case.get("stimulus"), json.dumps(case["source_outcome"], ensure_ascii=False, sort_keys=True)
                         if case else "Unavailable", case.get("reference"), u.get("requirement"), row["review"]])
        lines += table(["ID", "Unit", "Capability", "Source case", "Entry", "Reachable when", "Input", "Source observation",
                        "Decisive evidence", "Spec clause", "Clause review"], rows)
        pending = {u["id"] for u, row in linked if row["review"] == "PENDING"}
        if pending:
            lines += ["Prior interpretations and assertion mappings await clause review for " + cell(", ".join(sorted(pending))) + ".", ""]
            units = [u for u in units if u["id"] not in pending]
    if kind == "contract":
        lines += [heading("interface", "## Inputs and outputs"), ""]
        lines += table(["Unit", "Owner", "Trigger", "Condition", "Observed outcome", "Current requirement"],
                       [[u["id"], u["owner"], u["trigger"], u["condition"], u["outcome"], u.get("requirement") or "No current promise"] for u in units])
        lines += [heading("failure", "## Timing and failure"), ""]
        lines += table(["Unit", "Counterexample", "Alternative", "Review result", "Reason"],
                       [[u["id"], u["challenge"]["counterexample"], u["challenge"]["alternative"], u["challenge"]["result"], u["challenge"]["reason"]] for u in units])
        lines += table(["Unit", "Canonical fact", "Effective condition", "Typed value"],
                       [[u["id"], f["key"], f["condition"], json.dumps(f["value"], ensure_ascii=False, sort_keys=True)] for u in units for f in u.get("contract_facts", [])])
        lines += [heading("promotion", "## Compatibility and promotion"), "",
                  "Preservation choices remain in the existing decision ledger. This view records dispositions, not new owner approval or execution status.", ""]
        lines += table(["Unit", "Disposition", "Confidence", "Reason", "Requirement"],
                       [[u["id"], u["disposition"], u["confidence"], u["reason"], u.get("requirement") or "No current promise"] for u in units])
    else:
        lines += [heading("cases", "## Cases"), "",
                  "Predictions and source observations are static comparisons. Unit-level assertion mappings below do not establish that every listed case executed or passed.", ""]
        rows = []
        for u in units:
            for index, case in enumerate(u.get("acceptance_cases", []), 1):
                provenance = case.get("readback") if isinstance(case.get("readback"), dict) else {}
                case_id = "CASE-0" + digest(dump([u["id"], provenance.get("question") or case["stimulus"]]).encode())[:16]
                rows.append([case_id, u["condition"], case["stimulus"],
                             json.dumps(case.get("expected", "Unknown"), ensure_ascii=False, sort_keys=True),
                             case.get("source_reference") or "Missing decisive source", "Execution not assessed here",
                             json.dumps(case.get("source_outcome", "Unknown"), ensure_ascii=False, sort_keys=True), case.get("status", "unreviewed"), u["id"]])
        lines += table(["ID", "Preconditions", "Input/action", "Spec prediction", "Evidence", "Verification", "Source observation", "Comparison", "Unit"], rows)
        missing = [u["id"] for u in units if not u.get("acceptance_cases")]
        if missing: lines += ["Units without compared cases: " + cell(", ".join(missing)), ""]
    lines += ["### Unit-level assertion mappings", "",
              "These are declarations about mapped assertions. Check exact case relevance and current command evidence separately; missing mappings remain gaps.", ""]
    lines += table(["Unit", "Assertion reference", "Input", "Expected", "Required checks"],
                   [[u["id"], t["reference"], t["input"], t["expected"], ", ".join(t["checks"])] for u in units for t in u.get("tests", [])])
    gaps = [u["id"] for u in units if not u.get("tests")]
    if gaps: lines += ["No automated assertion mapped for: " + cell(", ".join(gaps)), ""]
    body = "\n".join(lines) + "\n"
    metadata = json.dumps({"document": document, "kind": kind, "units": identities, "body_sha256": digest(body.encode())},
                          ensure_ascii=True, sort_keys=True).replace("<", "\\u003c").replace(">", "\\u003e")
    return BEHAVIOR_VIEW_START + metadata + " -->\n" + body + BEHAVIOR_VIEW_END


def prepare_behavior_view(root, p, document, output, kind, identities, protect, data, source_rows):
    path = safe(root, output)
    if not under(output, p["paths"]["baseline"]) or path.suffix != ".md" or under(output, evidence_root(p)) or under(output, p["paths"]["baseline"] + "/raw"):
        raise KitError("Write derived views only to current Baseline Markdown; preserve source, Specs and immutable snapshots")
    block = behavior_view_block(p, data, document, kind, identities or [], source_rows)
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    structured = markdown_structure(old)
    matches = list(BEHAVIOR_VIEW_PATTERN.finditer(structured))
    if protect and old and (len(matches) != 1 or structured.count(BEHAVIOR_VIEW_START) != 1 or structured.count(BEHAVIOR_VIEW_END) != 1):
        raise KitError("Existing human/native document preserved: select a new derived-view path or deliberately migrate its content; no unmanaged table is overwritten")
    if protect and matches:
        metadata = json.loads(matches[0].group(1))
        if (metadata.get("kind"), metadata.get("document")) != (kind, document):
            raise KitError("This managed view belongs to another kind or inventory; choose the matching output")
        if digest(matches[0].group(2).encode()) != metadata.get("body_sha256"):
            raise KitError("Human edits inside the derived block preserved; reconcile them into the inventory or outside the block before refreshing")
    updated = old[:matches[0].start()] + block + old[matches[0].end():] if len(matches) == 1 else "# Derived behavior " + kind + "\n\n" + block + "\n"
    return updated


def reviewed_view_inputs(root, p, document):
    record, data = behavior_data(root, p)
    state = behavior_status(root, p)
    if record.get("document") != document or state["status"] == "FAIL" or any(f["code"] in {"behavior-evidence-stale", "behavior-evidence-invalid", "behavior-inventory-missing"} for f in state["findings"]):
        raise KitError("Review and record the current behavior inventory before deriving its views; missing assertions may remain explicit gaps")
    return data, linked_source_cases(root, p, data)


def behavior_view(root, p, document, output, kind, identities=None, write=False):
    data, rows = reviewed_view_inputs(root, p, document)
    updated = prepare_behavior_view(root, p, document, output, kind, identities, write, data, rows)
    if write: atomic(safe(root, output), updated)
    findings = source_clause_findings(data, rows, identities)
    return {"status": overall(findings, []), "clause_findings": findings, "document": output, "written": write, "view": None if write else updated,
            "meaning": "Derived declaration view only. Register and source-audit this artifact; existing verification gaps, human decisions and execution requirements are unchanged."}


def refresh_behavior_views(root, p, document, contract, cases, identities):
    if safe(root, contract) == safe(root, cases):
        raise KitError("Choose distinct contract and cases outputs")
    data, rows = reviewed_view_inputs(root, p, document)
    writes = {name: prepare_behavior_view(root, p, document, name, kind, identities, True, data, rows)
              for name, kind in [(contract, "contract"), (cases, "cases")]}
    findings = source_clause_findings(data, rows, identities)
    return {"status": overall(findings, []), "changed": transact(root, writes), "clause_findings": findings}


def behavior_view_findings(root, p, documents):
    findings = []
    for name in sorted(documents):
        path = fingerprint_file(root, name)
        if not path.is_file(): continue
        text = markdown_structure(path.read_text(encoding="utf-8"))
        if BEHAVIOR_VIEW_START not in text and BEHAVIOR_VIEW_END not in text: continue
        try:
            matches = list(BEHAVIOR_VIEW_PATTERN.finditer(text))
            if len(matches) != 1 or text.count(BEHAVIOR_VIEW_START) != 1 or text.count(BEHAVIOR_VIEW_END) != 1:
                raise KitError("Keep one complete derived-view block")
            match = matches[0]
            metadata = json.loads(match.group(1))
            data = behavior_expand(read_json(fingerprint_file(root, metadata["document"])))
            expected = behavior_view_block(p, data, metadata["document"], metadata["kind"], metadata["units"], linked_source_cases(root, p, data))
            if match.group(0) != expected: raise KitError("Derived content differs from its inventory; review changed evidence then refresh the view")
        except (KitError, KeyError, TypeError, ValueError) as exc:
            findings.append({"status": "PENDING", "code": "behavior-view-stale", "path": name, "message": str(exc)})
    return findings


_MUTATING_COLLECTION_METHODS = {"append", "extend", "insert", "remove", "pop", "discard", "clear", "update", "setdefault"}
_CALLBACK_ATTR_NAMES = {"handler", "callback", "fn", "func", "hook", "listener", "sink", "observer"}
_CALLBACK_ATTR_SUFFIXES = ("_handler", "_callback", "_sink", "_hook")

_C_CPP_SUFFIXES = {".c", ".h", ".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx"}
_JAVA_SUFFIXES = {".java"}
_JS_TS_SUFFIXES = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts"}
_GO_SUFFIXES = {".go"}
_CONTROL_KEYWORDS = {
    "if", "else", "for", "while", "switch", "catch", "try", "finally", "do",
    "return", "sizeof", "typeof", "delete", "new", "throw", "case", "default",
    "goto", "select", "range", "defer", "go", "synchronized", "lock", "using", "assert",
}


def _hazard_language_for_suffix(suffix):
    suffix = suffix.lower()
    if suffix == ".py":
        return "python"
    if suffix in _C_CPP_SUFFIXES:
        return "c_cpp"
    if suffix in _JAVA_SUFFIXES:
        return "java"
    if suffix in _JS_TS_SUFFIXES:
        return "js_ts"
    if suffix in _GO_SUFFIXES:
        return "go"
    return None


def _is_self_attr_or_subscript(node):
    while isinstance(node, ast.Subscript):
        node = node.value
    return isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "self"


def _self_attr_name(node):
    while isinstance(node, ast.Subscript):
        node = node.value
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "self":
        return node.attr
    return None


def _targets_self_state(node):
    if isinstance(node, ast.Assign):
        return any(_is_self_attr_or_subscript(target) for target in node.targets)
    if isinstance(node, (ast.AnnAssign, ast.AugAssign)):
        return _is_self_attr_or_subscript(node.target)
    if isinstance(node, ast.Delete):
        return any(_is_self_attr_or_subscript(target) for target in node.targets)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in _MUTATING_COLLECTION_METHODS:
        return _is_self_attr_or_subscript(node.func.value)
    return False


def _is_callback_call(node, param_names, class_methods):
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Name):
        return func.id in param_names
    if isinstance(func, ast.Attribute):
        if isinstance(func.value, ast.Name) and func.value.id == "self":
            return func.attr not in class_methods
        return func.attr in _CALLBACK_ATTR_NAMES or func.attr.endswith(_CALLBACK_ATTR_SUFFIXES)
    return False


def _norm_hazard_expr(line):
    return " ".join(line.strip().split())


def _split_top_level_params(params_str):
    parts, buf, angle, paren = [], [], 0, 0
    for ch in params_str:
        if ch == "<":
            angle += 1
        elif ch == ">" and angle:
            angle -= 1
        elif ch == "(":
            paren += 1
        elif ch == ")" and paren:
            paren -= 1
        elif ch == "," and angle == 0 and paren == 0:
            item = "".join(buf).strip()
            if item:
                parts.append(item)
            buf = []
            continue
        buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _is_callback_name(name):
    return bool(re.match(
        r"^(?:cb|fn|func|callback|handler|listener|hook|sink|observer|on[A-Z]\w*|on_[a-z]\w*|\w+(?:_callback|_handler|_hook|_sink|Callback|Handler|Listener|Hook|Sink|Observer|Fn))$",
        name,
    ))


def _extract_param_roles(lang, params_str):
    cb_params, ptr_params = set(), set()
    if not params_str or params_str.strip() in {"void", ""}:
        return cb_params, ptr_params
    if lang == "c_cpp":
        cb_params.update(re.findall(r"\(\s*\*\s*([A-Za-z_]\w*)\s*\)\s*\(", params_str))
        cb_params.update(re.findall(r"\bstd::function\s*<[^>]+>\s*(?:&+\s*)?([A-Za-z_]\w*)", params_str))
        for item in _split_top_level_params(params_str):
            m = re.search(r"\b([A-Za-z_]\w*)\s*(?:\[[^\]]*\])?\s*$", item.split("=", 1)[0])
            if m and _is_callback_name(m.group(1)):
                cb_params.add(m.group(1))
    elif lang == "java":
        for item in _split_top_level_params(params_str):
            m = re.match(r"^(?:final\s+)?(.+?)\s+([A-Za-z_]\w*)\s*$", item)
            if m:
                ptype, pname = m.group(1), m.group(2)
                if re.search(r"\b(?:Runnable|Callable|Consumer|BiConsumer|Function|BiFunction|Supplier|Predicate|[A-Za-z_]\w*(?:Callback|Handler|Listener|Hook|Sink|Observer))\b", ptype) or _is_callback_name(pname):
                    cb_params.add(pname)
    elif lang == "js_ts":
        for item in _split_top_level_params(params_str):
            name_part = item.split(":", 1)[0].split("=", 1)[0].lstrip(".").strip()
            if re.match(r"^[A-Za-z_$][\w$]*$", name_part) and _is_callback_name(name_part):
                cb_params.add(name_part)
    elif lang == "go":
        cb_params.update(re.findall(r"\b([A-Za-z_]\w*)\s+func\s*\(", params_str))
        ptr_params.update(re.findall(r"\b([A-Za-z_]\w*)\s+\*(?:[A-Za-z_]\w*\.)?[A-Za-z_]\w*", params_str))
        for item in _split_top_level_params(params_str):
            m = re.match(r"^([A-Za-z_]\w*)\b", item)
            if m and _is_callback_name(m.group(1)):
                cb_params.add(m.group(1))
    return cb_params, ptr_params


def _prescan_declarations(lang, lines):
    c_static_vars, go_pkg_vars, java_class_fields = set(), set(), {}
    depth = 0
    in_go_var_block = False
    java_classes = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        leading_closes = 0
        for ch in stripped:
            if ch == "}":
                leading_closes += 1
            else:
                break
        if leading_closes:
            depth = max(0, depth - leading_closes)
            while java_classes and java_classes[-1][0] > depth:
                java_classes.pop()
        if lang == "c_cpp" and depth == 0:
            if re.match(r"^\s*static\b", stripped):
                lhs = stripped.split("=", 1)[0].split(";", 1)[0]
                if "(" not in lhs and not re.search(r"\bconst\b", lhs):
                    m = re.search(r"\b([A-Za-z_]\w*)\s*(?:\[[^\]]*\])?\s*$", lhs)
                    if m and m.group(1) not in _CONTROL_KEYWORDS:
                        c_static_vars.add(m.group(1))
        elif lang == "go" and depth == 0:
            if in_go_var_block:
                if stripped.startswith(")"):
                    in_go_var_block = False
                elif m := re.match(r"^\s*([A-Za-z_]\w*)\b", stripped):
                    go_pkg_vars.add(m.group(1))
            elif re.match(r"^\s*var\s*\(\s*$", stripped):
                in_go_var_block = True
            elif m := re.match(r"^\s*var\s+([A-Za-z_]\w*)\b", stripped):
                go_pkg_vars.add(m.group(1))
        elif lang == "java":
            if m := re.match(r"^(?:(?:public|private|protected|static|final|abstract|sealed|non-sealed)\s+)*(?:class|interface|enum|record)\s+([A-Za-z_]\w*)", stripped):
                if "{" in stripped:
                    cls_depth = depth + stripped.count("{") - stripped.count("}")
                    java_classes.append((cls_depth, m.group(1)))
                    java_class_fields.setdefault(m.group(1), {"all": set(), "non_final": set()})
            elif java_classes and depth == java_classes[-1][0]:
                lhs = stripped.split("=", 1)[0].split(";", 1)[0]
                if (stripped.endswith(";") or "=" in stripped) and "(" not in lhs:
                    m_field = re.search(r"\b([A-Za-z_]\w*)\s*(?:\[[^\]]*\])?\s*$", lhs)
                    if m_field and m_field.group(1) not in _CONTROL_KEYWORDS:
                        cls_info = java_class_fields[java_classes[-1][1]]
                        cls_info["all"].add(m_field.group(1))
                        if not re.search(r"\bfinal\b", lhs):
                            cls_info["non_final"].add(m_field.group(1))
        opens = stripped[leading_closes:].count("{")
        closes = stripped[leading_closes:].count("}")
        depth = max(0, depth + opens - closes)
        while java_classes and java_classes[-1][0] > depth:
            java_classes.pop()
    return c_static_vars, go_pkg_vars, java_class_fields


def _match_class_header(lang, stripped):
    if lang == "c_cpp":
        if stripped.endswith(";"):
            return None
        m = re.match(r"^(?:template\s*<[^>]*>\s*)?(?:class|struct)\s+([A-Za-z_]\w*)\b", stripped)
        return m.group(1) if m else None
    if lang == "java":
        m = re.match(r"^(?:(?:public|private|protected|static|final|abstract|sealed|non-sealed)\s+)*(?:class|interface|enum|record)\s+([A-Za-z_]\w*)\b", stripped)
        return m.group(1) if m else None
    if lang == "js_ts":
        m = re.match(r"^(?:export\s+(?:default\s+)?)?(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)\b", stripped)
        return m.group(1) if m else None
    return None


def _match_func_header(lang, stripped, current_class):
    if lang == "c_cpp":
        m = re.match(
            r"^(?:template\s*<[^>]*>\s*)?(?:(?:inline|static|virtual|explicit|constexpr|extern)\s+)*(?:[A-Za-z_][\w:*&<>\s]*?\s+)?(?:([A-Za-z_]\w*)::)?([A-Za-z_~]\w*)\s*\(([^;]*)\)\s*(?:const\b|noexcept\b|override\b|final\b|\s)*(?::[^{;]*)?(?:\{|$)",
            stripped,
        )
        if not m:
            return None
        cls_prefix, name, params = m.group(1), m.group(2), m.group(3)
        if name in _CONTROL_KEYWORDS or stripped.endswith(";"):
            return None
        cls = cls_prefix or current_class
        owner = f"{cls}.{name}" if cls else name
        is_ctor = bool(cls and (name == cls or name == f"~{cls}"))
        cb_params, ptr_params = _extract_param_roles(lang, params)
        return {"owner": owner, "is_ctor": is_ctor, "receiver": "", "cb_params": cb_params, "ptr_params": ptr_params}
    if lang == "java":
        if not current_class or stripped.endswith(";"):
            return None
        m = re.match(
            r"^(?:(?:public|private|protected|static|final|synchronized|abstract|native|default)\s+)*(?:<[^>]+>\s+)?(?:[A-Za-z_][\w.<>\[\],\s]*?\s+)?([A-Za-z_]\w*)\s*\(([^)]*)\)\s*(?:throws\s+[^{;]+)?(?:\{|$)",
            stripped,
        )
        if not m:
            return None
        name, params = m.group(1), m.group(2)
        if name in _CONTROL_KEYWORDS:
            return None
        owner = f"{current_class}.{name}"
        is_ctor = name == current_class
        cb_params, ptr_params = _extract_param_roles(lang, params)
        return {"owner": owner, "is_ctor": is_ctor, "receiver": "", "cb_params": cb_params, "ptr_params": ptr_params}
    if lang == "js_ts":
        m_fn = re.match(r"^(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)\s*(?:<[^>]*>)?\s*\((.*)\)\s*(?::\s*[^{;]+)?\s*(?:\{|$)", stripped)
        if m_fn:
            name, params = m_fn.group(1), m_fn.group(2)
            cb_params, ptr_params = _extract_param_roles(lang, params)
            return {"owner": name, "is_ctor": False, "receiver": "", "cb_params": cb_params, "ptr_params": ptr_params}
        m_arrow = re.match(r"^(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*(?:async\s+)?\((.*)\)\s*(?::[^=]+)?=>\s*\{", stripped)
        if m_arrow:
            name, params = m_arrow.group(1), m_arrow.group(2)
            cb_params, ptr_params = _extract_param_roles(lang, params)
            return {"owner": name, "is_ctor": False, "receiver": "", "cb_params": cb_params, "ptr_params": ptr_params}
        if current_class:
            m_method = re.match(
                r"^(?:(?:public|private|protected|static|async|override|readonly|get|set)\s+)*([A-Za-z_$][\w$]*)\s*(?:<[^>]*>)?\s*\((.*)\)(?:\s*:\s*[^{;]+)?\s*(?:\{|$)",
                stripped,
            )
            if m_method and m_method.group(1) not in _CONTROL_KEYWORDS and not stripped.endswith(";"):
                name, params = m_method.group(1), m_method.group(2)
                cb_params, ptr_params = _extract_param_roles(lang, params)
                return {"owner": f"{current_class}.{name}", "is_ctor": name == "constructor", "receiver": "", "cb_params": cb_params, "ptr_params": ptr_params}
        return None
    if lang == "go":
        m_recv = re.match(r"^func\s*\(\s*([A-Za-z_]\w*)\s+\*?([A-Za-z_]\w*)\s*\)\s*([A-Za-z_]\w*)\s*\(([^)]*)\)", stripped)
        if m_recv:
            recv, typ, name, params = m_recv.group(1), m_recv.group(2), m_recv.group(3), m_recv.group(4)
            cb_params, ptr_params = _extract_param_roles(lang, params)
            return {"owner": f"{typ}.{name}", "is_ctor": False, "receiver": recv, "cb_params": cb_params, "ptr_params": ptr_params}
        m_free = re.match(r"^func\s+([A-Za-z_]\w*)\s*(?:\[[^\]]+\])?\s*\(([^)]*)\)", stripped)
        if m_free:
            name, params = m_free.group(1), m_free.group(2)
            cb_params, ptr_params = _extract_param_roles(lang, params)
            return {"owner": name, "is_ctor": False, "receiver": "", "cb_params": cb_params, "ptr_params": ptr_params}
    return None


_SENTINEL_PATTERNS = {
    "c_cpp": r"\b(?:[A-Z0-9_]*_)?(?:UNSET|SENTINEL|DEFAULT_UNSET|NO_VALUE|NONE_VALUE|INVALID_[A-Z0-9_]+)\b|\bstd::nullopt\b|\.has_value\s*\(",
    "java": r"\bOptional\.empty\s*\(|\.(?:isPresent|isEmpty|orElse|orElseGet)\s*\(|\b(?:[A-Z0-9_]*_)?(?:UNSET|SENTINEL|DEFAULT_SENTINEL)\b",
    "js_ts": r"\bSymbol\s*\(|(?:===|!==|==|!=)\s*undefined\b|\?\?|\b(?:[A-Z0-9_]*_)?(?:UNSET|SENTINEL)\b",
    "go": r"\b(?:[A-Za-z_]\w*(?:Unset|Sentinel)|UNSET|SENTINEL)\b|\b(?!err\b)[A-Za-z_]\w*\.[A-Za-z_]\w*\s*[!=]=\s*nil\b",
}
_CB_MEMBER_PATTERNS = {
    "c_cpp": r"\(\s*\*\s*[A-Za-z_]\w*(?:(?:->|\.)[A-Za-z_]\w*)*\s*\)\s*\(|(?:->|\.)\s*(?:callback|handler|listener|hook|sink|observer|fn|cb|\w+(?:_callback|_handler|_listener|_hook|_sink|Callback|Handler|Listener|Hook|Sink)|on_[a-z]\w*|on[A-Z]\w*)\s*\(|\b(?:signal|sigaction)\s*\(",
    "java": r"\b[A-Za-z_]\w*(?:Callback|Handler|Listener|Hook|Sink|Observer)\s*\.\s*(?:accept|apply|run|call|invoke|handle|emit|send|notify|on[A-Z]\w*)\s*\(",
    "js_ts": r"(?:\bthis|[A-Za-z_$][\w$]*)\s*(?:\?\.)?\.\s*(?:callback|handler|listener|hook|sink|observer|fn|\w+(?:_callback|_handler|_hook|_sink|Callback|Handler|Listener|Hook|Sink|Observer)|on[A-Z]\w*)\s*(?:\?\.)?\(",
    "go": r"\b[A-Za-z_]\w*\s*\.\s*(?:callback|handler|listener|hook|sink|observer|fn|Callback|Handler|Listener|Hook|Sink|Observer|\w+(?:Callback|Handler|Listener|Hook|Sink|Observer)|On[A-Z]\w*)\s*\(",
}
_CB_PARAM_CALL_FMT = {
    "c_cpp": r"(?<![.\w>])\b{p}\s*\(",
    "java": r"\b{p}\s*\.\s*(?:accept|apply|run|call|invoke|handle|emit|send|notify|test|get|on[A-Z]\w*)\s*\(",
    "js_ts": r"(?<![.\w$])\b{p}\s*(?:\?\.)?\(",
    "go": r"(?<![.\w])\b{p}\s*\(",
}


def _scan_structured_brace_hazards(lang, text, masked, record):
    lines = physical_source_lines(masked)
    c_static_vars, go_pkg_vars, java_class_fields = _prescan_declarations(lang, lines)
    scopes = []
    depth = 0
    pending_scope = None
    recent_try_state = None

    def current_scope(kind):
        for item in reversed(scopes):
            if item["kind"] == kind:
                return item
        return None

    def mark_state_or_cb():
        for item in scopes:
            if item["kind"] in {"func", "try", "catch", "finally"}:
                item["has_state_or_cb"] = True

    def pop_scopes_above(target_depth):
        nonlocal recent_try_state
        while scopes and scopes[-1]["depth"] > target_depth:
            popped = scopes.pop()
            if popped["kind"] == "try":
                recent_try_state = (popped["depth"], popped["has_state_or_cb"])
            elif popped["kind"] in {"catch", "finally"}:
                if popped.get("try_had_state_or_cb") or popped["has_state_or_cb"]:
                    record(
                        popped["header_line"],
                        "exception-side-effect",
                        popped["header_expr"],
                        "Exception path around stateful or callback operations; verify which prior state writes remain committed, whether retries stop when an entry is removed, and whether the exception propagates.",
                        popped["owner"],
                    )
            elif popped["kind"] == "func" and popped["has_state_or_cb"]:
                for d_line, d_expr, d_owner in popped.get("defer_lines", []):
                    record(
                        d_line,
                        "exception-side-effect",
                        d_expr,
                        "Deferred cleanup or error path around stateful or callback operations; verify which prior state writes remain committed and whether cleanup runs on all exit paths.",
                        d_owner,
                    )

    for number, raw_line in enumerate(lines, 1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        first_code_idx = 0
        while first_code_idx < len(raw_line) and raw_line[first_code_idx] in " \t}":
            first_code_idx += 1
        leading_closes = raw_line[:first_code_idx].count("}")
        if leading_closes:
            depth = max(0, depth - leading_closes)
            pop_scopes_above(depth)

        code_tail = raw_line[first_code_idx:].strip()
        rest_opens = raw_line[first_code_idx:].count("{")
        rest_closes = raw_line[first_code_idx:].count("}")

        if pending_scope and rest_opens == 0 and ";" in code_tail:
            pending_scope = None

        cls_scope = current_scope("class")
        func_scope = current_scope("func")
        cls_name = cls_scope["name"] if cls_scope else ""

        new_scope = None
        if code_tail:
            if lang in {"c_cpp", "java", "js_ts"} and re.match(r"^(?:\}\s*)?try\b", code_tail):
                new_scope = {"kind": "try", "has_state_or_cb": False}
            elif lang in {"c_cpp", "java", "js_ts"} and re.match(r"^(?:\}\s*)?catch\b", code_tail):
                new_scope = {"kind": "catch", "has_state_or_cb": False, "try_had_state_or_cb": False, "header_line": number, "header_expr": _norm_hazard_expr(code_tail), "owner": func_scope["owner"] if func_scope else cls_name}
            elif lang in {"java", "js_ts"} and re.match(r"^(?:\}\s*)?finally\b", code_tail):
                new_scope = {"kind": "finally", "has_state_or_cb": False, "try_had_state_or_cb": False, "header_line": number, "header_expr": _norm_hazard_expr(code_tail), "owner": func_scope["owner"] if func_scope else cls_name}
            elif cls_hit := _match_class_header(lang, code_tail):
                new_scope = {"kind": "class", "name": cls_hit}
            elif not func_scope and (fn_hit := _match_func_header(lang, code_tail, cls_name)):
                new_scope = {"kind": "func", **fn_hit, "has_state_or_cb": False, "defer_lines": []}
            if new_scope is not None:
                pending_scope = new_scope

        if rest_opens > 0:
            depth += rest_opens
            if pending_scope is not None:
                pending_scope["depth"] = depth - rest_opens + 1
                if pending_scope["kind"] in {"catch", "finally"}:
                    if recent_try_state and recent_try_state[0] == pending_scope["depth"]:
                        pending_scope["try_had_state_or_cb"] = recent_try_state[1]
                    recent_try_state = None
                else:
                    recent_try_state = None
                scopes.append(pending_scope)
                pending_scope = None
            else:
                recent_try_state = None

        func_scope = current_scope("func")
        cls_scope = current_scope("class")
        owner = func_scope["owner"] if func_scope else (cls_scope["name"] if cls_scope else "")
        expr = _norm_hazard_expr(code_tail or stripped)

        if func_scope and not func_scope["is_ctor"]:
            is_state_mut = False
            mut_prompt = "Instance or module state write; verify ordering relative to input validation, callbacks, and raised exceptions."
            if lang == "c_cpp":
                if re.search(r"(?:->|\bthis\s*->\s*|\bself\s*->\s*)[A-Za-z_]\w*(?:\[[^\]]*\])?\s*(?:[+\-*/%&|^]?=(?!=)|\+\+|--)", code_tail):
                    is_state_mut = True
                elif c_static_vars and any(
                    re.search(rf"\b{re.escape(var)}\b(?:\s*\[[^\]]*\])?\s*(?:[+\-*/%&|^]?=(?!=)|\+\+|--)", code_tail)
                    for var in c_static_vars
                ):
                    is_state_mut = True
                elif re.search(r"(?:->|\.)\s*(?:push_back|emplace_back|insert|erase|pop_back|clear|assign|resize|swap)\s*\(", code_tail):
                    is_state_mut = True
                    mut_prompt = "Container mutation on state; verify duplicate, removal, and iterator invalidation behavior."
                elif re.search(r"\b(?:memcpy|memmove|memset)\s*\(", code_tail):
                    is_state_mut = True
            elif lang == "java":
                cls_info = java_class_fields.get(cls_scope["name"], {"all": set(), "non_final": set()}) if cls_scope else {"all": set(), "non_final": set()}
                if re.search(r"\bthis\.[A-Za-z_]\w*(?:\[[^\]]*\])?\s*(?:[+\-*/%&|^]?=(?!=)|\+\+|--)", code_tail):
                    is_state_mut = True
                elif cls_info["non_final"] and any(
                    re.search(rf"(?<!\.)\b{re.escape(fld)}\b(?:\s*\[[^\]]*\])?\s*(?:[+\-*/%&|^]?=(?!=)|\+\+|--)", code_tail)
                    and not re.match(r"^(?:[A-Za-z_][\w.<>\[\]]*\s+)+" + re.escape(fld) + r"\b", code_tail)
                    for fld in cls_info["non_final"]
                ):
                    is_state_mut = True
                elif re.search(r"\bthis\.[A-Za-z_]\w*\.(?:add|addAll|put|putIfAbsent|putAll|remove|removeIf|clear|set|replace|compute|computeIfAbsent|computeIfPresent|merge|offer|poll|push|pop)\s*\(", code_tail):
                    is_state_mut = True
                    mut_prompt = "Instance collection or map mutation; verify duplicate, overwrite, and absent-key behavior."
                elif cls_info["all"] and any(
                    re.search(rf"\b{re.escape(fld)}\.(?:add|addAll|put|putIfAbsent|putAll|remove|removeIf|clear|set|replace|compute|computeIfAbsent|computeIfPresent|merge|offer|poll|push|pop)\s*\(", code_tail)
                    for fld in cls_info["all"]
                ):
                    is_state_mut = True
                    mut_prompt = "Instance collection or map mutation; verify duplicate, overwrite, and absent-key behavior."
            elif lang == "js_ts":
                if re.search(r"\bthis\.[A-Za-z_$][\w$]*(?:\[[^\]]*\])?\s*(?:[+\-*/%&|^]?=(?!=)|\+\+|--)|\bdelete\s+this\.[A-Za-z_$][\w$]*", code_tail):
                    is_state_mut = True
                elif re.search(r"\bthis\.[A-Za-z_$][\w$]*\.(?:push|unshift|pop|shift|splice|sort|reverse|set|delete|clear|add)\s*\(", code_tail):
                    is_state_mut = True
                    mut_prompt = "Instance collection or map mutation; verify duplicate, overwrite, and iteration ordering."
            elif lang == "go":
                recv = func_scope["receiver"]
                if recv and (
                    re.search(rf"\b{re.escape(recv)}\.[A-Za-z_]\w*(?:\[[^\]]*\])?\s*(?:[+\-*/%&|^]?=(?!=)|\+\+|--)", code_tail)
                    or re.search(rf"\bappend\s*\(\s*{re.escape(recv)}\.[A-Za-z_]\w*\s*,", code_tail)
                    or re.search(rf"\bdelete\s*\(\s*{re.escape(recv)}\.[A-Za-z_]\w*\s*,", code_tail)
                ):
                    is_state_mut = True
                elif go_pkg_vars and any(
                    re.search(rf"\b{re.escape(var)}\b(?:\[[^\]]*\])?\s*(?:[+\-*/%&|^]?=(?!=)|\+\+|--)", code_tail)
                    or re.search(rf"\b(?:append|delete)\s*\(\s*{re.escape(var)}\b", code_tail)
                    for var in go_pkg_vars
                ):
                    is_state_mut = True
            if is_state_mut:
                record(number, "state-mutation", expr, mut_prompt, owner)
                mark_state_or_cb()

        if func_scope:
            cb_fmt = _CB_PARAM_CALL_FMT[lang]
            if re.search(_CB_MEMBER_PATTERNS[lang], code_tail) or (
                func_scope["cb_params"] and any(re.search(cb_fmt.format(p=re.escape(p)), code_tail) for p in func_scope["cb_params"])
            ):
                record(number, "callback-or-reentrancy", expr, "External or registered callable invocation; verify reentrant state changes (such as self-unregister during callback), snapshot versus live iteration, and retry conditions.", owner)
                mark_state_or_cb()

            if lang == "c_cpp" and func_scope["has_state_or_cb"] and re.search(r"\bgoto\s+(?:err|error|fail|cleanup|out)\w*\b", code_tail):
                record(number, "exception-side-effect", expr, "Error-exit jump after stateful or callback operations; verify which prior state writes remain committed or rolled back on cleanup.", owner)
            elif lang == "go":
                if re.search(r"\brecover\s*\(", code_tail):
                    record(number, "exception-side-effect", expr, "Panic recovery path; verify which prior state writes remain committed and whether the error is surfaced.", owner)
                elif re.match(r"^defer\b", code_tail):
                    func_scope["defer_lines"].append((number, expr, owner))
                elif func_scope["has_state_or_cb"] and re.search(r"\bif\s+err\s*!=\s*nil\b", code_tail):
                    record(number, "exception-side-effect", expr, "Error path after stateful or callback operations; verify which prior state writes remain committed and whether retries or rollbacks occur.", owner)

        if re.search(_SENTINEL_PATTERNS[lang], code_tail) or (
            lang == "go" and func_scope and func_scope["ptr_params"]
            and any(re.search(rf"(?<![.\w])\b{re.escape(p)}\s*[!=]=\s*nil\b", code_tail) for p in func_scope["ptr_params"])
        ):
            record(number, "default-sentinel", expr, "Sentinel or explicit-omission check; verify how omitted arguments differ from explicit null/zero/empty values when defaults apply.", owner)

        if rest_closes:
            depth = max(0, depth - rest_closes)
            pop_scopes_above(depth)

    pop_scopes_above(0)


def decision_hazards_for_source(path, text, source_sha256):
    """Surface deterministic state-mutation, reentrancy, exception and sentinel clues."""
    hazards = []
    seen = set()

    def record(line, kind, expression, prompt, owner=""):
        key = (line, kind, expression)
        if key in seen:
            return
        seen.add(key)
        hazards.append({
            "id": "HAZ-" + digest(dump([path, owner, kind, line, expression]).encode())[:20],
            "path": path,
            "reference": f"{path}:L{line}",
            "line": line,
            "owner": owner,
            "kind": kind,
            "expression": expression,
            "prompt": prompt,
            "source_sha256": source_sha256,
        })

    if Path(path).suffix == ".py":
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return []

        class HazardVisitor(ast.NodeVisitor):
            def __init__(self):
                self.owner = []
                self.class_stack = []
                self.param_stack = []
                self.func_nodes = []

            def _current_owner(self):
                return ".".join(self.owner)

            def _current_methods(self):
                return self.class_stack[-1] if self.class_stack else set()

            def _current_params(self):
                return self.param_stack[-1] if self.param_stack else set()

            def _has_membership_guard(self, attr_name):
                if not self.func_nodes or not attr_name:
                    return False
                for node in ast.walk(self.func_nodes[-1]):
                    if isinstance(node, ast.Compare) and any(isinstance(op, (ast.In, ast.NotIn, ast.Eq, ast.NotEq)) for op in node.ops):
                        for sub in ast.walk(node):
                            if _self_attr_name(sub) == attr_name:
                                return True
                return False

            def visit_ClassDef(self, node):
                methods = {item.name for item in node.body if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))}
                self.owner.append(node.name)
                self.class_stack.append(methods)
                self.generic_visit(node)
                self.class_stack.pop()
                self.owner.pop()

            def visit_FunctionDef(self, node):
                params = {
                    arg.arg
                    for arg in (*getattr(node.args, "posonlyargs", ()), *node.args.args, *node.args.kwonlyargs)
                    if arg.arg not in {"self", "cls"}
                }
                if node.args.vararg and node.args.vararg.arg not in {"self", "cls"}:
                    params.add(node.args.vararg.arg)
                if node.args.kwarg and node.args.kwarg.arg not in {"self", "cls"}:
                    params.add(node.args.kwarg.arg)
                self.owner.append(node.name)
                self.param_stack.append(params)
                self.func_nodes.append(node)
                self.generic_visit(node)
                self.func_nodes.pop()
                self.param_stack.pop()
                self.owner.pop()

            visit_AsyncFunctionDef = visit_FunctionDef

            def visit_Assign(self, node):
                if (isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name)
                        and node.value.func.id == "object" and not node.value.args and not node.value.keywords):
                    record(
                        node.lineno,
                        "default-sentinel",
                        ast.unparse(node),
                        "Sentinel identity check; verify how omitted arguments differ from explicit None and explicit values when defaults later change.",
                        self._current_owner(),
                    )
                if self.func_nodes and not self._current_owner().endswith(".__init__") and _targets_self_state(node):
                    record(
                        node.lineno,
                        "state-mutation",
                        ast.unparse(node),
                        "Instance state write; verify ordering relative to input validation, callbacks, and raised exceptions.",
                        self._current_owner(),
                    )
                self.generic_visit(node)

            def visit_AnnAssign(self, node):
                if self.func_nodes and not self._current_owner().endswith(".__init__") and _targets_self_state(node):
                    record(
                        node.lineno,
                        "state-mutation",
                        ast.unparse(node),
                        "Instance state write; verify ordering relative to input validation, callbacks, and raised exceptions.",
                        self._current_owner(),
                    )
                self.generic_visit(node)

            def visit_AugAssign(self, node):
                if self.func_nodes and not self._current_owner().endswith(".__init__") and _targets_self_state(node):
                    record(
                        node.lineno,
                        "state-mutation",
                        ast.unparse(node),
                        "Instance state write; verify ordering relative to input validation, callbacks, and raised exceptions.",
                        self._current_owner(),
                    )
                self.generic_visit(node)

            def visit_Delete(self, node):
                if self.func_nodes and not self._current_owner().endswith(".__init__") and _targets_self_state(node):
                    record(
                        node.lineno,
                        "state-mutation",
                        ast.unparse(node),
                        "Instance state write; verify ordering relative to input validation, callbacks, and raised exceptions.",
                        self._current_owner(),
                    )
                self.generic_visit(node)

            def visit_Compare(self, node):
                if any(isinstance(op, (ast.Is, ast.IsNot)) for op in node.ops):
                    operands = [node.left, *node.comparators]
                    if any(isinstance(op, ast.Name) and op.id not in {"None", "True", "False"} for op in operands):
                        record(
                            node.lineno,
                            "default-sentinel",
                            ast.unparse(node),
                            "Sentinel identity check; verify how omitted arguments differ from explicit None and explicit values when defaults later change.",
                            self._current_owner(),
                        )
                self.generic_visit(node)

            def visit_Call(self, node):
                owner = self._current_owner()
                if (self.func_nodes and not owner.endswith(".__init__")
                        and isinstance(node.func, ast.Attribute) and node.func.attr in _MUTATING_COLLECTION_METHODS
                        and _is_self_attr_or_subscript(node.func.value)):
                    method = node.func.attr
                    attr_name = _self_attr_name(node.func.value)
                    if method in {"append", "extend", "insert"}:
                        prompt = ("Guarded collection insertion on instance state; verify duplicate versus distinct entry behavior."
                                  if self._has_membership_guard(attr_name)
                                  else "Unconditional collection append on instance state; verify duplicate registration/insertion cardinality and dispatch ordering.")
                    elif method in {"remove", "pop", "discard", "clear"}:
                        prompt = "Instance collection removal/reset; verify absent-key return value and effect on in-progress iteration."
                    else:
                        prompt = "Instance mapping mutation; verify overwrite precedence and existing-key preservation."
                    record(node.lineno, "state-mutation", ast.unparse(node), prompt, owner)
                if self.func_nodes and _is_callback_call(node, self._current_params(), self._current_methods()):
                    record(
                        node.lineno,
                        "callback-or-reentrancy",
                        ast.unparse(node),
                        "External or registered callable invocation; verify reentrant state changes (such as self-unregister during callback), snapshot versus live iteration, and retry conditions.",
                        owner,
                    )
                self.generic_visit(node)

            def visit_Try(self, node):
                params = self._current_params()
                methods = self._current_methods()
                has_state_or_cb = any(
                    _targets_self_state(sub) or _is_callback_call(sub, params, methods)
                    for branch in (*node.body, *node.handlers, *node.finalbody)
                    for sub in ast.walk(branch)
                )
                if has_state_or_cb:
                    for handler in node.handlers:
                        expr = "except " + (ast.unparse(handler.type) if handler.type else "Exception")
                        record(
                            handler.lineno,
                            "exception-side-effect",
                            expr,
                            "Exception path around stateful or callback operations; verify which prior state writes remain committed, whether retries stop when an entry is removed, and whether the exception propagates.",
                            self._current_owner(),
                        )
                self.generic_visit(node)

        HazardVisitor().visit(tree)
    else:
        lang = _hazard_language_for_suffix(Path(path).suffix)
        if lang in {"c_cpp", "java", "js_ts", "go"}:
            masked = assertion_code_mask(text, Path(path).suffix.lower()) or ""
            _scan_structured_brace_hazards(lang, text, masked, record)

    hazards.sort(key=lambda item: (item["line"], item["kind"], item["expression"]))
    return hazards


def discovery_scan(root, p, paths=None):
    """Produce source-only candidates, without reading the author's Spec or inventory."""
    all_sources = capability_sources(root, p)
    sources = all_sources if paths is None else {name: all_sources[name] for name in paths if name in all_sources}
    candidates, imports, limitations, hazards = [], [], [], []
    for path in sorted(sources):
        content = safe(root, path).read_bytes()
        if digest(content) != sources[path]:
            limitations.append({"path": path, "reason": "Source changed during scan; rerun before reviewing clues."})
            continue
        text = content.decode("utf-8", errors="replace")
        hazards.extend(decision_hazards_for_source(path, text, sources[path]))
        counts = {}
        def add(kind, line, expression, owner=""):
            key = dump([path, owner, kind, expression])
            counts[key] = counts.get(key, 0) + 1
            candidates.append({"id": "SRC-" + digest((key + str(counts[key])).encode())[:20],
                               "path": path, "reference": f"{path}:L{line}", "kind": kind,
                               "owner": owner, "expression": expression, "source_sha256": sources[path]})
        if Path(path).suffix == ".py":
            try:
                tree = ast.parse(text)
            except SyntaxError as exc:
                limitations.append({"path": path, "reason": "Python parse failed: " + str(exc)})
                continue
            class Visitor(ast.NodeVisitor):
                def __init__(self): self.owner = []
                def visit_FunctionDef(self, node):
                    self.owner.append(node.name)
                    add("entry", node.lineno, node.name, ".".join(self.owner))
                    self.generic_visit(node)
                    self.owner.pop()
                visit_AsyncFunctionDef = visit_FunctionDef
                def visit_ClassDef(self, node):
                    self.owner.append(node.name); self.generic_visit(node); self.owner.pop()
                def visit_If(self, node):
                    for outcome in ("true", "false"):
                        add("condition-" + outcome, node.lineno, ast.unparse(node.test), ".".join(self.owner))
                    self.generic_visit(node)
                def visit_Return(self, node):
                    expression = ast.unparse(node.value) if node.value else "None"
                    if isinstance(node.value, (ast.Compare, ast.BoolOp)):
                        for outcome in ("true", "false"):
                            add("return-" + outcome, node.lineno, expression, ".".join(self.owner))
                    else:
                        add("return", node.lineno, expression, ".".join(self.owner))
                    self.generic_visit(node)
                def visit_Raise(self, node):
                    add("exception", node.lineno, ast.unparse(node), ".".join(self.owner)); self.generic_visit(node)
                def visit_Import(self, node):
                    for alias in node.names: imports.append({"consumer": path, "module": alias.name, "reference": f"{path}:L{node.lineno}"})
                def visit_ImportFrom(self, node):
                    module = node.module or ""
                    if node.level:
                        parent = Path(path).parent
                        for _ in range(node.level - 1): parent = parent.parent
                        module = (parent.as_posix().replace("/", ".").strip(".") + "." + module).strip(".")
                    imports.append({"consumer": path, "module": module, "reference": f"{path}:L{node.lineno}"})
            Visitor().visit(tree)
        else:
            suffix = Path(path).suffix.lower()
            masked = assertion_code_mask(text, suffix)
            lang = _hazard_language_for_suffix(suffix)
            if lang in {"c_cpp", "java", "js_ts", "go"}:
                limitations.append({"path": path, "reason": "Lexical candidates and structured lexical decision_hazards only; inspect runtime enablement, dynamic dispatch and omitted constructs independently."})
            else:
                limitations.append({"path": path, "reason": "Lexical candidates only; structured decision_hazards are not implemented for this language — inspect runtime enablement, dynamic dispatch and omitted constructs independently."})
            for number, line in enumerate(physical_source_lines(masked or ""), 1):
                if re.search(r"\b(?:if|switch|case|return|throw|catch|register\w*|subscribe\w*|signal)\b", line):
                    add("lexical-path", number, line.strip())
                if re.search(r"^\s*#\s*(?:if|ifdef|ifndef|elif)\b", line):
                    add("build-selection", number, line.strip())
                if re.search(r"\b\w*(?:register|subscribe|publish|callback|handler|thread|executor|timer|schedule|audit|metric|migrat)\w*\s*\(", line, re.I):
                    add("registration-or-effect", number, line.strip())
                if re.search(r"^\s*#\s*define\b|\bstatic\s+final\b|\b(?:const|constexpr)\b.*=", line):
                    add("definition-needs-consumer", number, line.strip())
        if not any(item["path"] == path for item in candidates):
            add("source-review", 1, "Inspect observable effects/configuration and justify exclusions")
    modules = {str(Path(path).with_suffix("")).replace("/", "."): path for path in all_sources if path.endswith(".py")}
    edges = [{**item, "producer": modules[item["module"]], "kind": "import-candidate"}
             for item in imports if item["module"] in modules and modules[item["module"]] != item["consumer"]]
    return {"schema_version": 1, "status": "PENDING", "sources": sources, "candidates": candidates,
            "edges": edges, "limitations": limitations, "scope_findings": source_scope_findings(root, p),
            "decision_hazards": hazards,
            "meaning": "Source-only review candidates, not exhaustive behavior discovery or a verified call graph."}


def discovery_page(root, p, source, offset, limit, expected_index_sha256=None):
    """Page one stable source-only index; no review authority or unbounded clue expressions."""
    if offset < 0 or not 1 <= limit <= 256:
        raise KitError("Discovery page needs offset >= 0 and limit 1..256")
    scan = discovery_scan(root, p, [source])
    if source not in scan["sources"]:
        raise KitError("Discovery source must be a current production input")
    cues = sorted((source_review_cue(cue) for cue in scan["candidates"] + scan["decision_hazards"]),
                  key=lambda cue: (cue["line"], cue["id"]))
    production = capability_sources(root, p)
    if production.get(source) != scan["sources"][source]:
        raise KitError("Discovery source changed between clue and dependency scans; restart at offset 0")
    edges, limitations, _ = source_review_dependency_index(root, production, [source])
    relevant = [e for e in edges if e["consumer"] == source or source in e["candidate_producers"]]
    for path in sorted({source} | {path for edge in relevant for path in [edge["consumer"], *edge["candidate_producers"]]}):
        if not safe(root, path).is_file() or digest(safe(root, path).read_bytes()) != production.get(path):
            raise KitError("Discovery source or dependency changed during page assembly; restart at offset 0")
    for edge in relevant:
        cues.append({"id": edge["id"], "kind": "cross-source-edge", "path": source, "edge": edge})
    identity = digest(dump([scan["sources"], cues, scan["limitations"], limitations]).encode())
    if (offset and not expected_index_sha256) or (expected_index_sha256 and identity != expected_index_sha256):
        raise KitError("Discovery index changed or continuation lacks expected index SHA; restart at offset 0")
    end = offset + limit
    return {"schema_version": 1, "status": "PENDING", "source": source, "source_sha256": scan["sources"][source],
            "index_sha256": identity, "cues": cues[offset:end], "total": len(cues), "offset": offset,
            "next_offset": end if end < len(cues) else None, "cross_source_edge_count": len(relevant),
            "limitations": scan["limitations"] + limitations, "meaning": "Source-only navigation, not semantic coverage or a discovery review receipt."}


def source_slice_path(root, p, source):
    path = safe(root, source)
    if (repository_path(source).as_posix() != source or excluded(source, p) or not is_behavior(source, p)
            or not any(under(source, prefix) for prefix in p["source_paths"])
            or any(under(source, prefix) for prefix in p["test_paths"]) or not path.is_file()):
        raise KitError("Source slice must name a current production input")
    if not isinstance(root, LegacyFingerprintTree):
        listing = git(root, "ls-files", "-co", "--exclude-standard", "-z", "--", ":(literal)" + source, optional=True)
        if listing is None and git(root, "rev-parse", "--is-inside-work-tree", optional=True):
            raise KitError("Could not establish Git visibility for source slice")
        if listing is not None and source.encode("utf-8") not in listing.split(b"\0"):
            raise KitError("Source slice must name a Git-visible production input")
    return path


def source_slice_branches(source, text, start, end):
    """Pair syntactic alternatives without claiming dynamic reachability."""
    rows = []
    limitations = []
    if source.endswith(".py") and len(text.encode("utf-8")) <= 262144:
        try:
            tree = ast.parse(text)
        except (SyntaxError, RecursionError):
            tree = None
            limitations.append("Python AST unavailable; inspect source directly.")
        if tree is not None:
            for owner in ast.walk(tree):
                for label, statements in ast.iter_fields(owner):
                    if not isinstance(statements, list) or not all(isinstance(stmt, ast.stmt) for stmt in statements):
                        continue
                    for index, stmt in enumerate(statements):
                        if not isinstance(stmt, ast.If) or not start <= stmt.lineno <= end:
                            continue
                        def span(block):
                            return [block[0].lineno, block[-1].end_lineno] if block else None
                        guard = ast.get_source_segment(text, stmt.test) or ast.unparse(stmt.test)
                        rows.append({"kind": "python-guard-pair", "line": stmt.lineno,
                                     "guard": work_packet_text(guard, 256),
                                     "true_body": span(stmt.body), "false_body": span(stmt.orelse),
                                     "following_in_same_block": span(statements[index+1:index+2]),
                                     "meaning": "Syntactic ranges only; trace both alternatives, returns, raises, calls and effects, then record distinct reachable cases."})
    else:
        limitations.append("Lexical branch clues only; trace braces, build selection, callers and effects manually.")
    # These are strictly local textual navigation cues, not inferred branch outcomes.
    physical = physical_source_lines(text)
    for number in range(start, end + 1):
        line = physical[number-1]
        if re.search(r"\b(?:if|else|switch|case|return|raise|throw|catch|except|finally|for|while)\b", line):
            rows.append({"kind": "lexical-control", "line": number, "expression": work_packet_text(line, 256)})
    return sorted(rows, key=lambda row: (row["line"], row["kind"])), limitations


def baseline_source_slice(root, p, source, start=1, lines=80, expected_sha256=None):
    """Contiguous source-first walkthrough; no full-inventory rescan per page."""
    if start < 1 or not 1 <= lines <= 200:
        raise KitError("Source slice needs start >= 1 and lines 1..200")
    path = source_slice_path(root, p, source)
    data = path.read_bytes()
    identity = digest(data)
    if (start > 1 and not expected_sha256) or (expected_sha256 and identity != expected_sha256):
        raise KitError("Source changed or continuation lacks SHA; restart from line 1")
    try:
        if b"\0" in data: raise ValueError("binary")
        text = data.decode("utf-8")
    except (UnicodeDecodeError, ValueError):
        raise KitError("Source is not UTF-8; inspect with the appropriate local encoding")
    rows = physical_source_lines(text)
    if start > max(1, len(rows)):
        raise KitError("Source slice starts beyond EOF")
    selected = []
    budget = 32768
    for line in rows[start - 1:start - 1 + lines]:
        size = len(json.dumps(line, ensure_ascii=True).encode("utf-8")) + 64
        if size > budget:
            break
        selected.append(line)
        budget -= size
    end = start + len(selected) - 1
    hints, limitations = source_slice_branches(source, text, start, end)
    if digest(source_slice_path(root, p, source).read_bytes()) != identity:
        raise KitError("Source changed while assembling slice; restart from line 1")
    blocked = not selected and start <= len(rows)
    return {"status": "PENDING", "source": source, "source_sha256": identity,
            "start": start, "end": end, "total_lines": len(rows),
            "lines": [{"line": start + i, "text": value} for i, value in enumerate(selected)],
            "next_start": end + 1 if end < len(rows) and not blocked else None,
            "oversized_line": start if blocked else None,
            "decision_hints": hints[:64], "unshown_hint_count": max(0, len(hints) - 64),
            "limitations": limitations,
            "meaning": "Contiguous authoring context, not a review receipt. Compare each reachable guard and alternative; trace call/return and state changes before extracting a concrete case. If a line exceeds budget inspect it directly."}


def baseline_case_drafts(root, p, capability, offset=0, limit=32, expected_index_sha256=None):
    """Losslessly expose recorded source stimuli/outcomes as editable Scenario candidates."""
    if offset < 0 or not 1 <= limit <= 64:
        raise KitError("Case drafts need offset >= 0 and limit 1..64")
    record = read_json(safe(root, ".ai/capability-coverage-review.json"), {})
    # Require the same current reviewed map authority as frozen reader questions.
    questions = {q["id"]: q for q in readback_source_questions(root, p)}
    if not record:
        raise KitError("Record the current capability map before drafting cases")
    raw = safe(root, record["document"]).read_bytes()
    identity = digest(raw)
    index_identity = digest(dump([record, capability]).encode())
    if (identity != record.get("sha256") or (offset and not expected_index_sha256)
            or (expected_index_sha256 and expected_index_sha256 != index_identity)):
        raise KitError("Case draft map changed or continuation lacks SHA; restart at offset 0")
    items = json.loads(raw)["capabilities"]
    item = next((row for row in items if row["id"] == capability), None)
    if item is None:
        raise KitError("Unknown capability ID")
    def literal(value):
        # JSON strings keep explicit null/false/zero, empty and whitespace fields.
        # A backtick in an input cannot close the enclosing Markdown code span.
        return json.dumps(value, ensure_ascii=True, sort_keys=True).replace(chr(96), r"\u0060")
    result = []
    cases = item.get("source_cases", [])
    budget = 32768
    for case in cases[offset:offset+limit]:
        qid = "source-" + digest(dump([capability, case["id"]]).encode())[:24]
        question = questions[qid]
        fields = question.get("outcome_fields")
        if not fields:
            row = {"id": case["id"], "question": qid, "status": "SEMANTIC_REVIEW_REQUIRED",
                   "reason": "Legacy case: inspect this recorded map case and separate observable fields before drafting."}
            cost = len(json.dumps(row, ensure_ascii=True).encode()) + 32
            if cost > budget:
                break
            result.append(row)
            budget -= cost
            continue
        outcome = case["source_outcome"]
        check_readback_outcome_fields(question, outcome, "source_outcome")
        scenario = "Source case " + qid.removeprefix("source-")
        # Candidates are not emitted into native files or considered independently reviewed.
        body = [f"#### Scenario: {scenario}", f"- **WHEN** `{literal(question['stimulus'])}`"]
        for index, field in enumerate(fields):
            body.append(f"- **{'THEN' if index == 0 else 'AND'}** `{literal(field)}` is `{literal(outcome[field])}`")
        row = {"id": case["id"], "question": qid, "status": "AUTHOR_REVIEW_REQUIRED",
               "scenario": scenario, "scenario_candidate": "\n".join(body) + "\n",
               "source_reference": case["reference"]}
        cost = len(json.dumps(row, ensure_ascii=True).encode()) + 32
        if cost > budget:
            if not result:
                raise KitError(f"Case draft at offset {offset} exceeds output budget; inspect the registered case directly")
            break
        budget -= cost
        result.append(row)
    # The readback-question validation precedes rendering; recheck the independent
    # production snapshot as well as receipt and map after assembling this page.
    final_sources = capability_sources(root, p)
    if (final_sources != record.get("sources")
            or read_json(safe(root, ".ai/capability-coverage-review.json"), {}) != record
            or digest(safe(root, record["document"]).read_bytes()) != identity):
        raise KitError("Case draft source, review or map changed during assembly; restart at offset 0")
    end = offset + len(result)
    if not result and offset < len(cases):
        raise KitError(f"Case draft at offset {offset} exceeds output budget; inspect the registered case directly")
    requirements = item.get("requirements", [])
    response = {"status": "PENDING", "capability": capability, "requirements": requirements[:32],
            "unshown_requirement_count": max(0,len(requirements)-32),
            "map_sha256": identity, "index_sha256": index_identity, "offset": offset, "total": len(cases),
            "next_offset": end if end < len(cases) else None, "cases": result,
            "meaning": "Source-side authoring candidates, not inferred truth or semantic coverage. Preserve every decisive premise and observable field in the owning Spec; generalize only with separately checked source evidence. Do not give this output to the blind reader."}
    if len(dump(response).encode("utf-8")) > 65536:
        raise KitError("Case draft response exceeds total output budget; lower limit or inspect the registered capability map directly")
    return response


def discovery_status(root, p):
    scan = discovery_scan(root, p)
    record = read_json(safe(root, ".ai/discovery-review.json"), {})
    data = read_json(safe(root, record["document"]), {}) if record and safe(root, record["document"]).is_file() else {}
    findings = list(scan.get("scope_findings", []))
    entries = {item.get("id"): item for item in data.get("candidates", []) if isinstance(item, dict)}
    current = current_requirement_ids(root, p)
    coverage = read_json(safe(root, ".ai/capability-coverage-review.json"), {})
    map_path = safe(root, coverage["document"]) if coverage else None
    current_map = bool(map_path and map_path.is_file() and digest(map_path.read_bytes()) == coverage.get("sha256")
                       and coverage.get("sources") == scan["sources"])
    capabilities = read_json(map_path, {}).get("capabilities", []) if current_map else []
    invalid_cases = source_case_map_findings(root, capabilities, scan["sources"])
    if invalid_cases:
        findings.extend(invalid_cases)
        capabilities = []
    for candidate in scan["candidates"]:
        item = entries.get(candidate["id"], {})
        disposition = item.get("disposition")
        valid = (item.get("source_sha256") == candidate["source_sha256"] and isinstance(item.get("reason"), str) and bool(item["reason"].strip()))
        if disposition == "specified":
            # A global ID hit is not a source-to-Spec association. The cited
            # cases and requirements must share owning capability scope with
            # the candidate, including cross-file behavior within that scope.
            reqs, cases = item.get("requirements"), item.get("source_cases")
            valid = valid and isinstance(reqs, list) and bool(reqs) and all(isinstance(r, str) for r in reqs) and set(reqs).issubset(current)
            valid = valid and isinstance(cases, list) and bool(cases) and all(isinstance(c, str) for c in cases)
            if valid:
                linked_reqs, linked_cases = set(), set()
                for capability in capabilities:
                    if candidate["path"] not in capability.get("sources", []) or capability.get("status") != "specified":
                        continue
                    own_reqs = set(reqs) & set(capability.get("requirements", []))
                    own_cases = set(cases) & {case["id"] for case in capability.get("source_cases", [])}
                    if own_reqs and own_cases:
                        linked_reqs.update(own_reqs)
                        linked_cases.update(own_cases)
                valid = linked_reqs == set(reqs) and linked_cases == set(cases)
        elif disposition not in {"baseline", "excluded"}:
            valid = False
        if not valid:
            findings.append({"status": "PENDING", "code": "discovery-candidate-unreviewed", "candidate": candidate["id"],
                             "path": candidate["path"], "reference": candidate["reference"], "kind": candidate["kind"],
                             "message": "Reconcile this independently scanned source candidate, including contrasting outcomes and actual enablement."})
    for limitation in scan["limitations"]:
        review = data.get("source_reviews", {}).get(limitation["path"], {})
        if (review.get("source_sha256") != scan["sources"][limitation["path"]] or not review.get("checked")
                or not review.get("limitations") or not review.get("reviewer")):
            findings.append({"status": "PENDING", "code": "discovery-provider-limited", **limitation,
                             "message": "Record a source review of unsupported/dynamic behavior; candidate count cannot establish completeness."})
    if not record or record.get("sha256") != digest(dump(data).encode()):
        findings.append({"status": "PENDING", "code": "discovery-review-unrecorded", "message": "Record the actual source-only discovery reconciliation."})
    return {"status": overall(findings, []), "candidate_count": len(scan["candidates"]),
            "unreviewed": sum(x["code"] == "discovery-candidate-unreviewed" for x in findings),
            "findings": findings, "edges": scan["edges"], "limitations": scan["limitations"],
            "meaning": "Coverage of scanned candidates plus declared independent source review; not universal semantic completeness."}


def discovery_record(root, p, document, reviewer):
    data = read_json(safe(root, document))
    if not reviewer.strip() or data.get("schema_version") != 1 or not isinstance(data.get("candidates"), list):
        raise KitError("Discovery reconciliation needs schema 1, candidate dispositions and a reviewer")
    identities = [item.get("id") for item in data["candidates"] if isinstance(item, dict)]
    if len(identities) != len(data["candidates"]) or len(set(identities)) != len(identities):
        raise KitError("Discovery dispositions must have unique candidate IDs")
    record = {"document": document, "sha256": digest(dump(data).encode()), "reviewer": reviewer,
              "recorded_at": now(), "sources": capability_sources(root, p), "review_mode": data.get("review_mode", "same-agent-separate-pass")}
    snapshot = evidence_root(p) + "/discovery/" + digest(dump(record).encode())
    transact(root, {".ai/discovery-review.json": dump(record), snapshot + "/record.json": dump(record), snapshot + "/review.json": dump(data)})
    return discovery_status(root, p)


def readback_directory(root, p, identity):
    if not ID.fullmatch(identity):
        raise KitError("Readback ID must be lowercase and hyphenated")
    return safe(root, p["paths"]["baseline"] + "/readbacks/" + identity)


def readback_answers(reader, rows):
    questions = reader.get("questions", [])
    if (not isinstance(questions, list) or not questions
            or any(not isinstance(q, dict) or not isinstance(q.get("id"), str) for q in questions)
            or len({q["id"] for q in questions}) != len(questions)
            or not isinstance(rows, list)
            or any(not isinstance(row, dict) or not isinstance(row.get("id"), str) for row in rows)
            or len(rows) != len(questions) or {row["id"] for row in rows} != {q["id"] for q in questions}):
        raise KitError("Account for every frozen question exactly once, including ambiguous answers")
    return rows


def readback_spec_text(text, case_insensitive=False):
    """Use the same source-link-free text at freeze and evidence binding."""
    return re.sub(r"^Baseline:.*\n?", "", text, flags=re.M | (re.I if case_insensitive else 0))


def readback_expand_premises(reader, rows):
    """Resolve explicit reader choices only from frozen text; never infer answers."""
    expanded = json.loads(dump(rows))
    for row in readback_answers(reader, expanded):
        if row.get("status") != "predicted": continue
        premises = row.get("premises", [])
        if not isinstance(premises, list): raise KitError("Prediction premises must be a list")
        resolved, selections = [], set()
        for premise in premises:
            if isinstance(premise, dict) and "scenario" in premise and "requirement" not in premise:
                raise KitError("A Scenario selector also needs its owning Requirement")
            if not isinstance(premise, dict) or "requirement" not in premise:
                resolved.append(premise)
                continue
            if (set(premise) not in ({"path", "requirement"}, {"path", "requirement", "scenario"})
                    or not all(isinstance(value, str) and value.strip() for value in premise.values())
                    or premise["path"] not in reader.get("specs", {})):
                raise KitError("Select an exact frozen path, Requirement identity and optional Scenario name")
            if dump(premise) in selections: raise KitError("Duplicate frozen premise selection")
            selections.add(dump(premise))
            path, text = premise["path"], reader["specs"][premise["path"]]
            matches = [record for record in spec_records(text, Path(path).parent.name) if record["id"] == premise["requirement"]]
            if len(matches) != 1 or not matches[0]["raw"].strip():
                raise KitError("Premise Requirement must identify exactly one frozen block")
            raw = matches[0]["raw"]
            if "scenario" not in premise:
                resolved.append({"path": path, "quote": raw})
                continue
            scenarios = list(re.finditer(r"(?ms)^#### Scenario:([^\n]+).*?(?=^#### Scenario:|^### |^## |\Z)", markdown_structure(raw, comments=True)))
            selected = [m for m in scenarios if raw[m.start(1):m.end(1)].strip() == premise["scenario"]]
            if len(selected) != 1: raise KitError("Premise Scenario must identify exactly one frozen block in its Requirement")
            resolved.extend({"path": path, "quote": quote} for quote in
                            (raw[:scenarios[0].start()], raw[selected[0].start():selected[0].end()]) if quote.strip())
        row["premises"] = resolved
    return expanded


def readback_source_questions(root, p):
    record = read_json(safe(root, ".ai/capability-coverage-review.json"), {})
    if not record: return []
    path = safe(root, record["document"])
    sources = capability_sources(root, p)
    if (not path.is_file() or digest(path.read_bytes()) != record.get("sha256")
            or record.get("sources") != sources):
        raise KitError("Reconcile and record the current capability map before preparing readback questions")
    capabilities = read_json(path)["capabilities"]
    problems = source_case_map_findings(root, capabilities, sources)
    if problems:
        raise KitError(problems[0]["message"])
    questions = []
    for capability in capabilities:
        for case in capability.get("source_cases", []):
            identity = digest(dump([capability["id"], case["id"]]).encode())[:24]
            question = {"id": "source-" + identity, "stimulus": case["stimulus"]}
            if "outcome_fields" in case:
                question["outcome_fields"] = case["outcome_fields"]
            validate_readback_question(question)
            questions.append(question)
    if len({q["id"] for q in questions}) != len(questions): raise KitError("Source questions need unique capability/case identities")
    return sorted(questions, key=lambda q: q["id"])


def validate_readback_question(question):
    if (not isinstance(question, dict) or question.keys() - {"id", "stimulus", "outcome_fields"}
            or not all(isinstance(question.get(k), str) and question[k].strip() for k in ("id", "stimulus"))):
        raise KitError("Reader questions need an ID, a stimulus and optionally outcome_fields")
    if "outcome_fields" in question:
        fields = question["outcome_fields"]
        if (not isinstance(fields, list) or not fields
                or any(not isinstance(field, str) or not field.strip() for field in fields)
                or len(fields) != len(set(fields))):
            raise KitError(f"Question {question['id']}: outcome_fields must list distinct nonblank field names")


def check_readback_outcome_fields(question, outcome, label):
    """Validate only the examiner-declared observation envelope, never infer an answer."""
    if "outcome_fields" not in question:
        return
    prefix = f"Question {question['id']} {label}"
    if not isinstance(outcome, dict):
        raise KitError(f"{prefix} must be an object with the declared outcome_fields")
    fields = set(question["outcome_fields"])
    missing, extra = sorted(fields - outcome.keys()), sorted(outcome.keys() - fields)
    if missing or extra:
        raise KitError(f"{prefix}: missing fields {json.dumps(missing)}, extra fields {json.dumps(extra)}")


def readback_questions(root, p, document=None):
    """Copy literal recorded stimuli; emit no outcomes, anchors or coverage metadata."""
    questions = readback_source_questions(root, p)
    if document:
        extra = read_json(safe(root, document)).get("questions")
        if not isinstance(extra, list):
            raise KitError("Additional reader questions must be a list")
        for question in extra:
            validate_readback_question(question)
        questions += extra
    if not questions or len({q["id"] for q in questions}) != len(questions):
        raise KitError("Prepare nonempty questions with unique IDs; add actual Scenario stimuli explicitly")
    return {"questions": questions}


def readback_missing_questions(source_questions, questions):
    # Match constrained cases first. A legacy case can use any remaining copy of its stimulus.
    available = Counter((q["stimulus"], tuple(sorted(q.get("outcome_fields", [])))) for q in questions)
    missing = []
    legacy = Counter()
    for q in source_questions:
        stimulus = q["stimulus"]
        if "outcome_fields" not in q:
            legacy[stimulus] += 1
            continue
        key = stimulus, tuple(sorted(q["outcome_fields"]))
        if available[key]:
            available[key] -= 1
        else:
            missing.append(stimulus)
    remaining = Counter()
    for (stimulus, _), count in available.items():
        remaining[stimulus] += count
    return sorted(missing + list((legacy - remaining).elements()))


def readback_prediction_rows(reader, rows):
    questions = {q["id"]: q for q in reader["questions"]}
    for row in readback_answers(reader, rows):
        if row.get("status") == "ambiguous":
            if not isinstance(row.get("missing"), str) or not row["missing"].strip():
                raise KitError("Describe the missing deciding premise")
            continue
        quotes = row.get("premises", [])
        if row.get("status") != "predicted" or "expected" not in row or not isinstance(quotes, list) or not quotes:
            raise KitError("Prediction needs typed expected output and exact Spec-only premises")
        check_readback_outcome_fields(questions[row["id"]], row["expected"], "expected")
        if any(not isinstance(q, dict) or not isinstance(q.get("path"), str)
               or q["path"] not in reader.get("specs", {}) or not isinstance(q.get("quote"), str)
               or not q["quote"].strip() or q["quote"] not in reader["specs"][q["path"]] for q in quotes):
            raise KitError("Every prediction premise must occur in a frozen current Spec")


def readback_outcome_difference(expected, observed, path="$"):
    """Return the first mismatch between two typed JSON outcomes in stable path order."""
    if isinstance(expected, dict) and isinstance(observed, dict):
        missing = sorted(expected.keys() - observed.keys())
        extra = sorted(observed.keys() - expected.keys())
        if missing or extra:
            return f"{path}: missing fields {json.dumps(missing, ensure_ascii=False)}, extra fields {json.dumps(extra, ensure_ascii=False)}"
        for key in sorted(expected):
            child = f"{path}[{json.dumps(key, ensure_ascii=False)}]"
            difference = readback_outcome_difference(expected[key], observed[key], child)
            if difference:
                return difference
    elif isinstance(expected, list) and isinstance(observed, list):
        if len(expected) != len(observed):
            return f"{path}: expected {len(expected)} items, observed {len(observed)}"
        for index, (left, right) in enumerate(zip(expected, observed)):
            difference = readback_outcome_difference(left, right, f"{path}[{index}]")
            if difference:
                return difference
    elif dump(expected) != dump(observed):
        return f"{path}: expected {json.dumps(expected, ensure_ascii=False, sort_keys=True)}, observed {json.dumps(observed, ensure_ascii=False, sort_keys=True)}"
    return None


def readback_judgment_rows(root, reader, rows, prediction, check_sources=True):
    predicted = {row["id"]: row for row in prediction["answers"]}
    questions = {q["id"]: q for q in reader["questions"]}
    for row in readback_answers(reader, rows):
        if row.get("status") not in {"entailed", "ambiguous", "contradicted", "source-unknown"} or not isinstance(row.get("reason"), str) or not row["reason"].strip():
            raise KitError("Adjudicate textual entailment separately from source agreement, with a reason")
        evidence = row.get("evidence", [])
        if row["status"] != "source-unknown" and (not isinstance(evidence, list) or not evidence
                or any(not isinstance(anchor, dict) for anchor in evidence)
                or check_sources and not all(behavior_anchor(root, anchor) for anchor in evidence)):
            raise KitError("Judgments need actual source evidence")
        if "observed" in row:
            check_readback_outcome_fields(questions[row["id"]], row["observed"], "observed")
        before = predicted[row["id"]]
        if row["status"] != "entailed":
            continue
        if before.get("status") != "predicted":
            difference = "the frozen prediction is ambiguous"
        elif "observed" not in row:
            difference = "missing observed outcome"
        else:
            difference = readback_outcome_difference(before["expected"], row["observed"])
        if difference:
            raise KitError(f"Question {row['id']} cannot be adjudicated entailed: {difference}")


def readback_stage(root, directory, opened, reader, judge=False, check_sources=False):
    """Validate recorded evidence, not merely the presence of a reader's draft."""
    name = "judgment" if judge else "predictions"
    path = directory / (name + ".json")
    record = read_json(path)
    version = opened.get("schema_version")
    if (opened.get("id") != directory.name or version not in {1, 2}
            or not isinstance(record, dict) or record.get("schema_version") != version
            or any(not isinstance(record.get(k), str) or not record[k].strip() for k in ("reviewer", "recorded_at", "reader_sha256"))
            or record["reader_sha256"] != opened.get("reader_sha256")
            or digest((directory / "reader.json").read_bytes()) != opened.get("reader_sha256")):
        raise KitError(f"Invalid recorded {name} envelope or frozen reader binding; a draft is not a recorded stage")
    if version == 2:
        receipt = read_json(directory / (name + "-receipt.json"), {})
        expected = {"schema_version": 1, "id": opened["id"], "stage": name,
                    "open_sha256": digest((directory / "open.json").read_bytes()),
                    "reader_sha256": opened["reader_sha256"], "record_sha256": digest(path.read_bytes()),
                    "reviewer": record["reviewer"], "recorded_at": record["recorded_at"]}
        if receipt != expected:
            raise KitError(f"Missing or changed {name} receipt; preserve the original stage and open a new round")
    if not judge:
        if opened.get("mode") not in {"same-agent-separate-pass", "separate-context-attested"}:
            raise KitError("Invalid recorded readback mode")
        if opened["mode"] == "separate-context-attested" and record["reviewer"] == opened.get("examiner"):
            raise KitError("Separate-context readback needs a distinct actual reader identity")
        if "submitted_answers" in record and dump(readback_expand_premises(reader, record["submitted_answers"])) != dump(record.get("answers")):
            raise KitError("Recorded premise resolution differs from the reader's submitted selections")
        readback_prediction_rows(reader, record.get("answers"))
        return record
    prediction = readback_stage(root, directory, opened, reader)
    if record.get("predictions_sha256") != digest((directory / "predictions.json").read_bytes()):
        raise KitError("Judgment does not bind the recorded prediction")
    if version == 2 and record.get("prediction_receipt_sha256") != digest((directory / "predictions-receipt.json").read_bytes()):
        raise KitError("Judgment does not bind the prediction receipt")
    readback_judgment_rows(root, reader, record.get("answers"), prediction, check_sources)
    return record


def readback_allows_binding(status, identity):
    """Check round integrity before validating the selected question and its evidence."""
    return any(run["id"] == identity and run["allows_binding"] for run in status.get("runs", []))


def readback_response_contract(specs):
    """Describe the existing reader protocol using frozen Specs only; select no answers."""
    string = {"type": "string", "minLength": 1}
    premise_forms = [
        {"type": "object", "required": ["path", "quote"], "additionalProperties": False,
         "properties": {"path": string, "quote": string}},
        {"type": "object", "required": ["path", "requirement"], "additionalProperties": False,
         "properties": {"path": string, "requirement": string}},
        {"type": "object", "required": ["path", "requirement", "scenario"], "additionalProperties": False,
         "properties": {"path": string, "requirement": string, "scenario": string}},
    ]
    predicted = {"type": "object", "required": ["id", "status", "expected", "premises"], "additionalProperties": False,
                 "properties": {"id": string, "status": {"const": "predicted"},
                                "expected": {"type": ["null", "boolean", "number", "string", "array", "object"]},
                                "premises": {"type": "array", "minItems": 1, "items": {"oneOf": premise_forms}}}}
    ambiguous = {"type": "object", "required": ["id", "status", "missing"], "additionalProperties": False,
                 "properties": {"id": string, "status": {"const": "ambiguous"}, "missing": string}}
    catalog = []
    for path, text in sorted(specs.items()):
        records = spec_records(text, Path(path).parent.name)
        counts = Counter(item["id"] for item in records)
        for item in records:
            if counts[item["id"]] != 1 or item["section"] in {"REMOVED", "RENAMED"} or not item["raw"].strip(): continue
            names = [scenario["name"] for scenario in spec_scenarios(item["raw"])]
            unique_names = Counter(names)
            catalog.append({"path": path, "requirement": item["id"],
                            "scenarios": [name for name in names if unique_names[name] == 1]})
    return {"schema_version": 1,
            "task": "Predict each question's observable result from the frozen specs in this reader.json only. Do not inspect repository files or retrieve other context.",
            "draft_schema": {"type": "object", "required": ["answers"], "additionalProperties": False,
                             "properties": {"answers": {"type": "array", "minItems": 1, "items": {"oneOf": [predicted, ambiguous]}}}},
            "rules": [
                "Return one JSON object matching draft_schema, without Markdown fences or surrounding prose. Account for every questions[].id exactly once; do not rename, omit or duplicate IDs.",
                "For predicted, supply expected as the actual JSON value and preserve its type, fields and units. Null is an explicit expected value, not an unknown placeholder. Never stringify a Boolean, number, object or array to avoid deciding its type.",
                "Use ambiguous when the frozen Spec permits competing outcomes or lacks a deciding premise. Supply a nonblank missing string explaining the missing rule; omit expected and premises rather than guess an output.",
                "Each premise path must be an exact key in specs. An exact quote must be nonblank, unchanged text occurring in that frozen Spec; do not paraphrase or invent quotes.",
                "Choose all deciding premises yourself. Quote the complete selected Scenario, including multiline conditions, tables and outcomes, plus deciding clauses in its owning Requirement and any other deciding requirements. An output word alone is insufficient.",
                "Alternatively use path+requirement+scenario from selector_catalog. The recorder copies the owning declaration and entire selected Scenario from this frozen packet, preserving whitespace. Use path+requirement without scenario for the entire Requirement. Explicitly choose other deciding requirements when needed.",
                "Requirement identities and Scenario names must match exactly and resolve uniquely. Do not repeat the same selector, combine quote with a selector, or use scenario without its owning requirement. Literal quotes and selectors may be separate entries in the same premises list.",
                "The selector catalog is navigation across frozen Specs, not a question-to-premise mapping, recommended answer or entailment verdict. Nonunique and removed/renamed blocks are not offered as selectors; inspect the frozen text and retain ambiguity where necessary.",
                "Do not inspect source, tests, Baseline documents, evidence snapshots, opening manifests, source outcomes, judgments or earlier answers. Frozen Spec references do not authorize opening repository paths outside this packet.",
                "A matching output or accepted JSON does not establish textual entailment or source agreement. The later reviewer must independently adjudicate both; recording and selector expansion do not approve semantics.",
            ],
            "selector_catalog": catalog,
            "handoff": {"draft_filename": "prediction-draft.json", "reader_action":
                        "Write this draft only alongside reader.json when a working directory is supplied; otherwise return the JSON for the author to save. Do not write predictions.json, receipts or recording metadata, and do not run readback-predict.",
                        "author_action": "The author saves the draft to the readback-open prediction_draft path and runs baseline readback-predict using the actual reader identity, before source outcomes are revealed. Keep the reader's predictions unchanged."},
            "independence_limit": "This is a process boundary, not an OS sandbox. Source-observer metadata, reviewer/model names and separate-context-attested labels do not prove context isolation. If other context was already visible, report that limitation separately to the author; never fabricate an independence claim in the draft."}


def readback_contract_submission(reader, data):
    """Enforce only new readers' advertised draft shape; legacy stages keep their protocol."""
    if "response_contract" not in reader: return
    if not isinstance(data, dict) or set(data) != {"answers"}:
        raise KitError("Reader response contract requires only the answers array, without recording metadata")
    for row in readback_answers(reader, data["answers"]):
        fields = {"id", "status", "expected", "premises"} if row.get("status") == "predicted" else {"id", "status", "missing"}
        if row.get("status") not in {"predicted", "ambiguous"} or set(row) != fields:
            raise KitError("Reader response contract requires predicted(id,status,expected,premises) or ambiguous(id,status,missing); ambiguous answers must not carry guesses")
        if row["status"] == "predicted":
            try: json.dumps(row["expected"], allow_nan=False)
            except (ValueError, TypeError) as exc: raise KitError("Expected output must be a JSON value with finite numbers") from exc
            if not isinstance(row["premises"], list): raise KitError("Prediction premises must be a list")
            for premise in row["premises"]:
                if (not isinstance(premise, dict) or set(premise) not in
                        ({"path", "quote"}, {"path", "requirement"}, {"path", "requirement", "scenario"})):
                    raise KitError("Reader response contract requires an exact quote or a frozen Requirement/Scenario selector")


def readback_open(root, p, identity, document, reviewer, mode="same-agent-separate-pass", allow_partial=False):
    directory = readback_directory(root, p, identity)
    if directory.exists():
        raise KitError("Readback identity already exists; retain the frozen inputs and start a new round")
    data = read_json(safe(root, document))
    questions = data.get("questions")
    if not reviewer.strip() or not isinstance(questions, list) or not questions:
        raise KitError("Opening a readback needs an examiner and a nonempty question list")
    for question in questions:
        validate_readback_question(question)
    if len({q["id"] for q in questions}) != len(questions):
        raise KitError("Reader questions need unique IDs")
    if mode not in {"same-agent-separate-pass", "separate-context-attested"}:
        raise KitError("Declare the actual review mode; separate contexts are attested, not filesystem isolation")
    generation = generation_admission(root, p)
    unfinished_l2 = generation is not None and generation["status"] != "DRAFTS_COMPLETE"
    if unfinished_l2 and not allow_partial:
        raise KitError("The frozen L2 queue is incomplete; continue baseline behavior-tasks status or use --allow-partial for scoped diagnostics")
    missing = readback_missing_questions(readback_source_questions(root, p), questions)
    if missing and not allow_partial:
        raise KitError("Unasked recorded source-case stimuli; use readback-questions to copy them exactly, or --allow-partial for a deliberately incomplete round")
    # Only new readers adopt case-insensitive declaration removal; existing frozen bytes remain authoritative.
    specs = {path: readback_spec_text(safe(root, path).read_text(encoding="utf-8"), True) for path in spec_hashes(root, p)}
    if not specs:
        raise KitError("Freeze actual current specifications before readback")
    for path, text in specs.items():
        for declaration in re.finditer(r"(?im)^Verification:[ \t]*([^\r\n]*)$", markdown_structure(text, comments=True)):
            if not re.match(r"(automated|manual|external)\b", declaration.group(1), re.I):
                raise KitError(f"{path}: use automated, manual or external Verification before freezing readback")
    reader = {"schema_version": 1, "questions": questions, "specs": specs,
              "response_contract": readback_response_contract(specs)}
    if any("outcome_fields" in q for q in questions):
        reader["response_contract"]["rules"].append(
            "When a question declares outcome_fields, use exactly those top-level keys in expected. "
            "Derive their values from the frozen Specs. If a deciding premise is missing, answer ambiguous.")
    record = {"schema_version": 2, "id": identity, "created_at": now(), "examiner": reviewer,
              "mode": mode, "specs": spec_hashes(root, p), "sources": capability_sources(root, p),
              "reader_sha256": digest(dump(reader).encode()), "partial_round": bool(missing) or unfinished_l2, "l2_incomplete_at_open": unfinished_l2,
              "unasked_source_stimuli": missing}
    base = directory.relative_to(root).as_posix()
    transact(root, {base + "/open.json": dump(record), base + "/reader.json": dump(reader),
                    ".ai/readback-active.json": dump({"id": identity})})
    return {"status": "PENDING", "id": identity, "next": "Give only reader.json to the reader; write the answer draft to prediction-draft.json, then record it before revealing source outcomes.",
            "reader": base + "/reader.json", "prediction_draft": base + "/prediction-draft.json",
            "judgment_draft": base + "/judgment-draft.json"}


def readback_record(root, p, identity, document, reviewer, judge=False):
    directory = readback_directory(root, p, identity)
    opened = read_json(directory / "open.json")
    if opened.get("id") != identity or opened.get("schema_version") not in {1, 2}:
        raise KitError("Invalid frozen readback identity or schema")
    reader = read_json(directory / "reader.json")
    if digest((directory / "reader.json").read_bytes()) != opened["reader_sha256"]:
        raise KitError("Frozen reader input changed")
    if opened["specs"] != spec_hashes(root, p) or opened["sources"] != capability_sources(root, p):
        raise KitError("Source or Spec changed; preserve this round and open a new readback")
    name = "judgment.json" if judge else "predictions.json"
    if (directory / name).exists() or (directory / (name[:-5] + "-receipt.json")).exists():
        draft = "judgment-draft.json" if judge else "prediction-draft.json"
        raise KitError(f"A frozen readback stage cannot be overwritten. Use {draft} for reader/reviewer drafts; preserve an existing recorded stage.")
    if not reviewer.strip(): raise KitError("Identify the actual reader/reviewer")
    data = read_json(safe(root, document))
    if not isinstance(data, dict): raise KitError("Readback draft requires a JSON object with an answers array")
    rows = data.get("answers")
    readback_answers(reader, rows)
    previous = readback_stage(root, directory, opened, reader) if judge else None
    if opened["mode"] == "separate-context-attested" and not judge and reviewer == opened["examiner"]:
        raise KitError("Separate-context readback needs a distinct reader identity; identity alone does not prove isolation")
    submitted = rows
    if judge: readback_judgment_rows(root, reader, rows, previous)
    else:
        readback_contract_submission(reader, data)
        rows = readback_expand_premises(reader, rows)
        readback_prediction_rows(reader, rows)
    record = {"schema_version": opened["schema_version"], "reviewer": reviewer, "recorded_at": now(), "reader_sha256": opened["reader_sha256"], "answers": rows}
    if not judge and dump(rows) != dump(submitted): record["submitted_answers"] = submitted
    if judge: record["predictions_sha256"] = digest((directory / "predictions.json").read_bytes())
    if judge and opened["schema_version"] == 2:
        record["prediction_receipt_sha256"] = digest((directory / "predictions-receipt.json").read_bytes())
    base = directory.relative_to(root).as_posix()
    writes = {base + "/" + name: dump(record)}
    if opened["schema_version"] == 2:
        stage = "judgment" if judge else "predictions"
        writes[base + "/" + stage + "-receipt.json"] = dump({"schema_version": 1, "id": opened["id"], "stage": stage,
            "open_sha256": digest((directory / "open.json").read_bytes()),
            "reader_sha256": opened["reader_sha256"], "record_sha256": digest(dump(record).encode()),
            "reviewer": reviewer, "recorded_at": record["recorded_at"]})
    transact(root, writes)
    return readback_status(root, p, identity)


def readback_status(root, p, identity=None):
    base = safe(root, p["paths"]["baseline"] + "/readbacks")
    active_id = identity or read_json(safe(root, ".ai/readback-active.json"), {}).get("id")
    directories = [readback_directory(root, p, identity)] if identity else sorted(path.parent for path in base.glob("*/open.json"))
    runs, findings = [], []
    source_questions, source_map_invalid = [], None
    if directories:
        try:
            source_questions = readback_source_questions(root, p)
        except (KitError, OSError, ValueError, TypeError, KeyError) as exc:
            source_map_invalid = str(exc)
    for directory in directories:
        opened = read_json(directory / "open.json")
        prediction, judgment, invalid = {}, {}, None
        reader = read_json(directory / "reader.json")
        current = opened["specs"] == spec_hashes(root, p) and opened["sources"] == capability_sources(root, p)
        try:
            if (directory / "predictions.json").exists():
                prediction = readback_stage(root, directory, opened, reader)
            if (directory / "judgment.json").exists():
                judgment = readback_stage(root, directory, opened, reader, True, check_sources=current)
        except (KitError, KeyError, TypeError, ValueError) as exc:
            invalid = str(exc)
        state = "PASS"
        reason = "All frozen questions have source-agreeing, reviewer-adjudicated premises."
        allows_binding = False
        if invalid:
            state, reason = "PENDING", "Invalid recorded readback stage: " + invalid
        elif not current:
            state, reason = "PENDING", "Frozen source/Spec inputs are no longer current."
        elif (not judgment or not prediction or judgment.get("predictions_sha256") != digest((directory / "predictions.json").read_bytes())
              or opened["reader_sha256"] != digest((directory / "reader.json").read_bytes())):
            state, reason = "PENDING", "Freeze predictions before recording complete source/textual adjudication."
        elif any(row["status"] == "contradicted" for row in judgment["answers"]):
            state, reason = "FAIL", "A frozen prediction contradicts the source."
        elif any(row["status"] != "entailed" for row in judgment["answers"]):
            state, reason = "PENDING", "Some questions lack sufficient Spec premises or source evidence."
            allows_binding = not source_map_invalid
        elif source_map_invalid:
            state, reason = "PENDING", "Current source cases are unavailable: " + source_map_invalid
        else:
            allows_binding = True
        runs.append({"id": directory.name, "status": state, "mode": opened.get("mode"), "reason": reason,
                     "questions": len(read_json(directory / "reader.json")["questions"]),
                     "prediction_frozen": bool(prediction), "adjudicated": bool(judgment), "allows_binding": allows_binding})
    active_runs = [run for run in runs if run["id"] == active_id]
    if not active_runs:
        findings.append({"status": "PENDING", "code": "readback-missing", "message": "Freeze a Spec-only reader round before declaring semantic usability."})
    else:
        reader = read_json(readback_directory(root, p, active_id) / "reader.json")
        opened = read_json(readback_directory(root, p, active_id) / "open.json")
        missing = list(opened.get("unasked_source_stimuli", []))
        if source_map_invalid:
            findings.append({"status": "PENDING", "code": "readback-source-map-stale", "message": source_map_invalid})
        else:
            current_missing = readback_missing_questions(source_questions, reader["questions"])
            missing = sorted((Counter(missing) | Counter(current_missing)).elements())
        if opened.get("l2_incomplete_at_open"):
            findings.append({"status": "PENDING", "code": "readback-partial-l2",
                             "message": "This diagnostic predates L2 completion; open a new full round after the queue drains."})
        if missing:
            findings.append({"status": "PENDING", "code": "readback-unasked-source-cases", "stimuli": missing,
                             "message": "The active round must ask all recorded source-case stimuli, not only the author's favorable cases."})
        for run in active_runs:
            # The explicit source-map-stale finding already describes this sole
            # blocker. Still expose the non-bindable run state and retain any
            # independent incomplete/contradicted judgment reason.
            map_only = source_map_invalid and run["reason"] == "Current source cases are unavailable: " + source_map_invalid
            if run["status"] != "PASS" and not map_only:
                findings.append({"status": run["status"], "code": "readback-incomplete", "id": run["id"], "message": run["reason"]})
    return {"status": overall(findings, []), "active": active_id, "runs": runs, "findings": findings,
            "meaning": "Recorded order, input currency and reviewer adjudication; mode is attested, semantic truth and context isolation are not mechanically certified."}


def behavior_impact(root, p, changed, scan_sources=True, scope_exclusions=()):
    """Declared dependency closure, not a language-specific inferred call graph."""
    _, data = behavior_data(root, p)
    units = data.get("units", [])
    def matches(path):
        return bool(path) and in_scope(path, changed, scope_exclusions)
    affected = {u["id"] for u in units if any(matches(e.get("path")) for e in u.get("evidence", []))
                or any(matches(t.get("path")) for t in u.get("tests", []))
                or matches(u.get("spec_path"))}
    direct = sorted(affected)
    candidate_edges = discovery_scan(root, p)["edges"] if scan_sources else []
    source_affected = set(changed)
    while True:
        expanded_sources = source_affected | {edge["consumer"] for edge in candidate_edges if edge["producer"] in source_affected}
        if expanded_sources == source_affected: break
        source_affected = expanded_sources
    inferred_units = {u["id"] for u in units if any(e.get("path") in source_affected for e in u.get("evidence", []))} - affected
    affected |= inferred_units
    while True:
        expanded = affected | {u["id"] for u in units if set(u.get("depends_on", [])) & affected}
        if expanded == affected: break
        affected = expanded
    return {"direct": direct, "transitive": sorted(affected - set(direct)), "units": sorted(affected),
            "source_candidates": sorted(source_affected - set(changed)), "candidate_units": sorted(inferred_units),
            "candidate_edges": [edge for edge in candidate_edges if edge["producer"] in source_affected],
            "source_discovery": "scanned" if scan_sources else "NOT_ASSESSED: run impact or baseline discover explicitly",
            "requirements": sorted({u["requirement"] for u in units if u["id"] in affected and u.get("requirement")}),
            "meaning": "Declared behavior/source/test/spec dependency candidates; inspect callers and runtime configuration for missing edges."}


def behavior_anchor(root, entry):
    if not isinstance(entry, dict) or not all(isinstance(entry.get(k), str) and entry[k].strip() for k in ("path", "reference", "role", "explains")):
        return False
    path = safe(root, entry["path"])
    return path.is_file() and source_reference_valid(entry["reference"], entry["path"], path.read_bytes())


def assertion_code_mask(text, suffix):
    """Mark literal/comment positions without interpreting assertion semantics."""
    masked = list(text)
    offsets = [0]
    for line in physical_source_lines(text, keepends=True):
        offsets.append(offsets[-1] + len(line))
    def hide(start, end):
        for index in range(start, end):
            if masked[index] not in "\r\n":
                masked[index] = " "
    if suffix == ".py":
        ignored = {tokenize.COMMENT, tokenize.STRING}
        ignored.update(getattr(tokenize, name, -1) for name in ("FSTRING_START", "FSTRING_MIDDLE", "FSTRING_END"))
        try:
            for token in tokenize.generate_tokens(io.StringIO(text, newline=None).readline):
                if token.type in ignored:
                    hide(offsets[token.start[0] - 1] + token.start[1],
                         offsets[token.end[0] - 1] + token.end[1])
        except (tokenize.TokenError, IndentationError, SyntaxError):
            return None
    elif suffix == ".rs":
        # Rust raw strings, nested block comments and lifetimes need separate handling.
        position = 0
        while position < len(text):
            start = position
            if text.startswith("//", position):
                end = text.find("\n", position)
                position = len(text) if end < 0 else end
            elif text.startswith("/*", position):
                position += 2
                depth = 1
                while position < len(text) and depth:
                    if text.startswith("/*", position):
                        depth += 1
                        position += 2
                    elif text.startswith("*/", position):
                        depth -= 1
                        position += 2
                    else:
                        position += 1
                if depth:
                    return None
            elif match := re.match(r'(?:br|cr|r)(#{0,255})"', text[position:]):
                end = text.find('"' + match.group(1), position + match.end())
                if end < 0:
                    return None
                position = end + 1 + len(match.group(1))
            elif text[position] == '"':
                match = re.match(r'"(?:\\.|[^"\\])*"', text[position:], re.S)
                if not match:
                    return None
                position += match.end()
            elif text[position] == "'" and (match := re.match(r"'(?:\\(?:u\{[0-9A-Fa-f_]+\}|x[0-9A-Fa-f]{2}|.)|[^'\\\r\n])'", text[position:])):
                position += match.end()
            else:
                position += 1
                continue
            hide(start, position)
    elif suffix in {".c", ".h", ".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx",
                    ".java", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts",
                    ".cs", ".go", ".kt", ".kts", ".swift", ".m", ".mm", ".scala", ".groovy", ".dart"}:
        pattern = r'''(?:u8|[uUL])?R"(?P<delimiter>[^ ()\\\t\r\n]{0,16})\(.*?\)(?P=delimiter)"|""".*?"""|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\x60(?:\\.|[^\x60\\])*\x60|//[^\n]*|/\*.*?\*/'''
        if suffix == ".go":
            pattern = r'''\x60[^\x60]*\x60|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|//[^\n]*|/\*.*?\*/'''
        lexical, positions = text, None
        if suffix in {".c", ".h", ".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx"}:
            # C/C++ joins escaped physical lines before recognizing comments.
            positions, pieces, start = [], [], 0
            for splice in re.finditer(r"\\\r?\n", text):
                pieces.append(text[start:splice.start()])
                positions.extend(range(start, splice.start()))
                start = splice.end()
            pieces.append(text[start:])
            positions.extend(range(start, len(text)))
            lexical = "".join(pieces)
            # Numeric separators are code, not character-literal openers.
            pattern = (r'(?P<raw_start>(?:u8|[uUL])?R"(?P<raw_delimiter>[^ ()\\\t\r\n]{0,16})\()|'
                       r"(?P<number_literal>\b[0-9][A-Za-z0-9_]*(?:'[A-Za-z0-9_]+)+(?:\.[A-Za-z0-9_']*)?)|" + pattern)
        scanner, position = re.compile(pattern, re.S), 0
        while match := scanner.search(lexical, position):
            position = match.end()
            if positions is not None and match.group("raw_start") is not None:
                # Phase-2 splicing is reverted within a C++ raw literal. Find its
                # actual terminator in the physical source, then skip that whole span.
                start = positions[match.start()]
                body = positions[match.end() - 1] + 1
                terminator = ")" + match.group("raw_delimiter") + '"'
                end = text.find(terminator, body)
                if end < 0:
                    return None
                end += len(terminator)
                hide(start, end)
                position = bisect_left(positions, end)
                continue
            if positions is not None and match.group("number_literal") is not None:
                continue
            hide(positions[match.start()] if positions is not None else match.start(),
                 positions[match.end() - 1] + 1 if positions is not None else match.end())
    return "".join(masked)


def behavior_assertion_valid(root, test):
    if not behavior_anchor(root, test) or test["role"] != "assertion" or Path(test["path"]).suffix.lower() not in TEST_SOURCE_SUFFIXES:
        return False
    if not all(isinstance(test.get(k), str) and test[k].strip() for k in ("input", "expected", "assertion", "detects")):
        return False
    content = safe(root, test["path"]).read_text(encoding="utf-8")
    ranges = re.findall(re.escape(test["path"]) + r":L(\d+)(?:-L?(\d+))?\b", test["reference"])
    covered = {line for a, b in ranges for line in range(int(a), int(b or a) + 1)}
    executable = assertion_code_mask(content, Path(test["path"]).suffix.lower())
    assertion = test["assertion"].strip()
    if executable is None or re.match(r"(#|//|/\*|\*)", assertion):
        return False
    # Require a complete assertion construct, not a substring of an assertion.
    # Python uses its actual parser; other languages retain bounded syntax recognition.
    if Path(test["path"]).suffix.lower() == ".py":
        try:
            tree = ast.parse(content)
            statements = [node for node in ast.walk(tree) if isinstance(node, ast.Assert)
                          or isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
                          and isinstance(node.value.func, ast.Attribute)
                          and re.fullmatch(r"assert[A-Z]\w*", node.value.func.attr)]
            # A context assertion includes its protected body: a header alone
            # cannot establish which operation was checked for an exception/log.
            statements += [node for node in ast.walk(tree) if isinstance(node, ast.With)
                           and any(isinstance(item.context_expr, ast.Call)
                                   and isinstance(item.context_expr.func, ast.Attribute)
                                   and item.context_expr.func.attr in {"assertRaises", "assertRaisesRegex", "assertWarns",
                                                                      "assertWarnsRegex", "assertLogs", "assertNoLogs"}
                                   for item in node.items)]
            # Bounded syntax only, not reachability or failure-propagation proof.
            statements += [node for node in ast.walk(tree) if isinstance(node, ast.If)
                           and isinstance(node.test, ast.Compare)
                           and any(branch and isinstance(branch[-1], ast.Raise) and branch[-1].exc is not None
                                   and not any(isinstance(part, (ast.Return, ast.Break, ast.Continue)) for part in branch[:-1])
                                   for branch in (node.body, node.orelse))]
            return any(ast.get_source_segment(content, node) == assertion
                       and set(range(node.lineno, node.end_lineno + 1)).issubset(covered)
                       for node in statements)
        except SyntaxError:
            return False
    recognized = re.match(r"^(?:(?:\w+\.)*(?:assert\w*|ASSERT_\w+|EXPECT_\w+|CHECK|REQUIRE)\s*!?\s*\(|assert\s+)", assertion)
    recognized = recognized or re.match(r"^assert\.(?:strictEqual|deepStrictEqual|equal|deepEqual|ok|throws|rejects)\s*\(", assertion)
    recognized = recognized or (re.match(r"^expect\s*\(", assertion) and re.search(r"\)\s*\.(?:not\.)?to\w+\s*\(", assertion))
    recognized = recognized or (Path(test["path"]).suffix == ".go" and re.match(r"^if\s+", assertion)
                                and re.search(r"\{\s*(?:panic|\w+\.(?:Fatalf?|Errorf?))\s*\(", assertion))
    if not recognized:
        return False
    offsets = [0] + [match.end() for match in re.finditer("\n", content)]
    for match in re.finditer(re.escape(assertion), content):
        first, last = bisect_right(offsets, match.start()), bisect_right(offsets, match.end() - 1)
        if (executable[match.start()].isspace() or not set(range(first, last + 1)).issubset(covered)
                or match.start() and re.match(r"[\w.$]", executable[match.start() - 1])):
            continue
        # A prefix such as EXPECT_EQ(value, or a substring of MY_EXPECT_EQ is not
        # the selected executable assertion. Ignore literal/comment delimiters.
        selected = executable[match.start():match.end()]
        stack, valid = [], True
        pairs = {")": "(", "]": "[", "}": "{"}
        for char in selected:
            if char in "([{": stack.append(char)
            elif char in pairs:
                if not stack or stack.pop() != pairs[char]:
                    valid = False
                    break
        if valid and not stack and ("(" in selected or selected.rstrip().endswith(";")):
            return True
    return False


def spec_scenarios(body):
    """Content identities bind both the selecting conditions and every outcome line."""
    return [{"name": body[match.start(1):match.end(1)].strip(), "sha256": digest(body[match.start():match.end()].strip().encode()),
             "body": body[match.start():match.end()].strip()}
            for match in re.finditer(r"(?ms)^#### Scenario:([^\n]+).*?(?=^#### Scenario:|^### |^## |\Z)", markdown_structure(body, comments=True))]


def acceptance_readback_findings(unit, body):
    """Compare the two declared observations for one stimulus. Neither observation is inferred here."""
    cases = unit.get("acceptance_cases")
    if not isinstance(cases, list) or not cases:
        yield "PENDING", "behavior-case-missing", "Derive a concrete case from the Spec alone, then compare it with the effective source path."
        return
    scoped_evidence = {e["reference"] for e in unit["evidence"] if e["role"] in {"branch", "effect"}}
    outcome_lines = {line.strip() for line, prose in zip(body.splitlines(), markdown_prose(body).splitlines())
                     if re.search(r"\b(?:SHALL|MUST)\b", prose, re.I)
                     or re.match(r"^\s*(?:[-*]\s+)?(?:\*\*|__)?(?:THEN(?=\b|__)|AND(?=\b|__)|则|那么|并且)", prose, re.I)}
    for index, case in enumerate(cases, 1):
        prefix = f"Acceptance case {index}: "
        if not isinstance(case, dict) or not isinstance(case.get("stimulus"), str) or not case["stimulus"].strip():
            yield "PENDING", "behavior-case-missing", prefix + "describe a concrete input and initial state."
            continue
        if case.get("status") in ("spec-ambiguous", "source-unknown"):
            yield "PENDING", "behavior-case-gap", prefix + case["status"] + " for " + case["stimulus"]
            continue
        if case.get("status") != "compared" or not {"expected", "source_outcome"}.issubset(case):
            yield "PENDING", "behavior-case-incomplete", prefix + "record the Spec prediction and source outcome for the same input."
            continue
        if json.dumps(case["expected"], sort_keys=True) != json.dumps(case["source_outcome"], sort_keys=True):
            yield "FAIL", "behavior-case-contradicted", prefix + "the Spec prediction and the source outcome disagree for " + case["stimulus"]
        quote = case.get("spec_quote")
        if not isinstance(quote, str) or not quote.strip() or quote.strip() not in outcome_lines:
            yield "PENDING", "behavior-case-spec-evidence", prefix + "cite the full outcome line from this requirement."
        premises = case.get("premises", [])
        if (not isinstance(premises, list) or not premises or quote not in premises
                or any(not isinstance(line, str) or not line.strip()
                       or not any(line.strip() in readback_spec_text(body, mode) for mode in (False, True)) for line in premises)):
            yield "PENDING", "behavior-case-premises", prefix + "retain the exact deciding Spec premises, including the outcome; equality alone is not entailment."
        if not isinstance(case.get("source_reference"), str) or case["source_reference"] not in scoped_evidence:
            yield "PENDING", "behavior-case-source-evidence", prefix + "cite the decisive branch/effect in the unit's source evidence."


def behavior_inventory_findings(root, p, data):
    """Check explicit evidence obligations. The reviewer supplies semantics; no semantic PASS is inferred."""
    data = behavior_expand(data)
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise KitError("Behavior inventory schema_version must be 1")
    if data.get("scope") not in {"whole", "limited"} or not isinstance(data.get("scope_reason"), str) or not data["scope_reason"].strip():
        raise KitError("Declare whole/limited behavior scope with a concrete rationale")
    if not isinstance(data.get("discovery"), dict) or not all(isinstance(data["discovery"].get(k), str) and data["discovery"][k].strip() for k in ("method", "source_first", "independence")):
        raise KitError("Describe actual source-first discovery separately from the generated spec outline")
    sources, units, surfaces = data.get("sources"), data.get("units"), data.get("surfaces")
    if not isinstance(sources, list) or not sources or not all(isinstance(x, str) and safe(root, x).is_file() for x in sources):
        raise KitError("Behavior inventory needs actual source/build/configuration inputs")
    if len(sources) != len(set(sources)):
        raise KitError("Duplicate inventory source")
    if not isinstance(units, list) or not units or not all(isinstance(u, dict) and isinstance(u.get("id"), str) and u["id"].strip() for u in units):
        raise KitError("Enumerate observable behavior units with stable IDs before writing specs")
    identities = [u["id"] for u in units]
    if len(identities) != len(set(identities)):
        raise KitError("Duplicate behavior ID")
    findings = []
    def add(code, message, identity=None, status="PENDING"):
        findings.append({"status": status, "code": code, "unit": identity, "message": message})
    if data["scope"] == "limited": add("behavior-limited", "Limited inventory cannot establish whole-repository behavior coverage")
    elif set(sources) != set(capability_sources(root, p)):
        add("behavior-source-scope", "Whole behavior inventory must reconcile every current production/build/config input")
    records = [{**r, "path": path.relative_to(root).as_posix()} for path in sorted(safe(root, p["paths"]["specs"]).rglob("*.md"))
               for r in spec_records(path.read_text(encoding="utf-8"), path.parent.name)]
    requirements = {r["id"]: r for r in records}
    legacy_surfaces = BEHAVIOR_SURFACES - {"operations", "observability", "build"}
    if not isinstance(surfaces, dict) or not legacy_surfaces.issubset(surfaces) or not set(surfaces).issubset(BEHAVIOR_SURFACES):
        raise KitError("Explicitly inspect supported behavior-surface applicability, including operations, observability and build")
    for missing_surface in sorted(BEHAVIOR_SURFACES - set(surfaces)):
        add("behavior-surface-unreviewed", f"Inspect {missing_surface} independently; old maps remain readable but do not establish whole-scope coverage")
    for name, surface in surfaces.items():
        if not isinstance(surface, dict) or surface.get("status") not in {"applicable", "not-applicable", "unknown"} or not str(surface.get("reason", "")).strip():
            raise KitError("Each cross-cutting surface needs applicability and source-based reasoning")
        evidence = surface.get("evidence", [])
        if not isinstance(evidence, list) or not evidence or not all(behavior_anchor(root, e) and e["path"] in sources for e in evidence):
            raise KitError("Surface applicability needs real in-scope source evidence")
        links = surface.get("units", [])
        if not isinstance(links, list) or not set(links).issubset(identities): raise KitError("Unknown behavior in surface map")
        if surface["status"] == "unknown" or surface["status"] == "applicable" and not links:
            add("behavior-surface-gap", f"Inspect or enumerate {name} behavior; directory coverage is insufficient")
    facts, mapped, quoted, readback_cache = {}, set(), {}, {}
    catalog = data.get("contract_catalog", {})
    aliases = {}
    if not isinstance(catalog, dict): raise KitError("contract_catalog must map canonical names to explicit aliases and conditions")
    for canonical, contract in catalog.items():
        if not isinstance(contract, dict) or not isinstance(contract.get("aliases", []), list) or not isinstance(contract.get("conditions", {}), dict):
            raise KitError("Contract catalog needs aliases and canonical condition mappings")
        for alias in [canonical, *contract.get("aliases", [])]:
            if not isinstance(alias, str) or not alias.strip() or alias in aliases: raise KitError("Contract aliases must be unique and nonempty")
            aliases[alias] = canonical
    for unit in units:
        identity = unit["id"]
        for key in ("capability", "trigger", "condition", "outcome", "owner"):
            if not isinstance(unit.get(key), str) or not unit[key].strip(): raise KitError(f"{identity}: describe {key}")
        if unit.get("confidence") not in {"verified", "inferred", "unknown", "defect"} or unit.get("disposition") not in {"current", "baseline", "gap"}:
            raise KitError("Separate verified/inferred/unknown/defect evidence from current/baseline/gap disposition")
        if not isinstance(unit.get("reason"), str) or not unit["reason"].strip(): raise KitError("Every preservation/exclusion/gap needs reasoning")
        dependencies = unit.get("depends_on", [])
        if not isinstance(dependencies, list) or not set(dependencies).issubset(identities) or identity in dependencies:
            raise KitError("Behavior dependencies must name other known behavior units")
        evidence = unit.get("evidence", [])
        if not isinstance(evidence, list) or not evidence or not all(behavior_anchor(root, e) and e["path"] in sources for e in evidence):
            raise KitError(f"{identity}: missing/invalid actual source anchors")
        if any(e["role"] not in {"entry", "branch", "call", "effect", "definition", "config-use"} for e in evidence):
            raise KitError("Source role must distinguish definition from executed branch/call/use/effect")
        roles = {e["role"] for e in evidence}
        if not roles & {"entry", "call", "config-use"} or not roles & {"branch", "effect"}:
            add("behavior-evidence-chain", "Trace trigger/caller/use through branch/effect; definitions and same-name symbols are insufficient", identity)
        dimensions = unit.get("dimensions", {})
        if not isinstance(dimensions, dict) or set(dimensions) != BEHAVIOR_DIMENSIONS:
            raise KitError(f"{identity}: explicitly assess all behavior dimensions")
        for name, detail in dimensions.items():
            if not isinstance(detail, dict) or detail.get("status") not in {"reviewed", "not-applicable", "unknown"} or not str(detail.get("reason", "")).strip():
                raise KitError("Each dimension needs reviewed/not-applicable/unknown and concrete reasoning")
            if detail["status"] == "unknown": add("behavior-dimension-gap", f"Unresolved {name} behavior", identity)
        requirement = unit.get("requirement")
        if unit["disposition"] == "current":
            if unit["confidence"] != "verified": add("behavior-unverified-promise", "Inferred/unknown/defect observations cannot become current normative promises", identity, "FAIL")
            if requirement not in requirements:
                add("behavior-spec-gap", "Current unit needs an existing authoritative requirement", identity)
            else:
                spec = requirements[requirement]
                mapped.add(requirement)
                quote = unit.get("normative_quote", "")
                if unit.get("spec_path") != spec["path"] or not isinstance(quote, str) or not quote.strip() or quote not in spec["body"]:
                    add("behavior-claim-drift", "Bind the actual normative clause, not merely a requirement ID", identity)
                else: quoted.setdefault(requirement, []).append(quote)
                for status, code, message in acceptance_readback_findings(unit, spec["raw"]):
                    add(code, message, identity, status)
                for case in unit.get("acceptance_cases", []):
                    provenance = case.get("readback") if isinstance(case, dict) else None
                    if provenance is None: continue
                    try:
                        round_id = provenance["id"]
                        if round_id not in readback_cache:
                            directory = readback_directory(root, p, round_id)
                            readback_cache[round_id] = (readback_status(root, p, round_id), directory,
                                                       read_json(directory / "reader.json"), read_json(directory / "predictions.json"),
                                                       read_json(directory / "judgment.json"))
                        state, directory, reader, predictions, judgment = readback_cache[round_id]
                        question = next(q for q in reader["questions"] if q["id"] == provenance["question"])
                        prediction = next(q for q in predictions["answers"] if q["id"] == provenance["question"])
                        answer = next(q for q in judgment["answers"] if q["id"] == provenance["question"])
                        frozen_lines = {line.strip() for premise in prediction["premises"] if premise["path"] == spec["path"]
                                        for line in premise["quote"].splitlines()}
                        bound_names = {s["name"] for s in case["scenarios"]}
                        bound_lines = {line.strip() for s in spec_scenarios(spec["raw"]) if s["name"] in bound_names
                                       for line in readback_spec_text(s["body"], "response_contract" in reader).splitlines()[1:] if line.strip()}
                        if (not readback_allows_binding(state, round_id) or provenance["judgment_sha256"] != digest((directory / "judgment.json").read_bytes())
                                or prediction["status"] != "predicted" or answer["status"] != "entailed"
                                or case["stimulus"] != question["stimulus"] or dump(case["expected"]) != dump(prediction["expected"])
                                or dump(case["source_outcome"]) != dump(answer["observed"])
                                or not bound_lines or not bound_lines.issubset(frozen_lines)
                                or case["source_reference"] not in {e["reference"] for e in answer["evidence"] if e["role"] in {"branch", "effect"}}):
                            add("behavior-readback-binding-stale", "Regenerate this binding from current frozen observations; do not edit copied answers", identity)
                    except (KitError, KeyError, TypeError, StopIteration) as exc:
                        add("behavior-readback-binding-invalid", "Unresolvable frozen readback binding: " + str(exc), identity)
        elif requirement:
            add("behavior-gap-promoted", "Baseline/gap observations must not masquerade as current promises", identity, "FAIL")
        if unit["disposition"] == "gap" or unit["confidence"] in {"inferred", "unknown"}:
            add("behavior-unresolved", unit["reason"], identity)
        challenge = unit.get("challenge", {})
        if not isinstance(challenge, dict) or not all(isinstance(challenge.get(k), str) and challenge[k].strip() for k in ("counterexample", "alternative", "reason")) or challenge.get("result") not in {"supported", "contradicted", "unknown"}:
            raise KitError("Each unit needs an attempted counterexample, competing explanation and actual disposition")
        if challenge["result"] != "supported":
            add("behavior-counterexample", "Counterexample/alternative is unresolved; do not close this behavior", identity,
                "FAIL" if challenge["result"] == "contradicted" and unit["disposition"] == "current" else "PENDING")
        contract_facts = unit.get("contract_facts", [])
        if not isinstance(contract_facts, list): raise KitError("contract_facts must be a list")
        for fact in contract_facts:
            if not isinstance(fact, dict) or not all(isinstance(fact.get(k), str) and fact[k].strip() for k in ("key", "condition")) or "value" not in fact:
                raise KitError("Canonical contract facts need key, effective condition and typed value")
            if unit["confidence"] == "verified" and unit["disposition"] in {"current", "baseline"}:
                canonical = aliases.get(fact["key"], fact["key"])
                condition = catalog.get(canonical, {}).get("conditions", {}).get(fact["condition"], fact["condition"])
                if not isinstance(condition, str) or not condition.strip(): raise KitError("Canonical conditions must be nonempty names")
                if catalog and fact["key"] not in aliases:
                    add("behavior-contract-unregistered", "Reconcile this shared fact with the canonical catalog: " + fact["key"], identity)
                key = (canonical, condition)
                value = json.dumps(fact["value"], sort_keys=True, ensure_ascii=False)
                if key in facts and facts[key][0] != value:
                    add("behavior-contract-conflict", f"Conflicting {key} with {facts[key][1]}; reconcile actual applicability/contract", identity, "FAIL")
                else: facts[key] = (value, identity)
        verification = unit.get("verification", "unverified")
        if verification not in {"automated", "manual", "external", "unverified"}: raise KitError("Unknown assertion verification mode")
        tests = unit.get("tests", [])
        if not isinstance(tests, list): raise KitError("Assertion tests must be a list")
        if unit["disposition"] == "current":
            if requirement in requirements:
                declared = re.search(r"(?im)^Verification:\s*(automated|manual|external)\b", requirements[requirement]["body"])
                if declared and verification != declared.group(1).lower():
                    add("behavior-verification-conflict", "Assertion mode conflicts with authoritative Spec", identity, "FAIL")
            checks = {c["name"] for c in p["checks"] if c.get("required", True) and "delivery" in c.get("phases", ["ready", "delivery"])
                      and c.get("type", "command") == ("command" if verification == "automated" else verification)}
            if verification == "automated" and not tests:
                add("behavior-assertion-missing", "Automated claim needs an actual test assertion, input and expected outcome", identity)
            if verification == "unverified": add("behavior-verification-gap", "No actual verification method established", identity)
            if verification in {"manual", "external"} and (not str(unit.get("verification_reason", "")).strip() or not set(unit.get("checks", [])) or not set(unit["checks"]).issubset(checks)):
                add("behavior-manual-gap", "Manual/external claims need justified method and required evidence check; a mock limitation is not validation", identity)
            for test in tests:
                if not behavior_anchor(root, test) or not any(under(test["path"], prefix) for prefix in p["test_paths"]):
                    raise KitError("Assertion evidence needs valid actual test-source lines under mapped test roots")
                if Path(test["path"]).suffix.lower() not in TEST_SOURCE_SUFFIXES:
                    raise KitError("Assertion references cannot be README/fixture/coverage tables")
                if not all(isinstance(test.get(k), str) and test[k].strip() for k in ("input", "expected", "assertion", "detects")):
                    raise KitError("Describe actual test input/expected/assertion and why a wrong implementation would fail")
                if not behavior_assertion_valid(root,test):
                    add("behavior-test-comment", "Assertion must occur in the selected executable lines; an ID/comment is only navigation", identity)
                if not isinstance(test.get("checks"), list) or not test["checks"] or not set(test["checks"]).issubset(checks):
                    add("behavior-test-command", "Assertion needs actual required automated command mapping", identity)
    for identifier in sorted(set(requirements) - mapped):
        add("behavior-requirement-unmapped", f"Current requirement {identifier} lacks a behavior/claim review")
        findings[-1]["path"] = requirements[identifier]["path"]
    for identifier in sorted(mapped):
        body = requirements[identifier]["body"]
        for match in re.finditer(r"(?im)^[^\n]*\b(?:SHALL|MUST)\b[^\n]*", markdown_prose(body)):
            clause = body[match.start():match.end()]
            if not any(clause.strip() in quote for quote in quoted.get(identifier, [])):
                add("behavior-clause-unmapped", f"{identifier}: normative clause lacks an actual behavior review: {clause.strip()}")
                findings[-1]["path"] = requirements[identifier]["path"]
        cases = [case for unit in units if unit.get("requirement") == identifier
                 and unit.get("disposition") == "current" for case in unit.get("acceptance_cases", [])
                 if isinstance(case, dict) and case.get("status") == "compared"]
        for scenario in spec_scenarios(requirements[identifier]["raw"]):
            bindings = [binding for case in cases for binding in case.get("scenarios", []) if isinstance(binding, dict)]
            if not any(binding.get("name") == scenario["name"] and binding.get("sha256") == scenario["sha256"] for binding in bindings):
                add("behavior-scenario-unmapped", f"{identifier}: review this complete Scenario's conditions/outcomes: {scenario['name']}")
                findings[-1]["path"] = requirements[identifier]["path"]
    return findings + source_clause_findings(data, linked_source_cases(root, p, data))


def behavior_inputs(root, p, data, document):
    paths = set(data["sources"]) | {document, POLICY}
    paths.update(path.relative_to(root).as_posix() for path in safe(root, p["paths"]["specs"]).rglob("*.md"))
    for unit in data["units"]:
        paths.update(test["path"] for test in unit.get("tests", []))
        for case in unit.get("acceptance_cases", []):
            provenance = case.get("readback") if isinstance(case, dict) else None
            if isinstance(provenance, dict) and isinstance(provenance.get("id"), str):
                try:
                    directory = readback_directory(root, p, provenance["id"]).relative_to(root).as_posix()
                except KitError:
                    continue  # Invalid provenance remains a finding; it cannot become a file input.
                paths.update(directory + "/" + name for name in ("open.json", "reader.json", "predictions.json", "judgment.json"))
    return {name: digest(safe(root, name).read_bytes()) if safe(root, name).is_file() else None for name in sorted(paths)}


def behavior_record(root, p, document, reviewer):
    if not reviewer.strip(): raise KitError("Identify the actual behavior reviewer")
    authored = read_json(safe(root, document))
    data = behavior_expand(authored)
    findings = behavior_inventory_findings(root, p, data)
    previous, _ = behavior_data(root, p)
    transitions = []
    old_units = previous.get("unit_states", {})
    for unit in data["units"]:
        prior = old_units.get(unit["id"])
        if prior and prior.get("verification") == "automated" and unit.get("verification") != "automated":
            transition = unit.get("verification_change", {})
            if not isinstance(transition, dict) or not all(isinstance(transition.get(k), str) and transition[k].strip() for k in ("reason", "alternatives", "remaining_gap", "reviewer")):
                raise KitError("Automated verification downgrade needs reason, attempted alternatives, remaining gap and actual reviewer")
            transitions.append({"id": unit["id"], "from": "automated", "to": unit.get("verification"), **transition})
    removed = sorted(set(old_units) - {u["id"] for u in data["units"]})
    if removed:
        dispositions = data.get("removed_units", {})
        if not isinstance(dispositions, dict) or any(not isinstance(dispositions.get(i), str) or not dispositions[i].strip() for i in removed):
            raise KitError("Removed behavior units need explicit dispositions; do not shrink the coverage denominator silently")
    record = {"schema_version": 1, "document": document, "reviewer": reviewer, "recorded_at": now(),
              "source_revision": (git(root, "rev-parse", "HEAD", optional=True) or b"").decode().strip() or None,
              "production_sources": capability_sources(root, p), "inputs": behavior_inputs(root, p, data, document),
              "unit_states": {u["id"]: {"verification": u.get("verification"), "disposition": u["disposition"]} for u in data["units"]},
              "unit_inputs": {u["id"]: {name: digest(safe(root, name).read_bytes()) if safe(root, name).is_file() else None
                                        for name in {e["path"] for e in u.get("evidence", []) + u.get("tests", [])} | {u.get("spec_path") or POLICY}} for u in data["units"]},
              "unit_sha256": {u["id"]: digest(dump(u).encode()) for u in data["units"]},
              "verification_changes": transitions, "previous_record": digest(dump(previous).encode()) if previous else None,
              "level": "declared-behavior-evidence-review"}
    if any("source_case_refs" in u for u in data["units"]):
        record["linked_source_cases"] = True
    snapshot = evidence_root(p) + "/behaviors/" + digest(dump(record).encode())
    writes = {".ai/behavior-review.json": dump(record), snapshot + "/record.json": dump(record), snapshot + "/inventory.json": dump(data)}
    if "evidence_catalog" in authored: writes[snapshot + "/authored-inventory.json"] = dump(authored)
    transact(root, writes)
    return behavior_status(root, p)


def behavior_status(root, p):
    try:
        record, data = behavior_data(root, p)
    except KitError as exc:
        return {"status": "FAIL", "findings": [{"status": "FAIL", "code": "behavior-evidence-invalid", "message": str(exc)}],
                "execution": "NOT_ASSESSED"}
    if not record or not data:
        return {"status": "PENDING", "findings": [{"status": "PENDING", "code": "behavior-inventory-missing", "message": "Discover behavior units from source, then map claims/branches/tests; a file/capability map is insufficient."}],
                "coverage": {"discovered_units": 0, "reviewed_units": 0, "ratio": None}, "execution": "NOT_ASSESSED"}
    changed = [name for name, expected in record["inputs"].items() if not safe(root, name).is_file() or digest(safe(root, name).read_bytes()) != expected]
    try:
        findings = behavior_inventory_findings(root, p, data)
    except KitError as exc:
        findings = [{"status": "PENDING" if changed else "FAIL", "code": "behavior-evidence-invalid", "message": str(exc)}]
    if changed or record["production_sources"] != capability_sources(root, p):
        findings.append({"status": "PENDING", "code": "behavior-evidence-stale", "changed": changed,
                         "message": "Source/spec/test/policy/inventory changed or production files added/removed; re-open affected evidence before recording again."})
    pending = {x.get("unit") for x in findings}
    total = len(data["units"])
    reviewed = sum(u["confidence"] in {"verified", "defect"} and u["disposition"] != "gap" and u["id"] not in pending for u in data["units"])
    stale_units = set()
    if changed or any(x["code"] == "behavior-evidence-stale" for x in findings):
        if not record.get("unit_inputs") or POLICY in changed:
            stale_units = {u["id"] for u in data["units"]}
        else:
            changed_sources = set(record["production_sources"]) ^ set(capability_sources(root, p))
            stale_units = set(behavior_impact(root, p, list(set(changed) | changed_sources))["units"])
            for unit in data["units"]:
                if record.get("unit_sha256", {}).get(unit["id"]) != digest(dump(unit).encode()): stale_units.add(unit["id"])
                if any(not safe(root, name).is_file() or digest(safe(root, name).read_bytes()) != expected
                       for name, expected in record["unit_inputs"].get(unit["id"], {}).items()): stale_units.add(unit["id"])
        reviewed = sum(u["confidence"] in {"verified", "defect"} and u["disposition"] != "gap" and u["id"] not in pending | stale_units for u in data["units"])
    return {"status": overall(findings, []), "findings": findings, "source_revision": record["source_revision"],
            "coverage": {"discovered_units": total, "reviewed_units": reviewed, "ratio": reviewed / total,
                         "current_units": sum(u["disposition"] == "current" for u in data["units"]),
                         "unresolved_units": sum(u["disposition"] == "gap" or u["confidence"] in {"unknown", "inferred"} for u in data["units"])},
            "stale_units": sorted(stale_units), "verification_changes": record.get("verification_changes", []), "execution": "NOT_ASSESSED",
            "meaning": "Coverage of the declared source-derived inventory only; neither complete behavior discovery, semantic certification nor executed assertion coverage. Review actual assertion quality and run native checks separately."}


def behavior_candidate_inputs(root, p, change, report):
    record, data = behavior_data(root, p)
    return {"fingerprint": fingerprint(root, p, change), "report_sha256": digest(safe(root, report).read_bytes()),
            "baseline_review_sha256": digest(dump(record).encode()),
            "baseline_inventory_sha256": digest(dump(data).encode())}


def behavior_candidate_record(root, p, change, report, reviewer):
    """A reviewed active delta may intentionally differ from the unarchived current spec."""
    directory, metadata = change_at(root, p, change)
    if not reviewer.strip() or change_is_archived(root, p, directory): raise KitError("Review an actual active change")
    audits = baseline_audit_status(root, p, report)
    if audits["status"] != "PASS": raise KitError("Candidate review requires a current closed two-pass source audit")
    data = read_json(safe(root, report))
    review = data.get("behavior_change", {})
    rows = review.get("units", [])
    record, inventory = behavior_data(root, p)
    if not record or not isinstance(rows, list) or not rows: raise KitError("Review affected and newly discovered units explicitly")
    affected = set(behavior_impact(root, p, metadata["scope"],
                                   scope_exclusions=metadata.get("scope_exclusions", ()))["units"])
    if any(not isinstance(row, dict) or not isinstance(row.get("id"), str) for row in rows): raise KitError("Candidate units need IDs")
    if len({row["id"] for row in rows}) != len(rows) or not affected.issubset({row["id"] for row in rows}):
        raise KitError("Candidate review must retain every affected/transitive behavior unit")
    source_scope = {name for name in capability_sources(root, p) if change_includes_path(metadata, name)}
    source_scope.update(e["path"] for u in inventory.get("units", []) if u["id"] in affected for e in u.get("evidence", []) if safe(root, e["path"]).is_file())
    source_scope.update(t["path"] for u in inventory.get("units", []) if u["id"] in affected for t in u.get("tests", []) if safe(root,t["path"]).is_file())
    if not source_scope.issubset(set(audits["reports"][0]["files"])): raise KitError("Candidate audit omits affected/new production sources")
    targets = review.get("targets", [])
    if not isinstance(targets, list) or not targets or not all(isinstance(path, str) and safe(root,path).is_file() and under(path, directory.relative_to(root).as_posix()) for path in targets):
        raise KitError("Candidate review needs actual native Change target artifacts")
    actual_targets = {path.relative_to(root).as_posix() for path in directory.glob('specs/**/*.md')}
    actual_targets.update((directory/name).relative_to(root).as_posix() for name in ('proposal.md','design.md','tasks.md') if (directory/name).is_file())
    if not actual_targets.issubset(set(targets)): raise KitError("Review ALL actual native proposal/design/tasks/delta targets, including newly added targets")
    required_artifacts = set(targets) | {record["document"]} | {u["spec_path"] for u in inventory.get("units", []) if u["id"] in affected and u.get("spec_path")}
    if not required_artifacts.issubset(set(audits["reports"][0]["artifacts"])): raise KitError("Audit actual targets, current affected specs and behavior inventory")
    if not str(review.get("contract_consistency", "")).strip(): raise KitError("Review current/target canonical contract differences explicitly")
    pending, evidence_sources = [], set()
    old_units={u["id"]:u for u in inventory.get("units",[])}
    deltas=[r for path in directory.glob('specs/**/*.md') for r in spec_records(path.read_text(encoding='utf-8'),path.parent.name)]
    for row in rows:
        if row.get("outcome") not in {"preserved", "intentional-change", "new", "removed", "unresolved"} or not all(isinstance(row.get(k),str) and row[k].strip() for k in ("reason", "counterexample", "assertion_review")):
            raise KitError("Candidate behavior needs preservation/target disposition, counterexample and actual assertion review")
        evidence = row.get("evidence", [])
        if not isinstance(evidence,list) or not evidence or not all(behavior_anchor(root,e) for e in evidence): raise KitError("Candidate units need actual effective-path anchors")
        roles={e["role"] for e in evidence}
        if row["outcome"]!="removed" and (not roles & {"entry","call","config-use"} or not roles & {"branch","effect"}): raise KitError("Candidate review needs actual entry/use and branch/effect evidence")
        evidence_sources.update(e["path"] for e in evidence)
        tests=row.get("tests",[])
        old=old_units.get(row["id"],{})
        if row["outcome"] in {"removed","intentional-change"} and old.get("requirement"):
            if not any(r["id"]==old["requirement"] and r["section"] in ({"REMOVED"} if row["outcome"]=="removed" else {"MODIFIED","REMOVED"}) for r in deltas):
                raise KitError("Removal/intentional change of a current promise needs its actual native delta")
        verification=row.get("verification",old.get("verification","automated"))
        if row["outcome"] == "unresolved":
            pending.append(row["id"])
            continue
        if row["outcome"] != "removed" and verification=="automated":
            if not isinstance(tests,list) or not tests or not all(behavior_assertion_valid(root,t) and any(under(t["path"],prefix) for prefix in p["test_paths"]) for t in tests):
                raise KitError("Candidate assertions need actual current test snippets, stimuli and expected outcomes")
            checks={c["name"] for c in p["checks"] if c.get("type","command")=="command" and c.get("required",True) and "delivery" in c.get("phases",["ready","delivery"])}
            if any(not isinstance(t.get("checks"),list) or not t["checks"] or not set(t["checks"]).issubset(checks) for t in tests): raise KitError("Map actual candidate assertions to required native delivery checks")
            if not {t["path"] for t in tests}.issubset(set(audits["reports"][0]["files"])): raise KitError("Audit actual candidate test sources in both passes")
        elif row["outcome"] != "removed" and verification in {"manual","external"}:
            checks={c["name"] for c in p["checks"] if c.get("type")==verification and c.get("required",True) and "delivery" in c.get("phases",["ready","delivery"])}
            if not str(row.get("verification_reason","")).strip() or not row.get("checks") or not set(row["checks"]).issubset(checks): raise KitError("Manual/external candidate review needs justified required delivery checks")
            evidence=row.get("verification_artifacts",[])
            if not isinstance(evidence,list) or not evidence or not set(evidence).issubset(set(audits["reports"][0]["artifacts"])): raise KitError("Audit actual manual/external procedure/evidence artifacts")
            if old.get("verification")=="automated":
                transition=row.get("verification_change",{})
                if not all(isinstance(transition.get(k),str) and transition[k].strip() for k in ("reason","alternatives","remaining_gap","reviewer")): raise KitError("Candidate verification downgrade needs actual reason, alternatives, remaining gap and reviewer")
        elif row["outcome"] != "removed": pending.append(row["id"])
    new_sources = (source_scope & set(capability_sources(root,p))) - set(record["production_sources"])
    if not new_sources.issubset(evidence_sources): raise KitError("Discover observable behavior in newly added sources")
    result = {"schema_version":1,"change":change,"report":report,"reviewer":reviewer,"pending_units":pending,
              "inputs":behavior_candidate_inputs(root,p,change,report),"recorded_at":now(),
              "meaning":"Declared candidate source/target/assertion review; actual delivery tests remain mandatory. Refresh current baseline after native synchronization/archive."}
    transact(root,{(directory/'behavior-review.json').relative_to(root).as_posix():dump(result)})
    return {"status":"PENDING" if pending else "PASS",**result}


def behavior_scope_findings(root, p, scope, change=None, scope_exclusions=()):
    record, data = behavior_data(root,p)
    if not record: return []  # Explicit upgrade/onboarding introduces this protocol; no implicit asset rewrite.
    status = behavior_status(root,p)
    affected = set(behavior_impact(root, p, scope, scope_exclusions=scope_exclusions)["units"])
    def matches(path): return in_scope(path, scope, scope_exclusions)
    production = capability_sources(root,p)
    changed_sources = {name for name in set(production)|set(record["production_sources"]) if production.get(name)!=record["production_sources"].get(name) and matches(name)}
    if change:
        directory,_=change_at(root,p,change)
        candidate=read_json(directory/'behavior-review.json',{})
        if candidate and safe(root,candidate["report"]).is_file() and not candidate.get("pending_units"):
            if candidate.get("inputs")==behavior_candidate_inputs(root,p,change,candidate["report"]) and baseline_audit_status(root,p,candidate["report"])["status"]=="PASS":
                return []
    findings = [item for item in status["findings"] if item.get("unit") in affected or item.get("path") and matches(item["path"]) or item["code"]=="behavior-evidence-invalid"]
    stale = [item for item in status["findings"] if item["code"] == "behavior-evidence-stale"]
    if changed_sources or affected and stale:
        findings.append({"status":"PENDING","code":"behavior-impact-stale","paths":sorted(changed_sources),
                         "message":"Review affected/new behavior from source. Refresh current baseline, or record a two-pass candidate target review before delivery; native archive owns current-spec synchronization."})
    return findings


def engineering_status(root, p):
    """Read-only readiness, not dependency installation or a successful build declaration."""
    inventory = inventory_files(root, p)
    stacks = {"C/C++": {".c", ".cpp", ".cc", ".cxx"}, "Java": {".java"}, "Python": {".py"}}
    ranges = []
    for name, suffixes in stacks.items():
        source = [path for path in inventory if Path(path).suffix.lower() in suffixes and not any(under(path, t) for t in p["test_paths"])]
        tests = [path for path in inventory if Path(path).suffix.lower() in suffixes and any(under(path, t) for t in p["test_paths"])]
        if source: ranges.append({"stack": name, "source_files": len(source), "test_source_files": len(tests), "test_roots": p["test_paths"]})
    commands = []
    for check in p["checks"]:
        argv = check.get("argv", [])
        executable = argv[0].replace("{python}", sys.executable) if argv else None
        location = shutil.which(executable) if executable else None
        if executable and ("/" in executable or "\\" in executable):
            cwd = root if check.get("cwd", ".") == "." else safe(root, check["cwd"])
            candidate = Path(executable) if Path(executable).is_absolute() else cwd / executable
            location = str(candidate) if candidate.is_file() and os.access(candidate, os.X_OK) else None
        commands.append({"name": check["name"], "type": check.get("type", "command"), "argv": argv,
                         "cwd": check.get("cwd", "."), "executable_available": bool(location),
                         "required": check.get("required", True), "execution": "NOT_RUN"})
    findings = [{"status": "PENDING", "code": "engineering-test-stack-gap", "message": f"No mapped executable test sources for {r['stack']}; inspect native/custom test roots and behavior needs"} for r in ranges if not r["test_source_files"]]
    findings += [{"status": "PENDING", "code": "engineering-command-unavailable", "message": c["name"]} for c in commands if c["type"] == "command" and not c["executable_available"]]
    if not commands: findings.append({"status": "PENDING", "code": "engineering-checks-missing", "message": "Confirm native commands; suggested commands are not verification"})
    return {"status": overall(findings, []), "ranges": ranges, "checks": commands, "findings": findings,
            "python": sys.version.split()[0], "platform": sys.platform, "execution": "NOT_RUN",
            "meaning": "Mapped source/test/tool readiness only. Redis/DB/network/native libraries, command semantics, build patches and actual execution need separate reproducible evidence."}


def openspec_applicable(root, p):
    return under(p["paths"]["specs"], "openspec") or safe(root, "openspec/config.yaml").exists()


def openspec_config_text(root, p, facts):
    """Generate the supported schema using JSON-quoted YAML scalars; no guessed product facts."""
    context = [f"Project: {root.name}"]
    for name in ("purpose", "stack", "boundaries", "constraints", "workflow", "precedence"):
        context.append(f"{name}: {facts.get(name, 'Not established; source review required.')}")
    context += [f"Current specifications: {p['paths']['specs']}", f"Engineering authority: {p['paths'].get('standard', 'docs/engineering-standard.md')}",
                "Source/Baseline are evidence. Current specifications state accepted observable behavior. Active deltas are proposed changes."]
    rules = {
        "proposal": ["Explain why, changed behavior, included/excluded scope, impact and compatibility; cite actual evidence and relevant decisions. Use the repository Change and its policy.artifact_rules with any development entry."],
        "specs": ["Preserve existing requirement IDs; state observable normative behavior with concrete normal/error/boundary scenarios.",
                  "Discover observable cross-module behavior before selecting spec boundaries; require effective source-path evidence, attempted counterexamples and actual assertion mappings. Unknowns/defects do not automatically become current promises.",
                  "Draft a concrete acceptance case from the spec alone. For existing behavior compare its predicted result with the reachable source branch for that same input. For proposed behavior use the approved target as the expected result.",
                  "Define the behavior in the current Spec or delta. Link stable Baseline contracts for provenance. Keep implementation and test line locations in Baseline or audit evidence."],
        "design": ["Document implementation for new dependencies, concurrency/data models and cross-module interfaces; preserve consequential decisions in ADRs."],
        "tasks": ["Include applicable characterization/regression/acceptance, actual verification evidence and native specification synchronization/archive; missing execution stays pending."]}
    lines = ["# Project configuration; source/content review is recorded separately.", "schema: spec-driven", "", "context: |"]
    for value in context:
        lines.extend("  " + line for line in value.splitlines())
    lines += ["", "rules:"]
    for kind, values in rules.items():
        lines.append("  " + kind + ":")
        lines.extend("    - " + json.dumps(value, ensure_ascii=False) for value in values)
    return "\n".join(lines) + "\n"


def openspec_sections(text):
    # A bounded content guard, not a general YAML parser. Native CLI validation is separate.
    lines = text.splitlines()
    keys = [(i, m.group(1)) for i, line in enumerate(lines) if (m := re.match(r"^([A-Za-z][\w-]*):", line))]
    result = {}
    for n, (start, key) in enumerate(keys):
        end = keys[n + 1][0] if n + 1 < len(keys) else len(lines)
        if key in result:
            raise KitError("Duplicate OpenSpec top-level key: " + key)
        result[key] = "\n".join(lines[start:end])
    return result


def openspec_config_findings(root, p):
    if not openspec_applicable(root, p):
        return []
    path = safe(root, "openspec/config.yaml")
    def issue(code, message):
        return {"status": "PENDING", "code": code, "path": "openspec/config.yaml", "message": message}
    if not path.is_file() or not path.read_bytes().strip():
        return [issue("openspec-config-missing", "Write project schema, context and artifact rules; an unavailable CLI does not exempt configuration content.")]
    text = path.read_text(encoding="utf-8")
    try:
        sections = openspec_sections(text)
    except KitError as exc:
        return [issue("openspec-config-content", str(exc))]
    missing = []
    for key in ("schema", "context", "rules"):
        value = sections.get(key, "").split(":", 1)[-1]
        content = "\n".join(line for line in value.splitlines() if line.strip() and not line.lstrip().startswith("#")).strip()
        if content in {"", "|", ">", "{}", "[]", "null", "~", "''", '\"\"'} or FILL in content or re.search(r"\{\{\w+\}\}|<project[-_]name>|YOUR_PROJECT", content):
            missing.append(key)
    if missing:
        return [issue("openspec-config-content", "Fill substantive project configuration: " + ", ".join(missing))]
    context_lines = sections["context"].split(":", 1)[-1].splitlines()
    substantive = [line.strip().strip("\"'") for line in context_lines
                   if line.strip() and line.strip() not in {"|", ">", "|-", ">-"} and not line.lstrip().startswith("#")]
    if substantive and all(re.match(r"(?i)^(?:language|framework|schema|locale|stack|technology|语言|框架|技术栈)\s*:", line) for line in substantive):
        return [issue("openspec-config-content", "Framework/language alone is not project context; explain actual project responsibility, boundaries and authority.")]
    findings = []
    if re.search(r"^schema:\s*['\"]?spec-driven['\"]?\s*(?:#.*)?$", sections.get("schema", ""), re.MULTILINE):
        for key in ("proposal", "specs", "design", "tasks"):
            if not re.search(r"(?m)^\s+" + key + r":\s*\n\s+-\s*\S", sections["rules"]):
                findings.append(issue("openspec-config-rules", "Review actual spec-driven artifact rules for " + key))
    record = read_json(safe(root, ".ai/openspec-review.json"), {})
    if not record:
        findings.append(issue("openspec-config-unreviewed", "Review configuration against current project facts/rules; record actual review, not merely CLI initialization."))
    elif any(not safe(root, name).is_file() or digest(safe(root, name).read_bytes()) != expected for name, expected in record.get("inputs", {}).items()):
        findings.append(issue("openspec-config-stale", "Configuration, project facts, authority or policy changed; reconcile and re-review."))
    return findings


def openspec_record(root, p, reviewer):
    if not openspec_applicable(root, p):
        raise KitError("No OpenSpec authority/configuration is established; preserve the existing mapped workflow")
    if not reviewer.strip():
        raise KitError("Name the actual configuration reviewer")
    issues = openspec_config_findings(root, p)
    blocking = [x for x in issues if x["code"] not in {"openspec-config-unreviewed", "openspec-config-stale"}]
    if blocking:
        raise KitError(blocking[0]["message"])
    entry = entry_status(root, p)
    if any(x["code"] != "project-entry-gaps" for x in entry["findings"]):
        raise KitError("Review current source-backed project facts before reviewing OpenSpec configuration")
    facts = read_json(safe(root, ".ai/project-entry.json"))
    paths = ["openspec/config.yaml", "AGENTS.md", ".ai/project-entry.json", POLICY, p["paths"].get("standard", "docs/engineering-standard.md"), *facts["source_evidence"]]
    record = {"reviewer": reviewer, "recorded_at": now(), "inputs": {name: digest(safe(root, name).read_bytes()) for name in paths},
              "level": "agent-declared-configuration-content-review", "native_validation": "NOT_ASSESSED",
              "meaning": "Actual Agent must check YAML syntax, schema compatibility, factual context and consistency with authority; bounded guards/hashes cannot certify those semantics."}
    transact(root, {".ai/openspec-review.json": dump(record)})
    return {"status": "PASS", **record}


def openspec_refresh(root, p):
    if not openspec_applicable(root, p):
        raise KitError("Preserve the established non-OpenSpec workflow; no OpenSpec configuration is applicable")
    path = safe(root, "openspec/config.yaml")
    owned = read_json(safe(root, ".ai/openspec-generated.json"), {})
    if path.exists() and path.read_bytes().strip() and digest(path.read_bytes()) != owned.get("sha256"):
        raise KitError("Existing native/human OpenSpec configuration preserved. Reconcile it in place, retaining schema/rules/comments, then use openspec record --reviewer; do not overwrite or ask a routine tooling-choice question.")
    facts = read_json(safe(root, ".ai/project-entry.json"))
    if not facts:
        raise KitError("Curate project-entry facts before configuration refresh")
    # Validate facts and their currency before writing configuration.
    if any(x["code"] != "project-entry-gaps" for x in entry_status(root, p)["findings"]):
        raise KitError("Refresh reviewed project-entry evidence first")
    text = openspec_config_text(root, p, facts)
    transact(root, {"openspec/config.yaml": text, ".ai/openspec-generated.json": dump({"sha256": digest(text.encode())})})
    return {"status": "PENDING", "path": "openspec/config.yaml", "meaning": "Configuration generated from project facts; inspect syntax/schema/context/rules against project authority, then openspec record --reviewer with the actual reviewer. Native validation is separate."}


def baseline_orphan_findings(root, p, scope=None):
    """Discover current contract files and referenced contracts independently of the registry."""
    base = p["paths"]["baseline"]
    registered = read_json(safe(root, base + "/knowledge.json"), {"documents": {}})["documents"]
    candidates, referenced = set(), set()
    for path in safe(root, base).rglob("*.md"):
        name = path.relative_to(root).as_posix()
        if under(name, base + "/raw") or under(name, evidence_root(p)) or path.name.lower() == "readme.md":
            continue
        text = safe(root, name).read_text(encoding="utf-8")
        front = re.match(r"\A---\s*\n(.*?)\n---", text.lstrip("\ufeff"), re.DOTALL)
        native_contract = bool(front and re.search(r"(?m)^kind:\s*['\"]?contract['\"]?\s*$", front.group(1)))
        if under(name, base + "/contracts") or native_contract or knowledge_sections_present(p, "contract", text):
            candidates.add(name)
    for spec in safe(root, p["paths"]["specs"]).rglob("*.md"):
        for value in re.findall(r"(?im)^(?:Baseline|Source):\s*`?([^\s`]+)", spec.read_text(encoding="utf-8")):
            value = re.sub(r":L\d+(?:-L\d+)?$", "", value.split("#", 1)[0])
            if under(value, base) and safe(root, value).is_file() and value.endswith(".md"):
                text = safe(root, value).read_text(encoding="utf-8")
                if under(value, base + "/contracts") or knowledge_sections_present(p, "contract", text):
                    candidates.add(value)
                    referenced.add(value)
    return [{"status": "FAIL" if name in referenced else "PENDING", "code": "baseline-contract-unregistered", "path": name,
             "message": "Current specification references an unregistered contract; register and source-audit it." if name in referenced else "Contract exists outside the declared knowledge registry; explain/register its scope before claiming whole coverage."}
            for name in sorted(candidates - set(registered)) if not scope or any(under(name, prefix) for prefix in scope)]


BASELINE_INDEX_START = "<!-- agent-repo-kit:baseline-index:start -->"
BASELINE_INDEX_END = "<!-- agent-repo-kit:baseline-index:end -->"


def baseline_index_text(root, p):
    documents = knowledge_status(root, p)["documents"]
    lines = [BASELINE_INDEX_START, "## Current source-backed knowledge", "", "Generated navigation from current declarations and file freshness. Static review is not business-test execution.", "", "| Document | Kind | State | Evidence freshness | Current requirements |", "| --- | --- | --- | --- | --- |"]
    for item in sorted(documents, key=lambda x: x["document"]):
        link = os.path.relpath(item["document"], p["paths"]["baseline"]).replace(os.sep, "/")
        lines.append(f"| [{Path(item['document']).name}](<{link}>) | {item['kind']} | {item['state']} | {item['freshness']} | {', '.join(item.get('promoted_to', [])) or '—'} |")
    if not documents:
        lines.append("| No knowledge registered | — | pending | — | — |")
    lines += ["", "Unregistered contract scope:"]
    lines += ["- `" + item["path"] + "`: " + item["status"] for item in baseline_orphan_findings(root, p)] or ["- None discovered by the bounded contract scan; semantic capability completeness still requires source review."]
    lines += ["", "Current specifications: `" + p["paths"]["specs"] + "`. Use baseline spec-status / coverage-status / audit-status and onboarding-status --record after final edits.", BASELINE_INDEX_END]
    return "\n".join(lines) + "\n"


def baseline_index_refresh(root, p):
    path = safe(root, p["paths"]["baseline"] + "/README.md")
    old = path.read_bytes().decode("utf-8") if path.is_file() else "# Baseline\n\n"
    scaffold = "# Baseline\n\n" + ("Existing repository: inventory is pending review. Use baseline-repo; inventory alone is not an approved baseline.\n" if p["mode"] == "existing" else "New repository: no historical system is asserted. Build specifications from real requirements.\n")
    if old == scaffold:
        old = "# Baseline\n\n"
    if old.count(BASELINE_INDEX_START) != old.count(BASELINE_INDEX_END) or old.count(BASELINE_INDEX_START) > 1:
        raise KitError("Malformed Baseline navigation markers; preserve/merge human content before refresh")
    content = baseline_index_text(root, p)
    if BASELINE_INDEX_START in old:
        updated = old[:old.index(BASELINE_INDEX_START)] + content.rstrip("\n") + old[old.index(BASELINE_INDEX_END) + len(BASELINE_INDEX_END):]
    else:
        updated = old + ("\n" if old and not old.endswith("\n") else "") + "\n" + content
    transact(root, {p["paths"]["baseline"] + "/README.md": updated})
    return {"status": "PASS", "meaning": "Navigation refreshed; no new semantic review/test execution asserted."}


def baseline_index_findings(root, p):
    path = safe(root, p["paths"]["baseline"] + "/README.md")
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    expected = baseline_index_text(root, p).strip()
    if text.count(BASELINE_INDEX_START) != 1 or text.count(BASELINE_INDEX_END) != 1 or expected not in text:
        return [{"status": "PENDING", "code": "baseline-index-stale", "message": "Refresh Baseline navigation against actual current/retired/stale and unregistered knowledge; preserve native prose."}]
    return []


def knowledge_inline_destinations(text):
    """Read inline destinations, balancing parentheses in bare paths."""
    opener = re.compile(r"\[[^\]\n]*\]\(\s*")
    angle = re.compile(r"<([^>\n]+)>")
    # A title ends at the first unescaped quote matching its opener.
    closing = re.compile(r"""(?:\s+(?:"(?:[^"\\\n]|\\[^\n])*"|'(?:[^'\\\n]|\\[^\n])*'))?\s*\)""")
    offset = 0
    while start := opener.search(text, offset):
        offset = first = start.end()
        if wrapped := angle.match(text, first):
            target, end = wrapped[1], wrapped.end()
        else:
            end, depth = first, 0
            while end < len(text) and not text[end].isspace():
                char = text[end]
                if char == "\\" and text[end + 1:end + 2] in {"(", ")", "\\"}:
                    end += 2
                    continue
                if char == "(":
                    depth += 1
                elif char == ")":
                    if depth == 0:
                        break
                    depth -= 1
                end += 1
            if depth or end == first:
                continue
            target = re.sub(r"\\([()\\])", r"\1", text[first:end])
        if suffix := closing.match(text, end):
            offset = suffix.end()
            yield target


def knowledge_link_findings(root, p):
    """Check current local Markdown destinations, not historical/raw evidence prose."""
    base = p["paths"]["baseline"]
    registered = read_json(safe(root, base + "/knowledge.json"), {"documents": {}})["documents"]
    obsolete = {name for name, record in registered.items() if record.get("state") == "obsolete"}
    documents = {path.relative_to(root).as_posix()
                 for prefix in (base, p["paths"]["specs"]) for path in safe(root, prefix).rglob("*.md")
                 if not under(path.relative_to(root).as_posix(), evidence_root(p))
                 and not under(path.relative_to(root).as_posix(), base + "/raw")}
    documents.update({"AGENTS.md", p["paths"].get("context", "docs/project-context.md")})
    findings = []
    for name in sorted(documents - obsolete):
        path = safe(root, name)
        if not path.is_file(): continue
        text = re.sub(r"<!--.*?-->|`[^`\n]*`", "", markdown_structure(path.read_text(encoding="utf-8")), flags=re.S)
        destinations = list(knowledge_inline_destinations(text))
        destinations += [a or b for a, b in re.findall(r"(?m)^\s*\[[^\]\n]+\]:\s*(?:<([^>\n]+)>|([^\s]+))", text)]
        for target in sorted(set(destinations)):
            if target.startswith("#") or re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:|^//", target):
                continue
            target = unquote(target.split("#", 1)[0].split("?", 1)[0])
            if not target: continue
            relative = os.path.normpath(str(PurePosixPath(name).parent / target)).replace(os.sep, "/")
            try:
                exists = safe(root, relative).exists()
            except KitError:
                exists = False
            if not exists:
                findings.append({"status": "PENDING", "code": "knowledge-broken-link", "path": name,
                                 "target": target, "message": "Current navigation/evidence points to a missing or unsafe local destination; preserve historical snapshots and repair the current reference."})
    return findings + behavior_view_findings(root, p, documents - obsolete)


def source_case_comparison(answer, recorded):
    """Compare a declared pair with a separate sample without interpreting prose as JSON."""
    if not {"expected", "source_outcome"}.issubset(answer):
        return "source-case-unanswered"
    expected, observed = answer["expected"], answer["source_outcome"]
    if dump(expected) != dump(observed):
        return "source-case-contradicted"
    if dump(observed) == dump(recorded):
        return None
    if ((isinstance(observed, str) and isinstance(recorded, (dict, list)))
            or (isinstance(recorded, str) and isinstance(observed, (dict, list)))):
        return "source-case-format-mismatch"
    return "source-case-contradicted"


def source_case_status(root, p, map_record, coverage, behaviors):
    """Reconcile declared source-side questions with independently recorded Spec readbacks."""
    findings = []
    if not map_record or any(f["code"] == "capability-map-stale" for f in coverage["findings"]):
        return {"status": "PENDING", "registered": None, "answered": None, "findings": [
            {"status": "PENDING", "code": "source-case-map-unavailable", "message": "Record a current source capability map to establish the question set."}]}
    capabilities = read_json(safe(root, map_record["document"]))["capabilities"]
    answers = {}
    pending_links = {(f["unit"], f["capability"], f["case"]) for f in behaviors["findings"]
                     if f["code"] == "behavior-spec-review-required"}
    unavailable = {"behavior-inventory-missing", "behavior-evidence-invalid", "behavior-evidence-stale"}
    if not any(f["code"] in unavailable for f in behaviors["findings"]):
        _, inventory = behavior_data(root, p)
        bodies = {(record["id"], path.relative_to(root).as_posix()): record["raw"]
                  for path in safe(root, p["paths"]["specs"]).rglob("*.md")
                  for record in spec_records(path.read_text(encoding="utf-8"), path.parent.name)}
        for unit in inventory["units"]:
            requirement = unit.get("requirement")
            body = bodies.get((requirement, unit.get("spec_path")))
            if not body or unit["disposition"] != "current" or unit["confidence"] != "verified":
                continue
            cases = unit.get("acceptance_cases")
            if not isinstance(cases, list):
                continue
            for case in cases:
                if not isinstance(case, dict) or not isinstance(case.get("stimulus"), str):
                    continue
                valid = not any(acceptance_readback_findings({**unit, "acceptance_cases": [case]}, body))
                answers.setdefault((requirement, case["stimulus"]), []).append((case, valid, unit["id"]))
    registered = answered = 0
    for capability in capabilities:
        if capability["kind"] != "business":
            continue
        cases = capability.get("source_cases", [])
        if not cases:
            findings.append({"status": "PENDING", "code": "source-case-sample-missing", "capability": capability["id"],
                             "message": "Capture representative observable inputs and outcomes from source for this business capability."})
        for case in cases:
            registered += 1
            matches = [answer for req in capability.get("requirements", []) for answer in answers.get((req, case["stimulus"]), [])]
            compared = [answer for answer, _, _ in matches if answer.get("status") == "compared"]
            differences = {source_case_comparison(answer, case["source_outcome"]) for answer in compared}
            if "source-case-contradicted" in differences:
                code = "source-case-contradicted"
            elif "source-case-format-mismatch" in differences:
                code = "source-case-format-mismatch"
            elif matches and all(valid and (unit_id, capability["id"], case["id"]) not in pending_links
                                 for _, valid, unit_id in matches):
                answered += 1
                continue
            else:
                code = "source-case-unanswered"
            message = ("Prose and structured observations need a common comparison format. Preserve the original "
                       "observations and obtain a fresh prediction for the same observable fields."
                       if code == "source-case-format-mismatch" else
                       "Compare this exact input using current authoritative Spec wording and the recorded source outcome.")
            findings.append({"status": "FAIL" if code == "source-case-contradicted" else "PENDING",
                             "code": code, "capability": capability["id"], "case": case["id"], "message": message})
    return {"status": overall(findings, []) if registered or findings else "NOT_APPLICABLE",
            "registered": registered, "answered": answered, "findings": findings,
            "meaning": "Declared static answers for the recorded source sample. Sampling independence, exhaustiveness and runtime behavior require separate evidence."}


def onboarding_inputs(root, p):
    paths = {POLICY, MANIFEST, "AGENTS.md", ".ai/project-entry.json", ".ai/project-entry-review.json", ".ai/capability-coverage-review.json", ".ai/openspec-review.json", "openspec/config.yaml", p["paths"]["baseline"] + "/README.md", p["paths"]["baseline"] + "/knowledge.json", p["paths"]["baseline"] + "/audits.json"}
    paths.add(GENERATION_TASKS)
    paths.update(capability_sources(root, p))
    coverage_recorded = read_json(safe(root, ".ai/capability-coverage-review.json"), {})
    if coverage_recorded:
        paths.add(coverage_recorded["document"])
    behavior_review, _ = behavior_data(root, p)
    paths.add(".ai/behavior-review.json")
    paths.update(behavior_review.get("inputs", {}))
    paths.update(read_json(safe(root, MANIFEST), {}).get("files", {}))
    paths.update([p["paths"].get("standard", "docs/engineering-standard.md"), p["paths"].get("context", "docs/project-context.md")])
    for review in (".ai/project-entry-review.json", ".ai/openspec-review.json"):
        paths.update(read_json(safe(root, review), {}).get("inputs", {}))
    paths.update(path.relative_to(root).as_posix() for path in safe(root, p["paths"]["specs"]).rglob("*.md"))
    for item in knowledge_status(root, p)["documents"]:
        paths.update([item["document"], *item["sources"]])
        if item.get("decision"): paths.add(item["decision"])
    for item in baseline_orphan_findings(root, p): paths.add(item["path"])
    ledger = read_json(safe(root, p["paths"]["baseline"] + "/audits.json"), {"reports": {}})
    for report, item in ledger["reports"].items():
        paths.add(report)
        paths.update(item.get("inputs", {}))
    for name in inventory_files(root, p):
        if any(under(name, prefix) for prefix in p["test_paths"]): paths.add(name)
    return {name: digest(safe(root, name).read_bytes()) for name in sorted(paths) if safe(root, name).is_file()}


def finish_onboarding(root, p, result, record, initial_inputs):
    inputs = onboarding_inputs(root, p)
    findings = result["findings"]
    if inputs != initial_inputs:
        findings.append({"status": "PENDING", "code": "onboarding-inputs-changed", "message": "Inputs changed during the final declaration check; inspect and rerun."})
    final = read_json(safe(root, ".ai/runtime/final-onboarding.json"), {})
    if not record and (not final or final.get("inputs") != inputs):
        findings.append({"status": "PENDING", "code": "onboarding-final-check-stale" if final else "onboarding-final-check-missing", "message": "Run onboarding-status --record after final configuration, navigation, source-audit registration and artifact edits. This rechecks structure/content declarations, not business execution."})
    result["status"] = overall(findings, [])
    if "completion" in result:
        result["completion"] = "PARTIAL" if findings else "COMPLETE_DECLARED"
    result["structure_rechecked"] = True
    result["behavior_verification"] = "NOT_ASSESSED"
    if record:
        snapshot = {"created_at": now(), "kit_version": VERSION, "inputs": inputs, "result": result,
                    "scope": "Final asset/configuration/specification/registry/navigation/source-audit declaration checks; no business tests or native CLI executed."}
        transact(root, {".ai/runtime/final-onboarding.json": dump(snapshot)})
    return result


def onboarding_status(root, p, record=False):
    initial_inputs = onboarding_inputs(root, p)
    entry = entry_status(root, p)
    configuration = openspec_config_findings(root, p)
    if p["mode"] == "new":
        findings = entry["findings"] + configuration + structure_findings(root, p)
        result = {"status": overall(findings, []), "entry": entry, "configuration_status": overall(configuration, []), "artifact_link_status": overall(knowledge_link_findings(root, p), []), "findings": findings, "baseline": "NOT_APPLICABLE", "meaning": "No legacy baseline asserted; initial goals/specs/implementation require their own delivery verification."}
        return finish_onboarding(root, p, result, record, initial_inputs)
    coverage = coverage_status(root, p)
    behaviors = behavior_status(root, p)
    specs = baseline_spec_status(root, p)
    current_reports = {}
    audits = baseline_audit_status(root, p, current_reports=current_reports)
    expected = {"AGENTS.md", p["paths"]["baseline"] + "/README.md"} | {path.relative_to(root).as_posix() for path in safe(root, p["paths"]["specs"]).glob("**/*.md")}
    if safe(root, ".ai/project-entry.json").is_file():
        expected.add(".ai/project-entry.json")
    if openspec_applicable(root, p):
        expected.add("openspec/config.yaml")
    expected.update(item["path"] for item in baseline_orphan_findings(root, p))
    for item in knowledge_status(root, p)["documents"]:
        if item["state"] != "obsolete":
            expected.add(item["document"])
            if item.get("decision"):
                expected.add(item["decision"])
    coverage_recorded = read_json(safe(root, ".ai/capability-coverage-review.json"), {})
    source_cases = source_case_status(root, p, coverage_recorded, coverage, behaviors)
    if coverage_recorded:
        expected.add(coverage_recorded["document"])
    behavior_review, _ = behavior_data(root, p)
    if behavior_review:
        expected.add(behavior_review["document"])
    audited, audited_sources, topics, findings = set(), set(), set(), []
    for item in audits["reports"]:
        report = current_reports.get(item["report"])
        if report is None:
            continue
        audited.update(item["artifacts"])
        audited_sources.update(item["files"])
        checks = report.get("quality_checks", [])
        if not isinstance(checks, list):
            continue
        for check in checks:
            if (isinstance(check, dict) and check.get("status") == "PASS"
                    and isinstance(check.get("topic"), str)
                    and isinstance(check.get("checked"), str) and check["checked"].strip()):
                topics.add(check["topic"])
    production = set(capability_sources(root, p))
    missing_sources = sorted(production - audited_sources)
    if missing_sources:
        findings.append({"status": "PENDING", "code": "onboarding-production-unaudited", "paths": missing_sources,
                         "message": "Current source-first and recheck audit reports must account for every production input, not only the selected artifacts."})
    missing = sorted(expected - audited)
    if missing:
        findings.append({"status": "PENDING", "code": "onboarding-artifacts-unaudited", "paths": missing, "message": "Source audit must include project entry, capability map, explanations and current specs, not a token subset."})
    required_topics = {"project-entry", "capability-coverage", "spec-self-containment"}
    if required_topics - topics:
        findings.append({"status": "PENDING", "code": "onboarding-quality-unreviewed", "topics": sorted(required_topics - topics), "message": "Explicitly review project-specific entry, major capability omissions and whether specs are independently usable without Baseline."})
    verification_records = current_spec_records(root, p)
    verification = requirement_test_findings(root, p, verification_records, current=True)
    verification_targets = [] if verification_records else [{"status": "PENDING", "code": "current-verification-no-targets",
        "message": "No active current requirements were evaluated; an empty mapping check is not PASS."}]
    artifact_links = knowledge_link_findings(root, p)
    overall_findings = entry["findings"] + configuration + baseline_orphan_findings(root, p) + baseline_index_findings(root, p) + structure_findings(root, p) + coverage["findings"] + behaviors["findings"] + specs["findings"] + audits["findings"] + findings + verification
    overall_findings.extend(verification_targets)
    overall_findings.extend(source_cases["findings"])
    discovery = discovery_status(root, p)
    overall_findings.extend(discovery["findings"])
    readback = readback_status(root, p)
    overall_findings.extend(readback["findings"])
    generation = generation_admission(root, p)
    if generation is not None and generation["status"] != "DRAFTS_COMPLETE":
        overall_findings.append({"status": "PENDING", "code": "onboarding-l2-incomplete",
                                 "message": generation["reason"] + " Global closure remains pending; inspect baseline behavior-tasks status."})
    overall_findings = list({dump(item): item for item in overall_findings}.values())
    result = {"status": overall(overall_findings, []), "completion": "COMPLETE_DECLARED" if not overall_findings else "PARTIAL", "source_cases": source_cases,
            "discovery": discovery, "readback": readback, "entry_status": entry["status"], "configuration_status": overall(configuration, []), "coverage": coverage, "behavior_review": behaviors, "specification_status": specs["specification_status"],
            "audit_status": audits["status"], "source_audit_coverage": {"production_files": len(production),
                "audited_files": len(production & audited_sources), "pending_files": len(missing_sources)}, "artifact_link_status": overall(artifact_links, []), "verification_mapping_status": overall(verification + verification_targets, []),
            "verification_requirement_count": len(verification_records), "findings": overall_findings,
            "execution": "Not assessed by this quality declaration; cite actual build/test/external runs separately. Compilation is not business testing.",
            "verification_gaps": {"missing_mapping_count": len(verification), "missing_mapping_by_spec": {path: sum(item.get("path") == path for item in verification) for path in sorted({item.get("path", "") for item in verification})}},
            "structure_rechecked": True, "behavior_verification": "NOT_ASSESSED",
            "meaning": "Current declared onboarding quality and coverage, not zero defects or runtime verification. init-report.json is a historical setup snapshot."}
    if generation is not None:
        result["generation"] = generation
    return finish_onboarding(root, p, result, record, initial_inputs)


def source_review_dependency_index(root, sources, preferred=()):
    """Conservative import/include navigation, including callers outside the selected capability."""
    edges, limitations, line_counts = [], [], {}
    def resolve(token, suffixes, consumer=None):
        targets = [path for path in sources if any(path == token + ext or path.endswith("/" + token + ext) for ext in suffixes)]
        if consumer:
            relative = str(PurePosixPath(consumer).parent / token)
            direct = [path for path in sources if any(path == relative + ext for ext in suffixes)]
            if direct: targets = direct
        return sorted(set(targets))
    def add(consumer, line, token, targets, kind, call_lines=()):
        targets = [path for path in targets if path != consumer]
        if not targets: return  # External imports are not an inferred local dependency.
        identity = "EDGE-" + digest(dump([consumer, line, token, kind, targets]).encode())[:20]
        edges.append({"id": identity, "consumer": consumer, "reference": f"{consumer}:L{line}", "module": token,
                      "kind": kind, "producer": targets[0] if len(targets) == 1 else None,
                      "candidate_producers": targets, "call_references": [f"{consumer}:L{n}" for n in sorted(set(call_lines))[:8]],
                      "unshown_call_count": max(0, len(set(call_lines)) - 8), "consumer_sha256": sources[consumer],
                      "producer_hashes": {path: sources[path] for path in targets}})
    preferred = set(preferred); scanned_bytes = 0
    for path, sha in sorted(sources.items(), key=lambda item: (item[0] not in preferred, item[0])):
        suffix = Path(path).suffix.lower()
        if path not in preferred and suffix not in {".py", ".java"} and _hazard_language_for_suffix(suffix) != "c_cpp":
            continue
        try:
            source = safe(root, path)
            size = source.stat().st_size
            if size > 1024 * 1024 or scanned_bytes + size > 24 * 1024 * 1024:
                limitations.append({"path": path, "reason": "Dependency scan byte budget; inspect this path separately."})
                continue
            content = source.read_bytes(); scanned_bytes += len(content)
            if digest(content) != sha or len(content) > 1024 * 1024 or b"\0" in content:
                raise ValueError("changed, oversized or binary source")
            raw = content.decode("utf-8")
            line_counts[path] = len(physical_source_lines(raw))
        except (OSError, UnicodeError, ValueError, KitError):
            limitations.append({"path": path, "reason": "Dependency clues unavailable (changed, oversized, unreadable or non-text input)."})
            continue
        if suffix == ".py":
            try: tree = ast.parse(raw)
            except SyntaxError:
                limitations.append({"path": path, "reason": "Dependency clues unavailable: Python parse failed."}); continue
            calls = [(n.lineno, ast.unparse(n.func)) for n in ast.walk(tree) if isinstance(n, ast.Call)]
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    items = [(a.name, a.asname or a.name, None) for a in node.names]
                elif isinstance(node, ast.ImportFrom):
                    prefix = node.module or ""
                    if node.level:
                        parent = PurePosixPath(path).parent
                        for _ in range(node.level - 1): parent = parent.parent
                        prefix = ".".join((*parent.parts, *(prefix.split(".") if prefix else [])))
                    items = [(prefix, a.asname or a.name, a.name) for a in node.names]
                else: continue
                for module, alias, member in items:
                    token = module.replace(".", "/")
                    targets = resolve(token, (".py", "/__init__.py")) if token else []
                    if member and member != "*":
                        member_targets = resolve((token + "/" if token else "") + member, (".py", "/__init__.py"))
                        if member_targets: targets = member_targets
                    lines = [number for number, name in calls if name == alias or name.startswith(alias + ".")]
                    add(path, node.lineno, module + ("." + member if member else ""), targets, "python-import-candidate", lines)
        elif suffix == ".java":
            for number, line in enumerate(physical_source_lines(assertion_code_mask(raw, suffix) or ""), 1):
                match = re.search(r"^\s*import\s+(?:static\s+)?([\w.]+)\s*;", line)
                if match:
                    parts = match.group(1).split("."); targets = resolve("/".join(parts), (".java",))
                    if not targets and len(parts) > 1: targets = resolve("/".join(parts[:-1]), (".java",))
                    add(path, number, match.group(1), targets, "java-import-candidate")
        elif _hazard_language_for_suffix(suffix) == "c_cpp":
            for number, line in enumerate(physical_source_lines(raw), 1):
                match = re.match(r'^\s*#\s*include\s+"([^"\n]+)"', line)
                if match: add(path, number, match.group(1), resolve(match.group(1), ("",), path), "c-include-candidate")
    return sorted(edges, key=lambda e: (e["consumer"], e["reference"], e["id"])), limitations, line_counts


def source_review_cue(cue, cases=()):
    line = int(cue["reference"].rsplit(":L", 1)[1]); linked = []
    for case in cases:
        if case.get("path") != cue["path"]: continue
        ranges = re.findall(re.escape(cue["path"]) + r":L(\d+)(?:-L?(\d+))?\b", case.get("reference", ""))
        if any(int(a) <= line <= int(b or a) for a, b in ranges):
            linked.append({"id": case["id"], "outcome_fields": case.get("outcome_fields", []),
                           "association": "anchor-overlap-only-not-semantic-proof"})
    expr = work_packet_text(cue["expression"], 160)
    return {"id": cue["id"], "path": cue["path"], "reference": cue["reference"], "line": line,
            "kind": cue["kind"], "owner": work_packet_text(cue.get("owner", ""), 160)["text"],
            "source_sha256": cue["source_sha256"], "expression": expr["text"], "expression_complete": expr["complete"],
            "expression_sha256": expr["sha256"], "linked_case_anchors": linked,
            "contrast_status": "REVIEW_REQUIRED" if linked else "NO_LINKED_CASE_ANCHOR"}


def source_review_plan(root, p, paths, cases=(), limit=64):
    """Independent clues are navigation, never a denominator of reachable behaviors."""
    production = capability_sources(root, p); owned = set(paths)
    edges, dependency_limits, lines = source_review_dependency_index(root, production, owned)
    relevant = [e for e in edges if e["consumer"] in owned or owned.intersection(e["candidate_producers"])]
    neighbors = sorted({path for e in relevant for path in [e["consumer"], *e["candidate_producers"]]} - owned)
    chosen = neighbors[:4]
    scan = discovery_scan(root, p, sorted(owned.union(chosen)))
    by_path = {path: [] for path in sorted(owned.union(chosen))}
    for cue in scan["candidates"] + scan["decision_hazards"]:
        by_path[cue["path"]].append(source_review_cue(cue, cases))
    for rows in by_path.values():
        rows.sort(key=lambda c: (c["kind"] in {"entry", "source-review"}, c["line"], c["id"]))
    cues = []
    for index in range(max((len(items) for items in by_path.values()), default=0)):
        for path in sorted(by_path):
            if index < len(by_path[path]): cues.append(by_path[path][index])
            if len(cues) == limit: break
        if len(cues) == limit: break
    counts = {path: len(rows) for path, rows in by_path.items()}
    shown = {path: sum(c["path"] == path for c in cues) for path in counts}
    limitations = scan["limitations"] + dependency_limits
    unavailable = sorted(set(by_path) - set(scan["sources"]))
    return {"cues": cues, "source_hashes": scan["sources"], "owned_source_paths": sorted(owned),
            "neighbor_sources": chosen, "unshown_neighbor_sources": neighbors[4:], "counts_by_path": counts,
            "unshown_by_path": {path: counts[path] - shown[path] for path in counts}, "unavailable_paths": unavailable,
            "line_counts": {path: lines.get(path, 0) for path in by_path}, "cross_source_edges": relevant[:64],
            "cross_source_edge_count": len(relevant), "unshown_edge_count": max(0, len(relevant) - 64),
            "limitations": limitations[:64], "limitation_count": len(limitations),
            "unshown_limitation_paths": sorted({item["path"] for item in limitations[64:]}),
            "dependency_scope": "Python imports, explicit Java imports, and quoted C/C++ includes only; other relationships and dynamic dispatch are not assessed.",
            "cross_source_review": "PENDING" if relevant or limitations else "NOT_ASSESSED",
            "semantic_completeness": "NOT_ASSESSED", "full_index": "ark baseline discover --source <path> --offset 0 --limit 64; use returned index_sha256 with --expected-index-sha256 for continuation",
            "instructions": "Inspect source context and follow each distinct reachable decision, nearest contrasting input/state, caller and downstream observable result. An anchor overlap or same capability does not prove the case covers either branch. Group equivalent clues; justify irrelevant or unreachable clues. Imports/includes are not verified calls. Unshown, ambiguous and unavailable paths remain unresolved; never infer semantic coverage from cues."}


def source_review_requests(plan):
    """Choose bounded contextual windows; favor downstream/caller evidence and unlinked decisions."""
    seen = set()
    candidates = sorted(plan["cues"], key=lambda c: (c["path"] not in plan["neighbor_sources"],
                        c["kind"] not in {"exception", "return", "condition-false", "condition-true"},
                        bool(c["linked_case_anchors"]), c["path"], c["line"]))
    for cue in candidates:
        if cue["kind"] in {"entry", "source-review"}: continue
        first, last = max(1, cue["line"] - 1), min(plan["line_counts"].get(cue["path"], 0), cue["line"] + 3)
        if last < first: continue
        key = (cue["path"], first, last)
        if key not in seen:
            seen.add(key)
            yield {"path": cue["path"], "reference": f"{cue['path']}:L{first}-L{last}", "origin": "source-decision/" + cue["kind"]}


def check_source_review_hashes(plan, hashes):
    for edge in plan["cross_source_edges"]:
        for path, sha in {edge["consumer"]: edge["consumer_sha256"], **edge["producer_hashes"]}.items():
            if path in plan["source_hashes"] and plan["source_hashes"][path] != sha:
                raise KitError("Source changed between dependency and clue scans; rerun before reviewing")
    for path, sha in plan["source_hashes"].items():
        if path in hashes and hashes[path] != sha:
            raise KitError("Source changed during packet assembly; rerun before reviewing source clues")


def source_review_order(requests, plan):
    authored = [r for r in requests if r.get("reference")]; discovered = list(source_review_requests(plan)); result = []
    # Alternate old evidence and independently selected context, so neither starves the other.
    for i in range(max(len(authored), len(discovered))):
        if i < len(discovered): result.append(discovered[i])
        if i < len(authored): result.append(authored[i])
    return result + [r for r in requests if not r.get("reference")]


def challenge_source_requests(requests, plan):
    """Give each required path an initial window before spending budget on repeats."""
    required = sorted(set(plan["owned_source_paths"]) | set(plan["neighbor_sources"]))
    ordered = source_review_order(requests, plan)
    first = []
    for path in required:
        match = next((r for r in ordered if r["path"] == path), None)
        first.append(match if match else {"path": path, "origin": "source-review-context"})
    return first + ordered


def challenge_packaging(plan, excerpts, hashes):
    """READY introduces the input, not semantic coverage; unresolved navigation stays pending."""
    required = sorted(set(plan["owned_source_paths"]) | set(plan["neighbor_sources"]))
    observed = {item["path"] for item in excerpts["excerpts"] if hashes.get(item["path"]) == item["sha256"]}
    missing = sorted(set(required) - observed)
    ambiguous = [edge["id"] for edge in plan["cross_source_edges"] if edge["producer"] is None]
    pending = bool(missing or ambiguous or plan["unshown_neighbor_sources"] or plan["unshown_edge_count"])
    return {"status": "PENDING" if pending else "READY", "required_source_paths": required,
            "excerpt_source_paths": sorted(observed), "missing_source_paths": missing,
            "ambiguous_edge_ids": ambiguous, "unshown_neighbor_sources": plan["unshown_neighbor_sources"],
            "unshown_edge_count": plan["unshown_edge_count"],
            "next_source_paths": sorted(set(missing) | set(plan["unshown_neighbor_sources"])),
            "meaning": "Packaging requires an exact current excerpt per identified source; it does not prove all decision paths or semantic coverage. Inspect omitted ranges or unresolved edges before completing review."}


def work_packet_text(value, limit=600):
    """Bound authored prose explicitly; never offer a shortened value as a replacement."""
    raw = (value if isinstance(value, str) else dump(value)).encode("utf-8")
    return {"text": raw[:limit].decode("utf-8", errors="ignore"), "complete": len(raw) <= limit,
            "bytes": len(raw), "sha256": digest(raw)}


def work_packet_excerpts(root, requests, hashes, max_bytes, max_excerpts):
    """Copy bounded, numbered source windows; report every omitted request and line range."""
    excerpts, omitted, used, seen, loaded = [], [], 0, set(), {}
    for request in requests:
        name, reference = request["path"], request.get("reference")
        key = (name, reference)
        if key in seen: continue
        seen.add(key)
        base = {"path": name, "reference": reference, "origin": request["origin"]}
        if hashes.get(name) is None:
            omitted.append({**base, "reason": "source-unavailable"})
            continue
        if len(excerpts) >= max_excerpts or used >= max_bytes:
            omitted.append({**base, "reason": "excerpt-budget"})
            continue
        if name not in loaded:
            path = safe(root, name)
            content = path.read_bytes() if path.is_file() else b""
            failure = None
            if digest(content) != hashes[name]: failure = "input-changed-during-packet"
            try:
                if b"\0" in content: raise ValueError("binary")
                lines = physical_source_lines(content.decode("utf-8"), keepends=True)
            except (UnicodeError, ValueError):
                lines, failure = [], failure or "non-text-source"
            loaded[name] = (len(content), lines, failure)
        file_bytes, lines, failure = loaded[name]
        if failure:
            omitted.append({**base, "reason": failure, "sha256": hashes[name]})
            continue
        if not lines:
            omitted.append({**base, "reason": "empty-source"})
            continue
        if reference:
            ranges = [(int(a), int(b or a)) for a, b in re.findall(
                r"(?<![\w./-])" + re.escape(name) + r":L(\d+)(?:-L?(\d+))?\b", html.unescape(reference))]
            if not ranges or any(not 1 <= first <= last <= len(lines) for first, last in ranges):
                omitted.append({**base, "reason": "invalid-or-stale-anchor"})
                continue
        else:
            ranges = [(1, len(lines))]
        for first, last in ranges:
            if len(excerpts) >= max_excerpts or used >= max_bytes:
                omitted.append({**base, "reason": "excerpt-budget", "lines": [first, last]})
                continue
            chosen, size = [], 0
            for line in lines[first - 1:min(last, first + 31)]:
                length = len(line.encode("utf-8"))
                if used + size + length > max_bytes: break
                chosen.append(line)
                size += length
            if not chosen:
                omitted.append({**base, "reason": "line-exceeds-remaining-byte-budget", "lines": [first, last]})
                continue
            end = first + len(chosen) - 1
            excerpts.append({**base, "sha256": hashes[name], "lines": [first, end],
                             "text": "".join(chosen), "bytes": size,
                             "anchor_check": "line-range-only" if reference else "unanchored-file-start",
                             "file_lines": len(lines), "file_bytes": file_bytes,
                             "unshown_file_lines": [[a, b] for a, b in ((1, first - 1), (end + 1, len(lines))) if a <= b]})
            used += size
            if end < last:
                omitted.append({**base, "reason": "window-or-byte-budget", "lines": [end + 1, last]})
    return {"excerpts": excerpts, "omitted": omitted, "source_bytes_shown": used,
            "max_source_bytes": max_bytes, "max_excerpts": max_excerpts, "max_lines_per_excerpt": 32,
            "meaning": "Exact source windows only. Unshown lines and dependencies must be inspected before conclusions; valid line numbers do not prove an old anchor's meaning is current."}


def work_packet_draft(document, capability, unit=None):
    """Offer missing authoring slots, never invented observations or a verified replacement."""
    template = {"id": None, "capability": capability, "owner": None, "trigger": None, "condition": None,
                "outcome": None, "confidence": "unknown", "disposition": "gap", "reason": None,
                "depends_on": [], "evidence": [], "dimensions": {name: {"status": "unknown", "reason": None}
                for name in sorted(BEHAVIOR_DIMENSIONS)}, "challenge": {"counterexample": None, "alternative": None,
                "result": "unknown", "reason": None}, "verification": "unverified", "tests": []}
    patch = {key: value for key, value in template.items() if unit is None or key not in unit}
    if unit is not None: patch["id"] = unit["id"]
    return {"document": document, "mode": "fill-missing-fields" if unit else "append-authored-unit",
            "unit_seed": patch, "missing_fields": sorted(key for key in template if not unit or key not in unit),
            "record_ready": False,
            "meaning": "Author concrete source observations in the existing inventory; preserve existing IDs, fields and human text. Nulls and empty evidence are incomplete prompts, not facts. Enrich dimensions/challenge/assertions before behavior-record; this packet records no review."}


DECISION_WRITER = "decision_writer"


def decision_paths(p):
    paths = p["paths"]
    baseline = paths["baseline"]
    return {role: repository_path(paths.get(key, f"{baseline}/{default}")).as_posix()
            for role, key, default in (("source", "questions", "questions.json"),
                                       ("summary", "decision_view", "questions.md"),
                                       ("details", "decision_details", "decision-details.md"))}


def decision_destinations(root, p, *, optional=False):
    roles = decision_paths(p)
    paths = tuple(roles.values())
    for index, path in enumerate(paths):
        if any(under(path, other) or under(other, path) for other in paths[index + 1:]):
            raise KitError(f"Decision source and views must be distinct files: {path}")
    policy_paths = p["paths"]
    protected = {".git", ".ai", ".github", "hack/ai", "AGENTS.md", "README.md", "CLAUDE.md",
                 "openspec/specs", "openspec/changes", "openspec/config.yaml", "docs/adr", "docs/decisions",
                 "docs/project-context.md", "docs/engineering-standard.md", *AGENT_DIRS.values()}
    protected.update(policy_paths[key] for key in ("specs", "changes", "adr", "templates", "context",
                                                   "standard", "evidence", "capability_index") if key in policy_paths)
    protected.update(policy_paths["baseline"] + "/" + name
                     for name in ("README.md", "knowledge.json", "coverage.json", "audits.json", "raw", "snapshots"))
    protected = {repository_path(path).as_posix() for path in protected}
    for role, relative in roles.items():
        if any(under(relative, path) or under(path, relative) for path in protected):
            if optional:
                return None
            raise KitError(f"Decision {role} targets a protected project asset: {relative}")
        path = safe(root, relative)
        if (path.exists() and (not path.is_file() or path.stat().st_nlink != 1)
                or any(parent.exists() and not parent.is_dir() for parent in path.parents)):
            raise KitError(f"Decision {role} needs a distinct regular file: {relative}")
    return roles


def decision_file_bytes(root, relative):
    target = safe(root, relative)
    if target.is_file():
        return target.read_bytes()
    if target.exists():
        raise KitError(f"Expected a decision file at {relative}")
    return None


def decision_bindings(roles, snapshot):
    return {role: {"path": path, "sha256": None if snapshot[path] is None else digest(snapshot[path])}
            for role, path in roles.items()}


def decision_unowned(path):
    return KitError(f"{path} has no Kit decision write authorization or uses a native file format. "
                    "Use the project's existing decision workflow, then read it with ark decision list. "
                    "For an existing Kit v1 ledger, inspect ark decision migrate.")


def kit_decision_ledger(raw):
    # Recognizing a format allows safe parsing, never grants mutation authority.
    if raw is None:
        return None
    try:
        ledger = document_policy_json(raw)
    except (KitError, ValueError, TypeError):
        return None
    if (not isinstance(ledger, dict) or set(ledger) != {"schema_version", "questions"}
            or type(ledger["schema_version"]) is not int or ledger["schema_version"] != 1
            or not isinstance(ledger["questions"], list)):
        return None
    seen = set()
    fields = {"id", "category", "question", "scope", "status", "history", "options", "recommendation", "owner",
              "outcome", "reviewer", "evidence"}
    for item in ledger["questions"]:
        if (not isinstance(item, dict) or item.keys() - fields or not isinstance(item.get("id"), str)
                or not re.fullmatch(r"[A-Z][A-Z0-9-]*", item["id"]) or item["id"] in seen
                or item.get("status") not in ("open", "resolved")
                or not isinstance(item.get("question"), str) or not item["question"].strip()
                or not isinstance(item.get("scope"), list) or not item["scope"]
                or not all(isinstance(path, str) and path for path in item["scope"])
                or not isinstance(item.get("options", []), list)
                or not all(isinstance(option, str) for option in item.get("options", []))
                or not isinstance(item.get("history", []), list)
                or not all(isinstance(event, dict) for event in item.get("history", []))):
            return None
        seen.add(item["id"])
    return ledger


def decision_listing(root, p):
    path = decision_paths(p)["source"]
    raw = decision_file_bytes(root, path)
    if raw is None:
        return {"status": "PENDING", "provider": "unavailable", "path": path,
                "meaning": "The mapped decision source is missing. Recover it through the project workflow."}
    ledger = kit_decision_ledger(raw) if path.endswith(".json") else None
    if ledger is not None:
        return {**ledger, "path": path}
    result = {"status": "PASS", "provider": "native-file", "path": path,
              "meaning": "Read-only project source. Use the native decision workflow for changes."}
    if path.endswith(".json"):
        try:
            result["data"] = json.loads(raw)
            return result
        except (ValueError, UnicodeError):
            pass
    try:
        result["content"] = raw.decode("utf-8")
    except UnicodeError:
        result["format"] = "opaque"
    return result


def decision_snapshot(root, p):
    selected = decision_paths(p)
    path = selected["source"]
    policy_raw = decision_file_bytes(root, POLICY)
    current = document_policy_json(policy_raw) if policy_raw is not None else None
    if not isinstance(current, dict) or decision_paths(current) != selected:
        raise KitError(f"Decision mappings changed while reading {path}; review the current policy before writing")
    roles = decision_destinations(root, current)
    snapshot = {relative: decision_file_bytes(root, relative) for relative in (*roles.values(), MANIFEST)}
    snapshot[POLICY] = policy_raw
    manifest = document_policy_json(snapshot[MANIFEST]) if snapshot[MANIFEST] is not None else None
    if (not isinstance(manifest, dict) or type(manifest.get("schema_version")) is not int or manifest["schema_version"] != 1
            or not isinstance(manifest.get("files"), dict) or "hack/ai/ark.py" not in manifest["files"]):
        raise decision_unowned(path)
    return roles, snapshot, manifest


def decision_manifest_record(origin, roles, snapshot):
    return {"origin": origin, "files": decision_bindings(roles, snapshot)}


def decision_checkout_matches(root, snapshot, bindings):
    """Prove an exact EOL conversion of an authorized blob using committed attributes."""
    if any(snapshot[path] is None or not isinstance(sha, str) for path, sha in bindings.items()):
        return False
    attributes = {(parent / ".gitattributes").as_posix()
                  for path in bindings for parent in PurePosixPath(path).parents}
    paths = bindings.keys() | attributes
    revision = native_scope_revision(root)
    if not revision:
        return False
    try:
        committed = {}
        entries = git(root, "--literal-pathspecs", "ls-tree", "-r", "-z", revision, "--", *sorted(paths))
        for entry in entries.split(b"\0"):
            if entry:
                header, name = entry.split(b"\t", 1)
                mode, _, object_id = header.split()
                committed[os.fsdecode(name)] = (mode, object_id)
        with tempfile.TemporaryDirectory(prefix="ark-decision-checkout-") as temporary:
            index = StagedCheckoutTree(root, Path(temporary), paths)
            if committed != index.entries:
                return False
            attribute_bytes = {path: decision_file_bytes(root, path) for path in attributes}
            with index.read_inputs():
                for path, content in attribute_bytes.items():
                    mode, object_id = committed.get(path, (None, None))
                    if mode is None and content is None:
                        continue
                    if mode not in index.regular:
                        return False
                    raw = index.raw_blob(object_id)
                    if raw != content and (b"\r" in raw or raw.replace(b"\n", b"\r\n") != content
                                           or index.checkout_attributes(path).get(b"eol") != b"crlf"
                                           or index.checkout_bytes(path, object_id) != content):
                        return False
                for path, approved in bindings.items():
                    mode, object_id = committed.get(path, (None, None))
                    if mode not in index.regular or (mode == b"100755") != bool(safe(root, path).stat().st_mode & 0o111):
                        return False
                    blob = index.raw_blob(object_id)
                    if b"\r" in blob or b"\n" not in blob:
                        return False
                    crlf = blob.replace(b"\n", b"\r\n")
                    checkout = index.checkout_attributes(path)
                    pair = {b"crlf": (blob, crlf), b"lf": (crlf, blob)}.get(checkout.get(b"eol"))
                    if (checkout.get(b"text") == b"unset" or pair is None or digest(pair[0]) != approved
                            or pair[1] != snapshot[path]
                            or index.checkout_bytes(path, object_id) != snapshot[path]):
                        return False
        if native_scope_revision(root) != revision:
            return False
    except (KitError, LegacyFingerprintUnavailable, OSError, ValueError):
        return False
    snapshot.update(attribute_bytes)
    return True


def require_decision_writer(root, manifest, roles, snapshot):
    record = manifest.get(DECISION_WRITER)
    if not isinstance(record, dict) or record.get("origin") not in ("installation", "explicit-migration"):
        raise decision_unowned(roles["source"])
    bound = record.get("files")
    if not isinstance(bound, dict) or set(bound) != set(roles):
        raise decision_unowned(roles["source"])
    expected = decision_bindings(roles, snapshot)
    conversions = {}
    for role, binding in expected.items():
        actual = bound[role]
        if not isinstance(actual, dict) or set(actual) != {"path", "sha256"} or actual["path"] != binding["path"]:
            raise KitError(f"Decision {role} mapping no longer matches the installed write authorization: {binding['path']}")
        if actual != binding or role == "source" and binding["sha256"] is None:
            conversions[role] = actual
    if conversions and not decision_checkout_matches(root, snapshot, {binding["path"]: binding["sha256"]
                                                                        for binding in conversions.values()}):
        role, binding = next(iter(conversions.items()))
        raise KitError(f"Decision {role} changed or its reviewed bytes are unavailable: {binding['path']}. "
                       "Preserve the file and restore the authorized version before retrying.")
    return record["origin"]


def decision_migrate(root, p, confirmation=None):
    def migrate():
        roles, snapshot, manifest = decision_snapshot(root, p)
        source = roles["source"]
        ledger = kit_decision_ledger(snapshot[source]) if source.endswith(".json") else None
        if ledger is None:
            raise decision_unowned(source)
        bound = decision_bindings(roles, snapshot)
        token = digest(dump(bound).encode("utf-8"))
        if confirmation is not None and confirmation != token:
            raise KitError(f"Decision migration for {source} is stale; inspect ark decision migrate again")
        changed = False
        if DECISION_WRITER in manifest:
            require_decision_writer(root, manifest, roles, snapshot)
        else:
            views = {roles[role]: content.encode("utf-8") for role, content in render_decision_views(source, ledger).items()}
            conversions = {path: digest(content) for path, content in views.items()
                           if snapshot[path] is not None and snapshot[path] != content}
            if conversions and not decision_checkout_matches(root, snapshot, conversions):
                raise KitError(f"Preserve the existing views at {', '.join(conversions)}; "
                               "choose unused mapped paths before migration")
            if confirmation is not None:
                manifest[DECISION_WRITER] = decision_manifest_record("explicit-migration", roles, snapshot)
                transact(root, {MANIFEST: dump(manifest)}, expected=snapshot)
                changed = True
        return {"status": "PASS", "path": source, "files": bound, "confirmation": token, "changed": changed,
                "meaning": "Review these exact paths and byte digests before explicitly choosing the Kit writer."}

    if confirmation is None:
        return migrate()
    with lock(root):
        return migrate()


def render_decision_views(path, ledger):
    rows = ["# Questions and decisions", "", f"Generated from `{path}`; edit the ledger through explicit records, not this view.", "", "| ID | Category | Status | Question | Outcome |", "| --- | --- | --- | --- | --- |"]
    for item in ledger["questions"]:
        cells = [str(item.get(key, "")).replace('|', '\\|').replace('\n', ' ') for key in ("id", "category", "status", "question", "outcome")]
        rows.append("| " + " | ".join(cells) + " |")
    cards = ["# Decision details", "", f"Generated from `{path}`; this view is not a second status source.", ""]
    for item in ledger["questions"]:
        cards += ["## " + item['id'], item.get('question', ''), "", "Status: " + item.get('status', 'unknown'), "Owner: " + str(item.get('owner') or 'not assigned')]
        cards += ["- " + option for option in item.get('options', [])]
        cards += ["Recommendation: " + str(item.get('recommendation') or 'not established'), "Outcome: " + str(item.get('outcome') or 'unresolved'), ""]
    return {"summary": "\n".join(rows) + "\n", "details": "\n".join(cards)}


def decision_record(root, p, identity, category=None, question=None, scope=None, evidence=None, outcome=None,
                    reviewer=None, options=None, recommendation=None, owner=None):
    with lock(root):
        roles, snapshot, manifest = decision_snapshot(root, p)
        path = roles["source"]
        origin = require_decision_writer(root, manifest, roles, snapshot)
        ledger = kit_decision_ledger(snapshot[path]) if path.endswith(".json") else None
        if ledger is None:
            raise decision_unowned(path)
        if not re.fullmatch(r"[A-Z][A-Z0-9-]*", identity):
            raise KitError("Use an existing stable uppercase decision ID")
        existing = next((item for item in ledger["questions"] if item.get("id") == identity), None)
        if outcome is None:
            if existing or not question or not scope:
                raise KitError("A new question needs a unique ID, concrete question and scope")
            for relative in scope:
                if relative != ".": safe(root, relative)
            existing = {"id": identity, "category": category, "question": question, "scope": scope, "status": "open", "history": [], "options": options or [], "recommendation": recommendation, "owner": owner}
            ledger["questions"].append(existing)
        else:
            if not existing or not reviewer or not evidence:
                raise KitError("Resolve an existing item with an actual reviewer and evidence")
            for relative in evidence:
                if not safe(root, relative).is_file(): raise KitError(f"Decision evidence missing: {relative}")
            existing.setdefault("history", []).append({key: value for key, value in existing.items() if key != "history"})
            existing.update(status="resolved", outcome=outcome, reviewer=reviewer,
                            evidence={relative: digest(safe(root, relative).read_bytes()) for relative in evidence})
        writes = {path: dump(ledger)}
        if kit_decision_ledger(writes[path].encode("utf-8")) is None:
            raise KitError(f"Decision record does not conform to the Kit ledger format: {path}")
        writes.update({roles[role]: content for role, content in render_decision_views(path, ledger).items()})
        next_bytes = {relative: contents.encode("utf-8") for relative, contents in writes.items()}
        manifest[DECISION_WRITER] = decision_manifest_record(origin, roles, next_bytes)
        writes[MANIFEST] = dump(manifest)
        transact(root, writes, expected=snapshot)
        return {"status": "PASS", "id": identity, "state": existing["status"],
                "meaning": "Decision declaration recorded; not independent approval"}
# Shared provenance for current contracts and accepted decisions.


def governance_source(root):
    shallow = git(root, "rev-parse", "--is-shallow-repository", optional=True)
    return "local" if shallow is None else "shallow" if shallow.strip() == b"true" else "git"


def sealed_governance(record):
    return {"record": record, "sha256": digest(dump(record).encode())}


def local_governance(root):
    ledger = read_json(safe(root, ".ai/established.json"), {})
    receipt = ledger.get("governance", {})
    record = receipt.get("record") if isinstance(receipt, dict) else None
    if (not isinstance(record, dict) or record.get("schema_version") != 1
            or any(not isinstance(record.get(key), dict) for key in ("adrs", "agreements", "files"))
            or receipt.get("sha256") != digest(dump(record).encode())):
        return None
    return record


def accepted_adr_identity(content):
    text = content.decode("utf-8")
    return digest(adr_body(text).encode()) if (adr_status(text) or (None,))[0] == "Accepted" else None


def local_governance_capture(root, p):
    """Called only during an original installation, before writing the established ledger."""
    agreements = {key: stored_performance_entry(root, row) for key, row in performance_catalog(root, p, tolerate_incomplete=True, complete=True).items()}
    adrs = {}
    for path in sorted(safe(root, p["paths"]["adr"]).rglob("*.md")):
        relative = path.relative_to(root).as_posix()
        identity = accepted_adr_identity(safe(root, relative).read_bytes())
        if identity:
            adrs[relative] = identity
    files = {path: value["sha256"] for path, value in inventory_files(root, p).items()}
    return sealed_governance({"schema_version": 1, "agreements": agreements, "adrs": adrs, "files": files})


def local_performance_governed(root, p):
    known = local_governance(root) or {}
    return bool(known.get("agreements") or performance_registry(root, p) or active_performance_paths(root, p, ()))


def local_governed_verification(root, p):
    return bool(local_performance_governed(root, p) or stored_consumer_acceptances(root)
                or next(active_consumer_changes(root, p), None))


def local_file_record(value):
    return value if isinstance(value, dict) else {"sha256": value}


def local_verification_delta(root, p, change=None, *, current=None):
    """Return a proven full delta, including Markdown, or None when the origin is unavailable."""
    known = local_governance(root)
    if known is None:
        return None
    if current is None:
        current = {path: item["sha256"] for path, item in inventory_files(root, p).items()}
    baseline = {path: local_file_record(value) for path, value in known["files"].items()}
    legacy = read_json(safe(root, ".ai/established.json"), {}).get("files", {})
    # Earlier ledgers advanced only behavior files. Preserve those accepted inputs
    # until the corresponding path has an accepted full-inventory receipt.
    baseline.update({path: entry for path, entry in legacy.items() if not baseline.get(path, {}).get("change")})
    active = ({change} if change else {entry.name for entry in change_directories(root, p)})
    before = {path: (record.get("previous") or {}).get("sha256") if record.get("change") in active else record.get("sha256")
              for path, record in baseline.items()}
    return {path: current.get(path) for path in sorted(before.keys() | current.keys()) if before.get(path) != current.get(path)}


def local_verification_paths(root, p, change=None):
    current = {path: item["sha256"] for path, item in inventory_files(root, p).items()}
    if not local_governed_verification(root, p):
        return sorted(current)
    delta = local_verification_delta(root, p, change, current=current)
    if delta is not None:
        return list(delta)
    ledger = read_json(safe(root, ".ai/established.json"), {}).get("files", {})
    if not ledger:
        return []  # No original inventory can establish a real difference.
    current = {path: sha for path, sha in current.items() if path in ledger
               or is_behavior(path, p) and not any(under(path, prefix) for prefix in p["test_paths"])}
    active = ({change} if change else {entry.name for entry in change_directories(root, p)})
    before = {path: (record.get("previous") or {}).get("sha256") if record.get("change") in active else record.get("sha256")
              for path, record in ledger.items()}
    return sorted(path for path in before.keys() | current.keys() if before.get(path) != current.get(path))


def git_file(root, ref, relative):
    return git(root, "show", f"{ref}:{relative}", optional=True)


def accepted_adr_body(root, ref, relative):
    """Find the first recorded Accepted content on this lineage, independent of ready."""
    revisions = git(root, "log", "--first-parent", "--reverse", "--format=%H", ref, "--", relative, optional=True)
    for revision in (revisions or b"").decode().splitlines():
        raw = git_file(root, revision, relative)
        prior = raw.decode("utf-8") if raw is not None else ""
        if (adr_status(prior) or (None,))[0] == "Accepted":
            return prior
    return None


def accepted_adr_findings(root, p, paths, ref="HEAD", *, candidate_ref=None):
    findings = []
    local = governance_source(root) == "local"
    snapshot = local_governance(root) if local else None
    known = snapshot["adrs"] if snapshot else {}
    observed = set(paths) | known.keys()
    if local and snapshot is None:
        observed.update(path.relative_to(root).as_posix() for path in safe(root, p["paths"]["adr"]).rglob("*.md"))
    for relative in sorted(observed):
        if relative not in known and (not under(relative, p["paths"]["adr"]) or not relative.endswith(".md")):
            continue
        path = safe(root, relative)
        raw = git_file(root, candidate_ref, relative) if candidate_ref else (path.read_bytes() if path.is_file() else None)
        current = raw.decode("utf-8") if raw is not None else ""
        status = adr_status(current)
        if local:
            prior = known.get(relative)
            if snapshot is None and status and re.fullmatch(r"Accepted|Superseded\b.*", status[0]):
                findings.append({"status": "PENDING", "code": "accepted-adr-origin", "path": relative,
                                 "message": f"Restore the original local governance receipt to verify Accepted ADR identity: {relative}"})
        else:
            original = accepted_adr_body(root, ref, relative)
            prior = digest(adr_body(original).encode()) if original is not None else None
        if prior is None:
            continue
        if not status or not re.fullmatch(r"Accepted|Superseded\b.*", status[0]):
            findings.append({"status": "FAIL", "code": "accepted-adr-status", "path": relative,
                             "message": f"Accepted decision can only remain Accepted or name a superseding decision: {relative}"})
        if prior != digest(adr_body(current).encode()):
            findings.append({"status": "FAIL", "code": "accepted-adr", "path": relative,
                             "message": f"Accepted ADR body changed; preserve it and add a superseding decision: {relative}"})
    return findings


def scoped_local_new_adrs(root, p, paths):
    candidates = [relative for relative in paths if under(relative, p["paths"]["adr"]) and relative.endswith(".md")]
    if not candidates or governance_source(root) != "local":
        return []
    known = local_governance(root)
    return [relative for relative in candidates if known and relative not in known["adrs"]
            and (path := safe(root, relative)).is_file() and accepted_adr_identity(path.read_bytes())]


def delivery_adr_paths(root, p, directory, metadata, paths):
    """Use actual committed paths and referenced decisions even with a later behavior anchor."""
    boundary = change_history_ref(root, p, directory, metadata["id"])
    if boundary:
        paths = set(paths) | set(changed_files(root, comparison=boundary))
    proposal_path = directory / "proposal.md"
    proposal = proposal_path.read_text(encoding="utf-8") if proposal_path.is_file() else ""
    reference = proposal_field(proposal, "ADR").strip("`")
    decisions = {item["decision"] for item in performance_plan(behavior_plan(root, p, metadata["id"])) if item.get("decision")}
    if reference:
        decisions.add(reference)
    return set(paths) | decisions


def change_adr_findings(root, p, directory, metadata, paths):
    return accepted_adr_findings(root, p, delivery_adr_paths(root, p, directory, metadata, paths))


def local_agreement_origin(entry):
    return {"path": entry["path"], "sha256": entry["sha256"], "change": entry.get("change")} if entry else None


def local_archive_proof(known, change, identity, candidate):
    incumbent = known["agreements"].get(identity)
    origin = local_agreement_origin(incumbent)
    target, sha = candidate[0], candidate[2]
    if origin == {"path": target, "sha256": sha, "change": change}:
        return "replay"
    approval = known.get("pending_archives", {}).get(change, {}).get(identity)
    if approval == {"origin": origin, "sha256": sha}:
        return "publish"
    return None


def local_accepted_file(sha, change, original):
    previous = {key: original[key] for key in ("sha256", "change") if key in original} if original else None
    return {"sha256": sha, "change": change, "previous": previous}


def publish_local_contract_file(root, p, known, established, change, record):
    relative = safe(root, record["path"]).relative_to(root).as_posix()
    if excluded(relative, p):
        return
    files = known["files"]
    former = local_file_record(files[relative]) if relative in files else {}
    if not former.get("change"):
        former = established.get(relative, former)
    accepted = local_accepted_file(record["sha256"], change, ledger_before_change(former, change))
    files[relative] = accepted
    if scoped_behavior_input(relative, p, (relative,)):
        established[relative] = accepted


def publish_local_performance(root, p, directory, change, report, known, established):
    rows = report.get("performance", {}).get("contracts", [])
    if not rows:
        return
    explicit = planned_performance(root, p, directory, change)
    if not change_is_archived(root, p, directory):
        pending = {row["id"]: {"origin": local_agreement_origin(known["agreements"].get(row["id"])),
                               "sha256": explicit[row["id"]][1][2]}
                   for row in rows if row["id"] in explicit}
        if pending:
            known.setdefault("pending_archives", {})[change] = pending
        return
    published = performance_catalog(root, p)
    for row in rows:
        identity = row["id"]
        target = published.get(identity)
        if (identity in explicit and target and explicit[identity][1][2] == target[2]
                and local_archive_proof(known, change, identity, target) == "publish"):
            previous = known["agreements"].get(identity)
            record = stored_performance_entry(root, target)
            if previous is None or any(previous[key] != record[key] for key in ("path", "sha256")):
                prior = {key: previous[key] for key in record} if previous else None
                known["agreements"][identity] = {**record, "change": change, "previous": prior}
                publish_local_contract_file(root, p, known, established, change, record)
            del known["pending_archives"][change][identity]
            if not known["pending_archives"][change]:
                del known["pending_archives"][change]


def publish_local_files(root, p, directory, metadata, verified_delta, known, ledger):
    change = metadata["id"]
    admitted = {path for path in verified_delta if change_includes_path(metadata, path)}
    files = known["files"]
    # Also publish a verified reversion to the original within this same Change.
    reverified = {path for path, value in files.items()
                  if local_file_record(value).get("change") == change and change_includes_path(metadata, path)}
    for relative in sorted(admitted | reverified):
        former = local_file_record(files.get(relative))
        legacy = ledger["files"].get(relative, {})
        original = (legacy.get("previous") if not former.get("change") and legacy.get("change") == change
                    else ledger_before_change(former, change))
        sha = verified_delta.get(relative, original.get("sha256") if original else None)
        files[relative] = local_accepted_file(sha, change, original)
    paths = delivery_adr_paths(root, p, directory, metadata, admitted)
    for relative in paths - known["adrs"].keys():
        if under(relative, p["paths"]["adr"]) and relative.endswith(".md"):
            path = safe(root, relative)
            if path.is_file() and (identity := accepted_adr_identity(path.read_bytes())):
                known["adrs"][relative] = identity


def publish_established_behavior(root, p, directory, metadata, original_ref, files):
    change = metadata["id"]
    scope, exclusions = metadata["scope"], metadata.get("scope_exclusions", [])
    _, _, anchored = read_change_baseline_anchor(root, directory)
    original = established_behavior(root, p, metadata, change, original_ref, anchored_sources=anchored.get("source_files"))
    current = scoped_sources(root, p, scope, exclusions)
    active = {name for name, item in scoped_ledger_entries(p, scope, files, exclusions).items() if item.get("sha256")}
    for relative in original.keys() | current.keys() | active:
        prior = ledger_before_change(files.get(relative, {}), change)
        previous = {"sha256": original[relative]} if relative in original else None
        if prior and prior.get("change") and prior.get("sha256") == original.get(relative):
            previous = {"sha256": prior["sha256"], "change": prior["change"]}
        files[relative] = {"sha256": current.get(relative), "change": change, "previous": previous}


def publish_consumer_inputs(root, p, metadata, ledger, changed, scopes):
    change = metadata["id"]
    files = ledger.get("consumer_inputs", {})
    affected = {path for path in registered_consumer_paths(changed, scopes) if change_includes_path(metadata, path)}
    reviewed = {path for path, entry in files.items() if entry.get("change") == change}
    relevant = scoped_runtime_inventory(metadata, scopes) | affected | reviewed
    if not relevant:
        return {}
    accepted = stored_consumer_acceptances(root)
    _, verified = continuity_global_findings(root, p, (), accepted)
    historical = {}
    prior, covered = consumer_runtime_authority(root, p, change, relevant, accepted, verified, published=historical)
    original = known_consumer_input_hashes(affected, prior, covered)
    unknown = {path for path, entry in prior.items() if entry is None and change_includes_path(metadata, path)}
    if missing := (affected - original.keys()) | unknown:
        raise KitError(f"The accepted runtime input records have unverified provenance: {sorted(missing)}")
    expected = {}
    for path in affected:
        sha = file_identity(root, path)
        if sha != original[path]:
            expected[path] = local_accepted_file(sha, change, prior.get(path))
    in_scope_records = {path for path in registered_consumer_paths(files.keys() | historical.keys(), relevant)
                        if change_includes_path(metadata, path)}
    for path in in_scope_records | reviewed | expected.keys():
        # Restore an immutable accepted record when this draft reverts or withdraws a path.
        record = expected.get(path, historical.get(path))
        if record is None:
            files.pop(path, None)
        else:
            files[path] = record
    if files:
        ledger["consumer_inputs"] = files
    else:
        ledger.pop("consumer_inputs", None)
    return expected


def require_published_consumer_inputs(root, p, metadata, changed, scopes):
    ledger = read_json(safe(root, ".ai/established.json"), {})
    previous = ledger.get("consumer_inputs", {}).copy()
    expected = publish_consumer_inputs(root, p, metadata, ledger, changed, scopes)
    if previous != ledger.get("consumer_inputs", {}):
        raise KitError("The verified runtime input records are incomplete or stale; rerun delivery before closing the Change")
    return expected


def consumer_runtime_record(directory, metadata, result, inputs, scope_binding):
    if inputs:
        record = {"schema_version": 1, "change": metadata["id"], "inputs": inputs, "run_id": result["run_id"],
                  "fingerprint": result["fingerprint"], "scope": runtime_scope_identity(metadata),
                  "proposal_sha256": digest((directory / "proposal.md").read_bytes())}
        if scope_binding:
            record["scope_acceptance_sha256"] = scope_binding
        return dump(sealed_governance(record))
    return None  # A reversion before archiving withdraws the provisional acceptance.


def publish_delivery(root, p, directory, metadata, report, original_ref, local_delta, changed=(), consumer_scopes=()):
    """Publish current acceptance only for active work or proved native synchronization."""
    local = governance_source(root) == "local"
    archived_replay = local and change_is_archived(root, p, directory)
    ledger_path = safe(root, ".ai/established.json")
    ledger = read_json(ledger_path, {"files": {}})
    original = dump(ledger)
    known = local_governance(root) if local and local_delta is not None else None
    if not archived_replay and metadata["kind"] != "docs":
        publish_established_behavior(root, p, directory, metadata, original_ref, ledger["files"])
    if known is not None:
        if not archived_replay:
            publish_local_files(root, p, directory, metadata, local_delta, known, ledger)
        publish_local_performance(root, p, directory, metadata["id"], report, known, ledger["files"])
        ledger["governance"] = sealed_governance(known)
    inputs = {}
    if not change_is_archived(root, p, directory):
        inputs = publish_consumer_inputs(root, p, metadata, ledger, changed, consumer_scopes)
    if dump(ledger) != original:
        atomic(ledger_path, dump(ledger))
    return inputs
from decimal import Decimal


NATIVE_SCOPE_ACCEPTANCE = "consumer-scope.json"
NATIVE_DELIVERY = "native-delivery.json"
NATIVE_SCOPE_VERSION = 2


def native_scope_revision(root):
    raw = git(root, "rev-parse", "--verify", "HEAD^{commit}", optional=True)
    return raw.decode().strip() if raw else None


def needs_native_scope_acceptance(root, runtime_inputs, enrollment):
    return bool(runtime_inputs or enrollment or governance_source(root) != "local")


def native_scope_file(root, directory, name, ref, *, committed=False):
    relative = (directory / name).relative_to(root).as_posix()
    if committed:
        return git_file(root, ref, relative) if ref else None
    path = safe(root, relative)
    raw = path.read_bytes() if path.is_file() else None
    return raw if not ref or git_file(root, ref, relative) == raw else None


def native_delivery_expected(root, directory, ref=None):
    relative = (directory / NATIVE_DELIVERY).relative_to(root).as_posix()
    receipt = git_file(root, ref, relative) is not None if ref else safe(root, relative).is_file()
    return receipt or native_verification_report(root, directory, ref).get("native_scope_version") == NATIVE_SCOPE_VERSION


def native_verification_report(root, directory, ref=None):
    relative = (directory / "verification.json").relative_to(root).as_posix()
    if ref:
        raw = git_file(root, ref, relative)
    else:
        path = safe(root, relative)
        raw = path.read_bytes() if path.is_file() else None
    try:
        report = json.loads(raw) if raw else None
    except (ValueError, UnicodeError):
        return {}
    return report if isinstance(report, dict) else {}


def native_delivery_identity(report):
    return {**{key: report[key] for key in ("change", "run_id", "fingerprint")}, "source_ref": report.get("source_ref")}


def native_delivery_record(report, scope_binding):
    identity = native_delivery_identity({**report, "source_ref": report["scope_inputs"]["revision"]})
    return {"schema_version": 1, **identity, "scope_acceptance_sha256": scope_binding}


def native_scope_inputs(p, metadata, revision, proposal):
    policy = {"source_paths": p["source_paths"], "exclude": p.get("exclude", []),
              "paths": {key: p["paths"][key] for key in ("baseline", "changes", "templates", "evidence")
                        if key in p["paths"]}}
    return {"policy": policy, "revision": revision, "proposal_sha256": digest(proposal),
            "inferred_paths": metadata["scope_inferences"], "inference_sources": metadata["scope_inference_sources"]}


def resolve_native_scope(root, proposal, inputs, tip=None):
    if not isinstance(inputs, dict) or not proposal or inputs.get("proposal_sha256") != digest(proposal):
        return None
    policy, revision = inputs.get("policy"), inputs.get("revision")
    if (not isinstance(policy, dict) or not isinstance(policy.get("paths"), dict)
            or any(not isinstance(path, str) for path in policy["paths"].values())
            or any(not isinstance(policy.get(key), list) or any(not isinstance(path, str) for path in policy[key])
                   for key in ("source_paths", "exclude")) or "revision" not in inputs):
        return None
    if revision is not None and (not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", revision)
                                 or git(root, "merge-base", "--is-ancestor", revision, tip or "HEAD", optional=True) is None):
        return None
    scope = file_change_scope(root, policy, proposal.decode(), revision, details=True)
    if "inferred_paths" in inputs and inputs["inferred_paths"] != scope["scope_inferences"]:
        return None
    if "inference_sources" in inputs and inputs["inference_sources"] != scope["scope_inference_sources"]:
        return None
    return scope


def native_scope_acceptance(root, directory, proposal, ref=None, delivery=None, *, committed=False):
    raw = native_scope_file(root, directory, NATIVE_SCOPE_ACCEPTANCE, ref, committed=committed)
    if not raw:
        return None, None
    try:
        report = json.loads(raw)
        owner = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", directory.name) if directory.parent.name == "archive" else directory.name
        if (not isinstance(report, dict) or report.get("schema_version") not in {1, NATIVE_SCOPE_VERSION}
                or report.get("change") != owner
                or report.get("phase") != "delivery" or report.get("status") != "PASS"
                or not re.fullmatch(r"[0-9]{8}T[0-9]{6}-[a-f0-9]{8}", str(report.get("run_id")))
                or not re.fullmatch(r"[0-9a-f]{64}", str(report.get("fingerprint")))):
            return None, None
        if delivery is not None and any(report[key] != delivery.get(key) for key in ("run_id", "fingerprint")):
            return None, None
        scope = resolve_native_scope(root, proposal, report.get("scope_inputs"), ref)
        binding = digest(raw)
        if report["schema_version"] == NATIVE_SCOPE_VERSION or native_delivery_expected(root, directory, ref):
            final = native_scope_file(root, directory, NATIVE_DELIVERY, ref, committed=committed)
            if not scope or not final:
                return None, None
            accepted = native_delivery_record(report, binding)
            attempted = native_verification_report(root, directory, ref).get("native_delivery_attempt")
            identity = native_delivery_identity(accepted)
            if json.loads(final) != accepted or attempted != identity:
                return None, None
    except (KitError, ValueError, TypeError, KeyError):
        return None, None
    return (scope, binding) if scope else (None, None)


def native_scope_legacy_claim(root, directory, change, ref):
    receipt = (directory / CONSUMER_RUNTIME_RECEIPT).relative_to(root).as_posix()
    runtime = runtime_receipt_record(git_file(root, ref, receipt)) if ref else {}
    if runtime:
        return runtime
    consumer = archived_consumer_receipt(root, directory, change)
    return {**consumer["delivery"], "scope": consumer["scope"], "change": change} if consumer else {}


class LegacyFingerprintUnavailable(Exception):
    """A tracked input cannot be read as independent historical evidence."""


class VersionedCheckoutTree:
    """Use Git's built-in checkout conversions with an isolated config and object view."""

    regular = {b"100644", b"100755"}

    def __init__(self, root, temporary):
        self.git_root = temporary / "conversion"
        self.git_root.mkdir()
        self.env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        self.env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ATTR_NOSYSTEM="1")
        objects = root / os.fsdecode(git(root, "rev-parse", "--git-path", "objects").rstrip(b"\n"))
        object_format = git(root, "rev-parse", "--show-object-format").decode().strip()
        git(self.git_root, "init", "--quiet", "--template=", f"--object-format={object_format}", env=self.env)
        self.env["GIT_OBJECT_DIRECTORY"] = str(objects.resolve())
        self.entries = {}
        self.config = ("-c", f"core.attributesFile={os.devnull}", "-c", "core.autocrlf=false")

    @contextlib.contextmanager
    def read_inputs(self):
        with subprocess.Popen(["git", "-C", str(self.git_root), "cat-file", "--batch"], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=self.env) as reader:
            self.reader = reader
            try:
                yield
            finally:
                reader.stdin.close()

    def raw_blob(self, object_id):
        self.reader.stdin.write(object_id + b"\n")
        self.reader.stdin.flush()
        header = self.reader.stdout.readline().split()
        if len(header) != 3 or header[:2] != [object_id, b"blob"]:
            raise LegacyFingerprintUnavailable("Historical fingerprint input is unavailable")
        size = int(header[2])
        content = self.reader.stdout.read(size)
        if len(content) != size or self.reader.stdout.read(1) != b"\n":
            raise LegacyFingerprintUnavailable("Incomplete historical fingerprint input")
        return content

    def prepare_attributes(self, relative):
        versioned_attributes = False
        for parent in PurePosixPath(relative).parents:
            name = (parent / ".gitattributes").as_posix()
            mode, blob = self.entries.get(name, (None, None))
            if mode not in self.regular:
                continue
            # The scratch Git directory has no source config, hooks or worktree.
            # Only the versioned attribute files consulted for this input enter it.
            versioned_attributes = True
            attributes = safe(self.git_root, name)
            if not attributes.is_file():
                attributes.parent.mkdir(parents=True, exist_ok=True)
                attributes.write_bytes(self.raw_blob(blob))
        return versioned_attributes

    def checkout_attributes(self, relative):
        self.prepare_attributes(relative)
        attributes = git(self.git_root, *self.config, "check-attr", "--all", "-z", "--", relative, env=self.env).split(b"\0")
        return dict(zip(attributes[1::3], attributes[2::3]))

    def checkout_bytes(self, relative, object_id):
        try:
            attributes = self.checkout_attributes(relative)
            if attributes.get(b"filter", b"unset") != b"unset":
                raise LegacyFingerprintUnavailable("Historical fingerprint input declares a checkout filter")
            return git(self.git_root, *self.config, "cat-file", "--filters", f"--path={relative}", object_id.decode(), env=self.env)
        except KitError as exc:
            raise LegacyFingerprintUnavailable(f"Cannot reconstruct historical checkout bytes for {relative}") from exc


class StagedCheckoutTree(VersionedCheckoutTree):
    """Prove staged bytes from versions and a portable default, without machine settings."""

    def __init__(self, root, temporary, paths):
        super().__init__(root, temporary)
        self.config += ("-c", "core.eol=lf")
        raw = git(root, "--literal-pathspecs", "ls-files", "--stage", "-z", "--", *sorted(paths))
        for entry in raw.split(b"\0"):
            if entry:
                header, name = entry.split(b"\t", 1)
                mode, object_id, stage = header.split()
                path = os.fsdecode(name)
                if path in paths:
                    self.entries[path] = (mode if stage == b"0" else b"unverified", object_id)


class LegacyFingerprintTree(VersionedCheckoutTree):
    """Recover historical fingerprints using the original raw-blob fallback."""

    def __init__(self, root, revision, temporary):
        super().__init__(root, temporary)
        self.directory = temporary / "inputs"
        self.directory.mkdir()
        for entry in git(self.git_root, "ls-tree", "-r", "-z", revision, env=self.env).split(b"\0"):
            if entry:
                header, name = entry.split(b"\t", 1)
                mode, _, object_id = header.split()
                self.entries[os.fsdecode(name)] = (mode, object_id)

    def __fspath__(self):
        return str(self.directory)

    def check_path(self, part):
        if any(self.entries.get(path.as_posix(), (None,))[0] == b"120000" for path in (part, *part.parents)):
            raise KitError(f"Refusing a symlink in managed/evidence path: {part}")

    def checkout_bytes(self, relative, object_id):
        if not self.prepare_attributes(relative):
            return self.raw_blob(object_id)
        return super().checkout_bytes(relative, object_id)

    def materialize(self, path):
        relative = path.relative_to(self.directory).as_posix()
        mode, object_id = self.entries.get(relative, (None, None))
        if mode in self.regular and not path.is_file():
            content = self.checkout_bytes(relative, object_id)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)

    def materialize_specs(self, relative):
        safe(self, relative)
        for path in self.entries:
            if path.endswith(".md") and under(path, relative):
                fingerprint_file(self, path)


def legacy_scope_policy(raw):
    """Read the v1 policy fields needed for historical scope, without consulting today's tree."""
    if raw is None:
        return None
    try:
        content = raw.decode("utf-8")
        policy = json.loads(content)
        if not isinstance(policy, dict):
            return None
        version = policy.get("schema_version")
        if type(version) is float:
            # Compare only the exact version token. Keep the parsed policy used by the fingerprint.
            token = json.loads(content, parse_float=str)["schema_version"]
            if not isinstance(token, str) or Decimal(token) != 1:
                return None
        elif type(version) is not int or version != 1:
            return None
        paths = policy.get("paths")
        if (policy.get("mode") not in ("new", "existing") or not isinstance(paths, dict)
                or any(not isinstance(policy.get(key), list) for key in ("source_paths", "exclude", "test_paths", "checks"))
                or any(not isinstance(pattern, str) or not pattern for pattern in policy["exclude"])):
            return None
        required = ("baseline", "specs", "changes", "adr", "templates")
        optional = ("context", "standard", "questions", "decision_view", "decision_details", "evidence")
        relative = [paths.get(key) for key in required]
        relative.extend(paths[key] for key in optional if key in paths)
        relative.extend(path for path in policy["source_paths"] if path != ".")
        relative.extend(policy["test_paths"])
        for path in relative:
            repository_path(path)
            if b"\0" in path.encode("utf-8"):
                return None
        return policy
    except (KitError, ValueError, ArithmeticError):
        return None


@lru_cache(maxsize=8)
def prove_legacy_native_scope(root, revision, relative, proposal, expected):
    if git_file(root, revision, f"{relative}/proposal.md") != proposal:
        return None
    try:
        with tempfile.TemporaryDirectory(prefix="ark-legacy-evidence-") as temporary:
            snapshot = LegacyFingerprintTree(root, revision, Path(temporary))
            with snapshot.read_inputs():
                policy = legacy_scope_policy(fingerprint_file(snapshot, POLICY).read_bytes())
                if policy is None:
                    return None
                # External roots are live machine-local inputs, not historical Git evidence.
                if read_json(fingerprint_file(snapshot, ".ai/external-review.json"), {}).get("dependencies"):
                    return None
                original_proposal = fingerprint_file(snapshot, f"{relative}/proposal.md").read_text(encoding="utf-8")
                included, omitted, _, _ = proposal_scope_paths(root, policy, original_proposal, revision, legacy=True)
                scope = proposal_scope_metadata(policy, included, omitted)
                snapshot.materialize_specs(f"{relative}/specs")
                snapshot.materialize_specs(policy["paths"]["specs"])
                directory = safe(snapshot, relative)
                metadata = file_change_metadata(snapshot, policy, directory, recovered_scope=scope)
                actual = fingerprint(snapshot, policy, metadata["id"], legacy_context=(directory, metadata))
                return scope if actual == expected else None
    except (LegacyFingerprintUnavailable, KitError, AttributeError, KeyError, OSError, TypeError, ValueError):
        return None


def legacy_delivery_source(root, ref, report, owner):
    source = report.get("source_ref")
    if (report.get("status") != "PASS" or report.get("phase") != "delivery" or report.get("change") != owner
            or not re.fullmatch(r"[0-9]{8}T[0-9]{6}-[a-f0-9]{8}", str(report.get("run_id")))
            or not re.fullmatch(r"[0-9a-f]{64}", str(report.get("fingerprint")))
            or not isinstance(source, str) or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", source)
            or git(root, "merge-base", "--is-ancestor", source, ref, optional=True) is None):
        return None
    return source


def legacy_runtime_receipt_unverified(root, directory, owner, ref):
    """Check the original receipt only when the archive proves it was required."""
    if not ref:
        return False
    report = native_verification_report(root, directory, ref)
    inputs = report.get("consumer_runtime_inputs")
    if (report.get("schema_version") != 1 or "native_scope_version" in report
            or not isinstance(inputs, dict) or not inputs
            or not legacy_delivery_source(root, ref, report, owner)):
        return False
    try:
        ledger = json.loads(git_file(root, ref, ".ai/established.json") or b"{}")
    except (ValueError, UnicodeError):
        return False
    established = ledger.get("consumer_inputs") if isinstance(ledger, dict) else None
    if not (isinstance(established, dict) and all(
            isinstance(entry, dict) and entry.get("change") == owner and entry == established.get(path)
            for path, entry in inputs.items())):
        return False
    try:
        return not native_scope_file(root, directory, CONSUMER_RUNTIME_RECEIPT, ref)
    except (KitError, OSError):
        return True


def legacy_report_scope(root, directory, proposal, ref, policy):
    report = native_verification_report(root, directory, ref)
    owner = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", directory.name)
    source = legacy_delivery_source(root, ref, report, owner)
    if (not source or report.get("schema_version") != 1
            or report.get("specification_state") != "proposed; native tool owns synchronization and archive"):
        return None
    active = policy["paths"]["changes"] + "/" + owner
    archive = directory.relative_to(root).as_posix()
    for revision, relative in ((source, active), (ref, archive)):
        scope = prove_legacy_native_scope(root, revision, relative, proposal, report["fingerprint"])
        if scope is not None:
            return scope
    return None


def legacy_native_scope(root, directory, proposal, ref, claim):
    policy = legacy_scope_policy(git_file(root, ref, POLICY)) if ref else None
    if policy is None or not proposal:
        return None
    proposal = proposal.decode()
    included, omitted, contextual, _ = proposal_scope_paths(root, policy, proposal, None, legacy=True)
    scope = proposal_scope_metadata(policy, included, omitted)
    if "scope" not in claim:
        # For formats without a recorded scope, a possible bare path matters only
        # if admitting it could change membership after exclusions.
        roots = effective_scope_roots(scope["scope"], omitted)
        if all(effective_scope_roots(proposal_scope_metadata(policy, included | {path}, omitted)["scope"],
                                     omitted) == roots for path in contextual):
            return scope
        return legacy_report_scope(root, directory, proposal.encode(), ref, policy) if not claim else None
    recorded = claim["scope"]
    if not isinstance(recorded, dict) or not isinstance(recorded.get("scope"), list):
        return None
    expected = runtime_scope_identity(recorded)
    if runtime_scope_identity(scope) == expected:
        return scope
    report = native_verification_report(root, directory, ref)
    source = legacy_delivery_source(root, ref, report, claim.get("change"))
    if not source or any(report.get(key) != claim.get(key) for key in ("run_id", "fingerprint")):
        return None
    old_policy = legacy_scope_policy(git_file(root, source, POLICY))
    if old_policy is None:
        return None
    included, omitted, _, _ = proposal_scope_paths(root, old_policy, proposal, source, legacy=True)
    historical = proposal_scope_metadata(old_policy, included, omitted)
    return historical if runtime_scope_identity(historical) == expected else None


def archived_native_scope(root, directory, proposal, ref, claim):
    scope, binding = native_scope_acceptance(root, directory, proposal, ref,
                                              claim if "scope_acceptance_sha256" in claim else None)
    if (scope or "scope_acceptance_sha256" in claim or (directory / NATIVE_SCOPE_ACCEPTANCE).exists()
            or native_delivery_expected(root, directory, ref)):
        return scope, binding
    return legacy_native_scope(root, directory, proposal, ref, claim), None


def prepare_native_scope_acceptance(root, p, directory, metadata, result):
    proposal = (directory / "proposal.md").read_bytes()
    inputs = result.get("scope_inputs")
    scope = resolve_native_scope(root, proposal, inputs)
    expected = runtime_scope_identity(metadata)
    if (not scope or runtime_scope_identity(scope) != expected or inputs["revision"] != result.get("source_ref")
            or inputs != native_scope_inputs(p, metadata, inputs["revision"], proposal)):
        raise KitError("The verified native scope inputs no longer match; rerun delivery before archiving")
    record = {key: result[key] for key in ("schema_version", "change", "phase", "status", "run_id", "fingerprint", "scope_inputs")}
    record["schema_version"] = NATIVE_SCOPE_VERSION
    raw = dump(record)
    path = directory / NATIVE_SCOPE_ACCEPTANCE
    return digest(raw.encode()), None if path.is_file() and path.read_bytes() == raw.encode() else raw
def baseline_work_packet(root, p, capability=None, max_source_bytes=12000, max_excerpts=8, record=False):
    """Bound one task using existing authorities, while retaining the whole work denominator."""
    if not 1 <= max_source_bytes <= 262144 or not 1 <= max_excerpts <= 64:
        raise KitError("Work packets allow 1..262144 source bytes and 1..64 excerpts")
    map_review = read_json(safe(root, ".ai/capability-coverage-review.json"), {})
    behavior_review = read_json(safe(root, ".ai/behavior-review.json"), {})
    map_document = map_review.get("document")
    behavior_document = behavior_review.get("document", p["paths"]["baseline"] + "/behavior-inventory.json")
    mapped = read_json(safe(root, map_document), {}) if map_document else {}
    authored = read_json(safe(root, behavior_document), {})
    if not isinstance(mapped, dict) or not isinstance(authored, dict):
        raise KitError("Capability map and partial behavior inventory must be JSON objects")
    capabilities, units = mapped.get("capabilities", []), authored.get("units", [])
    for label, items in (("capabilities", capabilities), ("units", units)):
        if (not isinstance(items, list) or any(not isinstance(item, dict) or not isinstance(item.get("id"), str)
                or not item["id"].strip() for item in items) or len({item["id"] for item in items}) != len(items)):
            raise KitError(f"Work packet needs unique existing {label} IDs; repair the authored inventory")
    issues, snapshot_paths = [], set()
    def reviewed_snapshot(review, folder, filename):
        if not review: return {}
        name = evidence_root(p) + "/" + folder + "/" + digest(dump(review).encode()) + "/" + filename
        snapshot_paths.add(name)
        previous_data = read_json(safe(root, name), {})
        if not previous_data:
            issues.append({"code": "reviewed-denominator-snapshot-unavailable", "path": name})
        return previous_data
    reviewed_map = reviewed_snapshot(map_review, "capabilities", "map.json")
    reviewed_behavior = reviewed_snapshot(behavior_review, "behaviors", "inventory.json")
    retained_capabilities, retained_cases, changed_cases, reclassified = [], [], [], []
    capabilities = [dict(item) for item in capabilities]
    for prior in reviewed_map.get("capabilities", []):
        current = next((item for item in capabilities if item["id"] == prior["id"]), None)
        if current is None:
            capabilities.append(dict(prior))
            retained_capabilities.append(prior["id"])
            retained_cases.extend(prior["id"] + "/" + case["id"] for case in prior.get("source_cases", []))
        elif isinstance(current.get("source_cases", []), list):
            if prior.get("kind") == "business" and current.get("kind") != "business": reclassified.append(prior["id"])
            current["source_cases"] = list(current.get("source_cases", []))
            by_case = {case["id"]: case for case in current["source_cases"] if isinstance(case, dict) and "id" in case}
            for case in prior.get("source_cases", []):
                identity = prior["id"] + "/" + case["id"]
                if case["id"] not in by_case:
                    current["source_cases"].append(case)
                    retained_cases.append(identity)
                elif dump(case) != dump(by_case[case["id"]]): changed_cases.append(identity)
    for item in capabilities:
        for field in ("sources", "requirements", "source_cases"):
            if not isinstance(item.get(field, []), list):
                raise KitError(f"Partial capability draft {item['id']}.{field}: expected a list; use [] for unfilled collections")
        case_ids = set()
        for index, case in enumerate(item.get("source_cases", [])):
            if (not isinstance(case, dict) or not isinstance(case.get("id"), str) or not case["id"].strip()
                    or case["id"] in case_ids):
                raise KitError(f"Partial capability draft {item['id']}.source_cases[{index}]: expected an object with a unique stable ID")
            case_ids.add(case["id"])
    for unit in units:
        for field in ("evidence", "tests", "depends_on", "acceptance_cases"):
            if not isinstance(unit.get(field, []), list):
                raise KitError(f"Partial behavior draft {unit['id']}.{field}: expected a list; use [] for unfilled collections")
        if not isinstance(unit.get("dimensions", {}), dict):
            raise KitError(f"Partial behavior draft {unit['id']}.dimensions: expected an object; retain unknown dimensions explicitly")
    if not isinstance(authored.get("sources", []), list):
        raise KitError("Partial behavior inventory sources: expected a list of actual source paths")
    try:
        data = behavior_expand(authored)
        units = data.get("units", [])
    except KitError as exc:
        data = authored
        issues.append({"code": "behavior-evidence-invalid", "detail": work_packet_text(str(exc))})
    live_units = {unit["id"]: unit for unit in units}
    retained_units = sorted(({unit["id"] for unit in reviewed_behavior.get("units", [])}
                             | set(behavior_review.get("unit_states", {}))) - set(live_units))
    previous_units = {unit["id"]: unit for unit in reviewed_behavior.get("units", [])}
    units = list(units) + [previous_units.get(identity, {"id": identity}) for identity in retained_units]
    for code, identities in (("capabilities-removed-since-review", retained_capabilities),
                             ("source-cases-removed-since-review", retained_cases), ("units-removed-since-review", retained_units),
                             ("capabilities-reclassified-since-review", reclassified)):
        if identities: issues.append({"code": code, "ids": identities})
    inventory = inventory_files(root, p)
    production = {name: item["sha256"] for name, item in inventory.items() if is_behavior(name, p)
                  and any(under(name, prefix) for prefix in p["source_paths"])
                  and not any(under(name, prefix) for prefix in p["test_paths"])}
    outside = sorted({name for finding in source_scope_findings(root, p) for name in finding["paths"]})
    paths = {POLICY, ".ai/capability-coverage-review.json", ".ai/behavior-review.json", behavior_document, *production, *outside, *snapshot_paths}
    if map_document: paths.add(map_document)
    paths.update(map_review.get("sources", {}))
    paths.update(behavior_review.get("inputs", {}))
    for item in capabilities:
        if not isinstance(item.get("sources", []), list): raise KitError("Capability sources must be a list")
        paths.update(item.get("sources", []))
        for case in item.get("source_cases", []):
            if isinstance(case, dict) and isinstance(case.get("path"), str): paths.add(case["path"])
    paths.update(data.get("sources", []))
    for unit in units:
        for field in ("evidence", "tests"):
            for anchor in unit.get(field, []):
                if isinstance(anchor, dict) and isinstance(anchor.get("path"), str): paths.add(anchor["path"])
        if unit.get("spec_path"): paths.add(unit["spec_path"])
        for case in unit.get("acceptance_cases", []):
            provenance = case.get("readback") if isinstance(case, dict) else None
            if isinstance(provenance, dict) and isinstance(provenance.get("id"), str):
                directory = readback_directory(root, p, provenance["id"]).relative_to(root).as_posix()
                paths.update(directory + "/" + name for name in ("open.json", "reader.json", "predictions.json", "judgment.json"))
    specs = sorted(safe(root, p["paths"]["specs"]).rglob("*.md"))
    paths.update(path.relative_to(root).as_posix() for path in specs)
    hashes = {name: digest(safe(root, name).read_bytes()) if safe(root, name).is_file() else None for name in sorted(paths)}
    signature = digest(dump({"files": hashes, "policy": p}).encode())
    map_stale = not map_review or hashes.get(map_document) != map_review.get("sha256") or production != map_review.get("sources")
    if not map_stale:
        invalid_cases = source_case_map_findings(root, capabilities, production)
        if invalid_cases:
            map_stale = True
            issues.extend(invalid_cases)
    if map_stale: issues.append({"code": "capability-map-missing-or-stale", "path": map_document})
    try:
        behaviors = behavior_status(root, p)
    except (KitError, KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
        behaviors = {"findings": [{"code": "behavior-evidence-invalid", "message": str(exc)}], "stale_units": []}
    if not behavior_review: issues.append({"code": "behavior-inventory-unrecorded", "path": behavior_document})
    findings = behaviors.get("findings", [])
    try:
        source_cases = source_case_status(root, p, map_review,
            {"findings": [{"code": "capability-map-stale"}] if map_stale else []}, behaviors)
    except (KitError, KeyError, TypeError, ValueError) as exc:
        source_cases = {"findings": [{"code": "source-case-inventory-invalid"}]}
        issues.append({"code": "source-case-inventory-invalid", "detail": work_packet_text(str(exc))})
    case_findings = source_cases.get("findings", [])
    for finding in findings:
        if not finding.get("unit"):
            issues.append({"code": finding["code"], **({"path": finding["path"]} if finding.get("path") else {})})
    unit_findings = {unit["id"]: sorted({f["code"] for f in findings if f.get("unit") == unit["id"]}) for unit in units}
    stale = set(behaviors.get("stale_units", []))
    unit_pending = {unit["id"] for unit in units if not behavior_review or unit_findings[unit["id"]]
                    or unit["id"] in stale or unit.get("confidence") not in {"verified", "defect"}
                    or unit.get("disposition") not in {"current", "baseline"}}
    if any(f["code"] == "behavior-evidence-invalid" for f in findings): unit_pending.update(unit["id"] for unit in units)
    unit_pending.update(retained_units)
    by_unit = {unit["id"]: unit for unit in units}
    requirements = current_requirement_ids(root, p)
    rows, associations, owned_units = [], {}, set()
    capability_ids = {item["id"] for item in capabilities}
    for item in sorted(capabilities, key=lambda item: item["id"]):
        name, sources = item["id"], set(item.get("sources", []))
        related, source_related = [], []
        for unit in units:
            evidence_paths = {e["path"] for e in unit.get("evidence", []) if isinstance(e, dict) and isinstance(e.get("path"), str)}
            reason = ("declared-capability" if unit.get("capability") == name else
                      "shared-requirement" if unit.get("capability") not in capability_ids and unit.get("requirement") in item.get("requirements", []) else
                      "shared-source-navigation" if sources & evidence_paths else None)
            if reason:
                if reason == "shared-source-navigation": source_related.append(unit["id"])
                else:
                    related.append(unit["id"])
                    owned_units.add(unit["id"])
                associations.setdefault(unit["id"], []).append({"capability": name, "basis": reason})
        reasons = []
        if name in retained_capabilities: reasons.append("capability-removed-since-review")
        if name in reclassified: reasons.append("capability-reclassified-since-review")
        if item.get("status") != "excluded" or item.get("kind") == "business":
            if item.get("status") != "specified": reasons.append("capability-not-specified")
            if map_stale: reasons.append("capability-map-missing-or-stale")
            if not related: reasons.append("behavior-units-unmapped")
            if set(related) & unit_pending: reasons.append("behavior-units-pending")
            if item.get("kind") == "business" and (not item.get("requirements") or not set(item["requirements"]).issubset(requirements)):
                reasons.append("current-requirements-missing")
            if item.get("kind") == "business" and not item.get("source_cases"): reasons.append("source-cases-missing")
            reasons.extend(sorted({finding["code"] for finding in case_findings if finding.get("capability") == name}))
        accessible = sorted(path for path in sources if hashes.get(path) is not None)
        draft_stage = (0 if not related else 2 if (set(item.get("requirements", [])) & set(requirements)
                      or any(by_unit[identity].get("requirement") in requirements for identity in related)) else 1)
        rows.append({"id": name, "declared_status": item.get("status"), "pending": bool(reasons), "reasons": reasons,
                     "accessible_paths": accessible, "unavailable_paths": sorted(sources - set(accessible)), "unit_ids": sorted(related),
                     "source_related_unit_ids": sorted(source_related), "draft_stage": draft_stage})
    pending = [row for row in rows if row["pending"]]
    # Breadth first: a newly authored partial unit must not keep starving unmapped capabilities.
    accessible = sorted((row for row in pending if row["accessible_paths"]),
                        key=lambda row: (row["draft_stage"], row["id"]))
    blocked = [row["id"] for row in pending if not row["accessible_paths"]]
    # Review timestamps and repeated validator invocations are not authored progress.
    # Keep their exact bytes in inputs, but use source/artifact bytes and current debt for navigation.
    navigation_signature = digest(dump({"files": {name: value for name, value in hashes.items()
        if name not in {".ai/capability-coverage-review.json", ".ai/behavior-review.json"} | snapshot_paths},
        "reviewed_map_sha256": digest(dump(reviewed_map).encode()), "reviewed_behavior_sha256": digest(dump(reviewed_behavior).encode()),
        "policy": p, "remaining_work": rows, "pending_unit_ids": sorted(unit_pending),
        "authority_issue_codes": sorted({issue["code"] for issue in issues}),
        "source_case_findings": case_findings}).encode())
    checkpoint_path = safe(root, ".ai/runtime/behavior-work.json")
    previous = read_json(checkpoint_path, {})
    same = previous.get("work_inputs_sha256") == navigation_signature
    seen = set(previous.get("observed_capability_ids", [])) if same else set()
    remaining = [row for row in accessible if row["id"] not in seen]
    if capability is not None:
        selected = next((row for row in rows if row["id"] == capability), None)
        if selected is None: raise KitError(f"Unknown capability ID: {capability}; use IDs from the recorded map")
        selection_reason = "explicit-capability"
    else:
        selected = remaining[0] if remaining else None
        selection_reason = ("next-accessible-pending" if selected else "unchanged-inputs-exhausted" if accessible
                            else "no-accessible-pending-capability")
    selected_id = selected["id"] if selected else None
    checkpoint = None
    if record:
        if selected_id: seen.add(selected_id)
        checkpoint = {"schema_version": 1, "inputs_sha256": signature, "observed_at": now(),
               "work_inputs_sha256": navigation_signature,
               "selected_capability": selected_id, "observed_capability_ids": sorted(seen),
               "meaning": "Navigation observations only; unchanged inputs are not progress, and observed/blocked work remains pending."}
    mapped_paths = {path for item in capabilities for path in item.get("sources", [])}
    unmapped_paths = sorted(set(production) - mapped_paths)
    selected_item = next((item for item in capabilities if item["id"] == selected_id), {})
    selected_units = sorted((by_unit[identity] for identity in selected["unit_ids"]),
                            key=lambda unit: (unit["id"] not in unit_pending, unit["id"])) if selected else []
    shown_units = selected_units[:8]
    shown_ids = {unit["id"] for unit in shown_units}
    cases = selected_item.get("source_cases", [])
    requests = []
    for unit in shown_units:
        for anchor in unit.get("evidence", []):
            if isinstance(anchor, dict) and isinstance(anchor.get("path"), str):
                requests.append({"path": anchor["path"], "reference": anchor.get("reference"), "origin": unit["id"] + "/" + str(anchor.get("role", "evidence"))})
    for case in cases:
        if isinstance(case, dict) and isinstance(case.get("path"), str):
            requests.append({"path": case["path"], "reference": case.get("reference"), "origin": "source-case/" + str(case.get("id"))})
    task_paths = sorted(selected_item.get("sources", [])) if selected else sorted(set(unmapped_paths + outside))
    requests.extend({"path": path, "origin": "capability-source" if selected else "unmapped-source"} for path in task_paths)
    task_hazards = []
    for path in task_paths:
        if hashes.get(path) is not None:
            task_hazards.extend(
                decision_hazards_for_source(
                    path,
                    safe(root, path).read_text(encoding="utf-8", errors="replace"),
                    hashes[path],
                )
            )
    source_review = source_review_plan(root, p, task_paths, cases)
    check_source_review_hashes(source_review, hashes)
    requests = source_review_order(requests, source_review)
    context = work_packet_excerpts(root, requests, hashes, max_source_bytes, max_excerpts)
    dependencies = sorted({identity for unit in selected_units for identity in unit.get("depends_on", [])} - shown_ids)
    cards = [{"id": unit["id"], "pending": unit["id"] in unit_pending, "finding_codes": unit_findings[unit["id"]],
              "fields": {key: work_packet_text(unit[key]) for key in ("capability", "trigger", "condition", "outcome", "owner", "reason") if key in unit},
              "unknown_dimensions": sorted(name for name, detail in unit.get("dimensions", {}).items() if isinstance(detail, dict) and detail.get("status") == "unknown"),
              "association": associations.get(unit["id"], [])} for unit in shown_units]
    scopes = {"capability_ids": [row["id"] for row in rows], "pending_capability_ids": [row["id"] for row in pending],
              "accessible_pending_ids": [row["id"] for row in accessible], "blocked_pending_ids": blocked,
              "unit_ids": sorted(by_unit), "pending_unit_ids": sorted(unit_pending),
              "removed_live_capability_ids": sorted(retained_capabilities), "removed_live_unit_ids": retained_units,
              "unreviewed_reclassified_capability_ids": sorted(reclassified),
              "removed_live_source_case_ids": sorted(retained_cases), "changed_reviewed_source_case_ids": sorted(changed_cases),
              "source_case_ids": sorted(item["id"] + "/" + str(case.get("id")) for item in capabilities for case in item.get("source_cases", [])),
              "pending_source_case_ids": sorted(item["id"] + "/" + str(case.get("id")) for item in capabilities for case in item.get("source_cases", [])
                  if map_stale or any(finding.get("capability") == item["id"] and finding.get("case") == case.get("id") for finding in case_findings)),
              "unassociated_unit_ids": sorted(set(by_unit) - owned_units),
              "source_paths": sorted(production), "unmapped_source_paths": unmapped_paths,
              "outside_source_paths": outside, "inventory_scope": authored.get("scope", "NOT_DECLARED"),
              "inventory_scope_reason": work_packet_text(authored.get("scope_reason", "Not authored")),
              "inventory_missing_source_paths": sorted(set(production) - set(data.get("sources", []))),
              "inventory_extra_source_paths": sorted(set(data.get("sources", [])) - set(production)),
              "semantic_completeness": "NOT_ASSESSED", "excluded_paths_policy": p.get("exclude", [])}
    scopes["counts"] = {key: len(value) for key, value in scopes.items() if isinstance(value, list)}
    scopes["source_scope_incomplete"] = bool(not map_review or map_stale or unmapped_paths or outside
                                               or scopes["inventory_scope"] != "whole" or scopes["inventory_missing_source_paths"]
                                               or scopes["inventory_extra_source_paths"])
    checklist = [
        ("entry-registration", "Follow the actual entry/registration and local caller; distinguish definitions from enabled paths."),
        ("earlier-rejection", "Inspect earlier rejects and validation order for each stimulus; record what prevents the selected branch."),
        ("condition-overlap", "Pair the literal stimulus with a reachable case that changes one deciding input or initial state. "
         "Trace the first differing guard and observable effect, including overlapping conditions and equality."),
        ("caller-return", "Trace return/error values back through callers; identify propagated, transformed, ignored and asynchronous results."),
        ("effect-observer", "Follow each selected occurrence through dispatch to the actual observer. Count callbacks reached and "
         "separate caller writes from callback effects, including changes committed before an error."),
        ("build-variants", "Inspect build/configuration selectors and consumers; retain unavailable variants and external peers as explicit gaps."),
    ]
    result = {"schema_version": 1, "status": "PENDING" if pending or unit_pending or issues or scopes["source_scope_incomplete"] else "NO_PENDING_WORK",
            "task": {"kind": "capability" if selected else "source-scope-reconciliation" if unmapped_paths or outside or not map_review else "navigation-checkpoint",
                     "capability": selected_id, "selection_reason": selection_reason,
                     "purpose": work_packet_text(selected_item.get("purpose", "Reconcile unresolved source scope or inspect the unchanged-work checkpoint.")),
                     "unit_ids": [unit["id"] for unit in selected_units],
                     "source_related_unit_ids": selected["source_related_unit_ids"] if selected else [],
                     "source_case_ids": [case.get("id") for case in cases],
                     "source_cases": [{"id": case.get("id"), "stimulus": work_packet_text(case.get("stimulus")),
                                       "path": case.get("path"), "reference": case.get("reference"),
                                       "finding_codes": [f["code"] for f in case_findings
                                                         if f.get("capability") == selected_id and f.get("case") == case.get("id")],
                                       **({"outcome_fields": case["outcome_fields"]} if "outcome_fields" in case else {})}
                                      for case in cases[:8]],
                     "unshown_source_case_ids": [case.get("id") for case in cases[8:]],
                     "checklist": [{"id": name, "action": action, "unit_ids": [unit["id"] for unit in selected_units],
                                    "source_case_ids": [case.get("id") for case in cases]} for name, action in checklist],
                     "next_artifacts": [{"path": behavior_document, "action": "Extend source-authored units in this existing inventory; draft every pending capability before polishing one unit."},
                                        {"path": map_document, "action": "Reconcile missing source cases/scope in the existing capability map; retain IDs and pending responsibilities."},
                                        {"path": p["paths"]["specs"], "action": "After source review, enrich the owning Requirement/Scenario and actual assertion mapping; preserve existing IDs."}],
                     "draft": work_packet_draft(behavior_document, selected_id, shown_units[0] if shown_units else None) if selected else None},
            "context": {**context, "units": cards, "unshown_unit_ids": [unit["id"] for unit in selected_units if unit["id"] not in shown_ids],
                        "unshown_dependency_ids": dependencies, "unknown_dependency_ids": sorted(set(dependencies) - set(by_unit)),
                        "decision_hazards": task_hazards[:24], "source_review": source_review,
                        "unshown_decision_hazard_count": max(0, len(task_hazards) - 24),
                        "dependency_discovery": "NOT_ASSESSED: declared edges only; inspect callers, consumers and build variants."},
            "scope": scopes, "remaining_work": rows, "authority_issues": issues,
            "inputs": {"sha256": signature, "files": hashes, "policy_sha256": digest(dump(p).encode()),
                       "changed_since_capability_review": sorted(path for path, expected in map_review.get("sources", {}).items() if hashes.get(path) != expected),
                       "changed_since_behavior_review": sorted(path for path, expected in behavior_review.get("inputs", {}).items() if hashes.get(path) != expected)},
            "navigation": {"recorded": record, "same_inputs": same, "work_inputs_sha256": navigation_signature, "observed_capability_ids": sorted(seen),
                           "observation": "same-input-no-progress" if same else "new-input-observation",
                           "unvisited_accessible_pending_ids": [row["id"] for row in accessible if row["id"] not in seen],
                           "progress_claimed": False, "checkpoint": ".ai/runtime/behavior-work.json" if record else None},
            "meaning": "Bounded source-guided work, not semantic approval or a second fact ledger. All pending/blocked IDs remain in scope; no validators, tests, audits or acceptance gates are waived."}
    if checkpoint is not None: atomic(checkpoint_path, dump(checkpoint))
    return result


def baseline_challenge_packet(root, p, capability=None, max_source_bytes=24000, max_excerpts=16, output=None):
    """Bundle drafted Specs, bounded source excerpts and decision hazards into one self-contained reviewer packet."""
    if not 1 <= max_source_bytes <= 262144 or not 1 <= max_excerpts <= 64:
        raise KitError("Challenge packets allow 1..262144 source bytes and 1..64 excerpts")
    map_review = read_json(safe(root, ".ai/capability-coverage-review.json"), {})
    mapped = (
        read_json(safe(root, map_review["document"]), {})
        if map_review.get("document") and safe(root, map_review["document"]).is_file()
        else {}
    )
    capabilities = mapped.get("capabilities", []) if isinstance(mapped.get("capabilities"), list) else []
    if capability is not None:
        matched = next((item for item in capabilities if isinstance(item, dict) and item.get("id") == capability), None)
        if matched is None:
            raise KitError(f"Unknown capability ID: {capability}; use IDs from the recorded map")
        selected_caps = [matched]
    else:
        selected_caps = [item for item in capabilities if isinstance(item, dict) and item.get("status") != "excluded"]

    if selected_caps:
        declared_sources = sorted({src for item in selected_caps for src in item.get("sources", []) if isinstance(src, str)})
        scoped_sources = sorted({
            src
            for item in selected_caps
            for src in item.get("sources", [])
            if isinstance(src, str) and safe(root, src).is_file()
        })
    else:
        scoped_sources = sorted(capability_sources(root, p))
        declared_sources = scoped_sources

    all_spec_hashes = spec_hashes(root, p)
    all_records = current_spec_records(root, p)
    if capability is not None:
        declared_reqs = {
            req
            for req in selected_caps[0].get("requirements", [])
            if isinstance(req, str)
        }
        behavior_review = read_json(safe(root, ".ai/behavior-review.json"), {})
        behavior_document = behavior_review.get("document", p["paths"]["baseline"] + "/behavior-inventory.json")
        authored = read_json(safe(root, behavior_document), {}) if safe(root, behavior_document).is_file() else {}
        unit_spec_paths = set()
        for unit in authored.get("units", []) if isinstance(authored.get("units"), list) else []:
            if isinstance(unit, dict) and unit.get("capability") == capability:
                if isinstance(unit.get("spec_path"), str) and unit["spec_path"]:
                    unit_spec_paths.add(unit["spec_path"])
                if isinstance(unit.get("requirement"), str) and unit["requirement"]:
                    declared_reqs.add(unit["requirement"])
        scoped_spec_paths = sorted(
            path
            for path in all_spec_hashes
            if Path(path).parent.name == capability
            or path in unit_spec_paths
            or any(rec["path"] == path and rec["id"] in declared_reqs for rec in all_records)
        )
    else:
        scoped_spec_paths = sorted(all_spec_hashes)

    specs_map = {
        path: readback_spec_text(safe(root, path).read_text(encoding="utf-8"), True)
        for path in scoped_spec_paths
    }
    requirements_index = []
    for path in scoped_spec_paths:
        cap_name = Path(path).parent.name
        for rec in spec_records(specs_map[path], cap_name):
            if rec["section"] in {"REMOVED", "RENAMED"}:
                continue
            scenarios = [
                m.group(1).strip()
                for m in re.finditer(r"(?m)^#### Scenario:[ \t]*([^\n]+)", markdown_structure(rec["body"], comments=True))
            ]
            requirements_index.append({
                "id": rec["id"],
                "label": rec["label"],
                "path": path,
                "line": rec["line"],
                "scenarios": scenarios,
            })

    hashes = {path: digest(safe(root, path).read_bytes()) for path in scoped_sources}
    hazards = [
        h
        for path in scoped_sources
        for h in decision_hazards_for_source(
            path,
            safe(root, path).read_text(encoding="utf-8", errors="replace"),
            hashes[path],
        )
    ]
    requests = [
        {"path": h["path"], "reference": h["reference"], "origin": "hazard/" + h["kind"]}
        for h in hazards
    ]
    source_review = source_review_plan(root, p, declared_sources, [case for item in selected_caps for case in item.get("source_cases", [])])
    check_source_review_hashes(source_review, hashes)
    hashes.update(source_review["source_hashes"])
    requests.extend({"path": path, "origin": "capability-source"} for path in scoped_sources)
    requests = challenge_source_requests(requests, source_review)
    excerpts = work_packet_excerpts(root, requests, hashes, max_source_bytes, max_excerpts)
    packaging = challenge_packaging(source_review, excerpts, hashes)

    stimuli = [
        {
            "capability": item.get("id"),
            "id": case.get("id"),
            "stimulus": work_packet_text(case.get("stimulus")),
            **({"outcome_fields": case["outcome_fields"]} if "outcome_fields" in case else {}),
        }
        for item in selected_caps
        for case in item.get("source_cases", [])
        if isinstance(case, dict) and isinstance(case.get("id"), str)
    ]

    packet = {
        "schema_version": 1,
        "status": "READY" if specs_map and scoped_sources and packaging["status"] == "READY" else "PENDING",
        "capability": capability,
        "capabilities_in_scope": [
            {
                "id": item.get("id"),
                "kind": item.get("kind"),
                "purpose": work_packet_text(item.get("purpose", "")),
                "sources": item.get("sources", []),
                "requirements": item.get("requirements", []),
            }
            for item in selected_caps
        ],
        "specs": specs_map,
        "requirements": requirements_index,
        "stimuli": stimuli,
        "source_context": {
            **excerpts,
            "decision_hazards": hazards, "source_review": source_review, "packaging": packaging,
        },
        "inputs": {
            "sources": hashes,
            "specs": {path: digest(safe(root, path).read_bytes()) for path in scoped_spec_paths},
        },
        "response_contract": {
            "role": "fresh-source-challenger",
            "rules": [
                "Compare drafted Specification clauses directly against supplied source excerpts and decision_hazards.",
                "Return concrete findings only; do NOT rewrite Specification prose or supply unverified defaults.",
                "Select contrasting decisions independently from source_review, not only the author’s stimuli; cite cue ID, deciding condition, source anchor and missing observable result. Anchor overlap is not coverage. Trace caller and observable effects. Unshown source remains unreviewed, never certify from excerpts alone.",
                "Vary one reachable deciding condition per claim (duplicate registration, callback reentrancy or self-removal, omitted versus explicit None, partial state commit before error) and report any divergence.",
            ],
            "output_schema": {
                "findings": [
                    {
                        "id": "CHAL-001",
                        "severity": "contradiction | missing-condition | omitted-surface | ambiguity",
                        "spec_path": "openspec/specs/<capability>/spec.md",
                        "requirement": "REQ-...",
                        "scenario": "Optional Scenario name",
                        "stimulus": "Concrete reachable input or call sequence",
                        "spec_implies": "Outcome implied by literal Specification text",
                        "source_outcome": "Outcome established from source",
                        "deciding_reference": "path:Lx-Ly",
                    }
                ]
            },
        },
        "meaning": "Source-isolated draft challenge input; excludes author self-grades and recorded source_outcome values. Creating this packet does not record an audit or certify behavior.",
    }

    if output is not None:
        out_path = safe(root, output)
        rel_out = out_path.relative_to(root).as_posix()
        if _is_protected_output_path(root, p, out_path):
            raise KitError("Refusing to overwrite production source or specification with a challenge packet")
        atomic(out_path, dump(packet))
        packet["output"] = rel_out
    return packet


GENERATION_STAGES = ("source", "spec", "challenge")
GENERATION_TASKS = ".ai/runtime/behavior-tasks.json"


@contextlib.contextmanager
def generation_lock(root):
    """The OS releases this short receipt lock even if a worker is killed during a CLI call."""
    path = safe(root, ".ai/runtime/locks/behavior-tasks.lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        if os.name == "nt":
            import msvcrt
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        yield


def generation_dependencies(root, units, unit_index, inventory):
    """Track the declared source dependencies, including cycles, without inferring a call graph."""
    pending = [key for u in units for key in u.get("depends_on", [])]
    seen = {u["id"] for u in units}
    dependencies = {}
    while pending:
        key = pending.pop()
        if key in seen:
            continue
        seen.add(key)
        if key not in unit_index:
            raise KitError(f"Inspect missing declared dependency {key}")
        unit = behavior_expand({**inventory, "units": [unit_index[key]]})["units"][0]
        anchors = unit.get("evidence", [])
        if not anchors or not all(behavior_anchor(root, e) for e in anchors):
            raise KitError(f"Inspect missing source evidence for dependency {key}")
        dependencies[key] = {"facts": [unit.get(k) for k in ("trigger", "condition", "outcome", "contract_facts")],
                             "evidence": anchors, "sources": {e["path"]: digest(safe(root, e["path"]).read_bytes()) for e in anchors}}
        pending.extend(unit.get("depends_on", []))
    return dependencies


def verified_challenge_counterexamples(root, p, item, owned, inputs, document):
    """Verify a fresh, frozen baseline-verify --counterexamples run for this capability's mapped probes."""
    plan = counterexample_plan_for_units(root, p, document, owned)
    mapped = [row for row in plan["rows"] if row["mapped"]]
    if not mapped:
        return {"required": 0, "verified": []}
    required_keys = sorted({(r["unit"], r["check"], r["case"], r["test"], r["reference"], r["assertion"]) for r in mapped})
    policy_path = safe(root, POLICY)
    expected_files = {POLICY: digest(policy_path.read_bytes()) if policy_path.is_file() else None, **inputs}
    test_hashes = {}
    for row in mapped:
        test_path = row["test"]
        if test_path not in test_hashes:
            candidate = safe(root, test_path)
            test_hashes[test_path] = digest(candidate.read_bytes()) if candidate.is_file() else None
            expected_files[test_path] = test_hashes[test_path]
    runs_dir = safe(root, ".ai/runtime/runs")
    if runs_dir.is_dir():
        for run_dir in sorted((d for d in runs_dir.iterdir() if d.is_dir()), key=lambda d: d.name, reverse=True):
            try:
                result = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
                run_inputs = json.loads((run_dir / "inputs.json").read_text(encoding="utf-8"))
            except (OSError, ValueError, TypeError, UnicodeError):
                continue
            if not isinstance(result, dict) or not isinstance(run_inputs, dict):
                continue
            if (result.get("report_kind") != "baseline-check-execution"
                    or (result.get("inputs") or {}).get("binding") != "UNCHANGED_DURING_RUN"):
                continue
            ce = result.get("counterexamples")
            if not isinstance(ce, dict) or ce.get("input_binding") != "FROZEN":
                continue
            run_files = run_inputs.get("files")
            if not isinstance(run_files, dict) or any(run_files.get(path) != sha for path, sha in expected_files.items()):
                continue
            passing = {
                (r.get("unit"), r.get("check"), r.get("case"), r.get("test"), r.get("reference"), r.get("assertion"))
                for r in ce.get("rows", [])
                if isinstance(r, dict) and r.get("mapped") is True and r.get("execution") == "PASS"
            }
            if all(key in passing for key in required_keys):
                return {"required": len(required_keys),
                        "verified": [[*key, test_hashes[key[3]], "PASS"] for key in required_keys]}
    return {"required": len(required_keys), "verified": None}


def generation_stage_evidence(root, item, units, specs, sources, dependencies, p=None, inventory_doc=None):
    """Inputs exclude the outputs being authored. Receipts depend on the previous stage."""
    inputs = {path: sources.get(path) for path in item["sources"]}
    if not inputs or any(value is None for value in inputs.values()):
        raise KitError("Reconcile unavailable production sources for this capability")
    units = sorted(units, key=lambda u: u["id"])
    source_facts = [{k: u.get(k) for k in ("id", "capability", "owner", "trigger", "condition", "outcome",
                                           "evidence", "depends_on", "contract_facts")} for u in units]
    samples = item.get("source_cases", [])
    validate_source_cases(root, item, sources)
    source_ready = bool(units) and (item["kind"] != "business" or bool(samples)) and all(
        all(isinstance(u.get(k), str) and u[k].strip() for k in ("trigger", "condition", "outcome"))
        and u.get("evidence") and all(behavior_anchor(root, e) and e["path"] in inputs for e in u["evidence"])
        for u in units)
    requirements = set(item.get("requirements", [])) | {u["requirement"] for u in units if u.get("requirement")}
    clauses = [(r["id"], r["path"], r["raw"]) for r in specs if r["id"] in requirements]
    spec_ready = bool(clauses) and len(clauses) == len(requirements) and {r[0] for r in clauses} == requirements
    locations = {(identity, path) for identity, path, _ in clauses}
    spec_ready = spec_ready and all(
        (u.get("requirement"), u.get("spec_path")) in locations
        or (u.get("disposition") == "baseline" and u.get("reason") and not u.get("requirement")) for u in units)
    bindings = [(u["id"], u.get("requirement"), u.get("spec_path"), u.get("reason") if not u.get("requirement") else None)
                for u in units]
    spec_ready = spec_ready and all(spec_scenarios(body) and re.search(r"\b(SHALL|MUST)\b", markdown_prose(body), re.I)
                                   for _, _, body in clauses)
    challenges = [(u["id"], u.get("challenge") or {}) for u in units]
    challenge_ready = bool(challenges) and all(
        isinstance(c, dict) and c.get("result") == "supported"
        and all(isinstance(c.get(k), str) and c[k].strip() for k in ("counterexample", "alternative", "reason"))
        for _, c in challenges)
    ce_gate = (verified_challenge_counterexamples(root, p, item, units, inputs,
                                              inventory_doc or p["paths"]["baseline"] + "/behavior-inventory.json")
               if p is not None else {"required": 0, "verified": []})
    missing_counterexamples = ce_gate["required"] > 0 and ce_gate["verified"] is None
    if ce_gate["required"] > 0:
        challenge_ready = challenge_ready and not missing_counterexamples
        challenge_output = [challenges, ce_gate["verified"]]
    else:
        challenge_output = challenges
    signature = digest(dump([item["id"], item["kind"], item["purpose"], inputs, dependencies]).encode())
    stages = {}
    for name, ready, output in (
            ("source", source_ready, [source_facts, sorted(samples, key=lambda c: c["id"])]),
            ("spec", spec_ready, [clauses, bindings]), ("challenge", challenge_ready, challenge_output)):
        before = signature
        signature = digest(dump([before, output]).encode())
        stages[name] = {"input": before, "result": signature, "ready": ready}
        if name == "challenge" and missing_counterexamples:
            stages[name]["missing_counterexamples"] = True
    return stages


def generation_attempt(task, row, action, stage, attempt, snapshot, units, samples):
    capability = row["capability"]
    ticket = None
    if stage not in row["stages"]:
        raise KitError(row.get("reason", "Task is unavailable"))
    history = task["attempts"].setdefault(stage, [])
    last = history[-1] if history else {}
    status = row["stages"][stage]
    timestamp = time.time()
    if action == "finish" and status == "current" and last.get("attempt") == attempt:
        return {"status": "RECORDED", "capability": capability, "stage": stage, "attempt": attempt,
                "elapsed_seconds": last["elapsed_seconds"]}
    if row["next_stage"] != stage:
        raise KitError("Select the first unfinished or stale stage for this capability")
    if action == "start" and status not in {"pending", "stale"}:
        raise KitError("Stage already started; use resume with its current attempt ID")
    if action in {"resume", "finish"} and (last.get("state") != "running" or attempt != last.get("attempt")):
        raise KitError("Attempt changed; inspect the current task status")
    if action == "resume":
        last.update(state="interrupted", superseded_at=timestamp, elapsed_seconds=None)
    if action in {"start", "resume"}:
        ticket = uuid.uuid4().hex
        history.append({"attempt": ticket, "state": "running", "started_at": timestamp, "input": snapshot["input"]})
    else:
        if stage == "challenge" and status == "running" and snapshot.get("missing_counterexamples"):
            raise KitError(
                f"Mapped counterexamples for capability '{capability}' lack a fresh passing execution; "
                "run 'ark baseline verify --counterexamples' against current source and test files before finishing challenge."
            )
        if status != "running" or not snapshot["ready"]:
            raise KitError("Inputs changed or stage evidence incomplete; inspect the artifacts and resume if inputs changed")
        last.update(state="finished", finished_at=timestamp, elapsed_seconds=round(max(0, timestamp - last["started_at"]), 3),
                    result=snapshot["result"])
        if stage == "source":
            task["units"] = sorted(set(task["units"]) | {u["id"] for u in units})
            task["cases"] = sorted(set(task["cases"]) | {c["id"] for c in samples})
    return {"status": "RECORDED", "capability": capability, "stage": stage, "attempt": ticket or attempt,
            "elapsed_seconds": history[-1].get("elapsed_seconds")}


def generation_tasks(root, p, action="status", capability=None, stage=None, attempt=None):
    """Record recoverable authoring work separately from the evidence and acceptance gates."""
    path = safe(root, GENERATION_TASKS)
    state = read_json(path, {"tasks": {}})
    tasks = state["tasks"]
    review = read_json(safe(root, ".ai/capability-coverage-review.json"), {})
    updating = action in {"start", "resume", "finish"}
    if not review or (not tasks and action != "open"):
        raise KitError("Record the capability map, then run baseline behavior-tasks open")
    map_path = safe(root, review["document"])
    map_bytes = map_path.read_bytes()
    mapped = json.loads(map_bytes)
    caps = {c["id"]: c for c in mapped["capabilities"]}
    if len(caps) != len(mapped["capabilities"]):
        raise KitError("Duplicate capability IDs in the current map")
    if updating:
        # Work on a single capability without hashing unrelated production modules.
        names = caps.get(capability, {}).get("sources", [])
        sources = {name: digest(safe(root, name).read_bytes()) for name in names
                   if safe(root, name).is_file() and is_behavior(name, p)
                   and any(under(name, prefix) for prefix in p["source_paths"])
                   and not any(under(name, prefix) for prefix in p["test_paths"]) and not excluded(name, p)}
        current_map = False
    else:
        sources = capability_sources(root, p)
        current_map = digest(map_bytes) == review["sha256"] and sources == review["sources"]
    behavior = read_json(safe(root, ".ai/behavior-review.json"), {})
    inventory = read_json(safe(root, behavior.get("document", p["paths"]["baseline"] + "/behavior-inventory.json")), {})
    units = inventory.get("units", [])
    specs = current_spec_records(root, p)
    unit_index = {u["id"]: u for u in units if isinstance(u, dict) and isinstance(u.get("id"), str)}
    groups = {key: [] for key in caps}
    for u in units:
        if not isinstance(u, dict) or not isinstance(u.get("id"), str):
            continue
        owner = u.get("capability")
        if isinstance(owner, str) and owner in groups:
            groups[owner].append(u)
        elif u.get("requirement"):
            for key, cap in caps.items():
                if u["requirement"] in cap.get("requirements", []):
                    groups[key].append(u)
    if action == "open":
        if not current_map:
            raise KitError("Re-record the changed map and production scope before opening or extending the denominator")
        for key, cap in caps.items():
            task = tasks.setdefault(key, {"attempts": {}, "units": [], "cases": [], "kind": cap["kind"]})
            task["units"] = sorted(set(task["units"]) | {u["id"] for u in groups[key]})
            task["cases"] = sorted(set(task["cases"]) | {c["id"] for c in cap.get("source_cases", [])})
    elif action != "status":
        if capability not in tasks or stage not in GENERATION_STAGES:
            raise KitError("Select a frozen capability ID and a source, spec or challenge stage")
    rows, evidence, ready_work, running = [], {}, [], []
    for key in ([capability] if updating else sorted(tasks)):
        task = tasks[key]
        cap = caps.get(key)
        history = task["attempts"]
        row = {"capability": key, "stages": {}, "attempts": history}
        rows.append(row)
        if cap is None:
            row.update(state="blocked", reason="Capability removed from the frozen scope")
            continue
        if cap.get("status") == "excluded" or cap.get("kind") != task["kind"]:
            reviewed_exclusion = current_map and task["kind"] == cap.get("kind") == "supporting" and bool(cap.get("reason"))
            row.update(state="excluded" if reviewed_exclusion else "blocked", reason=cap.get("reason") or "Reconcile changed scope")
            continue
        try:
            if (set(task["units"]) - {u["id"] for u in groups[key]}
                    or set(task["cases"]) - {c["id"] for c in cap.get("source_cases", [])}):
                raise KitError("Restore missing frozen behavior units or source cases")
            owned = behavior_expand({**inventory, "units": groups[key]})["units"]
            if len({u["id"] for u in owned}) != len(owned):
                raise KitError("Duplicate owned behavior unit IDs")
            dependencies = generation_dependencies(root, owned, unit_index, inventory)
            evidence[key] = generation_stage_evidence(
                root, cap, owned, specs, sources, dependencies,
                p=p, inventory_doc=behavior.get("document", p["paths"]["baseline"] + "/behavior-inventory.json"),
            )
        except (KitError, KeyError, TypeError, ValueError) as exc:
            row.update(state="blocked", reason=str(exc))
            continue
        pending = None
        for name in GENERATION_STAGES:
            previous = history.get(name, [])
            last = previous[-1] if previous else {}
            snapshot = evidence[key][name]
            if pending:
                status = "waiting"
            elif last.get("state") == "running":
                status = "running" if last["input"] == snapshot["input"] else "interrupted-input-changed"
            elif last.get("state") == "finished" and last["result"] == snapshot["result"] and snapshot["ready"]:
                status = "current"
            else:
                status = "stale" if previous else "pending"
            row["stages"][name] = status
            if pending is None and status != "current":
                pending = name
                entry = {"capability": key, "stage": name}
                if last.get("state") == "running":
                    running.append(dict(entry, attempt=last["attempt"]))
                else:
                    ready_work.append(entry)
        row.update(state=row["stages"][pending] if pending else "complete", next_stage=pending)
    if updating:
        result = generation_attempt(tasks[capability], rows[0], action, stage, attempt,
                                    evidence.get(capability, {}).get(stage), groups.get(capability, []),
                                    caps.get(capability, {}).get("source_cases", []))
        atomic(path, dump(state))
        return result
    if action == "open":
        atomic(path, dump(state))
    excluded_count = sum(r["state"] == "excluded" for r in rows)
    complete = sum(r["state"] == "complete" for r in rows)
    associated = {u["id"] for group in groups.values() for u in group}
    scope = {"map_current": current_map, "new_capability_ids": sorted(set(caps) - set(tasks)),
             "unassigned_units": sorted(set(unit_index) - associated),
             "invalid_or_duplicate_units": len(units) - len(unit_index),
             "unmapped_sources": sorted(set(sources) - {name for c in caps.values() for name in c.get("sources", [])}),
             "outside_sources": [name for f in source_scope_findings(root, p) for name in f["paths"]]}
    complete_scope = current_map and not any(v for k, v in scope.items() if k != "map_current")
    return {"status": "DRAFTS_COMPLETE" if rows and complete + excluded_count == len(rows) and complete_scope else "PENDING",
            "denominator": len(rows), "complete": complete, "excluded": excluded_count, "tasks": rows, "scope": scope,
            "next": min(ready_work, key=lambda e: GENERATION_STAGES.index(e["stage"]), default=None),
            "running": running, "meaning": "Stage receipts track authoring and wall time. Audit, readback and executed verification remain separate."}


def generation_admission(root, p):
    """Summarize an existing queue for whole-scope closure, without writing it."""
    if not safe(root, GENERATION_TASKS).exists():
        return None  # Existing installations may predate the optional authoring ledger.
    try:
        queue = generation_tasks(root, p)
    except (KitError, OSError, KeyError, ValueError, TypeError, AttributeError, IndexError) as exc:
        return {"status": "PENDING", "next": None, "running": [], "scope": {},
                "reason": f"Cannot read or revalidate the existing L2 queue: {exc}"}
    result = {key: queue[key] for key in ("status", "denominator", "complete", "excluded", "next", "running", "scope")}
    result["blocked"] = [{"capability": row["capability"], "reason": row["reason"]}
                         for row in queue["tasks"] if row["state"] == "blocked"]
    if any(value for key, value in queue["scope"].items() if key != "map_current") or not queue["scope"]["map_current"]:
        result["reason"] = "Review the changed capability map and production scope explicitly; preserve the frozen queue."
    elif queue["next"]:
        result["reason"] = "Continue the next available frozen capability stage."
    elif queue["running"]:
        result["reason"] = ("Waiting for active attempts and unresolved blocked capabilities." if result["blocked"]
                            else "Waiting for active attempts; resume only a confirmed interrupted attempt.")
    elif queue["status"] != "DRAFTS_COMPLETE":
        result["reason"] = "Resolve blocked capabilities without discarding frozen evidence."
    return result


def baseline_next(root, p, record=False, compact=False):
    """Derive recoverable work from existing authorities; do not create another ledger."""
    report = onboarding_status(root, p)
    stages = [
        ("verification", ("current-requirement-test", "behavior-assertion", "behavior-test-", "behavior-verification", "behavior-manual-"),
         "Inspect actual assertions and selected native cases; missing execution evidence does not call for rewriting a correct Spec."),
        ("project", ("project-entry", "openspec-config", "rule-source"), "Read project-entry/configuration guidance and reconcile the actual project inputs."),
        ("discover", ("discovery-", "capability-", "behavior-source", "baseline-unverified", "baseline-uninventoried", "baseline-removed"), "Run baseline discover; review listed production inputs, record module reviews, inspect contrasting paths and actual enablement, then reconcile candidates."),
        ("specify", ("behavior-", "spec-", "source-case"), "Review the affected behavior units and complete their current Requirement/Scenario outcomes."),
        ("readback", ("readback-",), "Freeze reader questions with readback-open, commit predictions, then adjudicate against source."),
        ("audit", ("source-audit", "onboarding-"), "Reopen source, record remaining findings, repair and recheck the affected scope."),
    ]
    tasks, assigned = [], set()
    for stage, prefixes, action in stages:
        selected = [item for item in report.get("findings", []) if item.get("code", "").startswith(prefixes) and item["code"] != "onboarding-l2-incomplete" and dump(item) not in assigned]
        if selected:
            task = {"stage": stage, "action": action, "findings": selected}
            if stage == "discover":
                task["source_review_pending"] = report.get("coverage", {}).get("source_review_pending", 0)
            tasks.append(task)
            assigned.update(dump(item) for item in selected)
    others = [item for item in report.get("findings", []) if dump(item) not in assigned
              and item.get("code") != "onboarding-l2-incomplete"]
    if others: tasks.append({"stage": "reconcile", "action": "Resolve the remaining concrete findings, retaining unavailable evidence as pending.", "findings": others})
    # Keep verification debt visible after accessible discovery/authoring work.
    tasks.sort(key=lambda task: task["stage"] == "verification")
    generation = report.get("generation")
    l2_pending = generation is not None and generation["status"] != "DRAFTS_COMPLETE"
    if l2_pending:
        tasks = [task for task in tasks if task["stage"] not in {"readback", "audit", "specify"}]
        tasks.insert(0, {"stage": "l2-generation", "action": generation["reason"],
                         "work": generation["next"], "running": generation["running"],
                         "blocked_count": len(generation.get("blocked", [])),
                         "findings": [item for item in report["findings"] if item["code"] == "onboarding-l2-incomplete"]})
    progress = None
    if record:
        path = safe(root, ".ai/runtime/onboarding-progress.json")
        previous = read_json(path, {})
        signature = digest(dump({"inputs": onboarding_inputs(root, p), "findings": report.get("findings", [])}).encode())
        repeated = previous.get("consecutive_unchanged", 0) + 1 if previous.get("fingerprint") == signature else 0
        progress = {"fingerprint": signature, "observed_at": now(), "consecutive_unchanged": repeated,
                    "observation": "unchanged" if repeated else "new-or-changed", "pending_stages": [t["stage"] for t in tasks],
                    "diagnostic": "Same inputs/findings observed repeatedly: finish a concrete source/evidence task or checkpoint the actual blocker; rerunning checks alone cannot advance work." if repeated >= 2 and tasks else None}
        atomic(path, dump(progress))
    if compact:
        summaries = [{"stage": t["stage"], "action": t["action"], "finding_count": len(t["findings"]), **({"source_review_pending": t["source_review_pending"]} if "source_review_pending" in t else {}), **({"work": t["work"], "running": t["running"], "blocked_count": t["blocked_count"]} if "work" in t else {})} for t in tasks]
        examples = [{k: (v[:300] + "…" if isinstance(v, str) and len(v) > 300 else v)
                     for k, v in item.items() if k in {"status", "code", "path", "unit", "candidate", "message"}}
                    for item in (tasks[0]["findings"][:5] if tasks else [])]
        return {"status": report["status"], "finding_count": len(report.get("findings", [])),
                "next": dict(summaries[0], examples=examples) if summaries else None,
                "remaining_stages": summaries, "progress": progress, "full_report": "ark baseline next",
                "meaning": "Bounded navigation only; all findings and acceptance conditions remain in the full report."}
    return {"status": report["status"], "next": tasks[0] if tasks else None, "remaining_stages": tasks, "progress": progress,
            "meaning": "Next work derived from current evidence; --record saves an observation checkpoint, never semantic approval or a timeout waiver."}


def baseline_spec_status(root, p, scope=None):
    """Check declared contract-to-current-spec handoff; never infer semantics from code."""
    documents = [item for item in knowledge_status(root, p, scope)["documents"]
                 if item["kind"] == "contract" and item["state"] != "obsolete"]
    findings, linked = baseline_orphan_findings(root, p, scope), set()
    records = current_spec_records(root, p)
    current = {item["id"]: item for item in records}
    if not documents:
        findings.append({"status": "PENDING", "code": "baseline-contract-missing",
                         "message": "No registered observable contracts in scope; inventory or module prose alone does not complete baseline specification."})
    for item in documents:
        document = item["document"]
        if item["freshness"] != "current":
            findings.append({"status": "PENDING", "code": "baseline-spec-stale", "path": document,
                             "message": "Refresh source/document/decision evidence before claiming current specification coverage."})
        requirements = item.get("promoted_to", [])
        if item["state"] != "promoted" or not requirements:
            findings.append({"status": "PENDING", "code": "baseline-spec-missing", "path": document,
                             "message": "Write or reuse source-backed current requirements, record the preservation decision and promote selected promises. Record defects/unknowns separately; do not silently approve them."})
        for identity in requirements:
            record = current.get(identity)
            if not record:
                findings.append({"status": "FAIL", "code": "baseline-spec-removed", "path": document,
                                 "message": f"Missing current requirement: {identity}"})
                continue
            references = re.findall(r"(?im)^Baseline:\s*`?([^\s`]+)", record["body"])
            if not any(reference.split('#', 1)[0] == document for reference in references):
                findings.append({"status": "PENDING", "code": "baseline-spec-evidence", "path": record["path"],
                                 "message": f"{identity} must cite Baseline: {document}; preserve native IDs and add the evidence link rather than duplicating the requirement."})
            linked.add(identity)
    spec_paths = None
    if scope:
        spec_paths = [safe(root, name) for name in sorted({record["path"] for record in records if record["id"] in linked})]
    review = read_json(safe(root, ".ai/behavior-review.json"), {})
    if review.get("linked_source_cases"):
        findings.extend(f for f in behavior_status(root, p)["findings"]
                        if f["code"] == "behavior-spec-review-required" and (not scope or f["requirement"] in linked))
    findings += specification_findings(root, p, spec_paths)
    verification_records = [item for item in records if item["id"] in linked]
    verification = requirement_test_findings(root, p, verification_records, current=True)
    if not verification_records:
        verification.append({"status": "PENDING", "code": "baseline-verification-no-targets",
                             "message": "No promoted current requirements were evaluated in this scope; an empty mapping check is not PASS."})
    return {"status": overall(findings + verification, []), "specification_status": overall(findings, []),
            "verification_status": overall(verification, []), "verification_requirement_count": len(verification_records),
            "verification_scope": "Promoted current requirements in the selected contract scope; excludes unpromoted clauses and business execution.",
            "contracts": [item["document"] for item in documents],
            "requirements": sorted(linked), "findings": findings + verification,
            "scope": "Registered contracts plus independently discovered contract files/current-spec contract references; test mapping is not execution.",
            "meaning": "Declared contract/spec links and verification mappings only; not semantic completeness, owner approval or executed business tests."}


def delivery_knowledge_findings(root, p, scope, scope_exclusions=()):
    if not scope:
        return []
    return [{"status": "PENDING", "code": "knowledge-stale", "path": item["document"],
             "message": f"Recheck affected knowledge {item['document']} against {item['changed']}; refresh its declaration or explicitly retire it with a decision. Original snapshots stay immutable."}
            for item in knowledge_status(root, p, scope, scope_exclusions)["documents"] if item["freshness"] == "stale"]


def knowledge_transition(root, p, document, reviewer, decision, requirements=None, obsolete=False):
    base = p["paths"]["baseline"]
    index = read_json(safe(root, base + "/knowledge.json"))
    if document not in index["documents"]:
        raise KitError("Register source-backed knowledge before transitioning it")
    artifact = safe(root, decision)
    if not reviewer.strip() or not artifact.is_file() or not artifact.read_bytes().strip():
        raise KitError("An actual accepted decision/compatibility artifact and reviewer are required")
    if not obsolete:
        status = next(item for item in knowledge_status(root, p)["documents"] if item["document"] == document)
        if status["freshness"] != "current":
            raise KitError("Refresh stale source/document evidence before promotion")
        current = current_requirement_ids(root, p)
        if not requirements or not set(requirements).issubset(current):
            raise KitError("Promotion must name real current requirement declarations")
    item = index["documents"][document]
    item.update(state="obsolete" if obsolete else "promoted", promoted_to=[] if obsolete else requirements,
                decision=decision, decision_sha256=digest(artifact.read_bytes()), decision_reviewer=reviewer)
    event = {"document": document, "record": item, "decision_text": artifact.read_text(encoding="utf-8"), "recorded_at": now(), "meaning": "Recorded decision; authority and semantic quality require review"}
    event_path = evidence_root(p) + "/transitions/" + digest(dump(event).encode()) + ".json"
    transact(root, {base + "/knowledge.json": dump(index), event_path: dump(event)})
    baseline_index_refresh(root, p)
    return {"status": "PASS", "state": item["state"], "document": document, "meaning": event["meaning"]}


def change_directories(root, p, archived=False):
    base = safe(root, p["paths"]["changes"])
    parents = [base] + ([base / "archive"] if archived else [])
    return sorted(path for parent in parents if parent.is_dir() for path in parent.iterdir()
                  if path.is_dir() and path.name != "archive" and
                  ((path / "ark.json").is_file() or (path / "proposal.md").is_file()))


def change_is_archived(root, p, directory):
    return directory.parent == safe(root, p["paths"]["changes"]) / "archive"


def proposal_field(proposal, name):
    """Read a single visible, line-oriented declaration in the native proposal."""
    visible = re.sub(r"<!--.*?(?:-->|\Z)", "", markdown_structure(proposal), flags=re.S)
    values = re.findall(rf"(?mi)^{re.escape(name)}:[ \t]*(.+?)[ \t]*$", visible)
    if len(values) > 1:
        raise KitError(f"Multiple {name}: fields in one proposal")
    return values[0].strip() if values else ""


def workflow_document(root, directory, name):
    """A native wrapper may cite one existing repository-local design or task document."""
    wrapper = fingerprint_file(root, (directory / name).relative_to(root).as_posix())
    if not wrapper.is_file():
        return "", None
    content = wrapper.read_text(encoding="utf-8")
    source = proposal_field(content, "Workflow-Source").strip("`")
    if not source:
        return content, None
    path = fingerprint_file(root, source)
    if not path.is_file() or path.suffix.lower() != ".md" or path == wrapper:
        raise KitError(f"{name} requires an existing distinct Markdown Workflow-Source: {source}")
    extra = path.read_text(encoding="utf-8")
    if not extra.strip() or proposal_field(extra, "Workflow-Source"):
        raise KitError(f"{name} Workflow-Source must contain the actual design or plan: {source}")
    return content + "\n" + extra, source


def proposal_scope_role(label):
    label = " ".join(label.casefold().replace("-", " ").split())
    if label in {"scope", "in scope", "scope and observable changes"}:
        return "declared"
    if label in {"out of scope", "not in scope", "non goals"}:
        return "excluded"
    return "context"


def proposal_scope_sections(proposal):
    parts = {"declared": [], "excluded": [], "context": []}
    sections = []
    continuation = None
    has_declaration = False
    for line in markdown_structure(proposal, comments=True, inline=False).splitlines():
        heading = re.match(r"^ {0,3}(#{1,6})[ \t]+(.+?)\s*#*\s*$", line)
        if heading:
            level = len(heading[1])
            sections = [section for section in sections if section[0] < level]
            title, _, inline_paths = heading[2].partition(":")
            role = proposal_scope_role(title)
            sections.append((level, role))
            if any(item[1] == "excluded" for item in sections):
                parts["excluded"].append(inline_paths)
            elif role == "declared":
                has_declaration = True
                parts["declared"].append(inline_paths)
            continuation = None
            continue
        roles = {role for _, role in sections}
        if "excluded" in roles:
            parts["excluded"].append(line)
            continue
        field = re.match(r"^\s*(?:[-+*]\s+)?(?:\*\*)?([A-Za-z][A-Za-z -]*?)(?:\*\*)?:"
                         r"(?:\*\*)?\s*(.*)$", line)
        role = proposal_scope_role(field[1]) if field else "context"
        if role != "context":
            has_declaration |= role == "declared"
            parts[role].append(field[2])
            continuation = role if not field[2] else None
            continue
        if continuation and re.match(r"^\s*[-+*]\s+", line):
            parts[continuation].append(line)
            continue
        if line.strip():
            continuation = None
        parts["declared" if "declared" in roles else "context"].append(line)
    return parts, has_declaration


def proposal_scope_paths(root, p, proposal, ref, *, legacy=False):
    parts, has_declaration = proposal_scope_sections(proposal)
    historical_modes, stable, contextual, inferred = {}, set(), set(), {}
    def historical_mode(path):
        if path not in historical_modes:
            raw = git(root, "--literal-pathspecs", "ls-tree", "-z", ref, "--", path.as_posix())
            historical_modes[path] = raw.split(b" ", 1)[0] if raw else None
        return historical_modes[path]

    def paths(lines, declared, exclusions=()):
        result = set()
        known_sources = None
        for raw in re.findall(r"(?<![\\`])`([^`\n]+)`(?!`)", "\n".join(lines)):
            candidate = raw.strip().rstrip("/")
            try:
                path = repository_path(candidate)
            except KitError:
                continue
            relative = path.as_posix()
            if excluded(relative, p) or not in_scope(relative, (".",), exclusions):
                continue
            if legacy and ref and has_historical_symlink(path):
                continue
            # Legacy proposals may cite known bare paths. Path-shaped references
            # and explicit declarations have stable identity even before creation.
            path_shaped = re.fullmatch(r"[\w./-]+", candidate) and (path.suffix or "/" in candidate)
            if declared or path_shaped or raw.endswith("/") or not is_behavior(relative):
                result.add(relative)
                if not declared:
                    stable.add(relative)
            else:
                contextual.add(relative)
                if ref and not has_historical_symlink(path):
                    source = "tree" if historical_mode(path) is not None else None
                    if not source:
                        if known_sources is None:
                            known_sources = committed_source_ledger(root, ref)
                        if relative in known_sources:
                            source = "ledger"
                    if source:
                        result.add(relative)
                        inferred[relative] = source
        return result

    def has_historical_symlink(path):
        return any(historical_mode(part) == b"120000" for part in (path, *path.parents)
                   if part != PurePosixPath("."))

    omitted = paths(parts["excluded"], declared=True)
    included = paths(parts["declared" if has_declaration else "context"], declared=has_declaration,
                     exclusions=() if has_declaration or legacy else omitted)
    if not legacy:
        contextual.difference_update(path for path in tuple(contextual) if in_scope(path, stable, omitted))
    return included, omitted, contextual, inferred


def proposal_scope_metadata(p, included, omitted):
    remaining = {path for path in included if in_scope(path, included, omitted)}
    # The stored prefix list and exclusions together express an empty range.
    scope = remaining or included or p.get("source_paths", ["."])
    return {"scope": sorted(set(scope)), "scope_source": "proposal" if included else "repository",
            **({"scope_exclusions": sorted(omitted)} if omitted else {})}


def effective_scope_roots(scope, exclusions):
    roots = {path for path in scope if in_scope(path, (".",), exclusions)}
    return {path for path in roots if not any(other != path and under(path, other) for other in roots)}


def file_change_scope(root, p, proposal, ref=None, *, details=False):
    included, omitted, contextual, inferred = proposal_scope_paths(root, p, proposal, ref)
    metadata = proposal_scope_metadata(p, included, omitted)
    if not included:
        roots = effective_scope_roots(metadata["scope"], omitted)
        if len(roots) == 1:
            contextual.difference_update(roots)
    if details:
        paths = sorted(inferred.keys() & set(metadata["scope"])) if included else []
        metadata.update(scope_contextual=sorted(contextual), scope_inferences=paths,
                        scope_inference_sources={path: inferred[path] for path in paths})
    return metadata


def file_change_metadata(root, p, directory, *, recovered_scope=None):
    """Read ordinary change documents; no toolkit-owned lifecycle or sidecar is needed."""
    archived = change_is_archived(root, p, directory)
    name = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", directory.name) if archived else directory.name
    proposal = (directory / "proposal.md").read_text(encoding="utf-8")
    deltas = list(directory.glob("specs/**/*.md"))
    kind = proposal_field(proposal, "Kind")
    records = [item for path in deltas for item in spec_records(path.read_text(encoding="utf-8"), path.parent.name)]
    removed = [item["id"] for item in records if item["section"] == "REMOVED"]
    scope, scope_unverified = recovered_scope, False
    runtime_receipt_unverified = False
    scope_revision = native_scope_revision(root) if scope is None else None
    if scope is None and archived:
        relative = (directory / "proposal.md").relative_to(root).as_posix()
        ref = recorded_paths(root, relative).get(relative)
        archived_proposal = git_file(root, ref, relative) if ref else (directory / "proposal.md").read_bytes()
        scope, _ = archived_native_scope(root, directory, archived_proposal, ref,
                                        native_scope_legacy_claim(root, directory, name, ref))
        runtime_receipt_unverified = legacy_runtime_receipt_unverified(root, directory, name, ref)
        if ref or (directory / NATIVE_SCOPE_ACCEPTANCE).is_file() or native_delivery_expected(root, directory):
            scope_revision = None
            scope_unverified = scope is None
    return {"schema_version": 1, "id": name, "kind": kind or ("feature" if deltas else "unclassified"),
            **(scope or file_change_scope(root, p, proposal, scope_revision, details=True)),
            "scope_unverified": scope_unverified,
            **({"runtime_receipt_unverified": True} if runtime_receipt_unverified else {}),
            "scope_revision": scope_revision, "requirements": sorted({item["id"] for item in records} | set(proposal_field(proposal, "Current-Requirements").split())),
            "removed_requirements": sorted(set(removed)), "state": "complete" if archived else "draft", "origin": "files"}


def change_at(root, p, change):
    if not ID.fullmatch(change or ""):
        raise KitError("Change ID must be lowercase words separated by hyphens")
    directory = safe(root, p["paths"]["changes"] + "/" + change)
    if not directory.exists():
        matches = []
        for path in change_directories(root, p, archived=True):
            if change_is_archived(root, p, path) and re.sub(r"^\d{4}-\d{2}-\d{2}-", "", path.name) == change:
                matches.append(path)
        if len(matches) != 1:
            raise KitError(f"Expected one active/archived change with ID {change}; found {len(matches)}")
        directory = matches[0]
    metadata = read_json(directory / "ark.json") if (directory / "ark.json").is_file() else file_change_metadata(root, p, directory)
    allowed_kinds = {"feature", "fix", "refactor", "maintenance", "docs"}
    if not (directory / "ark.json").is_file():
        allowed_kinds.add("unclassified")
    if metadata.get("id") != change or metadata.get("kind") not in allowed_kinds:
        raise KitError(f"Invalid change metadata: {change}")
    if not isinstance(metadata.get("scope"), list) or not metadata["scope"]:
        raise KitError(f"Change scope is missing: {change}")
    scope_exclusions = metadata.get("scope_exclusions", [])
    if not isinstance(scope_exclusions, list):
        raise KitError(f"Change scope exclusions must be a list: {change}")
    for relative in [*metadata["scope"], *scope_exclusions]:
        if relative != ".":
            safe(root, relative)
    if not isinstance(metadata.get("requirements", []), list) or any(not isinstance(x, str) or not x.strip() for x in metadata.get("requirements", [])):
        raise KitError(f"Malformed requirement ID in {change}")
    removed = metadata.get("removed_requirements", [])
    if not isinstance(removed, list) or not set(removed).issubset(metadata.get("requirements", [])):
        raise KitError("removed_requirements must be a subset of the affected requirements")
    return directory, metadata


def new_change(root, p, change, kind, scope, requirements, removed=None):
    if not ID.fullmatch(change):
        raise KitError("Use a lowercase hyphenated change ID")
    base = p["paths"]["changes"] + "/" + change
    if safe(root, base).exists():
        raise KitError(f"Change already exists: {change}")
    for path in safe(root, p["paths"]["changes"] + "/archive").glob("*/ark.json"):
        if read_json(path).get("id") == change:
            raise KitError(f"Change ID was already archived: {change}")
    for relative in scope:
        if relative != ".":
            safe(root, relative)
    if any(not REQ.fullmatch(x) for x in requirements):
        raise KitError("Requirements must use REQ-UPPERCASE-001 identifiers")
    if not set(removed or []).issubset(requirements):
        raise KitError("Removed requirements must also be listed as affected requirements")
    metadata = {"schema_version": 1, "id": change, "kind": kind, "scope": scope, "requirements": requirements, "removed_requirements": removed or [], "state": "draft", "created_at": now()}
    writes = {base + "/ark.json": dump(metadata)}
    for template, name in (("proposal.md", "proposal.md"), ("tasks.md", "tasks.md"), ("design.md", "design.md")):
        writes[base + "/" + name] = (ASSETS / "templates" / template).read_text(encoding="utf-8").replace("{{CHANGE}}", change)
    if kind in {"feature", "fix", "refactor"}:
        writes[base + "/specs/change/spec.md"] = (ASSETS / "templates" / "delta.md").read_text(encoding="utf-8").replace("{{REQUIREMENTS}}", ", ".join(requirements) or "REQ-EXAMPLE-001")
    transact(root, writes)
    return {"status": "PENDING", "change": change, "state": "draft", "path": base}


def git_diff_entries(root, *revisions, optional=False, env=None):
    if env is None:
        env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}
    raw = git(root, "diff", "--no-ext-diff", "--no-textconv", "--find-renames=50%", "--name-status", "-z",
              *revisions, "--", optional=optional, env=env)
    if raw is None:
        return None
    columns = iter(raw.decode("utf-8").split("\0")[:-1])
    entries = []
    for status in columns:
        path = next(columns)
        if status.startswith("C"):
            path = next(columns)
        paths = (path, next(columns)) if status.startswith("R") else (path,)
        entries.append((status[0], paths))
    return entries


def worktree_diff_entries(root, optional, env=None):
    entries = git_diff_entries(root, "HEAD", optional=optional, env=env)
    if entries is None:
        # Before the first commit there is no HEAD tree to compare.
        return ((git_diff_entries(root, "--cached", optional=True, env=env) or [])
                + (git_diff_entries(root, optional=True, env=env) or []))
    return entries


def diff_with_untracked(root, comparison, untracked, optional):
    """Let Git detect unstaged moves without changing the real index or object store."""
    index = root / os.fsdecode(git(root, "rev-parse", "--git-path", "index").rstrip(b"\n"))
    repository_objects = root / os.fsdecode(git(root, "rev-parse", "--git-path", "objects").rstrip(b"\n"))
    with tempfile.TemporaryDirectory(prefix="ark-diff-") as temporary:
        scratch = Path(temporary)
        objects = scratch / "objects"
        (objects / "info").mkdir(parents=True)
        (objects / "info/alternates").write_bytes(os.fsencode(repository_objects.resolve()) + b"\n")
        if index.is_file():
            shutil.copyfile(index, scratch / "index")
        pathspec = scratch / "untracked"
        # Embedded repositories appear as untracked directories, not file pairs.
        files = [path for path in untracked.split(b"\0") if path and not path.endswith(b"/")]
        pathspec.write_bytes(b"".join(path + b"\0" for path in files))
        env = {**os.environ, "GIT_INDEX_FILE": str(scratch / "index"),
               "GIT_OBJECT_DIRECTORY": str(objects), "GIT_OPTIONAL_LOCKS": "0"}
        if files:
            git(root, "--literal-pathspecs", "-c", "core.splitIndex=false", "-c", "core.fsmonitor=false",
                "add", "--intent-to-add", f"--pathspec-from-file={pathspec}", "--pathspec-file-nul", env=env)
        worktree = worktree_diff_entries(root, optional, env=env)
        combined = git_diff_entries(root, comparison, optional=optional, env=env) if comparison else []
        return worktree, combined or []


def changed_diff(root, base=None, *, comparison=None, required=False):
    """Return changed paths plus the source/destination pairs Git can substantiate."""
    optional = not (base or required)
    if base:
        comparison = git(root, "merge-base", base, "HEAD").decode().strip()
    committed = (git_diff_entries(root, comparison, "HEAD", optional=optional) or []) if comparison else []
    worktree = worktree_diff_entries(root, optional)
    untracked = git(root, "ls-files", "--others", "--exclude-standard", "-z", optional=not required) or b""
    # Adjacent comparisons preserve staged and committed changes. The combined
    # view can pair a move whose two endpoints straddle these boundaries.
    if untracked and any(status == "D" for status, _ in committed + worktree):
        worktree, combined = diff_with_untracked(root, comparison, untracked, optional)
    else:
        combined = (git_diff_entries(root, comparison, optional=optional) or []) if committed and worktree else []
    entries = committed + worktree
    paths = {path for _, names in entries for path in names}
    paths.update(path for path in untracked.decode("utf-8").split("\0") if path)
    renames = {names for status, names in entries + combined if status == "R" and all(path in paths for path in names)}
    return sorted(paths), sorted(renames)


def changed_files(root, base=None, *, comparison=None):
    return changed_diff(root, base, comparison=comparison)[0]


def context_key(root, session="default"):
    # Worktree root is included; branch changes cannot borrow another task pointer.
    branch = git(root, "symbolic-ref", "--short", "HEAD", optional=True)
    return digest((str(root.resolve()) + "\0" + (branch.decode().strip() if branch else "detached") + "\0" + session).encode())[:24]


def activate(root, change, session="default"):
    relative = f".ai/runtime/contexts/{context_key(root, session)}.json"
    branch = (git(root, "symbolic-ref", "--short", "HEAD", optional=True) or b"detached").decode().strip()
    atomic(safe(root, relative), dump({"change": change, "session": session, "branch": branch, "activated_at": now()}))
    return relative


def active(root, session="default", *, require_identity=False):
    path = safe(root, f".ai/runtime/contexts/{context_key(root, session)}.json")
    if not require_identity:
        return read_json(path, {}).get("change")
    try:
        pointer = document_policy_json(path.read_bytes())
    except FileNotFoundError:
        return None
    change = pointer.get("change") if isinstance(pointer, dict) else None
    branch = (git(root, "symbolic-ref", "--short", "HEAD", optional=True) or b"detached").decode().strip()
    if (not isinstance(change, str) or not ID.fullmatch(change)
            or pointer.get("session") != session or pointer.get("branch") != branch):
        raise KitError("The active Change pointer has missing or inconsistent identity. Activate the intended Change again.")
    return change


def specification_findings(root, p, paths=None):
    findings, seen, purposes = [], {}, {}
    paths = list(paths) if paths is not None else sorted(safe(root, p["paths"]["specs"]).glob("**/*.md"))
    for path in paths:
        relative = path.relative_to(root).as_posix()
        text = safe(root, relative).read_text(encoding="utf-8")
        records = spec_records(text, path.parent.name)
        def issue(status, code, message, line=1):
            findings.append({"status": status, "code": code, "path": relative, "line": line, "message": f"{relative}:{line}: {message}"})
        structured = markdown_structure(text)
        if path.name == "spec.md" or records:
            for line_number, line_text in enumerate(text.splitlines(), 1):
                if SPEC_CODE_LOCATION.search(line_text):
                    issue("FAIL", "spec-source-line-reference",
                          "Move the code line citation to Baseline or audit evidence. Keep the observable behavior and stable contract link here.",
                          line_number)
        if path.name == "spec.md" and path.is_relative_to(safe(root, p["paths"]["specs"])):
            purpose = re.search(r"(?ms)^## Purpose\s*\n(.*?)(?=^## |\Z)", structured)
            value = re.sub(r"\s+", " ", purpose.group(1)).strip() if purpose else ""
            if value:
                if value in purposes and purposes[value] != relative:
                    issue("PENDING", "spec-repeated-purpose", f"Capability Purpose repeats {purposes[value]}; explain this capability's actual responsibility, not shared scope boilerplate.")
                purposes[value] = relative
        if path.name == "spec.md" and not records:
            issue("PENDING", "spec-empty", "Declare observable requirements or valid native renames.")
        for item in records:
            identifier, body, line = item["id"], item["body"], item["line"]
            if item["section"] != "RENAMED":
                if identifier in seen:
                    issue("FAIL", "duplicate-requirement", f"{identifier} also declared in {seen[identifier]}", line)
                seen[identifier] = relative
            if item["section"] == "REMOVED":
                if not re.search(r"(?i)(reason|migration|原因|迁移)", body):
                    issue("PENDING", "removal-rationale", f"Explain removal and compatibility of {identifier}.", line)
                continue
            if item["section"] == "RENAMED":
                continue
            if not re.search(r"\b(SHALL|MUST|SHOULD)\b|必须|应当", markdown_prose(body)):
                issue("FAIL", "requirement-wording", f"{identifier} needs an observable normative statement.", line)
            scenarios = re.split(r"(?m)^#### Scenario:[^\n]*\n", body)[1:]
            if not scenarios or any(not re.search(r"\bWHEN\b|当", scenario, re.I) or not re.search(r"\bTHEN\b|则", scenario, re.I) for scenario in scenarios):
                issue("FAIL", "scenario-conditions", f"{identifier} needs named scenarios with WHEN and THEN.", line)
            verification = re.search(r"(?im)^Verification:\s*(.+)$", body)
            if verification and not re.match(r"(automated|manual|external)\b", verification.group(1), re.I):
                issue("FAIL", "verification-type", f"{identifier}: use automated, manual or external verification.", line)
            normative = body.split("#### Scenario:", 1)[0]
            normative = re.sub(r"(?m)^### Requirement:[^\n]*$", "", normative)
            normative = re.sub(r"(?m)^(?:Verification|Source|Baseline|Decision|Depends-On):[^\n]*$", "", normative).strip()
            pointer = re.fullmatch(r"(?is)(?:the )?(?:system|service)\s+(?:SHALL|MUST)\s+(?:follow|implement|use|preserve)\s+(?:the |all |existing )*(?:(?:behavior|rules|contract|requirements)\s+(?:described in|defined in|in|from)\s+.*(?:baseline|source document).*|(?:baseline|source document)[\w\s/`.:-]*(?:rules|contract|requirements|behavior))[.]?", normative)
            pointer = pointer or re.fullmatch(r"(?is)(?:系统|服务)\s*(?:SHALL|MUST|必须|应当|应)\s*(?:遵循|沿用|按照|按|参照|参考)\s*[^。\n]*(?:Baseline|基线|契约文档|源码说明)[^。\n]*(?:规则|约定|要求|处理|执行)[。.]?", normative)
            if pointer:
                issue("PENDING", "spec-delegated-body", f"{identifier}: state the observable rules and outcomes in the spec; Baseline is provenance, not a substitute for the promise.", line)
            if path.is_relative_to(safe(root, p["paths"]["specs"])):
                for dependencies in re.findall(r"(?im)^Depends-On:\s*(.+)$", body):
                    for dependency in REQ.findall(dependencies):
                        if dependency not in current_requirement_ids(root, p):
                            issue("PENDING", "spec-missing-owner", f"{identifier}: dependency {dependency} is not current; do not delegate a required payload/contract to an uncreated capability.", line)
            for match in re.finditer(r"(?im)^(?:Source|Baseline|Decision):\s*\x60?([^\s\x60]+)", body):
                reference = re.sub(r":L?\d+(?:[-:]L?\d+)*$", "", match.group(1).split("#", 1)[0])
                if "://" in reference:
                    continue
                try:
                    exists = safe(root, reference).is_file()
                except KitError:
                    exists = False
                if not exists:
                    issue("FAIL", "broken-evidence-link", f"Missing referenced evidence: {reference}", line)
        for section in re.split(r"(?m)^## ", structured):
            if section.startswith("RENAMED Requirements"):
                tags = re.findall(r"(?m)^\s*-?\s*(FROM|TO):", section)
                if not tags or len(tags) % 2 or any(tag != ("FROM" if i % 2 == 0 else "TO") for i, tag in enumerate(tags)):
                    issue("FAIL", "rename-pairs", "Native renames require alternating FROM and TO pairs.")
    return findings


def requirement_test_findings(root, p, records, current=False, change=None):
    """Check every effective promise, including ones absent from the selected delta."""
    findings = []
    tests = "\n".join(safe(root, name).read_text(encoding="utf-8", errors="replace")
                      for name in inventory_files(root, p) if Path(name).suffix.lower() in TEST_SOURCE_SUFFIXES
                      and any(under(name, prefix) for prefix in p["test_paths"]))
    for item in records:
        if item["section"] in {"REMOVED", "RENAMED"}:
            continue
        identifier = item["id"]
        declared = re.search(r"(?im)^Verification:\s*(automated|manual|external)\b", item["body"])
        mapping = p.get("requirements", {}).get(identifier, {})
        if not current and change:
            mapping = mapping.get("targets",{}).get(change,mapping)
        kind = mapping.get("type", declared.group(1).lower() if declared else "automated")
        if declared and kind != declared.group(1).lower():
            findings.append({"status": "FAIL", "code": "requirement-verification", "path": item.get("path"),
                             "line": item.get("line", 1), "message": f"{identifier}: check mapping must preserve declared Verification: {declared.group(1).lower()}."})
            continue
        checks = {check["name"] for check in p["checks"] if check.get("required", True)
                  and "delivery" in check.get("phases", ["ready", "delivery"])
                  and check.get("type", "command") == ("command" if kind == "automated" else kind)}
        mapped = bool(mapping.get("checks")) and set(mapping["checks"]).issubset(checks)
        referenced = bool(re.search(r"(?<![\w-])" + re.escape(identifier) + r"(?![\w-])", tests))
        if kind == "automated" and (mapped or referenced) or kind in {"manual", "external"} and mapped:
            continue
        code = "requirement-test" if kind == "automated" else "requirement-check"
        findings.append({"status": "PENDING", "code": "current-" + code if current else code,
                         "path": item.get("path"), "line": item.get("line", 1),
                         "message": f"{identifier} needs {'a test-source reference or explicit required delivery check mapping' if kind == 'automated' else 'an explicit required ' + kind + ' delivery check mapping'}; textual references do not certify assertion quality."})
    return findings


def current_test_findings(root, p):
    return requirement_test_findings(root, p, current_spec_records(root, p), current=True)


def adr_status(text):
    match = re.search(r"(?m)^[ \t]*(?:[-*][ \t]+)?(?:\*\*Status:\*\*|(?:\*\*)?Status(?:\*\*)?:)[ \t]*(.+?)[ \t]*$", markdown_structure(text))
    return (match.group(1).strip().strip("`"), match.start(), match.end()) if match else None


def adr_body(text):
    status = adr_status(text)
    return text[:status[1]] + "Status:" + text[status[2]:] if status else text


def engineering_relations(root, p):
    findings = []
    current = current_requirement_ids(root, p)
    for directory in change_directories(root, p, archived=True):
        if not change_is_archived(root, p, directory):
            continue
        for path in directory.glob("specs/**/*.md"):
            for item in spec_records(path.read_text(encoding="utf-8"), path.parent.name):
                if item["section"] == "REMOVED" and item["id"] in current:
                    findings.append({"status": "FAIL", "code": "retired-id-reuse", "path": path.relative_to(root).as_posix(),
                                     "message": f"Retired requirement remains/reappears current: {item['id']}"})
    numbers, adrs = {}, []
    for path in sorted(safe(root, p["paths"]["adr"]).glob("[0-9]*.md")):
        number = int(re.match(r"\d+", path.name).group())
        if number in numbers:
            findings.append({"status": "FAIL", "code": "adr-number", "message": f"Duplicate ADR number: {path.name}, {numbers[number]}"})
        numbers[number] = path.name
        adrs.append((number, path, path.read_text(encoding="utf-8")))
    for number, path, text in adrs:
        status = adr_status(text)
        if not status or not re.match(r"(Proposed|Accepted|Rejected|Deprecated|Superseded)\b", status[0]):
            findings.append({"status": "FAIL", "code": "adr-status", "message": f"Declare an ADR lifecycle status: {path.relative_to(root)}"})
        elif status[0].startswith("Superseded"):
            target = re.search(r"(?:ADR[- ]|by\s+)(\d+)", status[0], re.I)
            if not target or int(target.group(1)) not in numbers or int(target.group(1)) == number:
                findings.append({"status": "FAIL", "code": "adr-supersession", "message": f"Missing/distinct superseding ADR required: {path.relative_to(root)}"})
    index = read_json(safe(root, p["paths"]["baseline"] + "/knowledge.json"), {"documents": {}})
    for document, item in index["documents"].items():
        if item.get("state") == "promoted" and not set(item.get("promoted_to", [])).issubset(current):
            findings.append({"status": "FAIL", "code": "knowledge-promotion", "message": f"Promotion refers to missing current requirements: {document}"})
    return findings


# Ready evidence and independently corroborated original Git revisions.


def read_change_baseline_anchor(root, directory):
    anchor = read_json(directory / "baseline-anchor.json", {})
    snapshot = safe(root, anchor["snapshot"]) if anchor.get("snapshot") else None
    record = read_json(snapshot, {}) if snapshot and snapshot.is_file() else {}
    return anchor, snapshot, record


def accepted_anchor_sources(metadata, record):
    original = record.get("source_files")
    if isinstance(original, dict):
        # Older anchors can include paths now recognized as excluded.
        return {path: sha for path, sha in original.items()
                if change_includes_path(metadata, path) and not initializer_only_input(path, sha)}
    return None


def applicable_baseline_anchor(metadata, signature, anchor, raw, record):
    exclusions = metadata.get("scope_exclusions", [])
    passed = {item["name"] for item in record.get("checks", []) if item["status"] == "PASS"}
    return (anchor.get("scope") == metadata["scope"] and anchor.get("signature") == signature["sha256"]
            and anchor.get("scope_exclusions", exclusions) == exclusions
            and record.get("scope_exclusions", exclusions) == exclusions
            and raw and raw.is_file() and digest(raw.read_bytes()) == anchor.get("snapshot_sha256")
            and record.get("status") == "PASS" and record.get("source_ref") == anchor.get("source_ref")
            and record.get("change", metadata["id"]) == metadata["id"]
            and record.get("run_id", anchor.get("run_id")) == anchor.get("run_id")
            and record.get("fingerprint") == anchor.get("ready_fingerprint")
            and passed.issuperset(signature["before_checks"]))


def ready_result_path(snapshot):
    return snapshot.with_suffix(".ready.json")


def baseline_anchor_witness(root, metadata, evidence):
    """Validate the same durable ready outcome before and after Git publication."""
    anchor, snapshot, record = evidence
    sha = anchor.get("snapshot_sha256")
    if snapshot is None or not snapshot.is_file() or digest(snapshot.read_bytes()) != sha:
        return False
    relative = ready_result_path(snapshot).relative_to(root).as_posix()
    try:
        report = read_json(safe(root, relative), {})
    except KitError:
        return False
    return (isinstance(report, dict) and record.get("ready_evidence_schema") == 1
            and report.get("phase") == "ready" and report.get("status") == "PASS"
            and report.get("change") == metadata["id"]
            and report.get("run_id") == anchor.get("run_id")
            and report.get("fingerprint") == record.get("fingerprint")
            and report.get("baseline_snapshot_sha256") == sha
            and "baseline_origin_ref" in report and report["baseline_origin_ref"] == anchor.get("source_ref"))


def change_baseline_origin(root, p, directory, metadata, comparison=None, latest=None, evidence=None):
    """Resolve a ready anchor against the accepted sources and Git ancestry."""
    anchor, snapshot, record = evidence or read_change_baseline_anchor(root, directory)
    ref = anchor.get("source_ref")
    if not (isinstance(ref, str) and re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", ref)
            and record.get("status") == "PASS" and record.get("source_ref") == ref
            and snapshot and snapshot.is_file() and digest(snapshot.read_bytes()) == anchor.get("snapshot_sha256")
            and git(root, "merge-base", "--is-ancestor", ref, "HEAD", optional=True) is not None
            and baseline_anchor_witness(root, metadata, (anchor, snapshot, record))):
        return None, False

    at_source = committed_accepted_sources(root, p, metadata, ref)
    accepted = (at_source if change_is_archived(root, p, directory) else
                latest if latest is not None else latest_accepted_sources(root, p, metadata))
    conflict = (original_conflicts(root, p, metadata, ref, at_source)
                or original_conflicts(root, p, metadata, ref, accepted))
    on_lineage = not comparison or git(root, "merge-base", "--is-ancestor", comparison, ref, optional=True) is not None
    source_files = record.get("source_files")
    if not conflict and on_lineage and (record.get("comparison_ref") == ref or implicit_original_supported(
            root, p, metadata, ref, accepted, comparison, source_files if isinstance(source_files, dict) else None)):
        return ref, False
    return None, conflict
"""Baseline verification and its optional diagnostic observations."""


def baseline_attribution_registration(root, policy, selected):
    """Read observed activation and plan bytes without claiming discovery completeness."""
    changes = []
    if not isinstance(policy.get("behavior_plans", {}), dict):
        return {"status": "UNKNOWN", "changes": changes}
    try:
        directories = change_directories(root, policy)
    except (KitError, OSError):
        return {"status": "UNKNOWN", "changes": changes}
    for directory in directories:
        change = directory.name
        entry = {"change": change, "activation": [], "plan": None, "status": "UNKNOWN", "cases": []}
        changes.append(entry)
        try:
            for name in ("ark.json", "proposal.md"):
                relative = (directory / name).relative_to(root).as_posix()
                path = safe(root, relative)
                if path.is_file():
                    entry["activation"].append({"path": relative, "sha256": digest(path.read_bytes())})
            path = behavior_plan_file(root, policy, change, directory)
            if not entry["activation"] or not path.is_file():
                continue
            raw = path.read_bytes()
            entry["plan"] = {"path": path.relative_to(root).as_posix(), "sha256": digest(raw)}
            plan = validate_behavior_plan(root, policy, json.loads(raw.decode("utf-8")))
            registered = []
            for consumer, cases in sorted(consumer_cases(plan).items()):
                for case in cases.values():
                    if case is None:
                        raise KitError("Unknown registered behavior case")
                    if case["effect"] != "preserve":
                        continue
                    inputs = sorted({safe(root, name).relative_to(root).as_posix() for name in consumer_declared_inputs(case)})
                    for check, ids in sorted(case.get("observations", {}).items()):
                        if check in selected and check in case["checks"]:
                            registered.append({"consumer": consumer, "id": case["id"], "source": case["source"],
                                               "check": check, "case_ids": sorted(set(ids)), "declared_inputs": inputs})
            entry.update(status="OBSERVED", cases=registered)
        except (KitError, OSError, ValueError, TypeError, KeyError):
            continue  # An optional diagnostic must not change verification results.
    return {"status": "OBSERVED", "changes": changes}


def baseline_attribution_log(root, run_dir, check):
    path = (run_dir / (check["name"] + ".log")).relative_to(root).as_posix()
    expected = check.get("log_sha256")
    if not expected or check.get("log") != path:
        return None
    try:
        file = safe(root, path)
        if not file.is_file():
            return None
        with file.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() == expected:
                return {"path": path, "sha256": expected}
    except (KitError, OSError):
        pass
    return None


def baseline_attribution_cases(root, report, check, invocation):
    execution = check.get("case_execution", {})
    path = invocation["report_path"].relative_to(root).as_posix()
    kind, sha = invocation["reporter"]["format"], execution.get("sha256")
    if (not sha or execution.get("report") != path or execution.get("format") != kind
            or execution.get("run_id") != report["run_id"]):
        return None
    try:
        cases = execution_cases(safe(root, path), kind, report["run_id"], bound=True, expected_sha=sha)
        if cases == execution["cases"]:
            return {"path": path, "sha256": sha, "cases": cases}
    except (KitError, OSError, ValueError, TypeError, KeyError, ET.ParseError):
        pass
    return None


def publish_baseline_attribution(root, run_dir, policy, before, report, planned, registration):
    """Publish diagnostics before the result that names the sidecar."""
    path = (run_dir / "attribution.json").relative_to(root).as_posix()
    binding = report["inputs"]
    try:
        if digest(safe(root, binding["path"]).read_bytes()) != binding["sha256"]:
            return None
        dispatch = []
        for check in report["checks"]:
            if "executed_argv" not in check:
                continue
            observations, invocation = planned[check["name"]]
            dispatch.append({"check": check["name"], "argv": invocation["executed_argv"], "cwd": check["cwd"],
                             "reporter": invocation["reporter"], "requested_cases": (observations or {}).get("cases", []),
                             "command_status": check["command_status"], "exit_code": check["exit_code"],
                             "log": baseline_attribution_log(root, run_dir, check),
                             "case_report": baseline_attribution_cases(root, report, check, invocation)})
        selected = report["selected_checks"]
        current = baseline_attribution_registration(root, policy, selected)
        data = {
            "schema_version": 1, "run_id": report["run_id"], "inputs_sha256": binding["sha256"],
            "source_ref": report["source_ref"], "selected_checks": selected, "input_binding": binding["binding"],
            "policy": {"path": POLICY, "sha256": before["files"][POLICY]},
            "counterexamples": "counterexamples" in before,
            "registration": {**registration, "publication": "MATCHED_SNAPSHOTS" if current == registration else "DIFFERS"},
            "dispatch": dispatch, "filesystem_reads": "UNKNOWN",
            "meaning": "Diagnostic snapshots and same-run observations only. Null evidence is unverified. "
                       "Registrations and argv do not enumerate filesystem reads or establish independence.",
        }
        raw = dump(data).encode()
        atomic(safe(root, path), raw, no_clobber=True)
        return {"schema_version": 1, "path": path, "sha256": digest(raw)}
    except (KitError, OSError, UnicodeEncodeError):
        return None


def baseline_verification_inputs(root, p, counterexamples=False, *, bind_revision=False):
    """Freeze the existing ignore-aware source/test/build inventory and actual policy bytes."""
    files = {name: item["sha256"] for name, item in inventory_files(root, p).items()
             if not under(name, ".ai/runtime")}
    command_inputs = set().union(*capability_index_check_inputs(root, p).values())
    for name in sorted(command_inputs - files.keys()):
        if not under(name, ".ai/runtime"):
            files[name] = file_identity(root, name)
    observed_policy = None
    for name in (POLICY, MANIFEST):
        path = safe(root, name)
        content = path.read_bytes() if path.is_file() else None
        files[name] = digest(content) if content is not None else None
        if name == POLICY and content is not None:
            try: observed_policy = json.loads(content)
            except (ValueError, UnicodeError): pass
    extra = {}
    if bind_revision:
        extra["source_ref"] = native_scope_revision(root)
        host = capability_index_host(p)
        extra["capability_index_host"] = (None if host in command_inputs or is_behavior(host, p)
                                          else capability_index_host_input(root, p))
    if counterexamples:
        plan = counterexample_plan(root, p)
        extra["counterexamples"] = plan
        paths = {".ai/behavior-review.json", plan["document"]}
        paths.update(row["test"] for row in plan["rows"] if row["test_file_exists"])
        for name in paths:
            path = safe(root, name)
            files[name] = digest(path.read_bytes()) if path.is_file() else None
    return {"schema_version": 1, **extra, "files": dict(sorted(files.items())), "policy": observed_policy,
            "scope": "Repository inventory under existing ignore/exclude policy, plus literal repository check inputs, policy and installation manifest. External dependencies and other ignored inputs are not asserted captured."}


def baseline_verify(root, p, selected=None, counterexamples=False):
    """Run configured checks without inventing a Change or advancing any semantic gate."""
    declared = policy_at(root)
    if declared != p: raise KitError("Policy changed before verification; reload the configured checks")
    if os.environ.get("ARK_VERIFY_ACTIVE"):
        raise KitError("Recursive verification detected; a check cannot run its own baseline verifier")
    names = {check["name"] for check in p["checks"]}
    if selected is not None and (not isinstance(selected, list) or not selected
            or any(not isinstance(name, str) for name in selected) or len(set(selected)) != len(selected)
            or set(selected) - names):
        raise KitError("Select distinct configured --check names; command candidates and unknown checks cannot execute")
    # Validate selection before mutation, then bind it to the policy observed under the lock.
    selection = None if selected is None else tuple(selected)
    with lock(root, "verification"):
        if policy_at(root) != p: raise KitError("Policy changed before verification; reload the configured checks")
        run_started = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        before = baseline_verification_inputs(root, p, counterexamples, bind_revision=True)
        source_ref = before["source_ref"]
        if before["policy"] != p: raise KitError("Policy changed while freezing verification inputs; reload the configured checks")
        frozen_policy = before["policy"]
        names = {check["name"] for check in frozen_policy["checks"]}
        selected_names = frozenset(names if selection is None else selection)
        frozen_inputs = dump(before).encode()
        signature = digest(frozen_inputs)
        registration = baseline_attribution_registration(root, frozen_policy, selected_names)
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8]
        run_dir = safe(root, ".ai/runtime/runs/" + run_id)
        run_dir.mkdir(parents=True)
        planned = {}
        for check in frozen_policy["checks"]:
            name = check["name"]
            if name not in selected_names or check.get("type", "command") != "command" or performance_collector(check):
                continue
            obligations = [row["case"] for row in before.get("counterexamples", {}).get("rows", [])
                           if row["mapped"] and row["check"] == name]
            observations = {"cases": obligations} if obligations else None
            planned[name] = (observations, check_invocation(root, check, run_dir, observations, frozen_policy["test_paths"]))
        atomic(run_dir / "inputs.json", frozen_inputs)
        checks, findings, changed, after_signature = [], [], [], signature
        for check in frozen_policy["checks"]:
            if performance_collector(check):
                continue
            stub = {"name": check["name"], "type": check.get("type", "command"), "required": check.get("required", True)}
            reason = ("Not selected; this run leaves the configured check unexecuted." if check["name"] not in selected_names else
                      "Inputs changed during execution; rerun against stable source and policy." if changed else
                      "Manual/external check requires actual outside evidence; this command does not supply it." if stub["type"] != "command" else None)
            if reason:
                checks.append({**stub, "status": "NOT_RUN", "command_status": "NOT_RUN", "reason": reason})
                continue
            observations, invocation = planned[check["name"]]
            result = run_check(root, check, run_dir, observations, frozen_policy["test_paths"], invocation=invocation)
            result.setdefault("exit_code", None)
            result.setdefault("case_execution", {"status": "PENDING", "executed": None, "empty_selection_observed": True,
                               "meaning": "Native output contains an explicit zero-test selection. A command may contain other suites; aggregate execution count and case IDs remain unknown without a native case report."} if result.get("empty_test_selection") else
                              {"status": "NOT_ASSESSED", "executed": None,
                               "meaning": "No configured native case_report; command exit is not known test-case execution."})
            try:
                after = baseline_verification_inputs(root, p, counterexamples, bind_revision=True)
                after_signature = digest(dump(after).encode())
                changed = sorted(name for name in set(before["files"]) | set(after["files"])
                                 if before["files"].get(name) != after["files"].get(name))
                if after["source_ref"] != source_ref:
                    changed.append("@git-head")
                if counterexamples and after["counterexamples"] != before["counterexamples"] and not changed:
                    changed = [before["counterexamples"]["document"]]
            except (KitError, OSError, ValueError, TypeError, KeyError, IndexError) as exc:
                changed, after_signature = ["@input-inventory-unavailable"], None
                findings.append({"status": "FAIL", "code": "baseline-verification-inputs-unreadable", "message": str(exc)})
            result["input_binding"] = "INVALIDATED" if changed else "UNCHANGED_DURING_CHECK"
            checks.append(result)
        if not p["checks"]:
            findings.append({"status": "PENDING", "code": "baseline-verification-unconfigured",
                             "message": "No confirmed policy.checks; command candidates were not executed."})
        if changed:
            findings.append({"status": "FAIL", "code": "baseline-verification-inputs-changed", "paths": changed,
                             "message": "Source/test/build/config/policy inputs changed while checks ran; preserve these observations and rerun. They cannot establish current execution evidence."})
        if native_scope_revision(root) != source_ref:
            findings.append({"status": "FAIL", "code": "baseline-verification-revision-changed",
                             "message": "Git HEAD changed during baseline execution; rerun against a fixed candidate revision."})
            changed = sorted(set(changed) | {"@git-head"})
        report = {"schema_version": 1, "report_kind": "baseline-check-execution", "phase": "baseline", "change": None,
                  "run_id": run_id, "created_at": now(), "kit_version": VERSION,
                  "source_ref": source_ref, "run_started": run_started,
                  "run_finished": datetime.now(timezone.utc).isoformat(timespec="microseconds"),
                  "selected_checks": sorted(selected_names), "configured_checks": sorted(names), "checks": checks, "findings": findings,
                  "status": overall(findings + [{"status": item["status"]} for item in checks], []),
                  "inputs": {"path": (run_dir / "inputs.json").relative_to(root).as_posix(), "sha256": signature,
                             "after_sha256": after_signature, "changed_paths": changed,
                             "binding": "INVALIDATED" if changed else "UNCHANGED_DURING_RUN"},
                  "result": (run_dir / "result.json").relative_to(root).as_posix(),
                  "onboarding_complete": False, "coverage_updated": False, "semantic_correctness": "NOT_ASSESSED",
                  "meaning": "Configured command execution only. NOT_RUN and failures remain visible, including partial selections. Native case reports establish only their observed cases; command PASS, runtime metadata and input hashes do not certify semantic correctness, coverage or acceptance. Later reuse requires checking the frozen inputs again."}
        if counterexamples:
            evidence = counterexample_results(before["counterexamples"], checks, bool(changed))
            report["counterexamples"] = evidence
            report["status"] = overall([report, evidence], [])
        attribution = publish_baseline_attribution(root, run_dir, frozen_policy, before, report, planned, registration)
        if attribution is not None:
            report["attribution"] = attribution
        atomic(run_dir / "result.json", dump(report))
        return report
CAPABILITY_INDEX_START = b"<!-- ark:capability-index:start"
CAPABILITY_INDEX_END = b"<!-- ark:capability-index:end -->"
CHECK_DIGEST = re.compile(r"[0-9a-f]{64}")


def capability_index_host(p):
    return p["paths"].get("capability_index", p["paths"].get("context", "docs/project-context.md"))


def capability_index_block(raw):
    """Return the owned byte range, including the separator added on adoption."""
    if CAPABILITY_INDEX_START not in raw and CAPABILITY_INDEX_END not in raw:
        return None
    if raw.count(CAPABILITY_INDEX_START) != 1 or raw.count(CAPABILITY_INDEX_END) != 1:
        raise KitError("Malformed or duplicate capability-index markers")
    start, stop = raw.index(CAPABILITY_INDEX_START), raw.index(CAPABILITY_INDEX_END)
    header = re.match(rb"<!-- ark:capability-index:start sha256=([0-9a-f]{64}) gap=([012]) -->(\r?\n)", raw[start:])
    if not header or stop < start + header.end() or raw[stop - 1:stop] != b"\n":
        raise KitError("Malformed capability-index markers")
    checksum, gap, newline = header.groups()
    if digest(raw[start + header.end():stop].replace(b"\r\n", b"\n")).encode() != checksum:
        raise KitError("The capability-index block was edited; restore the generated block before refreshing")
    removed_prefix = newline * int(gap)
    end = stop + len(CAPABILITY_INDEX_END)
    if (start < len(removed_prefix) or raw[start - len(removed_prefix):start] != removed_prefix
            or raw[end:end + len(newline)] != newline):
        raise KitError("Malformed capability-index block boundary")
    return start - len(removed_prefix), end + len(newline), int(gap), newline


def capability_index_check_inputs(root, p):
    """Resolve the repository files selected by native command arguments and entry points."""
    return {check["name"]: consumer_command_inputs(root, check, resolve_aliases=True)[0]
            for check in p["checks"] if check.get("type", "command") == "command"}


def capability_index_host_input(root, p):
    """Capture the host's human bytes separately from the existing full fingerprint."""
    name = capability_index_host(p)
    try:
        path = safe(root, name)
        if not path.is_file():
            return None
        raw = path.read_bytes()
        block = capability_index_block(raw)
        human = raw[:block[0]] + raw[block[1]:] if block else raw
        return {"path": name, "sha256": digest(human)}
    except (KitError, OSError):
        return None


def capability_index_reviewed_map(root, p, record):
    if not record:
        return {}
    name = record["document"]
    path = safe(root, name)
    raw = path.read_bytes() if path.is_file() else None
    try:
        if raw is not None and digest(raw) == record["sha256"]:
            data = json.loads(raw)
            if isinstance(data, dict) and isinstance(data.get("capabilities"), list):
                return data
        snapshot = evidence_root(p) + "/capabilities/" + digest(dump(record).encode())
        saved = safe(root, snapshot + "/map.json")
        if saved.is_file() and digest(saved.read_bytes()) == record.get("map_sha256"):
            return read_json(saved)
    except (ValueError, UnicodeError):
        pass
    return {}


def capability_index_requirements(root, p):
    specs = {}
    for spec in current_spec_records(root, p):
        ref = {field: spec[field] for field in ("id", "label", "path", "line")}
        for key in {spec["id"], spec["label"]}:
            specs.setdefault(key, []).append(ref)
    return specs


def capability_index_units(record, inventory, capabilities, specs):
    """Associate declared capability or requirement IDs and follow explicit dependencies."""
    units = {unit["id"]: unit for unit in inventory.get("units", [])
             if record.get("unit_sha256", {}).get(unit["id"]) == digest(dump(unit).encode())}
    linked = {}
    for cap in capabilities:
        identities = set(cap.get("requirements", []))
        identities.update(specs[key][0]["id"] for key in list(identities) if len(specs.get(key, [])) == 1)
        direct = {name for name, unit in units.items()
                  if unit.get("capability") == cap["id"] or unit.get("requirement") in identities}
        dependencies = set(direct)
        pending = list(direct)
        while pending:
            for name in units[pending.pop()].get("depends_on", []):
                if name in units and name not in dependencies:
                    dependencies.add(name)
                    pending.append(name)
        linked[cap["id"]] = (direct, dependencies)
    return units, linked


def capability_index_obligations(p, capabilities, specs, units, linked, probes):
    identities = {key: refs[0]["id"] for key, refs in specs.items() if len(refs) == 1}
    check_users, declared = {}, {}
    for identity, mapping in p.get("requirements", {}).items():
        canonical = identities.get(identity, identity)
        for check in mapping.get("checks", []):
            check_users.setdefault(check, set()).add(canonical)
        declared.setdefault(canonical, set()).update(mapping.get("checks", []))
    mapped = [row for row in probes if row["mapped"]]
    for row in mapped:
        if requirement := identities.get(row["requirement"]):
            check_users.setdefault(row["check"], set()).add(requirement)

    output = {}
    for cap in capabilities:
        names = {identities[key] for key in cap.get("requirements", []) if key in identities}
        direct, _ = linked[cap["id"]]
        rows = [row for row in mapped if row["unit"] in direct]
        exact = {(row["check"], row["case"]) for row in rows}
        mapped_requirements = {identities.get(row["requirement"]) for row in rows}
        for check in p["checks"]:
            name = check["name"]
            users = check_users.get(name, set())
            cases = check.get("case_report", {}).get("required_cases", [])
            # The configured case list can be attributed to a single requirement.
            # A shared check needs explicit case-to-requirement mappings.
            if cases and len(users) == 1 and users <= names:
                exact.update((name, case) for case in cases)
                mapped_requirements.update(users)
        checks = set().union(*(declared.get(name, set()) for name in names))
        for name in direct:
            checks.update(check for test in units[name].get("tests", []) for check in test.get("checks", []))
        output[cap["id"]] = {"cases": exact, "checks_without_cases": checks - {check for check, _ in exact},
                             "requirements": names, "missing_requirements": names - mapped_requirements,
                             "probe_required": any(row["check"] == check["name"] and not check.get("case_report")
                                                   for row in rows for check in p["checks"])}
    return output


def capability_index_archive_scope(record, obligations):
    cases = {case["id"]: case for case in record["plan"]["cases"]}
    mapped_cases = set().union(*(item["cases"] for item in obligations.values()))
    affected, links = set(), []
    if not record["assertions"]:
        raise KitError("The accepted consumer assertion scope is unavailable.")
    for assertion in record["assertions"]:
        pairs = {(check, case) for check, cases in assertion["assertion"]["observations"].items() for case in cases}
        source = cases.get(assertion["id"], {}).get("source")
        named = {name for name, obligation in obligations.items() if source in obligation["requirements"]}
        matched = named | {name for name, obligation in obligations.items() if pairs & obligation["cases"]}
        affected.update(matched if named or pairs and pairs <= mapped_cases else obligations)
        links.append((assertion, sorted(pairs), matched))
    return sorted(affected), links


def capability_index_archive_publication(root, record, directory, revision, trusted_lineage):
    """Locate an accepted declaration from Git independently of its working copies."""
    if not directory or not revision or not trusted_lineage:
        return None
    name = record["change"]
    receipt = git_file(root, revision, f"{CONSUMER_RECEIPTS}/{name}.json")
    if not receipt or read_consumer_receipt(receipt) != record:
        return None
    relative = directory.relative_to(root).as_posix()
    plan_name = record["archived_plan"]
    if plan_name not in {"behavior-plan.json", "consumer-plan.json"}:
        return None
    plan = f"{relative}/{plan_name}"
    files = {plan: record["plan_sha256"], f"{relative}/proposal.md": record["proposal_sha256"]}
    if plan_name == "consumer-plan.json" and record.get("native_plan_sha256"):
        files[f"{relative}/behavior-plan.json"] = record["native_plan_sha256"]
    if any(not (raw := git_file(root, revision, path)) or digest(raw) != expected for path, expected in files.items()):
        return None
    delivery = record["delivery"]
    if "scope_acceptance_sha256" in delivery:
        proposal = git_file(root, revision, f"{relative}/proposal.md")
        scope, binding = native_scope_acceptance(root, directory, proposal, revision, delivery, committed=True)
        if (not binding or binding != delivery["scope_acceptance_sha256"]
                or runtime_scope_identity(scope) != runtime_scope_identity(record["scope"])):
            return None
    return plan


def capability_index_archive_evidence(root, record, revision, plan):
    relative = PurePosixPath(plan).parent.as_posix()
    proposal = git_file(root, revision, f"{relative}/proposal.md").decode("utf-8")
    adr = proposal_field(proposal, "ADR").strip("`")
    if adr and not accepted_adr_body(root, revision, adr):
        adr = ""
    delivery = record["delivery"]
    native = git_file(root, revision, f"{relative}/{NATIVE_DELIVERY}")
    artifact = json.loads(native) if native else native_verification_report(root, root / relative, revision)
    if (not isinstance(artifact, dict) or any(artifact.get(key) != delivery[key] for key in ("run_id", "fingerprint"))
            or not valid_capability_revision(artifact.get("source_ref"))):
        raise KitError("Restore the accepted delivery binding.")
    proofs = {(proof["check"], case) for proof in delivery["observations"] for case in proof["cases"]
              if CHECK_DIGEST.fullmatch(proof["sha256"]) and proof["format"] in {"ark-json", "junit"}}
    return relative, adr, artifact["source_ref"], proofs


def capability_index_archive_hints(root, directory, revision):
    """Notice a declaration even when its accepted receipt cannot be recovered."""
    for name in ("consumer-plan.json", CONSUMER_ORIGINAL, "behavior-plan.json", "verification.json"):
        relative = (directory / name).relative_to(root).as_posix()
        try:
            if revision and (raw := git_file(root, revision, relative)) is not None:
                data = json.loads(raw)
            elif safe(root, relative).is_file():
                data = read_json(safe(root, relative))
            else:
                continue
            if name in {"consumer-plan.json", CONSUMER_ORIGINAL}:
                return True
            if name == "behavior-plan.json" and (not isinstance(data, dict) or data.get("consumers")):
                return True
            if name == "verification.json" and isinstance(data, dict) and data.get("consumer_acceptance"):
                return True
        except (KitError, OSError, ValueError):
            if name != "verification.json":
                return True
    return False


def capability_index_archives(root, p, obligations):
    """Keep accepted obligations, current integrity and historical observations separate."""
    histories = {name: [] for name in obligations}
    consumers = {name: [] for name in obligations}
    problems = []
    try:
        accepted = stored_consumer_acceptances(root, problems=problems)
    except (KitError, OSError, ValueError):
        problems.append("Restore the verifiable consumer acceptance inventory.")
        accepted = {}
    findings = [{"code": "consumer-history", "message": message, "capabilities": sorted(obligations)}
                for message in problems]
    archive_root = safe(root, p["paths"]["changes"] + "/archive")
    published = recorded_paths(root, p["paths"]["changes"] + "/archive/*/proposal.md")
    directories = {root / PurePosixPath(path).parent: ref for path, ref in published.items()}
    if archive_root.is_dir():
        for path in archive_root.iterdir():
            if path.is_dir() and not path.is_symlink():
                directories.setdefault(path, None)
    by_change = {}
    for directory, revision in directories.items():
        change = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", directory.name)
        by_change.setdefault(change, []).append((directory, revision))
        if change not in accepted and capability_index_archive_hints(root, directory, revision):
            findings.append({"code": "consumer-continuity-origin",
                             "message": f"Restore the accepted consumer receipt for {change}.",
                             "capabilities": sorted(obligations)})

    records, paths, metadata = {}, {}, {}
    trusted_lineage = governance_source(root) == "git"
    for name, (record, revision, intact) in accepted.items():
        try:
            plan, finding = consumer_archive_findings(root, p, record, intact)
        except (KitError, ValueError, TypeError, KeyError, OSError):
            plan, finding = None, {"code": "consumer-history", "message": f"Restore the consumer archive for {name}."}
        try:
            affected, links = capability_index_archive_scope(record, obligations)
            if finding:
                candidates = [path for path, ref in by_change.get(name, []) if ref == revision]
                directory = candidates[0] if len(candidates) == 1 else None
                plan = capability_index_archive_publication(root, record, directory, revision, trusted_lineage)
            if not revision or not plan:
                # A working copy alone cannot prove the scope of a missing acceptance.
                affected = sorted(obligations)
            else:
                records[name], paths[name], metadata[name] = accepted[name], plan, links
        except (KitError, OSError, ValueError, TypeError, KeyError):
            affected = sorted(obligations)
            if not finding:
                finding = {"code": "consumer-history", "message": f"Restore the accepted assertion bindings for {name}."}
        if finding or not revision or not plan:
            detail = finding or {"code": "consumer-continuity-origin", "message": f"Restore the published acceptance for {name}."}
            findings.append({"code": detail["code"], "message": detail["message"], "capabilities": affected})

    catalog = accepted_consumer_catalog(records, set(records))
    active = {name: {} for name in obligations}
    for change, (record, revision, _) in records.items():
        try:
            archive, adr, source_ref, proofs = capability_index_archive_evidence(root, record, revision, paths[change])
        except (KitError, OSError, ValueError, TypeError, KeyError):
            archive, adr, source_ref, proofs = None, "", None, set()
            affected, _ = capability_index_archive_scope(record, obligations)
            findings.append({"code": "consumer-report", "message": f"Restore attributable execution for {change}.",
                             "capabilities": affected})
        per_capability = {}
        for assertion, pairs, matched in metadata[change]:
            key = consumer_row_key(assertion)
            for name in sorted(matched):
                if key in catalog:
                    item = active[name].setdefault(key, {
                        "id": assertion["consumer"], "case": assertion["id"], "identity": assertion["identity"],
                        "checks": pairs, "inputs": assertion["assertion"]["files"], "archives": [], "decisions": []})
                    item["archives"].append(paths[change])
                    if adr and adr not in item["decisions"]:
                        item["decisions"].append(adr)
                per_capability.setdefault(name, set()).update(pair for pair in pairs if pair in proofs)
        for name, observed in per_capability.items():
            if observed:
                delivery = record["delivery"]
                histories[name].append({"status": "PASS", "run_id": delivery["run_id"], "source_ref": source_ref,
                                        "fingerprint": delivery["fingerprint"], "report": f"{CONSUMER_RECEIPTS}/{change}.json",
                                        "archive": archive, "cases": sorted(observed), "sequence": record.get("sequence", 0),
                                        "archive_revision": revision})
    consumers = {name: list(items.values()) for name, items in active.items()}
    return consumers, histories, findings, accepted


def valid_capability_revision(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", value)


def capability_index_run_json(root, path):
    try:
        data = read_json(safe(root, path), {})
        return data if isinstance(data, dict) else {}
    except (KitError, OSError, ValueError):
        return {}


def capability_index_run_interval(run, report):
    """Fall back to the run identity's second when exact execution timing is unavailable."""
    try:
        second = datetime.strptime(run.split("-", 1)[0], "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None
    try:
        started = datetime.fromisoformat(report["run_started"])
        finished = datetime.fromisoformat(report["run_finished"])
        if started.tzinfo is not None and finished.tzinfo is not None:
            first, last = started.timestamp(), finished.timestamp()
            if first <= last and first < second + 1 and last >= second:
                return first, last
    except (ValueError, TypeError, KeyError, OSError, OverflowError):
        pass
    return second, second + 1


def capability_index_baseline_scope(report, run, result, artifacts):
    """Use a consistent selection record, corroborated by any surviving check artifacts."""
    if (report.get("schema_version") != 1 or report.get("report_kind") != "baseline-check-execution"
            or report.get("phase") != "baseline" or report.get("run_id") != run or report.get("result") != result):
        return None
    selected, configured, checks = (report.get(key) for key in ("selected_checks", "configured_checks", "checks"))
    if (not isinstance(selected, list) or not isinstance(configured, list) or not isinstance(checks, list)
            or any(not isinstance(name, str) or not ID.fullmatch(name) for name in selected + configured)
            or any(not isinstance(check, dict) or check.get("name") not in configured for check in checks)):
        return None
    selected_names = set(selected)
    if len(selected_names) != len(selected) or not selected_names <= set(configured) or not artifacts <= selected_names:
        return None
    if any(check["name"] not in selected_names and check.get("command_status") != "NOT_RUN" for check in checks):
        return None
    return selected_names


def capability_index_baseline_bound(report, inputs, path):
    binding = report.get("inputs")
    revision = report.get("source_ref")
    if (not isinstance(binding, dict) or inputs.get("schema_version") != 1
            or not isinstance(inputs.get("files"), dict) or not isinstance(inputs.get("policy"), dict)
            or (revision is not None and not valid_capability_revision(revision))
            or ("source_ref" in inputs and inputs["source_ref"] != revision)
            or report.get("business_checks_executed") is False
            or binding.get("path") != path or binding.get("binding") != "UNCHANGED_DURING_RUN"):
        return False
    signature = digest(dump(inputs).encode())
    return binding.get("sha256") == signature == binding.get("after_sha256")


def capability_index_delivery_scope(report, run, change, artifacts):
    checks = report.get("checks")
    if (report.get("schema_version") != 1 or report.get("phase") != "delivery"
            or report.get("run_id") != run or report.get("change") != change
            or not isinstance(checks, list)
            or any(not isinstance(check, dict) or not isinstance(check.get("name"), str)
                   or not ID.fullmatch(check["name"]) for check in checks)):
        return None
    if len({check["name"] for check in checks}) != len(checks):
        return None
    selected = {check["name"] for check in checks if not str(check.get("reason", "")).startswith("Not selected;")}
    return selected if artifacts <= selected else None


def capability_index_delivery_attempt(root, p, run, report, mirrors, artifacts):
    """Join the two copies by run and active Change before trusting any execution."""
    copies = [*([report] if report else []), *(item for _, item in mirrors)]
    owners = {owner for owner, _ in mirrors}
    if report and isinstance(report.get("change"), str):
        owners.add(report["change"])
    change = next(iter(owners)) if len(owners) == 1 else None
    scopes = [capability_index_delivery_scope(copy, run, change, artifacts) for copy in copies] if change else []
    selected = set().union(*scopes) if scopes and all(scope is not None for scope in scopes) else None
    windows = [window for copy in copies if (window := capability_index_run_interval(run, copy))]
    if not windows:
        return None
    interval = min(window[0] for window in windows), max(window[1] for window in windows)
    result = f".ai/runtime/runs/{run}/result.json"
    attempt = {"run_id": run, "result": result, "phase": "delivery", "change": change,
               "selected_checks": selected, "interval": interval, "bound": False}
    revision = report.get("source_ref")
    findings = report.get("findings")
    if (selected is None or len(mirrors) != 1 or mirrors[0] != (change, report)
            or not isinstance(report.get("fingerprint"), str) or not CHECK_DIGEST.fullmatch(report["fingerprint"])
            or revision is not None and not valid_capability_revision(revision)
            or not isinstance(findings, list)
            or any(not isinstance(finding, dict)
                   or finding.get("code") in {"inputs-changed", "consumer-continuity-history"} for finding in findings)):
        return attempt
    try:
        current = fingerprint(root, p, change) == report["fingerprint"]
    except (KitError, OSError, ValueError, TypeError, KeyError):
        return attempt
    attempt.update(checks=report["checks"], fingerprint=report["fingerprint"], source_ref=revision,
                   full_inputs_current=current, same_protocol=current, changed_inputs=set(), bound=True)
    attempt["observed_cases"], attempt["failed_checks"] = capability_index_observations(root, attempt)
    attempt["delivery_status"] = None if report.get("status") == "PASS" else "PENDING"
    return attempt


def capability_index_archived_deliveries(root, p, directories, accepted):
    """Locate historical run boundaries from published or independently mirrored evidence."""
    archived = {}
    for directory in directories:
        if not change_is_archived(root, p, directory):
            continue
        change = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", directory.name)
        if change in archived:
            archived[change] = ({}, None)
            continue
        mirror = native_verification_report(root, directory)
        _, revision, _ = accepted.get(change, (None, None, False))
        published = native_verification_report(root, directory, revision) if revision else mirror
        sealed = published.get("native_delivery_attempt")
        if not isinstance(sealed, dict) or sealed.get("change") != change:
            sealed = published if published.get("phase") == "delivery" and published.get("change") == change else {}
        run = sealed.get("run_id")
        # The exact published delivery can establish its timing. A saved acceptance
        # identity with a replaced report only identifies the run's second.
        timing = published if published.get("run_id") == run else {}
        interval = capability_index_run_interval(run, timing) if isinstance(run, str) and RUN_ID.fullmatch(run) else None
        archived[change] = (mirror, interval)
    return archived


def capability_index_is_archived_delivery(report, run, archived):
    owner = report.get("change")
    if not isinstance(owner, str) or owner not in archived:
        return False
    mirror, sealed = archived[owner]
    if report == mirror and capability_index_delivery_scope(report, run, owner, set()) is not None:
        return True
    observed = capability_index_run_interval(run, report)
    # A valid archive name alone cannot turn a newer, unattributed run into history.
    return bool(sealed and observed and observed[1] <= sealed[0])


def capability_index_local_runs(root, p, host_input, accepted):
    """Retain attempted runs even when the artifacts needed to verify them have gone missing."""
    directory = safe(root, ".ai/runtime/runs")
    runs, bound = [], []
    directories = change_directories(root, p, archived=True)
    active = {path.name: path for path in directories if not change_is_archived(root, p, path)}
    archived = None
    mirrors = {}
    for change, path in active.items():
        relative = path.relative_to(root).as_posix() + "/verification.json"
        report = capability_index_run_json(root, relative)
        run = report.get("run_id")
        if report.get("phase") == "delivery" and isinstance(run, str) and RUN_ID.fullmatch(run):
            mirrors.setdefault(run, []).append((change, report))
    for folder in sorted(directory.iterdir()) if directory.is_dir() else []:
        run = folder.name
        if not RUN_ID.fullmatch(run) or folder.is_symlink() or not folder.is_dir():
            continue
        names = {path.name for path in folder.iterdir()}
        artifacts = {check for name in names for check, _, suffix in [name.partition(".")]
                     if suffix in {"log", "cases.json", "cases.xml"} and ID.fullmatch(check)}
        if not artifacts and not names.intersection({"inputs.json", "result.json"}):
            continue
        prefix = folder.relative_to(root).as_posix()
        result, input_path = prefix + "/result.json", prefix + "/inputs.json"
        report = capability_index_run_json(root, result)
        phase, owner = report.get("phase"), report.get("change")
        phase = phase if isinstance(phase, str) else None
        if run in mirrors or phase == "delivery" and isinstance(owner, str) and owner in active:
            if attempt := capability_index_delivery_attempt(root, p, run, report, mirrors.pop(run, []), artifacts):
                runs.append(attempt)
            continue
        if "inputs.json" not in names and report.get("schema_version") == 1 and report.get("run_id") == run:
            if (phase == "ready" and isinstance(owner, str) and ID.fullmatch(owner)
                    or phase in {"structure", "specification"} and not artifacts):
                continue
            if phase == "delivery":
                if archived is None:
                    archived = capability_index_archived_deliveries(root, p, directories, accepted)
                if capability_index_is_archived_delivery(report, run, archived):
                    continue
        selected = capability_index_baseline_scope(report, run, result, artifacts)
        interval = capability_index_run_interval(run, report if selected is not None else {})
        if interval is None:
            continue
        if selected is None or not capability_index_baseline_bound(
                report, inputs := capability_index_run_json(root, input_path), input_path):
            runs.append({"run_id": run, "result": result, "phase": "baseline" if selected is not None else None,
                         "selected_checks": selected, "interval": interval, "bound": False})
            continue
        report.update(selected_checks=selected, interval=interval, bound=True, fingerprint=report["inputs"]["sha256"])
        bound.append((report, inputs, names))
        runs.append(report)

    live = {enabled: baseline_verification_inputs(root, p, enabled)
            for enabled in {"counterexamples" in inputs for _, inputs, _ in bound}}
    for report, inputs, artifacts in bound:
        current = live["counterexamples" in inputs]
        files = CapabilityReceiptFiles(inputs["files"])
        changed, unresolved = files.changed(root, CapabilityReceiptFiles(current["files"]))
        report["same_protocol"] = (inputs["policy"] == current["policy"]
                                   and inputs.get("counterexamples") == current.get("counterexamples"))
        report["full_inputs_current"] = report["same_protocol"] and not (changed or unresolved)
        if host_input is not None and inputs.get("capability_index_host") == host_input:
            changed.discard(host_input["path"])
        report["changed_inputs"] = changed
        report["unresolved_inputs"] = unresolved
        checks = capability_frozen_checks(inputs["policy"])
        formats, plain_proven = {}, {}
        same_probe_mode = ("counterexamples" in inputs) == ("counterexamples" in report)
        for name, check in checks.items():
            if check.get("type", "command") != "command":
                continue
            if reporter := check.get("case_report"):
                formats[name] = reporter["format"]
                plain_proven[name] = True
                continue
            probe = capability_probe_decision(inputs, name)
            if probe is True and python_probe_supported(check["argv"]):
                formats[name] = "ark-json"
            if probe is False and same_probe_mode and capability_probe_decision(report, name) is False:
                # Omitted settings or an unexplained case file leave the
                # invocation ambiguous. It can veto a root, not assign inputs.
                case_files = {name + ".cases.json", name + ".cases.xml"}
                plain_proven[name] = "counterexamples" in inputs and not (case_files & artifacts)
        logged = {} if changed else None
        report["observed_cases"], report["failed_checks"] = capability_index_observations(
            root, report, formats=formats, logged=logged)
        names = capability_recorded_invocations(report, checks, logged, plain_proven) if changed else set()
        report["direct_inputs"] = {name: capability_recorded_command(files, checks[name]) for name in names}
        report["assertions"] = capability_recorded_assertions(
            root, report, files, inputs["policy"], checks, report["direct_inputs"]) if names else []
        report["uses_counterexamples"] = "counterexamples" in inputs
    for run, copies in mirrors.items():
        if attempt := capability_index_delivery_attempt(root, p, run, {}, copies, set()):
            runs.append(attempt)
    return runs


def capability_index_observations(root, report, *, formats=None, logged=None):
    """Verify the native report and command log against the exact run and check."""
    observed, failures = {}, set()
    names = Counter(check["name"] for check in report["checks"]
                    if isinstance(check, dict) and isinstance(check.get("name"), str))
    for check in report["checks"]:
        if not isinstance(check, dict) or not isinstance(check.get("name"), str):
            continue
        name, execution = check["name"], check.get("case_execution", {})
        run = report["run_id"]
        if (name not in report["selected_checks"] or formats is not None
                and (names[name] != 1 or check.get("input_binding") != "UNCHANGED_DURING_CHECK")):
            continue
        try:
            directory = f".ai/runtime/runs/{run}"
            log = f"{directory}/{name}.log"
            if (not ID.fullmatch(name) or check.get("command_status") not in {"PASS", "FAIL"}
                    or type(check.get("exit_code")) is not int
                    or (check["exit_code"] == 0) != (check["command_status"] == "PASS")
                    or check.get("log") != log or not CHECK_DIGEST.fullmatch(check.get("log_sha256", ""))):
                continue
            log_path = safe(root, log)
            if not log_path.is_file():
                continue
            raw_log = log_path.read_bytes()
            if digest(raw_log) != check["log_sha256"]:
                continue
            # Use the writer's final-MiB rule on the same bytes we just verified,
            # even when the caller only needs history or current case status.
            empty_selection = empty_native_test_output(raw_log[-1024 * 1024:].decode("utf-8", errors="replace"))
            positive = not empty_selection and "empty_test_selection" not in check
            if logged is not None and (positive or not (formats or {}).get(name)):
                logged[name] = empty_selection
            if check["command_status"] == "FAIL":
                failures.add(name)
            if not isinstance(execution, dict):
                continue
            kind = execution.get("format")
            expected = f"{directory}/{name}.cases." + ("xml" if kind == "junit" else "json")
            if (formats is not None and (not kind or kind != formats.get(name))
                    or execution.get("report") != expected or execution.get("run_id") != run
                    or not CHECK_DIGEST.fullmatch(execution.get("sha256", ""))):
                continue
            cases = execution_cases(safe(root, expected), kind, run, bound=True, expected_sha=execution["sha256"])
            if cases == execution["cases"]:
                observed.update({(name, case["id"]): case["status"] for case in cases
                                 if positive or case["status"] == "FAIL"})
        except (KitError, OSError, ValueError, TypeError, KeyError, ET.ParseError):
            continue
    return observed, failures


def capability_index_execution(obligation, histories, runs, inputs):
    required = obligation["cases"]
    check_names = {check for check, _ in required} | obligation["checks_without_cases"]
    sealed = histories[-1] if histories else None
    historical = sealed if sealed and sealed["sequence"] and sum(
        row["sequence"] == sealed["sequence"] for row in histories) == 1 else None
    if not check_names:
        return {"status": "PENDING", "reason": "No attributable check and case mapping."}, historical

    candidates, observations = [], []
    for report in runs:
        selected = report["selected_checks"]
        if selected is not None and not check_names.intersection(selected):
            continue
        entry = {"run_id": report["run_id"], "report": report["result"], "phase": report["phase"]}
        if report.get("change"):
            entry["change"] = report["change"]
        first, last = report["interval"]
        if not report["bound"]:
            entry.update(status="PENDING", input_binding="UNVERIFIED",
                         reason="This execution attempt lacks a verified input binding. Restore the evidence or rerun.")
            if selected is None:
                entry["scope"] = "UNKNOWN"
            candidates.append((first, last, entry))
            continue

        skipped = {check.get("name") for check in report["checks"]
                   if isinstance(check, dict) and check.get("command_status") == "NOT_RUN"}
        cases = [{"check": check, "id": case,
                  "status": ("NOT_RUN" if check not in selected or check in skipped
                             else report["observed_cases"].get((check, case), "PENDING"))}
                 for check, case in sorted(required)]
        states = {case["status"] for case in cases}
        failed_checks = sorted(report["failed_checks"] & check_names)
        missing = obligation["missing_requirements"] or obligation["checks_without_cases"]
        if "FAIL" in states or failed_checks:
            state = "FAIL"
        elif states == {"PASS"} and not missing and not report.get("delivery_status"):
            state = "PASS"
        elif states == {"NOT_RUN"} and not missing:
            state = "NOT_RUN"
        else:
            state = "PENDING"
        entry.update(status=state, source_ref=report.get("source_ref"), fingerprint=report["fingerprint"],
                     cases=cases, failed_checks=failed_checks)
        if states & {"PASS", "FAIL"} or failed_checks:
            observations.append((first, last, entry.copy()))
        changed, unresolved = capability_attribution(report, obligation, inputs)
        current = report["same_protocol"] and not changed
        gaps = [f"{case['check']}/{case['id']} was not executed." if case["status"] == "NOT_RUN"
                else f"Verify {case['check']}/{case['id']}." for case in cases if case["status"] in {"NOT_RUN", "PENDING"}]
        if unresolved:
            probe = report.get("uses_counterexamples") or obligation["probe_required"]
            rerun = "ark baseline verify" + (" --counterexamples" if probe else "")
            rerun += "".join(f" --check {name}" for name in sorted(check_names))
            gaps.extend(f"Run {entry['run_id']}: unresolved input {path}. Reverify with `{rerun}`."
                        for path in sorted(unresolved))
        status = "STALE" if not current else "PENDING" if state == "PASS" and unresolved else state
        candidates.append((first, last, {**entry, "status": status, "gaps": gaps,
                                        "full_inputs_current": report["full_inputs_current"], "changed_inputs": sorted(changed)}))
    if not candidates:
        state = "PENDING" if obligation["missing_requirements"] or not required else "STALE" if historical else "NOT_RUN"
        return {"status": state, "reason": "Run the mapped checks for the current candidate."}, historical
    observations.sort(key=lambda item: item[0])
    if observations and all(item[1] < observations[-1][0] for item in observations[:-1]):
        historical = observations[-1][2]
    candidates.sort(key=lambda item: item[0])
    latest = candidates[-1]
    overlapping = [item[2]["run_id"] for item in candidates[:-1] if item[1] >= latest[0]]
    if overlapping:
        return {"status": "PENDING", "reason": "The latest execution attempts do not have a verified ordering.",
                "attempts": sorted([latest[2]["run_id"], *overlapping])}, historical
    return latest[2], historical


def capability_index_link(label, path, host, line=None):
    escaped = capability_index_text(label)
    relative = posixpath.relpath(path, posixpath.dirname(host) or ".")
    url = quote(relative, safe="/-._~")
    fragment = "#L" + str(line) if line else ""
    return f"[{escaped}]({url}{fragment})"


def capability_index_text(value):
    text = html.escape(" ".join(str(value).split()), quote=False)
    return re.sub(r"([\\\x60*_[\]|~])", r"\\\1", text)


def capability_index_open_questions(root, p, capabilities, map_current):
    """Read the original ledger and attribute complete file scopes for display."""
    rows = {cap["id"]: [] for cap in capabilities}
    try:
        listing = decision_listing(root, p)
    except (KitError, OSError):
        listing = {"path": decision_paths(p)["source"], "provider": "unavailable"}
    path = listing["path"]
    if "provider" in listing:
        return rows, {"path": path, "provider": listing["provider"], "status": "unknown",
                      "open_count": None, "unattributed": []}

    owners = {}
    if map_current:
        for cap in capabilities:
            for source in cap["sources"]:
                owners.setdefault(repository_path(source).as_posix(), set()).add(cap["id"])
    unattributed, count = [], 0
    for index, item in sorted(enumerate(listing["questions"]), key=lambda entry: entry[1]["id"]):
        if item["status"] != "open":
            continue
        count += 1
        question = {"id": item["id"], "status": item["status"], "path": path, "pointer": f"/questions/{index}",
                    "scope": item["scope"]}
        try:
            scope = {repository_path(name).as_posix() for name in item["scope"]}
            complete = all(name in owners and safe(root, name).is_file() for name in scope)
        except (KitError, OSError, ValueError):
            complete = False
        if not complete:
            unattributed.append({**question, "attribution": "pending"})
            continue
        for identity in set().union(*(owners[name] for name in scope)):
            rows[identity].append({**question, "matched_scope": sorted(name for name in scope if identity in owners[name])})
    return rows, {"path": path, "provider": "kit-v1", "status": "known", "open_count": count,
                  "unattributed": unattributed}


def capability_index_markdown(host, rows, questions):
    out = ["## Capability index", "",
           "| Capability | Current Spec | Downstream | Evidence and decisions | Sealed execution | Open items |",
           "| --- | --- | --- | --- | --- | --- |"]
    for row in rows:
        link = lambda name, path, line=None: capability_index_link(name, path, host, line)
        spec = ", ".join(link(item["id"], item["path"], item["line"]) for item in row["specs"])
        downstream = ", ".join(link(f"{item['id']} / {item['case']}", item["archives"][-1]) for item in row["consumers"])
        facts = ", ".join(link(path, path) for path in row["evidence"])
        history = ", ".join(link(f"{item['status']} {item['run_id']} at {item['source_ref'][:12]}", item["report"])
                            + " (" + ", ".join(capability_index_text(f"{check}/{case}") for check, case in item["cases"]) + ")"
                            for item in row["history"])
        changes = [f"Review {path}" for path in row["freshness"]["changed"]]
        questions_for_row = [link(f"{item['id']} ({item['status']})", item["path"]) for item in row["open_questions"]]
        gaps = "; ".join([*map(capability_index_text, changes + row["gaps"]), *questions_for_row])
        capability = capability_index_text(f"{row['id']} — {row['purpose']} ({row['disposition']})")
        out.append("| " + " | ".join(cell or "—" for cell in (capability, spec, downstream, facts, history, gaps)) + " |")
    source = capability_index_link(questions["path"], questions["path"], host)
    if questions["status"] == "unknown":
        out.extend(["", f"Decision question mapping is unknown. Source: {source}."])
    elif questions["unattributed"]:
        pending = ", ".join(capability_index_link(f"{item['id']} ({item['status']})", item["path"], host)
                            for item in questions["unattributed"])
        out.extend(["", f"Open questions awaiting capability attribution: {pending}."])
    elif questions["open_count"] == 0:
        out.extend(["", f"No registered open questions in {source}."])
    return ("\n".join(out) + "\n").encode()


def capability_index_require_document_host(host, bound_checks):
    if bound_checks:
        raise KitError(f"Capability-index host {host} is a registered document input for {', '.join(bound_checks)}. "
                       "Choose an independent existing Markdown entrance with paths.capability_index.")


def capability_index_merge_base(root, ref, head):
    if not ref or not head:
        return None
    target = git(root, "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}", optional=True)
    if not target:
        return None
    bases = git(root, "merge-base", "--all", target.decode().strip(), head, optional=True)
    revisions = bases.decode().splitlines() if bases else []
    return revisions[0] if len(revisions) == 1 else None


def capability_index_recorded_base(root, directory, change, head):
    report = current_verification_comparison(root, directory, change, head)
    base = report.get("base")
    if not isinstance(base, str) or not base:
        return None
    comparison = capability_index_merge_base(root, base, head)
    if "comparison_ref" in report:
        return comparison if report["comparison_ref"] == comparison else None
    # Legacy receipts can prove an immutable commit, but did not pin moving refs.
    return comparison if valid_capability_revision(base) else None


def capability_index_comparison(root, p, head, base):
    hint = "Supply the intended comparison with ark baseline capability-index --base REV."
    explicit = capability_index_merge_base(root, base, head)
    if base is not None and explicit is None:
        raise KitError(f"Cannot resolve a unique Git merge base for {base!r}. {hint}")
    if not head:
        return explicit
    try:
        change = active(root, require_identity=True)
        if change is None:
            return explicit
        if not isinstance(change, str):
            raise KitError("The active Change ID is invalid")
        directory, _ = change_at(root, p, change)
    except (OSError, ValueError, AttributeError, KitError) as exc:
        raise KitError(f"Cannot identify the active Change comparison. {hint} {exc}") from exc
    if change_is_archived(root, p, directory):
        return explicit
    recorded = capability_index_recorded_base(root, directory, change, head)
    if explicit and recorded and explicit != recorded:
        raise KitError(f"The supplied comparison disagrees with the current verification receipt for {change}. "
                       "Verify the Change with the intended --base before refreshing.")
    if not (explicit or recorded):
        raise KitError(f"Missing or stale comparison evidence for active Change {change}. {hint}")
    return explicit or recorded


def capability_index_document_checks(root, p, host, base):
    return document_checks_bound_to_path(
        root, p, host, comparison_for_head=lambda head: capability_index_comparison(root, p, head, base))


def capability_index_destination(root, p, host, registered):
    path = safe(root, host)
    paths = p["paths"]
    if (path.relative_to(root).as_posix() != host or PurePosixPath(host).suffix.lower() != ".md" or not path.is_file()
            or any(under(host, prefix) for prefix in [".git", ".ai", "hack/ai", paths["specs"], paths["changes"],
                                                      paths["adr"], paths["baseline"], paths["templates"], evidence_root(p)])
            or host in registered or host in {paths.get(key) for key in ("questions", "decision_view", "decision_details", "standard")}
            or is_behavior(host, p) or any(under(host, prefix) for prefix in p["test_paths"])):
        raise KitError(f"Capability-index host must be an existing Markdown entrance outside registered evidence and runtime inputs: {host}")
    if git(root, "--literal-pathspecs", "check-ignore", "-q", "--", host, optional=True) is not None:
        raise KitError(f"Capability-index host is ignored by Git: {host}")
    return path


def capability_index_committed_host(root, host):
    top = document_worktree_top(root)
    return git_file(top, "HEAD", (root.relative_to(top) / repository_path(host)).as_posix()) if top else None


def capability_index_has_marker(raw):
    return raw is not None and (CAPABILITY_INDEX_START in raw or CAPABILITY_INDEX_END in raw)


def capability_index_existing_block(raw, committed):
    raw.decode("utf-8")
    block = capability_index_block(raw)
    if not block and committed and capability_index_block(committed):
        raise KitError("The committed capability-index block was removed; restore it before refreshing")
    return block


def capability_index_can_adopt(root, p, host, raw):
    if "capability_index" in p["paths"]:
        return True
    install = read_json(safe(root, MANIFEST), {}).get("context_scaffold")
    profile = read_json(safe(root, ".ai/project.json"), {})
    if not install and profile:
        install = {"path": host, "sha256": digest(project_context(profile).encode())}
    return install == {"path": host, "sha256": digest(raw.replace(b"\r\n", b"\n"))}


def capability_index_other_hosts(root, host, *, names=None):
    if names is None:
        listed = git(root, "ls-files", "-co", "--exclude-standard", "-z", optional=True)
        names = listed.decode().split("\0") if listed is not None else inventory_files(root, {"paths": {}, "exclude": []})
    for name in sorted(set(names)):
        if name == host or PurePosixPath(name).suffix.lower() != ".md":
            continue
        try:
            candidate = safe(root, name)
        except KitError:
            continue
        if not candidate.is_file():
            continue
        prior = candidate.read_bytes()
        if CAPABILITY_INDEX_START in prior or CAPABILITY_INDEX_END in prior:
            # The kit's own instructions and tests may quote markers inline.
            if re.search(rb"(?m)^<!-- ark:capability-index:(?:start|end)\b", prior):
                yield name


def capability_index_replacement(host, rows, questions, raw, block):
    if block:
        begin, end, gap, newline = block
    else:
        newline = b"\r\n" if b"\r\n" in raw else b"\n"
        gap = 0 if not raw else 1 if raw.endswith(newline) else 2
        begin = end = len(raw)
    body = capability_index_markdown(host, rows, questions)
    marker = CAPABILITY_INDEX_START + f" sha256={digest(body)} gap={gap} -->".encode()
    return raw[:begin] + newline * gap + newline.join((marker, body.replace(b"\n", newline) + CAPABILITY_INDEX_END, b"")) + raw[end:]


def capability_index_write(root, p, host, rows, registered, questions, *, bound_checks, base=None, evidence_missing=False):
    capability_index_require_document_host(host, bound_checks)
    path = capability_index_destination(root, p, host, registered)
    raw = path.read_bytes()
    block = capability_index_existing_block(raw, capability_index_committed_host(root, host))
    if not block and not capability_index_can_adopt(root, p, host, raw):
        return False, "Select this human-maintained host explicitly with paths.capability_index."
    if other := next(capability_index_other_hosts(root, host), None):
        raise KitError(f"Capability index already belongs to {other}; resolve the existing block before changing host")
    if evidence_missing:
        return False, "Restore the accepted consumer evidence before refreshing the index."
    if not rows:
        return False, "Register a reviewed capability map before writing the index."
    replacement = capability_index_replacement(host, rows, questions, raw, block)
    if replacement == raw:
        return False, None
    with lock(root, "verification"), lock(root):
        if policy_at(root) != p:
            raise KitError("Policy changed while rendering the capability index; rerun the refresh")
        capability_index_require_document_host(host, capability_index_document_checks(root, p, host, base))
        atomic(safe(root, host), replacement, expected=raw)
    return True, None


def capability_index_refresh(root, p, host, rows, registered, questions, *, base, bound_checks, registration_error,
                             evidence_missing):
    command = ["ark", "baseline", "capability-index", "--write"] + (["--base", base] if base is not None else [])
    reply = {"host": host, "adopted": False, "command": None}

    def status(state, reason, refresh_command=None):
        return {**reply, "status": state, "reason": reason, "command": refresh_command}

    try:
        committed = capability_index_committed_host(root, host)
        reply["adopted"] = capability_index_has_marker(committed)
        path = safe(root, host)
        raw = path.read_bytes() if path.is_file() else None
        reply["adopted"] |= capability_index_has_marker(raw)
        if other := next(capability_index_other_hosts(root, host), None):
            if not reply["adopted"]:
                reply.update(host=other, adopted=True, configured_host=host)
            return status("conflict", f"An existing capability-index block belongs to {other}; resolve the host before refreshing.")
        block = capability_index_existing_block(raw or b"", committed)
    except (KitError, OSError, UnicodeError) as exc:
        return status("conflict", str(exc))
    if registration_error:
        return status("comparison_unavailable", registration_error)
    try:
        capability_index_require_document_host(host, bound_checks)
        capability_index_destination(root, p, host, registered)
    except (KitError, OSError) as exc:
        return status("protected", str(exc))
    if not block:
        try:
            can_adopt = capability_index_can_adopt(root, p, host, raw)
        except (KitError, OSError, AttributeError, TypeError) as exc:
            return status("comparison_unavailable", f"Cannot verify the proposed index entrance: {exc}")
        if not can_adopt:
            return status("not_adopted", "Select this human-maintained host explicitly with paths.capability_index.")
        if not rows or evidence_missing:
            return status("not_adopted", "Register a reviewed capability map and restore any missing accepted evidence before adopting.")
        return status("not_adopted", "Use an explicit refresh to adopt the managed block.", command)
    if evidence_missing or not rows:
        return status("comparison_unavailable", "Restore the reviewed capability map and accepted evidence before refreshing the index.")
    if capability_index_replacement(host, rows, questions, raw, block) == raw:
        return status("current", "The adopted block matches the current persistent index rendering.", command)
    return status("refresh_needed", "The adopted block differs from the current persistent index rendering.", command)


def capability_index_registered(root, p, host, map_record, behavior_record, capabilities, knowledge, accepted, check_inputs,
                                *, bound_checks):
    registered = {map_record.get("document"), *map_record.get("sources", {}), behavior_record.get("document"),
                  *behavior_record.get("inputs", {}), *(name for cap in capabilities for name in cap["sources"]),
                  *(doc["document"] for doc in knowledge), *(doc.get("decision") for doc in knowledge),
                  *(source for doc in knowledge for source in doc["sources"]),
                  *(rule["source"] for rule in p.get("artifact_rules", {}).values())}
    if bound_checks:
        registered.add(host)
    for record, _, _ in accepted.values():
        if registered_consumer_paths([host], accepted_consumer_paths(record)):
            registered.add(host)
    registered.update(set().union(*check_inputs.values()))
    registered.update(performance_binding_files(root, p, None, None, None))
    for directory in change_directories(root, p):
        plan = behavior_plan(root, p, directory.name, directory=directory)
        registered.update(performance_binding_files(root, p, directory.name, directory, plan))
        if registered_consumer_paths([host], continuity_paths(root, plan)) or any(
                host in consumer_declared_inputs(case) for case in plan["cases"]):
            registered.add(host)
    for record_path in (".ai/project-entry.json", ".ai/openspec-review.json", ".ai/rule-review.json"):
        record = read_json(safe(root, record_path), {})
        for key in ("source_evidence", "source_inputs", "files"):
            registered.update(record.get(key, {}))
    return registered


def capability_index_adoption_present(root, host):
    try:
        path = safe(root, host)
        if path.is_file() and capability_index_has_marker(path.read_bytes()):
            return True
    except (KitError, OSError):
        pass
    return capability_index_has_marker(capability_index_committed_host(root, host))


def capability_index_changed_archive(root, p, changed, top):
    archive = PurePosixPath(p["paths"]["changes"]) / "archive"
    members = {PurePosixPath(name).relative_to(archive) for name in changed if under(name, archive.as_posix())}
    directories = {archive / item.parts[0] for item in members if len(item.parts) > 1}
    if not directories:
        return False
    if any(not path.is_symlink() and PurePosixPath(path.relative_to(root)) in directories
           for path in change_directories(root, p, archived=True)):
        return True
    # A deleted archive can still have an identified, recorded proposal or Kit Change.
    prefix = root.relative_to(top)
    recorded_dirs = {prefix / directory for directory in directories}
    return any(PurePosixPath(name).parent in recorded_dirs for marker in ("proposal.md", "ark.json")
               for name in recorded_paths(top, (prefix / archive / "*" / marker).as_posix()))


def capability_index_relevant_paths(root, p, host, changed, top):
    """Select durable index inputs without reconstructing local runs or archives."""
    paths = p["paths"]
    map_path, behavior_path = ".ai/capability-coverage-review.json", ".ai/behavior-review.json"
    knowledge_path = paths["baseline"] + "/knowledge.json"
    direct = {host, POLICY, MANIFEST, map_path, behavior_path, knowledge_path, decision_paths(p)["source"],
              ".ai/project-entry.json", ".ai/openspec-review.json", ".ai/rule-review.json"}
    prefixes = (CONSUMER_RECEIPTS, evidence_root(p) + "/capabilities")
    if direct.intersection(changed) or any(under(name, prefix) for name in changed for prefix in prefixes):
        return True
    if (next(capability_index_other_hosts(root, host, names=changed), None)
            or capability_index_changed_archive(root, p, changed, top)):
        return True
    if any(under(name, paths["specs"]) and name.endswith(".md") for name in changed):
        return True
    review = read_json(safe(root, map_path), {})
    data = read_json(safe(root, behavior_path), {})
    reviewed_sources = review.get("declared_sources", review.get("sources", ()))
    inputs = {review.get("document"), data.get("document"), *reviewed_sources,
              *(name for unit in data.get("unit_inputs", {}).values() for name in unit)}
    if changed.intersection(PurePosixPath(name).as_posix() for name in inputs if isinstance(name, str)):
        return True
    knowledge = read_json(safe(root, knowledge_path), {}).get("documents", {})
    inputs = {name for key, item in knowledge.items() for name in (key, item.get("decision"), *item.get("sources", ()))}
    if changed.intersection(PurePosixPath(name).as_posix() for name in inputs if isinstance(name, str)):
        return True
    for path in safe(root, CONSUMER_RECEIPTS).glob("*.json"):
        record = read_json(safe(root, path.relative_to(root).as_posix()), {}).get("record")
        if record and registered_consumer_paths(changed, accepted_consumer_paths(record)):
            return True
    return False


def capability_index_check_refresh(root, p, base, changed):
    """Read the adopted view only when the final local diff intersects its inputs."""
    if changed == []:
        return None
    host = capability_index_host(p)
    adopted, relevant = False, False
    try:
        top = document_worktree_top(root) or root
        if top != root:
            # Git diff names and untracked names agree when collected from the worktree root.
            prefix = root.relative_to(top).as_posix() + "/"
            changed = {name.removeprefix(prefix) for name in changed_diff(top, base, required=True)[0]
                       if name.startswith(prefix)}
        elif changed is None:
            changed = changed_diff(root, base, required=True)[0]
        changed = set(changed)
        if POLICY in changed:
            p = policy_at(root)
            host = capability_index_host(p)
        adopted = capability_index_adoption_present(root, host) or (
            POLICY in changed and next(capability_index_other_hosts(root, host), None) is not None)
        relevant = adopted and capability_index_relevant_paths(root, p, host, changed, top)
        if relevant:
            return capability_index(root, p, base=base, refresh_only=True)
    except (KitError, OSError, TypeError, ValueError, KeyError, AttributeError) as exc:
        if relevant:
            return {"host": host, "adopted": True, "status": "comparison_unavailable", "command": None,
                    "reason": f"Cannot compare the adopted capability index: {exc}"}
    return None


def capability_index(root, p, write=False, base=None, *, refresh_only=False):
    root = root.resolve()
    host = capability_index_host(p)
    specs = capability_index_requirements(root, p)
    map_record = read_json(safe(root, ".ai/capability-coverage-review.json"), {})
    data = capability_index_reviewed_map(root, p, map_record)
    map_current = bool(map_record and file_identity(root, map_record["document"]) == map_record["sha256"])
    coverage = coverage_status(root, p, reviewed=data, current={key for key, refs in specs.items() if len(refs) == 1})
    capabilities = sorted(data.get("capabilities", []), key=lambda item: item["id"])
    behavior_record, inventory = behavior_data(root, p)
    units, linked = capability_index_units(behavior_record, inventory, capabilities, specs)
    probes = counterexample_plan_for_units(root, p, behavior_record.get("document"), list(units.values()))["rows"]
    obligations = capability_index_obligations(p, capabilities, specs, units, linked, probes)
    consumers, histories, findings, accepted = capability_index_archives(root, p, obligations)
    archive_incomplete = bool(findings)
    unverified_obligations = {identity for finding in findings for identity in finding["capabilities"]}
    if map_record and not capabilities:
        findings.append({"code": "capability-map-unreadable", "message": "Restore the registered map or its reviewed snapshot."})
    knowledge = knowledge_status(root, p)["documents"]
    check_inputs = capability_index_check_inputs(root, p)
    bound_checks, registration_error = (), None
    try:
        bound_checks = capability_index_document_checks(root, p, host, base)
        registered = capability_index_registered(root, p, host, map_record, behavior_record,
                                                 capabilities, knowledge, accepted, check_inputs, bound_checks=bound_checks)
    except KitError as exc:
        if write:
            raise
        registered = {host}
        registration_error = str(exc)
        findings.append({"code": "capability-input-registration", "message": str(exc)})
    host_input = capability_index_host_input(root, p) if host not in registered and not is_behavior(host, p) else None
    runs = capability_index_local_runs(root, p, host_input, accepted) if capabilities and not refresh_only else []
    scoped_inputs = {}
    declared_sources = {**map_record.get("sources", {}), **map_record.get("declared_sources", {})}
    rows = []
    for cap in capabilities:
        direct, dependencies = linked[cap["id"]]
        refs = [specs[key][0] for key in cap.get("requirements", []) if len(specs.get(key, [])) == 1]
        requirement_ids = set(cap.get("requirements", [])) | {ref["id"] for ref in refs}
        anchors = {entry["path"] for name in direct for entry in units[name].get("evidence", [])}
        evidence = set(cap["sources"]) | anchors
        checked = {name: {declared_sources[name]} for name in cap["sources"] if name in declared_sources}
        for name in dependencies:
            for path, expected in behavior_record.get("unit_inputs", {}).get(name, {}).items():
                if path != POLICY:
                    checked.setdefault(path, set()).add(expected)
        for doc in knowledge:
            if requirement_ids.intersection(doc.get("promoted_to", [])) or doc["document"] in anchors:
                evidence.update([doc["document"], *([doc["decision"]] if doc.get("decision") else [])])
                if doc["freshness"] != "historical":
                    witnesses = {doc["document"]: doc["document_sha256"], **doc["sources"]}
                    if doc.get("decision"):
                        witnesses[doc["decision"]] = doc["decision_sha256"]
                    for path, expected in witnesses.items():
                        checked.setdefault(path, set()).add(expected)
        for consumer in consumers[cap["id"]]:
            evidence.update(consumer["decisions"])
            for path, expected in consumer["inputs"].items():
                checked.setdefault(path, set()).add(expected)
        changed = sorted(path for path, witnesses in checked.items() if witnesses != {file_identity(root, path)})
        unmapped_sources = set(cap["sources"]) - checked.keys()
        gaps = ([f"{key} needs a unique current Spec." for key in cap.get("requirements", []) if len(specs.get(key, [])) != 1]
                + (["No current Spec is linked."] if not cap.get("requirements") and cap["status"] != "excluded" else [])
                + (["No downstream assertion is linked."] if not consumers[cap["id"]] else [])
                + [f"No reviewed identity for {path}." for path in sorted(unmapped_sources)])
        if cap.get("reason"):
            gaps.append(cap["reason"])
        if cap["id"] in unverified_obligations:
            gaps.append("Restore the accepted consumer evidence for this capability.")
        obligation = obligations[cap["id"]]
        required = obligation["cases"] | {tuple(pair) for consumer in consumers[cap["id"]] for pair in consumer["checks"]}
        obligation["cases"] = required
        unmapped = obligation["checks_without_cases"]
        missing_requirements = sorted(obligation["missing_requirements"])
        gaps.extend(f"{requirement} needs an attributable case mapping." for requirement in missing_requirements)
        if not required:
            gaps.append("Map exact native case identities to the capability's configured checks.")
        gaps.extend(f"{name} needs an attributable case mapping." for name in sorted(unmapped))
        if evidence == set(cap["sources"]):
            gaps.append("No reviewed fact or decision is linked.")
        if not histories[cap["id"]]:
            gaps.append("No sealed execution is linked.")
        elif required and not required <= {tuple(pair) for pair in histories[cap["id"]][-1]["cases"]}:
            gaps.append("The latest sealed run covers only part of the required cases.")
        scoped_inputs[cap["id"]] = {key for path in checked if (key := capability_input_key(path))}
        rows.append({"id": cap["id"], "kind": cap["kind"], "purpose": cap["purpose"], "disposition": cap["status"],
                     "specs": refs, "evidence": sorted(evidence), "consumers": consumers[cap["id"]],
                     "missing_specs": sorted(key for key in cap.get("requirements", []) if len(specs.get(key, [])) != 1),
                     "missing_requirement_mappings": missing_requirements,
                     "freshness": {"status": "stale" if changed else "pending" if unmapped_sources else "current",
                                   "changed": changed}, "history": histories[cap["id"]], "gaps": gaps})
    projected, questions = capability_index_open_questions(root, p, capabilities, map_current)
    for row in rows:
        row["open_questions"] = projected[row["id"]]
    refresh = (capability_index_refresh(root, p, host, rows, registered, questions, base=base, bound_checks=bound_checks,
                                        registration_error=registration_error, evidence_missing=archive_incomplete)
               if not write else None)
    if refresh_only:
        return refresh
    for row in rows:
        identity = row["id"]
        obligation = obligations[identity]
        candidate, latest = capability_index_execution(obligation, row["history"], runs, scoped_inputs[identity])
        if candidate["status"] == "PASS":
            if row["freshness"]["status"] == "stale":
                candidate["status"] = "STALE"
            elif (row["freshness"]["status"] != "current" or row["disposition"] != "specified"
                  or row["missing_specs"] or not row["specs"] or not map_current):
                candidate["status"] = "PENDING"
        if identity in unverified_obligations and candidate["status"] != "FAIL":
            candidate["status"] = "PENDING"
            candidate.setdefault("gaps", []).append("Restore the accepted consumer evidence for this capability.")
        row.update(candidate=candidate, latest_execution=latest)
    work = work_selection(root, p)
    work = {"ambiguous": work["ambiguous"], "overlaps": work["overlaps"],
            "candidates": [{"id": item["id"], "path": item["path"], "files": item["files"],
                            "next": f"{item['path']}/tasks.md"}
                           for item in work["candidates"] if not change_is_archived(root, p, root / item["path"])]}
    changed, message = False, None
    if write:
        changed, message = capability_index_write(root, p, host, rows, registered, questions, bound_checks=bound_checks,
                                                   base=base, evidence_missing=archive_incomplete)
    return {"status": "PASS" if rows and not findings and not message else "PENDING", "host": host, "changed": changed,
            "work": work, **({"refresh": refresh} if refresh is not None else {}),
            "message": message, "map": {"path": map_record.get("document"), "sha256": map_record.get("sha256"),
                                       "status": coverage["status"], "reviewed_bytes_current": map_current,
                                       "findings": coverage["findings"]},
            "findings": findings, "rows": rows, "decision_questions": questions,
            "meaning": "Recorded capability navigation with separate source freshness and scoped execution. Candidate delivery uses the existing full verification rules."}
# Read-time attribution from the existing pooled baseline receipt.

def capability_input_key(path):
    if isinstance(path, str) and "\0" in path:
        return None
    try:
        return repository_path(path).as_posix()
    except KitError:
        return None


class CapabilityReceiptFiles:
    """Project admitted file identities without assuming a complete historical tree."""

    def __init__(self, files):
        self.values, self.disputed, self.directories = {}, set(), set()
        for path, value in files.items():
            key = capability_input_key(path)
            if key is None or value is not None and not (isinstance(value, str) and CHECK_DIGEST.fullmatch(value)):
                self.disputed.add(key or path)
                continue
            if key in self.values and self.values[key] != value:
                self.disputed.add(key)
            self.values[key] = value
        hashed = {path for path, value in self.values.items() if value is not None}
        possible_files = hashed | self.disputed
        for path in hashed:
            ancestors = {parent.as_posix() for parent in PurePosixPath(path).parents}
            conflict = ancestors & possible_files
            if conflict:
                self.disputed.update({path, *conflict})
            else:
                self.directories.update(ancestors)
        self.directories.difference_update(self.disputed)

    def regular(self, path):
        return path not in self.disputed and self.values.get(path) is not None

    def changed(self, root, current):
        changed, unresolved = set(), self.disputed | current.disputed
        for path in (self.values.keys() | current.values.keys()) - unresolved:
            try:
                # A relocated absolute argument may no longer admit an ignored
                # file in the live inventory. Compare its original key anyway.
                now = current.values[path] if path in current.values else file_identity(root, path)
            except (KitError, OSError, ValueError):
                unresolved.add(path)
                continue
            if self.values.get(path) != now:
                changed.add(path)
        return changed, unresolved

    def bytes_at(self, root, revision, path):
        if not self.regular(path):
            return None
        try:
            file = safe(root, path)
            raw = file.read_bytes() if file.is_file() else None
        except (KitError, OSError, ValueError):
            raw = None
        if raw is not None and digest(raw) == self.values[path]:
            return raw
        raw = git_file(root, revision, path) if revision else None
        return raw if raw is not None and digest(raw) == self.values[path] else None


def capability_frozen_checks(policy):
    """Keep malformed definitions local to their check, including optional peers."""
    definitions, names = {}, set()
    checks = policy.get("checks")
    if not isinstance(checks, list):
        return definitions
    try:
        require_policy_schema(policy)
    except KitError:
        return definitions
    for check in checks:
        if not isinstance(check, dict):
            continue
        name, kind = check.get("name"), check.get("type", "command")
        if not isinstance(name, str) or not ID.fullmatch(name) or kind not in ("command", "manual", "external"):
            continue
        if name in names:
            definitions.pop(name, None)
            continue
        names.add(name)
        if kind != "command":
            definitions[name] = check
            continue
        argv, cwd, reporter = check.get("argv"), check.get("cwd", "."), check.get("case_report")
        if (not isinstance(argv, list) or not argv or any(not isinstance(word, str) or not word for word in argv)
                or cwd != "." and not capability_input_key(cwd)
                or reporter is not None and (not isinstance(reporter, dict) or reporter.get("format") not in ("ark-json", "junit"))
                or type(check.get("required", True)) is not bool):
            continue
        definitions[name] = check
    return definitions


def capability_recorded_operand(files, cwd, operand):
    """Normalize relative literals only across established directory components."""
    path = PurePosixPath(operand)
    if path.is_absolute() or "\\" in operand or ":" in operand or "\0" in operand:
        return None
    parts = list(PurePosixPath(cwd).parts)
    directories = files.directories | {parent.as_posix() for parent in PurePosixPath(cwd).parents} | {cwd}
    for part in path.parts:
        if part == "..":
            if not parts or "/".join(parts) not in directories:
                return None
            parts.pop()
        else:
            parts.append(part)
    return "/".join(parts) or "."


def capability_recorded_command(files, check):
    cwd = capability_input_key(check.get("cwd", ".")) or "."
    if cwd in files.disputed or files.regular(cwd) or any(files.regular(path.as_posix()) for path in PurePosixPath(cwd).parents):
        return set(), False
    entry, target, _ = python_entry(check["argv"])
    complete = (not python_command(check["argv"][0]) or entry == "script") and not any(
        word in {"-c", "-e", "--eval", "-m"} for word in check["argv"])
    if entry == "script" and (not target or not files.regular(capability_recorded_operand(files, cwd, target))):
        complete = False
    paths = set()
    for word in command_input_operands(check["argv"], resolve_aliases=True):
        path = capability_recorded_operand(files, cwd, word)
        if files.regular(path):
            paths.add(path)
        elif (path is None or path in files.disputed
              or path not in files.values and path != cwd and path not in files.directories
              and not any(files.regular(parent.as_posix()) for parent in PurePosixPath(path).parents)):
            complete = False
    return paths, complete


def capability_probe_decision(receipt, name):
    """Read one check's mapped-case decision, or None when it is incomplete."""
    if "counterexamples" not in receipt:
        return False
    plan = receipt["counterexamples"]
    rows = plan.get("rows") if isinstance(plan, dict) else None
    if not isinstance(rows, list):
        return None
    unknown = False
    for row in rows:
        if not isinstance(row, dict):
            unknown = True
            continue
        check = row.get("check")
        if isinstance(check, str) and ID.fullmatch(check) and check != name:
            continue
        if type(row.get("mapped")) is not bool:
            unknown = True
            continue
        if row["mapped"]:
            case = row.get("case")
            if check == name and isinstance(case, str) and case.strip():
                return True
            unknown = True
    return None if unknown else False


def capability_reporterless_invocation(record, empty_selection):
    """Recognize the baseline writer's affirmative no-report case metadata."""
    execution = record.get("case_execution")
    meaning = execution.get("meaning") if isinstance(execution, dict) else None
    if not isinstance(meaning, str) or not meaning.strip():
        return False
    command_status = record["command_status"]
    expected = {"status": "NOT_ASSESSED", "executed": None, "meaning": meaning}
    if empty_selection != ("empty_test_selection" in record):
        return False
    if empty_selection:
        if record["empty_test_selection"] is not True or execution.get("empty_selection_observed") is not True:
            return False
        expected.update(status="PENDING", empty_selection_observed=True)
        if command_status == "PASS":
            command_status = "PENDING"
    return execution == expected and record.get("status") == command_status


def capability_recorded_invocations(report, definitions, logged, plain_proven):
    """Corroborate relative command metadata. A reported cwd never proves an absolute operand."""
    invoked = {}
    for record in report["checks"]:
        name = record["name"]
        if name not in logged or name not in plain_proven:
            continue
        check = definitions[name]
        argv, cwd = record.get("argv"), record.get("cwd")
        if (not isinstance(argv, list) or len(argv) != len(check["argv"])
                or any(not isinstance(word, str) or (want != "{python}" and word != want)
                       for word, want in zip(argv, check["argv"]))
                or not isinstance(cwd, str)):
            continue
        actual = Path(cwd)
        tail = Path(check.get("cwd", ".")).parts
        if not actual.is_absolute() or ".." in actual.parts or tail and actual.parts[-len(tail):] != tail:
            continue
        original = actual if not tail else actual.parents[len(tail) - 1]
        run_dir = original / Path(report["result"]).parent
        config = check.get("case_report") or {}
        if not config and not capability_reporterless_invocation(record, logged[name]):
            continue
        case_report = run_dir / (name + (".cases.xml" if config.get("format") == "junit" else ".cases.json"))
        expected = [word.replace("{case_report}", str(case_report)).replace("{run_dir}", str(run_dir)) for word in argv]
        # The case observation can survive even when its invocation cannot
        # establish the original operand projection.
        if record.get("executed_argv") == expected:
            invoked[name] = original
    if len(set(invoked.values())) != 1:
        return set()
    return {name for name in invoked if plain_proven[name]}


def capability_recorded_plans(root, revision, files, policy):
    paths = policy.get("paths")
    if not isinstance(paths, dict) or not (changes := capability_input_key(paths.get("changes"))):
        return
    overrides = policy.get("behavior_plans", {})
    if not isinstance(overrides, dict):
        return
    for marker in files.values:
        parent, name = PurePosixPath(marker).parent, PurePosixPath(marker).name
        if (not files.regular(marker) or name not in {"proposal.md", "ark.json"}
                or parent.name == "archive" or parent.parent.as_posix() != changes):
            continue
        path = capability_input_key(overrides.get(parent.name, (parent / "behavior-plan.json").as_posix()))
        raw = files.bytes_at(root, revision, path) if path else None
        if raw is None:
            continue
        try:
            plan = json.loads(raw)
            if not isinstance(plan, dict) or not isinstance(plan.get("cases"), list):
                continue
            registered = {key for name, ids in plan.get("consumers", {}).items()
                          if name.strip() and isinstance(ids, list) and all(isinstance(key, str) and key.strip() for key in ids)
                          for key in ids}
            cases = [case for case in plan["cases"] if isinstance(case, dict) and isinstance(case.get("id"), str)]
        except (ValueError, TypeError, AttributeError):
            continue
        counts = Counter(case["id"] for case in cases)
        yield from (case for case in cases if case["id"] in registered and counts[case["id"]] == 1)


def capability_recorded_assertions(root, report, files, policy, checks, commands):
    """Return only registered cases with an affirmative matching native observation."""
    spec_path = policy.get("paths", {})
    spec_path = capability_input_key(spec_path.get("specs")) if isinstance(spec_path, dict) else None
    if not spec_path:
        return []
    revision = report.get("source_ref")
    cases = list(capability_recorded_plans(root, revision, files, policy))
    if not cases:
        return []
    identities = Counter()
    for path in files.values:
        if not under(path, spec_path) or not path.endswith(".md"):
            continue
        raw = files.bytes_at(root, revision, path)
        if raw is not None:
            try:
                text = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
            except UnicodeError:
                continue
            identities.update(item["id"] for item in spec_records(text, PurePosixPath(path).parent.name)
                              if item["section"] not in {"REMOVED", "RENAMED"})
    result = []
    for case in cases:
        names, before, observations = case.get("checks"), case.get("before_checks", []), case.get("observations")
        source, expected = case.get("source"), case.get("expected")
        if (case.get("effect") != "preserve" or not case.get("fixtures")
                or not isinstance(source, str) or not source.strip() or not isinstance(expected, str) or not expected.strip()
                or not isinstance(names, list) or not names or not isinstance(before, list)
                or any(not isinstance(name, str) or name not in checks or not checks[name].get("required", True)
                       or performance_collector(checks[name]) for name in names + before)
                or not isinstance(observations, dict) or any(
                    name not in checks or not checks[name].get("required", True) or performance_collector(checks[name])
                    or not isinstance(ids, list) or not ids or any(not isinstance(case_id, str) or not case_id for case_id in ids)
                    for name, ids in observations.items())
                or any(not observations.get(name) or not commands.get(name, (set(), False))[1] for name in names)):
            continue
        pairs = {(name, item) for name in names for item in observations[name]}
        if any(report["observed_cases"].get(pair) not in {"PASS", "FAIL"} for pair in pairs):
            continue
        try:
            inputs = {capability_input_key(path) for path in consumer_declared_inputs(case)}
        except KitError:
            continue
        if not all(files.regular(path) for path in inputs):
            continue
        if case.get("replaces") and (not before or not case.get("before_expected")
                                     or not files.regular(capability_input_key(case.get("decision")))):
            continue
        # Bare Spec labels need a complete discovery inventory, which legacy
        # receipts did not promise. A canonical ID must agree with exact cases.
        if DECLARED_ID.fullmatch(source) and identities[source] == 1:
            result.append((source, pairs, inputs))
    return result


def capability_attribution(report, obligation, inputs):
    if report["phase"] != "baseline":
        return report["changed_inputs"], set()
    commands = report["direct_inputs"]
    names = {name for name, _ in obligation["cases"]} | obligation["checks_without_cases"]
    explicit = set().union(*(commands.get(name, (set(), False))[0] for name in names))
    for source, pairs, paths in report["assertions"]:
        if source in obligation["requirements"] and pairs <= obligation["cases"]:
            explicit.update(paths)
    owned = inputs | explicit
    changed = report["changed_inputs"] & owned
    # The legacy receipt pools inputs across the run. Another capability's
    # ownership, or a complete argv, cannot exclude this row's other reads.
    unknown = report["unresolved_inputs"] | (report["changed_inputs"] - owned)
    return changed, unknown


def empty_native_test_output(text):
    """Recognize explicit zero-selection output; never infer successful coverage from a count."""
    return bool(re.search(r"(?m)^\s*\[=+\]\s+Running\s+0\s+tests?\s+from\s+0\s+test\s+(?:suites?|cases?)\b", text)
                or re.search(r"(?mi)^\s*(?:Ran 0 tests? in [0-9.]+s|NO TESTS RAN|No tests were found!!!)\s*$", text))


def execution_cases(path, kind, run_id, *, bound=False, expected_sha=None):
    if not path.is_file() or path.stat().st_size > 16 * 1024 * 1024:
        raise KitError("This run did not produce a bounded test report")
    return parse_execution_cases(path.read_bytes(), kind, run_id, bound=bound, expected_sha=expected_sha)


def parse_execution_cases(raw, kind, run_id, *, bound=False, expected_sha=None):
    if len(raw) > 16 * 1024 * 1024:
        raise KitError("This run did not produce a bounded test report")
    if expected_sha is not None and digest(raw) != expected_sha:
        raise KitError("Current observation report digest differs from delivery")
    if kind == "junit":
        tree = ET.fromstring(raw)
        if bound and tree.get("ark_run_id") != run_id:
            raise KitError("JUnit report must identify this exact ARK_RUN_ID through its ark_run_id root attribute")
        cases = []
        for node in tree.iter("testcase"):
            skipped = (node.find("skipped") is not None or node.get("status", "").lower() in {"notrun", "disabled", "skipped"}
                       or node.get("result", "").lower() in {"suppressed", "skipped"}
                       or node.get("disabled", "").lower() == "true")
            output = "\n".join(child.text or "" for child in node if child.tag in {"system-out", "system-err"})
            empty = empty_native_test_output(output)
            cases.append({"id": (node.get("classname", "") + "::" + node.get("name", "")).strip(":"),
                          "status": "FAIL" if node.find("failure") is not None or node.find("error") is not None
                          else "NOT_RUN" if skipped or empty else "PASS"})
    elif kind == "ark-json":
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get("schema_version") != 1 or data.get("run_id") != run_id:
            raise KitError("Test report must identify this exact ARK_RUN_ID")
        cases = data.get("cases")
    else:
        raise KitError("Test report format must be junit or ark-json")
    if not isinstance(cases, list):
        raise KitError("Test report needs a cases array")
    identities = set()
    for case in cases:
        if (not isinstance(case, dict) or not isinstance(case.get("id"), str) or not case["id"]
                or case["id"] in identities or case.get("status") not in {"PASS", "FAIL", "NOT_RUN"}):
            raise KitError("Test report case identities must be unique with PASS/FAIL/NOT_RUN states")
        identities.add(case["id"])
    return cases


def python_probe_supported(argv):
    return (python_command(argv[0])
                        and len(argv) > 1 and (argv[1] in {"-c", "-m"} and len(argv) > 2 or not argv[1].startswith("-")))


def python_command(executable):
    return executable == "{python}" or bool(re.fullmatch(r"python(?:\d+(?:\.\d+)?)?(?:\.exe)?", Path(executable).name.lower()))


def check_invocation(root, check, run_dir, observations, test_paths):
    argv = [sys.executable if part == "{python}" else part for part in check["argv"]]
    report_config = check.get("case_report")
    report_path = run_dir / (check["name"] + ".cases." + ("xml" if report_config and report_config.get("format") == "junit" else "json"))
    executed_argv = [part.replace("{case_report}", str(report_path)).replace("{run_dir}", str(run_dir)) for part in argv]
    if performance_collector(check):
        executed_argv[1] = str(safe(root, "hack/ai/assets/performance_gate.py"))
    reporter = {"kind": "explicit", "format": report_config.get("format")} if report_config else {"kind": "none", "format": None}
    if observations is not None and not report_config and python_probe_supported(argv):
        executed_argv = [argv[0], str(ASSETS / "execution_probe.py"), str(report_path), str(root), dump(argv[1:]), dump(test_paths or ["tests", "src/test"])]
        reporter = {"kind": "python-probe", "format": "ark-json"}
    return {"argv": argv, "executed_argv": executed_argv, "report_path": report_path, "reporter": reporter}


def run_check(root, check, run_dir, observations=None, test_paths=None, *, execution_env=None, invocation=None):
    result = {"name": check["name"], "type": check.get("type", "command"), "required": check.get("required", True), "started_at": now()}
    cwd = root if check.get("cwd", ".") == "." else safe(root, check["cwd"])
    invocation = invocation or check_invocation(root, check, run_dir, observations, test_paths)
    executed_argv, report_path = invocation["executed_argv"], invocation["report_path"]
    result.update(argv=invocation["argv"], executed_argv=executed_argv, cwd=str(cwd))
    log = run_dir / (check["name"] + ".log")
    started = time.monotonic()
    report_config = check.get("case_report")
    preexisting_report = report_path.exists()
    run_id = run_dir.name
    report_kind = invocation["reporter"]["format"]
    try:
        with log.open("wb") as stream:
            completed = subprocess.run(executed_argv, cwd=cwd, stdout=stream, stderr=subprocess.STDOUT, timeout=check.get("timeout", 300), check=False, env={**os.environ, "ARK_VERIFY_ACTIVE": "1", "ARK_RUN_ID": run_id, "ARK_CASE_REPORT": str(report_path), "PYTHONPYCACHEPREFIX": str(run_dir / "bytecode"), **(execution_env or {})})
        result.update(status="PASS" if completed.returncode == 0 else "FAIL", exit_code=completed.returncode)
        if completed.returncode < 0:
            try: result["termination"] = signal.Signals(-completed.returncode).name
            except ValueError: result["termination"] = "unknown-signal"
    except FileNotFoundError as exc:
        result.update(status="NOT_RUN", reason=str(exc))
    except subprocess.TimeoutExpired:
        result.update(status="FAIL", reason="timeout")
    except OSError as exc:
        result.update(status="NOT_RUN", reason=str(exc))
    result["command_status"] = result["status"]
    # CTest can report a passing target even when its GoogleTest filter selected no
    # cases. Exit zero remains a command result, not behavior execution evidence.
    empty_selection = False
    if log.is_file():
        with log.open("rb") as stream:
            stream.seek(max(0, log.stat().st_size - 1024 * 1024))
            empty_selection = empty_native_test_output(stream.read().decode("utf-8", errors="replace"))
    if empty_selection:
        result["empty_test_selection"] = True
        if result["status"] == "PASS":
            result.update(status="PENDING", reason="Native test output reports a zero-case selection; reconcile the actual filter and case report.")
    if observations is not None or report_config:
        try:
            if preexisting_report:
                raise KitError("Refusing a test report path that existed before this invocation")
            bound = bool((observations or {}).get("bound"))
            cases = execution_cases(report_path, report_kind, run_id, bound=bound)
            by_id = {case["id"]: case["status"] for case in cases}
            required = set((report_config or {}).get("required_cases", [])) | set((observations or {}).get("cases", []))
            missing = sorted(identity for identity in required if by_id.get(identity) != "PASS")
            fixtures = (observations or {}).get("fixtures", [])
            unobserved = [path for path in fixtures if not any(case["id"].startswith(path + ":L") and case["status"] == "PASS" for case in cases)] if not report_config else []
            failed = any(case["status"] == "FAIL" for case in cases)
            passed = sum(case["status"] == "PASS" for case in cases)
            state = "FAIL" if failed else "PENDING" if missing or unobserved or not passed else "PASS"
            result["case_execution"] = {"status": state, "cases": cases, "required": sorted(required), "missing": missing,
                                        "unobserved_fixtures": unobserved, "executed": sum(case["status"] != "NOT_RUN" for case in cases),
                                        "report": report_path.relative_to(root).as_posix(), "sha256": digest(report_path.read_bytes()),
                                        "format": report_kind, "run_id": run_id,
                                        "meaning": "Observed case/assertion execution; semantic adequacy is reviewed separately."}
            result["status"] = overall([{ "status": result["status"]}, {"status": state}], [])
        except (KitError, ET.ParseError, ValueError, TypeError) as exc:
            result["case_execution"] = {"status": "PENDING", "executed": 0, "reason": str(exc)}
            if result["status"] == "PASS":
                result.update(status="PENDING", reason="Command passed, but required behavior case execution is unproven: " + str(exc))
    result.update(duration_seconds=round(time.monotonic() - started, 3), finished_at=now(), log=log.relative_to(root).as_posix(),
                  log_sha256=digest(log.read_bytes()) if log.is_file() else None,
                  environment={"platform": sys.platform, "python": sys.version.split()[0]})
    return result


def downstream_cases(plan):
    consumers = {identity for cases in plan.get("consumers", {}).values() for identity in cases}
    return [case for case in plan["cases"] if case["id"] in consumers]


def close_consumer_observations(root, plan, result):
    expected = {}
    for case in downstream_cases(plan):
        for check in case["checks"]:
            expected.setdefault(check, set()).update(case.get("observations", {}).get(check, []))
    return consumer_observation_proofs(root, expected, result)


def consumer_observation_proofs(root, expected, result, *, include_raw=False):
    observed = {row["name"]: row for row in result["checks"]}
    run_id = result["run_id"]
    proofs = []
    for name, identities in expected.items():
        try:
            check = observed[name]
            execution = check["case_execution"]
            kind = execution["format"]
            path = f".ai/runtime/runs/{run_id}/{name}.cases.{'xml' if kind == 'junit' else 'json'}"
            report_sha = execution.get("sha256")
            if (check["status"] != "PASS" or execution["status"] != "PASS"
                    or execution["run_id"] != run_id or execution["report"] != path
                    or not isinstance(report_sha, str) or not re.fullmatch(r"[0-9a-f]{64}", report_sha)):
                raise KitError("The observation does not belong to the current successful delivery")
            file = safe(root, path)
            if not file.is_file() or file.stat().st_size > 16 * 1024 * 1024:
                raise KitError("This run did not produce a bounded test report")
            raw = file.read_bytes()
            rows = verified_observation_cases(raw, kind, run_id, report_sha, identities)
            if rows != execution["cases"]:
                raise KitError("The raw report does not reproduce the current consumer observations")
            proof = {"check": name, "format": kind, "sha256": report_sha, "cases": sorted(identities)}
            if include_raw:
                proof["raw_base64"] = base64.b64encode(raw).decode("ascii")
            proofs.append(proof)
        except (KeyError, TypeError, ValueError, OSError, ET.ParseError, KitError) as exc:
            raise KitError(f"Current consumer observations for {name} cannot be verified; rerun delivery: {exc}") from exc
    return proofs


def verified_observation_cases(raw, kind, run_id, report_sha, identities):
    rows = parse_execution_cases(raw, kind, run_id, bound=True, expected_sha=report_sha)
    passed = {row["id"] for row in rows if row["status"] == "PASS"}
    if not passed or not identities <= passed or any(row["status"] == "FAIL" for row in rows):
        raise KitError("The raw report does not reproduce the current consumer observations")
    return rows
# Verified downstream contracts carried forward by native Change archives.

CONSUMER_RECEIPTS = ".ai/consumer-acceptance"
CONSUMER_ORIGINAL = "consumer-original.json"


def continuity_paths(root, plan):
    paths = plan.get("continuity", [])
    if not isinstance(paths, list) or any(not isinstance(path, str) for path in paths):
        raise KitError("Behavior continuity must name repository-relative paths")
    for path in paths:
        if safe(root, path).relative_to(root).as_posix() != path:
            raise KitError("Behavior continuity requires canonical repository-relative paths")
    if len(set(paths)) != len(paths):
        raise KitError("Behavior continuity paths must be distinct")
    return paths


def consumer_cases(plan):
    by_id = {case["id"]: case for case in plan["cases"]}
    return {name: {key: by_id.get(key) for key in keys} for name, keys in plan.get("consumers", {}).items()}


def continuity_scope(metadata, changed, paths):
    declared = [] if metadata.get("scope_source") == "repository" else metadata["scope"]
    return (any(change_includes_path(metadata, path) and any(under(path, anchor) for anchor in paths)
                for path in (*changed, *declared) if path != ".")
            or any(change_includes_path(metadata, anchor) and any(under(anchor, path) for path in declared if path != ".")
                   for anchor in paths))


def file_identity(root, relative):
    path = safe(root, relative)
    return digest(path.read_bytes()) if path.is_file() else None


def python_entry(argv):
    """Recognize Python's direct script or module operand without parsing its code."""
    if not python_command(argv[0]):
        return None, None, ""
    options = ""
    args = iter(argv[1:])
    for arg in args:
        if arg == "-m" or arg.startswith("-m") and len(arg) > 2:
            return "module", arg[2:] or next(args, None), options
        if arg == "-c" or arg.startswith("-c"):
            break
        if arg == "-":
            break
        if arg == "--":
            return "script", next(args, None), options
        if not arg.startswith("-"):
            return "script", arg, options
        if arg.startswith(("-W", "-X")):
            if len(arg) == 2:
                next(args, None)
        elif re.fullmatch(r"-[bBdEhiIOPqRsSuvx]+", arg):
            options += arg[1:]
        else:
            return "unknown", None, options
    return None, None, options


def module_implementation(root, cwd, module, options, *, stdlib_runner=False, probe=False):
    """Resolve ordinary project modules/packages without importing project code."""
    if not module or not all(part.isidentifier() for part in module.split(".")):
        return None
    env = "" if set(options) & {"E", "I"} else os.environ.get("PYTHONPATH", "")
    cwd_enabled = probe or not (set(options) & {"I", "P"} or ("E" not in options and os.environ.get("PYTHONSAFEPATH")))
    parents = ([cwd] if cwd_enabled else []) + ([cwd / path for path in env.split(os.pathsep)] if env else [])
    parts = module.split(".")
    if parts[0] in sys.builtin_module_names or FrozenImporter.find_spec(parts[0]):
        return None
    files = []
    for index, name in enumerate(parts):
        leaf = index + 1 == len(parts)
        for parent in dict.fromkeys(path.resolve() for path in parents):
            if parent.is_file():
                return None  # Import archives can precede the project directory.
            package = parent / name
            if any((package / ("__init__" + suffix)).is_file() or (parent / (name + suffix)).is_file()
                   for suffix in (*EXTENSION_SUFFIXES, *BYTECODE_SUFFIXES)):
                return None
            init = package / "__init__.py"
            source = parent / (name + ".py")
            if init.is_file():
                files.append(init)
                parents = [package]
                if leaf:
                    if any((package / ("__main__" + suffix)).is_file() for suffix in (*EXTENSION_SUFFIXES, *BYTECODE_SUFFIXES)):
                        return None
                    files.append(package / "__main__.py")
                break
            if source.is_file():
                if not leaf:
                    return None
                files.append(source)
                break
        else:
            # This installed runner is an execution adapter. Its selected project
            # tests and supporting modules still need explicit observation inputs.
            return [] if index == 0 and module == "unittest" and stdlib_runner else None
    # Match the resolved search parents without hiding symlinked module files.
    project_root = command_input_path(root, resolve_aliases=True)
    if project_root is None or not all(path.is_relative_to(project_root) and path.is_file() for path in files):
        return None
    relative = sorted(path.relative_to(project_root).as_posix() for path in files)
    try:
        for path in relative:
            safe(project_root, path)
    except KitError:
        return None
    return relative


def consumer_command_inputs(root, check, *, resolve_aliases=False):
    paths = direct_command_inputs(root, check, missing_scripts=False, resolve_aliases=resolve_aliases)
    entry, target, options = python_entry(check["argv"])
    cwd = root / check.get("cwd", ".")
    if entry == "module":
        # The installed execution probe explicitly prepends the command's cwd.
        probe = not check.get("case_report") and python_probe_supported(check["argv"])
        modules = module_implementation(root, cwd, target, options, stdlib_runner=check["argv"][0] == "{python}", probe=probe)
        return paths | set(modules or []), modules, modules is not None
    if entry == "script" and target:
        path = command_input_path(cwd / target, resolve_aliases=resolve_aliases)
        if path is not None and path.is_relative_to(root):
            return paths | {path.relative_to(root).as_posix()}, None, True
        return paths, None, False
    return paths, None, entry not in {"unknown", "script"}


def consumer_declared_inputs(case):
    fixtures, supporting = case.get("fixtures", []), case.get("observation_inputs", [])
    if any(not isinstance(paths, list) or any(not isinstance(path, str) for path in paths)
           for paths in (fixtures, supporting)):
        raise KitError("Consumer observation inputs must be repository-relative files")
    return set(fixtures + supporting)


def consumer_input_paths(root, case, definitions):
    return consumer_declared_inputs(case).union(*(consumer_command_inputs(root, check)[0] for check in definitions))


def consumer_assertion(root, p, case, *, recorded=False):
    if not case or (case.get("effect") != "preserve" and not recorded) or not case.get("fixtures"):
        return None
    observed = case.get("observations", {})
    if not observed or any(not observed.get(check) for check in case["checks"]):
        return None
    fixtures = case["fixtures"]
    definitions = {item["name"]: item for item in p["checks"] if item["name"] in case["checks"]
                   and item.get("required", True) and item.get("type", "command") == "command"
                   and not performance_collector(item)}
    if definitions.keys() != set(case["checks"]):
        return None
    commands = {name: consumer_command_inputs(root, check) for name, check in definitions.items()}
    if not all(confirmed for _, _, confirmed in commands.values()):
        return None
    inputs = consumer_declared_inputs(case).union(*(paths for paths, _, _ in commands.values()))
    files = {path: file_identity(root, path) for path in sorted(inputs)}
    if None in files.values():
        return None
    modules = {name: paths for name, (_, paths, _) in commands.items() if paths is not None}
    return {"expected": case["expected"], "fixtures": sorted(fixtures), "files": files, "checks": definitions,
            "observations": {check: sorted(observed[check]) for check in case["checks"]},
            **({"module_entries": modules} if modules else {})}


def consumer_semantics_current(root, p, assertion):
    definitions = {row["name"]: row for row in p["checks"] if row["name"] in assertion["checks"]}
    commands = {name: consumer_command_inputs(root, check) for name, check in definitions.items()}
    modules = {name: paths for name, (_, paths, _) in commands.items() if paths is not None}
    return (definitions == assertion["checks"] and modules == assertion.get("module_entries", {})
            and all(confirmed for _, _, confirmed in commands.values())
            and all(file_identity(root, path) == sha for path, sha in assertion["files"].items()))


def continuity_archive_dirs(root, p, change):
    directory = safe(root, p["paths"]["changes"] + "/archive")
    return [path for path in sorted(directory.glob("*")) if path.is_dir()
            and re.sub(r"^\d{4}-\d{2}-\d{2}-", "", path.name) == change]


def recorded_paths(root, pattern):
    history = git(root, "log", "--first-parent", "--reverse", "--no-renames", "--diff-filter=A",
                  "--format=%H", "--name-only", "HEAD", "--", f":(glob){pattern}", optional=True)
    first = {}
    revision = None
    for line in (history or b"").decode().splitlines():
        if re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", line):
            revision = line
        elif line and revision:
            first.setdefault(line, revision)
    return first


def read_consumer_receipt(raw):
    value = json.loads(raw)
    record = value.get("record") if isinstance(value, dict) else None
    if (not isinstance(record, dict) or record.get("schema_version") != 1
            or digest(dump(record).encode()) != value.get("sha256")
            or not isinstance(record.get("delivery"), dict) or not record["delivery"].get("observations")):
        raise KitError("Consumer acceptance record identity is invalid")
    return record


def stored_consumer_acceptances(root, *, problems=None):
    source = governance_source(root)
    history = recorded_paths(root, CONSUMER_RECEIPTS + "/*.json") if source != "local" else {}
    current = {file.relative_to(root).as_posix(): file for file in safe(root, CONSUMER_RECEIPTS).glob("*.json")}
    archive_refs = {}
    if history:
        changes = read_json(safe(root, POLICY)).get("paths", {}).get("changes", "openspec/changes")
        archive_refs = {re.sub(r"^\d{4}-\d{2}-\d{2}-", "", PurePosixPath(path).parent.name): revision
                        for path, revision in recorded_paths(root, f"{changes}/archive/*/proposal.md").items()}
    accepted = {}
    for path in dict.fromkeys([*history, *sorted(current)]):
        revision = archive_refs.get(PurePosixPath(path).stem)
        try:
            actual = safe(root, path).read_bytes() if path in current else None
        except (KitError, OSError):
            actual = None
        raw = git_file(root, revision, path) if revision else actual
        present_at_archive = bool(raw) if revision else True
        if raw is None and path in history:
            raw = git_file(root, history[path], path)
        try:
            record = read_consumer_receipt(raw)
            if path != f"{CONSUMER_RECEIPTS}/{record['change']}.json" or not ID.fullmatch(record["change"]):
                raise KitError("Consumer acceptance path and Change identity differ")
        except (KitError, KeyError, TypeError, ValueError):
            message = f"Restore the verified consumer acceptance record: {path}"
            if problems is None:
                raise KitError(message) from None
            problems.append(message)
            continue
        accepted[record["change"]] = (record, revision, present_at_archive and raw == actual and source != "shallow")
    sequences = [row["sequence"] for row, _, _ in accepted.values() if "sequence" in row]
    if any(type(number) is not int or number < 1 for number in sequences) or len(set(sequences)) != len(sequences):
        message = "Consumer acceptance order is invalid; restore the original receipts"
        if problems is None:
            raise KitError(message)
        problems.append(message)
        return {}
    return dict(sorted(accepted.items(), key=lambda item: item[1][0].get("sequence", 0)))


def archived_consumer_receipt(root, directory, change):
    relative = f"{CONSUMER_RECEIPTS}/{change}.json"
    proposal = (directory / "proposal.md").relative_to(root).as_posix()
    revision = recorded_paths(root, proposal).get(proposal)
    if revision:
        raw = git_file(root, revision, relative)
        return read_consumer_receipt(raw) if raw else None
    path = safe(root, relative)
    return read_consumer_receipt(path.read_bytes()) if path.is_file() else None


def behavior_plan_file(root, p, change, directory=None):
    directory = directory or change_at(root, p, change)[0]
    fallback = (directory / "behavior-plan.json").relative_to(root).as_posix()
    return safe(root, p.get("behavior_plans", {}).get(change, fallback))


def continuity_scope_identity(metadata):
    return {key: metadata.get(key) for key in ("id", "kind", "scope", "scope_source", "scope_exclusions")}


def consumer_spec_files(root, directory):
    specs = directory / "specs"
    if specs.is_symlink() or specs.exists() and not specs.is_dir():
        raise KitError("A consumer archive needs a regular Spec directory")
    files = {}
    for path in sorted(specs.rglob("*")):
        relative = path.relative_to(directory).as_posix()
        bound = safe(root, path.relative_to(root).as_posix())
        if bound.is_file():
            files[relative] = digest(bound.read_bytes())
    return files


def consumer_archive_findings(root, p, record, intact):
    change = record["change"]
    dirs = continuity_archive_dirs(root, p, change)
    if not intact or len(dirs) != 1:
        return None, {"status": "PENDING", "code": "consumer-continuity-origin", "message":
                      f"Restore the verified receipt and one native archive for {change}."}
    directory = dirs[0]
    relative = directory.relative_to(root).as_posix()
    plan = f"{relative}/{record['archived_plan']}"
    metadata_file = directory / "ark.json"
    proposal = directory / "proposal.md"
    if "scope_acceptance_sha256" in record["delivery"]:
        proposal_path = f"{relative}/proposal.md"
        ref = recorded_paths(root, proposal_path).get(proposal_path)
        raw = git_file(root, ref, proposal_path) if ref else proposal.read_bytes() if proposal.is_file() else None
        scope, binding = native_scope_acceptance(root, directory, raw, ref, record["delivery"])
        if not binding or binding != record["delivery"]["scope_acceptance_sha256"]:
            return plan, {"status": "PENDING", "code": "consumer-continuity-origin", "message":
                          f"Restore the verified native scope inputs for {change}."}
        if runtime_scope_identity(scope) != runtime_scope_identity(record["scope"]):
            return plan, {"status": "FAIL", "code": "consumer-continuity-history", "message":
                          f"The recorded scope for {change} differs from its verified native inputs."}
    metadata = (read_json(metadata_file) if metadata_file.is_file()
                else file_change_metadata(root, p, directory) if proposal.is_file() else {})
    if metadata.get("scope_unverified"):
        return plan, {"status": "PENDING", "code": "consumer-continuity-origin", "message":
                      f"Restore the delivery scope evidence for {change}, or verify a follow-up with explicit Scope."}
    if (file_identity(root, f"{relative}/proposal.md") != record["proposal_sha256"]
            or continuity_scope_identity(metadata) != record["scope"]):
        return plan, {"status": "FAIL", "code": "consumer-continuity-history", "message":
                      f"Restore the original archived Proposal and scope for {change}."}
    if "spec_files" not in record:
        return plan, {"status": "PENDING", "code": "consumer-continuity-origin", "message":
                      f"Recover the accepted Spec manifest for {change}; current archive files are not original evidence."}
    try:
        spec_intact = consumer_spec_files(root, directory) == record["spec_files"]
    except (KitError, OSError):
        spec_intact = False
    if not spec_intact:
        return plan, {"status": "FAIL", "code": "consumer-continuity-history", "message":
                      f"Restore the original archived Spec files and file set for {change}."}
    prior = record["delivery"].get("original_observations_sha256")
    if any(row.get("previous") for row in record["assertions"]) and (
            not prior or file_identity(root, f"{relative}/{CONSUMER_ORIGINAL}") != prior):
        return plan, {"status": "PENDING", "code": "consumer-original", "message":
                      f"Restore the original observation proof for {change}."}
    actual = file_identity(root, plan)
    shadow_ok = (record["archived_plan"] == "behavior-plan.json"
                 or file_identity(root, f"{relative}/behavior-plan.json") == record.get("native_plan_sha256"))
    if actual != record["plan_sha256"] or not shadow_ok:
        missing = actual is None or record["archived_plan"] == "consumer-plan.json"
        return plan, {"status": "PENDING" if missing else "FAIL",
                      "code": "consumer-continuity-origin" if missing else "consumer-continuity-history",
                      "message": f"Restore the original archived consumer declaration: {plan}"}
    return plan, None


def accepted_consumer_paths(record):
    return {*record["plan"]["continuity"], *(path for row in record["assertions"]
                                              for path in row["assertion"]["files"])}


def accepted_runtime_scopes(accepted, excluding=None):
    return {path for name, (record, _, _) in accepted.items() if name != excluding for path in record["plan"]["continuity"]}


def consumer_runtime_scopes(root, p, change, accepted):
    return accepted_runtime_scopes(accepted) | set(continuity_paths(root, behavior_plan(root, p, change)))


def registered_consumer_paths(paths, scopes):
    return {path for path in paths if any(under(path, scope) for scope in scopes)}


def legacy_continuity_inputs(root, p, accepted):
    archive = p["paths"]["changes"] + "/archive"
    history = recorded_paths(root, archive + "/*/behavior-plan.json")
    for relative, revision in recorded_paths(root, archive + "/*/proposal.md").items():
        history.setdefault(relative.removesuffix("proposal.md") + "behavior-plan.json", revision)
    for directory in change_directories(root, p, archived=True):
        if not change_is_archived(root, p, directory):
            continue
        change = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", directory.name)
        if change not in accepted:
            relative = (directory / "behavior-plan.json").relative_to(root).as_posix()
            history.setdefault(relative, None)
    for relative, revision in history.items():
        change = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", PurePosixPath(relative).parent.name)
        if change in accepted:
            continue
        override = p.get("behavior_plans", {}).get(change)
        raw = None
        if revision:
            try:
                historical = json.loads(git_file(root, revision, POLICY) or b"{}")
                historical_path = historical.get("behavior_plans", {}).get(change, relative)
            except (ValueError, AttributeError):
                historical_path = relative
            raw = git_file(root, revision, historical_path)
        if raw is None:
            file = safe(root, override or relative)
            raw = file.read_bytes() if file.is_file() else None
        try:
            plan = json.loads(raw) if raw else {}
        except ValueError:
            continue
        if isinstance(plan, dict) and plan.get("continuity"):
            yield change, relative, continuity_paths(root, plan)


def continuity_changed_paths(root, p, changed, renames, accepted):
    paths = set().union(*(accepted_consumer_paths(record) for record, _, _ in accepted.values()))
    paths.update(path for _, _, scope in legacy_continuity_inputs(root, p, accepted) for path in scope)
    for change in active_consumer_changes(root, p):
        plan = behavior_plan(root, p, change)
        declared = continuity_paths(root, plan)
        if declared:
            paths.update(declared)
            for cases in consumer_cases(plan).values():
                for case in cases.values():
                    if case:
                        checks = [row for row in p["checks"] if row["name"] in case["checks"]]
                        paths.update(consumer_input_paths(root, case, checks))
    matched = registered_consumer_paths(changed, paths)
    return matched | managed_rename_paths(matched, renames)


def active_consumer_changes(root, p):
    for directory in change_directories(root, p):
        change = directory.name
        try:
            plan = read_json(behavior_plan_file(root, p, change, directory), {"cases": []})
        except KitError:
            continue  # Accepted inputs still route affected work to its verifier.
        if isinstance(plan, dict) and plan.get("continuity"):
            yield change


def consumer_row_key(row):
    return row["consumer"], row["id"], row["identity"]


def scoped_observation_replacements(root, p, metadata, changed, consumers):
    claims = set()
    for name, cases in consumers.items():
        for case in cases.values():
            if not case or case["effect"] != "target" or not case.get("replaces"):
                continue
            definitions = [check for check in p["checks"] if check["name"] in case["checks"]]
            inputs = consumer_input_paths(root, case, definitions)
            if continuity_scope(metadata, changed, inputs):
                claims.add((name, case["replaces"]))
    return claims


def consumer_record_applies(metadata, changed, record, claims):
    return (continuity_scope(metadata, changed, accepted_consumer_paths(record))
            or any(consumer_row_key(row)[:2] in claims for row in record["assertions"]))


def accepted_consumer_catalog(accepted, verified_archives, relevant=None):
    catalog = {}
    retired = set()
    for record, _, _ in accepted.values():
        for row in record["assertions"]:
            key = consumer_row_key(row)
            origins = {record["change"]}
            if row.get("previous"):
                previous = tuple(row["previous"])
                if record["change"] not in verified_archives or previous not in catalog:
                    continue
                origins.update(catalog.pop(previous)["origins"])
                retired.add(previous)
                retired.discard(key)
            if key not in retired:
                if key in catalog:
                    origins.update(catalog[key]["origins"])
                catalog[key] = {**row, "origins": origins}
    return {key: row for key, row in catalog.items() if relevant is None or row["origins"] & relevant}


def accepted_replacement(root, p, name, old, cases, current):
    replacement = next((case for case in cases.values() if case and case["effect"] == "target"
                        and case.get("replaces") == old["id"]), None)
    if not replacement:
        return None
    new = current.get((name, replacement["id"]))
    if not new:
        return None
    before = old["assertion"]["observations"]
    if (replacement.get("before_expected") != old["assertion"]["expected"]
            or set(replacement["before_checks"]) != before.keys()
            or any(sorted(replacement["observations"].get(check, [])) != ids for check, ids in before.items())):
        return None
    relative = replacement["decision"]
    if not under(relative, p["paths"]["adr"]) or accepted_adr_findings(root, p, [relative]):
        return None
    text = safe(root, relative).read_text(encoding="utf-8")
    marker = f"{name} {old['id']} {old['identity']} {new['identity']}"
    if (adr_status(text) or (None,))[0] == "Accepted" and proposal_field(text, "Consumer-Transition") == marker:
        return new, {relative: file_identity(root, relative)}
    return None


def continuity_findings(root, p, directory, metadata, changed, accepted, phase, refs, explicit_base):
    change = metadata["id"]
    comparison, original, trusted_origin = refs
    findings, verified_archives = continuity_global_findings(root, p, changed, accepted, metadata)
    if change_is_archived(root, p, directory) and change in accepted:
        preceding = list(accepted).index(change)
        accepted = dict(list(accepted.items())[:preceding + 1])
    plan = behavior_plan(root, p, change)
    declared = continuity_paths(root, plan)
    consumers = consumer_cases(plan)
    inherited = []
    transitions = []
    current = {}
    for name, cases in consumers.items():
        for identity, case in cases.items():
            assertion = consumer_assertion(root, p, case, recorded=True)
            if assertion:
                current[(name, identity)] = {"consumer": name, "id": identity, "assertion": assertion,
                                               "identity": digest(dump(assertion).encode())}
    if declared and (not consumers or any(not cases for cases in consumers.values())
                     or len(current) != sum(len(cases) for cases in consumers.values())):
        findings.append({"status": "PENDING", "code": "consumer-continuity", "message":
                         "Declare downstream cases, fixture paths and observed commands for each durable consumer."})
    relevant = set()
    claims = scoped_observation_replacements(root, p, metadata, changed, consumers) if declared else set()
    for old_change, (record, revision, _) in accepted.items():
        same_archive = old_change == change and change_is_archived(root, p, directory)
        if not same_archive and (old_change == change or not consumer_record_applies(metadata, changed, record, claims)):
            continue
        if same_archive:
            for row in record["assertions"]:
                candidate = current.get((row["consumer"], row["id"]))
                if candidate is None or candidate["identity"] != row["identity"]:
                    findings.append({"status": "PENDING", "code": "consumer-continuity-origin", "message":
                                     f"The archived observation no longer has its verified inputs: {row['id']}"})
        else:
            dirs = continuity_archive_dirs(root, p, old_change)
            if not dirs and safe(root, f"{p['paths']['changes']}/{old_change}").is_dir():
                continue  # Handoff to native archive has not completed.
            relevant.add(old_change)
            archive = (dirs[0] / record["archived_plan"]).relative_to(root).as_posix() if len(dirs) == 1 else None
            inherited.append({"archive": archive, "revision": revision, "sha256": record["plan_sha256"],
                              "consumers": record["plan"]["consumers"]})
    preceding = {name: value for name, value in accepted.items() if name != change}
    for key, old in accepted_consumer_catalog(preceding, verified_archives, relevant).items():
        name, identity, sha = key
        candidate = current.get((name, identity))
        if (candidate and candidate["identity"] == sha and consumers[name][identity]["effect"] == "preserve"):
            continue
        if declared and any(case and (case["id"] == identity or case.get("replaces") == identity)
                            and (name, case["id"]) not in current for case in consumers.get(name, {}).values()):
            continue  # The unresolved declaration is already pending.
        replacement = accepted_replacement(root, p, name, old, consumers.get(name, {}), current) if declared else None
        if replacement:
            new, decision = replacement
            if new.get("previous"):
                findings.append({"status": "FAIL", "code": "inherited-consumer", "message":
                                 f"Each replacement must identify one original observation for {name} case {identity}."})
                continue
            new["previous"] = list(key)
            scopes = sorted({path for origin in old["origins"] for path in accepted[origin][0]["plan"]["continuity"]})
            transitions.append({"old": list(key), "new": new["identity"], "new_case": new["id"], "decision": decision,
                                "observations": old["assertion"]["observations"], "coverage": scopes,
                                "original_inputs": old["assertion"]["files"], "original_checks": old["assertion"]["checks"]})
            if phase == "ready" and not consumer_semantics_current(root, p, old["assertion"]):
                findings.append({"status": "PENDING", "code": "consumer-original", "message":
                                 f"Restore the verified original inputs for {name} case {identity} before running ready."})
        else:
            findings.append({"status": "FAIL", "code": "inherited-consumer", "message":
                             f"Preserve the verified observation of {name} case {identity}, or approve an exact replacement."})
    if not declared or change_is_archived(root, p, directory):
        return findings, inherited, None, [], None
    for (name, identity), row in current.items():
        case = consumers[name][identity]
        if case["effect"] == "target" and case.get("replaces") and not row.get("previous"):
            findings.append({"status": "PENDING", "code": "consumer-original", "message":
                             f"Identify the accepted scoped original observation for {name} case {identity}."})
    source = behavior_plan_file(root, p, change)
    relative = (directory / "proposal.md").relative_to(root).as_posix()
    native = source == directory / "behavior-plan.json"
    runtime_files = consumer_enrollment_files(root, p, metadata, declared, original or comparison, accepted, verified_archives)
    enrollment = {"schema_version": 1, "change": change, "scope": continuity_scope_identity(metadata),
                  "proposal_sha256": file_identity(root, relative), "plan_sha256": digest(source.read_bytes()),
                  "plan_source": source.relative_to(root).as_posix(),
                  "native_plan_sha256": file_identity(root, (directory / "behavior-plan.json").relative_to(root).as_posix()),
                  "spec_files": consumer_spec_files(root, directory),
                  "runtime_files": runtime_files,
                  "plan": {"consumers": {}, **plan},
                  "archived_plan": "behavior-plan.json" if native else "consumer-plan.json",
                  "assertions": list(current.values())}
    transitions.sort(key=lambda row: row["old"])
    baseline = consumer_transition_baseline(root, p, change, transitions, accepted, verified_archives,
                                            original if explicit_base else None)
    if transitions and (baseline is None or phase == "ready" and (
            not trusted_origin or not consumer_original_worktree_matches(root, p, baseline))):
        findings.append({"status": "PENDING", "code": "consumer-original", "message":
                         "Restore the trusted accepted baseline and all registered original inputs before running ready."})
        baseline = None
    return findings, inherited, enrollment, transitions, baseline


def continuity_global_findings(root, p, changed, accepted, metadata=None):
    findings = []
    verified = set()
    for change, (record, _, intact) in accepted.items():
        # An active Change can be rechecked during the handoff to native archive.
        if safe(root, f"{p['paths']['changes']}/{change}").is_dir() and not continuity_archive_dirs(root, p, change):
            continue
        _, issue = consumer_archive_findings(root, p, record, intact)
        if issue:
            findings.append(issue)
        else:
            verified.add(change)
    for change, relative, paths in legacy_continuity_inputs(root, p, accepted):
        if (metadata is None and any(path == relative or any(under(path, scope) for scope in paths) for path in changed)
                or metadata is not None and change != metadata["id"] and continuity_scope(metadata, changed, paths)):
            findings.append({"status": "PENDING", "code": "consumer-continuity-origin", "message":
                             f"Recover the verified acceptance for visible archived consumer plan: {relative}"})
    return findings, verified


def consumer_runtime_drift(root, p, accepted, verified):
    drift = {}
    for key, row in accepted_consumer_catalog(accepted, verified, verified).items():
        assertion = row["assertion"]
        if not consumer_semantics_current(root, p, assertion):
            files = {path for path, sha in assertion["files"].items() if file_identity(root, path) != sha}
            drift[key] = files or {POLICY}
    return drift


def scoped_consumer_drift_changes(root, p, changed, accepted, verified, drift):
    """Route comparison-independent drift only to Changes claiming the affected obligation."""
    if not drift:
        return set()
    live = accepted_consumer_catalog(accepted, verified, verified)
    selected = set()
    for change in active_consumer_changes(root, p):
        _, metadata = change_at(root, p, change)
        cases = consumer_cases(behavior_plan(root, p, change))
        claims = scoped_observation_replacements(root, p, metadata, changed, cases)
        paths = {key for key in drift if any(consumer_record_applies(metadata, changed, accepted[origin][0], claims)
                                           for origin in live[key]["origins"])}
        if any(case and case["effect"] == "target" and case.get("replaces") == identity
               for name, identity, _ in paths for case in cases.get(name, {}).values()):
            selected.add(change)
    return selected


def consumer_runtime_files(root, p, scopes, *, ref=None, expected=None, exclusions=()):
    """Inventory registered runtime inputs independent of file suffix."""
    scopes = sorted(set(scopes))
    if not scopes:
        return {}
    listing = (git(root, "--literal-pathspecs", "ls-tree", "-r", "--name-only", "-z", ref, "--", *scopes, optional=True)
               if ref else git(root, "--literal-pathspecs", "ls-files", "-co", "--exclude-standard", "-z", "--", *scopes, optional=True))
    if listing is None and ref:
        return None
    names = (set(listing.decode().strip("\0").split("\0")) - {""} if listing is not None
             else set(inventory_files(root, p)))
    if not ref:
        names.update(scopes)  # Exact declarations can also name a file outside the default inventory.
    files = {}
    for path in sorted(path for path in names if in_scope(path, scopes, exclusions)):
        if ref:
            raw = git_file(root, ref, path)
            if raw is None:
                return None
            sha = digest(raw)
            witness = (expected or {}).get(path)
            if witness and witness != sha:
                filtered = git(root, "cat-file", "--filters", f"{ref}:{path}", optional=True)
                if filtered is not None and digest(filtered) == witness:
                    sha = witness
        else:
            sha = file_identity(root, path)
            if sha is None:
                continue
        files[path] = sha
    return files


CONSUMER_RUNTIME_RECEIPT = "consumer-runtime.json"


def consumer_runtime_identity(entry):
    return {"sha256": entry["sha256"], "change": entry.get("change")} if entry else None


def apply_consumer_runtime_snapshot(root, p, name, acceptance, scopes, files, covered):
    record, revision, _ = acceptance
    declared = record["plan"]["continuity"]
    if not any(under(path, anchor) or under(anchor, path) for path in scopes for anchor in declared):
        return
    archived = record.get("runtime_files")
    if archived is None and revision:
        directory = continuity_archive_dirs(root, p, name)[0]
        plan = (directory / record["archived_plan"]).relative_to(root).as_posix()
        if git_file(root, revision, plan) is not None:
            archived = consumer_runtime_files(root, p, declared, ref=revision)
    if archived is None:
        return
    for path in registered_consumer_paths(files, declared) | registered_consumer_paths(archived, scopes):
        sha = archived.get(path)
        if path in files or registered_consumer_paths((path,), covered):
            prior = files.get(path, {"sha256": None})
            if prior is None or prior["sha256"] != sha:
                # A snapshot cannot replace an earlier accepted runtime version.
                files[path] = None
        else:
            files[path] = {"sha256": sha, "change": name}
    covered.update(declared)


def runtime_receipt_record(raw):
    try:
        value = json.loads(raw) if raw else {}
    except (ValueError, UnicodeError):
        return {}
    record = value.get("record") if isinstance(value, dict) else None
    if (isinstance(record, dict) and record.get("schema_version") == 1
            and isinstance(record.get("inputs"), dict) and value.get("sha256") == digest(dump(record).encode())):
        return record
    return {}


def runtime_scope_identity(metadata):
    return {"scope": metadata["scope"], "scope_source": metadata.get("scope_source", "declared"),
            "scope_exclusions": metadata.get("scope_exclusions") or []}


def runtime_archive_scope(root, archive, ref, proposal, claim):
    raw = git_file(root, ref, archive + "/ark.json")
    if raw:
        return json.loads(raw), None
    return archived_native_scope(root, safe(root, archive), proposal, ref, claim)


def replay_consumer_runtime(root, p, proposal_path, ref, owner, scopes, files, covered, published):
    archive = PurePosixPath(proposal_path).parent.as_posix()
    proposal = git_file(root, ref, proposal_path)
    receipt_path = f"{archive}/{CONSUMER_RUNTIME_RECEIPT}"
    receipt = git_file(root, ref, receipt_path)
    record = runtime_receipt_record(receipt)
    declared = record.get("inputs", {})
    raw = git_file(root, ref, ".ai/established.json")
    ledger = json.loads(raw).get("consumer_inputs", {}) if raw else {}
    owned = {path for path in registered_consumer_paths(ledger, scopes) if ledger[path].get("change") == owner}
    claims = registered_consumer_paths(declared, scopes)
    metadata, binding = runtime_archive_scope(root, archive, ref, proposal, record)
    scoped = scoped_runtime_inventory(metadata, scopes) if metadata else ()
    expected = {path: row["sha256"] for path, row in files.items() if row and row["sha256"] is not None}
    expected.update({path: entry["sha256"] for path, entry in declared.items()
                     if isinstance(entry, dict) and entry.get("sha256")})
    visible = consumer_runtime_files(root, p, scoped, ref=ref, expected=expected,
                                     exclusions=metadata.get("scope_exclusions", ()) if metadata else ()) or {}
    before = known_consumer_input_hashes(visible, files, covered)
    modified = {path for path in before if metadata and change_includes_path(metadata, path)
                and before[path] != visible.get(path)}
    witness = safe(root, receipt_path)
    valid_receipt = (metadata and record.get("change") == owner and record.get("proposal_sha256") == digest(proposal)
                     and ("scope" not in record or record["scope"] == runtime_scope_identity(metadata))
                     and ("scope_acceptance_sha256" not in record or
                          (binding and binding == record["scope_acceptance_sha256"]))
                     and witness.is_file() and witness.read_bytes() == receipt)
    for path in owned | claims | modified:
        entry = ledger.get(path)
        prior = files.get(path)
        if (valid_receipt and path in modified and path in owned and path in claims
                and entry == declared[path] == local_accepted_file(visible.get(path), owner, prior)):
            files[path] = consumer_runtime_identity(entry)
            published[path] = entry
        else:
            files[path] = None
            published.pop(path, None)


def consumer_runtime_authority(root, p, change, scopes, accepted, verified, *, published=None):
    """Recover only scoped, ordered runtime acceptances with verified provenance."""
    files, covered = {}, set()
    if published is None:
        published = {}
    pending = {name: row for name, row in accepted.items() if name in verified and name != change}

    source = governance_source(root)
    local = local_governance(root) if source == "local" else None
    if source == "git":
        archives = recorded_paths(root, p["paths"]["changes"] + "/archive/*/proposal.md")
        for proposal, ref in archives.items():
            owner = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", PurePosixPath(proposal).parent.name)
            if owner == change:
                continue
            replay_consumer_runtime(root, p, proposal, ref, owner, scopes, files, covered, published)
            if owner in pending:
                apply_consumer_runtime_snapshot(root, p, owner, pending.pop(owner), scopes, files, covered)
    for name, row in pending.items():
        apply_consumer_runtime_snapshot(root, p, name, row, scopes, files, covered)

    if local:
        covered.update(scopes)  # The original local inventory also proves absent paths.
        native_archives = {re.sub(r"^\d{4}-\d{2}-\d{2}-", "", directory.name)
                           for directory in change_directories(root, p, archived=True) if change_is_archived(root, p, directory)}
        for path in registered_consumer_paths(local["files"], scopes):
            entry = local_file_record(local["files"][path])
            if entry.get("change") and (entry["change"] == change or entry["change"] not in native_archives):
                entry = entry.get("previous")
            if entry and "sha256" in entry and (not entry.get("change") or entry["change"] in native_archives):
                files[path] = consumer_runtime_identity(entry)
                if entry.get("change"):
                    dirs = continuity_archive_dirs(root, p, entry["change"])
                    witness = dirs[0] / CONSUMER_RUNTIME_RECEIPT if len(dirs) == 1 else None
                    if witness and witness.is_file():
                        raw = witness.read_bytes()
                        record = runtime_receipt_record(raw)
                        claimed = record.get("inputs", {}).get(path)
                        if claimed is not None:
                            proposal = (dirs[0] / "proposal.md").read_bytes()
                            scope, binding = native_scope_acceptance(root, dirs[0], proposal, delivery=record)
                            if (record.get("change") == entry["change"] and record.get("proposal_sha256") == digest(proposal)
                                    and ("scope_acceptance_sha256" not in record or
                                         (binding and binding == record["scope_acceptance_sha256"]
                                          and runtime_scope_identity(scope) == record.get("scope")))
                                    and claimed == local_accepted_file(entry["sha256"], entry["change"],
                                                                      consumer_runtime_identity(entry.get("previous")))):
                                published[path] = claimed
                            else:
                                files[path] = None
    return files, covered


def known_consumer_input_hashes(paths, files, covered):
    absent = registered_consumer_paths(set(paths) - files.keys(), covered)
    return dict.fromkeys(absent) | {path: entry["sha256"] for path, entry in files.items() if entry is not None}


def scoped_runtime_inventory(metadata, registered):
    """Intersect established runtime coverage with the effective Change scope."""
    declared = {path.rstrip("/") for path in metadata["scope"]}
    return ({path for path in declared if any(under(path, scope) for scope in registered)}
            | {scope for scope in registered if any(under(scope, path) for path in declared)})


def consumer_ready_boundary(root, p, directory, metadata):
    """Use a witnessed ready revision as an independent Git rename comparison."""
    evidence = read_change_baseline_anchor(root, directory)
    anchor, _, record = evidence
    if not anchor or not applicable_baseline_anchor(metadata, behavior_signature(root, p, metadata["id"]), *evidence):
        return None
    ref, _ = change_baseline_origin(root, p, directory, metadata, evidence=evidence)
    sources = accepted_anchor_sources(metadata, record)
    if ref and sources and sources == established_behavior(root, p, metadata, metadata["id"], ref, anchored_sources=sources):
        return ref
    return None


def consumer_scope_renames(root, p, metadata, delta, registered, accepted, verified, known_pairs):
    if not delta or governance_source(root) != "git":
        return set()
    change = metadata["id"]
    directory, _ = change_at(root, p, change)
    archives = recorded_paths(root, p["paths"]["changes"] + "/archive/*/proposal.md")
    refs = {re.sub(r"^\d{4}-\d{2}-\d{2}-", "", PurePosixPath(path).parent.name): ref for path, ref in archives.items()}
    relevant, _ = consumer_runtime_authority(root, p, change, delta, accepted, verified)
    boundaries = dict.fromkeys([change_history_ref(root, p, directory, change),
                                consumer_ready_boundary(root, p, directory, metadata),
                                next(reversed(refs.values()), None),
                                *(refs.get(row["change"]) for row in relevant.values() if row)])
    pairs = set()
    for ref in filter(None, boundaries):
        for pair in changed_diff(root, comparison=ref)[1]:
            origin, target = pair
            if pair in known_pairs or pair in pairs or not delta.intersection(pair):
                continue
            if file_identity(root, origin) is not None or file_identity(root, target) is None:
                continue
            managed = registered_consumer_paths(pair, registered)
            before, covered = consumer_runtime_authority(root, p, change, managed, accepted, verified)
            expected = known_consumer_input_hashes(managed, before, covered)
            # Require the Git comparison to agree with the currently accepted
            # managed endpoints. Earlier, already accepted moves stay historical.
            git_before = consumer_runtime_files(root, p, managed, ref=ref, expected=expected)
            if git_before is not None and all(path in expected and git_before.get(path) == expected[path]
                                              for path in managed):
                pairs.add(pair)
    return pairs


def delivery_consumer_diff(root, p, changes, diff, accepted):
    """Find actual managed changes and retain Git-confirmed linked endpoints."""
    paths, renames = set(diff[0]), set(diff[1])
    ledger = read_json(safe(root, ".ai/established.json"), {})
    files = ledger.get("consumer_inputs", {})
    registered = accepted_runtime_scopes(accepted)
    if not (files or registered):
        return diff
    verified = None
    for metadata in changes:
        change = metadata["id"]
        owned = {path for path, entry in files.items() if entry.get("change") == change
                 and change_includes_path(metadata, path)}
        scopes = {scope for scope in scoped_runtime_inventory(metadata, registered)
                  if change_includes_path(metadata, scope)} | owned
        if not scopes:
            continue
        if verified is None:
            _, verified = continuity_global_findings(root, p, (), accepted)
        prior, covered = consumer_runtime_authority(root, p, change, scopes, accepted, verified)
        working = consumer_runtime_files(root, p, scopes, exclusions=metadata.get("scope_exclusions", ()))
        original = known_consumer_input_hashes(working.keys() | owned, prior, covered)
        delta = {path for path in original.keys() | owned if change_includes_path(metadata, path)
                 and (path not in original or working.get(path) != original[path])}
        paths.update(delta)
        recovered = consumer_scope_renames(root, p, metadata, delta, registered, accepted, verified, renames)
        renames.update(recovered)
        paths.update(path for pair in recovered for path in pair)
    return sorted(paths), sorted(renames)


def consumer_rename_findings(metadata, renames, scopes):
    outside = {path for pair in renames if registered_consumer_paths(pair, scopes)
               and any(change_includes_path(metadata, endpoint) for endpoint in pair)
               for path in pair if not change_includes_path(metadata, path)}
    return ([{"status": "FAIL", "code": "scope", "message":
              f"Managed runtime rename crosses the declared Change scope: {sorted(outside)}"}] if outside else [])


def consumer_enrollment_files(root, p, metadata, declared, ref, accepted, verified):
    """Seal enrolled inputs without attributing another scope's working edits."""
    authority, covered = consumer_runtime_authority(root, p, metadata["id"], declared, accepted, verified)
    original = consumer_runtime_files(root, p, declared, ref=ref or "HEAD") or {}
    for path in registered_consumer_paths(original, covered):
        del original[path]
    original.update({path: row["sha256"] for path, row in authority.items() if row and row["sha256"] is not None})
    working = consumer_runtime_files(root, p, declared)
    return {path: sha for path in sorted(original.keys() | working.keys())
            if (sha := (working if change_includes_path(metadata, path) else original).get(path)) is not None}


def consumer_transition_baseline(root, p, change, transitions, accepted, verified, explicit_ref):
    if not transitions:
        return None
    source = governance_source(root)
    if source == "shallow" or source == "local" and local_governance(root) is None:
        return None
    scopes = sorted({path for row in transitions for path in row["coverage"]})
    runtime, covered = consumer_runtime_authority(root, p, change, scopes, accepted, verified)
    if None in runtime.values() or not all(any(under(scope, anchor) for anchor in covered) for scope in scopes):
        return None
    inputs, checks = {}, {}
    for row in transitions:
        for path, sha in row["original_inputs"].items():
            if (path in inputs and inputs[path] != sha) or (path in runtime and runtime[path]["sha256"] != sha):
                return None
            inputs[path] = sha
        checks.update(row["original_checks"])
    if explicit_ref:
        expected = {path: row["sha256"] for path, row in runtime.items() if row["sha256"] is not None}
        if consumer_runtime_files(root, p, scopes, ref=explicit_ref, expected=expected) != expected:
            return None
        if consumer_runtime_files(root, p, inputs, ref=explicit_ref, expected=inputs) != inputs:
            return None
        try:
            original_checks = {row["name"]: row for row in json.loads(git_file(root, explicit_ref, POLICY))["checks"]
                               if row["name"] in checks}
        except (TypeError, ValueError, KeyError):
            return None
        if checks != original_checks:
            return None
    return {"source": source, "coverage": scopes, "runtime": runtime, "observation_inputs": inputs}


def consumer_original_worktree_matches(root, p, baseline):
    expected = {path: row["sha256"] for path, row in baseline["runtime"].items() if row["sha256"] is not None}
    return (consumer_runtime_files(root, p, baseline["coverage"]) == expected
            and all(file_identity(root, path) == sha for path, sha in baseline["observation_inputs"].items()))


def consumer_original_checks(transitions):
    checks = {}
    for row in transitions:
        for check, cases in row["observations"].items():
            checks.setdefault(check, set()).update(cases)
    return checks


def original_observation_identity(metadata, transitions):
    return {"change": metadata["id"], "scope": continuity_scope_identity(metadata), "transitions": transitions}


def consumer_original_receipt(root, directory, metadata, transitions, baseline):
    if not transitions or baseline is None:
        return None
    try:
        path = safe(root, (directory / CONSUMER_ORIGINAL).relative_to(root).as_posix())
        raw = path.read_bytes()
        wrapper = json.loads(raw)
        proof = wrapper["proof"]
        run_id = proof["run_id"]
        if (wrapper["sha256"] != digest(dump(proof).encode())
                or proof["schema_version"] != 2 or proof["phase"] != "ready" or proof["baseline"] != baseline
                or proof["identity"] != original_observation_identity(metadata, transitions)
                or not re.fullmatch(r"[0-9]{8}T[0-9]{6}-[a-f0-9]{8}", run_id)
                or not re.fullmatch(r"[a-f0-9]{64}", proof["fingerprint"])):
            return None
        proofs = {row["check"]: row for row in proof["checks"]}
        expected = consumer_original_checks(transitions)
        if len(proofs) != len(proof["checks"]) or proofs.keys() != expected.keys():
            return None
        for name, cases in expected.items():
            row = proofs[name]
            if row["cases"] != sorted(cases) or not re.fullmatch(r"[0-9a-f]{64}", row["sha256"]):
                return None
            verified_observation_cases(base64.b64decode(row["raw_base64"], validate=True),
                                       row["format"], run_id, row["sha256"], cases)
        return digest(raw)
    except (OSError, KitError, ET.ParseError, ValueError, TypeError, KeyError):
        return None


def consumer_original_refresh(root, directory, metadata, transitions, baseline):
    """Advance a draft's matching anchor only after its accepted runtime has advanced."""
    if baseline is None:
        return False
    try:
        path = safe(root, (directory / CONSUMER_ORIGINAL).relative_to(root).as_posix())
        proof = read_json(path, {}).get("proof", {})
        anchor = read_json(directory / "baseline-anchor.json", {})
        previous = proof.get("baseline")
        return (previous is not None and previous != baseline and proof["run_id"] == anchor.get("run_id")
                and bool(consumer_original_receipt(root, directory, metadata, transitions, previous)))
    except (OSError, KitError, KeyError, TypeError, AttributeError):
        return False


def consumer_original_write(root, directory, metadata, original, transitions, baseline, result):
    expected = consumer_original_checks(transitions)
    checks = consumer_observation_proofs(root, expected, result, include_raw=True)
    if not consumer_original_receipt(root, directory, metadata, transitions, baseline):
        proof = {"schema_version": 2, "phase": "ready", "identity": original_observation_identity(metadata, transitions),
                 "baseline": baseline,
                 "source_ref": original or result["source_ref"], "run_id": result["run_id"],
                 "fingerprint": result["fingerprint"], "checks": checks}
        return {(directory / CONSUMER_ORIGINAL).relative_to(root).as_posix():
                dump({"proof": proof, "sha256": digest(dump(proof).encode())})}
    return {}


def consumer_acceptance_writes(root, p, directory, enrollment, result, observations, scope_binding):
    if enrollment is None:
        return {}
    change = enrollment["change"]
    relative = f"{CONSUMER_RECEIPTS}/{change}.json"
    path = safe(root, relative)
    if continuity_archive_dirs(root, p, change) or any(
            re.sub(r"^\d{4}-\d{2}-\d{2}-", "", PurePosixPath(item).parent.name) == change
            for item in recorded_paths(root, p["paths"]["changes"] + "/archive/*/proposal.md")):
        raise KitError("This Change already has an archived consumer acceptance; use a follow-up Change")
    previous = read_consumer_receipt(path.read_bytes()) if path.is_file() else {}
    sequence = previous.get("sequence")
    if sequence is None:
        sequence = max((old.get("sequence", 0) for old, _, _ in stored_consumer_acceptances(root).values()), default=0) + 1
    delivery = {"run_id": result["run_id"], "fingerprint": result["fingerprint"], "observations": observations}
    if scope_binding:
        delivery["scope_acceptance_sha256"] = scope_binding
    if result.get("consumer_original_sha256"):
        delivery["original_observations_sha256"] = result["consumer_original_sha256"]
    record = {**enrollment, "sequence": sequence, "delivery": delivery}
    writes = {relative: dump({"record": record, "sha256": digest(dump(record).encode())})}
    if enrollment["archived_plan"] == "consumer-plan.json":
        snapshot = directory / "consumer-plan.json"
        raw = behavior_plan_file(root, p, change).read_bytes()
        if digest(raw) != enrollment["plan_sha256"]:
            raise KitError("The effective consumer plan changed after verification")
        writes[snapshot.relative_to(root).as_posix()] = raw
    return writes
def document_policy_bindings(policy, root=None):
    require_policy_schema(policy)
    if not isinstance(policy.get("checks"), list):
        raise KitError("Cannot read the comparison policy's checks")
    bindings = {}
    for check in policy["checks"]:
        if not isinstance(check, dict) or not isinstance(check.get("name"), str) or check["name"] in bindings:
            raise KitError("Cannot identify the comparison policy's unique check names")
        bindings[check["name"]] = (check, document_check_paths(check, root))
    return bindings


def document_worktree_top(root):
    inside = git(root, "rev-parse", "--show-toplevel", optional=True)
    return Path(os.fsdecode(inside.removesuffix(b"\n"))).resolve() if inside else None


def document_worktree(root):
    return document_worktree_top(root) == root


def document_comparison(root, base):
    args = ("merge-base", base, "HEAD") if base else ("rev-parse", "--verify", "HEAD^{commit}")
    revision = git(root, *args, optional=True)
    return revision.decode().strip() if revision else None


def document_policy_json(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise KitError(f"Ambiguous duplicate policy key: {key}")
            result[key] = value
        return result

    return json.loads(raw, object_pairs_hook=unique)


def document_policy_git_copies(root, comparison_for_head=None):
    """Read this project's policy blobs from the containing worktree."""
    root = root.resolve()
    top = document_worktree_top(root)
    if top is None:
        markers = (parent / ".git" for parent in root.parents)
        # An empty directory above the project can be a sandbox placeholder.
        # A pointer or any actual metadata still requires a readable Git view.
        if os.path.lexists(root / ".git") or any(
                marker.is_symlink() or os.path.lexists(marker) and (not marker.is_dir() or any(marker.iterdir()))
                for marker in markers):
            raise KitError("Cannot read the project Git worktree")
        if comparison_for_head:
            comparison_for_head(None)
        return {}

    relative_policy = (root.relative_to(top) / POLICY).as_posix()
    index = git(top, "--literal-pathspecs", "ls-files", "--stage", "-z", "--", relative_policy)
    copies = {}
    if index:
        entries = index.rstrip(b"\0").split(b"\0")
        if len(entries) != 1:
            raise KitError("The index has conflicting policy entries")
        fields, path = entries[0].split(b"\t", 1)
        mode, blob, stage = fields.split()
        if mode not in (b"100644", b"100755") or stage != b"0" or os.fsdecode(path) != relative_policy:
            raise KitError("The index policy is not a resolved regular file")
        copies["index"] = git(top, "cat-file", "blob", blob.decode())
    head = document_comparison(top, None)
    if head is None:
        ref = git(top, "symbolic-ref", "HEAD").decode().strip()
        if git(top, "for-each-ref", "--format=%(refname)", ref).strip():
            raise KitError("Cannot read the committed policy at HEAD")
    comparison = comparison_for_head(head) if comparison_for_head else None
    for source, revision in (("HEAD", head), ("comparison", comparison if comparison != head else None)):
        if revision and (entry := git(top, "--literal-pathspecs", "ls-tree", "-z", revision, "--", relative_policy)):
            mode, kind, blob = entry.split(b"\t", 1)[0].split()
            if mode not in (b"100644", b"100755") or kind != b"blob":
                raise KitError(f"The {source} policy is not a regular file")
            copies[source] = git(top, "cat-file", "blob", blob.decode())
    return copies


def document_checks_bound_to_path(root, policy, path, *, comparison_for_head=None):
    """Protect the same exact registered paths used by document_check_inputs."""
    try:
        live = safe(root, POLICY).read_bytes()
        if document_policy_json(live) != policy:
            raise KitError("The working policy changed while reading its registrations")
        copies = {"worktree": live, **document_policy_git_copies(root, comparison_for_head)}
        names = set()
        for source, raw in copies.items():
            try:
                bindings = document_policy_bindings(document_policy_json(raw))
                names.update(name for name, (_, paths) in bindings.items() if path in paths)
            except (KitError, TypeError, ValueError) as exc:
                raise KitError(f"Invalid {source} policy: {exc}") from exc
        return sorted(names)
    except (KitError, OSError, ValueError) as exc:
        raise KitError(f"Cannot verify document check inputs for capability-index host {path}: {exc}") from exc


def document_binding_equal(old, current):
    return old[1] == current[1] and {k: v for k, v in old[0].items() if k != "also_on_paths"} == {
        k: v for k, v in current[0].items() if k != "also_on_paths"}


def document_file_state(root, relative):
    path = safe(root, relative)
    if path.is_file():
        return {"sha256": digest(path.read_bytes()), "executable": bool(path.stat().st_mode & 0o111)}
    if path.exists():
        raise KitError(f"Expected a document check input file: {relative}")
    return None


def document_index_divergence(root, files, staged):
    attributes = {(parent / ".gitattributes").as_posix() for path in files for parent in PurePosixPath(path).parents}
    if not staged.intersection(files.keys() | attributes):
        return []
    differences = set()
    with tempfile.TemporaryDirectory(prefix="ark-index-proof-") as temporary:
        snapshot = StagedCheckoutTree(root, Path(temporary), files.keys() | attributes)
        with snapshot.read_inputs():
            for path in attributes:
                mode, blob = snapshot.entries.get(path, (None, None))
                live = safe(root, path)
                if mode not in snapshot.regular | {None} or (mode is None) != (not live.exists()):
                    differences.add(path)
                elif mode is not None and (not live.is_file() or snapshot.raw_blob(blob).replace(b"\r\n", b"\n")
                                           != live.read_bytes().replace(b"\r\n", b"\n")):
                    differences.add(path)
            if differences:
                return sorted(differences)
            # A live filter can affect Git's path discovery. Built-in machine
            # conversions are irrelevant if the isolated output matches the bytes read.
            raw = git(root, "check-attr", "-z", "filter", "--", *sorted(files)).split(b"\0")
            filters = {os.fsdecode(name) for name, value in zip(raw[::3], raw[2::3])
                       if value not in {b"unset", b"unspecified"}}
            for path, state in files.items():
                mode, blob = snapshot.entries.get(path, (None, None))
                if mode is None and state is None:
                    continue
                if mode not in snapshot.regular or state is None or path in filters:
                    differences.add(path)
                    continue
                try:
                    checkout = snapshot.checkout_bytes(path, blob)
                except LegacyFingerprintUnavailable:
                    differences.add(path)
                    continue
                if {"sha256": digest(checkout), "executable": mode == b"100755"} != state:
                    differences.add(path)
    return sorted(differences)


def document_check_inputs(root, check, paths, comparison, staged, known_files):
    command_paths = consumer_command_inputs(root, check, resolve_aliases=True)[0]
    command_paths |= direct_command_inputs(root, check, resolve_aliases=True, known_files=known_files)
    command_paths |= direct_command_inputs(root, check, known_files=known_files)
    executable = check["argv"][0]
    if executable != "{python}" and "/" not in executable and "\\" not in executable:
        cwd = root / check.get("cwd", ".")
        search = os.pathsep.join(str(cwd / part) for part in os.get_exec_path())
        if found := shutil.which(executable, path=search):
            target = Path(found).resolve()
            if target.is_relative_to(root):
                command_paths.add(target.relative_to(root).as_posix())
    inputs = {path: document_file_state(root, path) for path in sorted(paths | command_paths | {POLICY})}
    return {"comparison": comparison, "candidate": native_scope_revision(root), "check": check, "files": inputs,
            "index_divergent_paths": document_index_divergence(root, inputs, staged)}


class DocumentChecks:
    """One local invocation's selection, registration authority and executed evidence."""

    def __init__(self, root, p, base):
        self.root = root
        self.base = base
        self.has_worktree = document_worktree(root)
        self.comparison = document_comparison(root, base) if self.has_worktree else None
        self.diff = None
        self.final_diff = None
        self.routing = None
        self.staged = set()
        self.findings = []
        self.jobs = {}
        self.untrusted_commands = set()
        current = document_policy_bindings(p)
        adopted = any(paths for _, paths in current.values())
        if not self.comparison:
            if adopted:
                self.unavailable()
            return
        try:
            old = git(root, "show", f"{self.comparison}:{POLICY}", optional=True)
            indexed = git(root, "show", f":{POLICY}", optional=True)
            previous = document_policy_bindings(document_policy_json(old)) if old is not None else {}
            indexed_bindings = document_policy_bindings(document_policy_json(indexed)) if indexed is not None else {}
            policy_bytes = safe(root, POLICY).read_bytes()
            current_policy = document_policy_json(policy_bytes) == p
            if not adopted and not any(paths for _, paths in (*previous.values(), *indexed_bindings.values())):
                return
            self.diff = changed_diff(root, comparison=self.comparison, required=True)
            staged = git_diff_entries(root, "--cached", "--ita-invisible-in-index", "HEAD")
            self.staged = {path for _, paths in staged for path in paths}
        except (KitError, ValueError, OSError, TypeError) as exc:
            self.untrusted_commands = {name for name, (_, paths) in current.items() if paths}
            self.unavailable(str(exc))
            return
        changed, renames = self.diff
        changed = set(changed) | self.staged
        renames = set(renames) | {paths for status, paths in staged if status == "R"}
        comparison_changed = False
        for name in sorted(previous.keys() | current.keys() | indexed_bindings.keys()):
            before = previous.get(name, ({}, frozenset()))
            after = current.get(name, ({}, frozenset()))
            index = indexed_bindings.get(name, ({}, frozenset()))
            old_hits, new_hits = before[1].intersection(changed), after[1].intersection(changed)
            index_hits = index[1].intersection(changed)
            hits = old_hits | new_hits | index_hits
            if not hits:
                continue
            row = {"name": name, "required": any(check.get("required", True) for check, paths in (before, after, index) if paths),
                   "matched_paths": sorted(hits), "previous_paths": sorted(old_hits), "current_paths": sorted(new_hits),
                   "staged_paths": sorted(hits & self.staged),
                   "renames": [list(pair) for pair in sorted(renames) if hits.intersection(pair)],
                   "base": base, "comparison": self.comparison}
            signature = None
            if current_policy and before[1] and document_binding_equal(before, after):
                signature = self.snapshot(after[0], after[1])
                if signature and (signature["files"][POLICY] or {}).get("sha256") != digest(policy_bytes):
                    signature = None
                if signature and signature["index_divergent_paths"]:
                    row["index_divergent_paths"] = signature["index_divergent_paths"]
                    row["binding_reason"] = "The staged and worktree inputs differ; the index candidate has not been verified."
                    signature = None
            if signature is None:
                row.setdefault("binding_reason", "The comparison does not authorize this exact current command and path binding, or its inputs cannot be verified.")
                comparison_changed |= not document_binding_equal(before, after)
            self.jobs[name] = {"row": row, "check": after[0], "paths": after[1], "inputs": signature, "runs": []}
        if comparison_changed:
            self.untrusted_commands = {name for name, binding in current.items()
                                       if not document_binding_equal(previous.get(name, ({}, frozenset())), binding)}

    def unavailable(self, reason=None):
        self.findings.append({"status": "PENDING", "code": "document-check-comparison",
                              "message": reason or "A Git comparison is required to select and authorize document checks."})

    def snapshot(self, check, paths):
        try:
            return document_check_inputs(self.root, check, paths, self.comparison, self.staged,
                                         set(self.diff[0]) | self.staged)
        except (LegacyFingerprintUnavailable, KitError, OSError, ValueError, TypeError):
            return None

    def run(self, check, run_dir, observations=None, test_paths=None, *, reuse=False):
        job = self.jobs.get(check["name"])
        if job is None:
            if check["name"] in self.untrusted_commands:
                return {"name": check["name"], "required": check.get("required", True), "status": "PENDING",
                        "reason": "Review changes to policy commands independently of the affected document diff."}
            return run_check(self.root, check, run_dir, observations, test_paths)
        start = job["inputs"]
        if not start or self.snapshot(check, job["paths"]) != start or os.environ.get("ARK_VERIFY_ACTIVE"):
            result = {"name": check["name"], "required": job["row"]["required"], "status": "PENDING",
                      "reason": job["row"].get("binding_reason", "Cannot verify the current input binding before execution.")}
        elif reuse and job["runs"]:
            return dict(self.retained_run(job["runs"][0]), reused_run_id=job["runs"][0]["run_id"])
        else:
            result = run_check(self.root, check, run_dir, observations, test_paths)
            if self.snapshot(check, job["paths"]) != start:
                result = self.invalidate(result)
        if "executed_argv" in result:
            result["input_sha256"] = digest(dump(start).encode())
        job["runs"].append(dict(result, run_id=run_dir.name))
        return result

    @staticmethod
    def invalidate(result, reason="Declared inputs changed during local verification; rerun on the reviewed bytes."):
        return dict(result, status="FAIL" if result["status"] == "FAIL" else "PENDING",
                    binding_reason=reason)

    def retained_run(self, run, run_id=None):
        if "executed_argv" not in run:
            return run
        try:
            valid = digest(safe(self.root, run["log"]).read_bytes()) == run["log_sha256"]
        except (KitError, OSError):
            valid = False
        if not valid:
            run = self.invalidate(run, "The command's current output log could not be verified.")
        case = run.get("case_execution", {})
        if case.get("report"):
            run_id = run_id or run["run_id"]
            try:
                kind = case["format"]
                suffix = "xml" if kind == "junit" else "json"
                expected = f".ai/runtime/runs/{run_id}/{run['name']}.cases.{suffix}"
                if case["run_id"] != run_id or case["report"] != expected or not case["sha256"]:
                    raise KitError("Case report identity does not match the invocation")
                execution_cases(safe(self.root, expected), kind, run_id, expected_sha=case["sha256"])
            except (KitError, OSError, ValueError, TypeError, KeyError, ET.ParseError):
                run = self.invalidate(run, "The command's current case report could not be verified.")
                run["case_execution"] = dict(case, observed_status=case.get("observed_status", case["status"]),
                                             status="PENDING", reason=run["binding_reason"])
        return run

    def retain_checks(self, checks, run_id):
        return [self.retained_run(check, check.get("reused_run_id", run_id)) if check["name"] in self.jobs else check
                for check in checks]

    def refresh_selection(self):
        if self.diff is None:
            return
        try:
            final = DocumentChecks(self.root, policy_at(self.root), self.base)
            if final.comparison == self.comparison and not final.findings:
                self.final_diff = final.diff or changed_diff(self.root, comparison=self.comparison, required=True)
        except (KitError, OSError, TypeError, ValueError) as exc:
            self.unavailable(f"Cannot recheck document selection after execution: {exc}")
            final = None
        stable_comparison = final and self.comparison == final.comparison and not final.findings
        if final and not stable_comparison:
            self.unavailable("The document comparison could not be reconfirmed after execution.")
        if stable_comparison:
            for name in final.jobs.keys() - self.jobs.keys():
                job = final.jobs[name]
                job["row"]["binding_reason"] = "The document check became applicable during verification; rerun on the resulting diff."
                job["inputs"] = None
                self.jobs[name] = job
        for name, job in self.jobs.items():
            if not job["runs"]:
                continue
            after = final.jobs.get(name) if stable_comparison else None
            row = job["row"]
            if not after or any(row[key] != after["row"][key] for key in ("matched_paths", "staged_paths", "renames")):
                row["final_matched_paths"] = after["row"]["matched_paths"] if after else []
                row["binding_reason"] = "Document diff selection changed during verification; rerun on the resulting diff."
            elif job["inputs"] != after["inputs"]:
                row["binding_reason"] = "Declared inputs changed during local verification; rerun on the reviewed bytes."
                if reason := after["row"].get("binding_reason"):
                    row["binding_reason"] += " " + reason

    def report(self, result, *, can_run):
        if self.diff is None and not (self.jobs or self.findings):
            return
        run_dir = None
        can_run = can_run and result.get("code") != "ambiguous-change" and not any(
            row.get("code") in {"archive-history", "raw-history", "untracked-behavior-change", "classification"}
            for row in result.get("changes", []))
        for job in self.jobs.values():
            if not job["runs"] and job["inputs"] and can_run:
                if run_dir is None:
                    run_dir = safe(self.root, ".ai/runtime/runs/documents-" + uuid.uuid4().hex[:12])
                    run_dir.mkdir(parents=True)
                self.run(job["check"], run_dir)
        self.refresh_selection()
        if not (self.jobs or self.findings):
            return
        rows = []
        for name in sorted(self.jobs):
            job = self.jobs[name]
            row = job["row"]
            required = row["required"]
            runs = job["runs"]
            if not runs:
                row.update(status="PENDING", reason=row.get("binding_reason", "Candidate routing blocked the document check."))
            else:
                if row.get("binding_reason"):
                    runs[:] = [self.invalidate(run, row["binding_reason"]) for run in runs]
                runs[:] = [self.retained_run(run) for run in runs]
                state = overall(runs, []) if any(run["status"] != "NOT_RUN" for run in runs) else "NOT_RUN"
                representative = next((run for run in runs if run["status"] == state), runs[0])
                row.update(representative, status=state, required=required, runs=runs)
                if job["inputs"]:
                    row["inputs"] = job["inputs"]
            if row.get("binding_reason") or any(run.get("binding_reason") for run in runs):
                self.findings.append({"status": "PENDING", "code": "document-check-binding", "check": row["name"],
                                      "message": row.get("binding_reason") or "Cannot verify the current document check binding."})
            rows.append(row)
        result.update(document_checks=rows, document_check_findings=self.findings,
                      status=overall([{"status": result["status"]}, *self.findings], rows))
        result.setdefault("executed_check_count", 0)
        if run_dir:
            atomic(run_dir / "result.json", dump({"document_checks": rows, "findings": self.findings,
                                                   "status": overall(self.findings, rows), "run_id": run_dir.name}))
# Performance protocol: project tools produce samples, the verifier decides.


def performance_registry(root, policy):
    registry = policy.get("performance_contracts", {})
    if not isinstance(registry, dict) or any(not ID.fullmatch(key) or not isinstance(path, str)
                                             for key, path in registry.items()):
        raise KitError("performance_contracts must map stable IDs to agreement paths")
    for path in registry.values():
        safe(root, path)
    return registry


def performance_collector(check):
    argv = check.get("argv", [])
    return (check.get("type", "command") == "command" and argv[:2] == ["{python}", "hack/ai/assets/performance_gate.py"]
            and len(argv) >= 3 and check.get("required", True) and not check.get("case_report"))


def performance_read(root, relative, data=None):
    path = fingerprint_file(root, relative) if data is None else safe(root, relative)
    try:
        value = json.loads(data if data is not None else path.read_bytes())
    except (OSError, ValueError) as exc:
        raise KitError(f"Cannot read performance agreement {relative}: {exc}") from exc
    if not isinstance(value, dict) or type(value.get("schema_version")) is not int or value["schema_version"] != 1:
        raise KitError(f"Unsupported performance agreement schema at {relative}; expected version 1")
    return value


def performance_text(value):
    return isinstance(value, str) and bool(value.strip())


def performance_number(value):
    return type(value) in (int, float) and abs(value) <= 1e100 and math.isfinite(value)


def performance_agreement(root, relative, data=None, *, legacy=False):
    agreement = performance_read(root, relative, data)
    metrics = agreement.get("metrics")
    if (not performance_text(agreement.get("id")) or not ID.fullmatch(agreement["id"])
            or not performance_text(agreement.get("check")) or not isinstance(metrics, dict) or not metrics):
        raise KitError(f"Performance agreement {relative} needs an ID, collector check and metrics")
    for field in ("paths", "inputs"):
        paths = agreement.get(field)
        if not isinstance(paths, list) or not paths or len(set(map(str, paths))) != len(paths):
            raise KitError(f"Performance agreement {relative} needs distinct {field}")
        for path in paths:
            if path != "." or field != "paths":
                safe(root, path)
    source = agreement.get("source")
    if not isinstance(source, dict) or not performance_text(source.get("clause")):
        raise KitError(f"Performance agreement {relative} needs source.path and source.clause")
    safe(root, source.get("path"))
    exceptions = [] if legacy else agreement.get("exceptions", [])
    if not isinstance(exceptions, list) or any(not isinstance(path, str) for path in exceptions) or len(set(exceptions)) != len(exceptions):
        raise KitError(f"Performance agreement {relative} needs distinct exception ADR paths")
    for path in exceptions:
        safe(root, path)
    conditions = agreement.get("conditions")
    if (not isinstance(conditions, dict)
            or not all(conditions.get(key) not in (None, "", [], {}) for key in ("workload", "environment", "resource_limits"))
            or type(conditions.get("warmup")) is not int or conditions["warmup"] < 0
            or not performance_number(conditions.get("window_seconds")) or conditions["window_seconds"] <= 0
            or type(conditions.get("repetitions")) is not int or conditions["repetitions"] < 1):
        raise KitError(f"Performance agreement {relative} needs workload, environment, limits, warmup, window and repetitions")
    for name, metric in metrics.items():
        if (not performance_text(name) or not isinstance(metric, dict)
                or not all(performance_text(metric.get(key)) for key in ("unit", "boundary", "denominator"))
                or metric.get("direction") not in {"lower", "higher"}
                or metric.get("aggregate") not in {"min", "max", "mean", "median", "p99"}
                or type(metric.get("required", True)) is not bool
                or any(key in metric and not performance_number(metric[key]) for key in ("absolute", "relative_max_regression_pct"))
                or metric.get("required", True) and not ({"absolute", "relative_max_regression_pct"} & metric.keys())):
            raise KitError(f"Performance metric {name} needs fixed semantics, aggregation and numeric thresholds")
    guards = agreement.get("guards")
    if (not isinstance(guards, dict) or not guards.get("behavior") or set(guards) - {"behavior", "resource", "fault"}
            or any(not isinstance(ids, list) or not ids or any(not performance_text(name) for name in ids)
                   or len(set(ids)) != len(ids) for ids in guards.values())):
        raise KitError(f"Performance agreement {relative} needs distinct behavioral and applicable resource/fault assertions")
    return agreement


def performance_policy(root, p, ref=None):
    if ref is None:
        return performance_registry(root, p)
    stored = git_file(root, ref, POLICY)
    return performance_registry(root, json.loads(stored)) if stored else {}


def performance_file(root, ref, relative):
    path = safe(root, relative)
    return git_file(root, ref, relative) if ref else path.read_bytes() if path.is_file() else None


def performance_entry(root, identity, path, raw):
    if raw is None:
        raise KitError(f"Registered performance agreement is missing: {path}")
    agreement = performance_agreement(root, path, raw)
    if identity != agreement["id"]:
        raise KitError(f"Performance agreement ID must match its registry entry {identity}")
    return path, agreement, digest(raw)


def authority_clause_present(agreement, raw):
    clause = r"(?<![\w-])" + re.escape(agreement["source"]["clause"]) + r"(?![\w-])"
    return raw is not None and bool(re.search(clause, raw.decode("utf-8")))


def performance_catalog(root, p, ref=None, *, tolerate_incomplete=False, complete=False):
    policy = p
    if ref is not None:
        raw = git_file(root, ref, POLICY)
        try:
            policy = json.loads(raw) if raw else {}
            registry = performance_registry(root, policy)
        except (KitError, AttributeError, TypeError, ValueError):
            if tolerate_incomplete:
                return {}
            raise
    else:
        registry = performance_registry(root, policy)
    catalog = {}
    for identity, path in registry.items():
        try:
            entry = performance_entry(root, identity, path, performance_file(root, ref, path))
            agreement = entry[1]
            if complete and (not authority_clause_present(agreement, performance_file(root, ref, agreement["source"]["path"]))
                             or any(performance_file(root, ref, name) is None for name in agreement["inputs"])
                             or not any(item.get("name") == agreement["check"] and performance_collector(item)
                                        for item in policy.get("checks", []))):
                continue
            catalog[identity] = entry
        except (KitError, AttributeError, OSError, TypeError, ValueError):
            if not tolerate_incomplete:
                raise
    return catalog


def stored_performance_entry(root, entry):
    path, _, sha = entry
    raw = performance_file(root, None, path)
    if raw is None or digest(raw) != sha:
        raise KitError(f"Performance agreement changed while recording local governance: {path}")
    return {"path": path, "raw": raw.decode("utf-8"), "sha256": sha}


def local_performance_catalog(root, exclude_change=None):
    known = local_governance(root)
    catalog = {}
    for identity, retained in (known["agreements"] if known else {}).items():
        if exclude_change is not None and retained.get("change") == exclude_change:
            retained = retained.get("previous")
        if retained is None:
            continue
        raw = retained["raw"].encode()
        if retained["sha256"] != digest(raw):
            raise KitError(f"Restore the retained original performance agreement: {identity}")
        catalog[identity] = performance_entry(root, identity, retained["path"], raw)
    return catalog


def performance_transition(root, p, item, incumbent, target, has_delta, ref=None):
    identity = target[1]["id"]
    reference = item.get("decision")
    if item.get("replaces") != identity or not reference or not under(reference, p["paths"]["adr"]) or not has_delta:
        return False
    decision = safe(root, reference)
    raw = git_file(root, ref, reference) if ref else decision.read_bytes() if decision.is_file() else None
    decision_text = raw.decode("utf-8") if raw is not None else ""
    marker = f"{identity} {incumbent[2]} {target[2]}"
    return ((adr_status(decision_text) or (None,))[0] == "Accepted"
            and proposal_field(decision_text, "Performance-Transition") == marker
            and not accepted_adr_findings(root, p, [reference], ref or "HEAD", candidate_ref=ref))


def archived_performance_transition(root, p, ref, incumbent, target, exclude_change):
    archive = p["paths"]["changes"] + "/archive"
    tree = git(root, "ls-tree", "-r", "--name-only", "-z", ref, "--", archive, optional=True)
    files = {path.decode() for path in (tree or b"").split(b"\0") if path}
    active = p["paths"]["changes"]
    for plan_path in sorted(files):
        if not plan_path.endswith("/behavior-plan.json"):
            continue
        folder = plan_path.rsplit("/", 1)[0]
        change = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", folder.rsplit("/", 1)[1])
        if change == exclude_change or folder + "/proposal.md" not in files:
            continue
        try:
            plan = performance_plan(json.loads(git_file(root, ref, plan_path)))
        except (KitError, AttributeError, TypeError, ValueError):
            continue
        for item in plan:
            if item.get("replaces") != target[1]["id"]:
                continue
            path = item["agreement"]
            prefix = f"{active}/{change}/"
            if path.startswith(prefix):
                path = folder + "/" + path[len(prefix):]
            raw = git_file(root, ref, path)
            has_delta = any(name.startswith(folder + "/specs/") and name.endswith(".md") for name in files)
            if raw and digest(raw) == target[2]:
                try:
                    if performance_transition(root, p, item, incumbent, target, has_delta, ref):
                        return True
                except (KitError, OSError, TypeError, ValueError):
                    continue
    return False


def accepted_performance_catalog(root, p, ref="HEAD", *, exclude_change=None):
    """Start from complete authority, then advance only through approved archives."""
    source = governance_source(root)
    if source == "local":
        return local_performance_catalog(root, exclude_change)
    if source == "shallow":
        return {}
    history = git(root, "log", "--first-parent", "--format=%H", ref, "--", POLICY, optional=True)
    paths = set()
    for revision in (history or b"").decode().splitlines():
        try:
            paths.update(performance_policy(root, p, revision).values())
        except (KitError, AttributeError, TypeError, ValueError):
            continue
    if not paths:
        return {}
    archive = p["paths"]["changes"] + "/archive"
    def revisions(tracked):
        raw = git(root, "log", "--first-parent", "--reverse", "--format=%H", ref, "--", *sorted(tracked), optional=True)
        return (raw or b"").decode().splitlines()
    tracked = {POLICY, archive, *paths}
    path_history = revisions(tracked)
    inputs = {name for rev in path_history for _, agreement, _ in performance_catalog(root, p, rev, tolerate_incomplete=True).values()
              for name in [agreement["source"]["path"], *agreement["inputs"]]}
    accepted = {}
    for revision in revisions(tracked | inputs):
        for identity, target in performance_catalog(root, p, revision, tolerate_incomplete=True, complete=True).items():
            incumbent = accepted.get(identity)
            if incumbent is None or (incumbent != target and archived_performance_transition(
                    root, p, revision, incumbent, target, exclude_change)):
                accepted[identity] = target
    return accepted


def performance_authority(root, p, comparison=None, exclude_change=None):
    accepted = accepted_performance_catalog(root, p, exclude_change=exclude_change)
    current = performance_catalog(root, p)
    visible = {}
    if governance_source(root) == "shallow":
        def history(paths):
            raw = git(root, "log", "--first-parent", "--format=%H", "HEAD", "--", *paths, optional=True)
            return (raw or b"").decode().splitlines()

        def registry(revision):
            try:
                return performance_policy(root, p, revision)
            except (KitError, AttributeError, TypeError, ValueError):
                return {}

        revisions = {rev: registry(rev) for rev in dict.fromkeys([comparison, "HEAD", *history([POLICY])]) if rev}
        paths = {path for entries in revisions.values() for path in entries.values()}
        for rev in history(sorted(paths)) if paths else ():
            if rev not in revisions:
                revisions[rev] = registry(rev)
        for revision, entries in revisions.items():
            candidates = performance_catalog(root, p, revision, tolerate_incomplete=True)
            for identity in entries:
                versions = visible.setdefault(identity, {})
                if identity in candidates:
                    row = candidates[identity]
                    versions[(row[0], row[2])] = row
    return accepted, current, visible


def performance_paths(contract):
    relative, agreement, _ = contract
    return [*agreement["paths"], *agreement["inputs"], agreement["source"]["path"], relative]


def performance_matches(contract, paths):
    return any(under(path, prefix) for prefix in performance_paths(contract) for path in paths)


def performance_versions(previous, current, visible):
    return {identity: [row for row in (previous.get(identity), current.get(identity), *visible.get(identity, {}).values()) if row]
            for identity in previous.keys() | current.keys() | visible.keys()}


def performance_obligations(authority, changed, *, declared=None, local_origin=False):
    previous, current, visible = authority
    return {identity for identity, versions in performance_versions(*authority).items()
            if (identity in visible and identity not in current
                or identity in current and identity not in previous and local_origin
                or POLICY in changed and previous.get(identity) != current.get(identity)
                or any(performance_matches(row, changed) or (declared and declared(row)) for row in versions))}


def performance_changed_paths(p, authority, changed, renames, plans=()):
    contracts = [row for versions in performance_versions(*authority).values() for row in versions]
    contracts.extend(row for catalog in plans for row in catalog.values())
    matched = {path for path in changed if not under(path, p["paths"]["changes"])
               and any(performance_matches(row, [path]) for row in contracts)}
    return matched | managed_rename_paths(matched, renames)


def scoped_performance_diff(metadata, paths, governed, candidates=None):
    selected = set(paths) | set(governed)
    if candidates is not None:
        selected &= set(candidates)
    return {path for path in selected if change_includes_path(metadata, path)}


def performance_context(root, p, directory, metadata, base, actual_diff):
    # The proposal boundary follows policy history, independently of the behavior anchor.
    boundary = change_history_ref(root, p, directory, metadata["id"])
    if base:
        explicit = git(root, "merge-base", base, "HEAD").decode().strip()
        if not boundary or git(root, "merge-base", "--is-ancestor", explicit, boundary, optional=True) is not None:
            boundary = explicit
    authority = performance_authority(root, p, boundary, metadata["id"])
    plans = planned_performance(root, p, directory, metadata["id"])
    if not (any(authority) or plans):
        return authority, set(), actual_diff[1]
    paths, renames = actual_diff
    if boundary:
        governed_paths, governed_renames = verification_diff(root, p, boundary)
        paths = set(paths) | set(governed_paths)
        renames = set(renames) | set(governed_renames)
    planned = {key: row for key, (_, row) in plans.items()}
    return authority, performance_changed_paths(p, authority, paths, renames, [planned]), renames


def performance_plan(plan):
    entries = plan.get("performance", [])
    if (not isinstance(entries, list) or any(not isinstance(item, dict) or not performance_text(item.get("agreement"))
                                             or set(item) - {"agreement", "replaces", "decision"}
                                             or bool(item.get("replaces")) != bool(item.get("decision"))
                                             or any(not performance_text(item[field]) for field in ("replaces", "decision") if field in item)
                                             for item in entries)):
        raise KitError("behavior-plan.performance requires agreement paths and optional replaces/decision pairs")
    return entries


def performance_reference(root, p, directory, change, relative):
    """Resolve inputs attached to a native Change after its directory is archived."""
    safe(root, relative)
    active = p["paths"]["changes"] + "/" + change + "/"
    if change_is_archived(root, p, directory) and relative.startswith(active):
        return (directory.relative_to(root) / relative[len(active):]).as_posix()
    return relative


def planned_performance(root, p, directory, change, *, tolerate_incomplete=False):
    result = {}
    try:
        plan = performance_plan(behavior_plan(root, p, change))
    except (KitError, OSError, TypeError, ValueError):
        if tolerate_incomplete:
            return result
        raise
    for item in plan:
        logical = item["agreement"]
        physical = performance_reference(root, p, directory, change, logical)
        try:
            agreement = performance_agreement(root, physical)
            identity = agreement["id"]
            if identity in result:
                raise KitError(f"Duplicate performance agreement {identity} in behavior plan")
            result[identity] = (item, (logical, agreement, digest(safe(root, physical).read_bytes())))
        except (KitError, OSError, TypeError, ValueError):
            if not tolerate_incomplete:
                raise
    return result


def active_performance_paths(root, p, changed):
    """Discover applicable plan scopes before the common change selector runs."""
    catalogs = []
    for directory in change_directories(root, p, archived=True):
        archive = change_is_archived(root, p, directory)
        if archive and not any(under(path, directory.relative_to(root).as_posix()) for path in changed):
            continue
        metadata = read_json(directory / "ark.json") if (directory / "ark.json").is_file() else file_change_metadata(root, p, directory)
        plans = planned_performance(root, p, directory, metadata["id"], tolerate_incomplete=True)
        if plans:
            catalogs.append({key: entry for key, (_, entry) in plans.items()})
    return catalogs


def unproven_performance(root, previous, current, visible, identities):
    source = governance_source(root)
    recovery = {"shallow": "Restore complete Git history; a visible comparison commit cannot establish prior acceptance.",
                "local": "Restore the original local governance receipt or verify an approved archive.",
                "git": "Supply a complete registered authority in the accepted history or verify its approved archive."}[source]
    return [{"status": "PENDING", "code": "performance-origin", "id": identity,
             "message": f"Trusted accepted performance agreement {identity} is missing. {recovery}"}
            for identity in sorted((set(identities) & (current.keys() | visible.keys())) - previous.keys())]


def performance_receipts(root, p, directory, change):
    """Keep first published receipts even if the active plan or live pointer is removed."""
    name = "performance-baselines.json"
    current = read_json(directory / name, {})
    paths = sorted({(directory / name).relative_to(root).as_posix(), f"{p['paths']['changes']}/{change}/{name}"})
    history = git(root, "log", "--first-parent", "--reverse", "--format=%H", "HEAD", "--", *paths, optional=True)
    published = {}
    for revision in (history or b"").decode().splitlines():
        for path in paths:
            raw = git_file(root, revision, path)
            for identity, receipt in (json.loads(raw) if raw else {}).items():
                published.setdefault(identity, receipt)
    return current, published


def performance_findings(root, p, directory, metadata, phase, changed, previous, current, visible):
    plans = planned_performance(root, p, directory, metadata["id"])
    receipts, published = performance_receipts(root, p, directory, metadata["id"])
    if not current and not previous and not visible and not plans and not receipts and not published:
        return {}, []
    findings = [{"status": "PENDING", "code": "performance-frozen-plan",
                 "message": f"Restore the original published receipt for experiment {identity}."}
                for identity, original in published.items() if receipts.get(identity) != original]
    authority = previous, current, visible
    source = governance_source(root)
    def declared(contract):
        if phase != "ready" and not (source == "local" and contract[1]["id"] not in previous):
            return False
        return (any(change_includes_path(metadata, path) for path in performance_paths(contract) if path != ".")
                or any(performance_matches(contract, [scope]) for scope in metadata["scope"] if scope != "."
                       and change_includes_path(metadata, scope)))

    obligations = performance_obligations(authority, changed, declared=declared)
    applicable = {identity: previous.get(identity) or current[identity]
                  for identity in obligations & (previous.keys() | current.keys())}
    authorized = set()
    archived_publication = set()
    archive = change_is_archived(root, p, directory)
    known = local_governance(root) if archive and source == "local" else None
    for identity, (item, target) in plans.items():
        incumbent = previous.get(identity)
        registered = current.get(identity)
        synchronized = archive and registered and registered[2] == target[2]
        publication_proved = synchronized and (source == "git" or
                              known is not None and local_archive_proof(known, metadata["id"], identity, registered))
        if synchronized and source == "local" and registered != incumbent and not publication_proved:
            findings.append({"status": "PENDING", "code": "performance-origin", "id": identity,
                             "message": f"Restore the verified active delivery receipt for archived performance agreement {identity}."})
        if incumbent is None and publication_proved and identity in receipts:
            archived_publication.add(identity)
        if incumbent and incumbent != target:
            marker = f"{identity} {incumbent[2]} {target[2]}"
            has_delta = any(f.is_file() for f in (directory / "specs").glob("**/*.md"))
            if not performance_transition(root, p, item, incumbent, target, has_delta):
                findings.append({"status": "PENDING", "code": "performance-decision",
                                 "message": f"Replacing {identity} requires a Change delta and Accepted ADR with Performance-Transition: {marker}"})
                applicable[identity] = incumbent
                continue
            if synchronized:
                authorized.add(identity)
        elif item.get("replaces") and not incumbent:
            findings.append({"status": "PENDING", "code": "performance-decision", "message": f"Original agreement for {identity} is missing."})
            continue
        applicable[identity] = target
    for identity, before in previous.items():
        after = current.get(identity)
        synchronized = identity in authorized
        if before != after and not synchronized:
            findings.append({"status": "FAIL", "code": "performance-current-policy",
                             "message": f"Keep accepted performance agreement {identity} unchanged during the Change. Put a proposed replacement in the behavior plan and sync after native archive."})
    findings.extend(unproven_performance(root, *authority, (obligations | applicable.keys()) - archived_publication))
    for identity, anchor in (receipts | published).items():
        if identity not in plans and (anchor.get("explicit") or identity not in previous and identity not in current and identity not in visible):
            findings.append({"status": "PENDING", "code": "performance-frozen-plan",
                             "message": f"Restore frozen experiment {identity} and its original agreement for this Change."})
    if applicable:
        design, _ = workflow_document(root, directory, "design.md")
        if not design.strip() or FILL in design:
            findings.append({"status": "PENDING", "code": "performance-design",
                             "message": "State workload, topology, resource ownership, and applicable isolation/rollback in the Change Design."})
    return applicable, findings


def command_input_path(path, *, resolve_aliases):
    try:
        return path.resolve() if resolve_aliases else Path(os.path.abspath(path))
    except (OSError, RuntimeError):
        return None


def command_input_operands(tokens, *, resolve_aliases):
    """Extract the literal operands used by native command input capture."""
    for index, token in enumerate(tokens):
        if index and tokens[index - 1] in {"-c", "-e", "--eval", "-m"}:
            continue
        option = token.startswith("--") or resolve_aliases and token.startswith("-") and "=" in token
        value = token.partition("=")[2] if option else token
        if not value or value.startswith(("-", "{")):
            continue
        yield value


def direct_command_inputs(root, check, start=0, *, missing_scripts=True, resolve_aliases=False, known_files=()):
    """Identify literal file arguments in the repository, including the executable itself."""
    cwd = root / check.get("cwd", ".")
    paths = set()
    for value in command_input_operands(check["argv"][start:], resolve_aliases=resolve_aliases):
        path = command_input_path(cwd / value, resolve_aliases=resolve_aliases)
        if (path is not None and path.is_relative_to(root)
                and (path.is_file() or path.relative_to(root).as_posix() in known_files
                     or missing_scripts and path.suffix.lower() in {".py", ".sh", ".js", ".rb", ".pl", ".ps1"})):
            paths.add(path.relative_to(root).as_posix())
    return paths


def performance_input_signature(root, p, directory, change, contract, check, plan):
    relative, agreement, _ = contract
    references = [relative, agreement["source"]["path"], *agreement["inputs"]]
    references += [item["decision"] for item in plan if item["agreement"] == relative and item.get("decision")]
    declared = {performance_reference(root, p, directory, change, path) for path in agreement["inputs"]}
    missing = direct_command_inputs(root, check, 2) - declared
    if missing:
        raise KitError(f"Declare directly invoked collector files in performance inputs: {sorted(missing)}")
    inputs = {}
    for path in references:
        file = safe(root, performance_reference(root, p, directory, change, path))
        inputs[path] = digest(file.read_bytes()) if file.is_file() else None
    source = performance_reference(root, p, directory, change, agreement["source"]["path"])
    if None in inputs.values() or not authority_clause_present(agreement, performance_file(root, None, source)):
        raise KitError(f"Performance agreement {agreement['id']} needs real input files and an identifiable authority clause")
    return {"inputs": inputs, "collector": check, "agreement": agreement}


def performance_binding_files(root, p, change, directory, plan, *, legacy=False):
    paths = set()
    for relative in performance_registry(root, p).values():
        agreement = performance_agreement(root, relative, legacy=legacy)
        paths.update([relative, *agreement["inputs"], agreement["source"]["path"]])
        if not legacy:
            paths.update(agreement.get("exceptions", []))
    if change:
        for item in performance_plan(plan):
            relative = performance_reference(root, p, directory, change, item["agreement"])
            agreement = performance_agreement(root, relative, legacy=legacy)
            paths.add(relative)
            paths.update(performance_reference(root, p, directory, change, value)
                         for value in [*agreement["inputs"], agreement["source"]["path"]])
            if not legacy:
                paths.update(agreement.get("exceptions", []))
            if item.get("decision"):
                paths.add(item["decision"])
    return sorted(path for path in paths if path != ".")


def performance_aggregate(values, aggregate):
    if aggregate == "p99":
        return sorted(values)[math.ceil(len(values) * 0.99) - 1]
    return {"min": min, "max": max, "mean": statistics.mean, "median": statistics.median}[aggregate](values)


def performance_parse(agreement, raw, run_id, phase):
    if (not isinstance(raw, dict) or raw.get("schema_version") != 1 or raw.get("run_id") != run_id
            or raw.get("experiment") != agreement["id"] or raw.get("phase") != phase):
        raise KitError("Measurement must come from the current collector invocation and protocol")
    if dump(raw.get("conditions")) != dump(agreement["conditions"]):
        raise KitError("Observed workload, resource limits, environment or sampling conditions differ from the agreement")
    if not isinstance(raw.get("samples"), dict) or not isinstance(raw.get("guards"), dict):
        raise KitError("Raw performance samples and guards must be objects")
    metrics, guards = {}, []
    repetitions = agreement["conditions"]["repetitions"]
    for name, metric in agreement["metrics"].items():
        series = raw["samples"].get(name)
        expected = {field: metric[field] for field in ("unit", "boundary", "denominator")}
        values = series.get("values") if isinstance(series, dict) else None
        if (not isinstance(values, list) or len(values) != repetitions or not all(performance_number(x) for x in values)
                or any(series.get(field) != value for field, value in expected.items())):
            metrics[name] = {"status": "PENDING", "reason": "Missing samples, wrong count, unit, boundary or denominator"}
        else:
            metrics[name] = {"status": "PASS", "value": performance_aggregate(values, metric["aggregate"])}
    for domain, identities in agreement["guards"].items():
        observed = raw["guards"].get(domain)
        for identity in identities:
            values = observed.get(identity) if isinstance(observed, dict) else None
            state = ("PENDING" if not isinstance(values, list) or len(values) != repetitions or any(type(x) is not bool for x in values)
                     else "PASS" if all(values) else "FAIL")
            guards.append({"domain": domain, "id": identity, "status": state})
    return metrics, guards


def performance_absolute(value, metric):
    limit = metric.get("absolute")
    lower = metric["direction"] == "lower"
    met = limit is None or (value <= limit if lower else value >= limit)
    return {"status": "PASS" if met else "FAIL", "limit": limit, "value": value}


def performance_judgment(agreement, candidate, guards, baseline=None):
    metrics = []
    for name, data in candidate.items():
        metric = agreement["metrics"][name]
        entry = {"name": name, **{field: metric[field] for field in ("unit", "boundary", "denominator", "direction", "aggregate")},
                 "required": metric.get("required", True), **data}
        original = baseline[0].get(name, {}) if baseline else {}
        if original.get("status") == "PASS" and "absolute" in metric:
            entry["baseline_absolute"] = performance_absolute(original["value"], metric)
        if data["status"] == "PASS":
            states = []
            if "absolute" in metric:
                entry["absolute"] = performance_absolute(data["value"], metric)
                states.append(entry["absolute"])
            if "relative_max_regression_pct" in metric:
                limit = metric["relative_max_regression_pct"]
                relative = {"status": "PENDING", "limit_pct": limit, "reason": "Need comparable original samples with passing baseline guards and a nonzero denominator"}
                if original.get("status") == "PASS" and original["value"] != 0 and all(guard["status"] == "PASS" for guard in baseline[1]):
                    original_value = original["value"]
                    delta = 100 * (data["value"] - original_value) / abs(original_value)
                    if metric["direction"] == "higher":
                        delta = -delta
                    if math.isfinite(delta):
                        relative = {"status": "PASS" if delta <= limit else "FAIL", "limit_pct": limit,
                                    "regression_pct": delta, "original": original_value}
                entry["relative"] = relative
                states.append(relative)
            entry["status"] = overall(states, [])
        metrics.append(entry)
    return {"metrics": metrics, "guards": guards,
            "status": overall(guards + [metric for metric in metrics if metric["required"]], [])}


def performance_original_sources(root, p, metadata, agreement, ref, anchored_sources=None):
    scope = agreement["paths"]
    experiment = {**metadata, "scope": scope, "scope_exclusions": []}
    return established_behavior(root, p, experiment, metadata["id"], ref, anchored_sources=anchored_sources)


def performance_snapshot(root, anchor, identity, change):
    raw = safe(root, anchor["snapshot"]).read_bytes()
    record = json.loads(raw)
    if (digest(raw) != anchor["sha256"] or record["experiment"] != identity or record["change"] != change
            or record["source_ref"] != anchor["source_ref"] or record["run_id"] != anchor["run_id"]
            or digest(dump(record["signature"]).encode()) != anchor["signature"]):
        raise KitError("Frozen performance evidence no longer matches its receipt")
    return record


def freeze_performance(p, result, record, explicit):
    content = dump(record)
    sha = digest(content.encode())
    path = evidence_root(p) + "/performance/" + sha + ".json"
    receipt = {"snapshot": path, "sha256": sha, "run_id": record["run_id"], "source_ref": record["source_ref"]}
    result["protocol" if record.get("raw") is None else "baseline"] = receipt
    return result, (path, content, {**receipt, "signature": result["signature"], "explicit": explicit})


def performance_original_values(root, p, metadata, agreement, record, source_ref, trusted, environment):
    if (not trusted or record["source_ref"] != source_ref
            or record["source_files"] != performance_original_sources(root, p, metadata, agreement, source_ref, record["source_files"])
            or record["collector"]["environment"] != environment
            or digest(record["raw"].encode()) != record["raw_sha256"]):
        raise KitError("Original evidence, environment or fingerprint no longer matches")
    return performance_parse(agreement, json.loads(record["raw"]), record["run_id"], "baseline")


def performance_run(root, p, directory, metadata, contract, phase, refs, fingerprint_before, run_dir, selected, findings):
    relative, agreement, _ = contract
    identity = agreement["id"]
    result = {"id": identity, "agreement": relative, "source": agreement["source"], "schema_version": 1}
    unproven = next((item for item in findings if item["code"] == "performance-origin" and item.get("id") == identity), None)
    if unproven:
        return {**result, "status": "PENDING", "reason": unproven["message"]}, None
    compare = any("relative_max_regression_pct" in metric for metric in agreement["metrics"].values())
    check = next((check for check in p["checks"] if check["name"] == agreement["check"]), None)
    required_phases = {"ready", "delivery"} if compare else {"delivery"}
    if check is None or not performance_collector(check) or not required_phases.issubset(check.get("phases", ["ready", "delivery"])):
        return {**result, "status": "PENDING", "reason": "Register a required protocol-1 collector in policy.checks for this phase"}, None
    plan = performance_plan(behavior_plan(root, p, metadata["id"]))
    try:
        signature = performance_input_signature(root, p, directory, metadata["id"], contract, check, plan)
    except KitError as exc:
        return {**result, "status": "PENDING", "reason": str(exc)}, None
    explicit = any(item["agreement"] == relative for item in plan)
    signature_sha = digest(dump(signature).encode())
    result.update(signature=signature_sha, input_sha256=signature["inputs"])
    anchor = read_json(directory / "performance-baselines.json", {}).get(identity, {})
    original_record = None
    try:
        if anchor:
            original_record = performance_snapshot(root, anchor, identity, metadata["id"])
            if original_record["signature"] != signature:
                raise KitError("Frozen agreement or collector inputs have a different fingerprint")
        elif phase == "delivery" and (explicit or compare):
            raise KitError("No original snapshot recorded. Run ready on the confirmed original to freeze the agreement.")
    except (KeyError, TypeError, KitError, OSError, ValueError) as exc:
        return {**result, "status": "PENDING", "baseline_gap": str(exc),
                "reason": "Restore the frozen protocol and inputs, or establish a new version on the original."}, None
    if selected and check["name"] not in selected:
        return {**result, "status": "NOT_RUN", "reason": "Required performance collector was not selected"}, None
    _, original_ref, trusted = refs
    source_ref = original_ref or (git(root, "rev-parse", "HEAD", optional=True) or b"").decode().strip() or None
    frozen = {"schema_version": 1, "change": metadata["id"], "experiment": identity, "signature": signature,
              "source_ref": source_ref, "ready_fingerprint": fingerprint_before, "run_id": run_dir.name}
    if phase == "ready":
        if not trusted or any(f["code"] in {"baseline-late", "baseline-origin", "baseline-anchored"} for f in findings):
            return {**result, "status": "PENDING", "reason": "Restore the confirmed pre-change source to freeze the performance agreement"}, None
        if anchor and anchor["source_ref"] != source_ref:
            return {**result, "status": "PENDING", "reason": "This agreement already has evidence from a different original"}, None
        if not compare:
            result.update(status="PASS", reason="Candidate-only absolute agreement; no original measurement required")
            if not explicit or anchor:
                return result, None
            return freeze_performance(p, result, frozen, explicit)
        sources = performance_original_sources(root, p, metadata, agreement, source_ref)
        current = scoped_sources(root, p, agreement["paths"])
        expanded_scope = {**metadata, "scope": agreement["paths"], "scope_exclusions": []}
        accepted = latest_accepted_sources(root, p, expanded_scope)
        if (not sources or current != sources
                or any(sources.get(path) != sha for path, sha in accepted.items())):
            return {**result, "status": "PENDING", "reason": "Original affected source paths differ or cannot be established"}, None
    side = "baseline" if phase == "ready" else "candidate"
    output = run_dir / f"performance-{identity}.json"
    collector_dir = run_dir / f"collector-{identity}"
    collector_dir.mkdir()
    observation = run_check(root, check, collector_dir, execution_env={"ARK_PERFORMANCE_PROTOCOL": "1", "ARK_PERFORMANCE_REPORT": str(output),
                                                                          "ARK_PERFORMANCE_PHASE": side, "ARK_PERFORMANCE_ID": identity,
                                                                          "ARK_RUN_ID": run_dir.name})
    result["collector"] = observation
    if observation["status"] != "PASS":
        return {**result, "status": observation["status"], "reason": "Performance collector did not pass"}, None
    try:
        if output.stat().st_size > 32 * 1024 * 1024:
            raise KitError("Performance collector exceeds the raw evidence limit")
        raw_bytes = safe(root, output.relative_to(root).as_posix()).read_bytes()
        result["raw"] = {"path": output.relative_to(root).as_posix(), "sha256": digest(raw_bytes), "run_id": run_dir.name}
        raw = json.loads(raw_bytes)
        values, guards = performance_parse(agreement, raw, run_dir.name, side)
    except (KitError, OSError, ValueError) as exc:
        return {**result, "status": "PENDING", "reason": str(exc)}, None
    if phase == "ready":
        judgment = performance_judgment(agreement, values, guards)
        # Baseline can already violate the limit. Preserve that fact independently of evidence validity.
        for entry in judgment["metrics"]:
            if "absolute" in entry:
                entry["baseline_absolute"] = entry.pop("absolute")
            entry.pop("relative", None)
            entry["status"] = values[entry["name"]]["status"]
        result.update(judgment, status=overall(guards + [entry for entry in judgment["metrics"] if entry["required"]], []))
        if result["status"] != "PASS" or anchor:
            return result, None
        frozen.update(source_files=sources, collector=observation,
                      collector_log=safe(root, observation["log"]).read_text(encoding="utf-8", errors="replace"),
                      raw=raw_bytes.decode("utf-8"), raw_sha256=digest(raw_bytes))
        return freeze_performance(p, result, frozen, explicit)
    baseline = None
    if compare:
        try:
            baseline = performance_original_values(root, p, metadata, agreement, original_record, source_ref,
                                                   trusted, observation["environment"])
            result["baseline"] = {key: anchor[key] for key in ("snapshot", "sha256", "run_id", "source_ref")}
        except (KeyError, TypeError, KitError, OSError, ValueError) as exc:
            result["baseline_gap"] = f"Restore comparable original evidence. {exc}"
    elif anchor:
        result["protocol"] = {key: anchor[key] for key in ("snapshot", "sha256", "run_id", "source_ref")}
    result.update(performance_judgment(agreement, values, guards, baseline))
    return result, None


def performance_exceptions(root, p, metadata, contract, changed, renames=()):
    """Report time-limited operational decisions without changing the measured gate."""
    agreement = contract[1]
    matched = {path for path in changed if performance_matches(contract, [path])}
    admitted = set(changed)
    matched.update(path for pair in renames if admitted.intersection(pair) and performance_matches(contract, pair)
                   for path in pair)
    affected = sorted(matched | managed_rename_paths(matched, renames))
    checked = datetime.now(timezone.utc)
    decisions = []
    for relative in agreement.get("exceptions", []):
        path = safe(root, relative)
        row = {"adr": relative, "status": "INVALID", "evaluated_at": checked.isoformat()}
        decisions.append(row)
        if not under(relative, p["paths"]["adr"]) or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
            identity, metric, change = proposal_field(text, "Performance-Exception").split()
            expiry = proposal_field(text, "Expires")
            deadline = datetime.strptime(expiry, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            scope = [part.strip().strip("`") for part in proposal_field(text, "Exception-Scope").split(",")]
            recovery = proposal_field(text, "Recovery")
            for value in scope:
                safe(root, value)
        except (KitError, ValueError, OSError):
            continue
        if (identity != agreement["id"] or metric not in agreement["metrics"] or not ID.fullmatch(change) or not recovery
                or (adr_status(text) or (None,))[0] != "Accepted" or accepted_adr_findings(root, p, [relative])):
            continue
        if metadata["id"] != change:
            status = "OUTSIDE_CHANGE"
        elif not affected or not all(any(under(file, prefix) for prefix in scope) for file in affected):
            status = "OUTSIDE_SCOPE"
        else:
            status = "EXPIRED" if checked >= deadline else "APPLICABLE"
        row.update(status=status, change=change, metric=metric, expires=expiry, scope=scope,
                   expired=checked >= deadline, matched_paths=affected, recovery=recovery)
    return decisions


def verify_performance(root, p, directory, metadata, phase, refs, changed, catalogs, fingerprint_before,
                       run_dir, selected, findings, renames=()):
    contracts, issues = performance_findings(root, p, directory, metadata, phase, changed, *catalogs)
    findings.extend(issues)
    performance, snapshots = [], []
    for _, contract in sorted(contracts.items()):
        row, snapshot = performance_run(root, p, directory, metadata, contract, phase, refs,
                                        fingerprint_before, run_dir, selected, findings)
        if phase == "delivery" and contract[1].get("exceptions"):
            row["operational_exceptions"] = performance_exceptions(root, p, metadata, contract, changed, renames)
        performance.append(row)
        if snapshot:
            snapshots.append((row["id"], snapshot))
    return performance, snapshots


def performance_close(root, p, directory, metadata, result, refs, actual):
    base = result.get("base")
    authority, governed, _ = performance_context(root, p, directory, metadata, base, actual)
    changed = scoped_performance_diff(metadata, actual[0], governed)
    contracts, findings = performance_findings(root, p, directory, metadata, "delivery", changed, *authority)
    if findings:
        raise KitError(findings[0]["message"])
    observed = result.get("performance", {}).get("contracts", [])
    rows = {row["id"]: row for row in observed}
    if rows.keys() != contracts.keys() or len(rows) != len(observed):
        raise KitError("Current performance obligations differ from the delivery report; rerun delivery")
    anchors = read_json(directory / "performance-baselines.json", {})
    plan = performance_plan(behavior_plan(root, p, metadata["id"]))
    for identity, contract in contracts.items():
        row = rows[identity]
        _, agreement, _ = contract
        try:
            run_id = result["run_id"]
            reference = row["raw"]
            path = f".ai/runtime/runs/{run_id}/performance-{identity}.json"
            if reference["path"] != path or reference["run_id"] != run_id:
                raise KitError("Candidate sample reference does not identify this delivery run")
            raw_file = safe(root, path)
            if raw_file.stat().st_size > 32 * 1024 * 1024:
                raise KitError("Candidate sample evidence exceeds the raw evidence limit")
            raw = raw_file.read_bytes()
            if digest(raw) != reference["sha256"]:
                raise KitError("Candidate sample digest differs from the delivery report")
            check = next(check for check in p["checks"] if check["name"] == agreement["check"])
            signature = performance_input_signature(root, p, directory, metadata["id"], contract, check, plan)
            if digest(dump(signature).encode()) != row["signature"]:
                raise KitError("Candidate protocol fingerprint changed")
            baseline = None
            if identity in anchors:
                record = performance_snapshot(root, anchors[identity], identity, metadata["id"])
                if record["signature"] != signature:
                    raise KitError("Ready and delivery performance protocols differ")
                if record.get("raw") is not None:
                    source_ref = refs[1] or (git(root, "rev-parse", "HEAD", optional=True) or b"").decode().strip() or None
                    baseline = performance_original_values(root, p, metadata, agreement, record, source_ref,
                                                           refs[2], row["collector"]["environment"])
            elif any(item["agreement"] == contract[0] for item in plan):
                raise KitError("Frozen protocol receipt is missing")
            values, guards = performance_parse(agreement, json.loads(raw), run_id, "candidate")
            recomputed = performance_judgment(agreement, values, guards, baseline)
            if recomputed["status"] != "PASS" or any(row[key] != value for key, value in recomputed.items()):
                raise KitError("Candidate samples do not reproduce the passing performance decision")
        except (KeyError, TypeError, ValueError, OSError, KitError, StopIteration) as exc:
            raise KitError(f"Performance evidence for {identity} cannot be verified; rerun delivery: {exc}") from exc


def persist_performance_baselines(root, directory, baseline_writes):
    pointer = directory / "performance-baselines.json"
    with lock(root, "performance-baselines"):
        anchors = read_json(pointer, {})
        if any(identity in anchors for identity, _ in baseline_writes):
            raise KitError("Performance baseline was recorded concurrently; retain it and rerun against the original.")
        writes = {path: content for _, (path, content, _) in baseline_writes}
        anchors.update({identity: anchor for identity, (_, _, anchor) in baseline_writes})
        writes[pointer.relative_to(root).as_posix()] = dump(anchors)
        transact(root, writes)
def apply_format_exceptions(root, p, findings):
    """Only explicit, content-bound, expiring format debt can become WARN."""
    allowed = {"requirement-wording", "scenario-conditions", "verification-type"}
    rules = p.get("format_exceptions", [])
    if not isinstance(rules, list):
        raise KitError("policy.format_exceptions must be an array")
    result = []
    for finding in findings:
        entry = dict(finding)
        for rule in rules:
            if not isinstance(rule, dict):
                raise KitError("Format exceptions must be objects")
            if rule.get("code") != entry.get("code") or rule.get("path") != entry.get("path"):
                continue
            valid = rule.get("code") in allowed and all(isinstance(rule.get(key), str) and rule[key].strip() for key in ("owner", "reason", "expires", "decision", "sha256", "decision_sha256"))
            try:
                valid = valid and date.fromisoformat(rule["expires"]) >= datetime.now(timezone.utc).date()
                source, decision = safe(root, rule["path"]), safe(root, rule["decision"])
                valid = valid and source.is_file() and decision.is_file() and digest(source.read_bytes()) == rule["sha256"] and digest(decision.read_bytes()) == rule["decision_sha256"]
            except (KitError, ValueError, KeyError):
                valid = False
            if valid:
                entry.update(status="WARN", exception={key: rule[key] for key in ("owner", "reason", "expires", "decision")})
            else:
                entry["exception_rejected"] = "Expired, unsafe, unsupported, incomplete or changed content/decision."
        result.append(entry)
    return result


def structure_findings(root, p):
    findings = []
    manifest = read_json(safe(root, MANIFEST))
    if manifest.get("kit_version") != VERSION or p.get("kit_version") != VERSION:
        findings.append({"status": "FAIL", "code": "version", "message": "Installed runtime, manifest and policy differ; explicitly migrate."})
    for relative, expected in manifest.get("files", {}).items():
        path = safe(root, relative)
        if not path.is_file() or digest(path.read_bytes()) != expected:
            findings.append({"status": "FAIL", "code": "managed-drift", "message": f"Managed file missing or changed: {relative}"})
    agents = safe(root, "AGENTS.md").read_text(encoding="utf-8")
    if agents.count(START) != 1 or agents.count(END) != 1:
        findings.append({"status": "FAIL", "code": "agents", "message": "Managed routing block is missing or malformed."})
    elif digest(agents[agents.index(START):agents.index(END) + len(END)].encode()) != manifest.get("agents_block"):
        findings.append({"status": "FAIL", "code": "agents-drift", "message": "Managed routing block differs from the installed version."})
    if "claude" in p.get("agents", []):
        claude = safe(root, "CLAUDE.md")
        if not claude.is_file() or "@AGENTS.md" not in claude.read_text(encoding="utf-8").splitlines():
            findings.append({"status": "FAIL", "code": "claude-entry", "message": "CLAUDE.md compatibility import is missing."})
    adr_paths = {}
    for path in sorted(safe(root, p["paths"]["adr"]).glob("[0-9]*.md")):
        relative = path.relative_to(root).as_posix()
        text = safe(root, relative).read_text(encoding="utf-8")
        missing_headings = [heading for heading in ("## Context", "## Decision", "## Alternatives", "## Consequences")
                            if heading not in text]
        if missing_headings:
            adr_paths[len(findings)] = relative
            guidance = ("For an editable draft, complete these sections through the project's ADR review. "
                        "For an Accepted ADR, preserve the original and ask the project ADR owner to review the format conflict.")
            message = f"ADR missing required sections: {relative}. Missing headings: {', '.join(missing_headings)}. {guidance}"
            findings.append({"status": "FAIL", "code": "adr-structure", "missing_headings": missing_headings, "message": message})
    findings = apply_format_exceptions(root, p, findings + specification_findings(root, p) + engineering_relations(root, p))
    # ADR paths are reporting data. Keep the original input to format-exception matching.
    for index, relative in adr_paths.items():
        findings[index]["path"] = relative
    return findings + current_test_findings(root, p) + knowledge_link_findings(root, p)


def scoped_behavior_input(path, p, scope, scope_exclusions=()):
    return (is_behavior(path, p) and in_scope(path, scope, scope_exclusions)
            and not any(under(path, prefix) for prefix in p["test_paths"]))


def initializer_only_input(path, sha):
    # Kit-only ignore rules do not establish behavior in a freshly initialized repository.
    return path == ".gitignore" and sha in {
        digest(LOCAL_IGNORE.encode()), digest(LOCAL_IGNORE.replace("\n", "\r\n").encode())
    }


def scoped_sources(root, p, scope, scope_exclusions=()):
    return {path: item["sha256"] for path, item in inventory_files(root, p).items()
            if scoped_behavior_input(path, p, scope, scope_exclusions) and not initializer_only_input(path, item["sha256"])}


def scoped_ledger_entries(p, scope, records, scope_exclusions=()):
    return {path: item for path, item in records.items() if not excluded(path, p)
            and scoped_behavior_input(path, p, scope, scope_exclusions) and not initializer_only_input(path, item.get("sha256"))}


def ledger_before_change(item, change):
    return item.get("previous") if item.get("change") == change else item


def established_ledger_sources(p, scope, change, records, scope_exclusions=()):
    originals = ((path, ledger_before_change(item, change))
                 for path, item in scoped_ledger_entries(p, scope, records, scope_exclusions).items())
    return {path: item["sha256"] for path, item in originals if item and item.get("sha256")}


def accepted_ledger_sources(p, metadata, records):
    """Keep explicit absences as accepted state; setup alone records no delivery."""
    originals = ((path, ledger_before_change(item, metadata["id"]))
                 for path, item in scoped_ledger_entries(p, metadata["scope"], records, metadata.get("scope_exclusions", ())).items())
    return {path: item["sha256"] for path, item in originals if item and item.get("change") and "sha256" in item}


def established_behavior(root, p, metadata, change, original_ref=None, anchored_sources=None):
    """Use a resolved Git original in preference to the last observed delivery or setup."""
    scope = metadata["scope"]
    scope_exclusions = metadata.get("scope_exclusions", ())
    records = read_json(safe(root, ".ai/established.json"), {"files": {}})["files"] if original_ref is None else {}
    result = established_ledger_sources(p, scope, change, records, scope_exclusions)
    ref = original_ref or "HEAD"
    listed = git(root, "ls-tree", "-r", "--name-only", "-z", ref, optional=original_ref is None)
    for raw in (listed or b"").split(b"\0"):
        path = raw.decode("utf-8")
        if not path or excluded(path, p) or not scoped_behavior_input(path, p, scope, scope_exclusions):
            continue
        if path in records:
            continue
        revision_path = ref + ":" + path
        stored = git(root, "show", revision_path, optional=True)
        if stored is None:
            continue
        original = digest(stored)
        if initializer_only_input(path, original):
            continue
        observed = (anchored_sources or {}).get(path)
        if observed is None:
            current = safe(root, path)
            observed = digest(current.read_bytes()) if current.is_file() else None
        if observed and observed != original:
            # Only Git's actual original can establish alternate checkout bytes.
            checkout = git(root, "cat-file", "--filters", revision_path, optional=True)
            if checkout is not None and observed == digest(checkout):
                original = observed
        result[path] = original
    return result


def first_recorded_ref(root, *paths):
    added = git(root, "log", "--first-parent", "--diff-filter=A", "--format=%H",
                "HEAD", "--", *paths, optional=True)
    return added.decode().splitlines()[-1] if added else None


def change_history_ref(root, p, directory, change):
    """Find the boundary before a Change first entered the branch history."""
    active = p["paths"]["changes"] + "/" + change + "/proposal.md"
    current = (directory / "proposal.md").relative_to(root).as_posix()
    first = first_recorded_ref(root, *sorted({active, current}))
    if not first:
        return None
    parent = git(root, "rev-parse", "--verify", first + "^", optional=True)
    return parent.decode().strip() if parent else first


def committed_source_ledger(root, ref):
    data = git(root, "show", f"{ref}:.ai/established.json", optional=True)
    try:
        records = json.loads(data).get("files", {}) if data else {}
    except (ValueError, AttributeError):
        return {}
    return records if isinstance(records, dict) else {}


def committed_accepted_sources(root, p, metadata, ref):
    records = committed_source_ledger(root, ref)
    accepted = accepted_ledger_sources(p, metadata, records)
    # Old ledger entries name the current Change but kept only the previous hash.
    # Recover the last independently attributed delivery from committed records.
    change = metadata["id"]
    unresolved = {path for path, item in scoped_ledger_entries(p, metadata["scope"], records, metadata.get("scope_exclusions", ())).items()
                  if path not in accepted and item.get("change") == change}
    if unresolved:
        history = git(root, "log", "--first-parent", "--format=%H", ref, "--", ".ai/established.json", optional=True)
        for revision in (history or b"").decode().splitlines():
            record = committed_source_ledger(root, revision)
            accepted.update({path: sha for path, sha in accepted_ledger_sources(p, metadata, record).items()
                             if path in unresolved})
            unresolved -= {path for path in unresolved if path in accepted
                           or path in record and record[path].get("change") != change}
            if not unresolved:
                break
    return accepted


def latest_accepted_sources(root, p, metadata):
    committed = committed_accepted_sources(root, p, metadata, "HEAD")
    live = read_json(safe(root, ".ai/established.json"), {"files": {}})["files"]
    return committed | accepted_ledger_sources(p, metadata, live)


def original_conflicts(root, p, metadata, ref, accepted):
    if not accepted:
        return False
    observed = established_behavior(root, p, metadata, metadata["id"], ref, anchored_sources=accepted)
    return any(observed.get(path) != sha for path, sha in accepted.items())


def implicit_original_supported(root, p, metadata, ref, accepted, earlier=None, source_files=None):
    """Compare accepted sources first, then corroborate the rest of the scope from Git."""
    if original_conflicts(root, p, metadata, ref, accepted):
        return False
    if earlier is None:
        if git(root, "rev-parse", "--is-shallow-repository", optional=True) == b"true\n":
            return False
        original = git(root, "rev-list", "--first-parent", "--max-parents=0", ref, optional=True)
        if not original:
            return False
        earlier = original.decode().strip()
    if earlier == ref:
        return True
    change = metadata["id"]
    old = established_behavior(root, p, metadata, change, earlier, anchored_sources=source_files)
    current = established_behavior(root, p, metadata, change, ref, anchored_sources=source_files)
    return all(path in accepted or old.get(path) == current.get(path) for path in old.keys() | current.keys())


def ready_verification_refs(root, p, directory, metadata, comparison, target_origin, latest):
    """A selected revision still needs the same accepted-source check as an inferred one."""
    original = comparison or (target_origin["ref"] if target_origin else None)
    if original:
        # The explicit revision or validated empty-origin receipt supplies Git
        # provenance for the rest of the scope, after the accepted-source check.
        trusted = implicit_original_supported(root, p, metadata, original, latest, earlier=original)
        return comparison, original, trusted

    history = change_history_ref(root, p, directory, metadata["id"])
    head = git(root, "rev-parse", "--verify", "HEAD", optional=True)
    head = head.decode().strip() if head else None
    ref = history or head
    trusted = not ref or implicit_original_supported(root, p, metadata, ref, latest)
    if not trusted and history and head and head != history and latest:
        # A draft can predate the latest accepted delivery. Use HEAD only when
        # its scoped inputs agree with both that delivery and Git.
        if implicit_original_supported(root, p, metadata, head, latest):
            return None, head, True
    return None, history, trusted


def change_verification_refs(root, p, directory, metadata, phase, base, target_origin):
    """Resolve the full candidate diff and the original independently."""
    comparison = git(root, "merge-base", base, "HEAD").decode().strip() if base else None
    if phase not in {"ready", "delivery"}:
        return comparison, None, True
    latest = latest_accepted_sources(root, p, metadata)
    if phase == "ready":
        return ready_verification_refs(root, p, directory, metadata, comparison, target_origin, latest)
    if not comparison and target_origin:
        ref = target_origin["ref"]
        if not original_conflicts(root, p, metadata, ref, latest):
            return ref, ref, True

    ref, conflict = change_baseline_origin(root, p, directory, metadata, comparison, latest)
    if ref:
        return comparison or ref, ref, True
    if comparison:
        return comparison, comparison, not conflict
    history = change_history_ref(root, p, directory, metadata["id"])
    head = git(root, "rev-parse", "--verify", "HEAD", optional=True)
    head = head.decode().strip() if head else None
    ref = history or head
    trusted = not conflict and (not ref or implicit_original_supported(root, p, metadata, ref, latest))
    # HEAD covers the worktree diff for an uncommitted proposal. The ledger
    # supplies the original scope, including accepted inputs outside Git.
    return ref, history, trusted


def behavior_plan(root, p, change, *, directory=None, legacy=False):
    directory = directory or change_at(root, p, change)[0]
    receipt = archived_consumer_receipt(root, directory, change) if not legacy and change_is_archived(root, p, directory) else None
    path = behavior_plan_file(root, p, change, directory) if not receipt else None
    if legacy:
        root.materialize(path)
    plan = receipt["plan"] if receipt else read_json(path, {"cases": []})
    return validate_behavior_plan(root, p, plan)


def validate_behavior_plan(root, p, plan):
    if not isinstance(plan, dict) or not isinstance(plan.get("cases"), list):
        raise KitError("Behavior plan must contain a cases array")
    consumers = plan.get("consumers", {})
    if not isinstance(consumers, dict) or any(
        not name.strip() or not isinstance(ids, list)
        or any(not isinstance(identity, str) or not identity.strip() for identity in ids)
        for name, ids in consumers.items()
    ):
        raise KitError("Behavior plan consumers must map consumer names to lists of behavior case IDs")
    names = {item["name"] for item in p["checks"] if item.get("required", True) and not performance_collector(item)}
    seen = set()
    for case in plan["cases"]:
        if not isinstance(case, dict) or any(not isinstance(case.get(key), str) or not case[key].strip() for key in ("id", "effect", "source", "expected")):
            raise KitError("Every behavior case needs id, effect, source and expected outcome")
        if case["id"] in seen or case["effect"] not in {"preserve", "target"}:
            raise KitError("Behavior case IDs must be unique; effect is preserve or target")
        seen.add(case["id"])
        for key in ("checks", "before_checks"):
            values = case.get(key, [])
            if not isinstance(values, list) or any(name not in names for name in values):
                raise KitError("Behavior cases must reference configured required checks")
        if not case.get("checks"):
            raise KitError("Behavior cases need actual required verification checks")
        observations = case.get("observations", {})
        if (not isinstance(observations, dict) or set(observations) - names
                or any(not isinstance(ids, list) or not ids or any(not isinstance(x, str) or not x for x in ids) for ids in observations.values())):
            raise KitError("Behavior observations map required check names to actual case/assertion identities")
        if case["effect"] == "preserve":
            if not isinstance(case.get("fixtures"), list) or not case["fixtures"]:
                raise KitError("Preserved behavior needs actual fixture/test source paths")
            for relative in case["fixtures"]:
                if not fingerprint_file(root, relative).is_file():
                    raise KitError("Missing preserved behavior fixture: " + relative)
        if case.get("replaces"):
            if not case.get("before_checks") or not case.get("before_expected") or not fingerprint_file(root, case.get("decision")).is_file():
                raise KitError("Intentional replacement needs before checks/outcome and an actual compatibility decision")
    return plan


def behavior_fixtures(root, plan):
    return {relative: digest(safe(root, relative).read_bytes()) for case in plan["cases"] for relative in case.get("fixtures", [])}


def behavior_signature(root, p, change):
    plan = behavior_plan(root, p, change)
    before = {name for case in plan["cases"] for name in (case["checks"] if case["effect"] == "preserve" else case.get("before_checks", []))}
    fixtures = behavior_fixtures(root, plan)
    definitions = [item for item in p["checks"] if item["name"] in before]
    return {"plan": plan, "before_checks": sorted(before), "definitions": definitions, "fixtures": fixtures,
            "sha256": digest(dump({"plan": plan, "definitions": definitions, "fixtures": fixtures}).encode())}


def empty_git_tree(root):
    object_format = git(root, "rev-parse", "--show-object-format", optional=True)
    return hashlib.new(object_format.decode().strip(), b"tree 0\0").hexdigest() if object_format else None


def target_original(root, p, directory, metadata):
    """Reuse the Git boundary observed by a target-only ready run before any scoped code existed."""
    origin = read_json(directory / "verification.json", {}).get("target_origin")
    if not isinstance(origin, dict):
        return None
    ref = origin.get("ref")
    ready_scope = origin.get("scope")
    if (not isinstance(ref, str) or not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", ref)
            or not isinstance(ready_scope, list) or any(not isinstance(path, str) for path in ready_scope)
            or any(not in_scope(path, ready_scope) for path in metadata["scope"])
            or "scope_exclusions" in origin and origin["scope_exclusions"] != metadata.get("scope_exclusions", [])
            or origin.get("signature") != behavior_signature(root, p, metadata["id"])["sha256"]):
        return None
    if ref != empty_git_tree(root) and git(root, "merge-base", "--is-ancestor", ref, "HEAD", optional=True) is None:
        return None
    records = read_json(safe(root, ".ai/established.json"), {"files": {}})["files"]
    if (established_ledger_sources(p, metadata["scope"], metadata["id"], records, metadata.get("scope_exclusions", ()))
            or established_behavior(root, p, metadata, metadata["id"], ref)):
        return None
    return origin


def behavior_findings(root, p, change, phase, original_ref=None, trusted_origin=True, refresh_original=False):
    directory, metadata = change_at(root, p, change)
    if phase not in {"ready", "delivery"}:
        return []
    plan = behavior_plan(root, p, change)
    findings = []
    case_ids = {case["id"] for case in plan["cases"]}
    for name, ids in plan.get("consumers", {}).items():
        missing = sorted(set(ids) - case_ids)
        if not ids or missing:
            details = f"missing behavior cases {missing}" if missing else "no behavior cases mapped"
            findings.append({"status": "PENDING", "code": "consumer-verification",
                             "message": f"Required consumer {name}: {details}. Map the applicable preserve/target cases and verify their checks."})
    if metadata["kind"] == "docs":
        return findings
    anchor, raw, record = read_change_baseline_anchor(root, directory) if phase == "delivery" else ({}, None, {})
    original_files = accepted_anchor_sources(metadata, record)
    prior = established_behavior(root, p, metadata, change, original_ref,
                                 anchored_sources=original_files if isinstance(original_files, dict) else None)
    signature = behavior_signature(root, p, change)
    if original_ref is None and p["mode"] == "existing" and not safe(root, ".ai/established.json").is_file():
        findings.append({"status": "PENDING", "code": "baseline-origin", "message": "The original source ledger is missing. Recover it or provide the original Git revision."})
    if prior and not signature["before_checks"]:
        findings.append({"status": "PENDING", "code": "behavior-plan", "message": "Map retained behavior or deliberate replacements to real pre-change checks and fixture sources before implementation."})
    if phase == "ready":
        previous = read_json(directory / "baseline-anchor.json", {})
        if previous and not refresh_original and previous.get("ready_fingerprint") != fingerprint(root, p, change):
            findings.append({"status": "PENDING", "code": "baseline-anchored", "message": "Original executed evidence is already anchored; preserve it and verify delivery instead of replacing it."})
        if prior and not safe(root, p["paths"]["baseline"] + "/coverage.json").is_file():
            findings.append({"status": "PENDING", "code": "baseline-static", "message": "Inventory and explain affected original behavior before recording characterization."})
        current = scoped_sources(root, p, metadata["scope"], metadata.get("scope_exclusions", ()))
        late = sorted(path for path in prior.keys() | current.keys() if current.get(path) != prior.get(path))
        if late:
            findings.append({"status": "PENDING", "code": "baseline-late", "message": f"Affected original inputs already differ: {late}. Run pre-change characterization on the original version; do not relabel modified code as a baseline."})
        if not trusted_origin:
            findings.append({"status": "PENDING", "code": "baseline-origin", "message": "The original scope cannot be confirmed against accepted sources. Restore the accepted inputs and run ready with --base REV at the confirmed original."})
    elif prior or anchor:
        valid = (trusted_origin and applicable_baseline_anchor(metadata, signature, anchor, raw, record)
                 and original_files and original_files == prior
                 and baseline_anchor_witness(root, metadata, (anchor, raw, record)))
        if not valid:
            findings.append({"status": "PENDING", "code": "baseline-anchor", "message": "Fresh, executed pre-change characterization is missing or its plan/fixtures/checks changed. Preserve the original evidence and re-establish it on original inputs."})
    return findings


def behavior_results(root, p, change, checks, phase, original_transitions=()):
    directory, _ = change_at(root, p, change)
    _, _, original = read_change_baseline_anchor(root, directory)
    before = {item["name"]: item["status"] for item in original.get("checks", [])}
    transition_checks = {row["new_case"]: row["observations"].keys() for row in original_transitions}
    current = {item["name"]: item["status"] for item in checks}
    return [{"id": case["id"], "effect": case["effect"], "source": case["source"], "expected": case["expected"],
             "before": {name: "PASS" if name in transition_checks.get(case["id"], ()) else before.get(name, "NOT_RUN")
                        for name in (case["checks"] if case["effect"] == "preserve" else case.get("before_checks", []))},
             "current": {name: ("NOT_RUN" if phase == "ready" and case["effect"] == "target"
                                else current.get(name, "NOT_RUN")) for name in case["checks"]}}
            for case in behavior_plan(root, p, change)["cases"]]


def matching_artifact_rules(p, paths):
    return {name for name, rule in p.get("artifact_rules", {}).items()
            if any(under(path, pattern) or fnmatch.fnmatchcase(path, pattern)
                   for path in paths for pattern in rule.get("paths", []))}


def rule_record(root, p, reviewer):
    if not reviewer.strip(): raise KitError("Name the reviewer who reconciled project rules with their sources")
    rules = p.get("artifact_rules", {})
    record = {"schema_version": 1, "reviewer": reviewer, "recorded_at": now(), "rules": rules,
              "sources": {rule["source"]: digest(safe(root, rule["source"]).read_bytes()) for rule in rules.values()}}
    transact(root, {".ai/rule-review.json": dump(record), evidence_root(p) + "/rules/" + digest(dump(record).encode()) + ".json": dump(record)})
    return rule_status(root, p)


def rule_status(root, p):
    rules = p.get("artifact_rules", {})
    record = read_json(safe(root, ".ai/rule-review.json"), {})
    findings = []
    for identity, rule in rules.items():
        path = safe(root, rule["source"])
        if (record.get("rules", {}).get(identity) != rule or not path.is_file()
                or record.get("sources", {}).get(rule["source"]) != digest(path.read_bytes())):
            findings.append({"status": "PENDING", "code": "rule-source-unreviewed", "rule": identity, "path": rule["source"],
                             "message": "Reconcile the structured rule with its current source, then run rules record; existence alone does not prove equivalence."})
    return {"status": overall(findings, []), "findings": findings, "reviewer": record.get("reviewer")}


def external_record(root, p, document, reviewer):
    data = read_json(safe(root, document))
    dependencies = data.get("dependencies")
    if not reviewer.strip() or not isinstance(dependencies, list) or not dependencies:
        raise KitError("External dependencies need explicit local roots, file scopes and a reviewer")
    aliases, records, snapshots = set(), [], {}
    for dependency in dependencies:
        alias = dependency.get("alias", "")
        if not isinstance(alias, str) or not ID.fullmatch(alias) or alias in aliases:
            raise KitError("Use unique external repository aliases to disambiguate names")
        aliases.add(alias)
        source = Path(dependency.get("root", "")).expanduser()
        if not source.is_absolute() or not source.is_dir(): raise KitError("External roots must be explicit existing absolute directories")
        source = source.resolve()
        paths = dependency.get("files", [])
        if not isinstance(paths, list) or not paths: raise KitError("List explicit external contract/source files; do not scan an entire external repository")
        hashes = {}
        for path in paths:
            file = safe(source, path)
            if not file.is_file() or file.stat().st_size > 4 * 1024 * 1024: raise KitError("External snapshot file missing or over 4 MiB")
            content = file.read_bytes(); hashes[path] = digest(content)
            snapshots[evidence_root(p) + "/external/" + hashes[path] + "/" + alias + "/" + path] = content
        records.append({"alias": alias, "root": str(source), "files": hashes})
    record = {"schema_version": 1, "reviewer": reviewer, "document": document,
              "document_sha256": digest(dump(data).encode()), "recorded_at": now(), "dependencies": records}
    transact(root, {**snapshots, ".ai/external-review.json": dump(record)})
    return external_status(root, p)


def external_status(root, p):
    record = read_json(fingerprint_file(root, ".ai/external-review.json"), {})
    findings, files = [], {}
    if record:
        document = fingerprint_file(root, record["document"])
        if not document.is_file() or digest(dump(read_json(document)).encode()) != record["document_sha256"]:
            findings.append({"status": "PENDING", "code": "external-map-stale", "message": "External dependency mapping changed; reconcile scopes explicitly."})
    for dependency in record.get("dependencies", []):
        for path, expected in dependency["files"].items():
            file = safe(Path(dependency["root"]), path)
            actual = digest(file.read_bytes()) if file.is_file() else None
            key = dependency["alias"] + "::" + path
            files[key] = actual
            if actual != expected:
                findings.append({"status": "PENDING", "code": "external-source-stale", "source": key,
                                 "message": "External contract/source changed or is unavailable; recheck its consumers before recording again."})
    return {"status": overall(findings, []), "files": files, "findings": findings,
            "scope": "Explicit local external snapshots only; deployed compatibility, remote freshness and undeclared dependencies are NOT_ASSESSED."}


def explain(root, p, identity):
    _, inventory = behavior_data(root, p)
    units = [unit for unit in inventory.get("units", []) if identity in {unit["id"], unit.get("requirement")}]
    rules = p.get("artifact_rules", {})
    change = None
    try:
        directory, metadata = change_at(root, p, identity)
        impact = behavior_impact(root, p, metadata["scope"], scope_exclusions=metadata.get("scope_exclusions", ()))
        units = [unit for unit in inventory.get("units", []) if unit["id"] in impact["units"] or unit.get("requirement") in metadata.get("requirements", [])]
        verification = read_json(directory / "verification.json", {})
        proposal = (directory / "proposal.md").read_text(encoding="utf-8") if (directory / "proposal.md").is_file() else ""
        change = {"metadata": metadata, "path": directory.relative_to(root).as_posix(), "impact": impact,
                  "target_specs": sorted(path.relative_to(root).as_posix() for path in directory.glob("specs/**/*.md")),
                  "adr": proposal_field(proposal, "ADR"), "verification": verification,
                  "verification_current": bool(verification) and verification.get("fingerprint") == fingerprint(root, p, identity)}
    except KitError:
        pass
    return {"status": "PASS" if units or identity in rules or change else "PENDING", "query": identity, "change": change,
            "units": [{"id": unit["id"], "requirement": unit.get("requirement"), "spec_path": unit.get("spec_path"),
                       "evidence": unit.get("evidence", []), "tests": unit.get("tests", []),
                       "depends_on": unit.get("depends_on", []), "disposition": unit["disposition"],
                       "confidence": unit["confidence"], "contract_facts": unit.get("contract_facts", [])} for unit in units],
            "rule": rules.get(identity), "rule_currency": rule_status(root, p),
            "behavior_currency": behavior_status(root, p), "external_currency": external_status(root, p),
            "meaning": "Read-only navigation of recorded evidence and gaps; PASS means a matching record exists, not semantic approval."}


def project_obligations(root, p, directory, metadata, phase, paths, deltas):
    """Combine actual scoped paths with the project's recorded semantic risk assessment."""
    findings = rule_status(root, p)["findings"] + external_status(root, p)["findings"]
    proposal = directory / "proposal.md"
    text = proposal.read_text(encoding="utf-8") if proposal.is_file() else ""
    kind = metadata["kind"]
    current = current_requirement_ids(root, p)
    claimed = set(proposal_field(text, "Current-Requirements").split())
    if claimed - current:
        findings.append({"status": "FAIL", "code": "unknown-current-requirement",
                         "message": f"Current-Requirements refers to missing current specifications: {sorted(claimed - current)}"})
    if kind == "unclassified" and phase in {"ready", "delivery"}:
        findings.append({"status": "PENDING", "code": "change-intent",
                         "message": "Declare the change intent in the proposal (Kind: feature/fix/refactor/maintenance/docs). Supply a delta for new behavior, or identify the preserved contract."})
    if kind == "maintenance" and metadata.get("origin") == "files" and paths and not deltas and not claimed and not proposal_field(text, "Preserves"):
        plan = behavior_plan(root, p, metadata["id"])
        if not any(case["effect"] == "preserve" for case in plan["cases"]):
            findings.append({"status": "PENDING", "code": "maintenance-rationale",
                         "message": "For production maintenance, explain the unchanged observable behavior in Preserves: or cite Current-Requirements:."})
    rules = p.get("artifact_rules", {})
    selected = set(proposal_field(text, "Risks").split())
    if selected - {"none"} - rules.keys() or ("none" in selected and len(selected) != 1):
        findings.append({"status": "FAIL", "code": "invalid-risks", "message": "Risks: must name configured project rule IDs or none alone."})
    if paths and any(not rule.get("paths") for rule in rules.values()) and not selected:
        findings.append({"status": "PENDING", "code": "risk-assessment", "message": "Assess the repository's semantic artifact rules in Risks: before delivery."})
    if selected == {"none"} and not proposal_field(text, "Risk-Reason"):
        findings.append({"status": "PENDING", "code": "risk-rationale", "message": "Explain the assessment in Risk-Reason:."})
    applicable = (selected & rules.keys()) | matching_artifact_rules(p, paths)
    required = {asset for name in applicable for asset in rules[name]["requires"]}
    if kind == "feature":
        required.add("spec")
    if "spec" in required and not any(spec_records(path.read_text(encoding="utf-8"), path.parent.name) for path in deltas):
        findings.append({"status": "PENDING", "code": "required-delta", "message": "Add the observable behavior and its scenarios to the Change delta."})
    if "design" in required:
        design, _ = workflow_document(root, directory, "design.md")
        if not design.strip() or FILL in design:
            findings.append({"status": "PENDING", "code": "required-design", "message": f"Project rules {sorted(applicable)} require a filled Change design.md."})
    if "adr" in required:
        reference = proposal_field(text, "ADR").strip("`")
        adr = safe(root, reference) if reference else None
        status = None
        if adr and under(reference, p["paths"]["adr"]) and adr.suffix == ".md" and adr.is_file():
            body = adr.read_text(encoding="utf-8")
            if FILL not in body:
                status = adr_status(body)
        if not status or status[0] not in ({"Accepted", "Proposed"} if phase == "specification" else {"Accepted"}):
            findings.append({"status": "PENDING", "code": "required-adr", "message": "Reference an applicable ADR with ADR: <repo-relative path>. Implementation requires an Accepted decision; specification can cite a Proposed one."})
    return findings


def change_findings(root, p, change, phase, base=None, *, refs=None, candidate_paths=None, peer_scopes=None,
                    diff=None, governed=(), scope_complete=False, refresh_original=False):
    directory, metadata = change_at(root, p, change)
    if refs is None:
        if phase == "specification" and candidate_paths is None:
            candidate_paths = metadata["scope"]
        origin = target_original(root, p, directory, metadata) if phase == "delivery" else None
        refs = change_verification_refs(root, p, directory, metadata, phase, base, origin)
    comparison, original_ref, trusted_origin = refs
    if diff is None:
        diff = verification_diff(root, p, comparison, change) if comparison or candidate_paths is None else ([], [])
    actual_paths, renames = diff
    changed = actual_paths if candidate_paths is None else candidate_paths
    findings = []
    if metadata.get("scope_unverified") or metadata.get("runtime_receipt_unverified"):
        message = "Restore the verified delivery scope inputs and original archive, or verify a follow-up Change with explicit Scope."
        if metadata.get("runtime_receipt_unverified"):
            receipt = (directory / CONSUMER_RUNTIME_RECEIPT).relative_to(root).as_posix()
            message = (f"Archived Change {change} has a missing or mismatched {CONSUMER_RUNTIME_RECEIPT}. "
                       f"Restore the original archived bytes at {receipt}, or verify a follow-up Change with explicit Scope.")
        return [{"status": "PENDING", "code": "native-scope-origin", "message": message}]
    scope_paths = candidate_behavior_paths(root, p, actual_paths, comparison, renames, governed=governed)
    if (scope_complete or comparison or governed and governance_source(root) != "local") and peer_scopes is not None:
        outside = [path for path in scope_paths
                   if not any(change_includes_path(item, path) for item in (metadata, *peer_scopes))]
        if outside:
            findings.append({"status": "FAIL", "code": "scope", "message": f"Behavior/config changes outside declared scope: {outside}"})
    report_path = directory / "verify-report.md"
    if report_path.is_file():
        report_text = report_path.read_text(encoding="utf-8")
        if VERIFY_START in report_text or VERIFY_END in report_text:
            if report_text.count(VERIFY_START) != 1 or report_text.count(VERIFY_END) != 1 or report_text.index(VERIFY_END) < report_text.index(VERIFY_START):
                findings.append({"status": "FAIL", "code": "verification-block", "message": "Repair malformed verification markers; human report has been preserved."})
    names = ["proposal.md", "tasks.md"]
    if metadata.get("origin") != "files" or (directory / "design.md").exists() or metadata["kind"] == "refactor" or any(Path(scope).name in {"pom.xml", "package.json", "go.mod", "build.gradle", "Cargo.toml"} for scope in metadata["scope"]):
        names.append("design.md")
    for name in names:
        path = directory / name
        if not path.is_file():
            findings.append({"status": "FAIL", "code": "missing-artifact", "message": f"Missing {change}/{name}"})
        elif phase != "structure" and (FILL in (workflow_document(root, directory, name)[0]
                if name in {"design.md", "tasks.md"} else path.read_text(encoding="utf-8"))):
            findings.append({"status": "PENDING", "code": "draft-artifact", "message": f"Fill {change}/{name} or explain why its sections do not apply."})
    deltas = list(directory.glob("specs/**/*.md"))
    if phase != "structure":
        production = [path for path in changed if path == "." or (
            change_includes_path(metadata, path)
            and (is_behavior(path, p) or path in scope_paths) and not excluded(path, p)
            and not any(under(path, test) for test in p["test_paths"]))]
        # Concrete paths stated in an active proposal also matter before the first edit.
        declared = [path for path in metadata["scope"] if path != "." and change_includes_path(metadata, path)
                    and is_behavior(path, p) and not excluded(path, p)
                    and not any(under(path, test) for test in p["test_paths"])]
        findings += project_obligations(root, p, directory, metadata, phase, production + declared, deltas)
        findings += apply_format_exceptions(root, p, specification_findings(root, p, deltas))
        if metadata["kind"] in {"feature", "fix", "refactor"} and not metadata.get("requirements"):
            findings.append({"status": "PENDING", "code": "missing-requirements", "message": "Declare affected requirements in current/delta specifications before implementation."})
        for path in deltas:
            text = path.read_text(encoding="utf-8")
            needs_scenarios = any(item["section"] not in {"REMOVED", "RENAMED"} for item in spec_records(text, path.parent.name))
            if FILL in text or needs_scenarios and "#### Scenario:" not in text:
                findings.append({"status": "PENDING", "code": "delta-scenarios", "message": f"Fill observable scenarios in {path.relative_to(root)}"})
        if metadata["kind"] == "docs" and any(is_behavior(path, p) and not path.startswith("docs/")
                                              for path in metadata["scope"]
                                              if path != "." and change_includes_path(metadata, path)):
            findings.append({"status": "FAIL", "code": "task-classification", "message": "A docs change cannot declare source/configuration file scope."})
    if phase == "ready" and metadata["kind"] != "docs":
        original = established_behavior(root, p, metadata, change, original_ref)
        if original:
            findings += baseline_findings(root, p, list(original))
    findings += behavior_findings(root, p, change, phase, original_ref, trusted_origin, refresh_original)
    if phase == "delivery":
        findings += behavior_scope_findings(root, p, metadata["scope"], change, metadata.get("scope_exclusions", ()))
        findings += delivery_knowledge_findings(root, p, metadata["scope"], metadata.get("scope_exclusions", ()))
        tasks, _ = workflow_document(root, directory, "tasks.md")
        if re.search(r"^\s*[-*] \[ \]", markdown_structure(tasks), re.MULTILINE):
            findings.append({"status": "PENDING", "code": "unfinished-tasks", "message": "Change tasks still contain unchecked items."})
        records = [item for path in deltas for item in spec_records(path.read_text(encoding="utf-8"), path.parent.name)]
        declared = current_requirement_ids(root, p) | {item["id"] for item in records}
        for requirement in metadata.get("requirements", []):
            if requirement not in declared:
                findings.append({"status": "FAIL", "code": "requirement-spec", "message": f"{requirement} has no specification reference."})
        findings += requirement_test_findings(root, p, records, change=change)
        if deltas and metadata.get("origin") == "files" and change_is_archived(root, p, directory):
            current_blocks = {re.sub(r"\s+", " ", block).strip() for path in safe(root, p["paths"]["specs"]).glob("**/*.md")
                              for block in requirement_blocks(path.read_text(encoding="utf-8"))}
            for path in deltas:
                section = ""
                for part in re.split(r"(?m)(?=^## )", path.read_text(encoding="utf-8")):
                    if part.startswith("## "):
                        section = part.splitlines()[0]
                    if section in {"## ADDED Requirements", "## MODIFIED Requirements"}:
                        for block in requirement_blocks(part):
                            if re.sub(r"\s+", " ", block).strip() not in current_blocks:
                                findings.append({"status": "PENDING", "code": "spec-sync", "message": f"Synchronize and review current specifications using the selected workflow: {path.relative_to(root)}"})
            current_labels = {(path.parent.name, item["label"]) for path in safe(root, p["paths"]["specs"]).glob("**/*.md") for item in spec_records(path.read_text(encoding="utf-8"), path.parent.name)}
            for path in deltas:
                for old, new in rename_pairs(path.read_text(encoding="utf-8")):
                    if (path.parent.name, new) not in current_labels or old != new and (path.parent.name, old) in current_labels:
                        findings.append({"status": "PENDING", "code": "spec-sync", "message": f"Native rename not reflected in current specifications: {old} -> {new}"})
            for requirement in metadata.get("removed_requirements", []):
                if requirement in current_requirement_ids(root, p):
                    findings.append({"status": "PENDING", "code": "spec-sync", "message": f"Retired requirement remains current: {requirement}"})
        elif deltas and metadata.get("origin") != "files":
            sync = read_json(directory / "spec-sync.json", {})
            actual_deltas = {path.relative_to(directory).as_posix(): digest(path.read_bytes()) for path in deltas}
            actual_specs = spec_hashes(root, p)
            if sync.get("deltas") != actual_deltas or sync.get("specs") != actual_specs or not artifact_valid(root, sync):
                findings.append({"status": "PENDING", "code": "spec-sync", "message": "Synchronize deltas using the native OpenSpec workflow, review the result, and record-sync before delivery verification."})
    return findings


def markdown_structure(text, comments=False, inline=True):
    """Mask fenced examples; optionally comments and inline code, keeping offsets."""
    pattern = r"(?P<fence>^ {0,3}(?P<marker>\x60{3,}|~{3,})(?P<info>[^\r\n]*)(?:\r?\n|$))"
    if comments:
        pattern += r"|(?P<comment>(?<!\\)<!--)|(?P<inline>(?<![\\`])`+(?!`))"
    token = re.compile(pattern, re.M)
    chunks, offset = [], 0
    while match := token.search(text, offset):
        start, end = match.span()
        if match.group("fence"):
            marker, info = match.group("marker"), match.group("info")
            if marker[0] == "`" and "`" in info:
                chunks.append(text[offset:end])
                offset = end
                continue
            closing = re.compile(r"^ {0,3}" + re.escape(marker[0]) + "{" + str(len(marker)) + r",}[ \t]*(?:\r?\n|$)", re.M).search(text, end)
            end = closing.end() if closing else len(text)
        elif match.group("comment"):
            closing = text.find("-->", end)
            end = closing + 3 if closing >= 0 else len(text)
        else:
            closing = re.compile(r"(?<!`)`{" + str(len(match.group("inline"))) + r"}(?!`)").search(text, end)
            if not closing:
                chunks.append(text[offset:end])
                offset = end
                continue
            end = closing.end()
            if not inline:
                chunks.append(text[offset:end])
                offset = end
                continue
        chunks.append(text[offset:start])
        chunks.append("".join(char if char in "\r\n" else " " for char in text[start:end]))
        offset = end
    chunks.append(text[offset:])
    return "".join(chunks)


def markdown_prose(text):
    """Mask fenced and inline code only for detecting prose; retain source offsets."""
    text = markdown_structure(text, comments=True)
    return re.sub(r"(?<![\\`])(`+)(?!`)(.*?)(?<!`)\1(?!`)",
                  lambda match: "".join("\n" if char == "\n" else " " for char in match.group()),
                  text, flags=re.S)


def requirement_blocks(text):
    return [text[m.start():m.end()] for m in re.finditer(r"(?ms)^### Requirement:.*?(?=^### Requirement:|^## |\Z)", markdown_structure(text))]


def requirement_identity(label, capability):
    identifier = DECLARED_ID.search(label) or REQ.search(label)
    return identifier.group() if identifier else capability + "::" + label.strip()


def rename_pairs(text):
    result = []
    for section in re.split(r"(?m)^## ", markdown_structure(text)):
        if not section.startswith("RENAMED Requirements"):
            continue
        pending = None
        for match in re.finditer(r"(?m)^\s*-?\s*(FROM|TO):\s*(.+)$", section):
            label = match.group(2).strip().strip("\x60").removeprefix("### Requirement:").strip()
            if match.group(1) == "FROM":
                pending = label
            elif pending:
                result.append((pending, label))
                pending = None
    return result


def spec_records(text, capability):
    masked = markdown_structure(text, comments=True, inline=False)
    result = []
    for match in re.finditer(r"(?ms)^### Requirement:[ \t]*([^\n]+).*?(?=^### Requirement:|^## |\Z)", masked):
        previous = list(re.finditer(r"(?m)^##[ \t]+([^\n]+)", masked[:match.start()]))
        heading = previous[-1].group(1).strip() if previous else ""
        delta = re.fullmatch(r"(ADDED|MODIFIED|REMOVED|RENAMED) Requirements", heading)
        section = delta.group(1) if delta else "CURRENT"
        label = match.group(1).strip()
        result.append({"id": requirement_identity(label, capability), "label": label,
                       "body": masked[match.start():match.end()], "raw": text[match.start():match.end()],
                       "section": section, "line": text.count("\n", 0, match.start()) + 1})
    for _, label in rename_pairs(text):
        result.append({"id": requirement_identity(label, capability), "label": label, "body": "", "raw": "", "section": "RENAMED", "line": 1})
    return result


def current_spec_records(root, p):
    """Effective current promises; native removal/rename metadata is not a target."""
    return [{**item, "path": path.relative_to(root).as_posix()}
            for path in sorted(safe(root, p["paths"]["specs"]).glob("**/*.md"))
            for item in spec_records(safe(root, path.relative_to(root).as_posix()).read_text(encoding="utf-8"), path.parent.name)
            if item["section"] not in {"REMOVED", "RENAMED"}]


def current_requirement_ids(root, p):
    return {item["id"] for item in current_spec_records(root, p)}


def spec_hashes(root, p):
    return {path.relative_to(root).as_posix(): digest(safe(root, path.relative_to(root).as_posix()).read_bytes()) for path in sorted(safe(root, p["paths"]["specs"]).glob("**/*.md"))}


def artifact_valid(root, record):
    if not record.get("artifact") or not record.get("artifact_sha256") or not record.get("reviewer"):
        return False
    path = safe(root, record["artifact"])
    return path.is_file() and digest(path.read_bytes()) == record["artifact_sha256"]


def record_sync(root, p, change, artifact, reviewer, method="reviewed"):
    directory, metadata = change_at(root, p, change)
    path = safe(root, artifact)
    if not path.is_file() or not path.read_bytes().strip() or FILL in path.read_text(encoding="utf-8"):
        raise KitError("Provide a filled review artifact documenting actual OpenSpec synchronization and its method.")
    current = "\n".join(safe(root, relative).read_text(encoding="utf-8") for relative in spec_hashes(root, p))
    current_ids = set(REQ.findall(current))
    missing = [x for x in metadata["requirements"] if x not in metadata.get("removed_requirements", []) and x not in current_ids]
    if missing:
        raise KitError(f"Requirements are missing from current specifications: {missing}")
    unexpected = [x for x in metadata.get("removed_requirements", []) if x in current_ids]
    if unexpected:
        raise KitError(f"Removed requirements are still in current specifications: {unexpected}")
    data = {"method": method, "reviewer": reviewer, "recorded_at": now(), "artifact": artifact, "artifact_sha256": digest(path.read_bytes()), "deltas": {f.relative_to(directory).as_posix(): digest(f.read_bytes()) for f in directory.glob("specs/**/*.md")}, "specs": spec_hashes(root, p), "meaning": "Reviewed synchronization declaration; hashes check freshness, not semantic equivalence. Reviewed file synchronization does not assert execution of the native CLI."}
    atomic(directory / "spec-sync.json", dump(data))
    return {"status": "PASS", "change": change, "record": str((directory / "spec-sync.json").relative_to(root))}


def overall(findings, checks):
    statuses = [x["status"] for x in findings] + [x["status"] for x in checks if x.get("required", True)]
    if "FAIL" in statuses:
        return "FAIL"
    if any(s in {"PENDING", "NOT_RUN"} for s in statuses):
        return "PENDING"
    return "PASS"


def counterexample_plan_for_units(root, p, document, units):
    """Build executable counterexample mappings for an explicit list of behavior units."""
    checks = {c["name"]: c for c in p["checks"] if c.get("type", "command") == "command"}
    rows = []
    seen = set()
    if not isinstance(units, list):
        raise KitError("Expected a behavior inventory with a units array")
    for unit in units:
        if not isinstance(unit, dict):
            raise KitError("Expected a behavior inventory unit")
        identity = unit.get("id")
        if not isinstance(identity, str) or not identity.strip() or identity in seen:
            raise KitError("Executable counterexamples need distinct behavior unit IDs")
        seen.add(identity)
        challenge_record = unit.get("challenge") or {}
        if not isinstance(challenge_record, dict):
            raise KitError(f"{identity}: expected a challenge object")
        challenge = challenge_record.get("counterexample")
        tests = unit.get("tests", [])
        if not isinstance(tests, list) or not all(isinstance(test, dict) for test in tests):
            raise KitError(f"{identity}: expected a list of test anchors")
        # Keep ordinary test anchors visible when a unit has no explicit probe mapping.
        probes = [test for test in tests if "counterexample_case" in test]
        for test in probes or tests or [{}]:
            name = test.get("path")
            in_scope = isinstance(name, str) and any(under(name, prefix) for prefix in p["test_paths"])
            exists = bool(in_scope and safe(root, name).is_file())
            valid = exists and behavior_assertion_valid(root, test)
            case = test.get("counterexample_case")
            bindings = test.get("checks", []) if case else []
            if not isinstance(bindings, list) or any(not isinstance(c, str) for c in bindings):
                raise KitError(f"{identity}: expected a list of configured check names")
            for binding in bindings or [None]:
                check = checks.get(binding)
                mapped = bool(valid and isinstance(challenge, str) and challenge.strip()
                              and isinstance(case, str) and case.strip() and check)
                # Without a native report, the Python probe observes exact assertion lines.
                # Only accept a standalone, single-line assert with that exact identity.
                if mapped and not check.get("case_report"):
                    match = re.fullmatch(re.escape(name) + r":L([1-9][0-9]*)", case)
                    mapped = bool(python_probe_supported(check["argv"]) and match and name.endswith(".py") and case == test.get("reference")
                                  and test["assertion"].strip().startswith("assert ")
                                  and physical_source_lines(safe(root, name).read_text(encoding="utf-8"))[int(match[1])-1].strip()
                                  == test["assertion"].strip())
                rows.append({"unit": identity, "requirement": unit.get("requirement"), "challenge": challenge,
                             "test": name, "reference": test.get("reference"), "test_file_exists": exists,
                             "assertion_present": valid, "input": test.get("input"), "expected": test.get("expected"),
                             "assertion": test.get("assertion"), "check": binding, "case": case, "mapped": mapped,
                             "execution": "NOT_RUN"})
    return {"document": document, "rows": rows}


def counterexample_plan(root, p):
    """Read authored challenges and test anchors without running commands or inferring mappings."""
    review = read_json(safe(root, ".ai/behavior-review.json"), {})
    document = review.get("document", p["paths"]["baseline"] + "/behavior-inventory.json")
    path = safe(root, document)
    inventory = behavior_expand(read_json(path, {}))
    if not isinstance(inventory, dict) or not isinstance(inventory.get("units", []), list):
        raise KitError("Expected a behavior inventory with a units array")
    return counterexample_plan_for_units(root, p, document, inventory.get("units", []))


def counterexample_results(plan, checks=None, invalidated=False):
    observed = {c["name"]: {case["id"]: case["status"] for case in c.get("case_execution", {}).get("cases", [])}
                for c in (checks or [])}
    rows = []
    for entry in plan["rows"]:
        row = dict(entry)
        if row["mapped"]:
            row["execution"] = observed.get(row["check"], {}).get(row["case"], "NOT_RUN")
        rows.append(row)
    status = overall([{"status": r["execution"]} for r in rows], []) if rows else "PENDING"
    return {"status": "FAIL" if invalidated else status, "document": plan["document"], "rows": rows,
            "input_binding": "INVALIDATED" if invalidated else "FROZEN" if checks is not None else "PREVIEW",
            "meaning": "Each result refers to this run's exact configured check and case. Mapping adequacy requires reviewing the stimulus and assertion."}


def managed_rename_paths(behavior, renames):
    """Treat both sides as managed when any endpoint of a linked move is managed."""
    managed = set(behavior)
    endpoints = set()
    while True:
        paired = {path for pair in renames if managed.intersection(pair) for path in pair}
        if paired == endpoints:
            return endpoints
        endpoints = paired
        managed.update(endpoints)


def candidate_behavior_paths(root, p, changed, comparison, renames=(), *, governed=()):
    manifest = read_json(safe(root, MANIFEST))
    owned = set(manifest.get("files", {}))
    behavior = [x for x in changed if is_behavior(x, p) and not excluded(x, p) and x not in owned]
    ignore = safe(root, ".gitignore")
    prior_ignore = None if not comparison else git(root, "show", f"{comparison}:.gitignore", optional=True)
    original_ignore = prior_ignore or b""
    setup_ignore = original_ignore + (b"\n" if original_ignore and not original_ignore.endswith(b"\n") else b"") + LOCAL_IGNORE.encode()
    if ignore.is_file() and ignore.read_bytes() == setup_ignore:
        # Only the exact known initializer append is setup. Arbitrary changes to
        # existing ignore/attributes rules still require scoped impact review.
        behavior = [x for x in behavior if x != ".gitignore"]
    marker = p["paths"]["specs"].rstrip("/") + "/.gitkeep"
    if marker in behavior and not any(fnmatch.fnmatchcase(marker, pattern) or under(marker, pattern.rstrip("/"))
                                     for pattern in p.get("behavior_paths", [])):
        target = safe(root, marker)
        previous = None if not comparison else git(root, "show", f"{comparison}:{marker}", optional=True)
        # Only a newly added empty, non-executable marker at the configured Spec
        # root is setup. Existing content/mode changes and explicit behavior remain reviewed.
        if (not target.is_symlink() and target.is_file() and not target.stat().st_mode & 0o111
                and target.read_bytes() == b"" and previous is None):
            behavior.remove(marker)
    behavior = set(behavior) | set(governed)
    return sorted(behavior | managed_rename_paths(behavior, renames))


def verification_diff(root, p, comparison, change=None):
    paths, renames = changed_diff(root, comparison=comparison)
    if not paths and git(root, "rev-parse", "--is-inside-work-tree", optional=True) is None:
        return local_verification_paths(root, p, change), renames
    return paths, renames


def verify(root, p, phase="structure", change=None, base=None, selected=None, peer_scopes=None, candidate_paths=None,
           *, documents=None, read_only_change=False):
    run_started = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    source_ref = native_scope_revision(root)
    findings = structure_findings(root, p)
    metadata = None
    target_origin = None
    inherited = []
    enrollment = None
    transitions = []
    original_proof = None
    consumer_baseline = None
    refresh_original = False
    scope_inputs = None
    if change:
        directory, metadata = change_at(root, p, change)
        if phase == "delivery" and metadata.get("origin") == "files" and not change_is_archived(root, p, directory):
            scope_inputs = native_scope_inputs(p, metadata, metadata["scope_revision"], (directory / "proposal.md").read_bytes())
        target_origin = target_original(root, p, directory, metadata)
        refs = change_verification_refs(root, p, directory, metadata, phase, base, target_origin)
        comparison, original_ref, _ = refs
        local_delta = local_verification_delta(root, p, change) if governance_source(root) == "local" else None
        scope_complete = local_delta is not None and local_governed_verification(root, p)
        actual_diff = ((list(local_delta), []) if scope_complete else verification_diff(root, p, comparison, change)
                       if comparison or candidate_paths is None else ([], []))
        accepted = stored_consumer_acceptances(root) if phase in {"ready", "delivery"} else {}
        if phase == "delivery" and not change_is_archived(root, p, directory):
            actual_diff = delivery_consumer_diff(root, p, (metadata,), actual_diff, accepted)
            findings += consumer_rename_findings(metadata, actual_diff[1], consumer_runtime_scopes(root, p, change, accepted))
        authority, performance_paths, rename_pairs = (performance_context(root, p, directory, metadata, base, actual_diff)
                                                      if phase in {"ready", "delivery"} else (({}, {}, {}), set(), ()))
        governed = performance_paths
        if phase in {"ready", "delivery"}:
            governed = governed | continuity_changed_paths(root, p, *actual_diff, accepted)
        if phase in {"ready", "delivery"}:
            findings += change_adr_findings(root, p, directory, metadata, actual_diff[0] + changed_files(root, base))
            continuity, inherited, enrollment, transitions, consumer_baseline = continuity_findings(
                root, p, directory, metadata, actual_diff[0], accepted, phase, refs, bool(base))
            findings += continuity
            if phase == "ready":
                refresh_original = consumer_original_refresh(root, directory, metadata, transitions, consumer_baseline)
            if phase == "delivery" and transitions:
                original_proof = consumer_original_receipt(root, directory, metadata, transitions, consumer_baseline)
                if original_proof is None:
                    findings.append({"status": "PENDING", "code": "consumer-original", "message":
                                     "Run ready on the original inputs for this exact consumer transition before delivery."})
        findings += change_findings(root, p, change, phase, refs=refs, candidate_paths=candidate_paths,
                                    peer_scopes=peer_scopes or (), diff=actual_diff, governed=governed,
                                    scope_complete=scope_complete, refresh_original=refresh_original)
    elif phase != "structure":
        raise KitError("A ready/delivery verification needs --change ID")
    start_fingerprint = fingerprint(root, p, change)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8]
    run_dir = safe(root, ".ai/runtime/runs/" + run_id)
    run_dir.mkdir(parents=True)
    checks = []
    performance, baseline_writes = [], []
    if phase in {"ready", "delivery"}:
        if os.environ.get("ARK_VERIFY_ACTIVE"):
            raise KitError("Recursive verification detected; a check cannot run its own delivery verifier.")
        if selected and set(selected) - {x["name"] for x in p["checks"]}:
            raise KitError("Unknown --check selection")
        external = read_json(change_at(root, p, change)[0] / "evidence.json", {"checks": {}})
        before_names = set(behavior_signature(root, p, change)["before_checks"]) if phase == "ready" else None
        plan = behavior_plan(root, p, change)
        planned_cases = plan["cases"]
        downstream = downstream_cases(plan)
        unknown_baseline = phase == "ready" and any(item["code"] in {"baseline-late", "baseline-origin", "consumer-original"} for item in findings)
        for check in p["checks"]:
            if performance_collector(check):
                continue
            if phase not in check.get("phases", ["ready", "delivery"]):
                continue
            if before_names is not None and check["name"] not in before_names:
                continue
            if unknown_baseline:
                checks.append({"name": check["name"], "required": check.get("required", True), "status": "NOT_RUN",
                               "reason": "The pre-change inputs could not be confirmed."})
            elif selected and check["name"] not in selected:
                checks.append({"name": check["name"], "required": check.get("required", True), "status": "NOT_RUN", "reason": "Not selected; partial execution cannot satisfy required delivery checks."})
            elif check.get("type", "command") == "command":
                relevant = [case for case in planned_cases if check["name"] in
                            (case["checks"] if phase == "delivery" or case["effect"] == "preserve" else case.get("before_checks", []))]
                observations = {"cases": sorted({identity for case in relevant for identity in case.get("observations", {}).get(check["name"], [])}),
                                "fixtures": sorted({path for case in relevant if phase == "ready" or case["effect"] == "preserve" for path in case.get("fixtures", [])}),
                                "bound": any(case in downstream for case in relevant)} if relevant else None
                checks.append(documents.run(check, run_dir, observations, p["test_paths"]) if documents else
                              run_check(root, check, run_dir, observations, p["test_paths"]))
            else:
                evidence = external.get("checks", {}).get(check["name"], {})
                valid = evidence.get("fingerprint") == start_fingerprint and artifact_valid(root, evidence)
                checks.append({"name": check["name"], "type": check["type"], "required": check.get("required", True), "status": evidence.get("status", "NOT_RUN") if valid else "NOT_RUN", "reason": evidence.get("summary", "No current external/manual evidence")})
        if phase == "delivery" and not any(x.get("required", True) for x in checks) and metadata["kind"] != "docs":
            checks.append({"name": "behavioral-verification", "required": True, "status": "NOT_RUN", "reason": "Confirm real project checks in policy.checks; command candidates are not executed automatically."})
    if phase in {"ready", "delivery"}:
        required_names = (set(behavior_signature(root, p, change)["before_checks"]) if phase == "ready"
                          else {name for case in behavior_plan(root, p, change)["cases"] for name in case["checks"]})
        for name in sorted(required_names - {item["name"] for item in checks}):
            checks.append({"name": name, "required": True, "status": "NOT_RUN", "reason": "The behavior plan requires this check at this phase; check.phases excluded it."})
        selected_paths = candidate_paths if not comparison and not scope_complete and candidate_paths is not None else actual_diff[0]
        affected = scoped_performance_diff(metadata, selected_paths, performance_paths, candidate_paths)
        performance, baseline_writes = verify_performance(root, p, directory, metadata, phase, refs, affected,
                                                          authority, start_fingerprint, run_dir, selected, findings, rename_pairs)
    if documents:
        checks = documents.retain_checks(checks, run_id)
        if phase == "delivery" and documents.diff is not None and not read_only_change:
            documents.refresh_selection()
            read_only_change = bool(documents.jobs or documents.findings)
            if read_only_change:
                findings.append({"status": "PENDING", "code": "document-check-selection",
                                 "message": "Document selection needs verification on the final diff before publishing delivery."})
    if fingerprint(root, p, change) != start_fingerprint or native_scope_revision(root) != source_ref:
        findings.append({"status": "FAIL", "code": "inputs-changed", "message": "Verification inputs changed while checks were running; inspect generated files and rerun."})
    if change and phase in {"ready", "delivery"} and (inherited or enrollment):
        refreshed = continuity_findings(root, p, directory, metadata, actual_diff[0], stored_consumer_acceptances(root),
                                        phase, refs, bool(base))
        if (refreshed != (continuity, inherited, enrollment, transitions, consumer_baseline)
                or phase == "ready" and refresh_original != consumer_original_refresh(root, directory, metadata, transitions, consumer_baseline)
                or phase == "delivery" and original_proof != consumer_original_receipt(
                    root, directory, metadata, transitions, consumer_baseline)):
            findings.append({"status": "FAIL", "code": "consumer-continuity-history", "message": "Consumer acceptance inputs changed during verification."})
    report = {"schema_version": 1, "run_id": run_id, "phase": phase, "change": change, "created_at": now(), "kit_version": VERSION, "python": sys.version.split()[0], "platform": sys.platform, "source_ref": source_ref, "run_started": run_started,
              "run_finished": datetime.now(timezone.utc).isoformat(timespec="microseconds"), "fingerprint": start_fingerprint, "base": base, "findings": findings, "checks": checks, "status": overall(findings, checks)}
    if change and base:
        report["comparison_ref"] = comparison
    if change:
        report["change_path"] = directory.relative_to(root).as_posix()
        if read_only_change:
            report["read_only_change"] = True
    if performance:
        report["performance"] = {"schema_version": 1, "contracts": performance, "status": overall(performance, [])}
        report["status"] = overall([{"status": report["status"]}, report["performance"]], [])
    if inherited:
        report["inherited_consumers"] = inherited
    if enrollment:
        report["consumer_acceptance"] = enrollment
    if transitions:
        report["consumer_transitions"] = transitions
        if phase == "delivery" and original_proof is not None:
            report["consumer_original_sha256"] = original_proof
    if phase == "structure":
        report["scope"] = "Asset integrity and declared specification structure/mapping only; empty specifications do not establish onboarding completion."
        report["onboarding_complete"] = False
    if change and metadata.get("origin") == "files":
        report["specification_state"] = "current-after-archive" if change_is_archived(root, p, directory) else "proposed; native tool owns synchronization and archive"
    if change:
        report["behavior"] = behavior_results(root, p, change, checks, phase, transitions if original_proof else ())
        consumers = behavior_plan(root, p, change).get("consumers")
        if consumers:
            report["consumers"] = consumers
        if (phase == "ready" and p["mode"] == "new" and report["status"] == "PASS"
                and planned_cases and all(case["effect"] == "target" for case in planned_cases)
                and not before_names and not scoped_sources(root, p, metadata["scope"], metadata.get("scope_exclusions", ()))):
            # An empty original has no executed snapshot. Keep the observed comparison with
            # the existing report so delivery can distinguish its first implementation.
            ref = original_ref or report["source_ref"] or empty_git_tree(root)
            if ref:
                target_origin = {"ref": ref, "scope": metadata["scope"],
                                 **({"scope_exclusions": metadata["scope_exclusions"]} if metadata.get("scope_exclusions") else {}),
                                 "signature": behavior_signature(root, p, change)["sha256"]}
        if target_origin:
            report["target_origin"] = target_origin
    if phase == "ready" and report["status"] != "PASS":
        for row in performance:
            row.pop("baseline", None)
            row.pop("protocol", None)
    if change and not read_only_change:
        directory, change_metadata = change_at(root, p, change)
        scope = change_metadata["scope"]
        scope_exclusions = change_metadata.get("scope_exclusions", [])
        ready_writes = {}
        if phase == "ready" and report["status"] == "PASS" and transitions:
            ready_writes = consumer_original_write(root, directory, change_metadata, original_ref, transitions, consumer_baseline, report)
        if phase == "ready" and report["status"] == "PASS" and baseline_writes:
            persist_performance_baselines(root, directory, baseline_writes)
        if phase == "ready" and report["status"] == "PASS" and change_metadata["kind"] != "docs":
            signature = behavior_signature(root, p, change)
            source_files = scoped_sources(root, p, scope, scope_exclusions)
            if signature["before_checks"] and source_files:
                anchor_path = directory / "baseline-anchor.json"
                previous = read_json(anchor_path, {})
                if previous and not refresh_original and previous.get("ready_fingerprint") != start_fingerprint:
                    raise KitError("A different pre-change baseline is already anchored; preserve history and characterize the original version.")
                if not previous or refresh_original or not baseline_anchor_witness(
                        root, change_metadata, read_change_baseline_anchor(root, directory)):
                    coverage = read_json(safe(root, p["paths"]["baseline"] + "/coverage.json"), {"files": {}})
                    record = {"status": report["status"], "change": change, "run_id": run_id, "ready_evidence_schema": 1,
                              "source_ref": original_ref or report["source_ref"], "source_files": source_files,
                              "fingerprint": start_fingerprint, "signature": signature, "checks": checks, "python": report["python"], "platform": report["platform"],
                              "logs": {item["name"]: safe(root, item["log"]).read_text(encoding="utf-8", errors="replace") for item in checks if item.get("log")}}
                    if scope_exclusions:
                        record["scope_exclusions"] = scope_exclusions
                    if base:
                        record["comparison_ref"] = original_ref
                    snapshot_sha256 = digest(dump(record).encode())
                    report["baseline_snapshot_sha256"] = snapshot_sha256
                    report["baseline_origin_ref"] = record["source_ref"]
                    snapshot = evidence_root(p) + "/behavior/" + snapshot_sha256 + ".json"
                    ready_writes.update({snapshot: dump(record), anchor_path.relative_to(root).as_posix(): dump({"scope": scope, **({"scope_exclusions": scope_exclusions} if scope_exclusions else {}), "source_ref": record["source_ref"],
                        "ready_fingerprint": start_fingerprint, "signature": signature["sha256"], "snapshot": snapshot, "snapshot_sha256": snapshot_sha256,
                        "run_id": run_id, "reviewed_files": {path: item for path, item in coverage["files"].items() if path in record["source_files"]}})})
                    ready_writes[str(ready_result_path(PurePosixPath(snapshot)))] = dump({key: report[key] for key in (
                        "change", "phase", "run_id", "status", "fingerprint", "baseline_snapshot_sha256", "baseline_origin_ref")})
        if ready_writes:
            transact(root, ready_writes)
        if phase == "delivery" and report["status"] == "PASS":
            runtime_inputs = publish_delivery(root, p, directory, change_metadata, report, original_ref, local_delta,
                                              actual_diff[0], accepted_runtime_scopes(accepted, excluding=change))
            if runtime_inputs:
                report["consumer_runtime_inputs"] = runtime_inputs
            if scope_inputs and needs_native_scope_acceptance(root, runtime_inputs, enrollment):
                report["scope_inputs"] = scope_inputs
        prefix = directory.relative_to(root).as_posix()
        report_writes = {}
        if source_ref and not change_is_archived(root, p, directory):
            prior = verification_comparison_records(root, directory, change, source_ref)
            tips, _ = verification_comparison_tips(prior)
            report["previous_verification_runs"] = sorted(tips or prior.keys())
        if change_metadata.get("origin") == "files":
            live_delivery = phase == "delivery" and not change_is_archived(root, p, directory)
            if (live_delivery and needs_native_scope_acceptance(root, (), enrollment)
                    or "scope_inputs" in report or native_delivery_expected(root, directory)):
                report["native_scope_version"] = NATIVE_SCOPE_VERSION
                if live_delivery:
                    report["native_delivery_attempt"] = native_delivery_identity(report)
                else:
                    previous = native_verification_report(root, directory).get("native_delivery_attempt")
                    if previous is not None:
                        report["native_delivery_attempt"] = previous
            if live_delivery:
                # A new delivery attempt must be closed before it can replace an accepted run.
                report_writes[f"{prefix}/{NATIVE_DELIVERY}"] = None
        report_writes[f"{prefix}/verification.json"] = dump(report)
        transact(root, report_writes)
        lines = [f"# Verification: {change}", "", f"Conclusion: {report['status']}", f"Phase: {phase}", f"Fingerprint: {start_fingerprint}", f"Run: {run_id}", "", "## Findings", ""]
        lines += [f"- {x['status']}: {x['message']}" for x in findings] or ["- No structural findings. This does not establish semantic completeness."]
        lines += ["", "## Checks", ""] + [f"- {x['name']}: {x['status']} — {x.get('reason', x.get('log', ''))}" for x in checks]
        if performance:
            lines += ["", "## Performance", ""] + [f"- {row['id']}: {row['status']} ({row['agreement']})" for row in performance]
        lines += ["", "## Evidence", "", f"Runtime evidence: `.ai/runtime/runs/{run_id}/result.json`. Verify the candidate locally; optional CI can independently run the same checks.", ""]
        report_path = directory / "verify-report.md"
        existing = report_path.read_text(encoding="utf-8") if report_path.is_file() else ""
        atomic(report_path, verification_document(existing, "\n".join(lines)))
    atomic(run_dir / "result.json", dump(report))
    return report


def record_evidence(root, p, change, check, artifact, reviewer, status, summary):
    directory, _ = change_at(root, p, change)
    definition = next((x for x in p["checks"] if x["name"] == check and x.get("type") in {"manual", "external"}), None)
    if not definition:
        raise KitError("Evidence must name a configured manual/external check")
    path = safe(root, artifact)
    if not path.is_file() or not path.read_bytes().strip():
        raise KitError("A nonempty existing evidence artifact is required")
    data = read_json(directory / "evidence.json", {"schema_version": 1, "checks": {}})
    data["checks"][check] = {"status": status, "summary": summary, "reviewer": reviewer, "artifact": artifact, "artifact_sha256": digest(path.read_bytes()), "fingerprint": fingerprint(root, p, change), "recorded_at": now()}
    atomic(directory / "evidence.json", dump(data))
    return {"status": "PASS", "meaning": "Evidence declaration recorded, not independently certified", "check": check}


def close_change(root, p, change):
    directory, metadata = change_at(root, p, change)
    result = read_json(directory / "verification.json", {})
    # The ignored local run is required: a committed PASS JSON alone is not enough.
    run_id = result.get("run_id", "")
    if not re.fullmatch(r"[0-9]{8}T[0-9]{6}-[a-f0-9]{8}", run_id):
        raise KitError("Run a fresh delivery verification in this workspace before closing")
    runtime = read_json(safe(root, f".ai/runtime/runs/{run_id}/result.json"), {})
    if result != runtime or result.get("phase") != "delivery" or result.get("status") != "PASS" or result.get("fingerprint") != fingerprint(root, p, change):
        raise KitError("Fresh PASS delivery evidence is required; stale/partial/committed reports cannot close a change")
    refs = change_verification_refs(root, p, directory, metadata, "delivery", result.get("base"), target_original(root, p, directory, metadata))
    actual = verification_diff(root, p, refs[0], change)
    accepted = stored_consumer_acceptances(root)
    if not change_is_archived(root, p, directory):
        actual = delivery_consumer_diff(root, p, (metadata,), actual, accepted)
        scope_findings = consumer_rename_findings(metadata, actual[1], consumer_runtime_scopes(root, p, change, accepted))
        if scope_findings:
            raise KitError(scope_findings[0]["message"])
    continuity, inherited, enrollment, transitions, baseline = continuity_findings(
        root, p, directory, metadata, actual[0], accepted, "delivery", refs, bool(result.get("base")))
    findings = [item for item in structure_findings(root, p) + change_findings(root, p, change, "delivery", refs=refs, diff=actual) + continuity
                if item["status"] in {"FAIL", "PENDING", "NOT_RUN"}]
    if findings:
        raise KitError("Change completion conditions no longer hold: " + findings[0]["message"])
    runtime_inputs = {}
    if not change_is_archived(root, p, directory):
        runtime_inputs = require_published_consumer_inputs(root, p, metadata, actual[0],
                                                           accepted_runtime_scopes(accepted, excluding=change))
        if runtime_inputs != result.get("consumer_runtime_inputs", {}):
            raise KitError("The verified runtime input records differ from the delivery report; rerun delivery")
    if inherited != result.get("inherited_consumers", []) or enrollment != result.get("consumer_acceptance"):
        raise KitError("Inherited consumer obligations differ from the delivery report; rerun delivery")
    original = consumer_original_receipt(root, directory, metadata, transitions, baseline)
    if (transitions != result.get("consumer_transitions", []) or original != result.get("consumer_original_sha256")
            or transitions and original is None):
        raise KitError("The original consumer observation proof cannot be verified; rerun ready on the original inputs")
    observations = close_consumer_observations(root, behavior_plan(root, p, change), result)
    performance_close(root, p, directory, metadata, result, refs, actual)
    scope_binding, scope_report = (None, None)
    if (metadata.get("origin") == "files" and not change_is_archived(root, p, directory)
            and needs_native_scope_acceptance(root, runtime_inputs, enrollment)):
        scope_binding, scope_report = prepare_native_scope_acceptance(root, p, directory, metadata, result)
    writes = consumer_acceptance_writes(root, p, directory, enrollment, result, observations, scope_binding)
    if not change_is_archived(root, p, directory):
        prefix = directory.relative_to(root).as_posix()
        writes[f"{prefix}/{CONSUMER_RUNTIME_RECEIPT}"] = consumer_runtime_record(
            directory, metadata, result, runtime_inputs, scope_binding)
        if scope_report or not scope_binding:
            writes[f"{prefix}/{NATIVE_SCOPE_ACCEPTANCE}"] = scope_report
        if metadata.get("origin") == "files":
            writes[f"{prefix}/{NATIVE_DELIVERY}"] = dump(native_delivery_record(result, scope_binding)) if scope_binding else None
    if writes:
        transact(root, writes)
    if metadata.get("origin") == "files":
        return {"status": "PENDING", "change": change, "state": "native-archive-required",
                "message": "Delivery verification passed. Synchronize and archive using the repository's native workflow, then run the local check; the toolkit does not create ark.json or archive native changes."}
    archive = safe(root, p["paths"]["changes"] + "/archive/" + datetime.now(timezone.utc).strftime("%Y-%m-%d-") + change)
    if archive.exists():
        raise KitError("Archive destination already exists")
    if change_is_archived(root, p, directory):
        raise KitError("Change is already archived")
    metadata["state"] = "complete"
    metadata["completed_at"] = now()
    old_prefix = directory.relative_to(root).as_posix()
    new_prefix = archive.relative_to(root).as_posix()
    writes = {old_prefix + "/ark.json": dump(metadata)}
    for name in ("spec-sync.json", "evidence.json"):
        path = directory / name
        if not path.is_file():
            continue
        record = read_json(path)
        items = record.get("checks", {}).values() if name == "evidence.json" else [record]
        for item in items:
            artifact = item.get("artifact", "")
            if under(artifact, old_prefix):
                item["artifact"] = new_prefix + artifact[len(old_prefix):]
        writes[old_prefix + "/" + name] = dump(record)
    before = {relative: safe(root, relative).read_bytes() for relative in writes}
    transact(root, writes)
    archive.parent.mkdir(parents=True, exist_ok=True)
    try:
        directory.rename(archive)
    except OSError:
        transact(root, before)
        raise
    branch = (git(root, "symbolic-ref", "--short", "HEAD", optional=True) or b"detached").decode().strip()
    for pointer in safe(root, ".ai/runtime/contexts").glob("*.json"):
        item = read_json(pointer)
        if item.get("change") == change and item.get("branch", branch) == branch:
            pointer.unlink()
    return {"status": "PASS", "change": change, "state": "archived", "path": archive.relative_to(root).as_posix()}


def checkpoint(root, p, change, summary, next_step, blocked=False, paused=False):
    directory, metadata = change_at(root, p, change)
    state = "blocked" if blocked else "paused" if paused else "implementing"
    writes = {(directory / "checkpoint.md").relative_to(root).as_posix(): f"# Checkpoint: {change}\n\nStatus: {state}\nUpdated: {now()}\n\n## Completed / current state\n\n{summary}\n\n## Next step\n\n{next_step}\n"}
    if metadata.get("origin") != "files":
        metadata.update(state=state, updated_at=now())
        writes[(directory / "ark.json").relative_to(root).as_posix()] = dump(metadata)
    transact(root, writes)
    return {"status": "PENDING", "change": change, "state": state}


def doctor(root, p):
    findings = structure_findings(root, p)
    adapters = []
    for agent in p.get("agents", []):
        executable = shutil.which("claude" if agent == "claude" else agent)
        configured = False
        if agent in {"codex", "claude"}:
            config_path = ".codex/hooks.json" if agent == "codex" else ".claude/settings.json"
            settings = read_json(safe(root, config_path), {})
            hooks_map = settings.get("hooks", {})
            configured = all(any(is_kit_hook(h.get("command"), action, agent) for entry in hooks_map.get(event, []) for h in entry.get("hooks", [])) for event, action in (("SessionStart", "session"), ("Stop", "stop")))
        skill_delivery = p.get("skill_delivery", "repository")
        skill_files = all(safe(root, AGENT_DIRS[agent] + "/" + skill + "/SKILL.md").is_file() for skill in SKILLS) if skill_delivery == "repository" else None
        adapters.append({"agent": agent, "executable": executable, "skill_delivery": skill_delivery, "skill_files": skill_files, "live_loading": "NOT_VERIFIED", "hook_trust": "NOT_VERIFIED", "hooks": ("CONFIGURATION_ONLY" if configured else "NOT_CONFIGURED") if agent in {"codex", "claude"} else "NOT_IMPLEMENTED"})
    return {"status": overall(findings, []), "kit_version": VERSION, "mode": p["mode"], "python": sys.version.split()[0], "git": shutil.which("git"), "ark_on_path": shutil.which("ark"), "findings": findings, "adapters": adapters, "branch_protection": "NOT_VERIFIED", "checks_configured": len(p["checks"]), "capabilities": {"performance_protocol": 1}, "unconfirmed_command_candidates": [x for x in p.get("command_candidates", []) if not x.get("confirmed", False)], "baseline_findings": baseline_findings(root, p)}


def work_selection(root, p, changed=None, behavior=None, renames=(), consumer_changes=()):
    if changed is None:
        changed, renames = changed_diff(root)
    if behavior is None:
        behavior = [path for path in changed if is_behavior(path, p) and not excluded(path, p)]
        behavior = sorted(set(behavior) | managed_rename_paths(behavior, renames))
    candidates, catalog = [], []
    managed = set(behavior)
    documents = [path for path in changed if path not in managed and not is_behavior(path, p) and not excluded(path, p)]
    associations = p.get("change_associations", {})
    def owner(path):
        prefixes = [prefix for prefix in associations if under(path, prefix)]
        return associations[max(prefixes, key=len)] if prefixes else None
    for directory in change_directories(root, p, archived=True):
        metadata = read_json(directory / "ark.json") if (directory / "ark.json").is_file() else file_change_metadata(root, p, directory)
        relative = directory.relative_to(root).as_posix()
        active = not change_is_archived(root, p, directory)
        if active:
            catalog.append(metadata["id"])
        elif not any(under(path, relative) for path in changed):
            continue
        matched = [path for path in behavior if change_includes_path(metadata, path) and owner(path) in {None, metadata["id"]}]
        consumer_files = []
        linked = set()
        if active:
            if metadata.get("scope_source") != "repository":
                scope = [prefix for prefix in metadata["scope"] if prefix != "."]
                scoped_docs = [path for path in documents if in_scope(path, scope, metadata.get("scope_exclusions", ()))
                               and owner(path) in {None, metadata["id"]}]
                accepted_adrs = scoped_local_new_adrs(root, p, scoped_docs)
                consumer_files = scoped_docs if scoped_docs and behavior_plan(root, p, metadata["id"]).get("consumers") else accepted_adrs
            for name in ("design.md", "tasks.md"):
                wrapper = directory / name
                if wrapper.is_file():
                    source = proposal_field(wrapper.read_text(encoding="utf-8"), "Workflow-Source").strip("`")
                    if source and in_scope(source, (".",), metadata.get("scope_exclusions", ())):
                        linked.add(source)
        if (matched or consumer_files or linked.intersection(changed) or any(under(path, relative) for path in changed)
                or active and metadata["id"] in consumer_changes):
            row = {"id": metadata["id"], "path": relative, "files": matched, "scope": metadata["scope"],
                   "scope_source": metadata.get("scope_source", "declared")}
            if metadata.get("scope_exclusions"):
                row["scope_exclusions"] = metadata["scope_exclusions"]
            if consumer_files:
                row["consumer_files"] = consumer_files
            candidates.append(row)
    overlaps = {path: [item["id"] for item in candidates if path in item["files"] or path in item.get("consumer_files", [])]
                for path in behavior + documents}
    overlaps = {path: names for path, names in overlaps.items() if len(names) > 1}
    return {"candidates": candidates, "catalog": catalog, "overlaps": overlaps,
            "ambiguous": bool(overlaps), "changed_files": changed, "behavior_files": behavior}


def knowledge_navigation(root, p, changed):
    index = read_json(safe(root, p["paths"]["baseline"] + "/knowledge.json"), {"documents": {}})
    return [document for document, item in index["documents"].items()
            if item.get("state") != "obsolete" and (document in changed or item.get("decision") in changed
                                                     or any(path in changed for path in item.get("sources", {})))]


def verification_document(existing, generated):
    managed = VERIFY_START + "\n" + generated.rstrip() + "\n" + VERIFY_END
    if VERIFY_START not in existing and VERIFY_END not in existing:
        return existing + ("\n\n" if existing else "") + managed + "\n"
    if existing.count(VERIFY_START) != 1 or existing.count(VERIFY_END) != 1 or existing.index(VERIFY_END) < existing.index(VERIFY_START):
        return existing
    return existing[:existing.index(VERIFY_START)] + managed + existing[existing.index(VERIFY_END) + len(VERIFY_END):]


def verification_comparison_result(root, path):
    try:
        raw = safe(root, path).read_bytes()
        report = document_policy_json(raw)
        require_policy_schema(report)
    except (KitError, OSError, ValueError):
        return b"", {}
    return raw, report


def verification_comparison_records(root, directory, change, head):
    relative = directory.relative_to(root).as_posix()
    runs = safe(root, ".ai/runtime/runs")
    records = {}
    for folder in runs.iterdir() if runs.is_dir() else ():
        run = folder.name
        if not RUN_ID.fullmatch(run) or folder.is_symlink() or not folder.is_dir():
            continue
        raw, report = verification_comparison_result(root, f".ai/runtime/runs/{run}/result.json")
        if (report.get("run_id") != run or report.get("phase") not in VERIFICATION_PHASES
                or report.get("change") != change or report.get("source_ref") != head):
            continue
        if "change_path" in report and (report["change_path"] != relative or report.get("read_only_change") is True):
            continue  # Different Change location or a read-only verification.
        records[run] = (raw, report)
    return records


def verification_comparison_predecessors(run, report):
    previous = report.get("previous_verification_runs", [])
    if ("previous_verification_runs" in report) != ("change_path" in report):
        return None
    if (isinstance(previous, list)
            and all(isinstance(item, str) and RUN_ID.fullmatch(item) and item != run for item in previous)):
        return set(previous)
    return None


def verification_comparison_tips(records):
    edges = {run: verification_comparison_predecessors(run, report) or set() for run, (_, report) in records.items()}
    superseded = set().union(*edges.values())
    tips = set(records) - superseded
    reachable, pending = set(tips), list(tips)
    while pending:
        for previous in edges[pending.pop()] & records.keys() - reachable:
            reachable.add(previous)
            pending.append(previous)
    return tips if reachable == records.keys() else set(), superseded


def verification_document_run(root, directory, change):
    path = safe(root, (directory / "verify-report.md").relative_to(root).as_posix())
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    if VERIFY_START not in text and VERIFY_END not in text:
        return None
    _, _, tail = text.partition(VERIFY_START)
    block, _, _ = tail.partition(VERIFY_END)
    runs = re.findall(rf"(?m)^Run: ({RUN_ID.pattern})$", block)
    links = re.findall(rf"(?m)^Runtime evidence: `\.ai/runtime/runs/({RUN_ID.pattern})/result\.json`\.", block)
    if (text.count(VERIFY_START) != 1 or text.count(VERIFY_END) != 1
            or f"# Verification: {change}" not in block.splitlines() or len(runs) != 1 or runs != links):
        raise KitError(f"The managed verification document has an invalid run identity for {change}.")
    return runs[0]


def current_verification_comparison(root, directory, change, head):
    """Rejoin current verification projections with the surviving original receipts."""
    records = verification_comparison_records(root, directory, change, head)
    relative = (directory / "verification.json").relative_to(root).as_posix()
    mirror_bytes, mirror = verification_comparison_result(root, relative)
    mirror_run = mirror.get("run_id") if mirror.get("source_ref") == head and mirror.get("change") == change else None
    document_run = verification_document_run(root, directory, change)
    if not records and not (mirror_run and document_run and mirror_run != document_run):
        return {}
    tips, superseded = verification_comparison_tips(records)
    if len(tips) == 1:
        run, = tips
        raw, report = records[run]
        previously_seen = records.keys() | superseded
        # The raw receipt orders attempts. A surviving publication projection must
        # still identify its current tip, and an unknown competing reference blocks it.
        if (verification_comparison_predecessors(run, report) is not None
                and (mirror_bytes == raw or document_run == run)
                and all(reference is None or isinstance(reference, str) and reference in previously_seen
                        for reference in (mirror_run, document_run))):
            return report
    raise KitError(f"Cannot establish the latest verification receipt for {change}. Verify the Change again with the intended --base.")
def context(root, p, session="default"):
    selection = work_selection(root, p)
    declared = active(root, session)
    change = None
    if not selection["ambiguous"]:
        candidates = [item for item in selection["candidates"] if not change_is_archived(root, p, root / item["path"])]
        if len(candidates) == 1:
            change = candidates[0]["id"]
        elif declared:
            try:
                directory, metadata = change_at(root, p, declared)
                if not change_is_archived(root, p, directory) and metadata.get("state") != "complete" and not candidates:
                    change = declared
            except KitError:
                pass
    resume = None
    if change:
        directory, _ = change_at(root, p, change)
        resume = (directory / "checkpoint.md").relative_to(root).as_posix()
    return {"project": str(root), "mode": p["mode"], "active_change": change, "declared_change": declared,
            "selection": selection, "affected_knowledge": knowledge_navigation(root, p, selection["changed_files"]),
            "behavior_impact": behavior_impact(root, p, selection["changed_files"], scan_sources=False),
            "routing": {"facts": p["paths"]["baseline"], "behavior": p["paths"]["specs"], "decisions": p["paths"]["adr"], "work": p["paths"]["changes"]},
            "workflow": "Use OpenSpec, another development tool or direct conversation. Read relevant rules/evidence; run local checks before claiming delivery. No daily toolkit Skill or activation is required.",
            "resume": f"Read {resume} and actual diff." if resume else "Inspect candidate work and actual diff; overlapping scope stays ambiguous. No task is guessed from modification time.",
            "last_check": ".ai/runtime/last-check.json", "meaning": "Navigation and diff-based association; no tests, whole-repository inventory or semantic certification on startup"}


def impact(root, p, base=None):
    changed, renames = changed_diff(root, base)
    selection = work_selection(root, p, changed, renames=renames)
    affected = set(knowledge_navigation(root, p, selection["changed_files"]))
    documents = [item for item in knowledge_status(root, p)["documents"] if item["document"] in affected]
    result = {"status": "PENDING" if selection["ambiguous"] or any(item["freshness"] == "stale" for item in documents) else "PASS",
              "base": base, "selection": selection, "knowledge": documents, "behavior": behavior_impact(root, p, selection["changed_files"]), "created_at": now(),
              "meaning": "Path/hash impact candidates require semantic review; no automatic business conclusion"}
    atomic(safe(root, ".ai/runtime/last-impact.json"), dump(result))
    return result


def local_check(root, p, base=None, local=True):
    token = LOCAL_CHECK_COMPARISON.set(local)
    try:
        return scoped_local_check(root.resolve(), p, base, local)
    finally:
        LOCAL_CHECK_COMPARISON.reset(token)


def scoped_local_check(root, p, base, local):
    findings = structure_findings(root, p)
    documents = DocumentChecks(root, p, base) if local else None
    missing_base = documents and documents.comparison is None and documents.findings
    blocked = overall(findings, []) != "PASS" or bool(missing_base and documents.has_worktree)
    routing_base = None if missing_base and not documents.has_worktree else base
    result = ({"status": overall(findings, []), "findings": findings} if blocked
              else ci_verify(root, p, routing_base, local=local, documents=documents))
    result.setdefault("findings", findings)
    result.update(created_at=now(), execution="local" if local else "ci", base=base)
    result["business_checks_executed"] = bool(result.get("executed_check_count", 0))
    if documents:
        documents.report(result, can_run=not blocked)
        if documents.final_diff is not None and documents.routing is not None and documents.jobs:
            try:
                recheck_local_routing(root, p, documents, result)
            except (KitError, OSError, TypeError, ValueError) as exc:
                finding = {"status": "PENDING", "code": "routing-inputs-changed",
                           "message": f"Cannot verify business scope on the final diff: {exc}"}
                result.setdefault("changes", []).append(finding)
                result["status"] = overall([{"status": result["status"]}, finding], [])
    if documents and documents.diff is not None:
        changed = (documents.final_diff or documents.diff)[0]
    else:
        changed = [] if documents and documents.findings else changed_files(root, base)
    result["knowledge_review_candidates"] = knowledge_navigation(root, p, changed)
    result["behavior_review_candidates"] = behavior_impact(root, p, changed)
    if safe(root, ".ai/behavior-review.json").is_file() and not result.get("changes"):
        scoped = behavior_scope_findings(root, p, changed)
        result["findings"].extend(scoped)
        result["status"] = overall([{"status": result["status"]}, *scoped], [])
    delivery = any(item.get("phase") == "delivery" for item in result.get("changes", []))
    result["stage"] = "candidate-delivery" if delivery or result.get("behavior_files") or result.get("lightweight_files") else "structure-or-documents"
    if local and base:
        # Document diagnostics can leave changed empty without a proved comparison.
        has_final_paths = documents.final_diff is not None or (documents.diff is None and not documents.findings)
        final_paths = changed if has_final_paths else None
        if refresh := capability_index_check_refresh(root, p, base, final_paths):
            result["capability_index_refresh"] = refresh
    atomic(safe(root, ".ai/runtime/last-check.json"), dump(result))
    return result


def install_git_hook(root, p):
    """Opt-in local enforcement; custom hooks are never replaced or appended blindly."""
    location = git(root, "rev-parse", "--git-path", "hooks/pre-commit").decode().strip()
    path = Path(location)
    path = path if path.is_absolute() else root / path
    common = Path(git(root, "rev-parse", "--git-common-dir").decode().strip())
    common = common if common.is_absolute() else root / common
    if not (path.resolve().is_relative_to(root.resolve()) or path.resolve().is_relative_to(common.resolve())):
        raise KitError("A shared/global hooksPath is outside this repository; use its existing hook manager")
    if path.is_symlink() or path.parent.is_symlink():
        raise KitError("Refusing a symlinked Git hook path")
    command = shlex.quote(Path(sys.executable).as_posix())
    content = '#!/bin/sh\n# agent-repo-kit local check\nroot=$(git rev-parse --show-toplevel) || exit 1\nexec ' + command + ' "$root/hack/ai/ark.py" --repo "$root" check\n'
    if path.exists() and path.read_text(encoding="utf-8") != content:
        return {"status": "PENDING", "path": str(path), "message": "Existing custom hook preserved. Add the local check to its reachable execution path using the existing project hook manager."}
    atomic(path, content)
    path.chmod(path.stat().st_mode | 0o111)
    return {"status": "PASS", "path": str(path), "meaning": "Local pre-commit check installed; remote hosting and CI are unnecessary. Git hooks can be bypassed and are not server protection."}


def lightweight_input_signature(root, p, base):
    """Bind candidate bytes/modes and the lightweight declarations themselves."""
    paths = set(changed_files(root, base))
    paths.update(path.relative_to(root).as_posix() for path in safe(root, ".ai/notes").glob("*.json"))
    inputs = {}
    for relative in sorted(paths):
        path = safe(root, relative)
        inputs[relative] = ({"sha256": digest(path.read_bytes()), "executable": bool(path.stat().st_mode & 0o111)}
                            if path.is_file() else None)
    return {"fingerprint": fingerprint(root, p), "inputs": inputs}


def local_verification_routing(root, p, changed, renames, comparison):
    """Resolve local scope and current gates without running or publishing checks."""
    accepted = stored_consumer_acceptances(root)
    active = (read_json(directory / "ark.json") if (directory / "ark.json").is_file()
              else file_change_metadata(root, p, directory) for directory in change_directories(root, p))
    changed, renames = delivery_consumer_diff(root, p, active, (changed, renames), accepted)
    immutable = []
    for relative in changed:
        old = git(root, "show", f"{comparison}:{relative}", optional=True)
        if old is None:
            continue
        path = safe(root, relative)
        new = path.read_bytes() if path.is_file() else b""
        if under(relative, p["paths"]["changes"] + "/archive") and old != new:
            immutable.append({"status": "FAIL", "code": "archive-history", "message": f"Archived history changed; add a supplemental change: {relative}"})
        if (under(relative, p["paths"]["baseline"] + "/raw") or under(relative, evidence_root(p))) and old != new:
            immutable.append({"status": "FAIL", "code": "raw-history", "message": f"Historical raw evidence changed: {relative}"})
    immutable.extend(accepted_adr_findings(root, p, changed))
    authority = performance_authority(root, p, comparison)
    plans = active_performance_paths(root, p, changed)
    performance_paths_changed = performance_changed_paths(p, authority, changed, renames, plans)
    consumer_history, verified = continuity_global_findings(root, p, changed, accepted)
    immutable.extend(consumer_history)
    drift = consumer_runtime_drift(root, p, accepted, verified)
    changed = sorted(set(changed) | (set().union(*drift.values()) - {POLICY}))
    consumer_paths = continuity_changed_paths(root, p, changed, renames, accepted)
    governed = performance_paths_changed | consumer_paths
    behavior = candidate_behavior_paths(root, p, changed, comparison, renames, governed=governed)
    lightweight = set()
    for path in safe(root, ".ai/notes").glob("*.json"):
        if path.relative_to(root).as_posix() not in changed:
            continue
        note = read_json(path)
        if not note.get("reason") or not note.get("reviewer") or note.get("kind") not in {"docs", "mechanical", "test-only"}:
            continue
        for relative, expected in note.get("files", {}).items():
            target = safe(root, relative)
            actual = digest(target.read_bytes()) if target.is_file() else None
            if actual == expected:
                lightweight.add(relative)
    protected = ({path for path in lightweight if matching_artifact_rules(p, [path])}
                 | managed_rename_paths(behavior, renames) | governed)
    lightweight -= protected
    behavior = [relative for relative in behavior if relative not in lightweight]
    consumer_changes = scoped_consumer_drift_changes(root, p, changed, accepted, verified, drift)
    selection = work_selection(root, p, changed, behavior, consumer_changes=consumer_changes)
    candidates = [item["id"] for item in selection["candidates"]]
    uncovered = [path for path in behavior if not any(path in item["files"] for item in selection["candidates"])]
    results = list(immutable) + delivery_knowledge_findings(root, p, changed)
    return {"changed": changed, "accepted": accepted, "authority": authority, "drift": drift,
            "behavior": behavior, "lightweight": lightweight, "selection": selection,
            "candidates": candidates, "uncovered": uncovered, "findings": results}


def local_routing_binding(root, routing):
    scope_inputs = {path for path in routing["changed"]
                    if any(under(path, candidate["path"]) for candidate in routing["selection"]["candidates"])}
    files = set(routing["behavior"]) | routing["lightweight"] | scope_inputs
    return {"inputs": {path: document_file_state(root, path) for path in files},
            "candidates": routing["selection"]["candidates"], "overlaps": routing["selection"]["overlaps"],
            "drift": routing["drift"]}


def uncovered_behavior_findings(routing):
    if not routing["uncovered"]:
        return []
    return [{"status": "FAIL", "code": "untracked-behavior-change", "message":
             f"Behavior/configuration changes need a scoped active or newly archived change: {routing['uncovered']}"}]


def wrong_classification(root, p, candidate):
    change = candidate["id"]
    if candidate["files"] and change_at(root, p, change)[1]["kind"] == "docs":
        return {"status": "FAIL", "code": "classification", "message":
                f"{change} is marked docs but intersects behavior/configuration changes."}
    return None


def recheck_local_routing(root, p, documents, result):
    """Reapply the business gates to final files while keeping actual runs intact."""
    changed, renames = documents.final_diff
    routing = local_verification_routing(root, p, changed, renames, documents.comparison)
    findings = routing["findings"]
    selection = routing["selection"]
    if selection["ambiguous"]:
        result.update(code="ambiguous-change", candidates=routing["candidates"], overlaps=selection["overlaps"])
        findings.append({"status": "PENDING", "code": "ambiguous-change",
                         "message": "Overlapping work scopes match the final diff; clarify associations without guessing."})
    else:
        findings += uncovered_behavior_findings(routing)
        findings += [finding for candidate in selection["candidates"] if (finding := wrong_classification(root, p, candidate))]
    if local_routing_binding(root, routing) != documents.routing:
        findings.append({"status": "PENDING", "code": "routing-inputs-changed",
                         "message": "Business verification inputs or scope changed during local checks; verify the final diff."})
    result.update(behavior_files=routing["behavior"], status=overall([{"status": result["status"]}, *findings], []))
    previous = result.setdefault("changes", [])
    previous.extend(finding for finding in findings if finding not in previous)


def ci_verify(root, p, base, local=False, documents=None):
    """Re-execute candidate changes; never trust committed verification reports."""
    if (not base or set(base) == {"0"}) and not local:
        raise KitError("CI requires a real comparison base; configure the main-branch base for an initial push.")
    changed, renames = documents.diff if documents and documents.diff is not None else changed_diff(root, base)
    without_git = git(root, "rev-parse", "--is-inside-work-tree", optional=True) is None
    if local and without_git:
        changed = local_verification_paths(root, p)
    comparison = (documents.comparison if documents and documents.diff is not None else
                  git(root, "merge-base", base, "HEAD").decode().strip() if base else "HEAD")
    routing = local_verification_routing(root, p, changed, renames, comparison)
    changed, accepted, authority, drift = (routing[key] for key in ("changed", "accepted", "authority", "drift"))
    behavior, lightweight, selection, candidates, results = (routing[key] for key in
        ("behavior", "lightweight", "selection", "candidates", "findings"))
    existing_performance, current_performance, _ = authority
    if documents and documents.diff is not None:
        documents.routing = local_routing_binding(root, routing)
    if selection["ambiguous"]:
        return {"status": overall(results + [{"status": "PENDING"}], []), "code": "ambiguous-change",
                "message": "Overlapping work scopes match the same real diff; clarify associations without guessing.",
                "changes": results, "candidates": candidates, "overlaps": selection["overlaps"],
                "behavior_files": behavior, "executed_check_count": 0}
    executed_count = 0
    handled_drift = set()
    results += uncovered_behavior_findings(routing)
    for candidate in selection["candidates"]:
        change = candidate["id"]
        affects_behavior = bool(candidate["files"])
        if finding := wrong_classification(root, p, candidate):
            results.append(finding)
        else:
            peers = [item for item in selection["candidates"] if item["id"] != change]
            plan = behavior_plan(root, p, change)
            directory, _ = change_at(root, p, change)
            prefix = directory.relative_to(root).as_posix()
            edited_protocol = any(f"{prefix}/{name}" in changed for name in ("behavior-plan.json", "performance-baselines.json"))
            frozen_protocol = edited_protocol and any(performance_receipts(root, p, directory, change))
            verified_adrs = scoped_local_new_adrs(root, p, candidate.get("consumer_files", []))
            has_delivery_obligations = bool(plan.get("consumers") or performance_plan(plan) or frozen_protocol or verified_adrs)
            report = verify(root, p, "delivery" if affects_behavior or has_delivery_obligations else "specification", change, base, peer_scopes=peers,
                            candidate_paths=candidate["files"], documents=documents,
                            read_only_change=bool(documents and documents.jobs))
            executed_count += sum(item["status"] in {"PASS", "FAIL"} and "argv" in item for item in report["checks"])
            row = {"status": report["status"], "change": change, "phase": report["phase"], "run_id": report["run_id"], "checks": report["checks"], "findings": report["findings"]}
            if "performance" in report:
                row.update(performance=report["performance"], fingerprint=report["fingerprint"])
            if "inherited_consumers" in report:
                row["inherited_consumers"] = report["inherited_consumers"]
            if report["status"] == "PASS" and report.get("consumer_original_sha256") and not change_is_archived(root, p, directory):
                handled_drift.update(tuple(item["old"]) for item in report["consumer_transitions"])
            results.append(row)
    for consumer, case, identity in sorted(drift.keys() - handled_drift):
        results.append({"status": "FAIL", "code": "inherited-consumer", "message":
                        f"Accepted observation inputs for {consumer} case {case} changed without a verified scoped replacement.",
                        "paths": sorted(drift[(consumer, case, identity)])})
    if not any(row.get("phase") == "delivery" for row in results):
        relevant = performance_obligations(authority, changed, local_origin=without_git)
        results.extend(unproven_performance(root, *authority, relevant))
        if any(current_performance.get(identity) != old for identity, old in existing_performance.items()):
            results.append({"status": "FAIL", "code": "performance-current-policy",
                            "message": "An accepted performance agreement was changed or removed without a scoped Change and decision."})
    light_checks = []
    light_findings = []
    if lightweight:
        run_dir = safe(root, ".ai/runtime/runs/light-" + uuid.uuid4().hex[:12])
        run_dir.mkdir(parents=True)
        start_signature = lightweight_input_signature(root, p, base)
        for check in p["checks"]:
            if performance_collector(check) or "delivery" not in check.get("phases", ["ready", "delivery"]):
                continue
            if check.get("type", "command") == "command":
                light_checks.append(documents.run(check, run_dir, reuse=True) if documents else run_check(root, check, run_dir))
            elif check.get("required", True):
                light_checks.append({"name": check["name"], "required": True, "status": "NOT_RUN", "reason": "Required outside verification needs a scoped change/evidence record."})
        if documents:
            light_checks = documents.retain_checks(light_checks, run_dir.name)
        if lightweight_input_signature(root, p, base) != start_signature:
            light_findings.append({"status": "FAIL", "code": "inputs-changed",
                                   "message": "Lightweight verification inputs changed while checks were running; inspect the resulting diff and rerun on the reviewed inputs."})
        results += light_findings
        atomic(run_dir / "result.json", dump({"checks": light_checks, "findings": light_findings,
                                               "fingerprint": start_signature["fingerprint"], "inputs": start_signature["inputs"],
                                               "status": overall(light_findings, light_checks)}))
    results += delivery_knowledge_findings(root, p, changed)
    light_count = sum(item["status"] in {"PASS", "FAIL"} and "reused_run_id" not in item for item in light_checks)
    return {"status": overall(results, light_checks), "execution": "local" if local else "ci", "base": base, "executed_check_count": executed_count + light_count, "behavior_files": behavior, "lightweight_files": sorted(lightweight), "lightweight_checks": light_checks, "lightweight_findings": light_findings, "changes": results, "control_review": "Review lightweight declarations and policy/runtime/CI/manifest changes independently; repository-controlled checks are not a security boundary."}


def note_change(root, p, scope, kind, reason, reviewer, base=None):
    for relative in scope:
        if relative != ".":
            safe(root, relative)
    candidates = changed_files(root, base)
    if git(root, "rev-parse", "--is-inside-work-tree", optional=True) is None:
        candidates = list(inventory_files(root, p))
    files = {}
    for relative in candidates:
        if any(under(relative, prefix) for prefix in scope) and not excluded(relative, p):
            path = safe(root, relative)
            files[relative] = digest(path.read_bytes()) if path.is_file() else None
    if not files or not reason.strip() or not reviewer.strip():
        raise KitError("A lightweight note needs changed in-scope files, an actual nonbehavior rationale, and a reviewer identity")
    identifier = uuid.uuid4().hex[:12]
    relative = ".ai/notes/" + identifier + ".json"
    atomic(safe(root, relative), dump({"schema_version": 1, "kind": kind, "reason": reason, "reviewer": reviewer, "created_at": now(), "files": files, "meaning": "Reviewed nonbehavior declaration, not automatic semantic classification. CI reruns configured project checks."}))
    return {"status": "PASS", "meaning": "Lightweight declaration recorded; verification is separate", "note": relative, "files": sorted(files)}


def hook(root, p, action, agent, payload):
    session = str(payload.get("session_id", "default"))
    if action == "session":
        # No scanning, model call, business tests, or mutation on session startup.
        return {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": dump(context(root, p, session))}}
    if payload.get("stop_hook_active"):
        return {}
    declared = active(root, session)
    navigation = context(root, p, session)
    change = navigation["active_change"]
    if navigation["selection"]["ambiguous"]:
        return {"systemMessage": "Several work items overlap the actual diff. Keep a pending handoff and clarify association; no automatic selection or forced continuation."}
    if not change:
        return {"systemMessage": "Behavior differences need scoped work and local verification before declaring delivery. Save a checkpoint when pausing."} if navigation["selection"]["behavior_files"] else {}
    try:
        directory, metadata = change_at(root, p, change)
    except KitError:
        return {}
    checkpoint_path = directory / "checkpoint.md"
    state_text = checkpoint_path.read_text(encoding="utf-8") if checkpoint_path.is_file() else ""
    if metadata.get("state") in {"blocked", "paused"} or re.search(r"(?m)^Status:\s*(blocked|paused)\s*$", state_text):
        return {}
    verification = read_json(directory / "verification.json", {})
    fresh = verification.get("phase") == "delivery" and verification.get("status") == "PASS" and verification.get("fingerprint") == fingerprint(root, p, change)
    if fresh:
        return {}
    reason = f"Change {change} has no fresh PASS delivery verification. Run repository checks using the selected development workflow or save a blocked/pending checkpoint; do not declare the whole change complete."
    if p.get("hook_mode") != "enforce" or not declared:
        return {"systemMessage": reason}
    # At most one continuation for a session+turn, even if the model changes files.
    token = digest((session + "\0" + str(payload.get("turn_id", "turn"))).encode())[:24]
    marker = safe(root, ".ai/runtime/hook-stops/" + token + ".json")
    if marker.exists():
        return {"systemMessage": reason + " Automatic continuation already used; leaving a recoverable pending task."}
    atomic(marker, dump({"change": change, "created_at": now(), "fingerprint": fingerprint(root, p, change)}))
    return {"decision": "block", "reason": reason}


def replay_compare(root, before, after, ignored=None, reason=None):
    """Compare recorded JSON results; normalization is explicit and never edits inputs."""
    left, right = read_json(safe(root, before)), read_json(safe(root, after))
    raw_equal = left == right
    ignored = ignored or []
    if ignored and (not isinstance(reason, str) or not reason.strip()):
        raise KitError("Normalization requires a concrete nonbusiness-field reason")
    for pointer in ignored:
        parts = pointer.split("/")[1:] if pointer.startswith("/") else []
        if len(parts) < 2 or any(part in {"", "id", "input"} for part in parts):
            raise KitError("Normalize specific output leaf fields using JSON pointers; never IDs, inputs or the whole result")
        for value in (left, right):
            parent = value
            try:
                for encoded in parts[:-1]:
                    part = encoded.replace("~1", "/").replace("~0", "~")
                    parent = parent[int(part)] if isinstance(parent, list) else parent[part]
                key = parts[-1].replace("~1", "/").replace("~0", "~")
                item = parent[int(key)] if isinstance(parent, list) else parent[key]
                if isinstance(item, (list, dict)):
                    raise KitError("Normalization cannot remove a container")
                if isinstance(parent, list):
                    parent[int(key)] = "<explicitly-normalized>"
                else:
                    parent[key] = "<explicitly-normalized>"
            except (KeyError, IndexError, ValueError, TypeError) as exc:
                raise KitError("Normalization pointer must exist in both results: " + pointer) from exc
    return {"status": "PASS" if left == right else "FAIL", "raw_equal": raw_equal, "normalization": {"pointers": ignored, "reason": reason},
            "before_sha256": digest(safe(root, before).read_bytes()), "after_sha256": digest(safe(root, after).read_bytes()),
            "meaning": "JSON result equality under the declared normalization; not proof of complete behavioral coverage"}


def parser():
    ap = argparse.ArgumentParser(prog="ark", description="Agent Repo Kit: initialize once, keep evidence and checks current.")
    ap.add_argument("--version", action="version", version=VERSION)
    ap.add_argument("--repo", help="Repository/worktree root; defaults to discovery from cwd")
    sub = ap.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init")
    init.add_argument("path", nargs="?", default=".")
    init.add_argument("--mode", choices=["auto", "new", "existing"], default="auto")
    init.add_argument("--agents", help="Comma-separated adapters; defaults to all for new installs and preserves existing selection on repeat")
    init.add_argument("--hooks", action="store_true")
    init.add_argument("--ci", choices=["github"])
    init.add_argument("--upgrade", action="store_true")
    init.add_argument("--path", action="append", dest="mappings", help="Reuse an existing asset location: KEY=repository-relative-path")
    sub.add_parser("doctor")
    entry = sub.add_parser("entry").add_subparsers(dest="operation", required=True)
    entry.add_parser("refresh")
    entry.add_parser("status")
    onboarding = sub.add_parser("onboarding-status")
    onboarding.add_argument("--record", action="store_true", help="Persist a fresh final declaration check after all artifact/audit edits; does not run business tests")
    openspec = sub.add_parser("openspec").add_subparsers(dest="operation", required=True)
    openspec.add_parser("refresh")
    openspec.add_parser("status")
    openspec_review = openspec.add_parser("record")
    openspec_review.add_argument("--reviewer", required=True)
    ctx = sub.add_parser("context")
    ctx.add_argument("--session", default="default")
    affected = sub.add_parser("impact")
    affected.add_argument("--base")
    explanation = sub.add_parser("explain")
    explanation.add_argument("identity")
    rules = sub.add_parser("rules").add_subparsers(dest="operation", required=True)
    rules.add_parser("status")
    rules.add_parser("record").add_argument("--reviewer", required=True)
    external = sub.add_parser("external").add_subparsers(dest="operation", required=True)
    external.add_parser("status")
    external_record_parser = external.add_parser("record")
    external_record_parser.add_argument("--document", required=True)
    external_record_parser.add_argument("--reviewer", required=True)
    sub.add_parser("install-git-hook")
    baseline = sub.add_parser("baseline").add_subparsers(dest="operation", required=True)
    baseline.add_parser("inventory")
    capability = baseline.add_parser("capability-index", help="Read the reviewed business capability index")
    capability.add_argument("--write", action="store_true", help="Refresh the adopted Markdown block")
    capability.add_argument("--base", help="Use an explicit Git comparison baseline for document input protection")
    discover_scan_parser = baseline.add_parser("discover")
    discover_scan_parser.add_argument("--source", help="Page clues for one current production input")
    discover_scan_parser.add_argument("--offset", type=int, default=0)
    discover_scan_parser.add_argument("--limit", type=int, default=64)
    discover_scan_parser.add_argument("--expected-index-sha256", help="Previous page identity; required for continuation")
    baseline.add_parser("counterexamples", help="Preview behavior challenge, assertion and native case mappings")
    baseline_verify_parser = baseline.add_parser("verify")
    baseline_verify_parser.add_argument("--counterexamples", action="store_true", help="Verify mapped counterexample cases and retain per-unit evidence")
    baseline_verify_parser.add_argument("--check", action="extend", nargs="+", dest="selected",
                                               help="Configured check names; repeat for more groups, omit to run all configured checks")
    next_work = baseline.add_parser("next")
    next_work.add_argument("--record", action="store_true")
    next_work.add_argument("--compact", action="store_true")
    task = baseline.add_parser("behavior-tasks").add_subparsers(dest="task_action", required=True)
    for action in ("open", "status", "start", "resume", "finish"):
        step = task.add_parser(action)
        if action in ("start", "resume", "finish"):
            step.add_argument("--capability", required=True)
            step.add_argument("--stage", choices=GENERATION_STAGES, required=True)
        if action in ("resume", "finish"):
            step.add_argument("--attempt", required=True)
    packet = baseline.add_parser("work-packet")
    packet.add_argument("--capability", help="Existing capability ID; omitted selects accessible pending work")
    packet.add_argument("--max-source-bytes", type=int, default=12000)
    packet.add_argument("--max-excerpts", type=int, default=8)
    packet.add_argument("--record", action="store_true", help="Save navigation only; never record semantic approval")
    challenge_pkt = baseline.add_parser("challenge-packet")
    challenge_pkt.add_argument("--capability")
    challenge_pkt.add_argument("--max-source-bytes", type=int, default=24000)
    challenge_pkt.add_argument("--max-excerpts", type=int, default=16)
    challenge_pkt.add_argument("--output", help="Optional repo-relative path to write the self-contained challenge packet JSON")
    source_slice = baseline.add_parser("source-slice")
    source_slice.add_argument("--source", required=True)
    source_slice.add_argument("--start", type=int, default=1)
    source_slice.add_argument("--lines", type=int, default=80)
    source_slice.add_argument("--expected-sha256")
    case_drafts = baseline.add_parser("case-drafts")
    case_drafts.add_argument("--capability", required=True)
    case_drafts.add_argument("--offset", type=int, default=0)
    case_drafts.add_argument("--limit", type=int, default=32)
    case_drafts.add_argument("--expected-index-sha256")
    baseline.add_parser("discovery-status")
    baseline.add_parser("readback-questions").add_argument("--document", help="Optional additional Scenario questions; copies source-case stimuli from the recorded map")
    readback = baseline.add_parser("readback-open")
    readback.add_argument("--id", required=True)
    readback.add_argument("--document", required=True)
    readback.add_argument("--reviewer", required=True)
    readback.add_argument("--mode", choices=["same-agent-separate-pass", "separate-context-attested"], default="same-agent-separate-pass")
    readback.add_argument("--allow-partial", action="store_true", help="Allow unasked source cases explicitly; whole coverage stays PENDING")
    for operation in ("readback-predict", "readback-judge"):
        readback = baseline.add_parser(operation)
        readback.add_argument("--id", required=True)
        readback.add_argument("--document", required=True)
        readback.add_argument("--reviewer", required=True)
    baseline.add_parser("readback-status").add_argument("--id")
    discover = baseline.add_parser("discovery-record")
    discover.add_argument("--document", required=True)
    discover.add_argument("--reviewer", required=True)
    review = baseline.add_parser("review")
    review.add_argument("--document", required=True)
    review.add_argument("--files", nargs="+", required=True)
    review.add_argument("--reviewer", required=True)
    baseline.add_parser("validate")
    baseline.add_parser("status")
    baseline.add_parser("index-refresh")
    coverage = baseline.add_parser("coverage-record")
    coverage.add_argument("--document", required=True)
    coverage.add_argument("--reviewer", required=True)
    baseline.add_parser("coverage-status")
    behavior = baseline.add_parser("behavior-record")
    behavior.add_argument("--document", required=True)
    behavior.add_argument("--reviewer", required=True)
    compact = baseline.add_parser("behavior-compact")
    compact.add_argument("--document", required=True)
    compact.add_argument("--write", action="store_true")
    compile_parser = baseline.add_parser("behavior-compile")
    compile_parser.add_argument("--draft", required=True)
    compile_parser.add_argument("--output", help="Target behavior inventory path; defaults to mapped baseline/behavior-inventory.json")
    compile_parser.add_argument("--write", action="store_true")
    bind = baseline.add_parser("behavior-bind-readback")
    bind.add_argument("--document", required=True)
    bind.add_argument("--id", required=True)
    view = baseline.add_parser("behavior-view")
    view.add_argument("--document", required=True)
    view.add_argument("--output", required=True)
    view.add_argument("--kind", choices=["contract", "cases"], required=True)
    view.add_argument("--unit", action="append", default=[])
    view.add_argument("--write", action="store_true")
    pair = baseline.add_parser("behavior-refresh-views")
    for flag in ("document", "contract", "cases"):
        pair.add_argument("--" + flag, required=True)
    pair.add_argument("--unit", action="append", default=[])
    baseline.add_parser("behavior-status")
    candidate = baseline.add_parser("behavior-change-record")
    candidate.add_argument("--change", required=True)
    candidate.add_argument("--report", required=True)
    candidate.add_argument("--reviewer", required=True)
    spec_status = baseline.add_parser("spec-status")
    spec_status.add_argument("--scope", nargs="+", help="Limit contract source/document scope; omitted means all registered contracts")
    audit = baseline.add_parser("audit-record")
    audit.add_argument("--report", required=True)
    audit.add_argument("--files", nargs="+", required=True)
    audit.add_argument("--artifacts", nargs="+", required=True)
    audit.add_argument("--reviewer", required=True)
    audit_status = baseline.add_parser("audit-status")
    audit_status.add_argument("--report", help="Limit to one audit; otherwise inspect all recorded audit scopes")
    register = baseline.add_parser("register")
    register.add_argument("--kind", choices=["module", "contract", "cases"], required=True)
    register.add_argument("--document", required=True)
    register.add_argument("--files", nargs="+", required=True)
    register.add_argument("--reviewer", required=True)
    for operation in ("promote", "retire"):
        transition = baseline.add_parser(operation)
        transition.add_argument("--document", required=True)
        transition.add_argument("--decision", required=True)
        transition.add_argument("--reviewer", required=True)
        if operation == "promote": transition.add_argument("--requirements", nargs="+", required=True)
    decision = sub.add_parser("decision").add_subparsers(dest="operation", required=True)
    question = decision.add_parser("add")
    question.add_argument("--id", required=True)
    question.add_argument("--category", choices=["fact", "behavior-decision", "design-task", "validation-gate"], required=True)
    question.add_argument("--question", required=True)
    question.add_argument("--scope", nargs="+", required=True)
    question.add_argument("--options", nargs="+")
    question.add_argument("--recommendation")
    question.add_argument("--owner")
    resolution = decision.add_parser("resolve")
    resolution.add_argument("--id", required=True)
    resolution.add_argument("--outcome", required=True)
    resolution.add_argument("--reviewer", required=True)
    resolution.add_argument("--evidence", nargs="+", required=True)
    decision.add_parser("list")
    decision.add_parser("migrate", help="Inspect or explicitly authorize exact existing Kit v1 decision files").add_argument("--confirm")
    change = sub.add_parser("change").add_subparsers(dest="operation", required=True)
    new = change.add_parser("new")
    new.add_argument("id")
    new.add_argument("--kind", choices=["feature", "fix", "refactor", "maintenance", "docs"], required=True)
    new.add_argument("--scope", nargs="+", required=True)
    new.add_argument("--requirements", nargs="*", default=[])
    new.add_argument("--remove-requirements", nargs="*", default=[])
    inspect = change.add_parser("inspect")
    inspect.add_argument("--base")
    for name in ("activate", "status", "close", "record-sync"):
        item = change.add_parser(name)
        item.add_argument("id")
        if name == "activate":
            item.add_argument("--session", default="default")
        if name == "record-sync":
            item.add_argument("--artifact", required=True)
            item.add_argument("--reviewer", required=True)
            item.add_argument("--method", choices=["native", "reviewed"], default="reviewed")
    verify_parser = sub.add_parser("verify")
    verify_parser.add_argument("--phase", choices=VERIFICATION_PHASES, default="structure")
    verify_parser.add_argument("--change")
    verify_parser.add_argument("--base")
    verify_parser.add_argument("--check", action="append", dest="selected")
    spec = sub.add_parser("spec").add_subparsers(dest="operation", required=True)
    validate = spec.add_parser("validate")
    validate.add_argument("--change")
    replay = sub.add_parser("replay")
    replay.add_argument("--before", required=True)
    replay.add_argument("--after", required=True)
    replay.add_argument("--ignore-pointer", action="append", dest="ignored")
    replay.add_argument("--normalization-reason", dest="reason")
    ci = sub.add_parser("ci")
    ci.add_argument("--base", required=True)
    check = sub.add_parser("check", help="Run repository checks locally; no hosted service or CI is needed")
    check.add_argument("--base", help="Optional Git comparison base; defaults to the current worktree diff")
    note = sub.add_parser("note")
    note.add_argument("--scope", nargs="+", required=True)
    note.add_argument("--kind", choices=["docs", "mechanical", "test-only"], required=True)
    note.add_argument("--reason", required=True)
    note.add_argument("--reviewer", required=True)
    note.add_argument("--base")
    evidence = sub.add_parser("evidence")
    evidence.add_argument("--change", required=True)
    evidence.add_argument("--check", required=True)
    evidence.add_argument("--artifact", required=True)
    evidence.add_argument("--reviewer", required=True)
    evidence.add_argument("--status", choices=["PASS", "FAIL"], required=True)
    evidence.add_argument("--summary", required=True)
    cp = sub.add_parser("checkpoint")
    cp.add_argument("--change", required=True)
    cp.add_argument("--summary", required=True)
    cp.add_argument("--next", dest="next_step", required=True)
    pause = cp.add_mutually_exclusive_group()
    pause.add_argument("--blocked", action="store_true")
    pause.add_argument("--paused", action="store_true")
    hk = sub.add_parser("hook")
    hk.add_argument("action", choices=["session", "stop"])
    hk.add_argument("--agent", choices=["codex", "claude"], required=True)
    sub.add_parser("engineering-status")
    return ap


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = parser().parse_args(argv)
    payload = {}
    try:
        if args.command == "hook":
            raw = sys.stdin.read(1024 * 1024)
            payload = json.loads(raw) if raw.strip() else {}
            if not isinstance(payload, dict):
                raise KitError("Hook input must be a JSON object")
        if args.command == "init":
            root = Path(args.repo or args.path).expanduser().resolve()
            result = init_repo(root, args.mode, args.agents.split(",") if args.agents else None, args.hooks, bool(args.ci), args.upgrade, path_overrides=parse_paths(args.mappings))
        else:
            root = root_at(args.repo or payload.get("cwd") or Path.cwd())
            p = policy_at(root)
            if args.command == "hook":
                result = hook(root, p, args.action, args.agent, payload)
            elif args.command == "doctor":
                result = doctor(root, p)
            elif args.command == "engineering-status":
                result = engineering_status(root, p)
            elif args.command == "entry":
                with lock(root):
                    result = entry_refresh(root, p) if args.operation == "refresh" else entry_status(root, p)
            elif args.command == "onboarding-status":
                with lock(root):
                    result = onboarding_status(root, p, args.record)
            elif args.command == "openspec":
                with lock(root):
                    if args.operation == "refresh": result = openspec_refresh(root, p)
                    elif args.operation == "record": result = openspec_record(root, p, args.reviewer)
                    else:
                        findings = openspec_config_findings(root, p)
                        result = {"status": overall(findings, []), "applicable": openspec_applicable(root, p), "findings": findings, "native_validation": "NOT_ASSESSED", "meaning": "Bounded content guards and declared source-backed configuration currency; not a YAML parser or proof native CLI read/validation ran."}
            elif args.command == "context":
                result = context(root, p, args.session)
            elif args.command == "impact":
                result = impact(root, p, args.base)
            elif args.command == "explain":
                result = explain(root, p, args.identity)
            elif args.command == "rules":
                with lock(root):
                    result = rule_record(root, p, args.reviewer) if args.operation == "record" else rule_status(root, p)
            elif args.command == "external":
                with lock(root):
                    result = external_record(root, p, args.document, args.reviewer) if args.operation == "record" else external_status(root, p)
            elif args.command == "install-git-hook":
                result = install_git_hook(root, p)
            elif args.command == "verify":
                with lock(root, "verification"):
                    result = verify(root, p, args.phase, args.change, args.base, args.selected)
            elif args.command == "replay":
                result = replay_compare(root, args.before, args.after, args.ignored, args.reason)
            elif args.command == "spec":
                findings = structure_findings(root, p)
                if args.change:
                    findings += change_findings(root, p, args.change, "specification")
                result = {"status": overall(findings, []), "stage": "specification-structure", "findings": findings, "business_checks_executed": False}
            elif args.command in {"ci", "check"}:
                with lock(root, "verification"):
                    result = local_check(root, p, args.base, local=args.command == "check")
            elif args.command == "note":
                with lock(root):
                    result = note_change(root, p, args.scope, args.kind, args.reason, args.reviewer, args.base)
            elif args.command == "baseline" and args.operation == "capability-index":
                result = capability_index(root, p, args.write, args.base)
            elif args.command == "baseline" and args.operation == "verify":
                result = baseline_verify(root, p, args.selected, args.counterexamples)
            elif args.command == "baseline" and args.operation == "counterexamples":
                result = counterexample_results(counterexample_plan(root, p))
            elif args.command == "baseline" and args.operation == "behavior-tasks":
                with generation_lock(root):
                    result = generation_tasks(root, p, args.task_action, getattr(args, "capability", None),
                                              getattr(args, "stage", None), getattr(args, "attempt", None))
            elif args.command == "baseline":
                with lock(root):
                    if args.operation == "inventory":
                        result = baseline_inventory(root, p)
                    elif args.operation == "discover":
                        result = discovery_page(root, p, args.source, args.offset, args.limit, args.expected_index_sha256) if args.source else discovery_scan(root, p)
                    elif args.operation == "source-slice":
                        result = baseline_source_slice(root, p, args.source, args.start, args.lines, args.expected_sha256)
                    elif args.operation == "case-drafts":
                        result = baseline_case_drafts(root, p, args.capability, args.offset, args.limit, args.expected_index_sha256)
                    elif args.operation == "next":
                        result = baseline_next(root, p, args.record, args.compact)
                    elif args.operation == "work-packet":
                        result = baseline_work_packet(root, p, args.capability, args.max_source_bytes, args.max_excerpts, args.record)
                    elif args.operation == "challenge-packet":
                        result = baseline_challenge_packet(root, p, args.capability, args.max_source_bytes, args.max_excerpts, args.output)
                    elif args.operation == "readback-questions":
                        result = readback_questions(root, p, args.document)
                    elif args.operation == "readback-open":
                        result = readback_open(root, p, args.id, args.document, args.reviewer, args.mode, args.allow_partial)
                    elif args.operation in {"readback-predict", "readback-judge"}:
                        result = readback_record(root, p, args.id, args.document, args.reviewer, args.operation == "readback-judge")
                    elif args.operation == "readback-status":
                        result = readback_status(root, p, args.id)
                    elif args.operation == "discovery-status":
                        result = discovery_status(root, p)
                    elif args.operation == "discovery-record":
                        result = discovery_record(root, p, args.document, args.reviewer)
                    elif args.operation == "review":
                        result = baseline_review(root, p, args.document, args.files, args.reviewer)
                    elif args.operation == "register":
                        result = baseline_review(root, p, args.document, args.files, args.reviewer) if args.kind == "module" else knowledge_record(root, p, args.kind, args.document, args.files, args.reviewer)
                    elif args.operation == "status":
                        result = knowledge_status(root, p)
                        result["orphan_findings"] = baseline_orphan_findings(root, p)
                        result["status"] = overall(result["orphan_findings"] + [{"status": result["status"]}], [])
                    elif args.operation == "index-refresh":
                        result = baseline_index_refresh(root, p)
                    elif args.operation == "coverage-record":
                        result = coverage_record(root, p, args.document, args.reviewer)
                    elif args.operation == "coverage-status":
                        result = coverage_status(root, p)
                    elif args.operation == "behavior-record":
                        result = behavior_record(root, p, args.document, args.reviewer)
                    elif args.operation == "behavior-compact":
                        result = behavior_compact(root, p, args.document, args.write)
                    elif args.operation == "behavior-compile":
                        result = baseline_behavior_compile(root, p, args.draft, args.output, args.write)
                    elif args.operation == "behavior-bind-readback":
                        result = behavior_bind_readback(root, p, args.document, args.id)
                    elif args.operation == "behavior-view":
                        result = behavior_view(root, p, args.document, args.output, args.kind, args.unit, args.write)
                    elif args.operation == "behavior-refresh-views":
                        result = refresh_behavior_views(root, p, args.document, args.contract, args.cases, args.unit)
                    elif args.operation == "behavior-status":
                        result = behavior_status(root, p)
                    elif args.operation == "behavior-change-record":
                        result = behavior_candidate_record(root, p, args.change, args.report, args.reviewer)
                    elif args.operation == "spec-status":
                        result = baseline_spec_status(root, p, args.scope)
                    elif args.operation == "audit-record":
                        result = baseline_audit_record(root, p, args.report, args.files, args.artifacts, args.reviewer)
                    elif args.operation == "audit-status":
                        result = baseline_audit_status(root, p, args.report)
                    elif args.operation in {"promote", "retire"}:
                        result = knowledge_transition(root, p, args.document, args.reviewer, args.decision, getattr(args, "requirements", None), obsolete=args.operation == "retire")
                    else:
                        findings = baseline_findings(root, p) + baseline_orphan_findings(root, p) + baseline_index_findings(root, p)
                        findings += [{"status": "PENDING", "code": "knowledge-stale", "message": f"Refresh affected knowledge: {item['document']} ({item['changed']})"} for item in knowledge_status(root, p)["documents"] if item["freshness"] == "stale"]
                        result = {"status": overall(findings, []), "findings": findings, "meaning": "Static evidence freshness only; not proof of complete behavioral understanding."}
            elif args.command == "decision":
                if args.operation == "list":
                    result = decision_listing(root, p)
                elif args.operation == "migrate":
                    result = decision_migrate(root, p, args.confirm)
                elif args.operation == "add":
                    result = decision_record(root, p, args.id, args.category, args.question, args.scope, options=args.options, recommendation=args.recommendation, owner=args.owner)
                else:
                    result = decision_record(root, p, args.id, outcome=args.outcome, reviewer=args.reviewer, evidence=args.evidence)
            elif args.command == "change":
                with lock(root):
                    if args.operation == "new":
                        result = new_change(root, p, args.id, args.kind, args.scope, args.requirements, args.remove_requirements)
                    elif args.operation == "inspect":
                        changed = changed_files(root, args.base)
                        result = {"files": changed, "behavior_candidates": [x for x in changed if is_behavior(x, p) and not excluded(x, p)], "meaning": "Candidates require semantic impact review; line count does not determine risk."}
                    elif args.operation == "activate":
                        change_at(root, p, args.id)
                        result = {"status": "PASS", "pointer": activate(root, args.id, args.session)}
                    elif args.operation == "status":
                        result = change_at(root, p, args.id)[1]
                    elif args.operation == "record-sync":
                        result = record_sync(root, p, args.id, args.artifact, args.reviewer, args.method)
                    else:
                        result = close_change(root, p, args.id)
            elif args.command == "evidence":
                with lock(root):
                    result = record_evidence(root, p, args.change, args.check, args.artifact, args.reviewer, args.status, args.summary)
            elif args.command == "checkpoint":
                with lock(root):
                    result = checkpoint(root, p, args.change, args.summary, args.next_step, args.blocked, args.paused)
            else:
                raise KitError("Unsupported operation")
        print(dump(result), end="")
        if args.command == "change" and args.operation == "close":
            return {"FAIL": 1, "PENDING": 2}.get(result.get("status"), 0)
        if args.command in {"init", "change", "checkpoint", "evidence", "hook"}:
            return 0
        return {"FAIL": 1, "PENDING": 2}.get(result.get("status"), 0)
    except (KitError, OSError, UnicodeError, ValueError, TypeError, KeyError) as exc:
        if args.command == "hook":
            print(dump({"systemMessage": f"Agent Repo Kit hook unavailable: {exc}. Run ark doctor; local checks remain available and CI is optional."}), end="")
            return 0
        print(dump({"status": "FAIL", "error": str(exc)}), end="")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
