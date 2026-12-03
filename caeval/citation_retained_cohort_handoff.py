"""Consolidated retained-cohort research handoff, with independently pinned replay.

The handoff binds the existing retained cohort, its group routing,
citation integrity and reference-free lineage diagnostics. It does not
create a second clinical scorer or an institutional approval workflow.
Missing components remain explicit, and artifact completeness never
means clinical readiness. All data remains restricted research material.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_applicability_cohort as cohort
from . import citation_evaluator_comparison as ev
from . import citation_evaluator_cohort_retained as retained
from . import citation_protected_retained_cohort as protected
from . import citation_retained_group_routing as routing
from . import citation_retained_group_integrity as integrity
from . import citation_retained_source_lineage as lineage
from . import citation_research_separation as separation

DESIGN = "citation-retained-cohort-handoff-design/1"
REPORT = "citation-retained-cohort-handoff/1"
COMPONENTS = ("group_routing", "group_integrity", "source_lineage")
MODULES = {"group_routing": routing, "group_integrity": integrity, "source_lineage": lineage}
SCOPES = ("matched", "protected")
AUTHORITY = ("clinical_validation", "decision_grade", "deployment_authorized")


def _spec(spec):
    qual.fields(spec, ("handoff_id", "protocol_sha256", "required_components", "research_only"))
    qual.require(spec["research_only"] is True, "research-only cohort handoff required")
    qual.token(spec["handoff_id"])
    qual.digest(spec["protocol_sha256"])
    names = qual.array(spec["required_components"], len(COMPONENTS))
    qual.require(all(isinstance(n, str) and n in COMPONENTS for n in names)
                 and len(set(names)) == len(names), "unknown or duplicate handoff requirement")
    return spec


def _freeze(cohort_pin, design_pin, scope, spec):
    return qual.seal(DESIGN, {
        "cohort_design_sha256": qual.digest(cohort_pin),
        "study_design_sha256": qual.digest(design_pin),
        "scope": scope, "spec": _spec(spec),
    })


def freeze(cohort_design, cohort_pin, evaluator_design, evaluator_pin, design, design_pin, spec):
    retained._open(cohort_design, cohort_pin, evaluator_design, evaluator_pin, design, design_pin)
    return _freeze(cohort_pin, design_pin, "matched", spec)


def freeze_protected(cohort_design, cohort_pin, split, split_pin, evaluator_design, evaluator_pin,
                     policy_design, policy_pin, retained_design, retained_pin, design, design_pin, spec):
    protected._open(cohort_design, cohort_pin, split, split_pin, evaluator_design, evaluator_pin,
                    policy_design, policy_pin, retained_design, retained_pin, design, design_pin)
    return _freeze(cohort_pin, design_pin, "protected", spec)


def _open(handoff_design, handoff_pin, cohort_pin, design_pin, scope):
    p = qual.open_envelope(handoff_design, DESIGN, handoff_pin)
    qual.fields(p, ("cohort_design_sha256", "study_design_sha256", "scope", "spec"))
    qual.require(scope in SCOPES and p["scope"] == scope, "handoff scope differs")
    expected = _freeze(cohort_pin, design_pin, scope, p["spec"])
    qual.require(qual.canonical(expected) == qual.canonical(handoff_design),
                 "cohort handoff design does not replay")
    return p["spec"]


def _proofs(supplements):
    qual.require(isinstance(supplements, dict) and set(supplements) <= set(COMPONENTS),
                 "unknown handoff supplement")
    for name, item in supplements.items():
        qual.fields(item, ("receipt", "receipt_sha256"))
        qual.digest(item["receipt_sha256"])
    return supplements


def _same(actual, expected, message):
    qual.require(qual.canonical(actual) == qual.canonical(expected), message)


def _index(rows, key, label):
    output = {}
    for row in rows:
        ident = key(row)
        qual.require(ident not in output, "duplicate " + label)
        output[ident] = row
    return output


def _named(rows, field):
    return _index(rows, lambda row: qual.token(row[field]), field)


def _cells(rows):
    return _index(rows, cohort._key, "response cell")


def _authority(payload):
    for name in AUTHORITY:
        qual.require(payload[name] is False, "research artifact claims clinical authority")


def _component(name, proof, verifier, args):
    if proof is None:
        return None, {"component": name, "status": "not_supplied", "receipt_sha256": None}
    result = verifier(*args, proof["receipt"], proof["receipt_sha256"])
    _authority(result["payload"])
    return result["payload"], {"component": name, "status": "replayed",
                               "receipt_sha256": result["sha256"]}


def _reference_totals(view):
    states = view["reference_status_counts"]
    qual.fields(states, retained.REFERENCE_STATES)
    qual.require(sum(states.values()) == view["planned_response_count"],
                 "reference status denominator differs")
    known = view["planned_response_count"] - states["task_roster_unknown"]
    qual.require(known == view["known_task_roster_response_count"],
                 "known response denominator differs")
    return states, known


def _reference_binary(metrics):
    return {"adverse": metrics["known_adverse_count"],
            "nonadverse": metrics["known_nonadverse_count"],
            "unknown": metrics["unknown_reference_count"]}


def _routing_check(base, group):
    states, known = _reference_totals(base)
    qual.require(group["planned_response_cell_count"] == base["planned_response_count"] and
                 group["response_cells_with_known_task_roster"] == known,
                 "group routing response denominator differs")
    tasks = base["planned_task_counts_on_known_rosters"]
    domains = group["domains"]
    qual.fields(domains, (*ev.DOMAINS, "combined"))
    policies = _named(base["policy_results_on_known_task_rosters"], "policy_id")
    combined = {ident: Counter() for ident in policies}
    checked = 0
    for domain in ev.DOMAINS:
        view = domains[domain]
        qual.require(view["known_task_count"] == tasks[domain], "group routing task denominator differs")
        rows = _named(view["policy_results"], "policy_id")
        qual.require(set(rows) == set(policies), "group routing policy roster differs")
        for ident, row in rows.items():
            previous = policies[ident]["domains"][domain]
            _same(row["known_task_route_counts"], previous["route_counts"],
                  "group routing policy route counts differ")
            qual.require(sum(row["known_task_route_counts"].values()) == tasks[domain],
                         "group routing policy denominator differs")
            combined[ident].update(row["known_task_route_counts"])
            checked += 1
    view = domains["combined"]
    qual.require(view["known_task_count"] == sum(tasks.values()), "combined domain denominator differs")
    rows = _named(view["policy_results"], "policy_id")
    qual.require(set(rows) == set(policies), "combined policy roster differs")
    for ident, row in rows.items():
        _same(row["known_task_route_counts"], dict(combined[ident]), "combined route counts differ")
        checked += 1
    return checked


def _integrity_check(base, result):
    states, known = _reference_totals(base)
    qual.require(result["planned_response_count"] == base["planned_response_count"],
                 "integrity response denominator differs")
    _same(result["response_reference_status_counts"], states, "integrity reference states differ")
    counts = result["counts_on_known_response_plans"]
    tasks = base["planned_task_counts_on_known_rosters"]
    _same(counts["semantic_evaluator_task_counts"], tasks, "integrity semantic task counts differ")
    qual.require(counts["citation_pair_count"] == sum(counts["citation_source_state_counts"].values())
                 and counts["citation_pair_count"] == tasks["source"] +
                 counts["citation_pairs_excluded_from_semantic_evaluation"],
                 "integrity full citation denominator differs")
    checked = 0
    for model in base["evaluator_results_on_known_task_rosters"]:
        for domain in ev.DOMAINS:
            prior = model["domains"][domain]
            qual.require(prior["planned_task_count"] == tasks[domain], "evaluator task denominator differs")
            _same(_reference_binary(prior), counts["binary_reference_counts"][domain],
                  "integrity binary reference counts differ from evaluator")
            checked += 1
    return checked


def _cell_integrity(base, result):
    a, b = _cells(base), _cells(result)
    qual.require(set(a) == set(b), "integrity response cell roster differs")
    for key, row in a.items():
        other = b[key]
        for field in ("group_id", "response_plan_status", "reference_status", "reference_report_sha256"):
            qual.require(row[field] == other[field], "integrity cell association differs")
        counts = other["plan_counts"]
        _same(row["planned_task_counts"], None if counts is None else counts["semantic_evaluator_task_counts"],
              "integrity cell task counts differ")
    return len(a)


def _cell_lineage(base, result, integ=None):
    a, b = _cells(base), _cells(result)
    qual.require(set(a) == set(b), "lineage response cell roster differs")
    c = None if integ is None else _cells(integ)
    if c is not None:
        qual.require(set(c) == set(a), "integrity and lineage cell rosters differ")
    total = known = pairs = catalog = missing = 0
    for key, row in a.items():
        other = b[key]
        for field in ("group_id", "response_plan_status"):
            qual.require(row[field] == other[field], "lineage cell association differs")
        total += 1
        counts = row["planned_task_counts"]
        if counts is None:
            qual.require(all(other[name] is None for name in (
                "catalog_occurrence_count", "citation_pair_count", "missing_catalog_citation_pair_count",
                "catalog_currency_state_counts", "citation_currency_state_counts")),
                "unknown response has fabricated lineage counts")
            continue
        known += 1
        qual.require(other["citation_currency_state_counts"]["current_declared"] == counts["source"],
                     "lineage current citation count differs from evaluator task count")
        qual.require(other["citation_pair_count"] == sum(other["citation_currency_state_counts"].values()) +
                     other["missing_catalog_citation_pair_count"],
                     "lineage total citation denominator differs")
        qual.require(other["catalog_occurrence_count"] == sum(other["catalog_currency_state_counts"].values()),
                     "lineage catalog denominator differs")
        pairs += other["citation_pair_count"]
        catalog += other["catalog_occurrence_count"]
        missing += other["missing_catalog_citation_pair_count"]
        if c is not None:
            value = c[key]["plan_counts"]
            qual.require(value is not None and value["citation_pair_count"] == other["citation_pair_count"]
                         and value["source_count"] == other["catalog_occurrence_count"]
                         and value["citation_source_state_counts"]["missing"] ==
                         other["missing_catalog_citation_pair_count"],
                         "lineage and integrity citation denominator differs")
            for state in lineage.STATES:
                qual.require(value["citation_source_state_counts"][state] ==
                             other["citation_currency_state_counts"][state],
                             "lineage and integrity source state differs")
    return {"planned_cells": total, "known_cells": known, "citation_pairs": pairs,
            "catalog_occurrences": catalog, "missing_pairs": missing}


def _scope_view(partition, base, group, integ, sources):
    states, known = _reference_totals(base["overall"])
    arms = _named(base["by_arm"], "arm_id")
    group_arms = None if group is None else _named(group["by_target_arm"], "arm_id")
    integrity_arms = None if integ is None else _named(integ["by_target_arm"], "arm_id")
    for rows in (group_arms, integrity_arms):
        if rows is not None:
            qual.require(set(rows) == set(arms), "handoff component arm roster differs")
    if group is not None and integ is not None:
        for ident in arms:
            g, i = group_arms[ident], integrity_arms[ident]
            qual.require(g["planned_declared_group_count"] == i["planned_declared_group_count"]
                         and g["groups_with_complete_response_task_rosters"] ==
                         i["groups_with_complete_response_plan_rosters"]
                         and g["groups_with_no_known_response_task_roster"] ==
                         i["groups_with_no_known_response_plan"],
                         "group routing and integrity group denominators differ")
    arm_views = []
    for ident, row in sorted(arms.items()):
        status, n = _reference_totals(row)
        arm_views.append({
            "arm_id": ident, "planned_response_count": row["planned_response_count"],
            "known_task_roster_response_count": n, "reference_status_counts": status,
            "known_task_counts": row["planned_task_counts_on_known_rosters"],
            "routing_policy_domain_checks": None if group is None else _routing_check(row, group_arms[ident]),
            "integrity_evaluator_domain_checks": None if integ is None else _integrity_check(row, integrity_arms[ident]),
        })
    integ_count = None if integ is None else _cell_integrity(base["children"], integ["cells"])
    lineage_counts = None
    if sources is not None:
        lineage_counts = _cell_lineage(base["children"], sources["cells"], None if integ is None else integ["cells"])
        qual.require(lineage_counts["planned_cells"] == sources["planned_response_count"] ==
                     base["overall"]["planned_response_count"]
                     and lineage_counts["known_cells"] == sources["response_plans_with_known_catalog"] == known
                     and lineage_counts["citation_pairs"] == sources["citation_pairs_on_known_plans"]
                     and lineage_counts["catalog_occurrences"] ==
                     sources["catalog_and_cited_occurrences"]["catalog_occurrence_count"]
                     and lineage_counts["missing_pairs"] == sources["missing_catalog_citation_pair_count"],
                     "lineage aggregate counts differ from replayed cells")
    return {
        "partition": partition, "planned_response_count": base["overall"]["planned_response_count"],
        "known_task_roster_response_count": known, "reference_status_counts": states,
        "known_task_counts": base["overall"]["planned_task_counts_on_known_rosters"],
        "by_arm": arm_views, "integrity_cell_checks": integ_count, "lineage_cell_counts": lineage_counts,
        "cross_component_group_denominators_checked": group is not None and integ is not None,
        "cross_component_citation_denominators_checked": integ is not None and sources is not None,
    }


def _partitions(payload):
    rows = _named(payload["by_partition"], "partition")
    qual.require(set(rows) == set(separation.PROTECTED), "handoff protected partition roster differs")
    return rows


def _assemble(scope, spec, handoff_pin, base, records, components):
    p = base["payload"]
    _authority(p)
    g, i, s = (components[name] for name in COMPONENTS)
    if scope == "protected":
        originals = _partitions(p)
        projected = [None if value is None else _partitions(value) for value in (g, i, s)]
        views = [_scope_view(part, row, *(None if x is None else x[part] for x in projected))
                 for part, row in sorted(originals.items())]
        for value in (g, i):
            if value is not None:
                qual.require(value["declared_split_metadata_checks_clear"] ==
                             p["declared_split_metadata_checks_clear"] and
                             value["diagnostic_only_due_to_detected_or_unknown_split_metadata"] ==
                             p["diagnostic_only_due_to_detected_or_unknown_split_metadata"],
                             "protected handoff separation status differs")
        for value in (g, i, s):
            if value is not None:
                _same(value["nonprotected_cells_excluded"], p["nonprotected_cells_excluded"],
                      "protected handoff excluded roster differs")
        qual.require(sum(v["planned_response_count"] for v in views) == p["protected_planned_cell_count"],
                     "protected handoff response denominator differs")
        clear = p["declared_split_metadata_checks_clear"]
        excluded = p["nonprotected_cells_excluded"]
        sep_pin = p["separation_report_sha256"]
    else:
        views = [_scope_view(None, p, g, i, s)]
        clear = excluded = sep_pin = None
    required = set(spec["required_components"])
    missing = sorted(required - {r["component"] for r in records if r["status"] == "replayed"})
    return qual.seal(REPORT, {
        "scope": scope, "handoff_design_sha256": handoff_pin,
        "cohort_design_sha256": p["cohort_design_sha256"],
        "cohort_inventory_sha256": p["cohort_inventory_sha256"],
        "pre_reference_artifact_lock_sha256": p["pre_reference_artifact_lock_sha256"],
        "base_report_sha256": base["sha256"], "components": records,
        "missing_required_components": missing, "all_required_components_replayed": not missing,
        "all_supported_components_replayed": all(r["status"] == "replayed" for r in records),
        "declared_split_metadata_checks_clear": clear, "nonprotected_cells_excluded": excluded,
        "separation_report_sha256": sep_pin, "views": views,
        "qualification_and_external_pooled": False, "target_arms_pooled": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
        "actual_provider_execution_verified": False, "prospective_registration_verified": False,
        "classification": "restricted_research_metadata",
        "limitations": [
            "Each supplied component is independently replayed against original pinned artifacts.",
            "Required component completeness does not establish favorable labels or complete references.",
            "Missing diagnostic components are not zero defects; unchecked comparisons remain null.",
            "Declared separation metadata does not prove actual independence or chronology.",
            "This restricted handoff does not authorize clinical use, release, or deployment.",
        ],
    })


def _report(scope, spec, handoff_pin, lock_args, reference_args, base, supplements):
    values, records = {}, []
    for name in COMPONENTS:
        module = MODULES[name]
        verifier = module.verify_protected if scope == "protected" else module.verify
        args = lock_args if name == "source_lineage" else (*reference_args, base, base["sha256"])
        values[name], record = _component(name, supplements.get(name), verifier, args)
        records.append(dict(record, required=name in spec["required_components"]))
    return _assemble(scope, spec, handoff_pin, base, records, values)


def report(cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
           evaluator_pin, design, design_pin, plans, attempts, lock_receipt, lock_pin,
           evidence, base_report, base_pin, handoff_design, handoff_pin, supplements):
    spec = _open(handoff_design, handoff_pin, cohort_pin, design_pin, "matched")
    supplements = _proofs(supplements)
    lock_args = (cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
                 evaluator_pin, design, design_pin, plans, attempts, lock_receipt, lock_pin)
    refs = (*lock_args, evidence)
    base = retained.verify(*refs, base_report, base_pin)
    return _report("matched", spec, handoff_pin, lock_args, refs, base, supplements)


def protected_report(cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
                     evaluator_design, evaluator_pin, policy_design, policy_pin,
                     retained_design, retained_pin, design, design_pin, plans, attempts,
                     lock_receipt, lock_pin, evidence, access, attestations, as_of,
                     separation_receipt, separation_pin, base_report, base_pin,
                     handoff_design, handoff_pin, supplements):
    spec = _open(handoff_design, handoff_pin, cohort_pin, design_pin, "protected")
    supplements = _proofs(supplements)
    lock_args = (cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
                 evaluator_design, evaluator_pin, policy_design, policy_pin, retained_design,
                 retained_pin, design, design_pin, plans, attempts, lock_receipt, lock_pin)
    refs = (*lock_args, evidence, access, attestations, as_of, separation_receipt, separation_pin)
    base = protected.verify(*refs, base_report, base_pin)
    return _report("protected", spec, handoff_pin, lock_args, refs, base, supplements)


def verify(*args, receipt, receipt_pin):
    qual.open_envelope(receipt, REPORT, receipt_pin)
    rebuilt = report(*args)
    _same(rebuilt, receipt, "cohort handoff does not replay")
    return rebuilt


def verify_protected(*args, receipt, receipt_pin):
    qual.open_envelope(receipt, REPORT, receipt_pin)
    rebuilt = protected_report(*args)
    _same(rebuilt, receipt, "protected cohort handoff does not replay")
    return rebuilt
