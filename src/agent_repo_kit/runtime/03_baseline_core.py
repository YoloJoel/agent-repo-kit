def baseline_inventory(root, p):
    path = p["paths"]["baseline"] + "/coverage.json"
    old = read_json(safe(root, path), {"files": {}})
    files = inventory_files(root, p)
    reviewed = {}
    for relative, details in files.items():
        if not any(under(relative, prefix) for prefix in p.get("source_paths", ["."])):
            continue
        previous = old.get("files", {}).get(relative, {})
        state = previous.get("status", "unreviewed") if previous.get("sha256") == details["sha256"] else ("stale" if previous else "unreviewed")
        reviewed[relative] = {**details, "status": state, "document": previous.get("document"), "document_sha256": previous.get("document_sha256"), "reviewer": previous.get("reviewer"), "reviewed_at": previous.get("reviewed_at"), "level": previous.get("level"), "module": relative.split("/")[0] if "/" in relative else "root"}
    source = git(root, "rev-parse", "HEAD", optional=True)
    coverage = {"schema_version": 1, "source_ref": source.decode().strip() if source else None, "source_fingerprint": digest(dump(files).encode()), "files": reviewed, "removed": sorted(set(old.get("files", {})) - set(reviewed))}
    snapshot = evidence_root(p) + "/inventory-" + coverage["source_fingerprint"][:16] + ".json"
    writes = {path: dump(coverage)}
    if not safe(root, snapshot).exists():
        writes[snapshot] = dump(coverage)
    transact(root, writes)
    return {"status": "PENDING", "files": len(reviewed), "reviewed": sum(x["status"] == "reviewed" for x in reviewed.values()), "coverage": path, "meaning": "Inventory is evidence navigation, not semantic approval."}


def source_line_count(content):
    try:
        return len(physical_source_lines(content.decode("utf-8"))) if b"\0" not in content else 0
    except UnicodeError:
        return 0


def source_reference_valid(text, relative, content, lines=None):
    text = html.unescape(text)
    if lines is None:
        lines = source_line_count(content)
    if not lines:
        return bool(re.search(r"(?<![\w./-])" + re.escape(relative + "@sha256:" + digest(content)) + r"(?![a-f0-9])", text))
    refs = re.findall(r"(?<![\w./-])" + re.escape(relative) + r":L(\d+)(?:-L?(\d+))?\b", text)
    return bool(refs) and all(1 <= int(a) <= int(b or a) <= lines for a, b in refs)


def baseline_review(root, p, document, files, reviewer):
    if not isinstance(reviewer, str) or not reviewer.strip() or not files:
        raise KitError("Module review needs a reviewer identity and actual source scope")
    path = safe(root, document)
    if not path.is_file():
        raise KitError("Write the module explanation before recording a review.")
    text = path.read_text(encoding="utf-8")
    if FILL in text or not knowledge_sections_present(p, "module", text):
        raise KitError("Module explanation must fill the module template: Purpose, Flow, State and failure, Evidence, Gaps.")
    coverage_path = safe(root, p["paths"]["baseline"] + "/coverage.json")
    coverage_before = coverage_path.read_bytes()
    coverage = read_json(coverage_path)
    for relative in files:
        source = safe(root, relative)
        if (relative not in coverage["files"] or not source.is_file() or excluded(relative, p)
                or not any(under(relative, prefix) for prefix in p.get("source_paths", ["."]))):
            raise KitError(f"File is not in the current inventory: {relative}")
        if digest(source.read_bytes()) != coverage["files"][relative]["sha256"]:
            raise KitError(f"Inventory is stale for {relative}; refresh it first.")
        if not source_reference_valid(text, relative, source.read_bytes()):
            raise KitError(f"Provide valid file:L1-LN evidence for {relative}; empty/binary inputs use file@sha256:<actual digest>")
    # Publish the knowledge receipt (and its navigation) before advancing coverage.
    # A later coverage publication failure cannot create an unbacked reviewed row.
    raw_document = path.read_bytes()
    document_sha = digest(raw_document)
    normalized_sha = digest(raw_document.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n").encode("utf-8"))
    expected_sources = {relative: coverage["files"][relative]["sha256"] for relative in files}
    knowledge = knowledge_record(root, p, "module", document, files, reviewer)
    # A retry may have retained an identical knowledge receipt after a failed
    # index publication. Refresh any outstanding navigation before coverage.
    if not knowledge.get("navigation_refreshed") and baseline_index_findings(root, p):
        baseline_index_refresh(root, p)
    receipt = read_json(safe(root, p["paths"]["baseline"] + "/knowledge.json"))["documents"].get(document, {})
    if (receipt.get("document_sha256") != document_sha or receipt.get("sources") != expected_sources
            or receipt.get("reviewer") != reviewer or receipt.get("kind") != "module"):
        raise KitError("Module review inputs changed; recheck knowledge evidence before advancing coverage")
    targets = {(relative, source_sha, document, document_sha, reviewer) for relative, source_sha in expected_sources.items()}
    if verified_module_review_receipts(root, p, targets, {document: (document_sha, normalized_sha)}) != targets:
        raise KitError("Missing or invalid immutable module review receipt; preserve historical evidence and reconcile it before advancing coverage")
    for relative in files:
        coverage["files"][relative].update(status="reviewed", document=document, document_sha256=document_sha, reviewer=reviewer, level="static", reviewed_at=now())
    atomic(coverage_path, dump(coverage), expected=coverage_before)
    return {"status": "PASS", "meaning": "Static review declaration recorded; semantic correctness still requires review and behavioral verification.", "files": files}


def knowledge_sections_present(p, kind, text):
    aliases = {
        "module": {"purpose": ["## Purpose", "## 职责", "## 模块职责"], "flow": ["## Flow", "## 流程", "## 业务流程", "## 处理流程"], "state": ["## State and failure", "## 状态与异常"], "evidence": ["## Evidence", "## 证据", "## 源码证据"], "gaps": ["## Gaps", "## 缺口", "## 未核实项"]},
        "contract": {"evidence": ["## Source version and evidence", "## 来源与证据"], "interface": ["## Inputs and outputs", "## 输入与输出"], "failure": ["## Timing and failure", "## 时序与异常"], "promotion": ["## Compatibility and promotion", "## 兼容与晋升"]},
        "cases": {"scope": ["## Scope and source", "## 范围与来源"], "cases": ["## Cases", "## 用例"]},
    }
    if kind not in aliases:
        return False
    mapped = p.get("knowledge_sections", {}).get(kind, {})
    return all(any(heading in text for heading in ([mapped[role]] if role in mapped else names)) for role, names in aliases[kind].items())


def knowledge_record(root, p, kind, document, files, reviewer):
    """Record an explained artifact with immutable source/document snapshots, not approval."""
    if not reviewer.strip() or not files:
        raise KitError("Knowledge needs a reviewer identity and actual source scope")
    headings = {
        "module": ("## Purpose", "## Flow", "## State and failure", "## Evidence", "## Gaps"),
        "contract": ("## Source version and evidence", "## Inputs and outputs", "## Timing and failure", "## Compatibility and promotion"),
        "cases": ("## Scope and source", "## Cases"),
    }
    if kind not in headings:
        raise KitError("Knowledge kind must be module, contract or cases")
    path = safe(root, document)
    text = path.read_text(encoding="utf-8")
    if FILL in text or not knowledge_sections_present(p, kind, text):
        raise KitError(f"Fill the {kind} explanation before recording it")
    sources = {}
    for relative in files:
        source = safe(root, relative)
        if not source.is_file() or excluded(relative, p):
            raise KitError(f"Knowledge source is absent or excluded: {relative}")
        if not source_reference_valid(text, relative, source.read_bytes()):
            raise KitError(f"Provide valid source evidence for {relative}; empty/binary inputs use file@sha256:<actual digest>")
        sources[relative] = digest(source.read_bytes())
    cases = []
    if kind == "cases":
        for line in text.splitlines():
            cells = [cell.strip() for cell in line.strip().strip('|').split('|')]
            if line.startswith('|') and len(cells) >= 6 and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]*", cells[0]) and any(x.isdigit() for x in cells[0]):
                if any(not cell for cell in cells[:6]):
                    raise KitError("Each behavior case needs preconditions, input, expected result, evidence and verification")
                cases.append(cells[0])
        if not cases or len(cases) != len(set(cases)):
            raise KitError("Behavior cases need actual, uniquely identified scenarios")
    base = p["paths"]["baseline"]
    index_path = safe(root, base + "/knowledge.json")
    index = read_json(index_path, {"schema_version": 1, "documents": {}})
    record = {"kind": kind, "document": document, "document_sha256": digest(path.read_bytes()), "sources": sources,
              "reviewer": reviewer, "level": "static-declared", "state": "reviewed", "cases": cases, "promoted_to": []}
    identity = digest(dump(record).encode())
    snapshot = evidence_root(p) + "/reviews/" + identity
    record.update(snapshot=snapshot, source_ref=(git(root, "rev-parse", "HEAD", optional=True) or b"").decode().strip() or None)
    previous = index["documents"].get(document)
    if previous and previous.get("snapshot") == snapshot:
        return {"status": "PASS", "meaning": "Unchanged static declaration retained", "document": document, "snapshot": snapshot, "navigation_refreshed": False}
    index["documents"][document] = record
    writes = {base + "/knowledge.json": dump(index)}
    if not safe(root, snapshot + "/record.json").exists():
        writes[snapshot + "/record.json"] = dump(record)
        writes[snapshot + "/document.md"] = text
    transact(root, writes)
    baseline_index_refresh(root, p)
    return {"status": "PASS", "meaning": "Static declaration recorded; case execution and semantic review are separate", "document": document, "snapshot": snapshot, "navigation_refreshed": True}


def knowledge_status(root, p, scope=None, scope_exclusions=()):
    index = read_json(fingerprint_file(root, p["paths"]["baseline"] + "/knowledge.json"), {"documents": {}})
    documents = []
    for name, item in index["documents"].items():
        if scope and not any(path and in_scope(path, scope, scope_exclusions)
                             for path in [name, item.get("decision"), *item["sources"]]):
            continue
        stale = []
        if item.get("state") != "obsolete":
            evidence = {name: item["document_sha256"], **item["sources"]}
            if item.get("decision"):
                evidence[item["decision"]] = item["decision_sha256"]
            for relative, expected in evidence.items():
                path = fingerprint_file(root, relative)
                if not path.is_file() or digest(path.read_bytes()) != expected:
                    stale.append(relative)
            if not stale and item["kind"] in {"contract", "cases"} and behavior_view_findings(root, p, {name}):
                stale.append(name)
        documents.append({**item, "freshness": "stale" if stale else "historical" if item.get("state") == "obsolete" else "current", "changed": stale})
    return {"status": "PENDING" if any(item["freshness"] == "stale" for item in documents) else "PASS", "documents": documents,
            "meaning": "Source/document currency and declared coverage, not certified semantic completeness or executed cases"}


def audit_report_bytes(path):
    try:
        return path.read_bytes() if path.is_file() else None
    except FileNotFoundError:
        return None


def decode_audit_report(raw, path):
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeError) as exc:
        raise KitError(f"Invalid JSON in {path}: {exc}") from exc


def audit_has_resolution(finding):
    reason = finding.get("resolution")
    return isinstance(reason, str) and bool(reason.strip())


def baseline_audit_record(root, p, report, files, artifacts, reviewer):
    """Bind a source-first audit and its rechecks to exact inputs, without certifying semantics."""
    if not reviewer.strip() or not files or not artifacts:
        raise KitError("A source audit needs an actual reviewer, source scope and reviewed artifacts")
    if set(files) & set(artifacts) or report in files or report in artifacts:
        raise KitError("Keep source, generated artifacts and audit report distinct")
    paths = sorted(set(files + artifacts + [report]))
    for relative in paths:
        if not safe(root, relative).is_file():
            raise KitError(f"Audit input missing: {relative}")
    report_path = safe(root, report)
    raw = audit_report_bytes(report_path)
    if raw is None:
        raise KitError(f"Audit input missing: {report}")
    data = decode_audit_report(raw, report_path)
    report_sha256 = digest(raw)
    if not isinstance(data, dict) or data.get("review_mode") not in {"same-agent-separate-pass", "independent-reviewer"}:
        raise KitError("Declare actual same-agent-separate-pass or independent-reviewer mode")
    passes = data.get("passes", [])
    if not isinstance(passes, list) or len(passes) < 2:
        raise KitError("Record source-first and source-recheck passes in order")
    previous_ids = set()
    for index, audit in enumerate(passes):
        expected_kind = "source-first" if index == 0 else "source-recheck"
        if not isinstance(audit, dict) or audit.get("kind") != expected_kind:
            raise KitError("Record source-first followed by source-recheck passes in order")
        sources, reviewed = audit.get("sources", []), audit.get("artifacts", [])
        if not isinstance(sources, list) or not isinstance(reviewed, list):
            raise KitError("Audit passes need explicit source and artifact coverage")
        if not all(isinstance(item, dict) and isinstance(item.get("path"), str) for item in sources + reviewed):
            raise KitError("Audit coverage entries need actual paths")
        if {item.get("path") for item in sources} != set(files) or {item.get("path") for item in reviewed} != set(artifacts):
            raise KitError("Every audit pass must account for the complete selected source and artifact scope")
        for item in sources:
            if not isinstance(item.get("checked"), str) or not item["checked"].strip() or not source_reference_valid(item.get("evidence", ""), item["path"], safe(root, item["path"]).read_bytes()):
                raise KitError("Describe actual source branches checked with valid source evidence in each pass")
        if any(not isinstance(item.get("checked"), str) or not item["checked"].strip() for item in reviewed):
            raise KitError("Describe the claims or omissions checked in every artifact")
        findings = audit.get("findings")
        if not isinstance(findings, list):
            raise KitError("Each pass needs actual findings (an empty list means none found)")
        ids = set()
        for finding in findings:
            if not isinstance(finding, dict):
                raise KitError("Audit findings must be objects")
            identity = finding.get("id")
            if not isinstance(identity, str) or not identity.strip() or identity in ids:
                raise KitError("Audit findings need unique stable IDs within each pass")
            ids.add(identity)
            if not all(isinstance(finding.get(key), str) and finding[key].strip() for key in ("issue", "evidence")):
                raise KitError("Findings need an actual issue and source evidence")
            if not any(source_reference_valid(finding["evidence"], name, safe(root, name).read_bytes()) for name in files):
                raise KitError(f"Audit pass {index + 1}, finding {identity}: Finding evidence must reference actual scoped source; got {finding['evidence']!r}. Use complete repository-relative paths from the selected source scope.")
            if finding.get("status") not in {"open", "fixed", "rejected"}:
                raise KitError("Finding status must be open, fixed or rejected")
            if index == 0 and finding["status"] != "open":
                raise KitError("Persist first-pass findings as open before fixes/dispositions")
            if index > 0 and identity not in previous_ids and finding["status"] != "open":
                raise KitError("New recheck findings stay open until a further scoped source review")
            if finding["status"] != "open" and not audit_has_resolution(finding):
                raise KitError("Fixed/rejected findings need a nonblank string resolution with recheck reasoning")
        if not previous_ids.issubset(ids):
            raise KitError("Recheck must retain every prior finding with its actual disposition")
        previous_ids = ids
    open_ids = sorted(finding["id"] for finding in passes[-1]["findings"] if finding["status"] == "open")
    record = {"report": report, "reviewer": reviewer, "files": sorted(set(files)), "artifacts": sorted(set(artifacts)),
              "review_mode": data["review_mode"], "pass_count": len(passes),
              "inputs": {name: report_sha256 if name == report else digest(safe(root, name).read_bytes())
                         for name in paths}, "open_findings": open_ids,
              "level": "agent-declared-source-audit", "recorded_at": now()}
    base = p["paths"]["baseline"]
    ledger = read_json(safe(root, base + "/audits.json"), {"schema_version": 1, "reports": {}})
    earlier_open = set(ledger["reports"].get(report, {}).get("open_findings", []))
    missing = earlier_open - previous_ids
    if missing:
        raise KitError("Retain previously recorded open findings: " + ", ".join(sorted(missing)))
    ledger["reports"][report] = record
    snapshot = evidence_root(p) + "/audits/" + digest(dump(record).encode())
    transact(root, {base + "/audits.json": dump(ledger), snapshot + "/record.json": dump(record),
                    snapshot + "/report.json": dump(data)})
    return baseline_audit_status(root, p, report)


def archived_audit_report(root, p, original, expected):
    """Locate an unchanged audit moved by native archive, without rebasing its evidence."""
    changes = safe(root, p["paths"]["changes"])
    try:
        parts = original.relative_to(changes).parts
    except ValueError:
        return None
    if len(parts) < 2 or parts[0] == "archive" or (changes / parts[0]).exists():
        return None
    archive = changes / "archive"
    matches = [path for path in archive.iterdir() if path.is_dir()
               and re.fullmatch(r"\d{4}-\d{2}-\d{2}-" + re.escape(parts[0]), path.name)] if archive.is_dir() else []
    if len(matches) != 1 or not any((matches[0] / name).is_file() for name in ("proposal.md", "ark.json")):
        return None
    moved = safe(root, matches[0].joinpath(*parts[1:]).relative_to(root).as_posix())
    raw = audit_report_bytes(moved)
    if raw is not None and digest(raw) == expected:
        return moved.relative_to(root).as_posix(), raw
    return None


def audit_report_rounds(data, report):
    passes = data.get("passes") if isinstance(data, dict) else None
    if not isinstance(passes, list) or len(passes) < 2:
        raise KitError("Recorded report lacks source-first and source-recheck passes")
    rounds, previous_open, unsupported = [], set(), set()
    for number, review_pass in enumerate(passes, 1):
        kind = "source-first" if number == 1 else "source-recheck"
        if not isinstance(review_pass, dict) or review_pass.get("kind") != kind:
            raise KitError("Recorded report has an invalid review pass")
        reported = review_pass.get("findings")
        if not isinstance(reported, list) or any(
                not isinstance(finding, dict)
                or not isinstance(finding.get("id"), str) or not finding["id"].strip()
                or finding.get("status") not in ("open", "fixed", "rejected")
                for finding in reported):
            raise KitError("Recorded report has an invalid finding ID or status")
        open_ids = {finding["id"] for finding in reported if finding["status"] == "open"}
        unsupported.update(finding["id"] for finding in reported
                           if finding["status"] != "open" and not audit_has_resolution(finding))
        rounds.append({"report": report, "round": number, "kind": kind,
                       "open": sorted(open_ids), "new_or_reopened": sorted(open_ids - previous_open),
                       "closed": sorted(previous_open - open_ids),
                       "diagnostic": "Repeated unresolved findings; inspect missing evidence/root cause and checkpoint if blocked." if open_ids and open_ids == previous_open else None})
        previous_open = open_ids
    return rounds, unsupported


def baseline_audit_status(root, p, report=None, *, current_reports=None):
    ledger = read_json(safe(root, p["paths"]["baseline"] + "/audits.json"), {"reports": {}})
    records = [item for name, item in ledger["reports"].items() if report is None or name == report]
    findings, rounds, current, historical = [], [], [], []
    for item in records:
        name = item["report"]
        path = safe(root, name)
        expected_report = item["inputs"].get(name)
        archive_match = archived_audit_report(root, p, path, expected_report)
        if archive_match and not item["open_findings"]:
            archived, _ = archive_match
            historical.append({**item, "archived_report": archived, "status": "HISTORICAL",
                               "meaning": "Closed native Change audit retained as history; it does not establish current baseline freshness."})
            if report is not None:
                findings.append({"status": "PENDING", "code": "source-audit-historical", "path": name,
                                 "archived_report": archived, "message": "This closed audit belongs to an archived Change; review current inputs for a current audit."})
            continue
        current.append(item)
        raw = audit_report_bytes(path)
        report_sha256 = digest(raw) if raw is not None else None
        unsupported, verified_data = set(), None
        # A draft can be partial. Interpret only the bytes bound by this ledger entry.
        if archive_match or (report_sha256 is not None and report_sha256 == expected_report):
            checked_path, checked_raw = archive_match if archive_match else (name, raw)
            try:
                data = decode_audit_report(checked_raw, checked_path)
                observed_rounds, unsupported = audit_report_rounds(data, name)
                rounds.extend(observed_rounds)
                verified_data = data
            except KitError as exc:
                findings.append({"status": "PENDING", "code": "source-audit-invalid", "path": checked_path,
                                 "message": f"{exc}; recheck and record fresh evidence."})
        changed = []
        for relative, expected in item["inputs"].items():
            if relative == name:
                actual = report_sha256
            else:
                input_path = safe(root, relative)
                actual = digest(input_path.read_bytes()) if input_path.is_file() else None
            if actual is None or actual != expected:
                changed.append(relative)
        if name not in item["inputs"]:
            changed.append(name)
        if current_reports is not None and verified_data is not None and not changed:
            current_reports[name] = verified_data
        if changed:
            findings.append({"status": "PENDING", "code": "source-audit-stale", "path": item["report"], "changed": changed,
                             "message": "Source, generated artifacts or audit report changed; recheck the affected scope and record fresh evidence."})
        elif unsupported:
            findings.append({"status": "PENDING", "code": "source-audit-disposition", "path": item["report"],
                             "ids": sorted(unsupported),
                             "message": "Recorded fixed/rejected findings lack nonblank string resolutions; recheck and record fresh evidence."})
        if item["open_findings"]:
            findings.append({"status": "PENDING", "code": "source-audit-open", "path": item["report"], "ids": item["open_findings"],
                             "message": "Unresolved source-audit findings remain; do not claim audit closure."})
    if not current and not findings:
        findings.append({"status": "PENDING", "code": "source-audit-missing", "message": "Run the source-first audit and post-fix source recheck; structural checks and historical Change audits do not replace a current audit."})
    return {"status": overall(findings, []), "findings": findings, "reports": current, "historical_reports": historical, "rounds": rounds,
            "meaning": "Checks declared source-first/recheck coverage, dispositions and freshness; cannot prove rereading occurred or certify semantic correctness/zero defects."}


def capability_sources(root, p, exclusion_report=None):
    return {name: item["sha256"] for name, item in inventory_files(root, p, exclusion_report).items()
            if is_behavior(name, p) and any(under(name, prefix) for prefix in p["source_paths"])
            and not any(under(name, prefix) for prefix in p["test_paths"])}


def source_scope_findings(root, p):
    """A curated source root must not silently define the whole-repository denominator."""
    review_documents = {read_json(safe(root, name), {}).get("document") for name in
                        (".ai/capability-coverage-review.json", ".ai/discovery-review.json", ".ai/behavior-review.json")}
    outside = sorted(name for name in inventory_files(root, p)
                     if name != ".gitignore" and name not in review_documents and is_behavior(name, p)
                     and not any(under(name, prefix) for prefix in p["test_paths"])
                     and not any(under(name, prefix) for prefix in p["source_paths"]))
    return ([{"status": "PENDING", "code": "capability-source-roots-narrowed", "paths": outside,
              "message": "Production/build/config inputs remain outside source_paths. Reconcile them or report limited scope; mapped files alone cannot establish whole-repository coverage."}]
            if outside else [])


def validate_source_cases(root, item, production_sources, source_cache=None):
    cases = item.get("source_cases", [])
    if not isinstance(cases, list):
        raise KitError("Capability source cases must be a list")
    if not isinstance(item.get("source_case_dispositions", {}), dict):
        raise KitError("source_case_dispositions must map case IDs to reasons")
    ids, stimuli = set(), set()
    source_cache = {} if source_cache is None else source_cache
    for case in cases:
        if not isinstance(case, dict) or not all(isinstance(case.get(k), str) and case[k].strip()
                                                for k in ("id", "stimulus", "path", "reference")) or "source_outcome" not in case:
            raise KitError("Each source case needs an ID, concrete stimulus, source anchor and typed outcome")
        if case["id"] in ids or case["stimulus"] in stimuli:
            raise KitError("Each source case within a capability needs a distinct ID and stimulus")
        if "outcome_fields" in case:
            validate_readback_question({k: case[k] for k in ("id", "stimulus", "outcome_fields")})
            check_readback_outcome_fields(case, case["source_outcome"], "source_outcome")
        ids.add(case["id"])
        stimuli.add(case["stimulus"])
        path = case["path"]
        if path not in production_sources or path not in item["sources"]:
            raise KitError(f"Invalid capability source case anchor: {case['id']}")
        if path not in source_cache:
            raw = safe(root, path).read_bytes()
            if digest(raw) != production_sources[path]:
                raise KitError(f"Source changed while validating capability cases: {path}")
            source_cache[path] = (raw, source_line_count(raw))
        raw, lines = source_cache[path]
        if not source_reference_valid(case["reference"], path, raw, lines):
            raise KitError(f"Invalid capability source case anchor: {case['id']}")


def source_case_map_findings(root, items, production_sources):
    """Legacy source receipts keep their bytes, but invalid current anchors cannot be reused."""
    findings, cache = [], {}
    for item in items:
        try:
            validate_source_cases(root, item, production_sources, cache)
        except (KitError, OSError, TypeError, ValueError, KeyError) as exc:
            findings.append({"status": "PENDING", "code": "capability-map-stale",
                             "capability": item.get("id"), "message": "Reconcile and re-record source cases: " + str(exc)})
    return findings


def coverage_record(root, p, document, reviewer):
    data = read_json(safe(root, document))
    if not reviewer.strip() or not isinstance(data, dict) or not isinstance(data.get("capabilities"), list) or not data["capabilities"]:
        raise KitError("Map actual business/supporting capabilities with a reviewer before recording coverage")
    identities, source_cache = set(), {}
    inputs = capability_sources(root, p)
    for item in data["capabilities"]:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"].strip() or item["id"] in identities:
            raise KitError("Capability map needs unique stable IDs")
        identities.add(item["id"])
        if item.get("kind") not in {"business", "supporting"} or item.get("status") not in {"specified", "pending", "excluded"}:
            raise KitError("Declare business/supporting kind and specified/pending/excluded status")
        if not isinstance(item.get("purpose"), str) or not item["purpose"].strip() or not isinstance(item.get("sources"), list) or not item["sources"]:
            raise KitError("Every capability needs actual responsibility and source files")
        for name in item["sources"]:
            if not isinstance(name, str) or not safe(root, name).is_file():
                raise KitError("Capability source is missing or unsafe")
        if item["status"] == "excluded" and not str(item.get("reason", "")).strip():
            raise KitError("Exclusions need a concrete scope/supporting/generated/vendor rationale")
        if not isinstance(item.get("requirements", []), list) or any(not isinstance(identity, str) for identity in item.get("requirements", [])):
            raise KitError("Requirements must be actual declared IDs/titles")
        validate_source_cases(root, item, inputs, source_cache)
    ledger = ".ai/capability-coverage-review.json"
    previous = read_json(safe(root, ledger), {})
    if previous:
        # Compare with the reviewed bytes, including snapshots written by older versions.
        # The live map is normally already being edited at this point.
        prior_path = evidence_root(p) + "/capabilities/" + digest(dump(previous).encode()) + "/map.json"
        prior_file = safe(root, prior_path)
        if not prior_file.is_file():
            prior_file = safe(root, previous["document"])
            if not prior_file.is_file() or digest(prior_file.read_bytes()) != previous["sha256"]:
                raise KitError("Previous capability snapshot unavailable; restore the recorded map before replacing its scope")
        by_id = {item["id"]: item for item in data["capabilities"]}
        dispositions = data.get("capability_dispositions", {})
        if not isinstance(dispositions, dict):
            raise KitError("capability_dispositions must map prior capability IDs to their review reasons")
        for prior in read_json(prior_file)["capabilities"]:
            key = prior["id"]
            current = by_id.get(key)
            if current is None or (prior["kind"] == "business" and current["kind"] == "supporting"):
                if not isinstance(dispositions.get(key), str) or not dispositions[key].strip():
                    raise KitError(f"Capability {key} was removed or reclassified; retain it as pending or record its disposition")
                continue
            cases = {case["id"]: case for case in current.get("source_cases", [])}
            reasons = current.get("source_case_dispositions", {})
            for old in prior.get("source_cases", []):
                case = cases.get(old["id"])
                if (case is None or case["stimulus"] != old["stimulus"]
                        or dump(case["source_outcome"]) != dump(old["source_outcome"])
                        or ("outcome_fields" in old and "outcome_fields" not in case)):
                    reason = reasons.get(old["id"])
                    if not isinstance(reason, str) or not reason.strip() or reason == prior.get("source_case_dispositions", {}).get(old["id"]):
                        raise KitError(f"Record why source case {key}/{old['id']} was retired or its input, outcome or declared fields changed")
    record = {"document": document, "sha256": digest(safe(root, document).read_bytes()), "sources": inputs,
              "reviewer": reviewer, "recorded_at": now(), "level": "agent-declared-capability-map",
              "map_sha256": digest(dump(data).encode()),
              "declared_sources": {name: file_identity(root, name)
                                   for name in sorted({name for item in data["capabilities"] for name in item["sources"]})}}
    snapshot = evidence_root(p) + "/capabilities/" + digest(dump(record).encode())
    transact(root, {ledger: dump(record), snapshot + "/record.json": dump(record), snapshot + "/map.json": dump(data)})
    return coverage_status(root, p)


def coverage_status(root, p, *, reviewed=None, current=None):
    record = read_json(safe(root, ".ai/capability-coverage-review.json"), {})
    excluded_inputs = []
    current_sources = capability_sources(root, p, excluded_inputs)
    findings, capabilities, mapped = source_scope_findings(root, p), [], set()
    if current is None:
        current = current_requirement_ids(root, p)
    if not record:
        findings.append({"status": "PENDING", "code": "capability-map-missing", "message": "Build a source-derived business capability map, not just a few lifecycle/cross-cutting specs."})
    else:
        path = safe(root, record["document"])
        if not path.is_file() or digest(path.read_bytes()) != record["sha256"] or record["sources"] != current_sources:
            findings.append({"status": "PENDING", "code": "capability-map-stale", "message": "Map or production-source inventory changed; reconcile scope before re-recording."})
        data = (read_json(path, {"capabilities": []}) if path.is_file() else {}) if reviewed is None else reviewed
        if not any(f["code"] == "capability-map-stale" for f in findings):
            findings += source_case_map_findings(root, data.get("capabilities", []), current_sources)
        for item in data.get("capabilities", []):
            sources = set(item["sources"]) & set(current_sources)
            mapped |= sources
            capabilities.append({"id": item["id"], "kind": item["kind"], "status": item["status"], "source_files": len(sources), "requirements": item.get("requirements", []),
                                 **({"exclusion_reason": item.get("reason"), "excluded_capability_sources": sorted(sources)} if item["status"] == "excluded" else {})})
            if item["status"] == "pending" or item["status"] == "excluded" and item["kind"] == "business":
                findings.append({"status": "PENDING", "code": "capability-incomplete", "message": f"Business scope is not fully specified: {item['id']}"})
            if item["kind"] == "business" and item["status"] == "specified" and (not item.get("requirements") or not set(item["requirements"]).issubset(current)):
                findings.append({"status": "PENDING", "code": "capability-spec-missing", "message": f"{item['id']} needs real current requirements; a baseline link or future uncreated owner is not a spec."})
    # Excluding a standalone capability does not exempt its production input from
    # source review. Account for the independently inventoried denominator.
    source_review = baseline_findings(root, p, sorted(current_sources)) if current_sources else []
    findings += source_review
    pending_current_sources = {f.get("path") for f in source_review} & set(current_sources)
    missing = sorted(set(current_sources) - mapped)
    if missing:
        findings.append({"status": "PENDING", "code": "capability-unmapped-sources", "count": len(missing), "sample": missing[:10], "message": "Production/build/config sources are outside the declared capability coverage."})
    return {"status": overall(findings, []), "production_files": len(current_sources), "mapped_files": len(mapped),
            "unmapped_files": len(missing), "source_review_pending": len(pending_current_sources),
            "reviewed_production_files": len(current_sources) - len(pending_current_sources),
            "capabilities": capabilities, "findings": findings,
            "source_denominator": {"production_paths": sorted(current_sources), "pending_review_paths": sorted(pending_current_sources),
                                   "unmapped_paths": missing, "policy_excluded_observed_inputs": [item for item in excluded_inputs if item["policy_patterns"]],
                                   "other_excluded_observed_inputs": [item for item in excluded_inputs if not item["policy_patterns"]],
                                   "test_inputs": sorted(name for name in inventory_files(root, p)
                                                         if any(under(name, prefix) for prefix in p["test_paths"])),
                                   "test_input_meaning": "Inventory only; directory membership is not assertion review or execution.",
                                   "outside_source_roots": sorted({path for f in findings if f["code"] == "capability-source-roots-narrowed" for path in f["paths"]}),
                                   "meaning": "Observed Git-visible or filesystem-walk inputs; ignored untracked files, pruned built-in directories in filesystem mode and unsafe paths are not enumerated. Conventional build/target/dist names require Git ignore or explicit policy exclusion. Policy exclusion is not semantic approval. Excluded supporting capabilities still count their production inputs."},
            "meaning": "Declared source/capability/current-requirement coverage; counts and mappings do not prove semantic completeness or assertion quality."}


def immutable_module_review_record(root, p, relative):
    """Read the immutable identity encoded in a module-review snapshot directory."""
    review_root = evidence_root(p) + "/reviews"
    if not isinstance(relative, str) or not re.fullmatch(re.escape(review_root) + r"/[0-9a-f]{64}", relative):
        return None
    try:
        receipt = read_json(fingerprint_file(root, relative + "/record.json"))
        if (not isinstance(receipt, dict) or receipt.get("kind") != "module"
                or receipt.get("state") != "reviewed" or receipt.get("snapshot") != relative
                or not isinstance(receipt.get("reviewer"), str) or not receipt["reviewer"].strip()
                or not isinstance(receipt.get("sources"), dict) or not receipt["sources"]
                or not isinstance(receipt.get("document"), str) or not isinstance(receipt.get("document_sha256"), str)):
            return None
        values = {key: value for key, value in receipt.items() if key not in {"snapshot", "source_ref"}}
        if digest(dump(values).encode()) != relative.rsplit("/", 1)[-1]:
            return None
        return receipt
    except (KitError, OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def module_snapshot_matches_document(root, receipt, document_hashes):
    # Older knowledge writers stored text with universal-newline conversion.
    # The record binds the raw original doc SHA; accept the exact raw or its
    # normalized UTF-8 document snapshot, not arbitrary replacement bytes.
    hashes = document_hashes.get(receipt["document"], ())
    if not hashes or receipt["document_sha256"] != hashes[0]:
        return False
    try:
        snapshot = fingerprint_file(root, receipt["snapshot"] + "/document.md")
        return snapshot.is_file() and digest(snapshot.read_bytes()) in hashes
    except (KitError, OSError):
        return False


def verified_module_retirements(root, p, registry, documents, document_hashes):
    """An authorized retirement preserves static evidence, never a current knowledge promise."""
    retired = {name for name in documents if isinstance(registry.get(name), dict)
               and registry[name].get("kind") == "module" and registry[name].get("state") == "obsolete"}
    accepted = set()
    if not retired:
        return accepted
    transition_root = evidence_root(p) + "/transitions"
    try:
        if isinstance(root, LegacyFingerprintTree):
            paths = (path for path in root.entries
                     if re.fullmatch(re.escape(transition_root) + r"/[0-9a-f]{64}\.json", path))
        else:
            directory = safe(root, transition_root)
            paths = (transition_root + "/" + path.name for path in directory.iterdir()
                     if re.fullmatch(r"[0-9a-f]{64}\.json", path.name) and not path.is_symlink()) if directory.is_dir() else ()
        for name in paths:
            try:
                event = read_json(fingerprint_file(root, name))
                if not isinstance(event, dict) or event.get("document") not in retired:
                    continue
                document = event["document"]
                record = registry[document]
                if (event.get("record") != record or digest(dump(event).encode()) != PurePosixPath(name).stem
                        or not isinstance(record.get("decision_reviewer"), str)
                        or not record["decision_reviewer"].strip()):
                    continue
                # A retirement transition may only change lifecycle/decision
                # metadata. It cannot bless corrupted original reviewer, source,
                # document, or snapshot fields after a prior substantive review.
                origin = immutable_module_review_record(root, p, record.get("snapshot"))
                original_fields = {key: value for key, value in record.items()
                                   if key not in {"decision", "decision_sha256", "decision_reviewer"}}
                original_fields.update(state="reviewed", promoted_to=[])
                if origin != original_fields or not module_snapshot_matches_document(root, origin, document_hashes):
                    continue
                decision = fingerprint_file(root, record["decision"])
                if (not decision.is_file() or not decision.read_bytes().strip()
                        or digest(decision.read_bytes()) != record.get("decision_sha256")
                        or decision.read_text(encoding="utf-8") != event.get("decision_text")):
                    continue
                accepted.add(document)
                retired.remove(document)
                if not retired:
                    break
            except (KitError, OSError, ValueError, KeyError, TypeError, AttributeError):
                continue
    except (KitError, OSError):
        pass
    return accepted


def verified_module_review_receipts(root, p, targets, document_hashes):
    """Match current rows to immutable module receipts; historical batches may share a document."""
    remaining = set(targets)
    if not remaining:
        return set()
    review_root = evidence_root(p) + "/reviews"
    try:
        registry = read_json(fingerprint_file(root, p["paths"]["baseline"] + "/knowledge.json"),
                             {"documents": {}})["documents"]
    except (KitError, OSError, KeyError, TypeError):
        return set()
    if not isinstance(registry, dict):
        return set()
    checked = set()
    retired = verified_module_retirements(root, p, registry, {target[2] for target in remaining}, document_hashes)

    def inspect(relative):
        if not isinstance(relative, str) or relative in checked:
            return
        checked.add(relative)
        if not re.fullmatch(re.escape(review_root) + r"/[0-9a-f]{64}", relative):
            return
        try:
            receipt = immutable_module_review_record(root, p, relative)
            if receipt is None:
                return
            document = receipt["document"]
            current = registry.get(document, {})
            if (not isinstance(current, dict) or current.get("kind") != "module"
                    or (current.get("state") not in {"reviewed", "promoted"} and document not in retired)):
                return
            sources = receipt.get("sources")
            reviewer, doc_sha = receipt.get("reviewer"), receipt.get("document_sha256")
            if not isinstance(sources, dict) or not isinstance(reviewer, str) or not isinstance(doc_sha, str):
                return
            matches = {(path, source_sha, document, doc_sha, reviewer)
                       for path, source_sha in sources.items() if isinstance(source_sha, str)} & remaining
            if not matches:
                return
            if not module_snapshot_matches_document(root, receipt, document_hashes):
                return
            remaining.difference_update(matches)
        except (KitError, OSError, ValueError, KeyError, TypeError, AttributeError):
            return

    # The common case is one current snapshot per document. Only scan historical
    # receipts once if a batch was superseded; do not walk the archive for each file.
    for document in sorted({target[2] for target in remaining}):
        item = registry.get(document)
        if isinstance(item, dict):
            inspect(item.get("snapshot"))
    if remaining:
        try:
            if isinstance(root, LegacyFingerprintTree):
                snapshots = (path.rsplit("/", 1)[0] for path in root.entries
                             if re.fullmatch(re.escape(review_root) + r"/[0-9a-f]{64}/record.json", path))
            else:
                directory = safe(root, review_root)
                snapshots = (review_root + "/" + path.name for path in directory.iterdir()
                             if path.is_dir() and not path.is_symlink()) if directory.is_dir() else ()
            for snapshot in snapshots:
                inspect(snapshot)
                if not remaining:
                    break
        except (KitError, OSError):
            pass
    return set(targets) - remaining


def baseline_findings(root, p, scope=None):
    if p["mode"] == "new" and not safe(root, p["paths"]["baseline"] + "/coverage.json").exists():
        return []
    coverage = read_json(safe(root, p["paths"]["baseline"] + "/coverage.json"), {"files": {}})
    findings, targets, document_hashes = [], set(), {}
    current = inventory_files(root, p)
    for relative in sorted(set(current) - set(coverage.get("files", {}))):
        if is_behavior(relative, p) and (not scope or any(under(relative, prefix) for prefix in scope)) and any(under(relative, prefix) for prefix in p.get("source_paths", ["."])):
            findings.append({"status": "PENDING", "code": "baseline-uninventoried", "path": relative, "message": f"No baseline inventory record for {relative}; inspect its origin and refresh scope."})
    for relative, item in coverage.get("files", {}).items():
        if scope and not any(under(relative, prefix) for prefix in scope):
            continue
        if not is_behavior(relative, p):
            continue
        detail = current.get(relative)
        if not detail:
            findings.append({"status": "PENDING", "code": "baseline-removed", "path": relative, "message": f"Historical behavior was removed at {relative}; record its compatibility decision before refreshing inventory."})
            continue
        document, reviewer = item.get("document"), item.get("reviewer")
        if isinstance(document, str) and document not in document_hashes:
            document_path = fingerprint_file(root, document)
            if document_path.is_file():
                raw = document_path.read_bytes()
                try:
                    normalized = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
                except UnicodeError:
                    normalized = raw
                document_hashes[document] = (digest(raw), digest(normalized))
            else:
                document_hashes[document] = ()
        hashes = document_hashes.get(document, ()) if isinstance(document, str) else ()
        if (item.get("status") != "reviewed" or not isinstance(reviewer, str) or not reviewer.strip()
                or item.get("sha256") != detail["sha256"] or not hashes
                or item.get("document_sha256") != hashes[0]):
            findings.append({"status": "PENDING", "code": "baseline-unverified", "path": relative, "message": f"Baseline needs source/document review: {relative}"})
        else:
            targets.add((relative, detail["sha256"], document, hashes[0], reviewer))
    verified = verified_module_review_receipts(root, p, targets, document_hashes)
    for relative, _, _, _, _ in sorted(targets - verified):
        findings.append({"status": "PENDING", "code": "baseline-unverified", "path": relative,
                         "message": f"Baseline needs a matching immutable module review receipt for {relative}; re-review without deleting historical evidence."})
    return findings
