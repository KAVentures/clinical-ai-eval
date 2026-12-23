# Issue #160: retained installed CI evidence

This is a release-engineering workflow, not an assurance decision. It does not
replace the source integration gate, capability inventory, independent review,
scientific qualification, or hospital acceptance. An exported GitHub response is
not itself authenticated by this tool. No evidence is promoted to clinical
validity or deployment authorization.

## CI runner

The existing wheel job retains its installed synthetic acceptance report and a
separate custody manifest and each exact validated native stage receipt. It verifies the actual checked-out two-parent
pull-request merge commit, its tree, and the base/head parent order against the
event. The artifact name contains the run and attempt IDs. Only a small metadata
receipt is retained; no patient, clinician, vendor, model or private source data
is collected. The original synthetic stage bytes are retained only after the
native validator accepts them. Failed stages have no passing receipt; the
report records their state. The offline assessor independently invokes the
same strict native receipt validator and compares each original byte digest.
Existing test and acceptance steps are not removed. The artifact
is retained for 30 days by the workflow, subject to repository settings.

A failed installed stage still produces an adverse receipt if the runner wrote
one before returning nonzero. A missing or malformed receipt cannot become a
positive artifact. Queued and cancelled workflow metadata remains incomplete.
Push and manual runs retain their existing checks but are not accepted by this
PR-specific verifier.

## Independent custody

Before assessment, an independent release reviewer obtains the exact PR head
and base, actual synthetic merge commit and its tree, workflow ID, run ID and
run attempt from trusted records. Retain the canonical plan pin separately.
Never take expected identity values only from the archive being assessed.

Example plan (substitute real immutable identifiers):

    {
      "schema": "issue160-ci-evidence-plan/1",
      "identity": {
        "repository": "KAVentures/clinical-ai-eval",
        "repository_id": 1308943900,
        "pr_number": 162,
        "head_sha": "1111111111111111111111111111111111111111",
        "base_sha": "2222222222222222222222222222222222222222",
        "checkout_sha": "3333333333333333333333333333333333333333",
        "checkout_tree_sha": "4444444444444444444444444444444444444444",
        "run_id": 123,
        "run_attempt": 1
      },
      "workflow_id": 326159057
    }

Calculate the plan pin:

    python tools/issue160_ci_evidence.py pin-plan --plan plan.json

Independently preserve the following **unmodified** JSON exports from the
approved GitHub API connection and the original artifact ZIP:

- Specific run attempt metadata, including the PR association.
- Complete attempt-specific jobs export (one page, per_page=100).
- Complete run artifact listing (one page, per_page=100).
- Original artifact ZIP, not repacked or reserialized.

For example, the trusted operator may use GitHub's documented API endpoints
for workflow run attempts, jobs for a workflow run attempt, and artifacts for
a workflow run. The tool itself has no network access or credential handling.
A run-level export from a later attempt does not satisfy an earlier plan.
More than 100 records or a truncated page is unsupported; no partial success
is inferred. If GitHub omits an association, digest, or required identity field,
the evidence is unavailable rather than guessed. The original archive must
match the provider's recorded SHA-256 digest. If a provider changes archive
serialization or metadata contracts, this strict verifier may refuse an
otherwise legitimate artifact; investigate rather than bypassing the gate.

    python tools/issue160_ci_evidence.py assess \
      --plan plan.json --plan-sha256 INDEPENDENT_PLAN_PIN \
      --run run.json --jobs jobs.json --artifacts artifacts.json \
      --archive downloaded-original.zip --output assessment.json

The archive can be omitted for an incomplete evidence assessment. Exit code
0 means all seven required CI jobs, explicitly required steps and installed
synthetic receipt success are observed in the supplied, matching evidence.
Exit code 3 means structurally valid but incomplete or adverse evidence.
Exit code 2 means invalid/unavailable inputs or exclusive output failure.
A successful CI metadata assertion is not independent test execution.

The assessor rejects mixed run attempts, stale heads, ambiguous PR associations,
missing or out-of-order mandatory job steps, unfinished or adverse steps,
inconsistent state/conclusion pairs, duplicate records, incomplete pagination,
altered archive bytes, ambiguous or unexpected archive
members, missing/extra native stage receipts, semantically equivalent but
byte-altered receipts, and inconsistent custody/report pins. It does not extract ZIP files
to disk. It preserves all required jobs and required steps even when absent.

Replay with the independent original assessment pin:

    python tools/issue160_ci_evidence.py verify \
      --plan plan.json --plan-sha256 INDEPENDENT_PLAN_PIN \
      --run run.json --jobs jobs.json --artifacts artifacts.json \
      --archive downloaded-original.zip \
      --report assessment.json --report-sha256 INDEPENDENT_REPORT_PIN \
      --output replay.json

Do not substitute a rerun of only failed jobs for a complete single-attempt
evidence set. Retain the previous assessment as history, obtain new exact
source/attempt identity, and capture a complete new attempt if required.
A new PR head or base changes the assessment scope.

## Limits

Hashes protect against byte substitution only relative to trusted pins. They
do not establish authorship, trusted time, provider response authenticity,
runner integrity, protected workflow configuration, or absence of bypasses.
The candidate workflow could itself be compromised. Independent review of
the exact workflow and release tree, trusted runner governance, supply-chain
review, security testing, full integration acceptance and hospital/clinical
governance remain separate. This does not claim that a candidate passed any
specific run until corresponding real evidence is obtained.

Tests in tests_unit/test_issue160_ci_evidence.py exercise synthetic metadata,
receipt and ZIP tampering, all required jobs and local two-parent Git objects.
The existing installed-acceptance tests also exercise exclusive raw receipt
retention with synthetic subprocesses.
Run with:

    python -m pytest -q tests_unit/test_issue160_ci_evidence.py

These tests are not clinical experiments or proof of GitHub artifact service
behavior. Real workflow execution and downloaded-archive acceptance remain
necessary to confirm the external integration.
