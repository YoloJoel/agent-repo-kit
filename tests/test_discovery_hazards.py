"""Tests for decision hazard surfacing and self-contained challenge-packet assembly."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

from agent_repo_kit import core as kit
from test_workflows import RepositoryCase

ROOT = Path(__file__).resolve().parents[1]


class DiscoveryHazardsAndChallengePacketTests(RepositoryCase):
    def _setup_dispatcher_repo(self):
        for name in ("dispatcher.py", "config.py"):
            self.write(name, (ROOT / "examples/task-dispatcher" / name).read_text(encoding="utf-8"))
        p = self.initialize("existing")
        p["source_paths"] = ["dispatcher.py", "config.py"]
        self.configure(p, [])
        return p

    def test_python_hazards_detect_all_four_task_dispatcher_archetypes_without_inflating_candidates(self):
        p = self._setup_dispatcher_repo()
        scan = kit.discovery_scan(self.root, p)
        hazards = scan["decision_hazards"]
        kinds = {item["kind"] for item in hazards}
        self.assertEqual(
            kinds,
            {"state-mutation", "callback-or-reentrancy", "exception-side-effect", "default-sentinel"},
        )

        # __init__ attribute assignments must not be flagged as runtime state mutations.
        self.assertFalse(any(h["kind"] == "state-mutation" and h["owner"].endswith(".__init__") for h in hazards))

        # Internal helper self._is_active must not be flagged as external callback;
        # entry.handler and self.audit_sink must be flagged.
        cb_exprs = [h["expression"] for h in hazards if h["kind"] == "callback-or-reentrancy"]
        self.assertFalse(any("_is_active" in expr for expr in cb_exprs), cb_exprs)
        self.assertTrue(any("entry.handler" in expr for expr in cb_exprs), cb_exprs)
        self.assertTrue(any("self.audit_sink" in expr for expr in cb_exprs), cb_exprs)

        # Reconciling only scan["candidates"] must pass discovery_status without hazard rows inflating obligations.
        rows = [
            {**row, "disposition": "baseline", "reason": "Static source candidate retained for test."}
            for row in scan["candidates"]
        ]
        self.write("docs/discovery.json", kit.dump({"schema_version": 1, "candidates": rows}))
        status = kit.discovery_record(self.root, p, "docs/discovery.json", "source reviewer")
        self.assertEqual(status["status"], "PASS")

    def test_work_packet_surfaces_scoped_decision_hazards_deterministically(self):
        p = self._setup_dispatcher_repo()
        capabilities = [
            {
                "id": "dispatch",
                "kind": "business",
                "status": "pending",
                "purpose": "Dispatch topic events.",
                "sources": ["dispatcher.py"],
                "requirements": [],
            },
            {
                "id": "config",
                "kind": "business",
                "status": "pending",
                "purpose": "Normalize retry defaults.",
                "sources": ["config.py"],
                "requirements": [],
            },
        ]
        self.write("docs/baseline/capabilities.json", kit.dump({"capabilities": capabilities}))
        kit.coverage_record(self.root, p, "docs/baseline/capabilities.json", "source reader")

        before = (self.root / ".ai/runtime/behavior-work.json").exists()
        first = kit.baseline_work_packet(self.root, p, "dispatch")
        second = kit.baseline_work_packet(self.root, p, "dispatch")
        self.assertEqual(first, second)
        self.assertFalse(before)
        self.assertFalse((self.root / ".ai/runtime/behavior-work.json").exists())

        hazards = first["context"]["decision_hazards"]
        self.assertTrue(hazards)
        self.assertEqual({h["path"] for h in hazards}, {"dispatcher.py"})
        self.assertEqual(first["context"]["unshown_decision_hazard_count"], 0)

    def test_challenge_packet_bundles_specs_and_hazards_while_stripping_self_grades_and_outcomes(self):
        p = self._setup_dispatcher_repo()
        capabilities = [
            {
                "id": "dispatch",
                "kind": "business",
                "status": "specified",
                "purpose": "Dispatch topic events.",
                "sources": ["dispatcher.py"],
                "requirements": ["REQ-DISP-001"],
                "source_cases": [
                    {
                        "id": "c1",
                        "stimulus": "dispatch('jobs', 'a')",
                        "path": "dispatcher.py",
                        "reference": "dispatcher.py:L22-L28",
                        "source_outcome": {"secret_val": 999},
                    }
                ],
            }
        ]
        self.write("docs/baseline/capabilities.json", kit.dump({"capabilities": capabilities}))
        kit.coverage_record(self.root, p, "docs/baseline/capabilities.json", "source reader")

        # Before specs exist, challenge-packet returns PENDING (exit code 2).
        pending_proc = subprocess.run(
            [sys.executable, "-I", "-S", str(self.root / "hack/ai/ark.py"), "baseline", "challenge-packet", "--capability", "dispatch"],
            cwd=self.root,
            capture_output=True,
            text=True,
        )
        self.assertEqual(pending_proc.returncode, 2, pending_proc.stdout + pending_proc.stderr)
        self.assertEqual(json.loads(pending_proc.stdout)["status"], "PENDING")

        spec_content = (
            "# Dispatch\n\n## Purpose\nDispatch topic events.\n\n## Requirements\n\n"
            "### Requirement: REQ-DISP-001 Register and dispatch\n"
            "Verification: automated\n"
            "Baseline: docs/baseline/contracts/dispatch.md\n\n"
            "The dispatcher SHALL append duplicate registrations.\n\n"
            "#### Scenario: Duplicate registration\n"
            "- WHEN register is called twice with the same handler\n"
            "- THEN both registrations execute on dispatch\n"
        )
        self.write("openspec/specs/dispatch/spec.md", spec_content)
        self.write(
            "docs/baseline/behavior-inventory.json",
            kit.dump({
                "schema_version": 1,
                "scope": "whole",
                "scope_reason": "Single capability.",
                "sources": ["dispatcher.py"],
                "units": [
                    {
                        "id": "BEH-DISP-1",
                        "capability": "dispatch",
                        "requirement": "REQ-DISP-001",
                        "spec_path": "openspec/specs/dispatch/spec.md",
                        "challenge": {"result": "supported", "reason": "SECRET_AUTHOR_SELF_GRADE"},
                    }
                ],
            }),
        )

        out_rel = ".ai/runtime/challenge-dispatch.json"
        ready_proc = subprocess.run(
            [
                sys.executable,
                "-I",
                "-S",
                str(self.root / "hack/ai/ark.py"),
                "baseline",
                "challenge-packet",
                "--capability",
                "dispatch",
                "--output",
                out_rel,
            ],
            cwd=self.root,
            capture_output=True,
            text=True,
        )
        self.assertEqual(ready_proc.returncode, 0, ready_proc.stdout + ready_proc.stderr)
        out_file = self.root / out_rel
        self.assertTrue(out_file.is_file())
        raw_json = out_file.read_text(encoding="utf-8")
        packet = json.loads(raw_json)
        self.assertEqual(packet["status"], "READY")
        self.assertEqual(json.loads(ready_proc.stdout)["output"], out_rel)
        self.assertNotIn("Baseline:", packet["specs"]["openspec/specs/dispatch/spec.md"])
        self.assertEqual(packet["requirements"][0]["id"], "REQ-DISP-001")
        self.assertEqual(packet["requirements"][0]["scenarios"], ["Duplicate registration"])
        self.assertTrue(packet["source_context"]["decision_hazards"])
        self.assertEqual(packet["stimuli"][0]["stimulus"]["text"], "dispatch('jobs', 'a')")
        self.assertNotIn("SECRET_AUTHOR_SELF_GRADE", raw_json)
        self.assertNotIn("secret_val", raw_json)
        self.assertNotIn("999", raw_json)

        # Refuse to overwrite protected source or Spec paths.
        for protected in ("dispatcher.py", "openspec/specs/dispatch/spec.md"):
            before_bytes = (self.root / protected).read_bytes()
            fail_proc = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-S",
                    str(self.root / "hack/ai/ark.py"),
                    "baseline",
                    "challenge-packet",
                    "--capability",
                    "dispatch",
                    "--output",
                    protected,
                ],
                cwd=self.root,
                capture_output=True,
                text=True,
            )
            self.assertEqual(fail_proc.returncode, 1, fail_proc.stdout + fail_proc.stderr)
            self.assertIn("Refusing to overwrite", fail_proc.stdout)
            self.assertEqual((self.root / protected).read_bytes(), before_bytes)

    def test_challenge_packet_allows_runtime_output_when_source_paths_is_repo_root(self):
        for name in ("dispatcher.py", "config.py"):
            self.write(name, (ROOT / "examples/task-dispatcher" / name).read_text(encoding="utf-8"))
        self.write("tests/test_dispatcher.py", "assert True\n")
        p = self.initialize("existing")
        p["source_paths"] = ["."]
        p["test_paths"] = ["tests"]
        self.configure(p, [])
        self.write(
            "docs/baseline/capabilities.json",
            kit.dump({"capabilities": [{"id": "dispatch", "kind": "business", "status": "specified", "purpose": "Dispatch.", "sources": ["dispatcher.py"], "requirements": ["REQ-DISP-001"]}]}),
        )
        kit.coverage_record(self.root, p, "docs/baseline/capabilities.json", "source reader")
        self.write(
            "openspec/specs/dispatch/spec.md",
            "# Dispatch\n\n## Purpose\nDispatch.\n\n## Requirements\n\n### Requirement: REQ-DISP-001 Register\nVerification: manual\nThe dispatcher SHALL register.\n",
        )
        packet = kit.baseline_challenge_packet(self.root, p, "dispatch", output=".ai/runtime/challenge.json")
        self.assertEqual(packet["status"], "READY")
        self.assertEqual(packet["output"], ".ai/runtime/challenge.json")
        self.assertTrue((self.root / ".ai/runtime/challenge.json").is_file())
        for protected in ("dispatcher.py", "tests/test_dispatcher.py", "openspec/specs/dispatch/spec.md"):
            with self.subTest(protected=protected), self.assertRaisesRegex(kit.KitError, "Refusing to overwrite"):
                kit.baseline_challenge_packet(self.root, p, "dispatch", output=protected)

    def test_c_control_hub_surfaces_static_state_and_signal_callbacks_without_header_noise(self):
        for name in ("hub.c", "hub.h"):
            self.write(name, (ROOT / "examples/control-hub" / name).read_text(encoding="utf-8"))
        p = self.initialize("existing")
        p["source_paths"] = ["hub.c", "hub.h"]
        self.configure(p, [])

        scan = kit.discovery_scan(self.root, p)
        hazards = scan["decision_hazards"]
        self.assertFalse(any(h["path"] == "hub.h" for h in hazards), hazards)

        state_owners = {h["owner"] for h in hazards if h["kind"] == "state-mutation"}
        self.assertEqual(
            state_owners,
            {"hub_update_period", "hub_configure_filters", "hub_window_reset", "hub_window_ingest"},
        )
        cb_owners = {h["owner"] for h in hazards if h["kind"] == "callback-or-reentrancy"}
        self.assertEqual(cb_owners, {"common_handler", "install_common_handlers", "hub_initialize"})

        # Pure read/validation functions must not emit state-mutation or callback hazards.
        for pure_fn in ("hub_route", "hub_period_valid", "hub_dispatch", "hub_resource"):
            self.assertFalse(any(h["owner"] == pure_fn for h in hazards), (pure_fn, hazards))

    def test_cpp_hazards_cover_all_archetypes_and_ignore_comments_raw_strings_and_ctors(self):
        cpp_src = """#include <optional>
#include <vector>
#include <stdexcept>

constexpr int DEFAULT_UNSET = -1;

class Registry {
public:
    Registry(int limit) : limit_(limit) {
        this->limit_ = limit;
    }

    bool addEntry(int id, void (*onAdded)(int), std::optional<int> timeout = std::nullopt) {
        // this->entries_.push_back(id); callback(); catch (const std::exception&) {}
        const char* doc = R"(this->entries_.push_back(0); catch (...) {})";
        (void)doc;
        if (!timeout.has_value() || limit_ == DEFAULT_UNSET) {
            return false;
        }
        try {
            this->entries_.push_back(id);
            onAdded(id);
        } catch (const std::exception& ex) {
            (void)ex;
            return false;
        }
        return true;
    }

    int pureCheck(int x) const {
        try {
            return x + 1;
        } catch (const std::exception&) {
            return 0;
        }
    }

private:
    int limit_;
    std::vector<int> entries_;
};
"""
        self.write("registry.cpp", cpp_src)
        p = self.initialize("existing")
        p["source_paths"] = ["registry.cpp"]
        self.configure(p, [])

        scan = kit.discovery_scan(self.root, p)
        hazards = scan["decision_hazards"]
        self.assertEqual(
            {h["kind"] for h in hazards},
            {"state-mutation", "callback-or-reentrancy", "exception-side-effect", "default-sentinel"},
        )
        self.assertFalse(any(h["owner"] == "Registry.Registry" and h["kind"] == "state-mutation" for h in hazards), hazards)
        self.assertFalse(any(h["owner"] == "Registry.pureCheck" for h in hazards), hazards)
        self.assertFalse(any("doc" in h["expression"] or "//" in h["expression"] for h in hazards), hazards)
        for h in hazards:
            if h["kind"] in {"state-mutation", "callback-or-reentrancy", "exception-side-effect"}:
                self.assertEqual(h["owner"], "Registry.addEntry")

    def test_java_hazards_cover_all_archetypes_and_ignore_comments_text_blocks_and_ctors(self):
        java_src = """import java.util.*;
import java.util.function.Consumer;

public class Dispatcher {
    private final List<String> handlers = new ArrayList<>();
    private int count;

    public Dispatcher(int initial) {
        this.count = initial;
    }

    public boolean register(String topic, Consumer<String> onEvent, Optional<Integer> retries) {
        // this.handlers.add(topic); onEvent.accept(topic); catch (RuntimeException e) {}
        String block = \"\"\"
            this.count += 1;
            catch (Exception e) {}
            \"\"\";
        if (retries.isEmpty()) {
            return false;
        }
        try {
            handlers.add(topic);
            this.count += 1;
            onEvent.accept(topic);
        } catch (RuntimeException ex) {
            return false;
        }
        return !block.isEmpty();
    }

    public int pureLookup(int x) {
        try {
            return x * 2;
        } catch (RuntimeException ex) {
            return -1;
        }
    }
}
"""
        self.write("Dispatcher.java", java_src)
        p = self.initialize("existing")
        p["source_paths"] = ["Dispatcher.java"]
        self.configure(p, [])

        scan = kit.discovery_scan(self.root, p)
        hazards = scan["decision_hazards"]
        self.assertEqual(
            {h["kind"] for h in hazards},
            {"state-mutation", "callback-or-reentrancy", "exception-side-effect", "default-sentinel"},
        )
        self.assertFalse(any(h["owner"] == "Dispatcher.Dispatcher" and h["kind"] == "state-mutation" for h in hazards), hazards)
        self.assertFalse(any(h["owner"] == "Dispatcher.pureLookup" for h in hazards), hazards)
        self.assertTrue(any("handlers.add" in h["expression"] for h in hazards if h["kind"] == "state-mutation"))
        self.assertTrue(any("onEvent.accept" in h["expression"] for h in hazards if h["kind"] == "callback-or-reentrancy"))

    def test_ts_and_js_hazards_cover_all_archetypes_and_ignore_comments_and_templates(self):
        ts_src = """const UNSET = Symbol("unset");

export class Relay {
    private items: string[] = [];
    private active = false;

    constructor(active: boolean) {
        this.active = active;
    }

    dispatch(topic: string, handler: (t: string) => void, retries: number | undefined): boolean {
        // this.items.push(topic); handler(topic); catch (err) {}
        const tpl = `this.items.push("${topic}"); catch (e) {}`;
        const effective = retries ?? 1;
        if (retries === undefined || effective <= 0) {
            return false;
        }
        try {
            this.items.push(topic);
            handler(topic);
        } catch (err) {
            return Boolean(tpl) && false;
        }
        return true;
    }

    pureRead(x: number): number {
        try {
            return x + 1;
        } catch (err) {
            return 0;
        }
    }
}
"""
        js_src = """export function runHook(entry, onDone) {
    if (entry == undefined) {
        return false;
    }
    entry.handler(entry.id);
    onDone(entry.id);
    return true;
}
"""
        self.write("relay.ts", ts_src)
        self.write("hook.js", js_src)
        p = self.initialize("existing")
        p["source_paths"] = ["relay.ts", "hook.js"]
        self.configure(p, [])

        scan = kit.discovery_scan(self.root, p)
        ts_hazards = [h for h in scan["decision_hazards"] if h["path"] == "relay.ts"]
        js_hazards = [h for h in scan["decision_hazards"] if h["path"] == "hook.js"]
        self.assertEqual(
            {h["kind"] for h in ts_hazards},
            {"state-mutation", "callback-or-reentrancy", "exception-side-effect", "default-sentinel"},
        )
        self.assertFalse(any(h["owner"] == "Relay.constructor" and h["kind"] == "state-mutation" for h in ts_hazards), ts_hazards)
        self.assertFalse(any(h["owner"] == "Relay.pureRead" for h in ts_hazards), ts_hazards)
        self.assertEqual({h["kind"] for h in js_hazards}, {"callback-or-reentrancy", "default-sentinel"})
        self.assertTrue(all(h["owner"] == "runHook" for h in js_hazards), js_hazards)

    def test_go_hazards_cover_all_archetypes_raw_strings_and_guard_ordering(self):
        go_src = """package relay

import "errors"

type Hub struct {
    items []string
    count int
}

func (h *Hub) Dispatch(topic string, retries *int, onEvent func(string)) error {
    // h.items = append(h.items, topic); onEvent(topic); defer cleanup()
    winPath := `C:\\relay\\`
    if topic == "" {
        err := errors.New("empty")
        if err != nil {
            return err
        }
    }
    if retries != nil {
        h.count += *retries
    }
    defer func() {
        _ = winPath
    }()
    h.items = append(h.items, topic)
    onEvent(topic)
    if err := validate(topic); err != nil {
        return err
    }
    return nil
}
"""
        self.write("hub.go", go_src)
        p = self.initialize("existing")
        p["source_paths"] = ["hub.go"]
        self.configure(p, [])

        scan = kit.discovery_scan(self.root, p)
        hazards = scan["decision_hazards"]
        self.assertEqual(
            {h["kind"] for h in hazards},
            {"state-mutation", "callback-or-reentrancy", "exception-side-effect", "default-sentinel"},
        )
        self.assertTrue(all(h["owner"] == "Hub.Dispatch" for h in hazards), hazards)
        # Entry guard `if err != nil` before any state mutation must NOT be flagged.
        exc_lines = [h["line"] for h in hazards if h["kind"] == "exception-side-effect"]
        self.assertFalse(any(line < 20 for line in exc_lines), exc_lines)
        # `if err != nil` must NOT be misclassified as default-sentinel.
        sentinel_exprs = [h["expression"] for h in hazards if h["kind"] == "default-sentinel"]
        self.assertEqual(sentinel_exprs, ["if retries != nil {"])

    def test_multilang_hazards_surface_in_packets_without_inflating_candidates_and_unsupported_disclosed(self):
        self.write("hub.c", (ROOT / "examples/control-hub/hub.c").read_text(encoding="utf-8"))
        self.write("extra.rs", 'fn demo() { callback(); /* catch (e) */ }\n')
        p = self.initialize("existing")
        p["source_paths"] = ["hub.c", "extra.rs"]
        self.configure(p, [])

        scan = kit.discovery_scan(self.root, p)
        self.assertFalse(any(h["path"] == "extra.rs" for h in scan["decision_hazards"]))
        lim_by_path = {item["path"]: item["reason"] for item in scan["limitations"]}
        self.assertIn("structured lexical decision_hazards", lim_by_path["hub.c"])
        self.assertIn("structured decision_hazards are not implemented for this language", lim_by_path["extra.rs"])

        rows = [
            {**row, "disposition": "baseline", "reason": "Static source candidate retained for test."}
            for row in scan["candidates"]
        ]
        source_reviews = {
            path: {
                "source_sha256": scan["sources"][path],
                "checked": True,
                "limitations": lim_by_path[path],
                "reviewer": "source reviewer",
            }
            for path in ("hub.c", "extra.rs")
        }
        self.write("docs/discovery.json", kit.dump({"schema_version": 1, "candidates": rows, "source_reviews": source_reviews}))
        status = kit.discovery_record(self.root, p, "docs/discovery.json", "source reviewer")
        self.assertEqual(status["status"], "PASS")

        self.write(
            "docs/baseline/capabilities.json",
            kit.dump({
                "capabilities": [
                    {
                        "id": "hub",
                        "kind": "business",
                        "status": "specified",
                        "purpose": "Manage hub state.",
                        "sources": ["hub.c"],
                        "requirements": ["REQ-HUB-001"],
                    }
                ]
            }),
        )
        kit.coverage_record(self.root, p, "docs/baseline/capabilities.json", "source reader")
        self.write(
            "openspec/specs/hub/spec.md",
            "# Hub\n\n## Purpose\nManage hub.\n\n## Requirements\n\n### Requirement: REQ-HUB-001 Update period\nVerification: manual\nThe hub SHALL update period.\n",
        )
        wp = kit.baseline_work_packet(self.root, p, "hub")
        cp = kit.baseline_challenge_packet(self.root, p, "hub")
        self.assertTrue(wp["context"]["decision_hazards"])
        self.assertTrue(cp["source_context"]["decision_hazards"])
        self.assertEqual({h["path"] for h in wp["context"]["decision_hazards"]}, {"hub.c"})


if __name__ == "__main__":
    import unittest

    unittest.main()
