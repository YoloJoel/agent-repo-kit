from decimal import Decimal


NATIVE_SCOPE_ACCEPTANCE = "consumer-scope.json"
NATIVE_DELIVERY = "native-delivery.json"
NATIVE_SCOPE_VERSION = 2


def native_scope_revision(root):
    raw = git(root, "rev-parse", "--verify", "HEAD^{commit}", optional=True)
    return raw.decode().strip() if raw else None


def needs_native_scope_acceptance(root, runtime_inputs, enrollment):
    return bool(runtime_inputs or enrollment or governance_source(root) != "local")


def native_scope_file(root, directory, name, ref, *, committed=False):
    relative = (directory / name).relative_to(root).as_posix()
    if committed:
        return git_file(root, ref, relative) if ref else None
    path = safe(root, relative)
    raw = path.read_bytes() if path.is_file() else None
    return raw if not ref or git_file(root, ref, relative) == raw else None


def native_delivery_expected(root, directory, ref=None):
    relative = (directory / NATIVE_DELIVERY).relative_to(root).as_posix()
    receipt = git_file(root, ref, relative) is not None if ref else safe(root, relative).is_file()
    return receipt or native_verification_report(root, directory, ref).get("native_scope_version") == NATIVE_SCOPE_VERSION


def native_verification_report(root, directory, ref=None):
    relative = (directory / "verification.json").relative_to(root).as_posix()
    if ref:
        raw = git_file(root, ref, relative)
    else:
        path = safe(root, relative)
        raw = path.read_bytes() if path.is_file() else None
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


def native_scope_acceptance(root, directory, proposal, ref=None, delivery=None, *, committed=False):
    raw = native_scope_file(root, directory, NATIVE_SCOPE_ACCEPTANCE, ref, committed=committed)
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
            final = native_scope_file(root, directory, NATIVE_DELIVERY, ref, committed=committed)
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


class LegacyFingerprintUnavailable(Exception):
    """A tracked input cannot be read as independent historical evidence."""


class VersionedCheckoutTree:
    """Use Git's built-in checkout conversions with an isolated config and object view."""

    regular = {b"100644", b"100755"}

    def __init__(self, root, temporary):
        self.git_root = temporary / "conversion"
        self.git_root.mkdir()
        self.env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        self.env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ATTR_NOSYSTEM="1")
        objects = root / os.fsdecode(git(root, "rev-parse", "--git-path", "objects").rstrip(b"\n"))
        object_format = git(root, "rev-parse", "--show-object-format").decode().strip()
        git(self.git_root, "init", "--quiet", "--template=", f"--object-format={object_format}", env=self.env)
        self.env["GIT_OBJECT_DIRECTORY"] = str(objects.resolve())
        self.entries = {}
        self.config = ("-c", f"core.attributesFile={os.devnull}", "-c", "core.autocrlf=false")

    @contextlib.contextmanager
    def read_inputs(self):
        with subprocess.Popen(["git", "-C", str(self.git_root), "cat-file", "--batch"], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=self.env) as reader:
            self.reader = reader
            try:
                yield
            finally:
                reader.stdin.close()

    def raw_blob(self, object_id):
        self.reader.stdin.write(object_id + b"\n")
        self.reader.stdin.flush()
        header = self.reader.stdout.readline().split()
        if len(header) != 3 or header[:2] != [object_id, b"blob"]:
            raise LegacyFingerprintUnavailable("Historical fingerprint input is unavailable")
        size = int(header[2])
        content = self.reader.stdout.read(size)
        if len(content) != size or self.reader.stdout.read(1) != b"\n":
            raise LegacyFingerprintUnavailable("Incomplete historical fingerprint input")
        return content

    def prepare_attributes(self, relative):
        versioned_attributes = False
        for parent in PurePosixPath(relative).parents:
            name = (parent / ".gitattributes").as_posix()
            mode, blob = self.entries.get(name, (None, None))
            if mode not in self.regular:
                continue
            # The scratch Git directory has no source config, hooks or worktree.
            # Only the versioned attribute files consulted for this input enter it.
            versioned_attributes = True
            attributes = safe(self.git_root, name)
            if not attributes.is_file():
                attributes.parent.mkdir(parents=True, exist_ok=True)
                attributes.write_bytes(self.raw_blob(blob))
        return versioned_attributes

    def checkout_attributes(self, relative):
        self.prepare_attributes(relative)
        attributes = git(self.git_root, *self.config, "check-attr", "--all", "-z", "--", relative, env=self.env).split(b"\0")
        return dict(zip(attributes[1::3], attributes[2::3]))

    def checkout_bytes(self, relative, object_id):
        try:
            attributes = self.checkout_attributes(relative)
            if attributes.get(b"filter", b"unset") != b"unset":
                raise LegacyFingerprintUnavailable("Historical fingerprint input declares a checkout filter")
            return git(self.git_root, *self.config, "cat-file", "--filters", f"--path={relative}", object_id.decode(), env=self.env)
        except KitError as exc:
            raise LegacyFingerprintUnavailable(f"Cannot reconstruct historical checkout bytes for {relative}") from exc


class StagedCheckoutTree(VersionedCheckoutTree):
    """Prove staged bytes from versions and a portable default, without machine settings."""

    def __init__(self, root, temporary, paths):
        super().__init__(root, temporary)
        self.config += ("-c", "core.eol=lf")
        raw = git(root, "--literal-pathspecs", "ls-files", "--stage", "-z", "--", *sorted(paths))
        for entry in raw.split(b"\0"):
            if entry:
                header, name = entry.split(b"\t", 1)
                mode, object_id, stage = header.split()
                path = os.fsdecode(name)
                if path in paths:
                    self.entries[path] = (mode if stage == b"0" else b"unverified", object_id)


class LegacyFingerprintTree(VersionedCheckoutTree):
    """Recover historical fingerprints using the original raw-blob fallback."""

    def __init__(self, root, revision, temporary):
        super().__init__(root, temporary)
        self.directory = temporary / "inputs"
        self.directory.mkdir()
        for entry in git(self.git_root, "ls-tree", "-r", "-z", revision, env=self.env).split(b"\0"):
            if entry:
                header, name = entry.split(b"\t", 1)
                mode, _, object_id = header.split()
                self.entries[os.fsdecode(name)] = (mode, object_id)

    def __fspath__(self):
        return str(self.directory)

    def check_path(self, part):
        if any(self.entries.get(path.as_posix(), (None,))[0] == b"120000" for path in (part, *part.parents)):
            raise KitError(f"Refusing a symlink in managed/evidence path: {part}")

    def checkout_bytes(self, relative, object_id):
        if not self.prepare_attributes(relative):
            return self.raw_blob(object_id)
        return super().checkout_bytes(relative, object_id)

    def materialize(self, path):
        relative = path.relative_to(self.directory).as_posix()
        mode, object_id = self.entries.get(relative, (None, None))
        if mode in self.regular and not path.is_file():
            content = self.checkout_bytes(relative, object_id)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)

    def materialize_specs(self, relative):
        safe(self, relative)
        for path in self.entries:
            if path.endswith(".md") and under(path, relative):
                fingerprint_file(self, path)


def legacy_scope_policy(raw):
    """Read the v1 policy fields needed for historical scope, without consulting today's tree."""
    if raw is None:
        return None
    try:
        content = raw.decode("utf-8")
        policy = json.loads(content)
        if not isinstance(policy, dict):
            return None
        version = policy.get("schema_version")
        if type(version) is float:
            # Compare only the exact version token. Keep the parsed policy used by the fingerprint.
            token = json.loads(content, parse_float=str)["schema_version"]
            if not isinstance(token, str) or Decimal(token) != 1:
                return None
        elif type(version) is not int or version != 1:
            return None
        paths = policy.get("paths")
        if (policy.get("mode") not in ("new", "existing") or not isinstance(paths, dict)
                or any(not isinstance(policy.get(key), list) for key in ("source_paths", "exclude", "test_paths", "checks"))
                or any(not isinstance(pattern, str) or not pattern for pattern in policy["exclude"])):
            return None
        required = ("baseline", "specs", "changes", "adr", "templates")
        optional = ("context", "standard", "questions", "decision_view", "decision_details", "evidence")
        relative = [paths.get(key) for key in required]
        relative.extend(paths[key] for key in optional if key in paths)
        relative.extend(path for path in policy["source_paths"] if path != ".")
        relative.extend(policy["test_paths"])
        for path in relative:
            repository_path(path)
            if b"\0" in path.encode("utf-8"):
                return None
        return policy
    except (KitError, ValueError, ArithmeticError):
        return None


@lru_cache(maxsize=8)
def prove_legacy_native_scope(root, revision, relative, proposal, expected):
    if git_file(root, revision, f"{relative}/proposal.md") != proposal:
        return None
    try:
        with tempfile.TemporaryDirectory(prefix="ark-legacy-evidence-") as temporary:
            snapshot = LegacyFingerprintTree(root, revision, Path(temporary))
            with snapshot.read_inputs():
                policy = legacy_scope_policy(fingerprint_file(snapshot, POLICY).read_bytes())
                if policy is None:
                    return None
                # External roots are live machine-local inputs, not historical Git evidence.
                if read_json(fingerprint_file(snapshot, ".ai/external-review.json"), {}).get("dependencies"):
                    return None
                original_proposal = fingerprint_file(snapshot, f"{relative}/proposal.md").read_text(encoding="utf-8")
                included, omitted, _, _ = proposal_scope_paths(root, policy, original_proposal, revision, legacy=True)
                scope = proposal_scope_metadata(policy, included, omitted)
                snapshot.materialize_specs(f"{relative}/specs")
                snapshot.materialize_specs(policy["paths"]["specs"])
                directory = safe(snapshot, relative)
                metadata = file_change_metadata(snapshot, policy, directory, recovered_scope=scope)
                actual = fingerprint(snapshot, policy, metadata["id"], legacy_context=(directory, metadata))
                return scope if actual == expected else None
    except (LegacyFingerprintUnavailable, KitError, AttributeError, KeyError, OSError, TypeError, ValueError):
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


def legacy_runtime_receipt_unverified(root, directory, owner, ref):
    """Check the original receipt only when the archive proves it was required."""
    if not ref:
        return False
    report = native_verification_report(root, directory, ref)
    inputs = report.get("consumer_runtime_inputs")
    if (report.get("schema_version") != 1 or "native_scope_version" in report
            or not isinstance(inputs, dict) or not inputs
            or not legacy_delivery_source(root, ref, report, owner)):
        return False
    try:
        ledger = json.loads(git_file(root, ref, ".ai/established.json") or b"{}")
    except (ValueError, UnicodeError):
        return False
    established = ledger.get("consumer_inputs") if isinstance(ledger, dict) else None
    if not (isinstance(established, dict) and all(
            isinstance(entry, dict) and entry.get("change") == owner and entry == established.get(path)
            for path, entry in inputs.items())):
        return False
    try:
        return not native_scope_file(root, directory, CONSUMER_RUNTIME_RECEIPT, ref)
    except (KitError, OSError):
        return True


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
    policy = legacy_scope_policy(git_file(root, ref, POLICY)) if ref else None
    if policy is None or not proposal:
        return None
    proposal = proposal.decode()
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
    old_policy = legacy_scope_policy(git_file(root, source, POLICY))
    if old_policy is None:
        return None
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
