"""Candidate bootstrap retains explicit scope and refuses substituted boundaries."""
import copy

import pytest

from tools import issue160_candidate_bootstrap as bootstrap
from tools import issue160_ci_evidence as ci
from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate
from tools import issue160_provider_roster as provider
from tests_unit.test_issue160_combined_candidate_evidence import prepared, prepare
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_cross_pr_provider_review import provider_inputs
from tests_unit.test_issue160_provider_roster import raw, update_all


def inputs(value, *, mode=None, edit=None, extra=()):
    roster, rp = value[3:5]
    identity = value[1]["payload"]["identity"]
    core = value[7]["ci_plan"]
    triple, pins = provider_inputs(value, edit=edit, extra=extra)
    exported = triple[2]
    spec = {"schema": bootstrap.SPEC, "identity": identity, "workflow_id": core["workflow_id"],
            "candidate_head_ref": "branch-%d" % identity["pr_number"],
            "source_commit_mode": mode or ("checkout" if roster["candidate_commit"] == identity["checkout_sha"] else "head"),
            "scope_note": roster["scope_note"],
            "dependencies": [{"number": row["number"], "base_ref": row["base_ref"],
                              "base_sha": row["base_commit"], "head_ref": "branch-%d" % row["number"],
                              "head_sha": row["head_commit"]} for row in roster["branches"]]}
    plan = bootstrap.freeze(spec)
    return plan, plan["sha256"], exported, pins["export_sha256"]


@pytest.fixture
def ready(prepared):
    return inputs(prepared)


def capture(args):
    return bootstrap.capture(*args, authorized=True)


def test_exact_proposal_reproduces_canonical_existing_plans(prepared, ready):
    value = capture(ready)
    p = value["payload"]
    assert p["proposal_available"] and p["proposal_blockers"] == []
    assert p["source_roster_proposal"] == prepared[3]
    assert p["source_roster_proposal_sha256"] == prepared[4]
    assert p["core_ci_plan_proposal"] == prepared[7]["ci_plan"]
    assert p["core_ci_plan_proposal_sha256"] == ci.pin_plan(prepared[7]["ci_plan"])
    assert p["canonical_provider_scope_blockers"] == []
    assert p["candidate"]["exact_candidate_identity_observed"]
    assert p["dependency_state_counts"] == {"exact_declared_boundary_observed": 2,
                                            "boundary_differs": 0, "metadata_incomplete": 0}
    assert p["unclassified_open_pr_count"] == 0
    assert all(not p[key] for key in bootstrap.FLAGS)
    assert p["local_git_binding_required"] and p["closed_requirement_count"] == 0
    assert bootstrap.verify(value, value["sha256"], *ready, authorized=True) == value


def test_local_source_binding_replays_actual_objects_and_exact_audit(prepared, ready):
    value = capture(ready)
    args = (prepared[0], value, value["sha256"], *ready)
    bound = bootstrap.bind(*args, authorized=True)
    p = bound["payload"]
    assert p["local_git_objects_replayed"] and p["source_audit_replayed"]
    assert p["head_and_checkout_trees_identical"]
    assert p["source_roster"] == prepared[3]
    assert p["source_audit"] == audit.capture(prepared[0], prepared[3], prepared[4])
    assert p["source_audit_sha256"] == p["source_audit"]["sha256"]
    assert p["checkout_complete_tree_sha256"] == p["source_audit"]["payload"]["candidate_tree_sha256"]
    assert bootstrap.verify_binding(bound, bound["sha256"], *args, authorized=True) == bound
    assert git(prepared[0], "status", "--porcelain") == ""


def test_checkout_tree_difference_requires_explicit_checkout_scope(graph):
    value = prepare(graph, checkout_differs=True, source_checkout=True)
    correct = inputs(value)
    report = capture(correct)
    bound = bootstrap.bind(value[0], report, report["sha256"], *correct, authorized=True)
    assert not bound["payload"]["head_and_checkout_trees_identical"]
    assert bound["payload"]["source_roster"]["candidate_commit"] == value[1]["payload"]["identity"]["checkout_sha"]
    wrong = inputs(value, mode="head")
    report = capture(wrong)
    assert report["payload"]["proposal_available"]
    with pytest.raises(gate.GateError, match="not the exact checkout tree"):
        bootstrap.bind(value[0], report, report["sha256"], *wrong, authorized=True)


def test_new_open_pr_not_automatically_in_declared_roster(prepared):
    identity = prepared[1]["payload"]["identity"]
    args = inputs(prepared, extra=[raw(199, identity["base_sha"], "9"*40)])
    p = capture(args)["payload"]
    assert p["proposal_available"]
    assert p["source_roster_proposal"] == prepared[3]
    assert p["unclassified_open_pr_count"] == 1
    assert p["unclassified_open_prs"][0]["number"] == 199
    assert "unclassified_open_pr:199" in p["canonical_provider_scope_blockers"]
    assert not p["scope_independently_approved"]


@pytest.mark.parametrize("field,value", [("head", {"ref": "moved", "sha": "9"*40}),
                                          ("base", {"ref": "other", "sha": "8"*40})])
def test_moved_declared_boundary_never_substituted(prepared, field, value):
    def edit(export):
        row = next(item for item in export["details"] if item["number"] == 1)
        update_all(export, 1, **{field: dict(row[field], **value)})
    p = capture(inputs(prepared, edit=edit))["payload"]
    assert not p["proposal_available"]
    assert p["source_roster_proposal"] is None
    assert p["core_ci_plan_proposal"] is None
    assert p["canonical_provider_observation"] is None
    assert p["declared_dependency_rows"][0]["state"] == "boundary_differs"
    assert any("frozen_boundary_differs:" in x for x in p["proposal_blockers"])


def test_missing_detail_and_closed_pr_remain_explicit(prepared):
    def edit(export):
        export["details"] = [row for row in export["details"] if row["number"] != 1]
        for side in ("before", "after"):
            export[side]["pages"][0]["items"] = [row for row in export[side]["pages"][0]["items"] if row["number"] != 2]
        next(row for row in export["details"] if row["number"] == 2).update(state="closed", merged=False)
    p = capture(inputs(prepared, edit=edit))["payload"]
    assert not p["proposal_available"]
    assert p["dependency_state_counts"]["metadata_incomplete"] == 2
    assert "dependency:1:detail_not_supplied" in p["proposal_blockers"]
    assert "dependency:2:dependency_not_open" in p["proposal_blockers"]


def test_main_drift_blocks_proposal(prepared):
    def edit(export):
        export["after"]["main_ref"]["object"]["sha"] = "9"*40
    p = capture(inputs(prepared, edit=edit))["payload"]
    assert not p["proposal_available"]
    assert p["proposal_blockers"] == ["main_base_differs:after"]


def test_wrong_candidate_merge_preview_blocks_proposal(prepared):
    n = prepared[1]["payload"]["identity"]["pr_number"]
    def edit(export):
        next(row for row in export["details"] if row["number"] == n)["merge_commit_sha"] = "f"*40
    p = capture(inputs(prepared, edit=edit))["payload"]
    assert not p["proposal_available"]
    assert "candidate:candidate_merge_preview_differs_from_tested_checkout" in p["proposal_blockers"]


def test_wrong_candidate_ref_blocks_proposal(prepared):
    n = prepared[1]["payload"]["identity"]["pr_number"]
    def edit(export):
        row = next(item for item in export["details"] if item["number"] == n)
        update_all(export, n, head=dict(row["head"], ref="wrong-candidate"))
    p = capture(inputs(prepared, edit=edit))["payload"]
    assert not p["proposal_available"]
    assert "candidate:candidate_head_ref_differs" in p["proposal_blockers"]


@pytest.mark.parametrize("kind", ["empty", "duplicate", "candidate", "same_ref", "wrong_repository",
                                  "wrong_mode", "bad_oid", "extra", "bool_number"])
def test_invalid_spec_refused(ready, kind):
    spec = copy.deepcopy(ready[0]["payload"]["spec"])
    rows = spec["dependencies"]
    if kind == "empty":
        spec["dependencies"] = []
    elif kind == "duplicate":
        rows.append(rows[0])
    elif kind == "candidate":
        rows[0]["number"] = spec["identity"]["pr_number"]
    elif kind == "same_ref":
        rows[0]["head_ref"] = rows[0]["base_ref"]
    elif kind == "wrong_repository":
        spec["identity"]["repository"] = "other/repo"
    elif kind == "wrong_mode":
        spec["source_commit_mode"] = "auto"
    elif kind == "bad_oid":
        rows[0]["head_sha"] = "short"
    elif kind == "extra":
        spec["approved"] = True
    else:
        rows[0]["number"] = True
    with pytest.raises(gate.GateError):
        bootstrap.freeze(spec)


@pytest.mark.parametrize("position", [1, 3])
def test_independent_wrong_pins_refused(ready, position):
    args = list(ready)
    args[position] = "f"*64
    with pytest.raises(gate.GateError):
        capture(args)


def test_resealed_report_cannot_substitute_frozen_proposal(ready):
    value = capture(ready)
    p = copy.deepcopy(value["payload"])
    p["source_roster_proposal"]["branches"][0]["head_commit"] = "f"*40
    bad = gate.seal(bootstrap.REPORT, p)
    with pytest.raises(gate.GateError, match="does not reproduce"):
        bootstrap.verify(bad, bad["sha256"], *ready, authorized=True)


def test_binding_refuses_forged_report_before_git(prepared, ready, monkeypatch):
    value = capture(ready)
    p = dict(value["payload"], scope_independently_approved=True)
    bad = gate.seal(bootstrap.REPORT, p)
    monkeypatch.setattr(gate, "Git", lambda *a: pytest.fail("invalid report accessed Git"))
    with pytest.raises(gate.GateError):
        bootstrap.bind(prepared[0], bad, bad["sha256"], *ready, authorized=True)


def test_cli_private_freeze_capture_bind_roundtrip(prepared, ready, tmp_path, capsys):
    plan, pp, exported, ep = ready
    spec, exp = tmp_path / "spec.json", tmp_path / "provider.json"
    gate.write_json(spec, plan["payload"]["spec"])
    gate.write_json(exp, exported)
    frozen, report, binding, replay = (tmp_path / name for name in
                                       ("plan.json", "report.json", "binding.json", "replay.json"))
    common = ["--confirm-private-custody"]
    assert bootstrap.main(["freeze", "--spec", str(spec), "--output", str(frozen)]) == 2
    assert bootstrap.main(["freeze", "--spec", str(spec), "--output", str(frozen), *common]) == 0
    assert capsys.readouterr().out.strip() == pp
    flags = ["--plan", str(frozen), "--plan-sha256", pp, "--provider-export", str(exp),
             "--provider-export-sha256", ep, *common]
    assert bootstrap.main(["capture", *flags, "--output", str(report)]) == 0
    rp = capsys.readouterr().out.strip()
    flags += ["--report", str(report), "--report-sha256", rp, "--repository", str(prepared[0])]
    assert bootstrap.main(["bind", *flags, "--output", str(binding)]) == 0
    bp = capsys.readouterr().out.strip()
    assert bootstrap.main(["verify-binding", *flags, "--binding", str(binding), "--binding-sha256", bp,
                           "--output", str(replay)]) == 0
    assert binding.read_bytes() == replay.read_bytes()
