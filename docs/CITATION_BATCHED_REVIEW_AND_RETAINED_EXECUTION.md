# Bounded reviewer packets and retained execution evidence

Issue #160 §§2, 3 and 6. This increment extends the existing citation
qualification, matched cohort, custody and canonical scoring workflow.
It does not change the clinical reference definition or create a second
risk ledger. All artifacts are restricted research material.

## Why reviewer batches are necessary

A single source can be cited by many claims. The existing source review
packet includes exact source text for each eligible citation pair, so
the serialized packet can be much larger than the frozen input plan.
A large valid plan must not cause an unbounded allocation merely to
discover that a JSON artifact exceeds its size limit.

Canonical JSON now uses incremental encoding with the original sort,
escaping, separator and nonfinite-number settings. Existing valid bytes
and hashes are unchanged. The physical canonical JSON budget remains
32 MiB. A single escaped encoder chunk may allocate its own representation;
this is not a general memory sandbox. Reviewer packet commitments have
a separate 128 MiB logical streaming limit. Full packet publication
still requires the physical JSON limit, and the original submission
schema and canonical reviewer packet hash remain unchanged.

## Bounded batch workflow

Use `python -m caeval.citation_review_batches_cli`. All commands require
the original `--plan` and independently retained `--plan-pin`, and an
exclusive `--out` into an existing private directory.

1. `freeze --reviewer REVIEWER --max-tasks 64 --max-bytes 8388608`
   derives an ordered manifest of exact contiguous task positions.
   Each batch carries the unchanged canonical packet commitment,
   declared role, scope, original role-specific context and exact
   subset of tasks. The manifest contains each batch digest, task
   range, count and exact encoded envelope size. It does not expose
   raw source or response text.
2. `packet --manifest manifest.json --manifest-pin PIN --index 0`
   replays the manifest and publishes one restricted batch.
3. `submit` takes the same arguments and `--batch-pin` plus
   `--rows rows.json`. Every planned task in that batch must have
   a validated row, including exact source quote spans and the
   original eight applicability dimensions where appropriate.
4. `assemble --manifest ... --manifest-pin ... --batch-submissions
   items.json` replays the complete supplied inventory of
   submission/submission_sha256 objects. Missing batches remain
   visible in the assembly receipt. A partial assembly returns
   null for the canonical submission. An empty original source
   roster still requires one explicit empty batch submission.
5. `verify` takes the same assembly inputs and `--receipt`,
   `--receipt-pin`, and for a complete assembly, `--submission`
   and `--submission-pin`. It independently replays the assembly.

For complete valid batches, the canonical reviewer submission is
byte-identical to submitting the same rows against the original full
packet. The canonical scorer still requires complete reviewer rosters;
there is no partial-label promotion, prioritization by disagreement,
or claim of clinician independence.

The default batch budget is 8 MiB and 64 tasks; permitted bounds are
4 KiB–16 MiB per physical batch, at most 256 tasks per batch and at
most 256 batches. If a single task plus required context exceeds its
batch budget, the workflow refuses it rather than truncating evidence.
The logical 128 MiB limit still applies. Independent evaluator and
third-reader packet interfaces have not been converted to batching.

### Custody integration

Create the original SQLite review ledger with the existing custody CLI.
Use `issue-custody` with the freeze arguments plus `--db`,
`--head`, `--actor`, `--at` and explicit `--confirm`. The
new issue_batch event records the original canonical packet digest,
exact manifest digest and frozen partition limits. The raw packets
remain external restricted artifacts.

`register-custody` takes the original manifest and batch submission
inventory, database and retained head, declared actor/time, and explicit
confirmation. It replays every batch before committing a register_batch
event containing the original canonical submission digest and exact
assembly receipt digest. The actor must be the assigned reviewer.
A different valid partition with the same canonical task digest
cannot replace the issued manifest. Direct registration cannot bypass
a batched issue; direct issue/register history remains replayable.

The returned canonical submission is used unchanged by the original
finalize and report replay workflow. Retain the manifest and exact
batch receipts outside the metadata-only ledger. Use `verify-custody`
with the manifest and batch inventory, `--events` (an event array
or original custody export), and independently retained `--head`
to replay historical batch provenance. It distinguishes withdrawn
and invalidated history. Original final-report verification replays
the canonical submissions; batch-level verification is an additional
explicit check against retained external material.

If output publication fails after a mutation, exit status 3 returns
the committed head and recoverable receipt/manifest/submission pins.
Do not blindly repeat the mutation; export the committed ledger and
deterministically reconstruct the original batch artifact. Actor and
time strings remain caller-declared and are not authenticated.

## Exact retained response artifact binding

Use `python -m caeval.citation_retained_execution_cli`. It does not
execute a model, retrieve documents, transmit data or authenticate a
provider. It establishes equality of retained bytes and commitments.

- `freeze-policy --spec policy-spec.json` seals a source-policy text,
  exact UTF-8 SHA-256 digest and declared policy basis.
- `freeze-input --spec input-spec.json` seals the exact retained
  request text, UTF-8 digest, scope basis and declared input basis.
- `freeze-execution --spec execution-spec.json` seals the exact
  returned response, input/policy artifact pins, declared target and
  response identities, execution basis and retrieval inventory.
  Each retrieval source has returned/not_returned/unavailable/not_selected
  status; only returned rows may claim source version and text digest.
- `bind` takes the original plan/pin and retained input, policy and
  execution artifacts with independent pins. Exact response bytes,
  scope basis, identities and returned source inventory must match
  the frozen plan. Missing cited sources remain explicit.
- `verify-binding` adds the original binding receipt and pin.

The policy text and request text are restricted. Binding receipts
contain only commitments and fixed counts, and are not anonymization
certificates. The text digest is over exact UTF-8 bytes, not normalized
Unicode or line endings.

### Matched response cohort

A new cohort may use the retained INPUT envelope digest as its
unit input commitment and the retained POLICY envelope digest as
its source-policy commitment. This is a declared convention of this
new binding workflow; existing bare digests are not silently migrated.

`cohort-report` takes the original cohort design, collection inventory
and independent pins, original child evidence array, retained policy
and pin, and a retained proof inventory keyed by unit_id and arm_id.
Every proof replays the original child report and the exact retained
input, response and retrieval inventory. Identical request bytes
cannot be assigned to different declared cohort groups merely by
changing the input envelope's basis digest. Unavailable cells and
missing retained proofs remain separate explicit states; no task
or response denominator is fabricated. `cohort-verify` independently
replays the original report with the retained receipt pin.

Exact artifact equality is not proof of actual input delivery,
provider identity, source-policy execution or publisher authenticity.
Source catalog provenance is still independently assessed by the
existing source-catalog module. No clinical safety, provider
qualification, statistical independence or authorization is claimed.

## Verification and release boundary

Synthetic tests cover canonical serialization compatibility, exact
ASCII budget, malformed/unhashable labels, repeated-source packet
size, deterministic batch boundaries, missing or tampered batch
receipts, exact canonical assembly, manifest-bound custody, direct
custody compatibility, withdrawal, retained byte and retrieval
binding, matched input group duplication and offline command replay.

The local extracted serializer kernel was executed against 28,561
nested JSON values using the prior canonical encoder as the oracle,
with additional exact-size and malformed/cyclic input checks.
The extracted logical packet hashing function also matched 729 canonical
SHA-256 digests and passed its exact-byte-limit boundary check.
The extracted batch-planning functions were executed against 1,625
exact encoded-size cases and 270 greedy partition scenarios using
full encoded batch envelopes as the oracle. These local isolated
checks passed. They did not execute the full repository modules or
the committed pytest suites. Full local GitHub checkout was attempted
and failed because github.com could not be resolved. Full CI and
native institutional integration remain required before merging.
