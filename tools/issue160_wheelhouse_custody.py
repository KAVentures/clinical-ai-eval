"""Portable custody for the original independently approved release wheelhouse.

This copies only the canonical release manifest and original approved wheels.
It neither installs packages nor captures an installed workspace. A distinct
archive digest must be independently retained; neither digest authenticates
publishers, the runner, or clinical claims. Use private stopped review roots.
"""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import stat
import struct
import sys
import tempfile
import zipfile

if __package__:
    from . import issue160_integration_gate as gate
    from . import issue160_release_payload as app
    from . import offline_release as release
else:
    import issue160_integration_gate as gate
    import issue160_release_payload as app
    import offline_release as release

SCHEMA = "issue160-approved-wheelhouse-custody/1"
# This intentionally narrower portable layout avoids ZIP64 and unbounded
# central-directory allocation. Larger original wheelhouses remain supported
# by the existing directory-based verifier, not by this transfer format.
MAX_WHEELHOUSE_BYTES = 1024**3
MAX_ARCHIVE_BYTES = MAX_WHEELHOUSE_BYTES + 8 * 1024**2
MAX_CENTRAL_BYTES = 256 * 1024
CHUNK = 1024 * 1024
STAMP = (1980, 1, 1, 0, 0, 0)
REGULAR_MODE = stat.S_IFREG | 0o600
EOCD = struct.Struct("<4s4H2LH")
LOCAL = struct.Struct("<4s5H3I2H")
FLAGS = ("publisher_authenticity_verified", "original_runner_identity_attested",
         "historical_runner_bytes_independently_observed", "installed_runtime_integrity_verified",
         "software_supply_chain_safety_established", "clinical_validation", "merge_authorized",
         "deployment_authorized")


class CustodyError(ValueError):
    """Malformed, unavailable or unsupported portable release evidence."""


def require(condition, message):
    if not condition:
        raise CustodyError(message)


def same(a, b, message):
    require(gate.canonical(a) == gate.canonical(b), message)


def _unchanged(before, after):
    fields = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")
    return all(getattr(before, field) == getattr(after, field) for field in fields)


def _stream(source, expected, limit, destination=None):
    require(type(expected) is int and 0 <= expected <= limit, "declared stream length exceeds limit")
    total = 0
    digest = hashlib.sha256()
    while True:
        block = source.read(min(CHUNK, expected - total + 1))
        if not block:
            break
        total += len(block)
        require(total <= expected, "stream exceeds declared length")
        digest.update(block)
        if destination is not None:
            destination.write(block)
    require(total == expected, "stream ended before declared length")
    return {"bytes": total, "sha256": digest.hexdigest()}


def _name(value):
    require(isinstance(value, str) and 0 < len(value) <= 255 and
            (value == release.MANIFEST or release.WHEEL.fullmatch(value)),
            "unsupported portable wheelhouse member name")
    require(value not in (".", "..") and "/" not in value and "\\" not in value and ":" not in value,
            "unsafe portable wheelhouse member name")
    return value


def _new_path(path):
    path = Path(path).absolute()
    require(path.parent.is_dir() and not path.parent.is_symlink() and
            not path.exists() and not path.is_symlink(), "new private output path required")
    return path.parent.resolve(strict=True) / path.name


def _outside(path, root):
    require(path != root and root not in path.parents, "write output outside approved wheelhouse")


def _archive_layout(handle, size):
    """Bound the central directory before constructing Python's ZipFile.

    This is the exact single-disk, comment-free, non-ZIP64 layout emitted by
    this tool, not a generic importer for arbitrary provider ZIP archives.
    """
    require(EOCD.size < size <= MAX_ARCHIVE_BYTES, "portable archive size outside limits")
    handle.seek(size - EOCD.size)
    raw = handle.read(EOCD.size)
    require(len(raw) == EOCD.size, "missing archive end record")
    sig, disk, central_disk, local_count, count, central_size, central_offset, comment = EOCD.unpack(raw)
    require(sig == b"PK\x05\x06" and disk == central_disk == comment == 0 and local_count == count and
            2 <= count <= release.MAX_WHEELS + 1 and 0 < central_size <= MAX_CENTRAL_BYTES and
            0 < central_offset and central_offset + central_size + EOCD.size == size,
            "unsupported or oversized archive directory")
    handle.seek(0)
    require(handle.read(4) == b"PK\x03\x04", "portable archive has a preamble or invalid header")
    handle.seek(0)
    return count, central_offset, central_size


def _roster(archive, count, central_offset, central_size):
    infos = archive.infolist()
    require(len(infos) == count and archive.start_dir == central_offset and not archive.comment,
            "archive directory differs from end record")
    names = [_name(info.filename) for info in infos]
    require(names == sorted(names) and len({name.casefold() for name in names}) == len(names) and
            release.MANIFEST in names, "canonical exact archive roster required")
    require(sum(46 + len(name.encode("ascii")) for name in names) == central_size,
            "unexpected bytes in portable central directory")
    previous_offset = -1
    expanded = 0
    for info in infos:
        require(info.orig_filename == info.filename and not info.is_dir() and info.flag_bits == 0 and
                info.compress_type == zipfile.ZIP_STORED and info.compress_size == info.file_size and
                info.create_system == 3 and info.external_attr == REGULAR_MODE << 16 and
                info.internal_attr == info.volume == info.reserved == 0 and
                info.date_time == STAMP and not info.extra and not info.comment and
                0 <= info.header_offset < central_offset and info.header_offset > previous_offset,
                "unsupported portable archive member metadata")
        require(previous_offset != -1 or info.header_offset == 0, "unexpected initial archive offset")
        previous_offset = info.header_offset
        limit = release.MAX_MANIFEST if info.filename == release.MANIFEST else MAX_WHEELHOUSE_BYTES
        require(0 < info.file_size <= limit, "portable member size exceeds limit")
        if info.filename != release.MANIFEST:
            expanded += info.file_size
            require(expanded <= MAX_WHEELHOUSE_BYTES, "portable wheelhouse total exceeds limit")
    return dict(zip(names, infos))


def _local_layout(handle, members, central_offset):
    """Prove contiguous local headers, exact member names and no extra bytes.

    ZipFile validates member contents on reading, but can otherwise tolerate
    unreferenced data between entries or local extra fields. A custody transfer
    may contain only the selected wheel/manifest bytes and canonical headers.
    """
    offset = 0
    for name, info in members.items():
        require(info.header_offset == offset, "unreferenced bytes or noncontiguous archive members")
        handle.seek(offset)
        raw = handle.read(LOCAL.size)
        require(len(raw) == LOCAL.size, "truncated portable local header")
        sig, version, flags, method, mtime, mdate, crc, packed, size, name_len, extra_len = LOCAL.unpack(raw)
        encoded = name.encode("ascii")
        require(sig == b"PK\x03\x04" and version == info.extract_version and flags == method == mtime == 0 and
                mdate == 33 and crc == info.CRC and packed == size == info.file_size and
                name_len == len(encoded) and extra_len == 0 and handle.read(name_len) == encoded,
                "local header differs from portable central directory")
        offset += LOCAL.size + name_len + size
        require(offset <= central_offset, "portable member extends into central directory")
    require(offset == central_offset, "unreferenced bytes before portable central directory")


def _write_member(archive, info, target, expected, limit):
    # New file in a private staging directory. No zip extraction API, link
    # handling, member-derived directory creation or arbitrary path resolution.
    fd = os.open(str(target), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as output, archive.open(info) as source:
        measured = _stream(source, info.file_size, limit, output)
        output.flush()
        os.fsync(output.fileno())
    if expected is not None:
        same(measured, expected, "portable member bytes differ from original approval")
    return measured


def _wheel_record(record):
    gate.fields(record, ("name", "version", "sha256", "bytes"))
    gate._digest(record["sha256"])
    require(type(record["bytes"]) is int and 0 < record["bytes"] <= MAX_WHEELHOUSE_BYTES,
            "approved wheel size outside portable limits")
    return {"bytes": record["bytes"], "sha256": record["sha256"]}


def _inspect_into(path, archive_pin, release_id, staging):
    """Verify exact archive, manifest approval and canonical wheel bytes."""
    gate._digest(archive_pin)
    gate._digest(release_id)
    path = Path(path)
    require(not path.is_symlink(), "linked portable archive refused")
    with app._regular_open(path) as handle:
        before = os.fstat(handle.fileno())
        measured = _stream(handle, before.st_size, MAX_ARCHIVE_BYTES)
        same(measured["sha256"], archive_pin, "portable archive differs from independent pin")
        count, central_offset, central_size = _archive_layout(handle, before.st_size)
        try:
            with zipfile.ZipFile(handle, mode="r", allowZip64=False) as archive:
                members = _roster(archive, count, central_offset, central_size)
                _local_layout(handle, members, central_offset)
                manifest = _write_member(archive, members[release.MANIFEST], staging / release.MANIFEST,
                                         None, release.MAX_MANIFEST)
                approved = release._manifest(staging, release_id)
                wheels = approved["wheels"]
                require(isinstance(wheels, dict) and 1 <= len(wheels) <= release.MAX_WHEELS,
                        "bounded approved wheel roster required")
                same(sorted(members), sorted([release.MANIFEST, *wheels]), "archive member roster differs from approval")
                total = 0
                for name, record in sorted(wheels.items()):
                    _name(name)
                    require(name != release.MANIFEST, "manifest cannot be a wheel")
                    expected = _wheel_record(record)
                    total += expected["bytes"]
                    require(total <= MAX_WHEELHOUSE_BYTES and members[name].file_size == expected["bytes"],
                            "archive wheel length differs from approved roster")
                    _write_member(archive, members[name], staging / name, expected, MAX_WHEELHOUSE_BYTES)
            require(_unchanged(before, os.fstat(handle.fileno())), "portable archive changed during inspection")
        except (zipfile.BadZipFile, EOFError, RuntimeError, UnicodeError, struct.error) as exc:
            raise CustodyError("malformed portable wheelhouse archive") from exc
    # Reuse the canonical verifier, including original archive metadata,
    # distribution identities, target compatibility and complete approval.
    checked = release.verify(staging, release_id)
    same(checked, approved, "staged approval changed during inspection")
    return gate.seal(SCHEMA, {"archive_sha256": archive_pin, "archive_bytes": measured["bytes"],
                             "release_id": release_id, "source_commit": checked["source_commit"],
                             "version": checked["version"], "target": checked["target"],
                             "manifest": manifest, "wheels": checked["wheels"],
                             "wheel_count": len(checked["wheels"]),
                             "approved_wheelhouse_bytes_verified": True,
                             **{name: False for name in FLAGS}})


def _publish_directory(staging, destination, names):
    """Publish to a fresh root exclusively, with the approval manifest last.

    This is not a transactional filesystem or concurrent-writer defense.
    The destination parent is independently controlled and no consumer may
    access the directory until the command succeeds. A failure removes only
    the newly created private staging destination.
    """
    destination.mkdir(mode=0o700)
    try:
        for name in [*names, release.MANIFEST]:
            _name(name)
            source = staging / name
            target = destination / name
            os.link(source, target)  # same private parent/filesystem; exclusive
            source.unlink()
    except BaseException:
        shutil.rmtree(destination)
        raise


def inspect(archive, archive_pin, release_id, destination=None):
    """Replay original portable bytes or restore only the approved wheelhouse."""
    target = None if destination is None else _new_path(destination)
    parent = None if target is None else target.parent
    with tempfile.TemporaryDirectory(prefix=".issue160-wheelhouse-", dir=parent) as tmp:
        staging = Path(tmp)
        result = _inspect_into(archive, archive_pin, release_id, staging)
        if target is not None:
            _publish_directory(staging, target, sorted(result["payload"]["wheels"]))
            try:
                checked = release.verify(target, release_id)
                same(checked["wheels"], result["payload"]["wheels"], "published wheelhouse differs from verified staging")
            except BaseException:
                shutil.rmtree(target)
                raise
        return result


def _zip_info(name, size):
    info = zipfile.ZipInfo(_name(name), STAMP)
    info.create_system = 3
    info.external_attr = REGULAR_MODE << 16
    info.compress_type = zipfile.ZIP_STORED
    info.file_size = size
    return info


def _pack_into(bundle, release_id, temporary):
    approved = release.verify(bundle, release_id)
    wheels = approved["wheels"]
    require(1 <= len(wheels) <= release.MAX_WHEELS, "approved wheel roster exceeds portable limit")
    names = sorted([release.MANIFEST, *wheels])
    require(len({name.casefold() for name in names}) == len(names), "case-aliased wheelhouse roster")
    total = sum(_wheel_record(record)["bytes"] for record in wheels.values())
    require(total <= MAX_WHEELHOUSE_BYTES, "approved wheelhouse exceeds portable size limit")
    with zipfile.ZipFile(temporary, mode="w", compression=zipfile.ZIP_STORED, allowZip64=False) as archive:
        for name in names:
            _name(name)
            expected = None if name == release.MANIFEST else _wheel_record(wheels[name])
            limit = release.MAX_MANIFEST if name == release.MANIFEST else MAX_WHEELHOUSE_BYTES
            with app._regular_open(bundle / name) as source:
                before = os.fstat(source.fileno())
                require(0 < before.st_size <= limit, "approved wheelhouse member exceeds portable limit")
                with archive.open(_zip_info(name, before.st_size), mode="w") as output:
                    measured = _stream(source, before.st_size, limit, output)
                require(_unchanged(before, os.fstat(source.fileno())), "source wheelhouse member changed during pack")
                if expected is not None:
                    same(measured, expected, "source wheel bytes differ from approval")
    with app._regular_open(temporary) as handle:
        info = os.fstat(handle.fileno())
        measured = _stream(handle, info.st_size, MAX_ARCHIVE_BYTES)
        require(_unchanged(info, os.fstat(handle.fileno())), "archive changed during pack")
    # Independently inspect the completed exact archive before publishing it.
    result = inspect(temporary, measured["sha256"], release_id)
    same(result["payload"]["wheels"], approved["wheels"], "packed wheel roster differs from original approval")
    return result


def pack(bundle, release_id, output_archive):
    gate._digest(release_id)
    bundle = release.root(bundle)
    output = _new_path(output_archive)
    _outside(output, bundle)
    fd, name = tempfile.mkstemp(prefix=".issue160-wheelhouse-", suffix=".zip", dir=output.parent)
    os.close(fd)
    temporary = Path(name)
    try:
        result = _pack_into(bundle, release_id, temporary)
        # Publish only a fully verified artifact. No overwrite or branch-like
        # replacement semantics, including a concurrent output collision.
        with app._regular_open(temporary) as handle:
            os.fsync(handle.fileno())
        os.link(temporary, output)
        return result
    finally:
        temporary.unlink()


def verify(report, report_pin, archive, archive_pin, release_id):
    gate.open_envelope(report, SCHEMA, report_pin)
    result = inspect(archive, archive_pin, release_id)
    same(result, report, "portable wheelhouse custody report differs from replay")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("pack", "inspect", "restore", "verify"):
        sub = commands.add_parser(action)
        sub.add_argument("--approve-release", required=True)
        sub.add_argument("--output-report", required=True)
        if action == "pack":
            sub.add_argument("--bundle", required=True)
            sub.add_argument("--output-archive", required=True)
        else:
            sub.add_argument("--archive", required=True)
            sub.add_argument("--archive-sha256", required=True)
        if action == "restore":
            sub.add_argument("--destination", required=True)
        if action == "verify":
            sub.add_argument("--report", required=True)
            sub.add_argument("--report-sha256", required=True)
    args = parser.parse_args(argv)
    try:
        output = _new_path(args.output_report)
        if args.action == "pack":
            bundle = release.root(args.bundle)
            archive_output = _new_path(args.output_archive)
            _outside(output, bundle)
            require(output != archive_output, "archive and report outputs must differ")
            result = pack(bundle, args.approve_release, archive_output)
        elif args.action == "verify":
            result = verify(gate.read_json(args.report), args.report_sha256, args.archive,
                            args.archive_sha256, args.approve_release)
        else:
            destination = _new_path(args.destination) if args.action == "restore" else None
            if destination is not None:
                _outside(output, destination)
            result = inspect(args.archive, args.archive_sha256, args.approve_release, destination)
        gate.write_json(output, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError, struct.error):
        print("Portable wheelhouse custody unavailable or inconsistent; no release conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
