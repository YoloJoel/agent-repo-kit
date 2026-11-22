import subprocess
r = subprocess.run(["./relay", "show"], text=True, capture_output=True)
assert r.returncode == 0
assert r.stdout == "mode=edge\n"
