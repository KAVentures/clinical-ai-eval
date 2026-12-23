"""Provider metadata review cannot replace frozen source or native CI evidence."""
import copy

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_provider_roster as provider
from tools import issue160_stack_native_binding as native
from tools import issue160_stack_provider_binding as binding
from tests_unit.test_issue160_combined_candidate_evidence import prepared
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_cross_pr_provider_review import provider_inputs
from tests_unit.test_issue160_provider_roster import raw, update_all
from tests_unit.test_issue160_stack_native_binding import inputs as native_inputs


def inputs(value, *, second_number=None, extra_frozen=False, edit=None):
    original = native_inputs(value, second_number=second_number)
    root, bp, bpin, sp, sr, package = original
    br = native.capture(*original, authorized=True)
    extra = []
    if extra_frozen:
        frozen = sr["payload"]["stack"][-1]
        extra = [raw(frozen["pr_number"], frozen["base_sha"], frozen["head_sha"],
                     base_ref=frozen["base_ref"])]
    triple, pins = provider_inputs(value, extra=extra, edit=edit)
    pp, pr, export = triple
    plan = binding.freeze(bpin, br["sha256"], pins["plan_sha256"],
                          pins["observation_sha256"], pins["export_sha256"])
    return root, plan, plan["sha256"], bp, br, sp, sr, package, pp, pr, export


@pytest.fixture
def ready(prepared):
    return inputs(prepared)


def capture(args):
    return binding.capture(*args, authorized=True)


def test_fresh_main_target_native_and_provider_binding(ready):
    value = capture(ready)
    p = value["payload"]
    assert p["fresh_native_binding_replayed"] and p["canonical_provider_observation_replayed"]
    assert p["current_native_observation_complete"]
    assert p["provider_candidate_exact_identity_observed"]
    assert p["declared_scope_metadata_matches_observed_export"]
    assert p["stack_provider_role_counts"] == {"declared_dependency": 1,
                                             "unclassified_open": 0, "not_observed": 0}
    assert p["stack_provider_frozen_metadata_state_counts"] == {
        "exact_frozen_metadata_observed": 1, "frozen_metadata_differs": 0,
        "incomplete_or_inconsistent_metadata": 0, "not_observed": 0}
    assert p["native_observation_blockers"] == p["stack_scope_observation_blockers"] == []
    assert p["provider_metadata_blockers"] == []
    row = p["stack_provider_rows"][0]
    assert row["provider_frozen_metadata_state"] == "exact_frozen_metadata_observed"
    assert row["changed_frozen_fields_if_detail_available"] == []
    assert row["independent_review_required"] and not row["historical_obligation_resolved"]
    assert p["closed_requirement_count"] == p["closed_dependency_count"] == 0
    assert all(not p[key] for key in binding.FLAGS)
    assert binding.verify(value, value["sha256"], *ready, authorized=True) == value
    assert git(ready[0], "status", "--porcelain") == ""


def test_unclassified_stack_pr_exact_provider_metadata_does_not_restore_native_scope(prepared):
    p = capture(inputs(prepared, second_number=170, extra_frozen=True))["payload"]
    row = p["stack_provider_rows"][1]
    assert row["native_scope_state"] == "not_declared"
    assert row["provider_role"] == "unclassified_open"
    assert row["provider_frozen_metadata_state"] == "exact_frozen_metadata_observed"
    assert p["stack_scope_observation_blockers"] == ["stack_pr_not_declared:170"]
    assert p["unclassified_open_pr_numbers"] == [170]
    assert "unclassified_open_pr:170" in p["provider_metadata_blockers"]
    assert not p["all_unclassified_prs_approved"]
    assert not row["historical_obligation_resolved"]


def test_frozen_stack_pr_absent_from_both_provider_and_native_scope_remains_visible(prepared):
    p = capture(inputs(prepared, second_number=170))["payload"]
    row = p["stack_provider_rows"][1]
    assert row["native_scope_state"] == "not_declared"
    assert row["provider_role"] == "not_observed"
    assert row["provider_frozen_metadata_state"] == "not_observed"
    assert row["provider_detail"] is None
    assert row["changed_frozen_fields_if_detail_available"] is None
    assert p["stack_scope_observation_blockers"] == ["stack_pr_not_declared:170"]
    assert p["current_native_observation_complete"]
    assert p["provider_metadata_blockers"] == []
    assert not p["stack_dependency_closure_authorized"]


def test_provider_head_drift_remains_separate_from_frozen_native_scope(prepared):
    def moved(export):
        row = next(item for item in export["details"] if item["number"] == 1)
        update_all(export, 1, head=dict(row["head"], sha="9"*40))
    p = capture(inputs(prepared, edit=moved))["payload"]
    row = p["stack_provider_rows"][0]
    assert row["native_scope_state"] == "exact_declared_boundary"
    assert row["provider_frozen_metadata_state"] == "frozen_metadata_differs"
    assert row["changed_frozen_fields_if_detail_available"] == ["head_sha"]
    assert row["provider_detail"]["head"]["sha"] == "9"*40
    assert row["frozen_boundary"]["head_sha"] != "9"*40
    assert p["current_native_observation_complete"]
    assert not p["declared_scope_metadata_matches_observed_export"]
    assert any("frozen_field_changed:head_commit" in x for x in p["provider_metadata_blockers"])


def test_missing_detail_distinct_from_absent_scope(prepared):
    def missing(export):
        export["details"] = [row for row in export["details"] if row["number"] != 1]
    p = capture(inputs(prepared, edit=missing))["payload"]
    row = p["stack_provider_rows"][0]
    assert row["provider_role"] == "declared_dependency"
    assert row["provider_frozen_metadata_state"] == "incomplete_or_inconsistent_metadata"
    assert row["provider_metadata_available"] == {"before": True, "after": True, "detail": False}
    assert row["changed_frozen_fields_if_detail_available"] is None
    assert p["provider_metadata_blockers"]


@pytest.mark.parametrize("kind", ["authority", "plan_pin", "binding_plan_pin", "binding_report_pin",
                                  "provider_plan_pin", "provider_report_pin", "export_pin"])
def test_invalid_commitments_refused_before_native_replay(ready, monkeypatch, kind):
    args = list(ready)
    allowed = True
    if kind == "authority":
        allowed = 1
    elif kind == "plan_pin":
        args[2] = "f"*64
    else:
        p = dict(args[1]["payload"])
        field = {"binding_plan_pin": "binding_plan_sha256", "binding_report_pin": "binding_report_sha256",
                 "provider_plan_pin": "provider_plan_sha256", "provider_report_pin": "provider_report_sha256",
                 "export_pin": "provider_export_sha256"}[kind]
        p[field] = "f"*64
        args[1] = binding.freeze(*(p[key] for key in binding.PIN_FIELDS))
        args[2] = args[1]["sha256"]
    monkeypatch.setattr(native, "verify", lambda *a, **k: pytest.fail("invalid inputs reached native replay"))
    with pytest.raises(gate.GateError):
        binding.capture(*args, authorized=allowed)


def test_resealed_provider_report_is_not_replayed_native_evidence(ready, monkeypatch):
    args = list(ready)
    p = copy.deepcopy(args[9]["payload"])
    p["blockers"] = ["forged"]
    args[9] = gate.seal(provider.REPORT, p)
    pins = dict(args[1]["payload"], provider_report_sha256=args[9]["sha256"])
    args[1] = binding.freeze(*(pins[key] for key in binding.PIN_FIELDS))
    args[2] = args[1]["sha256"]
    monkeypatch.setattr(native, "verify", lambda *a, **k: pytest.fail("forged provider reached native replay"))
    with pytest.raises(gate.GateError, match="does not reproduce"):
        capture(args)


def test_resealed_binding_cannot_hide_source_or_provider_obligation(ready):
    value = capture(ready)
    p = copy.deepcopy(value["payload"])
    p["stack_provider_rows"][0]["historical_obligation_resolved"] = True
    bad = gate.seal(binding.REPORT, p)
    with pytest.raises(gate.GateError, match="does not reproduce"):
        binding.verify(bad, bad["sha256"], *ready, authorized=True)


def test_cli_freeze_exclusive_output_and_independent_pins(tmp_path, capsys):
    pins = [str(n)*64 for n in range(1, 6)]
    expected = binding.freeze(*pins)
    out = tmp_path / "plan.json"
    flags = ["freeze", "--output", str(out)]
    for name, value in zip(binding.PIN_FIELDS, pins):
        flags.extend(("--" + name.replace("_", "-"), value))
    assert binding.main(flags) == 2
    assert not out.exists()
    assert binding.main([*flags, "--confirm-private-custody"]) == 0
    assert capsys.readouterr().out.strip() == expected["sha256"]
    assert gate.read_json(out) == expected
    assert binding.main([*flags, "--confirm-private-custody"]) == 2
