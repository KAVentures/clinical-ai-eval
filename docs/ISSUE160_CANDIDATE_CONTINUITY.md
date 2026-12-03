# Combined candidate continuity (issue #160)

The combined candidate assessor binds source and CI observations to a specific
PR merge checkout and both approved release profiles. Reassessment may produce
a new observation even if the source tree is unchanged: a workflow rerun can
change evidence availability, jobs, artifacts, and the relevant plan pins.
This read-only operator tool records those differences without transferring a
prior green status into a new assessment.

## Inputs and trust boundary

Use two combined candidate reports produced by the canonical
`tools.issue160_combined_candidate_evidence` assessor. Independently retain
their SHA-256 commitments at generation time, and retain the original plans,
source inventory, provider exports and archive bytes. Replay each original
assessment with its native verifier before relying on its contents.
The continuity tool validates the two summary envelopes and compares local Git
objects for the exact base, head, and synthetic merge commits; it does not
repeat source capture, CI artifact verification, or external review.

Use a trusted complete local repository containing both checkout graphs.
No network access, subprocess execution of candidate code, repository edits,
or credential entry is required. Git reads are performed by the canonical
integration gate. Report output must be outside the reviewed repository.

```sh
python -m tools.issue160_candidate_continuity compare \
  --repository "$TRUSTED_REPO" \
  --previous "$PREVIOUS_REPORT" --previous-sha256 "$PREVIOUS_PIN" \
  --current "$CURRENT_REPORT" --current-sha256 "$CURRENT_PIN" \
  --output "$NEW_COMPARISON"
```

Record the resulting comparison digest independently. Verify by repeating the
same arguments with the `verify` command, supplying
`--report "$NEW_COMPARISON" --report-sha256 "$COMPARISON_PIN"` and a new output
path. A changed input is a new comparison, not a correction of a retained one.

## Interpretation

- Same repository and same PR are required; changing PRs requires a separate
  review. The previous/current ordering is supplied by the independent
  reviewer, not inferred from timestamps. Within a single workflow run,
  attempt numbers must be nondecreasing and checkout identity must be stable.
- Head and base ancestry are reported separately as same, descendant,
  ancestor, or divergent. A new synthetic merge commit can have the same
  complete tree; the commit identity and the tree identity are both retained.
- Source-review differences include declared dependency PRs requiring review,
  requirements with unavailable selected anchors, and requirements without
  selected anchors. A missing selected anchor differs from an unmapped
  requirement. Neither is silently closed.
- The full required job and step rosters are retained with prior and current
  states. Missing observations differ from explicit failed or skipped
  executions. Archive report pins are retained separately for the signing,
  citation and payload-comparison evidence. A reported archive pin is not
  independent proof of custody.
- Blockers are reported as still observed, newly observed and no longer
  observed. A blocker no longer appearing is **not** an independent resolution
  finding: the native assessments may have used different independently pinned
  inputs. A current incomplete observation stays incomplete even if the
  previous observation was complete.
- Exit 0 means the supplied current combined observation reported no
  integration-observation blockers; exit 3 means at least one reported
  blocker; exit 2 means invalid/unavailable inputs or output. None of these
  statuses authorizes merging, clinical deployment or closing issue #160.

All flags concerning clinical qualification, external approval, independent
review and historical success carry-forward remain false. The tool does not
authorize a decision, establish a causal safety finding, assess a live
GitHub PR roster or verify actual hospital acceptance.

## Regression tests

```sh
python -m pytest -q tests_unit/test_issue160_candidate_continuity.py
```

Tests use synthetic Git objects and synthetic provider exports. They cover
same-checkout observations, changed archive availability, newly missing jobs,
disappearing blockers, pinned summary integrity, exact local Git identity,
attempt ordering, refusal of unsupported authority, and CLI replay. Real
release review must still use the full native tools and combined CI.
