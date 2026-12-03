# Issue #160 — selected release payload verification

These two read-only operator tools complement, rather than replace,
the canonical offline installer, source integration gate and installed synthetic
acceptance. They inspect approved artifacts and a stopped installation from
independently trusted tooling. The installed Python interpreter and installed
candidate packages are not invoked by these comparison tools.

A byte match does **not** establish clinical validity, software safety,
publisher authenticity, runtime integrity, successful security assessment,
or merge/deployment authorization. No clinical data are necessary. Perform
the checks in an isolated, IT-controlled release staging area.

## 1. Application source-to-wheel comparison

The application-specific tool reuses the canonical approved release
manifest verifier and pinned local Git tree reader. It checks the complete
selected source roster in the current audited build layout:

| Tracked source | Application wheel location |
|---|---|
| caeval/**/*.py | same path |
| targets/**/*.py | same path |
| selection_rules.yaml | caeval/_data/selection_rules.yaml |
| tests/**/*.yaml | caeval/_data/tests/ |
| configs/**/*.toml | caeval/_data/configs/ |
| prompts/**/*.txt | caeval/_data/prompts/ |
| schemas/**/*.json | caeval/_data/schemas/ |
| casepacks/**/*.py and .json | caeval/_data/casepacks/ (excluding private qualification and caches) |

Unknown tracked runtime extensions and unsupported package layouts are
refused for explicit review. This is the mapping for the current package
and bundle hooks, not an arbitrary-wheel source reproducibility proof.
New package directories, native extensions or data relocation require
deliberate mapping changes. Private qualification files must not be copied.
The complete pinned Git tree commitment is retained; the source comparisons
use the SHA-1 Git blob identity of the selected bytes, while wheel and
installed bytes are also committed with SHA-256.

The approved application wheel must be the current pure-Python layout.
The verifier checks its original SHA-256, strict regular-file ZIP roster,
wheel header, internal RECORD coverage and member hashes, case-folded
namespace conflicts, and full selected payload differences. It refuses
foreign roots, unexpected metadata relocation, ambiguous names, links,
malformed or over-budget archives, and conflicting paths.
Metadata is checked against wheel bytes, not asserted to derive from Git
source. Build tools, build metadata, generated scripts and OS dependencies
have separate provenance and security requirements.

On the exact approved target interpreter and with a local repository
containing the pinned commit:

    python tools/issue160_release_payload.py \
      --repository /review/source \
      --bundle /approved/wheels \
      --approve-release APPROVED_RELEASE_ID \
      --source-commit EXACT_REVIEWED_COMMIT \
      --installed /opt/caeval/releases/APPROVED_RELEASE_ID \
      --output /review/receipts/application.json

The source commit is independently supplied, not accepted from the wheel's
self-declared metadata. The --installed argument is optional; omitting it
retains a source/approved-wheel-only report with no installed verdict.
Use a trusted copy of the verifier and Git, not code provided by the
candidate wheel or a potentially compromised checkout.

## 2. Dependency wheel and installed payload comparison

This tool reuses the same approved release ID and enumerates every approved
distribution, including the application. It verifies all original wheel
hashes, standard SHA-256 RECORD rows, bounded archive members and expected
distribution identities, then builds one collision-checked global roster of
site-package files.

Purelib and platlib root files and wheel .data/purelib and .data/platlib
relocations are mapped to the supported venv site-packages layout. Distinct
wheels may share a namespace directory, but may not claim the same file or
case-folded aliases or file/directory prefixes. PEP 427 scripts, headers
and data outside site-packages are retained as unverified scheme members:
they are not silently treated as byte-identical installed files.
Alternative wheel formats, RECORD algorithms other than SHA-256, or unusual
install layouts are unavailable evidence, not automatically relaxed checks.

    python tools/issue160_dependency_payload.py \
      --bundle /approved/wheels \
      --approve-release APPROVED_RELEASE_ID \
      --installed /opt/caeval/releases/APPROVED_RELEASE_ID \
      --output /review/receipts/dependencies.json

The tool compares every mapped stable file, including native shared
libraries, against its approved wheel bytes; reports missing or altered
files and unexpected files in owned namespaces; and lists top-level
unowned roots and named startup hooks, including .pth files, .egg-link
files, sitecustomize and usercustomize.

The supported installation layout is the current standard Python venv
Lib/site-packages (Windows) or lib/pythonX.Y/site-packages (POSIX). A
different scheme, relocated environment or platform-specific site-packages
layout requires review rather than pretending it is equivalent.

The tool does not verify bootstrap pip, setuptools or their known top-level
roots; their contents are not traversed. It reports these separately, rather
than counting them as approved payload. Additional unexpected top-level
roots block the stable-payload match. A known bootstrap root name does not
prove it contains genuine bootstrap software.

## 3. Meaning of the reports

Both output documents use exclusive creation and a canonical SHA-256
envelope. Save the independently authenticated approval ID, exact source
identity and returned receipt digest in the institution's change record.
Output files must be outside the inspected source, wheelhouse and release
directories.

| Exit code | Meaning |
|---|---|
| 0 | All selected comparisons requested by this invocation match |
| 3 | Structurally valid report with a missing, altered or unexpected selected payload |
| 2 | Evidence unavailable, unsupported layout or invalid input/output; no positive conclusion |

The installed comparison excludes installer-rewritten RECORD, INSTALLER,
REQUESTED and direct_url.json values and does not read their private content.
The required installed RECORD must exist, but its transformed contents are
not trusted. Bytecode caches under __pycache__ are enumerated as unverified
and not deserialized or executed. Cached bytecode, generated entry-point
launchers, installed interpreter and standard library, bootstrap packages,
other system binaries, dynamic library lookup, OS policy, and execution-time
modification are separate concerns. All corresponding authority flags
remain false. An approved .pth file is still executable startup material;
byte equality does not prove that its behavior is safe.

For additional installed RECORD ownership and generated launcher consistency,
see [installed RECORD audit](ISSUE160_INSTALL_RECORD_AUDIT.md). That optional
review compares installer claims against approved stable wheel members and
checks declared launcher names, without treating rewritten hashes as an
independent approval or verifying the installed runtime.

The tool requires a stopped, privately controlled installation and trusted
wheelhouse. Regular files, link and namespace checks, size bounds and
before/after file metadata checks are not a complete concurrency or
filesystem isolation solution. Do not rely on these checks against a
concurrently writable installation, malicious filesystem or untrusted
review interpreter. Some mount-point/junction/parent-directory layouts
require separate IT inspection. No private source or installed unapproved
file contents are included in output; paths and hashes may nonetheless
be sensitive. Retain only under the institution's approved custody.

## 4. Replay and version changes

To independently replay either report, use its original arguments and add:

    --verify-report /review/receipts/application.json \
    --report-sha256 INDEPENDENTLY_RETAINED_REPORT_PIN \
    --output /review/receipts/application-replay.json

The dependency tool accepts the corresponding dependency report and pin.
Do not use the report's self-supplied digest in place of independently
retained evidence. The entire result is recomputed from approved bytes and
the current selected files. Repacked or edited reports, mismatched source
pins, and altered installed files do not reproduce the original result.
A new source or release ID is a new scope; do not silently reuse old reports.

## 5. CI and verification status

The existing wheel job compares both the minimal core and signing-enabled
wheelhouses and their separate synthetic installations after the existing
acceptance stages. It retains up to four metadata-only comparison reports
as a separate run/attempt-named artifact. This is deliberately separate from
the existing installed synthetic acceptance custody ZIP and preserves its
previous schema. A failed comparison fails the wheel job; no prior test is
removed, and no new matrix or workflow is introduced. If any comparison
cannot run, its report may be absent and must not be inferred to have passed.

Local verification of the committed application/dependency implementations
and their two synthetic test suites: 130 pytest tests passed, including
malformed archives, source omissions, accidental private-casepack inclusion,
cross-distribution collisions, relocation, altered native bytes, link attacks,
missing and altered files, and explicit unverified runtime paths. Two
disposable local setuptools/pip rehearsals also compared actual wheel and
installed fixture bytes and detected later file modification. They did not
exercise the full Clinical AI Eval package or its external dependencies.

The additional real-Git and canonical approval integration tests exercise
the combined report capture, independent replay, stale pins, source changes,
exclusive CLI outputs, and fail-closed behavior. Full repository CI and the
actual core/signing wheel comparisons are still required before release
acceptance. These tools do not claim independent runner or artifact-service
authenticity. Retain the exact source version of the verifier with its
receipt; later build layouts and report schemas may evolve.
