# Supplementary protected research in the native programme gap view

The existing programme evidence-gap screen remains the canonical
administrative source of planned requirements, missing suites and
follow-up work. The separate protected research subsystem has exact
buyer-plan associations, independent acknowledgements, custody reviews,
later holds and terminal withdrawals. This integration allows an
authorized institution user to see both in one browser workflow without
merging their distinct evidence or claim semantics.

Open the existing programme evidence-gap screen:

    /unified-assessment-gaps?id=PROGRAMME_ID

No new HTTP write route, account type, database ledger, evaluator,
scientific estimator, or clinical claim authority is introduced.

The native service calls the same canonical gap projector as the
existing portable handoff. In the same native database transaction it
reads the exact frozen programme roster and current authorized protected
metadata, using the existing canonical association, custody and suite
projection services. Each plan is matched to its exact saved current
buyer plan, not merely a candidate name or version.

The restricted context contains plan and suite identifiers already in
the canonical gap view, counts of visible association states, counts of
currently shareable acknowledged associations and counts of blocked
acknowledged associations. Each required suite displays the unchanged
canonical condition and the current supplementary computation-reference
counts by computation state. It contains no association, job, package,
lock, reviewer, site or patient identifiers or original result payloads.

Administrators see workspace associations; operators see only their own
associations. Other roles cannot access this screen. The normal protected
details link still applies the existing native role and owner checks.

An unacknowledged, withdrawn or stale association cannot contribute
current references. An otherwise acknowledged association with an
unresolved custody review or active hold is counted as blocked and
excluded from the current supplementary reference counts. A stale
programme has no current context. Missing or corrupt ledger metadata
does not become a zero count: the protected context is explicitly
unavailable while the canonical gap report remains visible. Partial
visible metadata is distinguished from a complete verified inventory.

The same job may relate to more than one canonical suite. Counts are
administrative references, not independent samples, study counts,
clinical event rates or proof of valid evidence. A recomputed job means
the recorded research calculation was reproduced; it does not mean the
underlying clinical source is valid or the result favorable.

The current context digest binds its exact restricted projection to the
canonical gap report digest. It does not claim that external source
packages were replayed during the view or that historical identities
were authenticated. Existing version-one portable gap handoff and
longitudinal review formats remain unchanged, and do not export this
new context. Committee publication remains a separate explicit
governance operation. No automatic requirement satisfaction, deployment
authority or live clinical action is added.

Tests cover exact programme binding, owner isolation, independent
acknowledgement, active holds, dismissal, withdrawal, corruption,
stale programme and unchanged portable handoff. Full native execution
and independent clinical/security review remain release gates.

    python -m pytest -q tests_unit/test_oversight_gap_context.py tests_unit/test_unified_evidence_gaps.py tests_unit/test_institution_gap_handoff.py tests_unit/test_oversight_native_custody_holds.py
