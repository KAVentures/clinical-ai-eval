"""As-of shadow-study denominator, chronology and missing-outcome projection.

All rates are logical ranges on the declared registered episode frame, not
estimated clinical risk. A complete feed requires independently attested
source count AND exact roster commitment; the module cannot authenticate
source observations. No prediction is treated as a causal intervention.
"""
from collections import Counter, defaultdict
from fractions import Fraction

from . import oversight_audit as audit
from . import oversight_change_identity as identity
from . import oversight_shadow_protocol as protocol
from . import oversight_shadow_ledger as ledger

SCHEMA = "protected-shadow-report/1"
ROSTER_DOMAIN = "protected-shadow-window-roster/1"


def roster_commitment(protocol_sha, site_id, window_index, episode_keys):
    """Commit to the entire expected eligible opaque source roster.

    An independent custodian computes this from the source-of-truth
    exposure enumeration, not from the received event ledger. The local
    comparison detects disagreement; equality does not prove completeness.
    """
    expected = audit._digest(protocol_sha)
    site = audit._token(site_id)
    window = audit._integer(window_index, 0, protocol.MAX_WINDOWS - 1)
    keys = sorted(audit._digest(k) for k in audit._array(
        episode_keys, protocol.MAX_EPISODES))
    audit._require(len(keys) == len(set(keys)), "duplicate expected exposure key")
    return audit._hash(ROSTER_DOMAIN, [expected, site, window, keys])


def _reference(ep):
    source = ep["outcome_source"]
    if source is None:
        return "indeterminate", "outcome_source_missing", [], False
    if source["status"] == "unavailable":
        return "indeterminate", "outcome_source_unavailable", [], False
    if source["linkage"] != "verified_by_custodian":
        return "indeterminate", "outcome_linkage_unresolved", [], False
    reviews = list(ep["primary"].values())
    if len(reviews) != 2:
        return "indeterminate", "missing_primary", [], False
    a, b = reviews
    third = ep["adjudication"]
    if not all(r["blinded_attested"] for r in reviews + ([third] if third else [])):
        return "indeterminate", "reference_blinding_not_attested", [], False
    if a["label"] == b["label"] and a["label"] != "indeterminate":
        chosen = reviews
        label = a["label"]
        resolution = "primary_agreement"
    elif third is None:
        return "indeterminate", "adjudication_pending", [], False
    elif third["label"] == "indeterminate":
        return "indeterminate", "adjudication_indeterminate", [], False
    else:
        chosen = [third]
        label = third["label"]
        resolution = "third_review"
    times = sorted({r["endpoint_event_at"] for r in chosen if r["endpoint_event_at"]})
    discordant = len({r["endpoint_event_at"] for r in reviews
                      if r["label"] == "event"}) > 1
    return label, resolution, times, discordant


def _episode(ep, p, as_of):
    dates = protocol.deadlines(p, ep["exposed_at"])
    pred = ep["prediction"]
    source = ep["outcome_source"]
    label, resolution, event_times, discordant = _reference(ep)
    mature = as_of >= dates["outcome_due"]
    grace_elapsed = as_of >= dates["outcome_grace_end"]
    reasons = []
    if ep["observed_snapshot_sha256"] != p["component_snapshot_sha256"]:
        reasons.append("exposure_identity_mismatch")
    if pred is None:
        if as_of >= dates["prediction_due"]:
            reasons.append("prediction_missing_past_deadline")
        else:
            reasons.append("prediction_pending")
    else:
        if pred["status"] != "available":
            reasons.append("prediction_" + pred["status"])
        if pred["observed_snapshot_sha256"] != p["component_snapshot_sha256"]:
            reasons.append("prediction_identity_mismatch")
        if not pred["not_delivered_to_care_team_attested"]:
            reasons.append("prediction_non_delivery_not_attested")
        # A prediction timestamp alone is not sufficient. Its recorded
        # receipt must also predate the locked prediction deadline.
        pred_at = identity.timestamp(pred["predicted_at"])
        recorded = identity.timestamp(pred["recorded_at"])
        if pred_at > dates["prediction_due"] or recorded > dates["prediction_due"]:
            reasons.append("prediction_not_committed_by_deadline")
        earliest_sources = ep["outcome_source_history"] + ([source] if source else [])
        if any(recorded >= identity.timestamp(r["source_available_at"])
               for r in earliest_sources if r["status"] != "unavailable"):
            reasons.append("outcome_source_available_before_prediction_commit")
        if any(recorded >= identity.timestamp(t) for t in event_times):
            reasons.append("endpoint_event_before_or_at_prediction_commit")
    if ep["concerns"]:
        reasons.append("episode_concern_reported")
    projection_status = "not_requested"
    if p["prediction_projection_mode"] == "binary_screen":
        projection_status = "unknown"
        if pred is not None and not reasons:
            projection_status = "valid"
        elif pred is not None and pred["status"] in ("failed", "withheld") and (
                set(reasons) == {"prediction_" + pred["status"]}):
            projection_status = "known_unavailable"
    reference_at = None
    if label != "indeterminate":
        if resolution == "third_review":
            reference_at = ep["adjudication"]["recorded_at"]
        else:
            reference_at = max(r["recorded_at"] for r in ep["primary"].values())
    late_label = reference_at is not None and (
        identity.timestamp(reference_at) > dates["outcome_grace_end"])
    return {
        "episode_key": ep["episode_key"],
        "site_id": ep["site_id"], "window_index": ep["window"],
        "patient_group_key": ep["patient_group_key"],
        "exposed_at": ep["exposed_at"],
        "prediction_due": protocol.format_time(dates["prediction_due"]),
        "outcome_due": protocol.format_time(dates["outcome_due"]),
        "outcome_grace_end": protocol.format_time(dates["outcome_grace_end"]),
        "outcome_horizon_elapsed": mature,
        "outcome_grace_elapsed": grace_elapsed,
        "prediction_status": pred["status"] if pred else "not_recorded",
        "prediction_projection_status": projection_status,
        "reported_screen_category": pred["screen_category"] if pred else None,
        "reported_risk_score_bp": pred["risk_score_bp"] if pred else None,
        "projection_independently_recomputed": False,
        "prediction_committed_on_time_and_uncompromised_by_detected_gaps": (
            pred is not None and not reasons),
        "prediction_integrity_gaps": sorted(reasons),
        "reference_label": label,
        "reference_resolution": resolution,
        "reference_resolved_at": reference_at,
        "reference_resolved_after_grace": late_label,
        "reference_event_time_disagreement": discordant,
        "event_time_commitments": event_times,
        "outcome_source_status": source["status"] if source else "not_recorded",
        "outcome_linkage_status": source["linkage"] if source else "not_recorded",
        "prior_outcome_acquisitions": len(ep["outcome_source_history"]),
        "reference_accuracy_independently_verified": False,
        "patient_outcome_causally_attributed_to_prediction": False,
    }


def _logical(rows):
    n = len(rows)
    counts = Counter(r["reference_label"] for r in rows)
    event = counts["event"]
    nonevent = counts["non_event"]
    unknown = n - event - nonevent
    return {
        "registered_episodes": n, "known_reference_events": event,
        "known_reference_non_events": nonevent, "unknown_reference_labels": unknown,
        "logical_event_rate_range": (
            [Fraction(event, n), Fraction(event + unknown, n)] if n else None),
    }


def _window(state, site, index, rows, as_of):
    p = state.p
    d = protocol.window_deadlines(p, index)
    history = state.feeds.get((site["site_id"], index), [])
    feed = history[-1] if history else None
    keys = [r["episode_key"] for r in rows]
    local_roster = roster_commitment(state.expected, site["site_id"], index, keys)
    quota = site["window_expected_exposures"][index]
    complete = feed is not None and feed["state"] == "complete_attested"
    count = feed["source_expected_exposures"] if feed else None
    count_match = count == len(rows) if count is not None else None
    roster_match = (feed["roster_basis_sha256"] == local_roster
                    if complete else None)
    closed = as_of >= d["end"]
    all_mature = as_of >= d["all_outcomes_due"]
    grace_elapsed = as_of >= d["all_outcomes_grace_end"]
    feed_overdue = as_of >= d["feed_due"]
    feed_complete = bool(closed and complete and count_match and roster_match)
    reasons = []
    if not closed:
        reasons.append("accrual_window_open")
    if feed is None:
        reasons.append("feed_reconciliation_overdue" if feed_overdue
                       else "feed_reconciliation_pending")
    elif not complete:
        reasons.append("feed_incomplete_or_unavailable")
    if count_match is False:
        reasons.append("source_count_disagrees_with_registered_exposures")
    if roster_match is False:
        reasons.append("source_roster_disagrees_with_registered_exposures")
    if quota is not None and closed and count != quota:
        reasons.append("fixed_exposure_quota_not_reconciled")
    if not all_mature:
        reasons.append("not_all_outcome_horizons_elapsed")
    concerns = state.concerns.get((site["site_id"], index), [])
    if concerns:
        reasons.append("noninterference_or_identity_concern_reported")
    if any(r["prediction_integrity_gaps"] for r in rows):
        reasons.append("prediction_integrity_gaps_present")
    if any(r["reference_resolution"] == "reference_blinding_not_attested" for r in rows):
        reasons.append("reference_blinding_gap_present")
    if any(r["outcome_linkage_status"] in ("ambiguous", "unlinked") for r in rows):
        reasons.append("outcome_linkage_gap_present")
    mature_rows = [r for r in rows if r["outcome_horizon_elapsed"]]
    all_stats = _logical(rows)
    mature_stats = _logical(mature_rows)
    prediction_gaps = Counter(code for r in rows for code in r["prediction_integrity_gaps"])
    ref_states = Counter(r["reference_resolution"] for r in rows)
    link_states = Counter(r["outcome_linkage_status"] for r in rows)
    outcome_sources = Counter(r["outcome_source_status"] for r in rows)
    groups = {r["patient_group_key"] for r in rows}
    return {
        "site_id": site["site_id"], "window_index": index,
        "window_start": protocol.format_time(d["start"]),
        "window_end_exclusive": protocol.format_time(d["end"]),
        "feed_due": protocol.format_time(d["feed_due"]),
        "all_outcomes_due": protocol.format_time(d["all_outcomes_due"]),
        "all_outcomes_grace_end": protocol.format_time(d["all_outcomes_grace_end"]),
        "accrual_closed": closed, "all_outcome_horizons_elapsed": all_mature,
        "all_outcome_grace_periods_elapsed": grace_elapsed,
        "fixed_expected_exposure_quota": quota,
        "feed_status": feed["state"] if feed else "not_recorded",
        "feed_reconciliation_count": len(history),
        "feed_reconciliation_event_sha256s": [r["event_sha256"] for r in history],
        "source_expected_exposures": count,
        "source_count_matches_registered": count_match,
        "source_roster_matches_registered": roster_match,
        "registered_roster_sha256": local_roster,
        "complete_feed_attestation_matches_count_and_roster": feed_complete,
        "complete_eligible_denominator_independently_verified": False,
        "declared_patient_groups": len(groups),
        "repeated_episodes_within_window": len(rows) - len(groups),
        "registered_frame": all_stats,
        "mature_registered_frame": mature_stats,
        "pending_horizon_episodes": len(rows) - len(mature_rows),
        "overdue_unresolved_reference_episodes": sum(
            r["outcome_grace_elapsed"] and r["reference_label"] == "indeterminate"
            for r in rows),
        "resolved_reference_labels_after_grace": sum(
            r["reference_resolved_after_grace"] for r in rows),
        "prediction_integrity_gap_counts": dict(sorted(prediction_gaps.items())),
        "reference_resolution_counts": dict(sorted(ref_states.items())),
        "linkage_state_counts": dict(sorted(link_states.items())),
        "outcome_source_state_counts": dict(sorted(outcome_sources.items())),
        "reference_event_time_disagreements": sum(
            r["reference_event_time_disagreement"] for r in rows),
        "concern_count": len(concerns),
        "concern_categories": dict(sorted(Counter(r["category"] for r in concerns).items())),
        "full_attested_frame_event_rate_range": (
            all_stats["logical_event_rate_range"] if feed_complete and all_mature else None),
        "administrative_gap_codes": sorted(reasons),
        "clinical_safety_established": False,
    }


def analyze(snapshot, expected_snapshot, locked, expected_protocol,
            events, expected_head, as_of):
    """Reconstruct an as-of report from the exact externally pinned prefix.

    Supply only events present at the requested analysis time. A later
    event must not be used retrospectively to improve an earlier report.
    This is a retrospective replay of attested chronology, not proof that
    an external timestamp, source record, or noninterference was genuine.
    """
    state = ledger.replay(snapshot, expected_snapshot, locked, expected_protocol,
                          events, expected_head)
    now = identity.timestamp(as_of)
    audit._require(now >= state.last_at, "as-of precedes pinned ledger prefix")
    rows = [_episode(ep, state.p, now) for _, ep in sorted(state.episodes.items())]
    by_window = defaultdict(list)
    for row in rows:
        by_window[(row["site_id"], row["window_index"])].append(row)
    windows = []
    for site in state.p["sites"]:
        for index in range(state.p["windows"]):
            windows.append(_window(state, site, index,
                                   by_window[(site["site_id"], index)], now))
    # Global patient-group uniqueness is not guaranteed by separate site
    # counts. The opaque common grouping key must be correctly generated
    # under an externally approved protocol.
    group_sites = defaultdict(set)
    for row in rows:
        group_sites[row["patient_group_key"]].add(row["site_id"])
    closed = [r for r in windows if r["accrual_closed"]]
    mature = [r for r in rows if r["outcome_horizon_elapsed"]]
    all_reconciled = bool(closed and all(
        r["complete_feed_attestation_matches_count_and_roster"] for r in closed))
    all_mature = bool(closed and all(r["all_outcome_horizons_elapsed"] for r in closed))
    return audit._seal(SCHEMA, audit._fraction({
        "protocol_sha256": expected_protocol, "component_snapshot_sha256": expected_snapshot,
        "head_sha256": expected_head, "event_count": state.count,
        "as_of": as_of, "study_mode": state.p["mode"], "endpoint_id": state.p["endpoint_id"],
        "scope_sha256": state.p["scope_sha256"],
        "prediction_projection_mode": state.p["prediction_projection_mode"],
        "prediction_projection_protocol_sha256": state.p["prediction_projection_protocol_sha256"],
        "registered_frame": _logical(rows),
        "mature_registered_frame": _logical(mature),
        "declared_patient_groups": len(group_sites),
        "repeated_episode_count": len(rows) - len(group_sites),
        "cross_site_repeated_patient_groups": sum(len(s) > 1 for s in group_sites.values()),
        "site_window_inventory": windows,
        "site_window_count": len(windows), "closed_site_window_count": len(closed),
        "all_closed_windows_have_matching_feed_attestations": all_reconciled,
        "all_closed_window_outcome_horizons_elapsed": all_mature,
        "all_study_windows_closed": len(closed) == len(windows),
        "window_gap_counts": dict(sorted(Counter(
            code for window in windows for code in window["administrative_gap_codes"]).items())),
        "concern_event_count": sum(map(len, state.concerns.values())),
        "restricted_episode_results": rows,
        "restricted_custodian_only": True, "publication_safe": False,
        "source_records_independently_verified": False,
        "patient_independence_established": False,
        "actual_noninterference_verified": False,
        "causal_ai_effect_established": False,
        "clinical_validation": False, "decision_grade": False,
        "deployment_authorized": False,
    }))


def verify_report(snapshot, expected_snapshot, locked, expected_protocol,
                  events, expected_head, as_of, report, expected_report):
    audit._open(report, SCHEMA, expected_report)
    rebuilt = analyze(snapshot, expected_snapshot, locked, expected_protocol,
                      events, expected_head, as_of)
    audit._require(audit._canonical(rebuilt) == audit._canonical(report),
                   "shadow report does not replay")
    return True
