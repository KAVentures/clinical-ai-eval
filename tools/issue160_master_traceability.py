"""Join every frozen issue #160 checklist item to the existing capability inventory.

This is a developer-proposed review map, not an independent finding of coverage.
The canonical capability gate remains responsible for Git source observations.
No candidate code is executed, no reference is changed, and no gate is closed.
"""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import sys

if __package__:
    from . import issue160_capability_gate as cap
    from . import issue160_integration_gate as gate
else:
    import issue160_capability_gate as cap
    import issue160_integration_gate as gate

CHECKLIST = "issue160-master-checklist/1"
MAPPING = "issue160-master-requirement-map/1"
REPORT = "issue160-master-traceability-report/1"
MAX_REQUIREMENTS = 256
MAX_LINKS = 36
KINDS = ("candidate_anchors", "external_dependency", "process_gate", "unmapped_gap")
LOCATIONS = ("same_selected_source", "candidate_changed_source", "candidate_only_source",
             "base_only_source", "unavailable_both", "wrong_type")
ROW_STATES = ("no_selected_source_anchors", "selected_anchors_unavailable",
              "selected_anchors_present_on_base_and_candidate", "selected_anchors_present_with_candidate_changes")
FLAGS = ("requirement_semantics_independently_reviewed", "requirements_fully_implemented",
         "full_integration_tests_verified", "scientific_maturity_established", "clinical_validation",
         "external_governance_established", "security_qualification_established", "merge_authorized",
         "deployment_authorized")


def require(condition, message):
    gate.require(condition, message)


def same(a, b, message):
    require(gate.canonical(a) == gate.canonical(b), message)


def text(value, maximum=4000):
    require(isinstance(value, str) and 0 < len(value) <= maximum and value == value.strip()
            and all(ord(c) >= 32 and ord(c) != 127 for c in value), "bounded single-line text required")
    return value


def identifier(value):
    require(isinstance(value, str) and len(value) == 4 and value[0] == "r"
            and all("0" <= c <= "9" for c in value[1:]) and value != "r000", "invalid requirement ID")
    return value


def roster(value, maximum, minimum=0):
    require(isinstance(value, list) and minimum <= len(value) <= maximum, "bounded roster required")
    return value


def checklist(document):
    gate.fields(document, ("schema", "issue", "source_url", "source_updated_at", "requirements"))
    require(document["schema"] == CHECKLIST and type(document["issue"]) is int and document["issue"] == 160,
            "unsupported checklist scope")
    require(document["source_url"] == "https://github.com/KAVentures/clinical-ai-eval/issues/160", "wrong issue source")
    updated = text(document["source_updated_at"], 64)
    rows = []
    for number, item in enumerate(roster(document["requirements"], MAX_REQUIREMENTS, 1), 1):
        gate.fields(item, ("id", "section", "text"))
        require(identifier(item["id"]) == "r%03d" % number, "checklist IDs must follow original order")
        rows.append({"id": item["id"], "section": text(item["section"], 300), "text": text(item["text"])})
    return {"schema": CHECKLIST, "issue": 160, "source_url": document["source_url"],
            "source_updated_at": updated, "requirements": rows}


def pin_checklist(document):
    return gate.digest(checklist(document))


def _pinned_checklist(document, pin):
    normalized = checklist(document)
    same(gate.digest(normalized), gate._digest(pin), "independent checklist pin differs")
    return normalized


def _unique_ids(values, known, maximum, check):
    result = [check(v) for v in roster(values, maximum)]
    require(len(set(result)) == len(result) and set(result) <= known, "unknown or duplicate reference")
    return sorted(result)


def _acyclic(rows):
    """Check declared prerequisite graph without requiring numeric ID ordering."""
    dependencies = {r["id"]: set(r["prerequisites"]) for r in rows}
    resolved = set()
    while dependencies:
        ready = {key for key, values in dependencies.items() if values <= resolved}
        require(bool(ready), "cyclic requirement prerequisites")
        resolved.update(ready)
        for key in ready:
            del dependencies[key]


def normalize_map(document, frozen_checklist, checklist_pin, capability_spec, capability_pin):
    original = _pinned_checklist(frozen_checklist, checklist_pin)
    capabilities = cap._pinned_spec(capability_spec, capability_pin)
    gate.fields(document, ("schema", "checklist_sha256", "capability_spec_sha256", "scope_note", "rows"))
    require(document["schema"] == MAPPING, "unsupported requirement mapping")
    same(document["checklist_sha256"], checklist_pin, "mapping checklist scope differs")
    same(document["capability_spec_sha256"], capability_pin, "mapping capability scope differs")
    ids = {r["id"] for r in original["requirements"]}
    known = {r["id"] for r in capabilities["requirements"]}
    rows = []
    seen = set()
    for row in roster(document["rows"], MAX_REQUIREMENTS, 1):
        gate.fields(row, ("id", "kind", "capabilities", "prerequisites", "owner_role_proposed", "workflow",
                          "remaining_gap"))
        ident = identifier(row["id"])
        require(ident in ids and ident not in seen and row["kind"] in KINDS, "invalid or duplicate requirement map row")
        seen.add(ident)
        links = _unique_ids(row["capabilities"], known, MAX_LINKS, cap._identifier)
        prerequisites = _unique_ids(row["prerequisites"], ids, MAX_REQUIREMENTS, identifier)
        require(ident not in prerequisites, "self prerequisite refused")
        require(row["kind"] != "candidate_anchors" or bool(links), "candidate row requires capability links")
        require(row["kind"] != "unmapped_gap" or not links, "unmapped row cannot claim source links")
        rows.append({"id": ident, "kind": row["kind"], "capabilities": links, "prerequisites": prerequisites,
                     "owner_role_proposed": text(row["owner_role_proposed"], 128),
                     "workflow": text(row["workflow"], 500), "remaining_gap": text(row["remaining_gap"], 2000)})
    require(seen == ids, "mapping must address every frozen checklist requirement exactly once")
    rows.sort(key=lambda r: r["id"])
    _acyclic(rows)
    return {"schema": MAPPING, "checklist_sha256": checklist_pin, "capability_spec_sha256": capability_pin,
            "scope_note": text(document["scope_note"], 2000), "rows": rows}


def pin_map(document, frozen_checklist, checklist_pin, capability_spec, capability_pin):
    return gate.digest(normalize_map(document, frozen_checklist, checklist_pin, capability_spec, capability_pin))


def _location(base, candidate):
    if base["state"] == "wrong_type" or candidate["state"] == "wrong_type":
        return "wrong_type"
    if base["state"] == candidate["state"] == "missing":
        return "unavailable_both"
    if base["state"] == "missing":
        return "candidate_only_source"
    if candidate["state"] == "missing":
        return "base_only_source"
    return "same_selected_source" if base["entry"] == candidate["entry"] else "candidate_changed_source"


def _counts(rows, key, categories):
    counts = Counter(row[key] for row in rows)
    require(set(counts) <= set(categories), "unexpected traceability state")
    return {k: counts[k] for k in categories}


def project(original, mapping, base_snapshot, candidate_snapshot):
    """Pure projection of exact source snapshots; never a source qualification."""
    b, c = base_snapshot["payload"], candidate_snapshot["payload"]
    same(b["spec_sha256"], mapping["capability_spec_sha256"], "base capability spec differs")
    same(c["spec_sha256"], mapping["capability_spec_sha256"], "candidate capability spec differs")
    br = {r["id"]: r for r in b["requirements"]}
    cr = {r["id"]: r for r in c["requirements"]}
    same(sorted(br), sorted(cr), "capability snapshot rosters differ")
    by_id = {r["id"]: r for r in mapping["rows"]}
    results = []
    all_paths = {}
    for requirement in original["requirements"]:
        ident = requirement["id"]
        row = by_id[ident]
        linked = []
        paths = {}
        for link in row["capabilities"]:
            a, z = br[link], cr[link]
            linked.append({"id": link, "base_state": a["state"], "candidate_state": z["state"],
                           "gate_categories": z["gate_categories"]})
            am = {item["path"]: item for item in a["artifacts"]}
            zm = {item["path"]: item for item in z["artifacts"]}
            same(sorted(am), sorted(zm), "selected source rosters differ")
            for path, before in am.items():
                after = zm[path]
                same(before["kind"], after["kind"], "selected source kinds differ")
                record = {"path": path, "kind": before["kind"], "base_entry": before["entry"],
                          "candidate_entry": after["entry"], "base_state": before["state"],
                          "candidate_state": after["state"], "location": _location(before, after)}
                if path in all_paths:
                    same(all_paths[path], record, "shared source observation inconsistent")
                all_paths[path] = record
                paths[path] = record
        selected = sorted(paths.values(), key=lambda p: p["path"])
        if not selected:
            state = "no_selected_source_anchors"
        elif any(item["candidate_state"] != "present" for item in selected):
            state = "selected_anchors_unavailable"
        elif all(item["location"] == "same_selected_source" for item in selected):
            state = "selected_anchors_present_on_base_and_candidate"
        else:
            state = "selected_anchors_present_with_candidate_changes"
        results.append({**requirement, **row, "linked_capabilities": linked,
                        "source_state": state, "selected_paths": [p["path"] for p in selected],
                        "source_location_counts": _counts(selected, "location", LOCATIONS),
                        "test_anchors_on_candidate": [p["path"] for p in selected
                                                      if p["kind"] == "test" and p["candidate_state"] == "present"],
                        "software_maturity": "not_established_by_source_traceability",
                        "scientific_maturity": "not_established_by_source_traceability",
                        "requirement_closed": False})
    return {"requirements": results, "requirement_count": len(results),
            "mapping_kind_counts": _counts(results, "kind", KINDS),
            "source_state_counts": _counts(results, "source_state", ROW_STATES),
            "unique_selected_artifacts": [all_paths[p] for p in sorted(all_paths)],
            "selected_artifact_reference_count": sum(len(r["selected_paths"]) for r in results),
            "closed_requirement_count": 0, **{k: False for k in FLAGS}}


def capture(repository, base, candidate, original, original_pin, mapping, mapping_pin, spec, spec_pin):
    original = _pinned_checklist(original, original_pin)
    normalized = normalize_map(mapping, original, original_pin, spec, spec_pin)
    same(gate.digest(normalized), gate._digest(mapping_pin), "independent requirement mapping pin differs")
    git = gate.Git(repository)
    base, candidate = git.commit(base), git.commit(candidate)
    require(git.ancestor(base, candidate), "candidate does not descend from exact reviewed base")
    before = cap.capture(repository, base, spec, spec_pin)
    after = cap.capture(repository, candidate, spec, spec_pin)
    result = gate.seal(REPORT, {"issue": 160, "checklist_sha256": original_pin, "mapping_sha256": mapping_pin,
                               "capability_spec_sha256": spec_pin, "base_commit": base, "candidate_commit": candidate,
                               "base_snapshot_sha256": before["sha256"], "candidate_snapshot_sha256": after["sha256"],
                               "base_tree_sha256": before["payload"]["complete_tree_sha256"],
                               "candidate_tree_sha256": after["payload"]["complete_tree_sha256"],
                               "mapping_scope_note": normalized["scope_note"],
                               **project(original, normalized, before, after)})
    require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "traceability report exceeds limit")
    return result


def verify(report, report_pin, *args):
    gate.open_envelope(report, REPORT, report_pin)
    observed = capture(*args)
    same(report, observed, "traceability report differs from independently pinned replay")
    return observed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    p = commands.add_parser("pin-checklist")
    p.add_argument("--checklist", required=True)
    for action in ("pin-map", "capture", "verify"):
        p = commands.add_parser(action)
        for name in ("checklist", "checklist-sha256", "mapping", "spec", "spec-sha256"):
            p.add_argument("--" + name, required=True)
        if action != "pin-map":
            for name in ("mapping-sha256", "repository", "base", "candidate", "output"):
                p.add_argument("--" + name, required=True)
        if action == "verify":
            p.add_argument("--report", required=True)
            p.add_argument("--report-sha256", required=True)
    a = parser.parse_args(argv)
    try:
        original = gate.read_json(a.checklist)
        if a.action == "pin-checklist":
            print(pin_checklist(original))
            return 0
        mapping, spec = gate.read_json(a.mapping), gate.read_json(a.spec)
        if a.action == "pin-map":
            print(pin_map(mapping, original, a.checklist_sha256, spec, a.spec_sha256))
            return 0
        root = Path(a.repository).resolve(strict=True)
        output = Path(a.output).resolve()
        require(output != root and root not in output.parents, "write report outside reviewed repository")
        args = (a.repository, a.base, a.candidate, original, a.checklist_sha256,
                mapping, a.mapping_sha256, spec, a.spec_sha256)
        result = verify(gate.read_json(a.report), a.report_sha256, *args) if a.action == "verify" else capture(*args)
        gate.write_json(a.output, result)
        print(result["sha256"])
        return 0  # Receipt generation/replay only, even when every requirement remains open.
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Master requirement evidence unavailable; no qualification conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
