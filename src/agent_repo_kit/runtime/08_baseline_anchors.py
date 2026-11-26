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


def ready_report_witnesses_anchor(root, metadata, anchor, record, report):
    if (report.get("change") != metadata["id"] or report.get("run_id") != anchor.get("run_id")
            or report.get("phase") != "ready" or report.get("status") != "PASS"
            or report.get("fingerprint") != record["fingerprint"]):
        return False
    if "baseline_snapshot_sha256" in report:
        return report["baseline_snapshot_sha256"] == anchor["snapshot_sha256"]
    head, base = report.get("source_ref"), report.get("base")
    source = git(root, "merge-base", base, head, optional=True) if base and head else None
    return (source.decode().strip() if source else head) == anchor.get("source_ref")


def baseline_anchor_witness(root, p, directory, metadata, evidence):
    anchor, snapshot, record = evidence
    run = anchor.get("run_id")
    if isinstance(run, str) and re.fullmatch(r"[0-9]{8}T[0-9]{6}-[a-f0-9]{8}", run):
        report = read_json(safe(root, f".ai/runtime/runs/{run}/result.json"), {})
        if report:
            return ready_report_witnesses_anchor(root, metadata, anchor, record, report)
    relative = snapshot.relative_to(root).as_posix()
    published = first_recorded_ref(root, relative)
    if not published or git_file(root, published, relative) != snapshot.read_bytes():
        return False
    anchor_path = directory / "baseline-anchor.json"
    paths = {anchor_path.relative_to(root).as_posix(),
             f"{p['paths']['changes']}/{metadata['id']}/baseline-anchor.json"}
    for path in paths:
        if git_file(root, published, path) != anchor_path.read_bytes():
            continue
        # Keep a jointly published original usable in a fresh checkout. An
        # already published anchor needs a matching ready run to be replaced.
        if first_recorded_ref(root, path) == published:
            return True
        raw = git_file(root, published, str(PurePosixPath(path).with_name("verification.json")))
        if raw and ready_report_witnesses_anchor(root, metadata, anchor, record, json.loads(raw)):
            return True
    return False


def change_baseline_origin(root, p, directory, metadata, comparison=None, latest=None, evidence=None):
    """Resolve a ready anchor against the accepted sources and Git ancestry."""
    anchor, snapshot, record = evidence or read_change_baseline_anchor(root, directory)
    ref = anchor.get("source_ref")
    if not (isinstance(ref, str) and re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", ref)
            and record.get("status") == "PASS" and record.get("source_ref") == ref
            and snapshot and snapshot.is_file() and digest(snapshot.read_bytes()) == anchor.get("snapshot_sha256")
            and git(root, "merge-base", "--is-ancestor", ref, "HEAD", optional=True) is not None):
        return None, False

    relative = snapshot.relative_to(root).as_posix()
    published = first_recorded_ref(root, relative)
    stored = git_file(root, published, relative) if published else None
    published_evidence = (stored is not None and digest(stored) == anchor["snapshot_sha256"]
                          and git(root, "merge-base", "--is-ancestor", ref, published, optional=True) is not None)
    if published_evidence:
        accepted = committed_accepted_sources(root, p, metadata, published)
    else:
        accepted = latest if latest is not None else latest_accepted_sources(root, p, metadata)
    # A tracked snapshot can predate later work. Check the accepted sources at
    # the relevant publication and the sources recorded at the claimed origin.
    at_source = committed_accepted_sources(root, p, metadata, ref)
    conflict = (original_conflicts(root, p, metadata, ref, at_source)
                or original_conflicts(root, p, metadata, ref, accepted))
    on_lineage = not comparison or git(root, "merge-base", "--is-ancestor", comparison, ref, optional=True) is not None
    source_files = record.get("source_files")
    if not conflict and on_lineage and (record.get("comparison_ref") == ref or implicit_original_supported(
            root, p, metadata, ref, accepted, comparison, source_files if isinstance(source_files, dict) else None)):
        return ref, False
    return None, conflict
