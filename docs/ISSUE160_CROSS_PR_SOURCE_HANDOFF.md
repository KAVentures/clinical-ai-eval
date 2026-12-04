# Issue 160: source handoff between distinct candidate PRs

Stage A consolidation, not clinical evidence or deployment authority.

The same-PR dependency-roster transition intentionally refuses comparisons
between different PR identities. A successor such as #170 does not inherit
the review identity, workflow runs, or evidence pins of #168 even if the
successor is a direct Git descendant. This tool accounts for the source
handoff without weakening that existing restriction.

## Inputs and custody

An authorized operator retains two exact canonical dependency rosters,
each with a separately retained SHA-256 pin. Each roster includes its own
candidate PR number, main commit, candidate commit, declared dependency
base and head commits, and scope note. The PR numbers must differ. Both
main commits must be ancestors of their respective candidate commits.
The operator must provide a trusted local repository containing the
required Git objects. No fetch, checkout, candidate code or provider
action runs. Missing or unsupported objects fail closed.

The inputs and the output contain private path names and exact Git
object commitments. Use authorized restricted local storage outside the
repository. Do not publish these artifacts in a public CI log, PR or
clinical dossier. The custody flag is an operator declaration, not
identity authentication or an access-control system.

## Capture and replay

```bash
python -m tools.issue160_cross_pr_source_handoff capture \
  --repository "$LOCAL_REPOSITORY" \
  --previous-roster "$OLD_ROSTER" --previous-roster-sha256 "$OLD_PIN" \
  --current-roster "$NEW_ROSTER" --current-roster-sha256 "$NEW_PIN" \
  --confirm-private-custody --output "$NEW_PRIVATE_REPORT"
```

Record the printed hash in independent custody. To reproduce, use the
same arguments with the action `verify` and add
`--report "$NEW_PRIVATE_REPORT" --report-sha256 "$REPORT_PIN"`.
Use a different new private output path. The verifier performs native
Git replay of both canonical audits, then compares the complete sealed
report. A resealed modification is not a valid native observation.

## What the receipt accounts for

- Both independent roster and audit commitments, main and candidate
  commit/tree commitments, and observed ancestry relationships.
- The complete candidate-to-candidate tree delta, including changes
  outside the selected dependency proposals, with exact modes and IDs.
- The union of previous/current dependencies, including the case where
  the earlier candidate itself is listed as a later dependency.
- Each previous proposal projected onto both candidate trees and each
  current proposal projected onto both candidate trees; each projection
  has its own fixed denominator, all nine before/after state counts,
  lost and gained exact matches, and exact changed candidate entries.
- Explicit absent proposals versus empty proposals, and unresolved
  independent review for every dependency. No historical closure is
  transferred.

Ancestry can hold while a previously matching path has been reverted.
A later proposal can simultaneously gain a new exact match and lose an
old one. A missing dependency row is not an empty observed proposal.
Identical candidate commit IDs across two PRs do not imply that CI ran
on both or that both received independent approval.

## Boundaries and verification

This is a new cross-PR adapter composing the canonical dependency source
audit; it does not replace that audit or the same-PR transition. It
does not authenticate provider metadata, verify clinical evidence,
carry prior test success forward, approve refreshed scope, merge or
close a PR, or establish semantic equivalence. Before consolidation,
use each candidate's exact full CI and independent source review,
including all omitted, changed, or superseded-looking proposals.

Synthetic regression tests:
```bash
python -m pytest -q tests_unit/test_issue160_cross_pr_source_handoff.py
```

The tests cover native synthetic history, cross-PR identity, reverted
proposal paths, omitted and empty proposals, reverse direction,
exact identity without approval, tampering and exclusive output.
They are software evidence only. No physician protocol is changed.

## Cross-PR source review worklist

The canonical source review packets have audit-specific branch and path
task identifiers. The worklist replays the original handoff and both
native source audits, then derives each scope's canonical review
packets. No manual notes or approval are carried forward. The same
path in the same dependency PR is a navigation subject, not a task
identity shared across the two candidate PRs.

```bash
review_args=(
  --repository "$LOCAL_REPOSITORY"
  --previous-roster "$OLD_ROSTER" --previous-roster-sha256 "$OLD_PIN"
  --current-roster "$NEW_ROSTER" --current-roster-sha256 "$NEW_PIN"
  --handoff "$PRIVATE_HANDOFF" --handoff-sha256 "$HANDOFF_PIN"
  --confirm-private-custody
)
python -m tools.issue160_cross_pr_review_worklist capture \
  "${review_args[@]}" --output "$NEW_PRIVATE_WORKLIST"
```

Record the printed pin separately. Verify with the same arguments,
action `verify`, `--report "$NEW_PRIVATE_WORKLIST"`,
`--report-sha256 "$WORKLIST_PIN"`, and a fresh output destination.
The worklist exposes all prior/current fork-relative proposed paths,
including exact matches that require branch review without a specific
path task. A missing dependency has no task link in the other scope.
An existing dependency with no proposal for a path has a branch-level
navigation link only. The previous/current proposal source entries and
task context commitments are kept separately.

For each changed candidate tree path, the worklist links all declared
proposal references without treating them as independent changes.
A candidate change outside every declared proposal is an independently
reviewable observation, not silently discarded and not an assertion
that it is erroneous. Empty dependencies retain branch review rows.
The report counts candidate paths separately from dependency/path
references, as the same changed path may belong to multiple proposals.

## Restricted private review directory

Operators may use the same exact arguments to prepare a new directory:

```bash
python -m tools.issue160_cross_pr_review_directory prepare \
  "${review_args[@]}" --directory "$NEW_PRIVATE_DIRECTORY"
```

Use the independent printed manifest pin with `verify` and
`--manifest-sha256 "$DIRECTORY_PIN"` for full native replay. Never
overwrite an existing directory. The directory contains:

| Member | Navigation purpose |
| --- | --- |
| worklist.json | Canonical native worklist including all exact source entries |
| branches.csv | Prior/current dependency scope and independent branch review identities |
| proposals.csv | Per-dependency paths, source states, task commitments and delta links |
| candidate-changes.csv | Each exact candidate delta path, including changes outside proposals |
| candidate-proposal-links.csv | Exact join from candidate delta to each relevant proposal reference |
| review-manifest.json | Completion marker with member sizes, exact byte hashes and counts |

The CSV files use the existing spreadsheet-safe rendering helper.
Formula-like path names are escaped in CSV; use the canonical JSON
for exact source names. None of these files are suitable for public PR
logs or publication. They contain private repository path names and
object commitments even though they do not contain raw source bytes
or reviewer note text. The directory is published exclusively with
its manifest last. An interrupted or extra-member directory is not a
complete publication. Byte custody is distinct from native replay:
a resealed altered CSV with a new pin may be internally byte-consistent
but cannot reproduce the canonical native export.

## Ordered history across distinct candidate PRs

For a sequence such as #168, #170 and #171, preserve each independent
canonical roster and each adjacent native handoff. Do not construct a
single same-PR history by relabelling a PR number. The same-PR history
and transition tools remain appropriate for repeated observations of
one PR.

Freeze an explicitly ordered plan using the Python API:

```python
from tools import issue160_cross_pr_source_history as history
from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate

rosters = [gate.read_json(path) for path in ordered_roster_paths]
# independent_roster_pins and independent_handoff_pins must be obtained
# from restricted independent custody, not accepted from arbitrary files.
identities = [
    {
        "pr_number": row["candidate_pr"],
        "roster_sha256": pin,
        "main_commit": row["main_commit"],
        "candidate_commit": row["candidate_commit"],
    }
    for row, pin in zip(rosters, independent_roster_pins)
]
assert len(identities) == len(rosters) == len(independent_roster_pins)
plan = history.freeze(rosters[0]["object_format"], identities, independent_handoff_pins)
gate.write_json(new_private_plan_path, plan)
print(plan["sha256"])
```

Use a dedicated directory containing exactly the following inputs,
numbered from zero with two digits, e.g. for three observations:

```text
roster-00.json
roster-01.json
roster-02.json
handoff-00.json
handoff-01.json
```

The plan is separate. Retain its exact printed digest independently.

```bash
python -m tools.issue160_cross_pr_source_history capture \
  --repository "$LOCAL_REPOSITORY" \
  --plan "$PRIVATE_PLAN" --plan-sha256 "$PLAN_PIN" \
  --input-directory "$PRIVATE_HISTORY_INPUTS" \
  --confirm-private-custody --output "$NEW_PRIVATE_HISTORY"
```

To verify, change action to `verify`, supply `--report` and
`--report-sha256`, and write to a fresh output outside the input
directory. Each adjacent native handoff must reproduce; the shared
middle observation must match in both adjacent contexts. The history
does not authenticate chronological order. It retains a ledger for
every observed PR number, showing candidate, dependency and not-listed
roles at each position. It reports dependencies omitted after prior
observation, including reappearances, without closing historical
obligations. Exact path match losses and gains are descriptive counts
for each separately frozen proposal denominator.

The `extend` and `verify_extension` Python APIs enforce exact prior plan
and report replay, and strict ordered prefix extension. A previous
candidate's success cannot satisfy any later candidate's acceptance.
Distinct PRs with the same commit are legal but still distinct
evidence scopes. The history is bounded to twelve observations and
requires all input bytes and Git objects; missing or changed records
fail closed.

## CI separation for stacked candidates

The installed institutional acceptance, wheel comparison and citation
acceptance checks still execute on stacked PRs. The main-target
release-custody steps are restricted to PRs targeting main, matching
the pre-existing native identity verifier. A stacked PR must not
claim a main-target installed or citation release receipt. The source
and payload checks themselves are not skipped or made optional.
A full exact main-target integration run and independent review remain
required before a consolidated candidate is eligible for acceptance.

Focused synthetic regression:
```bash
python -m pytest -q \
  tests_unit/test_issue160_cross_pr_source_handoff.py \
  tests_unit/test_issue160_cross_pr_review_worklist.py \
  tests_unit/test_issue160_cross_pr_source_history.py \
  tests_unit/test_issue160_cross_pr_review_directory.py \
  tests_unit/test_issue160_stacked_ci_receipt_eligibility.py
```

The new source history, review worklist, directory and CI tests do not
establish clinical qualification or change the physician study protocol.
