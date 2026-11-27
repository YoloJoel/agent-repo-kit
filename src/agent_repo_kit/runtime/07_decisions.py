DECISION_WRITER = "decision_writer"


def decision_paths(p):
    paths = p["paths"]
    baseline = paths["baseline"]
    return {role: repository_path(paths.get(key, f"{baseline}/{default}")).as_posix()
            for role, key, default in (("source", "questions", "questions.json"),
                                       ("summary", "decision_view", "questions.md"),
                                       ("details", "decision_details", "decision-details.md"))}


def decision_destinations(root, p, *, optional=False):
    roles = decision_paths(p)
    paths = tuple(roles.values())
    for index, path in enumerate(paths):
        if any(under(path, other) or under(other, path) for other in paths[index + 1:]):
            raise KitError(f"Decision source and views must be distinct files: {path}")
    policy_paths = p["paths"]
    protected = {".git", ".ai", ".github", "hack/ai", "AGENTS.md", "README.md", "CLAUDE.md",
                 "openspec/specs", "openspec/changes", "openspec/config.yaml", "docs/adr", "docs/decisions",
                 "docs/project-context.md", "docs/engineering-standard.md", *AGENT_DIRS.values()}
    protected.update(policy_paths[key] for key in ("specs", "changes", "adr", "templates", "context",
                                                   "standard", "evidence", "capability_index") if key in policy_paths)
    protected.update(policy_paths["baseline"] + "/" + name
                     for name in ("README.md", "knowledge.json", "coverage.json", "audits.json", "raw", "snapshots"))
    protected = {repository_path(path).as_posix() for path in protected}
    for role, relative in roles.items():
        if any(under(relative, path) or under(path, relative) for path in protected):
            if optional:
                return None
            raise KitError(f"Decision {role} targets a protected project asset: {relative}")
        path = safe(root, relative)
        if (path.exists() and (not path.is_file() or path.stat().st_nlink != 1)
                or any(parent.exists() and not parent.is_dir() for parent in path.parents)):
            raise KitError(f"Decision {role} needs a distinct regular file: {relative}")
    return roles


def decision_file_bytes(root, relative):
    target = safe(root, relative)
    if target.is_file():
        return target.read_bytes()
    if target.exists():
        raise KitError(f"Expected a decision file at {relative}")
    return None


def decision_bindings(roles, snapshot):
    return {role: {"path": path, "sha256": None if snapshot[path] is None else digest(snapshot[path])}
            for role, path in roles.items()}


def decision_unowned(path):
    return KitError(f"{path} has no Kit decision write authorization or uses a native file format. "
                    "Use the project's existing decision workflow, then read it with ark decision list. "
                    "For an existing Kit v1 ledger, inspect ark decision migrate.")


def kit_decision_ledger(raw):
    # Recognizing a format allows safe parsing, never grants mutation authority.
    if raw is None:
        return None
    try:
        ledger = document_policy_json(raw)
    except (KitError, ValueError, TypeError):
        return None
    if (not isinstance(ledger, dict) or set(ledger) != {"schema_version", "questions"}
            or type(ledger["schema_version"]) is not int or ledger["schema_version"] != 1
            or not isinstance(ledger["questions"], list)):
        return None
    seen = set()
    fields = {"id", "category", "question", "scope", "status", "history", "options", "recommendation", "owner",
              "outcome", "reviewer", "evidence"}
    for item in ledger["questions"]:
        if (not isinstance(item, dict) or item.keys() - fields or not isinstance(item.get("id"), str)
                or not re.fullmatch(r"[A-Z][A-Z0-9-]*", item["id"]) or item["id"] in seen
                or item.get("status") not in ("open", "resolved")
                or not isinstance(item.get("question"), str) or not item["question"].strip()
                or not isinstance(item.get("scope"), list) or not item["scope"]
                or not all(isinstance(path, str) and path for path in item["scope"])
                or not isinstance(item.get("options", []), list)
                or not all(isinstance(option, str) for option in item.get("options", []))
                or not isinstance(item.get("history", []), list)
                or not all(isinstance(event, dict) for event in item.get("history", []))):
            return None
        seen.add(item["id"])
    return ledger


def decision_listing(root, p):
    path = decision_paths(p)["source"]
    raw = decision_file_bytes(root, path)
    if raw is None:
        return {"status": "PENDING", "provider": "unavailable", "path": path,
                "meaning": "The mapped decision source is missing. Recover it through the project workflow."}
    ledger = kit_decision_ledger(raw) if path.endswith(".json") else None
    if ledger is not None:
        return {**ledger, "path": path}
    result = {"status": "PASS", "provider": "native-file", "path": path,
              "meaning": "Read-only project source. Use the native decision workflow for changes."}
    if path.endswith(".json"):
        try:
            result["data"] = json.loads(raw)
            return result
        except (ValueError, UnicodeError):
            pass
    try:
        result["content"] = raw.decode("utf-8")
    except UnicodeError:
        result["format"] = "opaque"
    return result


def decision_snapshot(root, p):
    selected = decision_paths(p)
    path = selected["source"]
    policy_raw = decision_file_bytes(root, POLICY)
    current = document_policy_json(policy_raw) if policy_raw is not None else None
    if not isinstance(current, dict) or decision_paths(current) != selected:
        raise KitError(f"Decision mappings changed while reading {path}; review the current policy before writing")
    roles = decision_destinations(root, current)
    snapshot = {relative: decision_file_bytes(root, relative) for relative in (*roles.values(), MANIFEST)}
    snapshot[POLICY] = policy_raw
    manifest = document_policy_json(snapshot[MANIFEST]) if snapshot[MANIFEST] is not None else None
    if (not isinstance(manifest, dict) or type(manifest.get("schema_version")) is not int or manifest["schema_version"] != 1
            or not isinstance(manifest.get("files"), dict) or "hack/ai/ark.py" not in manifest["files"]):
        raise decision_unowned(path)
    return roles, snapshot, manifest


def decision_manifest_record(origin, roles, snapshot):
    return {"origin": origin, "files": decision_bindings(roles, snapshot)}


def decision_checkout_matches(root, snapshot, bindings):
    """Prove an exact EOL conversion of an authorized blob using committed attributes."""
    if any(snapshot[path] is None or not isinstance(sha, str) for path, sha in bindings.items()):
        return False
    attributes = {(parent / ".gitattributes").as_posix()
                  for path in bindings for parent in PurePosixPath(path).parents}
    paths = bindings.keys() | attributes
    revision = native_scope_revision(root)
    if not revision:
        return False
    try:
        committed = {}
        entries = git(root, "--literal-pathspecs", "ls-tree", "-r", "-z", revision, "--", *sorted(paths))
        for entry in entries.split(b"\0"):
            if entry:
                header, name = entry.split(b"\t", 1)
                mode, _, object_id = header.split()
                committed[os.fsdecode(name)] = (mode, object_id)
        with tempfile.TemporaryDirectory(prefix="ark-decision-checkout-") as temporary:
            index = StagedCheckoutTree(root, Path(temporary), paths)
            if committed != index.entries:
                return False
            attribute_bytes = {path: decision_file_bytes(root, path) for path in attributes}
            with index.read_inputs():
                for path, content in attribute_bytes.items():
                    mode, object_id = committed.get(path, (None, None))
                    if mode is None and content is None:
                        continue
                    if mode not in index.regular:
                        return False
                    raw = index.raw_blob(object_id)
                    if raw != content and (b"\r" in raw or raw.replace(b"\n", b"\r\n") != content
                                           or index.checkout_attributes(path).get(b"eol") != b"crlf"
                                           or index.checkout_bytes(path, object_id) != content):
                        return False
                for path, approved in bindings.items():
                    mode, object_id = committed.get(path, (None, None))
                    if mode not in index.regular or (mode == b"100755") != bool(safe(root, path).stat().st_mode & 0o111):
                        return False
                    blob = index.raw_blob(object_id)
                    if b"\r" in blob or b"\n" not in blob:
                        return False
                    crlf = blob.replace(b"\n", b"\r\n")
                    checkout = index.checkout_attributes(path)
                    pair = {b"crlf": (blob, crlf), b"lf": (crlf, blob)}.get(checkout.get(b"eol"))
                    if (checkout.get(b"text") == b"unset" or pair is None or digest(pair[0]) != approved
                            or pair[1] != snapshot[path]
                            or index.checkout_bytes(path, object_id) != snapshot[path]):
                        return False
        if native_scope_revision(root) != revision:
            return False
    except (KitError, LegacyFingerprintUnavailable, OSError, ValueError):
        return False
    snapshot.update(attribute_bytes)
    return True


def require_decision_writer(root, manifest, roles, snapshot):
    record = manifest.get(DECISION_WRITER)
    if not isinstance(record, dict) or record.get("origin") not in ("installation", "explicit-migration"):
        raise decision_unowned(roles["source"])
    bound = record.get("files")
    if not isinstance(bound, dict) or set(bound) != set(roles):
        raise decision_unowned(roles["source"])
    expected = decision_bindings(roles, snapshot)
    conversions = {}
    for role, binding in expected.items():
        actual = bound[role]
        if not isinstance(actual, dict) or set(actual) != {"path", "sha256"} or actual["path"] != binding["path"]:
            raise KitError(f"Decision {role} mapping no longer matches the installed write authorization: {binding['path']}")
        if actual != binding or role == "source" and binding["sha256"] is None:
            conversions[role] = actual
    if conversions and not decision_checkout_matches(root, snapshot, {binding["path"]: binding["sha256"]
                                                                        for binding in conversions.values()}):
        role, binding = next(iter(conversions.items()))
        raise KitError(f"Decision {role} changed or its reviewed bytes are unavailable: {binding['path']}. "
                       "Preserve the file and restore the authorized version before retrying.")
    return record["origin"]


def decision_migrate(root, p, confirmation=None):
    def migrate():
        roles, snapshot, manifest = decision_snapshot(root, p)
        source = roles["source"]
        ledger = kit_decision_ledger(snapshot[source]) if source.endswith(".json") else None
        if ledger is None:
            raise decision_unowned(source)
        bound = decision_bindings(roles, snapshot)
        token = digest(dump(bound).encode("utf-8"))
        if confirmation is not None and confirmation != token:
            raise KitError(f"Decision migration for {source} is stale; inspect ark decision migrate again")
        changed = False
        if DECISION_WRITER in manifest:
            require_decision_writer(root, manifest, roles, snapshot)
        else:
            views = {roles[role]: content.encode("utf-8") for role, content in render_decision_views(source, ledger).items()}
            conversions = {path: digest(content) for path, content in views.items()
                           if snapshot[path] is not None and snapshot[path] != content}
            if conversions and not decision_checkout_matches(root, snapshot, conversions):
                raise KitError(f"Preserve the existing views at {', '.join(conversions)}; "
                               "choose unused mapped paths before migration")
            if confirmation is not None:
                manifest[DECISION_WRITER] = decision_manifest_record("explicit-migration", roles, snapshot)
                transact(root, {MANIFEST: dump(manifest)}, expected=snapshot)
                changed = True
        return {"status": "PASS", "path": source, "files": bound, "confirmation": token, "changed": changed,
                "meaning": "Review these exact paths and byte digests before explicitly choosing the Kit writer."}

    if confirmation is None:
        return migrate()
    with lock(root):
        return migrate()


def render_decision_views(path, ledger):
    rows = ["# Questions and decisions", "", f"Generated from `{path}`; edit the ledger through explicit records, not this view.", "", "| ID | Category | Status | Question | Outcome |", "| --- | --- | --- | --- | --- |"]
    for item in ledger["questions"]:
        cells = [str(item.get(key, "")).replace('|', '\\|').replace('\n', ' ') for key in ("id", "category", "status", "question", "outcome")]
        rows.append("| " + " | ".join(cells) + " |")
    cards = ["# Decision details", "", f"Generated from `{path}`; this view is not a second status source.", ""]
    for item in ledger["questions"]:
        cards += ["## " + item['id'], item.get('question', ''), "", "Status: " + item.get('status', 'unknown'), "Owner: " + str(item.get('owner') or 'not assigned')]
        cards += ["- " + option for option in item.get('options', [])]
        cards += ["Recommendation: " + str(item.get('recommendation') or 'not established'), "Outcome: " + str(item.get('outcome') or 'unresolved'), ""]
    return {"summary": "\n".join(rows) + "\n", "details": "\n".join(cards)}


def decision_record(root, p, identity, category=None, question=None, scope=None, evidence=None, outcome=None,
                    reviewer=None, options=None, recommendation=None, owner=None):
    with lock(root):
        roles, snapshot, manifest = decision_snapshot(root, p)
        path = roles["source"]
        origin = require_decision_writer(root, manifest, roles, snapshot)
        ledger = kit_decision_ledger(snapshot[path]) if path.endswith(".json") else None
        if ledger is None:
            raise decision_unowned(path)
        if not re.fullmatch(r"[A-Z][A-Z0-9-]*", identity):
            raise KitError("Use an existing stable uppercase decision ID")
        existing = next((item for item in ledger["questions"] if item.get("id") == identity), None)
        if outcome is None:
            if existing or not question or not scope:
                raise KitError("A new question needs a unique ID, concrete question and scope")
            for relative in scope:
                if relative != ".": safe(root, relative)
            existing = {"id": identity, "category": category, "question": question, "scope": scope, "status": "open", "history": [], "options": options or [], "recommendation": recommendation, "owner": owner}
            ledger["questions"].append(existing)
        else:
            if not existing or not reviewer or not evidence:
                raise KitError("Resolve an existing item with an actual reviewer and evidence")
            for relative in evidence:
                if not safe(root, relative).is_file(): raise KitError(f"Decision evidence missing: {relative}")
            existing.setdefault("history", []).append({key: value for key, value in existing.items() if key != "history"})
            existing.update(status="resolved", outcome=outcome, reviewer=reviewer,
                            evidence={relative: digest(safe(root, relative).read_bytes()) for relative in evidence})
        writes = {path: dump(ledger)}
        if kit_decision_ledger(writes[path].encode("utf-8")) is None:
            raise KitError(f"Decision record does not conform to the Kit ledger format: {path}")
        writes.update({roles[role]: content for role, content in render_decision_views(path, ledger).items()})
        next_bytes = {relative: contents.encode("utf-8") for relative, contents in writes.items()}
        manifest[DECISION_WRITER] = decision_manifest_record(origin, roles, next_bytes)
        writes[MANIFEST] = dump(manifest)
        transact(root, writes, expected=snapshot)
        return {"status": "PASS", "id": identity, "state": existing["status"],
                "meaning": "Decision declaration recorded; not independent approval"}
