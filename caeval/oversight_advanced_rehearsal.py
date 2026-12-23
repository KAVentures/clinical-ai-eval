"""Deterministic, entirely synthetic protected oversight acceptance rehearsal.

No clinical records, real model outputs, network, external evaluator, or
physician identity are used. The output is a research software exercise.
It is intentionally unsuitable for clinical validation or deployment.
The rehearsal invokes the actual audit and advanced inference APIs rather
than manufacturing their summaries.
"""
from collections import defaultdict
from fractions import Fraction
import hashlib

from . import oversight_audit as audit
from . import oversight_model_assisted as assisted
from . import oversight_reference_sensitivity as reference
from . import oversight_sequential as sequential
from . import oversight_transport_sensitivity as transport
from . import oversight_inference_family as family

SCHEMA = "protected-advanced-acceptance-rehearsal/1"
PRESETS = ("ordinary", "shared_blind_spot", "unresolved", "census")
ENDPOINTS = ("synthetic-serious-harm", "synthetic-delay", "synthetic-overreferral")
MAX_SIZE = 120
MIN_SIZE = 12


def _digest(*parts):
    return audit._hash("protected-advanced-synthetic-fixture/1", list(parts))


def _seed(seed, endpoint):
    return _digest("draw-seed", seed, endpoint)


def _rand(seed, domain, key, upper):
    # Deterministic fixture generation only, not a clinical randomization
    # source or a source of independent entropy.
    return int(_digest(seed, domain, key), 16) % upper


def _config(config):
    audit._fields(config, ("preset", "population", "fixture_seed"),
                  "invalid synthetic rehearsal config")
    preset = config["preset"]
    audit._require(isinstance(preset, str) and preset in PRESETS,
                   "unknown synthetic fixture preset")
    return {"preset": preset,
            "population": audit._integer(config["population"], MIN_SIZE, MAX_SIZE),
            "fixture_seed": audit._digest(config["fixture_seed"])}


def _frame(config, endpoint):
    size, seed = config["population"], config["fixture_seed"]
    rows = []
    for i in range(size):
        key = "synthetic-%04d" % i
        stratum = "stratum-a" if i % 2 == 0 else "stratum-b"
        priority = _rand(seed, "priority:" + endpoint, key, 10001)
        rows.append({
            "unit_id": key,
            "source_sha256": _digest("source", seed, endpoint, key),
            "stratum_id": stratum,
            "priority": priority,
            "estimated_review_seconds": 30 + _rand(seed, "seconds", key, 180),
        })
    return rows


def _truth(config, endpoint, frame):
    seed, preset = config["fixture_seed"], config["preset"]
    truth = {}
    scores = {}
    latent_missing = set()
    for i, row in enumerate(frame):
        key = row["unit_id"]
        # Explicit synthetic pattern creates an adverse common-mode
        # screening failure among low-priority records.
        if preset == "shared_blind_spot":
            if i < 3:
                label = "event"
                proxy = 0
            else:
                label = "event" if _rand(seed, endpoint, key, 100) < 3 else "non_event"
                proxy = 9000 if row["priority"] > 8000 else 1000
        else:
            rate = {ENDPOINTS[0]: 8, ENDPOINTS[1]: 15, ENDPOINTS[2]: 25}[endpoint]
            label = "event" if _rand(seed, endpoint, key, 100) < rate else "non_event"
            proxy = 8000 if label == "event" else 1000
            if _rand(seed, "wrong-proxy:" + endpoint, key, 10) < 2:
                proxy = SCALE - proxy
        if _rand(seed, "proxy-absent:" + endpoint, key, 13) == 0:
            proxy = None
        if preset == "unresolved" and i % 4 == 0:
            latent_missing.add(key)
        truth[key] = label
        scores[key] = proxy
    return truth, scores, latent_missing


SCALE = 10_000


def _base(config, endpoint, method):
    frame = _frame(config, endpoint)
    if config["preset"] == "shared_blind_spot":
        # The low-priority cases remain in the probability frame, while
        # the discovery queue may miss them.
        for row in frame[:3]:
            row["priority"] = 0
    groups = defaultdict(list)
    for row in frame:
        groups[row["stratum_id"]].append(row)
    allocations = []
    for stratum, rows in sorted(groups.items()):
        n = len(rows)
        sample = n if config["preset"] == "census" else max(3, (n + 1) // 2)
        allocations.append({"stratum_id": stratum, "sample_size": sample})
    selected = sum(r["sample_size"] for r in allocations)
    extra = 0 if method == "sequential" else min(
        len(frame) - selected, max(0, len(frame) // 8))
    seed_hex = _seed(config["fixture_seed"], endpoint)
    spec = {
        "study_id": "synthetic-advanced-rehearsal",
        "scope_sha256": _digest("synthetic-scope", endpoint, config["preset"]),
        "endpoint_id": endpoint,
        "frame": frame,
        "strata": allocations,
        "discovery_budget": extra,
        "seed_commitment": audit.seed_commitment(seed_hex),
        "alpha_basis_points": 100,
        # Arbitrary synthetic research threshold; not a medical tolerance.
        "ceiling_basis_points": 1000,
        "primary_reviewers": ["synthetic-reader-a", "synthetic-reader-b"],
        "adjudicator": "synthetic-reader-c",
    }
    plan = audit.freeze(spec)
    return plan, seed_hex


def _reference_rows(plan, draw, truth, missing, seed):
    selected, discovery = audit._selection(draw["payload"])
    frame = {r["unit_id"]: r for r in plan["payload"]["frame"]}
    result = []
    readers = plan["payload"]["primary_reviewers"]
    adjudicator = plan["payload"]["adjudicator"]
    for key in sorted(selected | discovery):
        def row(reader, label):
            return {
                "unit_id": key,
                "source_sha256": frame[key]["source_sha256"],
                "draw_sha256": draw["sha256"],
                "reviewer_id": reader,
                "label": label,
                "duration_seconds": 30 + _rand(seed, "time:" + reader, key, 240),
            }
        if key in missing:
            # One missing primary; a third reader cannot make the
            # reference appear resolved by replacing that primary.
            result.append(row(readers[0], truth[key]))
        elif _rand(seed, "dispute", key, 7) == 0:
            result.extend([
                row(readers[0], truth[key]),
                row(readers[1], "non_event" if truth[key] == "event" else "event"),
                row(adjudicator, truth[key]),
            ])
        else:
            result.extend([row(reader, truth[key]) for reader in readers])
    return result


def _sequential_protocol(plan):
    sizes = {r["stratum_id"]: r["sample_size"] for r in plan["payload"]["strata"]}
    # Base construction ensures every stratum has at least three units.
    sizes_by_look = [
        {key: 1 for key in sizes},
        {key: max(2, n // 2) for key, n in sizes.items()},
        sizes,
    ]
    return sequential.freeze(plan, plan["sha256"], [
        {"alpha_basis_points": alpha,
         "strata": [{"stratum_id": key, "sample_size": n}
                    for key, n in sorted(allocation.items())]}
        for alpha, allocation in zip((20, 30, 50), sizes_by_look)])


def _assisted_protocol(plan, scores, config):
    return assisted.freeze(plan, plan["sha256"], {
        "auxiliary_sha256": _digest("synthetic-auxiliary", config["fixture_seed"]),
        "rows": [{"unit_id": row["unit_id"], "source_sha256": row["source_sha256"],
                  "score_bp": scores[row["unit_id"]]}
                 for row in plan["payload"]["frame"]],
        "band_boundaries_bp": [3000, 7000],
        "missing_fallback_bp": 5000,
        "direct_alpha_bp": 30,
        "difference_alpha_bp": 30,
        "poststratified_alpha_bp": 40,
    })


def _error_protocol(plan, config):
    return reference.freeze(plan, plan["sha256"], [
        {"scenario_id": "synthetic-bounded-error",
         "assumption_sha256": _digest("synthetic-error-assumption",
                                      config["fixture_seed"]),
         "strata": [{"stratum_id": r["stratum_id"],
                     "false_negative_cap": min(2, r["sample_size"]),
                     "false_positive_cap": min(1, r["sample_size"])}
                    for r in plan["payload"]["strata"]]},
        {"scenario_id": "synthetic-unbounded-error",
         "assumption_sha256": _digest("synthetic-unknown-reference",
                                      config["fixture_seed"]),
         "strata": [{"stratum_id": r["stratum_id"],
                     "false_negative_cap": r["sample_size"],
                     "false_positive_cap": r["sample_size"]}
                    for r in plan["payload"]["strata"]]},
    ])


def _transport_protocol(plan, config):
    return transport.freeze(plan, plan["sha256"], {
        "target_scope_sha256": _digest("synthetic-new-scope", config["fixture_seed"]),
        "target_frame_sha256": _digest("synthetic-target", config["fixture_seed"]),
        "scenario_id": "synthetic-target-mixture",
        "mixture_provenance_sha256": _digest("synthetic-mixture",
                                             config["fixture_seed"]),
        "components": [
            {"component_id": "shared-a", "source_stratum_id": "stratum-a",
             "min_weight_bp": 3500, "max_weight_bp": 6500,
             "max_decrease_bp": 1000, "max_increase_bp": 1000,
             "assumption_sha256": _digest("synthetic-shift-a")},
            {"component_id": "shared-b", "source_stratum_id": "stratum-b",
             "min_weight_bp": 2000, "max_weight_bp": 5000,
             "max_decrease_bp": 1000, "max_increase_bp": 1500,
             "assumption_sha256": _digest("synthetic-shift-b")},
            {"component_id": "unsupported", "source_stratum_id": None,
             "min_weight_bp": 1000, "max_weight_bp": 3000,
             "max_decrease_bp": SCALE, "max_increase_bp": SCALE,
             "assumption_sha256": _digest("synthetic-unsupported")},
        ],
    })


def _member_definition(config, endpoint, method, key):
    plan, seed = _base(config, endpoint, method)
    truth, scores, missing = _truth(config, endpoint, plan["payload"]["frame"])
    protocol = None
    if method == "sequential":
        protocol = _sequential_protocol(plan)
    elif method == "model_assisted":
        protocol = _assisted_protocol(plan, scores, config)
    definition = {
        "member_id": key,
        "method": method,
        "plan": plan,
        "plan_sha256": plan["sha256"],
        "protocol": protocol,
        "protocol_sha256": protocol["sha256"] if protocol else None,
    }
    return definition, seed, truth, missing


def _draw_member(definition, seed, truth, missing):
    plan, method = definition["plan"], definition["method"]
    draw = audit.draw(plan, plan["sha256"], seed)
    reviews = _reference_rows(plan, draw, truth, missing, seed)
    raw = {"member_id": definition["member_id"],
           "status": "available", "draw": draw, "draw_sha256": draw["sha256"],
           "reviews": reviews, "schedule": None,
           "schedule_sha256": None, "snapshots": None}
    if method == "sequential":
        protocol = definition["protocol"]
        scheduled = sequential.schedule(
            plan, plan["sha256"], draw, draw["sha256"], protocol,
            protocol["sha256"])
        snapshots = []
        for look in scheduled["payload"]["looks"]:
            units = {key for r in look["strata"] for key in r["unit_ids"]}
            snapshots.append({"look": look["look"],
                              "reviews": [r for r in reviews if r["unit_id"] in units]})
        raw.update(reviews=None, schedule=scheduled,
                   schedule_sha256=scheduled["sha256"], snapshots=snapshots)
    return raw, reviews


def _fraction(value):
    return Fraction(value["numerator"], value["denominator"])


def _checks(family_report, definitions, inputs, truths, sensitivity):
    rows = family_report["payload"]["complete_member_inventory"]
    reports = {r["member_id"]: r["report"]
               for r in family_report["payload"]["restricted_member_reports"]}
    checks = []
    for row in rows:
        key = row["member_id"]
        truth = truths[key]
        true_rate = Fraction(sum(x == "event" for x in truth.values()), len(truth))
        bound = _fraction(row["upper_rate"]) if row["upper_rate"] is not None else None
        checks.append({
            "check_id": "coverage-observation:" + key,
            "kind": "synthetic_statistical_observation",
            "synthetic_latent_rate": true_rate,
            "reported_upper_rate": bound,
            "bound_contains_synthetic_latent_rate":
                bound is not None and true_rate <= bound,
            # Undercoverage can occur legitimately with a finite confidence
            # interval; do not make a single favorable coverage check an
            # acceptance criterion or hide an unfavorable observation.
            "acceptance_requirement": False,
        })
        report = reports[key]
        audit._require(report["payload"]["deployment_authorized"] is False,
                       "unexpected deployment authority in synthetic child")
        checks.append({"check_id": "no-deployment:" + key,
                       "kind": "software_invariant", "passed": True,
                       "acceptance_requirement": True})
    for s in sensitivity:
        p = s["reference_report"]["payload"]
        full = next(r for r in p["scenarios"]
                    if r["scenario_id"] == "synthetic-unbounded-error")
        lo, hi = [_fraction(v) for v in full["true_event_rate_range_under_caps"]]
        audit._require(lo == 0 and hi == 1,
                       "unbounded reference uncertainty was narrowed")
        checks.append({"check_id": "unbounded-reference:" + s["member_id"],
                       "kind": "software_invariant", "passed": True,
                       "acceptance_requirement": True})
        tp = s["transport_report"]["payload"]
        low, high = [_fraction(v) for v in tp["possible_unsupported_target_mass"]]
        audit._require(low >= Fraction(1, 10) and high <= Fraction(3, 10),
                       "unsupported target mass lost")
        checks.append({"check_id": "unsupported-target:" + s["member_id"],
                       "kind": "software_invariant", "passed": True,
                       "acceptance_requirement": True})
    for raw, definition in zip(inputs, definitions):
        plan = definition["plan"]
        _, drawn = audit.verify_draw(plan, plan["sha256"], raw["draw"],
                                     raw["draw_sha256"])
        probability, discovery = audit._selection(drawn)
        audit._require(not probability & discovery, "protected/discovery overlap")
        checks.append({"check_id": "disjoint-sample:" + definition["member_id"],
                       "kind": "software_invariant", "passed": True,
                       "acceptance_requirement": True})
    return checks


def run(config):
    """Run the actual advanced research APIs with frozen synthetic fixtures.

    The family contains three different prespecified endpoint analyses.
    Additional reference/transport sensitivity reports are intentionally
    separate from the family: their assumptions and separate alpha budgets
    are not silently included in a joint confidence claim.
    """
    config = _config(config)
    definitions = []
    fixture = {}
    truths = {}
    for key, endpoint, method in zip(
            ("fixed-harm", "sequential-delay", "assisted-overreferral"),
            ENDPOINTS, ("fixed", "sequential", "model_assisted")):
        definition, seed, truth, missing = _member_definition(
            config, endpoint, method, key)
        definitions.append(definition)
        fixture[key] = (seed, truth, missing)
        truths[key] = truth
    family_spec = {
        "family_id": "synthetic-advanced-rehearsal",
        "purpose_sha256": _digest("synthetic-purpose", config),
        "family_alpha_basis_points": 300,
        "member_ids": [row["member_id"] for row in definitions],
    }
    locked_family = family.freeze(family_spec, definitions)
    inputs = []
    sensitivity = []
    for definition in definitions:
        key = definition["member_id"]
        raw, rows = _draw_member(definition, *fixture[key])
        inputs.append(raw)
        if definition["method"] != "fixed":
            continue
        plan = definition["plan"]
        ref = _error_protocol(plan, config)
        trans = _transport_protocol(plan, config)
        args = (plan, plan["sha256"], raw["draw"], raw["draw_sha256"])
        sensitivity.append({
            "member_id": key,
            "reference_protocol": ref,
            "reference_report": reference.analyze(*args, ref, ref["sha256"], rows),
            "tipping_report": reference.tipping_points(*args, rows),
            "transport_protocol": trans,
            "transport_report": transport.analyze(*args, trans, trans["sha256"], rows),
        })
    report = family.analyze(locked_family, locked_family["sha256"], definitions,
                            inputs)
    checks = _checks(report, definitions, inputs, truths, sensitivity)
    return audit._seal(SCHEMA, audit._fraction({
        "config": config,
        "family_spec": family_spec,
        "family_plan": locked_family,
        "member_definitions": definitions,
        "member_inputs": inputs,
        "family_report": report,
        "separate_sensitivity_analyses": sensitivity,
        "synthetic_latent_reference_labels": truths,
        "software_and_statistical_checks": checks,
        "software_invariants_satisfied": all(
            c.get("passed") is True for c in checks if c["acceptance_requirement"]),
        "synthetic_data_only": True,
        "real_clinician_reviews": False,
        "real_patient_outcomes": False,
        "joint_coverage_includes_separate_sensitivity_analyses": False,
        "clinical_validation": False,
        "decision_grade": False,
        "deployment_authorized": False,
    }))


def verify(rehearsal, expected):
    payload = audit._open(rehearsal, SCHEMA, expected)
    audit._require(isinstance(payload, dict) and "config" in payload,
                   "invalid synthetic rehearsal")
    rebuilt = run(payload["config"])
    audit._require(audit._canonical(rebuilt) == audit._canonical(rehearsal),
                   "synthetic acceptance rehearsal does not replay")
    return True


def summary(rehearsal, expected):
    verify(rehearsal, expected)
    p = rehearsal["payload"]
    result = p["family_report"]["payload"]
    return audit._seal("protected-advanced-rehearsal-summary/1", {
        "rehearsal_sha256": expected,
        "config": p["config"],
        "family_arithmetic_status": result["arithmetic_family_status"],
        "member_summaries": result["complete_member_inventory"],
        "software_invariants_satisfied": p["software_invariants_satisfied"],
        "software_and_statistical_checks": p["software_and_statistical_checks"],
        "synthetic_data_only": True,
        "clinical_validation": False,
        "decision_grade": False,
        "deployment_authorized": False,
    })
