"""Compatibility gate for project-native performance checks."""
import os
import sys


def main():
    if (os.environ.get("ARK_PERFORMANCE_PROTOCOL") != "1"
            or not os.environ.get("ARK_PERFORMANCE_REPORT")
            or os.environ.get("ARK_PERFORMANCE_PHASE") not in {"baseline", "candidate"}):
        print("Performance protocol 1 is required. Upgrade the vendored Kit and rerun verification.", file=sys.stderr)
        return 2
    if len(sys.argv) < 2:
        return 2
    # Replace this process so the existing check timeout also stops the collector.
    os.execvpe(sys.argv[1], sys.argv[1:], os.environ)


if __name__ == "__main__":
    raise SystemExit(main())
