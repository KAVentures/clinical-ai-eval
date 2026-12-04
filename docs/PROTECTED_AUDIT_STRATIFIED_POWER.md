# Exact protected audit design power

The finite-frame probability audit uses a one-sided upper event-count
bound in each design stratum and sums the bounds with a Bonferroni error
allocation. This planner evaluates the probability that the sum falls
at or below the prespecified count ceiling for explicit hypothetical
true event counts. It complements zero-event sample size planning.

Each scenario must specify one fixed integer true event count and one
maximum number of unknown reference labels in every frozen stratum.
Unknown labels are treated as events; the worst-case placement hides
non-events first. For each realized sample event count k and missing
budget m, the worst-case count is min(n,k+m). The scenario therefore
yields the exact probability of a favorable clean arithmetic comparison
and the exact probability of a favorable comparison under that worst
case. It is not a probabilistic missingness model or a guarantee about
the real clinical population.

The calculation enumerates hypergeometric probability weights for each
stratum with integer recurrence and convolves the distributions of upper
counts under independent stratum draws. Only partial counts no greater
than the nonnegative ceiling are retained. The final probabilities are
exact rational numbers; hexadecimal numerator and denominator fields
avoid loss of precision or decimal serialization limits. The approximate
floating value is informational.

An explicit scenario in which the true count exceeds the ceiling has
a false favorable comparison probability no greater than the nominal
alpha under the stated assumptions. The implementation verifies that
invariant rather than silently accepting a larger result. The planner
does not optimize over every possible risk distribution, extrapolate
to a future population or establish clinical noninferiority.

Example scenario file:

    [
      {
        "scenario_id": "low-risk-complete",
        "strata": [
          {"stratum_id": "a", "true_events": 2, "maximum_unknown_labels": 0},
          {"stratum_id": "b", "true_events": 4, "maximum_unknown_labels": 0}
        ]
      },
      {
        "scenario_id": "low-risk-missing",
        "strata": [
          {"stratum_id": "a", "true_events": 2, "maximum_unknown_labels": 1},
          {"stratum_id": "b", "true_events": 4, "maximum_unknown_labels": 2}
        ]
      }
    ]

Commands bind scenarios to an existing protected audit plan:

    python -m caeval.oversight_stratified_power_cli evaluate --plan plan.json --plan-sha256 PLAN --scenarios scenarios.json --output power.json

    python -m caeval.oversight_stratified_power_cli verify --plan plan.json --plan-sha256 PLAN --scenarios scenarios.json --report power.json --report-sha256 REPORT

Retain scenarios and output digests independently before outcome
exposure. These are design simulations based on hypothetical event
counts, not observed clinician references. Resource limits explicitly
reject unbounded support or convolution rather than substitute an
unvalidated approximation. The module does not permit clinical
deployment, choose an acceptable risk ceiling or claim that a study
has been validated.
