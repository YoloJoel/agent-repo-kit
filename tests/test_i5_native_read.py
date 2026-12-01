"""Public offline-native evidence cases and fail-closed wire boundaries."""

from copy import deepcopy
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from tools import check_i5_native_read as checker


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools/check_i5_native_read.py"
VECTORS = Path(__file__).with_name("fixtures") / "i5-public-skill-read-vectors-2ede02b.json"
VECTOR_SHA = "9376e8da558c653dbd1836723cf2c8114cd394796f6f2378476188d6b0ffc42d"
CONTENT = "# Public probe\n\nKeep the sample list in its original order.\n"
PROFILE = {"profile": "codex-skill-read-legacy-v1", "host_version": "rust-v0.172.0-alpha.2"}


class NativeSkillReadEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = VECTORS.read_bytes()
        if sha256(raw).hexdigest() != VECTOR_SHA:
            raise ValueError("The checked public vectors must match their original Library digest")
        cls.vectors = json.loads(raw)
        cls.manifest = PROFILE | {
            k: v for k, v in cls.vectors["fixture"].items() if k != "first_user_message"
        } | {"skill_contents_bytes_utf8": len(CONTENT.encode("utf-8"))}
        cls.positive = cls.export(cls.vectors["cases"][0])

    @staticmethod
    def export(case):
        return PROFILE | {k: deepcopy(case[k]) for k in ("native_notifications", "supplementary_attributes")}

    def run_cli(self, export, manifest=None):
        def write(path, value):
            path.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")

        with TemporaryDirectory() as directory:
            export_path = Path(directory, "export.json")
            manifest_path = Path(directory, "manifest.json")
            write(export_path, export)
            write(manifest_path, self.manifest if manifest is None else manifest)
            result = subprocess.run([sys.executable, str(SCRIPT), "--export", str(export_path),
                                     "--manifest", str(manifest_path)], capture_output=True, text=True, check=False)
        self.assertEqual(result.stderr, "")
        self.assertNotIn("Keep the sample list", result.stdout)
        return result.returncode, json.loads(result.stdout)

    def test_frozen_public_vectors_through_cli(self):
        self.assertEqual(len(self.vectors["cases"]), 16)
        for case in self.vectors["cases"]:
            with self.subTest(case=case["id"]):
                expected = case["expect_matching_complete_project_read"]
                status, output = self.run_cli(self.export(case))
                self.assertEqual(status, 0 if expected else 1)
                self.assertIs(output["matching_complete_project_read"], expected)
                self.assertIs(output["host_provenance_verified"], False)
                self.assertIn("reason", output)

    def test_profile_version_and_frozen_length_are_required(self):
        for manifest, reason in [
            (self.manifest | {"host_version": "another-version"}, "unsupported_profile_or_host_version"),
            (self.manifest | {"profile": "another-profile"}, "unsupported_profile_or_host_version"),
            (self.manifest | {"skill_contents_bytes_utf8": True}, "invalid_manifest_content_fingerprint"),
            (self.manifest | {"skill_contents_bytes_utf8": 1}, "content_length_mismatch"),
            (self.manifest | {"skill_contents_sha256_utf8": "0" * 64}, "content_digest_mismatch"),
            (self.manifest | {"project_skill_root": "/some/../sample"}, "invalid_manifest_installation_root"),
        ]:
            with self.subTest(reason=reason), self.assertRaisesRegex(checker.EvidenceError, f"^{reason}$"):
                checker.check(self.positive, manifest)
        with self.assertRaisesRegex(checker.EvidenceError, "unsupported_profile_or_host_version"):
            checker.check(self.positive | {"profile": "other"}, self.manifest)

    def test_direct_output_must_prove_root_resource_and_completion(self):
        for patch, reason in [
            ({"skill_root": "/different/origin/sample"}, "installation_root_mismatch"),
            ({"resource": "skill://other/sample/SKILL.md"}, "response_resource_mismatch"),
            ({"next_cursor": ""}, "response_incomplete"),
            ({"success": True}, "invalid_skill_read_response"),
            ({"contents": "\ud800"}, "invalid_response_content_utf8"),
        ]:
            with self.subTest(patch=patch):
                export = deepcopy(self.positive)
                output = export["native_notifications"][1]["params"]["item"]
                output["output"] = json.dumps(json.loads(output["output"]) | patch)
                with self.assertRaisesRegex(checker.EvidenceError, f"^{reason}$"):
                    checker.check(export, self.manifest)
        export = deepcopy(self.positive)
        item = export["native_notifications"][1]["params"]["item"]
        resource = json.loads(item["output"])
        del resource["next_cursor"]
        item["output"] = json.dumps(resource)
        with self.assertRaisesRegex(checker.EvidenceError, "invalid_skill_read_response"):
            checker.check(export, self.manifest)

    def test_explicit_main_and_later_support_are_valid_but_cursor_and_retry_are_not(self):
        export = deepcopy(self.positive)
        call, response = export["native_notifications"]
        item = call["params"]["item"]
        args = json.loads(item["arguments"]) | {"resource": self.manifest["expected_resource"]}
        item["arguments"] = json.dumps(args)
        support = deepcopy(call)
        support["params"]["item"].update(call_id="support", arguments=json.dumps(
            args | {"resource": self.manifest["expected_package"] + "/references/hint.md"}))
        export["native_notifications"].append(support)
        self.assertEqual(checker.check(export, self.manifest), item["call_id"])
        export["native_notifications"].insert(0, export["native_notifications"].pop())
        with self.assertRaisesRegex(checker.EvidenceError, "first_read_is_not_main_skill"):
            checker.check(export, self.manifest)
        item["arguments"] = json.dumps(args | {"cursor": None})
        with self.assertRaisesRegex(checker.EvidenceError, "input_cursor_present"):
            checker.check(export | {"native_notifications": [call, response]}, self.manifest)
        item["arguments"] = json.dumps(args)
        retry = deepcopy(call)
        retry["params"]["item"]["call_id"] = "retry"
        with self.assertRaisesRegex(checker.EvidenceError, "ambiguous_main_read"):
            checker.check(export | {"native_notifications": [call, response, retry]}, self.manifest)

    def test_duplicate_and_out_of_order_results_do_not_match(self):
        call, response = self.positive["native_notifications"]
        collision = deepcopy(call)
        collision["params"]["item"]["namespace"] = "functions"
        for items in ([call, response, response], [response, call], [collision, call, response]):
            with self.subTest(items=len(items)), self.assertRaisesRegex(
                    checker.EvidenceError, "ambiguous_or_out_of_order_call"):
                checker.check(self.positive | {"native_notifications": items}, self.manifest)

    def test_nested_and_forged_streams_cannot_supply_a_pair(self):
        call, response = self.positive["native_notifications"]
        forged = deepcopy(response)
        forged["params"]["turnId"] = "another-turn"
        forged["params"]["item"]["turnId"] = self.manifest["turn_id"]
        for event in ({"method": "relay", "params": {"notifications": [response]}}, forged):
            with self.assertRaisesRegex(checker.EvidenceError, "matching_response_missing"):
                checker.check(self.positive | {"native_notifications": [call, event]}, self.manifest)
        forged = deepcopy(response)
        forged["params"]["item"]["namespace"] = "functions"
        with self.assertRaisesRegex(checker.EvidenceError, "invalid_skill_read_response"):
            checker.check(self.positive | {"native_notifications": [call, forged]}, self.manifest)

    def test_duplicate_json_fields_never_override_earlier_evidence(self):
        export = deepcopy(self.positive)
        item = export["native_notifications"][0]["params"]["item"]
        item["arguments"] = item["arguments"].replace("{", '{"package":"skill://elsewhere/sample",', 1)
        status, result = self.run_cli(export)
        self.assertEqual((status, result["reason"]), (1, "invalid_skill_read_arguments"))
        duplicate = json.dumps(self.positive).replace("{", '{"profile":"different-profile",', 1)
        status, result = self.run_cli(duplicate)
        self.assertEqual((status, result["reason"]), (1, "unreadable_or_invalid_export_json"))

    def test_returned_text_is_hashed_as_utf8_bytes(self):
        export = deepcopy(self.positive)
        item = export["native_notifications"][1]["params"]["item"]
        body = json.loads(item["output"]) | {"contents": "保留原顺序。\r\n"}
        item["output"] = json.dumps(body, ensure_ascii=True)
        encoded = body["contents"].encode("utf-8")
        manifest = self.manifest | {"skill_contents_sha256_utf8": sha256(encoded).hexdigest(),
                                    "skill_contents_bytes_utf8": len(encoded)}
        self.assertEqual(checker.check(export, manifest), item["call_id"])
        manifest["skill_contents_bytes_utf8"] = len(body["contents"])
        with self.assertRaisesRegex(checker.EvidenceError, "content_length_mismatch"):
            checker.check(export, manifest)

    def read_events(self, call_id, package, resource=None, root=None, contents=CONTENT):
        call, response = deepcopy(self.positive["native_notifications"])
        args = {"package": package}
        if resource is not None:
            args["resource"] = resource
        call["params"]["item"].update(call_id=call_id, arguments=json.dumps(args))
        result = response["params"]["item"]
        body = json.loads(result["output"])
        body["resource"] = resource or (package + "/SKILL.md")
        body["contents"] = contents
        if root is not None:
            body["skill_root"] = root
        result.update(call_id=call_id, output=json.dumps(body))
        return [call, response]

    def export_with(self, *reads):
        return self.positive | {"native_notifications": [event for read in reads for event in read]}

    def executor_manifest(self, authority, root):
        package = f"skill://{authority}{root}"
        return self.manifest | {"expected_package": package, "expected_resource": package + "/SKILL.md",
                                "project_skill_root": root}

    @staticmethod
    def sized_path(bytes_required, multibyte):
        unit = "界" if multibyte else "a"
        unit_bytes = len(unit.encode("utf-8"))
        # Keep individual components usable on ordinary POSIX filesystems.
        parts = (bytes_required + 180) // 181
        width, extra = divmod(bytes_required - parts + 1, parts)

        def component(size):
            count, rest = divmod(size, unit_bytes)
            return unit * count + "a" * rest

        return "/".join(component(width + (index < extra)) for index in range(parts))

    def test_wire_handle_limit_is_separate_from_implicit_main_resource(self):
        authority = "request-boundary"
        prefix = f"skill://{authority}/"
        for multibyte in (False, True):
            for package_bytes in (2039, 2040, 2048, 2049):
                path = "/" + self.sized_path(package_bytes - len(prefix), multibyte)
                manifest = self.executor_manifest(authority, path)
                package, resource = manifest["expected_package"], manifest["expected_resource"]
                self.assertEqual(len(package.encode("utf-8")), package_bytes)
                self.assertEqual(len(resource.encode("utf-8")), package_bytes + len("/SKILL.md"))
                for explicit in (False, True):
                    with self.subTest(package_bytes=package_bytes, explicit=explicit, multibyte=multibyte):
                        read = self.read_events("main", package, resource if explicit else None, path)
                        status, result = self.run_cli(self.export_with(read), manifest)
                        expected = package_bytes <= 2048 and (not explicit or package_bytes + 9 <= 2048)
                        self.assertEqual((status, result["matching_complete_project_read"]), (0, True) if expected else (1, False))
                        self.assertIs(result["host_provenance_verified"], False)

    def test_alias_handle_limit_can_select_a_longer_internal_package_and_resource(self):
        for multibyte in (False, True):
            for alias_bytes in (2048, 2049):
                with self.subTest(alias_bytes=alias_bytes, multibyte=multibyte):
                    path = "/" + self.sized_path(alias_bytes - len("e0/"), multibyte)
                    manifest = self.executor_manifest("alias-boundary", path)
                    handle = "e0" + path
                    self.assertEqual(len(handle.encode("utf-8")), alias_bytes)
                    self.assertGreater(len(manifest["expected_package"].encode("utf-8")), 2048)
                    read = self.read_events("main", handle, manifest["expected_resource"], path)
                    read[0]["params"]["item"]["arguments"] = json.dumps({"package": handle})
                    status, result = self.run_cli(self.export_with(read), manifest)
                    self.assertEqual((status, result["matching_complete_project_read"]),
                                     (0, True) if alias_bytes == 2048 else (1, False))
                    self.assertIs(result["host_provenance_verified"], False)

    def test_observed_alias_roots_share_native_utf8_budget_and_count_once(self):
        package = self.manifest["expected_package"]
        main = self.read_events("main", package)
        for total in (16383, 16384, 16385):
            for multibyte, include_filesystem_root, roots in (
                (False, False, 9), (True, False, 9), (True, True, 9), (True, False, 11)
            ):
                with self.subTest(total=total, multibyte=multibyte, filesystem_root=include_filesystem_root, roots=roots):
                    # Calculate independently by rendering the published mapping lines.
                    names = [f"e{number}" for number in range(roots)]
                    values = [f"skill://scope-{number}/" for number in range(roots)]
                    overhead = sum(len(f"- `{name}` = `{value}`".encode("utf-8"))
                                   for name, value in zip(names, values))
                    start = 1 if include_filesystem_root else 0
                    each, extra = divmod(total - overhead, len(values) - start)
                    for number in range(start, len(values)):
                        values[number] += self.sized_path(each + (number - start < extra), multibyte)

                    def paired_call(number, tail):
                        canonical = values[number].rstrip("/") + "/" + tail
                        root = "/" + canonical.split("/", 3)[3]
                        handle = names[number] + "/" + tail
                        read = self.read_events(f"call-{number}-{tail}", handle, canonical + "/SKILL.md", root)
                        read[0]["params"]["item"]["arguments"] = json.dumps({"package": handle})
                        return read

                    self.assertEqual(sum(len(f"- `{name}` = `{value}`".encode("utf-8"))
                                         for name, value in zip(names, values)), total)
                    reads = [paired_call(number, "skill") for number in range(len(values))]
                    # The same alias root can be used for another package, even after the target call.
                    repeated = paired_call(0, "other-skill")
                    cross_turn = self.read_events("outside-call", "e33/outside",
                                                  "skill://outside/turn/outside/SKILL.md", "/turn/outside")
                    cross_turn[0]["params"]["item"]["arguments"] = '{"package":"e33/outside"}'
                    for event in cross_turn:
                        event["params"]["turnId"] = "outside-target-turn"
                    for sequence in ((*reads, main), (*reversed(reads), main, repeated, cross_turn)):
                        status, result = self.run_cli(self.export_with(*sequence), self.manifest)
                        self.assertEqual((status, result["reason"]), (0, "matched_offline_evidence")
                                         if total <= 16384 else (1, "observed_executor_alias_budget_exceeded"))
                        self.assertIs(result["host_provenance_verified"], False)

    def test_executor_alias_ordinals_imply_bounded_unseen_allocations(self):
        path = "/project/skills/atlas"
        manifest = self.executor_manifest("ordinal-source", path)
        for index, expected in ((0, 0), (4, 0), (1000, 1), (2047, 1), (2048, 1), ("9" * 1024, 1)):
            with self.subTest(index=str(index)[:20]):
                handle = f"e{index}/atlas"
                read = self.read_events("main", handle, manifest["expected_resource"], path)
                read[0]["params"]["item"]["arguments"] = json.dumps({"package": handle})
                status, result = self.run_cli(self.export_with(read), manifest)
                self.assertEqual(status, expected, result)
                if index in (1000, 2047):
                    self.assertEqual(result["reason"], "observed_executor_alias_budget_exceeded")
                self.assertIs(result["host_provenance_verified"], False)

    def test_hole_charges_only_the_guaranteed_cost_of_the_unseen_ordinal(self):
        main = self.read_events("main", self.manifest["expected_package"])
        # The selected root ID and path for e10 are unknown. The executor's
        # skill://<id>/ framing and rendered e10 label are still mandatory.
        minimally_rendered_e10 = len("- `e10` = `skill:///`".encode("utf-8"))
        for known_bytes, last_index, expected in (
            (16384, 10, 0),
            (16384, 11, 1),
            (16384 - minimally_rendered_e10, 11, 0),
            (16385 - minimally_rendered_e10, 11, 1),
        ):
            with self.subTest(known_bytes=known_bytes, last_index=last_index):
                aliases = [f"e{n}" for n in range(10)] + [f"e{last_index}"]
                root_prefixes = [f"skill://source-{n}/" for n in range(len(aliases))]
                static_bytes = sum(len(f"- `{name}` = `{root}`".encode("utf-8"))
                                   for name, root in zip(aliases, root_prefixes))
                base, extra = divmod(known_bytes - static_bytes, len(aliases))
                roots = [prefix + self.sized_path(base + (n < extra), True)
                         for n, prefix in enumerate(root_prefixes)]
                self.assertEqual(sum(len(f"- `{name}` = `{root}`".encode("utf-8"))
                                     for name, root in zip(aliases, roots)), known_bytes)
                reads = []
                for alias, root in zip(aliases, roots):
                    package = root + "/atlas"
                    path = "/" + package.split("/", 3)[3]
                    read = self.read_events(alias, alias + "/atlas", package + "/SKILL.md", path)
                    read[0]["params"]["item"]["arguments"] = json.dumps({"package": alias + "/atlas"})
                    reads.append(read)
                status, result = self.run_cli(self.export_with(*reads, main))
                self.assertEqual(status, expected, result)
                if expected:
                    self.assertEqual(result["reason"], "observed_executor_alias_budget_exceeded")
                self.assertIs(result["host_provenance_verified"], False)

    def alias_root_read(self, name, root):
        # Read atlas under the given executor root without an explicit resource.
        package = root.rstrip("/") + "/atlas"
        path = "/" + package.split("/", 3)[3]
        read = self.read_events(name, name + "/atlas", package + "/SKILL.md", path)
        read[0]["params"]["item"]["arguments"] = json.dumps({"package": name + "/atlas"})
        return read

    def test_distinct_root_lower_bound_matches_small_brute_force_and_byte_capacity(self):
        prefix = b"skill://"
        possible_by_size = {9: {prefix + b"/"}, 10: set()}
        # Enumerate the one-byte UTF-8 payload at both positions around the
        # required delimiter. An extra slash produces the same value in both positions.
        for value in range(256):
            byte = bytes([value])
            try:
                byte.decode("utf-8")
            except UnicodeDecodeError:
                continue
            possible_by_size[10].update((prefix + byte + b"/", prefix + b"/" + byte))
        enumerated = {size: len(roots) for size, roots in possible_by_size.items()}
        self.assertEqual(enumerated, {9: 1, 10: 255})
        capacities = dict(checker.EXECUTOR_ALIAS_ROOT_CAPACITIES)
        self.assertEqual({size: capacities[size] for size in enumerated}, enumerated)
        self.assertEqual(capacities[11], 3 * 256**2)
        self.assertGreater(3 * 256**2, 2048)  # Two byte payloads, three delimiter positions.

        pool = {"skill:///", "skill://a/", "skill://b/", "skill:///c", "skill://d/", "skill://long/path"}
        for known in (
            {"e0": "skill://a/"},
            {"e3": "skill://long/path"},
            {"e4": "skill://a/", "e1": "skill://long/path"},
            {"e2": "skill://b/", "e3": "skill://a/"},
        ):
            with self.subTest(known=known):
                slots = max(int(name[1:]) for name in known) + 1
                available = pool - set(known.values())
                minimum = min(sum(len(root.encode("utf-8")) for root in roots)
                              for roots in combinations(available, slots - len(known)))
                unchanged = sum(len(root.encode("utf-8")) for root in known.values())
                labels = sum(len(f"- `e{index}` = ``".encode("utf-8")) for index in range(slots))
                self.assertEqual(checker.alias_budget_lower_bound(known), unchanged + minimum + labels)

    def test_distinct_short_root_capacity_for_sparse_ordinals(self):
        authority = "o" * 28
        root = f"skill://{authority}/"
        manifest = self.executor_manifest(authority, "/atlas")
        self.assertEqual(len(root.encode("utf-8")), 37)
        # With eN as the sole observed slot, the independent short-root
        # calculation gives these floors as the 10-byte class fills.
        for index, budget in ((4, 131), (256, 5827), (257, 5851), (258, 5875),
                              (695, 16363), (696, 16387), (705, 16603), (730, 17203)):
            with self.subTest(index=index, lower_bound=budget):
                name = f"e{index}"
                status, result = self.run_cli(self.export_with(self.alias_root_read(name, root)), manifest)
                self.assertEqual(status, 0 if budget <= 16384 else 1, result)
                if status:
                    self.assertEqual(result["reason"], "observed_executor_alias_budget_exceeded")
                self.assertEqual(checker.alias_budget_lower_bound({name: root}), budget)
                self.assertIs(result["host_provenance_verified"], False)

    def test_distinct_root_budget_charges_two_holes_and_observed_short_root_occupancy(self):
        main = self.read_events("main", self.manifest["expected_package"])
        cases = (
            # Two holes, neither may reuse the other's 9-byte root.
            ([*(f"e{n}" for n in range(10)), "e12"], None, 16383, 0),
            ([*(f"e{n}" for n in range(10)), "e12"], None, 16384, 0),
            ([*(f"e{n}" for n in range(10)), "e12"], None, 16385, 1),
            # Keep known bytes fixed. Only the 10-byte observed root occupies
            # a short slot, which forces one more unseen root to cost 11.
            (["e0", *(f"e{n}" for n in range(259, 266))], "skill://xx/", 16384, 0),
            (["e0", *(f"e{n}" for n in range(259, 266))], "skill://xx/", 16385, 1),
            (["e0", *(f"e{n}" for n in range(259, 266))], "skill://x/", 16386, 1),
        )
        for names, observed_short_root, floor, expected in cases:
            with self.subTest(last=names[-1], short_root=observed_short_root, lower_bound=floor):
                slots = int(names[-1][1:]) + 1
                remaining = slots - len(names)
                # Independently price the short classes and the remaining 11-byte slots.
                unknown_bytes = {2: 9 + 10, 258: 9 + 255 * 10 + 2 * 11}[remaining]
                unknown_bytes += observed_short_root == "skill://x/"
                labels = sum(len(f"- `e{index}` = ``".encode("utf-8")) for index in range(slots))
                known_bytes = floor - labels - unknown_bytes
                roots = [f"skill://scope-{number}/" for number in range(len(names))]
                start = 0
                if observed_short_root is not None:
                    roots[0] = observed_short_root
                    start = 1
                width, extra = divmod(known_bytes - sum(len(root.encode("utf-8")) for root in roots),
                                       len(roots) - start)
                for number in range(start, len(roots)):
                    roots[number] += self.sized_path(width + (number - start < extra), True)
                self.assertEqual(sum(len(root.encode("utf-8")) for root in roots), known_bytes)
                reads = [self.alias_root_read(name, root) for name, root in zip(names, roots)]
                status, result = self.run_cli(self.export_with(*reads, main))
                self.assertEqual(status, expected, result)
                if expected:
                    self.assertEqual(result["reason"], "observed_executor_alias_budget_exceeded")
                self.assertEqual(checker.alias_budget_lower_bound(dict(zip(names, roots))), floor)
                self.assertIs(result["host_provenance_verified"], False)

    def test_e695_exact_capacity_and_sparse_witnesses_at_native_limit(self):
        authority = "p" * 50
        root = f"skill://{authority}/"
        manifest = self.executor_manifest(authority, "/atlas")
        status, result = self.run_cli(self.export_with(self.alias_root_read("e695", root)), manifest)
        self.assertEqual((status, result["reason"]), (1, "observed_executor_alias_budget_exceeded"))
        self.assertEqual(checker.alias_budget_lower_bound({"e695": root}), 16385)
        self.assertIs(result["host_provenance_verified"], False)

        main = self.read_events("main", self.manifest["expected_package"])
        for total in (16383, 16384):
            with self.subTest(actual_allocation_bytes=total):
                roots = [f"skill://ordinary-{index}/path" for index in range(13)]
                roots[10], roots[11] = "skill://x/", "skill://y/"
                base = sum(len(f"- `e{index}` = `{value}`".encode("utf-8"))
                           for index, value in enumerate(roots))
                observed = [index for index in range(len(roots)) if index not in (10, 11)]
                width, extra = divmod(total - base - len(observed), len(observed))
                for offset, index in enumerate(observed):
                    roots[index] += "/" + self.sized_path(width + (offset < extra), True)
                self.assertEqual(len(set(roots)), len(roots))
                self.assertEqual(sum(len(f"- `e{index}` = `{value}`".encode("utf-8"))
                                     for index, value in enumerate(roots)), total)
                # A complete, concrete allocation witnesses that the sparse export can fit.
                for indices in (observed, range(len(roots))):
                    reads = [self.alias_root_read(f"e{index}", roots[index]) for index in indices]
                    status, result = self.run_cli(self.export_with(*reads, main))
                    self.assertEqual((status, result["reason"]), (0, "matched_offline_evidence"))
                    self.assertIs(result["host_provenance_verified"], False)

    def test_every_alias_source_reply_must_be_a_consistent_complete_page(self):
        path = "/project/skills/alpha"
        manifest = self.executor_manifest("target-source", path)
        main = self.read_events("main", manifest["expected_package"], root=path)
        other_resource = "skill://companion-source" + path + "/references/guide.md"
        support = self.read_events("support", "e0/alpha", other_resource, path, contents="")
        for where in ("before", "after"):
            for change, expected in (
                ({}, (0, "matched_offline_evidence")),
                ({"cursor": "bogus"}, (1, "input_cursor_present")),
                ({"cursor": "0123456789abcdef:12"}, (1, "input_cursor_present")),
                ({"cursor": None}, (1, "input_cursor_present")),
                ({"next_cursor": "bogus"}, (1, "response_incomplete")),
                ({"next_cursor": "0123456789abcdef:12"}, (1, "response_incomplete")),
                ({"next_cursor": ""}, (1, "response_incomplete")),
                ({"response_resource": other_resource + ".other"}, (1, "response_resource_mismatch")),
                ({"skill_root": "/different/alpha"}, (1, "uncertain_executor_alias")),
                ({"contents": ["invalid"]}, (1, "invalid_skill_read_response")),
                ({"contents": "\ud800"}, (1, "invalid_response_content_utf8")),
                ({"contents": "a" * 524288}, (1, "response_exceeds_native_page_budget")),
                ({"installations": []}, (1, "invalid_skill_read_response")),
            ):
                with self.subTest(where=where, change=tuple(change), expected=expected):
                    read = deepcopy(support)
                    call_item, reply_item = [event["params"]["item"] for event in read]
                    args = json.loads(call_item["arguments"])
                    body = json.loads(reply_item["output"])
                    for key, value in change.items():
                        if key == "cursor":
                            args[key] = value
                        else:
                            body["resource" if key == "response_resource" else key] = value
                    call_item["arguments"], reply_item["output"] = json.dumps(args), json.dumps(body)
                    order = (read, main) if where == "before" else (main, read)
                    status, result = self.run_cli(self.export_with(*order), manifest)
                    self.assertEqual((status, result["reason"]), expected)
                    self.assertIs(result["host_provenance_verified"], False)
        # An unusable read outside the target turn supplies no ordering or budget evidence.
        for event in support:
            event["params"]["turnId"] = "another-turn"
        support[1]["params"]["item"]["output"] = '"outside-turn body"'
        status, result = self.run_cli(self.export_with(support, main), manifest)
        self.assertEqual((status, result.get("call_id")), (0, "main"))

    def test_executor_root_alias_reads_count_together_with_full_package_reads(self):
        manifest = self.executor_manifest("public-design-probe", self.manifest["project_skill_root"])
        package = manifest["expected_package"]
        full = self.read_events("full", package)
        alias = self.read_events("alias", "e0/sample", package + "/SKILL.md")
        implicit = deepcopy(alias)
        implicit[0]["params"]["item"]["arguments"] = '{"package":"e0/sample"}'
        support = self.read_events("support", "e0/sample", package + "/references/hint.md")
        other_root = "/example/技能 库/另一 个"
        other_package = "skill://other" + other_root
        other = self.read_events("other", "e1/另一 个", other_package + "/references/hint.md", other_root)
        for reads in ((implicit,), (alias,), (other, alias), (alias, support)):
            with self.subTest(reads=reads):
                status, result = self.run_cli(self.export_with(*reads), manifest)
                self.assertEqual((status, result.get("call_id")), (0, "alias"))
        for reads, reason in [
            ((support, full), "first_read_is_not_main_skill"),
            ((alias, full), "ambiguous_main_read"),
            ((full, alias), "ambiguous_main_read"),
            ((support[:1], full), "uncertain_executor_alias"),
            ((other[:1], full), "uncertain_executor_alias"),
            ((other, self.read_events("rebound", "e1/sample", package + "/SKILL.md")),
             "conflicting_executor_alias"),
            ((alias, self.read_events("rebound", "e2/sample", package + "/references/guide.md")),
             "conflicting_executor_alias"),
            ((self.read_events("wrong-suffix", "e0/notsample", package + "/SKILL.md"), full),
             "uncertain_executor_alias"),
            ((self.read_events("wrong-root", "e0/sample", package + "/SKILL.md", "/elsewhere/sample"), full),
             "uncertain_executor_alias"),
        ]:
            with self.subTest(reason=reason, reads=len(reads)):
                status, result = self.run_cli(self.export_with(*reads), manifest)
                self.assertEqual((status, result["reason"]), (1, reason))

    def test_executor_alias_cannot_consume_the_source_id_or_cross_path_components(self):
        manifest = self.executor_manifest("example-executor", "/project/skills/atlas")
        resource = manifest["expected_resource"]
        for handle, expected in (
            ("e0/project/skills/atlas", 0),  # Selected root is the executor filesystem root.
            ("e0/skills/atlas", 0),
            ("e0/example-executor/project/skills/atlas", 1),
            ("e0/kills/atlas", 1),
            ("e0/../skills/atlas", 1),
        ):
            with self.subTest(handle=handle):
                read = self.read_events("main", handle, resource, manifest["project_skill_root"])
                read[0]["params"]["item"]["arguments"] = json.dumps({"package": handle})
                status, result = self.run_cli(self.export_with(read), manifest)
                self.assertEqual(status, expected, result)
                self.assertIs(result["host_provenance_verified"], False)

    def test_full_and_alias_reads_distinguish_sources_at_the_same_path(self):
        path = "/project/skills/atlas"
        manifest = self.executor_manifest("example-executor", path)
        target = manifest["expected_package"]
        other = "skill://companion-executor" + path
        main = self.read_events("target", target, root=path)
        for canonical, alias, resource, expected in (
            (other, "e1/atlas", other + "/SKILL.md", (0, "matched_offline_evidence")),
            (other, "e1/atlas", other + "/references/hint.md", (0, "matched_offline_evidence")),
            (target, "e1/atlas", target + "/references/hint.md", (1, "first_read_is_not_main_skill")),
            (target, "e1/atlas", target + "/SKILL.md", (1, "ambiguous_main_read")),
        ):
            first = self.read_events("first", canonical, resource, path)
            for handle in (canonical, alias):
                with self.subTest(package=handle, resource=resource):
                    first[0]["params"]["item"]["arguments"] = json.dumps(
                        {"package": handle} | ({"resource": resource} if "/references/" in resource else {}))
                    status, result = self.run_cli(self.export_with(first, main), manifest)
                    self.assertEqual((status, result["reason"]), expected)
                    if status == 0:
                        self.assertEqual(result["call_id"], "target")

    def test_executor_alias_uses_longest_observed_root_within_its_source(self):
        path = "/project/skills/atlas"
        manifest = self.executor_manifest("example-executor", path)
        target_resource = manifest["expected_resource"]
        nested_path = "/project/skills/companion"
        nested_resource = "skill://example-executor" + nested_path + "/SKILL.md"
        nested = self.read_events("nested", "e1/companion", nested_resource, nested_path)
        broad = self.read_events("broad", "e0/skills/atlas", target_resource, path)
        narrow = self.read_events("narrow", "e1/atlas", target_resource, path)
        for reads in ((nested, broad), (broad, nested)):
            with self.subTest(first=reads[0][0]["params"]["item"]["call_id"]):
                status, result = self.run_cli(self.export_with(*reads), manifest)
                self.assertEqual((status, result["reason"]), (1, "executor_alias_not_longest_root"))
        status, result = self.run_cli(self.export_with(nested, narrow), manifest)
        self.assertEqual((status, result.get("call_id")), (0, "narrow"))
        other_source = self.read_events("nested", "e1/companion",
                                        "skill://companion-executor" + nested_path + "/SKILL.md", nested_path)
        status, result = self.run_cli(self.export_with(other_source, broad), manifest)
        self.assertEqual((status, result.get("call_id")), (0, "broad"))
        # A merely textual prefix also cannot establish a longer root.
        target_path = "/project/skills-next/atlas"
        sibling = self.executor_manifest("example-executor", target_path)
        sibling_read = self.read_events("sibling", "e0/skills-next/atlas", sibling["expected_resource"], target_path)
        status, result = self.run_cli(self.export_with(nested, sibling_read), sibling)
        self.assertEqual((status, result.get("call_id")), (0, "sibling"))

    def test_posix_target_and_unrelated_locators_preserve_literal_spaces_and_unicode(self):
        root = "/工作区/Example Project/我的 技能"
        package = "skill://demo@1" + root
        resource = package + "/SKILL.md"
        manifest = self.manifest | {"expected_package": package, "expected_resource": resource,
                                    "project_skill_root": root}
        target = self.read_events("main", package, resource, root)
        other = self.read_events("other", "skill://elsewhere/研究/another skill", None, "/研究/another skill")
        other_root = "/工作区/Example Project/另一 个"
        shared_alias = self.read_events("other-alias", "e0/另一 个",
                                        "skill://demo@1" + other_root + "/SKILL.md", other_root)
        alias_target = self.read_events("main", "e0/我的 技能", resource, root)
        for events in (target, other + target, other + alias_target, shared_alias + alias_target):
            with self.subTest(events=len(events)):
                status, result = self.run_cli(self.export_with(events), manifest)
                self.assertEqual((status, result.get("call_id")), (0, "main"))
        for invalid in ("skill://executor-root/a/../b", "skill://executor-root/a//b",
                        "skill://executor-root/a/%2f", "skill://executor-root/a\\b",
                        "skill://executor-root/a\x85b", "skill://executor-root/" + "界" * 700,
                        "e00/我的 技能", "我的 技能"):
            with self.subTest(invalid=invalid):
                status, result = self.run_cli(self.export_with(self.read_events("bad", invalid), target), manifest)
                self.assertEqual(status, 1, result)
        # The host does not expand shorthand resource locators as it does packages.
        short_resource = self.read_events("main", "e0/我的 技能", "e0/我的 技能/SKILL.md", root)
        status, result = self.run_cli(self.export_with(short_resource), manifest)
        self.assertEqual((status, result["reason"]), (1, "invalid_skill_resource_locator"))

    def test_host_page_budget_counts_compact_json_utf8_and_metadata(self):
        long_manifest = self.executor_manifest("page", "/" + self.sized_path(2040 - len("skill://page/"), True))
        for identity, explicit in ((self.manifest, True), (long_manifest, False)):
            package = identity["expected_package"]
            resource = identity["expected_resource"]
            root = identity["project_skill_root"]
            # Count all compact JSON bytes independently, including the implicit
            # URI, metadata, UTF-8 content and escapes.
            contents_prefix = '界"\\\n\x01'
            wire_prefix = (
                '{"resource":"' + resource + '","contents":"界\\"\\\\\\n\\u0001'
            ).encode("utf-8")
            wire_suffix = ('","skill_root":"' + root + '","next_cursor":null}').encode("utf-8")
            for limit in (524287, 524288, 524289):
                with self.subTest(compact_bytes=limit, resource_bytes=len(resource.encode("utf-8"))):
                    contents = contents_prefix + "a" * (limit - len(wire_prefix) - len(wire_suffix))
                    data = contents.encode("utf-8")
                    self.assertLess(len(data), 524288)
                    manifest = identity | {"skill_contents_sha256_utf8": sha256(data).hexdigest(),
                                           "skill_contents_bytes_utf8": len(data)}
                    read = self.read_events("page", package, resource if explicit else None, root, contents)
                    # The export uses spaced ASCII-escaped JSON.
                    actual = read[1]["params"]["item"]["output"]
                    self.assertGreater(len(actual.encode("utf-8")), limit)
                    status, result = self.run_cli(self.export_with(read), manifest)
                    expected = ((1, "response_exceeds_native_page_budget") if limit > 524288
                                else (0, "matched_offline_evidence"))
                    self.assertEqual((status, result["reason"]), expected)

    def test_content_array_and_discovery_v2_are_outside_the_legacy_profile(self):
        call, response = deepcopy(self.positive["native_notifications"])
        item = response["params"]["item"]
        raw = item["output"]
        discovery = json.loads(raw)
        root = discovery.pop("skill_root")
        discovery["installations"] = [{"kind": "executor", "environment_id": "public", "skill_root": root}]
        for output in ([{"type": "input_text", "text": raw}], json.dumps(discovery)):
            with self.subTest(shape=type(output).__name__):
                item["output"] = output
                status, result = self.run_cli(self.export_with([call, response]))
                self.assertEqual((status, result["reason"]), (1, "invalid_skill_read_response"))
                self.assertIs(result["host_provenance_verified"], False)
