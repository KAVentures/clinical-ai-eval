# Later integrity concerns and supplementary evidence holds

A completed independent custody review is a fixed historical snapshot.
Even two favorable attestations at every planned site are not a
permanent clearance of the original evidence. An institution may
later learn that signing keys were compromised, a source journal was
incorrect, a reviewer was not independent, or external material is
unavailable.

Use the existing native lifecycle register for clinical incidents,
risk management, escalation and patient-safety actions. This extension
does not create another clinical incident register. It provides only
an administrative hold over the exact attached signed federation
research metadata. It cannot stop a live system, modify patient care,
withdraw regulatory authorization, certify key revocation, or invalidate
a separate clinical claim. The institution must independently manage
those responsibilities.

## Raise a concern

The association owner or an active administrator may explicitly place
a hold over one of its exact attached federation locks. The reason is
one of six closed categories:

- suspected_key_compromise
- source_integrity_concern
- source_unavailable
- reviewer_independence_concern
- external_custody_uncertain
- other_integrity_concern

Record the complete investigation material in separate approved private
custody and retain its exact digest. The native hold history stores
only the external basis digest, reason category, original signed report
commitment, association/lock identifiers, actor/role and sequence.
It does not store raw source records, site identifiers, keys, reviewer
statements, clinical descriptions or arbitrary free text.

Obtain the current association event head and hold history head
independently. The initial hold head is the 64-character all-zero digest.
The operator or administrator can retrieve the current hold history:

    python -m caeval.oversight_native_federation_custody_cli --workspace WORKSPACE --user OPERATOR hold-history --association ASSOCIATION --expected-head ASSOCIATION_HEAD --output PRIVATE/hold-history.json

For a previously retained hold head, add --hold-head HOLD_HEAD to
verify that exact checkpoint. Omitting it is an explicit current
history recovery, not verification against an independent prior head.

    python -m caeval.oversight_native_federation_custody_cli --workspace WORKSPACE --user OPERATOR raise-hold --association ASSOCIATION --expected-head ASSOCIATION_HEAD --hold-head HOLD_HEAD --lock-sha256 LOCK --reason suspected_key_compromise --basis-sha256 EXTERNAL_CONCERN_BASIS --confirm --output PRIVATE/raised-hold.json

The transaction checks active role, association owner/admin scope,
both exact heads, current nonwithdrawn association status, the native
federation lock roster and the original terminal signed report.
It appends a separately digest-pinned native administrative event.
Do not retry blindly after an uncertain output publication; retrieve
the current restricted hold history first.

The new event digest is the hold identifier. Multiple concerns may
remain open simultaneously, including concerns about different locks.
A duplicated still-open concern by the same actor with the same basis
and reason is rejected. A distinct investigation can be recorded
without overwriting the first.

## Effects on current metadata

While any hold remains open, the entire affected native supplementary
association is excluded from current supplementary suite and agent
computation projections. The existing committee service refuses new
sharing and suppresses previously released metadata from fresh views.
The manager's restricted view shows the number and category of active
concerns and current hold-history head. It does not show the external
investigation basis digest or any new clinical outcomes.

The native association can remain historically acknowledged, and its
canonical association event head is unchanged by a hold. Previously
frozen committee snapshots are not silently changed. An unresolved
original independent custody report remains a separate blocker.

No automatic external notifications are sent. The responsible institution
must communicate the concern, act on its clinical incident procedures,
and identify any downstream reliance on the affected evidence. Holding
the metadata does not establish that the clinical system is unsafe,
nor does it establish that continued clinical use is safe.

## Independent dismissal of an unsubstantiated concern

If the independently investigated concern is *not substantiated*, an
active administrator distinct from both the original reporter and the
association owner can explicitly record a dismissal. A separate external
investigation basis digest is mandatory and must differ from the original
concern basis. The software does not examine or validate the truth of
that external investigation. The authorized administrator must do so.

    python -m caeval.oversight_native_federation_custody_cli --workspace WORKSPACE --user INDEPENDENT_ADMIN dismiss-hold --association ASSOCIATION --expected-head ASSOCIATION_HEAD --hold-head CURRENT_HOLD_HEAD --lock-sha256 LOCK --hold-sha256 ORIGINAL_HOLD_ID --basis-sha256 EXTERNAL_DISMISSAL_BASIS --confirm --output PRIVATE/dismissed-hold.json

A dismissal is an append-only event, not deletion. Dismissing one hold
cannot clear any other concern. When the last hold is dismissed, the
previously permitted supplementary projection is no longer suppressed
by holds, but other existing gates still apply: an unresolved admitted
custody review, stale scope, terminal withdrawal, retracted publication
or other invalid evidence cannot be restored by dismissal.

Do not use dismissal for confirmed compromise, known incorrect evidence,
remediation of a genuinely affected original study or an inconclusive
investigation. Keep such concerns held and use the existing independent
administrative withdrawal when appropriate. For urgent situations the
ordinary withdrawal path remains available without this hold workflow.
A withdrawn association is terminal: no new holds or dismissals may be
recorded. Its undismissed historical concerns remain inspectable.

The concern journal is bounded to 32 events per association. The final
slot is reserved for recording a concern rather than dismissing one.
An exhausted journal cannot be reset. It does not block terminal
withdrawal; further investigation belongs in the approved external
governance process. This bound is a software resource limit, not a
recommended count of clinical incidents.

## Recovery, retention and threat boundary

The native hold event digest is checked against an audit entry containing
the exact association and event digest. Replay checks every sequence,
previous digest, actor role declaration, original terminal report
binding and the historical native association head at that audit
position. It verifies the actor was permitted at transaction time;
the audit log and role declaration do not cryptographically authenticate
the real-world identity, organizational independence or historical role.

Hold records participate in the existing complete custody registry
inventory, backup and maintenance checks. A separately retained
inventory checkpoint detects missing or altered event records, stale
heads and inconsistent audit linkage. The retention preview includes
the complete custody inventory digest and hold event count; a changed
hold history invalidates prior preview approval. Hold metadata is not
eligible for automated deletion.

This remains native database integrity plus independently retained
commitments, not a trusted external timestamp, a digitally signed
incident attestation, a remote key-status feed or tamper resistance
against an administrator who can replace every independent checkpoint.
Use approved encrypted storage and independent governance.

Software tests cover simultaneous concerns, role separation, exact
heads, original unresolved review preservation, stale retry, canonical
audit binding, terminal withdrawal, capacity, CLI recovery and
stopped-workspace backup/restoration. Actual execution of those tests
and independent hospital acceptance are still required.

    python -m pytest -q tests_unit/test_oversight_native_custody_holds.py tests_unit/test_oversight_federation_custody_review.py tests_unit/test_oversight_committee_release.py tests_unit/test_oversight_federation_acceptance.py

No real clinical data, clinical deployment or patient-safety result is
implied by a synthetic software test.
