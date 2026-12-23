# Combined stopped-workspace protected metadata checkpoint

The protected native study, source-delivery, replay, committee and
federation services each have canonical read-only integrity inventory
checks. The combined checkpoint calls these existing services and
retains a fixed allowlist of their exact inventory digests and bounded
administrative counts. It does not create another ledger, duplicate
scientific calculations or independently authenticate historical actors.

The checkpoint covers eight groups:

| Group | Counts |
| --- | --- |
| Replay associations | Associations and native association events |
| Physician studies | Studies, protected scientific ledger events and event bytes |
| Source delivery | Bound studies and first delivery receipts |
| Study registration | Exact prospective study lock registrations |
| Committee release | Explicit metadata releases and retractions |
| Federation registration | Buyer federation locks and consumed links |
| Custody review | Review registrations, report admissions and evidence-linked withdrawals |
| Custody holds | Affected associations, events and undismissed concerns |

Every canonical verifier is invoked, even if its tables are absent.
An orphan successful audit entry is not allowed to be treated as an
uninitialized ledger. Partial schemas or inconsistent metadata fail.
Every group reports either a verified initialized inventory or an
uninitialized empty inventory. The digest of each complete underlying
inventory is retained rather than a digest of its visible counts only.
The checkpoint itself is digest-bound and has no clinical authority.

## Stopped-workspace IT procedure

Use the trusted local filesystem administration boundary already
required for native backup, retention and lifecycle preflight. Stop
all services, ingestion, workers and scheduled execution. This is a
real operational prerequisite, not something the software can guarantee.
Store checkpoints in a separate approved owner-only location, not the
workspace being inspected. Retain the expected digest independently.

    python -m caeval.oversight_native_inventory_checkpoint --workspace WORKSPACE --confirm-services-stopped capture --output PRIVATE/pre-backup-checkpoint.json

The existing backup integrity routine now constructs this checkpoint
using the canonical verifiers within a single read-only database
transaction. It still refuses corrupt databases, protected metadata
integrity failures, or running work. No schema is initialized. The
ordinary lifecycle preflight now includes the same restricted checkpoint
in protected_metadata_checkpoint. This addition does not change the
existing operational ledger and authorization count interpretation.

Create and independently verify the approved native backup using the
existing backup commands. Restore into a new workspace, with services
stopped. Run ordinary lifecycle preflight requiring all restored live
authorization to be cleared, and verify the previously retained
protected checkpoint:

    python -m caeval.oversight_native_inventory_checkpoint --workspace RESTORED --confirm-services-stopped verify --checkpoint PRIVATE/pre-backup-checkpoint.json --checkpoint-sha256 EXPECTED_PIN --output PRIVATE/restored-checkpoint.json

The expected pin must be the one independently retained before backup.
The exact checkpoint must reproduce. Changes to live authorization
during restoration are expected and are verified separately by the
native lifecycle preflight; they do not erase protected historical
evidence. The original source workspace is not modified.

The command refuses an existing output and output inside the inspected
workspace. It uses the existing bounded private exclusive publication
mechanism. If receipt publication is uncertain, inspect the output
and independently verify its expected digest rather than overwriting it.

## Limits

The checkpoint is restricted administrative metadata. It excludes
original source cases, raw review statements, keys, actor identities,
clinical outcomes and external packages. Digest commitments and
counts can still be sensitive: retain them in approved private
storage, not public reports. Source projection, signing material,
external evidence packages and independent investigation material
must be backed up and verified separately.

The digest is not a trusted external timestamp, signed third-party
attestation, clinical validation, real hospital acceptance or
deployment authorization. It does not protect against a hostile
administrator who can replace the workspace and every independent
checkpoint. A legitimate later protected event changes the checkpoint;
never treat that as silent evidence of data corruption or overwrite
the earlier record. Use approved governance to investigate the
difference and preserve both historical snapshots.

The additional native tests exercise missing/partial schemas,
orphan audit entries across all eight groups, strict checkpoint
shape and independent pin, read-only transactions, exclusive output,
hold history, and stopped-workspace restoration. The combined
monitoring/protected lifecycle test also verifies the checkpoint
before and after copied authorization revocation.

    python -m pytest -q tests_unit/test_oversight_native_inventory_checkpoint.py tests_unit/test_issue160_combined_lifecycle.py tests_unit/test_lifecycle_recovery.py tests_unit/test_institution_backup.py

Full repository CI and independent clinical and operational
acceptance remain separate release requirements.
