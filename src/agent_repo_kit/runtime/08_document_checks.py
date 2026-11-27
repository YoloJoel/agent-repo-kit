def document_policy_bindings(policy, root=None):
    if not isinstance(policy, dict) or not isinstance(policy.get("checks"), list):
        raise KitError("Cannot read the comparison policy's checks")
    bindings = {}
    for check in policy["checks"]:
        if not isinstance(check, dict) or not isinstance(check.get("name"), str) or check["name"] in bindings:
            raise KitError("Cannot identify the comparison policy's unique check names")
        bindings[check["name"]] = (check, document_check_paths(check, root))
    return bindings


def document_comparison(root, base):
    args = ("merge-base", base, "HEAD") if base else ("rev-parse", "--verify", "HEAD^{commit}")
    inside = git(root, "rev-parse", "--show-toplevel", optional=True)
    if not inside or Path(os.fsdecode(inside.rstrip(b"\n"))).resolve() != root:
        return None
    revision = git(root, *args, optional=True)
    return revision.decode().strip() if revision else None


def document_binding_equal(old, current):
    return old[1] == current[1] and {k: v for k, v in old[0].items() if k != "also_on_paths"} == {
        k: v for k, v in current[0].items() if k != "also_on_paths"}


def document_check_inputs(root, check, paths, comparison):
    command_paths = consumer_command_inputs(root, check, resolve_aliases=True)[0]
    command_paths |= direct_command_inputs(root, check)
    executable = check["argv"][0]
    if executable != "{python}" and "/" not in executable and "\\" not in executable:
        cwd = root / check.get("cwd", ".")
        search = os.pathsep.join(str(cwd / part) for part in os.get_exec_path())
        if found := shutil.which(executable, path=search):
            target = Path(found).resolve()
            if target.is_relative_to(root):
                command_paths.add(target.relative_to(root).as_posix())
    inputs = {}
    for relative in sorted(paths | command_paths | {POLICY}):
        path = safe(root, relative)
        if path.is_file():
            inputs[relative] = {"sha256": digest(path.read_bytes()), "executable": bool(path.stat().st_mode & 0o111)}
        elif path.exists():
            raise KitError(f"Expected a document check input file: {relative}")
        else:
            inputs[relative] = None
    return {"comparison": comparison, "candidate": native_scope_revision(root), "check": check, "files": inputs}


class DocumentChecks:
    """One local invocation's selection, registration authority and executed evidence."""

    def __init__(self, root, p, base):
        self.root = root
        self.base = base
        self.comparison = document_comparison(root, base)
        self.diff = None
        self.findings = []
        self.jobs = {}
        self.untrusted_commands = set()
        current = document_policy_bindings(p)
        adopted = any(paths for _, paths in current.values())
        if not self.comparison:
            if adopted:
                self.unavailable()
            return
        old = git(root, "show", f"{self.comparison}:{POLICY}", optional=True)
        if not adopted and (not old or b'also_on_paths' not in old):
            return
        try:
            previous = document_policy_bindings(json.loads(old)) if old else {}
            self.diff = changed_diff(root, comparison=self.comparison, required=True)
        except (KitError, ValueError, OSError, UnicodeError) as exc:
            self.unavailable(str(exc))
            return
        changed, renames = self.diff
        policy_bytes = safe(root, POLICY).read_bytes()
        current_policy = json.loads(policy_bytes) == p
        comparison_changed = False
        for name in sorted(previous.keys() | current.keys()):
            before = previous.get(name, ({}, frozenset()))
            after = current.get(name, ({}, frozenset()))
            old_hits, new_hits = before[1].intersection(changed), after[1].intersection(changed)
            hits = old_hits | new_hits
            if not hits:
                continue
            row = {"name": name, "required": any(check.get("required", True) for check, paths in (before, after) if paths),
                   "matched_paths": sorted(hits), "previous_paths": sorted(old_hits), "current_paths": sorted(new_hits),
                   "renames": [list(pair) for pair in renames if hits.intersection(pair)],
                   "base": base, "comparison": self.comparison}
            signature = None
            if current_policy and before[1] and document_binding_equal(before, after):
                signature = self.snapshot(after[0], after[1])
                if signature and (signature["files"][POLICY] or {}).get("sha256") != digest(policy_bytes):
                    signature = None
            if signature is None:
                row["binding_reason"] = "The comparison does not authorize this exact current command and path binding, or its inputs cannot be verified."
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
            return document_check_inputs(self.root, check, paths, self.comparison)
        except (KitError, OSError, ValueError, TypeError):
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
    def invalidate(result):
        return dict(result, status="FAIL" if result["status"] == "FAIL" else "PENDING",
                    binding_reason="Declared inputs changed during local verification; rerun on the reviewed bytes.")

    def retained_run(self, run):
        if "executed_argv" not in run:
            return run
        try:
            valid = digest(safe(self.root, run["log"]).read_bytes()) == run["log_sha256"]
        except (KitError, OSError):
            valid = False
        if valid:
            return run
        return dict(run, status="FAIL" if run["status"] == "FAIL" else "PENDING",
                    binding_reason="The command's current output log could not be verified.")

    def report(self, result, *, can_run):
        if not (self.jobs or self.findings):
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
        rows = []
        for job in self.jobs.values():
            row = job["row"]
            required = row["required"]
            runs = job["runs"]
            if not runs:
                row.update(status="PENDING", reason=row.get("binding_reason", "Candidate routing blocked the document check."))
            else:
                if self.snapshot(job["check"], job["paths"]) != job["inputs"]:
                    runs[:] = [self.invalidate(run) for run in runs]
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
