# Verified downstream contracts carried forward by native Change archives.

CONSUMER_RECEIPTS = ".ai/consumer-acceptance"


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


def consumer_input_paths(root, case, definitions):
    fixtures, supporting = case.get("fixtures", []), case.get("observation_inputs", [])
    if any(not isinstance(paths, list) or any(not isinstance(path, str) for path in paths)
           for paths in (fixtures, supporting)):
        raise KitError("Consumer observation inputs must be repository-relative files")
    return set(fixtures + supporting).union(*(direct_command_inputs(root, check) for check in definitions))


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
    inputs = consumer_input_paths(root, case, definitions.values())
    files = {path: file_identity(root, path) for path in sorted(inputs)}
    if None in files.values():
        return None
    return {"expected": case["expected"], "fixtures": sorted(fixtures), "files": files, "checks": definitions,
            "observations": {check: sorted(observed[check]) for check in case["checks"]}}


def consumer_semantics_current(root, p, assertion):
    definitions = {row["name"]: row for row in p["checks"] if row["name"] in assertion["checks"]}
    return (definitions == assertion["checks"]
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


def stored_consumer_acceptances(root):
    source = governance_source(root)
    history = recorded_paths(root, CONSUMER_RECEIPTS + "/*.json") if source != "local" else {}
    current = {file.relative_to(root).as_posix(): file for file in safe(root, CONSUMER_RECEIPTS).glob("*.json")}
    accepted = {}
    for path in dict.fromkeys([*history, *sorted(current)]):
        revision = history.get(path)
        actual = current[path].read_bytes() if path in current else None
        raw = git_file(root, revision, path) if revision else actual
        try:
            record = read_consumer_receipt(raw)
            if path != f"{CONSUMER_RECEIPTS}/{record['change']}.json" or not ID.fullmatch(record["change"]):
                raise KitError("Consumer acceptance path and Change identity differ")
        except (KitError, KeyError, TypeError, ValueError):
            raise KitError(f"Restore the verified consumer acceptance record: {path}") from None
        accepted[record["change"]] = (record, revision, raw == actual and source != "shallow")
    return accepted


def archived_consumer_receipt(root, directory, change):
    if directory.parent.name != "archive":
        return None
    relative = f"{CONSUMER_RECEIPTS}/{change}.json"
    revision = recorded_paths(root, relative).get(relative)
    if revision:
        return read_consumer_receipt(git_file(root, revision, relative))
    path = safe(root, relative)
    return read_consumer_receipt(path.read_bytes()) if path.is_file() else None


def behavior_plan_file(root, p, change, directory=None):
    directory = directory or change_at(root, p, change)[0]
    fallback = (directory / "behavior-plan.json").relative_to(root).as_posix()
    return safe(root, p.get("behavior_plans", {}).get(change, fallback))


def continuity_scope_identity(metadata):
    return {key: metadata.get(key) for key in ("id", "kind", "scope", "scope_source", "scope_exclusions")}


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
    metadata = (read_json(metadata_file) if metadata_file.is_file()
                else file_change_metadata(root, p, directory) if proposal.is_file() else {})
    if (file_identity(root, f"{relative}/proposal.md") != record["proposal_sha256"]
            or continuity_scope_identity(metadata) != record["scope"]):
        return plan, {"status": "FAIL", "code": "consumer-continuity-history", "message":
                      f"Restore the original archived Proposal and scope for {change}."}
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


def legacy_continuity_inputs(root, p, accepted):
    archive = p["paths"]["changes"] + "/archive"
    history = recorded_paths(root, archive + "/*/behavior-plan.json")
    for relative, revision in recorded_paths(root, archive + "/*/proposal.md").items():
        history.setdefault(relative.removesuffix("proposal.md") + "behavior-plan.json", revision)
    for directory in change_directories(root, p, archived=True):
        if directory.parent.name != "archive":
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
    matched = {path for path in changed if any(under(path, scope) for scope in paths)}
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


def accepted_consumer_catalog(accepted, verified_archives, relevant=None):
    retired = {tuple(row["previous"]) for change in verified_archives for row in accepted[change][0]["assertions"]
               if row.get("previous")}
    catalog = {}
    for record, _, _ in accepted.values():
        if relevant is not None and record["change"] not in relevant:
            continue
        for row in record["assertions"]:
            key = row["consumer"], row["id"], row["identity"]
            if key not in retired and (not row.get("previous") or record["change"] in verified_archives):
                catalog[key] = row
    return catalog


def accepted_replacement(root, p, name, old, cases, current):
    replacement = next((case for case in cases.values() if case and case["effect"] == "target"
                        and case.get("replaces") == old["id"]), None)
    if not replacement:
        return None
    new = current.get((name, replacement["id"]))
    if not new or not consumer_semantics_current(root, p, old["assertion"]):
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
    return new if (adr_status(text) or (None,))[0] == "Accepted" and proposal_field(text, "Consumer-Transition") == marker else None


def continuity_findings(root, p, directory, metadata, changed, accepted):
    change = metadata["id"]
    if directory.parent.name == "archive" and change in accepted:
        preceding = list(accepted).index(change)
        accepted = dict(list(accepted.items())[:preceding + 1])
    plan = behavior_plan(root, p, change)
    declared = continuity_paths(root, plan)
    consumers = consumer_cases(plan)
    findings, inherited = [], []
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
    relevant = {}
    verified_archives = set()
    for old_change, (record, revision, intact) in accepted.items():
        same_archive = old_change == change and directory.parent.name == "archive"
        if not same_archive and (old_change == change or not continuity_scope(metadata, changed, accepted_consumer_paths(record))):
            continue
        archive, issue = consumer_archive_findings(root, p, record, intact)
        if issue:
            findings.append(issue)
        else:
            verified_archives.add(old_change)
        if same_archive:
            for row in record["assertions"]:
                candidate = current.get((row["consumer"], row["id"]))
                if candidate is None or candidate["identity"] != row["identity"]:
                    findings.append({"status": "PENDING", "code": "consumer-continuity-origin", "message":
                                     f"The archived observation no longer has its verified inputs: {row['id']}"})
        else:
            relevant[old_change] = (archive, revision, record)
            inherited.append({"archive": archive, "revision": revision, "sha256": record["plan_sha256"],
                              "consumers": record["plan"]["consumers"]})
    for old_change, relative, paths in legacy_continuity_inputs(root, p, accepted):
        if old_change != change and continuity_scope(metadata, changed, paths):
            findings.append({"status": "PENDING", "code": "consumer-continuity-origin", "message":
                             f"Recover the verified acceptance for visible archived consumer plan: {relative}"})
    for key, old in accepted_consumer_catalog(accepted, verified_archives, relevant).items():
        name, identity, sha = key
        candidate = current.get((name, identity))
        if (candidate and candidate["identity"] == sha and consumers[name][identity]["effect"] == "preserve"):
            continue
        replacement = accepted_replacement(root, p, name, old, consumers.get(name, {}), current) if declared else None
        if replacement:
            replacement["previous"] = list(key)
        else:
            findings.append({"status": "FAIL", "code": "inherited-consumer", "message":
                             f"Preserve the verified observation of {name} case {identity}, or approve an exact replacement."})
    if not declared or directory.parent.name == "archive":
        return findings, inherited, None
    source = behavior_plan_file(root, p, change)
    relative = (directory / "proposal.md").relative_to(root).as_posix()
    native = source == directory / "behavior-plan.json"
    enrollment = {"schema_version": 1, "change": change, "scope": continuity_scope_identity(metadata),
                  "proposal_sha256": file_identity(root, relative), "plan_sha256": digest(source.read_bytes()),
                  "plan_source": source.relative_to(root).as_posix(),
                  "native_plan_sha256": file_identity(root, (directory / "behavior-plan.json").relative_to(root).as_posix()),
                  "plan": {"consumers": {}, **plan},
                  "archived_plan": "behavior-plan.json" if native else "consumer-plan.json",
                  "assertions": list(current.values())}
    return findings, inherited, enrollment


def continuity_global_findings(root, p, changed, accepted):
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
    for _, relative, paths in legacy_continuity_inputs(root, p, accepted):
        if any(path == relative or any(under(path, scope) for scope in paths) for path in changed):
            findings.append({"status": "PENDING", "code": "consumer-continuity-origin", "message":
                             f"Recover the verified acceptance for visible archived consumer plan: {relative}"})
    return findings, verified


def consumer_runtime_drift(root, p, accepted, verified):
    checks = {item["name"]: item for item in p["checks"]}
    drift = set()
    for row in accepted_consumer_catalog(accepted, verified, verified).values():
        assertion = row["assertion"]
        drift.update(path for path, sha in assertion["files"].items() if file_identity(root, path) != sha)
        if any(checks.get(name) != definition for name, definition in assertion["checks"].items()):
            drift.add(POLICY)
    return drift


def persist_consumer_acceptance(root, p, directory, enrollment, result, observations):
    if enrollment is None:
        return
    change = enrollment["change"]
    relative = f"{CONSUMER_RECEIPTS}/{change}.json"
    path = safe(root, relative)
    if path.is_file():
        accepted = read_consumer_receipt(path.read_bytes())
        if {key: value for key, value in accepted.items() if key != "delivery"} != enrollment:
            raise KitError("This Change already has a different verified consumer acceptance; use a follow-up Change")
        record = accepted
    else:
        record = {**enrollment, "delivery": {"run_id": result["run_id"], "fingerprint": result["fingerprint"],
                                             "observations": observations}}
    writes = {relative: dump({"record": record, "sha256": digest(dump(record).encode())})}
    if enrollment["archived_plan"] == "consumer-plan.json":
        snapshot = directory / "consumer-plan.json"
        raw = behavior_plan_file(root, p, change).read_bytes()
        if digest(raw) != enrollment["plan_sha256"]:
            raise KitError("The effective consumer plan changed after verification")
        writes[snapshot.relative_to(root).as_posix()] = raw
    transact(root, writes)
