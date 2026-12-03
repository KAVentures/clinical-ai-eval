"""Replay a retained provider roster refresh and exact source review context.

The provider's refreshed roster is a developer proposal, not an accepted
scope. Require its independent pin and exact replay; do not generate a
new scope silently or change a Git reference. Compare the old and new
local source proposals using the canonical roster transition, source
audit, and source review packets. The report links changed observations
to prior and current exact review task commitments without migrating
notes or waiving review.
"""
from __future__ import annotations

import argparse
from collections import Counter
import sys

from . import issue160_ci_evidence as ci
from . import issue160_dependency_branch_audit as audit
from . import issue160_dependency_roster_transition as transition
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle
from . import issue160_provider_roster as provider
from . import issue160_source_review_packets as packets

SCHEMA = "issue160-provider-roster-refresh-review/1"
PATH_LINK_STATES = ("specific_path_task", "branch_review_only",
                    "branch_context_only_outside_proposal", "branch_not_in_roster")
PATH_TASK_TRANSITIONS = ("unchanged_context", "changed_context", "new_specific_task",
                         "no_longer_specific_task", "no_specific_task")
FLAGS = tuple(sorted(set(transition.FLAGS) | set(provider.FLAGS) | set(packets.FLAGS) | {
    "refreshed_roster_adopted", "source_scope_independently_approved",
    "provider_metadata_authenticated", "historical_review_migrated",
    "historical_review_valid_for_current_scope",
}))
LIMITATIONS = (
    "The provider report and proposed roster reproduce the supplied retained export, not live provider state.",
    "The refreshed roster is an explicit unapproved proposal; this tool does not adopt it or modify source.",
    "Both canonical source audits, their source review packets and the exact local roster transition are reproduced.",
    "Prior and current source task commitments are different review contexts even when a path or descriptive subject matches.",
    "A changed task may arise from overlap or review reasons even when exact path entries did not change.",
    "A path outside a current fork-relative proposal can link to its branch review only, not a nonexistent specific task.",
    "A dependency no longer listed remains a historical review obligation; no note, closure, or supersession is carried forward.",
    "Exact source equality and ancestry do not establish semantic preservation or current CI success.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _provider_refresh(plan, plan_pin, previous, previous_pin, value, value_pin,
                      export, export_pin, proposed, proposed_pin):
    """Refuse an absent, silently narrowed, or substituted refresh proposal."""
    actual = provider.verify(value, value_pin, plan, plan_pin, previous, previous_pin,
                             export, export_pin)
    p = actual["payload"]
    proposal = p["refreshed_roster_proposal"]
    gate.require(proposal is not None, "stable provider refresh proposal unavailable")
    gate.fields(proposal, ("roster", "roster_sha256", "independently_approved"))
    gate.require(proposal["independently_approved"] is False,
                 "provider proposal claims independent approval")
    observed = transition._pinned(proposed, proposed_pin)
    same(proposed_pin, proposal["roster_sha256"], "explicit refreshed roster pin differs")
    same(observed, proposal["roster"], "explicit refreshed roster differs from provider proposal")
    same(p["roster_sha256"], previous_pin, "provider refresh original roster differs")
    gate.require(p["candidate"]["exact_candidate_identity_observed"] is True,
                 "provider refresh candidate identity not observed")
    gate.require(not p["collection_blockers"], "provider refresh has collection blockers")
    return p, observed


def _index(rows, key):
    result = {}
    for row in rows:
        ident = row[key]
        gate.require(ident not in result, "duplicate source refresh index entry")
        result[ident] = row
    return result


def _audit_scope(value, roster_pin, roots, observed):
    p = audit.validate_retained(value, value["sha256"], observed.object_format, observed=observed)
    same(p["roster_sha256"], roster_pin, "source refresh audit roster differs")
    for key in ("main_commit", "candidate_commit", "main_tree_sha256", "candidate_tree_sha256"):
        same(p[key], roots[key], "source refresh audit roots differ")
    gate.require(all(p[key] is False for key in audit.FLAGS),
                 "source refresh audit claims authority")
    return p


def _packet_scope(value, source, roster_pin):
    p = gate.open_envelope(value, packets.SCHEMA, value["sha256"])
    same(p["audit_sha256"], source["sha256"], "source refresh packet audit differs")
    same(p["roster_sha256"], roster_pin, "source refresh packet roster differs")
    q = source["payload"]
    for key in ("repository", "issue", "candidate_pr", "main_commit", "candidate_commit",
                "main_tree_sha256", "candidate_tree_sha256", "source_reference_count"):
        same(p[key], q[key], "source refresh packet scope differs")
    gate.require(all(p[key] is False for key in packets.FLAGS)
                 and p["independent_review_required"] is True,
                 "source refresh packet claims authority")
    return p


def _source_index(source, packet, roster_pin, audit_payload):
    a = audit_payload
    p = _packet_scope(packet, source, roster_pin)
    branches = _index(a["branches"], "number")
    branch_packets = _index(p["branch_review_packets"], "dependency_pr")
    same(sorted(branches), sorted(branch_packets), "source refresh branch packet roster differs")
    same(len(branches), a["branch_count"], "source refresh audit branch count differs")
    same(len(branches), p["branch_review_count"], "source refresh packet branch count differs")
    tasks = {}
    all_task_ids = set()
    for task in p["path_review_tasks"]:
        key = (task["dependency_pr"], task["path"])
        gate.require(key not in tasks and task["task_id"] not in all_task_ids,
                     "duplicate source refresh path task")
        gate.require(key[0] in branches, "source refresh task branch unavailable")
        same(task["task_id"], packets._path_task_id(source["sha256"], *key),
             "source refresh path task commitment differs")
        tasks[key] = task
        all_task_ids.add(task["task_id"])
    same(len(tasks), p["path_review_task_count"], "source refresh path task denominator differs")
    result = {}
    for number, branch in sorted(branches.items()):
        packet_row = branch_packets[number]
        source_paths = _index(branch["paths"], "path")
        same(len(source_paths), branch["changed_path_count"], "source refresh branch path count differs")
        same(packet_row["branch_review_task_id"], packets._branch_task_id(source["sha256"], number),
             "source refresh branch task commitment differs")
        specific = {path: tasks[(number, path)] for path in source_paths if (number, path) in tasks}
        same(sorted(task["task_id"] for task in specific.values()),
             sorted(packet_row["path_review_task_ids"]), "source refresh branch path task roster differs")
        same(len(specific), packet_row["path_review_task_count"], "source refresh branch task count differs")
        same(len(source_paths) - len(specific), packet_row["matching_paths_without_specific_path_task"],
             "source refresh branch-only path denominator differs")
        result[number] = {"branch": branch, "packet": packet_row,
                          "paths": source_paths, "specific": specific}
    same(sum(len(row["paths"]) for row in result.values()), a["source_reference_count"],
         "source refresh source reference denominator differs")
    same(sum(len(row["specific"]) for row in result.values()), len(tasks),
         "source refresh specific task coverage differs")
    return result


def _branch_scope(row, side, record):
    snapshot = row[side]
    gate.require((snapshot is None) == (record is None), "source refresh branch presence differs")
    if record is None:
        return
    source = record["branch"]
    for key in ("number", "title", "draft", "base_ref", "base_commit", "head_commit",
                "fork_commit", "head_tree_sha256", "fork_tree_sha256",
                "head_is_ancestor_of_main", "head_is_ancestor_of_candidate"):
        same(snapshot[key], source[key], "source refresh branch identity differs")
    same(row[side + "_proposed_path_count"], source["changed_path_count"],
         "source refresh branch proposal denominator differs")
    state_key = side + "_proposal_on_" + side + "_candidate_counts"
    same(row[state_key], source["candidate_counts"], "source refresh candidate path-state counts differ")


def _link(record, path):
    if record is None:
        return {"state": "branch_not_in_roster", "source_task_id": None,
                "source_task_context_sha256": None, "branch_review_task_id": None,
                "specific_path_task_id": None, "path_proposed": False}
    packet = record["packet"]
    branch_id = packet["branch_review_task_id"]
    task = record["specific"].get(path)
    proposed = path in record["paths"]
    if task is None:
        return {
            "state": "branch_review_only" if proposed else "branch_context_only_outside_proposal",
            "source_task_id": branch_id,
            "source_task_context_sha256": gate.digest(packet),
            "branch_review_task_id": branch_id,
            "specific_path_task_id": None,
            "path_proposed": proposed,
        }
    gate.require(proposed, "specific source task outside proposal")
    return {
        "state": "specific_path_task",
        "source_task_id": task["task_id"],
        "source_task_context_sha256": gate.digest(task),
        "branch_review_task_id": branch_id,
        "specific_path_task_id": task["task_id"],
        "path_proposed": True,
    }


def _task_transition(before, after):
    if before is None:
        return "no_specific_task" if after is None else "new_specific_task"
    if after is None:
        return "no_longer_specific_task"
    # Preserve the exact pinned task IDs in the report. Compare only the
    # descriptive payload here to detect changed review reasons/context.
    # A same context is never an assertion of task or review equivalence.
    a = {key: value for key, value in before.items() if key != "task_id"}
    b = {key: value for key, value in after.items() if key != "task_id"}
    return "unchanged_context" if a == b else "changed_context"


def _path_scope(path_row, record, side):
    proposal = path_row[side + "_proposal"]
    path = path_row["path"]
    source = None if record is None else record["paths"].get(path)
    gate.require((proposal is None) == (source is None), "source refresh proposal path differs")
    if source is not None:
        for key in ("fork_entry", "proposed_entry"):
            same(proposal[key], source[key], "source refresh proposal entry differs")
        same(path_row[side + "_candidate_entry"], source["candidate_entry"],
             "source refresh candidate entry differs")
        same(path_row[side + "_main_entry"], source["main_entry"], "source refresh main entry differs")
        same(path_row[side + "_proposal_on_" + side + "_candidate"], source["candidate_state"],
             "source refresh path state differs")


def _path_links(row, previous, current, remaining):
    changed = _index(row["changed_paths"], "path")
    old_tasks = {} if previous is None else previous["specific"]
    new_tasks = {} if current is None else current["specific"]
    relevant = sorted(set(changed) | set(old_tasks) | set(new_tasks))
    gate.require(len(relevant) <= remaining, "source refresh task reference limit exceeded")
    links = []
    counts = Counter()
    for path in relevant:
        observation = changed.get(path)
        old_task, new_task = old_tasks.get(path), new_tasks.get(path)
        state = _task_transition(old_task, new_task)
        counts[state] += 1
        if observation is None and state == "unchanged_context":
            continue
        if observation is not None:
            _path_scope(observation, previous, "previous")
            _path_scope(observation, current, "current")
        prior, refreshed = _link(previous, path), _link(current, path)
        links.append({
            "path": path,
            "source_transition_path_sha256": None if observation is None else gate.digest(observation),
            "source_transition_reasons": [] if observation is None else observation["reasons"],
            "proposal_transition": None if observation is None else observation["proposal_transition"],
            "specific_task_transition": state,
            "previous_review_link": prior,
            "current_review_link": refreshed,
            "previous_specific_review_reasons": None if old_task is None else old_task["review_reasons"],
            "current_specific_review_reasons": None if new_task is None else new_task["review_reasons"],
            "prior_review_carried_forward": False,
            "independent_review_required": True,
        })
    same(len(changed), sum(link["source_transition_path_sha256"] is not None for link in links),
         "source refresh transition path coverage differs")
    return {
        "relevant_path_reference_count": len(relevant),
        "linked_path_reference_count": len(links),
        "unchanged_specific_context_without_transition_count": len(relevant) - len(links),
        "specific_task_transition_counts": {key: counts[key] for key in PATH_TASK_TRANSITIONS},
        "path_review_links": links,
    }


def _review_rows(value, previous_source, previous_packets, current_source, current_packets,
                 previous_audit, current_audit, observed):
    p = value["payload"]
    before = _source_index(previous_source, previous_packets, p["previous_roster_sha256"], previous_audit)
    after = _source_index(current_source, current_packets, p["current_roster_sha256"], current_audit)
    same([row["number"] for row in p["branches"]], sorted(set(before) | set(after)),
         "source refresh transition branch roster differs")
    rows, total = [], 0
    for row in p["branches"]:
        number = row["number"]
        old, new = before.get(number), after.get(number)
        _branch_scope(row, "previous", old)
        _branch_scope(row, "current", new)
        _reconcile_paths(row, old, new, p, observed)
        links = _path_links(row, old, new, audit.MAX_REFERENCES - total)
        total += links["relevant_path_reference_count"]
        gate.require(total <= audit.MAX_REFERENCES, "source refresh task reference limit exceeded")
        rows.append({
            "dependency_pr": number,
            "roster_state": row["roster_state"],
            "head_relation": row["head_relation"],
            "fork_relation": row["fork_relation"],
            "source_transition_branch_sha256": gate.digest(row),
            "previous_branch_review_task_id": None if old is None else old["packet"]["branch_review_task_id"],
            "current_branch_review_task_id": None if new is None else new["packet"]["branch_review_task_id"],
            "previous_specific_path_task_count": 0 if old is None else len(old["specific"]),
            "current_specific_path_task_count": 0 if new is None else len(new["specific"]),
            "tip_delta_path_count": row["tip_delta_path_count"],
            "all_nonempty_tip_delta_paths_match_current_candidate": row["all_nonempty_tip_delta_paths_match_current_candidate"],
            "all_nonempty_current_proposed_paths_match_candidate": row["all_nonempty_current_proposed_paths_match_candidate"],
            **links,
            "historical_scope_only": new is None,
            "prior_review_carried_forward": False,
            "independent_review_required": True,
            "dependency_closed": False,
        })
    return rows


def _reconcile_paths(row, previous, current, p, observed):
    """Check all expanded and omitted proposal paths against the full audits.

    Audits contain all fork-relative proposals, but neither audit proves the
    completeness of a direct tip delta outside those proposals. Native Git
    replay is still needed for that. Every omitted known proposal path must
    have unchanged proposal, main and candidate observations.
    """
    before = {} if previous is None else previous["paths"]
    after = {} if current is None else current["paths"]
    expanded = _index(row["changed_paths"], "path")
    known = set(before) | set(after)
    omitted = sorted(known - set(expanded))
    same(len(omitted), row["unchanged_observation_path_count"],
         "retained transition omitted proposal path denominator differs")
    for path in omitted:
        gate.require(path in before and path in after, "changed proposal missing from transition")
        a, b = before[path], after[path]
        for key in ("fork_entry", "proposed_entry", "main_entry", "candidate_entry"):
            same(a[key], b[key], "changed retained source observation missing from transition")
    for path, item in expanded.items():
        _path_scope(item, previous, "previous")
        _path_scope(item, current, "current")
        if path not in known:
            gate.require(item["tip_delta"] is not None, "transition path outside both proposals lacks tip delta")
    # Retain exact residual counts, not merely a total. A changed compact
    # row must not displace a different omitted known path of the same state.
    residual = Counter(before[path]["candidate_state"] for path in omitted)
    for side in ("previous", "current"):
        for candidate_side in ("previous", "current"):
            key = side + "_proposal_on_" + candidate_side + "_candidate"
            expanded_counts = Counter(item[key] for item in expanded.values() if item[key] is not None)
            expected = {state: expanded_counts[state] + residual[state] for state in audit.STATES}
            same(row[key + "_counts"], expected, "retained transition omitted source states differ")
    # Audit paths not expanded still contribute to the shared immutable-tree
    # consistency checks above, including overlaps with another dependency.
    same(row["relevant_path_count"], len(known | set(expanded)),
         "retained transition proposal/tip union denominator differs")


def _identity_scope(metadata, p):
    identity = ci._identity_fields(metadata["identity"])
    same(identity["repository"].casefold(), p["repository"].casefold(),
         "refresh provider identity repository differs")
    same(identity["pr_number"], p["candidate_pr"], "refresh provider candidate PR differs")
    same(p["object_format"], "sha1", "provider refresh requires SHA-1 object format")
    for side in ("previous", "current"):
        same(p[side]["main_commit"], identity["base_sha"], "refresh provider base differs")
        gate.require(p[side]["candidate_commit"] in (identity["head_sha"], identity["checkout_sha"]),
                     "refresh source candidate differs from provider head and checkout")
    same(p["previous"]["candidate_commit"], p["current"]["candidate_commit"],
         "refresh unexpectedly changes candidate checkout")
    blockers = metadata["blockers"]
    gate.require(isinstance(blockers, list) and len(blockers) <= 100_000,
                 "invalid retained provider blocker roster")
    for label in blockers:
        audit._text(label, 2000)
    return identity


def capture_components(repository, previous, previous_pin, plan, plan_pin, provider_value, provider_pin,
            export, export_pin, proposed, proposed_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private source refresh review authorization required")
    metadata, refreshed = _provider_refresh(plan, plan_pin, previous, previous_pin,
                                            provider_value, provider_pin, export, export_pin,
                                            proposed, proposed_pin)
    delta, old_source, new_source = transition.capture_components(repository, previous, previous_pin,
                                                                   refreshed, proposed_pin)
    # Validate the shared source context before projecting either packet.
    # Native capture generates the packets exactly once; custody must
    # separately reproduce the two supplied packets before projecting.
    context = _source_context(metadata, previous_pin, proposed_pin, delta, old_source, new_source)
    old_packets, new_packets = packets._project(old_source), packets._project(new_source)
    result = _project_checked(metadata, plan_pin, provider_pin, export_pin, previous_pin, proposed_pin,
                              delta, old_source, new_source, old_packets, new_packets, context)
    return result, delta, old_source, new_source, old_packets, new_packets


def _source_context(metadata, previous_pin, proposed_pin, delta, old_source, new_source):
    """Complete bounded source checks before creating any packet navigation."""
    observed = audit.RetainedEntries(delta["payload"]["object_format"], maximum=8 * audit.MAX_REFERENCES)
    p = transition.validate_compact(delta, delta["sha256"], observed=observed)
    identity = _identity_scope(metadata, p)
    same(p["previous_roster_sha256"], previous_pin, "source refresh previous roster differs")
    same(p["current_roster_sha256"], proposed_pin, "source refresh proposed roster differs")
    gate.require(all(p[key] is False for key in transition.FLAGS)
                 and p["independent_review_required"] is True,
                 "source refresh transition claims authority")
    previous_audit = _audit_scope(old_source, previous_pin, p["previous"], observed)
    current_audit = _audit_scope(new_source, proposed_pin, p["current"], observed)
    observed.finish()
    return identity, previous_audit, current_audit, observed


def _project(metadata, plan_pin, provider_pin, export_pin, previous_pin, proposed_pin,
             delta, old_source, new_source, old_packets, new_packets):
    """Reproduce retained components without treating custody as native replay."""
    context = _source_context(metadata, previous_pin, proposed_pin, delta, old_source, new_source)
    same(packets._project(old_source), old_packets, "previous retained packet projection differs")
    same(packets._project(new_source), new_packets, "proposed retained packet projection differs")
    return _project_checked(metadata, plan_pin, provider_pin, export_pin, previous_pin, proposed_pin,
                            delta, old_source, new_source, old_packets, new_packets, context)


def _project_checked(metadata, plan_pin, provider_pin, export_pin, previous_pin, proposed_pin,
                     delta, old_source, new_source, old_packets, new_packets, context):
    """Internal projection over validated sources and canonical packet projections."""
    identity, previous_audit, current_audit, observed = context
    rows = _review_rows(delta, old_source, old_packets, new_source, new_packets,
                        previous_audit, current_audit, observed)
    paths = [link for row in rows for link in row["path_review_links"]]
    result = gate.seal(SCHEMA, {
        "provider_plan_sha256": plan_pin,
        "provider_report_sha256": provider_pin,
        "provider_export_sha256": export_pin,
        "identity": identity,
        "previous_roster_sha256": previous_pin,
        "proposed_roster_sha256": proposed_pin,
        "dependency_roster_transition_sha256": delta["sha256"],
        "previous_source_audit_sha256": old_source["sha256"],
        "proposed_source_audit_sha256": new_source["sha256"],
        "previous_source_review_packets_sha256": old_packets["sha256"],
        "proposed_source_review_packets_sha256": new_packets["sha256"],
        "provider_metadata_blockers": metadata["blockers"],
        "previous_branch_count": delta["payload"]["previous_branch_count"],
        "proposed_branch_count": delta["payload"]["current_branch_count"],
        "distinct_branch_count": len(rows),
        "newly_listed_pr_numbers": delta["payload"]["newly_listed_pr_numbers"],
        "no_longer_listed_pr_numbers": delta["payload"]["no_longer_listed_pr_numbers"],
        "source_transition_changed_reference_count": delta["payload"]["expanded_changed_source_reference_count"],
        "linked_path_reference_count": len(paths),
        "source_task_context_only_link_count": sum(link["source_transition_path_sha256"] is None for link in paths),
        "previous_review_link_state_counts": {key: sum(link["previous_review_link"]["state"] == key for link in paths)
                                              for key in PATH_LINK_STATES},
        "current_review_link_state_counts": {key: sum(link["current_review_link"]["state"] == key for link in paths)
                                             for key in PATH_LINK_STATES},
        "branch_review_links": rows,
        "provider_report_reproduced_from_retained_export": True,
        "local_source_audits_reproduced": True,
        "source_review_packet_projections_reproduced": True,
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_dependency_count": 0,
        "closed_requirement_count": 0,
        **{key: False for key in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "source refresh review exceeds document budget")
    return result


def capture(*inputs, authorized=False):
    return capture_components(*inputs, authorized=authorized)[0]


def verify(value, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private source refresh review authorization required")
    gate.open_envelope(value, SCHEMA, pin)
    result = capture(*inputs, authorized=True)
    same(value, result, "source refresh review does not reproduce")
    return result


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("capture", "verify"):
        command = sub.add_parser(action)
        for key in ("repository", "previous-roster", "previous-roster-sha256",
                    "provider-plan", "provider-plan-sha256", "provider-report",
                    "provider-report-sha256", "provider-export", "provider-export-sha256",
                    "proposed-roster", "proposed-roster-sha256", "output"):
            command.add_argument("--" + key, required=True)
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        target = bundle._target(a.output, a.repository)
        inputs = (a.repository, gate.read_json(a.previous_roster), a.previous_roster_sha256,
                  gate.read_json(a.provider_plan), a.provider_plan_sha256,
                  gate.read_json(a.provider_report), a.provider_report_sha256,
                  gate.read_json(a.provider_export), a.provider_export_sha256,
                  gate.read_json(a.proposed_roster), a.proposed_roster_sha256)
        auth = a.confirm_private_custody
        value = (capture(*inputs, authorized=auth) if a.action == "capture" else
                 verify(gate.read_json(a.report), a.report_sha256, *inputs, authorized=auth))
        gate.write_json(target, value)
        print(value["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private source refresh review unavailable; no supersession conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
