"""Native institutional audit and independent reference-accounting oracle.

All records are fictional synthetic fixtures. The test verifies the
existing native account/ledger/qualification paths and exact arithmetic;
it does not authenticate clinical sources or qualify an evaluator.
"""
from __future__ import annotations

import copy
from collections import Counter
from fractions import Fraction
from math import comb

import pytest

from caeval import institution_access as access
from caeval import oversight_audit as audit
from caeval import oversight_native_audit as native
from caeval import oversight_study_ledger as ledger
from tests_unit.test_oversight_native_audit import (
    SEED, d, make_workspace, study_id, head, status, finish,
)

LABELS = ("event", "non_event", "indeterminate")
CATEGORIES = ("event", "non_event", "abstain")


@pytest.fixture(scope="module")
def native_workspace(tmp_path_factory):
    return make_workspace(tmp_path_factory.mktemp("issue160-native-audit-oracle") / "workspace")


def ratio(value):
    return Fraction(value["numerator"], value["denominator"])


def plan_for(name, census=False):
    """Two distinct strata and complete prespecified independent units."""
    frame = [
        {"unit_id": "u%02d" % i, "source_sha256": d(name + ":source:" + str(i)),
         "stratum_id": "first" if i < 7 else "second",
         "priority": (i * 13 + 7) % 17, "estimated_review_seconds": 25 + i}
        for i in range(12)
    ]
    return audit.freeze({
        "study_id": name, "scope_sha256": d(name + ":scope"),
        "endpoint_id": "synthetic-harm", "frame": frame,
        "strata": [{"stratum_id": "first", "sample_size": 7 if census else 4},
                   {"stratum_id": "second", "sample_size": 5 if census else 3}],
        "discovery_budget": 0 if census else 2,
        "seed_commitment": audit.seed_commitment(SEED),
        "alpha_basis_points": 500, "ceiling_basis_points": 1000,
        "primary_reviewers": ["a", "b"], "adjudicator": "c",
    })


def screen(plan, profile):
    result = []
    for i, unit in enumerate(plan["payload"]["frame"]):
        category = "non_event" if profile == "all-negative" else CATEGORIES[i % 3]
        result.append({"unit_id": unit["unit_id"], "source_sha256": unit["source_sha256"],
                       "screening_output": category})
    return result


def selections(draw):
    p = draw["payload"]
    probability = {key for stratum in p["audit"] for key in stratum["unit_ids"]}
    discovery = set(p["discovery_unit_ids"])
    assert not probability & discovery
    return probability, discovery


def tail(N, n, K, k):
    """Direct integer sum, independent of production recurrence/inversion."""
    lower = max(0, n - (N - K))
    upper = min(k, n, K)
    numerator = sum(comb(K, x) * comb(N - K, n - x)
                    for x in range(lower, upper + 1))
    return Fraction(numerator, comb(N, n))


def exact_upper(N, n, k, alpha):
    # Enumerate the confidence set instead of binary searching it.
    return max(K for K in range(N + 1) if tail(N, n, K, k) > alpha)


def bounds_oracle(plan, draw, labels):
    alpha = Fraction(plan["payload"]["alpha_basis_points"], 10000)
    p = draw["payload"]
    strata = []
    total_n = total_N = conservative = optimistic = known = missing = 0
    low = high = Fraction(0)
    for row in p["audit"]:
        N, n = row["population"], row["sample_size"]
        c = Counter(labels[key] for key in row["unit_ids"])
        k, u = c["event"], c["indeterminate"]
        a = alpha / len(p["audit"])
        hi, lo = exact_upper(N, n, k + u, a), exact_upper(N, n, k, a)
        strata.append({
            "stratum_id": row["stratum_id"], "population": N, "sampled": n,
            "known_events": k, "unknown": u, "known_non_events": n - k - u,
            "inclusion_probability": Fraction(n, N),
            "weighted_estimated_events_low": Fraction(N * k, n),
            "weighted_estimated_events_high": Fraction(N * (k + u), n),
            "optimistic_upper_events": lo, "conservative_upper_events": hi,
        })
        total_n += n
        total_N += N
        known += k
        missing += u
        conservative += hi
        optimistic += lo
        low += Fraction(N * k, n)
        high += Fraction(N * (k + u), n)
    return {
        "population": total_N, "sampled": total_n, "known_events": known, "unknown": missing,
        "alpha": alpha, "per_stratum_alpha": alpha / len(strata),
        "estimated_rate_low": low / total_N, "estimated_rate_high": high / total_N,
        "estimate_if_complete": None if missing else low / total_N,
        "optimistic_upper_rate": Fraction(optimistic, total_N),
        "conservative_upper_rate": Fraction(conservative, total_N),
        "conservative_upper_events": conservative,
        "deterministic_known_event_rate": Fraction(known, total_N),
        "deterministic_maximum_event_rate": Fraction(total_N - total_n + known + missing, total_N),
        "strata": strata,
    }


def serialized_fractions(value):
    if isinstance(value, Fraction):
        return {"numerator": value.numerator, "denominator": value.denominator}
    if isinstance(value, dict):
        return {k: serialized_fractions(v) for k, v in value.items()}
    if isinstance(value, list):
        return [serialized_fractions(v) for v in value]
    return value


def reference_design(draw, mode):
    """Explicit synthetic verdict schedule, not an actual clinical reference."""
    p, disc = selections(draw)
    ordered = sorted(p)
    selected = p | disc
    a = dict.fromkeys(selected, "non_event")
    b = dict(a)
    c = {}
    if mode == "dispute":
        # Both submitted primaries disagree; adjudication supplies an event.
        a[ordered[0]] = "event"
        c[ordered[0]] = "event"
    elif mode == "missing":
        # Different missingness mechanisms must remain visible.
        del b[ordered[0]]
        a[ordered[1]] = "event"  # adjudicator never submits this one
        a[ordered[2]] = b[ordered[2]] = "indeterminate"
        c[ordered[2]] = "indeterminate"
    elif mode == "discovery":
        for unit in disc:
            a[unit] = b[unit] = "event"
    elif mode == "census":
        for unit in ordered[::4]:
            a[unit] = b[unit] = "event"
    elif mode != "zero":
        raise AssertionError("unknown synthetic mode")
    return {"a": a, "b": b, "c": c}


def expected_reference(selected, design):
    result = {}
    for unit in selected:
        left, right = design["a"].get(unit), design["b"].get(unit)
        third = design["c"].get(unit)
        if left is None or right is None:
            result[unit] = ("indeterminate", "missing_primary")
        elif left == right and left != "indeterminate":
            result[unit] = (left, "concordant_primary")
        elif third is None:
            result[unit] = ("indeterminate", "awaiting_adjudication")
        elif third == "indeterminate":
            result[unit] = (third, "indeterminate_adjudication")
        else:
            result[unit] = (third, "third_review")
    return result


def assert_qualification_counts(report, plan, draw, screening, expected):
    p = report["payload"]
    probability, discovery = selections(draw)
    outputs = {row["unit_id"]: row["screening_output"] for row in screening}
    frame = plan["payload"]["frame"]
    labels = {key: pair[0] for key, pair in expected.items()}
    assert p["eligible_units"] == len(frame)
    assert p["probability_reviewed_units"] == len(probability)
    assert p["discovery_reviewed_units"] == len(discovery)
    assert p["probability_unknown_reference"] == sum(labels[u] == "indeterminate" for u in probability)
    assert ratio(p["per_direction_category_stratum_alpha"]) == Fraction(1, 240)
    assert p["discovery_used_for_probability_inference"] is False
    assert p["clinically_qualified"] is False
    assert p["decision_grade"] is False and p["deployment_authorized"] is False
    by_stratum = {r["stratum_id"]: r for r in p["strata"]}
    for row in draw["payload"]["audit"]:
        observed = by_stratum[row["stratum_id"]]
        cells = {c["screening_category"]: c for c in observed["categories"]}
        population = [u["unit_id"] for u in frame if u["stratum_id"] == row["stratum_id"]]
        assert observed["population"] == len(population)
        assert observed["sample_size"] == len(row["unit_ids"])
        assert set(cells) == set(CATEGORIES)
        for cat, cell in cells.items():
            n_population = sum(outputs[u] == cat for u in population)
            selected = [u for u in row["unit_ids"] if outputs[u] == cat]
            counts = Counter(labels[u] for u in selected)
            assert cell["category_population"] == n_population
            assert cell["category_sampled"] == len(selected)
            assert cell["sampled_reference_events"] == counts["event"]
            assert cell["sampled_reference_non_events"] == counts["non_event"]
            assert cell["sampled_reference_unknown"] == counts["indeterminate"]
            assert sum(counts.values()) == len(selected)
    agg = {r["screening_category"]: r for r in p["aggregate_screening_categories"]}
    for cat, observed in agg.items():
        assert observed["population"] == sum(v == cat for v in outputs.values())
        assert observed["known_discovery_events"] == sum(
            outputs[u] == cat and labels[u] == "event" for u in discovery)
        assert observed["known_discovery_non_events"] == sum(
            outputs[u] == cat and labels[u] == "non_event" for u in discovery)
    assert sum(r["population"] for r in agg.values()) == len(frame)


def submit_schedule(root, actors, ident, draw, design, *, challenge_packet=None):
    probability, discovery = selections(draw)
    selected = probability | discovery
    packets = {role: native.reviewer_packet(root, actors[role], ident) for role in ("a", "b")}
    assert packets["a"]["sha256"] != packets["b"]["sha256"]
    for role, packet in packets.items():
        assert packet["payload"]["reviewer_id"] == role
        assert {r["unit_id"] for r in packet["payload"]["assignments"]} == selected
        assert all(set(r) == {"unit_id", "source_sha256"} for r in packet["payload"]["assignments"])
        assert packet["payload"]["draw_sha256"] == draw["sha256"]
    assert native.reviewer_packet(root, actors["c"], ident)["payload"]["assignments"] == []
    with pytest.raises(access.AccessDenied):
        native.reviewer_packet(root, actors["unassigned"], ident)
    with pytest.raises(access.AccessDenied):
        native.reviewer_packet(root, actors["owner"], ident)
    data = {}
    duration = 0
    for role, packet in packets.items():
        data[role] = [
            {"unit_id": row["unit_id"], "label": design[role][row["unit_id"]],
             "duration_seconds": 31 if role == "a" else 47}
            for row in packet["payload"]["assignments"] if row["unit_id"] in design[role]
        ]
    with pytest.raises(audit.AuditError):
        native.submit(root, actors["a"], ident, packets["b"]["sha256"], data["a"], confirmed=True)
    if challenge_packet is not None:
        with pytest.raises(audit.AuditError):
            native.submit(root, actors["a"], ident, challenge_packet["sha256"],
                          data["a"], confirmed=True)
    receipt = native.submit(root, actors["a"], ident, packets["a"]["sha256"], data["a"], confirmed=True)
    assert receipt["payload"]["submitted_count"] == len(data["a"])
    duration += sum(row["duration_seconds"] for row in data["a"])
    assert native.reviewer_packet(root, actors["c"], ident)["payload"]["assignments"] == []
    # The second review remains blind and valid after the first submission.
    assert native.reviewer_packet(root, actors["b"], ident) == packets["b"]
    receipt = native.submit(root, actors["b"], ident, packets["b"]["sha256"], data["b"], confirmed=True)
    assert receipt["payload"]["submitted_count"] == len(data["b"])
    duration += sum(row["duration_seconds"] for row in data["b"])
    third = native.reviewer_packet(root, actors["c"], ident)
    eligible = {u for u in selected if u in design["a"] and u in design["b"]
                and (design["a"][u] != design["b"][u] or design["a"][u] == "indeterminate")}
    assert {r["unit_id"] for r in third["payload"]["assignments"]} == eligible
    assert set(design["c"]) <= eligible
    if design["c"]:
        data["c"] = [
            {"unit_id": u, "label": design["c"][u], "duration_seconds": 83}
            for u in sorted(design["c"])
        ]
        receipt = native.submit(root, actors["c"], ident, third["sha256"], data["c"], confirmed=True)
        assert receipt["payload"]["submitted_count"] == len(data["c"])
        duration += sum(row["duration_seconds"] for row in data["c"])
    assert native.reviewer_packet(root, actors["a"], ident)["payload"]["assignments"] == []
    return sum(len(rows) for rows in data.values()), duration, packets["a"]


def run_study(workspace, mode, *, prior_packet=None):
    root, actors, _ = workspace
    plan = plan_for("native-oracle-" + mode, census=mode == "census")
    created = native.create(root, actors["owner"], plan, plan["sha256"],
                            d("synthetic-delivery:" + mode), confirmed=True)
    ident = study_id(created)
    screening = screen(plan, "all-negative" if mode == "discovery" else "mixed")
    second = screen(plan, "all-negative")
    # Two distinct exact evaluator identities, both frozen before draw.
    first = native.freeze_screening(root, actors["owner"], ident, head(created),
                                    d("evaluator-one"), screening, confirmed=True)
    screened = native.freeze_screening(root, actors["owner"], ident, head(first),
                                       d("evaluator-two"), second, confirmed=True)
    opened = native.draw(root, actors["owner"], ident, head(screened), SEED, confirmed=True)
    with pytest.raises(audit.AuditError):
        native.freeze_screening(root, actors["owner"], ident, head(opened),
                                d("late-evaluator"), screening, confirmed=True)
    # Derive the exact assigned roster from the locked canonical draw.
    # This tests the accounting conditional on that draw, not randomness.
    draw = audit.draw(plan, plan["sha256"], SEED)
    probability, discovery = selections(draw)
    assert len(probability) == (12 if mode == "census" else 7)
    assert len(discovery) == (0 if mode == "census" else 2)
    design = reference_design(draw, mode)
    expected = expected_reference(probability | discovery, design)
    submitted, seconds, packet = submit_schedule(
        root, actors, ident, draw, design, challenge_packet=prior_packet)
    progress = status(workspace, ident)["status"]["review_progress"]
    assert progress["probability_units"] == len(probability)
    assert progress["discovery_units"] == len(discovery)
    assert progress["primary_submissions_required"] == 2 * len(probability | discovery)
    assert progress["primary_submissions_received"] == len(design["a"]) + len(design["b"])
    assert progress["unresolved_selected_units"] == sum(v[0] == "indeterminate" for v in expected.values())
    result = finish(workspace, ident)
    dossier = native.dossier(root, actors["owner"], ident, head(result))
    assert ledger.verify_dossier(dossier, dossier["sha256"], head(result))
    p = dossier["payload"]
    assert p["decision_grade"] is False and p["deployment_authorized"] is False
    assert p["actor_authenticity_verified"] is False
    assert p["restricted_operator_only"] is True
    assert p["checkpoint"]["payload"]["plan_sha256"] == plan["sha256"]
    report = p["audit_report"]["payload"]
    assert report["scope_sha256"] == plan["payload"]["scope_sha256"]
    assert report["plan_sha256"] == plan["sha256"]
    assert report["draw_sha256"] == draw["sha256"]
    labels = {unit: pair[0] for unit, pair in expected.items()}
    assert report["finite_frame_inference"] == serialized_fractions(bounds_oracle(plan, draw, labels))
    actual_reference = {r["unit_id"]: (r["final_label"], r["resolution"]) for r in report["reference_resolution"]}
    assert actual_reference == expected
    for lane, selected in (("audit", probability), ("discovery", discovery)):
        expected_counts = Counter(labels[u] for u in selected)
        observed = report[lane]
        assert observed["selected"] == len(selected)
        assert observed["events"] == expected_counts["event"]
        assert observed["non_events"] == expected_counts["non_event"]
        assert observed["unknown"] == expected_counts["indeterminate"]
        assert observed["resolution_states"] == dict(sorted(Counter(expected[u][1] for u in selected).items()))
    known = sum(label == "event" for label in labels.values())
    nonevent = sum(label == "non_event" for label in labels.values())
    assert [ratio(r) for r in report["all_reviewed_units_logical_rate_range"]] == [
        Fraction(known, 12), Fraction(12 - nonevent, 12)]
    assert report["workload"]["submitted_reviews"] == submitted
    assert report["workload"]["self_reported_review_seconds"] == seconds
    assert report["workload"]["unselected_units"] == 12 - len(probability | discovery)
    assert report["workload"]["adjudication_and_overhead_not_prebudgeted"] is True
    assert report["discovery_is_representative"] is False
    assert all(report[k] is False for k in ("clinical_validation", "decision_grade", "deployment_authorized"))
    evaluator_rows = {row["evaluator_sha256"]: row["report"] for row in p["evaluator_reports"]}
    assert set(evaluator_rows) == {d("evaluator-one"), d("evaluator-two")}
    for identity, rows in ((d("evaluator-one"), screening), (d("evaluator-two"), second)):
        assert_qualification_counts(evaluator_rows[identity], plan, draw, rows, expected)
    # A restricted historical dossier remains exact to its own head;
    # neither an amended report nor a new independently resealed envelope
    # can invent a clinical validation decision or replace the event chain.
    forged = copy.deepcopy(p)
    forged["audit_report"]["payload"]["clinical_validation"] = True
    forged["audit_report"] = audit._seal(audit.REPORT_SCHEMA, forged["audit_report"]["payload"])
    envelope = audit._seal(ledger.DOSSIER_SCHEMA, forged)
    with pytest.raises(audit.AuditError):
        ledger.verify_dossier(envelope, envelope["sha256"], head(result))
    with pytest.raises(audit.AuditError):
        ledger.verify_dossier(dossier, dossier["sha256"], "f" * 64)
    with pytest.raises(access.AccessDenied):
        native.dossier(root, actors["observer"], ident, head(result))
    return {"plan": plan, "draw": draw, "dossier": dossier, "head": head(result), "report": report,
            "packet": packet, "ident": ident}


def test_native_audit_complete_missing_discovery_and_census(native_workspace):
    # A single real workspace deliberately contains multiple distinct
    # plans and scopes. Every result must keep its own identity.
    cases = {}
    for mode in ("zero", "dispute", "missing", "discovery", "census"):
        old_packet = cases["zero"]["packet"] if cases else None
        cases[mode] = run_study(native_workspace, mode, prior_packet=old_packet)
    assert len({c["ident"] for c in cases.values()}) == len(cases)
    assert len({c["head"] for c in cases.values()}) == len(cases)
    assert len({c["plan"]["payload"]["scope_sha256"] for c in cases.values()}) == len(cases)
    zero, discovery = (cases[mode]["report"] for mode in ("zero", "discovery"))
    # Equal protected sample sizes and zero observed protected events
    # give exactly the same probability inference; biased discovery
    # events cannot be added to that denominator or upper bound.
    assert zero["finite_frame_inference"] == discovery["finite_frame_inference"]
    assert discovery["discovery"]["events"] == 2 and zero["discovery"]["events"] == 0
    assert ratio(discovery["all_reviewed_units_logical_rate_range"][0]) == Fraction(1, 6)
    assert zero["arithmetic_ceiling_comparison"] == "upper_bound_above_ceiling"
    assert discovery["arithmetic_ceiling_comparison"] in (
        "known_events_above_ceiling", "known_events_conflict_with_statistical_upper_bound")
    missing = cases["missing"]["report"]
    assert missing["audit"]["unknown"] == 3
    assert missing["finite_frame_inference"]["estimate_if_complete"] is None
    assert ratio(missing["finite_frame_inference"]["conservative_upper_rate"]) >= ratio(
        missing["finite_frame_inference"]["optimistic_upper_rate"])
    assert missing["audit"]["resolution_states"] == {
        "awaiting_adjudication": 1, "concordant_primary": 4,
        "indeterminate_adjudication": 1, "missing_primary": 1}
    census = cases["census"]["report"]
    assert census["discovery"]["selected"] == 0
    assert census["audit"]["selected"] == 12
    assert ratio(census["finite_frame_inference"]["conservative_upper_rate"]) == Fraction(3, 12)
    assert ratio(census["finite_frame_inference"]["estimate_if_complete"]) == Fraction(3, 12)
    # A prior packet/head does not grant access to or validate a later
    # study, even when some unit IDs and all native roles are reused.
    for mode in ("dispute", "missing", "discovery", "census"):
        later = cases[mode]
        with pytest.raises(audit.AuditError):
            ledger.verify_dossier(later["dossier"], later["dossier"]["sha256"], cases["zero"]["head"])
