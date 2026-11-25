_MUTATING_COLLECTION_METHODS = {"append", "extend", "insert", "remove", "pop", "discard", "clear", "update", "setdefault"}
_CALLBACK_ATTR_NAMES = {"handler", "callback", "fn", "func", "hook", "listener", "sink", "observer"}
_CALLBACK_ATTR_SUFFIXES = ("_handler", "_callback", "_sink", "_hook")


def _is_self_attr_or_subscript(node):
    while isinstance(node, ast.Subscript):
        node = node.value
    return isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "self"


def _self_attr_name(node):
    while isinstance(node, ast.Subscript):
        node = node.value
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "self":
        return node.attr
    return None


def _targets_self_state(node):
    if isinstance(node, ast.Assign):
        return any(_is_self_attr_or_subscript(target) for target in node.targets)
    if isinstance(node, (ast.AnnAssign, ast.AugAssign)):
        return _is_self_attr_or_subscript(node.target)
    if isinstance(node, ast.Delete):
        return any(_is_self_attr_or_subscript(target) for target in node.targets)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in _MUTATING_COLLECTION_METHODS:
        return _is_self_attr_or_subscript(node.func.value)
    return False


def _is_callback_call(node, param_names, class_methods):
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Name):
        return func.id in param_names
    if isinstance(func, ast.Attribute):
        if isinstance(func.value, ast.Name) and func.value.id == "self":
            return func.attr not in class_methods
        return func.attr in _CALLBACK_ATTR_NAMES or func.attr.endswith(_CALLBACK_ATTR_SUFFIXES)
    return False


def decision_hazards_for_source(path, text, source_sha256):
    """Surface deterministic state-mutation, reentrancy, exception and sentinel clues."""
    hazards = []
    seen = set()

    def record(line, kind, expression, prompt, owner=""):
        key = (line, kind, expression)
        if key in seen:
            return
        seen.add(key)
        hazards.append({
            "id": "HAZ-" + digest(dump([path, owner, kind, line, expression]).encode())[:20],
            "path": path,
            "reference": f"{path}:L{line}",
            "line": line,
            "owner": owner,
            "kind": kind,
            "expression": expression,
            "prompt": prompt,
            "source_sha256": source_sha256,
        })

    if Path(path).suffix == ".py":
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return []

        class HazardVisitor(ast.NodeVisitor):
            def __init__(self):
                self.owner = []
                self.class_stack = []
                self.param_stack = []
                self.func_nodes = []

            def _current_owner(self):
                return ".".join(self.owner)

            def _current_methods(self):
                return self.class_stack[-1] if self.class_stack else set()

            def _current_params(self):
                return self.param_stack[-1] if self.param_stack else set()

            def _has_membership_guard(self, attr_name):
                if not self.func_nodes or not attr_name:
                    return False
                for node in ast.walk(self.func_nodes[-1]):
                    if isinstance(node, ast.Compare) and any(isinstance(op, (ast.In, ast.NotIn, ast.Eq, ast.NotEq)) for op in node.ops):
                        for sub in ast.walk(node):
                            if _self_attr_name(sub) == attr_name:
                                return True
                return False

            def visit_ClassDef(self, node):
                methods = {item.name for item in node.body if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))}
                self.owner.append(node.name)
                self.class_stack.append(methods)
                self.generic_visit(node)
                self.class_stack.pop()
                self.owner.pop()

            def visit_FunctionDef(self, node):
                params = {
                    arg.arg
                    for arg in (*getattr(node.args, "posonlyargs", ()), *node.args.args, *node.args.kwonlyargs)
                    if arg.arg not in {"self", "cls"}
                }
                if node.args.vararg and node.args.vararg.arg not in {"self", "cls"}:
                    params.add(node.args.vararg.arg)
                if node.args.kwarg and node.args.kwarg.arg not in {"self", "cls"}:
                    params.add(node.args.kwarg.arg)
                self.owner.append(node.name)
                self.param_stack.append(params)
                self.func_nodes.append(node)
                self.generic_visit(node)
                self.func_nodes.pop()
                self.param_stack.pop()
                self.owner.pop()

            visit_AsyncFunctionDef = visit_FunctionDef

            def visit_Assign(self, node):
                if (isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name)
                        and node.value.func.id == "object" and not node.value.args and not node.value.keywords):
                    record(
                        node.lineno,
                        "default-sentinel",
                        ast.unparse(node),
                        "Sentinel identity check; verify how omitted arguments differ from explicit None and explicit values when defaults later change.",
                        self._current_owner(),
                    )
                if self.func_nodes and not self._current_owner().endswith(".__init__") and _targets_self_state(node):
                    record(
                        node.lineno,
                        "state-mutation",
                        ast.unparse(node),
                        "Instance state write; verify ordering relative to input validation, callbacks, and raised exceptions.",
                        self._current_owner(),
                    )
                self.generic_visit(node)

            def visit_AnnAssign(self, node):
                if self.func_nodes and not self._current_owner().endswith(".__init__") and _targets_self_state(node):
                    record(
                        node.lineno,
                        "state-mutation",
                        ast.unparse(node),
                        "Instance state write; verify ordering relative to input validation, callbacks, and raised exceptions.",
                        self._current_owner(),
                    )
                self.generic_visit(node)

            def visit_AugAssign(self, node):
                if self.func_nodes and not self._current_owner().endswith(".__init__") and _targets_self_state(node):
                    record(
                        node.lineno,
                        "state-mutation",
                        ast.unparse(node),
                        "Instance state write; verify ordering relative to input validation, callbacks, and raised exceptions.",
                        self._current_owner(),
                    )
                self.generic_visit(node)

            def visit_Delete(self, node):
                if self.func_nodes and not self._current_owner().endswith(".__init__") and _targets_self_state(node):
                    record(
                        node.lineno,
                        "state-mutation",
                        ast.unparse(node),
                        "Instance state write; verify ordering relative to input validation, callbacks, and raised exceptions.",
                        self._current_owner(),
                    )
                self.generic_visit(node)

            def visit_Compare(self, node):
                if any(isinstance(op, (ast.Is, ast.IsNot)) for op in node.ops):
                    operands = [node.left, *node.comparators]
                    if any(isinstance(op, ast.Name) and op.id not in {"None", "True", "False"} for op in operands):
                        record(
                            node.lineno,
                            "default-sentinel",
                            ast.unparse(node),
                            "Sentinel identity check; verify how omitted arguments differ from explicit None and explicit values when defaults later change.",
                            self._current_owner(),
                        )
                self.generic_visit(node)

            def visit_Call(self, node):
                owner = self._current_owner()
                if (self.func_nodes and not owner.endswith(".__init__")
                        and isinstance(node.func, ast.Attribute) and node.func.attr in _MUTATING_COLLECTION_METHODS
                        and _is_self_attr_or_subscript(node.func.value)):
                    method = node.func.attr
                    attr_name = _self_attr_name(node.func.value)
                    if method in {"append", "extend", "insert"}:
                        prompt = ("Guarded collection insertion on instance state; verify duplicate versus distinct entry behavior."
                                  if self._has_membership_guard(attr_name)
                                  else "Unconditional collection append on instance state; verify duplicate registration/insertion cardinality and dispatch ordering.")
                    elif method in {"remove", "pop", "discard", "clear"}:
                        prompt = "Instance collection removal/reset; verify absent-key return value and effect on in-progress iteration."
                    else:
                        prompt = "Instance mapping mutation; verify overwrite precedence and existing-key preservation."
                    record(node.lineno, "state-mutation", ast.unparse(node), prompt, owner)
                if self.func_nodes and _is_callback_call(node, self._current_params(), self._current_methods()):
                    record(
                        node.lineno,
                        "callback-or-reentrancy",
                        ast.unparse(node),
                        "External or registered callable invocation; verify reentrant state changes (such as self-unregister during callback), snapshot versus live iteration, and retry conditions.",
                        owner,
                    )
                self.generic_visit(node)

            def visit_Try(self, node):
                params = self._current_params()
                methods = self._current_methods()
                has_state_or_cb = any(
                    _targets_self_state(sub) or _is_callback_call(sub, params, methods)
                    for branch in (*node.body, *node.handlers, *node.finalbody)
                    for sub in ast.walk(branch)
                )
                if has_state_or_cb:
                    for handler in node.handlers:
                        expr = "except " + (ast.unparse(handler.type) if handler.type else "Exception")
                        record(
                            handler.lineno,
                            "exception-side-effect",
                            expr,
                            "Exception path around stateful or callback operations; verify which prior state writes remain committed, whether retries stop when an entry is removed, and whether the exception propagates.",
                            self._current_owner(),
                        )
                self.generic_visit(node)

        HazardVisitor().visit(tree)
    else:
        masked = assertion_code_mask(text, Path(path).suffix.lower()) or ""
        for number, line in enumerate(masked.splitlines(), 1):
            stripped = line.strip()
            if re.search(r"\b(?:callback|handler|listener|hook|sink)\s*\(|(?:->|\.)\s*(?:callback|handler|on_\w+|sink)\s*\(", stripped):
                record(
                    number,
                    "callback-or-reentrancy",
                    stripped,
                    "External or registered callable invocation; verify reentrant state changes (such as self-unregister during callback), snapshot versus live iteration, and retry conditions.",
                )
            if re.search(r"\bcatch\s*\(", stripped):
                record(
                    number,
                    "exception-side-effect",
                    stripped,
                    "Exception path around stateful or callback operations; verify which prior state writes remain committed, whether retries stop when an entry is removed, and whether the exception propagates.",
                )

    hazards.sort(key=lambda item: (item["line"], item["kind"], item["expression"]))
    return hazards


def discovery_scan(root, p):
    """Produce source-only candidates, without reading the author's Spec or inventory."""
    sources = capability_sources(root, p)
    candidates, imports, limitations, hazards = [], [], [], []
    for path in sorted(sources):
        text = safe(root, path).read_text(encoding="utf-8", errors="replace")
        hazards.extend(decision_hazards_for_source(path, text, sources[path]))
        counts = {}
        def add(kind, line, expression, owner=""):
            key = dump([path, owner, kind, expression])
            counts[key] = counts.get(key, 0) + 1
            candidates.append({"id": "SRC-" + digest((key + str(counts[key])).encode())[:20],
                               "path": path, "reference": f"{path}:L{line}", "kind": kind,
                               "owner": owner, "expression": expression, "source_sha256": sources[path]})
        if Path(path).suffix == ".py":
            try:
                tree = ast.parse(text)
            except SyntaxError as exc:
                limitations.append({"path": path, "reason": "Python parse failed: " + str(exc)})
                continue
            class Visitor(ast.NodeVisitor):
                def __init__(self): self.owner = []
                def visit_FunctionDef(self, node):
                    self.owner.append(node.name)
                    add("entry", node.lineno, node.name, ".".join(self.owner))
                    self.generic_visit(node)
                    self.owner.pop()
                visit_AsyncFunctionDef = visit_FunctionDef
                def visit_ClassDef(self, node):
                    self.owner.append(node.name); self.generic_visit(node); self.owner.pop()
                def visit_If(self, node):
                    for outcome in ("true", "false"):
                        add("condition-" + outcome, node.lineno, ast.unparse(node.test), ".".join(self.owner))
                    self.generic_visit(node)
                def visit_Return(self, node):
                    expression = ast.unparse(node.value) if node.value else "None"
                    if isinstance(node.value, (ast.Compare, ast.BoolOp)):
                        for outcome in ("true", "false"):
                            add("return-" + outcome, node.lineno, expression, ".".join(self.owner))
                    else:
                        add("return", node.lineno, expression, ".".join(self.owner))
                    self.generic_visit(node)
                def visit_Raise(self, node):
                    add("exception", node.lineno, ast.unparse(node), ".".join(self.owner)); self.generic_visit(node)
                def visit_Import(self, node):
                    for alias in node.names: imports.append({"consumer": path, "module": alias.name, "reference": f"{path}:L{node.lineno}"})
                def visit_ImportFrom(self, node):
                    module = node.module or ""
                    if node.level:
                        parent = Path(path).parent
                        for _ in range(node.level - 1): parent = parent.parent
                        module = (parent.as_posix().replace("/", ".").strip(".") + "." + module).strip(".")
                    imports.append({"consumer": path, "module": module, "reference": f"{path}:L{node.lineno}"})
            Visitor().visit(tree)
        else:
            masked = assertion_code_mask(text, Path(path).suffix.lower())
            limitations.append({"path": path, "reason": "Lexical candidates only; inspect runtime enablement, dynamic dispatch and omitted constructs independently."})
            for number, line in enumerate((masked or "").splitlines(), 1):
                if re.search(r"\b(?:if|switch|case|return|throw|catch|register\w*|subscribe\w*|signal)\b", line):
                    add("lexical-path", number, line.strip())
                if re.search(r"^\s*#\s*(?:if|ifdef|ifndef|elif)\b", line):
                    add("build-selection", number, line.strip())
                if re.search(r"\b\w*(?:register|subscribe|publish|callback|handler|thread|executor|timer|schedule|audit|metric|migrat)\w*\s*\(", line, re.I):
                    add("registration-or-effect", number, line.strip())
                if re.search(r"^\s*#\s*define\b|\bstatic\s+final\b|\b(?:const|constexpr)\b.*=", line):
                    add("definition-needs-consumer", number, line.strip())
        if not any(item["path"] == path for item in candidates):
            add("source-review", 1, "Inspect observable effects/configuration and justify exclusions")
    modules = {str(Path(path).with_suffix("")).replace("/", "."): path for path in sources if path.endswith(".py")}
    edges = [{**item, "producer": modules[item["module"]], "kind": "import-candidate"}
             for item in imports if item["module"] in modules and modules[item["module"]] != item["consumer"]]
    return {"schema_version": 1, "status": "PENDING", "sources": sources, "candidates": candidates,
            "edges": edges, "limitations": limitations, "scope_findings": source_scope_findings(root, p),
            "decision_hazards": hazards,
            "meaning": "Source-only review candidates, not exhaustive behavior discovery or a verified call graph."}


def discovery_status(root, p):
    scan = discovery_scan(root, p)
    record = read_json(safe(root, ".ai/discovery-review.json"), {})
    data = read_json(safe(root, record["document"]), {}) if record and safe(root, record["document"]).is_file() else {}
    findings = list(scan.get("scope_findings", []))
    entries = {item.get("id"): item for item in data.get("candidates", []) if isinstance(item, dict)}
    current = current_requirement_ids(root, p)
    coverage = read_json(safe(root, ".ai/capability-coverage-review.json"), {})
    capabilities = read_json(safe(root, coverage["document"]), {}).get("capabilities", []) if coverage and safe(root, coverage["document"]).is_file() else []
    samples = {case["id"] for capability in capabilities for case in capability.get("source_cases", [])}
    for candidate in scan["candidates"]:
        item = entries.get(candidate["id"], {})
        disposition = item.get("disposition")
        valid = (item.get("source_sha256") == candidate["source_sha256"] and isinstance(item.get("reason"), str) and bool(item["reason"].strip()))
        if disposition == "specified":
            valid = valid and bool(item.get("requirements")) and set(item["requirements"]).issubset(current) and bool(item.get("source_cases")) and set(item["source_cases"]).issubset(samples)
        elif disposition not in {"baseline", "excluded"}:
            valid = False
        if not valid:
            findings.append({"status": "PENDING", "code": "discovery-candidate-unreviewed", "candidate": candidate["id"],
                             "path": candidate["path"], "reference": candidate["reference"], "kind": candidate["kind"],
                             "message": "Reconcile this independently scanned source candidate, including contrasting outcomes and actual enablement."})
    for limitation in scan["limitations"]:
        review = data.get("source_reviews", {}).get(limitation["path"], {})
        if (review.get("source_sha256") != scan["sources"][limitation["path"]] or not review.get("checked")
                or not review.get("limitations") or not review.get("reviewer")):
            findings.append({"status": "PENDING", "code": "discovery-provider-limited", **limitation,
                             "message": "Record a source review of unsupported/dynamic behavior; candidate count cannot establish completeness."})
    if not record or record.get("sha256") != digest(dump(data).encode()):
        findings.append({"status": "PENDING", "code": "discovery-review-unrecorded", "message": "Record the actual source-only discovery reconciliation."})
    return {"status": overall(findings, []), "candidate_count": len(scan["candidates"]),
            "unreviewed": sum(x["code"] == "discovery-candidate-unreviewed" for x in findings),
            "findings": findings, "edges": scan["edges"], "limitations": scan["limitations"],
            "meaning": "Coverage of scanned candidates plus declared independent source review; not universal semantic completeness."}


def discovery_record(root, p, document, reviewer):
    data = read_json(safe(root, document))
    if not reviewer.strip() or data.get("schema_version") != 1 or not isinstance(data.get("candidates"), list):
        raise KitError("Discovery reconciliation needs schema 1, candidate dispositions and a reviewer")
    identities = [item.get("id") for item in data["candidates"] if isinstance(item, dict)]
    if len(identities) != len(data["candidates"]) or len(set(identities)) != len(identities):
        raise KitError("Discovery dispositions must have unique candidate IDs")
    record = {"document": document, "sha256": digest(dump(data).encode()), "reviewer": reviewer,
              "recorded_at": now(), "sources": capability_sources(root, p), "review_mode": data.get("review_mode", "same-agent-separate-pass")}
    snapshot = evidence_root(p) + "/discovery/" + digest(dump(record).encode())
    transact(root, {".ai/discovery-review.json": dump(record), snapshot + "/record.json": dump(record), snapshot + "/review.json": dump(data)})
    return discovery_status(root, p)


def readback_directory(root, p, identity):
    if not ID.fullmatch(identity):
        raise KitError("Readback ID must be lowercase and hyphenated")
    return safe(root, p["paths"]["baseline"] + "/readbacks/" + identity)


def readback_answers(reader, rows):
    questions = reader.get("questions", [])
    if (not isinstance(questions, list) or not questions
            or any(not isinstance(q, dict) or not isinstance(q.get("id"), str) for q in questions)
            or len({q["id"] for q in questions}) != len(questions)
            or not isinstance(rows, list)
            or any(not isinstance(row, dict) or not isinstance(row.get("id"), str) for row in rows)
            or len(rows) != len(questions) or {row["id"] for row in rows} != {q["id"] for q in questions}):
        raise KitError("Account for every frozen question exactly once, including ambiguous answers")
    return rows


def readback_spec_text(text, case_insensitive=False):
    """Use the same source-link-free text at freeze and evidence binding."""
    return re.sub(r"^Baseline:.*\n?", "", text, flags=re.M | (re.I if case_insensitive else 0))


def readback_expand_premises(reader, rows):
    """Resolve explicit reader choices only from frozen text; never infer answers."""
    expanded = json.loads(dump(rows))
    for row in readback_answers(reader, expanded):
        if row.get("status") != "predicted": continue
        premises = row.get("premises", [])
        if not isinstance(premises, list): raise KitError("Prediction premises must be a list")
        resolved, selections = [], set()
        for premise in premises:
            if isinstance(premise, dict) and "scenario" in premise and "requirement" not in premise:
                raise KitError("A Scenario selector also needs its owning Requirement")
            if not isinstance(premise, dict) or "requirement" not in premise:
                resolved.append(premise)
                continue
            if (set(premise) not in ({"path", "requirement"}, {"path", "requirement", "scenario"})
                    or not all(isinstance(value, str) and value.strip() for value in premise.values())
                    or premise["path"] not in reader.get("specs", {})):
                raise KitError("Select an exact frozen path, Requirement identity and optional Scenario name")
            if dump(premise) in selections: raise KitError("Duplicate frozen premise selection")
            selections.add(dump(premise))
            path, text = premise["path"], reader["specs"][premise["path"]]
            matches = [record for record in spec_records(text, Path(path).parent.name) if record["id"] == premise["requirement"]]
            if len(matches) != 1 or not matches[0]["raw"].strip():
                raise KitError("Premise Requirement must identify exactly one frozen block")
            raw = matches[0]["raw"]
            if "scenario" not in premise:
                resolved.append({"path": path, "quote": raw})
                continue
            scenarios = list(re.finditer(r"(?ms)^#### Scenario:([^\n]+).*?(?=^#### Scenario:|^### |^## |\Z)", markdown_structure(raw, comments=True)))
            selected = [m for m in scenarios if raw[m.start(1):m.end(1)].strip() == premise["scenario"]]
            if len(selected) != 1: raise KitError("Premise Scenario must identify exactly one frozen block in its Requirement")
            resolved.extend({"path": path, "quote": quote} for quote in
                            (raw[:scenarios[0].start()], raw[selected[0].start():selected[0].end()]) if quote.strip())
        row["premises"] = resolved
    return expanded


def readback_source_questions(root, p):
    record = read_json(safe(root, ".ai/capability-coverage-review.json"), {})
    if not record: return []
    path = safe(root, record["document"])
    if (not path.is_file() or digest(path.read_bytes()) != record.get("sha256")
            or record.get("sources") != capability_sources(root, p)):
        raise KitError("Reconcile and record the current capability map before preparing readback questions")
    questions = []
    for capability in read_json(path)["capabilities"]:
        for case in capability.get("source_cases", []):
            identity = digest(dump([capability["id"], case["id"]]).encode())[:24]
            question = {"id": "source-" + identity, "stimulus": case["stimulus"]}
            if "outcome_fields" in case:
                question["outcome_fields"] = case["outcome_fields"]
            validate_readback_question(question)
            questions.append(question)
    if len({q["id"] for q in questions}) != len(questions): raise KitError("Source questions need unique capability/case identities")
    return sorted(questions, key=lambda q: q["id"])


def validate_readback_question(question):
    if (not isinstance(question, dict) or question.keys() - {"id", "stimulus", "outcome_fields"}
            or not all(isinstance(question.get(k), str) and question[k].strip() for k in ("id", "stimulus"))):
        raise KitError("Reader questions need an ID, a stimulus and optionally outcome_fields")
    if "outcome_fields" in question:
        fields = question["outcome_fields"]
        if (not isinstance(fields, list) or not fields
                or any(not isinstance(field, str) or not field.strip() for field in fields)
                or len(fields) != len(set(fields))):
            raise KitError(f"Question {question['id']}: outcome_fields must list distinct nonblank field names")


def check_readback_outcome_fields(question, outcome, label):
    """Validate only the examiner-declared observation envelope, never infer an answer."""
    if "outcome_fields" not in question:
        return
    prefix = f"Question {question['id']} {label}"
    if not isinstance(outcome, dict):
        raise KitError(f"{prefix} must be an object with the declared outcome_fields")
    fields = set(question["outcome_fields"])
    missing, extra = sorted(fields - outcome.keys()), sorted(outcome.keys() - fields)
    if missing or extra:
        raise KitError(f"{prefix}: missing fields {json.dumps(missing)}, extra fields {json.dumps(extra)}")


def readback_questions(root, p, document=None):
    """Copy literal recorded stimuli; emit no outcomes, anchors or coverage metadata."""
    questions = readback_source_questions(root, p)
    if document:
        extra = read_json(safe(root, document)).get("questions")
        if not isinstance(extra, list):
            raise KitError("Additional reader questions must be a list")
        for question in extra:
            validate_readback_question(question)
        questions += extra
    if not questions or len({q["id"] for q in questions}) != len(questions):
        raise KitError("Prepare nonempty questions with unique IDs; add actual Scenario stimuli explicitly")
    return {"questions": questions}


def readback_missing_questions(source_questions, questions):
    # Match constrained cases first. A legacy case can use any remaining copy of its stimulus.
    available = Counter((q["stimulus"], tuple(sorted(q.get("outcome_fields", [])))) for q in questions)
    missing = []
    legacy = Counter()
    for q in source_questions:
        stimulus = q["stimulus"]
        if "outcome_fields" not in q:
            legacy[stimulus] += 1
            continue
        key = stimulus, tuple(sorted(q["outcome_fields"]))
        if available[key]:
            available[key] -= 1
        else:
            missing.append(stimulus)
    remaining = Counter()
    for (stimulus, _), count in available.items():
        remaining[stimulus] += count
    return sorted(missing + list((legacy - remaining).elements()))


def readback_prediction_rows(reader, rows):
    questions = {q["id"]: q for q in reader["questions"]}
    for row in readback_answers(reader, rows):
        if row.get("status") == "ambiguous":
            if not isinstance(row.get("missing"), str) or not row["missing"].strip():
                raise KitError("Describe the missing deciding premise")
            continue
        quotes = row.get("premises", [])
        if row.get("status") != "predicted" or "expected" not in row or not isinstance(quotes, list) or not quotes:
            raise KitError("Prediction needs typed expected output and exact Spec-only premises")
        check_readback_outcome_fields(questions[row["id"]], row["expected"], "expected")
        if any(not isinstance(q, dict) or not isinstance(q.get("path"), str)
               or q["path"] not in reader.get("specs", {}) or not isinstance(q.get("quote"), str)
               or not q["quote"].strip() or q["quote"] not in reader["specs"][q["path"]] for q in quotes):
            raise KitError("Every prediction premise must occur in a frozen current Spec")


def readback_outcome_difference(expected, observed, path="$"):
    """Return the first mismatch between two typed JSON outcomes in stable path order."""
    if isinstance(expected, dict) and isinstance(observed, dict):
        missing = sorted(expected.keys() - observed.keys())
        extra = sorted(observed.keys() - expected.keys())
        if missing or extra:
            return f"{path}: missing fields {json.dumps(missing, ensure_ascii=False)}, extra fields {json.dumps(extra, ensure_ascii=False)}"
        for key in sorted(expected):
            child = f"{path}[{json.dumps(key, ensure_ascii=False)}]"
            difference = readback_outcome_difference(expected[key], observed[key], child)
            if difference:
                return difference
    elif isinstance(expected, list) and isinstance(observed, list):
        if len(expected) != len(observed):
            return f"{path}: expected {len(expected)} items, observed {len(observed)}"
        for index, (left, right) in enumerate(zip(expected, observed)):
            difference = readback_outcome_difference(left, right, f"{path}[{index}]")
            if difference:
                return difference
    elif dump(expected) != dump(observed):
        return f"{path}: expected {json.dumps(expected, ensure_ascii=False, sort_keys=True)}, observed {json.dumps(observed, ensure_ascii=False, sort_keys=True)}"
    return None


def readback_judgment_rows(root, reader, rows, prediction, check_sources=True):
    predicted = {row["id"]: row for row in prediction["answers"]}
    questions = {q["id"]: q for q in reader["questions"]}
    for row in readback_answers(reader, rows):
        if row.get("status") not in {"entailed", "ambiguous", "contradicted", "source-unknown"} or not isinstance(row.get("reason"), str) or not row["reason"].strip():
            raise KitError("Adjudicate textual entailment separately from source agreement, with a reason")
        evidence = row.get("evidence", [])
        if row["status"] != "source-unknown" and (not isinstance(evidence, list) or not evidence
                or any(not isinstance(anchor, dict) for anchor in evidence)
                or check_sources and not all(behavior_anchor(root, anchor) for anchor in evidence)):
            raise KitError("Judgments need actual source evidence")
        if "observed" in row:
            check_readback_outcome_fields(questions[row["id"]], row["observed"], "observed")
        before = predicted[row["id"]]
        if row["status"] != "entailed":
            continue
        if before.get("status") != "predicted":
            difference = "the frozen prediction is ambiguous"
        elif "observed" not in row:
            difference = "missing observed outcome"
        else:
            difference = readback_outcome_difference(before["expected"], row["observed"])
        if difference:
            raise KitError(f"Question {row['id']} cannot be adjudicated entailed: {difference}")


def readback_stage(root, directory, opened, reader, judge=False, check_sources=False):
    """Validate recorded evidence, not merely the presence of a reader's draft."""
    name = "judgment" if judge else "predictions"
    path = directory / (name + ".json")
    record = read_json(path)
    version = opened.get("schema_version")
    if (opened.get("id") != directory.name or version not in {1, 2}
            or not isinstance(record, dict) or record.get("schema_version") != version
            or any(not isinstance(record.get(k), str) or not record[k].strip() for k in ("reviewer", "recorded_at", "reader_sha256"))
            or record["reader_sha256"] != opened.get("reader_sha256")
            or digest((directory / "reader.json").read_bytes()) != opened.get("reader_sha256")):
        raise KitError(f"Invalid recorded {name} envelope or frozen reader binding; a draft is not a recorded stage")
    if version == 2:
        receipt = read_json(directory / (name + "-receipt.json"), {})
        expected = {"schema_version": 1, "id": opened["id"], "stage": name,
                    "open_sha256": digest((directory / "open.json").read_bytes()),
                    "reader_sha256": opened["reader_sha256"], "record_sha256": digest(path.read_bytes()),
                    "reviewer": record["reviewer"], "recorded_at": record["recorded_at"]}
        if receipt != expected:
            raise KitError(f"Missing or changed {name} receipt; preserve the original stage and open a new round")
    if not judge:
        if opened.get("mode") not in {"same-agent-separate-pass", "separate-context-attested"}:
            raise KitError("Invalid recorded readback mode")
        if opened["mode"] == "separate-context-attested" and record["reviewer"] == opened.get("examiner"):
            raise KitError("Separate-context readback needs a distinct actual reader identity")
        if "submitted_answers" in record and dump(readback_expand_premises(reader, record["submitted_answers"])) != dump(record.get("answers")):
            raise KitError("Recorded premise resolution differs from the reader's submitted selections")
        readback_prediction_rows(reader, record.get("answers"))
        return record
    prediction = readback_stage(root, directory, opened, reader)
    if record.get("predictions_sha256") != digest((directory / "predictions.json").read_bytes()):
        raise KitError("Judgment does not bind the recorded prediction")
    if version == 2 and record.get("prediction_receipt_sha256") != digest((directory / "predictions-receipt.json").read_bytes()):
        raise KitError("Judgment does not bind the prediction receipt")
    readback_judgment_rows(root, reader, record.get("answers"), prediction, check_sources)
    return record


def readback_allows_binding(status, identity):
    """Check round integrity before validating the selected question and its evidence."""
    return any(run["id"] == identity and run["allows_binding"] for run in status.get("runs", []))


def readback_response_contract(specs):
    """Describe the existing reader protocol using frozen Specs only; select no answers."""
    string = {"type": "string", "minLength": 1}
    premise_forms = [
        {"type": "object", "required": ["path", "quote"], "additionalProperties": False,
         "properties": {"path": string, "quote": string}},
        {"type": "object", "required": ["path", "requirement"], "additionalProperties": False,
         "properties": {"path": string, "requirement": string}},
        {"type": "object", "required": ["path", "requirement", "scenario"], "additionalProperties": False,
         "properties": {"path": string, "requirement": string, "scenario": string}},
    ]
    predicted = {"type": "object", "required": ["id", "status", "expected", "premises"], "additionalProperties": False,
                 "properties": {"id": string, "status": {"const": "predicted"},
                                "expected": {"type": ["null", "boolean", "number", "string", "array", "object"]},
                                "premises": {"type": "array", "minItems": 1, "items": {"oneOf": premise_forms}}}}
    ambiguous = {"type": "object", "required": ["id", "status", "missing"], "additionalProperties": False,
                 "properties": {"id": string, "status": {"const": "ambiguous"}, "missing": string}}
    catalog = []
    for path, text in sorted(specs.items()):
        records = spec_records(text, Path(path).parent.name)
        counts = Counter(item["id"] for item in records)
        for item in records:
            if counts[item["id"]] != 1 or item["section"] in {"REMOVED", "RENAMED"} or not item["raw"].strip(): continue
            names = [scenario["name"] for scenario in spec_scenarios(item["raw"])]
            unique_names = Counter(names)
            catalog.append({"path": path, "requirement": item["id"],
                            "scenarios": [name for name in names if unique_names[name] == 1]})
    return {"schema_version": 1,
            "task": "Predict each question's observable result from the frozen specs in this reader.json only. Do not inspect repository files or retrieve other context.",
            "draft_schema": {"type": "object", "required": ["answers"], "additionalProperties": False,
                             "properties": {"answers": {"type": "array", "minItems": 1, "items": {"oneOf": [predicted, ambiguous]}}}},
            "rules": [
                "Return one JSON object matching draft_schema, without Markdown fences or surrounding prose. Account for every questions[].id exactly once; do not rename, omit or duplicate IDs.",
                "For predicted, supply expected as the actual JSON value and preserve its type, fields and units. Null is an explicit expected value, not an unknown placeholder. Never stringify a Boolean, number, object or array to avoid deciding its type.",
                "Use ambiguous when the frozen Spec permits competing outcomes or lacks a deciding premise. Supply a nonblank missing string explaining the missing rule; omit expected and premises rather than guess an output.",
                "Each premise path must be an exact key in specs. An exact quote must be nonblank, unchanged text occurring in that frozen Spec; do not paraphrase or invent quotes.",
                "Choose all deciding premises yourself. Quote the complete selected Scenario, including multiline conditions, tables and outcomes, plus deciding clauses in its owning Requirement and any other deciding requirements. An output word alone is insufficient.",
                "Alternatively use path+requirement+scenario from selector_catalog. The recorder copies the owning declaration and entire selected Scenario from this frozen packet, preserving whitespace. Use path+requirement without scenario for the entire Requirement. Explicitly choose other deciding requirements when needed.",
                "Requirement identities and Scenario names must match exactly and resolve uniquely. Do not repeat the same selector, combine quote with a selector, or use scenario without its owning requirement. Literal quotes and selectors may be separate entries in the same premises list.",
                "The selector catalog is navigation across frozen Specs, not a question-to-premise mapping, recommended answer or entailment verdict. Nonunique and removed/renamed blocks are not offered as selectors; inspect the frozen text and retain ambiguity where necessary.",
                "Do not inspect source, tests, Baseline documents, evidence snapshots, opening manifests, source outcomes, judgments or earlier answers. Frozen Spec references do not authorize opening repository paths outside this packet.",
                "A matching output or accepted JSON does not establish textual entailment or source agreement. The later reviewer must independently adjudicate both; recording and selector expansion do not approve semantics.",
            ],
            "selector_catalog": catalog,
            "handoff": {"draft_filename": "prediction-draft.json", "reader_action":
                        "Write this draft only alongside reader.json when a working directory is supplied; otherwise return the JSON for the author to save. Do not write predictions.json, receipts or recording metadata, and do not run readback-predict.",
                        "author_action": "The author saves the draft to the readback-open prediction_draft path and runs baseline readback-predict using the actual reader identity, before source outcomes are revealed. Keep the reader's predictions unchanged."},
            "independence_limit": "This is a process boundary, not an OS sandbox. Source-observer metadata, reviewer/model names and separate-context-attested labels do not prove context isolation. If other context was already visible, report that limitation separately to the author; never fabricate an independence claim in the draft."}


def readback_contract_submission(reader, data):
    """Enforce only new readers' advertised draft shape; legacy stages keep their protocol."""
    if "response_contract" not in reader: return
    if not isinstance(data, dict) or set(data) != {"answers"}:
        raise KitError("Reader response contract requires only the answers array, without recording metadata")
    for row in readback_answers(reader, data["answers"]):
        fields = {"id", "status", "expected", "premises"} if row.get("status") == "predicted" else {"id", "status", "missing"}
        if row.get("status") not in {"predicted", "ambiguous"} or set(row) != fields:
            raise KitError("Reader response contract requires predicted(id,status,expected,premises) or ambiguous(id,status,missing); ambiguous answers must not carry guesses")
        if row["status"] == "predicted":
            try: json.dumps(row["expected"], allow_nan=False)
            except (ValueError, TypeError) as exc: raise KitError("Expected output must be a JSON value with finite numbers") from exc
            if not isinstance(row["premises"], list): raise KitError("Prediction premises must be a list")
            for premise in row["premises"]:
                if (not isinstance(premise, dict) or set(premise) not in
                        ({"path", "quote"}, {"path", "requirement"}, {"path", "requirement", "scenario"})):
                    raise KitError("Reader response contract requires an exact quote or a frozen Requirement/Scenario selector")


def readback_open(root, p, identity, document, reviewer, mode="same-agent-separate-pass", allow_partial=False):
    directory = readback_directory(root, p, identity)
    if directory.exists():
        raise KitError("Readback identity already exists; retain the frozen inputs and start a new round")
    data = read_json(safe(root, document))
    questions = data.get("questions")
    if not reviewer.strip() or not isinstance(questions, list) or not questions:
        raise KitError("Opening a readback needs an examiner and a nonempty question list")
    for question in questions:
        validate_readback_question(question)
    if len({q["id"] for q in questions}) != len(questions):
        raise KitError("Reader questions need unique IDs")
    if mode not in {"same-agent-separate-pass", "separate-context-attested"}:
        raise KitError("Declare the actual review mode; separate contexts are attested, not filesystem isolation")
    missing = readback_missing_questions(readback_source_questions(root, p), questions)
    if missing and not allow_partial:
        raise KitError("Unasked recorded source-case stimuli; use readback-questions to copy them exactly, or --allow-partial for a deliberately incomplete round")
    # Only new readers adopt case-insensitive declaration removal; existing frozen bytes remain authoritative.
    specs = {path: readback_spec_text(safe(root, path).read_text(encoding="utf-8"), True) for path in spec_hashes(root, p)}
    if not specs:
        raise KitError("Freeze actual current specifications before readback")
    for path, text in specs.items():
        for declaration in re.finditer(r"(?im)^Verification:[ \t]*([^\r\n]*)$", markdown_structure(text, comments=True)):
            if not re.match(r"(automated|manual|external)\b", declaration.group(1), re.I):
                raise KitError(f"{path}: use automated, manual or external Verification before freezing readback")
    reader = {"schema_version": 1, "questions": questions, "specs": specs,
              "response_contract": readback_response_contract(specs)}
    if any("outcome_fields" in q for q in questions):
        reader["response_contract"]["rules"].append(
            "When a question declares outcome_fields, use exactly those top-level keys in expected. "
            "Derive their values from the frozen Specs. If a deciding premise is missing, answer ambiguous.")
    record = {"schema_version": 2, "id": identity, "created_at": now(), "examiner": reviewer,
              "mode": mode, "specs": spec_hashes(root, p), "sources": capability_sources(root, p),
              "reader_sha256": digest(dump(reader).encode()), "partial_round": bool(missing), "unasked_source_stimuli": missing}
    base = directory.relative_to(root).as_posix()
    transact(root, {base + "/open.json": dump(record), base + "/reader.json": dump(reader),
                    ".ai/readback-active.json": dump({"id": identity})})
    return {"status": "PENDING", "id": identity, "next": "Give only reader.json to the reader; write the answer draft to prediction-draft.json, then record it before revealing source outcomes.",
            "reader": base + "/reader.json", "prediction_draft": base + "/prediction-draft.json",
            "judgment_draft": base + "/judgment-draft.json"}


def readback_record(root, p, identity, document, reviewer, judge=False):
    directory = readback_directory(root, p, identity)
    opened = read_json(directory / "open.json")
    if opened.get("id") != identity or opened.get("schema_version") not in {1, 2}:
        raise KitError("Invalid frozen readback identity or schema")
    reader = read_json(directory / "reader.json")
    if digest((directory / "reader.json").read_bytes()) != opened["reader_sha256"]:
        raise KitError("Frozen reader input changed")
    if opened["specs"] != spec_hashes(root, p) or opened["sources"] != capability_sources(root, p):
        raise KitError("Source or Spec changed; preserve this round and open a new readback")
    name = "judgment.json" if judge else "predictions.json"
    if (directory / name).exists() or (directory / (name[:-5] + "-receipt.json")).exists():
        draft = "judgment-draft.json" if judge else "prediction-draft.json"
        raise KitError(f"A frozen readback stage cannot be overwritten. Use {draft} for reader/reviewer drafts; preserve an existing recorded stage.")
    if not reviewer.strip(): raise KitError("Identify the actual reader/reviewer")
    data = read_json(safe(root, document))
    if not isinstance(data, dict): raise KitError("Readback draft requires a JSON object with an answers array")
    rows = data.get("answers")
    readback_answers(reader, rows)
    previous = readback_stage(root, directory, opened, reader) if judge else None
    if opened["mode"] == "separate-context-attested" and not judge and reviewer == opened["examiner"]:
        raise KitError("Separate-context readback needs a distinct reader identity; identity alone does not prove isolation")
    submitted = rows
    if judge: readback_judgment_rows(root, reader, rows, previous)
    else:
        readback_contract_submission(reader, data)
        rows = readback_expand_premises(reader, rows)
        readback_prediction_rows(reader, rows)
    record = {"schema_version": opened["schema_version"], "reviewer": reviewer, "recorded_at": now(), "reader_sha256": opened["reader_sha256"], "answers": rows}
    if not judge and dump(rows) != dump(submitted): record["submitted_answers"] = submitted
    if judge: record["predictions_sha256"] = digest((directory / "predictions.json").read_bytes())
    if judge and opened["schema_version"] == 2:
        record["prediction_receipt_sha256"] = digest((directory / "predictions-receipt.json").read_bytes())
    base = directory.relative_to(root).as_posix()
    writes = {base + "/" + name: dump(record)}
    if opened["schema_version"] == 2:
        stage = "judgment" if judge else "predictions"
        writes[base + "/" + stage + "-receipt.json"] = dump({"schema_version": 1, "id": opened["id"], "stage": stage,
            "open_sha256": digest((directory / "open.json").read_bytes()),
            "reader_sha256": opened["reader_sha256"], "record_sha256": digest(dump(record).encode()),
            "reviewer": reviewer, "recorded_at": record["recorded_at"]})
    transact(root, writes)
    return readback_status(root, p, identity)


def readback_status(root, p, identity=None):
    base = safe(root, p["paths"]["baseline"] + "/readbacks")
    active_id = identity or read_json(safe(root, ".ai/readback-active.json"), {}).get("id")
    directories = [readback_directory(root, p, identity)] if identity else sorted(path.parent for path in base.glob("*/open.json"))
    runs, findings = [], []
    for directory in directories:
        opened = read_json(directory / "open.json")
        prediction, judgment, invalid = {}, {}, None
        reader = read_json(directory / "reader.json")
        current = opened["specs"] == spec_hashes(root, p) and opened["sources"] == capability_sources(root, p)
        try:
            if (directory / "predictions.json").exists():
                prediction = readback_stage(root, directory, opened, reader)
            if (directory / "judgment.json").exists():
                judgment = readback_stage(root, directory, opened, reader, True, check_sources=current)
        except (KitError, KeyError, TypeError, ValueError) as exc:
            invalid = str(exc)
        state = "PASS"
        reason = "All frozen questions have source-agreeing, reviewer-adjudicated premises."
        allows_binding = False
        if invalid:
            state, reason = "PENDING", "Invalid recorded readback stage: " + invalid
        elif not current:
            state, reason = "PENDING", "Frozen source/Spec inputs are no longer current."
        elif (not judgment or not prediction or judgment.get("predictions_sha256") != digest((directory / "predictions.json").read_bytes())
              or opened["reader_sha256"] != digest((directory / "reader.json").read_bytes())):
            state, reason = "PENDING", "Freeze predictions before recording complete source/textual adjudication."
        elif any(row["status"] == "contradicted" for row in judgment["answers"]):
            state, reason = "FAIL", "A frozen prediction contradicts the source."
        else:
            allows_binding = True
            if any(row["status"] != "entailed" for row in judgment["answers"]):
                state, reason = "PENDING", "Some questions lack sufficient Spec premises or source evidence."
        runs.append({"id": directory.name, "status": state, "mode": opened.get("mode"), "reason": reason,
                     "questions": len(read_json(directory / "reader.json")["questions"]),
                     "prediction_frozen": bool(prediction), "adjudicated": bool(judgment), "allows_binding": allows_binding})
    active_runs = [run for run in runs if run["id"] == active_id]
    if not active_runs:
        findings.append({"status": "PENDING", "code": "readback-missing", "message": "Freeze a Spec-only reader round before declaring semantic usability."})
    else:
        reader = read_json(readback_directory(root, p, active_id) / "reader.json")
        opened = read_json(readback_directory(root, p, active_id) / "open.json")
        missing = list(opened.get("unasked_source_stimuli", []))
        try:
            current_missing = readback_missing_questions(readback_source_questions(root, p), reader["questions"])
            missing = sorted((Counter(missing) | Counter(current_missing)).elements())
        except (KitError, OSError, ValueError, TypeError, KeyError) as exc:
            findings.append({"status": "PENDING", "code": "readback-source-map-stale", "message": str(exc)})
        if missing:
            findings.append({"status": "PENDING", "code": "readback-unasked-source-cases", "stimuli": missing,
                             "message": "The active round must ask all recorded source-case stimuli, not only the author's favorable cases."})
        for run in active_runs:
            if run["status"] != "PASS":
                findings.append({"status": run["status"], "code": "readback-incomplete", "id": run["id"], "message": run["reason"]})
    return {"status": overall(findings, []), "active": active_id, "runs": runs, "findings": findings,
            "meaning": "Recorded order, input currency and reviewer adjudication; mode is attested, semantic truth and context isolation are not mechanically certified."}


def behavior_impact(root, p, changed, scan_sources=True):
    """Declared dependency closure, not a language-specific inferred call graph."""
    _, data = behavior_data(root, p)
    units = data.get("units", [])
    def matches(path):
        return bool(path) and any(under(path, name) for name in changed)
    affected = {u["id"] for u in units if any(matches(e.get("path")) for e in u.get("evidence", []))
                or any(matches(t.get("path")) for t in u.get("tests", []))
                or matches(u.get("spec_path"))}
    direct = sorted(affected)
    candidate_edges = discovery_scan(root, p)["edges"] if scan_sources else []
    source_affected = set(changed)
    while True:
        expanded_sources = source_affected | {edge["consumer"] for edge in candidate_edges if edge["producer"] in source_affected}
        if expanded_sources == source_affected: break
        source_affected = expanded_sources
    inferred_units = {u["id"] for u in units if any(e.get("path") in source_affected for e in u.get("evidence", []))} - affected
    affected |= inferred_units
    while True:
        expanded = affected | {u["id"] for u in units if set(u.get("depends_on", [])) & affected}
        if expanded == affected: break
        affected = expanded
    return {"direct": direct, "transitive": sorted(affected - set(direct)), "units": sorted(affected),
            "source_candidates": sorted(source_affected - set(changed)), "candidate_units": sorted(inferred_units),
            "candidate_edges": [edge for edge in candidate_edges if edge["producer"] in source_affected],
            "source_discovery": "scanned" if scan_sources else "NOT_ASSESSED: run impact or baseline discover explicitly",
            "requirements": sorted({u["requirement"] for u in units if u["id"] in affected and u.get("requirement")}),
            "meaning": "Declared behavior/source/test/spec dependency candidates; inspect callers and runtime configuration for missing edges."}


def behavior_anchor(root, entry):
    if not isinstance(entry, dict) or not all(isinstance(entry.get(k), str) and entry[k].strip() for k in ("path", "reference", "role", "explains")):
        return False
    path = safe(root, entry["path"])
    return path.is_file() and source_reference_valid(entry["reference"], entry["path"], path.read_bytes())


def assertion_code_mask(text, suffix):
    """Mark literal/comment positions without interpreting assertion semantics."""
    masked = list(text)
    offsets = [0]
    for line in text.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line))
    def hide(start, end):
        for index in range(start, end):
            if masked[index] not in "\r\n":
                masked[index] = " "
    if suffix == ".py":
        ignored = {tokenize.COMMENT, tokenize.STRING}
        ignored.update(getattr(tokenize, name, -1) for name in ("FSTRING_START", "FSTRING_MIDDLE", "FSTRING_END"))
        try:
            for token in tokenize.generate_tokens(io.StringIO(text).readline):
                if token.type in ignored:
                    hide(offsets[token.start[0] - 1] + token.start[1],
                         offsets[token.end[0] - 1] + token.end[1])
        except (tokenize.TokenError, IndentationError, SyntaxError):
            return None
    elif suffix == ".rs":
        # Rust raw strings, nested block comments and lifetimes need separate handling.
        position = 0
        while position < len(text):
            start = position
            if text.startswith("//", position):
                end = text.find("\n", position)
                position = len(text) if end < 0 else end
            elif text.startswith("/*", position):
                position += 2
                depth = 1
                while position < len(text) and depth:
                    if text.startswith("/*", position):
                        depth += 1
                        position += 2
                    elif text.startswith("*/", position):
                        depth -= 1
                        position += 2
                    else:
                        position += 1
                if depth:
                    return None
            elif match := re.match(r'(?:br|cr|r)(#{0,255})"', text[position:]):
                end = text.find('"' + match.group(1), position + match.end())
                if end < 0:
                    return None
                position = end + 1 + len(match.group(1))
            elif text[position] == '"':
                match = re.match(r'"(?:\\.|[^"\\])*"', text[position:], re.S)
                if not match:
                    return None
                position += match.end()
            elif text[position] == "'" and (match := re.match(r"'(?:\\(?:u\{[0-9A-Fa-f_]+\}|x[0-9A-Fa-f]{2}|.)|[^'\\\r\n])'", text[position:])):
                position += match.end()
            else:
                position += 1
                continue
            hide(start, position)
    elif suffix in {".c", ".h", ".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx",
                    ".java", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts",
                    ".cs", ".go", ".kt", ".kts", ".swift", ".m", ".mm", ".scala", ".groovy", ".dart"}:
        pattern = r'''(?:u8|[uUL])?R"(?P<delimiter>[^ ()\\\t\r\n]{0,16})\(.*?\)(?P=delimiter)"|""".*?"""|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\x60(?:\\.|[^\x60\\])*\x60|//[^\n]*|/\*.*?\*/'''
        lexical, positions = text, None
        if suffix in {".c", ".h", ".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx"}:
            # C/C++ joins escaped physical lines before recognizing comments.
            positions, pieces, start = [], [], 0
            for splice in re.finditer(r"\\\r?\n", text):
                pieces.append(text[start:splice.start()])
                positions.extend(range(start, splice.start()))
                start = splice.end()
            pieces.append(text[start:])
            positions.extend(range(start, len(text)))
            lexical = "".join(pieces)
            # Numeric separators are code, not character-literal openers.
            pattern = (r'(?P<raw_start>(?:u8|[uUL])?R"(?P<raw_delimiter>[^ ()\\\t\r\n]{0,16})\()|'
                       r"(?P<number_literal>\b[0-9][A-Za-z0-9_]*(?:'[A-Za-z0-9_]+)+(?:\.[A-Za-z0-9_']*)?)|" + pattern)
        scanner, position = re.compile(pattern, re.S), 0
        while match := scanner.search(lexical, position):
            position = match.end()
            if positions is not None and match.group("raw_start") is not None:
                # Phase-2 splicing is reverted within a C++ raw literal. Find its
                # actual terminator in the physical source, then skip that whole span.
                start = positions[match.start()]
                body = positions[match.end() - 1] + 1
                terminator = ")" + match.group("raw_delimiter") + '"'
                end = text.find(terminator, body)
                if end < 0:
                    return None
                end += len(terminator)
                hide(start, end)
                position = bisect_left(positions, end)
                continue
            if positions is not None and match.group("number_literal") is not None:
                continue
            hide(positions[match.start()] if positions is not None else match.start(),
                 positions[match.end() - 1] + 1 if positions is not None else match.end())
    return "".join(masked)


