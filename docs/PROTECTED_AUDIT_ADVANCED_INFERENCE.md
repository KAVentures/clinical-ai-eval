# Protected audit: advanced finite-frame inference (experimental)

This is the next standalone research slice of issue #160 sections 3–5 and
8. It extends the existing protected probability audit in PR #162. It
does not modify the scientific claim engine, the hospital deployment
authority, the physician validation study protocol, or the integration
PR #161. Read PROTECTED_PHYSICIAN_AUDIT.md and
PROTECTED_AUDIT_RESEARCH.md first.

The core plan fixes an eligible finite population, independent-unit
references, sampling strata, review roster, endpoint, ceiling and random
seed commitment. Every numerical result below remains conditional on
external clinical eligibility, source integrity, reference accuracy (unless
explicitly varied), and independently governed chronology. A SHA-256
digest binds a document; it cannot establish authorship, clinical truth,
reviewer independence, or whether the document was created before
reference exposure. Use approved independent custody and access controls.

## 1. Prespecified nested interim looks

A sequential plan accepts a JSON array with one to twenty looks.
Each look has alpha_basis_points and strata. Each stratum entry has
stratum_id and sample_size. For example, if the original protected
sample allocates 40 units in A and 20 in B:

    [
      {"alpha_basis_points":100,"strata":[
        {"stratum_id":"A","sample_size":10},
        {"stratum_id":"B","sample_size":5}]},
      {"alpha_basis_points":150,"strata":[
        {"stratum_id":"A","sample_size":20},
        {"stratum_id":"B","sample_size":10}]},
      {"alpha_basis_points":250,"strata":[
        {"stratum_id":"A","sample_size":40},
        {"stratum_id":"B","sample_size":20}]}
    ]

Every stratum is represented at every look, allocation never decreases,
and each subsequent look increases total sample size. The final look
must equal the original plan. The sum of look error probabilities must
not exceed the original plan's alpha. Freeze this before seed reveal or
reference exposure. This is a fixed schedule, not optional redesign.

Use a separately retained original plan digest and sequential digest.
Generate the custodian-only schedule from the original verified draw.
It reconstructs the exact original per-stratum pseudorandom order and
takes nested prefixes; it does not draw new independent samples. The
full schedule, base plan and seed must not go to blinded reviewers.
Send only current interim packets and separately approved blinded
source material.

Each snapshot contains look and reviews. Reviews are cumulative
immutable submitted records using the original review schema, bound
to the maximum draw. Only units in that look's protected prefix are
eligible, with no discovery records. Previous rows cannot disappear or
change; missing reviews may arrive later. The same canonical two-primary
and third-review eligibility rules apply. This software does not prove
that a snapshot actually existed at a particular time. Do not use the
full-draw reviewer packet during a sequential study.

    python -m caeval.oversight_advanced_cli freeze-sequential --plan plan.json --plan-sha256 PLAN --looks looks.json --output sequential.json

    python -m caeval.oversight_advanced_cli schedule --plan plan.json --plan-sha256 PLAN --draw draw.json --draw-sha256 DRAW --sequential sequential.json --sequential-sha256 SEQ --output schedule.json

    python -m caeval.oversight_advanced_cli interim-packet --plan plan.json --plan-sha256 PLAN --draw draw.json --draw-sha256 DRAW --sequential sequential.json --sequential-sha256 SEQ --schedule schedule.json --schedule-sha256 SCHEDULE --look 1 --reviewer READER --reviews cumulative-reviews.json --output packet.json

    python -m caeval.oversight_advanced_cli analyze-sequential --plan plan.json --plan-sha256 PLAN --draw draw.json --draw-sha256 DRAW --sequential sequential.json --sequential-sha256 SEQ --schedule schedule.json --schedule-sha256 SCHEDULE --snapshots snapshots.json --output sequential-report.json

Use verify-sequential with the same input arguments, report and
report-sha256 in place of output. Partial contiguous snapshots are
supported, and are explicitly marked interim.

### Coverage argument

Each fixed prefix of a uniform permutation is a simple random sample
without replacement. For every planned look and stratum, the exact
one-sided hypergeometric inversion controls the noncoverage probability
at the corresponding allocated alpha divided by the number of strata.
Replacing an unknown sampled label by an event only widens the upper
bound. A union bound over the prespecified looks controls the probability
that any of them misses the true finite-frame count. No independence
between looks is required. The minimum of simultaneous upper bounds
is valid on the joint coverage event; later less favorable bounds remain
visible. A contradiction with known events is flagged.

This is not an unlimited anytime-valid confidence sequence, a proof of
low clinical risk, a stop rule for live care, or an authorization to skip
the original final study. Separate independent research decisions must
address predeclared early termination, data-dependent missingness,
operational safety and ethics. Do not regenerate the schedule or use
additional unregistered interim analyses to select a favorable result.

## 2. Model-assisted estimation

The assisted specification has the following fields:

- auxiliary_sha256: digest of the independently frozen auxiliary
  prediction method, exact model/configuration and output semantics.
- rows: exactly one source-bound row for every eligible unit, containing
  unit_id, source_sha256 and score_bp (0–10,000 or null).
- band_boundaries_bp: sorted distinct integers from 1 to 10,000; no more
  than eight boundaries. Missing proxy scores form their own band.
- missing_fallback_bp: prospectively specified fallback auxiliary score.
- direct_alpha_bp, difference_alpha_bp, poststratified_alpha_bp:
  positive error allocations whose sum is within the original base alpha.

The score is an auxiliary value, not clinically validated risk. Keep the
complete roster, including failed inference, missing scores and apparently
safe low-priority cases. Lock all scores and bands before reference labels.
A complete sample-independent roster is essential; do not fit residual
coefficients or score bands on the same qualification labels.

    python -m caeval.oversight_advanced_cli freeze-assisted --plan plan.json --plan-sha256 PLAN --spec assisted-spec.json --output assisted.json

    python -m caeval.oversight_advanced_cli analyze-assisted --plan plan.json --plan-sha256 PLAN --draw draw.json --draw-sha256 DRAW --protocol assisted.json --protocol-sha256 ASSISTED --reviews reviews.json --output assisted-report.json

Use verify-assisted with the same inputs and the report and report-sha256.

### Direct, difference and poststratified estimates

In stratum h with N_h units and a protected sample of n_h, define
q_i as the fixed auxiliary score on [0,1] and y_i as the binary
reference. The direct estimator is the stratum sample mean of y_i.
The difference estimator is

    full_frame_mean(q) + protected_sample_mean(y - q).

Since the sample is uniform, the sample residual mean has expectation
equal to the full-frame residual mean, so the difference estimator
is design-unbiased with complete accurate references even if the proxy
is badly calibrated. Weight each stratum by its full eligible population.
Do not clip the point estimate into [0,1]; a clipped estimator would
no longer have the stated unbiasedness property in general.

The reported residual confidence interval uses a deliberately conservative
distribution-free finite-population variance bound and Chebyshev.
For a stratum with N > 1 and 1 <= n < N:

    Var(sample residual mean) <= (N-n) R^2 / (4 n (N-1)),

where R = 1 + max(q_i) - min(q_i) bounds the possible residual range.
This follows from the SRSWOR variance formula and Popoviciu's inequality.
The two-sided radius is the square root of that variance bound divided
by allocated alpha, rounded outward on a rational grid. A census has
radius zero. A residual-based interval can be wider than a direct
exact interval; the software makes no asserted efficiency gain.

The conditional poststratified interval uses the fixed auxiliary bands
within original sampling strata. Given the realized sample count in a
cell, the sample inside that cell is uniform. Exact two-sided
hypergeometric confidence intervals, simultaneous across all frozen
nonempty cells, are valid conditional on these counts and hence
unconditionally. Cells with zero sampled units retain [0,N_cell].
A conditional poststratified point estimate is withheld if any cell
is unsampled or has unresolved labels.

Separate error allocations control the joint coverage event for the direct
exact, residual Chebyshev and conditional poststratified intervals. Their
intersection may narrow the outer interval, but is suppressed when
inconsistent. Unknown sampled labels are propagated through the point
estimate and both confidence directions. Discovery labels never
enter the probability estimator; their known outcomes may expose a
contradiction. Report all methods, widths and conflicts.

No independent evidence of better review efficiency, proxy calibration,
external validation or hospital readiness follows from these calculations.

## 3. Reference error sensitivity and tipping point

A reference-error specification is an array of scenario objects with
scenario_id, assumption_sha256, and strata. Every source stratum must
appear once; each row contains stratum_id, false_negative_cap,
false_positive_cap. These integer caps are maximum counts of
misclassified resolved sample references, not probabilities or estimates.

If k sampled labels say event, u are unresolved and n-k-u say
non-event, the assumed latent sample event count lies between
k - min(k, false_positive_cap) and
k + u + min(n-k-u, false_negative_cap). Widen the ordinary exact interval
by inverting the lower and upper possible true counts. Use the same
latent true-count confidence event for all error-cap scenarios; a
coverage guarantee requires the stipulated caps to actually hold,
not merely to have been entered in software.

    python -m caeval.oversight_advanced_cli freeze-reference --plan plan.json --plan-sha256 PLAN --spec error-scenarios.json --output reference-protocol.json

    python -m caeval.oversight_advanced_cli analyze-reference --plan plan.json --plan-sha256 PLAN --draw draw.json --draw-sha256 DRAW --protocol reference-protocol.json --protocol-sha256 REFERENCE --reviews reviews.json --output reference-report.json

Use verify-reference for replay. A scenario allowing arbitrary errors
correctly yields [0,1]; this module does not estimate physician
misclassification rates or establish the validity of any error cap.

The reference-tipping command separately computes a bounded exact
dynamic programme over possible false-negative counts. For every total
error budget it finds the allocation over strata that maximizes the
original one-sided bound. It returns the smallest total count for which
the frozen ceiling could be exceeded and a witness allocation. Zero
means the original zero-error bound already exceeds the ceiling.
The calculation is retrospective assumption sensitivity, not a new
prespecified hypothesis test or evidence of actual reference errors.

    python -m caeval.oversight_advanced_cli reference-tipping --plan plan.json --plan-sha256 PLAN --draw draw.json --draw-sha256 DRAW --reviews reviews.json --output tipping.json

## 4. Target transport sensitivity

The target specification contains target_scope_sha256,
target_frame_sha256, scenario_id, mixture_provenance_sha256 and components.
Each component contains component_id, source_stratum_id (or null),
min_weight_bp, max_weight_bp, max_decrease_bp, max_increase_bp and
assumption_sha256.

Weights must admit a complete mixture summing to 10,000 basis points.
For a mapped target component, widen the source stratum interval by
the prespecified absolute risk decrease/increase allowances, intersecting
with [0,1]. An unsupported component uses source_stratum_id=null
and both shift allowances 10,000. It always retains [0,1].
Never renormalize away unsupported mass.

The minimum and maximum feasible target rates are exact linear
optimizations over bounded weights summing to one. Starting at the
lower weight bounds, allocate remaining weight greedily to the
smallest or largest risk coefficient. An exchange argument proves
optimality. Report exact witness weights, the possible unsupported
target mass, source conflicts and every change assumption.

    python -m caeval.oversight_advanced_cli freeze-transport --plan plan.json --plan-sha256 PLAN --spec target-mixture.json --output transport-protocol.json

    python -m caeval.oversight_advanced_cli analyze-transport --plan plan.json --plan-sha256 PLAN --draw draw.json --draw-sha256 DRAW --protocol transport-protocol.json --protocol-sha256 TRANSPORT --reviews reviews.json --output transport-report.json

Use verify-transport for replay. This only projects a hypothetical
target interval under supplied transport assumptions. It does not
establish actual target weights, within-stratum invariance, clinical
equivalence, or independent target validation. The source ceiling is
shown for sensitivity interpretation only, not imported as a target
clinical threshold.

## 5. Joint multi-endpoint inference family

The family coordinator freezes a complete list of member IDs, intended
research purpose digest, familywise alpha budget and method-specific
locked plan identities. It recomputes each member from its source draw
and reviews instead of trusting a displayed report or a vendor claim.

Family specification fields: family_id, purpose_sha256,
family_alpha_basis_points and member_ids. Members is an array with
member_id, method (fixed, sequential, model_assisted), plan, plan_sha256,
protocol and protocol_sha256. Fixed members set both protocol fields to
null. Advanced members use their previously frozen protocol envelope.
Total actual allocated member alphas cannot exceed the family budget.
Duplicate analysis identities are rejected; reusing the same cohort
across distinct endpoints is allowed, but never counted as independent
replication or pooled patient denominators.

Inputs contain exactly one entry per frozen member with member_id,
status (not_started or available), draw, draw_sha256, reviews, schedule,
schedule_sha256 and snapshots. Explicit not_started members must have
all evidence fields null. An available fixed or model-assisted member
provides the draw and reviews, with schedule and snapshots null.
An available sequential member provides draw, schedule and cumulative
snapshots with reviews null. No omitted slots, hidden results or
unregistered additional method are permitted by this coordinator.

    python -m caeval.oversight_family_cli freeze --spec family-spec.json --members members.json --output family.json

    python -m caeval.oversight_family_cli analyze --family family.json --family-sha256 FAMILY --members members.json --inputs inputs.json --output family-report.json

    python -m caeval.oversight_family_cli verify --family family.json --family-sha256 FAMILY --members members.json --inputs inputs.json --report family-report.json --report-sha256 REPORT

Familywise coverage follows from the union bound if each analysis
has its stated marginal coverage and all choices are frozen in advance.
No independence between endpoints is necessary. A family-level
arithmetic statement is blocked by any unavailable, inconclusive,
interim or conflicting member. Different endpoint ceilings are not
averaged, and no clinical, governance or deployment claim is made.

The separate reference and transport sensitivity analyses above
are not silently added to this family; combining additional endpoints
or procedures requires prospective joint multiplicity control.

## 6. Entirely synthetic end-to-end rehearsal

A runnable acceptance fixture exercises fixed, sequential and
model-assisted family members, reference sensitivity, tipping points,
transport sensitivity, exact receipt replay and failure flags. It is
not a real clinical study, not actual physician work and not a
simulation validating clinical risk thresholds.

Example config.json:

    {"preset":"shared_blind_spot","population":24,
     "fixture_seed":"2727272727272727272727272727272727272727272727272727272727272727"}

Other presets are ordinary, unresolved and census. Population is
12–120 synthetic units. The seed is a fixed fixture identifier,
not independent clinical randomization entropy. The shared-blind-spot
fixture forces synthetic events among low-priority cases, and the
unresolved fixture produces incomplete primary reviews. The census
fixture makes exact finite-frame comparisons testable.

    python -m caeval.oversight_advanced_rehearsal_cli run --config config.json --output synthetic-rehearsal.json

    python -m caeval.oversight_advanced_rehearsal_cli verify --rehearsal synthetic-rehearsal.json --rehearsal-sha256 REHEARSAL

    python -m caeval.oversight_advanced_rehearsal_cli summary --rehearsal synthetic-rehearsal.json --rehearsal-sha256 REHEARSAL --output synthetic-summary.json

The bundle includes the full synthetic fixture, all actual source
receipts and all recomputed reports. Statistical coverage observations
are not required to pass every individual draw: legitimate undercoverage
can occur at the declared confidence level. Software invariants, such as
disjoint audit/discovery membership, retention of unsupported target
mass, and denial of clinical deployment authority, must hold.
The output remains synthetic_data_only and decision_grade=false.

## Integration and validation boundary

The modules deliberately remain standalone and do not modify native
browser routes, institutional RBAC, existing storage, clinical claim
authority, or a separately locked physician research protocol. Real
integration requires governed chronology, independently qualified
reference reviewers, data access and retention, source verification,
approved comparator and endpoint definitions, native reviewer inbox
integration, institutional evidence review, and full CI on the consolidated
baseline. These research methods cannot authorize deployment or carry
forward a clinical claim from one model or population to another.
