"""Native-to-local replay association tests; local payload captures are injected.

The existing independent replay integration suite exercises real synthetic
installed files. Here the exact native private package and real Git graph
are used, with selected local receipt captures replaced by synthetic
receipts, to isolate the new cross-assessment association boundary.
"""
import copy

import pytest

from tools import issue160_independent_replay as independent
from tools import issue160_integration_gate as gate
from tools import issue160_native_local_release_replay as local
from tools import issue160_payload_receipts as receipts
from tools import issue160_private_combined_replay as bundle
from tools import issue160_release_evidence as release
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_private_combined_replay import members


@pytest.fixture
def ready(prepared, tmp_path, monkeypatch):
    data, pins = members(prepared)
    manifest, raw = bundle.build(data, pins, authorized=True)
    profiles = {}
    paths = {}
    for profile in independent.PROFILES:
        profiles[profile] = {}
        for kind in ("bundle", "installed"):
            path = tmp_path / ("review-" + profile + "-" + kind)
            path.mkdir()
            profiles[profile][kind] = path
            paths[path] = profile
    payload = prepared[15]
    documents = receipts.read_archive(payload, bundle._sha(payload))
    calls = []

    def application(repository, wheelhouse, release_id, source, installed):
        profile = paths[wheelhouse]
        calls.append((profile, "application"))
        assert paths[installed] == profile
        value = documents[profile + "-application.json"]
        assert value["payload"]["source_commit"] == source
        assert value["payload"]["release_id"] == release_id
        return copy.deepcopy(value)

    def dependencies(wheelhouse, release_id, installed):
        profile = paths[wheelhouse]
        calls.append((profile, "dependencies"))
        assert paths[installed] == profile
        value = documents[profile + "-dependencies.json"]
        assert value["payload"]["release_id"] == release_id
        return copy.deepcopy(value)

    monkeypatch.setattr(independent.app, "capture", application)
    monkeypatch.setattr(independent.dep, "capture", dependencies)
    return (prepared[0], profiles, raw, manifest["sha256"], bundle._sha(raw)), calls


def capture(args):
    return local.capture(*args, authorized=True, stopped=True)


def test_native_and_local_replay_associates_exact_same_release_and_git_merge(ready):
    args, calls = ready
    value = capture(args)
    p = value["payload"]
    assert calls == [(profile, kind) for profile in independent.PROFILES
                     for kind in ("application", "dependencies")]
    assert p["native_assessment_recomputed"]
    assert p["retained_native_observation_reproduced"]
    assert p["local_selected_payload_comparisons_executed"]
    assert p["no_reported_native_or_local_blockers"]
    assert p["observed_blockers"] == []
    assert p["closed_requirement_count"] == 0
    assert p["independent_review_required"]
    assert all(p[k] is False for k in local.FLAGS)
    native = p["native_combined_observation"]["payload"]
    inspected = p["independent_selected_payload_replay"]["payload"]
    assert p["identity"] == native["identity"] == inspected["identity"]
    assert p["derived_legacy_release_report_sha256"] == native["release_payload"]["report_sha256"]
    assert inspected["comparison"]["all_receipts_exactly_reproduced"]
    assert local.verify(value, value["sha256"], *args, authorized=True, stopped=True) == value
    assert git(args[0], "status", "--porcelain") == ""


@pytest.mark.parametrize("authorized,stopped", [(False, False), (True, False), (False, True)])
def test_private_and_stopped_confirmation_before_local_payload_access(ready, authorized, stopped):
    args, calls = ready
    with pytest.raises(ValueError):
        local.capture(*args, authorized=authorized, stopped=stopped)
    assert calls == []


def test_overlapping_local_roots_refused(ready):
    args, calls = ready
    changed = list(args)
    profiles = copy.deepcopy(args[1])
    profiles["signing"]["installed"] = profiles["core"]["installed"]
    changed[1] = profiles
    with pytest.raises(ValueError, match="nonoverlapping"):
        capture(changed)
    assert calls == []


@pytest.mark.parametrize("position", [3, 4])
def test_bad_manifest_or_package_pin_precedes_local_inspection(ready, position):
    args, calls = ready
    changed = list(args)
    changed[position] = "f"*64
    with pytest.raises(ValueError):
        capture(changed)
    assert calls == []


def test_combined_observation_must_have_been_retained(ready, prepared):
    args, calls = ready
    data, pins = members(prepared, prior=False)
    manifest, raw = bundle.build(data, pins, authorized=True)
    changed = (*args[:2], raw, manifest["sha256"], bundle._sha(raw))
    with pytest.raises(ValueError, match="requires retained"):
        capture(changed)
    assert calls == []


def test_incomplete_citation_evidence_is_not_overridden_by_local_positive_payload(ready, prepared):
    args, _ = ready
    changed = list(prepared)
    changed[14] = None
    data, pins = members(changed)
    manifest, raw = bundle.build(data, pins, authorized=True)
    p = capture((*args[:2], raw, manifest["sha256"], bundle._sha(raw)))["payload"]
    assert p["reported_independent_local_and_historical_observation_complete"]
    assert not p["reported_native_observation_complete"]
    assert not p["no_reported_native_or_local_blockers"]
    assert {"origin": "native_combined", "label": "ci:citation_receipt_archive_not_supplied"} in p["observed_blockers"]


def test_missing_historical_payload_archive_cannot_be_replaced_by_local_receipts(ready, prepared):
    args, _ = ready
    changed = list(prepared)
    changed[15] = None
    data, pins = members(changed)
    manifest, raw = bundle.build(data, pins, authorized=True)
    p = capture((*args[:2], raw, manifest["sha256"], bundle._sha(raw)))["payload"]
    assert not p["no_reported_native_or_local_blockers"]
    assert not p["reported_independent_local_and_historical_observation_complete"]
    rows = p["independent_selected_payload_replay"]["payload"]["comparison"]["receipt_comparisons"]
    assert all(row["state"] == "historical_receipt_missing" for row in rows)


def test_legacy_subassessment_must_match_native_combined_pin(ready, monkeypatch):
    args, calls = ready
    # Change only the derived subassessment after the trusted native
    # package has replayed. A separately green legacy report is not enough.
    original = local._release_inputs

    def inconsistent(members, manifest, native):
        changed = copy.deepcopy(native)
        changed["payload"]["native_combined_observation"] = reseal(
            changed["payload"]["native_combined_observation"],
            lambda p: p["release_payload"].update(report_sha256="f"*64))
        changed["payload"]["native_combined_observation_sha256"] = (
            changed["payload"]["native_combined_observation"]["sha256"])
        changed["payload"]["previous_combined_observation_sha256"] = changed["payload"]["native_combined_observation_sha256"]
        changed = gate.seal(bundle.REPORT, changed["payload"])
        with pytest.raises(ValueError):
            original(members, manifest, changed)
        raise gate.GateError("inconsistent native receipt")

    monkeypatch.setattr(local, "_release_inputs", inconsistent)
    with pytest.raises(ValueError):
        capture(args)
    assert calls == []


@pytest.mark.parametrize("field", ["core_release_id", "signing_release_id"])
def test_local_release_scope_cannot_differ_from_native(ready, monkeypatch, field):
    args, _ = ready
    original = independent.capture

    def forged(*inputs):
        value = original(*inputs)
        profile = field.split("_")[0]
        return reseal(value, lambda p: p["release_ids"].update({profile: "f"*64}))

    monkeypatch.setattr(independent, "capture", forged)
    with pytest.raises(ValueError, match="release scope differs"):
        capture(args)


def test_forged_local_replay_authority_is_refused(ready, monkeypatch):
    args, _ = ready
    original = independent.capture
    monkeypatch.setattr(independent, "capture",
                        lambda *inputs: reseal(original(*inputs), lambda p: p.update(clinical_validation=True)))
    with pytest.raises(ValueError, match="authority differs"):
        capture(args)


def test_resealed_bridge_receipt_cannot_authorize_deployment(ready):
    args, _ = ready
    value = capture(args)
    forged = reseal(value, lambda p: p.update(deployment_authorized=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        local.verify(forged, forged["sha256"], *args, authorized=True, stopped=True)


def test_cli_native_and_local_replay_output_protection(ready, tmp_path, capsys):
    args, _ = ready
    root, profiles, raw, manifest_pin, package_pin = args
    package = tmp_path / "package.zip"
    package.write_bytes(raw)
    flags = ["--repository", str(root), "--package", str(package),
             "--manifest-sha256", manifest_pin, "--package-sha256", package_pin,
             "--confirm-private-custody", "--confirm-stopped-installations"]
    for profile, items in profiles.items():
        for key, path in items.items():
            flags += ["--" + profile + "-" + key, str(path)]
    out = tmp_path / "report.json"
    assert local.main(["capture", *flags, "--output", str(out)]) == 0
    value = gate.read_json(out)
    checked = tmp_path / "checked.json"
    assert local.main(["verify", *flags, "--report", str(out), "--report-sha256", value["sha256"],
                       "--output", str(checked)]) == 0
    assert gate.read_json(checked) == value
    for target in [out, root / "forbidden.json", profiles["core"]["installed"] / "forbidden.json"]:
        assert local.main(["capture", *flags, "--output", str(target)]) == 2
    assert str(root) not in capsys.readouterr().out
