# Bounded independent third-reader replication

Issue #160: scale the existing third-reader replication protocol without
changing the primary reference, clinical labels or qualification boundary.

The original third-reader packet format and digest are preserved. Logical
packet verification uses the shared streaming canonical hash with a 128 MiB
hard limit; full JSON publication remains physically bounded. A manifest
partitions all original role-specific tasks, not just contested tasks.
The shared primary-review partition planner now accepts a projection and
schema, so third-reader manifests include the original third-reader design
digest without creating another byte-accounting algorithm.

Run `python -m caeval.citation_third_reader_batches_cli`. All commands
require the original plan and comparison design (third-reader design, not
evaluator design), independent pins and an exclusive private output path.

- `freeze`: `--plan --plan-pin --design --design-pin --role`, optional
  `--max-tasks` and `--max-bytes`. Defaults are 64 tasks and 8 MiB.
- `packet`: the same original plan/design pins, manifest and manifest pin,
  and batch index. Exact role-specific material is projected without any
  primary decisions.
- `submit`: the packet arguments, exact batch pin and rows. Rows must
  cover every task in that physical batch and satisfy the original
  coverage or source review contract.
- `assemble`: the original plan/design, manifest and pins, and a
  batch-submissions array of submission/submission_sha256 objects.
- `verify`: the assembly inputs, receipt and receipt pin, plus canonical
  submission and pin when complete.
- `replicate`: original plan/design and pins, primary submissions,
  reference and independent reference pin, and assemblies. Each assembly
  contains manifest, manifest_sha256, batch_submissions, receipt,
  receipt_sha256, submission and submission_sha256 (both null when
  incomplete).

All commands additionally require `--out`. Existing private-file
publication checks remain in force. Raw packets and review rows must
stay in governed custody. No external clinician dispatch is implemented.

Complete assemblies regenerate the original canonical third-reader
submission, including its original logical packet commitment. Missing
batches yield an explicit receipt and no canonical submission. An empty
source task roster still requires one explicit empty batch. Duplicate
roles and batches, substituted manifests and invalid labels are rejected.
Source batches do not include the full response context. A third-reader
challenge is still a descriptive disagreement, not a majority vote that
overrides the original primary reference.

The existing custody-backed citation research handoff now accepts a
third_reader supplement containing design, assemblies, receipt and
receipt_sha256 instead of the direct submissions array. It independently
replays each assembly and the original replication report. Incomplete
third-reader roles cannot satisfy a required full third-reader artifact
roster. Existing direct-only supplement format is preserved.

Synthetic tests cover exact canonical assembly, missing batches, explicit
empty rosters, large logical packets, adversarial pin changes, independent
third-reader challenges, handoff and CLI replay. Locally executed the
copied shared range-planning and third-reader projection functions with
a minimal validation/encoding shim. All 2,016 partition scenarios
matched an independent full-envelope oracle, including 1,376 expected
size-limit refusals. This is not execution of the full committed module
or pytest suite. Local GitHub checkout was DNS-blocked and full CI
remains required. No reviewer identity authentication, clinical validation
or deployment authorization is claimed.
