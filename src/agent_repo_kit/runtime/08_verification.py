def apply_format_exceptions(root, p, findings):
    """Only explicit, content-bound, expiring format debt can become WARN."""
    allowed = {"requirement-wording", "scenario-conditions", "verification-type"}
    rules = p.get("format_exceptions", [])
    if not isinstance(rules, list):
        raise KitError("policy.format_exceptions must be an array")
    result = []
    for finding in findings:
        entry = dict(finding)
        for rule in rules:
            if not isinstance(rule, dict):
                raise KitError("Format exceptions must be objects")
            if rule.get("code") != entry.get("code") or rule.get("path") != entry.get("path"):
                continue
            valid = rule.get("code") in allowed and all(isinstance(rule.get(key), str) and rule[key].strip() for key in ("owner", "reason", "expires", "decision", "sha256", "decision_sha256"))
            try:
                valid = valid and date.fromisoformat(rule["expires"]) >= datetime.now(timezone.utc).date()
                source, decision = safe(root, rule["path"]), safe(root, rule["decision"])
                valid = valid and source.is_file() and decision.is_file() and digest(source.read_bytes()) == rule["sha256"] and digest(decision.read_bytes()) == rule["decision_sha256"]
            except (KitError, ValueError, KeyError):
                valid = False
            if valid:
                entry.update(status="WARN", exception={key: rule[key] for key in ("owner", "reason", "expires", "decision")})
            else:
                entry["exception_rejected"] = "Expired, unsafe, unsupported, incomplete or changed content/decision."
        result.append(entry)
    return result


def structure_findings(root, p):
    findings = []
    manifest = read_json(safe(root, MANIFEST))
    if manifest.get("kit_version") != VERSION or p.get("kit_version") != VERSION:
        findings.append({"status": "FAIL", "code": "version", "message": "Installed runtime, manifest and policy differ; explicitly migrate."})
    for relative, expected in manifest.get("files", {}).items():
        path = safe(root, relative)
        if not path.is_file() or digest(path.read_bytes()) != expected:
            findings.append({"status": "FAIL", "code": "managed-drift", "message": f"Managed file missing or changed: {relative}"})
    agents = safe(root, "AGENTS.md").read_text(encoding="utf-8")
    if agents.count(START) != 1 or agents.count(END) != 1:
        findings.append({"status": "FAIL", "code": "agents", "message": "Managed routing block is missing or malformed."})
    elif digest(agents[agents.index(START):agents.index(END) + len(END)].encode()) != manifest.get("agents_block"):
        findings.append({"status": "FAIL", "code": "agents-drift", "message": "Managed routing block differs from the installed version."})
    if "claude" in p.get("agents", []):
        claude = safe(root, "CLAUDE.md")
        if not claude.is_file() or "@AGENTS.md" not in claude.read_text(encoding="utf-8").splitlines():
            findings.append({"status": "FAIL", "code": "claude-entry", "message": "CLAUDE.md compatibility import is missing."})
    adr_paths = {}
    for path in sorted(safe(root, p["paths"]["adr"]).glob("[0-9]*.md")):
        relative = path.relative_to(root).as_posix()
        text = safe(root, relative).read_text(encoding="utf-8")
        missing_headings = [heading for heading in ("## Context", "## Decision", "## Alternatives", "## Consequences")
                            if heading not in text]
        if missing_headings:
            adr_paths[len(findings)] = relative
            guidance = ("For an editable draft, complete these sections through the project's ADR review. "
                        "For an Accepted ADR, preserve the original and ask the project ADR owner to review the format conflict.")
            message = f"ADR missing required sections: {relative}. Missing headings: {', '.join(missing_headings)}. {guidance}"
            findings.append({"status": "FAIL", "code": "adr-structure", "missing_headings": missing_headings, "message": message})
    findings = apply_format_exceptions(root, p, findings + specification_findings(root, p) + engineering_relations(root, p))
    # ADR paths are reporting data. Keep the original input to format-exception matching.
    for index, relative in adr_paths.items():
        findings[index]["path"] = relative
    return findings + current_test_findings(root, p) + knowledge_link_findings(root, p)


def scoped_behavior_input(path, p, scope, scope_exclusions=()):
    return (is_behavior(path, p) and in_scope(path, scope, scope_exclusions)
            and not any(under(path, prefix) for prefix in p["test_paths"]))


def initializer_only_input(path, sha):
    # Kit-only ignore rules do not establish behavior in a freshly initialized repository.
    return path == ".gitignore" and sha in {
        digest(LOCAL_IGNORE.encode()), digest(LOCAL_IGNORE.replace("\n", "\r\n").encode())
    }


def scoped_sources(root, p, scope, scope_exclusions=()):
    return {path: item["sha256"] for path, item in inventory_files(root, p).items()
            if scoped_behavior_input(path, p, scope, scope_exclusions) and not initializer_only_input(path, item["sha256"])}


def scoped_ledger_entries(p, scope, records, scope_exclusions=()):
    return {path: item for path, item in records.items() if not excluded(path, p)
            and scoped_behavior_input(path, p, scope, scope_exclusions) and not initializer_only_input(path, item.get("sha256"))}


def ledger_before_change(item, change):
    return item.get("previous") if item.get("change") == change else item


def established_ledger_sources(p, scope, change, records, scope_exclusions=()):
    originals = ((path, ledger_before_change(item, change))
                 for path, item in scoped_ledger_entries(p, scope, records, scope_exclusions).items())
    return {path: item["sha256"] for path, item in originals if item and item.get("sha256")}


def accepted_ledger_sources(p, metadata, records):
    """Keep explicit absences as accepted state; setup alone records no delivery."""
    originals = ((path, ledger_before_change(item, metadata["id"]))
                 for path, item in scoped_ledger_entries(p, metadata["scope"], records, metadata.get("scope_exclusions", ())).items())
    return {path: item["sha256"] for path, item in originals if item and item.get("change") and "sha256" in item}


def established_behavior(root, p, metadata, change, original_ref=None, anchored_sources=None):
    """Use a resolved Git original in preference to the last observed delivery or setup."""
    scope = metadata["scope"]
    scope_exclusions = metadata.get("scope_exclusions", ())
    records = read_json(safe(root, ".ai/established.json"), {"files": {}})["files"] if original_ref is None else {}
    result = established_ledger_sources(p, scope, change, records, scope_exclusions)
    ref = original_ref or "HEAD"
    listed = git(root, "ls-tree", "-r", "--name-only", "-z", ref, optional=original_ref is None)
    for raw in (listed or b"").split(b"\0"):
        path = raw.decode("utf-8")
        if not path or excluded(path, p) or not scoped_behavior_input(path, p, scope, scope_exclusions):
            continue
        if path in records:
            continue
        revision_path = ref + ":" + path
        stored = git(root, "show", revision_path, optional=True)
        if stored is None:
            continue
        original = digest(stored)
        if initializer_only_input(path, original):
            continue
        observed = (anchored_sources or {}).get(path)
        if observed is None:
            current = safe(root, path)
            observed = digest(current.read_bytes()) if current.is_file() else None
        if observed and observed != original:
            # Only Git's actual original can establish alternate checkout bytes.
            checkout = git(root, "cat-file", "--filters", revision_path, optional=True)
            if checkout is not None and observed == digest(checkout):
                original = observed
        result[path] = original
    return result


def first_recorded_ref(root, *paths):
    added = git(root, "log", "--first-parent", "--diff-filter=A", "--format=%H",
                "HEAD", "--", *paths, optional=True)
    return added.decode().splitlines()[-1] if added else None


def change_history_ref(root, p, directory, change):
    """Find the boundary before a Change first entered the branch history."""
    active = p["paths"]["changes"] + "/" + change + "/proposal.md"
    current = (directory / "proposal.md").relative_to(root).as_posix()
    first = first_recorded_ref(root, *sorted({active, current}))
    if not first:
        return None
    parent = git(root, "rev-parse", "--verify", first + "^", optional=True)
    return parent.decode().strip() if parent else first


def committed_source_ledger(root, ref):
    data = git(root, "show", f"{ref}:.ai/established.json", optional=True)
    try:
        records = json.loads(data).get("files", {}) if data else {}
    except (ValueError, AttributeError):
        return {}
    return records if isinstance(records, dict) else {}


def committed_accepted_sources(root, p, metadata, ref):
    records = committed_source_ledger(root, ref)
    accepted = accepted_ledger_sources(p, metadata, records)
    # Old ledger entries name the current Change but kept only the previous hash.
    # Recover the last independently attributed delivery from committed records.
    change = metadata["id"]
    unresolved = {path for path, item in scoped_ledger_entries(p, metadata["scope"], records, metadata.get("scope_exclusions", ())).items()
                  if path not in accepted and item.get("change") == change}
    if unresolved:
        history = git(root, "log", "--first-parent", "--format=%H", ref, "--", ".ai/established.json", optional=True)
        for revision in (history or b"").decode().splitlines():
            record = committed_source_ledger(root, revision)
            accepted.update({path: sha for path, sha in accepted_ledger_sources(p, metadata, record).items()
                             if path in unresolved})
            unresolved -= {path for path in unresolved if path in accepted
                           or path in record and record[path].get("change") != change}
            if not unresolved:
                break
    return accepted


def latest_accepted_sources(root, p, metadata):
    committed = committed_accepted_sources(root, p, metadata, "HEAD")
    live = read_json(safe(root, ".ai/established.json"), {"files": {}})["files"]
    return committed | accepted_ledger_sources(p, metadata, live)


def original_conflicts(root, p, metadata, ref, accepted):
    if not accepted:
        return False
    observed = established_behavior(root, p, metadata, metadata["id"], ref, anchored_sources=accepted)
    return any(observed.get(path) != sha for path, sha in accepted.items())


def implicit_original_supported(root, p, metadata, ref, accepted, earlier=None, source_files=None):
    """Compare accepted sources first, then corroborate the rest of the scope from Git."""
    if original_conflicts(root, p, metadata, ref, accepted):
        return False
    if earlier is None:
        if git(root, "rev-parse", "--is-shallow-repository", optional=True) == b"true\n":
            return False
        original = git(root, "rev-list", "--first-parent", "--max-parents=0", ref, optional=True)
        if not original:
            return False
        earlier = original.decode().strip()
    if earlier == ref:
        return True
    change = metadata["id"]
    old = established_behavior(root, p, metadata, change, earlier, anchored_sources=source_files)
    current = established_behavior(root, p, metadata, change, ref, anchored_sources=source_files)
    return all(path in accepted or old.get(path) == current.get(path) for path in old.keys() | current.keys())


def ready_verification_refs(root, p, directory, metadata, comparison, target_origin, latest):
    """A selected revision still needs the same accepted-source check as an inferred one."""
    original = comparison or (target_origin["ref"] if target_origin else None)
    if original:
        # The explicit revision or validated empty-origin receipt supplies Git
        # provenance for the rest of the scope, after the accepted-source check.
        trusted = implicit_original_supported(root, p, metadata, original, latest, earlier=original)
        return comparison, original, trusted

    history = change_history_ref(root, p, directory, metadata["id"])
    head = git(root, "rev-parse", "--verify", "HEAD", optional=True)
    head = head.decode().strip() if head else None
    ref = history or head
    trusted = not ref or implicit_original_supported(root, p, metadata, ref, latest)
    if not trusted and history and head and head != history and latest:
        # A draft can predate the latest accepted delivery. Use HEAD only when
        # its scoped inputs agree with both that delivery and Git.
        if implicit_original_supported(root, p, metadata, head, latest):
            return None, head, True
    return None, history, trusted


def change_verification_refs(root, p, directory, metadata, phase, base, target_origin):
    """Resolve the full candidate diff and the original independently."""
    comparison = git(root, "merge-base", base, "HEAD").decode().strip() if base else None
    if phase not in {"ready", "delivery"}:
        return comparison, None, True
    latest = latest_accepted_sources(root, p, metadata)
    if phase == "ready":
        return ready_verification_refs(root, p, directory, metadata, comparison, target_origin, latest)
    if not comparison and target_origin:
        ref = target_origin["ref"]
        if not original_conflicts(root, p, metadata, ref, latest):
            return ref, ref, True

    ref, conflict = change_baseline_origin(root, p, directory, metadata, comparison, latest)
    if ref:
        return comparison or ref, ref, True
    if comparison:
        return comparison, comparison, not conflict
    history = change_history_ref(root, p, directory, metadata["id"])
    head = git(root, "rev-parse", "--verify", "HEAD", optional=True)
    head = head.decode().strip() if head else None
    ref = history or head
    trusted = not conflict and (not ref or implicit_original_supported(root, p, metadata, ref, latest))
    # HEAD covers the worktree diff for an uncommitted proposal. The ledger
    # supplies the original scope, including accepted inputs outside Git.
    return ref, history, trusted


def behavior_plan(root, p, change, *, directory=None, legacy=False):
    directory = directory or change_at(root, p, change)[0]
    receipt = archived_consumer_receipt(root, directory, change) if not legacy and change_is_archived(root, p, directory) else None
    path = behavior_plan_file(root, p, change, directory) if not receipt else None
    if legacy:
        root.materialize(path)
    plan = receipt["plan"] if receipt else read_json(path, {"cases": []})
    if not isinstance(plan, dict) or not isinstance(plan.get("cases"), list):
        raise KitError("Behavior plan must contain a cases array")
    consumers = plan.get("consumers", {})
    if not isinstance(consumers, dict) or any(
        not name.strip() or not isinstance(ids, list)
        or any(not isinstance(identity, str) or not identity.strip() for identity in ids)
        for name, ids in consumers.items()
    ):
        raise KitError("Behavior plan consumers must map consumer names to lists of behavior case IDs")
    names = {item["name"] for item in p["checks"] if item.get("required", True) and not performance_collector(item)}
    seen = set()
    for case in plan["cases"]:
        if not isinstance(case, dict) or any(not isinstance(case.get(key), str) or not case[key].strip() for key in ("id", "effect", "source", "expected")):
            raise KitError("Every behavior case needs id, effect, source and expected outcome")
        if case["id"] in seen or case["effect"] not in {"preserve", "target"}:
            raise KitError("Behavior case IDs must be unique; effect is preserve or target")
        seen.add(case["id"])
        for key in ("checks", "before_checks"):
            values = case.get(key, [])
            if not isinstance(values, list) or any(name not in names for name in values):
                raise KitError("Behavior cases must reference configured required checks")
        if not case.get("checks"):
            raise KitError("Behavior cases need actual required verification checks")
        observations = case.get("observations", {})
        if (not isinstance(observations, dict) or set(observations) - names
                or any(not isinstance(ids, list) or not ids or any(not isinstance(x, str) or not x for x in ids) for ids in observations.values())):
            raise KitError("Behavior observations map required check names to actual case/assertion identities")
        if case["effect"] == "preserve":
            if not isinstance(case.get("fixtures"), list) or not case["fixtures"]:
                raise KitError("Preserved behavior needs actual fixture/test source paths")
            for relative in case["fixtures"]:
                if not fingerprint_file(root, relative).is_file():
                    raise KitError("Missing preserved behavior fixture: " + relative)
        if case.get("replaces"):
            if not case.get("before_checks") or not case.get("before_expected") or not fingerprint_file(root, case.get("decision")).is_file():
                raise KitError("Intentional replacement needs before checks/outcome and an actual compatibility decision")
    return plan


def behavior_fixtures(root, plan):
    return {relative: digest(safe(root, relative).read_bytes()) for case in plan["cases"] for relative in case.get("fixtures", [])}


def behavior_signature(root, p, change):
    plan = behavior_plan(root, p, change)
    before = {name for case in plan["cases"] for name in (case["checks"] if case["effect"] == "preserve" else case.get("before_checks", []))}
    fixtures = behavior_fixtures(root, plan)
    definitions = [item for item in p["checks"] if item["name"] in before]
    return {"plan": plan, "before_checks": sorted(before), "definitions": definitions, "fixtures": fixtures,
            "sha256": digest(dump({"plan": plan, "definitions": definitions, "fixtures": fixtures}).encode())}


def empty_git_tree(root):
    object_format = git(root, "rev-parse", "--show-object-format", optional=True)
    return hashlib.new(object_format.decode().strip(), b"tree 0\0").hexdigest() if object_format else None


def target_original(root, p, directory, metadata):
    """Reuse the Git boundary observed by a target-only ready run before any scoped code existed."""
    origin = read_json(directory / "verification.json", {}).get("target_origin")
    if not isinstance(origin, dict):
        return None
    ref = origin.get("ref")
    ready_scope = origin.get("scope")
    if (not isinstance(ref, str) or not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", ref)
            or not isinstance(ready_scope, list) or any(not isinstance(path, str) for path in ready_scope)
            or any(not in_scope(path, ready_scope) for path in metadata["scope"])
            or "scope_exclusions" in origin and origin["scope_exclusions"] != metadata.get("scope_exclusions", [])
            or origin.get("signature") != behavior_signature(root, p, metadata["id"])["sha256"]):
        return None
    if ref != empty_git_tree(root) and git(root, "merge-base", "--is-ancestor", ref, "HEAD", optional=True) is None:
        return None
    records = read_json(safe(root, ".ai/established.json"), {"files": {}})["files"]
    if (established_ledger_sources(p, metadata["scope"], metadata["id"], records, metadata.get("scope_exclusions", ()))
            or established_behavior(root, p, metadata, metadata["id"], ref)):
        return None
    return origin


def behavior_findings(root, p, change, phase, original_ref=None, trusted_origin=True, refresh_original=False):
    directory, metadata = change_at(root, p, change)
    if phase not in {"ready", "delivery"}:
        return []
    plan = behavior_plan(root, p, change)
    findings = []
    case_ids = {case["id"] for case in plan["cases"]}
    for name, ids in plan.get("consumers", {}).items():
        missing = sorted(set(ids) - case_ids)
        if not ids or missing:
            details = f"missing behavior cases {missing}" if missing else "no behavior cases mapped"
            findings.append({"status": "PENDING", "code": "consumer-verification",
                             "message": f"Required consumer {name}: {details}. Map the applicable preserve/target cases and verify their checks."})
    if metadata["kind"] == "docs":
        return findings
    anchor, raw, record = read_change_baseline_anchor(root, directory) if phase == "delivery" else ({}, None, {})
    original_files = accepted_anchor_sources(metadata, record)
    prior = established_behavior(root, p, metadata, change, original_ref,
                                 anchored_sources=original_files if isinstance(original_files, dict) else None)
    signature = behavior_signature(root, p, change)
    if original_ref is None and p["mode"] == "existing" and not safe(root, ".ai/established.json").is_file():
        findings.append({"status": "PENDING", "code": "baseline-origin", "message": "The original source ledger is missing. Recover it or provide the original Git revision."})
    if prior and not signature["before_checks"]:
        findings.append({"status": "PENDING", "code": "behavior-plan", "message": "Map retained behavior or deliberate replacements to real pre-change checks and fixture sources before implementation."})
    if phase == "ready":
        previous = read_json(directory / "baseline-anchor.json", {})
        if previous and not refresh_original and previous.get("ready_fingerprint") != fingerprint(root, p, change):
            findings.append({"status": "PENDING", "code": "baseline-anchored", "message": "Original executed evidence is already anchored; preserve it and verify delivery instead of replacing it."})
        if prior and not safe(root, p["paths"]["baseline"] + "/coverage.json").is_file():
            findings.append({"status": "PENDING", "code": "baseline-static", "message": "Inventory and explain affected original behavior before recording characterization."})
        current = scoped_sources(root, p, metadata["scope"], metadata.get("scope_exclusions", ()))
        late = sorted(path for path in prior.keys() | current.keys() if current.get(path) != prior.get(path))
        if late:
            findings.append({"status": "PENDING", "code": "baseline-late", "message": f"Affected original inputs already differ: {late}. Run pre-change characterization on the original version; do not relabel modified code as a baseline."})
        if not trusted_origin:
            findings.append({"status": "PENDING", "code": "baseline-origin", "message": "The original scope cannot be confirmed against accepted sources. Restore the accepted inputs and run ready with --base REV at the confirmed original."})
    elif prior or anchor:
        valid = (trusted_origin and applicable_baseline_anchor(metadata, signature, anchor, raw, record)
                 and original_files and original_files == prior
                 and baseline_anchor_witness(root, metadata, (anchor, raw, record)))
        if not valid:
            findings.append({"status": "PENDING", "code": "baseline-anchor", "message": "Fresh, executed pre-change characterization is missing or its plan/fixtures/checks changed. Preserve the original evidence and re-establish it on original inputs."})
    return findings


def behavior_results(root, p, change, checks, phase, original_transitions=()):
    directory, _ = change_at(root, p, change)
    _, _, original = read_change_baseline_anchor(root, directory)
    before = {item["name"]: item["status"] for item in original.get("checks", [])}
    transition_checks = {row["new_case"]: row["observations"].keys() for row in original_transitions}
    current = {item["name"]: item["status"] for item in checks}
    return [{"id": case["id"], "effect": case["effect"], "source": case["source"], "expected": case["expected"],
             "before": {name: "PASS" if name in transition_checks.get(case["id"], ()) else before.get(name, "NOT_RUN")
                        for name in (case["checks"] if case["effect"] == "preserve" else case.get("before_checks", []))},
             "current": {name: ("NOT_RUN" if phase == "ready" and case["effect"] == "target"
                                else current.get(name, "NOT_RUN")) for name in case["checks"]}}
            for case in behavior_plan(root, p, change)["cases"]]


def matching_artifact_rules(p, paths):
    return {name for name, rule in p.get("artifact_rules", {}).items()
            if any(under(path, pattern) or fnmatch.fnmatchcase(path, pattern)
                   for path in paths for pattern in rule.get("paths", []))}


def rule_record(root, p, reviewer):
    if not reviewer.strip(): raise KitError("Name the reviewer who reconciled project rules with their sources")
    rules = p.get("artifact_rules", {})
    record = {"schema_version": 1, "reviewer": reviewer, "recorded_at": now(), "rules": rules,
              "sources": {rule["source"]: digest(safe(root, rule["source"]).read_bytes()) for rule in rules.values()}}
    transact(root, {".ai/rule-review.json": dump(record), evidence_root(p) + "/rules/" + digest(dump(record).encode()) + ".json": dump(record)})
    return rule_status(root, p)


def rule_status(root, p):
    rules = p.get("artifact_rules", {})
    record = read_json(safe(root, ".ai/rule-review.json"), {})
    findings = []
    for identity, rule in rules.items():
        path = safe(root, rule["source"])
        if (record.get("rules", {}).get(identity) != rule or not path.is_file()
                or record.get("sources", {}).get(rule["source"]) != digest(path.read_bytes())):
            findings.append({"status": "PENDING", "code": "rule-source-unreviewed", "rule": identity, "path": rule["source"],
                             "message": "Reconcile the structured rule with its current source, then run rules record; existence alone does not prove equivalence."})
    return {"status": overall(findings, []), "findings": findings, "reviewer": record.get("reviewer")}


def external_record(root, p, document, reviewer):
    data = read_json(safe(root, document))
    dependencies = data.get("dependencies")
    if not reviewer.strip() or not isinstance(dependencies, list) or not dependencies:
        raise KitError("External dependencies need explicit local roots, file scopes and a reviewer")
    aliases, records, snapshots = set(), [], {}
    for dependency in dependencies:
        alias = dependency.get("alias", "")
        if not isinstance(alias, str) or not ID.fullmatch(alias) or alias in aliases:
            raise KitError("Use unique external repository aliases to disambiguate names")
        aliases.add(alias)
        source = Path(dependency.get("root", "")).expanduser()
        if not source.is_absolute() or not source.is_dir(): raise KitError("External roots must be explicit existing absolute directories")
        source = source.resolve()
        paths = dependency.get("files", [])
        if not isinstance(paths, list) or not paths: raise KitError("List explicit external contract/source files; do not scan an entire external repository")
        hashes = {}
        for path in paths:
            file = safe(source, path)
            if not file.is_file() or file.stat().st_size > 4 * 1024 * 1024: raise KitError("External snapshot file missing or over 4 MiB")
            content = file.read_bytes(); hashes[path] = digest(content)
            snapshots[evidence_root(p) + "/external/" + hashes[path] + "/" + alias + "/" + path] = content
        records.append({"alias": alias, "root": str(source), "files": hashes})
    record = {"schema_version": 1, "reviewer": reviewer, "document": document,
              "document_sha256": digest(dump(data).encode()), "recorded_at": now(), "dependencies": records}
    transact(root, {**snapshots, ".ai/external-review.json": dump(record)})
    return external_status(root, p)


def external_status(root, p):
    record = read_json(fingerprint_file(root, ".ai/external-review.json"), {})
    findings, files = [], {}
    if record:
        document = fingerprint_file(root, record["document"])
        if not document.is_file() or digest(dump(read_json(document)).encode()) != record["document_sha256"]:
            findings.append({"status": "PENDING", "code": "external-map-stale", "message": "External dependency mapping changed; reconcile scopes explicitly."})
    for dependency in record.get("dependencies", []):
        for path, expected in dependency["files"].items():
            file = safe(Path(dependency["root"]), path)
            actual = digest(file.read_bytes()) if file.is_file() else None
            key = dependency["alias"] + "::" + path
            files[key] = actual
            if actual != expected:
                findings.append({"status": "PENDING", "code": "external-source-stale", "source": key,
                                 "message": "External contract/source changed or is unavailable; recheck its consumers before recording again."})
    return {"status": overall(findings, []), "files": files, "findings": findings,
            "scope": "Explicit local external snapshots only; deployed compatibility, remote freshness and undeclared dependencies are NOT_ASSESSED."}


def explain(root, p, identity):
    _, inventory = behavior_data(root, p)
    units = [unit for unit in inventory.get("units", []) if identity in {unit["id"], unit.get("requirement")}]
    rules = p.get("artifact_rules", {})
    change = None
    try:
        directory, metadata = change_at(root, p, identity)
        impact = behavior_impact(root, p, metadata["scope"], scope_exclusions=metadata.get("scope_exclusions", ()))
        units = [unit for unit in inventory.get("units", []) if unit["id"] in impact["units"] or unit.get("requirement") in metadata.get("requirements", [])]
        verification = read_json(directory / "verification.json", {})
        proposal = (directory / "proposal.md").read_text(encoding="utf-8") if (directory / "proposal.md").is_file() else ""
        change = {"metadata": metadata, "path": directory.relative_to(root).as_posix(), "impact": impact,
                  "target_specs": sorted(path.relative_to(root).as_posix() for path in directory.glob("specs/**/*.md")),
                  "adr": proposal_field(proposal, "ADR"), "verification": verification,
                  "verification_current": bool(verification) and verification.get("fingerprint") == fingerprint(root, p, identity)}
    except KitError:
        pass
    return {"status": "PASS" if units or identity in rules or change else "PENDING", "query": identity, "change": change,
            "units": [{"id": unit["id"], "requirement": unit.get("requirement"), "spec_path": unit.get("spec_path"),
                       "evidence": unit.get("evidence", []), "tests": unit.get("tests", []),
                       "depends_on": unit.get("depends_on", []), "disposition": unit["disposition"],
                       "confidence": unit["confidence"], "contract_facts": unit.get("contract_facts", [])} for unit in units],
            "rule": rules.get(identity), "rule_currency": rule_status(root, p),
            "behavior_currency": behavior_status(root, p), "external_currency": external_status(root, p),
            "meaning": "Read-only navigation of recorded evidence and gaps; PASS means a matching record exists, not semantic approval."}


def project_obligations(root, p, directory, metadata, phase, paths, deltas):
    """Combine actual scoped paths with the project's recorded semantic risk assessment."""
    findings = rule_status(root, p)["findings"] + external_status(root, p)["findings"]
    proposal = directory / "proposal.md"
    text = proposal.read_text(encoding="utf-8") if proposal.is_file() else ""
    kind = metadata["kind"]
    current = current_requirement_ids(root, p)
    claimed = set(proposal_field(text, "Current-Requirements").split())
    if claimed - current:
        findings.append({"status": "FAIL", "code": "unknown-current-requirement",
                         "message": f"Current-Requirements refers to missing current specifications: {sorted(claimed - current)}"})
    if kind == "unclassified" and phase in {"ready", "delivery"}:
        findings.append({"status": "PENDING", "code": "change-intent",
                         "message": "Declare the change intent in the proposal (Kind: feature/fix/refactor/maintenance/docs). Supply a delta for new behavior, or identify the preserved contract."})
    if kind == "maintenance" and metadata.get("origin") == "files" and paths and not deltas and not claimed and not proposal_field(text, "Preserves"):
        plan = behavior_plan(root, p, metadata["id"])
        if not any(case["effect"] == "preserve" for case in plan["cases"]):
            findings.append({"status": "PENDING", "code": "maintenance-rationale",
                         "message": "For production maintenance, explain the unchanged observable behavior in Preserves: or cite Current-Requirements:."})
    rules = p.get("artifact_rules", {})
    selected = set(proposal_field(text, "Risks").split())
    if selected - {"none"} - rules.keys() or ("none" in selected and len(selected) != 1):
        findings.append({"status": "FAIL", "code": "invalid-risks", "message": "Risks: must name configured project rule IDs or none alone."})
    if paths and any(not rule.get("paths") for rule in rules.values()) and not selected:
        findings.append({"status": "PENDING", "code": "risk-assessment", "message": "Assess the repository's semantic artifact rules in Risks: before delivery."})
    if selected == {"none"} and not proposal_field(text, "Risk-Reason"):
        findings.append({"status": "PENDING", "code": "risk-rationale", "message": "Explain the assessment in Risk-Reason:."})
    applicable = (selected & rules.keys()) | matching_artifact_rules(p, paths)
    required = {asset for name in applicable for asset in rules[name]["requires"]}
    if kind == "feature":
        required.add("spec")
    if "spec" in required and not any(spec_records(path.read_text(encoding="utf-8"), path.parent.name) for path in deltas):
        findings.append({"status": "PENDING", "code": "required-delta", "message": "Add the observable behavior and its scenarios to the Change delta."})
    if "design" in required:
        design, _ = workflow_document(root, directory, "design.md")
        if not design.strip() or FILL in design:
            findings.append({"status": "PENDING", "code": "required-design", "message": f"Project rules {sorted(applicable)} require a filled Change design.md."})
    if "adr" in required:
        reference = proposal_field(text, "ADR").strip("`")
        adr = safe(root, reference) if reference else None
        status = None
        if adr and under(reference, p["paths"]["adr"]) and adr.suffix == ".md" and adr.is_file():
            body = adr.read_text(encoding="utf-8")
            if FILL not in body:
                status = adr_status(body)
        if not status or status[0] not in ({"Accepted", "Proposed"} if phase == "specification" else {"Accepted"}):
            findings.append({"status": "PENDING", "code": "required-adr", "message": "Reference an applicable ADR with ADR: <repo-relative path>. Implementation requires an Accepted decision; specification can cite a Proposed one."})
    return findings


def change_findings(root, p, change, phase, base=None, *, refs=None, candidate_paths=None, peer_scopes=None,
                    diff=None, governed=(), scope_complete=False, refresh_original=False):
    directory, metadata = change_at(root, p, change)
    if refs is None:
        if phase == "specification" and candidate_paths is None:
            candidate_paths = metadata["scope"]
        origin = target_original(root, p, directory, metadata) if phase == "delivery" else None
        refs = change_verification_refs(root, p, directory, metadata, phase, base, origin)
    comparison, original_ref, trusted_origin = refs
    if diff is None:
        diff = verification_diff(root, p, comparison, change) if comparison or candidate_paths is None else ([], [])
    actual_paths, renames = diff
    changed = actual_paths if candidate_paths is None else candidate_paths
    findings = []
    if metadata.get("scope_unverified"):
        return [{"status": "PENDING", "code": "native-scope-origin",
                 "message": "Restore the verified delivery scope inputs and original archive, or verify a follow-up Change with explicit Scope."}]
    scope_paths = candidate_behavior_paths(root, p, actual_paths, comparison, renames, governed=governed)
    if (scope_complete or comparison or governed and governance_source(root) != "local") and peer_scopes is not None:
        outside = [path for path in scope_paths
                   if not any(change_includes_path(item, path) for item in (metadata, *peer_scopes))]
        if outside:
            findings.append({"status": "FAIL", "code": "scope", "message": f"Behavior/config changes outside declared scope: {outside}"})
    report_path = directory / "verify-report.md"
    if report_path.is_file():
        report_text = report_path.read_text(encoding="utf-8")
        if VERIFY_START in report_text or VERIFY_END in report_text:
            if report_text.count(VERIFY_START) != 1 or report_text.count(VERIFY_END) != 1 or report_text.index(VERIFY_END) < report_text.index(VERIFY_START):
                findings.append({"status": "FAIL", "code": "verification-block", "message": "Repair malformed verification markers; human report has been preserved."})
    names = ["proposal.md", "tasks.md"]
    if metadata.get("origin") != "files" or (directory / "design.md").exists() or metadata["kind"] == "refactor" or any(Path(scope).name in {"pom.xml", "package.json", "go.mod", "build.gradle", "Cargo.toml"} for scope in metadata["scope"]):
        names.append("design.md")
    for name in names:
        path = directory / name
        if not path.is_file():
            findings.append({"status": "FAIL", "code": "missing-artifact", "message": f"Missing {change}/{name}"})
        elif phase != "structure" and (FILL in (workflow_document(root, directory, name)[0]
                if name in {"design.md", "tasks.md"} else path.read_text(encoding="utf-8"))):
            findings.append({"status": "PENDING", "code": "draft-artifact", "message": f"Fill {change}/{name} or explain why its sections do not apply."})
    deltas = list(directory.glob("specs/**/*.md"))
    if phase != "structure":
        production = [path for path in changed if path == "." or (
            change_includes_path(metadata, path)
            and (is_behavior(path, p) or path in scope_paths) and not excluded(path, p)
            and not any(under(path, test) for test in p["test_paths"]))]
        # Concrete paths stated in an active proposal also matter before the first edit.
        declared = [path for path in metadata["scope"] if path != "." and change_includes_path(metadata, path)
                    and is_behavior(path, p) and not excluded(path, p)
                    and not any(under(path, test) for test in p["test_paths"])]
        findings += project_obligations(root, p, directory, metadata, phase, production + declared, deltas)
        findings += apply_format_exceptions(root, p, specification_findings(root, p, deltas))
        if metadata["kind"] in {"feature", "fix", "refactor"} and not metadata.get("requirements"):
            findings.append({"status": "PENDING", "code": "missing-requirements", "message": "Declare affected requirements in current/delta specifications before implementation."})
        for path in deltas:
            text = path.read_text(encoding="utf-8")
            needs_scenarios = any(item["section"] not in {"REMOVED", "RENAMED"} for item in spec_records(text, path.parent.name))
            if FILL in text or needs_scenarios and "#### Scenario:" not in text:
                findings.append({"status": "PENDING", "code": "delta-scenarios", "message": f"Fill observable scenarios in {path.relative_to(root)}"})
        if metadata["kind"] == "docs" and any(is_behavior(path, p) and not path.startswith("docs/")
                                              for path in metadata["scope"]
                                              if path != "." and change_includes_path(metadata, path)):
            findings.append({"status": "FAIL", "code": "task-classification", "message": "A docs change cannot declare source/configuration file scope."})
    if phase == "ready" and metadata["kind"] != "docs":
        original = established_behavior(root, p, metadata, change, original_ref)
        if original:
            findings += baseline_findings(root, p, list(original))
    findings += behavior_findings(root, p, change, phase, original_ref, trusted_origin, refresh_original)
    if phase == "delivery":
        findings += behavior_scope_findings(root, p, metadata["scope"], change, metadata.get("scope_exclusions", ()))
        findings += delivery_knowledge_findings(root, p, metadata["scope"], metadata.get("scope_exclusions", ()))
        tasks, _ = workflow_document(root, directory, "tasks.md")
        if re.search(r"^\s*[-*] \[ \]", markdown_structure(tasks), re.MULTILINE):
            findings.append({"status": "PENDING", "code": "unfinished-tasks", "message": "Change tasks still contain unchecked items."})
        records = [item for path in deltas for item in spec_records(path.read_text(encoding="utf-8"), path.parent.name)]
        declared = current_requirement_ids(root, p) | {item["id"] for item in records}
        for requirement in metadata.get("requirements", []):
            if requirement not in declared:
                findings.append({"status": "FAIL", "code": "requirement-spec", "message": f"{requirement} has no specification reference."})
        findings += requirement_test_findings(root, p, records, change=change)
        if deltas and metadata.get("origin") == "files" and change_is_archived(root, p, directory):
            current_blocks = {re.sub(r"\s+", " ", block).strip() for path in safe(root, p["paths"]["specs"]).glob("**/*.md")
                              for block in requirement_blocks(path.read_text(encoding="utf-8"))}
            for path in deltas:
                section = ""
                for part in re.split(r"(?m)(?=^## )", path.read_text(encoding="utf-8")):
                    if part.startswith("## "):
                        section = part.splitlines()[0]
                    if section in {"## ADDED Requirements", "## MODIFIED Requirements"}:
                        for block in requirement_blocks(part):
                            if re.sub(r"\s+", " ", block).strip() not in current_blocks:
                                findings.append({"status": "PENDING", "code": "spec-sync", "message": f"Synchronize and review current specifications using the selected workflow: {path.relative_to(root)}"})
            current_labels = {(path.parent.name, item["label"]) for path in safe(root, p["paths"]["specs"]).glob("**/*.md") for item in spec_records(path.read_text(encoding="utf-8"), path.parent.name)}
            for path in deltas:
                for old, new in rename_pairs(path.read_text(encoding="utf-8")):
                    if (path.parent.name, new) not in current_labels or old != new and (path.parent.name, old) in current_labels:
                        findings.append({"status": "PENDING", "code": "spec-sync", "message": f"Native rename not reflected in current specifications: {old} -> {new}"})
            for requirement in metadata.get("removed_requirements", []):
                if requirement in current_requirement_ids(root, p):
                    findings.append({"status": "PENDING", "code": "spec-sync", "message": f"Retired requirement remains current: {requirement}"})
        elif deltas and metadata.get("origin") != "files":
            sync = read_json(directory / "spec-sync.json", {})
            actual_deltas = {path.relative_to(directory).as_posix(): digest(path.read_bytes()) for path in deltas}
            actual_specs = spec_hashes(root, p)
            if sync.get("deltas") != actual_deltas or sync.get("specs") != actual_specs or not artifact_valid(root, sync):
                findings.append({"status": "PENDING", "code": "spec-sync", "message": "Synchronize deltas using the native OpenSpec workflow, review the result, and record-sync before delivery verification."})
    return findings


def markdown_structure(text, comments=False, inline=True):
    """Mask fenced examples; optionally comments and inline code, keeping offsets."""
    pattern = r"(?P<fence>^ {0,3}(?P<marker>\x60{3,}|~{3,})(?P<info>[^\r\n]*)(?:\r?\n|$))"
    if comments:
        pattern += r"|(?P<comment>(?<!\\)<!--)|(?P<inline>(?<![\\`])`+(?!`))"
    token = re.compile(pattern, re.M)
    chunks, offset = [], 0
    while match := token.search(text, offset):
        start, end = match.span()
        if match.group("fence"):
            marker, info = match.group("marker"), match.group("info")
            if marker[0] == "`" and "`" in info:
                chunks.append(text[offset:end])
                offset = end
                continue
            closing = re.compile(r"^ {0,3}" + re.escape(marker[0]) + "{" + str(len(marker)) + r",}[ \t]*(?:\r?\n|$)", re.M).search(text, end)
            end = closing.end() if closing else len(text)
        elif match.group("comment"):
            closing = text.find("-->", end)
            end = closing + 3 if closing >= 0 else len(text)
        else:
            closing = re.compile(r"(?<!`)`{" + str(len(match.group("inline"))) + r"}(?!`)").search(text, end)
            if not closing:
                chunks.append(text[offset:end])
                offset = end
                continue
            end = closing.end()
            if not inline:
                chunks.append(text[offset:end])
                offset = end
                continue
        chunks.append(text[offset:start])
        chunks.append("".join(char if char in "\r\n" else " " for char in text[start:end]))
        offset = end
    chunks.append(text[offset:])
    return "".join(chunks)


def markdown_prose(text):
    """Mask fenced and inline code only for detecting prose; retain source offsets."""
    text = markdown_structure(text, comments=True)
    return re.sub(r"(?<![\\`])(`+)(?!`)(.*?)(?<!`)\1(?!`)",
                  lambda match: "".join("\n" if char == "\n" else " " for char in match.group()),
                  text, flags=re.S)


def requirement_blocks(text):
    return [text[m.start():m.end()] for m in re.finditer(r"(?ms)^### Requirement:.*?(?=^### Requirement:|^## |\Z)", markdown_structure(text))]


def requirement_identity(label, capability):
    identifier = DECLARED_ID.search(label) or REQ.search(label)
    return identifier.group() if identifier else capability + "::" + label.strip()


def rename_pairs(text):
    result = []
    for section in re.split(r"(?m)^## ", markdown_structure(text)):
        if not section.startswith("RENAMED Requirements"):
            continue
        pending = None
        for match in re.finditer(r"(?m)^\s*-?\s*(FROM|TO):\s*(.+)$", section):
            label = match.group(2).strip().strip("\x60").removeprefix("### Requirement:").strip()
            if match.group(1) == "FROM":
                pending = label
            elif pending:
                result.append((pending, label))
                pending = None
    return result


def spec_records(text, capability):
    masked = markdown_structure(text, comments=True, inline=False)
    result = []
    for match in re.finditer(r"(?ms)^### Requirement:[ \t]*([^\n]+).*?(?=^### Requirement:|^## |\Z)", masked):
        previous = list(re.finditer(r"(?m)^##[ \t]+([^\n]+)", masked[:match.start()]))
        heading = previous[-1].group(1).strip() if previous else ""
        delta = re.fullmatch(r"(ADDED|MODIFIED|REMOVED|RENAMED) Requirements", heading)
        section = delta.group(1) if delta else "CURRENT"
        label = match.group(1).strip()
        result.append({"id": requirement_identity(label, capability), "label": label,
                       "body": masked[match.start():match.end()], "raw": text[match.start():match.end()],
                       "section": section, "line": text.count("\n", 0, match.start()) + 1})
    for _, label in rename_pairs(text):
        result.append({"id": requirement_identity(label, capability), "label": label, "body": "", "raw": "", "section": "RENAMED", "line": 1})
    return result


def current_spec_records(root, p):
    """Effective current promises; native removal/rename metadata is not a target."""
    return [{**item, "path": path.relative_to(root).as_posix()}
            for path in sorted(safe(root, p["paths"]["specs"]).glob("**/*.md"))
            for item in spec_records(safe(root, path.relative_to(root).as_posix()).read_text(encoding="utf-8"), path.parent.name)
            if item["section"] not in {"REMOVED", "RENAMED"}]


def current_requirement_ids(root, p):
    return {item["id"] for item in current_spec_records(root, p)}


def spec_hashes(root, p):
    return {path.relative_to(root).as_posix(): digest(safe(root, path.relative_to(root).as_posix()).read_bytes()) for path in sorted(safe(root, p["paths"]["specs"]).glob("**/*.md"))}


def artifact_valid(root, record):
    if not record.get("artifact") or not record.get("artifact_sha256") or not record.get("reviewer"):
        return False
    path = safe(root, record["artifact"])
    return path.is_file() and digest(path.read_bytes()) == record["artifact_sha256"]


def record_sync(root, p, change, artifact, reviewer, method="reviewed"):
    directory, metadata = change_at(root, p, change)
    path = safe(root, artifact)
    if not path.is_file() or not path.read_bytes().strip() or FILL in path.read_text(encoding="utf-8"):
        raise KitError("Provide a filled review artifact documenting actual OpenSpec synchronization and its method.")
    current = "\n".join(safe(root, relative).read_text(encoding="utf-8") for relative in spec_hashes(root, p))
    current_ids = set(REQ.findall(current))
    missing = [x for x in metadata["requirements"] if x not in metadata.get("removed_requirements", []) and x not in current_ids]
    if missing:
        raise KitError(f"Requirements are missing from current specifications: {missing}")
    unexpected = [x for x in metadata.get("removed_requirements", []) if x in current_ids]
    if unexpected:
        raise KitError(f"Removed requirements are still in current specifications: {unexpected}")
    data = {"method": method, "reviewer": reviewer, "recorded_at": now(), "artifact": artifact, "artifact_sha256": digest(path.read_bytes()), "deltas": {f.relative_to(directory).as_posix(): digest(f.read_bytes()) for f in directory.glob("specs/**/*.md")}, "specs": spec_hashes(root, p), "meaning": "Reviewed synchronization declaration; hashes check freshness, not semantic equivalence. Reviewed file synchronization does not assert execution of the native CLI."}
    atomic(directory / "spec-sync.json", dump(data))
    return {"status": "PASS", "change": change, "record": str((directory / "spec-sync.json").relative_to(root))}


def overall(findings, checks):
    statuses = [x["status"] for x in findings] + [x["status"] for x in checks if x.get("required", True)]
    if "FAIL" in statuses:
        return "FAIL"
    if any(s in {"PENDING", "NOT_RUN"} for s in statuses):
        return "PENDING"
    return "PASS"


def counterexample_plan_for_units(root, p, document, units):
    """Build executable counterexample mappings for an explicit list of behavior units."""
    checks = {c["name"]: c for c in p["checks"] if c.get("type", "command") == "command"}
    rows = []
    seen = set()
    if not isinstance(units, list):
        raise KitError("Expected a behavior inventory with a units array")
    for unit in units:
        if not isinstance(unit, dict):
            raise KitError("Expected a behavior inventory unit")
        identity = unit.get("id")
        if not isinstance(identity, str) or not identity.strip() or identity in seen:
            raise KitError("Executable counterexamples need distinct behavior unit IDs")
        seen.add(identity)
        challenge_record = unit.get("challenge") or {}
        if not isinstance(challenge_record, dict):
            raise KitError(f"{identity}: expected a challenge object")
        challenge = challenge_record.get("counterexample")
        tests = unit.get("tests", [])
        if not isinstance(tests, list) or not all(isinstance(test, dict) for test in tests):
            raise KitError(f"{identity}: expected a list of test anchors")
        # Keep ordinary test anchors visible when a unit has no explicit probe mapping.
        probes = [test for test in tests if "counterexample_case" in test]
        for test in probes or tests or [{}]:
            name = test.get("path")
            in_scope = isinstance(name, str) and any(under(name, prefix) for prefix in p["test_paths"])
            exists = bool(in_scope and safe(root, name).is_file())
            valid = exists and behavior_assertion_valid(root, test)
            case = test.get("counterexample_case")
            bindings = test.get("checks", []) if case else []
            if not isinstance(bindings, list) or any(not isinstance(c, str) for c in bindings):
                raise KitError(f"{identity}: expected a list of configured check names")
            for binding in bindings or [None]:
                check = checks.get(binding)
                mapped = bool(valid and isinstance(challenge, str) and challenge.strip()
                              and isinstance(case, str) and case.strip() and check)
                # Without a native report, the Python probe observes exact assertion lines.
                # Only accept a standalone, single-line assert with that exact identity.
                if mapped and not check.get("case_report"):
                    match = re.fullmatch(re.escape(name) + r":L([1-9][0-9]*)", case)
                    mapped = bool(python_probe_supported(check["argv"]) and match and name.endswith(".py") and case == test.get("reference")
                                  and test["assertion"].strip().startswith("assert ")
                                  and safe(root, name).read_text(encoding="utf-8").splitlines()[int(match[1])-1].strip()
                                  == test["assertion"].strip())
                rows.append({"unit": identity, "requirement": unit.get("requirement"), "challenge": challenge,
                             "test": name, "reference": test.get("reference"), "test_file_exists": exists,
                             "assertion_present": valid, "input": test.get("input"), "expected": test.get("expected"),
                             "assertion": test.get("assertion"), "check": binding, "case": case, "mapped": mapped,
                             "execution": "NOT_RUN"})
    return {"document": document, "rows": rows}


def counterexample_plan(root, p):
    """Read authored challenges and test anchors without running commands or inferring mappings."""
    review = read_json(safe(root, ".ai/behavior-review.json"), {})
    document = review.get("document", p["paths"]["baseline"] + "/behavior-inventory.json")
    path = safe(root, document)
    inventory = behavior_expand(read_json(path, {}))
    if not isinstance(inventory, dict) or not isinstance(inventory.get("units", []), list):
        raise KitError("Expected a behavior inventory with a units array")
    return counterexample_plan_for_units(root, p, document, inventory.get("units", []))


def counterexample_results(plan, checks=None, invalidated=False):
    observed = {c["name"]: {case["id"]: case["status"] for case in c.get("case_execution", {}).get("cases", [])}
                for c in (checks or [])}
    rows = []
    for entry in plan["rows"]:
        row = dict(entry)
        if row["mapped"]:
            row["execution"] = observed.get(row["check"], {}).get(row["case"], "NOT_RUN")
        rows.append(row)
    status = overall([{"status": r["execution"]} for r in rows], []) if rows else "PENDING"
    return {"status": "FAIL" if invalidated else status, "document": plan["document"], "rows": rows,
            "input_binding": "INVALIDATED" if invalidated else "FROZEN" if checks is not None else "PREVIEW",
            "meaning": "Each result refers to this run's exact configured check and case. Mapping adequacy requires reviewing the stimulus and assertion."}


def baseline_verification_inputs(root, p, counterexamples=False, *, bind_revision=False):
    """Freeze the existing ignore-aware source/test/build inventory and actual policy bytes."""
    files = {name: item["sha256"] for name, item in inventory_files(root, p).items()
             if not under(name, ".ai/runtime")}
    command_inputs = set().union(*capability_index_check_inputs(root, p).values())
    for name in sorted(command_inputs - files.keys()):
        if not under(name, ".ai/runtime"):
            files[name] = file_identity(root, name)
    observed_policy = None
    for name in (POLICY, MANIFEST):
        path = safe(root, name)
        content = path.read_bytes() if path.is_file() else None
        files[name] = digest(content) if content is not None else None
        if name == POLICY and content is not None:
            try: observed_policy = json.loads(content)
            except (ValueError, UnicodeError): pass
    extra = {}
    if bind_revision:
        extra["source_ref"] = native_scope_revision(root)
        host = capability_index_host(p)
        extra["capability_index_host"] = (None if host in command_inputs or is_behavior(host, p)
                                          else capability_index_host_input(root, p))
    if counterexamples:
        plan = counterexample_plan(root, p)
        extra["counterexamples"] = plan
        paths = {".ai/behavior-review.json", plan["document"]}
        paths.update(row["test"] for row in plan["rows"] if row["test_file_exists"])
        for name in paths:
            path = safe(root, name)
            files[name] = digest(path.read_bytes()) if path.is_file() else None
    return {"schema_version": 1, **extra, "files": dict(sorted(files.items())), "policy": observed_policy,
            "scope": "Repository inventory under existing ignore/exclude policy, plus literal repository check inputs, policy and installation manifest. External dependencies and other ignored inputs are not asserted captured."}


def baseline_verify(root, p, selected=None, counterexamples=False):
    """Run configured checks without inventing a Change or advancing any semantic gate."""
    declared = policy_at(root)
    if declared != p: raise KitError("Policy changed before verification; reload the configured checks")
    if os.environ.get("ARK_VERIFY_ACTIVE"):
        raise KitError("Recursive verification detected; a check cannot run its own baseline verifier")
    names = {check["name"] for check in p["checks"]}
    if selected is not None and (not isinstance(selected, list) or not selected
            or any(not isinstance(name, str) for name in selected) or len(set(selected)) != len(selected)
            or set(selected) - names):
        raise KitError("Select distinct configured --check names; command candidates and unknown checks cannot execute")
    selected_names = set(selected) if selected is not None else names
    # Selection and policy validation precede even lock/run-directory mutations.
    with lock(root, "verification"):
        if policy_at(root) != p: raise KitError("Policy changed before verification; reload the configured checks")
        run_started = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        before = baseline_verification_inputs(root, p, counterexamples, bind_revision=True)
        source_ref = before["source_ref"]
        if before["policy"] != p: raise KitError("Policy changed while freezing verification inputs; reload the configured checks")
        signature = digest(dump(before).encode())
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8]
        run_dir = safe(root, ".ai/runtime/runs/" + run_id)
        run_dir.mkdir(parents=True)
        atomic(run_dir / "inputs.json", dump(before))
        checks, findings, changed, after_signature = [], [], [], signature
        for check in p["checks"]:
            if performance_collector(check):
                continue
            stub = {"name": check["name"], "type": check.get("type", "command"), "required": check.get("required", True)}
            reason = ("Not selected; this run leaves the configured check unexecuted." if check["name"] not in selected_names else
                      "Inputs changed during execution; rerun against stable source and policy." if changed else
                      "Manual/external check requires actual outside evidence; this command does not supply it." if stub["type"] != "command" else None)
            if reason:
                checks.append({**stub, "status": "NOT_RUN", "command_status": "NOT_RUN", "reason": reason})
                continue
            obligations = [row["case"] for row in before.get("counterexamples", {}).get("rows", [])
                           if row["mapped"] and row["check"] == check["name"]]
            observations = {"cases": obligations} if obligations else None
            result = run_check(root, check, run_dir, observations, p["test_paths"])
            result.setdefault("exit_code", None)
            result.setdefault("case_execution", {"status": "PENDING", "executed": None, "empty_selection_observed": True,
                               "meaning": "Native output contains an explicit zero-test selection. A command may contain other suites; aggregate execution count and case IDs remain unknown without a native case report."} if result.get("empty_test_selection") else
                              {"status": "NOT_ASSESSED", "executed": None,
                               "meaning": "No configured native case_report; command exit is not known test-case execution."})
            try:
                after = baseline_verification_inputs(root, p, counterexamples, bind_revision=True)
                after_signature = digest(dump(after).encode())
                changed = sorted(name for name in set(before["files"]) | set(after["files"])
                                 if before["files"].get(name) != after["files"].get(name))
                if after["source_ref"] != source_ref:
                    changed.append("@git-head")
                if counterexamples and after["counterexamples"] != before["counterexamples"] and not changed:
                    changed = [before["counterexamples"]["document"]]
            except (KitError, OSError, ValueError, TypeError, KeyError, IndexError) as exc:
                changed, after_signature = ["@input-inventory-unavailable"], None
                findings.append({"status": "FAIL", "code": "baseline-verification-inputs-unreadable", "message": str(exc)})
            result["input_binding"] = "INVALIDATED" if changed else "UNCHANGED_DURING_CHECK"
            checks.append(result)
        if not p["checks"]:
            findings.append({"status": "PENDING", "code": "baseline-verification-unconfigured",
                             "message": "No confirmed policy.checks; command candidates were not executed."})
        if changed:
            findings.append({"status": "FAIL", "code": "baseline-verification-inputs-changed", "paths": changed,
                             "message": "Source/test/build/config/policy inputs changed while checks ran; preserve these observations and rerun. They cannot establish current execution evidence."})
        if native_scope_revision(root) != source_ref:
            findings.append({"status": "FAIL", "code": "baseline-verification-revision-changed",
                             "message": "Git HEAD changed during baseline execution; rerun against a fixed candidate revision."})
            changed = sorted(set(changed) | {"@git-head"})
        report = {"schema_version": 1, "report_kind": "baseline-check-execution", "phase": "baseline", "change": None,
                  "run_id": run_id, "created_at": now(), "kit_version": VERSION,
                  "source_ref": source_ref, "run_started": run_started,
                  "run_finished": datetime.now(timezone.utc).isoformat(timespec="microseconds"),
                  "selected_checks": sorted(selected_names), "configured_checks": sorted(names), "checks": checks, "findings": findings,
                  "status": overall(findings + [{"status": item["status"]} for item in checks], []),
                  "inputs": {"path": (run_dir / "inputs.json").relative_to(root).as_posix(), "sha256": signature,
                             "after_sha256": after_signature, "changed_paths": changed,
                             "binding": "INVALIDATED" if changed else "UNCHANGED_DURING_RUN"},
                  "result": (run_dir / "result.json").relative_to(root).as_posix(),
                  "onboarding_complete": False, "coverage_updated": False, "semantic_correctness": "NOT_ASSESSED",
                  "meaning": "Configured command execution only. NOT_RUN and failures remain visible, including partial selections. Native case reports establish only their observed cases; command PASS, runtime metadata and input hashes do not certify semantic correctness, coverage or acceptance. Later reuse requires checking the frozen inputs again."}
        if counterexamples:
            evidence = counterexample_results(before["counterexamples"], checks, bool(changed))
            report["counterexamples"] = evidence
            report["status"] = overall([report, evidence], [])
        atomic(run_dir / "result.json", dump(report))
        return report


def managed_rename_paths(behavior, renames):
    """Treat both sides as managed when any endpoint of a linked move is managed."""
    managed = set(behavior)
    endpoints = set()
    while True:
        paired = {path for pair in renames if managed.intersection(pair) for path in pair}
        if paired == endpoints:
            return endpoints
        endpoints = paired
        managed.update(endpoints)


def candidate_behavior_paths(root, p, changed, comparison, renames=(), *, governed=()):
    manifest = read_json(safe(root, MANIFEST))
    owned = set(manifest.get("files", {}))
    behavior = [x for x in changed if is_behavior(x, p) and not excluded(x, p) and x not in owned]
    ignore = safe(root, ".gitignore")
    prior_ignore = None if not comparison else git(root, "show", f"{comparison}:.gitignore", optional=True)
    original_ignore = prior_ignore or b""
    setup_ignore = original_ignore + (b"\n" if original_ignore and not original_ignore.endswith(b"\n") else b"") + LOCAL_IGNORE.encode()
    if ignore.is_file() and ignore.read_bytes() == setup_ignore:
        # Only the exact known initializer append is setup. Arbitrary changes to
        # existing ignore/attributes rules still require scoped impact review.
        behavior = [x for x in behavior if x != ".gitignore"]
    marker = p["paths"]["specs"].rstrip("/") + "/.gitkeep"
    if marker in behavior and not any(fnmatch.fnmatchcase(marker, pattern) or under(marker, pattern.rstrip("/"))
                                     for pattern in p.get("behavior_paths", [])):
        target = safe(root, marker)
        previous = None if not comparison else git(root, "show", f"{comparison}:{marker}", optional=True)
        # Only a newly added empty, non-executable marker at the configured Spec
        # root is setup. Existing content/mode changes and explicit behavior remain reviewed.
        if (not target.is_symlink() and target.is_file() and not target.stat().st_mode & 0o111
                and target.read_bytes() == b"" and previous is None):
            behavior.remove(marker)
    behavior = set(behavior) | set(governed)
    return sorted(behavior | managed_rename_paths(behavior, renames))


def verification_diff(root, p, comparison, change=None):
    paths, renames = changed_diff(root, comparison=comparison)
    if not paths and git(root, "rev-parse", "--is-inside-work-tree", optional=True) is None:
        return local_verification_paths(root, p, change), renames
    return paths, renames


def verify(root, p, phase="structure", change=None, base=None, selected=None, peer_scopes=None, candidate_paths=None,
           *, documents=None, read_only_change=False):
    run_started = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    source_ref = native_scope_revision(root)
    findings = structure_findings(root, p)
    metadata = None
    target_origin = None
    inherited = []
    enrollment = None
    transitions = []
    original_proof = None
    consumer_baseline = None
    refresh_original = False
    scope_inputs = None
    if change:
        directory, metadata = change_at(root, p, change)
        if phase == "delivery" and metadata.get("origin") == "files" and not change_is_archived(root, p, directory):
            scope_inputs = native_scope_inputs(p, metadata, metadata["scope_revision"], (directory / "proposal.md").read_bytes())
        target_origin = target_original(root, p, directory, metadata)
        refs = change_verification_refs(root, p, directory, metadata, phase, base, target_origin)
        comparison, original_ref, _ = refs
        local_delta = local_verification_delta(root, p, change) if governance_source(root) == "local" else None
        scope_complete = local_delta is not None and local_governed_verification(root, p)
        actual_diff = ((list(local_delta), []) if scope_complete else verification_diff(root, p, comparison, change)
                       if comparison or candidate_paths is None else ([], []))
        accepted = stored_consumer_acceptances(root) if phase in {"ready", "delivery"} else {}
        if phase == "delivery" and not change_is_archived(root, p, directory):
            actual_diff = delivery_consumer_diff(root, p, (metadata,), actual_diff, accepted)
            findings += consumer_rename_findings(metadata, actual_diff[1], consumer_runtime_scopes(root, p, change, accepted))
        authority, performance_paths, rename_pairs = (performance_context(root, p, directory, metadata, base, actual_diff)
                                                      if phase in {"ready", "delivery"} else (({}, {}, {}), set(), ()))
        governed = performance_paths
        if phase in {"ready", "delivery"}:
            governed = governed | continuity_changed_paths(root, p, *actual_diff, accepted)
        if phase in {"ready", "delivery"}:
            findings += change_adr_findings(root, p, directory, metadata, actual_diff[0] + changed_files(root, base))
            continuity, inherited, enrollment, transitions, consumer_baseline = continuity_findings(
                root, p, directory, metadata, actual_diff[0], accepted, phase, refs, bool(base))
            findings += continuity
            if phase == "ready":
                refresh_original = consumer_original_refresh(root, directory, metadata, transitions, consumer_baseline)
            if phase == "delivery" and transitions:
                original_proof = consumer_original_receipt(root, directory, metadata, transitions, consumer_baseline)
                if original_proof is None:
                    findings.append({"status": "PENDING", "code": "consumer-original", "message":
                                     "Run ready on the original inputs for this exact consumer transition before delivery."})
        findings += change_findings(root, p, change, phase, refs=refs, candidate_paths=candidate_paths,
                                    peer_scopes=peer_scopes or (), diff=actual_diff, governed=governed,
                                    scope_complete=scope_complete, refresh_original=refresh_original)
    elif phase != "structure":
        raise KitError("A ready/delivery verification needs --change ID")
    start_fingerprint = fingerprint(root, p, change)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8]
    run_dir = safe(root, ".ai/runtime/runs/" + run_id)
    run_dir.mkdir(parents=True)
    checks = []
    performance, baseline_writes = [], []
    if phase in {"ready", "delivery"}:
        if os.environ.get("ARK_VERIFY_ACTIVE"):
            raise KitError("Recursive verification detected; a check cannot run its own delivery verifier.")
        if selected and set(selected) - {x["name"] for x in p["checks"]}:
            raise KitError("Unknown --check selection")
        external = read_json(change_at(root, p, change)[0] / "evidence.json", {"checks": {}})
        before_names = set(behavior_signature(root, p, change)["before_checks"]) if phase == "ready" else None
        plan = behavior_plan(root, p, change)
        planned_cases = plan["cases"]
        downstream = downstream_cases(plan)
        unknown_baseline = phase == "ready" and any(item["code"] in {"baseline-late", "baseline-origin", "consumer-original"} for item in findings)
        for check in p["checks"]:
            if performance_collector(check):
                continue
            if phase not in check.get("phases", ["ready", "delivery"]):
                continue
            if before_names is not None and check["name"] not in before_names:
                continue
            if unknown_baseline:
                checks.append({"name": check["name"], "required": check.get("required", True), "status": "NOT_RUN",
                               "reason": "The pre-change inputs could not be confirmed."})
            elif selected and check["name"] not in selected:
                checks.append({"name": check["name"], "required": check.get("required", True), "status": "NOT_RUN", "reason": "Not selected; partial execution cannot satisfy required delivery checks."})
            elif check.get("type", "command") == "command":
                relevant = [case for case in planned_cases if check["name"] in
                            (case["checks"] if phase == "delivery" or case["effect"] == "preserve" else case.get("before_checks", []))]
                observations = {"cases": sorted({identity for case in relevant for identity in case.get("observations", {}).get(check["name"], [])}),
                                "fixtures": sorted({path for case in relevant if phase == "ready" or case["effect"] == "preserve" for path in case.get("fixtures", [])}),
                                "bound": any(case in downstream for case in relevant)} if relevant else None
                checks.append(documents.run(check, run_dir, observations, p["test_paths"]) if documents else
                              run_check(root, check, run_dir, observations, p["test_paths"]))
            else:
                evidence = external.get("checks", {}).get(check["name"], {})
                valid = evidence.get("fingerprint") == start_fingerprint and artifact_valid(root, evidence)
                checks.append({"name": check["name"], "type": check["type"], "required": check.get("required", True), "status": evidence.get("status", "NOT_RUN") if valid else "NOT_RUN", "reason": evidence.get("summary", "No current external/manual evidence")})
        if phase == "delivery" and not any(x.get("required", True) for x in checks) and metadata["kind"] != "docs":
            checks.append({"name": "behavioral-verification", "required": True, "status": "NOT_RUN", "reason": "Confirm real project checks in policy.checks; command candidates are not executed automatically."})
    if phase in {"ready", "delivery"}:
        required_names = (set(behavior_signature(root, p, change)["before_checks"]) if phase == "ready"
                          else {name for case in behavior_plan(root, p, change)["cases"] for name in case["checks"]})
        for name in sorted(required_names - {item["name"] for item in checks}):
            checks.append({"name": name, "required": True, "status": "NOT_RUN", "reason": "The behavior plan requires this check at this phase; check.phases excluded it."})
        selected_paths = candidate_paths if not comparison and not scope_complete and candidate_paths is not None else actual_diff[0]
        affected = scoped_performance_diff(metadata, selected_paths, performance_paths, candidate_paths)
        performance, baseline_writes = verify_performance(root, p, directory, metadata, phase, refs, affected,
                                                          authority, start_fingerprint, run_dir, selected, findings, rename_pairs)
    if documents:
        checks = documents.retain_checks(checks, run_id)
        if phase == "delivery" and documents.diff is not None and not read_only_change:
            documents.refresh_selection()
            read_only_change = bool(documents.jobs or documents.findings)
            if read_only_change:
                findings.append({"status": "PENDING", "code": "document-check-selection",
                                 "message": "Document selection needs verification on the final diff before publishing delivery."})
    if fingerprint(root, p, change) != start_fingerprint or native_scope_revision(root) != source_ref:
        findings.append({"status": "FAIL", "code": "inputs-changed", "message": "Verification inputs changed while checks were running; inspect generated files and rerun."})
    if change and phase in {"ready", "delivery"} and (inherited or enrollment):
        refreshed = continuity_findings(root, p, directory, metadata, actual_diff[0], stored_consumer_acceptances(root),
                                        phase, refs, bool(base))
        if (refreshed != (continuity, inherited, enrollment, transitions, consumer_baseline)
                or phase == "ready" and refresh_original != consumer_original_refresh(root, directory, metadata, transitions, consumer_baseline)
                or phase == "delivery" and original_proof != consumer_original_receipt(
                    root, directory, metadata, transitions, consumer_baseline)):
            findings.append({"status": "FAIL", "code": "consumer-continuity-history", "message": "Consumer acceptance inputs changed during verification."})
    report = {"schema_version": 1, "run_id": run_id, "phase": phase, "change": change, "created_at": now(), "kit_version": VERSION, "python": sys.version.split()[0], "platform": sys.platform, "source_ref": source_ref, "run_started": run_started,
              "run_finished": datetime.now(timezone.utc).isoformat(timespec="microseconds"), "fingerprint": start_fingerprint, "base": base, "findings": findings, "checks": checks, "status": overall(findings, checks)}
    if change and base:
        report["comparison_ref"] = comparison
    if change:
        report["change_path"] = directory.relative_to(root).as_posix()
        if read_only_change:
            report["read_only_change"] = True
    if performance:
        report["performance"] = {"schema_version": 1, "contracts": performance, "status": overall(performance, [])}
        report["status"] = overall([{"status": report["status"]}, report["performance"]], [])
    if inherited:
        report["inherited_consumers"] = inherited
    if enrollment:
        report["consumer_acceptance"] = enrollment
    if transitions:
        report["consumer_transitions"] = transitions
        if phase == "delivery" and original_proof is not None:
            report["consumer_original_sha256"] = original_proof
    if phase == "structure":
        report["scope"] = "Asset integrity and declared specification structure/mapping only; empty specifications do not establish onboarding completion."
        report["onboarding_complete"] = False
    if change and metadata.get("origin") == "files":
        report["specification_state"] = "current-after-archive" if change_is_archived(root, p, directory) else "proposed; native tool owns synchronization and archive"
    if change:
        report["behavior"] = behavior_results(root, p, change, checks, phase, transitions if original_proof else ())
        consumers = behavior_plan(root, p, change).get("consumers")
        if consumers:
            report["consumers"] = consumers
        if (phase == "ready" and p["mode"] == "new" and report["status"] == "PASS"
                and planned_cases and all(case["effect"] == "target" for case in planned_cases)
                and not before_names and not scoped_sources(root, p, metadata["scope"], metadata.get("scope_exclusions", ()))):
            # An empty original has no executed snapshot. Keep the observed comparison with
            # the existing report so delivery can distinguish its first implementation.
            ref = original_ref or report["source_ref"] or empty_git_tree(root)
            if ref:
                target_origin = {"ref": ref, "scope": metadata["scope"],
                                 **({"scope_exclusions": metadata["scope_exclusions"]} if metadata.get("scope_exclusions") else {}),
                                 "signature": behavior_signature(root, p, change)["sha256"]}
        if target_origin:
            report["target_origin"] = target_origin
    if phase == "ready" and report["status"] != "PASS":
        for row in performance:
            row.pop("baseline", None)
            row.pop("protocol", None)
    if change and not read_only_change:
        directory, change_metadata = change_at(root, p, change)
        scope = change_metadata["scope"]
        scope_exclusions = change_metadata.get("scope_exclusions", [])
        ready_writes = {}
        if phase == "ready" and report["status"] == "PASS" and transitions:
            ready_writes = consumer_original_write(root, directory, change_metadata, original_ref, transitions, consumer_baseline, report)
        if phase == "ready" and report["status"] == "PASS" and baseline_writes:
            persist_performance_baselines(root, directory, baseline_writes)
        if phase == "ready" and report["status"] == "PASS" and change_metadata["kind"] != "docs":
            signature = behavior_signature(root, p, change)
            source_files = scoped_sources(root, p, scope, scope_exclusions)
            if signature["before_checks"] and source_files:
                anchor_path = directory / "baseline-anchor.json"
                previous = read_json(anchor_path, {})
                if previous and not refresh_original and previous.get("ready_fingerprint") != start_fingerprint:
                    raise KitError("A different pre-change baseline is already anchored; preserve history and characterize the original version.")
                if not previous or refresh_original or not baseline_anchor_witness(
                        root, change_metadata, read_change_baseline_anchor(root, directory)):
                    coverage = read_json(safe(root, p["paths"]["baseline"] + "/coverage.json"), {"files": {}})
                    record = {"status": report["status"], "change": change, "run_id": run_id, "ready_evidence_schema": 1,
                              "source_ref": original_ref or report["source_ref"], "source_files": source_files,
                              "fingerprint": start_fingerprint, "signature": signature, "checks": checks, "python": report["python"], "platform": report["platform"],
                              "logs": {item["name"]: safe(root, item["log"]).read_text(encoding="utf-8", errors="replace") for item in checks if item.get("log")}}
                    if scope_exclusions:
                        record["scope_exclusions"] = scope_exclusions
                    if base:
                        record["comparison_ref"] = original_ref
                    snapshot_sha256 = digest(dump(record).encode())
                    report["baseline_snapshot_sha256"] = snapshot_sha256
                    report["baseline_origin_ref"] = record["source_ref"]
                    snapshot = evidence_root(p) + "/behavior/" + snapshot_sha256 + ".json"
                    ready_writes.update({snapshot: dump(record), anchor_path.relative_to(root).as_posix(): dump({"scope": scope, **({"scope_exclusions": scope_exclusions} if scope_exclusions else {}), "source_ref": record["source_ref"],
                        "ready_fingerprint": start_fingerprint, "signature": signature["sha256"], "snapshot": snapshot, "snapshot_sha256": snapshot_sha256,
                        "run_id": run_id, "reviewed_files": {path: item for path, item in coverage["files"].items() if path in record["source_files"]}})})
                    ready_writes[str(ready_result_path(PurePosixPath(snapshot)))] = dump({key: report[key] for key in (
                        "change", "phase", "run_id", "status", "fingerprint", "baseline_snapshot_sha256", "baseline_origin_ref")})
        if ready_writes:
            transact(root, ready_writes)
        if phase == "delivery" and report["status"] == "PASS":
            runtime_inputs = publish_delivery(root, p, directory, change_metadata, report, original_ref, local_delta,
                                              actual_diff[0], accepted_runtime_scopes(accepted, excluding=change))
            if runtime_inputs:
                report["consumer_runtime_inputs"] = runtime_inputs
            if scope_inputs and needs_native_scope_acceptance(root, runtime_inputs, enrollment):
                report["scope_inputs"] = scope_inputs
        prefix = directory.relative_to(root).as_posix()
        report_writes = {}
        if source_ref and not change_is_archived(root, p, directory):
            prior = verification_comparison_records(root, directory, change, source_ref)
            tips, _ = verification_comparison_tips(prior)
            report["previous_verification_runs"] = sorted(tips or prior.keys())
        if change_metadata.get("origin") == "files":
            live_delivery = phase == "delivery" and not change_is_archived(root, p, directory)
            if (live_delivery and needs_native_scope_acceptance(root, (), enrollment)
                    or "scope_inputs" in report or native_delivery_expected(root, directory)):
                report["native_scope_version"] = NATIVE_SCOPE_VERSION
                if live_delivery:
                    report["native_delivery_attempt"] = native_delivery_identity(report)
                else:
                    previous = native_verification_report(root, directory).get("native_delivery_attempt")
                    if previous is not None:
                        report["native_delivery_attempt"] = previous
            if live_delivery:
                # A new delivery attempt must be closed before it can replace an accepted run.
                report_writes[f"{prefix}/{NATIVE_DELIVERY}"] = None
        report_writes[f"{prefix}/verification.json"] = dump(report)
        transact(root, report_writes)
        lines = [f"# Verification: {change}", "", f"Conclusion: {report['status']}", f"Phase: {phase}", f"Fingerprint: {start_fingerprint}", f"Run: {run_id}", "", "## Findings", ""]
        lines += [f"- {x['status']}: {x['message']}" for x in findings] or ["- No structural findings. This does not establish semantic completeness."]
        lines += ["", "## Checks", ""] + [f"- {x['name']}: {x['status']} — {x.get('reason', x.get('log', ''))}" for x in checks]
        if performance:
            lines += ["", "## Performance", ""] + [f"- {row['id']}: {row['status']} ({row['agreement']})" for row in performance]
        lines += ["", "## Evidence", "", f"Runtime evidence: `.ai/runtime/runs/{run_id}/result.json`. Verify the candidate locally; optional CI can independently run the same checks.", ""]
        report_path = directory / "verify-report.md"
        existing = report_path.read_text(encoding="utf-8") if report_path.is_file() else ""
        atomic(report_path, verification_document(existing, "\n".join(lines)))
    atomic(run_dir / "result.json", dump(report))
    return report


def record_evidence(root, p, change, check, artifact, reviewer, status, summary):
    directory, _ = change_at(root, p, change)
    definition = next((x for x in p["checks"] if x["name"] == check and x.get("type") in {"manual", "external"}), None)
    if not definition:
        raise KitError("Evidence must name a configured manual/external check")
    path = safe(root, artifact)
    if not path.is_file() or not path.read_bytes().strip():
        raise KitError("A nonempty existing evidence artifact is required")
    data = read_json(directory / "evidence.json", {"schema_version": 1, "checks": {}})
    data["checks"][check] = {"status": status, "summary": summary, "reviewer": reviewer, "artifact": artifact, "artifact_sha256": digest(path.read_bytes()), "fingerprint": fingerprint(root, p, change), "recorded_at": now()}
    atomic(directory / "evidence.json", dump(data))
    return {"status": "PASS", "meaning": "Evidence declaration recorded, not independently certified", "check": check}


def close_change(root, p, change):
    directory, metadata = change_at(root, p, change)
    result = read_json(directory / "verification.json", {})
    # The ignored local run is required: a committed PASS JSON alone is not enough.
    run_id = result.get("run_id", "")
    if not re.fullmatch(r"[0-9]{8}T[0-9]{6}-[a-f0-9]{8}", run_id):
        raise KitError("Run a fresh delivery verification in this workspace before closing")
    runtime = read_json(safe(root, f".ai/runtime/runs/{run_id}/result.json"), {})
    if result != runtime or result.get("phase") != "delivery" or result.get("status") != "PASS" or result.get("fingerprint") != fingerprint(root, p, change):
        raise KitError("Fresh PASS delivery evidence is required; stale/partial/committed reports cannot close a change")
    refs = change_verification_refs(root, p, directory, metadata, "delivery", result.get("base"), target_original(root, p, directory, metadata))
    actual = verification_diff(root, p, refs[0], change)
    accepted = stored_consumer_acceptances(root)
    if not change_is_archived(root, p, directory):
        actual = delivery_consumer_diff(root, p, (metadata,), actual, accepted)
        scope_findings = consumer_rename_findings(metadata, actual[1], consumer_runtime_scopes(root, p, change, accepted))
        if scope_findings:
            raise KitError(scope_findings[0]["message"])
    continuity, inherited, enrollment, transitions, baseline = continuity_findings(
        root, p, directory, metadata, actual[0], accepted, "delivery", refs, bool(result.get("base")))
    findings = [item for item in structure_findings(root, p) + change_findings(root, p, change, "delivery", refs=refs, diff=actual) + continuity
                if item["status"] in {"FAIL", "PENDING", "NOT_RUN"}]
    if findings:
        raise KitError("Change completion conditions no longer hold: " + findings[0]["message"])
    runtime_inputs = {}
    if not change_is_archived(root, p, directory):
        runtime_inputs = require_published_consumer_inputs(root, p, metadata, actual[0],
                                                           accepted_runtime_scopes(accepted, excluding=change))
        if runtime_inputs != result.get("consumer_runtime_inputs", {}):
            raise KitError("The verified runtime input records differ from the delivery report; rerun delivery")
    if inherited != result.get("inherited_consumers", []) or enrollment != result.get("consumer_acceptance"):
        raise KitError("Inherited consumer obligations differ from the delivery report; rerun delivery")
    original = consumer_original_receipt(root, directory, metadata, transitions, baseline)
    if (transitions != result.get("consumer_transitions", []) or original != result.get("consumer_original_sha256")
            or transitions and original is None):
        raise KitError("The original consumer observation proof cannot be verified; rerun ready on the original inputs")
    observations = close_consumer_observations(root, behavior_plan(root, p, change), result)
    performance_close(root, p, directory, metadata, result, refs, actual)
    scope_binding, scope_report = (None, None)
    if (metadata.get("origin") == "files" and not change_is_archived(root, p, directory)
            and needs_native_scope_acceptance(root, runtime_inputs, enrollment)):
        scope_binding, scope_report = prepare_native_scope_acceptance(root, p, directory, metadata, result)
    writes = consumer_acceptance_writes(root, p, directory, enrollment, result, observations, scope_binding)
    if not change_is_archived(root, p, directory):
        prefix = directory.relative_to(root).as_posix()
        writes[f"{prefix}/{CONSUMER_RUNTIME_RECEIPT}"] = consumer_runtime_record(
            directory, metadata, result, runtime_inputs, scope_binding)
        if scope_report or not scope_binding:
            writes[f"{prefix}/{NATIVE_SCOPE_ACCEPTANCE}"] = scope_report
        if metadata.get("origin") == "files":
            writes[f"{prefix}/{NATIVE_DELIVERY}"] = dump(native_delivery_record(result, scope_binding)) if scope_binding else None
    if writes:
        transact(root, writes)
    if metadata.get("origin") == "files":
        return {"status": "PENDING", "change": change, "state": "native-archive-required",
                "message": "Delivery verification passed. Synchronize and archive using the repository's native workflow, then run the local check; the toolkit does not create ark.json or archive native changes."}
    archive = safe(root, p["paths"]["changes"] + "/archive/" + datetime.now(timezone.utc).strftime("%Y-%m-%d-") + change)
    if archive.exists():
        raise KitError("Archive destination already exists")
    if change_is_archived(root, p, directory):
        raise KitError("Change is already archived")
    metadata["state"] = "complete"
    metadata["completed_at"] = now()
    old_prefix = directory.relative_to(root).as_posix()
    new_prefix = archive.relative_to(root).as_posix()
    writes = {old_prefix + "/ark.json": dump(metadata)}
    for name in ("spec-sync.json", "evidence.json"):
        path = directory / name
        if not path.is_file():
            continue
        record = read_json(path)
        items = record.get("checks", {}).values() if name == "evidence.json" else [record]
        for item in items:
            artifact = item.get("artifact", "")
            if under(artifact, old_prefix):
                item["artifact"] = new_prefix + artifact[len(old_prefix):]
        writes[old_prefix + "/" + name] = dump(record)
    before = {relative: safe(root, relative).read_bytes() for relative in writes}
    transact(root, writes)
    archive.parent.mkdir(parents=True, exist_ok=True)
    try:
        directory.rename(archive)
    except OSError:
        transact(root, before)
        raise
    branch = (git(root, "symbolic-ref", "--short", "HEAD", optional=True) or b"detached").decode().strip()
    for pointer in safe(root, ".ai/runtime/contexts").glob("*.json"):
        item = read_json(pointer)
        if item.get("change") == change and item.get("branch", branch) == branch:
            pointer.unlink()
    return {"status": "PASS", "change": change, "state": "archived", "path": archive.relative_to(root).as_posix()}


def checkpoint(root, p, change, summary, next_step, blocked=False, paused=False):
    directory, metadata = change_at(root, p, change)
    state = "blocked" if blocked else "paused" if paused else "implementing"
    writes = {(directory / "checkpoint.md").relative_to(root).as_posix(): f"# Checkpoint: {change}\n\nStatus: {state}\nUpdated: {now()}\n\n## Completed / current state\n\n{summary}\n\n## Next step\n\n{next_step}\n"}
    if metadata.get("origin") != "files":
        metadata.update(state=state, updated_at=now())
        writes[(directory / "ark.json").relative_to(root).as_posix()] = dump(metadata)
    transact(root, writes)
    return {"status": "PENDING", "change": change, "state": state}


def doctor(root, p):
    findings = structure_findings(root, p)
    adapters = []
    for agent in p.get("agents", []):
        executable = shutil.which("claude" if agent == "claude" else agent)
        configured = False
        if agent in {"codex", "claude"}:
            config_path = ".codex/hooks.json" if agent == "codex" else ".claude/settings.json"
            settings = read_json(safe(root, config_path), {})
            hooks_map = settings.get("hooks", {})
            configured = all(any(is_kit_hook(h.get("command"), action, agent) for entry in hooks_map.get(event, []) for h in entry.get("hooks", [])) for event, action in (("SessionStart", "session"), ("Stop", "stop")))
        skill_delivery = p.get("skill_delivery", "repository")
        skill_files = all(safe(root, AGENT_DIRS[agent] + "/" + skill + "/SKILL.md").is_file() for skill in SKILLS) if skill_delivery == "repository" else None
        adapters.append({"agent": agent, "executable": executable, "skill_delivery": skill_delivery, "skill_files": skill_files, "live_loading": "NOT_VERIFIED", "hook_trust": "NOT_VERIFIED", "hooks": ("CONFIGURATION_ONLY" if configured else "NOT_CONFIGURED") if agent in {"codex", "claude"} else "NOT_IMPLEMENTED"})
    return {"status": overall(findings, []), "kit_version": VERSION, "mode": p["mode"], "python": sys.version.split()[0], "git": shutil.which("git"), "ark_on_path": shutil.which("ark"), "findings": findings, "adapters": adapters, "branch_protection": "NOT_VERIFIED", "checks_configured": len(p["checks"]), "capabilities": {"performance_protocol": 1}, "unconfirmed_command_candidates": [x for x in p.get("command_candidates", []) if not x.get("confirmed", False)], "baseline_findings": baseline_findings(root, p)}


def work_selection(root, p, changed=None, behavior=None, renames=(), consumer_changes=()):
    if changed is None:
        changed, renames = changed_diff(root)
    if behavior is None:
        behavior = [path for path in changed if is_behavior(path, p) and not excluded(path, p)]
        behavior = sorted(set(behavior) | managed_rename_paths(behavior, renames))
    candidates, catalog = [], []
    managed = set(behavior)
    documents = [path for path in changed if path not in managed and not is_behavior(path, p) and not excluded(path, p)]
    associations = p.get("change_associations", {})
    def owner(path):
        prefixes = [prefix for prefix in associations if under(path, prefix)]
        return associations[max(prefixes, key=len)] if prefixes else None
    for directory in change_directories(root, p, archived=True):
        metadata = read_json(directory / "ark.json") if (directory / "ark.json").is_file() else file_change_metadata(root, p, directory)
        relative = directory.relative_to(root).as_posix()
        active = not change_is_archived(root, p, directory)
        if active:
            catalog.append(metadata["id"])
        elif not any(under(path, relative) for path in changed):
            continue
        matched = [path for path in behavior if change_includes_path(metadata, path) and owner(path) in {None, metadata["id"]}]
        consumer_files = []
        linked = set()
        if active:
            if metadata.get("scope_source") != "repository":
                scope = [prefix for prefix in metadata["scope"] if prefix != "."]
                scoped_docs = [path for path in documents if in_scope(path, scope, metadata.get("scope_exclusions", ()))
                               and owner(path) in {None, metadata["id"]}]
                accepted_adrs = scoped_local_new_adrs(root, p, scoped_docs)
                consumer_files = scoped_docs if scoped_docs and behavior_plan(root, p, metadata["id"]).get("consumers") else accepted_adrs
            for name in ("design.md", "tasks.md"):
                wrapper = directory / name
                if wrapper.is_file():
                    source = proposal_field(wrapper.read_text(encoding="utf-8"), "Workflow-Source").strip("`")
                    if source and in_scope(source, (".",), metadata.get("scope_exclusions", ())):
                        linked.add(source)
        if (matched or consumer_files or linked.intersection(changed) or any(under(path, relative) for path in changed)
                or active and metadata["id"] in consumer_changes):
            row = {"id": metadata["id"], "path": relative, "files": matched, "scope": metadata["scope"],
                   "scope_source": metadata.get("scope_source", "declared")}
            if metadata.get("scope_exclusions"):
                row["scope_exclusions"] = metadata["scope_exclusions"]
            if consumer_files:
                row["consumer_files"] = consumer_files
            candidates.append(row)
    overlaps = {path: [item["id"] for item in candidates if path in item["files"] or path in item.get("consumer_files", [])]
                for path in behavior + documents}
    overlaps = {path: names for path, names in overlaps.items() if len(names) > 1}
    return {"candidates": candidates, "catalog": catalog, "overlaps": overlaps,
            "ambiguous": bool(overlaps), "changed_files": changed, "behavior_files": behavior}


def knowledge_navigation(root, p, changed):
    index = read_json(safe(root, p["paths"]["baseline"] + "/knowledge.json"), {"documents": {}})
    return [document for document, item in index["documents"].items()
            if item.get("state") != "obsolete" and (document in changed or item.get("decision") in changed
                                                     or any(path in changed for path in item.get("sources", {})))]


