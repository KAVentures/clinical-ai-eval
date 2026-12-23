"""Frozen research-only prospective shadow surveillance protocol.

This sidecar is independent of the native operational monitor. It accepts
only opaque research commitments and does not ingest clinical records,
operate a live system, attest actual clinician blinding, or grant access.
An independently approved protocol, lawful local custody, episode roster
and clinical endpoint definition remain necessary outside this software.
"""
from datetime import timedelta

from . import oversight_audit as audit
from . import oversight_change_identity as identity

SCHEMA = "protected-shadow-protocol/1"
MAX_SITES = 30
MAX_WINDOWS = 104
MAX_WINDOW_DAYS = 31
MAX_EPISODES = 20000
MAX_ACTORS = 120
MAX_HORIZON_SECONDS = 366 * 86400
SITE_ROLES = ("exposure_custodian", "prediction_custodian",
              "outcome_custodian", "primary_a", "primary_b",
              "adjudicator", "feed_reconciler")
MODES = frozenset(("synthetic_rehearsal", "approved_shadow_research"))
PROJECTION_MODES = frozenset(("opaque", "binary_screen"))
MAX_DATE = "9980-01-01T00:00:00Z"


def _site(raw):
    audit._fields(raw, ("site_id", "site_scope_sha256",
                        "population_sha256", "governance_sha256",
                        "roster_protocol_sha256", "feed_protocol_sha256",
                        "actors", "window_expected_exposures"),
                  "invalid shadow site")
    actors = audit._fields(raw["actors"], SITE_ROLES, "invalid shadow site roles")
    actors = {name: audit._token(actors[name]) for name in SITE_ROLES}
    audit._require(len(set(actors.values())) == len(actors),
                   "site roles must be segregated")
    return {
        "site_id": audit._token(raw["site_id"]),
        "site_scope_sha256": audit._digest(raw["site_scope_sha256"]),
        "population_sha256": audit._digest(raw["population_sha256"]),
        "governance_sha256": audit._digest(raw["governance_sha256"]),
        "roster_protocol_sha256": audit._digest(raw["roster_protocol_sha256"]),
        "feed_protocol_sha256": audit._digest(raw["feed_protocol_sha256"]),
        "actors": actors,
        "window_expected_exposures": raw["window_expected_exposures"],
    }


def freeze(snapshot, expected_snapshot, spec):
    """Lock shadow chronology, endpoint, site roles and expected quotas.

    A quota is an optional prespecified fixed exposure count, not the
    observed number of patients. An absent quota does not remove a
    site/window from the denominator inventory. The study is noninterventional:
    predictions must not influence patient management under its external
    protocol. The operator must independently enforce this property.
    No approval or consent is established by supplying a digest.
    """
    base = identity.verify(snapshot, expected_snapshot)
    audit._fields(spec, ("study_id", "mode", "scope_sha256",
                         "endpoint_id", "endpoint_definition_sha256",
                         "reference_protocol_sha256", "governance_sha256",
                         "noninterference_protocol_sha256",
                         "linkage_protocol_sha256", "independent_unit_protocol_sha256",
                         "start_at", "window_days", "windows",
                         "outcome_horizon_seconds", "outcome_grace_seconds",
                         "prediction_deadline_seconds", "feed_grace_seconds",
                         "prediction_projection_mode", "prediction_projection_protocol_sha256",
                         "sites", "shadow_no_influence_attested"),
                  "invalid shadow protocol")
    mode = spec["mode"]
    audit._require(isinstance(mode, str) and mode in MODES, "invalid study mode")
    audit._require(spec["shadow_no_influence_attested"] is True,
                   "shadow no-influence attestation required")
    projection = spec["prediction_projection_mode"]
    audit._require(isinstance(projection, str) and projection in PROJECTION_MODES,
                   "invalid prediction projection mode")
    scope = audit._digest(spec["scope_sha256"])
    audit._require(scope == base["scope_sha256"], "snapshot scope mismatch")
    audit._require(not base["unresolved_roles"], "unresolved component identity")
    start = identity.timestamp(spec["start_at"])
    audit._require(start >= identity.timestamp(base["observed_at"]) and
                   start <= identity.timestamp(MAX_DATE),
                   "invalid shadow study start")
    days = audit._integer(spec["window_days"], 1, MAX_WINDOW_DAYS)
    nwin = audit._integer(spec["windows"], 1, MAX_WINDOWS)
    horizon = audit._integer(spec["outcome_horizon_seconds"], 1, MAX_HORIZON_SECONDS)
    grace = audit._integer(spec["outcome_grace_seconds"], 0, MAX_HORIZON_SECONDS)
    prediction = audit._integer(spec["prediction_deadline_seconds"], 0, horizon - 1)
    feed_grace = audit._integer(spec["feed_grace_seconds"], 0, MAX_HORIZON_SECONDS)
    sites = [_site(r) for r in audit._array(spec["sites"], MAX_SITES, 1)]
    sites.sort(key=lambda r: r["site_id"])
    audit._require(len({r["site_id"] for r in sites}) == len(sites),
                   "duplicate shadow site")
    all_actors = [actor for site in sites for actor in site["actors"].values()]
    audit._require(len(all_actors) <= MAX_ACTORS and
                   len(set(all_actors)) == len(all_actors),
                   "site actor identities must be disjoint")
    known_total = 0
    for site in sites:
        quotas = audit._array(site["window_expected_exposures"], nwin, nwin)
        site["window_expected_exposures"] = [
            None if n is None else audit._integer(n, 1, MAX_EPISODES)
            for n in quotas]
        known_total += sum(n for n in quotas if n is not None)
    audit._require(known_total <= MAX_EPISODES, "planned exposure quotas exceed limit")
    end = start + timedelta(days=days * nwin)
    return audit._seal(SCHEMA, {
        "study_id": audit._token(spec["study_id"]), "mode": mode,
        "scope_sha256": scope, "component_snapshot_sha256": expected_snapshot,
        "endpoint_id": audit._token(spec["endpoint_id"]),
        "endpoint_definition_sha256": audit._digest(spec["endpoint_definition_sha256"]),
        "reference_protocol_sha256": audit._digest(spec["reference_protocol_sha256"]),
        "governance_sha256": audit._digest(spec["governance_sha256"]),
        "noninterference_protocol_sha256": audit._digest(spec["noninterference_protocol_sha256"]),
        "linkage_protocol_sha256": audit._digest(spec["linkage_protocol_sha256"]),
        "independent_unit_protocol_sha256": audit._digest(spec["independent_unit_protocol_sha256"]),
        "start_at": spec["start_at"], "window_days": days, "windows": nwin,
        "end_at_exclusive": format_time(end),
        "outcome_horizon_seconds": horizon, "outcome_grace_seconds": grace,
        "prediction_deadline_seconds": prediction, "feed_grace_seconds": feed_grace,
        "prediction_projection_mode": projection,
        "prediction_projection_protocol_sha256": audit._digest(
            spec["prediction_projection_protocol_sha256"]),
        "sites": sites, "shadow_no_influence_attested": True,
        "external_governance_verified": False, "actual_noninterference_verified": False,
        "clinical_validation": False, "decision_grade": False,
        "deployment_authorized": False,
    })


def format_time(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def verify(snapshot, expected_snapshot, protocol, expected_protocol):
    p = audit._open(protocol, SCHEMA, expected_protocol)
    keys = ("study_id", "mode", "scope_sha256", "endpoint_id",
            "endpoint_definition_sha256", "reference_protocol_sha256",
            "governance_sha256", "noninterference_protocol_sha256",
            "linkage_protocol_sha256", "independent_unit_protocol_sha256",
            "start_at", "window_days", "windows", "outcome_horizon_seconds",
            "outcome_grace_seconds", "prediction_deadline_seconds",
            "feed_grace_seconds", "prediction_projection_mode",
            "prediction_projection_protocol_sha256", "sites", "shadow_no_influence_attested")
    audit._require(isinstance(p, dict) and all(k in p for k in keys),
                   "invalid shadow protocol envelope")
    rebuilt = freeze(snapshot, expected_snapshot, {k: p[k] for k in keys})
    audit._require(audit._canonical(rebuilt) == audit._canonical(protocol),
                   "shadow protocol does not replay")
    return p


def window(p, index):
    index = audit._integer(index, 0, p["windows"] - 1)
    start = identity.timestamp(p["start_at"]) + timedelta(days=index * p["window_days"])
    return start, start + timedelta(days=p["window_days"])


def locate(p, exposure_at):
    at = identity.timestamp(exposure_at)
    start = identity.timestamp(p["start_at"])
    end = identity.timestamp(p["end_at_exclusive"])
    audit._require(start <= at < end, "exposure outside locked accrual window")
    return (at - start).days // p["window_days"]


def deadlines(p, exposure_at):
    at = identity.timestamp(exposure_at)
    due = at + timedelta(seconds=p["outcome_horizon_seconds"])
    return {
        "prediction_due": at + timedelta(seconds=p["prediction_deadline_seconds"]),
        "outcome_due": due,
        "outcome_grace_end": due + timedelta(seconds=p["outcome_grace_seconds"]),
    }


def window_deadlines(p, index):
    start, end = window(p, index)
    return {
        "start": start, "end": end,
        "feed_due": end + timedelta(seconds=p["feed_grace_seconds"]),
        # Exclusive endpoint of accrual plus horizon and grace. This is
        # deliberately conservative for exposures earlier in the window.
        "all_outcomes_due": end + timedelta(seconds=p["outcome_horizon_seconds"]),
        "all_outcomes_grace_end": end + timedelta(
            seconds=p["outcome_horizon_seconds"] + p["outcome_grace_seconds"]),
    }
