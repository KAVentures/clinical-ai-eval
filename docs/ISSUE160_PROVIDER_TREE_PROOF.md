# Issue 160: clone-free Git tree proof and native receipt associations

This workflow is intended for Stage A reviewers who can independently
retain an exact Git tree ID and a complete recursive provider tree export
but do not yet have all local Git objects. It does not replace the
canonical native source audit, the native merge checkout check, the
independent release approval process or clinical qualification.

Git tree objects commit their direct entry names, file modes, object
types and SHA-1 object identifiers. A complete recursive export provides
enough information to reconstruct every directory object and check its
hash against an independently retained root tree ID. This is stronger
than trusting a claimed flat tree digest from a provider response.
It does not independently read the referenced blob contents, verify
commit signatures, establish commit-to-tree associations or prove ancestry.
It is limited to the exact SHA-1 tree format used by the GitHub repository.

## 1. Independent tree commitments

Obtain the exact checkout commit and its actual tree OID from independently
retained review commitments and verify the commit's ordered parents using
the existing native procedure whenever local objects are available.
Do not use the branch name, PR number or a mutable latest merge preview as
the independent tree pin. The expected tree OID must not be inferred solely
from the same untrusted recursive listing being checked.

From an approved read-only GitHub environment, retain the original
complete recursive tree JSON response for that exact tree OID. For example:

```bash
gh api --hostname github.com --method GET \
  "repos/KAVentures/clinical-ai-eval/git/trees/$INDEPENDENT_ROOT_TREE_OID?recursive=1" \
  > "$PRIVATE_TREE_EXPORT"
```

This example assumes the destination is a fresh restricted private file
and the exact root OID is independently retained. The tools below do not
perform network requests. Independently retain the canonical semantic
SHA-256 of that JSON document, using the existing canonical serialization
contract in `issue160_integration_gate`. The provider's advisory URLs and
sizes are committed by the semantic input pin but are not used in Git
object serialization.

```bash
python -m tools.issue160_provider_tree_proof capture \
  --tree-export "$PRIVATE_TREE_EXPORT" \
  --tree-export-sha256 "$TREE_EXPORT_PIN" \
  --root-tree-oid "$INDEPENDENT_ROOT_TREE_OID" \
  --confirm-private-custody --output "$NEW_TREE_PROOF"
```

The parser rejects truncated responses, omitted or duplicate entries,
unsafe paths, file/directory collisions, missing explicit parents,
invalid object IDs or mode/type pairs and excessive byte, path or depth
budgets. It reconstructs the raw Git directory serialization with
UTF-8 basename byte sorting (directories sort as if their name ends with
a slash), including symlinks, executable files, gitlinks, repeated tree
object references and empty directories. Every directory hash must match.
The flat leaf inventory is then projected through the canonical native
Git tree validator and hashed using the existing complete flat-tree
digest contract.

The proof records directory-reference and distinct-object denominators
separately. A valid proof does not read or authenticate blob contents,
submodule contents, author identity, commit ancestry or code semantics.
Verify using action `verify`, the same tree inputs, the independently
retained proof pin and a fresh output destination.

## 2. Compare native application and minimized pytest receipts

Use the original retained collection from
[ISSUE160_PRIVATE_PROVIDER_COLLECTION.md](ISSUE160_PRIVATE_PROVIDER_COLLECTION.md).
Its independently pinned core CI plan determines the expected checkout
tree OID. The exact tree proof must reproduce against that OID, not an
arbitrary tree selected after inspecting the receipts.

```bash
python -m tools.issue160_checkout_tree_receipts freeze \
  --collection-sha256 "$COLLECTION_PIN" \
  --core-ci-plan-sha256 "$CORE_CI_PLAN_PIN" \
  --source-roster-sha256 "$SOURCE_ROSTER_PIN" \
  --tree-export-sha256 "$TREE_EXPORT_PIN" \
  --tree-proof-sha256 "$TREE_PROOF_PIN" \
  --confirm-private-custody --output "$NEW_TREE_RECEIPT_PLAN"
```

```bash
review_args=(
  --collection "$PRIVATE_COLLECTION" --ci-plan "$CORE_CI_PLAN"
  --roster "$FROZEN_SOURCE_ROSTER" --tree-export "$PRIVATE_TREE_EXPORT"
  --tree-proof "$NEW_TREE_PROOF"
  --plan "$NEW_TREE_RECEIPT_PLAN" --plan-sha256 "$TREE_RECEIPT_PLAN_PIN"
  --confirm-private-custody
)
python -m tools.issue160_checkout_tree_receipts capture \
  "${review_args[@]}" --output "$NEW_TREE_RECEIPT_REVIEW"
```

The collector is independently replayed offline. The native application
receipt validator checks the complete claimed source tree digest and
all application source paths/blob IDs against the reconstructed tree's
canonical source mapping. Every supplied application and dependency
receipt must pass the existing bounded validator. Receipt release IDs
are self-reported claims; they are not used as independent release
approval.

The minimized pytest review uses the existing native per-environment
validator, preserving exact attempt association, artifact and receipt
digests, retention/upload steps, tracked file roster, reported suite
and case/event denominator and success consistency checks. Each
Python environment stays separate. A missing archive is not zero
testcases; a failed test job is not converted into success because
its file roster matches. The event-kind counts and raw XML digest
remain receipt observations; original JUnit bytes and actual execution
have not been replayed.

The resulting report keeps provider blockers separate from selected
tree-association blockers. It cannot certify full CI, original wheel
bytes, independently approved release IDs, installed runtime, semantic
source preservation or clinical qualification. Verify with action
`verify`, the same inputs and the independently retained review pin.

## 3. Compare exact dependency proposal trees

The original canonical source roster remains independently pinned.
Prepare a JSON list of explicitly declared fork commits:

```json
[
  {"dependency_pr": 162, "fork_commit": "REPLACE_WITH_EXACT_FORK_COMMIT"}
]
```

The fork roster must contain exactly one row per declared dependency.
Prepare a second list of independent commit-to-tree commitments:

```json
[
  {
    "commit": "REPLACE_WITH_EXACT_COMMIT_SHA",
    "root_tree_oid": "REPLACE_WITH_EXACT_ROOT_TREE_OID",
    "tree_export_sha256": "REPLACE_WITH_INDEPENDENT_TREE_EXPORT_PIN"
  }
]
```

Include the exact union of main, candidate, every declared base/head and
every declared fork commit. No extra or missing binding is accepted.
Several commits can have the same tree; if so they must share the same
original export pin. Store one complete recursive JSON response per
distinct root OID as `<root-tree-oid>.json` in a restricted directory.
These examples are intentionally placeholders; the tools refuse them.

```bash
python -m tools.issue160_provider_source_tree_review freeze \
  --roster "$FROZEN_SOURCE_ROSTER" --roster-sha256 "$SOURCE_ROSTER_PIN" \
  --forks "$PRIVATE_DECLARED_FORKS" --bindings "$PRIVATE_TREE_BINDINGS" \
  --confirm-private-custody --output "$NEW_SOURCE_TREE_PLAN"

python -m tools.issue160_provider_source_tree_review capture \
  --roster "$FROZEN_SOURCE_ROSTER" --exports "$PRIVATE_TREE_EXPORT_DIRECTORY" \
  --plan "$NEW_SOURCE_TREE_PLAN" --plan-sha256 "$SOURCE_TREE_PLAN_PIN" \
  --confirm-private-custody --output "$NEW_SOURCE_TREE_REVIEW"
```

Each original tree object proof is rebuilt, then the existing native
source delta classifier compares the declared fork/head proposals to
main and candidate entries. The report preserves nonempty exact matches,
empty proposals, entries matching the fork base, entries different
from both, exact-path proposal overlaps and file/directory proposal
overlaps. It records both unique paths and branch-specific proposal
references. It does not emit a canonical native source audit: actual
commit ancestry fields remain unknown. A declared fork matching a base
does not establish that it is the real unique merge base.

Verify with action `verify`, the same inputs and the independently
retained review pin. All original and derived documents remain private.
Use the canonical local Git audit to independently establish the actual
unique fork and commit ancestry when the original objects are available.

## 4. Actual #176 observations on 4 December 2026

This is an engineering observation recorded during development, not
an independently approved source audit, release decision or clinical
claim. The original source candidate and CI attempt remain frozen.

- Main base: `ddeef492d45fbdde9c625ad803105db2854bedf5`.
- PR #176 head: `29aca3555d0dd33bbcb2be62e4f62a87be417532`.
- Merge preview / receipt checkout:
  `24d13048383f65dae8fe450993121db764ada5ba`.
- Checkout Git tree OID: `5486a061b96ea3749015f1a4d5fbe87d97bd6507`.
- CI run: [47230605374](https://github.com/KAVentures/clinical-ai-eval/actions/runs/47230605374),
  attempt 1, all seven required jobs reported successful.
- Both focused Python environments for #176 reported success.

All six original CI archives were downloaded through the authenticated
GitHub connector and measured locally. Each computed SHA-256 matched
the provider-published artifact digest. The installed and citation
receipt manifests reported the same exact checkout and run attempt,
their synthetic stages reported success, and the two application and
two dependency receipts reported matching source/installed payloads.
The six release ID claims agreed within their respective core or signing
profiles. These IDs are not independently approved release pins; the
original approved wheelhouses and independent institutional release
approval were not available during this observation.

The exact checkout-root recursive provider tree was untruncated:
1,407 entries including 50 explicit subdirectories. Reconstructed
Git SHA-1 directory hashes (including root) all matched: 51 directory
references. The flat tree contains 1,357 leaves. A separate local
inspection of the downloaded receipt JSON yielded the following
commitments; the independently recomputed tree and roster digests
from the provider export matched each one.

| Scope | Count | SHA-256 |
| --- | ---: | --- |
| Complete flat tree | 1,357 | `151592f295a5f30533e734578a663cabcd88a17f4dd52444dd671b1a6a7ed9ee` |
| Application source mapping | 544 | `626df3016004729046b972bb1237ab5435eab36c969a60c81d77677b58b94492` |
| Tracked pytest path-state roster | 451 | `9b8cff69ed1398c2ad0a4fa34e64bdac9e7f93cdcafb0f7b1ba3ba36333e0842` |

The downloaded minimized event receipts reported:

| Python | Passed events | Failed | Errors | Skipped | Paths with events |
| --- | ---: | ---: | ---: | ---: | ---: |
| 3.9 | 13,029 | 0 | 0 | 77 | 450/451 |
| 3.11 | 13,179 | 0 | 0 | 75 | 450/451 |
| 3.12 | 13,179 | 0 | 0 | 75 | 450/451 |

Python 3.11/3.12 each include 148 passed subtest events; the totals
are event counts, not counts of independent tests, and must not be
pooled across environments. One tracked path in each environment had
no associated reported event. This does not establish complete test
coverage or independent test execution.

### Preceding dependency PR scope

Provider compare metadata reported all preceding frozen heads except
#163 as ancestors of #176. #163 diverged by one commit:
`725ea51c927553f276b85cf06873209d6265783f`, parent
`6ad17d11f58b7a8b7089df6c910bf5cdfd8becf7`. That backport changed
two test files, both of which were confirmed byte-identical by blob
OID in #176. The separate proposal comparison below used complete
untruncated provider tree listings and provider-reported forks.
Only #176's checkout root was independently reconstructed in this
session; the dependency listings and fork metadata still require
native local replay.

| PR | Proposal references | Exact in #176 | Matches fork base | Different from both |
| --- | ---: | ---: | ---: | ---: |
| #162 | 263 | 260 | 0 | 3 |
| #163 | 182 | 180 | 0 | 2 |
| #164 | 35 | 35 | 0 | 0 |
| #165 | 17 | 17 | 0 | 0 |
| #166 | 11 | 11 | 0 | 0 |
| #168 | 635 | 626 | 0 | 9 |
| #170 | 674 | 672 | 0 | 2 |
| #171 | 12 | 12 | 0 | 0 |
| #172 | 8 | 8 | 0 | 0 |
| #173 | 9 | 9 | 0 | 0 |
| #174 | 6 | 6 | 0 | 0 |
| #175 | 6 | 6 | 0 | 0 |
| **Total references** | **1,858** | **1,842** | **0** | **16** |

The #162 provider-reported fork was
`9df77a78eb39ca6b7f3704793588161a52df579b`, not the current
main base. The #164 provider-reported base/fork was the pre-backport
#163 commit `6ad17d11f58b7a8b7089df6c910bf5cdfd8becf7`.

The 16 differing references concern the following 12 distinct paths:

- `.github/workflows/ci.yml` (#162, #168, #170)
- `tools/issue160_ci_evidence.py` (#162)
- `tools/issue160_dependency_branch_audit.py` (#162, #168)
- `caeval/citation_retained_detached_pair.py` (#163)
- `caeval/citation_retained_study_bundle_cli.py` (#163)
- `docs/ISSUE160_LOCAL_RERUN_BATCH.md` (#168)
- `tests_unit/test_issue160_citation_traceability.py` (#168)
- `tools/issue160_ci_pytest_transition.py` (#168, #170)
- `tools/issue160_local_rerun_batch.py` (#168)
- `tools/issue160_local_rerun_batch_directory.py` (#168)
- `tools/issue160_local_rerun_return.py` (#168)
- `tools/issue160_pytest_event_junit.py` (#168)

The two production citation differences were inspected as exact
line-level changes: the detached-pair module adds a pinned index
preflight and calls it before full comparison; the study-bundle CLI
adds an optional index validator and invokes that preflight before
member reads. These are concrete observations of changes, not a
complete security or semantic review of either file. All 12 paths
still require independent review, including those expected to be
intentional integration edits. The other proposal references match
exact object entries; this is not blanket approval of their semantics.

PRs #177–#179 are later parallel descendants of the frozen #176
head, not dependencies silently incorporated into that candidate.
#178 passed its full seven-job matrix; #179 passed both focused jobs
and six full jobs, with Python 3.9 cancelled. Do not mix attempts
or use descendant tests to certify #176.

No raw CI archives, release IDs, test names, runner metadata or
private provider responses are published here. The original
wheelhouse approval, actual local native commit and fork replay,
complete independent source/security review, scientific validation,
and institutional governance are still required. No merge,
supersession, deployment, requirement closure or clinical
qualification is authorized by this observation.

## 5. Regression coverage

The focused workflow uses actual synthetic Git graphs and original
synthetic native receipt archives. It exercises raw Git name ordering,
non-ASCII path handling, executable and symlink modes, gitlinks,
empty directory objects, repeated subtrees, malformed/truncated
inventories, missing and forged original evidence, mixed legacy/event
test formats, failed execution, mismatched source rosters, overlapping
proposals and comparison against the native source delta classifier.
It makes no live GitHub requests and uploads no private evidence.
The locked physician study remains unchanged.
