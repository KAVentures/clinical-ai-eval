"""Author explicit exact-entry resolution specifications from a pinned content plan.

This is a convenience adapter to the canonical multi-dependency content
gate. Operators specify each path, exact source side and evidence-basis
digest. The tool does not select source sides, infer precedence, approve
a resolution or modify the candidate. A chosen candidate entry is an
explicit specification, not proof that the entry is correct.
"""
from __future__ import annotations

import argparse
import sys

from . import issue160_dependency_branch_audit as audit
from . import issue160_integration_gate as gate
from . import issue160_multi_dependency_content as content
from . import issue160_private_combined_replay as bundle

SCHEMA = "issue160-multi-dependency-explicit-selection/1"
SIDES = ("reviewed_main", "candidate", "proposed", "fork", "absent", "explicit_entry")
FLAGS = (
    "resolution_choices_inferred",
    "evidence_basis_verified",
    "external_review_verified",
    "semantic_equivalence_established",
    "supersession_authorized",
    "clinical_validation",
    "merge_authorized",
    "deployment_authorized",
)
LIMITATIONS = (
    "Every selected path and source side is an explicit operator input.",
    "Proposal and fork selection require an exact dependency PR reference on that path.",
    "Explicit entries retain their exact Git mode, type and object identity.",
    "Basis digests are retained, not authenticated as approval or independent evidence.",
    "The canonical resolution gate rejects incomplete or incompatible specifications.",
    "This tool does not change candidate source, execute code, or authorize merge.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _choice(row, fmt):
    gate.fields(row, ("path", "side", "dependency_pr", "explicit_entry", "basis_sha256"))
    path = gate._path(row["path"])
    side = row["side"]
    gate.require(side in SIDES, "unsupported explicit source side")
    number = row["dependency_pr"]
    if side in ("proposed", "fork"):
        number = audit._number(number)
    else:
        gate.require(number is None, "dependency PR is only valid for a proposal or fork side")
    explicit = row["explicit_entry"]
    if side == "explicit_entry":
        gate.require(explicit is not None, "explicit entry requires a Git entry; use absent for deletion")
        explicit = gate._entry(explicit, fmt)
    else:
        gate.require(explicit is None, "explicit Git entry is only valid for explicit_entry side")
    return {
        "path": path, "side": side, "dependency_pr": number,
        "explicit_entry": explicit, "basis_sha256": gate._digest(row["basis_sha256"]),
    }


def _choices(spec, fmt):
    gate.fields(spec, ("choices",))
    values = spec["choices"]
    gate.require(isinstance(values, list) and len(values) <= gate.MAX_RESOLUTIONS,
                 "explicit source choice count exceeds budget")
    result = [_choice(row, fmt) for row in values]
    gate.require(len({row["path"] for row in result}) == len(result), "duplicate explicit source choice path")
    return sorted(result, key=lambda row: row["path"])


def _selected(row, main, candidate, proposals):
    path = row["path"]
    side = row["side"]
    if side == "reviewed_main":
        return main.get(path)
    if side == "candidate":
        return candidate.get(path)
    if side == "absent":
        return None
    if side == "explicit_entry":
        return row["explicit_entry"]
    matches = [ref for ref in proposals.get(path, []) if ref["dependency_pr"] == row["dependency_pr"]]
    gate.require(len(matches) == 1, "selected dependency has no exact proposal reference for path")
    ref = matches[0]
    return ref["proposed_entry"] if side == "proposed" else ref["fork_entry"]


def _project(plan, pin, choice_spec, native_inputs):
    repository, roster, roster_pin, retained, retained_pin = native_inputs
    p, provisional, candidate = content._replay(plan, pin, *native_inputs)
    choices = _choices(choice_spec, p["object_format"])
    git = gate.Git(repository)
    main = git.tree(p["reviewed_main_commit"])
    same(gate._tree_digest(main), p["reviewed_main_tree_sha256"], "reviewed main tree differs")
    proposals = {row["path"]: row["proposal_references"] for row in p["proposal_paths"]}
    # Restrict authoring to the exact accounting scope: unresolved
    # paths, changed proposal entries and actual candidate deviations.
    # A caller wishing to introduce a separate future integration edit
    # can use the lower-level native specification workflow explicitly.
    scope = set(p["required_resolution_paths"]) | set(proposals)
    scope.update(path for path in set(provisional) | set(candidate)
                 if provisional.get(path) != candidate.get(path))
    selections, rows = [], []
    for choice in choices:
        path = choice["path"]
        gate.require(path in scope, "selected path is outside frozen accounting scope")
        selected = _selected(choice, main, candidate, proposals)
        gate._entry(selected, p["object_format"])
        rows.append({"path": path, "expected": selected, "basis_sha256": choice["basis_sha256"]})
        selections.append({
            **choice,
            "selected_entry": selected,
            "reviewed_main_entry": main.get(path),
            "candidate_entry": candidate.get(path),
            "provisional_entry": provisional.get(path),
            "selected_entry_matches_candidate": selected == candidate.get(path),
            "required_resolution_path": path in p["required_resolution_paths"],
            "basis_approval_established": False,
        })
    # Reuse the native gate to validate full required-path coverage,
    # redundant edits and the exact resulting flat tree.
    spec = {"rows": rows}
    resolved, expected = content._freeze_resolutions(p, pin, provisional, spec)
    report = gate.seal(SCHEMA, {
        "plan_sha256": pin,
        "dependency_audit_sha256": p["dependency_audit_sha256"],
        "roster_sha256": p["roster_sha256"],
        "candidate_commit": p["candidate_commit"],
        "reviewed_main_commit": p["reviewed_main_commit"],
        "selection_count": len(selections),
        "selections": selections,
        "required_resolution_count": resolved["payload"]["required_resolution_count"],
        "explicit_integration_edit_count": resolved["payload"]["explicit_integration_edit_count"],
        "resolution_specification": spec,
        "resolution_sha256": resolved["sha256"],
        "resolution": resolved,
        "expected_tree_sha256": resolved["payload"]["expected_tree_sha256"],
        "all_selected_entries_match_candidate": all(row["selected_entry_matches_candidate"] for row in selections),
        "entire_expected_tree_matches_candidate": expected == candidate,
        "private_custody_required": True,
        "independent_review_required": True,
        **{key: False for key in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(report)) <= gate.MAX_DOC_BYTES, "explicit selection report exceeds budget")
    return report


def capture(plan, pin, choice_spec, *native_inputs, authorized=False):
    gate.require(authorized is True, "explicit private source selection authorization required")
    return _project(plan, pin, choice_spec, native_inputs)


def verify(report, report_pin, plan, pin, choice_spec, *native_inputs, authorized=False):
    gate.require(authorized is True, "explicit private source selection authorization required")
    gate.open_envelope(report, SCHEMA, report_pin)
    rebuilt = capture(plan, pin, choice_spec, *native_inputs, authorized=True)
    same(report, rebuilt, "explicit source selection does not reproduce")
    return rebuilt


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("capture", "verify", "export-resolution"):
        command = sub.add_parser(action)
        for key in ("repository", "roster", "roster-sha256", "audit", "audit-sha256",
                    "plan", "plan-sha256", "choices", "output"):
            command.add_argument("--" + key, required=True)
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
        if action != "capture":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        target = bundle._target(a.output, a.repository)
        args = (gate.read_json(a.plan), a.plan_sha256, gate.read_json(a.choices),
                a.repository, gate.read_json(a.roster), a.roster_sha256,
                gate.read_json(a.audit), a.audit_sha256)
        if a.action == "capture":
            result = capture(*args, authorized=a.confirm_private_custody)
        else:
            result = verify(gate.read_json(a.report), a.report_sha256, *args,
                            authorized=a.confirm_private_custody)
            if a.action == "export-resolution":
                result = result["payload"]["resolution"]
        gate.write_json(target, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Explicit source selection unavailable; no merge conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
