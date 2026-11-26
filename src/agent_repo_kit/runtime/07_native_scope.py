NATIVE_SCOPE_ACCEPTANCE = "consumer-scope.json"
NATIVE_DELIVERY = "native-delivery.json"
NATIVE_SCOPE_VERSION = 2


def native_scope_revision(root):
    raw = git(root, "rev-parse", "--verify", "HEAD^{commit}", optional=True)
    return raw.decode().strip() if raw else None


def needs_native_scope_acceptance(root, runtime_inputs, enrollment):
    return bool(runtime_inputs or enrollment or governance_source(root) != "local")


def native_scope_file(root, directory, name, ref):
    relative = (directory / name).relative_to(root).as_posix()
    path = safe(root, relative)
    raw = path.read_bytes() if path.is_file() else None
    return raw if not ref or git_file(root, ref, relative) == raw else None


def native_delivery_expected(root, directory, ref=None):
    relative = (directory / NATIVE_DELIVERY).relative_to(root).as_posix()
    receipt = git_file(root, ref, relative) is not None if ref else safe(root, relative).is_file()
    return receipt or native_verification_report(root, directory, ref).get("native_scope_version") == NATIVE_SCOPE_VERSION


def native_verification_report(root, directory, ref=None):
    relative = (directory / "verification.json").relative_to(root).as_posix()
    path = safe(root, relative)
    raw = git_file(root, ref, relative) if ref else path.read_bytes() if path.is_file() else None
    try:
        report = json.loads(raw) if raw else None
    except (ValueError, UnicodeError):
        return {}
    return report if isinstance(report, dict) else {}


def native_delivery_identity(report):
    return {**{key: report[key] for key in ("change", "run_id", "fingerprint")}, "source_ref": report.get("source_ref")}


def native_delivery_record(report, scope_binding):
    identity = native_delivery_identity({**report, "source_ref": report["scope_inputs"]["revision"]})
    return {"schema_version": 1, **identity, "scope_acceptance_sha256": scope_binding}


def native_scope_inputs(p, metadata, revision, proposal):
    policy = {"source_paths": p["source_paths"], "exclude": p.get("exclude", []),
              "paths": {key: p["paths"][key] for key in ("baseline", "changes", "templates", "evidence")
                        if key in p["paths"]}}
    return {"policy": policy, "revision": revision, "proposal_sha256": digest(proposal),
            "inferred_paths": metadata["scope_inferences"], "inference_sources": metadata["scope_inference_sources"]}


def resolve_native_scope(root, proposal, inputs, tip=None):
    if not isinstance(inputs, dict) or not proposal or inputs.get("proposal_sha256") != digest(proposal):
        return None
    policy, revision = inputs.get("policy"), inputs.get("revision")
    if (not isinstance(policy, dict) or not isinstance(policy.get("paths"), dict)
            or any(not isinstance(path, str) for path in policy["paths"].values())
            or any(not isinstance(policy.get(key), list) or any(not isinstance(path, str) for path in policy[key])
                   for key in ("source_paths", "exclude")) or "revision" not in inputs):
        return None
    if revision is not None and (not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", revision)
                                 or git(root, "merge-base", "--is-ancestor", revision, tip or "HEAD", optional=True) is None):
        return None
    scope = file_change_scope(root, policy, proposal.decode(), revision, details=True)
    if "inferred_paths" in inputs and inputs["inferred_paths"] != scope["scope_inferences"]:
        return None
    if "inference_sources" in inputs and inputs["inference_sources"] != scope["scope_inference_sources"]:
        return None
    return scope


def native_scope_acceptance(root, directory, proposal, ref=None, delivery=None):
    raw = native_scope_file(root, directory, NATIVE_SCOPE_ACCEPTANCE, ref)
    if not raw:
        return None, None
    try:
        report = json.loads(raw)
        owner = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", directory.name) if directory.parent.name == "archive" else directory.name
        if (not isinstance(report, dict) or report.get("schema_version") not in {1, NATIVE_SCOPE_VERSION}
                or report.get("change") != owner
                or report.get("phase") != "delivery" or report.get("status") != "PASS"
                or not re.fullmatch(r"[0-9]{8}T[0-9]{6}-[a-f0-9]{8}", str(report.get("run_id")))
                or not re.fullmatch(r"[0-9a-f]{64}", str(report.get("fingerprint")))):
            return None, None
        if delivery is not None and any(report[key] != delivery.get(key) for key in ("run_id", "fingerprint")):
            return None, None
        scope = resolve_native_scope(root, proposal, report.get("scope_inputs"), ref)
        binding = digest(raw)
        if report["schema_version"] == NATIVE_SCOPE_VERSION or native_delivery_expected(root, directory, ref):
            final = native_scope_file(root, directory, NATIVE_DELIVERY, ref)
            if not scope or not final:
                return None, None
            accepted = native_delivery_record(report, binding)
            attempted = native_verification_report(root, directory, ref).get("native_delivery_attempt")
            identity = native_delivery_identity(accepted)
            if json.loads(final) != accepted or attempted != identity:
                return None, None
    except (KitError, ValueError, TypeError, KeyError):
        return None, None
    return (scope, binding) if scope else (None, None)


def native_scope_legacy_claim(root, directory, change, ref):
    receipt = (directory / CONSUMER_RUNTIME_RECEIPT).relative_to(root).as_posix()
    runtime = runtime_receipt_record(git_file(root, ref, receipt)) if ref else {}
    if runtime:
        return runtime
    consumer = archived_consumer_receipt(root, directory, change)
    return {**consumer["delivery"], "scope": consumer["scope"], "change": change} if consumer else {}


def materialize_legacy_tree(root, revision, snapshot):
    entries = git(root, "ls-tree", "-r", "-z", revision)
    # Stream regular Git blobs without checkout filters or archived executables.
    with subprocess.Popen(["git", "-C", str(root), "cat-file", "--batch"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as reader:
        try:
            for entry in entries.split(b"\0"):
                if not entry:
                    continue
                header, name = entry.split(b"\t", 1)
                mode, _, opaque = header.split()
                if mode not in {b"100644", b"100755"}:
                    continue
                target = snapshot / repository_path(name.decode())
                reader.stdin.write(opaque + b"\n")
                reader.stdin.flush()
                object_id, kind, size = reader.stdout.readline().split()
                if object_id != opaque or kind != b"blob":
                    raise KitError("Historical fingerprint input is unavailable")
                size = int(size)
                content = reader.stdout.read(size)
                if len(content) != size or reader.stdout.read(1) != b"\n":
                    raise KitError("Incomplete historical fingerprint input")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)
        finally:
            reader.stdin.close()


@lru_cache(maxsize=8)
def prove_legacy_native_scope(root, revision, relative, proposal, expected):
    if git_file(root, revision, f"{relative}/proposal.md") != proposal:
        return None
    try:
        with tempfile.TemporaryDirectory(prefix="ark-legacy-evidence-") as temporary:
            snapshot = Path(temporary)
            materialize_legacy_tree(root, revision, snapshot)
            policy = policy_at(snapshot)
            # External roots are live machine-local inputs, not historical Git evidence.
            if read_json(safe(snapshot, ".ai/external-review.json"), {}).get("dependencies"):
                return None
            included, omitted, _, _ = proposal_scope_paths(root, policy, proposal.decode(), revision, legacy=True)
            scope = proposal_scope_metadata(policy, included, omitted)
            directory = safe(snapshot, relative)
            metadata = file_change_metadata(snapshot, policy, directory, recovered_scope=scope)
            actual = fingerprint(snapshot, policy, metadata["id"], legacy_context=(directory, metadata))
            return scope if actual == expected else None
    except (KitError, AttributeError, KeyError, OSError, TypeError, ValueError):
        return None


def legacy_delivery_source(root, ref, report, owner):
    source = report.get("source_ref")
    if (report.get("status") != "PASS" or report.get("phase") != "delivery" or report.get("change") != owner
            or not re.fullmatch(r"[0-9]{8}T[0-9]{6}-[a-f0-9]{8}", str(report.get("run_id")))
            or not re.fullmatch(r"[0-9a-f]{64}", str(report.get("fingerprint")))
            or not isinstance(source, str) or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", source)
            or git(root, "merge-base", "--is-ancestor", source, ref, optional=True) is None):
        return None
    return source


def legacy_report_scope(root, directory, proposal, ref, policy):
    report = native_verification_report(root, directory, ref)
    owner = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", directory.name)
    source = legacy_delivery_source(root, ref, report, owner)
    if (not source or report.get("schema_version") != 1
            or report.get("specification_state") != "proposed; native tool owns synchronization and archive"):
        return None
    active = policy["paths"]["changes"] + "/" + owner
    archive = directory.relative_to(root).as_posix()
    for revision, relative in ((source, active), (ref, archive)):
        scope = prove_legacy_native_scope(root, revision, relative, proposal, report["fingerprint"])
        if scope is not None:
            return scope
    return None


def legacy_native_scope(root, directory, proposal, ref, claim):
    policy = git_file(root, ref, POLICY) if ref else None
    if not policy or not proposal:
        return None
    policy, proposal = json.loads(policy), proposal.decode()
    included, omitted, contextual, _ = proposal_scope_paths(root, policy, proposal, None, legacy=True)
    scope = proposal_scope_metadata(policy, included, omitted)
    if "scope" not in claim:
        # For formats without a recorded scope, a possible bare path matters only
        # if admitting it could change membership after exclusions.
        roots = effective_scope_roots(scope["scope"], omitted)
        if all(effective_scope_roots(proposal_scope_metadata(policy, included | {path}, omitted)["scope"],
                                     omitted) == roots for path in contextual):
            return scope
        return legacy_report_scope(root, directory, proposal.encode(), ref, policy) if not claim else None
    recorded = claim["scope"]
    if not isinstance(recorded, dict) or not isinstance(recorded.get("scope"), list):
        return None
    expected = runtime_scope_identity(recorded)
    if runtime_scope_identity(scope) == expected:
        return scope
    report = native_verification_report(root, directory, ref)
    source = legacy_delivery_source(root, ref, report, claim.get("change"))
    if not source or any(report.get(key) != claim.get(key) for key in ("run_id", "fingerprint")):
        return None
    old_policy = git_file(root, source, POLICY)
    if not old_policy:
        return None
    old_policy = json.loads(old_policy)
    included, omitted, _, _ = proposal_scope_paths(root, old_policy, proposal, source, legacy=True)
    historical = proposal_scope_metadata(old_policy, included, omitted)
    return historical if runtime_scope_identity(historical) == expected else None


def archived_native_scope(root, directory, proposal, ref, claim):
    scope, binding = native_scope_acceptance(root, directory, proposal, ref,
                                              claim if "scope_acceptance_sha256" in claim else None)
    if (scope or "scope_acceptance_sha256" in claim or (directory / NATIVE_SCOPE_ACCEPTANCE).exists()
            or native_delivery_expected(root, directory, ref)):
        return scope, binding
    return legacy_native_scope(root, directory, proposal, ref, claim), None


def prepare_native_scope_acceptance(root, p, directory, metadata, result):
    proposal = (directory / "proposal.md").read_bytes()
    inputs = result.get("scope_inputs")
    scope = resolve_native_scope(root, proposal, inputs)
    expected = runtime_scope_identity(metadata)
    if (not scope or runtime_scope_identity(scope) != expected or inputs["revision"] != result.get("source_ref")
            or inputs != native_scope_inputs(p, metadata, inputs["revision"], proposal)):
        raise KitError("The verified native scope inputs no longer match; rerun delivery before archiving")
    record = {key: result[key] for key in ("schema_version", "change", "phase", "status", "run_id", "fingerprint", "scope_inputs")}
    record["schema_version"] = NATIVE_SCOPE_VERSION
    raw = dump(record)
    path = directory / NATIVE_SCOPE_ACCEPTANCE
    return digest(raw.encode()), None if path.is_file() and path.read_bytes() == raw.encode() else raw
