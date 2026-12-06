"""Independent ZIP framing mutations, not clinical or CI attestations."""
import hashlib
import io
import struct
import zipfile

import pytest

from tools import issue160_integration_gate as gate


def pack(count, *, compression=zipfile.ZIP_STORED, comment=b""):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=compression) as archive:
        for i in range(count):
            archive.writestr("member-%03d.json" % i, b'{"value":1}')
        archive.comment = comment
    return stream.getvalue()


def end_offset(raw):
    return raw.rfind(b"PK\x05\x06")


def patch(raw, offset, fmt, value):
    out = bytearray(raw)
    struct.pack_into(fmt, out, offset, value)
    return bytes(out)


def central_offset(raw):
    end = end_offset(raw)
    return end - struct.unpack_from("<L", raw, end + 12)[0]


@pytest.mark.parametrize("compression", [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
@pytest.mark.parametrize("count", [1, 2, 9])
@pytest.mark.parametrize("comment", [b"", b"opaque comment"])
def test_valid_zip_preflight_and_member_reads(count, compression, comment):
    raw = pack(count, compression=compression, comment=comment)
    assert gate.preflight_zip(raw, count) == count
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        for entry in archive.infolist():
            assert gate.read_zip_member(archive, entry, 1024) == b'{"value":1}'


def test_false_small_count_does_not_allow_stdlib_allocation():
    raw = pack(30)
    end = end_offset(raw)
    raw = patch(patch(raw, end + 8, "<H", 1), end + 10, "<H", 1)
    # The standard library follows the central byte span, not this count.
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        assert len(archive.infolist()) == 30
    with pytest.raises(gate.GateError, match="count"):
        gate.preflight_zip(raw, 1)


@pytest.mark.parametrize("kind", ["excess", "count_high", "disk", "central_disk", "disk_count",
                                  "size", "offset", "comment", "signature", "name_length",
                                  "extra_length", "entry_comment", "entry_disk", "truncated"])
def test_zip_framing_mutations_refused(kind):
    raw = pack(2)
    end, central = end_offset(raw), central_offset(raw)
    maximum = 2
    if kind == "excess":
        maximum = 1
    elif kind == "count_high":
        raw = patch(patch(raw, end + 8, "<H", 3), end + 10, "<H", 3)
        maximum = 3
    elif kind in ("disk", "central_disk", "disk_count"):
        raw = patch(raw, end + {"disk": 4, "central_disk": 6, "disk_count": 8}[kind], "<H", 1)
    elif kind in ("size", "offset"):
        raw = patch(raw, end + {"size": 12, "offset": 16}[kind], "<L", len(raw) + 1)
    elif kind == "comment":
        raw = patch(raw, end + 20, "<H", 100)
    elif kind == "signature":
        raw = raw[:central] + b"bad!" + raw[central + 4:]
    elif kind in ("name_length", "extra_length", "entry_comment", "entry_disk"):
        raw = patch(raw, central + {"name_length": 28, "extra_length": 30,
                                  "entry_comment": 32, "entry_disk": 34}[kind],
                    "<H", 0xffff)
    else:
        raw = raw[:-5]
    with pytest.raises(gate.GateError):
        gate.preflight_zip(raw, maximum)


def test_archive_prefix_and_trailing_bytes_are_left_to_native_policy():
    raw = pack(2)
    assert gate.preflight_zip(b"prefix" + raw, 2) == 2
    assert gate.preflight_zip(raw + b"trailing", 2) == 2


def zip64_end(raw):
    end = end_offset(raw)
    _, _, _, local_count, count, size, offset, _ = struct.unpack_from("<4s4H2LH", raw, end)
    record = struct.pack("<4sQ2H2L4Q", b"PK\x06\x06", 44, 45, 45, 0, 0,
                         local_count, count, size, offset)
    locator = struct.pack("<4sLQL", b"PK\x06\x07", 0, offset + size, 1)
    tail = struct.pack("<4s4H2LH", b"PK\x05\x06", 0, 0, 0xffff, 0xffff,
                       0xffffffff, 0xffffffff, 0)
    return raw[:end] + record + locator + tail


def test_small_single_disk_zip64_supported():
    raw = zip64_end(pack(2))
    assert gate.preflight_zip(raw, 2) == 2
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        assert len(archive.infolist()) == 2


@pytest.mark.parametrize("kind", ["record_size", "record_disk", "record_count", "locator_disk",
                                  "locator_offset", "locator_disks", "missing_locator"])
def test_invalid_zip64_end_records_refused(kind):
    raw = zip64_end(pack(2))
    end = end_offset(raw)
    locator, record = end - 20, end - 76
    offsets = {"record_size": (record + 4, "<Q", 45),
               "record_disk": (record + 16, "<L", 1),
               "record_count": (record + 24, "<Q", 3),
               "locator_disk": (locator + 4, "<L", 1),
               "locator_offset": (locator + 8, "<Q", 1),
               "locator_disks": (locator + 16, "<L", 2)}
    if kind == "missing_locator":
        raw = raw[:locator] + raw[end:]
    else:
        raw = patch(raw, *offsets[kind])
    with pytest.raises(gate.GateError):
        gate.preflight_zip(raw, 2)


@pytest.mark.parametrize("maximum", [0, -1, True, 1.0, None])
def test_preflight_invalid_budget(maximum):
    with pytest.raises(gate.GateError):
        gate.preflight_zip(pack(1), maximum)


@pytest.mark.parametrize("kind", ["short", "non_bytes"])
def test_preflight_invalid_input(kind):
    raw = b"PK" if kind == "short" else bytearray(pack(1))
    with pytest.raises(gate.GateError):
        gate.preflight_zip(raw, 1)


def test_member_read_uses_declared_size_not_global_limit():
    class Entry:
        file_size = 3

    class Stream:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self, size):
            assert size == 4
            return b"abc"

    class Archive:
        def open(self, entry):
            return Stream()

    assert gate.read_zip_member(Archive(), Entry(), 1024 * 1024) == b"abc"
    with pytest.raises(gate.GateError):
        gate.read_zip_member(Archive(), Entry(), 2)


@pytest.mark.parametrize("consumer", ["installed", "citation", "payload", "pytest", "combined", "handoff"])
def test_consumers_refuse_oversized_central_directory_before_zipfile(consumer, monkeypatch):
    from tools import issue160_ci_evidence as ci
    from tools import issue160_citation_ci_evidence as citation
    from tools import issue160_payload_receipts as payload
    from tools import issue160_ci_pytest_matrix as tested
    from tools import issue160_private_combined_replay as bundle
    from tools import issue160_local_rerun_handoff_package as handoff

    raw = pack(100)
    digest = hashlib.sha256(raw).hexdigest()
    calls = {
        "installed": lambda: ci._read_archive(raw, digest),
        "citation": lambda: citation._archive(raw, digest),
        "payload": lambda: payload.read_archive(raw, digest),
        "pytest": lambda: tested._archive(raw, digest),
        "combined": lambda: bundle.open_package(raw, "f" * 64, authorized=True),
        "handoff": lambda: handoff.open_package(raw, "f" * 64, digest, authorized=True),
    }
    monkeypatch.setattr(zipfile, "ZipFile", lambda *a, **k: pytest.fail("unbounded ZIP parsed"))
    with pytest.raises(gate.GateError):
        calls[consumer]()


@pytest.mark.parametrize("zip64", [False, True])
def test_seekable_zip_preflight_uses_only_bounded_metadata_reads(zip64):
    raw = pack(9, compression=zipfile.ZIP_DEFLATED)
    if zip64:
        raw = zip64_end(raw)

    class Bounded(io.BytesIO):
        def read(self, size=-1):
            assert 0 < size <= 65557, "unbounded stream metadata read"
            return super().read(size)

    stream = Bounded(raw)
    stream.seek(7)
    assert gate.preflight_zip_file(stream, len(raw), 9) == 9
    assert stream.tell() == 7
    with pytest.raises(gate.GateError):
        gate.preflight_zip_file(stream, len(raw), 8)
    assert stream.tell() == 7
    with pytest.raises(gate.GateError):
        gate.preflight_zip_file(stream, len(raw) - 1, 9)
    assert stream.tell() == 7


def test_central_directory_metadata_budget_precedes_record_reads(monkeypatch):
    raw = pack(2)
    end = end_offset(raw)
    size = struct.unpack_from("<L", raw, end + 12)[0]
    monkeypatch.setattr(gate, "MAX_ZIP_CENTRAL_BYTES", size)
    assert gate.preflight_zip(raw, 2) == 2
    monkeypatch.setattr(gate, "MAX_ZIP_CENTRAL_BYTES", size - 1)
    with pytest.raises(gate.GateError, match="central directory exceeds"):
        gate.preflight_zip(raw, 2)
    with pytest.raises(gate.GateError, match="central directory exceeds"):
        gate.preflight_zip_file(io.BytesIO(raw), len(raw), 2)


def test_variable_length_central_records_preserve_archive_length_bound():
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        for index, name in enumerate(("a", "longer-name.json", "z")):
            entry = zipfile.ZipInfo(name)
            entry.comment = b"x" * (index * 17)
            archive.writestr(entry, b"fixture")
    raw = stream.getvalue()
    assert gate.preflight_zip(raw, 3) == 3
    assert gate.preflight_zip_file(io.BytesIO(raw), len(raw), 3) == 3
