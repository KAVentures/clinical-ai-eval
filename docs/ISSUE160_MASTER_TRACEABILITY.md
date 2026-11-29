# Issue #160 — full master requirement traceability and review ordering

This developer-proposed review inventory addresses all 98 unchecked checklist
items in the master issue as of its recorded source timestamp. It is not a
finding that the requirements are implemented, that the product is complete,
or that any clinical, scientific, security or governance obligation is met.

The earlier 36-row capability specification remains the canonical curated
source inventory. The new mapping joins exact issue text to those capability
rows, explicitly proposed owner roles, workflow descriptions, remaining
gaps and a directed acyclic prerequisite graph. It does not create a second
clinical evaluation or risk ledger. The checklist and mapping are frozen
source documents, not a live synchronization of issue state.

## Frozen review inputs

| Document | Normalized SHA-256 |
|---|---|
| issue_160_master_checklist.json | 29212d31fc61e796eb7d85728f2e3ec3c169f0a369d61afb4487da673850d834 |
| issue_160_master_requirement_map.json | 491973e7e2a7000ffdb1565497739336302c83b8bd0584edc995dbf6c58475fc |
| issue_160_release_capability_spec.json | 38bdfcbba6ee708d1a5304fdb8cb1f621f4b99a4ae530d220e423351f7d8da7c |

Independently review the checklist against the original issue, each proposed
capability correspondence against actual behavior, the dependency graph
and owner roles. Retain the approved normalized pins through an independent
channel. These developer-published pins establish reproducibility, not
independent approval.

The 98 rows comprise 72 candidate-anchored requirements, 18 requiring
external evidence, and eight process gates. Those categories do not imply
a product maturity percentage. In particular, related software anchors
on an external-evidence row do not establish that the external research
has occurred.

At the source comparison performed before publishing this guide, all 236
unique selected artifact paths existed on the candidate. Compared with
the recorded main baseline, 181 were candidate-only, eight had different
source objects, and 47 were unchanged. There are 2,600 requirement-to-path
references, deduplicated within each row. This is a point-in-time Git tree
observation, not a claim that code is semantically correct or merged.

## Produce an exact master source review

Use a trusted local Git repository containing the exact independently
selected main and candidate commit objects. Neither checkout is changed.
The candidate must descend from the pinned base; no branch name or alias
substitutes for a commit ID.

    python tools/issue160_master_traceability.py pin-checklist \
      --checklist docs/issue_160_master_checklist.json

    python tools/issue160_master_traceability.py pin-map \
      --checklist docs/issue_160_master_checklist.json \
      --checklist-sha256 INDEPENDENT_CHECKLIST_PIN \
      --mapping docs/issue_160_master_requirement_map.json \
      --spec docs/issue_160_release_capability_spec.json \
      --spec-sha256 INDEPENDENT_SPEC_PIN

    python tools/issue160_master_traceability.py capture \
      --repository /review/source \
      --base EXACT_BASE_COMMIT \
      --candidate EXACT_CANDIDATE_COMMIT \
      --checklist docs/issue_160_master_checklist.json \
      --checklist-sha256 INDEPENDENT_CHECKLIST_PIN \
      --mapping docs/issue_160_master_requirement_map.json \
      --mapping-sha256 INDEPENDENT_MAPPING_PIN \
      --spec docs/issue_160_release_capability_spec.json \
      --spec-sha256 INDEPENDENT_SPEC_PIN \
      --output /review/receipts/master-traceability.json

For exact replay, repeat the capture arguments with subcommand verify and:

    --report /review/receipts/master-traceability.json \
    --report-sha256 INDEPENDENT_TRACEABILITY_REPORT_PIN

Choose a fresh output outside the reviewed repository.

The report independently re-observes both complete Git trees via the
existing capability gate. It lists exact selected path objects and type,
base and candidate presence, changed objects, linked test anchors and
the requirement-level source state. An unchanged path does not prove a
feature works; a present test file is not evidence that the test passed.

## Compare review inventories across revisions

Retain two master traceability receipts with their independently recorded
pins, generated against the same frozen checklist, capability specification
and mapping. The review-order tool replays both entire receipts against the
actual local Git objects before computing a comparison.

    python tools/issue160_master_review_order.py capture \
      --repository /review/source \
      --previous /review/receipts/previous-traceability.json \
      --previous-sha256 INDEPENDENT_PREVIOUS_REPORT_PIN \
      --current /review/receipts/current-traceability.json \
      --current-sha256 INDEPENDENT_CURRENT_REPORT_PIN \
      --checklist docs/issue_160_master_checklist.json \
      --checklist-sha256 INDEPENDENT_CHECKLIST_PIN \
      --mapping docs/issue_160_master_requirement_map.json \
      --mapping-sha256 INDEPENDENT_MAPPING_PIN \
      --spec docs/issue_160_release_capability_spec.json \
      --spec-sha256 INDEPENDENT_SPEC_PIN \
      --output /review/receipts/master-review-order.json

Repeat the arguments with verify, an independent prior review-order report
pin, and a fresh output to replay that comparison:

    --report /review/receipts/master-review-order.json \
    --report-sha256 INDEPENDENT_REVIEW_ORDER_PIN

The comparison reports candidate and baseline changes separately, including
added, removed or altered selected Git objects; missing or wrong-type
candidate paths remain adverse even if unchanged since the previous review.
The declared prerequisite graph produces deterministic topological review
waves, and changed/missing selected-source review obligations propagate to
dependent rows even if they have no mapped anchors of their own.

Review waves express a proposed precedence ordering, not authorization
to begin work, staffing allocation, or a recommendation to execute clinical
workflows. Nonlinear Git history and changes in the full tree remain
visible even when no selected anchors changed. A new source delta does not
invalidate a clinical safety claim by itself; that requires the canonical
governed clinical change-impact procedure.

Every requirement remains open in both reports. A lack of selected changes
cannot substitute for full independent source review, actual integrated CI,
security and hospital acceptance, or research qualification. No release
authority is promoted.

Exit 0 means the requested inventory or comparison was produced/replayed,
not that the requirements are satisfied. Exit 2 means invalid or unavailable
pinned inputs, source objects or output. The tools do not access the network
or execute candidate code.

## Verification

    python -m pytest -q \
      tests_unit/test_issue160_master_traceability.py \
      tests_unit/test_issue160_master_review_order.py

Local targeted execution passed 87 cases using the exact new modules and
tests and fingerprint-matched excerpts of the existing capability and
integration gate helpers. The tests use real synthetic Git commits and
include cycles, missing and wrong-type source anchors, shared paths,
pin substitution, changed base revisions, divergent histories, unrelated
tree changes, forged receipts, and exclusive output and replay.

The checked-in 98-row documents have a separate exact-pin repository test.
It was excluded from the local targeted run because the full repository
checkout was unavailable. The actual documents and source anchors were
separately inspected through GitHub. Full native integration CI and
independent semantic review remain outstanding. No new CI job is added.

## Dependency branch preservation

Before consolidating or superseding existing PRs, inspect the independently
pinned branch changes with the [dependency branch audit](ISSUE160_DEPENDENCY_BRANCH_AUDIT.md).
Selected-source equality and ancestry are separate observations; neither
establishes semantic equivalence or authorizes PR closure.
