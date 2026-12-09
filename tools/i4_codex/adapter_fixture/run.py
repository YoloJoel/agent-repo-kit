#!/usr/bin/env python3
"""Run the standalone adapter fixture with four fresh local sockets."""

import argparse
import os
from pathlib import Path
import subprocess
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("binary", type=Path)
args = parser.parse_args()
binary = args.binary.resolve(strict=True)
ok = True
for case in ("not_sent", "denied", "cancel_before", "cancel_after"):
    with tempfile.TemporaryDirectory(prefix="i4-adapter-", dir="/tmp") as directory:
        socket = str(Path(directory) / "gate.sock")
        result = subprocess.run([str(binary), case], env={**os.environ, "KIT_I4_SUPERVISOR_SOCKET": socket},
                                timeout=5, text=True, capture_output=True, check=False)
    print(case, "exit", result.returncode, flush=True)
    print(result.stdout, end="", flush=True)
    if result.returncode:
        print(result.stderr, end="", flush=True)
        ok = False
raise SystemExit(0 if ok else 1)
