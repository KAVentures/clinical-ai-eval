# Issue #160 — capability acceptance observations

The existing capability source gate and the combined release evidence
assessor remain the canonical inputs. This read-only view joins their
exact scopes, with an independently pinned **partial** correspondence
between capability rows and the seven installed synthetic stage receipts.

It is not a new evaluator, risk score, runtime qualification or clinical
claim engine. It does not import candidate packages, run CI, assign people
to roles, or close any gate.

## Updated developer-proposed inventory

The historical 32-row specification and snapshot remain unchanged.
The new 36-row proposal retains all 32 historical rows and adds four
release-verification rows. It is not complete master-epic coverage.

- Specification: docs/issue_160_release_capability_spec.json
- Normalized specification SHA-256: 38bdfcbba6ee708d1a5304fdb8cb1f621f4b99a4ae530d220e423351f7d8da7c
- Partial stage correspondence: docs/issue_160_capability_stage_mapping.json
- Normalized correspondence SHA-256: 0c855eb95127484f262c47b77619c6bad1dd40cf6f0846b0bab64b2f4653f521

The 11 correspondence rows deliberately describe narrow synthetic fixture
observations. The other 25 rows remain unmapped. No source path count or
stage count is a product completion percentage. These are developer-proposed
source anchors and observation mappings, not independently reviewed or
approved decisions.

Before relying on the correspondence, an independent reviewer should
inspect the exact stage code and receipt check roster, verify that each
description accurately reflects the observed subset, revise if necessary,
and retain the normalized pins through an approved independent channel.
Do not use a self-supplied digest as independent authorization.

## Capture the exact tested source inventory

Use a trusted local Git repository containing the original tested PR merge
commit and its tree. The candidate must be the exact synthetic merge
checkout recorded by the CI plan, not merely the PR head.

    python tools/issue160_capability_gate.py pin-spec \
      --spec docs/issue_160_release_capability_spec.json

    python tools/issue160_capability_gate.py --repository /review/source capture \
      --candidate EXACT_TESTED_MERGE_COMMIT \
      --spec docs/issue_160_release_capability_spec.json \
      --spec-sha256 INDEPENDENT_SPEC_PIN \
      --output /review/evidence/source-snapshot.json

Retain the source-snapshot digest separately. This establishes only selected
source-path presence and exact object identities. The old 32-row snapshot
must not be relabeled as this new specification or as a later checkout.

    python tools/issue160_acceptance_matrix.py pin-mapping \
      --spec docs/issue_160_release_capability_spec.json \
      --spec-sha256 INDEPENDENT_SPEC_PIN \
      --mapping docs/issue_160_capability_stage_mapping.json

## Join retained historical evidence

First prepare the pinned combined evidence and plan with the procedure in
[combined release evidence](ISSUE160_COMBINED_RELEASE_EVIDENCE.md).
Then run:

    python tools/issue160_acceptance_matrix.py capture \
      --repository /review/source \
      --spec docs/issue_160_release_capability_spec.json \
      --spec-sha256 INDEPENDENT_SPEC_PIN \
      --snapshot /review/evidence/source-snapshot.json \
      --snapshot-sha256 INDEPENDENT_SOURCE_SNAPSHOT_PIN \
      --mapping docs/issue_160_capability_stage_mapping.json \
      --mapping-sha256 INDEPENDENT_MAPPING_PIN \
      --evidence /review/evidence/combined-evidence.json \
      --evidence-sha256 INDEPENDENT_COMBINED_REPORT_PIN \
      --plan /review/evidence/combined-plan.json \
      --plan-sha256 INDEPENDENT_COMBINED_PLAN_PIN \
      --run /review/evidence/run.json \
      --jobs /review/evidence/jobs.json \
      --artifacts /review/evidence/artifacts.json \
      --installed-archive /review/evidence/original-installed.zip \
      --payload-archive /review/evidence/original-payload.zip \
      --output /review/evidence/capability-observations.json

The tool reconstructs the full pinned source inventory and historical
combined CI evidence using the original validators. It checks the actual
local merge object and ordered parents, the source snapshot's commit,
the specification pin, and each available payload pair's complete Git
tree commitment. A snapshot of the PR head or stale checkout is refused.
An unmapped capability or missing native stage stays visible.

An archive may be omitted only if the pinned original combined report
was computed without that archive. The view then retains the corresponding
release-level blocker. Observed native stage evidence is separate from the
overall workflow result. In particular, a retained passing stage can be
observed even when another step in the same workflow failed.

## Interpret the rows

| Observation state | Meaning |
|---|---|
| source_anchors_unavailable | One or more selected source anchors missing or wrong type |
| no_synthetic_stage_mapping | No declared correspondence in the reviewed mapping |
| mapped_stage_receipts_incomplete | At least one mapped stage lacks observed native receipt evidence |
| mapped_stage_adverse | At least one mapped stage ended adversely |
| mapped_synthetic_receipts_observed | All declared stage receipts were retained and revalidated |

Source-anchor absence takes precedence in the row state, but native stage
observations are still separately shown. Every mapped stage is represented
with its native state and exact receipt digest, or explicit absence.
Every original gate category is retained as not qualified by this view.
A passing synthetic stage does not prove complete semantic coverage of
its associated capability; an unmapped row does not establish a failure.

The top-level release blockers come from the original combined evidence.
The independent local byte replay is deliberately not evaluated by this
view; use [independent local replay](ISSUE160_INDEPENDENT_REPLAY.md) for
that separate procedure. No scientific, clinical, security, runtime,
source-review, external governance or release authority is promoted.

## Reproduce the report

Repeat the capture arguments with the subcommand verify and add:

    --report /review/evidence/capability-observations.json \
    --report-sha256 INDEPENDENT_OBSERVATION_PIN

Use a new exclusive output outside the reviewed repository. Exit 0 means
that a structurally valid view was generated or exactly replayed, even
if the view is entirely incomplete. Exit 2 means invalid or unavailable
pinned evidence. Neither exit status authorizes a release.

## Verification

    python -m pytest -q tests_unit/test_issue160_acceptance_matrix.py

The committed native tests generate a synthetic exact Git merge and reuse
the original native acceptance and source validators. They exercise mapping
pinning and malformed inputs, stage roster and digest reconciliation, missing
source anchors, absent archives, exact scope and no qualification promotion.

Both new Python files passed local syntax compilation. The isolated local
matrix checks used stand-ins for the unavailable existing repository helpers:
158 cases passed, including all 128 seven-stage success/failure masks.
Together with the independent replay boundary suite, 212 cases passed.
These are not full native integration or genuine Clinical AI Eval acceptance
results. Repository DNS access was unavailable locally, so the complete native
test suite and real CI artifact replay remain required.

## Master issue requirement-level traceability

For the complete 98-item proposed requirement map and exact source-review
ordering across revisions, see [master traceability](ISSUE160_MASTER_TRACEABILITY.md).
This extends the curated source inventory and does not establish semantic
coverage, scientific qualification or independent release authorization.
