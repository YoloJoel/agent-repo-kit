def document_policy_bindings(policy, root=None):
    require_policy_schema(policy)
    if not isinstance(policy.get("checks"), list):
        raise KitError("Cannot read the comparison policy's checks")
    bindings = {}
    for check in policy["checks"]:
        if not isinstance(check, dict) or not isinstance(check.get("name"), str) or check["name"] in bindings:
            raise KitError("Cannot identify the comparison policy's unique check names")
        bindings[check["name"]] = (check, document_check_paths(check, root))
    return bindings


def document_worktree_top(root):
    inside = git(root, "rev-parse", "--show-toplevel", optional=True)
    return Path(os.fsdecode(inside.removesuffix(b"\n"))).resolve() if inside else None


def document_worktree(root):
    return document_worktree_top(root) == root


def document_comparison(root, base):
    args = ("merge-base", base, "HEAD") if base else ("rev-parse", "--verify", "HEAD^{commit}")
    revision = git(root, *args, optional=True)
    return revision.decode().strip() if revision else None


def document_policy_json(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise KitError(f"Ambiguous duplicate policy key: {key}")
            result[key] = value
        return result

    return json.loads(raw, object_pairs_hook=unique)


def document_policy_git_copies(root, comparison_for_head=None):
    """Read this project's policy blobs from the containing worktree."""
    root = root.resolve()
    top = document_worktree_top(root)
    if top is None:
        markers = (parent / ".git" for parent in root.parents)
        # An empty directory above the project can be a sandbox placeholder.
        # A pointer or any actual metadata still requires a readable Git view.
        if os.path.lexists(root / ".git") or any(
                marker.is_symlink() or os.path.lexists(marker) and (not marker.is_dir() or any(marker.iterdir()))
                for marker in markers):
            raise KitError("Cannot read the project Git worktree")
        if comparison_for_head:
            comparison_for_head(None)
        return {}

    relative_policy = (root.relative_to(top) / POLICY).as_posix()
    index = git(top, "--literal-pathspecs", "ls-files", "--stage", "-z", "--", relative_policy)
    copies = {}
    if index:
        entries = index.rstrip(b"\0").split(b"\0")
        if len(entries) != 1:
            raise KitError("The index has conflicting policy entries")
        fields, path = entries[0].split(b"\t", 1)
        mode, blob, stage = fields.split()
        if mode not in (b"100644", b"100755") or stage != b"0" or os.fsdecode(path) != relative_policy:
            raise KitError("The index policy is not a resolved regular file")
        copies["index"] = git(top, "cat-file", "blob", blob.decode())
    head = document_comparison(top, None)
    if head is None:
        ref = git(top, "symbolic-ref", "HEAD").decode().strip()
        if git(top, "for-each-ref", "--format=%(refname)", ref).strip():
            raise KitError("Cannot read the committed policy at HEAD")
    comparison = comparison_for_head(head) if comparison_for_head else None
    for source, revision in (("HEAD", head), ("comparison", comparison if comparison != head else None)):
        if revision and (entry := git(top, "--literal-pathspecs", "ls-tree", "-z", revision, "--", relative_policy)):
            mode, kind, blob = entry.split(b"\t", 1)[0].split()
            if mode not in (b"100644", b"100755") or kind != b"blob":
                raise KitError(f"The {source} policy is not a regular file")
            copies[source] = git(top, "cat-file", "blob", blob.decode())
    return copies


def document_checks_bound_to_path(root, policy, path, *, comparison_for_head=None):
    """Protect the same exact registered paths used by document_check_inputs."""
    try:
        live = safe(root, POLICY).read_bytes()
        if document_policy_json(live) != policy:
            raise KitError("The working policy changed while reading its registrations")
        copies = {"worktree": live, **document_policy_git_copies(root, comparison_for_head)}
        names = set()
        for source, raw in copies.items():
            try:
                bindings = document_policy_bindings(document_policy_json(raw))
                names.update(name for name, (_, paths) in bindings.items() if path in paths)
            except (KitError, TypeError, ValueError) as exc:
                raise KitError(f"Invalid {source} policy: {exc}") from exc
        return sorted(names)
    except (KitError, OSError, ValueError) as exc:
        raise KitError(f"Cannot verify document check inputs for capability-index host {path}: {exc}") from exc


def document_binding_equal(old, current):
    return old[1] == current[1] and {k: v for k, v in old[0].items() if k != "also_on_paths"} == {
        k: v for k, v in current[0].items() if k != "also_on_paths"}


def document_file_state(root, relative):
    path = safe(root, relative)
    if path.is_file():
        return {"sha256": digest(path.read_bytes()), "executable": bool(path.stat().st_mode & 0o111)}
    if path.exists():
        raise KitError(f"Expected a document check input file: {relative}")
    return None


def document_index_divergence(root, files, staged):
    attributes = {(parent / ".gitattributes").as_posix() for path in files for parent in PurePosixPath(path).parents}
    if not staged.intersection(files.keys() | attributes):
        return []
    differences = set()
    with tempfile.TemporaryDirectory(prefix="ark-index-proof-") as temporary:
        snapshot = StagedCheckoutTree(root, Path(temporary), files.keys() | attributes)
        with snapshot.read_inputs():
            for path in attributes:
                mode, blob = snapshot.entries.get(path, (None, None))
                live = safe(root, path)
                if mode not in snapshot.regular | {None} or (mode is None) != (not live.exists()):
                    differences.add(path)
                elif mode is not None and (not live.is_file() or snapshot.raw_blob(blob).replace(b"\r\n", b"\n")
                                           != live.read_bytes().replace(b"\r\n", b"\n")):
                    differences.add(path)
            if differences:
                return sorted(differences)
            # A live filter can affect Git's path discovery. Built-in machine
            # conversions are irrelevant if the isolated output matches the bytes read.
            raw = git(root, "check-attr", "-z", "filter", "--", *sorted(files)).split(b"\0")
            filters = {os.fsdecode(name) for name, value in zip(raw[::3], raw[2::3])
                       if value not in {b"unset", b"unspecified"}}
            for path, state in files.items():
                mode, blob = snapshot.entries.get(path, (None, None))
                if mode is None and state is None:
                    continue
                if mode not in snapshot.regular or state is None or path in filters:
                    differences.add(path)
                    continue
                try:
                    checkout = snapshot.checkout_bytes(path, blob)
                except LegacyFingerprintUnavailable:
                    differences.add(path)
                    continue
                if {"sha256": digest(checkout), "executable": mode == b"100755"} != state:
                    differences.add(path)
    return sorted(differences)


def document_check_inputs(root, check, paths, comparison, staged, known_files):
    command_paths = consumer_command_inputs(root, check, resolve_aliases=True)[0]
    command_paths |= direct_command_inputs(root, check, resolve_aliases=True, known_files=known_files)
    command_paths |= direct_command_inputs(root, check, known_files=known_files)
    executable = check["argv"][0]
    if executable != "{python}" and "/" not in executable and "\\" not in executable:
        cwd = root / check.get("cwd", ".")
        search = os.pathsep.join(str(cwd / part) for part in os.get_exec_path())
        if found := shutil.which(executable, path=search):
            target = Path(found).resolve()
            if target.is_relative_to(root):
                command_paths.add(target.relative_to(root).as_posix())
    inputs = {path: document_file_state(root, path) for path in sorted(paths | command_paths | {POLICY})}
    return {"comparison": comparison, "candidate": native_scope_revision(root), "check": check, "files": inputs,
            "index_divergent_paths": document_index_divergence(root, inputs, staged)}


class DocumentChecks:
    """One local invocation's selection, registration authority and executed evidence."""

    def __init__(self, root, p, base):
        self.root = root
        self.base = base
        self.has_worktree = document_worktree(root)
        self.comparison = document_comparison(root, base) if self.has_worktree else None
        self.diff = None
        self.final_diff = None
        self.routing = None
        self.staged = set()
        self.findings = []
        self.jobs = {}
        self.untrusted_commands = set()
        current = document_policy_bindings(p)
        adopted = any(paths for _, paths in current.values())
        if not self.comparison:
            if adopted:
                self.unavailable()
            return
        try:
            old = git(root, "show", f"{self.comparison}:{POLICY}", optional=True)
            indexed = git(root, "show", f":{POLICY}", optional=True)
            previous = document_policy_bindings(document_policy_json(old)) if old is not None else {}
            indexed_bindings = document_policy_bindings(document_policy_json(indexed)) if indexed is not None else {}
            policy_bytes = safe(root, POLICY).read_bytes()
            current_policy = document_policy_json(policy_bytes) == p
            if not adopted and not any(paths for _, paths in (*previous.values(), *indexed_bindings.values())):
                return
            self.diff = changed_diff(root, comparison=self.comparison, required=True)
            staged = git_diff_entries(root, "--cached", "--ita-invisible-in-index", "HEAD")
            self.staged = {path for _, paths in staged for path in paths}
        except (KitError, ValueError, OSError, TypeError) as exc:
            self.untrusted_commands = {name for name, (_, paths) in current.items() if paths}
            self.unavailable(str(exc))
            return
        changed, renames = self.diff
        changed = set(changed) | self.staged
        renames = set(renames) | {paths for status, paths in staged if status == "R"}
        comparison_changed = False
        for name in sorted(previous.keys() | current.keys() | indexed_bindings.keys()):
            before = previous.get(name, ({}, frozenset()))
            after = current.get(name, ({}, frozenset()))
            index = indexed_bindings.get(name, ({}, frozenset()))
            old_hits, new_hits = before[1].intersection(changed), after[1].intersection(changed)
            index_hits = index[1].intersection(changed)
            hits = old_hits | new_hits | index_hits
            if not hits:
                continue
            row = {"name": name, "required": any(check.get("required", True) for check, paths in (before, after, index) if paths),
                   "matched_paths": sorted(hits), "previous_paths": sorted(old_hits), "current_paths": sorted(new_hits),
                   "staged_paths": sorted(hits & self.staged),
                   "renames": [list(pair) for pair in sorted(renames) if hits.intersection(pair)],
                   "base": base, "comparison": self.comparison}
            signature = None
            if current_policy and before[1] and document_binding_equal(before, after):
                signature = self.snapshot(after[0], after[1])
                if signature and (signature["files"][POLICY] or {}).get("sha256") != digest(policy_bytes):
                    signature = None
                if signature and signature["index_divergent_paths"]:
                    row["index_divergent_paths"] = signature["index_divergent_paths"]
                    row["binding_reason"] = "The staged and worktree inputs differ; the index candidate has not been verified."
                    signature = None
            if signature is None:
                row.setdefault("binding_reason", "The comparison does not authorize this exact current command and path binding, or its inputs cannot be verified.")
                comparison_changed |= not document_binding_equal(before, after)
            self.jobs[name] = {"row": row, "check": after[0], "paths": after[1], "inputs": signature, "runs": []}
        if comparison_changed:
            self.untrusted_commands = {name for name, binding in current.items()
                                       if not document_binding_equal(previous.get(name, ({}, frozenset())), binding)}

    def unavailable(self, reason=None):
        self.findings.append({"status": "PENDING", "code": "document-check-comparison",
                              "message": reason or "A Git comparison is required to select and authorize document checks."})

    def snapshot(self, check, paths):
        try:
            return document_check_inputs(self.root, check, paths, self.comparison, self.staged,
                                         set(self.diff[0]) | self.staged)
        except (LegacyFingerprintUnavailable, KitError, OSError, ValueError, TypeError):
            return None

    def run(self, check, run_dir, observations=None, test_paths=None, *, reuse=False):
        job = self.jobs.get(check["name"])
        if job is None:
            if check["name"] in self.untrusted_commands:
                return {"name": check["name"], "required": check.get("required", True), "status": "PENDING",
                        "reason": "Review changes to policy commands independently of the affected document diff."}
            return run_check(self.root, check, run_dir, observations, test_paths)
        start = job["inputs"]
        if not start or self.snapshot(check, job["paths"]) != start or os.environ.get("ARK_VERIFY_ACTIVE"):
            result = {"name": check["name"], "required": job["row"]["required"], "status": "PENDING",
                      "reason": job["row"].get("binding_reason", "Cannot verify the current input binding before execution.")}
        elif reuse and job["runs"]:
            return dict(self.retained_run(job["runs"][0]), reused_run_id=job["runs"][0]["run_id"])
        else:
            result = run_check(self.root, check, run_dir, observations, test_paths)
            if self.snapshot(check, job["paths"]) != start:
                result = self.invalidate(result)
        if "executed_argv" in result:
            result["input_sha256"] = digest(dump(start).encode())
        job["runs"].append(dict(result, run_id=run_dir.name))
        return result

    @staticmethod
    def invalidate(result, reason="Declared inputs changed during local verification; rerun on the reviewed bytes."):
        return dict(result, status="FAIL" if result["status"] == "FAIL" else "PENDING",
                    binding_reason=reason)

    def retained_run(self, run, run_id=None):
        if "executed_argv" not in run:
            return run
        try:
            valid = digest(safe(self.root, run["log"]).read_bytes()) == run["log_sha256"]
        except (KitError, OSError):
            valid = False
        if not valid:
            run = self.invalidate(run, "The command's current output log could not be verified.")
        case = run.get("case_execution", {})
        if case.get("report"):
            run_id = run_id or run["run_id"]
            try:
                kind = case["format"]
                suffix = "xml" if kind == "junit" else "json"
                expected = f".ai/runtime/runs/{run_id}/{run['name']}.cases.{suffix}"
                if case["run_id"] != run_id or case["report"] != expected or not case["sha256"]:
                    raise KitError("Case report identity does not match the invocation")
                execution_cases(safe(self.root, expected), kind, run_id, expected_sha=case["sha256"])
            except (KitError, OSError, ValueError, TypeError, KeyError, ET.ParseError):
                run = self.invalidate(run, "The command's current case report could not be verified.")
                run["case_execution"] = dict(case, observed_status=case.get("observed_status", case["status"]),
                                             status="PENDING", reason=run["binding_reason"])
        return run

    def retain_checks(self, checks, run_id):
        return [self.retained_run(check, check.get("reused_run_id", run_id)) if check["name"] in self.jobs else check
                for check in checks]

    def refresh_selection(self):
        if self.diff is None:
            return
        try:
            final = DocumentChecks(self.root, policy_at(self.root), self.base)
            if final.comparison == self.comparison and not final.findings:
                self.final_diff = final.diff or changed_diff(self.root, comparison=self.comparison, required=True)
        except (KitError, OSError, TypeError, ValueError) as exc:
            self.unavailable(f"Cannot recheck document selection after execution: {exc}")
            final = None
        stable_comparison = final and self.comparison == final.comparison and not final.findings
        if final and not stable_comparison:
            self.unavailable("The document comparison could not be reconfirmed after execution.")
        if stable_comparison:
            for name in final.jobs.keys() - self.jobs.keys():
                job = final.jobs[name]
                job["row"]["binding_reason"] = "The document check became applicable during verification; rerun on the resulting diff."
                job["inputs"] = None
                self.jobs[name] = job
        for name, job in self.jobs.items():
            if not job["runs"]:
                continue
            after = final.jobs.get(name) if stable_comparison else None
            row = job["row"]
            if not after or any(row[key] != after["row"][key] for key in ("matched_paths", "staged_paths", "renames")):
                row["final_matched_paths"] = after["row"]["matched_paths"] if after else []
                row["binding_reason"] = "Document diff selection changed during verification; rerun on the resulting diff."
            elif job["inputs"] != after["inputs"]:
                row["binding_reason"] = "Declared inputs changed during local verification; rerun on the reviewed bytes."
                if reason := after["row"].get("binding_reason"):
                    row["binding_reason"] += " " + reason

    def report(self, result, *, can_run):
        if self.diff is None and not (self.jobs or self.findings):
            return
        run_dir = None
        can_run = can_run and result.get("code") != "ambiguous-change" and not any(
            row.get("code") in {"archive-history", "raw-history", "untracked-behavior-change", "classification"}
            for row in result.get("changes", []))
        for job in self.jobs.values():
            if not job["runs"] and job["inputs"] and can_run:
                if run_dir is None:
                    run_dir = safe(self.root, ".ai/runtime/runs/documents-" + uuid.uuid4().hex[:12])
                    run_dir.mkdir(parents=True)
                self.run(job["check"], run_dir)
        self.refresh_selection()
        if not (self.jobs or self.findings):
            return
        rows = []
        for name in sorted(self.jobs):
            job = self.jobs[name]
            row = job["row"]
            required = row["required"]
            runs = job["runs"]
            if not runs:
                row.update(status="PENDING", reason=row.get("binding_reason", "Candidate routing blocked the document check."))
            else:
                if row.get("binding_reason"):
                    runs[:] = [self.invalidate(run, row["binding_reason"]) for run in runs]
                runs[:] = [self.retained_run(run) for run in runs]
                state = overall(runs, []) if any(run["status"] != "NOT_RUN" for run in runs) else "NOT_RUN"
                representative = next((run for run in runs if run["status"] == state), runs[0])
                row.update(representative, status=state, required=required, runs=runs)
                if job["inputs"]:
                    row["inputs"] = job["inputs"]
            if row.get("binding_reason") or any(run.get("binding_reason") for run in runs):
                self.findings.append({"status": "PENDING", "code": "document-check-binding", "check": row["name"],
                                      "message": row.get("binding_reason") or "Cannot verify the current document check binding."})
            rows.append(row)
        result.update(document_checks=rows, document_check_findings=self.findings,
                      status=overall([{"status": result["status"]}, *self.findings], rows))
        result.setdefault("executed_check_count", 0)
        if run_dir:
            atomic(run_dir / "result.json", dump({"document_checks": rows, "findings": self.findings,
                                                   "status": overall(self.findings, rows), "run_id": run_dir.name}))
