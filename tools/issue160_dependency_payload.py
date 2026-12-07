"""Read-only inventory of approved wheel files and stable installed bytes.

This complements the application source comparison. It does not import the
installed interpreter or packages, establish dependency safety, verify OS or
bootstrap binaries, authenticate publishers, or authorize a release. Use
reviewed tools and a stopped, privately controlled installation and bundle.
"""
from __future__ import annotations

import argparse
import email.parser
import hashlib
import os
from pathlib import Path
import re
import stat
import sys
import zipfile

if __package__:
    from . import issue160_release_payload as app
    from . import issue160_integration_gate as gate
else:
    import issue160_release_payload as app
    import issue160_integration_gate as gate

SCHEMA = "issue160-approved-dependency-payload/1"
MAX_WHEELS = 150
MAX_FILES_PER_WHEEL = 50000
MAX_FILES = 100000
MAX_FILE_BYTES = 256 * 1024 * 1024
MAX_TOTAL_BYTES = 4 * 1024**3
MAX_METADATA_BYTES = 32 * 1024 * 1024
BOOTSTRAP_ROOTS = frozenset(("pip", "setuptools", "pkg_resources", "_distutils_hack", "distutils-precedence.pth"))
BOOTSTRAP_METADATA = re.compile(r"(?:pip|setuptools)-[a-zA-Z0-9_.+!-]+\.dist-info\Z")
SCHEMES = frozenset(("purelib", "platlib", "scripts", "headers", "data"))
FLAGS = ("clinical_validation", "deployment_authorized", "merge_authorized",
         "installed_runtime_integrity_verified", "bootstrap_integrity_verified",
         "non_site_package_installation_integrity_verified", "dependency_safety_established",
         "wheel_authenticity_established", "concurrent_mutation_protection_established")


class DependencyError(ValueError):
    """Unsupported, malformed or unavailable approved dependency evidence."""


def require(condition, message):
    if not condition:
        raise DependencyError(message)


def _stream_hash(handle, expected, limit):
    require(type(expected) is int and 0 <= expected <= limit, "dependency file exceeds size limit")
    digest = hashlib.sha256()
    count = 0
    for block in iter(lambda: handle.read(1024 * 1024), b""):
        count += len(block)
        require(count <= expected, "dependency file exceeds declared length")
        digest.update(block)
    require(count == expected, "dependency file length differs")
    return {"bytes": count, "sha256": digest.hexdigest()}


def _register_path(kinds, path, directory):
    parts = app._path(path).split("/")
    for i in range(1, len(parts) + 1):
        name = "/".join(parts[:i])
        key = name.casefold()
        entry = (name, i < len(parts) or directory)
        require(key not in kinds or kinds[key] == entry, "colliding dependency namespace")
        kinds[key] = entry
        require(len(kinds) <= MAX_FILES * 2, "dependency namespace exceeds limit")


def _wheel_info(raw):
    fields = email.parser.BytesParser().parsebytes(raw)
    pure = fields.get_all("Root-Is-Purelib")
    require(fields.get_all("Wheel-Version") == ["1.0"] and pure in (["true"], ["false"]),
            "unsupported dependency wheel header")
    return pure == ["true"]


def _layout(path, dist_info, data_root, pure):
    """Describe PEP 427 relocation without inventing rewritten script bytes."""
    root = path.split("/", 1)[0]
    if root == data_root:
        parts = path.split("/", 2)
        require(len(parts) == 3 and parts[1] in SCHEMES, "unsupported wheel installation scheme")
        scheme, relative = parts[1], app._path(parts[2])
        require(not relative.split("/")[0].casefold().endswith((".dist-info", ".data")),
                "relocated wheel metadata or nested scheme refused")
        return scheme, relative if scheme in ("purelib", "platlib") else None
    if root.casefold().endswith(".dist-info"):
        require(root == dist_info and "/" in path, "foreign distribution metadata in wheel")
    elif root.casefold().endswith(".data"):
        raise DependencyError("foreign wheel installation scheme")
    return ("purelib" if pure else "platlib"), path


def inspect_distribution(path, record, *, remaining_files=None, remaining_bytes=None):
    """Verify approved bytes, archive/RECORD roster, and installation mapping.

    This is stricter than the installer: unsupported archive shapes, metadata
    versions, hash algorithms and scheme layouts produce unavailable evidence.
    """
    # The bundle caller supplies its remaining *expanded* byte and regular
    # file budgets. Standalone inspection retains the original per-wheel
    # limits. Compressed archive size is a separate denominator.
    file_limit = MAX_FILES_PER_WHEEL if remaining_files is None else remaining_files
    byte_limit = MAX_TOTAL_BYTES if remaining_bytes is None else remaining_bytes
    require(type(file_limit) is int and file_limit >= 0 and
            type(byte_limit) is int and byte_limit >= 0, "invalid remaining dependency expansion budget")
    file_limit = min(file_limit, MAX_FILES_PER_WHEEL)
    byte_limit = min(byte_limit, MAX_TOTAL_BYTES)
    require(file_limit >= 3, "remaining dependency file budget excludes required metadata")
    require(isinstance(record, dict) and set(record) == {"name", "version", "sha256", "bytes"},
            "exact approved wheel record required")
    app._digest(record["sha256"])
    require(isinstance(record["name"], str) and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", record["name"]) and
            isinstance(record["version"], str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+!-]{0,127}", record["version"]) and
            type(record["bytes"]) is int and 0 < record["bytes"] <= MAX_TOTAL_BYTES, "invalid approved wheel identity")
    filename = Path(path).name
    parts = filename[:-4].split("-")
    require(filename.endswith(".whl") and len(parts) in (5, 6) and parts[1] == record["version"] and
            re.sub(r"[-_.]+", "-", parts[0]).lower() == record["name"],
            "wheel filename does not match approval")
    dist_info = app._path(parts[0] + "-" + parts[1] + ".dist-info")
    data_root = dist_info[:-len(".dist-info")] + ".data"
    required = {dist_info + "/" + name for name in ("METADATA", "WHEEL", "RECORD")}
    files = {}
    raw_metadata = {}
    names = set()
    kinds = {}
    expanded = 0
    try:
        with app._regular_open(path) as handle:
            before = os.fstat(handle.fileno())
            require(before.st_size == record["bytes"], "approved wheel byte size differs")
            observed = _stream_hash(handle, before.st_size, MAX_TOTAL_BYTES)
            require(observed["sha256"] == record["sha256"], "approved wheel digest differs")
            gate.preflight_zip_file(handle, before.st_size, MAX_FILES_PER_WHEEL * 2)
            require(app._stable_identity(path, before, handle), "approved wheel changed before ZIP parse")
            handle.seek(0)
            with zipfile.ZipFile(handle) as archive:
                entries = archive.infolist()
                require(0 < len(entries) <= MAX_FILES_PER_WHEEL * 2, "wheel member roster exceeds limit")
                index = {}
                # Validate the entire declared file and directory roster
                # and aggregate expansion before opening any member.
                for entry in entries:
                    directory = entry.is_dir()
                    name = app._path(entry.filename[:-1] if directory else entry.filename)
                    mode = entry.external_attr >> 16
                    require(entry.orig_filename == entry.filename and name not in names and not (entry.flag_bits & 1),
                            "ambiguous, duplicate or encrypted wheel member")
                    names.add(name)
                    _register_path(kinds, name, directory)
                    if directory:
                        require(stat.S_IFMT(mode) in (0, stat.S_IFDIR) and entry.file_size == 0,
                                "invalid explicit wheel directory")
                        continue
                    require(stat.S_IFMT(mode) in (0, stat.S_IFREG) and
                            entry.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
                            "unsupported dependency wheel member type")
                    require(0 <= entry.file_size <= MAX_FILE_BYTES, "dependency wheel member exceeds size limit")
                    expanded += entry.file_size
                    require(expanded <= byte_limit and len(index) < file_limit,
                            "expanded dependency wheel exceeds remaining aggregate budget")
                    if name in required:
                        require(entry.file_size <= MAX_METADATA_BYTES, "dependency metadata exceeds limit")
                    index[name] = entry
                require(required <= set(index), "required dependency wheel metadata missing")
                limits = {entry.filename: (0 if entry.is_dir() else
                          MAX_METADATA_BYTES if entry.filename in required else MAX_FILE_BYTES)
                          for entry in entries}
                ends = gate.preflight_zip_file_layout(archive, limits, handle, before.st_size)
                # Explicit directory records must also encode empty bytes;
                # a declared empty directory must not hide a compressed file.
                for entry in entries:
                    if entry.is_dir():
                        for _ in gate.iter_zip_file_member(
                                archive, entry, 0, handle, before.st_size,
                                member_end=ends[entry.header_offset]):
                            raise DependencyError("directory yielded payload")
                for name, entry in index.items():
                    retain = name in required
                    files[name], raw = app._wheel_member_hash(
                        archive, entry, MAX_METADATA_BYTES if retain else MAX_FILE_BYTES,
                        handle, before.st_size, ends[entry.header_offset], retain=retain)
                    if retain:
                        raw_metadata[name] = raw
                pure = _wheel_info(raw_metadata[dist_info + "/WHEEL"])
                metadata = email.parser.BytesParser().parsebytes(raw_metadata[dist_info + "/METADATA"])
                normalized = lambda name: re.sub(r"[-_.]+", "-", name).lower()
                name = metadata.get_all("Name", [])
                require(len(name) == 1 and normalized(name[0]) == record["name"] and
                        metadata.get_all("Version") == [record["version"]], "approved wheel metadata differs")
                app._record(raw_metadata[dist_info + "/RECORD"], files, dist_info + "/RECORD")
            require(app._stable_identity(path, before, handle), "approved wheel changed during read")
    except (DependencyError, app.PayloadError, OSError):
        raise
    except gate.ZIP_READ_ERRORS as exc:
        raise DependencyError("invalid dependency wheel archive") from exc
    rows = []
    local = {}
    for name in sorted(files):
        scheme, installed_path = _layout(name, dist_info, data_root, pure)
        if installed_path is not None:
            _register_path(local, installed_path, False)
        rows.append({"wheel_path": name, "scheme": scheme, "installed_path": installed_path,
                     "state": "installer_rewrites_record" if name == dist_info + "/RECORD" else
                     "unverified_non_site_scheme" if installed_path is None else "stable_site_file", **files[name]})
    # Exact same logical file paths can also collide after .data relocation.
    mapped = [r["installed_path"] for r in rows if r["installed_path"] is not None]
    require(len(mapped) == len(set(mapped)), "duplicate relocated wheel file")
    return {"wheel_filename": filename, "distribution": record["name"], "version": record["version"],
            "wheel_sha256": record["sha256"], "dist_info": dist_info, "expanded_bytes": expanded,
            "files": rows}


def combine(distributions):
    """Create one collision-checked global site-package roster.

    Sharing a namespace directory is allowed. Two wheels claiming the same
    logical file, case alias or file/directory prefix are not silently resolved.
    """
    require(isinstance(distributions, list) and 0 < len(distributions) <= MAX_WHEELS,
            "bounded approved distribution roster required")
    known = set()
    metadata_roots = set()
    expected = {}
    kinds = {}
    non_site = []
    count = 0
    expanded = 0
    for dist in sorted(distributions, key=lambda x: x["distribution"]):
        name = dist["distribution"]
        require(name not in known, "duplicate approved distribution")
        known.add(name)
        require(dist["dist_info"] not in metadata_roots, "duplicate distribution metadata root")
        metadata_roots.add(dist["dist_info"])
        expanded += dist["expanded_bytes"]
        require(expanded <= MAX_TOTAL_BYTES, "aggregate approved wheel expansion exceeds limit")
        for row in dist["files"]:
            count += 1
            require(count <= MAX_FILES, "aggregate approved wheel file roster exceeds limit")
            path = row["installed_path"]
            if path is None:
                non_site.append({"distribution": name, **row})
                continue
            _register_path(kinds, path, False)
            require(path not in expected, "two approved wheels own the same installed file")
            expected[path] = {"distribution": name, **row}
    return expected, metadata_roots, non_site


def _bootstrap(name):
    return name in BOOTSTRAP_ROOTS or BOOTSTRAP_METADATA.fullmatch(name) is not None


def _startup_hook(name):
    folded = name.casefold()
    return (folded.endswith((".pth", ".egg-link")) or folded in
            ("sitecustomize.py", "usercustomize.py", "sitecustomize.pyc", "usercustomize.pyc"))


def _file_hash(path, remaining):
    with app._regular_open(path) as handle:
        before = os.fstat(handle.fileno())
        result = _stream_hash(handle, before.st_size, min(MAX_FILE_BYTES, remaining))
        require(app._stable_identity(path, before, handle), "installed dependency changed during read")
        return result


def _installed_inventory(site, expected, *, with_snapshot=False):
    """Inventory approved namespaces; classify but do not traverse other roots."""
    owned = {path.split("/", 1)[0] for path in expected}
    actual, top, identities = app._capture_installed_roster(
        site, owned, max_files=MAX_FILES, strict_top=True)
    roots = [{"name": name, "state": "approved_namespace" if name in owned else
              "unverified_bootstrap_root" if _bootstrap(name) else "unexpected_unowned_root",
              "startup_hook_name": _startup_hook(name)} for name in sorted(top)]
    if with_snapshot:
        return actual, roots, (top, identities)
    return actual, roots


def compare_installed(site, distributions, *, _custody=None):
    expected, metadata_roots, non_site = combine(distributions)
    actual, roots, snapshot = _installed_inventory(site, expected, with_snapshot=True)
    identities = snapshot[1]
    stable = {path for path in set(expected) & set(actual)
              if expected[path]["state"] == "stable_site_file"}
    app._preflight_installed_bytes(stable, identities, MAX_FILE_BYTES, MAX_TOTAL_BYTES)
    rows = []
    total = 0
    for path in sorted(set(expected) | set(actual)):
        want, current = expected.get(path), actual.get(path)
        root, _, suffix = path.partition("/")
        observed = None
        if current is None:
            state = "missing_installed_file"
        elif want is not None and want["state"] == "stable_site_file":
            require(gate._file_identity(current.lstat()) == identities[path],
                    "installed dependency changed before hashing")
            observed = _file_hash(current, MAX_TOTAL_BYTES - total)
            total += observed["bytes"]
            state = "exact_wheel_bytes" if all(observed[k] == want[k] for k in observed) else "changed_installed_file"
        elif root in metadata_roots and suffix in app.GENERATED_METADATA:
            state = "unverified_installer_metadata"
        elif "__pycache__" in path.split("/") and path.endswith(".pyc"):
            state = "unverified_bytecode"
        else:
            state = "unexpected_installed_file"
        rows.append({"path": path, "wheel": want, "installed": observed, "state": state})
    final_actual, final_roots, final_snapshot = _installed_inventory(site, expected, with_snapshot=True)
    require(final_actual == actual and final_roots == roots and final_snapshot == snapshot,
            "installed dependency roster changed during comparison")
    if _custody is not None:
        require(type(_custody) is dict and not _custody, "empty private custody observation required")
        _custody["site"] = final_snapshot
    return rows, roots, non_site


def summary(rows, roots, non_site):
    accepted = {"exact_wheel_bytes", "unverified_installer_metadata", "unverified_bytecode"}
    return {"approved_stable_site_payload_matches": None if rows is None else
            all(r["state"] in accepted for r in rows) and
            not any(r["state"] == "unexpected_unowned_root" for r in roots),
            "unverified_non_site_scheme_count": len(non_site),
            "unverified_installer_metadata_count": None if rows is None else
            sum(r["state"] == "unverified_installer_metadata" for r in rows),
            "unverified_bytecode_count": None if rows is None else sum(r["state"] == "unverified_bytecode" for r in rows),
            "unverified_bootstrap_root_count": None if roots is None else
            sum(r["state"] == "unverified_bootstrap_root" for r in roots),
            "observed_startup_hook_count": None if roots is None else sum(r["startup_hook_name"] for r in roots),
            **{name: False for name in FLAGS}}


def capture(bundle, release_id, destination=None, *, _custody=None):
    if __package__:
        from . import offline_release as release, issue160_integration_gate as gate
    else:
        import offline_release as release
        import issue160_integration_gate as gate
    manifest = release.verify(bundle, release_id)
    root = release.root(bundle)
    require(len(manifest["wheels"]) <= MAX_WHEELS, "approved distribution count exceeds limit")
    distributions = []
    total_files = total_bytes = 0
    for name, record in sorted(manifest["wheels"].items()):
        dist = inspect_distribution(root / name, record,
                                    remaining_files=MAX_FILES - total_files,
                                    remaining_bytes=MAX_TOTAL_BYTES - total_bytes)
        total_files += len(dist["files"])
        total_bytes += dist["expanded_bytes"]
        require(total_files <= MAX_FILES and total_bytes <= MAX_TOTAL_BYTES, "aggregate approved wheel limits exceeded")
        distributions.append(dist)
    _, _, non_site = combine(distributions)
    rows, roots = None, None
    require(_custody is None or (type(_custody) is dict and not _custody and destination is not None),
            "empty private installed custody observation required")
    observed = {} if _custody is not None else None
    if destination is not None:
        rows, roots, non_site = compare_installed(app.site_packages(destination), distributions,
                                                 _custody=observed)
    report = gate.seal(SCHEMA, {"release_id": release_id, "source_commit": manifest["source_commit"],
                                "target": manifest["target"], "distributions": distributions,
                                "installed_rows": rows, "installed_roots": roots,
                                "non_site_scheme_members": non_site, **summary(rows, roots, non_site)})
    require(len(gate.canonical(report)) <= gate.MAX_DOC_BYTES, "dependency report exceeds portable size limit")
    if _custody is not None:
        _custody.update(observed)
    return report


def verify(report, expected_report, bundle, release_id, destination=None):
    if __package__:
        from . import issue160_integration_gate as gate
    else:
        import issue160_integration_gate as gate
    gate.open_envelope(report, SCHEMA, expected_report)
    rebuilt = capture(bundle, release_id, destination)
    require(gate.canonical(rebuilt) == gate.canonical(report), "dependency payload report differs from replay")
    return rebuilt


def main(argv=None):
    if __package__:
        from . import issue160_integration_gate as gate
    else:
        import issue160_integration_gate as gate
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bundle", required=True)
    p.add_argument("--approve-release", required=True)
    p.add_argument("--installed")
    p.add_argument("--output", required=True)
    p.add_argument("--verify-report")
    p.add_argument("--report-sha256")
    a = p.parse_args(argv)
    try:
        require(bool(a.verify_report) == bool(a.report_sha256), "report and independent pin required together")
        output = Path(a.output).resolve()
        for directory in (a.bundle, a.installed):
            if directory is not None:
                root = Path(directory).resolve(strict=True)
                require(output != root and root not in output.parents, "write report outside inspected roots")
        args = (a.bundle, a.approve_release, a.installed)
        result = (verify(gate.read_json(a.verify_report), a.report_sha256, *args)
                  if a.verify_report else capture(*args))
        gate.write_json(a.output, result)
        print(result["sha256"])
        return 0 if result["payload"]["approved_stable_site_payload_matches"] is not False else 3
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, RecursionError):
        print("Dependency payload verification unavailable; no release or clinical conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
