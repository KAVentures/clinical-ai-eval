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
            assert gate.read_zip_member(archive, entry, 1024, archive_bytes=raw) == b'{"value":1}'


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
    raw = pack(1, compression=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entry = archive.infolist()[0]
        assert gate.read_zip_member(archive, entry, 1024 * 1024,
                                    archive_bytes=raw) == b'{"value":1}'
        with pytest.raises(gate.GateError, match="size limit"):
            gate.read_zip_member(archive, entry, 2, archive_bytes=raw)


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


def one_member(payload, compression, *, descriptor=False, zip64=False):
    class Nonseekable(io.BytesIO):
        def seek(self, *args):
            raise OSError("nonseekable")

    stream = Nonseekable() if descriptor else io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=compression) as archive:
        with archive.open("member.json", "w", force_zip64=zip64) as member:
            member.write(payload)
    return stream.getvalue()


def read_one(raw, maximum=1024 * 1024):
    assert gate.preflight_zip(raw, 1) == 1
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        return gate.read_zip_member(archive, archive.infolist()[0], maximum,
                                    archive_bytes=raw)


def set_member_commitment(raw, size, crc):
    central = central_offset(raw)
    raw = patch(raw, central + 16, "<L", crc)
    raw = patch(raw, central + 24, "<L", size)
    raw = patch(raw, 14, "<L", crc)
    return patch(raw, 22, "<L", size)


@pytest.mark.parametrize("compression", [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
def test_member_size_prefix_attack_is_not_a_valid_member(compression):
    import zlib
    raw = one_member(b"abcde", compression)
    forged = set_member_commitment(raw, 3, zlib.crc32(b"abc"))
    with zipfile.ZipFile(io.BytesIO(forged)) as archive:
        assert archive.read("member.json") == b"abc"
    with pytest.raises(gate.GateError, match="length differs|expands beyond"):
        read_one(forged)


def add_compressed_tail(raw, tail):
    central = central_offset(raw)
    compressed = struct.unpack_from("<L", raw, central + 20)[0]
    value = raw[:central] + tail + raw[central:]
    new_central = central + len(tail)
    value = patch(value, new_central + 20, "<L", compressed + len(tail))
    value = patch(value, 18, "<L", compressed + len(tail))
    return patch(value, end_offset(value) + 16, "<L", new_central)


def test_member_deflate_trailing_data_is_refused():
    raw = one_member(b"synthetic", zipfile.ZIP_DEFLATED)
    forged = add_compressed_tail(raw, b"extra compressed bytes")
    with zipfile.ZipFile(io.BytesIO(forged)) as archive:
        assert archive.read("member.json") == b"synthetic"
    with pytest.raises(gate.GateError, match="trailing compressed"):
        read_one(forged)


@pytest.mark.parametrize("compression", [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
@pytest.mark.parametrize("descriptor", [False, True])
@pytest.mark.parametrize("zip64", [False, True])
def test_standard_local_header_variants_preserve_payload(compression, descriptor, zip64):
    value = b"abc" * 100000
    raw = one_member(value, compression, descriptor=descriptor, zip64=zip64)
    assert read_one(raw) == value


@pytest.mark.parametrize("field,offset,value", [
    ("flags", 6, 8), ("method", 8, 99), ("size", 22, 1), ("crc", 14, 0),
])
def test_local_header_disagreement_refused(field, offset, value):
    raw = one_member(b"synthetic", zipfile.ZIP_DEFLATED)
    raw = patch(raw, offset, "<H" if field in ("flags", "method") else "<L", value)
    with pytest.raises(gate.GateError, match="local"):
        read_one(raw)


def test_deflate_output_budget_bounds_each_decoder_call(monkeypatch):
    import zlib
    raw = one_member(b"z" * 300000, zipfile.ZIP_DEFLATED)
    original = zlib.decompressobj
    calls = []

    class Decoder:
        def __init__(self, *args):
            self.inner = original(*args)

        def __getattr__(self, key):
            return getattr(self.inner, key)

        def decompress(self, data, maximum):
            assert 0 < maximum <= gate._ZIP_BLOCK
            calls.append(maximum)
            return self.inner.decompress(data, maximum)

    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        monkeypatch.setattr(zlib, "decompressobj", Decoder)
        result = gate.read_zip_member(archive, archive.infolist()[0], 300000,
                                      archive_bytes=raw)
    assert result == b"z" * 300000
    assert len(calls) >= 5


@pytest.mark.parametrize("zip64", [False, True])
@pytest.mark.parametrize("field", ["crc", "compressed", "expanded"])
def test_streaming_descriptor_commitment_refused(zip64, field):
    raw = one_member(b"synthetic", zipfile.ZIP_DEFLATED, descriptor=True, zip64=zip64)
    offset = raw.index(b"PK\x07\x08")
    relative = {"crc": 4, "compressed": 8, "expanded": 16 if zip64 else 12}[field]
    changed = patch(raw, offset + relative, "<L", 0xffffffff)
    with pytest.raises(gate.GateError, match="descriptor differs"):
        read_one(changed)


@pytest.mark.parametrize("zip64", [False, True])
def test_signatureless_data_descriptor_is_supported(zip64):
    raw = one_member(b"synthetic", zipfile.ZIP_DEFLATED, descriptor=True, zip64=zip64)
    offset = raw.index(b"PK\x07\x08")
    central = central_offset(raw)
    raw = raw[:offset] + raw[offset + 4:]
    raw = patch(raw, end_offset(raw) + 16, "<L", central - 4)
    assert read_one(raw) == b"synthetic"


def test_invalid_local_zip64_sizes_refused():
    raw = one_member(b"synthetic", zipfile.ZIP_STORED, zip64=True)
    name_size = struct.unpack_from("<H", raw, 26)[0]
    extra_start = 30 + name_size
    assert raw[extra_start:extra_start + 2] == b"\x01\x00"
    forged = patch(raw, extra_start + 4, "<Q", 2)
    with pytest.raises(gate.GateError, match="local member size"):
        read_one(forged)


def unsaturated(raw, compressed, expanded):
    """Rewrite the local header the way Python 3.9 does: ZIP64 field plus 32-bit sizes."""
    raw = patch(raw, 18, "<L", compressed)
    raw = patch(raw, 22, "<L", expanded)
    name_size = struct.unpack_from("<H", raw, 26)[0]
    raw = patch(raw, 30 + name_size + 4, "<Q", expanded)
    return patch(raw, 30 + name_size + 12, "<Q", compressed)


@pytest.mark.parametrize("descriptor", [False, True])
def test_zip64_field_with_unsaturated_sizes(descriptor):
    payload = b"synthetic"
    raw = one_member(payload, zipfile.ZIP_STORED, descriptor=descriptor, zip64=True)
    size = 0 if descriptor else len(payload)
    raw = unsaturated(raw, size, size)
    assert read_one(raw) == payload
    name_size = struct.unpack_from("<H", raw, 26)[0]
    forged = patch(raw, 30 + name_size + 4, "<Q", 2)
    with pytest.raises(gate.GateError, match="local member size"):
        read_one(forged)


def test_duplicate_member_local_offsets_rejected_before_stream():
    raw = pack(2)
    central = central_offset(raw)
    second = raw.index(b"PK\x01\x02", central + 4)
    forged = patch(raw, second + 42, "<L", 0)
    with zipfile.ZipFile(io.BytesIO(forged)) as archive:
        with pytest.raises(gate.GateError, match="duplicate or invalid"):
            gate.zip_member_ends(archive)


@pytest.mark.parametrize("compression", [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
@pytest.mark.parametrize("payload", [b"", b"x" * 300000])
def test_streamed_wheel_blocks_are_bounded_and_exact(compression, payload):
    raw = one_member(payload, compression, descriptor=True, zip64=True)
    handle = io.BytesIO(raw)
    with zipfile.ZipFile(handle) as archive:
        entry = archive.infolist()[0]
        ends = gate.zip_member_ends(archive)
        blocks = list(gate.iter_zip_file_member(archive, entry, len(payload), handle, len(raw),
                                               member_end=ends[entry.header_offset]))
    assert all(0 < len(block) <= gate._ZIP_BLOCK for block in blocks)
    assert b"".join(blocks) == payload


@pytest.mark.parametrize("kind", ["bytes", "file"])
def test_full_layout_detects_late_header_before_expansion(kind, monkeypatch):
    raw = pack(3, compression=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        late = archive.infolist()[-1].header_offset
    forged = patch(raw, late + 14, "<L", 0)
    handle = io.BytesIO(forged)
    with zipfile.ZipFile(handle) as archive:
        limits = {entry.filename: 1024 for entry in archive.infolist()}
        # An attempted expanded read would enter this iterator. The full
        # layout pass uses only bounded local metadata reads.
        def forbidden(*args, **kwargs):
            pytest.fail("layout preflight must not expand member payload")
        monkeypatch.setattr(gate, "_iter_zip_member", forbidden)
        with pytest.raises(gate.GateError, match="local member size or CRC"):
            if kind == "bytes":
                gate.preflight_zip_layout(archive, limits, archive_bytes=forged)
            else:
                gate.preflight_zip_file_layout(archive, limits, handle, len(forged))


@pytest.mark.parametrize("change", ["missing", "extra", "too_small"])
def test_layout_limits_must_match_exact_roster(change):
    raw = pack(2)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        limits = {entry.filename: 1024 for entry in archive.infolist()}
        name = archive.infolist()[0].filename
        if change == "missing":
            del limits[name]
        elif change == "extra":
            limits["extra.json"] = 1024
        else:
            limits[name] = 1
        with pytest.raises(gate.GateError):
            gate.preflight_zip_layout(archive, limits, archive_bytes=raw)
