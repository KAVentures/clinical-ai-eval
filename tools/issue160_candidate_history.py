"""Bounded longitudinal review of exact combined candidate observations.

The caller supplies the observation order; it is not a provider chronology.
This composes the pinned continuity adapter, not a second source or CI
assessor. It never credits older success to a newer observation. Retain the
native plans, archives and replay commands separately.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from . import issue160_candidate_continuity as continuity
from . import issue160_combined_candidate_evidence as combined
from . import issue160_ci_evidence as ci
from . import issue160_integration_gate as gate

PLAN = "issue160-candidate-history-plan/1"
REPORT = "issue160-candidate-history/1"
EXTENSION = "issue160-candidate-history-extension/1"
MAX_OBSERVATIONS = 24
MAX_TRACKED_LABELS = 20000
MAX_TOTAL_INPUT_BYTES = 64 * 1024 * 1024
FLAGS = tuple(sorted(set(continuity.FLAGS) | {
    "provider_chronology_authenticated",
    "native_observations_independently_replayed",
    "live_branch_inventory_authenticated",
    "historical_blockers_independently_resolved",
    "historical_success_carried_forward",
}))
LIMITATIONS = (
    "Order is explicitly pinned by the reviewer, not inferred from provider timestamps.",
    "Observations describe supplied historical reports, not the current live repository.",
    "Native source and CI assessments must be separately replayed from their original inputs.",
    "Repeated snapshots and workflow attempts are not independent validation studies.",
    "No earlier success substitutes for the latest observation or independent review.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _scope(scope):
    gate.fields(scope, ("repository", "repository_id", "pr_number"))
    ci._repo(scope["repository"])
    ci._id(scope["repository_id"])
    ci._id(scope["pr_number"])
    return dict(scope)


def _same_scope(expected, identity):
    for name in ("repository_id", "pr_number"):
        same(expected[name], identity[name], "history observation scope differs")
    same(expected["repository"].casefold(), identity["repository"].casefold(),
         "history repository differs")


def _pin_roster(pins):
    gate.require(isinstance(pins, list) and 1 <= len(pins) <= MAX_OBSERVATIONS,
                 "bounded ordered observation roster required")
    result = [gate._digest(pin) for pin in pins]
    gate.require(len(set(result)) == len(result), "duplicate observation commitment")
    return result


def freeze(scope, pins):
    """Pin ordered exact summary commitments before inspecting Git or reports."""
    return gate.seal(PLAN, {"scope": _scope(scope), "observation_sha256": _pin_roster(pins)})


def check_plan(plan, pin):
    p = gate.open_envelope(plan, PLAN, pin)
    gate.fields(p, ("scope", "observation_sha256"))
    same(plan, freeze(p["scope"], p["observation_sha256"]), "history plan does not reproduce")
    return p


def preflight(plan, plan_pin, observations):
    p = check_plan(plan, plan_pin)
    gate.require(isinstance(observations, (list, tuple)) and
                 len(observations) == len(p["observation_sha256"]), "exact history input roster required")
    total = 0
    for report, pin in zip(observations, p["observation_sha256"]):
        total += len(gate.canonical(report))
        gate.require(total <= MAX_TOTAL_INPUT_BYTES, "history input budget exceeded")
        row = gate.open_envelope(report, combined.REPORT, pin)
        identity = ci._identity_fields(row["identity"])
        _same_scope(p["scope"], identity)
        gate.require(all(row[key] is False for key in combined.FLAGS),
                     "history input claims unestablished authority")
    return p


def _attempts(snapshots):
    """Check run identity even across interleaved reviewer-selected runs.

    Multiple retained snapshots of the same attempt are allowed. A lower
    attempt of a previously seen run must not appear later in the sequence.
    No ordering inference is made across different workflow run IDs.
    """
    runs = {}
    counts = {}
    for position, snapshot in enumerate(snapshots, 1):
        identity = snapshot["identity"]
        run, attempt = identity["run_id"], identity["run_attempt"]
        fixed = {key: identity[key] for key in
                 ("head_sha", "base_sha", "checkout_sha", "checkout_tree_sha")}
        if run in runs:
            previous = runs[run]
            same(previous["checkout_identity"], fixed, "workflow run checkout changed across history")
            gate.require(attempt >= previous["last_attempt"], "workflow attempt order reversed in history")
            previous["last_attempt"] = attempt
            previous["last_position"] = position
            previous["observation_count"] += 1
        else:
            runs[run] = {
                "run_id": run, "checkout_identity": fixed,
                "first_attempt": attempt, "last_attempt": attempt,
                "first_position": position, "last_position": position,
                "observation_count": 1,
            }
        key = (run, attempt)
        counts.setdefault(key, []).append(position)
    return {
        "runs": [runs[key] for key in sorted(runs)],
        "attempts": [{"run_id": key[0], "run_attempt": key[1],
                      "observation_positions": counts[key]} for key in sorted(counts)],
        "unique_run_count": len(runs),
        "unique_attempt_count": len(counts),
    }


def _label_history(values):
    """Track presence across the declared observations, never resolved status."""
    union = set()
    for labels in values:
        union.update(labels)
        gate.require(len(union) <= MAX_TRACKED_LABELS, "history label budget exceeded")
    result = []
    indexed = [set(row) for row in values]
    for label in sorted(union):
        positions = [pos for pos, items in enumerate(indexed, 1) if label in items]
        intervals = []
        for pos in positions:
            if intervals and intervals[-1]["last_position"] == pos - 1:
                intervals[-1]["last_position"] = pos
            else:
                intervals.append({"first_position": pos, "last_position": pos})
        result.append({
            "label": label,
            "first_observed_position": positions[0],
            "last_observed_position": positions[-1],
            "observation_count": len(positions),
            "currently_observed": positions[-1] == len(values),
            "observed_intervals": intervals,
            "reappearance_count": len(intervals) - 1,
            "independently_resolved": False,
        })
    return result


def _state_series(snapshots, field):
    keys = sorted(snapshots[0][field])
    for s in snapshots:
        same(sorted(s[field]), keys, "history state roster differs")
    result = []
    for key in keys:
        changes = []
        previous = None
        for position, snapshot in enumerate(snapshots, 1):
            value = snapshot[field][key]
            if position == 1 or gate.canonical(value) != gate.canonical(previous):
                changes.append({"position": position, "value": value})
            previous = value
        result.append({"name": key, "changes": changes, "latest_value": previous})
    return result


def _transition(report, position):
    p = report["payload"]
    return {
        "from_position": position - 1,
        "to_position": position,
        "continuity_sha256": report["sha256"],
        "previous_report_sha256": p["previous"]["report_sha256"],
        "current_report_sha256": p["current"]["report_sha256"],
        "head_relation": p["head_relation"],
        "base_relation": p["base_relation"],
        "same_workflow_attempt": p["same_workflow_attempt"],
        "same_checkout_commit": p["same_checkout_commit"],
        "same_checkout_tree": p["same_checkout_tree"],
        "same_core_release": p["same_core_release"],
        "same_signing_release": p["same_signing_release"],
        "blocker_delta": p["blocker_delta"],
        "dependency_review_delta": p["dependency_review_delta"],
        "missing_source_anchor_delta": p["missing_source_anchor_delta"],
        "unanchored_requirement_delta": p["unanchored_requirement_delta"],
        "changed_jobs": [row["name"] for row in p["job_changes"] if row["changed"]],
        "changed_citation_steps": [row["name"] for row in p["citation_step_changes"] if row["changed"]],
        "changed_payload_steps": [row["name"] for row in p["payload_step_changes"] if row["changed"]],
        "changed_archive_reports": [row["name"] for row in p["archive_report_changes"] if row["changed"]],
        "current_observation_complete": p["current_observation_complete"],
    }


def _row(snapshot, position):
    i = snapshot["identity"]
    return {
        "position": position,
        "report_sha256": snapshot["report_sha256"],
        "plan_sha256": snapshot["plan_sha256"],
        "identity": i,
        "core_release_id": snapshot["core_release_id"],
        "signing_release_id": snapshot["signing_release_id"],
        "source_report_sha256": snapshot["source"]["report_sha256"],
        "workflow": snapshot["workflow"],
        "archive_report_pins": snapshot["archive_report_pins"],
        "blocker_count": len(snapshot["blockers"]),
        "missing_source_anchor_count": len(snapshot["source"]["missing_anchors"]),
        "unanchored_requirement_count": len(snapshot["source"]["unanchored_requirements"]),
        "dependency_review_count": len(snapshot["source"]["dependencies_requiring_review"]),
        "observed_complete": snapshot["observed_complete"],
    }


def capture(repository, plan, plan_pin, observations):
    p = preflight(plan, plan_pin, observations)
    pins = p["observation_sha256"]
    snapshots = []
    transitions = []
    if len(pins) == 1:
        snapshots.append(continuity._snapshot(repository, observations[0], pins[0]))
    else:
        for index in range(1, len(pins)):
            value = continuity.compare(repository, observations[index - 1], pins[index - 1],
                                       observations[index], pins[index])
            row = value["payload"]
            if not snapshots:
                snapshots.append(row["previous"])
            else:
                same(snapshots[-1], row["previous"], "adjacent continuity snapshot differs")
            snapshots.append(row["current"])
            transitions.append(_transition(value, index + 1))
    attempts = _attempts(snapshots)
    rows = [_row(s, n) for n, s in enumerate(snapshots, 1)]
    latest = snapshots[-1]
    result = gate.seal(REPORT, {
        "plan_sha256": plan_pin,
        "scope": p["scope"],
        "observation_sha256": pins,
        "observation_count": len(rows),
        "observations": rows,
        "transitions": transitions,
        "workflow_attempt_inventory": attempts,
        "blocker_history": _label_history([s["blockers"] for s in snapshots]),
        "missing_anchor_history": _label_history([s["source"]["missing_anchors"] for s in snapshots]),
        "unanchored_requirement_history": _label_history([s["source"]["unanchored_requirements"] for s in snapshots]),
        "dependency_review_history": _label_history([s["source"]["dependencies_requiring_review"] for s in snapshots]),
        "job_history": _state_series(snapshots, "jobs"),
        "citation_step_history": _state_series(snapshots, "citation_steps"),
        "payload_step_history": _state_series(snapshots, "payload_steps"),
        "archive_report_history": _state_series(snapshots, "archive_report_pins"),
        "latest": latest,
        "latest_observation_complete": latest["observed_complete"],
        "independent_review_required": True,
        "closed_requirement_count": 0,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) < gate.MAX_DOC_BYTES, "history report exceeds limit")
    return result


def verify(report, report_pin, repository, plan, plan_pin, observations):
    gate.open_envelope(report, REPORT, report_pin)
    result = capture(repository, plan, plan_pin, observations)
    same(result, report, "history report does not reproduce")
    return result


def extend(repository, prior, prior_pin, prior_plan, prior_plan_pin,
           current_plan, current_plan_pin, observations):
    """Verify the complete historical prefix, then replay an appended roster.

    An extension cannot silently delete, reorder, or replace an earlier
    report. Use a distinct plan for corrections and retain both histories.
    """
    old = check_plan(prior_plan, prior_plan_pin)
    new = check_plan(current_plan, current_plan_pin)
    same(old["scope"], new["scope"], "history extension scope differs")
    n = len(old["observation_sha256"])
    gate.require(len(new["observation_sha256"]) > n, "history extension must append observations")
    same(old["observation_sha256"], new["observation_sha256"][:n], "history extension changes retained prefix")
    preflight(current_plan, current_plan_pin, observations)
    verify(prior, prior_pin, repository, prior_plan, prior_plan_pin, observations[:n])
    current = capture(repository, current_plan, current_plan_pin, observations)
    result = gate.seal(EXTENSION, {
        "prior_plan_sha256": prior_plan_pin,
        "prior_history_sha256": prior_pin,
        "current_plan_sha256": current_plan_pin,
        "current_history_sha256": current["sha256"],
        "preserved_prefix_count": n,
        "appended_count": len(observations) - n,
        "current_history": current,
        "latest_observation_complete": current["payload"]["latest_observation_complete"],
        "independent_review_required": True,
        "closed_requirement_count": 0,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) < gate.MAX_DOC_BYTES, "history extension exceeds limit")
    return result


def verify_extension(receipt, pin, *inputs):
    gate.open_envelope(receipt, EXTENSION, pin)
    result = extend(*inputs)
    same(result, receipt, "history extension does not reproduce")
    return result


def read_observations(directory, plan, plan_pin):
    """Read an exact numbered private input roster, not arbitrary supplied paths."""
    p = check_plan(plan, plan_pin)
    root = Path(directory)
    gate.require(root.is_dir() and not root.is_symlink(), "private observation directory required")
    expected = ["observation-%03d.json" % i for i in range(1, len(p["observation_sha256"]) + 1)]
    actual = set()
    for entry in root.iterdir():
        gate.require(entry.name in expected and entry.name not in actual,
                     "unexpected observation directory member")
        actual.add(entry.name)
    same(sorted(actual), sorted(expected), "observation directory is incomplete")
    result = []
    total = 0
    for name in expected:
        value = gate.read_json(root / name)
        total += len(gate.canonical(value))
        gate.require(total <= MAX_TOTAL_INPUT_BYTES, "history input budget exceeded")
        result.append(value)
    preflight(plan, plan_pin, result)
    return result


def _output(path, repository=None, directory=None):
    target = Path(path)
    gate.require(not target.exists() and not target.is_symlink() and target.parent.is_dir(),
                 "new history output file required")
    resolved = target.resolve()
    for root in (repository, directory):
        if root is not None:
            base = Path(root).resolve(strict=True)
            gate.require(resolved != base and base not in resolved.parents,
                         "history output must be outside reviewed inputs")
    return target


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="action", required=True)
    init = commands.add_parser("freeze")
    for key in ("scope", "pins", "output"):
        init.add_argument("--" + key, required=True)
    for action in ("capture", "verify", "extend", "verify-extension"):
        cmd = commands.add_parser(action)
        for key in ("repository", "plan", "plan-sha256", "observations", "output"):
            cmd.add_argument("--" + key, required=True)
        if action in ("extend", "verify-extension"):
            for key in ("prior", "prior-sha256", "prior-plan", "prior-plan-sha256"):
                cmd.add_argument("--" + key, required=True)
        if action in ("verify", "verify-extension"):
            for key in ("report", "report-sha256"):
                cmd.add_argument("--" + key, required=True)
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        if a.action == "freeze":
            result = freeze(gate.read_json(a.scope), gate.read_json(a.pins))
            output = _output(a.output)
        else:
            output = _output(a.output, a.repository, a.observations)
            plan = gate.read_json(a.plan)
            observations = read_observations(a.observations, plan, a.plan_sha256)
            inputs = (a.repository, plan, a.plan_sha256, observations)
            if a.action == "capture":
                result = capture(*inputs)
            elif a.action == "verify":
                result = verify(gate.read_json(a.report), a.report_sha256, *inputs)
            else:
                extended = (a.repository, gate.read_json(a.prior), a.prior_sha256,
                            gate.read_json(a.prior_plan), a.prior_plan_sha256,
                            plan, a.plan_sha256, observations)
                result = (extend(*extended) if a.action == "extend" else
                          verify_extension(gate.read_json(a.report), a.report_sha256, *extended))
        gate.write_json(output, result)
        print(result["sha256"])
        if a.action == "freeze":
            return 0
        return 0 if result["payload"]["latest_observation_complete"] else 3
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Candidate history unavailable or inconsistent; no release conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
