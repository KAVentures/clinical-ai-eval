# Local focused-test evidence in an existing review handoff

The focused local test workflow records a bounded invocation and allows
offline inspection of pinned Git source commitments and minimized outcome
denominators. The resulting evidence is not an authenticated rerun, a
complete CI attempt or a clinical validation. This adapter connects it
to the existing issue-160 native review journal.

See [ISSUE160_FOCUSED_CHANGED_TEST_RERUN.md](ISSUE160_FOCUSED_CHANGED_TEST_RERUN.md)
for preparing the original changed-test report, explicit rerun plan,
local receipt and offline inspection. Retain the original native
evidence and supplemental CI archives separately.

## Sender: freeze the exact original review context

The original changed-test report is bound to the exact native provider
review and note journal from which it was produced. A new journal head
requires a new native changed-test report, rerun plan, local receipt
and inspection before a new evidence supplement can be prepared. Do
not relabel or automatically rebase old observations onto a new plan.

Use the existing private review handoff tool to select the journal
tasks explicitly and identify the intended self-declared reviewer label.
The ordinary handoff must be reproduced against the same original
journal, including its exact prior event digest roster. This adapter
does not add new tasks to that journal.

Prepare a JSON list of exact selected test path / task associations,
for example (synthetic identifiers):

```json
[
  {
    "path": "tests_unit/test_example.py",
    "task_id": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
  }
]
```

Every association must be present in both the exact local inspection
and the native changed-test report's review context for that path.
Its task must also belong to the explicit selection in the ordinary
handoff. Selection is bounded to 128 distinct path/task pairs.
Do not select a task merely because its identifier exists in the
journal. Multiple paths can share an existing independent review
obligation; one path may be linked to several tasks. Such repeated
references are not additional independently executed tests.

Use the same native replay argument array from
[ISSUE160_MULTI_DEPENDENCY_CONTENT.md](ISSUE160_MULTI_DEPENDENCY_CONTENT.md)
and the changed-test evidence workflow. Include the same optional
resolution document and independent pin if the changed-test report
was produced with explicit resolutions.

```bash
local_handoff_args=(
  "${args[@]}"
  --archives "$PYTEST_ARCHIVE_DIR"
  --handoff "$ORDINARY_HANDOFF" --handoff-sha256 "$HANDOFF_PIN"
  --inspection "$LOCAL_INSPECTION" --inspection-sha256 "$LOCAL_INSPECTION_PIN"
  --receipt "$LOCAL_RECEIPT" --receipt-sha256 "$LOCAL_RECEIPT_PIN"
  --rerun-plan "$RERUN_PLAN" --rerun-plan-sha256 "$RERUN_PLAN_PIN"
  --changed-test-report "$CHANGED_TEST_REPORT" --changed-test-report-sha256 "$CHANGED_TEST_REPORT_PIN"
  --journal "$ORIGINAL_JOURNAL" --journal-sha256 "$ORIGINAL_JOURNAL_PIN"
  --selection "$EXPLICIT_PATH_TASK_SELECTION"
)
python -m tools.issue160_local_rerun_handoff capture \
  "${local_handoff_args[@]}" --output "$NEW_SUPPLEMENT"
```

Retain the printed digest independently. Capture checks the exact
scope, reproduces the local inspection without running tests, replays
the original native changed-test report with the retained CI archives,
and independently reproduces the ordinary handoff against the original
journal. It does not execute repository code.

The supplement contains compact selected associations, original and
local outcome counts, their availability and comparison states, and
existing task IDs. A descriptive count difference is present only
when the denominators are compatible and both counts are available.
It does not establish matched testcase identity, coverage or a causal
explanation for any observed differences.

Verify the supplement using the same input array, supplement file,
independent digest and a new output file:

```bash
supplement_args=(
  "${local_handoff_args[@]}"
  --supplement "$SUPPLEMENT" --supplement-sha256 "$SUPPLEMENT_PIN"
)
python -m tools.issue160_local_rerun_handoff verify \
  "${supplement_args[@]}" --output "$NEW_VERIFIED_SUPPLEMENT"
```

## Optional restricted transport package

The sender can package the selected ordinary handoff and supplement
with deterministic offline navigation. The sender must replay the
native supplement again before packaging.

```bash
python -m tools.issue160_local_rerun_handoff_package build \
  "${supplement_args[@]}" --output "$NEW_PRIVATE_TRANSPORT_ZIP"
```

The output contains exactly five stored ZIP members:

| Member | Scope |
| --- | --- |
| manifest.json | Member byte commitments and exact handoff scope |
| handoff.json | The existing ordinary scoped handoff |
| supplement.json | Selected local test path/task evidence |
| review.html | Static escaped navigation |
| associations.csv | One row per selected path/task association |

The package includes no original journal events, reviewer note bodies,
source bytes, raw outcome reports, CI archives, local receipt, rerun
plan or operator reason text. The ordinary handoff includes whatever
tasks were explicitly selected for it, so narrow that selection too
before preparing a minimized transfer. The supplement includes only
explicitly selected associations. Paths, task subjects, source
commitments and identity metadata are still sensitive.

The package is not encrypted. Use an independently authorized secure
transport and appropriate access controls. This tool does not authorize
a recipient or a public disclosure. The sender must independently
retain and transmit the two printed digests (manifest digest first,
whole ZIP byte digest second) through an approved trusted channel.
A digest accompanying an untrusted file cannot authenticate its author.

An authorized recipient may inspect the retained package without the
original Git, CI or note inputs:

```bash
transport_args=(
  --transport "$RECEIVED_ZIP"
  --transport-manifest-sha256 "$INDEPENDENT_TRANSPORT_MANIFEST_PIN"
  --transport-sha256 "$INDEPENDENT_TRANSPORT_BYTE_PIN"
  --confirm-private-custody
)
python -m tools.issue160_local_rerun_handoff_package inspect-custody \
  "${transport_args[@]}" --output "$NEW_CUSTODY_RECEIPT"
```

The recipient tool verifies both independent pins, the exact archive
member roster, canonical metadata and deterministic navigation. It
rejects modified or unexpected members, nonregular members and
noncanonical ZIP bytes. It does not extract members, execute code,
authenticate test execution or replay the original native evidence.

Open the HTML only after successful verification and in an approved
offline environment. The CSV guard is not a universal spreadsheet
security guarantee; import it as text without formula evaluation.
Repeated association rows may refer to the same test outcome count:
never sum them as independently observed tests.

## Recipient: explicitly formulate a review response

Read the exact association IDs and existing task IDs in the supplement
or its verified navigation. Supply one or more explicit observation
rows with these exact fields:

| Field | Meaning |
| --- | --- |
| task_id | Existing selected handoff task |
| association_ids | Nonempty list of selected association digests belonging to that same task |
| action | observation, followup_requested or disagreement |
| note | Explicit self-declared reviewer text |
| additional_evidence_references | Existing canonical note evidence reference list, or [] |
| responds_to_event_sha256 | Active earlier note on the same task, or null |

Disagreement must reference an active prior same-task note. Withdrawals
remain in the canonical original journal withdrawal workflow.
Never include patient data, secrets or private source text in notes.
No note text or action is inferred from passing or adverse test counts.

The adapter attaches ordinary test_observation digest references to
the supplement, the exact inspection and the selected associations.
Additional evidence references must fit the existing note evidence
budget. The recipient label must match the intended handoff label;
the tool does not authenticate that label or establish independence.

With only the independently retained ordinary handoff and supplement:

```bash
python -m tools.issue160_local_rerun_handoff seal-response \
  --handoff "$ORDINARY_HANDOFF" --handoff-sha256 "$HANDOFF_PIN" \
  --supplement "$SUPPLEMENT" --supplement-sha256 "$SUPPLEMENT_PIN" \
  --reviewer "$REVIEWER_LABEL" --response-input "$EXPLICIT_RESPONSE_ROWS" \
  --confirm-private-custody --output "$NEW_CANONICAL_RESPONSE"
```

Or with the verified transport ZIP:

```bash
python -m tools.issue160_local_rerun_handoff_package seal-response \
  "${transport_args[@]}" --reviewer "$REVIEWER_LABEL" \
  --response-input "$EXPLICIT_RESPONSE_ROWS" --output "$NEW_CANONICAL_RESPONSE"
```

Both commands generate an ordinary canonical private review handoff
response, not a second journal format. Retain the explicit original
response rows and independently obtained response digest for sender
verification. Sending the response does not append any note.

## Sender: propose and verify the import

Before any import, independently reproduce the exact supplement,
original local inspection, original native changed-test report,
ordinary handoff and response. The original journal must still match.
If it changed while the recipient reviewed the evidence, issue a fresh
supplement and response; do not silently rebase.

The transport sender can independently verify the delivered package
against the native inputs using the verify-native command with the
original local_handoff_args, the three transport arguments and a
new output file.

```bash
response_args=(
  "${supplement_args[@]}"
  --reviewer "$REVIEWER_LABEL" --response-input "$EXPLICIT_RESPONSE_ROWS"
  --response "$CANONICAL_RESPONSE" --response-sha256 "$RESPONSE_PIN"
)
python -m tools.issue160_local_rerun_handoff propose-import \
  "${response_args[@]}" --output "$NEW_CANONICAL_PROPOSAL"
```

The resulting proposal uses the ordinary handoff import schema, not
a parallel note format. A response with changed or removed generated
evidence bindings does not reproduce. The existing journal chain
validator checks sequence, predecessor digest, exact task identity,
response and withdrawal semantics.

Use verify-import with the same arguments, --proposal and
--proposal-sha256, writing a new private verification receipt.
Do not use the unextended ordinary handoff import path as a substitute
for this independent test-evidence replay when importing a response
that originated from this supplement.

## Prepare a separate candidate journal snapshot

```bash
snapshot_args=(
  "${response_args[@]}"
  --proposal "$CANONICAL_PROPOSAL" --proposal-sha256 "$PROPOSAL_PIN"
  --candidate-directory "$NEW_PRIVATE_CANDIDATE_DIR"
)
python -m tools.issue160_local_rerun_handoff prepare-snapshot \
  "${snapshot_args[@]}" --output "$NEW_SNAPSHOT_RECEIPT"
```

The adapter replays the supplement-bound import and delegates to the
existing canonical snapshot publisher. The original journal is not
modified. The candidate directory must be new and outside the
repository, original journal and retained archives. The receipt must
be outside the candidate directory. Verify the candidate using the
same arguments plus --snapshot and --snapshot-sha256, writing a new
private receipt. No journal pointer is changed. Promotion is a
separate explicit operator decision, not an automatic consequence of
a passing test, successful integrity verification or reviewer note.

## Focused software checks

```bash
python -m pytest -q \
  tests_unit/test_issue160_local_rerun_handoff.py \
  tests_unit/test_issue160_local_rerun_handoff_package.py \
  tests_unit/test_issue160_private_review_handoff.py \
  tests_unit/test_issue160_private_review_snapshot.py
```

The tests use synthetic Git graphs, native retained replay fixtures,
minimized synthetic outcome observations, and exact private handoff
and snapshot operations. They do not establish clinical qualification.
