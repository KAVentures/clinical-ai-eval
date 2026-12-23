"""Reference packet separation, exact source binding and stale pin rejection."""
import copy
import json

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_workload_measurement as measurement
from caeval import oversight_workload_reference as reference

from tests_unit.test_oversight_workload import context, observed, d

KEY = "71" * 32


def setup():
    ctx = context()
    spec = observed(ctx)
    spec["reference_reviews"] = []
    obs = measurement.freeze(*ctx, spec)
    return (*ctx, obs, obs["sha256"])


def submit_rows(packet, label="event"):
    return [{**row, "label": label, "reference_basis_sha256": d("blinded-reference"),
             "blinded_attested": True} for row in packet["payload"]["assignments"]]


def advance(ctx, receipt):
    next_obs = receipt["payload"]["successor_observation"]
    return (*ctx[:6], next_obs, next_obs["sha256"])


def test_packet_omits_arm_case_and_cost_data():
    ctx = setup()
    a = reference.packet(ctx, KEY, "p1", 3)
    b = reference.packet(ctx, KEY, "p2", 3)
    assert a["payload"]["assignments"] != b["payload"]["assignments"]
    assert len(a["payload"]["assignments"]) == 3
    assert all(set(r) == {"assignment_id", "source_commitment"}
               for r in a["payload"]["assignments"])
    text = json.dumps(a)
    for unit in ctx[2]["payload"]["units"]:
        assert unit["source_sha256"] not in text
    assert "assigned_arm" not in text
    assert "labor_seconds" not in text
    assert reference.packet(ctx, KEY, "p3", 3)["payload"]["assignments"] == []
    source = reference.resolve_packet(ctx, KEY, "p1", a, a["sha256"])
    assert source["payload"]["restricted_custodian_only"]
    assert not source["payload"]["reviewer_delivery_authorized"]


def test_successor_reference_preserves_workload_and_stale_packet_rejected():
    ctx = setup()
    p1 = reference.packet(ctx, KEY, "p1", 8)
    p2_old = reference.packet(ctx, KEY, "p2", 8)
    first = reference.submit(ctx, KEY, "p1", p1, p1["sha256"], submit_rows(p1))
    after = advance(ctx, first)
    assert not first["payload"]["persisted"]
    assert after[6]["payload"]["unit_sessions"] == ctx[6]["payload"]["unit_sessions"]
    assert len(after[6]["payload"]["reference_reviews"]) == 8
    with pytest.raises(audit.AuditError, match="stale"):
        reference.submit(after, KEY, "p2", p2_old, p2_old["sha256"], submit_rows(p2_old))
    p2 = reference.packet(after, KEY, "p2", 8)
    second = reference.submit(after, KEY, "p2", p2, p2["sha256"], submit_rows(p2, "non_event"))
    after2 = advance(after, second)
    assert all(r["resolution"] == "adjudication_pending"
               for r in after2[6]["payload"]["reference_resolutions"])
    p3 = reference.packet(after2, KEY, "p3", 8)
    third = reference.submit(after2, KEY, "p3", p3, p3["sha256"], submit_rows(p3))
    after3 = advance(after2, third)
    assert all(r["label"] == "event" and r["resolution"] == "third_review"
               for r in after3[6]["payload"]["reference_resolutions"])
    assert reference.packet(after3, KEY, "p1", 8)["payload"]["assignments"] == []
    assert not third["payload"]["deployment_authorized"]


def test_wrong_role_key_and_forged_source_rejected():
    ctx = setup()
    p = reference.packet(ctx, KEY, "p1", 8)
    rows = submit_rows(p)
    rows[0]["source_commitment"] = d("wrong")
    with pytest.raises(audit.AuditError):
        reference.submit(ctx, KEY, "p1", p, p["sha256"], rows)
    with pytest.raises(audit.AuditError):
        reference.packet(ctx, "00" * 32, "p1", 8)
    with pytest.raises(audit.AuditError):
        reference.packet(ctx, KEY, "worker-a", 8)
    forged = audit._seal(reference.PACKET_SCHEMA, dict(p["payload"], reviewer_id="p2"))
    with pytest.raises(audit.AuditError):
        reference.resolve_packet(ctx, KEY, "p1", forged, forged["sha256"])
    with pytest.raises(audit.AuditError):
        reference.resolve_packet(ctx, KEY, "p1", p, "00" * 32)


def test_missing_output_cannot_get_reference_assignment():
    ctx = setup()
    raw = observed(ctx)
    raw["reference_reviews"] = []
    first = raw["unit_statuses"][0]
    first.update(output_status="unavailable", policy_output_sha256=None)
    obs = measurement.freeze(*ctx[:6], raw)
    ctx = (*ctx[:6], obs, obs["sha256"])
    packet = reference.packet(ctx, KEY, "p1", 8)
    source = reference.resolve_packet(ctx, KEY, "p1", packet, packet["sha256"])
    assert len(source["payload"]["source_records"]) == 7
    assert not any(r["unit_id"] == first["unit_id"] for r in source["payload"]["source_records"])
