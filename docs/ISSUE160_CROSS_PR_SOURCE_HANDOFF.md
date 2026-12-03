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
