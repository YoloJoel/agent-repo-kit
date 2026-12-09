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
