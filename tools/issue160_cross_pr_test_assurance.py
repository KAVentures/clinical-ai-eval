"""Cross-PR supplemental test assurance bound to independently replayed native packages.

The same-PR transition retains its strict public identity contract. This
adapter uses a separate schema and the same exact projection only after
validating two distinct candidate identities and the frozen native plan.
No test execution, selection equivalence, clinical finding or release
approval is inferred from historical counts.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import stat
import sys

from . import issue160_ci_pytest_matrix as tested
from . import issue160_ci_pytest_raw_replay as raw
from . import issue160_ci_pytest_transition as transition
from . import issue160_cross_pr_native_acceptance as native
from . import issue160_integration_gate as gate
from . import issue160_native_capability_matrix as matrix
from . import issue160_private_combined_replay as bundle

PLAN = "issue160-cross-pr-test-assurance-plan/1"
REPORT = "issue160-cross-pr-test-assurance/1"
MAX_TEST_BYTES = 2 * tested.MAX_TOTAL_ARCHIVE_BYTES
FIELDS = ("matrix_sha256", "observation_sha256", "archives")
FLAGS = tuple(sorted(set(native.FLAGS) | set(transition.FLAGS) | {
    "historical_test_evidence_transferred", "test_identity_pairing_established",
    "current_test_selection_verified", "current_test_execution_verified",
    "historical_test_failure_resolved", "test_coverage_equivalence_established",
}))
LIMITATIONS = (
    "Both native candidate packages and original source handoff independently reproduce.",
    "Both selected capability matrices and original minimized test archives must reproduce.",
    "Exact source equality and equal reported counts do not establish case identity, test selection or execution.",
    "Missing archives, zero reported counts, failed jobs and incompatible report formats remain distinct.",
    "Per-environment and per-path changes are descriptive only; no pooled clinical denominator is created.",
    "Historical results cannot satisfy a current requirement or transfer release authority.",
    "The public same-PR transition still refuses distinct PR identities.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _archive_rows(archives):
    gate.require(isinstance(archives, dict) and set(archives) <= set(tested.VERSIONS),
                 "unknown supplemental archive environment")
    total = 0
    rows = []
    for version in tested.VERSIONS:
        if version not in archives:
            continue
        data = archives[version]
        gate.require(isinstance(data, bytes) and 0 < len(data) <= tested.MAX_ARCHIVE_BYTES,
                     "invalid supplemental archive bytes")
        total += len(data)
        gate.require(total <= tested.MAX_TOTAL_ARCHIVE_BYTES, "supplemental archive budget exceeded")
        rows.append({"python_version": version, "size_bytes": len(data), "sha256": bundle._sha(data)})
    return rows


def _descriptor(value):
    gate.fields(value, FIELDS)
    rows = value["archives"]
    gate.require(isinstance(rows, list) and len(rows) <= len(tested.VERSIONS),
                 "bounded supplemental archive roster required")
    total = 0
    names = []
    result = []
    for row in rows:
        gate.fields(row, ("python_version", "size_bytes", "sha256"))
        version = row["python_version"]
        gate.require(version in tested.VERSIONS and version not in names,
                     "duplicate or unknown archive environment")
        size = row["size_bytes"]
        gate.require(type(size) is int and 0 < size <= tested.MAX_ARCHIVE_BYTES,
                     "invalid declared archive size")
        names.append(version)
        total += size
        result.append({"python_version": version, "size_bytes": size,
                       "sha256": gate._digest(row["sha256"])})
    gate.require(total <= tested.MAX_TOTAL_ARCHIVE_BYTES, "declared archive budget exceeded")
    same(names, [v for v in tested.VERSIONS if v in names], "noncanonical archive order")
    return {"matrix_sha256": gate._digest(value["matrix_sha256"]),
            "observation_sha256": gate._digest(value["observation_sha256"]), "archives": result}


def describe(observation, pin, matrix_value, matrix_pin, archives, *, authorized=False):
    gate.require(authorized is True, "explicit private test assurance authorization required")
    p = raw._header(observation, pin)
    m = gate.open_envelope(matrix_value, matrix.SCHEMA, matrix_pin)
    same(p["matrix_sha256"], matrix_pin, "retained test matrix differs")
    same(p["identity"], m["identity"], "retained test identity differs")
    return _descriptor({"matrix_sha256": matrix_pin, "observation_sha256": pin,
                        "archives": _archive_rows(archives)})


def freeze(native_plan_pin, acceptance_pin, previous, current):
    a, b = _descriptor(previous), _descriptor(current)
    for field in ("matrix_sha256", "observation_sha256"):
        gate.require(a[field] != b[field], "distinct supplemental candidate commitments required")
    gate.require(sum(row["size_bytes"] for side in (a, b) for row in side["archives"]) <= MAX_TEST_BYTES,
                 "pair supplemental archive budget exceeded")
    return gate.seal(PLAN, {
        "native_plan_sha256": gate._digest(native_plan_pin),
        "native_acceptance_sha256": gate._digest(acceptance_pin),
        "previous": a, "current": b, "private_custody_required": True,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })


def check_plan(value, pin):
    p = gate.open_envelope(value, PLAN, pin)
    gate.fields(p, ("native_plan_sha256", "native_acceptance_sha256", "previous", "current",
                    "private_custody_required", *FLAGS, "limitations"))
    same(value, freeze(p["native_plan_sha256"], p["native_acceptance_sha256"],
                       p["previous"], p["current"]), "test assurance plan differs")
    return p


def _test_preflight(repository, data, expected, descriptor, package):
    gate.require(isinstance(data, (tuple, list)) and len(data) == 3,
                 "exact supplemental observation, matrix and archive inputs required")
    observation, matrix_value, archives = data
    obs_pin, matrix_pin = expected["observation_sha256"], expected["matrix_sha256"]
    p = raw._header(observation, obs_pin)
    m = gate.open_envelope(matrix_value, matrix.SCHEMA, matrix_pin)
    same(describe(observation, obs_pin, matrix_value, matrix_pin, archives, authorized=True),
         expected, "supplemental archive or observation descriptor differs")
    for value in (p, m):
        for key in ("identity", "manifest_sha256", "package_sha256", "combined_observation_sha256"):
            same(value[key], descriptor[key], "supplemental evidence belongs to another native candidate")
    same(m["combined_plan_sha256"], descriptor["combined_plan_sha256"], "supplemental native plan differs")
    same(p["checkout_complete_tree_sha256"], m["candidate_complete_tree_sha256"],
         "supplemental and capability matrix tree differs")
    gate.require(all(m[key] is False for key in matrix.FLAGS), "matrix claims unestablished authority")
    return observation, obs_pin, (matrix_value, matrix_pin,
                                  (repository, package, descriptor["manifest_sha256"],
                                   descriptor["package_sha256"]), archives), p


def capture(repository, plan, plan_pin, native_plan, acceptance, handoff,
            previous_package, current_package, previous_test, current_test, *, authorized=False):
    gate.require(authorized is True, "explicit private test assurance authorization required")
    p = check_plan(plan, plan_pin)
    gate.open_envelope(acceptance, native.REPORT, p["native_acceptance_sha256"])
    preflight = native._preflight(native_plan, p["native_plan_sha256"], handoff,
                                  previous_package, current_package)
    _, descriptors, _ = preflight
    old = _test_preflight(repository, previous_test, p["previous"], descriptors[0], previous_package)
    new = _test_preflight(repository, current_test, p["current"], descriptors[1], current_package)
    # No native Git access before all independent supplemental pins and
    # their exact package associations have been checked.
    replay = native._capture_preflight(repository, p["native_plan_sha256"], handoff,
                                       previous_package, current_package, preflight)
    same(acceptance, replay, "retained native acceptance does not reproduce")
    for side, test in (("previous", old), ("current", new)):
        rp = replay["payload"][side]
        same(test[3]["checkout_complete_tree_sha256"], rp["source_tree_sha256"],
             "supplemental evidence tree differs from native handoff")
    projected = transition._project(repository, *old[:3], *new[:3], old[3], new[3],
                                    descriptors[0]["identity"], descriptors[1]["identity"], cross_pr=True)
    t = projected["payload"]
    gate.require(t["both_native_test_observations_replayed"] is True and not t["same_workflow_attempt"],
                 "invalid distinct native test projection")
    same(t["same_checkout_tree"], replay["payload"]["comparison"]["same_checkout_tree"],
         "native and supplemental checkout comparison differs")
    result = gate.seal(REPORT, {
        "plan_sha256": plan_pin, "native_plan_sha256": p["native_plan_sha256"],
        "native_acceptance_sha256": replay["sha256"],
        "source_handoff_sha256": replay["payload"]["handoff_sha256"],
        "previous_identity": descriptors[0]["identity"], "current_identity": descriptors[1]["identity"],
        "previous_test_descriptor": p["previous"], "current_test_descriptor": p["current"],
        "test_projection_sha256": projected["sha256"], "test_projection": projected,
        "previous_native_blockers": replay["payload"]["previous"]["native_snapshot"]["blockers"],
        "current_native_blockers": replay["payload"]["current_blockers"],
        "previous_supplemental_blockers": t["previous_supplemental_observation_blockers"],
        "current_supplemental_blockers": t["current_supplemental_observation_blockers"],
        "current_native_observation_complete": replay["payload"]["current_observation_complete"],
        "current_supplemental_observation_complete": not t["current_supplemental_observation_blockers"],
        "both_native_test_observations_replayed": True, "native_acceptance_reproduced": True,
        "private_custody_required": True, "independent_review_required": True,
        "closed_requirement_count": 0, **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "cross-PR test assurance exceeds limit")
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private test assurance authorization required")
    gate.open_envelope(report, REPORT, pin)
    actual = capture(*inputs, authorized=True)
    same(report, actual, "cross-PR test assurance does not reproduce")
    return actual


def _read_side(directory):
    root = Path(directory)
    required = {"observation.json", "matrix.json", "archives"}
    entries, before = bundle._capture_directory(root, required, label="supplemental input", regular=False)
    identities = dict(before[1])
    gate.require(stat.S_ISDIR(identities["archives"][2]), "supplemental archive directory required")
    for name in ("observation.json", "matrix.json"):
        gate.require(stat.S_ISREG(identities[name][2]) and
                     0 < identities[name][4] <= gate.MAX_DOC_BYTES,
                     "invalid supplemental JSON member")
    archive_root = entries["archives"]
    # Observe the inner directory before reading any outer documents;
    # the archive reader performs its own bounded byte checks as well.
    archives, archive_before = bundle._capture_directory(
        archive_root, label="supplemental archives", maximum_members=len(tested.VERSIONS))
    observation = gate.read_json(entries["observation.json"])
    matrix_value = gate.read_json(entries["matrix.json"])
    result = tested._read_archives(archive_root)
    bundle._confirm_directory(archive_root, set(archives), archive_before, label="supplemental archives")
    bundle._confirm_directory(root, required, before, label="supplemental input", regular=False)
    return observation, matrix_value, result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "verify"))
    parser.add_argument("--repository", required=True)
    parser.add_argument("--native-plan", required=True)
    parser.add_argument("--native-acceptance", required=True)
    parser.add_argument("--handoff", required=True)
    parser.add_argument("--previous-package", required=True)
    parser.add_argument("--current-package", required=True)
    for side in ("previous", "current"):
        parser.add_argument("--" + side + "-test-directory", required=True)
        parser.add_argument("--" + side + "-observation-sha256")
        parser.add_argument("--" + side + "-matrix-sha256")
    parser.add_argument("--native-plan-sha256")
    parser.add_argument("--native-acceptance-sha256")
    parser.add_argument("--plan")
    parser.add_argument("--plan-sha256")
    parser.add_argument("--report")
    parser.add_argument("--report-sha256")
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private test assurance authorization required")
        protected = (args.repository, args.native_plan, args.native_acceptance, args.handoff,
                     args.previous_package, args.current_package, args.previous_test_directory,
                     args.current_test_directory, *[x for x in (args.plan, args.report) if x is not None])
        target = bundle._target(args.output, *protected)
        a, b = [_read_side(path) for path in (args.previous_test_directory, args.current_test_directory)]
        pins = (args.native_plan_sha256, args.native_acceptance_sha256,
                args.previous_observation_sha256, args.previous_matrix_sha256,
                args.current_observation_sha256, args.current_matrix_sha256)
        if args.action == "freeze":
            gate.require(all(pins) and all(x is None for x in
                         (args.plan, args.plan_sha256, args.report, args.report_sha256)),
                         "freeze requires only independently retained input pins")
            left = describe(a[0], pins[2], a[1], pins[3], a[2], authorized=True)
            right = describe(b[0], pins[4], b[1], pins[5], b[2], authorized=True)
            value = freeze(pins[0], pins[1], left, right)
        else:
            gate.require(all(x is None for x in pins) and args.plan and args.plan_sha256,
                         "capture and verify require an exact plan and no replacement pins")
            previous = bundle._read_regular(args.previous_package, min(bundle.MAX_PACKAGE, native.MAX_PAIR_BYTES))
            current = bundle._read_regular(args.current_package, min(bundle.MAX_PACKAGE, native.MAX_PAIR_BYTES-len(previous)))
            inputs = (args.repository, gate.read_json(args.plan), args.plan_sha256,
                      gate.read_json(args.native_plan), gate.read_json(args.native_acceptance),
                      gate.read_json(args.handoff), previous, current, a, b)
            if args.action == "capture":
                gate.require(args.report is None and args.report_sha256 is None, "capture does not accept report")
                value = capture(*inputs, authorized=True)
            else:
                gate.require(args.report and args.report_sha256, "verify requires independently pinned report")
                value = verify(gate.read_json(args.report), args.report_sha256, *inputs, authorized=True)
        gate.write_json(target, value)
        print(value["sha256"])
        return 0
    except (OSError, gate.GateError, KeyError, TypeError, RecursionError):
        print("cross-PR test assurance refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
