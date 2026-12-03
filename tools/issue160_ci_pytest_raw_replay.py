"""Independently replay optional raw JUnit bytes against a retained matrix receipt.

The normal CI artifact deliberately omits raw XML. A separately authorized
operator may retain that XML through an approved custody path. Exact bytes
must reproduce the original minimized receipt and the complete native
matrix. Even exact replay is not runner authentication, re-execution,
test selection verification, or clinical qualification.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from . import issue160_ci_pytest_matrix as tested
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle
from . import issue160_retained_pytest_report as junit

PLAN = "issue160-ci-pytest-raw-replay-plan/1"
REPORT = "issue160-ci-pytest-raw-replay-observation/1"
MAX_TOTAL_RAW_BYTES = 128 * 1024 * 1024
FLAGS = tuple(sorted(set(tested.FLAGS) - {"raw_junit_independently_replayed"} | {
    "runner_identity_independently_attested",
    "raw_report_author_authenticated",
    "all_expected_testcases_executed",
    "actual_ci_execution_reproduced",
}))
LIMITATIONS = (
    "Only explicitly supplied independently pinned raw JUnit reports are replayed.",
    "Exact raw bytes must reproduce the previously retained minimized runner receipt.",
    "A matching report digest does not authenticate the original runner or prove execution.",
    "The normal CI upload omits raw XML; this tool does not acquire or disclose it.",
    "Historical missing reports and unavailable environments remain visible.",
    "No review, release, requirement closure or clinical qualification is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _header(value, pin):
    p = gate.open_envelope(value, tested.REPORT, pin)
    gate.require(p["native_matrix_replayed"] is True and p["private_custody_required"] is True
                 and p["independent_review_required"] is True
                 and type(p["closed_requirement_count"]) is int and p["closed_requirement_count"] == 0
                 and all(p[key] is False for key in tested.FLAGS),
                 "pytest matrix observation authority differs")
    for field in ("matrix_sha256", "manifest_sha256", "package_sha256",
                  "combined_observation_sha256", "tracked_test_path_roster_sha256"):
        gate._digest(p[field])
    rows = p["environments"]
    gate.require(isinstance(rows, list) and len(rows) == len(tested.VERSIONS),
                 "exact declared Python environment roster required")
    same([row["python_version"] for row in rows], list(tested.VERSIONS), "Python environment order differs")
    return p


def freeze(value, pin, raw_pins, *, authorized=False):
    gate.require(authorized is True, "explicit private raw report authorization required")
    p = _header(value, pin)
    gate.require(isinstance(raw_pins, dict) and 1 <= len(raw_pins) <= len(tested.VERSIONS)
                 and set(raw_pins) <= set(tested.VERSIONS), "bounded explicit raw report roster required")
    rows = []
    for env in p["environments"]:
        version = env["python_version"]
        if version not in raw_pins:
            continue
        receipt = env["receipt"]
        gate.require(receipt is not None, "raw report lacks retained minimized receipt")
        digest = gate._digest(raw_pins[version])
        same(digest, receipt["raw_junit_sha256"], "raw report pin differs from retained receipt")
        rows.append({
            "python_version": version,
            "receipt_sha256": gate._digest(receipt["receipt_sha256"]),
            "raw_junit_sha256": digest,
            "raw_junit_size_bytes": receipt["raw_junit_size_bytes"],
        })
    return gate.seal(PLAN, {
        "pytest_matrix_observation_sha256": pin,
        "matrix_sha256": p["matrix_sha256"],
        "identity": p["identity"],
        "raw_report_roster": rows,
        "private_custody_required": True,
    })


def _plan(plan, pin, value, value_pin):
    p = gate.open_envelope(plan, PLAN, pin)
    rows = p["raw_report_roster"]
    gate.require(isinstance(rows, list) and 1 <= len(rows) <= len(tested.VERSIONS),
                 "bounded raw report plan roster required")
    pins = {}
    for row in rows:
        gate.fields(row, ("python_version", "receipt_sha256", "raw_junit_sha256", "raw_junit_size_bytes"))
        version = tested._version(row["python_version"])
        gate.require(version not in pins, "duplicate raw report environment")
        pins[version] = gate._digest(row["raw_junit_sha256"])
    same(plan, freeze(value, value_pin, pins, authorized=True), "raw report plan does not reproduce")
    return p


def _preflight(plan, plan_pin, value, value_pin, raw_reports):
    p = _plan(plan, plan_pin, value, value_pin)
    roster = p["raw_report_roster"]
    gate.require(isinstance(raw_reports, dict) and set(raw_reports) == {row["python_version"] for row in roster},
                 "exact independently pinned raw report roster required")
    total = 0
    for row in roster:
        raw = raw_reports[row["python_version"]]
        digest = junit._sha(raw)
        total += len(raw)
        gate.require(total <= MAX_TOTAL_RAW_BYTES, "aggregate raw report budget exceeded")
        same(digest, row["raw_junit_sha256"], "raw report byte digest differs")
        same(len(raw), row["raw_junit_size_bytes"], "raw report byte count differs")
    return p


def capture(value, pin, plan, plan_pin, raw_reports, observation_inputs, *, authorized=False):
    """Check all independent byte commitments before replaying the native matrix."""
    gate.require(authorized is True, "explicit private raw report authorization required")
    frozen = _preflight(plan, plan_pin, value, pin, raw_reports)
    p = _header(value, pin)
    matrix, matrix_pin, matrix_inputs, archives = observation_inputs
    same(matrix_pin, p["matrix_sha256"], "raw replay matrix pin differs")
    repository = matrix_inputs[0]
    tested.verify(value, pin, *observation_inputs, authorized=True)
    environments = {row["python_version"]: row for row in p["environments"]}
    rows = []
    for version in tested.VERSIONS:
        env = environments[version]
        receipt = env["receipt"]
        if version not in raw_reports:
            rows.append({
                "python_version": version,
                "retained_minimized_receipt_sha256": None if receipt is None else receipt["receipt_sha256"],
                "raw_junit_sha256": None if receipt is None else receipt["raw_junit_sha256"],
                "raw_report_state": "minimized_receipt_unavailable" if receipt is None else "raw_report_not_supplied",
                "raw_report_replayed": False,
                "reported_outcome_counts": None,
                "reported_case_count": None,
                "original_execution_independently_reproduced": False,
                **({"report_format": receipt["report_format"], "event_kind_outcome_counts": None}
                   if receipt is not None and "report_format" in receipt else {}),
            })
            continue
        raw = raw_reports[version]
        rebuilt = tested.make_receipt(repository, p["identity"], version, raw)
        rebuilt_payload = rebuilt["payload"]
        same(rebuilt["sha256"], receipt["receipt_sha256"], "raw report does not reproduce retained receipt")
        same(rebuilt_payload["summary"], receipt["summary"], "raw report does not reproduce retained summary")
        rows.append({
            "python_version": version,
            "retained_minimized_receipt_sha256": receipt["receipt_sha256"],
            "raw_junit_sha256": receipt["raw_junit_sha256"],
            "raw_report_state": "exact_raw_report_replayed",
            "raw_report_replayed": True,
            "reported_outcome_counts": rebuilt_payload["summary"]["reported_outcome_counts"],
            "reported_case_count": rebuilt_payload["summary"]["reported_case_count"],
            "original_execution_independently_reproduced": False,
            **({"report_format": rebuilt_payload["report_format"],
                "event_kind_outcome_counts": rebuilt_payload["event_kind_outcome_counts"]}
               if rebuilt["schema"] == tested.EVENT_RECEIPT else {}),
        })
    observed = sum(row["raw_report_replayed"] for row in rows)
    same(observed, len(frozen["raw_report_roster"]), "raw replay denominator differs")
    result = gate.seal(REPORT, {
        "plan_sha256": plan_pin,
        "pytest_matrix_observation_sha256": pin,
        "matrix_sha256": p["matrix_sha256"],
        "identity": p["identity"],
        "environment_raw_replays": rows,
        "declared_raw_report_count": len(frozen["raw_report_roster"]),
        "exact_raw_report_replay_count": observed,
        "all_declared_raw_reports_reproduced": True,
        "all_python_environment_raw_reports_reproduced": observed == len(tested.VERSIONS),
        "native_pytest_matrix_replayed": True,
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "raw replay observation exceeds limit")
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private raw report authorization required")
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "raw pytest replay observation does not reproduce")
    return result


def _read_raw(directory, plan, plan_pin, value, pin):
    p = _plan(plan, plan_pin, value, pin)
    expected = {"pytest-" + row["python_version"] + ".xml": row for row in p["raw_report_roster"]}
    root = Path(directory)
    gate.require(root.is_dir() and not root.is_symlink(), "private raw report directory required")
    seen, total = set(), 0
    for path in root.iterdir():
        gate.require(path.name in expected and path.name not in seen and not path.is_symlink()
                     and path.is_file(), "unexpected raw report directory member")
        size = path.stat().st_size
        same(size, expected[path.name]["raw_junit_size_bytes"], "raw report file byte count differs")
        gate.require(0 < size <= junit.MAX_XML_BYTES, "raw report exceeds size limit")
        total += size
        gate.require(total <= MAX_TOTAL_RAW_BYTES, "aggregate raw report budget exceeded")
        seen.add(path.name)
    same(sorted(seen), sorted(expected), "raw report directory incomplete")
    return {row["python_version"]: bundle._read_regular(root / name, junit.MAX_XML_BYTES)
            for name, row in sorted(expected.items())}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    init = sub.add_parser("freeze")
    for key in ("observation", "observation-sha256", "raw-pins", "output"):
        init.add_argument("--" + key, required=True)
    for action in ("capture", "verify"):
        command = sub.add_parser(action)
        for key in ("repository", "package", "manifest-sha256", "package-sha256",
                    "matrix", "matrix-sha256", "archives", "observation", "observation-sha256",
                    "plan", "plan-sha256", "raw-reports", "output"):
            command.add_argument("--" + key, required=True)
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    for command in sub.choices.values():
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
    a = p.parse_args(argv)
    try:
        value = gate.read_json(a.observation)
        if a.action == "freeze":
            out = bundle._target(a.output)
            result = freeze(value, a.observation_sha256, gate.read_json(a.raw_pins),
                            authorized=a.confirm_private_custody)
        else:
            out = bundle._target(a.output, a.repository, a.archives, a.raw_reports)
            plan = gate.read_json(a.plan)
            raw = _read_raw(a.raw_reports, plan, a.plan_sha256, value, a.observation_sha256)
            inputs = (value, a.observation_sha256, plan, a.plan_sha256, raw,
                      (gate.read_json(a.matrix), a.matrix_sha256,
                       (a.repository, bundle._read_regular(a.package, bundle.MAX_PACKAGE),
                        a.manifest_sha256, a.package_sha256), tested._read_archives(a.archives)))
            result = (capture(*inputs, authorized=a.confirm_private_custody) if a.action == "capture" else
                      verify(gate.read_json(a.report), a.report_sha256, *inputs,
                             authorized=a.confirm_private_custody))
        gate.write_json(out, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private raw pytest replay unavailable; no qualification conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
