# Issue #160 — installed RECORD and launcher consistency

The existing dependency payload comparison checks stable installed bytes
against independently pinned wheel bytes. The installer, however, rewrites
the wheel's RECORD ledger and may generate command launchers. These are not
the same as independently approved original wheel files. This adjunct
inspects those ownership records and declared command names without running
the installed interpreter, packages or entry points.

It uses the canonical approved release and native dependency comparison;
it does not create a second release approval, installation or risk system.
It is an optional additional review tool, not a new required wheel CI step.

## Scope and input

Use a trusted reviewer-controlled copy of the exact tool and Python
interpreter on the same supported target platform as the approved release.
This version supports the standard POSIX venv layout only. Windows launcher
formats and other installation schemes require a separately reviewed
implementation. Stop all candidate services and writers, and use a
privately controlled installation root.

Retain the independently approved release ID and the original approved
wheelhouse. Use the existing offline installer procedure to stage only
trusted packages. This audit never installs, activates or executes them.

    python tools/issue160_install_record_audit.py \
      --bundle /review/approved-wheels \
      --approve-release INDEPENDENT_APPROVED_RELEASE_ID \
      --installed /review/stopped-installation \
      --output /review/receipts/installed-record.json

The tool recomputes the original native dependency receipt and validates
its scope and complete row consistency. The source commit and approved
release identity come from that independently pinned original wheelhouse.
It then reads each approved distribution's rewritten installed RECORD,
using strict bounded CSV parsing. The resulting evidence report retains the
dependency receipt commitment, exact RECORD hashes, ownership claims,
selected comparison states and declared launcher observations.

## Ownership and stable-file checks

- The entire approved stable site-file roster must be represented in the
  correct distribution's installed RECORD. Its claimed SHA-256 and length
  must agree with the corresponding approved wheel member, and the fresh
  native payload check must have observed exact installed bytes.
- The rewritten RECORD must exist, list its own path and not self-hash.
  A missing RECORD or omitted approved file is explicitly adverse.
- Different approved distributions may share a namespace directory but
  may not claim the same installed file or case-aliased paths. A foreign
  ownership claim cannot establish that an approved file is correct.
- RECORD paths must be canonical site-relative names or leading parent
  traversals confined to the standard venv root. Absolute, malformed,
  ambiguous, escaped, duplicate and case-aliased paths are refused.
- Claimed unapproved site files and arbitrary non-site claims are adverse,
  rather than silently trusted because a RECORD lists them.
- Generated installer metadata and bytecode caches tied to an approved
  source path are explicitly unverified. Their contents are not read by
  this adjunct. In particular, direct_url.json may contain private
  locations; its content is never included in the output.

## Command launcher checks

The approved command roster is reconstructed from byte-matching wheel
entry_points.txt metadata (console_scripts and gui_scripts) and supported
wheel .data/scripts members. The tool does not interpret entry-point
targets or execute the scripts. Conflicting approved command declarations,
unsupported nested script layouts and ambiguous metadata are unavailable
evidence.

The standard venv bin directory is inspected at its top level. For each
declared command, its owning distribution must list the launcher in its
installed RECORD, the launcher must exist as a regular unlinked file, and
its measured SHA-256 and length must match the installed RECORD claim.
Other claimed or observed commands are adverse, except known bootstrap
and activation names which are expressly unverified. Symlinked Python
launchers are common in venvs; their targets are not followed or verified.

This is **self-consistency**, not launcher authenticity. Someone who
modifies a generated launcher and rewrites its RECORD can create a
matching claim. The audit never treats that as independently approved
software. Entry point metadata itself is independently compared to the
approved wheel, but matching names do not prove that the generated
launchers implement the intended behavior. Review launcher generation,
interpreter and OS integrity, file permissions, signature/provenance
and actual startup behavior separately.

The audit recognizes supported prefix-relative .data/data claims and
header suffix claims under include, but does not read their contents or
prove complete non-site relocation. Unrecognized non-site claims are
adverse. These observations are not an inventory of every file in the
venv or the host system. Unknown installer layouts should be reviewed,
not accommodated by weakening evidence checks.

## Replay and interpretation

To reproduce the exact report, repeat the original command and add:

    --verify-report /review/receipts/installed-record.json \
    --report-sha256 INDEPENDENT_REPORT_PIN \
    --output /review/receipts/installed-record-replay.json

Use a fresh output outside the inspected wheelhouse and installation.
The previous report is opened with its independently retained pin, the
native comparison and ownership audit are recomputed, and the entire
canonical report must match. A change to a RECORD digest or any selected
comparison changes the replay result. An unchanged report cannot prove
that unmeasured file bytes are unchanged.

| Exit code | Meaning |
|---|---|
| 0 | All selected ownership and launcher-consistency comparisons match |
| 3 | Structurally valid adverse or incomplete selected evidence |
| 2 | Unsupported layout, malformed input, missing approval, or unavailable review |

The output may contain installed paths relative to the venv and hashes,
which can still be institutionally sensitive. Retain the report under
approved custody. No candidate file contents or absolute local paths are
intentionally included. The file and directory checks are not a complete
protection against concurrent mutation, malicious filesystems or aliased
mounts. All review roots must remain stopped and IT-controlled.

The report explicitly retains false flags for RECORD and launcher
authenticity, bootstrap and runtime integrity, dependency safety, clinical
validation, merge and deployment authorization. It is not a hospital
security or clinical qualification.

## Verification

    python -m pytest -q \
      tests_unit/test_issue160_install_record_audit.py \
      tests_unit/test_issue160_install_record_audit_native.py

The new selected ownership tests use actual synthetic wheel archives
and installed filesystem fixtures, including generated launcher claims,
private metadata, shared namespaces, native binaries, script/data/header
members, and optimized bytecode names. They test missing or changed
approved files, malformed claims, unexpected paths, foreign ownership,
duplicates, traversal, hardlinks, symlinks and explicit limitations.

Local execution passed 72 new targeted tests and all 130 existing
application/dependency tests, 202 total. The exact application, dependency
and receipt consistency implementation blob hashes matched the committed
sources. The local canonical gate contained the exact necessary excerpt,
not the complete repository. A separate disposable real pip installation
of two synthetic wheels passed with 29 installed RECORD rows; altering a
generated launcher produced the expected adverse mismatch. These were not
the actual Clinical AI Eval wheels or their real external dependencies.

An additional 16 native approved-release capture/CLI integration tests
passed locally, for 88 new RECORD-audit tests and 218 tests including the
prior application/dependency suite. The canonical approval and report
helpers were locally reconstructed from matching source excerpts; the
complete checkout was unavailable locally because of DNS. The full
repository CI and actual release-wheel replay remain unverified. No
extra workflow or matrix job has been introduced.
