# Clean-wheel citation workflow acceptance

Issue #160: this software acceptance complements the existing approved
offline release checks, institutional acceptance, and detached citation
checkout tests. The previous wheel rehearsal exercised the experimental
citation assessment family but not the newer retained citation source,
dossier, review and continuity interfaces.

The new runner deliberately uses the existing **synthetic** native
test fixtures and canonical source calculations from the trusted
development checkout. It writes disposable native exports and invokes
the actual installed CLI through the separate approved interpreter with
`-I -B`, outside the checkout. The installed package is never edited
or augmented with pytest or the source fixture modules. The development
environment requires the usual `.[dev]` dependencies.

It first rechecks the approved core wheelhouse and installed release
using the original offline release verifier, and requires the source
checkout HEAD to agree with the approved release's source commit.
Tracked changes to the source reference and fixture code are refused,
and source fixture assertions must be enabled. This does not detect
arbitrary untracked code or authenticate local executables.
It also probes the installed interpreter prefix, isolated import flag,
and the actual application module origins. A passing probe is not a
cryptographic attestation of installed executable bytes.

## Operator command

From the exact trusted source checkout, after building and installing the
approved wheelhouse through the existing offline release workflow:

```sh
python -m tools.issue160_citation_wheel_acceptance \
  --bundle "$APPROVED_CORE_WHEELHOUSE" \
  --approve-release "$INDEPENDENT_RELEASE_ID" \
  --installed "$CLEAN_RELEASE_INSTALL" \
  --source-commit "$RETAINED_SOURCE_COMMIT" \
  --stage-timeout 120 --confirm-trusted-wheels \
  --output "$PRIVATE_CITATION_ACCEPTANCE_RECEIPT"
```

The runner accepts no clinical input paths, provider credentials or
model configuration. It requires a trusted POSIX environment. The
output is an exclusive JSON receipt outside source and approved release
directories. Each installed command receives a sanitized environment
and a private disposable working directory. POSIX process-group cleanup
handles timeouts and leaked child processes; this is not a network
sandbox, a disk quota, or containment of untrusted executable code.

## Checks

The interface inventory is inspected and independently reproduced
through the installed command, and compared to the source result.
For each of the matched and protected synthetic scopes, the runner
creates an initial two-snapshot study dossier and then extends it to
four declared positions with repeated native index commitments.

Every phase checks source freezing, intake derivation, exact intake
member roster and values, intake inspection, independently pinned
source replay, dossier build and exact member comparison, dossier
verification, structured review and replay, overview brief and replay,
and complete brief and replay. It then verifies continuity of the
original checkpoint prefix and the distinction between new declared
positions and independent index commitments. A third two-snapshot dossier leaves both optional analyses unselected.
Strict continuity must refuse this selection change, and the explicit
disclosure mode must report the changed selection without changing the
historical prefix. Wrong index and plan pins, an incorrect review
receipt pin, a mismatched brief mode, an unselected dossier member and
a tampered disposable dossier member must be rejected without publishing
a receipt. Each positive installed stdout response must be
the exact permitted metadata envelope; every receipt is compared
against a source-generated expected value, not just its embedded hash.

The retained summary includes the approved release and source pins,
version, installed module name roster, interface inventory digest and
all 43 stage outcomes per synthetic scope. Refusal stages carry no
success receipt. The report does not include filesystem paths, full
review text, source case content, raw CLI logs or provider data.
A failed or incomplete rehearsal refuses and does not publish a passing
report. The validator checks positive review, brief and continuity replay
commitments against their original stage pins. It also checks the
complete fixed roster and authority
boundaries; it is not evidence that a forged report was actually run.
The actual CI process and independent artifact custody remain separate.

## Regression and CI

```sh
python -m pytest -q tests_unit/test_issue160_citation_wheel_acceptance.py
```

The checkout regression suite covers exact receipt comparisons,
metadata-only stdout, scope and stage completeness, refusal behavior,
installed import origin checks, timeout cleanup, release source pins and
a real synthetic native workflow through a checkout CLI adapter. That
adapter is intentionally not claimed as installed-wheel execution.
The new wheel job step uses the separate approved core interpreter for
the actual acceptance commands, after the existing approved payload
comparison and institutional acceptance steps.

This is synthetic software acceptance, not independent source review,
clinical validity, evidence of actual hospital use, proof of network
isolation, full repository CI or deployment authorization.

## Independent CI receipt custody

For a main-target PR, the wheel job captures the canonical runner
identity from the actual PR merge commit, event base/head, tree, run
and attempt. It uploads a separate citation artifact named
`issue160-citation-<run_id>-<run_attempt>` containing exactly
`manifest.json` and `report.json`. The original institutional
acceptance artifact is preserved. No raw synthetic clinical fixture,
human-readable review text or local file paths are included.

An independent operator retains a plan with this schema:

```json
{
  "schema": "issue160-citation-ci-evidence-plan/1",
  "ci_plan": {
    "schema": "issue160-ci-evidence-plan/1",
    "identity": "<the complete existing canonical CI identity>",
    "workflow_id": 123
  },
  "core_release_id": "<independently retained approved core release digest>",
  "signing_release_id": "<independently retained approved signing release digest>"
}
```

The example identity is a placeholder for the full object, not a literal
string accepted by the tool. Obtain the actual original CI identity and
workflow ID according to the existing CI evidence guide. The core release
ID must be retained independently; deriving it solely from the artifact
under review is not independent approval.

```sh
python -m tools.issue160_citation_ci_evidence pin-plan --plan "$PLAN"
python -m tools.issue160_citation_ci_evidence assess \
  --plan "$PLAN" --plan-sha256 "$PLAN_PIN" \
  --run "$RUN_EXPORT" --jobs "$COMPLETE_JOBS_EXPORT" \
  --artifacts "$COMPLETE_ARTIFACTS_EXPORT" \
  --original-archive "$ORIGINAL_ACCEPTANCE_ZIP" \
  --citation-archive "$CITATION_ACCEPTANCE_ZIP" \
  --output "$NEW_EVIDENCE_REPORT"
```

The adapter reuses the original canonical CI assessment. The three
citation steps must succeed on the same wheel job after the original
required installed acceptance steps. Both artifact archives must match
the provider-exported digests. The citation archive is parsed in memory
under a bounded exact two-file roster; arbitrary files, links, duplicate
names, duplicate JSON keys, and wrong identities are rejected. The
citation receipt must match the checkout and independently pinned
core release ID. Original acceptance blockers remain unchanged; a
successful citation rehearsal cannot override them.

An older successful run without these new steps and archive is
incomplete evidence for this expanded acceptance. The assessment
returns 3 for missing success evidence, 2 for invalid input and 0
only for the complete observed evidence. Use `verify` with the same
inputs plus `--report` and `--report-sha256` to reproduce the result.
Export authenticity, independent runner attestation, independent
clinical validation and release authority remain unestablished.

The citation CI plan also requires `signing_release_id`, independently retained from the approved signing profile used by the original installed acceptance. It must differ from `core_release_id`. Both receipts must match their respective release IDs, the same exact checkout, and the same package version. Neither profile substitutes for the other.
