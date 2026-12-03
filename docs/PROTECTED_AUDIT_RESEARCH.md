# Protected audit research extensions (experimental)

The protected physician audit implements an isolated portion of issue #160
sections 3–5. See PROTECTED_PHYSICIAN_AUDIT.md for the core workflow. These
extensions connect the native holdout audit, prespecified sample allocation,
evaluator error measurement and fixed-budget policy comparison. They are
standalone APIs and local CLIs, not an institutional application or a
clinical qualification mechanism.

## 1. Verified native holdout linkage

Use the existing dataset_integrity module to audit the native dataset
manifest, including its keyed receipt and declared leakage checks. The
bridge refuses FAIL and INCOMPLETE receipts and independently replays the
native audit. It requires the complete test partition, with distinct
non-null patient, lineage and content keys across its rows. If the intended
analysis unit is an episode or a clustered set of repeated measurements,
construct and approve an appropriate independent-unit manifest upstream;
do not split variants into apparently independent records.

The bridge takes a private metadata sidecar with exactly one row per native
test record: record_id, stratum_id, priority, estimated_review_seconds.
Every row is required, including unavailable or low-priority candidates.
The settings JSON is the core audit spec without frame or scope_sha256;
instead it has protocol_sha256, externally pinned to the approved study
endpoint, identity, population and reference procedure.

Two distinct 32-byte keys are needed. The key JSON contains native_key_hex
and opaque_key_hex. The native key is the same key used to create the
native dataset integrity receipt; the opaque key is separately generated.
On POSIX the key file must be owned by the operator and mode 0600 or more
restrictive, with one hard link and no symlink. The bridge exports opaque
HMAC-derived unit IDs and source commitments rather than raw record
identifiers. The source_sha256 field in this adapter is a keyed commitment
to the native source digest and its record ID; it is not the raw source hash.
A private operator-only packet resolution step maps current blinded
assignments back to the native record IDs. Never give this mapping, the
native manifest or the keys to blinded reviewers.

    python -m caeval.oversight_evaluator_cli freeze-holdout --manifest manifest.json --native-receipt receipt.json --keys keys.json --metadata metadata.json --settings settings.json --output binding.json

    python -m caeval.oversight_evaluator_cli verify-holdout --manifest manifest.json --native-receipt receipt.json --keys keys.json --metadata metadata.json --settings settings.json --binding binding.json --binding-sha256 BINDING

    python -m caeval.oversight_evaluator_cli extract-audit-plan --binding binding.json --binding-sha256 BINDING --output audit-plan.json

Extracting an audit plan verifies envelope integrity only; the native
manifest and keys are required for full native verification. The extracted
plan is compatible with the core audit CLI. After drawing and creating a
packet, the trusted operator may use resolve-private-packet with the same
native inputs, binding and pinned binding digest, draw and pinned draw
digest, packet and pinned packet digest, reviewer ID, optional current
review rows and an exclusive output. That mapping is restricted clinical
workspace metadata, not a deidentified exchange package.

This adapter verifies declared linkage and manifest integrity, not the
authenticity of the underlying records, true patient independence, clinical
inclusion, operator permissions or absence of undocumented data exposure.

## 2. Rare-event zero-event allocation grid

Given a pinned core plan, provide every stratum's allowable positive sample
sizes, for example:

    [
      {"stratum_id":"low", "sample_sizes":[20,40,80]},
      {"stratum_id":"high", "sample_sizes":[10,20,40]}
    ]

For each option compute the exact finite-population upper count if every
sampled reference is a resolved non-event, splitting alpha equally across
the strata. The allowable total count is floor of the frame population
times the prespecified ceiling. Sparse dynamic programming selects the
minimum expected primary-review seconds among the supplied combinations
whose summed zero-event upper count is within the allowable count.
A state with a greater upper count and no better cost/sample objective is
dominated. Costs are exact rationals derived from two reviews per unit
and frozen estimated durations. If no supplied combination is feasible,
report the smallest attainable upper rate and no selected allocation.

The selected option is conditional on zero events, valid labels, the
specified fixed frame and the sampling assumptions. It is not a power
calculation under a nonzero event rate, does not account for adjudication
cost or unrecorded review time, and makes no global optimality claim beyond
the supplied grid. It reports the worst upper rate under one unknown label
in any selected stratum. A real sample design must be locked before seed
reveal or reference exposure. Do not select among designs after observing
outcomes.

    python -m caeval.oversight_research_cli allocation --plan audit-plan.json --plan-sha256 PLAN --grid grid.json --output allocation.json

    python -m caeval.oversight_research_cli verify-allocation --plan audit-plan.json --plan-sha256 PLAN --grid grid.json --report allocation.json --report-sha256 ALLOCATION

## 3. Fixed-unit-budget review policy benchmark

A reference custodian separately seals a label roster containing exactly
one row per eligible unit, with unit_id, source_sha256 and label (event,
non_event, indeterminate). The reference roster must come from an
independently approved procedure. The benchmark cannot verify independence
or adjudication, and must not substitute AI agreement for physician reference.
The custodian must withhold the labels from policy development. A digest
binds a roster but is not encryption or evidence of access history.

    python -m caeval.oversight_research_cli seal-reference --plan audit-plan.json --plan-sha256 PLAN --rows independent-reference.json --output reference.json

Freeze a benchmark specification with benchmark_id, reference_sha256,
seed_commitments (one to thirty distinct commitments), unit_budget,
baseline_policy_id and policies. All policies must review exactly the
same number of units. Supported policies:

- probability_only: a positive fixed probability allocation in every
  stratum, zero discovery budget; the baseline must be of this kind.
- protected_plus_discovery: a positive fixed probability allocation in
  every stratum plus a nonzero discovery budget.
- priority_only: no probability strata in the policy, discovery_budget
  equal to the full budget. This is an intentionally nonrepresentative
  comparator; it cannot produce a probability estimate or confidence bound.

Every policy object contains policy_id, kind, strata, discovery_budget.
The priority comes from the already frozen base frame. No outcomes are
consulted during policy freeze or assignment. Match the reference scope,
unit budget and preregistered seeds, then reveal all seeds (a JSON array of
64-character hex values), and analyze the fixed reference roster.

    python -m caeval.oversight_research_cli freeze-benchmark --plan audit-plan.json --plan-sha256 PLAN --spec benchmark-spec.json --output benchmark-plan.json

    python -m caeval.oversight_research_cli benchmark --plan audit-plan.json --plan-sha256 PLAN --benchmark benchmark-plan.json --benchmark-sha256 BENCHMARK --reference reference.json --seed-reveals seeds.json --output benchmark-result.json

    python -m caeval.oversight_research_cli verify-benchmark --plan audit-plan.json --plan-sha256 PLAN --benchmark benchmark-plan.json --benchmark-sha256 BENCHMARK --reference reference.json --seed-reveals seeds.json --report benchmark-result.json --report-sha256 RESULT

Results include per-seed captured and missed known failures, unknown
reference counts, possible capture fractions conditional on there being
events, unreviewed finite-frame risk ranges, estimated review workload,
paired descriptive differences from the probability-only baseline, and
whether a probability upper bound covers all possible reference completions.
A fixed known-event count of zero does not imply perfect capture. Unresolved
labels do not disappear from the denominator.

Repeated seeds resample the same reference frame; they are not independent
patient observations. Equal unit budgets are not equal observed clinician
time. Reported differences are descriptive, not significance tests, external
validation, policy selection recommendations or proof of a workload reduction.
An independently locked untouched evaluation frame, measured clinician time
and qualified reference labels are required for the flagship study.

## 4. Evaluator-error qualification measurements

Before reference exposure, lock an independently identified screening
evaluator and its complete output roster. Each row contains unit_id,
source_sha256 and screening_output (event, non_event, abstain). Represent
failed or missing model output as abstain rather than removing the unit.
The evaluator_sha256 must identify the exact model and runtime configuration,
prompt, tools, endpoint and decision policy as applicable. A hash alone
does not establish the identity or integrity of the external system.

    python -m caeval.oversight_evaluator_cli freeze-predictions --plan audit-plan.json --plan-sha256 PLAN --evaluator-sha256 EVALUATOR --rows screenings.json --output predictions.json

Use the same protected probability draw and independent review records
from the core audit.

    python -m caeval.oversight_evaluator_cli measure-evaluator --plan audit-plan.json --plan-sha256 PLAN --draw draw.json --draw-sha256 DRAW --predictions predictions.json --predictions-sha256 PREDICTIONS --reviews reviews.json --output evaluator-report.json

    python -m caeval.oversight_evaluator_cli verify-evaluator --plan audit-plan.json --plan-sha256 PLAN --draw draw.json --draw-sha256 DRAW --predictions predictions.json --predictions-sha256 PREDICTIONS --reviews reviews.json --report evaluator-report.json --report-sha256 REPORT

For each screening category and probability stratum, count the sampled
known events, non-events and unresolved clinical references in that category.
The joint event/category indicator is a known zero outside the category.
Invert exact finite-population lower-tail tests to bound event counts;
use the complement to obtain lower bounds, allocating error probability
alpha/(6H) per direction, category and stratum. Intersect these intervals
with deterministic category-population and known sample constraints.
The resulting simultaneous rectangular count intervals conservatively bound
sensitivity, specificity, predictive values and missed-event burden. Unknown
denominators are explicit. Abstentions are not counted as successful event
or non-event detection. Residual risk among non-event screening outputs uses
the known full-frame non-event output count as denominator, not only
successfully reviewed records.

Discovery labels remain visible but are not incorporated in the probability
bounds. If known discovery outcomes conflict with the statistical intervals,
the report flags conflicting evidence for investigation. Such a conflict
can arise from sampling uncertainty as well as an integrity or reference
problem. Do not interpret the favorable side of a confidence bound in
isolation. No evaluator is clinically qualified by this module; every
report retains decision_grade=false and deployment_authorized=false.

## Scientific and institutional gates

The implementation is a research contract for a bounded, fixed finite frame.
Its statistical guarantees are conditional on probability sampling and
valid resolved reference labels. It does not establish evaluator correctness
against independent physicians, source truth, representative future patient
populations, clinician reliance, hospital workflow benefit, or real-world
safety. Integration into the canonical institutional access, evidence and
review services must follow the issue #160 consolidation baseline. Do not
change any separately locked physician study protocol, use the code on real
clinical data without appropriate authorization, or auto-promote a claim.
