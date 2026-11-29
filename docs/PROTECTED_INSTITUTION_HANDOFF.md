# Protected research replay handoff to a native buyer plan

Issue #160 §§2, 10 and 13 require one institutional application
rather than unrelated research and procurement products. This
extension connects the protected offline replay workbench to the
existing native account, buyer-plan, selection and audit services.

It is a supplementary research association, not a second canonical
clinical evidence graph, procurement verdict, deployment decision,
identity service, patient data store or clinical claim authority.
The native claim and suite-selection services remain authoritative.
A successful replay means the supplied computation reproduced;
it is not proof of clinical validity, actual data custody, verified
runtime identity, or an acceptable risk bound.

## 1. Bind the exact native scope before study freeze

The institution server must load the current saved buyer plan through
the existing native research-to-buyer coverage loader. It checks the
current buyer scope, registered vendor, canonical suite selection,
tool version and definition hashes.

A trusted authenticated server-side caller obtains a scope receipt:

    from caeval import oversight_institution_store as protected

    scope = protected.scope(
        directory, authenticated_actor, buyer_plan_id,
        target_identity_sha256,
    )

The actor must originate from the native authenticated session.
Do not take user_id or role from a request form or agent prompt.
The service rechecks the active native account and role.
Only administrators and operators can use this restricted service.

The target identity digest must bind an externally governed complete
component identity inventory. It is not proof of the actual deployed
target. The scope receipt binds the exact native plan ID, buyer scope
digest, native selection digest and required suite IDs, plus the
target identity commitment. No target name or raw intended-use text
is copied into the receipt.

When freezing the protected replay programme, set each related
job's scope_basis_sha256 to this exact scope receipt digest.
A prior batch not locked to this scope is not silently rebound.
A different native plan/version/selection or declared target
identity produces a different digest.

All job purposes and actual scientific applicability remain
separately governed. The scope commitment is necessary for this
association, not sufficient to establish actual clinical equivalence.

## 2. Associate the exact independently pinned package

Use the existing replay workbench to build and verify a package.
Keep the restricted package in approved local custody. Do not copy
it into the browser or a shared database by default.

Prepare one mapping row for EVERY frozen job, including jobs with
pending inputs, rejected analysis, blocked dependencies, or no
related native suite:

    {
      "job_id": "fixed-primary",
      "related_suites": ["missing_information"],
      "association_basis_sha256": "..."
    }

Replace ellipses with real digests. The suite list must be a subset
of the native required suite roster; it may be empty. This is a
declared relationship supported by a separate association basis,
not execution of that suite. A mapping does not change native
selection, maturity, comparator or clinical requirements.

    result = protected.attach(
        directory, authenticated_actor, buyer_plan_id,
        target_identity_sha256, exact_package,
        independently_retained_package_sha256, mappings,
        custody_basis_sha256, confirmed=True,
    )

Explicit confirmation is required. The server verifies the
entire package through the canonical replay workbench, projects
bounded metadata, rechecks native current scope and role inside
a write transaction and records the association in the existing
institutional access database with the existing access audit log.
The result includes the immutable association digest and zero
event head. Retain both externally.

The full package is not stored. The metadata includes the scope,
package and batch digests, the complete frozen job roster, related
native suite IDs, computation status and result digests. It omits
input values, raw reference labels, native result payloads and
case/unit identifiers. Opaque identifiers may still be sensitive.
This is not a public release or a substitute for source custody.

Duplicate package imports are refused. No existing association is
overwritten, transferred or silently rebound to a different plan.
The limit is 100 associations per native workspace database.

## 3. Independent acknowledgement

A distinct active administrator must independently inspect the
actual package and external association/custody basis. The
administrator cannot acknowledge their own import. An operator,
observer, reviewer or vendor cannot acknowledge an association.

    acknowledgement = protected.acknowledge(
        directory, independent_admin_actor,
        association_sha256, expected_event_head_sha256,
        exact_package, independently_retained_package_sha256,
        independent_review_basis_sha256, confirmed=True,
    )

The service loads the immutable metadata, verifies the exact
package again, and rechecks the active administrator, native
current plan and unchanged association under a write transaction.
The event binds the original association, previous event digest,
sequence, native actor ID and external basis digest. Retain the
new event head independently.

Acknowledgement only changes the administrative status to
acknowledged_metadata_only. It is NOT a clinical approval,
procurement acceptance, regulatory certification or authorization
to execute or deploy. A failed, incomplete or adverse research
result can still be acknowledged as supplementary evidence.
Do not interpret acknowledgement as favorable clinical evidence.

The event table and current head/count are updated atomically in
the existing access database. A stale writer, missing event or
mismatched history is rejected. Trusted OS/database administration
is assumed. Internal hashes do not authenticate past actors to
an external verifier, provide a trusted clock, or prevent a
privileged administrator from rewriting the entire database.

## 4. Inspect the native plan and supplementary metadata

    view = protected.overview(directory, authenticated_actor, buyer_plan_id)

Only an administrator or the owning operator can see an
association; operators see their own associations and admins see
all in that native workspace. Reviewers, observers and vendors
cannot access this restricted view.

Native suite statuses are copied from the original selection:
runnable_not_execution_verified or required_but_not_run.
An acknowledged research job can appear as related metadata,
but canonical_requirement_satisfied always remains false.
The original native required_but_not_run list is retained.
No native claim authority, test result or suite status is modified.

A stale native plan retains the historical association but its
related metadata is no longer projected as current coverage.
A corrupted association is unavailable. Neither case becomes a
successful research finding. The view verifies stored metadata
and event history only; it does not replay the external package.

The read-only native browser adapter is supplied in
oversight_institution_web.py. It uses the canonical page and
escaping helpers and renders a restricted metadata-only view.
It deliberately does NOT implement a second login, server,
browser write endpoint or upload handler.

After the native integration branch is reconciled, its router
owner should mount the exact GET route, AFTER the existing host,
session and SSO checks and BEFORE the native not-found branch:

    if path == protected_replay_web.PATH and method == "GET":
        return respond("200 OK", protected_replay_web.dispatch(
            self.directory, actor, method, path, _query(env)))

Use the actual native import name and existing response helpers.
Do not bypass the native route's origin/session/CSRF controls.
The new adapter is not mounted in the shared router in this PR;
there is no claim of an accessible production browser feature.
The release integration owner must add the native navigation
entry, route tests and accessibility/authorization acceptance.

The trusted attachment and acknowledgement service methods do
not currently have HTTP write routes. A future integration needs
approved bounded upload/worker custody, explicit confirmation,
native CSRF/SSO checks, authorization and safe transaction
reconciliation. Never add a direct browser-controlled path,
execute a model or allow an agent to manufacture an actor.

## 5. Reverify and preserve immutable history

    history = protected.history(
        directory, authenticated_actor, association_sha256,
        independently_retained_event_head_sha256,
    )

The restricted export includes exact association and event
envelopes, recorded state and matching external head. It is
not signed or timestamped and is not publication-safe.

    verification = protected.reverify(
        directory, authenticated_actor, association_sha256,
        independently_retained_event_head_sha256, exact_package,
        independently_retained_package_sha256,
    )

This recomputes the original package and exact handoff, checks
the current native scope and rechecks owner/administrator and
event history under the final transaction. It adds no event,
renews no claim and makes no clinical approval. It rejects a
withdrawn association or stale native plan.

## 6. Withdraw a supplementary association

An active administrator may record a terminal withdrawal
with an explicit external basis and the expected current head:

    result = protected.withdraw(
        directory, authenticated_admin_actor, association_sha256,
        expected_event_head_sha256, "scope_or_target_changed",
        external_withdrawal_basis_sha256, confirmed=True,
    )

Permitted reasons: source_custody_uncertain,
scope_or_target_changed, incorrect_association,
research_protocol_changed, metadata_integrity_concern and
institutional_withdrawal. An administrator may withdraw an
obsolete native scope; a withdrawal is not an operational halt,
patient care action or clinical incident closure.

The original metadata and prior acknowledgement remain
available in restricted history. There is no unwithdraw or
overwrite path. The current native suite projection excludes
withdrawn associations. A newly authorized study association
requires a new independently pinned package and appropriate
new protocol; never mutate the original package.

## 7. Data, governance and integration limits

No actual clinical data transfer, model call, clinical
reviewer authentication, clinical validation, regulatory
authorization or live deployment is established by this
handoff. The native accounts authenticate the institutional
operators/administrators invoking the association service,
not external reviewer identities recorded in research inputs.

Native retention, backup/restore, encrypted storage, institutional
audit export, workspace isolation and signed decisions must be
integrated and accepted by the institution. The new tables hold
metadata only, but the canonical retention inventory must be
reviewed before production integration. This is not a new
retention/deletion authority. The native account database and
existing access audit remain the authoritative local mechanism.

Run the included synthetic tests using actual native buyer
plans, native local accounts, protected audit and reference
sensitivity replay fixtures, independent acknowledgements,
role and owner boundaries, stale scope, withdrawal, corrupt
metadata, missing events and the read-only HTML adapter.
They require the full installed repository and native test
dependencies. Synthetic execution is not a hospital pilot or
clinical qualification.

The remaining shared-router mounting, actual independent
clinical validation, security review, native retention and
release acceptance are explicit outstanding integration gates.
