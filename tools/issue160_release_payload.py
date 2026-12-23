"""Read-only application wheel source and installed-payload comparison.

This is deliberately not a package installer, runtime attestation, dependency
verifier, SBOM, or clinical/deployment gate. Run from independently trusted
review tools, with the approved wheelhouse and stopped, IT-controlled release.
The candidate package is never imported or executed by this module.
"""
from __future__ import annotations

import argparse
import base64
import csv
import email.parser
import hashlib
import os
from pathlib import Path
import re
import stat
import sys
import zipfile

if __package__:
    from . import issue160_integration_gate as gate
else:
    import issue160_integration_gate as gate

SCHEMA = "issue160-application-payload/1"
MAX_FILES = 12000
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_TOTAL_BYTES = 512 * 1024 * 1024
MAX_PATH = 1024
PACKAGE_ROOTS = ("caeval", "targets")
RUNTIME_SUFFIXES = {"tests": (".yaml",), "configs": (".toml",),
                    "prompts": (".txt",), "schemas": (".json",),
                    "casepacks": (".py", ".json")}
GENERATED_METADATA = frozenset(("RECORD", "INSTALLER", "REQUESTED", "direct_url.json"))
FLAGS = ("clinical_validation", "merge_authorized", "deployment_authorized",
         "installed_runtime_integrity_verified", "dependency_integrity_verified",
         "build_reproducibility_established", "wheel_authenticity_established",
         "concurrent_mutation_protection_established")
HEX = re.compile(r"[0-9a-f]{64}\Z")
OID = re.compile(r"[0-9a-f]{40}\Z")


class PayloadError(ValueError):
    """Unsupported, malformed or unavailable application payload."""


def require(condition, message):
    if not condition:
        raise PayloadError(message)


def _path(value):
    require(isinstance(value, str) and 0 < len(value) <= MAX_PATH and
            all(32 <= ord(c) < 127 for c in value) and "\\" not in value and ":" not in value,
            "unsupported application payload path")
    require(all(p not in ("", ".", "..") and p.casefold() != ".git" and
                not p.endswith((".", " ")) for p in value.split("/")), "unsafe application payload path")
    return value


def _digest(value):
    require(isinstance(value, str) and HEX.fullmatch(value), "invalid SHA-256 pin")
    return value


def _oid(value):
    require(isinstance(value, str) and OID.fullmatch(value), "invalid Git blob pin")
    return value


def _source_target(path):
    """Exact audited build layout; new file kinds require explicit review."""
    if path == "selection_rules.yaml":
        return "caeval/_data/" + path
    parts = path.split("/")
    if len(parts) < 2:
        return None
    if parts[0] in PACKAGE_ROOTS:
        require("_data" not in parts and "__pycache__" not in parts and path.endswith(".py"),
                "unsupported tracked application package file")
        return path
    if parts[0] in RUNTIME_SUFFIXES:
        if "private_qualification" in parts or "__pycache__" in parts:
            return None
        require(path.endswith(RUNTIME_SUFFIXES[parts[0]]), "unsupported tracked runtime data file")
        return "caeval/_data/" + path
    return None


def expected_sources(tree):
    """Map the pinned Git tree's selected regular source blobs to wheel paths."""
    require(isinstance(tree, dict), "complete pinned Git tree required")
    rows = {}
    folded = set()
    for path, entry in sorted(tree.items()):
        target = _source_target(path)
        if target is None:
            continue
        target = _path(target)
        require(isinstance(entry, dict) and entry.get("type") == "blob" and
                entry.get("mode") in ("100644", "100755"), "application source must be a regular Git blob")
        require(target.casefold() not in folded, "colliding application source paths")
        folded.add(target.casefold())
        rows[target] = {"source_path": _path(path), "git_blob_sha1": _oid(entry.get("oid"))}
        require(len(rows) <= MAX_FILES, "application source roster exceeds limit")
    require({"caeval/__init__.py", "targets/__init__.py", "caeval/_data/selection_rules.yaml"} <= set(rows),
            "required application sources absent")
    return rows


def _hashes(raw):
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
            "git_blob_sha1": hashlib.sha1(("blob %d\0" % len(raw)).encode("ascii") + raw).hexdigest()}


def _regular_open(path):
    path = Path(path)
    initial = path.lstat()
    require(stat.S_ISREG(initial.st_mode) and initial.st_nlink == 1,
            "regular unlinked file required")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) |
                 getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        handle = os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise
    try:
        require(_stable_identity(path, initial, handle), "installed file changed during open")
        return handle
    except BaseException:
        handle.close()
        raise


def _stable_identity(path, before, handle):
    """Compare full observed metadata and final path, not only file size."""
    expected = gate._file_identity(before)
    return (gate._file_identity(os.fstat(handle.fileno())) == expected and
            gate._file_identity(Path(path).lstat()) == expected)


def _file_hash(path, remaining):
    with _regular_open(path) as handle:
        before = os.fstat(handle.fileno())
        require(0 <= before.st_size <= min(MAX_FILE_BYTES, remaining), "installed payload exceeds size limit")
        count = 0
        digest = hashlib.sha256()
        blob = hashlib.sha1(("blob %d\0" % before.st_size).encode("ascii"))
        while True:
            block = handle.read(min(65536, before.st_size - count + 1))
            if not block:
                break
            count += len(block)
            require(count <= before.st_size, "installed file changed during read")
            digest.update(block)
            blob.update(block)
        require(count == before.st_size and _stable_identity(path, before, handle),
                "installed file changed during read")
        return {"bytes": count, "sha256": digest.hexdigest(), "git_blob_sha1": blob.hexdigest()}


def _wheel_member_hash(archive, entry, maximum, handle, length, member_end, *, retain=False, git_blob=False):
    """Hash verified expanded member blocks without retaining ordinary wheel files."""
    digest = hashlib.sha256()
    blob = hashlib.sha1(("blob %d\0" % entry.file_size).encode("ascii")) if git_blob else None
    pieces = [] if retain else None
    count = 0
    for block in gate.iter_zip_file_member(archive, entry, maximum, handle, length, member_end=member_end):
        count += len(block)
        digest.update(block)
        if blob is not None:
            blob.update(block)
        if pieces is not None:
            pieces.append(block)
    result = {"bytes": count, "sha256": digest.hexdigest()}
    if blob is not None:
        result["git_blob_sha1"] = blob.hexdigest()
    return result, None if pieces is None else b"".join(pieces)


def _wheel_info(raw):
    fields = email.parser.BytesParser().parsebytes(raw)
    require(fields.get_all("Root-Is-Purelib") == ["true"] and
            fields.get_all("Wheel-Version") == ["1.0"], "only the current pure-Python wheel layout is supported")


_RECORD_END = re.compile(rb"\r\n|\r|\n")


def _record_rows(raw, maximum_rows):
    """Stream bounded physical RECORD rows before invoking the CSV decoder.

    Accepted fields are ASCII package paths, canonical SHA-256 commitments,
    and decimal byte counts. Paths can contain quoted commas or quotes, but
    no valid field can contain CR or LF. Thus an oversized or unterminated
    physical record can be refused without allocating an arbitrary number
    of CSV fields. Preserve LF, CRLF, CR and a final row without a terminator.
    """
    require(isinstance(raw, bytes) and type(maximum_rows) is int and maximum_rows >= 0,
            "invalid wheel RECORD input or row budget")
    # At worst a quoted ASCII path doubles every quote; the remaining two
    # fields, delimiters and quotes fit comfortably within 256 extra bytes.
    maximum_row = 2 * MAX_PATH + 256
    position = count = 0

    def decode(start, stop):
        require(0 < stop - start <= maximum_row, "wheel RECORD row exceeds byte limit")
        try:
            row = next(csv.reader([raw[start:stop].decode("utf-8")], strict=True))
        except (csv.Error, UnicodeError, StopIteration) as exc:
            raise PayloadError("invalid wheel RECORD encoding") from exc
        require(len(row) == 3, "invalid wheel RECORD row")
        return row

    for boundary in _RECORD_END.finditer(raw):
        require(count < maximum_rows, "wheel RECORD row count exceeds limit")
        yield decode(position, boundary.start())
        count += 1
        position = boundary.end()
    if position < len(raw):
        require(count < maximum_rows, "wheel RECORD row count exceeds limit")
        yield decode(position, len(raw))


def _record(raw, members, record_path):
    require(len(raw) <= MAX_FILE_BYTES, "wheel RECORD too large")
    seen = set()
    for path, checksum, size in _record_rows(raw, len(members)):
        _path(path)
        require(path in members and path not in seen, "unexpected or duplicated wheel RECORD member")
        seen.add(path)
        if path == record_path:
            require(checksum == size == "", "RECORD must not self-hash")
        else:
            entry = members[path]
            expected = base64.urlsafe_b64encode(bytes.fromhex(entry["sha256"])).decode("ascii").rstrip("=")
            require(checksum == "sha256=" + expected and size == str(entry["bytes"]),
                    "wheel RECORD digest or size differs")
    require(seen == set(members), "wheel RECORD omits members")


def inspect_wheel(path, expected_sha, dist_info):
    """Hash the approved archive and compare its complete regular-file roster.

    This checks RECORD consistency but does not trust RECORD in place of the
    externally approved archive hash. No archive member is extracted.
    """
    _digest(expected_sha)
    _path(dist_info)
    require("/" not in dist_info and dist_info.endswith(".dist-info"), "invalid application metadata directory")
    members = {}
    metadata = {}
    folded = set()
    total = 0
    try:
        with _regular_open(path) as handle:
            before = os.fstat(handle.fileno())
            require(0 < before.st_size <= MAX_TOTAL_BYTES, "application wheel exceeds size limit")
            digest = hashlib.sha256()
            size = 0
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                size += len(block)
                require(size <= before.st_size, "wheel changed during read")
                digest.update(block)
            require(size == before.st_size and digest.hexdigest() == expected_sha,
                    "application wheel differs from approved bytes")
            gate.preflight_zip_file(handle, before.st_size, MAX_FILES)
            require(_stable_identity(path, before, handle), "wheel changed before ZIP parse")
            handle.seek(0)
            with zipfile.ZipFile(handle) as archive:
                entries = archive.infolist()
                require(0 < len(entries) <= MAX_FILES, "wheel member count exceeds limit")
                index = {}
                # Preflight the complete namespace and expansion denominator
                # before decompressing even the first approved member.
                for entry in entries:
                    name = _path(entry.filename)
                    mode = entry.external_attr >> 16
                    require(entry.orig_filename == name and not entry.is_dir() and
                            stat.S_IFMT(mode) in (0, stat.S_IFREG) and not (entry.flag_bits & 1) and
                            entry.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
                            "unsupported application wheel member")
                    require(name.casefold() not in folded and "/" in name, "duplicate or top-level wheel member")
                    folded.add(name.casefold())
                    require(name.split("/", 1)[0] in (*PACKAGE_ROOTS, dist_info), "unexpected wheel root")
                    require(0 <= entry.file_size <= MAX_FILE_BYTES, "wheel member too large")
                    total += entry.file_size
                    require(total <= MAX_TOTAL_BYTES, "expanded application wheel exceeds limit")
                    index[name] = entry
                require(all(dist_info + "/" + name in index for name in ("METADATA", "WHEEL", "RECORD")),
                        "required wheel metadata absent")
                _check_namespace(index)
                ends = gate.preflight_zip_file_layout(
                    archive, dict.fromkeys(index, MAX_FILE_BYTES), handle, before.st_size)
                for name, entry in index.items():
                    retain = name in (dist_info + "/RECORD", dist_info + "/WHEEL")
                    members[name], raw = _wheel_member_hash(
                        archive, entry, MAX_FILE_BYTES, handle, before.st_size,
                        ends[entry.header_offset], retain=retain, git_blob=True)
                    if retain:
                        metadata[name] = raw
                _wheel_info(metadata[dist_info + "/WHEEL"])
                _record(metadata[dist_info + "/RECORD"], members, dist_info + "/RECORD")
            require(_stable_identity(path, before, handle), "wheel changed during read")
    except (PayloadError, OSError):
        raise
    except gate.ZIP_READ_ERRORS as exc:
        raise PayloadError("malformed application wheel") from exc
    return members


def _check_namespace(members, *, maximum_entries=None):
    """Reject aliases/conflicts and optionally bound the implied namespace."""
    require(maximum_entries is None or
            (type(maximum_entries) is int and maximum_entries >= 0),
            "invalid wheel namespace entry budget")
    kinds = {}
    for path in members:
        parts = path.split("/")
        for index in range(1, len(parts) + 1):
            prefix = "/".join(parts[:index])
            key = prefix.casefold()
            entry = (prefix, index == len(parts))
            if key in kinds:
                require(kinds[key] == entry, "colliding wheel namespace")
            else:
                require(maximum_entries is None or len(kinds) < maximum_entries,
                        "implied installed namespace exceeds inventory limit")
                kinds[key] = entry


def compare_source(expected, wheel, dist_info):
    observed = {path: meta for path, meta in wheel.items() if not path.startswith(dist_info + "/")}
    rows = []
    for path in sorted(set(expected) | set(observed)):
        want, got = expected.get(path), observed.get(path)
        state = ("unexpected_wheel_file" if want is None else "missing_wheel_file" if got is None else
                 "exact_source_blob" if want["git_blob_sha1"] == got["git_blob_sha1"] else "changed_wheel_file")
        rows.append({"path": path, "source": want, "wheel": got, "state": state})
    return rows


def _directory(path):
    require(path.is_dir() and not path.is_symlink(), "regular stopped-release directory required")
    return path


def site_packages(destination):
    """Resolve the expected local layout without invoking installed Python."""
    dest = _directory(Path(destination).absolute())
    env = _directory(dest / "venv")
    if os.name == "nt":
        return _directory(_directory(env / "Lib") / "site-packages")
    lib = _directory(env / "lib")
    python = _directory(lib / ("python%d.%d" % sys.version_info[:2]))
    return _directory(python / "site-packages")


def _capture_installed_roster(site, owned, *, max_files, strict_top):
    """Observe bounded site entries and selected namespaces without reading contents.

    The application verifier ignores unrelated root contents. The dependency
    verifier additionally records every top-level entry, without descending
    into unowned roots. Compare a second observation before accepting any
    payload rows. This detects observed changes, not all concurrent mutation.
    """
    require(type(max_files) is int and max_files > 0, "invalid installed inventory limit")
    site = Path(site)
    info = site.lstat()
    require(stat.S_ISDIR(info.st_mode), "regular stopped-release directory required")
    root_identity = gate._file_identity(info)
    identities = {"": root_identity}
    top = {}
    files = {}
    folded = set()
    pending = [(site, "")]
    count = 0
    while pending:
        directory, prefix = pending.pop()
        require(gate._file_identity(directory.lstat()) == identities[prefix],
                "installed directory changed before enumeration")
        with os.scandir(directory) as scan:
            for item in scan:
                count += 1
                require(count <= max_files * 2, "installed inventory exceeds limit")
                name = item.name
                if not prefix and not strict_top and name not in owned:
                    # No path validation or stat of unrelated application roots;
                    # only their names are needed for duplicate-distribution checks.
                    top[name] = None
                    continue
                path = _path(prefix + "/" + name if prefix else name)
                require(path.casefold() not in folded, "case-colliding installed paths")
                folded.add(path.casefold())
                target = directory / name
                observed = target.lstat()
                is_directory = stat.S_ISDIR(observed.st_mode)
                regular = stat.S_ISREG(observed.st_mode)
                require(is_directory or regular, "nonregular installed entry")
                identities[path] = gate._file_identity(observed)
                if not prefix:
                    top[name] = is_directory
                    if name not in owned:
                        continue
                    require(strict_top or is_directory, "regular installed application directory required")
                if is_directory:
                    pending.append((target, path))
                else:
                    files[path] = target
                    require(len(files) <= max_files, "installed file roster exceeds limit")
        require(gate._file_identity(directory.lstat()) == identities[prefix],
                "installed directory changed during enumeration")
    require(gate._file_identity(site.lstat()) == root_identity,
            "site-packages changed during enumeration")
    return files, top, identities


def _preflight_installed_bytes(paths, identities, maximum, aggregate):
    """Check all observed stable-file sizes and link counts before any hash."""
    require(type(maximum) is int and maximum >= 0 and
            type(aggregate) is int and aggregate >= 0, "invalid installed byte budget")
    total = 0
    for path in paths:
        identity = identities[path]
        require(stat.S_ISREG(identity[2]) and identity[3] == 1 and 0 <= identity[4] <= maximum,
                "installed payload exceeds size or link limit")
        total += identity[4]
        require(total <= aggregate, "installed aggregate byte budget exceeded")
    return total


def _application_inventory(site, dist_info):
    files, top, identities = _capture_installed_roster(
        site, set((*PACKAGE_ROOTS, dist_info)), max_files=MAX_FILES, strict_top=False)
    for name in top:
        folded = name.casefold().replace("-", "_")
        if folded.startswith("clinical_ai_eval_") and folded.endswith(".dist_info"):
            require(name == dist_info, "multiple application metadata directories")
    return files, (top, identities)


def _walk_roots(site, dist_info):
    """Compatibility inventory helper; comparison retains both observations."""
    return _application_inventory(site, dist_info)[0]


def compare_installed(site, wheel, dist_info):
    """Compare stable wheel files and enumerate intentionally unverified data.

    Installer-generated metadata and bytecode cannot be treated as verified
    runtime bytes. Extra package files, missing source and changed source are
    reported separately. Other distributions and Python itself are out of scope.
    """
    site = _directory(Path(site))
    expected = {p: m for p, m in wheel.items() if p != dist_info + "/RECORD"}
    files, snapshot = _application_inventory(site, dist_info)
    identities = snapshot[1]
    _preflight_installed_bytes(set(expected) & set(files), identities, MAX_FILE_BYTES, MAX_TOTAL_BYTES)
    rows = []
    total = 0
    for path in sorted(set(expected) | set(files) | {dist_info + "/RECORD"}):
        wanted, actual = expected.get(path), files.get(path)
        got = None
        if actual is None:
            state = "missing_installed_file"
        elif wanted is not None:
            require(gate._file_identity(actual.lstat()) == identities[path],
                    "installed application changed before hashing")
            got = _file_hash(actual, MAX_TOTAL_BYTES - total)
            total += got["bytes"]
            state = "exact_wheel_bytes" if wanted == got else "changed_installed_file"
        elif path.startswith(dist_info + "/") and path[len(dist_info) + 1:] in GENERATED_METADATA:
            state = "unverified_installer_metadata"
        elif path.split("/")[0] in PACKAGE_ROOTS and "__pycache__" in path.split("/") and path.endswith(".pyc"):
            state = "unverified_bytecode"
        else:
            state = "unexpected_installed_file"
        rows.append({"path": path, "wheel": wanted, "installed": got, "state": state})
    final_files, final_snapshot = _application_inventory(site, dist_info)
    require(final_files == files and final_snapshot == snapshot,
            "installed application roster changed during comparison")
    return rows


def summarize(source_rows, installed_rows):
    source_matches = all(row["state"] == "exact_source_blob" for row in source_rows)
    allowed = ("exact_wheel_bytes", "unverified_installer_metadata", "unverified_bytecode")
    installed_matches = None if installed_rows is None else all(row["state"] in allowed for row in installed_rows)
    return {"source_payload_matches": source_matches,
            "installed_stable_payload_matches": installed_matches,
            "unverified_installer_metadata_count": None if installed_rows is None else
            sum(r["state"] == "unverified_installer_metadata" for r in installed_rows),
            "unverified_bytecode_count": None if installed_rows is None else
            sum(r["state"] == "unverified_bytecode" for r in installed_rows),
            **{name: False for name in FLAGS}}


def capture(repository, bundle, release_id, source_commit, destination=None):
    # These are reviewed source tools, never installed candidate code.
    if __package__:
        from . import issue160_integration_gate as gate, offline_release as release
    else:
        import issue160_integration_gate as gate
        import offline_release as release
    _digest(release_id)
    _oid(source_commit)
    manifest = release.verify(bundle, release_id)
    require(manifest["source_commit"] == source_commit, "release source commit differs")
    git = gate.Git(repository)
    require(git.object_format == "sha1", "SHA-1 Git tree required for this source comparison")
    tree = git.tree(git.commit(source_commit))
    expected = expected_sources(tree)
    matches = [(name, item) for name, item in manifest["wheels"].items() if item["name"] == "clinical-ai-eval"]
    require(len(matches) == 1, "one approved application wheel required")
    filename, item = matches[0]
    dist_info = filename.split("-")[0] + "-" + item["version"] + ".dist-info"
    wheel = inspect_wheel(release.root(bundle) / filename, item["sha256"], dist_info)
    source_rows = compare_source(expected, wheel, dist_info)
    installed_rows = None if destination is None else compare_installed(site_packages(destination), wheel, dist_info)
    return gate.seal(SCHEMA, {"release_id": release_id, "source_commit": source_commit,
                              "source_tree_sha256": gate._tree_digest(tree), "wheel_filename": filename,
                              "wheel_sha256": item["sha256"], "source_rows": source_rows,
                              "installed_rows": installed_rows, **summarize(source_rows, installed_rows)})


def verify(report, expected_report, repository, bundle, release_id, source_commit, destination=None):
    if __package__:
        from . import issue160_integration_gate as gate
    else:
        import issue160_integration_gate as gate
    gate.open_envelope(report, SCHEMA, expected_report)
    rebuilt = capture(repository, bundle, release_id, source_commit, destination)
    require(gate.canonical(rebuilt) == gate.canonical(report), "application payload report differs from replay")
    return rebuilt


def main(argv=None):
    if __package__:
        from . import issue160_integration_gate as gate
    else:
        import issue160_integration_gate as gate
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repository", required=True)
    p.add_argument("--bundle", required=True)
    p.add_argument("--approve-release", required=True)
    p.add_argument("--source-commit", required=True)
    p.add_argument("--installed")
    p.add_argument("--output", required=True)
    p.add_argument("--verify-report")
    p.add_argument("--report-sha256")
    a = p.parse_args(argv)
    try:
        require(bool(a.verify_report) == bool(a.report_sha256), "report and independent pin required together")
        output = Path(a.output).resolve()
        for directory in (a.repository, a.bundle, a.installed):
            if directory is not None:
                root = Path(directory).resolve(strict=True)
                require(output != root and root not in output.parents, "write report outside inspected roots")
        args = (a.repository, a.bundle, a.approve_release, a.source_commit, a.installed)
        result = (verify(gate.read_json(a.verify_report), a.report_sha256, *args)
                  if a.verify_report else capture(*args))
        gate.write_json(a.output, result)
        payload = result["payload"]
        print(result["sha256"])
        return 0 if payload["source_payload_matches"] and payload["installed_stable_payload_matches"] is not False else 3
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, RecursionError):
        print("Application payload verification unavailable; no release or clinical conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
