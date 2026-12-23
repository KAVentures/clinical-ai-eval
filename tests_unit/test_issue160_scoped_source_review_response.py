"""Source inspection responses propose notes without adjudicating source equivalence."""
import copy

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_private_review_notes as notes
from tools import issue160_scoped_source_inspection as inspect
from tools import issue160_scoped_source_review_response as response
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_native_source_reconciliation_view import mismatched, overlapping
from tests_unit.test_issue160_private_review_notes import native, event_chain, note, task
from tests_unit.test_issue160_scoped_source_inspection import inputs, select, cli_inspection


def row(report, indices=(0,), *, reviewer="source-reviewer", action="observation",
        text="Review of the selected source changes remains subject to independent review.",
        evidence=(), responds_to=None):
    rows = [report["payload"]["previews"][i] for i in indices]
    return {
        "selected_reference_ids": [item["selection_id"] for item in rows],
        "journal_task_id": rows[0]["journal_task_id"],
        "reviewer_label": reviewer,
        "action": action,
        "note": text,
        "additional_evidence_references": list(evidence),
        "responds_to_event_sha256": responds_to,
    }


def ready(native, selected=None, events=(), rows=None):
    args = inputs(native, selected, events)
    report = inspect.capture(*args, authorized=True)
    values = [row(report)] if rows is None else rows(report)
    sealed = response.seal_response(report, report["sha256"], values, authorized=True)
    return sealed, sealed["sha256"], report, report["sha256"], *args


def propose(args):
    return response.propose(*args, authorized=True)


def test_single_response_adds_exact_source_references_without_promoting(native):
    args = ready(native)
    sealed, _, inspection, pin = args[:4]
    report = propose(args)
    p = report["payload"]
    assert p["inspection_sha256"] == pin
    assert p["response_sha256"] == sealed["sha256"]
    assert p["expected_prior_journal_sha256"] == inspection["payload"]["review_journal_sha256"]
    assert p["preserved_event_count"] == 0
    assert p["proposed_event_count"] == p["distinct_source_tasks_referenced"] == 1
    event = p["proposed_events"][0]
    assert p["proposed_event_sha256"] == [event["sha256"]]
    e = event["payload"]
    original = sealed["payload"]["responses"][0]
    assert e["task_id"] == original["journal_task_id"]
    assert e["sequence"] == 1
    assert e["previous_event_sha256"] is None
    assert e["reviewer_label"] == original["reviewer_label"]
    assert e["note"] == original["note"]
    assert e["action"] == original["action"]
    assert e["evidence_references"] == notes._evidence([
        {"kind": "source_observation", "sha256": pin},
        {"kind": "source_observation", "sha256": gate.digest(inspection["payload"]["previews"][0])},
    ])
    assert p["proposed_head_sha256"] == event["sha256"]
    journal = p["proposed_journal"]["payload"]
    assert journal["event_sha256"] == [event["sha256"]]
    assert journal["tasks_with_active_notes"] == 1
    assert journal["closed_task_count"] == journal["closed_requirement_count"] == 0
    assert p["operator_must_review_before_promotion"]
    assert all(p[key] is False for key in response.FLAGS)
    assert "protected change" not in str(event)
    assert git(native[0][0], "status", "--porcelain") == ""
    assert response.verify(report, report["sha256"], *args, authorized=True) == report


def test_branch_only_multiple_paths_can_attach_to_one_existing_task(native):
    args = ready(native, [select(1, "caeval/old.py"), select(1, "caeval/new.py")],
                 rows=lambda report: [row(report, (0, 1))])
    p = propose(args)["payload"]
    assert p["proposed_event_count"] == 1
    assert len(p["proposed_events"][0]["payload"]["evidence_references"]) == 3
    assert p["distinct_source_tasks_referenced"] == 1
    assert p["proposed_journal"]["payload"]["task_count"] == native[2]["payload"]["task_count"]


def test_multiple_responses_preserve_order_and_distinct_task_counts(overlapping):
    args = ready(overlapping, [select(3, "caeval/old.py"), select(1, "caeval/old.py")],
                 rows=lambda report: [row(report, (0,), text="Alternative proposal."),
                                      row(report, (1,), text="First proposal."),
                                      row(report, (0,), reviewer="another-reviewer",
                                          action="followup_requested", text="Obtain independent review.")])
    p = propose(args)["payload"]
    events = p["proposed_events"]
    assert p["proposed_event_count"] == 3
    assert p["distinct_source_tasks_referenced"] == 2
    assert [event["payload"]["sequence"] for event in events] == [1, 2, 3]
    assert [event["payload"]["previous_event_sha256"] for event in events] == [
        None, events[0]["sha256"], events[1]["sha256"]]
    assert events[0]["payload"]["task_id"] == events[2]["payload"]["task_id"]
    assert events[0]["payload"]["task_id"] != events[1]["payload"]["task_id"]
    assert p["proposed_journal"]["payload"]["tasks_with_active_notes"] == 2


def test_additional_evidence_is_retained_and_canonicalized(native):
    extra = [{"kind": "reviewer_document", "sha256": "a"*64},
             {"kind": "external_review_material", "sha256": "b"*64}]
    args = ready(native, rows=lambda report: [row(report, evidence=extra)])
    event = propose(args)["payload"]["proposed_events"][0]["payload"]
    assert all(item in event["evidence_references"] for item in extra)
    assert len(event["evidence_references"]) == 4


def test_response_preserves_exact_existing_chain_and_active_disagreement(native):
    old = event_chain(native[2])
    plan = native[2]
    # The plan's first branch task is not necessarily PR 1. Find the
    # actual source reference associated with the retained disagreement.
    branch = next(row["subject"]["dependency_pr"] for row in plan["payload"]["tasks"]
                  if row["task_id"] == task(plan, "dependency_branch"))
    path = "caeval/old.py" if branch == 1 else "caeval/citation_fixture.py"
    args = ready(native, [select(branch, path)], events=old,
                 rows=lambda report: [row(report, action="disagreement", responds_to=old[1]["sha256"],
                                          text="Retain the disagreement for independent review.")])
    p = propose(args)["payload"]
    assert p["preserved_event_count"] == 4
    assert p["expected_prior_event_sha256"] == [event["sha256"] for event in old]
    event = p["proposed_events"][0]["payload"]
    assert event["sequence"] == 5
    assert event["previous_event_sha256"] == old[-1]["sha256"]
    assert event["responds_to_event_sha256"] == old[1]["sha256"]
    current = p["proposed_journal"]["payload"]
    assert current["event_sha256"][:4] == p["expected_prior_event_sha256"]
    task_row = next(row for row in current["task_notes"] if row["task_id"] == event["task_id"])
    assert task_row["active_disagreement_count"] == 2
    assert task_row["withdrawn_note_sha256"] == [old[0]["sha256"]]
    assert task_row["task_closed"] is False


@pytest.mark.parametrize("kind", ["cross_tasks", "unknown_reference", "duplicate_reference", "wrong_task",
                                  "withdrawal", "disagreement_without_response", "invalid_label",
                                  "extra_field", "duplicate_response", "too_many_evidence"])
def test_invalid_response_selections_or_actions_are_rejected(overlapping, kind):
    args = inputs(overlapping, [select(3, "caeval/old.py"), select(1, "caeval/old.py")])
    report = inspect.capture(*args, authorized=True)
    value = row(report)
    rows = [value]
    if kind == "cross_tasks":
        rows = [row(report, (0, 1))]
    elif kind == "unknown_reference":
        value["selected_reference_ids"] = ["f"*64]
    elif kind == "duplicate_reference":
        value["selected_reference_ids"] *= 2
    elif kind == "wrong_task":
        value["journal_task_id"] = "f"*64
    elif kind == "withdrawal":
        value["action"] = "withdrawal"
    elif kind == "disagreement_without_response":
        value["action"] = "disagreement"
    elif kind == "invalid_label":
        value["reviewer_label"] = "a b"
    elif kind == "extra_field":
        value["task_closed"] = True
    elif kind == "duplicate_response":
        rows *= 2
    else:
        value["additional_evidence_references"] = [{"kind": "reviewer_document", "sha256": "%064x" % i}
                                                     for i in range(notes.MAX_EVIDENCE_PER_EVENT)]
    with pytest.raises(ValueError):
        response.seal_response(report, report["sha256"], rows, authorized=True)


def test_duplicate_generated_evidence_refused_before_inspection_replay(native, monkeypatch):
    args = ready(native, rows=lambda report: [row(report, evidence=[
        {"kind": "source_observation", "sha256": report["sha256"]}])])
    monkeypatch.setattr(inspect, "verify", lambda *a, **k: pytest.fail("duplicate evidence replayed"))
    with pytest.raises(ValueError, match="duplicate"):
        propose(args)


def test_response_cannot_refer_to_withdrawn_note(native, monkeypatch):
    old = event_chain(native[2])
    branch = next(row["subject"]["dependency_pr"] for row in native[2]["payload"]["tasks"]
                  if row["task_id"] == task(native[2], "dependency_branch"))
    path = "caeval/old.py" if branch == 1 else "caeval/citation_fixture.py"
    args = ready(native, [select(branch, path)], events=old,
                 rows=lambda report: [row(report, action="disagreement", responds_to=old[0]["sha256"])])
    monkeypatch.setattr(inspect, "verify", lambda *a, **k: pytest.fail("withdrawn response replayed"))
    with pytest.raises(ValueError, match="active note"):
        propose(args)


def test_response_cannot_cross_note_task(native, monkeypatch):
    old = event_chain(native[2])
    args = ready(native, events=old,
                 rows=lambda report: [row(report, action="disagreement", responds_to=old[2]["sha256"])])
    monkeypatch.setattr(inspect, "verify", lambda *a, **k: pytest.fail("cross-task response replayed"))
    with pytest.raises(ValueError, match="active note"):
        propose(args)


def test_stale_journal_is_refused_before_source_extraction(native, monkeypatch):
    args = list(ready(native))
    events = event_chain(native[2])
    args[-3] = events
    args[-2] = [event["sha256"] for event in events]
    monkeypatch.setattr(inspect, "verify", lambda *a, **k: pytest.fail("stale response accessed source"))
    with pytest.raises(ValueError, match="stale"):
        propose(args)


@pytest.mark.parametrize("index", [1, 3])
def test_bad_independent_pins_refused_before_replay(native, monkeypatch, index):
    args = list(ready(native))
    args[index] = "f"*64
    monkeypatch.setattr(inspect, "verify", lambda *a, **k: pytest.fail("bad pin replayed"))
    with pytest.raises(ValueError):
        propose(args)


def test_forged_source_preview_cannot_support_a_note(native):
    args = list(ready(native))
    fake = reseal(args[2], lambda p: p["previews"][0]["comparisons"][0].update(diff_lines=["invented"]))
    sealed = response.seal_response(fake, fake["sha256"], [row(fake)], authorized=True)
    args[:4] = [sealed, sealed["sha256"], fake, fake["sha256"]]
    with pytest.raises(ValueError, match="does not reproduce"):
        propose(args)


def test_resealed_response_cannot_claim_authenticated_reviewer(native, monkeypatch):
    args = list(ready(native))
    fake = reseal(args[0], lambda p: p.update(reviewer_identity_authenticated=True))
    args[:2] = [fake, fake["sha256"]]
    monkeypatch.setattr(inspect, "verify", lambda *a, **k: pytest.fail("forged response replayed"))
    with pytest.raises(ValueError, match="does not reproduce"):
        propose(args)


def test_proposal_tampering_refused(native):
    args = ready(native)
    result = propose(args)
    fake = reseal(result, lambda p: p.update(proposal_promoted=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        response.verify(fake, fake["sha256"], *args, authorized=True)


def test_authorization_and_response_size_limits(native, monkeypatch):
    args = ready(native)
    with pytest.raises(ValueError, match="authorization"):
        response.propose(*args)
    with pytest.raises(ValueError, match="authorization"):
        response.seal_response(args[2], args[3], [row(args[2])])
    monkeypatch.setattr(response, "MAX_RESPONSE_BYTES", 1)
    with pytest.raises(ValueError, match="byte budget"):
        response.seal_response(args[2], args[3], [row(args[2])], authorized=True)


def test_cli_seal_propose_verify_and_private_output_boundaries(native, tmp_path, capsys):
    inspection_args, flags, event_dir = cli_inspection(native, tmp_path)
    capsys.readouterr()
    inspected = inspect.capture(*inspection_args, authorized=True)
    inspection_file = tmp_path / "inspection.json"
    gate.write_json(inspection_file, inspected)
    response_input = tmp_path / "response-input.json"
    values = [row(inspected)]
    gate.write_json(response_input, values)
    response_file = tmp_path / "response.json"
    common = ["--inspection", str(inspection_file), "--inspection-sha256", inspected["sha256"]]
    assert response.main(["seal-response", *common, "--response-input", str(response_input),
                          "--output", str(response_file), "--confirm-private-custody"]) == 0
    sealed = gate.read_json(response_file)
    assert capsys.readouterr().out.strip() == sealed["sha256"]
    flags += common + ["--response", str(response_file), "--response-sha256", sealed["sha256"]]
    out = tmp_path / "proposal.json"
    assert response.main(["propose", *flags, "--output", str(out)]) == 0
    result = gate.read_json(out)
    assert result == propose((sealed, sealed["sha256"], inspected, inspected["sha256"], *inspection_args))
    assert capsys.readouterr().out.strip() == result["sha256"]
    checked = tmp_path / "checked.json"
    assert response.main(["verify", *flags, "--report", str(out), "--report-sha256", result["sha256"],
                          "--output", str(checked)]) == 0
    assert gate.read_json(checked) == result
    for target in (out, native[0][0] / "forbidden.json", event_dir / "forbidden.json"):
        assert response.main(["propose", *flags, "--output", str(target)]) == 2
    output = capsys.readouterr()
    assert values[0]["note"] not in output.out + output.err
    assert "protected change" not in output.out + output.err
    assert list(event_dir.iterdir()) == []
