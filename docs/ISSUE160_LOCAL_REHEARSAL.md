# Issue 160: bounded local serial/partition rehearsal

This is an experimental Stage A operational workflow for assessing the
existing advisory test partition on trusted, independently reviewed
source. It does not replace the required integration CI, run clinical
studies, or authorize deployment. It executes ordinary trusted pytest
code on the operator's machine. It is not a sandbox.

## Preconditions

Use a dedicated local Git checkout, the approved Python interpreter
and installed development dependencies. The checkout must be at the
exact full source commit and contain only tracked regular files.
Untracked or ignored files (including local virtual environments and
generated caches), symlinks, gitlinks, skip-worktree and assume-unchanged
index entries are refused. Create virtual environments and output
directories outside the checkout. The verifier hashes the raw bytes
of each tracked file as a Git blob and checks executable modes on
POSIX; a clean filter or CRLF conversion must not hide a byte mismatch.

Use a fresh private, cryptographically random 32-byte identity key
as described in ISSUE160_PRIVATE_TEST_IDENTITY.md. The key must be
outside the checkout and owner-only on POSIX. Do not copy it into the
workspace or commit it. The reviewed source itself is trusted to run
with the operator's permissions; a malicious test can access machine
resources or the supplied key. There is no network isolation or
credential sandbox. Keep approved secrets and patient data out of
this environment.

## Execute a bounded sequential rehearsal

From a trusted installation of the tooling:

```bash
python -m tools.issue160_local_rehearsal \
  --repository "$DEDICATED_CHECKOUT" \
  --source-commit "$EXACT_COMMIT" \
  --key-file "$PRIVATE_KEY" \
  --directory "$NEW_PRIVATE_WORKSPACE" \
  --shards 4 \
  --timeout-seconds 14400 \
  --confirm-trusted-local-test-execution
```

This command actually executes tests. It first runs the observed
serial baseline over tests_unit, then creates the canonical advisory
whole-file partition from the retained timing profile. Only a
reconciled successful baseline can supply a plan. The requested
partition count must not exceed the number of observed files.

Each partition then runs sequentially in the same interpreter.
The command uses explicitly supplied pytest plugins and disables
automatic plugin loading, implicit PYTEST_ADDOPTS/PYTEST_PLUGINS,
PYTHONPATH and PYTHONHOME, and pytest's cache provider. Python bytecode
writes are disabled. The baseline and partitions use the same
controlled configuration, which may differ from mandatory CI.
No equivalence with the normal CI environment is assumed.

The timeout bounds subprocess waits across the sequential run;
additional source checks, parsing and verification can take time.
On POSIX a timed-out subprocess group is killed. This cannot guarantee
termination of arbitrary detached descendants, and on other platforms
only the direct process is killed. Timeout, missing profiles and
nonzero exit statuses are recorded distinctly. The runner does not
execute additional partitions after a timeout. It preserves any
validated earlier profiles. Source or key drift refuses manifest
publication.

Raw stdout, stderr and unchecked subprocess artifacts are not retained.
Temporary test outputs are staged outside the published workspace and
removed after the run. This cleanup is not secure erasure. Only
validated canonical profile observations are copied into a new private
workspace. There is no automatic upload. The operator must authorize
private storage and transport.

## Retained workspace

A completed observed run has four files in its named directory:

- timing.json — aggregate per-file phase durations and counts.
- identities.json — private keyed test observations.
- events.xml — the original canonical minimized outcome-event format.
- reconciliation.json — deterministic three-profile reconciliation.

The baseline directory is baseline; partition directories are
partition-01, partition-02 and so on. A successfully planned
rehearsal also retains plan.json, timing-observation.json and
identity-comparison.json. The latter reports missing or changed
observed item identities and ordinary phase observations, not
individual subtest identities.

The manifest rehearsal.json is published last, with exact byte
commitments for every retained member, source checkout observations,
run states, derived receipt pins and explicit limitation flags.
Retain its envelope SHA-256 through an independent channel. The
command prints this digest on publication. Exit status zero means
all observed comparisons match; status two means unavailable or
inconclusive. A failed baseline can still have a valid retained
workspace. If the manifest is absent, do not interpret a partial
workspace as a finished rehearsal.

## Verify without test execution or key access

```bash
python -m tools.issue160_local_rehearsal_verify \
  --directory "$RETAINED_WORKSPACE" \
  --manifest-sha256 "$INDEPENDENT_MANIFEST_PIN" \
  --repository "$DEDICATED_CHECKOUT" \
  --confirm-private-custody \
  --output "$NEW_VERIFICATION_JSON"
```

This command refuses extra or missing members, symlinks, invalid
sizes, changed byte commitments, altered canonical envelopes and
inconsistent run states. It repeats the exact checkout observation
and reproduces the profile reconciliation, advisory plan and both
derived comparison reports. It does not invoke pytest or need the
private key. It checks consistency of the retained process status
with the profiles, not the authenticity of the original execution.
Successful verification of an inconclusive rehearsal remains
inconclusive.

The maximum observed partition session time does not measure actual
parallel wall time. This sequential rehearsal cannot establish a
parallel speedup. Matching keyed item identities and ordinary
report outcomes do not establish equal test semantics, individual
subtest behavior, shared fixture side effects, environment identity,
or exhaustive repository selection. Do not substitute this report
for full CI, review, or clinical qualification.

## Focused regression verification

```bash
python -m pytest -q \
  tests_unit/test_issue160_rehearsal_checkout.py \
  tests_unit/test_issue160_local_rehearsal.py \
  tests_unit/test_issue160_pytest_private_identity.py \
  tests_unit/test_issue160_private_profile_reconciliation.py \
  tests_unit/test_issue160_private_test_comparison.py
```

The tests execute small synthetic trusted Git checkouts using actual
pytest subprocesses. No private real-world data, clinical cases,
operator keys, or network-dependent full suite is required.
