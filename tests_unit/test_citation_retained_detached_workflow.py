"""Integrated detached workflow over real synthetic native receipt fixtures.

The fixtures use the canonical study bundle and native reference engines,
not simulated success outputs. None contains patient data.
"""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_retained_detached_history as history
from caeval import citation_retained_detached_joint_diagnostic as joint
from caeval import citation_retained_detached_revision_sensitivity as sensitivity
from caeval import citation_retained_detached_native_revision_comparison as comparison
from caeval import citation_retained_detached_workflow as workflow
from caeval import citation_retained_detached_workflow_plan as plan
from caeval import citation_retained_study_bundle as bundle
from caeval import citation_retained_study_export as export
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_retained_study_bundle import prepare, snapshot


@pytest.fixture(scope="module", params=["matched", "protected"])
def native_history(request):
    common, refs, pin, _ = prepare(request.param, selected=["group_integrity"])
    old = snapshot(common, dict(refs, evidence=[]), pin)
    new = snapshot(common, refs, pin)
    manifest, stage = common[1], common[3]
    rows = []
    for item in (old, new):
        files = export._project(manifest, stage, item["attachment"], item["result"])
        index = export._index(manifest, stage, item["attachment"], item["result"], files)
        rows.append((index, index["sha256"], files))
    a, b = rows
    forward = sensitivity.report(*a, *b)
    reverse = sensitivity.report(*b, *a)
    change = bundle.compare_references(*common, old, new)
    h = history.inspect([a, b, a, b])
    return {"a": a, "b": b, "forward": forward, "reverse": reverse, "change": change, "history": h}


def fixture(native, selected=True, exact=True, anchor=True, per=0, total=0):
    h = native["history"]
    spec = joint.freeze_spec(per, total) if selected else None
    cp = native["change"]["sha256"] if exact else None
    value = plan.freeze({
        "history_sha256": h["sha256"],
        "snapshot_index_sha256s": [native[k][1] for k in ("a", "b", "a", "b")],
        "sensitivity_sha256s": [native[k]["sha256"] for k in ("forward", "reverse", "forward")],
        "native_change_sha256s": [cp, None, cp],
        "joint_spec_sha256": None if spec is None else spec["sha256"],
        "expected_checkpoint": ({"position": 2, "checkpoint_sha256": h["payload"]["checkpoint_sha256s"][1]}
                                if anchor else None),
    })
    inputs = {"history": h}
    for i, key in enumerate(("a", "b", "a", "b"), 1):
        inputs[plan._position_role("snapshot", i)] = native[key][0]
    for i, key in enumerate(("forward", "reverse", "forward"), 1):
        inputs[plan._position_role("sensitivity", i)] = native[key]
    if spec is not None:
        inputs["joint_spec"] = spec
    if exact:
        inputs["native_change_01"] = inputs["native_change_03"] = native["change"]
    return value, inputs


def reseal(value, fn):
    p = copy.deepcopy(value["payload"])
    fn(p)
    return qual.seal(value["schema"], p)


def spec_of(value):
    return {field: copy.deepcopy(value["payload"][field]) for field in plan.FIELDS}


def build(value, inputs):
    return workflow.build(value, value["sha256"], inputs)


def test_integrated_workflow_replays_selected_native_metadata_without_raw_reads(native_history, monkeypatch):
    value, inputs = fixture(native_history)
    monkeypatch.setattr(export, "inspect", lambda *args: pytest.fail("original native transport opened"))
    monkeypatch.setattr(bundle, "compare_references", lambda *args: pytest.fail("original scientific replay invoked"))
    index, files = build(value, inputs)
    receipt = workflow.verify(index, index["sha256"], value, value["sha256"], files)
    p = receipt["payload"]
    assert p["all_selected_metadata_calculations_independently_replayed"]
    assert not p["original_scientific_replay_established"]
    assert not p["native_transports_independently_inspected"]
    assert not p["clinical_validation"]
    assert not p["deployment_authorized"]
    assert p["member_count"] == len(files)
    assert p["report_sha256"] == files["report"]["sha256"]
    assert p["workflow_index_sha256"] == index["sha256"]


def test_repeated_ordered_pair_reuses_analyses_not_independent_counts(native_history, monkeypatch):
    value, inputs = fixture(native_history)
    calls = []
    original = joint.report
    def track(*args, **kwargs):
        calls.append(args[1])
        return original(*args, **kwargs)
    monkeypatch.setattr(joint, "report", track)
    index, files = build(value, inputs)
    p = files["report"]["payload"]
    assert p["snapshot_count"] == 4
    assert p["adjacent_pair_count"] == 3
    assert p["distinct_ordered_pair_count"] == 2
    assert p["joint_selected_pair_occurrences"] == 3
    assert p["distinct_joint_diagnostics_computed"] == len(calls) == 2
    assert p["native_comparison_selected_pair_occurrences"] == 2
    assert p["distinct_native_exact_comparisons_computed"] == 1
    assert p["native_exact_comparison_missing_pair_occurrences"] == 1
    assert p["by_adjacent_pair"][2]["first_ordered_pair_position"] == 1
    assert files["joint_01"] == files["joint_03"]
    assert files["native_comparison_01"] == files["native_comparison_03"]
    assert files["sensitivity_structure_01"] == files["sensitivity_structure_03"]
    assert p["distinct_native_scalar_range_checks"] == files["native_comparison_01"]["payload"]["exact_scalar_range_checks"]


def test_optional_analyses_remain_explicitly_not_selected(native_history):
    value, inputs = fixture(native_history, selected=False, exact=False)
    _, files = build(value, inputs)
    report = files["report"]["payload"]
    assert not any(key.startswith("joint_") for key in files)
    assert not any(key.startswith("native_comparison_") for key in files)
    assert report["native_exact_comparison_missing_pair_occurrences"] == 3
    assert report["distinct_joint_diagnostics_computed"] == 0
    assert report["distinct_native_exact_comparisons_computed"] == 0
    for row in report["by_adjacent_pair"]:
        assert row["joint_diagnostic_status"] == "not_selected"
        assert row["native_exact_comparison_status"] == "not_supplied"
        assert row["joint_diagnostic_sha256"] is None
        assert row["native_exact_comparison_sha256"] is None


def test_bounds_only_joint_run_is_not_reported_as_completed(native_history):
    value, inputs = fixture(native_history, exact=False, per=0, total=0)
    _, files = build(value, inputs)
    for row in files["report"]["payload"]["by_adjacent_pair"]:
        assert row["joint_diagnostic_status"] == "necessary_bounds_with_incomplete_or_unrequested_search"
    assert files["report"]["payload"]["distinct_joint_enumeration_nodes_consumed"] == 0


def test_plan_and_output_roles_are_exact_and_deterministic(native_history):
    value, inputs = fixture(native_history)
    p = plan.open_plan(value, value["sha256"])
    assert plan.freeze(spec_of(value)) == value
    assert plan.pair_positions(p) == [1, 2, 1]
    assert set(plan.input_roles(p)) == set(inputs)
    assert set(plan.input_order(p)) == set(inputs)
    assert len(plan.input_order(p)) == len(inputs)
    index, files = build(value, inputs)
    assert set(files) == {"plan", "report", *inputs, *plan.output_roles(p)}
    assert set(workflow.member_order(p)) == set(files)
    assert len(workflow.member_order(p)) == len(files)
    assert build(value, dict(reversed(list(inputs.items())))) == (index, files)


def test_ordered_pair_cannot_select_different_repeated_sensitivity_pin(native_history):
    value, _ = fixture(native_history)
    spec = spec_of(value)
    spec["sensitivity_sha256s"][2] = d("different repeated pair")
    with pytest.raises(ValueError, match="repeated workflow pair"):
        plan.freeze(spec)


def test_repeated_optional_native_comparison_cannot_silently_disappear(native_history):
    value, _ = fixture(native_history)
    spec = spec_of(value)
    spec["native_change_sha256s"][2] = None
    with pytest.raises(ValueError, match="repeated workflow pair"):
        plan.freeze(spec)


@pytest.mark.parametrize("field,bad", [
    ("history_sha256", "bad"),
    ("snapshot_index_sha256s", []),
    ("snapshot_index_sha256s", ["0"*64]),
    ("snapshot_index_sha256s", ["0"*64] * 13),
    ("sensitivity_sha256s", []),
    ("native_change_sha256s", []),
    ("joint_spec_sha256", False),
    ("expected_checkpoint", {"position": True, "checkpoint_sha256": "0"*64}),
    ("expected_checkpoint", {"position": 5, "checkpoint_sha256": "0"*64}),
])
def test_plan_refuses_invalid_or_incomplete_commitments(native_history, field, bad):
    value, _ = fixture(native_history)
    spec = spec_of(value)
    spec[field] = bad
    with pytest.raises(ValueError):
        plan.freeze(spec)


def test_plan_cannot_contain_paths_or_extra_fields(native_history):
    value, _ = fixture(native_history)
    with pytest.raises(ValueError, match="field roster"):
        plan.freeze(dict(spec_of(value), input_path="/tmp/private"))


@pytest.mark.parametrize("flag", plan.FALSE_FLAGS)
def test_resealed_plan_authority_claim_refused_before_input_reads(native_history, flag):
    value, inputs = fixture(native_history)
    bad = reseal(value, lambda p: p.update({flag: True}))
    with pytest.raises(ValueError, match="does not reproduce"):
        build(bad, inputs)


def test_wrong_plan_pin_refused(native_history):
    value, inputs = fixture(native_history)
    with pytest.raises(ValueError):
        workflow.build(value, d("wrong"), inputs)


def test_exact_input_roster_requires_every_selected_optional_receipt(native_history):
    value, inputs = fixture(native_history)
    for role in ("joint_spec", "native_change_01", "snapshot_02", "sensitivity_02"):
        changed = dict(inputs)
        del changed[role]
        with pytest.raises(ValueError, match="input role roster"):
            build(value, changed)


def test_unselected_input_is_refused_not_ignored(native_history):
    value, inputs = fixture(native_history, selected=False, exact=False)
    inputs["native_change_01"] = native_history["change"]
    with pytest.raises(ValueError, match="input role roster"):
        build(value, inputs)


def test_history_checkpoint_independent_anchor_refuses_substitution(native_history):
    value, inputs = fixture(native_history)
    spec = spec_of(value)
    spec["expected_checkpoint"]["checkpoint_sha256"] = d("unrelated anchor")
    bad = plan.freeze(spec)
    with pytest.raises(ValueError, match="independently retained checkpoint"):
        build(bad, inputs)


def test_input_preflight_stops_on_wrong_role_order(native_history):
    value, inputs = fixture(native_history)
    p = plan.open_plan(value, value["sha256"])
    check = plan.Preflight(p)
    with pytest.raises(ValueError, match="out of declared order"):
        check.add("snapshot_01", inputs["snapshot_01"])
    assert check.position == 0
    assert check.values == {}


def test_preflight_cannot_finish_partial_roster(native_history):
    value, inputs = fixture(native_history)
    check = plan.Preflight(plan.open_plan(value, value["sha256"]))
    check.add("history", inputs["history"])
    with pytest.raises(ValueError, match="roster incomplete"):
        check.finish()


def test_index_commitments_must_match_history_even_with_resealed_plan(native_history):
    value, inputs = fixture(native_history, exact=False)
    spec = spec_of(value)
    spec["snapshot_index_sha256s"][3] = d("different final index")
    bad = plan.freeze(spec)
    with pytest.raises(ValueError, match="history index sequence"):
        build(bad, inputs)


def test_independent_sensitivity_pin_does_not_allow_wrong_ordered_pair(native_history):
    value, inputs = fixture(native_history, exact=False)
    spec = spec_of(value)
    spec["sensitivity_sha256s"][1] = native_history["forward"]["sha256"]
    bad = plan.freeze(spec)
    changed = dict(inputs, sensitivity_02=native_history["forward"])
    with pytest.raises(ValueError, match="independent index commitment"):
        build(bad, changed)


def test_native_change_must_bind_correct_snapshot_result(native_history):
    value, inputs = fixture(native_history, exact=False)
    spec = spec_of(value)
    spec["native_change_sha256s"][1] = native_history["change"]["sha256"]
    bad = plan.freeze(spec)
    changed = dict(inputs, native_change_02=native_history["change"])
    with pytest.raises(ValueError, match="result commitments"):
        build(bad, changed)


def test_joint_budget_is_capped_across_distinct_pairs(native_history):
    value, inputs = fixture(native_history, exact=False, per=1, total=plan.MAX_JOINT_NODES)
    with pytest.raises(ValueError, match="total joint enumeration budget"):
        build(value, inputs)


def test_input_size_budget_refuses_instead_of_truncating(native_history, monkeypatch):
    value, inputs = fixture(native_history)
    monkeypatch.setattr(plan, "LIMIT", 1)
    with pytest.raises(ValueError, match="input budget"):
        build(value, inputs)


def test_publication_budget_includes_index_and_all_members(native_history, monkeypatch):
    value, inputs = fixture(native_history, selected=False, exact=False)
    index, files = build(value, inputs)
    total = index["payload"]["aggregate_canonical_member_bytes"]
    monkeypatch.setattr(workflow, "LIMIT", total)
    with pytest.raises(ValueError, match="index and members"):
        build(value, inputs)


def test_member_commitments_include_role_and_native_digest(native_history):
    value, inputs = fixture(native_history)
    index, files = build(value, inputs)
    p, header, entries = workflow.index_header(index, index["sha256"], value, value["sha256"])
    a, b = entries["snapshot_01"], entries["snapshot_03"]
    assert a["native_sha256"] == b["native_sha256"]
    assert a["role_bound_sha256"] != b["role_bound_sha256"]
    assert header["aggregate_canonical_member_bytes"] == sum(len(qual.canonical(v)) for v in files.values())
    for role, item in files.items():
        workflow.check_member(role, item, entries)


def test_index_refuses_wrong_independent_plan_pin(native_history):
    value, inputs = fixture(native_history)
    index, _ = build(value, inputs)
    with pytest.raises(ValueError):
        workflow.index_header(index, index["sha256"], value, d("wrong"))


@pytest.mark.parametrize("field", ["clinical_validation", "decision_grade", "deployment_authorized",
                                  "original_scientific_replay_established"])
def test_index_authority_cannot_be_promoted(native_history, field):
    value, inputs = fixture(native_history)
    index, _ = build(value, inputs)
    bad = reseal(index, lambda p: p.update({field: True}))
    with pytest.raises(ValueError, match="unestablished authority"):
        workflow.index_header(bad, bad["sha256"], value, value["sha256"])


def test_index_member_role_order_is_canonical(native_history):
    value, inputs = fixture(native_history)
    index, _ = build(value, inputs)
    bad = reseal(index, lambda p: p["entries"].reverse())
    with pytest.raises(ValueError, match="role or schema"):
        workflow.index_header(bad, bad["sha256"], value, value["sha256"])


def test_index_input_pin_cannot_be_replaced_by_resealing_index(native_history):
    value, inputs = fixture(native_history)
    index, _ = build(value, inputs)
    def change(p):
        row = next(r for r in p["entries"] if r["role"] == "history")
        row["native_sha256"] = d("replacement")
    bad = reseal(index, change)
    with pytest.raises(ValueError, match="independently retained plan pin"):
        workflow.index_header(bad, bad["sha256"], value, value["sha256"])


def test_index_byte_denominator_cannot_be_inflated(native_history):
    value, inputs = fixture(native_history)
    index, _ = build(value, inputs)
    bad = reseal(index, lambda p: p.update(aggregate_canonical_member_bytes=p["aggregate_canonical_member_bytes"] + 1))
    with pytest.raises(ValueError, match="byte denominator"):
        workflow.index_header(bad, bad["sha256"], value, value["sha256"])


def test_member_tamper_fails_before_replay(native_history, monkeypatch):
    value, inputs = fixture(native_history)
    index, files = build(value, inputs)
    files["report"] = reseal(files["report"], lambda p: p.update(clinical_validation=True))
    monkeypatch.setattr(workflow, "build", lambda *args: pytest.fail("unexpected workflow replay"))
    with pytest.raises(ValueError):
        workflow.verify(index, index["sha256"], value, value["sha256"], files)


def test_resealed_dossier_with_self_consistent_index_but_forged_report_refused(native_history):
    value, inputs = fixture(native_history)
    _, files = build(value, inputs)
    p = plan.open_plan(value, value["sha256"])
    files["report"] = reseal(files["report"], lambda r: r.update(clinical_validation=True))
    # A hostile operator can rehash a report and index together. Only
    # deterministic replay against the independently pinned plan detects
    # this internally consistent but scientifically unsupported claim.
    index = workflow._index(p, value["sha256"], files)
    with pytest.raises(ValueError, match="does not reproduce"):
        workflow.verify(index, index["sha256"], value, value["sha256"], files)


def test_resealed_dossier_cannot_omit_selected_output(native_history):
    value, inputs = fixture(native_history)
    index, files = build(value, inputs)
    del files["native_comparison_01"]
    with pytest.raises(ValueError, match="member roster"):
        workflow.verify(index, index["sha256"], value, value["sha256"], files)


def test_protected_scope_is_never_pooled_in_dossier(native_history):
    value, inputs = fixture(native_history)
    _, files = build(value, inputs)
    p = files["report"]["payload"]
    views = files["sensitivity_history"]["payload"]["views"]
    if p["scope"] == "protected":
        assert {r["partition"] for r in views} == {"qualification", "external"}
    else:
        assert [r["partition"] for r in views] == [None]
    assert not p["qualification_and_external_pooled"]
