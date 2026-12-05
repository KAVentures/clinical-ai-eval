# Protected target transport: independent finite-frame oracle

Refs #160 §§4, 8 and 13, Stage A integration acceptance.

This increment extends the existing canonical protected-audit and transport
sensitivity implementations through public API regression tests only. It
does not add an estimator, change the study protocol or transfer clinical
evidence to a target site.

## Reproduction

```bash
python -m pip install -e ".[dev]"
python -m pytest -q tests_unit/test_issue160_transport_vertex_oracle.py
```

The existing exact master-epic handoff workflow includes this test on
Python 3.9 and 3.12. Ordinary integration CI discovers it as well.

## Independent comparison

For each source stratum, enumerate all possible population event totals
and invert the exact hypergeometric CDF by integer binomial coefficients.
Compute the simultaneous two-direction bounds with the declared
per-stratum tail allocation. Unresolved references enter the pessimistic
upper bound but not the observed event count. Discovery labels never
enter the protected probability sample.

For a bounded mixture of target components, independently enumerate all
vertices of the intersection of the weight box and the fixed-sum
constraint. At most one coordinate is interior at a vertex. Evaluate
exact rational risk objectives at those vertices; compare the global
minima and maxima with the canonical greedy allocation. Verify both
returned witnesses are feasible vertices attaining the reported objective.
Do not enumerate or sample patient data.

The suite covers:

- Five distinct reference schedules (zero events, missing/disputed
  references, adjudication, biased discovery and census).
- Six explicit mixture patterns per schedule plus 24 seeded feasible
  mixtures per schedule, with up to six target components.
- Repeated source strata, fixed and uncertain weights, unknown source
  coverage, zero-weight components, asymmetric risk shifts and saturation
  at zero and one.
- Reference missingness and wider transport assumptions cannot narrow
  a census-based sensitivity interval.
- Full independent source and target interval accounting, unsupported
  mass, both witness allocations, interpretation and scope pins.
- Reordered inputs must reproduce identical sealed reports.
- Forged authority, mismatched source/target plans, invalid mixtures,
  duplicate components and unsupported strata with narrowed risk bounds
  must fail closed.

## Limits

These are synthetic small-frame arithmetic and contract regressions,
not an empirical estimate of clinical failure, coverage under arbitrary
sampling schemes, or proof of cross-site transportability. The oracle
does not prove evaluator independence or reference validity. Actual
target weights, shift allowances and target source applicability still
require independent study and governance. Clinical-validation,
decision-grade and deployment-authority flags must remain false.

Stage A is open. No source on main or the frozen #188 candidate is
modified. A GitHub workflow configuration is not a successful test run;
record observed outcomes for the exact new head separately.
