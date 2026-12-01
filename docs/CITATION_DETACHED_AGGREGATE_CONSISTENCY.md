# Detached aggregate consistency, native exact revision and history checks

Refs #160 §§2, 4, 8, 13. These metadata-only research adapters extend
the native detached reference sensitivity report. They do not define
a clinical scoring system, modify a clinician reference, or replace
full scientific replay against the original locked artifacts.

## Disclosed sensitivity structure

A retained sensitivity receipt carries complete aggregate old/new
reference margins and conditioned outcome margins, with optional
summed response-level bounds. The structure verifier checks exact
field rosters, independent pins, scope and authority flags. It
recomputes the original marginal-only bounds, conditioned evaluator
and policy strata, exact disjoint arm arithmetic, and the disclosed
necessary interval intersection. Unknown rosters remain separate.
The optional response-level input margins are not themselves disclosed
in the receipt; only necessary consistency of that projection can be
checked. A forged yet arithmetically consistent receipt may therefore
still pass structural inspection. Retain independent pins and use
native replay for original evidence verification.

```sh
python -m caeval.citation_retained_detached_joint_diagnostic_cli inspect-structure \
  --sensitivity "$SENSITIVITY" --sensitivity-pin "$SENSITIVITY_PIN" \
  --previous-index-pin "$OLD_INDEX_PIN" --current-index-pin "$NEW_INDEX_PIN" \
  --out "$PRIVATE_STRUCTURE"
```

The optional index pins must be provided together. Use
`verify-structure` with `--receipt` and `--receipt-pin` to reproduce
the inspection. This does not open either export directory.

## Integer joint aggregate diagnostics

For fixed old and new labels, a 3-by-3 nonnegative integer
transportation matrix must match the disclosed row and column sums.
Each cell has a lower and upper count from the prior sensitivity
report. Each named transition event also has a scalar lower and
upper bound. Individual interval overlap alone is insufficient to
show that one matrix satisfies all such constraints.

The solver first intersects the supplied ranges with independently
recomputed native marginal ranges. Necessary interval propagation
uses every row, column and event sum. It subtracts cell lower
bounds from supply and demand and constructs a residual capacitated
bipartite network. Unit costs on event edges permit exact integer
minimum and maximum event counts over the cell-bounded transportation
polytope. Bellman-Ford shortest residual augmentations are bounded;
a detected infeasible box refuses the diagnostic.

The flow extrema are exact for the cell box, not simultaneously
all event inequalities. Event intervals are intersected as necessary
conditions. An optional small-case exhaustive matrix search enforces
the whole disclosed aggregate constraint set. Every recursion and
attempted candidate consumes a deterministic node budget. Completion
returns the number of feasible aggregate matrices and exact scalar
extrema; exhaustion discards partial extrema and reports only
necessary flow outer ranges. An operator can explicitly request
bounds-only diagnostics by setting either enumeration budget to zero.

```sh
python -m caeval.citation_retained_detached_joint_diagnostic_cli freeze-spec \
  --enumeration-nodes-per-view 10000 --total-enumeration-nodes 40000 \
  --out "$PRIVATE_SPEC"

python -m caeval.citation_retained_detached_joint_diagnostic_cli diagnose \
  --sensitivity "$SENSITIVITY" --sensitivity-pin "$SENSITIVITY_PIN" \
  --spec "$PRIVATE_SPEC" --spec-pin "$INDEPENDENT_SPEC_PIN" \
  --out "$PRIVATE_DIAGNOSTIC"
```

Each disjoint arm is solved first and its necessary ranges summed.
The overall domain is constrained by that sum. Even successful
separate arm and overall searches do not establish that one choice
of arm matrices jointly satisfies every overall constraint. Nor do
these aggregate matrices jointly assign individual evaluator and
policy outcomes, because their strata overlap. The report explicitly
keeps those stronger claims false. Use `verify-diagnostic` to replay
the exact same sensitivity input and computational specification.

## Native exact matrix comparison

When an original native study change receipt is available, check
its disclosed exact matrices against the detached sensitivity
ranges. Supply the two independently pinned detached index headers,
the pinned sensitivity report and native change receipt. The
adapter binds the native study-result and original-report digests
to the respective index headers and the common frozen lock.
It independently recomputes disclosed exact transition matrices,
their fixed outcome strata and arm sums and tests range membership.
It does not replay the native change from original clinical inputs
or recompute its child and group projections.

```sh
python -m caeval.citation_retained_detached_native_revision_comparison_cli inspect \
  --previous-index "$OLD_INDEX" --previous-index-pin "$OLD_INDEX_PIN" \
  --current-index "$NEW_INDEX" --current-index-pin "$NEW_INDEX_PIN" \
  --sensitivity "$SENSITIVITY" --sensitivity-pin "$SENSITIVITY_PIN" \
  --native-change "$CHANGE" --native-change-pin "$CHANGE_PIN" \
  --out "$PRIVATE_EXACT_CHECK"
```

Use `verify` with the same four inputs and independently pinned
comparison receipt. An exact native count outside a necessary
detached range is a consistency failure requiring investigation.
It is not a reason to silently replace a reference or widen an
interval after the fact. Matching counts do not establish clinical
truth or actual provider execution.

## Cross-artifact historical comparison

For an independently pinned history with N snapshots, supply exactly
N-1 independently pinned sensitivity receipts in the same declared
order. Each native pair commitment must match the relevant history
checkpoint. Each recurring index or reference attachment must preserve
all disclosed side-specific reference margins, evaluator identities,
fixed prediction strata and policy route strata. Revisited ordered
pairs must retain the same sensitivity receipt. A changed clinical
reference is not assumed to be a correction.

```sh
python -m caeval.citation_retained_detached_sensitivity_history_cli inspect \
  --history "$HISTORY" --history-pin "$HISTORY_PIN" \
  --sensitivity "$FIRST_PAIR" "$FIRST_PAIR_PIN" \
  --sensitivity "$SECOND_PAIR" "$SECOND_PAIR_PIN" \
  --out "$PRIVATE_SEQUENCE_DIAGNOSTIC"
```

Optional `--checkpoint-position` and `--checkpoint-pin` are an
independent prefix anchor. Re-run with `verify`, `--receipt`,
and `--receipt-pin` for deterministic replay.

For each fixed semantic task roster, the sum of adjacent scalar
change ranges bounds repeated task-transition instances. It does
not count unique changed tasks. The lower bound on the number of
tasks ever changing is at least the maximum adjacent lower bound
and endpoint change lower bound; the upper bound is at most the
minimum of the task count and sum of adjacent upper bounds.
These are conservative union bounds. Identical endpoint reference
attachments can imply no endpoint changes while leaving positive
intervening changes. No joint trajectory is reconstructed.

All commands require private paths, exclusive output files and
explicit independently retained pins. No external model, network
connection or patient data is required for these diagnostics.
Resource budgets are software limits, not scientific sample-size
recommendations. Qualification and external partitions remain
separate, and known tasks are not independent patients. Digests,
counts and receipt paths remain restricted metadata. No authenticated
chronology, provider execution, independent clinical qualification,
population inference, clinical confidence interval, procurement
decision or deployment authority is established.
