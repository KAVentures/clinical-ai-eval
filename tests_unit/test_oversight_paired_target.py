"""Matched target version protected sampling and reference replay tests."""
import copy
import hashlib
from fractions import Fraction
from itertools import combinations, product

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_change_identity as identity
from caeval import oversight_finite_population as finite
from caeval import oversight_paired_target as paired

SEED = "21" * 32
KEY = "98" * 32


def d(s):
    return hashlib.sha256(s.encode("ascii")).hexdigest()


def snapshot_spec(version):
    return {"snapshot_id": version, "scope_sha256": d("scope:" + version),
            "observed_at": "2026-01-01T00:00:00Z" if version == "old"
            else "2026-01-02T00:00:00Z", "observer_id": "custodian",
            "components": [
                {"role": role, "state": "observed",
                 "content_sha256": d("content:" + role +
                                     (version if role == "target_model_revision" else "")),
                 "source_sha256": d("observation:" + role + version)}
                for role in sorted(identity.ROLES)]}


def make_base(census=False):
    frame = [{"unit_id": "u%d" % i, "source_sha256": d("case:%d" % i),
              "stratum_id": "a" if i < 4 else "b", "priority": i * 100,
              "estimated_review_seconds": 30} for i in range(8)]
    return audit.freeze({
        "study_id": "matched-synthetic", "scope_sha256": d("comparison-protocol"),
        "endpoint_id": "synthetic-harm", "frame": frame,
        "strata": [{"stratum_id": key, "sample_size": 4 if census else 2}
                   for key in ("a", "b")], "discovery_budget": 0 if census else 2,
        "seed_commitment": audit.seed_commitment(SEED),
        "alpha_basis_points": 500, "ceiling_basis_points": 2500,
        "primary_reviewers": ["p1", "p2"], "adjudicator": "p3",
    })


def settings(plan, key=KEY):
    rows = []
    for r in plan["payload"]["frame"]:
        uid = r["unit_id"]
        rows.append({"unit_id": uid, "case_source_sha256": r["source_sha256"],
                     **{arm: {"status": "available",
                              "output_sha256": d("output:" + arm + ":" + uid),
                              "provenance_sha256": d("provenance:" + arm + ":" + uid)}
                        for arm in paired.ARM_NAMES}})
    return {"comparison_id": "target-pair", "comparison_protocol_sha256": d("comparison-protocol"),
            "blinding_key_commitment": paired.key_commitment(key),
            "candidate_minus_baseline_margin_bp": 0, "new_event_ceiling_bp": 1250,
            "rows": rows}


def context(census=False, transform=None, key=KEY):
    base = make_base(census)
    old, new = identity.freeze(snapshot_spec("old")), identity.freeze(snapshot_spec("new"))
    spec = settings(base, key)
    if transform is not None:
        transform(spec)
    lock = paired.freeze(base, base["sha256"], old, old["sha256"], new,
                         new["sha256"], spec)
    draw = audit.draw(base, base["sha256"], SEED)
    return (base, base["sha256"], draw, draw["sha256"], old, old["sha256"],
            new, new["sha256"], lock, lock["sha256"], key)


def resolve(args, reader="p1", reviews=None):
    rows = [] if reviews is None else reviews
    packet = paired.packet(*args, reader, rows)
    resolved = paired.resolve_packet(*args, reader, rows, packet, packet["sha256"])
    return packet["payload"], resolved["payload"]["source_records"]


def reviews(args, truth=None, missing=()):
    truth = truth or {}
    _, sources = resolve(args)
    return [{"unit_id": row["unit_id"], "source_sha256": row["source_sha256"],
             "draw_sha256": args[3], "reviewer_id": reader,
             "label": truth.get((row["pair_id"], row["arm"]), "non_event"),
             "duration_seconds": 30}
            for row in sources for reader in ("p1", "p2")
            if (row["pair_id"], row["arm"]) not in missing]


def frac(raw):
    return Fraction(raw["numerator"], raw["denominator"])


def interval(raw):
    return tuple(frac(v) for v in raw)


def endpoints(out):
    return {r["endpoint"]: interval(r["simultaneous_rate_range"])
            for r in out["endpoint_bounds"]}


def test_paired_packet_has_no_case_pair_or_arm_metadata():
    args = context()
    packet, sources = resolve(args)
    selected, discovery = audit._selection(args[2]["payload"])
    assert len(packet["assignments"]) == 2 * len(selected | discovery)
    assert all(set(r) == {"unit_id", "source_sha256"} for r in packet["assignments"])
    assert all(r["unit_id"] not in selected | discovery for r in packet["assignments"])
    assert {r["pair_id"] for r in sources} == selected | discovery
    assert {r["arm"] for r in sources} == set(paired.ARM_NAMES)
    assert len({r["unit_id"] for r in sources}) == len(sources)
    assert len({r["source_sha256"] for r in sources}) == len(sources)
    assert all(r["source_sha256"] != r["case_source_sha256"] and
               r["source_sha256"] != r["output_sha256"] for r in sources)
    assert paired.packet(*args, "p3", [])["payload"]["assignments"] == []


def test_census_exact_transition_and_signed_risk_difference():
    args = context(census=True)
    truth = {
        ("u0", "baseline"): "event", ("u0", "candidate"): "event",
        ("u1", "baseline"): "event", ("u2", "baseline"): "event",
        ("u3", "candidate"): "event",
    }
    rows = reviews(args, truth)
    report = paired.analyze(*args, rows)
    out = report["payload"]
    assert out["eligible_independent_pairs"] == 8
    assert out["probability"]["fully_resolved_pairs"] == 8
    assert out["submitted_arm_reviews"] == 32
    assert endpoints(out) == {
        "baseline_event": (Fraction(3, 8),) * 2,
        "candidate_event": (Fraction(2, 8),) * 2,
        "new_event": (Fraction(1, 8),) * 2,
        "repaired_event": (Fraction(2, 8),) * 2,
        "both_event": (Fraction(1, 8),) * 2,
    }
    assert interval(out["candidate_minus_baseline_simultaneous_intersection"]) == (
        Fraction(-1, 8), Fraction(-1, 8))
    assert interval(out["candidate_minus_baseline_estimate_range"]) == (
        Fraction(-1, 8), Fraction(-1, 8))
    assert out["arithmetic_status"] == "all_prespecified_arithmetic_bounds_at_or_below_ceilings"
    assert not out["deployment_authorized"]
    assert paired.verify_report(*args, rows, report, report["sha256"])


def test_missing_output_and_missing_primary_remain_unresolved_pairs():
    def unavailable(spec):
        spec["rows"][0]["candidate"].update(status="unavailable", output_sha256=None)
    args = context(census=True, transform=unavailable)
    p, sources = resolve(args)
    assert len(p["assignments"]) == 15
    assert not any(r["pair_id"] == "u0" and r["arm"] == "candidate" for r in sources)
    rows = reviews(args, {("u0", "baseline"): "non_event"},
                   missing=[("u1", "candidate")])
    out = paired.analyze(*args, rows)["payload"]
    assert out["probability"]["unresolved_pairs"] == 2
    assert out["probability"]["arm_resolution_states"]["candidate"]["output_unavailable"] == 1
    assert out["probability"]["arm_resolution_states"]["candidate"]["missing_primary"] == 1
    assert endpoints(out)["candidate_event"] == (Fraction(0), Fraction(1, 4))
    assert endpoints(out)["new_event"] == (Fraction(0), Fraction(1, 4))
    assert interval(out["candidate_minus_baseline_estimate_range"]) == (0, Fraction(1, 4))


def test_third_review_is_arm_specific_and_cannot_replace_missing_primary():
    args = context(census=True)
    _, sources = resolve(args)
    a = next(r for r in sources if r["pair_id"] == "u0" and r["arm"] == "baseline")
    b = next(r for r in sources if r["pair_id"] == "u0" and r["arm"] == "candidate")
    rows = reviews(args)
    next(r for r in rows if r["unit_id"] == a["unit_id"] and
         r["reviewer_id"] == "p1")["label"] = "event"
    rows = [r for r in rows if not (r["unit_id"] == b["unit_id"] and r["reviewer_id"] == "p2")]
    packet = paired.packet(*args, "p3", rows)["payload"]
    assert [r["unit_id"] for r in packet["assignments"]] == [a["unit_id"]]
    third = {"unit_id": a["unit_id"], "source_sha256": a["source_sha256"],
             "draw_sha256": args[3], "reviewer_id": "p3",
             "label": "event", "duration_seconds": 60}
    out = paired.analyze(*args, rows + [third])["payload"]
    result = next(r for r in out["reference_resolution"] if r["pair_id"] == "u0")
    assert result["baseline"] == {"label": "event", "resolution": "third_review"}
    assert result["candidate"] == {"label": "indeterminate", "resolution": "missing_primary"}
    with pytest.raises(audit.AuditError):
        paired.analyze(*args, rows + [dict(third, unit_id=b["unit_id"],
                                         source_sha256=b["source_sha256"])])


def test_discovery_does_not_change_probability_inference():
    args = context()
    probability, discovery = audit._selection(args[2]["payload"])
    only_probability = reviews(args, missing=[(u, arm) for u in discovery for arm in paired.ARM_NAMES])
    all_rows = reviews(args, {(u, "candidate"): "event" for u in discovery})
    x = paired.analyze(*args, only_probability)["payload"]
    y = paired.analyze(*args, all_rows)["payload"]
    assert endpoints(x) == endpoints(y)
    assert x["candidate_minus_baseline_simultaneous_intersection"] == (
        y["candidate_minus_baseline_simultaneous_intersection"])
    assert y["discovery"]["fully_resolved_pairs"] == len(discovery)
    assert x["probability"] == y["probability"]
    assert not y["discovery_used_for_probability_inference"]


def test_same_arm_output_content_still_has_distinct_opaque_assignments():
    def same(spec):
        spec["rows"][0]["candidate"]["output_sha256"] = spec["rows"][0]["baseline"]["output_sha256"]
    args = context(census=True, transform=same)
    _, sources = resolve(args)
    records = [r for r in sources if r["pair_id"] == "u0"]
    assert records[0]["output_sha256"] == records[1]["output_sha256"]
    assert records[0]["unit_id"] != records[1]["unit_id"]
    assert records[0]["source_sha256"] != records[1]["source_sha256"]


@pytest.mark.parametrize("role", sorted(paired.COMPARABLE_ROLES))
def test_comparison_rejects_changed_clinical_or_study_definition(role):
    base = make_base()
    old = identity.freeze(snapshot_spec("old"))
    changed = snapshot_spec("new")
    next(r for r in changed["components"] if r["role"] == role)["content_sha256"] = d("changed")
    new = identity.freeze(changed)
    with pytest.raises(audit.AuditError, match="matched comparison"):
        paired.freeze(base, base["sha256"], old, old["sha256"], new, new["sha256"],
                      settings(base))


@pytest.mark.parametrize("mutate", [
    lambda s: s["rows"].pop(),
    lambda s: s["rows"][0].update(case_source_sha256=d("different-case")),
    lambda s: s["rows"][0]["baseline"].update(status="unavailable"),
    lambda s: s["rows"][0]["candidate"].update(output_sha256=None),
    lambda s: s.update(comparison_protocol_sha256=d("wrong-protocol")),
    lambda s: s.update(candidate_minus_baseline_margin_bp=10001),
    lambda s: s.update(new_event_ceiling_bp=True),
])
def test_bad_frozen_paired_output_inventory_rejected(mutate):
    with pytest.raises(audit.AuditError):
        context(transform=mutate)


def test_revealed_seed_cannot_be_used_as_blinding_key():
    args = context(key=SEED)
    with pytest.raises(audit.AuditError, match="blinding key must differ"):
        paired.packet(*args, "p1", [])


def test_packet_resolution_checks_stale_pin_key_and_current_assignment():
    args = context()
    packet = paired.packet(*args, "p1", [])
    rows = reviews(args)
    with pytest.raises(audit.AuditError, match="stale"):
        paired.resolve_packet(*args, "p1", rows, packet, packet["sha256"])
    with pytest.raises(audit.AuditError):
        paired.packet(*args[:-1], "22" * 32, "p1", [])
    with pytest.raises(audit.AuditError):
        paired.resolve_packet(*args, "p1", [], packet, "0" * 64)
    forged = audit._seal(paired.PACKET_SCHEMA, dict(packet["payload"], reviewer_id="p2"))
    with pytest.raises(audit.AuditError):
        paired.resolve_packet(*args, "p1", [], forged, forged["sha256"])


@pytest.mark.parametrize("N", range(1, 7))
def test_exact_joint_indicator_intervals_exhaustive_small_frames(N):
    labels = {i: {"baseline": ("event" if i % 2 else "non_event", "known"),
                  "candidate": ("event" if i % 3 else "non_event", "known")}
              for i in range(N)}
    alpha = Fraction(1, 10)
    tail = alpha / (2 * len(paired.ENDPOINTS))
    true = {endpoint: sum(paired._paired_values(labels[i], endpoint)[0]
                          for i in labels) for endpoint in paired.ENDPOINTS}
    for n in range(1, N + 1):
        samples = list(combinations(range(N), n))
        misses = 0
        for sample in samples:
            cells = {endpoint: paired._count_bounds(N, sample, labels, endpoint, tail)
                     for endpoint in paired.ENDPOINTS}
            misses += any(not cell["lower_count"] <= true[ep] <= cell["upper_count"]
                          for ep, cell in cells.items())
        assert Fraction(misses, len(samples)) <= alpha


@pytest.mark.parametrize("left,right", list(product(
    ("event", "non_event", "indeterminate"), repeat=2)))
def test_partial_pair_indicator_range_matches_all_possible_binary_completions(left, right):
    labels = {"baseline": (left, "test"), "candidate": (right, "test")}
    possible = [(x, y) for x, y in product((0, 1), repeat=2)
                if (left == "indeterminate" or x == int(left == "event")) and
                   (right == "indeterminate" or y == int(right == "event"))]
    for ep in paired.ENDPOINTS:
        values = [paired._indicator(ep, x, y) for x, y in possible]
        assert paired._paired_values(labels, ep) == (min(values), max(values))
    changes = [y - x for x, y in possible]
    assert paired._signed_values(labels) == (min(changes), max(changes))


def test_resealed_report_cannot_add_clinical_authority():
    args = context()
    rows = reviews(args)
    report = paired.analyze(*args, rows)
    forged = audit._seal(paired.REPORT_SCHEMA,
                         dict(report["payload"], deployment_authorized=True))
    with pytest.raises(audit.AuditError, match="replay"):
        paired.verify_report(*args, rows, forged, forged["sha256"])
