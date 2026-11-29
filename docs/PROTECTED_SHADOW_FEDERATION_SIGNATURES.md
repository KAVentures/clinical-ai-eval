# Optional public-key shadow federation receipt verification

The shared-key mode in [protected shadow federation](PROTECTED_SHADOW_FEDERATION.md)
allows a coordinator to authenticate receipts using site MAC keys, but a
coordinator holding those keys can also construct a MAC. This optional
Ed25519 workflow binds site receipts to an independently pinned public-key
roster and permits central verification without distributing any private
site key. It uses the maintained cryptography implementation; it does not
introduce a custom signature primitive.

Install the optional federation-signing extra in an approved offline
wheelhouse or controlled development environment:

    python -m pip install 'clinical-ai-eval[federation-signing]'

The core tool does not depend on the optional backend. CI's development
extra includes it so the signed acceptance suite is not silently skipped.
Pin, review and approve the actual dependency versions for the institution's
release; this documentation does not assert FIPS certification.

## 1. Local signing key

Each site generates a separate 32-byte cryptographically random Ed25519
seed, distinct from its original local receipt MAC key. Store it in an
approved private owner-only JSON file:

    {"seed_hex": "<64 lowercase hexadecimal characters>"}

Never pass the raw seed on the command line. The key must be generated and
managed under the site's approved signing and revocation policy. Provision
the public key through an independently authenticated channel:

    python -m caeval.oversight_shadow_federation_signatures_cli public-key --signing-seed PRIVATE/seed.json --output PRIVATE/public-key.json

The public key receipt contains public_key_hex, algorithm and a domain-separated
key_id. A signature under that key does not establish who owns the key.
Public-key identity authentication, credential expiry, revocation, hardware
backed key storage and trusted timestamping remain institution-controlled.

## 2. Prospectively pin the signing roster

Freeze the ordinary federation plan first. Before any local site accrual
starts, prepare an exact signing spec:

    {
      "frozen_at": "2026-01-01T12:00:00Z",
      "key_governance_sha256": "...",
      "site_public_keys": {
        "opaque-site-a": "<site A public key hex>",
        "opaque-site-b": "<site B public key hex>"
      }
    }

The complete site roster must match the ordinary federation plan. No key
may be reused by another site. Retain the signing plan digest through an
independent channel. The declared freeze time is an attestation, not a
trusted external timestamp.

    python -m caeval.oversight_shadow_federation_signatures_cli freeze --plan PRIVATE/federation-plan.json --plan-sha256 PLAN --spec PRIVATE/signing-spec.json --output PRIVATE/signing-plan.json

No mid-study public-key substitution is supported. Loss, compromise or
revocation requires external adjudication of the affected receipt and a
separate governed protocol rather than silently selecting a new key.

## 3. Site-local replay and signing

At the fixed original cutoff, the site verifies the original private
shadow journal export under the exact snapshot, protocol, export and head
pins. The signing path then computes the original permitted aggregate
receipt and signs the entire exact envelope plus its federation plan,
signing plan, site and public-key commitment. It does not expose a generic
sign-arbitrary-summary command.

    python -m caeval.oversight_shadow_federation_signatures_cli prepare --plan PRIVATE/federation-plan.json --plan-sha256 PLAN --signing PRIVATE/signing-plan.json --signing-sha256 SIGNING --site OPAQUE_SITE --snapshot PRIVATE/snapshot.json --snapshot-sha256 SNAPSHOT --protocol PRIVATE/shadow.json --protocol-sha256 SHADOW --package PRIVATE/journal-export.json --package-sha256 EXPORT --expected-head HEAD --mac-key PRIVATE/site-key.json --signing-seed PRIVATE/seed.json --confirm --output PRIVATE/signed-site.json

The site retains both the signed envelope digest and the underlying exact
site receipt digest independently. Provide only the approved signed
aggregate receipt and those independent pins to the coordinator. Do not
transfer the original local MAC key, private signing seed, journal or case
rows. The underlying MAC remains an opaque field in the signed receipt;
the coordinator does not authenticate that MAC and the report explicitly
says so.

The verify-local command takes the same original site material except the
signing seed and explicit release confirmation. It requires the signed
envelope, its independently retained digest and the underlying site receipt
digest. This allows independent original local replay without signing
authority.

## 4. Coordinator verification

Prepare a mapping of admitted opaque site IDs to exact signed envelopes
and a separate independent pin map containing every planned site:

    {
      "opaque-site-a": {
        "signed_sha256": "...",
        "receipt_sha256": "..."
      },
      "opaque-site-b": null
    }

A null pin means the planned site's receipt was not received. A received
invalid signature or receipt is rejected, not silently counted as absent.
No private key map is accepted.

    python -m caeval.oversight_shadow_federation_signatures_cli aggregate --plan PRIVATE/federation-plan.json --plan-sha256 PLAN --signing PRIVATE/signing-plan.json --signing-sha256 SIGNING --signed-receipts PRIVATE/received.json --pins PRIVATE/independent-pins.json --output PRIVATE/signed-aggregate.json

The report contains the original federation aggregate projection, with
asymmetric signature verification true and shared-key MAC verification
false. Missing, suppressed and withheld sites retain their exact prior
semantics. No pooled risk or clinical claim is added.

The verify command accepts the same inputs and the original report with
its independent digest; it deterministically reproduces it. Use one
governed final release; this stateless command alone is not a transactional
anti-differencing journal. Use the signed coordinator below for the
approved durable release path. The original shared-key journal remains
separate and cannot be substituted for the signed coordinator.

The signature proves integrity under the pinned public key, not clinical
truth, trusted chronology, data-source authenticity, independent reference
validity, patient independence, privacy or deployment authorization.
Independent key custody, institutional approval and actual scientific
validation remain mandatory.

## 5. Durable signed-only coordinator

For controlled publication use the signed store CLI instead of the
stateless prepare command. It accepts all the same local input pins and
keys, a release directory, and an exclusive output receipt. The file
name uses the ordinary federation plan and opaque site, not the
authentication mode, so a second signed or shared-key publication in
the same approved directory fails.

    python -m caeval.oversight_shadow_federation_signed_store_cli publish-site-once --plan PRIVATE/federation-plan.json --plan-sha256 PLAN --signing PRIVATE/signing-plan.json --signing-sha256 SIGNING --site OPAQUE_SITE --snapshot PRIVATE/snapshot.json --snapshot-sha256 SNAPSHOT --protocol PRIVATE/shadow.json --protocol-sha256 SHADOW --package PRIVATE/journal-export.json --package-sha256 EXPORT --expected-head HEAD --mac-key PRIVATE/site-key.json --signing-seed PRIVATE/seed.json --release-directory PRIVATE/released --confirm --output PRIVATE/publication.json

The coordinator then initializes its own signed journal:

    python -m caeval.oversight_shadow_federation_signed_store_cli initialize --plan PRIVATE/federation-plan.json --plan-sha256 PLAN --signing PRIVATE/signing-plan.json --signing-sha256 SIGNING --journal PRIVATE/coordinator.sqlite --output PRIVATE/initial.json

The initial receipt contains the combined journal binding and the exact
independent head, distinct from either plan digest. Preserve the head
before every mutation. Admit each site only once, using independent pins
for both the signed envelope and underlying aggregate site receipt:

    python -m caeval.oversight_shadow_federation_signed_store_cli admit --plan PRIVATE/federation-plan.json --plan-sha256 PLAN --signing PRIVATE/signing-plan.json --signing-sha256 SIGNING --journal PRIVATE/coordinator.sqlite --expected-head HEAD --site OPAQUE_SITE --signed PRIVATE/signed-site.json --signed-sha256 SIGNED_RECEIPT --receipt-sha256 SITE_RECEIPT --confirm --output PRIVATE/admitted.json

Every journal read replays the hash chain and reauthenticates every
admitted Ed25519 signature from the exact prospectively pinned public
keys. No private site key or MAC key is accepted by these coordinator
commands. The checkpoint does not contain numeric site results.

To finalize once, use the complete independent pin map from section 4.
A received receipt cannot be removed or changed, and a missing site
cannot be inserted after terminal finalization.

    python -m caeval.oversight_shadow_federation_signed_store_cli finalize --plan PRIVATE/federation-plan.json --plan-sha256 PLAN --signing PRIVATE/signing-plan.json --signing-sha256 SIGNING --journal PRIVATE/coordinator.sqlite --expected-head HEAD --pins PRIVATE/independent-pins.json --confirm --output PRIVATE/final.json

The export and backup commands use the same context and final head and
pin file, without confirmation. Export reproduces the exact final
signed report. Backup includes the restricted receipt/event chain and
checkpoint, not the local clinical data or private keys. Retain the
backup digest independently. Restore only to a new approved private
path; independently govern the old copy to prevent divergence:

    python -m caeval.oversight_shadow_federation_signed_store_cli restore-new --plan PRIVATE/federation-plan.json --plan-sha256 PLAN --signing PRIVATE/signing-plan.json --signing-sha256 SIGNING --journal PRIVATE/restored.sqlite --expected-head FINAL_HEAD --pins PRIVATE/independent-pins.json --recovery PRIVATE/recovery.json --recovery-sha256 RECOVERY --output PRIVATE/restored.json

Both the shared-key and signed journal use the same private SQLite
transaction, schema and event-chain implementation, but bind different
protocol commitments. Cross-mode reads and writes fail closed. No
software prevents an administrator from creating another independent
copy or making an external release. These remain research-only
restricted artifacts, not public reports.

## 6. Software tests

    python -m pytest -q tests_unit/test_oversight_shadow_federation_signed_store.py tests_unit/test_oversight_shadow_federation_signatures.py tests_unit/test_oversight_shadow_federation.py tests_unit/test_oversight_shadow.py

The test suite includes the published RFC 8032 Ed25519 public-key known
answer vector and synthetic exact local replay, key substitution, invalid
signatures, changed pins and coordinator public-only verification. These
are software checks, not a clinical trial or security certification.
