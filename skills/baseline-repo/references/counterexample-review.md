# Challenge deciding conditions before final evidence formatting

Use the declared scope and actual source. This review is part of generation and uses the
authorized authoring model/strength; external acceptance remains independent and does not
replace the author's text. Where fresh contexts are available, give a reviewer the source and
drafts without the author's explanation or prior self-grades. Ask for findings only. Otherwise
perform a separate pass and name that limitation. Do not claim isolation from different labels.

First inspect the effective entries, calls and state writers, then compare the draft. Treat an
omitted deciding condition as an observable gap even when a normal-path example is correct.
For each public result or important side effect, check the applicable rows below. Use actual
source facts, not invented alternatives or a quota of synthetic issues.

| Obligation | Concrete source check |
| --- | --- |
| Input and initial state | Distinguish omitted arguments, explicit null-like values, empty and falsy values. Check the real defaults and fields established before the first operation. A factory, a configured object and a registered object may be different states. |
| Earlier veto and overlap | Trace from the public entry through every decision that can prevent the claimed event. Where reachable, choose a valid input satisfying two conditions at once. Selecting or invoking a handler does not establish that its callback/body executes. |
| History and identity | Repeat the operation on already-used state. Distinguish adding one entry from a final size of one, value equality from identity, returned aliases from copies, and in-place updates from replacement. |
| Failure and ownership | Follow the order of binding, writes, callbacks, later validation and return. State which component does or does not write. A missing post-failure write is not rollback of arbitrary callback effects. Include the observer that receives or loses the error. |
| Threshold and clock | Resolve strict/inclusive comparisons, disabled guards, units, clock selection and update order. A calculation after a callback may use a later state/time. Preserve errors from otherwise valid boundary values. |
| Wrappers and result shape | Inspect argument defaults/forwarding, actual target objects, successful return values/types and early-error results. Do not infer a wrapper's complete contract from a similar inner operation. |
| Repeated current promises | Compare Requirements, Scenarios and current support views for the same input domain. Check literal polarity, event order and exceptions to general claims. A correct paragraph does not cancel a contradictory THEN line. |

For an alleged contradiction, supply the exact draft quote, a fully specified reachable
stimulus, the claimed result, actual source result, and decisive source anchors. For an omission,
supply the stimulus and deciding fact that the Spec cannot determine. If a premise is absent
from the stimulus, report underdetermination instead of selecting a convenient state.

When source reasoning leaves a material ambiguity and a native isolated probe is available,
exercise the actual entry with a contrasting input. Use controlled local dependencies or the
repository's test fixtures. Do not alter business source, call live services, manufacture a
production state or confuse a helper's result with the public observer. Save the actual command,
output and exit status. An unavailable probe stays NOT_RUN; it does not authorize a guessed fact.

Return material findings and the actual inspected/uninspected range. Store them in an auxiliary
`focused_challenges` field of the existing source-audit attachment or existing behavior challenge
records; do not create another issue authority. Do not put a partial challenge in the formal
`passes` array or claim that it inspected all eventual sources/artifacts. Carry its findings
into the later complete source-first and source-recheck passes after the actual full review.
The author checks the evidence, revises new drafts, reconciles every current occurrence and
reopens affected paths. Accepted-contract conflicts need explicit disposition. Preserve the
original finding and unresolved gaps. A focused pass and an empty finding list do not establish
complete scope, independent acceptance, or semantic PASS.
