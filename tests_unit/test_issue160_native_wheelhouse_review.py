"""Original approved wheelhouse and native historical receipt replay, no installation."""
import copy
import hashlib
import shutil

import pytest

from tools import issue160_ci_evidence as ci
from tools import issue160_citation_ci_evidence as citation
from tools import issue160_combined_candidate_evidence as combined
from tools import issue160_integration_gate as gate
from tools import issue160_native_wheelhouse_review as review
from tools import issue160_payload_receipts as receipts
from tools import issue160_private_combined_replay as bundle
from tools import issue160_release_evidence as release
from tools import offline_release
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_ci_evidence import archive, receipt_members
from tests_unit.test_issue160_private_combined_replay import members


def _artifact(artifacts, identity, getter):
    return getter(artifacts, identity)


def _replace(artifacts, identity, getter, raw):
    row = _artifact(artifacts, identity, getter)
    item = next(item for item in artifacts["artifacts"] if item["id"] == row["artifact_id"])
    item["digest"] = "sha256:" + hashlib.sha256(raw).hexdigest()


def approved_profiles(value, tmp_path):
    """Build real independently pinned fixture manifests from the actual synthetic wheels."""
    root = value[0]
    scratch = root.parent
    identity = value[1]["payload"]["identity"]
    directories, ids = {}, {}
    for profile in review.PROFILES:
        directory = tmp_path / ("approved-" + profile)
        directory.mkdir()
        shutil.copyfile(scratch / "clinical_ai_eval-0.22.1-py3-none-any.whl",
                        directory / "clinical_ai_eval-0.22.1-py3-none-any.whl")
        for path in sorted((scratch / profile).glob("*.whl")):
            shutil.copyfile(path, directory / path.name)
        result = offline_release.prepare(directory, "0.22.1", identity["checkout_sha"])
        ids[profile] = result["release_id"]
        directories[profile] = directory
    assert ids["core"] != ids["signing"]
    return directories, ids


def rebind_prepared(value, ids):
    """Associate synthetic receipt claims with actual fixture manifest commitments.

    The native fixture originally used fixed fake release IDs. Re-sealing
    the synthetic receipts here is only test construction; no actual
    runner artifact or real historical evidence is being replaced.
    """
    args = list(value)
    identity = args[1]["payload"]["identity"]
    plan = copy.deepcopy(args[7])
    plan.update(core_release_id=ids["core"], signing_release_id=ids["signing"])
    args[7], args[8] = plan, citation.pin_plan(plan)
    artifacts = copy.deepcopy(args[12])
    installed, citation_raw, payload_raw = args[13:16]
    old = ci._artifact(artifacts, identity)
    docs, native_receipts = ci._read_archive(installed, old["archive_sha256"])
    old_report = reseal(docs["report.json"], lambda p: p.update(release_id=ids["signing"]))
    installed = archive([("manifest.json", ci.make_manifest(identity, old_report, native_receipts)),
                         ("report.json", old_report), *receipt_members(native_receipts)])
    _replace(artifacts, identity, ci._artifact, installed)
    current = citation._artifact(artifacts, identity)
    docs = citation._archive(citation_raw, current["archive_sha256"])
    current_report = reseal(docs["report.json"], lambda p: p.update(release_id=ids["core"]))
    citation_raw = archive([("manifest.json", citation.make_manifest(identity, current_report)),
                            ("report.json", current_report)])
    _replace(artifacts, identity, citation._artifact, citation_raw)
    current = release.artifact_metadata(artifacts, identity)
    docs = receipts.read_archive(payload_raw, current["archive_sha256"])
    for name in sorted(docs):
        profile = name.split("-", 1)[0]
        changes = {"release_id": ids[profile]}
        if name.endswith("-dependencies.json"):
            changes["target"] = offline_release.target()
        docs[name] = reseal(docs[name], lambda p: p.update(changes))
    payload_raw = archive(docs.items())
    _replace(artifacts, identity, release.artifact_metadata, payload_raw)
    args[12:16] = [artifacts, installed, citation_raw, payload_raw]
    args[1] = combined.freeze(*args[3:9], *args[9])
    args[2] = args[1]["sha256"]
    return args


def package(value):
    data, pins = members(value)
    manifest, raw = bundle.build(data, pins, authorized=True)
    return manifest["sha256"], bundle._sha(raw), raw


def inputs(prepared, tmp_path, *, omit_payload=False):
    directories, ids = approved_profiles(prepared, tmp_path)
    current = rebind_prepared(prepared, ids)
    if omit_payload:
        current[15] = None
    mp, pp, raw = package(current)
    plan = review.freeze(mp, pp, ids)
    return prepared[0], directories, plan, plan["sha256"], raw


@pytest.fixture
def ready(prepared, tmp_path):
    return inputs(prepared, tmp_path)


def capture(args):
    return review.capture(*args, authorized=True)


def test_native_wheelhouse_only_replay_exact_source_and_original_receipts(ready):
    value = capture(ready)
    p = value["payload"]
    assert p["native_package_replayed"] and p["approved_wheelhouse_bytes_replayed"]
    assert p["local_source_and_wheel_observations_recomputed"]
    assert p["historical_receipt_count"] == p["comparison_count"] == p["exact_historical_comparison_count"] == 4
    assert p["missing_historical_comparison_count"] == 0
    assert p["wheelhouse_review_blockers"] == []
    assert p["native_observation_blockers"] == []
    assert p["all_selected_source_wheel_observations_exact"]
    assert p["installed_runtime_replay_required_separately"]
    assert all(row["historical_installed_observation_available"] for row in p["comparisons"])
    assert all(row["exact_historical_source_wheel_match"] and row["row_delta"]["all_rows_exact"]
               for row in p["comparisons"])
    assert all(row["installed_application_matches"] is None and row["installed_dependency_matches"] is None
               for row in p["profile_summaries"])
    assert set(p["local_payload_blockers_including_expected_installed_absence"]) == {
        profile + ":" + kind + ":not_established" for profile in review.PROFILES
        for kind in ("installed_application_matches", "installed_dependency_matches")}
    assert all(not p[key] for key in review.FLAGS)
    assert p["closed_requirement_count"] == 0
    assert review.verify(value, value["sha256"], *ready, authorized=True) == value
    assert git(ready[0], "status", "--porcelain") == ""


def test_missing_historical_payload_does_not_invalidate_local_byte_observation(prepared, tmp_path):
    p = capture(inputs(prepared, tmp_path, omit_payload=True))["payload"]
    assert p["approved_wheelhouse_bytes_replayed"]
    assert p["historical_receipt_count"] == p["exact_historical_comparison_count"] == 0
    assert p["missing_historical_comparison_count"] == 4
    assert not p["all_selected_source_wheel_observations_exact"]
    assert p["wheelhouse_review_blockers"] == sorted(
        "historical_receipt_unavailable:" + profile + ":" + kind
        for profile in review.PROFILES for kind in ("application", "dependencies"))
    assert all(row["row_delta"] is None and row["exact_historical_source_wheel_match"] is None
               for row in p["comparisons"])
    assert "release:payload_comparison_archive_not_supplied" in p["native_observation_blockers"]


def test_changed_approved_wheel_refused_not_counted_as_local_reproduction(ready):
    root, directories, *_ = ready
    path = next(directories["core"].glob("*.whl"))
    path.write_bytes(path.read_bytes() + b"tampered")
    with pytest.raises(offline_release.ReleaseError):
        capture(ready)


@pytest.mark.parametrize("kind", ["wrong_package_pin", "wrong_manifest_pin", "wrong_release_pin",
                                  "wrong_plan_pin", "authority", "overlapping_roots"])
def test_invalid_preflight_refused_before_wheelhouse_read(ready, monkeypatch, kind):
    args = list(ready)
    allowed = True
    p = copy.deepcopy(args[2]["payload"])
    if kind == "wrong_package_pin":
        p["native_package_sha256"] = "f"*64
    elif kind == "wrong_manifest_pin":
        p["native_manifest_sha256"] = "f"*64
    elif kind == "wrong_release_pin":
        p["independently_supplied_release_ids"]["core"] = "f"*64
    elif kind == "authority":
        allowed = 1
    elif kind == "overlapping_roots":
        args[1] = dict(args[1], signing=args[1]["core"])
    args[2] = review.freeze(p["native_manifest_sha256"], p["native_package_sha256"],
                           p["independently_supplied_release_ids"])
    args[3] = "f"*64 if kind == "wrong_plan_pin" else args[2]["sha256"]
    monkeypatch.setattr(offline_release, "verify", lambda *a: pytest.fail("invalid inputs accessed wheelhouse"))
    with pytest.raises(gate.GateError):
        review.capture(*args, authorized=allowed)


def test_exact_delta_distinguishes_changed_missing_and_added_rows():
    before = [{"path": "exact", "data": 1}, {"path": "changed", "data": 1},
              {"path": "removed", "data": 3}]
    after = [{"path": "exact", "data": 1}, {"path": "changed", "data": 2},
             {"path": "added", "data": 4}]
    d = review._delta(before, after, "path", 4)
    assert d["historical_row_count"] == d["local_row_count"] == 3
    assert d["union_row_count"] == 4
    assert d["state_counts"] == {"exact": 1, "changed": 1, "local_only": 1, "historical_only": 1}
    rows = {r["path"]: r for r in d["nonmatching_rows"]}
    assert rows["added"]["historical_row_sha256"] is None
    assert rows["removed"]["local_row_sha256"] is None
    assert rows["changed"]["changed_fields_if_retained"] == ["data"]
    assert not d["all_rows_exact"]
    with pytest.raises(gate.GateError):
        review._delta(before, after, "path", 3)
    with pytest.raises(gate.GateError):
        review._delta(before + [before[0]], after, "path", 5)


def test_resealed_report_does_not_replace_original_wheelhouse_replay(ready):
    value = capture(ready)
    p = copy.deepcopy(value["payload"])
    p["historical_installed_bytes_reproduced"] = True
    forged = gate.seal(review.REPORT, p)
    with pytest.raises(gate.GateError, match="does not reproduce"):
        review.verify(forged, forged["sha256"], *ready, authorized=True)


def test_cli_exclusive_private_capture_and_verify(ready, tmp_path, capsys):
    repository, directories, plan, pin, raw = ready
    original = tmp_path / "package.zip"
    original.write_bytes(raw)
    plan_path, report, replay = (tmp_path / name for name in ("review-plan.json", "review.json", "review-replay.json"))
    p = plan["payload"]
    args = ["freeze", "--native-manifest-sha256", p["native_manifest_sha256"],
            "--native-package-sha256", p["native_package_sha256"],
            "--core-release-id", p["independently_supplied_release_ids"]["core"],
            "--signing-release-id", p["independently_supplied_release_ids"]["signing"], "--output", str(plan_path)]
    assert review.main(args) == 2
    assert review.main([*args, "--confirm-private-custody"]) == 0
    assert capsys.readouterr().out.strip() == pin
    flags = ["--repository", str(repository), "--core-wheelhouse", str(directories["core"]),
             "--signing-wheelhouse", str(directories["signing"]), "--package", str(original),
             "--plan", str(plan_path), "--plan-sha256", pin, "--confirm-private-custody"]
    assert review.main(["capture", *flags, "--output", str(report)]) == 0
    rp = capsys.readouterr().out.strip()
    assert review.main(["verify", *flags, "--report", str(report), "--report-sha256", rp,
                        "--output", str(replay)]) == 0
    assert report.read_bytes() == replay.read_bytes()
    assert review.main(["capture", *flags, "--output", str(report)]) == 2
