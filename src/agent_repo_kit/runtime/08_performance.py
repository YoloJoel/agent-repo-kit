# Performance protocol: project tools produce samples, the verifier decides.


def performance_registry(root, policy):
    registry = policy.get("performance_contracts", {})
    if not isinstance(registry, dict) or any(not ID.fullmatch(key) or not isinstance(path, str)
                                             for key, path in registry.items()):
        raise KitError("performance_contracts must map stable IDs to agreement paths")
    for path in registry.values():
        safe(root, path)
    return registry


def performance_collector(check):
    argv = check.get("argv", [])
    return (check.get("type", "command") == "command" and argv[:2] == ["{python}", "hack/ai/assets/performance_gate.py"]
            and len(argv) >= 3 and check.get("required", True) and not check.get("case_report"))


def performance_read(root, relative, data=None):
    path = safe(root, relative)
    try:
        value = json.loads(data if data is not None else path.read_bytes())
    except (OSError, ValueError) as exc:
        raise KitError(f"Cannot read performance agreement {relative}: {exc}") from exc
    if not isinstance(value, dict) or type(value.get("schema_version")) is not int or value["schema_version"] != 1:
        raise KitError(f"Unsupported performance agreement schema at {relative}; expected version 1")
    return value


def performance_text(value):
    return isinstance(value, str) and bool(value.strip())


def performance_number(value):
    return type(value) in (int, float) and abs(value) <= 1e100 and math.isfinite(value)


def performance_agreement(root, relative, data=None):
    agreement = performance_read(root, relative, data)
    metrics = agreement.get("metrics")
    if (not performance_text(agreement.get("id")) or not ID.fullmatch(agreement["id"])
            or not performance_text(agreement.get("check")) or not isinstance(metrics, dict) or not metrics):
        raise KitError(f"Performance agreement {relative} needs an ID, collector check and metrics")
    for field in ("paths", "inputs"):
        paths = agreement.get(field)
        if not isinstance(paths, list) or not paths or len(set(map(str, paths))) != len(paths):
            raise KitError(f"Performance agreement {relative} needs distinct {field}")
        for path in paths:
            if path != "." or field != "paths":
                safe(root, path)
    source = agreement.get("source")
    if not isinstance(source, dict) or not performance_text(source.get("clause")):
        raise KitError(f"Performance agreement {relative} needs source.path and source.clause")
    safe(root, source.get("path"))
    conditions = agreement.get("conditions")
    if (not isinstance(conditions, dict)
            or not all(conditions.get(key) not in (None, "", [], {}) for key in ("workload", "environment", "resource_limits"))
            or type(conditions.get("warmup")) is not int or conditions["warmup"] < 0
            or not performance_number(conditions.get("window_seconds")) or conditions["window_seconds"] <= 0
            or type(conditions.get("repetitions")) is not int or conditions["repetitions"] < 1):
        raise KitError(f"Performance agreement {relative} needs workload, environment, limits, warmup, window and repetitions")
    for name, metric in metrics.items():
        if (not performance_text(name) or not isinstance(metric, dict)
                or not all(performance_text(metric.get(key)) for key in ("unit", "boundary", "denominator"))
                or metric.get("direction") not in {"lower", "higher"}
                or metric.get("aggregate") not in {"min", "max", "mean", "median", "p99"}
                or type(metric.get("required", True)) is not bool
                or any(key in metric and not performance_number(metric[key]) for key in ("absolute", "relative_max_regression_pct"))
                or metric.get("required", True) and not ({"absolute", "relative_max_regression_pct"} & metric.keys())):
            raise KitError(f"Performance metric {name} needs fixed semantics, aggregation and numeric thresholds")
    guards = agreement.get("guards")
    if (not isinstance(guards, dict) or not guards.get("behavior") or set(guards) - {"behavior", "resource", "fault"}
            or any(not isinstance(ids, list) or not ids or any(not performance_text(name) for name in ids)
                   or len(set(ids)) != len(ids) for ids in guards.values())):
        raise KitError(f"Performance agreement {relative} needs distinct behavioral and applicable resource/fault assertions")
    return agreement


def performance_catalog(root, p, ref=None):
    if ref:
        stored = git(root, "show", ref + ":" + POLICY, optional=True)
        if not stored:
            return {}
        p = json.loads(stored)
    catalog = {}
    for identity, path in performance_registry(root, p).items():
        raw = git(root, "show", f"{ref}:{path}", optional=True) if ref else None
        if ref and raw is None:
            raise KitError(f"Accepted performance agreement is missing at {ref}:{path}")
        agreement = performance_agreement(root, path, raw)
        if identity != agreement["id"]:
            raise KitError(f"Performance agreement ID must match its registry entry {identity}")
        catalog[identity] = (path, agreement, digest(raw if ref else safe(root, path).read_bytes()))
    return catalog


def performance_paths(contract):
    relative, agreement, _ = contract
    return [*agreement["paths"], *agreement["inputs"], agreement["source"]["path"], relative]


def performance_matches(contract, paths):
    return any(under(path, prefix) for prefix in performance_paths(contract) for path in paths)


def performance_plan(plan):
    entries = plan.get("performance", [])
    if (not isinstance(entries, list) or any(not isinstance(item, dict) or not performance_text(item.get("agreement"))
                                             or set(item) - {"agreement", "replaces", "decision"}
                                             or bool(item.get("replaces")) != bool(item.get("decision"))
                                             or any(not performance_text(item[field]) for field in ("replaces", "decision") if field in item)
                                             for item in entries)):
        raise KitError("behavior-plan.performance requires agreement paths and optional replaces/decision pairs")
    return entries


def performance_reference(root, p, directory, change, relative):
    """Resolve inputs attached to a native Change after its directory is archived."""
    safe(root, relative)
    active = p["paths"]["changes"] + "/" + change + "/"
    if directory.parent.name == "archive" and relative.startswith(active):
        return (directory.relative_to(root) / relative[len(active):]).as_posix()
    return relative


def performance_findings(root, p, directory, metadata, phase, refs, changed):
    comparison, original, _ = refs
    current = performance_catalog(root, p)
    ref = original or comparison or "HEAD"
    previous = performance_catalog(root, p, ref)
    plan = performance_plan(behavior_plan(root, p, metadata["id"]))
    if not current and not previous and not plan:
        return {}, []
    findings = []
    applicable = {}
    for identity in sorted(current.keys() | previous.keys()):
        before, after = previous.get(identity), current.get(identity)
        contract = before or after
        declared = phase == "ready" and (
            any(change_includes_path(metadata, path) for path in performance_paths(contract) if path != ".")
            or any(performance_matches(contract, [scope]) for scope in metadata["scope"] if scope != "."
                   and change_includes_path(metadata, scope)))
        if declared or performance_matches(contract, changed) or after != before and POLICY in changed:
            applicable[identity] = contract
    seen, authorized = set(), set()
    for item in plan:
        path = item["agreement"]
        resolved = performance_reference(root, p, directory, metadata["id"], path)
        agreement = performance_agreement(root, resolved)
        identity = agreement["id"]
        if identity in seen:
            raise KitError(f"Duplicate performance agreement {identity} in behavior plan")
        seen.add(identity)
        target = (path, agreement, digest(safe(root, resolved).read_bytes()))
        incumbent = previous.get(identity) or current.get(identity)
        if incumbent and incumbent != target:
            reference = item.get("decision")
            decision = safe(root, reference) if reference else None
            text = decision.read_text(encoding="utf-8") if decision and decision.is_file() else ""
            marker = f"{identity} {incumbent[2]} {target[2]}"
            if (item.get("replaces") != identity or not reference or not under(reference, p["paths"]["adr"])
                    or (adr_status(text) or (None,))[0] != "Accepted"
                    or proposal_field(text, "Performance-Transition") != marker
                    or not any(f.is_file() for f in (directory / "specs").glob("**/*.md"))):
                findings.append({"status": "PENDING", "code": "performance-decision",
                                 "message": f"Replacing {identity} requires a Change delta and Accepted ADR with Performance-Transition: {marker}"})
                applicable[identity] = incumbent
                continue
            authorized.add(identity)
        elif item.get("replaces") and not incumbent:
            findings.append({"status": "PENDING", "code": "performance-decision", "message": f"Original agreement for {identity} is missing."})
            continue
        applicable[identity] = target
    for identity, before in previous.items():
        after = current.get(identity)
        synchronized = (directory.parent.name == "archive" and identity in authorized and after
                        and applicable[identity][2] == after[2])
        if before != after and not synchronized:
            findings.append({"status": "FAIL", "code": "performance-current-policy",
                             "message": f"Keep accepted performance agreement {identity} unchanged during the Change. Put a proposed replacement in the behavior plan and sync after native archive."})
    if applicable:
        design, _ = workflow_document(root, directory, "design.md")
        if not design.strip() or FILL in design:
            findings.append({"status": "PENDING", "code": "performance-design",
                             "message": "State workload, topology, resource ownership, and applicable isolation/rollback in the Change Design."})
    return applicable, findings


def performance_input_signature(root, p, directory, change, contract, check, plan):
    relative, agreement, _ = contract
    references = [relative, agreement["source"]["path"], *agreement["inputs"]]
    references += [item["decision"] for item in plan if item["agreement"] == relative and item.get("decision")]
    inputs = {}
    for path in references:
        file = safe(root, performance_reference(root, p, directory, change, path))
        inputs[path] = digest(file.read_bytes()) if file.is_file() else None
    source = safe(root, performance_reference(root, p, directory, change, agreement["source"]["path"]))
    clause = r"(?<![\w-])" + re.escape(agreement["source"]["clause"]) + r"(?![\w-])"
    if None in inputs.values() or not re.search(clause, source.read_text(encoding="utf-8")):
        raise KitError(f"Performance agreement {agreement['id']} needs real input files and an identifiable authority clause")
    return {"inputs": inputs, "collector": check, "agreement": agreement}


def performance_binding_files(root, p, change):
    paths = set()
    for relative in performance_registry(root, p).values():
        agreement = performance_agreement(root, relative)
        paths.update([relative, *agreement["inputs"], agreement["source"]["path"]])
    if change:
        directory, _ = change_at(root, p, change)
        for item in performance_plan(behavior_plan(root, p, change)):
            relative = performance_reference(root, p, directory, change, item["agreement"])
            agreement = performance_agreement(root, relative)
            paths.add(relative)
            paths.update(performance_reference(root, p, directory, change, value)
                         for value in [*agreement["inputs"], agreement["source"]["path"]])
            if item.get("decision"):
                paths.add(item["decision"])
    return sorted(path for path in paths if path != ".")


def performance_aggregate(values, aggregate):
    if aggregate == "p99":
        return sorted(values)[math.ceil(len(values) * 0.99) - 1]
    return {"min": min, "max": max, "mean": statistics.mean, "median": statistics.median}[aggregate](values)


def performance_parse(agreement, raw, run_id, phase):
    if (not isinstance(raw, dict) or raw.get("schema_version") != 1 or raw.get("run_id") != run_id
            or raw.get("experiment") != agreement["id"] or raw.get("phase") != phase):
        raise KitError("Measurement must come from the current collector invocation and protocol")
    if dump(raw.get("conditions")) != dump(agreement["conditions"]):
        raise KitError("Observed workload, resource limits, environment or sampling conditions differ from the agreement")
    if not isinstance(raw.get("samples"), dict) or not isinstance(raw.get("guards"), dict):
        raise KitError("Raw performance samples and guards must be objects")
    metrics, guards = {}, []
    repetitions = agreement["conditions"]["repetitions"]
    for name, metric in agreement["metrics"].items():
        series = raw["samples"].get(name)
        expected = {field: metric[field] for field in ("unit", "boundary", "denominator")}
        values = series.get("values") if isinstance(series, dict) else None
        if (not isinstance(values, list) or len(values) != repetitions or not all(performance_number(x) for x in values)
                or any(series.get(field) != value for field, value in expected.items())):
            metrics[name] = {"status": "PENDING", "reason": "Missing samples, wrong count, unit, boundary or denominator"}
        else:
            metrics[name] = {"status": "PASS", "value": performance_aggregate(values, metric["aggregate"])}
    for domain, identities in agreement["guards"].items():
        observed = raw["guards"].get(domain)
        for identity in identities:
            values = observed.get(identity) if isinstance(observed, dict) else None
            state = ("PENDING" if not isinstance(values, list) or len(values) != repetitions or any(type(x) is not bool for x in values)
                     else "PASS" if all(values) else "FAIL")
            guards.append({"domain": domain, "id": identity, "status": state})
    return metrics, guards


def performance_absolute(value, metric):
    limit = metric.get("absolute")
    lower = metric["direction"] == "lower"
    met = limit is None or (value <= limit if lower else value >= limit)
    return {"status": "PASS" if met else "FAIL", "limit": limit, "value": value}


def performance_judgment(agreement, candidate, guards, baseline=None):
    metrics = []
    for name, data in candidate.items():
        metric = agreement["metrics"][name]
        entry = {"name": name, **{field: metric[field] for field in ("unit", "boundary", "denominator", "direction", "aggregate")},
                 "required": metric.get("required", True), **data}
        original = baseline[0].get(name, {}) if baseline else {}
        if original.get("status") == "PASS" and "absolute" in metric:
            entry["baseline_absolute"] = performance_absolute(original["value"], metric)
        if data["status"] == "PASS":
            states = []
            if "absolute" in metric:
                entry["absolute"] = performance_absolute(data["value"], metric)
                states.append(entry["absolute"])
            if "relative_max_regression_pct" in metric:
                limit = metric["relative_max_regression_pct"]
                relative = {"status": "PENDING", "limit_pct": limit, "reason": "Need comparable original samples with passing baseline guards and a nonzero denominator"}
                if original.get("status") == "PASS" and original["value"] != 0 and all(guard["status"] == "PASS" for guard in baseline[1]):
                    original_value = original["value"]
                    delta = 100 * (data["value"] - original_value) / abs(original_value)
                    if metric["direction"] == "higher":
                        delta = -delta
                    if math.isfinite(delta):
                        relative = {"status": "PASS" if delta <= limit else "FAIL", "limit_pct": limit,
                                    "regression_pct": delta, "original": original_value}
                entry["relative"] = relative
                states.append(relative)
            entry["status"] = overall(states, [])
        metrics.append(entry)
    return {"metrics": metrics, "guards": guards,
            "status": overall(guards + [metric for metric in metrics if metric["required"]], [])}


def performance_original_sources(root, p, metadata, agreement, ref, anchored_sources=None):
    scope = agreement["paths"]
    experiment = {**metadata, "scope": scope, "scope_exclusions": []}
    return established_behavior(root, p, experiment, metadata["id"], ref, anchored_sources=anchored_sources)


def performance_run(root, p, directory, metadata, contract, phase, refs, fingerprint_before, run_dir, selected, findings):
    relative, agreement, _ = contract
    identity = agreement["id"]
    result = {"id": identity, "agreement": relative, "source": agreement["source"], "schema_version": 1}
    compare = any("relative_max_regression_pct" in metric for metric in agreement["metrics"].values())
    check = next((check for check in p["checks"] if check["name"] == agreement["check"]), None)
    required_phases = {"ready", "delivery"} if compare else {"delivery"}
    if check is None or not performance_collector(check) or not required_phases.issubset(check.get("phases", ["ready", "delivery"])):
        return {**result, "status": "PENDING", "reason": "Register a required protocol-1 collector in policy.checks for this phase"}, None
    plan = performance_plan(behavior_plan(root, p, metadata["id"]))
    try:
        signature = performance_input_signature(root, p, directory, metadata["id"], contract, check, plan)
    except KitError as exc:
        return {**result, "status": "PENDING", "reason": str(exc)}, None
    if phase == "ready" and not compare:
        return {**result, "status": "PASS", "reason": "Candidate-only absolute agreement; no original measurement required"}, None
    if selected and check["name"] not in selected:
        return {**result, "status": "NOT_RUN", "reason": "Required performance collector was not selected"}, None
    _, original_ref, trusted = refs
    if phase == "ready" and (not trusted or any(f["code"] in {"baseline-late", "baseline-origin", "baseline-anchored"} for f in findings)):
        return {**result, "status": "PENDING", "reason": "Restore the confirmed pre-change source to collect the performance baseline"}, None
    signature_sha = digest(dump(signature).encode())
    anchor_file = directory / "performance-baselines.json"
    anchors = read_json(anchor_file, {})
    anchor = anchors.get(identity, {})
    source_ref = original_ref or (git(root, "rev-parse", "HEAD", optional=True) or b"").decode().strip() or None
    if phase == "ready":
        sources = performance_original_sources(root, p, metadata, agreement, source_ref)
        current = scoped_sources(root, p, agreement["paths"])
        expanded_scope = {**metadata, "scope": agreement["paths"], "scope_exclusions": []}
        accepted = latest_accepted_sources(root, p, expanded_scope)
        if (not sources or current != sources
                or any(sources.get(path) != sha for path, sha in accepted.items())):
            return {**result, "status": "PENDING", "reason": "Original affected source paths differ or cannot be established"}, None
        if anchor and (anchor.get("signature") != signature_sha or anchor.get("source_ref") != source_ref):
            return {**result, "status": "PENDING", "reason": "Keep existing original evidence. Re-establish on the genuine original using a distinct Change or restore the frozen inputs."}, None
    side = "baseline" if phase == "ready" else "candidate"
    output = run_dir / f"performance-{identity}.json"
    collector_dir = run_dir / f"collector-{identity}"
    collector_dir.mkdir()
    observation = run_check(root, check, collector_dir, execution_env={"ARK_PERFORMANCE_PROTOCOL": "1", "ARK_PERFORMANCE_REPORT": str(output),
                                                                          "ARK_PERFORMANCE_PHASE": side, "ARK_PERFORMANCE_ID": identity,
                                                                          "ARK_RUN_ID": run_dir.name})
    result["collector"] = observation
    result.update(signature=signature_sha, input_sha256=signature["inputs"])
    if observation["status"] != "PASS":
        return {**result, "status": observation["status"], "reason": "Performance collector did not pass"}, None
    try:
        if output.stat().st_size > 32 * 1024 * 1024:
            raise KitError("Performance collector exceeds the raw evidence limit")
        raw_bytes = safe(root, output.relative_to(root).as_posix()).read_bytes()
        result["raw"] = {"path": output.relative_to(root).as_posix(), "sha256": digest(raw_bytes), "run_id": run_dir.name}
        raw = json.loads(raw_bytes)
        values, guards = performance_parse(agreement, raw, run_dir.name, side)
    except (KitError, OSError, ValueError) as exc:
        return {**result, "status": "PENDING", "reason": str(exc)}, None
    if phase == "ready":
        judgment = performance_judgment(agreement, values, guards)
        # Baseline can already violate the limit. Preserve that fact independently of evidence validity.
        for entry in judgment["metrics"]:
            if "absolute" in entry:
                entry["baseline_absolute"] = entry.pop("absolute")
            entry.pop("relative", None)
            entry["status"] = values[entry["name"]]["status"]
        result.update(judgment, status=overall(guards + [entry for entry in judgment["metrics"] if entry["required"]], []))
        if result["status"] != "PASS" or anchor:
            return result, None
        record = {"schema_version": 1, "change": metadata["id"], "experiment": identity, "signature": signature,
                  "source_ref": source_ref, "source_files": sources, "ready_fingerprint": fingerprint_before,
                  "collector": observation, "collector_log": safe(root, observation["log"]).read_text(encoding="utf-8", errors="replace"),
                  "raw": raw_bytes.decode("utf-8"), "raw_sha256": digest(raw_bytes), "run_id": run_dir.name}
        content = dump(record)
        sha = digest(content.encode())
        path = evidence_root(p) + "/performance/" + sha + ".json"
        result["baseline"] = {"snapshot": path, "sha256": sha, "run_id": run_dir.name, "source_ref": source_ref}
        return result, (path, content, {**result["baseline"], "signature": signature_sha})
    baseline = None
    if compare:
        try:
            path = anchor["snapshot"]
            snapshot = safe(root, path).read_bytes()
            record = json.loads(snapshot)
            if (not trusted or digest(snapshot) != anchor["sha256"] or record["signature"] != signature
                    or record["change"] != metadata["id"] or record["experiment"] != identity or record["source_ref"] != source_ref
                    or record["source_files"] != performance_original_sources(root, p, metadata, agreement, source_ref, record["source_files"])
                    or record["collector"]["environment"] != observation["environment"]
                    or digest(record["raw"].encode()) != record["raw_sha256"]):
                raise KitError("Original evidence, environment or fingerprint no longer matches")
            baseline = performance_parse(agreement, json.loads(record["raw"]), record["run_id"], "baseline")
            result["baseline"] = {key: anchor[key] for key in ("snapshot", "sha256", "run_id", "source_ref")}
        except (KeyError, TypeError, KitError, OSError, ValueError) as exc:
            result["baseline_gap"] = ("Restore comparable original evidence and rerun from the confirmed original. "
                                      + (str(exc) if anchor else "No original snapshot recorded."))
    result.update(performance_judgment(agreement, values, guards, baseline))
    return result, None


def persist_performance_baselines(root, directory, baseline_writes):
    pointer = directory / "performance-baselines.json"
    with lock(root, "performance-baselines"):
        anchors = read_json(pointer, {})
        if any(identity in anchors for identity, _ in baseline_writes):
            raise KitError("Performance baseline was recorded concurrently; retain it and rerun against the original.")
        writes = {path: content for _, (path, content, _) in baseline_writes}
        anchors.update({identity: anchor for identity, (_, _, anchor) in baseline_writes})
        writes[pointer.relative_to(root).as_posix()] = dump(anchors)
        transact(root, writes)
