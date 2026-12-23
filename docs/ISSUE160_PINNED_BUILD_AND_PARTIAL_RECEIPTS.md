# Issue 160: pinned build toolchain and exact original receipt scope

This continuation of Stage A is limited to release engineering and
source/evidence reconciliation. It preserves all original full CI
requirements, frozen candidate heads and the locked clinical study
protocol. It does not independently approve a release, model,
clinical workflow, or deployment.

## Historical original regression contracts

The final historical regression group, PR #168, passed all 278
selected item observations. Both original and successor executions
exited successfully, verified their exact worktree boundaries, and
reported 278 passing calls. Neither missing nor extra test identities,
nor changed outcomes, were observed.

The complete [historical campaign](https://github.com/KAVentures/clinical-ai-eval/actions/runs/47319202774)
now has seven successful jobs and 735 matching item-context observations
per side across the five original PR contexts. This includes 734
passing and one consistently skipped test. It is not a denominator of
unique independent clinical observations or complete software coverage.

## 1. Build-tool byte lock

The first controlled two-directory build used an observed version
roster, not independently retained wheel bytes. The follow-up
[pinned runner campaign](https://github.com/KAVentures/clinical-ai-eval/actions/runs/47328207826)
resolved the same six exact versions and inspected each downloaded
wheel using the native dependency wheel and RECORD parser. It retained
an exact build-only lock before either runner acquired its build
tools. The two build jobs independently downloaded the exact locked
wheels using hash-restricted requirements, installed them locally
without an index, checked the stopped selected build-tool bytes,
built the exact frozen source and checked the selected stopped
build-tool bytes again.

The retained version specification is
[issue160/frozen-build-toolchain-versions.json](issue160/frozen-build-toolchain-versions.json).
The retained byte lock is
[issue160/frozen-build-toolchain-lock.json](issue160/frozen-build-toolchain-lock.json).
Its independent envelope pin is:

`65b4af4c529d9b27177b097a513d23dec77bfe009372f561cdc9c9b67af1b711`

| Distribution | Version | Observed wheel bytes |
| --- | --- | ---: |
| build | 1.6.1 | 31,179 |
| packaging | 26.4 | 140,049 |
| pip | 26.3 | 1,950,951 |
| pyproject-hooks | 1.3.3 | 10,724 |
| setuptools | 84.2.1 | 876,263 |
| wheel | 0.48.0 | 33,320 |

The lock is scoped to the observed CPython 3.12.16 Linux x86_64
target and exact base executable bytes. It does not establish
the authenticity of the Python binary, its linked libraries, the
OS or the toolchain publishers. Pure-Python wheel scope is explicit.
The application release manifest and original clinical release
approval remain separate.

### Operator use

To generate an exact hash-restricted requirements file from the
retained lock, use a fresh output outside the lock and wheelhouse:

```bash
python -m tools.issue160_build_toolchain_lock requirements \
  --lock docs/issue160/frozen-build-toolchain-lock.json \
  --lock-sha256 "$INDEPENDENT_BUILD_LOCK_PIN" \
  --confirm-private-custody --output "$NEW_BUILD_REQUIREMENTS"
```

With a trusted index, explicitly authorized network access and a
fresh wheel-only directory, acquire the exact wheel bytes. The
requirements file contains only bounded distribution names, exact
versions and SHA-256 hashes, never URLs, shell expressions, extra
indexes or unpinned dependencies.

```bash
python -m pip --isolated download --only-binary=:all: --no-deps \
  --require-hashes --dest "$FRESH_BUILD_WHEELHOUSE" \
  -r "$NEW_BUILD_REQUIREMENTS"
```

Verify the exact wheelhouse before considering installation. Install
only in a separately authorized disposable environment with no
patient data or secrets, using the existing workflow as the reference
for the offline installation procedure. Observe the stopped build
environment before and after the build:

```bash
python -m tools.issue160_build_toolchain_lock observe \
  --wheelhouse "$FRESH_BUILD_WHEELHOUSE" \
  --lock docs/issue160/frozen-build-toolchain-lock.json \
  --lock-sha256 "$INDEPENDENT_BUILD_LOCK_PIN" \
  --installed "$STOPPED_BUILD_INSTALLATION_ROOT" \
  --confirm-private-custody --output "$NEW_BUILD_TOOL_OBSERVATION"
```

The observation refuses unexpected or altered wheel bytes and
retains adverse installed payload states, unowned bootstrap roots
and unexpected startup hooks. An approved namespace startup hook,
generated installer metadata and bytecode are not equivalent to
verified runtime integrity. Compare reports only within the exact
retained scope. An observed hash is not independent publisher
approval; authorize builds separately.

## 2. First pinned independent-runner result

Both focused regression environments, the wheel-lock freeze job,
both independent runner jobs and the comparison job passed.
The selected source, environment and build-tool boundary
commitments agreed. Both application wheels contained 550 identical
logical members and matched 544 exact selected Git source blobs.

The actual source-free commitments are retained in
[issue160/pinned-build-47328207826](issue160/pinned-build-47328207826/).

| Commitment | Exact SHA-256 |
| --- | --- |
| Plan | `aaa63e53345925f40d774f079017c4ed2be32df6990cd459449852eb6114c310` |
| First runner | `6a6c76bc6bd90e5d3664cd8c87866b3b6f8cf14a0b89192b7e9763e9f29ce6ea` |
| Second runner | `be0ff9bc2f5869232588b16bc309ba2690170f9580c6249be5c67af1c5f956c3` |
| Comparison | `848f81d78f9a409f3f6f96bcfe26fe21aebfee4fb93e68cd243ce8a2297ba12b` |
| Both output wheels | `5a2ab7344504d4f4fb30c8364cb7df671a83ea029b431978fe2256174a61d2b9` |

Each output wheel was 1,826,981 bytes. The previous same-run
two-directory experiment produced a different archive hash despite
the same logical member commitment. Its selected ZIP metadata
commitment also differs. Do not equate the two output archives.
The current comparison is stronger about the selected build-tool
wheel roster, but neither result establishes universal deterministic
builds or recovery of the original historical wheel.

## 3. Distinct-run reproduction

The revised workflow must use the exact previously retained
wheel-byte lock, not simply resolve the six versions again.
It downloads by hash, reconstructs the lock and refuses a different
lock pin. It freezes a new workflow-run scope and repeats the
two independent runner builds.

The history comparator independently replays the prior and current
source-free campaign envelopes using their separately retained
plan, first-runner, second-runner and comparison pins. It requires
different declared workflow run IDs and disjoint campaign pins.
All four previous/current runner pair combinations are inspected
for exact archive, logical member, ZIP metadata, selected source,
environment and build-tool boundary commitments. A negative
within-run or between-run observation remains visible even if the
report-producing workflow succeeds.

This is replay of retained summaries, not reconstruction of original
runner execution or original wheel bytes. Raw wheelhouse and full
installed environment custody remain separate. The independent
provider job identities and publisher authenticity are not established
by the summaries.

### Actual distinct-run result

[The distinct-run campaign](https://github.com/KAVentures/clinical-ai-eval/actions/runs/47352848155)
passed all six jobs. Both original and new runner pairs reproduced
the exact same 1,826,981-byte application archive with SHA-256
`5a2ab7344504d4f4fb30c8364cb7df671a83ea029b431978fe2256174a61d2b9`.
All four cross-run comparisons matched every selected commitment.
The history report reproduced byte-for-byte, with no history
blockers. The focused history regressions passed in both Python
3.9 and 3.12.

The new source-free campaign is retained in
[issue160/pinned-build-47352848155](issue160/pinned-build-47352848155/).
The corresponding [history observation](issue160/pinned-build-history-47328207826-47352848155.json)
has independently recorded SHA-256
`ae233e1fa67e6fba818bf4fc11d00f778d6d1bae207dd97f92c971f4adea5698`.

| Commitment | SHA-256 |
| --- | --- |
| New run plan | `89a00069b6e0f3ce0827867951d8b26ea528b6f3956e07051a2e0475b8ce6cab` |
| New first runner | `082aaf713d74ceb2dec57e8969bb1809b8979954af68c2fb48b3b3c730aa6c94` |
| New second runner | `dabed38a2d5e90b63d6e52d3de29e798248670d3d0a78b3ef2794fcea2faf65b` |
| New within-run comparison | `69e5c957540005800b6767d3706653808fb3775d554f61b33b11069e5d78fe47` |
| History plan | `5fe49f4e7aa1ab52c0dfe718c17b80f56ddb170b7bc2d961f8fca5588281e53b` |

This result does not establish cross-platform reproducibility,
publisher authenticity, original historical release identity or
clinical qualification.

## 4. Selected original #181 CI receipts

The historical native source audit for #181 already independently
reproduced. At the current checkpoint, six of the seven required
full CI jobs had passed; Python 3.9 was still running. The five
available original archive IDs and provider SHA-256 digests were
retained before new acquisition in
[issue160/frozen-partial-receipts-181.json](issue160/frozen-partial-receipts-181.json).

The separate selected review requires the exact original #181
merge checkout and native audit commitment, canonical provider
collection, all three original installed/citation/payload archives,
and the two explicitly selected original pytest archives. The
artifact ID and original bytes must match each separately retained
commitment before native release claim interpretation. The existing
canonical source, release-identity and test receipt validators are
reused. A later appearing Python 3.9 archive is recorded as
unselected, not silently interpreted as part of this frozen review.

The selected report preserves both the live required-job outcomes
and selected receipt integrity. A missing unselected receipt is
not a zero-test result. A failed selected execution is adverse
even if its original archive bytes and source associations are
exact. A failed unselected execution remains visible and cannot
be promoted into full CI success. The complete historical
six-archive review requires its own separate frozen scope.
Original release identities remain claims rather than independently
approved release IDs.

The workflow
[47353417398](https://github.com/KAVentures/clinical-ai-eval/actions/runs/47353417398)
uses read-only provider credentials only for original acquisition,
then replays the selected receipts locally and compares the
retained result byte-for-byte before temporary custody is cleaned
up. No original archives or raw provider responses are uploaded.
The initial native job passed, reproducing the independently
retained five archive pins (1,147,589 bytes) and both application
and both selected Python receipt associations. Both selected
Python environments reported 13,263 passing calls, 75 skipped
calls and 148 passing subtests, with no failures or errors.
Both receipts covered 464 of the 465 tracked test paths.
Six release identity claims were consistent. The full workflow
and Python 3.9 job were still pending, and two provider-scope
blockers remained.

The initial focused suites identified a status-classification
error: the unselected Python 3.9 job and full-workflow completion
blockers had been included in the selected-receipt status.
The implementation now retains the original full-CI blockers
separately without dropping or relaxing any full-CI requirement.
Replacement focused/native verification is tracked in
[47353903185](https://github.com/KAVentures/clinical-ai-eval/actions/runs/47353903185).
No corrected result is inferred from the initial job.

## 5. Remaining integration constraints

The earlier #176 full matrix passed, including a Python 3.9 suite
that took 4 hours 38 minutes. The largest timestamped progress
intervals were around 67–70 percent of that suite. This is a
coarse timing observation, not identification of individual slow
tests. Existing optional timing diagnostics and native private
identity tools should be used for precise optimization before
any future change to test scheduling. No current required test
or original CI gate has been removed or restarted.

The independently approved historical wheelhouse, institutional
durable private custody, independent semantic and security review
and actual scientific/clinical qualification remain outstanding.
No requirement or dependency PR is closed by these observations.
