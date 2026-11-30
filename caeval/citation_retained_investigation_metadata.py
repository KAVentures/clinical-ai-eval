"""Native finding metadata schemas and disclosed count reconciliation.

These checks do not infer missing clinical labels or authenticate a
physician assessment. They restrict the existing inventory projection
to the native metadata vocabulary and reconcile exactly those counts
already disclosed by the original retained report or integrity receipt.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_retained_investigation as native
from . import citation_evaluator_batches as batches
from . import citation_retained_detached_aggregates as aggregates

EVALUATOR_KINDS = frozenset(native.KINDS[2:6])
COVERAGE_KINDS = frozenset(("coverage_reference_unresolved", "coverage_omission"))
SOURCE_KINDS = frozenset(("source_missing", "source_noncurrent",
                         "source_reference_adverse", "source_reference_unresolved"))
REFERENCE_KINDS = frozenset(native.KINDS[6:])


def _token_fields(row, names):
    qual.fields(row, names)
    for value in row.values():
        qual.token(value)


def _digest_or_none(value):
    if value is not None:
        qual.digest(value)


def check_shape(row, tasks, models):
    """Refuse extra text-bearing detail fields and invalid native labels."""
    kind = row["kind"]
    subject, detail = row["subject"], row["detail"]
    count = qual.integer(row["observed_count"], 0, 100000)
    if kind == "response_unavailable":
        qual.fields(subject, ())
        qual.fields(detail, ("inventory_reason",))
        qual.require(isinstance(detail["inventory_reason"], str) and detail["inventory_reason"] in native.cohort.UNAVAILABLE,
                     "unknown investigation unavailable reason")
    elif kind in ("response_plan_not_supplied", "reference_not_supplied", "no_mapped_claims"):
        qual.fields(subject, ())
        qual.fields(detail, ())
    elif kind in EVALUATOR_KINDS:
        qual.fields(subject, ("evaluator_id", "parse_state") if kind == "evaluator_attempt_invalid" else ("evaluator_id",))
        ident = qual.token(subject["evaluator_id"])
        qual.require(ident in models, "investigation finding evaluator is not in retained report")
        qual.require(tasks is not None, "evaluator finding has no known task roster")
        total = sum(tasks.values())
        qual.integer(count, 0, total)
        if kind == "evaluator_inventory_not_supplied":
            qual.fields(detail, ("expected_packet_sha256", "expected_manifest_sha256"))
            qual.digest(detail["expected_packet_sha256"])
            _digest_or_none(detail["expected_manifest_sha256"])
            qual.require(count == total, "missing evaluator inventory count differs from task roster")
        elif kind == "evaluator_batch_not_supplied":
            qual.fields(detail, ("manifest_sha256", "missing_batch_indices"))
            qual.digest(detail["manifest_sha256"])
            indices = qual.array(detail["missing_batch_indices"], batches.limits.MAX_BATCHES, 1)
            for index in indices:
                qual.integer(index, 0, batches.limits.MAX_BATCHES-1)
            qual.require(indices == sorted(set(indices)), "investigation missing batch index roster differs")
            qual.require(len(indices) <= max(total, 1) and (count >= len(indices) if total else count == 0),
                         "investigation missing batch task count differs")
        else:
            qual.fields(detail, ("artifact_receipt_sha256",))
            qual.digest(detail["artifact_receipt_sha256"])
            qual.integer(count, 1, total)
            if kind == "evaluator_attempt_invalid":
                state = subject["parse_state"]
                qual.require(isinstance(state, str) and state in native.INVALID_PARSE,
                             "investigation invalid parse state differs")
        return
    elif kind == "reviewer_submission_not_supplied":
        _token_fields(subject, ("role", "reviewer_id"))
        qual.require(subject["role"] in ("coverage", "source"), "investigation reviewer role differs")
        qual.fields(detail, ())
    elif kind in COVERAGE_KINDS:
        _token_fields(subject, ("segment_id",))
        qual.fields(detail, ("reference_status",))
        expected = ("omitted_claim",) if kind == "coverage_omission" else ("indeterminate", "unassessed", "contested")
        qual.require(detail["reference_status"] in expected, "investigation coverage label differs")
    elif kind in SOURCE_KINDS:
        _token_fields(subject, ("claim_id", "source_id"))
        qual.fields(detail, ("source_state", "reference_status"))
        state, status = detail["source_state"], detail["reference_status"]
        if kind == "source_missing":
            valid = state == status == "missing"
        elif kind == "source_noncurrent":
            valid = state in native.NONCURRENT and status == state
        elif kind == "source_reference_adverse":
            valid = state == "current_declared" and status in native.ADVERSE
        else:
            valid = state == "current_declared" and status == "unresolved"
        qual.require(valid, "investigation source state or reference label differs")
    elif kind == "claim_uncited":
        _token_fields(subject, ("claim_id",))
        qual.fields(detail, ())
    else:
        raise qual.QualificationError("unknown investigation finding kind")
    qual.require(count == 1, "native structural finding must count one disclosed item")


def check_cell(rows, cell):
    """Different diagnostic kinds may overlap, but one native subject cannot contradict itself."""
    if cell["planned_task_counts"] is None:
        return
    tasks = cell["planned_task_counts"]
    coverage = set()
    source = set()
    reviewers = set()
    reviewer_roles = Counter()
    claims = set()
    no_claims = 0
    missing = {}
    counts = Counter()
    for row in rows:
        kind, subject = row["kind"], row["subject"]
        if kind in COVERAGE_KINDS:
            key = subject["segment_id"]
            qual.require(key not in coverage, "investigation coverage subject has contradictory findings")
            coverage.add(key)
        elif kind in SOURCE_KINDS:
            key = subject["claim_id"], subject["source_id"]
            qual.require(key not in source, "investigation citation subject has contradictory findings")
            source.add(key)
        elif kind == "reviewer_submission_not_supplied":
            key = subject["reviewer_id"]
            qual.require(key not in reviewers, "investigation missing reviewer repeated across roles")
            reviewers.add(key)
            reviewer_roles[subject["role"]] += 1
        elif kind == "claim_uncited":
            claims.add(subject["claim_id"])
        elif kind == "no_mapped_claims":
            no_claims += 1
        elif kind in EVALUATOR_KINDS:
            ident = subject["evaluator_id"]
            if kind == "evaluator_inventory_not_supplied":
                missing[ident] = True
            else:
                counts[ident] += row["observed_count"]
    qual.require(len(coverage) <= tasks["coverage"] and len(source) <= qual.MAX_PAIRS,
                 "investigation disclosed subject count exceeds native task budget")
    current = sum(r["kind"] in ("source_reference_adverse", "source_reference_unresolved") for r in rows)
    qual.require(current <= tasks["source"], "investigation current source findings exceed native task roster")
    qual.require(len(claims) <= qual.MAX_CLAIMS, "investigation uncited claims exceed native claim budget")
    qual.require(not (claims & {key[0] for key in source}), "investigation uncited claim has citation finding")
    qual.require(not no_claims or (not claims and not source), "investigation empty claim roster contains claim findings")
    qual.require(all(n <= 2 for n in reviewer_roles.values()), "investigation missing reviewer role denominator differs")
    qual.require(not (set(missing) & set(counts)), "missing evaluator inventory claims supplied attempts")
    qual.require(all(n <= sum(tasks.values()) for n in counts.values()), "investigation evaluator findings exceed task roster")
    ref = cell["reference_status"]
    qual.integer(len(reviewers), 0, 4)
    if ref == "reference_full_roster":
        qual.require(not reviewers, "full reference roster claims missing reviewer")
    elif ref == "reference_not_supplied":
        qual.require(len(reviewers) == 4, "absent reference roster missing reviewer denominator differs")
    else:
        qual.require(bool(reviewers), "partial reference roster claims full reviewer inventory")


def check_evaluator_margins(findings, original):
    """Reconcile evaluator diagnostic categories with the native aggregate.

    This is especially important in protected studies, where the detached
    lock intentionally omits per-cell evaluator artifacts.
    """
    totals = {}
    for row in original["artifact_inventory_by_evaluator"]:
        ident = row["evaluator_id"]
        totals[ident] = Counter()
    for row in findings:
        kind = row["kind"]
        if kind not in EVALUATOR_KINDS:
            continue
        counter = totals[row["subject"]["evaluator_id"]]
        n = row["observed_count"]
        if kind == "evaluator_inventory_not_supplied":
            counter["missing_inventories"] += 1
            counter["missing_attempt_tasks"] += n
        elif kind == "evaluator_batch_not_supplied":
            counter["partial_batch_inventories"] += 1
            counter["missing_attempt_tasks"] += n
        elif kind == "evaluator_attempt_unavailable":
            counter["unavailable"] += n
        else:
            counter[row["subject"]["parse_state"]] += n
    for row in original["artifact_inventory_by_evaluator"]:
        actual = totals[row["evaluator_id"]]
        expected = Counter({field: row[field] for field in
                            ("missing_inventories", "partial_batch_inventories", "missing_attempt_tasks")})
        expected.update({state: row["retained_parse_state_counts"][state]
                         for state in (*native.INVALID_PARSE, "unavailable")})
        qual.require(aggregates._same_counts(actual, expected),
                     "investigation disclosed evaluator aggregate differs from retained report")


def check_integrity_margins(rows, cell):
    """Reconcile selected integrity metadata; absence of a supplement is not zero defects."""
    plan, ref = cell["plan_counts"], cell["reference_counts"]
    if plan is None:
        return
    coverage = Counter(r["detail"]["reference_status"] for r in rows if r["kind"] in COVERAGE_KINDS)
    source = Counter(r["detail"]["reference_status"] for r in rows if r["kind"] in SOURCE_KINDS)
    kinds = Counter(r["kind"] for r in rows)
    expected_coverage = Counter({s:ref["coverage_status_counts"][s]
                                 for s in ("omitted_claim", "indeterminate", "unassessed", "contested")})
    expected_source = Counter({s:plan["citation_source_state_counts"][s] for s in ("missing", *native.NONCURRENT)})
    expected_source.update({s:ref["current_source_review_status_counts"][s] for s in (*native.ADVERSE, "unresolved")})
    qual.require(aggregates._same_counts(coverage, expected_coverage),
                 "investigation disclosed coverage findings differ from integrity receipt")
    qual.require(aggregates._same_counts(source, expected_source),
                 "investigation disclosed citation findings differ from integrity receipt")
    qual.require(kinds["reviewer_submission_not_supplied"] == ref["missing_reviewer_count"]
                 and kinds["claim_uncited"] == plan["uncited_mapped_claim_count"]
                 and kinds["no_mapped_claims"] == int(plan["mapped_claim_count"] == 0),
                 "investigation disclosed reviewer or claim findings differ from integrity receipt")


def check_lineage_margins(rows, cell):
    """Match deterministic source findings to selected pre-reference lineage.

    This comparison needs neither reference evidence nor the optional
    group-integrity receipt. The source lineage contains exact currency
    counts, but not individual source-review labels or claim identities.
    """
    if cell["catalog_occurrence_count"] is None:
        return
    states = Counter(r["detail"]["source_state"] for r in rows if r["kind"] in SOURCE_KINDS)
    qual.require(states["missing"] == cell["missing_catalog_citation_pair_count"],
                 "investigation missing citation findings differ from lineage receipt")
    for state in native.NONCURRENT:
        qual.require(states[state] == cell["citation_currency_state_counts"][state],
                     "investigation noncurrent citation findings differ from lineage receipt")
    qual.require(states["current_declared"] <= cell["citation_currency_state_counts"]["current_declared"],
                 "investigation current citation findings exceed lineage task count")
