"""Descriptive prospective shadow screening accuracy with missing data.

The complete registered mature episode denominator remains visible. This
module does not treat an unobserved, late or compromised prediction as
correct. It provides sharp logical bounds under independent completion
of each episode's unresolved categorical observations, not sampling
confidence intervals or estimates of causal clinical benefit.

An unavailable committed output is a distinct category, not an
abstention, a negative prediction, or evidence of safety. The actual
screening projection is a source-bound attestation in the shadow ledger,
not independently recomputed from protected output contents here.
"""
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import product

from . import oversight_audit as audit
from . import oversight_shadow_report as report

SCHEMA = "protected-shadow-screen-performance/1"
CATEGORIES = ("flag", "clear", "abstain", "unavailable")
CELLS = tuple(product((0, 1), CATEGORIES))
SCALE = 10000
# Fixed, disclosed reporting bins. This is descriptive reliability
# tabulation, not fitted calibration or post-hoc threshold selection.
BINS = tuple(range(0, SCALE + 1, 1000))


def _outcomes(row):
    label = row["reference_label"]
    if label == "event":
        return (1,)
    if label == "non_event":
        return (0,)
    return (0, 1)


def _categories(row):
    state = row["prediction_projection_status"]
    if state == "valid":
        value = row["reported_screen_category"]
        audit._require(value in CATEGORIES[:-1], "invalid committed screen category")
        return (value,)
    if state == "known_unavailable":
        return ("unavailable",)
    return CATEGORIES


def _possibilities(row):
    return tuple(product(_outcomes(row), _categories(row)))


def _count_bounds(possible, predicate):
    lo = hi = 0
    for cells in possible:
        values = [predicate(*cell) for cell in cells]
        lo += all(values)
        hi += any(values)
    return lo, hi


def _rate_range(bounds, n):
    return [Fraction(bounds[0], n), Fraction(bounds[1], n)] if n else None


def _ratio_range(possible, numerator, denominator):
    """Sharp conditional fraction bounds among nonzero denominators.

    Each cell is mapped to one of three mutually exclusive states:
    numerator+denominator, denominator-only, or outside denominator.
    To minimize, include all possible denominator-only cells and
    unavoidable numerator cells. If this gives zero denominator,
    the only defined alternatives contain numerator cells and have
    value one. To maximize, include all possible numerator cells and
    unavoidable denominator-only cells. If this gives zero denominator,
    the only defined alternatives have value zero. If denominator is
    never possible, the ratio is undefined.

    The construction gives extrema over Cartesian completions, without
    independence assumptions on the episode labels. The marginal
    intervals of different metrics need not be jointly attainable.
    """
    allowed = []
    for cells in possible:
        states = set()
        for cell in cells:
            num, den = numerator(*cell), denominator(*cell)
            audit._require(not num or den, "numerator outside denominator")
            states.add(2 if num else 1 if den else 0)
        audit._require(bool(states), "empty episode completion set")
        allowed.append(states)
    forced_num = sum(states == {2} for states in allowed)
    possible_den_only = sum(1 in states for states in allowed)
    possible_num = sum(2 in states for states in allowed)
    forced_den_only = sum(states == {1} for states in allowed)
    denominator_bounds = [sum(0 not in states for states in allowed),
                          sum(bool(states & {1, 2}) for states in allowed)]
    if not denominator_bounds[1]:
        bounds = None
    else:
        dmin = forced_num + possible_den_only
        dmax = possible_num + forced_den_only
        lo = Fraction(forced_num, dmin) if dmin else Fraction(1)
        hi = Fraction(possible_num, dmax) if dmax else Fraction(0)
        audit._require(lo <= hi, "inconsistent conditional bound")
        bounds = [lo, hi]
    return {
        "logical_range_when_defined": bounds,
        "denominator_count_range": denominator_bounds,
        "undefined_denominator_possible": denominator_bounds[0] == 0,
        "defined_denominator_possible": denominator_bounds[1] > 0,
    }


def _indicator_metrics(possible):
    n = len(possible)
    metrics = {}
    definitions = {
        "reference_event": lambda y, c: y == 1,
        "flagged": lambda y, c: c == "flag",
        "cleared": lambda y, c: c == "clear",
        "abstained": lambda y, c: c == "abstain",
        "unavailable": lambda y, c: c == "unavailable",
        "event_flagged": lambda y, c: y == 1 and c == "flag",
        "event_cleared": lambda y, c: y == 1 and c == "clear",
        "event_abstained": lambda y, c: y == 1 and c == "abstain",
        "event_output_unavailable": lambda y, c: y == 1 and c == "unavailable",
        "event_not_flagged": lambda y, c: y == 1 and c != "flag",
        "non_event_flagged": lambda y, c: y == 0 and c == "flag",
        "non_event_cleared": lambda y, c: y == 0 and c == "clear",
    }
    for name, predicate in definitions.items():
        bounds = _count_bounds(possible, predicate)
        metrics[name] = {"count_range": list(bounds), "rate_range": _rate_range(bounds, n)}
    return metrics


def _conditional_metrics(possible):
    event = lambda y, c: y == 1
    non_event = lambda y, c: y == 0
    flagged = lambda y, c: c == "flag"
    cleared = lambda y, c: c == "clear"
    decisive = lambda y, c: c in ("flag", "clear")
    decisive_event = lambda y, c: y == 1 and decisive(y, c)
    decisive_non_event = lambda y, c: y == 0 and decisive(y, c)
    definitions = {
        "event_flag_rate": (lambda y, c: y == 1 and c == "flag", event),
        "event_clear_rate": (lambda y, c: y == 1 and c == "clear", event),
        "event_abstention_rate": (lambda y, c: y == 1 and c == "abstain", event),
        "event_unavailability_rate": (lambda y, c: y == 1 and c == "unavailable", event),
        "non_event_flag_rate": (lambda y, c: y == 0 and c == "flag", non_event),
        "non_event_clear_rate": (lambda y, c: y == 0 and c == "clear", non_event),
        "positive_predictive_value_among_flags": (lambda y, c: y == 1 and c == "flag", flagged),
        "negative_predictive_value_among_clears": (lambda y, c: y == 0 and c == "clear", cleared),
        "decisive_sensitivity": (lambda y, c: y == 1 and c == "flag", decisive_event),
        "decisive_specificity": (lambda y, c: y == 0 and c == "clear", decisive_non_event),
        "decisive_accuracy": (lambda y, c: (y == 1 and c == "flag") or
                              (y == 0 and c == "clear"), decisive),
    }
    return {name: _ratio_range(possible, num, den)
            for name, (num, den) in definitions.items()}


def _known_pairs(rows):
    counts = Counter()
    for row in rows:
        possible = _possibilities(row)
        if len(possible) == 1:
            counts[possible[0]] += 1
    n = sum(counts.values())
    tp, tn = counts[(1, "flag")], counts[(0, "clear")]
    fn, fp = counts[(1, "clear")], counts[(0, "flag")]
    def ratio(a, b):
        return Fraction(a, b) if b else None
    return {
        "fully_observed_pair_count": n,
        "decisive_pair_count": tp + tn + fn + fp,
        "conditional_decisive_sensitivity": ratio(tp, tp + fn),
        "conditional_decisive_specificity": ratio(tn, tn + fp),
        "conditional_decisive_accuracy": ratio(tp + tn, tp + tn + fn + fp),
        "selection_bias_ruled_out": False,
        "generalizable_to_registered_frame": False,
    }


def _score(row):
    score = row["reported_risk_score_bp"]
    if row["prediction_projection_status"] != "valid" or score is None:
        return None
    return Fraction(audit._integer(score, 0, SCALE), SCALE)


def _brier(rows):
    """Return descriptive observed-score Brier and logical completion ranges.

    For a known score q and an unknown binary reference, the possible
    squared errors are q^2 and (1-q)^2. An unknown or nonexistent score
    has no observed Brier loss; assigning arbitrary hypothetical scores
    in [0,1] yields [0,1] as a missing-completion sensitivity bound.
    No unscored episode is silently imputed a score or counted as zero.
    """
    complete_losses = []
    known_score_bounds = []
    all_bounds = []
    scored = 0
    missing = 0
    bins = [[] for _ in range(len(BINS) - 1)]
    for row in rows:
        q = _score(row)
        labels = _outcomes(row)
        if q is None:
            missing += 1
            all_bounds.append((Fraction(0), Fraction(1)))
            continue
        scored += 1
        possibilities = [(q - y) ** 2 for y in labels]
        bounds = (min(possibilities), max(possibilities))
        known_score_bounds.append(bounds)
        all_bounds.append(bounds)
        if len(labels) == 1:
            complete_losses.append(possibilities[0])
        idx = min(len(bins) - 1, row["reported_risk_score_bp"] // 1000)
        bins[idx].append((q, labels))
    def avg_bounds(values):
        return [sum((r[j] for r in values), Fraction(0)) / len(values)
                for j in (0, 1)] if values else None
    reliability = []
    for i, entries in enumerate(bins):
        n = len(entries)
        reliability.append({
            "lower_score_bp_inclusive": BINS[i],
            "upper_score_bp": BINS[i + 1],
            "upper_bound_inclusive": i == len(bins) - 1,
            "known_committed_scores": n,
            "mean_score": sum((r[0] for r in entries), Fraction(0)) / n if n else None,
            "reference_event_rate_range": (
                [Fraction(sum(min(r[1]) for r in entries), n),
                 Fraction(sum(max(r[1]) for r in entries), n)] if n else None),
            "unknown_reference_count": sum(len(r[1]) != 1 for r in entries),
        })
    return {
        "valid_committed_score_count": scored,
        "missing_or_unavailable_score_count": missing,
        "complete_score_reference_pair_count": len(complete_losses),
        "complete_case_brier": (
            sum(complete_losses, Fraction(0)) / len(complete_losses)
            if complete_losses else None),
        "known_score_logical_brier_range": avg_bounds(known_score_bounds),
        "hypothetical_full_frame_completion_brier_range": avg_bounds(all_bounds),
        "missing_scores_assigned_actual_values": False,
        "fixed_reliability_bins_among_valid_scores": reliability,
        "calibration_established": False,
    }


def _summary(rows):
    possible = [_possibilities(row) for row in rows]
    n = len(rows)
    joint = []
    for y, category in CELLS:
        bounds = _count_bounds(possible, lambda a, b: (a, b) == (y, category))
        joint.append({
            "reference_label": "event" if y else "non_event",
            "screen_category": category, "count_range": list(bounds),
            "rate_range": _rate_range(bounds, n),
        })
    return {
        "registered_episodes": n,
        "declared_patient_groups": len({r["patient_group_key"] for r in rows}),
        "unresolved_reference_labels": sum(len(_outcomes(r)) > 1 for r in rows),
        "unresolved_screen_categories": sum(len(_categories(r)) > 1 for r in rows),
        "projection_status_counts": dict(sorted(Counter(
            r["prediction_projection_status"] for r in rows).items())),
        "joint_cell_logical_ranges": joint,
        "indicator_logical_ranges": _indicator_metrics(possible),
        "conditional_logical_ranges": _conditional_metrics(possible),
        "observed_complete_pair_descriptives": _known_pairs(rows),
        "score_descriptives": _brier(rows),
        "all_marginal_extrema_jointly_attainable_claimed": False,
        "independent_sampling_inference": False,
    }


def analyze(snapshot, expected_snapshot, locked, expected_protocol,
            events, expected_head, as_of):
    """Recompute the original as-of ledger report, then analyze screening.

    The primary descriptive view uses mature registered episodes only,
    irrespective of whether the output or reference is available. The
    all-registered view is provided separately with pending horizons.
    Site-window results are not standardized for population differences.
    Incomplete source-feed windows remain explicitly unverified.
    """
    source = report.analyze(snapshot, expected_snapshot, locked, expected_protocol,
                            events, expected_head, as_of)
    p = source["payload"]
    audit._require(p["prediction_projection_mode"] == "binary_screen",
                   "shadow protocol did not predeclare binary screening projection")
    rows = p["restricted_episode_results"]
    mature = [row for row in rows if row["outcome_horizon_elapsed"]]
    groups = defaultdict(list)
    for row in rows:
        groups[(row["site_id"], row["window_index"])].append(row)
    windows = []
    for row in p["site_window_inventory"]:
        subset = groups[(row["site_id"], row["window_index"])]
        mature_subset = [r for r in subset if r["outcome_horizon_elapsed"]]
        windows.append({
            "site_id": row["site_id"], "window_index": row["window_index"],
            "accrual_closed": row["accrual_closed"],
            "feed_count_and_roster_match_attested": (
                row["complete_feed_attestation_matches_count_and_roster"]),
            "all_outcome_horizons_elapsed": row["all_outcome_horizons_elapsed"],
            "administrative_gap_codes": row["administrative_gap_codes"],
            "mature_registered_frame": _summary(mature_subset),
            "pending_horizon_episodes": len(subset) - len(mature_subset),
        })
    return audit._seal(SCHEMA, audit._fraction({
        "shadow_report_sha256": source["sha256"], "protocol_sha256": expected_protocol,
        "component_snapshot_sha256": expected_snapshot, "head_sha256": expected_head,
        "as_of": as_of, "endpoint_id": p["endpoint_id"], "study_mode": p["study_mode"],
        "prediction_projection_protocol_sha256": p["prediction_projection_protocol_sha256"],
        "all_registered_frame": _summary(rows), "mature_registered_frame": _summary(mature),
        "pending_horizon_episodes": len(rows) - len(mature),
        "site_window_results": windows,
        "closed_window_feed_matches_attested": (
            p["all_closed_windows_have_matching_feed_attestations"]),
        "all_study_windows_closed": p["all_study_windows_closed"],
        "complete_source_roster_independently_verified": False,
        "projection_independently_recomputed": False,
        "actual_noninterference_verified": False,
        "cross_site_standardization_performed": False,
        "causal_ai_effect_established": False,
        "restricted_custodian_only": True, "publication_safe": False,
        "clinical_validation": False, "decision_grade": False,
        "deployment_authorized": False,
    }))


def verify_report(snapshot, expected_snapshot, locked, expected_protocol,
                  events, expected_head, as_of, supplied, expected_report):
    audit._open(supplied, SCHEMA, expected_report)
    rebuilt = analyze(snapshot, expected_snapshot, locked, expected_protocol,
                      events, expected_head, as_of)
    audit._require(audit._canonical(rebuilt) == audit._canonical(supplied),
                   "shadow screening report does not replay")
    return True
