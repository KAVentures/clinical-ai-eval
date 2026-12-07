"""Synthetic approved dependency archive and stopped-installation tests."""
import base64
import csv
import hashlib
import io
import os
import re
import zipfile

import pytest

from tools import issue160_dependency_payload as dep
from tools import issue160_release_payload as app

ERRORS = (dep.DependencyError, app.PayloadError)


def make_wheel(root, name, files, *, pure=True, version="1.0", extras=(), mutate_record=None):
    info = name + "-" + version + ".dist-info"
    path = root / (name + "-" + version + "-py3-none-any.whl")
    files = dict(files)
    files[info + "/METADATA"] = ("Metadata-Version: 2.1\nName: " + name + "\nVersion: " + version + "\n").encode()
    files[info + "/WHEEL"] = ("Wheel-Version: 1.0\nRoot-Is-Purelib: " + str(pure).lower() + "\n").encode()
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    for key, raw in sorted(files.items()):
        digest = base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).decode().rstrip("=")
        writer.writerow((key, "sha256=" + digest, str(len(raw))))
    writer.writerow((info + "/RECORD", "", ""))
    record = buf.getvalue().encode()
    files[info + "/RECORD"] = mutate_record(record) if mutate_record else record
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for key, raw in files.items():
            archive.writestr(key, raw)
        for key, raw in extras:
            archive.writestr(key, raw)
    raw = path.read_bytes()
    return path, {"name": re.sub(r"[-_.]+", "-", name).lower(), "version": version,
                  "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}, files


def inspected(root, name, files, **kwargs):
    path, record, _ = make_wheel(root, name, files, **kwargs)
    return dep.inspect_distribution(path, record)


def fixture(tmp_path):
    a = make_wheel(tmp_path, "clinical_ai_eval", {
        "caeval/__init__.py": b"raise RuntimeError('do not import')\n",
        "shared/first.py": b"first\n",
        "clinical_ai_eval-1.0.data/purelib/relocated.py": b"relocated\n",
    })
    b = make_wheel(tmp_path, "fixture_dependency", {
        "shared/second.py": b"second\n", "fixture_dependency/core.so": b"synthetic native bytes",
        "fixture_dependency-1.0.data/platlib/fixture_dependency/extra.so": b"relocated native bytes",
        "fixture_dependency-1.0.data/scripts/fixture-tool": b"#!python\n",
        "fixture_dependency-1.0.data/headers/fixture.h": b"header\n",
        "fixture_dependency-1.0.data/data/share/fixture": b"data\n",
        "approved-hook.pth": b"synthetic hook not executed\n",
    }, pure=False, extras=[("fixture_dependency/", b"")])
    dists = [dep.inspect_distribution(path, record) for path, record, files in (a, b)]
    site = tmp_path / "site-packages"
    site.mkdir()
    for dist, (_, _, files) in zip(dists, (a, b)):
        for row in dist["files"]:
            name = row["installed_path"]
            if name is None:
                continue
            target = site / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(files[row["wheel_path"]])
        (site / dist["dist_info"] / "RECORD").write_bytes(b"rewritten install record")
        (site / dist["dist_info"] / "INSTALLER").write_bytes(b"pip\n")
    (site / "pip").mkdir()
    (site / "pip/unknown.py").write_bytes(b"not read or verified")
    (site / "distutils-precedence.pth").write_bytes(b"not read or verified")
    cache = site / "caeval/__pycache__"
    cache.mkdir()
    (cache / "__init__.cpython-312.pyc").write_bytes(b"not read or verified")
    return site, dists


def test_exact_dependency_payload_and_limits(tmp_path):
    site, dists = fixture(tmp_path)
    rows, roots, outside = dep.compare_installed(site, dists)
    result = dep.summary(rows, roots, outside)
    assert result["approved_stable_site_payload_matches"] is True
    assert result["unverified_bootstrap_root_count"] == 2
    assert result["unverified_bytecode_count"] == 1
    assert result["unverified_installer_metadata_count"] == 4
    assert result["unverified_non_site_scheme_count"] == 3
    assert result["observed_startup_hook_count"] == 2
    assert all(result[k] is False for k in dep.FLAGS)
    assert {r["scheme"] for r in outside} == {"scripts", "headers", "data"}
    assert next(r for r in rows if r["path"] == "relocated.py")["wheel"]["scheme"] == "purelib"
    assert next(r for r in rows if r["path"] == "fixture_dependency/extra.so")["wheel"]["scheme"] == "platlib"
    assert all(r["installed"] is None for r in rows if r["state"].startswith("unverified_"))
    assert all(r["name"] != "unknown.py" for r in roots)


@pytest.mark.parametrize("name", ["caeval/__init__.py", "shared/first.py", "shared/second.py", "relocated.py",
                                  "fixture_dependency/core.so", "fixture_dependency/extra.so", "approved-hook.pth",
                                  "fixture_dependency-1.0.dist-info/METADATA"])
@pytest.mark.parametrize("mutation", ["missing", "modified"])
def test_every_stable_file_detects_change(tmp_path, name, mutation):
    site, dists = fixture(tmp_path)
    file = site / name
    if mutation == "missing":
        file.unlink()
    else:
        file.write_bytes(b"tamper")
    rows, roots, outside = dep.compare_installed(site, dists)
    assert not dep.summary(rows, roots, outside)["approved_stable_site_payload_matches"]
    assert next(r for r in rows if r["path"] == name)["state"] == (
        "missing_installed_file" if mutation == "missing" else "changed_installed_file")


@pytest.mark.parametrize("name", ["unexpected.py", "sitecustomize.py", "rogue.pth", "another_dist-1.0.dist-info", "usercustomize.pyc"])
def test_unowned_top_level_files(tmp_path, name):
    site, dists = fixture(tmp_path)
    (site / name).write_bytes(b"unapproved")
    rows, roots, outside = dep.compare_installed(site, dists)
    assert not dep.summary(rows, roots, outside)["approved_stable_site_payload_matches"]
    root = next(r for r in roots if r["name"] == name)
    assert root["state"] == "unexpected_unowned_root"
    assert root["startup_hook_name"] is (name.endswith(".pth") or name.startswith(("sitecustomize", "usercustomize")))


@pytest.mark.parametrize("name", ["shared/rogue.py", "fixture_dependency/rogue.so", "caeval/rogue.pyc",
                                  "fixture_dependency-1.0.dist-info/unexpected"])
def test_unowned_inside_approved_namespace(tmp_path, name):
    site, dists = fixture(tmp_path)
    (site / name).write_bytes(b"unapproved")
    rows, roots, outside = dep.compare_installed(site, dists)
    assert not dep.summary(rows, roots, outside)["approved_stable_site_payload_matches"]
    assert next(r for r in rows if r["path"] == name)["state"] == "unexpected_installed_file"


def test_rewritten_record_must_exist(tmp_path):
    site, dists = fixture(tmp_path)
    path = "fixture_dependency-1.0.dist-info/RECORD"
    (site / path).unlink()
    rows, roots, outside = dep.compare_installed(site, dists)
    assert not dep.summary(rows, roots, outside)["approved_stable_site_payload_matches"]
    assert next(r for r in rows if r["path"] == path)["state"] == "missing_installed_file"


@pytest.mark.parametrize("first,second", [("shared/a.py", "shared/a.py"), ("shared/A.py", "shared/a.py"),
                                        ("Shared/a.py", "shared/b.py"), ("shared", "shared/a.py")])
def test_cross_distribution_collisions(tmp_path, first, second):
    a = inspected(tmp_path, "first", {first: b"one"})
    b = inspected(tmp_path, "second", {second: b"two"})
    with pytest.raises(ERRORS):
        dep.combine([a, b])


@pytest.mark.parametrize("names", [("x.py", "fixture-1.0.data/purelib/x.py"),
                                  ("fixture-1.0.data/purelib/x.py", "fixture-1.0.data/platlib/x.py"),
                                  ("X/a.py", "fixture-1.0.data/purelib/x/b.py")])
def test_relocated_path_collisions(tmp_path, names):
    path, record, _ = make_wheel(tmp_path, "fixture", {name: b"x" for name in names})
    with pytest.raises(ERRORS):
        dep.inspect_distribution(path, record)


@pytest.mark.parametrize("name", ["../escape", "bad\\path", "other-1.0.dist-info/anything", "other-1.0.data/purelib/x.py",
                                  "fixture-1.0.data/unknown/x.py", "fixture-1.0.data/purelib/fake-1.0.dist-info/METADATA",
                                  "fixture-1.0.data/purelib/fake-1.0.DIST-INFO/METADATA", "fixture-1.0.data/purelib"])
def test_invalid_wheel_names_or_schemes(tmp_path, name):
    path, record, _ = make_wheel(tmp_path, "fixture", {name: b"x"})
    with pytest.raises(ERRORS):
        dep.inspect_distribution(path, record)


@pytest.mark.parametrize("mutator", [lambda r: r.replace(b"sha256=", b"md5=", 1), lambda r: r.split(b"\n", 1)[1],
                                    lambda r: r + r.splitlines(keepends=True)[0], lambda r: r.replace(b"RECORD,,", b"RECORD,x,1")])
def test_record_cannot_be_substituted(tmp_path, mutator):
    path, record, _ = make_wheel(tmp_path, "fixture", {"x.py": b"x"}, mutate_record=mutator)
    with pytest.raises(ERRORS):
        dep.inspect_distribution(path, record)


@pytest.mark.parametrize("field,value", [("name", "elsewhere"), ("version", "2.0"), ("sha256", "0" * 64), ("bytes", 1), ("bytes", True)])
def test_approved_identity_exact(tmp_path, field, value):
    path, record, _ = make_wheel(tmp_path, "fixture", {"x.py": b"x"})
    record[field] = value
    with pytest.raises(ERRORS):
        dep.inspect_distribution(path, record)


@pytest.mark.skipif(os.name == "nt", reason="POSIX link permissions")
@pytest.mark.parametrize("mutation", ["file_symlink", "directory_symlink", "hardlink", "fifo", "unowned_symlink"])
def test_unsafe_installed_entries(tmp_path, mutation):
    site, dists = fixture(tmp_path)
    foreign = tmp_path / "foreign"
    foreign.write_bytes(b"foreign")
    file = site / "shared/first.py"
    if mutation == "file_symlink":
        file.unlink()
        file.symlink_to(foreign)
    elif mutation == "hardlink":
        file.unlink()
        os.link(foreign, file)
    elif mutation == "directory_symlink":
        (site / "shared/link").symlink_to(tmp_path, target_is_directory=True)
    elif mutation == "unowned_symlink":
        (site / "unowned").symlink_to(foreign)
    else:
        file.unlink()
        os.mkfifo(file)
    with pytest.raises(ERRORS + (OSError,)):
        dep.compare_installed(site, dists)


def test_expansion_and_file_limits(tmp_path, monkeypatch):
    path, record, _ = make_wheel(tmp_path, "fixture", {"x.py": b"1234"})
    with monkeypatch.context() as m:
        m.setattr(dep, "MAX_FILE_BYTES", 2)
        with pytest.raises(ERRORS):
            dep.inspect_distribution(path, record)
    with monkeypatch.context() as m:
        m.setattr(dep, "MAX_FILES_PER_WHEEL", 2)
        with pytest.raises(ERRORS):
            dep.inspect_distribution(path, record)
    site, dists = fixture(tmp_path)
    with monkeypatch.context() as m:
        m.setattr(dep, "MAX_FILES", 2)
        with pytest.raises(ERRORS):
            dep.compare_installed(site, dists)


def test_wheel_only_has_no_installed_conclusion(tmp_path):
    _, dists = fixture(tmp_path)
    _, _, outside = dep.combine(dists)
    result = dep.summary(None, None, outside)
    assert result["approved_stable_site_payload_matches"] is None
    assert result["unverified_bootstrap_root_count"] is None
    assert result["unverified_non_site_scheme_count"] == 3
    assert all(result[k] is False for k in dep.FLAGS)


def test_dependency_wheel_roster_preflight_before_zipfile(tmp_path, monkeypatch):
    path, record, _ = make_wheel(tmp_path, "fixture", {"x.py": b"fixture"})
    monkeypatch.setattr(dep, "MAX_FILES_PER_WHEEL", 1)
    monkeypatch.setattr(zipfile, "ZipFile", lambda *a, **k: pytest.fail("unbounded wheel parsed"))
    with pytest.raises(ERRORS):
        dep.inspect_distribution(path, record)


@pytest.mark.parametrize("kind", ["replace", "rewrite", "unlink", "hardlink"])
def test_dependency_wheel_refuses_observed_mutation_after_hash(tmp_path, monkeypatch, kind):
    path, record, _ = make_wheel(tmp_path, "fixture", {"x.py": b"fixture"})
    original = dep.gate.preflight_zip_file

    def interrupted(handle, size, maximum):
        result = original(handle, size, maximum)
        if kind == "replace":
            replacement = tmp_path / "replacement"
            replacement.write_bytes(path.read_bytes())
            replacement.replace(path)
        elif kind == "rewrite":
            before = path.stat()
            path.write_bytes(path.read_bytes())
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns + 2_000_000_000))
        elif kind == "unlink":
            path.unlink()
        else:
            os.link(path, tmp_path / "alias")
        return result

    monkeypatch.setattr(dep.gate, "preflight_zip_file", interrupted)
    with pytest.raises(ERRORS + (OSError,)):
        dep.inspect_distribution(path, record)


@pytest.mark.parametrize("kind", ["late_symlink", "late_alias", "namespace", "expanded", "metadata"])
def test_complete_dependency_roster_checked_before_decompression(tmp_path, monkeypatch, kind):
    files = {"first.py": b"fixture", "package/second.py": b"fixture"}
    extras = []
    if kind == "late_symlink":
        entry = zipfile.ZipInfo("late.py")
        entry.create_system = 3
        entry.external_attr = 0o120777 << 16
        extras = [(entry, b"target")]
    elif kind == "late_alias":
        extras = [("FIRST.py", b"fixture")]
    elif kind == "namespace":
        extras = [("first.py/child.py", b"fixture")]
    elif kind == "expanded":
        files["large.py"] = b"x" * 10000
    path, record, _ = make_wheel(tmp_path, "fixture", files, extras=extras)
    if kind == "expanded":
        monkeypatch.setattr(dep, "MAX_TOTAL_BYTES", max(path.stat().st_size, 2000))
    elif kind == "metadata":
        monkeypatch.setattr(dep, "MAX_METADATA_BYTES", 1)
    monkeypatch.setattr(zipfile.ZipFile, "open", lambda *a, **k: pytest.fail("invalid roster decompressed"))
    with pytest.raises(ERRORS):
        dep.inspect_distribution(path, record)


def test_dependency_stream_preserves_empty_and_large_member_hashes(tmp_path):
    files = {"fixture/empty.py": b"", "fixture/large.py": b"x" * 300000}
    path, record, _ = make_wheel(tmp_path, "fixture", files, extras=[("fixture/", b"")])
    result = dep.inspect_distribution(path, record)
    rows = {row["wheel_path"]: row for row in result["files"]}
    for name, raw in files.items():
        assert rows[name]["bytes"] == len(raw)
        assert rows[name]["sha256"] == hashlib.sha256(raw).hexdigest()


def test_explicit_directory_cannot_hide_nonempty_compressed_stream(tmp_path):
    import struct
    path, record, _ = make_wheel(tmp_path, "fixture", {"x.py": b"ok"},
                                 extras=[("hidden/", b"secret")])
    data = bytearray(path.read_bytes())
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entry = archive.getinfo("hidden/")
        offset, central = entry.header_offset, archive.start_dir
        while data[central:central + 4] == b"PK\x01\x02":
            name, extra, comment = struct.unpack_from("<HHH", data, central + 28)
            if data[central + 46:central + 46 + name] == b"hidden/":
                break
            central += 46 + name + extra + comment
    for pos in (offset + 14, offset + 22, central + 16, central + 24):
        struct.pack_into("<L", data, pos, 0)
    path.write_bytes(data)
    record["sha256"] = hashlib.sha256(data).hexdigest()
    with pytest.raises(ERRORS):
        dep.inspect_distribution(path, record)


def test_dependency_preflights_late_local_header_before_hashing(tmp_path, monkeypatch):
    import struct
    path, record, _ = make_wheel(tmp_path, "fixture", {"x.py": b"synthetic"})
    raw = bytearray(path.read_bytes())
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        late = archive.infolist()[-1].header_offset
    struct.pack_into("<L", raw, late + 14, 0)
    path.write_bytes(raw)
    record["sha256"] = hashlib.sha256(raw).hexdigest()

    def forbidden(*args, **kwargs):
        pytest.fail("invalid local layout reached member hashing")

    monkeypatch.setattr(app, "_wheel_member_hash", forbidden)
    with pytest.raises(ERRORS):
        dep.inspect_distribution(path, record)


@pytest.mark.parametrize("kind", ["rewrite", "replace", "remove", "extra", "unowned_root"])
def test_installed_dependency_refuses_observed_roster_mutation(tmp_path, monkeypatch, kind):
    site, dists = fixture(tmp_path)
    original = dep._file_hash
    calls = []

    def interrupted(path, remaining):
        result = original(path, remaining)
        calls.append(path)
        if len(calls) == 1:
            raw = path.read_bytes()
            if kind == "rewrite":
                path.write_bytes(b"x" * len(raw))
                os.utime(path, ns=(path.stat().st_atime_ns, path.stat().st_mtime_ns + 2_000_000_000))
            elif kind == "replace":
                target = tmp_path / "replacement"
                target.write_bytes(raw)
                target.replace(path)
            elif kind == "remove":
                path.unlink()
            elif kind == "extra":
                (site / "shared/late.py").write_bytes(b"synthetic")
            else:
                (site / "late-hook.pth").write_bytes(b"synthetic")
        return result

    monkeypatch.setattr(dep, "_file_hash", interrupted)
    with pytest.raises(ERRORS + (OSError,)):
        dep.compare_installed(site, dists)
    assert calls


def test_installed_dependency_preflights_all_stable_bytes_before_hash(tmp_path, monkeypatch):
    site, dists = fixture(tmp_path)
    expected, _, _ = dep.combine(dists)
    stable = [row["bytes"] for row in expected.values() if row["state"] == "stable_site_file"]
    monkeypatch.setattr(dep, "MAX_TOTAL_BYTES", sum(stable) - 1)
    # Isolate the installed byte denominator from the approved expansion cap.
    original = dep.combine
    def retained_combine(distributions):
        with monkeypatch.context() as m:
            m.setattr(dep, "MAX_TOTAL_BYTES", 4 * 1024**3)
            return original(distributions)
    monkeypatch.setattr(dep, "combine", retained_combine)
    monkeypatch.setattr(dep, "_file_hash",
                        lambda *a, **k: pytest.fail("over-budget installed bytes hashed"))
    with pytest.raises(ERRORS, match="aggregate byte budget"):
        dep.compare_installed(site, dists)


@pytest.mark.parametrize("dimension", ["files", "bytes"])
def test_remaining_bundle_budget_rejected_before_member_expansion(tmp_path, monkeypatch, dimension):
    path, record, files = make_wheel(tmp_path, "fixture", {
        "one.py": b"x" * 10000, "two.py": b"y" * 10000,
    })
    kwargs = ({"remaining_files": len(files) - 1} if dimension == "files" else
              {"remaining_bytes": sum(map(len, files.values())) - 1})
    monkeypatch.setattr(app, "_wheel_member_hash",
                        lambda *a, **k: pytest.fail("over-budget wheel expanded"))
    with pytest.raises(dep.DependencyError, match="remaining aggregate budget"):
        dep.inspect_distribution(path, record, **kwargs)


def test_exact_remaining_bundle_budget_preserves_wheel_receipt(tmp_path):
    path, record, files = make_wheel(tmp_path, "fixture", {"x.py": b"x" * 10000},
                                    extras=[("empty/", b"")])
    expected = dep.inspect_distribution(path, record)
    assert dep.inspect_distribution(path, record, remaining_files=len(files),
                                    remaining_bytes=sum(map(len, files.values()))) == expected


@pytest.mark.parametrize("kwargs", [{"remaining_files": True}, {"remaining_bytes": -1},
                                    {"remaining_files": 2}, {"remaining_bytes": 1.5}])
def test_invalid_or_impossible_remaining_budget_rejected_before_archive_open(monkeypatch, kwargs):
    monkeypatch.setattr(app, "_regular_open", lambda *a: pytest.fail("invalid budget opened archive"))
    with pytest.raises(dep.DependencyError, match="budget"):
        dep.inspect_distribution("unused.whl", {}, **kwargs)


@pytest.mark.parametrize("dimension", ["files", "bytes", "exact"])
def test_capture_passes_remaining_limits_to_every_wheel(tmp_path, monkeypatch, dimension):
    from tools import offline_release

    a = make_wheel(tmp_path, "first", {"a.py": b"x" * 10000})
    b = make_wheel(tmp_path, "second", {"b.py": b"y" * 20000, "c.py": b"z"})
    total_files = len(a[2]) + len(b[2])
    total_bytes = sum(len(raw) for wheel in (a, b) for raw in wheel[2].values())
    manifest = {"wheels": {wheel[0].name: wheel[1] for wheel in (a, b)},
                "source_commit": "a" * 40, "target": {}}
    monkeypatch.setattr(offline_release, "verify", lambda *a: manifest)
    monkeypatch.setattr(offline_release, "root", lambda *a: tmp_path)
    monkeypatch.setattr(dep, "MAX_FILES", total_files - (dimension == "files"))
    monkeypatch.setattr(dep, "MAX_TOTAL_BYTES", total_bytes - (dimension == "bytes"))
    original = app._wheel_member_hash
    seen = []

    def spy(archive, entry, *args, **kwargs):
        seen.append(entry.filename)
        return original(archive, entry, *args, **kwargs)

    monkeypatch.setattr(app, "_wheel_member_hash", spy)
    if dimension == "exact":
        result = dep.capture(tmp_path, "b" * 64)["payload"]
        assert sum(len(dist["files"]) for dist in result["distributions"]) == total_files
        assert sum(dist["expanded_bytes"] for dist in result["distributions"]) == total_bytes
        assert len(seen) == total_files
    else:
        with pytest.raises(dep.DependencyError, match="remaining aggregate budget"):
            dep.capture(tmp_path, "b" * 64)
        assert set(seen) == set(a[2])
