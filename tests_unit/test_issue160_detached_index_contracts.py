"""Focused direct preflight contracts for the two changed citation entry points.

These tests exercise the frozen integration behavior without changing
production scoring, scientific endpoints, or the original test tree.
"""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_private_directory as private
from caeval import citation_retained_detached_pair as pair
from caeval import citation_retained_study_bundle_cli as cli
from caeval import citation_retained_study_export as export
from tests_unit.test_citation_retained_detached_pair import historical, historical_all


def reseal(index, change):
    payload = copy.deepcopy(index["payload"])
    change(payload)
    return qual.seal(export.INDEX, payload)


def entry(payload, role):
    return next(row for row in payload["entries"] if row["role"] == role)


def preflight(a, b):
    return pair.preflight_indexes(a, a["sha256"], b, b["sha256"])


def test_valid_preflight_both_directions_and_identical(historical):
    a, b = [item[0] for item in historical]
    scope = a["payload"]["scope"]
    assert preflight(a, b) == scope
    assert preflight(b, a) == scope
    assert preflight(a, a) == scope
    assert preflight(b, b) == scope


@pytest.mark.parametrize("role", ["pre_reference_lock", "handoff_design", "source_lineage"])
@pytest.mark.parametrize("field", ["native_sha256", "role_bound_sha256"])
def test_changed_frozen_role_commitment_is_rejected(historical, role, field):
    a, b = [item[0] for item in historical]
    changed = reseal(b, lambda p: entry(p, role).__setitem__(field, "a" * 64))
    # Confirm the mutant is individually well formed. It is the paired
    # preflight, not malformed JSON or a stale digest, that rejects it.
    export._index_header(changed, changed["sha256"])
    with pytest.raises(ValueError, match="frozen native commitment"):
        preflight(a, changed)


@pytest.mark.parametrize("mode", ["same_attachment_changed_result", "changed_attachment_same_result"])
def test_attachment_result_relation_is_bidirectional(historical, mode):
    a, b = [item[0] for item in historical]
    if mode == "same_attachment_changed_result":
        changed = reseal(a, lambda p: p.__setitem__("study_result_sha256", "a" * 64))
    else:
        changed = reseal(b, lambda p: p.__setitem__("study_result_sha256",
                                                   a["payload"]["study_result_sha256"]))
    export._index_header(changed, changed["sha256"])
    with pytest.raises(ValueError, match="attachment and result commitments disagree"):
        preflight(a, changed)


def test_same_attachment_cannot_substitute_other_member_commitment(historical):
    a = historical[0][0]
    changed = reseal(a, lambda p: entry(p, "original_report").__setitem__(
        "role_bound_sha256", "a" * 64))
    export._index_header(changed, changed["sha256"])
    with pytest.raises(ValueError, match="identical detached attachment"):
        preflight(a, changed)


def test_selected_supplement_roster_cannot_narrow(historical_all):
    a, b = [item[0] for item in historical_all]
    def remove(p):
        selected = entry(p, "group_integrity")
        p["aggregate_canonical_receipt_bytes"] -= selected["canonical_bytes"]
        p["entries"].remove(selected)
    changed = reseal(b, remove)
    export._index_header(changed, changed["sha256"])
    with pytest.raises(ValueError, match="selected component rosters differ"):
        preflight(a, changed)


def test_required_status_cannot_change_even_if_both_indexes_valid(historical):
    a, b = [item[0] for item in historical]
    present = {row["role"] for row in b["payload"]["entries"]}
    possible = sorted(set(export.SUPPLEMENT_ROLES) - present
                      - set(b["payload"]["missing_required_components"]))
    if not possible:
        pytest.skip("fixture has no unselected optional component")
    def change(p):
        p["missing_required_components"] = sorted([*p["missing_required_components"], possible[0]])
        p["all_required_components_replayed"] = False
    changed = reseal(b, change)
    export._index_header(changed, changed["sha256"])
    with pytest.raises(ValueError, match="historical component status"):
        preflight(a, changed)


@pytest.mark.parametrize("side", [0, 1])
def test_preflight_refuses_wrong_independent_pin(historical, side):
    a, b = [item[0] for item in historical]
    pins = [a["sha256"], b["sha256"]]
    pins[side] = "f" * 64
    with pytest.raises(ValueError):
        pair.preflight_indexes(a, pins[0], b, pins[1])


def test_cli_index_callback_rejects_before_member_io(historical, tmp_path, monkeypatch):
    a, b = [item[0] for item in historical]
    changed = reseal(b, lambda p: entry(p, "handoff_design").__setitem__(
        "role_bound_sha256", "a" * 64))
    export._index_header(changed, changed["sha256"])
    calls = []
    def directory(path, roles, maximum, **kwargs):
        calls.append("index_callback")
        roles(changed)
        pytest.fail("member access reached after an adverse preflight")
    monkeypatch.setattr(private, "read_indexed_directory", directory)
    with pytest.raises(ValueError, match="frozen native commitment"):
        cli._read_export(tmp_path, changed["sha256"],
                         validate_index=lambda index: preflight(a, index))
    assert calls == ["index_callback"]
