"""Raw report replay never substitutes a digest or claims test re-execution."""
import copy

import pytest

from tools import issue160_ci_pytest_matrix as tested
from tools import issue160_ci_pytest_raw_replay as raw_replay
from tools import issue160_integration_gate as gate
from tools import issue160_retained_pytest_report as junit
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph
from tests_unit.test_issue160_ci_pytest_matrix import ready, fixture, runner_report


@pytest.fixture
def retained(prepared, ready):
    observation = tested.capture(*ready, authorized=True)
    raw = {version: runner_report(prepared, version=version)[1] for version in tested.VERSIONS}
    pins = {version: junit._sha(data) for version, data in raw.items()}
    plan = raw_replay.freeze(observation, observation["sha256"], pins, authorized=True)
    return observation, observation["sha256"], plan, plan["sha256"], raw, ready


def capture(args):
    return raw_replay.capture(*args, authorized=True)


def test_all_retained_raw_reports_reproduce_minimized_receipts(retained):
    value, pin, plan, plan_pin, raw, _ = retained
    result = capture(retained)
    p = result["payload"]
    assert p["plan_sha256"] == plan_pin
    assert p["pytest_matrix_observation_sha256"] == pin
    assert p["matrix_sha256"] == value["payload"]["matrix_sha256"]
    assert p["declared_raw_report_count"] == 3
    assert p["exact_raw_report_replay_count"] == 3
    assert p["all_declared_raw_reports_reproduced"]
    assert p["all_python_environment_raw_reports_reproduced"]
    assert p["native_pytest_matrix_replayed"]
    assert p["closed_requirement_count"] == 0
    assert all(p[key] is False for key in raw_replay.FLAGS)
    for row, source in zip(p["environment_raw_replays"], value["payload"]["environments"]):
        assert row["python_version"] == source["python_version"]
        assert row["retained_minimized_receipt_sha256"] == source["receipt"]["receipt_sha256"]
        assert row["raw_junit_sha256"] == junit._sha(raw[row["python_version"]])
        assert row["raw_report_state"] == "exact_raw_report_replayed"
        assert row["raw_report_replayed"]
        assert not row["original_execution_independently_reproduced"]
    assert "private-test-name" not in str(result)
    assert raw_replay.verify(result, result["sha256"], *retained, authorized=True) == result


def test_partial_raw_replay_does_not_promote_unprovided_environment(retained):
    value, pin, _, _, raw, inputs = retained
    data = {"3.11": raw["3.11"]}
    plan = raw_replay.freeze(value, pin, {"3.11": junit._sha(data["3.11"])}, authorized=True)
    p = capture((value, pin, plan, plan["sha256"], data, inputs))["payload"]
    assert p["declared_raw_report_count"] == p["exact_raw_report_replay_count"] == 1
    assert not p["all_python_environment_raw_reports_reproduced"]
    assert [row["raw_report_state"] for row in p["environment_raw_replays"]] == [
        "raw_report_not_supplied", "exact_raw_report_replayed", "raw_report_not_supplied"]
    assert p["environment_raw_replays"][0]["reported_case_count"] is None


def test_missing_minimized_receipt_is_not_missing_raw_only(prepared):
    args = fixture(prepared, versions=("3.12",))
    value = tested.capture(*args, authorized=True)
    raw = {"3.12": runner_report(prepared, version="3.12")[1]}
    plan = raw_replay.freeze(value, value["sha256"], {"3.12": junit._sha(raw["3.12"])}, authorized=True)
    p = capture((value, value["sha256"], plan, plan["sha256"], raw, args))["payload"]
    assert [row["raw_report_state"] for row in p["environment_raw_replays"]] == [
        "minimized_receipt_unavailable", "minimized_receipt_unavailable", "exact_raw_report_replayed"]
    with pytest.raises(ValueError, match="lacks retained minimized"):
        raw_replay.freeze(value, value["sha256"], {"3.9": junit._sha(raw["3.12"])}, authorized=True)


@pytest.mark.parametrize("pins", [{}, {"3.10": "a"*64}, {"3.9": "bad"}, {"3.9": "f"*64}, None])
def test_raw_plan_requires_matching_independent_pins(retained, pins):
    with pytest.raises(ValueError):
        raw_replay.freeze(retained[0], retained[1], pins, authorized=True)


@pytest.mark.parametrize("mode", ["missing", "extra", "modified", "wrong_plan_pin", "wrong_observation_pin",
                                  "reordered_plan", "changed_receipt_pin", "duplicate_version", "size_budget"])
def test_all_raw_byte_and_scope_commitments_preflight_before_replay(retained, monkeypatch, mode):
    args = list(retained)
    args[4] = dict(args[4])
    if mode == "missing":
        del args[4]["3.12"]
    elif mode == "extra":
        args[4]["3.10"] = args[4]["3.12"]
    elif mode == "modified":
        args[4]["3.12"] += b" "
    elif mode == "wrong_plan_pin":
        args[3] = "f"*64
    elif mode == "wrong_observation_pin":
        args[1] = "f"*64
    elif mode == "size_budget":
        monkeypatch.setattr(raw_replay, "MAX_TOTAL_RAW_BYTES", 1)
    else:
        def edit(p):
            if mode == "reordered_plan":
                p["raw_report_roster"].reverse()
            elif mode == "changed_receipt_pin":
                p["raw_report_roster"][0]["receipt_sha256"] = "f"*64
            else:
                p["raw_report_roster"][1]["python_version"] = p["raw_report_roster"][0]["python_version"]
        value = reseal(args[2], edit)
        args[2:4] = [value, value["sha256"]]
    monkeypatch.setattr(tested, "verify", lambda *a, **k: pytest.fail("invalid raw report replayed"))
    with pytest.raises(ValueError):
        capture(args)


def test_underlying_matrix_replay_still_required(retained):
    args = list(retained)
    # A resealed false summary can claim a matching raw hash. The native
    # archive and matrix must nevertheless reproduce the observation.
    altered = reseal(args[0], lambda p: p.update(tracked_test_path_count=999))
    args[0:2] = [altered, altered["sha256"]]
    plan = raw_replay.freeze(altered, altered["sha256"],
                             {version: junit._sha(data) for version, data in args[4].items()}, authorized=True)
    args[2:4] = [plan, plan["sha256"]]
    with pytest.raises(ValueError, match="does not reproduce"):
        capture(args)


def test_resealed_replay_cannot_claim_actual_execution(retained):
    value = capture(retained)
    bad = reseal(value, lambda p: p.update(actual_ci_execution_reproduced=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        raw_replay.verify(bad, bad["sha256"], *retained, authorized=True)


def test_private_custody_required_before_raw_replay(retained, monkeypatch):
    monkeypatch.setattr(tested, "verify", lambda *a, **k: pytest.fail("unauthorized replay"))
    with pytest.raises(ValueError, match="authorization"):
        raw_replay.capture(*retained)


@pytest.mark.parametrize("mode", ["missing", "extra", "symlink", "directory", "changed_bytes"])
def test_exact_private_raw_directory(retained, tmp_path, mode):
    value, pin, plan, plan_pin, raw, _ = retained
    directory = tmp_path / "raw"
    directory.mkdir()
    for version, data in raw.items():
        (directory / ("pytest-" + version + ".xml")).write_bytes(data)
    path = directory / "pytest-3.12.xml"
    if mode == "missing":
        path.unlink()
    elif mode == "extra":
        (directory / "secret.txt").write_text("private")
    elif mode == "symlink":
        path.unlink()
        path.symlink_to(directory / "pytest-3.11.xml")
    elif mode == "directory":
        path.unlink()
        path.mkdir()
    else:
        path.write_bytes(raw["3.12"] + b" ")
    with pytest.raises(ValueError):
        raw_replay._read_raw(directory, plan, plan_pin, value, pin)


def test_cli_freeze_capture_and_verify_private_raw_report(retained, tmp_path, capsys):
    value, pin, plan, plan_pin, raw, (matrix, matrix_pin, (root, package, mp, pp), archives) = retained
    obs = tmp_path / "matrix-observation.json"
    matrix_path = tmp_path / "matrix.json"
    plan_path = tmp_path / "plan.json"
    pins_path = tmp_path / "pins.json"
    package_path = tmp_path / "package.zip"
    gate.write_json(obs, value)
    gate.write_json(matrix_path, matrix)
    gate.write_json(pins_path, {version: junit._sha(data) for version, data in raw.items()})
    package_path.write_bytes(package)
    flags = ["--observation", str(obs), "--observation-sha256", pin, "--confirm-private-custody"]
    assert raw_replay.main(["freeze", *flags, "--raw-pins", str(pins_path), "--output", str(plan_path)]) == 0
    assert gate.read_json(plan_path) == plan
    archive_dir = tmp_path / "archives"
    raw_dir = tmp_path / "raw"
    archive_dir.mkdir()
    raw_dir.mkdir()
    for version, data in archives.items():
        (archive_dir / ("pytest-" + version + ".zip")).write_bytes(data)
    for version, data in raw.items():
        (raw_dir / ("pytest-" + version + ".xml")).write_bytes(data)
    flags += ["--matrix", str(matrix_path), "--matrix-sha256", matrix_pin, "--repository", str(root),
              "--package", str(package_path), "--manifest-sha256", mp, "--package-sha256", pp,
              "--archives", str(archive_dir), "--raw-reports", str(raw_dir),
              "--plan", str(plan_path), "--plan-sha256", plan_pin]
    out = tmp_path / "raw-replay.json"
    assert raw_replay.main(["capture", *flags, "--output", str(out)]) == 0
    result = gate.read_json(out)
    assert result == capture(retained)
    checked = tmp_path / "verified.json"
    assert raw_replay.main(["verify", *flags, "--report", str(out), "--report-sha256",
                            result["sha256"], "--output", str(checked)]) == 0
    assert gate.read_json(checked) == result
    for target in (out, root / "forbidden.json", raw_dir / "forbidden.json", archive_dir / "forbidden.json"):
        assert raw_replay.main(["capture", *flags, "--output", str(target)]) == 2
    assert "private-test-name" not in capsys.readouterr().out


@pytest.mark.parametrize("kind", ["extra", "removed", "identical_replacement"])
def test_raw_report_directory_refuses_mutation_after_last_read(retained, tmp_path, monkeypatch, kind):
    value, pin, plan, plan_pin, raw, _ = retained
    root = tmp_path / "raw"
    root.mkdir()
    for version, data in raw.items():
        (root / ("pytest-" + version + ".xml")).write_bytes(data)
    original = raw_replay.bundle._read_regular
    reads = []

    def interrupted(path, maximum):
        data = original(path, maximum)
        reads.append(path)
        if len(reads) == len(raw):
            victim = root / ("pytest-" + sorted(raw)[0] + ".xml")
            if kind == "extra":
                (root / "unexpected.xml").write_bytes(b"<extra/>")
            elif kind == "removed":
                victim.unlink()
            else:
                replacement = tmp_path / "replacement"
                replacement.write_bytes(victim.read_bytes())
                replacement.replace(victim)
        return data

    monkeypatch.setattr(raw_replay.bundle, "_read_regular", interrupted)
    with pytest.raises(gate.GateError):
        raw_replay._read_raw(root, plan, plan_pin, value, pin)
    assert len(reads) == len(raw)


def test_raw_report_directory_rejects_same_size_wrong_digest_before_replay(retained, tmp_path):
    value, pin, plan, plan_pin, raw, _ = retained
    root = tmp_path / "raw-digest"
    root.mkdir()
    for version, data in raw.items():
        (root / ("pytest-" + version + ".xml")).write_bytes(data)
    # First prove the isolated exact roster is valid. The fixture's tmp_path
    # also contains a repository and is intentionally not an input directory.
    assert raw_replay._read_raw(root, plan, plan_pin, value, pin) == raw
    victim = root / ("pytest-" + sorted(raw)[0] + ".xml")
    data = victim.read_bytes()
    victim.write_bytes(bytes([data[0] ^ 1]) + data[1:])
    with pytest.raises(gate.GateError, match="digest differs"):
        raw_replay._read_raw(root, plan, plan_pin, value, pin)


def test_raw_report_preflight_rejects_oversized_aggregate_before_read(retained, tmp_path, monkeypatch):
    value, pin, plan, plan_pin, raw, _ = retained
    root = tmp_path / "raw-budget"
    root.mkdir()
    for version, data in raw.items():
        (root / ("pytest-" + version + ".xml")).write_bytes(data)
    assert raw_replay._read_raw(root, plan, plan_pin, value, pin) == raw
    monkeypatch.setattr(raw_replay, "MAX_TOTAL_RAW_BYTES", sum(map(len, raw.values())) - 1)
    monkeypatch.setattr(raw_replay.bundle, "_read_regular",
                        lambda *a, **k: pytest.fail("over-budget directory read"))
    with pytest.raises(gate.GateError, match="aggregate byte budget"):
        raw_replay._read_raw(root, plan, plan_pin, value, pin)
