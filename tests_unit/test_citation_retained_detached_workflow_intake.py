"""Native transport intake and dossier composition using synthetic receipts."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_retained_detached_history as history
from caeval import citation_retained_detached_joint_diagnostic as joint
from caeval import citation_retained_detached_native_revision_comparison as comparison
from caeval import citation_retained_detached_revision_sensitivity as sensitivity
from caeval import citation_retained_detached_workflow as workflow
from caeval import citation_retained_detached_workflow_intake as intake
from caeval import citation_retained_detached_workflow_plan as plan
from caeval import citation_retained_study_export as export
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_retained_detached_workflow import native_history, reseal


def source_fixture(native, exact=True, joint_selected=True, anchored=True, per=0, total=0):
    a, b = native["a"], native["b"]
    snapshots = [a, b, a, b]
    changes = {0: native["change"], 2: native["change"]} if exact else {}
    computation = joint.freeze_spec(per, total) if joint_selected else None
    h = native["history"]
    anchor = {"position": 2, "checkpoint_sha256": h["payload"]["checkpoint_sha256s"][1]} if anchored else None
    spec = intake.freeze_spec({
        "snapshot_index_sha256s": [item[1] for item in snapshots],
        "native_change_sha256s": [changes[i]["sha256"] if i in changes else None
                                   for i in range(len(snapshots)-1)],
        "joint_spec_sha256": None if computation is None else computation["sha256"],
        "expected_checkpoint": anchor,
    })
    return spec, snapshots, computation, changes


def derive(fixture):
    spec, snapshots, computation, changes = fixture
    return intake.derive(spec, spec["sha256"], snapshots, joint_spec=computation, native_changes=changes)


def source_fields(spec):
    return {key: copy.deepcopy(spec["payload"][key]) for key in intake.SPEC_FIELDS}


@pytest.fixture(scope="module")
def prepared_intake(native_history):
    fixture = source_fixture(native_history)
    index, files = derive(fixture)
    return fixture, index, files


def inspect(prepared):
    fixture, index, files = prepared
    spec = fixture[0]
    return intake.inspect(index, index["sha256"], spec, spec["sha256"], files)


def test_native_intake_uses_actual_history_and_sensitivity_engines(prepared_intake, native_history):
    fixture, index, files = prepared_intake
    spec, snapshots, _, _ = fixture
    expected = history.inspect(snapshots, anchor=spec["payload"]["expected_checkpoint"])
    assert files["history"] == expected
    assert files["sensitivity_01"] == files["sensitivity_03"] == native_history["forward"]
    assert files["sensitivity_02"] == native_history["reverse"]
    assert files["native_change_01"] == files["native_change_03"] == native_history["change"]
    p = files["report"]["payload"]
    assert p["source_transport_inspections_declared_at_derivation"]
    assert not p["derived_receipt_pins_independently_retained_before_intake"]
    assert p["generated_plan_requires_independent_retention"]
    assert p["independent_checkpoint_matched"]
    assert p["distinct_ordered_pair_count"] == 2
    assert p["adjacent_pair_count"] == 3
    assert p["optional_native_exact_matrix_checks_required_at_dossier_build"]
    assert p["optional_joint_diagnostics_required_at_dossier_build"]
    assert all(p[k] is False for k in intake.FALSE_FLAGS)
    assert index["payload"]["workflow_plan_sha256"] == files["plan"]["sha256"]


def test_metadata_only_inspection_is_not_fresh_native_transport_inspection(prepared_intake, monkeypatch):
    monkeypatch.setattr(export, "inspect", lambda *args: pytest.fail("native transport read"))
    result = inspect(prepared_intake)["payload"]
    assert result["metadata_preflight_and_history_reconciled"]
    assert not result["source_transports_independently_inspected_in_this_operation"]
    assert not result["optional_native_exact_matrix_checks_completed"]
    assert not result["optional_joint_diagnostics_completed"]
    assert not result["clinical_validation"]
    assert result["member_count"] == len(prepared_intake[2])


def test_native_source_replay_reproduces_the_independently_retained_intake_pin(prepared_intake):
    fixture, index, files = prepared_intake
    spec, snapshots, computation, changes = fixture
    receipt = intake.replay(spec, spec["sha256"], snapshots, index["sha256"],
                            joint_spec=computation, native_changes=changes)
    p = receipt["payload"]
    assert p["intake_derivation_reproduced"]
    assert p["source_transports_independently_inspected_in_this_operation"]
    assert p["workflow_plan_sha256"] == files["plan"]["sha256"]
    assert not p["original_scientific_replay_established"]
    assert not p["derived_receipt_pins_independently_retained_before_intake"]


def test_dossier_build_reuses_existing_workflow_contract(prepared_intake, monkeypatch):
    fixture, index, files = prepared_intake
    spec = fixture[0]
    frozen = files["plan"]
    p = frozen["payload"]
    inputs = {role: files[role] for role in plan.input_roles(p)}
    monkeypatch.setattr(export, "inspect", lambda *args: pytest.fail("unexpected native transport read"))
    dossier, members = intake.build_dossier(index, index["sha256"], spec, spec["sha256"], files)
    assert (dossier, members) == workflow.build(frozen, frozen["sha256"], inputs)
    receipt = workflow.verify(dossier, dossier["sha256"], frozen, frozen["sha256"], members)
    assert receipt["payload"]["all_selected_metadata_calculations_independently_replayed"]
    assert not receipt["payload"]["original_scientific_replay_established"]


def test_intake_plan_retains_every_source_selection(prepared_intake):
    fixture, index, files = prepared_intake
    spec = fixture[0]["payload"]
    p = files["plan"]["payload"]
    for field in intake.SPEC_FIELDS:
        assert p[field] == spec[field]
    assert p["history_sha256"] == files["history"]["sha256"]
    assert p["sensitivity_sha256s"] == [files[intake._role("sensitivity", i)]["sha256"] for i in (1, 2, 3)]
    assert set(intake._member_order(spec)) == set(files)
    assert len(intake._member_order(spec)) == len(files)


def test_repeated_pair_reuses_derived_sensitivity_but_inspects_every_transport(native_history, monkeypatch):
    fixture = source_fixture(native_history, exact=False, joint_selected=False, anchored=False)
    native_calls, sensitivity_calls = [], []
    original_native = export.inspect
    original_sensitivity = sensitivity._from_verified
    def track_native(index, pin, files):
        native_calls.append(pin)
        return original_native(index, pin, files)
    def track_sensitivity(a, af, b, bf, report):
        sensitivity_calls.append((a["sha256"], b["sha256"]))
        return original_sensitivity(a, af, b, bf, report)
    monkeypatch.setattr(export, "inspect", track_native)
    monkeypatch.setattr(sensitivity, "_from_verified", track_sensitivity)
    _, files = derive(fixture)
    assert native_calls == [item[1] for item in fixture[1]]
    assert len(sensitivity_calls) == len(set(sensitivity_calls)) == 2
    assert files["sensitivity_01"] == files["sensitivity_03"]
    assert files["report"]["payload"]["selected_joint_spec_sha256"] is None
    assert not files["report"]["payload"]["optional_native_exact_matrix_checks_required_at_dossier_build"]


def test_no_optional_inputs_are_invented_when_unselected(native_history):
    fixture = source_fixture(native_history, exact=False, joint_selected=False, anchored=False)
    index, files = derive(fixture)
    p = files["report"]["payload"]
    assert "joint_spec" not in files
    assert not any(role.startswith("native_change_") for role in files)
    assert not p["independent_checkpoint_matched"]
    assert p["selected_joint_spec_sha256"] is None
    assert all(row["selected_native_change_sha256"] is None for row in p["by_adjacent_pair"])


@pytest.mark.parametrize("field,bad", [
    ("snapshot_index_sha256s", []),
    ("snapshot_index_sha256s", ["0"*64]),
    ("snapshot_index_sha256s", ["0"*64]*13),
    ("snapshot_index_sha256s", ["bad", "0"*64]),
    ("native_change_sha256s", []),
    ("joint_spec_sha256", True),
    ("expected_checkpoint", {"position": 0, "checkpoint_sha256": "0"*64}),
    ("expected_checkpoint", {"position": True, "checkpoint_sha256": "0"*64}),
])
def test_source_selection_must_be_exact_and_bounded(native_history, field, bad):
    fixture = source_fixture(native_history)
    spec = source_fields(fixture[0])
    spec[field] = bad
    with pytest.raises(ValueError):
        intake.freeze_spec(spec)


def test_source_spec_cannot_embed_path_or_credential(native_history):
    spec = source_fields(source_fixture(native_history)[0])
    with pytest.raises(ValueError, match="field roster"):
        intake.freeze_spec(dict(spec, input_dir="/private"))


def test_repeated_native_change_selection_cannot_disagree(native_history):
    spec = source_fields(source_fixture(native_history)[0])
    spec["native_change_sha256s"][2] = None
    with pytest.raises(ValueError, match="repeated intake pair"):
        intake.freeze_spec(spec)


@pytest.mark.parametrize("flag", intake.FALSE_FLAGS)
def test_source_spec_resealed_authority_claim_refused_before_any_native_read(native_history, monkeypatch, flag):
    spec, snapshots, computation, changes = source_fixture(native_history)
    bad = reseal(spec, lambda p: p.update({flag: True}))
    monkeypatch.setattr(export, "inspect", lambda *args: pytest.fail("native transport read"))
    with pytest.raises(ValueError, match="does not reproduce"):
        intake.derive(bad, bad["sha256"], snapshots, joint_spec=computation, native_changes=changes)


def test_wrong_source_spec_pin_refused_before_native_read(native_history, monkeypatch):
    spec, snapshots, computation, changes = source_fixture(native_history)
    monkeypatch.setattr(export, "inspect", lambda *args: pytest.fail("native transport read"))
    with pytest.raises(ValueError):
        intake.derive(spec, d("wrong source spec"), snapshots, joint_spec=computation, native_changes=changes)


def test_wrong_native_snapshot_sequence_refused_before_native_read(native_history, monkeypatch):
    spec, snapshots, computation, changes = source_fixture(native_history)
    monkeypatch.setattr(export, "inspect", lambda *args: pytest.fail("native transport read"))
    with pytest.raises(ValueError, match="snapshot sequence"):
        intake.derive(spec, spec["sha256"], list(reversed(snapshots)), joint_spec=computation, native_changes=changes)


def test_native_change_position_roster_is_checked_before_transport_read(native_history, monkeypatch):
    spec, snapshots, computation, changes = source_fixture(native_history)
    monkeypatch.setattr(export, "inspect", lambda *args: pytest.fail("native transport read"))
    with pytest.raises(ValueError, match="change position roster"):
        intake.derive(spec, spec["sha256"], snapshots, joint_spec=computation, native_changes={0: changes[0]})


def test_selected_joint_spec_budget_checked_across_distinct_pairs_before_read(native_history, monkeypatch):
    fixture = source_fixture(native_history, exact=False, per=1, total=plan.MAX_JOINT_NODES)
    monkeypatch.setattr(export, "inspect", lambda *args: pytest.fail("native transport read"))
    with pytest.raises(ValueError, match="total joint enumeration budget"):
        derive(fixture)


def test_selected_joint_spec_cannot_be_missing(native_history, monkeypatch):
    spec, snapshots, _, changes = source_fixture(native_history)
    monkeypatch.setattr(export, "inspect", lambda *args: pytest.fail("native transport read"))
    with pytest.raises(ValueError):
        intake.derive(spec, spec["sha256"], snapshots, native_changes=changes)


def test_unselected_joint_spec_cannot_be_added(native_history, monkeypatch):
    spec, snapshots, _, changes = source_fixture(native_history, joint_selected=False)
    monkeypatch.setattr(export, "inspect", lambda *args: pytest.fail("native transport read"))
    with pytest.raises(ValueError, match="unexpected unselected"):
        intake.derive(spec, spec["sha256"], snapshots, joint_spec=joint.freeze_spec(0, 0), native_changes=changes)


def test_wrong_independent_checkpoint_refuses_before_native_change_reads(native_history, monkeypatch):
    spec, snapshots, computation, changes = source_fixture(native_history)
    spec = source_fields(spec)
    spec["expected_checkpoint"]["checkpoint_sha256"] = d("wrong checkpoint")
    bad = intake.freeze_spec(spec)
    _, loader = history._memory_loader(snapshots)
    with pytest.raises(ValueError, match="independently retained checkpoint"):
        intake._derive(bad, bad["sha256"], loader, computation,
                       lambda *args: pytest.fail("native change read"))


def test_native_change_result_association_refused_before_later_change_reads(native_history):
    spec, snapshots, computation, changes = source_fixture(native_history)
    wrong = reseal(changes[0], lambda p: p.update(previous_result_sha256=d("different result")))
    raw = source_fields(spec)
    raw["native_change_sha256s"] = [wrong["sha256"], None, wrong["sha256"]]
    spec = intake.freeze_spec(raw)
    _, loader = history._memory_loader(snapshots)
    calls = []
    def load(position, pin):
        calls.append(position)
        return wrong
    with pytest.raises(ValueError, match="result commitments"):
        intake._derive(spec, spec["sha256"], loader, computation, load)
    assert calls == [0]


def test_repeated_native_change_input_occurrence_is_still_authenticated(native_history):
    spec, snapshots, computation, changes = source_fixture(native_history)
    _, loader = history._memory_loader(snapshots)
    calls = []
    def load(position, pin):
        calls.append(position)
        if position == 0:
            return changes[0]
        return reseal(changes[2], lambda p: p.update(clinical_validation=True))
    with pytest.raises(ValueError):
        intake._derive(spec, spec["sha256"], loader, computation, load)
    assert calls == [0, 2]


def test_wrong_expected_intake_index_pin_refuses_source_replay(prepared_intake):
    fixture, index, files = prepared_intake
    spec, snapshots, computation, changes = fixture
    with pytest.raises(ValueError, match="differs from retained index"):
        intake.replay(spec, spec["sha256"], snapshots, d("other intake"),
                      joint_spec=computation, native_changes=changes)


def test_intake_index_role_roster_is_canonical_and_bound_to_source(prepared_intake):
    fixture, index, files = prepared_intake
    spec = fixture[0]
    p, header, entries = intake.index_header(index, index["sha256"], spec, spec["sha256"])
    assert list(entries) == sorted(files)
    assert entries["snapshot_01"]["native_sha256"] == entries["snapshot_03"]["native_sha256"]
    assert entries["snapshot_01"]["role_bound_sha256"] != entries["snapshot_03"]["role_bound_sha256"]
    assert header["aggregate_canonical_member_bytes"] == sum(len(qual.canonical(v)) for v in files.values())


@pytest.mark.parametrize("flag", intake.FALSE_FLAGS)
def test_resealed_intake_index_cannot_promote_authority(prepared_intake, flag):
    fixture, index, _ = prepared_intake
    spec = fixture[0]
    bad = reseal(index, lambda p: p.update({flag: True}))
    with pytest.raises(ValueError, match="unestablished authority"):
        intake.index_header(bad, bad["sha256"], spec, spec["sha256"])


def test_retained_source_index_commitment_cannot_be_changed_by_resealing_intake_index(prepared_intake):
    fixture, index, _ = prepared_intake
    spec = fixture[0]
    def mutate(p):
        row = next(r for r in p["entries"] if r["role"] == "snapshot_01")
        row["native_sha256"] = d("different")
    bad = reseal(index, mutate)
    with pytest.raises(ValueError, match="retained commitment"):
        intake.index_header(bad, bad["sha256"], spec, spec["sha256"])


def test_resealed_intake_report_cannot_claim_independent_prior_pin_retention(prepared_intake):
    fixture, _, files = prepared_intake
    spec = fixture[0]
    changed = dict(files, report=reseal(files["report"],
                   lambda p: p.update(derived_receipt_pins_independently_retained_before_intake=True)))
    index = intake._index(spec["payload"], spec["sha256"], changed)
    with pytest.raises(ValueError, match="report does not reproduce"):
        intake.inspect(index, index["sha256"], spec, spec["sha256"], changed)


def test_resealed_derived_plan_must_preserve_source_selection(prepared_intake):
    fixture, _, files = prepared_intake
    spec = fixture[0]
    raw = {key: copy.deepcopy(files["plan"]["payload"][key]) for key in plan.FIELDS}
    raw["expected_checkpoint"] = None
    changed = dict(files, plan=plan.freeze(raw))
    index = intake._index(spec["payload"], spec["sha256"], changed)
    with pytest.raises(ValueError, match="frozen source selection"):
        intake.inspect(index, index["sha256"], spec, spec["sha256"], changed)


def test_intake_metadata_budget_refuses_instead_of_truncating(native_history, monkeypatch):
    fixture = source_fixture(native_history)
    monkeypatch.setattr(intake, "LIMIT", 1)
    with pytest.raises(ValueError, match="metadata budget"):
        derive(fixture)
