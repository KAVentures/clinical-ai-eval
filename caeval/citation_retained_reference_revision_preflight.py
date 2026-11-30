"""Early reference-revision metadata consistency, not scientific replay.

The two pinned original reports and the candidate revision disclose
cell-level reference transitions and arm-level conditioned tables.
Rebuild their deterministic summaries and group ranges without reading
raw responses, submissions or evaluator output. Equal count margins
do not establish the underlying individual assignments or true labels.
"""
from __future__ import annotations

from collections import Counter
from itertools import product

from . import citation_applicability as qual
from . import citation_retained_reference_revision as native
from . import citation_retained_study_bundle as bundle
from . import citation_retained_study_export as export
from . import citation_retained_detached_pair as pair
from . import citation_retained_detached_aggregates as aggregates

ev = native.ev
routing = native.routing
TRANSITION_FIELDS = ("planned_task_count", "previous_reference_counts", "current_reference_counts",
                     "reference_transition_counts", "reference_change_counts",
                     "changed_binary_label_count", "reversed_determinate_label_count")
CHILD_FIELDS = ("unit_id", "arm_id", "group_id", "previous_reference_status", "current_reference_status",
                "previous_reference_report_sha256", "current_reference_report_sha256",
                "reference_report_change", "review_submission_roster_change",
                "previous_submission_count", "current_submission_count",
                "previous_comparison_report_sha256", "current_comparison_report_sha256",
                "previous_policy_report_sha256", "current_policy_report_sha256",
                "planned_task_counts", "domains")
VIEW_FIELDS = ("children", "overall", "by_arm", "group_revision_by_target_arm", "group_target_arms_pooled")
COMMON_PINS = ("cohort_design_sha256", "cohort_inventory_sha256", "pre_reference_artifact_lock_sha256",
               "previous_report_sha256", "current_report_sha256", "same_report")
PROTECTED_FIELDS = ("split_design_sha256", "protected_retained_design_sha256", "separation_report_sha256",
                    "declared_split_metadata_checks_clear", "nonprotected_cells_excluded",
                    "qualification_and_external_pooled", "by_partition")


def _equal(left, right, message):
    qual.require(qual.canonical(left) == qual.canonical(right), message)


def _key(row):
    return qual.token(row["unit_id"]), qual.token(row["arm_id"])


def _index(rows, key, limit):
    result = {}
    for row in qual.array(rows, limit):
        qual.require(isinstance(row, dict), "revision metadata row must be an object")
        ident = key(row)
        qual.require(ident not in result, "duplicate disclosed revision row")
        result[ident] = row
    qual.require(list(result) == sorted(result), "disclosed revision row order differs")
    return result


def _transitions(value, n):
    """Parse the rectangular 3-by-3 native table, then rebuild all metrics."""
    qual.fields(value, TRANSITION_FIELDS)
    counts = Counter()
    expected = list(product(ev.REFERENCES, repeat=2))
    rows = qual.array(value["reference_transition_counts"], len(expected), len(expected))
    for key, row in zip(expected, rows):
        qual.fields(row, ("previous", "current", "count"))
        qual.require((row["previous"], row["current"]) == key, "disclosed revision transition order differs")
        counts[key] = qual.integer(row["count"], 0, n)
    _equal(value, native._transitions(counts, n), "disclosed revision transition summary differs")
    return counts


def _conditioned(rows, outcomes, references, n):
    result = Counter()
    for outcome, row in zip(outcomes, qual.array(rows, len(outcomes), len(outcomes))):
        qual.fields(row, ("fixed_outcome", *TRANSITION_FIELDS))
        qual.require(row["fixed_outcome"] == outcome, "disclosed revision fixed outcome order differs")
        projected = {field: row[field] for field in TRANSITION_FIELDS}
        count = qual.integer(projected["planned_task_count"], 0, n)
        table = _transitions(projected, count)
        result.update({(a, b, outcome): value for (a, b), value in table.items()})
    _equal(rows, native._conditioned(result, references, outcomes, n),
           "disclosed conditioned revision transitions differ")
    return result


def _domain(value, references, models, policies):
    qual.fields(value, (*TRANSITION_FIELDS, "by_fixed_evaluator_prediction", "by_fixed_policy_route"))
    n = sum(references.values())
    _equal({field: value[field] for field in TRANSITION_FIELDS},
           native._transitions(references, n), "disclosed revision aggregate differs from child transitions")
    raw = {"references": references, "predictions": {}, "routes": {}}
    for key, ids, ident, table, outcomes, output in (
        ("by_fixed_evaluator_prediction", models, "evaluator_id", "predictions", ev.PREDICTIONS, "predictions"),
        ("by_fixed_policy_route", policies, "policy_id", "routes", routing.ROUTES, "routes"),
    ):
        for name, row in zip(sorted(ids), qual.array(value[key], len(ids), len(ids))):
            qual.fields(row, (ident, table))
            qual.require(row[ident] == name, "disclosed revision conditioned identity roster differs")
            raw[output][name] = _conditioned(row[table], outcomes, references, n)
    _equal(value, native._domain_summary(raw, models, policies), "disclosed revision conditioned summary differs")
    return raw


def _submission_count(status, pin, count):
    if pin is None:
        qual.require(count is None and status in ("task_roster_unknown", "reference_not_supplied"),
                     "absent reference claims disclosed submissions")
    else:
        qual.digest(pin)
        n = qual.integer(count, 0, 4)
        qual.require(status == ("reference_full_roster" if n == 4 else "reference_partial"),
                     "disclosed revision reviewer count differs from reference state")


def _submission_change(row):
    a, b = row["previous_submission_count"], row["current_submission_count"]
    status = row["review_submission_roster_change"]
    if a is None or b is None:
        qual.require(status == native._delta(a, b), "disclosed revision submission presence change differs")
    elif a != b:
        qual.require(status == "changed", "different submission counts claim unchanged roster")
    else:
        qual.require(status in ("changed", "unchanged"), "disclosed revision submission change differs")
    if row["reference_report_change"] == "unchanged":
        qual.require(a == b and status == "unchanged", "identical reference report claims changed submission roster")
    if a == b == 0:
        qual.require(status == "unchanged", "empty submission roster claims change")


def _child(row, before, after):
    qual.fields(row, CHILD_FIELDS)
    for field in ("unit_id", "arm_id", "group_id", "planned_task_counts"):
        _equal(row[field], before[field], "disclosed revision frozen cell metadata differs")
        _equal(before[field], after[field], "disclosed revision changed frozen cell metadata")
    for prefix, original in (("previous", before), ("current", after)):
        for field in ("reference_status", "reference_report_sha256", "comparison_report_sha256", "policy_report_sha256"):
            _equal(row[prefix+"_"+field], original[field], "disclosed revision cell native association differs")
        _submission_count(original["reference_status"], original["reference_report_sha256"],
                          row[prefix+"_submission_count"])
    native._reference_status(row["previous_reference_status"], row["current_reference_status"])
    _equal(row["reference_report_change"], native._delta(before["reference_report_sha256"], after["reference_report_sha256"]),
           "disclosed revision reference report change differs")
    _submission_change(row)
    if row["planned_task_counts"] is None:
        qual.require(row["domains"] is None, "unknown revision task roster claims transitions")
        return None
    qual.fields(row["domains"], ev.DOMAINS)
    result = {}
    for domain in ev.DOMAINS:
        n = row["planned_task_counts"][domain]
        table = _transitions(row["domains"][domain], n)
        if before["reference_status"] == "reference_not_supplied":
            qual.require(all(a == "unknown" or count == 0 for (a,b), count in table.items()),
                         "absent previous reference claims determinate revision labels")
        if after["reference_status"] == "reference_not_supplied":
            qual.require(all(b == "unknown" or count == 0 for (a,b), count in table.items()),
                         "absent current reference claims determinate revision labels")
        if before["reference_report_sha256"] == after["reference_report_sha256"]:
            qual.require(all(a == b or count == 0 for (a,b), count in table.items()),
                         "identical reference report claims label transitions")
        result[domain] = {"references": table, "predictions": {}, "routes": {}}
    return result


def _read_arm(row, bucket, previous, current, models, policies):
    qual.fields(row["domains"], ev.DOMAINS)
    for d in ev.DOMAINS:
        raw = _domain(row["domains"][d], bucket["reference_transitions"][d], models, policies)
        for ident, counts in raw["predictions"].items():
            bucket["prediction_transitions"][d,ident] = counts
        for ident, counts in raw["routes"].items():
            bucket["route_transitions"][d,ident] = counts
    expected = native._summary(bucket, previous, current, models, policies)
    _equal(row, {"arm_id": previous["arm_id"], **expected}, "disclosed revision arm summary differs")


def _view(value, previous, current):
    a = _index(previous["children"], _key, bundle.retained.MAX_CELLS)
    b = _index(current["children"], _key, bundle.retained.MAX_CELLS)
    rows = _index(value["children"], _key, bundle.retained.MAX_CELLS)
    qual.require(set(a) == set(b) == set(rows), "disclosed revision response roster differs")
    pa = _index(previous["by_arm"], lambda r:qual.token(r["arm_id"]), bundle.cohort.MAX_ARMS)
    pb = _index(current["by_arm"], lambda r:qual.token(r["arm_id"]), bundle.cohort.MAX_ARMS)
    arms = _index(value["by_arm"], lambda r:qual.token(r["arm_id"]), bundle.cohort.MAX_ARMS)
    qual.require(set(pa) == set(pb) == set(arms), "disclosed revision arm roster differs")
    summary = aggregates._summary(previous["overall"])
    models, policies = summary["models"], summary["policies"]
    buckets = {arm: native._bucket() for arm in arms}
    overall = native._bucket()
    for key, row in rows.items():
        raw = _child(row, a[key], b[key])
        native._accumulate(buckets[key[1]], row, raw)
        native._accumulate(overall, row, raw)
    for arm, row in arms.items():
        bucket = buckets[arm]
        _read_arm(row, bucket, pa[arm], pb[arm], models, policies)
        for field in ("prediction_transitions", "route_transitions"):
            for key, counts in bucket[field].items():
                overall[field].setdefault(key, Counter()).update(counts)
    _equal(value["overall"], native._summary(overall, previous["overall"], current["overall"], models, policies),
           "disclosed revision overall summary differs from arm tables")
    _equal(value["group_revision_by_target_arm"], native._group_views(list(rows.values()), list(arms.values())),
           "disclosed revision group ranges differ")
    qual.require(value["group_target_arms_pooled"] is False, "disclosed revision pools target arms")
    return rows, buckets


def check_pair(scope, manifest, prepared, previous, current):
    """Reuse the fixed-native pair checks without inventing a detached index."""
    a,b = [export._project(manifest, prepared, snap["attachment"], snap["result"])
           for snap in (previous, current)]
    pair._fixed_receipts(scope, a, b)
    pair._fixed_supplement_projections(scope, a, b)
    x,y = [pair._view_index(scope, files["original_report"]["payload"]) for files in (a,b)]
    qual.require(set(x) == set(y), "disclosed historical partition roster differs")
    for partition in x:
        pair._fixed_view(partition, x[partition], y[partition])


def check(scope, previous, current, receipt):
    """Validate an existing native revision against the pinned report projections.

    A successful check is not independent replay of the actual submissions,
    labels or individual predictions, and must not emit a new study receipt.
    """
    schema = native.REPORT if scope == "matched" else native.PROTECTED_REPORT
    value = qual.open_envelope(receipt, schema, receipt["sha256"])
    boundary = native._boundary()
    fields = (*COMMON_PINS, *boundary)
    qual.fields(value, (*fields, "retained_design_sha256", *VIEW_FIELDS) if scope == "matched"
                else (*fields, *PROTECTED_FIELDS))
    for field, expected in boundary.items():
        _equal(value[field], expected, "disclosed revision authority or limitation differs")
    reports = [snap["result"]["payload"]["original_report"] for snap in (previous,current)]
    a,b = [row["payload"] for row in reports]
    for key, original in (("previous_report_sha256",reports[0]),("current_report_sha256",reports[1])):
        _equal(value[key], original["sha256"], "disclosed revision original report association differs")
    _equal(value["same_report"], reports[0]["sha256"] == reports[1]["sha256"],
           "disclosed revision report equality differs")
    pins = ("cohort_design_sha256","cohort_inventory_sha256","pre_reference_artifact_lock_sha256")
    if scope == "matched":
        pins += ("retained_design_sha256",)
    else:
        pins += ("split_design_sha256","protected_retained_design_sha256","separation_report_sha256",
                 "declared_split_metadata_checks_clear","nonprotected_cells_excluded")
    for key in pins:
        _equal(value[key], a[key], "disclosed revision native study association differs")
        _equal(value[key], b[key], "disclosed revision native study association differs")
    if scope == "matched":
        _view(value,a,b)
    else:
        qual.require(value["qualification_and_external_pooled"] is False, "disclosed revision pools protected partitions")
        x,y = [bundle.handoff._partitions(report) for report in (a,b)]
        views = _index(value["by_partition"],lambda row:qual.token(row["partition"]),len(x))
        qual.require(set(views) == set(x) == set(y), "disclosed revision protected partition roster differs")
        for part, view in views.items():
            qual.fields(view, ("partition", *VIEW_FIELDS))
            _view(view,x[part],y[part])
    return None
