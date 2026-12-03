

def empty_native_test_output(text):
    """Recognize explicit zero-selection output; never infer successful coverage from a count."""
    return bool(re.search(r"(?m)^\s*\[=+\]\s+Running\s+0\s+tests?\s+from\s+0\s+test\s+(?:suites?|cases?)\b", text)
                or re.search(r"(?mi)^\s*(?:Ran 0 tests? in [0-9.]+s|NO TESTS RAN|No tests were found!!!)\s*$", text))


def execution_cases(path, kind, run_id, *, bound=False, expected_sha=None):
    if not path.is_file() or path.stat().st_size > 16 * 1024 * 1024:
        raise KitError("This run did not produce a bounded test report")
    return parse_execution_cases(path.read_bytes(), kind, run_id, bound=bound, expected_sha=expected_sha)


def parse_execution_cases(raw, kind, run_id, *, bound=False, expected_sha=None):
    if len(raw) > 16 * 1024 * 1024:
        raise KitError("This run did not produce a bounded test report")
    if expected_sha is not None and digest(raw) != expected_sha:
        raise KitError("Current observation report digest differs from delivery")
    if kind == "junit":
        tree = ET.fromstring(raw)
        if bound and tree.get("ark_run_id") != run_id:
            raise KitError("JUnit report must identify this exact ARK_RUN_ID through its ark_run_id root attribute")
        cases = []
        for node in tree.iter("testcase"):
            skipped = (node.find("skipped") is not None or node.get("status", "").lower() in {"notrun", "disabled", "skipped"}
                       or node.get("result", "").lower() in {"suppressed", "skipped"}
                       or node.get("disabled", "").lower() == "true")
            output = "\n".join(child.text or "" for child in node if child.tag in {"system-out", "system-err"})
            empty = empty_native_test_output(output)
            cases.append({"id": (node.get("classname", "") + "::" + node.get("name", "")).strip(":"),
                          "status": "FAIL" if node.find("failure") is not None or node.find("error") is not None
                          else "NOT_RUN" if skipped or empty else "PASS"})
    elif kind == "ark-json":
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get("schema_version") != 1 or data.get("run_id") != run_id:
            raise KitError("Test report must identify this exact ARK_RUN_ID")
        cases = data.get("cases")
    else:
        raise KitError("Test report format must be junit or ark-json")
    if not isinstance(cases, list):
        raise KitError("Test report needs a cases array")
    identities = set()
    for case in cases:
        if (not isinstance(case, dict) or not isinstance(case.get("id"), str) or not case["id"]
                or case["id"] in identities or case.get("status") not in {"PASS", "FAIL", "NOT_RUN"}):
            raise KitError("Test report case identities must be unique with PASS/FAIL/NOT_RUN states")
        identities.add(case["id"])
    return cases


def python_probe_supported(argv):
    return (python_command(argv[0])
                        and len(argv) > 1 and (argv[1] in {"-c", "-m"} and len(argv) > 2 or not argv[1].startswith("-")))


def python_command(executable):
    return executable == "{python}" or bool(re.fullmatch(r"python(?:\d+(?:\.\d+)?)?(?:\.exe)?", Path(executable).name.lower()))


def check_invocation(root, check, run_dir, observations, test_paths):
    argv = [sys.executable if part == "{python}" else part for part in check["argv"]]
    report_config = check.get("case_report")
    report_path = run_dir / (check["name"] + ".cases." + ("xml" if report_config and report_config.get("format") == "junit" else "json"))
    executed_argv = [part.replace("{case_report}", str(report_path)).replace("{run_dir}", str(run_dir)) for part in argv]
    if performance_collector(check):
        executed_argv[1] = str(safe(root, "hack/ai/assets/performance_gate.py"))
    reporter = {"kind": "explicit", "format": report_config.get("format")} if report_config else {"kind": "none", "format": None}
    if observations is not None and not report_config and python_probe_supported(argv):
        executed_argv = [argv[0], str(ASSETS / "execution_probe.py"), str(report_path), str(root), dump(argv[1:]), dump(test_paths or ["tests", "src/test"])]
        reporter = {"kind": "python-probe", "format": "ark-json"}
    return {"argv": argv, "executed_argv": executed_argv, "report_path": report_path, "reporter": reporter}


def run_check(root, check, run_dir, observations=None, test_paths=None, *, execution_env=None, invocation=None):
    result = {"name": check["name"], "type": check.get("type", "command"), "required": check.get("required", True), "started_at": now()}
    cwd = root if check.get("cwd", ".") == "." else safe(root, check["cwd"])
    invocation = invocation or check_invocation(root, check, run_dir, observations, test_paths)
    executed_argv, report_path = invocation["executed_argv"], invocation["report_path"]
    result.update(argv=invocation["argv"], executed_argv=executed_argv, cwd=str(cwd))
    log = run_dir / (check["name"] + ".log")
    started = time.monotonic()
    report_config = check.get("case_report")
    preexisting_report = report_path.exists()
    run_id = run_dir.name
    report_kind = invocation["reporter"]["format"]
    try:
        with log.open("wb") as stream:
            completed = subprocess.run(executed_argv, cwd=cwd, stdout=stream, stderr=subprocess.STDOUT, timeout=check.get("timeout", 300), check=False, env={**os.environ, "ARK_VERIFY_ACTIVE": "1", "ARK_RUN_ID": run_id, "ARK_CASE_REPORT": str(report_path), "PYTHONPYCACHEPREFIX": str(run_dir / "bytecode"), **(execution_env or {})})
        result.update(status="PASS" if completed.returncode == 0 else "FAIL", exit_code=completed.returncode)
        if completed.returncode < 0:
            try: result["termination"] = signal.Signals(-completed.returncode).name
            except ValueError: result["termination"] = "unknown-signal"
    except FileNotFoundError as exc:
        result.update(status="NOT_RUN", reason=str(exc))
    except subprocess.TimeoutExpired:
        result.update(status="FAIL", reason="timeout")
    except OSError as exc:
        result.update(status="NOT_RUN", reason=str(exc))
    result["command_status"] = result["status"]
    # CTest can report a passing target even when its GoogleTest filter selected no
    # cases. Exit zero remains a command result, not behavior execution evidence.
    empty_selection = False
    if log.is_file():
        with log.open("rb") as stream:
            stream.seek(max(0, log.stat().st_size - 1024 * 1024))
            empty_selection = empty_native_test_output(stream.read().decode("utf-8", errors="replace"))
    if empty_selection:
        result["empty_test_selection"] = True
        if result["status"] == "PASS":
            result.update(status="PENDING", reason="Native test output reports a zero-case selection; reconcile the actual filter and case report.")
    if observations is not None or report_config:
        try:
            if preexisting_report:
                raise KitError("Refusing a test report path that existed before this invocation")
            bound = bool((observations or {}).get("bound"))
            cases = execution_cases(report_path, report_kind, run_id, bound=bound)
            by_id = {case["id"]: case["status"] for case in cases}
            required = set((report_config or {}).get("required_cases", [])) | set((observations or {}).get("cases", []))
            missing = sorted(identity for identity in required if by_id.get(identity) != "PASS")
            fixtures = (observations or {}).get("fixtures", [])
            unobserved = [path for path in fixtures if not any(case["id"].startswith(path + ":L") and case["status"] == "PASS" for case in cases)] if not report_config else []
            failed = any(case["status"] == "FAIL" for case in cases)
            passed = sum(case["status"] == "PASS" for case in cases)
            state = "FAIL" if failed else "PENDING" if missing or unobserved or not passed else "PASS"
            result["case_execution"] = {"status": state, "cases": cases, "required": sorted(required), "missing": missing,
                                        "unobserved_fixtures": unobserved, "executed": sum(case["status"] != "NOT_RUN" for case in cases),
                                        "report": report_path.relative_to(root).as_posix(), "sha256": digest(report_path.read_bytes()),
                                        "format": report_kind, "run_id": run_id,
                                        "meaning": "Observed case/assertion execution; semantic adequacy is reviewed separately."}
            result["status"] = overall([{ "status": result["status"]}, {"status": state}], [])
        except (KitError, ET.ParseError, ValueError, TypeError) as exc:
            result["case_execution"] = {"status": "PENDING", "executed": 0, "reason": str(exc)}
            if result["status"] == "PASS":
                result.update(status="PENDING", reason="Command passed, but required behavior case execution is unproven: " + str(exc))
    result.update(duration_seconds=round(time.monotonic() - started, 3), finished_at=now(), log=log.relative_to(root).as_posix(),
                  log_sha256=digest(log.read_bytes()) if log.is_file() else None,
                  environment={"platform": sys.platform, "python": sys.version.split()[0]})
    return result


def downstream_cases(plan):
    consumers = {identity for cases in plan.get("consumers", {}).values() for identity in cases}
    return [case for case in plan["cases"] if case["id"] in consumers]


def close_consumer_observations(root, plan, result):
    expected = {}
    for case in downstream_cases(plan):
        for check in case["checks"]:
            expected.setdefault(check, set()).update(case.get("observations", {}).get(check, []))
    return consumer_observation_proofs(root, expected, result)


def consumer_observation_proofs(root, expected, result, *, include_raw=False):
    observed = {row["name"]: row for row in result["checks"]}
    run_id = result["run_id"]
    proofs = []
    for name, identities in expected.items():
        try:
            check = observed[name]
            execution = check["case_execution"]
            kind = execution["format"]
            path = f".ai/runtime/runs/{run_id}/{name}.cases.{'xml' if kind == 'junit' else 'json'}"
            report_sha = execution.get("sha256")
            if (check["status"] != "PASS" or execution["status"] != "PASS"
                    or execution["run_id"] != run_id or execution["report"] != path
                    or not isinstance(report_sha, str) or not re.fullmatch(r"[0-9a-f]{64}", report_sha)):
                raise KitError("The observation does not belong to the current successful delivery")
            file = safe(root, path)
            if not file.is_file() or file.stat().st_size > 16 * 1024 * 1024:
                raise KitError("This run did not produce a bounded test report")
            raw = file.read_bytes()
            rows = verified_observation_cases(raw, kind, run_id, report_sha, identities)
            if rows != execution["cases"]:
                raise KitError("The raw report does not reproduce the current consumer observations")
            proof = {"check": name, "format": kind, "sha256": report_sha, "cases": sorted(identities)}
            if include_raw:
                proof["raw_base64"] = base64.b64encode(raw).decode("ascii")
            proofs.append(proof)
        except (KeyError, TypeError, ValueError, OSError, ET.ParseError, KitError) as exc:
            raise KitError(f"Current consumer observations for {name} cannot be verified; rerun delivery: {exc}") from exc
    return proofs


def verified_observation_cases(raw, kind, run_id, report_sha, identities):
    rows = parse_execution_cases(raw, kind, run_id, bound=True, expected_sha=report_sha)
    passed = {row["id"] for row in rows if row["status"] == "PASS"}
    if not passed or not identities <= passed or any(row["status"] == "FAIL" for row in rows):
        raise KitError("The raw report does not reproduce the current consumer observations")
    return rows
