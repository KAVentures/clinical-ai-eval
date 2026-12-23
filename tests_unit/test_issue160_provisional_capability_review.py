"""Native provisional inventory replay and adverse input tests."""
import copy
from pathlib import Path

import pytest

from tools import issue160_capability_gate as capability
from tools import issue160_integration_gate as gate
from tools import issue160_provisional_capability_review as review
from tests_unit.test_issue160_capability_gate import repository, spec, run, write, commit

ROOT = Path(__file__).resolve().parents[1] / "docs"


def selected(path):
    return {"path": path, "kind": capability._kind(path)}


@pytest.fixture
def case(repository, spec):
    root, first, second = repository
    # The canonical fixture deletes b.py at second. Select a third
    # candidate with the original selected path present again, and an
    # additional test/tool anchor. Candidate source must never execute.
    write(root, "caeval/b.py", "raise RuntimeError('must never execute')\n")
    write(root, "tools/review.py", "raise RuntimeError('must never execute')\n")
    write(root, "tests_unit/test_extra.py", "raise RuntimeError('must never execute')\n")
    current = commit(root, "restore old path and add independent selected anchors")
    expanded = copy.deepcopy(spec)
    expanded["scope_note"] = "Provisional exact source comparison."
    extra = copy.deepcopy(spec["requirements"][0])
    extra.update(id="extra", stage="B", capability="Additional synthetic review")
    extra["artifacts"] = [selected("caeval/a.py"), selected("tools/review.py"),
                          selected("tests_unit/test_extra.py")]
    expanded["requirements"].append(extra)
    observation = {
        "schema": review.PROJECTION, "main_commit": first,
        "main_tree": run(root, "rev-parse", first + "^{tree}"),
        "candidate_checkout": current, "candidate_tree": run(root, "rev-parse", current + "^{tree}"),
        "main_leaf_count": 4, "candidate_leaf_count": 7,
        "old_rows": 2, "additional_rows": 1,
        "selected_unique_paths": 7, "selected_references": 9,
        "selected_unique_changes": {"added": 3, "changed": 2, "unchanged": 2},
        "rows": [
            {"id": "native", "stage": "A", "main_present": 2, "candidate_present": 3,
             "added": 1, "changed": 1, "unchanged": 1, "anchors": 3},
            {"id": "related", "stage": "A", "main_present": 3, "candidate_present": 3,
             "added": 0, "changed": 2, "unchanged": 1, "anchors": 3},
            {"id": "extra", "stage": "B", "main_present": 1, "candidate_present": 3,
             "added": 2, "changed": 1, "unchanged": 0, "anchors": 3},
        ],
        "provider_projection_not_native_replay": True, "clinical_validation": False,
        "requirement_completeness_established": False, "merge_authorized": False,
    }
    return root, spec, capability.pin_spec(spec), expanded, capability.pin_spec(expanded), observation, gate.digest(observation)


def capture(case):
    return review.capture(*case, authorized=True)


def test_native_replay_preserves_all_prior_rows(case):
    value = capture(case)
    p = value["payload"]
    assert p["historical_capability_count"] == 2
    assert p["added_capability_ids"] == ["extra"]
    assert p["capability_count"] == 3
    assert p["selected_unique_path_count"] == 7
    assert p["selected_artifact_reference_count"] == 9
    assert p["selected_path_change_counts"] == {"added": 3, "changed": 2, "unchanged": 2}
    assert p["main_rows_with_all_selected_sources"] == 1
    assert p["candidate_rows_with_all_selected_sources"] == 3
    assert p["rows_requiring_renewed_selected_source_review"] == 3
    assert p["all_prior_rows_preserved"] is True
    assert p["native_projection_matches_retained_observation"] is True
    assert p["closed_requirement_count"] == 0
    assert all(p[k] is False for k in review.FLAGS)
    assert review.verify(value, value["sha256"], *case, authorized=True) == value
    assert not run(case[0], "status", "--porcelain")


@pytest.mark.parametrize("kind", [
    "wrong_pin", "wrong_main_tree", "wrong_candidate_tree", "wrong_main_leaf_count",
    "wrong_candidate_leaf_count", "wrong_row_denominator", "wrong_change_counts",
    "wrong_selected_paths", "missing_row", "duplicate_row", "reordered_rows",
    "wrong_old_count", "wrong_additional_count", "bool_count", "extra_claim", "authority",
])
def test_forged_provider_projection_refused(case, kind):
    args = list(copy.deepcopy(case))
    p = args[-2]
    if kind == "wrong_pin":
        args[-1] = "f" * 64
    elif kind == "wrong_main_tree":
        p["main_tree"] = "a" * 40
    elif kind == "wrong_candidate_tree":
        p["candidate_tree"] = "a" * 40
    elif kind == "wrong_main_leaf_count":
        p["main_leaf_count"] += 1
    elif kind == "wrong_candidate_leaf_count":
        p["candidate_leaf_count"] += 1
    elif kind == "wrong_row_denominator":
        p["rows"][0]["anchors"] += 1
    elif kind == "wrong_change_counts":
        p["selected_unique_changes"]["changed"] += 1
    elif kind == "wrong_selected_paths":
        p["selected_unique_paths"] -= 1
    elif kind == "missing_row":
        p["rows"].pop()
    elif kind == "duplicate_row":
        p["rows"].append(copy.deepcopy(p["rows"][0]))
    elif kind == "reordered_rows":
        p["rows"].reverse()
    elif kind == "wrong_old_count":
        p["old_rows"] = 1
    elif kind == "wrong_additional_count":
        p["additional_rows"] = 2
    elif kind == "bool_count":
        p["additional_rows"] = True
    elif kind == "extra_claim":
        p["reviewer_approved"] = True
    else:
        p["clinical_validation"] = True
    if kind != "wrong_pin":
        args[-1] = gate.digest(p)
    with pytest.raises(ValueError):
        capture(args)


@pytest.mark.parametrize("kind", ["changed_gate", "changed_artifact", "changed_role",
                                  "removed_row", "renamed_row", "not_expanded"])
def test_historical_rows_cannot_be_replaced(case, kind):
    args = list(copy.deepcopy(case))
    expanded = args[3]
    row = expanded["requirements"][0]
    if kind == "changed_gate":
        row["remaining_gate"] = "Ignore pending acceptance"
    elif kind == "changed_artifact":
        row["artifacts"].append(selected("caeval/b.py"))
    elif kind == "changed_role":
        row["owner_role_proposed"] = "Fake named reviewer"
    elif kind == "removed_row":
        expanded["requirements"].pop(0)
    elif kind == "renamed_row":
        row["id"] = "renamed"
    else:
        expanded["requirements"].pop()
    args[4] = capability.pin_spec(expanded)
    with pytest.raises(ValueError):
        capture(args)


def test_resealed_report_does_not_authorize_merge(case):
    result = capture(case)
    for key, val in (("merge_authorized", True), ("clinical_validation", True),
                     ("closed_requirement_count", 1), ("capability_count", 9)):
        fake = gate.seal(review.REPORT, dict(result["payload"], **{key: val}))
        with pytest.raises(ValueError, match="does not reproduce"):
            review.verify(fake, fake["sha256"], *case, authorized=True)


def test_explicit_custody_required(case):
    with pytest.raises(ValueError, match="explicit provisional"):
        review.capture(*case)


def test_real_expanded_spec_preserves_exact_historical_mapping():
    old = gate.read_json(ROOT / "issue_160_combined_capability_spec.json")
    expanded = gate.read_json(ROOT / "issue160" / "frozen-provisional-capability-spec-188.json")
    a, b, ids = review._specs(old, capability.pin_spec(old), expanded, capability.pin_spec(expanded))
    assert len(a["requirements"]) == 32
    assert len(b["requirements"]) == 53
    assert len(ids) == 21
    assert sum(len(row["artifacts"]) for row in b["requirements"]) == 449
    assert len({item["path"] for row in b["requirements"] for item in row["artifacts"]}) == 374
