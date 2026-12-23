"""Bind exact #188 source differences to independent reviewer work items.

Routing is a declared engineering aid, not a decision, coverage assertion,
or reviewer identity. The canonical native dossier and historical log
review are replayed before joining the worklist. Selected text differences
are returned only to an explicitly authorized private operator.
"""
from __future__ import annotations

import argparse
from collections import Counter
import sys

from . import issue160_dependency_branch_audit as audit
from . import issue160_exact_contract_observations as observations
from . import issue160_exact_review_dossier as dossier
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as private
from . import issue160_private_source_preview as preview

SPEC = "issue160-exact-review-routing/1"
REPORT = "issue160-exact-review-worklist/1"
PACKET = "issue160-exact-review-selected-packet/1"
ROLES = ("ci_security", "clinical_evidence_software", "evidence_documentation",
         "test_integrity", "source_integrity", "private_evidence")
PRIORITIES = ("high", "normal")
MAX_SELECTION = 32
FLAGS = tuple(sorted(set(dossier.FLAGS) | set(observations.FLAGS) | {
    "reviewer_identity_authenticated", "review_assignment_accepted",
    "all_review_questions_answered", "source_preview_safe_to_share",
    "historical_test_coverage_established", "independent_review_completed",
}))
LIMITATIONS = (
    "Review routing and preliminary observations are developer-declared, not independently verified conclusions.",
    "Each exact proposal reference is retained, including multiple proposals with identical blob content.",
    "Historical log matches are linked by dependency PR; neither file coverage nor semantic equivalence follows.",
    "Selected diffs are bounded native source review aids and require private custody.",
    "No review, requirement, dependency, clinical qualification or merge authority is established.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _text(value, limit=2048):
    gate.require(isinstance(value, str) and 0 < len(value) <= limit
                 and value == value.strip()
                 and all(ord(ch) >= 32 and ord(ch) != 127 for ch in value),
                 "bounded single-line routing text required")
    return value


def _texts(value):
    gate.require(isinstance(value, list) and 1 <= len(value) <= 16,
                 "bounded routing question or evidence roster required")
    result = [_text(x) for x in value]
    gate.require(len(set(result)) == len(result), "duplicate routing text")
    return result


def normalize(value):
    gate.fields(value, ("schema", "candidate_pr", "candidate_checkout",
                        "unresolved_path_roster_sha256", "routes"))
    same(value["schema"], SPEC, "unsupported exact source routing schema")
    rows = value["routes"]
    gate.require(isinstance(rows, list) and 1 <= len(rows) <= dossier.MAX_PATHS,
                 "bounded complete source routing roster required")
    result, paths, count = [], set(), 0
    for row in rows:
        gate.fields(row, ("path", "candidate_blob_oid", "proposals", "review_role", "priority",
                         "preliminary_engineering_observation", "review_questions", "requested_evidence"))
        path = gate._path(row["path"])
        gate.require(path not in paths, "duplicate routed source path")
        paths.add(path)
        proposals = row["proposals"]
        gate.require(isinstance(proposals, list) and 1 <= len(proposals) <= dossier.MAX_REFERENCES,
                     "bounded routed proposal roster required")
        refs, numbers = [], set()
        for p in proposals:
            gate.fields(p, ("dependency_pr", "blob_oid"))
            n = audit._number(p["dependency_pr"])
            gate.require(n not in numbers, "duplicate routed proposal reference")
            numbers.add(n)
            refs.append({"dependency_pr": n, "blob_oid": gate._oid(p["blob_oid"], "sha1")})
            count += 1
            gate.require(count <= dossier.MAX_REFERENCES, "routed proposal reference budget exceeded")
        gate.require(row["review_role"] in ROLES and row["priority"] in PRIORITIES,
                     "unknown reviewer role or priority")
        result.append({
            "path": path, "candidate_blob_oid": gate._oid(row["candidate_blob_oid"], "sha1"),
            "proposals": sorted(refs, key=lambda x: x["dependency_pr"]),
            "review_role": row["review_role"], "priority": row["priority"],
            "preliminary_engineering_observation": _text(row["preliminary_engineering_observation"]),
            "review_questions": _texts(row["review_questions"]),
            "requested_evidence": _texts(row["requested_evidence"]),
        })
    return {
        "schema": SPEC, "candidate_pr": audit._number(value["candidate_pr"]),
        "candidate_checkout": gate._oid(value["candidate_checkout"], "sha1"),
        "unresolved_path_roster_sha256": gate._digest(value["unresolved_path_roster_sha256"]),
        "routes": sorted(result, key=lambda x: x["path"]),
    }


def _ordinary_oid(entry):
    gate.require(entry is not None and entry["type"] == "blob"
                 and entry["mode"] in ("100644", "100755"),
                 "routing requires exact ordinary source blob")
    return gate._oid(entry["oid"], "sha1")


def _header(source, source_pin, log, log_pin):
    p = gate.open_envelope(source, dossier.REPORT, source_pin)
    q = gate.open_envelope(log, observations.REPORT, log_pin)
    for payload, flags in ((p, dossier.FLAGS), (q, observations.FLAGS)):
        gate.require(all(payload[key] is False for key in flags)
                     and payload["private_custody_required"] is True
                     and payload["independent_review_required"] is True
                     and type(payload["closed_requirement_count"]) is int
                     and payload["closed_requirement_count"] == 0,
                     "review inputs claim unestablished authority")
    same(q["native_dossier_sha256"], source_pin, "retained historical dossier commitment differs")
    same(p["candidate_merge_identity"], observations._merge(q["candidate"]), "log and dossier checkout differs")
    same(p["candidate_complete_tree_sha256"], q["candidate_complete_tree_sha256"],
         "log and dossier complete tree differs")
    same(p["candidate_historical_contract_plan_sha256"], q["contract_plan_sha256"],
         "log and dossier historical plan differs")
    same(p["candidate_historical_contract_spec_sha256"], q["contract_spec_sha256"],
         "log and dossier historical specification differs")
    same(gate.digest(p["review_rows"]), p["review_rows_sha256"], "dossier row commitment differs")
    same(gate.digest(q["cases"]), q["case_roster_sha256"], "historical case roster differs")
    return p, q


def _project(source, source_pin, log, log_pin, routing, routing_pin):
    p, q = _header(source, source_pin, log, log_pin)
    r = normalize(routing)
    same(gate.digest(r), gate._digest(routing_pin), "independent routing commitment differs")
    same(r["candidate_pr"], q["candidate"]["pr_number"], "routing candidate PR differs")
    same(r["candidate_checkout"], p["candidate_merge_identity"]["commit"], "routing checkout differs")
    same(r["unresolved_path_roster_sha256"], p["unresolved_path_roster_sha256"],
         "routing unresolved roster differs")
    paths = {row["path"]: row for row in p["review_rows"]}
    same(len(paths), p["unresolved_path_count"], "dossier path denominator differs")
    gate.require(set(paths) == {row["path"] for row in r["routes"]}, "routing does not cover exact unresolved paths")
    cases = {row["dependency_pr"]: row for row in q["cases"]}
    same(len(cases), q["case_count"], "historical case denominator differs")
    tasks, ids, count = [], set(), 0
    for route in r["routes"]:
        path = route["path"]
        row = paths[path]
        same(_ordinary_oid(row["current_candidate_entry"]), route["candidate_blob_oid"],
             "routed candidate blob differs")
        native = {ref["dependency_pr"]: ref for ref in row["references"]}
        same(len(native), row["reference_count"], "dossier reference denominator differs")
        gate.require(set(native) == {ref["dependency_pr"] for ref in route["proposals"]},
             "routing does not cover exact proposal references")
        refs = []
        for proposed in route["proposals"]:
            n = proposed["dependency_pr"]
            ref = native[n]
            same(_ordinary_oid(ref["proposed_entry"]), proposed["blob_oid"], "routed proposed blob differs")
            gate.require(ref["reference_review_completed"] is False and ref["contract_case_link_is_coverage"] is False,
                         "dossier reference claims unestablished review")
            linked = ref["linked_original_contract_case"]
            evidence = cases.get(n)
            same(linked is None, evidence is None, "historical case linkage differs")
            if evidence is not None:
                same(gate.digest(linked), evidence["original_case_sha256"], "historical case scope differs")
                evidence = {key: evidence[key] for key in (
                    "dependency_pr", "job_id", "job_conclusion", "report_sha256", "original_case_sha256",
                    "shared_items", "observed_selected_case_match", "blockers")}
            context = {
                "dossier_sha256": source_pin, "routing_sha256": routing_pin,
                "path": path, "review_context_id": row["review_context_id"],
                "dependency_pr": n, "fork_commit": ref["fork_commit"],
                "head_commit": ref["head_commit"], "fork_entry": ref["fork_entry"],
                "proposed_entry": ref["proposed_entry"], "candidate_entry": row["current_candidate_entry"],
            }
            ident = gate.digest(context)
            gate.require(ident not in ids, "duplicate exact review task identity")
            ids.add(ident)
            refs.append({
                "task_id": ident, **context, "proposal_to_candidate": ref["comparisons"]["proposal_to_candidate"],
                "linked_historical_observation": evidence,
                "historical_observation_establishes_coverage": False,
                "review_completed": False, "independent_review_required": True,
            })
            count += 1
        tasks.append({
            "path": path, "review_role": route["review_role"], "priority": route["priority"],
            "preliminary_engineering_observation": route["preliminary_engineering_observation"],
            "review_questions": route["review_questions"], "requested_evidence": route["requested_evidence"],
            "references": refs, "review_completed": False, "independent_review_required": True,
        })
    same(count, p["unresolved_reference_count"], "complete routed reference denominator differs")
    flat = [ref for row in tasks for ref in row["references"]]
    result = gate.seal(REPORT, {
        "source_dossier_sha256": source_pin, "historical_log_review_sha256": log_pin,
        "routing_sha256": routing_pin, "candidate": q["candidate"],
        "candidate_complete_tree_sha256": p["candidate_complete_tree_sha256"],
        "path_count": len(tasks), "reference_count": count,
        "path_role_counts": dict(sorted(Counter(row["review_role"] for row in tasks).items())),
        "priority_path_counts": dict(sorted(Counter(row["priority"] for row in tasks).items())),
        "linked_matching_reference_count": sum(
            ref["linked_historical_observation"] is not None and
            ref["linked_historical_observation"]["observed_selected_case_match"] for ref in flat),
        "unlinked_reference_count": sum(ref["linked_historical_observation"] is None for ref in flat),
        "historical_matching_item_context_count": q["matching_selected_item_context_count"],
        "tasks_sha256": gate.digest(tasks), "tasks": tasks,
        "closed_requirement_count": 0, "closed_dependency_count": 0,
        "private_custody_required": True, "independent_review_required": True,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "worklist exceeds report budget")
    return result


def capture(previous_repository, current_repository, dossier_plan, dossier_plan_pin,
            log_inputs, routing, routing_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private worklist authorization required")
    source = dossier.capture(previous_repository, current_repository, dossier_plan,
                             dossier_plan_pin, authorized=True)
    log = observations.capture(*log_inputs, authorized=True)
    return _project(source, source["sha256"], log, log["sha256"], routing, routing_pin)


def verify(value, pin, *inputs, authorized=False):
    gate.open_envelope(value, REPORT, pin)
    result = capture(*inputs, authorized=authorized)
    same(value, result, "native worklist does not reproduce")
    return result


def selected_packet(repository, value, pin, selected, *inputs, authorized=False):
    """Replay the whole worklist, then return explicit selected native diffs.

    The repository parameter is not trusted separately from the replay:
    the selected object bytes are independently checked against the exact
    native dossier diff commitments. No working tree file is opened.
    """
    gate.require(authorized is True, "explicit private source packet authorization required")
    verify(value, pin, *inputs, authorized=True)
    p = value["payload"]
    gate.require(isinstance(selected, list) and 1 <= len(selected) <= MAX_SELECTION,
                 "bounded explicit review task selection required")
    ids = [gate._digest(item) for item in selected]
    gate.require(len(ids) == len(set(ids)), "duplicate selected task identity")
    tasks = {ref["task_id"]: ref for row in p["tasks"] for ref in row["references"]}
    gate.require(set(ids) <= set(tasks), "unknown selected review task")
    git = gate.Git(repository)
    gate.require(git.object_format == "sha1", "exact SHA-1 repository required")
    same(gate._tree_digest(git.tree(p["candidate"]["checkout_sha"])),
         p["candidate_complete_tree_sha256"], "packet candidate complete tree differs")
    reader = preview.BlobReader(git)
    results = []
    for ident in ids:
        task = tasks[ident]
        a, x = reader.side(task["proposed_entry"])
        b, y = reader.side(task["candidate_entry"])
        diff = preview._diff(a, b, x, y, ("proposal", "candidate"))
        lines = diff["diff_lines"]
        actual = {"left": a, "right": b, "state": diff["state"],
                  "diff_line_count": None if lines is None else len(lines),
                  "diff_sha256": None if lines is None else gate.digest(lines)}
        same(actual, task["proposal_to_candidate"], "selected exact native diff differs")
        results.append({"task_id": ident, "path": task["path"],
                        "dependency_pr": task["dependency_pr"], "diff": diff,
                        "review_completed": False})
    packet = gate.seal(PACKET, {
        "worklist_sha256": pin, "selected_task_ids": ids, "selected_count": len(ids),
        "unselected_reference_count": len(tasks) - len(ids),
        "unique_blob_bytes_read": reader.read_bytes, "selected_diffs": results,
        "private_custody_required": True, "independent_review_required": True,
        "closed_requirement_count": 0, **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(packet)) <= preview.MAX_REPORT_BYTES, "selected packet exceeds private budget")
    return packet


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capture", "verify", "packet"))
    parser.add_argument("--confirm-private-custody", action="store_true")
    for name in ("previous-repository", "current-repository", "dossier-plan", "dossier-plan-sha256",
                 "observations", "observations-sha256", "original-spec", "original-spec-sha256",
                 "routing", "routing-sha256", "output"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--worklist")
    parser.add_argument("--worklist-sha256")
    parser.add_argument("--selection")
    a = parser.parse_args(argv)
    try:
        gate.require(a.confirm_private_custody, "explicit private worklist authorization required")
        protected = (a.previous_repository, a.current_repository, a.dossier_plan,
                     a.observations, a.original_spec, a.routing, a.worklist, a.selection)
        out = private._target(a.output, *[x for x in protected if x is not None])
        log_inputs = (gate.read_json(a.observations), a.observations_sha256,
                      gate.read_json(a.original_spec), a.original_spec_sha256)
        inputs = (a.previous_repository, a.current_repository, gate.read_json(a.dossier_plan),
                  a.dossier_plan_sha256, log_inputs, gate.read_json(a.routing), a.routing_sha256)
        if a.action == "capture":
            gate.require(a.worklist is None and a.worklist_sha256 is None and a.selection is None,
                         "capture does not accept a retained worklist or selection")
            result = capture(*inputs, authorized=True)
        else:
            gate.require(a.worklist and a.worklist_sha256, "retained worklist and independent pin required")
            old = gate.read_json(a.worklist)
            if a.action == "verify":
                gate.require(a.selection is None, "verify does not accept a selection")
                result = verify(old, a.worklist_sha256, *inputs, authorized=True)
            else:
                gate.require(a.selection is not None, "explicit private task selection required")
                result = selected_packet(a.current_repository, old, a.worklist_sha256,
                                         gate.read_json(a.selection), *inputs, authorized=True)
        gate.write_json(out, result)
        print(result["sha256"])
    except (ValueError, OSError, KeyError, TypeError):
        print("private exact review worklist refused", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
