# One-command private capability review directory

This operator convenience command produces a complete local review
directory from the exact retained combined evidence package. It
reuses the existing native capability matrix, advisory worklist,
optional minimized test-matrix reconciliation and offline HTML view.
It does not introduce another evaluator, independently validate
clinical results, or assign actual reviewers.

## Prerequisites

Use the trusted local Git repository containing the original pinned
commits. Obtain the independently retained original private combined
replay package, its manifest digest and its exact outer byte digest.
The package must retain the original combined observation, as
described in [ISSUE160_PRIVATE_NATIVE_REPLAY.md](ISSUE160_PRIVATE_NATIVE_REPLAY.md).

If you want the optional Python test-matrix layer, retain the exact
original minimized archives described in
[ISSUE160_MINIMIZED_PYTEST_CI_EVIDENCE.md](ISSUE160_MINIMIZED_PYTEST_CI_EVIDENCE.md).
The underlying package must include the corresponding exact artifact
metadata. An absent archive is an incomplete observation, not an
invitation to obtain a different attempt or recreate the original ZIP.

All output files contain project-sensitive metadata. They are intended
for authorized local review. Use an approved private parent directory,
not a shared public directory, source repository or archive directory.
The tool does not encrypt the result or establish an access-control
policy for its parent. Do not copy patient material or credentials into
the selected source metadata or review files.

## Prepare a directory

Choose a destination that does not exist. Its parent must already exist.

```sh
python -m tools.issue160_private_review_directory prepare \
  --repository "$TRUSTED_REPO" --package "$PRIVATE_PACKAGE" \
  --manifest-sha256 "$MANIFEST_PIN" --package-sha256 "$PACKAGE_PIN" \
  --directory "$NEW_PRIVATE_REVIEW_DIRECTORY" --confirm-private-custody
```

For supplemental Python matrix observations, add the argument
`--archives "$PRIVATE_PYTEST_ARCHIVE_DIRECTORY"`. Supplying this
argument with an empty directory requests the supplemental layer but
retains no archives. Omitting the argument means the layer was not
requested. The distinction is preserved in the manifest and exports.

The command reproduces the native capability matrix. It derives
the canonical advisory worklist from that freshly computed matrix.
When requested, the canonical minimized pytest reconciler verifies
the exact archives and candidate associations. The offline HTML
renderer uses those same native observations. No source code is
imported from the reviewed checkout merely to generate the report.

The output directory is created exclusively after the native evidence
and derived files have been prepared. On POSIX, the directory is
created with owner-only permissions and the members are written using
the existing exclusive private-file writer. The original source,
package and archive files are not changed. The command refuses
existing destinations rather than replacing them.

## Output files

| File | Purpose |
| --- | --- |
| review-manifest.json | Exact directory member commitments, native evidence pins, denominators and limitations |
| capability-matrix.json | Canonical native source and requirement observations |
| review-worklist.json | Canonical open advisory review tasks and declared prerequisite waves |
| review.html | Offline local browser review of those observations |
| requirements.csv | One row per frozen master requirement |
| capabilities.csv | One row per selected capability |
| selected-artifacts.csv | One row per unique selected source path |
| requirement-path-links.csv | One row per exact requirement/path reference |
| review-tasks.csv | One row per advisory task, including global obligations |
| pytest-matrix.json | Optional canonical minimized Python test-matrix observation |
| test-environments.csv | Optional one row per declared Python environment |
| test-path-environments.csv | Optional one row per selected test path and Python environment |

The optional three files are either all present or all absent. The
manifest commits each member's exact bytes, size and digest. Its own
digest is printed by the command and must be retained independently.
The manifest is published last, after the other files are read back.
A process interruption can leave an incomplete directory; never use
an incomplete directory as a successfully prepared review. Preserve
it for investigation and regenerate to a new directory. No cleanup
or replacement of existing evidence is performed.

## Working with the CSV navigation tables

The JSON reports remain the canonical machine-readable evidence.
The CSV files are derivative convenience views for sorting, filtering
and navigating the reviewed source and open work. They are not a
second independent evidence source. A spreadsheet edit does not
change a source observation or authorize any review.

Import these CSV files as UTF-8 text with automatic formula evaluation
and automatic type conversion disabled. The exporter quotes every
cell and prefixes potentially active text cells with an apostrophe,
including formula-like prefixes obscured by whitespace or Unicode
format marks. These safeguards reduce accidental formula activation
but are not a guarantee about all spreadsheet software. Do not
remove the guard or enable active content. Exact original strings
and numeric types remain in the canonical JSON.

Requirement IDs, Git object identifiers and digests should remain
text. Multi-value convenience cells use a semicolon separator; do not
parse these cells as a canonical relationship format because a
source path or description can contain a delimiter. For joins use
the normalized requirement-path-links table or canonical JSON.

Useful navigation operations:

- Filter requirements by declared review wave, proposed owner or
  source state to inspect remaining gaps.
- Join requirement IDs to their exact path references to locate
  shared selected source anchors.
- Inspect the unique selected artifact table for the exact reviewed
  base and candidate Git entries.
- Filter advisory tasks by proposed role and task kind. A proposed
  role is not a real assignment, and tasks remain open.
- Inspect the capability table even for a selected capability with no
  linked master requirement. A selected capability inventory is not
  a complete implementation or qualification assessment.
- For supplemental test evidence, filter by exact Python version
  and selected test path. Do not combine missing observations with
  zero counts or infer individual case-level correspondence.

### Denominators and absence

The requirement table has one row per frozen requirement, including
unanchored requirements. The normalized link table contains only
explicitly mapped requirement/path references. A requirement without
a mapped path has no row in that link table, but it remains present
in the requirement table. A shared path can occur in several link
rows, so the link row count is not the unique selected source count.

The supplemental test environment table has one row for each of the
three declared Python environments even if no archive is supplied.
The test-path environment table retains every selected test path for
each environment. The value Not observed signifies an unavailable
value, not zero. A zero reported count represents an available
reconciled receipt reporting no cases for that path. An environment
that reported success is not a clinical qualification finding.
Do not aggregate test case counts across Python versions or repeated
requirement references into a putative independent denominator.

## Verify the complete output directory

Use the independently retained review manifest digest and the same
original input package:

```sh
python -m tools.issue160_private_review_directory verify \
  --repository "$TRUSTED_REPO" --package "$PRIVATE_PACKAGE" \
  --manifest-sha256 "$MANIFEST_PIN" --package-sha256 "$PACKAGE_PIN" \
  --directory "$PRIVATE_REVIEW_DIRECTORY" \
  --review-manifest-sha256 "$REVIEW_MANIFEST_PIN" \
  --confirm-private-custody
```

If preparation included supplemental archives, include the same
archive directory argument. The exact byte roster of the supplied
archives must match the original manifest.

Verification first checks the manifest, exact member roster and
every member's digest and byte length. It refuses extra members,
missing files, symlinks, altered bytes and mismatched archive
selection. It then independently rebuilds the native matrix, advisory
worklist, optional test observation and every derived file, and
compares the complete byte roster. This is stronger than merely
checking a caller-supplied manifest against its files. Verification
does not overwrite or regenerate the supplied directory in place.

Exit 0 means the directory was prepared or reproduced successfully.
Exit 2 means invalid/unavailable input or failed output publication.
Neither code means all integration checks passed. Reported global
and supplemental blockers are retained in the manifest and native
reports. All qualification and review decisions remain external to
the export.

## Recipient-side custody inspection

An authorized recipient may receive the exact prepared review directory
without receiving the original Git repository, private combined package
or supplemental archives. If the recipient independently obtained the
expected review manifest digest, they can check whether the delivered
bytes match that commitment.

Before opening the HTML or importing the CSV, run the custody-only
command on the received directory:

```sh
python -m tools.issue160_private_review_directory inspect-custody \
  --directory "$RECEIVED_PRIVATE_REVIEW_DIRECTORY" \
  --review-manifest-sha256 "$INDEPENDENT_REVIEW_MANIFEST_PIN" \
  --confirm-private-custody --output "$NEW_PRIVATE_CUSTODY_RECEIPT"
```

The output must be a new private JSON path outside the received directory.
This command requires no repository or original package. It checks every
retained member against the exact manifest byte commitments, then checks
the retained canonical report envelopes and cross-report identity,
package, matrix and worklist commitments. If the supplemental layer is
present, it checks that the retained report's declared archive
commitments agree with the manifest. The original archive bytes are
not included in this transport inspection.

The inspection receipt distinguishes its own checks from the operations
that have not been performed:

| Inspection field | Meaning |
| --- | --- |
| exact_retained_directory_bytes_match_independent_pin | Received bytes match the independently supplied manifest pin |
| retained_report_scope_commitments_agree | Retained report identities and commitments agree |
| original_package_bytes_replayed | False in custody-only inspection |
| supplemental_archive_bytes_replayed | False in custody-only inspection |
| native_matrix_replayed | False in custody-only inspection |
| native_worklist_replayed | False in custody-only inspection |
| derived_csv_and_html_regenerated | False in custody-only inspection |
| manifest_author_authenticated | False in custody-only inspection |

A hash received together with the same untrusted directory does not
establish independent custody. Obtain the expected digest through a
separate approved channel from the authorized source. Matching bytes
cannot establish that the sender generated the reports correctly.
A sender can regenerate a manifest for changed files; an independently
retained original digest is needed to detect that substitution.

Even a successful custody inspection does not establish that the
HTML is a valid native rendering or that the CSV tables reproduce.
Treat transported content as untrusted until the appropriate review
and security checks are complete. Do not execute or enable active
content. Use the complete verify command on an approved trusted Git
repository and independently retained original inputs when native
reproduction is required. Neither command authenticates the
manifest author, validates a clinical outcome, proves test execution
or authorizes deployment.

## Regression tests

```sh
python -m pytest -q tests_unit/test_issue160_private_review_directory.py
```

The focused staging workflow includes this module. Tests cover exact
reproduction, output boundaries, interrupted publication, tampering,
the normalized relationship denominator, optional archive states and
spreadsheet text handling. Synthetic fixtures are software tests,
not clinical outcomes or independent execution attestations.
