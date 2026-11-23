# Bounded generation pilot candidate

Status: engineering candidate, not generation-quality approval. The draft branch's
marketplace pins its frozen candidate payload for installer checks. The default
branch continues to publish the prior release while this candidate is tested.

The new baseline flow opens the full declared scope before polishing a capability.
`baseline work-packet` derives bounded source excerpts, omissions, pending work and
an incomplete draft seed from existing coverage and behavior records. It does not
write facts or change semantic review status. `--record` stores navigation progress;
unchanged observations move to other work without closing earlier gaps. Review
timestamp churn cannot restart an exhausted navigation pass.

Source analysis follows entry and input domain, earlier decisions, the local
predicate, propagation to the observer, and state/variant effects. Each draft gets
a local source challenge. Assertion gaps and final readback are consolidated after
all accessible capabilities have meaningful drafts. Existing strict completion and
independent prediction requirements remain in place.

Qualification uses fixed source revisions and two fresh weak-model replicates per
arm under the same wall-time budget. Strong independent reviewers assess frozen
candidates and never rewrite them. A separate unseen repository has its scope and
gates sealed before generation. The previously used repositories are regression
fixtures. Token use, actual local-provider equivalence and fully sandboxed blinding
are not claimed. Passing unit tests does not satisfy semantic or time gates.
