#!/usr/bin/env python3
"""Apply the evaluation overlay to a disposable, exactly pinned upstream checkout."""

import argparse
import hashlib
import os
from pathlib import Path
import subprocess

PIN = "2d42293d1d32079068f1e4ed8aa70fdbf146ec01"
LOCK = "cb9b7cac8bed0ce58befec281079723f6a2f270b985c42fdc8877f4a93071edd"
TOOLCHAIN = "1.99.1"
HERE = Path(__file__).resolve().parent
CORE = "codex-rs/core/Cargo.toml"
REGISTRY = "codex-rs/core/src/tools/registry.rs"
OVERLAY = "codex-rs/core/src/tools/budget_gate.rs"
PATCH = HERE / "codex-0.174.0-registry.patch"


def git(upstream, *args):
    return subprocess.check_output(["git", "-C", str(upstream), *args])


def verify_source(upstream):
    if (Path(git(upstream, "rev-parse", "--show-toplevel").decode().strip()) != upstream
            or git(upstream, "rev-parse", "HEAD").decode().strip() != PIN):
        raise ValueError("expected a disposable checkout at the exact Codex source pin")
    if hashlib.sha256((upstream / "codex-rs/Cargo.lock").read_bytes()).hexdigest() != LOCK:
        raise ValueError("pinned Cargo.lock SHA-256 mismatch")


def verify_overlay(upstream):
    status = set(git(upstream, "status", "--porcelain", "--untracked-files=all").decode().splitlines())
    if (status != {f" M {CORE}", f" M {REGISTRY}", f"?? {OVERLAY}"}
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


def build(upstream, output):
    verify_overlay(upstream)
    if not output or output.is_relative_to(upstream):
        raise ValueError("give a fresh build output directory outside the upstream checkout")
    for tool in ("cargo", "rustc"):
        version = subprocess.check_output([tool, "--version"], text=True).split()
        if len(version) < 2 or version[1] != TOOLCHAIN:
            raise ValueError(f"expected {tool} {TOOLCHAIN}")
    if any(os.environ.get(key) for key in ("RUSTC", "RUSTC_WRAPPER", "RUSTC_WORKSPACE_WRAPPER")):
        raise ValueError("remove compiler overrides for the fixed build")
    output.mkdir()
    subprocess.run(["cargo", "build", "--locked", "--offline", "-p", "codex-cli", "--bin", "codex"],
                   cwd=upstream / "codex-rs", check=True,
                   env={**os.environ, "CARGO_TARGET_DIR": str(output), "CARGO_NET_OFFLINE": "true"})
    verify_source(upstream)
    verify_overlay(upstream)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "prepare", "build"))
    parser.add_argument("upstream", type=Path)
    parser.add_argument("--output", type=Path)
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
            build(checkout, args.output.resolve() if args.output else None)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(2, f"{exc}\n")
    print(f"{args.action}: verified {PIN}, Cargo.lock {LOCK}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
