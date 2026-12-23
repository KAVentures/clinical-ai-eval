# Protected research committee metadata release

Protected research is restricted by default. Attachment and independent
acknowledgement do **not** make a study available to the procurement committee.
An active administrator must explicitly release an allowlisted metadata
projection from the exact acknowledged buyer-plan association.

## Workflow

1. Complete the protected replay association and independent administrator
   acknowledgement. For a linked physician study, follow
   [the prospective study replay bridge](PROTECTED_STUDY_REPLAY_BRIDGE.md).
2. Open the protected research evidence page for the saved buyer plan.
3. Choose **Release committee metadata**, supply the digest of the governed
   sharing basis, and confirm the explicit release. The service checks the
   current acknowledged event head and native buyer scope in a transaction.
4. Open the committee lifecycle evidence view. Only the exact buyer plan,
   candidate identifier, version, provenance category and counts of replay
   computation jobs by status are visible. These are not clinical outcome
   counts, independent patient counts or safety metrics.
5. Freeze a committee snapshot through the existing committee workflow.
   The projection is recorded as supplementary metadata only. It cannot
   satisfy a canonical clinical suite or confer decision/deployment authority.
6. If sharing is no longer appropriate, use **Retract committee metadata**
   with an explicit retraction basis. Retraction is terminal. Future committee
   snapshots suppress the projection; existing frozen snapshots and exports
   cannot be recalled by this software. The administrator must govern
   recipients and downstream copies separately.

## Boundaries and integrity

The publication receipt stores the exact acknowledgement pin and administrator
sharing basis in restricted native storage. The public-facing committee view
does not include the association digest, event head, package digest, target
runtime identity, job identifiers, source records, reference responses,
reviewer identities, result payloads, private keys or sharing-basis digest.

A new committee snapshot suppresses counts when the original association
is withdrawn or the buyer scope is stale or unavailable. It shows an explicit
unavailable state when the release inventory cannot be checked, rather than
silently treating missing records as successful. The portable committee
validator enforces the same projection allowlist and authority ceiling, but
does not independently verify the scientific source from a committee export.

Native backup and retention checks verify original association history,
release and retraction receipts, matching audit entries and their order.
They retain immutable metadata and do not implement automatic deletion.
External study/source custody and independently retained checkpoints remain
separate. Native audit order is not a trusted external timestamp, and local
hashes do not prove external authorization or actor identity.

This release applies to authorized institutional committee users, not public
publication. It is not a replacement for institutional privacy review,
independent scientific validation, or a governed clinical safety decision.
