# Consumer obligations carried forward from a versioned native archive.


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


def archived_behavior_plans(root, p):
    archive = p["paths"]["changes"] + "/archive"
    source = governance_source(root)
    if source == "local":
        for directory in change_directories(root, p, archived=True):
            path = directory / "behavior-plan.json"
            if directory.parent.name == "archive" and path.is_file():
                yield path.relative_to(root).as_posix(), None, path.read_bytes()
        return
    history = git(root, "log", "--first-parent", "--reverse", "--no-renames", "--diff-filter=A",
                  "--format=%H", "--name-only", "HEAD", "--", f":(glob){archive}/*/behavior-plan.json", optional=True)
    first = {}
    for line in (history or b"").decode().splitlines():
        if re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", line):
            revision = line
        elif line.startswith(archive + "/"):
            first.setdefault(line, revision)
    for path, revision in first.items():
        raw = git_file(root, revision, path)
        if raw:
            yield path, revision if source == "git" else None, raw


def continuity_scope(metadata, changed, paths):
    declared = [] if metadata.get("scope_source") == "repository" else metadata["scope"]
    return (any(change_includes_path(metadata, path) and any(under(path, anchor) for anchor in paths)
                for path in (*changed, *declared) if path != ".")
            or any(change_includes_path(metadata, anchor) and any(under(anchor, path) for path in declared if path != ".")
                   for anchor in paths))


def current_consumer_archive(root, path, expected):
    source = safe(root, path)
    return source.is_file() and digest(source.read_bytes()) == expected and (source.parent / "proposal.md").is_file()


def consumer_assertion(case, *, recorded=False):
    if not case or (case.get("effect") != "preserve" and not recorded) or not case.get("fixtures"):
        return None
    mapped = case.get("observations", {})
    if not mapped or any(not mapped.get(check) for check in case["checks"]):
        return None
    return {"expected": case["expected"], "fixtures": sorted(case["fixtures"]),
            "observations": {check: sorted(mapped[check]) for check in case["checks"]}}


def continuity_findings(root, p, directory, metadata, changed):
    plan = behavior_plan(root, p, metadata["id"])
    declared = continuity_paths(root, plan)
    consumers = consumer_cases(plan)
    findings, inherited = [], []
    required_commands = {check["name"] for check in p["checks"] if check.get("required", True)
                         and check.get("type", "command") == "command" and not performance_collector(check)}
    observed_checks = {check for cases in consumers.values() for case in cases.values() if case
                       for check in case["checks"]}
    if declared and (not consumers or any(not cases or any(not consumer_assertion(case, recorded=True) for case in cases.values())
                                          for cases in consumers.values())):
        findings.append({"status": "PENDING", "code": "consumer-continuity", "message":
                         "Declare downstream preserve cases, fixture paths and observed checks for each durable consumer."})
    for path, ref, raw in archived_behavior_plans(root, p):
        source = safe(root, path)
        if source.parent == directory:
            continue
        try:
            previous = json.loads(raw)
        except ValueError:
            continue  # A historical file without a readable declaration creates no contract.
        if not isinstance(previous, dict) or not previous.get("continuity"):
            continue
        paths = continuity_paths(root, previous)
        if not paths or not continuity_scope(metadata, changed, paths):
            continue
        previous_consumers = consumer_cases(previous)
        inherited.append({"archive": path, "revision": ref, "sha256": digest(raw),
                          "consumers": {name: sorted(cases) for name, cases in previous_consumers.items()}})
        if ref is None:
            findings.append({"status": "PENDING", "code": "consumer-continuity-origin", "message":
                             f"Recover the versioned archive before relying on inherited consumer cases: {path}"})
        elif not current_consumer_archive(root, path, digest(raw)):
            findings.append({"status": "FAIL", "code": "consumer-continuity-history", "message":
                             f"Restore the original archived consumer declaration: {path}"})
        for name, cases in previous_consumers.items():
            for identity, case in cases.items():
                current = consumers.get(name, {}).get(identity)
                assertion = consumer_assertion(case, recorded=True)
                if not assertion or assertion != consumer_assertion(current):
                    findings.append({"status": "FAIL", "code": "inherited-consumer", "message":
                                     f"Preserve and execute {name} case {identity} from {path}."})
    if (declared or inherited) and not observed_checks <= required_commands:
        findings.append({"status": "PENDING", "code": "consumer-observation", "message":
                         "Durable consumer assertions require current required command observations."})
    return findings, inherited
