# Issue 160: complete original receipt and supplemental source reconciliation

## Scope and actual original CI completion

The frozen main-target PR #181 now has all seven required CI jobs
successful on its exact original attempt
[47311132909](https://github.com/KAVentures/clinical-ai-eval/actions/runs/47311132909).
Neither its head, tested merge checkout nor original test workflow was
changed to obtain these results. The original Python 3.9 job completed;
no required jobs were omitted, cancelled or restarted by this increment.

The prior partial-review classification fix also passed both focused
Python versions and the actual native job in
[47353903185](https://github.com/KAVentures/clinical-ai-eval/actions/runs/47353903185).
Its exact minimized report is retained at
[issue160/retained-partial-receipt-181-47353903185.json](issue160/retained-partial-receipt-181-47353903185.json)
with report SHA-256
`67dabd42511ac772d0f242af46086734ac0339545d69fdffc7c51e7be9a74e79`.
The original partial review reconciled its selected five archives;
the then-pending full workflow and Python 3.9 required-job blockers
remained separately explicit.

## Complete original #181 receipt review

The sixth original artifact was recorded by its exact provider
artifact ID and archive byte digest before re-acquisition:

| New original artifact | Value |
| --- | --- |
| Artifact ID | 15853265896 |
| Original attempt | 47311132909 / 1 |
| Artifact | issue160-pytest-3.9-47311132909-1 |
| Provider archive SHA-256 | `3f2ed85f2acc5d9f7d4aec3756aa6af1a6fd3327b56f8435eeeae28a78e2e4d8` |
| Archive bytes | 7,191 |

The complete [frozen six-archive roster](issue160/frozen-full-receipts-181.json)
retains the five earlier original IDs and byte digests unchanged.

The actual initial complete original archive review
[47359071567](https://github.com/KAVentures/clinical-ai-eval/actions/runs/47359071567)
passed both focused environments and the native historical job. All
six original archives matched, totaling 1,154,780 bytes; both
application and three minimized test receipts reconciled to the
exact original checkout. All six release identity claims were
complete and consistent. Three provider-scope blockers remained
separate. No selected native receipt-review blocker was reported.

| Original pytest environment | Passing calls | Passing subtests | Skipped events | Failed or error events |
| --- | ---: | ---: | ---: | ---: |
| 3.9 | 13,261 | 0 | 77 | 0 |
| 3.11 | 13,263 | 148 | 75 | 0 |
| 3.12 | 13,263 | 148 | 75 | 0 |

All three original minimized receipts report events in 464 of the
465 tracked test paths. For Python 3.9, the 77 skipped events
consist of 75 call skips and two setup skips. Reported passing
subtests are not independently collected test items or independent
clinical observations. No original raw JUnit or original test
execution is independently replayed by this receipt review.

## Exact partial-to-complete transition

A separate transition review now freezes the earlier source-free
minimized report and the complete original artifact roster. It
requires identical original CI identity, native merge commit,
complete source tree, native source audit and source/test roster
denominators. It also checks each original selected artifact ID
and exact byte digest against the current canonical private
collection. The full native receipt validator is independently
replayed on the current complete collection and Git source.

The earlier partial collection was temporary and is not retained
as raw data. Its earlier independently retained minimized envelope
is validated against the original pin. This is not a replay of
the original partial provider bytes. The two selected application
receipts and two selected test receipts must match their earlier
receipt commitments and selected source/outcome fields exactly.

Previously unselected Python 3.9 has a new observation, not an
earlier zero-test result. Its newly acquired receipt remains
separate from the two earlier selected environments. Provider
scope counts are compared as observations only: a decrease would
not prove resolution, and a matching count does not prove that the
same subjects were present in both captures.

The actual [transition workflow 47359660579](https://github.com/KAVentures/clinical-ai-eval/actions/runs/47359660579)
passed all three jobs. Both complete-native review and transition
reports reproduced byte-for-byte before temporary private custody
was cleaned up.

| Commitment | SHA-256 |
| --- | --- |
| Earlier partial observation | `67dabd42511ac772d0f242af46086734ac0339545d69fdffc7c51e7be9a74e79` |
| Complete native plan | `060ef2357207a09091be43f9fa65daa3667e61479412046a759d0848d331151c` |
| Complete native report | `5dda7093480e7de085176c61888838f9a08db24ad8ffd1d9e1db47750f135c10` |
| Complete temporary collection | `beb2bbf98a7e3f8d33eae291a839879d573d225761e9b519f48c11bebe2fd344` |
| Partial-to-complete plan | `f0d308c64bca16ac964af42b2d7824e39a0fc3987365ef50beb65ebfa5a7aeeb` |
| Partial-to-complete report | `1832534b25734fe437dec3789f66ea5b0e1258b1b03cb91021127dbd66964f7f` |

Both new minimized reports are retained:
[complete native report](issue160/retained-full-receipt-181-47359660579.json)
and [transition observation](issue160/retained-partial-full-transition-181-47359660579.json).
The actual report observed five preserved archive IDs/digests,
one newly selected archive, two preserved application receipts,
two preserved previously selected Python receipts and one newly
reconciled Python receipt. No transition blocker was reported.
Three provider-scope blockers remain, and independent clinical,
security, release identity approval and durable original-byte
custody remain separate.

## Review of the newer supplemental PRs

At the developer's subsequent point-in-time GitHub listing, the
frozen #181 declared roster contained PRs #162–166, #168 and
#170–180. The returned open list contained those declared PRs,
#181 and #182–184. No declared PR was absent from that returned
listing. The three later open subjects #182, #183 and #184 were
not in the frozen #181 declared roster. This separately obtained
listing is not evidence that the earlier collection was atomic,
nor is it independent provider scope approval.

GitHub's exact commit comparison from #181's head to #184's head
reported 47 added paths, 8,435 additions and zero deletions.
All paths were under the narrowly selected assurance tooling,
tests, documentation/specifications or dedicated workflow
namespaces. A new native source review uses complete Git trees
rather than the comparison API's changed-file summary.

The [frozen supplemental scope](issue160/frozen-additive-supplements-181-184.json)
pins the exact tested #181 merge object and head and each
successive #182–184 base/head boundary. The verifier checks
complete original entries against the full final tree and checks
each intermediate tree transition separately. It distinguishes:

- Exact baseline tree preservation with only ordinary scoped
  supplemental additions and revisions to previously introduced
  scoped supplemental files.
- Strictly additive intermediate changes, without any revisions.
- Modified or removed original baseline entries, intermediate
  changes later reverted, nonregular/executable entries and
  additions outside the declared assurance file classes.

The strict criterion can be adverse while baseline preservation
is positive: revising a document introduced by an earlier
supplement is not a modification of an original baseline file.
The new
[native supplemental workflow 47360680822](https://github.com/KAVentures/clinical-ai-eval/actions/runs/47360680822)
is separate from original CI. All three jobs passed, including
both focused Python versions and the actual native replay. The
[retained report](issue160/retained-additive-supplement-181-184-47360680822.json)
has SHA-256
`4cc74217b755b00ff287cca25e82bbfc98ed42993d41136a69c14af8d361a00c`.

The original head and tested checkout trees match exactly. All
1,394 original tree entries are preserved through the supplemental
stack, including mode and object identity. The native cumulative
delta is 47 ordinary scoped additions and zero original modifications
or removals. #182 added 11 paths, #183 added 12 paths, and #184
added 24 paths and revised one document introduced by #183.
No original baseline entry was touched at any selected intermediate
boundary and no changed path disappeared from the cumulative delta.
The strict per-boundary additive criterion is adverse for #184;
the baseline-preservation-with-scoped-revisions criterion is
positive with zero baseline-preservation blockers.

| Cumulative new path class | Count |
| --- | ---: |
| Review tools | 10 |
| Review tests | 10 |
| Dedicated workflows | 8 |
| Retained specifications or observations | 16 |
| Operator documentation | 3 |

This is exact source-entry preservation, not independent review
or approval of the supplemental code. Provider scope remains
unclassified in the historical collection.

The path-class observation is not semantic approval. Additional
workflows and tests can have operational effects, and assurance
tools can make incorrect claims even without changing application
source. The original #181 CI does not establish full CI or
clinical/release acceptance for any later supplemental head.
The frozen original roster is not silently rewritten; independent
scope classification, source review and candidate-specific native
CI remain required.

## Operator commands

Retain the complete native collection, original plan and report,
original source repository, complete CI plan and source roster
under approved private custody. Freeze a new transition plan from
the independently retained prior report and complete scope:

```bash
python -m tools.issue160_partial_full_receipt_transition freeze \
  --prior "$EARLIER_MINIMIZED_REPORT" --prior-sha256 "$EARLIER_REPORT_PIN" \
  --spec "$COMPLETE_SCOPE" --spec-sha256 "$COMPLETE_SCOPE_PIN" \
  --confirm-private-custody --output "$NEW_TRANSITION_PLAN"
```

Capture and verify the full transition:

```bash
common=(
  --prior "$EARLIER_MINIMIZED_REPORT"
  --plan "$NEW_TRANSITION_PLAN" --plan-sha256 "$TRANSITION_PLAN_PIN"
  --repository "$ORIGINAL_REPOSITORY" --collection "$COMPLETE_PRIVATE_COLLECTION"
  --full-plan "$COMPLETE_NATIVE_PLAN" --full-report "$COMPLETE_NATIVE_REPORT"
  --full-report-sha256 "$COMPLETE_NATIVE_REPORT_PIN"
  --ci-plan "$EXACT_ORIGINAL_CI_PLAN" --roster "$EXACT_ORIGINAL_SOURCE_ROSTER"
  --confirm-private-custody
)
python -m tools.issue160_partial_full_receipt_transition capture \
  "${common[@]}" --output "$NEW_TRANSITION_REPORT"
python -m tools.issue160_partial_full_receipt_transition verify \
  "${common[@]}" --report "$NEW_TRANSITION_REPORT" \
  --report-sha256 "$INDEPENDENT_TRANSITION_REPORT_PIN" --output "$NEW_REPLAY"
```

Do not infer independent release approval from any observed
historical release claims. No original archive bytes, private
provider exports, or raw patient/clinical material are retained
in these repository summary documents. No dependency is closed,
no candidate is promoted, and no main branch or clinical protocol
is changed.
