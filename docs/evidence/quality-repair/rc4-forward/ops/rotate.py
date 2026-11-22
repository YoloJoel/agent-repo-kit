from pathlib import Path
import sys

def rotate(path):
    p = Path(path)
    if p.exists() and p.stat().st_size > 1024:
        p.replace(p.with_suffix(".previous"))
        p.touch()
        return True
    return False

if __name__ == "__main__":
    print("rotated" if rotate(sys.argv[1]) else "unchanged")
