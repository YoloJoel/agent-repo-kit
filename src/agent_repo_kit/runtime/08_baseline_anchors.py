# Ready evidence and independently corroborated original Git revisions.


def read_change_baseline_anchor(root, directory):
    anchor = read_json(directory / "baseline-anchor.json", {})
    snapshot = safe(root, anchor["snapshot"]) if anchor.get("snapshot") else None
    record = read_json(snapshot, {}) if snapshot and snapshot.is_file() else {}
    return anchor, snapshot, record


def accepted_anchor_sources(metadata, record):
    original = record.get("source_files")
    if isinstance(original, dict):
        # Older anchors can include paths now recognized as excluded.
        return {path: sha for path, sha in original.items()
                if change_includes_path(metadata, path) and not initializer_only_input(path, sha)}
    return None


def applicable_baseline_anchor(metadata, signature, anchor, raw, record):
    exclusions = metadata.get("scope_exclusions", [])
    passed = {item["name"] for item in record.get("checks", []) if item["status"] == "PASS"}
    return (anchor.get("scope") == metadata["scope"] and anchor.get("signature") == signature["sha256"]
            and anchor.get("scope_exclusions", exclusions) == exclusions
            and record.get("scope_exclusions", exclusions) == exclusions
            and raw and raw.is_file() and digest(raw.read_bytes()) == anchor.get("snapshot_sha256")
            and record.get("status") == "PASS" and record.get("source_ref") == anchor.get("source_ref")
            and record.get("change", metadata["id"]) == metadata["id"]
            and record.get("run_id", anchor.get("run_id")) == anchor.get("run_id")
            and record.get("fingerprint") == anchor.get("ready_fingerprint")
            and passed.issuperset(signature["before_checks"]))


def ready_result_path(snapshot):
    return snapshot.with_suffix(".ready.json")


def baseline_anchor_witness(root, metadata, evidence):
    """Validate the same durable ready outcome before and after Git publication."""
    anchor, snapshot, record = evidence
    sha = anchor.get("snapshot_sha256")
    if snapshot is None or not snapshot.is_file() or digest(snapshot.read_bytes()) != sha:
        return False
    relative = ready_result_path(snapshot).relative_to(root).as_posix()
    try:
        report = read_json(safe(root, relative), {})
    except KitError:
        return False
    return (isinstance(report, dict) and record.get("ready_evidence_schema") == 1
            and report.get("phase") == "ready" and report.get("status") == "PASS"
            and report.get("change") == metadata["id"]
            and report.get("run_id") == anchor.get("run_id")
            and report.get("fingerprint") == record.get("fingerprint")
            and report.get("baseline_snapshot_sha256") == sha
            and "baseline_origin_ref" in report and report["baseline_origin_ref"] == anchor.get("source_ref"))


def change_baseline_origin(root, p, directory, metadata, comparison=None, latest=None, evidence=None):
    """Resolve a ready anchor against the accepted sources and Git ancestry."""
    anchor, snapshot, record = evidence or read_change_baseline_anchor(root, directory)
    ref = anchor.get("source_ref")
    if not (isinstance(ref, str) and re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", ref)
            and record.get("status") == "PASS" and record.get("source_ref") == ref
            and snapshot and snapshot.is_file() and digest(snapshot.read_bytes()) == anchor.get("snapshot_sha256")
            and git(root, "merge-base", "--is-ancestor", ref, "HEAD", optional=True) is not None
            and baseline_anchor_witness(root, metadata, (anchor, snapshot, record))):
        return None, False

    at_source = committed_accepted_sources(root, p, metadata, ref)
    accepted = (at_source if change_is_archived(root, p, directory) else
                latest if latest is not None else latest_accepted_sources(root, p, metadata))
    conflict = (original_conflicts(root, p, metadata, ref, at_source)
                or original_conflicts(root, p, metadata, ref, accepted))
    on_lineage = not comparison or git(root, "merge-base", "--is-ancestor", comparison, ref, optional=True) is not None
    source_files = record.get("source_files")
    if not conflict and on_lineage and (record.get("comparison_ref") == ref or implicit_original_supported(
            root, p, metadata, ref, accepted, comparison, source_files if isinstance(source_files, dict) else None)):
        return ref, False
    return None, conflict
