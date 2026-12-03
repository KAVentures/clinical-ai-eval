"""Preregisterable, fixed-frame comparison of review allocation policies.

A benchmark operates on a separately frozen reference roster, not on model
judges masquerading as ground truth. Repeated seeds repeat assignment, not
patients: they are not new independent clinical observations. No benchmark
result is a clinical safety, efficiency or autonomy claim.
"""
from collections import defaultdict
from fractions import Fraction

from . import oversight_audit as audit
from . import oversight_finite_population as finite

REFERENCE_SCHEMA = "protected-audit-benchmark-reference/1"
PLAN_SCHEMA = "protected-audit-benchmark-plan/1"
REPORT_SCHEMA = "protected-audit-benchmark-report/1"
POLICIES = ("probability_only", "protected_plus_discovery", "priority_only")
MAX_POLICIES = 10
MAX_SEEDS = 30
MAX_REPLAYS = 150
MAX_UNIT_EVALUATIONS = 500_000


def seal_reference(base_plan, expected_base, rows):
    """Lock one externally approved final reference label for every unit.

    The reference custodian should run this without exposing labels to the
    policy developer. Reference completeness means each unit has a row,
    including an explicit indeterminate label; not that every outcome is known.
    The module cannot verify clinician identity, independence or label validity.
    """
    base = audit.verify_plan(base_plan, expected_base)
    frame = {row["unit_id"]: row for row in base["frame"]}
    normalized = []
    seen = set()
    for row in audit._array(rows, len(frame), len(frame)):
        audit._fields(row, ("unit_id", "source_sha256", "label"),
                      "invalid benchmark reference row")
        key = audit._token(row["unit_id"])
        audit._require(key in frame and key not in seen,
                       "duplicate or unknown benchmark reference unit")
        seen.add(key)
        digest = audit._digest(row["source_sha256"])
        audit._require(digest == frame[key]["source_sha256"],
                       "reference source digest mismatch")
        label = row["label"]
        audit._require(isinstance(label, str) and label in audit.LABELS,
                       "unsupported benchmark reference label")
        normalized.append({"unit_id": key, "source_sha256": digest,
                           "label": label})
    audit._require(seen == set(frame), "reference frame is incomplete")
    return audit._seal(REFERENCE_SCHEMA, {
        "base_plan_sha256": expected_base,
        "scope_sha256": base["scope_sha256"],
        "endpoint_id": base["endpoint_id"],
        "rows": sorted(normalized, key=lambda row: row["unit_id"]),
        "clinical_validation": False,
    })


def _verify_reference(base_plan, expected_base, reference, expected_reference):
    payload = audit._open(reference, REFERENCE_SCHEMA, expected_reference)
    audit._require(isinstance(payload, dict) and "rows" in payload,
                   "invalid benchmark reference envelope")
    rebuilt = seal_reference(base_plan, expected_base, payload["rows"])
    audit._require(audit._canonical(rebuilt) == audit._canonical(reference),
                   "reference does not replay")
    return {row["unit_id"]: row["label"] for row in payload["rows"]}


def _policy(base, raw, budget):
    audit._fields(raw, ("policy_id", "kind", "strata", "discovery_budget"),
                  "invalid benchmark policy")
    policy_id = audit._token(raw["policy_id"])
    kind = raw["kind"]
    audit._require(isinstance(kind, str) and kind in POLICIES,
                   "unknown review policy")
    discovery = audit._integer(raw["discovery_budget"], 0, budget)
    if kind == "priority_only":
        audit._require(raw["strata"] == [] and discovery == budget,
                       "priority-only policy must allocate whole budget to discovery")
        return {"policy_id": policy_id, "kind": kind, "strata": [],
                "discovery_budget": discovery}
    alternate = dict(base)
    alternate["strata"] = raw["strata"]
    alternate["discovery_budget"] = discovery
    checked = audit._normalize_spec(alternate)
    strata = checked["strata"]
    n = sum(row["sample_size"] for row in strata)
    audit._require(n + discovery == budget,
                   "all benchmark policies require identical unit budgets")
    audit._require((kind == "probability_only" and discovery == 0) or
                   (kind == "protected_plus_discovery" and discovery > 0),
                   "policy kind and discovery allocation differ")
    return {"policy_id": policy_id, "kind": kind, "strata": strata,
            "discovery_budget": discovery}


def freeze(base_plan, expected_base, spec):
    """Lock policies, unit budget, reference commitment, and seed commitments.

    All choices must be fixed without using reference labels from this frame.
    A budget matches reviewed units, not necessarily actual clinician time.
    No unreviewed reference outcomes are exposed by this operation.
    """
    base = audit.verify_plan(base_plan, expected_base)
    audit._fields(spec, ("benchmark_id", "reference_sha256", "seed_commitments",
                         "unit_budget", "baseline_policy_id", "policies"),
                  "invalid benchmark specification")
    budget = audit._integer(spec["unit_budget"], 1, len(base["frame"]))
    policies = [_policy(base, p, budget)
                for p in audit._array(spec["policies"], MAX_POLICIES, 2)]
    policies.sort(key=lambda p: p["policy_id"])
    ids = {p["policy_id"] for p in policies}
    audit._require(len(ids) == len(policies), "duplicate policy identifier")
    baseline = audit._token(spec["baseline_policy_id"])
    audit._require(baseline in ids, "unknown baseline policy")
    baseline_spec = next(p for p in policies if p["policy_id"] == baseline)
    audit._require(baseline_spec["kind"] == "probability_only",
                   "benchmark baseline must be probability-only")
    commitments = sorted(audit._digest(c) for c in audit._array(
        spec["seed_commitments"], MAX_SEEDS, 1))
    audit._require(len(set(commitments)) == len(commitments),
                   "duplicate seed commitment")
    replays = len(commitments) * len(policies)
    audit._require(replays <= MAX_REPLAYS and
                   replays * len(base["frame"]) <= MAX_UNIT_EVALUATIONS,
                   "benchmark exceeds bounded replay workload")
    return audit._seal(PLAN_SCHEMA, {
        "base_plan_sha256": expected_base,
        "benchmark_id": audit._token(spec["benchmark_id"]),
        "reference_sha256": audit._digest(spec["reference_sha256"]),
        "seed_commitments": commitments,
        "unit_budget": budget,
        "baseline_policy_id": baseline,
        "policies": policies,
        "decision_grade": False,
    })


def _verify_plan(base_plan, expected_base, plan, expected):
    payload = audit._open(plan, PLAN_SCHEMA, expected)
    audit._fields(payload, ("base_plan_sha256", "benchmark_id",
                            "reference_sha256", "seed_commitments",
                            "unit_budget", "baseline_policy_id", "policies",
                            "decision_grade"), "invalid benchmark plan")
    keys = ("benchmark_id", "reference_sha256", "seed_commitments",
            "unit_budget", "baseline_policy_id", "policies")
    rebuilt = freeze(base_plan, expected_base, {key: payload[key] for key in keys})
    audit._require(audit._canonical(rebuilt) == audit._canonical(plan),
                   "benchmark plan does not replay")
    return payload


def _seeds(payload, reveals):
    seeds = {}
    for value in audit._array(reveals, MAX_SEEDS, 1):
        commitment = audit.seed_commitment(value)
        audit._require(commitment not in seeds, "duplicate seed reveal")
        seeds[commitment] = value
    audit._require(set(seeds) == set(payload["seed_commitments"]),
                   "seed reveals differ from frozen commitments")
    return seeds


def _select(base, policy, seed, budget):
    if policy["kind"] == "priority_only":
        ranked = sorted(base["frame"],
                        key=lambda r: (-r["priority"], r["unit_id"]))
        return set(), {r["unit_id"] for r in ranked[:budget]}, None
    alternate = dict(base)
    alternate["seed_commitment"] = audit.seed_commitment(seed)
    alternate["strata"] = policy["strata"]
    alternate["discovery_budget"] = policy["discovery_budget"]
    plan = audit.freeze(alternate)
    draw = audit.draw(plan, plan["sha256"], seed)
    probability, discovery = audit._selection(draw["payload"])
    return probability, discovery, draw


def _counts(ids, labels):
    return {label: sum(labels[i] == label for i in ids)
            for label in sorted(audit.LABELS)}


def _capture_range(selected, missed):
    # If no events are possible the capture fraction is undefined.
    # Otherwise allocate unresolved labels adversarially. If no known
    # events exist, the ratio conditional on at least one event can attain
    # one whenever only selected events are possible, and zero whenever
    # only missed events are possible.
    k = selected["event"]
    m = missed["event"]
    us = selected["indeterminate"]
    um = missed["indeterminate"]
    if k + m + us + um == 0:
        return None
    if k + m == 0:
        lower = Fraction(0) if um else Fraction(1)
        upper = Fraction(1) if us else Fraction(0)
    else:
        lower = Fraction(k, k + m + um)
        upper = Fraction(k + us, k + m + us)
    return [lower, upper]


def _probability_inference(draw, labels, alpha, frame_counts):
    if draw is None:
        return None
    rows = []
    for row in draw["payload"]["audit"]:
        counts = _counts(row["unit_ids"], labels)
        rows.append((row["population"], row["sample_size"],
                     counts["event"], counts["indeterminate"]))
    out = finite.summarize_strata(rows, alpha)
    upper = out["conservative_upper_events"]
    # This is a fixed-frame calibration diagnostic. An unresolved
    # reference prevents declaring coverage when the true count might be
    # larger, although a bound below the known count definitely misses.
    if upper < frame_counts["event"]:
        diagnostic = "below_known_reference_count"
    elif upper >= frame_counts["event"] + frame_counts["indeterminate"]:
        diagnostic = "covers_all_reference_completions"
    else:
        diagnostic = "coverage_indeterminate_due_to_unknown_reference"
    return {
        "draw_sha256": draw["sha256"],
        "conservative_upper_rate": out["conservative_upper_rate"],
        "reference_coverage_diagnostic": diagnostic,
        "audit_selected": out["sampled"],
        "audit_unknown": out["unknown"],
    }


def _trial(base, policy, seed, budget, labels, frame_counts):
    probability, discovery, draw = _select(base, policy, seed, budget)
    all_ids = set(labels)
    selected = probability | discovery
    missed = all_ids - selected
    audit._require(not probability & discovery and len(selected) == budget,
                   "policy violated fixed review budget")
    chosen = _counts(selected, labels)
    remaining = _counts(missed, labels)
    frame = {row["unit_id"]: row for row in base["frame"]}
    alpha = Fraction(base["alpha_basis_points"], 10_000)
    known_total = frame_counts["event"]
    return {
        "policy_id": policy["policy_id"],
        "kind": policy["kind"],
        "selected": chosen,
        "unselected": remaining,
        "probability_selected": _counts(probability, labels),
        "discovery_selected": _counts(discovery, labels),
        "known_event_capture": (
            Fraction(chosen["event"], known_total) if known_total else None),
        "possible_event_capture_range_conditional_on_events":
            _capture_range(chosen, remaining),
        "missed_event_burden_per_eligible_unit_range": [
            Fraction(remaining["event"], len(all_ids)),
            Fraction(remaining["event"] + remaining["indeterminate"],
                     len(all_ids))],
        "unreviewed_event_rate_range": [
            Fraction(remaining["event"], len(missed)),
            Fraction(remaining["event"] + remaining["indeterminate"],
                     len(missed))] if missed else None,
        "planned_primary_review_seconds": 2 * sum(
            frame[key]["estimated_review_seconds"] for key in selected),
        "probability_inference": _probability_inference(
            draw, labels, alpha, frame_counts),
        "selected_unit_ids": sorted(selected),
        "decision_grade": False,
    }


def _range_mean(values):
    return {"minimum": min(values), "maximum": max(values),
            "mean": Fraction(sum(values), len(values))}


def _summary(trials, baseline):
    by_policy = defaultdict(list)
    paired = defaultdict(list)
    for trial in trials:
        rows = {r["policy_id"]: r for r in trial["policies"]}
        baseline_row = rows[baseline]
        for key, row in rows.items():
            by_policy[key].append(row)
            paired[key].append({
                "known_events_captured_delta":
                    row["selected"]["event"] - baseline_row["selected"]["event"],
                "known_events_missed_delta":
                    row["unselected"]["event"] - baseline_row["unselected"]["event"],
                "planned_primary_review_seconds_delta":
                    row["planned_primary_review_seconds"] -
                    baseline_row["planned_primary_review_seconds"],
            })
    result = []
    for key in sorted(by_policy):
        rows = by_policy[key]
        diagnostics = defaultdict(int)
        for row in rows:
            inference = row["probability_inference"]
            if inference:
                diagnostics[inference["reference_coverage_diagnostic"]] += 1
        result.append({
            "policy_id": key,
            "known_events_captured": _range_mean(
                [r["selected"]["event"] for r in rows]),
            "known_events_missed": _range_mean(
                [r["unselected"]["event"] for r in rows]),
            "unknown_selected": _range_mean(
                [r["selected"]["indeterminate"] for r in rows]),
            "planned_primary_review_seconds": _range_mean(
                [r["planned_primary_review_seconds"] for r in rows]),
            "paired_deltas_vs_probability_baseline": {
                name: _range_mean([row[name] for row in paired[key]])
                for name in sorted(paired[key][0])
            },
            "finite_reference_coverage_diagnostic_counts": dict(
                sorted(diagnostics.items())) if diagnostics else None,
        })
    return result


def analyze(base_plan, expected_base, benchmark_plan, expected_benchmark,
            reference, reveals):
    """Replay all policies and seeds with complete finite-frame accounting."""
    base = audit.verify_plan(base_plan, expected_base)
    plan = _verify_plan(base_plan, expected_base, benchmark_plan,
                        expected_benchmark)
    labels = _verify_reference(base_plan, expected_base, reference,
                               plan["reference_sha256"])
    seeds = _seeds(plan, reveals)
    frame_counts = _counts(labels, labels)
    trials = []
    for commitment in plan["seed_commitments"]:
        rows = [_trial(base, p, seeds[commitment], plan["unit_budget"],
                       labels, frame_counts) for p in plan["policies"]]
        trials.append({"seed_commitment": commitment,
                       "seed_reveal": seeds[commitment], "policies": rows})
    payload = {
        "base_plan_sha256": expected_base,
        "benchmark_plan_sha256": expected_benchmark,
        "reference_sha256": plan["reference_sha256"],
        "scope_sha256": base["scope_sha256"],
        "endpoint_id": base["endpoint_id"],
        "reference_counts": frame_counts,
        "unit_budget": plan["unit_budget"],
        "baseline_policy_id": plan["baseline_policy_id"],
        "seed_count": len(trials),
        "independent_clinical_frame_count": 1,
        "repeated_seeds_are_independent_clinical_observations": False,
        "trials": trials,
        "descriptive_summary": _summary(trials, plan["baseline_policy_id"]),
        "limitations": [
            "same finite reference frame reused for every assignment",
            "matched unit budget, not matched observed clinician workload",
            "priority input not independently validated by this software",
            "reference errors and real-world clinician behavior unmeasured",
            "no inference to a new hospital, future model, or clinical outcome",
            "no significance tests or automatic policy selection",
        ],
        "clinical_validation": False,
        "decision_grade": False,
        "deployment_authorized": False,
    }
    return audit._seal(REPORT_SCHEMA, audit._fraction(payload))


def verify_report(base_plan, expected_base, benchmark_plan,
                  expected_benchmark, reference, reveals, report, expected):
    audit._open(report, REPORT_SCHEMA, expected)
    rebuilt = analyze(base_plan, expected_base, benchmark_plan,
                      expected_benchmark, reference, reveals)
    audit._require(audit._canonical(rebuilt) == audit._canonical(report),
                   "benchmark report does not replay")
    return True
