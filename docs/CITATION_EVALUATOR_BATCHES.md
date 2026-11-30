# Bounded evaluator packets and retained attempt replay

Issue #160 §§2–5. This extends the canonical citation evaluator
comparison and retained-attempt workflow; it does not define another
reference, scorer, clinical qualification or risk ledger.

## Logical packet and physical batch

The canonical evaluator packet digest remains over the existing schema,
with the original full ordered task roster, coverage context, source
material, evaluator identity and scope. Streaming digest calculation
now permits canonical output replay without publishing an oversized
full packet. The original 32 MiB physical JSON limit remains; the logical
packet hash is bounded to 128 MiB using the same canonical JSON encoder.
This preserves existing valid full-packet commitments and canonical
output schemas. A logical packet exceeding the hard limit is refused.

A batch manifest commits contiguous domain-homogeneous ranges of the
original logical evaluator task list. Coverage batches contain the
original full response context and the exact selected segment material.
Source batches contain the exact selected claim/source material, not
the full response context or unrelated coverage tasks. Each batch
includes its evaluator, scope, original plan and comparison digests,
canonical logical packet commitment, range and index.

This is a distinct presentation of evidence. A batch execution and an
execution using the original full packet need not have the same behavior,
raw output digest, or statistical estimand. A serious prospective study
should prespecify the execution presentation, batch budget and policy,
and compare presentation modes separately when needed. The manifest
is not itself proof of prospective registration, actual dispatch or
provider execution.

Batch planning computes exact canonical envelope byte lengths, accounting
for escaping, integer width, task separators and the original context.
The default limits are 64 tasks and 8 MiB per physical batch; permitted
limits are 1–256 tasks and 4 KiB–16 MiB per batch, at most 256 batches.
If one task and required context cannot fit, refuse instead of truncating
or silently omitting evidence. No external API or network call is made.

## Offline commands

Run `python -m caeval.citation_evaluator_batches_cli`. All commands
take the original `--plan`, `--plan-pin`, comparison `--design`,
`--design-pin` and an exclusive `--out` in an existing private directory.

- `freeze --evaluator one --max-tasks 64 --max-bytes 8388608`
  freezes the complete manifest, including exact packet hashes and sizes.
- `packet --manifest manifest.json --manifest-pin PIN --index 0`
  regenerates the exact restricted batch.
- `replay --manifest manifest.json --manifest-pin PIN --batch-attempts
  attempts.json` replays every supplied physical batch attempt inventory
  and produces a canonical evaluator output and separate batch receipt.
- `verify` takes the same replay inputs and independently retained
  `--output`, `--output-pin`, `--receipt` and `--receipt-pin`.

Each batch-attempt entry has batch_index, batch_packet_sha256 and attempts.
A supplied attempts array must include every task in that physical batch,
using the existing retained attempt record schema. Each returned response
uses the existing strict evaluator response JSON schema but binds its
physical batch SHA-256, not the logical full packet SHA-256. A response
with the logical or another batch pin is invalid and unavailable. A failed
attempt has a declared failure reason and basis digest, not raw text.

An omitted batch is not an execution attempt. Its tasks produce canonical
unavailable predictions with not_returned reason, and the supplemental
receipt records batch_not_supplied with null attempt basis and raw digest.
The exact missing batch indices, task count, supplied inventory commitments
and per-batch parsing counts are independently replayable. The total
retained raw bytes are bounded by the existing 8,000,000-byte limit.

The canonical output is accepted by the existing evaluator comparison,
paired diagnostics, and screening-policy modules. The actual raw-output
digest is preserved for decoded responses. Malformed or unavailable
responses never become clear labels. Canonical output replay alone does
not establish batch-level provenance: retain and replay the manifest,
attempt arrays and batch receipt as well.

## Existing study and dossier integration

The controlled screening attempt-set entry can now contain either the
existing direct evaluator_id, packet_sha256 and attempts fields, or
evaluator_id, manifest, manifest_sha256 and batch_attempts. Both forms
reuse the original comparison roster. Mixed forms for one evaluator/query
are refused. A manifest cannot be substituted across evaluators or queries.

Controlled screening separately counts omitted whole evaluator inventories
and partial batch inventories. Tasks without a retained attempt inventory
are distinct from malformed returned text or explicitly failed attempts.
The consolidated controlled research handoff treats incomplete batch
inventories as incomplete required evidence, even when all original
canonical output rows are present. Complete batches can satisfy artifact
roster completeness without implying valid predictions.

The original custody-backed citation_research_handoff also accepts a
batched evaluator artifact record. Alongside evaluator_id, output,
output_sha256, receipt and receipt_sha256, supply manifest,
manifest_sha256 and batch_attempts instead of the direct packet and
attempt fields. It independently replays the batch receipt, canonical
comparison and paired diagnostics. A partial batch blocks full required
artifact replay even when an output is supplied for every evaluator.

Existing direct-only report fields and hashes remain unchanged by the
optional batch extensions. No HTTP endpoint or independent account store
is introduced.

## Verification and release boundary

Committed tests cover exact physical packet ranges, unchanged logical
packet commitments, original canonical output replay, missing batches,
wrong physical pins, invalid outputs, cross-query/evaluator substitution,
oversized logical packets, exact retained byte limits, CLI publication,
mixed controlled screening and both original research handoffs.

Locally executed the copied committed batch projection and range-planning
functions with minimal validation/encoding shims against an independent
full-envelope encoding oracle. All 5,712 domain/byte partition cases
passed; 2,219 were correctly rejected. These are isolated planning checks,
not full application or committed pytest execution. A fresh Git checkout
attempt failed to resolve github.com. Full CI and independent clinical
validation remain required. Batching changes presentation, not clinical
qualification or permission to act.


## Prespecified presentation in controlled studies

The native bridge screening-freeze command now optionally accepts
`--presentation presentation.json`. This is a declared common
presentation lock across the full frozen evaluator roster. Each entry
contains evaluator_id, mode (full or batched), max_tasks, max_bytes,
and presentation_basis_sha256. Full mode requires null batch limits;
batched mode requires the same validated limits used by the existing
batch planner. A roster must cover every evaluator exactly once.

For every completed native response, screening-child derives the exact
expected full packet or batch manifest digest, logical packet digest
and, for batched mode, planned physical batch count. The same receipt
is reproduced by screening-report, including when a particular evaluator
never returned an attempt inventory. Failed original candidate responses
have no known task or presentation denominator. Supplied direct attempts
must match the locked full packet; supplied batch attempts must match the
exact locked manifest, including partition limits. Switching modes or
substituting another valid partition with the same logical packet is
refused. Partial locked batches remain partial evidence rather than a
mode change.

The consolidated handoff preserves the presentation roster digest.
Preexisting unlocked designs and their reports retain their original
fields and replay semantics; they are descriptive and must not be
treated as prospectively presentation-locked. The lock proves replay
against a declared design, not independently verified prospective
registration, actual dispatch, provider execution or presentation-mode
equivalence.

Additional synthetic tests exercise mode changes, alternative partition
substitution, missing inventories, failed responses, malformed lock
rosters, legacy compatibility, CLI and handoff. The extracted committed
validation and inventory-check functions were executed locally using
minimal dependency shims against independent predicates: 432 roster
cases (427 refused) and 10,000 inventory scenarios (9,744 refused)
matched the expected result. The full committed integration test suite
has not been executed because local GitHub checkout was DNS-blocked.
