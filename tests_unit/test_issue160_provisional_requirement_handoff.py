"""Exact issue checklist parsing, source-bound routing and authority regressions."""
import copy
from pathlib import Path

import pytest

from tools import issue160_capability_gate as capability
from tools import issue160_integration_gate as gate
from tools import issue160_provisional_capability_review as source_review
from tools import issue160_provisional_requirement_handoff as handoff
from tests_unit.test_issue160_provisional_capability_review import case as capability_case
from tests_unit.test_issue160_capability_gate import repository, spec

ROOT = Path(__file__).resolve().parents[1] / "docs" / "issue160"


def observed(body):
    return {
        "schema": handoff.OBSERVATION, "repository": handoff.REPOSITORY, "issue": 160,
        "title": "Synthetic master epic", "observed_issue_updated_at": "2026-11-28T14:11:22Z",
        "observed_state": "open", "body": body,
    }


@pytest.fixture
def case(capability_case):
    body = (
        "## Relationship to existing work and implementation embargo\n"
        "- [ ] Reconcile the exact integration.\n"
        "## 2. Canonical safety-case and evidence architecture\n"
        "- [ ] Verify explicit evidence provenance.\n"
        "## 3. Evaluator qualification and scalable oversight\n"
        "- [ ] Complete an independently approved study.\n"
    )
    issue = observed(body)
    issue_pin = gate.digest(issue)
    native = source_review.capture(*capability_case, authorized=True)
    expanded_pin = capability_case[4]
    route = {
        "schema": handoff.ROUTING, "issue": 160,
        "source_inventory_spec_sha256": expanded_pin,
        "candidate_checkout": native["payload"]["candidate_checkout"],
        "scope": "Synthetic routing, not independent review.",
        "rows": [
            {"ordinal": 1, "stage": "A", "evidence_route": "integration",
             "capability_ids": ["native", "related"], "proposed_owner_role": "Integration lead",
             "next_evidence": "Reconcile source.", "prerequisites": []},
            {"ordinal": 2, "stage": "B", "evidence_route": "software_review",
             "capability_ids": ["native", "extra"], "proposed_owner_role": "Evidence lead",
             "next_evidence": "Review provenance.", "prerequisites": [1]},
            {"ordinal": 3, "stage": "C", "evidence_route": "external_study",
             "capability_ids": ["related"], "proposed_owner_role": "Independent study lead",
             "next_evidence": "Obtain actual external evidence.", "prerequisites": [1, 2]},
        ],
    }
    return issue, issue_pin, route, gate.digest(route), native["sha256"], *capability_case


def capture(case):
    return handoff.capture(*case, authorized=True)


def test_native_handoff_covers_exact_checklist_without_closure(case):
    result = capture(case)
    p = result["payload"]
    assert p["requirement_count"] == 3
    assert p["capability_count"] == p["linked_capability_count"] == 3
    assert p["requirement_capability_link_count"] == 5
    assert p["declared_prerequisite_link_count"] == 3
    assert p["proposed_package_count"] == 3
    assert p["closed_requirement_count"] == p["assigned_owner_count"] == 0
    assert p["stage_a_exit_established"] is False
    assert p["unlinked_capability_ids"] == []
    assert p["requirement_stage_counts"] == dict.fromkeys(handoff.STAGES, 0) | {"A": 1, "B": 1, "C": 1}
    assert p["next_evidence_route_counts"] == dict.fromkeys(handoff.ROUTES, 0) | {
        "integration": 1, "software_review": 1, "external_study": 1}
    assert all(p[k] is False for k in handoff.FLAGS)
    rows = p["requirements"]
    for row in rows:
        context = {k: row[k] for k in ("issue_observation_sha256", "ordinal", "heading", "requirement_text")}
        assert gate.digest(context) == row["requirement_id"]
        assert row["requirement_satisfied"] is False
        assert row["owner_assigned"] is False
        assert row["implementation_authorized"] is False
    assert rows[-1]["prerequisite_requirement_ids"] == [r["requirement_id"] for r in rows[:2]]
    reverse = {row["capability_id"]: row for row in p["capability_reverse_index"]}
    assert reverse["native"]["requirement_ids"] == [rows[0]["requirement_id"], rows[1]["requirement_id"]]
    assert reverse["extra"]["requirement_ids"] == [rows[1]["requirement_id"]]
    assert all(r["semantic_coverage_established"] is False for r in reverse.values())
    assert p["proposed_packages"][-1]["stage_a_exit_required_for_later_implementation"] is True
    assert all(r["child_issue_created"] is False and r["implementation_authorized"] is False
               for r in p["proposed_packages"])
    assert handoff.verify(result, result["sha256"], *case, authorized=True) == result


def test_unlinked_source_capability_is_visible_not_silently_removed(case):
    args = list(copy.deepcopy(case))
    args[2]["rows"][1]["capability_ids"] = ["native"]
    args[3] = gate.digest(args[2])
    p = capture(args)["payload"]
    assert p["capability_count"] == 3
    assert p["linked_capability_count"] == 2
    assert p["unlinked_capability_ids"] == ["extra"]
    assert p["requirement_capability_link_count"] == 4


@pytest.mark.parametrize("kind", [
    "issue_pin", "routing_pin", "native_pin", "wrong_repository", "wrong_issue",
    "closed_issue", "timestamp", "new_requirement", "changed_heading", "checked_item",
    "nested_item", "alternate_checkbox", "empty_body", "body_control",
    "omitted_row", "duplicate_row", "reordered_rows", "wrong_ordinal", "bool_ordinal",
    "wrong_stage", "wrong_route", "unknown_capability", "duplicate_capability",
    "empty_capabilities", "wrong_expanded_pin", "wrong_candidate", "future_dependency",
    "self_dependency", "duplicate_dependency", "bool_dependency", "missing_owner",
    "empty_action", "authority_claim",
])
def test_bad_issue_or_routing_fails_closed(case, kind):
    args = list(copy.deepcopy(case))
    issue, _, routing = args[:3]
    rows = routing["rows"]
    if kind == "issue_pin":
        args[1] = "f" * 64
    elif kind == "routing_pin":
        args[3] = "f" * 64
    elif kind == "native_pin":
        args[4] = "f" * 64
    elif kind == "wrong_repository":
        issue["repository"] = "example/other"
    elif kind == "wrong_issue":
        issue["issue"] = 161
    elif kind == "closed_issue":
        issue["observed_state"] = "closed"
    elif kind == "timestamp":
        issue["observed_issue_updated_at"] = "2026-02-31T14:11:22Z"
    elif kind == "new_requirement":
        issue["body"] += "- [ ] Another requirement.\n"
    elif kind == "changed_heading":
        issue["body"] = issue["body"].replace("## 2.", "## 12.")
    elif kind == "checked_item":
        issue["body"] = issue["body"].replace("- [ ]", "- [x]", 1)
    elif kind == "nested_item":
        issue["body"] = issue["body"].replace("- [ ]", "  - [ ]", 1)
    elif kind == "alternate_checkbox":
        issue["body"] = issue["body"].replace("- [ ]", "* [ ]", 1)
    elif kind == "empty_body":
        issue["body"] = "No checklist."
    elif kind == "body_control":
        issue["body"] += "\x00"
    elif kind == "omitted_row":
        rows.pop()
    elif kind == "duplicate_row":
        rows[-1] = copy.deepcopy(rows[0])
    elif kind == "reordered_rows":
        rows.reverse()
    elif kind == "wrong_ordinal":
        rows[-1]["ordinal"] = 4
    elif kind == "bool_ordinal":
        rows[0]["ordinal"] = True
    elif kind == "wrong_stage":
        rows[0]["stage"] = "H"
    elif kind == "wrong_route":
        rows[0]["evidence_route"] = "approved"
    elif kind == "unknown_capability":
        rows[0]["capability_ids"] = ["not-in-spec"]
    elif kind == "duplicate_capability":
        rows[0]["capability_ids"] *= 2
    elif kind == "empty_capabilities":
        rows[0]["capability_ids"] = []
    elif kind == "wrong_expanded_pin":
        routing["source_inventory_spec_sha256"] = "f" * 64
    elif kind == "wrong_candidate":
        routing["candidate_checkout"] = "f" * 40
    elif kind == "future_dependency":
        rows[0]["prerequisites"] = [3]
    elif kind == "self_dependency":
        rows[0]["prerequisites"] = [1]
    elif kind == "duplicate_dependency":
        rows[2]["prerequisites"] = [1, 1]
    elif kind == "bool_dependency":
        rows[2]["prerequisites"] = [True]
    elif kind == "missing_owner":
        rows[0]["proposed_owner_role"] = ""
    elif kind == "empty_action":
        rows[0]["next_evidence"] = ""
    else:
        rows[0]["requirement_satisfied"] = True
    if kind != "issue_pin":
        args[1] = gate.digest(issue)
    if kind != "routing_pin":
        args[3] = gate.digest(routing)
    with pytest.raises(ValueError):
        capture(args)


def test_exact_issue_revision_changes_requirement_ids(case):
    issue, pin = case[:2]
    first = handoff.checklist(issue, pin)
    changed = dict(issue, body=issue["body"].replace("Reconcile", "Recheck"))
    second = handoff.checklist(changed, gate.digest(changed))
    assert len(first) == len(second)
    # All IDs bind the exact observation, including unchanged text.
    assert not ({r["requirement_id"] for r in first} & {r["requirement_id"] for r in second})
    with pytest.raises(ValueError, match="pin differs"):
        handoff.checklist(changed, pin)


def test_proposed_prerequisites_and_packages_do_not_authorize_implementation(case):
    p = capture(case)["payload"]
    assert p["stage_a_exit_established"] is False
    assert p["proposed_packages"][0]["stage_a_exit_required_for_later_implementation"] is False
    assert p["proposed_packages"][0]["implementation_authorized"] is False
    assert p["proposed_packages"][1]["external_package_prerequisite_ids"] == [
        p["requirements"][0]["requirement_id"]]
    assert len(p["proposed_packages"][2]["external_package_prerequisite_ids"]) == 2


def test_resealed_report_cannot_claim_approval(case):
    result = capture(case)
    for key, value in (("stage_a_exit_established", True), ("closed_requirement_count", 1),
                       ("assigned_owner_count", 1), ("merge_authorized", True),
                       ("clinical_validation", True), ("requirements", [])):
        forged = gate.seal(handoff.REPORT, dict(result["payload"], **{key: value}))
        with pytest.raises(ValueError, match="does not reproduce"):
            handoff.verify(forged, forged["sha256"], *case, authorized=True)


def test_explicit_custody_required(case):
    with pytest.raises(ValueError, match="explicit private"):
        handoff.capture(*case)


def test_real_frozen_master_epic_routing_is_complete_as_a_declared_roster():
    issue = gate.read_json(ROOT / "frozen-master-epic-text-160.json")
    route = gate.read_json(ROOT / "frozen-master-epic-routing-188.json")
    spec = gate.read_json(ROOT / "frozen-provisional-capability-spec-188.json")
    items = handoff.checklist(issue, gate.digest(issue))
    rows, unused = handoff.normalize_route(route, gate.digest(route), items, spec, capability.pin_spec(spec))
    assert len(rows) == 98
    assert [r["ordinal"] for r in rows] == list(range(1, 99))
    assert not unused
    assert sum(len(r["capability_ids"]) for r in rows) == 297
    assert len({ident for row in rows for ident in row["capability_ids"]}) == 53
    assert handoff._counts(rows, "evidence_route", handoff.ROUTES) == {
        "integration": 6, "software_review": 34, "method_review": 20,
        "external_study": 26, "governance": 11, "unassessed": 1,
    }
    assert handoff._counts(rows, "stage", handoff.STAGES) == {
        "A": 6, "B": 10, "C": 10, "D": 18, "E": 15, "F": 7, "G": 9, "H": 23,
    }
    assert all(r["requirement_satisfied"] is False and not r["owner_assigned"] for r in rows)
