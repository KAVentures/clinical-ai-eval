"""Synthetic local Git review-order tests, without a candidate execution."""
import copy

import pytest

from tools import issue160_master_review_order as order
from tools import issue160_master_traceability as trace
from tools import issue160_integration_gate as gate
from tests_unit.test_issue160_master_traceability import documents, git, write, repository


def captures(repository, *, change=None, base_change=False):
    root, base, candidate = repository
    docs = documents()
    a = trace.capture(root, base, candidate, *docs)
    if change:
        path, value = change
        if value is None:
            (root / path).unlink()
        else:
            write(root, path, value)
        git(root, "add", "-A")
        git(root, "commit", "-m", "change")
        candidate = git(root, "rev-parse", "HEAD")
    if base_change:
        base = repository[2]
    b = trace.capture(root, base, candidate, *docs)
    return root, a, a["sha256"], b, b["sha256"], *docs


def rows(result):
    return {r["id"]: r for r in result["payload"]["requirements"]}


def test_unchanged_review_still_open(repository):
    args = captures(repository)
    result = order.capture(*args)
    p = result["payload"]
    assert p["review_waves"] == [{"wave": 1, "requirements": ["r001"]},
                                 {"wave": 2, "requirements": ["r002"]},
                                 {"wave": 3, "requirements": ["r003"]},
                                 {"wave": 4, "requirements": ["r004"]}]
    assert p["open_requirement_count"] == 4
    assert p["selected_source_review_needed_count"] == 0
    assert p["closed_requirement_count"] == 0
    assert p["all_source_review_still_required"] is True
    assert p["previous_candidate_is_ancestor"] is True
    assert all(row["requirement_review_still_open"] for row in rows(result).values())
    assert all(p[k] is False for k in order.FLAGS)
    assert order.verify(result, result["sha256"], *args) == result


def test_changed_shared_path_propagates_through_unmapped_requirement(repository):
    args = captures(repository, change=("tests_unit/test_shared.py", "different"))
    result = order.capture(*args)
    p = result["payload"]
    r = rows(result)
    assert p["candidate_selected_source_change_counts"] == {"added": 0, "removed": 0, "changed": 1, "unchanged": 3}
    assert p["base_selected_source_change_counts"]["changed"] == 0
    assert p["selected_source_review_needed_count"] == 4
    assert r["r001"]["changed_candidate_anchors"] == ["tests_unit/test_shared.py"]
    assert r["r002"]["direct_selected_source_review_needed"]
    assert r["r003"]["affected_prerequisites"] == ["r001", "r002"]
    assert r["r004"]["affected_prerequisites"] == ["r003"]
    assert not r["r004"]["direct_selected_source_review_needed"]
    assert r["r004"]["transitive_prerequisite_review_needed"]
    assert r["r004"]["selected_source_review_needed"]
    assert len(p["changed_selected_artifacts"]) == 1
    assert p["candidate_complete_tree_changed"] and not p["base_complete_tree_changed"]


def test_missing_anchor_remains_adverse_without_new_change(repository):
    root, base, _ = repository
    (root / "caeval/other.py").unlink()
    git(root, "add", "-A")
    git(root, "commit", "-m", "remove")
    head = git(root, "rev-parse", "HEAD")
    docs = documents()
    r = trace.capture(root, base, head, *docs)
    result = order.capture(root, r, r["sha256"], r, r["sha256"], *docs)
    assert not result["payload"]["changed_selected_artifacts"]
    rr = rows(result)
    assert rr["r001"]["unavailable_candidate_anchors"] == ["caeval/other.py"]
    assert rr["r002"]["direct_selected_source_review_needed"]
    assert rr["r004"]["selected_source_review_needed"]


def test_base_change_separate_from_candidate_change(repository):
    result = order.capture(*captures(repository, base_change=True))["payload"]
    assert result["base_complete_tree_changed"]
    assert not result["candidate_complete_tree_changed"]
    assert result["base_selected_source_change_counts"] == {"unchanged": 2, "added": 1, "removed": 0, "changed": 1}
    assert result["candidate_selected_source_change_counts"]["unchanged"] == 4
    assert result["previous_base_is_ancestor"]


def test_nonselected_change_not_false_complete_review(repository):
    p = order.capture(*captures(repository, change=("other.txt", "not selected")))["payload"]
    assert p["candidate_complete_tree_changed"]
    assert not p["changed_selected_artifacts"]
    assert p["selected_source_review_needed_count"] == 0
    assert p["all_source_review_still_required"]
    assert p["open_requirement_count"] == 4


def test_non_linear_history_is_explicit(repository):
    root, base, candidate = repository
    docs = documents()
    a = trace.capture(root, base, candidate, *docs)
    git(root, "checkout", "-b", "alternate", base)
    write(root, "other.txt", "alternative")
    git(root, "add", ".")
    git(root, "commit", "-m", "alternate")
    alternate = git(root, "rev-parse", "HEAD")
    b = trace.capture(root, base, alternate, *docs)
    result = order.capture(root, a, a["sha256"], b, b["sha256"], *docs)
    assert not result["payload"]["previous_candidate_is_ancestor"]
    assert result["payload"]["previous_base_is_ancestor"]
    assert result["payload"]["candidate_selected_source_change_counts"]["removed"] == 1
    assert result["payload"]["all_source_review_still_required"]


@pytest.mark.parametrize("index", [2, 4, 6, 8, 10])
def test_pins_rejected(repository, index):
    args = list(captures(repository))
    args[index] = "a" * 64
    with pytest.raises(ValueError):
        order.capture(*args)


@pytest.mark.parametrize("flag", order.FLAGS)
def test_resealed_overclaim_rejected(repository, flag):
    args = captures(repository)
    result = order.capture(*args)
    forged = gate.seal(order.REPORT, dict(result["payload"], **{flag: True}))
    with pytest.raises(ValueError):
        order.verify(forged, forged["sha256"], *args)


@pytest.mark.parametrize("kind", ["roster", "location", "prerequisites", "candidate_commit", "claim"])
def test_resealed_input_cannot_replace_actual_source(repository, kind):
    args = list(captures(repository))
    p = copy.deepcopy(args[3]["payload"])
    if kind == "roster": p["unique_selected_artifacts"].pop()
    elif kind == "location": p["unique_selected_artifacts"][0]["location"] = "same_selected_source"
    elif kind == "prerequisites": p["requirements"][3]["prerequisites"] = []
    elif kind == "candidate_commit": p["candidate_commit"] = "0" * 40
    else: p["clinical_validation"] = True
    forged = gate.seal(trace.REPORT, p)
    args[3:5] = [forged, forged["sha256"]]
    with pytest.raises(ValueError):
        order.capture(*args)


@pytest.mark.parametrize("graph,expected", [
    ({"a": {"prerequisites": []}}, [["a"]]),
    ({"a": {"prerequisites": ["c"]}, "c": {"prerequisites": []}, "b": {"prerequisites": []}}, [["b", "c"], ["a"]]),
    ({"a": {"prerequisites": []}, "b": {"prerequisites": ["a"]}, "c": {"prerequisites": ["a"]},
      "d": {"prerequisites": ["b", "c"]}}, [["a"], ["b", "c"], ["d"]]),
])
def test_waves_are_deterministic(graph, expected):
    assert order._waves(graph) == expected


@pytest.mark.parametrize("graph", [
    {"a": {"prerequisites": ["a"]}},
    {"a": {"prerequisites": ["b"]}, "b": {"prerequisites": ["a"]}},
    {"a": {"prerequisites": ["missing"]}},
])
def test_invalid_waves_rejected(graph):
    with pytest.raises(ValueError):
        order._waves(graph)


def test_cli_exclusive_capture_replay(repository, tmp_path):
    root, a, ap, b, bp, c, cp, m, mp, spec, sp = captures(repository)
    args = ["--repository", str(root)]
    for key, document, pin in (("previous", a, ap), ("current", b, bp), ("checklist", c, cp),
                               ("mapping", m, mp), ("spec", spec, sp)):
        path = tmp_path / (key + ".json")
        gate.write_json(path, document)
        args.extend(["--" + key, str(path), "--" + key + "-sha256", pin])
    out, replay = tmp_path / "out.json", tmp_path / "replay.json"
    assert order.main(["capture", *args, "--output", str(out)]) == 0
    pin = gate.read_json(out)["sha256"]
    assert order.main(["verify", *args, "--output", str(replay), "--report", str(out), "--report-sha256", pin]) == 0
    assert out.read_bytes() == replay.read_bytes()
    assert order.main(["capture", *args, "--output", str(out)]) == 2
    assert order.main(["capture", *args, "--output", str(root / "unsafe.json")]) == 2
    assert not (root / "unsafe.json").exists()
