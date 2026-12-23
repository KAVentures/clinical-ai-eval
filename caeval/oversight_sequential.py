"""Prespecified finite-frame interim looks for a protected physician audit.

This module extends, rather than replaces, the fixed protected draw and
reference-resolution functions. A finite list of nested, prespecified sample
prefixes is examined using Bonferroni alpha spending. The result is not an
unrestricted confidence sequence, an automatic stopping decision, or evidence
about future patients. All inputs are local, opaque research artifacts.
"""
from collections import defaultdict
from fractions import Fraction

from . import oversight_audit as audit
from . import oversight_finite_population as finite

PLAN_SCHEMA = "protected-audit-sequential-plan/1"
SCHEDULE_SCHEMA = "protected-audit-sequential-schedule/1"
PACKET_SCHEMA = "protected-audit-sequential-packet/1"
LOOK_SCHEMA = "protected-audit-sequential-look/1"
REPORT_SCHEMA = "protected-audit-sequential-report/1"
MAX_LOOKS = 20
MAX_REVIEW_COPIES = 150_000
GENESIS = "0" * 64


def freeze(plan, expected_plan, looks):
    """Lock nested prefix allocations and the entire alpha budget.

    The base draw is the maximum sample. All prefixes use the SAME
    pseudorandom order as the base draw, not a second selection process.
    Every stratum has a positive initial sample. All sample sizes are
    nondecreasing; each successive look increases at least one stratum.
    The final allocation must equal the base plan. An independently
    retained digest must predate seed reveal and reference exposure.
    """
    base = audit.verify_plan(plan, expected_plan)
    sizes = {row["stratum_id"]: row["sample_size"] for row in base["strata"]}
    normalized = []
    previous = {key: 0 for key in sizes}
    alpha_sum = 0
    for number, raw in enumerate(audit._array(looks, MAX_LOOKS, 1), 1):
        audit._fields(raw, ("alpha_basis_points", "strata"),
                      "invalid prespecified look")
        alpha_bp = audit._integer(raw["alpha_basis_points"], 1,
                                  base["alpha_basis_points"])
        alpha_sum += alpha_bp
        allocation = {}
        for row in audit._array(raw["strata"], len(sizes), len(sizes)):
            audit._fields(row, ("stratum_id", "sample_size"),
                          "invalid interim stratum")
            key = audit._token(row["stratum_id"])
            audit._require(key in sizes and key not in allocation,
                           "unknown or duplicate interim stratum")
            n = audit._integer(row["sample_size"], max(1, previous[key]),
                               sizes[key])
            allocation[key] = n
        audit._require(set(allocation) == set(sizes) and
                       sum(allocation.values()) > sum(previous.values()),
                       "each look must increase protected sample size")
        normalized.append({
            "look": number,
            "alpha_basis_points": alpha_bp,
            "strata": [{"stratum_id": key, "sample_size": allocation[key]}
                       for key in sorted(allocation)],
        })
        previous = allocation
    audit._require(previous == sizes,
                   "final look must use the entire frozen protected sample")
    audit._require(alpha_sum <= base["alpha_basis_points"],
                   "prespecified looks exceed total alpha budget")
    audit._require(3 * sum(sum(r["sample_size"] for r in l["strata"])
                           for l in normalized) <= MAX_REVIEW_COPIES,
                   "cumulative review-copy budget exceeds limit")
    return audit._seal(PLAN_SCHEMA, {
        "base_plan_sha256": expected_plan,
        "scope_sha256": base["scope_sha256"],
        "endpoint_id": base["endpoint_id"],
        "looks": normalized,
        "spent_alpha_basis_points": alpha_sum,
        "unspent_alpha_basis_points": base["alpha_basis_points"] - alpha_sum,
        "method": "fixed_nested_prefix_bonferroni",
        "automatic_stop_or_approval": False,
        "decision_grade": False,
    })


def _verify_plan(plan, expected_plan, sequential, expected_sequential):
    payload = audit._open(sequential, PLAN_SCHEMA, expected_sequential)
    audit._require(isinstance(payload, dict) and "looks" in payload,
                   "invalid sequential envelope")
    looks = []
    for row in audit._array(payload["looks"], MAX_LOOKS, 1):
        audit._fields(row, ("look", "alpha_basis_points", "strata"),
                      "invalid locked look")
        looks.append({"alpha_basis_points": row["alpha_basis_points"],
                      "strata": row["strata"]})
    rebuilt = freeze(plan, expected_plan, looks)
    audit._require(audit._canonical(rebuilt) == audit._canonical(sequential),
                   "sequential plan does not replay")
    return payload


def schedule(plan, expected_plan, draw, expected_draw,
             sequential, expected_sequential):
    """Reveal the full protected schedule to the trusted custodian.

    The discovery queue is never eligible for any interim probability
    analysis. Each sample prefix is derived from the exact frozen draw
    algorithm. Reviewer packets reveal only current eligible assignments.
    The custodian must protect future membership and the underlying seed.
    """
    base, drawn = audit.verify_draw(plan, expected_plan, draw, expected_draw)
    locked = _verify_plan(plan, expected_plan, sequential, expected_sequential)
    grouped = defaultdict(list)
    for row in base["frame"]:
        grouped[row["stratum_id"]].append(row["unit_id"])
    seed = audit._seed(drawn["seed_reveal"])
    permutations = {key: audit._permutation(
        ids, seed, ["audit", expected_plan, key])
        for key, ids in grouped.items()}
    final = {r["stratum_id"]: set(r["unit_ids"]) for r in drawn["audit"]}
    output = []
    for look in locked["looks"]:
        strata = []
        for row in look["strata"]:
            key = row["stratum_id"]
            units = sorted(permutations[key][:row["sample_size"]])
            audit._require(set(units) <= final[key],
                           "interim prefix disagrees with protected draw")
            strata.append({
                "stratum_id": key,
                "population": len(grouped[key]),
                "sample_size": row["sample_size"],
                "inclusion_probability": {
                    "numerator": row["sample_size"],
                    "denominator": len(grouped[key]),
                },
                "unit_ids": units,
            })
        output.append({"look": look["look"],
                       "alpha_basis_points": look["alpha_basis_points"],
                       "strata": strata})
    audit._require(all(set(r["unit_ids"]) == final[r["stratum_id"]]
                       for r in output[-1]["strata"]),
                   "last prefix does not equal the original draw")
    return audit._seal(SCHEDULE_SCHEMA, {
        "base_plan_sha256": expected_plan,
        "draw_sha256": expected_draw,
        "sequential_plan_sha256": expected_sequential,
        "looks": output,
        "restricted_custodian_only": True,
        "decision_grade": False,
    })


def _schedule(plan, expected_plan, draw, expected_draw, sequential,
              expected_sequential, scheduled, expected_schedule):
    audit._open(scheduled, SCHEDULE_SCHEMA, expected_schedule)
    rebuilt = schedule(plan, expected_plan, draw, expected_draw,
                       sequential, expected_sequential)
    audit._require(audit._canonical(rebuilt) == audit._canonical(scheduled),
                   "sequential schedule does not replay")
    return rebuilt["payload"]["looks"]


def _prefix_index(base, drawn, expected_draw, look, rows):
    # Reuse canonical validation and reference adjudication. The reduced
    # payload restricts admissible rows to the prespecified current prefix.
    prefix = {"audit": look["strata"], "discovery_unit_ids": []}
    index = audit._index_reviews(base, prefix, expected_draw, rows)
    # The source identities and draw digest still belong to the maximum
    # draw. A reviewer cannot submit a look-specific fabricated identity.
    selected, _ = audit._selection(prefix)
    full, _ = audit._selection(drawn)
    audit._require(selected <= full, "interim units outside maximum draw")
    return index


def packet(plan, expected_plan, draw, expected_draw, sequential,
           expected_sequential, scheduled, expected_schedule, look_number,
           reviewer_id, reviews):
    """Issue a current-prefix-only packet (not an authentication boundary).

    The packet intentionally omits strata, priority, queue membership and
    future assignment. Third-review eligibility uses the original
    independent-primary resolution contract. The caller must enforce
    custody, actual delivery chronology and reviewer access restrictions.
    """
    base, drawn = audit.verify_draw(plan, expected_plan, draw, expected_draw)
    looks = _schedule(plan, expected_plan, draw, expected_draw, sequential,
                      expected_sequential, scheduled, expected_schedule)
    number = audit._integer(look_number, 1, len(looks))
    look = looks[number - 1]
    reviewer = audit._token(reviewer_id)
    audit._require(reviewer in set(base["primary_reviewers"]) |
                   {base["adjudicator"]}, "unknown reviewer")
    index = _prefix_index(base, drawn, expected_draw, look, reviews)
    selected, _ = audit._selection({
        "audit": look["strata"], "discovery_unit_ids": []})
    pending = []
    for key in sorted(selected):
        if (key, reviewer) in index:
            continue
        if reviewer == base["adjudicator"] and not audit._needs_adjudication(
                [index.get((key, reader)) for reader in base["primary_reviewers"]]):
            continue
        pending.append(key)
    pending = audit._permutation(
        pending, audit._seed(drawn["seed_reveal"]),
        ["sequential-packet", expected_schedule, number, reviewer])
    frame = {row["unit_id"]: row for row in base["frame"]}
    return audit._seal(PACKET_SCHEMA, {
        "draw_sha256": expected_draw,
        "sequential_plan_sha256": expected_sequential,
        "scope_sha256": base["scope_sha256"],
        "endpoint_id": base["endpoint_id"],
        "look": number,
        "reviewer_id": reviewer,
        "assignments": [{"unit_id": key,
                         "source_sha256": frame[key]["source_sha256"]}
                        for key in pending],
        "operator_must_enforce_blinding": True,
    })


def _look_payload(base, drawn, expected_draw, expected_schedule,
                  look, index, parent):
    selected, _ = audit._selection({
        "audit": look["strata"], "discovery_unit_ids": []})
    summaries = []
    for row in look["strata"]:
        result = audit._summary(base, index, row["unit_ids"])
        summaries.append((row["population"], row["sample_size"],
                          result["events"], result["unknown"]))
    alpha = Fraction(look["alpha_basis_points"], 10_000)
    stats = finite.summarize_strata(summaries, alpha)
    for result, source in zip(stats["strata"], look["strata"]):
        result["stratum_id"] = source["stratum_id"]
    ceiling = Fraction(base["ceiling_basis_points"], 10_000)
    lower = stats["deterministic_known_event_rate"]
    upper = stats["conservative_upper_rate"]
    if lower > upper:
        comparison = "known_events_conflict_with_bound"
    elif lower > ceiling:
        comparison = "known_events_above_ceiling"
    elif upper <= ceiling:
        comparison = "upper_bound_at_or_below_ceiling"
    else:
        comparison = "upper_bound_above_ceiling"
    rows = [index[key] for key in sorted(index)]
    return audit._fraction({
        "schedule_sha256": expected_schedule,
        "draw_sha256": expected_draw,
        "look": look["look"],
        "parent_look_sha256": parent,
        "review_records_sha256": audit._hash(
            "protected-audit-sequential-reviews/1", rows),
        "eligible_prefix_units": len(selected),
        "alpha_basis_points": look["alpha_basis_points"],
        "probability_review": audit._summary(base, index, selected),
        "finite_frame_inference": stats,
        "prespecified_ceiling": ceiling,
        "arithmetic_ceiling_comparison": comparison,
        "discovery_included": False,
        "automatic_stop_or_approval": False,
        "decision_grade": False,
        "deployment_authorized": False,
    })


def _snapshot_index(base, drawn, expected_draw, look, rows, previous):
    index = _prefix_index(base, drawn, expected_draw, look, rows)
    for key, old in previous.items():
        audit._require(key in index and audit._canonical(index[key]) ==
                       audit._canonical(old),
                       "prior interim reviewer record removed or revised")
    return index


def analyze(plan, expected_plan, draw, expected_draw, sequential,
            expected_sequential, scheduled, expected_schedule, snapshots):
    """Replay contiguous interim snapshots and simultaneous error allocation.

    Each snapshot supplies the cumulative immutable reviewer rows present
    at that look. Previously missing reviews may arrive later; previously
    submitted labels cannot be revised. Snapshot omissions are handled
    conservatively, not silently dropped. The schedule and snapshot
    chronology must be governed externally; hashes do not prove chronology.

    For each fixed look and stratum, the prefix is SRSWOR. The event that
    its upper bound misses the finite-frame count has probability at most
    allocated alpha. Replacing missing labels by events only increases
    that bound. The union bound over all prespecified looks controls the
    probability of any noncoverage, without independence between looks.
    This does not justify unplanned additional looks, repeated redesign,
    adaptive frame changes or automatic authorization.
    """
    base, drawn = audit.verify_draw(plan, expected_plan, draw, expected_draw)
    looks = _schedule(plan, expected_plan, draw, expected_draw, sequential,
                      expected_sequential, scheduled, expected_schedule)
    supplied = audit._array(snapshots, len(looks), 1)
    previous = {}
    parent = GENESIS
    receipts = []
    used_alpha = 0
    copies = 0
    for i, raw in enumerate(supplied):
        look = looks[i]
        audit._fields(raw, ("look", "reviews"), "invalid look snapshot")
        audit._require(type(raw["look"]) is int and raw["look"] == i + 1,
                       "snapshots must be contiguous and chronological")
        audit._require(isinstance(raw["reviews"], list),
                       "invalid interim review roster")
        copies += len(raw["reviews"])
        audit._require(copies <= MAX_REVIEW_COPIES,
                       "review-copy budget exceeded")
        index = _snapshot_index(base, drawn, expected_draw, look,
                                raw["reviews"], previous)
        receipt = audit._seal(LOOK_SCHEMA, _look_payload(
            base, drawn, expected_draw, expected_schedule, look, index, parent))
        receipts.append(receipt)
        parent = receipt["sha256"]
        previous = index
        used_alpha += look["alpha_basis_points"]
    # Intersection of the simultaneous upper intervals remains a valid
    # simultaneous bound. Report the last look too; never hide worse later
    # results. If the known lower bound contradicts a historical upper
    # bound, retain both and mark the conflict, not a favorable result.
    bounds = [Fraction(r["payload"]["finite_frame_inference"][
        "conservative_upper_rate"]["numerator"],
        r["payload"]["finite_frame_inference"][
        "conservative_upper_rate"]["denominator"]) for r in receipts]
    latest = receipts[-1]["payload"]["finite_frame_inference"][
        "deterministic_known_event_rate"]
    lower = Fraction(latest["numerator"], latest["denominator"])
    ceiling = Fraction(base["ceiling_basis_points"], 10_000)
    upper = min(bounds)
    if lower > upper:
        interpretation = "conflicting_known_events_require_investigation"
    elif lower > ceiling:
        interpretation = "known_events_above_ceiling"
    elif upper <= ceiling:
        interpretation = "simultaneous_arithmetic_bound_at_or_below_ceiling"
    else:
        interpretation = "insufficient_to_bound_at_ceiling"
    return audit._seal(REPORT_SCHEMA, audit._fraction({
        "base_plan_sha256": expected_plan,
        "draw_sha256": expected_draw,
        "sequential_plan_sha256": expected_sequential,
        "schedule_sha256": expected_schedule,
        "looks_replayed": len(receipts),
        "looks_prespecified": len(looks),
        "all_planned_looks_completed": len(receipts) == len(looks),
        "allocated_alpha_through_last_look": Fraction(used_alpha, 10_000),
        "total_plan_alpha": Fraction(base["alpha_basis_points"], 10_000),
        "last_look_sha256": parent,
        "look_receipts": receipts,
        "simultaneous_upper_rate_across_completed_looks": upper,
        "latest_upper_rate": bounds[-1],
        "latest_deterministic_known_event_rate": lower,
        "interpretation": interpretation,
        "chronology_independently_verified": False,
        "unrestricted_optional_looks_supported": False,
        "automatic_stop_or_approval": False,
        "clinical_validation": False,
        "decision_grade": False,
        "deployment_authorized": False,
    }))


def verify_report(plan, expected_plan, draw, expected_draw, sequential,
                  expected_sequential, scheduled, expected_schedule,
                  snapshots, report, expected_report):
    audit._open(report, REPORT_SCHEMA, expected_report)
    rebuilt = analyze(plan, expected_plan, draw, expected_draw, sequential,
                      expected_sequential, scheduled, expected_schedule,
                      snapshots)
    audit._require(audit._canonical(rebuilt) == audit._canonical(report),
                   "sequential report does not replay")
    return True
