"""Reconcile retained application and dependency comparison receipts.

Read-only receipt consistency, not independent source/installed-byte replay.
Use trusted tools, independently pinned release IDs and the exact checkout
commit. No candidate code executes; no software or clinical authority follows.
"""
from __future__ import annotations

import argparse
import hashlib
import io
from pathlib import Path
import stat
import sys
import zipfile

if __package__:
    from . import issue160_integration_gate as gate
    from . import issue160_release_payload as app
    from . import issue160_dependency_payload as dep
else:
    import issue160_integration_gate as gate
    import issue160_release_payload as app
    import issue160_dependency_payload as dep

SCHEMA = "issue160-retained-payload-consistency/1"
PROFILES = ("core", "signing")
REPORT_NAMES = tuple(p + "-" + k + ".json" for p in PROFILES for k in ("application", "dependencies"))
MAX_ENTRY = 64 * 1024 * 1024
MAX_ARCHIVE = 4 * (MAX_ENTRY + 64 * 1024)
FLAGS = ("independent_source_bytes_replayed", "independent_installed_bytes_replayed",
         "installed_runtime_integrity_verified", "publisher_authenticity_verified",
         "dependency_safety_established", "github_export_authenticity_verified",
         "clinical_validation", "merge_authorized", "deployment_authorized")


def require(condition, message):
    gate.require(condition, message)


def same(a, b, message):
    require(gate.canonical(a) == gate.canonical(b), message)


def integer(value, maximum):
    require(type(value) is int and 0 <= value <= maximum, "bounded nonnegative integer required")
    return value


def array(value, maximum):
    require(isinstance(value, list) and len(value) <= maximum, "bounded receipt list required")
    return value


def rows_by_path(rows, maximum):
    out = {}
    for row in array(rows, maximum):
        require(isinstance(row, dict), "receipt row object required")
        path = app._path(row.get("path"))
        require(path not in out, "duplicated receipt path")
        out[path] = row
    same(list(out), sorted(out), "receipt path order differs")
    return out


def hash_record(value, *, git=False, maximum=dep.MAX_FILE_BYTES):
    if value is None:
        return None
    gate.fields(value, ("bytes", "sha256", "git_blob_sha1") if git else ("bytes", "sha256"))
    integer(value["bytes"], maximum)
    gate._digest(value["sha256"])
    if git:
        app._oid(value["git_blob_sha1"])
    return value


def byte_record(value):
    return None if value is None else {k: value[k] for k in ("bytes", "sha256")}


def _observed_file_budget(rows, maximum_files, maximum_bytes, *, roots=()):
    """Match native limits on observed files, excluding missing-file rows.

    Receipt rows can name both absent approved paths and unexpected observed
    paths. Only the latter and other observed files occupy the installed
    namespace. A valid missing path can be a prefix of a different observed
    path; do not merge expected and observed namespaces for this check.
    """
    observed = {}
    total = 0
    for path, row in rows.items():
        if row["state"] == "missing_installed_file":
            continue
        observed[path] = None
        require(len(observed) <= maximum_files, "observed installed file roster exceeds limit")
        if row["installed"] is not None:
            total += row["installed"]["bytes"]
            require(total <= maximum_bytes, "observed installed aggregate byte budget exceeded")
    # A native inventory also counts implicit parent directories and
    # top-level entries not represented by observed files. The receipt
    # lacks empty nested directories, so enforce only the provable lower
    # bound, rather than inventing a complete directory observation.
    observed_roots = {path.split("/", 1)[0] for path in observed}
    additional_roots = len(set(roots) - observed_roots)
    require(additional_roots <= maximum_files * 2,
            "implied installed namespace exceeds inventory limit")
    app._check_namespace(observed, maximum_entries=maximum_files * 2 - additional_roots)


def validate_application(report, source, release_id):
    p = gate.open_envelope(report, app.SCHEMA, report.get("sha256"))
    gate.fields(p, ("release_id", "source_commit", "source_tree_sha256", "wheel_filename", "wheel_sha256",
                    "source_rows", "installed_rows", "source_payload_matches", "installed_stable_payload_matches",
                    "unverified_installer_metadata_count", "unverified_bytecode_count", *app.FLAGS))
    same(p["source_commit"], source, "application source identity differs")
    same(p["release_id"], release_id, "application release identity differs")
    gate._digest(p["source_tree_sha256"])
    gate._digest(p["wheel_sha256"])
    filename = app._path(p["wheel_filename"])
    require("/" not in filename and filename.startswith("clinical_ai_eval-") and filename.endswith(".whl"),
            "application wheel name differs")
    parts = filename[:-4].split("-")
    require(len(parts) in (5, 6), "invalid application wheel identity")
    dist = parts[0] + "-" + parts[1] + ".dist-info"
    expected, wheel = {}, {}
    source_rows = rows_by_path(p["source_rows"], app.MAX_FILES * 2)
    for path, row in source_rows.items():
        gate.fields(row, ("path", "source", "wheel", "state"))
        require("/" in path and path.split("/", 1)[0] in app.PACKAGE_ROOTS,
                "unexpected application source namespace")
        if row["source"] is not None:
            record = gate.fields(row["source"], ("source_path", "git_blob_sha1"))
            source_path = app._path(record["source_path"])
            same(app._source_target(source_path), path, "source mapping differs")
            app._oid(record["git_blob_sha1"])
            expected[path] = record
        if row["wheel"] is not None:
            wheel[path] = hash_record(row["wheel"], git=True, maximum=app.MAX_FILE_BYTES)
        require(path in expected or path in wheel, "empty source comparison row")
    require({"caeval/__init__.py", "targets/__init__.py", "caeval/_data/selection_rules.yaml"} <= set(expected),
            "mandatory source rows omitted")
    require(len(expected) <= app.MAX_FILES and len({path.casefold() for path in expected}) == len(expected),
            "application source roster exceeds limit or contains aliases")
    # Three metadata members are mandatory even when the wheel metadata is
    # not retained in an installed observation.
    require(len(wheel) + 3 <= app.MAX_FILES, "application wheel file roster exceeds limit")
    wheel_total = sum(record["bytes"] for record in wheel.values())
    require(wheel_total <= app.MAX_TOTAL_BYTES, "application wheel aggregate byte budget exceeded")
    app._check_namespace(wheel)
    same(app.compare_source(expected, wheel, dist), p["source_rows"], "application source comparison differs")
    installed = p["installed_rows"]
    if installed is not None:
        by_path = rows_by_path(installed, app.MAX_FILES * 2)
        require(set(wheel) <= set(by_path) and dist + "/RECORD" in by_path, "installed application rows omitted")
        metadata = {}
        for path, row in by_path.items():
            gate.fields(row, ("path", "wheel", "installed", "state"))
            root, _, suffix = path.partition("/")
            require(bool(suffix) and root in (*app.PACKAGE_ROOTS, dist), "unexpected installed application namespace")
            want = hash_record(row["wheel"], git=True, maximum=app.MAX_FILE_BYTES)
            got = hash_record(row["installed"], git=True, maximum=app.MAX_FILE_BYTES)
            if root in app.PACKAGE_ROOTS:
                same(want, wheel.get(path), "installed row differs from source wheel row")
            elif suffix == "RECORD":
                require(want is None, "installer-rewritten RECORD claims stable wheel bytes")
            elif want is not None:
                metadata[path] = want
            if want is not None:
                state = "missing_installed_file" if got is None else (
                    "exact_wheel_bytes" if want == got else "changed_installed_file")
            else:
                require(got is None, "unverified application file claims measured bytes")
                allowed = {"unexpected_installed_file"}
                if root == dist and suffix in app.GENERATED_METADATA:
                    allowed = {"unverified_installer_metadata"}
                    if suffix == "RECORD":
                        allowed.add("missing_installed_file")
                elif root in app.PACKAGE_ROOTS and "__pycache__" in path.split("/") and path.endswith(".pyc"):
                    allowed = {"unverified_bytecode"}
                require(row["state"] in allowed, "application unverified state differs")
                state = row["state"]
            same(row["state"], state, "installed application comparison differs")
        for name in ("METADATA", "WHEEL"):
            require(dist + "/" + name in metadata, "application wheel metadata omitted")
        require(len(wheel) + len(metadata) + 1 <= app.MAX_FILES, "application wheel file roster exceeds limit")
        require(wheel_total + sum(record["bytes"] for record in metadata.values()) <= app.MAX_TOTAL_BYTES,
                "application wheel aggregate byte budget exceeded")
        app._check_namespace({**wheel, **metadata, dist + "/RECORD": None})
        _observed_file_budget(by_path, app.MAX_FILES, app.MAX_TOTAL_BYTES)
    summary = app.summarize(p["source_rows"], installed)
    same({k: p[k] for k in summary}, summary, "application receipt summary differs")
    return p


def _distribution(row):
    gate.fields(row, ("wheel_filename", "distribution", "version", "wheel_sha256", "dist_info", "expanded_bytes", "files"))
    gate._digest(row["wheel_sha256"])
    filename = app._path(row["wheel_filename"])
    require("/" not in filename and filename.endswith(".whl"), "invalid distribution wheel path")
    parts = filename[:-4].split("-")
    import re
    require(len(parts) in (5, 6) and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", row["distribution"] or "") and
            re.sub(r"[-_.]+", "-", parts[0]).lower() == row["distribution"] and parts[1] == row["version"],
            "distribution identity differs")
    dist = parts[0] + "-" + parts[1] + ".dist-info"
    same(row["dist_info"], dist, "distribution metadata directory differs")
    data = dist[:-len(".dist-info")] + ".data"
    files = array(row["files"], dep.MAX_FILES_PER_WHEEL)
    seen, namespace, total, root_schemes = set(), {}, 0, set()
    required_metadata = {dist + "/" + key for key in ("METADATA", "WHEEL", "RECORD")}
    for item in files:
        gate.fields(item, ("wheel_path", "scheme", "installed_path", "state", "bytes", "sha256"))
        path = app._path(item["wheel_path"])
        require(path not in seen, "duplicate dependency wheel row")
        seen.add(path)
        dep._register_path(namespace, path, False)
        hash_record(byte_record(item), maximum=min(dep.MAX_FILE_BYTES, dep.MAX_METADATA_BYTES)
                    if path in required_metadata else dep.MAX_FILE_BYTES)
        total += item["bytes"]
        require(total <= dep.MAX_TOTAL_BYTES, "dependency expansion exceeds limit")
        if path.split("/", 1)[0] != data:
            require(item["scheme"] in ("purelib", "platlib"), "invalid root wheel scheme")
            root_schemes.add(item["scheme"])
        scheme, installed = dep._layout(path, dist, data, item["scheme"] == "purelib")
        same(item["scheme"], scheme, "dependency scheme differs")
        same(item["installed_path"], installed, "dependency mapped path differs")
        state = ("installer_rewrites_record" if path == dist + "/RECORD" else
                 "unverified_non_site_scheme" if installed is None else "stable_site_file")
        same(item["state"], state, "dependency wheel row state differs")
    require(len(root_schemes) == 1, "inconsistent wheel root scheme")
    require(required_metadata <= seen, "wheel metadata omitted")
    same([r["wheel_path"] for r in files], sorted(seen), "dependency wheel file order differs")
    same(row["expanded_bytes"], total, "dependency expansion count differs")
    return row


def validate_dependencies(report, source, release_id):
    p = gate.open_envelope(report, dep.SCHEMA, report.get("sha256"))
    gate.fields(p, ("release_id", "source_commit", "target", "distributions", "installed_rows", "installed_roots",
                    "non_site_scheme_members", "approved_stable_site_payload_matches", "unverified_non_site_scheme_count",
                    "unverified_installer_metadata_count", "unverified_bytecode_count", "unverified_bootstrap_root_count",
                    "observed_startup_hook_count", *dep.FLAGS))
    same(p["source_commit"], source, "dependency source differs")
    same(p["release_id"], release_id, "dependency release differs")
    target = gate.fields(p["target"], ("implementation", "python", "platform", "machine", "soabi", "system", "libc"))
    for k in ("implementation", "platform", "machine", "soabi", "system"):
        require(isinstance(target[k], str) and len(target[k]) <= 256, "invalid target string")
    require(isinstance(target["python"], list) and len(target["python"]) == 2 and
            all(type(n) is int and 0 <= n <= 999 for n in target["python"]), "invalid target Python")
    require(isinstance(target["libc"], list) and len(target["libc"]) == 2 and
            all(isinstance(s, str) and len(s) <= 256 for s in target["libc"]), "invalid target libc")
    # Preflight the complete declared bundle count and expanded byte
    # denominator before traversing any individual wheel's file roster.
    distributions = array(p["distributions"], dep.MAX_WHEELS)
    total_files = total_bytes = 0
    for row in distributions:
        require(isinstance(row, dict), "dependency distribution object required")
        total_files += len(array(row.get("files"), dep.MAX_FILES_PER_WHEEL))
        total_bytes += integer(row.get("expanded_bytes"), dep.MAX_TOTAL_BYTES)
        require(total_files <= dep.MAX_FILES and total_bytes <= dep.MAX_TOTAL_BYTES,
                "aggregate declared dependency wheel budget exceeded")
    distributions = [_distribution(r) for r in distributions]
    same([r["wheel_filename"] for r in distributions], sorted(r["wheel_filename"] for r in distributions),
         "dependency wheel order differs")
    expected, metadata, non_site = dep.combine(distributions)
    same(p["non_site_scheme_members"], non_site, "non-site scheme inventory differs")
    owned = {path.split("/", 1)[0] for path in expected}
    installed, roots = p["installed_rows"], p["installed_roots"]
    require((installed is None) == (roots is None), "inconsistent installed dependency availability")
    if installed is not None:
        by_path = rows_by_path(installed, dep.MAX_FILES * 2)
        require(set(expected) <= set(by_path), "installed dependency rows omitted")
        root_map, root_folded = {}, set()
        for row in array(roots, dep.MAX_FILES * 2):
            gate.fields(row, ("name", "state", "startup_hook_name"))
            name = app._path(row["name"])
            require("/" not in name and name.casefold() not in root_folded, "invalid or duplicate installed root")
            root_map[name] = row
            root_folded.add(name.casefold())
            state = ("approved_namespace" if name in owned else
                     "unverified_bootstrap_root" if dep._bootstrap(name) else "unexpected_unowned_root")
            same(row["state"], state, "installed root classification differs")
            same(row["startup_hook_name"], dep._startup_hook(name), "startup hook classification differs")
        same(list(root_map), sorted(root_map), "installed root order differs")
        for path, row in by_path.items():
            gate.fields(row, ("path", "wheel", "installed", "state"))
            root, _, suffix = path.partition("/")
            require(root in owned, "installed row outside approved namespace")
            want = expected.get(path)
            same(row["wheel"], want, "installed dependency ownership differs")
            got = hash_record(row["installed"], maximum=dep.MAX_FILE_BYTES)
            state = row["state"]
            if want is not None and want["state"] == "stable_site_file":
                predicted = "missing_installed_file" if got is None else (
                    "exact_wheel_bytes" if got == byte_record(want) else "changed_installed_file")
                same(state, predicted, "installed dependency comparison differs")
            else:
                require(got is None, "unverified dependency row claims measured bytes")
                allowed = {"unexpected_installed_file"}
                if root in metadata and suffix in app.GENERATED_METADATA:
                    allowed = {"unverified_installer_metadata"}
                    if want is not None:
                        allowed.add("missing_installed_file")
                elif "__pycache__" in path.split("/") and path.endswith(".pyc"):
                    allowed = {"unverified_bytecode"}
                require(state in allowed, "unverified dependency state differs")
            if state != "missing_installed_file":
                require(root in root_map, "observed file missing from root inventory")
        _observed_file_budget(by_path, dep.MAX_FILES, dep.MAX_TOTAL_BYTES, roots=root_map)
    summary = dep.summary(installed, roots, non_site)
    same({k: p[k] for k in summary}, summary, "dependency receipt summary differs")
    return p


def reconcile_pair(application, dependencies, source, release_id):
    """Check both receipts' complete row consistency and shared payload bytes."""
    gate._digest(release_id)
    app._oid(source)
    a = validate_application(application, source, release_id)
    d = validate_dependencies(dependencies, source, release_id)
    candidates = [r for r in d["distributions"] if r["distribution"] == "clinical-ai-eval"]
    require(len(candidates) == 1, "exactly one application distribution required")
    own = candidates[0]
    same(own["wheel_filename"], a["wheel_filename"], "application wheel filename differs between receipts")
    same(own["wheel_sha256"], a["wheel_sha256"], "application wheel digest differs between receipts")
    expected = {r["installed_path"]: byte_record(r) for r in own["files"] if r["installed_path"] is not None}
    require(len(expected) == len(own["files"]), "application must not relocate outside site-packages")
    dist = own["dist_info"]
    require(all(r["wheel_path"] == r["installed_path"] and r["scheme"] == "purelib" for r in own["files"]),
            "application wheel layout differs")
    source = {r["path"]: byte_record(r["wheel"]) for r in a["source_rows"] if r["wheel"] is not None}
    same(source, {path: r for path, r in expected.items() if not path.startswith(dist + "/")},
         "application source wheel roster differs from dependency wheel roster")
    require((a["installed_rows"] is None) == (d["installed_rows"] is None), "installed pair availability differs")
    if a["installed_rows"] is not None:
        arows = {r["path"]: r for r in a["installed_rows"]}
        drows = {r["path"]: r for r in d["installed_rows"] if r["path"].split("/", 1)[0] in (*app.PACKAGE_ROOTS, dist)}
        same(set_to_list(arows), set_to_list(drows), "application installed rosters differ")
        for path, ar in arows.items():
            dr = drows[path]
            same(ar["state"], dr["state"], "application installed state differs between receipts")
            same(byte_record(ar["installed"]), dr["installed"], "application installed bytes differ between receipts")
            if path != dist + "/RECORD":
                same(byte_record(ar["wheel"]), byte_record(dr["wheel"]), "application installed wheel bytes differ")
    return {"release_id": release_id, "application_sha256": application["sha256"],
            "dependency_sha256": dependencies["sha256"], "application_wheel_sha256": a["wheel_sha256"],
            "source_tree_sha256": a["source_tree_sha256"], "target": d["target"],
            "distributions": [{k: row[k] for k in ("distribution", "version", "wheel_sha256")} for row in d["distributions"]],
            "source_payload_matches": a["source_payload_matches"],
            "installed_application_matches": a["installed_stable_payload_matches"],
            "installed_dependency_matches": d["approved_stable_site_payload_matches"],
            "unverified_bytecode_count": d["unverified_bytecode_count"],
            "unverified_bootstrap_root_count": d["unverified_bootstrap_root_count"],
            "unverified_non_site_scheme_count": d["unverified_non_site_scheme_count"]}


def set_to_list(values):
    return sorted(set(values))


def assess(reports, source, releases):
    """Missing receipt pairs are visible and never produce success."""
    app._oid(source)
    gate.fields(releases, PROFILES)
    for value in releases.values():
        gate._digest(value)
    require(releases["core"] != releases["signing"], "distinct core and signing approvals required")
    require(isinstance(reports, dict) and set(reports) <= set(REPORT_NAMES), "unknown payload receipt")
    pairs, blockers = {}, []
    for profile in PROFILES:
        app_name, dep_name = profile + "-application.json", profile + "-dependencies.json"
        if app_name not in reports or dep_name not in reports:
            pairs[profile] = None
            blockers.extend("missing_receipt:" + name for name in (app_name, dep_name) if name not in reports)
            # A present receipt is still validated rather than ignored.
            if app_name in reports:
                validate_application(reports[app_name], source, releases[profile])
            if dep_name in reports:
                validate_dependencies(reports[dep_name], source, releases[profile])
            continue
        pair = reconcile_pair(reports[app_name], reports[dep_name], source, releases[profile])
        pairs[profile] = pair
        for key in ("source_payload_matches", "installed_application_matches", "installed_dependency_matches"):
            if pair[key] is not True:
                blockers.append(profile + ":" + key + ":not_established")
    if all(pairs.values()):
        core, signing = pairs["core"], pairs["signing"]
        for key in ("application_wheel_sha256", "source_tree_sha256", "target"):
            same(core[key], signing[key], "core and signing application scope differs")
        c = {r["distribution"]: r for r in core["distributions"]}
        s = {r["distribution"]: r for r in signing["distributions"]}
        if "cryptography" not in s:
            blockers.append("signing_distribution_not_observed")
        if "cryptography" in c:
            blockers.append("core_signing_separation_not_observed")
        # Shared distributions may be separately resolved to different wheels.
        # Retain exact differences rather than silently treating them as equal.
        differences = sorted(k for k in c.keys() | s.keys() if c.get(k) != s.get(k))
    else:
        differences = None
    return gate.seal(SCHEMA, {"source_commit": source, "release_ids": dict(releases), "pairs": pairs,
                             "receipt_pins": {name: reports[name]["sha256"] for name in sorted(reports)},
                             "distribution_differences": differences, "blockers": blockers,
                             "required_payload_receipts_consistent": not blockers, **{k: False for k in FLAGS}})


def read_archive(raw, expected):
    """Read exact provider ZIP bytes, without extracting any member."""
    gate._digest(expected)
    require(isinstance(raw, bytes) and 0 < len(raw) <= MAX_ARCHIVE and
            hashlib.sha256(raw).hexdigest() == expected, "payload archive digest or size differs")
    try:
        gate.preflight_zip(raw, len(REPORT_NAMES))
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            entries = archive.infolist()
            require(0 < len(entries) <= len(REPORT_NAMES), "invalid payload archive member count")
            names = set()
            reports = {}
            for entry in entries:
                name = entry.filename
                require(entry.orig_filename == name and name in REPORT_NAMES and name not in names and
                        not entry.is_dir() and not (entry.flag_bits & 1) and
                        stat.S_IFMT(entry.external_attr >> 16) in (0, stat.S_IFREG) and
                        entry.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) and
                        0 < entry.file_size <= MAX_ENTRY, "invalid payload archive member")
                names.add(name)
            gate.preflight_zip_layout(archive, dict.fromkeys(names, MAX_ENTRY), archive_bytes=raw)
            for entry in entries:
                data = gate.read_zip_member(archive, entry, MAX_ENTRY, archive_bytes=raw)
                reports[entry.filename] = gate.decode_json(data, MAX_ENTRY)
            return reports
    except gate.ZIP_READ_ERRORS as exc:
        raise gate.GateError("invalid retained payload archive") from exc


def archive_bytes(path):
    return gate._read_regular(path, MAX_ARCHIVE, allow_empty=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True)
    parser.add_argument("--archive-sha256", required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--core-release", required=True)
    parser.add_argument("--signing-release", required=True)
    parser.add_argument("--verify-report")
    parser.add_argument("--report-sha256")
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    try:
        require(bool(args.verify_report) == bool(args.report_sha256), "report and pin required together")
        reports = read_archive(archive_bytes(args.archive), args.archive_sha256)
        result = assess(reports, args.source_commit, {"core": args.core_release, "signing": args.signing_release})
        if args.verify_report:
            previous = gate.read_json(args.verify_report)
            gate.open_envelope(previous, SCHEMA, args.report_sha256)
            same(previous, result, "payload consistency report differs from replay")
        gate.write_json(args.output, result)
        print(result["sha256"])
        return 0 if result["payload"]["required_payload_receipts_consistent"] else 3
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Payload receipt evidence unavailable or inconsistent; no release conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
