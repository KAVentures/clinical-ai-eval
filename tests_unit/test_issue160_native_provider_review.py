"""Native/provider review uses exact synthetic Git and retained provider observations."""
import copy

import pytest

from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate
from tools import issue160_native_provider_review as review
from tools import issue160_private_combined_replay as bundle
from tools import issue160_provider_roster as provider
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_integration_review_brief import build
from tests_unit.test_issue160_private_combined_replay import members


def inputs(prepared, *, new_open=False, moved_head=False, prior=True):
    data, pins = members(prepared, prior=prior)
    manifest, raw = bundle.build(data, pins, authorized=True)
    metadata = build(prepared, new_open=new_open, moved_head=moved_head)
    return (prepared[0], raw, manifest["sha256"], bundle._sha(raw), *metadata[7:13])


@pytest.fixture
def ready(prepared):
    return inputs(prepared)


def capture(args):
    return review.capture(*args, authorized=True)


def test_native_provider_review_replays_inputs_and_derives_exact_source_packet(ready):
    value = capture(ready)
    p = value["payload"]
    assert p["native_combined_assessment_recomputed"]
    assert p["retained_native_combined_observation_reproduced"]
    assert p["retained_provider_observation_reproduced"]
    assert p["derived_dependency_audit_matches_native_commitment"]
    assert p["derived_source_packet_sha256"] == p["derived_source_packet"]["sha256"]
    assert p["derived_integration_brief_sha256"] == p["derived_integration_brief"]["sha256"]
    assert p["derived_integration_brief"]["payload"]["dependency_review_count"] == 2
    assert p["observed_blockers"] == []
    assert p["no_reported_combined_or_provider_blockers"]
    assert p["closed_requirement_count"] == 0
    assert all(p[key] is False for key in review.FLAGS)
    assert review.verify(value, value["sha256"], *ready, authorized=True) == value
    assert git(ready[0], "status", "--porcelain") == ""


def test_new_unclassified_pr_remains_a_blocker_even_with_native_green(prepared):
    p = capture(inputs(prepared, new_open=True))["payload"]
    assert p["native_combined_assessment_recomputed"]
    assert p["observed_blockers"] == [{"origin": "provider_metadata", "label": "unclassified_open_pr:999"}]
    assert not p["no_reported_combined_or_provider_blockers"]
    assert p["derived_integration_brief"]["payload"]["unclassified_open_pr_numbers"] == [999]


def test_frozen_source_and_current_provider_head_remain_distinct(prepared):
    p = capture(inputs(prepared, moved_head=True))["payload"]
    row = p["derived_integration_brief"]["payload"]["dependency_reviews"][0]
    assert row["candidate_exact_proposal_observed"]
    assert not row["provider_exact_metadata_observed"]
    assert row["frozen_head"] != row["observed_head"]
    assert not p["no_reported_combined_or_provider_blockers"]


def test_missing_native_artifacts_are_not_overridden_by_exact_provider_scope(prepared):
    changed = list(prepared)
    changed[13:] = [None, None, None]
    p = capture(inputs(changed))["payload"]
    assert {row["origin"] for row in p["observed_blockers"]} == {"combined"}
    assert p["derived_integration_brief"]["payload"]["declared_provider_scope_metadata_matches_export"]
    assert not p["no_reported_combined_or_provider_blockers"]


def test_no_retained_observation_no_provider_review(prepared, monkeypatch):
    args = inputs(prepared, prior=False)
    monkeypatch.setattr(bundle, "replay", lambda *a, **k: pytest.fail("unretained candidate replayed"))
    with pytest.raises(ValueError, match="requires retained"):
        capture(args)


def test_private_authorization_before_package_open(ready, monkeypatch):
    monkeypatch.setattr(bundle, "open_package", lambda *a, **k: pytest.fail("unapproved access"))
    with pytest.raises(ValueError, match="authorization"):
        review.capture(*ready)


@pytest.mark.parametrize("position", [2, 3, 5, 7, 9])
def test_bad_independent_pin_precedes_native_replay(ready, monkeypatch, position):
    changed = list(ready)
    changed[position] = "f"*64
    monkeypatch.setattr(bundle, "replay", lambda *a, **k: pytest.fail("bad pin reached native replay"))
    with pytest.raises(ValueError):
        capture(changed)


@pytest.mark.parametrize("edit", [
    lambda p: p.update(plan_sha256="f"*64),
    lambda p: p.update(roster_sha256="f"*64),
    lambda p: p.update(provider_export_sha256="f"*64),
    lambda p: p["identity"].update(run_attempt=999),
    lambda p: p.update(provider_exports_authenticated=True),
])
def test_provider_scope_refused_before_native_git_replay(ready, monkeypatch, edit):
    changed = list(ready)
    changed[6] = reseal(changed[6], edit)
    changed[7] = changed[6]["sha256"]
    monkeypatch.setattr(bundle, "replay", lambda *a, **k: pytest.fail("inconsistent provider scope replayed"))
    with pytest.raises(ValueError):
        capture(changed)


def test_resealed_provider_report_requires_actual_replay(ready, monkeypatch):
    changed = list(ready)
    changed[6] = reseal(changed[6], lambda p: p.update(blockers=["forged"]))
    changed[7] = changed[6]["sha256"]
    monkeypatch.setattr(bundle, "replay", lambda *a, **k: pytest.fail("unreplayed provider report used"))
    with pytest.raises(ValueError, match="does not reproduce"):
        capture(changed)


def test_derived_dependency_audit_must_match_native_commitment(ready, monkeypatch):
    original = audit.capture
    # The canonical combined assessor itself calls audit.capture. Patch
    # only after native replay returns to target the adapter's second,
    # derived audit; never replace the native assessor's input.
    replay = bundle.replay

    def replay_then_tamper(*args, **kwargs):
        result = replay(*args, **kwargs)
        monkeypatch.setattr(audit, "capture",
                            lambda *a: reseal(original(*a), lambda p: p.update(scope_note="changed")))
        return result

    monkeypatch.setattr(bundle, "replay", replay_then_tamper)
    with pytest.raises(ValueError, match="derived dependency audit differs"):
        capture(ready)


def test_resealed_review_cannot_authorize_requirements(ready):
    value = capture(ready)
    forged = reseal(value, lambda p: p.update(requirements_closed=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        review.verify(forged, forged["sha256"], *ready, authorized=True)


def test_cli_native_provider_review_replay_and_output_protection(ready, tmp_path, capsys):
    root, raw, mp, pp, plan, plan_pin, value, value_pin, exported, export_pin = ready
    package = tmp_path / "package.zip"
    package.write_bytes(raw)
    flags = ["--repository", str(root), "--package", str(package),
             "--manifest-sha256", mp, "--package-sha256", pp, "--confirm-private-custody"]
    for key, doc, pin in (("provider-plan", plan, plan_pin), ("provider-observation", value, value_pin),
                          ("provider-export", exported, export_pin)):
        path = tmp_path / (key+".json")
        gate.write_json(path, doc)
        flags += ["--" + key, str(path), "--" + key + "-sha256", pin]
    out = tmp_path / "review.json"
    assert review.main(["capture", *flags, "--output", str(out)]) == 0
    result = gate.read_json(out)
    checked = tmp_path / "verified.json"
    assert review.main(["verify", *flags, "--report", str(out), "--report-sha256", result["sha256"],
                        "--output", str(checked)]) == 0
    assert gate.read_json(checked) == result
    assert review.main(["capture", *flags, "--output", str(out)]) == 2
    assert review.main(["capture", *flags, "--output", str(root / "forbidden.json")]) == 2
    assert str(root) not in capsys.readouterr().out
