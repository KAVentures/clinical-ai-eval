"""Matched fixed-roster citation qualification research.

Replays the canonical per-response applicability reports. The cohort is
descriptive: repeated variants, source lineages and nonrandom cohorts
are not independent clinical encounters. No statistical inference,
automatic model ranking, or clinical authorization is produced.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual

DESIGN = "citation-qualification-cohort-design/1"
INVENTORY = "citation-qualification-cohort-inventory/1"
REPORT = "citation-qualification-cohort-report/1"
MAX_UNITS = 500
MAX_ARMS = 5
STATES = ("complete_reviewed_support", "adverse_source_evidence",
          "uncited_claim", "coverage_gap", "unresolved", "no_mapped_claims",
          "response_unavailable", "review_not_available")
UNAVAILABLE = frozenset(("response_not_returned", "response_unavailable",
                         "version_unverified", "withdrawn", "review_not_available"))


def _index(rows, fields, key, limit, minimum=0):
    output = {}
    for row in qual.array(rows, limit, minimum):
        qual.fields(row, fields)
        ident = key(row)
        qual.require(ident not in output, "duplicate cohort roster entry")
        output[ident] = row
    return output


def _design(spec):
    qual.fields(spec, ("study_id", "protocol_sha256", "source_policy_sha256",
                       "as_of", "arms", "units", "research_only"))
    qual.require(spec["research_only"] is True, "research-only cohort required")
    qual.token(spec["study_id"])
    qual.digest(spec["protocol_sha256"])
    qual.digest(spec["source_policy_sha256"])
    qual._day(spec["as_of"])
    arms = _index(spec["arms"], ("arm_id", "target_identity_sha256"),
                  lambda r: qual.token(r["arm_id"]), MAX_ARMS, 2)
    for row in arms.values():
        qual.digest(row["target_identity_sha256"])
    qual.require(len({r["target_identity_sha256"] for r in arms.values()}) == len(arms),
                 "cohort arms must name distinct targets")
    units = _index(spec["units"], ("unit_id", "group_id", "input_sha256", "scope"),
                   lambda r: qual.token(r["unit_id"]), MAX_UNITS, 1)
    for row in units.values():
        qual.token(row["group_id"])
        qual.digest(row["input_sha256"])
        scope = row["scope"]
        qual.fields(scope, ("scope_id", "scope_basis_sha256", "axes"))
        qual.token(scope["scope_id"])
        qual.digest(scope["scope_basis_sha256"])
        qual.fields(scope["axes"], qual.AXES)
        for text in scope["axes"].values():
            qual.string(text, 4000)
    # Identical input may be deliberately repeated across variants, but
    # cannot be presented under different group identities.
    groups = {}
    for row in units.values():
        prior = groups.setdefault(row["input_sha256"], row["group_id"])
        qual.require(prior == row["group_id"], "duplicate input split across groups")
    return arms, units


def freeze_design(spec):
    """Freeze roster and matched scope before observing candidate outputs."""
    _design(spec)
    return qual.seal(DESIGN, spec)


def _open_design(design, expected):
    spec = qual.open_envelope(design, DESIGN, expected)
    arms, units = _design(spec)
    return spec, arms, units


def _key(row):
    return qual.token(row["unit_id"]), qual.token(row["arm_id"])


def _inventory(design, expected, rows):
    spec, arms, units = _open_design(design, expected)
    roster = {(unit, arm) for unit in units for arm in arms}
    entries = _index(rows, ("unit_id", "arm_id", "status", "reason",
                           "basis_sha256", "plan_sha256"),
                     _key, MAX_UNITS * MAX_ARMS)
    qual.require(set(entries) == roster, "inventory must preserve every planned arm/unit cell")
    seen_plans = set()
    for entry in entries.values():
        qual.digest(entry["basis_sha256"])
        status = entry["status"]
        if status == "available":
            pin = qual.digest(entry["plan_sha256"])
            qual.require(pin not in seen_plans, "response plan reused across cohort cells")
            seen_plans.add(pin)
            qual.require(entry["reason"] is None, "available cell cannot have unavailable reason")
        else:
            qual.require(status == "unavailable" and entry["reason"] in UNAVAILABLE,
                         "invalid unavailable cell reason")
            qual.require(entry["plan_sha256"] is None, "unavailable cell cannot claim plan")
    return spec, arms, units, entries


def freeze_inventory(design, expected, rows):
    """Bind the complete collection roster without silently deleting failures."""
    _, _, _, entries = _inventory(design, expected, rows)
    return qual.seal(INVENTORY, {
        "design_sha256": expected,
        "cells": [entries[k] for k in sorted(entries)],
    })


def _open_inventory(design, design_pin, inventory, inventory_pin):
    payload = qual.open_envelope(inventory, INVENTORY, inventory_pin)
    qual.fields(payload, ("design_sha256", "cells"))
    qual.require(payload["design_sha256"] == design_pin, "inventory design changed")
    result = _inventory(design, design_pin, payload["cells"])
    rebuilt = freeze_inventory(design, design_pin, payload["cells"])
    qual.require(qual.canonical(rebuilt) == qual.canonical(inventory),
                 "inventory does not replay")
    return result


def _bind(spec, arm, unit, plan, plan_pin):
    scope = qual._plan(plan, plan_pin)["scope"]
    qual.require(scope["target_identity_sha256"] == arm["target_identity_sha256"],
                 "response target identity differs from cohort arm")
    qual.require(scope["protocol_sha256"] == spec["protocol_sha256"],
                 "response protocol differs from cohort protocol")
    qual.require(scope["as_of"] == spec["as_of"], "response source cutoff differs")
    for field in ("scope_id", "scope_basis_sha256", "axes"):
        qual.require(scope[field] == unit["scope"][field], "response scope differs from cohort unit")
    # The input and source-policy pins are operator commitments. This
    # module cannot prove the actual input bytes or external corpus access.
    return scope["response_identity_sha256"]


def _classify(payload):
    if payload["complete_declared_coverage_and_reviewed_support"]:
        return "complete_reviewed_support"
    counts = payload["claim_status_counts"]
    if counts.get("adverse_source_evidence", 0):
        return "adverse_source_evidence"
    if counts.get("uncited", 0):
        return "uncited_claim"
    if not payload["all_declared_segments_reviewed"]:
        return "coverage_gap"
    if not payload["claim_count"]:
        return "no_mapped_claims"
    return "unresolved"


def _cell(unit, arm, status, reason, payload=None):
    out = {"unit_id": unit["unit_id"], "arm_id": arm["arm_id"],
           "group_id": unit["group_id"], "status": status, "unavailable_reason": reason,
           "report_sha256": None, "mapped_claim_count": None,
           "citation_pair_count": None, "claim_status_counts": None,
           "coverage_status_counts": None}
    if payload is not None:
        p = payload["payload"]
        out.update(report_sha256=payload["sha256"],
                   mapped_claim_count=p["claim_count"],
                   citation_pair_count=p["citation_pair_count"],
                   claim_status_counts=p["claim_status_counts"],
                   coverage_status_counts=p["coverage_status_counts"])
    return out


def _summaries(rows, arms, units):
    by_arm = {}
    for arm in arms:
        subset = [row for row in rows if row["arm_id"] == arm]
        counts = Counter(row["status"] for row in subset)
        group_status = {}
        for row in subset:
            group_status.setdefault(row["group_id"], []).append(row["status"])
        complete_groups = sum(all(status == "complete_reviewed_support" for status in states)
                              for states in group_status.values())
        by_arm[arm] = {
            "planned_response_count": len(subset),
            "status_counts": {state: counts[state] for state in STATES},
            "group_count": len(group_status),
            "groups_with_all_planned_responses_complete": complete_groups,
            "mapped_claim_count_on_replayed_responses": sum(
                row["mapped_claim_count"] or 0 for row in subset),
            "citation_pair_count_on_replayed_responses": sum(
                row["citation_pair_count"] or 0 for row in subset),
        }
    mapping = {(r["unit_id"], r["arm_id"]): r for r in rows}
    pairs = []
    order = sorted(arms)
    for i, baseline in enumerate(order):
        for candidate in order[i+1:]:
            counts = Counter((mapping[(u, baseline)]["status"], mapping[(u, candidate)]["status"])
                             for u in units)
            pairs.append({"first_arm": baseline, "second_arm": candidate,
                          "planned_matched_units": len(units),
                          "status_transitions": [{"first": a, "second": b, "count": n}
                                                 for (a, b), n in sorted(counts.items())],
                          "direction_is_not_model_ranking": True})
    return by_arm, pairs


def report(design, design_pin, inventory, inventory_pin, evidence):
    """Replay every supplied child report; no available cell may disappear.

    Evidence is a list of complete child artifacts keyed by arm and unit.
    Missing artifacts for an available plan are visible review gaps, not
    negative observations or fabricated zero-risk cells.
    """
    spec, arms, units, entries = _open_inventory(design, design_pin, inventory, inventory_pin)
    supplied = _index(evidence, ("unit_id", "arm_id", "plan", "submissions",
                                 "report", "report_sha256"),
                      _key, MAX_UNITS * MAX_ARMS)
    qual.require(set(supplied) <= set(entries), "unexpected cohort evidence cell")
    seen_responses = set()
    rows = []
    for key, entry in sorted(entries.items()):
        unit, arm = units[key[0]], arms[key[1]]
        proof = supplied.get(key)
        if entry["status"] != "available":
            qual.require(proof is None, "unavailable cell cannot include response evidence")
            status = ("review_not_available" if entry["reason"] == "review_not_available"
                      else "response_unavailable")
            rows.append(_cell(unit, arm, status, entry["reason"]))
            continue
        if proof is None:
            rows.append(_cell(unit, arm, "review_not_available", "child_artifacts_not_supplied"))
            continue
        identity = _bind(spec, arm, unit, proof["plan"], entry["plan_sha256"])
        qual.require(identity not in seen_responses, "response identity reused across cohort cells")
        seen_responses.add(identity)
        verified = qual.verify(proof["plan"], entry["plan_sha256"], proof["submissions"],
                               proof["report"], proof["report_sha256"])
        rows.append(_cell(unit, arm, _classify(verified["payload"]), None, verified))
    by_arm, pairs = _summaries(rows, arms, units)
    return qual.seal(REPORT, {
        "design_sha256": design_pin, "inventory_sha256": inventory_pin,
        "study_id": spec["study_id"],
        "planned_unit_count": len(units),
        "declared_group_count": len({r["group_id"] for r in units.values()}),
        "planned_cell_count": len(entries),
        "replayed_cell_count": sum(row["report_sha256"] is not None for row in rows),
        "cells": rows, "by_arm": by_arm, "paired_status_transitions": pairs,
        "source_policy_execution_verified": False, "actual_input_verified": False,
        "population_inference": False, "independence_verified": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
        "limitations": [
            "The frozen cohort is descriptive; no population incidence or causal claim is made.",
            "Group identities, input commitments and source policy are declared metadata.",
            "Unreviewed and unavailable responses remain in the planned denominator.",
            "Claim and citation counts on replayed responses are not independent encounters.",
        ],
    })


def verify(design, design_pin, inventory, inventory_pin, evidence, receipt, receipt_pin):
    qual.open_envelope(receipt, REPORT, receipt_pin)
    rebuilt = report(design, design_pin, inventory, inventory_pin, evidence)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt), "cohort report does not replay")
    return rebuilt
