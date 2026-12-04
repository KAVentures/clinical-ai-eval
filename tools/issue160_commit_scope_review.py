"""Exact, commit-by-commit supplemental source custody for issue 160.

This extends the existing boundary audit. It neither runs candidate code
nor transfers CI or clinical evidence to any later commit.
"""
from __future__ import annotations

import argparse
from collections import Counter
import sys

from . import issue160_additive_supplement_review as boundary
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as private

REPORT = "issue160-commit-scope-review/1"
MAX_COMMITS = 512
MAX_CHANGE_EVENTS = 20000
MAX_REPORT_BYTES = 16 * 1024 * 1024
LIMITATIONS = (
    "Only exact, complete, linear native commit history is supported.",
    "Every selected commit tree is compared with its single parent tree.",
    "Uncommitted work, unreachable objects and execution effects are not observed.",
    "A source path class is not a semantic or security approval.",
    "Earlier CI results remain bound to the earlier tested checkout.",
    "No review, clinical qualification, release or merge authority is inferred.",
)
STATES = (
    "original_entry_changed",
    "outside_declared_scope",
    "nonordinary_entry",
    "supplement_removed",
    "supplement_reintroduced",
    "supplement_added",
    "supplement_revised",
)


def _same(actual, expected, message):
    gate.require(gate.canonical(actual) == gate.canonical(expected), message)


def linear_history(reader, base, head, *, remaining=MAX_COMMITS):
    """Enumerate all reachable new commits and reject a non-linear range.

    A bounded rev-list includes every reachable commit not in the base
    history. Requiring each row to have exactly the preceding parent
    rules out hidden side histories and first-parent-only shortcuts.
    """
    base, head = reader.commit(base), reader.commit(head)
    gate.require(type(remaining) is int and 0 < remaining <= MAX_COMMITS,
                 "invalid remaining commit budget")
    gate.require(base != head and reader.ancestor(base, head),
                 "nonempty forward commit range required")
    raw = reader._run("rev-list", "--reverse", "--topo-order", "--parents",
                      "--max-count=" + str(remaining + 1), base + ".." + head)
    try:
        lines = raw.decode("ascii").splitlines()
    except UnicodeError as exc:
        raise gate.GateError("invalid native commit roster encoding") from exc
    gate.require(0 < len(lines) <= remaining, "commit history budget exceeded")
    previous, seen, result = base, {base}, []
    for line in lines:
        items = line.split()
        gate.require(len(items) == 2, "nonlinear supplemental history unsupported")
        child, parent = (gate._oid(item, reader.object_format) for item in items)
        gate.require(parent == previous and child not in seen,
                     "noncontiguous native commit history")
        result.append((parent, child))
        seen.add(child)
        previous = child
    gate.require(previous == head, "commit roster does not reach pinned head")
    return result


def _ordinary(entry):
    return entry is not None and entry["mode"] == "100644" and entry["type"] == "blob"


def classify(row, original, introduced):
    path = row["path"]
    if path in original:
        return "original_entry_changed"
    if row["category"] == boundary.CATEGORIES[-1]:
        return "outside_declared_scope"
    before, after = row["before_entry"], row["after_entry"]
    if (before is not None and not _ordinary(before)) or (
            after is not None and not _ordinary(after)):
        return "nonordinary_entry"
    if after is None:
        return "supplement_removed"
    if before is None:
        return "supplement_reintroduced" if path in introduced else "supplement_added"
    return "supplement_revised"


def _event_summary(events):
    counts = Counter(event["classification"] for event in events)
    return {key: counts[key] for key in STATES}


def _summarize_paths(events, original, final):
    # The boundary-level audit cannot detect events that net to zero within
    # a boundary. Preserve the full event denominator, even if a path has
    # its original value again or was introduced and then deleted.
    by_path = {}
    for event in events:
        by_path.setdefault(event["path"], []).append(event)
    result = []
    for path in sorted(by_path):
        selected = by_path[path]
        states = _event_summary(selected)
        result.append({
            "path": path,
            "original_entry": original.get(path),
            "final_entry": final.get(path),
            "event_count": len(selected),
            "classification_counts": states,
            "first_commit": selected[0]["commit_sha"],
            "last_commit": selected[-1]["commit_sha"],
            "net_unchanged": original.get(path) == final.get(path),
            "event_roster_sha256": gate.digest(selected),
        })
    return result


def _boundary_hidden_paths(events, start, end):
    return sorted({event["path"] for event in events
                   if start.get(event["path"]) == end.get(event["path"])})


def capture(baseline_repository, supplement_repository, plan, plan_pin, *,
            authorized=False):
    gate.require(authorized is True, "explicit private commit scope review required")
    p = boundary.check_plan(plan, plan_pin)
    spec = p["spec"]
    # Reuse the canonical boundary reviewer rather than constructing a
    # second version of baseline checkout identity or tree scope semantics.
    boundary_report = boundary.capture(
        baseline_repository, supplement_repository, plan, plan_pin, authorized=True)
    b = boundary_report["payload"]
    original = gate.Git(baseline_repository).tree(spec["baseline"]["checkout_sha"])
    reader = gate.Git(supplement_repository)
    current = reader.tree(spec["baseline"]["head_sha"])
    introduced = set()
    events = []
    commit_rows = []
    ranges = []
    seen_commits = set()
    for supplement in spec["supplements"]:
        selected = linear_history(reader, supplement["base_sha"], supplement["head_sha"],
                                  remaining=MAX_COMMITS - len(commit_rows))
        start = current
        offset = len(events)
        for parent, child in selected:
            gate.require(child not in seen_commits, "duplicate supplemental commit")
            seen_commits.add(child)
            after = reader.tree(child)
            rows = boundary._change_rows(current, after)
            local = []
            for row in rows:
                state = classify(row, original, introduced)
                event = {
                    "pr_number": supplement["pr_number"],
                    "parent_sha": parent,
                    "commit_sha": child,
                    **row,
                    "classification": state,
                }
                if state in ("supplement_added", "supplement_reintroduced"):
                    introduced.add(row["path"])
                local.append(event)
                events.append(event)
                gate.require(len(events) <= MAX_CHANGE_EVENTS, "change event budget exceeded")
            commit_rows.append({
                "pr_number": supplement["pr_number"],
                "parent_sha": parent,
                "commit_sha": child,
                "before_tree_sha256": gate._tree_digest(current),
                "after_tree_sha256": gate._tree_digest(after),
                "change_event_count": len(local),
                "classification_counts": _event_summary(local),
                "change_events_sha256": gate.digest(local),
            })
            current = after
        range_events = events[offset:]
        hidden = _boundary_hidden_paths(range_events, start, current)
        ranges.append({
            **supplement,
            "commit_count": len(selected),
            "change_event_count": len(range_events),
            "classification_counts": _event_summary(range_events),
            "event_roster_sha256": gate.digest(range_events),
            "paths_changed_but_net_unchanged_at_boundary": hidden,
            "paths_changed_but_net_unchanged_count": len(hidden),
        })
    paths = _summarize_paths(events, original, current)
    counts = _event_summary(events)
    blockers = list(b["baseline_preservation_blockers"])
    blockers.extend("commit_scope:" + state for state in STATES[:-2] if counts[state])
    hidden_count = sum(row["paths_changed_but_net_unchanged_count"] for row in ranges)
    if hidden_count:
        blockers.append("changes_hidden_by_pr_boundary_comparison")
    payload = {
        "plan_sha256": plan_pin,
        "boundary_report_sha256": boundary_report["sha256"],
        "baseline_checkout_sha": spec["baseline"]["checkout_sha"],
        "baseline_tree_sha256": gate._tree_digest(original),
        "final_head_sha": spec["supplements"][-1]["head_sha"],
        "final_tree_sha256": gate._tree_digest(current),
        "baseline_path_count": len(original),
        "final_path_count": len(current),
        "commit_count": len(commit_rows),
        "change_event_count": len(events),
        "changed_path_count": len(paths),
        "classification_counts": counts,
        "commit_roster_sha256": gate.digest(commit_rows),
        "event_roster_sha256": gate.digest(events),
        "path_roster_sha256": gate.digest(paths),
        "commit_observations": commit_rows,
        "supplement_observations": ranges,
        "path_observations": paths,
        "change_events": events,
        "boundary_hidden_path_occurrence_count": hidden_count,
        "net_unchanged_path_count": sum(row["net_unchanged"] for row in paths),
        "baseline_preservation_blockers": blockers,
        "original_preserved_at_every_selected_commit": (
            b["baseline_head_tree_matches_tested_checkout"] and not counts["original_entry_changed"]),
        "all_commit_events_within_declared_scope": not blockers,
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        **dict.fromkeys(boundary.FLAGS, False),
        "limitations": list(LIMITATIONS),
    }
    value = gate.seal(REPORT, payload)
    gate.require(len(gate.canonical(value)) <= MAX_REPORT_BYTES, "commit review report exceeds budget")
    return value


def verify(report, pin, *inputs, authorized=False):
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=authorized)
    _same(report, result, "native commit review does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capture", "verify"))
    parser.add_argument("--confirm-private-custody", action="store_true")
    for option in ("baseline-repository", "supplement-repository", "plan",
                   "plan-sha256", "output"):
        parser.add_argument("--" + option, required=True)
    parser.add_argument("--report")
    parser.add_argument("--report-sha256")
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private commit review required")
        out = private._target(args.output, *[x for x in (
            args.baseline_repository, args.supplement_repository, args.plan, args.report
        ) if x is not None])
        inputs = (args.baseline_repository, args.supplement_repository,
                  gate.read_json(args.plan), args.plan_sha256)
        if args.action == "capture":
            gate.require(args.report is None and args.report_sha256 is None,
                         "capture does not accept a report")
            value = capture(*inputs, authorized=True)
        else:
            gate.require(args.report and args.report_sha256, "retained report and pin required")
            value = verify(gate.read_json(args.report), args.report_sha256,
                           *inputs, authorized=True)
        gate.write_json(out, value)
        print(value["sha256"])
    except (ValueError, OSError) as exc:
        print("commit scope review refused: " + str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
