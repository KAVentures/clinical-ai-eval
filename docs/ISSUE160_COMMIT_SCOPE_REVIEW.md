# Issue 160: commit-level supplemental scope review

The prior native additive review checks complete trees at PR boundaries.
A changed original entry may be restored between those boundaries. Even
a positive boundary observation therefore does not imply that every
intermediate commit preserved the original source. This increment adds
a stricter, read-only native replay using the existing canonical boundary
review and its independently pinned baseline and scope plan.

## Exact scope

The historical baseline is the exact original #181 merge checkout.
The new frozen scope includes #182, #183, #184 and #185. The provider
compare endpoint reported 75 commits between #181 and #185, each with
one parent at inspection. The native replay must independently
enumerate this history; the provider comparison is not its proof.

Every selected commit must have precisely one parent and form a
contiguous chain between its declared PR endpoints. Merges and
unaccounted side histories fail closed, rather than silently using
only first-parent history. Empty commits are retained. The bounded
commit, event and serialized report limits fail closed instead of
returning an apparently complete prefix.

## Observations

For each commit, the report commits to both exact native trees and
the roster of added, modified and removed entries. An event records
the parent, commit, PR number, path, entry mode and object identity.
The existing ordinary-file and declared path-category rules are
reused. The new classifications distinguish original entry changes,
out-of-scope paths, nonordinary entries, supplemental deletions,
reintroductions, additions and revisions.

A transient change can be adverse even if the final tree is identical
to the earlier one. Per-PR hidden paths, global net-unchanged paths,
per-path event commitments and complete event denominators are
reported separately. Changes to ordinary supplemental files are
allowed by the scope model but still require semantic and security
review. The report never certifies that a path is clinically harmless.

## Run and replay

Use trusted complete native Git repositories containing the frozen
objects. First freeze the supplemental plan using the existing
additive review module and an independently retained specification
pin. Then run:

```sh
python -m tools.issue160_commit_scope_review capture \
  --baseline-repository /private/baseline \
  --supplement-repository /private/supplements \
  --plan /private/plan.json --plan-sha256 "$PLAN_PIN" \
  --confirm-private-custody --output /private/report.json
```

Record the returned report pin outside the report itself. Repeat using
the verify action, the same native repositories and plan, plus
`--report /private/report.json --report-sha256 "$REPORT_PIN"`
and a fresh output path. Compare the output bytes. Native objects,
not a self-resealed JSON document, are required for reproduction.

The dedicated workflow checks the frozen #181 and #185 objects,
runs the focused tests in two Python versions, and performs a
separate native capture and replay. It emits only a bounded summary
and the report pin, not the private full event/path roster. Temporary
files are deleted. This is not durable independent custody of the
private report. The workflow does not modify the original CI attempts.

## Claim boundary

The new code has no clinical endpoints, changes no clinical
evaluation logic, and grants no deployment, release, merge,
supersession or independent review authority. The historical #181
CI does not transfer to later source heads. Actual workflow results
must be observed separately; this document does not assert that the
new workflow has passed or that the scope blockers are resolved.
