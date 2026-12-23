"""Fresh native evidence binds the exact target, not a prior stack PR."""
import copy

import pytest

from tools import issue160_cross_pr_native_acceptance as native
from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate
from tools import issue160_stack_consolidation as stack
from tools import issue160_stack_native_binding as binding
from tests_unit.test_issue160_combined_candidate_evidence import prepared, prepare
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_cross_pr_native_acceptance import package, successor
from tests_unit.test_issue160_stack_consolidation import boundary


def inputs(value, *, second_number=None):
    root, plan = value[:2]
    identity = plan["payload"]["identity"]
    first = value[3]["branches"][0]
    rows = [boundary(first["number"], None, first["base_ref"], "branch-%d" % first["number"],
                     first["base_commit"], first["head_commit"])]
    if second_number is not None:
        tip = git(root, "rev-parse", identity["head_sha"] + "^")
        rows.append(boundary(second_number, first["number"], "branch-%d" % first["number"],
                             "branch-%d" % second_number, first["head_commit"], tip))
    target = {key: identity[key] for key in ("pr_number", "base_sha", "head_sha",
                                             "checkout_sha", "checkout_tree_sha")}
    target.update(base_ref="main", head_ref="integration/target")
    spec = {"schema": stack.SPEC, "repository": audit.REPOSITORY, "issue": 160,
            "stack": rows, "target": target}
    sp = stack.freeze(spec)
    sr = stack.capture(root, sp, sp["sha256"], authorized=True)
    raw, mp, pp = package(value)
    desc = native.describe(raw, mp, pp, authorized=True)
    frozen = binding.freeze(sp, sp["sha256"], sr, sr["sha256"], desc)
    return root, frozen, frozen["sha256"], sp, sr, raw


@pytest.fixture
def ready(prepared):
    return inputs(prepared)


def capture(args):
    return binding.capture(*args, authorized=True)


def test_native_replay_exact_frozen_boundary_and_additional_dependency(ready):
    p = capture(ready)["payload"]
    assert p["target_native_package_replayed"] and p["stack_source_replayed"]
    assert p["stack_boundary_count"] == 1
    assert p["stack_scope_state_counts"] == {"exact_declared_boundary": 1,
                                             "declared_boundary_changed": 0, "not_declared": 0}
    assert p["additional_declared_dependency_prs"] == [2]
    assert p["all_frozen_stack_boundaries_declared_exactly"]
    assert p["stack_scope_observation_blockers"] == []
    assert p["native_observation_complete"] and not p["native_observation_blockers"]
    assert p["stack_net_change_not_exactly_present_in_checkout_count"] == 0
    row = p["stack_scope_rows"][0]
    assert row["frozen_boundary"]["head_sha"] == row["native_declared_boundary"]["head_commit"]
    assert row["native_source_observation"]["head_is_ancestor_of_candidate"]
    assert row["independent_review_required"] and not row["historical_obligation_resolved"]
    assert p["closed_requirement_count"] == p["closed_dependency_count"] == 0
    assert all(not p[key] for key in binding.FLAGS)
    value = capture(ready)
    assert binding.verify(value, value["sha256"], *ready, authorized=True) == value
    assert git(ready[0], "status", "--porcelain") == ""


def test_not_declared_stack_boundary_explicit_even_with_complete_native_observation(prepared):
    p = capture(inputs(prepared, second_number=170))["payload"]
    assert p["native_observation_complete"]
    assert not p["all_frozen_stack_boundaries_declared_exactly"]
    assert p["stack_scope_observation_blockers"] == ["stack_pr_not_declared:170"]
    assert p["stack_scope_state_counts"]["not_declared"] == 1
    row = p["stack_scope_rows"][1]
    assert row["state"] == "not_declared"
    assert row["native_declared_boundary"] is None
    assert row["changed_frozen_fields"] is None
    assert row["native_source_observation"] is None
    assert not row["historical_obligation_resolved"]


def test_declared_branch_with_different_base_and_head_not_equivalent(prepared):
    p = capture(inputs(prepared, second_number=2))["payload"]
    assert p["native_observation_complete"]
    assert p["stack_scope_state_counts"]["declared_boundary_changed"] == 1
    assert p["stack_scope_observation_blockers"] == ["stack_pr_declared_boundary_changed:2"]
    row = p["stack_scope_rows"][1]
    assert row["changed_frozen_fields"] == ["base_ref", "base_commit", "head_commit"]
    assert row["native_source_observation"] is not None
    assert not p["all_original_prs_resolved"]


def test_exact_merge_checkout_source_can_differ_from_pr_head(graph):
    value = prepare(graph, checkout_differs=True, source_checkout=True)
    p = capture(inputs(value))["payload"]
    identity = value[1]["payload"]["identity"]
    assert p["target_descriptor"]["source_candidate_commit"] == identity["checkout_sha"]
    assert p["target_descriptor"]["source_candidate_commit"] != identity["head_sha"]
    assert p["native_observation_complete"]
    assert p["proposed_checkout_complete_tree_sha256"]


def test_missing_fresh_native_archives_not_replaced_by_stack_history(prepared):
    value = successor(prepared, missing_archives=True)
    p = capture(inputs(value))["payload"]
    assert p["all_frozen_stack_boundaries_declared_exactly"]
    assert not p["native_observation_complete"]
    assert set(p["native_observation_blockers"]) == {
        "ci:installed_receipt_archive_not_supplied", "ci:citation_receipt_archive_not_supplied",
        "release:payload_comparison_archive_not_supplied"}
    assert not p["historical_ci_transferred"]


@pytest.mark.parametrize("kind", ["authority", "plan_pin", "stack_plan", "stack_report", "package_bytes"])
def test_invalid_preflight_refused_before_git(ready, monkeypatch, kind):
    args = list(ready)
    allowed = True
    if kind == "authority":
        allowed = 1
    elif kind == "plan_pin":
        args[2] = "f"*64
    elif kind == "stack_plan":
        args[3] = gate.seal(stack.PLAN, dict(args[3]["payload"], merge_authorized=True))
    elif kind == "stack_report":
        args[4] = gate.seal(stack.REPORT, dict(args[4]["payload"], closed_dependency_count=1))
    else:
        args[5] += b"extra"
    monkeypatch.setattr(gate, "Git", lambda *a: pytest.fail("invalid inputs accessed Git"))
    with pytest.raises(gate.GateError):
        binding.capture(*args, authorized=allowed)


@pytest.mark.parametrize("field", ["pr_number", "base_sha", "head_sha", "checkout_sha", "checkout_tree_sha"])
def test_other_native_identity_cannot_bind_same_stack_plan(ready, field):
    _, plan, _, sp, sr, _ = ready
    desc = copy.deepcopy(plan["payload"]["target_descriptor"])
    if field == "pr_number":
        desc["identity"][field] += 1
    else:
        desc["identity"][field] = "f"*40
    with pytest.raises(gate.GateError):
        binding.freeze(sp, sp["sha256"], sr, sr["sha256"], desc)


def test_resealed_binding_requires_exact_original_native_replay(ready):
    value = capture(ready)
    p = copy.deepcopy(value["payload"])
    p["all_original_prs_resolved"] = True
    forged = gate.seal(binding.REPORT, p)
    with pytest.raises(gate.GateError, match="does not reproduce"):
        binding.verify(forged, forged["sha256"], *ready, authorized=True)


def test_cli_freeze_capture_verify_exact_private_inputs(ready, tmp_path, capsys):
    root, plan, pin, sp, sr, raw = ready
    paths = {}
    for key, value in (("stack-plan", sp), ("stack-report", sr)):
        path = tmp_path / (key + ".json")
        gate.write_json(path, value)
        paths[key] = str(path)
    package_path = tmp_path / "package.zip"
    package_path.write_bytes(raw)
    common = ["--stack-plan", paths["stack-plan"], "--stack-report", paths["stack-report"],
              "--package", str(package_path), "--confirm-private-custody"]
    d = plan["payload"]["target_descriptor"]
    pins = ["--stack-plan-sha256", sp["sha256"], "--stack-report-sha256", sr["sha256"],
            "--manifest-sha256", d["manifest_sha256"], "--package-sha256", d["package_sha256"]]
    frozen, report, replay = (tmp_path / name for name in ("plan.json", "report.json", "replay.json"))
    assert binding.main(["freeze", *common, *pins, "--output", str(frozen)]) == 0
    assert capsys.readouterr().out.strip() == pin
    flags = ["--repository", str(root), "--plan", str(frozen), "--plan-sha256", pin]
    assert binding.main(["capture", *common, *flags, "--output", str(report)]) == 0
    rp = capsys.readouterr().out.strip()
    assert binding.main(["verify", *common, *flags, "--report", str(report), "--report-sha256", rp,
                         "--output", str(replay)]) == 0
    assert report.read_bytes() == replay.read_bytes()
