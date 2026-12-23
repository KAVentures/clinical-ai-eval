"""Synthetic SQLite workflow and replay tests. No clinical data."""
import copy
import hashlib
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_study_ledger as ledger

SEED = "24" * 32
OWNER = "study-custodian"


def digest(value):
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def make_plan():
    return audit.freeze({
        "study_id": "ledger-fixture", "scope_sha256": digest("scope"),
        "endpoint_id": "event",
        "frame": [{"unit_id": "u%d" % i, "source_sha256": digest(str(i)),
                   "stratum_id": "all", "priority": i,
                   "estimated_review_seconds": 30} for i in range(6)],
        "strata": [{"stratum_id": "all", "sample_size": 3}],
        "discovery_budget": 1, "seed_commitment": audit.seed_commitment(SEED),
        "alpha_basis_points": 500, "ceiling_basis_points": 1000,
        "primary_reviewers": ["a", "b"], "adjudicator": "c",
    })


def head(checkpoint):
    return checkpoint["payload"]["head_sha256"]


def start(tmp_path):
    path = tmp_path / "study.db"
    plan = make_plan()
    checkpoint = ledger.initialize(path, plan, plan["sha256"], OWNER)
    return path, plan, head(checkpoint)


def open_study(tmp_path):
    path, plan, initial = start(tmp_path)
    return path, plan, head(ledger.open_draw(path, initial, OWNER, SEED))


def reviews(packet, label="non_event"):
    body = packet["payload"]
    return [{"unit_id": row["unit_id"], "source_sha256": row["source_sha256"],
             "reviewer_id": body["reviewer_id"],
             "draw_sha256": body["draw_sha256"], "label": label,
             "duration_seconds": 30} for row in body["assignments"]]


def submission(path, current, who, label="non_event"):
    packet = ledger.packet(path, current, who)
    return head(ledger.submit_reviews(path, current, who, packet["sha256"],
                                      reviews(packet, label)))


def end(path, current):
    status = ledger.inspect(path, current)
    return head(ledger.finalize(
        path, current, OWNER, status["review_progress"]["review_records_sha256"],
        confirm_fixed_end=True))


def test_full_ledger_with_screening_and_replay(tmp_path):
    path, plan, initial = start(tmp_path)
    rows = [{"unit_id": r["unit_id"], "source_sha256": r["source_sha256"],
             "screening_output": "non_event"} for r in plan["payload"]["frame"]]
    current = head(ledger.add_screening(path, initial, OWNER, digest("eval"), rows))
    current = head(ledger.open_draw(path, current, OWNER, SEED))
    current = submission(path, current, "a", "event")
    current = submission(path, current, "b", "non_event")
    status = ledger.inspect(path, current)
    assert status["review_progress"]["primary_submissions_received"] == 8
    assert status["review_progress"]["adjudication_pending"] == 4
    current = submission(path, current, "c", "event")
    current = end(path, current)
    status = ledger.inspect(path, current)
    assert status["phase"] == "finalized"
    assert status["frozen_evaluator_count"] == 1
    assert status["review_progress"]["unresolved_selected_units"] == 0
    dossier = ledger.restricted_dossier(path, current)
    payload = dossier["payload"]
    assert len(payload["events"]) == 7
    assert payload["audit_report"]["payload"]["audit"]["events"] == 3
    assert payload["audit_report"]["payload"]["discovery"]["events"] == 1
    assert len(payload["evaluator_reports"]) == 1
    assert payload["deployment_authorized"] is False
    assert ledger.verify_dossier(dossier, dossier["sha256"], current)


def test_missing_reviews_retained_on_explicit_fixed_end(tmp_path):
    path, _, current = open_study(tmp_path)
    current = submission(path, current, "a")
    status = ledger.inspect(path, current)
    review_sha = status["review_progress"]["review_records_sha256"]
    with pytest.raises(ledger.LedgerError, match="confirmation"):
        ledger.finalize(path, current, OWNER, review_sha)
    with pytest.raises(ledger.LedgerError, match="stale"):
        ledger.finalize(path, current, OWNER, "0" * 64, confirm_fixed_end=True)
    current = end(path, current)
    dossier = ledger.restricted_dossier(path, current)["payload"]
    report = dossier["audit_report"]["payload"]
    assert report["audit"]["unknown"] == 3
    assert report["finite_frame_inference"]["conservative_upper_rate"] == {
        "numerator": 1, "denominator": 1}
    with pytest.raises(ledger.LedgerError):
        ledger.packet(path, current, "b")


def test_stale_head_and_concurrent_writers_fail_closed(tmp_path):
    path, _, current = open_study(tmp_path)
    a = ledger.packet(path, current, "a")
    b = ledger.packet(path, current, "b")

    def write(packet):
        who = packet["payload"]["reviewer_id"]
        try:
            return ledger.submit_reviews(path, current, who, packet["sha256"],
                                         reviews(packet))
        except ledger.LedgerError:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(write, (a, b)))
    assert sum(value is not None for value in results) == 1
    fresh = head(next(value for value in results if value is not None))
    with pytest.raises(ledger.LedgerError, match="external pin"):
        ledger.inspect(path, current)
    status = ledger.inspect(path, fresh)
    assert status["review_progress"]["primary_submissions_received"] == 4
    remaining = "a" if results[0] is None else "b"
    other = a if remaining == "a" else b
    fresh = head(ledger.submit_reviews(path, fresh, remaining, other["sha256"],
                                       reviews(other)))
    assert ledger.inspect(path, fresh)["review_progress"][
        "primary_submissions_received"] == 8


def test_partial_packet_is_single_use_and_impersonation_refused(tmp_path):
    path, _, current = open_study(tmp_path)
    packet = ledger.packet(path, current, "a")
    rows = reviews(packet)
    with pytest.raises(ledger.LedgerError, match="impersonate"):
        ledger.submit_reviews(path, current, "a", packet["sha256"],
                              [dict(rows[0], reviewer_id="b")])
    current = head(ledger.submit_reviews(path, current, "a", packet["sha256"],
                                        rows[:1]))
    with pytest.raises(ledger.LedgerError, match="stale"):
        ledger.submit_reviews(path, current, "a", packet["sha256"], rows[1:])
    new_packet = ledger.packet(path, current, "a")
    assert len(new_packet["payload"]["assignments"]) == 3
    current = head(ledger.submit_reviews(path, current, "a", new_packet["sha256"],
                                        reviews(new_packet)))
    assert ledger.packet(path, current, "a")["payload"]["assignments"] == []


def test_phase_authority_and_immutable_initialization(tmp_path):
    path, plan, initial = start(tmp_path)
    with pytest.raises(ledger.LedgerError, match="custodian"):
        ledger.open_draw(path, initial, "a", SEED)
    with pytest.raises(ledger.LedgerError):
        ledger.packet(path, initial, "a")
    with pytest.raises(ledger.LedgerError):
        ledger.initialize(path, plan, plan["sha256"], OWNER)
    current = head(ledger.open_draw(path, initial, OWNER, SEED))
    with pytest.raises(ledger.LedgerError):
        ledger.open_draw(path, current, OWNER, SEED)
    with pytest.raises(ledger.LedgerError):
        ledger.add_screening(path, current, OWNER, digest("eval"), [])
    assert ledger.inspect(path, current)["phase"] == "review"
    with pytest.raises(ledger.LedgerError, match="custodian"):
        ledger.initialize(tmp_path / "bad.db", plan, plan["sha256"], "a")


def test_dossier_reseal_and_database_tamper_are_detected(tmp_path):
    path, _, current = open_study(tmp_path)
    current = end(path, current)
    dossier = ledger.restricted_dossier(path, current)
    changed = copy.deepcopy(dossier["payload"])
    changed["deployment_authorized"] = True
    forged = audit._seal(ledger.DOSSIER_SCHEMA, changed)
    with pytest.raises(ledger.LedgerError, match="does not replay"):
        ledger.verify_dossier(forged, forged["sha256"], current)
    changed = copy.deepcopy(dossier["payload"])
    changed["events"].pop()
    forged = audit._seal(ledger.DOSSIER_SCHEMA, changed)
    with pytest.raises(ledger.LedgerError, match="external pin"):
        ledger.verify_dossier(forged, forged["sha256"], current)
    with sqlite3.connect(path) as conn:
        conn.execute("UPDATE events SET digest=? WHERE seq=1", ("0" * 64,))
    with pytest.raises(ledger.LedgerError, match="digest"):
        ledger.inspect(path, current)


def test_wrong_database_and_schema_rejected(tmp_path):
    path = tmp_path / "arbitrary.db"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE arbitrary(id INTEGER)")
    path.chmod(0o600)
    with pytest.raises(ledger.LedgerError, match="application"):
        ledger.inspect(path, "0" * 64)
    path, _, current = start(tmp_path)
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE unexpected(id INTEGER)")
    with pytest.raises(ledger.LedgerError, match="schema objects"):
        ledger.inspect(path, current)
