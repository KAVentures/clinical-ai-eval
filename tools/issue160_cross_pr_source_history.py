"""Longitudinal source observations across distinct frozen integration PRs.

This module composes independently pinned pairwise native handoffs. It
does not authenticate chronology or infer review equivalence across PRs.
In particular, an omitted dependency remains visible even if it is never
listed again. Every new candidate has its own exact acceptance obligations.
"""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import sys

from . import issue160_cross_pr_source_handoff as handoff
from . import issue160_dependency_branch_audit as audit
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle

PLAN = "issue160-cross-pr-source-history-plan/1"
REPORT = "issue160-cross-pr-source-history/1"
EXTENSION = "issue160-cross-pr-source-history-extension/1"
MAX_OBSERVATIONS = 12
MAX_TOTAL_INPUT_BYTES = 192 * 1024 * 1024
MAX_DEPENDENCIES = (audit.MAX_BRANCHES + 1) * MAX_OBSERVATIONS
MAX_PLAN_BYTES = 128 * 1024
ROLES = ("candidate", "dependency", "not_listed")
RELATIONS = ("identical", "forward", "rewound", "diverged")
FLAGS = tuple(sorted(set(handoff.FLAGS) | {
    "chronology_authenticated", "historical_dependency_resolved",
    "historical_candidate_approved", "historical_review_carried_forward",
    "all_current_dependencies_reviewed", "historical_evidence_removed",
}))
LIMITATIONS = (
    "Candidate order is operator-pinned, not authenticated provider chronology.",
    "Each adjacent pair is a distinct PR source handoff independently replayed from native Git objects.",
    "A candidate may be a dependency in another observation; roles and review identities remain distinct.",
    "An omitted dependency or a now-matching exact entry is not independently resolved.",
    "A count of observed transitions is not an independent clinical sample or proof of behavior.",
    "A prefix extension requires exact prior plan and history replay; no historical approval transfers.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _identity(row, fmt):
    gate.fields(row, ("pr_number", "roster_sha256", "main_commit", "candidate_commit"))
    return {"pr_number": audit._number(row["pr_number"]),
            "roster_sha256": gate._digest(row["roster_sha256"]),
            "main_commit": gate._oid(row["main_commit"], fmt),
            "candidate_commit": gate._oid(row["candidate_commit"], fmt)}


def _plan_payload(fmt, identities, pair_pins):
    gate.require(fmt in ("sha1", "sha256"), "unsupported Git object format")
    gate.require(isinstance(identities, list) and 2 <= len(identities) <= MAX_OBSERVATIONS,
                 "bounded ordered candidate roster required")
    rows = [_identity(row, fmt) for row in identities]
    numbers = [row["pr_number"] for row in rows]
    gate.require(len(set(numbers)) == len(rows),
                 "distinct candidate PRs required; use same-PR transition for repeated identity")
    pins = [row["roster_sha256"] for row in rows]
    gate.require(len(set(pins)) == len(rows), "duplicate roster commitment")
    gate.require(isinstance(pair_pins, list) and len(pair_pins) == len(rows) - 1,
                 "one handoff pin required for each adjacent pair")
    normalized_pins = [gate._digest(pin) for pin in pair_pins]
    gate.require(len(set(normalized_pins)) == len(normalized_pins), "duplicate pair commitment")
    return {"repository": audit.REPOSITORY, "issue": 160, "object_format": fmt,
            "observations": rows, "adjacent_handoff_sha256": normalized_pins,
            "chronology_authenticated": False}


def freeze(fmt, identities, pair_pins):
    plan = gate.seal(PLAN, _plan_payload(fmt, identities, pair_pins))
    gate.require(len(gate.canonical(plan)) <= MAX_PLAN_BYTES, "history plan exceeds limit")
    return plan


def check_plan(value, pin):
    p = gate.open_envelope(value, PLAN, pin)
    gate.fields(p, ("repository", "issue", "object_format", "observations",
                    "adjacent_handoff_sha256", "chronology_authenticated"))
    same(value, freeze(p["object_format"], p["observations"], p["adjacent_handoff_sha256"]),
         "history plan does not reproduce")
    return p


def _roster_identity(roster, pin):
    return {"pr_number": roster["candidate_pr"], "roster_sha256": pin,
            "main_commit": roster["main_commit"], "candidate_commit": roster["candidate_commit"]}


def _preflight(plan, plan_pin, rosters, pairs):
    p = check_plan(plan, plan_pin)
    gate.require(isinstance(rosters, (list, tuple)) and len(rosters) == len(p["observations"]),
                 "exact ordered roster inputs required")
    gate.require(isinstance(pairs, (list, tuple)) and len(pairs) == len(p["adjacent_handoff_sha256"]),
                 "exact adjacent handoff inputs required")
    # Account for the full input bytes before any native Git reads.
    total = sum(len(gate.canonical(value)) for value in (*rosters, *pairs))
    gate.require(total <= MAX_TOTAL_INPUT_BYTES, "history aggregate input budget exceeded")
    frozen = []
    for value, row in zip(rosters, p["observations"]):
        normalized = handoff._pinned(value, row["roster_sha256"])
        same(normalized["object_format"], p["object_format"], "history object format differs")
        same(_roster_identity(normalized, row["roster_sha256"]), row, "history roster identity differs")
        frozen.append(normalized)
    for index, (value, pin) in enumerate(zip(pairs, p["adjacent_handoff_sha256"])):
        payload = gate.open_envelope(value, handoff.SCHEMA, pin)
        gate.require(isinstance(payload, dict) and "previous" in payload and "current" in payload,
                     "invalid adjacent handoff header")
        for key, row in (("previous", p["observations"][index]), ("current", p["observations"][index + 1])):
            expected = {"pr": row["pr_number"], "roster_sha256": row["roster_sha256"],
                        "main_commit": row["main_commit"], "candidate_commit": row["candidate_commit"]}
            gate.fields(payload[key], (*expected, "audit_sha256", "candidate_tree_sha256"))
            gate._digest(payload[key]["audit_sha256"])
            gate._digest(payload[key]["candidate_tree_sha256"])
            same({field: payload[key][field] for field in expected}, expected,
                 "adjacent handoff does not join the declared observations")
    return p, frozen


def _observation(row, value, position):
    p = value["payload"]
    same(row["roster_sha256"], p["roster_sha256"], "native observation roster pin differs")
    same(row["pr_number"], p["candidate_pr"], "native observation candidate differs")
    same(row["candidate_commit"], p["candidate_commit"], "native observation commit differs")
    same(row["main_commit"], p["main_commit"], "native observation main differs")
    return {
        "position": position, **row,
        "audit_sha256": value["sha256"],
        "main_tree_sha256": p["main_tree_sha256"],
        "candidate_tree_sha256": p["candidate_tree_sha256"],
        "dependency_count": p["branch_count"],
        "source_reference_count": p["source_reference_count"],
        "dependencies_all_nonempty_paths_match": p["branches_with_all_proposed_paths_matching_candidate"],
        "dependencies_empty_proposal": p["branches_with_empty_proposal"],
        "independent_review_required": True, "ci_transferred": False,
    }


def _snapshot_dependency(n, observation, audit_payload):
    if n == observation["pr_number"]:
        return {"role": "candidate", "dependency": None}
    branch = next((row for row in audit_payload["branches"] if row["number"] == n), None)
    if branch is None:
        return {"role": "not_listed", "dependency": None}
    return {"role": "dependency", "dependency": {
        "head_commit": branch["head_commit"], "fork_commit": branch["fork_commit"],
        "declared_base_commit": branch["base_commit"],
        "proposal_path_count": branch["changed_path_count"],
        "candidate_counts": branch["candidate_counts"],
        "empty_proposal": branch["empty_proposal"],
        "all_nonempty_paths_match_candidate": branch["all_proposed_paths_match_candidate"],
        "head_is_ancestor_of_candidate": branch["head_is_ancestor_of_candidate"],
    }}


def _transition(row, previous, current, index):
    p = row["payload"]
    same(previous["audit_sha256"], p["previous"]["audit_sha256"], "previous pair audit differs")
    same(current["audit_sha256"], p["current"]["audit_sha256"], "current pair audit differs")
    gate.require(p["candidate_relation"] in RELATIONS and p["main_relation"] in RELATIONS,
                 "unknown native history relation")
    previous_matches_lost = sum(x["previous_proposal"]["lost_exact_matches"]
                                for x in p["dependencies"] if x["previous_proposal"] is not None)
    previous_matches_gained = sum(x["previous_proposal"]["gained_exact_matches"]
                                  for x in p["dependencies"] if x["previous_proposal"] is not None)
    current_matches_lost = sum(x["current_proposal"]["lost_exact_matches"]
                               for x in p["dependencies"] if x["current_proposal"] is not None)
    current_matches_gained = sum(x["current_proposal"]["gained_exact_matches"]
                                 for x in p["dependencies"] if x["current_proposal"] is not None)
    return {
        "from_position": index, "to_position": index + 1,
        "previous_pr": previous["pr_number"], "current_pr": current["pr_number"],
        "handoff_sha256": row["sha256"], "candidate_relation": p["candidate_relation"],
        "main_relation": p["main_relation"], "candidate_changed_path_count": p["candidate_delta"]["changed_path_count"],
        "candidate_delta_counts": p["candidate_delta"]["counts"],
        "roster_counts": p["roster_counts"],
        "previous_proposal_path_matches_lost": previous_matches_lost,
        "previous_proposal_path_matches_gained": previous_matches_gained,
        "current_proposal_path_matches_lost": current_matches_lost,
        "current_proposal_path_matches_gained": current_matches_gained,
        "previous_candidate_listed_as_current_dependency": p["previous_candidate_listed_as_current_dependency"],
        "current_candidate_listed_as_previous_dependency": p["current_candidate_listed_as_previous_dependency"],
        "independent_review_required": True,
    }


def _ledger_row(n, observations, snapshots):
    rows = []
    for obs, snap in zip(observations, snapshots):
        dep = snap.get(n)
        if obs["pr_number"] == n:
            role = "candidate"
            gate.require(dep is None, "candidate also listed as dependency in same snapshot")
        elif dep is None:
            role = "not_listed"
        else:
            role = "dependency"
        rows.append({"position": obs["position"], "candidate_pr": obs["pr_number"],
                     "role": role, "dependency": dep})
    role_counts = Counter(row["role"] for row in rows)
    first = next(i for i, row in enumerate(rows) if row["role"] != "not_listed")
    last = max(i for i, row in enumerate(rows) if row["role"] != "not_listed")
    dependency_positions = [row["position"] for row in rows if row["role"] == "dependency"]
    absent_after_dependency = bool(dependency_positions) and any(
        row["role"] == "not_listed" and row["position"] > dependency_positions[0] for row in rows)
    # A gap followed by dependency reappearance is an observation, never
    # a conclusion that review obligations were suspended during the gap.
    reappeared = False
    seen_dependency = False
    absent = False
    for row in rows:
        role = row["role"]
        if role == "dependency":
            reappeared = reappeared or (seen_dependency and absent)
            seen_dependency = True
            absent = False
        elif role == "not_listed" and seen_dependency:
            absent = True
    transitions = Counter((a["role"], b["role"]) for a, b in zip(rows, rows[1:]))
    return {
        "pr_number": n, "first_observed_position": first, "last_observed_position": last,
        "role_counts": {role: role_counts[role] for role in ROLES},
        "role_transitions": [{"previous": a, "current": b, "count": transitions[(a, b)]}
                             for a in ROLES for b in ROLES],
        "dependency_omitted_after_observation": absent_after_dependency,
        "dependency_reappeared_after_omission": reappeared,
        "latest_role": rows[-1]["role"], "observations": rows,
        "independent_review_required": True, "historical_obligation_resolved": False,
    }


def _dependency_snapshot(value):
    p = value["payload"]
    out = {}
    for branch in p["branches"]:
        n = branch["number"]
        gate.require(n not in out, "duplicate native dependency")
        out[n] = _snapshot_dependency(n, {"pr_number": p["candidate_pr"]}, p)["dependency"]
    return out


def capture(repository, plan, plan_pin, rosters, pairs, *, authorized=False):
    gate.require(authorized is True, "explicit private history custody authorization required")
    p, frozen = _preflight(plan, plan_pin, rosters, pairs)
    observations, snapshots, transitions = [], [], []
    for index, (value, pin) in enumerate(zip(pairs, p["adjacent_handoff_sha256"])):
        before, after = p["observations"][index:index + 2]
        native, a, b = handoff._capture_components(
            repository, frozen[index], before["roster_sha256"], frozen[index + 1],
            after["roster_sha256"], authorized=True)
        same(value, native, "historical adjacent handoff does not reproduce")
        old, new = _observation(before, a, index), _observation(after, b, index + 1)
        if observations:
            same(observations[-1], old, "overlapping native observation differs")
        else:
            observations.append(old)
            snapshots.append(_dependency_snapshot(a))
        observations.append(new)
        snapshots.append(_dependency_snapshot(b))
        same(pin, native["sha256"], "adjacent native pin differs")
        transitions.append(_transition(native, old, new, index))
    numbers = sorted(set(row["pr_number"] for row in observations) |
                     {n for snap in snapshots for n in snap})
    gate.require(len(numbers) <= MAX_DEPENDENCIES, "history dependency ledger budget exceeded")
    ledger = [_ledger_row(n, observations, snapshots) for n in numbers]
    for index, obs in enumerate(observations):
        dependency_count = sum(row["observations"][index]["role"] == "dependency" for row in ledger)
        candidate_count = sum(row["observations"][index]["role"] == "candidate" for row in ledger)
        same(dependency_count, obs["dependency_count"], "history dependency denominator differs")
        same(candidate_count, 1, "history candidate denominator differs")
    result = gate.seal(REPORT, {
        "plan_sha256": plan_pin, "repository": p["repository"], "issue": p["issue"],
        "object_format": p["object_format"],
        "observation_count": len(observations), "transition_count": len(transitions),
        "distinct_pr_count": len(ledger), "observations": observations, "transitions": transitions,
        "pr_ledger": ledger,
        "dependencies_omitted_after_observation": sum(x["dependency_omitted_after_observation"] for x in ledger),
        "dependencies_reappeared_after_omission": sum(x["dependency_reappeared_after_omission"] for x in ledger),
        "latest_candidate_pr": observations[-1]["pr_number"],
        "closed_dependency_count": 0, "closed_requirement_count": 0,
        "private_custody_required": True, "independent_review_required": True,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "history report exceeds limit")
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private history custody authorization required")
    gate.open_envelope(report, REPORT, pin)
    expected = capture(*inputs, authorized=True)
    same(report, expected, "cross-PR source history does not reproduce")
    return expected


def extend(prior, prior_pin, prior_plan, prior_plan_pin, current_plan, current_plan_pin,
           repository, rosters, pairs, *, authorized=False):
    gate.require(authorized is True, "explicit private history custody authorization required")
    old, new = check_plan(prior_plan, prior_plan_pin), check_plan(current_plan, current_plan_pin)
    count = len(old["observations"])
    gate.require(len(new["observations"]) > count, "extension must append observations")
    same(old["object_format"], new["object_format"], "history format differs")
    same(old["observations"], new["observations"][:count], "historical observation prefix differs")
    same(old["adjacent_handoff_sha256"], new["adjacent_handoff_sha256"][:count-1],
         "historical pair prefix differs")
    _preflight(current_plan, current_plan_pin, rosters, pairs)
    verify(prior, prior_pin, repository, prior_plan, prior_plan_pin, rosters[:count],
           pairs[:count-1], authorized=True)
    report = capture(repository, current_plan, current_plan_pin, rosters, pairs, authorized=True)
    result = gate.seal(EXTENSION, {
        "previous_plan_sha256": prior_plan_pin, "current_plan_sha256": current_plan_pin,
        "previous_history_sha256": prior_pin, "current_history_sha256": report["sha256"],
        "previous_observation_count": count, "current_observation_count": len(new["observations"]),
        "appended_observation_count": len(new["observations"])-count,
        "exact_prefix_reproduced": True, "private_custody_required": True,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    return result, report


def verify_extension(receipt, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private history custody authorization required")
    gate.open_envelope(receipt, EXTENSION, pin)
    expected, report = extend(*inputs, authorized=True)
    same(receipt, expected, "cross-PR history extension does not reproduce")
    return expected, report


def _read_inputs(directory, plan, pin):
    p = check_plan(plan, pin)
    root = Path(directory)
    gate.require(root.is_dir() and not root.is_symlink(), "private input directory required")
    roster_names = ["roster-%02d.json" % i for i in range(len(p["observations"]))]
    pair_names = ["handoff-%02d.json" % i for i in range(len(p["adjacent_handoff_sha256"]))]
    names = roster_names + pair_names
    same(sorted(x.name for x in root.iterdir()), sorted(names), "history input directory roster differs")
    values = {}
    remaining = MAX_TOTAL_INPUT_BYTES
    for name in names:
        raw = bundle._read_regular(root / name, min(remaining, gate.MAX_DOC_BYTES))
        remaining -= len(raw)
        gate.require(remaining >= 0, "history input bytes exceed budget")
        values[name] = bundle._json(raw)
    return [values[name] for name in roster_names], [values[name] for name in pair_names]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capture", "verify"))
    parser.add_argument("--repository", required=True)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--plan-sha256", required=True)
    parser.add_argument("--input-directory", required=True)
    parser.add_argument("--report")
    parser.add_argument("--report-sha256")
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private history custody authorization required")
        output = handoff._output(args.output, args.repository)
        output_parent = output.parent.resolve(strict=True)
        input_root = Path(args.input_directory).resolve(strict=True)
        gate.require(input_root != output_parent and input_root not in output_parent.parents,
                     "output must be outside retained input directory")
        plan = gate.read_json(args.plan)
        rosters, pairs = _read_inputs(args.input_directory, plan, args.plan_sha256)
        inputs = (args.repository, plan, args.plan_sha256, rosters, pairs)
        if args.action == "capture":
            gate.require(args.report is None and args.report_sha256 is None, "capture does not accept report")
            value = capture(*inputs, authorized=True)
        else:
            gate.require(args.report and args.report_sha256, "verify requires independently pinned report")
            value = verify(gate.read_json(args.report), args.report_sha256, *inputs, authorized=True)
        gate.write_json(output, value)
        print(value["sha256"])
        return 0
    except (OSError, gate.GateError):
        print("cross-PR source history refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
