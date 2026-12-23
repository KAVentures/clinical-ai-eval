# Declared-group routing and matched-arm diagnostics

Issue #160 §§2–3. The retained evaluator cohort already replays fixed
response rosters, independent references, exact evaluator artifacts
and locked routing candidates. This extension derives descriptive
group-level views from those same objects and calculation contracts.
It introduces no new clinician reference, scoring system or policy
selection.

## Estimand and denominators

The group identifier is declared in the original cohort design. It
can represent repeated variants or otherwise dependent observations.
It is not proof of an independent patient, encounter or cluster.
Within each target arm, every planned group is counted once, including
groups with unavailable responses and groups for which no response
plan was supplied. The group count is never substituted for a verified
independent sample size.

For each policy, domain and declared group, the endpoints are:

- At least one task with an adverse citation/coverage reference routed
  to no_review.
- At least one task with an adverse reference routed to defer.
- At least one task with a nonadverse reference routed to review.

These are routing events on citation and coverage labels, not clinical
injuries, patient outcomes, or proof of unnecessary clinician work.
A reviewed task is not assumed to be repaired. The combined domain
uses the union of coverage and source tasks, not the sum of group
event counts. Known route counts reconcile to the original task-level
policy report.

For each event the known-roster lower bound counts groups with an
established event and the upper bound also includes groups where an
unknown reference label could produce an event. Fractions use the
entire planned declared-group denominator, not only complete groups.
A zero denominator yields a null fraction. A group can have an
unknown response roster despite an established event on another
known response in that group.

For missing response plans, the all-planned-group outer bound permits
an additional event in either arm or policy, but cannot remove an
already established event. This is intentionally conservative; not all
outer states need be attainable for a particular policy. It avoids
fabricating a denominator or assuming the missing response was safe.
The known-roster range and all-planned outer range remain separate.

## Paired logical bounds

For two policies on the same known task, an unknown reference label
is completed once. For an event, use the two-bit indicator

    bit 0 = event under first policy
    bit 1 = event under second policy

The possible group states are initially {0}. For each task, construct
the set of its possible two-bit indicators, then OR-convolve this set
with the prior attainable group states. A known reference has exactly
one task indicator. An unknown reference has both the adverse and
nonadverse completions, shared across the two policy decisions.

The attainable group-state set has at most four elements. Therefore
this algorithm avoids enumerating all binary reference completions,
even for many tasks. For each group, the contrast is second event
indicator minus first event indicator; take its minimum and maximum
over the attainable states. Add the group-level minima and maxima
over the fixed group roster. These are sharp logical bounds under
unrestricted completion of the known task labels. They are not
statistical intervals and do not account for biological or clinical
constraints on possible reference combinations.

For the matched target-arm contrast, the two arms describe different
response texts and potentially different task rosters. A shared
declared group does not make the reference labels the same. The
algorithm combines the separate arm-specific event possibility sets,
with exact matching of group and planned response counts. It does
not cancel unknown labels across target arms. No arm or policy is
selected or ranked.

## Offline use

Run the existing module:

    python -m caeval.citation_evaluator_cohort_retained_cli

The group-report command accepts the exact inputs of the retained
report command plus --base-report and --base-report-pin. Group-verify
also requires the resulting --receipt and --receipt-pin. The original
retained report must independently replay before any group metrics
are derived.

The protected-group-report and protected-group-verify commands use
the same input contracts as protected-report and protected-verify
plus the pinned original protected report. Qualification and external
partitions remain separate; no development artifacts are consumed.
The original declared separation audit remains visible, including
its diagnostic-only status where the metadata checks fail.

All outputs are restricted research metadata. No raw case/source
text or raw evaluator output is projected. Existing private file
and exclusive publication controls apply.

## Validation boundary

Synthetic tests cover exact shared-label completion, independent
arm-specific labels, repeated tasks in one group, missing task
rosters, original route count parity, matched group denominators,
protected split handling, tampered reports and CLI replay.

The exact committed OR-state kernel was copied into a local Python
harness with minimal validation/enum shims. It matched an independent
enumeration oracle in 67,863 exhaustive task-roster scenarios of up to
four tasks, for all three endpoints, and 225 OR-state set combinations.
This verifies that isolated kernel, not execution of the full module
or committed pytest integration suite.

Local GitHub checkout still fails DNS resolution. At the previous
branch head, capabilities, fixtures, wheel and smoke jobs passed;
the three Python test jobs were subsequently cancelled as the branch
advanced. Full integration CI on the latest head remains required.

Neither group arithmetic nor artifact replay establishes clinical
validation, independent observations, patient risk, a qualified
evaluator, actual clinician workload or deployment authorization.
