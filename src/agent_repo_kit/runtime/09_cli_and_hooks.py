def context(root, p, session="default"):
    selection = work_selection(root, p)
    declared = active(root, session)
    change = None
    if not selection["ambiguous"]:
        candidates = [item for item in selection["candidates"] if not change_is_archived(root, p, root / item["path"])]
        if len(candidates) == 1:
            change = candidates[0]["id"]
        elif declared:
            try:
                directory, metadata = change_at(root, p, declared)
                if not change_is_archived(root, p, directory) and metadata.get("state") != "complete" and not candidates:
                    change = declared
            except KitError:
                pass
    resume = None
    if change:
        directory, _ = change_at(root, p, change)
        resume = (directory / "checkpoint.md").relative_to(root).as_posix()
    return {"project": str(root), "mode": p["mode"], "active_change": change, "declared_change": declared,
            "selection": selection, "affected_knowledge": knowledge_navigation(root, p, selection["changed_files"]),
            "behavior_impact": behavior_impact(root, p, selection["changed_files"], scan_sources=False),
            "routing": {"facts": p["paths"]["baseline"], "behavior": p["paths"]["specs"], "decisions": p["paths"]["adr"], "work": p["paths"]["changes"]},
            "workflow": "Use OpenSpec, another development tool or direct conversation. Read relevant rules/evidence; run local checks before claiming delivery. No daily toolkit Skill or activation is required.",
            "resume": f"Read {resume} and actual diff." if resume else "Inspect candidate work and actual diff; overlapping scope stays ambiguous. No task is guessed from modification time.",
            "last_check": ".ai/runtime/last-check.json", "meaning": "Navigation and diff-based association; no tests, whole-repository inventory or semantic certification on startup"}


def impact(root, p, base=None):
    changed, renames = changed_diff(root, base)
    selection = work_selection(root, p, changed, renames=renames)
    affected = set(knowledge_navigation(root, p, selection["changed_files"]))
    documents = [item for item in knowledge_status(root, p)["documents"] if item["document"] in affected]
    result = {"status": "PENDING" if selection["ambiguous"] or any(item["freshness"] == "stale" for item in documents) else "PASS",
              "base": base, "selection": selection, "knowledge": documents, "behavior": behavior_impact(root, p, selection["changed_files"]), "created_at": now(),
              "meaning": "Path/hash impact candidates require semantic review; no automatic business conclusion"}
    atomic(safe(root, ".ai/runtime/last-impact.json"), dump(result))
    return result


def local_check(root, p, base=None, local=True):
    token = LOCAL_CHECK_COMPARISON.set(local)
    try:
        return scoped_local_check(root.resolve(), p, base, local)
    finally:
        LOCAL_CHECK_COMPARISON.reset(token)


def scoped_local_check(root, p, base, local):
    findings = structure_findings(root, p)
    documents = DocumentChecks(root, p, base) if local else None
    missing_base = documents and documents.comparison is None and documents.findings
    blocked = overall(findings, []) != "PASS" or bool(missing_base and documents.has_worktree)
    routing_base = None if missing_base and not documents.has_worktree else base
    result = ({"status": overall(findings, []), "findings": findings} if blocked
              else ci_verify(root, p, routing_base, local=local, documents=documents))
    result.setdefault("findings", findings)
    result.update(created_at=now(), execution="local" if local else "ci", base=base)
    result["business_checks_executed"] = bool(result.get("executed_check_count", 0))
    if documents:
        documents.report(result, can_run=not blocked)
        if documents.final_diff is not None and documents.routing is not None and documents.jobs:
            try:
                recheck_local_routing(root, p, documents, result)
            except (KitError, OSError, TypeError, ValueError) as exc:
                finding = {"status": "PENDING", "code": "routing-inputs-changed",
                           "message": f"Cannot verify business scope on the final diff: {exc}"}
                result.setdefault("changes", []).append(finding)
                result["status"] = overall([{"status": result["status"]}, finding], [])
    if documents and documents.diff is not None:
        changed = (documents.final_diff or documents.diff)[0]
    else:
        changed = [] if documents and documents.findings else changed_files(root, base)
    result["knowledge_review_candidates"] = knowledge_navigation(root, p, changed)
    result["behavior_review_candidates"] = behavior_impact(root, p, changed)
    if safe(root, ".ai/behavior-review.json").is_file() and not result.get("changes"):
        scoped = behavior_scope_findings(root, p, changed)
        result["findings"].extend(scoped)
        result["status"] = overall([{"status": result["status"]}, *scoped], [])
    delivery = any(item.get("phase") == "delivery" for item in result.get("changes", []))
    result["stage"] = "candidate-delivery" if delivery or result.get("behavior_files") or result.get("lightweight_files") else "structure-or-documents"
    if local and base:
        # Document diagnostics can leave changed empty without a proved comparison.
        has_final_paths = documents.final_diff is not None or (documents.diff is None and not documents.findings)
        final_paths = changed if has_final_paths else None
        if refresh := capability_index_check_refresh(root, p, base, final_paths):
            result["capability_index_refresh"] = refresh
    atomic(safe(root, ".ai/runtime/last-check.json"), dump(result))
    return result


def install_git_hook(root, p):
    """Opt-in local enforcement; custom hooks are never replaced or appended blindly."""
    location = git(root, "rev-parse", "--git-path", "hooks/pre-commit").decode().strip()
    path = Path(location)
    path = path if path.is_absolute() else root / path
    common = Path(git(root, "rev-parse", "--git-common-dir").decode().strip())
    common = common if common.is_absolute() else root / common
    if not (path.resolve().is_relative_to(root.resolve()) or path.resolve().is_relative_to(common.resolve())):
        raise KitError("A shared/global hooksPath is outside this repository; use its existing hook manager")
    if path.is_symlink() or path.parent.is_symlink():
        raise KitError("Refusing a symlinked Git hook path")
    command = shlex.quote(Path(sys.executable).as_posix())
    content = '#!/bin/sh\n# agent-repo-kit local check\nroot=$(git rev-parse --show-toplevel) || exit 1\nexec ' + command + ' "$root/hack/ai/ark.py" --repo "$root" check\n'
    if path.exists() and path.read_text(encoding="utf-8") != content:
        return {"status": "PENDING", "path": str(path), "message": "Existing custom hook preserved. Add the local check to its reachable execution path using the existing project hook manager."}
    atomic(path, content)
    path.chmod(path.stat().st_mode | 0o111)
    return {"status": "PASS", "path": str(path), "meaning": "Local pre-commit check installed; remote hosting and CI are unnecessary. Git hooks can be bypassed and are not server protection."}


def lightweight_input_signature(root, p, base):
    """Bind candidate bytes/modes and the lightweight declarations themselves."""
    paths = set(changed_files(root, base))
    paths.update(path.relative_to(root).as_posix() for path in safe(root, ".ai/notes").glob("*.json"))
    inputs = {}
    for relative in sorted(paths):
        path = safe(root, relative)
        inputs[relative] = ({"sha256": digest(path.read_bytes()), "executable": bool(path.stat().st_mode & 0o111)}
                            if path.is_file() else None)
    return {"fingerprint": fingerprint(root, p), "inputs": inputs}


def local_verification_routing(root, p, changed, renames, comparison):
    """Resolve local scope and current gates without running or publishing checks."""
    accepted = stored_consumer_acceptances(root)
    active = (read_json(directory / "ark.json") if (directory / "ark.json").is_file()
              else file_change_metadata(root, p, directory) for directory in change_directories(root, p))
    changed, renames = delivery_consumer_diff(root, p, active, (changed, renames), accepted)
    immutable = []
    for relative in changed:
        old = git(root, "show", f"{comparison}:{relative}", optional=True)
        if old is None:
            continue
        path = safe(root, relative)
        new = path.read_bytes() if path.is_file() else b""
        if under(relative, p["paths"]["changes"] + "/archive") and old != new:
            immutable.append({"status": "FAIL", "code": "archive-history", "message": f"Archived history changed; add a supplemental change: {relative}"})
        if (under(relative, p["paths"]["baseline"] + "/raw") or under(relative, evidence_root(p))) and old != new:
            immutable.append({"status": "FAIL", "code": "raw-history", "message": f"Historical raw evidence changed: {relative}"})
    immutable.extend(accepted_adr_findings(root, p, changed))
    authority = performance_authority(root, p, comparison)
    plans = active_performance_paths(root, p, changed)
    performance_paths_changed = performance_changed_paths(p, authority, changed, renames, plans)
    consumer_history, verified = continuity_global_findings(root, p, changed, accepted)
    immutable.extend(consumer_history)
    drift = consumer_runtime_drift(root, p, accepted, verified)
    changed = sorted(set(changed) | (set().union(*drift.values()) - {POLICY}))
    consumer_paths = continuity_changed_paths(root, p, changed, renames, accepted)
    governed = performance_paths_changed | consumer_paths
    behavior = candidate_behavior_paths(root, p, changed, comparison, renames, governed=governed)
    lightweight = set()
    for path in safe(root, ".ai/notes").glob("*.json"):
        if path.relative_to(root).as_posix() not in changed:
            continue
        note = read_json(path)
        if not note.get("reason") or not note.get("reviewer") or note.get("kind") not in {"docs", "mechanical", "test-only"}:
            continue
        for relative, expected in note.get("files", {}).items():
            target = safe(root, relative)
            actual = digest(target.read_bytes()) if target.is_file() else None
            if actual == expected:
                lightweight.add(relative)
    protected = ({path for path in lightweight if matching_artifact_rules(p, [path])}
                 | managed_rename_paths(behavior, renames) | governed)
    lightweight -= protected
    behavior = [relative for relative in behavior if relative not in lightweight]
    consumer_changes = scoped_consumer_drift_changes(root, p, changed, accepted, verified, drift)
    selection = work_selection(root, p, changed, behavior, consumer_changes=consumer_changes)
    candidates = [item["id"] for item in selection["candidates"]]
    uncovered = [path for path in behavior if not any(path in item["files"] for item in selection["candidates"])]
    results = list(immutable) + delivery_knowledge_findings(root, p, changed)
    return {"changed": changed, "accepted": accepted, "authority": authority, "drift": drift,
            "behavior": behavior, "lightweight": lightweight, "selection": selection,
            "candidates": candidates, "uncovered": uncovered, "findings": results}


def local_routing_binding(root, routing):
    scope_inputs = {path for path in routing["changed"]
                    if any(under(path, candidate["path"]) for candidate in routing["selection"]["candidates"])}
    files = set(routing["behavior"]) | routing["lightweight"] | scope_inputs
    return {"inputs": {path: document_file_state(root, path) for path in files},
            "candidates": routing["selection"]["candidates"], "overlaps": routing["selection"]["overlaps"],
            "drift": routing["drift"]}


def uncovered_behavior_findings(routing):
    if not routing["uncovered"]:
        return []
    return [{"status": "FAIL", "code": "untracked-behavior-change", "message":
             f"Behavior/configuration changes need a scoped active or newly archived change: {routing['uncovered']}"}]


def wrong_classification(root, p, candidate):
    change = candidate["id"]
    if candidate["files"] and change_at(root, p, change)[1]["kind"] == "docs":
        return {"status": "FAIL", "code": "classification", "message":
                f"{change} is marked docs but intersects behavior/configuration changes."}
    return None


def recheck_local_routing(root, p, documents, result):
    """Reapply the business gates to final files while keeping actual runs intact."""
    changed, renames = documents.final_diff
    routing = local_verification_routing(root, p, changed, renames, documents.comparison)
    findings = routing["findings"]
    selection = routing["selection"]
    if selection["ambiguous"]:
        result.update(code="ambiguous-change", candidates=routing["candidates"], overlaps=selection["overlaps"])
        findings.append({"status": "PENDING", "code": "ambiguous-change",
                         "message": "Overlapping work scopes match the final diff; clarify associations without guessing."})
    else:
        findings += uncovered_behavior_findings(routing)
        findings += [finding for candidate in selection["candidates"] if (finding := wrong_classification(root, p, candidate))]
    if local_routing_binding(root, routing) != documents.routing:
        findings.append({"status": "PENDING", "code": "routing-inputs-changed",
                         "message": "Business verification inputs or scope changed during local checks; verify the final diff."})
    result.update(behavior_files=routing["behavior"], status=overall([{"status": result["status"]}, *findings], []))
    previous = result.setdefault("changes", [])
    previous.extend(finding for finding in findings if finding not in previous)


def ci_verify(root, p, base, local=False, documents=None):
    """Re-execute candidate changes; never trust committed verification reports."""
    if (not base or set(base) == {"0"}) and not local:
        raise KitError("CI requires a real comparison base; configure the main-branch base for an initial push.")
    changed, renames = documents.diff if documents and documents.diff is not None else changed_diff(root, base)
    without_git = git(root, "rev-parse", "--is-inside-work-tree", optional=True) is None
    if local and without_git:
        changed = local_verification_paths(root, p)
    comparison = (documents.comparison if documents and documents.diff is not None else
                  git(root, "merge-base", base, "HEAD").decode().strip() if base else "HEAD")
    routing = local_verification_routing(root, p, changed, renames, comparison)
    changed, accepted, authority, drift = (routing[key] for key in ("changed", "accepted", "authority", "drift"))
    behavior, lightweight, selection, candidates, results = (routing[key] for key in
        ("behavior", "lightweight", "selection", "candidates", "findings"))
    existing_performance, current_performance, _ = authority
    if documents and documents.diff is not None:
        documents.routing = local_routing_binding(root, routing)
    if selection["ambiguous"]:
        return {"status": overall(results + [{"status": "PENDING"}], []), "code": "ambiguous-change",
                "message": "Overlapping work scopes match the same real diff; clarify associations without guessing.",
                "changes": results, "candidates": candidates, "overlaps": selection["overlaps"],
                "behavior_files": behavior, "executed_check_count": 0}
    executed_count = 0
    handled_drift = set()
    results += uncovered_behavior_findings(routing)
    for candidate in selection["candidates"]:
        change = candidate["id"]
        affects_behavior = bool(candidate["files"])
        if finding := wrong_classification(root, p, candidate):
            results.append(finding)
        else:
            peers = [item for item in selection["candidates"] if item["id"] != change]
            plan = behavior_plan(root, p, change)
            directory, _ = change_at(root, p, change)
            prefix = directory.relative_to(root).as_posix()
            edited_protocol = any(f"{prefix}/{name}" in changed for name in ("behavior-plan.json", "performance-baselines.json"))
            frozen_protocol = edited_protocol and any(performance_receipts(root, p, directory, change))
            verified_adrs = scoped_local_new_adrs(root, p, candidate.get("consumer_files", []))
            has_delivery_obligations = bool(plan.get("consumers") or performance_plan(plan) or frozen_protocol or verified_adrs)
            report = verify(root, p, "delivery" if affects_behavior or has_delivery_obligations else "specification", change, base, peer_scopes=peers,
                            candidate_paths=candidate["files"], documents=documents,
                            read_only_change=bool(documents and documents.jobs))
            executed_count += sum(item["status"] in {"PASS", "FAIL"} and "argv" in item for item in report["checks"])
            row = {"status": report["status"], "change": change, "phase": report["phase"], "run_id": report["run_id"], "checks": report["checks"], "findings": report["findings"]}
            if "performance" in report:
                row.update(performance=report["performance"], fingerprint=report["fingerprint"])
            if "inherited_consumers" in report:
                row["inherited_consumers"] = report["inherited_consumers"]
            if report["status"] == "PASS" and report.get("consumer_original_sha256") and not change_is_archived(root, p, directory):
                handled_drift.update(tuple(item["old"]) for item in report["consumer_transitions"])
            results.append(row)
    for consumer, case, identity in sorted(drift.keys() - handled_drift):
        results.append({"status": "FAIL", "code": "inherited-consumer", "message":
                        f"Accepted observation inputs for {consumer} case {case} changed without a verified scoped replacement.",
                        "paths": sorted(drift[(consumer, case, identity)])})
    if not any(row.get("phase") == "delivery" for row in results):
        relevant = performance_obligations(authority, changed, local_origin=without_git)
        results.extend(unproven_performance(root, *authority, relevant))
        if any(current_performance.get(identity) != old for identity, old in existing_performance.items()):
            results.append({"status": "FAIL", "code": "performance-current-policy",
                            "message": "An accepted performance agreement was changed or removed without a scoped Change and decision."})
    light_checks = []
    light_findings = []
    if lightweight:
        run_dir = safe(root, ".ai/runtime/runs/light-" + uuid.uuid4().hex[:12])
        run_dir.mkdir(parents=True)
        start_signature = lightweight_input_signature(root, p, base)
        for check in p["checks"]:
            if performance_collector(check) or "delivery" not in check.get("phases", ["ready", "delivery"]):
                continue
            if check.get("type", "command") == "command":
                light_checks.append(documents.run(check, run_dir, reuse=True) if documents else run_check(root, check, run_dir))
            elif check.get("required", True):
                light_checks.append({"name": check["name"], "required": True, "status": "NOT_RUN", "reason": "Required outside verification needs a scoped change/evidence record."})
        if documents:
            light_checks = documents.retain_checks(light_checks, run_dir.name)
        if lightweight_input_signature(root, p, base) != start_signature:
            light_findings.append({"status": "FAIL", "code": "inputs-changed",
                                   "message": "Lightweight verification inputs changed while checks were running; inspect the resulting diff and rerun on the reviewed inputs."})
        results += light_findings
        atomic(run_dir / "result.json", dump({"checks": light_checks, "findings": light_findings,
                                               "fingerprint": start_signature["fingerprint"], "inputs": start_signature["inputs"],
                                               "status": overall(light_findings, light_checks)}))
    results += delivery_knowledge_findings(root, p, changed)
    light_count = sum(item["status"] in {"PASS", "FAIL"} and "reused_run_id" not in item for item in light_checks)
    return {"status": overall(results, light_checks), "execution": "local" if local else "ci", "base": base, "executed_check_count": executed_count + light_count, "behavior_files": behavior, "lightweight_files": sorted(lightweight), "lightweight_checks": light_checks, "lightweight_findings": light_findings, "changes": results, "control_review": "Review lightweight declarations and policy/runtime/CI/manifest changes independently; repository-controlled checks are not a security boundary."}


def note_change(root, p, scope, kind, reason, reviewer, base=None):
    for relative in scope:
        if relative != ".":
            safe(root, relative)
    candidates = changed_files(root, base)
    if git(root, "rev-parse", "--is-inside-work-tree", optional=True) is None:
        candidates = list(inventory_files(root, p))
    files = {}
    for relative in candidates:
        if any(under(relative, prefix) for prefix in scope) and not excluded(relative, p):
            path = safe(root, relative)
            files[relative] = digest(path.read_bytes()) if path.is_file() else None
    if not files or not reason.strip() or not reviewer.strip():
        raise KitError("A lightweight note needs changed in-scope files, an actual nonbehavior rationale, and a reviewer identity")
    identifier = uuid.uuid4().hex[:12]
    relative = ".ai/notes/" + identifier + ".json"
    atomic(safe(root, relative), dump({"schema_version": 1, "kind": kind, "reason": reason, "reviewer": reviewer, "created_at": now(), "files": files, "meaning": "Reviewed nonbehavior declaration, not automatic semantic classification. CI reruns configured project checks."}))
    return {"status": "PASS", "meaning": "Lightweight declaration recorded; verification is separate", "note": relative, "files": sorted(files)}


def hook(root, p, action, agent, payload):
    session = str(payload.get("session_id", "default"))
    if action == "session":
        # No scanning, model call, business tests, or mutation on session startup.
        return {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": dump(context(root, p, session))}}
    if payload.get("stop_hook_active"):
        return {}
    declared = active(root, session)
    navigation = context(root, p, session)
    change = navigation["active_change"]
    if navigation["selection"]["ambiguous"]:
        return {"systemMessage": "Several work items overlap the actual diff. Keep a pending handoff and clarify association; no automatic selection or forced continuation."}
    if not change:
        return {"systemMessage": "Behavior differences need scoped work and local verification before declaring delivery. Save a checkpoint when pausing."} if navigation["selection"]["behavior_files"] else {}
    try:
        directory, metadata = change_at(root, p, change)
    except KitError:
        return {}
    checkpoint_path = directory / "checkpoint.md"
    state_text = checkpoint_path.read_text(encoding="utf-8") if checkpoint_path.is_file() else ""
    if metadata.get("state") in {"blocked", "paused"} or re.search(r"(?m)^Status:\s*(blocked|paused)\s*$", state_text):
        return {}
    verification = read_json(directory / "verification.json", {})
    fresh = verification.get("phase") == "delivery" and verification.get("status") == "PASS" and verification.get("fingerprint") == fingerprint(root, p, change)
    if fresh:
        return {}
    reason = f"Change {change} has no fresh PASS delivery verification. Run repository checks using the selected development workflow or save a blocked/pending checkpoint; do not declare the whole change complete."
    if p.get("hook_mode") != "enforce" or not declared:
        return {"systemMessage": reason}
    # At most one continuation for a session+turn, even if the model changes files.
    token = digest((session + "\0" + str(payload.get("turn_id", "turn"))).encode())[:24]
    marker = safe(root, ".ai/runtime/hook-stops/" + token + ".json")
    if marker.exists():
        return {"systemMessage": reason + " Automatic continuation already used; leaving a recoverable pending task."}
    atomic(marker, dump({"change": change, "created_at": now(), "fingerprint": fingerprint(root, p, change)}))
    return {"decision": "block", "reason": reason}


def replay_compare(root, before, after, ignored=None, reason=None):
    """Compare recorded JSON results; normalization is explicit and never edits inputs."""
    left, right = read_json(safe(root, before)), read_json(safe(root, after))
    raw_equal = left == right
    ignored = ignored or []
    if ignored and (not isinstance(reason, str) or not reason.strip()):
        raise KitError("Normalization requires a concrete nonbusiness-field reason")
    for pointer in ignored:
        parts = pointer.split("/")[1:] if pointer.startswith("/") else []
        if len(parts) < 2 or any(part in {"", "id", "input"} for part in parts):
            raise KitError("Normalize specific output leaf fields using JSON pointers; never IDs, inputs or the whole result")
        for value in (left, right):
            parent = value
            try:
                for encoded in parts[:-1]:
                    part = encoded.replace("~1", "/").replace("~0", "~")
                    parent = parent[int(part)] if isinstance(parent, list) else parent[part]
                key = parts[-1].replace("~1", "/").replace("~0", "~")
                item = parent[int(key)] if isinstance(parent, list) else parent[key]
                if isinstance(item, (list, dict)):
                    raise KitError("Normalization cannot remove a container")
                if isinstance(parent, list):
                    parent[int(key)] = "<explicitly-normalized>"
                else:
                    parent[key] = "<explicitly-normalized>"
            except (KeyError, IndexError, ValueError, TypeError) as exc:
                raise KitError("Normalization pointer must exist in both results: " + pointer) from exc
    return {"status": "PASS" if left == right else "FAIL", "raw_equal": raw_equal, "normalization": {"pointers": ignored, "reason": reason},
            "before_sha256": digest(safe(root, before).read_bytes()), "after_sha256": digest(safe(root, after).read_bytes()),
            "meaning": "JSON result equality under the declared normalization; not proof of complete behavioral coverage"}


def parser():
    ap = argparse.ArgumentParser(prog="ark", description="Agent Repo Kit: initialize once, keep evidence and checks current.")
    ap.add_argument("--version", action="version", version=VERSION)
    ap.add_argument("--repo", help="Repository/worktree root; defaults to discovery from cwd")
    sub = ap.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init")
    init.add_argument("path", nargs="?", default=".")
    init.add_argument("--mode", choices=["auto", "new", "existing"], default="auto")
    init.add_argument("--agents", help="Comma-separated adapters; defaults to all for new installs and preserves existing selection on repeat")
    init.add_argument("--hooks", action="store_true")
    init.add_argument("--ci", choices=["github"])
    init.add_argument("--upgrade", action="store_true")
    init.add_argument("--path", action="append", dest="mappings", help="Reuse an existing asset location: KEY=repository-relative-path")
    sub.add_parser("doctor")
    entry = sub.add_parser("entry").add_subparsers(dest="operation", required=True)
    entry.add_parser("refresh")
    entry.add_parser("status")
    onboarding = sub.add_parser("onboarding-status")
    onboarding.add_argument("--record", action="store_true", help="Persist a fresh final declaration check after all artifact/audit edits; does not run business tests")
    openspec = sub.add_parser("openspec").add_subparsers(dest="operation", required=True)
    openspec.add_parser("refresh")
    openspec.add_parser("status")
    openspec_review = openspec.add_parser("record")
    openspec_review.add_argument("--reviewer", required=True)
    ctx = sub.add_parser("context")
    ctx.add_argument("--session", default="default")
    affected = sub.add_parser("impact")
    affected.add_argument("--base")
    explanation = sub.add_parser("explain")
    explanation.add_argument("identity")
    rules = sub.add_parser("rules").add_subparsers(dest="operation", required=True)
    rules.add_parser("status")
    rules.add_parser("record").add_argument("--reviewer", required=True)
    external = sub.add_parser("external").add_subparsers(dest="operation", required=True)
    external.add_parser("status")
    external_record_parser = external.add_parser("record")
    external_record_parser.add_argument("--document", required=True)
    external_record_parser.add_argument("--reviewer", required=True)
    sub.add_parser("install-git-hook")
    baseline = sub.add_parser("baseline").add_subparsers(dest="operation", required=True)
    baseline.add_parser("inventory")
    capability = baseline.add_parser("capability-index", help="Read the reviewed business capability index")
    capability.add_argument("--write", action="store_true", help="Refresh the adopted Markdown block")
    capability.add_argument("--base", help="Use an explicit Git comparison baseline for document input protection")
    discover_scan_parser = baseline.add_parser("discover")
    discover_scan_parser.add_argument("--source", help="Page clues for one current production input")
    discover_scan_parser.add_argument("--offset", type=int, default=0)
    discover_scan_parser.add_argument("--limit", type=int, default=64)
    discover_scan_parser.add_argument("--expected-index-sha256", help="Previous page identity; required for continuation")
    baseline.add_parser("counterexamples", help="Preview behavior challenge, assertion and native case mappings")
    baseline_verify_parser = baseline.add_parser("verify")
    baseline_verify_parser.add_argument("--counterexamples", action="store_true", help="Verify mapped counterexample cases and retain per-unit evidence")
    baseline_verify_parser.add_argument("--check", action="extend", nargs="+", dest="selected",
                                               help="Configured check names; repeat for more groups, omit to run all configured checks")
    next_work = baseline.add_parser("next")
    next_work.add_argument("--record", action="store_true")
    next_work.add_argument("--compact", action="store_true")
    task = baseline.add_parser("behavior-tasks").add_subparsers(dest="task_action", required=True)
    for action in ("open", "status", "start", "resume", "finish"):
        step = task.add_parser(action)
        if action in ("start", "resume", "finish"):
            step.add_argument("--capability", required=True)
            step.add_argument("--stage", choices=GENERATION_STAGES, required=True)
        if action in ("resume", "finish"):
            step.add_argument("--attempt", required=True)
    packet = baseline.add_parser("work-packet")
    packet.add_argument("--capability", help="Existing capability ID; omitted selects accessible pending work")
    packet.add_argument("--max-source-bytes", type=int, default=12000)
    packet.add_argument("--max-excerpts", type=int, default=8)
    packet.add_argument("--record", action="store_true", help="Save navigation only; never record semantic approval")
    challenge_pkt = baseline.add_parser("challenge-packet")
    challenge_pkt.add_argument("--capability")
    challenge_pkt.add_argument("--max-source-bytes", type=int, default=24000)
    challenge_pkt.add_argument("--max-excerpts", type=int, default=16)
    challenge_pkt.add_argument("--output", help="Optional repo-relative path to write the self-contained challenge packet JSON")
    source_slice = baseline.add_parser("source-slice")
    source_slice.add_argument("--source", required=True)
    source_slice.add_argument("--start", type=int, default=1)
    source_slice.add_argument("--lines", type=int, default=80)
    source_slice.add_argument("--expected-sha256")
    case_drafts = baseline.add_parser("case-drafts")
    case_drafts.add_argument("--capability", required=True)
    case_drafts.add_argument("--offset", type=int, default=0)
    case_drafts.add_argument("--limit", type=int, default=32)
    case_drafts.add_argument("--expected-index-sha256")
    baseline.add_parser("discovery-status")
    baseline.add_parser("readback-questions").add_argument("--document", help="Optional additional Scenario questions; copies source-case stimuli from the recorded map")
    readback = baseline.add_parser("readback-open")
    readback.add_argument("--id", required=True)
    readback.add_argument("--document", required=True)
    readback.add_argument("--reviewer", required=True)
    readback.add_argument("--mode", choices=["same-agent-separate-pass", "separate-context-attested"], default="same-agent-separate-pass")
    readback.add_argument("--allow-partial", action="store_true", help="Allow unasked source cases explicitly; whole coverage stays PENDING")
    for operation in ("readback-predict", "readback-judge"):
        readback = baseline.add_parser(operation)
        readback.add_argument("--id", required=True)
        readback.add_argument("--document", required=True)
        readback.add_argument("--reviewer", required=True)
    baseline.add_parser("readback-status").add_argument("--id")
    discover = baseline.add_parser("discovery-record")
    discover.add_argument("--document", required=True)
    discover.add_argument("--reviewer", required=True)
    review = baseline.add_parser("review")
    review.add_argument("--document", required=True)
    review.add_argument("--files", nargs="+", required=True)
    review.add_argument("--reviewer", required=True)
    baseline.add_parser("validate")
    baseline.add_parser("status")
    baseline.add_parser("index-refresh")
    coverage = baseline.add_parser("coverage-record")
    coverage.add_argument("--document", required=True)
    coverage.add_argument("--reviewer", required=True)
    baseline.add_parser("coverage-status")
    behavior = baseline.add_parser("behavior-record")
    behavior.add_argument("--document", required=True)
    behavior.add_argument("--reviewer", required=True)
    compact = baseline.add_parser("behavior-compact")
    compact.add_argument("--document", required=True)
    compact.add_argument("--write", action="store_true")
    compile_parser = baseline.add_parser("behavior-compile")
    compile_parser.add_argument("--draft", required=True)
    compile_parser.add_argument("--output", help="Target behavior inventory path; defaults to mapped baseline/behavior-inventory.json")
    compile_parser.add_argument("--write", action="store_true")
    bind = baseline.add_parser("behavior-bind-readback")
    bind.add_argument("--document", required=True)
    bind.add_argument("--id", required=True)
    view = baseline.add_parser("behavior-view")
    view.add_argument("--document", required=True)
    view.add_argument("--output", required=True)
    view.add_argument("--kind", choices=["contract", "cases"], required=True)
    view.add_argument("--unit", action="append", default=[])
    view.add_argument("--write", action="store_true")
    pair = baseline.add_parser("behavior-refresh-views")
    for flag in ("document", "contract", "cases"):
        pair.add_argument("--" + flag, required=True)
    pair.add_argument("--unit", action="append", default=[])
    baseline.add_parser("behavior-status")
    candidate = baseline.add_parser("behavior-change-record")
    candidate.add_argument("--change", required=True)
    candidate.add_argument("--report", required=True)
    candidate.add_argument("--reviewer", required=True)
    spec_status = baseline.add_parser("spec-status")
    spec_status.add_argument("--scope", nargs="+", help="Limit contract source/document scope; omitted means all registered contracts")
    audit = baseline.add_parser("audit-record")
    audit.add_argument("--report", required=True)
    audit.add_argument("--files", nargs="+", required=True)
    audit.add_argument("--artifacts", nargs="+", required=True)
    audit.add_argument("--reviewer", required=True)
    audit_status = baseline.add_parser("audit-status")
    audit_status.add_argument("--report", help="Limit to one audit; otherwise inspect all recorded audit scopes")
    register = baseline.add_parser("register")
    register.add_argument("--kind", choices=["module", "contract", "cases"], required=True)
    register.add_argument("--document", required=True)
    register.add_argument("--files", nargs="+", required=True)
    register.add_argument("--reviewer", required=True)
    for operation in ("promote", "retire"):
        transition = baseline.add_parser(operation)
        transition.add_argument("--document", required=True)
        transition.add_argument("--decision", required=True)
        transition.add_argument("--reviewer", required=True)
        if operation == "promote": transition.add_argument("--requirements", nargs="+", required=True)
    decision = sub.add_parser("decision").add_subparsers(dest="operation", required=True)
    question = decision.add_parser("add")
    question.add_argument("--id", required=True)
    question.add_argument("--category", choices=["fact", "behavior-decision", "design-task", "validation-gate"], required=True)
    question.add_argument("--question", required=True)
    question.add_argument("--scope", nargs="+", required=True)
    question.add_argument("--options", nargs="+")
    question.add_argument("--recommendation")
    question.add_argument("--owner")
    resolution = decision.add_parser("resolve")
    resolution.add_argument("--id", required=True)
    resolution.add_argument("--outcome", required=True)
    resolution.add_argument("--reviewer", required=True)
    resolution.add_argument("--evidence", nargs="+", required=True)
    decision.add_parser("list")
    decision.add_parser("migrate", help="Inspect or explicitly authorize exact existing Kit v1 decision files").add_argument("--confirm")
    change = sub.add_parser("change").add_subparsers(dest="operation", required=True)
    new = change.add_parser("new")
    new.add_argument("id")
    new.add_argument("--kind", choices=["feature", "fix", "refactor", "maintenance", "docs"], required=True)
    new.add_argument("--scope", nargs="+", required=True)
    new.add_argument("--requirements", nargs="*", default=[])
    new.add_argument("--remove-requirements", nargs="*", default=[])
    inspect = change.add_parser("inspect")
    inspect.add_argument("--base")
    for name in ("activate", "status", "close", "record-sync"):
        item = change.add_parser(name)
        item.add_argument("id")
        if name == "activate":
            item.add_argument("--session", default="default")
        if name == "record-sync":
            item.add_argument("--artifact", required=True)
            item.add_argument("--reviewer", required=True)
            item.add_argument("--method", choices=["native", "reviewed"], default="reviewed")
    verify_parser = sub.add_parser("verify")
    verify_parser.add_argument("--phase", choices=VERIFICATION_PHASES, default="structure")
    verify_parser.add_argument("--change")
    verify_parser.add_argument("--base")
    verify_parser.add_argument("--check", action="append", dest="selected")
    spec = sub.add_parser("spec").add_subparsers(dest="operation", required=True)
    validate = spec.add_parser("validate")
    validate.add_argument("--change")
    replay = sub.add_parser("replay")
    replay.add_argument("--before", required=True)
    replay.add_argument("--after", required=True)
    replay.add_argument("--ignore-pointer", action="append", dest="ignored")
    replay.add_argument("--normalization-reason", dest="reason")
    ci = sub.add_parser("ci")
    ci.add_argument("--base", required=True)
    check = sub.add_parser("check", help="Run repository checks locally; no hosted service or CI is needed")
    check.add_argument("--base", help="Optional Git comparison base; defaults to the current worktree diff")
    note = sub.add_parser("note")
    note.add_argument("--scope", nargs="+", required=True)
    note.add_argument("--kind", choices=["docs", "mechanical", "test-only"], required=True)
    note.add_argument("--reason", required=True)
    note.add_argument("--reviewer", required=True)
    note.add_argument("--base")
    evidence = sub.add_parser("evidence")
    evidence.add_argument("--change", required=True)
    evidence.add_argument("--check", required=True)
    evidence.add_argument("--artifact", required=True)
    evidence.add_argument("--reviewer", required=True)
    evidence.add_argument("--status", choices=["PASS", "FAIL"], required=True)
    evidence.add_argument("--summary", required=True)
    cp = sub.add_parser("checkpoint")
    cp.add_argument("--change", required=True)
    cp.add_argument("--summary", required=True)
    cp.add_argument("--next", dest="next_step", required=True)
    pause = cp.add_mutually_exclusive_group()
    pause.add_argument("--blocked", action="store_true")
    pause.add_argument("--paused", action="store_true")
    hk = sub.add_parser("hook")
    hk.add_argument("action", choices=["session", "stop"])
    hk.add_argument("--agent", choices=["codex", "claude"], required=True)
    sub.add_parser("engineering-status")
    return ap


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = parser().parse_args(argv)
    payload = {}
    try:
        if args.command == "hook":
            raw = sys.stdin.read(1024 * 1024)
            payload = json.loads(raw) if raw.strip() else {}
            if not isinstance(payload, dict):
                raise KitError("Hook input must be a JSON object")
        if args.command == "init":
            root = Path(args.repo or args.path).expanduser().resolve()
            result = init_repo(root, args.mode, args.agents.split(",") if args.agents else None, args.hooks, bool(args.ci), args.upgrade, path_overrides=parse_paths(args.mappings))
        else:
            root = root_at(args.repo or payload.get("cwd") or Path.cwd())
            p = policy_at(root)
            if args.command == "hook":
                result = hook(root, p, args.action, args.agent, payload)
            elif args.command == "doctor":
                result = doctor(root, p)
            elif args.command == "engineering-status":
                result = engineering_status(root, p)
            elif args.command == "entry":
                with lock(root):
                    result = entry_refresh(root, p) if args.operation == "refresh" else entry_status(root, p)
            elif args.command == "onboarding-status":
                with lock(root):
                    result = onboarding_status(root, p, args.record)
            elif args.command == "openspec":
                with lock(root):
                    if args.operation == "refresh": result = openspec_refresh(root, p)
                    elif args.operation == "record": result = openspec_record(root, p, args.reviewer)
                    else:
                        findings = openspec_config_findings(root, p)
                        result = {"status": overall(findings, []), "applicable": openspec_applicable(root, p), "findings": findings, "native_validation": "NOT_ASSESSED", "meaning": "Bounded content guards and declared source-backed configuration currency; not a YAML parser or proof native CLI read/validation ran."}
            elif args.command == "context":
                result = context(root, p, args.session)
            elif args.command == "impact":
                result = impact(root, p, args.base)
            elif args.command == "explain":
                result = explain(root, p, args.identity)
            elif args.command == "rules":
                with lock(root):
                    result = rule_record(root, p, args.reviewer) if args.operation == "record" else rule_status(root, p)
            elif args.command == "external":
                with lock(root):
                    result = external_record(root, p, args.document, args.reviewer) if args.operation == "record" else external_status(root, p)
            elif args.command == "install-git-hook":
                result = install_git_hook(root, p)
            elif args.command == "verify":
                with lock(root, "verification"):
                    result = verify(root, p, args.phase, args.change, args.base, args.selected)
            elif args.command == "replay":
                result = replay_compare(root, args.before, args.after, args.ignored, args.reason)
            elif args.command == "spec":
                findings = structure_findings(root, p)
                if args.change:
                    findings += change_findings(root, p, args.change, "specification")
                result = {"status": overall(findings, []), "stage": "specification-structure", "findings": findings, "business_checks_executed": False}
            elif args.command in {"ci", "check"}:
                with lock(root, "verification"):
                    result = local_check(root, p, args.base, local=args.command == "check")
            elif args.command == "note":
                with lock(root):
                    result = note_change(root, p, args.scope, args.kind, args.reason, args.reviewer, args.base)
            elif args.command == "baseline" and args.operation == "capability-index":
                result = capability_index(root, p, args.write, args.base)
            elif args.command == "baseline" and args.operation == "verify":
                result = baseline_verify(root, p, args.selected, args.counterexamples)
            elif args.command == "baseline" and args.operation == "counterexamples":
                result = counterexample_results(counterexample_plan(root, p))
            elif args.command == "baseline" and args.operation == "behavior-tasks":
                with generation_lock(root):
                    result = generation_tasks(root, p, args.task_action, getattr(args, "capability", None),
                                              getattr(args, "stage", None), getattr(args, "attempt", None))
            elif args.command == "baseline":
                with lock(root):
                    if args.operation == "inventory":
                        result = baseline_inventory(root, p)
                    elif args.operation == "discover":
                        result = discovery_page(root, p, args.source, args.offset, args.limit, args.expected_index_sha256) if args.source else discovery_scan(root, p)
                    elif args.operation == "source-slice":
                        result = baseline_source_slice(root, p, args.source, args.start, args.lines, args.expected_sha256)
                    elif args.operation == "case-drafts":
                        result = baseline_case_drafts(root, p, args.capability, args.offset, args.limit, args.expected_index_sha256)
                    elif args.operation == "next":
                        result = baseline_next(root, p, args.record, args.compact)
                    elif args.operation == "work-packet":
                        result = baseline_work_packet(root, p, args.capability, args.max_source_bytes, args.max_excerpts, args.record)
                    elif args.operation == "challenge-packet":
                        result = baseline_challenge_packet(root, p, args.capability, args.max_source_bytes, args.max_excerpts, args.output)
                    elif args.operation == "readback-questions":
                        result = readback_questions(root, p, args.document)
                    elif args.operation == "readback-open":
                        result = readback_open(root, p, args.id, args.document, args.reviewer, args.mode, args.allow_partial)
                    elif args.operation in {"readback-predict", "readback-judge"}:
                        result = readback_record(root, p, args.id, args.document, args.reviewer, args.operation == "readback-judge")
                    elif args.operation == "readback-status":
                        result = readback_status(root, p, args.id)
                    elif args.operation == "discovery-status":
                        result = discovery_status(root, p)
                    elif args.operation == "discovery-record":
                        result = discovery_record(root, p, args.document, args.reviewer)
                    elif args.operation == "review":
                        result = baseline_review(root, p, args.document, args.files, args.reviewer)
                    elif args.operation == "register":
                        result = baseline_review(root, p, args.document, args.files, args.reviewer) if args.kind == "module" else knowledge_record(root, p, args.kind, args.document, args.files, args.reviewer)
                    elif args.operation == "status":
                        result = knowledge_status(root, p)
                        result["orphan_findings"] = baseline_orphan_findings(root, p)
                        result["status"] = overall(result["orphan_findings"] + [{"status": result["status"]}], [])
                    elif args.operation == "index-refresh":
                        result = baseline_index_refresh(root, p)
                    elif args.operation == "coverage-record":
                        result = coverage_record(root, p, args.document, args.reviewer)
                    elif args.operation == "coverage-status":
                        result = coverage_status(root, p)
                    elif args.operation == "behavior-record":
                        result = behavior_record(root, p, args.document, args.reviewer)
                    elif args.operation == "behavior-compact":
                        result = behavior_compact(root, p, args.document, args.write)
                    elif args.operation == "behavior-compile":
                        result = baseline_behavior_compile(root, p, args.draft, args.output, args.write)
                    elif args.operation == "behavior-bind-readback":
                        result = behavior_bind_readback(root, p, args.document, args.id)
                    elif args.operation == "behavior-view":
                        result = behavior_view(root, p, args.document, args.output, args.kind, args.unit, args.write)
                    elif args.operation == "behavior-refresh-views":
                        result = refresh_behavior_views(root, p, args.document, args.contract, args.cases, args.unit)
                    elif args.operation == "behavior-status":
                        result = behavior_status(root, p)
                    elif args.operation == "behavior-change-record":
                        result = behavior_candidate_record(root, p, args.change, args.report, args.reviewer)
                    elif args.operation == "spec-status":
                        result = baseline_spec_status(root, p, args.scope)
                    elif args.operation == "audit-record":
                        result = baseline_audit_record(root, p, args.report, args.files, args.artifacts, args.reviewer)
                    elif args.operation == "audit-status":
                        result = baseline_audit_status(root, p, args.report)
                    elif args.operation in {"promote", "retire"}:
                        result = knowledge_transition(root, p, args.document, args.reviewer, args.decision, getattr(args, "requirements", None), obsolete=args.operation == "retire")
                    else:
                        findings = baseline_findings(root, p) + baseline_orphan_findings(root, p) + baseline_index_findings(root, p)
                        findings += [{"status": "PENDING", "code": "knowledge-stale", "message": f"Refresh affected knowledge: {item['document']} ({item['changed']})"} for item in knowledge_status(root, p)["documents"] if item["freshness"] == "stale"]
                        result = {"status": overall(findings, []), "findings": findings, "meaning": "Static evidence freshness only; not proof of complete behavioral understanding."}
            elif args.command == "decision":
                if args.operation == "list":
                    result = decision_listing(root, p)
                elif args.operation == "migrate":
                    result = decision_migrate(root, p, args.confirm)
                elif args.operation == "add":
                    result = decision_record(root, p, args.id, args.category, args.question, args.scope, options=args.options, recommendation=args.recommendation, owner=args.owner)
                else:
                    result = decision_record(root, p, args.id, outcome=args.outcome, reviewer=args.reviewer, evidence=args.evidence)
            elif args.command == "change":
                with lock(root):
                    if args.operation == "new":
                        result = new_change(root, p, args.id, args.kind, args.scope, args.requirements, args.remove_requirements)
                    elif args.operation == "inspect":
                        changed = changed_files(root, args.base)
                        result = {"files": changed, "behavior_candidates": [x for x in changed if is_behavior(x, p) and not excluded(x, p)], "meaning": "Candidates require semantic impact review; line count does not determine risk."}
                    elif args.operation == "activate":
                        change_at(root, p, args.id)
                        result = {"status": "PASS", "pointer": activate(root, args.id, args.session)}
                    elif args.operation == "status":
                        result = change_at(root, p, args.id)[1]
                    elif args.operation == "record-sync":
                        result = record_sync(root, p, args.id, args.artifact, args.reviewer, args.method)
                    else:
                        result = close_change(root, p, args.id)
            elif args.command == "evidence":
                with lock(root):
                    result = record_evidence(root, p, args.change, args.check, args.artifact, args.reviewer, args.status, args.summary)
            elif args.command == "checkpoint":
                with lock(root):
                    result = checkpoint(root, p, args.change, args.summary, args.next_step, args.blocked, args.paused)
            else:
                raise KitError("Unsupported operation")
        print(dump(result), end="")
        if args.command == "change" and args.operation == "close":
            return {"FAIL": 1, "PENDING": 2}.get(result.get("status"), 0)
        if args.command in {"init", "change", "checkpoint", "evidence", "hook"}:
            return 0
        return {"FAIL": 1, "PENDING": 2}.get(result.get("status"), 0)
    except (KitError, OSError, UnicodeError, ValueError, TypeError, KeyError) as exc:
        if args.command == "hook":
            print(dump({"systemMessage": f"Agent Repo Kit hook unavailable: {exc}. Run ark doctor; local checks remain available and CI is optional."}), end="")
            return 0
        print(dump({"status": "FAIL", "error": str(exc)}), end="")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
