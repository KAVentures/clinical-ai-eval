"""Historical investigation inventory comparison and explicit worklist slicing.

No finding is marked repaired or clinically approved. Changes are
descriptive differences between independently replayed snapshots.
Worklists are deterministic operator-selected subsets of a verified
inventory, not prioritization of patients or autonomous clinical actions.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_retained_investigation as investigation
from . import citation_evaluator_cohort_retained as retained
from . import citation_protected_retained_cohort as protected
from . import citation_research_separation as separation

CHANGE = "citation-retained-investigation-change/1"
WORKLIST = "citation-retained-investigation-worklist/1"
PAGE = "citation-retained-investigation-worklist-page/1"
CHANGE_STATES = ("unchanged", "changed", "newly_observed", "no_longer_observed")
MAX_PAGE_ITEMS = 250
MAX_WORKLIST_ITEMS = 10000


def _snapshot(row):
    qual.fields(row, ("evidence", "base_report", "base_report_sha256", "inventory", "inventory_sha256"))
    qual.digest(row["base_report_sha256"])
    qual.digest(row["inventory_sha256"])
    return row


def _views(receipt):
    p = receipt["payload"]
    if receipt["schema"] == investigation.REPORT:
        return {None: p}
    qual.require(receipt["schema"] == investigation.PROTECTED_REPORT, "unknown investigation scope")
    result = investigation._index(p["by_partition"], lambda row: row["partition"])
    qual.require(set(result) == set(separation.PROTECTED), "investigation partition roster differs")
    return result


def _findings(view):
    return investigation._index(view["findings"], lambda row: row["finding_id"])


def _change_row(ident, a, b):
    if a is None:
        state = "newly_observed"
    elif b is None:
        state = "no_longer_observed"
    else:
        for field in ("finding_id", "unit_id", "arm_id", "group_id", "kind", "subject", "plan_sha256"):
            qual.require(a[field] == b[field], "finding identity association differs")
        state = "unchanged" if a["fingerprint_sha256"] == b["fingerprint_sha256"] else "changed"
    item = a if a is not None else b
    return {
        "finding_id": ident, "unit_id": item["unit_id"], "arm_id": item["arm_id"],
        "group_id": item["group_id"], "kind": item["kind"], "state": state,
        "previous_fingerprint_sha256": None if a is None else a["fingerprint_sha256"],
        "current_fingerprint_sha256": None if b is None else b["fingerprint_sha256"],
        "previous_observed_count": None if a is None else a["observed_count"],
        "current_observed_count": None if b is None else b["observed_count"],
    }


def _change_view(a, b):
    old_cells = investigation._index(a["cells"], lambda r: (r["unit_id"], r["arm_id"]))
    new_cells = investigation._index(b["cells"], lambda r: (r["unit_id"], r["arm_id"]))
    qual.require(set(old_cells) == set(new_cells), "investigation response roster differs")
    for key, row in old_cells.items():
        other = new_cells[key]
        for field in ("group_id", "response_plan_status", "planned_task_counts"):
            qual.require(row[field] == other[field], "investigation frozen response differs")
    old, new = _findings(a), _findings(b)
    rows = [_change_row(ident, old.get(ident), new.get(ident)) for ident in sorted(set(old) | set(new))]
    counts = Counter(r["state"] for r in rows)
    qual.require(counts["unchanged"] + counts["changed"] + counts["no_longer_observed"] == len(old)
                 and counts["unchanged"] + counts["changed"] + counts["newly_observed"] == len(new),
                 "finding change denominator differs")
    by_kind = []
    for kind in investigation.KINDS:
        subset = [r for r in rows if r["kind"] == kind]
        c = Counter(r["state"] for r in subset)
        by_kind.append({"kind": kind, "change_counts": {s: c[s] for s in CHANGE_STATES}})
    return {"planned_response_count": len(old_cells), "previous_finding_count": len(old),
            "current_finding_count": len(new), "change_counts": {s: counts[s] for s in CHANGE_STATES},
            "by_kind": by_kind, "findings": rows}


def _comparison(first, second):
    a, b = first["payload"], second["payload"]
    qual.require(first["schema"] == second["schema"], "investigation scope differs")
    fields = ("cohort_design_sha256", "cohort_inventory_sha256",
              "study_design_sha256", "pre_reference_artifact_lock_sha256")
    for field in fields:
        qual.require(a[field] == b[field], "investigation immutable study differs")
    x, y = _views(first), _views(second)
    qual.require(set(x) == set(y), "investigation partition roster differs")
    scoped = first["schema"] == investigation.PROTECTED_REPORT
    if scoped:
        for field in ("split_design_sha256", "separation_report_sha256",
                      "declared_split_metadata_checks_clear", "nonprotected_cells_excluded"):
            qual.require(a[field] == b[field], "investigation separation evidence differs")
    return qual.seal(CHANGE, {
        **{field: a[field] for field in fields},
        "scope": "protected" if scoped else "matched",
        "previous_inventory_sha256": first["sha256"],
        "current_inventory_sha256": second["sha256"],
        "views": [{"partition": part, **_change_view(x[part], y[part])} for part in x],
        "declared_split_metadata_checks_clear": a.get("declared_split_metadata_checks_clear"),
        "nonprotected_cells_excluded": a.get("nonprotected_cells_excluded"),
        "chronological_order_independently_verified": False,
        "disappearance_establishes_remediation": False,
        "previous_inventory_superseded": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
        "classification": "restricted_research_metadata",
    })


def _verified(common, snapshot, scoped, audit=()):
    row = _snapshot(snapshot)
    verifier = investigation.verify_protected if scoped else investigation.verify
    return verifier(*common, row["evidence"], *audit, row["base_report"], row["base_report_sha256"],
                    receipt=row["inventory"], receipt_pin=row["inventory_sha256"])


def compare(common, previous, current):
    return _comparison(_verified(common, previous, False), _verified(common, current, False))


def compare_protected(common, audit, previous, current):
    return _comparison(_verified(common, previous, True, audit), _verified(common, current, True, audit))


def verify_change(common, previous, current, receipt, receipt_pin):
    qual.open_envelope(receipt, CHANGE, receipt_pin)
    rebuilt = compare(common, previous, current)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt), "investigation change does not replay")
    return rebuilt


def verify_protected_change(common, audit, previous, current, receipt, receipt_pin):
    qual.open_envelope(receipt, CHANGE, receipt_pin)
    rebuilt = compare_protected(common, audit, previous, current)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt), "protected investigation change does not replay")
    return rebuilt


def _selection(spec, views):
    qual.fields(spec, ("worklist_id", "selection_basis_sha256", "partition",
                       "finding_ids", "page_size", "research_only"))
    qual.require(spec["research_only"] is True, "research-only investigation worklist required")
    qual.token(spec["worklist_id"])
    qual.digest(spec["selection_basis_sha256"])
    qual.integer(spec["page_size"], 1, MAX_PAGE_ITEMS)
    partition = spec["partition"]
    qual.require(partition is None or isinstance(partition, str), "invalid worklist partition")
    qual.require(partition in views, "worklist partition not present")
    ids = qual.array(spec["finding_ids"], MAX_WORKLIST_ITEMS)
    for ident in ids:
        qual.digest(ident)
    qual.require(len(set(ids)) == len(ids), "duplicate selected finding")
    all_rows = _findings(views[partition])
    qual.require(set(ids) <= set(all_rows), "selected finding not in pinned inventory partition")
    return [all_rows[ident] for ident in sorted(ids)], len(all_rows)


def _worklist(verified, spec):
    rows, total = _selection(spec, _views(verified))
    size = spec["page_size"]
    entries = [{"finding_id": row["finding_id"], "fingerprint_sha256": row["fingerprint_sha256"]}
               for row in rows]
    pages = []
    for start in range(0, len(entries), size):
        group = entries[start:start+size]
        pages.append({
            "page_index": len(pages), "start": start, "stop": start+len(group),
            "entry_roster_sha256": qual.hash_value(PAGE, group),
        })
    # An empty selection has no pages; no invented investigation tasks.
    return qual.seal(WORKLIST, {
        "inventory_sha256": verified["sha256"], "spec": spec,
        "selected_finding_count": len(entries), "unselected_finding_count": total-len(entries),
        "selected_entries": entries, "pages": pages,
        "selected_all_findings_in_partition": len(entries) == total,
        "operator_selection_is_not_clinical_priority": True,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
        "classification": "restricted_research_metadata",
    })


def worklist(common, snapshot, spec):
    return _worklist(_verified(common, snapshot, False), spec)


def protected_worklist(common, audit, snapshot, spec):
    return _worklist(_verified(common, snapshot, True, audit), spec)


def _check_worklist(verified, receipt, receipt_pin):
    p = qual.open_envelope(receipt, WORKLIST, receipt_pin)
    rebuilt = _worklist(verified, p["spec"])
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt),
                 "investigation worklist does not replay")
    return p


def verify_worklist(common, snapshot, receipt, receipt_pin):
    _check_worklist(_verified(common, snapshot, False), receipt, receipt_pin)
    return receipt


def verify_protected_worklist(common, audit, snapshot, receipt, receipt_pin):
    _check_worklist(_verified(common, snapshot, True, audit), receipt, receipt_pin)
    return receipt


def _page(verified, worklist_receipt, worklist_pin, page_index):
    p = _check_worklist(verified, worklist_receipt, worklist_pin)
    all_rows = _findings(_views(verified)[p["spec"]["partition"]])
    return _page_from_verified(verified, p, worklist_pin, page_index, all_rows)


def _page_from_verified(verified, p, worklist_pin, page_index, all_rows):
    qual.integer(page_index, 0, MAX_WORKLIST_ITEMS)
    qual.require(page_index < len(p["pages"]), "worklist page does not exist")
    page = p["pages"][page_index]
    entries = p["selected_entries"][page["start"]:page["stop"]]
    qual.require(qual.hash_value(PAGE, entries) == page["entry_roster_sha256"],
                 "worklist page roster differs")
    rows = [all_rows[e["finding_id"]] for e in entries]
    qual.require(all(r["fingerprint_sha256"] == e["fingerprint_sha256"] for r, e in zip(rows, entries)),
                 "worklist finding fingerprint differs")
    return qual.seal(PAGE, {
        "inventory_sha256": verified["sha256"], "worklist_sha256": worklist_pin,
        "partition": p["spec"]["partition"], "page_index": page_index,
        "entry_roster_sha256": page["entry_roster_sha256"], "findings": rows,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
        "classification": "restricted_research_metadata",
    })


def page(common, snapshot, receipt, receipt_pin, page_index):
    return _page(_verified(common, snapshot, False), receipt, receipt_pin, page_index)


def protected_page(common, audit, snapshot, receipt, receipt_pin, page_index):
    return _page(_verified(common, snapshot, True, audit), receipt, receipt_pin, page_index)


def verify_page(common, snapshot, worklist_receipt, worklist_pin, page_index, receipt, receipt_pin):
    qual.open_envelope(receipt, PAGE, receipt_pin)
    rebuilt = page(common, snapshot, worklist_receipt, worklist_pin, page_index)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt), "investigation worklist page does not replay")
    return rebuilt


def verify_protected_page(common, audit, snapshot, worklist_receipt, worklist_pin, page_index,
                          receipt, receipt_pin):
    qual.open_envelope(receipt, PAGE, receipt_pin)
    rebuilt = protected_page(common, audit, snapshot, worklist_receipt, worklist_pin, page_index)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt), "protected investigation worklist page does not replay")
    return rebuilt
