"""Explicit review selection packets retain the complete omitted obligation boundary."""
import copy

import pytest

from tools import issue160_cross_pr_review_queue as queue
from tools import issue160_cross_pr_scope_bridge as bridge
from tools import issue160_cross_pr_review_selection as selection
from tools import issue160_integration_gate as gate
from tests_unit.test_issue160_combined_candidate_evidence import prepared
from tests_unit.test_issue160_citation_traceability import graph
from tests_unit.test_issue160_cross_pr_review_queue_directory import synthetic as queue_fixture
from tests_unit.test_issue160_cross_pr_scope_bridge import ready as native_ready


def fixture_reports():
    q = queue_fixture()
    qp = q["payload"]
    pin = "8"*64
    provider = bridge._subject(pin, "provider_subject", {"pr_number": 2},
                               ["provider_subject_independent_scope_review"], {})
    branch = bridge._subject(pin, "source_branch", {"pr_number": 2},
                             ["independent_dependency_branch_review"], {})
    proposal = bridge._subject(pin, "source_proposal", {"pr_number": 2, "path": "tests_unit/test_example.py"},
                               ["independent_scoped_proposal_review"],
                               {"exact_queue_path_task_ids": sorted([qp["tasks"][1]["task_id"],
                                                                    qp["tasks"][2]["task_id"]])})
    rows = [provider, branch, proposal]
    edges = bridge._links(rows, {row["task_id"]: row for row in qp["tasks"]})
    b = gate.seal(bridge.REPORT, {
        "plan_sha256": pin, "queue_sha256": q["sha256"],
        "provider_review_sha256": "9"*64, "source_worklist_sha256": "a"*64,
        **{key: qp[key] for key in ("native_acceptance_sha256", "source_handoff_sha256",
                                   "previous_identity", "current_identity")},
        "queue_task_count": qp["task_count"], "subject_count": len(rows),
        "subject_group_counts": {group: sum(row["group"] == group for row in rows) for group in bridge.GROUPS},
        "subjects": rows, "navigation_link_count": len(edges), "navigation_links": edges,
        "unique_proposal_path_count": 1, "scoped_proposal_reference_count": 1,
        "unique_proposal_paths_with_queue_navigation_count": 1,
        "unique_candidate_changed_path_count": 1, "combined_blocker_queue_correspondence": [],
        "current_provider_metadata_blocker_count": 0, "current_unclassified_open_pr_count": 0,
        "current_declared_scope_metadata_matches_export": True,
        "native_queue_reproduced": True, "native_source_worklist_reproduced": True,
        "native_provider_review_reproduced": True, "private_custody_required": True,
        "independent_review_required": True, "closed_requirement_count": 0, "closed_dependency_count": 0,
        **dict.fromkeys(bridge.FLAGS, False), "limitations": list(bridge.LIMITATIONS),
    })
    return q, b


@pytest.fixture
def ready():
    q, b = fixture_reports()
    chosen = [{"kind": "scope_subject", "id": b["payload"]["subjects"][2]["subject_id"],
               "reason": "Inspect scoped proposal"},
              {"kind": "queue_task", "id": q["payload"]["tasks"][1]["task_id"],
               "reason": "Inspect changed source path"}]
    plan = selection.freeze(q, q["sha256"], b, b["sha256"], chosen, authorized=True)
    return plan, plan["sha256"], q, b


def test_explicit_selection_keeps_boundary_and_group_denominators(ready):
    value = selection.capture(*ready, authorized=True)
    p = value["payload"]
    assert p["selected_count"] == 2 and p["total_obligation_count"] == 6
    assert p["not_selected_obligation_count"] == 4
    assert p["retained_document_scope_checked"] and not p["native_replay_performed"]
    assert p["internal_navigation_link_count"] == 1
    assert p["boundary_navigation_link_count"] == 4
    assert p["distinct_unselected_boundary_endpoint_count"] == 3
    assert sum(row["total_obligations"] for row in p["group_denominators"]) == 6
    assert sum(row["selected_obligations"] for row in p["group_denominators"]) == 2
    assert sum(row["not_selected_obligations"] for row in p["group_denominators"]) == 4
    for row in p["selected"]:
        assert row["obligation_sha256"] == gate.digest(row["obligation"])
        assert not row["review_completed"] and not row["actual_reviewer_assigned"]
    assert all(row["from_selected"] and row["to_selected"] for row in p["internal_navigation_links"])
    assert all(row["from_selected"] != row["to_selected"] for row in p["boundary_navigation_links"])
    assert all(not p[key] for key in selection.FLAGS)
    assert selection.verify(value, value["sha256"], *ready, authorized=True) == value


def test_operator_order_is_canonical_but_reason_changes_identity(ready):
    plan, pin, q, b = ready
    rows = list(reversed(plan["payload"]["selected_obligations"]))
    assert selection.freeze(q, q["sha256"], b, b["sha256"], rows, authorized=True) == plan
    rows[0] = dict(rows[0], reason="Different operator reason")
    assert selection.freeze(q, q["sha256"], b, b["sha256"], rows, authorized=True)["sha256"] != pin


@pytest.mark.parametrize("kind", ["empty", "duplicate", "unknown", "wrong_kind", "blank",
                                  "control", "oversize", "bad_id", "extra", "too_many", "unauthorized"])
def test_invalid_operator_selection_refused(ready, kind):
    plan, _, q, b = ready
    rows = copy.deepcopy(plan["payload"]["selected_obligations"])
    authorized = True
    if kind == "empty":
        rows = []
    elif kind == "duplicate":
        rows.append(rows[0])
    elif kind == "unknown":
        rows[0]["id"] = "f"*64
    elif kind == "wrong_kind":
        rows[0]["kind"] = "scope_subject"
    elif kind == "blank":
        rows[0]["reason"] = " "
    elif kind == "control":
        rows[0]["reason"] = "hidden\nreason"
    elif kind == "oversize":
        rows[0]["reason"] = "x" * (selection.MAX_REASON_BYTES+1)
    elif kind == "bad_id":
        rows[0]["id"] = "abc"
    elif kind == "extra":
        rows[0]["approved"] = True
    elif kind == "too_many":
        rows *= 100
    else:
        authorized = 1
    with pytest.raises(gate.GateError):
        selection.freeze(q, q["sha256"], b, b["sha256"], rows, authorized=authorized)


@pytest.mark.parametrize("kind", ["wrong_queue", "wrong_identity", "wrong_count", "closed_subject",
                                  "dangling_link", "wrong_subject_id", "authority"])
def test_resealed_bridge_inconsistent_with_retained_queue_refused(ready, kind):
    plan, _, q, b = ready
    p = copy.deepcopy(b["payload"])
    if kind == "wrong_queue":
        p["queue_sha256"] = "f"*64
    elif kind == "wrong_identity":
        p["current_identity"]["pr_number"] += 1
    elif kind == "wrong_count":
        p["subject_count"] += 1
    elif kind == "closed_subject":
        p["subjects"][0]["subject_closed"] = True
    elif kind == "dangling_link":
        p["navigation_links"][0]["to_id"] = "f"*64
    elif kind == "wrong_subject_id":
        p["subjects"][0]["subject_id"] = "f"*64
    else:
        p["provider_scope_approved"] = True
    forged = gate.seal(bridge.REPORT, p)
    with pytest.raises(gate.GateError):
        selection.freeze(q, q["sha256"], forged, forged["sha256"],
                         plan["payload"]["selected_obligations"], authorized=True)


def test_native_replay_separate_from_retained_packet_reproduction(native_ready):
    b = bridge.capture(*native_ready, authorized=True)
    q = native_ready[3]
    task = q["payload"]["tasks"][0]
    plan = selection.freeze(q, q["sha256"], b, b["sha256"],
                            [{"kind": "queue_task", "id": task["task_id"], "reason": "Review this obligation"}],
                            authorized=True)
    inputs = (plan, plan["sha256"], q, b)
    packet = selection.capture(*inputs, authorized=True)
    assert packet["payload"]["native_replay_performed"] is False
    result = selection.replay_native(packet, packet["sha256"], *inputs,
                                     native_ready[0], native_ready[1], native_ready[2:], authorized=True)
    p = result["payload"]
    assert p["native_scope_bridge_reproduced"] and p["retained_selection_reproduced"]
    assert p["selected_count"] == 1 and p["not_selected_obligation_count"] > 0
    assert p["closed_requirement_count"] == p["closed_dependency_count"] == 0
    assert all(not p[key] for key in selection.FLAGS)


def test_boundary_budget_refuses_instead_of_truncating(ready, monkeypatch):
    monkeypatch.setattr(selection, "MAX_LINKS", 1)
    with pytest.raises(gate.GateError, match="navigation budget"):
        selection.capture(*ready, authorized=True)


def test_packet_reseal_cannot_hide_omitted_obligations(ready):
    value = selection.capture(*ready, authorized=True)
    p = copy.deepcopy(value["payload"])
    p["not_selected_obligation_count"] = 0
    forged = gate.seal(selection.REPORT, p)
    with pytest.raises(gate.GateError, match="does not reproduce"):
        selection.verify(forged, forged["sha256"], *ready, authorized=True)


def test_cli_freeze_capture_verify_roundtrip(ready, tmp_path, capsys):
    plan, pin, q, b = ready
    paths = {}
    for key, value in (("queue", q), ("scope-bridge", b), ("selection", plan["payload"]["selected_obligations"])):
        path = tmp_path / (key + ".json")
        gate.write_json(path, value)
        paths[key] = str(path)
    common = ["--queue", paths["queue"], "--scope-bridge", paths["scope-bridge"], "--confirm-private-custody"]
    frozen, report, replay = (tmp_path / name for name in ("plan.json", "report.json", "replay.json"))
    flags = ["--queue-sha256", q["sha256"], "--scope-bridge-sha256", b["sha256"],
             "--selection", paths["selection"]]
    assert selection.main(["freeze", *common, *flags, "--output", str(frozen)]) == 0
    assert capsys.readouterr().out.strip() == pin
    flags = ["--plan", str(frozen), "--plan-sha256", pin]
    assert selection.main(["capture", *common, *flags, "--output", str(report)]) == 0
    report_pin = capsys.readouterr().out.strip()
    assert selection.main(["verify", *common, *flags, "--report", str(report),
                           "--report-sha256", report_pin, "--output", str(replay)]) == 0
    assert replay.read_bytes() == report.read_bytes()
    assert selection.main(["capture", *common, *flags, "--output", str(report)]) == 2
