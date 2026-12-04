# Detached research dossier: reviewer projection

Issue #160 §§2, 8, 10, 13. This is a private **aggregate research
review**, not a clinical decision interface. It is an adapter over
the existing canonical integrated dossier verification. It does not
introduce a risk model, clinical scoring system, independent
encounter count, or clinical approval.

After retaining the independently produced workflow plan and index
pins, use:

```sh
python -m caeval.citation_retained_detached_workflow_review_cli review \
  --plan "$RETAINED_PLAN" --plan-pin "$PLAN_PIN" \
  --dossier-dir "$PRIVATE_DOSSIER" --index-pin "$INDEX_PIN" \
  --out "$PRIVATE_REVIEW"
```

The command verifies all indexed members and replays the selected
metadata calculations. It then projects an explicit response and
semantic-domain denominator table for every declared adjacent pair,
protected partition and target arm. It preserves the source index and
analysis pins, historical views and first ordered pair positions.

## Interpreting the projection

Each response view keeps planned responses, known task rosters,
unknown task rosters, same/different reference commitments, and
previous/current reference attachment status counts distinct. Each
domain view retains the adverse, nonadverse and unknown reference
counts and all nine named transition event ranges from the original
sensitivity report. These are counts of semantic tasks, not patients
or outcome risks. Overall rows overlap their by-arm rows, and neither
can be counted as additional independent encounters.

The optional integer diagnostic is shown as not selected, completed,
not requested, node budget exhausted or global budget exhausted.
Necessary flow and exact scalar count ranges remain separate.
Completed search counts concern feasible aggregate matrices; they do
not establish a joint assignment across overlapping outcome strata.
Native exact matrix comparison status and number of checked scalar
coordinates are separate from clinical validity.

The historical view distinguishes endpoint changes, repeated
task-transition instances and conservative ever-changing-task bounds.
Returning to an identical endpoint can hide intervening changes if
only endpoints are examined. Unknown labels and missing task rosters
are not silently converted into negative labels.

Declared evidence gap codes identify missing rosters, unknown
reference categories, absent response-level projection, incomplete
or unselected aggregate searches, and missing exact comparisons.
They also preserve unavoidable scientific gaps: independent encounter
denominators, original clinical replay and clinical qualification.
These are not a ranked worklist or a clinical priority assignment.
Coverage counts summarize unique ordered-pair views only, not
patients, probabilities or independent evidence.

The entire JSON receipt is restricted metadata. It contains no raw
clinical passages or individual task assignments, but the opaque
arm IDs, digests and small aggregate counts can remain sensitive.
Do not publish it as anonymized information or use it as an
authorization to export, share or deploy.

```sh
python -m caeval.citation_retained_detached_workflow_review_cli verify \
  --plan "$RETAINED_PLAN" --plan-pin "$PLAN_PIN" \
  --dossier-dir "$PRIVATE_DOSSIER" --index-pin "$INDEX_PIN" \
  --receipt "$PRIVATE_REVIEW" --receipt-pin "$REVIEW_PIN" \
  --out "$PRIVATE_REVIEW_REPRODUCED"
```

Verification replays the actual dossier and reproduces the review;
a self-consistent rehashed change to a count or gap list is refused.
The private filesystem readers require independent pins and exact
rosters. No raw clinical or source transport directory is opened in
this review operation, and no scientific replay is established.

## Human-readable companion

Use the same pinned dossier inputs with the `brief` command, and
`--view-mode overview` or `--view-mode complete`. The output is a
private JSON receipt containing deterministic plain text in
`payload.text`, suitable for display by a local approved viewer.
The default overview includes all pair/partition/arm/domain aggregate
rows and historical views, exact native matrices when supplied, and
explicitly counts conditioned strata omitted from the text. The
complete mode includes every fixed evaluator and fixed policy stratum,
including its own reference margins, transition constraints and
disclosed exact native matrix if available. The structured review
remains the complete underlying projection.

```sh
python -m caeval.citation_retained_detached_workflow_review_cli brief \
  --plan "$RETAINED_PLAN" --plan-pin "$PLAN_PIN" \
  --dossier-dir "$PRIVATE_DOSSIER" --index-pin "$INDEX_PIN" \
  --view-mode overview --out "$PRIVATE_BRIEF"
```

Use `verify-brief` with the same mode, `--receipt "$PRIVATE_BRIEF"`
and independent `--receipt-pin "$BRIEF_PIN"` to reproduce the text.
The brief refuses excessive text rather than silently truncating
rows. No clinical passages or source case contents are rendered;
opaque identifiers and small counts remain restricted. The CLI
does not print the report to stdout or make it public. Exact
disclosed counts are not independently replayed clinical evidence,
and a completed aggregate search is not a clinical validation.

## Installed interface inventory and synthetic acceptance

```sh
python -m caeval.citation_retained_detached_workflow_capabilities_cli inspect \
  --out "$PRIVATE_INTERFACE_INVENTORY"
```

This checks installed module imports, callable API entry points and
actual argparse subcommands, flags, defaults and required private
outputs against an explicit dependency roster. It lists regression
targets and documentation, not results from those tests. It does not
claim a merged branch, successful CI, scientific maturity or a
deployed hospital product. It is separate from the generated runnable
clinical family capability table.

To run the new integration acceptance in a development checkout:

```sh
python -m pytest -q \
  tests_unit/test_citation_retained_detached_workflow_capabilities.py \
  tests_unit/test_citation_retained_detached_workflow_review.py \
  tests_unit/test_citation_retained_detached_workflow_review_cli.py \
  tests_unit/test_citation_retained_detached_workflow_integration.py
```

The integration fixtures exercise the canonical matched and protected
native exports, intake, source replay, verified dossier, review and
append-only continuity, including optional selection changes and
refused tampering. They do not execute an actual clinical study or
replace the separately governed physician validation programme.
