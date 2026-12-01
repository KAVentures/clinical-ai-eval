"""Adversarial structure-only history inspection, with native fixtures."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_retained_detached_history as history
from caeval import citation_retained_detached_history_structure as structure
from caeval import citation_retained_study_export as export
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_retained_detached_pair import native_exports


@pytest.fixture(scope="module", params=["matched", "protected"])
def histories(request):
    a, b = native_exports(request.param, selected=["source_lineage"])
    prefix = history.inspect([a, b])
    anchor = {"position": 2, "checkpoint_sha256": prefix["payload"]["latest_checkpoint_sha256"]}
    complete = history.inspect([a, b, a, b], anchor=anchor)
    return prefix, complete


def inspect(value, **kwargs):
    return structure.inspect(value, value["sha256"], **kwargs)


def mutate(receipt, fn):
    p = copy.deepcopy(receipt["payload"])
    fn(p)
    return qual.seal(history.REPORT, p)


def change_checkpoint(receipt, position, fn):
    # Rebuild the altered checkpoint and every downstream link. A
    # structural verifier must reject semantic contradictions even if
    # a malicious exporter recomputes all affected hashes.
    def change(p):
        for i in range(position - 1, len(p["checkpoints"])):
            row = copy.deepcopy(p["checkpoints"][i]["payload"])
            if i == position - 1:
                fn(row)
            if i:
                row["previous_checkpoint_sha256"] = p["checkpoint_sha256s"][i - 1]
            new = qual.seal(history.CHECKPOINT, row)
            p["checkpoints"][i] = new
            p["checkpoint_sha256s"][i] = new["sha256"]
        p["latest_checkpoint_sha256"] = p["checkpoint_sha256s"][-1]
        if p["expected_anchor"] is not None:
            pos = p["expected_anchor"]["position"]
            p["expected_anchor"]["checkpoint_sha256"] = p["checkpoint_sha256s"][pos - 1]
    return mutate(receipt, change)


def test_native_structure_checks_all_disclosed_counts_without_native_replay(histories, monkeypatch):
    _, complete = histories
    monkeypatch.setattr(export, "inspect", lambda *a: pytest.fail("native transport opened"))
    result = inspect(complete)
    p = result["payload"]
    assert p["disclosed_chain_and_counters_consistent"]
    assert p["snapshot_count"] == 4
    assert p["distinct_index_count"] == 2
    assert p["distinct_reference_attachment_count"] == 2
    assert p["distinct_ordered_native_pair_count"] == 2
    assert p["declared_history_anchor"] == complete["payload"]["expected_anchor"]
    assert not p["independent_checkpoint_matched"]
    assert not p["declared_native_inspections_independently_replayed"]
    assert not p["transport_byte_count_independently_recomputed"]
    assert all(p[k] is False for k in history.FALSE_FLAGS)
    assert structure.verify(complete, complete["sha256"], result, result["sha256"]) == result


def test_independent_checkpoint_is_separate_from_declared_anchor(histories):
    prefix, complete = histories
    anchor = {"position": 2, "checkpoint_sha256": prefix["payload"]["latest_checkpoint_sha256"]}
    result = inspect(complete, expected_checkpoint=anchor)
    assert result["payload"]["independent_checkpoint_matched"]
    assert result["payload"]["independently_supplied_checkpoint"] == anchor
    with pytest.raises(ValueError, match="independently retained checkpoint"):
        inspect(complete, expected_checkpoint=dict(anchor, checkpoint_sha256=d("wrong")))


def test_structural_prefix_comparison_keeps_both_history_pins(histories):
    prefix, complete = histories
    result = structure.prefix_compare(prefix, prefix["sha256"], complete, complete["sha256"])["payload"]
    assert result["retained_prefix_count"] == 2
    assert result["appended_declared_snapshot_count"] == 2
    assert result["previous_history_sha256"] == prefix["sha256"]
    assert result["current_history_sha256"] == complete["sha256"]
    assert not result["same_declared_checkpoint_sequence"]
    assert not result["declared_native_inspections_independently_replayed"]


def test_same_prefix_is_not_fresh_evidence(histories):
    prefix, _ = histories
    result = structure.prefix_compare(prefix, prefix["sha256"], prefix, prefix["sha256"])["payload"]
    assert result["same_declared_checkpoint_sequence"]
    assert result["appended_declared_snapshot_count"] == 0
    assert not result["clinical_validation"]


def test_shorter_current_history_refused(histories):
    prefix, complete = histories
    with pytest.raises(ValueError, match="shorter"):
        structure.prefix_compare(complete, complete["sha256"], prefix, prefix["sha256"])


@pytest.mark.parametrize("field", structure.DECLARED_TRUE)
def test_missing_native_inspection_declaration_refused(histories, field):
    prefix, _ = histories
    altered = mutate(prefix, lambda p: p.__setitem__(field, False))
    with pytest.raises(ValueError, match="required declaration"):
        inspect(altered)


@pytest.mark.parametrize("field", history.FALSE_FLAGS)
def test_resealed_unestablished_authority_refused(histories, field):
    prefix, _ = histories
    altered = mutate(prefix, lambda p: p.__setitem__(field, True))
    with pytest.raises(ValueError, match="unestablished authority"):
        inspect(altered)


@pytest.mark.parametrize("field", [
    "snapshot_count", "distinct_index_count", "distinct_reference_attachment_count",
    "revisited_reference_attachment_count", "native_adjacent_pair_inspection_count",
    "cell_reference_commitment_observations", "distinct_cell_reference_commitments",
    "revisited_cell_reference_commitment_observations",
])
def test_history_counter_must_equal_chain_denominator(histories, field):
    _, complete = histories
    for value in (True, complete["payload"][field] + 1):
        altered = mutate(complete, lambda p: p.__setitem__(field, value))
        with pytest.raises(ValueError):
            inspect(altered)


@pytest.mark.parametrize("field,value", [
    ("scope", "wrong"),
    ("classification", "public"),
    ("prepared_sha256", "bad"),
    ("aggregate_canonical_transport_bytes", True),
    ("aggregate_canonical_transport_bytes", 0),
    ("aggregate_canonical_transport_bytes", history.MAX_HISTORY_BYTES + 1),
    ("anchor_pin_matched", 1),
    ("limitations", ["none"]),
])
def test_history_top_level_schema_and_bounds(histories, field, value):
    _, complete = histories
    with pytest.raises(ValueError):
        inspect(mutate(complete, lambda p: p.__setitem__(field, value)))


def test_history_unknown_and_missing_fields_refused(histories):
    prefix, _ = histories
    for fn in (lambda p: p.update(extra=True), lambda p: p.pop("limitations")):
        with pytest.raises(ValueError, match="field roster"):
            inspect(mutate(prefix, fn))


def test_wrong_external_history_pin_refused(histories):
    prefix, _ = histories
    with pytest.raises(ValueError):
        structure.inspect(prefix, d("not independent pin"))


def test_checkpoint_payload_extra_field_refused_after_rehash(histories):
    _, complete = histories
    altered = change_checkpoint(complete, 3, lambda p: p.update(extra=True))
    with pytest.raises(ValueError, match="checkpoint field roster"):
        inspect(altered)


@pytest.mark.parametrize("field,value", [
    ("position", True),
    ("position", 8),
    ("index_sha256", "0"*64),
    ("native_pair_inspection_sha256", None),
    ("attachment_commitment_revisited", 1),
    ("revisited_cell_reference_commitments", -1),
    ("cell_reference_commitments_checked", True),
])
def test_checkpoint_exact_identity_and_types(histories, field, value):
    _, complete = histories
    altered = change_checkpoint(complete, 3, lambda p: p.__setitem__(field, value))
    with pytest.raises(ValueError):
        inspect(altered)


def test_initial_checkpoint_cannot_claim_pair(histories):
    prefix, _ = histories
    altered = change_checkpoint(prefix, 1, lambda p: p.update(native_pair_inspection_sha256=d("pair")))
    with pytest.raises(ValueError, match="initial.*native pair"):
        inspect(altered)


def test_first_checkpoint_cannot_revisit_prior_cells(histories):
    prefix, _ = histories
    altered = change_checkpoint(prefix, 1, lambda p: p.update(revisited_cell_reference_commitments=1))
    with pytest.raises(ValueError, match="initial history checkpoint"):
        inspect(altered)


def test_repeated_index_cannot_bind_different_result(histories):
    _, complete = histories
    altered = change_checkpoint(complete, 3, lambda p: p.update(study_result_sha256=d("other result")))
    with pytest.raises(ValueError, match="revisited index"):
        inspect(altered)


def test_revisited_ordered_pair_cannot_change_native_pair_commitment(histories):
    _, complete = histories
    altered = change_checkpoint(complete, 4, lambda p: p.update(native_pair_inspection_sha256=d("other pair")))
    with pytest.raises(ValueError, match="revisited ordered pair"):
        inspect(altered)


def test_repeated_attachment_requires_full_reference_recurrence(histories):
    _, complete = histories
    altered = change_checkpoint(complete, 3, lambda p: p.update(revisited_cell_reference_commitments=0))
    with pytest.raises(ValueError, match="preserve all cell"):
        inspect(altered)


def test_repeated_attachment_flag_cannot_be_cleared(histories):
    _, complete = histories
    altered = change_checkpoint(complete, 3, lambda p: p.update(attachment_commitment_revisited=False))
    with pytest.raises(ValueError, match="attachment recurrence"):
        inspect(altered)


def test_frozen_response_count_cannot_change_between_checkpoints(histories):
    _, complete = histories
    altered = change_checkpoint(complete, 3, lambda p: p.update(
        cell_reference_commitments_checked=p["cell_reference_commitments_checked"] + 1))
    with pytest.raises(ValueError, match="fixed cell count"):
        inspect(altered)


def test_native_pair_pin_cannot_be_removed_from_later_checkpoint(histories):
    prefix, _ = histories
    altered = change_checkpoint(prefix, 2, lambda p: p.update(native_pair_inspection_sha256=None))
    with pytest.raises(ValueError):
        inspect(altered)


def test_declared_anchor_must_point_to_actual_checkpoint(histories):
    _, complete = histories
    altered = mutate(complete, lambda p: p["expected_anchor"].update(checkpoint_sha256=d("unrelated")))
    with pytest.raises(ValueError, match="declared anchor"):
        inspect(altered)


def test_tampered_checkpoint_envelope_detected_even_with_valid_outer_hash(histories):
    _, complete = histories
    altered = mutate(complete, lambda p: p["checkpoints"][1]["payload"].update(position=99))
    with pytest.raises(ValueError, match="integrity mismatch"):
        inspect(altered)


def test_prefix_requires_same_frozen_study(histories):
    prefix, complete = histories
    changed = mutate(complete, lambda p: p.update(prepared_sha256=d("other preparation")))
    with pytest.raises(ValueError, match="different frozen studies"):
        structure.prefix_compare(prefix, prefix["sha256"], changed, changed["sha256"])


def test_structural_inspection_verification_rejects_resealed_authority(histories):
    prefix, _ = histories
    original = inspect(prefix)
    p = dict(original["payload"], clinical_validation=True)
    altered = qual.seal(structure.SCHEMA, p)
    with pytest.raises(ValueError, match="does not replay"):
        structure.verify(prefix, prefix["sha256"], altered, altered["sha256"])
