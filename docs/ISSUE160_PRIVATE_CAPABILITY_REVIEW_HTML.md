# Private capability review report

This presentation tool makes the existing issue #160 native
capability matrix and advisory worklist readable in a local browser.
It is not a new evaluator, independent qualification procedure, or
an approval dashboard. It does not derive additional clinical
claims or modify any source, receipt, note or requirement.

## Generate the report

Start with the exact independently pinned private combined replay
package described in [ISSUE160_PRIVATE_NATIVE_REPLAY.md](ISSUE160_PRIVATE_NATIVE_REPLAY.md).
Use a trusted local repository containing the pinned Git objects.
The package must contain the retained combined observation. The
matrix capture replays the native assessment and exact source
inventory, then the existing advisory worklist projection derives
the declared requirement review waves.

Choose a new private HTML file outside the repository:

```sh
python -m tools.issue160_private_capability_review_html capture \
  --repository "$TRUSTED_REPO" --package "$PRIVATE_PACKAGE" \
  --manifest-sha256 "$MANIFEST_PIN" --package-sha256 "$PACKAGE_PIN" \
  --confirm-private-custody --output "$PRIVATE_REVIEW_HTML"
```

The command prints the SHA-256 digest of the resulting bytes. Retain
that digest independently with the package and original semantic pins.
Open the generated file locally in an approved browser. It contains
no script, external stylesheet, network-loaded image, form submission,
or remote link. No local server is required.

The report contains internal project metadata, source paths, exact
Git identities, requirement descriptions and review obligations. It
does not contain raw test names, XML, private note bodies, captured
output or tracebacks. Even minimized project metadata may be
sensitive. Do not publish, upload or send the report without explicit
authorization. Use an access-controlled output directory.

## Review sequence

Use the section navigation to inspect:

- **Overview:** all frozen requirements and source-state counts;
  unavailable and unanchored requirements, and reported
  checkout-wide blockers.
- **Evidence identity:** exact base, candidate, tested merge, run
  attempt, package, checklist, native matrix and worklist digests.
- **CI and tests:** required jobs and archive observations for the
  whole checkout. No passing job is allocated to individual
  requirements.
- **Review sequence:** declared prerequisite waves and proposed roles;
  no claim that prerequisites are completed or that reviewers are
  assigned.
- **Requirements:** every original requirement, proposed workflow,
  remaining gap, selected source paths, exact path-level associations
  to dependencies and advisory work items. Expand each requirement
  to inspect its details.
- **Capabilities:** selected source inventory and remaining
  qualification obligations.
- **Dependencies:** exact declared proposals, selected paths and
  other changed-path denominators, and global review obligations.
- **Limitations:** the retained scope notes and limits of all
  underlying observations.

A selected source path may be unchanged, changed, present only in
the candidate, or unavailable. These states refer to exact
source entries, not functional correctness. A requirement without
a mapped anchor remains visible; inspect its declared mapping and
remaining gap. No requirement or task is closed by the report.

## Optional supplemental Python matrix evidence

If the independently retained package includes exact artifact
metadata for the minimized Python test receipts, obtain the
original archive bytes through approved custody as described in
[ISSUE160_MINIMIZED_PYTEST_CI_EVIDENCE.md](ISSUE160_MINIMIZED_PYTEST_CI_EVIDENCE.md).
Add the private archive directory to the capture command:

```sh
python -m tools.issue160_private_capability_review_html capture \
  --repository "$TRUSTED_REPO" --package "$PRIVATE_PACKAGE" \
  --manifest-sha256 "$MANIFEST_PIN" --package-sha256 "$PACKAGE_PIN" \
  --archives "$PYTEST_ARCHIVE_DIR" --confirm-private-custody \
  --output "$PRIVATE_REVIEW_HTML"
```

The canonical test-matrix reconciler checks the exact metadata,
archive bytes, candidate identity and native matrix again.
An omitted archive directory means the supplemental layer was not
requested. An explicit empty directory means that supplemental
observations were requested but no exact archives were supplied.
These states are different and are displayed separately.

The report displays each Python environment separately. Missing
counts are labeled Not observed rather than shown as zero. A
reconciled receipt reporting no cases for a tracked path displays
zero. Reported passing, failing, errored and skipped counts remain
distinct. Shared selected paths can appear in more than one
requirement; they do not represent independent additional cases.
Do not add counts across requirements or Python versions to infer
clinical coverage or independent test denominators.

## Reproduce the report

Verify a previously generated report using the original pinned inputs
and the independently retained HTML digest:

```sh
python -m tools.issue160_private_capability_review_html verify \
  --repository "$TRUSTED_REPO" --package "$PRIVATE_PACKAGE" \
  --manifest-sha256 "$MANIFEST_PIN" --package-sha256 "$PACKAGE_PIN" \
  --confirm-private-custody --report "$PRIVATE_REVIEW_HTML" \
  --report-sha256 "$PRIVATE_REVIEW_HTML_PIN" \
  --output "$NEW_VERIFIED_HTML"
```

Include the same --archives argument if the original capture used
the supplemental layer. Verification regenerates the entire report
from the original evidence rather than trusting its displayed text.
The output must be a new private path. It must not be written into
the reviewed repository or the private archive directory.

Exit 0 means the view was generated or reproduced. It does not
mean all checks passed or that evidence is sufficient for
qualification. Exit 2 means invalid or unavailable input. The
native evidence reports remain the machine-readable sources for
the observed integration and qualification states.

## Focused staging preflight

The staging branch has a supplemental workflow
`Issue 160 staged evidence preflight` covering the native replay,
review journal, capability matrix, minimized pytest evidence and
offline presentation. It runs only on the designated staging
branch and does not replace the required main-target PR CI matrix.
The groups are independent, with fail-fast disabled, and begin
with syntax compilation and pytest collection.

Before moving the staging branch into the main-target integration
PR, inspect the exact workflow result and fix any failures.
If no staging run is registered, the workflow definition alone is
not test evidence. On an approved local checkout, the equivalent
presentation tests can be run with:

```sh
python -m pytest -q tests_unit/test_issue160_private_capability_review_html.py
```

The synthetic tests validate deterministic rendering, complete
requirement navigation, exact evidence provenance, escaped text,
missing reports, private file output and byte-level reproduction.
They are not clinical evaluation outcomes.
