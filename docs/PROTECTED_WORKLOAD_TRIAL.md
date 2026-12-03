# Protected randomized workload trial (research only)

Issue #160 sections 4–5 and R2 require evidence that oversight
policies can reduce measured physician workload at a prespecified
residual failure margin. Existing policy benchmark functionality
compares selection on a frozen reference roster using estimated
cost. This new experiment is separate: randomized assignment to
two policies, actual time observations, distinct outcome references,
explicit missingness and conservative randomization inference.

It is not a hospital workflow service, clinical trial approval,
deployment authorization, or evidence that human oversight can
be reduced today. Run synthetic or appropriately approved offline
research. No patient text or medical action is accepted.

## 1. Design and estimands

The input protected audit plan fixes a source roster and endpoint.
The trial uses the entire eligible roster, not the protected sample.
Freeze the cluster definition, patient grouping, allocation blocks,
policy and endpoint identities, research approvals, cost accounting,
independent reference protocol and noninterference assumptions
before assigning any cluster. Each patient group is confined to
one cluster. Groups can include multiple cases; the analysis never
treats those cases as independent randomized assignments.

The two randomized arms are control and candidate. Within each
block a fixed positive number of clusters is uniformly assigned
to candidate and the remaining clusters to control. Blocks must
contain both arms. Use genuinely independent, prospectively
committed random seed material, separate from the protected audit
seed; the software rejects exact seed reuse and replays the
domain-separated shuffle. The seed receipt is not evidence that
the design was actually followed or concealed.

The primary estimands are equal-cluster-weighted mean differences
(candidate minus control) in two outcomes:

* capped total active labor seconds per eligible unit, including
  allocated shared overhead;
* residual reference event rate per eligible unit.

Each outcome has a fixed potential value for each policy under
the assumption of no cross-cluster interference. The cost outcome
is min(total labor / eligible units, prespecified cap).
It is a deliberately bounded estimand, not an assumption that
actual cost cannot exceed the cap. Every observed uncapped cost
and cap exceedance is separately reported. The endpoint must
define residual event in the context of the exact reviewed
policy output; unavailable outputs remain unknown unless a
separate validated protocol supports a different endpoint.

The average over clusters is not a patient-weighted average if
clusters differ in size. The report includes descriptive unit
weighted totals, not a causal patient-weighted estimate.
Use blocks and clusters that reflect actual independent delivery;
operator learning, shared workflows, temporal trends and
spillover can violate the assumptions even if IDs are distinct.

## 2. Freeze and allocate

The workload specification contains trial_id, trial_protocol_sha256,
ethics_basis_sha256, control_policy_sha256, candidate_policy_sha256,
cost_protocol_sha256, reference_protocol_sha256,
cluster_definition_sha256, noninterference_protocol_sha256,
seed_commitment, review_blinding_key_commitment, units, blocks,
operator_ids, reference_reviewer_ids,
cost_cap_seconds_per_unit, candidate_minus_control_event_margin_bp,
minimum_seconds_saved_per_unit, family_alpha_bp and research_only=true.

Each unit has unit_id, source_sha256, cluster_id, block_id and
patient_group_sha256. Every unit in the protected audit appears
exactly once with matching source digest. Each block specifies
block_id and candidate_clusters. Operator and reference reviewer
rosters must be disjoint; the base primary and adjudication
roles are retained. The margin in basis points may be negative
for a prespecified improvement requirement. The labor savings
criterion is a nonnegative minimum number of capped seconds
saved per eligible unit. No clinical default is supplied.

Generate a distinct private 256-bit seed file containing seed_hex.
Use the commit-seed command and externally pin the commitment.
Do not reveal the seed until the design is locked.

    python -m caeval.oversight_workload_cli commit-seed --seed seed.json --output seed-commitment.json

    python -m caeval.oversight_workload_cli freeze --base base.json --base-sha256 BASE --spec trial-spec.json --output trial.json

    python -m caeval.oversight_workload_cli allocate --base base.json --base-sha256 BASE --plan trial.json --plan-sha256 TRIAL --seed seed.json --output allocation.json

The allocation receipt lists the assigned arm and its exact
assignment probability for every cluster. It is restricted
custodian material; this module does not operate a clinical
assignment system or authenticate operators.

## 3. Capture actual work, not estimated review duration

The observation spec has observation_protocol_sha256,
unit_statuses, shared_statuses, unit_sessions, shared_sessions,
reference_reviews. Every unit and cluster has an explicit
measurement state: complete_attested, partial or unavailable.
A complete attestation requires source evidence that all labor
was recorded, even if the observed count is zero. Missing work
must not be treated as zero cost. Unavailable status cannot
contain recorded sessions; partial status can contain any
observed subset.

A unit status contains unit_id, source_sha256, measurement_state,
actual_policy_sha256, adherence, measurement_basis_sha256,
policy_output_sha256 and output_status. Adherence is as_assigned,
crossed_over, not_delivered or unknown. The actual policy digest
must match the assigned or opposite policy, as appropriate.
Unknown or undelivered assignment has null actual policy digest.
Available output binds its exact source digest; unavailable output
has null digest. Undelivered policies cannot claim outputs.
Every unit remains in its randomized group, even after crossover.

Shared status contains cluster_id, measurement_state and
measurement_basis_sha256. Prespecify how shared overhead is
allocated to a cluster: coordination, documentation and policy
maintenance. Cross-cluster overhead must be allocated once using
the frozen accounting protocol, not chosen after observing
performance. Actual unrecorded setup, training and maintenance
cost may invalidate the comparison; audit the measurement process.

Every session has session_id, operator_id, target_id (unit or
cluster), component, started_at, ended_at, active_seconds and
measurement_source_sha256. Times are UTC seconds. Active time
cannot exceed elapsed time. The same operator cannot have
overlapping sessions across any components or targets. Distinct
operators can work simultaneously: labor seconds sum across
operators and are not wall-clock latency. Unit labor components
are primary_review, additional_review, adjudication, escalation,
context_retrieval, coordination, documentation and policy_maintenance.

Separate policy-operational labor from independent study
reference work. Reference labels are not treated as actual
policy work time, unless that time truly belongs to the delivered
policy under a separately defined accounting protocol. Report
external study burden separately when interpreting feasibility.

## 4. Independent endpoint reference

A reference row contains unit_id, source_sha256, allocation_sha256,
reviewer_id, label, reference_basis_sha256, policy_output_sha256
and blinded_attested. It must match both the original case
source and the exact available output. Labels: event, non_event,
indeterminate. Two independent primary references are required;
third review can resolve disagreement or two indeterminate
primaries, but cannot substitute for missing primary review.
Any known blinding gap leaves the label indeterminate.
The implementation validates submitted digests, not actual
identity, reference accuracy or source-content blinding.

A missing output, missing reviewer or unresolved adjudication
never becomes an automatic non-event. All assigned clusters
and eligible units remain in the denominator.

    python -m caeval.oversight_workload_cli freeze-observations --base base.json --base-sha256 BASE --plan trial.json --plan-sha256 TRIAL --allocation allocation.json --allocation-sha256 ALLOCATION --spec observations-spec.json --output observations.json

### Blinded reference delivery

Generate an independently random 256-bit key, separate from both
sampling seeds. Save the private key in a local owner-only JSON
file containing key_hex. The key must not be sent to a reviewer.
Commit it before the trial allocation:

    python -m caeval.oversight_workload_reference_cli commit-key --key private-key.json --output key-commitment.json

Use the resulting digest in review_blinding_key_commitment.
Initialize the observations envelope with measured labor and
output sources but an empty reference_reviews array.

    python -m caeval.oversight_workload_reference_cli packet --base base.json --base-sha256 BASE --plan trial.json --plan-sha256 TRIAL --allocation allocation.json --allocation-sha256 ALLOCATION --observations observations.json --observations-sha256 OBSERVATIONS --key private-key.json --reviewer READER --limit 100 --output packet.json

Each packet contains only opaque assignment identifiers and
source commitments, with no case IDs, policy arm or cost data.
The resolve-packet command accepts the same context and the
packet and packet-sha256 instead of limit. It returns the
restricted source mapping; NEVER deliver that mapping to the
reviewer. An approved custodian must actually blind the source
content and verify that no identifying policy metadata remains.
The keyed ordering is not a probability sample.

A reviewer submission contains assignment_id, source_commitment,
label, reference_basis_sha256 and blinded_attested per row.
The submit command accepts the same arguments as resolve-packet
plus rows. It produces a successor observations envelope inside
a receipt. The caller must transactionally check the original
observation head and persist both predecessor and successor.
It does not itself persist data or authenticate the reviewer.

Packets are bound to the exact observation checkpoint; changes
from another reader make old packets stale. Reissue and validate
under the custodian's approved procedure rather than silently
rebinding. An adjudicator sees only available outputs with two
completed disagreeing or indeterminate primary references.
Unavailable outputs cannot be assigned or falsely adjudicated.

## 5. Statistical method and limitations

For block h with N_h clusters, m_h assigned candidate, and
bounded cluster outcome Y in [0,R], the difference of the
two observed group means D_h is design-unbiased for the
block-average treatment effect under fixed potential
outcomes and complete randomization.

The exact randomization variance identity is

    Var(D_h) = S1_h^2/m_h + S0_h^2/(N_h-m_h) - Stau_h^2/N_h.

The finite population variance with divisor N_h-1 of a
variable in [0,R] is at most N_h/(N_h-1)*R^2/4. Dropping
the negative treatment-effect heterogeneity term yields
a conservative variance upper bound. With independent
uniform block randomization the variance of the weighted
estimator is bounded by the sum of squared block weights
times these block bounds. The weights are N_h/N, not
numbers of completed cases.

The reported interval uses Cantelli's one-sided inequality:

    radius = sqrt(V * (1-alpha_tail)/alpha_tail).

The square root is rounded upward on a rational grid.
The frozen family alpha is divided into four tails:
upper and lower for the two primary outcomes. The union
bound gives simultaneous coverage conditional on the
design, outcome and reference assumptions. No normal
approximation, asymptotic patient independence or missing
at random assumption is used.

If observed labor is incomplete, the capped cluster
outcome can range from its capped observed lower bound
to the cap. For residual events, unknown labels range
from non-event to event. These ranges bracket the
unobserved assigned-arm outcome under the stated
measurement assumptions, so their group difference
ranges bracket the actual randomized estimator.
Widen both sides by the conservative radius.

Independently, bound the full finite-frame treatment
effect by assigning each unknown counterfactual any
value in [0,R], retaining the observed assigned-arm
outcome ranges. Intersect the randomization interval
with this deterministic logical range. This does not
impute a counterfactual or claim to know the individual
treatment effect. It can remain extremely wide with
small experiments or heterogeneous outcomes.

A separate bounded exhaustive Fisher test, where
computationally feasible and all outcomes are known,
tests the sharp null that every cluster's outcome is
identical under both policies. It is exploratory, not
in the primary multiplicity family, and is not an
average-effect noninferiority test. A non-significant
test does not establish safety.

The primary arithmetic comparison requires both the
upper residual event difference bound at or below
the externally justified margin and the upper capped
labor difference bound at or below negative minimum
savings. The output does not establish clinical
noninferiority or actual uncapped workload reduction.
No decision is automatic.

    python -m caeval.oversight_workload_cli analyze --base base.json --base-sha256 BASE --plan trial.json --plan-sha256 TRIAL --allocation allocation.json --allocation-sha256 ALLOCATION --observations observations.json --observations-sha256 OBSERVATIONS --output report.json

Use verify with the same inputs and report/report-sha256.
The verifier recomputes all results, not just the hash.

## 6. Required further validation

The actual prospective protocol, source custody, independent
reviewer qualification, institutional authorization, reviewer
blinding, measurement fidelity, randomization chronology,
no-interference assumption and endpoint construct validity
must be independently established. The system does not
verify these by accepting digests. Cost caps should be
clinically and operationally justified before data collection;
report the uncapped workload and cap exceedances.

A real workload claim requires appropriately powered
independent replication on untouched clinical workflows,
sites and model versions with the complete cost accounting
and clinical failure endpoint. Small synthetic results are
software checks only. Native governance retains all release
authority. Do not reduce actual clinician oversight based
on this module alone.
