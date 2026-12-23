# Issue 160: approved wheelhouse custody

## Purpose and boundaries

Independent installed-release replay requires the exact original approved
wheel bytes, not just package names, receipt hashes, or freshly built
substitutes. The custody tool preserves an already approved wheelhouse
in an ordinary, deterministic, uncompressed ZIP and binds it to the
independently retained release approval ID and archive SHA-256.

This is an optional local or hospital-controlled custody mechanism.
It does not upload archives to CI or a third party, download packages,
install or execute wheel code, or establish that a wheel is safe,
authentic, clinically validated, or approved for deployment. Keep the
archive, approval ID, and independently recorded archive and report
digests under the organization's existing access and retention policy.

## Pack the approved wheelhouse

Use an existing canonical offline-release wheelhouse, on a stopped,
trusted filesystem. The source must have passed the original release
approval procedure; the approval must not be derived from an untrusted
archive. Keep the destination outside the source directory.

    python tools/issue160_wheelhouse_custody.py pack \
      --bundle /review/approved-wheels \
      --approve-release APPROVED_RELEASE_ID \
      --output-archive /review/custody/wheels.zip \
      --output-report /review/custody/pack-report.json

Record the resulting archive SHA-256 separately from the archive itself.
Do not overwrite a prior archive or receipt. Packing revalidates the
original canonical approval and the actual wheel and manifest bytes.
The stored ZIP format fixes ordering and metadata and avoids compressed
expansion; identical approved wheelhouse bytes produce identical archives.

## Inspect without installing

    python tools/issue160_wheelhouse_custody.py inspect \
      --archive /review/custody/wheels.zip \
      --archive-sha256 INDEPENDENT_ARCHIVE_SHA256 \
      --approve-release APPROVED_RELEASE_ID \
      --output-report /review/custody/inspect-report.json

The tool checks the independently pinned archive digest, strict archive
layout, wheel/manifest roster, individual bytes, and canonical release
approval. Inspection stages verified files privately and does not
publish an installed environment or execute package code.

## Restore an exact approved wheelhouse

    python tools/issue160_wheelhouse_custody.py restore \
      --archive /review/custody/wheels.zip \
      --archive-sha256 INDEPENDENT_ARCHIVE_SHA256 \
      --approve-release APPROVED_RELEASE_ID \
      --destination /review/restored-wheels \
      --output-report /review/custody/restore-report.json

Choose a previously nonexistent destination under a trusted, private
parent directory. The tool stages and checks the full roster before
publishing the directory, publishes the manifest last, and removes its
own incomplete output on failure. Do not use the output concurrently
while restore is underway. After success, the restored directory can
be submitted to the existing offline-release verifier and the separate
[installed-release replay](ISSUE160_INDEPENDENT_REPLAY.md).

Restore does not install packages. It preserves the exact original
approved bytes; use a separate, authorized installation workflow.

## Replay a report

    python tools/issue160_wheelhouse_custody.py verify \
      --archive /review/custody/wheels.zip \
      --archive-sha256 INDEPENDENT_ARCHIVE_SHA256 \
      --approve-release APPROVED_RELEASE_ID \
      --report /review/custody/inspect-report.json \
      --report-sha256 INDEPENDENT_REPORT_SHA256 \
      --output-report /review/custody/verified-report.json

Verification recomputes the receipt against the approved archive and
checks the independently pinned prior report. It does not substitute a
new release approval or claim an installed environment is trustworthy.

## Defensive format limits

The archive is limited to the owned stored-ZIP format and at most
1 GiB of wheelhouse data. ZIP64, compression, encrypted or ambiguous
members, unexpected names, duplicate members, unsafe paths, extraneous
archive bytes, inconsistent central/local headers and unsupported
metadata are refused. The independently pinned release manifest
determines the exact expected wheel roster. Files are staged with
bounded streaming, length and digest checks, and final canonical
release verification.

These are deliberately conservative checks, not a general ZIP extractor
or protection against all filesystem races, hostile mounts, or concurrent
writers. Run under a stopped, IT-controlled review root. Output paths
must be fresh. Archive/directory and report publication are separate:
if reporting fails after a verified output is published, retain the
output privately and perform a fresh inspection rather than treating
a missing receipt as success.

Exit 0 means the selected custody checks succeeded; exit 2 indicates
unavailable, malformed, conflicting or otherwise rejected evidence.
Neither exit status constitutes clinical or deployment authorization.

## Verification

    python -m pytest -q \
      tests_unit/test_issue160_wheelhouse_custody.py \
      tests_unit/test_issue160_install_record_audit.py \
      tests_unit/test_issue160_install_record_audit_native.py

The 55 new custody tests include deterministic round trips, approval
and archive pin substitution, bounded archive layout, hostile or
unreferenced metadata/bytes, missing files, exclusive outputs,
restore cleanup, report replay, and audit of restored wheelhouse bytes.
A separate disposable pip installation from two restored synthetic
wheels produced 29 installed RECORD rows and detected a modified
generated launcher. This does not demonstrate replay of the actual
Clinical AI Eval production wheels.

Local combined verification passed 273 tests: 143 new custody and
RECORD-audit tests and 130 previously existing payload tests. Canonical
approval/report helpers were reconstructed locally from matched source
excerpts; the full repository checkout was unavailable because of DNS.
Full repository CI and actual release-wheel replay must still run.
No new workflow jobs or automatic artifact uploads are introduced.
