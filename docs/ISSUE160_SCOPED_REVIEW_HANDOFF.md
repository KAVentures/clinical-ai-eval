# Scoped reviewer handoffs and proposed journal snapshots

These operator tools extend the existing
[private manual review journal](ISSUE160_PRIVATE_REVIEW_NOTES.md).
They reuse native provider replay, exact source tasks and the canonical
append-only journal. They do not authenticate reviewers, establish
independent scientific validation, or authorize a release.

The handoff is a minimized private task projection, not a redacted
public document. It omits original note bodies, prior reviewer labels
and raw source bytes, but paths, task subjects, blocker labels, Git
identities and note commitments can themselves be sensitive. Use only
an approved private environment, authorized recipients and independent
custody of exact digests. Do not include patient identifiers, credentials
or private source text in returned observations.

## 1. Prepare a scoped handoff

The operator starts with the native provider review, note plan, complete
original private event directory and independently retained event digest
array, and exact journal receipt. Use the same input paths and pins
as for the journal capture or verify command.

In the examples, the following shell array is an operator convenience,
not a new trust anchor. Its values must refer to the independently
retained original inputs, not digests reconstructed from untrusted files.

```sh
JOURNAL_INPUTS=(
  --review "$NATIVE_PROVIDER_REVIEW"
  --review-sha256 "$NATIVE_PROVIDER_REVIEW_PIN"
  --plan "$NOTE_PLAN" --plan-sha256 "$NOTE_PLAN_PIN"
  --events "$NOTE_DIR" --event-pins "$NOTE_PINS"
  --repository "$TRUSTED_REPO" --package "$PRIVATE_PACKAGE"
  --manifest-sha256 "$MANIFEST_PIN" --package-sha256 "$PACKAGE_PIN"
  --provider-plan "$PROVIDER_PLAN"
  --provider-plan-sha256 "$PROVIDER_PLAN_PIN"
  --provider-observation "$PROVIDER_REPORT"
  --provider-observation-sha256 "$PROVIDER_REPORT_PIN"
  --provider-export "$PROVIDER_EXPORT"
  --provider-export-sha256 "$PROVIDER_EXPORT_PIN"
  --journal "$NOTE_RECEIPT" --journal-sha256 "$NOTE_RECEIPT_PIN"
  --confirm-private-custody
)
```

Select up to 100 exact task IDs from the retained journal receipt.
Create a JSON array containing only those IDs in the intended
review order. Distinct PR proposals remain distinct even if they
concern the same file. A dependency branch task does not stand in
for its path tasks, and a task selected for a reviewer remains open.

```sh
python -m tools.issue160_private_review_handoff capture \
  "${JOURNAL_INPUTS[@]}" \
  --selected-task-ids "$SELECTED_IDS" --reviewer-label reviewer-a \
  --output "$HANDOFF"
```

The command replays the original journal and native provider review
before emitting the handoff receipt. It records the exact journal
head, event count, candidate identity and selected task commitments.
Keep its printed digest independently. Verify with the same inputs,
verify instead of capture, and the retained report and digest.

## 2. Record a returned observation

The recipient receives the independently pinned handoff and separately
approved review materials. The handoff does not itself contain all
evidence necessary for review. The reviewer's identity and authorization
must be established outside these tools; the label is not an identity
credential. The recipient makes a private JSON array such as:

```json
[
  {
    "task_id": "<exact selected task ID>",
    "action": "followup_requested",
    "note": "The selected source observation needs independent corroboration.",
    "evidence_references": [],
    "responds_to_event_sha256": null
  }
]
```

The supported response actions are observation, followup_requested and
disagreement. A disagreement must reference an active prior note on the
same selected task. Withdrawals are deliberately not delegated through
handoffs. They require the original journal and matching original label
under its existing withdrawal procedure. Evidence references contain
only kind and sha256 and are not independently validated by this tool.

```sh
python -m tools.issue160_private_review_handoff seal-response \
  --handoff "$HANDOFF" --handoff-sha256 "$HANDOFF_PIN" \
  --reviewer-label reviewer-a --observations "$RETURNED_OBSERVATIONS" \
  --confirm-private-custody --output "$RESPONSE"
```

This command seals the self-declared response. It does not sign it or
prove its author, nor does it independently replay the original private
journal. Return the response through approved private custody and retain
its exact digest independently.

## 3. Propose a single response import

The operator must still have the exact journal that was used to create
the handoff. If another note has been appended, issue a new handoff and
obtain a new response. A stale response is never silently rebased.

```sh
RESPONSE_INPUTS=(
  --handoff "$HANDOFF" --handoff-sha256 "$HANDOFF_PIN"
  --response "$RESPONSE" --response-sha256 "$RESPONSE_PIN"
)
python -m tools.issue160_private_review_handoff propose-import \
  "${JOURNAL_INPUTS[@]}" "${RESPONSE_INPUTS[@]}" \
  --output "$PROPOSAL"
```

The original handoff and journal reproduce and the proposed suffix
must pass the canonical chain verifier. The receipt contains private
proposed events, their sequence numbers and expected original prefix.
It does not modify any original event or pin. Review the proposed
content before further processing. Verify with verify-import and the
same inputs plus the retained proposal and digest.

## 4. Propose an explicitly ordered batch of responses

Multiple authorized reviewers may receive handoffs for the same exact
frozen journal. To handle their returned observations without silently
rebasing one response after another, retain each handoff and response
with independent pins. Create a JSON array in the operator's chosen
order:

```json
[
  {
    "handoff_sha256": "<first independently retained handoff digest>",
    "response_sha256": "<first independently retained response digest>"
  },
  {
    "handoff_sha256": "<second independently retained handoff digest>",
    "response_sha256": "<second independently retained response digest>"
  }
]
```

Store the corresponding exact documents in a private directory with
only handoff-001.json, response-001.json, handoff-002.json,
response-002.json, and so forth. The batch supports up to 32 pairs
and 1,000 observations, subject to the existing journal limits.
A duplicate handoff or response pin is refused. Shared tasks and
conflicting responses remain distinct observations. Self-declared
reviewer labels are not votes or evidence of independence.

```sh
python -m tools.issue160_private_review_batch freeze \
  --journal "$NOTE_RECEIPT" --journal-sha256 "$NOTE_RECEIPT_PIN" \
  --response-roster "$RETURNED_ROSTER" --confirm-private-custody \
  --output "$BATCH_PLAN"

BATCH_INPUTS=(
  --batch-plan "$BATCH_PLAN" --batch-plan-sha256 "$BATCH_PLAN_PIN"
  --responses "$PRIVATE_RETURNED_DIRECTORY"
)
python -m tools.issue160_private_review_batch capture \
  "${JOURNAL_INPUTS[@]}" "${BATCH_INPUTS[@]}" \
  --output "$BATCH_PROPOSAL"
```

All response pairs are checked against the exact same journal before
the underlying native evidence and journal are replayed. A single
ordered suffix is proposed. Response order is operator-declared, not
independently verified chronology. Verify using verify with the
same inputs and the retained report and digest.

## 5. Prepare a separate candidate journal snapshot

After checking the proposal content, the operator can prepare a new
private journal directory without changing the original. The directory
must not exist and must be outside the repository and all original
note and response directories. The snapshot receipt must be outside
that directory. An approved private parent directory is required.
The output contains the original and proposed note bodies, not just
their commitments.

```sh
python -m tools.issue160_private_review_snapshot prepare-handoff \
  "${JOURNAL_INPUTS[@]}" "${RESPONSE_INPUTS[@]}" \
  --proposal "$PROPOSAL" --proposal-sha256 "$PROPOSAL_PIN" \
  --candidate-directory "$NEW_PRIVATE_NOTE_DIR" \
  --output "$SNAPSHOT_RECEIPT"
```

For a batch use prepare-batch and BATCH_INPUTS instead of
RESPONSE_INPUTS, and supply the exact batch proposal and digest.
The specific proposal verifier must reproduce the proposed suffix.
Then the native journal extension must reproduce the entire original
prefix and complete candidate chain. The tool writes new files
exclusively and checks their contents before emitting a separate
snapshot receipt.

An incomplete candidate directory left by process interruption is not
a valid receipt. Do not promote it. Preserve the existing journal and
investigate separately. Use verify-handoff or verify-batch with the
same inputs and the independently retained snapshot report and digest
to verify both the new directory and receipt. The snapshot contains
a candidate journal receipt and exact event pin roster; independently
retain these separately before any authorized future journal adoption.
No current-journal pointer is changed by the tool.

## 6. Compare historical and current review journals

A candidate update, changed provider observation or different retained
evidence can invalidate a review's exact task identities. A matching
descriptive subject is not sufficient to transfer earlier notes into
the new journal. The transition tool compares two independently retained
and replayable journals without transferring notes between them.

Prepare two private JSON descriptors, one for each journal. Both
descriptors identify the same explicitly selected trusted repository
and retain the exact paths and independently stored pins for their own
native provider review, note plan, complete event chain and receipt.
The descriptors are not shareable manifests; they contain local paths.
All path values must be absolute. No additional fields are accepted.

```json
{
  "journal": "/private/previous/journal.json",
  "journal_sha256": "<retained journal digest>",
  "review": "/private/previous/review.json",
  "review_sha256": "<retained native provider review digest>",
  "plan": "/private/previous/plan.json",
  "plan_sha256": "<retained note plan digest>",
  "events": "/private/previous/events",
  "event_pins": "/private/previous/pins.json",
  "package": "/private/previous/package.zip",
  "manifest_sha256": "<retained package manifest digest>",
  "package_sha256": "<retained exact package digest>",
  "provider_plan": "/private/previous/provider-plan.json",
  "provider_plan_sha256": "<retained provider plan digest>",
  "provider_observation": "/private/previous/provider-observation.json",
  "provider_observation_sha256": "<retained provider observation digest>",
  "provider_export": "/private/previous/provider-export.json",
  "provider_export_sha256": "<retained provider export digest>"
}
```

The example paths and pin placeholders must be replaced with actual
independently retained inputs. Do not copy previous digests into the
current descriptor unless they genuinely identify the current input.

```sh
python -m tools.issue160_private_review_transition capture \
  --repository "$TRUSTED_REPO" \
  --previous-inputs "$PREVIOUS_DESCRIPTOR" \
  --current-inputs "$CURRENT_DESCRIPTOR" \
  --confirm-private-custody --output "$TRANSITION"
```

The operator-declared order is not independently authenticated chronology.
The transition compares the two exact local Git heads and bases,
workflow attempts and tested trees. Different repositories or PRs
are refused. A single run cannot silently change its checkout identity,
and a reversed attempt sequence within one run is refused.

The task navigation key is deliberately narrower than a task identity:

| Task kind | Navigation subject |
| --- | --- |
| dependency_branch | PR number |
| dependency_path | PR number and path |
| reported_blocker | Origin and exact label |
| missing_anchor | Selected source anchor ID |
| unanchored_requirement | Master requirement ID |
| independent_review | Review scope |

Each subject is classified as newly observed, no longer observed,
same subject with changed exact context, or same subject with identical
retained context. The exact context retains source task identities,
source context digest and role. A changed context may reflect a changed
audit commitment rather than a substantive code difference. Identical
context does not prove semantic equivalence, clinical validity or
applicability to the new candidate.

The report retains the historical and current note commitments and
counts separately. It omits note bodies and reviewer labels. It does not
copy old notes to current tasks, imply that a disappeared blocker was
resolved, or close requirements. Every current task still requires
independent review. If the journals use the same plan, the report can
also describe recorded note changes on unchanged exact task identities.
For a proof of append-only extension, use the canonical journal
extension verifier rather than this navigation report.

Both journals must fully reproduce from their own retained native
inputs. Use verify with the same arguments and the independently
retained transition report and digest. Keep the report outside the
trusted source repository and both event directories. The report
contains private identifiers and must stay in approved custody.

## 7. Regression suite and interpretation

```sh
python -m pytest -q \
  tests_unit/test_issue160_private_review_handoff.py \
  tests_unit/test_issue160_private_review_batch.py \
  tests_unit/test_issue160_private_review_snapshot.py \
  tests_unit/test_issue160_private_review_transition.py
```

Exit 0 means the recording, replay or preparation operation succeeded.
Exit 2 means invalid or unavailable input. Neither exit status means a
review is complete or that a model, release, or clinical workflow is
safe. These synthetic tests exercise exact association, conflicts,
input custody, stale responses, original preservation and replay.
Full integration CI and independent clinical and institutional
qualification remain separate requirements.
