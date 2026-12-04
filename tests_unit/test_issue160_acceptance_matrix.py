"""Synthetic capability source inventory and retained native evidence join."""
import copy

import pytest

from tools import issue160_acceptance_matrix as matrix
from tools import issue160_capability_gate as capability
from tools import issue160_ci_evidence as ci
from tools import issue160_installed_acceptance as acceptance
from tools import issue160_integration_gate as gate
from tools import issue160_release_evidence as combined
from tests_unit.test_issue160_ci_evidence import bundle
from tests_unit.test_issue160_independent_replay import actual


def row(ident, paths, *, gate_categories=None):
    return {"id": ident, "stage": "H", "requirement": "fixture requirement", "capability": "fixture capability",
            "owner_role_proposed": "Fixture owner", "remaining_gate": "Separate independent acceptance remains required.",
            "gate_categories": gate_categories or ["runtime_acceptance", "clinical_study", "independent_security_review"],
            "artifacts": [{"path": path, "kind": capability._kind(path)} for path in paths]}


def spec():
    return {"schema": capability.SPEC, "issue": 160, "scope_note": "Synthetic selected fixture paths.",
            "requirements": [row("mapped", ["caeval/analysis.py", "tests_unit/test_fixture.py"]),
                             row("unmapped", ["caeval/analysis.py", "tests_unit/test_fixture.py"]),
                             row("missing", ["caeval/missing.py", "tests_unit/test_fixture.py"]),
                             row("non-runtime", ["caeval/analysis.py", "tests_unit/test_fixture.py"], gate_categories=["clinical_study"])]}


def mapping(spec_pin):
    return {"schema": matrix.MAPPING, "capability_spec_sha256": spec_pin,
            "scope_note": "Narrow synthetic observations only.",
            "rows": [{"id": "mapped", "stages": ["native-mcp", "hospital-launch"],
                      "observation_scope": "Synthetic launch and native MCP fixture only."},
                     {"id": "missing", "stages": ["hospital-launch"],
                      "observation_scope": "Synthetic fixture even though source anchors are absent."}]}


def test_mapping_normalization_and_independent_pin():
    s = spec(); pin = capability.pin_spec(s); m = mapping(pin)
    expected = matrix.pin_mapping(m, s, pin)
    reordered = copy.deepcopy(m)
    reordered["rows"].reverse()
    reordered["rows"][-1]["stages"].reverse()
    assert matrix.pin_mapping(reordered, s, pin) == expected
    assert matrix._pinned_mapping(m, expected, s, pin)["rows"][0]["stages"] == ["hospital-launch", "native-mcp"]
    with pytest.raises(ValueError):
        matrix._pinned_mapping(m, "f" * 64, s, pin)


@pytest.mark.parametrize("mutation", ["wrong_spec", "duplicate_row", "unknown_row", "unknown_stage", "duplicate_stage",
                                       "empty_stages", "non_runtime", "empty_scope", "extra_field", "wrong_schema"])
def test_mapping_malformed(mutation):
    s = spec(); pin = capability.pin_spec(s); m = mapping(pin)
    if mutation == "wrong_spec": m["capability_spec_sha256"] = "f" * 64
    elif mutation == "duplicate_row": m["rows"].append(copy.deepcopy(m["rows"][0]))
    elif mutation == "unknown_row": m["rows"][0]["id"] = "not-a-row"
    elif mutation == "unknown_stage": m["rows"][0]["stages"] = ["not-a-stage"]
    elif mutation == "duplicate_stage": m["rows"][0]["stages"] *= 2
    elif mutation == "empty_stages": m["rows"][0]["stages"] = []
    elif mutation == "non_runtime": m["rows"][0]["id"] = "non-runtime"
    elif mutation == "empty_scope": m["rows"][0]["observation_scope"] = ""
    elif mutation == "extra_field": m["rows"][0]["clinical_validation"] = True
    else: m["schema"] = "wrong"
    with pytest.raises(ValueError): matrix.pin_mapping(m, s, pin)


def test_absent_native_stages_are_explicit():
    rows = matrix.stage_observations(None)
    assert [r["stage"] for r in rows] == list(acceptance.STAGES)
    assert all(r["observation"] == "not_observed" and r["receipt_sha256"] is None for r in rows)


@pytest.mark.parametrize("failed", [False, True])
def test_native_stage_observation_reuses_revalidated_receipts(failed):
    result = ci.assess(*bundle(failed=failed))["payload"]["installed"]
    rows = matrix.stage_observations(result)
    assert sum(r["observation"] == "receipt_revalidated" for r in rows) == len(acceptance.STAGES) - int(failed)
    assert rows[-1]["observation"] == ("stage_adverse" if failed else "receipt_revalidated")


@pytest.mark.parametrize("mutation", ["omission", "reorder", "duplicate", "wrong_hash", "missing_receipt", "false_summary",
                                       "unknown_state", "adverse_with_receipt"])
def test_inconsistent_stage_roster_refused(mutation):
    data = ci.assess(*bundle())["payload"]["installed"]
    if mutation == "omission": data["stages"].pop()
    elif mutation == "reorder": data["stages"].reverse()
    elif mutation == "duplicate": data["native_receipts_revalidated"][1] = data["native_receipts_revalidated"][0]
    elif mutation == "wrong_hash": data["stages"][0]["receipt_sha256"] = "f" * 64
    elif mutation == "missing_receipt": data["native_receipts_revalidated"].pop()
    elif mutation == "false_summary": data["all_synthetic_stages_passed"] = False
    elif mutation == "unknown_state": data["stages"][0]["state"] = "not-a-state"
    else: data["stages"][0]["state"] = "timeout"
    with pytest.raises(ValueError): matrix.stage_observations(data)


def native_args(actual):
    s = spec(); pin = capability.pin_spec(s); m = mapping(pin)
    repo = actual["repo"]
    snap = capability.capture(repo, actual["identity"]["checkout_sha"], s, pin)
    historical, hist_pin = actual["args"][2:4]
    return (repo, s, pin, snap, snap["sha256"], m, matrix.pin_mapping(m, s, pin), historical, hist_pin, *actual["args"][4:])


def test_complete_native_join_preserves_all_gates(actual):
    args = native_args(actual)
    report = matrix.capture(*args)
    p = report["payload"]
    rows = {r["id"]: r for r in p["requirements"]}
    assert rows["mapped"]["synthetic_observation_state"] == "mapped_synthetic_receipts_observed"
    assert rows["unmapped"]["synthetic_observation_state"] == "no_synthetic_stage_mapping"
    assert rows["missing"]["synthetic_observation_state"] == "source_anchors_unavailable"
    assert rows["missing"]["mapped_stage_observations"][0]["observation"] == "receipt_revalidated"
    assert p["release_level_evidence_observed"] is True
    assert all(p[k] is False for k in matrix.FLAGS)
    assert all(r["runtime_acceptance_established"] is False and r["clinical_validation"] is False for r in rows.values())
    assert all(g["state"] == "not_qualified_by_this_view" for r in rows.values() for g in r["open_gates"])
    assert matrix.verify(report, report["sha256"], *args) == report


def test_stale_source_snapshot_rejected(actual):
    args = list(native_args(actual))
    source = capability.capture(actual["repo"], actual["identity"]["head_sha"], args[1], args[2])
    args[3:5] = [source, source["sha256"]]
    with pytest.raises(ValueError): matrix.capture(*args)


def test_missing_original_archive_cannot_close_mapped_stage(actual):
    args = list(native_args(actual))
    args[-2] = None
    old = combined.assess(*args[9:])
    args[7:9] = [old, old["sha256"]]
    p = matrix.capture(*args)["payload"]
    row = next(r for r in p["requirements"] if r["id"] == "mapped")
    assert row["synthetic_observation_state"] == "mapped_stage_receipts_incomplete"
    assert not p["release_level_evidence_observed"]
    assert p["native_stage_counts"]["not_observed"] == len(acceptance.STAGES)


def test_resealed_matrix_cannot_promote_authority(actual):
    args = native_args(actual)
    report = matrix.capture(*args)
    forged = gate.seal(matrix.REPORT, dict(report["payload"], clinical_validation=True))
    with pytest.raises(ValueError): matrix.verify(forged, forged["sha256"], *args)


def test_valid_empty_mapping_does_not_infer_synthetic_coverage(actual):
    args = list(native_args(actual))
    args[5] = dict(args[5], rows=[])
    args[6] = matrix.pin_mapping(args[5], args[1], args[2])
    p = matrix.capture(*args)["payload"]
    assert p["row_observation_counts"]["mapped_synthetic_receipts_observed"] == 0
    assert p["row_count"] == 4
