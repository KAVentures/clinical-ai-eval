# Signed federation to native buyer research replay

Issue #160 §§2, 9–11 and 13 require one evidence lifecycle rather
than an isolated multisite research report. This adapter connects the
existing public-key-only terminal shadow federation coordinator with the
existing restricted replay package, native buyer association, separate
administrator acknowledgement, committee publication and withdrawal.

A local site's clinical data, site keys and outcome source journal remain
with that site. The signed aggregate recovery package is still restricted
and can reveal site-level counts. Do not send it to unapproved recipients
or treat its count threshold as differential privacy. A native association
stores only an allowlisted metadata index, not the recovery package,
site identifiers, public keys, signatures or site outcome counts.

The result remains supplementary research metadata: signatures establish
integrity under pinned public keys, not institutional identity, trusted
time, local source authenticity, clinical comparability, clinical validity
or deployment approval. Site counts refer to received, suppressed,
unreconciled or absent study receipts, not patient counts or safety.

## 1. Prepare prospective native scope and federation

Use the existing native protected replay page or authenticated local CLI
to prepare a scope receipt for the exact saved buyer plan and external
target identity commitment. Independently retain the exact scope digest.
Prepare the separately governed site protocols and signing roster using
the [shadow federation](PROTECTED_SHADOW_FEDERATION.md) and
[public-key coordinator](PROTECTED_SHADOW_FEDERATION_SIGNATURES.md)
workflows. All plans must precede accrual. Neither the scope receipt nor
federation lock establishes that a hospital's population, system or
workflow matches the buyer's intended use.

The native buyer association is prospectively frozen against the exact
scope, federation and signing plans. Prepare a private spec with these
fields, replacing placeholders with independently retained commitments:

    {
      "frozen_at": "2026-01-01T12:00:00Z",
      "job_id": "signed-federation",
      "purpose_sha256": "...",
      "association_basis_sha256": "...",
      "programme_protocol_sha256": "...",
      "runtime_basis_sha256": "...",
      "source_custody_basis_sha256": "...",
      "scope_relationship_basis_sha256": "...",
      "related_suites": []
    }

The related suites must be drawn from the exact native required selection.
They express an explicitly governed supplementary mapping, not suite
execution. The scope relationship basis must document all material
differences in target identity, site/population, reference, workflow,
endpoint, comparator, horizon, missingness and release restrictions.
It does not establish those assumptions merely by being hashed.

    python -m caeval.oversight_federation_replay_bridge_cli freeze --scope PRIVATE/scope.json --scope-sha256 SCOPE --federation PRIVATE/federation.json --federation-sha256 FEDERATION --signing PRIVATE/signing.json --signing-sha256 SIGNING --spec PRIVATE/spec.json --output PRIVATE/buyer-lock.json

The declared lock time must follow the signing roster freeze and precede
every local site accrual start. These are consistency checks on attested
times. Use independent preregistration and retain the lock digest
externally; do not generate or change it after seeing outcomes.

Register the independently retained lock using the exact current
native buyer scope and the native custodian account before attachment.
Do this before accrual under the external preregistration process.
The native service checks the exact lock and buyer scope and stores
an immutable metadata commitment, not the original site roster,
keys, outcome counts or study package. Supply the digest of the
independently governed preregistration record.

    python -m caeval.oversight_institution_cli --workspace WORKSPACE --user OPERATOR register-federation-lock --lock PRIVATE/buyer-lock.json --lock-sha256 LOCK --external-preregistration-basis-sha256 PREREGISTRATION --confirm --output PRIVATE/registration.json

Retain the native registration envelope independently. The same
native account must later attach the package. The native registration
log proves only its local recorded order relative to attachment and
acknowledgement; it does not prove that the declared time precedes
actual accrual or that the external preregistration is genuine.
Registering the same lock or a conflicting lock for the same buyer
plan, federation and signing roster fails closed.

Recover the exact registration receipt if output publication was
interrupted. Do not retry the registration as a new record:

    python -m caeval.oversight_institution_cli --workspace WORKSPACE --user OPERATOR federation-lock --lock-sha256 LOCK --output PRIVATE/registration-recovered.json

Prepare the exact prospective batch before data collection:

    python -m caeval.oversight_federation_replay_bridge_cli batch --lock PRIVATE/buyer-lock.json --lock-sha256 LOCK --output PRIVATE/batch.json

The canonical replay system preserves the existing version-1 registry
and all prior method descriptors. The version-2 registry adds one method,
signed_shadow_federation, with a closed argument contract. Batches that
do not use the new method retain the original registry digest and schema;
batches using it bind the new registry digest. Inspect the new registry
using the existing replay CLI's registry-v2 command. The optional
federation-signing dependency must be installed for exact signed replay.

## 2. Run the existing independent signed federation

Each site follows its original fixed study protocol, preserves its
private ledger, exports and signs only permitted aggregate metadata.
The coordinator admits original signed receipts in its existing durable
signed-only journal under exact independent head and receipt pins.
Finalize once under the full prospective site inventory. A missing site
has an explicit null pin; a received bad signature is rejected.

Export the original signed coordinator recovery package using the
signed-store backup command, with the exact final head and original
independently retained signed receipt pin pairs. Keep the recovery
package digest and final head separately under approved custody. No
private signing seed or site MAC key is necessary at the replay or buyer
institution. Do not recreate the site receipt set from a later dashboard
or manually enter aggregate outcome counts.

## 3. Build the restricted exact replay package

    python -m caeval.oversight_federation_replay_bridge_cli build --lock PRIVATE/buyer-lock.json --lock-sha256 LOCK --recovery PRIVATE/coordinator-recovery.json --recovery-sha256 RECOVERY --expected-head FINAL_HEAD --pins PRIVATE/independent-site-pins.json --output PRIVATE/replay-package.json

The adapter uses the existing signed coordinator recovery verifier,
reconstructing every admission, signature and terminal report. It also
runs the new canonical replay method and requires the exact same
result. Missing, suppressed and withheld site states remain visible;
there is no pooled risk estimate or pooled patient denominator.

The research replay result omits site-level outcomes and identities.
It retains the original final signed report and checkpoint commitments,
exact lock, scope, job, custody and site-state counts. The complete
restricted replay package contains the original signed recovery and
protocols as content-addressed inputs. It is not safe for publication
or unrestricted transfer. Native package limits apply, and the original
coordinator's recovery is bounded to 8 MiB. No larger artifact is
truncated to fit.

An independently governed reviewer can verify the exact package through
the ordinary replay verifier or the new bridge's verify-package command.
The analyze and verify-report commands reproduce only the restricted
metadata report from the same lock, recovery, final head and pin map.

The ordinary batch engine continues to preserve inputs_pending,
dependency_not_recomputed and input_or_computation_rejected states.
A failed or pending federation job cannot be attached as verified
native federation provenance. A successfully replayed federation
with missing sites is still incomplete scientific evidence, not a pass.

## 4. Attach to the exact native buyer plan

Export the prospective mapping:

    python -m caeval.oversight_federation_replay_bridge_cli mapping --lock PRIVATE/buyer-lock.json --lock-sha256 LOCK --output PRIVATE/mapping-envelope.json

Use the exact payload.mappings array from that envelope as the existing
native association CLI's mappings file. Do not alter the job identifier,
related suites or association basis.

    python -m caeval.oversight_institution_cli --workspace WORKSPACE --user OPERATOR attach --plan-id BUYER_PLAN --target-identity-sha256 TARGET --package PRIVATE/replay-package.json --package-sha256 PACKAGE --mappings PRIVATE/mappings.json --custody-basis-sha256 CUSTODY --confirm --output PRIVATE/attached.json

The native attach service independently replays the package, checks
the prior native registration against the exact lock and custodian
and consumes that lock in the same transaction as the native
association. It records an immutable linkage receipt and checks the
native audit order: registration, attachment, linkage, independent
review. If any check fails the entire association transaction rolls
back. A consumed lock cannot be reused under a different package
digest, including after withdrawal. The service checks the result's prospective buyer scope, target identity, job
mapping, programme, runtime and custody commitments. It persists only
the narrow federation metadata index. Attempting to reassign the
verified report to a different plan or target, change its mappings,
or substitute a custody basis fails closed. Native physician source
bridge and signed federation associations must remain separate;
their independent evidence semantics are not interchangeable.

A distinct active administrator must replay the same package and
acknowledge the exact association head through the existing CLI.
The native acknowledgement and reverification services reconstruct
the same metadata, with no separate weaker signed-receipt-only mode.
The manager browser displays site-state counts as supplementary
research metadata. It does not expose original outcome counts,
native site identities, local clinical data, signing keys or signatures.

The original native suite requirement, claim, approval and lifecycle
systems retain their authority. No attachment or acknowledgement
establishes clinical validation or satisfies a suite execution receipt.

## 5. Committee sharing and withdrawal

The ordinary explicit administrator committee release now distinguishes
signed federation replay from standalone replay and native physician
study replay. The committee receives only the existing candidate,
version, provenance category and computation-job counts. It does not
receive the restricted site-state inventory, signing plan, signed
recovery package or original site-level outcomes.

Native withdrawal and stale scope handling suppress the supplementary
projection in new views and snapshots. Earlier frozen snapshots cannot
be recalled. The existing native association inventory and backup/restore
mechanism retains the same immutable association and event history.
External source/replay custody, final site receipt pins and signing
governance remain separately retained. Native backup of the metadata
does not reconstruct a lost external recovery package.

No certificate revocation registry, trusted timestamp, asymmetric
institutional acknowledgement, patient linkage validation or real
clinical deployment authorization is introduced by this adapter.

## 6. Native registration recovery

The native backup and retention checks verify the complete registration
and linkage inventory against the original association and access audit.
No federation registration or linkage is eligible for automatic deletion.
The separately retained lock and source package remain external.

An administrator can retain a complete independent checkpoint before
backup and compare it after approved restore:

    python -m caeval.oversight_institution_cli --workspace WORKSPACE --user ADMIN federation-lock-inventory --output PRIVATE/registration-inventory.json

    python -m caeval.oversight_institution_cli --workspace RESTORED --user ADMIN check-federation-lock-checkpoint --checkpoint PRIVATE/registration-inventory.json --checkpoint-sha256 INVENTORY --output PRIVATE/registration-restored.json

The checkpoint is restricted metadata; no original site or source
material is included. This verifies exact equality of the restored
metadata and does not attest historical identity, trusted chronology,
clinical study validity or availability of external custody.

## 7. Acceptance

    python -m pytest -q tests_unit/test_oversight_federation_replay_bridge.py tests_unit/test_oversight_shadow_federation_signed_store.py tests_unit/test_oversight_replay.py tests_unit/test_oversight_institution_handoff.py tests_unit/test_oversight_committee_release.py

These synthetic tests exercise original local shadow journals,
signed terminal history, native package replay, preservation of
version-1 registry semantics, malformed scope and pin rejection,
nonpromoting missing-site results, existing institutional roles,
independent acknowledgement, metadata-only committee release and
withdrawal. Test existence is not a passing integration result.
Actual multi-hospital studies, privacy and security assessment,
clinical source validity and hospital user acceptance remain required.
