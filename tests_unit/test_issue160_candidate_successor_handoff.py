"""Cross-PR successor handoff tested with native Git and synthetic CI archives."""
import copy

import pytest

from tools import issue160_candidate_continuity as continuity
from tools import issue160_candidate_successor_handoff as handoff
from tools import issue160_ci_evidence as ci
from tools import issue160_citation_ci_evidence as citation
from tools import issue160_combined_candidate_evidence as combined
from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate
from tests_unit.test_issue160_combined_candidate_evidence import prepared, observe, export_ci, reseal
from tests_unit.test_issue160_citation_traceability import graph, git, write, commit


def ci_plan(identity, workflow):
    return {"schema": ci.PLAN, "identity": copy.deepcopy(identity), "workflow_id": workflow}


def native_merge(root, base, head, *, tree=None):
    if tree is None:
        tree = git(root, "rev-parse", head + "^{tree}")
    checkout = git(root, "commit-tree", tree, "-p", base, "-p", head, "-m", "synthetic successor merge")
    return checkout, tree


def successor_plan(root, previous, *, mutate=True, merge_only=False):
    old = previous["identity"]
    git(root, "checkout", "combined")
    if mutate:
        write(root, "tests_unit/test_new_successor.py", "def test_synthetic(): pass\n")
        head = commit(root, "successor test")
    else:
        head = old["head_sha"]
    tree = None
    if merge_only:
        write(root, "merge-only-successor.py", "VALUE = 1\n")
        git(root, "add", "merge-only-successor.py")
        tree = git(root, "write-tree")
        git(root, "reset", "--hard", head)
    checkout, tree = native_merge(root, old["base_sha"], head, tree=tree)
    ident = dict(old, pr_number=old["pr_number"]+100, run_id=old["run_id"]+100,
                 run_attempt=1, head_sha=head, checkout_sha=checkout, checkout_tree_sha=tree)
    return ci_plan(ident, previous["workflow_id"])


@pytest.fixture
def ready(prepared):
    root = prepared[0]
    old = copy.deepcopy(prepared[7]["ci_plan"])
    new = successor_plan(root, old)
    return root, old, ci.pin_plan(old), new, ci.pin_plan(new)


def plan(args):
    return handoff.freeze(*args[1:], authorized=True)


def source_inputs(args):
    frozen = plan(args)
    return (args[0], frozen, frozen["sha256"], *args[1:])


def source(args):
    return handoff.capture_source(*source_inputs(args), authorized=True)


def observation_inputs(args):
    native = source(args)
    return (*source_inputs(args), native, native["sha256"])


def test_native_successor_exact_added_file_and_distinct_synthetic_checkout(ready):
    p = source(ready)["payload"]
    assert p["head_relation"] == "descendant"
    assert p["base_relation"] == "same"
    assert p["checkout_relation"] == "divergent"
    assert not p["same_checkout_tree"]
    assert p["previous_head_tree_equals_checkout"] and p["successor_head_tree_equals_checkout"]
    assert p["review_path_count"] == 1
    assert p["checkout_only_change_paths"] == []
    row, = p["paths"]
    assert row["path"] == "tests_unit/test_new_successor.py"
    assert row["changed_scopes"] == ["head", "checkout"]
    assert row["classification"] == "head+checkout"
    assert row["delta_kinds"] == {"base": "unchanged", "head": "added", "checkout": "added"}
    assert row["entries"]["previous_head"] is None
    assert row["entries"]["successor_head"] == row["entries"]["successor_checkout"]
    assert row["source_review_required"]
    assert p["omitted_unchanged_path_count"]+1 == p["union_path_count"]
    assert all(p[key] is False for key in handoff.FLAGS)


def test_exact_tree_receipt_reproduces_without_worktree_head_dependency(ready):
    root = ready[0]
    inputs = source_inputs(ready)
    report = handoff.capture_source(*inputs, authorized=True)
    git(root, "checkout", "--detach", ready[1]["identity"]["base_sha"])
    assert handoff.verify_source(report, report["sha256"], *inputs, authorized=True) == report
    assert git(root, "status", "--porcelain") == ""


def test_same_head_and_tree_different_pr_never_carries_prior_success(prepared):
    root = prepared[0]
    previous = copy.deepcopy(prepared[7]["ci_plan"])
    new = successor_plan(root, previous, mutate=False)
    args = root, previous, ci.pin_plan(previous), new, ci.pin_plan(new)
    p = source(args)["payload"]
    assert p["same_checkout_tree"]
    assert p["head_relation"] == "same"
    assert p["review_path_count"] == 0
    assert p["delta_counts_by_scope"]["checkout"]["unchanged"] == p["union_path_count"]
    old_report = observe(prepared)
    value = handoff.observe(*observation_inputs(args), old_report, old_report["sha256"], authorized=True)
    p = value["payload"]
    assert p["previous_assessment"]["observed_complete"]
    assert p["successor_assessment"] is None
    assert p["successor_observed_blockers"] is None
    assert p["observed_transition"] is None
    assert p["successor_assessment_state"] == "not_supplied"
    assert not p["successor_observation_complete"]
    assert not p["historical_success_carried_forward"]


def test_checkout_only_source_change_remains_visible(prepared):
    root = prepared[0]
    previous = copy.deepcopy(prepared[7]["ci_plan"])
    new = successor_plan(root, previous, mutate=False, merge_only=True)
    args = root, previous, ci.pin_plan(previous), new, ci.pin_plan(new)
    p = source(args)["payload"]
    assert p["head_relation"] == "same"
    assert not p["successor_head_tree_equals_checkout"]
    assert p["checkout_only_change_paths"] == ["merge-only-successor.py"]
    assert p["successor_head_checkout_difference_paths"] == ["merge-only-successor.py"]
    row, = p["paths"]
    assert row["classification"] == "checkout"
    assert row["checkout_change_without_head_or_base_change"]
    assert row["entries"]["successor_head"] is None
    assert row["entries"]["successor_checkout"] is not None


def test_persistent_head_checkout_difference_is_not_omitted():
    # The canonical source projection retains a discrepancy even when
    # every temporal delta is unchanged, with no semantic inference.
    entry = {"mode": "100644", "type": "blob", "oid": "a"*40}
    trees = {role: {} for role in handoff.ROLES}
    for prefix in ("previous", "successor"):
        trees[prefix+"_checkout"]["merge-only"] = entry
    rows, counts, categories, total = handoff._source_rows(trees)
    assert total == 1
    assert counts == {side: {"unchanged": 1, "added": 0, "removed": 0, "changed": 0}
                      for side in handoff.SIDES}
    assert categories == {"head_checkout_difference_only": 1}
    assert rows[0]["changed_scopes"] == []
    assert rows[0]["previous_head_checkout_differ"] and rows[0]["successor_head_checkout_differ"]


def test_native_entry_changes_include_mode_removal_and_prefix_replacement():
    def blob(digit, mode="100644"):
        return {"mode": mode, "type": "blob", "oid": digit*40}
    before = {"a": blob("1"), "b": blob("2"), "c": blob("3"), "z": blob("4")}
    after = {"a": blob("1", "100755"), "b/child": blob("5"), "c": blob("6"), "z": blob("4")}
    trees = {role: before if role.startswith("previous") else after for role in handoff.ROLES}
    rows, counts, _, total = handoff._source_rows(trees)
    assert total == 5
    assert [row["path"] for row in rows] == ["a", "b", "b/child", "c"]
    assert counts["head"] == {"unchanged": 1, "added": 1, "removed": 1, "changed": 2}
    assert rows[0]["entries"]["previous_head"]["oid"] == rows[0]["entries"]["successor_head"]["oid"]
    assert rows[0]["delta_kinds"]["head"] == "changed"


@pytest.mark.parametrize("kind", ["repository_id", "repository", "workflow", "pr", "run", "old_pin",
                                  "new_pin", "auth"])
def test_cross_pr_designation_checks_before_git_access(ready, monkeypatch, kind):
    args = list(ready[1:])
    new = copy.deepcopy(args[2])
    if kind == "repository_id":
        new["identity"]["repository_id"] += 1
    elif kind == "repository":
        new["identity"]["repository"] = "other/repo"
    elif kind == "workflow":
        new["workflow_id"] += 1
    elif kind == "pr":
        new["identity"]["pr_number"] = args[0]["identity"]["pr_number"]
    elif kind == "run":
        new["identity"]["run_id"] = args[0]["identity"]["run_id"]
    args[2], args[3] = new, ci.pin_plan(new)
    if kind == "old_pin":
        args[1] = "f"*64
    elif kind == "new_pin":
        args[3] = "f"*64
    monkeypatch.setattr(gate, "Git", lambda *a: pytest.fail("invalid handoff accessed Git"))
    with pytest.raises(ValueError):
        handoff.freeze(*args, authorized=kind != "auth")


@pytest.mark.parametrize("side", ["head", "base"])
def test_native_forward_ancestry_is_required(ready, side):
    root, previous, pp, successor, _ = ready
    new = copy.deepcopy(successor)
    ident = new["identity"]
    if side == "head":
        # Divergent sibling with valid merge object.
        base = ident["base_sha"]
        tree = git(root, "rev-parse", base+"^{tree}")
        ident["head_sha"] = git(root, "commit-tree", tree, "-p", base, "-m", "unrelated candidate")
    else:
        # Construct a parentless unrelated base with a valid Git tree.
        tree = git(root, "rev-parse", ident["base_sha"]+"^{tree}")
        ident["base_sha"] = git(root, "commit-tree", tree, "-m", "unrelated main")
    ident["checkout_sha"], ident["checkout_tree_sha"] = native_merge(
        root, ident["base_sha"], ident["head_sha"])
    args = root, previous, pp, new, ci.pin_plan(new)
    with pytest.raises(ValueError, match="not forward"):
        source(args)


def test_successor_base_may_advance_independently(ready):
    root, previous, pp, successor, _ = ready
    new = copy.deepcopy(successor)
    ident = new["identity"]
    old_base = ident["base_sha"]
    git(root, "checkout", "--detach", old_base)
    write(root, "new-main.py", "VALUE = 3\n")
    ident["base_sha"] = commit(root, "advance main")
    git(root, "merge", "--no-ff", "--no-edit", ident["head_sha"])
    ident["checkout_sha"] = git(root, "rev-parse", "HEAD")
    ident["checkout_tree_sha"] = git(root, "rev-parse", "HEAD^{tree}")
    p = source((root, previous, pp, new, ci.pin_plan(new)))["payload"]
    assert p["base_relation"] == "descendant"
    assert p["head_relation"] == "descendant"
    assert not p["successor_head_tree_equals_checkout"]
    paths = {row["path"]: row for row in p["paths"]}
    assert paths["new-main.py"]["changed_scopes"] == ["base", "checkout"]
    assert paths["tests_unit/test_new_successor.py"]["changed_scopes"] == ["head", "checkout"]


@pytest.mark.parametrize("kind", ["parent_order", "tree", "missing_commit"])
def test_native_checkout_identity_cannot_be_substituted(ready, kind):
    root, previous, pp, successor, _ = ready
    new = copy.deepcopy(successor)
    ident = new["identity"]
    if kind == "parent_order":
        ident["checkout_sha"], ident["checkout_tree_sha"] = native_merge(
            root, ident["head_sha"], ident["base_sha"])
    elif kind == "tree":
        ident["checkout_tree_sha"] = "f"*40
    else:
        ident["checkout_sha"] = "f"*40
    with pytest.raises(ValueError):
        source((root, previous, pp, new, ci.pin_plan(new)))


@pytest.mark.parametrize("key,limit", [("MAX_TREE_REFERENCES", 1), ("MAX_TREE_CANONICAL_BYTES", 1),
                                       ("MAX_CHANGED_PATHS", 0)])
def test_bounded_native_observations_fail_closed(ready, monkeypatch, key, limit):
    monkeypatch.setattr(handoff, key, limit)
    with pytest.raises(ValueError, match="budget"):
        source(ready)


def test_resealed_plan_and_source_receipt_require_independent_reproduction(ready, monkeypatch):
    inputs = source_inputs(ready)
    original = handoff.capture_source(*inputs, authorized=True)
    altered = reseal(original, lambda p: p.update(review_path_count=0))
    with pytest.raises(ValueError, match="does not reproduce"):
        handoff.verify_source(altered, altered["sha256"], *inputs, authorized=True)
    frozen = reseal(inputs[1], lambda p: p.update(merge_authorized=True))
    monkeypatch.setattr(gate, "Git", lambda *a: pytest.fail("forged plan reached Git"))
    with pytest.raises(ValueError, match="does not reproduce"):
        handoff.capture_source(inputs[0], frozen, frozen["sha256"], *inputs[3:], authorized=True)


def successor_assessment(prepared, next_plan, tmp_path, *, incomplete=False):
    root, _, _, roster, _, extension, ep, _, _, baseline, *_ = prepared
    roster = copy.deepcopy(roster)
    ident = next_plan["identity"]
    roster.update(candidate_pr=ident["pr_number"], main_commit=ident["base_sha"],
                  candidate_commit=ident["head_sha"])
    scratch = tmp_path / "successor-evidence"
    scratch.mkdir()
    cp, pin, run, jobs, artifacts, first, second, payload = export_ci(ident, root, scratch)
    assert cp["ci_plan"] == next_plan
    inputs = roster, audit.pin_roster(roster), extension, ep, cp, pin
    frozen = combined.freeze(*inputs, *baseline)
    if incomplete:
        first = second = payload = None
        run = dict(run, status="in_progress", conclusion=None)
        jobs = {"jobs": [], "total_count": 0}
        artifacts = {"artifacts": [], "total_count": 0}
    return combined.assess(root, frozen, frozen["sha256"], *inputs, baseline,
                           run, jobs, artifacts, first, second, payload)


@pytest.mark.parametrize("incomplete", [False, True])
def test_successor_independent_native_assessment_and_observed_transition(prepared, tmp_path, incomplete):
    root = prepared[0]
    old = copy.deepcopy(prepared[7]["ci_plan"])
    new = successor_plan(root, old)
    args = root, old, ci.pin_plan(old), new, ci.pin_plan(new)
    old_report = observe(prepared)
    new_report = successor_assessment(prepared, new, tmp_path, incomplete=incomplete)
    inputs = (*observation_inputs(args), old_report, old_report["sha256"], new_report, new_report["sha256"])
    result = handoff.observe(*inputs, authorized=True)
    p = result["payload"]
    assert p["previous_assessment"]["observed_complete"]
    assert p["successor_observation_complete"] is (not incomplete)
    assert p["successor_assessment_state"] == ("observed_incomplete" if incomplete else "observed_complete")
    assert p["successor_observed_blockers"] == new_report["payload"]["integration_observation_blockers"]
    assert p["observed_transition"] is not None
    assert p["fresh_successor_evidence_required"]
    assert not p["historical_success_carried_forward"]
    assert not p["successor_ci_independently_reproduced"]
    assert p["closed_requirement_count"] == 0
    assert handoff.verify_observation(result, result["sha256"], *inputs, authorized=True) == result
    with pytest.raises(ValueError, match="different PRs"):
        continuity.compare(root, old_report, old_report["sha256"], new_report, new_report["sha256"])
    if incomplete:
        assert all(row["current"]["status"] == "not_observed" for row in p["observed_transition"]["job_changes"])


def test_swapped_assessment_and_wrong_attempt_refused_before_source_replay(prepared, monkeypatch):
    root = prepared[0]
    old = copy.deepcopy(prepared[7]["ci_plan"])
    new = successor_plan(root, old)
    args = root, old, ci.pin_plan(old), new, ci.pin_plan(new)
    report = observe(prepared)
    inputs = observation_inputs(args)
    monkeypatch.setattr(handoff, "verify_source", lambda *a, **k: pytest.fail("invalid identity reached source replay"))
    with pytest.raises(ValueError, match="frozen PR attempt"):
        handoff.observe(*inputs, None, None, report, report["sha256"], authorized=True)
    altered = reseal(report, lambda p: p["identity"].update(run_attempt=999))
    with pytest.raises(ValueError, match="frozen PR attempt"):
        handoff.observe(*inputs, altered, altered["sha256"], authorized=True)


@pytest.mark.parametrize("kind", ["missing_pin", "missing_report", "wrong_pin", "auth"])
def test_observation_requires_independent_pins_and_authorization(prepared, kind):
    root = prepared[0]
    old = copy.deepcopy(prepared[7]["ci_plan"])
    new = successor_plan(root, old)
    args = root, old, ci.pin_plan(old), new, ci.pin_plan(new)
    report = observe(prepared)
    value, pin = report, report["sha256"]
    if kind == "missing_pin":
        pin = None
    elif kind == "missing_report":
        value = None
    elif kind == "wrong_pin":
        pin = "f"*64
    with pytest.raises(ValueError):
        handoff.observe(*observation_inputs(args), value, pin, authorized=kind != "auth")


def test_no_assessments_is_not_a_complete_empty_observation(ready):
    inputs = observation_inputs(ready)
    result = handoff.observe(*inputs, authorized=True)
    p = result["payload"]
    assert p["previous_assessment"] is p["successor_assessment"] is None
    assert p["observed_transition"] is p["successor_observed_blockers"] is None
    assert p["successor_assessment_state"] == "not_supplied"
    assert not p["successor_observation_complete"]
    forged = reseal(result, lambda p: p.update(successor_observation_complete=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        handoff.verify_observation(forged, forged["sha256"], *inputs, authorized=True)


def test_cli_freeze_source_observe_and_verify(ready, tmp_path, capsys):
    root, previous, pp, successor, sp = ready
    old, new = tmp_path / "old.json", tmp_path / "new.json"
    gate.write_json(old, previous)
    gate.write_json(new, successor)
    common = ["--repository", str(root), "--previous-ci-plan", str(old),
              "--previous-ci-plan-sha256", pp, "--successor-ci-plan", str(new),
              "--successor-ci-plan-sha256", sp, "--confirm-private-custody"]
    frozen = tmp_path / "handoff.json"
    assert handoff.main(["freeze", *common, "--output", str(frozen)]) == 0
    value = gate.read_json(frozen)
    assert value == plan(ready)
    common += ["--handoff-plan", str(frozen), "--handoff-plan-sha256", value["sha256"]]
    report = tmp_path / "source.json"
    assert handoff.main(["source", *common, "--output", str(report)]) == 0
    native = gate.read_json(report)
    assert native == source(ready)
    common += ["--source", str(report), "--source-sha256", native["sha256"]]
    checked = tmp_path / "checked.json"
    assert handoff.main(["verify-source", *common, "--output", str(checked)]) == 0
    assert gate.read_json(checked) == native
    observed = tmp_path / "observation.json"
    assert handoff.main(["observe", *common, "--output", str(observed)]) == 0
    result = gate.read_json(observed)
    assert result == handoff.observe(*observation_inputs(ready), authorized=True)
    verified = tmp_path / "verified.json"
    assert handoff.main(["verify-observation", *common, "--observation", str(observed),
                         "--observation-sha256", result["sha256"], "--output", str(verified)]) == 0
    assert gate.read_json(verified) == result
    assert handoff.main(["observe", *common, "--output", str(observed)]) == 2
    assert handoff.main(["observe", *common, "--output", str(root / "forbidden.json")]) == 2
    assert str(root) not in capsys.readouterr().out
