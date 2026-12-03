# Issue 160: optional CI timing diagnostics

## Motivation and scope

The existing full self-test matrix remains the Stage A integration
gate. One observed successful Python 3.12 integration job on 3 December
2026 reported 12,090 passed tests, 75 skipped tests and 148 passed
subtests in 7,605.87 seconds. This is a historical runner observation
from workflow run 47110204251, not a general benchmark or a measured
speedup opportunity.

The existing outcome-event report is unchanged. Timing data is
separate operational telemetry and is not a clinical evidence object.
This increment does not split the required full CI suite or change
test selection, ordering, outcome retention, required checks, or
release acceptance. No parallel execution is scheduled by the planner.

## Capture a serial timing profile

Use the trusted reviewed checkout and an approved local environment.
Create a new private output path outside the source repository.
The timing plugin is explicitly opt-in:

```bash
python -m pytest tests_unit -q \
  -p tools.issue160_pytest_timing \
  --issue160-timing-profile "$NEW_PRIVATE_PROFILE" \
  --issue160-timing-source "$(git rev-parse HEAD)"
```

The existing minimized outcome-event plugin can run at the same time.
It retains its original XML format and denominators. A timing
publication failure must not change pytest's own exit status or
substitute for outcome retention.

The timing profile is an independently pinnable canonical JSON
envelope. Retain its printed or independently obtained envelope
digest. The plugin does not print the digest automatically; inspect
the JSON's sha256 field through an authorized local process and
retain it separately from the file.

Only these operational observations are retained:

- Python major/minor version and the supplied full source commit label.
- Observed collection completion, collected item counts, deselections,
  collection error report counts and pytest's exit status.
- Per-file setup, call and teardown phase report counts and summed
  durations in rounded integer microseconds.
- Session monotonic elapsed time, separately from summed phase time.
- Explicit unlocated item and phase counts when a safe canonical
  test-file path cannot be obtained.

Subtest durations are not added separately to the enclosing call
duration. A skipped setup may have no call report. These counts are
not counts of independent clinical cases or necessarily unique test
identities. No original node IDs, test names, parameters, tracebacks,
skip reasons, output, absolute source paths or environment variables
are recorded.

Timing is still private operational metadata. The JSON is not
encrypted; do not share outside the authorized repository environment.
The source commit is a supplied label, not a cryptographic execution
attestation. The planner verifies that the observed files exist as
regular source blobs in that exact local commit, not that the
execution actually used those blobs.

Distributed worker timing is unsupported. Incomplete, failed,
deselected or unlocated profiles remain valid observations but
cannot supply the advisory balance plan. Unsupported report shapes,
resource limit violations and unsafe output locations refuse the
diagnostic instead of publishing a partial timing profile.

## Optional existing CI matrix integration

The ordinary test jobs do not collect timing unless repository
variable ISSUE160_TIMING_DIAGNOSTICS is exactly 1. Enable it only
after authorizing operational telemetry retention for the repository.
The existing serial test command and required evidence steps remain
in place. A separate optional artifact named
issue160-operational-timing-PYTHON-RUN-ATTEMPT contains timing.json;
the upload is non-required, warns on missing output, and expires
after seven days. It is not an installed acceptance or pytest
outcome-evidence artifact.

## Generate a deterministic advisory partition

Use a successfully observed serial profile, its independent digest
and the exact source commit label:

```bash
plan_args=(
  --repository "$LOCAL_REPOSITORY"
  --source-commit "$SOURCE_COMMIT"
  --timing-profile "$RETAINED_PROFILE"
  --timing-profile-sha256 "$PROFILE_PIN"
  --shards 4
  --confirm-private-custody
)
python -m tools.issue160_advisory_test_balance capture \
  "${plan_args[@]}" --output "$NEW_PLAN"
```

The plan checks observed file membership in the exact local Git
tree and reconciles each file's observed setup and teardown counts
with its collected denominator. Call counts may be lower (for
example skipped setups). This is a conservative admissibility
check, not proof of exhaustive selection or absence of unusual
rerun/plugin behavior.

The longest-processing-time heuristic assigns each observed file
once to the lightest current partition, using collected counts and
stable partition IDs as tie-breaks. It records the largest single
file weight, the idealized lower bound on partition weights and
the largest proposed partition weight. These are arithmetic over
historical phase sums, not future runner wall-time predictions.
A long file cannot be subdivided by this whole-file heuristic.

Every tracked filename matching the default pytest discovery
patterns but absent from the observed profile stays visible.
Conversely an observed path outside those patterns is identified.
Filename patterns do not establish which files contain tests or
the effective pytest configuration. Even a profile without
deselection can represent an explicitly selected subset.

Reproduce the exact plan with verify, the same arguments,
--plan and --plan-sha256, and a new private output path.

## Assess later separately authorized observations

If the operator independently authorizes a rehearsal of the proposed
partitions, retain each resulting timing profile using the same
source label and Python version. Do not execute arbitrary shell
commands formed from source text. Pass the exact path roster as
individual arguments to an approved pytest process. Keep the
existing full CI requirement throughout the experiment.

```bash
python -m tools.issue160_advisory_test_observation capture \
  "${plan_args[@]}" --plan "$RETAINED_PLAN" \
  --plan-sha256 "$PLAN_PIN" \
  --shard-profile 1 "$PROFILE_1" "$PROFILE_1_PIN" \
  --shard-profile 2 "$PROFILE_2" "$PROFILE_2_PIN" \
  --output "$NEW_OBSERVATION"
```

Omitted shard profiles remain unavailable. Every supplied profile
must match its independent pin and exact source and environment
label. The report retains missing, unexpected and duplicated file
paths, per-file collected counts and phase count differences,
incomplete collection, errors, nonzero exit status, deselection
and unlocated observations. It distinguishes per-file timing
differences with matching denominators from incomparable counts.

The maximum observed shard session time is shown only when all
observed file and phase denominators match. It is not actual
simultaneous wall time: installation, queueing, contention and
shared fixture behavior may differ. Equal counts do not prove
equal test identities or outcomes. Repeated synthetic rehearsals,
full outcome evidence and independent review remain necessary
before changing the integration workflow.

Use verify with the same input profiles, independent observation
digest and a new output file. The report cannot authorize a
full-suite replacement or establish a measured speedup.

## Regression scope

```bash
python -m pytest -q \
  tests_unit/test_issue160_pytest_timing.py \
  tests_unit/test_issue160_advisory_test_balance.py \
  tests_unit/test_issue160_pytest_event_junit.py
```

The new tests exercise actual serial pytest subprocesses, a small
real Git checkout with separately executed advisory file groups,
private output constraints, failures and skips, malformed and
incomplete profiles, resource limits, stable allocations,
independent pin verification and the distinction between matching
denominators and outcomes. They do not measure performance of the
full integration suite or change its clinical claim boundaries.
