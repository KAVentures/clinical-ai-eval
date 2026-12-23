# Native review-to-requirement crosswalk

Refs #160 §§2, 8, 12 and 13; Stage A consolidation.

This tool joins two independently replayed canonical observations:
the exact #188 unresolved proposal worklist and the provisional
master-epic requirement handoff. Both must identify the same immutable
candidate checkout and complete Git tree. The selected capability
specification is bound by its exact canonical digest. No new source of
clinical or institutional authority is introduced.

## Run

```bash
python -m pip install -e ".[dev]"
python -m pytest -q tests_unit/test_issue160_native_review_requirement_crosswalk.py
```

The existing exact review-dossier workflow exercises the public capture
and verification functions against both frozen native histories. Its
output is restricted to aggregate denominators and commitments. It
does not publish the private review worklist or source differences.

## Interpretation

For each unresolved source path, retain every exact proposal reference,
including multiple branches affecting the same path. Join only literal
repository path matches in the independently pinned selected capability
inventory. Link those capabilities to their declared requirement IDs
and show additional descendants of those IDs in the proposed prerequisite
graph. Keep all unlinked paths, capabilities and requirements visible.

Independent inspection of the frozen routing and selected inventory
declares the following expected navigation denominators:

| Observation | Count |
|---|---:|
| Unresolved paths | 14 |
| Unresolved proposal references | 18 |
| Unresolved paths with selected capability anchors | 6 |
| Unresolved paths without selected capability anchors | 8 |
| Selected capabilities | 53 |
| Capabilities with unresolved selected paths | 3 |
| Explicit issue checklist items | 98 |
| Direct path-overlap requirement navigation | 11 |
| Additional prerequisite-only navigation | 85 |
| Requirements with no joined path | 2 |

These are developer-declared navigation observations, not estimates of
affected clinical scope or the number of unimplemented requirements.
The three selected capability areas are citation detached custody,
citation version lineage and source integration receipts. The large
prerequisite-only count reflects the declared graph's broad dependencies
on Stage A; it is not evidence that 85 requirements are broken.

The source roster includes all eight nonoverlapping paths; adding
coverage to the selected inventory requires an independently reviewed
specification change, not automatic promotion or a fuzzy match.

## Review and limitations

A direct link does not establish semantic impact, a historical test
match does not establish coverage, and a missing link does not establish
noninterference. All 18 proposal references and all 98 requirements
remain open. Native capture does not authenticate a human reviewer,
assign an owner, authorize another implementation stage, close a
dependency or authorize clinical deployment or merging.

The focused suite checks the exact declared denominators, independent
ancestor reachability, preserved multiple proposal references, mismatched
candidate identity, altered roster commitments, invalid prerequisites
and forged authority. Native workflow status must be observed separately
for the exact new code head; workflow configuration alone is not test
success. No patient data or clinical evidence is used.
