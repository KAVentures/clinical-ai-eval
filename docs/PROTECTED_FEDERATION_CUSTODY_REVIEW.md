# Independent signed federation custody and key-status review

Issue #160 requires independently inspectable evidence, including the
ability to reconsider it after an incident or evidence-integrity concern.
The original terminal signed federation verifies integrity under the
prospectively pinned original site keys. That does not establish key
ownership, key noncompromise, source authenticity, local replay by an
independent reviewer, or trusted chronology.

This extension introduces a separate review protocol for those concerns.
It keeps the original fixed-cutoff study and signed coordinator recovery
immutable. No new clinical estimator, autonomous safety verdict, risk
score, live monitoring or deployment control is introduced.

## 1. Roles and custody

For every prospective site, designate a local replay auditor and a
signing-key governance reviewer. Independently document their identity,
permissions, role separation, training and organizational independence.
Each role uses a distinct Ed25519 public key, also distinct from every
original site signing key and from all other review keys. Key separation
is a technical check only; it cannot establish that the same person
does not control multiple keys.

The replay auditor must be permitted to access the original local
clinical source journal and exact local MAC key, and to receive the
restricted terminal coordinator recovery and receipt pin roster.
The latter may contain other sites' aggregate outcome counts.
Do not circulate it to site personnel unless that cross-site access is
separately approved. This workflow does not provide a selective
inclusion-proof format or enforce site-specific recipient authorization.
The original site signing seed is never needed for the review.

The signing-key governance reviewer needs approved access to the
terminal recovery and the relevant external key governance records,
not the original local source records or MAC key. External identity
verification, hardware-backed key storage, certificate validation,
revocation checking, compromise investigation and trusted time remain
separate institutional responsibilities.

The outputs are restricted review records, not public attestations or
anonymized datasets. Even an opaque site identity or a small number of
site status counts can disclose information.

## 2. Freeze the independent review roster

Use the original prospective federation buyer lock. Before any local
accrual, prepare a review spec with exactly these fields:

    {
      "frozen_at": "2026-01-01T12:00:00Z",
      "review_as_of": "2026-02-01T00:00:00Z",
      "review_governance_sha256": "...",
      "reviewer_roster": {
        "opaque-site-a": {
          "local_replay_auditor": {
            "public_key_hex": "...",
            "role_basis_sha256": "..."
          },
          "site_key_governance_reviewer": {
            "public_key_hex": "...",
            "role_basis_sha256": "..."
          }
        },
        "opaque-site-b": {
          "local_replay_auditor": {
            "public_key_hex": "...",
            "role_basis_sha256": "..."
          },
          "site_key_governance_reviewer": {
            "public_key_hex": "...",
            "role_basis_sha256": "..."
          }
        }
      }
    }

The roster must cover every original site, including a site that
ultimately contributes no receipt. The declared review cutoff must be
after the original study cutoff and no more than 366 days later.
This is a fixed protocol constraint, not a recommended clinical
monitoring interval. The review period does not extend the study
outcome horizon or permit updating the original outcome counts.
The freeze time is an attestation; retain the exact plan digest
through an independent governed process before data collection.

    python -m caeval.oversight_federation_custody_review_cli freeze --lock PRIVATE/buyer-lock.json --lock-sha256 LOCK --spec PRIVATE/review-spec.json --output PRIVATE/review-plan.json

Retain the plan and pin separately. In a native buyer workspace, the
buyer lock must already be registered by its original custodian. A
distinct active administrator must then register this exact review
protocol **before the native buyer evidence association is attached**:

    python -m caeval.oversight_native_federation_custody_cli --workspace WORKSPACE --user ADMIN register --lock PRIVATE/buyer-lock.json --lock-sha256 LOCK --review PRIVATE/review-plan.json --review-sha256 REVIEW --registration-basis-sha256 EXTERNAL_REGISTRATION_BASIS --confirm --output PRIVATE/native-review-registration.json

The native record pins the original buyer lock registration, complete
review plan digest, governed review window and external registration
basis. It does not store the reviewer roster or its key material.
The account's local audit order proves only that the native record
precedes native attachment, not that it precedes real-world accrual.
Use separate independent preregistration before any clinical data
collection. A duplicate or later native registration is rejected;
do not change the review protocol to accommodate observed findings.

Recover an exact registration record through the native authenticated
CLI if exclusive output publication was interrupted:

    python -m caeval.oversight_native_federation_custody_cli --workspace WORKSPACE --user ADMIN registration --lock-sha256 LOCK --output PRIVATE/native-review-registration-recovered.json

Review keys are generated and
provisioned under independent institutional custody. Each private
seed file contains only seed_hex, the 64 lowercase hex characters
representing a high-entropy 32-byte seed. Use approved private
directories. Do not put secret values in command-line arguments.

## 3. Independent local source replay

The original coordinator must have finalized under the complete
independently retained signed receipt pin map. Export the exact
terminal recovery package and preserve its original head and digest.
A nonreceived site cannot have a review statement about a received
site receipt. Its absence remains explicit in the final report.

To attest favorable local replay, use the original site snapshot,
protocol, local journal export, independent digest pins and MAC key.
The local review command invokes the original site replay verifier,
which reconstructs the exact signed site receipt from that source.
A different local snapshot, plan, export, head or key fails closed.

    python -m caeval.oversight_federation_custody_review_cli local-replay --lock PRIVATE/buyer-lock.json --lock-sha256 LOCK --review PRIVATE/review-plan.json --review-sha256 REVIEW --recovery PRIVATE/coordinator-recovery.json --recovery-sha256 RECOVERY --expected-head TERMINAL_HEAD --site-pins PRIVATE/site-pins.json --site OPAQUE_SITE --observed-at 2026-01-04T00:00:00Z --basis-sha256 SOURCE_REVIEW_BASIS --snapshot PRIVATE/snapshot.json --snapshot-sha256 SNAPSHOT --protocol PRIVATE/shadow.json --protocol-sha256 PROTOCOL --local-package PRIVATE/local-export.json --local-package-sha256 LOCAL_EXPORT --local-head LOCAL_HEAD --local-mac-key PRIVATE/local-key.json --reviewer-seed PRIVATE/reviewer-seed.json --confirm --output PRIVATE/source-review.json

The exact signed statement binds the original terminal report, head,
original site receipt and key commitment, independent review role,
observation time and external review basis. No raw cases, site MAC
key or review seed is in the statement. A favorable local review
attests that exact replay was checked; it does not attest original
source truth, actual independence or clinical validity.

The generic finding command cannot create the favorable replay
finding. It can record a source reviewer finding of:

- local_replay_discrepancy;
- local_source_unavailable;
- independence_uncertain.

These are reviewer attestations, not automatic diagnoses of the
cause of an error. If local source material is unavailable, do not
manufacture a favorable replay report from the signed aggregate.

## 4. Separate key governance finding

The separate key-governance reviewer records one finding:

- no_known_key_concern;
- key_status_unknown;
- suspected_key_compromise;
- confirmed_key_compromise;
- key_revoked;
- key_ownership_disputed.

No-known-concern is a declared finding based on the separately
documented external review, not a certificate of key security or
automatic revocation validation. The generic signing path cannot
turn it into a local source attestation. Record all concerns,
including uncertainty and inability to obtain current external
evidence. The observation time must lie between the original
study cutoff and the review cutoff; this is consistency checking,
not timestamp authentication.

    python -m caeval.oversight_federation_custody_review_cli finding --lock PRIVATE/buyer-lock.json --lock-sha256 LOCK --review PRIVATE/review-plan.json --review-sha256 REVIEW --recovery PRIVATE/coordinator-recovery.json --recovery-sha256 RECOVERY --expected-head TERMINAL_HEAD --site-pins PRIVATE/site-pins.json --site OPAQUE_SITE --role site_key_governance_reviewer --finding suspected_key_compromise --observed-at 2026-01-04T00:00:00Z --basis-sha256 KEY_REVIEW_BASIS --reviewer-seed PRIVATE/key-reviewer-seed.json --confirm --output PRIVATE/key-review.json

Retain each statement's exact digest through independent custody.
The statement does not rotate, revoke or replace a site key and
does not rewrite an original signed receipt. A genuine compromise
investigation may invalidate confidence in the evidence even when
the historical mathematical signature remains verifiable.

## 5. Reproduce the complete custody review

Prepare a mapping of every planned site to both role statements.
Each role has either the exact signed statement or explicit null.
Independently prepare a second complete map with the corresponding
statement digest or null. For a nonreceived original site both roles
must be null. A received invalid statement fails the operation,
rather than being treated as an absent statement.

    python -m caeval.oversight_federation_custody_review_cli analyze --lock PRIVATE/buyer-lock.json --lock-sha256 LOCK --review PRIVATE/review-plan.json --review-sha256 REVIEW --recovery PRIVATE/coordinator-recovery.json --recovery-sha256 RECOVERY --expected-head TERMINAL_HEAD --site-pins PRIVATE/site-pins.json --statements PRIVATE/statements.json --review-pins PRIVATE/review-pins.json --output PRIVATE/custody-report.json

The report reconstructs the complete original terminal coordinator
and verifies every supplied role signature. It partitions planned
sites into absent original receipt, missing review, adverse/unresolved
review, or two favorable attestations. Adverse evidence takes priority
over missingness in the site status; the individual missing role
remains visible. All planned sites need two favorable attestations
before the report has no unresolved review status. Even that status
is not a clinical pass, a source truth claim or a guarantee of
key noncompromise.

The verify command accepts the same inputs plus the exact report
and independent report digest. The summary command also verifies
first and emits only a restricted site-state count projection,
not site identities, raw clinical data, site outcome counts or keys.
There is no pooled patient risk or clinical authorization.

The protocol is one fixed review snapshot. It does not implement a
live PKI revocation feed, trusted timestamp service or ongoing key
monitoring. A later concern must be independently investigated and
acted on, including through the existing ordinary administrative
withdrawal path; a favorable historical attestation is not a permanent
clearance. The complete review roster and review output must remain
independently pinned. Selective presentation of only favorable
statements cannot be treated as a complete review.

## 6. Native admission of a complete signed custody report

Once the original buyer association exists, a distinct active
administrator must admit the complete signed custody report. The
native service replays the original terminal and review evidence
and compares it with the exact native scope, terminal report and
independently registered review plan. It does not accept a generic
self-supplied status summary as evidence.

    python -m caeval.oversight_native_federation_custody_cli --workspace WORKSPACE --user ADMIN admit --association ASSOCIATION --expected-head ASSOCIATION_HEAD --lock PRIVATE/buyer-lock.json --lock-sha256 LOCK --review PRIVATE/review-plan.json --review-sha256 REVIEW --recovery PRIVATE/coordinator-recovery.json --recovery-sha256 RECOVERY --terminal-head TERMINAL_HEAD --site-pins PRIVATE/site-pins.json --statements PRIVATE/statements.json --review-pins PRIVATE/review-pins.json --report PRIVATE/custody-report.json --report-sha256 REPORT --admission-basis-sha256 ADMISSION_BASIS --confirm --output PRIVATE/native-review-admission.json

The report admission has no authority to alter patient care, grant
deployment permission, or upgrade a clinical claim. It stores a
restricted administrative summary and report digest, not raw reviewer
statements, site identities, keys, or the original source package.
A review with missing or adverse findings is visibly unresolved.
For an acknowledged native association with an admitted unresolved
review, new committee sharing is refused, already released metadata
is suppressed from newly generated committee views, and the associated
jobs are excluded from current supplementary coverage and agent
computation counts. The historical association status, older frozen
committee snapshots, and original study remain unchanged. The native
manager view distinguishes not registered, not admitted, unresolved
and attestations recorded. Absence of the review is not an implicit
favorable finding.

A second report under the same registered lock cannot overwrite the
first, even if it is more favorable. Further investigations must
retain the historical report and follow a separately governed
process. An exact native report admission can be recovered with the
current association head and original lock digest:

    python -m caeval.oversight_native_federation_custody_cli --workspace WORKSPACE --user ADMIN admission --association ASSOCIATION --expected-head ASSOCIATION_HEAD --lock-sha256 LOCK --output PRIVATE/native-review-admission-recovered.json

## 7. Native explicit withdrawal of supplementary evidence

A review with an adverse or missing finding requires a governance
decision. The native action does not automatically withdraw, stop
a clinical system, alter a committee decision or change patient care.
A distinct authorized active native administrator, different from
both the association custodian and report-admitting administrator,
can decide to withdraw the exact supplementary federation association
using the original complete independently admitted signed review and
an external decision-basis digest.

    python -m caeval.oversight_native_federation_custody_cli --workspace WORKSPACE --user ADMIN withdraw --association ASSOCIATION --expected-head ASSOCIATION_HEAD --lock PRIVATE/buyer-lock.json --lock-sha256 LOCK --review PRIVATE/review-plan.json --review-sha256 REVIEW --recovery PRIVATE/coordinator-recovery.json --recovery-sha256 RECOVERY --terminal-head TERMINAL_HEAD --site-pins PRIVATE/site-pins.json --statements PRIVATE/statements.json --review-pins PRIVATE/review-pins.json --report PRIVATE/custody-report.json --report-sha256 REPORT --decision-basis-sha256 DECISION_BASIS --confirm --output PRIVATE/withdrawal.json

The native operation independently replays the original terminal and
custody evidence outside the database write transaction. Inside the
transaction it rechecks the active administrator, original association,
registered lock, exact event head and complete history. The review
must match the exact native scope, terminal report, recovery and head.
It appends the existing native terminal withdrawal event, with a
digest-bound withdrawal basis. It stores the exact withdrawal envelope and pins it in the same
transaction as the canonical withdrawal event. It stores no review
statements, site keys or clinical records in the native database.

Subsequent native current views and committee projections use the
existing withdrawal semantics. Previously exported frozen committee
snapshots and original research results are not silently rewritten.
The administrator must follow institution-specific communication and
clinical continuity procedures if the evidence had supported other
decisions. This is supplementary metadata withdrawal only.

Retain the withdrawal receipt, report, plan, statements, original
pins and external decision basis separately. If receipt publication
fails after the native transaction, inspect the native history before
any retry. The durable native registry can recover the exact withdrawal receipt:

    python -m caeval.oversight_native_federation_custody_cli --workspace WORKSPACE --user ADMIN recover-withdrawal --association ASSOCIATION --expected-head WITHDRAWN_HEAD --output PRIVATE/withdrawal-recovered.json

The native history and receipt registry are not a source package backup.

Use verify-withdrawal with the terminal native association head,
original withdrawal receipt and its independent pin, plus the same
review materials, to verify the exact historical basis. The original
owner or an administrator can reverify, but only a distinct administrator
can execute this withdrawal. The normal native withdrawal path remains
available for urgent concerns not fitting this locked review protocol.

## 8. Inventory, recovery and retention

The native registry validates the complete record and exact digest
against separate indexed audit entries, including the recorded sequence
of registration, attachment, report admission and any evidence-linked
withdrawal. Tampered, missing or orphan records fail closed. Native
backup and retention already invoke the buyer federation-lock inventory;
that check now also verifies the custody registry. No registry record
is eligible for automatic deletion.

An administrator can retain the complete independent checkpoint
before a stopped-workspace backup and compare after restoration:

    python -m caeval.oversight_native_federation_custody_cli --workspace WORKSPACE --user ADMIN inventory --output PRIVATE/custody-inventory.json

    python -m caeval.oversight_native_federation_custody_cli --workspace RESTORED --user ADMIN check-checkpoint --checkpoint PRIVATE/custody-inventory.json --checkpoint-sha256 INVENTORY --output PRIVATE/restored-custody-inventory.json

This is exact equality of restricted native metadata, not evidence
that original source packages remain available or true. Independently
retain both the native checkpoint and the full external review
materials. Local database and audit integrity do not protect against
an administrator who can replace the entire database and independently
retained checkpoint.

## 9. Software acceptance and remaining evidence gaps

    python -m pytest -q tests_unit/test_oversight_federation_custody_review.py tests_unit/test_oversight_federation_replay_bridge.py tests_unit/test_oversight_shadow_federation_signed_store.py

The synthetic acceptance suite exercises real native site replay and
Ed25519 verification, the frozen key roster, malformed signatures and
pins, role substitution, missing and adverse findings, original report
preservation, native authorization, stale heads, committee withdrawal
semantics, prior protocol registration, one-use report admission,
independent administrator separation, unresolved-sharing suppression,
indexed audit tampering, recovery and offline CLI operation.

These are software tests. Actual reviewer identity, organizational
independence, site source correctness, trust in clocks, key revocation
and noncompromise, privacy governance, approved cross-site custody,
clinical validity and hospital operational acceptance remain separate
requirements. No clinical deployment authorization or live control is
provided.
