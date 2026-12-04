# Issue #160 — independent local release replay

The combined CI evidence assessor establishes consistency of the supplied
provider metadata and retained receipts. It does not independently observe
the approved wheel files, the installed file bytes or the source objects.
This companion tool executes the existing read-only application and dependency
comparison tools against an independent review environment and reconciles
their new reports with the original retained evidence.

This is not a new evaluator, risk ledger, installer, clinical validation
procedure or authorization to deploy. No candidate interpreter or package
is executed. The original source, approval and CI evidence schemas remain
unchanged.

## Review prerequisites

Use a trusted reviewer-controlled copy of the exact reviewed tools and Git.
Obtain and authenticate the original complete evidence set as described in
[combined release evidence](ISSUE160_COMBINED_RELEASE_EVIDENCE.md).
Retain the combined plan pin and combined report pin independently of the
files being inspected.

An actual independent comparison requires:

1. A local Git repository containing the original exact PR merge object
   and its source tree and selected source blobs. The tool verifies its
   actual ordered parent identifiers and tree identifier; HEAD need not
   still refer to the merge object. It does not fetch objects, checkout a
   branch, merge or change the repository.
2. The two exact approved original wheelhouses (core and signing) and their
   separately retained approved release IDs, bound in the combined plan.
3. Two separate stopped installations made from these approved bundles
   on the identical supported target interpreter and platform class.
4. The complete historical provider exports, original acceptance archive,
   original payload-comparison archive, combined plan and combined report.

The two wheelhouses and two installation roots must be distinct and
nonoverlapping with one another and the local Git repository. They must be
under trusted IT control with services and writers stopped. No live clinical
workspace is required. Do not copy data or credentials into the review roots.

The existing CI workflow retains metadata reports, not the original
wheelhouses or installations. Independent acquisition and retention of
approved wheel bytes is therefore an operator responsibility. Do not pretend
a newly built wheelhouse with a different release ID is the original one.
If the original bytes are unavailable, record the evidence gap rather than
re-sealing or modifying an approval.

## Run the independent comparison

    python tools/issue160_independent_replay.py \
      --repository /review/source \
      --core-bundle /review/core-bundle \
      --core-installed /review/core-installed \
      --signing-bundle /review/signing-bundle \
      --signing-installed /review/signing-installed \
      --plan /review/evidence/combined-plan.json \
      --plan-sha256 INDEPENDENT_COMBINED_PLAN_PIN \
      --combined-report /review/evidence/combined-evidence.json \
      --combined-report-sha256 INDEPENDENT_COMBINED_REPORT_PIN \
      --run /review/evidence/run.json \
      --jobs /review/evidence/jobs.json \
      --artifacts /review/evidence/artifacts.json \
      --installed-archive /review/evidence/original-installed.zip \
      --payload-archive /review/evidence/original-payload.zip \
      --output /review/evidence/independent-replay.json

The tool first replays the historical combined assessment against the pinned
original plan, report, provider exports and archive bytes. It verifies
the local merge object and re-runs both canonical payload tools for each
local release. It does not reuse the original runner's positive verdict
as an observation of local files. The four newly captured reports undergo
the same receipt consistency validators and cross-profile reconciliation.
A comparison result is then sealed with separate local and historical
receipt digests and stable projection digests.

The resulting report stores field-level difference names, positive/adverse
comparison states, unverified counts and pins, rather than raw file contents
or local paths. It does not store a second copy of the potentially large
native report documents. Exact byte replay requires the original evidence
and local roots again.

## Interpret the results

Each of the four receipt rows has one of the following states:

| State | Meaning |
|---|---|
| exact_receipt_reproduced | Entire canonical native report matches |
| stable_projection_reproduced | Selected source, wheel and installed projections agree, but explicitly unverified metadata differs |
| selected_projection_diverged | At least one selected scope or comparison field differs |
| historical_receipt_missing | Original receipt unavailable; local observation cannot repair the historical gap |

The stable projection omits only native rows classified as unverified
installer metadata or unverified bytecode. It also omits explicitly
unverified bootstrap roots unless their names identify startup hooks.
Missing required RECORD files, changed stable files, unexpected roots,
unexpected package members, unapproved startup hooks, source changes,
dependency changes and unknown or missing comparisons are not excluded.
The difference report retains both historical and local unverified counts.

An exact receipt match does not imply equality of bytes that the native
tools did not read. A cached bytecode file may be altered without changing
either native receipt. A stable projection match is also not a runtime
integrity, reproducible-build, security or publisher-authenticity result.
It is positive only for the selected comparison scope. Run independent
security and runtime integrity procedures separately.

An independently acquired local installation is not an authenticated copy
of the original CI runner. The tool does not claim that its current local
observation establishes historical runner bytes or identity.

A missing historical archive can be omitted from the command only when
the pinned combined report was itself computed with that archive omitted.
Such a replay retains the corresponding historical blocker. Even if all
local comparisons are positive, missing or adverse historical evidence is
never silently promoted. A newly produced or changed combined report
requires its own independent pin.

Exit status:

- 0: the required historical evidence and selected local comparisons agree;
  explicitly unverified differences may still exist.
- 3: structurally valid but incomplete, adverse or divergent evidence.
- 2: unavailable or malformed inputs, wrong approval/source identity,
  unsafe root layout or exclusive output failure.

## Reproduce the review

To rerun the independent review, repeat the original command with:

    --verify-report /review/evidence/independent-replay.json \
    --report-sha256 INDEPENDENT_LOCAL_REPLAY_PIN \
    --output /review/evidence/independent-replay-repeat.json

A new output file must be outside all five reviewed roots. The original is
never overwritten. A prior receipt cannot be used to approve a different
merge commit, release ID or installed payload. Independently retain the
review digest, original evidence and exact trusted tool version.

Keep software verification separate from clinical evidence, hospital
security acceptance, authorized governance and deployment decisions. No
such authority is promoted by the new report.

## Tests

    python -m pytest -q tests_unit/test_issue160_independent_replay.py

The committed native tests generate a real synthetic two-parent Git merge,
approved fixture wheel archives, separate installed trees and historical
synthetic native acceptance receipts. They exercise selected payload tamper
detection, unverified-only differences, missing historical rosters,
mismatched merge ancestry, exclusive scope boundaries and report replay.

Local syntax compilation of both new Python files passed. A separate local
54-case isolated suite against the exact new implementation passed using
stand-ins for the unavailable existing receipt and gate dependencies,
including real Git merge objects and filesystem roots. The full committed
native tests and genuine Clinical AI Eval wheel/CI replay were not run
locally because repository checkout was blocked by DNS. Those checks must
run before relying on this new integration.

## Optional custody of original approved wheel bytes

The CI metadata receipts do not themselves retain wheel bytes. An IT owner
may separately preserve the exact approved wheelhouse, inspect it without
installing code, and restore it into a new private wheel directory using
[the wheelhouse custody tool](ISSUE160_WHEELHOUSE_CUSTODY.md). Retain the
approval ID and archive SHA-256 independently. This is an optional local
custody procedure, not an automatic CI upload, release promotion, or
replacement for the independent review described above.
