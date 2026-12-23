"""Finite-frame model-assisted estimation anchored to independent references.

A complete, prospectively frozen auxiliary prediction roster is not ground
truth. The protected probability sample supports a design-unbiased
difference estimator with complete accurate references. A separate exact
conditional poststratified interval can exploit the frozen auxiliary bands.
No assumption of calibrated or unbiased predictions is necessary.
"""
from collections import Counter, defaultdict
from fractions import Fraction
from math import isqrt

from . import oversight_audit as audit
from . import oversight_finite_population as finite

PLAN_SCHEMA = "protected-model-assisted-plan/1"
REPORT_SCHEMA = "protected-model-assisted-report/1"
MAX_BANDS = 10
MAX_CELLS = 250
SCALE = 10_000
RADIUS_SCALE = 1_000_000


def freeze(plan, expected_plan, spec):
    """Lock auxiliary predictions, band boundaries and simultaneous alpha.

    Scores in basis points are auxiliary numerical values, not verified
    probabilities. A missing auxiliary score is explicitly represented
    by null and receives the prospectively declared fallback score in the
    difference estimator. It remains a distinct poststratification band.
    All rows, including failed automated outputs, must be present.
    """
    base = audit.verify_plan(plan, expected_plan)
    audit._fields(spec, ("auxiliary_sha256", "rows", "band_boundaries_bp",
                         "missing_fallback_bp", "direct_alpha_bp",
                         "difference_alpha_bp", "poststratified_alpha_bp"),
                  "invalid model-assisted plan")
    frame = {row["unit_id"]: row for row in base["frame"]}
    boundaries = [audit._integer(x, 1, SCALE)
                  for x in audit._array(spec["band_boundaries_bp"],
                                        MAX_BANDS - 2)]
    audit._require(boundaries == sorted(set(boundaries)),
                   "band boundaries must be strictly increasing")
    rows = []
    seen = set()
    for raw in audit._array(spec["rows"], len(frame), len(frame)):
        audit._fields(raw, ("unit_id", "source_sha256", "score_bp"),
                      "invalid auxiliary row")
        key = audit._token(raw["unit_id"])
        audit._require(key in frame and key not in seen,
                       "duplicate or unknown auxiliary row")
        seen.add(key)
        digest = audit._digest(raw["source_sha256"])
        audit._require(digest == frame[key]["source_sha256"],
                       "auxiliary source digest mismatch")
        score = raw["score_bp"]
        if score is not None:
            score = audit._integer(score, 0, SCALE)
        rows.append({"unit_id": key, "source_sha256": digest,
                     "score_bp": score})
    audit._require(seen == set(frame), "auxiliary roster incomplete")
    fallback = audit._integer(spec["missing_fallback_bp"], 0, SCALE)
    alphas = {key: audit._integer(spec[key], 1, base["alpha_basis_points"])
              for key in ("direct_alpha_bp", "difference_alpha_bp",
                          "poststratified_alpha_bp")}
    audit._require(sum(alphas.values()) <= base["alpha_basis_points"],
                   "simultaneous inference exceeds base alpha budget")
    auxiliary = {row["unit_id"]: row["score_bp"] for row in rows}
    cells = {(row["stratum_id"], _band(auxiliary[row["unit_id"]], boundaries))
             for row in base["frame"]}
    audit._require(len(cells) <= MAX_CELLS,
                   "nonempty poststrata exceed bounded analysis limit")
    return audit._seal(PLAN_SCHEMA, {
        "base_plan_sha256": expected_plan,
        "scope_sha256": base["scope_sha256"],
        "endpoint_id": base["endpoint_id"],
        "auxiliary_sha256": audit._digest(spec["auxiliary_sha256"]),
        "rows": sorted(rows, key=lambda row: row["unit_id"]),
        "band_boundaries_bp": boundaries,
        "missing_fallback_bp": fallback,
        **alphas,
        "nonempty_poststrata": len(cells),
        "decision_grade": False,
    })


def _band(score, boundaries):
    if score is None:
        return "missing"
    return "band-%02d" % sum(score >= bound for bound in boundaries)


def _verify(plan, expected_plan, assisted, expected_assisted):
    payload = audit._open(assisted, PLAN_SCHEMA, expected_assisted)
    fields = ("auxiliary_sha256", "rows", "band_boundaries_bp",
              "missing_fallback_bp", "direct_alpha_bp",
              "difference_alpha_bp", "poststratified_alpha_bp")
    audit._require(isinstance(payload, dict) and all(k in payload for k in fields),
                   "invalid model-assisted envelope")
    rebuilt = freeze(plan, expected_plan, {k: payload[k] for k in fields})
    audit._require(audit._canonical(rebuilt) == audit._canonical(assisted),
                   "model-assisted plan does not replay")
    return payload


def _ratio(value):
    return Fraction(value, SCALE)


def _known(score, label):
    """Return residual interval, assuming a binary clinical reference."""
    if label == "event":
        return 1 - score, 1 - score
    if label == "non_event":
        return -score, -score
    return -score, 1 - score


def _bounds(N, n, k, unknown, alpha):
    """Exact two-sided count bounds from one-sided hypergeometric inversions.

    A sample of size zero is not information. Its entire compatible count
    range is retained. Alpha is allocated per direction by the caller.
    """
    if n == 0:
        return 0, N
    lo = N - finite.upper_event_count(N, n, n - k, alpha)
    hi = finite.upper_event_count(N, n, k + unknown, alpha)
    return lo, hi


def _ceil_sqrt_fraction(value, scale=RADIUS_SCALE):
    """Exact outward rounding to a rational grid; no floating-point tail."""
    audit._require(isinstance(value, Fraction) and value >= 0,
                   "invalid variance bound")
    numerator = value.numerator * scale * scale
    denominator = value.denominator
    root = isqrt(numerator // denominator)
    if root * root * denominator < numerator:
        root += 1
    return Fraction(root, scale)


def _radius(N, n, scores, alpha):
    """Finite-population variance/Chebyshev bound for signed residual mean.

    Let r_i = y_i - q_i, with fixed binary y_i and fixed auxiliary q_i.
    SRSWOR variance of the sample mean is
        (1 - n/N) * S_r^2 / n,
    where S_r^2 uses denominator N-1. Popoviciu's inequality bounds the
    population variance (denominator N) by range^2/4. Hence for N>1,
        Var <= (N-n) range^2 / (4 n (N-1)).
    Chebyshev supplies a simultaneous-direction interval with error at
    most alpha after outward rational rounding. A census has radius zero.
    The bound is deliberately distribution-free and may be wide; no
    normal approximation or asserted efficiency improvement is used.
    """
    if n == N:
        return Fraction(0)
    width = 1 + max(scores) - min(scores)
    variance = Fraction(N - n, 4 * n * (N - 1)) * width * width
    return _ceil_sqrt_fraction(variance / alpha)


def _cell_summary(frame, selected, labels, alpha):
    counts = Counter(labels[key] for key in selected)
    N, n = len(frame), len(selected)
    k, unknown = counts["event"], counts["indeterminate"]
    lo, hi = _bounds(N, n, k, unknown, alpha)
    return {
        "population": N,
        "sampled": n,
        "known_events": k,
        "known_non_events": counts["non_event"],
        "unknown": unknown,
        "event_count_range": [lo, hi],
        "zero_sampled_cell": n == 0,
    }


def _fractional_bound(value, lower, upper):
    return min(upper, max(lower, value))


def _difference_cell(frame, selected, labels, scores, alpha):
    N, n = len(frame), len(selected)
    mean_proxy = sum((scores[key] for key in frame), Fraction(0)) / N
    residuals = [_known(scores[key], labels[key]) for key in selected]
    low = mean_proxy + sum((row[0] for row in residuals), Fraction(0)) / n
    high = mean_proxy + sum((row[1] for row in residuals), Fraction(0)) / n
    radius = _radius(N, n, [scores[key] for key in frame], alpha)
    events = sum(labels[key] == "event" for key in selected)
    nonevents = sum(labels[key] == "non_event" for key in selected)
    unknown = n - events - nonevents
    logical_low = Fraction(events, N)
    logical_high = Fraction(N - nonevents, N)
    # Do not silently clamp a disjoint statistical interval. Preserve its
    # raw bounds and expose inconsistency. Undercoverage is possible.
    statistical_low = low - radius
    statistical_high = high + radius
    intersect_low = max(logical_low, statistical_low)
    intersect_high = min(logical_high, statistical_high)
    consistent = intersect_low <= intersect_high
    direct_low = Fraction(events, n)
    direct_high = Fraction(events + unknown, n)
    return {
        "population": N, "sampled": n,
        "known_events": events, "known_non_events": nonevents,
        "unknown": unknown,
        "full_frame_auxiliary_mean": mean_proxy,
        "sampled_auxiliary_mean": sum(
            (scores[key] for key in selected), Fraction(0)) / n,
        "human_only_estimate_range": [direct_low, direct_high],
        "difference_estimate_range": [low, high],
        "difference_estimate_if_complete": low if unknown == 0 else None,
        "outward_rounded_chebyshev_radius": radius,
        "raw_difference_confidence_range": [statistical_low, statistical_high],
        "difference_confidence_range": [intersect_low, intersect_high]
        if consistent else None,
        "logical_range": [logical_low, logical_high],
        "consistent_with_known_sample": consistent,
    }


def _weighted(rows, field, N):
    if any(row[field] is None for row in rows):
        return None
    return [sum((Fraction(row["population"], N) * row[field][i]
                 for row in rows), Fraction(0)) for i in range(2)]


def _event_count_range(rows):
    return [sum(r["event_count_range"][i] for r in rows) for i in range(2)]


def _rate(counts, N):
    return [Fraction(x, N) for x in counts]


def _metrics(frame, selected, labels, scores, bands, boundaries,
             direct_alpha, difference_alpha, post_alpha):
    """Run three simultaneously allocated methods over the same sample."""
    groups = defaultdict(list)
    cells = defaultdict(list)
    for row in frame:
        key, stratum = row["unit_id"], row["stratum_id"]
        groups[stratum].append(key)
        cells[(stratum, bands[key])].append(key)
    direct = []
    difference = []
    post = []
    H, C = len(groups), len(cells)
    for stratum, keys in sorted(groups.items()):
        chosen = [key for key in keys if key in selected]
        direct.append({"stratum_id": stratum, **_cell_summary(
            keys, chosen, labels, direct_alpha / (2 * H))})
        difference.append({"stratum_id": stratum, **_difference_cell(
            keys, chosen, labels, scores, difference_alpha / H)})
    for (stratum, band), keys in sorted(cells.items()):
        chosen = [key for key in keys if key in selected]
        post.append({"stratum_id": stratum, "auxiliary_band": band,
                     **_cell_summary(keys, chosen, labels, post_alpha / (2 * C))})
    N = len(frame)
    direct_range = _rate(_event_count_range(direct), N)
    post_range = _rate(_event_count_range(post), N)
    diff_range = _weighted(difference, "difference_confidence_range", N)
    available = [direct_range, post_range]
    if diff_range is not None:
        available.append(diff_range)
    lo, hi = max(r[0] for r in available), min(r[1] for r in available)
    consistent = diff_range is not None and lo <= hi
    # A conditional poststratified estimator needs a nonempty sample in
    # every cell; otherwise report bounds but no complete point estimate.
    post_estimate = None
    if all(r["sampled"] and not r["unknown"] for r in post):
        post_estimate = sum((Fraction(r["population"] * r["known_events"],
                                      r["sampled"]) for r in post),
                            Fraction(0)) / N
    direct_estimate_range = _weighted(difference, "human_only_estimate_range", N)
    diff_estimate_range = _weighted(difference, "difference_estimate_range", N)
    fully_resolved = all(not r["unknown"] for r in difference)
    return {
        "eligible_units": N,
        "sampled_units": len(selected),
        "known_events": sum(labels[key] == "event" for key in selected),
        "unknown_sampled": sum(labels[key] == "indeterminate" for key in selected),
        "direct_strata": direct,
        "difference_strata": difference,
        "conditional_poststrata": post,
        "zero_sampled_poststrata": sum(r["zero_sampled_cell"] for r in post),
        "direct_human_only_estimate_range": direct_estimate_range,
        "direct_human_only_estimate_if_complete":
            direct_estimate_range[0] if fully_resolved else None,
        "difference_estimate_range": diff_estimate_range,
        "difference_estimate_if_complete":
            diff_estimate_range[0] if fully_resolved else None,
        "difference_point_estimate_may_be_outside_unit_interval": True,
        "conditional_poststratified_estimate_if_complete": post_estimate,
        "full_frame_auxiliary_mean": sum(
            (scores[row["unit_id"]] for row in frame), Fraction(0)) / N,
        "direct_exact_confidence_range": direct_range,
        "difference_chebyshev_confidence_range": diff_range,
        "conditional_poststratified_exact_confidence_range": post_range,
        "simultaneous_intersection_confidence_range": [lo, hi]
        if consistent else None,
        "simultaneous_intervals_consistent": consistent,
        "interval_widths": {
            "direct": direct_range[1] - direct_range[0],
            "difference": diff_range[1] - diff_range[0]
            if diff_range is not None else None,
            "poststratified": post_range[1] - post_range[0],
            "intersection": hi - lo if consistent else None,
        },
        "auxiliary_band_boundaries_bp": boundaries,
        "poststratification_assumption": (
            "conditional_on_sampled_cell_counts_each_cell_is_srswor"),
    }


def analyze(plan, expected_plan, draw, expected_draw, assisted,
            expected_assisted, reviews):
    """Compare direct and model-assisted estimators without treating scores as truth.

    Difference estimate: sum population weights times
       (full auxiliary mean + sampled mean(y-q)).
    With complete accurate labels this is design unbiased even if q is
    miscalibrated. Unknown outcomes yield an interval of possible point
    estimates and conservative confidence bounds. Conditional cell counts
    are random: given counts, each nonempty cell sample is uniform. Equal
    Bonferroni error allocation across all frozen nonempty cells therefore
    controls simultaneous coverage unconditionally as well. A zero-sampled
    cell gets the full range.

    All three methods have separate prespecified alpha budgets, allowing
    their intersection without post hoc cherry-picking. No efficiency,
    validation, future risk or deployment conclusion is automatic.
    """
    base, drawn = audit.verify_draw(plan, expected_plan, draw, expected_draw)
    locked = _verify(plan, expected_plan, assisted, expected_assisted)
    index = audit._index_reviews(base, drawn, expected_draw, reviews)
    selected, discovery = audit._selection(drawn)
    labels = {key: audit._resolve(base, index, key)[0]
              for key in selected | discovery}
    fallback = locked["missing_fallback_bp"]
    boundaries = locked["band_boundaries_bp"]
    raw = {row["unit_id"]: row["score_bp"] for row in locked["rows"]}
    scores = {key: _ratio(fallback if value is None else value)
              for key, value in raw.items()}
    bands = {key: _band(value, boundaries) for key, value in raw.items()}
    alpha = {method: Fraction(locked[method + "_alpha_bp"], SCALE)
             for method in ("direct", "difference", "poststratified")}
    metrics = _metrics(base["frame"], selected, labels, scores, bands,
                       boundaries, alpha["direct"], alpha["difference"],
                       alpha["poststratified"])
    # Discovery is not used to shrink any probability interval. It is a
    # separate known-label contradiction check against the intersection.
    known = sum(label == "event" for label in labels.values())
    non_events = sum(label == "non_event" for label in labels.values())
    N = len(base["frame"])
    logical = [Fraction(known, N), Fraction(N - non_events, N)]
    intersection = metrics["simultaneous_intersection_confidence_range"]
    conflict = intersection is None or (
        intersection[1] < logical[0] or intersection[0] > logical[1])
    ceiling = Fraction(base["ceiling_basis_points"], SCALE)
    if conflict:
        interpretation = "conflicting_evidence_requires_investigation"
    elif logical[0] > ceiling:
        interpretation = "known_events_above_ceiling"
    elif intersection[1] <= ceiling:
        interpretation = "simultaneous_arithmetic_bound_at_or_below_ceiling"
    else:
        interpretation = "insufficient_to_bound_at_ceiling"
    return audit._seal(REPORT_SCHEMA, audit._fraction({
        "base_plan_sha256": expected_plan,
        "draw_sha256": expected_draw,
        "assisted_plan_sha256": expected_assisted,
        "auxiliary_sha256": locked["auxiliary_sha256"],
        "scope_sha256": base["scope_sha256"],
        "endpoint_id": base["endpoint_id"],
        "review_records_sha256": audit._hash(
            "protected-audit-reviews/1", [index[key] for key in sorted(index)]),
        "alpha_by_method": alpha,
        "simultaneous_total_alpha": sum(alpha.values(), Fraction(0)),
        "missing_auxiliary_scores": sum(value is None for value in raw.values()),
        "missing_auxiliary_fallback_bp": fallback,
        "metrics": metrics,
        "all_known_labels_logical_rate_range": logical,
        "known_discovery_events": sum(labels[key] == "event" for key in discovery),
        "known_discovery_non_events": sum(
            labels[key] == "non_event" for key in discovery),
        "discovery_used_for_probability_inference": False,
        "known_labels_conflict_with_intersection": conflict,
        "prespecified_ceiling": ceiling,
        "interpretation": interpretation,
        "limitations": [
            "frozen scores need not be correct probabilities",
            "model-assisted point estimate assumes complete accurate labels",
            "Chebyshev interval may be wider than exact human-only interval",
            "conditional poststrata with zero sampled units remain unidentified",
            "externally enforce no adaptive band or method redesign after labels",
            "no extrapolation to new patients, sites, tasks or systems",
        ],
        "auxiliary_calibration_verified": False,
        "review_workload_reduction_demonstrated": False,
        "clinical_validation": False,
        "decision_grade": False,
        "deployment_authorized": False,
    }))


def verify_report(plan, expected_plan, draw, expected_draw, assisted,
                  expected_assisted, reviews, report, expected_report):
    audit._open(report, REPORT_SCHEMA, expected_report)
    rebuilt = analyze(plan, expected_plan, draw, expected_draw, assisted,
                      expected_assisted, reviews)
    audit._require(audit._canonical(rebuilt) == audit._canonical(report),
                   "model-assisted report does not replay")
    return True
