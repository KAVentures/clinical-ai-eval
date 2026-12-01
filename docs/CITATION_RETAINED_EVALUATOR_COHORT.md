# Reference-free retained evaluator cohort lock

Issue #160 §§2–5. This workflow extends the existing matched citation
cohort and protected policy studies. It uses their original response roster,
reference replay, evaluator comparison, paired diagnostics, routing
policies and declared separation audit. There is no additional clinical
scoring engine, approval mechanism or database.

## Why separate the reference and execution stages?

The older evaluator cohort consumes a replayable response and reference
report together. If a valid response plan exists but no clinician report
has been supplied, that interface deliberately has no replayable child
task roster. For prospective evaluator research, the operator needs to
retain the exact evaluator attempts before inspecting the independent
reference. A known task roster with missing reference labels is not the
same as an unknown task roster caused by an unavailable response.

The new lock records the original fixed collection inventory and
independently supplied response plans, declared evaluator presentation,
exact full or batched attempt inventories, output commitments and
artifact receipt commitments. Its API does not accept clinician reference
labels. The operator must independently retain the lock digest in
approved custody before reference access. The hash alone cannot establish
the real creation date, access chronology, reviewer independence,
provider identity or actual provider execution.

## Ordinary matched cohort

Run `python -m caeval.citation_evaluator_cohort_retained_cli` on approved
private infrastructure. Every command uses an existing private output
directory, exclusive `--out` path and independently retained pins.

1. `freeze` requires `--cohort-design --cohort-pin --evaluator-design
   --evaluator-pin --spec`. The spec contains protocol_sha256,
   presentation, policy_spec and research_only=true. The presentation
   array names every evaluator exactly once and contains evaluator_id,
   mode (full or batched), max_tasks, max_bytes and
   presentation_basis_sha256. Full mode requires null batch limits.
   Batched mode uses the original evaluator batch limits. The existing
   routing-policy spec freezes the candidate policy roster and rules.
2. `child-design` adds `--inventory --inventory-pin --design --design-pin
   --unit --arm --plan`. It regenerates the canonical comparison, routing
   policy and locked presentation for an exact available response cell.
   Neither a reference report nor primary reviewer labels are required.
3. `lock` uses the same cohort, inventory, evaluator and retained design
   artifacts and pins, with `--plans --attempt-sets`. The plans array
   contains unit_id, arm_id and the exact independently retained response
   plan. Each attempt-set entry contains unit_id, arm_id and evaluators.
   Direct evaluator entries contain evaluator_id, packet_sha256 and
   attempts. Batched entries contain evaluator_id, manifest,
   manifest_sha256 and batch_attempts, using the existing canonical
   retained attempt contracts. The exact locked presentation must match.
4. `verify-lock` adds `--lock-receipt --lock-pin` and independently
   replays the original lock without reading reference evidence.
5. `report` adds `--evidence` containing the original cohort's
   per-cell plan, submissions, report and report_sha256, keyed by unit_id
   and arm_id. It replays the original cohort reference, verifies the
   original artifact lock and joins references to the exact locked tasks.
   References may be missing or partial. A later reference cannot add
   a plan or change a locked task roster.
6. `verify` adds `--receipt --receipt-pin` and replays the final report.

Available plans without an evaluator attempt inventory contribute
unavailable predictions. Missing physical batches are distinct from
documented timeout or malformed returned text. Missing reference reports
use the original empty-submission reference calculation, explicitly
marked as absent reference evidence. Failed or unavailable responses
and missing response plans retain unknown task denominators. A full
declared reviewer roster does not imply favorable or determinate labels.

The final analysis reports original evaluator and policy metrics on
known task rosters, overall and by target arm. The original paired
evaluator diagnostic reports are retained as per-cell commitments.
Response cells and group identities stay visible. Missing-label logical
ranges do not account for unknown task rosters in unavailable plans.
The pooled task limit is the existing evaluator cohort bound; aggregate
canonical plan bytes and retained raw response bytes are each capped
at 24 MiB. Individual artifacts remain subject to their existing limits.

## Protected qualification and external partitions

The same CLI exposes protected-freeze, protected-child-design,
protected-lock, protected-verify-lock, protected-report and
protected-verify. Protected commands additionally require the original
split and pin, original protected policy design and pin, and retained
design and pin. The protected design requires exact equality of the
original and retained routing-policy specs.

Only protected response plans, evaluator attempts and reference proofs
are accepted. Unknown or development units are refused before their
artifact payloads are interpreted. The protected lock binds the
original split and the reference-free lock receipt. The final report
also requires the original access, attestations, as-of cutoff, separation
receipt and pin, and replays the original separation audit.

Qualification and external partitions have separate summaries and
target-arm views, with nonprotected planned cell counts explicitly
excluded. A detected collision or missing declared separation evidence
keeps the result diagnostic. No true blinding or training-data
contamination exclusion is established by metadata replay.

## Historical lock changes

`compare-locks` takes the original cohort, collection, evaluator and
retained design artifacts with pins, plus `--previous --current`.
Each snapshot contains plans, attempt_sets, receipt and receipt_sha256.
Both snapshots independently replay against the same immutable design
and original collection. `verify-change` adds receipt and receipt-pin.

The comparison identifies newly supplied or removed response plans,
changed or newly supplied evaluator artifact commitments, missing attempt
counts and output commitment changes. A malformed retained raw response
can be edited while its canonical unavailable output remains identical;
the exact artifact receipt still changes. No change receipt can replace
an earlier independently retained lock, establish real chronological
ordering, or retrospectively make a result prospectively registered.

## Verification and release

The committed synthetic tests cover original metric parity, complete
and partial reference rosters, unavailable responses, known task
rosters with missing labels, malformed/failed/missing evaluator attempts,
locked presentation substitution, exact artifact tampering, separate
protected partitions, separation gaps, aggregate budgets, historical
changes, CLI round trips and exclusive private publication.

The shared presentation helper is extracted from the existing controlled
citation screening path. Existing direct-only and optionally locked
controlled report shapes are intended to remain unchanged; the original
regression suite must confirm this.

Full local Git checkout could not resolve github.com. The new committed
pytest modules and full integration suite have not been executed.
Require successful integration CI and appropriate independent clinical
validation before considering a release. Neither software replay nor a
complete artifact roster implies clinical safety or deployment approval.
