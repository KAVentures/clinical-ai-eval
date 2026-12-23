# Retained cohort research handoff and reference revisions

Issue #160 §§2–3. This workflow consolidates the existing retained
cohort and its supplemental group routing, group integrity and source
lineage diagnostics. It also compares independently retained reference
snapshots against the same immutable evaluator artifacts. It does not
introduce a new scoring engine, another clinical risk ledger, a release
authorization, or another persistence system.

## Study stages and independently retained pins

Keep the original cohort design, collection inventory, evaluator design,
retained design, response plans and evaluator attempt sets. Freeze and
retain the pre-reference artifact lock as in the original workflow.
The same immutable lock remains mandatory when a physician reference
is attached, revised, or withdrawn.

The supplemental source lineage report needs only the reference-free
lock inputs. The group routing and group integrity reports additionally
need the canonical retained report and its independently retained pin.
These three diagnostics serve different purposes:

| Component | Evidence and denominator |
| --- | --- |
| Source lineage | All declared catalog entries and all citation-pair occurrences on known response plans |
| Group integrity | Deterministic citation defects, original binary reference labels, structural claim and coverage counts |
| Group routing | Original policy routes, known tasks and logical group-level routing event bounds |

A supplemental report digest alone does not establish that the component
was computed from the same immutable study. The consolidated handoff
independently replays every supplied component using the original pinned
inputs, and verifies that cross-component denominators agree. Do not copy
a digest from an untrusted artifact and treat it as an independent pin.
Retain approved evidence in governed custody.

## Freeze the handoff contract

Use the existing offline module:

    python -m caeval.citation_evaluator_cohort_retained_cli

The handoff-freeze command takes the original cohort design and pin,
evaluator design and pin, retained design and pin, plus --spec and
--out. The spec is an object containing exactly these fields:

    handoff_id
    protocol_sha256
    required_components
    research_only

The handoff identifier is a canonical token. The protocol pin is a
SHA-256 commitment to an operator-retained protocol. Required components
are a distinct list drawn from group_routing, group_integrity and
source_lineage. The research_only flag must be true. The contract binds
the cohort design and retained study design; it does not assert verified
prospective registration.

Protected studies use protected-handoff-freeze with the original split,
protected routing policy and retained design artifacts and their pins,
plus the protected study design and its pin. The protected scope is
distinct from an ordinary matched-cohort scope. A frozen handoff from
one scope cannot be replayed as a handoff for another.

## Report and verification commands

Handoff-report takes the original retained report inputs, including
the pre-reference lock and physician reference evidence, plus:

    --base-report
    --base-report-pin
    --handoff-design
    --handoff-pin
    --supplements
    --out

The supplements file is an object keyed by the supplied component
names. Each supplied component must contain exactly a receipt and
receipt_sha256. An omitted key means the component was not supplied;
a null or malformed supplied component is refused. A supplied
component with a wrong pin is refused even when optional.

The corresponding handoff-verify command additionally requires the
handoff receipt and receipt-pin. It reconstructs the complete handoff
from the original evidence rather than accepting a projected summary
as authoritative. Protected-handoff-report and protected-handoff-verify
use the protected report arguments, including the original separation
audit and pin. The source lineage supplement independently replays
the reference-free protected lock without consuming reference labels.

The operator can supply only some diagnostics. A missing required
component is explicitly listed; all_required_components_replayed
is false. Optional components that are missing do not prevent
required-component replay, but all_supported_components_replayed
remains false. An empty requirement list is permitted and cannot
be interpreted as a complete evidence inventory. Supplied malformed
components are not silently downgraded into absent components.

## Cross-component reconciliation

The original retained report must independently replay first. For
each target arm, the handoff verifies:

- The planned response and known task-roster response counts.
- The exact original reference attachment status distribution.
- Group routing's per-domain known task counts and all policy route
  counts, with the combined domain equal to the sum of original
  coverage and source task route counts.
- Group integrity's known semantic task counts, complete citation
  denominator and deterministic excluded-pair counts.
- The binary reference marginals for every original evaluator and
  each domain, against the independently replayed integrity counts.

The original response roster, group identity, plan status, reference
association and task counts are also checked cell by cell against
the integrity projection. The lineage projection must retain the
same cell roster and plan status. An unknown response plan has null
catalog, citation and currency counts, rather than fabricated zeros.
Known catalog counts must reconcile to all current, noncurrent and
missing citation-pair occurrences.

When both integrity and source lineage are supplied, every known
response cell's complete citation counts, catalog counts and
currency-state counts must agree. When both group routing and group
integrity are supplied, their declared-group denominators and
complete/no-known-response-plan counts must agree. Missing diagnostics
leave the corresponding reconciliation checks null or explicitly
unchecked; they are not zero defects.

The protected report keeps qualification and external views separate.
It verifies the same partition roster, excluded nonprotected counts
and separation diagnostic status. Reference-free lineage cannot by
itself certify that the separation attestation was replayed; that
status comes from the original protected report and reference-based
diagnostics.

The handoff is a restricted metadata receipt. It includes independent
component commitments, checked denominator summaries and explicit
component missingness. It does not include raw case text, source text,
raw evaluator responses or reviewer notes. Small counts and digests can
still be sensitive; do not treat the projection as anonymized.

## Historical physician-reference revisions

The separate reference revision report compares two retained reports
produced from exactly the same pre-reference artifact lock. This
isolates reference changes from changed response plans, changed
evaluator outputs or changed policy routes.

Prepare previous and current snapshot files. Each snapshot contains:

    evidence
    receipt
    receipt_sha256

Evidence is the original canonical cohort reference evidence array.
The receipt and pin are the independently retained original matched
or protected report. A snapshot with no reference evidence must still
have its canonical report, generated against the original artifact
lock. Both reports are independently replayed before any comparison.

The reference-revision command uses the original verify-lock inputs,
plus --previous, --current and --out. Verify-reference-revision adds
the generated receipt and receipt-pin. Protected-reference-revision
and protected-verify-reference-revision also require the original
access inventory, attestations, as-of cutoff, separation receipt and
separation pin. Both snapshots must replay against that same
separation audit. They cannot introduce a new partition or a
different collection design.

For each eligible original task, the report uses the canonical
adverse, nonadverse or unknown binary label in both snapshots. The
nine mutually exclusive transition classes distinguish unchanged
labels, newly resolved adverse/nonadverse labels, lost adverse/
nonadverse labels, and reversals between adverse and nonadverse.
An unknown label is the actual recorded reference state in this
revision diagnostic, not an imputed negative or positive.

Reference attachment statuses and actual supplied report hashes are
tracked separately. A physician can change a declared review basis,
submission or report without changing any binary reference labels.
Such a commitment change must remain visible.

For each original evaluator prediction and policy route, conditioned
transition counts hold that outcome fixed. Both previous and current
marginals are reconstructed with the existing evaluator and routing
metric engines and must exactly match their original reports.
Unknown response task rosters remain unknown in both snapshots.
If evaluator artifacts change, the original lock cannot replay and
the revision comparison refuses to mix the two evidence histories.

## Declared-group revision views

Per target arm, group diagnostics count each observed change event
once per declared group, not once per task. The endpoints are any
binary label change, any newly resolved label, any lost label,
any determinate label reversal and each direction of reversal.

Coverage and source tasks are counted separately. The combined
domain counts the union of group events and sums the number of
observed task events. A missing response plan cannot erase a known
group event; a conservative outer range allows an additional event
on an unknown response task roster. These outer bounds do not assert
that any event actually occurred on an unavailable plan.

Every planned group remains in the denominator, even when it has
no known response plans. Declared groups are not necessarily
independent encounters. Target arms and protected partitions are
not pooled as if they were independent observations.

## Validation boundary

Synthetic regression tests cover complete and missing supplemental
components, incorrect independent pins, cross-component count drift,
protected partition boundaries, missing reference labels, unchanged
versus revised reviewer commitments, reference withdrawals and
reversals, fixed-outcome marginals, group-level denominators,
exclusive private publication, and CLI replay.

The preceding Python 3.11 CI run reported 3,240 passing tests, 2
skipped and 3 failures. The three failures shared one synthetic
fixture that accidentally omitted a mandatory nonprotected partition.
The fixture is corrected by adding a separate nonprotected group
with two unavailable responses and rebuilding its pinned designs
and collection inventory. Production separation validation remains
unchanged. The correction and new tests must be confirmed by CI.

A fully replayed handoff or a changed reference is not proof of
clinical correctness, reviewer independence, chronological ordering,
actual provider execution, verified source authenticity, patient
outcomes or institutional authorization. Neither historical reference
is automatically selected as truth or superseded. No model or
policy is clinically qualified or selected by this workflow.
