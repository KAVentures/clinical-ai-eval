"""Exact source review routing and private packet boundary regressions."""
import copy
from pathlib import Path

import pytest

from tools import issue160_exact_review_dossier as dossier
from tools import issue160_exact_contract_observations as log
from tools import issue160_exact_review_worklist as worklist
from tools import issue160_integration_gate as gate
from tests_unit.test_issue160_exact_review_dossier import exact, prepared, ready, run_exact


ROOT = Path(__file__).resolve().parents[1] / "docs" / "issue160"


def test_real_routing_roster_is_bounded_and_complete_declared():
    r = worklist.normalize(gate.read_json(ROOT / "frozen-exact-review-routing-188.json"))
    assert len(r["routes"]) == 14
    assert sum(len(row["proposals"]) for row in r["routes"]) == 18
    assert {row["review_role"] for row in r["routes"]} == set(worklist.ROLES)
    assert sum(row["priority"] == "high" for row in r["routes"]) == 12


@pytest.fixture
def inputs(exact):
    root, spec, plan = exact
    source = run_exact(exact)
    p = source["payload"]
    t = spec["target"]
    # Generate a valid retained log projection for the distinct synthetic
    # historical source. It is not a real test execution.
    value = {
        "schema": log.OBSERVATIONS, "repository": spec["scope"]["repository"],
        "run_id": 1234, "run_attempt": 1, "workflow_head_sha": t["head_sha"],
        "candidate": t, "contract_plan_sha256": p["candidate_historical_contract_plan_sha256"],
        "contract_spec_sha256": p["candidate_historical_contract_spec_sha256"],
        "complete_tree_sha256": p["candidate_complete_tree_sha256"],
        "native_dossier_sha256": source["sha256"], "native_job_id": 1235,
        "native_job_conclusion": "success", "overall_run_conclusion": "success",
        "focused_jobs": [{"job_id": 1236, "python": "3.9", "conclusion": "success"},
                         {"job_id": 1237, "python": "3.12", "conclusion": "success"}],
        "cases": [{"job_id": 1238, "job_conclusion": "success", "report_sha256": "b" * 64,
                   "summary": {"dependency_pr": 162, "candidate": p["candidate_merge_identity"],
                               "plan_sha256": p["candidate_historical_contract_plan_sha256"],
                               "selected_test_path_count": 1, "original_items": 3, "successor_items": 3,
                               "shared_items": 3, "missing_items": 0, "additional_items": 0,
                               "changed_items": 0, "blockers": [],
                               "selected_contract_observations_match": True}}],
    }
    original = spec["historical_spec"]
    log_inputs = (value, gate.digest(value), original, gate.digest(original))
    row = p["review_rows"][0]
    routing = worklist.normalize({
        "schema": worklist.SPEC, "candidate_pr": t["pr_number"], "candidate_checkout": t["checkout_sha"],
        "unresolved_path_roster_sha256": p["unresolved_path_roster_sha256"],
        "routes": [{"path": row["path"], "candidate_blob_oid": row["current_candidate_entry"]["oid"],
                    "proposals": [{"dependency_pr": ref["dependency_pr"], "blob_oid": ref["proposed_entry"]["oid"]}
                                  for ref in row["references"]],
                    "review_role": "evidence_documentation", "priority": "normal",
                    "preliminary_engineering_observation": "Synthetic document changed.",
                    "review_questions": ["Does the claim match the source?"],
                    "requested_evidence": ["Original source observation"]}],
    })
    return root, root, plan, plan["sha256"], log_inputs, routing, gate.digest(routing)


def run(inputs):
    return worklist.capture(*inputs, authorized=True)


def test_native_worklist_keeps_unlinked_reference_open(inputs):
    result = run(inputs)
    p = result["payload"]
    assert p["path_count"] == p["reference_count"] == 1
    assert p["unlinked_reference_count"] == 1
    assert p["linked_matching_reference_count"] == 0
    assert p["historical_matching_item_context_count"] == 3
    assert p["closed_requirement_count"] == p["closed_dependency_count"] == 0
    row = p["tasks"][0]
    assert row["review_role"] == "evidence_documentation"
    assert row["references"][0]["linked_historical_observation"] is None
    assert not row["references"][0]["review_completed"]
    assert all(p[k] is False for k in worklist.FLAGS)
    assert worklist.verify(result, result["sha256"], *inputs, authorized=True) == result


@pytest.mark.parametrize("kind", ["wrong_candidate", "wrong_checkout", "wrong_roster", "wrong_path",
                                  "wrong_blob", "wrong_proposal", "wrong_proposal_blob", "duplicate_path",
                                  "duplicate_proposal", "unknown_role", "unknown_priority", "empty_questions",
                                  "duplicate_evidence", "extra_claim"])
def test_invalid_routing_refused(inputs, kind):
    args = list(inputs)
    route = copy.deepcopy(args[-2])
    row = route["routes"][0]
    if kind == "wrong_candidate":
        route["candidate_pr"] = 189
    elif kind == "wrong_checkout":
        route["candidate_checkout"] = "a" * 40
    elif kind == "wrong_roster":
        route["unresolved_path_roster_sha256"] = "a" * 64
    elif kind == "wrong_path":
        row["path"] = "docs/ISSUE160_WRONG.md"
    elif kind == "wrong_blob":
        row["candidate_blob_oid"] = "a" * 40
    elif kind == "wrong_proposal":
        row["proposals"][0]["dependency_pr"] = 190
    elif kind == "wrong_proposal_blob":
        row["proposals"][0]["blob_oid"] = "b" * 40
    elif kind == "duplicate_path":
        route["routes"].append(copy.deepcopy(row))
    elif kind == "duplicate_proposal":
        row["proposals"].append(copy.deepcopy(row["proposals"][0]))
    elif kind == "unknown_role":
        row["review_role"] = "approved"
    elif kind == "unknown_priority":
        row["priority"] = "safe"
    elif kind == "empty_questions":
        row["review_questions"] = []
    elif kind == "duplicate_evidence":
        row["requested_evidence"] *= 2
    else:
        row["review_completed"] = True
    args[-2:] = [route, gate.digest(route)]
    with pytest.raises(ValueError):
        run(args)


def test_packet_private_exact_diff(inputs):
    result = run(inputs)
    ident = result["payload"]["tasks"][0]["references"][0]["task_id"]
    packet = worklist.selected_packet(inputs[1], result, result["sha256"], [ident],
                                      *inputs, authorized=True)["payload"]
    assert packet["selected_count"] == 1
    assert packet["unselected_reference_count"] == 0
    assert packet["selected_diffs"][0]["diff"]["state"] == "text_difference"
    assert "-first\n" in packet["selected_diffs"][0]["diff"]["diff_lines"]
    assert "+revised\n" in packet["selected_diffs"][0]["diff"]["diff_lines"]
    assert all(packet[key] is False for key in worklist.FLAGS)


@pytest.mark.parametrize("kind", ["unknown", "duplicate", "empty", "no_authorization", "forged_worklist"])
def test_packet_refuses_untrusted_selection(inputs, kind):
    result = run(inputs)
    ident = result["payload"]["tasks"][0]["references"][0]["task_id"]
    selected, authorized = [ident], True
    if kind == "unknown":
        selected = ["a" * 64]
    elif kind == "duplicate":
        selected *= 2
    elif kind == "empty":
        selected = []
    elif kind == "no_authorization":
        authorized = False
    else:
        result = gate.seal(worklist.REPORT, dict(result["payload"], merge_authorized=True))
    with pytest.raises(ValueError):
        worklist.selected_packet(inputs[1], result, result["sha256"], selected,
                                 *inputs, authorized=authorized)


def test_worklist_requires_independent_pin_and_authorization(inputs):
    with pytest.raises(ValueError):
        worklist.capture(*inputs)
    args = list(inputs)
    args[-1] = "f" * 64
    with pytest.raises(ValueError, match="routing commitment"):
        run(args)


def test_resealed_worklist_not_authority(inputs):
    result = run(inputs)
    for key, value in (("merge_authorized", True), ("tasks", []), ("closed_dependency_count", 1)):
        forged = gate.seal(worklist.REPORT, dict(result["payload"], **{key: value}))
        with pytest.raises(ValueError, match="does not reproduce"):
            worklist.verify(forged, forged["sha256"], *inputs, authorized=True)
