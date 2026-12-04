# Scoped private proposal source inspection

The native dependency reconciliation view accounts for every changed
path reference in the frozen proposals, including paths whose exact
entries already match the candidate. A matching entry does not prove
that the dependency's behavior has been preserved. In particular,
branch-only matching paths may need independent source inspection.

This workflow extends the existing bounded private Git blob preview
to any explicitly selected proposal path. It preserves the original
source task and journal task identities. It never creates a new review
task merely because a path was selected.

See [ISSUE160_NATIVE_SOURCE_RECONCILIATION_VIEW.md](ISSUE160_NATIVE_SOURCE_RECONCILIATION_VIEW.md)
for preparing the native reconciliation and common replay arguments.
Retain all original independent evidence pins and private inputs.

## Select exact proposal references

Create an approved private JSON file containing an ordered list of
explicit selections. Each selection is identified by its dependency
PR number and exact changed path, not by a local working-tree path,
glob or wildcard. For example, the following is synthetic input:

```json
[
  {"dependency_pr": 1, "path": "caeval/old.py"},
  {"dependency_pr": 1, "path": "caeval/new.py"}
]
```

The selection is limited to 32 references. Duplicate references are
refused. The same changed path from two distinct proposals is two
separate references and can be selected independently. A path outside
the frozen proposal roster is refused, even if it exists in the
local working tree.

Freeze the selection against the exact reconciliation observation:

```bash
python -m tools.issue160_scoped_source_inspection freeze \
  --reconciliation "$RECONCILIATION_JSON" \
  --reconciliation-sha256 "$RECONCILIATION_PIN" \
  --selection "$PRIVATE_SELECTION_JSON" \
  --confirm-private-custody --output "$NEW_INSPECTION_PLAN"
```

Freeze is a metadata-only operation. It does not read Git blobs or
verify that the underlying retained reconciliation is authentic.
The inspection plan binds the selection IDs, existing review tasks,
exact path and branch observation commitments, candidate identity
and original journal digest. Capture must reproduce the plan and
native reconciliation before any selected source excerpts are read.

## Capture the source inspection

Use the common Bash argument array from the reconciliation guide,
which includes the exact native package, provider evidence, original
review plan and note journal. Add:

```bash
inspection_args=(
  "${args[@]}"
  --reconciliation "$RECONCILIATION_JSON"
  --reconciliation-sha256 "$RECONCILIATION_PIN"
  --inspection-plan "$INSPECTION_PLAN"
  --inspection-plan-sha256 "$INSPECTION_PLAN_PIN"
)
python -m tools.issue160_scoped_source_inspection capture \
  "${inspection_args[@]}" --output "$NEW_INSPECTION_JSON"
```

The capture replays the native reconciliation, then uses the existing
bounded immutable Git blob reader. Only the exact selected proposal
references are previewed. No candidate code, working-tree file,
external diff driver, symlink target or gitlink content is executed
or traversed. The preview retains four sides of each selected path:
fork, proposal, reviewed main and candidate.

The existing preview engine limits ordinary blob size, aggregate
unique blob bytes, line count, line length, diff size and total report
bytes. Oversized, unsupported or unavailable content remains explicit.
A missing path is not a zero-length blob; an empty file addition or
mode change can have the same visible text but a different exact
Git entry. Shared blob bytes can be reused across selected references.

Only the preview extraction step is scoped to selected source text;
the preceding native reconciliation independently replays the
required source, Git tree and package evidence for the frozen scope.

Generate an offline browser view from the same arguments:

```bash
python -m tools.issue160_scoped_source_inspection_html capture \
  "${inspection_args[@]}" --output "$NEW_INSPECTION_HTML"
```

It shows the exact source entries and their preview states, bounded
fork/proposal, proposal/candidate and main/candidate comparisons.
Dynamic source text is escaped and is displayed as inert text.
There are no scripts, external resources or submission controls.
The report is private: source excerpts may contain sensitive project
material. Do not send or publish it without approved custody and
explicit disclosure authorization. It is not encrypted by the tool.

Record the printed digest independently. JSON capture prints its
envelope digest; HTML capture prints the SHA-256 of exact bytes.
Use the corresponding module's verify command with the same original
inputs, `--report` and `--report-sha256`, and a new output path.
Verification regenerates the entire report from native evidence,
not just its displayed commitments.

## Explicit reviewer response

The inspection does not generate a reviewer judgment. A reviewer
must formulate their own observation, follow-up request or
disagreement. No private source excerpt is automatically copied
into the note. Do not include patient data, credentials, raw source
text or other secrets in note text.

Prepare an ordered private JSON list of response rows, each with
the following exact fields:

| Field | Meaning |
| --- | --- |
| selected_reference_ids | Nonempty list of selection IDs from this inspection |
| journal_task_id | Existing journal task shared by all selected references |
| reviewer_label | Self-declared reviewer label |
| action | observation, followup_requested or disagreement |
| note | Explicit reviewer text |
| additional_evidence_references | List of existing note evidence references, or [] |
| responds_to_event_sha256 | Active earlier note on the same task, or null |

For a disagreement, the response event digest is mandatory. A
withdrawal must use the existing journal withdrawal workflow, not
this inspection-response path. A response can reference several
inspected paths within one branch task; paths belonging to different
journal tasks must be separate responses. Each note retains the
inspection receipt digest and exact inspected-row digest for each
reference. Together with additional references, these must fit the
existing note evidence budget.

```bash
python -m tools.issue160_scoped_source_review_response seal-response \
  --inspection "$INSPECTION_JSON" \
  --inspection-sha256 "$INSPECTION_PIN" \
  --response-input "$PRIVATE_RESPONSE_INPUT" \
  --confirm-private-custody --output "$NEW_SEALED_RESPONSE"
```

Sealing validates metadata and response structure; it does not
authenticate the reviewer or independently validate any additional
evidence. The source response proposal replays the exact inspection
and confirms the exact original journal before constructing the
append-only candidate suffix:

```bash
response_args=(
  "${inspection_args[@]}"
  --inspection "$INSPECTION_JSON"
  --inspection-sha256 "$INSPECTION_PIN"
  --response "$SEALED_RESPONSE"
  --response-sha256 "$RESPONSE_PIN"
)
python -m tools.issue160_scoped_source_review_response propose \
  "${response_args[@]}" --output "$NEW_PROPOSAL_JSON"
```

A stale journal, cross-task response, withdrawn response target,
duplicate evidence reference or altered inspection is refused.
Responses in this batch refer only to notes active in the retained
original journal; do not use an event proposed within the same
batch as a response target. The original journal is unchanged.

Verify the proposal with the same arguments and original proposal
digest using the verify command. The new proposal is a private
document containing proposed note bodies, not an accepted decision.

## Prepare a candidate journal snapshot

The existing private journal snapshot tool supports the new
source-inspection proposal without a separate journal format.

```bash
python -m tools.issue160_private_review_snapshot prepare-source \
  "${response_args[@]}" \
  --journal "$ORIGINAL_JOURNAL_JSON" --journal-sha256 "$ORIGINAL_JOURNAL_PIN" \
  --proposal "$SOURCE_PROPOSAL_JSON" --proposal-sha256 "$SOURCE_PROPOSAL_PIN" \
  --candidate-directory "$NEW_PRIVATE_CANDIDATE_EVENT_DIR" \
  --output "$NEW_PRIVATE_SNAPSHOT_RECEIPT"
```

The snapshot tool verifies the source proposal independently,
replays the existing canonical note extension, preserves every
original event and writes only to a new private event directory.
It compares the candidate journal to the proposed journal
commitment. Use verify-source with the same original inputs and
the separately retained snapshot receipt and digest to reproduce
the candidate directory. The receipt must be outside the event
directory. No current-journal pointer is updated. Do not replace
the original journal without an explicit operator decision.

A later journal requires a fresh native reconciliation, source
inspection and response. No automated rebase or task closure is
performed. Reviewer labels remain self-declared; a note about
source evidence is not a source preservation approval, independent
review attestation, clinical validation or authorization to merge.

## Tests

```bash
python -m pytest -q \
  tests_unit/test_issue160_scoped_source_inspection.py \
  tests_unit/test_issue160_scoped_source_inspection_html.py \
  tests_unit/test_issue160_scoped_source_review_response.py \
  tests_unit/test_issue160_scoped_source_review_snapshot.py \
  tests_unit/test_issue160_private_review_snapshot.py
```

The focused checks use actual synthetic Git graphs and the existing
canonical replay fixtures. They assess software behavior, resource
limits, selected-scope privacy, exact append-only event preservation
and deterministic output. They do not establish clinical outcomes.
