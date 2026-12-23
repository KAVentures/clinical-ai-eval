"""Fresh wheelhouse custody and historical selected payload regressions.

Fixtures write real wheel and stopped-install bytes, never execute a
synthetic candidate interpreter or contact an external service.
"""
import copy
import hashlib
import os
from pathlib import Path
import sys
import zipfile

import pytest

from tools import issue160_ci_evidence as ci
from tools import issue160_dependency_payload as dep
from tools import issue160_fresh_release_rehearsal as review
from tools import issue160_integration_gate as gate
from tools import issue160_payload_receipts as receipts
from tools import issue160_release_evidence as release
from tools import issue160_wheelhouse_custody as custody
from tools import offline_release
from tests_unit.test_issue160_citation_traceability import graph
from tests_unit.test_issue160_combined_candidate_evidence import prepared
from tests_unit.test_issue160_native_wheelhouse_review import approved_profiles, rebind_prepared
from tests_unit.test_issue160_install_record_audit import record_entry, dump, put

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX stopped venv layout")


def stopped_install(bundle, rid, destination):
    """Populate only the approved synthetic wheel files and a pip-like ledger."""
    manifest = offline_release.verify(bundle, rid)
    root = destination / "venv"
    site = root / ("lib/python%d.%d/site-packages" % sys.version_info[:2])
    site.mkdir(parents=True)
    bindir = root / "bin"
    bindir.mkdir()
    (bindir / "python").symlink_to(sys.executable)
    for filename, record in manifest["wheels"].items():
        dist = dep.inspect_distribution(bundle / filename, record)
        ledger = []
        with zipfile.ZipFile(bundle / filename) as archive:
            for row in dist["files"]:
                if row["state"] == "installer_rewrites_record":
                    continue
                assert row["installed_path"] is not None
                raw = archive.read(row["wheel_path"])
                put(site / row["installed_path"], raw)
                ledger.append(record_entry(row["installed_path"], raw))
        if dist["distribution"] == "clinical-ai-eval":
            raw = b"#!/fixture/python\n# generated, not executed\n"
            put(bindir / "example", raw)
            ledger.append(record_entry("../" * len(site.relative_to(root).parts) + "bin/example", raw))
        name = dist["dist_info"] + "/RECORD"
        ledger.append(record_entry(name, None))
        put(site / name, dump(ledger))
    return destination


def historical_spec(value):
    plan = value[7]["ci_plan"]
    identity = plan["identity"]
    artifacts, raw = value[12], value[15]
    meta = release.artifact_metadata(artifacts, identity)
    spec = {"schema": review.SPEC, "ci_plan": plan, "ci_plan_sha256": ci.pin_plan(plan),
            "historical_artifact_id": meta["artifact_id"], "historical_archive_sha256": meta["archive_sha256"],
            "checkout_complete_tree_sha256": gate._tree_digest(gate.Git(value[0]).tree(identity["checkout_sha"]))}
    return spec, artifacts, raw


@pytest.fixture
def ready(prepared, tmp_path):
    original, ids = approved_profiles(prepared, tmp_path)
    historical = rebind_prepared(prepared, ids)
    spec, artifacts, raw = historical_spec(historical)
    profiles, pins = {}, {}
    for profile in review.PROFILES:
        rid = ids[profile]
        archive = tmp_path / (profile + ".zip")
        packed = custody.pack(original[profile], rid, archive)
        pin = packed["payload"]["archive_sha256"]
        restored = tmp_path / (profile + "-restored")
        assert custody.inspect(archive, pin, rid, restored) == packed
        a = stopped_install(original[profile], rid, tmp_path / (profile + "-install-a"))
        b = stopped_install(restored, rid, tmp_path / (profile + "-install-b"))
        profiles[profile] = dict(zip((*review.ROOTS, "archive"), (original[profile], restored, a, b, archive)))
        pins[profile] = {"release_id": rid, "archive_sha256": pin, "custody_report_sha256": packed["sha256"]}
    plan = review.freeze(spec, gate.digest(spec), pins)
    return prepared[0], profiles, plan, plan["sha256"], artifacts, raw


def capture(args):
    return review.capture(*args, authorized=True, stopped=True)


def test_native_fresh_roundtrip_and_historical_projections(ready):
    value = capture(ready)
    p = value["payload"]
    assert p["fresh_selected_custody_roundtrip_consistent"]
    assert p["fresh_rehearsal_blockers"] == []
    assert p["historical_payload_blockers"] == []
    assert p["fresh_custody_bytes_reobserved"] and p["fresh_selected_installed_bytes_reobserved"]
    assert p["historical_selected_projection_comparison_count"] == 4
    for row in p["fresh_profiles"].values():
        assert row["fresh_manifest_and_wheel_bytes_match"]
        assert row["fresh_selected_record_consistency"]
        assert row["fresh_selected_roundtrip_matches"]
        assert row["original_ownership"]["record_row_count"] > 0
    assert all(not p[key] for key in review.FLAGS)
    assert p["closed_requirement_count"] == 0
    assert review.verify(value, value["sha256"], *ready, authorized=True, stopped=True) == value
    assert str(ready[0]) not in gate.canonical(value).decode()


@pytest.mark.parametrize("kind", ["application", "dependencies"])
def test_cross_build_comparison_excludes_only_release_id(ready, kind):
    spec = ready[2]["payload"]["spec"]
    docs, ids, _ = review._historical(spec, ready[4], ready[5])
    old = docs["core-" + kind + ".json"]
    new_id = "f"*64
    new = gate.seal(old["schema"], dict(old["payload"], release_id=new_id))
    row = review.compare_builds(kind, old, new, spec["ci_plan"]["identity"]["checkout_sha"], ids["core"], new_id)
    assert not row["historical_release_claim_equals_fresh_id"]
    assert row["selected_projection_agrees_excluding_release_id"]
    assert row["changed_selected_projection_fields"] == []
    assert row["historical_selected_projection_sha256"] == row["fresh_selected_projection_sha256"]


def test_distribution_change_keeps_versions_and_hashes():
    a = {"distribution": "alpha", "version": "1", "wheel_sha256": "a"*64, "files": [1]}
    b = {"distribution": "beta", "version": "2", "wheel_sha256": "b"*64, "files": [2]}
    c = dict(a, wheel_sha256="c"*64)
    d = {"distribution": "gamma", "version": "3", "wheel_sha256": "d"*64, "files": [3]}
    rows = review._distribution_delta([a, b], [c, d])
    assert [row["state"] for row in rows] == ["changed", "removed", "added"]
    assert rows[0]["historical_wheel_sha256"] == "a"*64
    assert rows[0]["fresh_wheel_sha256"] == "c"*64
    assert rows[1]["fresh_version"] is None and rows[2]["historical_version"] is None
    with pytest.raises(gate.GateError, match="duplicate distribution"):
        review._distribution_delta([a, a], [b])


@pytest.mark.parametrize("kind", ["archive", "artifact", "tree", "plan_pin", "release_pin", "custody_pin", "overlap"])
def test_invalid_historical_or_fresh_commitments_refused(ready, kind):
    args = list(ready)
    p = copy.deepcopy(args[2]["payload"])
    if kind == "archive":
        args[-1] += b"tampered"
    elif kind == "artifact":
        args[-2] = copy.deepcopy(args[-2])
        row = next(r for r in args[-2]["artifacts"] if r["id"] == p["spec"]["historical_artifact_id"])
        row["id"] += 1
    elif kind == "tree":
        p["spec"]["checkout_complete_tree_sha256"] = "f"*64
        p["spec_sha256"] = gate.digest(p["spec"])
    elif kind == "release_pin":
        p["fresh_profiles"]["core"]["release_id"] = "f"*64
    elif kind == "custody_pin":
        p["fresh_profiles"]["core"]["custody_report_sha256"] = "f"*64
    elif kind == "overlap":
        args[1] = copy.deepcopy(args[1])
        args[1]["signing"]["restored_installed"] = args[1]["core"]["restored_installed"]
    args[2] = review.freeze(p["spec"], p["spec_sha256"], p["fresh_profiles"])
    args[3] = "f"*64 if kind == "plan_pin" else args[2]["sha256"]
    with pytest.raises(ValueError):
        capture(args)


def test_restored_bytes_mismatch_and_record_adverse_observation(ready):
    path = ready[1]["core"]["restored_installed"] / "venv/bin/example"
    path.write_bytes(b"changed generated launcher")
    p = capture(ready)["payload"]
    assert not p["fresh_selected_custody_roundtrip_consistent"]
    assert p["fresh_profiles"]["core"]["fresh_selected_roundtrip_matches"]
    assert "selected_record_consistency_not_established:core" in p["fresh_rehearsal_blockers"]


def test_fresh_bundle_byte_tamper_refused(ready):
    path = next(ready[1]["core"]["restored_bundle"].glob("*.whl"))
    path.write_bytes(path.read_bytes() + b"changed")
    with pytest.raises(offline_release.ReleaseError):
        capture(ready)


def test_resealed_report_does_not_authorize_historical_release(ready):
    result = capture(ready)
    forged = gate.seal(review.REPORT, dict(result["payload"], historical_release_ids_independently_approved=True))
    with pytest.raises(gate.GateError, match="does not reproduce"):
        review.verify(forged, forged["sha256"], *ready, authorized=True, stopped=True)


def test_requires_explicit_private_stopped_review(ready):
    with pytest.raises(gate.GateError, match="stopped"):
        review.capture(*ready, authorized=True, stopped=False)


def test_cli_exclusive_and_exact_replay(ready, tmp_path, capsys):
    root, profiles, plan, pin, artifacts, raw = ready
    p = plan["payload"]
    names = {}
    for name, value in (("spec", p["spec"]), ("fresh-pins", p["fresh_profiles"]),
                        ("profiles", {k: {key: str(path) for key, path in row.items()} for k,row in profiles.items()}),
                        ("artifact-metadata", artifacts)):
        path = tmp_path / (name + ".json")
        gate.write_json(path, value)
        names[name] = str(path)
    original = tmp_path / "historical.zip"
    original.write_bytes(raw)
    frozen, report, replay = (tmp_path / name for name in ("plan.json", "report.json", "replay.json"))
    assert review.main(["freeze", "--spec", names["spec"], "--spec-sha256", p["spec_sha256"],
                        "--fresh-pins", names["fresh-pins"], "--confirm-private-custody",
                        "--output", str(frozen)]) == 0
    assert capsys.readouterr().out.strip() == pin
    flags = ["--plan", str(frozen), "--plan-sha256", pin, "--repository", str(root),
             "--profiles", names["profiles"], "--artifact-metadata", names["artifact-metadata"],
             "--historical-archive", str(original), "--confirm-private-custody",
             "--confirm-stopped-disposable-installations"]
    assert review.main(["capture", *flags, "--output", str(report)]) == 0
    rp = capsys.readouterr().out.strip()
    assert review.main(["verify", *flags, "--report", str(report), "--report-sha256", rp,
                        "--output", str(replay)]) == 0
    assert report.read_bytes() == replay.read_bytes()
    assert review.main(["capture", *flags, "--output", str(report)]) == 2
