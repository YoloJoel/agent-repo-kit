#!/usr/bin/env python3
"""Independent local I4 dispatch budget, with a fail-closed two-step permit."""

import argparse
import json
import os
from pathlib import Path
import re
import secrets
import socketserver
import threading
import time

WALL_NS = 2700 * 1_000_000_000
TOOL_LIMIT = 100
MAX_MESSAGE = 1024
ROUTES = frozenset(("direct", "plaintext", "code_mode"))
TOOL_NAME = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
CALL_ID = re.compile(r"[!-~]{1,160}")
TICKET = re.compile(r"[0-9a-f]{32}")
ABANDON_REASONS = frozenset(("cancelled", "approval", "deadline", "native_stop",
                            "not_sent", "reply_unknown", "denied"))


def unique_object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate field")
        value[key] = item
    return value


def valid_request(request):
    if not isinstance(request, dict):
        return False
    if request.get("op") == "reserve":
        return (request.keys() == {"op", "route", "tool", "call_id"}
                and all(isinstance(request[k], str) for k in ("route", "tool", "call_id"))
                and request["route"] in ROUTES
                and TOOL_NAME.fullmatch(request["tool"]) is not None
                and CALL_ID.fullmatch(request["call_id"]) is not None)
    fields = {"op", "attempt", "ticket"}
    if request.get("op") == "abandon":
        if (request.keys() != fields | {"reason"} or not isinstance(request["reason"], str)
                or request["reason"] not in ABANDON_REASONS):
            return False
    elif request.get("op") != "enter" or request.keys() != fields:
        return False
    return (type(request["attempt"]) is int and 1 <= request["attempt"] <= TOOL_LIMIT
            and isinstance(request["ticket"], str) and TICKET.fullmatch(request["ticket"]) is not None)


class Budget:
    def __init__(self, ledger, allowed, clock=time.monotonic_ns):
        self.ledger = ledger
        self.allowed = frozenset(allowed)
        self.clock = clock
        self.lock = threading.Lock()
        self.attempts = {}
        self.stopped = False
        self.started = self.clock()
        self.deadline = self.started + WALL_NS
        self.last = self.started
        self.record("start", self.started, deadline_ns=self.deadline, tool_limit=TOOL_LIMIT,
                    allowed=sorted(self.allowed))

    def record(self, event, stamp, **fields):
        line = json.dumps({"event": event, "monotonic_ns": stamp, **fields},
                          separators=(",", ":"), sort_keys=True) + "\n"
        self.ledger.write(line)
        self.ledger.flush()
        os.fsync(self.ledger.fileno())

    def handle(self, request):
        if not valid_request(request):
            return {"status": "denied", "reason": "invalid_request"}
        with self.lock:
            if self.stopped:
                return {"status": "denied", "reason": "supervisor_stopped"}
            try:
                return self.decide(request)
            except OSError:
                # A potentially spent or partially logged permit cannot be retried.
                self.stopped = True
                return {"status": "denied", "reason": "ledger_unavailable"}

    def decide(self, request):
        stamp = self.clock()
        if stamp < self.last:
            self.stopped = True
            self.record("clock_regression", self.last)
            return {"status": "denied", "reason": "clock_regression"}
        self.last = stamp
        if request["op"] == "reserve":
            if stamp >= self.deadline:
                return self.deny(request, stamp, "deadline")
            if (request["route"], request["tool"]) not in self.allowed:
                return self.deny(request, stamp, "unsupported_route")
            if len(self.attempts) == TOOL_LIMIT:
                return self.deny(request, stamp, "tool_limit")
            attempt = len(self.attempts) + 1
            ticket = secrets.token_hex(16)
            self.record("reserved", stamp, attempt=attempt, route=request["route"],
                        tool=request["tool"], call_id=request["call_id"])
            self.attempts[attempt] = (ticket, "reserved")
            return {"status": "reserved", "attempt": attempt, "ticket": ticket,
                    "remaining_ns": self.deadline - stamp}
        attempt = request["attempt"]
        ticket, state = self.attempts.get(attempt, (None, None))
        if not ticket or state == "abandoned" or not secrets.compare_digest(ticket, request["ticket"]):
            return self.deny(request, stamp, "unknown_or_used_attempt")
        if request["op"] == "abandon":
            self.abandon(attempt, stamp, request["reason"])
            return {"status": "abandoned", "attempt": attempt}
        if state != "reserved":
            return self.deny(request, stamp, "unknown_or_used_attempt")
        if stamp >= self.deadline:
            self.abandon(attempt, stamp, "deadline")
            return self.deny(request, stamp, "deadline")
        self.record("entry_granted", stamp, attempt=attempt)
        self.attempts[attempt] = (ticket, "granted")
        return {"status": "entry_granted", "attempt": attempt, "remaining_ns": self.deadline - stamp}

    def abandon(self, attempt, stamp, reason):
        self.record("abandoned", stamp, attempt=attempt, reason=reason)
        self.attempts[attempt] = (None, "abandoned")

    def deny(self, request, stamp, reason):
        self.record("denied", stamp, request={k: v for k, v in request.items() if k != "ticket"}, reason=reason)
        return {"status": "denied", "reason": reason}

    def close(self):
        with self.lock:
            if not self.stopped:
                stamp = self.clock()
                if stamp < self.last:
                    self.record("clock_regression", self.last)
                else:
                    unsettled = sorted(key for key, (_, state) in self.attempts.items() if state == "reserved")
                    self.record("closed", stamp, unsettled=unsettled)
                self.stopped = True


class Handler(socketserver.StreamRequestHandler):
    timeout = 0.5

    def handle(self):
        try:
            line = self.rfile.readline(MAX_MESSAGE + 1)
            if len(line) > MAX_MESSAGE or not line.endswith(b"\n"):
                raise ValueError("invalid frame")
            request = json.loads(line.decode(), object_pairs_hook=unique_object)
            response = self.server.budget.handle(request)
        except (OSError, ValueError, RecursionError):
            response = {"status": "denied", "reason": "invalid_request"}
        try:
            self.wfile.write(json.dumps(response, separators=(",", ":")).encode() + b"\n")
        except OSError:
            # A disconnected caller consumes any committed reservation and gets no result.
            pass


class BudgetServer(socketserver.ThreadingUnixStreamServer):
    request_queue_size = TOOL_LIMIT


def serve(directory, allowed):
    directory.mkdir(mode=0o700)
    socket_path = directory.resolve() / "dispatch.sock"
    with (directory / "ledger.jsonl").open("x", encoding="utf-8") as ledger:
        with BudgetServer(str(socket_path), Handler) as server:
            socket_path.chmod(0o600)
            server.budget = Budget(ledger, allowed)
            print(socket_path, flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                server.budget.close()
    socket_path.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="new evaluator-owned directory, one per arm")
    parser.add_argument("--allow", action="append", required=True, metavar="ROUTE:TOOL")
    args = parser.parse_args()
    allowed = [value.split(":", 1) for value in args.allow]
    if any(len(item) != 2 or item[0] not in ROUTES or not TOOL_NAME.fullmatch(item[1])
           for item in allowed):
        parser.error("use an explicit known route and exact tool name")
    serve(args.directory, [tuple(item) for item in allowed])


if __name__ == "__main__":
    main()
