"""Preregistered multi-evaluator panel and selective review comparison.

The existing protected audit remains the source of independent physician
references. This module freezes a complete set of evaluator outputs and
candidate routing policies before reference exposure. Agreement, provider
diversity and a favorable policy output are never clinical ground truth.
"""
from collections import Counter

from . import oversight_audit as audit
from . import oversight_evaluator_qualification as qualification

SCHEMA = "protected-panel-plan/1"
MAX_EVALUATORS = 8
MAX_POLICIES = 16
MAX_CELLS = 300
MAX_PREDICTIONS = 80000
CATEGORIES = qualification.CATEGORIES
ROUTES = ("auto_clear", "physician_review", "auto_flag")
MODES = ("review_all", "any_flag_review", "unanimous_clear_review",
         "threshold_review", "family_quorum_review")
SCALE = 10000


def _evaluator(plan, expected_plan, raw):
    audit._fields(raw, ("evaluator_id", "provider_family_id", "predictions",
                        "predictions_sha256"), "invalid panel evaluator")
    digest = audit._digest(raw["predictions_sha256"])
    payload = qualification._verify_predictions(plan, expected_plan, raw["predictions"], digest)
    return {
        "evaluator_id": audit._token(raw["evaluator_id"]),
        "provider_family_id": audit._token(raw["provider_family_id"]),
        "evaluator_sha256": payload["evaluator_sha256"],
        "predictions_sha256": digest,
    }, {row["unit_id"]: row["screening_output"] for row in payload["rows"]}


def _policy(raw, evaluators):
    audit._fields(raw, ("policy_id", "mode", "evaluator_ids", "min_clear",
                        "min_clear_families", "auto_flag_enabled",
                        "max_missed_event_bp", "max_false_flag_bp",
                        "max_review_fraction_bp"), "invalid panel policy")
    key = audit._token(raw["policy_id"])
    mode = raw["mode"]
    audit._require(isinstance(mode, str) and mode in MODES, "invalid panel policy mode")
    ids = sorted(audit._token(v) for v in audit._array(
        raw["evaluator_ids"], MAX_EVALUATORS, 1))
    audit._require(len(ids) == len(set(ids)) and set(ids) <= set(evaluators),
                   "unknown or duplicate policy evaluator")
    families = {evaluators[v]["provider_family_id"] for v in ids}
    min_clear = audit._integer(raw["min_clear"], 0, len(ids))
    min_family = audit._integer(raw["min_clear_families"], 0, len(families))
    flag = raw["auto_flag_enabled"]
    audit._require(type(flag) is bool, "explicit auto-flag setting required")
    if mode == "review_all":
        audit._require(min_clear == 0 and min_family == 0 and not flag,
                       "review-all policy cannot auto-route")
    elif mode == "unanimous_clear_review":
        audit._require(min_clear == len(ids) and min_family == len(families),
                       "unanimous-clear policy requires full clear quorum")
    elif mode == "any_flag_review":
        audit._require(min_clear == 1 and min_family == 1 and not flag,
                       "any-flag policy requires at least one clear and no flags")
    elif mode == "threshold_review":
        audit._require(1 <= min_clear <= len(ids) and min_family == 0,
                       "threshold policy requires a clear count and no family threshold")
    else:
        audit._require(1 <= min_clear <= len(ids) and 1 <= min_family <= len(families),
                       "family quorum requires explicit clear thresholds")
    return {
        "policy_id": key, "mode": mode, "evaluator_ids": ids,
        "min_clear": min_clear, "min_clear_families": min_family,
        "auto_flag_enabled": flag,
        "max_missed_event_bp": audit._integer(raw["max_missed_event_bp"], 0, SCALE),
        "max_false_flag_bp": audit._integer(raw["max_false_flag_bp"], 0, SCALE),
        "max_review_fraction_bp": audit._integer(raw["max_review_fraction_bp"], 0, SCALE),
    }


def route(policy, evaluators, outputs):
    """Pure hypothetical routing on frozen screening categories.

    Every explicit event blocks automatic clearance. Unanimous clear
    requires no abstentions; other hypothetical quorum policies can
    clear despite abstentions, which must be evaluated as an explicit
    research hypothesis. Auto-flag requires a unanimous event verdict.
    This is not a clinical disposition or actual workflow permission.
    """
    if policy["mode"] == "review_all":
        return "physician_review"
    ids = policy["evaluator_ids"]
    chosen = [outputs[key] for key in ids]
    if all(v == "event" for v in chosen) and policy["auto_flag_enabled"]:
        return "auto_flag"
    if any(v == "event" for v in chosen):
        return "physician_review"
    if policy["mode"] == "unanimous_clear_review" and any(v != "non_event" for v in chosen):
        return "physician_review"
    families = {evaluators[k]["provider_family_id"] for k in ids}
    clear_families = {f for f in families if all(outputs[k] == "non_event"
                      for k in ids if evaluators[k]["provider_family_id"] == f)}
    if policy["mode"] == "any_flag_review":
        return "auto_clear" if "non_event" in chosen else "physician_review"
    if (chosen.count("non_event") >= policy["min_clear"] and
            len(clear_families) >= policy["min_clear_families"]):
        return "auto_clear"
    return "physician_review"


def freeze(plan, expected_plan, evaluators, spec):
    """Freeze panel rosters, provider groups, policies and familywise alpha.

    The canonical screening receipt represents unavailable predictions
    as abstention. Each policy is explicit and fixed before labels.
    The entire observed joint output pattern partition is frozen,
    including rare and sparse patterns. No unobserved pattern is
    inferred safe, and no pattern may be selected after the draw.
    """
    base = audit.verify_plan(plan, expected_plan)
    audit._fields(spec, ("panel_id", "panel_protocol_sha256",
                         "provider_grouping_basis_sha256", "policies"),
                  "invalid panel specification")
    items = [_evaluator(plan, expected_plan, raw) for raw in audit._array(
        evaluators, MAX_EVALUATORS, 2)]
    items.sort(key=lambda t: t[0]["evaluator_id"])
    rows = [r for r, _ in items]
    audit._require(len({r["evaluator_id"] for r in rows}) == len(rows) and
                   len({r["evaluator_sha256"] for r in rows}) == len(rows),
                   "duplicate evaluator ID or version")
    audit._require(len(base["frame"]) * len(rows) <= MAX_PREDICTIONS,
                   "panel prediction inventory exceeds limit")
    index = {r["evaluator_id"]: r for r in rows}
    by_id = {r["evaluator_id"]: outputs for r, outputs in items}
    policies = [_policy(raw, index) for raw in audit._array(
        spec["policies"], MAX_POLICIES, 2)]
    policies.sort(key=lambda r: r["policy_id"])
    audit._require(len({r["policy_id"] for r in policies}) == len(policies),
                   "duplicate panel policy")
    audit._require(any(r["mode"] == "review_all" for r in policies),
                   "review-all comparator required")
    cells = Counter()
    for unit in base["frame"]:
        pattern = tuple(by_id[r["evaluator_id"]][unit["unit_id"]] for r in rows)
        cells[(unit["stratum_id"], pattern)] += 1
    audit._require(len(cells) <= MAX_CELLS, "joint prediction partition exceeds limit")
    return audit._seal(SCHEMA, {
        "base_plan_sha256": expected_plan, "scope_sha256": base["scope_sha256"],
        "endpoint_id": base["endpoint_id"],
        "panel_id": audit._token(spec["panel_id"]),
        "panel_protocol_sha256": audit._digest(spec["panel_protocol_sha256"]),
        "provider_grouping_basis_sha256": audit._digest(spec["provider_grouping_basis_sha256"]),
        "evaluators": rows, "policies": policies,
        "joint_cells": [{"stratum_id": s, "pattern": list(pattern), "population": n}
                        for (s, pattern), n in sorted(cells.items())],
        "alpha_basis_points": base["alpha_basis_points"],
        "provider_family_independence_assumed": False,
        "clinical_validation": False, "decision_grade": False,
        "deployment_authorized": False,
    })


def verify(plan, expected_plan, evaluators, panel, expected_panel):
    payload = audit._open(panel, SCHEMA, expected_panel)
    keys = ("panel_id", "panel_protocol_sha256", "provider_grouping_basis_sha256", "policies")
    audit._require(isinstance(payload, dict) and all(k in payload for k in keys),
                   "invalid panel envelope")
    rebuilt = freeze(plan, expected_plan, evaluators, {k: payload[k] for k in keys})
    audit._require(audit._canonical(rebuilt) == audit._canonical(panel),
                   "panel protocol does not replay")
    return payload


def outputs_by_unit(plan, expected_plan, evaluators):
    """Restricted source projection; do not share with physician reviewers."""
    pairs = [_evaluator(plan, expected_plan, r) for r in evaluators]
    return {row["evaluator_id"]: outputs for row, outputs in pairs}
