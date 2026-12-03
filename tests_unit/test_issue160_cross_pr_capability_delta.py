"""Native capability changes remain distinct from selected mapping changes."""
import copy

import pytest

from tools import issue160_cross_pr_capability_delta as delta
from tools import issue160_cross_pr_native_acceptance as native
from tools import issue160_integration_gate as gate
from tools import issue160_native_capability_matrix as matrix
from tests_unit.test_issue160_combined_candidate_evidence import prepared
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_cross_pr_native_acceptance import successor, inputs, build


def make_inputs(previous, current):
    root, plan, pin, handoff, old, new = inputs(previous, current)
    acceptance = build((root, plan, pin, handoff, old, new))
    matrices = []
    for side, package in (("previous", old), ("current", new)):
        desc = plan["payload"][side]
        matrices.append(matrix.capture(root, package, desc["manifest_sha256"],
                                       desc["package_sha256"], authorized=True))
    frozen = delta.freeze(pin, acceptance["sha256"], matrices[0]["sha256"], matrices[1]["sha256"])
    return root, frozen, frozen["sha256"], plan, acceptance, handoff, old, new, *matrices


@pytest.fixture
def ready(prepared):
    return make_inputs(prepared, successor(prepared))


def capture(args):
    return delta.capture(*args, authorized=True)


def test_same_source_distinct_native_matrices(ready):
    value = capture(ready)
    p = value["payload"]
    assert p["both_native_matrices_reproduced"] and p["native_acceptance_reproduced"]
    assert p["same_checklist"] and p["same_requirement_mapping"] and p["same_capability_spec"]
    assert p["previous"]["identity"]["pr_number"] != p["current"]["identity"]["pr_number"]
    assert p["previous"]["matrix_sha256"] != p["current"]["matrix_sha256"]
    assert p["previous"]["candidate_complete_tree_sha256"] == p["current"]["candidate_complete_tree_sha256"]
    assert p["candidate_change_count"] == 0
    assert p["candidate_changes_outside_both_selected_rosters"] == 0
    assert p["artifact_membership_counts"]["retained"] == p["current"]["unique_selected_artifact_count"]
    assert p["requirement_membership_counts"]["retained"] == p["current"]["requirement_count"]
    assert p["capability_membership_counts"]["retained"] == p["current"]["capability_count"]
    assert sum(p["artifact_source_state_counts"].values()) == len(p["artifacts"])
    assert all(row["metadata_fields_changed_if_retained"] == []
               for row in p["requirements"] + p["capabilities"])
    assert all(row["independent_review_required"] and not row["subject_closed"]
               for row in p["requirements"] + p["capabilities"])
    assert p["closed_requirement_count"] == 0
    assert all(not p[key] for key in delta.FLAGS)
    assert delta.verify(value, value["sha256"], *ready, authorized=True) == value
    assert git(ready[0], "status", "--porcelain") == ""


def test_change_outside_selected_roster_is_not_discarded(prepared):
    p = capture(make_inputs(prepared, successor(prepared, changed_head=True)))["payload"]
    assert p["candidate_change_count"] == p["candidate_changes_outside_both_selected_rosters"] == 1
    row = p["candidate_changes"][0]
    assert row["path"] == "new-candidate-note.txt"
    assert row["outside_both_selected_rosters"] and row["independent_review_required"]
    assert not row["previous_selected"] and not row["current_selected"]
    assert row["previous_requirement_ids"] == row["current_requirement_ids"] == []
    assert not p["unselected_changes_irrelevant"]


def test_complete_candidate_delta_not_replaced_by_selected_anchor_subset(ready):
    p = capture(ready)["payload"]
    for row in p["artifacts"]:
        assert not row["candidate_tree_changed_at_exact_path"]
        assert row["previous"]["candidate_entry"] == row["current"]["candidate_entry"]
        assert row["requirement_link_delta"]["retained"] == row["current"]["linked_master_requirement_ids"]
        assert not row["semantic_equivalence_established"]
    for row in p["requirements"] + p["capabilities"]:
        assert not row["selected_path_delta"]["previous_only"]
        assert not row["selected_path_delta"]["current_only"]
        assert sum(row["retained_selected_path_source_state_counts"].values()) == len(
            row["selected_path_delta"]["retained"])
        assert row["previous_unavailable_selected_paths"] == row["current_unavailable_selected_paths"]


def source(state="present", oid="a"*40, requirements=None, capabilities=None):
    return {"candidate_state": state, "candidate_entry": {"mode": "100644", "type": "blob", "oid": oid}
            if state == "present" else None,
            "linked_master_requirement_ids": ["r001"] if requirements is None else requirements,
            "linked_capability_ids": ["cap"] if capabilities is None else capabilities}


@pytest.mark.parametrize("old,new,state", [
    (None, source(), "selected_only_after"),
    (source(), None, "selected_only_before"),
    (source(), source(), "same_present_entry"),
    (source(), source(oid="b"*40), "changed_present_entry"),
    (source("missing"), source(), "became_present"),
    (source(), source("wrong_type"), "became_unavailable"),
    (source("missing"), source("wrong_type"), "unavailable_both"),
])
def test_artifact_state_truth_table(old, new, state):
    assert delta._artifact_state(old, new) == state


def test_mapping_only_change_distinguished_from_exact_git_change():
    old, new = source(requirements=["r001"]), source(requirements=["r002"])
    rows = delta._artifact_rows({"path": old}, {"path": new}, {})
    row = rows[0]
    assert row["source_state"] == "same_present_entry"
    assert not row["candidate_tree_changed_at_exact_path"]
    assert row["requirement_link_delta"] == {
        "retained": [], "previous_only": ["r001"], "current_only": ["r002"]}
    assert row["independent_review_required"]


def test_changed_git_entry_bound_to_native_delta():
    old, new = source(), source(oid="b"*40)
    change = {"path": "path", "kind": "modified",
              "before_entry": old["candidate_entry"], "after_entry": new["candidate_entry"]}
    row = delta._artifact_rows({"path": old}, {"path": new}, {"path": change})[0]
    assert row["source_state"] == "changed_present_entry"
    assert row["candidate_tree_changed_at_exact_path"]
    with pytest.raises(gate.GateError, match="unchanged selected"):
        delta._artifact_rows({"path": old}, {"path": new}, {})
    change["after_entry"] = old["candidate_entry"]
    with pytest.raises(gate.GateError, match="current selected entry"):
        delta._artifact_rows({"path": old}, {"path": new}, {"path": change})


@pytest.mark.parametrize("kind", ["authority", "plan_pin", "acceptance_pin", "wrong_matrix_pin",
                                  "swap_matrices", "row_budget", "reference_budget"])
def test_invalid_preflight_refused_before_native_replay(ready, monkeypatch, kind):
    args = list(ready)
    allowed = True
    if kind == "authority":
        allowed = 1
    elif kind == "plan_pin":
        args[2] = "f"*64
    elif kind == "acceptance_pin":
        args[4] = gate.seal(native.REPORT, dict(args[4]["payload"], current_release_authorized=True))
    elif kind == "wrong_matrix_pin":
        p = args[1]["payload"]
        args[1] = delta.freeze(p["native_plan_sha256"], p["native_acceptance_sha256"],
                               p["previous_matrix_sha256"], "f"*64)
        args[2] = args[1]["sha256"]
    elif kind == "swap_matrices":
        args[8], args[9] = args[9], args[8]
    elif kind == "row_budget":
        monkeypatch.setattr(delta, "MAX_ROWS", 1)
    else:
        monkeypatch.setattr(delta, "MAX_REFS", 1)
    monkeypatch.setattr(native, "_capture_preflight",
                        lambda *a, **k: pytest.fail("invalid matrix reached native replay"))
    with pytest.raises(gate.GateError):
        delta.capture(*args, authorized=allowed)


def test_resealed_matrix_cannot_hide_semantic_metadata(ready):
    args = list(ready)
    p = copy.deepcopy(args[9]["payload"])
    p["requirements"][0]["remaining_gap"] = "fabricated claim"
    args[9] = gate.seal(matrix.SCHEMA, p)
    plan = args[1]["payload"]
    args[1] = delta.freeze(plan["native_plan_sha256"], plan["native_acceptance_sha256"],
                           plan["previous_matrix_sha256"], args[9]["sha256"])
    args[2] = args[1]["sha256"]
    with pytest.raises(gate.GateError, match="does not reproduce"):
        capture(args)


@pytest.mark.parametrize("kind", ["closure", "historical", "artifact", "requirement", "count", "delta"])
def test_resealed_comparison_does_not_replace_native_replay(ready, kind):
    value = capture(ready)
    p = copy.deepcopy(value["payload"])
    if kind == "closure":
        p["closed_requirement_count"] = 1
    elif kind == "historical":
        p["historical_requirement_approval_transferred"] = True
    elif kind == "artifact":
        p["artifacts"].pop()
    elif kind == "requirement":
        p["requirements"][0]["subject_closed"] = True
    elif kind == "count":
        p["artifact_source_state_counts"]["same_present_entry"] += 1
    else:
        p["candidate_change_count"] = 1
    forged = gate.seal(delta.REPORT, p)
    with pytest.raises(gate.GateError, match="does not reproduce"):
        delta.verify(forged, forged["sha256"], *ready, authorized=True)


def test_cli_roundtrip(ready, tmp_path, capsys):
    root, plan, pin, native_plan, accepted, handoff, old, new, a, b = ready
    common = ["--repository", str(root)]
    for name, value in (("native-plan", native_plan), ("native-acceptance", accepted),
                        ("handoff", handoff), ("previous-matrix", a), ("current-matrix", b)):
        path = tmp_path / (name + ".json")
        gate.write_json(path, value)
        common.extend(("--" + name, str(path)))
    for name, raw in (("previous-package", old), ("current-package", new)):
        path = tmp_path / (name + ".zip")
        path.write_bytes(raw)
        common.extend(("--" + name, str(path)))
    p = plan["payload"]
    pins = []
    for name in ("native-plan", "native-acceptance", "previous-matrix", "current-matrix"):
        pins.extend(("--" + name + "-sha256", p[name.replace("-", "_") + "_sha256"]))
    frozen, report, replay = (tmp_path / name for name in ("plan.json", "report.json", "replay.json"))
    def run(action, target, *extra):
        code = delta.main([action, *common, "--output", str(target), *extra])
        output = capsys.readouterr()
        return code, output.out.strip()
    assert run("freeze", frozen, *pins)[0] == 2
    assert run("freeze", frozen, *pins, "--confirm-private-custody") == (0, pin)
    flags = ["--plan", str(frozen), "--plan-sha256", pin, "--confirm-private-custody"]
    code, report_pin = run("capture", report, *flags)
    assert code == 0
    assert run("capture", report, *flags)[0] == 2
    assert run("verify", replay, *flags, "--report", str(report), "--report-sha256", report_pin) == (0, report_pin)
    assert replay.read_bytes() == report.read_bytes()
