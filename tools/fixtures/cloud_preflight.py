"""Classify redacted I4/I5 receipt metadata from stdin without authenticating it."""

import json
import sys


MAX_INPUT_BYTES = 16 * 1024
OWNERS = {"public_fixture", "kit_author", "host_operator", "independent_evaluator"}
SOURCES = {
    "i4": {"simulation": "public_fixture", "evaluator_receipt": "independent_evaluator"},
    "i5": {
        "simulation": "public_fixture", "legacy_export": "host_operator",
        "reduced_trace": "host_operator", "raw_rollout_trace": "host_operator",
    },
}
REVIEW_SOURCES = {"i4": "evaluator_receipt", "i5": "raw_rollout_trace"}
GATES = {
    "i4": (
        "authorization", "independent_roles", "frozen_inputs_and_budgets",
        "wall_clock_stop", "tool_pre_dispatch_stop", "token_pre_dispatch_stop",
        "equivalence_and_boundary_controls", "ledger_complete", "sealed_data_stays_with_evaluator",
    ),
    "i5": (
        "authorization", "pinned_runtime_and_fixture", "capture_before_first_turn",
        "raw_bundle_complete", "first_turn_request_result_bound", "positive_and_negative_controls",
    ),
}
I4_V2_GATES = (
    "authorization", "independent_roles", "frozen_inputs_and_budgets", "fresh_v2_freeze",
    "wall_clock_stop", "tool_pre_dispatch_stop",
    "equivalence_and_boundary_controls", "ledger_complete", "sealed_data_stays_with_evaluator",
)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate metadata field")
        result[key] = value
    return result


def classify(lane, metadata):
    fields = {"source", "owner", "checks"}
    if lane == "i4":
        fields.add("protocol_version")
    if not isinstance(metadata, dict) or metadata.keys() - fields:
        raise ValueError("unexpected receipt field")
    gates = GATES[lane]
    if lane == "i4":
        protocol_version = metadata.get("protocol_version", 1)
        if type(protocol_version) is not int or protocol_version not in (1, 2):
            raise ValueError("unknown I4 protocol version")
        if protocol_version == 2:
            gates = I4_V2_GATES
    source, owner, checks = metadata.get("source"), metadata.get("owner"), metadata.get("checks", {})
    if source is not None and (not isinstance(source, str) or source not in SOURCES[lane]):
        raise ValueError("unknown receipt source")
    if owner is not None and (not isinstance(owner, str) or owner not in OWNERS):
        raise ValueError("unknown receipt owner")
    if (not isinstance(checks, dict) or checks.keys() - set(gates)
            or any(value is not None and type(value) is not bool for value in checks.values())):
        raise ValueError("invalid check metadata")

    missing = [field for field in ("source", "owner") if metadata.get(field) is None]
    blocking = []
    if source is not None and owner is not None and SOURCES[lane][source] != owner:
        blocking.append("owner_mismatch")
    if source == REVIEW_SOURCES[lane]:
        missing.extend(gate for gate in gates if checks.get(gate) is None)
        blocking.extend(gate for gate in gates if checks.get(gate) is False)

    preflight = "NOT_RUN"
    if blocking:
        preflight = "BLOCKED"
    elif source == REVIEW_SOURCES[lane] and not missing:
        preflight = "READY_FOR_REVIEW"
    row = {"source": source, "owner": owner, "preflight": preflight, "missing": missing, "blocking": blocking}
    if lane == "i4":
        row["protocol_version"] = protocol_version
    return row


def main():
    try:
        raw = sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)
        if len(raw) > MAX_INPUT_BYTES:
            raise ValueError("metadata too large")
        envelope = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
        if not isinstance(envelope, dict) or envelope.keys() - SOURCES.keys():
            raise ValueError("unexpected receipt envelope")
        receipts = {lane: classify(lane, envelope.get(lane, {})) for lane in SOURCES}
    except (UnicodeError, ValueError, RecursionError):
        print(json.dumps({"error": "invalid_receipt_metadata"}))
        return 2

    print(json.dumps({
        "receipts": receipts,
        "formal": {"i4": "NOT_RUN", "i5": "NOT_RUN"},
        "host_provenance_verified": False,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
