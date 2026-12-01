#!/usr/bin/env python3
"""Check an authorized Codex export against a separately frozen installation manifest.

Profile: codex-skill-read-legacy-v1 on rust-v0.172.0-alpha.2. The export is
one JSON object with profile, host_version, and native_notifications. An
optional supplementary_attributes array is informational. The manifest
specifies profile, host_version, thread_id, turn_id, expected_package,
expected_resource, project_skill_root, skill_contents_sha256_utf8, and
skill_contents_bytes_utf8. Use full POSIX locators in the manifest. A native
executor package alias needs a uniquely paired canonical reply to establish
its source ID, package path, and longest applicable root among the aliases
observed in that turn. Every reply used for this comparison must be one
complete legacy page. Observed roots and the minimum cost of distinct roots
in their implied earlier slots bound the shared alias budget. Select the
intended first turn outside this tool.

Only the two explicitly supplied JSON files are read. A match checks
only the legacy single-page structure (JSON string with skill_root) against
those inputs. The 524288-byte compact JSON cap is the tool ceiling. A direct
host call can have a smaller effective budget. The actual host budget,
active profile, and provenance require independent evidence. Discovery-v2
replies with installations and paginated reads are outside this profile.
"""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import os
from pathlib import Path
import re
import stat


PROFILE = "codex-skill-read-legacy-v1"
HOST_VERSION = "rust-v0.172.0-alpha.2"
MAX_FILE_BYTES = 16 * 1024 * 1024
# Pinned host: codex-rs/ext/skills/src/tools/mod.rs and aliases.rs.
MAX_HANDLE_BYTES = 2_048
MAX_PAGE_BYTES = 512 * 1024
MAX_ALIAS_ROOTS = 2_048
MAX_ALIAS_BYTES = 16 * 1024
ALIAS_LINE_OVERHEAD = len("- `` = ``")
# provider/executor.rs constructs skill://<id>/<path>. Relax the constraints
# on the unknown fields, while keeping the literal framing and UTF-8.
EXECUTOR_ALIAS_ROOT_FRAMING_BYTES = len("skill:///")
EXECUTOR_ALIAS_ROOT_CAPACITIES = (
    (EXECUTOR_ALIAS_ROOT_FRAMING_BYTES, 1),
    (EXECUTOR_ALIAS_ROOT_FRAMING_BYTES + 1, 2 * 128 - 1),  # Both placements of an extra slash produce one root.
    (EXECUTOR_ALIAS_ROOT_FRAMING_BYTES + 2, 3 * 256**2),  # Two bytes, three delimiter positions.
)
RAW_METHOD = "rawResponseItem/completed"
MANIFEST_FIELDS = {
    "profile", "host_version", "thread_id", "turn_id", "expected_package", "expected_resource",
    "project_skill_root", "skill_contents_sha256_utf8", "skill_contents_bytes_utf8",
}
EXPORT_FIELDS = {"profile", "host_version", "native_notifications"}
RESPONSE_FIELDS = {"resource", "contents", "skill_root", "next_cursor"}
CALL_METADATA = {"id", "status", "internal_chat_message_metadata_passthrough"}
OUTPUT_METADATA = {"id", "name", "namespace", "internal_chat_message_metadata_passthrough"}


class EvidenceError(ValueError):
    """Evidence cannot establish a match under the supported profile."""


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON member")
        result[key] = value
    return result


def reject_constant(_value):
    raise ValueError("non-standard JSON constant")


def parse_object(raw, reason):
    try:
        value = json.loads(raw, object_pairs_hook=unique_object, parse_constant=reject_constant)
    except (ValueError, RecursionError) as exc:
        raise EvidenceError(reason) from exc
    if not isinstance(value, dict):
        raise EvidenceError(reason)
    return value


def read_object(path, reason):
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        with os.fdopen(os.open(path, flags), "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise EvidenceError(reason)
            data = stream.read(MAX_FILE_BYTES + 1)
        if len(data) > MAX_FILE_BYTES:
            raise EvidenceError(reason)
        return parse_object(data.decode("utf-8"), reason)
    except (OSError, UnicodeError) as exc:
        raise EvidenceError(reason) from exc


def has_fields(value, required, optional=()):
    return isinstance(value, dict) and required <= value.keys() <= required.union(optional)


def identifier(value):
    return isinstance(value, str) and re.fullmatch(r"[!-~]{1,512}", value) is not None


def canonical_components(text):
    return all(part and part not in {".", ".."} for part in text.split("/"))


def literal_posix_path(value):
    # Preserve literal spaces and Unicode. Refuse paths with alternate URL or
    # cross-platform spellings rather than decoding or normalizing them.
    return (canonical_components(value)
            and not any(ord(c) < 32 or 127 <= ord(c) <= 159 or 0xD800 <= ord(c) <= 0xDFFF
                        or c in "\\?#" for c in value)
            and re.search(r"%[0-9a-fA-F]{2}", value) is None)


def full_locator(value):
    if not isinstance(value, str) or not value.startswith("skill://"):
        return None
    authority, separator, path = value.removeprefix("skill://").partition("/")
    # The root ID is opaque (for example, a selected plugin root "demo@1").
    if separator and literal_posix_path(authority) and literal_posix_path(path):
        return authority
    return None


def package_alias(value):
    name, separator, suffix = value.partition("/")
    match = re.fullmatch(r"[cer](0|[1-9][0-9]{0,3})", name)
    if separator and match and int(match[1]) < MAX_ALIAS_ROOTS and literal_posix_path(suffix):
        return name, suffix
    return None


def canonical_root(value):
    return isinstance(value, str) and value.startswith("/") and literal_posix_path(value[1:])


def check_profile(data):
    if (data.get("profile"), data.get("host_version")) != (PROFILE, HOST_VERSION):
        raise EvidenceError("unsupported_profile_or_host_version")


def validate_manifest(manifest):
    if not has_fields(manifest, MANIFEST_FIELDS):
        raise EvidenceError("invalid_installation_manifest")
    check_profile(manifest)
    if not all(identifier(manifest[field]) for field in ("thread_id", "turn_id")):
        raise EvidenceError("invalid_target_thread_or_turn")
    package, resource = manifest["expected_package"], manifest["expected_resource"]
    if not (full_locator(package) and full_locator(resource) and resource == package + "/SKILL.md"):
        raise EvidenceError("invalid_manifest_locator")
    if not canonical_root(manifest["project_skill_root"]):
        raise EvidenceError("invalid_manifest_installation_root")
    digest = manifest["skill_contents_sha256_utf8"]
    length = manifest["skill_contents_bytes_utf8"]
    if not (isinstance(digest, str) and re.fullmatch(r"[a-f0-9]{64}", digest)
            and type(length) is int and 0 < length <= MAX_FILE_BYTES):
        raise EvidenceError("invalid_manifest_content_fingerprint")


def turn_items(export, manifest):
    if not has_fields(export, EXPORT_FIELDS, {"supplementary_attributes"}):
        raise EvidenceError("invalid_export")
    check_profile(export)
    if not (isinstance(export["native_notifications"], list)
            and isinstance(export.get("supplementary_attributes", []), list)):
        raise EvidenceError("invalid_export")
    for notification in export["native_notifications"]:
        if not isinstance(notification, dict) or not isinstance(notification.get("method"), str):
            raise EvidenceError("invalid_notification")
        if notification["method"] != RAW_METHOD:
            continue
        params = notification.get("params")
        if not (has_fields(notification, {"method", "params"}, {"jsonrpc"})
                and notification.get("jsonrpc", "2.0") == "2.0"
                and has_fields(params, {"threadId", "turnId", "item"})
                and identifier(params["threadId"]) and identifier(params["turnId"])
                and isinstance(params["item"], dict) and isinstance(params["item"].get("type"), str)):
            raise EvidenceError("invalid_raw_item_notification")
        if (params["threadId"], params["turnId"]) == (manifest["thread_id"], manifest["turn_id"]):
            yield params["item"]


def skill_arguments(item):
    if not (has_fields(item, {"type", "namespace", "name", "arguments", "call_id"}, CALL_METADATA)
            and item.get("status", "completed") == "completed"
            and identifier(item["call_id"]) and isinstance(item["arguments"], str)):
        raise EvidenceError("invalid_skill_read_call")
    args = parse_object(item["arguments"], "invalid_skill_read_arguments")
    if not has_fields(args, {"package"}, {"resource", "cursor"}) or not isinstance(args["package"], str):
        raise EvidenceError("invalid_skill_read_arguments")
    if any(args.get(field) is not None and not isinstance(args[field], str) for field in ("resource", "cursor")):
        raise EvidenceError("invalid_skill_read_arguments")
    # The host bounds the supplied handles before it resolves aliases or
    # selects the implicit SKILL.md. The resulting URIs can be longer.
    for value in (args["package"], args.get("resource")):
        if value is None:
            continue
        try:
            size = len(value.encode("utf-8"))
        except UnicodeError as exc:
            raise EvidenceError("invalid_skill_read_arguments") from exc
        if size > MAX_HANDLE_BYTES:
            raise EvidenceError("skill_request_handle_exceeds_native_limit")
    return args


def paired_output(correlated, index):
    if len(correlated) < 2:
        raise EvidenceError("matching_response_missing")
    if (len(correlated) != 2 or correlated[0][0] != index
            or correlated[1][1]["type"] != "function_call_output"):
        raise EvidenceError("ambiguous_or_out_of_order_call")
    return correlated[1][1]


def executor_alias_package(suffix, args, correlated, index):
    # The pinned executor provider prefixes the absolute POSIX package path
    # with the selected root ID. The reply's resource carries that ID, while
    # skill_root supplies the package path but cannot identify its source.
    try:
        output = paired_output(correlated, index)
    except EvidenceError as exc:
        raise EvidenceError("uncertain_executor_alias") from exc
    authority, reply = complete_read_page(args, output)
    package_path = reply["skill_root"]
    source = f"skill://{authority}"
    package = source + package_path
    root_path = package_path.removesuffix("/" + suffix)
    if (root_path == package_path or not reply["resource"].startswith(package + "/")
            or (args.get("resource") is None and reply["resource"] != package + "/SKILL.md")):
        raise EvidenceError("uncertain_executor_alias")
    # The provider retains the slash when the selected root is the POSIX
    # filesystem root. Expansion trims it, but the allocation charges it.
    return package, source + (root_path or "/"), reply


def alias_budget_lower_bound(alias_roots):
    # Native allocation appends at roots.len(). A proven eN requires all
    # earlier executor slots. The parser bounds N before this loop.
    slots = max((int(name[1:]) for name in alias_roots), default=-1) + 1
    unseen = slots - len(alias_roots)
    # The paired executor evidence already proves the framing, byte length
    # and uniqueness of each observed root. It occupies one slot in its class.
    occupied = Counter(len(root.encode("utf-8")) for root in alias_roots.values())
    root_bytes = sum(size * count for size, count in occupied.items())
    for size, capacity in EXECUTOR_ALIAS_ROOT_CAPACITIES:
        available = capacity - occupied[size]
        if available < 0:
            raise EvidenceError("executor_alias_root_capacity_exceeded")
        assigned = min(unseen, available)
        root_bytes += assigned * size
        unseen -= assigned
    # The final relaxed class has room for all 2048 native slots, even
    # after accounting for known roots, so no longer class can lower the floor.
    return root_bytes + sum(len(f"e{index}") + ALIAS_LINE_OVERHEAD for index in range(slots))


def paired_main_read(items, manifest):
    selected = None
    expected_package = manifest["expected_package"]
    expected_resource = manifest["expected_resource"]
    by_call_id = defaultdict(list)
    for index, item in enumerate(items):
        if isinstance(item.get("call_id"), str):
            by_call_id[item["call_id"]].append((index, item))
    alias_roots = {}
    root_aliases = {}
    aliased_packages = set()
    for index, item in enumerate(items):
        if (item["type"], item.get("namespace"), item.get("name")) != ("function_call", "skills", "read"):
            continue
        args = skill_arguments(item)
        package = args["package"]
        resource = args.get("resource")
        reply = None
        if resource is not None and not full_locator(resource):
            raise EvidenceError("invalid_skill_resource_locator")
        if not full_locator(package):
            alias = package_alias(package)
            if alias is None:
                # The host can also fall back to visible names. A bare name
                # cannot rule out this installation with the frozen inputs.
                raise EvidenceError("unresolved_skill_package")
            if not alias[0].startswith("e"):
                continue
            name, suffix = alias
            package, alias_value, reply = executor_alias_package(suffix, args, by_call_id[item["call_id"]], index)
            root = alias_value.removesuffix("/")
            if alias_roots.setdefault(name, alias_value) != alias_value or root_aliases.setdefault(root, name) != name:
                raise EvidenceError("conflicting_executor_alias")
            aliased_packages.add((package, root))
        if resource is not None and not resource.startswith(package + "/"):
            raise EvidenceError("skill_resource_outside_package")
        if package != expected_package:
            continue
        is_main = resource in (None, expected_resource)
        if selected is None:
            if not is_main:
                raise EvidenceError("first_read_is_not_main_skill")
            selected = (index, item["call_id"], args, reply)
        elif is_main:
            raise EvidenceError("ambiguous_main_read")
    if alias_budget_lower_bound(alias_roots) > MAX_ALIAS_BYTES:
        raise EvidenceError("observed_executor_alias_budget_exceeded")
    # The host renders the longest applicable root. Check against roots
    # established by paired evidence anywhere in the selected turn.
    for package, root in aliased_packages:
        ancestor = package.rsplit("/", 1)[0]
        while ancestor != root:
            if ancestor in root_aliases:
                raise EvidenceError("executor_alias_not_longest_root")
            ancestor = ancestor.rsplit("/", 1)[0]
    if selected is None:
        raise EvidenceError("matching_skill_read_missing")
    request_index, call_id, args, reply = selected
    if reply is None:
        _, reply = complete_read_page(args, paired_output(by_call_id[call_id], request_index))
    return call_id, reply


def complete_read_page(args, item):
    # This profile can prove only one complete page with no request cursor.
    # A continuation needs snapshot/fingerprint evidence we do not support.
    if "cursor" in args:
        raise EvidenceError("input_cursor_present")
    if not (has_fields(item, {"type", "call_id", "output"}, OUTPUT_METADATA)
            and item.get("namespace", "skills") == "skills" and item.get("name", "read") == "read"
            and isinstance(item["output"], str)):
        raise EvidenceError("invalid_skill_read_response")
    response = parse_object(item["output"], "invalid_skill_read_response")
    if (not has_fields(response, RESPONSE_FIELDS) or not isinstance(response["contents"], str)
            or (response["next_cursor"] is not None and not isinstance(response["next_cursor"], str))):
        raise EvidenceError("invalid_skill_read_response")
    if response["next_cursor"] is not None:
        raise EvidenceError("response_incomplete")
    authority = full_locator(response["resource"])
    if not authority or not canonical_root(response["skill_root"]):
        raise EvidenceError("invalid_skill_read_response")
    if args.get("resource") is not None and response["resource"] != args["resource"]:
        raise EvidenceError("response_resource_mismatch")
    # serde_json::to_vec counts compact UTF-8, including escapes, metadata,
    # and the cursor. The export may reformat that JSON without changing it.
    try:
        page = json.dumps(response, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    except UnicodeError as exc:
        raise EvidenceError("invalid_response_content_utf8") from exc
    if len(page) > MAX_PAGE_BYTES:
        raise EvidenceError("response_exceeds_native_page_budget")
    return authority, response


def validate_target(response, manifest):
    if response["resource"] != manifest["expected_resource"]:
        raise EvidenceError("response_resource_mismatch")
    if response["skill_root"] != manifest["project_skill_root"]:
        raise EvidenceError("installation_root_mismatch")
    data = response["contents"].encode("utf-8")
    if len(data) != manifest["skill_contents_bytes_utf8"]:
        raise EvidenceError("content_length_mismatch")
    if hashlib.sha256(data).hexdigest() != manifest["skill_contents_sha256_utf8"]:
        raise EvidenceError("content_digest_mismatch")


def check(export, manifest):
    validate_manifest(manifest)
    items = list(turn_items(export, manifest))
    call_id, response = paired_main_read(items, manifest)
    validate_target(response, manifest)
    return call_id


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--export", required=True, type=Path, help="authorized JSON notification export")
    parser.add_argument("--manifest", required=True, type=Path, help="independently frozen installation and turn manifest")
    args = parser.parse_args(argv)
    result = {"matching_complete_project_read": False, "host_provenance_verified": False}
    try:
        export = read_object(args.export, "unreadable_or_invalid_export_json")
        manifest = read_object(args.manifest, "unreadable_or_invalid_manifest_json")
        call_id = check(export, manifest)
    except EvidenceError as exc:
        result["reason"] = str(exc)
    else:
        result.update(matching_complete_project_read=True, reason="matched_offline_evidence", call_id=call_id)
    print(json.dumps(result))
    return 0 if result["matching_complete_project_read"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
