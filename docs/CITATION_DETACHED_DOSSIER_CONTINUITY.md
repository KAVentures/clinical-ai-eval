# Integrated dossier continuity and analysis-selection audit

Refs #160 §§2, 8, 10 and 13. When the retained clinical-reference
sequence gains a new declared snapshot, the operator may build a new
dossier while keeping the previous package and its independent pins.
This adapter compares the two complete pinned metadata workflows. It
does not transfer, renew or approve a clinical safety claim.

## Strict append-only metadata continuity

Retain the previous plan and dossier index commitments independently.
Use the normal intake and build workflow for a new dossier whose index
and sensitivity sequence extends the original prefix. The prior
history's checkpoint prefix must remain exactly the same. A new
independent checkpoint anchor may be supplied in the current plan.

```sh
python -m caeval.citation_retained_detached_workflow_continuity_cli compare \
  --previous-plan "$OLD_PLAN" --previous-plan-pin "$OLD_PLAN_PIN" \
  --previous-dossier-dir "$OLD_DOSSIER" --previous-index-pin "$OLD_INDEX_PIN" \
  --current-plan "$NEW_PLAN" --current-plan-pin "$NEW_PLAN_PIN" \
  --current-dossier-dir "$NEW_DOSSIER" --current-index-pin "$NEW_INDEX_PIN" \
  --out "$PRIVATE_CONTINUITY"
```

By default, the comparison refuses any change to a previously selected
optional native exact matrix analysis or the joint diagnostic
specification. It also refuses shortening, reordering or substituting
any earlier index, sensitivity receipt, structural analysis or
checkpoint. Both independent plans and index headers are checked
before reading the full dossiers. The existing descriptor-bound
reader rechecks the exact index pin and all role-bound members on
the actual directory. Both selected metadata pipelines are replayed
before the final prefix comparison.

The output includes each retained pair's previous and current
selected analysis digests, the new declared pairs, and counts of
revisited versus new index commitments. A repeated pair points to its
first declared occurrence. The distinction concerns artifact identity,
not patient identity or independent clinical encounters.

## Explicitly disclose changed optional analysis selections

If a legitimate research operator changes the optional analysis
selection, add `--selection-mode disclose_changes`. This still requires
the entire original snapshot, sensitivity and checkpoint prefix. It
does not permit changing a frozen reference or replacing a prior
sensitivity receipt. It permits comparison of different optional
selections and labels each retained pair:

- not_selected_in_either;
- same_selection (both output receipts must reproduce exactly);
- newly_selected;
- no_longer_selected;
- different_selection.

The report always marks changed selections as requiring operator
review. It does not choose which selection is preferable, claim a
correction, or allow the prior result to disappear from retained
custody. Different computational budget specifications may change a
joint diagnostic status without changing scientific evidence. The
previous and current status and exact output pins remain visible.

Use the `verify` command with the original inputs, selection mode,
`--receipt "$PRIVATE_CONTINUITY"` and independently retained
`--receipt-pin "$CONTINUITY_PIN"` to reproduce the comparison.

## Limits

The aggregate byte budget is twice the original dossier budget. Each
dossier retains its own original computational limits. This is
metadata replay, not an authenticated timestamp chain, patient
identity proof, clinical scientific requalification or live approval.
Source transports, raw clinical inputs, provider execution, reviewer
independence and external outcomes remain outside this comparison.
A longer history does not establish additional independent clinical
encounters. No prior clinical claims transfer or automatically renew.
All output remains restricted research metadata.
