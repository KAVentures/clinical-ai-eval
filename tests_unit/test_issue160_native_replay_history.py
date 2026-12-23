"""Native history requires exact private input replay, not summary-only comparisons."""
import pytest

from tools import issue160_candidate_history as history
from tools import issue160_integration_gate as gate
from tools import issue160_native_replay_history as native
from tools import issue160_private_combined_replay as bundle
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_private_combined_replay import members


def package(prepared, prior=True):
    data, pins = members(prepared, prior=prior)
    manifest, raw = bundle.build(data, pins, authorized=True)
    return {
        "manifest_sha256": manifest["sha256"],
        "package_sha256": bundle._sha(raw),
        "combined_observation_sha256": pins["combined_observation_sha256"],
    }, raw


@pytest.fixture
def series(prepared):
    good = package(prepared)
    modified = list(prepared)
    modified[13:] = [None, None, None]
    missing = package(modified)
    i = prepared[1]["payload"]["identity"]
    scope = {k: i[k] for k in ("repository", "repository_id", "pr_number")}
    return prepared[0], scope, good, missing


def args(series, order=None):
    root, scope, good, missing = series
    values = [good, missing] if order is None else order
    plan = native.freeze(scope, [row for row, _ in values])
    raw = [data for _, data in values]
    return root, plan, plan["sha256"], raw


def capture(series, order=None):
    root, plan, pin, raw = args(series, order)
    return native.capture(root, plan, pin, lambda n: raw[n], authorized=True)


def test_native_history_recomputes_each_observation_and_current_worklist(series):
    p = capture(series)["payload"]
    assert p["package_count"] == 2
    assert p["all_declared_native_assessments_recomputed"]
    assert p["all_declared_retained_observations_reproduced"]
    assert [row["reported_observation_complete"] for row in p["native_replay_observations"]] == [True, False]
    assert p["aggregate_package_bytes"] == sum(len(pair[1]) for pair in series[2:])
    assert not p["latest_observation_complete"]
    assert p["canonical_history_sha256"] == p["canonical_history"]["sha256"]
    assert p["manual_worklist_sha256"] == p["manual_worklist"]["sha256"]
    assert p["manual_worklist"]["payload"]["current_blocker_count"] == 3
    assert p["closed_requirement_count"] == 0
    assert all(p[k] is False for k in native.FLAGS)
    assert git(series[0], "status", "--porcelain") == ""


def test_native_history_does_not_infer_resolution_from_disappearing_blocker(series):
    p = capture(series, [series[3], series[2]])["payload"]
    assert p["latest_observation_complete"]
    tasks = p["manual_worklist"]["payload"]
    assert tasks["current_blocker_count"] == 0
    assert tasks["historical_not_currently_observed_count"] == 3
    assert all(row["independently_resolved"] is False for row in tasks["historical_not_currently_observed"])
    assert tasks["independent_review_required"]


def test_single_retained_package_supported(series):
    p = capture(series, [series[2]])["payload"]
    assert p["package_count"] == 1
    assert p["canonical_history"]["payload"]["transitions"] == []
    assert p["latest_observation_complete"]


def test_bad_second_package_pin_refused_before_any_native_replay(series, monkeypatch):
    root, plan, pin, raw = args(series)
    raw[1] += b"tamper"
    monkeypatch.setattr(bundle, "replay", lambda *a, **k: pytest.fail("native replay before all byte pins"))
    with pytest.raises(ValueError, match="package digest differs"):
        native.capture(root, plan, pin, lambda n: raw[n], authorized=True)


def test_package_change_after_preflight_refused(series, monkeypatch):
    root, plan, pin, raw = args(series)
    reads = []

    def reader(index):
        reads.append(index)
        return raw[index] + b"tamper" if len(reads) > len(raw) else raw[index]

    monkeypatch.setattr(bundle, "replay", lambda *a, **k: pytest.fail("modified package replayed"))
    with pytest.raises(ValueError, match="changed after preflight"):
        native.capture(root, plan, pin, reader, authorized=True)


def test_aggregate_package_limit_before_native_replay(series, monkeypatch):
    root, plan, pin, raw = args(series)
    monkeypatch.setattr(native, "MAX_TOTAL_PACKAGE_BYTES", len(raw[0]))
    monkeypatch.setattr(bundle, "replay", lambda *a, **k: pytest.fail("oversized history replayed"))
    with pytest.raises(ValueError, match="aggregate"):
        native.capture(root, plan, pin, lambda n: raw[n], authorized=True)


def test_no_native_replay_without_explicit_private_authorization(series, monkeypatch):
    root, plan, pin, raw = args(series)
    monkeypatch.setattr(bundle, "replay", lambda *a, **k: pytest.fail("unauthorized native replay"))
    with pytest.raises(ValueError, match="authorization"):
        native.capture(root, plan, pin, lambda n: raw[n])


@pytest.mark.parametrize("key", ["manifest_sha256", "package_sha256", "combined_observation_sha256"])
def test_duplicate_history_commitments_rejected(series, key):
    _, scope, first, second = series
    modified = dict(second[0], **{key: first[0][key]})
    with pytest.raises(ValueError, match="duplicate"):
        native.freeze(scope, [first[0], modified])


@pytest.mark.parametrize("key", ["manifest_sha256", "package_sha256", "combined_observation_sha256"])
def test_invalid_history_commitments_rejected(series, key):
    _, scope, first, _ = series
    modified = dict(first[0], **{key: "bad"})
    with pytest.raises(ValueError):
        native.freeze(scope, [modified])


def test_plan_roster_limit(series, monkeypatch):
    _, scope, first, second = series
    monkeypatch.setattr(native, "MAX_PACKAGES", 1)
    with pytest.raises(ValueError, match="bounded"):
        native.freeze(scope, [first[0], second[0]])


def test_plan_cannot_silently_change_canonical_history(series):
    root, plan, _, raw = args(series)
    changed = reseal(plan, lambda p: p.update(canonical_history_plan_sha256="f"*64))
    with pytest.raises(ValueError, match="does not reproduce"):
        native.capture(root, changed, changed["sha256"], lambda n: raw[n], authorized=True)


def test_retained_observation_pin_checked_even_with_matching_package_bytes(series):
    root, scope, first, second = series
    plan = native.freeze(scope, [dict(first[0], combined_observation_sha256="f"*64)])
    with pytest.raises(ValueError, match="retained observation pin differs"):
        native.capture(root, plan, plan["sha256"], lambda n: first[1], authorized=True)


def test_new_native_assessment_without_retained_observation_is_not_history(prepared):
    row, raw = package(prepared, prior=False)
    row["combined_observation_sha256"] = "f"*64
    identity = prepared[1]["payload"]["identity"]
    scope = {k: identity[k] for k in ("repository", "repository_id", "pr_number")}
    plan = native.freeze(scope, [row])
    with pytest.raises(ValueError, match="requires a retained"):
        native.capture(prepared[0], plan, plan["sha256"], lambda n: raw, authorized=True)


def write_packages(directory, raw):
    directory.mkdir()
    for i, data in enumerate(raw, 1):
        (directory / ("package-%03d.zip" % i)).write_bytes(data)


@pytest.mark.parametrize("mode", ["extra", "missing", "symlink", "directory"])
def test_exact_private_package_directory(series, tmp_path, mode):
    root, plan, pin, raw = args(series)
    directory = tmp_path / "packages"
    write_packages(directory, raw)
    path = directory / "package-002.zip"
    if mode == "extra":
        (directory / "notes.txt").write_text("extra")
    elif mode == "missing":
        path.unlink()
    elif mode == "symlink":
        path.unlink()
        path.symlink_to(directory / "package-001.zip")
    else:
        path.unlink()
        path.mkdir()
    with pytest.raises((ValueError, OSError)):
        native.capture_directory(root, plan, pin, directory, authorized=True)


def test_cli_native_history_freeze_capture_verify_and_output_boundary(series, tmp_path, capsys):
    root, plan, pin, raw = args(series)
    directory = tmp_path / "packages"
    write_packages(directory, raw)
    scope_path, roster_path, plan_path = [tmp_path / (name+".json") for name in ("scope", "roster", "plan")]
    gate.write_json(scope_path, plan["payload"]["scope"])
    gate.write_json(roster_path, plan["payload"]["package_roster"])
    private = ["--confirm-private-custody"]
    assert native.main(["freeze", "--scope", str(scope_path), "--roster", str(roster_path),
                        "--output", str(plan_path), *private]) == 0
    assert gate.read_json(plan_path) == plan
    flags = ["--repository", str(root), "--plan", str(plan_path), "--plan-sha256", pin,
             "--packages", str(directory), *private]
    out = tmp_path / "history.json"
    assert native.main(["capture", *flags, "--output", str(out)]) == 3
    value = gate.read_json(out)
    verified = tmp_path / "verified.json"
    assert native.main(["verify", *flags, "--report", str(out), "--report-sha256", value["sha256"],
                        "--output", str(verified)]) == 3
    assert gate.read_json(verified) == value
    assert native.main(["capture", *flags, "--output", str(directory / "forbidden.json")]) == 2
    assert native.main(["capture", *flags, "--output", str(root / "forbidden.json")]) == 2
    assert str(root) not in capsys.readouterr().out


def test_resealed_native_history_cannot_promote_authority(series, tmp_path):
    root, plan, pin, raw = args(series)
    directory = tmp_path / "packages"
    write_packages(directory, raw)
    value = native.capture_directory(root, plan, pin, directory, authorized=True)
    forged = reseal(value, lambda p: p.update(merge_authorized=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        native.verify(forged, forged["sha256"], root, plan, pin, directory, authorized=True)



@pytest.fixture
def appendable(series):
    root, scope, first, second = series
    old = native.freeze(scope, [first[0]])
    new = native.freeze(scope, [first[0], second[0]])
    raw = [first[1], second[1]]
    prior = native.capture(root, old, old["sha256"], lambda index: raw[index], authorized=True)
    return root, prior, prior["sha256"], old, old["sha256"], new, new["sha256"], raw


def append(args):
    return native.extend(*args[:-1], lambda i: args[-1][i], authorized=True)


def test_native_extension_replays_exact_retained_prefix(appendable):
    result = append(appendable)
    p = result["payload"]
    assert p["prior_history_sha256"] == appendable[2]
    assert p["prior_plan_sha256"] == appendable[4]
    assert p["current_plan_sha256"] == appendable[6]
    assert p["prior_package_count"] == 1
    assert p["appended_package_count"] == 1
    assert p["retained_prefix_independently_recomputed"]
    assert p["current_history"]["payload"]["package_count"] == 2
    assert p["current_history"]["payload"]["native_replay_observations"][:1] == (
        appendable[1]["payload"]["native_replay_observations"])
    assert not p["latest_observation_complete"]
    assert all(p[k] is False for k in native.FLAGS)
    assert p["closed_requirement_count"] == 0


def test_native_extension_rejects_reordering_before_package_access(appendable):
    root, prior, pin, old, old_pin, new, _, raw = appendable
    reversed_plan = native.freeze(new["payload"]["scope"], list(reversed(new["payload"]["package_roster"])))
    with pytest.raises(ValueError, match="changes retained package prefix"):
        native.extend(root, prior, pin, old, old_pin, reversed_plan, reversed_plan["sha256"],
                      lambda i: pytest.fail("package read for invalid prefix"), authorized=True)


def test_native_extension_rejects_unchanged_plan(appendable):
    root, prior, pin, old, old_pin, _, _, _ = appendable
    with pytest.raises(ValueError, match="must append"):
        native.extend(root, prior, pin, old, old_pin, old, old_pin,
                      lambda i: pytest.fail("unchanged plan read packages"), authorized=True)


def test_native_extension_rejects_repackaged_historical_bytes(appendable):
    root, prior, pin, old, old_pin, new, _, _ = appendable
    records = [dict(row) for row in new["payload"]["package_roster"]]
    records[0]["package_sha256"] = "e"*64
    changed = native.freeze(new["payload"]["scope"], records)
    with pytest.raises(ValueError, match="changes retained package prefix"):
        native.extend(root, prior, pin, old, old_pin, changed, changed["sha256"],
                      lambda i: pytest.fail("repackaged prefix read"), authorized=True)


def test_native_extension_does_not_accept_resealed_prior(appendable):
    root, prior, _, old, old_pin, new, new_pin, raw = appendable
    forged = reseal(prior, lambda p: p.update(aggregate_package_bytes=1))
    with pytest.raises(ValueError, match="retained native history does not reproduce"):
        native.extend(root, forged, forged["sha256"], old, old_pin, new, new_pin,
                      lambda i: raw[i], authorized=True)


def test_native_extension_preflights_new_bytes_before_replaying_old(appendable, monkeypatch):
    args = list(appendable)
    args[-1] = [args[-1][0], args[-1][1] + b"alteration"]
    monkeypatch.setattr(native, "capture", lambda *a, **k: pytest.fail("replay before all byte pins"))
    with pytest.raises(ValueError, match="package digest differs"):
        append(args)


def test_native_extension_rejects_wrong_scope_before_package_access(appendable):
    root, prior, pin, old, old_pin, new, _, _ = appendable
    changed = native.freeze(dict(new["payload"]["scope"], pr_number=999), new["payload"]["package_roster"])
    with pytest.raises(ValueError, match="extension scope differs"):
        native.extend(root, prior, pin, old, old_pin, changed, changed["sha256"],
                      lambda i: pytest.fail("wrong scope accessed package"), authorized=True)


def test_native_extension_rejects_unconfirmed_custody(appendable):
    args = appendable
    with pytest.raises(ValueError, match="authorization"):
        native.extend(*args[:-1], lambda i: pytest.fail("unconfirmed access"))


def test_native_extension_verification_and_cli(appendable, tmp_path, capsys):
    root, prior, prior_pin, old, old_pin, new, new_pin, raw = appendable
    directory = tmp_path / "extended"
    write_packages(directory, raw)
    prior_path = tmp_path / "prior.json"
    old_path = tmp_path / "old.json"
    new_path = tmp_path / "new.json"
    for path, value in ((prior_path, prior), (old_path, old), (new_path, new)):
        gate.write_json(path, value)
    flags = ["--repository", str(root), "--prior", str(prior_path), "--prior-sha256", prior_pin,
             "--prior-plan", str(old_path), "--prior-plan-sha256", old_pin,
             "--plan", str(new_path), "--plan-sha256", new_pin, "--packages", str(directory),
             "--confirm-private-custody"]
    out = tmp_path / "extension.json"
    assert native.main(["extend", *flags, "--output", str(out)]) == 3
    value = gate.read_json(out)
    assert value == append(appendable)
    verified = tmp_path / "verified-extension.json"
    assert native.main(["verify-extension", *flags, "--report", str(out),
                        "--report-sha256", value["sha256"], "--output", str(verified)]) == 3
    assert gate.read_json(verified) == value
    assert native.main(["extend", *flags, "--output", str(directory / "forbidden.json")]) == 2
    assert str(root) not in capsys.readouterr().out


def test_native_extension_refuses_resealed_review_authority(appendable, tmp_path):
    root, prior, prior_pin, old, old_pin, new, new_pin, raw = appendable
    directory = tmp_path / "extended"
    write_packages(directory, raw)
    result = append(appendable)
    forged = reseal(result, lambda p: p.update(merge_authorized=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        native.verify_extension(forged, forged["sha256"], root, prior, prior_pin, old, old_pin,
                                new, new_pin, directory, authorized=True)


@pytest.mark.parametrize("kind", ["extra", "removed", "identical_replacement"])
def test_history_directory_detects_mutation_after_last_native_replay(series, tmp_path, monkeypatch, kind):
    root, plan, pin, raw = args(series)
    directory = tmp_path / "packages"
    write_packages(directory, raw)
    original = bundle.replay
    calls = []

    def interrupted(*a, **k):
        result = original(*a, **k)
        calls.append(True)
        if len(calls) == len(raw):
            victim = directory / "package-001.zip"
            if kind == "extra":
                (directory / "unexpected.zip").write_bytes(b"fixture")
            elif kind == "removed":
                victim.unlink()
            else:
                replacement = tmp_path / "replacement"
                replacement.write_bytes(victim.read_bytes())
                replacement.replace(victim)
        return result

    monkeypatch.setattr(bundle, "replay", interrupted)
    with pytest.raises(gate.GateError):
        native.capture_directory(root, plan, pin, directory, authorized=True)
    assert len(calls) == len(raw)


def test_history_extension_refuses_mutation_after_retained_replays(appendable, tmp_path, monkeypatch):
    root, prior, pin, old, old_pin, new, new_pin, raw = appendable
    directory = tmp_path / "packages"
    write_packages(directory, raw)
    original = native.extend

    def interrupted(*a, **k):
        value = original(*a, **k)
        victim = directory / "package-001.zip"
        replacement = tmp_path / "replacement"
        replacement.write_bytes(victim.read_bytes())
        replacement.replace(victim)
        return value

    monkeypatch.setattr(native, "extend", interrupted)
    with pytest.raises(gate.GateError):
        native.extend_directory(root, prior, pin, old, old_pin, new, new_pin, directory, authorized=True)


def test_history_directory_reader_streams_under_exact_observed_sizes(tmp_path, monkeypatch):
    directory = tmp_path / "packages"
    raw = [b"abc", b"de"]
    write_packages(directory, raw)
    monkeypatch.setattr(native, "MAX_TOTAL_PACKAGE_BYTES", 5)
    read, confirm = native._directory_reader(directory, [{}, {}])
    assert [read(0), read(1)] == raw
    confirm()
    for index in (-1, 2, True):
        with pytest.raises(gate.GateError, match="index differs"):
            read(index)
    (directory / "package-002.zip").write_bytes(b"def")
    with pytest.raises(gate.GateError):
        read(1)
    with pytest.raises(gate.GateError):
        confirm()


def test_history_directory_preflight_enforces_budget_before_any_reads(tmp_path, monkeypatch):
    directory = tmp_path / "packages"
    write_packages(directory, [b"abc", b"de"])
    monkeypatch.setattr(native, "MAX_TOTAL_PACKAGE_BYTES", 4)
    monkeypatch.setattr(bundle, "_read_regular", lambda *a, **k: pytest.fail("over-budget read"))
    with pytest.raises(gate.GateError, match="aggregate byte budget"):
        native._directory_reader(directory, [{}, {}])


@pytest.mark.parametrize("kind", ["larger", "smaller", "empty", "bytearray", "text"])
def test_history_second_read_type_and_size_checked_before_hash(series, monkeypatch, kind):
    root, plan, pin, raw = args(series)
    reads = []
    hashes = []
    original = bundle._sha

    def reader(index):
        reads.append(index)
        if len(reads) <= len(raw):
            return raw[index]
        return {"larger": raw[index] + b"x", "smaller": raw[index][:-1],
                "empty": b"", "bytearray": bytearray(raw[index]), "text": "x"}[kind]

    def hash_spy(data):
        hashes.append(data)
        assert len(hashes) <= len(raw), "changed second read reached hashing"
        return original(data)

    monkeypatch.setattr(bundle, "_sha", hash_spy)
    monkeypatch.setattr(bundle, "replay", lambda *a, **k: pytest.fail("changed package replayed"))
    with pytest.raises(gate.GateError, match="changed after preflight"):
        native.capture(root, plan, pin, reader, authorized=True)
    assert reads == [0, 1, 0]
    assert hashes == raw


def test_history_second_read_same_length_change_still_requires_digest(series, monkeypatch):
    root, plan, pin, raw = args(series)
    reads = []

    def reader(index):
        reads.append(index)
        data = raw[index]
        return data if len(reads) <= len(raw) else bytes([data[0] ^ 1]) + data[1:]

    monkeypatch.setattr(bundle, "replay", lambda *a, **k: pytest.fail("changed bytes replayed"))
    with pytest.raises(gate.GateError, match="changed after preflight"):
        native.capture(root, plan, pin, reader, authorized=True)
