"""Reconcile existing detached integrity and lineage projections.

No source text, individual reviewer record or evaluator response is
recovered. These checks verify the disclosed cell count tables and
recompute native group summaries where all required metadata is present.
They never turn a transport receipt into a scientifically replayed study.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_evaluator_comparison as ev
from . import citation_evaluator_cohort_retained as retained
from . import citation_retained_group_integrity as integrity
from . import citation_retained_source_lineage as lineage
from . import citation_retained_detached_aggregates as aggregates
from . import citation_retained_detached_routing as routing
from . import citation_retained_detached_lineage_details as lineage_details

PLAN_FIELDS = ("mapped_claim_count", "uncited_mapped_claim_count", "segment_count",
               "citation_pair_count", "source_count", "citation_source_state_counts",
               "citation_pairs_excluded_from_semantic_evaluation", "semantic_evaluator_task_counts")
REFERENCE_FIELDS = ("current_source_review_status_counts", "coverage_status_counts",
                    "mapped_claim_status_counts", "binary_reference_counts", "missing_reviewer_count")
LINEAGE_COUNTS = ("catalog_occurrence_count", "citation_pair_count", "missing_catalog_citation_pair_count",
                  "catalog_currency_state_counts", "citation_currency_state_counts")
BASE_FIELDS = ("unit_id", "arm_id", "group_id", "response_plan_status")
ROSTER_COUNTS = ("catalog_occurrence_count", "cited_catalog_occurrence_count",
                 "uncited_catalog_occurrence_count", "citation_pair_count",
                 "distinct_response_cell_count", "distinct_declared_group_count",
                 "distinct_target_arm_count", "distinct_partition_count",
                 "catalog_currency_state_counts", "citation_currency_state_counts")


def _equal(left, right, message):
    qual.require(qual.canonical(left) == qual.canonical(right), message)


def _cells(rows):
    indexed = {}
    for row in qual.array(rows, retained.MAX_CELLS):
        key = qual.token(row["unit_id"]), qual.token(row["arm_id"])
        qual.require(key not in indexed, "duplicate detached supplemental cell")
        indexed[key] = row
    return indexed


def _counts(value, keys, maximum):
    return aggregates._counts(value, keys, maximum)


def _plan_counts(p, base):
    qual.fields(p, PLAN_FIELDS)
    claims = qual.integer(p["mapped_claim_count"], 0, qual.MAX_CLAIMS)
    qual.integer(p["uncited_mapped_claim_count"], 0, claims)
    segments = qual.integer(p["segment_count"], 0, qual.MAX_SEGMENTS)
    pairs = qual.integer(p["citation_pair_count"], 0, qual.MAX_PAIRS)
    qual.integer(p["source_count"], 0, qual.MAX_SOURCES)
    states = _counts(p["citation_source_state_counts"], integrity.SOURCE_STATES, pairs)
    excluded = qual.integer(p["citation_pairs_excluded_from_semantic_evaluation"], 0, pairs)
    expected = {"coverage": segments, "source": states["current_declared"]}
    qual.require(sum(states.values()) == pairs and excluded == pairs - expected["source"],
                 "detached integrity citation state denominator differs")
    _equal(p["semantic_evaluator_task_counts"], expected, "detached integrity semantic task roster differs")
    _equal(base["planned_task_counts"], expected, "detached integrity original task roster differs")


def _reference_counts(p, plan, status):
    qual.fields(p, REFERENCE_FIELDS)
    source = _counts(p["current_source_review_status_counts"], integrity.SEMANTIC_STATES, qual.MAX_PAIRS)
    coverage = _counts(p["coverage_status_counts"], integrity.COVERAGE_STATES, qual.MAX_SEGMENTS)
    claims = _counts(p["mapped_claim_status_counts"], integrity.CLAIM_STATES, qual.MAX_CLAIMS)
    qual.require(sum(source.values()) == plan["semantic_evaluator_task_counts"]["source"]
                 and sum(coverage.values()) == plan["segment_count"]
                 and sum(claims.values()) == plan["mapped_claim_count"]
                 and claims["uncited"] == plan["uncited_mapped_claim_count"],
                 "detached integrity reference count denominator differs")
    missing = qual.integer(p["missing_reviewer_count"], 0, 4)
    if status == "reference_not_supplied":
        qual.require(missing == 4, "absent detached reference claims supplied reviewers")
    if status == "reference_full_roster":
        qual.require(missing == 0, "full detached reference claims missing reviewers")
    if status == "reference_partial":
        # A supplied canonical report may have no reviewer submissions.
        qual.require(missing > 0, "partial detached reference has full reviewer roster")
    expected = {
        "source": {"adverse": source["contradicted"] + source["inapplicable"] + source["unsupported"],
                   "nonadverse": source["reviewed_support_and_applicability"], "unknown": source["unresolved"]},
        "coverage": {"adverse": coverage["omitted_claim"],
                     "nonadverse": coverage["complete"] + coverage["not_clinical"],
                     "unknown": coverage["indeterminate"] + coverage["unassessed"] + coverage["contested"]},
    }
    _equal(p["binary_reference_counts"], expected, "detached integrity binary reference margins differ")
    # Each domain requires two distinct role reviewers before canonical
    # agreement, including contested or indeterminate coverage, is possible.
    # Deterministic citation defects remain separate from semantic labels.
    coverage_reviewed = sum(coverage.values()) > coverage["unassessed"]
    source_reviewed = sum(source.values()) > source["unresolved"]
    qual.require(2*int(coverage_reviewed) + 2*int(source_reviewed) <= 4-missing,
                 "detached reviewed label counts exceed supplied reviewer capacity")


def _integrity_cell(row, original, lock):
    qual.fields(row, (*BASE_FIELDS, "reference_status", "plan_sha256", "reference_report_sha256",
                      "plan_counts", "reference_counts", "events"))
    _equal({f: row[f] for f in (*BASE_FIELDS, "reference_status", "reference_report_sha256")},
           {f: original[f] for f in (*BASE_FIELDS, "reference_status", "reference_report_sha256")},
           "detached integrity cell association differs")
    _equal(row["plan_sha256"], lock["plan_sha256"], "detached integrity plan pin differs from lock")
    if original["planned_task_counts"] is None:
        qual.require(all(row[key] is None for key in ("plan_counts", "reference_counts", "events")),
                     "unknown detached integrity cell claims counts")
        return
    _plan_counts(row["plan_counts"], original)
    _reference_counts(row["reference_counts"], row["plan_counts"], row["reference_status"])
    expected = {name: integrity._bound_json(bounds)
                for name, bounds in integrity._cell_events(row["plan_counts"], row["reference_counts"]).items()}
    _equal(row["events"], expected, "detached integrity cell event projection differs")


def _binary_margins(rows, original):
    expected = {domain: Counter() for domain in ev.DOMAINS}
    for row in rows:
        if row["reference_counts"] is not None:
            for domain in ev.DOMAINS:
                expected[domain].update(row["reference_counts"]["binary_reference_counts"][domain])
    metrics = aggregates._summary(original)
    for domain in ev.DOMAINS:
        qual.require(aggregates._same_counts(expected[domain], metrics["references"][domain]),
                     "detached integrity reference margins differ from evaluator tables")


def check_integrity(view, base, lock_rows):
    """Rebuild the exact native group projection from disclosed cell tables."""
    original = _cells(base["children"])
    rows = _cells(view["cells"])
    locks = _cells(lock_rows)
    qual.require(set(rows) == set(original) == set(locks), "detached integrity cell roster differs")
    for key, row in rows.items():
        _integrity_cell(row, original[key], locks[key])
    arms = [row["arm_id"] for row in base["by_arm"]]
    result = integrity._views(view["cells"], arms, base["by_arm"])
    for field in ("cells", "by_target_arm", "matched_target_arm_diagnostics"):
        _equal(view[field], result[field], "detached native group integrity projection differs")
    _binary_margins(view["cells"], base["overall"])
    for arm in base["by_arm"]:
        _binary_margins([row for row in view["cells"] if row["arm_id"] == arm["arm_id"]], arm)


def _lineage_cell(row, original, lock, partition):
    qual.fields(row, (*BASE_FIELDS, "partition", "plan_sha256", *LINEAGE_COUNTS))
    _equal({f: row[f] for f in BASE_FIELDS}, {f: original[f] for f in BASE_FIELDS},
           "detached lineage cell association differs")
    _equal(row["plan_sha256"], lock["plan_sha256"], "detached lineage plan pin differs from lock")
    _equal(row["partition"], partition, "detached lineage partition differs")
    _lineage_counts(row, original["planned_task_counts"])


def _lineage_counts(row, tasks):
    if tasks is None:
        qual.require(all(row[k] is None for k in LINEAGE_COUNTS), "unknown detached lineage cell claims counts")
        return
    n = qual.integer(row["catalog_occurrence_count"], 0, qual.MAX_SOURCES)
    pairs = qual.integer(row["citation_pair_count"], 0, qual.MAX_PAIRS)
    missing = qual.integer(row["missing_catalog_citation_pair_count"], 0, pairs)
    catalog = _counts(row["catalog_currency_state_counts"], lineage.STATES, n)
    cited = _counts(row["citation_currency_state_counts"], lineage.STATES, pairs)
    qual.require(sum(catalog.values()) == n and sum(cited.values()) + missing == pairs,
                 "detached lineage cell currency denominator differs")
    qual.require(cited["current_declared"] == tasks["source"],
                 "detached lineage cell current task count differs")
    for state in lineage.STATES:
        qual.require(catalog[state] > 0 or cited[state] == 0,
                     "detached lineage cites absent currency class")


def _roster(value, maximum):
    """Check disclosed occurrence totals without inventing omitted occurrences."""
    qual.fields(value, ROSTER_COUNTS)
    n = qual.integer(value["catalog_occurrence_count"], 0, maximum)
    pairs = qual.integer(value["citation_pair_count"], 0, retained.MAX_CELLS * qual.MAX_PAIRS)
    cited = qual.integer(value["cited_catalog_occurrence_count"], 0, n)
    uncited = qual.integer(value["uncited_catalog_occurrence_count"], 0, n)
    qual.require(cited + uncited == n and cited <= pairs and (cited > 0 or pairs == 0),
                 "detached lineage cited occurrence denominator differs")
    for field in ("distinct_response_cell_count", "distinct_declared_group_count",
                  "distinct_target_arm_count", "distinct_partition_count"):
        qual.integer(value[field], 0, n)
    catalog = _counts(value["catalog_currency_state_counts"], lineage.STATES, n)
    currency = _counts(value["citation_currency_state_counts"], lineage.STATES, pairs)
    qual.require(sum(catalog.values()) == n and sum(currency.values()) == pairs,
                 "detached lineage aggregate currency denominator differs")
    return n, pairs, catalog, currency


def _lineage_versions(view, n, pairs, catalog, currency):
    versions = qual.array(view["version_summaries"], lineage.MAX_DISTINCT_KEYS)
    seen = set()
    identities = set()
    total_catalog = Counter()
    total_currency = Counter()
    total_n = total_pairs = 0
    cited = uncited = 0
    for row in versions:
        key = qual.digest(row["source_version_sha256"])
        qual.require(key not in seen, "duplicate detached lineage version")
        seen.add(key)
        identities.add(qual.digest(row["source_identity_sha256"]))
        size, count, states, citations = _roster({k: row[k] for k in ROSTER_COUNTS}, n)
        qual.require(size > 0, "empty detached lineage version")
        for field in ("distinct_text_digest_count", "distinct_provenance_digest_count",
                      "distinct_validity_digest_count", "distinct_retrieval_date_count"):
            qual.integer(row[field], 1, size)
        total_n += size
        total_pairs += count
        cited += row["cited_catalog_occurrence_count"]
        uncited += row["uncited_catalog_occurrence_count"]
        total_catalog.update(states)
        total_currency.update(citations)
    qual.require(total_n == n and total_pairs == pairs and aggregates._same_counts(total_catalog, catalog) and aggregates._same_counts(total_currency, currency),
                 "detached lineage version totals differ from aggregate")
    roster = view["catalog_and_cited_occurrences"]
    qual.require(cited == roster["cited_catalog_occurrence_count"] and uncited == roster["uncited_catalog_occurrence_count"],
                 "detached lineage version cited occurrence totals differ")
    qual.require(qual.integer(view["distinct_declared_source_identity_count"], 0, n) == len(identities)
                 and qual.integer(view["distinct_declared_source_version_count"], 0, n) == len(seen),
                 "detached lineage distinct identity denominator differs")
    text_count = qual.integer(view["distinct_exact_source_text_digest_count"], 0, n)
    if versions:
        qual.require(max(row["distinct_text_digest_count"] for row in versions) <= text_count <=
                     sum(row["distinct_text_digest_count"] for row in versions),
                     "detached lineage distinct text count exceeds logical bounds")
    else:
        qual.require(text_count == 0, "empty detached lineage claims distinct source text")
    return identities


def _missing(view, identities, missing):
    seen = set()
    total = present = 0
    for row in qual.array(view["missing_catalog_cited_identities"], lineage.MAX_DISTINCT_KEYS):
        qual.fields(row, ("source_identity_sha256", "citation_pair_count",
                          "present_in_another_retained_catalog_in_this_view"))
        key = qual.digest(row["source_identity_sha256"])
        qual.require(key not in seen, "duplicate detached missing source identity")
        seen.add(key)
        count = qual.integer(row["citation_pair_count"], 1, missing)
        qual.require(row["present_in_another_retained_catalog_in_this_view"] is (key in identities),
                     "detached missing source identity presence differs")
        total += count
        if key in identities:
            present += count
    qual.require(total == missing and len(seen) == view["missing_catalog_cited_identity_count"]
                 and present == view["missing_pairs_with_identity_present_elsewhere_in_view"]
                 and missing-present == view["missing_pairs_with_identity_absent_from_all_known_catalogs_in_view"],
                 "detached missing source identity denominator differs")


def check_lineage(view, base, lock_rows, partition):
    original, rows, locks = _cells(base["children"]), _cells(view["cells"]), _cells(lock_rows)
    qual.require(set(original) == set(rows) == set(locks), "detached lineage cell roster differs")
    for key, row in rows.items():
        _lineage_cell(row, original[key], locks[key], partition)
    _lineage_view_counts(view, rows, partition)


def _lineage_view_counts(view, rows, partition):
    """Shared exact count arithmetic independent of reference labels."""
    known = [row for row in rows.values() if row["catalog_occurrence_count"] is not None]
    states = Counter(row["response_plan_status"] for row in rows.values())
    _equal(view["response_plan_status_counts"], {s: states[s] for s in retained.STATES},
           "detached lineage response state counts differ")
    qual.require(view["planned_response_count"] == len(rows) and
                 view["response_plans_with_known_catalog"] == len(known) and
                 view["responses_with_unknown_catalog"] == len(rows)-len(known),
                 "detached lineage response denominator differs")
    n, pairs, catalog, currency = _roster(view["catalog_and_cited_occurrences"], lineage.MAX_OCCURRENCES)
    missing = sum(row["missing_catalog_citation_pair_count"] for row in known)
    qual.require(n == sum(row["catalog_occurrence_count"] for row in known)
                 and pairs + missing == sum(row["citation_pair_count"] for row in known)
                 and pairs + missing == view["citation_pairs_on_known_plans"]
                 and missing == view["missing_catalog_citation_pair_count"],
                 "detached lineage cell aggregate denominator differs")
    for state in lineage.STATES:
        qual.require(catalog[state] == sum(row["catalog_currency_state_counts"][state] for row in known)
                     and currency[state] == sum(row["citation_currency_state_counts"][state] for row in known),
                     "detached lineage currency aggregate differs from cells")
    identities = _lineage_versions(view, n, pairs, catalog, currency)
    _missing(view, identities, missing)
    roster = view["catalog_and_cited_occurrences"]
    nonempty = [row for row in known if row["catalog_occurrence_count"] > 0]
    _equal({field: roster[field] for field in ("distinct_response_cell_count", "distinct_declared_group_count",
                                              "distinct_target_arm_count", "distinct_partition_count")},
           {"distinct_response_cell_count": len(nonempty),
            "distinct_declared_group_count": len({row["group_id"] for row in nonempty}),
            "distinct_target_arm_count": len({row["arm_id"] for row in nonempty}),
            "distinct_partition_count": int(partition is not None and bool(nonempty))},
           "detached lineage distinct scope denominator differs")


def check_lineage_lock(scope, lock, payload):
    """Validate a reference-free lineage receipt against the frozen lock.

    The protected lock omits group IDs; the lineage projection must
    consistently name a group for each unit, but those names cannot
    be authenticated until original inputs are replayed. Do not invent
    a report, reference labels or a protected evaluator inventory.
    """
    from . import citation_retained_detached_lock as metadata
    from . import citation_retained_cohort_handoff as handoff
    locked, arms, _ = metadata.check_lock(scope, lock)
    matched = scope == "matched"
    views = {None: payload} if matched else handoff._partitions(payload)
    qual.require(set(views) == ({None} if matched else set(metadata.separation.PROTECTED)),
                 "detached reference-free lineage partition roster differs")
    groups = {}
    seen = set()
    for part, view in views.items():
        rows = _cells(view["cells"])
        expected = {key for key, row in locked.items() if matched or row["partition"] == part}
        qual.require(set(rows) == expected and not seen.intersection(rows),
                     "detached reference-free lineage cell roster differs")
        seen.update(rows)
        qual.require(list(rows) == sorted(rows), "detached reference-free lineage cell order differs")
        for key, row in rows.items():
            qual.fields(row, (*BASE_FIELDS, "partition", "plan_sha256", *LINEAGE_COUNTS))
            prior = locked[key]
            state = prior["status"] if matched else prior["response_plan_status"]
            qual.require(row["response_plan_status"] == state and row["partition"] == part,
                         "detached reference-free lineage scope or response status differs")
            _equal(row["plan_sha256"], prior["plan_sha256"], "detached lineage plan pin differs from lock")
            unit, group = key[0], qual.token(row["group_id"])
            qual.require(unit not in groups or groups[unit] == group,
                         "detached reference-free lineage unit group differs across arms")
            groups[unit] = group
            if matched:
                qual.require(group == prior["group_id"], "detached lineage group pin differs from lock")
            _lineage_counts(row, prior["planned_task_counts"])
        _lineage_view_counts(view, rows, part)
        # When the lock discloses a nonempty grid, its exact arm roster
        # can also verify each native overlap and difference table.
        if arms:
            lineage_details.check_view(view, sorted(arms))
    qual.require(seen == set(locked), "detached reference-free lineage omitted locked cells")
    if not matched:
        qual.require(payload["protected_planned_response_count"] == len(locked),
                     "detached reference-free lineage protected denominator differs")
        _equal(payload["nonprotected_cells_excluded"], lock["nonprotected_cells_excluded"],
               "detached reference-free lineage excluded cells differ")
        lineage_details.check_protected(payload)


def _cross_check(integrity_view, lineage_view):
    """Compare only shared disclosed counts, not hidden source identities."""
    a, b = _cells(integrity_view["cells"]), _cells(lineage_view["cells"])
    qual.require(set(a) == set(b), "detached integrity and lineage cell rosters differ")
    for key in a:
        i, s = a[key], b[key]
        plan = i["plan_counts"]
        if plan is None:
            qual.require(s["catalog_occurrence_count"] is None, "detached supplement known roster differs")
            continue
        qual.require(plan["source_count"] == s["catalog_occurrence_count"] and
                     plan["citation_pair_count"] == s["citation_pair_count"] and
                     plan["citation_source_state_counts"]["missing"] == s["missing_catalog_citation_pair_count"],
                     "detached integrity and lineage count denominator differs")
        for state in lineage.STATES:
            qual.require(plan["citation_source_state_counts"][state] ==
                         s["citation_currency_state_counts"][state],
                         "detached integrity and lineage citation currency differs")


def check(scope, lock, base, files):
    """Check selected native supplements without manufacturing missing ones."""
    if not any(role in files for role in ("group_integrity", "source_lineage", "group_routing")):
        return
    from . import citation_retained_cohort_handoff as handoff
    original = {None: base} if scope == "matched" else handoff._partitions(base)
    supplied = {}
    for role in ("group_integrity", "source_lineage", "group_routing"):
        if role in files:
            payload = files[role]["payload"]
            supplied[role] = {None: payload} if scope == "matched" else handoff._partitions(payload)
            qual.require(set(supplied[role]) == set(original), "detached supplement partition roster differs")
    for partition, view in original.items():
        rows = [r for r in lock["cells"] if partition is None or r["partition"] == partition]
        if "group_integrity" in supplied:
            check_integrity(supplied["group_integrity"][partition], view, rows)
        if "source_lineage" in supplied:
            check_lineage(supplied["source_lineage"][partition], view, rows, partition)
            lineage_details.check_view(supplied["source_lineage"][partition], [row["arm_id"] for row in view["by_arm"]])
        if "group_routing" in supplied:
            routing.check(supplied["group_routing"][partition], view)
        if {"group_integrity", "source_lineage"} <= set(supplied):
            _cross_check(supplied["group_integrity"][partition], supplied["source_lineage"][partition])

    if scope == "protected" and "source_lineage" in supplied:
        lineage_details.check_protected(files["source_lineage"]["payload"])
