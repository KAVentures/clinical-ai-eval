"""Detached lock metadata must preserve the original disclosed roster.

The matched lock contains detailed presentation metadata. Protected
locks intentionally expose less. Tests check only the constraints
possible from each native projection, not hidden original input data.
"""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_retained_detached_lock as metadata
from caeval import citation_evaluator_cohort_retained as retained
from caeval import citation_research_separation as separation
from tests_unit.test_citation_retained_study_export import fixture
from tests_unit.test_citation_applicability import d


@pytest.fixture(scope="module", params=["matched", "protected"])
def native(request):
    _, package = fixture(request.param, selected=[])
    files = package["files"]
    return request.param, files["pre_reference_lock"]["payload"], files["original_report"]["payload"]


def test_native_lock_roster_and_report_reconcile(native):
    scope, lock, report = native
    rows, arms, evaluators = metadata.check_lock(scope, lock)
    assert len(rows) == len(lock["cells"])
    assert arms == {row["arm_id"] for row in lock["cells"]}
    assert metadata.check_report(scope, lock, report)
    if scope == "protected":
        assert evaluators is None
    else:
        assert evaluators


def state_field(scope):
    return "status" if scope == "matched" else "response_plan_status"


def replayed(scope, lock):
    return next(row for row in lock["cells"] if row[state_field(scope)] == "response_plan_replayed")


def unknown(scope, lock):
    row = next((row for row in lock["cells"] if row[state_field(scope)] != "response_plan_replayed"), None)
    if row is None:
        pytest.skip("fixture has no unknown task roster")
    return row


def test_rehashed_lock_cannot_claim_reference_access(native):
    scope, lock, _ = native
    changed = dict(lock, reference_labels_consumed=True)
    with pytest.raises(ValueError, match="claims reference access"):
        metadata.check_lock(scope, changed)


def test_rehashed_lock_cannot_claim_verified_chronology(native):
    scope, lock, _ = native
    changed = dict(lock, output_frozen_before_reference_access_verified=True)
    with pytest.raises(ValueError, match="claims verified chronology"):
        metadata.check_lock(scope, changed)


@pytest.mark.parametrize("mutate", [
    lambda p: p["cells"].append(copy.deepcopy(p["cells"][0])),
    lambda p: p["cells"].reverse(),
    lambda p: p["cells"][0].update(unit_id=""),
    lambda p: p["cells"][0].update(arm_id=[]),
    lambda p: p["cells"][0].update(extra=True),
])
def test_malformed_native_cell_roster_refused(native, mutate):
    scope, lock, _ = native
    changed = copy.deepcopy(lock)
    mutate(changed)
    with pytest.raises(ValueError):
        metadata.check_lock(scope, changed)


def test_native_lock_cannot_drop_one_cell_from_a_unit(native):
    scope, lock, _ = native
    changed = copy.deepcopy(lock)
    changed["cells"].pop(0)
    with pytest.raises(ValueError):
        metadata.check_lock(scope, changed)


def test_native_lock_cannot_share_plan_commitment_across_available_cells(native):
    scope, lock, _ = native
    changed = copy.deepcopy(lock)
    rows = [row for row in changed["cells"] if row["plan_sha256"] is not None]
    if len(rows) < 2:
        pytest.skip("requires two available response cells")
    rows[1]["plan_sha256"] = rows[0]["plan_sha256"]
    with pytest.raises(ValueError, match="plan reused"):
        metadata.check_lock(scope, changed)


def test_unknown_roster_cannot_gain_task_counts(native):
    scope, lock, _ = native
    changed = copy.deepcopy(lock)
    row = unknown(scope, changed)
    row["planned_task_counts"] = {"coverage": 0, "source": 0}
    with pytest.raises(ValueError, match="unknown detached lock roster"):
        metadata.check_lock(scope, changed)


def test_unknown_roster_cannot_gain_presentation_pin(native):
    scope, lock, _ = native
    changed = copy.deepcopy(lock)
    unknown(scope, changed)["presentation_sha256"] = d("presentation")
    with pytest.raises(ValueError, match="unknown detached lock roster"):
        metadata.check_lock(scope, changed)


@pytest.mark.parametrize("value", [None, "bad", False, []])
def test_known_roster_requires_valid_plan_commitment(native, value):
    scope, lock, _ = native
    changed = copy.deepcopy(lock)
    replayed(scope, changed)["plan_sha256"] = value
    with pytest.raises(ValueError):
        metadata.check_lock(scope, changed)


@pytest.mark.parametrize("value", [None, "bad", False, []])
def test_known_roster_requires_valid_presentation_commitment(native, value):
    scope, lock, _ = native
    changed = copy.deepcopy(lock)
    replayed(scope, changed)["presentation_sha256"] = value
    with pytest.raises(ValueError):
        metadata.check_lock(scope, changed)


@pytest.mark.parametrize("value", [
    None, [], {}, {"coverage": True, "source": 0}, {"coverage": -1, "source": 0},
    {"coverage": 0, "source": 0, "other": 1}, {"coverage": 10**9, "source": 0},
])
def test_known_task_roster_exact_domain_counts(native, value):
    scope, lock, _ = native
    changed = copy.deepcopy(lock)
    replayed(scope, changed)["planned_task_counts"] = value
    with pytest.raises(ValueError):
        metadata.check_lock(scope, changed)


def test_single_unit_cannot_switch_groups_or_partitions_across_arms(native):
    scope, lock, _ = native
    changed = copy.deepcopy(lock)
    first, second = changed["cells"][:2]
    assert first["unit_id"] == second["unit_id"]
    field = "group_id" if scope == "matched" else "partition"
    second[field] = "different-group" if scope == "matched" else next(
        p for p in separation.PROTECTED if p != first[field])
    with pytest.raises(ValueError, match="unit scope differs across arms"):
        metadata.check_lock(scope, changed)


def test_unknown_response_status_is_not_a_known_negative_reference(native):
    scope, lock, _ = native
    changed = copy.deepcopy(lock)
    changed["cells"][0][state_field(scope)] = "reference_not_supplied"
    with pytest.raises(ValueError, match="invalid detached locked response status"):
        metadata.check_lock(scope, changed)


def test_report_arm_roster_cannot_omit_a_frozen_arm(native):
    scope, lock, report = native
    changed = copy.deepcopy(report)
    view = changed if scope == "matched" else changed["by_partition"][0]
    view["by_arm"].pop()
    with pytest.raises(ValueError, match="arm roster"):
        metadata.check_report(scope, lock, changed)


def test_report_group_identity_cannot_change_across_arms(native):
    scope, lock, report = native
    changed = copy.deepcopy(report)
    view = changed if scope == "matched" else next(v for v in changed["by_partition"] if v["children"])
    first, second = view["children"][:2]
    assert first["unit_id"] == second["unit_id"]
    second["group_id"] = "different-group"
    with pytest.raises(ValueError, match="unit group differs across arms"):
        metadata.check_report(scope, lock, changed)


def test_protected_lock_excluded_partition_cannot_name_qualification(native):
    scope, lock, _ = native
    if scope != "protected":
        pytest.skip("protected lock only")
    changed = copy.deepcopy(lock)
    changed["nonprotected_cells_excluded"]["qualification"] = 2
    with pytest.raises(ValueError, match="excluded partition roster"):
        metadata.check_lock(scope, changed)


def test_protected_excluded_count_must_be_complete_arm_grid(native):
    scope, lock, _ = native
    if scope != "protected":
        pytest.skip("protected lock only")
    changed = copy.deepcopy(lock)
    changed["nonprotected_cells_excluded"]["construction"] = 1
    with pytest.raises(ValueError, match="full arm roster"):
        metadata.check_lock(scope, changed)


def test_protected_cell_cannot_enter_development_partition(native):
    scope, lock, _ = native
    if scope != "protected":
        pytest.skip("protected lock only")
    changed = copy.deepcopy(lock)
    changed["cells"][0]["partition"] = "development"
    with pytest.raises(ValueError, match="nonprotected cell"):
        metadata.check_lock(scope, changed)


def test_protected_partition_denominator_cannot_be_reordered(native):
    scope, lock, _ = native
    if scope != "protected":
        pytest.skip("protected lock only")
    changed = copy.deepcopy(lock)
    changed["by_partition"].reverse()
    with pytest.raises(ValueError, match="partition denominator"):
        metadata.check_lock(scope, changed)


def test_matched_unavailable_cell_cannot_claim_unknown_reason(native):
    scope, lock, _ = native
    if scope != "matched":
        pytest.skip("matched lock only")
    changed = copy.deepcopy(lock)
    row = next((r for r in changed["cells"] if r["status"] == "response_unavailable"), None)
    if row is None:
        pytest.skip("fixture has no unavailable response")
    row["inventory_reason"] = "unknown"
    with pytest.raises(ValueError, match="unavailable response reason"):
        metadata.check_lock(scope, changed)


def test_matched_replayed_cell_cannot_claim_unavailable_reason(native):
    scope, lock, _ = native
    if scope != "matched":
        pytest.skip("matched lock only")
    changed = copy.deepcopy(lock)
    replayed(scope, changed)["inventory_reason"] = "response_unavailable"
    with pytest.raises(ValueError, match="available detached response claims"):
        metadata.check_lock(scope, changed)


def presentation(mode="batched", status="complete", tasks=5, batch_count=2, missing=None):
    if mode == "full":
        manifest, batches, indices = None, None, None
    else:
        manifest, batches = d("manifest"), batch_count
        indices = None if status == "not_supplied" else ([] if missing is None else missing)
    absent = status == "not_supplied"
    return {
        "evaluator_id": "evaluator", "mode": mode, "packet_sha256": d("packet"),
        "manifest_sha256": manifest, "planned_batch_count": batches,
        "attempt_inventory_status": status,
        "output_sha256": None if absent else d("output"),
        "artifact_receipt_sha256": None if absent else d("artifact"),
        "missing_attempt_task_count": tasks if absent else (1 if status == "partial_batch" and tasks else 0),
        "parse_state_counts": None, "missing_batch_indices": indices,
    }


@pytest.mark.parametrize("mode,status,tasks,batches,missing", [
    ("full", "complete", 5, 0, None),
    ("full", "not_supplied", 0, 0, None),
    ("batched", "complete", 5, 2, []),
    ("batched", "not_supplied", 5, 2, None),
    ("batched", "partial_batch", 5, 2, [1]),
    ("batched", "complete", 0, 1, []),
    ("batched", "partial_batch", 0, 1, [0]),
])
def test_presentation_metadata_valid_modes(mode,status,tasks,batches,missing):
    value = presentation(mode,status,tasks,batches,missing)
    assert metadata._presentation(value,tasks) == ("evaluator",mode)


@pytest.mark.parametrize("mutate", [
    lambda r:r.update(mode="other"),
    lambda r:r.update(packet_sha256="bad"),
    lambda r:r.update(manifest_sha256=None),
    lambda r:r.update(planned_batch_count=True),
    lambda r:r.update(planned_batch_count=0),
    lambda r:r.update(planned_batch_count=6),
    lambda r:r.update(attempt_inventory_status="invented"),
    lambda r:r.update(missing_batch_indices=[0]),
    lambda r:r.update(missing_batch_indices=None),
    lambda r:r.update(extra=True),
])
def test_invalid_batched_presentation_metadata_refused(mutate):
    value = presentation()
    mutate(value)
    with pytest.raises(ValueError):
        metadata._presentation(value,5)


@pytest.mark.parametrize("indices", [[-1],[2],[True],[1,1],[1,0],[]])
def test_partial_batch_indices_exact_order_and_range(indices):
    value = presentation(status="partial_batch",missing=indices)
    with pytest.raises(ValueError):
        metadata._presentation(value,5)


@pytest.mark.parametrize("missing", [0,5])
def test_partial_batch_task_count_incompatible_with_nonempty_batch_roster(missing):
    value = presentation(status="partial_batch",missing=[1])
    value["missing_attempt_task_count"] = missing
    with pytest.raises(ValueError,match="incompatible with batch roster"):
        metadata._presentation(value,5)


@pytest.mark.parametrize("field,value", [
    ("manifest_sha256",d("unexpected")), ("planned_batch_count",1),
    ("missing_batch_indices",[]), ("attempt_inventory_status","partial_batch"),
])
def test_full_presentation_cannot_claim_batch_metadata(field,value):
    row = presentation(mode="full")
    row[field] = value
    with pytest.raises(ValueError,match="full presentation contains batch"):
        metadata._presentation(row,5)


def test_empty_batch_roster_cannot_invent_missing_tasks():
    row = presentation(status="partial_batch",tasks=0,batch_count=1,missing=[0])
    row["missing_attempt_task_count"] = 1
    with pytest.raises(ValueError):
        metadata._presentation(row,0)
