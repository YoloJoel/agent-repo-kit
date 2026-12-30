def behavior_assertion_valid(root, test):
    if not behavior_anchor(root, test) or test["role"] != "assertion" or Path(test["path"]).suffix.lower() not in TEST_SOURCE_SUFFIXES:
        return False
    if not all(isinstance(test.get(k), str) and test[k].strip() for k in ("input", "expected", "assertion", "detects")):
        return False
    content = safe(root, test["path"]).read_text(encoding="utf-8")
    ranges = re.findall(re.escape(test["path"]) + r":L(\d+)(?:-L?(\d+))?\b", test["reference"])
    covered = {line for a, b in ranges for line in range(int(a), int(b or a) + 1)}
    executable = assertion_code_mask(content, Path(test["path"]).suffix.lower())
    assertion = test["assertion"].strip()
    if executable is None or re.match(r"(#|//|/\*|\*)", assertion):
        return False
    # Require a complete assertion construct, not a substring of an assertion.
    # Python uses its actual parser; other languages retain bounded syntax recognition.
    if Path(test["path"]).suffix.lower() == ".py":
        try:
            tree = ast.parse(content)
            statements = [node for node in ast.walk(tree) if isinstance(node, ast.Assert)
                          or isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
                          and isinstance(node.value.func, ast.Attribute)
                          and re.fullmatch(r"assert[A-Z]\w*", node.value.func.attr)]
            # A context assertion includes its protected body: a header alone
            # cannot establish which operation was checked for an exception/log.
            statements += [node for node in ast.walk(tree) if isinstance(node, ast.With)
                           and any(isinstance(item.context_expr, ast.Call)
                                   and isinstance(item.context_expr.func, ast.Attribute)
                                   and item.context_expr.func.attr in {"assertRaises", "assertRaisesRegex", "assertWarns",
                                                                      "assertWarnsRegex", "assertLogs", "assertNoLogs"}
                                   for item in node.items)]
            # Bounded syntax only, not reachability or failure-propagation proof.
            statements += [node for node in ast.walk(tree) if isinstance(node, ast.If)
                           and isinstance(node.test, ast.Compare)
                           and any(branch and isinstance(branch[-1], ast.Raise) and branch[-1].exc is not None
                                   and not any(isinstance(part, (ast.Return, ast.Break, ast.Continue)) for part in branch[:-1])
                                   for branch in (node.body, node.orelse))]
            return any(ast.get_source_segment(content, node) == assertion
                       and set(range(node.lineno, node.end_lineno + 1)).issubset(covered)
                       for node in statements)
        except SyntaxError:
            return False
    recognized = re.match(r"^(?:(?:\w+\.)*(?:assert\w*|ASSERT_\w+|EXPECT_\w+|CHECK|REQUIRE)\s*!?\s*\(|assert\s+)", assertion)
    recognized = recognized or re.match(r"^assert\.(?:strictEqual|deepStrictEqual|equal|deepEqual|ok|throws|rejects)\s*\(", assertion)
    recognized = recognized or (re.match(r"^expect\s*\(", assertion) and re.search(r"\)\s*\.(?:not\.)?to\w+\s*\(", assertion))
    recognized = recognized or (Path(test["path"]).suffix == ".go" and re.match(r"^if\s+", assertion)
                                and re.search(r"\{\s*(?:panic|\w+\.(?:Fatalf?|Errorf?))\s*\(", assertion))
    if not recognized:
        return False
    offsets = [0] + [match.end() for match in re.finditer("\n", content)]
    for match in re.finditer(re.escape(assertion), content):
        first, last = bisect_right(offsets, match.start()), bisect_right(offsets, match.end() - 1)
        if (executable[match.start()].isspace() or not set(range(first, last + 1)).issubset(covered)
                or match.start() and re.match(r"[\w.$]", executable[match.start() - 1])):
            continue
        # A prefix such as EXPECT_EQ(value, or a substring of MY_EXPECT_EQ is not
        # the selected executable assertion. Ignore literal/comment delimiters.
        selected = executable[match.start():match.end()]
        stack, valid = [], True
        pairs = {")": "(", "]": "[", "}": "{"}
        for char in selected:
            if char in "([{": stack.append(char)
            elif char in pairs:
                if not stack or stack.pop() != pairs[char]:
                    valid = False
                    break
        if valid and not stack and ("(" in selected or selected.rstrip().endswith(";")):
            return True
    return False


def spec_scenarios(body):
    """Content identities bind both the selecting conditions and every outcome line."""
    return [{"name": body[match.start(1):match.end(1)].strip(), "sha256": digest(body[match.start():match.end()].strip().encode()),
             "body": body[match.start():match.end()].strip()}
            for match in re.finditer(r"(?ms)^#### Scenario:([^\n]+).*?(?=^#### Scenario:|^### |^## |\Z)", markdown_structure(body, comments=True))]


def acceptance_readback_findings(unit, body):
    """Compare the two declared observations for one stimulus. Neither observation is inferred here."""
    cases = unit.get("acceptance_cases")
    if not isinstance(cases, list) or not cases:
        yield "PENDING", "behavior-case-missing", "Derive a concrete case from the Spec alone, then compare it with the effective source path."
        return
    scoped_evidence = {e["reference"] for e in unit["evidence"] if e["role"] in {"branch", "effect"}}
    outcome_lines = {line.strip() for line, prose in zip(body.splitlines(), markdown_prose(body).splitlines())
                     if re.search(r"\b(?:SHALL|MUST)\b", prose, re.I)
                     or re.match(r"^\s*(?:[-*]\s+)?(?:\*\*|__)?(?:THEN(?=\b|__)|AND(?=\b|__)|则|那么|并且)", prose, re.I)}
    for index, case in enumerate(cases, 1):
        prefix = f"Acceptance case {index}: "
        if not isinstance(case, dict) or not isinstance(case.get("stimulus"), str) or not case["stimulus"].strip():
            yield "PENDING", "behavior-case-missing", prefix + "describe a concrete input and initial state."
            continue
        if case.get("status") in ("spec-ambiguous", "source-unknown"):
            yield "PENDING", "behavior-case-gap", prefix + case["status"] + " for " + case["stimulus"]
            continue
        if case.get("status") != "compared" or not {"expected", "source_outcome"}.issubset(case):
            yield "PENDING", "behavior-case-incomplete", prefix + "record the Spec prediction and source outcome for the same input."
            continue
        if json.dumps(case["expected"], sort_keys=True) != json.dumps(case["source_outcome"], sort_keys=True):
            yield "FAIL", "behavior-case-contradicted", prefix + "the Spec prediction and the source outcome disagree for " + case["stimulus"]
        quote = case.get("spec_quote")
        if not isinstance(quote, str) or not quote.strip() or quote.strip() not in outcome_lines:
            yield "PENDING", "behavior-case-spec-evidence", prefix + "cite the full outcome line from this requirement."
        premises = case.get("premises", [])
        if (not isinstance(premises, list) or not premises or quote not in premises
                or any(not isinstance(line, str) or not line.strip()
                       or not any(line.strip() in readback_spec_text(body, mode) for mode in (False, True)) for line in premises)):
            yield "PENDING", "behavior-case-premises", prefix + "retain the exact deciding Spec premises, including the outcome; equality alone is not entailment."
        if not isinstance(case.get("source_reference"), str) or case["source_reference"] not in scoped_evidence:
            yield "PENDING", "behavior-case-source-evidence", prefix + "cite the decisive branch/effect in the unit's source evidence."


def behavior_inventory_findings(root, p, data):
    """Check explicit evidence obligations. The reviewer supplies semantics; no semantic PASS is inferred."""
    data = behavior_expand(data)
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise KitError("Behavior inventory schema_version must be 1")
    if data.get("scope") not in {"whole", "limited"} or not isinstance(data.get("scope_reason"), str) or not data["scope_reason"].strip():
        raise KitError("Declare whole/limited behavior scope with a concrete rationale")
    if not isinstance(data.get("discovery"), dict) or not all(isinstance(data["discovery"].get(k), str) and data["discovery"][k].strip() for k in ("method", "source_first", "independence")):
        raise KitError("Describe actual source-first discovery separately from the generated spec outline")
    sources, units, surfaces = data.get("sources"), data.get("units"), data.get("surfaces")
    if not isinstance(sources, list) or not sources or not all(isinstance(x, str) and safe(root, x).is_file() for x in sources):
        raise KitError("Behavior inventory needs actual source/build/configuration inputs")
    if len(sources) != len(set(sources)):
        raise KitError("Duplicate inventory source")
    if not isinstance(units, list) or not units or not all(isinstance(u, dict) and isinstance(u.get("id"), str) and u["id"].strip() for u in units):
        raise KitError("Enumerate observable behavior units with stable IDs before writing specs")
    identities = [u["id"] for u in units]
    if len(identities) != len(set(identities)):
        raise KitError("Duplicate behavior ID")
    findings = []
    def add(code, message, identity=None, status="PENDING"):
        findings.append({"status": status, "code": code, "unit": identity, "message": message})
    if data["scope"] == "limited": add("behavior-limited", "Limited inventory cannot establish whole-repository behavior coverage")
    elif set(sources) != set(capability_sources(root, p)):
        add("behavior-source-scope", "Whole behavior inventory must reconcile every current production/build/config input")
    records = [{**r, "path": path.relative_to(root).as_posix()} for path in sorted(safe(root, p["paths"]["specs"]).rglob("*.md"))
               for r in spec_records(path.read_text(encoding="utf-8"), path.parent.name)]
    requirements = {r["id"]: r for r in records}
    legacy_surfaces = BEHAVIOR_SURFACES - {"operations", "observability", "build"}
    if not isinstance(surfaces, dict) or not legacy_surfaces.issubset(surfaces) or not set(surfaces).issubset(BEHAVIOR_SURFACES):
        raise KitError("Explicitly inspect supported behavior-surface applicability, including operations, observability and build")
    for missing_surface in sorted(BEHAVIOR_SURFACES - set(surfaces)):
        add("behavior-surface-unreviewed", f"Inspect {missing_surface} independently; old maps remain readable but do not establish whole-scope coverage")
    for name, surface in surfaces.items():
        if not isinstance(surface, dict) or surface.get("status") not in {"applicable", "not-applicable", "unknown"} or not str(surface.get("reason", "")).strip():
            raise KitError("Each cross-cutting surface needs applicability and source-based reasoning")
        evidence = surface.get("evidence", [])
        if not isinstance(evidence, list) or not evidence or not all(behavior_anchor(root, e) and e["path"] in sources for e in evidence):
            raise KitError("Surface applicability needs real in-scope source evidence")
        links = surface.get("units", [])
        if not isinstance(links, list) or not set(links).issubset(identities): raise KitError("Unknown behavior in surface map")
        if surface["status"] == "unknown" or surface["status"] == "applicable" and not links:
            add("behavior-surface-gap", f"Inspect or enumerate {name} behavior; directory coverage is insufficient")
    facts, mapped, quoted, readback_cache = {}, set(), {}, {}
    catalog = data.get("contract_catalog", {})
    aliases = {}
    if not isinstance(catalog, dict): raise KitError("contract_catalog must map canonical names to explicit aliases and conditions")
    for canonical, contract in catalog.items():
        if not isinstance(contract, dict) or not isinstance(contract.get("aliases", []), list) or not isinstance(contract.get("conditions", {}), dict):
            raise KitError("Contract catalog needs aliases and canonical condition mappings")
        for alias in [canonical, *contract.get("aliases", [])]:
            if not isinstance(alias, str) or not alias.strip() or alias in aliases: raise KitError("Contract aliases must be unique and nonempty")
            aliases[alias] = canonical
    for unit in units:
        identity = unit["id"]
        for key in ("capability", "trigger", "condition", "outcome", "owner"):
            if not isinstance(unit.get(key), str) or not unit[key].strip(): raise KitError(f"{identity}: describe {key}")
        if unit.get("confidence") not in {"verified", "inferred", "unknown", "defect"} or unit.get("disposition") not in {"current", "baseline", "gap"}:
            raise KitError("Separate verified/inferred/unknown/defect evidence from current/baseline/gap disposition")
        if not isinstance(unit.get("reason"), str) or not unit["reason"].strip(): raise KitError("Every preservation/exclusion/gap needs reasoning")
        dependencies = unit.get("depends_on", [])
        if not isinstance(dependencies, list) or not set(dependencies).issubset(identities) or identity in dependencies:
            raise KitError("Behavior dependencies must name other known behavior units")
        evidence = unit.get("evidence", [])
        if not isinstance(evidence, list) or not evidence or not all(behavior_anchor(root, e) and e["path"] in sources for e in evidence):
            raise KitError(f"{identity}: missing/invalid actual source anchors")
        if any(e["role"] not in {"entry", "branch", "call", "effect", "definition", "config-use"} for e in evidence):
            raise KitError("Source role must distinguish definition from executed branch/call/use/effect")
        roles = {e["role"] for e in evidence}
        if not roles & {"entry", "call", "config-use"} or not roles & {"branch", "effect"}:
            add("behavior-evidence-chain", "Trace trigger/caller/use through branch/effect; definitions and same-name symbols are insufficient", identity)
        dimensions = unit.get("dimensions", {})
        if not isinstance(dimensions, dict) or set(dimensions) != BEHAVIOR_DIMENSIONS:
            raise KitError(f"{identity}: explicitly assess all behavior dimensions")
        for name, detail in dimensions.items():
            if not isinstance(detail, dict) or detail.get("status") not in {"reviewed", "not-applicable", "unknown"} or not str(detail.get("reason", "")).strip():
                raise KitError("Each dimension needs reviewed/not-applicable/unknown and concrete reasoning")
            if detail["status"] == "unknown": add("behavior-dimension-gap", f"Unresolved {name} behavior", identity)
        requirement = unit.get("requirement")
        if unit["disposition"] == "current":
            if unit["confidence"] != "verified": add("behavior-unverified-promise", "Inferred/unknown/defect observations cannot become current normative promises", identity, "FAIL")
            if requirement not in requirements:
                add("behavior-spec-gap", "Current unit needs an existing authoritative requirement", identity)
            else:
                spec = requirements[requirement]
                mapped.add(requirement)
                quote = unit.get("normative_quote", "")
                if unit.get("spec_path") != spec["path"] or not isinstance(quote, str) or not quote.strip() or quote not in spec["body"]:
                    add("behavior-claim-drift", "Bind the actual normative clause, not merely a requirement ID", identity)
                else: quoted.setdefault(requirement, []).append(quote)
                for status, code, message in acceptance_readback_findings(unit, spec["raw"]):
                    add(code, message, identity, status)
                for case in unit.get("acceptance_cases", []):
                    provenance = case.get("readback") if isinstance(case, dict) else None
                    if provenance is None: continue
                    try:
                        round_id = provenance["id"]
                        if round_id not in readback_cache:
                            directory = readback_directory(root, p, round_id)
                            readback_cache[round_id] = (readback_status(root, p, round_id), directory,
                                                       read_json(directory / "reader.json"), read_json(directory / "predictions.json"),
                                                       read_json(directory / "judgment.json"))
                        state, directory, reader, predictions, judgment = readback_cache[round_id]
                        question = next(q for q in reader["questions"] if q["id"] == provenance["question"])
                        prediction = next(q for q in predictions["answers"] if q["id"] == provenance["question"])
                        answer = next(q for q in judgment["answers"] if q["id"] == provenance["question"])
                        frozen_lines = {line.strip() for premise in prediction["premises"] if premise["path"] == spec["path"]
                                        for line in premise["quote"].splitlines()}
                        bound_names = {s["name"] for s in case["scenarios"]}
                        bound_lines = {line.strip() for s in spec_scenarios(spec["raw"]) if s["name"] in bound_names
                                       for line in readback_spec_text(s["body"], "response_contract" in reader).splitlines()[1:] if line.strip()}
                        if (not readback_allows_binding(state, round_id) or provenance["judgment_sha256"] != digest((directory / "judgment.json").read_bytes())
                                or prediction["status"] != "predicted" or answer["status"] != "entailed"
                                or case["stimulus"] != question["stimulus"] or dump(case["expected"]) != dump(prediction["expected"])
                                or dump(case["source_outcome"]) != dump(answer["observed"])
                                or not bound_lines or not bound_lines.issubset(frozen_lines)
                                or case["source_reference"] not in {e["reference"] for e in answer["evidence"] if e["role"] in {"branch", "effect"}}):
                            add("behavior-readback-binding-stale", "Regenerate this binding from current frozen observations; do not edit copied answers", identity)
                    except (KitError, KeyError, TypeError, StopIteration) as exc:
                        add("behavior-readback-binding-invalid", "Unresolvable frozen readback binding: " + str(exc), identity)
        elif requirement:
            add("behavior-gap-promoted", "Baseline/gap observations must not masquerade as current promises", identity, "FAIL")
        if unit["disposition"] == "gap" or unit["confidence"] in {"inferred", "unknown"}:
            add("behavior-unresolved", unit["reason"], identity)
        challenge = unit.get("challenge", {})
        if not isinstance(challenge, dict) or not all(isinstance(challenge.get(k), str) and challenge[k].strip() for k in ("counterexample", "alternative", "reason")) or challenge.get("result") not in {"supported", "contradicted", "unknown"}:
            raise KitError("Each unit needs an attempted counterexample, competing explanation and actual disposition")
        if challenge["result"] != "supported":
            add("behavior-counterexample", "Counterexample/alternative is unresolved; do not close this behavior", identity,
                "FAIL" if challenge["result"] == "contradicted" and unit["disposition"] == "current" else "PENDING")
        contract_facts = unit.get("contract_facts", [])
        if not isinstance(contract_facts, list): raise KitError("contract_facts must be a list")
        for fact in contract_facts:
            if not isinstance(fact, dict) or not all(isinstance(fact.get(k), str) and fact[k].strip() for k in ("key", "condition")) or "value" not in fact:
                raise KitError("Canonical contract facts need key, effective condition and typed value")
            if unit["confidence"] == "verified" and unit["disposition"] in {"current", "baseline"}:
                canonical = aliases.get(fact["key"], fact["key"])
                condition = catalog.get(canonical, {}).get("conditions", {}).get(fact["condition"], fact["condition"])
                if not isinstance(condition, str) or not condition.strip(): raise KitError("Canonical conditions must be nonempty names")
                if catalog and fact["key"] not in aliases:
                    add("behavior-contract-unregistered", "Reconcile this shared fact with the canonical catalog: " + fact["key"], identity)
                key = (canonical, condition)
                value = json.dumps(fact["value"], sort_keys=True, ensure_ascii=False)
                if key in facts and facts[key][0] != value:
                    add("behavior-contract-conflict", f"Conflicting {key} with {facts[key][1]}; reconcile actual applicability/contract", identity, "FAIL")
                else: facts[key] = (value, identity)
        verification = unit.get("verification", "unverified")
        if verification not in {"automated", "manual", "external", "unverified"}: raise KitError("Unknown assertion verification mode")
        tests = unit.get("tests", [])
        if not isinstance(tests, list): raise KitError("Assertion tests must be a list")
        if unit["disposition"] == "current":
            if requirement in requirements:
                declared = re.search(r"(?im)^Verification:\s*(automated|manual|external)\b", requirements[requirement]["body"])
                if declared and verification != declared.group(1).lower():
                    add("behavior-verification-conflict", "Assertion mode conflicts with authoritative Spec", identity, "FAIL")
            checks = {c["name"] for c in p["checks"] if c.get("required", True) and "delivery" in c.get("phases", ["ready", "delivery"])
                      and c.get("type", "command") == ("command" if verification == "automated" else verification)}
            if verification == "automated" and not tests:
                add("behavior-assertion-missing", "Automated claim needs an actual test assertion, input and expected outcome", identity)
            if verification == "unverified": add("behavior-verification-gap", "No actual verification method established", identity)
            if verification in {"manual", "external"} and (not str(unit.get("verification_reason", "")).strip() or not set(unit.get("checks", [])) or not set(unit["checks"]).issubset(checks)):
                add("behavior-manual-gap", "Manual/external claims need justified method and required evidence check; a mock limitation is not validation", identity)
            for test in tests:
                if not behavior_anchor(root, test) or not any(under(test["path"], prefix) for prefix in p["test_paths"]):
                    raise KitError("Assertion evidence needs valid actual test-source lines under mapped test roots")
                if Path(test["path"]).suffix.lower() not in TEST_SOURCE_SUFFIXES:
                    raise KitError("Assertion references cannot be README/fixture/coverage tables")
                if not all(isinstance(test.get(k), str) and test[k].strip() for k in ("input", "expected", "assertion", "detects")):
                    raise KitError("Describe actual test input/expected/assertion and why a wrong implementation would fail")
                if not behavior_assertion_valid(root,test):
                    add("behavior-test-comment", "Assertion must occur in the selected executable lines; an ID/comment is only navigation", identity)
                if not isinstance(test.get("checks"), list) or not test["checks"] or not set(test["checks"]).issubset(checks):
                    add("behavior-test-command", "Assertion needs actual required automated command mapping", identity)
    for identifier in sorted(set(requirements) - mapped):
        add("behavior-requirement-unmapped", f"Current requirement {identifier} lacks a behavior/claim review")
        findings[-1]["path"] = requirements[identifier]["path"]
    for identifier in sorted(mapped):
        body = requirements[identifier]["body"]
        for match in re.finditer(r"(?im)^[^\n]*\b(?:SHALL|MUST)\b[^\n]*", markdown_prose(body)):
            clause = body[match.start():match.end()]
            if not any(clause.strip() in quote for quote in quoted.get(identifier, [])):
                add("behavior-clause-unmapped", f"{identifier}: normative clause lacks an actual behavior review: {clause.strip()}")
                findings[-1]["path"] = requirements[identifier]["path"]
        cases = [case for unit in units if unit.get("requirement") == identifier
                 and unit.get("disposition") == "current" for case in unit.get("acceptance_cases", [])
                 if isinstance(case, dict) and case.get("status") == "compared"]
        for scenario in spec_scenarios(requirements[identifier]["raw"]):
            bindings = [binding for case in cases for binding in case.get("scenarios", []) if isinstance(binding, dict)]
            if not any(binding.get("name") == scenario["name"] and binding.get("sha256") == scenario["sha256"] for binding in bindings):
                add("behavior-scenario-unmapped", f"{identifier}: review this complete Scenario's conditions/outcomes: {scenario['name']}")
                findings[-1]["path"] = requirements[identifier]["path"]
    return findings + source_clause_findings(data, linked_source_cases(root, p, data))


def behavior_inputs(root, p, data, document):
    paths = set(data["sources"]) | {document, POLICY}
    paths.update(path.relative_to(root).as_posix() for path in safe(root, p["paths"]["specs"]).rglob("*.md"))
    for unit in data["units"]:
        paths.update(test["path"] for test in unit.get("tests", []))
        for case in unit.get("acceptance_cases", []):
            provenance = case.get("readback") if isinstance(case, dict) else None
            if isinstance(provenance, dict) and isinstance(provenance.get("id"), str):
                try:
                    directory = readback_directory(root, p, provenance["id"]).relative_to(root).as_posix()
                except KitError:
                    continue  # Invalid provenance remains a finding; it cannot become a file input.
                paths.update(directory + "/" + name for name in ("open.json", "reader.json", "predictions.json", "judgment.json"))
    return {name: digest(safe(root, name).read_bytes()) if safe(root, name).is_file() else None for name in sorted(paths)}


def behavior_record(root, p, document, reviewer):
    if not reviewer.strip(): raise KitError("Identify the actual behavior reviewer")
    authored = read_json(safe(root, document))
    data = behavior_expand(authored)
    findings = behavior_inventory_findings(root, p, data)
    previous, _ = behavior_data(root, p)
    transitions = []
    old_units = previous.get("unit_states", {})
    for unit in data["units"]:
        prior = old_units.get(unit["id"])
        if prior and prior.get("verification") == "automated" and unit.get("verification") != "automated":
            transition = unit.get("verification_change", {})
            if not isinstance(transition, dict) or not all(isinstance(transition.get(k), str) and transition[k].strip() for k in ("reason", "alternatives", "remaining_gap", "reviewer")):
                raise KitError("Automated verification downgrade needs reason, attempted alternatives, remaining gap and actual reviewer")
            transitions.append({"id": unit["id"], "from": "automated", "to": unit.get("verification"), **transition})
    removed = sorted(set(old_units) - {u["id"] for u in data["units"]})
    if removed:
        dispositions = data.get("removed_units", {})
        if not isinstance(dispositions, dict) or any(not isinstance(dispositions.get(i), str) or not dispositions[i].strip() for i in removed):
            raise KitError("Removed behavior units need explicit dispositions; do not shrink the coverage denominator silently")
    record = {"schema_version": 1, "document": document, "reviewer": reviewer, "recorded_at": now(),
              "source_revision": (git(root, "rev-parse", "HEAD", optional=True) or b"").decode().strip() or None,
              "production_sources": capability_sources(root, p), "inputs": behavior_inputs(root, p, data, document),
              "unit_states": {u["id"]: {"verification": u.get("verification"), "disposition": u["disposition"]} for u in data["units"]},
              "unit_inputs": {u["id"]: {name: digest(safe(root, name).read_bytes()) if safe(root, name).is_file() else None
                                        for name in {e["path"] for e in u.get("evidence", []) + u.get("tests", [])} | {u.get("spec_path") or POLICY}} for u in data["units"]},
              "unit_sha256": {u["id"]: digest(dump(u).encode()) for u in data["units"]},
              "verification_changes": transitions, "previous_record": digest(dump(previous).encode()) if previous else None,
              "level": "declared-behavior-evidence-review"}
    if any("source_case_refs" in u for u in data["units"]):
        record["linked_source_cases"] = True
    snapshot = evidence_root(p) + "/behaviors/" + digest(dump(record).encode())
    writes = {".ai/behavior-review.json": dump(record), snapshot + "/record.json": dump(record), snapshot + "/inventory.json": dump(data)}
    if "evidence_catalog" in authored: writes[snapshot + "/authored-inventory.json"] = dump(authored)
    transact(root, writes)
    return behavior_status(root, p)


def behavior_status(root, p):
    try:
        record, data = behavior_data(root, p)
    except KitError as exc:
        return {"status": "FAIL", "findings": [{"status": "FAIL", "code": "behavior-evidence-invalid", "message": str(exc)}],
                "execution": "NOT_ASSESSED"}
    if not record or not data:
        return {"status": "PENDING", "findings": [{"status": "PENDING", "code": "behavior-inventory-missing", "message": "Discover behavior units from source, then map claims/branches/tests; a file/capability map is insufficient."}],
                "coverage": {"discovered_units": 0, "reviewed_units": 0, "ratio": None}, "execution": "NOT_ASSESSED"}
    changed = [name for name, expected in record["inputs"].items() if not safe(root, name).is_file() or digest(safe(root, name).read_bytes()) != expected]
    try:
        findings = behavior_inventory_findings(root, p, data)
    except KitError as exc:
        findings = [{"status": "PENDING" if changed else "FAIL", "code": "behavior-evidence-invalid", "message": str(exc)}]
    if changed or record["production_sources"] != capability_sources(root, p):
        findings.append({"status": "PENDING", "code": "behavior-evidence-stale", "changed": changed,
                         "message": "Source/spec/test/policy/inventory changed or production files added/removed; re-open affected evidence before recording again."})
    pending = {x.get("unit") for x in findings}
    total = len(data["units"])
    reviewed = sum(u["confidence"] in {"verified", "defect"} and u["disposition"] != "gap" and u["id"] not in pending for u in data["units"])
    stale_units = set()
    if changed or any(x["code"] == "behavior-evidence-stale" for x in findings):
        if not record.get("unit_inputs") or POLICY in changed:
            stale_units = {u["id"] for u in data["units"]}
        else:
            changed_sources = set(record["production_sources"]) ^ set(capability_sources(root, p))
            stale_units = set(behavior_impact(root, p, list(set(changed) | changed_sources))["units"])
            for unit in data["units"]:
                if record.get("unit_sha256", {}).get(unit["id"]) != digest(dump(unit).encode()): stale_units.add(unit["id"])
                if any(not safe(root, name).is_file() or digest(safe(root, name).read_bytes()) != expected
                       for name, expected in record["unit_inputs"].get(unit["id"], {}).items()): stale_units.add(unit["id"])
        reviewed = sum(u["confidence"] in {"verified", "defect"} and u["disposition"] != "gap" and u["id"] not in pending | stale_units for u in data["units"])
    return {"status": overall(findings, []), "findings": findings, "source_revision": record["source_revision"],
            "coverage": {"discovered_units": total, "reviewed_units": reviewed, "ratio": reviewed / total,
                         "current_units": sum(u["disposition"] == "current" for u in data["units"]),
                         "unresolved_units": sum(u["disposition"] == "gap" or u["confidence"] in {"unknown", "inferred"} for u in data["units"])},
            "stale_units": sorted(stale_units), "verification_changes": record.get("verification_changes", []), "execution": "NOT_ASSESSED",
            "meaning": "Coverage of the declared source-derived inventory only; neither complete behavior discovery, semantic certification nor executed assertion coverage. Review actual assertion quality and run native checks separately."}


def behavior_candidate_inputs(root, p, change, report):
    record, data = behavior_data(root, p)
    return {"fingerprint": fingerprint(root, p, change), "report_sha256": digest(safe(root, report).read_bytes()),
            "baseline_review_sha256": digest(dump(record).encode()),
            "baseline_inventory_sha256": digest(dump(data).encode())}


def behavior_candidate_record(root, p, change, report, reviewer):
    """A reviewed active delta may intentionally differ from the unarchived current spec."""
    directory, metadata = change_at(root, p, change)
    if not reviewer.strip() or change_is_archived(root, p, directory): raise KitError("Review an actual active change")
    audits = baseline_audit_status(root, p, report)
    if audits["status"] != "PASS": raise KitError("Candidate review requires a current closed two-pass source audit")
    data = read_json(safe(root, report))
    review = data.get("behavior_change", {})
    rows = review.get("units", [])
    record, inventory = behavior_data(root, p)
    if not record or not isinstance(rows, list) or not rows: raise KitError("Review affected and newly discovered units explicitly")
    affected = set(behavior_impact(root, p, metadata["scope"],
                                   scope_exclusions=metadata.get("scope_exclusions", ()))["units"])
    if any(not isinstance(row, dict) or not isinstance(row.get("id"), str) for row in rows): raise KitError("Candidate units need IDs")
    if len({row["id"] for row in rows}) != len(rows) or not affected.issubset({row["id"] for row in rows}):
        raise KitError("Candidate review must retain every affected/transitive behavior unit")
    source_scope = {name for name in capability_sources(root, p) if change_includes_path(metadata, name)}
    source_scope.update(e["path"] for u in inventory.get("units", []) if u["id"] in affected for e in u.get("evidence", []) if safe(root, e["path"]).is_file())
    source_scope.update(t["path"] for u in inventory.get("units", []) if u["id"] in affected for t in u.get("tests", []) if safe(root,t["path"]).is_file())
    if not source_scope.issubset(set(audits["reports"][0]["files"])): raise KitError("Candidate audit omits affected/new production sources")
    targets = review.get("targets", [])
    if not isinstance(targets, list) or not targets or not all(isinstance(path, str) and safe(root,path).is_file() and under(path, directory.relative_to(root).as_posix()) for path in targets):
        raise KitError("Candidate review needs actual native Change target artifacts")
    actual_targets = {path.relative_to(root).as_posix() for path in directory.glob('specs/**/*.md')}
    actual_targets.update((directory/name).relative_to(root).as_posix() for name in ('proposal.md','design.md','tasks.md') if (directory/name).is_file())
    if not actual_targets.issubset(set(targets)): raise KitError("Review ALL actual native proposal/design/tasks/delta targets, including newly added targets")
    required_artifacts = set(targets) | {record["document"]} | {u["spec_path"] for u in inventory.get("units", []) if u["id"] in affected and u.get("spec_path")}
    if not required_artifacts.issubset(set(audits["reports"][0]["artifacts"])): raise KitError("Audit actual targets, current affected specs and behavior inventory")
    if not str(review.get("contract_consistency", "")).strip(): raise KitError("Review current/target canonical contract differences explicitly")
    pending, evidence_sources = [], set()
    old_units={u["id"]:u for u in inventory.get("units",[])}
    deltas=[r for path in directory.glob('specs/**/*.md') for r in spec_records(path.read_text(encoding='utf-8'),path.parent.name)]
    for row in rows:
        if row.get("outcome") not in {"preserved", "intentional-change", "new", "removed", "unresolved"} or not all(isinstance(row.get(k),str) and row[k].strip() for k in ("reason", "counterexample", "assertion_review")):
            raise KitError("Candidate behavior needs preservation/target disposition, counterexample and actual assertion review")
        evidence = row.get("evidence", [])
        if not isinstance(evidence,list) or not evidence or not all(behavior_anchor(root,e) for e in evidence): raise KitError("Candidate units need actual effective-path anchors")
        roles={e["role"] for e in evidence}
        if row["outcome"]!="removed" and (not roles & {"entry","call","config-use"} or not roles & {"branch","effect"}): raise KitError("Candidate review needs actual entry/use and branch/effect evidence")
        evidence_sources.update(e["path"] for e in evidence)
        tests=row.get("tests",[])
        old=old_units.get(row["id"],{})
        if row["outcome"] in {"removed","intentional-change"} and old.get("requirement"):
            if not any(r["id"]==old["requirement"] and r["section"] in ({"REMOVED"} if row["outcome"]=="removed" else {"MODIFIED","REMOVED"}) for r in deltas):
                raise KitError("Removal/intentional change of a current promise needs its actual native delta")
        verification=row.get("verification",old.get("verification","automated"))
        if row["outcome"] == "unresolved":
            pending.append(row["id"])
            continue
        if row["outcome"] != "removed" and verification=="automated":
            if not isinstance(tests,list) or not tests or not all(behavior_assertion_valid(root,t) and any(under(t["path"],prefix) for prefix in p["test_paths"]) for t in tests):
                raise KitError("Candidate assertions need actual current test snippets, stimuli and expected outcomes")
            checks={c["name"] for c in p["checks"] if c.get("type","command")=="command" and c.get("required",True) and "delivery" in c.get("phases",["ready","delivery"])}
            if any(not isinstance(t.get("checks"),list) or not t["checks"] or not set(t["checks"]).issubset(checks) for t in tests): raise KitError("Map actual candidate assertions to required native delivery checks")
            if not {t["path"] for t in tests}.issubset(set(audits["reports"][0]["files"])): raise KitError("Audit actual candidate test sources in both passes")
        elif row["outcome"] != "removed" and verification in {"manual","external"}:
            checks={c["name"] for c in p["checks"] if c.get("type")==verification and c.get("required",True) and "delivery" in c.get("phases",["ready","delivery"])}
            if not str(row.get("verification_reason","")).strip() or not row.get("checks") or not set(row["checks"]).issubset(checks): raise KitError("Manual/external candidate review needs justified required delivery checks")
            evidence=row.get("verification_artifacts",[])
            if not isinstance(evidence,list) or not evidence or not set(evidence).issubset(set(audits["reports"][0]["artifacts"])): raise KitError("Audit actual manual/external procedure/evidence artifacts")
            if old.get("verification")=="automated":
                transition=row.get("verification_change",{})
                if not all(isinstance(transition.get(k),str) and transition[k].strip() for k in ("reason","alternatives","remaining_gap","reviewer")): raise KitError("Candidate verification downgrade needs actual reason, alternatives, remaining gap and reviewer")
        elif row["outcome"] != "removed": pending.append(row["id"])
    new_sources = (source_scope & set(capability_sources(root,p))) - set(record["production_sources"])
    if not new_sources.issubset(evidence_sources): raise KitError("Discover observable behavior in newly added sources")
    result = {"schema_version":1,"change":change,"report":report,"reviewer":reviewer,"pending_units":pending,
              "inputs":behavior_candidate_inputs(root,p,change,report),"recorded_at":now(),
              "meaning":"Declared candidate source/target/assertion review; actual delivery tests remain mandatory. Refresh current baseline after native synchronization/archive."}
    transact(root,{(directory/'behavior-review.json').relative_to(root).as_posix():dump(result)})
    return {"status":"PENDING" if pending else "PASS",**result}


def behavior_scope_findings(root, p, scope, change=None, scope_exclusions=()):
    record, data = behavior_data(root,p)
    if not record: return []  # Explicit upgrade/onboarding introduces this protocol; no implicit asset rewrite.
    status = behavior_status(root,p)
    affected = set(behavior_impact(root, p, scope, scope_exclusions=scope_exclusions)["units"])
    def matches(path): return in_scope(path, scope, scope_exclusions)
    production = capability_sources(root,p)
    changed_sources = {name for name in set(production)|set(record["production_sources"]) if production.get(name)!=record["production_sources"].get(name) and matches(name)}
    if change:
        directory,_=change_at(root,p,change)
        candidate=read_json(directory/'behavior-review.json',{})
        if candidate and safe(root,candidate["report"]).is_file() and not candidate.get("pending_units"):
            if candidate.get("inputs")==behavior_candidate_inputs(root,p,change,candidate["report"]) and baseline_audit_status(root,p,candidate["report"])["status"]=="PASS":
                return []
    findings = [item for item in status["findings"] if item.get("unit") in affected or item.get("path") and matches(item["path"]) or item["code"]=="behavior-evidence-invalid"]
    stale = [item for item in status["findings"] if item["code"] == "behavior-evidence-stale"]
    if changed_sources or affected and stale:
        findings.append({"status":"PENDING","code":"behavior-impact-stale","paths":sorted(changed_sources),
                         "message":"Review affected/new behavior from source. Refresh current baseline, or record a two-pass candidate target review before delivery; native archive owns current-spec synchronization."})
    return findings


def engineering_status(root, p):
    """Read-only readiness, not dependency installation or a successful build declaration."""
    inventory = inventory_files(root, p)
    stacks = {"C/C++": {".c", ".cpp", ".cc", ".cxx"}, "Java": {".java"}, "Python": {".py"}}
    ranges = []
    for name, suffixes in stacks.items():
        source = [path for path in inventory if Path(path).suffix.lower() in suffixes and not any(under(path, t) for t in p["test_paths"])]
        tests = [path for path in inventory if Path(path).suffix.lower() in suffixes and any(under(path, t) for t in p["test_paths"])]
        if source: ranges.append({"stack": name, "source_files": len(source), "test_source_files": len(tests), "test_roots": p["test_paths"]})
    commands = []
    for check in p["checks"]:
        argv = check.get("argv", [])
        executable = argv[0].replace("{python}", sys.executable) if argv else None
        location = shutil.which(executable) if executable else None
        if executable and ("/" in executable or "\\" in executable):
            cwd = root if check.get("cwd", ".") == "." else safe(root, check["cwd"])
            candidate = Path(executable) if Path(executable).is_absolute() else cwd / executable
            location = str(candidate) if candidate.is_file() and os.access(candidate, os.X_OK) else None
        commands.append({"name": check["name"], "type": check.get("type", "command"), "argv": argv,
                         "cwd": check.get("cwd", "."), "executable_available": bool(location),
                         "required": check.get("required", True), "execution": "NOT_RUN"})
    findings = [{"status": "PENDING", "code": "engineering-test-stack-gap", "message": f"No mapped executable test sources for {r['stack']}; inspect native/custom test roots and behavior needs"} for r in ranges if not r["test_source_files"]]
    findings += [{"status": "PENDING", "code": "engineering-command-unavailable", "message": c["name"]} for c in commands if c["type"] == "command" and not c["executable_available"]]
    if not commands: findings.append({"status": "PENDING", "code": "engineering-checks-missing", "message": "Confirm native commands; suggested commands are not verification"})
    return {"status": overall(findings, []), "ranges": ranges, "checks": commands, "findings": findings,
            "python": sys.version.split()[0], "platform": sys.platform, "execution": "NOT_RUN",
            "meaning": "Mapped source/test/tool readiness only. Redis/DB/network/native libraries, command semantics, build patches and actual execution need separate reproducible evidence."}


def openspec_applicable(root, p):
    return under(p["paths"]["specs"], "openspec") or safe(root, "openspec/config.yaml").exists()


def openspec_config_text(root, p, facts):
    """Generate the supported schema using JSON-quoted YAML scalars; no guessed product facts."""
    context = [f"Project: {root.name}"]
    for name in ("purpose", "stack", "boundaries", "constraints", "workflow", "precedence"):
        context.append(f"{name}: {facts.get(name, 'Not established; source review required.')}")
    context += [f"Current specifications: {p['paths']['specs']}", f"Engineering authority: {p['paths'].get('standard', 'docs/engineering-standard.md')}",
                "Source/Baseline are evidence. Current specifications state accepted observable behavior. Active deltas are proposed changes."]
    rules = {
        "proposal": ["Explain why, changed behavior, included/excluded scope, impact and compatibility; cite actual evidence and relevant decisions. Use the repository Change and its policy.artifact_rules with any development entry."],
        "specs": ["Preserve existing requirement IDs; state observable normative behavior with concrete normal/error/boundary scenarios.",
                  "Discover observable cross-module behavior before selecting spec boundaries; require effective source-path evidence, attempted counterexamples and actual assertion mappings. Unknowns/defects do not automatically become current promises.",
                  "Draft a concrete acceptance case from the spec alone. For existing behavior compare its predicted result with the reachable source branch for that same input. For proposed behavior use the approved target as the expected result.",
                  "Define the behavior in the current Spec or delta. Link stable Baseline contracts for provenance. Keep implementation and test line locations in Baseline or audit evidence."],
        "design": ["Document implementation for new dependencies, concurrency/data models and cross-module interfaces; preserve consequential decisions in ADRs."],
        "tasks": ["Include applicable characterization/regression/acceptance, actual verification evidence and native specification synchronization/archive; missing execution stays pending."]}
    lines = ["# Project configuration; source/content review is recorded separately.", "schema: spec-driven", "", "context: |"]
    for value in context:
        lines.extend("  " + line for line in value.splitlines())
    lines += ["", "rules:"]
    for kind, values in rules.items():
        lines.append("  " + kind + ":")
        lines.extend("    - " + json.dumps(value, ensure_ascii=False) for value in values)
    return "\n".join(lines) + "\n"


def openspec_sections(text):
    # A bounded content guard, not a general YAML parser. Native CLI validation is separate.
    lines = text.splitlines()
    keys = [(i, m.group(1)) for i, line in enumerate(lines) if (m := re.match(r"^([A-Za-z][\w-]*):", line))]
    result = {}
    for n, (start, key) in enumerate(keys):
        end = keys[n + 1][0] if n + 1 < len(keys) else len(lines)
        if key in result:
            raise KitError("Duplicate OpenSpec top-level key: " + key)
        result[key] = "\n".join(lines[start:end])
    return result


def openspec_config_findings(root, p):
    if not openspec_applicable(root, p):
        return []
    path = safe(root, "openspec/config.yaml")
    def issue(code, message):
        return {"status": "PENDING", "code": code, "path": "openspec/config.yaml", "message": message}
    if not path.is_file() or not path.read_bytes().strip():
        return [issue("openspec-config-missing", "Write project schema, context and artifact rules; an unavailable CLI does not exempt configuration content.")]
    text = path.read_text(encoding="utf-8")
    try:
        sections = openspec_sections(text)
    except KitError as exc:
        return [issue("openspec-config-content", str(exc))]
    missing = []
    for key in ("schema", "context", "rules"):
        value = sections.get(key, "").split(":", 1)[-1]
        content = "\n".join(line for line in value.splitlines() if line.strip() and not line.lstrip().startswith("#")).strip()
        if content in {"", "|", ">", "{}", "[]", "null", "~", "''", '\"\"'} or FILL in content or re.search(r"\{\{\w+\}\}|<project[-_]name>|YOUR_PROJECT", content):
            missing.append(key)
    if missing:
        return [issue("openspec-config-content", "Fill substantive project configuration: " + ", ".join(missing))]
    context_lines = sections["context"].split(":", 1)[-1].splitlines()
    substantive = [line.strip().strip("\"'") for line in context_lines
                   if line.strip() and line.strip() not in {"|", ">", "|-", ">-"} and not line.lstrip().startswith("#")]
    if substantive and all(re.match(r"(?i)^(?:language|framework|schema|locale|stack|technology|语言|框架|技术栈)\s*:", line) for line in substantive):
        return [issue("openspec-config-content", "Framework/language alone is not project context; explain actual project responsibility, boundaries and authority.")]
    findings = []
    if re.search(r"^schema:\s*['\"]?spec-driven['\"]?\s*(?:#.*)?$", sections.get("schema", ""), re.MULTILINE):
        for key in ("proposal", "specs", "design", "tasks"):
            if not re.search(r"(?m)^\s+" + key + r":\s*\n\s+-\s*\S", sections["rules"]):
                findings.append(issue("openspec-config-rules", "Review actual spec-driven artifact rules for " + key))
    record = read_json(safe(root, ".ai/openspec-review.json"), {})
    if not record:
        findings.append(issue("openspec-config-unreviewed", "Review configuration against current project facts/rules; record actual review, not merely CLI initialization."))
    elif any(not safe(root, name).is_file() or digest(safe(root, name).read_bytes()) != expected for name, expected in record.get("inputs", {}).items()):
        findings.append(issue("openspec-config-stale", "Configuration, project facts, authority or policy changed; reconcile and re-review."))
    return findings


def openspec_record(root, p, reviewer):
    if not openspec_applicable(root, p):
        raise KitError("No OpenSpec authority/configuration is established; preserve the existing mapped workflow")
    if not reviewer.strip():
        raise KitError("Name the actual configuration reviewer")
    issues = openspec_config_findings(root, p)
    blocking = [x for x in issues if x["code"] not in {"openspec-config-unreviewed", "openspec-config-stale"}]
    if blocking:
        raise KitError(blocking[0]["message"])
    entry = entry_status(root, p)
    if any(x["code"] != "project-entry-gaps" for x in entry["findings"]):
        raise KitError("Review current source-backed project facts before reviewing OpenSpec configuration")
    facts = read_json(safe(root, ".ai/project-entry.json"))
    paths = ["openspec/config.yaml", "AGENTS.md", ".ai/project-entry.json", POLICY, p["paths"].get("standard", "docs/engineering-standard.md"), *facts["source_evidence"]]
    record = {"reviewer": reviewer, "recorded_at": now(), "inputs": {name: digest(safe(root, name).read_bytes()) for name in paths},
              "level": "agent-declared-configuration-content-review", "native_validation": "NOT_ASSESSED",
              "meaning": "Actual Agent must check YAML syntax, schema compatibility, factual context and consistency with authority; bounded guards/hashes cannot certify those semantics."}
    transact(root, {".ai/openspec-review.json": dump(record)})
    return {"status": "PASS", **record}


def openspec_refresh(root, p):
    if not openspec_applicable(root, p):
        raise KitError("Preserve the established non-OpenSpec workflow; no OpenSpec configuration is applicable")
    path = safe(root, "openspec/config.yaml")
    owned = read_json(safe(root, ".ai/openspec-generated.json"), {})
    if path.exists() and path.read_bytes().strip() and digest(path.read_bytes()) != owned.get("sha256"):
        raise KitError("Existing native/human OpenSpec configuration preserved. Reconcile it in place, retaining schema/rules/comments, then use openspec record --reviewer; do not overwrite or ask a routine tooling-choice question.")
    facts = read_json(safe(root, ".ai/project-entry.json"))
    if not facts:
        raise KitError("Curate project-entry facts before configuration refresh")
    # Validate facts and their currency before writing configuration.
    if any(x["code"] != "project-entry-gaps" for x in entry_status(root, p)["findings"]):
        raise KitError("Refresh reviewed project-entry evidence first")
    text = openspec_config_text(root, p, facts)
    transact(root, {"openspec/config.yaml": text, ".ai/openspec-generated.json": dump({"sha256": digest(text.encode())})})
    return {"status": "PENDING", "path": "openspec/config.yaml", "meaning": "Configuration generated from project facts; inspect syntax/schema/context/rules against project authority, then openspec record --reviewer with the actual reviewer. Native validation is separate."}


def baseline_orphan_findings(root, p, scope=None):
    """Discover current contract files and referenced contracts independently of the registry."""
    base = p["paths"]["baseline"]
    registered = read_json(safe(root, base + "/knowledge.json"), {"documents": {}})["documents"]
    candidates, referenced = set(), set()
    for path in safe(root, base).rglob("*.md"):
        name = path.relative_to(root).as_posix()
        if under(name, base + "/raw") or under(name, evidence_root(p)) or path.name.lower() == "readme.md":
            continue
        text = safe(root, name).read_text(encoding="utf-8")
        front = re.match(r"\A---\s*\n(.*?)\n---", text.lstrip("\ufeff"), re.DOTALL)
        native_contract = bool(front and re.search(r"(?m)^kind:\s*['\"]?contract['\"]?\s*$", front.group(1)))
        if under(name, base + "/contracts") or native_contract or knowledge_sections_present(p, "contract", text):
            candidates.add(name)
    for spec in safe(root, p["paths"]["specs"]).rglob("*.md"):
        for value in re.findall(r"(?im)^(?:Baseline|Source):\s*`?([^\s`]+)", spec.read_text(encoding="utf-8")):
            value = re.sub(r":L\d+(?:-L\d+)?$", "", value.split("#", 1)[0])
            if under(value, base) and safe(root, value).is_file() and value.endswith(".md"):
                text = safe(root, value).read_text(encoding="utf-8")
                if under(value, base + "/contracts") or knowledge_sections_present(p, "contract", text):
                    candidates.add(value)
                    referenced.add(value)
    return [{"status": "FAIL" if name in referenced else "PENDING", "code": "baseline-contract-unregistered", "path": name,
             "message": "Current specification references an unregistered contract; register and source-audit it." if name in referenced else "Contract exists outside the declared knowledge registry; explain/register its scope before claiming whole coverage."}
            for name in sorted(candidates - set(registered)) if not scope or any(under(name, prefix) for prefix in scope)]


BASELINE_INDEX_START = "<!-- agent-repo-kit:baseline-index:start -->"
BASELINE_INDEX_END = "<!-- agent-repo-kit:baseline-index:end -->"


def baseline_index_text(root, p):
    documents = knowledge_status(root, p)["documents"]
    lines = [BASELINE_INDEX_START, "## Current source-backed knowledge", "", "Generated navigation from current declarations and file freshness. Static review is not business-test execution.", "", "| Document | Kind | State | Evidence freshness | Current requirements |", "| --- | --- | --- | --- | --- |"]
    for item in sorted(documents, key=lambda x: x["document"]):
        link = os.path.relpath(item["document"], p["paths"]["baseline"]).replace(os.sep, "/")
        lines.append(f"| [{Path(item['document']).name}](<{link}>) | {item['kind']} | {item['state']} | {item['freshness']} | {', '.join(item.get('promoted_to', [])) or '—'} |")
    if not documents:
        lines.append("| No knowledge registered | — | pending | — | — |")
    lines += ["", "Unregistered contract scope:"]
    lines += ["- `" + item["path"] + "`: " + item["status"] for item in baseline_orphan_findings(root, p)] or ["- None discovered by the bounded contract scan; semantic capability completeness still requires source review."]
    lines += ["", "Current specifications: `" + p["paths"]["specs"] + "`. Use baseline spec-status / coverage-status / audit-status and onboarding-status --record after final edits.", BASELINE_INDEX_END]
    return "\n".join(lines) + "\n"


def baseline_index_refresh(root, p):
    path = safe(root, p["paths"]["baseline"] + "/README.md")
    old = path.read_bytes().decode("utf-8") if path.is_file() else "# Baseline\n\n"
    scaffold = "# Baseline\n\n" + ("Existing repository: inventory is pending review. Use baseline-repo; inventory alone is not an approved baseline.\n" if p["mode"] == "existing" else "New repository: no historical system is asserted. Build specifications from real requirements.\n")
    if old == scaffold:
        old = "# Baseline\n\n"
    if old.count(BASELINE_INDEX_START) != old.count(BASELINE_INDEX_END) or old.count(BASELINE_INDEX_START) > 1:
        raise KitError("Malformed Baseline navigation markers; preserve/merge human content before refresh")
    content = baseline_index_text(root, p)
    if BASELINE_INDEX_START in old:
        updated = old[:old.index(BASELINE_INDEX_START)] + content.rstrip("\n") + old[old.index(BASELINE_INDEX_END) + len(BASELINE_INDEX_END):]
    else:
        updated = old + ("\n" if old and not old.endswith("\n") else "") + "\n" + content
    transact(root, {p["paths"]["baseline"] + "/README.md": updated})
    return {"status": "PASS", "meaning": "Navigation refreshed; no new semantic review/test execution asserted."}


def baseline_index_findings(root, p):
    path = safe(root, p["paths"]["baseline"] + "/README.md")
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    expected = baseline_index_text(root, p).strip()
    if text.count(BASELINE_INDEX_START) != 1 or text.count(BASELINE_INDEX_END) != 1 or expected not in text:
        return [{"status": "PENDING", "code": "baseline-index-stale", "message": "Refresh Baseline navigation against actual current/retired/stale and unregistered knowledge; preserve native prose."}]
    return []


def knowledge_inline_destinations(text):
    """Read inline destinations, balancing parentheses in bare paths."""
    opener = re.compile(r"\[[^\]\n]*\]\(\s*")
    angle = re.compile(r"<([^>\n]+)>")
    # A title ends at the first unescaped quote matching its opener.
    closing = re.compile(r"""(?:\s+(?:"(?:[^"\\\n]|\\[^\n])*"|'(?:[^'\\\n]|\\[^\n])*'))?\s*\)""")
    offset = 0
    while start := opener.search(text, offset):
        offset = first = start.end()
        if wrapped := angle.match(text, first):
            target, end = wrapped[1], wrapped.end()
        else:
            end, depth = first, 0
            while end < len(text) and not text[end].isspace():
                char = text[end]
                if char == "\\" and text[end + 1:end + 2] in {"(", ")", "\\"}:
                    end += 2
                    continue
                if char == "(":
                    depth += 1
                elif char == ")":
                    if depth == 0:
                        break
                    depth -= 1
                end += 1
            if depth or end == first:
                continue
            target = re.sub(r"\\([()\\])", r"\1", text[first:end])
        if suffix := closing.match(text, end):
            offset = suffix.end()
            yield target


def knowledge_link_findings(root, p):
    """Check current local Markdown destinations, not historical/raw evidence prose."""
    base = p["paths"]["baseline"]
    registered = read_json(safe(root, base + "/knowledge.json"), {"documents": {}})["documents"]
    obsolete = {name for name, record in registered.items() if record.get("state") == "obsolete"}
    documents = {path.relative_to(root).as_posix()
                 for prefix in (base, p["paths"]["specs"]) for path in safe(root, prefix).rglob("*.md")
                 if not under(path.relative_to(root).as_posix(), evidence_root(p))
                 and not under(path.relative_to(root).as_posix(), base + "/raw")}
    documents.update({"AGENTS.md", p["paths"].get("context", "docs/project-context.md")})
    findings = []
    for name in sorted(documents - obsolete):
        path = safe(root, name)
        if not path.is_file(): continue
        text = re.sub(r"<!--.*?-->|`[^`\n]*`", "", markdown_structure(path.read_text(encoding="utf-8")), flags=re.S)
        destinations = list(knowledge_inline_destinations(text))
        destinations += [a or b for a, b in re.findall(r"(?m)^\s*\[[^\]\n]+\]:\s*(?:<([^>\n]+)>|([^\s]+))", text)]
        for target in sorted(set(destinations)):
            if target.startswith("#") or re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:|^//", target):
                continue
            target = unquote(target.split("#", 1)[0].split("?", 1)[0])
            if not target: continue
            relative = os.path.normpath(str(PurePosixPath(name).parent / target)).replace(os.sep, "/")
            try:
                exists = safe(root, relative).exists()
            except KitError:
                exists = False
            if not exists:
                findings.append({"status": "PENDING", "code": "knowledge-broken-link", "path": name,
                                 "target": target, "message": "Current navigation/evidence points to a missing or unsafe local destination; preserve historical snapshots and repair the current reference."})
    return findings + behavior_view_findings(root, p, documents - obsolete)


def source_case_comparison(answer, recorded):
    """Compare a declared pair with a separate sample without interpreting prose as JSON."""
    if not {"expected", "source_outcome"}.issubset(answer):
        return "source-case-unanswered"
    expected, observed = answer["expected"], answer["source_outcome"]
    if dump(expected) != dump(observed):
        return "source-case-contradicted"
    if dump(observed) == dump(recorded):
        return None
    if ((isinstance(observed, str) and isinstance(recorded, (dict, list)))
            or (isinstance(recorded, str) and isinstance(observed, (dict, list)))):
        return "source-case-format-mismatch"
    return "source-case-contradicted"


def source_case_status(root, p, map_record, coverage, behaviors):
    """Reconcile declared source-side questions with independently recorded Spec readbacks."""
    findings = []
    if not map_record or any(f["code"] == "capability-map-stale" for f in coverage["findings"]):
        return {"status": "PENDING", "registered": None, "answered": None, "findings": [
            {"status": "PENDING", "code": "source-case-map-unavailable", "message": "Record a current source capability map to establish the question set."}]}
    capabilities = read_json(safe(root, map_record["document"]))["capabilities"]
    answers = {}
    pending_links = {(f["unit"], f["capability"], f["case"]) for f in behaviors["findings"]
                     if f["code"] == "behavior-spec-review-required"}
    unavailable = {"behavior-inventory-missing", "behavior-evidence-invalid", "behavior-evidence-stale"}
    if not any(f["code"] in unavailable for f in behaviors["findings"]):
        _, inventory = behavior_data(root, p)
        bodies = {(record["id"], path.relative_to(root).as_posix()): record["raw"]
                  for path in safe(root, p["paths"]["specs"]).rglob("*.md")
                  for record in spec_records(path.read_text(encoding="utf-8"), path.parent.name)}
        for unit in inventory["units"]:
            requirement = unit.get("requirement")
            body = bodies.get((requirement, unit.get("spec_path")))
            if not body or unit["disposition"] != "current" or unit["confidence"] != "verified":
                continue
            cases = unit.get("acceptance_cases")
            if not isinstance(cases, list):
                continue
            for case in cases:
                if not isinstance(case, dict) or not isinstance(case.get("stimulus"), str):
                    continue
                valid = not any(acceptance_readback_findings({**unit, "acceptance_cases": [case]}, body))
                answers.setdefault((requirement, case["stimulus"]), []).append((case, valid, unit["id"]))
    registered = answered = 0
    for capability in capabilities:
        if capability["kind"] != "business":
            continue
        cases = capability.get("source_cases", [])
        if not cases:
            findings.append({"status": "PENDING", "code": "source-case-sample-missing", "capability": capability["id"],
                             "message": "Capture representative observable inputs and outcomes from source for this business capability."})
        for case in cases:
            registered += 1
            matches = [answer for req in capability.get("requirements", []) for answer in answers.get((req, case["stimulus"]), [])]
            compared = [answer for answer, _, _ in matches if answer.get("status") == "compared"]
            differences = {source_case_comparison(answer, case["source_outcome"]) for answer in compared}
            if "source-case-contradicted" in differences:
                code = "source-case-contradicted"
            elif "source-case-format-mismatch" in differences:
                code = "source-case-format-mismatch"
            elif matches and all(valid and (unit_id, capability["id"], case["id"]) not in pending_links
                                 for _, valid, unit_id in matches):
                answered += 1
                continue
            else:
                code = "source-case-unanswered"
            message = ("Prose and structured observations need a common comparison format. Preserve the original "
                       "observations and obtain a fresh prediction for the same observable fields."
                       if code == "source-case-format-mismatch" else
                       "Compare this exact input using current authoritative Spec wording and the recorded source outcome.")
            findings.append({"status": "FAIL" if code == "source-case-contradicted" else "PENDING",
                             "code": code, "capability": capability["id"], "case": case["id"], "message": message})
    return {"status": overall(findings, []) if registered or findings else "NOT_APPLICABLE",
            "registered": registered, "answered": answered, "findings": findings,
            "meaning": "Declared static answers for the recorded source sample. Sampling independence, exhaustiveness and runtime behavior require separate evidence."}


def onboarding_inputs(root, p):
    paths = {POLICY, MANIFEST, "AGENTS.md", ".ai/project-entry.json", ".ai/project-entry-review.json", ".ai/capability-coverage-review.json", ".ai/openspec-review.json", "openspec/config.yaml", p["paths"]["baseline"] + "/README.md", p["paths"]["baseline"] + "/knowledge.json", p["paths"]["baseline"] + "/audits.json"}
    paths.add(GENERATION_TASKS)
    paths.update(capability_sources(root, p))
    coverage_recorded = read_json(safe(root, ".ai/capability-coverage-review.json"), {})
    if coverage_recorded:
        paths.add(coverage_recorded["document"])
    behavior_review, _ = behavior_data(root, p)
    paths.add(".ai/behavior-review.json")
    paths.update(behavior_review.get("inputs", {}))
    paths.update(read_json(safe(root, MANIFEST), {}).get("files", {}))
    paths.update([p["paths"].get("standard", "docs/engineering-standard.md"), p["paths"].get("context", "docs/project-context.md")])
    for review in (".ai/project-entry-review.json", ".ai/openspec-review.json"):
        paths.update(read_json(safe(root, review), {}).get("inputs", {}))
    paths.update(path.relative_to(root).as_posix() for path in safe(root, p["paths"]["specs"]).rglob("*.md"))
    for item in knowledge_status(root, p)["documents"]:
        paths.update([item["document"], *item["sources"]])
        if item.get("decision"): paths.add(item["decision"])
    for item in baseline_orphan_findings(root, p): paths.add(item["path"])
    ledger = read_json(safe(root, p["paths"]["baseline"] + "/audits.json"), {"reports": {}})
    for report, item in ledger["reports"].items():
        paths.add(report)
        paths.update(item.get("inputs", {}))
    for name in inventory_files(root, p):
        if any(under(name, prefix) for prefix in p["test_paths"]): paths.add(name)
    return {name: digest(safe(root, name).read_bytes()) for name in sorted(paths) if safe(root, name).is_file()}


def finish_onboarding(root, p, result, record, initial_inputs):
    inputs = onboarding_inputs(root, p)
    findings = result["findings"]
    if inputs != initial_inputs:
        findings.append({"status": "PENDING", "code": "onboarding-inputs-changed", "message": "Inputs changed during the final declaration check; inspect and rerun."})
    final = read_json(safe(root, ".ai/runtime/final-onboarding.json"), {})
    if not record and (not final or final.get("inputs") != inputs):
        findings.append({"status": "PENDING", "code": "onboarding-final-check-stale" if final else "onboarding-final-check-missing", "message": "Run onboarding-status --record after final configuration, navigation, source-audit registration and artifact edits. This rechecks structure/content declarations, not business execution."})
    result["status"] = overall(findings, [])
    if "completion" in result:
        result["completion"] = "PARTIAL" if findings else "COMPLETE_DECLARED"
    result["structure_rechecked"] = True
    result["behavior_verification"] = "NOT_ASSESSED"
    if record:
        snapshot = {"created_at": now(), "kit_version": VERSION, "inputs": inputs, "result": result,
                    "scope": "Final asset/configuration/specification/registry/navigation/source-audit declaration checks; no business tests or native CLI executed."}
        transact(root, {".ai/runtime/final-onboarding.json": dump(snapshot)})
    return result


def onboarding_status(root, p, record=False):
    initial_inputs = onboarding_inputs(root, p)
    entry = entry_status(root, p)
    configuration = openspec_config_findings(root, p)
    if p["mode"] == "new":
        findings = entry["findings"] + configuration + structure_findings(root, p)
        result = {"status": overall(findings, []), "entry": entry, "configuration_status": overall(configuration, []), "artifact_link_status": overall(knowledge_link_findings(root, p), []), "findings": findings, "baseline": "NOT_APPLICABLE", "meaning": "No legacy baseline asserted; initial goals/specs/implementation require their own delivery verification."}
        return finish_onboarding(root, p, result, record, initial_inputs)
    coverage = coverage_status(root, p)
    behaviors = behavior_status(root, p)
    specs = baseline_spec_status(root, p)
    current_reports = {}
    audits = baseline_audit_status(root, p, current_reports=current_reports)
    expected = {"AGENTS.md", p["paths"]["baseline"] + "/README.md"} | {path.relative_to(root).as_posix() for path in safe(root, p["paths"]["specs"]).glob("**/*.md")}
    if safe(root, ".ai/project-entry.json").is_file():
        expected.add(".ai/project-entry.json")
    if openspec_applicable(root, p):
        expected.add("openspec/config.yaml")
    expected.update(item["path"] for item in baseline_orphan_findings(root, p))
    for item in knowledge_status(root, p)["documents"]:
        if item["state"] != "obsolete":
            expected.add(item["document"])
            if item.get("decision"):
                expected.add(item["decision"])
    coverage_recorded = read_json(safe(root, ".ai/capability-coverage-review.json"), {})
    source_cases = source_case_status(root, p, coverage_recorded, coverage, behaviors)
    if coverage_recorded:
        expected.add(coverage_recorded["document"])
    behavior_review, _ = behavior_data(root, p)
    if behavior_review:
        expected.add(behavior_review["document"])
    audited, audited_sources, topics, findings = set(), set(), set(), []
    for item in audits["reports"]:
        report = current_reports.get(item["report"])
        if report is None:
            continue
        audited.update(item["artifacts"])
        audited_sources.update(item["files"])
        checks = report.get("quality_checks", [])
        if not isinstance(checks, list):
            continue
        for check in checks:
            if (isinstance(check, dict) and check.get("status") == "PASS"
                    and isinstance(check.get("topic"), str)
                    and isinstance(check.get("checked"), str) and check["checked"].strip()):
                topics.add(check["topic"])
    production = set(capability_sources(root, p))
    missing_sources = sorted(production - audited_sources)
    if missing_sources:
        findings.append({"status": "PENDING", "code": "onboarding-production-unaudited", "paths": missing_sources,
                         "message": "Current source-first and recheck audit reports must account for every production input, not only the selected artifacts."})
    missing = sorted(expected - audited)
    if missing:
        findings.append({"status": "PENDING", "code": "onboarding-artifacts-unaudited", "paths": missing, "message": "Source audit must include project entry, capability map, explanations and current specs, not a token subset."})
    required_topics = {"project-entry", "capability-coverage", "spec-self-containment"}
    if required_topics - topics:
        findings.append({"status": "PENDING", "code": "onboarding-quality-unreviewed", "topics": sorted(required_topics - topics), "message": "Explicitly review project-specific entry, major capability omissions and whether specs are independently usable without Baseline."})
    verification_records = current_spec_records(root, p)
    verification = requirement_test_findings(root, p, verification_records, current=True)
    verification_targets = [] if verification_records else [{"status": "PENDING", "code": "current-verification-no-targets",
        "message": "No active current requirements were evaluated; an empty mapping check is not PASS."}]
    artifact_links = knowledge_link_findings(root, p)
    overall_findings = entry["findings"] + configuration + baseline_orphan_findings(root, p) + baseline_index_findings(root, p) + structure_findings(root, p) + coverage["findings"] + behaviors["findings"] + specs["findings"] + audits["findings"] + findings + verification
    overall_findings.extend(verification_targets)
    overall_findings.extend(source_cases["findings"])
    discovery = discovery_status(root, p)
    overall_findings.extend(discovery["findings"])
    readback = readback_status(root, p)
    overall_findings.extend(readback["findings"])
    generation = generation_admission(root, p)
    if generation is not None and generation["status"] != "DRAFTS_COMPLETE":
        overall_findings.append({"status": "PENDING", "code": "onboarding-l2-incomplete",
                                 "message": generation["reason"] + " Global closure remains pending; inspect baseline behavior-tasks status."})
    overall_findings = list({dump(item): item for item in overall_findings}.values())
    result = {"status": overall(overall_findings, []), "completion": "COMPLETE_DECLARED" if not overall_findings else "PARTIAL", "source_cases": source_cases,
            "discovery": discovery, "readback": readback, "entry_status": entry["status"], "configuration_status": overall(configuration, []), "coverage": coverage, "behavior_review": behaviors, "specification_status": specs["specification_status"],
            "audit_status": audits["status"], "source_audit_coverage": {"production_files": len(production),
                "audited_files": len(production & audited_sources), "pending_files": len(missing_sources)}, "artifact_link_status": overall(artifact_links, []), "verification_mapping_status": overall(verification + verification_targets, []),
            "verification_requirement_count": len(verification_records), "findings": overall_findings,
            "execution": "Not assessed by this quality declaration; cite actual build/test/external runs separately. Compilation is not business testing.",
            "verification_gaps": {"missing_mapping_count": len(verification), "missing_mapping_by_spec": {path: sum(item.get("path") == path for item in verification) for path in sorted({item.get("path", "") for item in verification})}},
            "structure_rechecked": True, "behavior_verification": "NOT_ASSESSED",
            "meaning": "Current declared onboarding quality and coverage, not zero defects or runtime verification. init-report.json is a historical setup snapshot."}
    if generation is not None:
        result["generation"] = generation
    return finish_onboarding(root, p, result, record, initial_inputs)


def source_review_dependency_index(root, sources, preferred=()):
    """Conservative import/include navigation, including callers outside the selected capability."""
    edges, limitations, line_counts = [], [], {}
    def resolve(token, suffixes, consumer=None):
        targets = [path for path in sources if any(path == token + ext or path.endswith("/" + token + ext) for ext in suffixes)]
        if consumer:
            relative = str(PurePosixPath(consumer).parent / token)
            direct = [path for path in sources if any(path == relative + ext for ext in suffixes)]
            if direct: targets = direct
        return sorted(set(targets))
    def add(consumer, line, token, targets, kind, call_lines=()):
        targets = [path for path in targets if path != consumer]
        if not targets: return  # External imports are not an inferred local dependency.
        identity = "EDGE-" + digest(dump([consumer, line, token, kind, targets]).encode())[:20]
        edges.append({"id": identity, "consumer": consumer, "reference": f"{consumer}:L{line}", "module": token,
                      "kind": kind, "producer": targets[0] if len(targets) == 1 else None,
                      "candidate_producers": targets, "call_references": [f"{consumer}:L{n}" for n in sorted(set(call_lines))[:8]],
                      "unshown_call_count": max(0, len(set(call_lines)) - 8), "consumer_sha256": sources[consumer],
                      "producer_hashes": {path: sources[path] for path in targets}})
    preferred = set(preferred); scanned_bytes = 0
    for path, sha in sorted(sources.items(), key=lambda item: (item[0] not in preferred, item[0])):
        suffix = Path(path).suffix.lower()
        if path not in preferred and suffix not in {".py", ".java"} and _hazard_language_for_suffix(suffix) != "c_cpp":
            continue
        try:
            source = safe(root, path)
            size = source.stat().st_size
            if size > 1024 * 1024 or scanned_bytes + size > 24 * 1024 * 1024:
                limitations.append({"path": path, "reason": "Dependency scan byte budget; inspect this path separately."})
                continue
            content = source.read_bytes(); scanned_bytes += len(content)
            if digest(content) != sha or len(content) > 1024 * 1024 or b"\0" in content:
                raise ValueError("changed, oversized or binary source")
            raw = content.decode("utf-8")
            line_counts[path] = len(physical_source_lines(raw))
        except (OSError, UnicodeError, ValueError, KitError):
            limitations.append({"path": path, "reason": "Dependency clues unavailable (changed, oversized, unreadable or non-text input)."})
            continue
        if suffix == ".py":
            try: tree = ast.parse(raw)
            except SyntaxError:
                limitations.append({"path": path, "reason": "Dependency clues unavailable: Python parse failed."}); continue
            calls = [(n.lineno, ast.unparse(n.func)) for n in ast.walk(tree) if isinstance(n, ast.Call)]
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    items = [(a.name, a.asname or a.name, None) for a in node.names]
                elif isinstance(node, ast.ImportFrom):
                    prefix = node.module or ""
                    if node.level:
                        parent = PurePosixPath(path).parent
                        for _ in range(node.level - 1): parent = parent.parent
                        prefix = ".".join((*parent.parts, *(prefix.split(".") if prefix else [])))
                    items = [(prefix, a.asname or a.name, a.name) for a in node.names]
                else: continue
                for module, alias, member in items:
                    token = module.replace(".", "/")
                    targets = resolve(token, (".py", "/__init__.py")) if token else []
                    if member and member != "*":
                        member_targets = resolve((token + "/" if token else "") + member, (".py", "/__init__.py"))
                        if member_targets: targets = member_targets
                    lines = [number for number, name in calls if name == alias or name.startswith(alias + ".")]
                    add(path, node.lineno, module + ("." + member if member else ""), targets, "python-import-candidate", lines)
        elif suffix == ".java":
            for number, line in enumerate(physical_source_lines(assertion_code_mask(raw, suffix) or ""), 1):
                match = re.search(r"^\s*import\s+(?:static\s+)?([\w.]+)\s*;", line)
                if match:
                    parts = match.group(1).split("."); targets = resolve("/".join(parts), (".java",))
                    if not targets and len(parts) > 1: targets = resolve("/".join(parts[:-1]), (".java",))
                    add(path, number, match.group(1), targets, "java-import-candidate")
        elif _hazard_language_for_suffix(suffix) == "c_cpp":
            for number, line in enumerate(physical_source_lines(raw), 1):
                match = re.match(r'^\s*#\s*include\s+"([^"\n]+)"', line)
                if match: add(path, number, match.group(1), resolve(match.group(1), ("",), path), "c-include-candidate")
    return sorted(edges, key=lambda e: (e["consumer"], e["reference"], e["id"])), limitations, line_counts


def source_review_cue(cue, cases=()):
    line = int(cue["reference"].rsplit(":L", 1)[1]); linked = []
    for case in cases:
        if case.get("path") != cue["path"]: continue
        ranges = re.findall(re.escape(cue["path"]) + r":L(\d+)(?:-L?(\d+))?\b", case.get("reference", ""))
        if any(int(a) <= line <= int(b or a) for a, b in ranges):
            linked.append({"id": case["id"], "outcome_fields": case.get("outcome_fields", []),
                           "association": "anchor-overlap-only-not-semantic-proof"})
    expr = work_packet_text(cue["expression"], 160)
    return {"id": cue["id"], "path": cue["path"], "reference": cue["reference"], "line": line,
            "kind": cue["kind"], "owner": work_packet_text(cue.get("owner", ""), 160)["text"],
            "source_sha256": cue["source_sha256"], "expression": expr["text"], "expression_complete": expr["complete"],
            "expression_sha256": expr["sha256"], "linked_case_anchors": linked,
            "contrast_status": "REVIEW_REQUIRED" if linked else "NO_LINKED_CASE_ANCHOR"}


def source_review_plan(root, p, paths, cases=(), limit=64):
    """Independent clues are navigation, never a denominator of reachable behaviors."""
    production = capability_sources(root, p); owned = set(paths)
    edges, dependency_limits, lines = source_review_dependency_index(root, production, owned)
    relevant = [e for e in edges if e["consumer"] in owned or owned.intersection(e["candidate_producers"])]
    neighbors = sorted({path for e in relevant for path in [e["consumer"], *e["candidate_producers"]]} - owned)
    chosen = neighbors[:4]
    scan = discovery_scan(root, p, sorted(owned.union(chosen)))
    by_path = {path: [] for path in sorted(owned.union(chosen))}
    for cue in scan["candidates"] + scan["decision_hazards"]:
        by_path[cue["path"]].append(source_review_cue(cue, cases))
    for rows in by_path.values():
        rows.sort(key=lambda c: (c["kind"] in {"entry", "source-review"}, c["line"], c["id"]))
    cues = []
    for index in range(max((len(items) for items in by_path.values()), default=0)):
        for path in sorted(by_path):
            if index < len(by_path[path]): cues.append(by_path[path][index])
            if len(cues) == limit: break
        if len(cues) == limit: break
    counts = {path: len(rows) for path, rows in by_path.items()}
    shown = {path: sum(c["path"] == path for c in cues) for path in counts}
    limitations = scan["limitations"] + dependency_limits
    unavailable = sorted(set(by_path) - set(scan["sources"]))
    return {"cues": cues, "source_hashes": scan["sources"], "owned_source_paths": sorted(owned),
            "neighbor_sources": chosen, "unshown_neighbor_sources": neighbors[4:], "counts_by_path": counts,
            "unshown_by_path": {path: counts[path] - shown[path] for path in counts}, "unavailable_paths": unavailable,
            "line_counts": {path: lines.get(path, 0) for path in by_path}, "cross_source_edges": relevant[:64],
            "cross_source_edge_count": len(relevant), "unshown_edge_count": max(0, len(relevant) - 64),
            "limitations": limitations[:64], "limitation_count": len(limitations),
            "unshown_limitation_paths": sorted({item["path"] for item in limitations[64:]}),
            "dependency_scope": "Python imports, explicit Java imports, and quoted C/C++ includes only; other relationships and dynamic dispatch are not assessed.",
            "cross_source_review": "PENDING" if relevant or limitations else "NOT_ASSESSED",
            "semantic_completeness": "NOT_ASSESSED", "full_index": "ark baseline discover --source <path> --offset 0 --limit 64; use returned index_sha256 with --expected-index-sha256 for continuation",
            "instructions": "Inspect source context and follow each distinct reachable decision, nearest contrasting input/state, caller and downstream observable result. An anchor overlap or same capability does not prove the case covers either branch. Group equivalent clues; justify irrelevant or unreachable clues. Imports/includes are not verified calls. Unshown, ambiguous and unavailable paths remain unresolved; never infer semantic coverage from cues."}


def source_review_requests(plan):
    """Choose bounded contextual windows; favor downstream/caller evidence and unlinked decisions."""
    seen = set()
    candidates = sorted(plan["cues"], key=lambda c: (c["path"] not in plan["neighbor_sources"],
                        c["kind"] not in {"exception", "return", "condition-false", "condition-true"},
                        bool(c["linked_case_anchors"]), c["path"], c["line"]))
    for cue in candidates:
        if cue["kind"] in {"entry", "source-review"}: continue
        first, last = max(1, cue["line"] - 1), min(plan["line_counts"].get(cue["path"], 0), cue["line"] + 3)
        if last < first: continue
        key = (cue["path"], first, last)
        if key not in seen:
            seen.add(key)
            yield {"path": cue["path"], "reference": f"{cue['path']}:L{first}-L{last}", "origin": "source-decision/" + cue["kind"]}


def check_source_review_hashes(plan, hashes):
    for edge in plan["cross_source_edges"]:
        for path, sha in {edge["consumer"]: edge["consumer_sha256"], **edge["producer_hashes"]}.items():
            if path in plan["source_hashes"] and plan["source_hashes"][path] != sha:
                raise KitError("Source changed between dependency and clue scans; rerun before reviewing")
    for path, sha in plan["source_hashes"].items():
        if path in hashes and hashes[path] != sha:
            raise KitError("Source changed during packet assembly; rerun before reviewing source clues")


def source_review_order(requests, plan):
    authored = [r for r in requests if r.get("reference")]; discovered = list(source_review_requests(plan)); result = []
    # Alternate old evidence and independently selected context, so neither starves the other.
    for i in range(max(len(authored), len(discovered))):
        if i < len(discovered): result.append(discovered[i])
        if i < len(authored): result.append(authored[i])
    return result + [r for r in requests if not r.get("reference")]


def challenge_source_requests(requests, plan):
    """Give each required path an initial window before spending budget on repeats."""
    required = sorted(set(plan["owned_source_paths"]) | set(plan["neighbor_sources"]))
    ordered = source_review_order(requests, plan)
    first = []
    for path in required:
        match = next((r for r in ordered if r["path"] == path), None)
        first.append(match if match else {"path": path, "origin": "source-review-context"})
    return first + ordered


def challenge_packaging(plan, excerpts, hashes):
    """READY introduces the input, not semantic coverage; unresolved navigation stays pending."""
    required = sorted(set(plan["owned_source_paths"]) | set(plan["neighbor_sources"]))
    observed = {item["path"] for item in excerpts["excerpts"] if hashes.get(item["path"]) == item["sha256"]}
    missing = sorted(set(required) - observed)
    ambiguous = [edge["id"] for edge in plan["cross_source_edges"] if edge["producer"] is None]
    pending = bool(missing or ambiguous or plan["unshown_neighbor_sources"] or plan["unshown_edge_count"])
    return {"status": "PENDING" if pending else "READY", "required_source_paths": required,
            "excerpt_source_paths": sorted(observed), "missing_source_paths": missing,
            "ambiguous_edge_ids": ambiguous, "unshown_neighbor_sources": plan["unshown_neighbor_sources"],
            "unshown_edge_count": plan["unshown_edge_count"],
            "next_source_paths": sorted(set(missing) | set(plan["unshown_neighbor_sources"])),
            "meaning": "Packaging requires an exact current excerpt per identified source; it does not prove all decision paths or semantic coverage. Inspect omitted ranges or unresolved edges before completing review."}


def work_packet_text(value, limit=600):
    """Bound authored prose explicitly; never offer a shortened value as a replacement."""
    raw = (value if isinstance(value, str) else dump(value)).encode("utf-8")
    return {"text": raw[:limit].decode("utf-8", errors="ignore"), "complete": len(raw) <= limit,
            "bytes": len(raw), "sha256": digest(raw)}


def work_packet_excerpts(root, requests, hashes, max_bytes, max_excerpts):
    """Copy bounded, numbered source windows; report every omitted request and line range."""
    excerpts, omitted, used, seen, loaded = [], [], 0, set(), {}
    for request in requests:
        name, reference = request["path"], request.get("reference")
        key = (name, reference)
        if key in seen: continue
        seen.add(key)
        base = {"path": name, "reference": reference, "origin": request["origin"]}
        if hashes.get(name) is None:
            omitted.append({**base, "reason": "source-unavailable"})
            continue
        if len(excerpts) >= max_excerpts or used >= max_bytes:
            omitted.append({**base, "reason": "excerpt-budget"})
            continue
        if name not in loaded:
            path = safe(root, name)
            content = path.read_bytes() if path.is_file() else b""
            failure = None
            if digest(content) != hashes[name]: failure = "input-changed-during-packet"
            try:
                if b"\0" in content: raise ValueError("binary")
                lines = physical_source_lines(content.decode("utf-8"), keepends=True)
            except (UnicodeError, ValueError):
                lines, failure = [], failure or "non-text-source"
            loaded[name] = (len(content), lines, failure)
        file_bytes, lines, failure = loaded[name]
        if failure:
            omitted.append({**base, "reason": failure, "sha256": hashes[name]})
            continue
        if not lines:
            omitted.append({**base, "reason": "empty-source"})
            continue
        if reference:
            ranges = [(int(a), int(b or a)) for a, b in re.findall(
                r"(?<![\w./-])" + re.escape(name) + r":L(\d+)(?:-L?(\d+))?\b", html.unescape(reference))]
            if not ranges or any(not 1 <= first <= last <= len(lines) for first, last in ranges):
                omitted.append({**base, "reason": "invalid-or-stale-anchor"})
                continue
        else:
            ranges = [(1, len(lines))]
        for first, last in ranges:
            if len(excerpts) >= max_excerpts or used >= max_bytes:
                omitted.append({**base, "reason": "excerpt-budget", "lines": [first, last]})
                continue
            chosen, size = [], 0
            for line in lines[first - 1:min(last, first + 31)]:
                length = len(line.encode("utf-8"))
                if used + size + length > max_bytes: break
                chosen.append(line)
                size += length
            if not chosen:
                omitted.append({**base, "reason": "line-exceeds-remaining-byte-budget", "lines": [first, last]})
                continue
            end = first + len(chosen) - 1
            excerpts.append({**base, "sha256": hashes[name], "lines": [first, end],
                             "text": "".join(chosen), "bytes": size,
                             "anchor_check": "line-range-only" if reference else "unanchored-file-start",
                             "file_lines": len(lines), "file_bytes": file_bytes,
                             "unshown_file_lines": [[a, b] for a, b in ((1, first - 1), (end + 1, len(lines))) if a <= b]})
            used += size
            if end < last:
                omitted.append({**base, "reason": "window-or-byte-budget", "lines": [end + 1, last]})
    return {"excerpts": excerpts, "omitted": omitted, "source_bytes_shown": used,
            "max_source_bytes": max_bytes, "max_excerpts": max_excerpts, "max_lines_per_excerpt": 32,
            "meaning": "Exact source windows only. Unshown lines and dependencies must be inspected before conclusions; valid line numbers do not prove an old anchor's meaning is current."}


def work_packet_draft(document, capability, unit=None):
    """Offer missing authoring slots, never invented observations or a verified replacement."""
    template = {"id": None, "capability": capability, "owner": None, "trigger": None, "condition": None,
                "outcome": None, "confidence": "unknown", "disposition": "gap", "reason": None,
                "depends_on": [], "evidence": [], "dimensions": {name: {"status": "unknown", "reason": None}
                for name in sorted(BEHAVIOR_DIMENSIONS)}, "challenge": {"counterexample": None, "alternative": None,
                "result": "unknown", "reason": None}, "verification": "unverified", "tests": []}
    patch = {key: value for key, value in template.items() if unit is None or key not in unit}
    if unit is not None: patch["id"] = unit["id"]
    return {"document": document, "mode": "fill-missing-fields" if unit else "append-authored-unit",
            "unit_seed": patch, "missing_fields": sorted(key for key in template if not unit or key not in unit),
            "record_ready": False,
            "meaning": "Author concrete source observations in the existing inventory; preserve existing IDs, fields and human text. Nulls and empty evidence are incomplete prompts, not facts. Enrich dimensions/challenge/assertions before behavior-record; this packet records no review."}


