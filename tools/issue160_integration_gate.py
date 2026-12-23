"""Read-only exact Git content gate for Clinical AI Eval issue #160.

This is a release-engineering check, not clinical evidence, security review,
CI attestation or authorization to merge/deploy. Use a trusted local Git
checkout containing independently pinned commits. No checkout, fetch, merge,
submodule initialization, repository hooks or candidate code execution occurs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import queue
import re
import signal
import stat
import struct
import zipfile
import zlib
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

PLAN = "issue160-integration-content-plan/1"
RESOLUTIONS = "issue160-integration-resolutions/1"
REPORT = "issue160-integration-content-report/1"
MAX_PATHS = 100_000
MAX_TREE_BYTES = 48 * 1024 * 1024
MAX_DOC_BYTES = 64 * 1024 * 1024
MAX_RESOLUTIONS = 10_000
MAX_PATH_BYTES = 4096
GIT_TIMEOUT = 90
MODES = {"100644": "blob", "100755": "blob", "120000": "blob", "160000": "commit"}
DIGEST = re.compile(r"[0-9a-f]{64}\Z")


class GateError(ValueError):
    """Invalid, unavailable or insufficiently pinned source evidence."""


def require(condition, message):
    if not condition:
        raise GateError(message)


def fields(value, expected):
    require(isinstance(value, dict) and set(value) == set(expected), "unexpected document fields")
    return value


def canonical(value):
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                          allow_nan=False).encode("ascii")
    except (ValueError, TypeError, RecursionError) as exc:
        raise GateError("invalid canonical document") from exc


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def _digest(value):
    require(isinstance(value, str) and DIGEST.fullmatch(value), "independent SHA-256 pin required")
    return value


def seal(schema, payload):
    body = {"schema": schema, "payload": payload}
    return {**body, "sha256": digest(body)}


def open_envelope(value, schema, expected):
    fields(value, ("schema", "payload", "sha256"))
    require(value["schema"] == schema and value["sha256"] == _digest(expected) and
            seal(schema, value["payload"]) == value, "document schema or exact digest differs")
    require(len(canonical(value)) <= MAX_DOC_BYTES, "document exceeds size limit")
    return value["payload"]


def _unique(pairs):
    out = {}
    for key, value in pairs:
        require(key not in out, "duplicate JSON key")
        out[key] = value
    return out


def _constant(value):
    raise GateError("nonfinite JSON value refused")


def _file_identity(info):
    """Observed filesystem identity, excluding access time changed by reads."""
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
            info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _read_regular(path, maximum, *, single_link=False, allow_empty=False):
    """Read bounded ordinary bytes from an observed stable directory entry.

    Compare the path before open, the opened descriptor before and after the
    read, and the path at completion. Refuse observed replacements, metadata
    changes and special files. This is not an atomic filesystem snapshot.
    Exact independent digest verification remains necessary.
    """
    path = Path(path)
    try:
        initial = path.lstat()
        require(stat.S_ISREG(initial.st_mode),
                     "regular private replay file required")
        require(type(maximum) is int and maximum >= 0 and
                     (0 if allow_empty else 1) <= initial.st_size <= maximum and
                     (not single_link or initial.st_nlink == 1),
                     "private replay member size or type refused")
        expected = _file_identity(initial)
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) |
                     getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0))
        try:
            handle = os.fdopen(fd, "rb")
        except BaseException:
            os.close(fd)
            raise
        with handle:
            require(_file_identity(os.fstat(handle.fileno())) == expected,
                         "private replay member changed during open")
            # The observed size is already within the caller's budget. Read
            # only that size plus a growth sentinel, not the entire budget.
            raw = handle.read(initial.st_size + 1)
            require(len(raw) == initial.st_size and len(raw) <= maximum and
                         _file_identity(os.fstat(handle.fileno())) == expected and
                         _file_identity(path.lstat()) == expected,
                         "private replay member changed or exceeds limit")
        return raw
    except OSError as exc:
        raise GateError("private replay member unavailable") from exc


def _capture_directory(root, names=None, *, label, regular=True, maximum_members=None,
                       expected_root=None):
    """Observe bounded directory and member identities without following symlinks.

    With declared names, the exact roster is required. Discovery mode requires
    an explicit finite limit and leaves schema-specific name validation to the
    caller. A nested caller may also supply the parent's previously
    observed identity for this directory; refuse a different directory
    before enumerating its members. The observation is not atomic.
    """
    if names is not None:
        expected = set(names)
        require(len(expected) == len(names), "duplicate declared " + label + " member")
        limit = len(expected)
    else:
        expected = None
        require(type(maximum_members) is int and maximum_members > 0,
                     "bounded " + label + " directory roster required")
        limit = maximum_members
    root = Path(root)
    try:
        initial = root.lstat()
        require(stat.S_ISDIR(initial.st_mode),
                     "private " + label + " directory required")
        root_identity = _file_identity(initial)
        require(expected_root is None or root_identity == expected_root,
                label + " directory differs from parent observation")
        found = {}
        members = []
        # Path.iterdir() may materialize the full listing on supported
        # Python versions. A streaming scan enforces the limit while walking.
        with os.scandir(root) as entries:
            for item in entries:
                name = item.name
                require(len(found) < limit and name not in found
                             and (expected is None or name in expected),
                             "unexpected " + label + " member")
                entry = root / name
                info = entry.lstat()
                require(stat.S_ISREG(info.st_mode) or
                             (not regular and stat.S_ISDIR(info.st_mode)),
                             "unexpected " + label + " member type")
                found[name] = entry
                members.append((name, _file_identity(info)))
        require(expected is None or set(found) == expected,
                     label + " directory incomplete")
        require(_file_identity(root.lstat()) == root_identity,
                     label + " directory changed during enumeration")
        return found, (root_identity, tuple(sorted(members)))
    except OSError as exc:
        raise GateError(label + " directory unavailable during enumeration") from exc


def _confirm_directory(root, names, expected, *, label, regular=True):
    """Compare another exact bounded roster before returning evidence."""
    _, observed = _capture_directory(root, names, label=label, regular=regular)
    require(observed == expected, label + " directory changed during read")


def _preflight_directory_bytes(snapshot, limits, aggregate, *, exact_sizes=None):
    """Reject oversized observed inputs before reading or parsing members.

    The caller must still constrain actual reads and confirm the roster.
    Snapshot sizes are observations, not promises about later file contents.
    """
    observed = dict(snapshot[1])
    require(type(aggregate) is int and aggregate >= 0 and set(observed) == set(limits),
            "invalid private directory byte budget")
    require(exact_sizes is None or set(exact_sizes) == set(limits),
            "invalid exact private directory size roster")
    total = 0
    for name, identity in observed.items():
        limit, size = limits[name], identity[4]
        require(type(limit) is int and 0 < size <= limit,
                "private directory member exceeds size limit")
        if exact_sizes is not None:
            require(type(exact_sizes[name]) is int and size == exact_sizes[name],
                    "private directory member byte count differs")
        total += size
        require(total <= aggregate, "private directory aggregate byte budget exceeded")
    return total


# End-of-central-directory and central-directory fixed layouts from the
# ZIP specification. Preflight scans metadata only, without allocating a
# ZipInfo object per member or decompressing any untrusted entry.
_ZIP_END = struct.Struct("<4s4H2LH")
_ZIP_CENTRAL = struct.Struct("<4s6H3L5H2L")
_ZIP64_LOCATOR = struct.Struct("<4sLQL")
_ZIP64_END = struct.Struct("<4sQ2H2L4Q")
MAX_ZIP_CENTRAL_BYTES = 128 * 1024 * 1024
ZIP_READ_ERRORS = (OSError, ValueError, UnicodeError, RuntimeError, EOFError,
                   RecursionError, zipfile.BadZipFile, zlib.error, NotImplementedError)


def preflight_zip(raw, maximum_members):
    """Bound the *actual* central directory before opening a private ZIP.

    ZIP's declared member count is not a trusted allocation bound: Python
    reads central records until the declared byte span is exhausted. Check
    both counts and the complete span using fixed-size unpacking. Permit
    standard single-disk ZIP and the fixed ZIP64 end records understood by
    the stdlib, including ordinary archive comments and prepended bytes.
    Per-member paths, compression, size, digests and schema are still
    checked by each native consumer. This does not authenticate the ZIP.
    """
    require(isinstance(raw, bytes), "bounded ZIP bytes required")
    return _preflight_zip_reader(lambda offset, size: raw[offset:offset + size],
                                 len(raw), maximum_members)


def preflight_zip_file(handle, expected_size, maximum_members):
    """Apply the same framing bounds to a seekable approved wheel.

    Only the bounded tail and fixed metadata records are read, never the
    full wheel into memory. Leave the caller's original position unchanged.
    The caller must independently verify the approved hash and observed
    file identity; this helper does not attest those properties.
    """
    require(type(expected_size) is int and expected_size >= _ZIP_END.size,
            "bounded seekable ZIP size required")
    previous = handle.tell()
    try:
        handle.seek(0, os.SEEK_END)
        require(handle.tell() == expected_size, "seekable ZIP size differs")
        def read_at(offset, size):
            handle.seek(offset)
            return handle.read(size)
        return _preflight_zip_reader(read_at, expected_size, maximum_members)
    finally:
        handle.seek(previous)


def _preflight_zip_reader(read_at, length, maximum_members):
    require(type(maximum_members) is int and maximum_members > 0 and
            type(length) is int and length >= _ZIP_END.size,
            "bounded ZIP central directory required")

    def exact(offset, size):
        require(0 <= offset <= length and 0 <= size <= length - offset,
                "ZIP metadata read outside archive")
        data = read_at(offset, size)
        require(isinstance(data, bytes) and len(data) == size,
                "ZIP metadata read length differs")
        return data

    # Match the stdlib's fast path for archives without comments; otherwise
    # search only the last maximum-comment span, never the whole archive.
    tail_start = max(0, length - _ZIP_END.size - 65535)
    tail = exact(tail_start, length - tail_start)
    tail_end = len(tail) - _ZIP_END.size
    if tail[tail_end:tail_end + 4] != b"PK\x05\x06" or tail[-2:] != b"\x00\x00":
        tail_end = tail.rfind(b"PK\x05\x06")
    require(tail_end >= 0 and tail_end + _ZIP_END.size <= len(tail),
            "ZIP end record unavailable")
    end = tail_start + tail_end
    _, disk, central_disk, local_count, count, size, offset, comment = _ZIP_END.unpack_from(tail, tail_end)
    require(end + _ZIP_END.size + comment <= length,
            "truncated ZIP comment")
    require(disk == central_disk == 0 and local_count == count,
            "multi-disk ZIP refused")
    central_end = end
    locator = end - _ZIP64_LOCATOR.size
    locator_bytes = exact(locator, _ZIP64_LOCATOR.size) if locator >= 0 else b""
    if locator_bytes[:4] == b"PK\x06\x07":
        _, locator_disk, zip64_offset, disks = _ZIP64_LOCATOR.unpack(locator_bytes)
        record = locator - _ZIP64_END.size
        require(locator_disk == 0 and disks == 1 and record >= 0,
                "invalid ZIP64 locator")
        signature, record_length, _, _, disk64, central_disk64, local64, count64, size64, offset64 = (
            _ZIP64_END.unpack(exact(record, _ZIP64_END.size)))
        require(signature == b"PK\x06\x06" and record_length == 44 and
                disk64 == central_disk64 == 0 and local64 == count64,
                "unsupported ZIP64 end record")
        require(count in (count64, 0xffff) and size in (size64, 0xffffffff) and
                offset in (offset64, 0xffffffff), "inconsistent ZIP64 end records")
        count, size, offset = count64, size64, offset64
        central_end = record
        require(zip64_offset == offset + size, "ZIP64 record offset differs")
    else:
        # Exactly 65,535 entries can be represented by an ordinary ZIP;
        # the scanned actual count still must agree with the end record.
        require(size != 0xffffffff and offset != 0xffffffff, "ZIP64 locator required")
    require(count <= maximum_members and size <= min(central_end, MAX_ZIP_CENTRAL_BYTES)
            and offset <= central_end - size,
            "ZIP central directory exceeds member or byte bound")
    start = central_end - size
    cursor = start
    seen = 0
    while cursor < central_end:
        require(seen < maximum_members and seen < count and
                central_end - cursor >= _ZIP_CENTRAL.size,
                "ZIP central directory member count or length differs")
        fields = _ZIP_CENTRAL.unpack(exact(cursor, _ZIP_CENTRAL.size))
        require(fields[0] == b"PK\x01\x02" and fields[13] == 0,
                "invalid or multi-disk ZIP central record")
        # filename, extra and comment byte lengths are 16-bit. No slicing or
        # decoding of their content is necessary to bound the actual roster.
        entry_length = _ZIP_CENTRAL.size + fields[10] + fields[11] + fields[12]
        require(fields[10] > 0 and entry_length <= central_end - cursor,
                "truncated ZIP central record")
        cursor += entry_length
        seen += 1
    require(cursor == central_end and seen == count,
            "ZIP central directory count differs")
    return seen


_ZIP_LOCAL = struct.Struct("<4s5H3L2H")
_ZIP_BLOCK = 65536


def _zip_read_exact(read_at, offset, size, limit):
    require(0 <= offset <= limit and 0 <= size <= limit - offset,
            "ZIP metadata or payload outside member span")
    raw = read_at(offset, size)
    require(isinstance(raw, bytes) and len(raw) == size,
            "ZIP member read length differs")
    return raw


def _zip64_optional_sizes(extra):
    """(expanded, compressed) from a ZIP64 field the 32-bit sizes do not require.

    Python 3.9 writes this field under force_zip64 and still fills in the 32-bit
    sizes. Unrelated or padded extra data is not interpreted here.
    """
    index = 0
    while len(extra) - index >= 4:
        tag, length = struct.unpack_from("<HH", extra, index)
        index += 4
        if length > len(extra) - index:
            return None
        if tag == 1:
            return struct.unpack_from("<QQ", extra, index) if length >= 16 else None
        index += length
    return None


def _zip_local_sizes(extra, compressed, expanded):
    """Resolve required local ZIP64 size fields, independently of central metadata."""
    if compressed != 0xffffffff and expanded != 0xffffffff:
        sizes = _zip64_optional_sizes(extra)
        require(sizes in (None, (expanded, compressed)), "ZIP local member size or CRC differs")
        return compressed, expanded
    index, sizes = 0, None
    while len(extra) - index >= 4:
        tag, length = struct.unpack_from("<HH", extra, index)
        index += 4
        require(length <= len(extra) - index, "truncated ZIP local extra field")
        if tag == 1:
            require(sizes is None, "duplicate ZIP64 local extra field")
            sizes = extra[index:index + length]
        index += length
    require(sizes is not None, "ZIP64 local size fields missing")
    cursor = 0
    if expanded == 0xffffffff:
        require(len(sizes) >= cursor + 8, "ZIP64 expanded size missing")
        expanded = struct.unpack_from("<Q", sizes, cursor)[0]
        cursor += 8
    if compressed == 0xffffffff:
        require(len(sizes) >= cursor + 8, "ZIP64 compressed size missing")
        compressed = struct.unpack_from("<Q", sizes, cursor)[0]
    return compressed, expanded


def _zip_descriptor(read_at, start, limit, entry, zip64):
    """Require the descriptor to bind the exact CRC and member sizes.

    Signature-bearing and signature-less descriptors are both permitted.
    ZIP64 uses 64-bit sizes, even for small members written with force_zip64.
    """
    form = struct.Struct("<LQQ" if zip64 else "<LLL")
    expected = (entry.CRC, entry.compress_size, entry.file_size)
    length = min(limit - start, form.size + 4)
    raw = _zip_read_exact(read_at, start, length, limit)
    candidates = [0]
    if raw[:4] == b"PK\x07\x08":
        candidates.append(4)
    require(any(len(raw) >= index + form.size and form.unpack_from(raw, index) == expected
                for index in candidates), "ZIP data descriptor differs from central directory")


def _zip_member_span(archive, entry, maximum, read_at, length, *, allow_empty, member_end):
    require(type(maximum) is int and (0 if allow_empty else 1) <= entry.file_size <= maximum,
            "ZIP member exceeds size limit")
    offset = entry.header_offset
    limit = archive.start_dir if member_end is None else member_end
    require(type(offset) is int and type(limit) is int and
            0 <= offset <= limit <= archive.start_dir <= length and
            limit - offset >= _ZIP_LOCAL.size,
            "ZIP local header outside member span")
    raw = _zip_read_exact(read_at, offset, _ZIP_LOCAL.size, limit)
    sig, _, flags, method, _, _, crc, compressed, expanded, name_len, extra_len = _ZIP_LOCAL.unpack(raw)
    require(sig == b"PK\x03\x04" and flags == entry.flag_bits and
            method == entry.compress_type and not flags & 1 and name_len > 0,
            "ZIP local header differs from central directory")
    extra_start = offset + _ZIP_LOCAL.size + name_len
    extra = _zip_read_exact(read_at, extra_start, extra_len, limit)
    # A local ZIP64 field means 64-bit descriptor sizes, whether or not the
    # 32-bit fields are saturated (APPNOTE 4.3.9.2).
    zip64 = (compressed == 0xffffffff or expanded == 0xffffffff or
             _zip64_optional_sizes(extra) is not None)
    compressed, expanded = _zip_local_sizes(extra, compressed, expanded)
    if flags & 8:
        require(crc in (0, entry.CRC) and compressed in (0, entry.compress_size) and
                expanded in (0, entry.file_size), "ZIP local streaming sizes or CRC differ")
    else:
        require(crc == entry.CRC and compressed == entry.compress_size and expanded == entry.file_size,
                "ZIP local member size or CRC differs")
    start = extra_start + extra_len
    require(start <= limit and 0 <= entry.compress_size <= limit - start,
            "ZIP compressed member exceeds archive span")
    end = start + entry.compress_size
    require(method in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
            "unsupported ZIP compression")
    if method == zipfile.ZIP_STORED:
        require(entry.compress_size == entry.file_size, "stored ZIP member length differs")
    if flags & 8:
        _zip_descriptor(read_at, end, limit, entry, zip64 or entry.compress_size > 0xffffffff or
                        entry.file_size > 0xffffffff)
    # Retain stdlib validation of local name, supported flags and overlap.
    with archive.open(entry):
        pass
    return start, end


def zip_member_ends(archive):
    """Bind every member to the next observed local header or central directory."""
    offsets = sorted(entry.header_offset for entry in archive.infolist())
    require(len(offsets) == len(set(offsets)) and all(0 <= x < archive.start_dir for x in offsets),
            "duplicate or invalid ZIP local header offsets")
    return dict(zip(offsets, offsets[1:] + [archive.start_dir]))


def _preflight_zip_layout(archive, limits, read_at, length, *, allow_empty):
    """Check all declared local spans before consuming any expanded member.

    The caller has already checked central directory count, names, member
    types and aggregate expansion. This preflight additionally binds the
    complete local-header, descriptor and neighbouring-member layout.
    """
    entries = archive.infolist()
    names = {entry.filename for entry in entries}
    require(len(names) == len(entries) and names == set(limits),
            "ZIP layout limit roster differs")
    ends = zip_member_ends(archive)
    for entry in entries:
        _zip_member_span(archive, entry, limits[entry.filename], read_at, length,
                         allow_empty=allow_empty, member_end=ends[entry.header_offset])
    return ends


def preflight_zip_layout(archive, limits, *, archive_bytes):
    """Preflight immutable evidence bytes against exact per-name limits."""
    require(isinstance(archive_bytes, bytes), "immutable ZIP bytes required")
    return _preflight_zip_layout(
        archive, limits, lambda offset, size: archive_bytes[offset:offset + size],
        len(archive_bytes), allow_empty=False)


def preflight_zip_file_layout(archive, limits, handle, length):
    """Preflight a wheel's complete member layout using bounded file reads."""
    require(type(length) is int and length >= 0, "invalid ZIP file length")
    def read_at(offset, size):
        handle.seek(offset)
        return handle.read(size)
    return _preflight_zip_layout(archive, limits, read_at, length, allow_empty=True)


def _iter_zip_member(archive, entry, maximum, read_at, length, *, allow_empty, member_end):
    start, end = _zip_member_span(archive, entry, maximum, read_at, length,
                                  allow_empty=allow_empty, member_end=member_end)
    count, crc = 0, 0
    if entry.compress_type == zipfile.ZIP_STORED:
        require(entry.compress_size == entry.file_size, "stored ZIP member length differs")
        for cursor in range(start, end, _ZIP_BLOCK):
            raw = _zip_read_exact(read_at, cursor, min(_ZIP_BLOCK, end - cursor), end)
            count += len(raw)
            crc = zlib.crc32(raw, crc)
            yield raw
    else:
        require(entry.compress_type == zipfile.ZIP_DEFLATED, "unsupported ZIP compression")
        decoder = zlib.decompressobj(-15)
        cursor, pending = start, b""
        while not decoder.eof:
            if not pending and cursor < end:
                stop = min(cursor + _ZIP_BLOCK, end)
                pending = _zip_read_exact(read_at, cursor, stop - cursor, end)
                cursor = stop
            # At the boundary, retain a one-byte expansion sentinel. Never
            # pass max_length=0 (which requests unbounded decompression).
            output = decoder.decompress(pending, min(_ZIP_BLOCK, entry.file_size - count + 1))
            require(count + len(output) <= entry.file_size,
                    "ZIP stream expands beyond declared member size")
            remaining = decoder.unconsumed_tail
            require(not decoder.unused_data, "trailing compressed ZIP member bytes")
            require(decoder.eof or output or len(remaining) < len(pending),
                    "incomplete or stalled ZIP member stream")
            pending = remaining
            if output:
                count += len(output)
                crc = zlib.crc32(output, crc)
                yield output
        require(cursor == end and not pending and not decoder.unused_data,
                "trailing compressed ZIP member bytes")
    require(count == entry.file_size and crc == entry.CRC,
            "ZIP member byte length or CRC differs")


def read_zip_member(archive, entry, maximum, *, archive_bytes):
    """Verify complete compressed framing, not just a declared output prefix."""
    require(isinstance(archive_bytes, bytes), "immutable ZIP bytes required")
    ends = zip_member_ends(archive)
    return b"".join(_iter_zip_member(archive, entry, maximum,
                    lambda offset, size: archive_bytes[offset:offset + size], len(archive_bytes),
                    allow_empty=False, member_end=ends[entry.header_offset]))


def iter_zip_file_member(archive, entry, maximum, handle, length, *, member_end):
    """Yield bounded verified blocks from one approved wheel member.

    The consumer MUST exhaust the iterator before accepting any result.
    No archive extraction occurs. The caller retains independent archive
    digest and before/after filesystem identity checks.
    """
    require(type(length) is int and length >= 0, "invalid ZIP file length")
    def read_at(offset, size):
        handle.seek(offset)
        return handle.read(size)
    yield from _iter_zip_member(archive, entry, maximum, read_at, length,
                                allow_empty=True, member_end=member_end)


# Use an explicit cross-version numeric-token limit: older supported
# Python builds may lack the newer default integer conversion safeguard.
MAX_JSON_NUMBER_CHARS = 4300
MAX_JSON_NESTING = 256
# A byte limit alone permits millions of tiny Python objects. These limits
# apply to syntactic containers/separators, not string contents; the wide
# container cap accommodates the 100,000-path and 100,000-case rosters.
MAX_JSON_STRUCTURAL_TOKENS = 4_000_000
MAX_JSON_CONTAINER_ITEMS = 250_000
_JSON_STRUCTURE = re.compile(rb'["\\{}\[\],:]')


def _json_int(token):
    require(len(token.lstrip("-")) <= MAX_JSON_NUMBER_CHARS,
            "JSON integer token exceeds limit")
    return int(token)


def _json_float(token):
    require(len(token) <= MAX_JSON_NUMBER_CHARS, "JSON float token exceeds limit")
    value = float(token)
    # parse_constant catches NaN/Infinity literals, not overflow from an
    # otherwise syntactically valid number such as 1e9999.
    require(math.isfinite(value), "nonfinite JSON value refused")
    return value


def _preflight_json_nesting(raw):
    """Bound depth, aggregate structure and per-container width before decoding.

    For valid JSON, commas plus one bound the number of array entries or
    object fields in a nonempty container. Count opening delimiters,
    commas and colons outside strings for the aggregate budget. The stack
    stores at most MAX_JSON_NESTING pairs and never materializes tokens or
    substrings. The native decoder still validates JSON grammar and values.
    """
    stack = []
    structural = 0
    quoted = False
    escaped_at = -1
    for match in _JSON_STRUCTURE.finditer(raw):
        position = match.start()
        character = raw[position]
        if quoted:
            if position == escaped_at:
                continue
            if character == 92:  # backslash
                escaped_at = position + 1
            elif character == 34:  # quote
                quoted = False
            continue
        if character == 34:
            quoted = True
        elif character in (91, 123):  # [ {
            structural += 1
            require(len(stack) < MAX_JSON_NESTING, "JSON nesting exceeds limit")
            stack.append([93 if character == 91 else 125, 0])
        elif character in (93, 125):  # ] }
            require(bool(stack) and stack[-1][0] == character, "invalid JSON structure")
            stack.pop()
        elif character in (44, 58):  # comma, colon
            structural += 1
            require(bool(stack), "invalid JSON structure")
            if character == 44:
                stack[-1][1] += 1
                require(stack[-1][1] < MAX_JSON_CONTAINER_ITEMS,
                        "JSON container item limit exceeded")
        require(structural <= MAX_JSON_STRUCTURAL_TOKENS, "JSON structure exceeds aggregate limit")
    require(not stack and not quoted, "incomplete JSON structure")


def decode_json(raw, maximum):
    """Decode bounded UTF-8 evidence without duplicate keys or nonfinite numbers."""
    require(type(maximum) is int and isinstance(raw, bytes) and 0 < len(raw) <= maximum,
            "bounded nonempty JSON input required")
    try:
        _preflight_json_nesting(raw)
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique,
                          parse_constant=_constant, parse_int=_json_int,
                          parse_float=_json_float)
    except (ValueError, UnicodeError, RecursionError, OverflowError) as exc:
        raise GateError("invalid JSON input") from exc


def read_json(path):
    return decode_json(_read_regular(path, MAX_DOC_BYTES, allow_empty=True), MAX_DOC_BYTES)


def write_json(path, value):
    """Publish a fully written exclusive receipt without replacing another file."""
    p = Path(path).absolute()
    require(not p.exists() and not p.is_symlink() and p.parent.is_dir(), "new output file required")
    raw = canonical(value) + b"\n"
    require(len(raw) <= MAX_DOC_BYTES, "output document exceeds limit")
    fd, temporary = tempfile.mkstemp(prefix=".issue160-gate-", dir=str(p.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        os.link(temporary, p)
    finally:
        os.unlink(temporary)


def _oid(value, object_format):
    size = {"sha1": 40, "sha256": 64}.get(object_format)
    require(size is not None and isinstance(value, str) and
            len(value) == size and all(ch in "0123456789abcdef" for ch in value),
            "full pinned Git object ID required")
    return value


def _path(value):
    require(isinstance(value, str) and 0 < len(value) <= MAX_PATH_BYTES,
            "unsupported Git path")
    try:
        size = len(value.encode("utf-8"))
    except UnicodeError as exc:
        raise GateError("unsupported Git path encoding") from exc
    require(isinstance(value, str) and bool(value) and size <= MAX_PATH_BYTES and
            not any(ord(ch) < 32 or ord(ch) == 127 for ch in value) and "\\" not in value,
            "unsupported Git path")
    parts = value.split("/")
    require(all(p not in ("", ".", "..") and p.casefold() != ".git" for p in parts),
            "unsafe Git path")
    return value


def _entry(value, object_format):
    if value is None:
        return None
    fields(value, ("mode", "type", "oid"))
    require(value["mode"] in MODES and MODES[value["mode"]] == value["type"], "invalid Git tree mode/type")
    _oid(value["oid"], object_format)
    return dict(value)


def _paths(entries):
    # Flat Git trees cannot simultaneously contain a blob/gitlink and any
    # descendant path. Cross-branch file/directory conflicts are explicit.
    leaves = set(entries)
    for path in leaves:
        parts = path.split("/")
        for i in range(1, len(parts)):
            prefix = "/".join(parts[:i])
            if prefix in leaves:
                yield prefix, path


def _tree(entries, object_format):
    require(isinstance(entries, dict) and len(entries) <= MAX_PATHS, "Git tree path limit exceeded")
    out = {_path(path): _entry(value, object_format) for path, value in entries.items()}
    require(all(v is not None for v in out.values()) and not any(_paths(out)), "invalid flat Git tree")
    return out


def _tree_digest(entries):
    return digest([{"path": path, **entries[path]} for path in sorted(entries)])


def parse_tree(raw, object_format):
    require(isinstance(raw, bytes) and len(raw) <= MAX_TREE_BYTES, "Git tree output exceeds limit")
    require(not raw or raw.endswith(b"\0"), "truncated Git tree output")
    count = raw.count(b"\0")
    require(count <= MAX_PATHS, "Git tree path limit exceeded")
    result = {}
    start = 0
    for _ in range(count):
        stop = raw.find(b"\0", start)
        # Bound the individual row before slicing or decoding it. A maximum
        # SHA-256 header has six mode bytes, two spaces, six kind bytes
        # and 64 hexadecimal bytes, followed by one tab.
        require(stop - start <= 79 + MAX_PATH_BYTES, "Git tree row exceeds limit")
        tab = raw.find(b"\t", start, stop)
        require(start < tab <= start + 78 and 0 < stop - tab - 1 <= MAX_PATH_BYTES,
                "malformed or unsupported Git tree entry")
        try:
            mode, kind, oid = raw[start:tab].decode("ascii").split(" ")
            path = _path(raw[tab + 1:stop].decode("utf-8"))
        except (ValueError, UnicodeError) as exc:
            raise GateError("malformed or unsupported Git tree entry") from exc
        require(path not in result, "duplicate Git tree path")
        result[path] = _entry({"mode": mode, "type": kind, "oid": oid}, object_format)
        start = stop + 1
    require(not any(_paths(result)), "invalid flat Git tree")
    return result


_COMMAND_BLOCK = 65536
_COMMAND_CLEANUP_SECONDS = 5


class CommandTimeout(GateError):
    """The subprocess did not complete its output and exit within the deadline."""


class CommandOutputLimit(GateError):
    """The subprocess emitted more stdout bytes than authorized."""


def _bounded_command(command, *, env, maximum, timeout, cwd=None, terminate_group_on_success=False):
    """Run a trusted local executable with a live stdout and time budget.

    The pipe reader retains at most maximum bytes plus a one-byte overflow
    sentinel; no unbounded temporary stdout file is created. Stderr is
    discarded rather than copied into private diagnostics. The deadline
    covers both EOF and process exit, including a process that closes stdout
    and then hangs. This is not a sandbox for untrusted executables.
    """
    require(type(maximum) is int and maximum >= 0 and
            type(timeout) in (int, float) and math.isfinite(timeout) and timeout > 0,
            "invalid Git command resource budget")
    require(type(terminate_group_on_success) is bool and
            (not terminate_group_on_success or os.name == "posix"),
            "POSIX process-group cleanup required")
    deadline = time.monotonic() + timeout
    process = None
    reader = None
    started = False
    completed = False
    output = queue.Queue(maxsize=1)
    group = os.name == "posix"
    group_stopped = False

    def stop_group():
        # Mark the attempt once, including an already-empty process group.
        # Avoid signalling a recycled process group ID on a second cleanup.
        nonlocal group_stopped
        if not group_stopped:
            group_stopped = True
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def consume(pipe):
        try:
            with pipe:
                raw = bytearray()
                while True:
                    block = pipe.read(min(_COMMAND_BLOCK, maximum - len(raw) + 1))
                    if not block:
                        break
                    require(len(block) <= maximum - len(raw),
                            "Git command output exceeds limit")
                    raw.extend(block)
            output.put((bytes(raw), None))
        except BaseException as exc:
            # Do not propagate subprocess content or arbitrary exception
            # messages into receipts; the caller receives fixed diagnostics.
            output.put((None, "overflow" if isinstance(exc, GateError) else "read"))

    try:
        process = subprocess.Popen(command, env=env, cwd=cwd, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                                   bufsize=0, start_new_session=group)
        reader = threading.Thread(target=consume, args=(process.stdout,), daemon=True)
        reader.start()
        started = True
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise CommandTimeout("local Git object read failed or timed out")
            try:
                raw, error = output.get(timeout=min(remaining, 0.05)
                                        if terminate_group_on_success else remaining)
                break
            except queue.Empty:
                # The acceptance runner historically stopped the entire
                # group when its stage leader exited. A leaked descendant
                # may still hold stdout open; stop it and drain buffered
                # bytes instead of turning a completed stage into a timeout.
                if terminate_group_on_success and process.poll() is not None:
                    stop_group()
        if error == "overflow":
            raise CommandOutputLimit("Git command output exceeds limit")
        require(error is None, "local Git object read failed or timed out")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise CommandTimeout("local Git object read failed or timed out")
        code = process.wait(timeout=remaining)
        completed = True
        return code, raw
    except subprocess.TimeoutExpired as exc:
        raise CommandTimeout("local Git object read failed or timed out") from exc
    except (OSError, RuntimeError) as exc:
        raise GateError("local Git object read failed or timed out") from exc
    finally:
        if process is not None and (not completed or terminate_group_on_success):
            # Git is launched in a new POSIX session, so timeout/overflow
            # also stops a descendant that retains its stdout pipe.
            # On other systems kill the directly spawned process only.
            try:
                if group:
                    stop_group()
                elif process.poll() is None:
                    process.kill()
            except ProcessLookupError:
                pass
            finally:
                try:
                    process.wait(timeout=_COMMAND_CLEANUP_SECONDS)
                except subprocess.TimeoutExpired as exc:
                    raise GateError("local Git command cleanup timed out") from exc
                if not started:
                    process.stdout.close()
        if started:
            # A descendant retaining a pipe on a non-POSIX host must not
            # make the caller block indefinitely on close or join.
            reader.join(timeout=_COMMAND_CLEANUP_SECONDS)
            require(not reader.is_alive(), "local Git command reader cleanup timed out")


class Git:
    """Pinned object reads from a trusted local repository only."""
    def __init__(self, repository):
        path = Path(repository).resolve(strict=True)
        require(path.is_dir(), "existing local Git repository required")
        self.repository = str(path)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0",
                        GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1",
                        LC_ALL="C", GIT_PROTOCOL_FROM_USER="0", GIT_ALLOW_PROTOCOL="")
        self._commits = set()
        self.object_format = self._run("rev-parse", "--show-object-format").decode("ascii").strip()
        require(self.object_format in ("sha1", "sha256"), "unsupported Git object format")

    def _run(self, *args, allow_one=False):
        # No shell and no source-controlled script invocation. No remote
        # protocols or lazy fetch of missing objects. Use trusted Git/OS.
        command = ["git", "--no-pager", "-c", "core.hooksPath=" + os.devnull,
                   "-C", self.repository, *args]
        code, raw = _bounded_command(command, env=self.env, maximum=MAX_TREE_BYTES,
                                     timeout=GIT_TIMEOUT)
        if allow_one:
            require(code in (0, 1), "Git ancestry check failed")
            return code == 0
        require(code == 0, "pinned Git object unavailable")
        return raw

    def commit(self, oid):
        oid = _oid(oid, self.object_format)
        # An object ID fixes its content, so its type cannot change. Remember
        # successes only; every tree or ancestry read still goes to Git.
        if oid not in self._commits:
            require(self._run("cat-file", "-t", oid) == b"commit\n", "exact commit object required")
            self._commits.add(oid)
        return oid

    def ancestor(self, parent, child):
        return self._run("merge-base", "--is-ancestor", self.commit(parent), self.commit(child), allow_one=True)

    def tree(self, commit):
        raw = self._run("ls-tree", "-r", "-z", "--full-tree", self.commit(commit))
        return parse_tree(raw, self.object_format)


def compare(base, integration, protected, object_format):
    """Exact three-way path classification; never infer semantic equivalence."""
    base, integration, protected = (_tree(t, object_format) for t in (base, integration, protected))
    paths = sorted(set(base) | set(integration) | set(protected))
    require(len(paths) <= MAX_PATHS, "combined Git path limit exceeded")
    expected = {}
    changes = []
    unresolved = set()
    counts = {"integration_only": 0, "protected_only": 0, "identical_change": 0, "divergent_change": 0}
    for path in paths:
        b, i, p = base.get(path), integration.get(path), protected.get(path)
        if i == b and p == b:
            selected = b
        else:
            if i == p:
                state, selected = "identical_change", i
            elif i == b:
                state, selected = "protected_only", p
            elif p == b:
                state, selected = "integration_only", i
            else:
                state, selected = "divergent_change", None
                unresolved.add(path)
            counts[state] += 1
            changes.append({"path": path, "state": state, "base": b, "integration": i,
                            "protected": p, "automatic_expected": selected if state != "divergent_change" else None})
        if selected is not None:
            expected[path] = selected
    # Directory/file conflicts may involve different path names even when
    # the flat-path deltas are disjoint. Include every involved path.
    prefix_conflicts = sorted(set(_paths(expected)))
    for prefix, child in prefix_conflicts:
        unresolved.update((prefix, child))
    return {"counts": counts, "changes": changes, "unresolved_paths": sorted(unresolved),
            "file_directory_conflicts": [{"file": a, "descendant": b} for a, b in prefix_conflicts],
            "automatic_tree": expected}


def plan(repository, base, integration, protected):
    git = Git(repository)
    fmt = git.object_format
    commits = {"base": git.commit(base), "integration": git.commit(integration), "protected": git.commit(protected)}
    require(git.ancestor(base, integration) and git.ancestor(base, protected),
            "both branches must descend from the pinned base")
    trees = {key: git.tree(oid) for key, oid in commits.items()}
    result = compare(trees["base"], trees["integration"], trees["protected"], fmt)
    return seal(PLAN, {"object_format": fmt, "commits": commits,
        "tree_digests": {k: _tree_digest(v) for k, v in trees.items()},
        "tree_path_counts": {k: len(v) for k, v in trees.items()},
        "changed_path_counts": result["counts"], "changed_paths": result["changes"],
        "unresolved_paths": result["unresolved_paths"],
        "file_directory_conflicts": result["file_directory_conflicts"],
        "exact_automatic_union_available": not result["unresolved_paths"],
        "automatic_union_tree_sha256": _tree_digest(result["automatic_tree"]) if not result["unresolved_paths"] else None,
        "ci_passed": False, "clinical_validation": False, "merge_authorized": False,
        "deployment_authorized": False})


def verify_plan(repository, supplied, expected):
    p = open_envelope(supplied, PLAN, expected)
    commits = fields(p["commits"], ("base", "integration", "protected"))
    rebuilt = plan(repository, commits["base"], commits["integration"], commits["protected"])
    require(canonical(rebuilt) == canonical(supplied), "pinned source plan does not reproduce")
    return p


def freeze_resolutions(repository, supplied, expected_plan, spec):
    """Commit explicit externally reviewed deviations; no automatic conflict waiver.

    Each divergent/prefix-conflict path must appear. Additional deviations
    are allowed only as explicit integration edits with independent basis.
    The spec is not proof that its external review actually occurred.
    """
    p = verify_plan(repository, supplied, expected_plan)
    fields(spec, ("history_mode", "history_basis_sha256", "rows"))
    mode = spec["history_mode"]
    require(mode in ("both_ancestors", "content_only"), "unsupported ancestry mode")
    if mode == "content_only":
        _digest(spec["history_basis_sha256"])
    else:
        require(spec["history_basis_sha256"] is None, "unexpected ancestry exception basis")
    rows = spec["rows"]
    require(isinstance(rows, list) and len(rows) <= MAX_RESOLUTIONS, "resolution count exceeds limit")
    git = Git(repository)
    trees = [git.tree(p["commits"][k]) for k in ("base", "integration", "protected")]
    result = compare(*trees, p["object_format"])
    automatic = result["automatic_tree"]
    expected = dict(automatic)
    unresolved = set(p["unresolved_paths"])
    seen = set()
    out = []
    for row in rows:
        fields(row, ("path", "expected", "basis_sha256"))
        path = _path(row["path"])
        require(path not in seen, "duplicate reviewed resolution path")
        seen.add(path)
        entry = _entry(row["expected"], p["object_format"])
        state = "conflict_resolution" if path in unresolved else "explicit_integration_edit"
        if state == "explicit_integration_edit":
            require(entry != automatic.get(path), "redundant resolution for automatic change")
        if entry is None:
            expected.pop(path, None)
        else:
            expected[path] = entry
        out.append({"path": path, "expected": entry, "kind": state, "basis_sha256": _digest(row["basis_sha256"])})
    require(unresolved <= seen, "every conflict requires an explicit reviewed resolution")
    require(len(expected) <= MAX_PATHS and not any(_paths(expected)),
            "reviewed resolutions do not define a valid combined Git tree")
    return seal(RESOLUTIONS, {"plan_sha256": expected_plan, "history_mode": mode,
        "history_basis_sha256": spec["history_basis_sha256"], "rows": sorted(out, key=lambda x: x["path"]),
        "external_review_verified_by_software": False, "merge_authorized": False,
        "clinical_validation": False, "deployment_authorized": False})


def _verify_resolutions(repository, supplied, expected_plan, resolutions, expected_resolutions):
    p = open_envelope(resolutions, RESOLUTIONS, expected_resolutions)
    require(p["plan_sha256"] == expected_plan, "resolution document belongs to another source plan")
    spec = {"history_mode": p["history_mode"], "history_basis_sha256": p["history_basis_sha256"],
            "rows": [{k: row[k] for k in ("path", "expected", "basis_sha256")} for row in p["rows"]]}
    rebuilt = freeze_resolutions(repository, supplied, expected_plan, spec)
    require(canonical(rebuilt) == canonical(resolutions), "reviewed resolution document does not reproduce")
    return p


def check(repository, supplied, expected_plan, candidate, resolutions=None, expected_resolutions=None):
    """Verify exact combined candidate content and report every difference.

    Does not execute tests, import candidate Python, modify a ref or assert
    that a candidate is safe to deploy. Candidate may be a merge commit or
    an explicitly reviewed squash/rebase with identical accounted content.
    """
    p = verify_plan(repository, supplied, expected_plan)
    git = Git(repository)
    candidate = git.commit(candidate)
    fmt = git.object_format
    commits = p["commits"]
    base, integration, protected = (git.tree(commits[k]) for k in ("base", "integration", "protected"))
    result = compare(base, integration, protected, fmt)
    unresolved = set(result["unresolved_paths"])
    expected = dict(result["automatic_tree"])
    require((resolutions is None) == (expected_resolutions is None), "resolution and independent pin required together")
    resolution_pin = None
    if resolutions is None:
        history_mode = "both_ancestors"
    else:
        rp = _verify_resolutions(repository, supplied, expected_plan, resolutions, expected_resolutions)
        resolution_pin = expected_resolutions
        history_mode = rp["history_mode"]
        for row in rp["rows"]:
            path, selected = row["path"], row["expected"]
            require(path in unresolved or expected.get(path) != selected, "redundant reviewed integration edit")
            if selected is None:
                expected.pop(path, None)
            else:
                expected[path] = selected
            unresolved.discard(path)
    # A resolved flat-path conflict may still produce an impossible
    # file/directory tree; never report it as an exact expected union.
    remaining_prefix = sorted(set(_paths(expected)))
    actual = git.tree(candidate)
    differences = []
    for path in sorted(set(expected) | set(actual) | unresolved):
        want, have = expected.get(path), actual.get(path)
        if path in unresolved:
            reason = "unresolved_source_conflict"
        elif want == have:
            continue
        elif want is None:
            reason = "unexpected_candidate_path"
        elif have is None:
            reason = "missing_candidate_path"
        else:
            reason = "candidate_content_or_mode_differs"
        differences.append({"path": path, "state": reason, "expected": want, "actual": have})
    ancestors = {k: git.ancestor(oid, candidate) for k, oid in commits.items()}
    ancestry_ok = ancestors["base"] and (history_mode == "content_only" or
                                         (ancestors["integration"] and ancestors["protected"]))
    exact = not differences and not unresolved and not remaining_prefix
    return seal(REPORT, {"plan_sha256": expected_plan, "resolution_sha256": resolution_pin,
        "candidate_commit": candidate, "candidate_tree_sha256": _tree_digest(actual),
        "expected_tree_sha256": _tree_digest(expected) if not unresolved and not remaining_prefix else None,
        "candidate_path_count": len(actual), "expected_path_count": len(expected),
        "history_mode": history_mode, "ancestor_checks": ancestors,
        "required_ancestry_satisfied": ancestry_ok, "remaining_unresolved_paths": sorted(unresolved),
        "remaining_file_directory_conflicts": [{"file": a, "descendant": b} for a, b in remaining_prefix],
        "differences": differences, "exact_content_matches": exact,
        "source_content_gate_passed": exact and ancestry_ok,
        "candidate_code_executed": False, "full_integration_tests_verified": False,
        "ci_passed": False, "security_review_verified": False, "clinical_validation": False,
        "merge_authorized": False, "deployment_authorized": False})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=Path, required=True)
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("plan", "resolve", "check"):
        p = sub.add_parser(command)
        p.add_argument("--output", type=Path, required=True)
        if command == "plan":
            for k in ("base", "integration", "protected"):
                p.add_argument("--" + k, required=True)
        else:
            p.add_argument("--plan", type=Path, required=True)
            p.add_argument("--plan-sha256", required=True)
            if command == "resolve":
                p.add_argument("--spec", type=Path, required=True)
            else:
                p.add_argument("--candidate", required=True)
                p.add_argument("--resolutions", type=Path)
                p.add_argument("--resolutions-sha256")
    a = parser.parse_args(argv)
    try:
        if a.command == "plan":
            result = plan(a.repository, a.base, a.integration, a.protected)
        elif a.command == "resolve":
            result = freeze_resolutions(a.repository, read_json(a.plan), a.plan_sha256, read_json(a.spec))
        else:
            result = check(a.repository, read_json(a.plan), a.plan_sha256, a.candidate,
                           read_json(a.resolutions) if a.resolutions else None, a.resolutions_sha256)
        write_json(a.output, result)
        print(result["sha256"])
        return 3 if a.command == "check" and not result["payload"]["source_content_gate_passed"] else 0
    except (GateError, OSError, TypeError, KeyError, AttributeError, ArithmeticError, RecursionError):
        print("Integration source gate failed; verify exact local commits, independent pins and output path.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
