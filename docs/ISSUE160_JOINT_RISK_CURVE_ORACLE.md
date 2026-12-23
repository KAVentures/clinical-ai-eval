# Joint synthetic calibration and decision-curve acceptance

This test-only companion evaluates the existing risk probability and
fixed-threshold decision-curve modules on the same prospective synthetic
cohort. It verifies the complete public reports with an independent
enumeration of all small-cohort missing-data endpoint completions.

The model preserves shared unknown labels across candidate and
comparator, distinguishes missing rows from submitted all-null rows,
checks every calibration bin and threshold at exact boundary values,
and independently computes all arm-level and paired Brier and net-benefit
bounds. Sensitivity/specificity bounds are enumerated only over
completions with nonzero reference-class denominators. It also checks
always-act and never-act comparators, complete-case denominators,
input-order invariance, and cross-schema plan-commitment refusal.

The 120 seeded cases and explicit boundary fixtures are small
mathematical checks, not clinical encounters or independent evidence.
The reference labels and probability predictions are fictional.
All reports must remain non-decision-grade and not publication-safe.
Separate prospective clinical studies and review remain required.
