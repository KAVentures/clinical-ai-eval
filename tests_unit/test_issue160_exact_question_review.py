"""Question-level note handling reuses the established exact event validator."""
import copy

import pytest

from tools import issue160_exact_question_review as questions
from tools import issue160_exact_review_worklist as worklist
from tools import issue160_integration_gate as gate
from tools import issue160_private_review_notes as notes
from tests_unit.test_issue160_exact_review_worklist import inputs, exact, prepared, ready


@pytest.fixture
def case(inputs):
    value = worklist.capture(*inputs, authorized=True)
    pin = value["sha256"]
    plan = questions.freeze(value, pin, *inputs, authorized=True)
    return plan, plan["sha256"], value, pin, inputs


def report(case, events=(), pins=None):
    plan, pin, value, value_pin, inputs = case
    events = list(events)
    pins = [x["sha256"] for x in events] if pins is None else pins
    return questions.capture(plan, pin, value, value_pin, events, pins, *inputs, authorized=True)


def response(case, action="observation", label="reviewer-a", target=None, task=None, evidence=None):
    return {"task_id": task or case[0]["payload"]["tasks"][0]["task_id"],
            "reviewer_label": label, "action": action,
            "note": "Private synthetic note, not a decision.",
            "evidence_references": [] if evidence is None else evidence,
            "responds_to_event_sha256": target}


def event(case, history=(), **kwargs):
    plan, pin, value, value_pin, inputs = case
    history = list(history)
    return questions.prepare_event(plan, pin, value, value_pin, history,
                                   [x["sha256"] for x in history], response(case, **kwargs),
                                   *inputs, authorized=True)


def test_empty_review_has_no_resolved_questions(case):
    p = report(case)["payload"]
    assert p["question_count"] == p["reference_count"] == 1
    assert p["references_without_active_notes"] == 1
    assert p["closed_question_count"] == p["closed_reference_count"] == 0
    assert p["closed_requirement_count"] == p["closed_dependency_count"] == 0
    assert p["question_rows"][0]["note_state"] == "no_notes"
    assert all(p[k] is False for k in questions.FLAGS)


def test_question_identity_binds_exact_worklist_reference_and_text(case):
    plan, pin, value, value_pin, _ = case
    row = plan["payload"]["tasks"][0]
    ctx = {key: row[key] for key in ("worklist_sha256", "proposal_task_id", "question_ordinal", "question")}
    assert row["task_id"] == gate.digest(ctx)
    assert row["worklist_sha256"] == value_pin
    assert row["proposal_task_id"] == value["payload"]["tasks"][0]["references"][0]["task_id"]
    assert row["question_ordinal"] == 1
    assert row["question"] == "Does the claim match the source?"
    assert row["question_resolved"] is False


def test_blank_form_cannot_be_counted_as_review(case):
    plan, pin, value, value_pin, inputs = case
    ref = plan["payload"]["tasks"][0]["proposal_task_id"]
    p = questions.form(plan, pin, value, value_pin, [ref], *inputs, authorized=True)["payload"]
    assert p["selected_reference_count"] == p["selected_question_count"] == 1
    assert p["questions"][0]["response_recorded"] is False
    template = p["questions"][0]["response_template"]
    assert template["reviewer_label"] is None and template["note"] is None
    assert template["task_id"] == plan["payload"]["tasks"][0]["task_id"]
    assert all(p[k] is False for k in questions.FLAGS)
    with pytest.raises(ValueError):
        questions.prepare_event(plan, pin, value, value_pin, [], [], template, *inputs, authorized=True)


@pytest.mark.parametrize("selection", [[], ["a" * 64], ["bad"]])
def test_bad_form_selection(case, selection):
    plan, pin, value, value_pin, inputs = case
    with pytest.raises(ValueError):
        questions.form(plan, pin, value, value_pin, selection, *inputs, authorized=True)


def test_duplicate_form_reference_refused(case):
    plan, pin, value, value_pin, inputs = case
    ref = plan["payload"]["tasks"][0]["proposal_task_id"]
    with pytest.raises(ValueError, match="duplicate selected"):
        questions.form(plan, pin, value, value_pin, [ref, ref], *inputs, authorized=True)


def test_observation_disagreement_followup_and_withdrawal(case):
    a = event(case, evidence=[{"kind": "reviewer_document", "sha256": "a" * 64}])
    b = event(case, [a], action="disagreement", label="reviewer-b", target=a["sha256"])
    c = event(case, [a, b], action="followup_requested", label="reviewer-b")
    d = event(case, [a, b, c], action="withdrawal", target=a["sha256"])
    p = report(case, [a, b, c, d])["payload"]
    assert p["event_count"] == 4
    assert p["questions_with_active_notes"] == p["questions_with_active_disagreements"] == 1
    assert p["questions_with_active_followups"] == 1
    assert p["withdrawals"] == [{"withdrawn_event_sha256": a["sha256"], "withdrawal_event_sha256": d["sha256"]}]
    q = p["question_rows"][0]
    assert q["active_note_sha256"] == [b["sha256"], c["sha256"]]
    assert q["active_observation_count"] == 0
    assert q["active_disagreement_count"] == q["active_followup_count"] == 1
    assert q["withdrawn_note_sha256"] == [a["sha256"]]
    assert p["reference_rows"][0]["reference_review_completed"] is False
    assert b["payload"]["previous_event_sha256"] == a["sha256"]
    encoded = gate.canonical(p)
    assert b"reviewer-a" not in encoded and b"reviewer-b" not in encoded
    assert b"Private synthetic note" not in encoded and b"a" * 64 not in encoded


def test_withdrawal_retains_history_and_removes_active_count(case):
    a = event(case)
    b = event(case, [a], action="withdrawal", target=a["sha256"])
    p = report(case, [a, b])["payload"]
    assert p["event_count"] == 2 and p["questions_with_active_notes"] == 0
    assert p["question_rows"][0]["note_state"] == "history_only"
    assert p["question_rows"][0]["note_sha256"] == [a["sha256"], b["sha256"]]
    assert p["references_without_active_notes"] == 1


@pytest.mark.parametrize("kind", ["cross_reviewer", "missing_target", "unknown_target",
                                  "withdrawal_evidence", "unknown_task", "unknown_action",
                                  "bad_evidence_type", "duplicate_evidence", "bad_reviewer"])
def test_prepare_event_rejects_invalid_response(case, kind):
    a = event(case)
    kwargs = {"action": "withdrawal", "target": a["sha256"]}
    if kind == "cross_reviewer":
        kwargs["label"] = "reviewer-b"
    elif kind == "missing_target":
        kwargs["target"] = None
    elif kind == "unknown_target":
        kwargs["target"] = "f" * 64
    elif kind == "withdrawal_evidence":
        kwargs["evidence"] = [{"kind": "reviewer_document", "sha256": "a" * 64}]
    elif kind == "unknown_task":
        kwargs = {"task": "f" * 64}
    elif kind == "unknown_action":
        kwargs = {"action": "approve"}
    elif kind == "bad_evidence_type":
        kwargs = {"evidence": [{"kind": "clinical_approval", "sha256": "a" * 64}]}
    elif kind == "duplicate_evidence":
        kwargs = {"evidence": [{"kind": "reviewer_document", "sha256": "a" * 64}] * 2}
    else:
        kwargs = {"label": "not a valid label"}
    with pytest.raises(ValueError):
        event(case, [a], **kwargs)


def test_double_withdrawal_refused(case):
    a = event(case)
    b = event(case, [a], action="withdrawal", target=a["sha256"])
    with pytest.raises(ValueError, match="already withdrawn"):
        event(case, [a, b], action="withdrawal", target=a["sha256"])


@pytest.mark.parametrize("kind", ["missing_pin", "wrong_pin", "wrong_order", "duplicate",
                                  "changed_note", "changed_sequence", "other_plan", "changed_previous"])
def test_exact_event_history_tampering_refused(case, kind):
    a = event(case)
    b = event(case, [a], action="followup_requested")
    events, pins = [a, b], [a["sha256"], b["sha256"]]
    if kind == "missing_pin":
        pins.pop()
    elif kind == "wrong_pin":
        pins[-1] = "f" * 64
    elif kind == "wrong_order":
        events.reverse()
        pins.reverse()
    elif kind == "duplicate":
        events.append(a)
        pins.append(a["sha256"])
    else:
        value = copy.deepcopy(b["payload"])
        if kind == "changed_note":
            value["note"] = "Different note."
        elif kind == "changed_sequence":
            value["sequence"] = 1
        elif kind == "other_plan":
            value["plan_sha256"] = "f" * 64
        else:
            value["previous_event_sha256"] = None
        events[-1] = gate.seal(notes.EVENT, value)
        if kind != "changed_note":
            pins[-1] = events[-1]["sha256"]
    with pytest.raises(ValueError):
        report(case, events, pins)


def test_extension_preserves_exact_independent_prefix(case):
    plan, pin, value, value_pin, inputs = case
    a = event(case)
    b = event(case, [a], action="followup_requested")
    old = report(case, [a])
    p = questions.extend(old, old["sha256"], plan, pin, value, value_pin,
                         [a, b], [a["sha256"], b["sha256"]], *inputs, authorized=True)["payload"]
    assert p["previous_event_count"] == 1 and p["current_event_count"] == 2
    assert p["new_event_sha256"] == [b["sha256"]]
    assert p["current_review"] == report(case, [a, b])
    assert p["closed_requirement_count"] == 0
    assert all(p[k] is False for k in questions.FLAGS)


def test_extension_rejects_rewrite_and_nonappend(case):
    plan, pin, value, value_pin, inputs = case
    a = event(case)
    b = event(case, action="followup_requested")
    c = event(case, [b])
    old = report(case, [a])
    for events in ([a], [b, c]):
        with pytest.raises(ValueError):
            questions.extend(old, old["sha256"], plan, pin, value, value_pin,
                             events, [x["sha256"] for x in events], *inputs, authorized=True)


def test_verify_rejects_forged_counts_and_authority(case):
    plan, pin, value, value_pin, inputs = case
    a = event(case)
    old = report(case, [a])
    args = (plan, pin, value, value_pin, [a], [a["sha256"]], *inputs)
    assert questions.verify(old, old["sha256"], *args, authorized=True) == old
    for key, val in (("closed_question_count", 1), ("question_rows", []),
                     ("merge_authorized", True), ("independent_review_completed", True)):
        fake = gate.seal(questions.REPORT, dict(old["payload"], **{key: val}))
        with pytest.raises(ValueError, match="does not reproduce"):
            questions.verify(fake, fake["sha256"], *args, authorized=True)


def test_question_plan_tampering_refused(case):
    plan, _, value, value_pin, inputs = case
    body = copy.deepcopy(plan["payload"])
    body["tasks"][0]["question"] = "Different question"
    body["tasks_sha256"] = gate.digest(body["tasks"])
    forged = gate.seal(questions.PLAN, body)
    with pytest.raises(ValueError, match="does not reproduce"):
        questions.capture(forged, forged["sha256"], value, value_pin, [], [], *inputs, authorized=True)


def test_explicit_custody_required(case):
    plan, pin, value, value_pin, inputs = case
    with pytest.raises(ValueError):
        questions.freeze(value, value_pin, *inputs)
    with pytest.raises(ValueError):
        questions.capture(plan, pin, value, value_pin, [], [], *inputs)
    with pytest.raises(ValueError):
        questions.prepare_event(plan, pin, value, value_pin, [], [], response(case), *inputs)
