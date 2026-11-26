BEHAVIOR_DIMENSIONS = {"normal", "negative", "boundary", "recovery", "concurrency", "resources", "compatibility"}
BEHAVIOR_SURFACES = {"api", "messages", "configuration", "lifecycle", "computation", "upgrade", "storage", "background",
                     "operations", "observability", "build"}


def behavior_data(root, p):
    record = read_json(safe(root, ".ai/behavior-review.json"), {})
    data = read_json(safe(root, record["document"]), {}) if record and safe(root, record["document"]).is_file() else {}
    return record, behavior_expand(data)


def behavior_expand(data):
    """Resolve named, exact anchors without inferring evidence or changing old inventories."""
    catalog = data.get("evidence_catalog", {}) if isinstance(data, dict) else {}
    if not isinstance(catalog, dict) or any(not isinstance(k, str) or not k.strip() or not isinstance(v, dict) or "ref" in v
                                            for k, v in catalog.items()):
        raise KitError("evidence_catalog must map names to complete anchors; chained references are not supported")
    def anchors(items):
        if not isinstance(items, list): return items
        result = []
        for item in items:
            if isinstance(item, dict) and "ref" in item:
                if set(item) != {"ref"} or not isinstance(item["ref"], str) or item["ref"] not in catalog:
                    raise KitError("An evidence ref must name one catalog entry without local overrides")
                item = catalog[item["ref"]]
            result.append(dict(item) if isinstance(item, dict) else item)
        return result
    if not isinstance(data, dict): return data
    result = dict(data)
    if isinstance(data.get("units"), list):
        result["units"] = [{**unit, **{field: anchors(unit[field]) for field in ("evidence", "tests") if field in unit}}
                           if isinstance(unit, dict) else unit for unit in data["units"]]
    if isinstance(data.get("surfaces"), dict):
        result["surfaces"] = {name: {**surface, "evidence": anchors(surface.get("evidence"))}
                              if isinstance(surface, dict) else surface for name, surface in data["surfaces"].items()}
    return result


def behavior_compact(root, p, document, write=False):
    """Factor identical anchors only. Never merge different explanations at the same source line."""
    data = behavior_expand(read_json(safe(root, document)))
    groups = [unit[field] for unit in data.get("units", []) for field in ("evidence", "tests") if isinstance(unit.get(field), list)]
    groups += [surface["evidence"] for surface in data.get("surfaces", {}).values() if isinstance(surface.get("evidence"), list)]
    counts, values = {}, {}
    for group in groups:
        for anchor in group:
            if not behavior_anchor(root, anchor): raise KitError("Compact actual source/test anchors, not placeholder evidence")
            key = dump(anchor)
            counts[key], values[key] = counts.get(key, 0) + 1, anchor
    catalog = dict(data.get("evidence_catalog", {}))
    names = {dump(value): key for key, value in catalog.items()}
    for key in sorted(counts):
        if counts[key] > 1 and key not in names:
            name = "EV-" + digest(key.encode())[:20]
            if name in catalog and dump(catalog[name]) != key: raise KitError("Evidence name collision; preserve existing entries")
            names[key], catalog[name] = name, values[key]
    replacements = 0
    for group in groups:
        for index, anchor in enumerate(group):
            key = dump(anchor)
            if key in names:
                group[index] = {"ref": names[key]}
                replacements += 1
    if catalog: data["evidence_catalog"] = catalog
    if write: atomic(safe(root, document), dump(data))
    return {"status": "PASS", "document": document, "written": write, "references": replacements,
            "catalog_entries": len(catalog), "inventory": None if write else data,
            "meaning": "Lossless authoring transformation only; no semantic review, freshness refresh or test execution is asserted."}


def _extract_normative_preamble(spec_body):
    preamble_raw = re.split(r"(?m)^#### Scenario:", spec_body, maxsplit=1)[0]
    lines = preamble_raw.splitlines()
    if lines and lines[0].lstrip().startswith("### Requirement:"):
        lines = lines[1:]
    while lines and (not lines[0].strip() or re.match(r"^\s*(?:Verification|Baseline|Depends-On):", lines[0], re.I)):
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    preamble = "\n".join(lines).strip()
    if not preamble or preamble not in spec_body or not re.search(r"\b(?:SHALL|MUST)\b", markdown_prose(preamble), re.I):
        raise KitError("Could not extract a normative SHALL/MUST preamble; supply normative_quote explicitly or add a normative clause to the Requirement")
    return preamble


def _infer_python_owner(root, path, ref):
    if Path(path).suffix != ".py":
        return ""
    file_path = safe(root, path)
    if not file_path.is_file():
        return ""
    match = re.search(r":L(\d+)", ref)
    if not match:
        return ""
    target_line = int(match.group(1))
    try:
        tree = ast.parse(file_path.read_text(encoding="utf-8", errors="replace"))
    except SyntaxError:
        return ""
    best = ("", 10**9)

    def walk(node, prefix):
        nonlocal best
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                name = ".".join([*prefix, child.name])
                start = min([child.lineno, *(d.lineno for d in getattr(child, "decorator_list", ()))])
                end = getattr(child, "end_lineno", child.lineno) or child.lineno
                if start <= target_line <= end:
                    span = end - start
                    if span <= best[1]:
                        best = (name, span)
                    walk(child, [*prefix, child.name])

    walk(tree, [])
    return best[0]


def _is_protected_output_path(root, p, out_path):
    rel = out_path.relative_to(root).as_posix()
    protected_roots = [
        prefix
        for prefix in list(p.get("source_paths", [])) + list(p.get("test_paths", []))
        if isinstance(prefix, str) and prefix.strip("/") not in {"", "."}
    ]
    if (
        under(rel, p["paths"]["specs"])
        or rel in set(capability_sources(root, p))
        or rel in {POLICY, MANIFEST}
        or any(under(rel, prefix) for prefix in protected_roots)
    ):
        return True
    if out_path.exists() and not rel.startswith(".ai/runtime/"):
        code_suffixes = (SOURCE_SUFFIXES | TEST_SOURCE_SUFFIXES) - {".json"}
        if out_path.suffix.lower() in code_suffixes or out_path.suffix.lower() == ".md":
            return True
    return False


def baseline_behavior_compile(root, p, draft_path, output=None, write=False):
    """Compile a compact author draft into a full behavior inventory without fabricating review."""
    draft = read_json(safe(root, draft_path))
    if not isinstance(draft, dict) or draft.get("schema_version") != 1:
        raise KitError("Behavior draft requires schema_version 1")
    target_doc = output or (p["paths"]["baseline"] + "/behavior-inventory.json")
    out_path = safe(root, target_doc)
    rel_doc = out_path.relative_to(root).as_posix()
    if _is_protected_output_path(root, p, out_path):
        raise KitError("Refusing to overwrite production source, tests, policy or specification with compiled behavior inventory")

    draft_sources = draft.get("sources")
    if not isinstance(draft_sources, list) or not draft_sources or not all(isinstance(s, str) and safe(root, s).is_file() for s in draft_sources):
        raise KitError("Behavior draft sources must be a non-empty list of existing repository files")
    draft_units = draft.get("units")
    if (
        not isinstance(draft_units, list)
        or not draft_units
        or not all(isinstance(u, dict) and isinstance(u.get("id"), str) and u["id"].strip() for u in draft_units)
    ):
        raise KitError("Behavior draft units must be a non-empty list of objects with unique IDs")
    draft_ids = [u["id"].strip() for u in draft_units]
    if len(draft_ids) != len(set(draft_ids)):
        raise KitError("Duplicate unit ID in behavior draft")

    existing_raw = read_json(out_path, {}) if out_path.is_file() else {}
    if existing_raw and not isinstance(existing_raw, dict):
        raise KitError("Existing behavior inventory must be a JSON object")
    existing = behavior_expand(existing_raw) if existing_raw else {}
    existing_units = existing.get("units", []) if isinstance(existing.get("units"), list) else []
    existing_units_by_id = {
        u["id"]: u for u in existing_units if isinstance(u, dict) and isinstance(u.get("id"), str)
    }
    merged_sources = sorted(set(existing.get("sources", [])) | set(draft_sources))
    if not all(safe(root, s).is_file() for s in merged_sources):
        raise KitError("All merged inventory sources must exist in the repository")

    spec_by_id = {rec["id"]: rec for rec in current_spec_records(root, p)}
    source_case_ids = {}
    cov_review = read_json(safe(root, ".ai/capability-coverage-review.json"), {})
    cov_doc = cov_review.get("document") if isinstance(cov_review, dict) else None
    if isinstance(cov_doc, str) and cov_doc.strip() and safe(root, cov_doc).is_file():
        cov_data = read_json(safe(root, cov_doc), {})
        for cap_entry in cov_data.get("capabilities", []) if isinstance(cov_data, dict) else []:
            if isinstance(cap_entry, dict) and isinstance(cap_entry.get("id"), str):
                cid = cap_entry["id"]
                source_case_ids[cid] = {
                    case["id"]: "source-" + digest(dump([cid, case["id"]]).encode())[:24]
                    for case in cap_entry.get("source_cases", [])
                    if isinstance(case, dict) and isinstance(case.get("id"), str) and case["id"].strip()
                }
    compiled_by_id = {}

    for raw_unit in draft_units:
        uid = raw_unit["id"].strip()
        prior = existing_units_by_id.get(uid, {})
        cap = str(raw_unit.get("capability") or draft.get("capability") or prior.get("capability") or "").strip()
        if not cap:
            raise KitError(f"{uid}: capability is required")
        surface_name = str(raw_unit.get("surface") or prior.get("surface") or "").strip()
        if surface_name not in BEHAVIOR_SURFACES:
            raise KitError(f"{uid}: surface must be one of {sorted(BEHAVIOR_SURFACES)}")
        for field in ("trigger", "condition", "outcome"):
            if not isinstance(raw_unit.get(field), str) or not raw_unit[field].strip():
                raise KitError(f"{uid}: {field} must be a non-empty string")

        raw_anchors = raw_unit.get("anchors") if "anchors" in raw_unit else raw_unit.get("evidence")
        if not isinstance(raw_anchors, list) or not raw_anchors:
            raise KitError(f"{uid}: anchors must be a non-empty list")
        evidence = []
        for item in raw_anchors:
            if not isinstance(item, dict):
                raise KitError(f"{uid}: each anchor must be an object")
            ref = str(item.get("reference") or item.get("anchor") or "").strip()
            apath = str(item.get("path") or (ref.split(":L", 1)[0] if ":L" in ref else "")).strip()
            role = str(item.get("role") or "").strip()
            explains = str(item.get("explains") or "").strip()
            if role not in {"entry", "branch", "call", "effect", "definition", "config-use"}:
                raise KitError(f"{uid}: invalid anchor role {role!r}")
            anchor_obj = {"path": apath, "reference": ref, "role": role, "explains": explains}
            if apath not in merged_sources or not behavior_anchor(root, anchor_obj):
                raise KitError(f"{uid}: invalid or out-of-scope source anchor {ref!r}")
            evidence.append(anchor_obj)

        owner = str(raw_unit.get("owner") or prior.get("owner") or "").strip()
        if not owner:
            for ev in evidence:
                owner = _infer_python_owner(root, ev["path"], ev["reference"])
                if owner:
                    break
        if not owner:
            raise KitError(f"{uid}: owner is required when it cannot be inferred from Python AST")

        confidence = raw_unit.get("confidence")
        disposition = raw_unit.get("disposition")
        if confidence not in {"verified", "inferred", "unknown", "defect"} or disposition not in {"current", "baseline", "gap"}:
            raise KitError(f"{uid}: invalid confidence or disposition")
        if disposition == "current" and confidence != "verified":
            raise KitError(f"{uid}: current promises require verified confidence; keep inferred/unknown/defect units as baseline or gap")
        reason = str(raw_unit.get("reason") or "").strip()
        if not reason and disposition == "current" and confidence == "verified":
            reason = "Preserved current source-verified behavior."
        if not reason:
            raise KitError(f"{uid}: reason is required")

        if isinstance(prior.get("dimensions"), dict) and set(prior["dimensions"]) == BEHAVIOR_DIMENSIONS:
            dimensions = {d: dict(prior["dimensions"][d]) for d in sorted(BEHAVIOR_DIMENSIONS)}
        else:
            dimensions = {d: {"status": "unknown", "reason": "Dimension not yet reviewed."} for d in sorted(BEHAVIOR_DIMENSIONS)}
        if "dimensions" in raw_unit:
            explicit_dims = raw_unit["dimensions"]
            if not isinstance(explicit_dims, dict) or not set(explicit_dims).issubset(BEHAVIOR_DIMENSIONS):
                raise KitError(f"{uid}: explicit dimensions must use valid BEHAVIOR_DIMENSIONS keys")
            for k, v in explicit_dims.items():
                if not isinstance(v, dict) or v.get("status") not in {"reviewed", "not-applicable", "unknown"} or not str(v.get("reason", "")).strip():
                    raise KitError(f"{uid}: dimension {k} needs valid status and reason")
                dimensions[k] = {"status": v["status"], "reason": str(v["reason"]).strip()}

        app_dims = raw_unit.get("applicable_dimensions")
        app_keys = set()
        if app_dims is not None:
            if isinstance(app_dims, dict):
                if not set(app_dims).issubset(BEHAVIOR_DIMENSIONS):
                    raise KitError(f"{uid}: unknown dimension in applicable_dimensions")
                for k, v in app_dims.items():
                    if not isinstance(v, str) or not v.strip():
                        raise KitError(f"{uid}: applicable_dimensions[{k!r}] needs a non-empty reason")
                    dimensions[k] = {"status": "reviewed", "reason": v.strip()}
                    app_keys.add(k)
            elif isinstance(app_dims, list):
                if not all(isinstance(k, str) and k in BEHAVIOR_DIMENSIONS for k in app_dims):
                    raise KitError(f"{uid}: unknown dimension in applicable_dimensions")
                for k in app_dims:
                    dimensions[k] = {
                        "status": "reviewed",
                        "reason": f"Reviewed in {uid}: {raw_unit['condition'].strip()} -> {raw_unit['outcome'].strip()}.",
                    }
                    app_keys.add(k)
            else:
                raise KitError(f"{uid}: applicable_dimensions must be a list or object")

        na_reason = raw_unit.get("not_applicable_dimensions_reason")
        na_list = raw_unit.get("not_applicable_dimensions")
        if isinstance(na_reason, dict):
            if not set(na_reason).issubset(BEHAVIOR_DIMENSIONS):
                raise KitError(f"{uid}: unknown dimension in not_applicable_dimensions_reason")
            if set(na_reason) & app_keys:
                raise KitError(f"{uid}: dimension cannot be both applicable and not-applicable")
            for k, v in na_reason.items():
                if not isinstance(v, str) or not v.strip():
                    raise KitError(f"{uid}: not_applicable_dimensions_reason[{k!r}] needs a non-empty reason")
                dimensions[k] = {"status": "not-applicable", "reason": v.strip()}
        elif isinstance(na_list, list) and na_list:
            if not isinstance(na_reason, str) or not na_reason.strip() or not all(isinstance(k, str) and k in BEHAVIOR_DIMENSIONS for k in na_list):
                raise KitError(f"{uid}: not_applicable_dimensions requires valid dimension keys and a non-empty reason")
            if set(na_list) & app_keys:
                raise KitError(f"{uid}: dimension cannot be both applicable and not-applicable")
            for k in na_list:
                dimensions[k] = {"status": "not-applicable", "reason": na_reason.strip()}
        elif na_reason is not None and na_reason != {}:
            raise KitError(f"{uid}: not_applicable_dimensions_reason must be a dict mapping dimension names to reasons, or paired with not_applicable_dimensions list")

        chal = raw_unit.get("challenge")
        if (
            not isinstance(chal, dict)
            or not all(isinstance(chal.get(k), str) and chal[k].strip() for k in ("counterexample", "alternative", "reason"))
            or chal.get("result") not in {"supported", "contradicted", "unknown"}
        ):
            raise KitError(f"{uid}: challenge needs counterexample, alternative, reason and result")

        compiled_unit = {
            "id": uid,
            "capability": cap,
            "surface": surface_name,
            "owner": owner,
            "trigger": raw_unit["trigger"].strip(),
            "condition": raw_unit["condition"].strip(),
            "outcome": raw_unit["outcome"].strip(),
            "confidence": confidence,
            "disposition": disposition,
            "reason": reason,
            "depends_on": list(raw_unit.get("depends_on", prior.get("depends_on", []))),
            "evidence": evidence,
            "dimensions": dimensions,
            "challenge": {
                "counterexample": chal["counterexample"].strip(),
                "alternative": chal["alternative"].strip(),
                "result": chal["result"],
                "reason": chal["reason"].strip(),
            },
        }

        spec = None
        if disposition == "current":
            req_id = str(raw_unit.get("requirement") or "").strip()
            if req_id not in spec_by_id:
                raise KitError(f"{uid}: unknown current requirement {req_id!r}")
            spec = spec_by_id[req_id]
            spec_path = spec["path"]
            if raw_unit.get("normative_quote"):
                nquote = str(raw_unit["normative_quote"]).strip()
                if not nquote or nquote not in spec["body"]:
                    raise KitError(f"{uid}: normative_quote not found verbatim in {req_id}")
            else:
                nquote = _extract_normative_preamble(spec["body"])
            avail_scenarios = {s["name"]: s for s in spec_scenarios(spec["raw"])}
            scenario_names = raw_unit.get("scenarios", [])
            if not isinstance(scenario_names, list) or any(not isinstance(s, str) or s not in avail_scenarios for s in scenario_names):
                raise KitError(f"{uid}: unknown Scenario in {req_id}; available: {sorted(avail_scenarios)}")
            compiled_unit["requirement"] = req_id
            compiled_unit["spec_path"] = spec_path
            compiled_unit["normative_quote"] = nquote
            if raw_unit.get("readback_questions"):
                if not scenario_names:
                    raise KitError(f"{uid}: readback_questions requires at least one bound Scenario name")
                cap_cases = source_case_ids.get(cap, {})
                compiled_unit["readback_bindings"] = [
                    {"question": cap_cases.get(q, q), "scenarios": list(scenario_names)}
                    for q in raw_unit["readback_questions"]
                ]
            elif "readback_bindings" in raw_unit:
                compiled_unit["readback_bindings"] = raw_unit["readback_bindings"]
            elif "readback_bindings" in prior and prior.get("requirement") == req_id and prior.get("spec_path") == spec_path:
                compiled_unit["readback_bindings"] = prior["readback_bindings"]

            if "acceptance_cases" in raw_unit:
                raw_cases = raw_unit["acceptance_cases"]
                if not isinstance(raw_cases, list):
                    raise KitError(f"{uid}: acceptance_cases must be a list")
                expanded_cases = []
                for case in raw_cases:
                    if not isinstance(case, dict):
                        raise KitError(f"{uid}: each acceptance_case must be an object")
                    case_copy = dict(case)
                    if isinstance(case_copy.get("scenarios"), list):
                        new_scens = []
                        for s in case_copy["scenarios"]:
                            if isinstance(s, str):
                                if s not in avail_scenarios:
                                    raise KitError(f"{uid}: unknown Scenario {s!r} in acceptance_cases")
                                new_scens.append({"name": avail_scenarios[s]["name"], "sha256": avail_scenarios[s]["sha256"]})
                            else:
                                new_scens.append(s)
                        case_copy["scenarios"] = new_scens
                    expanded_cases.append(case_copy)
                compiled_unit["acceptance_cases"] = expanded_cases
            elif "acceptance_cases" in prior and prior.get("requirement") == req_id and prior.get("spec_path") == spec_path:
                compiled_unit["acceptance_cases"] = prior["acceptance_cases"]
        else:
            if raw_unit.get("requirement"):
                raise KitError(f"{uid}: baseline/gap units must not bind a current requirement")

        raw_tests = raw_unit.get("tests", [])
        if not isinstance(raw_tests, list):
            raise KitError(f"{uid}: tests must be a list")
        compiled_tests = []
        for t in raw_tests:
            if not isinstance(t, dict):
                raise KitError(f"{uid}: each test entry must be an object")
            tref = str(t.get("reference") or t.get("anchor") or "").strip()
            tpath = str(t.get("path") or (tref.split(":L", 1)[0] if ":L" in tref else "")).strip()
            if not all(isinstance(t.get(k), str) and t[k].strip() for k in ("input", "expected", "assertion", "detects")):
                raise KitError(f"{uid}: test entry needs input, expected, assertion and detects")
            if not isinstance(t.get("checks"), list) or not t["checks"]:
                raise KitError(f"{uid}: test entry needs non-empty checks list")
            test_obj = {
                "path": tpath,
                "reference": tref,
                "role": "assertion",
                "explains": str(t.get("explains") or f"Assertion for {t['input'].strip()} -> {t['expected'].strip()}.").strip(),
                "input": t["input"].strip(),
                "expected": t["expected"].strip(),
                "assertion": t["assertion"].strip(),
                "detects": t["detects"].strip(),
                "checks": list(t["checks"]),
            }
            if "counterexample_case" in t:
                test_obj["counterexample_case"] = t["counterexample_case"]
            if not behavior_anchor(root, test_obj):
                raise KitError(f"{uid}: invalid test anchor {tref!r}")
            compiled_tests.append(test_obj)

        verification = raw_unit.get("verification")
        if verification is not None:
            if verification not in {"automated", "manual", "external", "unverified"}:
                raise KitError(f"{uid}: unknown verification mode {verification!r}")
        elif disposition == "current" and spec is not None:
            declared = re.search(r"(?im)^Verification:\s*(automated|manual|external)\b", spec["body"])
            verification = declared.group(1).lower() if declared else ("automated" if compiled_tests else "unverified")
        else:
            verification = "unverified"
        compiled_unit["verification"] = verification
        compiled_unit["tests"] = compiled_tests

        for optional_key in ("contract_facts", "source_case_refs", "verification_reason", "checks", "verification_change"):
            if optional_key in raw_unit:
                compiled_unit[optional_key] = raw_unit[optional_key]
            elif optional_key in prior:
                compiled_unit[optional_key] = prior[optional_key]

        compiled_by_id[uid] = compiled_unit

    merged_units = []
    seen_units = set()
    for u in existing_units:
        if isinstance(u, dict) and isinstance(u.get("id"), str) and u["id"] in compiled_by_id:
            merged_units.append(compiled_by_id[u["id"]])
            seen_units.add(u["id"])
        else:
            merged_units.append(u)
            if isinstance(u, dict) and isinstance(u.get("id"), str):
                seen_units.add(u["id"])
    for raw_unit in draft_units:
        uid = raw_unit["id"].strip()
        if uid not in seen_units:
            merged_units.append(compiled_by_id[uid])
            seen_units.add(uid)

    default_anchor = next(
        (dict(e) for u in merged_units if isinstance(u, dict) for e in u.get("evidence", [])
         if isinstance(e, dict) and e.get("path") in merged_sources),
        None,
    )
    if default_anchor is None:
        raise KitError("Compiled behavior inventory needs at least one valid in-scope source anchor")

    na_surfaces = draft.get("not_applicable_surfaces", {})
    if not isinstance(na_surfaces, dict) or not set(na_surfaces).issubset(BEHAVIOR_SURFACES) or any(
        not isinstance(v, str) or not v.strip() for v in na_surfaces.values()
    ):
        raise KitError("not_applicable_surfaces must map valid surface names to non-empty reasons")
    explicit_surfaces = draft.get("surfaces", {})
    if not isinstance(explicit_surfaces, dict) or not set(explicit_surfaces).issubset(BEHAVIOR_SURFACES):
        raise KitError("surfaces must map valid BEHAVIOR_SURFACES names")

    existing_surfaces = existing.get("surfaces", {}) if isinstance(existing.get("surfaces"), dict) else {}
    existing_unit_surface = {}
    for sname, sbody in existing_surfaces.items():
        if isinstance(sbody, dict) and isinstance(sbody.get("units"), list):
            for uid in sbody["units"]:
                existing_unit_surface[uid] = sname

    surfaces = {}
    for sname in sorted(BEHAVIOR_SURFACES):
        linked_ids = []
        for u in merged_units:
            if not isinstance(u, dict) or not isinstance(u.get("id"), str):
                continue
            uid = u["id"]
            if uid in compiled_by_id:
                if u.get("surface") == sname:
                    linked_ids.append(uid)
            elif u.get("surface") == sname or (not u.get("surface") and existing_unit_surface.get(uid) == sname):
                linked_ids.append(uid)

        if linked_ids:
            if sname in na_surfaces:
                raise KitError(f"Surface {sname!r} has mapped units {linked_ids} and cannot be marked not-applicable")
            surf_evidence = []
            seen_ev = set()
            for uid in linked_ids:
                uobj = next((u for u in merged_units if isinstance(u, dict) and u.get("id") == uid), None)
                if uobj and uobj.get("evidence"):
                    ev0 = dict(uobj["evidence"][0])
                    if ev0.get("path") in merged_sources:
                        key = dump(ev0)
                        if key not in seen_ev:
                            seen_ev.add(key)
                            surf_evidence.append(ev0)
            if not surf_evidence:
                surf_evidence = [dict(default_anchor)]
            exp = explicit_surfaces.get(sname, {}) if isinstance(explicit_surfaces.get(sname), dict) else {}
            prev_s = existing_surfaces.get(sname, {}) if isinstance(existing_surfaces.get(sname), dict) else {}
            s_reason = str(exp.get("reason") or "").strip()
            if not s_reason and prev_s.get("status") == "applicable":
                s_reason = str(prev_s.get("reason") or "").strip()
            if not s_reason:
                s_reason = f"Mapped observable behavior units: {', '.join(linked_ids)}."
            surfaces[sname] = {"status": "applicable", "reason": s_reason, "evidence": surf_evidence, "units": linked_ids}
        elif sname in na_surfaces:
            surfaces[sname] = {
                "status": "not-applicable",
                "reason": na_surfaces[sname].strip(),
                "evidence": [dict(default_anchor)],
                "units": [],
            }
        elif sname in explicit_surfaces and isinstance(explicit_surfaces[sname], dict):
            exp = explicit_surfaces[sname]
            if exp.get("status") not in {"not-applicable", "unknown"} or not str(exp.get("reason", "")).strip():
                raise KitError(f"Explicit surface {sname!r} without units requires status not-applicable/unknown and reason")
            ev_list = exp.get("evidence") or [dict(default_anchor)]
            surfaces[sname] = {"status": exp["status"], "reason": str(exp["reason"]).strip(), "evidence": [dict(e) for e in ev_list], "units": []}
        elif sname in existing_surfaces and isinstance(existing_surfaces[sname], dict) and existing_surfaces[sname].get("status") in {"not-applicable", "unknown"}:
            prev_s = existing_surfaces[sname]
            prev_ev = [dict(e) for e in prev_s.get("evidence", []) if isinstance(e, dict) and e.get("path") in merged_sources]
            surfaces[sname] = {
                "status": prev_s["status"],
                "reason": str(prev_s.get("reason") or "Surface applicability retained.").strip(),
                "evidence": prev_ev or [dict(default_anchor)],
                "units": [],
            }
        else:
            surfaces[sname] = {
                "status": "unknown",
                "reason": "Surface applicability not yet reviewed.",
                "evidence": [dict(default_anchor)],
                "units": [],
            }

    prod_sources = set(capability_sources(root, p))
    scope = draft.get("scope") or existing.get("scope") or ("whole" if set(merged_sources) == prod_sources else "limited")
    if scope == "whole" and set(merged_sources) != prod_sources and not draft.get("scope"):
        scope = "limited"
    scope_reason = str(
        draft.get("scope_reason")
        or existing.get("scope_reason")
        or ("Covers all current repository production inputs." if scope == "whole" else "Compiled capability subset; whole-repository behavior coverage remains pending.")
    ).strip()
    discovery_meta = draft.get("discovery") or existing.get("discovery") or {
        "method": "source-guided-draft",
        "source_first": "Inspected source paths, call chains and decision hazards before compiling.",
        "independence": "same-agent-authoring-draft",
    }

    compiled = {
        k: v
        for k, v in existing_raw.items()
        if k not in {"schema_version", "scope", "scope_reason", "discovery", "sources", "surfaces", "units", "evidence_catalog"}
    }
    compiled.update({
        "schema_version": 1,
        "scope": scope,
        "scope_reason": scope_reason,
        "discovery": discovery_meta,
        "sources": merged_sources,
        "surfaces": surfaces,
        "units": merged_units,
    })

    # Lossless anchor factoring identical to behavior_compact.
    groups = [u[field] for u in compiled["units"] if isinstance(u, dict) for field in ("evidence", "tests") if isinstance(u.get(field), list)]
    groups += [s["evidence"] for s in compiled["surfaces"].values() if isinstance(s.get("evidence"), list)]
    counts, values = {}, {}
    for group in groups:
        for anchor in group:
            key = dump(anchor)
            counts[key], values[key] = counts.get(key, 0) + 1, anchor
    catalog = dict(existing_raw.get("evidence_catalog", {})) if isinstance(existing_raw.get("evidence_catalog"), dict) else {}
    names = {dump(value): key for key, value in catalog.items()}
    for key in sorted(counts):
        if counts[key] > 1 and key not in names:
            name = "EV-" + digest(key.encode())[:20]
            if name in catalog and dump(catalog[name]) != key:
                raise KitError("Evidence name collision; preserve existing entries")
            names[key], catalog[name] = name, values[key]
    for group in groups:
        for index, anchor in enumerate(group):
            key = dump(anchor)
            if key in names:
                group[index] = {"ref": names[key]}
    if catalog:
        compiled["evidence_catalog"] = catalog

    findings = behavior_inventory_findings(root, p, behavior_expand(compiled))
    if write:
        atomic(out_path, dump(compiled))
    return {
        "status": "PASS",
        "document": rel_doc,
        "written": bool(write),
        "compiled_unit_ids": draft_ids,
        "total_units": len(merged_units),
        "catalog_entries": len(catalog),
        "inventory_status": overall(findings, []),
        "finding_count": len(findings),
        "findings": findings,
        "inventory": None if write else compiled,
        "meaning": "Deterministic compilation of author draft into behavior inventory; unstated dimensions/surfaces remain unknown and review is not recorded.",
    }


def behavior_bind_readback(root, p, document, identity):
    """Materialize explicitly selected, already adjudicated cases; do not generate answers."""
    status = readback_status(root, p, identity)
    if not readback_allows_binding(status, identity): raise KitError("Binding requires a current readback with verified stage records and no contradicted judgment")
    directory = readback_directory(root, p, identity)
    reader = read_json(directory / "reader.json")
    predictions = read_json(directory / "predictions.json")
    judgment = read_json(directory / "judgment.json")
    questions = {q["id"]: q for q in reader["questions"]}
    predicted = {q["id"]: q for q in predictions["answers"]}
    judged = {q["id"]: q for q in judgment["answers"]}
    data = read_json(safe(root, document))
    expanded = behavior_expand(data)
    requirements = {r["id"]: {**r, "path": path.relative_to(root).as_posix()}
                    for path in safe(root, p["paths"]["specs"]).rglob("*.md")
                    for r in spec_records(path.read_text(encoding="utf-8"), path.parent.name)}
    count, changed_units = 0, []
    for authored, unit in zip(data.get("units", []), expanded.get("units", [])):
        bindings = unit.get("readback_bindings")
        if bindings is None: continue
        if not isinstance(bindings, list) or not bindings or unit.get("disposition") != "current":
            raise KitError("readback_bindings must select questions for a current unit")
        if any(not isinstance(case, dict) or "readback" not in case for case in authored.get("acceptance_cases", [])):
            raise KitError("Preserve hand-authored acceptance cases; review their migration before using generated bindings")
        requirement = requirements.get(unit.get("requirement"))
        if not requirement or requirement["path"] != unit.get("spec_path"):
            raise KitError("Bind an existing requirement in the unit's actual Spec")
        scenarios = {s["name"]: s for s in spec_scenarios(requirement["raw"])}
        cases, seen = [], set()
        for binding in bindings:
            question = binding.get("question") if isinstance(binding, dict) else None
            names = binding.get("scenarios", []) if isinstance(binding, dict) else []
            if not isinstance(question, str) or question not in questions or question in seen or not isinstance(names, list) or not names or any(not isinstance(n, str) or n not in scenarios for n in names):
                raise KitError("Select distinct frozen question IDs and actual Scenario names per unit")
            seen.add(question)
            prediction, answer = predicted.get(question, {}), judged.get(question, {})
            if prediction.get("status") != "predicted" or answer.get("status") != "entailed" or "observed" not in answer or dump(prediction.get("expected")) != dump(answer["observed"]):
                raise KitError("Only source-agreeing, adjudicated predictions can be materialized")
            premises = [q["quote"] for q in prediction.get("premises", [])
                        if q.get("path") == unit["spec_path"] and q.get("quote")
                        and q["quote"] in readback_spec_text(requirement["raw"], "response_contract" in reader)]
            quoted_lines = {line.strip() for quote in premises for line in quote.splitlines()}
            selected_texts = [readback_spec_text(scenarios[name]["body"], "response_contract" in reader) for name in names]
            selecting = [line.strip() for text in selected_texts for line in text.splitlines()[1:] if line.strip()]
            if not selecting or not set(selecting).issubset(quoted_lines):
                raise KitError("The reader must cite the selected Scenario's complete deciding and outcome steps")
            outcomes = [line.strip() for text in selected_texts
                        for line, prose in zip(text.splitlines(), markdown_prose(text).splitlines())
                        if re.match(r"^\s*(?:[-*]\s+)?(?:\*\*|__)?THEN(?=\b|__)", prose, re.I)]
            if not outcomes: raise KitError("A selected Scenario needs an actual THEN outcome")
            for outcome in outcomes:
                if outcome not in premises: premises.append(outcome)
            refs = {e["reference"] for e in unit.get("evidence", []) if e.get("role") in {"branch", "effect"}}
            refs &= {e["reference"] for e in answer.get("evidence", []) if e.get("role") in {"branch", "effect"} and behavior_anchor(root, e)}
            source = binding.get("source_reference") or (next(iter(refs)) if len(refs) == 1 else None)
            if not isinstance(source, str) or source not in refs: raise KitError("Select a decisive source anchor shared by the unit and the frozen judgment")
            cases.append({"status": "compared", "stimulus": questions[question]["stimulus"],
                          "expected": prediction["expected"], "source_outcome": answer["observed"],
                          "spec_quote": outcomes[0], "premises": premises, "source_reference": source,
                          "scenarios": [{"name": name, "sha256": scenarios[name]["sha256"]} for name in names],
                          "readback": {"id": identity, "question": question,
                                       "judgment_sha256": digest((directory / "judgment.json").read_bytes())}})
        authored["acceptance_cases"] = cases
        count += len(cases)
        changed_units.append(unit["id"])
    if not changed_units: raise KitError("Add explicit readback_bindings to the reviewed current units first")
    atomic(safe(root, document), dump(data))
    return {"status": "PASS", "document": document, "units": changed_units, "cases": count,
            "meaning": "Copied frozen observations and bindings only; review unit associations and record behavior evidence separately."}


BEHAVIOR_VIEW_START = "<!-- ARK:BEHAVIOR-VIEW "
BEHAVIOR_VIEW_END = "<!-- /ARK:BEHAVIOR-VIEW -->"
BEHAVIOR_VIEW_PATTERN = re.compile(r"(?ms)^<!-- ARK:BEHAVIOR-VIEW (\{[^\n]*\}) -->\n(.*?)^<!-- /ARK:BEHAVIOR-VIEW -->")


def linked_source_cases(root, p, data):
    """Resolve optional, explicit behavior-to-source-case links against the reviewed map."""
    units = [u for u in data["units"] if "source_case_refs" in u]
    if not units:
        return {}
    record = read_json(fingerprint_file(root, ".ai/capability-coverage-review.json"), {})
    cases = {}
    if record:
        path = fingerprint_file(root, record["document"])
        current = (path.is_file() and digest(path.read_bytes()) == record["sha256"]
                   and capability_sources(root, p) == record["sources"])
        if current:
            cases = {(cap["id"], case["id"]): (cap, case) for cap in read_json(path)["capabilities"]
                     for case in cap.get("source_cases", [])}
    bodies = {(r["path"], r["id"]): r["raw"] for r in current_spec_records(root, p)}
    rows = {}
    for unit in units:
        refs = unit["source_case_refs"]
        if not isinstance(refs, list) or not refs:
            raise KitError("source_case_refs must list stable capability and case IDs")
        selected = rows[unit["id"]] = []
        seen = set()
        for ref in refs:
            if not isinstance(ref, dict) or not all(isinstance(ref.get(k), str) and ref[k].strip() for k in ("capability", "case")):
                raise KitError("Each source_case_refs entry needs capability and case IDs")
            key = ref["capability"], ref["case"]
            if key in seen:
                raise KitError("Duplicate source case reference in " + unit["id"])
            seen.add(key)
            cap, case = cases.get(key, ({}, None))
            row = {"capability": key[0], "case": key[1], "observation": case, "review": "PENDING"}
            selected.append(row)
            if not case or unit.get("requirement") not in cap.get("requirements", []):
                row["reason"] = "Review the current capability map and requirement link."
                continue
            body = bodies.get((unit.get("spec_path"), unit.get("requirement")), "")
            evidence = [(e, record["sources"].get(e["path"])) for e in unit["evidence"]]
            signature = digest(dump([key, case, unit.get("requirement"), body, evidence]).encode())
            row["sha256"] = signature
            answers = [answer for answer in unit.get("acceptance_cases", []) if isinstance(answer, dict)
                       and answer.get("stimulus") == case["stimulus"]]
            matches = answers and all(
                dump(answer.get("source_outcome")) == dump(case["source_outcome"])
                and not any(acceptance_readback_findings({**unit, "acceptance_cases": [answer]}, body))
                for answer in answers)
            if not matches:
                row["reason"] = "Reconcile the independent Spec prediction with the current source observation."
            elif ref.get("reviewed_sha256") != signature:
                row["reason"] = "Review the affected clause, source observation and deciding evidence before recording reviewed_sha256."
            else:
                row["review"] = "reviewed"
    return rows


def source_clause_findings(data, rows, identities=None):
    return [{"status": "PENDING", "code": "behavior-spec-review-required", "unit": u["id"],
             "requirement": u.get("requirement"), "path": u.get("spec_path"),
             **{k: v for k, v in row.items() if k in {"capability", "case", "sha256"}},
             "message": row["reason"]}
            for u in data["units"] if not identities or u["id"] in identities
            for row in rows.get(u["id"], []) if row["review"] == "PENDING"]


def behavior_view_block(p, data, document, kind, identities, source_rows=None):
    """Render declared fields only. Never infer callers, approvals or case-level execution."""
    if kind not in {"contract", "cases"} or not isinstance(identities, list) or any(not isinstance(i, str) for i in identities):
        raise KitError("Behavior views need contract/cases kind and explicit unit IDs (or an empty list for all units)")
    data = behavior_expand(data)
    available = {u["id"]: u for u in data["units"]}
    if len(set(identities)) != len(identities) or not set(identities).issubset(available):
        raise KitError("Behavior view selection has duplicate or missing units; preserve the actual scope")
    units = [u for u in data["units"] if not identities or u["id"] in identities]
    if not units: raise KitError("A behavior view needs actual declared units")
    def cell(value):
        value = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True)
        return html.escape(value).replace("|", "&#124;").replace("\n", "<br>").replace("`", "&#96;").replace("*", "&#42;").replace("_", "&#95;") or "—"
    def table(headers, rows):
        return ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"] + [
            "| " + " | ".join(cell(value) for value in row) + " |" for row in rows] + [""]
    def heading(role, default):
        return p.get("knowledge_sections", {}).get(kind, {}).get(role, default)
    lines = ["",
             "Derived view of declared behavior evidence. Edit the inventory and re-review affected inputs before refreshing; do not hand-edit this block.", "",
             heading("evidence" if kind == "contract" else "scope", "## Source version and evidence" if kind == "contract" else "## Scope and source"), "",
             "Inventory: " + cell(document) + ". Unit evidence below preserves actual roles and observations; no additional caller relationships are inferred.", ""]
    lines += table(["Unit", "Role", "Reference", "Observation"],
                   [[u["id"], e["role"], e["reference"], e["explains"]] for u in units for e in u.get("evidence", [])])
    source_rows = source_rows or {}
    linked = [(u, row) for u in units for row in source_rows.get(u["id"], [])]
    if linked:
        lines += ["### Linked source observations", ""]
        rows = []
        for u, row in linked:
            case = row["observation"] or {}
            sample_id = "SRC-0" + digest(dump([u["id"], row["capability"], row["case"]]).encode())[:16]
            rows.append([sample_id, u["id"], row["capability"], row["case"], u["trigger"], u["condition"],
                         case.get("stimulus"), json.dumps(case["source_outcome"], ensure_ascii=False, sort_keys=True)
                         if case else "Unavailable", case.get("reference"), u.get("requirement"), row["review"]])
        lines += table(["ID", "Unit", "Capability", "Source case", "Entry", "Reachable when", "Input", "Source observation",
                        "Decisive evidence", "Spec clause", "Clause review"], rows)
        pending = {u["id"] for u, row in linked if row["review"] == "PENDING"}
        if pending:
            lines += ["Prior interpretations and assertion mappings await clause review for " + cell(", ".join(sorted(pending))) + ".", ""]
            units = [u for u in units if u["id"] not in pending]
    if kind == "contract":
        lines += [heading("interface", "## Inputs and outputs"), ""]
        lines += table(["Unit", "Owner", "Trigger", "Condition", "Observed outcome", "Current requirement"],
                       [[u["id"], u["owner"], u["trigger"], u["condition"], u["outcome"], u.get("requirement") or "No current promise"] for u in units])
        lines += [heading("failure", "## Timing and failure"), ""]
        lines += table(["Unit", "Counterexample", "Alternative", "Review result", "Reason"],
                       [[u["id"], u["challenge"]["counterexample"], u["challenge"]["alternative"], u["challenge"]["result"], u["challenge"]["reason"]] for u in units])
        lines += table(["Unit", "Canonical fact", "Effective condition", "Typed value"],
                       [[u["id"], f["key"], f["condition"], json.dumps(f["value"], ensure_ascii=False, sort_keys=True)] for u in units for f in u.get("contract_facts", [])])
        lines += [heading("promotion", "## Compatibility and promotion"), "",
                  "Preservation choices remain in the existing decision ledger. This view records dispositions, not new owner approval or execution status.", ""]
        lines += table(["Unit", "Disposition", "Confidence", "Reason", "Requirement"],
                       [[u["id"], u["disposition"], u["confidence"], u["reason"], u.get("requirement") or "No current promise"] for u in units])
    else:
        lines += [heading("cases", "## Cases"), "",
                  "Predictions and source observations are static comparisons. Unit-level assertion mappings below do not establish that every listed case executed or passed.", ""]
        rows = []
        for u in units:
            for index, case in enumerate(u.get("acceptance_cases", []), 1):
                provenance = case.get("readback") if isinstance(case.get("readback"), dict) else {}
                case_id = "CASE-0" + digest(dump([u["id"], provenance.get("question") or case["stimulus"]]).encode())[:16]
                rows.append([case_id, u["condition"], case["stimulus"],
                             json.dumps(case.get("expected", "Unknown"), ensure_ascii=False, sort_keys=True),
                             case.get("source_reference") or "Missing decisive source", "Execution not assessed here",
                             json.dumps(case.get("source_outcome", "Unknown"), ensure_ascii=False, sort_keys=True), case.get("status", "unreviewed"), u["id"]])
        lines += table(["ID", "Preconditions", "Input/action", "Spec prediction", "Evidence", "Verification", "Source observation", "Comparison", "Unit"], rows)
        missing = [u["id"] for u in units if not u.get("acceptance_cases")]
        if missing: lines += ["Units without compared cases: " + cell(", ".join(missing)), ""]
    lines += ["### Unit-level assertion mappings", "",
              "These are declarations about mapped assertions. Check exact case relevance and current command evidence separately; missing mappings remain gaps.", ""]
    lines += table(["Unit", "Assertion reference", "Input", "Expected", "Required checks"],
                   [[u["id"], t["reference"], t["input"], t["expected"], ", ".join(t["checks"])] for u in units for t in u.get("tests", [])])
    gaps = [u["id"] for u in units if not u.get("tests")]
    if gaps: lines += ["No automated assertion mapped for: " + cell(", ".join(gaps)), ""]
    body = "\n".join(lines) + "\n"
    metadata = json.dumps({"document": document, "kind": kind, "units": identities, "body_sha256": digest(body.encode())},
                          ensure_ascii=True, sort_keys=True).replace("<", "\\u003c").replace(">", "\\u003e")
    return BEHAVIOR_VIEW_START + metadata + " -->\n" + body + BEHAVIOR_VIEW_END


def prepare_behavior_view(root, p, document, output, kind, identities, protect, data, source_rows):
    path = safe(root, output)
    if not under(output, p["paths"]["baseline"]) or path.suffix != ".md" or under(output, evidence_root(p)) or under(output, p["paths"]["baseline"] + "/raw"):
        raise KitError("Write derived views only to current Baseline Markdown; preserve source, Specs and immutable snapshots")
    block = behavior_view_block(p, data, document, kind, identities or [], source_rows)
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    structured = markdown_structure(old)
    matches = list(BEHAVIOR_VIEW_PATTERN.finditer(structured))
    if protect and old and (len(matches) != 1 or structured.count(BEHAVIOR_VIEW_START) != 1 or structured.count(BEHAVIOR_VIEW_END) != 1):
        raise KitError("Existing human/native document preserved: select a new derived-view path or deliberately migrate its content; no unmanaged table is overwritten")
    if protect and matches:
        metadata = json.loads(matches[0].group(1))
        if (metadata.get("kind"), metadata.get("document")) != (kind, document):
            raise KitError("This managed view belongs to another kind or inventory; choose the matching output")
        if digest(matches[0].group(2).encode()) != metadata.get("body_sha256"):
            raise KitError("Human edits inside the derived block preserved; reconcile them into the inventory or outside the block before refreshing")
    updated = old[:matches[0].start()] + block + old[matches[0].end():] if len(matches) == 1 else "# Derived behavior " + kind + "\n\n" + block + "\n"
    return updated


def reviewed_view_inputs(root, p, document):
    record, data = behavior_data(root, p)
    state = behavior_status(root, p)
    if record.get("document") != document or state["status"] == "FAIL" or any(f["code"] in {"behavior-evidence-stale", "behavior-evidence-invalid", "behavior-inventory-missing"} for f in state["findings"]):
        raise KitError("Review and record the current behavior inventory before deriving its views; missing assertions may remain explicit gaps")
    return data, linked_source_cases(root, p, data)


def behavior_view(root, p, document, output, kind, identities=None, write=False):
    data, rows = reviewed_view_inputs(root, p, document)
    updated = prepare_behavior_view(root, p, document, output, kind, identities, write, data, rows)
    if write: atomic(safe(root, output), updated)
    findings = source_clause_findings(data, rows, identities)
    return {"status": overall(findings, []), "clause_findings": findings, "document": output, "written": write, "view": None if write else updated,
            "meaning": "Derived declaration view only. Register and source-audit this artifact; existing verification gaps, human decisions and execution requirements are unchanged."}


def refresh_behavior_views(root, p, document, contract, cases, identities):
    if safe(root, contract) == safe(root, cases):
        raise KitError("Choose distinct contract and cases outputs")
    data, rows = reviewed_view_inputs(root, p, document)
    writes = {name: prepare_behavior_view(root, p, document, name, kind, identities, True, data, rows)
              for name, kind in [(contract, "contract"), (cases, "cases")]}
    findings = source_clause_findings(data, rows, identities)
    return {"status": overall(findings, []), "changed": transact(root, writes), "clause_findings": findings}


def behavior_view_findings(root, p, documents):
    findings = []
    for name in sorted(documents):
        path = fingerprint_file(root, name)
        if not path.is_file(): continue
        text = markdown_structure(path.read_text(encoding="utf-8"))
        if BEHAVIOR_VIEW_START not in text and BEHAVIOR_VIEW_END not in text: continue
        try:
            matches = list(BEHAVIOR_VIEW_PATTERN.finditer(text))
            if len(matches) != 1 or text.count(BEHAVIOR_VIEW_START) != 1 or text.count(BEHAVIOR_VIEW_END) != 1:
                raise KitError("Keep one complete derived-view block")
            match = matches[0]
            metadata = json.loads(match.group(1))
            data = behavior_expand(read_json(fingerprint_file(root, metadata["document"])))
            expected = behavior_view_block(p, data, metadata["document"], metadata["kind"], metadata["units"], linked_source_cases(root, p, data))
            if match.group(0) != expected: raise KitError("Derived content differs from its inventory; review changed evidence then refresh the view")
        except (KitError, KeyError, TypeError, ValueError) as exc:
            findings.append({"status": "PENDING", "code": "behavior-view-stale", "path": name, "message": str(exc)})
    return findings


