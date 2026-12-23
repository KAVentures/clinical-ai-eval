"""Pinned build-only wheelhouse, distinct from application release approval.

The canonical dependency wheel/RECORD validator is reused for every build
tool wheel. The lock captures exact observed bytes, not publisher identity.
It can generate a hash-restricted download roster and verify a stopped
disposable build environment without running that environment.
"""
from __future__ import annotations

import argparse
from collections import Counter
import os
from pathlib import Path
import platform
import sys
import sysconfig

from . import issue160_dependency_payload as dep
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as private
from . import issue160_release_payload as app
from . import offline_release as release

LOCK = "issue160-build-toolchain-lock/1"
REPORT = "issue160-build-toolchain-observation/1"
SPEC = "issue160-build-toolchain-versions/1"
MAX_WHEELS = 32
MAX_ARCHIVE_BYTES = 128 * 1024 * 1024
MAX_EXPANDED_BYTES = 384 * 1024 * 1024
REQUIRED = frozenset(("pip", "setuptools", "wheel", "build"))
FLAGS = (
    "publisher_authenticity_verified", "toolchain_independently_approved",
    "full_interpreter_integrity_verified", "full_installed_runtime_integrity_verified",
    "build_execution_attested", "network_isolation_established",
    "historical_release_reproduced", "clinical_qualification_established",
    "merge_authorized", "deployment_authorized",
)
LIMITATIONS = (
    "Exact build-tool wheel hashes and native RECORD consistency are observed, not publisher authenticity.",
    "The target includes the observed base interpreter executable bytes, full Python version and native platform labels; it is not the full runtime.",
    "Only approved wheel stable site-package bytes are compared; generated metadata, bytecode, non-site files and bootstrap roots remain separate.",
    "The explicit build-only roster is not an application release manifest or an independent approval.",
    "Hash-restricted acquisition and local installation do not establish an air-gapped or sandboxed build.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _label(value, *, optional=False):
    gate.require(isinstance(value, str) and (optional or bool(value)) and len(value) <= 256
                 and value.isascii() and all(32 <= ord(ch) < 127 for ch in value),
                 "bounded build target label required")
    return value


def _version(value):
    gate.require(isinstance(value, str) and release.VERSION.fullmatch(value) is not None,
                 "invalid build tool version")
    return value


def normalize_spec(spec):
    gate.fields(spec, ("schema", "versions"))
    same(spec["schema"], SPEC, "unsupported build tool version roster")
    rows = spec["versions"]
    gate.require(isinstance(rows, dict) and 4 <= len(rows) <= MAX_WHEELS,
                 "bounded build tool version roster required")
    versions = {}
    for raw, version in rows.items():
        name = release.normalized(raw)
        gate.require(name == raw and name not in versions and name != "clinical-ai-eval",
                     "noncanonical or application distribution in build tool roster")
        versions[name] = _version(version)
    gate.require(REQUIRED <= set(versions), "required build tools missing")
    return {"schema": SPEC, "versions": dict(sorted(versions.items()))}


def target():
    # The base executable may be a symlink by design. Hash the resolved
    # trusted interpreter file, not its absolute installation path.
    binary = Path(getattr(sys, "_base_executable", sys.executable)).resolve(strict=True)
    return normalize_target({"implementation": sys.implementation.name,
                             "python_version": platform.python_version(),
                             "platform": sysconfig.get_platform(),
                             "machine": platform.machine(),
                             "system": platform.system(),
                             "soabi": sysconfig.get_config_var("SOABI") or "",
                             "libc": list(platform.libc_ver()),
                             "base_executable": release._copy_hash(binary)})


def normalize_target(value):
    fields = ("implementation", "python_version", "platform", "machine", "system", "soabi",
              "libc", "base_executable")
    gate.fields(value, fields)
    libc = value["libc"]
    gate.require(isinstance(libc, list) and len(libc) == 2, "invalid target libc labels")
    binary = gate.fields(value["base_executable"], ("sha256", "bytes"))
    gate.require(type(binary["bytes"]) is int and 0 < binary["bytes"] <= MAX_ARCHIVE_BYTES,
                 "invalid base interpreter size")
    return {**{key: _label(value[key], optional=key == "soabi") for key in fields[:6]},
            "libc": [_label(x, optional=True) for x in libc],
            "base_executable": {"sha256": gate._digest(binary["sha256"]), "bytes": binary["bytes"]}}


def _wheel_record(filename, record):
    gate.fields(record, ("name", "version", "sha256", "bytes"))
    name = release.normalized(record["name"])
    same(name, record["name"], "noncanonical build tool distribution")
    version = _version(record["version"])
    gate.require(isinstance(filename, str) and release.WHEEL.fullmatch(filename) is not None,
                 "invalid build tool wheel filename")
    parts = filename[:-4].split("-")
    gate.require(len(parts) in (5, 6) and release.normalized(parts[0]) == name and parts[1] == version,
                 "build tool wheel filename differs from identity")
    # This first controlled lane is intentionally portable pure wheels
    # only; platform binary toolchains need a separately reviewed scope.
    gate.require(parts[-3:] == ["py3", "none", "any"], "pure Python build tool wheel required")
    gate.require(type(record["bytes"]) is int and 0 < record["bytes"] <= MAX_ARCHIVE_BYTES,
                 "invalid build tool wheel byte size")
    return {"name": name, "version": version, "sha256": gate._digest(record["sha256"]), "bytes": record["bytes"]}


def normalize_lock_payload(value):
    gate.fields(value, ("spec", "spec_sha256", "target", "wheels", *FLAGS, "limitations"))
    spec = normalize_spec(value["spec"])
    same(gate.digest(spec), gate._digest(value["spec_sha256"]), "build tool version specification pin differs")
    t = normalize_target(value["target"])
    wheels = value["wheels"]
    gate.require(isinstance(wheels, dict) and len(wheels) == len(spec["versions"]),
                 "build tool wheel roster differs from exact version roster")
    rows = {}
    seen, folded, total = set(), set(), 0
    for filename, record in sorted(wheels.items()):
        row = _wheel_record(filename, record)
        name = row["name"]
        gate.require(name not in seen and filename.casefold() not in folded
                     and spec["versions"].get(name) == row["version"], "unexpected build tool wheel")
        seen.add(name)
        folded.add(filename.casefold())
        total += row["bytes"]
        gate.require(total <= MAX_ARCHIVE_BYTES, "aggregate build tool wheel bytes exceed budget")
        rows[filename] = row
    same(seen == set(spec["versions"]), True, "incomplete build tool wheel roster")
    return {"spec": spec, "spec_sha256": value["spec_sha256"], "target": t, "wheels": rows,
            **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS)}


def check_lock(lock, pin):
    p = gate.open_envelope(lock, LOCK, pin)
    same(p, normalize_lock_payload(p), "build toolchain lock differs from canonical scope")
    return p


def _roster(directory):
    root = release.root(directory)
    paths = []
    with os.scandir(root) as entries:
        for entry in entries:
            gate.require(len(paths) < MAX_WHEELS and entry.is_file(follow_symlinks=False)
                         and release.WHEEL.fullmatch(entry.name) is not None,
                         "build wheelhouse must contain only regular bounded wheel files")
            paths.append(root / entry.name)
    gate.require(paths, "empty build tool wheelhouse")
    return root, sorted(paths)


def _observe_wheels(directory, records):
    root, paths = _roster(directory)
    same([path.name for path in paths], sorted(records), "build tool wheelhouse roster differs")
    distributions, total, files = [], 0, 0
    for path in paths:
        row = records[path.name]
        current = release._copy_hash(path)
        same(current, {k: row[k] for k in ("bytes", "sha256")}, "build tool wheel bytes differ")
        same(release._metadata(path), {k: row[k] for k in ("name", "version")},
             "build tool wheel metadata differs")
        value = dep.inspect_distribution(path, row)
        distributions.append(value)
        total += value["expanded_bytes"]
        files += len(value["files"])
        gate.require(total <= MAX_EXPANDED_BYTES and files <= dep.MAX_FILES,
                     "build tool expanded payload exceeds budget")
    dep.combine(distributions)
    same([path.name for path in _roster(root)[1]], sorted(records), "build tool roster changed during review")
    return distributions


def freeze(directory, spec, spec_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private build tool observation required")
    s = normalize_spec(spec)
    same(gate.digest(s), gate._digest(spec_pin), "build tool version roster differs from retained pin")
    _, paths = _roster(directory)
    records, total = {}, 0
    for path in paths:
        size = path.stat().st_size
        gate.require(0 < size <= MAX_ARCHIVE_BYTES-total, "build wheelhouse byte budget exceeded")
        row = {**release._metadata(path), **release._copy_hash(path)}
        total += row["bytes"]
        records[path.name] = _wheel_record(path.name, row)
    payload = normalize_lock_payload({"spec": s, "spec_sha256": spec_pin, "target": target(),
                                      "wheels": records, **dict.fromkeys(FLAGS, False),
                                      "limitations": list(LIMITATIONS)})
    _observe_wheels(directory, payload["wheels"])
    return gate.seal(LOCK, payload)


def requirements(lock, pin):
    """Emit only canonical exact names, versions and hashes, no URLs/options."""
    p = check_lock(lock, pin)
    # PEP 440 versions were checked against the existing restricted
    # manifest syntax. This syntax never permits requirement operators,
    # whitespace, direct URLs, or shell expressions.
    return "".join("%s==%s --hash=sha256:%s\n" % (row["name"], row["version"], row["sha256"])
                   for row in sorted(p["wheels"].values(), key=lambda row: row["name"])).encode("ascii")


def observe(directory, lock, pin, installed=None, *, authorized=False):
    gate.require(authorized is True, "explicit private build tool observation required")
    p = check_lock(lock, pin)
    same(target(), p["target"], "build toolchain target or base interpreter differs")
    root = release.root(directory)
    distributions = _observe_wheels(root, p["wheels"])
    expected, _, outside = dep.combine(distributions)
    rows, roots = None, None
    if installed is not None:
        dest = release.root(installed)
        gate.require(dest != root and root not in dest.parents and dest not in root.parents,
                     "separate stopped build environment required")
        rows, roots, outside = dep.compare_installed(app.site_packages(dest), distributions)
    summary = dep.summary(rows, roots, outside)
    counts = None if rows is None else dict(sorted(Counter(row["state"] for row in rows).items()))
    root_counts = None if roots is None else dict(sorted(Counter(row["state"] for row in roots).items()))
    blockers = []
    if rows is not None:
        if summary["approved_stable_site_payload_matches"] is not True:
            blockers.append("selected_build_tool_installed_payload_differs")
        # For this build-only lane, pip and setuptools are included in
        # the explicit wheel roster. No unowned bootstrap exception may
        # silently supply extra build code.
        if summary["unverified_bootstrap_root_count"]:
            blockers.append("unowned_build_bootstrap_root_observed")
        unexpected_hooks = [row for row in roots if row["startup_hook_name"]
                            and row["state"] != "approved_namespace"]
        if unexpected_hooks:
            blockers.append("unowned_build_startup_hook_observed")
    return gate.seal(REPORT, {"lock_sha256": pin, "target": p["target"],
        "wheel_count": len(distributions), "wheel_roster_sha256": gate.digest(p["wheels"]),
        "wheel_distribution_inventory_sha256": gate.digest(distributions),
        "expected_site_member_count": len(expected), "installed_member_state_counts": counts,
        "installed_root_state_counts": root_counts, "installed_member_roster_sha256": None if rows is None else gate.digest(rows),
        "selected_stable_site_payload_matches": summary["approved_stable_site_payload_matches"],
        "unverified_non_site_scheme_count": summary["unverified_non_site_scheme_count"],
        "unverified_installer_metadata_count": summary["unverified_installer_metadata_count"],
        "unverified_bytecode_count": summary["unverified_bytecode_count"],
        "unverified_bootstrap_root_count": summary["unverified_bootstrap_root_count"],
        "observed_startup_hook_count": summary["observed_startup_hook_count"],
        "build_toolchain_blockers": blockers,
        "exact_wheelhouse_bytes_observed": True,
        "selected_stopped_build_tool_bytes_match": None if rows is None else not blockers,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS)})


def verify(report, report_pin, *inputs, authorized=False):
    gate.open_envelope(report, REPORT, report_pin)
    result = observe(*inputs, authorized=authorized)
    same(result, report, "build toolchain observation does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "requirements", "observe", "verify"))
    parser.add_argument("--confirm-private-custody", action="store_true")
    parser.add_argument("--output", required=True)
    for name in ("wheelhouse", "spec", "spec-sha256", "lock", "lock-sha256", "installed", "report", "report-sha256"):
        parser.add_argument("--" + name)
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private build tool review required")
        target_path = private._target(args.output, *[x for x in (args.wheelhouse, args.spec, args.lock,
                                                                   args.installed, args.report) if x is not None])
        if args.action == "freeze":
            gate.require(args.wheelhouse and args.spec and args.spec_sha256
                         and all(x is None for x in (args.lock, args.lock_sha256, args.installed,
                                                     args.report, args.report_sha256)), "freeze requires only version scope and wheels")
            result = freeze(args.wheelhouse, gate.read_json(args.spec), args.spec_sha256, authorized=True)
        elif args.action == "requirements":
            gate.require(args.lock and args.lock_sha256 and all(x is None for x in
                         (args.wheelhouse, args.spec, args.spec_sha256, args.installed, args.report, args.report_sha256)),
                         "requirements requires only the exact retained lock")
            raw = requirements(gate.read_json(args.lock), args.lock_sha256)
            private._write_private(target_path, raw)
            print(gate.digest(raw.decode("ascii")))
            return 0
        else:
            gate.require(args.lock and args.lock_sha256 and args.wheelhouse and args.spec is None and args.spec_sha256 is None,
                         "observe requires exact wheelhouse and lock")
            values = (args.wheelhouse, gate.read_json(args.lock), args.lock_sha256, args.installed)
            if args.action == "verify":
                gate.require(args.report and args.report_sha256, "retained report and pin required")
                result = verify(gate.read_json(args.report), args.report_sha256, *values, authorized=True)
            else:
                gate.require(args.report is None and args.report_sha256 is None, "observe does not accept a report")
                result = observe(*values, authorized=True)
        gate.write_json(target_path, result)
        print(result["sha256"])
        if args.action in ("observe", "verify") and result["payload"]["build_toolchain_blockers"]:
            return 3
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("private pinned build toolchain operation refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
