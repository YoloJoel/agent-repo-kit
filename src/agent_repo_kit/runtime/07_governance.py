# Shared provenance for current contracts and accepted decisions.


def governance_source(root):
    shallow = git(root, "rev-parse", "--is-shallow-repository", optional=True)
    return "local" if shallow is None else "shallow" if shallow.strip() == b"true" else "git"


def sealed_governance(record):
    return {"record": record, "sha256": digest(dump(record).encode())}


def local_governance(root):
    ledger = read_json(safe(root, ".ai/established.json"), {})
    receipt = ledger.get("governance", {})
    record = receipt.get("record", {})
    if (record.get("schema_version") != 1 or not isinstance(record.get("adrs"), dict)
            or not isinstance(record.get("agreements"), dict)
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


def local_verification_paths(root, p, change=None):
    current = {path: item["sha256"] for path, item in inventory_files(root, p).items()}
    known = local_governance(root) or {}
    # Preserve the existing inventory fallback when the project has no performance governance.
    if not (known.get("agreements") or performance_registry(root, p)):
        return sorted(current)
    ledger = read_json(safe(root, ".ai/established.json"), {}).get("files", {})
    if not ledger and not known:
        return []  # No original inventory can establish a real difference.
    if not known:
        # The behavior ledger has never tracked test files. Missing governance evidence
        # must remain a governance gap, independent of unchanged test fixtures.
        current = {path: sha for path, sha in current.items() if path in ledger
                   or is_behavior(path, p) and not any(under(path, prefix) for prefix in p["test_paths"])}
    active = ({change} if change else {entry.name for entry in change_directories(root, p)})
    before = dict(known.get("files", {}))
    for path, record in ledger.items():
        original = ledger_before_change(record, record["change"]) if record.get("change") in active else record
        before[path] = original.get("sha256") if original else None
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


def persist_local_governance(root, p, directory, metadata, report):
    """Advance only verified declarations and verified, synchronized archive targets."""
    if governance_source(root) != "local":
        return
    known = local_governance(root)
    if known is None:
        return
    paths = delivery_adr_paths(root, p, directory, metadata, ())
    for relative in paths - known["adrs"].keys():
        if under(relative, p["paths"]["adr"]) and relative.endswith(".md"):
            path = safe(root, relative)
            if path.is_file() and (identity := accepted_adr_identity(path.read_bytes())):
                known["adrs"][relative] = identity
    if directory.parent.name == "archive":
        published = performance_catalog(root, p)
        explicit = planned_performance(root, p, directory, metadata["id"])
        for row in report.get("performance", {}).get("contracts", []):
            identity = row["id"]
            if identity in explicit and identity in published and explicit[identity][1][2] == published[identity][2]:
                candidate = stored_performance_entry(root, published[identity])
                previous = known["agreements"].get(identity)
                if not previous or any(previous.get(key) != value for key, value in candidate.items()):
                    record = {key: previous[key] for key in candidate} if previous else None
                    known["agreements"][identity] = {**candidate, "change": metadata["id"], "previous": record}
    path = safe(root, ".ai/established.json")
    ledger = read_json(path)
    updated = sealed_governance(known)
    if ledger.get("governance") != updated:
        ledger["governance"] = updated
        atomic(path, dump(ledger))
