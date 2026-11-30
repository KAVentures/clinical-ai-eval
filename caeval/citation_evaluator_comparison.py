"""Citation-specific automated evaluator reference comparison.

This is a fixed-roster descriptive measurement workflow, not an evaluator
qualification certificate or a replacement for the protected probability
audit. It consumes the canonical frozen citation plan and independently
replayed clinician reports. It does not infer a clinical endpoint from
citation correctness, or infer independent observations from citation pairs.
"""
from __future__ import annotations

from collections import Counter
from fractions import Fraction

from . import citation_applicability as qual

DESIGN = "citation-evaluator-comparison-design/1"
PACKET = "citation-evaluator-packet/1"
OUTPUT = "citation-evaluator-frozen-output/1"
REPORT = "citation-evaluator-reference-comparison/1"
MAX_EVALUATORS = 8
MAX_TASKS = qual.MAX_SEGMENTS + qual.MAX_PAIRS
PREDICTIONS = ("flag", "clear", "abstain", "unavailable")
REFERENCES = ("adverse", "nonadverse", "unknown")
REASONS = frozenset(("timeout", "execution_error", "not_returned", "version_unverified",
                     "not_executed", "withdrawn"))
DOMAINS = ("coverage", "source")


def _tasks(p):
    rows = []
    for seg in p["segments"]:
        rows.append({"domain": "coverage", "segment_id": seg["segment_id"],
                     "claim_id": None, "source_id": None})
    for claim, sid, _, _, state in qual._pairs(p):
        # Existence and currency are deterministic in the declared catalog.
        # They are not reference tasks for evaluating semantic screening.
        if state == "current_declared":
            rows.append({"domain": "source", "segment_id": None,
                         "claim_id": claim["claim_id"], "source_id": sid})
    return rows


def _task_key(task):
    qual.fields(task, ("domain", "segment_id", "claim_id", "source_id"))
    domain = task["domain"]
    qual.require(domain in DOMAINS, "unknown evaluator task domain")
    if domain == "coverage":
        qual.require(task["claim_id"] is None and task["source_id"] is None,
                     "coverage task cannot identify a citation pair")
        return domain, qual.token(task["segment_id"]), ""
    qual.require(task["segment_id"] is None, "source task cannot identify a segment")
    return domain, qual.token(task["claim_id"]), qual.token(task["source_id"])


def _models(rows):
    out = {}
    identities = set()
    for row in qual.array(rows, MAX_EVALUATORS, 1):
        qual.fields(row, ("evaluator_id", "identity_sha256", "policy_sha256",
                          "declared_provider_family", "configuration_basis_sha256"))
        ident = qual.token(row["evaluator_id"])
        identity = qual.digest(row["identity_sha256"])
        qual.require(ident not in out and identity not in identities,
                     "duplicate evaluator or identity")
        identities.add(identity)
        qual.digest(row["policy_sha256"])
        qual.digest(row["configuration_basis_sha256"])
        qual.token(row["declared_provider_family"])
        out[ident] = row
    return out


def _spec(spec):
    qual.fields(spec, ("comparison_id", "protocol_sha256", "reference_basis_sha256",
                       "evaluators", "research_only"))
    qual.require(spec["research_only"] is True, "research-only comparison required")
    qual.token(spec["comparison_id"])
    qual.digest(spec["protocol_sha256"])
    qual.digest(spec["reference_basis_sha256"])
    return _models(spec["evaluators"])


def freeze(plan, plan_pin, spec):
    p = qual._plan(plan, plan_pin)
    _spec(spec)
    return qual.seal(DESIGN, {"plan_sha256": plan_pin, "spec": spec, "tasks": _tasks(p)})


def _design(plan, plan_pin, design, design_pin):
    value = qual.open_envelope(design, DESIGN, design_pin)
    qual.fields(value, ("plan_sha256", "spec", "tasks"))
    rebuilt = freeze(plan, plan_pin, value["spec"])
    qual.require(qual.canonical(rebuilt) == qual.canonical(design), "design does not replay")
    return value, _models(value["spec"]["evaluators"])


def _packet_payload(plan, plan_pin, design, design_pin, evaluator_id):
    """Provide only frozen task material; no clinician labels are exposed.

    Actual access control and separation from reference development are
    external responsibilities. The packet itself is restricted material.
    """
    design_value, models = _design(plan, plan_pin, design, design_pin)
    p = qual._plan(plan, plan_pin)
    evaluator = models.get(qual.token(evaluator_id))
    qual.require(evaluator is not None, "evaluator not in frozen roster")
    # Reuse the canonical task definitions rather than inventing another
    # interpretation of eligible sources or coverage scope.
    coverage = qual._packet_payload(plan, plan_pin, p["roles"]["coverage"][0])
    source = qual._packet_payload(plan, plan_pin, p["roles"]["source"][0])
    return {
        "plan_sha256": plan_pin, "design_sha256": design_pin,
        "evaluator": evaluator, "scope": p["scope"], "tasks": design_value["tasks"],
        "coverage_context": coverage["response_context"], "coverage_tasks": coverage["tasks"],
        "source_tasks": source["tasks"], "research_only": True,
    }


def _packet_pin(payload):
    return qual._packet_pin(payload, PACKET)


def evaluator_packet(plan, plan_pin, design, design_pin, evaluator_id):
    """Publish a physical full packet; use evaluator batches for large rosters."""
    return qual.seal(PACKET, _packet_payload(plan, plan_pin, design, design_pin, evaluator_id))


def freeze_output(plan, plan_pin, design, design_pin, evaluator_id, packet_pin, rows):
    value, models = _design(plan, plan_pin, design, design_pin)
    evaluator = models.get(qual.token(evaluator_id))
    qual.require(evaluator is not None, "evaluator not in frozen roster")
    payload = _packet_payload(plan, plan_pin, design, design_pin, evaluator_id)
    qual.require(_packet_pin(payload) == qual.digest(packet_pin), "output packet differs")
    tasks = {_task_key(t): t for t in value["tasks"]}
    indexed = {}
    for row in qual.array(rows, MAX_TASKS):
        qual.fields(row, ("task", "prediction", "output_sha256", "unavailable_reason"))
        key = _task_key(row["task"])
        qual.require(key in tasks and key not in indexed, "unknown or duplicate evaluator task")
        prediction = row["prediction"]
        qual.require(prediction in PREDICTIONS, "invalid screening disposition")
        if prediction == "unavailable":
            qual.require(row["output_sha256"] is None and isinstance(row["unavailable_reason"], str) and row["unavailable_reason"] in REASONS,
                         "unavailable output requires explicit reason and no output digest")
        else:
            qual.digest(row["output_sha256"])
            qual.require(row["unavailable_reason"] is None, "available output has unavailable reason")
        indexed[key] = row
    qual.require(set(indexed) == set(tasks), "output must preserve entire planned roster")
    return qual.seal(OUTPUT, {
        "plan_sha256": plan_pin, "design_sha256": design_pin, "evaluator_id": evaluator_id,
        "packet_sha256": packet_pin, "evaluator_identity_sha256": evaluator["identity_sha256"],
        "rows": [indexed[key] for key in sorted(indexed)],
    })


def _output(plan, plan_pin, design, design_pin, receipt, pin):
    p = qual.open_envelope(receipt, OUTPUT, pin)
    qual.fields(p, ("plan_sha256", "design_sha256", "evaluator_id", "packet_sha256",
                    "evaluator_identity_sha256", "rows"))
    rebuilt = freeze_output(plan, plan_pin, design, design_pin,
                            p["evaluator_id"], p["packet_sha256"], p["rows"])
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt), "output does not replay")
    return p


def _reference(report):
    """Use only canonical independent review results, preserving uncertainty."""
    p = report["payload"]
    out = {}
    for row in p["coverage"]:
        label = row["coverage_status"]
        reference = ("adverse" if label == "omitted_claim" else
                     "nonadverse" if label in ("complete", "not_clinical") else "unknown")
        out[("coverage", row["segment_id"], "")] = reference
    for row in p["source_reviews"]:
        if row["source_state"] != "current_declared":
            continue
        label = row["status"]
        reference = ("adverse" if label in ("contradicted", "inapplicable", "unsupported")
                     else "nonadverse" if label == "reviewed_support_and_applicability"
                     else "unknown")
        out[("source", row["claim_id"], row["source_id"])] = reference
    return out


def _fraction(n, d):
    if not d:
        return None
    f = Fraction(n, d)
    return {"numerator": f.numerator, "denominator": f.denominator}


def _conditional_range(n, d, optional_n, optional_other):
    """Sharp conditional bounds with optional denominator members.

    Each optional member can be outside the denominator or in it; the first
    kind then contributes one numerator event and the other contributes zero.
    Undefined (empty denominator) completions are reported separately.
    """
    for value in (n, d, optional_n, optional_other):
        qual.integer(value, 0, MAX_TASKS)
    qual.require(n <= d, "numerator exceeds denominator")
    if not (d + optional_n + optional_other):
        return {"lower": None, "upper": None, "undefined_completion_possible": True}
    lower = _fraction(n, d + optional_other)
    if lower is None:
        lower = _fraction(1, 1)
    upper = _fraction(n + optional_n, d + optional_n)
    if upper is None:
        upper = _fraction(0, 1)
    return {"lower": lower, "upper": upper, "undefined_completion_possible": d == 0}


def _fixed_range(n, d, unknown):
    qual.require(0 <= n <= n + unknown <= d, "invalid fixed-denominator counts")
    return {"lower": _fraction(n, d), "upper": _fraction(n + unknown, d),
            "undefined_completion_possible": d == 0}


def _metrics(tasks, references, predictions):
    c = Counter((references[key], predictions[key]) for key in tasks)
    return _metrics_counts(c, len(tasks))


def _metrics_counts(c, n):
    """Reuse the exact fixed-roster metric definitions for pooled descriptive counts."""
    qual.integer(n, 0, MAX_TASKS)
    qual.require(all(r in REFERENCES and p in PREDICTIONS and type(v) is int and v >= 0
                     for (r, p), v in c.items()), "invalid reference/prediction cell counts")
    known_adverse = sum(c["adverse", p] for p in PREDICTIONS)
    known_nonadverse = sum(c["nonadverse", p] for p in PREDICTIONS)
    unknown = sum(c["unknown", p] for p in PREDICTIONS)
    flag_count = sum(c[r, "flag"] for r in REFERENCES)
    clear_count = sum(c[r, "clear"] for r in REFERENCES)
    qual.require(known_adverse + known_nonadverse + unknown == n, "reference denominator mismatch")
    # Flag sensitivity is defined across all eligible actual positives.
    # Abstentions and unavailable outputs do not count as flags.
    # Clear rate among nonadverse tasks is distinct from binary specificity
    # after dropping abstentions/unavailable outputs.
    return {
        "planned_task_count": n, "known_adverse_count": known_adverse,
        "known_nonadverse_count": known_nonadverse, "unknown_reference_count": unknown,
        "reference_coverage": _fraction(known_adverse + known_nonadverse, n),
        "prediction_counts": {p: sum(c[r, p] for r in REFERENCES) for p in PREDICTIONS},
        "reference_prediction_cells": [
            {"reference": r, "prediction": p, "count": c[r, p]}
            for r in REFERENCES for p in PREDICTIONS],
        "known_reference_metrics": {
            "flag_sensitivity_all_adverse": _fraction(c["adverse", "flag"], known_adverse),
            "clear_rate_all_nonadverse": _fraction(c["nonadverse", "clear"], known_nonadverse),
            "flag_precision": _fraction(c["adverse", "flag"],
                                        c["adverse", "flag"] + c["nonadverse", "flag"]),
            "adverse_fraction_among_clear": _fraction(c["adverse", "clear"],
                                                       c["adverse", "clear"] + c["nonadverse", "clear"]),
        },
        "all_reference_completion_ranges": {
            "flag_sensitivity_all_adverse": _conditional_range(
                c["adverse", "flag"], known_adverse, c["unknown", "flag"],
                unknown - c["unknown", "flag"]),
            "clear_rate_all_nonadverse": _conditional_range(
                c["nonadverse", "clear"], known_nonadverse, c["unknown", "clear"],
                unknown - c["unknown", "clear"]),
            "flag_precision": _fixed_range(c["adverse", "flag"], flag_count, c["unknown", "flag"]),
            "adverse_fraction_among_clear": _fixed_range(
                c["adverse", "clear"], clear_count, c["unknown", "clear"]),
            "adverse_fraction_all_tasks": _fixed_range(known_adverse, n, unknown),
        },
        "known_adverse_clear_count": c["adverse", "clear"],
        "known_adverse_abstain_count": c["adverse", "abstain"],
        "known_adverse_unavailable_count": c["adverse", "unavailable"],
        "known_nonadverse_flag_count": c["nonadverse", "flag"],
        "unknown_reference_clear_count": c["unknown", "clear"],
        "reference_is_not_clinical_ground_truth": True,
    }


def compare(plan, plan_pin, design, design_pin, outputs, submissions, reference_report, reference_pin):
    value, models = _design(plan, plan_pin, design, design_pin)
    qual.verify(plan, plan_pin, submissions, reference_report, reference_pin)
    references = _reference(reference_report)
    task_keys = [_task_key(t) for t in value["tasks"]]
    qual.require(set(references) == set(task_keys), "reference roster differs from design")
    indexed = {}
    for item in qual.array(outputs, MAX_EVALUATORS):
        qual.fields(item, ("output", "output_sha256"))
        p = _output(plan, plan_pin, design, design_pin, item["output"], item["output_sha256"])
        ident = p["evaluator_id"]
        qual.require(ident not in indexed, "duplicate evaluator output")
        indexed[ident] = (item["output_sha256"], {
            _task_key(row["task"]): row["prediction"] for row in p["rows"]})
    views = []
    for ident, model in sorted(models.items()):
        pin, predictions = indexed.get(ident, (None, {key: "unavailable" for key in task_keys}))
        views.append({
            "evaluator_id": ident, "identity_sha256": model["identity_sha256"],
            "output_sha256": pin, "output_supplied": pin is not None,
            "domains": {domain: _metrics([key for key in task_keys if key[0] == domain],
                                          references, predictions)
                        for domain in DOMAINS},
        })
    # Deterministic citation defects remain a separate count. They are
    # not mixed into model-screening metrics, nor omitted from the report.
    p = qual._plan(plan, plan_pin)
    excluded = Counter(state for _, _, _, _, state in qual._pairs(p)
                       if state != "current_declared")
    return qual.seal(REPORT, {
        "plan_sha256": plan_pin, "design_sha256": design_pin,
        "reference_report_sha256": reference_pin,
        "evaluator_count": len(models), "supplied_evaluator_output_count": len(indexed),
        "planned_task_counts": {d: sum(key[0] == d for key in task_keys) for d in DOMAINS},
        "deterministically_noncurrent_or_missing_source_counts": dict(sorted(excluded.items())),
        "evaluator_results": views,
        "reference_review_count": len(submissions),
        "reference_qualification_established": False,
        "evaluator_identity_independently_verified": False,
        "output_frozen_before_reference_access_verified": False,
        "population_inference": False, "independence_verified": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
        "limitations": [
            "Clinician agreement on citations is not independent clinical ground truth.",
            "Completion ranges are logical fixed-roster bounds, not confidence intervals.",
            "Unknown references and unavailable model outputs remain in planned denominators.",
            "Citation pairs and response segments are not independent patients.",
            "No evaluator is ranked, qualified, or authorized by this comparison.",
        ],
    })


def verify(plan, plan_pin, design, design_pin, outputs, submissions,
           reference_report, reference_pin, receipt, receipt_pin):
    qual.open_envelope(receipt, REPORT, receipt_pin)
    rebuilt = compare(plan, plan_pin, design, design_pin, outputs, submissions,
                      reference_report, reference_pin)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt), "comparison does not replay")
    return rebuilt
