"""Native commit-level scope review: transient changes must remain visible."""
import copy

import pytest

from tools import issue160_additive_supplement_review as boundary
from tools import issue160_commit_scope_review as review
from tools import issue160_integration_gate as gate
from tests_unit.test_issue160_additive_supplement_review import ready, git, put, commit


def plan_for(spec):
    return boundary.freeze(spec, gate.digest(spec))


def run(root, spec):
    p = plan_for(spec)
    return review.capture(root, root, p, p["sha256"], authorized=True)["payload"]


def extend(spec, head):
    spec = copy.deepcopy(spec)
    prev = spec["supplements"][-1]
    spec["supplements"].append({"pr_number": prev["pr_number"] + 1,
                                "base_sha": prev["head_sha"], "head_sha": head})
    return spec


def test_regular_linear_history(ready):
    root, spec = ready
    p = run(root, spec)
    assert p["commit_count"] == 2
    assert p["change_event_count"] == 4
    assert p["changed_path_count"] == 3
    assert p["classification_counts"]["supplement_added"] == 3
    assert p["classification_counts"]["supplement_revised"] == 1
    assert p["original_preserved_at_every_selected_commit"]
    assert p["all_commit_events_within_declared_scope"]
    assert p["boundary_hidden_path_occurrence_count"] == 0
    assert not any(p[key] for key in boundary.FLAGS)
    assert p["closed_requirement_count"] == 0
    assert gate.digest(p["change_events"]) == p["event_roster_sha256"]
    assert gate.digest(p["commit_observations"]) == p["commit_roster_sha256"]
    assert gate.digest(p["path_observations"]) == p["path_roster_sha256"]


def test_original_change_reverted_within_single_pr(ready):
    root, spec = ready
    put(root, "caeval/original.py", "temporary\n")
    first = commit(root, "temporary original mutation")
    put(root, "caeval/original.py", "original\n")
    put(root, "tools/issue160_final.py", "# final\n")
    last = commit(root, "restore original")
    spec = extend(spec, last)
    p = run(root, spec)
    assert not p["original_preserved_at_every_selected_commit"]
    assert not p["all_commit_events_within_declared_scope"]
    assert p["classification_counts"]["original_entry_changed"] == 2
    assert p["supplement_observations"][-1]["paths_changed_but_net_unchanged_at_boundary"] == [
        "caeval/original.py"]
    events = [row for row in p["change_events"] if row["path"] == "caeval/original.py"]
    assert [row["commit_sha"] for row in events] == [first, last]
    assert p["net_unchanged_path_count"] == 1
    b = plan_for(spec)
    prior = boundary.capture(root, root, b, b["sha256"], authorized=True)["payload"]
    assert prior["original_baseline_preserved_with_only_declared_supplement_additions_or_revisions"]


@pytest.mark.parametrize("path,state", [
    ("tools/issue160_transient.py", "supplement_added"),
    ("caeval/transient.py", "outside_declared_scope"),
    ("docs/ISSUE160_TRANSIENT.md", "supplement_added"),
    (".github/workflows/issue160-transient.yml", "supplement_added"),
])
def test_deleted_temporary_path(ready, path, state):
    root, spec = ready
    put(root, path, "temporary\n")
    commit(root, "introduce temporary file")
    (root / path).unlink()
    put(root, "tools/issue160_final.py", "# final\n")
    spec = extend(spec, commit(root, "delete temporary file"))
    p = run(root, spec)
    assert p["boundary_hidden_path_occurrence_count"] == 1
    assert not p["all_commit_events_within_declared_scope"]
    assert p["original_preserved_at_every_selected_commit"]
    events = [row for row in p["change_events"] if row["path"] == path]
    assert events[0]["classification"] == state
    assert events[1]["classification"] == (
        "outside_declared_scope" if state == "outside_declared_scope" else "supplement_removed")
    assert p["net_unchanged_path_count"] == 1


def test_delete_and_reintroduce_scoped_file(ready):
    root, spec = ready
    path = "tools/issue160_first.py"
    (root / path).unlink()
    commit(root, "delete earlier tool")
    put(root, path, "# first\n")
    spec = extend(spec, commit(root, "reintroduce earlier tool"))
    p = run(root, spec)
    assert p["classification_counts"]["supplement_removed"] == 1
    assert p["classification_counts"]["supplement_reintroduced"] == 1
    assert not p["all_commit_events_within_declared_scope"]
    assert p["boundary_hidden_path_occurrence_count"] == 1


def test_transient_executable_mode(ready):
    root, spec = ready
    path = root / "tools/issue160_first.py"
    path.chmod(0o755)
    commit(root, "temporary executable")
    path.chmod(0o644)
    spec = extend(spec, commit(root, "restore file mode"))
    p = run(root, spec)
    assert p["classification_counts"]["nonordinary_entry"] == 2
    assert p["boundary_hidden_path_occurrence_count"] == 1
    assert not p["all_commit_events_within_declared_scope"]


def test_nested_merge_rejected(ready):
    root, spec = ready
    git(root, "checkout", "-b", "side")
    put(root, "tools/issue160_side.py", "# side\n")
    commit(root, "side history")
    git(root, "checkout", "candidate")
    put(root, "tools/issue160_mainline.py", "# mainline\n")
    commit(root, "mainline")
    git(root, "merge", "--no-ff", "side", "-m", "nested merge")
    spec = extend(spec, git(root, "rev-parse", "HEAD"))
    with pytest.raises(ValueError, match="nonlinear|noncontiguous native commit history"):
        run(root, spec)


def test_commit_budget_refuses_truncated_history(ready):
    root, spec = ready
    reader = gate.Git(root)
    with pytest.raises(ValueError, match="budget"):
        review.linear_history(reader, spec["baseline"]["head_sha"],
                              spec["supplements"][-1]["head_sha"], remaining=1)


@pytest.mark.parametrize("remaining", [False, True, 0, -1, 513, 1.5])
def test_invalid_commit_budget(ready, remaining):
    root, spec = ready
    with pytest.raises(ValueError, match="budget"):
        review.linear_history(gate.Git(root), spec["baseline"]["head_sha"],
                              spec["supplements"][-1]["head_sha"], remaining=remaining)


def test_empty_commit_is_retained(ready):
    root, spec = ready
    git(root, "commit", "--allow-empty", "-m", "empty")
    put(root, "tools/issue160_later.py", "# later\n")
    spec = extend(spec, commit(root, "later"))
    p = run(root, spec)
    row = p["commit_observations"][-2]
    assert row["change_event_count"] == 0
    assert row["before_tree_sha256"] == row["after_tree_sha256"]
    assert p["commit_count"] == 4


def test_event_budget_failure(ready, monkeypatch):
    root, spec = ready
    monkeypatch.setattr(review, "MAX_CHANGE_EVENTS", 3)
    with pytest.raises(ValueError, match="event budget"):
        run(root, spec)


def test_report_budget_failure(ready, monkeypatch):
    root, spec = ready
    monkeypatch.setattr(review, "MAX_REPORT_BYTES", 100)
    with pytest.raises(ValueError, match="report exceeds"):
        run(root, spec)


def test_no_implicit_authorization(ready):
    root, spec = ready
    plan = plan_for(spec)
    with pytest.raises(ValueError, match="explicit private"):
        review.capture(root, root, plan, plan["sha256"])


@pytest.mark.parametrize("key,value", [
    ("merge_authorized", True),
    ("commit_count", 1),
    ("change_event_count", 0),
    ("clinical_qualification_established", True),
    ("path_observations", []),
    ("event_roster_sha256", "f" * 64),
])
def test_resealed_forgery_requires_native_replay(ready, key, value):
    root, spec = ready
    plan = plan_for(spec)
    result = review.capture(root, root, plan, plan["sha256"], authorized=True)
    payload = dict(result["payload"], **{key: value})
    forged = gate.seal(review.REPORT, payload)
    with pytest.raises(ValueError, match="does not reproduce"):
        review.verify(forged, forged["sha256"], root, root, plan, plan["sha256"], authorized=True)


def test_verify_reproduces_exact_report(ready):
    root, spec = ready
    plan = plan_for(spec)
    result = review.capture(root, root, plan, plan["sha256"], authorized=True)
    assert review.verify(result, result["sha256"], root, root,
                         plan, plan["sha256"], authorized=True) == result
