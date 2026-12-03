# Batch local focused-test review responses

This workflow extends the existing
[local rerun handoff](ISSUE160_LOCAL_RERUN_HANDOFF.md).
It does not introduce another note schema, execute tests, authenticate
reviewers or automatically accept a journal suffix.

All selected responses must belong to one independently retained
native changed-test report and its exact original review journal.
The ordinary private review batch remains the canonical proposal
and snapshot format. The local adapter additionally reproduces
each explicitly selected local inspection and response binding.
It reproduces the common native changed-test report once, and
reuses an exact repeated local inspection only when its complete
retained receipt and plan roster match.

## 1. Recipient: return an exact response document

Use the original scoped handoff transport package and its two
independently obtained pins. Review only the authorized selected
associations. Write explicit response rows using the same schema
as the local handoff tool: task_id, association_ids, action, note,
additional_evidence_references and responds_to_event_sha256.

Do not put patient data, secrets or private source text into notes.
Neither the original package nor the return document is encrypted.

```bash
transport_args=(
  --transport "$ORIGINAL_TRANSPORT"
  --transport-manifest-sha256 "$ORIGINAL_TRANSPORT_MANIFEST_PIN"
  --transport-sha256 "$ORIGINAL_TRANSPORT_BYTE_PIN"
  --confirm-private-custody
)
python -m tools.issue160_local_rerun_return seal \
  "${transport_args[@]}" --reviewer "$REVIEWER_LABEL" \
  --response-input "$EXPLICIT_RESPONSE_ROWS" --output "$NEW_RETURN_JSON"
```

The document retains the explicit response rows, the ordinary
canonical handoff response, the exact original transport commitments
and their digest relationships. It contains private reviewer text.
Send it only through independently approved private transport and
communicate its printed envelope digest separately through an
approved channel. A pseudonymous reviewer label and a digest do
not establish identity, competence or independence.

## 2. Sender: verify return and prepare the batch item

Retain the original package and both original pins. Verify each
returned document against its independent digest:

```bash
return_args=(
  "${transport_args[@]}"
  --returned "$RETURN_JSON" --returned-sha256 "$RETURN_PIN"
)
python -m tools.issue160_local_rerun_return verify \
  "${return_args[@]}" --output "$NEW_VERIFIED_RETURN"
```

Prepare one item with the original retained local inspection,
local receipt and explicit rerun plan, each with its independent
pin. These must exactly match the original scoped supplement.

```bash
item_args=(
  "${return_args[@]}"
  --inspection "$LOCAL_INSPECTION" --inspection-sha256 "$LOCAL_INSPECTION_PIN"
  --receipt "$LOCAL_RECEIPT" --receipt-sha256 "$LOCAL_RECEIPT_PIN"
  --rerun-plan "$RERUN_PLAN" --rerun-plan-sha256 "$RERUN_PLAN_PIN"
)
python -m tools.issue160_local_rerun_return prepare-item \
  "${item_args[@]}" --output "$NEW_PREPARED_RESPONSE"
```

The preparation contains the exact canonical batch item and its
pin roster entry. It does not replay native Git or CI evidence.
Retain its envelope digest independently. Use verify-item with
the same input arguments, --prepared and --prepared-sha256
to reproduce the preparation. If needed, project-item with format
item or roster-entry extracts the corresponding canonical JSON.
Do not mistake these preparation steps for approval.

## 3. Sender: assemble an explicit ordered batch

Collect the prepared documents in a private directory with exact
numbered filenames: prepared-001.json, prepared-002.json and so on.
Retain a JSON array of their independently obtained envelope pins
in the desired order. A maximum of 32 distinct responses is accepted.
Ordering is an explicit operator choice, not authenticated chronology.
Duplicate handoff, response or supplement commitments are refused.
All prepared responses must refer to the same original native
changed-test report and exact journal. Distinct responses can share
one local inspection and existing review task; these are not
independent test executions.

```bash
common=(
  --journal "$ORIGINAL_JOURNAL" --journal-sha256 "$JOURNAL_PIN"
  --changed-test-report "$CHANGED_TEST_REPORT" --changed-test-report-sha256 "$CHANGED_TEST_REPORT_PIN"
)
python -m tools.issue160_local_rerun_batch_directory publish \
  "${common[@]}" --prepared "$PREPARED_DIR" --prepared-pins "$ORDERED_PINS_JSON" \
  --directory "$NEW_BATCH_DIR" --confirm-private-custody
```

The new directory contains:

```text
manifest.json
batch-plan.json
responses/
  response-001.json
  response-002.json
```

The manifest is published last, after exclusive private writes.
The command prints the manifest digest followed by the batch
plan digest. Retain both independently. The directory is private
and unencrypted. It contains reviewer note text and local receipt
metadata, not just public navigation. The directory must be new
and separate from the retained prepared inputs.

Use inspect-custody to check the exact retained directory members
and their byte commitments. Use verify with the same preparation
inputs and independent manifest pin to reproduce the directory.
Neither command authorizes an import or reproduces native evidence.

## 4. Replay the complete native batch

Reuse the original native provider, source, package and journal
argument array from the local rerun handoff workflow. Exclude
single-handoff-specific flags. Include the same optional
resolution document and independent digest if used by the
original changed-test report.

```bash
batch_args=(
  "${native_args[@]}" "${common[@]}"
  --archives "$PYTEST_ARCHIVE_DIR"
  --batch-plan "$BATCH_DIR/batch-plan.json" --batch-plan-sha256 "$BATCH_PLAN_PIN"
  --responses "$BATCH_DIR/responses"
)
python -m tools.issue160_local_rerun_batch capture \
  "${batch_args[@]}" --output "$NEW_BATCH_PROPOSAL"
```

The preferred input mode consumes the published directory directly,
rather than manually locating the plan and responses:

```bash
batch_args=(
  "${native_args[@]}" "${common[@]}"
  --archives "$PYTEST_ARCHIVE_DIR"
  --batch-directory "$BATCH_DIR"
  --batch-manifest-sha256 "$BATCH_MANIFEST_PIN"
)
python -m tools.issue160_local_rerun_batch capture \
  "${batch_args[@]}" --output "$NEW_BATCH_PROPOSAL"
```

This input mode checks the independently retained manifest digest,
exact directory roster, exact byte commitments, inner canonical
envelopes, receipt and plan scope, selected inspection-path
commitments and canonical response before native replay. It requires
the entire directory to remain available, and protects it against
receipt output or candidate snapshot writes. The manifest is not a
substitute for the original report, journal, Git objects or CI
archives. A successful directory check is not reviewer authentication
or authorization.

The separate --batch-plan, --batch-plan-sha256 and --responses mode
remains supported. It produces the same canonical native proposal
for identical inputs. Do not mix the two modes or supply partial
pin arguments. For capture, verify, prepare-snapshot and
verify-snapshot, use the same complete input mode and independent
pins. A changed package must fail verification even if the original
plan and some response files remain present.

Both modes use a finite exact response-file roster and bounded
actual byte reads. Extra, missing, symbolic-link or nonregular
response members are rejected. The metadata-only checks are shared
with the returned response preparation and private directory
inspection. The underlying native report and local Git source
commitments are still independently reproduced before proposing
a journal suffix.

The native batch requires the exact report, journal, ordered plan,
all original responses and their evidence pins. It preflights every
item before expensive replay, including the original canonical
handoff, local inspection, receipt, rerun plan, supplement, and
explicit response binding. It validates the whole ordered roster
before invoking the existing canonical batch. Original CI evidence
and separate local observations remain distinct. A shared path
or inspection is not counted as another test execution.

If the original journal has advanced, do not rebase or reuse the
response against it. Prepare a fresh report and scoped handoff for
the new context. Disagreement and independent follow-up requests
remain visible; no voting, task closure or approval is inferred.

The result includes the ordinary canonical batch proposal, with
its explicit proposed event suffix, and the scoped evidence
commitments for every response. The ordinary note format is
unchanged. Retain the local batch proposal and digest. Verify
with the same inputs and --proposal and --proposal-sha256.

### Optional metadata preflight before native replay

The same CLI can check the retained batch inputs without a Git
checkout, native replay package, original journal event directory
or provider credentials. This is a useful offline input review
before starting the more expensive native replay:

```bash
metadata_args=(
  "${common[@]}"
  --archives "$PYTEST_ARCHIVE_DIR"
  --batch-directory "$BATCH_DIR"
  --batch-manifest-sha256 "$BATCH_MANIFEST_PIN"
  --confirm-private-custody
)
python -m tools.issue160_local_rerun_batch preflight \
  "${metadata_args[@]}" --output "$NEW_PREFLIGHT_JSON"
```

If the original changed-test report used a resolution document,
supply that same document and its independent pin here and for
the native batch. If it did not, omit both arguments. Resolution
envelope integrity and exact report scope are checked; the
resolution's underlying source entries are not replayed.

The preflight reuses the native batch's input validator. It
checks the entire ordered response roster and exact journal,
report, handoff, receipt, plan, inspection and response bindings.
The metadata-only operation records the supplied archive byte
digests and sizes, not archive contents. A missing archive is
represented as unavailable, not an empty or successful test
report. Invalid archive bytes of the correct bounded size can
still appear in a successful metadata preflight. Native replay
must determine whether the original evidence reproduces.

The record has separate denominators for selected associations,
associations explicitly cited by responses, and selected
associations never cited in the batch. One local inspection may
be referenced by multiple responses; do not count these as
independent test executions. The prospective event count is
conditional on successful native replay and is not an accepted
journal suffix. No note bodies or reviewer labels are copied
to the preflight. All review tasks remain open.

Retain the printed preflight envelope digest independently.
To reproduce the exact metadata and archive-byte commitments,
run verify-preflight with the same metadata arguments:

```bash
python -m tools.issue160_local_rerun_batch verify-preflight \
  "${metadata_args[@]}" --preflight "$PREFLIGHT_JSON" \
  --preflight-sha256 "$PREFLIGHT_PIN" --output "$NEW_CHECKED_PREFLIGHT"
```

The separate loose plan/response mode is also supported for
both metadata operations, and produces identical canonical
preflight bytes for the same retained inputs. Do not mix modes.

### Inspect the preflight without reading private note text

Use the verified preflight and original metadata arguments
to produce deterministic offline navigation:

```bash
python -m tools.issue160_local_rerun_preflight_export render \
  "${metadata_args[@]}" --preflight "$PREFLIGHT_JSON" \
  --preflight-sha256 "$PREFLIGHT_PIN" --format html --output "$NEW_PRIVATE_HTML"
```

Other formats are normalized CSV:

| Format | Row unit |
| --- | --- |
| responses | One row per explicitly ordered response |
| observations | One row per explicit observation |
| inspections | One row per distinct local inspection |
| archives | One row per declared Python environment |

The formatter reproduces the preflight before rendering. HTML
is static, escaped and offline. CSV formula-like values are
guarded; import as text without evaluating formulas. All
outputs still contain private project metadata, and are not
encrypted. Retain the printed exact export byte digest. Use
verify with the same arguments, --export and --export-sha256
and a new private output path to reproduce the exact bytes.

### Bind reviewed preflight to the native batch

Once an operator has inspected the preflight, optionally require
the same input metadata and exact archive byte commitments at
native capture:

```bash
batch_args+=(
  --expected-preflight "$PREFLIGHT_JSON"
  --expected-preflight-sha256 "$PREFLIGHT_PIN"
)
python -m tools.issue160_local_rerun_batch capture \
  "${batch_args[@]}" --output "$NEW_BATCH_PROPOSAL"
```

The guard uses the already validated roster, rejects a changed
preflight or changed underlying inputs before native replay and
does not alter the canonical batch proposal format. A matching
preflight does not bypass native verification. Both flags must be
provided together. Retain them for subsequent verify and snapshot
operations when using this guard. This is an input-integrity
constraint, not approval of any evidence or journal transition.

## 5. Prepare a separate candidate journal snapshot

```bash
snapshot_args=(
  "${batch_args[@]}"
  --proposal "$BATCH_PROPOSAL" --proposal-sha256 "$BATCH_PROPOSAL_PIN"
  --candidate-directory "$NEW_CANDIDATE_DIR"
)
python -m tools.issue160_local_rerun_batch prepare-snapshot \
  "${snapshot_args[@]}" --output "$NEW_SNAPSHOT_RECEIPT"
```

The candidate directory must be new, outside the original
repository, original journal, archives and response input directory.
The receipt must be outside the candidate directory. The tool
reproduces the full local evidence batch and reuses the ordinary
canonical batch snapshot verifier and writer. The original journal
remains unchanged. The candidate contains all retained original
events and the exact proposed suffix. Use verify-snapshot with
the same arguments plus --snapshot and --snapshot-sha256 to
reproduce and inspect the candidate directory.

Do not bypass the scoped local evidence replay by treating the
embedded ordinary batch proposal alone as native test-evidence
verification. The candidate remains unaccepted. Promotion requires
an explicit, separately governed operator decision.

## Focused regression tests

```bash
python -m pytest -q \
  tests_unit/test_issue160_local_rerun_handoff.py \
  tests_unit/test_issue160_local_rerun_handoff_package.py \
  tests_unit/test_issue160_local_rerun_batch.py \
  tests_unit/test_issue160_local_rerun_return.py \
  tests_unit/test_issue160_local_rerun_batch_directory.py \
  tests_unit/test_issue160_local_rerun_acceptance.py \
  tests_unit/test_issue160_local_rerun_preflight.py \
  tests_unit/test_issue160_local_rerun_preflight_export.py
```

Synthetic Git and CI evidence fixtures exercise exact transport,
independently retained pins, stale-journal rejection, shared
evidence replay, bounded ordered input publication and canonical
candidate snapshots. These are software checks, not clinical
validation, independent reviewer authentication or approval.
