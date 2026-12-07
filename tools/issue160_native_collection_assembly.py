"""Assemble the canonical private native package from exact retained collection bytes.

Offline only. Original provider collection and independently pinned
baseline, extension and citation CI plan are mandatory. Unstable CI
metadata cannot become normalized package inputs. Missing archives
remain incomplete observations, not implied success. The canonical
native package, matrix and supplemental test verifiers remain authoritative.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import stat
import sys

from . import issue160_ci_evidence as ci
from . import issue160_ci_provider_export as exporter
from . import issue160_ci_pytest_matrix as tested
from . import issue160_citation_ci_evidence as citation
from . import issue160_combined_candidate_evidence as combined
from . import issue160_integration_gate as gate
from . import issue160_native_capability_matrix as matrix
from . import issue160_private_combined_replay as bundle
from . import issue160_private_provider_collection as collection
from . import issue160_private_review_directory as private

SCHEMA = "issue160-native-collection-assembly/1"
MANIFEST = "assembly.json"
MAX_TOTAL = 512 * 1024 * 1024
MAX_MANIFEST = 64 * 1024
FIXED = ("combined-plan.json", "combined-observation.json", "ci-export-observation.json",
         "package-manifest.json", "native-package.zip", "supplemental/matrix.json",
         "supplemental/observation.json")
OPTIONAL = tuple("supplemental/archives/pytest-" + version + ".zip" for version in tested.VERSIONS)
FLAGS = tuple(sorted(set(collection.FLAGS) | set(combined.FLAGS) | set(matrix.FLAGS) | set(tested.FLAGS)))
# Collection flags describe what the acquisition step did not establish.
# This assembly performs the exact native replay, not an independent
# execution or authentication. Keep the two statements distinct.
FLAGS = tuple(flag for flag in FLAGS if flag not in ("native_combined_observation_replayed",))
LIMITATIONS = (
    "Collection bytes and the original source and release plan commitments are independently replayed.",
    "The independently retained citation CI plan supplies release IDs; none are inferred from the current status.",
    "Inconsistent projected CI snapshots are refused rather than silently selecting the later one.",
    "Missing archives remain absent and native blockers remain visible.",
    "The canonical native package, capability matrix and supplemental pytest observation are reproduced locally.",
    "Exact native replay does not establish historical execution authenticity, scientific maturity or clinical safety.",
    "No review, requirement, merge, deployment, rerun or supersession is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _json(value):
    return gate.canonical(value) + b"\n"


def _limit(name):
    if name == "native-package.zip":
        return bundle.MAX_PACKAGE
    if name in OPTIONAL:
        return tested.MAX_ARCHIVE_BYTES
    if name == MANIFEST:
        return MAX_MANIFEST
    gate.require(name in FIXED, "unexpected assembled member")
    return gate.MAX_DOC_BYTES


def _members(files):
    gate.require(set(FIXED) <= set(files) <= set(FIXED) | set(OPTIONAL),
                 "exact assembled native package roster required")
    total = 0
    rows = []
    for name, raw in sorted(files.items()):
        gate.require(isinstance(raw, bytes) and 0 < len(raw) <= _limit(name),
                     "assembled member exceeds byte budget")
        total += len(raw)
        gate.require(total <= MAX_TOTAL, "native assembly aggregate budget exceeded")
        rows.append({"name": name, "size_bytes": len(raw), "sha256": bundle._sha(raw)})
    return rows, total


def build(repository, collection_directory, collection_pin, ci_plan, ci_pin, roster, roster_pin,
          citation_plan, citation_pin, extension, extension_pin, baseline, *, authorized=False):
    gate.require(authorized is True, "explicit private native assembly authorization required")
    identity = ci._pinned(ci_plan, ci_pin)
    same(citation._pinned(citation_plan, citation_pin), identity, "citation and collection CI identity differs")
    same(citation_plan["ci_plan"], ci_plan, "citation and collection CI plan differs")
    # Validate canonical scientific/source baseline and extension first,
    # before reading the potentially large original provider collection.
    frozen = combined.freeze(roster, roster_pin, extension, extension_pin,
                             citation_plan, citation_pin, *baseline)
    captured, files = collection._inspect_files(collection_directory, collection_pin, ci_plan, ci_pin,
                                                roster, roster_pin, authorized=True)
    p = captured["payload"]
    raw_export = bundle._json(files["ci-export-input.json"])
    observation = exporter.assess(citation_plan, citation_pin, raw_export, p["ci_export_input_sha256"])
    normalized = observation["payload"]["normalized_native_inputs"]
    gate.require(normalized is not None, "collected CI metadata has no consistent native projection")
    same(observation["payload"]["projected_snapshots_identical"], p["projected_ci_snapshots_identical"],
         "collection snapshot comparison differs")
    raw_archives = {name: files[name] for name in bundle.ARCHIVES if name in files}
    report = combined.assess(repository, frozen, frozen["sha256"], roster, roster_pin, extension, extension_pin,
                             citation_plan, citation_pin, baseline,
                             *(normalized[key] for key in ("run", "jobs", "artifacts")),
                             *(raw_archives.get(name) for name in bundle.ARCHIVES))
    docs = {
        "checklist.json": baseline[0], "mapping.json": baseline[2], "spec.json": baseline[4],
        "roster.json": roster, "extension.json": extension, "ci-plan.json": citation_plan,
        "combined-plan.json": frozen, bundle.OPTIONAL_REPORT: report,
        "ci-export-input.json": raw_export, "ci-export-observation.json": observation,
    }
    inputs = {name: _json(value) for name, value in docs.items()}
    inputs.update(raw_archives)
    pins = dict(zip(bundle.PIN_FIELDS, (baseline[1], baseline[3], baseline[5], roster_pin,
                                        extension_pin, citation_pin, frozen["sha256"])))
    pins.update(combined_observation_sha256=report["sha256"],
                ci_export_input_sha256=p["ci_export_input_sha256"],
                ci_export_observation_sha256=observation["sha256"])
    native_manifest, raw = bundle.build_from_ci_export(inputs, pins, authorized=True)
    mp, pp = native_manifest["sha256"], bundle._sha(raw)
    matrix_inputs = (repository, raw, mp, pp)
    capability = matrix.capture(*matrix_inputs, authorized=True)
    archive_inputs = {version: files["pytest-" + version + ".zip"] for version in tested.VERSIONS
                      if "pytest-" + version + ".zip" in files}
    supplemental = tested.capture(capability, capability["sha256"], matrix_inputs,
                                  archive_inputs, authorized=True)
    output = {"combined-plan.json": _json(frozen), "combined-observation.json": _json(report),
              "ci-export-observation.json": _json(observation), "package-manifest.json": _json(native_manifest),
              "native-package.zip": raw, "supplemental/matrix.json": _json(capability),
              "supplemental/observation.json": _json(supplemental)}
    for version, archive in archive_inputs.items():
        output["supplemental/archives/pytest-" + version + ".zip"] = archive
    rows, total = _members(output)
    result = gate.seal(SCHEMA, {
        "collection_sha256": collection_pin, "identity": identity,
        "core_ci_plan_sha256": ci_pin, "citation_ci_plan_sha256": citation_pin,
        "source_roster_sha256": roster_pin, "extension_sha256": extension_pin,
        "checklist_sha256": baseline[1], "mapping_sha256": baseline[3], "capability_spec_sha256": baseline[5],
        "combined_plan_sha256": frozen["sha256"], "combined_observation_sha256": report["sha256"],
        "ci_export_input_sha256": p["ci_export_input_sha256"],
        "ci_export_observation_sha256": observation["sha256"],
        "package_manifest_sha256": mp, "package_sha256": pp,
        "matrix_sha256": capability["sha256"], "supplemental_observation_sha256": supplemental["sha256"],
        "native_observation_blockers": report["payload"]["integration_observation_blockers"],
        "supplemental_observation_blockers": supplemental["payload"]["supplemental_observation_blockers"],
        "provider_scope_blockers": p["provider_scope_blockers"],
        "native_observation_complete": report["payload"]["declared_source_and_ci_observations_complete"],
        "all_declared_environment_receipts_reconciled": supplemental["payload"]["all_declared_environment_receipts_reconciled"],
        "all_declared_environment_jobs_report_success": supplemental["payload"]["all_declared_environment_jobs_report_success"],
        "supplied_native_archives": sorted(raw_archives), "supplied_test_versions": sorted(archive_inputs),
        "native_combined_observation_replayed": True, "original_collection_replayed": True,
        "native_matrix_and_supplemental_replayed": True, "members": rows, "total_member_bytes": total,
        "private_custody_required": True, "independent_review_required": True, "closed_requirement_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(_json(result)) <= MAX_MANIFEST, "native assembly manifest exceeds limit")
    return result, output


def _capture_roster(root, *, published):
    """Observe the three bounded directories and all expected leaf identities."""
    top = {name for name in FIXED if "/" not in name} | {"supplemental"}
    if published:
        top.add(MANIFEST)
    first, a = bundle._capture_directory(root, top, label="assembly root", regular=False)
    middle_names = {"archives", "matrix.json", "observation.json"}
    middle, b = bundle._capture_directory(first["supplemental"], middle_names,
                                          label="assembly supplemental", regular=False,
                                          expected_root=dict(a[1])["supplemental"])
    archive_names = {Path(name).name for name in OPTIONAL}
    archives, d = bundle._capture_directory(middle["archives"], label="assembly archives",
                                            maximum_members=len(archive_names),
                                            expected_root=dict(b[1])["archives"])
    gate.require(set(archives) <= archive_names, "unexpected assembled supplemental archive")
    entries, identities = {}, {}
    for prefix, paths, snapshot, directory_name in (
        ("", first, a, "supplemental"),
        ("supplemental/", middle, b, "archives"),
        ("supplemental/archives/", archives, d, None),
    ):
        for name, info in snapshot[1]:
            if name == directory_name:
                gate.require(stat.S_ISDIR(info[2]), "assembly directory type differs")
            else:
                gate.require(stat.S_ISREG(info[2]), "assembly leaf type differs")
                entries[prefix + name] = paths[name]
                identities[prefix + name] = info
    limits = {name: _limit(name) for name in entries}
    leaf_snapshot = (a[0], tuple(sorted(identities.items())))
    gate._preflight_directory_bytes(leaf_snapshot, limits,
                                    MAX_TOTAL + (MAX_MANIFEST if published else 0))
    # The allowance for the manifest cannot be spent on payload bytes,
    # even when the manifest itself is smaller than its maximum.
    gate.require(sum(info[4] for name, info in identities.items() if name != MANIFEST) <= MAX_TOTAL,
                 "native assembly aggregate budget exceeded")
    # Refuse observed changes to an earlier directory while the deeper
    # roster was being scanned, before any member content is read.
    try:
        for directory, snapshot in ((Path(root), a), (first["supplemental"], b),
                                    (middle["archives"], d)):
            gate.require(gate._file_identity(directory.lstat()) == snapshot[0],
                         "assembly directory changed during nested enumeration")
    except OSError as exc:
        raise gate.GateError("assembly directory unavailable during nested enumeration") from exc
    return entries, (a, b, d), leaf_snapshot


def _confirm_roster(root, expected, before, *, published):
    entries, observed, _ = _capture_roster(root, published=published)
    gate.require(set(entries) == set(expected) and observed == before,
                 "assembly directory changed during read")


def prepare(directory, *inputs, protected=(), authorized=False):
    gate.require(authorized is True, "explicit private native assembly authorization required")
    root = private._location(directory, inputs[0], inputs[1], *protected)
    value, files = build(*inputs, authorized=True)
    root.mkdir(mode=0o700)
    (root / "supplemental").mkdir(mode=0o700)
    (root / "supplemental/archives").mkdir(mode=0o700)
    for name, raw in sorted(files.items()):
        bundle._write_private(root / name, raw)
    entries, before, _ = _capture_roster(root, published=False)
    gate.require(set(entries) == set(files), "assembly publication member roster differs")
    for name, raw in files.items():
        gate.require(bundle._read_regular(entries[name], len(raw)) == raw, "published assembly bytes differ")
    _confirm_roster(root, files, before, published=False)
    bundle._write_private(root / MANIFEST, _json(value))
    retained, checked = _read(root, value["sha256"])
    same(retained, value, "published assembly manifest differs")
    gate.require(checked == files, "published assembly directory differs")
    return value


def _read(directory, pin):
    root = Path(directory)
    entries, before, leaf_snapshot = _capture_roster(root, published=True)
    raw = bundle._read_regular(entries[MANIFEST], MAX_MANIFEST)
    value = bundle._json(raw)
    p = gate.open_envelope(value, SCHEMA, pin)
    gate.require(raw == _json(value), "noncanonical native assembly manifest")
    gate.require(all(p[key] is False for key in FLAGS) and p["private_custody_required"] is True
                 and p["independent_review_required"] is True and type(p["closed_requirement_count"]) is int
                 and p["closed_requirement_count"] == 0, "native assembly claims unestablished authority")
    rows = p["members"]
    gate.require(isinstance(rows, list) and len(FIXED) <= len(rows) <= len(FIXED)+len(OPTIONAL),
                 "bounded native assembly roster required")
    index, total = {}, 0
    for row in rows:
        gate.fields(row, ("name", "size_bytes", "sha256"))
        name, size = row["name"], row["size_bytes"]
        gate.require(name in FIXED + OPTIONAL and name not in index, "unexpected assembled member")
        gate.require(type(size) is int and 0 < size <= min(_limit(name), MAX_TOTAL-total),
                     "assembled member size exceeds byte budget")
        gate._digest(row["sha256"])
        index[name] = row
        total += size
    gate.require(set(FIXED) <= set(index) and set(entries) == set(index) | {MANIFEST},
                 "assembly directory roster differs from manifest")
    exact_sizes = {name: row["size_bytes"] for name, row in index.items()}
    exact_sizes[MANIFEST] = len(raw)
    gate._preflight_directory_bytes(leaf_snapshot, {name: _limit(name) for name in entries},
                                    MAX_TOTAL + MAX_MANIFEST, exact_sizes=exact_sizes)
    files = {}
    for name, row in index.items():
        data = bundle._read_regular(entries[name], row["size_bytes"])
        same(len(data), row["size_bytes"], "assembled member size differs")
        same(bundle._sha(data), row["sha256"], "assembled member digest differs")
        files[name] = data
    expected, total = _members(files)
    same(rows, expected, "native assembly member roster differs")
    same(p["total_member_bytes"], total, "native assembly byte denominator differs")
    _confirm_roster(root, set(files) | {MANIFEST}, before, published=True)
    return value, files


def verify(directory, pin, *inputs, protected=(), authorized=False):
    gate.require(authorized is True, "explicit private native assembly authorization required")
    root = private._location(directory, inputs[0], inputs[1], *protected, existing=True)
    value, files = _read(root, pin)
    rebuilt, expected = build(*inputs, authorized=True)
    same(value, rebuilt, "native collection assembly does not reproduce")
    gate.require(files == expected, "native assembly bytes do not reproduce")
    return rebuilt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "verify"))
    parser.add_argument("--repository", required=True)
    parser.add_argument("--collection", required=True)
    parser.add_argument("--collection-sha256", required=True)
    parser.add_argument("--directory", required=True)
    parser.add_argument("--manifest-sha256")
    parser.add_argument("--output")
    parser.add_argument("--confirm-private-custody", action="store_true")
    for name in ("ci-plan", "roster", "citation-plan", "extension", "checklist", "mapping", "spec"):
        parser.add_argument("--" + name, required=True)
        parser.add_argument("--" + name + "-sha256", required=True)
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private native assembly authorization required")
        keys = ("ci_plan", "roster", "citation_plan", "extension", "checklist", "mapping", "spec")
        paths = [getattr(args, key) for key in keys]
        pairs = [(gate.read_json(path), getattr(args, key + "_sha256")) for key, path in zip(keys, paths)]
        inputs = (args.repository, args.collection, args.collection_sha256,
                  *(item for pair in pairs[:4] for item in pair),
                  tuple(item for pair in pairs[4:] for item in pair))
        if args.action == "prepare":
            gate.require(args.manifest_sha256 is None and args.output is None, "prepare requires new directory")
            value = prepare(args.directory, *inputs, protected=paths, authorized=True)
        else:
            gate.require(args.manifest_sha256 and args.output, "verify requires independent manifest pin and fresh output")
            output = bundle._target(args.output, args.directory, args.repository, args.collection, *paths)
            value = verify(args.directory, args.manifest_sha256, *inputs, protected=paths, authorized=True)
            gate.write_json(output, value)
        print(value["sha256"])
        return 0
    except (OSError, gate.GateError, KeyError, TypeError, RecursionError):
        print("private native collection assembly refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
