def baseline_work_packet(root, p, capability=None, max_source_bytes=12000, max_excerpts=8, record=False):
    """Bound one task using existing authorities, while retaining the whole work denominator."""
    if not 1 <= max_source_bytes <= 262144 or not 1 <= max_excerpts <= 64:
        raise KitError("Work packets allow 1..262144 source bytes and 1..64 excerpts")
    map_review = read_json(safe(root, ".ai/capability-coverage-review.json"), {})
    behavior_review = read_json(safe(root, ".ai/behavior-review.json"), {})
    map_document = map_review.get("document")
    behavior_document = behavior_review.get("document", p["paths"]["baseline"] + "/behavior-inventory.json")
    mapped = read_json(safe(root, map_document), {}) if map_document else {}
    authored = read_json(safe(root, behavior_document), {})
    if not isinstance(mapped, dict) or not isinstance(authored, dict):
        raise KitError("Capability map and partial behavior inventory must be JSON objects")
    capabilities, units = mapped.get("capabilities", []), authored.get("units", [])
    for label, items in (("capabilities", capabilities), ("units", units)):
        if (not isinstance(items, list) or any(not isinstance(item, dict) or not isinstance(item.get("id"), str)
                or not item["id"].strip() for item in items) or len({item["id"] for item in items}) != len(items)):
            raise KitError(f"Work packet needs unique existing {label} IDs; repair the authored inventory")
    issues, snapshot_paths = [], set()
    def reviewed_snapshot(review, folder, filename):
        if not review: return {}
        name = evidence_root(p) + "/" + folder + "/" + digest(dump(review).encode()) + "/" + filename
        snapshot_paths.add(name)
        previous_data = read_json(safe(root, name), {})
        if not previous_data:
            issues.append({"code": "reviewed-denominator-snapshot-unavailable", "path": name})
        return previous_data
    reviewed_map = reviewed_snapshot(map_review, "capabilities", "map.json")
    reviewed_behavior = reviewed_snapshot(behavior_review, "behaviors", "inventory.json")
    retained_capabilities, retained_cases, changed_cases, reclassified = [], [], [], []
    capabilities = [dict(item) for item in capabilities]
    for prior in reviewed_map.get("capabilities", []):
        current = next((item for item in capabilities if item["id"] == prior["id"]), None)
        if current is None:
            capabilities.append(dict(prior))
            retained_capabilities.append(prior["id"])
            retained_cases.extend(prior["id"] + "/" + case["id"] for case in prior.get("source_cases", []))
        elif isinstance(current.get("source_cases", []), list):
            if prior.get("kind") == "business" and current.get("kind") != "business": reclassified.append(prior["id"])
            current["source_cases"] = list(current.get("source_cases", []))
            by_case = {case["id"]: case for case in current["source_cases"] if isinstance(case, dict) and "id" in case}
            for case in prior.get("source_cases", []):
                identity = prior["id"] + "/" + case["id"]
                if case["id"] not in by_case:
                    current["source_cases"].append(case)
                    retained_cases.append(identity)
                elif dump(case) != dump(by_case[case["id"]]): changed_cases.append(identity)
    for item in capabilities:
        for field in ("sources", "requirements", "source_cases"):
            if not isinstance(item.get(field, []), list):
                raise KitError(f"Partial capability draft {item['id']}.{field}: expected a list; use [] for unfilled collections")
        case_ids = set()
        for index, case in enumerate(item.get("source_cases", [])):
            if (not isinstance(case, dict) or not isinstance(case.get("id"), str) or not case["id"].strip()
                    or case["id"] in case_ids):
                raise KitError(f"Partial capability draft {item['id']}.source_cases[{index}]: expected an object with a unique stable ID")
            case_ids.add(case["id"])
    for unit in units:
        for field in ("evidence", "tests", "depends_on", "acceptance_cases"):
            if not isinstance(unit.get(field, []), list):
                raise KitError(f"Partial behavior draft {unit['id']}.{field}: expected a list; use [] for unfilled collections")
        if not isinstance(unit.get("dimensions", {}), dict):
            raise KitError(f"Partial behavior draft {unit['id']}.dimensions: expected an object; retain unknown dimensions explicitly")
    if not isinstance(authored.get("sources", []), list):
        raise KitError("Partial behavior inventory sources: expected a list of actual source paths")
    try:
        data = behavior_expand(authored)
        units = data.get("units", [])
    except KitError as exc:
        data = authored
        issues.append({"code": "behavior-evidence-invalid", "detail": work_packet_text(str(exc))})
    live_units = {unit["id"]: unit for unit in units}
    retained_units = sorted(({unit["id"] for unit in reviewed_behavior.get("units", [])}
                             | set(behavior_review.get("unit_states", {}))) - set(live_units))
    previous_units = {unit["id"]: unit for unit in reviewed_behavior.get("units", [])}
    units = list(units) + [previous_units.get(identity, {"id": identity}) for identity in retained_units]
    for code, identities in (("capabilities-removed-since-review", retained_capabilities),
                             ("source-cases-removed-since-review", retained_cases), ("units-removed-since-review", retained_units),
                             ("capabilities-reclassified-since-review", reclassified)):
        if identities: issues.append({"code": code, "ids": identities})
    inventory = inventory_files(root, p)
    production = {name: item["sha256"] for name, item in inventory.items() if is_behavior(name, p)
                  and any(under(name, prefix) for prefix in p["source_paths"])
                  and not any(under(name, prefix) for prefix in p["test_paths"])}
    outside = sorted({name for finding in source_scope_findings(root, p) for name in finding["paths"]})
    paths = {POLICY, ".ai/capability-coverage-review.json", ".ai/behavior-review.json", behavior_document, *production, *outside, *snapshot_paths}
    if map_document: paths.add(map_document)
    paths.update(map_review.get("sources", {}))
    paths.update(behavior_review.get("inputs", {}))
    for item in capabilities:
        if not isinstance(item.get("sources", []), list): raise KitError("Capability sources must be a list")
        paths.update(item.get("sources", []))
        for case in item.get("source_cases", []):
            if isinstance(case, dict) and isinstance(case.get("path"), str): paths.add(case["path"])
    paths.update(data.get("sources", []))
    for unit in units:
        for field in ("evidence", "tests"):
            for anchor in unit.get(field, []):
                if isinstance(anchor, dict) and isinstance(anchor.get("path"), str): paths.add(anchor["path"])
        if unit.get("spec_path"): paths.add(unit["spec_path"])
        for case in unit.get("acceptance_cases", []):
            provenance = case.get("readback") if isinstance(case, dict) else None
            if isinstance(provenance, dict) and isinstance(provenance.get("id"), str):
                directory = readback_directory(root, p, provenance["id"]).relative_to(root).as_posix()
                paths.update(directory + "/" + name for name in ("open.json", "reader.json", "predictions.json", "judgment.json"))
    specs = sorted(safe(root, p["paths"]["specs"]).rglob("*.md"))
    paths.update(path.relative_to(root).as_posix() for path in specs)
    hashes = {name: digest(safe(root, name).read_bytes()) if safe(root, name).is_file() else None for name in sorted(paths)}
    signature = digest(dump({"files": hashes, "policy": p}).encode())
    map_stale = not map_review or hashes.get(map_document) != map_review.get("sha256") or production != map_review.get("sources")
    if map_stale: issues.append({"code": "capability-map-missing-or-stale", "path": map_document})
    try:
        behaviors = behavior_status(root, p)
    except (KitError, KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
        behaviors = {"findings": [{"code": "behavior-evidence-invalid", "message": str(exc)}], "stale_units": []}
    if not behavior_review: issues.append({"code": "behavior-inventory-unrecorded", "path": behavior_document})
    findings = behaviors.get("findings", [])
    try:
        source_cases = source_case_status(root, p, map_review,
            {"findings": [{"code": "capability-map-stale"}] if map_stale else []}, behaviors)
    except (KitError, KeyError, TypeError, ValueError) as exc:
        source_cases = {"findings": [{"code": "source-case-inventory-invalid"}]}
        issues.append({"code": "source-case-inventory-invalid", "detail": work_packet_text(str(exc))})
    case_findings = source_cases.get("findings", [])
    for finding in findings:
        if not finding.get("unit"):
            issues.append({"code": finding["code"], **({"path": finding["path"]} if finding.get("path") else {})})
    unit_findings = {unit["id"]: sorted({f["code"] for f in findings if f.get("unit") == unit["id"]}) for unit in units}
    stale = set(behaviors.get("stale_units", []))
    unit_pending = {unit["id"] for unit in units if not behavior_review or unit_findings[unit["id"]]
                    or unit["id"] in stale or unit.get("confidence") not in {"verified", "defect"}
                    or unit.get("disposition") not in {"current", "baseline"}}
    if any(f["code"] == "behavior-evidence-invalid" for f in findings): unit_pending.update(unit["id"] for unit in units)
    unit_pending.update(retained_units)
    by_unit = {unit["id"]: unit for unit in units}
    requirements = current_requirement_ids(root, p)
    rows, associations, owned_units = [], {}, set()
    capability_ids = {item["id"] for item in capabilities}
    for item in sorted(capabilities, key=lambda item: item["id"]):
        name, sources = item["id"], set(item.get("sources", []))
        related, source_related = [], []
        for unit in units:
            evidence_paths = {e["path"] for e in unit.get("evidence", []) if isinstance(e, dict) and isinstance(e.get("path"), str)}
            reason = ("declared-capability" if unit.get("capability") == name else
                      "shared-requirement" if unit.get("capability") not in capability_ids and unit.get("requirement") in item.get("requirements", []) else
                      "shared-source-navigation" if sources & evidence_paths else None)
            if reason:
                if reason == "shared-source-navigation": source_related.append(unit["id"])
                else:
                    related.append(unit["id"])
                    owned_units.add(unit["id"])
                associations.setdefault(unit["id"], []).append({"capability": name, "basis": reason})
        reasons = []
        if name in retained_capabilities: reasons.append("capability-removed-since-review")
        if name in reclassified: reasons.append("capability-reclassified-since-review")
        if item.get("status") != "excluded" or item.get("kind") == "business":
            if item.get("status") != "specified": reasons.append("capability-not-specified")
            if map_stale: reasons.append("capability-map-missing-or-stale")
            if not related: reasons.append("behavior-units-unmapped")
            if set(related) & unit_pending: reasons.append("behavior-units-pending")
            if item.get("kind") == "business" and (not item.get("requirements") or not set(item["requirements"]).issubset(requirements)):
                reasons.append("current-requirements-missing")
            if item.get("kind") == "business" and not item.get("source_cases"): reasons.append("source-cases-missing")
            reasons.extend(sorted({finding["code"] for finding in case_findings if finding.get("capability") == name}))
        accessible = sorted(path for path in sources if hashes.get(path) is not None)
        draft_stage = (0 if not related else 2 if (set(item.get("requirements", [])) & set(requirements)
                      or any(by_unit[identity].get("requirement") in requirements for identity in related)) else 1)
        rows.append({"id": name, "declared_status": item.get("status"), "pending": bool(reasons), "reasons": reasons,
                     "accessible_paths": accessible, "unavailable_paths": sorted(sources - set(accessible)), "unit_ids": sorted(related),
                     "source_related_unit_ids": sorted(source_related), "draft_stage": draft_stage})
    pending = [row for row in rows if row["pending"]]
    # Breadth first: a newly authored partial unit must not keep starving unmapped capabilities.
    accessible = sorted((row for row in pending if row["accessible_paths"]),
                        key=lambda row: (row["draft_stage"], row["id"]))
    blocked = [row["id"] for row in pending if not row["accessible_paths"]]
    # Review timestamps and repeated validator invocations are not authored progress.
    # Keep their exact bytes in inputs, but use source/artifact bytes and current debt for navigation.
    navigation_signature = digest(dump({"files": {name: value for name, value in hashes.items()
        if name not in {".ai/capability-coverage-review.json", ".ai/behavior-review.json"} | snapshot_paths},
        "reviewed_map_sha256": digest(dump(reviewed_map).encode()), "reviewed_behavior_sha256": digest(dump(reviewed_behavior).encode()),
        "policy": p, "remaining_work": rows, "pending_unit_ids": sorted(unit_pending),
        "authority_issue_codes": sorted({issue["code"] for issue in issues}),
        "source_case_findings": case_findings}).encode())
    checkpoint_path = safe(root, ".ai/runtime/behavior-work.json")
    previous = read_json(checkpoint_path, {})
    same = previous.get("work_inputs_sha256") == navigation_signature
    seen = set(previous.get("observed_capability_ids", [])) if same else set()
    remaining = [row for row in accessible if row["id"] not in seen]
    if capability is not None:
        selected = next((row for row in rows if row["id"] == capability), None)
        if selected is None: raise KitError(f"Unknown capability ID: {capability}; use IDs from the recorded map")
        selection_reason = "explicit-capability"
    else:
        selected = remaining[0] if remaining else None
        selection_reason = ("next-accessible-pending" if selected else "unchanged-inputs-exhausted" if accessible
                            else "no-accessible-pending-capability")
    selected_id = selected["id"] if selected else None
    checkpoint = None
    if record:
        if selected_id: seen.add(selected_id)
        checkpoint = {"schema_version": 1, "inputs_sha256": signature, "observed_at": now(),
               "work_inputs_sha256": navigation_signature,
               "selected_capability": selected_id, "observed_capability_ids": sorted(seen),
               "meaning": "Navigation observations only; unchanged inputs are not progress, and observed/blocked work remains pending."}
    mapped_paths = {path for item in capabilities for path in item.get("sources", [])}
    unmapped_paths = sorted(set(production) - mapped_paths)
    selected_item = next((item for item in capabilities if item["id"] == selected_id), {})
    selected_units = sorted((by_unit[identity] for identity in selected["unit_ids"]),
                            key=lambda unit: (unit["id"] not in unit_pending, unit["id"])) if selected else []
    shown_units = selected_units[:8]
    shown_ids = {unit["id"] for unit in shown_units}
    cases = selected_item.get("source_cases", [])
    requests = []
    for unit in shown_units:
        for anchor in unit.get("evidence", []):
            if isinstance(anchor, dict) and isinstance(anchor.get("path"), str):
                requests.append({"path": anchor["path"], "reference": anchor.get("reference"), "origin": unit["id"] + "/" + str(anchor.get("role", "evidence"))})
    for case in cases:
        if isinstance(case, dict) and isinstance(case.get("path"), str):
            requests.append({"path": case["path"], "reference": case.get("reference"), "origin": "source-case/" + str(case.get("id"))})
    task_paths = sorted(selected_item.get("sources", [])) if selected else sorted(set(unmapped_paths + outside))
    requests.extend({"path": path, "origin": "capability-source" if selected else "unmapped-source"} for path in task_paths)
    task_hazards = []
    for path in task_paths:
        if hashes.get(path) is not None:
            task_hazards.extend(
                decision_hazards_for_source(
                    path,
                    safe(root, path).read_text(encoding="utf-8", errors="replace"),
                    hashes[path],
                )
            )
    context = work_packet_excerpts(root, requests, hashes, max_source_bytes, max_excerpts)
    dependencies = sorted({identity for unit in selected_units for identity in unit.get("depends_on", [])} - shown_ids)
    cards = [{"id": unit["id"], "pending": unit["id"] in unit_pending, "finding_codes": unit_findings[unit["id"]],
              "fields": {key: work_packet_text(unit[key]) for key in ("capability", "trigger", "condition", "outcome", "owner", "reason") if key in unit},
              "unknown_dimensions": sorted(name for name, detail in unit.get("dimensions", {}).items() if isinstance(detail, dict) and detail.get("status") == "unknown"),
              "association": associations.get(unit["id"], [])} for unit in shown_units]
    scopes = {"capability_ids": [row["id"] for row in rows], "pending_capability_ids": [row["id"] for row in pending],
              "accessible_pending_ids": [row["id"] for row in accessible], "blocked_pending_ids": blocked,
              "unit_ids": sorted(by_unit), "pending_unit_ids": sorted(unit_pending),
              "removed_live_capability_ids": sorted(retained_capabilities), "removed_live_unit_ids": retained_units,
              "unreviewed_reclassified_capability_ids": sorted(reclassified),
              "removed_live_source_case_ids": sorted(retained_cases), "changed_reviewed_source_case_ids": sorted(changed_cases),
              "source_case_ids": sorted(item["id"] + "/" + str(case.get("id")) for item in capabilities for case in item.get("source_cases", [])),
              "pending_source_case_ids": sorted(item["id"] + "/" + str(case.get("id")) for item in capabilities for case in item.get("source_cases", [])
                  if map_stale or any(finding.get("capability") == item["id"] and finding.get("case") == case.get("id") for finding in case_findings)),
              "unassociated_unit_ids": sorted(set(by_unit) - owned_units),
              "source_paths": sorted(production), "unmapped_source_paths": unmapped_paths,
              "outside_source_paths": outside, "inventory_scope": authored.get("scope", "NOT_DECLARED"),
              "inventory_scope_reason": work_packet_text(authored.get("scope_reason", "Not authored")),
              "inventory_missing_source_paths": sorted(set(production) - set(data.get("sources", []))),
              "inventory_extra_source_paths": sorted(set(data.get("sources", [])) - set(production)),
              "semantic_completeness": "NOT_ASSESSED", "excluded_paths_policy": p.get("exclude", [])}
    scopes["counts"] = {key: len(value) for key, value in scopes.items() if isinstance(value, list)}
    scopes["source_scope_incomplete"] = bool(not map_review or map_stale or unmapped_paths or outside
                                               or scopes["inventory_scope"] != "whole" or scopes["inventory_missing_source_paths"]
                                               or scopes["inventory_extra_source_paths"])
    checklist = [
        ("entry-registration", "Follow the actual entry/registration and local caller; distinguish definitions from enabled paths."),
        ("earlier-rejection", "Inspect earlier rejects and validation order for each stimulus; record what prevents the selected branch."),
        ("condition-overlap", "Pair the literal stimulus with a reachable case that changes one deciding input or initial state. "
         "Trace the first differing guard and observable effect, including overlapping conditions and equality."),
        ("caller-return", "Trace return/error values back through callers; identify propagated, transformed, ignored and asynchronous results."),
        ("effect-observer", "Follow each selected occurrence through dispatch to the actual observer. Count callbacks reached and "
         "separate caller writes from callback effects, including changes committed before an error."),
        ("build-variants", "Inspect build/configuration selectors and consumers; retain unavailable variants and external peers as explicit gaps."),
    ]
    result = {"schema_version": 1, "status": "PENDING" if pending or unit_pending or issues or scopes["source_scope_incomplete"] else "NO_PENDING_WORK",
            "task": {"kind": "capability" if selected else "source-scope-reconciliation" if unmapped_paths or outside or not map_review else "navigation-checkpoint",
                     "capability": selected_id, "selection_reason": selection_reason,
                     "purpose": work_packet_text(selected_item.get("purpose", "Reconcile unresolved source scope or inspect the unchanged-work checkpoint.")),
                     "unit_ids": [unit["id"] for unit in selected_units],
                     "source_related_unit_ids": selected["source_related_unit_ids"] if selected else [],
                     "source_case_ids": [case.get("id") for case in cases],
                     "source_cases": [{"id": case.get("id"), "stimulus": work_packet_text(case.get("stimulus")),
                                       "path": case.get("path"), "reference": case.get("reference"),
                                       "finding_codes": [f["code"] for f in case_findings
                                                         if f.get("capability") == selected_id and f.get("case") == case.get("id")],
                                       **({"outcome_fields": case["outcome_fields"]} if "outcome_fields" in case else {})}
                                      for case in cases[:8]],
                     "unshown_source_case_ids": [case.get("id") for case in cases[8:]],
                     "checklist": [{"id": name, "action": action, "unit_ids": [unit["id"] for unit in selected_units],
                                    "source_case_ids": [case.get("id") for case in cases]} for name, action in checklist],
                     "next_artifacts": [{"path": behavior_document, "action": "Extend source-authored units in this existing inventory; draft every pending capability before polishing one unit."},
                                        {"path": map_document, "action": "Reconcile missing source cases/scope in the existing capability map; retain IDs and pending responsibilities."},
                                        {"path": p["paths"]["specs"], "action": "After source review, enrich the owning Requirement/Scenario and actual assertion mapping; preserve existing IDs."}],
                     "draft": work_packet_draft(behavior_document, selected_id, shown_units[0] if shown_units else None) if selected else None},
            "context": {**context, "units": cards, "unshown_unit_ids": [unit["id"] for unit in selected_units if unit["id"] not in shown_ids],
                        "unshown_dependency_ids": dependencies, "unknown_dependency_ids": sorted(set(dependencies) - set(by_unit)),
                        "decision_hazards": task_hazards[:24],
                        "unshown_decision_hazard_count": max(0, len(task_hazards) - 24),
                        "dependency_discovery": "NOT_ASSESSED: declared edges only; inspect callers, consumers and build variants."},
            "scope": scopes, "remaining_work": rows, "authority_issues": issues,
            "inputs": {"sha256": signature, "files": hashes, "policy_sha256": digest(dump(p).encode()),
                       "changed_since_capability_review": sorted(path for path, expected in map_review.get("sources", {}).items() if hashes.get(path) != expected),
                       "changed_since_behavior_review": sorted(path for path, expected in behavior_review.get("inputs", {}).items() if hashes.get(path) != expected)},
            "navigation": {"recorded": record, "same_inputs": same, "work_inputs_sha256": navigation_signature, "observed_capability_ids": sorted(seen),
                           "observation": "same-input-no-progress" if same else "new-input-observation",
                           "unvisited_accessible_pending_ids": [row["id"] for row in accessible if row["id"] not in seen],
                           "progress_claimed": False, "checkpoint": ".ai/runtime/behavior-work.json" if record else None},
            "meaning": "Bounded source-guided work, not semantic approval or a second fact ledger. All pending/blocked IDs remain in scope; no validators, tests, audits or acceptance gates are waived."}
    if checkpoint is not None: atomic(checkpoint_path, dump(checkpoint))
    return result


def baseline_challenge_packet(root, p, capability=None, max_source_bytes=24000, max_excerpts=16, output=None):
    """Bundle drafted Specs, bounded source excerpts and decision hazards into one self-contained reviewer packet."""
    if not 1 <= max_source_bytes <= 262144 or not 1 <= max_excerpts <= 64:
        raise KitError("Challenge packets allow 1..262144 source bytes and 1..64 excerpts")
    map_review = read_json(safe(root, ".ai/capability-coverage-review.json"), {})
    mapped = (
        read_json(safe(root, map_review["document"]), {})
        if map_review.get("document") and safe(root, map_review["document"]).is_file()
        else {}
    )
    capabilities = mapped.get("capabilities", []) if isinstance(mapped.get("capabilities"), list) else []
    if capability is not None:
        matched = next((item for item in capabilities if isinstance(item, dict) and item.get("id") == capability), None)
        if matched is None:
            raise KitError(f"Unknown capability ID: {capability}; use IDs from the recorded map")
        selected_caps = [matched]
    else:
        selected_caps = [item for item in capabilities if isinstance(item, dict) and item.get("status") != "excluded"]

    if selected_caps:
        scoped_sources = sorted({
            src
            for item in selected_caps
            for src in item.get("sources", [])
            if isinstance(src, str) and safe(root, src).is_file()
        })
    else:
        scoped_sources = sorted(capability_sources(root, p))

    all_spec_hashes = spec_hashes(root, p)
    all_records = current_spec_records(root, p)
    if capability is not None:
        declared_reqs = {
            req
            for req in selected_caps[0].get("requirements", [])
            if isinstance(req, str)
        }
        behavior_review = read_json(safe(root, ".ai/behavior-review.json"), {})
        behavior_document = behavior_review.get("document", p["paths"]["baseline"] + "/behavior-inventory.json")
        authored = read_json(safe(root, behavior_document), {}) if safe(root, behavior_document).is_file() else {}
        unit_spec_paths = set()
        for unit in authored.get("units", []) if isinstance(authored.get("units"), list) else []:
            if isinstance(unit, dict) and unit.get("capability") == capability:
                if isinstance(unit.get("spec_path"), str) and unit["spec_path"]:
                    unit_spec_paths.add(unit["spec_path"])
                if isinstance(unit.get("requirement"), str) and unit["requirement"]:
                    declared_reqs.add(unit["requirement"])
        scoped_spec_paths = sorted(
            path
            for path in all_spec_hashes
            if Path(path).parent.name == capability
            or path in unit_spec_paths
            or any(rec["path"] == path and rec["id"] in declared_reqs for rec in all_records)
        )
    else:
        scoped_spec_paths = sorted(all_spec_hashes)

    specs_map = {
        path: readback_spec_text(safe(root, path).read_text(encoding="utf-8"), True)
        for path in scoped_spec_paths
    }
    requirements_index = []
    for path in scoped_spec_paths:
        cap_name = Path(path).parent.name
        for rec in spec_records(specs_map[path], cap_name):
            if rec["section"] in {"REMOVED", "RENAMED"}:
                continue
            scenarios = [
                m.group(1).strip()
                for m in re.finditer(r"(?m)^#### Scenario:[ \t]*([^\n]+)", markdown_structure(rec["body"], comments=True))
            ]
            requirements_index.append({
                "id": rec["id"],
                "label": rec["label"],
                "path": path,
                "line": rec["line"],
                "scenarios": scenarios,
            })

    hashes = {path: digest(safe(root, path).read_bytes()) for path in scoped_sources}
    hazards = [
        h
        for path in scoped_sources
        for h in decision_hazards_for_source(
            path,
            safe(root, path).read_text(encoding="utf-8", errors="replace"),
            hashes[path],
        )
    ]
    requests = [
        {"path": h["path"], "reference": h["reference"], "origin": "hazard/" + h["kind"]}
        for h in hazards
    ]
    requests.extend({"path": path, "origin": "capability-source"} for path in scoped_sources)
    excerpts = work_packet_excerpts(root, requests, hashes, max_source_bytes, max_excerpts)

    stimuli = [
        {
            "capability": item.get("id"),
            "id": case.get("id"),
            "stimulus": work_packet_text(case.get("stimulus")),
            **({"outcome_fields": case["outcome_fields"]} if "outcome_fields" in case else {}),
        }
        for item in selected_caps
        for case in item.get("source_cases", [])
        if isinstance(case, dict) and isinstance(case.get("id"), str)
    ]

    packet = {
        "schema_version": 1,
        "status": "READY" if specs_map and scoped_sources else "PENDING",
        "capability": capability,
        "capabilities_in_scope": [
            {
                "id": item.get("id"),
                "kind": item.get("kind"),
                "purpose": work_packet_text(item.get("purpose", "")),
                "sources": item.get("sources", []),
                "requirements": item.get("requirements", []),
            }
            for item in selected_caps
        ],
        "specs": specs_map,
        "requirements": requirements_index,
        "stimuli": stimuli,
        "source_context": {
            **excerpts,
            "decision_hazards": hazards,
        },
        "inputs": {
            "sources": hashes,
            "specs": {path: digest(safe(root, path).read_bytes()) for path in scoped_spec_paths},
        },
        "response_contract": {
            "role": "fresh-source-challenger",
            "rules": [
                "Compare drafted Specification clauses directly against supplied source excerpts and decision_hazards.",
                "Return concrete findings only; do NOT rewrite Specification prose or supply unverified defaults.",
                "Vary one reachable deciding condition per claim (duplicate registration, callback reentrancy or self-removal, omitted versus explicit None, partial state commit before error) and report any divergence.",
            ],
            "output_schema": {
                "findings": [
                    {
                        "id": "CHAL-001",
                        "severity": "contradiction | missing-condition | omitted-surface | ambiguity",
                        "spec_path": "openspec/specs/<capability>/spec.md",
                        "requirement": "REQ-...",
                        "scenario": "Optional Scenario name",
                        "stimulus": "Concrete reachable input or call sequence",
                        "spec_implies": "Outcome implied by literal Specification text",
                        "source_outcome": "Outcome established from source",
                        "deciding_reference": "path:Lx-Ly",
                    }
                ]
            },
        },
        "meaning": "Source-isolated draft challenge input; excludes author self-grades and recorded source_outcome values. Creating this packet does not record an audit or certify behavior.",
    }

    if output is not None:
        out_path = safe(root, output)
        rel_out = out_path.relative_to(root).as_posix()
        if _is_protected_output_path(root, p, out_path):
            raise KitError("Refusing to overwrite production source or specification with a challenge packet")
        atomic(out_path, dump(packet))
        packet["output"] = rel_out
    return packet


GENERATION_STAGES = ("source", "spec", "challenge")
GENERATION_TASKS = ".ai/runtime/behavior-tasks.json"


@contextlib.contextmanager
def generation_lock(root):
    """The OS releases this short receipt lock even if a worker is killed during a CLI call."""
    path = safe(root, ".ai/runtime/locks/behavior-tasks.lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        if os.name == "nt":
            import msvcrt
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        yield


def generation_dependencies(root, units, unit_index, inventory):
    """Track the declared source dependencies, including cycles, without inferring a call graph."""
    pending = [key for u in units for key in u.get("depends_on", [])]
    seen = {u["id"] for u in units}
    dependencies = {}
    while pending:
        key = pending.pop()
        if key in seen:
            continue
        seen.add(key)
        if key not in unit_index:
            raise KitError(f"Inspect missing declared dependency {key}")
        unit = behavior_expand({**inventory, "units": [unit_index[key]]})["units"][0]
        anchors = unit.get("evidence", [])
        if not anchors or not all(behavior_anchor(root, e) for e in anchors):
            raise KitError(f"Inspect missing source evidence for dependency {key}")
        dependencies[key] = {"facts": [unit.get(k) for k in ("trigger", "condition", "outcome", "contract_facts")],
                             "evidence": anchors, "sources": {e["path"]: digest(safe(root, e["path"]).read_bytes()) for e in anchors}}
        pending.extend(unit.get("depends_on", []))
    return dependencies


def verified_challenge_counterexamples(root, p, item, owned, inputs, document):
    """Verify a fresh, frozen baseline-verify --counterexamples run for this capability's mapped probes."""
    plan = counterexample_plan_for_units(root, p, document, owned)
    mapped = [row for row in plan["rows"] if row["mapped"]]
    if not mapped:
        return {"required": 0, "verified": []}
    required_keys = sorted({(r["unit"], r["check"], r["case"], r["test"], r["reference"], r["assertion"]) for r in mapped})
    policy_path = safe(root, POLICY)
    expected_files = {POLICY: digest(policy_path.read_bytes()) if policy_path.is_file() else None, **inputs}
    test_hashes = {}
    for row in mapped:
        test_path = row["test"]
        if test_path not in test_hashes:
            candidate = safe(root, test_path)
            test_hashes[test_path] = digest(candidate.read_bytes()) if candidate.is_file() else None
            expected_files[test_path] = test_hashes[test_path]
    runs_dir = safe(root, ".ai/runtime/runs")
    if runs_dir.is_dir():
        for run_dir in sorted((d for d in runs_dir.iterdir() if d.is_dir()), key=lambda d: d.name, reverse=True):
            try:
                result = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
                run_inputs = json.loads((run_dir / "inputs.json").read_text(encoding="utf-8"))
            except (OSError, ValueError, TypeError, UnicodeError):
                continue
            if not isinstance(result, dict) or not isinstance(run_inputs, dict):
                continue
            if (result.get("report_kind") != "baseline-check-execution"
                    or (result.get("inputs") or {}).get("binding") != "UNCHANGED_DURING_RUN"):
                continue
            ce = result.get("counterexamples")
            if not isinstance(ce, dict) or ce.get("input_binding") != "FROZEN":
                continue
            run_files = run_inputs.get("files")
            if not isinstance(run_files, dict) or any(run_files.get(path) != sha for path, sha in expected_files.items()):
                continue
            passing = {
                (r.get("unit"), r.get("check"), r.get("case"), r.get("test"), r.get("reference"), r.get("assertion"))
                for r in ce.get("rows", [])
                if isinstance(r, dict) and r.get("mapped") is True and r.get("execution") == "PASS"
            }
            if all(key in passing for key in required_keys):
                return {"required": len(required_keys),
                        "verified": [[*key, test_hashes[key[3]], "PASS"] for key in required_keys]}
    return {"required": len(required_keys), "verified": None}


def generation_stage_evidence(root, item, units, specs, sources, dependencies, p=None, inventory_doc=None):
    """Inputs exclude the outputs being authored. Receipts depend on the previous stage."""
    inputs = {path: sources.get(path) for path in item["sources"]}
    if not inputs or any(value is None for value in inputs.values()):
        raise KitError("Reconcile unavailable production sources for this capability")
    units = sorted(units, key=lambda u: u["id"])
    source_facts = [{k: u.get(k) for k in ("id", "capability", "owner", "trigger", "condition", "outcome",
                                           "evidence", "depends_on", "contract_facts")} for u in units]
    samples = item.get("source_cases", [])
    validate_source_cases(root, item, sources)
    source_ready = bool(units) and (item["kind"] != "business" or bool(samples)) and all(
        all(isinstance(u.get(k), str) and u[k].strip() for k in ("trigger", "condition", "outcome"))
        and u.get("evidence") and all(behavior_anchor(root, e) and e["path"] in inputs for e in u["evidence"])
        for u in units)
    requirements = set(item.get("requirements", [])) | {u["requirement"] for u in units if u.get("requirement")}
    clauses = [(r["id"], r["path"], r["raw"]) for r in specs if r["id"] in requirements]
    spec_ready = bool(clauses) and len(clauses) == len(requirements) and {r[0] for r in clauses} == requirements
    locations = {(identity, path) for identity, path, _ in clauses}
    spec_ready = spec_ready and all(
        (u.get("requirement"), u.get("spec_path")) in locations
        or (u.get("disposition") == "baseline" and u.get("reason") and not u.get("requirement")) for u in units)
    bindings = [(u["id"], u.get("requirement"), u.get("spec_path"), u.get("reason") if not u.get("requirement") else None)
                for u in units]
    spec_ready = spec_ready and all(spec_scenarios(body) and re.search(r"\b(SHALL|MUST)\b", markdown_prose(body), re.I)
                                   for _, _, body in clauses)
    challenges = [(u["id"], u.get("challenge") or {}) for u in units]
    challenge_ready = bool(challenges) and all(
        isinstance(c, dict) and c.get("result") == "supported"
        and all(isinstance(c.get(k), str) and c[k].strip() for k in ("counterexample", "alternative", "reason"))
        for _, c in challenges)
    ce_gate = (verified_challenge_counterexamples(root, p, item, units, inputs,
                                              inventory_doc or p["paths"]["baseline"] + "/behavior-inventory.json")
               if p is not None else {"required": 0, "verified": []})
    missing_counterexamples = ce_gate["required"] > 0 and ce_gate["verified"] is None
    if ce_gate["required"] > 0:
        challenge_ready = challenge_ready and not missing_counterexamples
        challenge_output = [challenges, ce_gate["verified"]]
    else:
        challenge_output = challenges
    signature = digest(dump([item["id"], item["kind"], item["purpose"], inputs, dependencies]).encode())
    stages = {}
    for name, ready, output in (
            ("source", source_ready, [source_facts, sorted(samples, key=lambda c: c["id"])]),
            ("spec", spec_ready, [clauses, bindings]), ("challenge", challenge_ready, challenge_output)):
        before = signature
        signature = digest(dump([before, output]).encode())
        stages[name] = {"input": before, "result": signature, "ready": ready}
        if name == "challenge" and missing_counterexamples:
            stages[name]["missing_counterexamples"] = True
    return stages


def generation_attempt(task, row, action, stage, attempt, snapshot, units, samples):
    capability = row["capability"]
    ticket = None
    if stage not in row["stages"]:
        raise KitError(row.get("reason", "Task is unavailable"))
    history = task["attempts"].setdefault(stage, [])
    last = history[-1] if history else {}
    status = row["stages"][stage]
    timestamp = time.time()
    if action == "finish" and status == "current" and last.get("attempt") == attempt:
        return {"status": "RECORDED", "capability": capability, "stage": stage, "attempt": attempt,
                "elapsed_seconds": last["elapsed_seconds"]}
    if row["next_stage"] != stage:
        raise KitError("Select the first unfinished or stale stage for this capability")
    if action == "start" and status not in {"pending", "stale"}:
        raise KitError("Stage already started; use resume with its current attempt ID")
    if action in {"resume", "finish"} and (last.get("state") != "running" or attempt != last.get("attempt")):
        raise KitError("Attempt changed; inspect the current task status")
    if action == "resume":
        last.update(state="interrupted", superseded_at=timestamp, elapsed_seconds=None)
    if action in {"start", "resume"}:
        ticket = uuid.uuid4().hex
        history.append({"attempt": ticket, "state": "running", "started_at": timestamp, "input": snapshot["input"]})
    else:
        if stage == "challenge" and status == "running" and snapshot.get("missing_counterexamples"):
            raise KitError(
                f"Mapped counterexamples for capability '{capability}' lack a fresh passing execution; "
                "run 'ark baseline verify --counterexamples' against current source and test files before finishing challenge."
            )
        if status != "running" or not snapshot["ready"]:
            raise KitError("Inputs changed or stage evidence incomplete; inspect the artifacts and resume if inputs changed")
        last.update(state="finished", finished_at=timestamp, elapsed_seconds=round(max(0, timestamp - last["started_at"]), 3),
                    result=snapshot["result"])
        if stage == "source":
            task["units"] = sorted(set(task["units"]) | {u["id"] for u in units})
            task["cases"] = sorted(set(task["cases"]) | {c["id"] for c in samples})
    return {"status": "RECORDED", "capability": capability, "stage": stage, "attempt": ticket or attempt,
            "elapsed_seconds": history[-1].get("elapsed_seconds")}


def generation_tasks(root, p, action="status", capability=None, stage=None, attempt=None):
    """Record recoverable authoring work separately from the evidence and acceptance gates."""
    path = safe(root, GENERATION_TASKS)
    state = read_json(path, {"tasks": {}})
    tasks = state["tasks"]
    review = read_json(safe(root, ".ai/capability-coverage-review.json"), {})
    updating = action in {"start", "resume", "finish"}
    if not review or (not tasks and action != "open"):
        raise KitError("Record the capability map, then run baseline behavior-tasks open")
    map_path = safe(root, review["document"])
    map_bytes = map_path.read_bytes()
    mapped = json.loads(map_bytes)
    caps = {c["id"]: c for c in mapped["capabilities"]}
    if len(caps) != len(mapped["capabilities"]):
        raise KitError("Duplicate capability IDs in the current map")
    if updating:
        # Work on a single capability without hashing unrelated production modules.
        names = caps.get(capability, {}).get("sources", [])
        sources = {name: digest(safe(root, name).read_bytes()) for name in names
                   if safe(root, name).is_file() and is_behavior(name, p)
                   and any(under(name, prefix) for prefix in p["source_paths"])
                   and not any(under(name, prefix) for prefix in p["test_paths"]) and not excluded(name, p)}
        current_map = False
    else:
        sources = capability_sources(root, p)
        current_map = digest(map_bytes) == review["sha256"] and sources == review["sources"]
    behavior = read_json(safe(root, ".ai/behavior-review.json"), {})
    inventory = read_json(safe(root, behavior.get("document", p["paths"]["baseline"] + "/behavior-inventory.json")), {})
    units = inventory.get("units", [])
    specs = current_spec_records(root, p)
    unit_index = {u["id"]: u for u in units if isinstance(u, dict) and isinstance(u.get("id"), str)}
    groups = {key: [] for key in caps}
    for u in units:
        if not isinstance(u, dict) or not isinstance(u.get("id"), str):
            continue
        owner = u.get("capability")
        if isinstance(owner, str) and owner in groups:
            groups[owner].append(u)
        elif u.get("requirement"):
            for key, cap in caps.items():
                if u["requirement"] in cap.get("requirements", []):
                    groups[key].append(u)
    if action == "open":
        if not current_map:
            raise KitError("Re-record the changed map and production scope before opening or extending the denominator")
        for key, cap in caps.items():
            task = tasks.setdefault(key, {"attempts": {}, "units": [], "cases": [], "kind": cap["kind"]})
            task["units"] = sorted(set(task["units"]) | {u["id"] for u in groups[key]})
            task["cases"] = sorted(set(task["cases"]) | {c["id"] for c in cap.get("source_cases", [])})
    elif action != "status":
        if capability not in tasks or stage not in GENERATION_STAGES:
            raise KitError("Select a frozen capability ID and a source, spec or challenge stage")
    rows, evidence, ready_work, running = [], {}, [], []
    for key in ([capability] if updating else sorted(tasks)):
        task = tasks[key]
        cap = caps.get(key)
        history = task["attempts"]
        row = {"capability": key, "stages": {}, "attempts": history}
        rows.append(row)
        if cap is None:
            row.update(state="blocked", reason="Capability removed from the frozen scope")
            continue
        if cap.get("status") == "excluded" or cap.get("kind") != task["kind"]:
            reviewed_exclusion = current_map and task["kind"] == cap.get("kind") == "supporting" and bool(cap.get("reason"))
            row.update(state="excluded" if reviewed_exclusion else "blocked", reason=cap.get("reason") or "Reconcile changed scope")
            continue
        try:
            if (set(task["units"]) - {u["id"] for u in groups[key]}
                    or set(task["cases"]) - {c["id"] for c in cap.get("source_cases", [])}):
                raise KitError("Restore missing frozen behavior units or source cases")
            owned = behavior_expand({**inventory, "units": groups[key]})["units"]
            if len({u["id"] for u in owned}) != len(owned):
                raise KitError("Duplicate owned behavior unit IDs")
            dependencies = generation_dependencies(root, owned, unit_index, inventory)
            evidence[key] = generation_stage_evidence(
                root, cap, owned, specs, sources, dependencies,
                p=p, inventory_doc=behavior.get("document", p["paths"]["baseline"] + "/behavior-inventory.json"),
            )
        except (KitError, KeyError, TypeError, ValueError) as exc:
            row.update(state="blocked", reason=str(exc))
            continue
        pending = None
        for name in GENERATION_STAGES:
            previous = history.get(name, [])
            last = previous[-1] if previous else {}
            snapshot = evidence[key][name]
            if pending:
                status = "waiting"
            elif last.get("state") == "running":
                status = "running" if last["input"] == snapshot["input"] else "interrupted-input-changed"
            elif last.get("state") == "finished" and last["result"] == snapshot["result"] and snapshot["ready"]:
                status = "current"
            else:
                status = "stale" if previous else "pending"
            row["stages"][name] = status
            if pending is None and status != "current":
                pending = name
                entry = {"capability": key, "stage": name}
                if last.get("state") == "running":
                    running.append(dict(entry, attempt=last["attempt"]))
                else:
                    ready_work.append(entry)
        row.update(state=row["stages"][pending] if pending else "complete", next_stage=pending)
    if updating:
        result = generation_attempt(tasks[capability], rows[0], action, stage, attempt,
                                    evidence.get(capability, {}).get(stage), groups.get(capability, []),
                                    caps.get(capability, {}).get("source_cases", []))
        atomic(path, dump(state))
        return result
    if action == "open":
        atomic(path, dump(state))
    excluded_count = sum(r["state"] == "excluded" for r in rows)
    complete = sum(r["state"] == "complete" for r in rows)
    associated = {u["id"] for group in groups.values() for u in group}
    scope = {"map_current": current_map, "new_capability_ids": sorted(set(caps) - set(tasks)),
             "unassigned_units": sorted(set(unit_index) - associated),
             "invalid_or_duplicate_units": len(units) - len(unit_index),
             "unmapped_sources": sorted(set(sources) - {name for c in caps.values() for name in c.get("sources", [])}),
             "outside_sources": [name for f in source_scope_findings(root, p) for name in f["paths"]]}
    complete_scope = current_map and not any(v for k, v in scope.items() if k != "map_current")
    return {"status": "DRAFTS_COMPLETE" if rows and complete + excluded_count == len(rows) and complete_scope else "PENDING",
            "denominator": len(rows), "complete": complete, "excluded": excluded_count, "tasks": rows, "scope": scope,
            "next": min(ready_work, key=lambda e: GENERATION_STAGES.index(e["stage"]), default=None),
            "running": running, "meaning": "Stage receipts track authoring and wall time. Audit, readback and executed verification remain separate."}


def generation_admission(root, p):
    """Summarize an existing queue for whole-scope closure, without writing it."""
    if not safe(root, GENERATION_TASKS).exists():
        return None  # Existing installations may predate the optional authoring ledger.
    try:
        queue = generation_tasks(root, p)
    except (KitError, OSError, KeyError, ValueError, TypeError, AttributeError, IndexError) as exc:
        return {"status": "PENDING", "next": None, "running": [], "scope": {},
                "reason": f"Cannot read or revalidate the existing L2 queue: {exc}"}
    result = {key: queue[key] for key in ("status", "denominator", "complete", "excluded", "next", "running", "scope")}
    result["blocked"] = [{"capability": row["capability"], "reason": row["reason"]}
                         for row in queue["tasks"] if row["state"] == "blocked"]
    if any(value for key, value in queue["scope"].items() if key != "map_current") or not queue["scope"]["map_current"]:
        result["reason"] = "Review the changed capability map and production scope explicitly; preserve the frozen queue."
    elif queue["next"]:
        result["reason"] = "Continue the next available frozen capability stage."
    elif queue["running"]:
        result["reason"] = ("Waiting for active attempts and unresolved blocked capabilities." if result["blocked"]
                            else "Waiting for active attempts; resume only a confirmed interrupted attempt.")
    elif queue["status"] != "DRAFTS_COMPLETE":
        result["reason"] = "Resolve blocked capabilities without discarding frozen evidence."
    return result


def baseline_next(root, p, record=False, compact=False):
    """Derive recoverable work from existing authorities; do not create another ledger."""
    report = onboarding_status(root, p)
    stages = [
        ("verification", ("current-requirement-test", "behavior-assertion", "behavior-test-", "behavior-verification", "behavior-manual-"),
         "Inspect actual assertions and selected native cases; missing execution evidence does not call for rewriting a correct Spec."),
        ("project", ("project-entry", "openspec-config", "rule-source"), "Read project-entry/configuration guidance and reconcile the actual project inputs."),
        ("discover", ("discovery-", "capability-", "behavior-source", "baseline-unverified", "baseline-uninventoried", "baseline-removed"), "Run baseline discover; review listed production inputs, record module reviews, inspect contrasting paths and actual enablement, then reconcile candidates."),
        ("specify", ("behavior-", "spec-", "source-case"), "Review the affected behavior units and complete their current Requirement/Scenario outcomes."),
        ("readback", ("readback-",), "Freeze reader questions with readback-open, commit predictions, then adjudicate against source."),
        ("audit", ("source-audit", "onboarding-"), "Reopen source, record remaining findings, repair and recheck the affected scope."),
    ]
    tasks, assigned = [], set()
    for stage, prefixes, action in stages:
        selected = [item for item in report.get("findings", []) if item.get("code", "").startswith(prefixes) and item["code"] != "onboarding-l2-incomplete" and dump(item) not in assigned]
        if selected:
            task = {"stage": stage, "action": action, "findings": selected}
            if stage == "discover":
                task["source_review_pending"] = report.get("coverage", {}).get("source_review_pending", 0)
            tasks.append(task)
            assigned.update(dump(item) for item in selected)
    others = [item for item in report.get("findings", []) if dump(item) not in assigned
              and item.get("code") != "onboarding-l2-incomplete"]
    if others: tasks.append({"stage": "reconcile", "action": "Resolve the remaining concrete findings, retaining unavailable evidence as pending.", "findings": others})
    # Keep verification debt visible after accessible discovery/authoring work.
    tasks.sort(key=lambda task: task["stage"] == "verification")
    generation = report.get("generation")
    l2_pending = generation is not None and generation["status"] != "DRAFTS_COMPLETE"
    if l2_pending:
        tasks = [task for task in tasks if task["stage"] not in {"readback", "audit", "specify"}]
        tasks.insert(0, {"stage": "l2-generation", "action": generation["reason"],
                         "work": generation["next"], "running": generation["running"],
                         "blocked_count": len(generation.get("blocked", [])),
                         "findings": [item for item in report["findings"] if item["code"] == "onboarding-l2-incomplete"]})
    progress = None
    if record:
        path = safe(root, ".ai/runtime/onboarding-progress.json")
        previous = read_json(path, {})
        signature = digest(dump({"inputs": onboarding_inputs(root, p), "findings": report.get("findings", [])}).encode())
        repeated = previous.get("consecutive_unchanged", 0) + 1 if previous.get("fingerprint") == signature else 0
        progress = {"fingerprint": signature, "observed_at": now(), "consecutive_unchanged": repeated,
                    "observation": "unchanged" if repeated else "new-or-changed", "pending_stages": [t["stage"] for t in tasks],
                    "diagnostic": "Same inputs/findings observed repeatedly: finish a concrete source/evidence task or checkpoint the actual blocker; rerunning checks alone cannot advance work." if repeated >= 2 and tasks else None}
        atomic(path, dump(progress))
    if compact:
        summaries = [{"stage": t["stage"], "action": t["action"], "finding_count": len(t["findings"]), **({"source_review_pending": t["source_review_pending"]} if "source_review_pending" in t else {}), **({"work": t["work"], "running": t["running"], "blocked_count": t["blocked_count"]} if "work" in t else {})} for t in tasks]
        examples = [{k: (v[:300] + "…" if isinstance(v, str) and len(v) > 300 else v)
                     for k, v in item.items() if k in {"status", "code", "path", "unit", "candidate", "message"}}
                    for item in (tasks[0]["findings"][:5] if tasks else [])]
        return {"status": report["status"], "finding_count": len(report.get("findings", [])),
                "next": dict(summaries[0], examples=examples) if summaries else None,
                "remaining_stages": summaries, "progress": progress, "full_report": "ark baseline next",
                "meaning": "Bounded navigation only; all findings and acceptance conditions remain in the full report."}
    return {"status": report["status"], "next": tasks[0] if tasks else None, "remaining_stages": tasks, "progress": progress,
            "meaning": "Next work derived from current evidence; --record saves an observation checkpoint, never semantic approval or a timeout waiver."}


def baseline_spec_status(root, p, scope=None):
    """Check declared contract-to-current-spec handoff; never infer semantics from code."""
    documents = [item for item in knowledge_status(root, p, scope)["documents"]
                 if item["kind"] == "contract" and item["state"] != "obsolete"]
    findings, linked = baseline_orphan_findings(root, p, scope), set()
    records = current_spec_records(root, p)
    current = {item["id"]: item for item in records}
    if not documents:
        findings.append({"status": "PENDING", "code": "baseline-contract-missing",
                         "message": "No registered observable contracts in scope; inventory or module prose alone does not complete baseline specification."})
    for item in documents:
        document = item["document"]
        if item["freshness"] != "current":
            findings.append({"status": "PENDING", "code": "baseline-spec-stale", "path": document,
                             "message": "Refresh source/document/decision evidence before claiming current specification coverage."})
        requirements = item.get("promoted_to", [])
        if item["state"] != "promoted" or not requirements:
            findings.append({"status": "PENDING", "code": "baseline-spec-missing", "path": document,
                             "message": "Write or reuse source-backed current requirements, record the preservation decision and promote selected promises. Record defects/unknowns separately; do not silently approve them."})
        for identity in requirements:
            record = current.get(identity)
            if not record:
                findings.append({"status": "FAIL", "code": "baseline-spec-removed", "path": document,
                                 "message": f"Missing current requirement: {identity}"})
                continue
            references = re.findall(r"(?im)^Baseline:\s*`?([^\s`]+)", record["body"])
            if not any(reference.split('#', 1)[0] == document for reference in references):
                findings.append({"status": "PENDING", "code": "baseline-spec-evidence", "path": record["path"],
                                 "message": f"{identity} must cite Baseline: {document}; preserve native IDs and add the evidence link rather than duplicating the requirement."})
            linked.add(identity)
    spec_paths = None
    if scope:
        spec_paths = [safe(root, name) for name in sorted({record["path"] for record in records if record["id"] in linked})]
    review = read_json(safe(root, ".ai/behavior-review.json"), {})
    if review.get("linked_source_cases"):
        findings.extend(f for f in behavior_status(root, p)["findings"]
                        if f["code"] == "behavior-spec-review-required" and (not scope or f["requirement"] in linked))
    findings += specification_findings(root, p, spec_paths)
    verification_records = [item for item in records if item["id"] in linked]
    verification = requirement_test_findings(root, p, verification_records, current=True)
    if not verification_records:
        verification.append({"status": "PENDING", "code": "baseline-verification-no-targets",
                             "message": "No promoted current requirements were evaluated in this scope; an empty mapping check is not PASS."})
    return {"status": overall(findings + verification, []), "specification_status": overall(findings, []),
            "verification_status": overall(verification, []), "verification_requirement_count": len(verification_records),
            "verification_scope": "Promoted current requirements in the selected contract scope; excludes unpromoted clauses and business execution.",
            "contracts": [item["document"] for item in documents],
            "requirements": sorted(linked), "findings": findings + verification,
            "scope": "Registered contracts plus independently discovered contract files/current-spec contract references; test mapping is not execution.",
            "meaning": "Declared contract/spec links and verification mappings only; not semantic completeness, owner approval or executed business tests."}


def delivery_knowledge_findings(root, p, scope, scope_exclusions=()):
    if not scope:
        return []
    return [{"status": "PENDING", "code": "knowledge-stale", "path": item["document"],
             "message": f"Recheck affected knowledge {item['document']} against {item['changed']}; refresh its declaration or explicitly retire it with a decision. Original snapshots stay immutable."}
            for item in knowledge_status(root, p, scope, scope_exclusions)["documents"] if item["freshness"] == "stale"]


def knowledge_transition(root, p, document, reviewer, decision, requirements=None, obsolete=False):
    base = p["paths"]["baseline"]
    index = read_json(safe(root, base + "/knowledge.json"))
    if document not in index["documents"]:
        raise KitError("Register source-backed knowledge before transitioning it")
    artifact = safe(root, decision)
    if not reviewer.strip() or not artifact.is_file() or not artifact.read_bytes().strip():
        raise KitError("An actual accepted decision/compatibility artifact and reviewer are required")
    if not obsolete:
        status = next(item for item in knowledge_status(root, p)["documents"] if item["document"] == document)
        if status["freshness"] != "current":
            raise KitError("Refresh stale source/document evidence before promotion")
        current = current_requirement_ids(root, p)
        if not requirements or not set(requirements).issubset(current):
            raise KitError("Promotion must name real current requirement declarations")
    item = index["documents"][document]
    item.update(state="obsolete" if obsolete else "promoted", promoted_to=[] if obsolete else requirements,
                decision=decision, decision_sha256=digest(artifact.read_bytes()), decision_reviewer=reviewer)
    event = {"document": document, "record": item, "decision_text": artifact.read_text(encoding="utf-8"), "recorded_at": now(), "meaning": "Recorded decision; authority and semantic quality require review"}
    event_path = evidence_root(p) + "/transitions/" + digest(dump(event).encode()) + ".json"
    transact(root, {base + "/knowledge.json": dump(index), event_path: dump(event)})
    baseline_index_refresh(root, p)
    return {"status": "PASS", "state": item["state"], "document": document, "meaning": event["meaning"]}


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

    def inspect(relative):
        if not isinstance(relative, str) or relative in checked:
            return
        checked.add(relative)
        if not re.fullmatch(re.escape(review_root) + r"/[0-9a-f]{64}", relative):
            return
        try:
            receipt = read_json(fingerprint_file(root, relative + "/record.json"))
            if not isinstance(receipt, dict):
                return
            document = receipt.get("document")
            current = registry.get(document, {})
            if (receipt.get("kind") != "module" or receipt.get("state") != "reviewed"
                    or receipt.get("snapshot") != relative or not isinstance(current, dict)
                    or current.get("kind") != "module" or current.get("state") == "obsolete"):
                return
            values = {key: value for key, value in receipt.items() if key not in {"snapshot", "source_ref"}}
            if digest(dump(values).encode()) != relative.rsplit("/", 1)[-1]:
                return
            sources = receipt.get("sources")
            reviewer, doc_sha = receipt.get("reviewer"), receipt.get("document_sha256")
            if not isinstance(sources, dict) or not isinstance(reviewer, str) or not isinstance(doc_sha, str):
                return
            matches = {(path, source_sha, document, doc_sha, reviewer)
                       for path, source_sha in sources.items() if isinstance(source_sha, str)} & remaining
            if not matches:
                return
            # Older knowledge writers stored text with universal-newline conversion.
            # The record binds the raw original doc SHA; accept the exact raw or its
            # normalized UTF-8 document snapshot, not arbitrary replacement bytes.
            snapshot = fingerprint_file(root, relative + "/document.md")
            if not snapshot.is_file() or digest(snapshot.read_bytes()) not in document_hashes[document]:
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


def change_directories(root, p, archived=False):
    base = safe(root, p["paths"]["changes"])
    parents = [base] + ([base / "archive"] if archived else [])
    return sorted(path for parent in parents if parent.is_dir() for path in parent.iterdir()
                  if path.is_dir() and path.name != "archive" and
                  ((path / "ark.json").is_file() or (path / "proposal.md").is_file()))


def change_is_archived(root, p, directory):
    return directory.parent == safe(root, p["paths"]["changes"]) / "archive"


def proposal_field(proposal, name):
    """Read a single visible, line-oriented declaration in the native proposal."""
    visible = re.sub(r"<!--.*?(?:-->|\Z)", "", markdown_structure(proposal), flags=re.S)
    values = re.findall(rf"(?mi)^{re.escape(name)}:[ \t]*(.+?)[ \t]*$", visible)
    if len(values) > 1:
        raise KitError(f"Multiple {name}: fields in one proposal")
    return values[0].strip() if values else ""


def workflow_document(root, directory, name):
    """A native wrapper may cite one existing repository-local design or task document."""
    wrapper = fingerprint_file(root, (directory / name).relative_to(root).as_posix())
    if not wrapper.is_file():
        return "", None
    content = wrapper.read_text(encoding="utf-8")
    source = proposal_field(content, "Workflow-Source").strip("`")
    if not source:
        return content, None
    path = fingerprint_file(root, source)
    if not path.is_file() or path.suffix.lower() != ".md" or path == wrapper:
        raise KitError(f"{name} requires an existing distinct Markdown Workflow-Source: {source}")
    extra = path.read_text(encoding="utf-8")
    if not extra.strip() or proposal_field(extra, "Workflow-Source"):
        raise KitError(f"{name} Workflow-Source must contain the actual design or plan: {source}")
    return content + "\n" + extra, source


def proposal_scope_role(label):
    label = " ".join(label.casefold().replace("-", " ").split())
    if label in {"scope", "in scope", "scope and observable changes"}:
        return "declared"
    if label in {"out of scope", "not in scope", "non goals"}:
        return "excluded"
    return "context"


def proposal_scope_sections(proposal):
    parts = {"declared": [], "excluded": [], "context": []}
    sections = []
    continuation = None
    has_declaration = False
    for line in markdown_structure(proposal, comments=True, inline=False).splitlines():
        heading = re.match(r"^ {0,3}(#{1,6})[ \t]+(.+?)\s*#*\s*$", line)
        if heading:
            level = len(heading[1])
            sections = [section for section in sections if section[0] < level]
            title, _, inline_paths = heading[2].partition(":")
            role = proposal_scope_role(title)
            sections.append((level, role))
            if any(item[1] == "excluded" for item in sections):
                parts["excluded"].append(inline_paths)
            elif role == "declared":
                has_declaration = True
                parts["declared"].append(inline_paths)
            continuation = None
            continue
        roles = {role for _, role in sections}
        if "excluded" in roles:
            parts["excluded"].append(line)
            continue
        field = re.match(r"^\s*(?:[-+*]\s+)?(?:\*\*)?([A-Za-z][A-Za-z -]*?)(?:\*\*)?:"
                         r"(?:\*\*)?\s*(.*)$", line)
        role = proposal_scope_role(field[1]) if field else "context"
        if role != "context":
            has_declaration |= role == "declared"
            parts[role].append(field[2])
            continuation = role if not field[2] else None
            continue
        if continuation and re.match(r"^\s*[-+*]\s+", line):
            parts[continuation].append(line)
            continue
        if line.strip():
            continuation = None
        parts["declared" if "declared" in roles else "context"].append(line)
    return parts, has_declaration


def proposal_scope_paths(root, p, proposal, ref, *, legacy=False):
    parts, has_declaration = proposal_scope_sections(proposal)
    historical_modes, stable, contextual, inferred = {}, set(), set(), {}
    def historical_mode(path):
        if path not in historical_modes:
            raw = git(root, "--literal-pathspecs", "ls-tree", "-z", ref, "--", path.as_posix())
            historical_modes[path] = raw.split(b" ", 1)[0] if raw else None
        return historical_modes[path]

    def paths(lines, declared, exclusions=()):
        result = set()
        known_sources = None
        for raw in re.findall(r"(?<![\\`])`([^`\n]+)`(?!`)", "\n".join(lines)):
            candidate = raw.strip().rstrip("/")
            try:
                path = repository_path(candidate)
            except KitError:
                continue
            relative = path.as_posix()
            if excluded(relative, p) or not in_scope(relative, (".",), exclusions):
                continue
            if legacy and ref and has_historical_symlink(path):
                continue
            # Legacy proposals may cite known bare paths. Path-shaped references
            # and explicit declarations have stable identity even before creation.
            path_shaped = re.fullmatch(r"[\w./-]+", candidate) and (path.suffix or "/" in candidate)
            if declared or path_shaped or raw.endswith("/") or not is_behavior(relative):
                result.add(relative)
                if not declared:
                    stable.add(relative)
            else:
                contextual.add(relative)
                if ref and not has_historical_symlink(path):
                    source = "tree" if historical_mode(path) is not None else None
                    if not source:
                        if known_sources is None:
                            known_sources = committed_source_ledger(root, ref)
                        if relative in known_sources:
                            source = "ledger"
                    if source:
                        result.add(relative)
                        inferred[relative] = source
        return result

    def has_historical_symlink(path):
        return any(historical_mode(part) == b"120000" for part in (path, *path.parents)
                   if part != PurePosixPath("."))

    omitted = paths(parts["excluded"], declared=True)
    included = paths(parts["declared" if has_declaration else "context"], declared=has_declaration,
                     exclusions=() if has_declaration or legacy else omitted)
    if not legacy:
        contextual.difference_update(path for path in tuple(contextual) if in_scope(path, stable, omitted))
    return included, omitted, contextual, inferred


def proposal_scope_metadata(p, included, omitted):
    remaining = {path for path in included if in_scope(path, included, omitted)}
    # The stored prefix list and exclusions together express an empty range.
    scope = remaining or included or p.get("source_paths", ["."])
    return {"scope": sorted(set(scope)), "scope_source": "proposal" if included else "repository",
            **({"scope_exclusions": sorted(omitted)} if omitted else {})}


def effective_scope_roots(scope, exclusions):
    roots = {path for path in scope if in_scope(path, (".",), exclusions)}
    return {path for path in roots if not any(other != path and under(path, other) for other in roots)}


def file_change_scope(root, p, proposal, ref=None, *, details=False):
    included, omitted, contextual, inferred = proposal_scope_paths(root, p, proposal, ref)
    metadata = proposal_scope_metadata(p, included, omitted)
    if not included:
        roots = effective_scope_roots(metadata["scope"], omitted)
        if len(roots) == 1:
            contextual.difference_update(roots)
    if details:
        paths = sorted(inferred.keys() & set(metadata["scope"])) if included else []
        metadata.update(scope_contextual=sorted(contextual), scope_inferences=paths,
                        scope_inference_sources={path: inferred[path] for path in paths})
    return metadata


def file_change_metadata(root, p, directory, *, recovered_scope=None):
    """Read ordinary change documents; no toolkit-owned lifecycle or sidecar is needed."""
    archived = change_is_archived(root, p, directory)
    name = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", directory.name) if archived else directory.name
    proposal = (directory / "proposal.md").read_text(encoding="utf-8")
    deltas = list(directory.glob("specs/**/*.md"))
    kind = proposal_field(proposal, "Kind")
    records = [item for path in deltas for item in spec_records(path.read_text(encoding="utf-8"), path.parent.name)]
    removed = [item["id"] for item in records if item["section"] == "REMOVED"]
    scope, scope_unverified = recovered_scope, False
    runtime_receipt_unverified = False
    scope_revision = native_scope_revision(root) if scope is None else None
    if scope is None and archived:
        relative = (directory / "proposal.md").relative_to(root).as_posix()
        ref = recorded_paths(root, relative).get(relative)
        archived_proposal = git_file(root, ref, relative) if ref else (directory / "proposal.md").read_bytes()
        scope, _ = archived_native_scope(root, directory, archived_proposal, ref,
                                        native_scope_legacy_claim(root, directory, name, ref))
        runtime_receipt_unverified = legacy_runtime_receipt_unverified(root, directory, name, ref)
        if ref or (directory / NATIVE_SCOPE_ACCEPTANCE).is_file() or native_delivery_expected(root, directory):
            scope_revision = None
            scope_unverified = scope is None
    return {"schema_version": 1, "id": name, "kind": kind or ("feature" if deltas else "unclassified"),
            **(scope or file_change_scope(root, p, proposal, scope_revision, details=True)),
            "scope_unverified": scope_unverified,
            **({"runtime_receipt_unverified": True} if runtime_receipt_unverified else {}),
            "scope_revision": scope_revision, "requirements": sorted({item["id"] for item in records} | set(proposal_field(proposal, "Current-Requirements").split())),
            "removed_requirements": sorted(set(removed)), "state": "complete" if archived else "draft", "origin": "files"}


def change_at(root, p, change):
    if not ID.fullmatch(change or ""):
        raise KitError("Change ID must be lowercase words separated by hyphens")
    directory = safe(root, p["paths"]["changes"] + "/" + change)
    if not directory.exists():
        matches = []
        for path in change_directories(root, p, archived=True):
            if change_is_archived(root, p, path) and re.sub(r"^\d{4}-\d{2}-\d{2}-", "", path.name) == change:
                matches.append(path)
        if len(matches) != 1:
            raise KitError(f"Expected one active/archived change with ID {change}; found {len(matches)}")
        directory = matches[0]
    metadata = read_json(directory / "ark.json") if (directory / "ark.json").is_file() else file_change_metadata(root, p, directory)
    allowed_kinds = {"feature", "fix", "refactor", "maintenance", "docs"}
    if not (directory / "ark.json").is_file():
        allowed_kinds.add("unclassified")
    if metadata.get("id") != change or metadata.get("kind") not in allowed_kinds:
        raise KitError(f"Invalid change metadata: {change}")
    if not isinstance(metadata.get("scope"), list) or not metadata["scope"]:
        raise KitError(f"Change scope is missing: {change}")
    scope_exclusions = metadata.get("scope_exclusions", [])
    if not isinstance(scope_exclusions, list):
        raise KitError(f"Change scope exclusions must be a list: {change}")
    for relative in [*metadata["scope"], *scope_exclusions]:
        if relative != ".":
            safe(root, relative)
    if not isinstance(metadata.get("requirements", []), list) or any(not isinstance(x, str) or not x.strip() for x in metadata.get("requirements", [])):
        raise KitError(f"Malformed requirement ID in {change}")
    removed = metadata.get("removed_requirements", [])
    if not isinstance(removed, list) or not set(removed).issubset(metadata.get("requirements", [])):
        raise KitError("removed_requirements must be a subset of the affected requirements")
    return directory, metadata


def new_change(root, p, change, kind, scope, requirements, removed=None):
    if not ID.fullmatch(change):
        raise KitError("Use a lowercase hyphenated change ID")
    base = p["paths"]["changes"] + "/" + change
    if safe(root, base).exists():
        raise KitError(f"Change already exists: {change}")
    for path in safe(root, p["paths"]["changes"] + "/archive").glob("*/ark.json"):
        if read_json(path).get("id") == change:
            raise KitError(f"Change ID was already archived: {change}")
    for relative in scope:
        if relative != ".":
            safe(root, relative)
    if any(not REQ.fullmatch(x) for x in requirements):
        raise KitError("Requirements must use REQ-UPPERCASE-001 identifiers")
    if not set(removed or []).issubset(requirements):
        raise KitError("Removed requirements must also be listed as affected requirements")
    metadata = {"schema_version": 1, "id": change, "kind": kind, "scope": scope, "requirements": requirements, "removed_requirements": removed or [], "state": "draft", "created_at": now()}
    writes = {base + "/ark.json": dump(metadata)}
    for template, name in (("proposal.md", "proposal.md"), ("tasks.md", "tasks.md"), ("design.md", "design.md")):
        writes[base + "/" + name] = (ASSETS / "templates" / template).read_text(encoding="utf-8").replace("{{CHANGE}}", change)
    if kind in {"feature", "fix", "refactor"}:
        writes[base + "/specs/change/spec.md"] = (ASSETS / "templates" / "delta.md").read_text(encoding="utf-8").replace("{{REQUIREMENTS}}", ", ".join(requirements) or "REQ-EXAMPLE-001")
    transact(root, writes)
    return {"status": "PENDING", "change": change, "state": "draft", "path": base}


def git_diff_entries(root, *revisions, optional=False, env=None):
    if env is None:
        env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}
    raw = git(root, "diff", "--no-ext-diff", "--no-textconv", "--find-renames=50%", "--name-status", "-z",
              *revisions, "--", optional=optional, env=env)
    if raw is None:
        return None
    columns = iter(raw.decode("utf-8").split("\0")[:-1])
    entries = []
    for status in columns:
        path = next(columns)
        if status.startswith("C"):
            path = next(columns)
        paths = (path, next(columns)) if status.startswith("R") else (path,)
        entries.append((status[0], paths))
    return entries


def worktree_diff_entries(root, optional, env=None):
    entries = git_diff_entries(root, "HEAD", optional=optional, env=env)
    if entries is None:
        # Before the first commit there is no HEAD tree to compare.
        return ((git_diff_entries(root, "--cached", optional=True, env=env) or [])
                + (git_diff_entries(root, optional=True, env=env) or []))
    return entries


def diff_with_untracked(root, comparison, untracked, optional):
    """Let Git detect unstaged moves without changing the real index or object store."""
    index = root / os.fsdecode(git(root, "rev-parse", "--git-path", "index").rstrip(b"\n"))
    repository_objects = root / os.fsdecode(git(root, "rev-parse", "--git-path", "objects").rstrip(b"\n"))
    with tempfile.TemporaryDirectory(prefix="ark-diff-") as temporary:
        scratch = Path(temporary)
        objects = scratch / "objects"
        (objects / "info").mkdir(parents=True)
        (objects / "info/alternates").write_bytes(os.fsencode(repository_objects.resolve()) + b"\n")
        if index.is_file():
            shutil.copyfile(index, scratch / "index")
        pathspec = scratch / "untracked"
        # Embedded repositories appear as untracked directories, not file pairs.
        files = [path for path in untracked.split(b"\0") if path and not path.endswith(b"/")]
        pathspec.write_bytes(b"".join(path + b"\0" for path in files))
        env = {**os.environ, "GIT_INDEX_FILE": str(scratch / "index"),
               "GIT_OBJECT_DIRECTORY": str(objects), "GIT_OPTIONAL_LOCKS": "0"}
        if files:
            git(root, "--literal-pathspecs", "-c", "core.splitIndex=false", "-c", "core.fsmonitor=false",
                "add", "--intent-to-add", f"--pathspec-from-file={pathspec}", "--pathspec-file-nul", env=env)
        worktree = worktree_diff_entries(root, optional, env=env)
        combined = git_diff_entries(root, comparison, optional=optional, env=env) if comparison else []
        return worktree, combined or []


def changed_diff(root, base=None, *, comparison=None, required=False):
    """Return changed paths plus the source/destination pairs Git can substantiate."""
    optional = not (base or required)
    if base:
        comparison = git(root, "merge-base", base, "HEAD").decode().strip()
    committed = (git_diff_entries(root, comparison, "HEAD", optional=optional) or []) if comparison else []
    worktree = worktree_diff_entries(root, optional)
    untracked = git(root, "ls-files", "--others", "--exclude-standard", "-z", optional=not required) or b""
    # Adjacent comparisons preserve staged and committed changes. The combined
    # view can pair a move whose two endpoints straddle these boundaries.
    if untracked and any(status == "D" for status, _ in committed + worktree):
        worktree, combined = diff_with_untracked(root, comparison, untracked, optional)
    else:
        combined = (git_diff_entries(root, comparison, optional=optional) or []) if committed and worktree else []
    entries = committed + worktree
    paths = {path for _, names in entries for path in names}
    paths.update(path for path in untracked.decode("utf-8").split("\0") if path)
    renames = {names for status, names in entries + combined if status == "R" and all(path in paths for path in names)}
    return sorted(paths), sorted(renames)


def changed_files(root, base=None, *, comparison=None):
    return changed_diff(root, base, comparison=comparison)[0]


def context_key(root, session="default"):
    # Worktree root is included; branch changes cannot borrow another task pointer.
    branch = git(root, "symbolic-ref", "--short", "HEAD", optional=True)
    return digest((str(root.resolve()) + "\0" + (branch.decode().strip() if branch else "detached") + "\0" + session).encode())[:24]


def activate(root, change, session="default"):
    relative = f".ai/runtime/contexts/{context_key(root, session)}.json"
    branch = (git(root, "symbolic-ref", "--short", "HEAD", optional=True) or b"detached").decode().strip()
    atomic(safe(root, relative), dump({"change": change, "session": session, "branch": branch, "activated_at": now()}))
    return relative


def active(root, session="default", *, require_identity=False):
    path = safe(root, f".ai/runtime/contexts/{context_key(root, session)}.json")
    if not require_identity:
        return read_json(path, {}).get("change")
    try:
        pointer = document_policy_json(path.read_bytes())
    except FileNotFoundError:
        return None
    change = pointer.get("change") if isinstance(pointer, dict) else None
    branch = (git(root, "symbolic-ref", "--short", "HEAD", optional=True) or b"detached").decode().strip()
    if (not isinstance(change, str) or not ID.fullmatch(change)
            or pointer.get("session") != session or pointer.get("branch") != branch):
        raise KitError("The active Change pointer has missing or inconsistent identity. Activate the intended Change again.")
    return change


def specification_findings(root, p, paths=None):
    findings, seen, purposes = [], {}, {}
    paths = list(paths) if paths is not None else sorted(safe(root, p["paths"]["specs"]).glob("**/*.md"))
    for path in paths:
        relative = path.relative_to(root).as_posix()
        text = safe(root, relative).read_text(encoding="utf-8")
        records = spec_records(text, path.parent.name)
        def issue(status, code, message, line=1):
            findings.append({"status": status, "code": code, "path": relative, "line": line, "message": f"{relative}:{line}: {message}"})
        structured = markdown_structure(text)
        if path.name == "spec.md" or records:
            for line_number, line_text in enumerate(text.splitlines(), 1):
                if SPEC_CODE_LOCATION.search(line_text):
                    issue("FAIL", "spec-source-line-reference",
                          "Move the code line citation to Baseline or audit evidence. Keep the observable behavior and stable contract link here.",
                          line_number)
        if path.name == "spec.md" and path.is_relative_to(safe(root, p["paths"]["specs"])):
            purpose = re.search(r"(?ms)^## Purpose\s*\n(.*?)(?=^## |\Z)", structured)
            value = re.sub(r"\s+", " ", purpose.group(1)).strip() if purpose else ""
            if value:
                if value in purposes and purposes[value] != relative:
                    issue("PENDING", "spec-repeated-purpose", f"Capability Purpose repeats {purposes[value]}; explain this capability's actual responsibility, not shared scope boilerplate.")
                purposes[value] = relative
        if path.name == "spec.md" and not records:
            issue("PENDING", "spec-empty", "Declare observable requirements or valid native renames.")
        for item in records:
            identifier, body, line = item["id"], item["body"], item["line"]
            if item["section"] != "RENAMED":
                if identifier in seen:
                    issue("FAIL", "duplicate-requirement", f"{identifier} also declared in {seen[identifier]}", line)
                seen[identifier] = relative
            if item["section"] == "REMOVED":
                if not re.search(r"(?i)(reason|migration|原因|迁移)", body):
                    issue("PENDING", "removal-rationale", f"Explain removal and compatibility of {identifier}.", line)
                continue
            if item["section"] == "RENAMED":
                continue
            if not re.search(r"\b(SHALL|MUST|SHOULD)\b|必须|应当", markdown_prose(body)):
                issue("FAIL", "requirement-wording", f"{identifier} needs an observable normative statement.", line)
            scenarios = re.split(r"(?m)^#### Scenario:[^\n]*\n", body)[1:]
            if not scenarios or any(not re.search(r"\bWHEN\b|当", scenario, re.I) or not re.search(r"\bTHEN\b|则", scenario, re.I) for scenario in scenarios):
                issue("FAIL", "scenario-conditions", f"{identifier} needs named scenarios with WHEN and THEN.", line)
            verification = re.search(r"(?im)^Verification:\s*(.+)$", body)
            if verification and not re.match(r"(automated|manual|external)\b", verification.group(1), re.I):
                issue("FAIL", "verification-type", f"{identifier}: use automated, manual or external verification.", line)
            normative = body.split("#### Scenario:", 1)[0]
            normative = re.sub(r"(?m)^### Requirement:[^\n]*$", "", normative)
            normative = re.sub(r"(?m)^(?:Verification|Source|Baseline|Decision|Depends-On):[^\n]*$", "", normative).strip()
            pointer = re.fullmatch(r"(?is)(?:the )?(?:system|service)\s+(?:SHALL|MUST)\s+(?:follow|implement|use|preserve)\s+(?:the |all |existing )*(?:(?:behavior|rules|contract|requirements)\s+(?:described in|defined in|in|from)\s+.*(?:baseline|source document).*|(?:baseline|source document)[\w\s/`.:-]*(?:rules|contract|requirements|behavior))[.]?", normative)
            pointer = pointer or re.fullmatch(r"(?is)(?:系统|服务)\s*(?:SHALL|MUST|必须|应当|应)\s*(?:遵循|沿用|按照|按|参照|参考)\s*[^。\n]*(?:Baseline|基线|契约文档|源码说明)[^。\n]*(?:规则|约定|要求|处理|执行)[。.]?", normative)
            if pointer:
                issue("PENDING", "spec-delegated-body", f"{identifier}: state the observable rules and outcomes in the spec; Baseline is provenance, not a substitute for the promise.", line)
            if path.is_relative_to(safe(root, p["paths"]["specs"])):
                for dependencies in re.findall(r"(?im)^Depends-On:\s*(.+)$", body):
                    for dependency in REQ.findall(dependencies):
                        if dependency not in current_requirement_ids(root, p):
                            issue("PENDING", "spec-missing-owner", f"{identifier}: dependency {dependency} is not current; do not delegate a required payload/contract to an uncreated capability.", line)
            for match in re.finditer(r"(?im)^(?:Source|Baseline|Decision):\s*\x60?([^\s\x60]+)", body):
                reference = re.sub(r":L?\d+(?:[-:]L?\d+)*$", "", match.group(1).split("#", 1)[0])
                if "://" in reference:
                    continue
                try:
                    exists = safe(root, reference).is_file()
                except KitError:
                    exists = False
                if not exists:
                    issue("FAIL", "broken-evidence-link", f"Missing referenced evidence: {reference}", line)
        for section in re.split(r"(?m)^## ", structured):
            if section.startswith("RENAMED Requirements"):
                tags = re.findall(r"(?m)^\s*-?\s*(FROM|TO):", section)
                if not tags or len(tags) % 2 or any(tag != ("FROM" if i % 2 == 0 else "TO") for i, tag in enumerate(tags)):
                    issue("FAIL", "rename-pairs", "Native renames require alternating FROM and TO pairs.")
    return findings


def requirement_test_findings(root, p, records, current=False, change=None):
    """Check every effective promise, including ones absent from the selected delta."""
    findings = []
    tests = "\n".join(safe(root, name).read_text(encoding="utf-8", errors="replace")
                      for name in inventory_files(root, p) if Path(name).suffix.lower() in TEST_SOURCE_SUFFIXES
                      and any(under(name, prefix) for prefix in p["test_paths"]))
    for item in records:
        if item["section"] in {"REMOVED", "RENAMED"}:
            continue
        identifier = item["id"]
        declared = re.search(r"(?im)^Verification:\s*(automated|manual|external)\b", item["body"])
        mapping = p.get("requirements", {}).get(identifier, {})
        if not current and change:
            mapping = mapping.get("targets",{}).get(change,mapping)
        kind = mapping.get("type", declared.group(1).lower() if declared else "automated")
        if declared and kind != declared.group(1).lower():
            findings.append({"status": "FAIL", "code": "requirement-verification", "path": item.get("path"),
                             "line": item.get("line", 1), "message": f"{identifier}: check mapping must preserve declared Verification: {declared.group(1).lower()}."})
            continue
        checks = {check["name"] for check in p["checks"] if check.get("required", True)
                  and "delivery" in check.get("phases", ["ready", "delivery"])
                  and check.get("type", "command") == ("command" if kind == "automated" else kind)}
        mapped = bool(mapping.get("checks")) and set(mapping["checks"]).issubset(checks)
        referenced = bool(re.search(r"(?<![\w-])" + re.escape(identifier) + r"(?![\w-])", tests))
        if kind == "automated" and (mapped or referenced) or kind in {"manual", "external"} and mapped:
            continue
        code = "requirement-test" if kind == "automated" else "requirement-check"
        findings.append({"status": "PENDING", "code": "current-" + code if current else code,
                         "path": item.get("path"), "line": item.get("line", 1),
                         "message": f"{identifier} needs {'a test-source reference or explicit required delivery check mapping' if kind == 'automated' else 'an explicit required ' + kind + ' delivery check mapping'}; textual references do not certify assertion quality."})
    return findings


def current_test_findings(root, p):
    return requirement_test_findings(root, p, current_spec_records(root, p), current=True)


def adr_status(text):
    match = re.search(r"(?m)^[ \t]*(?:[-*][ \t]+)?(?:\*\*Status:\*\*|(?:\*\*)?Status(?:\*\*)?:)[ \t]*(.+?)[ \t]*$", markdown_structure(text))
    return (match.group(1).strip().strip("`"), match.start(), match.end()) if match else None


def adr_body(text):
    status = adr_status(text)
    return text[:status[1]] + "Status:" + text[status[2]:] if status else text


def engineering_relations(root, p):
    findings = []
    current = current_requirement_ids(root, p)
    for directory in change_directories(root, p, archived=True):
        if not change_is_archived(root, p, directory):
            continue
        for path in directory.glob("specs/**/*.md"):
            for item in spec_records(path.read_text(encoding="utf-8"), path.parent.name):
                if item["section"] == "REMOVED" and item["id"] in current:
                    findings.append({"status": "FAIL", "code": "retired-id-reuse", "path": path.relative_to(root).as_posix(),
                                     "message": f"Retired requirement remains/reappears current: {item['id']}"})
    numbers, adrs = {}, []
    for path in sorted(safe(root, p["paths"]["adr"]).glob("[0-9]*.md")):
        number = int(re.match(r"\d+", path.name).group())
        if number in numbers:
            findings.append({"status": "FAIL", "code": "adr-number", "message": f"Duplicate ADR number: {path.name}, {numbers[number]}"})
        numbers[number] = path.name
        adrs.append((number, path, path.read_text(encoding="utf-8")))
    for number, path, text in adrs:
        status = adr_status(text)
        if not status or not re.match(r"(Proposed|Accepted|Rejected|Deprecated|Superseded)\b", status[0]):
            findings.append({"status": "FAIL", "code": "adr-status", "message": f"Declare an ADR lifecycle status: {path.relative_to(root)}"})
        elif status[0].startswith("Superseded"):
            target = re.search(r"(?:ADR[- ]|by\s+)(\d+)", status[0], re.I)
            if not target or int(target.group(1)) not in numbers or int(target.group(1)) == number:
                findings.append({"status": "FAIL", "code": "adr-supersession", "message": f"Missing/distinct superseding ADR required: {path.relative_to(root)}"})
    index = read_json(safe(root, p["paths"]["baseline"] + "/knowledge.json"), {"documents": {}})
    for document, item in index["documents"].items():
        if item.get("state") == "promoted" and not set(item.get("promoted_to", [])).issubset(current):
            findings.append({"status": "FAIL", "code": "knowledge-promotion", "message": f"Promotion refers to missing current requirements: {document}"})
    return findings


