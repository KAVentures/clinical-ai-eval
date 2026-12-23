"""Declared lineage separation and exposure audit for citation research.

Reuses the canonical matched response cohort. This is an exact metadata
inventory check, not a contamination detector for model training data or
proof of genuine blinding. All identities are opaque commitments; the
operator must independently establish lineage, access records and time.
Unknown lineage or absent exposure evidence is never treated as clean.
"""
from __future__ import annotations

from collections import Counter, defaultdict

from . import citation_applicability as qual
from . import citation_applicability_cohort as cohort

DESIGN = "citation-research-separation-design/1"
REPORT = "citation-research-separation-report/1"
PARTITIONS = ("construction", "development", "calibration", "qualification", "external")
PROTECTED = frozenset(("qualification", "external"))
LINEAGES = ("patient", "encounter", "source_document", "source_family", "case_template")
ACCESS = ("construction", "prompt_development", "policy_training", "calibration",
          "reference_review", "qualification_execution", "external_execution")
MAX_LINKS = 100
MAX_ACTORS = 32
MAX_ACCESS = 10000
MAX_EXAMPLES = 20


def _pin_list(values):
    result = qual.array(values, MAX_LINKS)
    for value in result:
        qual.digest(value)
    qual.require(len(set(result)) == len(result), "duplicate lineage commitment")
    return result


def _lineage(row):
    qual.fields(row, ("status", "commitments", "basis_sha256"))
    qual.require(row["status"] in ("declared_complete", "unknown", "not_applicable"),
                 "invalid lineage status")
    values = _pin_list(row["commitments"])
    qual.digest(row["basis_sha256"])
    if row["status"] == "declared_complete":
        qual.require(bool(values), "complete lineage needs commitments")
    if row["status"] == "not_applicable":
        qual.require(not values, "not-applicable lineage cannot contain commitments")
    return values


def _actors(rows):
    out = {}
    identities = set()
    for row in qual.array(rows, MAX_ACTORS, 1):
        qual.fields(row, ("actor_id", "identity_sha256", "role", "role_basis_sha256"))
        ident = qual.token(row["actor_id"])
        identity = qual.digest(row["identity_sha256"])
        qual.require(ident not in out and identity not in identities,
                     "duplicate declared actor identity")
        identities.add(identity)
        qual.require(row["role"] in ACCESS, "invalid declared access role")
        qual.digest(row["role_basis_sha256"])
        out[ident] = row
    return out


def _validate(cohort_design, cohort_pin, spec):
    _, _, units = cohort._open_design(cohort_design, cohort_pin)
    qual.fields(spec, ("protocol_sha256", "lineage_policy_sha256", "access_policy_sha256",
                       "partition_lock_on", "qualification_not_before", "units", "actors",
                       "research_only"))
    qual.require(spec["research_only"] is True, "research-only separation required")
    for field in ("protocol_sha256", "lineage_policy_sha256", "access_policy_sha256"):
        qual.digest(spec[field])
    locked = qual._day(spec["partition_lock_on"])
    start = qual._day(spec["qualification_not_before"])
    qual.require(locked < start, "qualification must start after declared partition lock")
    indexed = {}
    for row in qual.array(spec["units"], cohort.MAX_UNITS):
        qual.fields(row, ("unit_id", "partition", "partition_basis_sha256", "lineage"))
        ident = qual.token(row["unit_id"])
        qual.require(ident in units and ident not in indexed, "unknown or duplicate split unit")
        qual.require(row["partition"] in PARTITIONS, "invalid partition")
        qual.digest(row["partition_basis_sha256"])
        qual.fields(row["lineage"], LINEAGES)
        for dimension in LINEAGES:
            _lineage(row["lineage"][dimension])
        indexed[ident] = row
    qual.require(set(indexed) == set(units), "split must cover exact cohort unit roster")
    # Require both a protected partition and at least one development partition;
    # empty qualification or a test-only roster cannot claim split coverage.
    present = {row["partition"] for row in indexed.values()}
    qual.require("qualification" in present and bool(present - PROTECTED),
                 "qualification and nonprotected partitions required")
    return units, indexed, _actors(spec["actors"])


def freeze(cohort_design, cohort_pin, spec):
    """Freeze the complete declared unit partition and actor inventories."""
    _validate(cohort_design, cohort_pin, spec)
    return qual.seal(DESIGN, {"cohort_design_sha256": cohort_pin, "spec": spec})


def _open(cohort_design, cohort_pin, design, design_pin):
    p = qual.open_envelope(design, DESIGN, design_pin)
    qual.fields(p, ("cohort_design_sha256", "spec"))
    rebuilt = freeze(cohort_design, cohort_pin, p["spec"])
    qual.require(qual.canonical(rebuilt) == qual.canonical(design), "separation design does not replay")
    units, rows, actors = _validate(cohort_design, cohort_pin, p["spec"])
    return p["spec"], units, rows, actors


def _collisions(units, rows):
    """Index by exact identities within dimension, never conflate dimensions."""
    index = defaultdict(set)
    for ident, unit in units.items():
        index["cohort_group", unit["group_id"]].add(ident)
        index["exact_input", unit["input_sha256"]].add(ident)
        for dim in LINEAGES:
            for value in rows[ident]["lineage"][dim]["commitments"]:
                index[dim, value].add(ident)
    counts = Counter()
    affected = set()
    examples = []
    for (dimension, _), ids in sorted(index.items()):
        partitions = {rows[ident]["partition"] for ident in ids}
        if len(partitions) < 2:
            continue
        protected = bool(partitions & PROTECTED)
        kind = "protected_cross_partition" if protected else "development_cross_partition"
        counts[dimension, kind] += 1
        affected.update(ids if protected else ())
        if len(examples) < MAX_EXAMPLES:
            # Do not expose the original lineage commitment in the summary.
            examples.append({"dimension": dimension, "kind": kind,
                             "partition_names": sorted(partitions),
                             "affected_unit_count": len(ids)})
    dimensions = ("cohort_group", "exact_input", *LINEAGES)
    return {
        "collision_counts": [{"dimension": dim, "protected_cross_partition_count":
                              counts[dim, "protected_cross_partition"],
                              "development_cross_partition_count":
                              counts[dim, "development_cross_partition"]}
                             for dim in dimensions],
        "protected_collision_count": sum(v for (_, kind), v in counts.items()
                                         if kind == "protected_cross_partition"),
        "affected_protected_unit_count": sum(rows[i]["partition"] in PROTECTED for i in affected),
        "collision_examples": examples,
        "examples_truncated": sum(counts.values()) > len(examples),
    }


def _access_inventory(actors, rows, entries):
    result = {}
    for row in qual.array(entries, MAX_ACCESS):
        qual.fields(row, ("access_id", "actor_id", "unit_id", "purpose", "accessed_on",
                          "evidence_sha256"))
        ident = qual.token(row["access_id"])
        actor = qual.token(row["actor_id"])
        unit = qual.token(row["unit_id"])
        qual.require(ident not in result and actor in actors and unit in rows,
                     "unknown or duplicate access record")
        qual.require(row["purpose"] in ACCESS, "unknown access purpose")
        qual._day(row["accessed_on"])
        qual.digest(row["evidence_sha256"])
        result[ident] = row
    return result


def _attestations(actors, inventory, attestations):
    out = {}
    by_actor = Counter(row["actor_id"] for row in inventory.values())
    for row in qual.array(attestations, MAX_ACTORS):
        qual.fields(row, ("actor_id", "status", "entry_count", "inventory_sha256",
                          "basis_sha256", "through_on"))
        ident = qual.token(row["actor_id"])
        qual.require(ident in actors and ident not in out, "unknown or duplicate access attestation")
        qual.require(row["status"] in ("declared_complete", "incomplete", "unknown"),
                     "invalid access completeness")
        qual.integer(row["entry_count"], 0, MAX_ACCESS)
        qual.require(row["entry_count"] == by_actor[ident], "access attestation count mismatch")
        qual.digest(row["basis_sha256"])
        qual._day(row["through_on"])
        expected = access_inventory_sha256(ident, list(inventory.values()))
        qual.require(qual.digest(row["inventory_sha256"]) == expected,
                     "attested access inventory differs")
        out[ident] = row
    return out


def access_inventory_sha256(actor, entries):
    """Commit to the exact supplied access rows for a declared actor."""
    qual.token(actor)
    rows = sorted((row for row in entries if row["actor_id"] == actor),
                  key=lambda r: r["access_id"])
    return qual.hash_value("citation-separation-access-inventory/1", rows)


def _allowed(purpose, partition):
    if purpose == "construction":
        return partition == "construction"
    if purpose in ("prompt_development", "policy_training"):
        return partition in ("construction", "development")
    if purpose == "calibration":
        return partition == "calibration"
    if purpose == "qualification_execution":
        return partition == "qualification"
    if purpose == "external_execution":
        return partition == "external"
    return purpose == "reference_review"


def report(cohort_design, cohort_pin, design, design_pin, entries, attestations, as_of):
    """Audit supplied access and lineage metadata against a frozen split.

    Even a complete declared inventory with zero exact collisions is not
    evidence that a provider never trained on a benchmark or that real
    clinical assessors were blind. No reference or qualification is promoted.
    """
    spec, units, rows, actors = _open(cohort_design, cohort_pin, design, design_pin)
    cutoff = qual._day(as_of)
    start = qual._day(spec["qualification_not_before"])
    qual.require(cutoff >= start, "audit cutoff precedes qualification start")
    inventory = _access_inventory(actors, rows, entries)
    attested = _attestations(actors, inventory, attestations)
    violations = Counter()
    affected = set()
    for row in inventory.values():
        day = qual._day(row["accessed_on"])
        qual.require(day <= cutoff, "access record after audit cutoff")
        actor = actors[row["actor_id"]]
        unit = rows[row["unit_id"]]
        partition = unit["partition"]
        reasons = []
        if row["purpose"] != actor["role"]:
            reasons.append("actor_role_mismatch")
        if not _allowed(row["purpose"], partition):
            reasons.append("partition_purpose_mismatch")
        if partition in PROTECTED and day < start:
            reasons.append("protected_access_before_start")
        if reasons:
            for reason in reasons:
                violations[reason] += 1
            if partition in PROTECTED:
                affected.add(row["unit_id"])
    complete_actors = {
        ident for ident, row in attested.items()
        if row["status"] == "declared_complete" and qual._day(row["through_on"]) == cutoff
    }
    for ident, row in attested.items():
        through = qual._day(row["through_on"])
        qual.require(through <= cutoff, "access attestation beyond audit cutoff")
        qual.require(all(qual._day(entry["accessed_on"]) <= through
                         for entry in inventory.values() if entry["actor_id"] == ident),
                     "access record later than attested inventory")
    lineage_counts = Counter((dim, row["lineage"][dim]["status"])
                             for row in rows.values() for dim in LINEAGES)
    unknown_protected = sum(any(row["lineage"][dim]["status"] == "unknown" for dim in LINEAGES)
                            for row in rows.values() if row["partition"] in PROTECTED)
    collisions = _collisions(units, rows)
    # Exact overlaps across protected splits are deliberately conservative,
    # even where a public guideline shared between cases could be permissible.
    # An exception requires a new separately governed protocol, not suppression.
    no_detected = not collisions["protected_collision_count"] and not violations
    metadata_complete = len(complete_actors) == len(actors) and not any(
        row["lineage"][dim]["status"] == "unknown" for row in rows.values() for dim in LINEAGES)
    partition_counts = Counter(row["partition"] for row in rows.values())
    return qual.seal(REPORT, {
        "cohort_design_sha256": cohort_pin, "separation_design_sha256": design_pin,
        "as_of": as_of,
        "access_inventory_sha256": qual.hash_value("citation-separation-all-access/1",
                                                   [inventory[k] for k in sorted(inventory)]),
        "attestation_inventory_sha256": qual.hash_value("citation-separation-attestations/1",
                                                        [attested[k] for k in sorted(attested)]),
        "partition_counts": {p: partition_counts[p] for p in PARTITIONS},
        "lineage_status_counts": [{"dimension": dim, "status": state,
                                   "count": lineage_counts[dim, state]}
                                  for dim in LINEAGES
                                  for state in ("declared_complete", "unknown", "not_applicable")],
        "protected_units_with_unknown_lineage": unknown_protected,
        "declared_actor_count": len(actors),
        "actors_with_declared_complete_current_access_inventory": len(complete_actors),
        "access_entry_count": len(inventory),
        "access_violation_counts": dict(sorted(violations.items())),
        "protected_units_with_detected_access_violation": len(affected),
        "exact_lineage_collision_diagnostics": collisions,
        "no_detected_metadata_violation": no_detected,
        "declared_metadata_complete": metadata_complete,
        "declared_metadata_checks_clear": no_detected and metadata_complete,
        "actual_access_log_completeness_verified": False,
        "actual_lineage_independently_verified": False,
        "provider_training_contamination_excluded": False,
        "reviewer_blinding_verified": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
        "limitations": [
            "The audit only checks supplied commitments and declared access records.",
            "Exact lineage collisions are conservative; undetected semantic duplicates remain possible.",
            "A declared complete access log is not independently authenticated.",
            "No clinical qualification or absence of training contamination is established.",
        ],
    })


def verify(cohort_design, cohort_pin, design, design_pin, entries, attestations, as_of,
           receipt, receipt_pin):
    qual.open_envelope(receipt, REPORT, receipt_pin)
    rebuilt = report(cohort_design, cohort_pin, design, design_pin, entries, attestations, as_of)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt), "separation audit does not replay")
    return rebuilt
