"""Private exact-context packets and append-only supplemental reviewer notes."""
import copy

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_supplement_review_inventory as inventory
from tools import issue160_supplement_review_packet as packet
from tools import issue160_supplement_review_notes as journal
from tests_unit.test_issue160_additive_supplement_review import ready, git, put, commit
from tests_unit.test_issue160_commit_scope_review import extend
from tests_unit.test_issue160_supplement_review_inventory import inputs


@pytest.fixture
def prepared(ready):
    root, spec = ready
    native = inputs(root, spec)
    inv = inventory.capture(*native, authorized=True)
    rows = inv["payload"]["review_contexts"]
    doc = [row for row in rows if row["path"] == "docs/ISSUE160_FIRST.md"]
    old = next(row for row in doc if not row["final_entry_context"])
    new = next(row for row in doc if row["final_entry_context"])
    selection = {
        "selections": [{"review_context_id": row["review_context_id"], "reason": "review revision"}
                       for row in (old, new)],
        "comparisons": [{"from_context_id": old["review_context_id"],
                         "to_context_id": new["review_context_id"],
                         "reason": "inspect exact documentation revision"}],
    }
    plan = packet.freeze(inv, inv["sha256"], selection, authorized=True)
    args = (plan, plan["sha256"], inv, inv["sha256"], *native)
    value = packet.capture(*args, authorized=True)
    return inv, selection, args, value


def test_packet_selection_retains_exact_before_after(prepared):
    inv, selection, args, value = prepared
    p = value["payload"]
    assert p["selected_context_count"] == 2
    assert p["unselected_context_count"] == 2
    assert p["comparison_count"] == 1
    assert p["preview_state_counts"] == {"text_available": 2}
    assert p["comparison_state_counts"] == {"text_difference": 1}
    pair = p["comparisons"][0]
    diff = "".join(pair["difference"]["diff_lines"])
    assert "-first" in diff and "+revised" in diff
    assert all(not row["review_completed"] for row in p["selected_contexts"])
    assert all(not p[key] for key in packet.FLAGS)
    assert p["closed_requirement_count"] == 0
    assert packet.verify(value, value["sha256"], *args, authorized=True) == value


@pytest.mark.parametrize("kind", ["duplicate", "unknown", "bad_reason", "unselected",
                                   "self_pair", "different_path", "duplicate_pair"])
def test_invalid_packet_selection(prepared, kind):
    inv, selection, args, value = prepared
    selection = copy.deepcopy(selection)
    if kind == "duplicate":
        selection["selections"].append(selection["selections"][0])
    elif kind == "unknown":
        selection["selections"][0]["review_context_id"] = "f" * 64
    elif kind == "bad_reason":
        selection["selections"][0]["reason"] = ""
    elif kind == "unselected":
        selection["selections"].pop()
    elif kind == "self_pair":
        selection["comparisons"][0]["to_context_id"] = selection["comparisons"][0]["from_context_id"]
    elif kind == "different_path":
        other = next(row["review_context_id"] for row in inv["payload"]["review_contexts"]
                     if row["path"] != "docs/ISSUE160_FIRST.md")
        selection["selections"].append({"review_context_id": other, "reason": "different path"})
        selection["comparisons"][0]["to_context_id"] = other
    else:
        selection["comparisons"].append(selection["comparisons"][0])
    with pytest.raises(ValueError):
        packet.freeze(inv, inv["sha256"], selection, authorized=True)


def test_packet_requires_native_replay(prepared):
    inv, selection, args, value = prepared
    forged = gate.seal(inventory.REPORT, dict(inv["payload"], unique_blob_bytes_read=0))
    plan = packet.freeze(forged, forged["sha256"], selection, authorized=True)
    with pytest.raises(ValueError, match="does not reproduce"):
        packet.capture(plan, plan["sha256"], forged, forged["sha256"], *args[4:],
                       authorized=True)


@pytest.mark.parametrize("field,value", [
    ("merge_authorized", True), ("selected_context_count", 0),
    ("comparisons", []), ("unselected_context_count", 0),
])
def test_packet_refuses_resealed_claim(prepared, field, value):
    _, _, args, report = prepared
    forged = gate.seal(packet.REPORT, dict(report["payload"], **{field: value}))
    with pytest.raises(ValueError, match="does not reproduce"):
        packet.verify(forged, forged["sha256"], *args, authorized=True)


def test_packet_preview_limit_retains_contexts(prepared, monkeypatch):
    _, _, args, value = prepared
    # Change preview budget only after the canonical inventory replay;
    # unit-test the explicitly selected reader's unavailable projection.
    p = value["payload"]
    rows = {r["review_context_id"]: r for r in args[2]["payload"]["review_contexts"]}
    monkeypatch.setattr(packet.preview, "MAX_BLOB_BYTES", 1)
    reader = packet.preview.BlobReader(gate.Git(args[5]))
    selected, contents, _ = packet._capture_rows(
        reader, rows, args[0]["payload"]["selected_contexts"])
    assert len(selected) == p["selected_context_count"]
    assert all(row["source_lines"] is None for row in selected)
    assert all(row["preview_observation"]["preview_state"] == "blob_size_limit"
               for row in selected)


@pytest.fixture
def notes_ready(prepared):
    _, _, args, source = prepared
    plan = journal.freeze(source, source["sha256"], authorized=True)
    common = (plan, plan["sha256"], source, source["sha256"])
    current = journal.initialize(*common, *args, authorized=True)
    ident = source["payload"]["selected_contexts"][0]["review_context_id"]
    response = {
        "review_context_id": ident,
        "reviewer_label": "reviewer-a",
        "action": "followup_requested",
        "note": "Check the document claim against independent evidence.",
        "evidence": [{"kind": "reviewer_document", "sha256": "a" * 64}],
        "withdraw_event_sha256": None,
    }
    return current, common, args, response


def add(current, common, args, response):
    return journal.append(current, current["sha256"], *common, response, *args, authorized=True)


def test_journal_preserves_notes_without_closure(notes_ready):
    empty, common, args, response = notes_ready
    one = add(empty, common, args, response)
    two = add(one, common, args, dict(response, action="observation", note="Further context needed."))
    p = two["payload"]
    assert empty["payload"]["event_count"] == 0
    assert one["payload"]["event_count"] == 1
    assert p["event_count"] == 2
    assert p["active_note_count"] == 2
    assert p["contexts_with_active_note_count"] == 1
    assert p["active_action_counts"]["followup_requested"] == 1
    assert p["active_action_counts"]["observation"] == 1
    assert p["events"][1]["payload"]["previous_event_sha256"] == p["events"][0]["sha256"]
    assert p["events"][0] == one["payload"]["events"][0]
    assert p["closed_context_count"] == p["closed_requirement_count"] == 0
    assert not any(p[k] for k in journal.FLAGS)
    assert journal.verify(two, two["sha256"], *common, *args, authorized=True) == two


def test_withdrawal_retains_history(notes_ready):
    current, common, args, response = notes_ready
    one = add(current, common, args, response)
    target = one["payload"]["events"][0]["sha256"]
    withdrawal = dict(response, action="withdrawal", note="Withdraw earlier observation.",
                      withdraw_event_sha256=target)
    two = add(one, common, args, withdrawal)
    p = two["payload"]
    assert p["event_count"] == 2
    assert p["withdrawn_note_count"] == 1
    assert p["active_note_count"] == 0
    assert p["events"][0] == one["payload"]["events"][0]
    assert p["closed_context_count"] == 0
    with pytest.raises(ValueError, match="already withdrawn"):
        add(two, common, args, withdrawal)


@pytest.mark.parametrize("mutation", [
    {"reviewer_label": "someone-else"},
    {"review_context_id": "f" * 64},
    {"withdraw_event_sha256": "f" * 64},
])
def test_wrong_withdrawal_refused(notes_ready, mutation):
    current, common, args, response = notes_ready
    one = add(current, common, args, response)
    target = one["payload"]["events"][0]["sha256"]
    withdrawal = dict(response, action="withdrawal", note="withdraw", withdraw_event_sha256=target)
    withdrawal.update(mutation)
    with pytest.raises(ValueError):
        add(one, common, args, withdrawal)


@pytest.mark.parametrize("mutation", [
    {"action": "approve"}, {"note": ""}, {"note": "bad\x00text"},
    {"reviewer_label": "a b"}, {"review_context_id": "f" * 64},
    {"withdraw_event_sha256": "a" * 64},
    {"evidence": [{"kind": "unrecognized", "sha256": "a" * 64}]},
    {"evidence": [{"kind": "reviewer_document", "sha256": "a" * 64}] * 2},
])
def test_invalid_note_refused(notes_ready, mutation):
    current, common, args, response = notes_ready
    with pytest.raises(ValueError):
        add(current, common, args, dict(response, **mutation))


@pytest.mark.parametrize("field,value", [
    ("closed_context_count", 1), ("merge_authorized", True),
    ("active_note_count", 0), ("events", []),
])
def test_resealed_journal_claim_refused(notes_ready, field, value):
    current, common, args, response = notes_ready
    one = add(current, common, args, response)
    forged = gate.seal(journal.REPORT, dict(one["payload"], **{field: value}))
    with pytest.raises(ValueError, match="does not reproduce"):
        journal.verify(forged, forged["sha256"], *common, *args, authorized=True)


def test_resealed_event_chain_refused(notes_ready):
    current, common, args, response = notes_ready
    one = add(current, common, args, response)
    two = add(one, common, args, dict(response, action="disagreement", note="disagree"))
    events = copy.deepcopy(two["payload"]["events"])
    events[1] = gate.seal(journal.EVENT, dict(events[1]["payload"], previous_event_sha256=None))
    forged = gate.seal(journal.REPORT, dict(two["payload"], events=events))
    with pytest.raises(ValueError, match="event or chain differs"):
        journal.verify(forged, forged["sha256"], *common, *args, authorized=True)


def test_no_implicit_authorization(prepared, notes_ready):
    inv, selection, args, value = prepared
    with pytest.raises(ValueError):
        packet.freeze(inv, inv["sha256"], selection)
    with pytest.raises(ValueError):
        packet.capture(*args)
    with pytest.raises(ValueError):
        journal.freeze(value, value["sha256"])
    current, common, native, response = notes_ready
    with pytest.raises(ValueError):
        journal.append(current, current["sha256"], *common, response, *native)
