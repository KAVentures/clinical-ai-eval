# Independent finite-frame reference and paired-evaluator acceptance

Refs #160 §§3–5, 8 and 13, Stage A. This is a stacked regression
increment on the frozen #189 integration-tooling head, not a second
clinical evaluator, feature stack, safety-claim engine, or change to
the separately maintained physician study protocol.

## Reproduce

```bash
python -m pip install -e ".[dev]"
python -m pytest -q \
  tests_unit/test_issue160_reference_error_enumeration.py \
  tests_unit/test_issue160_paired_joint_cell_enumeration.py \
  tests_unit/test_issue160_small_frame_coverage_campaign.py
```

All inputs are fictional opaque source identities and constructed
reference outcomes. No medical case, clinical source, patient data,
real clinical review or external model is requested. The focused
workflow runs the three suites under Python 3.9 and 3.12 without
external credentials; ordinary PR CI also discovers them.

## 1. Reference-error sensitivity

Canonical source: [oversight_reference_sensitivity.py](../caeval/oversight_reference_sensitivity.py).
The public report is checked against an independent enumeration of
all compatible binary true labels of a protected sample. For each
stratum, false-negative and false-positive error caps are deterministic
counts of misclassified resolved reference labels. Unknown labels can
take either value. They are not estimated clinician error rates.

For fixed stratum population N, sample size n and hypothetical count K,
the lower-tail probability at observed count k is the exact sum of
binomial-coefficient products divided by the number of unordered
size-n samples. The test inverts this tail by enumerating every K,
using the strict probability cutoff, not the production binary search
or recurrence. The lower bound is independently obtained by inverting
the complementary upper tail.

The reference cap oracle enumerates each compatible truth vector
and takes the outer interval over all accepted latent counts.
The tipping-point oracle enumerates the Cartesian product of every
allowed false-negative allocation, selects the smallest total budget
that can exceed the frozen ceiling, maximizes the upper bound at that
budget, and checks deterministic tie-breaking and transition accounting.

Configured cases: 108 explicit sample/reference/ceiling combinations
and 48 seeded unequal-frame combinations, with eight cap scenarios per
combination plus the zero-error comparator and separate tipping report.
Additional adversarial tests cover discovery separation, missingness,
wider caps, invalid scenarios and mismatched or resealed receipts.

## 2. Joint evaluator comparison

Canonical sources:
[oversight_paired_evaluator.py](../caeval/oversight_paired_evaluator.py)
and [oversight_evaluator_qualification.py](../caeval/oversight_evaluator_qualification.py).

Both evaluator versions use the same frozen independent units and
protected sample. The nine joint screening cells (event, non-event,
abstain in each arm) remain explicit, including empty cells. The test
enumerates compatible indicator completions and exact accepted event
counts for each joint cell. A separate set-convolution oracle obtains
possible signed endpoint sums in the declared rectangular relaxation;
it does not subtract marginal confidence intervals or assume independent
evaluator errors. In a census, direct binary world enumeration provides
a separate check of sharp endpoint ranges.

Configured cases include 30 census/reference combinations, 72 seeded
unequal partial-sampling cases, 24 additional census comparisons of
both single-evaluator qualification reports against the joint report,
and explicit reversal, discovery, authority and bad-roster tests.
The qualification oracle keeps ratios with zero possible denominators
undefined and checks abstention burden and common denominators.

## 3. Exhaustive small-frame sampling campaign

For selected small finite populations, enumerate all unordered samples
within each stratum and all stratum event totals. Realize each sample
through the public freeze/draw API with its own seed commitment.
Seed search is a fixture construction technique only: discard search
frequencies and weight the pre-enumerated sample subsets equally.
It is not a clinical randomization procedure or a proof of random-stream
uniformity.

The reference campaign configures 936 public analyses over three
sampling schedules, including adversarial sample-dependent reference
misclassification and missingness under explicitly checked error caps.
The paired campaign configures 864 public analyses over three screening
patterns and two missingness conditions. It checks simultaneous coverage
of the true cell counts and inclusion of the actual signed endpoint
differences when all cell intervals cover. These are exact small-world
enumerations, not an estimate of empirical coverage in healthcare.

## 4. Limits and acceptance status

The tests use independent arithmetic against existing implementations;
they are not independent clinician assessment or formal proof of all
possible inputs. The validity of actual reference labels, sampling
frames, prespecified caps, endpoint definitions, source identity,
clinical relevance, and prospective governance remains separate.
No comparison promotes a model or authorizes a clinical decision,
deployment, source equivalence, Stage A exit or requirement closure.

The source code and test definitions must be distinguished from actual
execution receipts. A newly configured workflow is not evidence that
tests passed. The previous #189 CI and original #188 candidate remain
unchanged by this stacked branch.
