"""End-to-end acceptance using deliberately synthetic fixtures only."""
import copy
import json
from fractions import Fraction

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_advanced_rehearsal as rehearsal
from caeval import oversight_advanced_rehearsal_cli as cli


def config(preset):
    return {"preset": preset, "population": 16, "fixture_seed": "27" * 32}


def frac(value):
    return Fraction(value["numerator"], value["denominator"])


@pytest.mark.parametrize("preset", rehearsal.PRESETS)
def test_complete_synthetic_rehearsal_replays(preset):
    result = rehearsal.run(config(preset))
    assert rehearsal.verify(result, result["sha256"])
    p = result["payload"]
    assert p["synthetic_data_only"] is True
    assert p["software_invariants_satisfied"] is True
    assert p["clinical_validation"] is False
    assert p["deployment_authorized"] is False
    assert not p["joint_coverage_includes_separate_sensitivity_analyses"]
    assert len(p["member_inputs"]) == 3
    assert len(p["family_report"]["payload"]["complete_member_inventory"]) == 3
    assert len(p["separate_sensitivity_analyses"]) == 1
    assert all(c["passed"] for c in p["software_and_statistical_checks"]
               if c["acceptance_requirement"])
    assert result == rehearsal.run(config(preset))


def test_census_latent_truth_matches_all_family_bounds():
    out = rehearsal.run(config("census"))["payload"]
    truths = out["synthetic_latent_reference_labels"]
    rows = out["family_report"]["payload"]["complete_member_inventory"]
    for row in rows:
        labels = truths[row["member_id"]]
        rate = Fraction(sum(x == "event" for x in labels.values()), len(labels))
        assert frac(row["upper_rate"]) == rate
        assert frac(row["known_lower_rate"]) == rate


def test_unresolved_preset_really_contains_incomplete_references():
    out = rehearsal.run(config("unresolved"))["payload"]
    by_member = {r["member_id"]: r["report"]["payload"]
                 for r in out["family_report"]["payload"]["restricted_member_reports"]}
    fixed = by_member["fixed-harm"]["audit"]
    assisted = by_member["assisted-overreferral"]["metrics"]
    snapshots = by_member["sequential-delay"]["look_receipts"]
    assert fixed["unknown"] + assisted["unknown_sampled"] + sum(
        x["payload"]["probability_review"]["unknown"] for x in snapshots) > 0
    assert by_member["fixed-harm"]["deployment_authorized"] is False


def test_shared_blind_spot_is_not_erased_by_discovery_priority():
    out = rehearsal.run(config("shared_blind_spot"))["payload"]
    for definition in out["member_definitions"]:
        plan = definition["plan"]["payload"]
        truth = out["synthetic_latent_reference_labels"][definition["member_id"]]
        assert all(r["priority"] == 0 for r in plan["frame"][:3])
        assert all(truth[r["unit_id"]] == "event" for r in plan["frame"][:3])
        assert len(truth) == len(plan["frame"])


def test_resealed_synthetic_output_cannot_change_assurance_claim():
    result = rehearsal.run(config("ordinary"))
    altered = copy.deepcopy(result["payload"])
    altered["clinical_validation"] = True
    forged = audit._seal(rehearsal.SCHEMA, altered)
    with pytest.raises(audit.AuditError, match="replay"):
        rehearsal.verify(forged, forged["sha256"])
    with pytest.raises(audit.AuditError):
        rehearsal.verify(result, "0" * 64)


@pytest.mark.parametrize("change", [
    {"preset": "clinical"},
    {"population": 1},
    {"population": 121},
    {"population": True},
    {"fixture_seed": "wrong"},
    {"patient_id": "not-allowed"},
])
def test_rehearsal_invalid_configuration_is_rejected(change):
    with pytest.raises(audit.AuditError):
        rehearsal.run(dict(config("ordinary"), **change))


def test_rehearsal_cli_roundtrip_and_exclusive_output(tmp_path):
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps(config("ordinary")), encoding="utf-8")
    bundle = tmp_path / "synthetic.json"
    summary = tmp_path / "summary.json"
    args = ["run", "--config", str(cfg), "--output", str(bundle)]
    assert cli.main(args) == 0
    report = json.loads(bundle.read_text(encoding="utf-8"))
    pinned = ["--rehearsal", str(bundle), "--rehearsal-sha256", report["sha256"]]
    assert cli.main(["verify", *pinned]) == 0
    assert cli.main(["summary", *pinned, "--output", str(summary)]) == 0
    result = json.loads(summary.read_text(encoding="utf-8"))
    assert result["payload"]["synthetic_data_only"]
    assert result["payload"]["rehearsal_sha256"] == report["sha256"]
    assert cli.main(args) == 2
    assert cli.main(["verify", "--rehearsal", str(bundle),
                     "--rehearsal-sha256", "0" * 64]) == 2
