"""Strict detached sensitivity metadata checks against native synthetic fixtures."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_retained_detached_revision_bounds as bounds
from caeval import citation_retained_detached_revision_sensitivity as native
from caeval import citation_retained_detached_sensitivity_structure as structure
from caeval import citation_retained_detached_pair as pair
from caeval import citation_retained_study_export as export
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_retained_detached_pair import native_exports


@pytest.fixture(scope="module", params=[
    ("matched", False), ("protected", False),
    ("matched", True), ("protected", True),
])
def example(request):
    scope, supplement = request.param
    selected = ["source_lineage"] + (["group_integrity"] if supplement else [])
    a, b = native_exports(scope, selected=selected)
    value = native.report(*a, *b)
    return value, a, b, supplement


def inspect(value, **kwargs):
    return structure.inspect(value, value["sha256"], **kwargs)


def mutate(value, change):
    p = copy.deepcopy(value["payload"])
    change(p)
    return qual.seal(native.SCHEMA, p)


def active(p):
    return next(row for row in p["views"] if row["overall"]["known_task_roster_response_count"])


def overall(p):
    return active(p)["overall"]


def arm(p):
    return next(a for a in active(p)["by_arm"] if a["known_task_roster_response_count"])


def domain(summary):
    return next(d for d in summary["domains"].values() if d["planned_task_count"])


def model(p):
    return domain(overall(p))["by_fixed_evaluator_prediction"][0]


def policy(p):
    return domain(overall(p))["by_fixed_policy_route"][0]


def test_native_sensitivity_recomputes_structure_without_opening_transports(example, monkeypatch):
    value, a, b, supplement = example
    monkeypatch.setattr(export, "inspect", lambda *args: pytest.fail("native transport opened"))
    monkeypatch.setattr(pair, "inspect", lambda *args: pytest.fail("native pair replayed"))
    result = inspect(value)
    p = result["payload"]
    assert p["sensitivity_sha256"] == value["sha256"]
    assert p["previous_index_sha256"] == a[1]
    assert p["current_index_sha256"] == b[1]
    assert p["disclosed_marginal_and_stratum_arithmetic_recomputed"]
    assert p["disclosed_disjoint_arm_arithmetic_recomputed"]
    assert p["response_reference_projection_supplied"] is supplement
    assert not p["response_reference_projection_independently_recomputed"]
    assert not p["native_transports_independently_inspected"]
    assert not p["native_pair_independently_replayed"]
    assert all(p[k] is False for k in structure.FALSE_FLAGS)
    assert structure.verify(value, value["sha256"], result, result["sha256"]) == result


def test_native_scope_and_domain_counts_remain_separate(example):
    value, _, _, _ = example
    result = inspect(value)["payload"]
    if result["scope"] == "matched":
        assert [x["partition"] for x in result["views"]] == [None]
    else:
        assert {x["partition"] for x in result["views"]} == {"qualification", "external"}
    for row, source in zip(result["views"], value["payload"]["views"]):
        assert row["planned_response_count"] == source["overall"]["planned_response_count"]
        assert row["target_arm_count"] == len(source["by_arm"])
        assert row["checked_domain_count"] == 2 * (1 + len(source["by_arm"]))


def test_independent_index_commitments_optional_but_explicit(example):
    value, a, b, _ = example
    expected = {"previous_index_sha256": a[1], "current_index_sha256": b[1]}
    assert inspect(value, expected_indexes=expected)["payload"]["independent_index_commitments_matched"]
    with pytest.raises(ValueError, match="independent index commitment"):
        inspect(value, expected_indexes=dict(expected, current_index_sha256=d("different")))
    with pytest.raises(ValueError):
        inspect(value, expected_indexes={"previous_index_sha256": a[1]})


@pytest.mark.parametrize("flag", structure.FALSE_FLAGS)
def test_authority_cannot_be_promoted_by_resealing_receipt(example, flag):
    value, _, _, _ = example
    changed = mutate(value, lambda p: p.update({flag: True}))
    with pytest.raises(ValueError, match="unestablished authority"):
        inspect(changed)


@pytest.mark.parametrize("flag", structure.TRUE_FLAGS)
def test_native_declaration_must_be_boolean_true(example, flag):
    value, _, _, _ = example
    changed = mutate(value, lambda p: p.update({flag: 1}))
    with pytest.raises(ValueError, match="missing native sensitivity declaration"):
        inspect(changed)


@pytest.mark.parametrize("field,bad", [
    ("scope", "other"),
    ("classification", "public"),
    ("response_reference_margins_supplied", 0),
    ("pre_reference_lock_sha256", "bad"),
    ("limitations", []),
])
def test_strict_header_fields(example, field, bad):
    value, _, _, _ = example
    with pytest.raises(ValueError):
        inspect(mutate(value, lambda p: p.update({field: bad})))


def test_missing_or_unknown_top_level_fields_rejected(example):
    value, _, _, _ = example
    for change in (lambda p: p.update(extra=False), lambda p: p.pop("views")):
        with pytest.raises(ValueError, match="field roster"):
            inspect(mutate(value, change))


def test_wrong_sensitivity_pin_refused(example):
    value, _, _, _ = example
    with pytest.raises(ValueError):
        structure.inspect(value, d("not independent pin"))


@pytest.mark.parametrize("field", structure.SUMMARY_COUNTS)
def test_response_counter_cannot_be_boolean(example, field):
    value, _, _, _ = example
    with pytest.raises(ValueError):
        inspect(mutate(value, lambda p: overall(p).update({field: True})))


def test_response_status_map_cannot_invent_missing_roster(example):
    value, _, _, _ = example
    def change(p):
        statuses = overall(p)["previous_reference_status_counts"]
        statuses["task_roster_unknown"] = statuses.get("task_roster_unknown", 0) + 1
    with pytest.raises(ValueError, match="status denominator"):
        inspect(mutate(value, change))


def test_status_counts_do_not_allow_undisclosed_zero_status(example):
    value, _, _, _ = example
    def change(p):
        overall(p)["current_reference_status_counts"]["invented"] = 0
    with pytest.raises(ValueError, match="unknown reference status"):
        inspect(mutate(value, change))


def test_empty_response_subset_cannot_have_known_tasks(example):
    value, _, _, _ = example
    def change(p):
        row = overall(p)
        row["same_reference_commitment_response_count"] = 0
        row["different_reference_commitment_response_count"] = row["known_task_roster_response_count"]
        row["known_tasks_with_same_reference_commitment"]["source"] = 1
    with pytest.raises(ValueError, match="empty detached response subset"):
        inspect(mutate(value, change))


def test_semantic_domain_roster_strict(example):
    value, _, _, _ = example
    def change(p):
        overall(p)["domains"]["new_domain"] = {}
    with pytest.raises(ValueError, match="semantic domain roster"):
        inspect(mutate(value, change))


def test_marginal_bounds_must_recompute_exactly(example):
    value, _, _, _ = example
    def change(p):
        domain(overall(p))["marginal_only"]["identical_reference_commitment"] = True
    with pytest.raises(ValueError, match="marginal bounds"):
        inspect(mutate(value, change))


def test_marginal_count_change_cannot_be_hidden_by_resealing(example):
    value, _, _, _ = example
    def change(p):
        domain(overall(p))["marginal_only"]["current_reference_counts"]["unknown"] += 1
    with pytest.raises(ValueError, match="marginal task count"):
        inspect(mutate(value, change))


def test_evaluator_identity_commitment_is_strict(example):
    value, _, _, _ = example
    with pytest.raises(ValueError):
        inspect(mutate(value, lambda p: model(p).update(identity_sha256="wrong")))


def test_duplicate_evaluator_row_refused(example):
    value, _, _, _ = example
    def change(p):
        rows = domain(overall(p))["by_fixed_evaluator_prediction"]
        rows.append(copy.deepcopy(rows[0]))
    with pytest.raises(ValueError):
        inspect(mutate(value, change))


def test_prediction_strata_preserve_canonical_order(example):
    value, _, _, _ = example
    def change(p):
        model(p)["fixed_prediction_strata"].reverse()
    with pytest.raises(ValueError, match="outcome stratum order"):
        inspect(mutate(value, change))


def test_policy_rule_must_be_recognized(example):
    value, _, _, _ = example
    with pytest.raises(ValueError, match="policy identity or rule"):
        inspect(mutate(value, lambda p: policy(p).update(rule="skip_all")))


def test_stratum_range_projection_must_recompute_exactly(example):
    value, _, _, _ = example
    def change(p):
        model(p)["stratified_count_ranges"]["event_count_ranges"]["any_label_changed"]["upper"] += 1
    with pytest.raises(ValueError, match="stratum sum ranges"):
        inspect(mutate(value, change))


def test_family_count_cannot_be_inflated(example):
    value, _, _, _ = example
    def change(p):
        domain(overall(p))["constraint_family_count"] += 1
    with pytest.raises(ValueError, match="constraint family count"):
        inspect(mutate(value, change))


def test_outer_range_tamper_detected(example):
    value, _, _, _ = example
    def change(p):
        domain(overall(p))["combined_necessary_outer_count_ranges"]["event_count_ranges"]["any_label_changed"]["upper"] += 1
    with pytest.raises(ValueError, match="outer bounds"):
        inspect(mutate(value, change))


def test_optional_response_projection_availability_is_not_inferred(example):
    value, _, _, _ = example
    def change(p):
        p["response_reference_margins_supplied"] = not p["response_reference_margins_supplied"]
    with pytest.raises(ValueError):
        inspect(mutate(value, change))


def test_disjoint_arm_range_is_required_only_in_overall_view(example):
    value, _, _, _ = example
    def change(p):
        domain(arm(p))["disjoint_arm_count_ranges"] = copy.deepcopy(domain(overall(p))["disjoint_arm_count_ranges"])
    with pytest.raises(ValueError, match="domain field roster"):
        inspect(mutate(value, change))


def test_target_arm_order_and_identity_are_strict(example):
    value, _, _, _ = example
    def change(p):
        active(p)["by_arm"].reverse()
    with pytest.raises(ValueError, match="arm order"):
        inspect(mutate(value, change))


def test_independent_inspection_receipt_cannot_claim_native_replay(example):
    value, _, _, _ = example
    original = inspect(value)
    forged = qual.seal(structure.SCHEMA, dict(original["payload"], native_pair_independently_replayed=True))
    with pytest.raises(ValueError, match="does not replay"):
        structure.verify(value, value["sha256"], forged, forged["sha256"])


def test_arm_reference_margin_sum_reconciliation_direct(example):
    value, _, _, _ = example
    p = structure._header(value, value["sha256"], None)
    partition, overall_view, arms = next(v for v in structure._views(p) if v[1][0]["known_task_roster_response_count"])
    broken = copy.deepcopy(arms)
    domain_id = next(d for d, r in overall_view[1].items() if r["n"])
    first = next(iter(broken.values()))[1][domain_id]
    first["marginal"]["previous_reference_counts"]["unknown"] += 1
    with pytest.raises(ValueError, match="arm reference margin sum"):
        structure._reconcile(overall_view, list(broken.values()))


def test_response_projection_arm_sum_reconciliation_direct(example):
    value, _, _, supplement = example
    if not supplement:
        pytest.skip("native supplement intentionally absent")
    p = structure._header(value, value["sha256"], None)
    _, overall_view, arms = next(v for v in structure._views(p) if v[1][0]["known_task_roster_response_count"])
    broken = copy.deepcopy(arms)
    domain_id = next(d for d, r in overall_view[1].items() if r["n"])
    first = next(iter(broken.values()))[1][domain_id]
    lo, hi = first["response"]["event", "any_label_changed"]
    first["response"]["event", "any_label_changed"] = lo, hi + 1
    with pytest.raises(ValueError, match="response projection arm sum"):
        structure._reconcile(overall_view, list(broken.values()))
