# Unequal-cluster workload trial public-report regression

This synthetic acceptance increment exercises the actual protected
workload allocation, measurement, reference resolution and inference
public reports. It does not establish a clinical effect, a real workload
reduction, source authenticity, randomization implementation or authority.

The five-cluster, eight-unit fixture has unequal cluster sizes and two
blocks of different sizes and allocation fractions. Three caps and
42 observed-data configurations include complete, entirely missing and
mixed labor/reference observations, crossover, unavailable policy outputs,
unblinded references, missing primary review and adjudication states.
The original assignment is preserved even if the actual policy differs.

An independent model reconstructs the raw cluster accounting, labor
components and shared overhead, unit-weighted descriptive counts and
cluster-weighted primary estimand. It enumerates missing-data and
counterfactual endpoints to check deterministic potential-outcome
ranges. It independently computes the conservative variance formula,
checks exact outward square-root rounding and enumerates all six
block-respecting assignments for the complete exploratory sharp-null
test. Incomplete outcomes must not produce that exact p-value.

The full canonical report is replayed with reordered input records.
Incorrect source/output/assignment commitments, incomplete rosters,
duplicate reviewers, unauthorized third review and resealed false
clinical claims are challenged separately.

The existing software is unchanged; this is a test-only companion
on #189. Representative real-world studies, valid blinded clinical
references, actual workload measurement, noninterference, governance
and approved deployment remain separate.

Run with:

    python -m pytest -q tests_unit/test_issue160_unequal_workload_oracle.py
