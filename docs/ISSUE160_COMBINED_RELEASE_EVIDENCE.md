# Issue #160 — combined release evidence

This is an extension of the existing exact-CI-attempt assessor, not a new
release authority or a substitute for the full integration and clinical
validation gates. It covers the separately retained core and signing-enabled
application/dependency payload reports produced by the wheel job.

## Evidence scope

The historical installed-acceptance report remains unchanged. It can still
be replayed with the original assessor. A complete assessment for the newer
wheel workflow additionally requires all three payload-comparison steps:

- Compare approved core application and dependency payloads
- Compare approved signing application and dependency payloads
- Upload approved payload comparison evidence

Missing, skipped, failed or unfinished steps remain blockers, including a
missing artifact or missing report even when the workflow status says success.
The four comparison receipts must come from the same exact PR run and attempt,
bound to the actual PR merge checkout. The signing release ID must match the
original installed-acceptance release ID. The core release ID is an independently
retained approval, not a value inferred from the submitted payload archive.

The payload-only assessor revalidates the receipt envelopes, source-to-wheel
mapping, source/installed comparisons, wheel file and distribution rosters,
layout relocation, installed file ownership, root classifications, and summary
counts. It cross-checks the application wheel filename and SHA-256, source
file roster, installed row roster and common byte hashes between the two
reports for each profile. Core and signing must refer to the same application
wheel, source tree and target; dependency differences are explicitly retained.
Missing and adverse results remain visible, not averaged or dropped.
A missing installation never becomes an installed comparison success.

A matching receipt is **not** independent verification of the bytes originally
present on a runner. A coherent fabricated pair could pass a structural
comparison if a reviewer supplies untrusted approval or provider metadata.
Use trusted GitHub exports and independently retained approval pins; replay
the original payload tools on retained approved wheelhouses and the inspected
stopped installation when independent byte verification is required. The
combined assessor does not claim that a runner, publisher, provider response,
runtime or clinical system is trustworthy.

## Obtain exact provider evidence

Use an authorized reviewer connection to obtain the original run attempt,
the complete single-page jobs export, the complete artifact list and the
original artifact ZIP bytes, as described in the existing
[CI evidence guide](ISSUE160_CI_EVIDENCE.md). Verify the PR merge commit,
head, base and tree from independent records. Record the approved core
and signing release IDs in a separate trusted change record, and retain the
plan digest separately from the plan.

Two archives are needed:

- issue160-installed-RUN-ATTEMPT: original native acceptance receipts.
- issue160-payload-comparison-RUN-ATTEMPT: core-application.json,
  core-dependencies.json, signing-application.json, signing-dependencies.json.

The signing comparison step also reconciles both pairs on the runner before
uploading them; this is a runner-local consistency check, not an independent
release approval. The second archive has an exact allowed member roster. Partial archives can
be inspected and are incomplete; ambiguous member names, duplicates, links,
encrypted or unsupported members, excessive sizes and provider digest
mismatches are refused. Never unpack or reserialize the downloaded archive
before digest verification.

If the run has been superseded, the artifact has expired or a digest/identity
field is missing, obtain a new independently scoped evidence set. Do not mix
old attempts, use a newer base with an older checkout, or bypass a missing
receipt by manually editing a JSON export. A rerun of only failed jobs is not
a complete single-attempt export.

## Standalone payload receipt comparison

    python tools/issue160_payload_receipts.py \
      --archive original-payload.zip \
      --archive-sha256 TRUSTED_PROVIDER_ARCHIVE_SHA256 \
      --source-commit EXACT_MERGE_CHECKOUT_COMMIT \
      --core-release APPROVED_CORE_RELEASE_ID \
      --signing-release APPROVED_SIGNING_RELEASE_ID \
      --output payload-consistency.json

To replay the exact comparison, add both flags and select a fresh output:

    --verify-report payload-consistency.json \
    --report-sha256 INDEPENDENT_PAYLOAD_REPORT_PIN

This is a receipt consistency inspection; it does not assert the selected
files were independently observed. For independent local byte replay, use
the original application/dependency tools described in
[release payload verification](ISSUE160_RELEASE_PAYLOAD.md).

To re-run both local core and signing payload comparisons against this exact
historical evidence, use the [independent local replay guide](ISSUE160_INDEPENDENT_REPLAY.md).
The independent tool requires the original approved wheel bytes and separate
stopped installations; it does not infer them from the CI metadata artifacts.

## Combined release evidence

First prepare the independently pinned original CI plan as described in the
CI evidence guide. Freeze the combined plan with both independently retained
release IDs:

    python tools/issue160_release_evidence.py freeze-plan \
      --ci-plan plan.json --ci-plan-sha256 INDEPENDENT_CI_PLAN_PIN \
      --core-release APPROVED_CORE_RELEASE_ID \
      --signing-release APPROVED_SIGNING_RELEASE_ID \
      --output combined-plan.json

Retain the returned combined plan digest independently.

    python tools/issue160_release_evidence.py assess \
      --plan combined-plan.json \
      --plan-sha256 INDEPENDENT_COMBINED_PLAN_PIN \
      --run run.json --jobs jobs.json --artifacts artifacts.json \
      --installed-archive original-installed.zip \
      --payload-archive original-payload.zip \
      --output combined-evidence.json

Either archive may be omitted to explicitly assess incomplete evidence.
A supplied archive without matching provider metadata is invalid.

Replay with the identical inputs:

    python tools/issue160_release_evidence.py verify \
      --plan combined-plan.json \
      --plan-sha256 INDEPENDENT_COMBINED_PLAN_PIN \
      --run run.json --jobs jobs.json --artifacts artifacts.json \
      --installed-archive original-installed.zip \
      --payload-archive original-payload.zip \
      --report combined-evidence.json \
      --report-sha256 INDEPENDENT_COMBINED_REPORT_PIN \
      --output combined-replay.json

The combined receipt contains the original CI result and separate payload
consistency result, the additional job steps, exact export/ZIP commitments,
and a flat blocker list. No clinical or release authority flags are promoted.

| Code | Interpretation |
|---|---|
| 0 | All required evidence was observed in the supplied matching records |
| 3 | Evidence is structurally valid but incomplete or adverse |
| 2 | Evidence is malformed, inconsistent, unpinned or unavailable |

The combined tool never imports or executes the installed candidate package
and never contacts GitHub. It does not evaluate software vulnerabilities,
authenticate signing keys, independently qualify the build process or approve
a production release. The evidence remains subject to independent review.

## Verification

    python -m pytest -q \
      tests_unit/test_issue160_payload_receipts.py \
      tests_unit/test_issue160_release_evidence.py

The fixtures generate actual small wheel archives and synthetic installed file
trees. The tests exercise missing/partial rosters, adverse comparisons,
resealed contradictory summaries, cross-report file and scope mismatches,
malformed ZIPs and CI step/run/attempt/asset identity. They are software
checks, not clinical or external-service verification. In the development
environment the 106 new tests passed using the exact previously committed
application/dependency tools and reconstructed excerpts of the canonical
CI and gate helpers. The additional native acceptance integration tests exercise the original
installed-acceptance validator without substituting a mocked pass. They have
not been executed locally. Full repository integration and genuine provider
artifact replay remain necessary; the full checkout was unavailable locally.
