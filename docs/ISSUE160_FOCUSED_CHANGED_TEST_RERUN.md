# Focused local changed-test follow-up

The native changed-test evidence report associates exact changed
test files with minimized CI receipts for the original candidate.
It distinguishes unavailable receipts, missing source, zero observed
outcomes, skips, adverse outcomes and successful reported outcomes.

The follow-up workflow allows an operator to explicitly select
present changed tests for a local rerun. It never substitutes the
local result for the full CI attempt.

## Prepare a review worklist

Retain the original native changed-test report and independently
obtained envelope digest. Before using it for an execution decision,
reproduce it with the original native evidence, package, review
journal and supplemental CI archives using the changed-test evidence
verify command. This worklist checks the retained report's digest
and selected structural relationships; it is not native replay.

```bash
report_args=(
  --report "$CHANGED_TEST_REPORT"
  --report-sha256 "$CHANGED_TEST_REPORT_PIN"
  --confirm-private-custody
)
python -m tools.issue160_changed_test_rerun_plan worklist \
  "${report_args[@]}" --output "$NEW_WORKLIST_JSON"
```

Every changed test path remains visible. Categories describe the
retained observations in a fixed order, not a clinical risk score:
source unavailable; adverse outcomes; missing or zero observations;
skipped outcomes; global job not successful; passing observations only.
A passing local path association does not establish passing full CI.

The plan accepts a bounded list of explicit whole-file selections.
It does not choose tests for you, infer code coverage, interpret node
selectors or automatically select a requirement's tests.

For example, the following is synthetic operator input:

```json
{
  "selections": [
    {
      "path": "tests_unit/test_example.py",
      "reason": "Independent follow-up requested for this changed file"
    }
  ]
}
```

Only present regular changed test paths are eligible. Unmapped changed
test paths may be selected. Missing or wrong-type source is still a
review obligation, but cannot be executed through this plan.
Do not place patient data or secrets in operator reasons.

```bash
python -m tools.issue160_changed_test_rerun_plan freeze \
  "${report_args[@]}" --spec "$EXPLICIT_SELECTION_JSON" \
  --output "$NEW_RERUN_PLAN"
```

Record the plan digest independently. Verify the plan using the same
report and the retained plan and digest before authorizing execution:

```bash
plan_args=(
  "${report_args[@]}"
  --plan "$RERUN_PLAN" --plan-sha256 "$RERUN_PLAN_PIN"
)
python -m tools.issue160_changed_test_rerun_plan verify \
  "${plan_args[@]}" --output "$NEW_VERIFIED_PLAN"
```

## Explicitly execute in an approved disposable environment

**This runs repository code with the local user's permissions.**
The tool is not a security sandbox. Never run untrusted candidate code
on a workstation that contains credentials, patient records or other
sensitive material. Use an independently reviewed, disposable
environment with approved network and filesystem isolation, an already
installed trusted interpreter and dependencies, and a trusted Git
checkout containing the exact synthetic merge.

The tool does not clone, fetch, install, check out, or change Git refs.
The operator prepares the checkout beforehand. Its HEAD must equal the
original pinned synthetic merge commit, with exact parents and tree.
The checkout must be clean including untracked files; index flags
that hide changes (assume-unchanged or skip-worktree) are refused.
Selected regular files are independently checked against exact Git
blob bytes and executable mode, with per-file and aggregate limits.
The preflight is repeated after the subprocess exits or times out.

Clean Git status is not proof of a trusted environment: ignored files,
local configuration, imported packages and dependencies can still
affect execution. No secret-bearing environment is safe simply because
a minimized set of environment variables is passed to the subprocess.

```bash
python -m tools.issue160_local_focused_test_rerun \
  "${plan_args[@]}" --repository "$TRUSTED_DISPOSABLE_CHECKOUT" \
  --confirm-trusted-test-code --confirm-isolated-environment \
  --timeout-seconds 300 --output "$NEW_LOCAL_RERUN_RECEIPT"
```

The timeout is bounded to 1–3600 seconds. The command invokes pytest
with exact selected file arguments, an explicit root directory and
the existing minimized outcome-event plugin. There is no shell
interpolation. The temporary home and report are outside the checkout.
The tool discards stdout/stderr and removes its temporary directory.
Test code itself may write files or launch processes; the environment
must be isolated externally. Timeout handling is not a containment
guarantee, especially for subprocesses on non-POSIX platforms.

The local receipt records a completed process exit status or timeout,
exact source commitments and minimized observed outcome counts if
available. Missing evidence is not a passing receipt. A successful
exit must have a nonempty consistent event report. Test failure or
timeout may produce a valid adverse/unavailable receipt.

Exit codes: 0 is a completed zero-exit invocation with retained
consistent event evidence; 3 is a recorded non-success or timeout;
2 means input, execution-boundary or retention failure. None of these
codes constitutes clinical validation or a full CI qualification.

## Offline receipt inspection

Retain the local receipt and its digest independently. An authorized
reviewer can check its plan and report commitments, source Git blobs,
minimized event summary and denominator consistency without invoking
any test code. The current worktree need not be checked out at the
original candidate for this read-only source-object inspection.

```bash
receipt_args=(
  "${plan_args[@]}"
  --repository "$TRUSTED_REPO_WITH_PINNED_OBJECTS"
  --receipt "$LOCAL_RERUN_RECEIPT"
  --receipt-sha256 "$LOCAL_RERUN_RECEIPT_PIN"
)
python -m tools.issue160_local_rerun_inspection inspect \
  "${receipt_args[@]}" --output "$NEW_INSPECTION_JSON"
```

The inspection does not authenticate the recorded local invocation,
independently reproduce execution, or replay the discarded raw event
report. Matching interpreter minor versions do not prove identical
dependencies, platforms, configuration or test selection. Counts
are compared descriptively only when original and local observations
use the same outcome-event format. Legacy JUnit testcase-element
counts are never subtracted from event counts. There is no matched
testcase identity or inferred regression cause.

Use verify with the same inputs and the retained inspection document
and independently obtained digest for exact inspection reproduction.

## Private review navigation

```bash
python -m tools.issue160_local_rerun_review_export capture \
  "${receipt_args[@]}" --format html --output "$NEW_LOCAL_REVIEW_HTML"
```

The same command supports paths (one row per selected path) and
task-links (one row per distinct path and existing review context
task). Outputs show original and local counts separately; missing
counts remain unavailable. Signed count differences are descriptive
only and are omitted where denominators cannot be compared.

The HTML is offline, static and escaped. No source text, operator
reason, testcase name or raw log is rendered. The CSV guard reduces
accidental formula execution; import it as text without automatic
formula evaluation. All outputs contain private project metadata
and are not encrypted.

Verify the export using the same inputs, format, --export and
--export-sha256 (exact byte digest), and a new private output path.
No journal event is appended and no task or requirement is closed.

## Focused software checks

```bash
python -m pytest -q \
  tests_unit/test_issue160_changed_test_rerun_plan.py \
  tests_unit/test_issue160_local_focused_test_rerun.py \
  tests_unit/test_issue160_local_rerun_inspection.py \
  tests_unit/test_issue160_local_rerun_review_export.py
```

Tests use synthetic Git repositories, actual local subprocess
invocation and minimized synthetic observations. They do not measure
clinical safety or independently authorize an integration decision.
