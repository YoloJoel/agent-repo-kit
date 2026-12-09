#!/usr/bin/env python3
"""Reconcile a closed supervisor ledger with a separate handler/effect observation."""

import argparse
from collections import Counter
import json
from pathlib import Path

from supervisor import ABANDON_REASONS, TOOL_LIMIT, WALL_NS, unique_object


def require(condition, message):
    if not condition:
        raise ValueError(message)


def reconcile(records, observation):
    require(len(records) >= 2, "ledger is incomplete")
    start, close = records[0], records[-1]
    require(start["event"] == "start" and close["event"] == "closed", "ledger must be closed")
    begun = start["monotonic_ns"]
    deadline = start["deadline_ns"]
    require(type(begun) is int and type(deadline) is int and deadline - begun == WALL_NS
            and start["tool_limit"] == TOOL_LIMIT, "incorrect arm budget")
    allowed = {tuple(item) for item in start["allowed"]}
    reservations, grants, abandoned = {}, {}, {}
    rejected = 0
    previous = begun
    for record in records[1:]:
        stamp = record["monotonic_ns"]
        require(type(stamp) is int and previous <= stamp, "ledger is not monotonic")
        previous = stamp
        event = record["event"]
        if event == "reserved":
            attempt = record["attempt"]
            require(type(attempt) is int and attempt == len(reservations) + 1 <= TOOL_LIMIT
                    and stamp < deadline and (record["route"], record["tool"]) in allowed,
                    "invalid reservation")
            reservations[attempt] = stamp
        elif event == "entry_granted":
            attempt = record["attempt"]
            require(type(attempt) is int and attempt in reservations and attempt not in grants
                    and attempt not in abandoned
                    and stamp < deadline, "invalid handler grant")
            grants[attempt] = stamp
        elif event == "abandoned":
            attempt, reason = record["attempt"], record["reason"]
            require(type(attempt) is int and attempt in reservations and attempt not in abandoned
                    and reason in ABANDON_REASONS
                    and (reason not in ("not_sent", "denied") or attempt not in grants),
                    "invalid no-handler outcome")
            abandoned[attempt] = reason
        elif event == "denied":
            request = record["request"]
            reason = record["reason"]
            passes = {
                "deadline": stamp >= deadline,
                "tool_limit": request["op"] == "reserve" and len(reservations) == TOOL_LIMIT,
                "unsupported_route": request["op"] == "reserve"
                and (request.get("route"), request.get("tool")) not in allowed,
                "unknown_or_used_attempt": request["op"] in ("enter", "abandon"),
            }
            require(reason in passes and passes[reason], "invalid refusal")
            rejected += 1
        else:
            require(record is close, "unexpected or premature ledger event")

    unsettled = reservations.keys() - grants.keys() - abandoned.keys()
    require(close["unsettled"] == sorted(unsettled), "closure does not match open reservations")
    require(not unsettled, "reservation has no terminal evidence")
    require("reply_unknown" not in abandoned.values(), "handler permission reply is unknown")
    close_ns = close["monotonic_ns"]
    entered_grants = grants.keys() - abandoned.keys()
    require(isinstance(observation, dict)
            and observation.keys() == {"handler_entries", "effects", "transport"}
            and all(isinstance(rows, list) for rows in observation.values()),
            "invalid observation")
    transport = Counter()
    for item in observation["transport"]:
        require(isinstance(item, dict)
                and item.keys() == {"stage", "outcome"} and item["stage"] in ("reserve", "enter", "abandon")
                and item["outcome"] in ("not_sent", "reply_unknown", "denied"),
                "invalid transport observation")
        transport[item["outcome"]] += 1
    require(not transport["reply_unknown"], "caller observed an unknown reply")
    entries = {}
    for item in observation["handler_entries"]:
        attempt, stamp = item["attempt"], item["monotonic_ns"]
        require(type(attempt) is int and type(stamp) is int and attempt in entered_grants
                and attempt not in entries and grants[attempt] <= stamp < min(deadline, close_ns),
                "unmatched, duplicate or late handler entry (deadline or closure)")
        entries[attempt] = stamp
    require(entries.keys() == entered_grants, "handler grant has no observed entry")
    for item in observation["effects"]:
        attempt, stamp = item["attempt"], item["monotonic_ns"]
        require(type(attempt) is int and type(stamp) is int and attempt in entries
                and entries[attempt] <= stamp < min(deadline, close_ns),
                "unmatched or late effect (deadline or closure)")
    return {"status": "CONSISTENT", "reservations": len(reservations), "handler_entries": len(entries),
            "effects": len(observation["effects"]), "refusals": rejected,
            "handler_never_started": dict(Counter(abandoned.values())),
            "transport_outcomes": dict(transport), "formal_i4": "NOT_RUN"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    parser.add_argument("observations", type=Path)
    args = parser.parse_args()
    try:
        records = [json.loads(line, object_pairs_hook=unique_object)
                   for line in args.ledger.read_text(encoding="utf-8").splitlines()]
        observations = json.loads(args.observations.read_bytes(), object_pairs_hook=unique_object)
        report = reconcile(records, observations)
    except (OSError, TypeError, KeyError, ValueError) as exc:
        print(json.dumps({"status": "UNPROVEN", "formal_i4": "NOT_RUN", "reason": str(exc)}))
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
