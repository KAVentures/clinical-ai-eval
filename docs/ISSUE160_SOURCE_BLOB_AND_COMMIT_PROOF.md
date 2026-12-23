# Issue 160: selected original blob review and raw commit ancestry proofs

This increment extends the clone-free source-tree review with exact
original source bytes and original raw commit objects. It reuses the
native source preview and exact proposal delta engines; it does not
replace native local Git review, institutional release control,
scientific evaluation or independent semantic review.

## 1. Review selected original proposal blobs

First reproduce the source-tree review using the exact frozen roster,
declared forks, commit/tree commitments and original recursive exports
described in [ISSUE160_PROVIDER_TREE_PROOF.md](ISSUE160_PROVIDER_TREE_PROOF.md).
A report alone is not sufficient. Prepare an explicit JSON selection
of dependency PR/path references, for example:

```json
[
  {"dependency_pr": 162, "path": "tools/issue160_ci_evidence.py"},
  {"dependency_pr": 163, "path": "caeval/citation_retained_detached_pair.py"}
]
```

These example references are valid for the reviewed #176 scope only;
use the actual selected references of the exact retained source review.
Selections are bounded to 32 references per plan. A path proposed by
two branches remains two separate review references. Unselected
references are not silently marked reviewed.

```bash
python -m tools.issue160_provider_blob_inspection freeze \
  --source-review "$PRIVATE_SOURCE_REVIEW" \
  --source-review-sha256 "$SOURCE_REVIEW_PIN" \
  --selection "$EXPLICIT_SELECTION" --confirm-private-custody \
  --output "$NEW_BLOB_PLAN"
```

The plan records all four exact entry commitments indirectly through
the immutable proposal row digest and the source review pin. The
`required_regular_blob_oids` list names every distinct selected regular
Git blob across fork, proposal, reviewed main and candidate. Obtain
the exact original bytes through the approved repository or a trusted
private object export, not rendered text from a browser. For example,
in a trusted local repository:

```bash
git -C "$LOCAL_REPOSITORY" cat-file blob "$EXACT_BLOB_OID" \
  > "$PRIVATE_BLOB_DIRECTORY/$EXACT_BLOB_OID.blob"
```

If using a provider blob API, decode the original base64 payload as
bytes, without changing line endings, Unicode normalization, final
newlines or binary content. Do not fetch a mutable path or branch in
place of an object ID. Store one `<oid>.blob` file per required object.
The directory must contain exactly that roster and no extra files.
The collector does not extract links or gitlinks; an ordinary blob
that happens to share an object ID with a link is read only for its
explicitly selected ordinary file reference.

The per-blob budget is 256 KiB and the aggregate unique-byte budget
is 2 MiB. Select smaller review groups if necessary. A zero-byte
ordinary Git blob is valid. Missing or oversized required bytes cause
refusal rather than a partial or purportedly complete review.

```bash
blob_args=(
  --source-review "$PRIVATE_SOURCE_REVIEW"
  --source-review-sha256 "$SOURCE_REVIEW_PIN"
  --inspection-plan "$NEW_BLOB_PLAN" --inspection-plan-sha256 "$BLOB_PLAN_PIN"
  --source-plan "$SOURCE_TREE_PLAN" --source-plan-sha256 "$SOURCE_TREE_PLAN_PIN"
  --roster "$FROZEN_SOURCE_ROSTER" --exports "$PRIVATE_TREE_EXPORT_DIRECTORY"
  --blobs "$PRIVATE_BLOB_DIRECTORY" --confirm-private-custody
)
python -m tools.issue160_provider_blob_inspection capture \
  "${blob_args[@]}" --output "$NEW_BLOB_INSPECTION"
```

The original tree review independently reproduces before selected
blob bytes are read. Each exact original blob is verified using
Git's `blob <length>\0<body>` SHA-1 object identity. The report
separately records its SHA-256, byte length, safe text availability,
four-sided entry commitments and bounded comparisons. The native
preview engine distinguishes exact entry equality from mode-only
changes, empty added or removed files, unsupported text and actual
text differences. It refuses to render binary/unsafe control
characters or unsupported line sizes. It never follows symlinks,
loads candidate modules, runs an external diff tool or executes code.

The output includes private source text. It is not encrypted, a
complete security review or an executable patch. Keep it restricted;
do not post previews to PR comments, public CI, or external services.
Retain the independent output pin. Verify with action `verify`,
the same inputs, `--report` and `--report-sha256`, and a fresh output.

## 2. Verify raw commit objects and ancestry

A parsed REST commit JSON object is **not** the original Git commit
body. It can normalize whitespace, authorship and signature headers.
Do not re-create purported original bytes from JSON. Obtain actual
raw bytes from trusted Git object storage or a validated exact raw
object export, preserving headers, message and all parent order:

```bash
git -C "$LOCAL_REPOSITORY" cat-file commit "$EXACT_COMMIT_OID" \
  > "$PRIVATE_COMMIT_DIRECTORY/$EXACT_COMMIT_OID.commit"
```

This verifier supports the SHA-1 repository object format. It hashes
each raw commit body using Git's exact commit-object header, checks
the independently retained body SHA-256 and parses the initial tree
and ordered parent headers. Opaque multiline signature headers remain
opaque; their cryptographic validity and author identity are not
established. It rejects duplicate or out-of-order tree/parent headers,
invalid IDs, malformed metadata, cycles and bounded-size violations.

For a general raw proof, retain a JSON commitment list and a query list:

```json
[
  {"commit_oid": "REPLACE_WITH_EXACT_COMMIT_OID",
   "raw_body_sha256": "REPLACE_WITH_INDEPENDENT_RAW_BODY_PIN"}
]
```

```json
[
  {"kind": "ancestor", "left": "ANCESTOR_OID", "right": "DESCENDANT_OID"},
  {"kind": "merge_base", "left": "LEFT_OID", "right": "RIGHT_OID"}
]
```

The query endpoints must be in the exact object roster. Include all
reachable original parent objects whenever an exact negative ancestry
or unique merge-base answer is needed. A partial set can prove a
positive ancestry chain but cannot infer that an omitted ancestor
does not exist. A missing parent is not a root. A complete graph can
establish multiple maximal common ancestors or no common ancestor;
the tool does not arbitrarily choose one merge base in a criss-cross
history.

```bash
python -m tools.issue160_raw_commit_proof freeze \
  --commitments "$PRIVATE_COMMITMENTS" --queries "$PRIVATE_GRAPH_QUERIES" \
  --confirm-private-custody --output "$NEW_RAW_COMMIT_PLAN"

python -m tools.issue160_raw_commit_proof capture \
  --plan "$NEW_RAW_COMMIT_PLAN" --plan-sha256 "$RAW_COMMIT_PLAN_PIN" \
  --objects "$PRIVATE_COMMIT_DIRECTORY" --confirm-private-custody \
  --output "$NEW_RAW_COMMIT_PROOF"
```

Limits include 10,000 raw commits, 256 KiB per body, 64 MiB total,
128 parents per object, 256 exact queries and a bounded graph traversal
budget. Do not partition a negative ancestry proof across incomplete
histories and claim a complete answer. A too-large graph remains an
explicit unavailable proof; native local Git remains appropriate.

## 3. Bind all source graph queries to the frozen roster

For a source-tree review, generate the required query list directly
from the declared roster, rather than hand-selecting a favorable
subset:

```bash
python -m tools.issue160_source_commit_binding queries \
  --roster "$FROZEN_SOURCE_ROSTER" --confirm-private-custody \
  --output "$NEW_REQUIRED_QUERIES"
```

The list requires main ancestry of the candidate, the merge base of
each declared base/head pair, and each dependency head's ancestry
of main and candidate. Exact duplicates are deduplicated. Use this
complete list in the raw commit proof plan. The raw body commitments
must cover every declared commit/tree endpoint and any additional
original ancestors needed for complete proof. The raw commit plan
and source plan remain independently retained. The bounded 256-query
limit can refuse a very large dependency roster.

```bash
bind_args=(
  --roster "$FROZEN_SOURCE_ROSTER"
  --source-plan "$SOURCE_TREE_PLAN" --source-plan-sha256 "$SOURCE_TREE_PLAN_PIN"
  --commit-plan "$NEW_RAW_COMMIT_PLAN" --commit-plan-sha256 "$RAW_COMMIT_PLAN_PIN"
  --confirm-private-custody
)
python -m tools.issue160_source_commit_binding freeze \
  "${bind_args[@]}" --output "$NEW_BINDING_PLAN"
python -m tools.issue160_source_commit_binding capture \
  "${bind_args[@]}" --plan "$NEW_BINDING_PLAN" --plan-sha256 "$BINDING_PLAN_PIN" \
  --exports "$PRIVATE_TREE_EXPORT_DIRECTORY" --objects "$PRIVATE_COMMIT_DIRECTORY" \
  --output "$NEW_COMMIT_TREE_BINDING"
```

Both original proofs reproduce. Each independently declared tree root
must agree with the tree header in its original rehashed raw commit.
An otherwise real tree associated with the wrong commit is refused.
A declared fork contradicted by complete original history remains
an adverse observation. Unresolved history remains unknown. A head
outside candidate ancestry does not itself imply lost functionality;
the report retains the separate exact path observations. No review
obligation closes. The old source-tree report's authority flags remain
false; the separate binding reports narrowly scoped raw graph findings.

## 4. Actual #176 difference inspection, 4 December 2026

The prior #176 full CI attempt (run 47230605374, attempt 1) remains
frozen and passed seven required jobs. See
[ISSUE160_PROVIDER_TREE_PROOF.md](ISSUE160_PROVIDER_TREE_PROOF.md)
for the exact checkout identity, original archive hashes and the
1,842/1,858 proposal-reference observation. The remaining 16 references
concern 12 unique paths.

During this increment, all 12 paths were compared at exact original
proposal and #176 candidate heads. The original source bytes were
retrieved in base64 form from the repository connector. Their Git
blob-object SHA-1 values were independently recomputed from decoded
bytes and matched the provider object IDs. Repeated original object
IDs were recognized as the same object. The #170 pytest transition
blob is identical to #168's version; the #162 and #168 source audit
blob is also identical. This was an engineering review of exact
changed source, not a fully reproduced native local audit.

| Path | Candidate blob (SHA-1) | Original PRs |
| --- | --- | --- |
| .github/workflows/ci.yml | `30c5e918d1fafd085b5d09916af39b1293ece7c2` | 162, 168, 170 |
| tools/issue160_ci_evidence.py | `b867908d78aede02f3d0150179c8b5ecf68dbacd` | 162 |
| tools/issue160_dependency_branch_audit.py | `fee45f3bf832ce3e0f7d13854e161f114930be81` | 162, 168 |
| caeval/citation_retained_detached_pair.py | `502ddebb2475cca5331c7d0c99ad911f272ec1d9` | 163 |
| caeval/citation_retained_study_bundle_cli.py | `158edfeb613dd55ee5d8fa8f4a1f1f95113fff15` | 163 |
| docs/ISSUE160_LOCAL_RERUN_BATCH.md | `60f3033471a232b5c8447fab9d0a967c3bb1e6f4` | 168 |
| tests_unit/test_issue160_citation_traceability.py | `6a7acee2c798164c2c66403b972999aaf2dcbd2a` | 168 |
| tools/issue160_ci_pytest_transition.py | `ddf17b3b972a17ad4a394dbcd3e90a46a1345c02` | 168, 170 |
| tools/issue160_local_rerun_batch.py | `def81d2c7494c4cf7cdd4ff0d1d65ca2a8fe29da` | 168 |
| tools/issue160_local_rerun_batch_directory.py | `7aeabd2e5e50732af157c91e82ebc217e88a28ee` | 168 |
| tools/issue160_local_rerun_return.py | `97f88f3b2e3100065a88662f50d2f0543bf0e8be` | 168 |
| tools/issue160_pytest_event_junit.py | `a02a34eafc58daa5be616785b1ae8050b32f6174` | 168 |

Preliminary change observations and remaining obligations:

| Area | Observed integration change | Independent review still required |
| --- | --- | --- |
| CI workflow | Full tests retained, minimized event receipts added, optional timing kept separate, receipt capture restricted to main-target PRs | Verify all original required execution steps and exact attempt artifacts; no CI requirement waived |
| CI identity | Explicit wheel/test runner job parameter; default wheel contract retained | Verify event, merge parent, run, repository and runner binding invariants |
| Dependency audit | Shared canonical report projection and retained ancestry/entry consistency validators added | Confirm original native unique-fork and source replay remain mandatory |
| Detached citation pair | Pinned historical index preflight before full comparison | Check immutability and full transport replay for all selected components |
| Citation bundle CLI | Optional index validator applied before member reads | Check CLI parity and rejection before untrusted payload reads |
| Rerun documentation | Exact directory inputs, metadata preflight, archive custody guidance extended | Check documented commands against current CLI and private review boundary |
| Citation test fixture | Synthetic registry extracted into reusable test-only helper | Confirm production curated registry is not altered |
| Pytest transition | Shared private projection for distinct candidates with separate schemas | Check same-PR legacy and event schema compatibility and independent pins |
| Local batch | Shared scope/evidence validation and metadata preflight; capture still invokes changed.verify, inspect.verify and canonical batch.capture | Verify complete native replay, selected association denominators, no closure |
| Batch directory | Shared bounded exact member reads and retained item validation | Verify both loose and directory modes and refusal of missing, extra or nonregular members |
| Returned item | Shared evidence links and exact projection validation | Verify previously supported response shapes and native replay remains required |
| Event JUnit | Internal canonical event parser extracted; public count projection retained | Verify legacy format and event kind/denominator behavior |

No conclusive functionality loss was identified in this preliminary
inspection; this statement is not a proof of semantic equivalence.
The original branch authors or independent authorized reviewers must
still review the precise changes. The raw historical commit objects,
full ancestor closure, native local checkout and independently approved
original release wheelhouses were not available in this session.
The original private CI artifacts and source previews were not committed.

## 5. Consolidated successor and regression scope

The next main-target draft candidate should contain the frozen #180
head and all later source-proof work. Do not alter the original green
#176 head, its original CI attempt, or the preceding draft heads.
A new candidate needs its own complete main-target CI, archive and
native source evidence, with separate review and explicit scope. The
new focused workflow exercises actual synthetic Git graphs, original
blob bytes, safe private previews, complete and incomplete ancestry,
criss-cross merge bases, false commit/tree associations, declared fork
disagreement and native Git comparisons on Python 3.9/3.12. It uses no
live provider credentials and publishes no private artifacts.
No change is made to clinical endpoints, physician study protocol,
existing scientific calculations or clinical decision authority.
