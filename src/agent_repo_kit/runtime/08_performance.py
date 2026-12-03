# Performance protocol: project tools produce samples, the verifier decides.


def performance_registry(root, policy):
    registry = policy.get("performance_contracts", {})
    if not isinstance(registry, dict) or any(not ID.fullmatch(key) or not isinstance(path, str)
                                             for key, path in registry.items()):
        raise KitError("performance_contracts must map stable IDs to agreement paths")
    for path in registry.values():
        safe(root, path)
    return registry


def performance_collector(check):
    argv = check.get("argv", [])
    return (check.get("type", "command") == "command" and argv[:2] == ["{python}", "hack/ai/assets/performance_gate.py"]
            and len(argv) >= 3 and check.get("required", True) and not check.get("case_report"))


def performance_read(root, relative, data=None):
    path = fingerprint_file(root, relative) if data is None else safe(root, relative)
    try:
        value = json.loads(data if data is not None else path.read_bytes())
    except (OSError, ValueError) as exc:
        raise KitError(f"Cannot read performance agreement {relative}: {exc}") from exc
    if not isinstance(value, dict) or type(value.get("schema_version")) is not int or value["schema_version"] != 1:
        raise KitError(f"Unsupported performance agreement schema at {relative}; expected version 1")
    return value


def performance_text(value):
    return isinstance(value, str) and bool(value.strip())


def performance_number(value):
    return type(value) in (int, float) and abs(value) <= 1e100 and math.isfinite(value)


def performance_agreement(root, relative, data=None, *, legacy=False):
    agreement = performance_read(root, relative, data)
    metrics = agreement.get("metrics")
    if (not performance_text(agreement.get("id")) or not ID.fullmatch(agreement["id"])
            or not performance_text(agreement.get("check")) or not isinstance(metrics, dict) or not metrics):
        raise KitError(f"Performance agreement {relative} needs an ID, collector check and metrics")
    for field in ("paths", "inputs"):
        paths = agreement.get(field)
        if not isinstance(paths, list) or not paths or len(set(map(str, paths))) != len(paths):
            raise KitError(f"Performance agreement {relative} needs distinct {field}")
        for path in paths:
            if path != "." or field != "paths":
                safe(root, path)
    source = agreement.get("source")
    if not isinstance(source, dict) or not performance_text(source.get("clause")):
        raise KitError(f"Performance agreement {relative} needs source.path and source.clause")
    safe(root, source.get("path"))
    exceptions = [] if legacy else agreement.get("exceptions", [])
    if not isinstance(exceptions, list) or any(not isinstance(path, str) for path in exceptions) or len(set(exceptions)) != len(exceptions):
        raise KitError(f"Performance agreement {relative} needs distinct exception ADR paths")
    for path in exceptions:
        safe(root, path)
    conditions = agreement.get("conditions")
    if (not isinstance(conditions, dict)
            or not all(conditions.get(key) not in (None, "", [], {}) for key in ("workload", "environment", "resource_limits"))
            or type(conditions.get("warmup")) is not int or conditions["warmup"] < 0
            or not performance_number(conditions.get("window_seconds")) or conditions["window_seconds"] <= 0
            or type(conditions.get("repetitions")) is not int or conditions["repetitions"] < 1):
        raise KitError(f"Performance agreement {relative} needs workload, environment, limits, warmup, window and repetitions")
    for name, metric in metrics.items():
        if (not performance_text(name) or not isinstance(metric, dict)
                or not all(performance_text(metric.get(key)) for key in ("unit", "boundary", "denominator"))
                or metric.get("direction") not in {"lower", "higher"}
                or metric.get("aggregate") not in {"min", "max", "mean", "median", "p99"}
                or type(metric.get("required", True)) is not bool
                or any(key in metric and not performance_number(metric[key]) for key in ("absolute", "relative_max_regression_pct"))
                or metric.get("required", True) and not ({"absolute", "relative_max_regression_pct"} & metric.keys())):
            raise KitError(f"Performance metric {name} needs fixed semantics, aggregation and numeric thresholds")
    guards = agreement.get("guards")
    if (not isinstance(guards, dict) or not guards.get("behavior") or set(guards) - {"behavior", "resource", "fault"}
            or any(not isinstance(ids, list) or not ids or any(not performance_text(name) for name in ids)
                   or len(set(ids)) != len(ids) for ids in guards.values())):
        raise KitError(f"Performance agreement {relative} needs distinct behavioral and applicable resource/fault assertions")
    return agreement


def performance_policy(root, p, ref=None):
    if ref is None:
        return performance_registry(root, p)
    stored = git_file(root, ref, POLICY)
    return performance_registry(root, json.loads(stored)) if stored else {}


def performance_file(root, ref, relative):
    path = safe(root, relative)
    return git_file(root, ref, relative) if ref else path.read_bytes() if path.is_file() else None


def performance_entry(root, identity, path, raw):
    if raw is None:
        raise KitError(f"Registered performance agreement is missing: {path}")
    agreement = performance_agreement(root, path, raw)
    if identity != agreement["id"]:
        raise KitError(f"Performance agreement ID must match its registry entry {identity}")
    return path, agreement, digest(raw)


def authority_clause_present(agreement, raw):
    clause = r"(?<![\w-])" + re.escape(agreement["source"]["clause"]) + r"(?![\w-])"
    return raw is not None and bool(re.search(clause, raw.decode("utf-8")))


def performance_catalog(root, p, ref=None, *, tolerate_incomplete=False, complete=False):
    policy = p
    if ref is not None:
        raw = git_file(root, ref, POLICY)
        try:
            policy = json.loads(raw) if raw else {}
            registry = performance_registry(root, policy)
        except (KitError, AttributeError, TypeError, ValueError):
            if tolerate_incomplete:
                return {}
            raise
    else:
        registry = performance_registry(root, policy)
    catalog = {}
    for identity, path in registry.items():
        try:
            entry = performance_entry(root, identity, path, performance_file(root, ref, path))
            agreement = entry[1]
            if complete and (not authority_clause_present(agreement, performance_file(root, ref, agreement["source"]["path"]))
                             or any(performance_file(root, ref, name) is None for name in agreement["inputs"])
                             or not any(item.get("name") == agreement["check"] and performance_collector(item)
                                        for item in policy.get("checks", []))):
                continue
            catalog[identity] = entry
        except (KitError, AttributeError, OSError, TypeError, ValueError):
            if not tolerate_incomplete:
                raise
    return catalog


def stored_performance_entry(root, entry):
    path, _, sha = entry
    raw = performance_file(root, None, path)
    if raw is None or digest(raw) != sha:
        raise KitError(f"Performance agreement changed while recording local governance: {path}")
    return {"path": path, "raw": raw.decode("utf-8"), "sha256": sha}


def local_performance_catalog(root, exclude_change=None):
    known = local_governance(root)
    catalog = {}
    for identity, retained in (known["agreements"] if known else {}).items():
        if exclude_change is not None and retained.get("change") == exclude_change:
            retained = retained.get("previous")
        if retained is None:
            continue
        raw = retained["raw"].encode()
        if retained["sha256"] != digest(raw):
            raise KitError(f"Restore the retained original performance agreement: {identity}")
        catalog[identity] = performance_entry(root, identity, retained["path"], raw)
    return catalog


def performance_transition(root, p, item, incumbent, target, has_delta, ref=None):
    identity = target[1]["id"]
    reference = item.get("decision")
    if item.get("replaces") != identity or not reference or not under(reference, p["paths"]["adr"]) or not has_delta:
        return False
    decision = safe(root, reference)
    raw = git_file(root, ref, reference) if ref else decision.read_bytes() if decision.is_file() else None
    decision_text = raw.decode("utf-8") if raw is not None else ""
    marker = f"{identity} {incumbent[2]} {target[2]}"
    return ((adr_status(decision_text) or (None,))[0] == "Accepted"
            and proposal_field(decision_text, "Performance-Transition") == marker
            and not accepted_adr_findings(root, p, [reference], ref or "HEAD", candidate_ref=ref))


def archived_performance_transition(root, p, ref, incumbent, target, exclude_change):
    archive = p["paths"]["changes"] + "/archive"
    tree = git(root, "ls-tree", "-r", "--name-only", "-z", ref, "--", archive, optional=True)
    files = {path.decode() for path in (tree or b"").split(b"\0") if path}
    active = p["paths"]["changes"]
    for plan_path in sorted(files):
        if not plan_path.endswith("/behavior-plan.json"):
            continue
        folder = plan_path.rsplit("/", 1)[0]
        change = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", folder.rsplit("/", 1)[1])
        if change == exclude_change or folder + "/proposal.md" not in files:
            continue
        try:
            plan = performance_plan(json.loads(git_file(root, ref, plan_path)))
        except (KitError, AttributeError, TypeError, ValueError):
            continue
        for item in plan:
            if item.get("replaces") != target[1]["id"]:
                continue
            path = item["agreement"]
            prefix = f"{active}/{change}/"
            if path.startswith(prefix):
                path = folder + "/" + path[len(prefix):]
            raw = git_file(root, ref, path)
            has_delta = any(name.startswith(folder + "/specs/") and name.endswith(".md") for name in files)
            if raw and digest(raw) == target[2]:
                try:
                    if performance_transition(root, p, item, incumbent, target, has_delta, ref):
                        return True
                except (KitError, OSError, TypeError, ValueError):
                    continue
    return False


def accepted_performance_catalog(root, p, ref="HEAD", *, exclude_change=None):
    """Start from complete authority, then advance only through approved archives."""
    source = governance_source(root)
    if source == "local":
        return local_performance_catalog(root, exclude_change)
    if source == "shallow":
        return {}
    history = git(root, "log", "--first-parent", "--format=%H", ref, "--", POLICY, optional=True)
    paths = set()
    for revision in (history or b"").decode().splitlines():
        try:
            paths.update(performance_policy(root, p, revision).values())
        except (KitError, AttributeError, TypeError, ValueError):
            continue
    if not paths:
        return {}
    archive = p["paths"]["changes"] + "/archive"
    def revisions(tracked):
        raw = git(root, "log", "--first-parent", "--reverse", "--format=%H", ref, "--", *sorted(tracked), optional=True)
        return (raw or b"").decode().splitlines()
    tracked = {POLICY, archive, *paths}
    path_history = revisions(tracked)
    inputs = {name for rev in path_history for _, agreement, _ in performance_catalog(root, p, rev, tolerate_incomplete=True).values()
              for name in [agreement["source"]["path"], *agreement["inputs"]]}
    accepted = {}
    for revision in revisions(tracked | inputs):
        for identity, target in performance_catalog(root, p, revision, tolerate_incomplete=True, complete=True).items():
            incumbent = accepted.get(identity)
            if incumbent is None or (incumbent != target and archived_performance_transition(
                    root, p, revision, incumbent, target, exclude_change)):
                accepted[identity] = target
    return accepted


def performance_authority(root, p, comparison=None, exclude_change=None):
    accepted = accepted_performance_catalog(root, p, exclude_change=exclude_change)
    current = performance_catalog(root, p)
    visible = {}
    if governance_source(root) == "shallow":
        def history(paths):
            raw = git(root, "log", "--first-parent", "--format=%H", "HEAD", "--", *paths, optional=True)
            return (raw or b"").decode().splitlines()

        def registry(revision):
            try:
                return performance_policy(root, p, revision)
            except (KitError, AttributeError, TypeError, ValueError):
                return {}

        revisions = {rev: registry(rev) for rev in dict.fromkeys([comparison, "HEAD", *history([POLICY])]) if rev}
        paths = {path for entries in revisions.values() for path in entries.values()}
        for rev in history(sorted(paths)) if paths else ():
            if rev not in revisions:
                revisions[rev] = registry(rev)
        for revision, entries in revisions.items():
            candidates = performance_catalog(root, p, revision, tolerate_incomplete=True)
            for identity in entries:
                versions = visible.setdefault(identity, {})
                if identity in candidates:
                    row = candidates[identity]
                    versions[(row[0], row[2])] = row
    return accepted, current, visible


def performance_paths(contract):
    relative, agreement, _ = contract
    return [*agreement["paths"], *agreement["inputs"], agreement["source"]["path"], relative]


def performance_matches(contract, paths):
    return any(under(path, prefix) for prefix in performance_paths(contract) for path in paths)


def performance_versions(previous, current, visible):
    return {identity: [row for row in (previous.get(identity), current.get(identity), *visible.get(identity, {}).values()) if row]
            for identity in previous.keys() | current.keys() | visible.keys()}


def performance_obligations(authority, changed, *, declared=None, local_origin=False):
    previous, current, visible = authority
    return {identity for identity, versions in performance_versions(*authority).items()
            if (identity in visible and identity not in current
                or identity in current and identity not in previous and local_origin
                or POLICY in changed and previous.get(identity) != current.get(identity)
                or any(performance_matches(row, changed) or (declared and declared(row)) for row in versions))}


def performance_changed_paths(p, authority, changed, renames, plans=()):
    contracts = [row for versions in performance_versions(*authority).values() for row in versions]
    contracts.extend(row for catalog in plans for row in catalog.values())
    matched = {path for path in changed if not under(path, p["paths"]["changes"])
               and any(performance_matches(row, [path]) for row in contracts)}
    return matched | managed_rename_paths(matched, renames)


def scoped_performance_diff(metadata, paths, governed, candidates=None):
    selected = set(paths) | set(governed)
    if candidates is not None:
        selected &= set(candidates)
    return {path for path in selected if change_includes_path(metadata, path)}


def performance_context(root, p, directory, metadata, base, actual_diff):
    # The proposal boundary follows policy history, independently of the behavior anchor.
    boundary = change_history_ref(root, p, directory, metadata["id"])
    if base:
        explicit = git(root, "merge-base", base, "HEAD").decode().strip()
        if not boundary or git(root, "merge-base", "--is-ancestor", explicit, boundary, optional=True) is not None:
            boundary = explicit
    authority = performance_authority(root, p, boundary, metadata["id"])
    plans = planned_performance(root, p, directory, metadata["id"])
    if not (any(authority) or plans):
        return authority, set(), actual_diff[1]
    paths, renames = actual_diff
    if boundary:
        governed_paths, governed_renames = verification_diff(root, p, boundary)
        paths = set(paths) | set(governed_paths)
        renames = set(renames) | set(governed_renames)
    planned = {key: row for key, (_, row) in plans.items()}
    return authority, performance_changed_paths(p, authority, paths, renames, [planned]), renames


def performance_plan(plan):
    entries = plan.get("performance", [])
    if (not isinstance(entries, list) or any(not isinstance(item, dict) or not performance_text(item.get("agreement"))
                                             or set(item) - {"agreement", "replaces", "decision"}
                                             or bool(item.get("replaces")) != bool(item.get("decision"))
                                             or any(not performance_text(item[field]) for field in ("replaces", "decision") if field in item)
                                             for item in entries)):
        raise KitError("behavior-plan.performance requires agreement paths and optional replaces/decision pairs")
    return entries


def performance_reference(root, p, directory, change, relative):
    """Resolve inputs attached to a native Change after its directory is archived."""
    safe(root, relative)
    active = p["paths"]["changes"] + "/" + change + "/"
    if change_is_archived(root, p, directory) and relative.startswith(active):
        return (directory.relative_to(root) / relative[len(active):]).as_posix()
    return relative


def planned_performance(root, p, directory, change, *, tolerate_incomplete=False):
    result = {}
    try:
        plan = performance_plan(behavior_plan(root, p, change))
    except (KitError, OSError, TypeError, ValueError):
        if tolerate_incomplete:
            return result
        raise
    for item in plan:
        logical = item["agreement"]
        physical = performance_reference(root, p, directory, change, logical)
        try:
            agreement = performance_agreement(root, physical)
            identity = agreement["id"]
            if identity in result:
                raise KitError(f"Duplicate performance agreement {identity} in behavior plan")
            result[identity] = (item, (logical, agreement, digest(safe(root, physical).read_bytes())))
        except (KitError, OSError, TypeError, ValueError):
            if not tolerate_incomplete:
                raise
    return result


def active_performance_paths(root, p, changed):
    """Discover applicable plan scopes before the common change selector runs."""
    catalogs = []
    for directory in change_directories(root, p, archived=True):
        archive = change_is_archived(root, p, directory)
        if archive and not any(under(path, directory.relative_to(root).as_posix()) for path in changed):
            continue
        metadata = read_json(directory / "ark.json") if (directory / "ark.json").is_file() else file_change_metadata(root, p, directory)
        plans = planned_performance(root, p, directory, metadata["id"], tolerate_incomplete=True)
        if plans:
            catalogs.append({key: entry for key, (_, entry) in plans.items()})
    return catalogs


def unproven_performance(root, previous, current, visible, identities):
    source = governance_source(root)
    recovery = {"shallow": "Restore complete Git history; a visible comparison commit cannot establish prior acceptance.",
                "local": "Restore the original local governance receipt or verify an approved archive.",
                "git": "Supply a complete registered authority in the accepted history or verify its approved archive."}[source]
    return [{"status": "PENDING", "code": "performance-origin", "id": identity,
             "message": f"Trusted accepted performance agreement {identity} is missing. {recovery}"}
            for identity in sorted((set(identities) & (current.keys() | visible.keys())) - previous.keys())]


def performance_receipts(root, p, directory, change):
    """Keep first published receipts even if the active plan or live pointer is removed."""
    name = "performance-baselines.json"
    current = read_json(directory / name, {})
    paths = sorted({(directory / name).relative_to(root).as_posix(), f"{p['paths']['changes']}/{change}/{name}"})
    history = git(root, "log", "--first-parent", "--reverse", "--format=%H", "HEAD", "--", *paths, optional=True)
    published = {}
    for revision in (history or b"").decode().splitlines():
        for path in paths:
            raw = git_file(root, revision, path)
            for identity, receipt in (json.loads(raw) if raw else {}).items():
                published.setdefault(identity, receipt)
    return current, published


def performance_findings(root, p, directory, metadata, phase, changed, previous, current, visible):
    plans = planned_performance(root, p, directory, metadata["id"])
    receipts, published = performance_receipts(root, p, directory, metadata["id"])
    if not current and not previous and not visible and not plans and not receipts and not published:
        return {}, []
    findings = [{"status": "PENDING", "code": "performance-frozen-plan",
                 "message": f"Restore the original published receipt for experiment {identity}."}
                for identity, original in published.items() if receipts.get(identity) != original]
    authority = previous, current, visible
    source = governance_source(root)
    def declared(contract):
        if phase != "ready" and not (source == "local" and contract[1]["id"] not in previous):
            return False
        return (any(change_includes_path(metadata, path) for path in performance_paths(contract) if path != ".")
                or any(performance_matches(contract, [scope]) for scope in metadata["scope"] if scope != "."
                       and change_includes_path(metadata, scope)))

    obligations = performance_obligations(authority, changed, declared=declared)
    applicable = {identity: previous.get(identity) or current[identity]
                  for identity in obligations & (previous.keys() | current.keys())}
    authorized = set()
    archived_publication = set()
    archive = change_is_archived(root, p, directory)
    known = local_governance(root) if archive and source == "local" else None
    for identity, (item, target) in plans.items():
        incumbent = previous.get(identity)
        registered = current.get(identity)
        synchronized = archive and registered and registered[2] == target[2]
        publication_proved = synchronized and (source == "git" or
                              known is not None and local_archive_proof(known, metadata["id"], identity, registered))
        if synchronized and source == "local" and registered != incumbent and not publication_proved:
            findings.append({"status": "PENDING", "code": "performance-origin", "id": identity,
                             "message": f"Restore the verified active delivery receipt for archived performance agreement {identity}."})
        if incumbent is None and publication_proved and identity in receipts:
            archived_publication.add(identity)
        if incumbent and incumbent != target:
            marker = f"{identity} {incumbent[2]} {target[2]}"
            has_delta = any(f.is_file() for f in (directory / "specs").glob("**/*.md"))
            if not performance_transition(root, p, item, incumbent, target, has_delta):
                findings.append({"status": "PENDING", "code": "performance-decision",
                                 "message": f"Replacing {identity} requires a Change delta and Accepted ADR with Performance-Transition: {marker}"})
                applicable[identity] = incumbent
                continue
            if synchronized:
                authorized.add(identity)
        elif item.get("replaces") and not incumbent:
            findings.append({"status": "PENDING", "code": "performance-decision", "message": f"Original agreement for {identity} is missing."})
            continue
        applicable[identity] = target
    for identity, before in previous.items():
        after = current.get(identity)
        synchronized = identity in authorized
        if before != after and not synchronized:
            findings.append({"status": "FAIL", "code": "performance-current-policy",
                             "message": f"Keep accepted performance agreement {identity} unchanged during the Change. Put a proposed replacement in the behavior plan and sync after native archive."})
    findings.extend(unproven_performance(root, *authority, (obligations | applicable.keys()) - archived_publication))
    for identity, anchor in (receipts | published).items():
        if identity not in plans and (anchor.get("explicit") or identity not in previous and identity not in current and identity not in visible):
            findings.append({"status": "PENDING", "code": "performance-frozen-plan",
                             "message": f"Restore frozen experiment {identity} and its original agreement for this Change."})
    if applicable:
        design, _ = workflow_document(root, directory, "design.md")
        if not design.strip() or FILL in design:
            findings.append({"status": "PENDING", "code": "performance-design",
                             "message": "State workload, topology, resource ownership, and applicable isolation/rollback in the Change Design."})
    return applicable, findings


def command_input_path(path, *, resolve_aliases):
    try:
        return path.resolve() if resolve_aliases else Path(os.path.abspath(path))
    except (OSError, RuntimeError):
        return None


def command_input_operands(tokens, *, resolve_aliases):
    """Extract the literal operands used by native command input capture."""
    for index, token in enumerate(tokens):
        if index and tokens[index - 1] in {"-c", "-e", "--eval", "-m"}:
            continue
        option = token.startswith("--") or resolve_aliases and token.startswith("-") and "=" in token
        value = token.partition("=")[2] if option else token
        if not value or value.startswith(("-", "{")):
            continue
        yield value


def direct_command_inputs(root, check, start=0, *, missing_scripts=True, resolve_aliases=False, known_files=()):
    """Identify literal file arguments in the repository, including the executable itself."""
    cwd = root / check.get("cwd", ".")
    paths = set()
    for value in command_input_operands(check["argv"][start:], resolve_aliases=resolve_aliases):
        path = command_input_path(cwd / value, resolve_aliases=resolve_aliases)
        if (path is not None and path.is_relative_to(root)
                and (path.is_file() or path.relative_to(root).as_posix() in known_files
                     or missing_scripts and path.suffix.lower() in {".py", ".sh", ".js", ".rb", ".pl", ".ps1"})):
            paths.add(path.relative_to(root).as_posix())
    return paths


def performance_input_signature(root, p, directory, change, contract, check, plan):
    relative, agreement, _ = contract
    references = [relative, agreement["source"]["path"], *agreement["inputs"]]
    references += [item["decision"] for item in plan if item["agreement"] == relative and item.get("decision")]
    declared = {performance_reference(root, p, directory, change, path) for path in agreement["inputs"]}
    missing = direct_command_inputs(root, check, 2) - declared
    if missing:
        raise KitError(f"Declare directly invoked collector files in performance inputs: {sorted(missing)}")
    inputs = {}
    for path in references:
        file = safe(root, performance_reference(root, p, directory, change, path))
        inputs[path] = digest(file.read_bytes()) if file.is_file() else None
    source = performance_reference(root, p, directory, change, agreement["source"]["path"])
    if None in inputs.values() or not authority_clause_present(agreement, performance_file(root, None, source)):
        raise KitError(f"Performance agreement {agreement['id']} needs real input files and an identifiable authority clause")
    return {"inputs": inputs, "collector": check, "agreement": agreement}


def performance_binding_files(root, p, change, directory, plan, *, legacy=False):
    paths = set()
    for relative in performance_registry(root, p).values():
        agreement = performance_agreement(root, relative, legacy=legacy)
        paths.update([relative, *agreement["inputs"], agreement["source"]["path"]])
        if not legacy:
            paths.update(agreement.get("exceptions", []))
    if change:
        for item in performance_plan(plan):
            relative = performance_reference(root, p, directory, change, item["agreement"])
            agreement = performance_agreement(root, relative, legacy=legacy)
            paths.add(relative)
            paths.update(performance_reference(root, p, directory, change, value)
                         for value in [*agreement["inputs"], agreement["source"]["path"]])
            if not legacy:
                paths.update(agreement.get("exceptions", []))
            if item.get("decision"):
                paths.add(item["decision"])
    return sorted(path for path in paths if path != ".")


def performance_aggregate(values, aggregate):
    if aggregate == "p99":
        return sorted(values)[math.ceil(len(values) * 0.99) - 1]
    return {"min": min, "max": max, "mean": statistics.mean, "median": statistics.median}[aggregate](values)


def performance_parse(agreement, raw, run_id, phase):
    if (not isinstance(raw, dict) or raw.get("schema_version") != 1 or raw.get("run_id") != run_id
            or raw.get("experiment") != agreement["id"] or raw.get("phase") != phase):
        raise KitError("Measurement must come from the current collector invocation and protocol")
    if dump(raw.get("conditions")) != dump(agreement["conditions"]):
        raise KitError("Observed workload, resource limits, environment or sampling conditions differ from the agreement")
    if not isinstance(raw.get("samples"), dict) or not isinstance(raw.get("guards"), dict):
        raise KitError("Raw performance samples and guards must be objects")
    metrics, guards = {}, []
    repetitions = agreement["conditions"]["repetitions"]
    for name, metric in agreement["metrics"].items():
        series = raw["samples"].get(name)
        expected = {field: metric[field] for field in ("unit", "boundary", "denominator")}
        values = series.get("values") if isinstance(series, dict) else None
        if (not isinstance(values, list) or len(values) != repetitions or not all(performance_number(x) for x in values)
                or any(series.get(field) != value for field, value in expected.items())):
            metrics[name] = {"status": "PENDING", "reason": "Missing samples, wrong count, unit, boundary or denominator"}
        else:
            metrics[name] = {"status": "PASS", "value": performance_aggregate(values, metric["aggregate"])}
    for domain, identities in agreement["guards"].items():
        observed = raw["guards"].get(domain)
        for identity in identities:
            values = observed.get(identity) if isinstance(observed, dict) else None
            state = ("PENDING" if not isinstance(values, list) or len(values) != repetitions or any(type(x) is not bool for x in values)
                     else "PASS" if all(values) else "FAIL")
            guards.append({"domain": domain, "id": identity, "status": state})
    return metrics, guards


def performance_absolute(value, metric):
    limit = metric.get("absolute")
    lower = metric["direction"] == "lower"
    met = limit is None or (value <= limit if lower else value >= limit)
    return {"status": "PASS" if met else "FAIL", "limit": limit, "value": value}


def performance_judgment(agreement, candidate, guards, baseline=None):
    metrics = []
    for name, data in candidate.items():
        metric = agreement["metrics"][name]
        entry = {"name": name, **{field: metric[field] for field in ("unit", "boundary", "denominator", "direction", "aggregate")},
                 "required": metric.get("required", True), **data}
        original = baseline[0].get(name, {}) if baseline else {}
        if original.get("status") == "PASS" and "absolute" in metric:
            entry["baseline_absolute"] = performance_absolute(original["value"], metric)
        if data["status"] == "PASS":
            states = []
            if "absolute" in metric:
                entry["absolute"] = performance_absolute(data["value"], metric)
                states.append(entry["absolute"])
            if "relative_max_regression_pct" in metric:
                limit = metric["relative_max_regression_pct"]
                relative = {"status": "PENDING", "limit_pct": limit, "reason": "Need comparable original samples with passing baseline guards and a nonzero denominator"}
                if original.get("status") == "PASS" and original["value"] != 0 and all(guard["status"] == "PASS" for guard in baseline[1]):
                    original_value = original["value"]
                    delta = 100 * (data["value"] - original_value) / abs(original_value)
                    if metric["direction"] == "higher":
                        delta = -delta
                    if math.isfinite(delta):
                        relative = {"status": "PASS" if delta <= limit else "FAIL", "limit_pct": limit,
                                    "regression_pct": delta, "original": original_value}
                entry["relative"] = relative
                states.append(relative)
            entry["status"] = overall(states, [])
        metrics.append(entry)
    return {"metrics": metrics, "guards": guards,
            "status": overall(guards + [metric for metric in metrics if metric["required"]], [])}


def performance_original_sources(root, p, metadata, agreement, ref, anchored_sources=None):
    scope = agreement["paths"]
    experiment = {**metadata, "scope": scope, "scope_exclusions": []}
    return established_behavior(root, p, experiment, metadata["id"], ref, anchored_sources=anchored_sources)


def performance_snapshot(root, anchor, identity, change):
    raw = safe(root, anchor["snapshot"]).read_bytes()
    record = json.loads(raw)
    if (digest(raw) != anchor["sha256"] or record["experiment"] != identity or record["change"] != change
            or record["source_ref"] != anchor["source_ref"] or record["run_id"] != anchor["run_id"]
            or digest(dump(record["signature"]).encode()) != anchor["signature"]):
        raise KitError("Frozen performance evidence no longer matches its receipt")
    return record


def freeze_performance(p, result, record, explicit):
    content = dump(record)
    sha = digest(content.encode())
    path = evidence_root(p) + "/performance/" + sha + ".json"
    receipt = {"snapshot": path, "sha256": sha, "run_id": record["run_id"], "source_ref": record["source_ref"]}
    result["protocol" if record.get("raw") is None else "baseline"] = receipt
    return result, (path, content, {**receipt, "signature": result["signature"], "explicit": explicit})


def performance_original_values(root, p, metadata, agreement, record, source_ref, trusted, environment):
    if (not trusted or record["source_ref"] != source_ref
            or record["source_files"] != performance_original_sources(root, p, metadata, agreement, source_ref, record["source_files"])
            or record["collector"]["environment"] != environment
            or digest(record["raw"].encode()) != record["raw_sha256"]):
        raise KitError("Original evidence, environment or fingerprint no longer matches")
    return performance_parse(agreement, json.loads(record["raw"]), record["run_id"], "baseline")


def performance_run(root, p, directory, metadata, contract, phase, refs, fingerprint_before, run_dir, selected, findings):
    relative, agreement, _ = contract
    identity = agreement["id"]
    result = {"id": identity, "agreement": relative, "source": agreement["source"], "schema_version": 1}
    unproven = next((item for item in findings if item["code"] == "performance-origin" and item.get("id") == identity), None)
    if unproven:
        return {**result, "status": "PENDING", "reason": unproven["message"]}, None
    compare = any("relative_max_regression_pct" in metric for metric in agreement["metrics"].values())
    check = next((check for check in p["checks"] if check["name"] == agreement["check"]), None)
    required_phases = {"ready", "delivery"} if compare else {"delivery"}
    if check is None or not performance_collector(check) or not required_phases.issubset(check.get("phases", ["ready", "delivery"])):
        return {**result, "status": "PENDING", "reason": "Register a required protocol-1 collector in policy.checks for this phase"}, None
    plan = performance_plan(behavior_plan(root, p, metadata["id"]))
    try:
        signature = performance_input_signature(root, p, directory, metadata["id"], contract, check, plan)
    except KitError as exc:
        return {**result, "status": "PENDING", "reason": str(exc)}, None
    explicit = any(item["agreement"] == relative for item in plan)
    signature_sha = digest(dump(signature).encode())
    result.update(signature=signature_sha, input_sha256=signature["inputs"])
    anchor = read_json(directory / "performance-baselines.json", {}).get(identity, {})
    original_record = None
    try:
        if anchor:
            original_record = performance_snapshot(root, anchor, identity, metadata["id"])
            if original_record["signature"] != signature:
                raise KitError("Frozen agreement or collector inputs have a different fingerprint")
        elif phase == "delivery" and (explicit or compare):
            raise KitError("No original snapshot recorded. Run ready on the confirmed original to freeze the agreement.")
    except (KeyError, TypeError, KitError, OSError, ValueError) as exc:
        return {**result, "status": "PENDING", "baseline_gap": str(exc),
                "reason": "Restore the frozen protocol and inputs, or establish a new version on the original."}, None
    if selected and check["name"] not in selected:
        return {**result, "status": "NOT_RUN", "reason": "Required performance collector was not selected"}, None
    _, original_ref, trusted = refs
    source_ref = original_ref or (git(root, "rev-parse", "HEAD", optional=True) or b"").decode().strip() or None
    frozen = {"schema_version": 1, "change": metadata["id"], "experiment": identity, "signature": signature,
              "source_ref": source_ref, "ready_fingerprint": fingerprint_before, "run_id": run_dir.name}
    if phase == "ready":
        if not trusted or any(f["code"] in {"baseline-late", "baseline-origin", "baseline-anchored"} for f in findings):
            return {**result, "status": "PENDING", "reason": "Restore the confirmed pre-change source to freeze the performance agreement"}, None
        if anchor and anchor["source_ref"] != source_ref:
            return {**result, "status": "PENDING", "reason": "This agreement already has evidence from a different original"}, None
        if not compare:
            result.update(status="PASS", reason="Candidate-only absolute agreement; no original measurement required")
            if not explicit or anchor:
                return result, None
            return freeze_performance(p, result, frozen, explicit)
        sources = performance_original_sources(root, p, metadata, agreement, source_ref)
        current = scoped_sources(root, p, agreement["paths"])
        expanded_scope = {**metadata, "scope": agreement["paths"], "scope_exclusions": []}
        accepted = latest_accepted_sources(root, p, expanded_scope)
        if (not sources or current != sources
                or any(sources.get(path) != sha for path, sha in accepted.items())):
            return {**result, "status": "PENDING", "reason": "Original affected source paths differ or cannot be established"}, None
    side = "baseline" if phase == "ready" else "candidate"
    output = run_dir / f"performance-{identity}.json"
    collector_dir = run_dir / f"collector-{identity}"
    collector_dir.mkdir()
    observation = run_check(root, check, collector_dir, execution_env={"ARK_PERFORMANCE_PROTOCOL": "1", "ARK_PERFORMANCE_REPORT": str(output),
                                                                          "ARK_PERFORMANCE_PHASE": side, "ARK_PERFORMANCE_ID": identity,
                                                                          "ARK_RUN_ID": run_dir.name})
    result["collector"] = observation
    if observation["status"] != "PASS":
        return {**result, "status": observation["status"], "reason": "Performance collector did not pass"}, None
    try:
        if output.stat().st_size > 32 * 1024 * 1024:
            raise KitError("Performance collector exceeds the raw evidence limit")
        raw_bytes = safe(root, output.relative_to(root).as_posix()).read_bytes()
        result["raw"] = {"path": output.relative_to(root).as_posix(), "sha256": digest(raw_bytes), "run_id": run_dir.name}
        raw = json.loads(raw_bytes)
        values, guards = performance_parse(agreement, raw, run_dir.name, side)
    except (KitError, OSError, ValueError) as exc:
        return {**result, "status": "PENDING", "reason": str(exc)}, None
    if phase == "ready":
        judgment = performance_judgment(agreement, values, guards)
        # Baseline can already violate the limit. Preserve that fact independently of evidence validity.
        for entry in judgment["metrics"]:
            if "absolute" in entry:
                entry["baseline_absolute"] = entry.pop("absolute")
            entry.pop("relative", None)
            entry["status"] = values[entry["name"]]["status"]
        result.update(judgment, status=overall(guards + [entry for entry in judgment["metrics"] if entry["required"]], []))
        if result["status"] != "PASS" or anchor:
            return result, None
        frozen.update(source_files=sources, collector=observation,
                      collector_log=safe(root, observation["log"]).read_text(encoding="utf-8", errors="replace"),
                      raw=raw_bytes.decode("utf-8"), raw_sha256=digest(raw_bytes))
        return freeze_performance(p, result, frozen, explicit)
    baseline = None
    if compare:
        try:
            baseline = performance_original_values(root, p, metadata, agreement, original_record, source_ref,
                                                   trusted, observation["environment"])
            result["baseline"] = {key: anchor[key] for key in ("snapshot", "sha256", "run_id", "source_ref")}
        except (KeyError, TypeError, KitError, OSError, ValueError) as exc:
            result["baseline_gap"] = f"Restore comparable original evidence. {exc}"
    elif anchor:
        result["protocol"] = {key: anchor[key] for key in ("snapshot", "sha256", "run_id", "source_ref")}
    result.update(performance_judgment(agreement, values, guards, baseline))
    return result, None


def performance_exceptions(root, p, metadata, contract, changed, renames=()):
    """Report time-limited operational decisions without changing the measured gate."""
    agreement = contract[1]
    matched = {path for path in changed if performance_matches(contract, [path])}
    admitted = set(changed)
    matched.update(path for pair in renames if admitted.intersection(pair) and performance_matches(contract, pair)
                   for path in pair)
    affected = sorted(matched | managed_rename_paths(matched, renames))
    checked = datetime.now(timezone.utc)
    decisions = []
    for relative in agreement.get("exceptions", []):
        path = safe(root, relative)
        row = {"adr": relative, "status": "INVALID", "evaluated_at": checked.isoformat()}
        decisions.append(row)
        if not under(relative, p["paths"]["adr"]) or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
            identity, metric, change = proposal_field(text, "Performance-Exception").split()
            expiry = proposal_field(text, "Expires")
            deadline = datetime.strptime(expiry, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            scope = [part.strip().strip("`") for part in proposal_field(text, "Exception-Scope").split(",")]
            recovery = proposal_field(text, "Recovery")
            for value in scope:
                safe(root, value)
        except (KitError, ValueError, OSError):
            continue
        if (identity != agreement["id"] or metric not in agreement["metrics"] or not ID.fullmatch(change) or not recovery
                or (adr_status(text) or (None,))[0] != "Accepted" or accepted_adr_findings(root, p, [relative])):
            continue
        if metadata["id"] != change:
            status = "OUTSIDE_CHANGE"
        elif not affected or not all(any(under(file, prefix) for prefix in scope) for file in affected):
            status = "OUTSIDE_SCOPE"
        else:
            status = "EXPIRED" if checked >= deadline else "APPLICABLE"
        row.update(status=status, change=change, metric=metric, expires=expiry, scope=scope,
                   expired=checked >= deadline, matched_paths=affected, recovery=recovery)
    return decisions


def verify_performance(root, p, directory, metadata, phase, refs, changed, catalogs, fingerprint_before,
                       run_dir, selected, findings, renames=()):
    contracts, issues = performance_findings(root, p, directory, metadata, phase, changed, *catalogs)
    findings.extend(issues)
    performance, snapshots = [], []
    for _, contract in sorted(contracts.items()):
        row, snapshot = performance_run(root, p, directory, metadata, contract, phase, refs,
                                        fingerprint_before, run_dir, selected, findings)
        if phase == "delivery" and contract[1].get("exceptions"):
            row["operational_exceptions"] = performance_exceptions(root, p, metadata, contract, changed, renames)
        performance.append(row)
        if snapshot:
            snapshots.append((row["id"], snapshot))
    return performance, snapshots


def performance_close(root, p, directory, metadata, result, refs, actual):
    base = result.get("base")
    authority, governed, _ = performance_context(root, p, directory, metadata, base, actual)
    changed = scoped_performance_diff(metadata, actual[0], governed)
    contracts, findings = performance_findings(root, p, directory, metadata, "delivery", changed, *authority)
    if findings:
        raise KitError(findings[0]["message"])
    observed = result.get("performance", {}).get("contracts", [])
    rows = {row["id"]: row for row in observed}
    if rows.keys() != contracts.keys() or len(rows) != len(observed):
        raise KitError("Current performance obligations differ from the delivery report; rerun delivery")
    anchors = read_json(directory / "performance-baselines.json", {})
    plan = performance_plan(behavior_plan(root, p, metadata["id"]))
    for identity, contract in contracts.items():
        row = rows[identity]
        _, agreement, _ = contract
        try:
            run_id = result["run_id"]
            reference = row["raw"]
            path = f".ai/runtime/runs/{run_id}/performance-{identity}.json"
            if reference["path"] != path or reference["run_id"] != run_id:
                raise KitError("Candidate sample reference does not identify this delivery run")
            raw_file = safe(root, path)
            if raw_file.stat().st_size > 32 * 1024 * 1024:
                raise KitError("Candidate sample evidence exceeds the raw evidence limit")
            raw = raw_file.read_bytes()
            if digest(raw) != reference["sha256"]:
                raise KitError("Candidate sample digest differs from the delivery report")
            check = next(check for check in p["checks"] if check["name"] == agreement["check"])
            signature = performance_input_signature(root, p, directory, metadata["id"], contract, check, plan)
            if digest(dump(signature).encode()) != row["signature"]:
                raise KitError("Candidate protocol fingerprint changed")
            baseline = None
            if identity in anchors:
                record = performance_snapshot(root, anchors[identity], identity, metadata["id"])
                if record["signature"] != signature:
                    raise KitError("Ready and delivery performance protocols differ")
                if record.get("raw") is not None:
                    source_ref = refs[1] or (git(root, "rev-parse", "HEAD", optional=True) or b"").decode().strip() or None
                    baseline = performance_original_values(root, p, metadata, agreement, record, source_ref,
                                                           refs[2], row["collector"]["environment"])
            elif any(item["agreement"] == contract[0] for item in plan):
                raise KitError("Frozen protocol receipt is missing")
            values, guards = performance_parse(agreement, json.loads(raw), run_id, "candidate")
            recomputed = performance_judgment(agreement, values, guards, baseline)
            if recomputed["status"] != "PASS" or any(row[key] != value for key, value in recomputed.items()):
                raise KitError("Candidate samples do not reproduce the passing performance decision")
        except (KeyError, TypeError, ValueError, OSError, KitError, StopIteration) as exc:
            raise KitError(f"Performance evidence for {identity} cannot be verified; rerun delivery: {exc}") from exc


def persist_performance_baselines(root, directory, baseline_writes):
    pointer = directory / "performance-baselines.json"
    with lock(root, "performance-baselines"):
        anchors = read_json(pointer, {})
        if any(identity in anchors for identity, _ in baseline_writes):
            raise KitError("Performance baseline was recorded concurrently; retain it and rerun against the original.")
        writes = {path: content for _, (path, content, _) in baseline_writes}
        anchors.update({identity: anchor for identity, (_, _, anchor) in baseline_writes})
        writes[pointer.relative_to(root).as_posix()] = dump(anchors)
        transact(root, writes)
