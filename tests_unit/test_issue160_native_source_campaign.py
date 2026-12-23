"""Native campaign regressions on real Git objects and exact historical scopes."""
import copy
import json

import pytest

from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate
from tools import issue160_native_source_campaign as campaign
from tools import issue160_stack_consolidation as stack
from tests_unit.test_issue160_dependency_branch_audit import graph, git, put, commit, branch
from tests_unit.test_issue160_stack_consolidation import build_target, boundary


@pytest.fixture
def spec(graph):
    root, original, _ = graph
    main, head = original["main_commit"], original["candidate_commit"]
    old = dict(build_target(root, main, head), pr_number=170, head_ref="old")
    put(root, "common.py", "first\n")
    put(root, "second.py", "new\n")
    put(root, "stacked.py", "stacked\n")
    tip = commit(root, "restore exact proposal entries")
    put(root, "extra.py", "additional candidate change\n")
    final = commit(root, "new candidate")
    new = dict(build_target(root, main, final), pr_number=172, head_ref="new")
    prior = dict(copy.deepcopy(original), candidate_pr=170, candidate_commit=old["checkout_sha"])
    current = dict(copy.deepcopy(original), candidate_pr=172, candidate_commit=new["checkout_sha"],
                   branches=[*copy.deepcopy(original["branches"]), branch(170, main, head),
                             branch(171, head, tip, base_ref="old")])
    return root, {"schema": campaign.SPEC, "repository": audit.REPOSITORY, "issue": 160,
                  "candidates": [{"target": old, "roster": prior}, {"target": new, "roster": current}],
                  "stack": {"schema": stack.SPEC, "repository": audit.REPOSITORY, "issue": 160,
                            "stack": [boundary(170, None, "main", "old", main, head),
                                      boundary(171, 170, "old", "tip", head, tip)], "target": new}}


def freeze(value):
    return campaign.freeze(value, gate.digest(campaign.normalize(value)))


def capture(spec):
    root, value = spec
    plan = freeze(value)
    return campaign.capture({"170": root, "172": root}, plan, plan["sha256"], authorized=True)


def test_native_campaign_replays_two_candidates_without_source_text(spec):
    root, value = spec
    result = capture(spec)
    p = result["payload"]
    a, b = p["previous"], p["current"]
    assert a["dependency_count"] == 4 and b["dependency_count"] == 6
    assert a["proposal_reference_count"] == 6 and b["proposal_reference_count"] == 12
    assert a["candidate_state_counts"] == {"matches_proposal": 2, "matches_fork_base": 3,
                                           "different_from_both": 1}
    assert a["unique_proposal_path_count"] == 5
    assert a["unique_nonmatching_path_count"] == 3
    assert a["native_audit_reproduced"] and b["native_audit_reproduced"]
    assert a["head_tree_equals_checkout_tree"] and b["head_tree_equals_checkout_tree"]
    for row, item in zip((a, b), value["candidates"]):
        roster = item["roster"]
        native = audit.capture(root, roster, audit.pin_roster(roster))
        assert native["sha256"] == row["native_audit_sha256"]
        assert row["checkout_complete_tree_sha256"] == native["payload"]["candidate_tree_sha256"]
        assert row["merge_identity"]["parents"] == [item["target"]["base_sha"], item["target"]["head_sha"]]
    shared = p["shared_proposals"]
    assert shared["shared_reference_count"] == shared["new_dependency_reference_count"] == 6
    assert shared["shared_candidate_entry_changed_count"] == 4
    assert shared["shared_candidate_entry_unchanged_count"] == 2
    assert shared["exact_to_nonexact_reference_count"] == 0
    assert shared["nonexact_to_exact_reference_count"] == 3
    assert sum(row["count"] for row in shared["state_transitions"]) == 6
    assert p["native_stack"]["stack_boundary_count"] == 2
    assert p["native_stack"]["native_stack_reproduced"]
    assert p["native_stack"]["main_base_unchanged"]
    assert not p["native_stack"]["proposed_checkout_tree_equals_stack_tip"]
    assert p["native_stack"]["transition_summaries"][-2]["changed_path_count"] == 1
    assert p["native_stack"]["transition_summaries"][-1]["changed_path_count"] == 0
    assert all(not p[key] for key in campaign.FLAGS)
    assert p["closed_requirement_count"] == p["closed_dependency_count"] == 0
    assert all("common.py" not in json.dumps(row) for row in (a, b, shared, p["native_stack"]))
    plan = freeze(value)
    assert campaign.verify(result, result["sha256"], {"170": root, "172": root},
                           plan, plan["sha256"], authorized=True) == result
    assert git(root, "status", "--porcelain") == ""


@pytest.mark.parametrize("kind", ["omitted", "extra", "modified", "wrong_checkout", "wrong_main",
                                  "wrong_stack_target", "wrong_stack_base", "wrong_order", "wrong_pin"])
def test_invalid_scope_refused_before_git(spec, monkeypatch, kind):
    _, original = spec
    value = copy.deepcopy(original)
    old, new = value["candidates"]
    if kind == "omitted":
        new["roster"]["branches"].pop(0)
    elif kind == "extra":
        new["roster"]["branches"].append(branch(999, old["target"]["base_sha"], old["target"]["head_sha"]))
    elif kind == "modified":
        new["roster"]["branches"][0]["title"] = "changed title"
    elif kind == "wrong_checkout":
        new["roster"]["candidate_commit"] = new["target"]["head_sha"]
    elif kind == "wrong_main":
        old["roster"]["main_commit"] = old["target"]["head_sha"]
    elif kind == "wrong_stack_target":
        value["stack"]["target"]["checkout_sha"] = "f"*40
    elif kind == "wrong_stack_base":
        value["stack"]["stack"][0]["base_sha"] = "f"*40
    elif kind == "wrong_order":
        value["candidates"].reverse()
    monkeypatch.setattr(gate, "Git", lambda *a: pytest.fail("invalid campaign accessed Git"))
    with pytest.raises(gate.GateError):
        if kind == "wrong_pin":
            campaign.freeze(value, "f"*64)
        else:
            freeze(value)


def test_wrong_actual_merge_tree_refused(spec):
    root, value = spec
    value = copy.deepcopy(value)
    value["candidates"][0]["target"]["checkout_tree_sha"] = "f"*40
    with pytest.raises(gate.GateError, match="local merge tree differs"):
        capture((root, value))


def test_incomplete_repo_history_refused(spec, monkeypatch):
    _, value = spec
    plan = freeze(value)
    class Shallow:
        object_format = "sha1"
        def _run(self, *args):
            assert args == ("rev-parse", "--is-shallow-repository")
            return b"true\n"
    monkeypatch.setattr(gate, "Git", lambda *a: Shallow())
    with pytest.raises(gate.GateError, match="non-shallow"):
        campaign.capture({"170": "unused", "172": "unused"}, plan, plan["sha256"], authorized=True)


def test_resealed_summary_does_not_replace_original_native_replay(spec):
    root, value = spec
    report = capture(spec)
    plan = freeze(value)
    bad = gate.seal(campaign.REPORT, dict(report["payload"], merge_authorized=True))
    with pytest.raises(gate.GateError, match="does not reproduce"):
        campaign.verify(bad, bad["sha256"], {"170": root, "172": root}, plan, plan["sha256"], authorized=True)


def test_cli_exclusive_capture_and_verify(spec, tmp_path, capsys):
    root, value = spec
    inp, frozen, report, replay = (tmp_path / name for name in ("spec.json", "plan.json", "report.json", "replay.json"))
    gate.write_json(inp, value)
    plan = freeze(value)
    common = ["--confirm-private-custody"]
    assert campaign.main(["freeze", "--spec", str(inp), "--spec-sha256", plan["payload"]["spec_sha256"],
                          "--output", str(frozen), *common]) == 0
    assert capsys.readouterr().out.strip() == plan["sha256"]
    flags = [*common, "--plan", str(frozen), "--plan-sha256", plan["sha256"],
             "--previous-repository", str(root), "--current-repository", str(root)]
    assert campaign.main(["capture", *flags, "--output", str(report)]) == 0
    pin = capsys.readouterr().out.strip()
    assert campaign.main(["verify", *flags, "--report", str(report), "--report-sha256", pin,
                          "--output", str(replay)]) == 0
    assert report.read_bytes() == replay.read_bytes()
    assert campaign.main(["capture", *flags, "--output", str(report)]) == 2
