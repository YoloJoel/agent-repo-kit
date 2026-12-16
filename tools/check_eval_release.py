"""Check the rc.14 evaluation sources and the separately pinned rc.13 installation."""

import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tomllib


NAME = "agent-repo-kit"
EVALUATION_VERSION = "0.4.0-rc.14"
MARKETPLACE_VERSION = "0.4.0-rc.13"
MARKETPLACE_COMMIT = "ed21df0fa4ec8c8f4e177bb67cd83b999217fdad"
MARKETPLACE_CATALOG = "7866ec0f8e3913ff4cba03d6184d51622cfc4bdbc5255cc5aca676a805c9e7b4"
MARKETPLACE_MANIFEST = "b7f61fdfba0611167bf69f18486c4f2c5da8a6a3bd5cbda1fb1dcf4d818a00bf"
MARKETPLACE_SKILLS = "b9389f6a054bf4b37475159b70dc9881b02fa5db"
MARKETPLACE_ENGINE = "33ecf46319adbe46df4dbd443104bdf1c146a7cfc65956c0ee05dc3334ba5d46"
EVALUATION_MANIFEST = "fc4e158f99ba44318159a545fe8a2f8f9fb285ada79262215105c45949b1e3c8"
EVALUATION_ENGINE = "3caa048c246d39572f36d399cfbbd2cc1c49437c69e5e0b11e7491373195e78e"
EVALUATION_RESOURCES = "a8be5240e5755d84562cf186778b8a318ae11460f98872659afa363c3c8f9d0d"
PLUGIN = ".claude-plugin/plugin.json"
CATALOG = ".claude-plugin/marketplace.json"
SCRIPTS = "skills/initialize-repo/scripts"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def file_bytes(path):
    require(stat.S_ISREG(path.lstat().st_mode), f"Expected a regular file at {path.name}")
    return path.read_bytes()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def git_object(kind, data):
    header = kind + b" " + str(len(data)).encode("ascii") + b"\x00"
    return hashlib.sha1(header + data).digest()


def skills_tree(path):
    require(stat.S_ISDIR(path.lstat().st_mode), "Installed skills is not a directory")
    entries = []
    for item in path.iterdir():
        mode = item.lstat().st_mode
        name = item.name.encode("utf-8")
        if stat.S_ISDIR(mode):
            entries.append((name + b"/", b"40000", name, skills_tree(item)))
        elif stat.S_ISREG(mode):
            git_mode = b"100755" if mode & stat.S_IXUSR else b"100644"
            entries.append((name, git_mode, name, git_object(b"blob", item.read_bytes())))
        else:
            raise ValueError("Unexpected file type in the installed skills tree")
    payload = b"".join(mode + b" " + name + b"\x00" + sha for _, mode, name, sha in sorted(entries))
    return git_object(b"tree", payload)


def runtime_version(path):
    assignments = [
        node.value
        for node in ast.parse(file_bytes(path), filename=path.name).body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "VERSION" for target in node.targets)
    ]
    require(len(assignments) == 1, "Expected one runtime VERSION assignment")
    return ast.literal_eval(assignments[0])


def check_candidate(root):
    package = tomllib.loads(file_bytes(root / "pyproject.toml").decode("utf-8"))
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(root / PLUGIN, flags), "rb") as manifest:
        mode = os.fstat(manifest.fileno()).st_mode
        require(stat.S_ISREG(mode), "Expected a regular candidate plugin manifest")
        require(not mode & 0o111, "Candidate plugin manifest gained an executable bit")
        plugin_bytes = manifest.read()
    require(digest(plugin_bytes) == EVALUATION_MANIFEST, "Candidate plugin manifest differs from the approved bytes")
    plugin = json.loads(plugin_bytes)
    scripts = root / SCRIPTS
    resource_bytes = file_bytes(scripts / "resources.json")
    resources = json.loads(resource_bytes)
    versions = (
        package["project"]["version"], plugin["version"], resources["version"],
        runtime_version(root / "src/agent_repo_kit/runtime/01_foundation.py"),
        runtime_version(root / "src/agent_repo_kit/core.py"), runtime_version(scripts / "engine.py"),
    )
    require(package["project"]["name"] == plugin["name"] == NAME, "Candidate plugin identity differs")
    require(all(version == EVALUATION_VERSION for version in versions), "Candidate must be rc.14 throughout")
    require(
        digest(file_bytes(root / "src/agent_repo_kit/core.py"))
        == digest(file_bytes(scripts / "engine.py"))
        == resources["engine_sha256"] == EVALUATION_ENGINE,
        "Candidate engine differs from the approved rc.14 artifacts",
    )
    require(digest(resource_bytes) == EVALUATION_RESOURCES, "Candidate resources differ from the approved rc.14 artifact")


def check_marketplace(root, config):
    catalog_path = root / CATALOG
    catalog = file_bytes(catalog_path)
    require(not catalog_path.stat().st_mode & 0o111, "Marketplace catalog gained an executable bit")
    require(digest(catalog) == MARKETPLACE_CATALOG, "Marketplace catalog bytes differ from the approved rc.13 catalog")
    market = json.loads(catalog)
    release, = (p for p in market["plugins"] if p["name"] == NAME)
    require(
        release["version"] == MARKETPLACE_VERSION and release["source"]["sha"] == MARKETPLACE_COMMIT,
        "Marketplace entry differs from the pinned rc.13 release",
    )
    registry = json.loads(file_bytes(config / "plugins/installed_plugins.json"))
    record, = (p for p in registry["plugins"][NAME + "@" + market["name"]] if p["scope"] == "project")
    require(
        record["version"] == MARKETPLACE_VERSION and record["gitCommitSha"] == MARKETPLACE_COMMIT,
        "Marketplace registry differs from the pinned rc.13 release",
    )
    installed = Path(record["installPath"]).resolve(strict=True)
    require(installed.is_relative_to(config / "plugins/cache"), "Installed plugin is outside the isolated cache")
    require(stat.S_ISDIR((installed / ".claude-plugin").lstat().st_mode), "Installed plugin manifest directory is invalid")
    require(skills_tree(installed / "skills").hex() == MARKETPLACE_SKILLS, "Installed Marketplace skills differ from the pin")
    manifest = file_bytes(installed / PLUGIN)
    require(digest(manifest) == MARKETPLACE_MANIFEST, "Installed Marketplace manifest differs from the pinned bytes")
    scripts = installed / SCRIPTS
    bundle = json.loads(file_bytes(scripts / "resources.json"))
    plugin = json.loads(manifest)
    require(
        plugin["name"] == NAME and plugin["version"] == bundle["version"] == MARKETPLACE_VERSION,
        "Installed Marketplace runtime must be rc.13 throughout",
    )
    require(
        digest(file_bytes(scripts / "engine.py")) == bundle["engine_sha256"] == MARKETPLACE_ENGINE,
        "Installed Marketplace engine differs from the pin",
    )
    return scripts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--claude-config", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    try:
        check_candidate(args.root.resolve(strict=True))
        scripts = check_marketplace(args.root.resolve(strict=True), args.claude_config.resolve(strict=True))
        subprocess.run(
            [sys.executable, "-I", "-B", "-S", str(scripts / "initialize.py"), ".",
             "--agents", "claude", "--no-hooks", "--ci", "none"],
            check=True,
        )
        require(digest(file_bytes(Path("hack/ai/ark.py"))) == MARKETPLACE_ENGINE, "Initialized consumer engine differs from the pin")
    except (OSError, ValueError, KeyError, SyntaxError, TypeError, subprocess.CalledProcessError) as exc:
        print(f"Evaluation release verification failed: {exc}", file=sys.stderr)
        return 1

    result = {
        "status": "PASS", "version": MARKETPLACE_VERSION, "commit": MARKETPLACE_COMMIT,
        "engine_sha256": MARKETPLACE_ENGINE, "skills_git_tree": MARKETPLACE_SKILLS,
        "scope": "project", "model_session": "NOT_RUN",
        "evaluation_version": EVALUATION_VERSION, "evaluation_engine_sha256": EVALUATION_ENGINE,
    }
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
