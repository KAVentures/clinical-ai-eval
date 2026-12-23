# Selective custody delivery for independent federation reviewers

The full coordinator recovery contains restricted aggregate receipts
from multiple sites. A site-local auditor should not receive other
sites' outcome counts just to review the exact receipt for their
own site. This extension adds a selective delivery path to the
independently signed custody review protocol.

The original fixed-cutoff terminal coordinator history is still the
authority. Its full replay occurs at an approved custodian. The
custodian commits to the complete terminal receipt-pin roster,
including explicitly absent sites, with an ordered, domain-separated
SHA-256 binary Merkle tree. Each site receives its original signed
receipt and only the corresponding authentication path. No other
site receipt or complete terminal recovery is included in delivery.

This is restricted data minimization, not anonymity, differential
privacy, a trusted timestamp or a signed proof of institutional
identity. The original federation buyer lock and custody review
plan still contain opaque site identifiers, commitments and public
keys for the entire prospectively frozen roster. Sibling hashes and
small known rosters may permit inferences about absence or membership.
The recipient's access must be independently approved.

## 1. Independent full-history anchor

Use the original terminal recovery and independent site receipt pins.
An approved independent custodian replays the complete original
signed coordinator history before preparing the anchor. The anchor
binds the buyer lock, review protocol, federation and signing plans,
terminal recovery, terminal head and terminal signed report.

    python -m caeval.oversight_federation_custody_delivery_cli anchor --lock PRIVATE/buyer-lock.json --lock-sha256 LOCK --review PRIVATE/review-plan.json --review-sha256 REVIEW --recovery PRIVATE/coordinator-recovery.json --recovery-sha256 RECOVERY --expected-head TERMINAL_HEAD --site-pins PRIVATE/site-pins.json --output PRIVATE/delivery-anchor.json

Independently verify and retain the exact anchor digest, then
communicate it separately to the authorized reviewer. A self-supplied
digest from an untrusted delivery is not an independent pin.

    python -m caeval.oversight_federation_custody_delivery_cli verify-anchor --lock PRIVATE/buyer-lock.json --lock-sha256 LOCK --review PRIVATE/review-plan.json --review-sha256 REVIEW --recovery PRIVATE/coordinator-recovery.json --recovery-sha256 RECOVERY --expected-head TERMINAL_HEAD --site-pins PRIVATE/site-pins.json --anchor PRIVATE/delivery-anchor.json --anchor-sha256 ANCHOR --output PRIVATE/verified-anchor.json

A valid digest or Merkle root alone does not establish that the
anchor describes the genuine complete terminal history. The
independent full-history verifier and retained original pins
remain necessary. A malicious custodian can create a different
anchor if recipients accept its replacement digest without
independent verification.

## 2. Prepare a single approved site delivery

The custodian repeats the full original replay and checks the exact
independently pinned anchor before constructing the site delivery.
Only an original admitted site receipt is eligible. A missing site
cannot be made into a received site or receive a fictitious receipt.

    python -m caeval.oversight_federation_custody_delivery_cli deliver --lock PRIVATE/buyer-lock.json --lock-sha256 LOCK --review PRIVATE/review-plan.json --review-sha256 REVIEW --recovery PRIVATE/coordinator-recovery.json --recovery-sha256 RECOVERY --expected-head TERMINAL_HEAD --site-pins PRIVATE/site-pins.json --anchor PRIVATE/delivery-anchor.json --anchor-sha256 ANCHOR --site OPAQUE_SITE --confirm --output PRIVATE/site-delivery.json

Send the approved recipient the original locked buyer and review
protocols, anchor, their own site delivery and the separately retained
exact digests. Do not send the full original recovery, other sites'
receipt pin map or other site delivery files. The delivery contains
the original site-specific aggregate counts where that receipt was
permitted to release them. The original disclosure rules still apply.

## 3. Verify inclusion and original signature locally

The authorized reviewer checks the fixed scope, roster, anchor,
delivery and site identity using independently retained pins.

    python -m caeval.oversight_federation_custody_delivery_cli verify-delivery --lock PRIVATE/buyer-lock.json --lock-sha256 LOCK --review PRIVATE/review-plan.json --review-sha256 REVIEW --anchor PRIVATE/delivery-anchor.json --anchor-sha256 ANCHOR --delivery PRIVATE/site-delivery.json --delivery-sha256 DELIVERY --site OPAQUE_SITE --output PRIVATE/delivery-verified.json

The verification receipt states that inclusion under the pinned
anchor and the original site signature were verified. It explicitly
does not state that the complete terminal history was replayed
locally or that the external anchor custody was independently
authenticated by the software.

For two to thirty planned sites, the proof has one to five
sibling hashes. The tree uses the sorted site roster and the
smallest power-of-two leaf capacity. Every site leaf binds the
context digest, exact index, opaque site ID and original receipt
pin pair or null. Padding leaves use a separate domain; internal
nodes bind the context, level and ordered child hashes. Left/right
orientation derives from the fixed roster index rather than from
an untrusted caller's direction flags. A valid proof cannot be
substituted into a different buyer lock, review plan, terminal
report, recovery, head or site without changing the commitments.

## 4. Local independent review without other sites' receipts

The site-local source auditor can now use the selective delivery
instead of the complete original terminal recovery. The source
auditor still needs the original private local snapshot, protocol,
journal export and independent pins, plus the local MAC key and
the separately provisioned independent review signing seed.

    python -m caeval.oversight_federation_custody_delivery_cli local-replay --lock PRIVATE/buyer-lock.json --lock-sha256 LOCK --review PRIVATE/review-plan.json --review-sha256 REVIEW --anchor PRIVATE/delivery-anchor.json --anchor-sha256 ANCHOR --delivery PRIVATE/site-delivery.json --delivery-sha256 DELIVERY --site OPAQUE_SITE --observed-at 2026-01-04T00:00:00Z --basis-sha256 SOURCE_REVIEW_BASIS --snapshot PRIVATE/snapshot.json --snapshot-sha256 SNAPSHOT --protocol PRIVATE/shadow.json --protocol-sha256 PROTOCOL --local-package PRIVATE/local-export.json --local-package-sha256 LOCAL_EXPORT --local-head LOCAL_HEAD --local-mac-key PRIVATE/local-key.json --reviewer-seed PRIVATE/reviewer-seed.json --confirm --output PRIVATE/source-review.json

The local verifier reproduces the exact original signed site
receipt from the local data, verifies the independently pinned
anchor proof and produces the same canonical signed custody
statement as the original full-history review workflow. It never
needs or receives other sites' original aggregate outcomes.

The independent key-governance reviewer can record a key status
finding using only the selective site delivery, the relevant
external key governance material and their private review seed:

    python -m caeval.oversight_federation_custody_delivery_cli finding --lock PRIVATE/buyer-lock.json --lock-sha256 LOCK --review PRIVATE/review-plan.json --review-sha256 REVIEW --anchor PRIVATE/delivery-anchor.json --anchor-sha256 ANCHOR --delivery PRIVATE/site-delivery.json --delivery-sha256 DELIVERY --site OPAQUE_SITE --role site_key_governance_reviewer --finding suspected_key_compromise --observed-at 2026-01-04T00:00:00Z --basis-sha256 KEY_REVIEW_BASIS --reviewer-seed PRIVATE/key-reviewer-seed.json --confirm --output PRIVATE/key-review.json

The generic finding path also accepts adverse or unavailable source
findings, but cannot create favorable exact-local-replay attestations.
Private reviewer seeds never leave their approved custodian.

## 5. Central review and native governance

Submit the original canonical signed statements and independently
retained statement digests to the authorized central reviewer.
No new aggregation method or separate clinical evidence state is
needed. The existing complete custody review verifies the original
terminal recovery, complete site pin inventory, every role signature,
and the exact statement bodies. It cannot accept a statement bound
to a forged or substituted terminal report, head or site receipt.

The existing native custody withdrawal path may then act on an
unresolved review status, subject to explicit administrator
authorization. No signed site delivery automatically modifies
clinical systems, evidence maturity, deployment permission or
native committee decisions.

## 6. Software checks

    python -m pytest -q tests_unit/test_oversight_federation_custody_delivery.py tests_unit/test_oversight_federation_custody_review.py

Tests cover all supported Merkle depths, exhaustive small site-presence
rosters, cross-site and context substitution, altered pins, path length,
forged roots, invalid receipt signatures, original local source replay,
canonical statement equality, and a site-local CLI invocation without
full coordinator history or the other-site receipt pin map.

Software verification does not establish the external custodian's
identity, integrity of external source records, independence of
reviewers, key security or clinical validity. Institution-controlled
recipient authorization, secure storage and transmission, independent
governance and clinical acceptance remain essential.
