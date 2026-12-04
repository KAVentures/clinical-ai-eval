"""Exact source tree binding against original commit bodies, including adverse graph states."""
import copy

import pytest

from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate
from tools import issue160_provider_source_tree_review as source
from tools import issue160_source_commit_binding as binding
from tests_unit.test_issue160_dependency_branch_audit import graph, git, put, commit
from tests_unit.test_issue160_provider_source_tree_review import inputs as source_inputs
from tests_unit.test_issue160_raw_commit_proof import bodies, freeze as freeze_commits


def inputs(root, roster, *, partial=False, alter=None):
    sp, spp, roster, exports = source_inputs(root, roster)
    p = sp["payload"]
    if alter is not None:
        sp, exports = alter(sp, exports)
        spp = sp["sha256"]
        p = sp["payload"]
    needed = [row["commit"] for row in p["commit_tree_bindings"]]
    all_oids = needed if partial else git(root, "rev-list", *needed).splitlines()
    objects = bodies(root, all_oids)
    cp, cpp, objects = freeze_commits(objects, binding.queries(roster))
    plan = binding.freeze(roster, sp, spp, cp, cpp)
    return plan, plan["sha256"], roster, sp, spp, exports, cp, cpp, objects


@pytest.fixture
def ready(graph):
    root, roster, _ = graph
    return inputs(root, roster)


def capture(args):
    return binding.capture(*args, authorized=True)


def test_full_source_graph_associations_match_native_local_audit(graph, ready):
    root, roster, _ = graph
    value = capture(ready)
    p = value["payload"]
    native = audit.capture(root, roster, audit.pin_roster(roster))["payload"]
    assert p["all_declared_commit_tree_associations_reproduced"]
    assert p["all_required_graph_questions_resolved_as_declared"]
    assert p["graph_review_blockers"] == []
    assert p["candidate_tree_sha256"] == native["candidate_tree_sha256"]
    assert p["source_proposal_reference_count"] == native["source_reference_count"]
    assert p["fork_state_counts"]["declared_unique_fork_matches"] == len(roster["branches"])
    assert p["declared_commit_association_count"] == len(ready[3]["payload"]["commit_tree_bindings"])
    for row, canonical in zip(p["dependency_graph_rows"], native["branches"]):
        assert row["dependency_pr"] == canonical["number"]
        assert row["declared_fork_commit"] == canonical["fork_commit"]
        assert row["head_ancestry_of_main"]["ancestor"] == canonical["head_is_ancestor_of_main"]
        assert row["head_ancestry_of_candidate"]["ancestor"] == canonical["head_is_ancestor_of_candidate"]
        assert row["candidate_counts"] == canonical["candidate_counts"]
        assert row["native_git_and_semantic_review_required"] and not row["supersession_authorized"]
    for row in p["commit_tree_associations"]:
        assert row["root_tree_oid"] == git(root, "rev-parse", row["commit"] + "^{tree}")
    assert p["main_ancestry_query"]["ancestor"] is True
    assert all(not p[key] for key in binding.FLAGS)
    assert p["closed_requirement_count"] == p["closed_dependency_count"] == 0
    assert binding.verify(value, value["sha256"], *ready, authorized=True) == value


def test_exact_proposal_match_without_ancestry_keeps_review_open(graph):
    root, roster, _ = graph
    put(root, "common.py", "other\n")
    put(root, "second.py", "new\n")
    roster["candidate_commit"] = commit(root, "match other proposal without merge")
    p = capture(inputs(root, roster))["payload"]
    row = p["dependency_graph_rows"][1]
    assert row["exact_proposal_match_without_candidate_ancestry"]
    assert row["all_nonempty_proposed_entries_match_candidate"]
    assert row["head_ancestry_of_candidate"]["ancestor"] is False
    assert row["native_git_and_semantic_review_required"] and not row["supersession_authorized"]
    assert p["graph_review_blockers"] == []


def test_incomplete_history_is_not_a_proven_unique_fork(graph):
    # A new intervening commit not in the endpoint roster causes a real
    # missing parent edge. Tree association remains independently proven.
    root, roster, _ = graph
    put(root, "intervening.py", "intermediate\n")
    omitted = commit(root, "intervening object")
    put(root, "later.py", "latest\n")
    roster["candidate_commit"] = commit(root, "latest")
    args = inputs(root, roster, partial=True)
    assert omitted not in args[-1]
    p = capture(args)["payload"]
    assert p["all_declared_commit_tree_associations_reproduced"]
    assert not p["all_required_graph_questions_resolved_as_declared"]
    assert "main_ancestry_not_proven" in p["graph_review_blockers"]
    assert p["main_ancestry_query"]["ancestor"] is None
    assert any("head_ancestry_unknown:candidate" in x for x in p["graph_review_blockers"])


def test_false_independently_declared_fork_is_detected_by_raw_history(graph):
    root, roster, _ = graph
    def alter(sp, exports):
        p = sp["payload"]
        forks = copy.deepcopy(p["forks"])
        forks[0]["fork_commit"] = roster["main_commit"]
        required = {roster["main_commit"], roster["candidate_commit"]}
        for row in roster["branches"]:
            required.update((row["base_commit"], row["head_commit"]))
        required.update(row["fork_commit"] for row in forks)
        rows = [row for row in p["commit_tree_bindings"] if row["commit"] in required]
        roots = {row["root_tree_oid"] for row in rows}
        return source.freeze(roster, audit.pin_roster(roster), forks, rows), {k:v for k,v in exports.items() if k in roots}
    p = capture(inputs(root, roster, alter=alter))["payload"]
    assert p["dependency_graph_rows"][0]["fork_state"] == "declared_fork_differs"
    assert "dependency:1:declared_fork_differs" in p["graph_review_blockers"]
    assert not p["all_required_graph_questions_resolved_as_declared"]


def test_real_tree_with_false_commit_association_is_refused(graph):
    root, roster, _ = graph
    def alter(sp, exports):
        p = sp["payload"]
        rows = copy.deepcopy(p["commit_tree_bindings"])
        a = next(row for row in rows if row["commit"] == roster["main_commit"])
        b = next(row for row in rows if row["commit"] == roster["candidate_commit"])
        a.update(root_tree_oid=b["root_tree_oid"], tree_export_sha256=b["tree_export_sha256"])
        roots = {row["root_tree_oid"] for row in rows}
        return source.freeze(roster, audit.pin_roster(roster), p["forks"], rows), {k:v for k,v in exports.items() if k in roots}
    args = inputs(root, roster, alter=alter)
    with pytest.raises(gate.GateError, match="contradicts original raw commit"):
        capture(args)


def test_no_cherry_picked_graph_queries(ready):
    _, _, roster, sp, spp, _, cp, cpp, objects = ready
    p = cp["payload"]
    changed, pin, _ = freeze_commits(objects, p["queries"][:-1])
    with pytest.raises(gate.GateError, match="exact source graph query roster"):
        binding.freeze(roster, sp, spp, changed, pin)


def test_resealed_binding_does_not_authorize_review(ready):
    value = capture(ready)
    bad = gate.seal(binding.REPORT, dict(value["payload"], source_tree_review_approved=True))
    with pytest.raises(gate.GateError, match="does not reproduce"):
        binding.verify(bad, bad["sha256"], *ready, authorized=True)


def test_cli_full_binding_and_query_roster(ready, tmp_path, capsys):
    plan, pin, roster, sp, spp, exports, cp, cpp, objects = ready
    paths = {}
    for key, value in (("roster", roster), ("source-plan", sp), ("commit-plan", cp)):
        path = tmp_path / (key + ".json")
        gate.write_json(path, value)
        paths[key] = str(path)
    trees, raw = tmp_path / "trees", tmp_path / "objects"
    trees.mkdir()
    raw.mkdir()
    for oid, value in exports.items():
        gate.write_json(trees / (oid + ".json"), value)
    for oid, data in objects.items():
        (raw / (oid + ".commit")).write_bytes(data)
    queried, frozen, report, replay = (tmp_path / name for name in ("queries.json", "plan.json", "report.json", "replay.json"))
    common = ["--roster", paths["roster"], "--confirm-private-custody"]
    assert binding.main(["queries", *common, "--output", str(queried)]) == 0
    assert capsys.readouterr().out.strip() == gate.digest(binding.queries(roster))
    assert gate.read_json(queried) == cp["payload"]["queries"]
    common += ["--source-plan", paths["source-plan"], "--source-plan-sha256", spp,
               "--commit-plan", paths["commit-plan"], "--commit-plan-sha256", cpp]
    assert binding.main(["freeze", *common, "--output", str(frozen)]) == 0
    assert capsys.readouterr().out.strip() == pin
    flags = [*common, "--exports", str(trees), "--objects", str(raw), "--plan", str(frozen), "--plan-sha256", pin]
    assert binding.main(["capture", *flags, "--output", str(report)]) == 0
    rp = capsys.readouterr().out.strip()
    assert binding.main(["verify", *flags, "--report", str(report), "--report-sha256", rp,
                         "--output", str(replay)]) == 0
    assert report.read_bytes() == replay.read_bytes()
