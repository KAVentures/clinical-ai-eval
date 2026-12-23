# Protected multi-evaluator panels and external replication

This experimental research workbench addresses issue #160
sections 3–5 and R2–R3. The protected paired-evaluator
implementation compares two judges. Here, complete joint
screening patterns across up to eight separately identified
evaluators support multiple prespecified hypothetical routing
policies, common-mode error analysis and external replication.
The native clinical assurance, qualification and governance
services remain authoritative. No real review, triage, patient
action, automated approval or clinical deployment is performed.

The scientific question is whether a frozen routing policy
can reduce the number of units sent for clinician review
while keeping missed errors and false flags within separately
justified research bounds. Reviewer time and downstream
clinical effect require separate studies. See
PROTECTED_WORKLOAD_TRIAL.md for measured workload research.

## 1. Lock evaluator predictions and provider grouping

Use the existing protected audit plan and its independent
eligible-unit source roster, endpoint, primary reference roles,
protected random draw and optional disjoint discovery queue.

For each evaluator, use the existing evaluator qualification
freeze_predictions interface to commit one output for every
eligible unit. Screening categories are event, non_event and
abstain; the canonical receipt uses abstain for unavailable
output. This panel module preserves that meaning, so an
abstention cannot establish whether the evaluator actually ran.
A provider-family label is an external grouping hypothesis,
not proof of independence. Multiple evaluators from one
family can share a blind spot; even genuinely different
families can fail together on the same clinical case.

The evaluator inventory is a JSON array with evaluator_id,
provider_family_id, predictions, predictions_sha256 for each
member. Each predictions object is the complete canonical
qualification envelope. Evaluator IDs and version digests
must be unique. All outputs bind the same original independent
frame, scope and endpoint. The complete prediction matrix
must be committed independently before protected draw reveal
and access to reference labels. The software cannot establish
actual chronology from an integrity receipt.

## 2. Prespecify hypothetical routing policies

The panel specification contains panel_id,
panel_protocol_sha256, provider_grouping_basis_sha256 and
policies. Each policy must define:

- policy_id, mode, evaluator_ids;
- min_clear, min_clear_families, auto_flag_enabled;
- max_missed_event_bp, max_false_flag_bp,
  max_review_fraction_bp (each 0–10,000).

A mandatory review-all comparator always sends every unit
for physician review. The other modes are:

| Mode | Hypothetical clearance rule |
| --- | --- |
| review_all | Never automatically clear or flag |
| unanimous_clear_review | Every selected evaluator clears |
| any_flag_review | At least one clear, no event flags |
| threshold_review | Prespecified clear count, no event flags |
| family_quorum_review | Prespecified clear count and unanimously clearing provider families, no event flags |

Any explicit event verdict prevents automatic clearance.
For the unanimous policy, an abstention also prevents
clearance. The more permissive threshold/quorum/any-flag
policies may hypothetically clear when some evaluators
abstain. This is a deliberately assessable research
hypothesis, not a recommended clinical policy. A family
counts toward a clear-family quorum only when every selected
member of that family returns non_event. A distinct optional
auto-flag route is permitted only with unanimous event
verdicts. The review-all and any-flag modes prohibit it.
Every other pattern routes to physician review.

All thresholds are supplied by the research protocol;
there are no universal acceptable defaults. A missed event
is a reference event in an automatically cleared cell.
A false flag is a reference non-event in an automatically
flagged cell. These are unit-level rates over the full
eligible frame. The report also includes conditional risk
among matching patterns and the fraction of all reference
events in automatically cleared cases. Sending a case to
review is NOT assumed to repair an error.

    python -m caeval.oversight_panel_cli freeze --plan base.json --plan-sha256 BASE --evaluators evaluators.json --spec panel-spec.json --output panel.json

The plan locks the entire observed joint pattern partition,
including sparse cells. Every receipt must replay against
its independently retained digest. Do not select policies,
evaluator families, patterns or thresholds from protected
reference outcomes after lock.

## 3. Exact conditional finite-frame reference bounds

For every original probability stratum, partition its fixed
eligible units by the complete joint output vector. Let N_c
be the size of one nonempty joint cell and n_c the number
sampled by the protected draw. Conditional on n_c, the
sample within that cell is a uniform subset of size n_c.
This follows directly from uniform sampling without
replacement in the enclosing stratum: every subset of that
size has the same number of possible completions outside
the cell. Conditional on all cell counts, the same fact
holds simultaneously. No assumption of independent
evaluator errors is involved.

Let K_c be the unknown number of reference events in the
cell. Let k be observed determinate events and u unresolved
sample labels. The possible sample event count is k through
k+u. Invert exact hypergeometric tails using the existing
finite-population implementation:

    L = N_c - U(N_c, n_c, n_c-k, alpha_tail)
    H = U(N_c, n_c, k+u, alpha_tail)

where U is the existing one-sided exact upper confidence
count. For n_c=0, return [0,N_c], not zero events.
If a full-frame census has incomplete reference labels,
the resulting count range reflects those unknowns exactly.

With C frozen nonempty joint cells, allocate alpha/(2C)
to each tail. By conditional validity and the union bound,
the cell intervals cover simultaneously with probability
at least 1-alpha under the fixed-frame, valid draw and
accurate-reference assumptions. Conditioning on the cell
sample counts does not justify choosing the partition after
seeing reference outcomes. Missing sample references widen
the interval pathwise; no missing-at-random assumption is
made.

All quantities for the frozen policies are deterministic
functions of these same event counts, so conservative
ranges follow by summing disjoint cell count intervals.
For non-events use [N_c-H,N_c-L]. Conditional fractions
divide by the fixed matching-output population, or for
a fraction of all events use the subset and disjoint
complement event intervals. If total events can be zero,
report the undefined-denominator possibility explicitly.

This design may yield wide intervals for sparse cells;
that is an honest scientific limitation. Zero known events
in a small or unsampled pattern do not establish safety.

The discovery queue does NOT contribute to probability
inference. It contributes only known-label logical ranges
and contradiction detection. A cell where the confidence
interval and all-reviewed logical range conflict is
explicitly flagged and blocks favorable arithmetic status.
Do not quietly narrow an interval using a biased queue.

    python -m caeval.oversight_panel_cli analyze --plan base.json --plan-sha256 BASE --draw draw.json --draw-sha256 DRAW --evaluators evaluators.json --panel panel.json --panel-sha256 PANEL --reviews reviews.json --output panel-report.json

The reviews use the canonical protected audit reference
records; evaluator agreement never replaces the two
independent primary physicians and any necessary third
review. The report includes all independent-unit counts,
unanimously cleared missed events, unanimously flagged
non-events, unanimously abstained events, individual errors,
provider-family common-mode misses and pairwise error
overlap. The confidence interval is finite-frame research,
not an unconditional risk bound for future patients.
Use verify with the same inputs and report/report-sha256.

## 4. Paired policy differences and family dropout

    python -m caeval.oversight_panel_cli contrasts --plan base.json --plan-sha256 BASE --draw draw.json --draw-sha256 DRAW --evaluators evaluators.json --panel panel.json --panel-sha256 PANEL --reviews reviews.json --output contrasts.json

Every policy pair uses the same fixed cell reference
counts. For missed events, the right-minus-left
coefficient is the difference of the two auto-clear
indicators times K_c. For false flags it is the difference
of the two auto-flag indicators times (N_c-K_c).
For events routed to review it is the difference of the
two review indicators times K_c. Each contrast is a
linear sum over disjoint cells; compute extrema by the
sign of each coefficient. This preserves exact
cancellation when two policies agree, unlike subtraction
of separately constructed marginal intervals. It uses
the already simultaneous cell confidence region.
The same deterministic transformation is applied to
known-label logical ranges, preserving contradictions.

The report also contains the exact route transition
matrix, the difference in review fractions, and every
single-provider-family simulated dropout (replacement of
that family's inputs by abstain). A dropout does not
simulate altered model outputs, clinical references or
actual human behavior; only the deterministic routing
changes. It is not observed operational resilience.
The module reports hypothetical missed events and flags
lost under each dropout rather than assuming failover
is clinically harmless. Use verify-contrasts for replay.

Do not claim measured physician savings from numbers
of routed cases alone. In particular, reviewing fewer
cases may increase the difficulty and duration of the
remaining review, maintenance, escalation or incident
work. Measure actual labor in a separate locked trial.

## 5. External replication across independently locked cohorts

Select a policy using development evidence under a separate
documented process. Freeze the complete external member
roster and exact selected policy before revealing external
reference labels. This module cannot establish the actual
selection chronology or prevent a custodian from seeing
external results elsewhere.

The members JSON array contains one development and at
least two external cohorts. Each entry has cohort_id,
site_id, role (development/external), cohort_protocol_sha256,
linkage_protocol_sha256, plan, plan_sha256, evaluators,
panel, panel_sha256, links. The links roster has one
unit_id, source_sha256, patient_group_sha256, lineage_sha256,
content_sha256 per eligible unit. Use a governed common
keyed pseudonymization/linkage protocol for these opaque
commitments; raw identifiers or easily guessed unkeyed
hashes are not acceptable. The implementation rejects
exact declared within-cohort patient, content or lineage
duplicates and cross-cohort patient, lineage, content or
source overlap. Correctness of actual grouping, near
duplicates and absence of contamination still require
independent native dataset-integrity checks.

The replication specification has replication_id,
replication_protocol_sha256, selection_basis_sha256,
comparability_basis_sha256, shared_linkage_protocol_sha256,
selected_policy_id, family_alpha_bp and
require_distinct_external_sites (boolean).

All members must retain the exact selected policy
definition, evaluator identities, provider-family mapping,
grouping basis and endpoint ID. Scope may differ by cohort;
matching endpoint IDs alone do not prove clinical
comparability, protocol validity or transportability.
The external alpha allocations must sum to no more than
the frozen family alpha. Sampling seed commitments must
be distinct. No external cohort may be removed simply
because its results are unfavorable.

    python -m caeval.oversight_panel_replication_cli freeze --members members.json --spec replication-spec.json --output replication.json

The result inputs are a JSON array of cohort_id, draw,
draw_sha256 and reviews, with only external cohorts allowed.
A missing cohort is retained as not_submitted. A supplied
cohort result is recomputed from its actual frozen plan,
predictions, draw and review rows. The coordinator does not
trust a claimed favorable summary.

    python -m caeval.oversight_panel_replication_cli analyze --members members.json --plan replication.json --plan-sha256 REPLICATION --inputs external-results.json --output replication-report.json

All external cohorts must separately meet their arithmetic
criteria before the all-external arithmetic flag can be true.
This is not clinical approval. The descriptive fixed-roster
mixture uses the exact cohort populations, including missing
cohorts with full [0,N] count intervals. Report the worst
and best possible cohort rate ranges and possible
between-cohort spread. These are finite-roster arithmetic
bounds, not a random-effects meta-analysis or evidence about
an unseen hospital. Favorable pooled rates do not override
an unfavorable or missing cohort. Use verify to replay.

## 6. Required further validation

The actual clinical endpoint, case selection, unit independence,
source identity, evaluator execution, reference correctness,
blinding, selection chronology, provider grouping and site
comparability all require independent evidence. The software
does not authenticate actors, execute models or establish
these conditions from commitments. It does not address every
possible evaluator or provider failure, future model version,
or clinical workflow. The native assurance and governance
services retain all release and claim authority.

If external replication fails, publish the negative result.
Do not modify the policy to fit external outcomes and
continue describing those cohorts as untouched replication.
A changed policy requires a new locked protocol and genuinely
untouched evaluation cohorts. A changed target model or
application requires version-specific evidence and independent
review under the existing change-impact workflow.
