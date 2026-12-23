# Issue #160 combined capability source inventory

The historical 26-row source inventory is retained unchanged. The new
curated 32-row specification and snapshot extend it to cover the
combined Stage A/protected assurance candidate, including later source
delivery, independent signed multisite custody, administrative evidence
holds, explicit evidence-gap review, and integrated recovery.

The snapshot is of **exact commit 644af01079c492bdc179493402db54016a42be19**,
before introduction of the capability inventory tool itself. It is not
a claim about a later moving branch or the current working tree.

- Specification: docs/issue_160_combined_capability_spec.json
- Normalized specification SHA-256:
  507276d121f87051f6ee5769bc83329336f7be1f02d00c092f95828a93115ecb
- Source snapshot: docs/issue_160_combined_capability_snapshot.json
- Snapshot envelope SHA-256:
  65c65e38a32aabf8831d14adf3ce8a16eba3fcd0af9215fddc013672755f0318
- Complete pinned flat-tree SHA-256:
  f981b4a62fbd19ff21076859c9ff797a7694327602820e703ec4946eedded0b1

The complete GitHub recursive tree was inspected at the pinned commit.
There are 839 tracked non-tree entries, 32 selected capability rows,
259 artifact references and 210 distinct selected artifacts. All 210
are regular Git blobs. Counts are not functional coverage percentages;
there is no claim that the selected mapping covers every master-epic
requirement, or that a mapped artifact is correct or runnable.
The snapshot was assembled from GitHub object metadata using the same
canonical structure as the new tool; full local replay of this specific
repository has not been performed. The tool has separately passed
disposable local Git repository tests.

## Independent local verification

Use a trusted checkout of the tool and a repository that contains the
full independently pinned commit. Retain the specification pin and
snapshot pin through a separate approved channel. Do not generate a
new expected pin from an untrusted replacement and treat that as
independent verification.

    python tools/issue160_capability_gate.py pin-spec --spec docs/issue_160_combined_capability_spec.json

    python tools/issue160_capability_gate.py --repository REPO verify --spec docs/issue_160_combined_capability_spec.json --spec-sha256 SPEC_PIN --snapshot docs/issue_160_combined_capability_snapshot.json --snapshot-sha256 SNAPSHOT_PIN --output PRIVATE/verified.json

The tool reconstructs the complete source tree digest, every selected
object ID and mode, the complete normalized specification and all
status counts. It refuses resealed altered inventories. No candidate
code is executed. A valid snapshot containing missing or wrong-type
artifacts is still a valid record of the source state; successful
verification is not a pass of a release gate.

## Capture a newer candidate

    python tools/issue160_capability_gate.py --repository REPO capture --spec docs/issue_160_combined_capability_spec.json --spec-sha256 SPEC_PIN --candidate FULL_NEW_COMMIT --output PRIVATE/new-source-snapshot.json

The repository is read only. Full Git commit IDs are required rather
than aliases or branch names. Working-tree changes are deliberately
not represented. Selected paths that are missing remain in the
inventory. A symlink or gitlink does not count as a selected regular
implementation/test/documentation artifact. Reused paths are counted
once in the unique inventory and separately in each relevant row.

Compare two exact snapshots under the same spec:

    python tools/issue160_capability_gate.py --repository REPO compare --spec docs/issue_160_combined_capability_spec.json --spec-sha256 SPEC_PIN --previous PRIVATE/old-source-snapshot.json --previous-sha256 OLD_PIN --current PRIVATE/new-source-snapshot.json --current-sha256 NEW_PIN --output PRIVATE/delta.json

The comparison reports all selected path additions, removals, changes
(including mode), unchanged paths and paths missing from both.
Every affected row retains a renewed selected-source review flag.
An unrelated change outside the selected roster still changes the
complete-tree digest. No selective unchanged result asserts that all
code or clinical evidence is unchanged. Divergent history is disclosed.
To reproduce an earlier delta use verify-delta with the same arguments
and --delta PRIVATE/delta.json --delta-sha256 DELTA_PIN.

A changed mapping requires a new separately reviewed specification and
pin. Do not compare snapshots under different specifications as though
they represented the same requirement inventory.

## Separate acceptance and scientific gates

The gate categories and proposed owners in the specification identify
remaining review responsibilities. They do not assign real people or
record any approval. The source inventory deliberately cannot mark
integration tests passed, requirements complete, clinical maturity
established, a release authorized, or deployment authorized.

Retain exact CI run evidence, independent security/release review,
approved clinical study protocols, results and external governance
decisions separately. Full product acceptance must still demonstrate
that the mapped functionality runs in the same integrated release.
The independent physician-validation programme remains a separate
scientific requirement.

    python -m pytest -q tests_unit/test_issue160_capability_gate.py tests_unit/test_issue160_integration_gate.py

The source inventory tool supplements, rather than replaces, the exact
three-way integration gate, native evidence manifests and canonical
claim/evaluation services.
