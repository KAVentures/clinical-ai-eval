# Detached history diagnostics and reference revision sensitivity

Refs #160 §§2, 4, 8 and 13. These offline tools reuse the existing
native detached inspection, history and pair services. They do not
replace the physician reference revision engine, which has access to
the original locked tasks and can reconstruct actual label changes.

## Structure-only custody checks

An independently pinned historical receipt can now be checked without
access to the native transport directories. This is useful for an
operator holding only a restricted history receipt. The inspector
checks exact field rosters, scope, authority flags, checkpoint digests,
ordered links, count identities, fixed response roster size, recurring
index/attachment/result identity and recurring ordered-pair identity.

```sh
python -m caeval.citation_retained_detached_diagnostics_cli inspect-structure \
  --history "$PRIVATE_HISTORY" --history-pin "$INDEPENDENT_HISTORY_PIN" \
  --out "$PRIVATE_INSPECTION"
```

Optionally supply both `--checkpoint-position` and `--checkpoint-pin`
from an independently retained checkpoint. The report's own anchor
declaration is not counted as an external pin. Use `verify-structure`
with `--receipt` and `--receipt-pin` to reproduce the inspection.

The `compare-prefix` command takes `--previous-history`,
`--previous-history-pin`, `--current-history`, and
`--current-history-pin`. It refuses shortening or a changed frozen
study, and compares the entire disclosed prefix, not just its head.
No native transport is opened and no historical observation is
authenticated by these commands.

## Marginal-only revision bounds

Suppose the exact same fixed task roster has old labels with counts
(2 adverse, 2 nonadverse, 0 unknown), and the new reference has the same
counts. Zero to four tasks may have changed labels. Equal counts are
not proof that labels were unchanged. If an independently verified
reference commitment is exactly the same for those tasks, however,
the number of changes is zero under the retained artifact semantics.

For a transition event E, construct a capacitated bipartite graph
with old labels on the left and new labels on the right, and edges
corresponding to E. The maximum possible event count is the maximum
integral flow. With three old labels, the min-cut value is obtained by
enumerating eight subsets S: sum of old counts outside S plus sum of
new counts in the neighbor set of S. The minimum event count is total
tasks minus the maximum flow through complementary edges. Unmatched
old and new counts can always be paired in the unrestricted rectangle.
The extrema are sharp for each event individually under only these
margins, not a simultaneous assignment of all extrema.

The sensitivity adapter first inspects both independently pinned
native exports and enforces the historical pair constraints. It then
combines:
- Unconditional reference-label margins for each semantic domain.
- Disjoint fixed prediction strata for each individual evaluator.
- Disjoint fixed routing strata for each individual screening policy.
- Optional per-response margins from the native group-integrity supplement.
- A cap on off-diagonal changes from response-level reference commitments.
- Sums across disjoint target arms for the overall view.

Separate evaluators' strata overlap; their ranges are intersected,
not added. No independence of models, labels, or encounters is assumed.
The intersected intervals are necessary outer bounds, not necessarily
sharp given every overlapping constraint. An empty intersection
refuses the report. A nonempty intersection does not prove a joint
task assignment or scientific validity. Qualification and external
partitions remain separate; unknown task rosters are counted as
responses without inventing task denominators.

```sh
python -m caeval.citation_retained_detached_diagnostics_cli revision-bounds \
  --previous-export-dir "$OLD_EXPORT" --previous-index-pin "$OLD_INDEX_PIN" \
  --current-export-dir "$NEW_EXPORT" --current-index-pin "$NEW_INDEX_PIN" \
  --out "$PRIVATE_SENSITIVITY"
```

Use `verify-revision-bounds` with the same exports and independent
receipt pin to reproduce the full report. Outputs remain exclusive
private files. The CLI rejects inconsistent native index commitments
before opening the second export's members and rejects incompatible
prior verification metadata before either transport read.

These tools compute counts of retained semantic tasks, not real-world
harm incidence, patient-level confidence intervals, clinical outcomes,
or physician workload. Different reference commitments are not a
measure of changed medical correctness. No reference is superseded or
selected as truth. No actual provider execution, independent clinical
qualification, clinical decision-grade evidence, or authorization is
established. Original source custody and full scientific replay are
required for stronger claims.
