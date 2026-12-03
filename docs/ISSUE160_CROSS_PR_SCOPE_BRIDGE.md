# Issue 160: source/provider scope bridge for cross-candidate review

This Stage A adapter joins the existing independently replayed
cross-candidate review queue, source worklist and provider review.
Its purpose is to give a reviewer an exact navigation map between
all declared dependency proposals, historical provider scope and
the requirement/test evidence queue. It is not a new evaluator,
review decision engine or clinical safety claim.

## Separate obligations and identities

A provider subject is a PR number appearing in either independently
retained provider scope. Its role can be candidate, declared
dependency, unclassified open PR or not observed in the given scope.
These roles are distinct from source preservation or approval.

Every declared dependency in either native source roster receives
a separate branch subject. Every exact path referenced by that
dependency receives a scoped proposal subject, including paths that
are no longer present in the current proposal or that have no specific
path-review task. A shared path proposed by multiple branches has
multiple scoped proposal references but only one unique path. All
candidate changed paths, including those outside the declared proposals,
remain represented in the original review queue.

The bridge links:

- a source branch to the corresponding provider PR subject;
- each scoped proposal to its declared source branch;
- a proposal to existing queue tasks for the same exact path.

No links are inferred from filenames, semantic similarity, module
prefixes or test names. A linked test task does not prove that the
test covers a proposal or a clinical behavior. The independently
pinned source packet IDs retain their original scope; historical
task IDs, notes and resolutions are not transferred.

The bridge preserves provider metadata blockers separately from
native and supplemental test blockers. The native combined blocker
labels already represented by the queue are linked to those exact
tasks, not duplicated as provider-only subjects. A blocker no longer
observed in the current export is a historical review obligation,
not a proven resolution.

A provider head moving away from its frozen declared head is visible
without substituting the newer head in the source audit. An old
candidate appearing as an unclassified current PR is not assumed
relevant or irrelevant. An absent, closed or merged provider subject
does not establish that its implementation was preserved. An empty
proposal is not proof of source preservation.

## Original evidence required

Complete the independently pinned workflow described in
[ISSUE160_CROSS_PR_REVIEW_QUEUE.md](ISSUE160_CROSS_PR_REVIEW_QUEUE.md),
[ISSUE160_CROSS_PR_NATIVE_ACCEPTANCE.md](ISSUE160_CROSS_PR_NATIVE_ACCEPTANCE.md)
and [ISSUE160_CROSS_PR_SOURCE_HANDOFF.md](ISSUE160_CROSS_PR_SOURCE_HANDOFF.md).

The same original native packages, candidate identities, source
handoff, provider scope and exact test/capability reports must be
retained. Do not reuse a receipt for a different PR or replace an
original native package with nominally equivalent new bytes.

The bridge independently verifies the queue, provider review and
source worklist using their canonical verifiers. It does not merely
compare retained hashes and trust the summaries. This repeats some
native replay work and may be expensive for large candidates. It is
a private local operator action with no network fetch or execution
of candidate code.

## Freeze the bridge plan

Retain the independently recorded commitments, then run:

```bash
python -m tools.issue160_cross_pr_scope_bridge freeze \
  --queue-plan-sha256 "$QUEUE_PLAN_PIN" \
  --queue-sha256 "$QUEUE_PIN" \
  --provider-plan-sha256 "$PROVIDER_COMPARISON_PLAN_PIN" \
  --provider-review-sha256 "$PROVIDER_COMPARISON_PIN" \
  --source-worklist-sha256 "$SOURCE_WORKLIST_PIN" \
  --confirm-private-custody --output "$NEW_BRIDGE_PLAN"
```

Record the printed plan digest separately. Freeze is a commitment
operation; it does not authenticate or replay the evidence.

## Private descriptor

Create a private JSON descriptor with this exact field roster.
Every path must be absolute and point to existing approved local
storage. The descriptor contains local path references, not trusted
evidence commitments. Replace the illustrative paths and queue plan
pin with the actual retained inputs.

```json
{
  "repository": "/private/repository",
  "queue_plan": "/private/queue-plan.json",
  "queue_plan_sha256": "REPLACE_WITH_INDEPENDENT_64_HEX_PIN",
  "native_plan": "/private/native-plan.json",
  "native_acceptance": "/private/native-acceptance.json",
  "handoff": "/private/source-handoff.json",
  "previous_package": "/private/previous-package.zip",
  "current_package": "/private/current-package.zip",
  "previous_test_directory": "/private/previous-tests",
  "current_test_directory": "/private/current-tests",
  "test_plan": "/private/test-plan.json",
  "test_assurance": "/private/test-assurance.json",
  "changed_tests": "/private/changed-tests.json",
  "capability_plan": "/private/capability-plan.json",
  "capability_delta": "/private/capability-delta.json",
  "queue": "/private/review-queue.json",
  "provider_plan": "/private/provider-comparison-plan.json",
  "provider_review": "/private/provider-comparison.json",
  "source_worklist": "/private/source-worklist.json",
  "previous_provider_plan": "/private/previous-provider-plan.json",
  "previous_provider_observation": "/private/previous-provider-observation.json",
  "previous_provider_export": "/private/previous-provider-export.json",
  "current_provider_plan": "/private/current-provider-plan.json",
  "current_provider_observation": "/private/current-provider-observation.json",
  "current_provider_export": "/private/current-provider-export.json"
}
```

The previous and current provider triples are the original canonical
scope plan, observation and retained provider export for each candidate,
not the cross-candidate comparison itself. The test directories use
the exact roster described in the supplemental test assurance guide.

## Capture and verify

```bash
python -m tools.issue160_cross_pr_scope_bridge capture \
  --inputs "$PRIVATE_INPUT_DESCRIPTOR" \
  --plan "$NEW_BRIDGE_PLAN" --plan-sha256 "$BRIDGE_PLAN_PIN" \
  --confirm-private-custody --output "$NEW_BRIDGE_REPORT"

python -m tools.issue160_cross_pr_scope_bridge verify \
  --inputs "$PRIVATE_INPUT_DESCRIPTOR" \
  --plan "$NEW_BRIDGE_PLAN" --plan-sha256 "$BRIDGE_PLAN_PIN" \
  --report "$NEW_BRIDGE_REPORT" --report-sha256 "$BRIDGE_REPORT_PIN" \
  --confirm-private-custody --output "$NEW_REPLAY_REPORT"
```

The verifier refuses incompatible plan commitments, different candidate
identities, different source audit or roster scopes, invalid provider
role transitions, missing or duplicate scoped references, mismatched
candidate deltas, and dangling queue task references. Reports are
written exclusively outside the protected input locations. Do not
publish descriptors, reports, source packets or provider exports in
public CI, PR comments or other unapproved destinations. These files
are not encrypted by the tool.

## Report denominators

The report records distinct provider subjects, source branches, scoped
proposal references and provider-only blocker subjects. It separately
records unique proposal paths, the subset of those paths with queue
navigation, unique candidate changed paths, and the original queue
task count. These denominators must not be added as independent
clinical cases or treated as complete software coverage.

A subject ID binds the exact independent bridge plan, group and
subject identity. IDs and navigation edges do not represent actual
reviewer assignment, completed review, approval or a prerequisite graph.
The current candidate's independent review and all scientific,
security, institutional and clinical validation gates remain open.

## Regression scope

The focused workflow uses synthetic real Git graphs, independently
replayed native package and provider fixtures, and tamper tests.
It exercises exact scoped path references, provider metadata drift,
unclassified subjects, historical versus current blockers, distinct
candidate identities, and refusal of altered plans or reports.
These are software verification tests, not provider attestation or
clinical validation. All full integration and independent review
requirements continue to apply.
