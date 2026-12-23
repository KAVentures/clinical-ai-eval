"""Read-only installed RECORD and launcher consistency for an approved POSIX venv.

The native dependency payload verifier remains authoritative for selected
wheel and installed byte comparisons. This adjunct checks the installer-written
ownership ledger and declared command names. RECORD is not a trusted signature;
launcher bytes are compared only to its self-declared hashes, never treated as
approved wheel bytes. No installed interpreter, entry point or candidate executes.
"""
from __future__ import annotations

import argparse
import base64
import configparser
import hashlib
import os
from pathlib import Path
import re
import stat
import sys

if __package__:
    from . import issue160_dependency_payload as dep
    from . import issue160_integration_gate as gate
    from . import issue160_payload_receipts as receipts
    from . import issue160_release_payload as app
else:
    import issue160_dependency_payload as dep
    import issue160_integration_gate as gate
    import issue160_payload_receipts as receipts
    import issue160_release_payload as app

SCHEMA = "issue160-installed-record-audit/1"
MAX_RECORD_BYTES = 16 * 1024 * 1024
MAX_TOTAL_RECORD_BYTES = 64 * 1024 * 1024
MAX_ROWS = 150_000
MAX_PATH_OBSERVATIONS = 2 * MAX_ROWS + 2 * dep.MAX_WHEELS + 1
MAX_LAUNCHERS = 4096
MAX_LAUNCHER_BYTES = 4 * 1024 * 1024
MAX_TOTAL_LAUNCHER_BYTES = 128 * 1024 * 1024
MAX_ENTRY_POINTS = 1024 * 1024
COMMAND = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")
SIZE = re.compile(r"(?:0|[1-9][0-9]{0,11})\Z")
SHA = re.compile(r"sha256=([A-Za-z0-9_-]{43})\Z")
CACHE = re.compile(r"(.+)\.(?:cpython|pypy)-[A-Za-z0-9_-]+(?:\.opt-[A-Za-z0-9]+)?\.pyc\Z")
BOOTSTRAP_COMMAND = re.compile(r"(?:python|pip)(?:3(?:\.[0-9]{1,3})?)?\Z")
ACTIVATION = frozenset(("activate", "activate.csh", "activate.fish", "Activate.ps1"))
FLAGS = ("record_authenticity_verified", "launcher_authenticity_verified",
         "installed_runtime_integrity_verified", "bootstrap_integrity_verified",
         "non_site_scheme_integrity_verified", "bytecode_integrity_verified",
         "publisher_authenticity_verified", "dependency_safety_established",
         "clinical_validation", "merge_authorized", "deployment_authorized")


class RecordError(ValueError):
    """Invalid, unsupported or unavailable installed ownership evidence."""


def require(condition, message):
    if not condition:
        raise RecordError(message)


def same(left, right, message):
    require(gate.canonical(left) == gate.canonical(right), message)


def _read(path, limit):
    with app._regular_open(path) as handle:
        before = os.fstat(handle.fileno())
        require(0 <= before.st_size <= limit, "installed audit file exceeds limit")
        raw = handle.read(before.st_size + 1)
        require(len(raw) == before.st_size and app._stable_identity(path, before, handle),
                "installed audit file changed during read")
        return raw


def _hash(raw):
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def _claim(checksum, size):
    if checksum == size == "":
        return None
    require(isinstance(checksum, str) and isinstance(size, str) and SIZE.fullmatch(size),
            "invalid installed RECORD size or partial hash")
    match = SHA.fullmatch(checksum)
    require(match is not None, "only canonical installed SHA-256 RECORD hashes supported")
    value = match.group(1)
    decoded = base64.urlsafe_b64decode(value + "=")
    require(len(decoded) == 32 and base64.urlsafe_b64encode(decoded).decode("ascii").rstrip("=") == value,
            "noncanonical installed RECORD checksum")
    return {"bytes": int(size), "sha256": decoded.hex()}


def _relative(raw, site_parts):
    """Canonical pip paths: site-relative or leading ../ within the venv.

    Never resolve an arbitrary RECORD path against the host filesystem. All
    parent steps must be leading and may ascend only to the venv root. A
    parent-relative spelling that returns to the site tree is an alias.
    """
    require(isinstance(raw, str) and 0 < len(raw) <= app.MAX_PATH and
            not raw.startswith("/") and "\\" not in raw and ":" not in raw,
            "unsupported installed RECORD path")
    parts = raw.split("/")
    up = 0
    while up < len(parts) and parts[up] == "..":
        up += 1
    require(up <= len(site_parts) and up < len(parts), "installed RECORD escapes environment")
    suffix = app._path("/".join(parts[up:]))
    prefix = tuple(site_parts[:len(site_parts) - up])
    normalized = prefix + tuple(suffix.split("/"))
    site = tuple(site_parts)
    if normalized[:len(site)] == site:
        require(up == 0, "parent-relative alias of installed site file")
        return "/".join(normalized), suffix
    require(up > 0, "invalid site-relative RECORD mapping")
    return "/".join(normalized), None


def parse_record(raw, site_parts, max_rows=MAX_ROWS):
    require(isinstance(raw, bytes) and 0 < len(raw) <= MAX_RECORD_BYTES,
            "bounded nonempty installed RECORD required")
    rows = {}
    aliases = set()
    try:
        for name, checksum, size in app._record_rows(raw, max_rows):
            path, site_path = _relative(name, site_parts)
            require(path.casefold() not in aliases, "duplicate or case-aliased installed RECORD path")
            aliases.add(path.casefold())
            rows[path] = {"path": path, "site_path": site_path, "claim": _claim(checksum, size)}
    except app.PayloadError as exc:
        raise RecordError("malformed installed RECORD") from exc
    require(bool(rows), "empty installed RECORD")
    return rows


def _observe_path(observations, name, identity):
    if observations is None:
        return
    if name in observations:
        require(observations[name] == identity, "installed audit path changed during observation")
    else:
        require(len(observations) < MAX_PATH_OBSERVATIONS, "installed audit path observation limit exceeded")
        observations[name] = identity


def _confirm_paths(root, observations):
    # Parents are inserted before children by _file_state. A replaced
    # parent or symlink is refused before a descendant is re-observed.
    for name, expected in observations.items():
        target = root / name
        try:
            actual = gate._file_identity(target.lstat())
        except FileNotFoundError:
            actual = None
        require(actual == expected, "installed audit path changed during comparison")


def _file_state(root, path, *, observations=None):
    """Reject link traversal below the stopped review root; no target follows."""
    current = root
    parts = app._path(path).split("/")
    for i, part in enumerate(parts):
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError:
            _observe_path(observations, "/".join(parts[:i + 1]), None)
            return "missing", current
        _observe_path(observations, "/".join(parts[:i + 1]), gate._file_identity(info))
        if stat.S_ISLNK(info.st_mode):
            return "linked", current
        if i < len(parts) - 1:
            if not stat.S_ISDIR(info.st_mode):
                return "nonregular", current
        elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            return "nonregular", current
    return "regular", current


def _cache_source(path):
    parts = path.split("/")
    if len(parts) < 2 or parts[-2] != "__pycache__":
        return None
    match = CACHE.fullmatch(parts[-1])
    return None if match is None else "/".join(parts[:-2] + [match.group(1) + ".py"])


def _commands(raw):
    """Return declared console/gui command names without interpreting targets."""
    require(isinstance(raw, bytes) and len(raw) <= MAX_ENTRY_POINTS, "entry points exceed limit")
    parser = configparser.ConfigParser(interpolation=None, strict=True, delimiters=("=",),
                                      empty_lines_in_values=False)
    parser.optionxform = str
    try:
        parser.read_string(raw.decode("utf-8"))
    except (UnicodeError, configparser.Error) as exc:
        raise RecordError("malformed approved entry point metadata") from exc
    require(not parser.defaults(), "entry point defaults unsupported")
    names = set()
    folded = set()
    for group in ("console_scripts", "gui_scripts"):
        if not parser.has_section(group):
            continue
        for name, target in parser.items(group, raw=True):
            require(COMMAND.fullmatch(name) is not None and name.casefold() not in folded and
                    bool(target.strip()) and "\n" not in target, "invalid or duplicate approved command name")
            folded.add(name.casefold())
            names.add(name)
            require(len(names) <= MAX_LAUNCHERS, "declared launcher roster exceeds limit")
    return names


def _declared_scripts(root, site, distributions, expected, actual, *, observations=None):
    """Only use byte-matching wheel metadata; never trust a rewritten RECORD."""
    owners, kinds, blockers = {}, {}, []
    for dist in distributions:
        name = dist["distribution"]
        path = dist["dist_info"] + "/entry_points.txt"
        commands = set()
        if path in expected:
            comparison = actual[path]
            if comparison["state"] != "exact_wheel_bytes":
                blockers.append("entry_point_metadata_not_verified:" + name)
            else:
                status, target = _file_state(root, site + "/" + path, observations=observations)
                require(status == "regular", "approved entry point metadata unavailable")
                raw = _read(target, MAX_ENTRY_POINTS)
                same(_hash(raw), receipts.byte_record(expected[path]), "entry points changed since payload comparison")
                commands = _commands(raw)
        for row in dist["files"]:
            if row["scheme"] != "scripts":
                continue
            parts = row["wheel_path"].split("/", 2)
            require(len(parts) == 3 and COMMAND.fullmatch(parts[2]), "nested or unsupported wheel script layout")
            script = parts[2]
            require(script not in commands, "wheel script conflicts with declared entry point")
            commands.add(script)
        for command in sorted(commands):
            key = command.casefold()
            require(key not in kinds, "approved distributions declare colliding command names")
            require(command.casefold() not in {x.casefold() for x in ACTIVATION} and not BOOTSTRAP_COMMAND.fullmatch(command.casefold()),
                    "approved command collides with reserved venv launcher")
            kinds[key] = command
            owners["bin/" + command] = name
            require(len(owners) <= MAX_LAUNCHERS, "combined launcher roster exceeds limit")
    return owners, blockers


def _index_non_site(outside):
    """Index permitted data paths and header suffixes once per native roster."""
    data, headers = set(), set()
    for member in outside:
        if member["scheme"] not in ("data", "headers"):
            continue
        suffix = member["wheel_path"].split("/", 2)[2]
        (data if member["scheme"] == "data" else headers).add((member["distribution"], suffix))
    return data, headers


def _matches_non_site(index, owner, path):
    data, headers = index
    if (owner, path) in data:
        return True
    if not path.startswith("include/"):
        return False
    # Match the historical slash-delimited header suffix rule without
    # scanning the complete non-site roster for each claimed file.
    offset = path.find("/")
    while offset >= 0:
        if (owner, path[offset + 1:]) in headers:
            return True
        offset = path.find("/", offset + 1)
    return False


def _row_state(row, owner, expected, actual, own_metadata, root, launchers, outside_index, budget, *, observations=None):
    """Classify one claim using approved roster, native payload rows and filesystem."""
    path, relative, claim = row["path"], row["site_path"], row["claim"]
    want = expected.get(relative)
    if want is not None:
        if want["distribution"] != owner:
            return "foreign_approved_file_claim", None
        if want["state"] == "installer_rewrites_record":
            return ("record_self_entry_unverified" if claim is None else "record_self_hash_present"), None
        if claim != receipts.byte_record(want):
            return "record_claim_differs_from_approved_wheel", None
        if actual[relative]["state"] != "exact_wheel_bytes":
            return "approved_file_not_observed_exact", None
        return "approved_wheel_and_record_match", None
    status, target = _file_state(root, path, observations=observations)
    if status != "regular":
        return "claimed_" + status, None
    if relative is not None:
        if relative.startswith(own_metadata + "/") and relative[len(own_metadata) + 1:] in app.GENERATED_METADATA:
            # Do not read installer metadata (which may contain private URLs).
            return "unverified_generated_metadata", None
        source = _cache_source(relative)
        if source is not None and expected.get(source, {}).get("distribution") == owner:
            return "unverified_bytecode", None
        return "unexpected_site_file_claim", None
    if path.startswith("bin/"):
        if launchers.get(path) != owner:
            return "unexpected_or_foreign_launcher_claim", None
        if claim is None:
            return "launcher_hash_missing", None
        raw = _read(target, min(MAX_LAUNCHER_BYTES, budget[0]))
        budget[0] -= len(raw)
        observed = _hash(raw)
        return ("launcher_matches_installer_record" if observed == claim else "launcher_record_mismatch"), observed
    # Header relocation depends on the installer scheme. Only recognize an
    # approved member with the same suffix under include; no contents are read.
    # Standard POSIX data paths are prefix-relative. Never accept arbitrary
    # self-claimed files elsewhere in the environment.
    if _matches_non_site(outside_index, owner, path):
        return "unverified_non_site_claim", None
    return "unexpected_non_site_claim", None


ACCEPTED = frozenset(("approved_wheel_and_record_match", "record_self_entry_unverified",
                      "unverified_generated_metadata", "unverified_bytecode", "unverified_non_site_claim",
                      "launcher_matches_installer_record"))


def _launcher_inventory(root):
    """Observe the bounded bin roster without following bootstrap symlinks."""
    directory = root / "bin"
    initial = directory.lstat()
    require(stat.S_ISDIR(initial.st_mode), "regular installed launcher directory required")
    identity = gate._file_identity(initial)
    members = {}
    folded = set()
    with os.scandir(directory) as scan:
        for item in scan:
            require(len(members) < MAX_LAUNCHERS, "installed launcher roster exceeds limit")
            name = app._path(item.name)
            require(name.casefold() not in folded, "case-aliased launcher roster")
            folded.add(name.casefold())
            members[name] = gate._file_identity((directory / name).lstat())
    require(gate._file_identity(directory.lstat()) == identity,
            "installed launcher directory changed during enumeration")
    return identity, members


def _preflight_records(root, site_prefix, distributions, observations):
    """Check all observed ledger sizes before decoding any installed RECORD."""
    records = {}
    total = 0
    for dist in distributions:
        owner = dist["distribution"]
        full = site_prefix + "/" + dist["dist_info"] + "/RECORD"
        status, path = _file_state(root, full, observations=observations)
        records[owner] = (status, path)
        if status == "regular":
            size = observations[full][4]
            require(0 < size <= MAX_RECORD_BYTES, "installed RECORD exceeds byte limit")
            total += size
            require(total <= MAX_TOTAL_RECORD_BYTES, "installed RECORD aggregate byte budget exceeded")
    return records


def _load_records(root, site_parts, distributions, records, observations):
    """Decode and reconcile the entire ownership roster before launcher reads."""
    site_prefix = "/".join(site_parts)
    loaded, owners, namespaces = {}, {}, {}
    total_bytes = total_rows = 0
    for dist in distributions:
        owner = dist["distribution"]
        full = site_prefix + "/" + dist["dist_info"] + "/RECORD"
        status, path = records[owner]
        require(_file_state(root, full, observations=observations) == (status, path),
                "installed RECORD changed before parsing")
        if status != "regular":
            loaded[owner] = (status, None, {})
            continue
        raw = _read(path, min(MAX_RECORD_BYTES, MAX_TOTAL_RECORD_BYTES - total_bytes))
        total_bytes += len(raw)
        claims = parse_record(raw, site_parts, MAX_ROWS - total_rows)
        total_rows += len(claims)
        for name in claims:
            dep._register_path(namespaces, name, False)
            require(name not in owners, "multiple distributions claim the same installed path")
            owners[name] = owner
        loaded[owner] = ("observed", _hash(raw)["sha256"], claims)
    return loaded, total_rows


def _preflight_launchers(root, loaded, launchers, observations):
    """Bound all declared, claimed regular launchers before hashing any of them."""
    total = 0
    for name, owner in launchers.items():
        row = loaded[owner][2].get(name)
        if row is None or row["claim"] is None:
            continue
        status, _ = _file_state(root, name, observations=observations)
        if status == "regular":
            size = observations[name][4]
            require(0 <= size <= MAX_LAUNCHER_BYTES, "installed launcher exceeds byte limit")
            total += size
            require(total <= MAX_TOTAL_LAUNCHER_BYTES,
                    "installed launcher aggregate byte budget exceeded")
    return total


def _by_owner(rows):
    grouped = {}
    for path, owner in rows:
        grouped.setdefault(owner, []).append(path)
    return grouped


def audit(destination, dependency_report, source, release_id, *, _expected_site_snapshot=None):
    """Join a fresh verified native dependency receipt to installed ownership rows.

    Callers must obtain dependency_report from a fresh native capture. The
    public capture function does that; this helper does not establish that a
    caller-supplied receipt was independently observed.
    """
    require(os.name == "posix", "only standard POSIX venv record layout supported")
    destination = Path(destination).absolute()
    root = app._directory(destination / "venv")
    site = app.site_packages(destination)
    site_parts = site.relative_to(root).parts
    site_prefix = "/".join(site_parts)
    p = receipts.validate_dependencies(dependency_report, source, release_id)
    require(p["installed_rows"] is not None, "fresh installed dependency receipt required")
    expected, _, outside = dep.combine(p["distributions"])
    actual = {row["path"]: row for row in p["installed_rows"]}
    _, _, site_snapshot = dep._installed_inventory(site, expected, with_snapshot=True)
    require(_expected_site_snapshot is None or site_snapshot == _expected_site_snapshot,
            "installed site changed since native dependency comparison")
    bin_snapshot = _launcher_inventory(root)
    observations = {"": gate._file_identity(root.lstat())}
    records = _preflight_records(root, site_prefix, p["distributions"], observations)
    launchers, blockers = _declared_scripts(root, site_prefix, p["distributions"], expected, actual,
                                            observations=observations)
    if p["approved_stable_site_payload_matches"] is not True:
        blockers.append("native_stable_payload_not_verified")
    loaded, total_rows = _load_records(root, site_parts, p["distributions"], records, observations)
    _preflight_launchers(root, loaded, launchers, observations)
    outside_index = _index_non_site(outside)
    approved_paths = _by_owner((path, want["distribution"]) for path, want in expected.items())
    launcher_paths = _by_owner(launchers.items())
    roster = []
    budget = [MAX_TOTAL_LAUNCHER_BYTES]
    for dist in p["distributions"]:
        owner, metadata = dist["distribution"], dist["dist_info"]
        status, record_sha, claims = loaded[owner]
        if status != "observed":
            blockers.append("record_" + status + ":" + owner)
            roster.append({"distribution": owner, "record_state": status, "record_sha256": None,
                           "rows": [], "missing_approved_record_paths": [], "missing_declared_launchers": []})
            continue
        rows = []
        for name, row in sorted(claims.items()):
            state, observed = _row_state(row, owner, expected, actual, metadata, root, launchers, outside_index,
                                         budget, observations=observations)
            rows.append({**row, "state": state, "observed_launcher": observed})
            if state not in ACCEPTED:
                blockers.append("record_row:" + owner + ":" + name + ":" + state)
        missing = sorted(path for path in approved_paths.get(owner, ())
                         if site_prefix + "/" + path not in claims)
        missing_launchers = sorted(path for path in launcher_paths.get(owner, ()) if path not in claims)
        blockers.extend("approved_record_path_missing:" + owner + ":" + path for path in missing)
        blockers.extend("declared_launcher_missing_record:" + owner + ":" + path for path in missing_launchers)
        roster.append({"distribution": owner, "record_state": "observed", "record_sha256": record_sha,
                       "rows": rows, "missing_approved_record_paths": missing,
                       "missing_declared_launchers": missing_launchers})
    # Inspect the top-level bin roster, including unclaimed executable files.
    observed_commands = []
    for name, identity in sorted(bin_snapshot[1].items()):
        path = "bin/" + name
        regular = stat.S_ISREG(identity[2])
        linked = stat.S_ISLNK(identity[2])
        owner = launchers.get(path)
        if owner is not None:
            state = "declared_launcher" if regular else "declared_launcher_nonregular"
        elif (name in ACTIVATION or BOOTSTRAP_COMMAND.fullmatch(name)) and (regular or linked):
            state = "unverified_venv_bootstrap"
        else:
            state = "unexpected_launcher"
        if state in ("declared_launcher_nonregular", "unexpected_launcher"):
            blockers.append("launcher_roster:" + path + ":" + state)
        observed_commands.append({"path": path, "distribution": owner, "state": state})
    for name in sorted(set(launchers) - {row["path"] for row in observed_commands}):
        blockers.append("declared_launcher_missing:" + name)
    _confirm_paths(root, observations)
    require(_launcher_inventory(root) == bin_snapshot, "installed launcher roster changed during audit")
    _, _, final_site = dep._installed_inventory(site, expected, with_snapshot=True)
    require(final_site == site_snapshot, "installed site roster changed during audit")
    result = gate.seal(SCHEMA, {"release_id": release_id, "source_commit": source,
        "dependency_report_sha256": dependency_report["sha256"], "target": p["target"],
        "distributions": roster, "observed_launchers": observed_commands,
        "unverified_non_site_wheel_member_count": len(outside), "record_row_count": total_rows,
        "selected_record_consistency_observed": not blockers, "blockers": sorted(blockers),
        **{flag: False for flag in FLAGS}})
    require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "portable audit report exceeds limit")
    return result


def capture(bundle, release_id, destination):
    custody = {}
    native = dep.capture(bundle, release_id, destination, _custody=custody)
    return audit(destination, native, native["payload"]["source_commit"], release_id,
                 _expected_site_snapshot=custody["site"])


def verify(report, pin, bundle, release_id, destination):
    gate.open_envelope(report, SCHEMA, pin)
    current = capture(bundle, release_id, destination)
    same(report, current, "installed ownership audit differs from replay")
    return current


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("bundle", "approve-release", "installed", "output"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--verify-report")
    parser.add_argument("--report-sha256")
    args = parser.parse_args(argv)
    try:
        require(bool(args.verify_report) == bool(args.report_sha256), "report and independent pin required together")
        output = Path(args.output).resolve()
        for directory in (args.bundle, args.installed):
            root = Path(directory).resolve(strict=True)
            require(output != root and root not in output.parents, "write report outside inspected roots")
        values = (args.bundle, args.approve_release, args.installed)
        result = (verify(gate.read_json(args.verify_report), args.report_sha256, *values)
                  if args.verify_report else capture(*values))
        gate.write_json(args.output, result)
        print(result["sha256"])
        return 0 if result["payload"]["selected_record_consistency_observed"] else 3
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Installed ownership audit unavailable or inconsistent; no release conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
