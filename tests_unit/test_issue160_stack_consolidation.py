"""Real synthetic Git stack ancestry and exact source accounting regressions."""
import copy

import pytest

from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate
from tools import issue160_stack_consolidation as stack
from tests_unit.test_issue160_citation_traceability import git, write, commit


def build_target(root, base, head, *, tree=None):
    if tree is None:
        tree = git(root, "rev-parse", head + "^{tree}")
    merge = git(root, "commit-tree", tree, "-p", base, "-p", head, "-m", "synthetic checkout")
    return {"pr_number": 180, "base_ref": "main", "head_ref": "integration/final",
            "base_sha": base, "head_sha": head, "checkout_sha": merge, "checkout_tree_sha": tree}


def boundary(number, base_number, base_ref, head_ref, base, head):
    return {"pr_number": number, "base_pr_number": base_number, "base_ref": base_ref,
            "head_ref": head_ref, "base_sha": base, "head_sha": head}


@pytest.fixture
def graph(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-b", "main")
    git(root, "config", "user.name", "Synthetic reviewer")
    git(root, "config", "user.email", "review@example.invalid")
    for path in ("shared.txt", "returned.txt", "removed.txt", "main-only.txt", "unchanged.txt"):
        write(root, path, "original\n")
    main = commit(root, "original main")
    git(root, "checkout", "-b", "first")
    write(root, "shared.txt", "first\n")
    write(root, "returned.txt", "intermediate\n")
    write(root, "transient.txt", "transient\n")
    (root / "removed.txt").unlink()
    first = commit(root, "first candidate")
    git(root, "checkout", "-b", "second")
    write(root, "shared.txt", "stack final\n")
    write(root, "returned.txt", "original\n")
    (root / "transient.txt").unlink()
    write(root, "stack-only.txt", "stack-only\n")
    second = commit(root, "second candidate")
    git(root, "checkout", "main")
    write(root, "shared.txt", "main drift\n")
    write(root, "main-only.txt", "new main\n")
    write(root, "main-new.txt", "main addition\n")
    current_main = commit(root, "new main")
    git(root, "checkout", "-b", "candidate", second)
    write(root, "removed.txt", "original\n")
    write(root, "extra.txt", "extra candidate change\n")
    head = commit(root, "extra head")
    git(root, "checkout", "-b", "resolution", head)
    write(root, "shared.txt", "resolution differing from both\n")
    write(root, "main-only.txt", "new main\n")
    write(root, "main-new.txt", "main addition\n")
    resolution = commit(root, "construct exact synthetic merge tree")
    target = build_target(root, current_main, head, tree=git(root, "rev-parse", resolution + "^{tree}"))
    spec = {"schema": stack.SPEC, "repository": audit.REPOSITORY, "issue": 160,
            "stack": [boundary(170, None, "main", "first", main, first),
                      boundary(171, 170, "first", "second", first, second)],
            "target": target}
    return root, spec


def observation(graph):
    root, spec = graph
    plan = stack.freeze(spec)
    return stack.capture(root, plan, plan["sha256"], authorized=True)


def test_all_intermediate_and_final_deltas_are_accounted(graph):
    root, spec = graph
    value = observation(graph)
    p = value["payload"]
    rows = {r["path"]: r for r in p["paths"]}
    assert set(rows) == {"shared.txt", "returned.txt", "transient.txt", "removed.txt", "stack-only.txt",
                         "main-only.txt", "main-new.txt", "extra.txt"}
    assert p["stack_boundary_count"] == 2 and p["transition_count"] == 5
    assert p["unique_navigation_path_count"] == 8
    assert p["unique_stack_changed_path_count"] == 5
    assert p["stack_net_changed_path_count"] == 3
    assert p["stack_changed_then_returned_path_count"] == 2
    assert p["paths_changed_only_outside_stack"] == 3
    assert p["stack_net_change_not_exactly_present_in_checkout_count"] == 2
    assert p["main_change_not_exactly_present_in_checkout_count"] == 1
    assert p["main_and_stack_changed_to_distinct_entries_count"] == 1
    assert p["extra_head_changed_path_count"] == 2
    assert p["checkout_changed_path_count"] == 3
    assert p["transition_reference_count"] == sum(row["transition_reference_count"] for row in rows.values())
    assert p["transition_reference_count"] == sum(row["changed_path_count"] for row in p["transitions"])
    assert rows["returned.txt"]["stack_net_state"] == "stack_changed_then_returned"
    assert rows["returned.txt"]["stack_boundary_reference_count"] == 2
    assert rows["transient.txt"]["original_main_entry"] is None
    assert rows["transient.txt"]["frozen_stack_tip_entry"] is None
    assert rows["transient.txt"]["stack_boundary_reference_count"] == 2
    assert rows["removed.txt"]["frozen_stack_tip_entry"] is None
    assert rows["removed.txt"]["stack_net_change_not_exactly_present_in_checkout"]
    assert rows["removed.txt"]["checkout_comparison_state"] == "matches_current_main_only"
    assert rows["main-only.txt"]["checkout_comparison_state"] == "matches_current_main_only"
    assert rows["shared.txt"]["checkout_comparison_state"] == "different_from_all_three"
    assert rows["shared.txt"]["main_and_stack_changed_to_distinct_entries"]
    assert rows["shared.txt"]["current_main_change_not_exactly_present_in_checkout"]
    assert rows["stack-only.txt"]["checkout_comparison_state"] == "matches_frozen_stack_tip"
    assert rows["extra.txt"]["stack_net_state"] == "outside_stack_delta"
    assert p["exact_local_git_observations_reproduced"] and p["fresh_main_target_native_evidence_required"]
    assert p["closed_requirement_count"] == p["closed_dependency_count"] == 0
    assert all(not p[key] for key in stack.FLAGS)
    assert all(row["independent_review_required"] and not row["semantic_preservation_established"]
               for row in rows.values())
    plan = stack.freeze(spec)
    assert stack.verify(value, value["sha256"], root, plan, plan["sha256"], authorized=True) == value
    assert git(root, "status", "--porcelain") == ""


def test_exact_equal_tip_tree_is_not_approval(graph):
    root, spec = graph
    spec = copy.deepcopy(spec)
    tip = spec["stack"][-1]["head_sha"]
    original = spec["stack"][0]["base_sha"]
    spec["target"] = build_target(root, original, tip)
    p = observation((root, spec))["payload"]
    assert p["main_base_unchanged"] and p["proposed_head_equals_stack_tip"]
    assert p["proposed_head_tree_equals_stack_tip"] and p["proposed_checkout_tree_equals_stack_tip"]
    assert p["stack_net_change_not_exactly_present_in_checkout_count"] == 0
    assert p["stack_changed_then_returned_path_count"] == 2
    assert p["transition_count"] == len(spec["stack"]) + 3
    assert p["transitions"][-1]["changed_path_count"] == 0
    assert not p["historical_ci_transferred"]
    assert not p["main_target_candidate_promoted"]


@pytest.mark.parametrize("kind", ["wrong_repo", "wrong_issue", "empty", "wrong_base_pr",
                                  "wrong_base_ref", "wrong_base_sha", "duplicate_pr", "duplicate_ref",
                                  "target_reuses_pr", "target_reuses_ref", "not_main", "short_oid",
                                  "unsafe_ref", "empty_boundary", "extra_field"])
def test_invalid_spec_is_refused_before_git(graph, monkeypatch, kind):
    _, spec = graph
    value = copy.deepcopy(spec)
    if kind == "wrong_repo":
        value["repository"] = "elsewhere/elsewhere"
    elif kind == "wrong_issue":
        value["issue"] = 161
    elif kind == "empty":
        value["stack"] = []
    elif kind == "wrong_base_pr":
        value["stack"][1]["base_pr_number"] = 999
    elif kind == "wrong_base_ref":
        value["stack"][1]["base_ref"] = "main"
    elif kind == "wrong_base_sha":
        value["stack"][1]["base_sha"] = "f"*40
    elif kind == "duplicate_pr":
        value["stack"][1]["pr_number"] = 170
    elif kind == "duplicate_ref":
        value["stack"][1]["head_ref"] = "first"
    elif kind == "target_reuses_pr":
        value["target"]["pr_number"] = 170
    elif kind == "target_reuses_ref":
        value["target"]["head_ref"] = "second"
    elif kind == "not_main":
        value["target"]["base_ref"] = "second"
    elif kind == "short_oid":
        value["target"]["checkout_sha"] = "abc"
    elif kind == "unsafe_ref":
        value["target"]["head_ref"] = "main@{1}"
    elif kind == "empty_boundary":
        value["stack"][1]["head_sha"] = value["stack"][1]["base_sha"]
    else:
        value["approved"] = True
    monkeypatch.setattr(gate, "Git", lambda *a: pytest.fail("invalid spec accessed Git"))
    with pytest.raises(gate.GateError):
        stack.freeze(value)


@pytest.mark.parametrize("kind", ["wrong_plan_pin", "not_authorized", "rewound_main", "wrong_ancestry",
                                  "wrong_parent_order", "wrong_tree", "missing_object", "tree_budget",
                                  "delta_budget"])
def test_invalid_local_objects_or_budget_refused(graph, monkeypatch, kind):
    root, spec = graph
    value = copy.deepcopy(spec)
    allowed = True
    if kind == "rewound_main":
        # A stack branch head is not a suitable descendant of original
        # main for this mutation; instead use an unrelated root commit.
        tree = git(root, "rev-parse", value["target"]["base_sha"] + "^{tree}")
        unrelated = git(root, "commit-tree", tree, "-m", "unrelated root")
        value["target"] = build_target(root, unrelated, value["target"]["head_sha"])
    elif kind == "wrong_ancestry":
        value["target"] = build_target(root, value["target"]["base_sha"], value["stack"][0]["head_sha"])
    elif kind == "wrong_parent_order":
        t = value["target"]
        t["checkout_sha"] = git(root, "commit-tree", t["checkout_tree_sha"], "-p", t["head_sha"],
                                "-p", t["base_sha"], "-m", "reversed parents")
    elif kind == "wrong_tree":
        value["target"]["checkout_tree_sha"] = "f"*40
    elif kind == "missing_object":
        value["target"]["head_sha"] = "f"*40
    elif kind == "not_authorized":
        allowed = 1
    elif kind == "tree_budget":
        monkeypatch.setattr(stack, "MAX_TREE_REFERENCES", 1)
    elif kind == "delta_budget":
        monkeypatch.setattr(stack, "MAX_DELTA_REFERENCES", 1)
    plan = stack.freeze(value)
    pin = "f"*64 if kind == "wrong_plan_pin" else plan["sha256"]
    with pytest.raises(gate.GateError):
        stack.capture(root, plan, pin, authorized=allowed)


@pytest.mark.parametrize("kind", ["closure", "history", "omit", "counts", "entry"])
def test_resealed_report_does_not_replace_git_replay(graph, kind):
    root, spec = graph
    value = observation(graph)
    p = copy.deepcopy(value["payload"])
    if kind == "closure":
        p["closed_dependency_count"] = 1
    elif kind == "history":
        p["historical_ci_transferred"] = True
    elif kind == "omit":
        p["paths"].pop()
    elif kind == "counts":
        p["stack_changed_then_returned_path_count"] = 0
    else:
        p["paths"][0]["proposed_checkout_entry"] = None
    forged = gate.seal(stack.REPORT, p)
    plan = stack.freeze(spec)
    with pytest.raises(gate.GateError, match="does not reproduce"):
        stack.verify(forged, forged["sha256"], root, plan, plan["sha256"], authorized=True)


def test_cli_exclusive_private_roundtrip(graph, tmp_path, capsys):
    root, spec = graph
    original = tmp_path / "spec.json"
    gate.write_json(original, spec)
    plan, report, replay = (tmp_path / name for name in ("plan.json", "report.json", "replay.json"))
    flags = ["--confirm-private-custody"]
    assert stack.main(["freeze", "--spec", str(original), "--output", str(plan)]) == 2
    assert stack.main(["freeze", "--spec", str(original), "--output", str(plan), *flags]) == 0
    pp = capsys.readouterr().out.strip()
    common = ["--repository", str(root), "--plan", str(plan), "--plan-sha256", pp, *flags]
    assert stack.main(["capture", *common, "--output", str(root / "unsafe.json")]) == 2
    assert stack.main(["capture", *common, "--output", str(report)]) == 0
    rp = capsys.readouterr().out.strip()
    assert stack.main(["verify", *common, "--report", str(report), "--report-sha256", rp,
                       "--output", str(replay)]) == 0
    assert replay.read_bytes() == report.read_bytes()
    assert stack.main(["capture", *common, "--output", str(report)]) == 2
