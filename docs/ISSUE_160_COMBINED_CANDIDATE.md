# Issue #160 combined source candidate

This candidate joins the two existing draft development lanes without
rewriting either original branch history. The integration baseline is
the independently inspectable pinned main commit
88e7f2de627aad739d1855ec012e1fdc2d76861c. The original Stage A candidate
is PR #161 at 9df77a78eb39ca6b7f3704793588161a52df579b. The protected
physician-audit and federation candidate is PR #162 at
fc8f98532d36130bd6c925366407777f48056068.

The combined candidate is not a release, a merger into main, a
scientifically qualified clinical product, a clinical deployment
decision or independent proof of correct integration.

## Reconciliation

A full recursive tree comparison against the common baseline identified
180 integration-only path changes, 188 protected-only path changes and
five divergent paths. None of the divergent files contained overlapping
line edits against the common baseline. Their combined content was
constructed from both branches' complete non-overlapping edits.

- caeval/cli.py: preserve research study dispatch, lifecycle preflight,
  aggregate monitoring and all other Stage A commands alongside the
  protected source projection server option.
- caeval/institution_backup.py: retain all protected metadata integrity
  checks and restore-time revocation of aggregate ingestion grants.
- caeval/institution_committee_web.py: retain operational monitor and
  version-handoff displays alongside explicit protected publications.
  Include both new operational sections in the empty-state predicate.
- caeval/institution_web.py: retain protected source configuration,
  own-packet retrieval, native audit submission, research association
  routes and authorization boundaries alongside the lifecycle cockpit,
  grants, notification, reassessment and independent-review routes.
- pyproject.toml: retain the optional federation signing dependency and
  full development test dependency alongside the explicit test import
  path configuration.

The unmodified union tree contains 837 tracked entries, including the
five combined files. Every non-divergent path's exact Git object ID,
mode and type was checked against the original inputs, including
deletions. The final candidate also adds this record, cross-feature
tests, and the explicit empty-state correction. The original commits
remain the parents of the combined commit.

This is developer-performed reconciliation, not independent review.
The source gate in tools/issue160_integration_gate.py can be used
from a complete trusted clone to reproduce the pinned comparison.
A separately approved external resolution basis is still needed for
a formal reviewed-resolution receipt. Do not invent such a basis.

## Cross-feature acceptance

Run the new cross-feature test against the exact combined checkout:

    python -m pytest -q tests_unit/test_issue160_combined_lifecycle.py

The test deliberately uses the same native workspace for protected
signed federation evidence and aggregate lifecycle monitoring.
It records an approved synthetic monitoring report, creates a
restricted committee publication and then raises a supplementary
evidence hold. It requires the current committee projection to
suppress the held evidence, while the actual original monitor
and ingestion receipt remain unchanged. Previously frozen committee
snapshots retain their historical records.

The real native router must continue to enforce role and session
boundaries for both feature sets, including missing CSRF tokens and
observer/reader restrictions. The native backup and preflight must
then preserve exact protected registry commitments and original
monitor ingestion receipt history while invalidating restored live
authorization. The original source workspace remains unaffected.

Tests use synthetic data and do not attest external clinical
authorization, actual source truth or institutional approval.

## Release gate

Before merging, run the full repository CI, installed wheel acceptance,
combined browser and agent checks, dependency/security review, the
independently reviewed source reconciliation, and native restore and
migration exercises. A completed source reconciliation does not
replace these checks. Record actual failing tests and repair them;
do not change tests merely to force a passing status. Existing research
and scientific claim boundaries must remain intact.

The original #161 and #162 changes are inherited code, not newly
authored lines in this reconciliation. No main branch update or
automatic closure of a superseded PR is warranted by this candidate.
