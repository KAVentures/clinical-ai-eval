# Issue 160: private test-identity and outcome rehearsal

The optional timing planner can compare whole-file timing and collected
item/phase counts, but equal counts do not establish equal test
identities. This extension supplies an independent, opt-in private
comparison of the observed pytest node ID roster and ordinary report
outcomes. It is an experimental Stage A operational aid. It does not
replace the existing serial full-test matrix, authorize shard
execution, or change any clinical qualification gate.

## Private key and source scope

Use a fresh cryptographically random 32-byte key for each authorized
comparison campaign. Store it outside the reviewed repository, in an
operator-controlled private directory. On POSIX, the file must belong
to the current user and have no group or other permissions. Do not
use a password, commit the key, include it in CI artifacts, or reuse it
across unrelated projects.

For example, in a previously created private directory:

```bash
python - "$NEW_PRIVATE_KEY_PATH" <<'PY'
import os
import secrets
import sys
fd = os.open(sys.argv[1], os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, "wb") as stream:
    stream.write(secrets.token_bytes(32))
PY
```

The plugin computes HMAC-SHA256 identifiers over exact UTF-8 pytest
node IDs with a domain-separated prefix. A separate HMAC commitment
identifies the key for comparison purposes. It does not persist the
key or raw node ID. The commitment is not an authentication
signature. Keyed identifiers are linkable private pseudonyms; file
paths and observed outcomes can still be sensitive. Never publish
these profiles or reuse a key after unauthorized disclosure.
No automatic CI upload is configured.

## Collect baseline observations

In the authorized reviewed local checkout, run pytest with the
existing outcome-event and timing plugins and the new private
identity plugin. Each path is a new private file outside the source
tree. Supply the exact source commit label and the same key for the
baseline and every later partition.

```bash
SOURCE_COMMIT="$(git rev-parse HEAD)"
python -m pytest tests_unit -q \
  -p tools.issue160_pytest_timing \
  --issue160-timing-profile "$NEW_TIMING" \
  --issue160-timing-source "$SOURCE_COMMIT" \
  -p tools.issue160_pytest_event_junit \
  --issue160-event-junit "$NEW_EVENT_XML" \
  -p tools.issue160_pytest_private_identity \
  --issue160-identity-profile "$NEW_IDENTITIES" \
  --issue160-identity-key-file "$PRIVATE_KEY" \
  --issue160-identity-source "$SOURCE_COMMIT"
```

Use a trusted environment. These are ordinary pytest executions of
trusted source and not an isolation sandbox. The source commit label
does not authenticate the runtime bytes or environment. Existing
mandatory CI continues to run exactly as before; no private key
configuration is added to it.

The profile retains the sorted keyed roster, file paths, ordinary
setup/call/teardown outcomes and Boolean xfail-marker presence.
Subtests are counted by parent item, outcome and marker presence.
Individual subtest identities, descriptions, ordering and exception
details are not retained. Repeated ordinary phases, duplicate
collection identities, unassociated paths, invalid report shapes and
resource limit violations refuse the diagnostic. Distributed worker
reporting is unsupported. Incomplete and failed runs may produce
observations but cannot establish a matching successful comparison.
Diagnostic refusal does not change pytest's original exit status.

Retain the independent envelope digest of each JSON profile and the
exact byte SHA-256 of the event XML separately. Neither an artifact's
self-reported digest nor the shared key commitment proves its origin.

## Reconcile all three observed profiles

The optional cross-profile reconciliation compares the keyed item
profile's per-file phase report counts to the timing profile and
reconstructs the expected outcome-event counts by file, kind and
outcome. Successful setup/teardown are excluded from the canonical
event XML, and failed setup/teardown map to event errors. Collection
errors are reconciled globally. Collection skip events are reported
as unavailable for this comparison. Subtest markers do not appear in
the original XML, so only their outcome totals are compared there.

```bash
python -m tools.issue160_private_profile_reconciliation capture \
  --repository "$LOCAL_REPOSITORY" \
  --identity-profile "$RETAINED_IDENTITIES" \
  --identity-profile-sha256 "$IDENTITY_PIN" \
  --timing-profile "$RETAINED_TIMING" \
  --timing-profile-sha256 "$TIMING_PIN" \
  --event-report "$RETAINED_EVENT_XML" \
  --event-report-sha256 "$EVENT_BYTE_PIN" \
  --confirm-private-custody --output "$NEW_RECONCILIATION"
```

The report contains no keyed item identifiers or key commitment,
only aggregate counts and safe file paths. It does not change the
canonical event XML schema, minimized CI receipt, or timing schema.
A matching report does not prove that the three observations came
from one execution. It also does not establish exhaustive collection,
equivalent test semantics or true outcomes. Use verify with the
same arguments plus --report and --report-sha256 and a new output
path to reproduce the exact canonical receipt.

## Compare an advisory partition rehearsal

Use the existing pinned advisory test balance plan from the
baseline timing profile. Independently authorize any execution of
its whole-file partitions; use the same source label, Python
major/minor version and private key, preserving the original
pytest configuration and fixture dependencies. Pass file paths as
separate arguments, not evaluated shell fragments. Reconcile each
shard's three profiles separately when available.

```bash
python -m tools.issue160_private_test_comparison capture \
  --repository "$LOCAL_REPOSITORY" --source-commit "$SOURCE_COMMIT" \
  --timing-profile "$RETAINED_TIMING" --timing-profile-sha256 "$TIMING_PIN" \
  --shards 2 --plan "$RETAINED_PLAN" --plan-sha256 "$PLAN_PIN" \
  --baseline-identities "$RETAINED_IDENTITIES" \
  --baseline-identities-sha256 "$IDENTITY_PIN" \
  --shard-identities 1 "$SHARD_1_IDENTITIES" "$SHARD_1_PIN" \
  --shard-identities 2 "$SHARD_2_IDENTITIES" "$SHARD_2_PIN" \
  --confirm-private-custody --output "$NEW_COMPARISON"
```

The baseline keyed roster must reconcile with the exact source
bound plan's per-file timing/collection phase denominators. Each
supplied shard is validated against its independent pin and exact
source, environment label and key commitment. Missing profiles
remain unavailable. Replaced identities, duplicate cross-shard
identities, changed file association, ordinary phase differences
and changed subtest outcome counts remain visible. Missing or
failed executions cannot establish a matching comparison.

Use verify with the same inputs and --comparison and
--comparison-sha256 to reproduce the exact report. The output
contains private keyed identifiers for changed/missing/unexpected
items; keep it private. Do not share the key with a recipient who
does not need to independently compute identifiers.

Even exact matching observations do not establish identical test
semantics, individual subtest results, dependency versions, external
service state or side effects. These receipts are not execution
attestations. The comparison does not authorize parallelizing
the mandatory workflow, measure speedup, or establish clinical
validity. Any CI change requires independent review and a complete
integration rehearsal.

## Focused regression verification

```bash
python -m pytest -q \
  tests_unit/test_issue160_pytest_private_identity.py \
  tests_unit/test_issue160_private_test_comparison.py \
  tests_unit/test_issue160_private_profile_reconciliation.py \
  tests_unit/test_issue160_pytest_timing.py \
  tests_unit/test_issue160_advisory_test_balance.py \
  tests_unit/test_issue160_pytest_event_junit.py
```

The subprocess tests use synthetic trusted fixtures and a test-only
key. They validate software behavior, not clinical evidence or
performance of the full integration suite.
