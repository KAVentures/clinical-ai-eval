# Issue 160: private cross-candidate review queue

This Stage A tool joins the canonical cross-PR capability delta,
supplemental test assurance and complete changed-test-path comparison.
It does not replace the original independently pinned evidence, provider
scope assessment, source proposal review, or any clinical or governance
gate. Its output is a navigation queue, not a workflow engine or
an approval decision.

## Why this view exists

A reviewer can now compare independently replayed native packages and
test receipts across distinct main-target candidate PRs. However,
reviewing the entire selected mapping and the complete Git delta by
hand requires navigating several separate documents. This queue brings
those observations together while keeping different denominators explicit.

| Group | Task subject |
| --- | --- |
| current_requirement | Every requirement in the current native matrix |
| historical_requirement | Previously mapped requirement absent from the current matrix |
| candidate_path | Every exact changed candidate Git path |
| selected_anchor | Changed selected membership or links, or unavailable current anchor |
| test_path_environment | Changed or adverse/unavailable selected or whole-delta test path in a specific Python version |
| current_blocker | A current native or supplemental blocker label |
| historical_blocker | A prior blocker label no longer observed |
| independent_review | The current candidate's separate independent review obligation |

For example, a deleted test file is still an exact candidate-path
obligation. Its observations in each Python version remain distinct
from a retained file reporting zero outcomes. A requirement without
selected anchors remains a requirement task. The disappearance of a
previous blocker is not recorded as resolution. Passing test counts
cannot close any of these tasks.

Each task ID binds the exact review queue plan, group and subject.
Changing the frozen evidence produces new task identities. Links are
navigation edges between the same exact path or explicitly linked
current requirement anchors; they are not inferred code coverage,
clinical causality, task prerequisites, actual assignments or approval.
Counts in different task groups must not be added as independent clinical
cases or unique code changes. Proposed requirement review waves are
preserved, not turned into a clinical priority or a release schedule.

## Prepare the independent inputs

Use the original trusted local repository with all required immutable
objects, exact native packages and original minimized test archives.
Follow [ISSUE160_CROSS_PR_TEST_ASSURANCE.md](ISSUE160_CROSS_PR_TEST_ASSURANCE.md)
to produce the separately pinned:

- native plan, acceptance comparison and source handoff;
- previous and current native packages;
- previous and current fixed-roster supplemental test directories;
- supplemental test plan and cross-PR test assurance;
- complete changed-test-path report;
- capability delta plan and capability delta report.

Both comparisons must use exactly the same native package bytes and
capability matrices. Do not rebuild a nominally equivalent package or
substitute a newer archive. The cross-PR native acceptance contract is
still limited to independently retained main-target candidate evidence.
A stacked draft remains a separate software integration context.

## Freeze, capture and verify

Freeze the queue plan with the independent commitments; the freeze
operation records the pins and does not replay any native evidence.

```bash
python -m tools.issue160_cross_pr_review_queue freeze \
  --test-plan-sha256 "$TEST_PLAN_PIN" \
  --test-assurance-sha256 "$TEST_ASSURANCE_PIN" \
  --changed-tests-sha256 "$CHANGED_TESTS_PIN" \
  --capability-plan-sha256 "$CAPABILITY_PLAN_PIN" \
  --capability-delta-sha256 "$CAPABILITY_DELTA_PIN" \
  --confirm-private-custody --output "$NEW_QUEUE_PLAN"
```

Record the output digest separately. Capture with the exact original
inputs and plan, without replacement pins:

```bash
queue_args=(
  --repository "$LOCAL_REPOSITORY"
  --plan "$NEW_QUEUE_PLAN"
  --plan-sha256 "$QUEUE_PLAN_PIN"
  --native-plan "$NATIVE_PLAN"
  --native-acceptance "$NATIVE_ACCEPTANCE"
  --handoff "$SOURCE_HANDOFF"
  --previous-package "$PREVIOUS_PACKAGE"
  --current-package "$CURRENT_PACKAGE"
  --previous-test-directory "$PREVIOUS_TEST_DIRECTORY"
  --current-test-directory "$CURRENT_TEST_DIRECTORY"
  --test-plan "$TEST_PLAN"
  --test-assurance "$TEST_ASSURANCE"
  --changed-tests "$CHANGED_TESTS"
  --capability-plan "$CAPABILITY_PLAN"
  --capability-delta "$CAPABILITY_DELTA"
  --confirm-private-custody
)
python -m tools.issue160_cross_pr_review_queue capture \
  "${queue_args[@]}" --output "$NEW_QUEUE_REPORT"
```

All original evidence inputs are checked against the exact frozen
commitments. The complete changed-test report independently replays
the supplemental test assurance; the capability delta separately
replays its original matrix and native inputs. This deliberately
preserves the original canonical verifier contracts rather than trusting
retained summaries. Full replay may be expensive for large candidates.
It is an offline operator action with no network fetch or candidate
execution. The program refuses mismatched identities or commitments,
missing declared inputs and changed evidence. Verify a retained queue
with the same inputs and plan, `--report "$NEW_QUEUE_REPORT"`,
`--report-sha256 "$QUEUE_REPORT_PIN"` and a fresh output destination.

## Private review directory

The optional export makes the exact queue navigable in a spreadsheet,
without copying original packages, receipts or raw source into the
derived directory. It independently verifies the original queue inputs.

```bash
python -m tools.issue160_cross_pr_review_queue_directory prepare \
  "${queue_args[@]}" --queue "$NEW_QUEUE_REPORT" \
  --queue-sha256 "$QUEUE_REPORT_PIN" --directory "$NEW_PRIVATE_DIRECTORY"
```

The output roster is fixed:

| File | Contents |
| --- | --- |
| review-queue.json | Canonical exact review queue |
| review-tasks.csv | Task navigation, proposed role, reason and scoped evidence fields |
| navigation-links.csv | Exact task-to-task navigation IDs and relation |
| task-groups.csv | Separate task-group denominators |
| manifest.json | Independently retainable byte roster and semantic commitments |

All CSV cells use the existing spreadsheet formula guard. The canonical
JSON preserves exact original values. The output directory must be new
and outside all protected input paths. The manifest is written last
after readback, so an interrupted preparation cannot appear complete.
No files are overwritten or silently cleaned up.

A recipient without original native packages may inspect byte custody
and regenerate derived CSV views from the retained canonical queue:

```bash
python -m tools.issue160_cross_pr_review_queue_directory inspect \
  --directory "$NEW_PRIVATE_DIRECTORY" \
  --queue-sha256 "$QUEUE_REPORT_PIN" \
  --manifest-sha256 "$DIRECTORY_MANIFEST_PIN" \
  --confirm-private-custody --output "$NEW_CUSTODY_REPORT"
```

This checks exact byte consistency and derived navigation only. It
does not authenticate the manifest author or independently replay the
native evidence. To verify the original evidence again, run:

```bash
python -m tools.issue160_cross_pr_review_queue_directory verify \
  "${queue_args[@]}" --queue "$NEW_QUEUE_REPORT" \
  --queue-sha256 "$QUEUE_REPORT_PIN" --directory "$NEW_PRIVATE_DIRECTORY" \
  --manifest-sha256 "$DIRECTORY_MANIFEST_PIN"
```

Keep these reports, pins and navigation exports in approved restricted
storage. The tool does not encrypt data or determine who may access
it. Do not upload private evidence or derived views to public CI.

## Regression and qualification boundary

The focused workflow compiles the modules and runs their synthetic
integration and export tests on Python 3.9 and 3.12. It also reruns the
whole-candidate changed-test-path tests, including adversarial resealed
reports. These tests demonstrate software association and refusal
behavior, not actual clinical or provider attestation.

Full CI, exact source reconciliation, independent provider scope
review, security review, scientific validation and institutional
governance remain separate. The queue intentionally makes no claim
that any task has been assigned, reviewed or closed. It does not merge
branches, execute reruns, or alter the locked physician study.
