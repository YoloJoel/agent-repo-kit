def verification_document(existing, generated):
    managed = VERIFY_START + "\n" + generated.rstrip() + "\n" + VERIFY_END
    if VERIFY_START not in existing and VERIFY_END not in existing:
        return existing + ("\n\n" if existing else "") + managed + "\n"
    if existing.count(VERIFY_START) != 1 or existing.count(VERIFY_END) != 1 or existing.index(VERIFY_END) < existing.index(VERIFY_START):
        return existing
    return existing[:existing.index(VERIFY_START)] + managed + existing[existing.index(VERIFY_END) + len(VERIFY_END):]


def verification_comparison_result(root, path):
    try:
        raw = safe(root, path).read_bytes()
        report = document_policy_json(raw)
        require_policy_schema(report)
    except (KitError, OSError, ValueError):
        return b"", {}
    return raw, report


def verification_comparison_records(root, directory, change, head):
    relative = directory.relative_to(root).as_posix()
    runs = safe(root, ".ai/runtime/runs")
    records = {}
    for folder in runs.iterdir() if runs.is_dir() else ():
        run = folder.name
        if not RUN_ID.fullmatch(run) or folder.is_symlink() or not folder.is_dir():
            continue
        raw, report = verification_comparison_result(root, f".ai/runtime/runs/{run}/result.json")
        if (report.get("run_id") != run or report.get("phase") not in VERIFICATION_PHASES
                or report.get("change") != change or report.get("source_ref") != head):
            continue
        if "change_path" in report and (report["change_path"] != relative or report.get("read_only_change") is True):
            continue  # Different Change location or a read-only verification.
        records[run] = (raw, report)
    return records


def verification_comparison_predecessors(run, report):
    previous = report.get("previous_verification_runs", [])
    if ("previous_verification_runs" in report) != ("change_path" in report):
        return None
    if (isinstance(previous, list)
            and all(isinstance(item, str) and RUN_ID.fullmatch(item) and item != run for item in previous)):
        return set(previous)
    return None


def verification_comparison_tips(records):
    edges = {run: verification_comparison_predecessors(run, report) or set() for run, (_, report) in records.items()}
    superseded = set().union(*edges.values())
    tips = set(records) - superseded
    reachable, pending = set(tips), list(tips)
    while pending:
        for previous in edges[pending.pop()] & records.keys() - reachable:
            reachable.add(previous)
            pending.append(previous)
    return tips if reachable == records.keys() else set(), superseded


def verification_document_run(root, directory, change):
    path = safe(root, (directory / "verify-report.md").relative_to(root).as_posix())
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    if VERIFY_START not in text and VERIFY_END not in text:
        return None
    _, _, tail = text.partition(VERIFY_START)
    block, _, _ = tail.partition(VERIFY_END)
    runs = re.findall(rf"(?m)^Run: ({RUN_ID.pattern})$", block)
    links = re.findall(rf"(?m)^Runtime evidence: `\.ai/runtime/runs/({RUN_ID.pattern})/result\.json`\.", block)
    if (text.count(VERIFY_START) != 1 or text.count(VERIFY_END) != 1
            or f"# Verification: {change}" not in block.splitlines() or len(runs) != 1 or runs != links):
        raise KitError(f"The managed verification document has an invalid run identity for {change}.")
    return runs[0]


def current_verification_comparison(root, directory, change, head):
    """Rejoin current verification projections with the surviving original receipts."""
    records = verification_comparison_records(root, directory, change, head)
    relative = (directory / "verification.json").relative_to(root).as_posix()
    mirror_bytes, mirror = verification_comparison_result(root, relative)
    mirror_run = mirror.get("run_id") if mirror.get("source_ref") == head and mirror.get("change") == change else None
    document_run = verification_document_run(root, directory, change)
    if not records and not (mirror_run and document_run and mirror_run != document_run):
        return {}
    tips, superseded = verification_comparison_tips(records)
    if len(tips) == 1:
        run, = tips
        raw, report = records[run]
        previously_seen = records.keys() | superseded
        # The raw receipt orders attempts. A surviving publication projection must
        # still identify its current tip, and an unknown competing reference blocks it.
        if (verification_comparison_predecessors(run, report) is not None
                and (mirror_bytes == raw or document_run == run)
                and all(reference is None or isinstance(reference, str) and reference in previously_seen
                        for reference in (mirror_run, document_run))):
            return report
    raise KitError(f"Cannot establish the latest verification receipt for {change}. Verify the Change again with the intended --base.")
