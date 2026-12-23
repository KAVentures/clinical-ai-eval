"""Portable approved wheelhouse tests with the original approval implementation."""
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import struct
import zipfile

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_wheelhouse_custody as custody
from tools import offline_release as release
from tests_unit.test_issue160_dependency_payload import make_wheel
from tests_unit.test_issue160_install_record_audit import prepared

SOURCE = "a" * 40
ERRORS = (ValueError, OSError)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


@pytest.fixture
def approved(tmp_path):
    bundle = tmp_path / "approved"
    bundle.mkdir()
    make_wheel(bundle, "clinical_ai_eval", {"caeval/__init__.py": b"raise RuntimeError('never import')\n"}, version="1.0")
    make_wheel(bundle, "fixture_dependency", {"fixture_dependency/core.so": b"synthetic native bytes"}, pure=False)
    pin = release.prepare(bundle, "1.0", SOURCE)["release_id"]
    return bundle, pin


def files(bundle):
    return {p.name: p.read_bytes() for p in bundle.iterdir()}


def write_zip(path, members, *, mutate=None, comment=b""):
    with zipfile.ZipFile(path, "w", allowZip64=False) as archive:
        archive.comment = comment
        for index, (name, raw) in enumerate(members):
            info = zipfile.ZipInfo(name, custody.STAMP)
            info.create_system = 3
            info.external_attr = custody.REGULAR_MODE << 16
            info.compress_type = zipfile.ZIP_STORED
            if mutate:
                mutate(index, info)
            archive.writestr(info, raw)
    return digest(path.read_bytes())


def pack(approved, tmp_path):
    bundle, pin = approved
    path = tmp_path / "portable.zip"
    return path, custody.pack(bundle, pin, path)


def test_exact_approved_bytes_and_deterministic_archive(approved, tmp_path):
    bundle, pin = approved
    before = files(bundle)
    path, report = pack(approved, tmp_path)
    another = tmp_path / "second.zip"
    assert custody.pack(bundle, pin, another) == report
    assert path.read_bytes() == another.read_bytes()
    payload = report["payload"]
    assert payload["release_id"] == pin
    assert payload["source_commit"] == SOURCE
    assert payload["wheel_count"] == 2
    assert payload["approved_wheelhouse_bytes_verified"] is True
    assert payload["archive_sha256"] == digest(path.read_bytes())
    assert payload["manifest"]["sha256"] == digest(before[release.MANIFEST])
    assert all(payload[k] is False for k in custody.FLAGS)
    assert files(bundle) == before
    assert str(bundle) not in gate.canonical(report).decode()
    assert custody.inspect(path, payload["archive_sha256"], pin) == report
    assert custody.verify(report, report["sha256"], path, payload["archive_sha256"], pin) == report
    restored = tmp_path / "restored"
    assert custody.inspect(path, payload["archive_sha256"], pin, restored) == report
    assert files(restored) == before
    assert release.verify(restored, pin) == release.verify(bundle, pin)
    if os.name == "posix":
        assert stat.S_IMODE(restored.stat().st_mode) == 0o700
        assert all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in restored.iterdir())
    assert all(p.stat().st_nlink == 1 for p in restored.iterdir())


def test_exact_manifest_bytes_preserved_even_if_semantics_equal(approved, tmp_path):
    bundle, pin = approved
    path, report = pack(approved, tmp_path)
    manifest = bundle / release.MANIFEST
    manifest.write_text(json.dumps(json.loads(manifest.read_text()), indent=2) + "\n")
    new = tmp_path / "formatted.zip"
    changed = custody.pack(bundle, pin, new)
    assert changed["payload"]["release_id"] == pin
    assert changed["payload"]["wheels"] == report["payload"]["wheels"]
    assert changed["payload"]["manifest"] != report["payload"]["manifest"]
    assert changed["payload"]["archive_sha256"] != report["payload"]["archive_sha256"]
    with pytest.raises(ValueError):
        custody.verify(report, report["sha256"], new, changed["payload"]["archive_sha256"], pin)


@pytest.mark.parametrize("mode", ["archive_pin", "release_pin", "bytes_changed", "old_report_pin"])
def test_independent_pins_and_tamper(approved, tmp_path, mode):
    bundle, pin = approved
    path, report = pack(approved, tmp_path)
    archive_pin = report["payload"]["archive_sha256"]
    if mode == "archive_pin":
        archive_pin = "0" * 64
    elif mode == "release_pin":
        pin = "0" * 64
    elif mode == "bytes_changed":
        path.write_bytes(path.read_bytes() + b"unexpected suffix")
    else:
        with pytest.raises(ValueError):
            custody.verify(report, "0" * 64, path, archive_pin, pin)
        return
    target = tmp_path / "failed-restore"
    with pytest.raises(ERRORS):
        custody.inspect(path, archive_pin, pin, target)
    assert not target.exists()


@pytest.mark.parametrize("flag", custody.FLAGS)
def test_resealed_overclaim_not_replayed(approved, tmp_path, flag):
    _, pin = approved
    path, report = pack(approved, tmp_path)
    forged = gate.seal(custody.SCHEMA, dict(report["payload"], **{flag: True}))
    with pytest.raises(ValueError):
        custody.verify(forged, forged["sha256"], path, report["payload"]["archive_sha256"], pin)


@pytest.mark.parametrize("change", ["missing_manifest", "missing_wheel", "extra_wheel", "extra_text", "duplicate", "case_alias",
                                    "unsorted", "absolute", "traversal", "backslash", "changed_wheel", "foreign_manifest"])
def test_provider_rehashed_archive_still_requires_exact_approved_roster(approved, tmp_path, change):
    bundle, pin = approved
    contents = sorted(files(bundle).items())
    wheel = next(item for item in contents if item[0].endswith(".whl"))
    if change == "missing_manifest":
        contents = [r for r in contents if r[0] != release.MANIFEST]
    elif change == "missing_wheel":
        contents.remove(wheel)
    elif change == "extra_wheel":
        contents.append(("rogue-1.0-py3-none-any.whl", b"extra"))
    elif change == "extra_text":
        contents.append(("private.txt", b"unexpected"))
    elif change == "duplicate":
        contents.append(wheel)
    elif change == "case_alias":
        contents.append((wheel[0].upper()[:-4] + ".whl", wheel[1]))
    elif change == "unsorted":
        contents.reverse()
    elif change in ("absolute", "traversal", "backslash"):
        prefix = {"absolute": "/tmp/", "traversal": "../", "backslash": "..\\"}[change]
        contents.append((prefix + wheel[0], b"bad"))
    elif change == "changed_wheel":
        contents = [(name, raw + b"tamper" if name == wheel[0] else raw) for name, raw in contents]
    else:
        other = dict(json.loads((bundle / release.MANIFEST).read_text()), source_commit="b" * 40)
        other["release_id"] = release.digest({k: v for k, v in other.items() if k != "release_id"})
        contents = [(name, release.canonical(other) if name == release.MANIFEST else raw) for name, raw in contents]
    path = tmp_path / "bad.zip"
    # The duplicate-name warning is not evidence that the file is accepted.
    if change == "duplicate":
        with pytest.warns(UserWarning):
            archive_pin = write_zip(path, sorted(contents))
    else:
        archive_pin = write_zip(path, contents if change == "unsorted" else sorted(contents))
    target = tmp_path / "must-not-exist"
    with pytest.raises(ERRORS):
        custody.inspect(path, archive_pin, pin, target)
    assert not target.exists()


@pytest.mark.parametrize("change", ["link", "directory", "compressed", "timestamp", "extra", "comment", "mode", "internal_attr"])
def test_archive_member_metadata_refused(approved, tmp_path, change):
    bundle, pin = approved
    def mutate(i, info):
        if i:
            return
        if change == "link":
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
        elif change == "directory":
            info.external_attr = (stat.S_IFDIR | 0o700) << 16
        elif change == "compressed":
            info.compress_type = zipfile.ZIP_DEFLATED
        elif change == "timestamp":
            info.date_time = (2026, 1, 1, 0, 0, 0)
        elif change == "extra":
            info.extra = b"\xfe\xca\x04\x00data"
        elif change == "comment":
            info.comment = b"hidden"
        elif change == "mode":
            info.external_attr = (stat.S_IFREG | 0o644) << 16
        else:
            info.internal_attr = 1
    path = tmp_path / "bad.zip"
    archive_pin = write_zip(path, sorted(files(bundle).items()), mutate=mutate)
    with pytest.raises(ERRORS):
        custody.inspect(path, archive_pin, pin)


@pytest.mark.parametrize("change", ["suffix", "preamble", "eocd_comment", "central_count", "central_size", "multidisk",
                                    "local_crc", "local_name", "local_extra", "hidden_gap", "wheel_crc"])
def test_raw_zip_boundary_adversaries(approved, tmp_path, change):
    _, pin = approved
    path, _ = pack(approved, tmp_path)
    raw = bytearray(path.read_bytes())
    end = len(raw) - custody.EOCD.size
    fields = list(custody.EOCD.unpack(raw[end:]))
    central = fields[6]
    if change == "suffix":
        raw += b"hidden"
    elif change == "preamble":
        raw = bytearray(b"hidden") + raw
    elif change == "eocd_comment":
        fields[7] = 4
        raw[end:] = custody.EOCD.pack(*fields) + b"hide"
    elif change == "central_count":
        fields[4] += 1
        raw[end:] = custody.EOCD.pack(*fields)
    elif change == "central_size":
        fields[5] += 1
        raw[end:] = custody.EOCD.pack(*fields)
    elif change == "multidisk":
        fields[1] = 1
        raw[end:] = custody.EOCD.pack(*fields)
    elif change == "local_crc":
        raw[14] ^= 1
    elif change == "local_name":
        raw[custody.LOCAL.size] ^= 1
    elif change == "local_extra":
        raw[28] = 1
    elif change == "hidden_gap":
        # Insert extra unreferenced bytes just before the central directory
        # and update its EOCD offset, leaving the central entries valid.
        fields[6] += 4
        raw[end:] = custody.EOCD.pack(*fields)
        raw[central:central] = b"hide"
    else:
        local = custody.LOCAL.unpack(raw[:custody.LOCAL.size])
        raw[custody.LOCAL.size + local[-2]] ^= 1
    path.write_bytes(raw)
    with pytest.raises(ERRORS):
        custody.inspect(path, digest(raw), pin)


@pytest.mark.parametrize("bound,value", [("MAX_ARCHIVE_BYTES", 16), ("MAX_WHEELHOUSE_BYTES", 8), ("MAX_CENTRAL_BYTES", 8)])
def test_portable_limits_are_not_silently_relaxed(approved, tmp_path, monkeypatch, bound, value):
    _, pin = approved
    path, report = pack(approved, tmp_path)
    monkeypatch.setattr(custody, bound, value)
    with pytest.raises(ERRORS):
        custody.inspect(path, report["payload"]["archive_sha256"], pin)


def test_missing_or_changed_bundle_refused_before_publish(approved, tmp_path):
    bundle, pin = approved
    wheel = next(bundle.glob("*.whl"))
    wheel.write_bytes(wheel.read_bytes() + b"modified")
    output = tmp_path / "not-published.zip"
    with pytest.raises(ERRORS):
        custody.pack(bundle, pin, output)
    assert not output.exists()
    assert not list(tmp_path.glob(".issue160-wheelhouse-*.zip"))


def test_existing_outputs_and_inside_bundle_refused(approved, tmp_path):
    bundle, pin = approved
    path, report = pack(approved, tmp_path)
    original = path.read_bytes()
    with pytest.raises(ERRORS):
        custody.pack(bundle, pin, path)
    with pytest.raises(ERRORS):
        custody.pack(bundle, pin, bundle / "unsafe.zip")
    existing = tmp_path / "existing"
    existing.mkdir()
    (existing / "keep").write_bytes(b"never replace")
    with pytest.raises(ERRORS):
        custody.inspect(path, report["payload"]["archive_sha256"], pin, existing)
    assert (existing / "keep").read_bytes() == b"never replace"
    assert path.read_bytes() == original


@pytest.mark.skipif(os.name != "posix", reason="POSIX link fixture")
@pytest.mark.parametrize("kind", ["symlink", "hardlink"])
def test_linked_archives_are_refused(approved, tmp_path, kind):
    _, pin = approved
    path, report = pack(approved, tmp_path)
    alias = tmp_path / "alias.zip"
    if kind == "symlink":
        alias.symlink_to(path)
    else:
        os.link(path, alias)
    with pytest.raises(ERRORS):
        custody.inspect(alias, report["payload"]["archive_sha256"], pin)


def test_restore_publication_failure_cleans_only_new_directory(approved, tmp_path, monkeypatch):
    _, pin = approved
    path, report = pack(approved, tmp_path)
    destination = tmp_path / "restore"
    protected = tmp_path / "other.txt"
    protected.write_bytes(b"untouched")
    original = os.link
    def fail(source, target, *args, **kwargs):
        if Path(target).parent == destination and Path(target).name == release.MANIFEST:
            raise OSError("synthetic publication failure")
        return original(source, target, *args, **kwargs)
    monkeypatch.setattr(os, "link", fail)
    with pytest.raises(OSError):
        custody.inspect(path, report["payload"]["archive_sha256"], pin, destination)
    assert not destination.exists()
    assert protected.read_bytes() == b"untouched"
    assert path.exists()


def test_cli_round_trip_and_exact_replay(approved, tmp_path):
    bundle, pin = approved
    archive = tmp_path / "archive.zip"
    out = tmp_path / "receipt.json"
    assert custody.main(["pack", "--bundle", str(bundle), "--approve-release", pin,
                         "--output-archive", str(archive), "--output-report", str(out)]) == 0
    report = gate.read_json(out)
    base = ["--archive", str(archive), "--archive-sha256", report["payload"]["archive_sha256"], "--approve-release", pin]
    inspected = tmp_path / "inspected.json"
    assert custody.main(["inspect", *base, "--output-report", str(inspected)]) == 0
    assert out.read_bytes() == inspected.read_bytes()
    restored = tmp_path / "restored"
    restore_report = tmp_path / "restored.json"
    assert custody.main(["restore", *base, "--destination", str(restored), "--output-report", str(restore_report)]) == 0
    assert files(restored) == files(bundle)
    verify_report = tmp_path / "verified.json"
    assert custody.main(["verify", *base, "--report", str(out), "--report-sha256", report["sha256"],
                         "--output-report", str(verify_report)]) == 0
    assert verify_report.read_bytes() == out.read_bytes()
    assert custody.main(["inspect", *base, "--output-report", str(out)]) == 2
    assert custody.main(["pack", "--bundle", str(bundle), "--approve-release", pin, "--output-archive", str(tmp_path / "bad.zip"),
                         "--output-report", str(bundle / "bad.json")]) == 2
    assert not (tmp_path / "bad.zip").exists()


def test_restored_wheelhouse_replays_installed_record_audit(prepared, tmp_path):
    from tools import issue160_install_record_audit as audit
    destination, _, _ = prepared
    bundle = destination.parent / "bundle"
    pin = release.prepare(bundle, "1.0", SOURCE)["release_id"]
    original = audit.capture(bundle, pin, destination)
    path = tmp_path / "approved-portable.zip"
    report = custody.pack(bundle, pin, path)
    restored = tmp_path / "restored-approved"
    custody.inspect(path, report["payload"]["archive_sha256"], pin, restored)
    assert audit.capture(restored, pin, destination) == original
    assert original["payload"]["selected_record_consistency_observed"] is True
