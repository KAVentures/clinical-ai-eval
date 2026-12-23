# Native protected physician audit research workflow

This is an institutional adapter over the original protected study ledger,
not a new clinical evaluator or new statistical method. It addresses
issue #160 sections 3–5 and 10 by reusing the existing native account
database, audit log and authenticated browser. The canonical protected
study ledger supplies the original frozen plan, screening, draw,
route-blinded reviewer packet, adjudication and final analysis.
A standalone ledger remains available for independent offline replay.
The original externally delivered study mode remains unchanged.
The optional source-bound mode described in PROTECTED_NATIVE_SOURCE_CUSTODY.md
now serves exact approved reviewer-facing projections from separate
private custody. No source text is stored in the native study database;
no target model call, clinical decision authority or deployment approval
is introduced.

## 1. Approved source delivery and native reviewer accounts

The institution approves a separate case/source delivery process,
endpoint rubric, independent physician reference protocol, data custody,
patient grouping, permissions and blinding. The external-delivery mode does not display source material. The optional
native source-bound mode resolves only a frozen opaque assignment to an
independently committed approved projection; it never fetches URLs or
permits reviewers to supply arbitrary server paths. Use the existing native
dataset-integrity/holdout bridge or another separately governed source
delivery process. Actual clinical case delivery and reviewer professional
credentials must be independently verified by the institution.

Provision the three distinct frozen reviewer identities as active
native reviewer accounts using the existing administrative process.
The custodian must be an active administrator or operator and must
differ from every reference reviewer. The study plan's two
primary_reviewers and adjudicator must match the exact native account
IDs. Account authentication establishes the current native account,
not physician qualifications, actual independent review or identity
of historical portable ledger events.

Freeze the original protected audit plan separately using the existing
protected audit workbench. Prespecify the eligible independent frame,
strata, sampling sizes, discovery budget, endpoint, clinically justified
risk ceiling, alpha, reference roles and seed commitment. Protect the
unrevealed random seed until the screening roster has been locked.
The native workflow accepts at most 2,000 frame units, 1,000 selected
units, 24 studies, 50 review rows per service submission and the
original canonical ledger's event limit. Larger studies may use the
approved offline workbench under separate governance. These are
software resource limits, not scientific sample-size recommendations.

The source-delivery basis digest binds the externally approved
procedure. It is not proof of actual source delivery or blinding.
The user must not infer clinical facts from opaque digests.

## 2. Local native-account management CLI

The native local CLI uses the existing local account authentication,
private non-echo password prompt and native service roles. It runs
on an approved institutional administrative environment; ordinary
staff access the reviewer browser without installing Python.
SSO-only identities are not implicitly converted to local accounts.
Native SSO browser identities can still access assigned reviews.
Full study management uses separately approved native local accounts.

Use existing trusted external private custody outside the native
workspace. All inputs are bounded exact JSON; outputs are exclusive
private files. No password, bearer token or unrevealed seed is accepted
on argv. See PROTECTED_INSTITUTION_LIVE_WORKFLOW.md for file custody
and session/receipt recovery semantics.

    python -m caeval.oversight_native_audit_cli --help

In the commands below, uppercase placeholders must be replaced with
actual values and independently retained digests.

Create the native immutable study from the exact original plan:

    python -m caeval.oversight_native_audit_cli --workspace WORKSPACE --user CUSTODIAN create --plan PRIVATE/plan.json --plan-sha256 PLAN --source-delivery-basis-sha256 SOURCE_BASIS --confirm --output PRIVATE/created.json

The receipt contains native_study_id, binding_sha256 and the canonical
ledger checkpoint. The canonical head is
payload.canonical_ledger_checkpoint.payload.head_sha256. Preserve it
independently. The native database stores the complete original freeze
event and the exact native account assignment roster. It refuses a
second registration of the same original plan. It does not import or
rewrite an existing standalone ledger.

Lock each prespecified evaluator's complete screening output roster
using the original evaluator qualification function:

    python -m caeval.oversight_native_audit_cli --workspace WORKSPACE --user CUSTODIAN screening --study STUDY --head HEAD --evaluator-sha256 EVALUATOR --rows PRIVATE/screening.json --confirm --output PRIVATE/screened.json

The row list uses unit_id, source_sha256 and screening_output as in
the original qualification protocol. Every eligible unit is required;
unavailable outputs are explicitly abstain. Screening is permitted
only before the protected draw. These outputs and evaluator identities
are restricted manager/ledger material, not reviewer data.

Open the original protected draw using the committed seed. Put the
unrevealed seed in an approved private JSON file with exactly one
field, seed_hex. Do not send it to the browser or place it on argv.

    python -m caeval.oversight_native_audit_cli --workspace WORKSPACE --user CUSTODIAN draw --study STUDY --head HEAD --seed PRIVATE/seed.json --confirm --output PRIVATE/drawn.json

The native service calls the canonical draw function and applies the
original ledger event. Protected probability selection and separate
discovery are not reimplemented. The database binds the exact event
digest, sequence, bytes, native audit actor and original study head
atomically. The custodian alone can mutate the managerial study
state. Another admin can inspect restricted status but cannot
silently take over the custodian role or rewrite the protocol.

## 3. Native HTTPS reviewer workflow

On the ordinary existing institutional browser, an assigned reviewer
opens Protected physician audit research from their workspace.
The native app performs its current HTTPS host, origin, session/SSO,
CSRF and response-header checks. The native study service rechecks
active role and the exact frozen assignment roster.

The reviewer sees only their own study assignment and own available
item count. The current opaque packet uses the original canonical
review_packet format: endpoint, scope/draw commitments, own reviewer
ID and ordered own unit/source commitments. No stratum, priority,
evaluator outputs, queue membership, other reviewer identity, other
verdicts, global study head or prior labels are exposed. A third
reviewer necessarily knows that a referred item needs adjudication.

Download the own opaque packet if needed by the approved separate
case delivery process. For a source-bound study, the browser can open the
exact approved reviewer projection and requires a verified native source
release before submission. See PROTECTED_NATIVE_SOURCE_CUSTODY.md.
Each screen displays the first 20 currently assigned items, and
permits leaving unreviewed items blank. Submit only reviewed items:
event, non_event or indeterminate under the frozen endpoint rubric,
and self-reported active review seconds. Explicitly attest independent
review under the approved protocol. An attestation is not a verified
clinical reference or actual workload measurement.

The browser never accepts a supplied reviewer identity, source
digest, draw digest or global head as an authority. The server
recomputes the current canonical packet under the write lock,
validates the submitted unit subset and derives original ledger
review rows from the authenticated account and source assignment.
A stale or duplicate packet is rejected. Another primary's independent
submission need not invalidate this primary's packet; a third
reviewer's assignment may change as new disputes become available.

No adjudicator can replace a missing primary or a concordant
determinate pair. These are the original canonical ledger rules.
No reference is fabricated from screening results, and no reviewer
can see other primary labels. Actual reference correctness and
independence still require separately governed validation.

## 4. Fixed-study-end and independent dossier replay

Use restricted manager status to inspect the exact head, counts,
unresolved references and review-record digest:

    python -m caeval.oversight_native_audit_cli --workspace WORKSPACE --user CUSTODIAN status --study STUDY --output PRIVATE/status.json

The browser manager index displays only restricted progress and
current heads; it does not display raw reviewer labels or model
outputs. The local manager status contains the original ledger
progress including probability and discovery counts, missing
reference denominator and review_records_sha256.

At the prespecified fixed study end, explicitly confirm the exact
current study head and reference-record digest:

    python -m caeval.oversight_native_audit_cli --workspace WORKSPACE --user CUSTODIAN finalize --study STUDY --head HEAD --review-records-sha256 REVIEWS --confirm --output PRIVATE/final.json

This calls the original ledger finalization and statistical
analyzers. Missing or indeterminate references remain unresolved,
not successful non-events. The study cannot reopen or rewrite
previous reviews. A new protocol requires a new frozen study.
No finalization implies a favorable safety bound or approval.

Export the exact original restricted ledger dossier:

    python -m caeval.oversight_native_audit_cli --workspace WORKSPACE --user CUSTODIAN dossier --study STUDY --head FINAL_HEAD --output PRIVATE/dossier.json

The dossier is bytewise compatible with the original protected
ledger verify_dossier function. It contains original event history,
audit report and evaluator reports. It does not claim portable
authenticated historical actors: the native role checks are not a
digital signature or proof of clinical qualifications. Independently
retain the dossier digest and ledger head. It is restricted
custodian material, not a publication-safe export.

If the local receipt could not be published after a native mutation,
use index/status to recover the existing exact study head before
retrying. The local file output and native database transaction
are separate; do not assume interruption means no committed state.

## 5. Native backup and retention

The native retention view and offline maintenance preview now retain
all protected audit study histories and bind an independently
replayed inventory digest. No protected study or reference is
eligible for automated deletion. The native backup checks exact
canonical ledger replay, native assignment roster, event bytes,
current head, phase, access audit order, missing/orphan records and
foreign-key integrity. The external source cases are not included
in this store or native backup; their approved custody is separate.

An administrator can retain a pre-backup inventory receipt:

    python -m caeval.oversight_native_audit_cli --workspace WORKSPACE --user ADMIN inventory --output PRIVATE/native-study-before.json

Stop all services/workers and follow the existing offline native
backup and restore procedures. After restoration, compare the
complete native study head inventory against the independently
retained original digest:

    python -m caeval.oversight_native_audit_cli --workspace RESTORED --user ADMIN check-checkpoint --checkpoint PRIVATE/native-study-before.json --checkpoint-sha256 INVENTORY --output PRIVATE/native-study-after.json

The native checks are not signatures or trusted timestamps.
External retained pins are necessary to detect a fully rewritten
metadata and audit history. Native backup/restore is not independent
clinical validation or a guarantee of regulatory compliance.

## 6. Software acceptance and remaining clinical work

The synthetic committed test suite uses real native account
provisioning/login, the original ledger and probability draw,
independent concurrent primary submissions, third adjudication,
stale packet/role/owner rejection, mounted native HTTP routes,
CSRF and source-binding attacks, missing references, private local
management CLI, final original dossier replay and native
retention/backup/restore checks.

    python -m pytest -q tests_unit/test_oversight_native_audit.py tests_unit/test_oversight_study_ledger.py tests_unit/test_oversight_audit.py tests_unit/test_oversight_institution_live.py tests_unit/test_institution_access.py tests_unit/test_institution_backup.py tests_unit/test_institution_retention.py

This command is a required integration test, not a claim that all
tests have run. Approved source-bound custody and browser delivery are
implemented as a separate narrow integration; actual source governance,
reviewed endpoint rubrics, independent reviewer credentials, secure institutional
deployment, study ethics/consent, representative actual clinical
data and independent scientific analysis remain outstanding.
No synthetic fixture establishes clinical safety or actual
physician workload benefit.
