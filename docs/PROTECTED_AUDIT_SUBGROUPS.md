# Prespecified subgroup qualification diagnostics

This experimental module extends the protected physician audit to multiple
overlapping subgroup dimensions under one simultaneous confidence budget.
A frozen subgroup plan binds the same eligible frame, source commitments,
screening outputs, evaluator identity and endpoint as the original audit.

Use approved categorical codes, not personal names, raw demographics,
patient identifiers or free text. Subgroup data can itself be sensitive.
Keep the complete membership plan and report in the approved restricted
workspace. The module does not establish a legal basis for processing
demographics, verify source attributes, or impose a subgroup taxonomy.

## Settings

- subgroup_study_id: opaque identifier.
- dimensions: a list of dimension_id and levels objects. Every dimension
  must include an explicit unknown level and at least one other level.
- membership: one row for every eligible unit, containing unit_id,
  source_sha256 and membership, a map of every dimension to one declared level.
- minimum_sampled_units and minimum_resolved_units: positive prespecified
  reference coverage thresholds; minimum resolved must not exceed sampled.
- residual_ceiling_basis_points: approved finite-frame ceiling for the
  proportion of screening non-event outputs that are true reference events.

Group levels can overlap across dimensions, but the units within each
dimension are partitioned exactly once. Unknown membership is a level,
not excluded data. Empty levels remain visible. Explicit intersections
may be coded as additional dimensions before outcomes are observed.

## Statistical method

The protected audit is stratified by its original sampling design, not
necessarily by subgroup. For each design stratum, subgroup level and
screening category, the joint event indicator is known zero outside that
cell. Invert exact hypergeometric bounds for its count, treating unknown
sampled references as either events or non-events to obtain conservative
limits. The total error budget is divided among both directions and all
declared cells, including empty levels. Bonferroni does not require
independence between overlapping groups or their confidence events.
Group intervals are finite-frame only and may be wide when subgroup
representation is sparse.

The known subgroup and screening-output populations bound the count
intervals. Discovery reviews are not included in the sampling inference,
but inconsistencies with known discovery labels are reported. Group-level
sensitivity, specificity, missed-event rate, abstention and residual error
are reported when count intervals permit. A favorable arithmetic comparison
is blocked when the total group or its non-event screening subset lacks
the prespecified sampled and resolved counts, when the denominator is zero,
or when known labels conflict with confidence intervals. Minimum counts
are not clinical sufficiency criteria or proof of a narrow bound.

## Commands

    python -m caeval.oversight_subgroup_cli freeze --plan plan.json --plan-sha256 PLAN --predictions predictions.json --predictions-sha256 PRED --settings subgroup-settings.json --output subgroup-plan.json

    python -m caeval.oversight_subgroup_cli analyze --plan plan.json --plan-sha256 PLAN --predictions predictions.json --predictions-sha256 PRED --draw draw.json --draw-sha256 DRAW --subgroups subgroup-plan.json --subgroups-sha256 GROUPS --reviews reviews.json --output subgroup-report.json

    python -m caeval.oversight_subgroup_cli verify --plan plan.json --plan-sha256 PLAN --predictions predictions.json --predictions-sha256 PRED --draw draw.json --draw-sha256 DRAW --subgroups subgroup-plan.json --subgroups-sha256 GROUPS --reviews reviews.json --report subgroup-report.json --report-sha256 REPORT

Retain external digests and preregistration evidence. Do not select or
revise subgroups after seeing their results and apply the original nominal
confidence level. The family is bounded to 8 dimensions, 12 levels per
dimension, 32 total levels and 480 stratum/category/group cells. Larger
research families require separate prespecified multiplicity control.

No overall scalar fairness score, clinical qualification, automatic
deployment authority or transport guarantee is produced.
