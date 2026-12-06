"""Synthetic wheel and stopped-installation tests; no candidate execution."""
import base64
import csv
import hashlib
import io
import os
from pathlib import Path
import sys
import zipfile

import pytest

from tools import issue160_release_payload as payload

DIST = "clinical_ai_eval-0.22.1.dist-info"
APP = {
    "caeval/__init__.py": b"# candidate bytes\n",
    "caeval/analysis.py": b"raise RuntimeError('must never import candidate')\n",
    "caeval/_data/selection_rules.yaml": b"rules: []\n",
    "caeval/_data/prompts/prompt.txt": b"A synthetic prompt\n",
    "caeval/_data/casepacks/patient/public_dev/demo.json": b"{}\n",
    "targets/__init__.py": b"# targets\n",
}
META = {DIST + "/METADATA": b"Metadata-Version: 2.1\nName: clinical-ai-eval\nVersion: 0.22.1\n",
        DIST + "/WHEEL": b"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        DIST + "/entry_points.txt": b"[console_scripts]\nexample=caeval.analysis:main\n"}


def tree():
    out = {}
    for path, raw in APP.items():
        name = path.removeprefix("caeval/_data/")
        out[name] = {"type": "blob", "mode": "100644", "oid": payload._hashes(raw)["git_blob_sha1"]}
    out["casepacks/patient/private_qualification/secret.json"] = {
        "type": "blob", "mode": "100644", "oid": "e" * 40}
    out["docs/readme.md"] = {"type": "blob", "mode": "100644", "oid": "d" * 40}
    return out


def record(files):
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    for name, raw in sorted(files.items()):
        digest = base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).decode().rstrip("=")
        writer.writerow((name, "sha256=" + digest, str(len(raw))))
    writer.writerow((DIST + "/RECORD", "", ""))
    return buf.getvalue().encode()


def wheel(path, files=None, record_transform=None, extras=(), *, compression=zipfile.ZIP_DEFLATED):
    files = {**APP, **META} if files is None else dict(files)
    raw_record = record(files)
    if record_transform:
        raw_record = record_transform(raw_record)
    files[DIST + "/RECORD"] = raw_record
    with zipfile.ZipFile(path, "w", compression=compression) as z:
        for name, raw in files.items():
            z.writestr(name, raw)
        for name, raw in extras:
            z.writestr(name, raw)
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def approved(tmp_path):
    path = tmp_path / "approved.whl"
    digest = wheel(path)
    return path, digest


def installed(tmp_path, approved):
    path, digest = approved
    site = tmp_path / "site-packages"
    site.mkdir()
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            target = site / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(name))
    (site / DIST / "RECORD").write_bytes(b"installer-generated\n")
    (site / DIST / "INSTALLER").write_text("pip\n")
    (site / DIST / "direct_url.json").write_text('{"url":"private fixture path"}')
    return site, payload.inspect_wheel(path, digest, DIST)


def test_exact_payload_and_no_private_casepack(approved):
    path, digest = approved
    expected = payload.expected_sources(tree())
    assert set(expected) == set(APP)
    assert not any("private_qualification" in name for name in expected)
    observed = payload.inspect_wheel(path, digest, DIST)
    rows = payload.compare_source(expected, observed, DIST)
    summary = payload.summarize(rows, None)
    assert summary["source_payload_matches"] is True
    assert summary["installed_stable_payload_matches"] is None
    assert summary["unverified_bytecode_count"] is None
    assert all(summary[k] is False for k in payload.FLAGS)
    assert all(r["state"] == "exact_source_blob" for r in rows)


@pytest.mark.parametrize("name", list(APP))
@pytest.mark.parametrize("change", ["missing", "changed"])
def test_source_mismatch_for_every_file(tmp_path, name, change):
    files = {**APP, **META}
    if change == "missing":
        del files[name]
    else:
        files[name] += b"changed"
    path = tmp_path / "wheel.whl"
    digest = wheel(path, files)
    rows = payload.compare_source(payload.expected_sources(tree()), payload.inspect_wheel(path, digest, DIST), DIST)
    assert not payload.summarize(rows, None)["source_payload_matches"]
    assert [r["state"] for r in rows if r["path"] == name] == [change + "_wheel_file"]


def test_extra_public_or_private_payload_is_visible(tmp_path):
    files = {**APP, **META, "caeval/_data/casepacks/private_qualification/secret.json": b"secret"}
    path = tmp_path / "wheel.whl"
    digest = wheel(path, files)
    rows = payload.compare_source(payload.expected_sources(tree()), payload.inspect_wheel(path, digest, DIST), DIST)
    assert [r["state"] for r in rows].count("unexpected_wheel_file") == 1
    assert not payload.summarize(rows, None)["source_payload_matches"]


@pytest.mark.parametrize("change", ["symlink", "gitlink", "unknown_extension", "tracked_data", "case_collision", "required_missing"])
def test_source_layout_fail_closed(change):
    t = tree()
    if change == "symlink":
        t["caeval/analysis.py"]["mode"] = "120000"
    elif change == "gitlink":
        t["caeval/analysis.py"]["type"] = "commit"
    elif change == "unknown_extension":
        t["caeval/new.so"] = t["caeval/analysis.py"]
    elif change == "tracked_data":
        t["caeval/_data/extra.py"] = t["caeval/analysis.py"]
    elif change == "case_collision":
        t["caeval/Analysis.py"] = t["caeval/analysis.py"]
    else:
        del t["targets/__init__.py"]
    with pytest.raises(payload.PayloadError):
        payload.expected_sources(t)


@pytest.mark.parametrize("name", ["../escape", "/absolute", "caeval/../escape", "caeval\\escape", "caeval/a:b", "rogue.pth",
                                  "unapproved/x.py", "caeval/a/", "caeval/analysis.py", "caeval/Analysis.py", "caeval/a./x.py"])
def test_malformed_wheel_member(tmp_path, name):
    path = tmp_path / "bad.whl"
    with pytest.warns(UserWarning) if name == "caeval/analysis.py" else __import__("contextlib").nullcontext():
        digest = wheel(path, extras=[(name, b"x")])
    with pytest.raises(payload.PayloadError):
        payload.inspect_wheel(path, digest, DIST)


@pytest.mark.parametrize("mutator", [lambda raw: raw.replace(b"sha256=", b"md5=", 1),
                                    lambda raw: raw.split(b"\n", 1)[1],
                                    lambda raw: raw + raw.splitlines(keepends=True)[0],
                                    lambda raw: raw.replace(b"RECORD,,", b"RECORD,invalid,3"),
                                    lambda raw: raw + b"other,sha256=none,1\n"])
def test_record_inconsistency(tmp_path, mutator):
    path = tmp_path / "bad.whl"
    digest = wheel(path, record_transform=mutator)
    with pytest.raises(payload.PayloadError):
        payload.inspect_wheel(path, digest, DIST)


@pytest.mark.parametrize("names", [("caeval/A/x.py", "caeval/a/y.py"), ("caeval/dir", "caeval/dir/x.py")])
def test_namespace_collisions(tmp_path, names):
    files = {**APP, **META, **{n: b"x" for n in names}}
    path = tmp_path / "bad.whl"
    digest = wheel(path, files)
    with pytest.raises(payload.PayloadError):
        payload.inspect_wheel(path, digest, DIST)


def test_invalid_wheel_header(tmp_path):
    path = tmp_path / "bad.whl"
    files = {**APP, **META, DIST + "/WHEEL": b"Wheel-Version: 1.0\nRoot-Is-Purelib: false\n"}
    digest = wheel(path, files)
    with pytest.raises(payload.PayloadError):
        payload.inspect_wheel(path, digest, DIST)


def test_wrong_approved_digest_and_mutation(approved):
    path, digest = approved
    with pytest.raises(payload.PayloadError):
        payload.inspect_wheel(path, "0" * 64, DIST)
    with path.open("ab") as handle:
        handle.write(b"trailing mutation")
    with pytest.raises(payload.PayloadError):
        payload.inspect_wheel(path, digest, DIST)


def test_installed_payload_with_explicit_unverified_metadata_and_bytecode(tmp_path, approved):
    site, observed = installed(tmp_path, approved)
    cache = site / "caeval/__pycache__"
    cache.mkdir()
    (cache / "analysis.cpython-312.pyc").write_bytes(b"not executed or trusted")
    rows = payload.compare_installed(site, observed, DIST)
    summary = payload.summarize(payload.compare_source(payload.expected_sources(tree()), observed, DIST), rows)
    assert summary["source_payload_matches"] and summary["installed_stable_payload_matches"]
    assert summary["unverified_bytecode_count"] == 1
    assert summary["unverified_installer_metadata_count"] == 3
    assert summary["installed_runtime_integrity_verified"] is False
    assert all(r["installed"] is None for r in rows if r["state"].startswith("unverified_"))


@pytest.mark.parametrize("name", list(APP) + list(META))
@pytest.mark.parametrize("change", ["missing", "changed"])
def test_installed_each_stable_file(tmp_path, approved, name, change):
    site, observed = installed(tmp_path, approved)
    target = site / name
    if change == "missing":
        target.unlink()
    else:
        target.write_bytes(b"tampered")
    rows = payload.compare_installed(site, observed, DIST)
    assert not payload.summarize([], rows)["installed_stable_payload_matches"]
    assert [r["state"] for r in rows if r["path"] == name] == [change + "_installed_file"]


@pytest.mark.parametrize("name", ["caeval/injected.py", "targets/rogue.pyc", DIST + "/extra.txt"])
def test_extra_installed_file(tmp_path, approved, name):
    site, observed = installed(tmp_path, approved)
    target = site / name
    target.write_bytes(b"unexpected")
    rows = payload.compare_installed(site, observed, DIST)
    assert not payload.summarize([], rows)["installed_stable_payload_matches"]
    assert [r["state"] for r in rows if r["path"] == name] == ["unexpected_installed_file"]


def test_missing_installed_record(tmp_path, approved):
    site, observed = installed(tmp_path, approved)
    (site / DIST / "RECORD").unlink()
    rows = payload.compare_installed(site, observed, DIST)
    assert [r["state"] for r in rows if r["path"] == DIST + "/RECORD"] == ["missing_installed_file"]
    assert not payload.summarize([], rows)["installed_stable_payload_matches"]


def test_duplicate_installed_distribution(tmp_path, approved):
    site, observed = installed(tmp_path, approved)
    (site / "clinical_ai_eval-0.99.dist-info").mkdir()
    with pytest.raises(payload.PayloadError):
        payload.compare_installed(site, observed, DIST)


@pytest.mark.skipif(os.name == "nt", reason="requires POSIX test link permissions")
@pytest.mark.parametrize("kind", ["root_symlink", "file_symlink", "directory_symlink", "hardlink", "fifo"])
def test_unsafe_installed_files(tmp_path, approved, kind):
    site, observed = installed(tmp_path, approved)
    source = site / "caeval/analysis.py"
    foreign = tmp_path / "foreign"
    foreign.write_bytes(source.read_bytes())
    if kind == "root_symlink":
        import shutil
        shutil.rmtree(site / "caeval")
        (site / "caeval").symlink_to(tmp_path, target_is_directory=True)
    elif kind == "file_symlink":
        source.unlink()
        source.symlink_to(foreign)
    elif kind == "directory_symlink":
        (site / "caeval/alias").symlink_to(tmp_path, target_is_directory=True)
    elif kind == "hardlink":
        source.unlink()
        os.link(foreign, source)
    else:
        source.unlink()
        os.mkfifo(source)
    with pytest.raises((payload.PayloadError, OSError)):
        payload.compare_installed(site, observed, DIST)


def test_expected_venv_layout(tmp_path):
    env = tmp_path / "venv"
    site = env / ("Lib" if os.name == "nt" else "lib/python%d.%d" % sys.version_info[:2]) / "site-packages"
    site.mkdir(parents=True)
    assert payload.site_packages(tmp_path) == site


def test_size_and_inventory_budgets(tmp_path, approved, monkeypatch):
    path, digest = approved
    with monkeypatch.context() as m:
        m.setattr(payload, "MAX_FILE_BYTES", 2)
        with pytest.raises(payload.PayloadError):
            payload.inspect_wheel(path, digest, DIST)
    with monkeypatch.context() as m:
        m.setattr(payload, "MAX_FILES", 2)
        with pytest.raises(payload.PayloadError):
            payload.inspect_wheel(path, digest, DIST)
    site, observed = installed(tmp_path, approved)
    with monkeypatch.context() as m:
        m.setattr(payload, "MAX_FILE_BYTES", 2)
        with pytest.raises(payload.PayloadError):
            payload.compare_installed(site, observed, DIST)


def test_zip_special_file_refused(tmp_path):
    path = tmp_path / "bad.whl"
    info = zipfile.ZipInfo("caeval/symlink.py")
    info.create_system = 3
    info.external_attr = 0o120777 << 16
    digest = wheel(path, extras=[(info, b"target")])
    with pytest.raises(payload.PayloadError):
        payload.inspect_wheel(path, digest, DIST)


def test_application_wheel_roster_preflight_before_zipfile(approved, monkeypatch):
    path, digest = approved
    monkeypatch.setattr(payload, "MAX_FILES", 1)
    monkeypatch.setattr(zipfile, "ZipFile", lambda *a, **k: pytest.fail("unbounded wheel parsed"))
    with pytest.raises(payload.PayloadError):
        payload.inspect_wheel(path, digest, DIST)


@pytest.mark.parametrize("kind", ["replace", "rewrite", "unlink", "hardlink"])
def test_application_wheel_mutation_after_hash_is_refused(approved, tmp_path, monkeypatch, kind):
    path, digest = approved
    original = payload.gate.preflight_zip_file

    def interrupted(handle, size, maximum):
        result = original(handle, size, maximum)
        if kind == "replace":
            replacement = tmp_path / "replacement"
            replacement.write_bytes(path.read_bytes())
            replacement.replace(path)
        elif kind == "rewrite":
            # Preserve exact bytes and size but expose an observed metadata change.
            before = path.stat()
            path.write_bytes(path.read_bytes())
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns + 2_000_000_000))
        elif kind == "unlink":
            path.unlink()
        else:
            os.link(path, tmp_path / "alias")
        return result

    monkeypatch.setattr(payload.gate, "preflight_zip_file", interrupted)
    with pytest.raises((payload.PayloadError, OSError)):
        payload.inspect_wheel(path, digest, DIST)


def test_application_regular_open_closes_descriptor_on_stream_failure(tmp_path, monkeypatch):
    path = tmp_path / "regular"
    path.write_bytes(b"fixture")
    descriptors = []

    def interrupted(fd, mode):
        descriptors.append(fd)
        raise OSError("synthetic stream creation failure")

    with monkeypatch.context() as m:
        m.setattr(os, "fdopen", interrupted)
        with pytest.raises(OSError):
            payload._regular_open(path)
    assert len(descriptors) == 1
    with pytest.raises(OSError):
        os.fstat(descriptors[0])


@pytest.mark.parametrize("kind", ["late_root", "late_alias", "namespace", "missing_metadata", "expanded"])
def test_complete_application_roster_checked_before_any_decompression(tmp_path, monkeypatch, kind):
    path = tmp_path / "approved.whl"
    files = {**APP, **META}
    extras = []
    if kind == "late_root":
        extras = [("foreign/late.py", b"fixture")]
    elif kind == "late_alias":
        extras = [("caeval/ANALYSIS.py", b"fixture")]
    elif kind == "namespace":
        extras = [("caeval/analysis.py/child.py", b"fixture")]
    elif kind == "missing_metadata":
        del files[DIST + "/WHEEL"]
    elif kind == "expanded":
        files["caeval/large.py"] = b"x" * 10000
    digest = wheel(path, files, extras=extras)
    if kind == "expanded":
        monkeypatch.setattr(payload, "MAX_TOTAL_BYTES", max(path.stat().st_size, 2000))
    monkeypatch.setattr(zipfile.ZipFile, "open", lambda *a, **k: pytest.fail("invalid roster decompressed"))
    with pytest.raises(payload.PayloadError):
        payload.inspect_wheel(path, digest, DIST)


@pytest.mark.parametrize("compression", [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
def test_wheel_hash_stream_preserves_empty_and_large_git_blob_identity(tmp_path, compression):
    files = {**APP, **META, "caeval/empty.py": b"", "caeval/large.py": b"x" * 300000}
    path = tmp_path / "approved.whl"
    digest = wheel(path, files, compression=compression)
    result = payload.inspect_wheel(path, digest, DIST)
    for name in ("caeval/empty.py", "caeval/large.py"):
        assert result[name] == payload._hashes(files[name])


def test_wheel_stream_rejects_declared_prefix_even_under_new_approved_hash(tmp_path):
    import struct
    import zlib
    path = tmp_path / "approved.whl"
    files = {**APP, **META, "caeval/last.py": b"abcde"}
    wheel(path, files, compression=zipfile.ZIP_STORED)
    data = bytearray(path.read_bytes())
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entry = archive.getinfo("caeval/last.py")
        offset = entry.header_offset
        central = archive.start_dir
        while central < len(data) and data[central:central + 4] == b"PK\x01\x02":
            name, extra, comment = struct.unpack_from("<HHH", data, central + 28)
            if data[central + 46:central + 46 + name] == b"caeval/last.py":
                break
            central += 46 + name + extra + comment
    crc = zlib.crc32(b"abc")
    for pos, value in ((offset + 14, crc), (offset + 22, 3), (central + 16, crc), (central + 24, 3)):
        struct.pack_into("<L", data, pos, value)
    path.write_bytes(data)
    with zipfile.ZipFile(path) as archive:
        assert archive.read("caeval/last.py") == b"abc"
    with pytest.raises(payload.PayloadError):
        payload.inspect_wheel(path, hashlib.sha256(data).hexdigest(), DIST)


def test_application_wheel_preflights_late_local_header_before_hashing(tmp_path, monkeypatch):
    import struct
    path = tmp_path / "approved.whl"
    wheel(path, {**APP, **META})
    raw = bytearray(path.read_bytes())
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        late = archive.infolist()[-1].header_offset
    struct.pack_into("<L", raw, late + 14, 0)
    path.write_bytes(raw)

    def forbidden(*args, **kwargs):
        pytest.fail("invalid local layout reached member hashing")

    monkeypatch.setattr(payload, "_wheel_member_hash", forbidden)
    with pytest.raises(payload.PayloadError):
        payload.inspect_wheel(path, hashlib.sha256(raw).hexdigest(), DIST)


@pytest.mark.parametrize("kind", ["rewrite", "replace", "remove", "extra", "metadata"])
def test_installed_application_refuses_observed_roster_mutation(tmp_path, approved, monkeypatch, kind):
    site, observed = installed(tmp_path, approved)
    original = payload._file_hash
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
                (site / "caeval/late-extra.py").write_bytes(b"synthetic")
            else:
                (site / DIST / "RECORD").write_bytes(b"changed unverified metadata")
        return result

    monkeypatch.setattr(payload, "_file_hash", interrupted)
    with pytest.raises((payload.PayloadError, OSError)):
        payload.compare_installed(site, observed, DIST)
    assert calls


def test_installed_application_preflights_all_stable_bytes_before_hash(tmp_path, approved, monkeypatch):
    site, observed = installed(tmp_path, approved)
    sizes = [meta["bytes"] for name, meta in observed.items() if name != DIST + "/RECORD"]
    monkeypatch.setattr(payload, "MAX_TOTAL_BYTES", sum(sizes) - 1)
    monkeypatch.setattr(payload, "_file_hash",
                        lambda *a, **k: pytest.fail("over-budget installed bytes hashed"))
    with pytest.raises(payload.PayloadError, match="aggregate byte budget"):
        payload.compare_installed(site, observed, DIST)


def test_installed_application_streaming_hash_matches_original(tmp_path):
    for size in (0, 1, 65536, 65537, 300000):
        raw = bytes(range(256)) * (size // 256) + bytes(range(size % 256))
        path = tmp_path / "member"
        path.write_bytes(raw)
        assert payload._file_hash(path, size) == payload._hashes(raw)


def test_application_ignores_unrelated_root_contents(tmp_path, approved, monkeypatch):
    site, observed = installed(tmp_path, approved)
    unrelated = site / "unrelated"
    unrelated.mkdir()
    (unrelated / "private.txt").write_bytes(b"not in scope")
    real = os.scandir

    def scan(path):
        assert Path(path) != unrelated, "unrelated root traversed"
        return real(path)

    monkeypatch.setattr(os, "scandir", scan)
    assert payload.summarize([], payload.compare_installed(site, observed, DIST))[
        "installed_stable_payload_matches"]


@pytest.mark.parametrize("line_end", ["\n", "\r\n", "\r"])
@pytest.mark.parametrize("final_terminator", [True, False])
def test_record_stream_preserves_quoted_paths_and_line_endings(line_end, final_terminator):
    name = 'caeval/a,"quoted".py'
    raw = b"fixture"
    members = {name: payload._hashes(raw), DIST + "/RECORD": payload._hashes(b"")}
    data = io.StringIO(newline="")
    writer = csv.writer(data, lineterminator=line_end)
    checksum = base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).decode().rstrip("=")
    writer.writerow([name, "sha256=" + checksum, str(len(raw))])
    writer.writerow([DIST + "/RECORD", "", ""])
    value = data.getvalue()
    if not final_terminator:
        value = value[:-len(line_end)]
    payload._record(value.encode(), members, DIST + "/RECORD")


def test_wide_record_rejected_before_csv_field_allocation(monkeypatch):
    raw = b"," * (2 * payload.MAX_PATH + 257)
    monkeypatch.setattr(payload.csv, "reader", lambda *a, **k: pytest.fail("overwide RECORD decoded"))
    with pytest.raises(payload.PayloadError, match="row exceeds byte limit"):
        list(payload._record_rows(raw, 1))


def test_record_count_precedes_excess_row_decoding(monkeypatch):
    original = payload.csv.reader
    observed = []

    def spy(*args, **kwargs):
        observed.append(True)
        return original(*args, **kwargs)

    monkeypatch.setattr(payload.csv, "reader", spy)
    with pytest.raises(payload.PayloadError, match="row count exceeds"):
        list(payload._record_rows(b"a,,\nb,,\nc,,\n", 2))
    assert len(observed) == 2


@pytest.mark.parametrize("raw", [b'\n', b'"unterminated,,\n', b'"line\nbreak",,\n',
                                b'a,,,\n', b'a,\xff,\n', b'a,,\n\n'])
def test_record_rejects_malformed_or_multiline_physical_rows(raw):
    with pytest.raises(payload.PayloadError):
        list(payload._record_rows(raw, 100))
