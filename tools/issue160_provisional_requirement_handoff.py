"""Exact issue #160 checklist routing bound to the native provisional source inventory.

The source is a retained issue-body observation, not an authenticated or live
provider statement. Routing is a developer planning aid. No code path, test
presence, owner label, dependency or note establishes a satisfied requirement.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime
import re
import sys

from . import issue160_capability_gate as capability
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as private
from . import issue160_provisional_capability_review as source_review

OBSERVATION = "issue160-epic-text-observation/1"
ROUTING = "issue160-provisional-requirement-route/1"
REPORT = "issue160-provisional-requirement-handoff/1"
REPOSITORY = "KAVentures/clinical-ai-eval"
ROUTES = ("integration", "software_review", "method_review", "external_study",
          "governance", "unassessed")
STAGES = tuple("ABCDEFGH")
SECTION_STAGE = {2: "B", 3: "C", 4: "D", 5: "D", 6: "E", 7: "E",
                 8: "F", 9: "G", 10: "H", 11: "H", 13: "H"}
MAX_BODY_BYTES = 512 * 1024
MAX_ITEMS = 512
MAX_LINKS = 8192
MAX_PER_ITEM = 32
MAX_PREREQUISITES = 64
FLAGS = tuple(sorted(set(source_review.FLAGS) | {
    "live_issue_revision_verified", "issue_provider_authenticated",
    "semantic_mapping_independently_reviewed", "requirement_subclauses_exhaustively_decomposed",
    "dependency_graph_complete", "independent_evidence_obtained",
    "later_stage_implementation_authorized", "master_epic_complete",
}))
LIMITATIONS = (
    "The retained issue body and exact revision are separately pinned provider observations, not live issue attestation.",
    "All explicit unchecked checklist lines are routed; nested prose and individual clauses may need further decomposition.",
    "Exact requirement IDs are derived from the observed issue body, heading, ordinal and full line text.",
    "Capability links are proposed source anchors, not proof of implementation, execution, or semantic coverage.",
    "Prerequisites are proposed sequencing hints, not a complete dependency graph or an authorization.",
    "Roles are unassigned. External studies and governance remain subject to independent protocol and authorization.",
    "Stage A remains open; later implementation lanes are not authorized by this report.",
    "All requirements remain open. No clinical, scientific, release, or merge approval is established.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _text(value, maximum):
    return capability._string(value, maximum)


def _ordinal(value, maximum):
    gate.require(type(value) is int and 1 <= value <= maximum,
                 "invalid bounded requirement ordinal")
    return value


def _stage(heading):
    if heading == "Relationship to existing work and implementation embargo":
        return "A"
    match = re.match(r"^([0-9]+)\. ", heading)
    gate.require(match is not None, "checklist heading has no supported stage")
    number = int(match.group(1))
    gate.require(number in SECTION_STAGE, "checklist heading has no supported stage")
    return SECTION_STAGE[number]


def checklist(value, pin):
    """Extract the exact frozen checklist; reject changed/completed syntax.

    The known issue has unindented Markdown bullet checkboxes, not a
    general-purpose Markdown parser. A checked or nested checkbox, or a
    checkbox under an unexpected section, requires explicit re-planning.
    """
    gate.fields(value, ("schema", "repository", "issue", "title",
                        "observed_issue_updated_at", "observed_state", "body"))
    same(gate.digest(value), gate._digest(pin), "retained issue observation pin differs")
    same(value["schema"], OBSERVATION, "unsupported issue observation")
    same(value["repository"], REPOSITORY, "wrong retained issue repository")
    same(value["issue"], 160, "wrong retained issue number")
    same(value["observed_state"], "open", "retained issue is not open")
    _text(value["title"], 512)
    stamp = _text(value["observed_issue_updated_at"], 64)
    gate.require(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", stamp)
                 is not None, "retained issue timestamp must be exact UTC seconds")
    datetime.fromisoformat(stamp[:-1] + "+00:00")
    body = value["body"]
    gate.require(isinstance(body, str) and 0 < len(body.encode("utf-8")) <= MAX_BODY_BYTES,
                 "retained issue body exceeds budget")
    gate.require("\r" not in body and "\x00" not in body, "unsupported issue body characters")
    heading = None
    rows = []
    observed_headings = set()
    for line in body.split("\n"):
        if line.startswith("## "):
            heading = _text(line[3:], 512)
        stripped = line.lstrip()
        if re.match(r"^(?:[-*+] |[0-9]+\. )\[[ xX]\]", stripped):
            gate.require(line.startswith("- [ ] ") and stripped == line,
                         "checked, nested or unsupported checklist requires re-planning")
            gate.require(heading is not None, "checklist item has no section")
            ordinal = len(rows) + 1
            _ordinal(ordinal, MAX_ITEMS)
            text = _text(line[6:], 8192)
            stage = _stage(heading)
            context = {"issue_observation_sha256": pin, "ordinal": ordinal,
                       "heading": heading, "requirement_text": text}
            rows.append({"requirement_id": gate.digest(context), **context, "stage": stage})
            observed_headings.add(heading)
    gate.require(rows and len(observed_headings) > 0, "nonempty retained issue checklist required")
    gate.require(len({r["requirement_id"] for r in rows}) == len(rows),
                 "duplicate requirement identity")
    return rows


def normalize_route(value, pin, items, expanded_spec, expanded_pin):
    """Validate exact roster and references without inferring semantics."""
    gate.fields(value, ("schema", "issue", "source_inventory_spec_sha256",
                        "candidate_checkout", "scope", "rows"))
    same(gate.digest(value), gate._digest(pin), "retained requirement routing pin differs")
    same(value["schema"], ROUTING, "unsupported requirement routing")
    same(value["issue"], 160, "wrong requirement routing issue")
    spec = capability._pinned_spec(expanded_spec, expanded_pin)
    same(value["source_inventory_spec_sha256"], expanded_pin, "routing capability specification differs")
    gate._oid(value["candidate_checkout"], "sha1")
    _text(value["scope"], 2048)
    rows = value["rows"]
    gate.require(isinstance(rows, list) and len(rows) == len(items) <= MAX_ITEMS,
                 "routing must cover every exact checklist item")
    ids = {row["id"] for row in spec["requirements"]}
    used, linked, result = set(), 0, []
    for item, row in zip(items, rows):
        gate.fields(row, ("ordinal", "stage", "evidence_route", "capability_ids",
                         "proposed_owner_role", "next_evidence", "prerequisites"))
        n = _ordinal(row["ordinal"], len(items))
        same(n, item["ordinal"], "missing, duplicate or reordered requirement ordinal")
        same(row["stage"], item["stage"], "requirement stage differs from frozen section")
        gate.require(row["evidence_route"] in ROUTES, "unsupported next evidence route")
        anchors = row["capability_ids"]
        gate.require(isinstance(anchors, list) and 1 <= len(anchors) <= MAX_PER_ITEM,
                     "bounded explicit capability anchor roster required")
        for ident in anchors:
            capability._identifier(ident)
        gate.require(set(anchors) <= ids and len(set(anchors)) == len(anchors),
                     "unknown or duplicate selected capability anchor")
        linked += len(anchors)
        gate.require(linked <= MAX_LINKS, "requirement anchor link budget exceeded")
        used.update(anchors)
        prerequisites = row["prerequisites"]
        gate.require(isinstance(prerequisites, list) and len(prerequisites) <= MAX_PREREQUISITES,
                     "bounded explicit prerequisite roster required")
        for prerequisite in prerequisites:
            _ordinal(prerequisite, len(items))
            gate.require(prerequisite < n, "prerequisite must precede requirement in frozen order")
        gate.require(len(set(prerequisites)) == len(prerequisites), "duplicate prerequisite")
        result.append({
            **item, "evidence_route": row["evidence_route"], "capability_ids": list(anchors),
            "proposed_owner_role": _text(row["proposed_owner_role"], 128),
            "next_evidence": _text(row["next_evidence"], 2048),
            "prerequisite_ordinals": list(prerequisites),
            "prerequisite_requirement_ids": [items[p - 1]["requirement_id"] for p in prerequisites],
            "status": "open_independent_evidence_required",
            "owner_assigned": False, "requirement_satisfied": False,
            "implementation_authorized": False,
        })
    # Explicitly expose unreferenced capability rows. Do not silently drop
    # a new source capability or pretend every capability must satisfy an
    # issue requirement. The exact current handoff uses all 53.
    return result, sorted(ids - used)


def _counts(rows, key, categories):
    c = Counter(r[key] for r in rows)
    return {k: c[k] for k in categories}


def _packages(rows):
    by_stage = defaultdict(list)
    by_route = defaultdict(list)
    for row in rows:
        by_stage[row["stage"]].append(row)
        by_route[(row["stage"], row["evidence_route"])].append(row)
    packages = []
    for stage in STAGES:
        for route in ROUTES:
            group = by_route[(stage, route)]
            if not group:
                continue
            group_ids = {row["requirement_id"] for row in group}
            deps = sorted({d for row in group for d in row["prerequisite_requirement_ids"]
                           if d not in group_ids})
            packages.append({
                "stage": stage, "evidence_route": route,
                "requirement_ids": [row["requirement_id"] for row in group],
                "requirement_count": len(group),
                "external_package_prerequisite_ids": deps,
                "proposed_owner_roles": sorted({row["proposed_owner_role"] for row in group}),
                "stage_a_exit_required_for_later_implementation": stage != "A",
                "implementation_authorized": False, "child_issue_created": False,
            })
    gate.require(sum(p["requirement_count"] for p in packages) == len(rows),
                 "package requirement denominator differs")
    return packages


def capture(issue, issue_pin, routing, routing_pin, native_pin, *source_inputs, authorized=False):
    gate.require(authorized is True, "explicit private requirement handoff required")
    # Canonical native source replay, not trust in a caller-supplied report.
    native = source_review.capture(*source_inputs, authorized=True)
    same(native["sha256"], gate._digest(native_pin), "native capability replay commitment differs")
    payload = native["payload"]
    gate.require(all(payload[k] is False for k in source_review.FLAGS)
                 and payload["closed_requirement_count"] == 0,
                 "native source inventory claims unestablished authority")
    expanded, expanded_pin = source_inputs[3], source_inputs[4]
    same(payload["expanded_spec_sha256"], expanded_pin, "native expanded capability pin differs")
    items = checklist(issue, issue_pin)
    rows, unused = normalize_route(routing, routing_pin, items, expanded, expanded_pin)
    same(routing["candidate_checkout"], payload["candidate_checkout"], "routing candidate differs")
    spec = capability._pinned_spec(expanded, expanded_pin)
    index = defaultdict(list)
    for row in rows:
        for ident in row["capability_ids"]:
            index[ident].append(row["requirement_id"])
    reverse = [{"capability_id": row["id"], "stage": row["stage"],
                "requirement_ids": index[row["id"]],
                "linked_requirement_count": len(index[row["id"]]),
                "semantic_coverage_established": False}
               for row in spec["requirements"]]
    linked_count = sum(len(row["capability_ids"]) for row in rows)
    same(sum(r["linked_requirement_count"] for r in reverse), linked_count,
         "forward and reverse anchor denominators differ")
    packages = _packages(rows)
    report = gate.seal(REPORT, {
        "issue_observation_sha256": issue_pin, "routing_sha256": routing_pin,
        "native_capability_replay_sha256": native_pin,
        "expanded_capability_spec_sha256": expanded_pin,
        "candidate_checkout": payload["candidate_checkout"],
        "candidate_complete_tree_sha256": payload["candidate_tree_sha256"],
        "main_commit": payload["main_commit"],
        "main_tree_sha256": payload["main_tree_sha256"],
        "requirement_count": len(rows),
        "requirement_stage_counts": _counts(rows, "stage", STAGES),
        "next_evidence_route_counts": _counts(rows, "evidence_route", ROUTES),
        "capability_count": len(reverse),
        "linked_capability_count": len(reverse) - len(unused),
        "unlinked_capability_ids": unused,
        "requirement_capability_link_count": linked_count,
        "declared_prerequisite_link_count": sum(len(r["prerequisite_ordinals"]) for r in rows),
        "proposed_package_count": len(packages),
        "requirements_sha256": gate.digest(rows), "requirements": rows,
        "capability_reverse_index_sha256": gate.digest(reverse), "capability_reverse_index": reverse,
        "proposed_packages_sha256": gate.digest(packages), "proposed_packages": packages,
        "all_explicit_checklist_items_routed": True,
        "closed_requirement_count": 0, "assigned_owner_count": 0,
        "stage_a_exit_established": False,
        "private_custody_required": True, "independent_review_required": True,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(report)) <= gate.MAX_DOC_BYTES, "requirement handoff exceeds budget")
    return report


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private requirement handoff required")
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "requirement handoff does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capture", "verify"))
    parser.add_argument("--confirm-private-custody", action="store_true")
    for name in ("repository", "historical-spec", "historical-spec-sha256",
                 "expanded-spec", "expanded-spec-sha256", "observation",
                 "observation-sha256", "issue", "issue-sha256", "routing",
                 "routing-sha256", "native-capability-replay-sha256", "output"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--report")
    parser.add_argument("--report-sha256")
    a = parser.parse_args(argv)
    try:
        gate.require(a.confirm_private_custody, "explicit private requirement handoff required")
        protected = (a.repository, a.historical_spec, a.expanded_spec,
                     a.observation, a.issue, a.routing, a.report)
        out = private._target(a.output, *[x for x in protected if x is not None])
        source_inputs = (a.repository, gate.read_json(a.historical_spec), a.historical_spec_sha256,
                         gate.read_json(a.expanded_spec), a.expanded_spec_sha256,
                         gate.read_json(a.observation), a.observation_sha256)
        inputs = (gate.read_json(a.issue), a.issue_sha256, gate.read_json(a.routing),
                  a.routing_sha256, a.native_capability_replay_sha256, *source_inputs)
        if a.action == "capture":
            gate.require(a.report is None and a.report_sha256 is None,
                         "capture does not accept a report")
            result = capture(*inputs, authorized=True)
        else:
            gate.require(a.report and a.report_sha256, "retained report and independent pin required")
            result = verify(gate.read_json(a.report), a.report_sha256, *inputs, authorized=True)
        gate.write_json(out, result)
        print(result["sha256"])
    except (OSError, ValueError, KeyError, TypeError, RecursionError, UnicodeError):
        print("private provisional requirement handoff refused", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
