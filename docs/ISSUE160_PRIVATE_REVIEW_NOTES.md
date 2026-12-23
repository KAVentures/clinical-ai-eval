# Private manual review notes for issue #160

This workflow records observations about one exact native provider review.
It is an operator-facing review journal, not an approval engine, clinical
evaluation, identity system or release gate. It uses the existing native
review replay, source audit and provider roster validators. It cannot
establish reviewer competence, identity, independence or approval.

## 1. Retain the underlying review and freeze its task roster

First follow [the private native replay instructions](ISSUE160_PRIVATE_NATIVE_REPLAY.md)
and [the provider/source review instructions](ISSUE160_PROVIDER_ROSTER_AND_SOURCE_REVIEW.md).
Retain the original package, manifest and exact package byte digests, the
independently pinned provider plan, raw export, provider observation and
native provider review. Do not construct new trust anchors from received
untrusted documents.

Use a separate private review directory, outside the trusted source
repository. Keep notes pseudonymous. Do not include patient identifiers,
clinical records, credentials, private source text or other secrets in a
note. This tool cannot reliably detect sensitive content. Reviewers remain
responsible for private custody and authorization.

```sh
python -m tools.issue160_private_review_notes freeze \
  --review "$NATIVE_PROVIDER_REVIEW" \
  --review-sha256 "$NATIVE_PROVIDER_REVIEW_PIN" \
  --confirm-private-custody --output "$NOTE_PLAN"
```

The plan contains the exact native/provider observation commitments and
an ordered roster of task IDs. Tasks distinguish:

| Kind | Exact subject |
| --- | --- |
| dependency_branch | PR number, pinned fork/head and native branch task |
| dependency_path | PR number, path and original source task |
| reported_blocker | Origin and exact blocker label |
| unanchored_requirement | Master requirement without selected source anchors |
| missing_anchor | Selected source anchor not observed |
| independent_review | Separate software, provider, requirements, scientific and institutional review scopes |

Task identifiers are bound to the exact native provider review digest.
Even a branch that exactly matches the source proposal receives a
branch-level review task. A note on a branch does not count as a note
on all its paths. Unanchored requirements and missing anchors remain
distinct. Two different PRs proposing the same path remain distinct.
A new candidate or provider observation requires a new plan; no notes
are silently carried forward as evidence for another candidate.

Freezing is a projection of a retained receipt, not a native replay.
The subsequent capture must independently reproduce that receipt.

## 2. Record individual observations

Create a private JSON file with exactly these fields:

```json
{
  "task_id": "<exact task ID from the retained plan>",
  "sequence": 1,
  "previous_event_sha256": null,
  "reviewer_label": "reviewer-a",
  "action": "observation",
  "note": "The synthetic evidence requires additional independent review.",
  "evidence_references": [],
  "responds_to_event_sha256": null
}
```

Use the four supported actions: observation, followup_requested,
disagreement and withdrawal. No approved, resolved, closed or deploy
action exists. A disagreement or withdrawal must reference an earlier
note on the same task. A withdrawal must use the same self-declared
reviewer label as the original and cannot attach replacement evidence.
This label check is not authentication. Withdrawing preserves the original
event and all disagreement history; it does not erase it or resolve the
task. A new observation can record a revised assessment.

Evidence references, if needed, have exactly kind and sha256 fields.
Allowed kinds are reviewer_document, source_observation, test_observation,
provider_observation and external_review_material. They record references
only; no referenced document is fetched or independently validated. Use
an actual retained digest, never a placeholder. Each event permits up to
16 references. The note body is limited to 4096 UTF-8 bytes and unsupported
text controls are refused.

```sh
python -m tools.issue160_private_review_notes seal-note \
  --plan "$NOTE_PLAN" --plan-sha256 "$NOTE_PLAN_PIN" \
  --note-input "$PRIVATE_NOTE_INPUT" --confirm-private-custody \
  --output "$NOTE_DIR/note-00001.json"
```

The command prints the event digest, not note text. Retain that digest
independently. For the next note use sequence 2 and the first event digest
as previous_event_sha256; the chain is global across tasks. Maintain a
separate independently retained JSON array of event digests in exact
order. Name the files note-00001.json, note-00002.json, etc. The event
directory must contain only those files. An empty directory and empty
pin array are valid initial states. Seal-note does not certify the
complete chain; capture replays it.

## 3. Replay the review and note chain

```sh
python -m tools.issue160_private_review_notes capture \
  --review "$NATIVE_PROVIDER_REVIEW" \
  --review-sha256 "$NATIVE_PROVIDER_REVIEW_PIN" \
  --plan "$NOTE_PLAN" --plan-sha256 "$NOTE_PLAN_PIN" \
  --events "$NOTE_DIR" --event-pins "$NOTE_PINS" \
  --repository "$TRUSTED_REPO" --package "$PRIVATE_PACKAGE" \
  --manifest-sha256 "$MANIFEST_PIN" --package-sha256 "$PACKAGE_PIN" \
  --provider-plan "$PROVIDER_PLAN" --provider-plan-sha256 "$PROVIDER_PLAN_PIN" \
  --provider-observation "$PROVIDER_REPORT" \
  --provider-observation-sha256 "$PROVIDER_REPORT_PIN" \
  --provider-export "$PROVIDER_EXPORT" --provider-export-sha256 "$PROVIDER_EXPORT_PIN" \
  --confirm-private-custody --output "$NOTE_RECEIPT"
```

The exact task plan and complete note chain must reproduce before the
native provider review is replayed. Missing, duplicated, reordered,
cross-candidate, cross-task or altered notes are refused. The receipt
contains task and note commitments, active/withdrawn note counts and
self-declared reviewer labels. It does not duplicate note text.
Counts describe the recording process only, not clinical or release
readiness. All tasks remain open, all underlying blockers remain
visible, and every independent review remains required.

Exit 0 means the recording operation succeeded; exit 2 means invalid
or unavailable inputs. Exit 0 is not a statement that the candidate
passed CI or has been approved. The output path must be new and
outside both the source repository and note directory. Independently
retain the receipt pin. Reproduce with verify, the same inputs and
the retained report and digest.

## 4. Extend without replacing the historical prefix

Append new numbered files and independent pins. Use the same candidate
and plan. Do not replace earlier files or silently remove earlier events.
Use extend with the same capture arguments plus:

```sh
--prior "$NOTE_RECEIPT" --prior-sha256 "$NOTE_RECEIPT_PIN"
```

The prior receipt must reproduce from the exact prefix. The new receipt
commits both the old and new recording history. Use verify-extension
with the same inputs and retained extension digest. To append again,
retain the extension's current_notes receipt and its digest as the next
prior observation. A corrected historical input requires a separately
reviewed new journal, not rewriting the prior chain.

Private storage and deletion/retention policies must be established
by the organization; the tool does not implement those policies.
This journal is not a patient-record system or signed governance log.
It cannot prove that the declared order was the actual chronology.

## 5. Synthetic regression checks

```sh
python -m pytest -q tests_unit/test_issue160_private_review_notes.py
```

Fixtures use local synthetic Git repositories and retained synthetic
provider/CI exports. Tests cover exact task association, missing source
anchors, self-declared note identity, conflicting observations, immutable
history, independent replay and output boundaries. These tests are not
clinical evidence or independent institutional acceptance. Full combined
CI remains necessary.
