"""Crosswalk contract tests against actual frozen declared routing.

The synthetic sealed summaries below are deliberately not provider
evidence. The public capture path is additionally exercised by native CI
against both exact Git checkouts and canonical source replays.
"""
from copy import deepcopy
from pathlib import Path

import pytest

from tools import issue160_capability_gate as capability
from tools import issue160_exact_review_worklist as worklist
from tools import issue160_integration_gate as gate
from tools import issue160_native_review_requirement_crosswalk as crosswalk
from tools import issue160_provisional_requirement_handoff as handoff

ROOT = Path(__file__).resolve().parents[1] / "docs" / "issue160"


@pytest.fixture
def frozen():
    issue = gate.read_json(ROOT / "frozen-master-epic-text-160.json")
    route = gate.read_json(ROOT / "frozen-master-epic-routing-188.json")
    spec = gate.read_json(ROOT / "frozen-provisional-capability-spec-188.json")
    paths = worklist.normalize(gate.read_json(ROOT / "frozen-exact-review-routing-188.json"))
    pin = capability.pin_spec(spec)
    items = handoff.checklist(issue, gate.digest(issue))
    rows, unused = handoff.normalize_route(route, gate.digest(route), items, spec, pin)
    assert not unused
    refs = []
    for path in paths["routes"]:
        proposals = [{
            "task_id": gate.digest([path["path"], p["dependency_pr"]]),
            "path": path["path"], "dependency_pr": p["dependency_pr"],
            "review_completed": False, "independent_review_required": True,
            "historical_observation_establishes_coverage": False,
            "linked_historical_observation": None,
        } for p in path["proposals"]]
        refs.append({
            "path": path["path"], "review_role": path["review_role"],
            "priority": path["priority"], "references": proposals,
            "review_completed": False, "independent_review_required": True,
        })
    tree = "a" * 64
    reverse = [{
        "capability_id": c["id"],
        "requirement_ids": [x["requirement_id"] for x in rows if c["id"] in x["capability_ids"]],
        "linked_requirement_count": sum(c["id"] in x["capability_ids"] for x in rows),
        "semantic_coverage_established": False,
    } for c in spec["requirements"]]
    w = gate.seal(worklist.REPORT, {
        **dict.fromkeys(worklist.FLAGS, False),
        "candidate": {"checkout_sha": route["candidate_checkout"]},
        "candidate_complete_tree_sha256": tree,
        "closed_requirement_count": 0, "closed_dependency_count": 0,
        "private_custody_required": True, "independent_review_required": True,
        "tasks": refs, "tasks_sha256": gate.digest(refs),
        "path_count": len(refs), "reference_count": sum(len(x["references"]) for x in refs),
    })
    h = gate.seal(handoff.REPORT, {
        **dict.fromkeys(handoff.FLAGS, False),
        "candidate_checkout": route["candidate_checkout"], "candidate_complete_tree_sha256": tree,
        "expanded_capability_spec_sha256": pin,
        "closed_requirement_count": 0, "assigned_owner_count": 0,
        "stage_a_exit_established": False, "private_custody_required": True,
        "independent_review_required": True,
        "requirements": rows, "requirements_sha256": gate.digest(rows),
        "capability_reverse_index": reverse, "capability_reverse_index_sha256": gate.digest(reverse),
        "capability_count": len(reverse), "requirement_count": len(rows),
        "requirement_capability_link_count": sum(len(x["capability_ids"]) for x in rows),
        "declared_prerequisite_link_count": sum(len(x["prerequisite_requirement_ids"]) for x in rows),
    })
    return w, w["sha256"], h, h["sha256"], spec, pin


def project(case):
    return crosswalk._project(*case)


def test_frozen_declared_crosswalk_keeps_full_denominators(frozen):
    p = project(frozen)["payload"]
    assert p["path_count"] == 14 and p["proposal_reference_count"] == 18
    assert len(p["paths_without_selected_capability_overlap"]) == 8
    assert p["capability_count"] == 53 and p["capabilities_with_unresolved_selected_paths"] == 3
    assert p["requirement_count"] == 98
    assert p["requirement_navigation_counts"] == {"direct": 11, "prerequisite_only": 85, "no_joined_path": 2}
    assert p["closed_requirement_count"] == p["closed_dependency_count"] == 0
    assert p["stage_a_exit_established"] is False
    assert all(p[k] is False for k in crosswalk.FLAGS)
    ids = [r["task_id"] for path in p["path_rows"] for r in path["proposal_references"]]
    assert len(ids) == len(set(ids)) == 18
    assert len([r for r in p["requirement_rows"] if r["direct_overlap_paths"]]) == 11
    for row in p["requirement_rows"]:
        assert not row["requirement_satisfied"]


def test_independent_join_and_prerequisite_reachability(frozen):
    p = project(frozen)["payload"]
    rows = frozen[2]["payload"]["requirements"]
    by_id = {r["requirement_id"]: r for r in rows}
    caps = frozen[4]["requirements"]
    for path in p["path_rows"]:
        expected = {c["id"] for c in caps if any(a["path"] == path["path"] for a in c["artifacts"])}
        direct = {r["requirement_id"] for r in rows if set(r["capability_ids"]) & expected}
        # Walk ancestors separately for each requirement rather than traversing children.
        indirect = set()
        for row in rows:
            pending = list(row["prerequisite_requirement_ids"])
            seen = set()
            while pending:
                ident = pending.pop()
                if ident not in seen:
                    seen.add(ident)
                    pending.extend(by_id[ident]["prerequisite_requirement_ids"])
            if seen & direct and row["requirement_id"] not in direct:
                indirect.add(row["requirement_id"])
        assert set(path["capability_ids"]) == expected
        assert set(path["direct_requirement_ids"]) == direct
        assert set(path["additional_declared_prerequisite_descendant_ids"]) == indirect
        assert not path["semantic_impact_established"]
    for row in p["requirement_rows"]:
        ident = row["requirement_id"]
        assert row["direct_overlap_paths"] == sorted(
            r["path"] for r in p["path_rows"] if ident in r["direct_requirement_ids"])
        assert row["additional_declared_prerequisite_paths"] == sorted(
            r["path"] for r in p["path_rows"] if ident in r["additional_declared_prerequisite_descendant_ids"])


@pytest.mark.parametrize("kind", [
    "wrong_checkout", "wrong_tree", "wrong_spec", "work_authority", "handoff_authority",
    "closed_requirement", "closed_dependency", "owner_assigned", "stage_exit",
    "omitted_path", "duplicate_path", "omitted_reference", "duplicate_reference",
    "wrong_reference_path", "reference_completed", "historical_coverage",
    "wrong_task_commitment", "wrong_req_commitment", "wrong_reverse_commitment",
    "duplicate_requirement", "unknown_capability", "duplicate_capability",
    "wrong_reverse", "missing_reverse", "reverse_authority", "future_prerequisite",
    "wrong_requirement_count", "wrong_link_count", "wrong_prerequisite_count",
])
def test_bad_identity_or_denominator_fails_closed(frozen, kind):
    args = list(deepcopy(frozen))
    w, h = args[0]["payload"], args[2]["payload"]
    if kind == "wrong_checkout":
        w["candidate"]["checkout_sha"] = "f" * 40
    elif kind == "wrong_tree":
        w["candidate_complete_tree_sha256"] = "f" * 64
    elif kind == "wrong_spec":
        h["expanded_capability_spec_sha256"] = "f" * 64
    elif kind == "work_authority":
        w["independent_review_completed"] = True
    elif kind == "handoff_authority":
        h["master_epic_complete"] = True
    elif kind == "closed_requirement":
        h["closed_requirement_count"] = 1
    elif kind == "closed_dependency":
        w["closed_dependency_count"] = 1
    elif kind == "owner_assigned":
        h["assigned_owner_count"] = 1
    elif kind == "stage_exit":
        h["stage_a_exit_established"] = True
    elif kind == "omitted_path":
        w["tasks"].pop()
    elif kind == "duplicate_path":
        w["tasks"][-1] = deepcopy(w["tasks"][0])
    elif kind == "omitted_reference":
        w["tasks"][0]["references"].pop()
    elif kind == "duplicate_reference":
        w["tasks"][0]["references"][1] = deepcopy(w["tasks"][0]["references"][0])
    elif kind == "wrong_reference_path":
        w["tasks"][0]["references"][0]["path"] = "other.py"
    elif kind == "reference_completed":
        w["tasks"][0]["references"][0]["review_completed"] = True
    elif kind == "historical_coverage":
        w["tasks"][0]["references"][0]["historical_observation_establishes_coverage"] = True
    elif kind == "duplicate_requirement":
        h["requirements"][-1] = deepcopy(h["requirements"][0])
    elif kind == "unknown_capability":
        h["requirements"][0]["capability_ids"] = ["not-in-spec"]
    elif kind == "duplicate_capability":
        h["requirements"][0]["capability_ids"] *= 2
    elif kind == "wrong_reverse":
        h["capability_reverse_index"][0]["requirement_ids"] = []
    elif kind == "missing_reverse":
        h["capability_reverse_index"].pop()
    elif kind == "reverse_authority":
        h["capability_reverse_index"][0]["semantic_coverage_established"] = True
    elif kind == "future_prerequisite":
        h["requirements"][0]["prerequisite_requirement_ids"] = [h["requirements"][-1]["requirement_id"]]
    elif kind == "wrong_requirement_count":
        h["requirement_count"] += 1
    elif kind == "wrong_link_count":
        h["requirement_capability_link_count"] += 1
    elif kind == "wrong_prerequisite_count":
        h["declared_prerequisite_link_count"] += 1
    for value, rows, pin, fault in (
        (w, "tasks", "tasks_sha256", "wrong_task_commitment"),
        (h, "requirements", "requirements_sha256", "wrong_req_commitment"),
        (h, "capability_reverse_index", "capability_reverse_index_sha256", "wrong_reverse_commitment"),
    ):
        value[pin] = "f" * 64 if kind == fault else gate.digest(value[rows])
    args[0] = gate.seal(worklist.REPORT, w)
    args[1] = args[0]["sha256"]
    args[2] = gate.seal(handoff.REPORT, h)
    args[3] = args[2]["sha256"]
    with pytest.raises(ValueError):
        project(args)


def test_capture_replays_both_inputs_and_verification_rejects_resealed_report(frozen, monkeypatch):
    w, wp, h, hp, spec, pin = frozen
    calls = []

    def source(*args, authorized=False):
        assert authorized is True and args == ("work-input",)
        calls.append("work")
        return w

    def requirements(*args, authorized=False):
        assert authorized is True and args[8:10] == (spec, pin)
        calls.append("requirements")
        return h

    monkeypatch.setattr(worklist, "capture", source)
    monkeypatch.setattr(handoff, "capture", requirements)
    args = (("work-input",), (*([None] * 8), spec, pin))
    with pytest.raises(ValueError):
        crosswalk.capture(*args)
    assert calls == []
    result = crosswalk.capture(*args, authorized=True)
    assert result == project(frozen)
    assert calls == ["work", "requirements"]
    assert crosswalk.verify(result, result["sha256"], *args, authorized=True) == result
    assert calls == ["work", "requirements"] * 2
    for key, value in (("path_count", 0), ("closed_requirement_count", 1),
                       ("path_overlap_establishes_semantic_impact", True)):
        fake = gate.seal(crosswalk.REPORT, dict(result["payload"], **{key: value}))
        with pytest.raises(ValueError, match="does not reproduce"):
            crosswalk.verify(fake, fake["sha256"], *args, authorized=True)
