# I4 v2 supervisor and pinned Codex evaluation overlay

This is an evaluation-only candidate. The local public tests use synthetic handlers. Formal I4/I5 remain NOT_RUN. See the [I4 v2 protocol](../../docs/iterations/i4-i5-cloud-preflight.md#4-i4-独立评估交接).

## What this slice verifies

The evaluator starts a fresh supervisor for each arm. The supervisor owns the monotonic clock, durable ledger and all 100 reservations for that arm. Its interval is 2700 seconds. Each request crossing the dispatch boundary receives its own attempt ID; the call ID is an evidence label. Committed reservations remain spent after failures. A one-use ticket gates entry, and the supervisor rechecks the deadline after intervening waits. The client treats errors, malformed replies, stale replies and missing configuration as denials. The supervisor writes no ticket or tool payload into the ledger.

The pinned Codex patch reserves after registry/payload selection and before the live environment resolver, pre-tool hook or Guardian review. It rechecks at the single `CoreToolRuntime::handle` boundary in the pinned registry. This preserves upstream approval and stop logic. The common path does not depend on a hook payload and includes direct and code-mode calls that reach that registry. Registered MCP handlers are explicitly denied by this evaluation overlay. Only an evaluator-supplied route/tool pair may receive a reservation. [Pinned upstream dispatch](https://github.com/openai/codex/blob/2d42293d1d32079068f1e4ed8aa70fdbf146ec01/codex-rs/core/src/tools/registry.rs)

The supervisor's entry grant is a decision, and the Rust tracing marker is a separate claimed handler entry. A reviewer also needs independent effects. The reconciler checks an evaluator-supplied observation with `handler_entries` and `effects` arrays of `{"attempt": 1, "monotonic_ns": 123}` objects. Use observations on the same monotonic clock as the supervisor. The observation also needs an explicit `transport` array of `{"stage":"enter","outcome":"denied"}` objects (empty only when the independent capture saw no such outcomes). The valid stages are reserve, enter and abandon. Entry and effect timestamps must be strictly earlier than both deadline and ledger closure, including when the evaluator closes early. An unmatched or duplicate entry, unmatched or late effect, unknown reply, unclosed ledger or reservation without terminal evidence gives UNPROVEN. CONSISTENT describes ledger reconciliation and leaves formal I4 NOT_RUN.

## Public offline check

From the Kit root:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tools/i4_codex -p 'test_*.py' -v
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p test_i4_budget_preflight.py -v
```

For an independently observed synthetic handler, the evaluator runs the supervisor in its own process and a new private directory. For example, the following uses a fictional handler name and enables no Codex handler.

```sh
python3 tools/i4_codex/supervisor.py "$NEW_ARM_ROOT" --allow direct:public-plan
# After closing the supervisor normally with SIGINT, from another terminal:
python3 tools/i4_codex/reconcile.py "$NEW_ARM_ROOT/ledger.jsonl" "$INDEPENDENT_OBSERVATIONS"
```

The socket protocol uses one bounded newline-terminated JSON request per connection. A reserve request carries `op=reserve`, `route`, `tool`, and `call_id`. An enter request carries `op=enter`, `attempt`, and the returned `ticket`. Only a fresh matching `entry_granted` permits the subsequent attempt to enter. A known no-handler outcome uses a separate one-shot `op=abandon` with attempt, ticket and reason. A cancelled future sends this settlement on a best-effort basis; shutdown or missing settlement leaves the reservation open in the closed ledger. The supervisor records a deadline refusal for an authenticated waiting permit even if the caller fails to read the reply. Neither settlement nor refusal refunds a slot.

The adapter distinguishes `not_sent` before any write attempt, `reply_unknown` after a write attempt without a valid response, and `denied` for a parsed explicit refusal. It never retries a reservation or entry. An explicit refusal or failed transport may still require one distinct abandonment for a previously known reservation; the abandonment itself is never retried. Uncertain entry replies and unknown calls without a known reservation remain unproven even when the ledger has no observed handler. A cancelled reserve future records `not_sent` before its write is polled and `reply_unknown` after attempting a write. An accepted abandonment emits `outcome=succeeded` with independent `no_handler_reason`. Include only actual transport failures in the observation's `transport` array. Capture both INFO and WARN events from `kit.i4.dispatch`; if that capture is incomplete, report UNPROVEN. Do not log tickets or use this socket as a general service.

## Standalone Rust adapter fixture

The fixture compiles the exact `budget_gate.rs` with only host type stubs. It uses Unix sockets and requires no Codex build, provider or model. Use the fixed Rust/Cargo 1.99.1. If the small standalone lock's crates are missing, fetch that public lock separately via `cargo fetch --locked`; the upstream Codex lock is untouched.

```sh
fixture=tools/i4_codex/adapter_fixture
export CARGO_TARGET_DIR="$NEW_FIXTURE_OUTPUT"
cargo build --locked --offline --manifest-path "$fixture/Cargo.toml"
cargo test --locked --offline --manifest-path "$fixture/Cargo.toml"
python3 "$fixture/run.py" "$CARGO_TARGET_DIR/debug/kit-i4-adapter-fixture"
```

The socket cases check one failed entry exchange and one confirmed settlement for each definite non-send and explicit denial, plus dropped reserve futures before the first write and after the peer has read the request. A fixture assertion forbids handler entry and checks for unexpected repeated requests. This tests the adapter protocol and lifecycle only.

## Prepare and compile on the authorized Mac

Use a disposable Git checkout of official Codex 0.174.0 commit `2d42293d1d32079068f1e4ed8aa70fdbf146ec01`, native Apple Silicon Rust/Cargo 1.99.1, and the existing public dependency cache. Supply a local directory with the checksum manifest, archive and binding for `ptrcomp_sandbox_release_aarch64-apple-darwin` from the [official V8 v152.2.0 release](https://github.com/openai/codex/releases/tag/rusty-v8-v152.2.0). The helper verifies the manifest against the pinned upstream digest and verifies both staged files before setting the two V8 override paths. It performs no asset downloads. Use the approved network restrictions for the build process and its children. Cargo offline mode alone does not enforce those restrictions.

The original `codex-rs/Cargo.lock` SHA-256 is `cb9b7cac8bed0ce58befec281079723f6a2f270b985c42fdc8877f4a93071edd`. The release Bazel path synchronizes workspace versions before build. This helper uses the same Cargo operation with `--offline` only in a fresh subordinate build checkout. It accepts exactly the 182 workspace version changes from `0.0.0` to `0.174.0`, with the complete remaining lock structure identical, and requires the independently observed SHA-256 `159847a9a6d4ab06688dde5111aba7bc3f10b8fa8e678b5e2ef56d690148d366`. The input checkout keeps its original lock. [Pinned upstream synchronization step](https://github.com/openai/codex/blob/2d42293d1d32079068f1e4ed8aa70fdbf146ec01/.github/actions/build-bazel-release/action.yml#L20-L24)

```sh
python3 tools/i4_codex/prepare.py check "$UPSTREAM_COPY"
python3 tools/i4_codex/prepare.py prepare "$UPSTREAM_COPY"
python3 tools/i4_codex/prepare.py build "$UPSTREAM_COPY" \
  --output "$NEW_BUILD_OUTPUT" --v8-dir "$VERIFIED_V8_DIR"
"$NEW_BUILD_OUTPUT/verified/aarch64-apple-darwin/debug/codex" --version
```

The build uses the dev profile and the locked Apple Silicon target. It checks the exact staged archive and binding paths immediately before and after Cargo build, including on Cargo failure, and rechecks the derived lock and overlay. The successful receipt and executable are flushed in a private staging directory and presented together by renaming it to `verified/`. A receipt write or publication failure leaves no executable at the final path. Keep `verified/build-receipt.json` with the build log. It records both lock identities, the V8 digests, the target, profile, toolchain, attempted commands and exits, and the binary hash. When writable, the output root may contain a separate failure diagnostic. Keep this evaluation binary separate from everyday Codex. Full native handler coverage and the real 2700-second deadline still require independent evidence.

## Readiness blockers

Do not launch a production or formal evaluation from this slice. The following still need authorized independent host evidence:

- Confirm the compiled handler path on public model-free fixtures, including no-hook and nested routes, and reconcile physical effects. Native Codex can reject duplicate IDs before the registry; the supervisor tests show independent accounting for requests it actually receives.
- Establish evaluator custody with a dedicated host identity and evaluator-owned mount for the socket, ledger and observer. Bind a peer identity to the expected binary and arm, then use a public negative control to show another caller and candidate filesystem cannot reach evaluator resources. A caller able to open the socket is not authenticated as a Codex handler by these messages alone.
- After the second permit and before the actual handler, exercise a deliberately delayed continuation, including the deadline-equal case, and independently time handler entry and effects. Use an evaluator-controlled execution-unit kill and join, then check for delayed descendant effects after closure. The current exchange and tracing marker do not prove the final nanosecond boundary.
- Inventory provider-hosted tools, external execution and paths outside the registry, including effects inside an already-started handler or pre-tool hooks. Add an evaluator launch deny inventory for non-registry routes and verify it with public negative controls before opening any route. This patch explicitly refuses registry MCP; it cannot intercept a provider path outside the registry.
- On the independent host, verify full real 2700-second termination of all in-flight execution units and descendants, and matched wide-budget equivalence and tight-limit controls under the existing approvals.
