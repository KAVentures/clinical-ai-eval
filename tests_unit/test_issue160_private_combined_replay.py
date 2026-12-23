"""Portable replay tests using actual synthetic Git graphs and native CI fixtures."""
import copy
import hashlib
import io
import os
import stat
import zipfile

import pytest

from tools import issue160_combined_candidate_evidence as combined
from tools import issue160_ci_provider_export as exporter
from tools import issue160_integration_gate as gate
from tools import issue160_private_combined_replay as bundle
from tests_unit.test_issue160_combined_candidate_evidence import prepared, observe, reseal
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_ci_provider_export import fixture_export


def members(prepared, prior=True):
    (root, plan, plan_pin, roster, roster_pin, extension, extension_pin, ci_plan,
     ci_pin, baseline, run, jobs, artifacts, original, citation, payload) = prepared
    checklist, cp, mapping, mp, spec, sp = baseline
    docs = {
        "checklist.json": checklist, "mapping.json": mapping, "spec.json": spec,
        "roster.json": roster, "extension.json": extension, "ci-plan.json": ci_plan,
        "combined-plan.json": plan, "run.json": run, "jobs.json": jobs, "artifacts.json": artifacts,
    }
    pins = dict(zip(bundle.PIN_FIELDS, (cp, mp, sp, roster_pin, extension_pin, ci_pin, plan_pin)))
    pins.update({name: None for name in bundle.CI_EXPORT_PINS})
    if prior:
        value = observe(prepared)
        docs[bundle.OPTIONAL_REPORT] = value
        pins["combined_observation_sha256"] = value["sha256"]
    else:
        pins["combined_observation_sha256"] = None
    data = {name: gate.canonical(value) + b"\n" for name, value in docs.items()}
    for name, raw in zip(bundle.ARCHIVES, (original, citation, payload)):
        if raw is not None:
            data[name] = raw
    return data, pins


@pytest.fixture
def retained(prepared):
    data, pins = members(prepared)
    manifest, raw = bundle.build(data, pins, authorized=True)
    return prepared[0], data, pins, manifest, raw


def test_native_replay_of_retained_combined_report(retained):
    root, data, pins, manifest, raw = retained
    value = bundle.replay(root, raw, manifest["sha256"], authorized=True,
                          expected_package_sha256=hashlib.sha256(raw).hexdigest())
    p = value["payload"]
    assert p["manifest_sha256"] == manifest["sha256"]
    assert p["package_sha256"] == hashlib.sha256(raw).hexdigest()
    assert p["native_assessment_recomputed"]
    assert p["retained_observation_reproduced"]
    assert p["native_combined_observation"] == bundle._json(data[bundle.OPTIONAL_REPORT])
    assert p["native_combined_observation_sha256"] == pins["combined_observation_sha256"]
    assert p["reported_observation_complete"]
    assert p["member_count"] == len(data)
    assert p["supplied_archives"] == list(bundle.ARCHIVES)
    assert p["private_custody_required"]
    assert p["closed_requirement_count"] == 0
    assert all(p[k] is False for k in bundle.FLAGS)
    assert bundle.verify(value, value["sha256"], root, raw, manifest["sha256"], authorized=True) == value
    assert git(root, "status", "--porcelain") == ""


def test_replay_without_prior_still_runs_native_assessment(prepared):
    data, pins = members(prepared, prior=False)
    manifest, raw = bundle.build(data, pins, authorized=True)
    p = bundle.replay(prepared[0], raw, manifest["sha256"], authorized=True)["payload"]
    assert p["native_combined_observation"] == observe(prepared)
    assert p["previous_combined_observation_sha256"] is None
    assert not p["retained_observation_reproduced"]
    assert p["native_assessment_recomputed"]


def test_incomplete_archives_remain_visible(prepared):
    changed = list(prepared)
    changed[13:] = [None, None, None]
    data, pins = members(changed)
    manifest, raw = bundle.build(data, pins, authorized=True)
    p = bundle.replay(prepared[0], raw, manifest["sha256"], authorized=True)["payload"]
    assert p["supplied_archives"] == []
    assert not p["reported_observation_complete"]
    assert p["retained_observation_reproduced"]
    assert p["native_combined_observation"]["payload"]["integration_observation_blockers"]
    assert p["closed_requirement_count"] == 0


def test_prior_good_report_cannot_be_substituted_for_missing_archives(retained):
    root, data, pins, _, _ = retained
    data = dict(data)
    del data["payload.zip"]
    manifest, raw = bundle.build(data, pins, authorized=True)
    with pytest.raises(ValueError, match="does not reproduce"):
        bundle.replay(root, raw, manifest["sha256"], authorized=True)


def test_deterministic_archive_and_exact_member_order(retained):
    _, data, pins, manifest, raw = retained
    reordered = dict(reversed(list(data.items())))
    assert bundle.build(reordered, pins, authorized=True) == (manifest, raw)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        assert archive.namelist() == [bundle.MANIFEST_NAME, *sorted(data)]
        assert all(entry.compress_type == zipfile.ZIP_STORED for entry in archive.infolist())
        assert all(entry.external_attr >> 16 == stat.S_IFREG | 0o600 for entry in archive.infolist())
    actual, opened = bundle.open_package(raw, manifest["sha256"], authorized=True)
    assert actual == manifest
    assert opened == data


def test_same_semantic_pin_different_json_bytes_have_different_manifests(retained):
    _, data, pins, manifest, raw = retained
    modified = dict(data)
    modified["run.json"] += b" "
    new, packed = bundle.build(modified, pins, authorized=True)
    assert new["payload"]["semantic_pins"] == manifest["payload"]["semantic_pins"]
    assert new["sha256"] != manifest["sha256"]
    assert packed != raw


def test_package_requires_explicit_private_custody_authorization(retained, monkeypatch):
    root, data, pins, manifest, raw = retained
    monkeypatch.setattr(combined, "assess", lambda *a: pytest.fail("unapproved replay"))
    for action, args in (
        (bundle.build, (data, pins)),
        (bundle.open_package, (raw, manifest["sha256"])),
        (bundle.replay, (root, raw, manifest["sha256"])),
    ):
        with pytest.raises(ValueError, match="authorization"):
            action(*args)


@pytest.mark.parametrize("name", [*bundle.PIN_FIELDS, "combined_observation_sha256"])
def test_semantic_input_pins_are_independently_required(retained, name):
    _, data, pins, _, _ = retained
    with pytest.raises(ValueError):
        bundle.build(data, dict(pins, **{name: "f"*64}), authorized=True)


def test_no_report_pin_without_report(retained):
    _, data, pins, _, _ = retained
    altered = dict(data)
    del altered[bundle.OPTIONAL_REPORT]
    with pytest.raises(ValueError, match="without retained report"):
        bundle.build(altered, pins, authorized=True)


@pytest.mark.parametrize("mode", ["missing", "unknown", "manifest", "traversal", "empty", "wrong_type", "bad_json"])
def test_input_roster_and_json_validation(retained, mode):
    _, data, pins, _, _ = retained
    changed = dict(data)
    if mode == "missing":
        del changed["checklist.json"]
    elif mode == "unknown":
        changed["extra.json"] = b"{}"
    elif mode == "manifest":
        changed[bundle.MANIFEST_NAME] = b"{}"
    elif mode == "traversal":
        changed["../run.json"] = b"{}"
    elif mode == "empty":
        changed["run.json"] = b""
    elif mode == "wrong_type":
        changed["run.json"] = "{}"
    else:
        changed["run.json"] = b'{"a":1,"a":2}'
    with pytest.raises(ValueError):
        bundle.build(changed, pins, authorized=True)


@pytest.mark.parametrize("name,edit", [
    ("run.json", lambda p: p.update(run_attempt=999)),
    ("jobs.json", lambda p: p.update(total_count=999)),
    ("artifacts.json", lambda p: p.update(total_count=999)),
])
def test_export_preflight_precedes_local_git_access(retained, name, edit):
    _, data, pins, _, _ = retained
    altered = dict(data)
    value = bundle._json(altered[name])
    edit(value)
    altered[name] = gate.canonical(value)
    with pytest.raises(ValueError):
        bundle.build(altered, pins, authorized=True)


def test_resealed_prior_authority_refused(retained):
    _, data, pins, _, _ = retained
    changed = dict(data)
    value = bundle._json(changed[bundle.OPTIONAL_REPORT])
    bad = reseal(value, lambda p: p.update(merge_authorized=True))
    changed[bundle.OPTIONAL_REPORT] = gate.canonical(bad)
    with pytest.raises(ValueError, match="unestablished authority"):
        bundle.build(changed, dict(pins, combined_observation_sha256=bad["sha256"]), authorized=True)


def pack(entries, *, compress=zipfile.ZIP_STORED):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=compress) as archive:
        for name, raw in entries:
            archive.writestr(name, raw)
    return stream.getvalue()


@pytest.mark.parametrize("mode", [
    "duplicate", "extra", "traversal", "missing", "different_digest", "different_size",
    "symlink", "compressed", "manifest_missing", "manifest_changed", "truncated",
])
def test_package_archive_member_and_commitment_validation(retained, mode):
    _, data, pins, manifest, raw = retained
    entries = [(bundle.MANIFEST_NAME, gate.canonical(manifest)), *sorted(data.items())]
    if mode == "duplicate":
        with pytest.warns(UserWarning):
            broken = pack(entries + [entries[-1]])
    elif mode == "extra":
        broken = pack(entries + [("unexpected.json", b"{}")])
    elif mode == "traversal":
        broken = pack(entries + [("../outside.json", b"{}")])
    elif mode == "missing":
        broken = pack(entries[:-1])
    elif mode == "different_digest":
        altered = [(n, bytes([v[0] ^ 1]) + v[1:] if n == "run.json" else v) for n, v in entries]
        broken = pack(altered)
    elif mode == "different_size":
        broken = pack([(n, v+b" " if n == "run.json" else v) for n, v in entries])
    elif mode == "symlink":
        info = zipfile.ZipInfo("run.json")
        info.create_system = 3
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        broken = pack([(info if n == "run.json" else n, v) for n, v in entries])
    elif mode == "compressed":
        broken = pack(entries, compress=zipfile.ZIP_DEFLATED)
    elif mode == "manifest_missing":
        broken = pack(entries[1:])
    elif mode == "manifest_changed":
        edited = reseal(manifest, lambda p: p.update(encrypted_by_tool=True))
        broken = pack([(bundle.MANIFEST_NAME, gate.canonical(edited)), *entries[1:]])
    else:
        broken = raw[:-30]
    with pytest.raises(ValueError):
        bundle.open_package(broken, manifest["sha256"], authorized=True)


def test_manifest_independent_pin_and_optional_full_package_pin(retained, monkeypatch):
    root, _, _, manifest, raw = retained
    monkeypatch.setattr(combined, "assess", lambda *a: pytest.fail("wrong pin reached native replay"))
    with pytest.raises(ValueError):
        bundle.open_package(raw, "f"*64, authorized=True)
    with pytest.raises(ValueError, match="byte digest"):
        bundle.replay(root, raw, manifest["sha256"], authorized=True, expected_package_sha256="f"*64)


def test_manifest_bound_to_exact_member_roster_even_if_resealed(retained):
    _, data, pins, manifest, _ = retained
    edited = reseal(manifest, lambda p: p["members"].reverse())
    raw = pack([(bundle.MANIFEST_NAME, gate.canonical(edited)), *sorted(data.items())])
    with pytest.raises(ValueError):
        bundle.open_package(raw, edited["sha256"], authorized=True)


def test_aggregate_budget_refuses_before_native_replay(retained, monkeypatch):
    _, data, pins, manifest, raw = retained
    monkeypatch.setattr(bundle, "MAX_AGGREGATE", 1)
    with pytest.raises(ValueError, match="budget"):
        bundle.build(data, pins, authorized=True)
    with pytest.raises(ValueError):
        bundle.open_package(raw, manifest["sha256"], authorized=True)


def test_replay_receipt_reseal_cannot_authorize_release(retained):
    root, _, _, manifest, raw = retained
    value = bundle.replay(root, raw, manifest["sha256"], authorized=True)
    bad = reseal(value, lambda p: p.update(deployment_authorized=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        bundle.verify(bad, bad["sha256"], root, raw, manifest["sha256"], authorized=True)


def write_inputs(directory, data):
    directory.mkdir()
    for name, raw in data.items():
        (directory / name).write_bytes(raw)


@pytest.mark.parametrize("mode", ["extra", "symlink", "directory", "missing"])
def test_exact_private_input_directory(retained, tmp_path, mode):
    _, data, _, _, _ = retained
    root = tmp_path / "input"
    write_inputs(root, data)
    if mode == "extra":
        (root / "unexpected.json").write_text("{}")
    elif mode == "symlink":
        (root / "run.json").unlink()
        (root / "run.json").symlink_to(root / "jobs.json")
    elif mode == "directory":
        (root / "run.json").unlink()
        (root / "run.json").mkdir()
    else:
        (root / "run.json").unlink()
    with pytest.raises((OSError, ValueError)):
        bundle._read_directory(root)


def test_private_replay_cli_build_and_verify(retained, tmp_path, capsys):
    root, data, pins, manifest, raw = retained
    directory = tmp_path / "input"
    write_inputs(directory, data)
    pins_path = tmp_path / "pins.json"
    gate.write_json(pins_path, pins)
    package = tmp_path / "package.zip"
    flags = ["--directory", str(directory), "--semantic-pins", str(pins_path),
             "--confirm-private-custody"]
    assert bundle.main(["build", *flags, "--output", str(package)]) == 0
    assert package.read_bytes() == raw
    assert capsys.readouterr().out.splitlines() == [manifest["sha256"], hashlib.sha256(raw).hexdigest()]
    assert bundle.main(["build", *flags, "--output", str(package)]) == 2
    assert bundle.main(["build", *flags, "--output", str(directory / "forbidden.zip")]) == 2
    flags = ["--repository", str(root), "--package", str(package),
             "--manifest-sha256", manifest["sha256"], "--package-sha256", hashlib.sha256(raw).hexdigest(),
             "--confirm-private-custody"]
    out = tmp_path / "report.json"
    assert bundle.main(["replay", *flags, "--output", str(out)]) == 0
    value = gate.read_json(out)
    verified = tmp_path / "verified.json"
    assert bundle.main(["verify", *flags, "--report", str(out), "--report-sha256", value["sha256"],
                        "--output", str(verified)]) == 0
    assert gate.read_json(verified) == value
    assert bundle.main(["replay", *flags, "--output", str(out)]) == 2
    assert bundle.main(["replay", *flags, "--output", str(root / "forbidden.json")]) == 2
    assert str(root) not in capsys.readouterr().out



def with_provenance(prepared):
    plan, plan_pin, value = fixture_export(prepared)
    receipt = exporter.assess(plan, plan_pin, value, exporter.input_pin(value))
    projected = receipt["payload"]["normalized_native_inputs"]
    native = list(prepared)
    native[10:13] = [projected[key] for key in ("run", "jobs", "artifacts")]
    data, pins = members(native)
    data[bundle.CI_EXPORT_NAMES[0]] = gate.canonical(value)
    data[bundle.CI_EXPORT_NAMES[1]] = gate.canonical(receipt)
    pins[bundle.CI_EXPORT_PINS[0]] = exporter.input_pin(value)
    pins[bundle.CI_EXPORT_PINS[1]] = receipt["sha256"]
    return data, pins


def test_replay_package_preserves_ci_export_provenance(prepared):
    data, pins = with_provenance(prepared)
    manifest, raw = bundle.build(data, pins, authorized=True)
    p = bundle.replay(prepared[0], raw, manifest["sha256"], authorized=True)["payload"]
    assert p["ci_export_provenance_replayed"]
    assert p["ci_export_observation_sha256"] == pins[bundle.CI_EXPORT_PINS[1]]
    assert p["retained_observation_reproduced"]
    assert p["reported_observation_complete"]


def test_missing_optional_provenance_still_reports_no_replay(retained):
    root, _, _, manifest, raw = retained
    p = bundle.replay(root, raw, manifest["sha256"], authorized=True)["payload"]
    assert p["ci_export_provenance_replayed"] is False
    assert p["ci_export_observation_sha256"] is None


@pytest.mark.parametrize("index", [0, 1])
def test_provenance_pair_and_both_independent_pins_required(prepared, index):
    data, pins = with_provenance(prepared)
    changed = dict(data)
    del changed[bundle.CI_EXPORT_NAMES[index]]
    with pytest.raises(ValueError, match="exact pair"):
        bundle.build(changed, pins, authorized=True)
    with pytest.raises(ValueError):
        bundle.build(data, dict(pins, **{bundle.CI_EXPORT_PINS[index]: "f"*64}), authorized=True)


def test_native_input_must_match_replayed_export(prepared):
    data, pins = with_provenance(prepared)
    run = bundle._json(data["run.json"])
    run.update(status="queued", conclusion=None)
    data["run.json"] = gate.canonical(run)
    with pytest.raises(ValueError, match="native input differs"):
        bundle.build(data, pins, authorized=True)


def test_changed_provenance_cannot_be_resealed_to_bypass_replay(prepared):
    data, pins = with_provenance(prepared)
    prior = bundle._json(data[bundle.CI_EXPORT_NAMES[1]])
    bad = reseal(prior, lambda p: p.update(provider_exports_authenticated=True))
    data[bundle.CI_EXPORT_NAMES[1]] = gate.canonical(bad)
    pins[bundle.CI_EXPORT_PINS[1]] = bad["sha256"]
    with pytest.raises(ValueError, match="does not reproduce"):
        bundle.build(data, pins, authorized=True)


@pytest.mark.parametrize("name", list(bundle.ARCHIVES))
def test_supplied_archive_digest_must_match_before_packaging(retained, name):
    _, data, pins, _, _ = retained
    data = dict(data)
    data[name] += b"alteration"
    with pytest.raises(ValueError, match="provider digest"):
        bundle.build(data, pins, authorized=True)



def test_build_from_ci_export_derives_inputs_without_mutating_operator_files(prepared):
    data, pins = with_provenance(prepared)
    expected = bundle.build(data, pins, authorized=True)
    stripped = {k: v for k, v in data.items() if k not in ("run.json", "jobs.json", "artifacts.json")}
    assert bundle.build_from_ci_export(stripped, pins, authorized=True) == expected
    assert set(stripped) == set(data) - {"run.json", "jobs.json", "artifacts.json"}


@pytest.mark.parametrize("name", ["run.json", "jobs.json", "artifacts.json"])
def test_build_from_ci_export_refuses_to_replace_native_input(prepared, name):
    data, pins = with_provenance(prepared)
    for generated in ("run.json", "jobs.json", "artifacts.json"):
        if generated != name:
            del data[generated]
    with pytest.raises(ValueError, match="forbids preexisting"):
        bundle.build_from_ci_export(data, pins, authorized=True)


def test_build_from_ci_export_requires_private_authorization(prepared):
    data, pins = with_provenance(prepared)
    for name in ("run.json", "jobs.json", "artifacts.json"):
        del data[name]
    with pytest.raises(ValueError, match="authorization"):
        bundle.build_from_ci_export(data, pins)


def test_build_from_ci_export_refuses_unstable_metadata(prepared):
    plan, plan_pin, value = fixture_export(prepared)
    value["before"]["run"].update(status="in_progress", conclusion=None)
    receipt = exporter.assess(plan, plan_pin, value, exporter.input_pin(value))
    data, pins = members(prepared, prior=False)
    for name in ("run.json", "jobs.json", "artifacts.json"):
        del data[name]
    data[bundle.CI_EXPORT_NAMES[0]] = gate.canonical(value)
    data[bundle.CI_EXPORT_NAMES[1]] = gate.canonical(receipt)
    pins[bundle.CI_EXPORT_PINS[0]] = exporter.input_pin(value)
    pins[bundle.CI_EXPORT_PINS[1]] = receipt["sha256"]
    with pytest.raises(ValueError, match="no consistent native inputs"):
        bundle.build_from_ci_export(data, pins, authorized=True)


def test_cli_build_from_ci_export_does_not_materialize_unrequested_files(prepared, tmp_path, capsys):
    data, pins = with_provenance(prepared)
    expected = bundle.build(data, pins, authorized=True)
    for name in ("run.json", "jobs.json", "artifacts.json"):
        del data[name]
    directory = tmp_path / "source"
    write_inputs(directory, data)
    pins_path = tmp_path / "pins.json"
    gate.write_json(pins_path, pins)
    target = tmp_path / "package.zip"
    assert bundle.main(["build-from-ci-export", "--directory", str(directory),
                        "--semantic-pins", str(pins_path), "--output", str(target),
                        "--confirm-private-custody"]) == 0
    assert target.read_bytes() == expected[1]
    assert set(p.name for p in directory.iterdir()) == set(data)
    assert capsys.readouterr().out.splitlines() == [expected[0]["sha256"], bundle._sha(expected[1])]


def test_bounded_file_read_preserves_ordinary_bytes(tmp_path):
    member = tmp_path / "member"
    member.write_bytes(b"synthetic evidence")
    expected = member.read_bytes()
    assert bundle._read_regular(member, len(expected)) == expected
    for limit in (0, len(expected) - 1, True):
        with pytest.raises(gate.GateError, match="size or type"):
            bundle._read_regular(member, limit)


def test_file_reader_refuses_same_length_replacement_between_lstat_and_open(tmp_path, monkeypatch):
    member = tmp_path / "member"
    replacement = tmp_path / "replacement"
    member.write_bytes(b"same")
    replacement.write_bytes(b"same")
    real_open = os.open
    observed = []

    def interrupted(path, flags, *args, **kwargs):
        if os.fspath(path) == str(member):
            observed.append(True)
            replacement.replace(member)
        return real_open(path, flags, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(bundle.os, "open", interrupted)
        with pytest.raises(gate.GateError, match="changed during open"):
            bundle._read_regular(member, 4)
    assert observed == [True]


@pytest.mark.parametrize("kind", ["rewrite", "replace", "unlink", "relink"])
def test_file_reader_refuses_observed_mutation_at_final_descriptor_check(tmp_path, monkeypatch, kind):
    member = tmp_path / "member"
    member.write_bytes(b"abcd")
    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"abcd")
    real_fstat = os.fstat
    initial = member.stat()
    visits = []

    def interrupted(fd):
        info = real_fstat(fd)
        if (info.st_dev, info.st_ino) == (initial.st_dev, initial.st_ino):
            visits.append(True)
            if len(visits) == 2:
                try:
                    if kind == "rewrite":
                        member.write_bytes(b"wxyz")
                        os.utime(member, ns=(initial.st_atime_ns, initial.st_mtime_ns + 2_000_000_000))
                    elif kind == "replace":
                        replacement.replace(member)
                    elif kind == "unlink":
                        member.unlink()
                    else:
                        os.link(member, tmp_path / "alias")
                except OSError:
                    pytest.skip("filesystem does not permit the selected concurrent mutation")
                return real_fstat(fd)
        return info

    with monkeypatch.context() as m:
        m.setattr(bundle.os, "fstat", interrupted)
        with pytest.raises(gate.GateError, match="changed|unavailable"):
            bundle._read_regular(member, 4)
    assert len(visits) == 2


def test_file_reader_refuses_symbolic_link(tmp_path):
    member = tmp_path / "member"
    target = tmp_path / "target"
    target.write_bytes(b"abcd")
    try:
        member.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("symlink support required")
    with pytest.raises(gate.GateError, match="regular private replay file"):
        bundle._read_regular(member, 4)


def test_file_reader_refuses_nonregular_file_before_open(tmp_path, monkeypatch):
    real_open = os.open
    def guarded(path, *args, **kwargs):
        if os.fspath(path) == str(tmp_path):
            pytest.fail("opened a directory as private replay evidence")
        return real_open(path, *args, **kwargs)
    with monkeypatch.context() as m:
        m.setattr(bundle.os, "open", guarded)
        with pytest.raises(gate.GateError, match="regular private replay file"):
            bundle._read_regular(tmp_path, 4)


def test_descriptor_is_closed_if_binary_stream_creation_fails(tmp_path, monkeypatch):
    member = tmp_path / "member"
    member.write_bytes(b"abcd")
    leaked = []

    def unavailable(fd, mode):
        leaked.append(fd)
        raise OSError("synthetic stream creation failure")

    with monkeypatch.context() as m:
        m.setattr(bundle.os, "fdopen", unavailable)
        with pytest.raises(gate.GateError, match="unavailable"):
            bundle._read_regular(member, 4)
    assert len(leaked) == 1
    with pytest.raises(OSError):
        os.fstat(leaked[0])


@pytest.mark.parametrize("from_ci_export", [False, True])
def test_shared_directory_reader_preserves_exact_ordinary_roster(tmp_path, from_ci_export):
    generated = {"run.json", "jobs.json", "artifacts.json"}
    names = (set(bundle.JSON_NAMES) - generated | set(bundle.CI_EXPORT_NAMES)
             if from_ci_export else set(bundle.JSON_NAMES))
    expected = {name: b'{"synthetic":true}' for name in names}
    for name, raw in expected.items():
        (tmp_path / name).write_bytes(raw)
    assert bundle._read_directory(tmp_path, from_ci_export=from_ci_export) == expected


@pytest.mark.parametrize("from_ci_export", [False, True])
@pytest.mark.parametrize("kind", ["extra", "removed", "replace", "rewrite"])
def test_shared_directory_reader_rejects_observed_roster_mutation(tmp_path, monkeypatch,
                                                                  from_ci_export, kind):
    generated = {"run.json", "jobs.json", "artifacts.json"}
    names = sorted(set(bundle.JSON_NAMES) - generated | set(bundle.CI_EXPORT_NAMES)
                   if from_ci_export else set(bundle.JSON_NAMES))
    for name in names:
        (tmp_path / name).write_bytes(b"abcd")
    first = tmp_path / names[0]
    last = tmp_path / names[-1]
    original = bundle._read_regular
    changes = []

    def interrupted(path, maximum):
        raw = original(path, maximum)
        if path == last:
            changes.append(kind)
            if kind == "extra":
                (tmp_path / "extra.json").write_bytes(b"{}")
            elif kind == "removed":
                first.unlink()
            elif kind == "replace":
                replacement = tmp_path / "temporary"
                replacement.write_bytes(b"abcd")
                replacement.replace(first)
            else:
                initial = first.stat()
                first.write_bytes(b"wxyz")
                os.utime(first, ns=(initial.st_atime_ns, initial.st_mtime_ns + 2_000_000_000))
        return raw

    monkeypatch.setattr(bundle, "_read_regular", interrupted)
    with pytest.raises(gate.GateError):
        bundle._read_directory(tmp_path, from_ci_export=from_ci_export)
    assert changes == [kind]


def test_directory_discovery_requires_a_finite_limit_and_refuses_excess(tmp_path):
    with pytest.raises(gate.GateError, match="bounded"):
        bundle._capture_directory(tmp_path, label="synthetic")
    (tmp_path / "a").write_bytes(b"a")
    (tmp_path / "b").write_bytes(b"b")
    with pytest.raises(gate.GateError, match="unexpected"):
        bundle._capture_directory(tmp_path, label="synthetic", maximum_members=1)
    with pytest.raises(gate.GateError, match="duplicate declared"):
        bundle._capture_directory(tmp_path, ["a", "a"], label="synthetic")


def test_directory_discovery_refuses_special_files(tmp_path):
    if not hasattr(os, "mkfifo"):
        pytest.skip("FIFO creation not supported")
    try:
        os.mkfifo(tmp_path / "fifo")
    except OSError:
        pytest.skip("FIFO creation not permitted")
    with pytest.raises(gate.GateError, match="member type"):
        bundle._capture_directory(tmp_path, label="synthetic", maximum_members=1)


@pytest.mark.parametrize("grow", [False, True])
def test_private_file_reader_allocates_from_observed_size(tmp_path, monkeypatch, grow):
    member = tmp_path / "member"
    member.write_bytes(b"abcd")
    real_fdopen = os.fdopen
    requested = []

    class ReadObserver:
        def __init__(self, handle):
            self.handle = handle

        def __enter__(self):
            self.handle.__enter__()
            return self

        def __exit__(self, *exc):
            return self.handle.__exit__(*exc)

        def fileno(self):
            return self.handle.fileno()

        def read(self, size):
            requested.append(size)
            if grow:
                with member.open("ab") as writer:
                    writer.write(b"more evidence")
            return self.handle.read(size)

    with monkeypatch.context() as m:
        m.setattr(bundle.os, "fdopen", lambda fd, mode: ReadObserver(real_fdopen(fd, mode)))
        if grow:
            with pytest.raises(gate.GateError, match="changed or exceeds limit"):
                bundle._read_regular(member, 1024 * 1024)
        else:
            assert bundle._read_regular(member, 1024 * 1024) == b"abcd"
    assert requested == [5]


def test_directory_member_limit_stops_stream_and_closes_iterator(tmp_path, monkeypatch):
    (tmp_path / "a").write_bytes(b"a")
    (tmp_path / "b").write_bytes(b"b")
    with os.scandir(tmp_path) as original:
        real_entries = list(original)
    visits = []
    closed = []

    class ObservedScan:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            closed.append(True)

        def __iter__(self):
            for entry in real_entries:
                visits.append(entry.name)
                yield entry
            pytest.fail("directory traversal continued after the first excess member")

    with monkeypatch.context() as m:
        m.setattr(bundle.os, "scandir", lambda path: ObservedScan())
        with pytest.raises(gate.GateError, match="unexpected"):
            bundle._capture_directory(tmp_path, label="synthetic", maximum_members=1)
    assert len(visits) == 2
    assert closed == [True]


@pytest.mark.parametrize("delta", [-1, 1])
def test_complete_archive_size_roster_checked_before_any_payload_read(retained, monkeypatch, delta):
    _, data, _, manifest, _ = retained
    last = sorted(data)[-1]
    broken = dict(data)
    broken[last] = data[last][:-1] if delta < 0 else data[last] + b" "
    raw = pack([(bundle.MANIFEST_NAME, gate.canonical(manifest)), *sorted(broken.items())])
    original = bundle._read_entry
    seen = []

    def spy(archive, entry, maximum, raw):
        seen.append(entry.filename)
        assert entry.filename == bundle.MANIFEST_NAME, "inconsistent roster reached a payload read"
        return original(archive, entry, maximum, raw)

    monkeypatch.setattr(bundle, "_read_entry", spy)
    with pytest.raises(gate.GateError, match="invalid private replay package") as error:
        bundle.open_package(raw, manifest["sha256"], authorized=True)
    # ZIP consumers deliberately wrap native validation errors. Check the
    # specific underlying refusal rather than accepting any archive failure.
    assert isinstance(error.value.__cause__, gate.GateError)
    assert str(error.value.__cause__) == "archive member size differs from manifest"
    assert seen == [bundle.MANIFEST_NAME]


@pytest.mark.parametrize("kind", ["oversized", "empty", "bytearray", "text"])
def test_replay_bounds_raw_input_before_optional_package_hash(monkeypatch, kind):
    monkeypatch.setattr(bundle, "MAX_PACKAGE", 4)
    raw = {"oversized": b"12345", "empty": b"", "bytearray": bytearray(b"1234"),
           "text": "1234"}[kind]
    monkeypatch.setattr(bundle, "_sha", lambda *a: pytest.fail("invalid package was hashed"))
    monkeypatch.setattr(bundle, "open_package", lambda *a, **k: pytest.fail("invalid package opened"))
    with pytest.raises(gate.GateError, match="bounded private replay package"):
        bundle.replay("unused", raw, "a"*64, authorized=True, expected_package_sha256="b"*64)
