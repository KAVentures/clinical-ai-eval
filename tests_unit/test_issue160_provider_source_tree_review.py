"""Clone-free source comparison uses canonical exact path deltas, not ancestry claims."""
import copy

import pytest

from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate
from tools import issue160_provider_source_tree_review as review
from tests_unit.test_issue160_dependency_branch_audit import graph, put, commit
from tests_unit.test_issue160_provider_tree_proof import export


def inputs(root, roster):
    git = gate.Git(root)
    forks = [{"dependency_pr": row["number"],
              "fork_commit": audit._merge_base(git, row["base_commit"], row["head_commit"])}
             for row in roster["branches"]]
    commits = {roster["main_commit"], roster["candidate_commit"]}
    for row in roster["branches"]:
        commits.update((row["base_commit"], row["head_commit"]))
    commits.update(row["fork_commit"] for row in forks)
    exports, bindings = {}, []
    for oid in sorted(commits):
        tree = export(root, oid)
        root_oid = tree["sha"]
        exports[root_oid] = tree
        bindings.append({"commit": oid, "root_tree_oid": root_oid, "tree_export_sha256": gate.digest(tree)})
    plan = review.freeze(roster, audit.pin_roster(roster), forks, bindings)
    return plan, plan["sha256"], roster, exports


@pytest.fixture
def ready(graph):
    root, roster, _ = graph
    return inputs(root, roster)


def capture(args):
    return review.capture(*args, authorized=True)


def test_all_exact_path_deltas_match_native_local_audit(graph, ready):
    root, roster, base = graph
    result = capture(ready)
    p = result["payload"]
    native = audit.capture(root, roster, audit.pin_roster(roster))["payload"]
    assert p["main_tree_sha256"] == native["main_tree_sha256"]
    assert p["candidate_tree_sha256"] == native["candidate_tree_sha256"]
    assert p["branch_count"] == native["branch_count"] == 4
    assert p["proposal_reference_count"] == native["source_reference_count"] == 6
    assert p["unique_proposal_path_count"] == 5
    assert p["branches_with_nonempty_exact_proposals"] == 0
    assert p["branches_with_empty_proposals"] == 1
    assert p["shared_proposal_paths"] == native["shared_proposal_paths"]
    assert p["file_directory_proposal_overlaps"] == native["file_directory_proposal_overlaps"]
    for row, canonical in zip(p["branches"], native["branches"]):
        assert row["paths"] == canonical["paths"]
        assert row["candidate_counts"] == canonical["candidate_counts"]
        assert row["main_counts"] == canonical["main_counts"]
        assert row["declared_fork_commit"] == canonical["fork_commit"]
        assert row["head_ancestry_of_main"] is None
        assert row["head_ancestry_of_candidate"] is None
        assert row["semantic_review_still_required"] and row["native_fork_and_ancestry_review_required"]
        assert not row["supersession_authorized"]
    assert p["branches"][0]["declared_fork_commit"] == base
    assert not p["branches"][0]["declared_fork_equals_declared_base"]
    assert p["branches"][2]["declared_fork_equals_declared_base"]
    assert p["branches"][3]["empty_proposal"]
    assert not p["branches"][3]["all_nonempty_proposed_entries_match_candidate"]
    assert all(not p[key] for key in review.FLAGS)
    assert p["closed_requirement_count"] == p["closed_dependency_count"] == 0
    assert p["all_declared_root_tree_objects_reproduced"]
    assert review.verify(result, result["sha256"], *ready, authorized=True) == result


def test_exact_proposal_without_native_ancestry_proof(graph):
    root, roster, _ = graph
    put(root, "common.py", "other\n")
    put(root, "second.py", "new\n")
    roster["candidate_commit"] = commit(root, "same content without merge")
    p = capture(inputs(root, roster))["payload"]
    row = p["branches"][1]
    assert row["all_nonempty_proposed_entries_match_candidate"]
    assert row["head_ancestry_of_candidate"] is None
    assert row["semantic_review_still_required"]
    assert not row["supersession_authorized"]
    assert p["branches_with_nonempty_exact_proposals"] == 1


def test_forged_fork_declaration_is_not_authentication(graph, ready):
    # A different explicitly supplied fork may produce a different
    # exact path delta. Even if its tree is real, this non-native
    # report must never state that the fork is the unique merge base.
    root, roster, _ = graph
    plan, _, _, exports = ready
    p = plan["payload"]
    forks = copy.deepcopy(p["forks"])
    forks[0]["fork_commit"] = roster["main_commit"]
    needed = {roster["main_commit"], roster["candidate_commit"]}
    for row in roster["branches"]:
        needed.update((row["base_commit"], row["head_commit"]))
    needed.update(row["fork_commit"] for row in forks)
    bindings = [row for row in p["commit_tree_bindings"] if row["commit"] in needed]
    roots = {row["root_tree_oid"] for row in bindings}
    frozen = review.freeze(roster, audit.pin_roster(roster), forks, bindings)
    result = capture((frozen, frozen["sha256"], roster, {k: v for k, v in exports.items() if k in roots}))
    row = result["payload"]["branches"][0]
    assert row["declared_fork_equals_declared_base"]
    assert row["native_fork_and_ancestry_review_required"]
    assert not result["payload"]["declared_fork_commits_independently_verified"]


@pytest.mark.parametrize("kind", ["missing_fork", "duplicate_fork", "unexpected_fork", "missing_binding",
                                  "duplicate_binding", "unexpected_binding", "wrong_roster_pin",
                                  "inconsistent_root_pin"])
def test_freeze_requires_exact_independent_commit_and_fork_rosters(ready, kind):
    plan, _, roster, _ = ready
    p = plan["payload"]
    forks, bindings = copy.deepcopy(p["forks"]), copy.deepcopy(p["commit_tree_bindings"])
    rp = p["source_roster_sha256"]
    if kind == "missing_fork":
        forks.pop()
    elif kind == "duplicate_fork":
        forks[-1] = forks[0]
    elif kind == "unexpected_fork":
        forks[0]["dependency_pr"] = 9999
    elif kind == "missing_binding":
        bindings.pop()
    elif kind == "duplicate_binding":
        bindings[-1] = bindings[0]
    elif kind == "unexpected_binding":
        bindings[0]["commit"] = "f"*40
    elif kind == "wrong_roster_pin":
        rp = "f"*64
    else:
        bindings[1]["root_tree_oid"] = bindings[0]["root_tree_oid"]
        bindings[1]["tree_export_sha256"] = "f"*64
    with pytest.raises(gate.GateError):
        review.freeze(roster, rp, forks, bindings)


@pytest.mark.parametrize("kind", ["missing_export", "extra_export", "truncated_export",
                                  "wrong_plan_pin", "unauthorized", "byte_budget", "leaf_budget"])
def test_capture_refuses_invalid_retained_tree_inputs(ready, monkeypatch, kind):
    args = list(ready)
    allowed = True
    args[3] = copy.deepcopy(args[3])
    root = next(iter(args[3]))
    if kind == "missing_export":
        del args[3][root]
    elif kind == "extra_export":
        args[3]["f"*40] = args[3][root]
    elif kind == "truncated_export":
        args[3][root]["truncated"] = True
    elif kind == "wrong_plan_pin":
        args[1] = "f"*64
    elif kind == "unauthorized":
        allowed = 1
    elif kind == "byte_budget":
        monkeypatch.setattr(review, "MAX_AGGREGATE_TREE_BYTES", 1)
    else:
        monkeypatch.setattr(review, "MAX_AGGREGATE_LEAVES", 1)
    with pytest.raises(gate.GateError):
        review.capture(*args, authorized=allowed)


def test_resealed_report_cannot_suppress_source_differences(ready):
    value = capture(ready)
    p = copy.deepcopy(value["payload"])
    p["branches"][0]["paths"].pop()
    forged = gate.seal(review.REPORT, p)
    with pytest.raises(gate.GateError, match="does not reproduce"):
        review.verify(forged, forged["sha256"], *ready, authorized=True)


def test_cli_roundtrip_and_exact_export_directory_roster(ready, tmp_path, capsys):
    plan, pp, roster, exports = ready
    p = plan["payload"]
    paths = {}
    for key, value in (("roster", roster), ("forks", p["forks"]), ("bindings", p["commit_tree_bindings"])):
        path = tmp_path / (key + ".json")
        gate.write_json(path, value)
        paths[key] = str(path)
    original = tmp_path / "trees"
    original.mkdir()
    for root, value in exports.items():
        gate.write_json(original / (root + ".json"), value)
    frozen, report, replay = (tmp_path / name for name in ("plan.json", "report.json", "replay.json"))
    common = ["--roster", paths["roster"], "--confirm-private-custody"]
    assert review.main(["freeze", *common, "--roster-sha256", p["source_roster_sha256"],
                        "--forks", paths["forks"], "--bindings", paths["bindings"], "--output", str(frozen)]) == 0
    assert capsys.readouterr().out.strip() == pp
    flags = [*common, "--exports", str(original), "--plan", str(frozen), "--plan-sha256", pp]
    assert review.main(["capture", *flags, "--output", str(report)]) == 0
    rp = capsys.readouterr().out.strip()
    assert review.main(["verify", *flags, "--report", str(report), "--report-sha256", rp,
                        "--output", str(replay)]) == 0
    assert report.read_bytes() == replay.read_bytes()
    (original / "unexpected.json").write_text("{}")
    assert review.main(["capture", *flags, "--output", str(tmp_path / "bad.json")]) == 2
