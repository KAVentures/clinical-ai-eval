# Disposable end-to-end signed federation acceptance

This is a software acceptance rehearsal for the protected signed
multisite evidence lifecycle developed under issue #160. It is not a
hospital pilot, clinical validation, independent security assessment,
production incident-response certification, trusted signature-identity
service or authorization to deploy clinical AI.

The command creates a new disposable private native buyer workspace,
three independent synthetic local shadow protocols and actual SQLite
source journals. It uses no external network credentials, model calls,
clinical data, installed browser extension or user-supplied patient
material. It exercises canonical production service functions, rather
than manufacturing aggregate reports or importing pytest fixtures.
The private temporary workspaces, synthetic source journals, local
coordinator, workspace backup and restored copy are removed on exit.
Only the minimal software acceptance receipt is published.

Install the repository and optional federation signing dependency in
an approved development or offline test environment. Execute from the
exact pinned software release, not a mutable checkout of unknown
identity:

    python -m pip install -e '.[federation-signing,dev]'

Choose a new private owner-only output directory and file. The default
preset demonstrates missing and adverse evidence:

    python -m caeval.oversight_federation_acceptance --preset missing_and_revoked --output PRIVATE/federation-acceptance.json

The receipt's SHA-256 digest is printed only if the entire command
succeeds and the restricted output is exclusively published. A failure
is a failed software acceptance execution, not a clinical result.
Do not hand-edit a failed or missing receipt into a passing result.
The portable receipt validator checks structure and digest only;
it does not independently prove that the claimed execution occurred.
For reproducibility, rerun the command from the exact pinned release
and retain the independent runner's execution logs and environment
inventory. Fresh native account passwords and audit timestamps make
runs non-byte-identical.

## Presets

The synthetic source frames are fixed and deliberately differ:

| Preset | Received site receipts | Independent custody review | Expected native behavior |
| --- | --- | --- | --- |
| complete | All three: one released, one suppressed, one unreconciled | Both role statements at every site | Existing supplementary metadata remains acknowledged; no clinical authority |
| missing_and_revoked | One released, one absent, one unreconciled | One favorable site, one absent site, one revoked-key finding and missing source review | Unresolved sharing suppressed; distinct administrator withdraws |
| source_discrepancy | All three | One adverse source finding | Unresolved sharing suppressed; distinct administrator withdraws |
| missing_review | All three | One missing key review | Unresolved sharing suppressed; distinct administrator withdraws |

These scenarios explicitly distinguish complete *custody review*
from complete *clinical evidence*. Even the complete preset has
suppressed and unreconciled site evidence. It therefore cannot imply
that all sites disclosed usable clinical results, that the study is
representative, that risk has been bounded, that the clinical model
is qualified or that patient management is safe.

Run each preset with a separate exclusive output file:

    python -m caeval.oversight_federation_acceptance --preset complete --output PRIVATE/complete.json
    python -m caeval.oversight_federation_acceptance --preset source_discrepancy --output PRIVATE/source-discrepancy.json
    python -m caeval.oversight_federation_acceptance --preset missing_review --output PRIVATE/missing-review.json

## Executed service boundaries

The acceptance command requires all fixed check identifiers to be
satisfied. It creates native users and sessions with distinct operator,
unrelated operator, administrator, second administrator and reviewer
roles. It freezes and registers the buyer scope and review protocol
before creating original synthetic source events. The original source
journals independently validate immutable exposure, prediction,
outcome-source, primary-reference and feed-reconciliation chronology.

The original signed site receipts and terminal coordinator are
reproduced through their canonical public-key-only journal backup
and new-path restoration. Missing, suppressed and unreconciled sites
remain visible. An altered independently retained receipt pin is
rejected. No pooled patient denominator or pooled risk is generated.

The native replay bridge constructs the exact restricted package from
the canonical terminal history. The native operator attaches it under
the original registered lock; an unrelated operator cannot access it.
A distinct administrator acknowledges it through full package replay.
The existing committee service explicitly releases only permitted
computation metadata.

Independent source and key reviewers receive only their own original
signed site receipt and Merkle path under a separately reproduced
terminal anchor. Their source-review statements reproduce the
canonical full-history statement bytes. The complete central review
replays every received statement and preserves missing and adverse
findings. A separately authorized administrator admits the exact
report, and duplicate admission is rejected.

For unresolved reports, current committee sharing and supplementary
suite/agent job projections are suppressed without changing historical
association status. The native browser renderer presents the restricted
review status without local outcome counts, signatures, source records
or key material. The original canonical required-suite coverage is
unchanged. The full native HTTP router is not mounted by this command;
that remains an additional integration acceptance gate.

An unresolved report can be used by a distinct administrator to
record an explicit evidence-linked terminal withdrawal. The original
admitting administrator cannot authorize that path. The exact native
withdrawal receipt is recovered and independently verified. For the
complete preset the evidence-linked unresolved-withdrawal path is
rejected, and the original metadata remains acknowledged. Ordinary
emergency administrative withdrawal is a separate native operation.

Before restoration, the acceptance command records independent
native custody, federation, association and committee inventories.
It creates a stopped-workspace backup using the existing canonical
backup service, retaining one disposable valid session in the
backup specifically to test revocation. Restoration into a new
workspace must revoke the old session, preserve all independent
inventories, reproduce the native current view and recover the same
durable withdrawal receipt where applicable. These are disposable
synthetic recovery checks, not a real institutional continuity drill.

## Scope of verification

The fixed receipt includes preset, check identifiers and synthetic
administrative site-status counts. It contains no local clinical
source objects, raw site-level outcomes, key material, signature
bytes, user passwords, native workspace paths or original source
packages. The sanitized receipt is not a trusted external attestation.
A site-status count describes receipt and custody availability,
not a clinical event rate.

The full pytest suite exercises every preset and structural receipt
rejection cases:

    python -m pytest -q tests_unit/test_oversight_federation_acceptance.py tests_unit/test_oversight_federation_custody_review.py tests_unit/test_oversight_federation_custody_delivery.py tests_unit/test_oversight_federation_replay_bridge.py tests_unit/test_oversight_shadow_federation_signed_store.py

Run the complete repository and combined integration CI as well.
Do not infer passing integration from successful targeted mathematical
checks or from source code being present. Actual multi-institution
studies, clinician reference validity, independent key and source
custody, privacy governance, approved deployment and external
hospital operational/security acceptance remain separate requirements.
