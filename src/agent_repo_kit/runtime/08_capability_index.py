CAPABILITY_INDEX_START = b"<!-- ark:capability-index:start"
CAPABILITY_INDEX_END = b"<!-- ark:capability-index:end -->"
RUN_ID = re.compile(r"[0-9]{8}T[0-9]{6}-[a-f0-9]{8}")
CHECK_DIGEST = re.compile(r"[0-9a-f]{64}")


def capability_index_host(p):
    return p["paths"].get("capability_index", p["paths"].get("context", "docs/project-context.md"))


def capability_index_block(raw):
    """Return the owned byte range, including the separator added on adoption."""
    if CAPABILITY_INDEX_START not in raw and CAPABILITY_INDEX_END not in raw:
        return None
    if raw.count(CAPABILITY_INDEX_START) != 1 or raw.count(CAPABILITY_INDEX_END) != 1:
        raise KitError("Malformed or duplicate capability-index markers")
    start, stop = raw.index(CAPABILITY_INDEX_START), raw.index(CAPABILITY_INDEX_END)
    header = re.match(rb"<!-- ark:capability-index:start sha256=([0-9a-f]{64}) gap=([012]) -->(\r?\n)", raw[start:])
    if not header or stop < start + header.end() or raw[stop - 1:stop] != b"\n":
        raise KitError("Malformed capability-index markers")
    checksum, gap, newline = header.groups()
    if digest(raw[start + header.end():stop].replace(b"\r\n", b"\n")).encode() != checksum:
        raise KitError("The capability-index block was edited; restore the generated block before refreshing")
    removed_prefix = newline * int(gap)
    end = stop + len(CAPABILITY_INDEX_END)
    if (start < len(removed_prefix) or raw[start - len(removed_prefix):start] != removed_prefix
            or raw[end:end + len(newline)] != newline):
        raise KitError("Malformed capability-index block boundary")
    return start - len(removed_prefix), end + len(newline), int(gap), newline


def capability_index_check_inputs(root, p):
    """Resolve the repository files selected by native command arguments and entry points."""
    return {check["name"]: consumer_command_inputs(root, check, resolve_aliases=True)[0]
            for check in p["checks"] if check.get("type", "command") == "command"}


def capability_index_host_input(root, p):
    """Capture the host's human bytes separately from the existing full fingerprint."""
    name = capability_index_host(p)
    try:
        path = safe(root, name)
        if not path.is_file():
            return None
        raw = path.read_bytes()
        block = capability_index_block(raw)
        human = raw[:block[0]] + raw[block[1]:] if block else raw
        return {"path": name, "sha256": digest(human)}
    except (KitError, OSError):
        return None


def capability_index_reviewed_map(root, p, record):
    if not record:
        return {}
    name = record["document"]
    path = safe(root, name)
    raw = path.read_bytes() if path.is_file() else None
    try:
        if raw is not None and digest(raw) == record["sha256"]:
            data = json.loads(raw)
            if isinstance(data, dict) and isinstance(data.get("capabilities"), list):
                return data
        snapshot = evidence_root(p) + "/capabilities/" + digest(dump(record).encode())
        saved = safe(root, snapshot + "/map.json")
        if saved.is_file() and digest(saved.read_bytes()) == record.get("map_sha256"):
            return read_json(saved)
    except (ValueError, UnicodeError):
        pass
    return {}


def capability_index_requirements(root, p):
    specs = {}
    for spec in current_spec_records(root, p):
        ref = {field: spec[field] for field in ("id", "label", "path", "line")}
        for key in {spec["id"], spec["label"]}:
            specs.setdefault(key, []).append(ref)
    return specs


def capability_index_units(record, inventory, capabilities, specs):
    """Associate declared capability or requirement IDs and follow explicit dependencies."""
    units = {unit["id"]: unit for unit in inventory.get("units", [])
             if record.get("unit_sha256", {}).get(unit["id"]) == digest(dump(unit).encode())}
    linked = {}
    for cap in capabilities:
        identities = set(cap.get("requirements", []))
        identities.update(specs[key][0]["id"] for key in list(identities) if len(specs.get(key, [])) == 1)
        direct = {name for name, unit in units.items()
                  if unit.get("capability") == cap["id"] or unit.get("requirement") in identities}
        dependencies = set(direct)
        pending = list(direct)
        while pending:
            for name in units[pending.pop()].get("depends_on", []):
                if name in units and name not in dependencies:
                    dependencies.add(name)
                    pending.append(name)
        linked[cap["id"]] = (direct, dependencies)
    return units, linked


def capability_index_obligations(p, capabilities, specs, units, linked, probes):
    identities = {key: refs[0]["id"] for key, refs in specs.items() if len(refs) == 1}
    check_users, declared = {}, {}
    for identity, mapping in p.get("requirements", {}).items():
        canonical = identities.get(identity, identity)
        for check in mapping.get("checks", []):
            check_users.setdefault(check, set()).add(canonical)
        declared.setdefault(canonical, set()).update(mapping.get("checks", []))
    mapped = [row for row in probes if row["mapped"]]
    for row in mapped:
        if requirement := identities.get(row["requirement"]):
            check_users.setdefault(row["check"], set()).add(requirement)

    output = {}
    for cap in capabilities:
        names = {identities[key] for key in cap.get("requirements", []) if key in identities}
        direct, _ = linked[cap["id"]]
        rows = [row for row in mapped if row["unit"] in direct]
        exact = {(row["check"], row["case"]) for row in rows}
        mapped_requirements = {identities.get(row["requirement"]) for row in rows}
        for check in p["checks"]:
            name = check["name"]
            users = check_users.get(name, set())
            cases = check.get("case_report", {}).get("required_cases", [])
            # The configured case list can be attributed to a single requirement.
            # A shared check needs explicit case-to-requirement mappings.
            if cases and len(users) == 1 and users <= names:
                exact.update((name, case) for case in cases)
                mapped_requirements.update(users)
        checks = set().union(*(declared.get(name, set()) for name in names))
        for name in direct:
            checks.update(check for test in units[name].get("tests", []) for check in test.get("checks", []))
        output[cap["id"]] = {"cases": exact, "checks_without_cases": checks - {check for check, _ in exact},
                             "requirements": names, "missing_requirements": names - mapped_requirements}
    return output


def capability_index_archives(root, p, obligations):
    """Replay accepted assertions and their original execution receipts."""
    histories = {name: [] for name in obligations}
    consumers = {name: [] for name in obligations}
    findings = []
    try:
        accepted = stored_consumer_acceptances(root)
    except KitError as exc:
        return consumers, histories, [{"code": "consumer-history", "message": str(exc)}], {}
    verified, paths = set(), {}
    for name, (record, revision, intact) in accepted.items():
        try:
            plan, finding = consumer_archive_findings(root, p, record, intact)
        except (KitError, ValueError, TypeError, KeyError, OSError) as exc:
            finding = {"code": "consumer-history", "message": str(exc)}
        if finding:
            findings.append({"code": finding["code"], "message": finding["message"]})
        elif revision:
            paths[name] = plan
            verified.add(name)
    records = {name: accepted[name] for name in accepted if name in verified}
    catalog = accepted_consumer_catalog(records, verified)
    for change, (record, revision, _) in records.items():
        archive = PurePosixPath(paths[change]).parent.as_posix()
        try:
            proposal = safe(root, f"{archive}/proposal.md").read_text(encoding="utf-8")
            adr = proposal_field(proposal, "ADR").strip("`")
            if adr and not accepted_adr_body(root, revision, adr):
                adr = ""
            delivery = record["delivery"]
            native = git_file(root, revision, f"{archive}/{NATIVE_DELIVERY}")
            artifact = json.loads(native) if native else native_verification_report(root, root / archive, revision)
            if (any(artifact.get(key) != delivery[key] for key in ("run_id", "fingerprint"))
                    or not valid_capability_revision(artifact.get("source_ref"))):
                raise KitError("Restore the accepted delivery binding.")
            proofs = {(proof["check"], case): proof for proof in delivery["observations"] for case in proof["cases"]
                      if CHECK_DIGEST.fullmatch(proof["sha256"]) and proof["format"] in {"ark-json", "junit"}}
        except (KitError, OSError, ValueError, TypeError, KeyError) as exc:
            findings.append({"code": "consumer-report", "message": f"Restore attributable execution for {change}. {exc}"})
            continue
        per_capability = {}
        cases = {case["id"]: case for case in record["plan"]["cases"]}
        for assertion in record["assertions"]:
            key = consumer_row_key(assertion)
            observed = {(check, case) for check, cases in assertion["assertion"]["observations"].items() for case in cases}
            source = cases.get(assertion["id"], {}).get("source")
            for capability, obligation in obligations.items():
                if source not in obligation["requirements"] and not observed.intersection(obligation["cases"]):
                    continue
                related = sorted(observed)
                if key in catalog:
                    active = next((item for item in consumers[capability]
                                   if (item["id"], item["case"], item["identity"]) == key), None)
                    if active is None:
                        active = {"id": assertion["consumer"], "case": assertion["id"], "identity": assertion["identity"],
                                  "checks": related, "inputs": assertion["assertion"]["files"], "archives": [], "decisions": []}
                        consumers[capability].append(active)
                    active["archives"].append(paths[change])
                    if adr and adr not in active["decisions"]:
                        active["decisions"].append(adr)
                per_capability.setdefault(capability, set()).update(pair for pair in related if pair in proofs)
        for capability, pairs in per_capability.items():
            if pairs:
                histories[capability].append({"status": "PASS", "run_id": delivery["run_id"],
                                              "source_ref": artifact["source_ref"], "fingerprint": delivery["fingerprint"],
                                              "report": f"{CONSUMER_RECEIPTS}/{change}.json", "archive": archive,
                                              "cases": sorted(pairs), "sequence": record.get("sequence", 0),
                                              "archive_revision": revision})
    return consumers, histories, findings, accepted


def valid_capability_revision(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", value)


def capability_index_run_json(root, path):
    try:
        data = read_json(safe(root, path), {})
        return data if isinstance(data, dict) else {}
    except (KitError, OSError, ValueError):
        return {}


def capability_index_run_interval(run, report):
    """Fall back to the run identity's second when exact execution timing is unavailable."""
    try:
        second = datetime.strptime(run.split("-", 1)[0], "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None
    try:
        started = datetime.fromisoformat(report["run_started"])
        finished = datetime.fromisoformat(report["run_finished"])
        if started.tzinfo is not None and finished.tzinfo is not None:
            first, last = started.timestamp(), finished.timestamp()
            if first <= last and first < second + 1 and last >= second:
                return first, last
    except (ValueError, TypeError, KeyError, OSError, OverflowError):
        pass
    return second, second + 1


def capability_index_baseline_scope(report, run, result, artifacts):
    """Use a consistent selection record, corroborated by any surviving check artifacts."""
    if (report.get("schema_version") != 1 or report.get("report_kind") != "baseline-check-execution"
            or report.get("phase") != "baseline" or report.get("run_id") != run or report.get("result") != result):
        return None
    selected, configured, checks = (report.get(key) for key in ("selected_checks", "configured_checks", "checks"))
    if (not isinstance(selected, list) or not isinstance(configured, list) or not isinstance(checks, list)
            or any(not isinstance(name, str) or not ID.fullmatch(name) for name in selected + configured)
            or any(not isinstance(check, dict) or check.get("name") not in configured for check in checks)):
        return None
    selected_names = set(selected)
    if len(selected_names) != len(selected) or not selected_names <= set(configured) or not artifacts <= selected_names:
        return None
    if any(check["name"] not in selected_names and check.get("command_status") != "NOT_RUN" for check in checks):
        return None
    return selected_names


def capability_index_baseline_bound(report, inputs, path):
    binding = report.get("inputs")
    revision = report.get("source_ref")
    if (not isinstance(binding, dict) or inputs.get("schema_version") != 1
            or not isinstance(inputs.get("files"), dict) or not isinstance(inputs.get("policy"), dict)
            or (revision is not None and not valid_capability_revision(revision))
            or ("source_ref" in inputs and inputs["source_ref"] != revision)
            or report.get("business_checks_executed") is False
            or binding.get("path") != path or binding.get("binding") != "UNCHANGED_DURING_RUN"):
        return False
    signature = digest(dump(inputs).encode())
    return binding.get("sha256") == signature == binding.get("after_sha256")


def capability_index_local_runs(root, p, host_input):
    """Retain attempted runs even when the artifacts needed to verify them have gone missing."""
    directory = safe(root, ".ai/runtime/runs")
    runs, bound = [], []
    for folder in sorted(directory.iterdir()) if directory.is_dir() else []:
        run = folder.name
        if not RUN_ID.fullmatch(run) or folder.is_symlink() or not folder.is_dir():
            continue
        names = {path.name for path in folder.iterdir()}
        artifacts = {check for name in names for check, _, suffix in [name.partition(".")]
                     if suffix in {"log", "cases.json", "cases.xml"} and ID.fullmatch(check)}
        if not artifacts and not names.intersection({"inputs.json", "result.json"}):
            continue
        prefix = folder.relative_to(root).as_posix()
        result, input_path = prefix + "/result.json", prefix + "/inputs.json"
        report = capability_index_run_json(root, result)
        phase = report.get("phase")
        if ("inputs.json" not in names and report.get("schema_version") == 1 and report.get("run_id") == run
                and (phase in {"ready", "delivery"} or phase in {"structure", "specification"} and not artifacts)):
            continue
        selected = capability_index_baseline_scope(report, run, result, artifacts)
        interval = capability_index_run_interval(run, report if selected is not None else {})
        if interval is None:
            continue
        if selected is None or not capability_index_baseline_bound(
                report, inputs := capability_index_run_json(root, input_path), input_path):
            runs.append({"run_id": run, "result": result, "phase": "baseline" if selected is not None else None,
                         "selected_checks": selected, "interval": interval, "bound": False})
            continue
        report.update(selected_checks=selected, interval=interval, bound=True, fingerprint=report["inputs"]["sha256"])
        bound.append((report, inputs))
        runs.append(report)

    live = {enabled: baseline_verification_inputs(root, p, enabled)
            for enabled in {"counterexamples" in inputs for _, inputs in bound}}
    for report, inputs in bound:
        current = live["counterexamples" in inputs]
        before_files, after_files = inputs["files"], current["files"]
        changed = {path for path in before_files.keys() | after_files.keys()
                   if before_files.get(path) != after_files.get(path)}
        report["same_protocol"] = (inputs["policy"] == current["policy"]
                                   and inputs.get("counterexamples") == current.get("counterexamples"))
        report["full_inputs_current"] = report["same_protocol"] and not changed
        if host_input is not None and inputs.get("capability_index_host") == host_input:
            changed.discard(host_input["path"])
        report["changed_inputs"] = changed
        report["observed_cases"], report["failed_checks"] = capability_index_observations(root, report, baseline=True)
    for directory in change_directories(root, p):
        try:
            report = capability_index_run_json(root, directory.relative_to(root).as_posix() + "/verification.json")
            run = report.get("run_id", "")
            if (report.get("phase") != "delivery" or report.get("change") != directory.name
                    or not RUN_ID.fullmatch(run) or not isinstance(report.get("checks"), list)):
                continue
            interval = capability_index_run_interval(run, report)
            if interval is None:
                continue
            result = f".ai/runtime/runs/{run}/result.json"
            selected = {check["name"] for check in report["checks"] if isinstance(check, dict)
                        and isinstance(check.get("name"), str)
                        and not str(check.get("reason", "")).startswith("Not selected;")}
            if (capability_index_run_json(root, result) != report
                    or not CHECK_DIGEST.fullmatch(report.get("fingerprint", ""))
                    or not isinstance(report.get("findings"), list)
                    or any(not isinstance(finding, dict)
                           or finding.get("code") in {"inputs-changed", "consumer-continuity-history"}
                           for finding in report["findings"])):
                runs.append({"run_id": run, "result": result, "phase": "delivery", "selected_checks": selected,
                             "interval": interval, "bound": False})
                continue
            current = fingerprint(root, p, directory.name) == report["fingerprint"]
            report.update(result=result, full_inputs_current=current, same_protocol=current, changed_inputs=set(),
                          selected_checks=selected, interval=interval, bound=True)
            report["observed_cases"], report["failed_checks"] = capability_index_observations(root, report)
            if report["status"] != "PASS":
                report["delivery_status"] = report["status"]
            runs.append(report)
        except (KitError, OSError, ValueError, TypeError, KeyError):
            continue
    return runs


def capability_index_observations(root, report, *, baseline=False):
    """Verify the native report and command log against the exact run and check."""
    observed, failures = {}, set()
    for check in report["checks"]:
        if not isinstance(check, dict) or not isinstance(check.get("name"), str):
            continue
        name, execution = check["name"], check.get("case_execution", {})
        run = report["run_id"]
        if name not in report["selected_checks"] or (baseline and check.get("input_binding") != "UNCHANGED_DURING_CHECK"):
            continue
        try:
            directory = f".ai/runtime/runs/{run}"
            log = f"{directory}/{name}.log"
            if (not ID.fullmatch(name) or check.get("command_status") not in {"PASS", "FAIL"}
                    or type(check.get("exit_code")) is not int
                    or (check["exit_code"] == 0) != (check["command_status"] == "PASS")
                    or check.get("log") != log or not CHECK_DIGEST.fullmatch(check.get("log_sha256", ""))
                    or file_identity(root, log) != check["log_sha256"]):
                continue
            if check["command_status"] == "FAIL":
                failures.add(name)
            if not isinstance(execution, dict):
                continue
            kind = execution.get("format")
            expected = f"{directory}/{name}.cases." + ("xml" if kind == "junit" else "json")
            if (execution.get("report") != expected or execution.get("run_id") != run
                    or not CHECK_DIGEST.fullmatch(execution.get("sha256", ""))):
                continue
            cases = execution_cases(safe(root, expected), kind, run, bound=True, expected_sha=execution["sha256"])
            if cases == execution["cases"] and not check.get("empty_test_selection"):
                observed.update({(name, case["id"]): case["status"] for case in cases})
        except (KitError, OSError, ValueError, TypeError, KeyError, ET.ParseError):
            continue
    return observed, failures


def capability_index_execution(obligation, histories, runs, other_inputs):
    required = obligation["cases"]
    check_names = {check for check, _ in required} | obligation["checks_without_cases"]
    sealed = histories[-1] if histories else None
    historical = sealed if sealed and sealed["sequence"] and sum(
        row["sequence"] == sealed["sequence"] for row in histories) == 1 else None
    if not check_names:
        return {"status": "PENDING", "reason": "No attributable check and case mapping."}, historical

    candidates, observations = [], []
    for report in runs:
        selected = report["selected_checks"]
        if selected is not None and not check_names.intersection(selected):
            continue
        entry = {"run_id": report["run_id"], "report": report["result"], "phase": report["phase"]}
        first, last = report["interval"]
        if not report["bound"]:
            entry.update(status="PENDING", input_binding="UNVERIFIED",
                         reason="This execution attempt lacks a verified input binding. Restore the evidence or rerun.")
            if selected is None:
                entry["scope"] = "UNKNOWN"
            candidates.append((first, last, entry))
            continue

        skipped = {check.get("name") for check in report["checks"]
                   if isinstance(check, dict) and check.get("command_status") == "NOT_RUN"}
        cases = [{"check": check, "id": case,
                  "status": ("NOT_RUN" if check not in selected or check in skipped
                             else report["observed_cases"].get((check, case), "PENDING"))}
                 for check, case in sorted(required)]
        states = {case["status"] for case in cases}
        failed_checks = sorted(report["failed_checks"] & check_names)
        missing = obligation["missing_requirements"] or obligation["checks_without_cases"]
        if "FAIL" in states or failed_checks:
            state = "FAIL"
        elif states == {"PASS"} and not missing and not report.get("delivery_status"):
            state = "PASS"
        elif states == {"NOT_RUN"} and not missing:
            state = "NOT_RUN"
        else:
            state = "PENDING"
        entry.update(status=state, source_ref=report.get("source_ref"), fingerprint=report["fingerprint"],
                     cases=cases, failed_checks=failed_checks)
        if states & {"PASS", "FAIL"} or failed_checks:
            observations.append((first, last, entry.copy()))
        changed = report["changed_inputs"] - other_inputs
        current = report["same_protocol"] and not changed
        gaps = [f"{case['check']}/{case['id']} was not executed." if case["status"] == "NOT_RUN"
                else f"Verify {case['check']}/{case['id']}." for case in cases if case["status"] in {"NOT_RUN", "PENDING"}]
        candidates.append((first, last, {**entry, "status": state if current else "STALE", "gaps": gaps,
                                        "full_inputs_current": report["full_inputs_current"], "changed_inputs": sorted(changed)}))
    if not candidates:
        state = "PENDING" if obligation["missing_requirements"] or not required else "STALE" if historical else "NOT_RUN"
        return {"status": state, "reason": "Run the mapped checks for the current candidate."}, historical
    observations.sort(key=lambda item: item[0])
    if observations and all(item[1] < observations[-1][0] for item in observations[:-1]):
        historical = observations[-1][2]
    candidates.sort(key=lambda item: item[0])
    latest = candidates[-1]
    overlapping = [item[2]["run_id"] for item in candidates[:-1] if item[1] >= latest[0]]
    if overlapping:
        return {"status": "PENDING", "reason": "The latest execution attempts do not have a verified ordering.",
                "attempts": sorted([latest[2]["run_id"], *overlapping])}, historical
    return latest[2], historical


def capability_index_link(label, path, host, line=None):
    escaped = capability_index_text(label)
    relative = posixpath.relpath(path, posixpath.dirname(host) or ".")
    url = quote(relative, safe="/-._~")
    fragment = "#L" + str(line) if line else ""
    return f"[{escaped}]({url}{fragment})"


def capability_index_text(value):
    text = html.escape(" ".join(str(value).split()), quote=False)
    return re.sub(r"([\\\x60*_[\]|~])", r"\\\1", text)


def capability_index_markdown(host, rows):
    out = ["## Capability index", "",
           "| Capability | Current Spec | Downstream | Evidence and decisions | Sealed execution | Open items |",
           "| --- | --- | --- | --- | --- | --- |"]
    for row in rows:
        link = lambda name, path, line=None: capability_index_link(name, path, host, line)
        spec = ", ".join(link(item["id"], item["path"], item["line"]) for item in row["specs"])
        downstream = ", ".join(link(f"{item['id']} / {item['case']}", item["archives"][-1]) for item in row["consumers"])
        facts = ", ".join(link(path, path) for path in row["evidence"])
        history = ", ".join(link(f"{item['status']} {item['run_id']} at {item['source_ref'][:12]}", item["report"])
                            + " (" + ", ".join(capability_index_text(f"{check}/{case}") for check, case in item["cases"]) + ")"
                            for item in row["history"])
        changes = [f"Review {path}" for path in row["freshness"]["changed"]]
        gaps = "; ".join(map(capability_index_text, changes + row["gaps"]))
        capability = capability_index_text(f"{row['id']} — {row['purpose']} ({row['disposition']})")
        out.append("| " + " | ".join(cell or "—" for cell in (capability, spec, downstream, facts, history, gaps)) + " |")
    return ("\n".join(out) + "\n").encode()


def capability_index_write(root, p, host, rows, registered):
    path = safe(root, host)
    paths = p["paths"]
    if (path.relative_to(root).as_posix() != host or PurePosixPath(host).suffix.lower() != ".md" or not path.is_file()
            or any(under(host, prefix) for prefix in [".git", ".ai", "hack/ai", paths["specs"], paths["changes"],
                                                      paths["adr"], paths["baseline"], paths["templates"], evidence_root(p)])
            or host in registered or host in {paths.get(key) for key in ("questions", "decision_view", "decision_details", "standard")}
            or is_behavior(host, p) or any(under(host, prefix) for prefix in p["test_paths"])):
        raise KitError(f"Capability-index host must be an existing Markdown entrance outside registered evidence and runtime inputs: {host}")
    if git(root, "--literal-pathspecs", "check-ignore", "-q", "--", host, optional=True) is not None:
        raise KitError(f"Capability-index host is ignored by Git: {host}")
    raw = path.read_bytes()
    raw.decode("utf-8")
    block = capability_index_block(raw)
    committed = git_file(root, "HEAD", host)
    if not block and committed and capability_index_block(committed):
        raise KitError("The committed capability-index block was removed; restore it before refreshing")
    if not block and "capability_index" not in paths:
        install = read_json(safe(root, MANIFEST), {}).get("context_scaffold")
        profile = read_json(safe(root, ".ai/project.json"), {})
        if not install and profile:
            install = {"path": host, "sha256": digest(project_context(profile).encode())}
        if install != {"path": host, "sha256": digest(raw.replace(b"\r\n", b"\n"))}:
            return False, "Select this human-maintained host explicitly with paths.capability_index."
    listed = git(root, "ls-files", "-co", "--exclude-standard", "-z", optional=True)
    names = listed.decode().split("\0") if listed is not None else inventory_files(root, {"paths": {}, "exclude": []})
    for name in sorted(set(names)):
        if name == host or PurePosixPath(name).suffix.lower() != ".md":
            continue
        try:
            candidate = safe(root, name)
        except KitError:
            continue
        if not candidate.is_file():
            continue
        prior = candidate.read_bytes()
        if CAPABILITY_INDEX_START in prior or CAPABILITY_INDEX_END in prior:
            # The kit's own instructions and tests may quote markers inline.
            if re.search(rb"(?m)^<!-- ark:capability-index:(?:start|end)\b", prior):
                raise KitError(f"Capability index already belongs to {name}; resolve the existing block before changing host")
    if not rows:
        return False, "Register a reviewed capability map before writing the index."
    if block:
        begin, end, gap, newline = block
    else:
        newline = b"\r\n" if b"\r\n" in raw else b"\n"
        gap = 0 if not raw else 1 if raw.endswith(newline) else 2
        begin = end = len(raw)
    body = capability_index_markdown(host, rows)
    marker = CAPABILITY_INDEX_START + f" sha256={digest(body)} gap={gap} -->".encode()
    replacement = raw[:begin] + newline * gap + newline.join((marker, body.replace(b"\n", newline) + CAPABILITY_INDEX_END, b"")) + raw[end:]
    if replacement == raw:
        return False, None
    with lock(root):
        if policy_at(root) != p:
            raise KitError("Policy changed while rendering the capability index; rerun the refresh")
        atomic(safe(root, host), replacement, expected=raw)
    return True, None


def capability_index_registered(root, p, host, map_record, behavior_record, capabilities, knowledge, accepted, check_inputs):
    registered = {map_record.get("document"), *map_record.get("sources", {}), behavior_record.get("document"),
                  *behavior_record.get("inputs", {}), *(name for cap in capabilities for name in cap["sources"]),
                  *(doc["document"] for doc in knowledge), *(doc.get("decision") for doc in knowledge),
                  *(source for doc in knowledge for source in doc["sources"]),
                  *(rule["source"] for rule in p.get("artifact_rules", {}).values())}
    for record, _, _ in accepted.values():
        if registered_consumer_paths([host], accepted_consumer_paths(record)):
            registered.add(host)
    registered.update(set().union(*check_inputs.values()))
    registered.update(performance_binding_files(root, p, None, None, None))
    for directory in change_directories(root, p):
        plan = behavior_plan(root, p, directory.name, directory=directory)
        registered.update(performance_binding_files(root, p, directory.name, directory, plan))
        if registered_consumer_paths([host], continuity_paths(root, plan)) or any(
                host in consumer_declared_inputs(case) for case in plan["cases"]):
            registered.add(host)
    for record_path in (".ai/project-entry.json", ".ai/openspec-review.json", ".ai/rule-review.json"):
        record = read_json(safe(root, record_path), {})
        for key in ("source_evidence", "source_inputs", "files"):
            registered.update(record.get(key, {}))
    return registered


def capability_index(root, p, write=False):
    host = capability_index_host(p)
    specs = capability_index_requirements(root, p)
    map_record = read_json(safe(root, ".ai/capability-coverage-review.json"), {})
    data = capability_index_reviewed_map(root, p, map_record)
    map_current = bool(map_record and file_identity(root, map_record["document"]) == map_record["sha256"])
    coverage = coverage_status(root, p, reviewed=data, current={key for key, refs in specs.items() if len(refs) == 1})
    capabilities = sorted(data.get("capabilities", []), key=lambda item: item["id"])
    behavior_record, inventory = behavior_data(root, p)
    units, linked = capability_index_units(behavior_record, inventory, capabilities, specs)
    probes = counterexample_plan_for_units(root, p, behavior_record.get("document"), list(units.values()))["rows"]
    obligations = capability_index_obligations(p, capabilities, specs, units, linked, probes)
    consumers, histories, findings, accepted = capability_index_archives(root, p, obligations)
    if map_record and not capabilities:
        findings.append({"code": "capability-map-unreadable", "message": "Restore the registered map or its reviewed snapshot."})
    knowledge = knowledge_status(root, p)["documents"]
    check_inputs = capability_index_check_inputs(root, p)
    try:
        registered = capability_index_registered(root, p, host, map_record, behavior_record,
                                                 capabilities, knowledge, accepted, check_inputs)
    except KitError as exc:
        if write:
            raise
        registered = {host}
        findings.append({"code": "capability-input-registration", "message": str(exc)})
    host_input = capability_index_host_input(root, p) if host not in registered and not is_behavior(host, p) else None
    runs = capability_index_local_runs(root, p, host_input) if capabilities else []
    scoped_inputs = {}
    declared_sources = {**map_record.get("sources", {}), **map_record.get("declared_sources", {})}
    rows = []
    for cap in capabilities:
        direct, dependencies = linked[cap["id"]]
        refs = [specs[key][0] for key in cap.get("requirements", []) if len(specs.get(key, [])) == 1]
        requirement_ids = set(cap.get("requirements", [])) | {ref["id"] for ref in refs}
        anchors = {entry["path"] for name in direct for entry in units[name].get("evidence", [])}
        evidence = set(cap["sources"]) | anchors
        checked = {name: {declared_sources[name]} for name in cap["sources"] if name in declared_sources}
        for name in dependencies:
            for path, expected in behavior_record.get("unit_inputs", {}).get(name, {}).items():
                if path != POLICY:
                    checked.setdefault(path, set()).add(expected)
        for doc in knowledge:
            if requirement_ids.intersection(doc.get("promoted_to", [])) or doc["document"] in anchors:
                evidence.update([doc["document"], *([doc["decision"]] if doc.get("decision") else [])])
                if doc["freshness"] != "historical":
                    witnesses = {doc["document"]: doc["document_sha256"], **doc["sources"]}
                    if doc.get("decision"):
                        witnesses[doc["decision"]] = doc["decision_sha256"]
                    for path, expected in witnesses.items():
                        checked.setdefault(path, set()).add(expected)
        for consumer in consumers[cap["id"]]:
            evidence.update(consumer["decisions"])
            for path, expected in consumer["inputs"].items():
                checked.setdefault(path, set()).add(expected)
        changed = sorted(path for path, witnesses in checked.items() if witnesses != {file_identity(root, path)})
        unmapped_sources = set(cap["sources"]) - checked.keys()
        gaps = ([f"{key} needs a unique current Spec." for key in cap.get("requirements", []) if len(specs.get(key, [])) != 1]
                + (["No current Spec is linked."] if not cap.get("requirements") and cap["status"] != "excluded" else [])
                + (["No downstream assertion is linked."] if not consumers[cap["id"]] else [])
                + [f"No reviewed identity for {path}." for path in sorted(unmapped_sources)])
        if cap.get("reason"):
            gaps.append(cap["reason"])
        obligation = obligations[cap["id"]]
        required = obligation["cases"] | {tuple(pair) for consumer in consumers[cap["id"]] for pair in consumer["checks"]}
        obligation["cases"] = required
        unmapped = obligation["checks_without_cases"]
        missing_requirements = sorted(obligation["missing_requirements"])
        gaps.extend(f"{requirement} needs an attributable case mapping." for requirement in missing_requirements)
        if not required:
            gaps.append("Map exact native case identities to the capability's configured checks.")
        gaps.extend(f"{name} needs an attributable case mapping." for name in sorted(unmapped))
        if evidence == set(cap["sources"]):
            gaps.append("No reviewed fact or decision is linked.")
        if not histories[cap["id"]]:
            gaps.append("No sealed execution is linked.")
        elif required and not required <= {tuple(pair) for pair in histories[cap["id"]][-1]["cases"]}:
            gaps.append("The latest sealed run covers only part of the required cases.")
        relevant_checks = {check for check, _ in required} | unmapped
        scoped_inputs[cap["id"]] = (evidence | set(checked) | {ref["path"] for ref in refs}
                                    | set().union(*(check_inputs.get(name, set()) for name in relevant_checks)))
        rows.append({"id": cap["id"], "kind": cap["kind"], "purpose": cap["purpose"], "disposition": cap["status"],
                     "specs": refs, "evidence": sorted(evidence), "consumers": consumers[cap["id"]],
                     "missing_specs": sorted(key for key in cap.get("requirements", []) if len(specs.get(key, [])) != 1),
                     "missing_requirement_mappings": missing_requirements,
                     "freshness": {"status": "stale" if changed else "pending" if unmapped_sources else "current",
                                   "changed": changed}, "history": histories[cap["id"]], "gaps": gaps})
    all_inputs = set().union(*scoped_inputs.values())
    for row in rows:
        identity = row["id"]
        obligation = obligations[identity]
        candidate, latest = capability_index_execution(obligation, row["history"], runs,
                                                       all_inputs - scoped_inputs[identity])
        if candidate["status"] == "PASS":
            if row["freshness"]["status"] == "stale":
                candidate["status"] = "STALE"
            elif (row["freshness"]["status"] != "current" or row["disposition"] != "specified"
                  or row["missing_specs"] or not row["specs"] or not map_current):
                candidate["status"] = "PENDING"
        row.update(candidate=candidate, latest_execution=latest)
    work = work_selection(root, p)
    work = {"ambiguous": work["ambiguous"], "overlaps": work["overlaps"],
            "candidates": [{"id": item["id"], "path": item["path"], "files": item["files"],
                            "next": f"{item['path']}/tasks.md"}
                           for item in work["candidates"] if "/archive/" not in item["path"]]}
    changed, message = False, None
    if write:
        changed, message = capability_index_write(root, p, host, rows, registered)
    return {"status": "PASS" if rows and not findings and not message else "PENDING", "host": host, "changed": changed,
            "work": work,
            "message": message, "map": {"path": map_record.get("document"), "sha256": map_record.get("sha256"),
                                       "status": coverage["status"], "reviewed_bytes_current": map_current,
                                       "findings": coverage["findings"]},
            "findings": findings, "rows": rows,
            "meaning": "Recorded capability navigation with separate source freshness and scoped execution. Candidate delivery uses the existing full verification rules."}
