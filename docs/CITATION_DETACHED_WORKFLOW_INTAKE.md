# Native detached transport intake for the research dossier

Refs #160 §§2, 8, 10, 13. The existing integrated workflow requires
one independently retained history, index per snapshot, sensitivity per
adjacent pair, and optional native change and joint specification
receipts. This adapter removes manual receipt assembly using the
canonical native detached transport and history readers. It does not
replace the scientific study replay or create a new evaluator.

## Independent source commitments

Prepare a private JSON source specification with exactly:

- `snapshot_index_sha256s`: ordered independently retained native
  detached export index digests (two through twelve positions).
- `native_change_sha256s`: one optional independently retained original
  native change receipt digest per adjacent pair, or null.
- `joint_spec_sha256`: optional independently retained joint diagnostic
  specification digest, or null.
- `expected_checkpoint`: optional independently retained prefix checkpoint
  with position and checkpoint_sha256, or null.

An optional native change is selected at every occurrence of the same
ordered pair or at none; it cannot silently disappear from a repeated
pair. Independent source pins must be retained by the operator. New
history and sensitivity pins are computed during this intake; they were
not independently held before intake. Their separate retention after
intake is an explicit custody action, not proof of authorship.

```sh
python -m caeval.citation_retained_detached_workflow_intake_cli freeze-source \
  --spec "$PRIVATE_SPEC" --out "$PRIVATE_SOURCE_SPEC"
```

Record the source spec digest independently. Keep the original raw
clinical study directories and physician submissions outside this
workflow.

## Derive private preparation package

```sh
python -m caeval.citation_retained_detached_workflow_intake_cli derive \
  --source-spec "$PRIVATE_SOURCE_SPEC" --source-spec-pin "$SOURCE_PIN" \
  --snapshot-dir "$OLD_EXPORT" --snapshot-dir "$NEW_EXPORT" \
  --out-dir "$PRIVATE_INTAKE"
```

Provide one directory per declared snapshot position. If the source
spec selects an optional native change at adjacent pair position 1,
add `--native-change 1 "$PRIVATE_CHANGE_RECEIPT"`. Provide the flag
for each selected position, including repeated positions. If joint
diagnostics are selected, add `--joint-spec "$PRIVATE_JOINT_SPEC"`.
Unknown, missing or duplicate optional source positions are refused.
All inputs and output parent directories must satisfy the existing
private filesystem requirements.

The canonical history engine checks each native index on the original
descriptor before reading its transport members; the next index must
preserve the frozen study. The intake collector retains only the
adjacent pair of full native transports and the generated metadata.
Recurring pair sensitivity calculations are reused; every transport
and explicitly provided native change occurrence is still checked.
The source anchor is checked before optional native change reads.
Selected native exact matrix comparisons and joint diagnostics
remain mandatory downstream when selected; their resource budgets
and native receipt associations are checked during intake.

The preparation package contains source_spec.json, plan.json,
history.json, ordered snapshot and sensitivity receipts, selected
optional input receipts, report.json, and a role-bound index.json
written last. A package is not a public release or a clinical
authorization. Retain the intake index digest and generated plan
digest separately from the directory.

## Metadata-only inspection, dossier generation, and source replay

```sh
python -m caeval.citation_retained_detached_workflow_intake_cli inspect-intake \
  --source-spec "$PRIVATE_SOURCE_SPEC" --source-spec-pin "$SOURCE_PIN" \
  --intake-dir "$PRIVATE_INTAKE" --intake-index-pin "$INTAKE_PIN" \
  --out "$PRIVATE_INTAKE_CHECK"
```

This checks the exact indexed package and generated plan, source
selection and repeated snapshot margin consistency. It does not open
the source transports again.

```sh
python -m caeval.citation_retained_detached_workflow_intake_cli build-dossier \
  --source-spec "$PRIVATE_SOURCE_SPEC" --source-spec-pin "$SOURCE_PIN" \
  --intake-dir "$PRIVATE_INTAKE" --intake-index-pin "$INTAKE_PIN" \
  --out-dir "$PRIVATE_DOSSIER"
```

This uses the original integrated workflow to reproduce every selected
metadata analysis, including any exact native matrix and joint
diagnostic checks. Missing optional analyses remain visible. Use the
original dossier verify command with the independently retained
plan and dossier index digest.

For a fresh transport derivation, use `replay-source` with the same
source spec and ordered source directories, optional source flags,
`--intake-index-pin "$INTAKE_PIN"` and a private `--out` receipt
instead of the output directory. It recomputes the original preparation
index and refuses any mismatch. This is stronger than metadata-only
inspection of the prepared directory, but is still detached transport
verification rather than scientific replay of the original evidence.

For early mismatch detection, also supply `--retained-intake-index`
with the previously retained index.json. The index must match the
independent `--intake-index-pin` and the source specification. The
operator still supplies the independent pin; the header is never used
as its own trust anchor. The replay compares the source spec and
selected joint spec before opening transports, every generated index
and sensitivity commitment as soon as it is available, the derived
history before optional changes, and each selected change receipt in
order. The final plan, report and full index must also reproduce.
A mismatch stops subsequent source reads and prevents success output.
Without this optional header the digest-only replay still recomputes
and matches the full independently retained intake index.

## Claim boundaries

All output remains restricted research metadata. Independently
supplied commitments do not establish authorship, source independence,
reviewer blinding, actual provider execution, authenticated chronology,
or complete study coverage. Freshly derived metadata does not prove
that a new clinical label is more correct than an old one. No
individual assignments, clinical qualification, population risk,
decision-grade claim, or deployment authorization is established.

No tests in this guide are clinical experiments. Synthetic regression
fixtures exercise the software; successful CI would not constitute
clinical validation. The Python 3.11 failure identified in PR #164
was corrected by comparing internal tuple-keyed integer matrices
directly rather than serializing them through canonical JSON.
The stricter preflight rejects inconsistent wrapper counts before
raw reads; separate regression tests retain the full replay gate.
