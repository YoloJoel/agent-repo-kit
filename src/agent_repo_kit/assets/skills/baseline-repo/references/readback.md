# Freeze predictions before source adjudication

Before the final round, complete the accessible draft across the declared responsibility map and
confirm source/test roots, required check mappings, Verification modes and native strict format.
Use automated, manual or external Verification; a source audit is evidence, not a fourth mode.
Keep genuine assertion/execution gaps and failed required checks. These checks reduce avoidable
input changes; they do not require semantic readiness or justify downgrading a verification mode.
Challenge source locally while drafting; a new reader session after each small batch is optional.

1. Prepare source-case questions with `baseline readback-questions > questions.json`.
   It copies every recorded source_case stimulus literally with stable IDs, without outcomes or
   source anchors. To include material Scenario/alternative questions, write
   `{"questions":[{"id":"...","stimulus":"..."}]}` and pass that file with `--document`.
   Before opening a round, the examiner can add an optional `outcome_fields` list to any
   question, including one generated from a source case. For example, a CLI question can declare
   `["code", "stdout", "stderr"]`. Choose observable channels from the question or public interface.
   Enter field names only. Do not copy answer values or infer a field list from a private result.
   Both `expected` and any supplied `observed` must then use exactly those top-level keys.
   Values may be any JSON type. To observe a return value whose own keys vary, use a stable
   envelope such as `["result"]` and put the entire return value inside it.
   Questions without this list accept the existing typed output forms. Ambiguous predictions
   and unknown observations can still be recorded without guessing a value.
   The helper does not discover missing source cases or infer deciding stimuli.
   Run `baseline readback-open --id <round-id> --document <questions.json> --reviewer <examiner>`.
   It preflights exact source-case coverage before a model call, retaining distinct cases even
   when they share stimulus text. For a deliberate local round use `--allow-partial`; omitted
   stimuli remain frozen gaps and whole coverage stays PENDING. Do not narrow observations just
   to clear a gap. A changed/stale map requires reconciliation before opening.
   Default mode is `same-agent-separate-pass`. Use `--mode separate-context-attested` only when
   that actually occurred; different names and files cannot establish isolated model contexts.
2. Give the reader only the returned reader.json (questions, frozen current Specs and the
   source-free response contract, without Baseline link lines). Its contract describes the exact
   output envelope and available premise selectors; it contains no expected answers or selected
   premises. The reader writes the draft only. The author records it using the actual distinct
   reader/context identity when separate-context-attested applies; do not rename the author to
   manufacture independence. Never use a source reviewer as a fresh Spec-only reader. If no
   unused context exists, use the honest same-agent-separate-pass fallback only when the task
   does not require independent readback; otherwise retain the independence gate as pending
   while continuing unaffected work.
   Do not show source outcomes, tests, evidence or earlier answers. Inspect
   referenced current requirements as part of the frozen input. This is a process boundary,
   not an OS sandbox. Record unavoidable context leakage in the audit/quality trial.
3. Write the reader's draft to the returned `prediction_draft` path, never the reserved
   `predictions.json`. The reader writes `{"answers":[{"id":"...","status":"predicted","expected":false,
   "premises":[{"path":"openspec/specs/.../spec.md","quote":"exact deciding text"}]}]}`.
   Quote the complete selected Scenario content, including multiline conditions and tables, plus
   deciding clauses from its owning requirement; citing an output word is insufficient.
   Alternatively select `{"path":"openspec/specs/.../spec.md","requirement":"REQ-ID",
   "scenario":"Exact Scenario name"}`. The recorder copies the owning declaration and complete
   selected Scenario only from frozen reader.json, retaining original whitespace and submitted
   choices. Without `scenario`, it copies the complete Requirement. Select other deciding
   requirements explicitly. Unknown/duplicate choices fail; the command never changes a prediction,
   selects relevant premises for the reader or infers entailment. Literal quotes remain supported.
   If multiple outputs satisfy the Spec, use `status: ambiguous` and describe `missing` instead
   of guessing. Freeze with `baseline readback-predict --id ... --document <prediction_draft> --reviewer ...`.
   The command records the complete validated envelope and receipt together. A raw draft at a
   reserved path is not a frozen prediction; preserve it and start a new round if that collision
   occurred. Do not fabricate recording metadata or retroactively claim an answer was frozen.
4. Reopen source and trace the same stimulus to the actual observable endpoint. Record answers
   with id, status (entailed/ambiguous/contradicted/source-unknown), reason, observed typed output,
   and evidence anchors (path/reference/role/explains). An entailed judgment requires BOTH a
   sufficient textual rule and source agreement. A correct guess is still ambiguous. Use
   the returned `judgment_draft` path and
   `baseline readback-judge --id ... --document <judgment_draft> --reviewer ...`.
5. Inspect `baseline readback-status`. A stage cannot be overwritten. If the Spec/source changes,
   open a new round after repairing it. Old rounds remain available with `--id`; the newest opened
   round is active, so old stale rounds neither disappear nor permanently block a new completed one.
   Missing source-case questions, missing predictions and unresolved judgments stay pending.
   New records require valid stage receipts bound to the complete opening manifest, reader input
   and recorded answers; valid legacy envelopes remain readable. These checks
   validate consistency and claimed order, not signatures or isolation from a writer with full access.
   All frozen source/Spec changes currently expire a round, even when a change appears unrelated.
   Opening a replacement round does not itself require a second model session: if reader.json is
   byte-identical, the prior answer document can be recorded with the actual original reader
   identity. Retain its origin, original recording time and reason for reuse in the audit; the new
   record's time is the resubmission time. Re-adjudicate against current source. Changed reader
   inputs need new predictions, and leaked/unrecorded drafts cannot establish prior independence.

After recording judgments for a current round, avoid retyping acceptance answers and hashes. In each current
unit, explicitly select questions and actual Scenario names:
`"readback_bindings": [{"question":"Q-ID", "scenarios":["Actual Scenario name"]}]`.
Run `baseline behavior-bind-readback --document <inventory> --id <round-id>`.
It materializes acceptance_cases from frozen predictions/judgments and the actual Scenario bytes.
The unit and judge must share a decisive branch/effect anchor; if more than one matches, select
`source_reference` explicitly in that binding. Review the question-to-unit association yourself.
Incomplete Scenario premises, stale rounds or non-entailed answers cannot be bound. Existing
hand-authored cases are preserved and require deliberate migration; the helper will not overwrite
them. Its PASS means copied evidence only; run behavior-record after actual unit review. Frozen
record edits invalidate the binding. Old inventories and manually recorded cases remain supported.
Select only entailed questions. Unselected ambiguous or source-unknown answers keep the round
PENDING and allow verified selections to bind. A contradicted judgment still blocks binding. Other unasked source cases keep whole-scope status
PENDING without invalidating that round's valid local bindings. A successful local binding never
closes those missing cases or establishes completion of the repository.

For manually recorded behavior-inventory acceptance_cases, retain `premises` as exact strings in that requirement
and bind each covered Scenario with `{name, sha256}` from the complete Scenario block (trimmed,
UTF-8 SHA256). `spec_scenarios` is the reference implementation; changing WHEN/THEN/table content
invalidates the binding. These links prevent stale/omitted reviews; they do not mechanically
prove natural-language entailment. The frozen readback and actual reviewer remain necessary.

Do not treat status PASS as semantic certification or model-isolation proof. Product evaluation
separately compares actual manual/Kit runs on an independent denominator, frozen stages and costs.
