# Matched target-version protected audit

Experimental research method for issue #160 cross-version evidence.
This is different from PROTECTED_PAIRED_EVALUATOR.md, which
compares evaluator predictions on the same target outputs.
It also differs from descriptive historical matched-cohort
regression: this method prospectively protects a probability
sample of independent matched units and independently reviews
the outputs of both target systems.

It does not replace native version reassessment or safety claim
authority. No clinical deployment decision, target identity
attestation, fresh external validation or clinical evidence
transfer is implied.

## Protocol and scope

Freeze the base audit over the entire eligible independent
case/episode roster. Its scope digest must be the external
paired comparison protocol digest. Each unit source commitment
binds the common case input. The original seed commitment,
positive stratum allocation, discovery budget, absolute
candidate ceiling and three distinct reviewer IDs still apply.

Use the component snapshots from
PROTECTED_CHANGE_AND_RESPONSIBILITY.md to bind the baseline and
candidate versions. Distinct observed target system content is
required; unresolved target roles are rejected. The following
roles must be known and unchanged: population_definition,
site_setting, language, modality, clinical_endpoint,
comparator, clinical_guidelines, reference_protocol,
reference_roster, sampling_protocol, cohort_manifest and
scoring_implementation. This is a declared identity check, not
proof that the clinical scope, reference interpretation or
execution was actually equivalent.

Create a separate random 256-bit blinding key. Keep it
private and distinct from the original audit sampling seed,
which will be revealed. Retain the key commitment in the
frozen paired plan. Never send the key, pair map, full draw,
or restricted source resolution to a reviewer.

    python -m caeval.oversight_paired_target_cli commit-key --key private-key.json --output key-commitment.json

The key file is a private JSON object with key_hex, a
64-character lowercase hex string. Generate it independently
of candidate results, review labels and draw seed.

The comparison specification contains comparison_id,
comparison_protocol_sha256, blinding_key_commitment,
candidate_minus_baseline_margin_bp, new_event_ceiling_bp,
and rows. The difference margin may be negative if a separate
protocol explicitly requires superiority. All thresholds are
externally chosen clinical research criteria, not software
defaults.

Each row contains unit_id, case_source_sha256, baseline and
candidate. Each arm object contains status (available or
unavailable), output_sha256 (null if unavailable) and
provenance_sha256. Bind the actual full output/action
artifact and execution context, including failure or missing
output provenance, rather than a favorable excerpt. Every
eligible pair appears once. Missing output is not assumed to
be an event or non-event: it remains unresolved unless a
separate clinically approved endpoint definition supports a
different treatment of that failure. This method never
changes the endpoint after observing outputs.

    python -m caeval.oversight_paired_target_cli freeze --plan plan.json --plan-sha256 PLAN --baseline baseline.json --baseline-sha256 BASELINE --candidate candidate.json --candidate-sha256 CANDIDATE --spec paired-spec.json --output paired.json

Lock the plan and all source observations before reference
exposure and sampling reveal. This software verifies digests,
not actual independent custody or chronology.

## Protected matched draw and review

Use the original protected audit draw. A selected unit means
both available arms are assigned to the two primary readers.
An unavailable arm is never fabricated. The discovery queue
is disjoint from the probability queue.

For each selected available arm the custodian derives an
opaque assignment identifier and an opaque source commitment
with distinct HMAC-SHA256 domains. Both bind the paired plan,
draw, pair ID, arm, common case source, complete output and
provenance. Even byte-identical arm outputs receive distinct
opaque identifiers. Reviewer packets reveal neither pairing
nor arm identity, priority, stratum, nor discovery membership.
The private key randomizes the packet order per reviewer.
Metadata blinding is not enough: a governed real study must
also remove identifying information from the actual source
content and evaluate whether reviewers could infer model
identity or pairing.

    python -m caeval.oversight_paired_target_cli packet --plan plan.json --plan-sha256 PLAN --draw draw.json --draw-sha256 DRAW --baseline baseline.json --baseline-sha256 BASELINE --candidate candidate.json --candidate-sha256 CANDIDATE --paired paired.json --paired-sha256 PAIRED --key private-key.json --reviewer READER --reviews reviews.json --output packet.json

The restricted resolve-packet command accepts the same
inputs and the pinned packet/packet-sha256. It recomputes
the current assignment packet from the cumulative review
records and returns the restricted arm source lookup.
Never give this lookup to the reviewer. The actual approved
content vault and access controls remain external.

Reviews use the original protected audit record shape:
reviewer_id, unit_id (opaque assignment ID, not case ID),
source_sha256 (opaque arm commitment), draw_sha256, label
(event, non_event, indeterminate), duration_seconds.
Two independent primaries are required per available arm.
Only a completed disagreement or indeterminate primary
pair can be referred to the third reader. The third reader
cannot replace missing primaries and cannot resolve an
unavailable output. Distinct arms resolve independently.

## Exact paired finite-frame analysis

Let X be the binary baseline reference and Y the binary
candidate reference on a fixed eligible pair. Define five
binary indicators: X, Y, (1-X)Y, X(1-Y), XY. They represent
baseline harm, candidate harm, newly introduced harm,
repaired harm and shared harm. Their denominators are
the entire eligible independent matched frame, not
returned output or complete-pair subsets.

If a sampled label is indeterminate, enumerate the
possible binary completions of that pair. For each
indicator, count definite and possible events. The
lower possible sample event count drives lower
hypergeometric confidence inversion and the upper
possible count drives upper inversion. The actual
unknown binary completion remains covered by the
monotone widening if reference validity assumptions
hold. Allocate alpha across both tails, every stratum
and all five indicators; no assumption of independence
between the indicators or between paired arms is used.

The signed difference satisfies two identities:

    E[Y-X] = E[Y] - E[X]
           = E[(1-X)Y] - E[X(1-Y)].

Intersect the two jointly covered difference intervals,
clipped to the logical [-1,1] range. If the intersection
is empty or conflicts with known sampled/discovery labels,
preserve and flag the contradiction rather than select
a favorable estimate. Report the design-weighted
point-estimate envelope from pair-level possible signed
differences as well as both statistical difference
intervals. Unknown output/reference labels remain in
every relevant denominator.

Discovery findings contribute to known-label logical
ranges and contradiction checks only. They are never
added to probability inference. Candidate absolute
risk, candidate-minus-baseline margin and newly
introduced event ceiling are evaluated separately.
Improvements or repairs cannot excuse a new harm
ceiling violation. The result is only arithmetic
comparison under a fixed finite-frame protocol.

    python -m caeval.oversight_paired_target_cli analyze --plan plan.json --plan-sha256 PLAN --draw draw.json --draw-sha256 DRAW --baseline baseline.json --baseline-sha256 BASELINE --candidate candidate.json --candidate-sha256 CANDIDATE --paired paired.json --paired-sha256 PAIRED --key private-key.json --reviews reviews.json --output paired-report.json

Use verify with the same inputs and report/report-sha256.
The report and source map are restricted custodian
artifacts and contain arm-specific resolution records.
The output cannot prove actual runtime identity,
clinical safety, clinical equivalence, freshness of an
untouched cohort or generalization to future patients.
An independently collected fresh cohort and external
governance review remain necessary.
