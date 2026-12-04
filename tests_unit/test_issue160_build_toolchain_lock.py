"""Pinned build toolchain tests use real wheel bytes and stopped synthetic venvs."""
import copy
import os
from pathlib import Path
import sys
import zipfile

import pytest

from tools import issue160_build_toolchain_lock as lock
from tools import issue160_integration_gate as gate
from tools import issue160_dependency_payload as dep
from tests_unit.test_issue160_dependency_payload import make_wheel


@pytest.fixture
def prepared(tmp_path):
    root = tmp_path / "wheelhouse"
    root.mkdir()
    versions = {name: "1.0" for name in sorted(lock.REQUIRED | {"packaging", "pyproject-hooks"})}
    for name in versions:
        canonical = name.replace("-", "_")
        make_wheel(root, canonical, {canonical + "/__init__.py": b"# must not import wheel code\n"})
    spec = {"schema": lock.SPEC, "versions": versions}
    return root, spec, gate.digest(spec)


@pytest.fixture
def ready(prepared):
    root, spec, pin = prepared
    value = lock.freeze(root, spec, pin, authorized=True)
    return root, value, value["sha256"]


def install(root, value, destination):
    site = destination / "venv" / (Path("Lib/site-packages") if os.name == "nt" else
                                   Path("lib/python%d.%d/site-packages" % sys.version_info[:2]))
    site.mkdir(parents=True)
    for name, row in value["payload"]["wheels"].items():
        dist = dep.inspect_distribution(root / name, row)
        with zipfile.ZipFile(root / name) as archive:
            for item in dist["files"]:
                if item["installed_path"] is None:
                    continue
                path = site / item["installed_path"]
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(archive.read(item["wheel_path"]))
    return site


def test_exact_wheel_lock_and_stopped_environment(ready, tmp_path):
    root, value, pin = ready
    p = lock.check_lock(value, pin)
    assert len(p["wheels"]) == 6
    assert lock.requirements(value, pin).decode().splitlines() == [
        "%s==%s --hash=sha256:%s" % (r["name"], r["version"], r["sha256"])
        for r in sorted(p["wheels"].values(), key=lambda row: row["name"])]
    wheelhouse_only = lock.observe(*ready, authorized=True)["payload"]
    assert wheelhouse_only["exact_wheelhouse_bytes_observed"]
    assert wheelhouse_only["selected_stopped_build_tool_bytes_match"] is None
    assert wheelhouse_only["installed_member_state_counts"] is None
    dest = tmp_path / "installed"
    site = install(root, value, dest)
    result = lock.observe(*ready, dest, authorized=True)
    q = result["payload"]
    assert q["selected_stopped_build_tool_bytes_match"]
    assert q["build_toolchain_blockers"] == []
    assert q["installed_member_state_counts"]["exact_wheel_bytes"] > 0
    assert q["unverified_bootstrap_root_count"] == 0
    assert all(not q[k] for k in lock.FLAGS)
    assert lock.verify(result, result["sha256"], *ready, dest, authorized=True) == result
    assert str(site) not in gate.canonical(result).decode()


@pytest.mark.parametrize("kind", ["changed", "missing", "extra", "bootstrap"])
def test_adverse_installed_state_is_retained(ready, tmp_path, kind):
    root, value, _ = ready
    dest = tmp_path / "installed"
    site = install(root, value, dest)
    if kind == "changed":
        (site / "build/__init__.py").write_bytes(b"unexpected change")
    elif kind == "missing":
        (site / "build/__init__.py").unlink()
    elif kind == "extra":
        (site / "build/extra.py").write_bytes(b"unexpected file")
    else:
        (site / "pkg_resources").mkdir()
    q = lock.observe(*ready, dest, authorized=True)["payload"]
    assert not q["selected_stopped_build_tool_bytes_match"]
    assert q["build_toolchain_blockers"]
    if kind == "bootstrap":
        assert "unowned_build_bootstrap_root_observed" in q["build_toolchain_blockers"]


@pytest.mark.parametrize("kind", ["archive_bytes", "extra_file", "missing_wheel", "wrong_pin", "target"])
def test_frozen_wheelhouse_and_target_refused(ready, kind):
    root, value, pin = ready
    if kind == "archive_bytes":
        path = next(root.glob("*.whl"))
        with path.open("ab") as handle:
            handle.write(b"changed")
    elif kind == "extra_file":
        (root / "unexpected.txt").write_text("extra")
    elif kind == "missing_wheel":
        next(root.glob("*.whl")).unlink()
    elif kind == "wrong_pin":
        pin = "f"*64
    else:
        p = copy.deepcopy(value["payload"])
        p["target"]["base_executable"]["sha256"] = "f"*64
        value = gate.seal(lock.LOCK, p)
        pin = value["sha256"]
    with pytest.raises(ValueError):
        lock.observe(root, value, pin, authorized=True)


@pytest.mark.parametrize("kind", ["missing", "extra", "version", "app", "noncanonical", "unsafe_version"])
def test_spec_and_roster_fail_closed(prepared, kind):
    root, spec, pin = prepared
    if kind == "missing":
        spec["versions"].pop("pip")
    elif kind == "extra":
        spec["versions"]["extra"] = "1.0"
    elif kind == "version":
        spec["versions"]["build"] = "2.0"
    elif kind == "app":
        spec["versions"]["clinical-ai-eval"] = "1.0"
    elif kind == "noncanonical":
        spec["versions"]["Build"] = spec["versions"].pop("build")
    else:
        spec["versions"]["build"] = "1.0 --index-url bad"
    with pytest.raises(ValueError):
        lock.freeze(root, spec, gate.digest(spec), authorized=True)


def test_manifest_cannot_reseal_authority_or_wheel_alias(ready):
    _, value, _ = ready
    for field in lock.FLAGS:
        p = dict(value["payload"], **{field: True})
        forged = gate.seal(lock.LOCK, p)
        with pytest.raises(ValueError):
            lock.check_lock(forged, forged["sha256"])
    p = copy.deepcopy(value["payload"])
    key = next(iter(p["wheels"]))
    p["wheels"][key.upper()] = p["wheels"].pop(key)
    forged = gate.seal(lock.LOCK, p)
    with pytest.raises(ValueError):
        lock.check_lock(forged, forged["sha256"])


def test_requirements_refuse_wrong_pin_and_unapproved_requirement_syntax(ready):
    _, value, pin = ready
    with pytest.raises(ValueError):
        lock.requirements(value, "0"*64)
    assert b"http" not in lock.requirements(value, pin)
    assert b"@" not in lock.requirements(value, pin)
    assert b"--index" not in lock.requirements(value, pin)


def test_cli_exclusive_and_exact_replay(prepared, tmp_path, capsys):
    root, spec, sp = prepared
    spec_file, lock_file, req, report, replay = (tmp_path / name for name in
        ("spec.json", "lock.json", "requirements.txt", "report.json", "replay.json"))
    gate.write_json(spec_file, spec)
    common = ["--confirm-private-custody"]
    assert lock.main(["freeze", "--wheelhouse", str(root), "--spec", str(spec_file),
                      "--spec-sha256", sp, "--output", str(lock_file), *common]) == 0
    pin = capsys.readouterr().out.strip()
    value = gate.read_json(lock_file)
    assert value["sha256"] == pin
    flags = ["--lock", str(lock_file), "--lock-sha256", pin, *common]
    assert lock.main(["requirements", *flags, "--output", str(req)]) == 0
    assert req.read_bytes() == lock.requirements(value, pin)
    capsys.readouterr()
    dest = tmp_path / "installed"
    install(root, value, dest)
    args = [*flags, "--wheelhouse", str(root), "--installed", str(dest)]
    assert lock.main(["observe", *args, "--output", str(report)]) == 0
    rp = capsys.readouterr().out.strip()
    assert lock.main(["verify", *args, "--report", str(report), "--report-sha256", rp,
                      "--output", str(replay)]) == 0
    assert report.read_bytes() == replay.read_bytes()
    assert lock.main(["observe", *args, "--output", str(report)]) == 2
    assert lock.main(["observe", *args, "--output", str(root / "bad.json")]) == 2
