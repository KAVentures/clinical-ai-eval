# Native capability matrix and requirement review worklist

Issue #160 requires a complete evidence-backed capability matrix before
further assurance behavior is added. These operator tools project the
existing frozen checklist, developer-proposed mapping, citation extension,
exact source observations and combined CI receipt. They do not replace
those validators or establish implementation completeness.

## 1. Generate the native matrix

Start with the exact independently pinned private combined replay package
described in [ISSUE160_PRIVATE_NATIVE_REPLAY.md](ISSUE160_PRIVATE_NATIVE_REPLAY.md).
It must include the independently retained original combined observation,
not simply inputs from which a new assessment can be generated.

```sh
python -m tools.issue160_native_capability_matrix capture \
  --repository "$TRUSTED_REPO" --package "$PRIVATE_PACKAGE" \
  --manifest-sha256 "$MANIFEST_PIN" --package-sha256 "$PACKAGE_PIN" \
  --confirm-private-custody --output "$CAPABILITY_MATRIX"
```

The native combined assessor must reproduce the retained observation.
The exact source audit, extended master traceability and base/candidate
capability snapshots are then derived again from the trusted immutable
local Git objects and matched to the native report commitments.

The matrix retains every frozen master requirement, including:

- Original checklist text and section.
- Developer-proposed mapping kind, workflow, owner and remaining gap.
- Declared prerequisite IDs and deterministic review wave.
- Linked capability IDs and remaining qualification categories.
- Exact selected source paths, missing anchors and present test anchors.
- Exact dependency proposal PRs touching those selected paths.
- Separate unknown software and scientific maturity.
- Open independent review obligations.

It also includes every capability in the extended specification, even
capabilities not linked to any master requirement. Capabilities retain
their proposed owner, stage, remaining gate and selected artifact counts.
The unique selected artifact table includes exact base and candidate
Git entries, source status, linked capabilities, linked requirements
and exact dependency proposal path associations. Shared source paths
remain one unique artifact, with separate reference denominators.

### Interpreting source states

| Observed state | Meaning |
| --- | --- |
| no_selected_source_anchors | No anchor is mapped for this requirement |
| selected_anchors_unavailable | At least one mapped anchor is missing or of the wrong type |
| selected_anchors_present_on_base_and_candidate | The selected entries are identical |
| selected_anchors_present_with_candidate_changes | All selected entries are present, with changes from the reviewed base |

The reviewed base is the exact frozen main commit, not necessarily
the live main branch. A present identical entry is not proof of
working functionality. A changed present entry is not proof of a
completed capability. A missing selected anchor does not prove that
every alternative implementation is absent. An unanchored requirement
can be a real unmapped gap, external dependency, or process obligation.
Inspect the mapping kind and remaining gap; do not convert the state
to an implementation percentage.

The exact dependency proposal associations are limited to identical
path names. They do not infer ownership of neighboring files, semantic
equivalence, or the absence of overlap elsewhere. The separate branch
table retains the complete changed-path denominator, distinguishing
selected paths from other proposed paths.

The global CI and release payload observations refer to the exact
tested checkout. They are intentionally not allocated as passing tests
for individual requirements. Missing or adverse global evidence remains
visible. Even if the combined observation reports no blockers,
unanchored requirements and every independent qualification gate remain
open.

The matrix prints its digest. Retain the digest independently. Verify
with the same inputs and verify instead of capture, plus --report and
--report-sha256. Exit 0 means no reported combined integration blockers,
exit 3 means reported blockers, and exit 2 means invalid/unavailable
inputs. No exit code authorizes merging or clinical deployment.

## 2. Derive a complete advisory review worklist

```sh
python -m tools.issue160_native_capability_worklist capture \
  --repository "$TRUSTED_REPO" --package "$PRIVATE_PACKAGE" \
  --manifest-sha256 "$MANIFEST_PIN" --package-sha256 "$PACKAGE_PIN" \
  --matrix "$CAPABILITY_MATRIX" --matrix-sha256 "$CAPABILITY_MATRIX_PIN" \
  --confirm-private-custody --output "$CAPABILITY_WORKLIST"
```

The worklist recomputes the exact matrix and derives a source review
task for every master requirement, a qualification task for every
linked gate category, separate global checkout blocker tasks and
branch-level source review tasks. Every independent review scope
remains present even when no global integration blockers are reported.

The mapping's declared prerequisites determine review waves; a wave
does not claim that its prerequisites were completed or that its
review priority is clinically appropriate. Proposed role groups are
navigation aids, not actual reviewer assignments. Gate categories
preserve their own obligations and linked capability remaining gates.
A passing global CI job cannot close a task.

Use verify with the same inputs and independently retained report and
digest. Exit 0 means the worklist operation succeeded, not that any
task was completed. Use institutional authorization and independently
qualified reviewers to establish actual decisions. The worklist is
private and can contain source paths and project-sensitive information.

## 3. Optionally associate a separately retained pytest JUnit report

The current combined CI evidence reports whole jobs and acceptance
receipts, not individual pytest case execution. The optional importer
does not rewrite that historical evidence or claim it generated the
report. An independently authorized operator can obtain a separate
pytest JUnit report in an approved environment and retain the original
bytes and their independently stored SHA-256 digest. If appropriate
and authorized, a separate local test run may use:

```sh
python -m pytest tests_unit -q -o junit_family=xunit1 \
  --junitxml="$PRIVATE_REPORT"
```

Do not run an untrusted candidate or its tests merely to generate this
report. This command is an example of a separately authorized test
execution, not something the importer executes. Retain the actual test
invocation, environment, runner identity and checkout association using
your independent review process. Pytest xunit1 can supply explicit file
attributes; xunit2 commonly does not. No path is inferred from a
classname or a test name. Test metadata and raw reports may contain
private information; do not upload them to unapproved services.

Freeze the operator-declared association with the same exact matrix:

```sh
python -m tools.issue160_retained_pytest_report freeze \
  --matrix "$CAPABILITY_MATRIX" --matrix-sha256 "$CAPABILITY_MATRIX_PIN" \
  --raw-report-sha256 "$PRIVATE_REPORT_PIN" \
  --declaration operator_retained_local_report \
  --confirm-private-custody --output "$TEST_REPORT_PLAN"
```

The alternative declaration operator_retained_external_report describes
a separately retained external report. Neither declaration authenticates
its author or independently proves its checkout association.

```sh
python -m tools.issue160_retained_pytest_report capture \
  --repository "$TRUSTED_REPO" --package "$PRIVATE_PACKAGE" \
  --manifest-sha256 "$MANIFEST_PIN" --package-sha256 "$PACKAGE_PIN" \
  --matrix "$CAPABILITY_MATRIX" --matrix-sha256 "$CAPABILITY_MATRIX_PIN" \
  --plan "$TEST_REPORT_PLAN" --plan-sha256 "$TEST_REPORT_PLAN_PIN" \
  --raw-report "$PRIVATE_REPORT" --confirm-private-custody \
  --output "$TEST_ANCHOR_OBSERVATION"
```

The report parser enforces bounded UTF-8 XML, refuses DTD/entity
declarations, requires suite outcome counts to reproduce, and refuses
duplicate testcase identities or multiple outcomes for one case. Some
valid reports from other JUnit producers or repeated test executions
may be outside this deliberately narrow supported format. Do not edit
an independently retained report to make it pass the parser.

Every reported case is retained in one association denominator:
present selected test file, other test file, unavailable selected
test file, missing file attribute, or unsupported file attribute.
Only explicit canonical relative tests_unit/*.py paths are used.
Unmatched file names, test identities, failure messages and captured
output are not emitted. A selected path with no reported cases stays
visible. Reported passing, failing, errored and skipped counts remain
separate. No report establishes complete test selection or execution.

Per-requirement counts are reference counts: the same test file may be
linked to more than one requirement. They cannot be summed to calculate
the global case denominator. No case is automatically mapped to a
clinical endpoint or deemed sufficient for requirement qualification.
The independently retained raw bytes and matrix package must reproduce
the observation. Verify with verify and the same inputs plus the
retained report and digest.

## 4. Regression checks

```sh
python -m pytest -q \
  tests_unit/test_issue160_native_capability_matrix.py \
  tests_unit/test_issue160_native_capability_worklist.py \
  tests_unit/test_issue160_retained_pytest_report.py
```

The synthetic Git and CI fixtures exercise exact source associations
and report denominators. They are not actual clinical evaluation
results or evidence that the full issue has been delivered.
