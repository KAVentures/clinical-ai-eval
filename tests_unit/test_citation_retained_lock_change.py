"""Historical retained artifact lock changes must not rewrite earlier evidence."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_evaluator_cohort_retained as retained
from tests_unit.test_citation_evaluator_cohort_retained import setup, attempt_set, run_lock, run_report


def snapshot(common, plans, attempts):
    receipt = run_lock(common, plans, attempts)
    return {"plans":copy.deepcopy(plans),"attempt_sets":copy.deepcopy(attempts),
            "receipt":receipt,"receipt_sha256":receipt["sha256"]}


def compare(common, first, second):
    receipt = retained.compare_locks(*common, first, second)
    assert retained.verify_change(*common, first, second, receipt, receipt["sha256"]) == receipt
    return receipt["payload"]


def cell(result, unit, arm):
    return next(row for row in result["cells"] if (row["unit_id"],row["arm_id"]) == (unit,arm))


def evaluator(row, ident):
    return next(item for item in row["evaluators"] if item["evaluator_id"] == ident)


def test_identical_locks_are_unchanged():
    common,plans,_ = setup()
    before = snapshot(common,plans,[attempt_set(common,plans[0])])
    q = compare(common,before,before)
    assert q["same_lock"]
    assert q["response_plan_change_counts"] == {
        "unchanged":6,"newly_retained":0,"no_longer_retained":0,"changed":0}
    assert q["known_task_count_delta"] == {"coverage":0,"source":0}
    assert all(not row["output_commitment_changed"] for c in q["cells"] for row in c["evaluators"])
    assert not q["previous_lock_superseded"]
    assert not q["chronological_order_independently_verified"]


def test_new_plan_and_artifacts_change_only_corresponding_cells():
    common,plans,_ = setup()
    previous = snapshot(common,plans[1:],[])
    current = snapshot(common,plans,[attempt_set(common,plans[0])])
    q = compare(common,previous,current)
    key = plans[0]["unit_id"],plans[0]["arm_id"]
    assert q["response_plan_change_counts"]["newly_retained"] == 1
    assert q["known_task_count_delta"] == {"coverage":3,"source":2}
    row = cell(q,*key)
    assert row["previous_response_plan_status"] == "response_plan_not_supplied"
    assert row["previous_task_counts"] is None
    assert row["current_task_counts"] == {"coverage":3,"source":2}
    assert all(e["artifact_change"]=="newly_retained" for e in row["evaluators"])
    reverse = compare(common,current,previous)
    assert reverse["known_task_count_delta"] == {"coverage":-3,"source":-2}
    assert reverse["response_plan_change_counts"]["no_longer_retained"] == 1


def test_missing_attempts_vs_removed_plan_remain_distinct():
    common,plans,_ = setup()
    previous = snapshot(common,plans,[attempt_set(common,plans[0])])
    current = snapshot(common,plans,[])
    q = compare(common,previous,current)
    assert q["response_plan_change_counts"]["unchanged"] == 6
    row = cell(q,plans[0]["unit_id"],plans[0]["arm_id"])
    for item in row["evaluators"]:
        assert item["artifact_change"] == "no_longer_retained"
        assert item["current_attempt_inventory_status"] == "not_supplied"
        assert item["current_missing_attempt_task_count"] == 5
    assert q["known_task_count_delta"] == {"coverage":0,"source":0}


def test_malformed_byte_edit_changes_receipt_without_changing_canonical_output():
    common,plans,_ = setup()
    attempts = [attempt_set(common,plans[0],malformed=True,only="one")]
    first = snapshot(common,plans,attempts)
    attempts[0]["evaluators"][0]["batch_attempts"][0]["attempts"][0]["raw_response"] += " "
    second = snapshot(common,plans,attempts)
    q = compare(common,first,second)
    row = evaluator(cell(q,plans[0]["unit_id"],plans[0]["arm_id"]),"one")
    assert row["artifact_change"] == "changed"
    assert row["previous_artifact_receipt_sha256"] != row["current_artifact_receipt_sha256"]
    assert row["previous_output_sha256"] == row["current_output_sha256"]
    assert not row["output_commitment_changed"]


def test_partial_batch_completion_is_explicit_change():
    common,plans,_ = setup()
    first = snapshot(common,plans,[attempt_set(common,plans[0],omit=(0,))])
    second = snapshot(common,plans,[attempt_set(common,plans[0])])
    q = compare(common,first,second)
    row = evaluator(cell(q,plans[0]["unit_id"],plans[0]["arm_id"]),"one")
    assert row["artifact_change"] == "changed"
    assert row["previous_attempt_inventory_status"] == "partial_batch"
    assert row["current_attempt_inventory_status"] == "complete"
    assert row["previous_missing_attempt_task_count"] == 1
    assert row["current_missing_attempt_task_count"] == 0


def test_prior_lock_cannot_be_substituted_after_reference_attachment():
    common,plans,evidence = setup()
    first = snapshot(common,plans,[])
    second = snapshot(common,plans,[attempt_set(common,plans[0])])
    q = compare(common,first,second)
    assert not q["previous_lock_superseded"]
    old = run_report(common,plans,[],first["receipt"],evidence)
    assert old["pre_reference_artifact_lock_sha256"] == first["receipt_sha256"]
    with pytest.raises(ValueError,match="lock does not replay"):
        run_report(common,plans,second["attempt_sets"],first["receipt"],evidence)


def test_two_independent_pins_required():
    common,plans,_ = setup()
    previous = snapshot(common,plans,[])
    current = snapshot(common,plans,[attempt_set(common,plans[0])])
    current["receipt_sha256"] = previous["receipt_sha256"]
    with pytest.raises(ValueError):
        retained.compare_locks(*common,previous,current)


def test_forged_change_authorization_cannot_replay():
    common,plans,_ = setup()
    previous = snapshot(common,plans,[])
    current = snapshot(common,plans,[attempt_set(common,plans[0])])
    receipt = retained.compare_locks(*common,previous,current)
    payload = copy.deepcopy(receipt["payload"])
    payload["previous_lock_superseded"] = True
    forged = qual.seal(retained.CHANGE,payload)
    with pytest.raises(ValueError,match="change receipt does not replay"):
        retained.verify_change(*common,previous,current,forged,forged["sha256"])
