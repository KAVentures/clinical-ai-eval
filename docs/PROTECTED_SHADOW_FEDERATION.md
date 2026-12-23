# Aggregate-only protected shadow federation

This research workflow extends the existing prospective shadow protocol,
journal, report and private file boundary. It is not a new clinical
estimator, a patient data-sharing platform, or a clinical deployment
controller. Each participating organisation retains its original local
journal, source evidence, event-level identifiers and role assignments.
The coordinator sees only a prospectively enrolled opaque site roster,
a fixed final release cutoff, restricted receipt commitments and the
permitted aggregate count partitions.

## 1. Design and governance

Use only a separately approved shadow research protocol with no
influence on patient management. Do not use this workflow for routine
patient-care monitoring without separate clinical and operational
governance. The original source adjudication and outcome acquisition
remain site-controlled. Each site must independently approve the
endpoint, eligibility, patient linkage, horizon, reference protocol,
component identity, data access, release basis and recipient access.
The federal plan requires matching declared endpoint definition,
reference protocol, independent-unit definition, horizon and mode.
Equal hashes do not establish clinical comparability. Sites may have
different candidate components, populations and scopes; these differences
remain visible as commitments, not assumed equivalence.

The coordinator intentionally does not calculate a pooled clinical risk
estimate or a pooled episode/patient denominator. There is no cross-site
patient linkage. A patient may appear in more than one organisation.
The local registered-frame logical bounds are not sampling confidence
intervals or causal treatment effects. A negative finding, unavailable
site or suppressed cell cannot establish safety. No status is a clinical
pass.

All artifacts below are restricted. The count disclosure rule is not a
privacy guarantee or differential privacy mechanism. External knowledge,
fixed site rosters, zero cells, previous publications and the fact of
suppression can leak information. Even aggregate receipts require
institutional privacy review, approved recipients and governance of
onward sharing. Do not publicly publish any files. Avoid additional looks
or overlapping release scopes unless independently approved.

## 2. Site enrolment before accrual

At each site, prepare the original immutable component snapshot and
single-site shadow protocol. Retain the original exact digest pins
independently. Generate a separate high-entropy 256-bit random key for
each site and provision the key securely to the site custodian and the
approved coordinator. Neither key commitment nor receipt is a public-key
signature. The coordinator possesses the symmetric key and can forge a
MAC, so independent receipt pins and separately verified original local
replay are essential. Never reuse a key across sites or unrelated studies.

The CLI key input is an owner-only JSON document:
 
    {"key_hex": "<64 lowercase hexadecimal characters>"}

Use a secure key provisioning process rather than placing secrets in
shell history or argument values. A key commitment is obtained by:

    python -m caeval.oversight_shadow_federation_cli key-commitment --key PRIVATE/site-key.json --output PRIVATE/key-commitment.json

The output payload contains key_commitment_sha256, distinct from the
output envelope digest. Pass the former to enrol:

    python -m caeval.oversight_shadow_federation_cli enrol --snapshot PRIVATE/snapshot.json --snapshot-sha256 SNAPSHOT --protocol PRIVATE/shadow.json --protocol-sha256 SHADOW --site OPAQUE_SITE --key-commitment KEY_COMMITMENT --site-scope-basis-sha256 SCOPE_BASIS --output PRIVATE/enrolment.json

Provide the enrolment and its independently communicated digest to
the coordinator. The enrolment commits to the local original plan,
component inventory, reference definitions and approved scope basis
without exposing native site names, role identities, case text, keys
or component content. Dates and opaque site identifiers may themselves
be sensitive. Each site must approve release of the descriptor.

## 3. Freeze the complete federation roster

Before the earliest local accrual start, the coordinator prepares a
private JSON spec with these exact fields:

    {
      "federation_id": "federation-example",
      "frozen_at": "2026-01-01T12:00:00Z",
      "as_of": "2026-02-01T00:00:00Z",
      "governance_basis_sha256": "...",
      "release_basis_sha256": "...",
      "minimum_cell_count": 5,
      "sites": [
        {"enrolment": { "...": "exact site envelope" },
         "enrolment_sha256": "..."},
        {"enrolment": { "...": "exact second site envelope" },
         "enrolment_sha256": "..."}
      ]
    }

Replace placeholders with independently retained commitments and exact
enrolments. The example dates and count threshold are illustrative
software inputs, not recommended clinical or privacy standards. The
plan requires two to thirty distinct sites, distinct original protocol
and snapshot pins and distinct key commitments. The fixed cutoff must
be no earlier than every site's final accrual, feed grace and outcome
grace deadline. The declared freeze time must not precede the component
snapshot observation or follow accrual start. These are consistency
checks on attested chronology, not trusted timestamp verification.

    python -m caeval.oversight_shadow_federation_cli freeze --spec PRIVATE/federation-spec.json --output PRIVATE/federation-plan.json

Retain the plan digest independently before collecting data. Do not
change the roster, endpoint, horizon, cutoff, suppression threshold
or site identity after seeing outcomes.

## 4. Local fixed-cutoff release

At the fixed cutoff, use the existing protected shadow journal export
with its independently retained head. Do not substitute a later
journal head or strip events to hide late or negative findings.
The original as-of engine rejects a later event in a supplied prefix.
Keep the journal, original snapshot, protocol, package and independent
pins under the site's approved custody.

Use the dedicated one-shot publication directory rather than the pure
receipt-construction CLI for governed release:

    python -m caeval.oversight_shadow_federation_store_cli publish-site-once --plan PRIVATE/federation-plan.json --plan-sha256 PLAN --site OPAQUE_SITE --snapshot PRIVATE/snapshot.json --snapshot-sha256 SNAPSHOT --protocol PRIVATE/shadow.json --protocol-sha256 SHADOW --package PRIVATE/journal-export.json --package-sha256 EXPORT --expected-head HEAD --key PRIVATE/site-key.json --release-directory PRIVATE/released --confirm --output PRIVATE/publication.json

The private directory must already exist and be owner-only on POSIX.
The deterministic filename is returned in the publication receipt.
A second publication to the same site/plan filename is refused,
including an attempt to replace it with changed counts. Reconcile
ambiguous publication failures using the independently retained original
receipt, not an overwrite. This boundary cannot prevent a malicious
operator from producing an alternative release in another directory.

The site receipt recomputes the original local shadow journal and report,
checks the final outcome grace and closed accrual, and produces exactly
one of:

- released_registered_frame: all local windows have matching feed count
  and roster attestations, no reported administrative integrity gaps or
  concerns, and the count partition satisfies the frozen threshold;
- suppressed_small_cells: the frame is otherwise eligible for restricted
  release, but fewer than two outcome categories are positive or a positive
  outcome cell is below the frozen threshold;
- withheld_unreconciled_frame: source reconciliation or other recorded
  administrative integrity conditions do not permit the numeric release.

For suppressed/withheld receipts, no count, complementary total, rate
or reason-detail list is exported. An unknown reference label is not
a negative outcome. For released receipts, the three category counts
sum exactly to the registered episode denominator. The logical rate
range is [known event / n, (known event + unknown) / n]. No outcome
independence or complete real-world denominator is established.

The pure receipt command and verify-local command are also available
for independent site verification. Their exact arguments match the
publication command except for the release directory and the output
file; verify-local additionally requires the original receipt and
independently retained receipt digest. Verify at the site against the
original data package and exact head. Do not send the original journal
to the coordinator just to verify the restricted receipt.

## 5. Coordinator transactional receipt admission

The coordinator uses a private, newly created SQLite journal:

    python -m caeval.oversight_shadow_federation_store_cli initialize --plan PRIVATE/federation-plan.json --plan-sha256 PLAN --journal PRIVATE/coordinator.sqlite --output PRIVATE/initial.json

The output is a checkpoint. Retain payload.head_sha256 independently
before each subsequent operation. The checkpoint envelope digest is
not the event head. A stale head cannot append or finalize.

Each site must independently communicate its exact receipt digest.
Authenticate the site under the approved external process, check the
digest and use the separately provisioned site key. Admit the exact
receipt once:

    python -m caeval.oversight_shadow_federation_store_cli admit --plan PRIVATE/federation-plan.json --plan-sha256 PLAN --journal PRIVATE/coordinator.sqlite --expected-head HEAD --site OPAQUE_SITE --receipt PRIVATE/site-receipt.json --receipt-sha256 RECEIPT --key PRIVATE/site-key.json --confirm --output PRIVATE/admitted.json

The store authenticates the MAC against the key commitment and enforces
the complete release contract. It never writes keys into the database.
An invalid receipt fails closed; it cannot be silently transformed into
a missing site. Each site can be admitted only once. The checkpoint
contains only administrative admission counts, the roster of receipt
pins, phase and final report digest if any. No interim numeric aggregate
is published by this journal. The raw aggregate receipts are still
known to the coordinator and must remain restricted.

## 6. Terminal coordinator finalization

Prepare a private pin map containing every planned opaque site exactly
once. Set null only for a site whose receipt is explicitly not received.
All admitted receipts require their independently retained exact digest.
A received receipt cannot be removed to improve the report. Separately
prepare the key map containing only admitted sites with their original
64-character private key hex values.

    python -m caeval.oversight_shadow_federation_store_cli finalize --plan PRIVATE/federation-plan.json --plan-sha256 PLAN --journal PRIVATE/coordinator.sqlite --expected-head HEAD --pins PRIVATE/site-pins.json --keys PRIVATE/site-keys.json --confirm --output PRIVATE/final.json

The final transaction reauthenticates every receipt, projects the fixed
site roster, records the complete final pin map and commits the terminal
report and head atomically. Missing sites remain explicit, with no
inferred clinical outcomes. Suppressed and withheld sites remain visible
without numeric counts. No pooled risk or clinical claim is generated.
The journal rejects subsequent admissions and re-finalization.

The stateless aggregate command can reproduce a permitted one-shot
report from the full receipts, pins and keys. It has no persistent
anti-differencing enforcement and must not be used to circumvent the
approved terminal release. A separate authorized protocol is required
for another release. Even the journal cannot stop sharing outside its
approved directory or prevent repeated publication from independent
copies. The system does not automatically enforce the wall-clock
cutoff: the independently governed external custody process must
ensure that the pinned prefix is genuine at the declared time.

## 7. Recovery and independent reauthentication

The original coordinator checkpoint, plan, exact receipt pins, report
and separately provisioned keys are necessary to verify the terminal
journal. Export with the same final head and pin map; the export
recomputes MACs and reproduces the exact report rather than relying on
a mutable cached summary.

    python -m caeval.oversight_shadow_federation_store_cli export --plan PRIVATE/federation-plan.json --plan-sha256 PLAN --journal PRIVATE/coordinator.sqlite --expected-head FINAL_HEAD --pins PRIVATE/site-pins.json --keys PRIVATE/site-keys.json --output PRIVATE/reverified.json

The backup command uses the same arguments with a new output file.
It produces an immutable restricted recovery package of aggregate
receipts and coordinator history, not raw clinical material or keys.
Retain its envelope digest independently. Restore only to a new
approved private journal path, after separately verifying source
custody and ensuring the old copy is not writable:

    python -m caeval.oversight_shadow_federation_store_cli restore-new --plan PRIVATE/federation-plan.json --plan-sha256 PLAN --journal PRIVATE/restored.sqlite --expected-head FINAL_HEAD --pins PRIVATE/site-pins.json --keys PRIVATE/site-keys.json --recovery PRIVATE/recovery.json --recovery-sha256 RECOVERY --output PRIVATE/restored.json

This is exact local metadata recovery, not institutional backup
certification. Encryption, access control, approved storage, credential
revocation, secure delivery, legal holds and clinical continuity remain
external responsibilities. No secret-dependent operation is performed
by the structural checkpoint view; full reauthentication is required
for final export, backup and restoration.

## 8. Acceptance and limitations

Run the new acceptance suite together with the original shadow suite:

    python -m pytest -q tests_unit/test_oversight_shadow_federation.py tests_unit/test_oversight_shadow.py

The new tests exercise original native journal creation and replay,
the exact final source prefix, disclosure suppression, explicit
missingness, mismatched endpoints, stale and altered pins, site key
commitments, MAC validation, authenticated but contract-invalid
receipts, one-shot publication, concurrent admissions, terminal
finalization, recovery and private CLI. Synthetic cases and
computation checks do not establish clinical validity.

No asymmetric signature, independent site identity authentication,
trusted external timestamp, clinical comparability, cross-site patient
independence, actual noninterference, independently verified source
availability, differential privacy, clinical validation, procurement
decision or deployment authorization is claimed. This implements
an offline research coordination path; actual hospital security,
governed multi-institution study, signed evidence infrastructure,
independent scientific validation and native institutional user
acceptance remain necessary.
