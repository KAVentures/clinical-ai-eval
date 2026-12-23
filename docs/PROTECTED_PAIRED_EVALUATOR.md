# Paired evaluator version research

This experimental module extends the protected probability audit for issue
#160 sections 3, 4 and 8. Two evaluator versions must produce a complete
screening roster over the same frozen finite frame, endpoint and source
commitments. Freeze the baseline/candidate orientation and maximum excess
rate margins for all three endpoints before reference exposure. A digest
cannot independently prove timing or custodian behavior; retain the
comparison plan in a separately approved preregistration record.

The three endpoints are missed events (true event with non-event screening
output), false event flags (true non-event with event screening output),
and event abstention (true event with abstaining screening output).
All rates use the entire frozen eligible frame as denominator. These
are screening error definitions, not real clinical outcomes or automatic
policy decisions. Abstention may be clinically appropriate; its burden
is reported separately and must be interpreted within the approved
workflow. The prespecified margins are institution-defined, never universal
defaults. Zero is permitted; positive values permit a numerical excess
only within the supplied protocol and are not deployment thresholds.

For each of the nine baseline/candidate output pairs in every stratum,
bound the number of true events using exact hypergeometric confidence
inversion on its joint indicator. Allocate alpha/(18H) per direction,
pair and stratum. Unknown reference labels are propagated conservatively.
The full-frame output pair population is known and provides deterministic
constraints. The resulting simultaneous rectangular count intervals allow
paired candidate-minus-baseline error differences to cancel shared errors.
For example, if both evaluators return non-event on the same true event,
the shared missed event is reported but contributes zero to the difference.
A difference of zero does not establish safety.

The report includes the full-frame output transition counts, new and
repaired errors, shared errors, exact count intervals and arithmetic
margin comparisons. Discovery cases are kept outside the probability
intervals. Known discovery labels inconsistent with these intervals block
favorable arithmetic interpretation. All intervals are conditional on
valid sampling and accurate reference; there is no adjustment for
post-hoc selection of evaluator pairs or multiple separate comparisons.
The study protocol must prespecify multiplicity across comparisons.

## Offline commands

The settings file contains comparison_id and margin_basis_points, a map
with keys missed_event, false_event_flag and event_abstention, each a
nonnegative integer no greater than 10000. Both screening envelopes are
created with oversight_evaluator_cli freeze-predictions.

    python -m caeval.oversight_paired_cli freeze --plan plan.json --plan-sha256 PLAN --baseline baseline.json --baseline-sha256 BASE --candidate candidate.json --candidate-sha256 CAND --settings paired-settings.json --output comparison.json

    python -m caeval.oversight_paired_cli analyze --plan plan.json --plan-sha256 PLAN --baseline baseline.json --baseline-sha256 BASE --candidate candidate.json --candidate-sha256 CAND --draw draw.json --draw-sha256 DRAW --comparison comparison.json --comparison-sha256 COMP --reviews reviews.json --output paired-report.json

    python -m caeval.oversight_paired_cli verify --plan plan.json --plan-sha256 PLAN --baseline baseline.json --baseline-sha256 BASE --candidate candidate.json --candidate-sha256 CAND --draw draw.json --draw-sha256 DRAW --comparison comparison.json --comparison-sha256 COMP --reviews reviews.json --report paired-report.json --report-sha256 REPORT

Retain every digest independently. These documents are restricted research
operator material, not blinded reviewer packets. No clinical safety claim,
noninferiority decision, authority escalation or model ranking is produced.
A representative future patient population, causal clinical benefit,
external validation and approved real-world deployment require independent
studies and governance beyond this software.
