"""Controlled application archive comparisons with actual Git and wheel bytes."""
import copy
import hashlib
import shutil
import zipfile

import pytest

from tools import issue160_controlled_application_build as build
from tools import issue160_integration_gate as gate
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_combined_candidate_evidence import prepared
from tests_unit.test_issue160_fresh_release_rehearsal import historical_spec
from tests_unit.test_issue160_release_payload import DIST, wheel


def environment(epoch):
    return {"schema": build.ENVIRONMENT, "python_version": "3.12.16", "implementation": "cpython",
            "platform": "linux-x86_64", "soabi": "cpython-312-x86_64-linux-gnu",
            "variables": {"SOURCE_DATE_EPOCH": str(epoch), "PYTHONHASHSEED": "0", "TZ": "UTC",
                          "LC_ALL": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"},
            "distributions": [{"name": name, "version": "1.0"}
                              for name in ("build", "pip", "setuptools", "wheel")]}


def pin(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def ready(prepared, tmp_path):
    root = prepared[0]
    spec, _, _ = historical_spec(prepared)
    identity = spec["ci_plan"]["identity"]
    epoch = int(git(root, "show", "-s", "--format=%ct", identity["checkout_sha"]))
    env = environment(epoch)
    plan = build.freeze(spec, gate.digest(spec), env, gate.digest(env), epoch)
    original = root.parent / "clinical_ai_eval-0.22.1-py3-none-any.whl"
    a, b = tmp_path / "first", tmp_path / "second"
    a.mkdir()
    b.mkdir()
    left, right = a / original.name, b / original.name
    shutil.copyfile(original, left)
    shutil.copyfile(original, right)
    return root, plan, plan["sha256"], left, pin(left), right, pin(right), env, copy.deepcopy(env)


def capture(args):
    return build.capture(*args, authorized=True)


def test_exact_outer_and_logical_comparison(ready):
    value = capture(ready)
    p = value["payload"]
    assert p["selected_same_toolchain_archive_reproduction_observed"]
    c = p["comparison"]
    assert c["state"] == "exact_archive_bytes"
    assert c["outer_archive_bytes_exact"] and c["logical_member_bytes_exact"] and c["selected_zip_metadata_exact"]
    assert c["member_state_counts"]["exact"] == p["first"]["logical_member_count"]
    assert all(not c["member_state_counts"][state] for state in ("added", "removed", "changed"))
    assert p["first"] == p["second"]
    assert p["observed_build_distribution_count"] == 4
    assert all(not p[key] for key in build.FLAGS)
    assert p["closed_requirement_count"] == 0
    assert build.verify(value, value["sha256"], *ready, authorized=True) == value


def rewrite_metadata(path, *, reverse=False):
    with zipfile.ZipFile(path) as archive:
        rows = [(info.filename, archive.read(info)) for info in archive.infolist()]
    if reverse:
        rows.reverse()
    with zipfile.ZipFile(path, "w") as archive:
        for name, raw in rows:
            info = zipfile.ZipInfo(name, (2001, 1, 2, 3, 4, 6))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, raw)


@pytest.mark.parametrize("reverse", [False, True])
def test_container_metadata_difference_does_not_infer_member_change(ready, reverse):
    args = list(ready)
    rewrite_metadata(args[5], reverse=reverse)
    args[6] = pin(args[5])
    p = capture(args)["payload"]
    c = p["comparison"]
    assert c["state"] == "different_container_metadata"
    assert not c["outer_archive_bytes_exact"] and c["logical_member_bytes_exact"]
    assert not c["selected_zip_metadata_exact"]
    assert c["member_order_exact"] is (not reverse)
    assert c["shared_member_metadata_field_change_counts"]["date_time"] > 0
    assert p["first"]["source_payload_matches"] and p["second"]["source_payload_matches"]
    assert not p["selected_same_toolchain_archive_reproduction_observed"]


def test_changed_logical_source_and_regenerated_record_not_exact(ready):
    args = list(ready)
    with zipfile.ZipFile(args[5]) as archive:
        files = {name: archive.read(name) for name in archive.namelist() if name != DIST + "/RECORD"}
    files["caeval/__init__.py"] += b"# changed\n"
    args[6] = wheel(args[5], files)
    p = capture(args)["payload"]
    assert p["comparison"]["state"] == "different_logical_members"
    assert p["comparison"]["member_state_counts"]["changed"] == 2  # source + RECORD
    assert not p["second"]["source_payload_matches"]
    assert not p["selected_same_toolchain_archive_reproduction_observed"]


@pytest.mark.parametrize("kind", ["archive_pin", "plan_pin", "tree_pin", "epoch", "environment", "same_file", "hardlink"])
def test_mismatched_independent_inputs_refused(ready, kind):
    args = list(ready)
    p = copy.deepcopy(args[1]["payload"])
    if kind == "archive_pin":
        args[4] = "f"*64
    elif kind == "plan_pin":
        args[2] = "f"*64
    elif kind == "tree_pin":
        p["spec"]["checkout_complete_tree_sha256"] = "f"*64
        p["spec_sha256"] = gate.digest(p["spec"])
    elif kind == "epoch":
        p["source_date_epoch"] += 2
        p["build_environment"]["variables"]["SOURCE_DATE_EPOCH"] = str(p["source_date_epoch"])
        p["build_environment_sha256"] = gate.digest(p["build_environment"])
    elif kind == "environment":
        args[8]["distributions"][0]["version"] = "2.0"
    elif kind == "same_file":
        args[5] = args[3]
    else:
        import os
        args[5].unlink()
        os.link(args[3], args[5])
    if kind in ("tree_pin", "epoch"):
        args[1] = build.freeze(p["spec"], p["spec_sha256"], p["build_environment"],
                               p["build_environment_sha256"], p["source_date_epoch"])
        args[2] = args[1]["sha256"]
    with pytest.raises(ValueError):
        capture(args)


@pytest.mark.parametrize("key,value", [("TZ", "Europe/Stockholm"), ("SOURCE_DATE_EPOCH", "000123"),
                                       ("PYTHONHASHSEED", "random"), ("LC_ALL", "en_US.UTF-8")])
def test_uncontrolled_environment_refused(key, value):
    env = environment(1700000000)
    env["variables"][key] = value
    with pytest.raises(gate.GateError):
        build.normalize_environment(env)


def test_resealed_overclaim_refused(ready):
    result = capture(ready)
    forged = gate.seal(build.REPORT, dict(result["payload"], release_authorized=True))
    with pytest.raises(gate.GateError, match="does not reproduce"):
        build.verify(forged, forged["sha256"], *ready, authorized=True)


def test_cli_exclusive_and_exact_report_replay(ready, tmp_path, capsys):
    root, plan, pp, a, ap, b, bp, ea, eb = ready
    p = plan["payload"]
    paths = {}
    for key, value in (("spec", p["spec"]), ("first-env", ea), ("second-env", eb)):
        path = tmp_path / (key + ".json")
        gate.write_json(path, value)
        paths[key] = str(path)
    frozen, report, replay = (tmp_path / name for name in ("plan.json", "report.json", "replay.json"))
    common = ["--confirm-private-custody"]
    assert build.main(["freeze", "--spec", paths["spec"], "--spec-sha256", p["spec_sha256"],
                       "--environment", paths["first-env"], "--environment-sha256", p["build_environment_sha256"],
                       "--source-date-epoch", str(p["source_date_epoch"]), "--output", str(frozen), *common]) == 0
    assert capsys.readouterr().out.strip() == pp
    flags = [*common, "--plan", str(frozen), "--plan-sha256", pp, "--repository", str(root),
             "--first-wheel", str(a), "--first-wheel-sha256", ap,
             "--second-wheel", str(b), "--second-wheel-sha256", bp,
             "--first-environment", paths["first-env"], "--second-environment", paths["second-env"]]
    assert build.main(["capture", *flags, "--output", str(report)]) == 0
    rp = capsys.readouterr().out.strip()
    assert build.main(["verify", *flags, "--report", str(report), "--report-sha256", rp,
                       "--output", str(replay)]) == 0
    assert report.read_bytes() == replay.read_bytes()
