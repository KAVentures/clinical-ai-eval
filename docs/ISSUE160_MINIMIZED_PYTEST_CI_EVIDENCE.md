# Minimized Python CI test-matrix evidence

The combined issue #160 acceptance workflow originally recorded whole
CI jobs and installed-wheel acceptance receipts. These additional
operator tools associate minimized pytest outcomes with exact tracked
test files. The existing seven-job CI contract remains in place.
No raw JUnit XML, failure traceback, test case name or captured test
output is uploaded by the new artifact-retention steps.

The tools do not authenticate GitHub, independently reproduce test
execution, establish complete test selection or qualify clinical use.

## 1. Capture on the existing Python matrix

The existing Python 3.9, 3.11 and 3.12 test jobs run the full suite
using the opt-in issue160 outcome-event reporting plugin. The plugin
observes pytest's public collection and runtest report hooks without
changing test selection, test execution or pytest's own outcome.
The standard pytest terminal summary and exit code remain authoritative
for the test step. The intermediate event XML contains synthetic
sequence identifiers and explicit safe relative test-file attributes.
It is not the standard pytest xunit1 JUnit report.

This distinction is necessary because pytest 9 can include successful
subtest reports in its standard JUnit suite counts without emitting
one testcase element for each subtest. It can also represent call
and teardown failures using different aggregate and element denominators.
The strict importer correctly refuses such mismatches. Do not repair
suite totals by inventing missing passing records, disable subtests,
skip tests, or mark the retention step continue-on-error.

The plugin emits one event record for each call report, each reported
subtest, and each skipped or failed setup, teardown or collection phase.
Successful setup, teardown and collection phases are not counted as
tests. A call and its subtests or teardown failure can contribute
multiple event records. Consequently, reported event counts are **not
unique collected tests** or a measure of test selection. Subtest
parameters, original test identities, failure messages, captured output,
timestamps and hostnames are not emitted in the event XML. Only the
minimized JSON receipt is uploaded.

Legacy standard JUnit reports remain supported by the existing strict
parser and version-one receipt schema. New canonical event XML is
distinguished by the version-two receipt schema and its explicit
report_format and event_kind_outcome_counts fields. The existing
reported_case_count field counts report records, not unique test
identities; read the report format before interpreting the denominator.
The new CI retention command requires the canonical event format.
No legacy receipt bytes are rewritten.

After the pytest step completes successfully or fails, a main-target
pull-request job attempts to capture a minimized receipt. The
runner identity is bound to the exact PR event, repository ID,
run ID, attempt, base/head parents, checked-out merge commit and
tree. The receipt also records its declared Python matrix environment.
The capture checks the actual Python interpreter's major and minor
version.

The artifact's name is:

```text
issue160-pytest-<python-version>-<run-id>-<run-attempt>
```

It contains only pytest-summary.json. The file includes the exact
raw report byte digest and size, canonical checkout identity,
complete tree and tracked test path roster digests, and aggregated
outcomes. Test path names are drawn from the Git checkout, never from
unmatched raw report file attributes. The XML parser does not infer a
file path from a class name or test name.

The retained summary distinguishes passed, failed, errored and skipped
report records. Version-two event receipts also reconcile these totals
by call, subtest, setup, teardown and collection event kind. All counts reconcile to the observed suite denominators. An
unmatched file attribute or one naming an unavailable tracked source
is counted in a separate association category. No raw case identities
or traceback text are retained. The receipt does not prove that the
workflow ran, that all intended tests were collected, or that the
reported data is correct.

The original full-suite step still determines the primary test outcome.
A retention or upload failure is visible as a CI step failure. Older
attempts lacking these supplemental steps are not rewritten to appear
successful or failed on the new evidence requirement.

## 2. Collect exact retained metadata and archive bytes

Use the existing independently pinned private combined evidence
package and capability matrix described in
[ISSUE160_PRIVATE_NATIVE_REPLAY.md](ISSUE160_PRIVATE_NATIVE_REPLAY.md)
and [ISSUE160_NATIVE_CAPABILITY_MATRIX.md](ISSUE160_NATIVE_CAPABILITY_MATRIX.md).
The package must retain the exact attempt's full job and artifact
metadata, including any supplemental test receipt artifacts.

Obtain the exact artifact archives from an independently authorized
source. Keep only the relevant archives in a separate approved private
directory. Rename the downloaded outer files to the following names
without changing their bytes:

| Local archive | Exact retained environment |
| --- | --- |
| pytest-3.9.zip | Python 3.9 |
| pytest-3.11.zip | Python 3.11 |
| pytest-3.12.zip | Python 3.12 |

An absent archive is a legitimate incomplete observation. Do not
substitute a different attempt or regenerate a ZIP from extracted
contents. The provider's exact archive digest commits to the original
bytes. Verify authorization before collecting or transferring any
artifact.

```sh
python -m tools.issue160_ci_pytest_matrix assess \
  --repository "$TRUSTED_REPO" --package "$PRIVATE_PACKAGE" \
  --manifest-sha256 "$MANIFEST_PIN" --package-sha256 "$PACKAGE_PIN" \
  --matrix "$CAPABILITY_MATRIX" --matrix-sha256 "$CAPABILITY_MATRIX_PIN" \
  --archives "$PYTEST_ARCHIVE_DIR" --confirm-private-custody \
  --output "$PYTEST_MATRIX_OBSERVATION"
```

The operator tool checks all supplied archives against the exact
artifact names, provider run identity and archive digest. It does
not extract ZIP members to the filesystem. Each supplied archive
must contain exactly one bounded regular JSON member. The exact
retained test, receipt-retention and upload step order is checked,
and the receipt must match the corresponding Python version, exact
checkout and local Git tree.

The entire underlying native capability matrix must also reproduce.
Each environment is represented separately:

- not_observed: no matching artifact metadata was retained;
- archive_not_supplied: matching metadata was retained but the exact
  archive bytes were not supplied;
- receipt_reconciled: the retained archive and its minimized receipt
  match the declared metadata and exact source roster.

A failed or unfinished test job remains adverse even when an archive
can be reconciled. A successful test step contradicting reported
failures, errors or an empty reported suite is refused. A historical
attempt without supplemental artifacts remains incomplete for this
optional evidence layer. Expired artifacts, malformed or conflicting
metadata and invalid bytes are refused rather than silently replaced.

The matrix observation associates each selected test path with each
environment's reported counts. Null means no available path
observation; zero means a reconciled receipt reported no cases for
that tracked path. Counts from different Python versions are not
summed into one independent case denominator. Requirement-level
path references overlap and do not establish clinical coverage.

Exit 0 means the supplemental observations were reconciled and the
declared test jobs report success. Exit 3 means supplemental evidence
is incomplete or adverse. Exit 2 means invalid/unavailable inputs.
These codes do not authorize deployment or requirement closure.
Verify using verify instead of assess, the same arguments and the
independently retained report and digest.

## 3. Optional independent raw report replay

Normal CI uploads only the minimized receipt. Raw XML may not be
available afterwards; the tool does not acquire it. If an authorized
operator has separately retained the exact original raw bytes, those
bytes can be replayed against the minimized receipts. A new run or
reconstructed report is not a substitute for the original bytes.

Create a private JSON object mapping only explicitly available Python
versions to independently retained raw report digests:

```json
{
  "3.12": "<independently retained exact raw JUnit SHA-256>"
}
```

The digest must match the corresponding minimized receipt. Place the
exact original XML in a separate private directory named
pytest-3.12.xml, pytest-3.11.xml or pytest-3.9.xml as applicable.
The directory must contain exactly the explicitly selected reports.
Do not place raw reports or private note contents in Git.

```sh
python -m tools.issue160_ci_pytest_raw_replay freeze \
  --observation "$PYTEST_MATRIX_OBSERVATION" \
  --observation-sha256 "$PYTEST_MATRIX_OBSERVATION_PIN" \
  --raw-pins "$INDEPENDENT_RAW_PINS" --confirm-private-custody \
  --output "$RAW_REPLAY_PLAN"
```

All raw byte commitments and size limits are checked before replay.

```sh
python -m tools.issue160_ci_pytest_raw_replay capture \
  --repository "$TRUSTED_REPO" --package "$PRIVATE_PACKAGE" \
  --manifest-sha256 "$MANIFEST_PIN" --package-sha256 "$PACKAGE_PIN" \
  --matrix "$CAPABILITY_MATRIX" --matrix-sha256 "$CAPABILITY_MATRIX_PIN" \
  --archives "$PYTEST_ARCHIVE_DIR" \
  --observation "$PYTEST_MATRIX_OBSERVATION" \
  --observation-sha256 "$PYTEST_MATRIX_OBSERVATION_PIN" \
  --plan "$RAW_REPLAY_PLAN" --plan-sha256 "$RAW_REPLAY_PLAN_PIN" \
  --raw-reports "$PRIVATE_RAW_DIRECTORY" --confirm-private-custody \
  --output "$RAW_REPLAY_OBSERVATION"
```

The full minimized observation is independently replayed before the
original raw XML is parsed again. The regenerated runner receipt
must match the exact retained receipt digest, not just its aggregate
counts. Environments without supplied XML remain explicit; an exact
replay of one report is not a replay of every environment. The
result contains digests and counts, never raw XML. Exact raw report
replay still does not authenticate the original runner or prove
that tests actually executed.

Use verify with the same arguments, retained report and digest.

## 4. Compare two retained candidate observations

The transition tool can compare two independently retained native
pytest matrix observations. Prepare separate private descriptors,
each containing absolute paths and independently stored exact pins:

```json
{
  "observation": "/private/previous/pytest-observation.json",
  "observation_sha256": "<retained pytest observation digest>",
  "matrix": "/private/previous/capability-matrix.json",
  "matrix_sha256": "<retained native matrix digest>",
  "package": "/private/previous/combined-package.zip",
  "package_sha256": "<retained exact package digest>",
  "manifest_sha256": "<retained package manifest digest>",
  "archives": "/private/previous/pytest-archives"
}
```

Use the actual independently retained paths and digests for each
observation; the example placeholders are not valid input. Both
descriptors must be replayable using the same trusted local Git
repository. A different repository or PR is refused. Within one run,
a changed tested checkout or reversed attempt order is refused.
Different runs can be compared in an explicitly declared order, but
that order does not establish chronology.

```sh
python -m tools.issue160_ci_pytest_transition capture \
  --repository "$TRUSTED_REPO" \
  --previous-inputs "$PREVIOUS_DESCRIPTOR" \
  --current-inputs "$CURRENT_DESCRIPTOR" \
  --confirm-private-custody --output "$PYTEST_TRANSITION"
```

The tool compares exact selected test path rosters and their Git
entries, distinguishing added, removed, unchanged, changed and
unavailable selected sources. Report availability and count changes
are compared separately for each Python environment. The count delta
is null if either observation is unavailable. An identical count or
identical reported denominator does not establish that the same cases
were selected or executed, especially because case identities are
intentionally omitted from minimized artifacts.

When one side uses legacy JUnit testcase records and the other uses
pytest outcome-event records, the reporting bases differ. The
version-two transition preserves both sets of counts but emits
different_report_formats and no numerical count delta. When both sides
use the same reporting basis, descriptive differences may be shown;
that still does not establish identical test identities or selection.
Legacy-only transitions keep their original schema and encoding.

The report retains both sets of checkout-wide blockers and per-
requirement selected test path navigation. It does not declare that
an earlier failure has resolved, transfer earlier test success to a
new candidate, infer clinical regression causation or close any task.
Use verify with the same inputs and the independently retained
transition report and digest.

## 5. Regression checks

```sh
python -m pytest -q \
  tests_unit/test_issue160_ci_pytest_matrix.py \
  tests_unit/test_issue160_ci_pytest_raw_replay.py \
  tests_unit/test_issue160_ci_pytest_transition.py \
  tests_unit/test_issue160_pytest_event_junit.py \
  tests_unit/test_issue160_pytest_event_integration.py
```

These synthetic fixtures check exact Git and attempt binding, strict
archive rosters, privacy minimization, outcome denominators, missing
reports, raw report replay and historical comparisons. They do not
provide clinical evaluation evidence or attest a real CI runner.
The combined integration CI must still pass.

The staged preflight additionally runs the actual pytest event-plugin
regressions on Python 3.9, 3.11 and 3.12. Pytest 9 native subtest
regressions run where that version is installed; ordinary report,
collection, phase and privacy regressions run on all three versions.
