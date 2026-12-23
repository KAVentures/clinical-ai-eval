# Prospective physician study to institutional research replay

Issue #160 §§2, 3–5, 10–11 and 13 require one evidence lifecycle rather
than disconnected analysis commands. This adapter joins the existing
native buyer-plan scope, original keyed holdout, native protected physician
ledger, source-delivery dossier and existing replay/association services.
It does not add a competing clinical claim graph or statistical engine.

The fixed audit and each prespecified evaluator qualification report
are reproduced byte-for-byte from the final native ledger. No reviewer
labels, screening scores, denominator or result fields are re-entered.
An unavailable prespecified evaluator remains a pending job. A
recomputed report can be adverse or inconclusive. An association is
supplementary research metadata only and never satisfies a native suite
execution requirement or grants procurement/deployment authority.

## 1. Freeze a prospective protocol before source preparation

Use the native buyer-plan browser scope receipt or the authenticated
local protected replay CLI to prepare the exact current saved plan
and externally governed target identity commitment. Keep its digest
independently. The scope binds the exact plan, native selection and
target identity; it is not proof of actual clinical equivalence.

The institution's approved source custodian prepares a protocol
specification with exactly these fields:

    {
      "study_id": "prospective-audit",
      "endpoint_id": "clinically-justified-endpoint",
      "programme_protocol_sha256": "...",
      "runtime_basis_sha256": "...",
      "source_custody_basis_sha256": "...",
      "reference_protocol_sha256": "...",
      "fixed_job": {
        "job_id": "fixed-primary",
        "purpose_sha256": "...",
        "related_suites": [],
        "association_basis_sha256": "..."
      },
      "evaluators": [
        {
          "job_id": "screen-version-a",
          "evaluator_sha256": "...",
          "purpose_sha256": "...",
          "related_suites": [],
          "association_basis_sha256": "..."
        }
      ]
    }

Replace every ellipsis with an actual externally governed SHA-256
digest. The programme/reference protocol must document intended use,
endpoint rubric, independent units, study design, clinically justified
risk ceiling, actual target identity, evaluator version and policies,
sampling, adjudication, independent reviewer roles and custody.
Use an independent preregistration mechanism. The file hash cannot
prove the timing or completeness of that external protocol.

A related suite list is a declared supplementary association, not
a performed test. It may be empty; every named suite must appear
in the exact native required selection. Duplicate suite names,
duplicate job names, or repeated evaluator identities are rejected.
The original native ledger limits the evaluator roster to eight.
One fixed audit is always required.

    python -m caeval.oversight_study_replay_bridge_cli protocol --scope PRIVATE/scope.json --scope-sha256 SCOPE --spec PRIVATE/protocol-spec.json --output PRIVATE/protocol.json

Independently retain the protocol digest printed by the tool.

## 2. Use the existing keyed holdout and source custody

In the original keyed holdout settings, set protocol_sha256 to the
new prospective protocol digest, with the exact same study_id and
endpoint_id. Do this before generating the original protected plan
and before collecting independent outcomes or revealing the seed.

The native holdout scope is derived from the protocol digest, keyed
native partition/manifest/metadata commitments and original study
and endpoint. It is intentionally not identical to the buyer-scope
digest. The new bridge binds the relationship explicitly instead
of comparing unrelated hashes or silently changing the scientific
scope. The underlying data-integrity and source projection tools
must still independently verify the native keyed manifest, partition
receipt, unique declared patient/lineage/content units, metadata and
exact permitted source bytes. The bridge does not carry private keys
or replace those operations.

Use the existing source custody preparation commands described in
[PROTECTED_NATIVE_SOURCE_CUSTODY.md](PROTECTED_NATIVE_SOURCE_CUSTODY.md). Create the
native source-bound study with the exact original plan and roster
before any screening or draw. Keep the opaque source roster and
original keyed holdout binding in approved private custody. From
the authenticated native study status receipt retain its nested
binding envelope as a separate exact JSON file; do not rewrite it.

Prepare the exact portable replay lock:

    python -m caeval.oversight_study_replay_bridge_cli lock --protocol PRIVATE/protocol.json --protocol-sha256 PROTOCOL --holdout-binding PRIVATE/holdout.json --holdout-binding-sha256 HOLDOUT --source-roster PRIVATE/roster.json --source-roster-sha256 ROSTER --native-binding PRIVATE/native-binding.json --native-binding-sha256 BINDING --output PRIVATE/lock.json

The lock binds the exact original plan, native study identifier,
source roster, protocol and immutable replay job roster. It does
not change native study inputs. Independently retain the lock digest.

## 3. Register the prospective lock in the originating native workspace

The exact native custodian who created the study, not another operator
or administrator, must explicitly register the new lock before the
first screening event or protected draw. The native service checks
the active account, exact current freeze head, native plan/binding,
source roster and current native buyer scope under the existing DB
transaction. It records only the immutable registration metadata and
two existing native access-audit entries (study and receipt digest).

    python -m caeval.oversight_native_audit_cli --workspace WORKSPACE --user CUSTODIAN register-replay --study STUDY --head FREEZE_HEAD --lock PRIVATE/lock.json --lock-sha256 LOCK --protocol-sha256 PROTOCOL --confirm --output PRIVATE/registration.json

No scientific ledger event is added. The original freeze head remains
unchanged. This is native administrative preregistration, not a trusted
external timestamp. The metadata cannot be rewritten or replaced.
Existing native studies not using this optional extension preserve
their original behavior, but a locally originating source dossier
cannot later be imported as linked prospective evidence unless its
local registration exists and matches the exact portable lock.

The study custodian can inspect the registration, or recover its
receipt after interrupted local publication:

    python -m caeval.oversight_native_audit_cli --workspace WORKSPACE --user CUSTODIAN replay-registration --study STUDY --output PRIVATE/registration-recovered.json

Native screening now refuses identities outside the registered roster.
It still uses the original complete screening output roster and
canonical qualification computation. If an evaluator is unavailable,
its job remains pending after finalization. No screening is silently
filled, and the original draw/review logic is unchanged.

## 4. Perform the existing native physician workflow

Use the original authenticated native screening, draw and fixed-end
commands. The independently assigned physician accounts review actual
verified source projections through the native HTTPS browser, submit
structured independent reference labels, and use the original third
reviewer adjudication. Actual clinical credentials, case delivery,
rubric validity, representativeness, independence and consent require
separate institutional governance. No software receipt establishes
them. Missing primary/third reviews remain unresolved.

After the prespecified fixed study end, export the original canonical
scientific ledger dossier and the exact native source-delivery dossier.
Retain their digests and the final original ledger head independently.

Use the native source dossier export command documented in the
protected native source workflow. The new bridge takes that exact
portable source dossier as input; it does not read actual source text
or substitute newly assembled reference rows.

    python -m caeval.oversight_study_replay_bridge_cli build --lock PRIVATE/lock.json --lock-sha256 LOCK --protocol-sha256 PROTOCOL --source-dossier PRIVATE/source-dossier.json --source-dossier-sha256 SOURCE_DOSSIER --ledger-dossier-sha256 LEDGER_DOSSIER --head FINAL_HEAD --output PRIVATE/study-bridge.json

The bridge replays the original native source chronology and final
scientific ledger, extracts the original plan, draw, reviews and
prespecified frozen evaluator predictions from the actual ledger
state, and runs the existing immutable replay batch. Every available
report must exactly equal the original scientific report. An
unregistered evaluator in the original dossier rejects the bridge.
A missing prespecified evaluator becomes an explicit pending job.
No failed/pending job can be transformed into a favorable result.

The resulting restricted package contains the exact portable lock,
source dossier and existing replay package. It does not contain raw
native case text or holdout keys. It does contain opaque unit and
reviewer identities, reference labels and other restricted research
metadata, and is not suitable for publication or unrestricted transfer.
The overall bridge is bounded to 100 MiB (the existing private file
writer also includes its final newline in the byte budget); the
underlying replay object, result and original ledger limits still
apply. A larger study must use a separately approved method, never
truncate source material or silently drop a prespecified job.

## 5. Independently verify the bridge

Prepare a private pin file with EXACTLY the following independently
retained values. Do not copy all values from the package being
verified and call that independent verification.

    {
      "bridge_sha256": "...",
      "protocol_sha256": "...",
      "lock_sha256": "...",
      "source_dossier_sha256": "...",
      "native_study_id": "...",
      "native_binding_sha256": "...",
      "source_roster_sha256": "...",
      "ledger_dossier_sha256": "...",
      "ledger_head_sha256": "..."
    }

The bridge digest comes from its approved publication receipt. The
protocol/lock, native registration, roster/binding and original final
dossier/head come from their independently retained originating
receipts. All values must be lowercase 64-character hexadecimal
digests. Pin files are private restricted metadata.

    python -m caeval.oversight_study_replay_bridge_cli verify --bridge PRIVATE/study-bridge.json --pins PRIVATE/pins.json --output PRIVATE/verification-index.json

The verifier recomputes the complete bridge; the output is a
restricted metadata index including exact source provenance pins
and the original prospectively declared suite mappings. It omits
native input values and result payloads. It is not publication-safe.

Extract the existing canonical research replay package for the
institutional handoff:

    python -m caeval.oversight_study_replay_bridge_cli extract-package --bridge PRIVATE/study-bridge.json --pins PRIVATE/pins.json --output PRIVATE/replay-package.json

Extract the mappings list from payload.mappings in the verified
metadata index as an exact JSON array. Do not add, remove or change
any prospectively locked mapping. The replay package digest from the
verified extraction is the ordinary native handoff package pin.

## 6. Attach and independently acknowledge linked metadata

Use the existing native institution CLI, preserving its authentication,
account roles, source custody, confirmation and immutable event-head
controls. Add both source-bridge arguments to the ordinary attach
operation. The custody basis must equal the protocol's originally
declared source_custody_basis_sha256.

    python -m caeval.oversight_institution_cli --workspace WORKSPACE --user OPERATOR attach --plan-id PLAN --target-identity-sha256 TARGET --package PRIVATE/replay-package.json --package-sha256 REPLAY --mappings PRIVATE/mappings.json --custody-basis-sha256 CUSTODY --source-bridge PRIVATE/study-bridge.json --source-bridge-pins PRIVATE/pins.json --confirm --output PRIVATE/attached.json

The service verifies exact current native buyer scope, complete
replay package, prospective job-to-suite mapping and original source
custody commitment. If the originating native study exists in the
same workspace, the service additionally checks its actual native
registration, exact final ledger and first-delivery access history
against the portable dossier under the write lock. Missing or
different local records cannot silently become external provenance.
An imported external study is verified as portable material, not
authenticated as having a trusted external creation time or actor.

Only the restricted metadata index is persisted alongside the existing
immutable association. The original source dossier and replay bridge
remain in approved external custody. The native browser distinguishes
linked provenance from standalone research replay. It does not expose
raw native reports or reviewer labels. Existing standalone replay
associations keep their original receipt format and behavior.

A separate active administrator must independently verify the full
same bridge and acknowledge the exact current head:

    python -m caeval.oversight_institution_cli --workspace WORKSPACE --user ADMIN acknowledge --association ASSOCIATION --expected-head HEAD --package PRIVATE/replay-package.json --package-sha256 REPLAY --basis-sha256 REVIEW_BASIS --source-bridge PRIVATE/study-bridge.json --source-bridge-pins PRIVATE/pins.json --confirm --output PRIVATE/acknowledged.json

A linked association cannot be acknowledged or reverified using
only the extracted replay package. Omission, substitution, or change
of the bridge/pin file is rejected. The ordinary standalone path
cannot retroactively acquire linked provenance during acknowledgement.
Withdrawal and historical inspection retain their original semantics.

No acknowledgement changes the canonical native suite selection,
clinical claim authority, procurement decision or deployment maturity.

## 7. Retention and recovery

The native backup and retention mechanisms verify the native
registration metadata and its exact access audit order. The
registration must appear after the original freeze event and before
the first screening or draw. The original protected study ledger
replays independently; screening identities must be in the locked
roster. Missing, extra or orphan registration records fail closed.

The registration metadata is excluded from automatic deletion.
The native backup does not include portable locks, source projections
or source/replay dossiers held in external private custody.

    python -m caeval.oversight_native_audit_cli --workspace WORKSPACE --user ADMIN registration-inventory --output PRIVATE/registration-before.json

Stop services and follow the existing approved native backup and
restore workflow. After restoring to a new approved workspace,
compare the complete original registration inventory against the
independently retained pre-backup pin:

    python -m caeval.oversight_native_audit_cli --workspace RESTORED --user ADMIN check-registration-checkpoint --checkpoint PRIVATE/registration-before.json --checkpoint-sha256 INVENTORY --output PRIVATE/registration-after.json

The check establishes exact native metadata equality, not external
source availability, legal compliance or a signed external timestamp.

## 8. Required validation and limitations

Run the committed original native source, protected ledger, replay,
institutional handoff and new integrated bridge tests together:

    python -m pytest -q tests_unit/test_oversight_study_replay_bridge.py tests_unit/test_oversight_native_source_dossier.py tests_unit/test_oversight_native_source.py tests_unit/test_oversight_native_audit.py tests_unit/test_oversight_replay.py tests_unit/test_oversight_institution_handoff.py tests_unit/test_oversight_institution_live.py tests_unit/test_institution_backup.py tests_unit/test_institution_retention.py

The new tests exercise the actual native account and original
statistical services, protocol mismatch, fixed/evaluator exact
equality, missing evaluator, late registration, unauthorized roles,
changed pins, source history tampering, private file CLI and
independent acknowledgement downgrade rejection. Existence of a
test is not a passing test result. Combined CI, actual institution
security, representative approved data, independent physician
validation, clinical workload measurement and external replication
remain required. No clinical deployment is authorized.
