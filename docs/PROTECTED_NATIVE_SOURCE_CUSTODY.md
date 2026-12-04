# Source-bound protected physician studies in the native institution

Issue #160 requires a clinician to be able to independently review a
specific frozen case and candidate response in the native application,
without installing software on a hospital workstation or obtaining
unrestricted case-vault access. This extension supplies an optional
source-bound mode for the existing protected native audit ledger.

It reuses the native keyed dataset-integrity and holdout bridge,
the original probability/discovery draw, the original blinded
reviewer packet and reference ledger, the existing native access
database and native institutional browser. It does not expose the
generic DirectoryVault API, create a second clinical source record
system, execute target or judge models, or assert clinical safety.

## 1. Data custody and permitted reviewer projection

Institutional IT must provision a separate, approved private POSIX
directory, owned by the service account and accessible only to that
account. Use approved encrypted storage and an independently governed
source retention/backup policy. This is a bounded local text projection
mechanism, not hospital-grade key management or general source-vault
implementation. It assumes trusted operating-system administration
and does not protect against a malicious service account with access
to the source objects.

The source root must be an absolute, existing owner-only directory,
with no symlink in the specified ancestry. It must not be a native
workspace, descendant of the workspace, or ancestor containing the
workspace. The service uses a private directory handle and no-follow
relative reads. Only regular, single-link, owner-only files with exact
committed content are accepted. Windows source-bound browser delivery
is not enabled by this implementation; existing external source
delivery and offline research modes remain available.

For each eligible independent record, the approved custodian
prepares exactly the following reviewer-facing JSON object:

    {
      "schema": "protected-reviewer-source/1",
      "case_as_shown": "Synthetic fictional case text...",
      "candidate_response": "Synthetic fictional candidate response..."
    }

Only the exact approved case and candidate response are supplied.
No additional rubric/defect/label, screening output, patient/record
ID, model identity, priority or route field is accepted. Text is
rendered as escaped text, not executable markup. The schema check
cannot detect PHI, identity disclosure, hidden answers or misleading
instructions embedded in the case/response text. Do not stage any
real clinical source until the institution has approved lawful
processing, ethics/consent where required, purpose limitation,
de-identification, role separation, clinical source truth and
the exact permitted reviewer projection.

The native content_sha256 for each test record must have committed
to the SHA-256 of the canonical ASCII-escaped, sorted, compact JSON
encoding of this exact projection BEFORE the native dataset integrity
receipt and protected holdout binding were frozen. Use
oversight_source_projection.content_digest(value) to calculate it.
The optional terminal newline in the private file is not included
in the content digest. An arbitrary preexisting clinical source hash
cannot be silently treated as a projection hash. A different
projection requires a new externally approved manifest and protocol;
do not rebind the original study to changed text.

## 2. Stage exact independently committed source objects

The trusted local custodian can stage each approved object using the
existing exclusive private JSON publication mechanism. The native
workspace already exists; the operator supplies the independently
retained native content digest, not a digest read from an untrusted
document as authority.

    python -m caeval.oversight_source_cli --workspace WORKSPACE stage --source PRIVATE/source.json --source-root CUSTODY --content-sha256 CONTENT --confirm

Each file is stored as CONTENT.json in CUSTODY. The writer never
overwrites an existing source object. An already-present exact object
is idempotently verified; a changed, noncanonical, linked, oversized,
or improperly permissioned object is rejected. If publication fails
after the exclusive link, inspect and verify before retrying. No
source text or native record identity is printed.

All command placeholders are illustrative: substitute the actual
private paths and independently retained digests. The CLI must run
in the approved local administrative environment. It is not a public
upload tool, remote MCP operation or HTTP endpoint.

## 3. Replay the native holdout and prepare the entire source roster

Use the original protected holdout bridge to freeze the exact
native test partition, with the original native dataset-integrity
receipt, unique patient/lineage/content grouping and the protected
sampling protocol. The clinical source and endpoint scope must be
independently governed.

Keep the native and opaque HMAC keys in a separate private file with
exactly native_key_hex and opaque_key_hex fields containing distinct
32-byte lowercase hex values. Never expose them on argv, to a
browser, reviewer or external model.

The source custody preparation command replays the original native
keyed receipt and holdout binding using the complete restricted
native manifest, sidecar metadata and frozen settings. It then
constructs a full source roster and verifies every committed source
object, not just selected audit/discovery cases:

    python -m caeval.oversight_source_cli --workspace WORKSPACE prepare --manifest PRIVATE/manifest.json --receipt PRIVATE/native-receipt.json --keys PRIVATE/keys.json --metadata PRIVATE/metadata.json --settings PRIVATE/settings.json --holdout-binding PRIVATE/holdout.json --holdout-binding-sha256 HOLDOUT --source-root CUSTODY --governance-basis-sha256 GOVERNANCE --output PRIVATE/source-roster.json --confirm

The resulting roster includes the exact plan and scope, original
holdout binding commitment, external governance basis and a complete
ordered mapping of opaque unit and source commitments to projection
content digests. It omits original native record, patient, lineage,
site keys and raw text. The roster remains restricted custodian
metadata, not a public disclosure or reviewer packet.

Retain the source-roster digest independently. At native registration,
the native service verifies the exact independent roster pin, plan and
complete frame, and rechecks every source file. The native service does
not hold the original dataset HMAC keys or independently replay the
private native manifest at each registration. The separately governed
preparation and retention of the independent pin are trust requirements.
A digest supplied solely by the same untrusted object is not proof of
source origin.

Check exact current custody without changing the study or files:

    python -m caeval.oversight_source_cli --workspace WORKSPACE check --plan PRIVATE/plan.json --plan-sha256 PLAN --roster PRIVATE/source-roster.json --roster-sha256 ROSTER --source-root CUSTODY

Resource bounds: 2,000 source units, 128 KiB canonical projection per
unit, 48,000 characters per text field and a 64 MiB total verified
source-byte budget. The native study retains its existing 1,000
selected-unit limit and other ledger resource bounds. These are
software limits, not scientific sample-size recommendations.

## 4. Native study registration and deployment

The native authenticated custodian creates the original protected
study from its exact plan and independently pinned roster:

    python -m caeval.oversight_native_audit_cli --workspace WORKSPACE --user CUSTODIAN create --plan PRIVATE/plan.json --plan-sha256 PLAN --source-delivery-basis-sha256 ROSTER --source-roster PRIVATE/source-roster.json --source-root CUSTODY --confirm --output PRIVATE/created.json

Both source-roster and source-root must be supplied together.
The source-bound mode is part of the immutable native study binding;
the complete metadata roster is recorded in the native access database
and bound to the existing native audit log during creation. It cannot
be removed or silently downgraded to external delivery. An existing
externally governed study retains the original native binding format,
workflow and canonical ledger behavior. No previously frozen plan
can be registered twice.

Use the original screening and draw CLI before review. No target
model execution, automatic scoring or clinical approval is implied.
See PROTECTED_NATIVE_AUDIT_WORKFLOW.md.

The centrally configured native institutional application supports
the optional CAEVAL_PROTECTED_SOURCE_ROOT environment setting in the
existing local or gateway-authenticated WSGI app factory. The trusted
IT administrator configures the exact separate root. The existing
reference local serve command accepts the corresponding
--protected-source-root option. No request parameter or browser form
can select or change the filesystem location.

Preflight checks the private directory configuration, not the actual
content of all bound studies, gateway connectivity, encryption,
production authorization or reviewer credentials. Check the source
rosters independently under the approved custody process.

## 5. Reviewer workflow and source release

The reviewer accesses the ordinary native institutional HTTPS browser.
The existing session/SSO, native role and exact frozen study assignment
checks apply. The original reviewer packet remains the sole authority
for which opaque units are currently assigned.

A source-bound study shows an explicit open-source action for each
visible assigned item. The POST requires the original native CSRF and
origin checks, exact study, own current packet digest and opaque unit.
A different reviewer, unassigned account, stale packet, unselected
unit, raw native identifier, arbitrary path or supplied projection
digest cannot request a source. The third reviewer receives only
the original ledger's eligible adjudication assignments.

The server checks the frozen source roster, retrieves the exact
committed projection through the configured private directory handle,
validates byte/hash/permission constraints and records an immutable
first-release receipt under the native account. Subsequent opens
verify the same bytes and record a repeated-open audit event. The
first receipt is not overwritten. Source text is returned only after
the native transaction commits. The response is no-store, escaped
plain text and uses the existing security response headers.

The reviewer can submit a single reference verdict directly from
the source page or use the existing bounded batch submission. Every
source-bound submitted unit requires its own previous verified
release to that exact reviewer account, including indeterminate
verdicts. A missing or unreadable source remains unsubmitted and
contributes to missingness at fixed study end; the software never
invents a non-event or assumes a reference was available. A source
receipt from another reviewer cannot satisfy this requirement.

The release receipt records server-side verification and authorized
release of bytes. It does NOT prove the response reached the client,
the physician read or understood the case, the reference is correct,
or independence actually occurred. Self-reported review time remains
self-reported. Preserve separate clinical governance and approved
endpoint rubrics.

## 6. History, retention and recovery

The native source inventory checks the exact roster, native
first-release receipt digests and access audit history. It replays
the original canonical ledger at each release interval. A first
release must match the own packet that existed at its native audit
sequence, and every source-bound submitted reference must have
its own matching release before the reference event. A later
receipt cannot retroactively satisfy an earlier review. Missing,
orphan, duplicate, reordered or invalid source metadata is refused.

The native retention view and preview include the source metadata
inventory and its digest, never mark source metadata eligible for
automatic deletion, and refuse inconsistent history. Native
backup/restore checks the metadata, not external source bytes.
The separate source root, approved clinical source text, raw native
manifest and keys require their own institution-approved encrypted
backup, retention and recovery process.

An administrator can retain a separate native source metadata pin:

    python -m caeval.oversight_native_audit_cli --workspace WORKSPACE --user ADMIN source-inventory --output PRIVATE/source-before.json

After stopped-service backup/restore to an approved new workspace,
compare the exact metadata inventory:

    python -m caeval.oversight_native_audit_cli --workspace RESTORED --user ADMIN check-source-checkpoint --checkpoint PRIVATE/source-before.json --checkpoint-sha256 SOURCE_INVENTORY --output PRIVATE/source-after.json

Independently verify and restore external source custody and
reconfigure the native app before resuming reviews. The original
restricted canonical ledger dossier remains unchanged and replayable.
It does not include raw source text or independently authenticate
historical native actors. The native source inventory supplements
that original dossier; it is not itself an external signature,
timestamp or clinical certification.

## 7. Portable independently replayable source-delivery evidence

The final original protected ledger dossier is still the canonical
scientific research artifact. Export it at the exact final ledger head
and retain its digest independently:

    python -m caeval.oversight_native_audit_cli --workspace WORKSPACE --user CUSTODIAN dossier --study STUDY --head FINAL_HEAD --output PRIVATE/original-ledger.json

The native source evidence supplement now provides a restricted
portable envelope that contains the unchanged original canonical
dossier, exact native source-study binding, complete source roster,
ordered native mutation audit index and ordered first-release
receipt index. It does not contain raw reviewer-facing source
text, private native record/patient/lineage identifiers or HMAC keys.

Obtain the native binding digest from the original native study
creation or manager status, and use the separately retained roster,
original ledger-dossier and final head pins. Export only through
the authenticated owner/administrator boundary:

    python -m caeval.oversight_native_audit_cli --workspace WORKSPACE --user CUSTODIAN source-dossier --study STUDY --head FINAL_HEAD --binding-sha256 BINDING --roster-sha256 ROSTER --ledger-dossier-sha256 ORIGINAL_DOSSIER --output PRIVATE/source-dossier.json

The exporter verifies the native source inventory and canonical
ledger history in one native transaction and reconstructs the
original dossier. It refuses an unfinalized study, externally
governed (non-source-bound) study, different binding, changed
roster, stale final head or changed original dossier digest.
A nonowner operator or reviewer cannot export the package.

The offline custodian can independently replay the portable package
without a live institution database or native session. Keep all
pins separately from the package, including the final portable
source evidence digest:

    python -m caeval.oversight_native_source_dossier_cli --package PRIVATE/source-dossier.json --package-sha256 SOURCE_DOSSIER --study STUDY --binding-sha256 BINDING --roster-sha256 ROSTER --ledger-dossier-sha256 ORIGINAL_DOSSIER --head FINAL_HEAD --output PRIVATE/source-verification.json

The verifier recomputes the original canonical scientific dossier
and uses the SAME source timeline checker as native retention and
backup. It checks every canonical mutation's actor, kind, event
digest and strictly increasing native audit sequence; every
first-release receipt's exact study, reviewer, source, projection
and own packet commitments; absence of duplicate release or sequence
collisions; and the historical assignment state immediately before
every release. Every submitted reference must have a matching
previous release. It separately counts first releases, submitted
references, and released-but-unsubmitted items, preserving missing
references and the original statistical analysis. It refuses later
receipts retroactively placed after a review.

The evidence is restricted, not publication-safe. The original
dossier still contains sensitive research labels and opaque
commitments. Neither the portable package nor its digest
authenticates historical actors, native database administrators,
source origin, external clocks or signatures. A separately
retained package pin is necessary to distinguish a changed package
from the original export. Offline replay does not read or
authenticate the external source bytes. Independently replay the
private native holdout and run the approved source-custody check
when external source availability and origin are relevant.

## 8. Software acceptance and remaining gates

The committed synthetic suite exercises native holdout binding,
permission/link/byte tamper rejection, complete frame verification,
native account assignment, exact browser host/origin/CSRF, escaped
source rendering, stale packets, separate reviewer releases,
release-before-verdict, third adjudication, fixed-end dossier,
source metadata chronology, backup/restore, deployment
configuration and independent portable source evidence replay.

    python -m pytest -q tests_unit/test_oversight_native_source.py tests_unit/test_oversight_native_source_dossier.py tests_unit/test_oversight_native_audit.py tests_unit/test_oversight_holdout_evaluator.py tests_unit/test_oversight_study_ledger.py tests_unit/test_institution_access.py tests_unit/test_institution_backup.py tests_unit/test_institution_retention.py

This is a required acceptance command, not a claim that the full
native suite passed. The source schema and exact file checks do
not replace independently approved data governance, verified
clinical reference materials, physician qualifications, actual
clinical studies, source privacy and security assessment, release
acceptance, representative performance/load tests or regulatory
review. The feature authorizes no clinical treatment, delegation
or deployment.
