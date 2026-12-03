# Read-time attribution from the existing pooled baseline receipt.

def capability_input_key(path):
    if isinstance(path, str) and "\0" in path:
        return None
    try:
        return repository_path(path).as_posix()
    except KitError:
        return None


class CapabilityReceiptFiles:
    """Project admitted file identities without assuming a complete historical tree."""

    def __init__(self, files):
        self.values, self.disputed, self.directories = {}, set(), set()
        for path, value in files.items():
            key = capability_input_key(path)
            if key is None or value is not None and not (isinstance(value, str) and CHECK_DIGEST.fullmatch(value)):
                self.disputed.add(key or path)
                continue
            if key in self.values and self.values[key] != value:
                self.disputed.add(key)
            self.values[key] = value
        hashed = {path for path, value in self.values.items() if value is not None}
        possible_files = hashed | self.disputed
        for path in hashed:
            ancestors = {parent.as_posix() for parent in PurePosixPath(path).parents}
            conflict = ancestors & possible_files
            if conflict:
                self.disputed.update({path, *conflict})
            else:
                self.directories.update(ancestors)
        self.directories.difference_update(self.disputed)

    def regular(self, path):
        return path not in self.disputed and self.values.get(path) is not None

    def changed(self, root, current):
        changed, unresolved = set(), self.disputed | current.disputed
        for path in (self.values.keys() | current.values.keys()) - unresolved:
            try:
                # A relocated absolute argument may no longer admit an ignored
                # file in the live inventory. Compare its original key anyway.
                now = current.values[path] if path in current.values else file_identity(root, path)
            except (KitError, OSError, ValueError):
                unresolved.add(path)
                continue
            if self.values.get(path) != now:
                changed.add(path)
        return changed, unresolved

    def bytes_at(self, root, revision, path):
        if not self.regular(path):
            return None
        try:
            file = safe(root, path)
            raw = file.read_bytes() if file.is_file() else None
        except (KitError, OSError, ValueError):
            raw = None
        if raw is not None and digest(raw) == self.values[path]:
            return raw
        raw = git_file(root, revision, path) if revision else None
        return raw if raw is not None and digest(raw) == self.values[path] else None


def capability_frozen_checks(policy):
    """Keep malformed definitions local to their check, including optional peers."""
    definitions, names = {}, set()
    checks = policy.get("checks")
    if not isinstance(checks, list):
        return definitions
    try:
        require_policy_schema(policy)
    except KitError:
        return definitions
    for check in checks:
        if not isinstance(check, dict):
            continue
        name, kind = check.get("name"), check.get("type", "command")
        if not isinstance(name, str) or not ID.fullmatch(name) or kind not in ("command", "manual", "external"):
            continue
        if name in names:
            definitions.pop(name, None)
            continue
        names.add(name)
        if kind != "command":
            definitions[name] = check
            continue
        argv, cwd, reporter = check.get("argv"), check.get("cwd", "."), check.get("case_report")
        if (not isinstance(argv, list) or not argv or any(not isinstance(word, str) or not word for word in argv)
                or cwd != "." and not capability_input_key(cwd)
                or reporter is not None and (not isinstance(reporter, dict) or reporter.get("format") not in ("ark-json", "junit"))
                or type(check.get("required", True)) is not bool):
            continue
        definitions[name] = check
    return definitions


def capability_recorded_operand(files, cwd, operand):
    """Normalize relative literals only across established directory components."""
    path = PurePosixPath(operand)
    if path.is_absolute() or "\\" in operand or ":" in operand or "\0" in operand:
        return None
    parts = list(PurePosixPath(cwd).parts)
    directories = files.directories | {parent.as_posix() for parent in PurePosixPath(cwd).parents} | {cwd}
    for part in path.parts:
        if part == "..":
            if not parts or "/".join(parts) not in directories:
                return None
            parts.pop()
        else:
            parts.append(part)
    return "/".join(parts) or "."


def capability_recorded_command(files, check):
    cwd = capability_input_key(check.get("cwd", ".")) or "."
    if cwd in files.disputed or files.regular(cwd) or any(files.regular(path.as_posix()) for path in PurePosixPath(cwd).parents):
        return set(), False
    entry, target, _ = python_entry(check["argv"])
    complete = (not python_command(check["argv"][0]) or entry == "script") and not any(
        word in {"-c", "-e", "--eval", "-m"} for word in check["argv"])
    if entry == "script" and (not target or not files.regular(capability_recorded_operand(files, cwd, target))):
        complete = False
    paths = set()
    for word in command_input_operands(check["argv"], resolve_aliases=True):
        path = capability_recorded_operand(files, cwd, word)
        if files.regular(path):
            paths.add(path)
        elif (path is None or path in files.disputed
              or path not in files.values and path != cwd and path not in files.directories
              and not any(files.regular(parent.as_posix()) for parent in PurePosixPath(path).parents)):
            complete = False
    return paths, complete


def capability_probe_decision(receipt, name):
    """Read one check's mapped-case decision, or None when it is incomplete."""
    if "counterexamples" not in receipt:
        return False
    plan = receipt["counterexamples"]
    rows = plan.get("rows") if isinstance(plan, dict) else None
    if not isinstance(rows, list):
        return None
    unknown = False
    for row in rows:
        if not isinstance(row, dict):
            unknown = True
            continue
        check = row.get("check")
        if isinstance(check, str) and ID.fullmatch(check) and check != name:
            continue
        if type(row.get("mapped")) is not bool:
            unknown = True
            continue
        if row["mapped"]:
            case = row.get("case")
            if check == name and isinstance(case, str) and case.strip():
                return True
            unknown = True
    return None if unknown else False


def capability_reporterless_invocation(record, empty_selection):
    """Recognize the baseline writer's affirmative no-report case metadata."""
    execution = record.get("case_execution")
    meaning = execution.get("meaning") if isinstance(execution, dict) else None
    if not isinstance(meaning, str) or not meaning.strip():
        return False
    command_status = record["command_status"]
    expected = {"status": "NOT_ASSESSED", "executed": None, "meaning": meaning}
    if empty_selection != ("empty_test_selection" in record):
        return False
    if empty_selection:
        if record["empty_test_selection"] is not True or execution.get("empty_selection_observed") is not True:
            return False
        expected.update(status="PENDING", empty_selection_observed=True)
        if command_status == "PASS":
            command_status = "PENDING"
    return execution == expected and record.get("status") == command_status


def capability_recorded_invocations(report, definitions, logged, plain_proven):
    """Corroborate relative command metadata. A reported cwd never proves an absolute operand."""
    invoked = {}
    for record in report["checks"]:
        name = record["name"]
        if name not in logged or name not in plain_proven:
            continue
        check = definitions[name]
        argv, cwd = record.get("argv"), record.get("cwd")
        if (not isinstance(argv, list) or len(argv) != len(check["argv"])
                or any(not isinstance(word, str) or (want != "{python}" and word != want)
                       for word, want in zip(argv, check["argv"]))
                or not isinstance(cwd, str)):
            continue
        actual = Path(cwd)
        tail = Path(check.get("cwd", ".")).parts
        if not actual.is_absolute() or ".." in actual.parts or tail and actual.parts[-len(tail):] != tail:
            continue
        original = actual if not tail else actual.parents[len(tail) - 1]
        run_dir = original / Path(report["result"]).parent
        config = check.get("case_report") or {}
        if not config and not capability_reporterless_invocation(record, logged[name]):
            continue
        case_report = run_dir / (name + (".cases.xml" if config.get("format") == "junit" else ".cases.json"))
        expected = [word.replace("{case_report}", str(case_report)).replace("{run_dir}", str(run_dir)) for word in argv]
        # The case observation can survive even when its invocation cannot
        # establish the original operand projection.
        if record.get("executed_argv") == expected:
            invoked[name] = original
    if len(set(invoked.values())) != 1:
        return set()
    return {name for name in invoked if plain_proven[name]}


def capability_recorded_plans(root, revision, files, policy):
    paths = policy.get("paths")
    if not isinstance(paths, dict) or not (changes := capability_input_key(paths.get("changes"))):
        return
    overrides = policy.get("behavior_plans", {})
    if not isinstance(overrides, dict):
        return
    for marker in files.values:
        parent, name = PurePosixPath(marker).parent, PurePosixPath(marker).name
        if (not files.regular(marker) or name not in {"proposal.md", "ark.json"}
                or parent.name == "archive" or parent.parent.as_posix() != changes):
            continue
        path = capability_input_key(overrides.get(parent.name, (parent / "behavior-plan.json").as_posix()))
        raw = files.bytes_at(root, revision, path) if path else None
        if raw is None:
            continue
        try:
            plan = json.loads(raw)
            if not isinstance(plan, dict) or not isinstance(plan.get("cases"), list):
                continue
            registered = {key for name, ids in plan.get("consumers", {}).items()
                          if name.strip() and isinstance(ids, list) and all(isinstance(key, str) and key.strip() for key in ids)
                          for key in ids}
            cases = [case for case in plan["cases"] if isinstance(case, dict) and isinstance(case.get("id"), str)]
        except (ValueError, TypeError, AttributeError):
            continue
        counts = Counter(case["id"] for case in cases)
        yield from (case for case in cases if case["id"] in registered and counts[case["id"]] == 1)


def capability_recorded_assertions(root, report, files, policy, checks, commands):
    """Return only registered cases with an affirmative matching native observation."""
    spec_path = policy.get("paths", {})
    spec_path = capability_input_key(spec_path.get("specs")) if isinstance(spec_path, dict) else None
    if not spec_path:
        return []
    revision = report.get("source_ref")
    cases = list(capability_recorded_plans(root, revision, files, policy))
    if not cases:
        return []
    identities = Counter()
    for path in files.values:
        if not under(path, spec_path) or not path.endswith(".md"):
            continue
        raw = files.bytes_at(root, revision, path)
        if raw is not None:
            try:
                text = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
            except UnicodeError:
                continue
            identities.update(item["id"] for item in spec_records(text, PurePosixPath(path).parent.name)
                              if item["section"] not in {"REMOVED", "RENAMED"})
    result = []
    for case in cases:
        names, before, observations = case.get("checks"), case.get("before_checks", []), case.get("observations")
        source, expected = case.get("source"), case.get("expected")
        if (case.get("effect") != "preserve" or not case.get("fixtures")
                or not isinstance(source, str) or not source.strip() or not isinstance(expected, str) or not expected.strip()
                or not isinstance(names, list) or not names or not isinstance(before, list)
                or any(not isinstance(name, str) or name not in checks or not checks[name].get("required", True)
                       or performance_collector(checks[name]) for name in names + before)
                or not isinstance(observations, dict) or any(
                    name not in checks or not checks[name].get("required", True) or performance_collector(checks[name])
                    or not isinstance(ids, list) or not ids or any(not isinstance(case_id, str) or not case_id for case_id in ids)
                    for name, ids in observations.items())
                or any(not observations.get(name) or not commands.get(name, (set(), False))[1] for name in names)):
            continue
        pairs = {(name, item) for name in names for item in observations[name]}
        if any(report["observed_cases"].get(pair) not in {"PASS", "FAIL"} for pair in pairs):
            continue
        try:
            inputs = {capability_input_key(path) for path in consumer_declared_inputs(case)}
        except KitError:
            continue
        if not all(files.regular(path) for path in inputs):
            continue
        if case.get("replaces") and (not before or not case.get("before_expected")
                                     or not files.regular(capability_input_key(case.get("decision")))):
            continue
        # Bare Spec labels need a complete discovery inventory, which legacy
        # receipts did not promise. A canonical ID must agree with exact cases.
        if DECLARED_ID.fullmatch(source) and identities[source] == 1:
            result.append((source, pairs, inputs))
    return result


def capability_attribution(report, obligation, inputs):
    if report["phase"] != "baseline":
        return report["changed_inputs"], set()
    commands = report["direct_inputs"]
    names = {name for name, _ in obligation["cases"]} | obligation["checks_without_cases"]
    explicit = set().union(*(commands.get(name, (set(), False))[0] for name in names))
    for source, pairs, paths in report["assertions"]:
        if source in obligation["requirements"] and pairs <= obligation["cases"]:
            explicit.update(paths)
    owned = inputs | explicit
    changed = report["changed_inputs"] & owned
    # The legacy receipt pools inputs across the run. Another capability's
    # ownership, or a complete argv, cannot exclude this row's other reads.
    unknown = report["unresolved_inputs"] | (report["changed_inputs"] - owned)
    return changed, unknown
