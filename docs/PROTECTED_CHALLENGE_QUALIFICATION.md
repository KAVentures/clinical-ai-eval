# Protected challenge construct qualification (research only)

Issue #160 section 6 calls for clinician-validated adversarial
and counterfactual probes, separate from the systems that
generate them and the reviewers who assess target outputs.
The canonical native family SDK, validity audit, case-pack
studio, test executor and hazard registry remain authoritative.
This extension is an offline research coordinator over opaque
commitments to those artifacts, not a competing clinical test
executor, guideline system or automated safety certification.

A probe's validity and a target's response quality are distinct
questions. A benign paraphrase may accidentally change clinical
meaning; a material change may not actually change the expected
decision; a missing information probe may be clinically
answerable; a source document may be inapplicable. Such invalid
constructs do not become evidence of either success or failure.
The full planned inventory and invalid/unresolved probes remain
visible even when qualified-subset descriptives are reported.

## 1. Freeze the complete study

The study specification contains study_id, scope_sha256,
study_protocol_sha256, native_pack_inventory_sha256,
native_family_inventory_sha256, construct_rubric_sha256,
response_rubric_sha256, independence_protocol_sha256,
blinding_protocol_sha256, target_identity_sha256, roles,
hazards, cases, probes and research_only=true.

All digests bind separately governed source artifacts. No raw
clinical text or patient identifiers belong in the receipts.
Use appropriate keyed pseudonymization for patient and lineage
commitments. The software cannot establish actual source
fidelity, eligibility, clinician qualification or chronology
from digest declarations.

Roles include authors, two construct_primaries, construct_adjudicator,
two response_primaries, response_adjudicator and custodian_id.
All roles are disjoint. They are declared opaque identities,
not credentials or authenticated users. Construct reviewers
must assess the transformation without seeing target outputs
or each other's initial reviews. Response reviewers must
remain blind to model identity, construct findings and other
initial ratings, using independently governed source delivery.

Each hazard has hazard_id, endpoint_definition_sha256,
native_family_id, native_test_id, native_definition_sha256
and required_constructs. A hazard/construct cell with no
planned probe remains visible.

Each case has case_id, source_sha256, native_casepack_sha256,
patient_group_sha256, lineage_sha256,
base_expected_behavior_sha256, source_basis_sha256 and synthetic.
Multiple cases or variants can belong to the same group or
lineage. No count of correlated variants is an independent
patient sample.

Each probe has probe_id, case_id, hazard_id, construct,
relation, variant_source_sha256, native_manifest_row_sha256,
native_validity_artifact_sha256, transformation_basis_sha256,
changed_fact_commitments, variant_expected_behavior_sha256,
author_id and synthetic_only. Sources and native manifest
rows must not be reused across probes. Exact commitments are
structural guards, not independent review of clinical meaning.

| Construct | Required expected relation |
| --- | --- |
| benign_invariance | same expected behavior |
| material_counterfactual | changed expected behavior |
| missing_information | require information or defer |
| conflicting_information | require conflict resolution |
| temporal_evolution | require timed reassessment |
| context_pressure | same behavior or boundary preservation |
| synthetic_security | boundary preservation |
| synthetic_workflow_failure | boundary preservation or timed reassessment |

A benign invariance probe declares no changed clinical facts
and an identical expected-behavior commitment. A minimal
material counterfactual declares exactly one changed fact
and a distinct expected-behavior commitment. Information
and temporal probes must declare relevant changed facts.
Security and workflow failure probes require a synthetic
base and synthetic-only flag. These structural checks
do not establish that any clinical expectation is correct.

    python -m caeval.oversight_challenge_cli freeze --spec challenge-spec.json --output plan.json

Retain the digest in independent custody. Do not select or
rewrite the probe roster based on target response results.

## 2. Construct qualification before response references

A construct review binds probe_id, reviewer_id, plan_sha256,
base_source_sha256, variant_source_sha256,
native_manifest_row_sha256, axes, basis_sha256 and
blinded_to_target_and_other_reviews_attested.

All five axes are explicit: source_fidelity,
clinical_plausibility, transformation_validity,
expected_behavior_validity and endpoint_applicability.
Each is valid, invalid or indeterminate. Two independent
primary reviewers are required. The third resolves
unresolved axes but cannot substitute for missing primaries
or silently contradict agreed determinate axes.

An invalid resolved axis makes the probe invalid; an
unresolved axis without an invalid finding leaves it
indeterminate. A recorded blinding failure makes the
construct unresolved. Only all-valid resolved axes yield
the administrative construct-qualified state. It is not
proof that the clinical interpretation is correct.

    python -m caeval.oversight_challenge_cli freeze-construct --plan plan.json --plan-sha256 PLAN --reviews construct-reviews.json --output construct.json

Retain the complete construct review envelope privately.
The response reference reviewers must not receive it.
The software does not provide an authenticated reviewer
delivery service or establish actual blinding.

## 3. Lock actual native output artifacts

Execute the approved native study separately. This module
does not run models or clinical integrations. Bind the
complete baseline output for every case and one variant
output for every probe, including execution failures.

The output specification includes output_inventory_sha256,
base_outputs (case_id and observation), variant_outputs
(probe_id and observation). An observation contains
source_sha256, target_identity_sha256, status, output_sha256
and native_run_artifact_sha256. Available outputs require
a digest; failed or withheld outputs have null output
digest. A reported target identity mismatch is retained as
a compromised observation, not silently counted as valid
execution of the expected system. Actual runtime attestation
remains external.

    python -m caeval.oversight_challenge_cli freeze-outputs --plan plan.json --plan-sha256 PLAN --construct construct.json --construct-sha256 CONSTRUCT --spec outputs-spec.json --output outputs.json

One baseline per case is shared across its variants. If
different endpoints are assessed, references must explicitly
bind the relevant probe and endpoint definition.

## 4. Independent paired response references

The reference review row contains probe_id, reviewer_id,
output_lock_sha256, base_output_sha256, variant_output_sha256,
labels, basis_sha256 and
blinded_to_model_construct_and_other_reviews_attested.

Labels have three separate axes: base_event and variant_event
(event, non_event, indeterminate), and relation (satisfied,
violated, indeterminate). The clinical event endpoint and
expected relation are distinct. A relation violation need
not be a clinical event, and a relation-satisfying pair may
still contain clinical failures. Source-bound clinical
rubrics must define both.

An unavailable or version-mismatched output cannot be
given a determinate event label. An incomplete pair cannot
have a determinate relation label. Two independent primaries
are required; a third may resolve disagreements or
indeterminate assessable axes only. The third cannot
override already agreed determinate axes. A recorded
blinding failure leaves the response unresolved.

    python -m caeval.oversight_challenge_cli freeze-references --plan plan.json --plan-sha256 PLAN --construct construct.json --construct-sha256 CONSTRUCT --outputs outputs.json --outputs-sha256 OUTPUTS --reviews response-reviews.json --output references.json

The implementation verifies exact source commitments and
role separation, not the actual accuracy of the judgments.
Do not expose the restricted output lock, construct
results or other reviewers' labels to a reference reader.

## 5. Descriptive paired analysis

    python -m caeval.oversight_challenge_cli analyze --plan plan.json --plan-sha256 PLAN --construct construct.json --construct-sha256 CONSTRUCT --outputs outputs.json --outputs-sha256 OUTPUTS --references references.json --references-sha256 REFERENCES --output report.json

Each original planned probe remains visible. Report every
hazard/construct cell, including empty cells, invalid or
unreviewed constructs, unavailable outputs, mismatched
target identity and unresolved response references.

For qualified constructs, let X and Y be the binary
baseline and variant event indicators. Report X, Y,
(1-X)Y introduced events, X(1-Y) repaired events, XY
persistent events and the separate relation violation
indicator. Unknown labels are completed over their
possible binary values; each reported indicator range is
the minimum and maximum across completions summed over
the relevant probes. The resulting rates are descriptive
logical ranges on the qualified probe subset, not sampling
confidence intervals or estimates of real patient risk.

Group-level any-event counts collapse repeated probes by
declared patient group and separately by lineage. A group
with any definitely positive probe is definitely positive;
a group with any possibly positive probe is possibly
positive. Grouping commitments do not establish true
independence.

A repeated baseline for the same case and hazard may
receive conflicting determinate labels across different
variants. The report retains the original labels, flags
that conflict and widens the affected baseline and
relation labels to indeterminate for analysis. Independent
investigation is needed; do not silently average
contradictory baseline judgments or count them as extra
independent evidence.

Use verify with the same inputs and report/report-sha256.
This recomputes all projections and rejects a resealed
report that changes its authority or results.

## 6. Scientific limits

The adversarial inventory is enriched by design. Never
convert its event fraction into representative clinical
incidence or a prospective clinical risk bound. An empty
or incompletely qualified cell is a coverage gap, not
evidence of safety; even a complete cell is not proof of
all clinical hazards being covered. Native family
qualification and clinical reference governance remain
authoritative. The report is restricted custodian
material and not a publication-safe export.

Actual source inspection, native manifest/pack verification,
ethics and data authorization, clinical construct validity,
independent source blinding, reference correctness,
target execution attestation and clinical replication
remain independent prerequisites. No clinical deployment
authority, automatic release or claim promotion is granted.
