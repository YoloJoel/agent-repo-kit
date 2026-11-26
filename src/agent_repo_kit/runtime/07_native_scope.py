NATIVE_SCOPE_ACCEPTANCE = "consumer-scope.json"


def native_scope_revision(root):
    raw = git(root, "rev-parse", "--verify", "HEAD^{commit}", optional=True)
    return raw.decode().strip() if raw else None


def native_scope_inputs(p, revision, proposal):
    policy = {"source_paths": p["source_paths"], "exclude": p.get("exclude", []),
              "paths": {key: p["paths"][key] for key in ("baseline", "changes", "templates", "evidence")
                        if key in p["paths"]}}
    return {"policy": policy, "revision": revision, "proposal_sha256": digest(proposal)}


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
    return file_change_scope(root, policy, proposal.decode(), revision)


def native_scope_acceptance(root, directory, proposal, ref=None):
    path = safe(root, (directory / NATIVE_SCOPE_ACCEPTANCE).relative_to(root).as_posix())
    if not path.is_file():
        return None, None
    raw = path.read_bytes()
    if ref and git_file(root, ref, path.relative_to(root).as_posix()) != raw:
        return None, None
    try:
        report = json.loads(raw)
        owner = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", directory.name) if directory.parent.name == "archive" else directory.name
        if (not isinstance(report, dict) or report.get("schema_version") != 1 or report.get("change") != owner
                or report.get("phase") != "delivery" or report.get("status") != "PASS"
                or not re.fullmatch(r"[0-9]{8}T[0-9]{6}-[a-f0-9]{8}", str(report.get("run_id")))
                or not re.fullmatch(r"[0-9a-f]{64}", str(report.get("fingerprint")))):
            return None, None
        scope = resolve_native_scope(root, proposal, report.get("scope_inputs"), ref)
    except (KitError, ValueError, TypeError):
        return None, None
    return (scope, digest(raw)) if scope else (None, None)


def archived_native_scope(root, directory, proposal, ref):
    scope, binding = native_scope_acceptance(root, directory, proposal, ref)
    # Older records can still use their Proposal and policy. Without a
    # witnessed revision, context-only names cannot acquire scope from a tree.
    return scope or (file_change_scope_at(root, ref, proposal) if ref else None), binding


def prepare_native_scope_acceptance(root, p, directory, metadata, result):
    proposal = (directory / "proposal.md").read_bytes()
    inputs = result.get("scope_inputs")
    scope = resolve_native_scope(root, proposal, inputs)
    expected = runtime_scope_identity(metadata)
    if (not scope or runtime_scope_identity(scope) != expected or inputs["revision"] != result.get("source_ref")
            or inputs != native_scope_inputs(p, inputs["revision"], proposal)):
        raise KitError("The verified native scope inputs no longer match; rerun delivery before archiving")
    previous, binding = native_scope_acceptance(root, directory, proposal)
    if previous and runtime_scope_identity(previous) == expected:
        return binding, None
    record = {key: result[key] for key in ("schema_version", "change", "phase", "status", "run_id", "fingerprint", "scope_inputs")}
    raw = dump(record)
    return digest(raw.encode()), raw
