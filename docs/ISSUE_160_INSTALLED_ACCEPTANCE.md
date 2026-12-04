# Issue #160: combined installed-wheel acceptance

The integrated candidate includes multiple synthetic acceptance modules.
Running them only from the source checkout cannot detect omitted package
files, dependency drift, or errors that occur only in a clean installed
environment. The installed acceptance gate reuses the canonical offline
wheel verifier and executes the original acceptance entry points through
the approved installation's interpreter.

The gate currently requires POSIX process-group handling. It is not a
Windows service acceptance claim. Do not execute arbitrary untrusted
wheels. Use an approved isolated disposable test host, with loopback
permitted and external network access restricted by the host. This tool
does not itself establish network isolation.

## Release procedure

Prepare the approved wheelhouse using the existing offline_release
procedure, with the optional federation-signing extra and its complete
dependency closure included. Retain the exact source commit and approved
release ID independently. Install side by side into a new approved
directory. The ordinary minimal-core wheel acceptance remains a separate
check; optional cryptography is not made a mandatory runtime dependency.

Use the trusted checkout's runner against the actual installed environment:

    python tools/issue160_installed_acceptance.py --bundle APPROVED_WHEELHOUSE --approve-release RELEASE_PIN --installed INSTALLED_RELEASE --source-commit FULL_COMMIT --stage-timeout 300 --confirm-trusted-wheels --output PRIVATE/report.json

The bundle is verified and its source commit compared with the separate
expected commit before any installed-code smoke test. The approved
cryptography wheel is required for this particular full acceptance
profile. The original installed-release receipt, dependency consistency,
package inventory and existing CLI smoke checks are rechecked.

Seven fixed stages are executed in separate disposable directories:

| Stage | Canonical acceptance module |
| --- | --- |
| hospital-launch | caeval.hospital_launch_acceptance |
| native-mcp | caeval.evaluator_native_mcp_acceptance |
| protected-handoff | caeval.oversight_institution_acceptance |
| federation-complete | caeval.oversight_federation_acceptance |
| federation-missing_and_revoked | caeval.oversight_federation_acceptance |
| federation-source_discrepancy | caeval.oversight_federation_acceptance |
| federation-missing_review | caeval.oversight_federation_acceptance |

Each stage is executed via the approved interpreter with isolated Python
module search, a private temporary home, no inherited model API keys,
no inherited application source override or Python path, and a bounded
execution timeout. The POSIX process group is terminated when the stage
ends or times out. This is not a sandbox against malicious installed code.

The runner requires an exact recognized synthetic receipt, not merely
exit status zero. It checks all native handoff and federation check IDs,
the exact synthetic federation roster and state counts, receipt digest,
scope and negative authority flags. The module-specific expected schemas
are deliberately closed. When a canonical acceptance schema changes,
review the runner and its corresponding fixture tests together rather
than loosening the receipt check.

Every stage is attempted even if another fails. The report retains
only fixed stage identity, state, exit status, and a digest of a
successfully validated receipt. It never includes temporary paths,
raw child stdout/stderr, credentials, case text, or individual site
outcomes. Raw stage diagnostics and synthetic receipts remain in
disposable directories and are deleted at exit. For diagnosis, rerun
the specific canonical module separately with the approved installed
interpreter, from a private temporary directory and the same approved
synthetic configuration. Do not point the diagnostic command at real
institutional workspaces or provider endpoints.

The report is exclusively published outside the bundle and install
directories. Its digest commits to the source/release identity and
complete fixed stage result roster. Structural report validation does
not independently authenticate execution, attest installed executable
bytes, or substitute for trusted CI records and independent review.

Exit statuses:

- 0: every installed synthetic acceptance stage passed.
- 3: a report was published but one or more stages failed or timed out.
- 2: preconditions, integrity, execution setup or report publication failed.

## CI integration

The existing wheel job keeps its minimal-core acceptance and existing
self-service/research rehearsals. The additional step builds an
independently verified signing-enabled dependency bundle and runs this
gate. No separate workflow or matrix job is introduced. Actual runtime
acceptance remains pending until that job succeeds for the exact
combined candidate. A queued workflow, a correct receipt fixture,
or a passing orchestration unit test cannot establish this result.

## Tests and limitations

    python -m pytest -q tests_unit/test_issue160_installed_acceptance.py

The orchestration tests exercise real disposable subprocesses that emit
synthetic fixture receipts; they do not execute the full installed
clinical application. They test strict receipt validation, process
timeouts, nonzero exits, missing output, environment filtering, exact
source/release identity preconditions, and structural report validation.

The seven-stage gate does not replace full repository CI, browser and
agent acceptance across all supported platforms, independently approved
clinical research, security testing, or actual institutional operational
acceptance. No clinical validation, real hospital acceptance, network
sandbox, production approval or deployment authority is claimed.
