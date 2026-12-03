"""Baseline verification and its optional diagnostic observations."""


def baseline_attribution_registration(root, policy, selected):
    """Read observed activation and plan bytes without claiming discovery completeness."""
    changes = []
    if not isinstance(policy.get("behavior_plans", {}), dict):
        return {"status": "UNKNOWN", "changes": changes}
    try:
        directories = change_directories(root, policy)
    except (KitError, OSError):
        return {"status": "UNKNOWN", "changes": changes}
    for directory in directories:
        change = directory.name
        entry = {"change": change, "activation": [], "plan": None, "status": "UNKNOWN", "cases": []}
        changes.append(entry)
        try:
            for name in ("ark.json", "proposal.md"):
                relative = (directory / name).relative_to(root).as_posix()
                path = safe(root, relative)
                if path.is_file():
                    entry["activation"].append({"path": relative, "sha256": digest(path.read_bytes())})
            path = behavior_plan_file(root, policy, change, directory)
            if not entry["activation"] or not path.is_file():
                continue
            raw = path.read_bytes()
            entry["plan"] = {"path": path.relative_to(root).as_posix(), "sha256": digest(raw)}
            plan = validate_behavior_plan(root, policy, json.loads(raw.decode("utf-8")))
            registered = []
            for consumer, cases in sorted(consumer_cases(plan).items()):
                for case in cases.values():
                    if case is None:
                        raise KitError("Unknown registered behavior case")
                    if case["effect"] != "preserve":
                        continue
                    inputs = sorted({safe(root, name).relative_to(root).as_posix() for name in consumer_declared_inputs(case)})
                    for check, ids in sorted(case.get("observations", {}).items()):
                        if check in selected and check in case["checks"]:
                            registered.append({"consumer": consumer, "id": case["id"], "source": case["source"],
                                               "check": check, "case_ids": sorted(set(ids)), "declared_inputs": inputs})
            entry.update(status="OBSERVED", cases=registered)
        except (KitError, OSError, ValueError, TypeError, KeyError):
            continue  # An optional diagnostic must not change verification results.
    return {"status": "OBSERVED", "changes": changes}


def baseline_attribution_log(root, run_dir, check):
    path = (run_dir / (check["name"] + ".log")).relative_to(root).as_posix()
    expected = check.get("log_sha256")
    if not expected or check.get("log") != path:
        return None
    try:
        file = safe(root, path)
        if not file.is_file():
            return None
        with file.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() == expected:
                return {"path": path, "sha256": expected}
    except (KitError, OSError):
        pass
    return None


def baseline_attribution_cases(root, report, check, invocation):
    execution = check.get("case_execution", {})
    path = invocation["report_path"].relative_to(root).as_posix()
    kind, sha = invocation["reporter"]["format"], execution.get("sha256")
    if (not sha or execution.get("report") != path or execution.get("format") != kind
            or execution.get("run_id") != report["run_id"]):
        return None
    try:
        cases = execution_cases(safe(root, path), kind, report["run_id"], bound=True, expected_sha=sha)
        if cases == execution["cases"]:
            return {"path": path, "sha256": sha, "cases": cases}
    except (KitError, OSError, ValueError, TypeError, KeyError, ET.ParseError):
        pass
    return None


def publish_baseline_attribution(root, run_dir, policy, before, report, planned, registration):
    """Publish diagnostics before the result that names the sidecar."""
    path = (run_dir / "attribution.json").relative_to(root).as_posix()
    binding = report["inputs"]
    try:
        if digest(safe(root, binding["path"]).read_bytes()) != binding["sha256"]:
            return None
        dispatch = []
        for check in report["checks"]:
            if "executed_argv" not in check:
                continue
            observations, invocation = planned[check["name"]]
            dispatch.append({"check": check["name"], "argv": invocation["executed_argv"], "cwd": check["cwd"],
                             "reporter": invocation["reporter"], "requested_cases": (observations or {}).get("cases", []),
                             "command_status": check["command_status"], "exit_code": check["exit_code"],
                             "log": baseline_attribution_log(root, run_dir, check),
                             "case_report": baseline_attribution_cases(root, report, check, invocation)})
        selected = report["selected_checks"]
        current = baseline_attribution_registration(root, policy, selected)
        data = {
            "schema_version": 1, "run_id": report["run_id"], "inputs_sha256": binding["sha256"],
            "source_ref": report["source_ref"], "selected_checks": selected, "input_binding": binding["binding"],
            "policy": {"path": POLICY, "sha256": before["files"][POLICY]},
            "counterexamples": "counterexamples" in before,
            "registration": {**registration, "publication": "MATCHED_SNAPSHOTS" if current == registration else "DIFFERS"},
            "dispatch": dispatch, "filesystem_reads": "UNKNOWN",
            "meaning": "Diagnostic snapshots and same-run observations only. Null evidence is unverified. "
                       "Registrations and argv do not enumerate filesystem reads or establish independence.",
        }
        raw = dump(data).encode()
        atomic(safe(root, path), raw, no_clobber=True)
        return {"schema_version": 1, "path": path, "sha256": digest(raw)}
    except (KitError, OSError, UnicodeEncodeError):
        return None


def baseline_verification_inputs(root, p, counterexamples=False, *, bind_revision=False):
    """Freeze the existing ignore-aware source/test/build inventory and actual policy bytes."""
    files = {name: item["sha256"] for name, item in inventory_files(root, p).items()
             if not under(name, ".ai/runtime")}
    command_inputs = set().union(*capability_index_check_inputs(root, p).values())
    for name in sorted(command_inputs - files.keys()):
        if not under(name, ".ai/runtime"):
            files[name] = file_identity(root, name)
    observed_policy = None
    for name in (POLICY, MANIFEST):
        path = safe(root, name)
        content = path.read_bytes() if path.is_file() else None
        files[name] = digest(content) if content is not None else None
        if name == POLICY and content is not None:
            try: observed_policy = json.loads(content)
            except (ValueError, UnicodeError): pass
    extra = {}
    if bind_revision:
        extra["source_ref"] = native_scope_revision(root)
        host = capability_index_host(p)
        extra["capability_index_host"] = (None if host in command_inputs or is_behavior(host, p)
                                          else capability_index_host_input(root, p))
    if counterexamples:
        plan = counterexample_plan(root, p)
        extra["counterexamples"] = plan
        paths = {".ai/behavior-review.json", plan["document"]}
        paths.update(row["test"] for row in plan["rows"] if row["test_file_exists"])
        for name in paths:
            path = safe(root, name)
            files[name] = digest(path.read_bytes()) if path.is_file() else None
    return {"schema_version": 1, **extra, "files": dict(sorted(files.items())), "policy": observed_policy,
            "scope": "Repository inventory under existing ignore/exclude policy, plus literal repository check inputs, policy and installation manifest. External dependencies and other ignored inputs are not asserted captured."}


def baseline_verify(root, p, selected=None, counterexamples=False):
    """Run configured checks without inventing a Change or advancing any semantic gate."""
    declared = policy_at(root)
    if declared != p: raise KitError("Policy changed before verification; reload the configured checks")
    if os.environ.get("ARK_VERIFY_ACTIVE"):
        raise KitError("Recursive verification detected; a check cannot run its own baseline verifier")
    names = {check["name"] for check in p["checks"]}
    if selected is not None and (not isinstance(selected, list) or not selected
            or any(not isinstance(name, str) for name in selected) or len(set(selected)) != len(selected)
            or set(selected) - names):
        raise KitError("Select distinct configured --check names; command candidates and unknown checks cannot execute")
    # Validate selection before mutation, then bind it to the policy observed under the lock.
    selection = None if selected is None else tuple(selected)
    with lock(root, "verification"):
        if policy_at(root) != p: raise KitError("Policy changed before verification; reload the configured checks")
        run_started = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        before = baseline_verification_inputs(root, p, counterexamples, bind_revision=True)
        source_ref = before["source_ref"]
        if before["policy"] != p: raise KitError("Policy changed while freezing verification inputs; reload the configured checks")
        frozen_policy = before["policy"]
        names = {check["name"] for check in frozen_policy["checks"]}
        selected_names = frozenset(names if selection is None else selection)
        frozen_inputs = dump(before).encode()
        signature = digest(frozen_inputs)
        registration = baseline_attribution_registration(root, frozen_policy, selected_names)
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8]
        run_dir = safe(root, ".ai/runtime/runs/" + run_id)
        run_dir.mkdir(parents=True)
        planned = {}
        for check in frozen_policy["checks"]:
            name = check["name"]
            if name not in selected_names or check.get("type", "command") != "command" or performance_collector(check):
                continue
            obligations = [row["case"] for row in before.get("counterexamples", {}).get("rows", [])
                           if row["mapped"] and row["check"] == name]
            observations = {"cases": obligations} if obligations else None
            planned[name] = (observations, check_invocation(root, check, run_dir, observations, frozen_policy["test_paths"]))
        atomic(run_dir / "inputs.json", frozen_inputs)
        checks, findings, changed, after_signature = [], [], [], signature
        for check in frozen_policy["checks"]:
            if performance_collector(check):
                continue
            stub = {"name": check["name"], "type": check.get("type", "command"), "required": check.get("required", True)}
            reason = ("Not selected; this run leaves the configured check unexecuted." if check["name"] not in selected_names else
                      "Inputs changed during execution; rerun against stable source and policy." if changed else
                      "Manual/external check requires actual outside evidence; this command does not supply it." if stub["type"] != "command" else None)
            if reason:
                checks.append({**stub, "status": "NOT_RUN", "command_status": "NOT_RUN", "reason": reason})
                continue
            observations, invocation = planned[check["name"]]
            result = run_check(root, check, run_dir, observations, frozen_policy["test_paths"], invocation=invocation)
            result.setdefault("exit_code", None)
            result.setdefault("case_execution", {"status": "PENDING", "executed": None, "empty_selection_observed": True,
                               "meaning": "Native output contains an explicit zero-test selection. A command may contain other suites; aggregate execution count and case IDs remain unknown without a native case report."} if result.get("empty_test_selection") else
                              {"status": "NOT_ASSESSED", "executed": None,
                               "meaning": "No configured native case_report; command exit is not known test-case execution."})
            try:
                after = baseline_verification_inputs(root, p, counterexamples, bind_revision=True)
                after_signature = digest(dump(after).encode())
                changed = sorted(name for name in set(before["files"]) | set(after["files"])
                                 if before["files"].get(name) != after["files"].get(name))
                if after["source_ref"] != source_ref:
                    changed.append("@git-head")
                if counterexamples and after["counterexamples"] != before["counterexamples"] and not changed:
                    changed = [before["counterexamples"]["document"]]
            except (KitError, OSError, ValueError, TypeError, KeyError, IndexError) as exc:
                changed, after_signature = ["@input-inventory-unavailable"], None
                findings.append({"status": "FAIL", "code": "baseline-verification-inputs-unreadable", "message": str(exc)})
            result["input_binding"] = "INVALIDATED" if changed else "UNCHANGED_DURING_CHECK"
            checks.append(result)
        if not p["checks"]:
            findings.append({"status": "PENDING", "code": "baseline-verification-unconfigured",
                             "message": "No confirmed policy.checks; command candidates were not executed."})
        if changed:
            findings.append({"status": "FAIL", "code": "baseline-verification-inputs-changed", "paths": changed,
                             "message": "Source/test/build/config/policy inputs changed while checks ran; preserve these observations and rerun. They cannot establish current execution evidence."})
        if native_scope_revision(root) != source_ref:
            findings.append({"status": "FAIL", "code": "baseline-verification-revision-changed",
                             "message": "Git HEAD changed during baseline execution; rerun against a fixed candidate revision."})
            changed = sorted(set(changed) | {"@git-head"})
        report = {"schema_version": 1, "report_kind": "baseline-check-execution", "phase": "baseline", "change": None,
                  "run_id": run_id, "created_at": now(), "kit_version": VERSION,
                  "source_ref": source_ref, "run_started": run_started,
                  "run_finished": datetime.now(timezone.utc).isoformat(timespec="microseconds"),
                  "selected_checks": sorted(selected_names), "configured_checks": sorted(names), "checks": checks, "findings": findings,
                  "status": overall(findings + [{"status": item["status"]} for item in checks], []),
                  "inputs": {"path": (run_dir / "inputs.json").relative_to(root).as_posix(), "sha256": signature,
                             "after_sha256": after_signature, "changed_paths": changed,
                             "binding": "INVALIDATED" if changed else "UNCHANGED_DURING_RUN"},
                  "result": (run_dir / "result.json").relative_to(root).as_posix(),
                  "onboarding_complete": False, "coverage_updated": False, "semantic_correctness": "NOT_ASSESSED",
                  "meaning": "Configured command execution only. NOT_RUN and failures remain visible, including partial selections. Native case reports establish only their observed cases; command PASS, runtime metadata and input hashes do not certify semantic correctness, coverage or acceptance. Later reuse requires checking the frozen inputs again."}
        if counterexamples:
            evidence = counterexample_results(before["counterexamples"], checks, bool(changed))
            report["counterexamples"] = evidence
            report["status"] = overall([report, evidence], [])
        attribution = publish_baseline_attribution(root, run_dir, frozen_policy, before, report, planned, registration)
        if attribution is not None:
            report["attribution"] = attribution
        atomic(run_dir / "result.json", dump(report))
        return report
