# Protected research replay in the institutional application

This integration extends the same native institutional application,
not a new standalone server, login, clinical claim ledger or patient
care executor. It mounts the metadata view introduced by the protected
replay handoff, adds a native-account local CLI, explicitly scoped live
agent aggregate, and metadata checks in the existing native retention
and backup workflow. It does not expose a full research package in the
browser, grant clinical deployment, run a target model, or mark native
suite requirements satisfied.

## 1. Browser workflow: ordinary institutional HTTPS access

The institution configures its existing native HTTPS reverse proxy and
SSO/local accounts. Staff do not need a local Python installation or
clinical workspace filesystem access for the metadata browser view.

An administrator or operator opens Protected research replay evidence
from the workspace dashboard or the link in Candidate intake and
assessment setup on the exact saved native buyer plan. The application
also provides a plan-ID lookup landing page.

The route uses the canonical InstitutionApp with its exact host/origin,
session and optional gateway identity checks, security headers and CSRF
validation. Unknown, extra or duplicate query parameters are rejected.
There is no new authentication mechanism.

- Select the exact saved plan, not a target name or loose vendor label.
- For a current plan, supply the independently governed complete target
  identity SHA-256 and explicitly confirm scope preparation.
- Download the protected scope receipt. Retain its digest separately.
  Set every relevant frozen replay job's scope_basis_sha256 to this
  receipt digest. This does not establish true deployed target identity.
- Inspect pending, acknowledged, withdrawn, stale and unavailable
  associations. Operators see only their own; administrators see all
  associations in the same native workspace. Reviewers, observers and
  vendors cannot access this restricted view.
- A distinct administrator can withdraw a supplementary association,
  binding the exact plan, association, current history head and a
  governed reason/basis. The withdrawal is terminal; no clinical
  deployment, patient action, halt, incident closure or policy decision
  is performed.

The browser does not upload full replay packages, execute expensive
analyses, read arbitrary server paths, transfer native case/reference
content, or acknowledge clinical validity. The local source custodian
runs the existing canonical analyzers using approved local custody.

## 2. Local authenticated source-custody operations

Run the following on an approved local institutional administrative
environment with access to the existing native workspace and private
external research custody. An ordinary clinician workstation does not
need this CLI. This is not a remote MCP mutation service.

    python -m caeval.oversight_institution_cli --help

The CLI authenticates the native local account using a hidden password
prompt, then checks the session and existing service roles. It never
accepts a password or bearer token on argv, in an environment variable
or in a request document. An input source with no secure non-echo
password prompt is refused. SSO-only accounts are not implicitly
converted to local passwords: full-package local operations require
separately approved native local accounts under institutional IT
governance. The browser continues to use its existing SSO identity.

Every command requires a fresh output file in an existing private
directory outside the native workspace. On POSIX, the directory must
be owner-only (0700) and the input files owner-only (0600).
The CLI uses bounded canonical JSON, rejects symlinks, existing
destinations and paths resolving inside the workspace. Full source
packages remain in approved external local custody, not the native
workspace backup. Windows ACL and full directory ancestry protection
must be enforced by trusted IT. Do not copy source packages to a
browser downloads folder or a shared or synchronized directory.

In commands below substitute actual workspace, account, paths and
independently retained digests. The placeholder names are not valid
digests.

Prepare a scope receipt (equivalent to the browser scope download):

    python -m caeval.oversight_institution_cli --workspace WORKSPACE --user OPERATOR scope --plan-id PLAN --target-identity-sha256 TARGET --output PRIVATE/scope.json

Build the exact research package using the existing protected replay
workbench. The external package digest must have been independently
retained; never trust the package's self-supplied digest by itself.
Prepare one mapping row per frozen job, including jobs not ready or
without any associated native suite. See PROTECTED_INSTITUTION_HANDOFF.md
for the exact association mapping format.

Attach only with explicit confirmation:

    python -m caeval.oversight_institution_cli --workspace WORKSPACE --user OPERATOR attach --plan-id PLAN --target-identity-sha256 TARGET --package PRIVATE/package.json --package-sha256 PACKAGE --mappings PRIVATE/mappings.json --custody-basis-sha256 CUSTODY --confirm --output PRIVATE/attached.json

The native DB stores only bounded supplementary metadata and an audit
record. The CLI wraps the returned mutation metadata in a receipt with
the association and event-head digests under native_result. Preserve
those independent pins. No existing association is overwritten.

The distinct administrator independently examines the same source
package and association basis and acknowledges the exact current head:

    python -m caeval.oversight_institution_cli --workspace WORKSPACE --user ADMIN acknowledge --association ASSOCIATION --expected-head HEAD --package PRIVATE/package.json --package-sha256 PACKAGE --basis-sha256 REVIEW_BASIS --confirm --output PRIVATE/acknowledged.json

Acknowledgement is metadata association, not a favorable clinical or
procurement finding. An adverse or incomplete analysis remains adverse
or incomplete. The administrator cannot acknowledge their own import.

The restricted metadata overview is available through the same
native service as the browser:

    python -m caeval.oversight_institution_cli --workspace WORKSPACE --user OPERATOR overview --plan-id PLAN --output PRIVATE/overview.json

Recompute an existing association without adding a review event:

    python -m caeval.oversight_institution_cli --workspace WORKSPACE --user OPERATOR reverify --association ASSOCIATION --expected-head HEAD --package PRIVATE/package.json --package-sha256 PACKAGE --output PRIVATE/reverification.json

Export exact metadata history, without source package content:

    python -m caeval.oversight_institution_cli --workspace WORKSPACE --user OPERATOR history --association ASSOCIATION --expected-head HEAD --output PRIVATE/history.json

Recover the original native association and current history head by
the exact plan and package digests, e.g. after losing a local receipt:

    python -m caeval.oversight_institution_cli --workspace WORKSPACE --user OPERATOR recover --plan-id PLAN --package-sha256 PACKAGE --output PRIVATE/recovery.json

Recovery is a read of the original immutable metadata, not a retry
or re-approval. Only the owner or administrator can recover it.
The full package is not replayed by recovery.

Withdraw the metadata association by exact plan and current head:

    python -m caeval.oversight_institution_cli --workspace WORKSPACE --user ADMIN withdraw --plan-id PLAN --association ASSOCIATION --expected-head HEAD --reason scope_or_target_changed --basis-sha256 WITHDRAWAL_BASIS --confirm --output PRIVATE/withdrawn.json

The output publication uses the existing exclusive atomic private
JSON file writer. A native mutation and its local file publication
are not one transaction. If a mutation returns successfully but its
receipt cannot be written/confirmed, exit code 3 reports the returned
association/head. Use recover or history before retrying. Exit code
2 means rejected or otherwise failed; an interrupted mutation may
still require reconciliation. Exit code 4 means operation output was
published but native session cleanup could not be confirmed; have
IT inspect or revoke it. Exit code 0 means the receipt was published
and local session cleanup returned successfully. No exit code means
clinical validity or approval.

## 3. Read-only existing live agent broker

For approved AI agents, the existing native POSIX live broker has a
new explicitly granted tool, clinical_eval_protected_replay_summary.
It does not add a new MCP server, secret delivery route, or clinical
workspace mount. Existing snapshot exports retain their original
four tools/schema and cannot expose this live-only scope.

Trusted IT creates/uses a private broker generation file and socket
using the existing agent_live_cli. Grant only the new scope when
that is all the agent needs:

    python -m caeval.agent_live_cli issue WORKSPACE --owner OPERATOR --scope clinical_eval_protected_replay_summary --ttl 300 --calls 5 --generation-file PRIVATE/generation --out PRIVATE/replay-token --confirm-sharing

Start the existing broker under its approved native configuration:

    python -m caeval.agent_live_cli serve WORKSPACE --socket PRIVATE/broker.sock --generation-file PRIVATE/generation

Use the existing unprivileged stdio MCP relay in the approved agent
environment (no workspace path or clinical files in the agent):

    python -m caeval.agent_live_cli mcp --socket PRIVATE/broker.sock --token-file PRIVATE/replay-token

Only an active native administrator/operator may own this scope.
Operators see only counts of their own associations; administrators
see workspace-level aggregate counts. No candidate, plan, package,
association, job, scope digest, suite, reviewer, source, clinical
label, result payload or free text is included. The fixed allowlist
enforces nonnegative bounded counts and consistent totals. Pending,
withdrawn, stale and unavailable associations remain distinguishable;
only currently acknowledged associations contribute job counts.
No model result or scientific success is inferred from recomputation.

The same existing grant broker enforces explicit sharing approval,
workspace and generation binding, expiration, revocation and call
budget, including a recheck after computation. The protected scope
also rechecks the restricted account role and prevents returning
administrator-scope data if the account was demoted during the read.
No arguments, write tools or package execution are exposed. A failed
read consumes a reserved call under the existing broker semantics.
This live-only scope does not automatically add a remote HTTP tool
to a different evaluator gateway, and does not permit external data
transfer. IT must independently approve any external AI use even for
aggregate counts. Revoke through the existing broker:

    python -m caeval.agent_live_cli revoke WORKSPACE --grant GRANT

## 4. Native retention, backup and recovery

The native administrator retention page includes protected replay
association and history counts. All protected metadata is excluded
from automatic deletion, including withdrawn/stale records.
The existing approved offline retention preview now binds an exact
protected inventory digest. A changed or inconsistent inventory
blocks stale maintenance approval rather than silently proceeding.

The native backup integrity check inspects replay tables and their
native successful-event audit entries from a read-only DB connection.
It detects an incomplete table set, missing association, extra or
deleted event, incorrect actor/action order, broken event head/count,
or orphan/foreign-key violation. The restored native database runs
the same check. Historical package custody is external and requires
its own approved retention, backup and recovery.

For independently pinned metadata recovery, an administrator can
produce a complete bounded inventory before an offline native
backup and independently retain the resulting receipt digest:

    python -m caeval.oversight_institution_cli --workspace WORKSPACE --user ADMIN inventory --output PRIVATE/metadata-before.json

Stop all services/workers and follow the existing native backup
and restore commands and encrypted storage policy. Do not restore
over a live workspace. After restoring to a new approved workspace,
authenticate a native administrator and compare against the original
independently retained receipt:

    python -m caeval.oversight_institution_cli --workspace RESTORED --user ADMIN check-checkpoint --checkpoint PRIVATE/metadata-before.json --checkpoint-sha256 INVENTORY --output PRIVATE/metadata-after.json

The check requires exact association/event head and count equality.
It does not establish trusted timestamps or signatures, detect an
administrator rewriting both records and audit without a retained
pin, or verify the external clinical source packages. Native restore
revokes restored sessions and grants under its existing policy.

## 5. Verification and remaining acceptance gates

The committed unit suite exercises mounted native HTTP routes with
native accounts, correct/wrong host/origin and CSRF, exact plan
binding, owner isolation, independent acknowledgements, stale
heads, terminal withdrawal, local CLI file custody and receipt
failure recovery, live grant scope/role/revocation, aggregate
redaction, native retention preview and backup/restore. Synthetic
fixtures use the original protected research analyzers.

Run in the full installed checkout:

    python -m pytest -q tests_unit/test_oversight_institution_handoff.py tests_unit/test_oversight_institution_live.py tests_unit/test_agent_mcp.py tests_unit/test_agent_live.py tests_unit/test_institution_retention.py tests_unit/test_institution_backup.py tests_unit/test_institution_access.py

This is an acceptance command, not a statement that all tests
passed. Full combined CI and native release acceptance are needed.
The full-package operations remain local and authenticated;
approved bounded remote attachment/worker custody, broader
reviewer workflow integration, independent security review,
actual representative clinical validation and hospital IT/user
acceptance remain outstanding. No software fixture or replay
establishes clinical safety, procurement suitability or authority
to deploy.
