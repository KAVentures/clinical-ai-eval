# Retained research investigation inventories and inspection worklists

This workflow extends the retained citation cohort research receipts from
issue #160. It provides restricted, reproducible investigation metadata
for operators who need to inspect gaps in collected research evidence.
It does not perform autonomous clinical review, remediation, release,
patient prioritization, or institutional approval.

## Evidence boundary

The original cohort design, collection inventory, evaluator design,
retained design, response plans, attempt sets, artifact lock and reference
report remain authoritative inputs. For protected research, the original
split and protected policy designs, access and attestation inventories,
cutoff and separation receipt must also replay.

The investigation inventory independently replays the original retained
report and the pre-reference artifact lock. It derives findings only
from canonical plan and report fields. It does not retrieve sources,
execute evaluators, rerun failed clinical cases, or change any underlying
artifact. An unavailable response or a missing plan produces an explicit
cell-level finding without inventing task, citation or reviewer counts.

Known plans preserve the following distinct investigation categories:

| Category | Observed artifact condition |
| --- | --- |
| Missing evaluator inventory | A declared evaluator's attempt inventory was not supplied |
| Missing physical batch | A declared batch was absent from a partial inventory |
| Unavailable attempt | The retained attempt declares unavailability |
| Invalid evaluator output | The canonical parser classified returned output as invalid |
| Missing reference | No canonical physician reference proof was supplied |
| Missing reviewer submission | A declared reviewer slot is absent |
| Unresolved coverage reference | Canonical coverage is not determinate |
| Coverage omission | Canonical reference identifies an omitted claim |
| Missing source | A cited identity is absent from the declared catalog |
| Noncurrent source | A cited source is superseded, not yet effective or expired |
| Adverse source reference | The canonical current-source reference is adverse |
| Unresolved source reference | The canonical current-source reference is unresolved |
| Uncited mapped claim | A mapped claim lacks citations |
| Empty mapped-claim roster | The retained plan has no mapped claims |

Missing-reference and missing-reviewer findings can overlap, as can
missing reviewer slots and unresolved task labels. Counts of findings
are not counts of independent clinical events or patients. Observed
counts within a finding have a category-specific denominator; for
example, a missing evaluator inventory counts known planned tasks,
whereas a missing reviewer slot counts one declared slot. Do not sum
these heterogeneous observed counts into a clinical risk metric.

Each finding has a stable identifier derived from the exact frozen study
design, response cell, kind and subject. Its fingerprint additionally
binds its plan commitment, declared group, detail and observed count.
A changed reason can retain the same identifier while changing the
fingerprint. A change of category yields a separate finding identity.
Both identifiers and category counts are restricted research metadata.

## Offline commands

Run the private offline module:

    python -m caeval.citation_retained_investigation_cli

All commands require the pinned original cohort design, inventory,
evaluator design, study design, plans, attempt sets and artifact lock.
The protected variants additionally require the original pinned split,
policy and retained designs and separation audit. The original CLI
private file handling and exclusive publication apply.

Use report to generate an investigation inventory, supplying the
original evidence array, base-report and base-report-pin. Use verify
with the same inputs and the generated receipt and receipt-pin.
Qualification and external partitions remain separate. Development
artifacts are not inspected by protected-report.

## Historical comparisons

Retain previous and current snapshot files. Each snapshot contains:

    evidence
    base_report
    base_report_sha256
    inventory
    inventory_sha256

Both inventories and original reports independently replay on exactly
the same frozen study and artifact lock. The compare command accepts
previous and current; verify-change adds the generated receipt and pin.
Protected-compare and protected-verify-change also replay the same
separation audit for both snapshots.

The resulting change inventory classifies each finding identity as
unchanged, changed, newly observed or no longer observed. A missing
reference may later be attached, or an adverse reference may disappear
because a reference was withdrawn. Neither disappearance nor a changed
fingerprint establishes remediation. Neither snapshot is selected as
truth or automatically superseded. The comparison does not authenticate
chronological ordering.

## Explicit worklists

A worklist is an operator-selected subset of one independently replayed
inventory, not an automatically generated clinical priority ranking.
Supply a snapshot and a spec containing:

    worklist_id
    selection_basis_sha256
    partition
    finding_ids
    page_size
    research_only

The partition is null for matched studies, or a specific protected
partition for protected studies. Every selected finding must occur in
that exact partition. The selection cannot include duplicates, unknown
identities or findings from another partition. An empty selection has
no pages. Unselected counts remain explicit.

The worklist command freezes the sorted selected roster, fingerprints
and deterministic page boundaries. Verify-worklist reconstructs the
worklist from the original evidence. Page takes the frozen worklist,
worklist-pin and zero-based page-index; verify-page adds its generated
receipt and pin. The protected variants preserve the original protected
scope. Page receipts bind the exact inventory, worklist and roster
commitment. Page generation refuses nonexistent indices rather than
silently returning an empty page.

The selected roster is bounded to 10,000 findings; a page is bounded to
250 findings. The inventory refuses more than 50,000 findings rather
than truncating the scientific denominator. Existing canonical artifact
size limits also apply.

## Declared administrative inspection

An optional inspection design records exact operator assignments for
the selected worklist. Inspection-freeze takes the pinned worklist and
an inspection spec containing a protocol commitment, declared actor
roster, assignments and research_only=true. Each actor has an opaque
identifier, identity commitment and role-basis commitment. Each selected
finding has exactly one assigned actor and an assignment-basis commitment.
The full selected roster must be assigned, and duplicate declared actor
identities are refused. No actor is authenticated by this mechanism.

Inspection-packet additionally takes the pinned inspection design,
declared actor identifier and page index. It derives that actor's exact
assignment subset from the original page. Empty actor/page subsets are
permitted, but they do not create assignments. Packet identities bind the
inspection design, worklist, page and actor. The internal report builder
reuses validated worklist indexes and page receipts rather than replaying
the whole worklist for every assigned actor.

Inspection-report accepts an array of declared records. Each record has
a finding identifier, exact fingerprint, actor identifier, packet
commitment, status and evidence-basis commitment. Allowed statuses are
inspected, investigation_required and unable_to_inspect. An omitted
record remains not_supplied. Unknown actors, stale fingerprints, altered
packets, unassigned findings and clinical approval labels are refused.

Verify-inspection reconstructs the exact report. The corresponding
protected commands take the original protected audit inputs. Neither a
complete inspection roster nor an inspected status closes a finding,
performs remediation, verifies actual inspection, authenticates the
operator, or authorizes clinical deployment.

## Verification and release

Regression tests cover fixed response denominators, missing references,
adverse reference withdrawals, malformed attempts, immutable finding
fingerprints, protected partition boundaries, worklist selections and
pages, exact assignment rosters, missing inspection records, stale
fingerprints, wrong pins and private CLI publication.

The new modules and regression tests must pass integration CI before
release. This increment was staged without changing the branch while
the preceding CI was running. No completed local or full integration
test run for the new modules is claimed.

Do not expose these restricted artifacts through an unauthenticated
browser endpoint, a public export or an external provider. Hashes and
small counts do not make underlying research metadata anonymous.
