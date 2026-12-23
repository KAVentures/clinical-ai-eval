# Issue #160 — dependency branch preservation audit

This read-only review tool addresses the Stage A requirement that useful
existing work must not be lost during consolidation. It does not merge,
close, supersede or modify any pull request or branch, execute candidate
code, or claim semantic equivalence.

The checked-in initial roster, issue_160_dependency_branch_roster.json,
records all 33 other open PRs returned by GitHub at the observation of
draft PR #162 head 79e25ef5a869cd18a292df08f95bc84e4c5a0f97. It includes
the separate #161 integration candidate and stacked PRs #128–#159.
The main baseline is 88e7f2de627aad739d1855ec012e1fdc2d76861c.
The roster is historical, not automatically refreshed or a complete
record of closed, merged or previously superseded work.

## Freeze the reviewed roster

Use a trusted reviewer-controlled complete local Git repository containing
all independently selected commit objects. Collect the current relevant
PR roster and exact head/base commit IDs from the authorized source;
for stacked PRs retain the actual target branch and commit, not a
substitute current main. Independently establish that the roster includes
every relevant source branch before using it. Update the roster for a
different candidate rather than presenting the old one as current.

    python tools/issue160_dependency_branch_audit.py pin-roster \
      --roster docs/issue_160_dependency_branch_roster.json

Retain the returned normalized SHA-256 through an independent approved
channel. A digest alone does not establish that the roster is complete,
authentic or independently reviewed.

## Capture the exact comparison

    python tools/issue160_dependency_branch_audit.py capture \
      --repository /review/source \
      --roster /review/inputs/dependency-roster.json \
      --roster-sha256 INDEPENDENT_ROSTER_PIN \
      --output /review/receipts/dependency-audit.json

The tool independently reads the exact source objects through the
canonical Git integration helper. Each PR's proposed changes are
computed from the unique merge base of its pinned declared base and
head, preserving stacked PR scope even if the declared base has advanced.
Multiple or unavailable merge bases fail closed. The selected candidate
must descend from pinned main. Neither working tree nor Git refs are
changed and no remote Git protocol is invoked.

Every path changed by each proposed branch is independently compared with
both pinned main and the candidate. A Git entry includes its object ID,
mode and type, with explicit absence for deletions. The three states are:

| State | Interpretation |
|---|---|
| matches_proposal | Selected path entry equals the branch proposal |
| matches_fork_base | Selected path entry equals the original merge-base entry |
| different_from_both | Selected path entry differs from both source versions |

Additions, removals and changed entries are distinguished. An empty
proposal is not considered proof of preservation. The audit separately
records whether the branch head is an ancestor of main or the candidate;
ancestry does not establish retention because a later commit may revert
or alter a branch's proposed changes. Similarly exact path matches without
ancestry can occur after independent integration or a squash.

Overlapping proposals are reported by path, including distinct proposed
entries and cross-branch file/directory prefix overlaps. These are review
signals, not a conclusion that a Git merge would necessarily conflict.
Different proposals may be successive valid changes on stacked branches.
An exact selected path match is also not a complete comparison of unrelated
descendants, renames, surrounding behavior, dependencies or runtime effects.

## Replay the audit

    python tools/issue160_dependency_branch_audit.py verify \
      --repository /review/source \
      --roster /review/inputs/dependency-roster.json \
      --roster-sha256 INDEPENDENT_ROSTER_PIN \
      --report /review/receipts/dependency-audit.json \
      --report-sha256 INDEPENDENT_REPORT_PIN \
      --output /review/receipts/dependency-audit-replay.json

Use a fresh output outside the reviewed repository. The replay rebuilds
the entire original comparison using the pinned Git objects and rejects
any changed report, including a re-sealed authority overclaim.

Exit 0 means the audit receipt was produced or replayed; it does not mean
all proposed source paths are retained. Exit 2 means invalid, unavailable,
ambiguous or excessive pinned evidence. Source comparison is intentionally
bounded; unsupported repositories or excessively large comparison reports
must be reviewed in independently pinned subsets without concealing omissions.

## Integration decision

For each dependency independently inspect source changes, any resolution
or supersession rationale, actual feature parity and test execution. Use
the existing three-way source gate, native acceptance, CI evidence and
master traceability reports where applicable. Even perfect source equality
does not close the scientific, clinical, security or governance gates.
No closure, merge or deployment authority is promoted by this audit.

## Verification

    python -m pytest -q \
      tests_unit/test_issue160_dependency_branch_audit.py \
      tests_unit/test_issue160_master_traceability.py \
      tests_unit/test_issue160_master_review_order.py

Local targeted execution passed 131 tests (44 new branch-audit cases
and 87 previous traceability/review-order cases), with one checked-in
98-row exact-pin test deselected. The tests use real synthetic Git
graphs and locally reconstructed, fingerprint-matched excerpts of
canonical helpers because the full repository checkout is unavailable.
The complete real 33-branch audit, actual native CI and independent
semantic review have not yet been executed. The frozen roster was
collected directly through GitHub. No new workflow jobs are introduced.
