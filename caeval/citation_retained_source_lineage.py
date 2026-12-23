"""Reference-free source lineage consistency in the existing retained cohort.

A catalog source occurrence is a declared source in one retained response
plan, not an actual retrieval call. Citation-pair occurrences are counted
separately. Exact text digests are validated by the canonical plan. Source
identity, versions and provenance remain declarations; conflicts and reuse
are diagnostics, not proof of leakage or clinical validity.

Only restricted digest commitments and counts leave this projection.
Hashes of identifiers or source bytes may still disclose sensitive data.
"""
from __future__ import annotations

from collections import Counter
from itertools import combinations

from . import citation_applicability as qual
from . import citation_applicability_cohort as cohort
from . import citation_evaluator_cohort_retained as retained
from . import citation_protected_retained_cohort as protected
from . import citation_research_separation as separation

REPORT = "citation-retained-source-lineage/1"
PROTECTED_REPORT = "citation-protected-source-lineage/1"
SOURCE_KEY = "citation-source-declared-identity/1"
VERSION_KEY = "citation-source-declared-version/1"
VALIDITY_KEY = "citation-source-declared-validity/1"
STATES = ("current_declared", "superseded", "not_yet_effective", "expired")
# The original lock caps plan bytes, but a small source can occur in
# many cells. Bound projection work separately and refuse, never truncate.
MAX_OCCURRENCES = 50_000
MAX_DISTINCT_KEYS = 20_000
ISSUES = ("same_declared_version_multiple_text_digests",
          "same_declared_version_multiple_provenance_digests",
          "same_declared_version_multiple_validity_digests",
          "same_declared_version_conflicting_currency_states",
          "same_declared_identity_multiple_versions",
          "same_text_digest_multiple_declared_identities",
          "same_text_digest_multiple_declared_versions")


def _identity(source_id):
    return qual.hash_value(SOURCE_KEY, qual.token(source_id))


def _version(source_id, version):
    # Version is an existing canonical source string, not an identifier
    # invented by this projection.
    return qual.hash_value(VERSION_KEY, [qual.token(source_id), version])


def _validity(meta):
    return qual.hash_value(VALIDITY_KEY, {
        "effective_on": meta["effective_on"], "expires_on": meta["expires_on"],
    })


def _plan_occurrences(plan, pin, cell, partition):
    p = qual._plan(plan, pin)
    sources = {r["source_id"]: r for r in p["pack"]["sources"]}
    metadata = {r["source_id"]: r for r in p["source_metadata"]}
    as_of = qual._day(p["scope"]["as_of"])
    citations = Counter()
    missing = Counter()
    for _, sid, source, _, state in qual._pairs(p):
        if source is None:
            qual.require(state == "missing", "missing source state differs")
            missing[_identity(sid)] += 1
        else:
            citations[sid] += 1
    rows = []
    for sid, source in sorted(sources.items()):
        meta = metadata[sid]
        state = qual._source_state(source, meta, as_of)
        qual.require(state in STATES, "unexpected catalog source state")
        rows.append({
            "source_identity_sha256": _identity(sid),
            "source_version_sha256": _version(sid, source["version"]),
            "text_sha256": meta["text_sha256"], "provenance_sha256": meta["provenance_sha256"],
            "validity_sha256": _validity(meta), "currency_state": state,
            "retrieved_on": meta["retrieved_on"], "citation_pair_count": citations[sid],
            "unit_id": cell["unit_id"], "arm_id": cell["arm_id"], "group_id": cell["group_id"],
            "partition": partition,
        })
    # Explicitly reconcile semantic-eligible task count and all pair
    # occurrences to the original plan; unused catalog sources remain.
    current = sum(r["citation_pair_count"] for r in rows if r["currency_state"] == "current_declared")
    qual.require(current == cell["planned_task_counts"]["source"],
                 "lineage current citation count differs from locked task roster")
    return rows, missing


def _index(rows, field):
    result = {}
    for row in rows:
        result.setdefault(row[field], []).append(row)
    qual.require(len(result) <= MAX_DISTINCT_KEYS, "source lineage distinct-key budget exceeded")
    return result


def _roster(rows):
    return {
        "catalog_occurrence_count": len(rows),
        "cited_catalog_occurrence_count": sum(r["citation_pair_count"] > 0 for r in rows),
        "uncited_catalog_occurrence_count": sum(r["citation_pair_count"] == 0 for r in rows),
        "citation_pair_count": sum(r["citation_pair_count"] for r in rows),
        "distinct_response_cell_count": len({(r["unit_id"], r["arm_id"]) for r in rows}),
        "distinct_declared_group_count": len({r["group_id"] for r in rows}),
        "distinct_target_arm_count": len({r["arm_id"] for r in rows}),
        "distinct_partition_count": len({r["partition"] for r in rows if r["partition"] is not None}),
        "catalog_currency_state_counts": {s: sum(r["currency_state"] == s for r in rows) for s in STATES},
        "citation_currency_state_counts": {
            s: sum(r["citation_pair_count"] for r in rows if r["currency_state"] == s) for s in STATES},
    }


def _conflict(ident, field, rows, key):
    values = sorted({r[field] for r in rows})
    if len(values) <= 1:
        return None
    return {"key_sha256": key, "distinct_value_count": len(values),
            "distinct_values": values, **_roster(rows), "issue": ident}


def _issues(versions, identities, texts):
    checks = [
        (ISSUES[0], "text_sha256", versions),
        (ISSUES[1], "provenance_sha256", versions),
        (ISSUES[2], "validity_sha256", versions),
        (ISSUES[3], "currency_state", versions),
        (ISSUES[4], "source_version_sha256", identities),
        (ISSUES[5], "source_identity_sha256", texts),
        (ISSUES[6], "source_version_sha256", texts),
    ]
    results = []
    for name, field, index in checks:
        details = []
        for key, rows in sorted(index.items()):
            conflict = _conflict(name, field, rows, key)
            if conflict is not None:
                details.append(conflict)
        results.append({"issue": name, "affected_key_count": len(details), "details": details})
    return results


def _version_summary(versions):
    rows = []
    for key, occurrences in sorted(versions.items()):
        identities = {r["source_identity_sha256"] for r in occurrences}
        qual.require(len(identities) == 1, "declared version key identity differs")
        rows.append({
            "source_version_sha256": key, "source_identity_sha256": next(iter(identities)),
            "distinct_text_digest_count": len({r["text_sha256"] for r in occurrences}),
            "distinct_provenance_digest_count": len({r["provenance_sha256"] for r in occurrences}),
            "distinct_validity_digest_count": len({r["validity_sha256"] for r in occurrences}),
            "distinct_retrieval_date_count": len({r["retrieved_on"] for r in occurrences}),
            **_roster(occurrences),
        })
    return rows


def _keys(rows, field, cited):
    return {r[field] for r in rows if not cited or r["citation_pair_count"] > 0}


def _overlap(first, second, field):
    result = {}
    for name, cited in (("catalog", False), ("cited_catalog", True)):
        a, b = _keys(first, field, cited), _keys(second, field, cited)
        result[name] = {"first_distinct_key_count": len(a), "second_distinct_key_count": len(b),
                        "shared_distinct_key_count": len(a & b), "first_only_key_count": len(a - b),
                        "second_only_key_count": len(b - a)}
    return result


def _cross_views(rows, labels, field):
    groups = {label: [r for r in rows if r[field] == label] for label in sorted(labels)}
    return [{
        "first": a, "second": b,
        "source_identity_overlap": _overlap(groups[a], groups[b], "source_identity_sha256"),
        "source_version_overlap": _overlap(groups[a], groups[b], "source_version_sha256"),
        "exact_text_digest_overlap": _overlap(groups[a], groups[b], "text_sha256"),
        "overlap_establishes_contamination": False,
    } for a, b in combinations(sorted(groups), 2)]


def _cross_version_conflicts(rows, labels, field):
    """Compare exact variant sets across arms or protected partitions.

    Two individually consistent scopes may retain different bytes under
    the same declared version. Conversely a within-scope inconsistency
    does not establish a cross-scope difference when both sets match.
    Compare only shared declared version keys and keep the original
    scope-specific occurrence counts. Missing keys are handled separately
    by the existing overlap summaries.
    """
    scoped = {label: {} for label in sorted(labels)}
    for row in rows:
        label = row[field]
        qual.require(label in scoped, "lineage occurrence outside comparison scope")
        scoped[label].setdefault(row["source_version_sha256"], []).append(row)
    results = []
    fields = ("text_sha256", "provenance_sha256", "validity_sha256", "currency_state")
    for first, second in combinations(sorted(scoped), 2):
        a, b = scoped[first], scoped[second]
        shared = sorted(set(a) & set(b))
        views = []
        for name in fields:
            matches = Counter()
            differences = []
            for key in shared:
                x = {row[name] for row in a[key]}
                y = {row[name] for row in b[key]}
                # Sets are nonempty because the declared version occurs
                # in both scopes. Do not compare absent source catalogs.
                if x == y:
                    matches["identical_value_sets"] += 1
                    continue
                relation = "overlapping_unequal_value_sets" if x & y else "disjoint_value_sets"
                matches[relation] += 1
                differences.append({
                    "source_version_sha256": key, "relation": relation,
                    "first_distinct_values": sorted(x), "second_distinct_values": sorted(y),
                    "first_catalog_occurrence_count": len(a[key]),
                    "second_catalog_occurrence_count": len(b[key]),
                    "first_citation_pair_count": sum(row["citation_pair_count"] for row in a[key]),
                    "second_citation_pair_count": sum(row["citation_pair_count"] for row in b[key]),
                })
            qual.require(sum(matches.values()) == len(shared), "shared version comparison denominator differs")
            views.append({
                "field": name,
                "shared_declared_version_count": len(shared),
                "relation_counts": {label: matches[label] for label in (
                    "identical_value_sets", "overlapping_unequal_value_sets", "disjoint_value_sets")},
                "differing_versions": differences,
            })
        results.append({"first": first, "second": second, "by_version_field": views,
                        "source_identity_authenticated": False, "causal_attribution_established": False})
    return results


def _collect(locked, data, partition_by_unit=None, included=None):
    rows = []
    missing = Counter()
    cells = []
    for cell in locked["payload"]["cells"]:
        key = cohort._key(cell)
        if included is not None and key not in included:
            continue
        partition = None if partition_by_unit is None else partition_by_unit[cell["unit_id"]]
        summary = {
            "unit_id": cell["unit_id"], "arm_id": cell["arm_id"], "group_id": cell["group_id"],
            "partition": partition, "response_plan_status": cell["status"],
            "plan_sha256": cell["plan_sha256"], "catalog_occurrence_count": None,
            "citation_pair_count": None, "missing_catalog_citation_pair_count": None,
            "catalog_currency_state_counts": None, "citation_currency_state_counts": None,
        }
        if key in data:
            plan = data[key][0]
            occurrences, absent = _plan_occurrences(plan, plan["sha256"], cell, partition)
            qual.require(len(rows) + len(occurrences) <= MAX_OCCURRENCES,
                         "source lineage occurrence budget exceeded")
            rows.extend(occurrences)
            missing.update(absent)
            roster = _roster(occurrences)
            summary.update(catalog_occurrence_count=roster["catalog_occurrence_count"],
                           citation_pair_count=roster["citation_pair_count"]+sum(absent.values()),
                           missing_catalog_citation_pair_count=sum(absent.values()),
                           catalog_currency_state_counts=roster["catalog_currency_state_counts"],
                           citation_currency_state_counts=roster["citation_currency_state_counts"])
        cells.append(summary)
    qual.require(len(missing) <= MAX_DISTINCT_KEYS, "missing source identity budget exceeded")
    return rows, cells, missing


def _summary(rows, cells, missing, arms):
    versions = _index(rows, "source_version_sha256")
    identities = _index(rows, "source_identity_sha256")
    texts = _index(rows, "text_sha256")
    counts = Counter(c["response_plan_status"] for c in cells)
    known = counts["response_plan_replayed"]
    total = sum(c["citation_pair_count"] or 0 for c in cells)
    roster = _roster(rows)
    qual.require(total == roster["citation_pair_count"] + sum(missing.values()),
                 "source lineage citation denominator differs")
    qual.require(sum(c["catalog_occurrence_count"] or 0 for c in cells) == len(rows),
                 "source lineage catalog occurrence denominator differs")
    return {
        "planned_response_count": len(cells),
        "response_plan_status_counts": {s: counts[s] for s in retained.STATES},
        "response_plans_with_known_catalog": known,
        "responses_with_unknown_catalog": len(cells)-known,
        "distinct_declared_source_identity_count": len(identities),
        "distinct_declared_source_version_count": len(versions),
        "distinct_exact_source_text_digest_count": len(texts),
        "catalog_and_cited_occurrences": roster,
        "citation_pairs_on_known_plans": total,
        "missing_catalog_citation_pair_count": sum(missing.values()),
        "missing_catalog_cited_identity_count": len(missing),
        "missing_catalog_cited_identities": [
            {"source_identity_sha256": key, "citation_pair_count": n,
             "present_in_another_retained_catalog_in_this_view": key in identities}
            for key, n in sorted(missing.items())],
        "missing_pairs_with_identity_present_elsewhere_in_view": sum(
            n for key, n in missing.items() if key in identities),
        "missing_pairs_with_identity_absent_from_all_known_catalogs_in_view": sum(
            n for key, n in missing.items() if key not in identities),
        "version_summaries": _version_summary(versions),
        "lineage_issues": _issues(versions, identities, texts),
        "target_arm_overlap": _cross_views(rows, arms, "arm_id"),
        "target_arm_shared_version_differences": _cross_version_conflicts(rows, arms, "arm_id"),
        "cells": cells,
    }


def _boundary():
    return {
        "reference_labels_consumed": False, "actual_retrieval_verified": False,
        "publisher_authenticity_verified": False, "source_identity_authenticated": False,
        "source_metadata_independently_verified": False, "contamination_excluded": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
        "classification": "restricted_research_metadata",
        "limitations": [
            "Catalog occurrences are retained declared source entries, not verified retrieval calls.",
            "Repeated exact source bytes do not prove training contamination or inappropriate reuse.",
            "Multiple text or validity digests under one declared version require investigation, not automatic exclusion.",
            "Different retrieval dates alone do not constitute a source validity or version conflict.",
            "Missing plans have unknown source rosters and are not treated as empty catalogs.",
            "A source identity in another retained catalog does not establish that it was retrieved for the missing citation.",
            "Digest commitments and small counts may be sensitive; retain under approved governance.",
        ],
    }


def report(cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
           evaluator_pin, design, design_pin, plans, attempts, lock_receipt, lock_pin):
    locked, data, _, _, arms, _ = retained._replay_stage(
        cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
        evaluator_pin, design, design_pin, plans, attempts, lock_receipt, lock_pin)
    rows, cells, missing = _collect(locked, data)
    return qual.seal(REPORT, {
        "cohort_design_sha256": cohort_pin, "cohort_inventory_sha256": inventory_pin,
        "retained_design_sha256": design_pin, "pre_reference_artifact_lock_sha256": lock_pin,
        **_summary(rows, cells, missing, arms), **_boundary(),
    })


def verify(cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
           evaluator_pin, design, design_pin, plans, attempts, lock_receipt, lock_pin,
           receipt, receipt_pin):
    qual.open_envelope(receipt, REPORT, receipt_pin)
    rebuilt = report(cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
                     evaluator_pin, design, design_pin, plans, attempts, lock_receipt, lock_pin)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt), "source lineage report does not replay")
    return rebuilt


def protected_report(cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
                     evaluator_design, evaluator_pin, policy_design, policy_pin,
                     retained_design, retained_pin, design, design_pin, plans, attempts,
                     lock_receipt, lock_pin):
    _, result, split_units = protected._replay(
        cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
        evaluator_design, evaluator_pin, policy_design, policy_pin, retained_design,
        retained_pin, design, design_pin, plans, attempts, lock_receipt, lock_pin)
    locked, data, _, _, arms, _ = result
    partitions = {key: value["partition"] for key, value in split_units.items()}
    protected_keys = {cohort._key(c) for c in locked["payload"]["cells"]
                      if partitions[c["unit_id"]] in separation.PROTECTED}
    rows, cells, missing = _collect(locked, data, partitions, protected_keys)
    # This stage does not accept reference evidence or the later access
    # attestation audit. It cannot certify the declared separation.
    views = []
    for partition in sorted(separation.PROTECTED):
        included = {key for key in protected_keys if partitions[key[0]] == partition}
        part_rows, part_cells, part_missing = _collect(locked, data, partitions, included)
        views.append({"partition": partition, **_summary(part_rows, part_cells, part_missing, arms)})
    qual.require(sum(v["planned_response_count"] for v in views) == len(cells),
                 "protected lineage partition denominator differs")
    return qual.seal(PROTECTED_REPORT, {
        "cohort_design_sha256": cohort_pin, "cohort_inventory_sha256": inventory_pin,
        "split_design_sha256": split_pin, "protected_retained_design_sha256": design_pin,
        "pre_reference_artifact_lock_sha256": lock_pin,
        "protected_planned_response_count": len(cells),
        "nonprotected_cells_excluded": lock_receipt["payload"]["nonprotected_cells_excluded"],
        "by_partition": views, "cross_protected_partition_overlap": _cross_views(
            rows, separation.PROTECTED, "partition"),
        "cross_protected_partition_shared_version_differences": _cross_version_conflicts(
            rows, separation.PROTECTED, "partition"),
        "qualification_and_external_pooled": False, "separation_attestation_audit_replayed": False,
        "development_catalogs_inspected": False,
        **_boundary(),
    })


def verify_protected(cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
                     evaluator_design, evaluator_pin, policy_design, policy_pin,
                     retained_design, retained_pin, design, design_pin, plans, attempts,
                     lock_receipt, lock_pin, receipt, receipt_pin):
    qual.open_envelope(receipt, PROTECTED_REPORT, receipt_pin)
    rebuilt = protected_report(cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
                               evaluator_design, evaluator_pin, policy_design, policy_pin,
                               retained_design, retained_pin, design, design_pin, plans, attempts,
                               lock_receipt, lock_pin)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt),
                 "protected source lineage report does not replay")
    return rebuilt
