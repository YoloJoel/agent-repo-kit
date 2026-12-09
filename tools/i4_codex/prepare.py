#!/usr/bin/env python3
"""Apply the evaluation overlay to a disposable, exactly pinned upstream checkout."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory, mkdtemp
import tomllib

PIN = "2d42293d1d32079068f1e4ed8aa70fdbf146ec01"
LOCK = "cb9b7cac8bed0ce58befec281079723f6a2f270b985c42fdc8877f4a93071edd"
DERIVED_LOCK = "159847a9a6d4ab06688dde5111aba7bc3f10b8fa8e678b5e2ef56d690148d366"
TOOLCHAIN = "1.99.1"
TARGET = "aarch64-apple-darwin"
LOCK_PATH = "codex-rs/Cargo.lock"
V8_PROFILE = f"ptrcomp_sandbox_release_{TARGET}"
V8_MANIFEST = f"rusty_v8_{V8_PROFILE}.sha256"
V8_MANIFEST_SHA = "5cebc5830127b460ae8af23004430fd70b535bb22d599d68d024b60df08400d8"
V8_OVERRIDES = {
    f"librusty_v8_{V8_PROFILE}.a.gz": "RUSTY_V8_ARCHIVE",
    f"src_binding_{V8_PROFILE}.rs": "RUSTY_V8_SRC_BINDING_PATH",
}
HERE = Path(__file__).resolve().parent
CORE = "codex-rs/core/Cargo.toml"
REGISTRY = "codex-rs/core/src/tools/registry.rs"
OVERLAY = "codex-rs/core/src/tools/budget_gate.rs"
PATCH = HERE / "codex-0.174.0-registry.patch"


def git(upstream, *args):
    return subprocess.check_output(["git", "-C", str(upstream), *args])


def verify_pinned_checkout(upstream):
    if (Path(git(upstream, "rev-parse", "--show-toplevel").decode().strip()) != upstream
            or git(upstream, "rev-parse", "HEAD").decode().strip() != PIN):
        raise ValueError("expected a disposable checkout at the exact Codex source pin")


def verify_source(upstream):
    verify_pinned_checkout(upstream)
    if hashlib.sha256((upstream / LOCK_PATH).read_bytes()).hexdigest() != LOCK:
        raise ValueError("pinned Cargo.lock SHA-256 mismatch")


def verify_overlay(upstream, *, derived=False):
    verify_pinned_checkout(upstream)
    status = set(git(upstream, "status", "--porcelain", "--untracked-files=all").decode().splitlines())
    expected = {f" M {CORE}", f" M {REGISTRY}", f"?? {OVERLAY}"}
    if derived:
        expected.add(f" M {LOCK_PATH}")
    if (status != expected
            or git(upstream, "-c", "diff.suppressBlankEmpty=true", "diff", "--binary", "--full-index",
                   "--no-ext-diff", "--no-textconv",
                   "--src-prefix=a/", "--dst-prefix=b/", "--", CORE, REGISTRY) != PATCH.read_bytes()
            or (upstream / OVERLAY).read_bytes() != (HERE / "budget_gate.rs").read_bytes()):
        raise ValueError("checkout differs from the pinned evaluation overlay")


def prepare(upstream):
    if git(upstream, "status", "--porcelain", "--untracked-files=all"):
        raise ValueError("expected a clean disposable checkout")
    git(upstream, "apply", "--check", str(PATCH))
    git(upstream, "apply", str(PATCH))
    with (upstream / OVERLAY).open("xb") as overlay:
        overlay.write((HERE / "budget_gate.rs").read_bytes())
    verify_overlay(upstream)


def verify_derived_lock(original, derived):
    if hashlib.sha256(original).hexdigest() != LOCK:
        raise ValueError("pinned original Cargo.lock SHA-256 mismatch")
    expected = tomllib.loads(original.decode())
    local = [package for package in expected["package"] if "source" not in package]
    if len(local) != 182 or any(package["version"] != "0.0.0" for package in local):
        raise ValueError("unexpected original workspace versions")
    for package in local:
        package["version"] = "0.174.0"
    if tomllib.loads(derived.decode()) != expected:
        raise ValueError("derived Cargo.lock differs beyond the 182 workspace versions")
    digest = hashlib.sha256(derived).hexdigest()
    if digest != DERIVED_LOCK:
        raise ValueError("derived Cargo.lock byte SHA-256 mismatch")
    return digest


def verify_v8_asset(path, name, expected):
    if path.resolve() != path or not path.is_file():
        raise ValueError(f"Expected a staged regular Apple Silicon V8 asset: {name}")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != expected:
        raise ValueError(f"official Apple Silicon V8 asset SHA-256 mismatch: {name}")
    return digest


def verify_staged_v8(env, checksums):
    return {name: verify_v8_asset(Path(env[variable]), name, checksums[name])
            for name, variable in V8_OVERRIDES.items()}


def stage_v8(v8_dir, destination, receipt):
    manifest = (v8_dir / V8_MANIFEST).read_bytes()
    if hashlib.sha256(manifest).hexdigest() != V8_MANIFEST_SHA:
        raise ValueError("official Apple Silicon V8 checksum manifest SHA-256 mismatch")
    checksums = {
        name: digest for digest, name in (line.split() for line in manifest.decode().splitlines())
    }
    if checksums.keys() != V8_OVERRIDES.keys():
        raise ValueError("unexpected Apple Silicon V8 asset names")
    destination = destination.resolve()
    destination.mkdir()
    env = {}
    receipt["v8"] = {"manifest_sha256": V8_MANIFEST_SHA, "assets": {}}
    for name, variable in V8_OVERRIDES.items():
        path = destination / name
        shutil.copyfile(v8_dir / name, path)
        env[variable] = str(path)
    receipt["v8"]["assets"] = verify_staged_v8(env, checksums)
    return env


def write_build_receipt(path, receipt):
    path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    with path.open("r+b") as stream:
        os.fsync(stream.fileno())


def publish_build(pending, output, receipt):
    receipt["verified_build"] = True
    write_build_receipt(pending / "build-receipt.json", receipt)
    pending.rename(output / "verified")


def build(upstream, output, v8_dir):
    verify_overlay(upstream)
    if not output or output.is_relative_to(upstream):
        raise ValueError("give a fresh build output directory outside the upstream checkout")
    versions = {}
    for tool in ("cargo", "rustc"):
        versions[tool] = subprocess.check_output([tool, "--version"], text=True).strip()
        version = versions[tool].split()
        if len(version) < 2 or version[1] != TOOLCHAIN:
            raise ValueError(f"expected {tool} {TOOLCHAIN}")
    if f"host: {TARGET}" not in subprocess.check_output(["rustc", "-vV"], text=True).splitlines():
        raise ValueError(f"expected a native Rust host of {TARGET}")
    if any(os.environ.get(key) for key in ("RUSTC", "RUSTC_WRAPPER", "RUSTC_WORKSPACE_WRAPPER")):
        raise ValueError("remove compiler overrides for the fixed build")
    output.mkdir(mode=0o700)
    pending = Path(mkdtemp(prefix=".verified-", dir=output))
    receipt = {"source_commit": PIN, "original_lock_sha256": LOCK, "target": TARGET,
               "profile": "dev", "toolchain": versions, "commands": [], "verified_build": False}
    env = {**os.environ, "CARGO_NET_OFFLINE": "true", "STABLE_GIT_COMMIT": PIN}
    try:
        with TemporaryDirectory(prefix="source-", dir=output) as temporary:
            staging = Path(temporary) / "codex"
            targets = Path(temporary) / "target"
            env["CARGO_TARGET_DIR"] = str(targets)
            env.update(stage_v8(v8_dir, Path(temporary) / "v8", receipt))
            git(upstream, "-c", "protocol.allow=never", "-c", "protocol.file.allow=always",
                "clone", "--no-local", "--depth", "1", "--no-checkout", "--quiet",
                "--", str(upstream), str(staging))
            git(staging, "checkout", "--quiet", "--detach", PIN)
            verify_source(staging)
            prepare(staging)
            original = git(staging, "show", f"{PIN}:{LOCK_PATH}")
            staged_lock = staging / LOCK_PATH

            def cargo(*args):
                argv = ["cargo", *args]
                record = {"argv": argv, "cwd": "codex-rs", "exit": None}
                receipt["commands"].append(record)
                result = subprocess.run(argv, cwd=staging / "codex-rs", env=env)
                record["exit"] = result.returncode
                result.check_returncode()

            cargo("update", "--workspace", "--offline")
            receipt["derived_lock_sha256"] = verify_derived_lock(original, staged_lock.read_bytes())
            verify_overlay(staging, derived=True)
            checksums = receipt["v8"]["assets"]
            receipt["prebuild_v8_sha256"] = verify_staged_v8(env, checksums)
            try:
                cargo("build", "--locked", "--offline", "--target", TARGET, "--profile", "dev",
                      "-p", "codex-cli", "--bin", "codex")
            finally:
                try:
                    receipt["postbuild_lock_sha256"] = verify_derived_lock(original, staged_lock.read_bytes())
                    verify_overlay(staging, derived=True)
                finally:
                    receipt["postbuild_v8_sha256"] = verify_staged_v8(env, checksums)
            binary_path = Path(TARGET) / "debug/codex"
            binary = targets / binary_path
            with binary.open("r+b") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
                os.fsync(stream.fileno())
            candidate = pending / binary_path
            candidate.parent.mkdir(parents=True)
            binary.replace(candidate)
            receipt["binary_sha256"] = digest
        verify_source(upstream)
        verify_overlay(upstream)
        publish_build(pending, output, receipt)
    except BaseException:
        shutil.rmtree(pending, ignore_errors=True)
        receipt["verified_build"] = False
        receipt.pop("binary_sha256", None)
        try:
            write_build_receipt(output / "build-receipt.json", receipt)
        except OSError:
            # Preserve the original failure even if diagnostics also cannot be written.
            pass
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "prepare", "build"))
    parser.add_argument("upstream", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--v8-dir", type=Path, help="local official Apple Silicon manifest, archive and binding")
    args = parser.parse_args()
    checkout = args.upstream.resolve()
    try:
        verify_source(checkout)
        if args.action == "check":
            if git(checkout, "status", "--porcelain", "--untracked-files=all"):
                raise ValueError("expected a clean disposable checkout")
            git(checkout, "apply", "--check", str(PATCH))
        elif args.action == "prepare":
            prepare(checkout)
        else:
            if args.v8_dir is None:
                raise ValueError("build requires --v8-dir with the verified public assets")
            build(checkout, args.output.resolve() if args.output else None, args.v8_dir.resolve())
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(2, f"{exc}\n")
    print(f"{args.action}: verified {PIN}, Cargo.lock {LOCK}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
