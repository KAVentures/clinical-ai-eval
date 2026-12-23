# Replayable protected audit study ledger

This extends the protected physician audit and evaluator measurement modules
for issue #160 sections 3–5. It is an experimental **trusted local research
operator** workflow. It does not create an alternate institutional
authorization service, reviewer identity provider or clinical claim engine.

## State transitions

1. Initialize a new SQLite database with the externally pinned audit plan.
   The custodian identifier must differ from the three locked reviewer
   identifiers.
2. While frozen, attach complete screening rosters for up to eight distinct
   evaluator identities. Freeze all versions before seed reveal or reference
   exposure. An exact identity/configuration digest is required.
3. Draw once from the precommitted seed. Screening registration closes.
4. Obtain an individual current reviewer packet. Submit a batch for that
   reviewer, bound to the packet digest and the current ledger checkpoint.
   The two primary reviewers may submit independently. A third reviewer
   receives only completed disputes. Partial submissions change that
   reviewer's packet; request a fresh packet for the remainder.
5. The custodian explicitly confirms the prespecified fixed study end.
   A review roster digest binds the exact analysis input. Missing outcomes
   remain unresolved. The software cannot establish whether the end was
   prespecified; do not stop or extend a study because of observed results.
6. Export a restricted replay dossier after finalization. Replay all
   transitions, sampling, review validation and report calculations against
   the independently retained ledger and dossier digests.

The ledger stores only opaque identifiers and the audit metadata already
supported by the underlying research API. This is still sensitive
restricted material. Never deliver the database, draw, screening rosters,
review submissions, event history or dossier to blinded reviewers.

## Checkpoints and storage

All writes use SQLite BEGIN IMMEDIATE transactions, replay the complete
bounded history, require the caller's latest independently retained head
digest, append one event and return a checkpoint. Competing writes with the
same head cannot both succeed. No event-update or deletion operation is
provided. The local database is not a WORM or cryptographically signed
audit log; an administrator can edit or replace it. A trusted external pin
is needed to detect modification, truncation and rollback. Actor fields
represent caller-supplied identifiers, not authentication or verified
signatures. The custodian must verify actor identity and access separately.

Retain each returned checkpoint in an independent approved record system.
The caller must coordinate durable receipt retention with database writes.
A crash after commit but before the external checkpoint is retained requires
manual governance reconciliation against trusted records; never silently
read a newer database head and accept it. Back up the database with a
SQLite-consistent method after the transaction completes and retain the
external pin. Verify restored history against that pin. No automatic
recovery, online backups, external signatures or key management are provided.

Use a trusted private local directory. POSIX database file permissions
must be 0600 or more restrictive with one hard link and owner matching the
operator. This is not a filesystem sandbox and does not defend against a
hostile process with local file access. Database schema/version checks are
not a substitute for OS protections, encryption or institutional approval.

## CLI example

    python -m caeval.oversight_study_ledger_cli initialize --db study.db --plan plan.json --plan-sha256 PLAN --actor custodian
    python -m caeval.oversight_study_ledger_cli freeze-screening --db study.db --head-sha256 HEAD --actor custodian --evaluator-sha256 EVAL --rows screening.json
    python -m caeval.oversight_study_ledger_cli draw --db study.db --head-sha256 HEAD --actor custodian --seed seed.json
    python -m caeval.oversight_study_ledger_cli packet --db study.db --head-sha256 HEAD --actor reader-a --output packet-a.json
    python -m caeval.oversight_study_ledger_cli submit --db study.db --head-sha256 HEAD --actor reader-a --packet-sha256 PACKET --rows reviews-a.json
    python -m caeval.oversight_study_ledger_cli status --db study.db --head-sha256 HEAD
    python -m caeval.oversight_study_ledger_cli finalize --db study.db --head-sha256 HEAD --actor custodian --review-sha256 REVIEWS --confirm-fixed-end
    python -m caeval.oversight_study_ledger_cli export-restricted-dossier --db study.db --head-sha256 HEAD --output dossier.json
    python -m caeval.oversight_study_ledger_cli verify-restricted-dossier --dossier dossier.json --dossier-sha256 DOSSIER --head-sha256 HEAD

HEAD changes on each successful mutation and is printed in the checkpoint
payload. Do not copy it from an untrusted replacement database. PACKET is
the independently retained packet digest; REVIEWS is the current restricted
status review roster digest. A reviewer submission must match that exact
current packet. A complete packet is not mandatory; submit explicit
indeterminate labels or leave unavailable references unresolved.

Status is restricted operator metadata, not a reviewer view. There are no
interim statistical results in status. Finalization closes the ledger; no
retrospective edit or reopening is supported. Corrections require a new
governed study/history with retained original evidence.

## Operational boundaries

History is bounded to 256 events, 16 MiB per event, 64 MiB total event
bytes and at most eight frozen evaluators. The existing JSON CLI limit may
be more restrictive for portable exports; the caller must plan realistic
small studies. These limits are implementation bounds, not performance or
clinical assurance claims. Replay can be computationally expensive on
larger cohorts. Full benchmark and institutional acceptance are pending.

The ledger reuses the native audit and evaluator qualification algorithms.
It never changes authority, endorses deployment, treats reviewer agreement
as ground truth, verifies credentials, or establishes clinical validation.
The authorized institutional application, independent reference study,
role segregation, data governance, time measurement and safety-case
integration remain separate prerequisites.
