"""Reconcile private identity and timing observations with canonical event XML.

The three independently pinned artifacts may originate from different
sessions. This is a consistency check, not an assertion of joint
execution or provenance. Original XML receipt and timing formats are
unchanged. No keyed item identities are copied into the derived report.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import sys

from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle
from . import issue160_pytest_event_junit as events
from . import issue160_pytest_private_identity as private
from . import issue160_pytest_timing as timing

SCHEMA = "issue160-private-test-profile-reconciliation/1"
LIMITATIONS = (
    "Three independently pinned observations are reconciled, not authenticated as one execution.",
    "Timing phase denominators are compared to keyed item reports; successful infrastructure phases are excluded from event XML.",
    "Subtest outcome counts are aggregated by file; individual subtest identities and xfail markers are not present in the event XML.",
    "Collection errors are compared globally; skipped collection events are not accounted for by the other profiles.",
    "Matching counts do not establish exhaustive selection, runtime source identity, or equivalent test behavior.",
    "No CI replacement, measured speedup or clinical qualification is established.",
)
FLAGS = tuple(sorted(set(private.FLAGS) | set(timing.FLAGS) | {
    "joint_execution_authenticated", "raw_test_identity_disclosed",
    "full_ci_replacement_authorized", "speedup_established",
}))
MAX_PATHS = timing.MAX_FILES + events.MAX_EVENTS


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _counts():
    return {kind: dict.fromkeys(events.STATUSES, 0) for kind in events.KINDS if kind != "collection"}


def _add(target, kind, status, count=1):
    target[kind][status] += count


def _identity_by_path(p):
    rows = {}
    for item in p["items"]:
        path = item["path"]
        row = rows.setdefault(path, {
            "collected_item_count": 0, "phase_report_counts": dict.fromkeys(private.PHASES, 0),
            "event_counts": _counts(),
        })
        row["collected_item_count"] += 1
        for phase in private.PHASES:
            value = item["phases"][phase]
            if value is None:
                continue
            row["phase_report_counts"][phase] += 1
            outcome = value["outcome"]
            if phase == "call":
                _add(row["event_counts"], phase, outcome)
            elif outcome != "passed":
                _add(row["event_counts"], phase, "error" if outcome == "failed" else outcome)
        for outcome, counts in item["subtest_counts"].items():
            _add(row["event_counts"], "subtest", outcome, sum(counts.values()))
    return rows


def _events_by_path(raw):
    observed = events._canonical_events(raw)
    gate.require(observed is not None, "canonical outcome event XML required")
    rows = {}
    unknown = _counts()
    collection = dict.fromkeys(events.STATUSES, 0)
    for kind, status, path in observed:
        if kind == "collection":
            collection[status] += 1
        elif path is None:
            _add(unknown, kind, status)
        else:
            _add(rows.setdefault(path, _counts()), kind, status)
    return rows, unknown, collection, len(observed)


def _event_total(counts):
    return sum(sum(row.values()) for row in counts.values())


def _row(path, identity, timed, observed):
    identity_count = 0 if identity is None else identity["collected_item_count"]
    identity_phases = dict.fromkeys(private.PHASES, 0) if identity is None else identity["phase_report_counts"]
    identity_events = _counts() if identity is None else identity["event_counts"]
    actual_events = _counts() if observed is None else observed
    reasons = []
    if (identity is None) != (timed is None):
        reasons.append("identity_timing_path_presence_differs")
    if timed is not None:
        if timed["collected_item_count"] != identity_count:
            reasons.append("collected_item_count_differs")
        if timed["phase_report_counts"] != identity_phases:
            reasons.append("phase_report_counts_differ")
    if identity_events != actual_events:
        reasons.append("outcome_event_counts_differ")
    return {
        "path": path, "identity_path_observed": identity is not None,
        "timing_path_observed": timed is not None, "event_path_observed": observed is not None,
        "identity_collected_item_count": identity_count,
        "timing_collected_item_count": None if timed is None else timed["collected_item_count"],
        "identity_phase_report_counts": identity_phases,
        "timing_phase_report_counts": None if timed is None else timed["phase_report_counts"],
        "identity_derived_event_counts": identity_events, "xml_observed_event_counts": actual_events,
        "identity_derived_event_count": _event_total(identity_events),
        "xml_observed_event_count": _event_total(actual_events),
        "discrepancies": reasons, "observed_counts_match": not reasons,
    }


def capture(identity, identity_pin, timing_value, timing_pin, raw, raw_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private profile reconciliation authorization required")
    p, t = private.validate(identity, identity_pin), timing.validate(timing_value, timing_pin)
    gate.require(isinstance(raw, bytes) and 0 < len(raw) <= events.MAX_XML_BYTES,
                 "bounded canonical event XML required")
    same(hashlib.sha256(raw).hexdigest(), gate._digest(raw_pin), "canonical event byte pin differs")
    for field in ("source_commit_label", "python_version"):
        same(p[field], t[field], "identity and timing scope differs")
    identity_paths = _identity_by_path(p)
    timed_paths = {row["path"]: row for row in t["files"]}
    observed, unknown, collection, event_count = _events_by_path(raw)
    paths = sorted(set(identity_paths) | set(timed_paths) | set(observed))
    gate.require(len(paths) <= MAX_PATHS, "profile reconciliation path budget exceeded")
    rows = [_row(path, identity_paths.get(path), timed_paths.get(path), observed.get(path)) for path in paths]
    blockers = []
    for field in ("collection_finished", "deselected_item_count", "collection_error_report_count",
                  "pytest_exit_status"):
        if p[field] != t[field]:
            blockers.append(field + "_differs")
    if not p["collection_finished"] or not t["collection_finished"]:
        blockers.append("collection_not_finished")
    if p["pytest_exit_status"] != 0 or t["pytest_exit_status"] != 0:
        blockers.append("nonzero_pytest_exit_status")
    if p["deselected_item_count"] or t["deselected_item_count"]:
        blockers.append("deselection_observed")
    if p["collection_error_report_count"] or t["collection_error_report_count"]:
        blockers.append("collection_errors_observed")
    if t["unlocated"] != timing._empty(None):
        blockers.append("unlocated_timing_observations")
    if _event_total(unknown):
        blockers.append("unlocated_outcome_events")
    if collection["error"] != p["collection_error_report_count"]:
        blockers.append("collection_error_event_count_differs")
    if collection["skipped"]:
        blockers.append("collection_skip_events_not_reconciled")
    if any(not row["observed_counts_match"] for row in rows):
        blockers.append("file_observations_differ")
    if not p["items"]:
        blockers.append("empty_identity_selection")
    # Successful exit alone does not justify complete ordinary phases.
    for item in p["items"]:
        setup, call, teardown = (item["phases"][phase] for phase in private.PHASES)
        if setup is None or teardown is None or (setup["outcome"] == "passed" and call is None):
            blockers.append("incomplete_item_phase_observation")
            break
    if any(state is not None and state["outcome"] == "failed"
           for item in p["items"] for state in item["phases"].values()) or any(
               p["subtest_outcome_counts"]["failed"].values()):
        blockers.append("failed_item_observation")
    same(event_count, sum(row["xml_observed_event_count"] for row in rows) +
         _event_total(unknown) + sum(collection.values()), "event XML accounting differs")
    result = gate.seal(SCHEMA, {
        "identity_profile_sha256": identity_pin, "timing_profile_sha256": timing_pin,
        "raw_event_report_sha256": raw_pin, "source_commit_label": p["source_commit_label"],
        "python_version": p["python_version"],
        "identity_collection_finished": p["collection_finished"],
        "timing_collection_finished": t["collection_finished"],
        "identity_pytest_exit_status": p["pytest_exit_status"],
        "timing_pytest_exit_status": t["pytest_exit_status"],
        "identity_collected_item_count": p["collected_item_count"],
        "timing_collected_item_count": t["collected_item_count"],
        "identity_collection_error_report_count": p["collection_error_report_count"],
        "timing_collection_error_report_count": t["collection_error_report_count"],
        "xml_collection_event_counts": collection, "xml_unlocated_event_counts": unknown,
        "timing_unlocated_observations": t["unlocated"],
        "xml_event_count": event_count,
        "identity_derived_noncollection_event_count": sum(row["identity_derived_event_count"] for row in rows),
        "file_count": len(rows),
        "matching_file_count": sum(row["observed_counts_match"] for row in rows),
        "discrepant_paths": [row["path"] for row in rows if not row["observed_counts_match"]],
        "blockers": blockers, "observed_profile_counts_reconcile": not blockers,
        "files": rows, "private_custody_required": True, **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "profile reconciliation exceeds document budget")
    return result


def verify(value, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private profile reconciliation authorization required")
    gate.open_envelope(value, SCHEMA, pin)
    result = capture(*inputs, authorized=True)
    same(result, value, "profile reconciliation does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("capture", "verify"):
        command = sub.add_parser(action)
        for key in ("identity-profile", "identity-profile-sha256", "timing-profile",
                    "timing-profile-sha256", "event-report", "event-report-sha256", "output"):
            command.add_argument("--" + key, required=True)
        command.add_argument("--confirm-private-custody", required=True, action="store_true")
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    a = parser.parse_args(argv)
    try:
        # Never overwrite existing files; protect the source checkout by
        # using an explicit repository-independent new private location.
        inputs = (gate.read_json(a.identity_profile), a.identity_profile_sha256,
                  gate.read_json(a.timing_profile), a.timing_profile_sha256,
                  bundle._read_regular(a.event_report, events.MAX_XML_BYTES), a.event_report_sha256)
        auth = a.confirm_private_custody
        value = (capture(*inputs, authorized=auth) if a.action == "capture" else
                 verify(gate.read_json(a.report), a.report_sha256, *inputs, authorized=auth))
        gate.write_json(a.output, value)
        print(value["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private profile reconciliation unavailable; no execution equivalence conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
