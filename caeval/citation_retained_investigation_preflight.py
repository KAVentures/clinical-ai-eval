"""Early investigation metadata validation against existing pinned study receipts.

Only the disclosed findings and their associations can be inspected
without original study inputs. Full native replay remains necessary
to determine whether a finding is justified or an omitted finding
should have existed. No finding is closed, no evidence is adjudicated,
and no new clinical score or safety decision is introduced.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_retained_study_bundle as bundle
from . import citation_retained_study_export as export
from . import citation_retained_investigation as native
from . import citation_retained_investigation_worklist as work
from . import citation_retained_investigation_inspection as inspection
from . import citation_retained_bundle_investigation as adapter
from . import citation_retained_investigation_metadata as metadata

CELL_FIELDS = ("unit_id", "arm_id", "group_id", "response_plan_status", "reference_status",
               "planned_task_counts", "finding_count")
FINDING_FIELDS = ("finding_id", "unit_id", "arm_id", "group_id", "kind", "subject",
                  "detail", "observed_count", "plan_sha256", "fingerprint_sha256")
RESPONSE_FIELDS = CELL_FIELDS[:-1]
EVALUATOR_KINDS = frozenset(native.KINDS[2:6])
MISSING_RESPONSE_KINDS = frozenset(native.KINDS[:2])
VIEW_FIELDS = ("cells", "findings", "overall", "by_arm")
NATIVE_FIELDS = ("cohort_design_sha256", "cohort_inventory_sha256", "study_design_sha256",
                 "pre_reference_artifact_lock_sha256", "base_report_sha256")
PROTECTED_FIELDS = ("split_design_sha256", "separation_report_sha256", "declared_split_metadata_checks_clear",
                    "nonprotected_cells_excluded", "by_partition", "qualification_and_external_pooled")


def _eq(a, b, message):
    qual.require(qual.canonical(a) == qual.canonical(b), message)


def _key(row):
    return qual.token(row["unit_id"]), qual.token(row["arm_id"])


def _index(rows, fields, limit, key):
    result = {}
    for row in qual.array(rows, limit):
        qual.fields(row, fields)
        ident = key(row)
        qual.require(ident not in result, "duplicate disclosed investigation row")
        result[ident] = row
    qual.require(list(result) == sorted(result), "disclosed investigation row order differs")
    return result


def _finding(design_pin, row, cell, locked):
    """Use the native identity and fingerprint calculation, never raw text."""
    qual.require(row["group_id"] == cell["group_id"], "investigation disclosed finding group differs")
    _eq(row["plan_sha256"], locked["plan_sha256"], "investigation disclosed finding plan pin differs")
    kind = row["kind"]
    qual.require(isinstance(kind, str) and kind in native.KINDS, "unknown disclosed investigation kind")
    qual.require(isinstance(row["subject"], dict) and isinstance(row["detail"], dict),
                 "disclosed investigation subject and detail must be objects")
    rebuilt = native._item(design_pin, row, kind, row["subject"], row["detail"], row["observed_count"])
    _eq(row, rebuilt, "investigation disclosed finding identity or fingerprint differs")
    status = cell["response_plan_status"]
    if status != "response_plan_replayed":
        qual.require(kind == status, "unknown response roster has unsupported investigation finding")
        _eq(row["subject"], {}, "missing response investigation subject differs")
        qual.require(row["observed_count"] == 1, "missing response investigation count differs")
        if status == "response_plan_not_supplied":
            _eq(row["detail"], {}, "missing response plan investigation detail differs")
        else:
            qual.fields(row["detail"], ("inventory_reason",))
            reason = row["detail"]["inventory_reason"]
            qual.require(isinstance(reason, str) and reason in native.cohort.UNAVAILABLE,
                         "unavailable response investigation reason differs")
            if "inventory_reason" in locked:
                qual.require(reason == locked["inventory_reason"], "unavailable response investigation reason differs from lock")
        return
    qual.require(kind not in MISSING_RESPONSE_KINDS, "known response roster claims missing response")
    if kind == "reference_not_supplied":
        qual.require(cell["reference_status"] == "reference_not_supplied", "disclosed reference absence differs from report")
        _eq(row["subject"], {}, "missing reference investigation subject differs")
        _eq(row["detail"], {}, "missing reference investigation detail differs")
        qual.require(row["observed_count"] == 1, "missing reference investigation count differs")


def _view(view, original, lock, design_pin, matched, integrity_view=None, lineage_view=None):
    cells = _index(view["cells"], CELL_FIELDS, bundle.retained.MAX_CELLS, _key)
    original_cells = {_key(row): row for row in original["children"]}
    qual.require(set(cells) == set(original_cells) == set(lock), "investigation disclosed response roster differs")
    findings = _index(view["findings"], FINDING_FIELDS, native.MAX_FINDINGS, lambda row: qual.digest(row["finding_id"]))
    by_cell = {key: [] for key in cells}
    models = {r["evaluator_id"] for r in original["overall"]["evaluator_results_on_known_task_rosters"]}
    disclosed_integrity = None if integrity_view is None else {_key(row):row for row in integrity_view["cells"]}
    disclosed_lineage = None if lineage_view is None else {_key(row):row for row in lineage_view["cells"]}
    if disclosed_lineage is not None:
        qual.require(set(disclosed_lineage) == set(cells), "investigation lineage cell roster differs")
    if disclosed_integrity is not None:
        qual.require(set(disclosed_integrity) == set(cells), "investigation integrity cell roster differs")
    for row in findings.values():
        key = _key(row)
        qual.require(key in cells, "disclosed investigation finding has no original response")
        _finding(design_pin, row, cells[key], lock[key])
        metadata.check_shape(row, cells[key]["planned_task_counts"], models)
        by_cell[key].append(row)
    for key, cell in cells.items():
        _eq({f: cell[f] for f in RESPONSE_FIELDS}, {f: original_cells[key][f] for f in RESPONSE_FIELDS},
            "investigation disclosed response metadata differs from report")
        rows = by_cell[key]
        qual.require(qual.integer(cell["finding_count"], 0, native.MAX_FINDINGS) == len(rows),
                     "investigation disclosed cell finding denominator differs")
        if cell["response_plan_status"] != "response_plan_replayed":
            qual.require(len(rows) == 1, "unknown response roster must retain its missing response finding")
            continue
        absent = sum(r["kind"] == "reference_not_supplied" for r in rows)
        qual.require(absent == int(cell["reference_status"] == "reference_not_supplied"),
                     "investigation disclosed missing reference finding differs")
        metadata.check_cell(rows, cell)
        if disclosed_integrity is not None:
            metadata.check_integrity_margins(rows, disclosed_integrity[key])
        if disclosed_lineage is not None:
            metadata.check_lineage_margins(rows, disclosed_lineage[key])
        if matched:
            # All matched artifact fields needed for these particular
            # findings are disclosed in the original lock. Reuse its
            # original emitter rather than independently classifying.
            rebuilt = []
            native._evaluator_findings(rebuilt, design_pin, lock[key])
            actual = sorted((r for r in rows if r["kind"] in EVALUATOR_KINDS), key=lambda r:r["finding_id"])
            _eq(actual, sorted(rebuilt, key=lambda r:r["finding_id"]),
                "investigation disclosed evaluator findings differ from lock")
    metadata.check_evaluator_margins(list(findings.values()), original["overall"])
    for arm in original["by_arm"]:
        metadata.check_evaluator_margins([row for row in findings.values() if row["arm_id"] == arm["arm_id"]], arm)
    _eq(view["overall"], native._summary(list(cells.values()), list(findings.values())),
        "investigation disclosed overall summary differs")
    arms = [row["arm_id"] for row in original["by_arm"]]
    expected = [{"arm_id": arm, **native._summary(
        [row for row in cells.values() if row["arm_id"] == arm],
        [row for row in findings.values() if row["arm_id"] == arm])} for arm in arms]
    _eq(view["by_arm"], expected, "investigation disclosed arm summary differs")
    return len(findings)


def check_inventory(scope, manifest_pin, prepared_pin, snapshot, prepared, receipt):
    """Check exact native receipt associations and disclosed inventory counts."""
    original = snapshot["result"]["payload"]["original_report"]
    lock = prepared["payload"]["lock_receipt"]
    p = receipt["payload"]
    value = p["native_inventory"]
    schema = native.REPORT if scope == "matched" else native.PROTECTED_REPORT
    n = qual.open_envelope(value, schema, value["sha256"])
    export._authority(value)
    fields = (*NATIVE_FIELDS, *native._boundary())
    qual.fields(n, (*fields, *(VIEW_FIELDS if scope == "matched" else PROTECTED_FIELDS)))
    base = original["payload"]
    for field in ("cohort_design_sha256", "cohort_inventory_sha256", "pre_reference_artifact_lock_sha256"):
        qual.require(qual.digest(n[field]) == base[field], "investigation disclosed native study association differs")
    design_field = "retained_design_sha256" if scope == "matched" else "protected_retained_design_sha256"
    design_pin = qual.digest(n["study_design_sha256"])
    qual.require(design_pin == base[design_field], "investigation disclosed study design differs")
    qual.require(n["base_report_sha256"] == original["sha256"], "investigation disclosed original report differs")
    for field, expected in native._boundary().items():
        _eq(n[field], expected, "investigation disclosed authority or limitations differ")
    locked = {_key(row): row for row in lock["payload"]["cells"]}
    views = work._views(value)
    supplements = snapshot["result"]["payload"]["supplements"]
    def component_views(role):
        if role not in supplements:
            return {}
        data = supplements[role]["receipt"]["payload"]
        return {None:data} if scope == "matched" else bundle.handoff._partitions(data)
    integrity_views = component_views("group_integrity")
    lineage_views = component_views("source_lineage")
    if scope == "matched":
        count = _view(views[None], base, locked, design_pin, True, integrity_views.get(None), lineage_views.get(None))
    else:
        for field in ("split_design_sha256", "separation_report_sha256", "declared_split_metadata_checks_clear",
                      "nonprotected_cells_excluded"):
            _eq(n[field], base[field], "investigation disclosed protected association differs")
        qual.require(n["qualification_and_external_pooled"] is False, "investigation protected views pooled")
        parts = bundle.handoff._partitions(base)
        for view in views.values():
            qual.fields(view, ("partition", *VIEW_FIELDS))
        count = sum(_view(view, parts[part], {key:row for key,row in locked.items() if row["partition"] == part},
                          design_pin, False, integrity_views.get(part), lineage_views.get(part)) for part,view in views.items())
    qual.integer(count, 0, native.MAX_FINDINGS)
    expected = adapter._wrap_inventory(scope, manifest_pin, prepared_pin, snapshot, value)
    _eq(expected, receipt, "investigation disclosed inventory wrapper differs")
    return value


def check_worklist(scope, manifest_pin, prepared_pin, snapshot, inventory, inventory_pin, receipt):
    value = inventory["payload"]["native_inventory"]
    native_worklist = receipt["payload"]["native_worklist"]
    work._check_worklist(value, native_worklist, native_worklist["sha256"])
    expected = adapter._wrap_worklist(scope, manifest_pin, prepared_pin, snapshot, inventory_pin, native_worklist)
    _eq(expected, receipt, "investigation disclosed worklist wrapper differs")
    return native_worklist


def check_inspection(scope, manifest_pin, prepared_pin, snapshot, inventory, inventory_pin,
                     worklist, worklist_pin, design, design_pin, rows, prior=None):
    value = inventory["payload"]["native_inventory"]
    native_worklist = worklist["payload"]["native_worklist"]
    result = inspection._report(value, native_worklist, design, design_pin, rows)
    if prior is not None:
        expected = adapter._wrap_inspection(scope, manifest_pin, prepared_pin, snapshot,
                                            inventory_pin, worklist_pin, design_pin, result)
        _eq(expected, prior, "investigation disclosed inspection report differs")
    return None
