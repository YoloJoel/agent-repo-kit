CAPABILITY_INDEX_START = b"<!-- ark:capability-index:start"
CAPABILITY_INDEX_END = b"<!-- ark:capability-index:end -->"
CHECK_DIGEST = re.compile(r"[0-9a-f]{64}")


def capability_index_host(p):
    return p["paths"].get("capability_index", p["paths"].get("context", "docs/project-context.md"))


def capability_index_block(raw):
    """Return the owned byte range, including the separator added on adoption."""
    if CAPABILITY_INDEX_START not in raw and CAPABILITY_INDEX_END not in raw:
        return None
    if raw.count(CAPABILITY_INDEX_START) != 1 or raw.count(CAPABILITY_INDEX_END) != 1:
        raise KitError("Malformed or duplicate capability-index markers")
    start, stop = raw.index(CAPABILITY_INDEX_START), raw.index(CAPABILITY_INDEX_END)
    header = re.match(rb"<!-- ark:capability-index:start sha256=([0-9a-f]{64}) gap=([012]) -->(\r?\n)", raw[start:])
    if not header or stop < start + header.end() or raw[stop - 1:stop] != b"\n":
        raise KitError("Malformed capability-index markers")
    checksum, gap, newline = header.groups()
    if digest(raw[start + header.end():stop].replace(b"\r\n", b"\n")).encode() != checksum:
        raise KitError("The capability-index block was edited; restore the generated block before refreshing")
    removed_prefix = newline * int(gap)
    end = stop + len(CAPABILITY_INDEX_END)
    if (start < len(removed_prefix) or raw[start - len(removed_prefix):start] != removed_prefix
            or raw[end:end + len(newline)] != newline):
        raise KitError("Malformed capability-index block boundary")
    return start - len(removed_prefix), end + len(newline), int(gap), newline


def capability_index_check_inputs(root, p):
    """Resolve the repository files selected by native command arguments and entry points."""
    return {check["name"]: consumer_command_inputs(root, check, resolve_aliases=True)[0]
            for check in p["checks"] if check.get("type", "command") == "command"}


def capability_index_host_input(root, p):
    """Capture the host's human bytes separately from the existing full fingerprint."""
    name = capability_index_host(p)
    try:
        path = safe(root, name)
        if not path.is_file():
            return None
        raw = path.read_bytes()
        block = capability_index_block(raw)
        human = raw[:block[0]] + raw[block[1]:] if block else raw
        return {"path": name, "sha256": digest(human)}
    except (KitError, OSError):
        return None


def capability_index_reviewed_map(root, p, record):
    if not record:
        return {}
    name = record["document"]
    path = safe(root, name)
    raw = path.read_bytes() if path.is_file() else None
    try:
        if raw is not None and digest(raw) == record["sha256"]:
            data = json.loads(raw)
            if isinstance(data, dict) and isinstance(data.get("capabilities"), list):
                return data
        snapshot = evidence_root(p) + "/capabilities/" + digest(dump(record).encode())
        saved = safe(root, snapshot + "/map.json")
        if saved.is_file() and digest(saved.read_bytes()) == record.get("map_sha256"):
            return read_json(saved)
    except (ValueError, UnicodeError):
        pass
    return {}


def capability_index_requirements(root, p):
    specs = {}
    for spec in current_spec_records(root, p):
        ref = {field: spec[field] for field in ("id", "label", "path", "line")}
        for key in {spec["id"], spec["label"]}:
            specs.setdefault(key, []).append(ref)
    return specs


def capability_index_units(record, inventory, capabilities, specs):
    """Associate declared capability or requirement IDs and follow explicit dependencies."""
    units = {unit["id"]: unit for unit in inventory.get("units", [])
             if record.get("unit_sha256", {}).get(unit["id"]) == digest(dump(unit).encode())}
    linked = {}
    for cap in capabilities:
        identities = set(cap.get("requirements", []))
        identities.update(specs[key][0]["id"] for key in list(identities) if len(specs.get(key, [])) == 1)
        direct = {name for name, unit in units.items()
                  if unit.get("capability") == cap["id"] or unit.get("requirement") in identities}
        dependencies = set(direct)
        pending = list(direct)
        while pending:
            for name in units[pending.pop()].get("depends_on", []):
                if name in units and name not in dependencies:
                    dependencies.add(name)
                    pending.append(name)
        linked[cap["id"]] = (direct, dependencies)
    return units, linked


def capability_index_obligations(p, capabilities, specs, units, linked, probes):
    identities = {key: refs[0]["id"] for key, refs in specs.items() if len(refs) == 1}
    check_users, declared = {}, {}
    for identity, mapping in p.get("requirements", {}).items():
        canonical = identities.get(identity, identity)
        for check in mapping.get("checks", []):
            check_users.setdefault(check, set()).add(canonical)
        declared.setdefault(canonical, set()).update(mapping.get("checks", []))
    mapped = [row for row in probes if row["mapped"]]
    for row in mapped:
        if requirement := identities.get(row["requirement"]):
            check_users.setdefault(row["check"], set()).add(requirement)

    output = {}
    for cap in capabilities:
        names = {identities[key] for key in cap.get("requirements", []) if key in identities}
        direct, _ = linked[cap["id"]]
        rows = [row for row in mapped if row["unit"] in direct]
        exact = {(row["check"], row["case"]) for row in rows}
        mapped_requirements = {identities.get(row["requirement"]) for row in rows}
        for check in p["checks"]:
            name = check["name"]
            users = check_users.get(name, set())
            cases = check.get("case_report", {}).get("required_cases", [])
            # The configured case list can be attributed to a single requirement.
            # A shared check needs explicit case-to-requirement mappings.
            if cases and len(users) == 1 and users <= names:
                exact.update((name, case) for case in cases)
                mapped_requirements.update(users)
        checks = set().union(*(declared.get(name, set()) for name in names))
        for name in direct:
            checks.update(check for test in units[name].get("tests", []) for check in test.get("checks", []))
        output[cap["id"]] = {"cases": exact, "checks_without_cases": checks - {check for check, _ in exact},
                             "requirements": names, "missing_requirements": names - mapped_requirements,
                             "probe_required": any(row["check"] == check["name"] and not check.get("case_report")
                                                   for row in rows for check in p["checks"])}
    return output


def capability_index_archive_scope(record, obligations):
    cases = {case["id"]: case for case in record["plan"]["cases"]}
    mapped_cases = set().union(*(item["cases"] for item in obligations.values()))
    affected, links = set(), []
    if not record["assertions"]:
        raise KitError("The accepted consumer assertion scope is unavailable.")
    for assertion in record["assertions"]:
        pairs = {(check, case) for check, cases in assertion["assertion"]["observations"].items() for case in cases}
        source = cases.get(assertion["id"], {}).get("source")
        named = {name for name, obligation in obligations.items() if source in obligation["requirements"]}
        matched = named | {name for name, obligation in obligations.items() if pairs & obligation["cases"]}
        affected.update(matched if named or pairs and pairs <= mapped_cases else obligations)
        links.append((assertion, sorted(pairs), matched))
    return sorted(affected), links


def capability_index_archive_publication(root, record, directory, revision, trusted_lineage):
    """Locate an accepted declaration from Git independently of its working copies."""
    if not directory or not revision or not trusted_lineage:
        return None
    name = record["change"]
    receipt = git_file(root, revision, f"{CONSUMER_RECEIPTS}/{name}.json")
    if not receipt or read_consumer_receipt(receipt) != record:
        return None
    relative = directory.relative_to(root).as_posix()
    plan_name = record["archived_plan"]
    if plan_name not in {"behavior-plan.json", "consumer-plan.json"}:
        return None
    plan = f"{relative}/{plan_name}"
    files = {plan: record["plan_sha256"], f"{relative}/proposal.md": record["proposal_sha256"]}
    if plan_name == "consumer-plan.json" and record.get("native_plan_sha256"):
        files[f"{relative}/behavior-plan.json"] = record["native_plan_sha256"]
    if any(not (raw := git_file(root, revision, path)) or digest(raw) != expected for path, expected in files.items()):
        return None
    delivery = record["delivery"]
    if "scope_acceptance_sha256" in delivery:
        proposal = git_file(root, revision, f"{relative}/proposal.md")
        scope, binding = native_scope_acceptance(root, directory, proposal, revision, delivery, committed=True)
        if (not binding or binding != delivery["scope_acceptance_sha256"]
                or runtime_scope_identity(scope) != runtime_scope_identity(record["scope"])):
            return None
    return plan


def capability_index_archive_evidence(root, record, revision, plan):
    relative = PurePosixPath(plan).parent.as_posix()
    proposal = git_file(root, revision, f"{relative}/proposal.md").decode("utf-8")
    adr = proposal_field(proposal, "ADR").strip("`")
    if adr and not accepted_adr_body(root, revision, adr):
        adr = ""
    delivery = record["delivery"]
    native = git_file(root, revision, f"{relative}/{NATIVE_DELIVERY}")
    artifact = json.loads(native) if native else native_verification_report(root, root / relative, revision)
    if (not isinstance(artifact, dict) or any(artifact.get(key) != delivery[key] for key in ("run_id", "fingerprint"))
            or not valid_capability_revision(artifact.get("source_ref"))):
        raise KitError("Restore the accepted delivery binding.")
    proofs = {(proof["check"], case) for proof in delivery["observations"] for case in proof["cases"]
              if CHECK_DIGEST.fullmatch(proof["sha256"]) and proof["format"] in {"ark-json", "junit"}}
    return relative, adr, artifact["source_ref"], proofs


def capability_index_archive_hints(root, directory, revision):
    """Notice a declaration even when its accepted receipt cannot be recovered."""
    for name in ("consumer-plan.json", CONSUMER_ORIGINAL, "behavior-plan.json", "verification.json"):
        relative = (directory / name).relative_to(root).as_posix()
        try:
            if revision and (raw := git_file(root, revision, relative)) is not None:
                data = json.loads(raw)
            elif safe(root, relative).is_file():
                data = read_json(safe(root, relative))
            else:
                continue
            if name in {"consumer-plan.json", CONSUMER_ORIGINAL}:
                return True
            if name == "behavior-plan.json" and (not isinstance(data, dict) or data.get("consumers")):
                return True
            if name == "verification.json" and isinstance(data, dict) and data.get("consumer_acceptance"):
                return True
        except (KitError, OSError, ValueError):
            if name != "verification.json":
                return True
    return False


def capability_index_archives(root, p, obligations):
    """Keep accepted obligations, current integrity and historical observations separate."""
    histories = {name: [] for name in obligations}
    consumers = {name: [] for name in obligations}
    problems = []
    try:
        accepted = stored_consumer_acceptances(root, problems=problems)
    except (KitError, OSError, ValueError):
        problems.append("Restore the verifiable consumer acceptance inventory.")
        accepted = {}
    findings = [{"code": "consumer-history", "message": message, "capabilities": sorted(obligations)}
                for message in problems]
    archive_root = safe(root, p["paths"]["changes"] + "/archive")
    published = recorded_paths(root, p["paths"]["changes"] + "/archive/*/proposal.md")
    directories = {root / PurePosixPath(path).parent: ref for path, ref in published.items()}
    if archive_root.is_dir():
        for path in archive_root.iterdir():
            if path.is_dir() and not path.is_symlink():
                directories.setdefault(path, None)
    by_change = {}
    for directory, revision in directories.items():
        change = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", directory.name)
        by_change.setdefault(change, []).append((directory, revision))
        if change not in accepted and capability_index_archive_hints(root, directory, revision):
            findings.append({"code": "consumer-continuity-origin",
                             "message": f"Restore the accepted consumer receipt for {change}.",
                             "capabilities": sorted(obligations)})

    records, paths, metadata = {}, {}, {}
    trusted_lineage = governance_source(root) == "git"
    for name, (record, revision, intact) in accepted.items():
        try:
            plan, finding = consumer_archive_findings(root, p, record, intact)
        except (KitError, ValueError, TypeError, KeyError, OSError):
            plan, finding = None, {"code": "consumer-history", "message": f"Restore the consumer archive for {name}."}
        try:
            affected, links = capability_index_archive_scope(record, obligations)
            if finding:
                candidates = [path for path, ref in by_change.get(name, []) if ref == revision]
                directory = candidates[0] if len(candidates) == 1 else None
                plan = capability_index_archive_publication(root, record, directory, revision, trusted_lineage)
            if not revision or not plan:
                # A working copy alone cannot prove the scope of a missing acceptance.
                affected = sorted(obligations)
            else:
                records[name], paths[name], metadata[name] = accepted[name], plan, links
        except (KitError, OSError, ValueError, TypeError, KeyError):
            affected = sorted(obligations)
            if not finding:
                finding = {"code": "consumer-history", "message": f"Restore the accepted assertion bindings for {name}."}
        if finding or not revision or not plan:
            detail = finding or {"code": "consumer-continuity-origin", "message": f"Restore the published acceptance for {name}."}
            findings.append({"code": detail["code"], "message": detail["message"], "capabilities": affected})

    catalog = accepted_consumer_catalog(records, set(records))
    active = {name: {} for name in obligations}
    for change, (record, revision, _) in records.items():
        try:
            archive, adr, source_ref, proofs = capability_index_archive_evidence(root, record, revision, paths[change])
        except (KitError, OSError, ValueError, TypeError, KeyError):
            archive, adr, source_ref, proofs = None, "", None, set()
            affected, _ = capability_index_archive_scope(record, obligations)
            findings.append({"code": "consumer-report", "message": f"Restore attributable execution for {change}.",
                             "capabilities": affected})
        per_capability = {}
        for assertion, pairs, matched in metadata[change]:
            key = consumer_row_key(assertion)
            for name in sorted(matched):
                if key in catalog:
                    item = active[name].setdefault(key, {
                        "id": assertion["consumer"], "case": assertion["id"], "identity": assertion["identity"],
                        "checks": pairs, "inputs": assertion["assertion"]["files"], "archives": [], "decisions": []})
                    item["archives"].append(paths[change])
                    if adr and adr not in item["decisions"]:
                        item["decisions"].append(adr)
                per_capability.setdefault(name, set()).update(pair for pair in pairs if pair in proofs)
        for name, observed in per_capability.items():
            if observed:
                delivery = record["delivery"]
                histories[name].append({"status": "PASS", "run_id": delivery["run_id"], "source_ref": source_ref,
                                        "fingerprint": delivery["fingerprint"], "report": f"{CONSUMER_RECEIPTS}/{change}.json",
                                        "archive": archive, "cases": sorted(observed), "sequence": record.get("sequence", 0),
                                        "archive_revision": revision})
    consumers = {name: list(items.values()) for name, items in active.items()}
    return consumers, histories, findings, accepted


def valid_capability_revision(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", value)


def capability_index_run_json(root, path):
    try:
        data = read_json(safe(root, path), {})
        return data if isinstance(data, dict) else {}
    except (KitError, OSError, ValueError):
        return {}


def capability_index_run_interval(run, report):
    """Fall back to the run identity's second when exact execution timing is unavailable."""
    try:
        second = datetime.strptime(run.split("-", 1)[0], "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None
    try:
        started = datetime.fromisoformat(report["run_started"])
        finished = datetime.fromisoformat(report["run_finished"])
        if started.tzinfo is not None and finished.tzinfo is not None:
            first, last = started.timestamp(), finished.timestamp()
            if first <= last and first < second + 1 and last >= second:
                return first, last
    except (ValueError, TypeError, KeyError, OSError, OverflowError):
        pass
    return second, second + 1


def capability_index_baseline_scope(report, run, result, artifacts):
    """Use a consistent selection record, corroborated by any surviving check artifacts."""
    if (report.get("schema_version") != 1 or report.get("report_kind") != "baseline-check-execution"
            or report.get("phase") != "baseline" or report.get("run_id") != run or report.get("result") != result):
        return None
    selected, configured, checks = (report.get(key) for key in ("selected_checks", "configured_checks", "checks"))
    if (not isinstance(selected, list) or not isinstance(configured, list) or not isinstance(checks, list)
            or any(not isinstance(name, str) or not ID.fullmatch(name) for name in selected + configured)
            or any(not isinstance(check, dict) or check.get("name") not in configured for check in checks)):
        return None
    selected_names = set(selected)
    if len(selected_names) != len(selected) or not selected_names <= set(configured) or not artifacts <= selected_names:
        return None
    if any(check["name"] not in selected_names and check.get("command_status") != "NOT_RUN" for check in checks):
        return None
    return selected_names


def capability_index_baseline_bound(report, inputs, path):
    binding = report.get("inputs")
    revision = report.get("source_ref")
    if (not isinstance(binding, dict) or inputs.get("schema_version") != 1
            or not isinstance(inputs.get("files"), dict) or not isinstance(inputs.get("policy"), dict)
            or (revision is not None and not valid_capability_revision(revision))
            or ("source_ref" in inputs and inputs["source_ref"] != revision)
            or report.get("business_checks_executed") is False
            or binding.get("path") != path or binding.get("binding") != "UNCHANGED_DURING_RUN"):
        return False
    signature = digest(dump(inputs).encode())
    return binding.get("sha256") == signature == binding.get("after_sha256")


def capability_index_delivery_scope(report, run, change, artifacts):
    checks = report.get("checks")
    if (report.get("schema_version") != 1 or report.get("phase") != "delivery"
            or report.get("run_id") != run or report.get("change") != change
            or not isinstance(checks, list)
            or any(not isinstance(check, dict) or not isinstance(check.get("name"), str)
                   or not ID.fullmatch(check["name"]) for check in checks)):
        return None
    if len({check["name"] for check in checks}) != len(checks):
        return None
    selected = {check["name"] for check in checks if not str(check.get("reason", "")).startswith("Not selected;")}
    return selected if artifacts <= selected else None


def capability_index_delivery_attempt(root, p, run, report, mirrors, artifacts):
    """Join the two copies by run and active Change before trusting any execution."""
    copies = [*([report] if report else []), *(item for _, item in mirrors)]
    owners = {owner for owner, _ in mirrors}
    if report and isinstance(report.get("change"), str):
        owners.add(report["change"])
    change = next(iter(owners)) if len(owners) == 1 else None
    scopes = [capability_index_delivery_scope(copy, run, change, artifacts) for copy in copies] if change else []
    selected = set().union(*scopes) if scopes and all(scope is not None for scope in scopes) else None
    windows = [window for copy in copies if (window := capability_index_run_interval(run, copy))]
    if not windows:
        return None
    interval = min(window[0] for window in windows), max(window[1] for window in windows)
    result = f".ai/runtime/runs/{run}/result.json"
    attempt = {"run_id": run, "result": result, "phase": "delivery", "change": change,
               "selected_checks": selected, "interval": interval, "bound": False}
    revision = report.get("source_ref")
    findings = report.get("findings")
    if (selected is None or len(mirrors) != 1 or mirrors[0] != (change, report)
            or not isinstance(report.get("fingerprint"), str) or not CHECK_DIGEST.fullmatch(report["fingerprint"])
            or revision is not None and not valid_capability_revision(revision)
            or not isinstance(findings, list)
            or any(not isinstance(finding, dict)
                   or finding.get("code") in {"inputs-changed", "consumer-continuity-history"} for finding in findings)):
        return attempt
    try:
        current = fingerprint(root, p, change) == report["fingerprint"]
    except (KitError, OSError, ValueError, TypeError, KeyError):
        return attempt
    attempt.update(checks=report["checks"], fingerprint=report["fingerprint"], source_ref=revision,
                   full_inputs_current=current, same_protocol=current, changed_inputs=set(), bound=True)
    attempt["observed_cases"], attempt["failed_checks"] = capability_index_observations(root, attempt)
    attempt["delivery_status"] = None if report.get("status") == "PASS" else "PENDING"
    return attempt


def capability_index_archived_deliveries(root, p, directories, accepted):
    """Locate historical run boundaries from published or independently mirrored evidence."""
    archived = {}
    for directory in directories:
        if not change_is_archived(root, p, directory):
            continue
        change = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", directory.name)
        if change in archived:
            archived[change] = ({}, None)
            continue
        mirror = native_verification_report(root, directory)
        _, revision, _ = accepted.get(change, (None, None, False))
        published = native_verification_report(root, directory, revision) if revision else mirror
        sealed = published.get("native_delivery_attempt")
        if not isinstance(sealed, dict) or sealed.get("change") != change:
            sealed = published if published.get("phase") == "delivery" and published.get("change") == change else {}
        run = sealed.get("run_id")
        # The exact published delivery can establish its timing. A saved acceptance
        # identity with a replaced report only identifies the run's second.
        timing = published if published.get("run_id") == run else {}
        interval = capability_index_run_interval(run, timing) if isinstance(run, str) and RUN_ID.fullmatch(run) else None
        archived[change] = (mirror, interval)
    return archived


def capability_index_is_archived_delivery(report, run, archived):
    owner = report.get("change")
    if not isinstance(owner, str) or owner not in archived:
        return False
    mirror, sealed = archived[owner]
    if report == mirror and capability_index_delivery_scope(report, run, owner, set()) is not None:
        return True
    observed = capability_index_run_interval(run, report)
    # A valid archive name alone cannot turn a newer, unattributed run into history.
    return bool(sealed and observed and observed[1] <= sealed[0])


def capability_index_local_runs(root, p, host_input, accepted):
    """Retain attempted runs even when the artifacts needed to verify them have gone missing."""
    directory = safe(root, ".ai/runtime/runs")
    runs, bound = [], []
    directories = change_directories(root, p, archived=True)
    active = {path.name: path for path in directories if not change_is_archived(root, p, path)}
    archived = None
    mirrors = {}
    for change, path in active.items():
        relative = path.relative_to(root).as_posix() + "/verification.json"
        report = capability_index_run_json(root, relative)
        run = report.get("run_id")
        if report.get("phase") == "delivery" and isinstance(run, str) and RUN_ID.fullmatch(run):
            mirrors.setdefault(run, []).append((change, report))
    for folder in sorted(directory.iterdir()) if directory.is_dir() else []:
        run = folder.name
        if not RUN_ID.fullmatch(run) or folder.is_symlink() or not folder.is_dir():
            continue
        names = {path.name for path in folder.iterdir()}
        artifacts = {check for name in names for check, _, suffix in [name.partition(".")]
                     if suffix in {"log", "cases.json", "cases.xml"} and ID.fullmatch(check)}
        if not artifacts and not names.intersection({"inputs.json", "result.json"}):
            continue
        prefix = folder.relative_to(root).as_posix()
        result, input_path = prefix + "/result.json", prefix + "/inputs.json"
        report = capability_index_run_json(root, result)
        phase, owner = report.get("phase"), report.get("change")
        phase = phase if isinstance(phase, str) else None
        if run in mirrors or phase == "delivery" and isinstance(owner, str) and owner in active:
            if attempt := capability_index_delivery_attempt(root, p, run, report, mirrors.pop(run, []), artifacts):
                runs.append(attempt)
            continue
        if "inputs.json" not in names and report.get("schema_version") == 1 and report.get("run_id") == run:
            if (phase == "ready" and isinstance(owner, str) and ID.fullmatch(owner)
                    or phase in {"structure", "specification"} and not artifacts):
                continue
            if phase == "delivery":
                if archived is None:
                    archived = capability_index_archived_deliveries(root, p, directories, accepted)
                if capability_index_is_archived_delivery(report, run, archived):
                    continue
        selected = capability_index_baseline_scope(report, run, result, artifacts)
        interval = capability_index_run_interval(run, report if selected is not None else {})
        if interval is None:
            continue
        if selected is None or not capability_index_baseline_bound(
                report, inputs := capability_index_run_json(root, input_path), input_path):
            runs.append({"run_id": run, "result": result, "phase": "baseline" if selected is not None else None,
                         "selected_checks": selected, "interval": interval, "bound": False})
            continue
        report.update(selected_checks=selected, interval=interval, bound=True, fingerprint=report["inputs"]["sha256"])
        bound.append((report, inputs, names))
        runs.append(report)

    live = {enabled: baseline_verification_inputs(root, p, enabled)
            for enabled in {"counterexamples" in inputs for _, inputs, _ in bound}}
    for report, inputs, artifacts in bound:
        current = live["counterexamples" in inputs]
        files = CapabilityReceiptFiles(inputs["files"])
        changed, unresolved = files.changed(root, CapabilityReceiptFiles(current["files"]))
        report["same_protocol"] = (inputs["policy"] == current["policy"]
                                   and inputs.get("counterexamples") == current.get("counterexamples"))
        report["full_inputs_current"] = report["same_protocol"] and not (changed or unresolved)
        if host_input is not None and inputs.get("capability_index_host") == host_input:
            changed.discard(host_input["path"])
        report["changed_inputs"] = changed
        report["unresolved_inputs"] = unresolved
        checks = capability_frozen_checks(inputs["policy"])
        formats, plain_proven = {}, {}
        same_probe_mode = ("counterexamples" in inputs) == ("counterexamples" in report)
        for name, check in checks.items():
            if check.get("type", "command") != "command":
                continue
            if reporter := check.get("case_report"):
                formats[name] = reporter["format"]
                plain_proven[name] = True
                continue
            probe = capability_probe_decision(inputs, name)
            if probe is True and python_probe_supported(check["argv"]):
                formats[name] = "ark-json"
            if probe is False and same_probe_mode and capability_probe_decision(report, name) is False:
                # Omitted settings or an unexplained case file leave the
                # invocation ambiguous. It can veto a root, not assign inputs.
                case_files = {name + ".cases.json", name + ".cases.xml"}
                plain_proven[name] = "counterexamples" in inputs and not (case_files & artifacts)
        logged = {} if changed else None
        report["observed_cases"], report["failed_checks"] = capability_index_observations(
            root, report, formats=formats, logged=logged)
        names = capability_recorded_invocations(report, checks, logged, plain_proven) if changed else set()
        report["direct_inputs"] = {name: capability_recorded_command(files, checks[name]) for name in names}
        report["assertions"] = capability_recorded_assertions(
            root, report, files, inputs["policy"], checks, report["direct_inputs"]) if names else []
        report["uses_counterexamples"] = "counterexamples" in inputs
    for run, copies in mirrors.items():
        if attempt := capability_index_delivery_attempt(root, p, run, {}, copies, set()):
            runs.append(attempt)
    return runs


def capability_index_observations(root, report, *, formats=None, logged=None):
    """Verify the native report and command log against the exact run and check."""
    observed, failures = {}, set()
    names = Counter(check["name"] for check in report["checks"]
                    if isinstance(check, dict) and isinstance(check.get("name"), str))
    for check in report["checks"]:
        if not isinstance(check, dict) or not isinstance(check.get("name"), str):
            continue
        name, execution = check["name"], check.get("case_execution", {})
        run = report["run_id"]
        if (name not in report["selected_checks"] or formats is not None
                and (names[name] != 1 or check.get("input_binding") != "UNCHANGED_DURING_CHECK")):
            continue
        try:
            directory = f".ai/runtime/runs/{run}"
            log = f"{directory}/{name}.log"
            if (not ID.fullmatch(name) or check.get("command_status") not in {"PASS", "FAIL"}
                    or type(check.get("exit_code")) is not int
                    or (check["exit_code"] == 0) != (check["command_status"] == "PASS")
                    or check.get("log") != log or not CHECK_DIGEST.fullmatch(check.get("log_sha256", ""))):
                continue
            log_path = safe(root, log)
            if not log_path.is_file():
                continue
            raw_log = log_path.read_bytes()
            if digest(raw_log) != check["log_sha256"]:
                continue
            # Use the writer's final-MiB rule on the same bytes we just verified,
            # even when the caller only needs history or current case status.
            empty_selection = empty_native_test_output(raw_log[-1024 * 1024:].decode("utf-8", errors="replace"))
            positive = not empty_selection and "empty_test_selection" not in check
            if logged is not None and (positive or not (formats or {}).get(name)):
                logged[name] = empty_selection
            if check["command_status"] == "FAIL":
                failures.add(name)
            if not isinstance(execution, dict):
                continue
            kind = execution.get("format")
            expected = f"{directory}/{name}.cases." + ("xml" if kind == "junit" else "json")
            if (formats is not None and (not kind or kind != formats.get(name))
                    or execution.get("report") != expected or execution.get("run_id") != run
                    or not CHECK_DIGEST.fullmatch(execution.get("sha256", ""))):
                continue
            cases = execution_cases(safe(root, expected), kind, run, bound=True, expected_sha=execution["sha256"])
            if cases == execution["cases"]:
                observed.update({(name, case["id"]): case["status"] for case in cases
                                 if positive or case["status"] == "FAIL"})
        except (KitError, OSError, ValueError, TypeError, KeyError, ET.ParseError):
            continue
    return observed, failures


def capability_index_execution(obligation, histories, runs, inputs):
    required = obligation["cases"]
    check_names = {check for check, _ in required} | obligation["checks_without_cases"]
    sealed = histories[-1] if histories else None
    historical = sealed if sealed and sealed["sequence"] and sum(
        row["sequence"] == sealed["sequence"] for row in histories) == 1 else None
    if not check_names:
        return {"status": "PENDING", "reason": "No attributable check and case mapping."}, historical

    candidates, observations = [], []
    for report in runs:
        selected = report["selected_checks"]
        if selected is not None and not check_names.intersection(selected):
            continue
        entry = {"run_id": report["run_id"], "report": report["result"], "phase": report["phase"]}
        if report.get("change"):
            entry["change"] = report["change"]
        first, last = report["interval"]
        if not report["bound"]:
            entry.update(status="PENDING", input_binding="UNVERIFIED",
                         reason="This execution attempt lacks a verified input binding. Restore the evidence or rerun.")
            if selected is None:
                entry["scope"] = "UNKNOWN"
            candidates.append((first, last, entry))
            continue

        skipped = {check.get("name") for check in report["checks"]
                   if isinstance(check, dict) and check.get("command_status") == "NOT_RUN"}
        cases = [{"check": check, "id": case,
                  "status": ("NOT_RUN" if check not in selected or check in skipped
                             else report["observed_cases"].get((check, case), "PENDING"))}
                 for check, case in sorted(required)]
        states = {case["status"] for case in cases}
        failed_checks = sorted(report["failed_checks"] & check_names)
        missing = obligation["missing_requirements"] or obligation["checks_without_cases"]
        if "FAIL" in states or failed_checks:
            state = "FAIL"
        elif states == {"PASS"} and not missing and not report.get("delivery_status"):
            state = "PASS"
        elif states == {"NOT_RUN"} and not missing:
            state = "NOT_RUN"
        else:
            state = "PENDING"
        entry.update(status=state, source_ref=report.get("source_ref"), fingerprint=report["fingerprint"],
                     cases=cases, failed_checks=failed_checks)
        if states & {"PASS", "FAIL"} or failed_checks:
            observations.append((first, last, entry.copy()))
        changed, unresolved = capability_attribution(report, obligation, inputs)
        current = report["same_protocol"] and not changed
        gaps = [f"{case['check']}/{case['id']} was not executed." if case["status"] == "NOT_RUN"
                else f"Verify {case['check']}/{case['id']}." for case in cases if case["status"] in {"NOT_RUN", "PENDING"}]
        if unresolved:
            probe = report.get("uses_counterexamples") or obligation["probe_required"]
            rerun = "ark baseline verify" + (" --counterexamples" if probe else "")
            rerun += "".join(f" --check {name}" for name in sorted(check_names))
            gaps.extend(f"Run {entry['run_id']}: unresolved input {path}. Reverify with `{rerun}`."
                        for path in sorted(unresolved))
        status = "STALE" if not current else "PENDING" if state == "PASS" and unresolved else state
        candidates.append((first, last, {**entry, "status": status, "gaps": gaps,
                                        "full_inputs_current": report["full_inputs_current"], "changed_inputs": sorted(changed)}))
    if not candidates:
        state = "PENDING" if obligation["missing_requirements"] or not required else "STALE" if historical else "NOT_RUN"
        return {"status": state, "reason": "Run the mapped checks for the current candidate."}, historical
    observations.sort(key=lambda item: item[0])
    if observations and all(item[1] < observations[-1][0] for item in observations[:-1]):
        historical = observations[-1][2]
    candidates.sort(key=lambda item: item[0])
    latest = candidates[-1]
    overlapping = [item[2]["run_id"] for item in candidates[:-1] if item[1] >= latest[0]]
    if overlapping:
        return {"status": "PENDING", "reason": "The latest execution attempts do not have a verified ordering.",
                "attempts": sorted([latest[2]["run_id"], *overlapping])}, historical
    return latest[2], historical


def capability_index_link(label, path, host, line=None):
    escaped = capability_index_text(label)
    relative = posixpath.relpath(path, posixpath.dirname(host) or ".")
    url = quote(relative, safe="/-._~")
    fragment = "#L" + str(line) if line else ""
    return f"[{escaped}]({url}{fragment})"


def capability_index_text(value):
    text = html.escape(" ".join(str(value).split()), quote=False)
    return re.sub(r"([\\\x60*_[\]|~])", r"\\\1", text)


def capability_index_open_questions(root, p, capabilities, map_current):
    """Read the original ledger and attribute complete file scopes for display."""
    rows = {cap["id"]: [] for cap in capabilities}
    try:
        listing = decision_listing(root, p)
    except (KitError, OSError):
        listing = {"path": decision_paths(p)["source"], "provider": "unavailable"}
    path = listing["path"]
    if "provider" in listing:
        return rows, {"path": path, "provider": listing["provider"], "status": "unknown",
                      "open_count": None, "unattributed": []}

    owners = {}
    if map_current:
        for cap in capabilities:
            for source in cap["sources"]:
                owners.setdefault(repository_path(source).as_posix(), set()).add(cap["id"])
    unattributed, count = [], 0
    for index, item in sorted(enumerate(listing["questions"]), key=lambda entry: entry[1]["id"]):
        if item["status"] != "open":
            continue
        count += 1
        question = {"id": item["id"], "status": item["status"], "path": path, "pointer": f"/questions/{index}",
                    "scope": item["scope"]}
        try:
            scope = {repository_path(name).as_posix() for name in item["scope"]}
            complete = all(name in owners and safe(root, name).is_file() for name in scope)
        except (KitError, OSError, ValueError):
            complete = False
        if not complete:
            unattributed.append({**question, "attribution": "pending"})
            continue
        for identity in set().union(*(owners[name] for name in scope)):
            rows[identity].append({**question, "matched_scope": sorted(name for name in scope if identity in owners[name])})
    return rows, {"path": path, "provider": "kit-v1", "status": "known", "open_count": count,
                  "unattributed": unattributed}


def capability_index_markdown(host, rows, questions):
    out = ["## Capability index", "",
           "| Capability | Current Spec | Downstream | Evidence and decisions | Sealed execution | Open items |",
           "| --- | --- | --- | --- | --- | --- |"]
    for row in rows:
        link = lambda name, path, line=None: capability_index_link(name, path, host, line)
        spec = ", ".join(link(item["id"], item["path"], item["line"]) for item in row["specs"])
        downstream = ", ".join(link(f"{item['id']} / {item['case']}", item["archives"][-1]) for item in row["consumers"])
        facts = ", ".join(link(path, path) for path in row["evidence"])
        history = ", ".join(link(f"{item['status']} {item['run_id']} at {item['source_ref'][:12]}", item["report"])
                            + " (" + ", ".join(capability_index_text(f"{check}/{case}") for check, case in item["cases"]) + ")"
                            for item in row["history"])
        changes = [f"Review {path}" for path in row["freshness"]["changed"]]
        questions_for_row = [link(f"{item['id']} ({item['status']})", item["path"]) for item in row["open_questions"]]
        gaps = "; ".join([*map(capability_index_text, changes + row["gaps"]), *questions_for_row])
        capability = capability_index_text(f"{row['id']} — {row['purpose']} ({row['disposition']})")
        out.append("| " + " | ".join(cell or "—" for cell in (capability, spec, downstream, facts, history, gaps)) + " |")
    source = capability_index_link(questions["path"], questions["path"], host)
    if questions["status"] == "unknown":
        out.extend(["", f"Decision question mapping is unknown. Source: {source}."])
    elif questions["unattributed"]:
        pending = ", ".join(capability_index_link(f"{item['id']} ({item['status']})", item["path"], host)
                            for item in questions["unattributed"])
        out.extend(["", f"Open questions awaiting capability attribution: {pending}."])
    elif questions["open_count"] == 0:
        out.extend(["", f"No registered open questions in {source}."])
    return ("\n".join(out) + "\n").encode()


def capability_index_require_document_host(host, bound_checks):
    if bound_checks:
        raise KitError(f"Capability-index host {host} is a registered document input for {', '.join(bound_checks)}. "
                       "Choose an independent existing Markdown entrance with paths.capability_index.")


def capability_index_merge_base(root, ref, head):
    if not ref or not head:
        return None
    target = git(root, "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}", optional=True)
    if not target:
        return None
    bases = git(root, "merge-base", "--all", target.decode().strip(), head, optional=True)
    revisions = bases.decode().splitlines() if bases else []
    return revisions[0] if len(revisions) == 1 else None


def capability_index_recorded_base(root, directory, change, head):
    report = current_verification_comparison(root, directory, change, head)
    base = report.get("base")
    if not isinstance(base, str) or not base:
        return None
    comparison = capability_index_merge_base(root, base, head)
    if "comparison_ref" in report:
        return comparison if report["comparison_ref"] == comparison else None
    # Legacy receipts can prove an immutable commit, but did not pin moving refs.
    return comparison if valid_capability_revision(base) else None


def capability_index_comparison(root, p, head, base):
    hint = "Supply the intended comparison with ark baseline capability-index --base REV."
    explicit = capability_index_merge_base(root, base, head)
    if base is not None and explicit is None:
        raise KitError(f"Cannot resolve a unique Git merge base for {base!r}. {hint}")
    if not head:
        return explicit
    try:
        change = active(root, require_identity=True)
        if change is None:
            return explicit
        if not isinstance(change, str):
            raise KitError("The active Change ID is invalid")
        directory, _ = change_at(root, p, change)
    except (OSError, ValueError, AttributeError, KitError) as exc:
        raise KitError(f"Cannot identify the active Change comparison. {hint} {exc}") from exc
    if change_is_archived(root, p, directory):
        return explicit
    recorded = capability_index_recorded_base(root, directory, change, head)
    if explicit and recorded and explicit != recorded:
        raise KitError(f"The supplied comparison disagrees with the current verification receipt for {change}. "
                       "Verify the Change with the intended --base before refreshing.")
    if not (explicit or recorded):
        raise KitError(f"Missing or stale comparison evidence for active Change {change}. {hint}")
    return explicit or recorded


def capability_index_document_checks(root, p, host, base):
    return document_checks_bound_to_path(
        root, p, host, comparison_for_head=lambda head: capability_index_comparison(root, p, head, base))


def capability_index_destination(root, p, host, registered):
    path = safe(root, host)
    paths = p["paths"]
    if (path.relative_to(root).as_posix() != host or PurePosixPath(host).suffix.lower() != ".md" or not path.is_file()
            or any(under(host, prefix) for prefix in [".git", ".ai", "hack/ai", paths["specs"], paths["changes"],
                                                      paths["adr"], paths["baseline"], paths["templates"], evidence_root(p)])
            or host in registered or host in {paths.get(key) for key in ("questions", "decision_view", "decision_details", "standard")}
            or is_behavior(host, p) or any(under(host, prefix) for prefix in p["test_paths"])):
        raise KitError(f"Capability-index host must be an existing Markdown entrance outside registered evidence and runtime inputs: {host}")
    if git(root, "--literal-pathspecs", "check-ignore", "-q", "--", host, optional=True) is not None:
        raise KitError(f"Capability-index host is ignored by Git: {host}")
    return path


def capability_index_committed_host(root, host):
    top = document_worktree_top(root)
    return git_file(top, "HEAD", (root.relative_to(top) / repository_path(host)).as_posix()) if top else None


def capability_index_has_marker(raw):
    return raw is not None and (CAPABILITY_INDEX_START in raw or CAPABILITY_INDEX_END in raw)


def capability_index_existing_block(raw, committed):
    raw.decode("utf-8")
    block = capability_index_block(raw)
    if not block and committed and capability_index_block(committed):
        raise KitError("The committed capability-index block was removed; restore it before refreshing")
    return block


def capability_index_can_adopt(root, p, host, raw):
    if "capability_index" in p["paths"]:
        return True
    install = read_json(safe(root, MANIFEST), {}).get("context_scaffold")
    profile = read_json(safe(root, ".ai/project.json"), {})
    if not install and profile:
        install = {"path": host, "sha256": digest(project_context(profile).encode())}
    return install == {"path": host, "sha256": digest(raw.replace(b"\r\n", b"\n"))}


def capability_index_other_hosts(root, host, *, names=None):
    if names is None:
        listed = git(root, "ls-files", "-co", "--exclude-standard", "-z", optional=True)
        names = listed.decode().split("\0") if listed is not None else inventory_files(root, {"paths": {}, "exclude": []})
    for name in sorted(set(names)):
        if name == host or PurePosixPath(name).suffix.lower() != ".md":
            continue
        try:
            candidate = safe(root, name)
        except KitError:
            continue
        if not candidate.is_file():
            continue
        prior = candidate.read_bytes()
        if CAPABILITY_INDEX_START in prior or CAPABILITY_INDEX_END in prior:
            # The kit's own instructions and tests may quote markers inline.
            if re.search(rb"(?m)^<!-- ark:capability-index:(?:start|end)\b", prior):
                yield name


def capability_index_replacement(host, rows, questions, raw, block):
    if block:
        begin, end, gap, newline = block
    else:
        newline = b"\r\n" if b"\r\n" in raw else b"\n"
        gap = 0 if not raw else 1 if raw.endswith(newline) else 2
        begin = end = len(raw)
    body = capability_index_markdown(host, rows, questions)
    marker = CAPABILITY_INDEX_START + f" sha256={digest(body)} gap={gap} -->".encode()
    return raw[:begin] + newline * gap + newline.join((marker, body.replace(b"\n", newline) + CAPABILITY_INDEX_END, b"")) + raw[end:]


def capability_index_write(root, p, host, rows, registered, questions, *, bound_checks, base=None, evidence_missing=False):
    capability_index_require_document_host(host, bound_checks)
    path = capability_index_destination(root, p, host, registered)
    raw = path.read_bytes()
    block = capability_index_existing_block(raw, capability_index_committed_host(root, host))
    if not block and not capability_index_can_adopt(root, p, host, raw):
        return False, "Select this human-maintained host explicitly with paths.capability_index."
    if other := next(capability_index_other_hosts(root, host), None):
        raise KitError(f"Capability index already belongs to {other}; resolve the existing block before changing host")
    if evidence_missing:
        return False, "Restore the accepted consumer evidence before refreshing the index."
    if not rows:
        return False, "Register a reviewed capability map before writing the index."
    replacement = capability_index_replacement(host, rows, questions, raw, block)
    if replacement == raw:
        return False, None
    with lock(root, "verification"), lock(root):
        if policy_at(root) != p:
            raise KitError("Policy changed while rendering the capability index; rerun the refresh")
        capability_index_require_document_host(host, capability_index_document_checks(root, p, host, base))
        atomic(safe(root, host), replacement, expected=raw)
    return True, None


def capability_index_refresh(root, p, host, rows, registered, questions, *, base, bound_checks, registration_error,
                             evidence_missing):
    command = ["ark", "baseline", "capability-index", "--write"] + (["--base", base] if base is not None else [])
    reply = {"host": host, "adopted": False, "command": None}

    def status(state, reason, refresh_command=None):
        return {**reply, "status": state, "reason": reason, "command": refresh_command}

    try:
        committed = capability_index_committed_host(root, host)
        reply["adopted"] = capability_index_has_marker(committed)
        path = safe(root, host)
        raw = path.read_bytes() if path.is_file() else None
        reply["adopted"] |= capability_index_has_marker(raw)
        if other := next(capability_index_other_hosts(root, host), None):
            if not reply["adopted"]:
                reply.update(host=other, adopted=True, configured_host=host)
            return status("conflict", f"An existing capability-index block belongs to {other}; resolve the host before refreshing.")
        block = capability_index_existing_block(raw or b"", committed)
    except (KitError, OSError, UnicodeError) as exc:
        return status("conflict", str(exc))
    if registration_error:
        return status("comparison_unavailable", registration_error)
    try:
        capability_index_require_document_host(host, bound_checks)
        capability_index_destination(root, p, host, registered)
    except (KitError, OSError) as exc:
        return status("protected", str(exc))
    if not block:
        try:
            can_adopt = capability_index_can_adopt(root, p, host, raw)
        except (KitError, OSError, AttributeError, TypeError) as exc:
            return status("comparison_unavailable", f"Cannot verify the proposed index entrance: {exc}")
        if not can_adopt:
            return status("not_adopted", "Select this human-maintained host explicitly with paths.capability_index.")
        if not rows or evidence_missing:
            return status("not_adopted", "Register a reviewed capability map and restore any missing accepted evidence before adopting.")
        return status("not_adopted", "Use an explicit refresh to adopt the managed block.", command)
    if evidence_missing or not rows:
        return status("comparison_unavailable", "Restore the reviewed capability map and accepted evidence before refreshing the index.")
    if capability_index_replacement(host, rows, questions, raw, block) == raw:
        return status("current", "The adopted block matches the current persistent index rendering.", command)
    return status("refresh_needed", "The adopted block differs from the current persistent index rendering.", command)


def capability_index_registered(root, p, host, map_record, behavior_record, capabilities, knowledge, accepted, check_inputs,
                                *, bound_checks):
    registered = {map_record.get("document"), *map_record.get("sources", {}), behavior_record.get("document"),
                  *behavior_record.get("inputs", {}), *(name for cap in capabilities for name in cap["sources"]),
                  *(doc["document"] for doc in knowledge), *(doc.get("decision") for doc in knowledge),
                  *(source for doc in knowledge for source in doc["sources"]),
                  *(rule["source"] for rule in p.get("artifact_rules", {}).values())}
    if bound_checks:
        registered.add(host)
    for record, _, _ in accepted.values():
        if registered_consumer_paths([host], accepted_consumer_paths(record)):
            registered.add(host)
    registered.update(set().union(*check_inputs.values()))
    registered.update(performance_binding_files(root, p, None, None, None))
    for directory in change_directories(root, p):
        plan = behavior_plan(root, p, directory.name, directory=directory)
        registered.update(performance_binding_files(root, p, directory.name, directory, plan))
        if registered_consumer_paths([host], continuity_paths(root, plan)) or any(
                host in consumer_declared_inputs(case) for case in plan["cases"]):
            registered.add(host)
    for record_path in (".ai/project-entry.json", ".ai/openspec-review.json", ".ai/rule-review.json"):
        record = read_json(safe(root, record_path), {})
        for key in ("source_evidence", "source_inputs", "files"):
            registered.update(record.get(key, {}))
    return registered


def capability_index_adoption_present(root, host):
    try:
        path = safe(root, host)
        if path.is_file() and capability_index_has_marker(path.read_bytes()):
            return True
    except (KitError, OSError):
        pass
    return capability_index_has_marker(capability_index_committed_host(root, host))


def capability_index_changed_archive(root, p, changed, top):
    archive = PurePosixPath(p["paths"]["changes"]) / "archive"
    members = {PurePosixPath(name).relative_to(archive) for name in changed if under(name, archive.as_posix())}
    directories = {archive / item.parts[0] for item in members if len(item.parts) > 1}
    if not directories:
        return False
    if any(not path.is_symlink() and PurePosixPath(path.relative_to(root)) in directories
           for path in change_directories(root, p, archived=True)):
        return True
    # A deleted archive can still have an identified, recorded proposal or Kit Change.
    prefix = root.relative_to(top)
    recorded_dirs = {prefix / directory for directory in directories}
    return any(PurePosixPath(name).parent in recorded_dirs for marker in ("proposal.md", "ark.json")
               for name in recorded_paths(top, (prefix / archive / "*" / marker).as_posix()))


def capability_index_relevant_paths(root, p, host, changed, top):
    """Select durable index inputs without reconstructing local runs or archives."""
    paths = p["paths"]
    map_path, behavior_path = ".ai/capability-coverage-review.json", ".ai/behavior-review.json"
    knowledge_path = paths["baseline"] + "/knowledge.json"
    direct = {host, POLICY, MANIFEST, map_path, behavior_path, knowledge_path, decision_paths(p)["source"],
              ".ai/project-entry.json", ".ai/openspec-review.json", ".ai/rule-review.json"}
    prefixes = (CONSUMER_RECEIPTS, evidence_root(p) + "/capabilities")
    if direct.intersection(changed) or any(under(name, prefix) for name in changed for prefix in prefixes):
        return True
    if (next(capability_index_other_hosts(root, host, names=changed), None)
            or capability_index_changed_archive(root, p, changed, top)):
        return True
    if any(under(name, paths["specs"]) and name.endswith(".md") for name in changed):
        return True
    review = read_json(safe(root, map_path), {})
    data = read_json(safe(root, behavior_path), {})
    reviewed_sources = review.get("declared_sources", review.get("sources", ()))
    inputs = {review.get("document"), data.get("document"), *reviewed_sources,
              *(name for unit in data.get("unit_inputs", {}).values() for name in unit)}
    if changed.intersection(PurePosixPath(name).as_posix() for name in inputs if isinstance(name, str)):
        return True
    knowledge = read_json(safe(root, knowledge_path), {}).get("documents", {})
    inputs = {name for key, item in knowledge.items() for name in (key, item.get("decision"), *item.get("sources", ()))}
    if changed.intersection(PurePosixPath(name).as_posix() for name in inputs if isinstance(name, str)):
        return True
    for path in safe(root, CONSUMER_RECEIPTS).glob("*.json"):
        record = read_json(safe(root, path.relative_to(root).as_posix()), {}).get("record")
        if record and registered_consumer_paths(changed, accepted_consumer_paths(record)):
            return True
    return False


def capability_index_check_refresh(root, p, base, changed):
    """Read the adopted view only when the final local diff intersects its inputs."""
    if changed == []:
        return None
    host = capability_index_host(p)
    adopted, relevant = False, False
    try:
        top = document_worktree_top(root) or root
        if top != root:
            # Git diff names and untracked names agree when collected from the worktree root.
            prefix = root.relative_to(top).as_posix() + "/"
            changed = {name.removeprefix(prefix) for name in changed_diff(top, base, required=True)[0]
                       if name.startswith(prefix)}
        elif changed is None:
            changed = changed_diff(root, base, required=True)[0]
        changed = set(changed)
        if POLICY in changed:
            p = policy_at(root)
            host = capability_index_host(p)
        adopted = capability_index_adoption_present(root, host) or (
            POLICY in changed and next(capability_index_other_hosts(root, host), None) is not None)
        relevant = adopted and capability_index_relevant_paths(root, p, host, changed, top)
        if relevant:
            return capability_index(root, p, base=base, refresh_only=True)
    except (KitError, OSError, TypeError, ValueError, KeyError, AttributeError) as exc:
        if relevant:
            return {"host": host, "adopted": True, "status": "comparison_unavailable", "command": None,
                    "reason": f"Cannot compare the adopted capability index: {exc}"}
    return None


def capability_index(root, p, write=False, base=None, *, refresh_only=False):
    root = root.resolve()
    host = capability_index_host(p)
    specs = capability_index_requirements(root, p)
    map_record = read_json(safe(root, ".ai/capability-coverage-review.json"), {})
    data = capability_index_reviewed_map(root, p, map_record)
    map_current = bool(map_record and file_identity(root, map_record["document"]) == map_record["sha256"])
    coverage = coverage_status(root, p, reviewed=data, current={key for key, refs in specs.items() if len(refs) == 1})
    capabilities = sorted(data.get("capabilities", []), key=lambda item: item["id"])
    behavior_record, inventory = behavior_data(root, p)
    units, linked = capability_index_units(behavior_record, inventory, capabilities, specs)
    probes = counterexample_plan_for_units(root, p, behavior_record.get("document"), list(units.values()))["rows"]
    obligations = capability_index_obligations(p, capabilities, specs, units, linked, probes)
    consumers, histories, findings, accepted = capability_index_archives(root, p, obligations)
    archive_incomplete = bool(findings)
    unverified_obligations = {identity for finding in findings for identity in finding["capabilities"]}
    if map_record and not capabilities:
        findings.append({"code": "capability-map-unreadable", "message": "Restore the registered map or its reviewed snapshot."})
    knowledge = knowledge_status(root, p)["documents"]
    check_inputs = capability_index_check_inputs(root, p)
    bound_checks, registration_error = (), None
    try:
        bound_checks = capability_index_document_checks(root, p, host, base)
        registered = capability_index_registered(root, p, host, map_record, behavior_record,
                                                 capabilities, knowledge, accepted, check_inputs, bound_checks=bound_checks)
    except KitError as exc:
        if write:
            raise
        registered = {host}
        registration_error = str(exc)
        findings.append({"code": "capability-input-registration", "message": str(exc)})
    host_input = capability_index_host_input(root, p) if host not in registered and not is_behavior(host, p) else None
    runs = capability_index_local_runs(root, p, host_input, accepted) if capabilities and not refresh_only else []
    scoped_inputs = {}
    declared_sources = {**map_record.get("sources", {}), **map_record.get("declared_sources", {})}
    rows = []
    for cap in capabilities:
        direct, dependencies = linked[cap["id"]]
        refs = [specs[key][0] for key in cap.get("requirements", []) if len(specs.get(key, [])) == 1]
        requirement_ids = set(cap.get("requirements", [])) | {ref["id"] for ref in refs}
        anchors = {entry["path"] for name in direct for entry in units[name].get("evidence", [])}
        evidence = set(cap["sources"]) | anchors
        checked = {name: {declared_sources[name]} for name in cap["sources"] if name in declared_sources}
        for name in dependencies:
            for path, expected in behavior_record.get("unit_inputs", {}).get(name, {}).items():
                if path != POLICY:
                    checked.setdefault(path, set()).add(expected)
        for doc in knowledge:
            if requirement_ids.intersection(doc.get("promoted_to", [])) or doc["document"] in anchors:
                evidence.update([doc["document"], *([doc["decision"]] if doc.get("decision") else [])])
                if doc["freshness"] != "historical":
                    witnesses = {doc["document"]: doc["document_sha256"], **doc["sources"]}
                    if doc.get("decision"):
                        witnesses[doc["decision"]] = doc["decision_sha256"]
                    for path, expected in witnesses.items():
                        checked.setdefault(path, set()).add(expected)
        for consumer in consumers[cap["id"]]:
            evidence.update(consumer["decisions"])
            for path, expected in consumer["inputs"].items():
                checked.setdefault(path, set()).add(expected)
        changed = sorted(path for path, witnesses in checked.items() if witnesses != {file_identity(root, path)})
        unmapped_sources = set(cap["sources"]) - checked.keys()
        gaps = ([f"{key} needs a unique current Spec." for key in cap.get("requirements", []) if len(specs.get(key, [])) != 1]
                + (["No current Spec is linked."] if not cap.get("requirements") and cap["status"] != "excluded" else [])
                + (["No downstream assertion is linked."] if not consumers[cap["id"]] else [])
                + [f"No reviewed identity for {path}." for path in sorted(unmapped_sources)])
        if cap.get("reason"):
            gaps.append(cap["reason"])
        if cap["id"] in unverified_obligations:
            gaps.append("Restore the accepted consumer evidence for this capability.")
        obligation = obligations[cap["id"]]
        required = obligation["cases"] | {tuple(pair) for consumer in consumers[cap["id"]] for pair in consumer["checks"]}
        obligation["cases"] = required
        unmapped = obligation["checks_without_cases"]
        missing_requirements = sorted(obligation["missing_requirements"])
        gaps.extend(f"{requirement} needs an attributable case mapping." for requirement in missing_requirements)
        if not required:
            gaps.append("Map exact native case identities to the capability's configured checks.")
        gaps.extend(f"{name} needs an attributable case mapping." for name in sorted(unmapped))
        if evidence == set(cap["sources"]):
            gaps.append("No reviewed fact or decision is linked.")
        if not histories[cap["id"]]:
            gaps.append("No sealed execution is linked.")
        elif required and not required <= {tuple(pair) for pair in histories[cap["id"]][-1]["cases"]}:
            gaps.append("The latest sealed run covers only part of the required cases.")
        scoped_inputs[cap["id"]] = {key for path in checked if (key := capability_input_key(path))}
        rows.append({"id": cap["id"], "kind": cap["kind"], "purpose": cap["purpose"], "disposition": cap["status"],
                     "specs": refs, "evidence": sorted(evidence), "consumers": consumers[cap["id"]],
                     "missing_specs": sorted(key for key in cap.get("requirements", []) if len(specs.get(key, [])) != 1),
                     "missing_requirement_mappings": missing_requirements,
                     "freshness": {"status": "stale" if changed else "pending" if unmapped_sources else "current",
                                   "changed": changed}, "history": histories[cap["id"]], "gaps": gaps})
    projected, questions = capability_index_open_questions(root, p, capabilities, map_current)
    for row in rows:
        row["open_questions"] = projected[row["id"]]
    refresh = (capability_index_refresh(root, p, host, rows, registered, questions, base=base, bound_checks=bound_checks,
                                        registration_error=registration_error, evidence_missing=archive_incomplete)
               if not write else None)
    if refresh_only:
        return refresh
    for row in rows:
        identity = row["id"]
        obligation = obligations[identity]
        candidate, latest = capability_index_execution(obligation, row["history"], runs, scoped_inputs[identity])
        if candidate["status"] == "PASS":
            if row["freshness"]["status"] == "stale":
                candidate["status"] = "STALE"
            elif (row["freshness"]["status"] != "current" or row["disposition"] != "specified"
                  or row["missing_specs"] or not row["specs"] or not map_current):
                candidate["status"] = "PENDING"
        if identity in unverified_obligations and candidate["status"] != "FAIL":
            candidate["status"] = "PENDING"
            candidate.setdefault("gaps", []).append("Restore the accepted consumer evidence for this capability.")
        row.update(candidate=candidate, latest_execution=latest)
    work = work_selection(root, p)
    work = {"ambiguous": work["ambiguous"], "overlaps": work["overlaps"],
            "candidates": [{"id": item["id"], "path": item["path"], "files": item["files"],
                            "next": f"{item['path']}/tasks.md"}
                           for item in work["candidates"] if not change_is_archived(root, p, root / item["path"])]}
    changed, message = False, None
    if write:
        changed, message = capability_index_write(root, p, host, rows, registered, questions, bound_checks=bound_checks,
                                                   base=base, evidence_missing=archive_incomplete)
    return {"status": "PASS" if rows and not findings and not message else "PENDING", "host": host, "changed": changed,
            "work": work, **({"refresh": refresh} if refresh is not None else {}),
            "message": message, "map": {"path": map_record.get("document"), "sha256": map_record.get("sha256"),
                                       "status": coverage["status"], "reviewed_bytes_current": map_current,
                                       "findings": coverage["findings"]},
            "findings": findings, "rows": rows, "decision_questions": questions,
            "meaning": "Recorded capability navigation with separate source freshness and scoped execution. Candidate delivery uses the existing full verification rules."}
