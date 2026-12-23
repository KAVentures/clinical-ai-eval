# Signed federation terminal-history permutation acceptance

This synthetic test adds durable coordinator coverage across every
ordered subset of the three actual native fictional site journals.
All 16 admission histories and eight distinct received/missing-site
rosters are exercised. Each history has a separate owner-only
coordinator database and a restored copy.

The explicit expected release-state oracle retains one registered-frame
release, one privacy-suppressed receipt, one withheld unreconciled
frame, and every nonreceived site as distinct states. Exact aggregate
reports must be invariant to admission order, while different ordered
histories must retain distinct independently pinned heads. A missing
site cannot contribute counts. No pooled risk or denominator is
permitted, and no secret signing seed or site MAC key is exported.

Each admission attempts wrong-site or wrong-receipt pin substitution
before the valid admission. The terminal roster rejects extra or
omitted site pins; after finalization no late receipt or second
finalization is permitted. Every event's sequence, predecessor and
combined plan/key-roster binding are verified. The exact recovery
package must reproduce under the original terminal head, not a head
from another admission order. Changing even an unreceived site's
public key must not reauthenticate the original terminal history.

The separate public-key roster is synthetically generated. Signature
verification does not establish key ownership, source truth, time,
actual site comparability, cross-site patient independence, clinical
qualification or authority. The original candidate is unchanged.

Run:

    python -m pytest -q tests_unit/test_issue160_signed_federation_permutation.py
