# Integrated detached research evidence dossier

Refs #160 §§2, 8, 10 and 13. This workflow composes the existing
detached history, sensitivity, integer diagnostics and native exact
revision comparison services. It is an offline restricted-metadata
dossier, not a second clinical evaluator or a committee safety case.

## Freeze the operator plan

Create a private JSON file with exactly these fields:

- `history_sha256`: independent retained history receipt digest.
- `snapshot_index_sha256s`: ordered independent index digests, including
  repeated positions; between two and twelve snapshots.
- `sensitivity_sha256s`: one ordered independent sensitivity digest
  per adjacent snapshot pair.
- `native_change_sha256s`: one optional native change digest per
  adjacent pair, or null. Missing native exact comparison is retained.
- `joint_spec_sha256`: independent digest of a frozen integer diagnostic
  specification, or null to leave this analysis unselected.
- `expected_checkpoint`: optional independently retained checkpoint
  object with `position` and `checkpoint_sha256`, or null.

Repeated ordered pairs must have identical sensitivity and optional
change commitments. Their analyses are computed once, with the result
linked at each declared position. Repeated positions are not new
independent encounters. Qualification and external partitions remain
separate. No selected component may silently disappear.

```sh
python -m caeval.citation_retained_detached_workflow_cli freeze-plan \
  --spec "$PRIVATE_SPEC" --out "$PRIVATE_PLAN"
```

Retain the plan digest independently. Do not copy an untrusted
dossier's embedded digest and use it as an external pin.

## Private input directory

The plan determines every required filename:

| Role | Filename |
|---|---|
| Retained history | history.json |
| Native index headers | snapshot_01.json, snapshot_02.json, ... |
| Adjacent sensitivity receipts | sensitivity_01.json, sensitivity_02.json, ... |
| Selected native change receipts | native_change_01.json, ... |
| Selected diagnostic spec | joint_spec.json |

Indexes are metadata headers, not export directories. Only selected
native change files and the selected joint spec are allowed. The
private directory must contain exactly the generated role roster,
with no unrelated files, symlinks or public-readable artifacts.
All parent paths must satisfy the existing private filesystem helpers.

Each input is authenticated against the independently pinned plan
before reading the next member. The history must bind the entire
ordered snapshot sequence. Each index must bind its checkpoint and
frozen study, and adjacent headers must satisfy native pair preflight.
The sensitivity and optional native change receipts must bind their
respective snapshots. Joint enumeration resource limits are checked
across distinct ordered pairs before the sensitivity files are opened.

## Build and independently verify

```sh
python -m caeval.citation_retained_detached_workflow_cli build \
  --plan "$PRIVATE_PLAN" --plan-pin "$INDEPENDENT_PLAN_PIN" \
  --input-dir "$PRIVATE_INPUTS" --out-dir "$PRIVATE_DOSSIER"
```

The exclusive output directory contains the plan, all selected input
metadata, structural history and sensitivity receipts, the sensitivity
history diagnostic, selected joint and exact comparison outputs,
a workflow summary report and an index written last. Every member is
role-bound and digest-bound. The output byte budget includes the
index. Publication is not a transactional vault or crash-proof
filesystem; retain the independently received index digest.

```sh
python -m caeval.citation_retained_detached_workflow_cli verify \
  --plan "$PRIVATE_PLAN" --plan-pin "$INDEPENDENT_PLAN_PIN" \
  --dossier-dir "$PRIVATE_DOSSIER" --index-pin "$INDEPENDENT_INDEX_PIN" \
  --out "$PRIVATE_VERIFICATION"
```

Verification validates the complete header and role roster before
member reads, authenticates each member on the existing descriptor-bound
reader, and reproduces all selected calculations from the packaged
inputs against the independent plan. A resealed malicious report
cannot survive deterministic replay. The packaged plan must agree with
the separate retained plan. The output receipt does not authorize
clinical release or claim original scientific replay.

## Interpretation

The report explicitly distinguishes unselected joint diagnostics,
selected diagnostics whose aggregate searches completed, and selected
diagnostics that returned necessary bounds because searches were
unrequested or incomplete. Optional native comparisons are checked
or marked not supplied. Any selected inconsistent input refuses the
whole operation rather than publishing an apparent partial success.

The original full study inputs, scientific replay, independent
physician qualification, clinical outcome studies, actual provider
execution, authorization, privacy governance and committee review
remain separate requirements. Digests, group counts and all derivative
receipts remain restricted research metadata. The dossier does not
establish anonymization, clinical truth, authenticated chronology,
individual reference assignments, population safety or deployment
authority. No production or clinician-facing use is claimed.
