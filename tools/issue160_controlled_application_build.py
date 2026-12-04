"""Controlled application wheel reproducibility observation, not historical replay.

Use two separately built ordinary wheel archives and the exact native Git
source. Verify all logical archive members and RECORD before comparing
outer byte hashes and selected ZIP metadata. Equal member bytes do not
establish equal archive bytes or a reproducible build on another toolchain.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import importlib.metadata
import os
from pathlib import Path
import platform
import sys
import sysconfig
import zipfile

from . import issue160_fresh_release_rehearsal as fresh
from . import issue160_independent_replay as independent
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as private
from . import issue160_release_payload as app
from . import offline_release

PLAN = "issue160-controlled-application-build-plan/1"
REPORT = "issue160-controlled-application-build/1"
ENVIRONMENT = "issue160-controlled-build-environment/1"
MAX_DISTRIBUTIONS = 128
MIN_EPOCH = 315532800  # ZIP dates begin at 1980.
MAX_EPOCH = 4354819199
ENV_KEYS = ("SOURCE_DATE_EPOCH", "PYTHONHASHSEED", "TZ", "LC_ALL", "PYTHONDONTWRITEBYTECODE")
FLAGS = (
    "historical_original_wheel_bytes_replayed", "build_toolchain_bytes_independently_verified",
    "build_execution_attested", "cross_environment_reproducibility_established",
    "publisher_authenticity_verified", "software_supply_chain_safety_established",
    "clinical_qualification_established", "release_authorized", "merge_authorized", "deployment_authorized",
)
LIMITATIONS = (
    "Both separately supplied wheel archives are read and validated against exact native Git source and their full member RECORDs.",
    "Environment observations record interpreter, dependency versions and selected build variables, not toolchain bytes or provenance.",
    "Outer ZIP byte equality is separate from logical member-byte equality and selected central-directory metadata equality.",
    "A difference between historical and fresh archive hashes cannot establish the historical cause without original wheel bytes.",
    "This same-toolchain experiment is not historical CI replay, cross-environment reproducibility, independent approval or clinical qualification.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _epoch(value):
    gate.require(type(value) is int and MIN_EPOCH <= value <= MAX_EPOCH, "valid bounded ZIP build epoch required")
    return value


def _text(value):
    gate.require(isinstance(value, str) and 0 < len(value) <= 256 and value == value.strip()
                 and all(32 <= ord(ch) < 127 for ch in value), "bounded build environment label required")
    return value


def normalize_environment(value):
    gate.fields(value, ("schema", "python_version", "implementation", "platform", "soabi",
                        "variables", "distributions"))
    same(value["schema"], ENVIRONMENT, "unsupported build environment observation")
    variables = gate.fields(value["variables"], ENV_KEYS)
    epoch = variables["SOURCE_DATE_EPOCH"]
    gate.require(isinstance(epoch, str) and epoch.isascii() and epoch.isdecimal() and len(epoch) <= 12,
                 "canonical source-date epoch required")
    same(epoch, str(_epoch(int(epoch))), "noncanonical source-date epoch")
    same(variables, {"SOURCE_DATE_EPOCH": epoch, "PYTHONHASHSEED": "0", "TZ": "UTC",
                     "LC_ALL": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"}, "controlled build variables differ")
    roster = value["distributions"]
    gate.require(isinstance(roster, list) and 1 <= len(roster) <= MAX_DISTRIBUTIONS,
                 "bounded build distribution roster required")
    rows, seen = [], set()
    for row in roster:
        gate.fields(row, ("name", "version"))
        name = offline_release.normalized(row["name"])
        gate.require(name not in seen, "duplicate build distribution")
        seen.add(name)
        rows.append({"name": name, "version": _text(row["version"])})
    gate.require({"build", "setuptools", "wheel", "pip"} <= seen, "required build tools not observed")
    return {"schema": ENVIRONMENT, **{key: _text(value[key]) for key in
            ("python_version", "implementation", "platform", "soabi")},
            "variables": dict(variables), "distributions": sorted(rows, key=lambda row: row["name"])}


def environment():
    """Run in the actual disposable build interpreter before each build."""
    return normalize_environment({
        "schema": ENVIRONMENT, "python_version": platform.python_version(),
        "implementation": sys.implementation.name, "platform": sysconfig.get_platform(),
        "soabi": sysconfig.get_config_var("SOABI") or "none",
        "variables": {key: os.environ.get(key) for key in ENV_KEYS},
        "distributions": [{"name": dist.metadata["Name"], "version": dist.version}
                          for dist in importlib.metadata.distributions()],
    })


def freeze(spec, spec_pin, observed, observed_pin, epoch):
    s = fresh.normalize(spec)
    same(gate.digest(s), gate._digest(spec_pin), "historical source specification differs")
    e = normalize_environment(observed)
    same(gate.digest(e), gate._digest(observed_pin), "build environment commitment differs")
    epoch = _epoch(epoch)
    same(e["variables"]["SOURCE_DATE_EPOCH"], str(epoch), "build epoch differs from environment")
    return gate.seal(PLAN, {"spec": s, "spec_sha256": spec_pin, "build_environment": e,
        "build_environment_sha256": observed_pin, "source_date_epoch": epoch,
        "private_custody_required": True, **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS)})


def check_plan(value, pin):
    p = gate.open_envelope(value, PLAN, pin)
    same(value, freeze(p["spec"], p["spec_sha256"], p["build_environment"],
                       p["build_environment_sha256"], p["source_date_epoch"]), "controlled build plan differs")
    return p


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _zip_metadata(path, expected, members):
    """Selected central-directory observations only, never extract data."""
    with app._regular_open(path) as handle:
        before = os.fstat(handle.fileno())
        digest = hashlib.sha256()
        total = 0
        for data in iter(lambda: handle.read(1024 * 1024), b""):
            total += len(data)
            gate.require(total <= before.st_size <= app.MAX_TOTAL_BYTES, "wheel metadata read exceeds budget")
            digest.update(data)
        same({"sha256": digest.hexdigest(), "bytes": total}, expected, "wheel changed before ZIP metadata inspection")
        handle.seek(0)
        with zipfile.ZipFile(handle) as archive:
            rows, seen = [], set()
            for item in archive.infolist():
                name = app._path(item.filename)
                gate.require(name in members and name not in seen, "wheel metadata roster differs")
                seen.add(name)
                rows.append({"path": name, "date_time": list(item.date_time), "compression": item.compress_type,
                             "compressed_bytes": item.compress_size, "uncompressed_bytes": item.file_size,
                             "crc32": item.CRC, "flag_bits": item.flag_bits, "create_system": item.create_system,
                             "create_version": item.create_version, "extract_version": item.extract_version,
                             "external_attr": item.external_attr, "internal_attr": item.internal_attr,
                             "header_offset": item.header_offset, "extra_sha256": _sha(item.extra),
                             "comment_sha256": _sha(item.comment)})
            same(sorted(seen), sorted(members), "wheel metadata member roster incomplete")
            comment = _sha(archive.comment)
        after = os.fstat(handle.fileno())
        same([before.st_size, before.st_mtime_ns, before.st_ctime_ns, before.st_ino],
             [after.st_size, after.st_mtime_ns, after.st_ctime_ns, after.st_ino], "wheel changed during ZIP metadata inspection")
    return {"members": rows, "archive_comment_sha256": comment}


def _wheel(path, pin, expected_sources):
    path = Path(path)
    gate.require(path.is_file() and not path.is_symlink(), "regular application wheel required")
    name = app._path(path.name)
    parts = name[:-4].split("-")
    gate.require(name.startswith("clinical_ai_eval-") and name.endswith(".whl") and len(parts) in (5, 6),
                 "canonical application wheel filename required")
    measured = offline_release._copy_hash(path)
    same(measured["sha256"], gate._digest(pin), "wheel differs from retained build digest")
    dist_info = parts[0] + "-" + parts[1] + ".dist-info"
    members = app.inspect_wheel(path, pin, dist_info)
    source = app.compare_source(expected_sources, members, dist_info)
    metadata = _zip_metadata(path, measured, members)
    same(offline_release._copy_hash(path), measured, "wheel changed during controlled comparison")
    counts = Counter(row["state"] for row in source)
    return {"name": name, "archive": measured, "members": members, "metadata": metadata,
            "source_counts": dict(sorted(counts.items())),
            "source_payload_matches": all(row["state"] == "exact_source_blob" for row in source)}


def _differences(a, b):
    left, right = a["members"], b["members"]
    paths = sorted(set(left) | set(right))
    gate.require(len(paths) <= app.MAX_FILES * 2, "combined wheel member budget exceeded")
    states = Counter("added" if key not in left else "removed" if key not in right else
                     "exact" if left[key] == right[key] else "changed" for key in paths)
    lmeta = {row["path"]: row for row in a["metadata"]["members"]}
    rmeta = {row["path"]: row for row in b["metadata"]["members"]}
    fields = Counter()
    for name in set(lmeta) & set(rmeta):
        fields.update(key for key in lmeta[name] if lmeta[name][key] != rmeta[name][key])
    metadata_exact = a["metadata"] == b["metadata"]
    logical_exact = not (states["added"] or states["removed"] or states["changed"])
    outer_exact = a["archive"] == b["archive"]
    gate.require(not outer_exact or (logical_exact and metadata_exact), "identical wheel bytes have inconsistent observations")
    return {"outer_archive_bytes_exact": outer_exact, "logical_member_bytes_exact": logical_exact,
            "selected_zip_metadata_exact": metadata_exact, "member_state_counts": {
                state: states[state] for state in ("added", "removed", "changed", "exact")},
            "member_order_exact": list(lmeta) == list(rmeta),
            "archive_comment_exact": a["metadata"]["archive_comment_sha256"] == b["metadata"]["archive_comment_sha256"],
            "shared_member_metadata_field_change_counts": dict(sorted(fields.items())),
            "state": "exact_archive_bytes" if outer_exact else "different_logical_members" if not logical_exact else
                     "different_container_metadata" if not metadata_exact else "different_container_bytes_unresolved"}


def capture(repository, plan, plan_pin, left_wheel, left_pin, right_wheel, right_pin,
            left_environment, right_environment, *, authorized=False):
    gate.require(authorized is True, "explicit controlled build review authorization required")
    p = check_plan(plan, plan_pin)
    s = p["spec"]
    identity = s["ci_plan"]["identity"]
    merge = independent.local_merge_identity(repository, identity)
    git = gate.Git(repository)
    tree = git.tree(merge["commit"])
    same(gate._tree_digest(tree), s["checkout_complete_tree_sha256"], "controlled build source tree differs")
    epoch = int(git._run("show", "-s", "--format=%ct", merge["commit"]).decode("ascii").strip())
    same(_epoch(epoch), p["source_date_epoch"], "build epoch differs from pinned commit timestamp")
    for value in (left_environment, right_environment):
        same(normalize_environment(value), p["build_environment"], "separate build environment observation differs")
    a_path, b_path = Path(left_wheel), Path(right_wheel)
    gate.require(a_path.resolve(strict=True) != b_path.resolve(strict=True)
                 and not os.path.samefile(a_path, b_path), "distinct separately built wheel files required")
    sources = app.expected_sources(tree)
    a, b = _wheel(a_path, left_pin, sources), _wheel(b_path, right_pin, sources)
    same(a["name"], b["name"], "separate application wheel names differ")
    comparison = _differences(a, b)
    def summary(value):
        return {"wheel_filename": value["name"], "archive": value["archive"],
                "logical_member_count": len(value["members"]), "logical_member_roster_sha256": gate.digest(value["members"]),
                "selected_zip_metadata_sha256": gate.digest(value["metadata"]),
                "selected_source_state_counts": value["source_counts"], "source_payload_matches": value["source_payload_matches"]}
    result = gate.seal(REPORT, {
        "plan_sha256": plan_pin, "source_spec_sha256": p["spec_sha256"], "native_merge_identity": merge,
        "source_tree_sha256": s["checkout_complete_tree_sha256"], "source_date_epoch": epoch,
        "build_environment_sha256": p["build_environment_sha256"],
        "observed_build_distribution_count": len(p["build_environment"]["distributions"]),
        "first": summary(a), "second": summary(b), "comparison": comparison,
        "selected_same_toolchain_archive_reproduction_observed": comparison["outer_archive_bytes_exact"]
                    and a["source_payload_matches"] and b["source_payload_matches"],
        "private_custody_required": True, "independent_review_required": True, "closed_requirement_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS)})
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "controlled build summary exceeds limit")
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit controlled build review authorization required")
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "controlled build report does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("environment", "freeze", "capture", "verify"))
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    parser.add_argument("--source-date-epoch", type=int)
    for name in ("spec", "spec-sha256", "environment", "environment-sha256", "plan", "plan-sha256",
                 "repository", "first-wheel", "first-wheel-sha256", "second-wheel", "second-wheel-sha256",
                 "first-environment", "second-environment", "report", "report-sha256"):
        parser.add_argument("--" + name)
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private controlled build review required")
        locations = (args.spec, args.environment, args.plan, args.repository, args.first_wheel, args.second_wheel,
                     args.first_environment, args.second_environment, args.report)
        target = private._target(args.output, *[x for x in locations if x is not None])
        if args.action == "environment":
            gate.require(all(x is None for x in (*locations, args.source_date_epoch, args.spec_sha256,
                         args.environment_sha256, args.plan_sha256, args.first_wheel_sha256,
                         args.second_wheel_sha256, args.report_sha256)), "environment accepts no other inputs")
            result = environment()
            pin = gate.digest(result)
        elif args.action == "freeze":
            gate.require(all(locations[:2]) and args.spec_sha256 and args.environment_sha256
                         and all(x is None for x in (*locations[2:], args.plan_sha256, args.first_wheel_sha256,
                                                     args.second_wheel_sha256, args.report_sha256)),
                         "freeze requires only pinned source and environment")
            result = freeze(gate.read_json(args.spec), args.spec_sha256, gate.read_json(args.environment),
                            args.environment_sha256, args.source_date_epoch)
            pin = result["sha256"]
        else:
            gate.require(all(locations[2:8]) and args.plan_sha256 and args.first_wheel_sha256 and args.second_wheel_sha256
                         and all(x is None for x in (*locations[:2], args.source_date_epoch, args.spec_sha256,
                                                     args.environment_sha256)),
                         "capture and verify require both exact wheel and environment observations")
            inputs = (args.repository, gate.read_json(args.plan), args.plan_sha256, args.first_wheel,
                      args.first_wheel_sha256, args.second_wheel, args.second_wheel_sha256,
                      gate.read_json(args.first_environment), gate.read_json(args.second_environment))
            if args.action == "capture":
                gate.require(args.report is None and args.report_sha256 is None, "capture does not accept a report")
                result = capture(*inputs, authorized=True)
            else:
                gate.require(args.report and args.report_sha256, "retained controlled build report required")
                result = verify(gate.read_json(args.report), args.report_sha256, *inputs, authorized=True)
            pin = result["sha256"]
        gate.write_json(target, result)
        print(pin)
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError, zipfile.BadZipFile):
        print("private controlled application build review refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
