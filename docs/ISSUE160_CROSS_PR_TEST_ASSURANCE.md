# Issue 160: distinct-candidate test assurance and capability deltas

Stage A consolidation. These tools reuse the independently pinned native
acceptance comparison, source handoff, canonical capability matrices and
minimized pytest receipt verifier. They do not execute candidate code,
infer test equivalence, estimate clinical performance, change the locked
physician validation protocol, or authorize merging.

## Exact scope and independent evidence

The distinct-candidate native acceptance layer is described in
[ISSUE160_CROSS_PR_NATIVE_ACCEPTANCE.md](ISSUE160_CROSS_PR_NATIVE_ACCEPTANCE.md).
It applies only to candidates with separately retained native packages
under the canonical main-target identity contract. A stacked candidate
can still use the source-only handoff. A historical green run cannot
replace a new candidate's own run, even if the complete checkout trees
are identical.

Use the same trusted local Git repository and original native package
bytes for each comparison. The following examples assume the operator
has already retained and independently pinned the native plan,
native acceptance report and source handoff. All paths refer to
restricted private storage. Output paths must be new, outside the
repository and input directories. Do not upload these files to public
CI or PR comments.

## 1. Supplemental test assurance

Retain the native capability matrix and native supplemental pytest
observation for each candidate, derived from that exact private package.
Retain the original minimized archives for the environments actually
supplied when the observation was captured. Do not substitute newer
archives for a missing historical archive. Each side has a fixed
directory roster:

```text
observation.json
matrix.json
archives/
    pytest-3.9.zip
    pytest-3.11.zip
    pytest-3.12.zip
```

The archive directory can be empty or contain a subset of those three
exact names. No unknown environment, duplicate archive, symlink or
extra directory member is permitted. Preserve independently retained
matrix and observation pins; the plan records exact archive byte sizes
and SHA-256 commitments.

```bash
common=(
  --repository "$LOCAL_REPOSITORY"
  --native-plan "$NATIVE_PLAN"
  --native-acceptance "$NATIVE_ACCEPTANCE"
  --handoff "$SOURCE_HANDOFF"
  --previous-package "$PREVIOUS_PACKAGE"
  --current-package "$CURRENT_PACKAGE"
  --confirm-private-custody
)
supplemental=(
  "${common[@]}"
  --previous-test-directory "$PREVIOUS_TEST_DIRECTORY"
  --current-test-directory "$CURRENT_TEST_DIRECTORY"
)
python -m tools.issue160_cross_pr_test_assurance freeze \
  "${supplemental[@]}" \
  --native-plan-sha256 "$NATIVE_PLAN_PIN" \
  --native-acceptance-sha256 "$NATIVE_ACCEPTANCE_PIN" \
  --previous-observation-sha256 "$PREVIOUS_TEST_PIN" \
  --previous-matrix-sha256 "$PREVIOUS_MATRIX_PIN" \
  --current-observation-sha256 "$CURRENT_TEST_PIN" \
  --current-matrix-sha256 "$CURRENT_MATRIX_PIN" \
  --output "$NEW_TEST_PLAN"
```

Retain the printed plan digest separately. Capture using the same
inputs and the pinned plan, without replacement pins:

```bash
python -m tools.issue160_cross_pr_test_assurance capture \
  "${supplemental[@]}" --plan "$NEW_TEST_PLAN" \
  --plan-sha256 "$TEST_PLAN_PIN" --output "$NEW_TEST_COMPARISON"
```

For verification use action `verify`, the same plan and inputs,
`--report "$NEW_TEST_COMPARISON"` and
`--report-sha256 "$TEST_COMPARISON_PIN"`, and a fresh output file.

Capture refuses a substituted native candidate package, wrong source
tree, wrong matrix or observation pin, changed/missing declared archive,
or unapproved directory member. Both original native combined
observations and both supplemental observations must reproduce.
The shared same-PR transition code is used for the descriptive projection
only after separate distinct-PR identity and native acceptance checks.
Its public same-PR API is unchanged and rejects a distinct-PR
projection schema. Neither path carries a prior result forward.

Important interpretation:

| Observed state | Meaning |
| --- | --- |
| not_observed | No matching retained minimized archive metadata observed |
| archive_not_supplied | Metadata exists; original bytes not supplied |
| receipt_reconciled | Exact supplied minimized receipt reproduced |
| zero reported cases | Available report has zero cases for the selected path |
| different_report_formats | Both reports available but denominators incomparable |

Test outcome-event counts (including subtests, setup and teardown) are
not legacy testcase-element counts. No subtraction is performed across
the two reporting bases. A changed count within one reporting basis is
still descriptive: it does not prove that the selected test identities,
test configurations or execution are identical. A disappeared failure
is not independently resolved. Each Python version retains its own
denominator. Do not add these counts to estimate clinical sample size.
Global native blockers and supplemental test blockers remain separate.

## 2. Capability and requirement deltas

This comparison uses the same canonical native acceptance and source
handoff but does not require supplemental pytest archives. Supply the
two independently retained native capability matrix documents and
their pins.

```bash
capability=(
  "${common[@]}"
  --previous-matrix "$PREVIOUS_MATRIX"
  --current-matrix "$CURRENT_MATRIX"
)
python -m tools.issue160_cross_pr_capability_delta freeze \
  "${capability[@]}" \
  --native-plan-sha256 "$NATIVE_PLAN_PIN" \
  --native-acceptance-sha256 "$NATIVE_ACCEPTANCE_PIN" \
  --previous-matrix-sha256 "$PREVIOUS_MATRIX_PIN" \
  --current-matrix-sha256 "$CURRENT_MATRIX_PIN" \
  --output "$NEW_CAPABILITY_PLAN"
python -m tools.issue160_cross_pr_capability_delta capture \
  "${capability[@]}" --plan "$NEW_CAPABILITY_PLAN" \
  --plan-sha256 "$CAPABILITY_PLAN_PIN" --output "$NEW_CAPABILITY_DELTA"
```

For verification use `verify` with the same plan and inputs plus
the report and its independent pin, writing to a new destination.

The comparison keeps three distinct denominators: requirements,
capabilities, and unique selected paths. Shared anchors retain all
explicit requirement/capability links instead of multiplying the
unique-path denominator. Each subject is retained, previous-only or
current-only. An unavailable selected artifact is distinct from an
artifact not selected by the mapping. A changed artifact is associated
with the native handoff's exact before/after Git entry; a retained
selected path with unchanged bytes may nevertheless have changed links
or metadata. Unselected candidate changes remain in the full candidate
delta, marked for review and not treated as irrelevant.

Selected paths are navigational anchors, not complete source coverage.
No requirement's software or scientific maturity is inferred, and no
review obligation is closed. Source changes outside the selected roster
may still matter to all clinical and institutional workflows.

## 3. Regression and integration checks

The branch-focused workflow tests both the unchanged public same-PR
transition and the new cross-PR adapter on Python 3.9 and 3.12:

```bash
python -m pytest -q \
  tests_unit/test_issue160_ci_pytest_transition.py \
  tests_unit/test_issue160_pytest_event_integration.py \
  tests_unit/test_issue160_cross_pr_test_assurance.py \
  tests_unit/test_issue160_cross_pr_capability_delta.py
```

The new comparison tests use real synthetic Git objects and native
synthetic receipt archives. The tests cover identical trees with
distinct candidate identities, missing and adverse observations,
different reporting formats, mapping-only changes, source delta
mismatches, archive and pin tampering, private file boundaries and
exact CLI reproduction. The focus run is not a substitute for the full
main-target matrix or independent source/clinical/governance review.


## 4. Whole candidate delta: changed test files outside selected anchors

The supplemental transition compares the frozen selected test rosters.
That is not a complete list of changed tests. The whole-delta adapter
uses the original exact source handoff to enumerate every added, removed
or changed `tests_unit/*.py` path, including paths not selected by either
capability mapping. It then independently replays the cross-PR test
assurance report and associates both original minimized receipts with
the complete changed test roster.

```bash
python -m tools.issue160_cross_pr_changed_test_paths capture \
  "${supplemental[@]}" --plan "$NEW_TEST_PLAN" \
  --plan-sha256 "$TEST_PLAN_PIN" \
  --test-assurance "$NEW_TEST_COMPARISON" \
  --test-assurance-sha256 "$TEST_COMPARISON_PIN" \
  --output "$NEW_CHANGED_TEST_REPORT"
```

Use `verify` with the same inputs and the independently pinned report
and write to a fresh output. For each changed test file, the report
retains the exact before/after Git entry, both source states, selected
anchor relationships, separately scoped proposal references and
per-environment receipt observations. Proposal references are not
independent path counts. A missing file, symlink or wrong-type entry,
unavailable receipt and present file with zero associated outcomes all
remain distinguishable. Source and receipt states are reported
separately even when the receipt is absent.

For each Python version, the unique changed-path associated counts and
remaining global outcome counts reconcile to that environment's global
receipt denominator. Missing receipts remain unavailable; counts are
not pooled across environments or subtracted across reporting formats.
A changed test that reports passing outcomes does not establish
implementation coverage, complete test selection or independently
reproduced execution. The original full CI and all review gates remain
open. Include `tests_unit/test_issue160_cross_pr_changed_test_paths.py`
in the focused regression command above.
