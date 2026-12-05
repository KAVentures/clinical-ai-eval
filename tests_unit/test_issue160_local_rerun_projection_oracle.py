"""Model checks for the minimized private rerun preflight projections.

The production caller validates the original envelopes and response before
these projection helpers. The synthetic rows below exercise accounting,
deduplication and data minimization only, never native replay or execution.
"""
from __future__ import annotations

import copy
import hashlib
import random

import pytest

from tools import issue160_ci_pytest_matrix as tested
from tools import issue160_integration_gate as gate
from tools import issue160_local_rerun_batch as batch


def pin(label):
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


def synthetic_response(rng, case):
    n = rng.randrange(1, 16)
    associations = []
    for i in range(n):
        associations.append({
            "association_id": pin("association-{}-{}".format(case, i)),
            "path": "tests_unit/test_model_{}.py".format(rng.randrange(5)),
            "task_id": pin("task-{}".format(rng.randrange(4))),
        })
    # Repeated paths and task IDs are expected. Exact association identity
    # is the only denominator used for distinct association counts.
    ids = [row["association_id"] for row in associations]
    observations = []
    private_labels = []
    for i in range(rng.randrange(1, 12)):
        chosen = rng.sample(ids, rng.randrange(n + 1))
        rng.shuffle(chosen)
        note = "PRIVATE-NOTE-{}-{}-DO-NOT-PROJECT".format(case, i)
        private_labels.append(note)
        evidence = [
            {"kind": "reviewer_document",
             "sha256": pin("private-evidence-{}-{}-{}".format(case, i, j))}
            for j in range(rng.randrange(4))
        ]
        observations.append({
            "task_id": pin("response-task-{}".format(i)),
            "action": rng.choice(("observation", "followup_requested", "disagreement")),
            "association_ids": chosen,
            "responds_to_event_sha256": None if i % 2 else pin("prior-note-{}".format(i)),
            "additional_evidence_references": evidence,
            "note": note,
        })
    reviewer = "PRIVATE-REVIEWER-{}".format(case)
    private_labels.append(reviewer)
    item = {
        "supplement": {"payload": {"associations": associations}},
        "response_input": observations,
        "response": {"payload": {"reviewer_label": reviewer}},
    }
    entry = {
        "association_ids": ids,
        "paths": sorted({row["path"] for row in associations}),
        "tasks": sorted({row["task_id"] for row in associations}),
    }
    row = {field: pin("{}-{}".format(field, case)) for field in batch.PIN_FIELDS}
    return row, item, entry, private_labels


def projection_oracle(item):
    associations = item["supplement"]["payload"]["associations"]
    selected = {row["association_id"]: row for row in associations}
    all_citations = [
        ident for observed in item["response_input"]
        for ident in observed["association_ids"]
    ]
    distinct = set(all_citations)
    return {
        "selected_association_count": len(selected),
        "distinct_cited_association_count": len(distinct),
        "uncited_association_count": len(selected.keys() - distinct),
        "cited_association_ids": sorted(distinct),
        "uncited_association_ids": sorted(selected.keys() - distinct),
        "cited_paths": sorted({selected[x]["path"] for x in distinct}),
        "cited_task_ids": sorted({selected[x]["task_id"] for x in distinct}),
        "observation_count": len(item["response_input"]),
        "observation_association_reference_count": len(all_citations),
    }


def test_projection_accounting_against_independent_set_model():
    rng = random.Random(188189)
    repeated_references = 0
    uncited = 0
    for case in range(250):
        row, item, entry, private_labels = synthetic_response(rng, case)
        p = batch._preflight_response(row, item, entry, case + 1)
        expected = projection_oracle(item)
        assert {k: p[k] for k in expected} == expected, case
        assert p["response_ordinal"] == case + 1
        assert p["selected_association_ids"] == entry["association_ids"]
        assert p["selected_paths"] == entry["paths"]
        assert p["selected_task_ids"] == entry["tasks"]
        assert p["item_canonical_size_bytes"] == len(gate.canonical(item))
        assert all(p[k] == value for k, value in row.items())
        for ordinal, (actual, source) in enumerate(
                zip(p["observations"], item["response_input"]), 1):
            assert actual["observation_ordinal"] == ordinal
            assert actual["task_id"] == source["task_id"]
            assert actual["action"] == source["action"]
            assert actual["association_ids"] == sorted(source["association_ids"])
            assert actual["association_reference_count"] == len(source["association_ids"])
            assert actual["responds_to_event_sha256"] == source["responds_to_event_sha256"]
            assert actual["additional_evidence_reference_count"] == len(
                source["additional_evidence_references"])
            assert actual["task_closed"] is False
        # No private note bodies, reviewer labels or raw external evidence
        # references should be present in the minimized projection.
        encoded = gate.canonical(p)
        assert all(label.encode("utf-8") not in encoded for label in private_labels)
        for source in item["response_input"]:
            assert all(evidence["sha256"].encode("ascii") not in encoded
                       for evidence in source["additional_evidence_references"])
        repeated_references += int(p["observation_association_reference_count"] >
                                   p["distinct_cited_association_count"])
        uncited += int(p["uncited_association_count"] > 0)
    assert repeated_references > 100
    assert uncited > 0


def test_repeated_citations_do_not_inflate_distinct_association_or_path_counts():
    row, item, entry, _ = synthetic_response(random.Random(160), 1)
    first = entry["association_ids"][0]
    for observed in item["response_input"]:
        observed["association_ids"] = [first]
    p = batch._preflight_response(row, item, entry, 1)
    assert p["distinct_cited_association_count"] == 1
    assert p["observation_association_reference_count"] == len(item["response_input"])
    assert len(p["cited_paths"]) == len(p["cited_task_ids"]) == 1
    assert p["uncited_association_count"] == len(entry["association_ids"]) - 1


def test_uncited_selected_associations_are_not_cited_evidence():
    row, item, entry, _ = synthetic_response(random.Random(189), 2)
    for observed in item["response_input"]:
        observed["association_ids"] = []
    p = batch._preflight_response(row, item, entry, 1)
    assert p["distinct_cited_association_count"] == 0
    assert p["observation_association_reference_count"] == 0
    assert p["uncited_association_count"] == p["selected_association_count"]
    assert p["cited_paths"] == p["cited_task_ids"] == []
    assert p["uncited_association_ids"] == sorted(entry["association_ids"])


def test_unselected_association_cannot_enter_projection():
    row, item, entry, _ = synthetic_response(random.Random(188), 3)
    item["response_input"][-1]["association_ids"].append(pin("unselected"))
    with pytest.raises(gate.GateError, match="unselected local association"):
        batch._preflight_response(row, item, entry, 1)


def inspection_inputs(case):
    local = {"schema": "synthetic", "payload": {"local_python_version": "3.12", "case": case}}
    receipt = {"schema": "synthetic", "payload": {"case": case, "kind": "receipt"}}
    plan = {"schema": "synthetic", "payload": {"case": case, "kind": "plan"}}
    return local, gate.digest(local), receipt, gate.digest(receipt), plan, gate.digest(plan)


def test_inspection_groups_deduplicate_exact_identity_not_common_paths():
    inputs = [inspection_inputs(i) for i in range(10)]
    rows = [{"local_inputs": value, "paths": ["tests_unit/test_same.py"]}
            for value in inputs + list(reversed(inputs)) + inputs]
    p = batch._inspection_groups(rows)
    assert list(p) == [value[1] for value in inputs]
    assert p == {value[1]: value for value in inputs}
    assert len(p) == 10


@pytest.mark.parametrize("index", [0, 2, 3, 4, 5])
def test_reused_inspection_digest_requires_complete_equal_input_tuple(index):
    first = inspection_inputs(0)
    later = list(copy.deepcopy(first))
    later[index] = {"substitution": index} if index in (0, 2, 4) else pin("other-pin")
    with pytest.raises(gate.GateError, match="reused local inspection inputs differ"):
        batch._inspection_groups([
            {"local_inputs": first},
            {"local_inputs": tuple(later)},
        ])


def test_projection_of_archive_bytes_remains_metadata_only():
    rows = []
    supplied = {}
    for i, version in enumerate(tested.VERSIONS):
        rows.append({
            "python_version": version,
            "receipt_sha256": None if i == 1 else pin("receipt-" + version),
            "receipt_state": "synthetic_state_" + str(i),
        })
        if i != 1:
            # Arbitrary non-ZIP bytes are legitimate for this projection
            # only. The native parser must not be bypassed later.
            supplied[version] = ("synthetic bytes " + version).encode("ascii")
    p = batch._preflight_archives({"payload": {"environments": rows}}, supplied)
    assert len(p) == len(tested.VERSIONS)
    for actual, expected in zip(p, rows):
        version = expected["python_version"]
        raw = supplied.get(version)
        assert actual["python_version"] == version
        assert actual["archive_supplied"] is (raw is not None)
        assert actual["archive_size_bytes"] == (None if raw is None else len(raw))
        assert actual["archive_sha256"] == (
            None if raw is None else hashlib.sha256(raw).hexdigest())
        assert actual["retained_receipt_sha256"] == expected["receipt_sha256"]
        assert actual["retained_receipt_state"] == expected["receipt_state"]
        assert actual["archive_contents_verified"] is False
        assert actual["test_execution_reproduced"] is False


def test_projection_refuses_environment_roster_reorder():
    rows = [{"python_version": version, "receipt_sha256": None, "receipt_state": "unavailable"}
            for version in reversed(tested.VERSIONS)]
    with pytest.raises(gate.GateError, match="environment roster differs"):
        batch._preflight_archives({"payload": {"environments": rows}}, {})
