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


