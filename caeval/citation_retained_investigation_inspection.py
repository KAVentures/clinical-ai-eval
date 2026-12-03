"""Declared inspection records for an explicitly selected research worklist.

This is not clinical review, approval, remediation, a database or an
identity provider. An inspection record binds a declared operator,
assignment, finding fingerprint and evidence commitment to one immutable
worklist. Missing records are preserved. A subsequent inspection cannot
alter the original finding, reference, or evaluator artifact.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_retained_investigation_worklist as work

DESIGN = "citation-investigation-inspection-design/1"
RECEIPT = "citation-investigation-inspection-report/1"
PACKET = "citation-investigation-inspection-packet/1"
STATES = ("inspected", "investigation_required", "unable_to_inspect")
MAX_ACTORS = 32
MAX_ASSIGNMENTS = work.MAX_WORKLIST_ITEMS


def _index(rows, fields, key, limit):
    result = {}
    for row in qual.array(rows, limit):
        qual.fields(row, fields)
        ident = key(row)
        qual.require(ident not in result, "duplicate inspection roster row")
        result[ident] = row
    return result


def _actor_id(row):
    return qual.token(row["actor_id"])


def _finding_id(row):
    return qual.digest(row["finding_id"])


def _spec(spec, worklist):
    qual.fields(spec, ("protocol_sha256", "actors", "assignments", "research_only"))
    qual.require(spec["research_only"] is True, "research-only inspection required")
    qual.digest(spec["protocol_sha256"])
    actors = _index(spec["actors"], ("actor_id", "identity_sha256", "role_basis_sha256"),
                    _actor_id, MAX_ACTORS)
    identities = set()
    for row in actors.values():
        ident = qual.digest(row["identity_sha256"])
        qual.digest(row["role_basis_sha256"])
        qual.require(ident not in identities, "duplicate declared inspector identity")
        identities.add(ident)
    assignments = _index(spec["assignments"], ("finding_id", "actor_id", "assignment_basis_sha256"),
                         _finding_id, MAX_ASSIGNMENTS)
    entries = {row["finding_id"]: row for row in worklist["payload"]["selected_entries"]}
    qual.require(set(assignments) == set(entries), "inspection assignment must cover selected roster")
    for row in assignments.values():
        qual.require(qual.token(row["actor_id"]) in actors, "unknown declared inspector")
        qual.digest(row["assignment_basis_sha256"])
    return actors, assignments, entries


def _freeze(verified, worklist, spec):
    actors, assignments, entries = _spec(spec, worklist)
    return qual.seal(DESIGN, {
        "inventory_sha256": verified["sha256"], "worklist_sha256": worklist["sha256"],
        "spec": spec, "selected_finding_count": len(entries),
        "actor_count": len(actors), "assignment_count": len(assignments),
        "actual_inspector_identity_authenticated": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
    })


def _verified_worklist(common, snapshot, receipt, receipt_pin, scoped, audit):
    verified = work._verified(common, snapshot, scoped, audit)
    work._check_worklist(verified, receipt, receipt_pin)
    return verified


def freeze(common, snapshot, worklist, worklist_pin, spec, *, scoped=False, audit=()):
    verified = _verified_worklist(common, snapshot, worklist, worklist_pin, scoped, audit)
    return _freeze(verified, worklist, spec)


def _open(verified, worklist, design, design_pin):
    p = qual.open_envelope(design, DESIGN, design_pin)
    rebuilt = _freeze(verified, worklist, p["spec"])
    qual.require(qual.canonical(rebuilt) == qual.canonical(design),
                 "inspection design does not replay")
    return _spec(p["spec"], worklist)


def _packet(verified, worklist, design, design_pin, actor_id, page_index):
    actors, assignments, entries = _open(verified, worklist, design, design_pin)
    qual.require(qual.token(actor_id) in actors, "unknown declared inspector")
    page = work._page(verified, worklist, worklist["sha256"], page_index)
    return _packet_from_page(worklist, design_pin, actor_id, page, assignments)


def _packet_from_page(worklist, design_pin, actor_id, page, assignments):
    rows = [row for row in page["payload"]["findings"]
            if assignments[row["finding_id"]]["actor_id"] == actor_id]
    return qual.seal(PACKET, {
        "inspection_design_sha256": design_pin, "worklist_sha256": worklist["sha256"],
        "page_sha256": page["sha256"], "page_index": page["payload"]["page_index"], "actor_id": actor_id,
        "assignments": [{"finding": row,
                         "assignment_basis_sha256": assignments[row["finding_id"]]["assignment_basis_sha256"]}
                        for row in rows],
        "actual_inspector_identity_authenticated": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
        "classification": "restricted_research_metadata",
    })


def packet(common, snapshot, worklist, worklist_pin, design, design_pin, actor_id, page_index,
           *, scoped=False, audit=()):
    verified = _verified_worklist(common, snapshot, worklist, worklist_pin, scoped, audit)
    return _packet(verified, worklist, design, design_pin, actor_id, page_index)


def _records(rows, actors, assignments, entries, packets):
    result = _index(rows, ("finding_id", "fingerprint_sha256", "actor_id", "packet_sha256",
                           "status", "basis_sha256"), _finding_id, MAX_ASSIGNMENTS)
    qual.require(set(result) <= set(assignments), "inspection record outside assigned roster")
    for ident, row in result.items():
        actor = qual.token(row["actor_id"])
        qual.require(actor in actors and actor == assignments[ident]["actor_id"],
                     "inspection actor differs from declared assignment")
        qual.require(qual.digest(row["fingerprint_sha256"]) == entries[ident]["fingerprint_sha256"],
                     "inspection finding fingerprint differs")
        qual.require(qual.digest(row["packet_sha256"]) == packets[ident],
                     "inspection packet differs")
        qual.require(isinstance(row["status"], str) and row["status"] in STATES,
                     "unknown inspection status")
        qual.digest(row["basis_sha256"])
    return result


def _packet_pins(verified, worklist, design, design_pin, assignments):
    p = worklist["payload"]
    pins = {}
    # Generate only the actor/page packets that have assigned items.
    # This avoids generating all actors for every page, including empty
    # packets, and keeps the complete original assignment denominator.
    all_rows = work._findings(work._views(verified)[p["spec"]["partition"]])
    for page in p["pages"]:
        physical = work._page_from_verified(verified, p, worklist["sha256"], page["page_index"], all_rows)
        entries = p["selected_entries"][page["start"]:page["stop"]]
        actor_ids = sorted({assignments[row["finding_id"]]["actor_id"] for row in entries})
        for actor in actor_ids:
            receipt = _packet_from_page(worklist, design_pin, actor, physical, assignments)
            for item in receipt["payload"]["assignments"]:
                ident = item["finding"]["finding_id"]
                qual.require(ident not in pins, "finding appears in multiple inspection packets")
                pins[ident] = receipt["sha256"]
    qual.require(set(pins) == set(assignments), "inspection packet roster differs")
    return pins


def _report(verified, worklist, design, design_pin, rows):
    actors, assignments, entries = _open(verified, worklist, design, design_pin)
    pins = _packet_pins(verified, worklist, design, design_pin, assignments)
    records = _records(rows, actors, assignments, entries, pins)
    counts = Counter()
    by_actor = {ident: Counter() for ident in actors}
    details = []
    for ident, assignment in sorted(assignments.items()):
        actor = assignment["actor_id"]
        row = records.get(ident)
        status = "not_supplied" if row is None else row["status"]
        counts[status] += 1
        by_actor[actor][status] += 1
        details.append({
            "finding_id": ident, "fingerprint_sha256": entries[ident]["fingerprint_sha256"],
            "actor_id": actor, "expected_packet_sha256": pins[ident],
            "record_status": status, "basis_sha256": None if row is None else row["basis_sha256"],
            "record_sha256": None if row is None else qual.hash_value(RECEIPT, row),
        })
    labels = (*STATES, "not_supplied")
    qual.require(sum(counts.values()) == len(assignments), "inspection record denominator differs")
    return qual.seal(RECEIPT, {
        "inventory_sha256": verified["sha256"], "worklist_sha256": worklist["sha256"],
        "inspection_design_sha256": design_pin,
        "selected_finding_count": len(assignments), "supplied_record_count": len(records),
        "status_counts": {s: counts[s] for s in labels},
        "by_actor": [{"actor_id": ident, "assigned_finding_count": sum(by_actor[ident].values()),
                      "status_counts": {s: by_actor[ident][s] for s in labels}}
                     for ident in sorted(actors)],
        "records": details, "all_assigned_records_supplied": len(records) == len(assignments),
        "actual_inspection_verified": False, "actual_inspector_identity_authenticated": False,
        "finding_closed": False, "actual_remediation_performed": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
        "classification": "restricted_research_metadata",
        "limitations": [
            "An inspection status is a declared administrative research record, not physician adjudication.",
            "A record binds an independently retained evidence commitment but does not authenticate its contents.",
            "Neither a supplied record nor an inspected status closes a finding or changes the original evidence.",
            "Unselected findings remain outside the inspection denominator.",
        ],
    })


def report(common, snapshot, worklist, worklist_pin, design, design_pin, rows,
           *, scoped=False, audit=()):
    verified = _verified_worklist(common, snapshot, worklist, worklist_pin, scoped, audit)
    return _report(verified, worklist, design, design_pin, rows)


def verify(common, snapshot, worklist, worklist_pin, design, design_pin, rows, receipt, receipt_pin,
           *, scoped=False, audit=()):
    qual.open_envelope(receipt, RECEIPT, receipt_pin)
    rebuilt = report(common, snapshot, worklist, worklist_pin, design, design_pin, rows,
                     scoped=scoped, audit=audit)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt), "inspection report does not replay")
    return rebuilt
