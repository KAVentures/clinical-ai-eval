# Issue 160: controlled local parallel rehearsal

This is an experimental operational extension of the existing private
local rehearsal. It does not modify the mandatory CI matrix or authorize
partitioned execution as a release gate. It runs trusted reviewed pytest
code on the operator's machine. No clinical evidence is generated.

## Preconditions

First complete and retain a successful serial rehearsal using
ISSUE160_LOCAL_REHEARSAL.md. Independently retain the exact SHA-256
manifest pin and preserve its reference checkout. The baseline must
have matching observed timing, identity, and event profiles for the
serial baseline and every sequential partition. A partial or failed
rehearsal cannot supply the parallel experiment.

Provide one separate dedicated clone per partition. Every clone must
be at the exact pinned source commit and satisfy the raw tracked-byte,
mode, index flag, and clean status checks. Use separate Git metadata
directories; linked worktrees and overlapping roots are not supported.
On POSIX tracked hardlinks are refused. For example, with an approved
reference repository and outside its directory:

```bash
git clone --local --no-hardlinks "$REFERENCE" "$CLONE_1"
git -C "$CLONE_1" checkout --detach "$SOURCE_COMMIT"
git clone --local --no-hardlinks "$REFERENCE" "$CLONE_2"
git -C "$CLONE_2" checkout --detach "$SOURCE_COMMIT"
```

The checkouts, reference, sequential evidence directory, new output,
and private key must not overlap. The clone worktree bytes must match
the pinned Git blobs; platform-specific line-ending conversion may
cause refusal. Do not remove protections or force a dirty checkout to
pass. Prepare an appropriate dedicated checkout instead.

Use the same operator-held private identity key as the serial
rehearsal. Its commitment must match the independently retained
baseline. Use the approved Python interpreter and installed
dependencies; Python major/minor must match the previous profiles.
The explicit pytest plugin configuration is the same as the serial
tool. This does not establish equivalence of historical installed
dependencies, services, workload or operating system state.

The tests are trusted code. They can access machine resources,
credentials and key material with the operator's permissions.
Independent clone roots are not a process, credential or network
sandbox. Run only on an approved nonclinical test machine without
patient data or production credentials.

## Execute the concurrent experiment

```bash
python -m tools.issue160_parallel_rehearsal \
  --repository "$REFERENCE" \
  --baseline-directory "$SERIAL_WORKSPACE" \
  --baseline-manifest-sha256 "$SERIAL_PIN" \
  --key-file "$PRIVATE_KEY" \
  --directory "$NEW_PARALLEL_WORKSPACE" \
  --checkout 1 "$CLONE_1" --checkout 2 "$CLONE_2" \
  --workers 2 --timeout-seconds 7200 \
  --confirm-trusted-parallel-test-execution
```

The approved plan must contain two to eight partitions. Supply
exactly one clone for each; the concurrency limit is two to four
workers and cannot exceed the partition count. Each selected file is
passed as an individual argument to the existing trusted pytest run
primitive. The tool does not generate shell commands, fetch source,
install packages, create clones, modify refs, or upload artifacts.

Workers use isolated scratch directories and independent worktrees.
The same shared monotonic deadline bounds subprocess waits. Workers
whose remaining time is exhausted do not start a subprocess; timed-out
processes are reported distinctly from unstarted processes. Native
preflight, checkout checking, parsing and final verification may
extend the total command duration. The timeout is not a guarantee of
termination of arbitrary detached descendants.

After every worker, exact source and key boundary checks are
repeated. Unvalidated process outputs are not copied into the retained
workspace. Failure or missing profiles remain explicit; they do not
erase successful observations from other workers. Source or key drift
refuses manifest publication. Temporary cleanup is not secure erasure.

## Interpret timing observations

The retained monotonic interval starts at experiment dispatch and ends
after all worker calls and scratch cleanup finish. It includes local
source checks, process waits, scheduling, and profile validation and
publication. It excludes the earlier preparation of clones, preflight
and final comparison report generation. Every started worker has an
observed wait window relative to this origin, including process startup
and termination. These intervals are not CPU occupancy or proof of
simultaneous work.

The manifest reports:

- Experiment elapsed microseconds.
- Number of started processes.
- Sum of per-process wait-window lengths.
- Union of all wait windows, excluding time when none are observed.
- Time covered by at least two wait windows and peak overlap.
- Earlier serial baseline wall time and sum of earlier sequential
  partition session times, retained as historical observations.

The sum can exceed elapsed time. The union cannot. Adjacent half-open
windows do not overlap. The historical timings are not a controlled
counterfactual; differences in caches, runner capacity, subprocess
startup, fixtures, and external state matter. The experiment does not
report a measured speedup or authorize a CI change. For a meaningful
performance estimate, independently design repeated paired trials
with controlled conditions, comparable selection and outcomes, and
prespecified accounting for setup, queueing and execution time.

## Retained workspace and replay

The workspace contains one partition-NN directory per completed run,
each with canonical timing.json, identities.json, events.xml and
reconciliation.json. Missing profiles do not create an empty successful
run directory. Two canonical derived reports compare the observed
partitions to the independently pinned baseline and advisory plan:
timing-observation.json and identity-comparison.json.

The manifest parallel-rehearsal.json commits to each retained member,
the independently verified serial manifest, exact plan, requested worker
limit, observed run states and timing-window arithmetic. Absolute
checkout paths, raw test output and the operator key are not retained.
Keyed item pseudonyms and file names still require private custody.

Retain the printed digest independently. Verify later without the
worker clones or private key:

```bash
python -m tools.issue160_parallel_rehearsal_verify \
  --directory "$PARALLEL_WORKSPACE" \
  --manifest-sha256 "$PARALLEL_PIN" \
  --repository "$REFERENCE" \
  --baseline-directory "$SERIAL_WORKSPACE" \
  --baseline-manifest-sha256 "$SERIAL_PIN" \
  --confirm-private-custody --output "$NEW_VERIFICATION_JSON"
```

The recipient checks exact workspace bytes and the original sequential
receipt, replays canonical comparisons using native reference Git
objects, and independently recomputes the wait-window arithmetic.
The verifier does not rerun tests, authenticate the original process
measurement, inspect the original worker clones, or authenticate the key.

A valid receipt can remain inconclusive if profiles are missing or
inconsistent. Successful comparison of item identities, ordinary
phase outcomes and aggregate subtest counts does not establish test
semantic equivalence or clinical validity. Mandatory CI remains
unchanged.

## Regression scope

```bash
python -m pytest -q \
  tests_unit/test_issue160_parallel_rehearsal.py \
  tests_unit/test_issue160_local_rehearsal.py \
  tests_unit/test_issue160_rehearsal_checkout.py
```

Synthetic tests execute real local clones and pytest subprocesses,
exercise bounded concurrency and timeout handling, check exact
manifest reproduction, and reject tampered scope and claims. They
do not run or measure the full integration suite.
