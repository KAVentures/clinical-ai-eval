# Issue #160 — independently pinned institutional recovery

The native stopped-service backup format and version-one manifest remain
unchanged. An administrator may now optionally require an independently
retained backup ID when checking or restoring an original backup.

    clinical-ai-eval institution backup-check --path BACKUP \
      --expected-backup-id INDEPENDENT_BACKUP_ID

    clinical-ai-eval institution backup-restore --path BACKUP \
      --destination NEW_WORKSPACE --confirm-services-stopped \
      --expected-backup-id INDEPENDENT_BACKUP_ID

Retain the backup ID returned by the original authorized backup operation
outside the backup itself, under the institution's existing integrity
and custody policy. A digest read solely from an untrusted replacement
manifest is not an independent pin. A valid pin does not authenticate
the original producer or establish clinical evidence validity.

The API equivalents are backup.check(path, expected_backup_id=pin) and
backup.restore(path, destination, services_stopped=True,
expected_backup_id=pin). Omitting the optional pin preserves the prior
self-consistency check, not independent identity verification. Restore
rechecks the initially observed backup identity even when no external pin
is supplied; it cannot switch to a different self-consistent manifest
between initial verification and publication.

Directory traversal errors are no longer silently ignored by the backup
inventory. The manifest parser rejects invalid JSON/encoding, nonfinite
values, duplicate fields and directory entries, file/directory overlaps,
and absent directory ancestry. The original exact file roster and byte
digest comparison remain required. These checks do not protect against
all filesystem races, hostile mounts, concurrent writers or compromised
administrators. Stop the service and all workers and use approved
encrypted storage.

Restore now requires the existing canonical protected native metadata
checkpoint to be identical before and after the restore operations.
Session and bearer revocations, monitoring schedule disablement and
existing relocation behavior remain intact. A mismatch prevents
publication of the restored workspace and removes the incomplete output.
This is a metadata integrity check, not replay of external reviewer
source bytes. Those live in the separately governed source custody root
and require their own independently approved retention and replay.

No new runtime dependency, workflow job, release approval or clinical
claim is introduced. Test the complete native recovery workflow with:

    python -m pytest -q tests_unit/test_institution_backup.py \
      tests_unit/test_issue160_backup_pin.py \
      tests_unit/test_issue160_combined_lifecycle.py

The new tests exercise correct and wrong pins, re-sealed manifests,
malformed directory and JSON data, interrupted inventory and rejected
publication on changed protected metadata. Full native testing is pending.
