# Shared provenance for current contracts and accepted decisions.


def governance_source(root):
    shallow = git(root, "rev-parse", "--is-shallow-repository", optional=True)
    return "local" if shallow is None else "shallow" if shallow.strip() == b"true" else "git"


def sealed_governance(record):
    return {"record": record, "sha256": digest(dump(record).encode())}


def local_governance(root):
    ledger = read_json(safe(root, ".ai/established.json"), {})
    receipt = ledger.get("governance", {})
    record = receipt.get("record") if isinstance(receipt, dict) else None
    if (not isinstance(record, dict) or record.get("schema_version") != 1
            or any(not isinstance(record.get(key), dict) for key in ("adrs", "agreements", "files"))
            or receipt.get("sha256") != digest(dump(record).encode())):
        return None
    return record


def accepted_adr_identity(content):
    text = content.decode("utf-8")
    return digest(adr_body(text).encode()) if (adr_status(text) or (None,))[0] == "Accepted" else None


def local_governance_capture(root, p):
    """Called only during an original installation, before writing the established ledger."""
    agreements = {key: stored_performance_entry(root, row) for key, row in performance_catalog(root, p, tolerate_incomplete=True, complete=True).items()}
    adrs = {}
    for path in sorted(safe(root, p["paths"]["adr"]).rglob("*.md")):
        relative = path.relative_to(root).as_posix()
        identity = accepted_adr_identity(safe(root, relative).read_bytes())
        if identity:
            adrs[relative] = identity
    files = {path: value["sha256"] for path, value in inventory_files(root, p).items()}
    return sealed_governance({"schema_version": 1, "agreements": agreements, "adrs": adrs, "files": files})


def local_performance_governed(root, p):
    known = local_governance(root) or {}
    return bool(known.get("agreements") or performance_registry(root, p) or active_performance_paths(root, p, ()))


def local_governed_verification(root, p):
    return bool(local_performance_governed(root, p) or stored_consumer_acceptances(root)
                or next(active_consumer_changes(root, p), None))


def local_file_record(value):
    return value if isinstance(value, dict) else {"sha256": value}


def local_verification_delta(root, p, change=None, *, current=None):
    """Return a proven full delta, including Markdown, or None when the origin is unavailable."""
    known = local_governance(root)
    if known is None:
        return None
    if current is None:
        current = {path: item["sha256"] for path, item in inventory_files(root, p).items()}
    baseline = {path: local_file_record(value) for path, value in known["files"].items()}
    legacy = read_json(safe(root, ".ai/established.json"), {}).get("files", {})
    # Earlier ledgers advanced only behavior files. Preserve those accepted inputs
    # until the corresponding path has an accepted full-inventory receipt.
    baseline.update({path: entry for path, entry in legacy.items() if not baseline.get(path, {}).get("change")})
    active = ({change} if change else {entry.name for entry in change_directories(root, p)})
    before = {path: (record.get("previous") or {}).get("sha256") if record.get("change") in active else record.get("sha256")
              for path, record in baseline.items()}
    return {path: current.get(path) for path in sorted(before.keys() | current.keys()) if before.get(path) != current.get(path)}


def local_verification_paths(root, p, change=None):
    current = {path: item["sha256"] for path, item in inventory_files(root, p).items()}
    if not local_governed_verification(root, p):
        return sorted(current)
    delta = local_verification_delta(root, p, change, current=current)
    if delta is not None:
        return list(delta)
    ledger = read_json(safe(root, ".ai/established.json"), {}).get("files", {})
    if not ledger:
        return []  # No original inventory can establish a real difference.
    current = {path: sha for path, sha in current.items() if path in ledger
               or is_behavior(path, p) and not any(under(path, prefix) for prefix in p["test_paths"])}
    active = ({change} if change else {entry.name for entry in change_directories(root, p)})
    before = {path: (record.get("previous") or {}).get("sha256") if record.get("change") in active else record.get("sha256")
              for path, record in ledger.items()}
    return sorted(path for path in before.keys() | current.keys() if before.get(path) != current.get(path))


def git_file(root, ref, relative):
    return git(root, "show", f"{ref}:{relative}", optional=True)


def accepted_adr_body(root, ref, relative):
    """Find the first recorded Accepted content on this lineage, independent of ready."""
    revisions = git(root, "log", "--first-parent", "--reverse", "--format=%H", ref, "--", relative, optional=True)
    for revision in (revisions or b"").decode().splitlines():
        raw = git_file(root, revision, relative)
        prior = raw.decode("utf-8") if raw is not None else ""
        if (adr_status(prior) or (None,))[0] == "Accepted":
            return prior
    return None


def accepted_adr_findings(root, p, paths, ref="HEAD", *, candidate_ref=None):
    findings = []
    local = governance_source(root) == "local"
    snapshot = local_governance(root) if local else None
    known = snapshot["adrs"] if snapshot else {}
    observed = set(paths) | known.keys()
    if local and snapshot is None:
        observed.update(path.relative_to(root).as_posix() for path in safe(root, p["paths"]["adr"]).rglob("*.md"))
    for relative in sorted(observed):
        if relative not in known and (not under(relative, p["paths"]["adr"]) or not relative.endswith(".md")):
            continue
        path = safe(root, relative)
        raw = git_file(root, candidate_ref, relative) if candidate_ref else (path.read_bytes() if path.is_file() else None)
        current = raw.decode("utf-8") if raw is not None else ""
        status = adr_status(current)
        if local:
            prior = known.get(relative)
            if snapshot is None and status and re.fullmatch(r"Accepted|Superseded\b.*", status[0]):
                findings.append({"status": "PENDING", "code": "accepted-adr-origin", "path": relative,
                                 "message": f"Restore the original local governance receipt to verify Accepted ADR identity: {relative}"})
        else:
            original = accepted_adr_body(root, ref, relative)
            prior = digest(adr_body(original).encode()) if original is not None else None
        if prior is None:
            continue
        if not status or not re.fullmatch(r"Accepted|Superseded\b.*", status[0]):
            findings.append({"status": "FAIL", "code": "accepted-adr-status", "path": relative,
                             "message": f"Accepted decision can only remain Accepted or name a superseding decision: {relative}"})
        if prior != digest(adr_body(current).encode()):
            findings.append({"status": "FAIL", "code": "accepted-adr", "path": relative,
                             "message": f"Accepted ADR body changed; preserve it and add a superseding decision: {relative}"})
    return findings


def scoped_local_new_adrs(root, p, paths):
    candidates = [relative for relative in paths if under(relative, p["paths"]["adr"]) and relative.endswith(".md")]
    if not candidates or governance_source(root) != "local":
        return []
    known = local_governance(root)
    return [relative for relative in candidates if known and relative not in known["adrs"]
            and (path := safe(root, relative)).is_file() and accepted_adr_identity(path.read_bytes())]


def delivery_adr_paths(root, p, directory, metadata, paths):
    """Use actual committed paths and referenced decisions even with a later behavior anchor."""
    boundary = change_history_ref(root, p, directory, metadata["id"])
    if boundary:
        paths = set(paths) | set(changed_files(root, comparison=boundary))
    proposal_path = directory / "proposal.md"
    proposal = proposal_path.read_text(encoding="utf-8") if proposal_path.is_file() else ""
    reference = proposal_field(proposal, "ADR").strip("`")
    decisions = {item["decision"] for item in performance_plan(behavior_plan(root, p, metadata["id"])) if item.get("decision")}
    if reference:
        decisions.add(reference)
    return set(paths) | decisions


def change_adr_findings(root, p, directory, metadata, paths):
    return accepted_adr_findings(root, p, delivery_adr_paths(root, p, directory, metadata, paths))


def local_agreement_origin(entry):
    return {"path": entry["path"], "sha256": entry["sha256"], "change": entry.get("change")} if entry else None


def local_archive_proof(known, change, identity, candidate):
    incumbent = known["agreements"].get(identity)
    origin = local_agreement_origin(incumbent)
    target, sha = candidate[0], candidate[2]
    if origin == {"path": target, "sha256": sha, "change": change}:
        return "replay"
    approval = known.get("pending_archives", {}).get(change, {}).get(identity)
    if approval == {"origin": origin, "sha256": sha}:
        return "publish"
    return None


def local_accepted_file(sha, change, original):
    previous = {key: original[key] for key in ("sha256", "change") if key in original} if original else None
    return {"sha256": sha, "change": change, "previous": previous}


def publish_local_contract_file(root, p, known, established, change, record):
    relative = safe(root, record["path"]).relative_to(root).as_posix()
    if excluded(relative, p):
        return
    files = known["files"]
    former = local_file_record(files[relative]) if relative in files else {}
    if not former.get("change"):
        former = established.get(relative, former)
    accepted = local_accepted_file(record["sha256"], change, ledger_before_change(former, change))
    files[relative] = accepted
    if scoped_behavior_input(relative, p, (relative,)):
        established[relative] = accepted


def publish_local_performance(root, p, directory, change, report, known, established):
    rows = report.get("performance", {}).get("contracts", [])
    if not rows:
        return
    explicit = planned_performance(root, p, directory, change)
    if directory.parent.name != "archive":
        pending = {row["id"]: {"origin": local_agreement_origin(known["agreements"].get(row["id"])),
                               "sha256": explicit[row["id"]][1][2]}
                   for row in rows if row["id"] in explicit}
        if pending:
            known.setdefault("pending_archives", {})[change] = pending
        return
    published = performance_catalog(root, p)
    for row in rows:
        identity = row["id"]
        target = published.get(identity)
        if (identity in explicit and target and explicit[identity][1][2] == target[2]
                and local_archive_proof(known, change, identity, target) == "publish"):
            previous = known["agreements"].get(identity)
            record = stored_performance_entry(root, target)
            if previous is None or any(previous[key] != record[key] for key in ("path", "sha256")):
                prior = {key: previous[key] for key in record} if previous else None
                known["agreements"][identity] = {**record, "change": change, "previous": prior}
                publish_local_contract_file(root, p, known, established, change, record)
            del known["pending_archives"][change][identity]
            if not known["pending_archives"][change]:
                del known["pending_archives"][change]


def publish_local_files(root, p, directory, metadata, verified_delta, known, ledger):
    change = metadata["id"]
    admitted = {path for path in verified_delta if change_includes_path(metadata, path)}
    files = known["files"]
    # Also publish a verified reversion to the original within this same Change.
    reverified = {path for path, value in files.items()
                  if local_file_record(value).get("change") == change and change_includes_path(metadata, path)}
    for relative in sorted(admitted | reverified):
        former = local_file_record(files.get(relative))
        legacy = ledger["files"].get(relative, {})
        original = (legacy.get("previous") if not former.get("change") and legacy.get("change") == change
                    else ledger_before_change(former, change))
        sha = verified_delta.get(relative, original.get("sha256") if original else None)
        files[relative] = local_accepted_file(sha, change, original)
    paths = delivery_adr_paths(root, p, directory, metadata, admitted)
    for relative in paths - known["adrs"].keys():
        if under(relative, p["paths"]["adr"]) and relative.endswith(".md"):
            path = safe(root, relative)
            if path.is_file() and (identity := accepted_adr_identity(path.read_bytes())):
                known["adrs"][relative] = identity


def publish_established_behavior(root, p, directory, metadata, original_ref, files):
    change = metadata["id"]
    scope, exclusions = metadata["scope"], metadata.get("scope_exclusions", [])
    _, _, anchored = read_change_baseline_anchor(root, directory)
    original = established_behavior(root, p, metadata, change, original_ref, anchored_sources=anchored.get("source_files"))
    current = scoped_sources(root, p, scope, exclusions)
    active = {name for name, item in scoped_ledger_entries(p, scope, files, exclusions).items() if item.get("sha256")}
    for relative in original.keys() | current.keys() | active:
        prior = ledger_before_change(files.get(relative, {}), change)
        previous = {"sha256": original[relative]} if relative in original else None
        if prior and prior.get("change") and prior.get("sha256") == original.get(relative):
            previous = {"sha256": prior["sha256"], "change": prior["change"]}
        files[relative] = {"sha256": current.get(relative), "change": change, "previous": previous}


def publish_consumer_inputs(root, p, metadata, ledger, changed, scopes):
    change = metadata["id"]
    files = ledger.get("consumer_inputs", {})
    affected = {path for path in registered_consumer_paths(changed, scopes) if change_includes_path(metadata, path)}
    reviewed = {path for path, entry in files.items() if entry.get("change") == change}
    relevant = scoped_runtime_inventory(metadata, scopes) | affected | reviewed
    if not relevant:
        return {}
    accepted = stored_consumer_acceptances(root)
    _, verified = continuity_global_findings(root, p, (), accepted)
    historical = {}
    prior, covered = consumer_runtime_authority(root, p, change, relevant, accepted, verified, published=historical)
    original = known_consumer_input_hashes(affected, prior, covered)
    unknown = {path for path, entry in prior.items() if entry is None and change_includes_path(metadata, path)}
    if missing := (affected - original.keys()) | unknown:
        raise KitError(f"The accepted runtime input records have unverified provenance: {sorted(missing)}")
    expected = {}
    for path in affected:
        sha = file_identity(root, path)
        if sha != original[path]:
            expected[path] = local_accepted_file(sha, change, prior.get(path))
    in_scope_records = {path for path in registered_consumer_paths(files.keys() | historical.keys(), relevant)
                        if change_includes_path(metadata, path)}
    for path in in_scope_records | reviewed | expected.keys():
        # Restore an immutable accepted record when this draft reverts or withdraws a path.
        record = expected.get(path, historical.get(path))
        if record is None:
            files.pop(path, None)
        else:
            files[path] = record
    if files:
        ledger["consumer_inputs"] = files
    else:
        ledger.pop("consumer_inputs", None)
    return expected


def require_published_consumer_inputs(root, p, metadata, changed, scopes):
    ledger = read_json(safe(root, ".ai/established.json"), {})
    previous = ledger.get("consumer_inputs", {}).copy()
    expected = publish_consumer_inputs(root, p, metadata, ledger, changed, scopes)
    if previous != ledger.get("consumer_inputs", {}):
        raise KitError("The verified runtime input records are incomplete or stale; rerun delivery before closing the Change")
    return expected


def persist_consumer_runtime(directory, metadata, result, inputs, scope_binding):
    path = directory / CONSUMER_RUNTIME_RECEIPT
    if inputs:
        record = {"schema_version": 1, "change": metadata["id"], "inputs": inputs, "run_id": result["run_id"],
                  "fingerprint": result["fingerprint"], "scope": runtime_scope_identity(metadata),
                  "proposal_sha256": digest((directory / "proposal.md").read_bytes())}
        if scope_binding:
            record["scope_acceptance_sha256"] = scope_binding
        atomic(path, dump(sealed_governance(record)))
    elif path.is_file():
        path.unlink()  # A reversion before archiving cannot leave an earlier provisional acceptance.


def publish_delivery(root, p, directory, metadata, report, original_ref, local_delta, changed=(), consumer_scopes=()):
    """Publish current acceptance only for active work or proved native synchronization."""
    local = governance_source(root) == "local"
    archived_replay = local and directory.parent.name == "archive"
    ledger_path = safe(root, ".ai/established.json")
    ledger = read_json(ledger_path, {"files": {}})
    original = dump(ledger)
    known = local_governance(root) if local and local_delta is not None else None
    if not archived_replay and metadata["kind"] != "docs":
        publish_established_behavior(root, p, directory, metadata, original_ref, ledger["files"])
    if known is not None:
        if not archived_replay:
            publish_local_files(root, p, directory, metadata, local_delta, known, ledger)
        publish_local_performance(root, p, directory, metadata["id"], report, known, ledger["files"])
        ledger["governance"] = sealed_governance(known)
    inputs = {}
    if directory.parent.name != "archive":
        inputs = publish_consumer_inputs(root, p, metadata, ledger, changed, consumer_scopes)
    if dump(ledger) != original:
        atomic(ledger_path, dump(ledger))
    return inputs
