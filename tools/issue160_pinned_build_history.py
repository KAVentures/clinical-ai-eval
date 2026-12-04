"""Replay distinct source-free pinned build campaign observations.

This comparator re-applies the canonical within-run report validators to
both independently retained campaign scopes. It does not retrieve original
wheel bytes or reconstruct an execution from a hash. Each report's run,
attempt, toolchain lock and exact frozen source remain explicit.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from . import issue160_cross_runner_build as cross
from . import issue160_build_toolchain_lock as toolchain
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as private

PLAN = "issue160-pinned-build-history-plan/1"
REPORT = "issue160-pinned-build-history/1"
NAMES = ("plan", "first", "second", "comparison")
FLAGS = tuple(sorted(set(cross.FLAGS) | {
    "original_build_wheels_retained", "original_runner_bytes_replayed",
    "independent_provider_run_identity_verified", "universal_reproducibility_established",
}))
LIMITATIONS = (
    "Each campaign's exact independently pinned source-free runner and comparison envelopes are replayed.",
    "Distinct declared workflow run IDs are required; these labels and summaries are not provider execution attestations.",
    "The source specification and exact observed build-tool wheel lock must be identical across the compared campaigns.",
    "Archive, logical member, ZIP metadata, selected source and build-tool commitments are compared separately.",
    "Historical raw wheel bytes, original runner state and toolchain publisher authenticity are not reconstructed.",
    "Matching commitments from these campaigns do not establish clinical qualification or release authorization.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _pins(value):
    gate.fields(value, NAMES)
    return {key: gate._digest(value[key]) for key in NAMES}


def _campaign(lock, lock_pin, values, pins):
    gate.fields(values, NAMES)
    pins = _pins(pins)
    p = cross.check_plan(values["plan"], pins["plan"], lock, lock_pin)
    gate.open_envelope(values["comparison"], cross.REPORT, pins["comparison"])
    observed = cross.compare(values["plan"], pins["plan"], lock, lock_pin, values["first"], pins["first"],
                             values["second"], pins["second"], authorized=True)
    same(observed, values["comparison"], "retained within-run build comparison differs from replay")
    rows = {side: cross.validate_runner(values[side], pins[side], p, pins["plan"], side)
            for side in cross.SIDES}
    return p, observed["payload"], rows


def freeze(lock, lock_pin, previous_plan, previous_pins, current_plan, current_pins):
    toolchain.check_lock(lock, lock_pin)
    prior, current = _pins(previous_pins), _pins(current_pins)
    a = cross.check_plan(previous_plan, prior["plan"], lock, lock_pin)
    b = cross.check_plan(current_plan, current["plan"], lock, lock_pin)
    same(a["spec"], b["spec"], "cross-campaign native source specification differs")
    same(a["source_date_epoch"], b["source_date_epoch"], "cross-campaign source timestamp differs")
    gate.require(a["declared_run_id"] != b["declared_run_id"], "distinct workflow run IDs required")
    gate.require(not (set(prior.values()) & set(current.values())), "original runner/campaign pins reused")
    return gate.seal(PLAN, {"build_lock_sha256": lock_pin, "source_spec_sha256": a["spec_sha256"],
        "source_tree_sha256": a["spec"]["checkout_complete_tree_sha256"], "source_date_epoch": a["source_date_epoch"],
        "previous": {"run_id": a["declared_run_id"], "run_attempt": a["declared_run_attempt"], "pins": prior},
        "current": {"run_id": b["declared_run_id"], "run_attempt": b["declared_run_attempt"], "pins": current},
        "private_custody_required": True, **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS)})


def check_plan(plan, pin, lock, lock_pin, previous_plan, current_plan):
    p = gate.open_envelope(plan, PLAN, pin)
    same(plan, freeze(lock, lock_pin, previous_plan, p["previous"]["pins"], current_plan, p["current"]["pins"]),
         "pinned build history plan differs")
    return p


def _cross_pair(old, new):
    a, b = old["application_wheel"], new["application_wheel"]
    archive = a["filename"] == b["filename"] and a["archive"] == b["archive"]
    logical = a["logical_member_roster_sha256"] == b["logical_member_roster_sha256"]
    metadata = a["selected_zip_metadata_sha256"] == b["selected_zip_metadata_sha256"]
    gate.require(not archive or (logical and metadata and a["logical_member_count"] == b["logical_member_count"]),
                 "same archive commitment has contradictory cross-run member or metadata commitments")
    return {"previous_side": old["side"], "current_side": new["side"],
            "archive_commitments_exact": archive, "logical_member_commitments_exact": logical,
            "selected_zip_metadata_commitments_exact": metadata,
            "selected_source_state_counts_exact": a["selected_source_state_counts"] == b["selected_source_state_counts"],
            "both_selected_sources_positive": a["source_payload_matches"] is True and b["source_payload_matches"] is True,
            "build_environment_commitments_exact": old["build_environment_sha256"] == new["build_environment_sha256"],
            "selected_toolchain_boundary_commitments_exact": old["build_toolchain_boundary"] == new["build_toolchain_boundary"],
            "previous_archive_sha256": a["archive"]["sha256"], "current_archive_sha256": b["archive"]["sha256"],
            "previous_archive_bytes": a["archive"]["bytes"], "current_archive_bytes": b["archive"]["bytes"]}


def capture(plan, plan_pin, lock, lock_pin, previous, current, *, authorized=False):
    gate.require(authorized is True, "explicit private history comparison required")
    p = check_plan(plan, plan_pin, lock, lock_pin, previous["plan"], current["plan"])
    a, x, left = _campaign(lock, lock_pin, previous, p["previous"]["pins"])
    b, y, right = _campaign(lock, lock_pin, current, p["current"]["pins"])
    rows = [_cross_pair(left[i], right[j]) for i in cross.SIDES for j in cross.SIDES]
    keys = ("archive_commitments_exact", "logical_member_commitments_exact", "selected_zip_metadata_commitments_exact",
            "selected_source_state_counts_exact", "both_selected_sources_positive", "build_environment_commitments_exact",
            "selected_toolchain_boundary_commitments_exact")
    counts = {key: sum(row[key] for row in rows) for key in keys}
    blockers = []
    if not x["selected_cross_runner_reproduction_observed"]:
        blockers.append("previous_within_run_reproduction_not_observed")
    if not y["selected_cross_runner_reproduction_observed"]:
        blockers.append("current_within_run_reproduction_not_observed")
    blockers.extend("cross_run:" + key + ":not_exact" for key in keys if counts[key] != len(rows))
    return gate.seal(REPORT, {"plan_sha256": plan_pin, "build_lock_sha256": lock_pin,
        "source_spec_sha256": p["source_spec_sha256"], "source_tree_sha256": p["source_tree_sha256"],
        "source_date_epoch": p["source_date_epoch"], "previous": p["previous"], "current": p["current"],
        "previous_within_run_reproduction_observed": x["selected_cross_runner_reproduction_observed"],
        "current_within_run_reproduction_observed": y["selected_cross_runner_reproduction_observed"],
        "cross_run_pair_count": len(rows), "exact_observation_counts": counts, "cross_run_pairs": rows,
        "history_blockers": blockers, "selected_distinct_run_reproduction_observed": not blockers,
        "private_custody_required": True, "independent_review_required": True, "closed_requirement_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS)})


def verify(report, pin, *inputs, authorized=False):
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=authorized)
    same(result, report, "pinned build history does not reproduce")
    return result


def read_campaign(directory):
    root = Path(directory).absolute()
    gate.require(root.is_dir() and not root.is_symlink(), "private campaign directory required")
    expected = {key + ".json" for key in NAMES}
    gate.require({path.name for path in root.iterdir()} == expected, "campaign directory roster differs")
    return {key: gate.read_json(root / (key + ".json")) for key in NAMES}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "verify"))
    parser.add_argument("--confirm-private-custody", action="store_true")
    parser.add_argument("--output", required=True)
    for name in ("lock", "lock-sha256", "previous", "current"):
        parser.add_argument("--" + name, required=True)
    for name in ("previous-pins", "current-pins", "plan", "plan-sha256", "report", "report-sha256"):
        parser.add_argument("--" + name)
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private campaign history authorization required")
        protected = (args.lock, args.previous, args.current, args.previous_pins, args.current_pins, args.plan, args.report)
        out = private._target(args.output, *[x for x in protected if x is not None])
        lock = gate.read_json(args.lock)
        previous, current = read_campaign(args.previous), read_campaign(args.current)
        if args.action == "freeze":
            gate.require(args.previous_pins and args.current_pins and all(x is None for x in
                         (args.plan, args.plan_sha256, args.report, args.report_sha256)),
                         "freeze requires only independently retained campaign pins")
            result = freeze(lock, args.lock_sha256, previous["plan"], gate.read_json(args.previous_pins),
                            current["plan"], gate.read_json(args.current_pins))
        else:
            gate.require(args.plan and args.plan_sha256 and args.previous_pins is None and args.current_pins is None,
                         "capture and verify require frozen history plan")
            values = (gate.read_json(args.plan), args.plan_sha256, lock, args.lock_sha256, previous, current)
            if args.action == "capture":
                gate.require(args.report is None and args.report_sha256 is None, "capture does not accept a report")
                result = capture(*values, authorized=True)
            else:
                gate.require(args.report and args.report_sha256, "retained history report and pin required")
                result = verify(gate.read_json(args.report), args.report_sha256, *values, authorized=True)
        gate.write_json(out, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("private pinned build history operation refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
