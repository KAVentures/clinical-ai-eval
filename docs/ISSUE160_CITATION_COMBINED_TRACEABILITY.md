# Combined issue #160 source traceability: protected audit + citation research

The original protected-audit lane already implements canonical exact Git
source gates, a 98-item master checklist and a proposed capability map.
This adapter reuses those gates rather than introducing another source
inventory or scoring system. It adds narrow citation research anchors
from the independent citation-applicability branch and its dependent
detached history, dossier and reviewer branches.

## Reproduce the baseline and extension

Use a complete trusted combined checkout containing both development
lanes. In particular, the canonical `tools/issue160_capability_gate.py`,
`tools/issue160_master_traceability.py` and
`tools/issue160_dependency_branch_audit.py` are inherited from the
protected-audit lane. The original source documents are not edited.
Retain independent commitments for the original checklist, mapping
and release capability specification. The historical pins from the
protected-lane regression tests are:

| Document | Retained SHA-256 |
| --- | --- |
| Master checklist | 29212d31fc61e796eb7d85728f2e3ec3c169f0a369d61afb4487da673850d834 |
| Master requirement map | 491973e7e2a7000ffdb1565497739336302c83b8bd0584edc995dbf6c58475fc |
| Release capability spec | 38bdfcbba6ee708d1a5304fdb8cb1f621f4b99a4ae530d220e423351f7d8da7c |

These are historical source commitments, not independent review or
clinical qualification. Use independently retained values in a real
review rather than treating this document as an external trust anchor.

```sh
python tools/issue160_citation_traceability.py extend \
  --checklist docs/issue_160_master_checklist.json --checklist-sha256 "$CHECKLIST_PIN" \
  --mapping docs/issue_160_master_requirement_map.json --mapping-sha256 "$MAP_PIN" \
  --spec docs/issue_160_release_capability_spec.json --spec-sha256 "$SPEC_PIN" \
  --output "$PRIVATE_EXTENSION"
```

This produces the normalized extended capability spec and master
requirement map inside one independently retainable receipt. The
extension preserves every original capability row after canonical
normalization, every original checklist row, its prerequisites, row
kind, proposed owner, workflow, existing links and remaining gap.
It adds supplemental links for selected requirements. No external
dependency or process gate is promoted to an implemented requirement.
No unmapped requirement can silently be promoted.

The original 36 capability rows gain 12 narrow citation research
capabilities. They cover independent applicability and source review,
controlled native handoff, evaluator presentation and identity,
protected reference cohorts, retained scientific study replay, detached
custody, native reference revision, declared history, conservative
aggregate count constraints, integrated dossier, restricted review and
combined source traceability. The list is curated, not an assertion
that the whole citation evaluation family is runnable.

Retain the returned extension digest independently. To replay the
extension use the same flags with `verify-extension`,
`--extension "$PRIVATE_EXTENSION"` and
`--extension-sha256 "$EXTENSION_PIN"`, and a fresh output file.

## Combined source preservation and master requirement observation

Freeze a dependency roster using the existing canonical format
documented in ISSUE160_DEPENDENCY_BRANCH_AUDIT.md. Include exact
base/head pins for each relevant PR, including stacked bases, exact
main and the actual combined merge candidate. The reviewer must
independently establish roster completeness. A PR preview's Git
merge commit can differ from a PR head; record the exact commit
being evaluated rather than assuming either is a current main.

```sh
python tools/issue160_citation_traceability.py capture \
  --repository "$TRUSTED_GIT_REPOSITORY" \
  --roster "$FROZEN_ROSTER" --roster-sha256 "$ROSTER_PIN" \
  --checklist docs/issue_160_master_checklist.json --checklist-sha256 "$CHECKLIST_PIN" \
  --mapping docs/issue_160_master_requirement_map.json --mapping-sha256 "$MAP_PIN" \
  --spec docs/issue_160_release_capability_spec.json --spec-sha256 "$SPEC_PIN" \
  --extension "$PRIVATE_EXTENSION" --extension-sha256 "$EXTENSION_PIN" \
  --output "$PRIVATE_COMBINED_SOURCE_REPORT"
```

The two original source engines independently inspect the exact
candidate tree. They must agree on the main and candidate commit and
tree commitments. The wrapper retains both complete reports, all branch
observations, branch proposals requiring review, missing anchors and
the fact that zero requirements are closed. An exact source match
does not establish functional parity, and a mismatch may represent
a legitimate later change that requires independent review. An ancestor
whose source was reverted is not considered automatically preserved.

Use `verify` with the same original independent inputs, the previous
`--report` and independently retained `--report-sha256`, and a fresh
output file outside the reviewed repository. The native source engines
rebuild all observations. The command never fetches remote Git, modifies
branches, executes clinical code, closes PRs or authorizes merges.

## Combined CI gate and remaining work

The development candidate is intended for native GitHub merge-check CI
against the protected-audit base, not a main merge. A green leaf
PR is not the same as a green combined merge candidate. Run the full
Python matrix, capabilities/fixtures/smoke and installed wheel
acceptance without skipping prior tests. Source inventory is separate
from CI, independent security review, hospital IT and clinician
acceptance, and actual scientific qualification.

```sh
python -m pytest -q tests_unit/test_issue160_citation_traceability.py
```

The tests use the original pinned master documents and synthetic Git
graphs; they exercise exact source preservation, unchanged baseline
gates, missing/reverted anchors and tampered receipts. They do not
constitute clinical research or authorization.
