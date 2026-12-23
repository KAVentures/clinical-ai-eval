"""Round-trip returned responses are pinned, private and independently replayable."""
import copy

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_local_rerun_batch as batch
from tools import issue160_local_rerun_handoff as supplement
from tools import issue160_local_rerun_handoff_package as transport
from tools import issue160_local_rerun_inspection as inspect
from tools import issue160_local_rerun_return as returned
from tools import issue160_native_changed_test_evidence as changed
from tools import issue160_private_combined_replay as bundle
from tools import issue160_private_review_handoff as handoff
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_native_changed_test_evidence import ready
from tests_unit.test_issue160_local_rerun_handoff import bound, capture_bound, response_rows
from tests_unit.test_issue160_local_rerun_batch import item_for, roster, frozen


def package(args, item):
    value = item["supplement"]
    h = item["handoff"]
    manifest, raw = transport._bytes(h, h["sha256"], value, value["sha256"])
    return raw, manifest["sha256"], bundle._sha(raw)


def seal(args, item):
    raw, mp, bp = package(args, item)
    reviewer = item["handoff"]["payload"]["intended_reviewer_label"]
    value = returned.seal(raw, mp, bp, reviewer, item["response_input"], authorized=True)
    return value, value["sha256"], raw, mp, bp


def prepare_args(args, item):
    return (*seal(args, item), args[2], args[3], args[4], args[5], args[6], args[7])


@pytest.fixture
def retained(bound):
    item = item_for(bound)
    return bound, item, prepare_args(bound, item)


def test_return_preserves_exact_response_and_transport_commitments(retained, monkeypatch):
    args, item, inputs = retained
    value, pin, raw, mp, bp = inputs[:5]
    p = value["payload"]
    assert p["original_transport_manifest_sha256"] == mp
    assert p["original_transport_sha256"] == bp
    assert p["handoff_sha256"] == item["handoff"]["sha256"]
    assert p["supplement_sha256"] == item["supplement"]["sha256"]
    assert p["inspection_sha256"] == args[3]
    assert p["journal_sha256"] == args[11]
    assert p["canonical_response"] == item["response"]
    assert p["response_sha256"] == item["response"]["sha256"]
    assert p["response_input"] == item["response_input"]
    assert p["response_input_sha256"] == gate.digest(item["response_input"])
    assert p["observation_count"] == 1
    assert p["reviewer_label"] == "reviewer-c"
    assert p["private_custody_required"]
    assert p["closed_task_count"] == p["closed_requirement_count"] == 0
    assert all(p[key] is False for key in returned.FLAGS)
    monkeypatch.setattr(changed, "verify", lambda *a, **k: pytest.fail("recipient replayed original native evidence"))
    monkeypatch.setattr(inspect, "verify", lambda *a, **k: pytest.fail("recipient replayed local Git evidence"))
    assert returned.verify(*inputs[:5], authorized=True) == value
    assert returned.seal(raw, mp, bp, "reviewer-c", item["response_input"], authorized=True) == value


def test_prepared_item_matches_canonical_batch_exactly(retained):
    args, expected, inputs = retained
    value = returned.prepare_item(*inputs, authorized=True)
    p = value["payload"]
    assert p["returned_response_sha256"] == inputs[1]
    assert p["original_transport_manifest_sha256"] == inputs[3]
    assert p["original_transport_sha256"] == inputs[4]
    assert p["changed_test_report_sha256"] == args[9]
    assert p["journal_sha256"] == args[11]
    assert p["item"] == expected
    assert p["item_sha256"] == gate.digest(expected)
    assert p["roster_entry"] == roster([expected])[0]
    assert p["roster_entry_sha256"] == gate.digest(p["roster_entry"])
    assert returned.verify_item(value, value["sha256"], *inputs, authorized=True) == value
    assert returned.project_item(value, value["sha256"], "item", authorized=True) == expected
    assert returned.project_item(value, value["sha256"], "roster-entry", authorized=True) == roster([expected])[0]
    assert all(p[key] is False for key in returned.FLAGS)


def test_two_actual_native_sender_packages_roundtrip_into_one_batch(bound):
    items = [item_for(bound), item_for(bound, reviewer="reviewer-d", text="Independent second response.")]
    prepared_items, rows = [], []
    for item in items:
        h = item["handoff"]
        value = item["supplement"]
        native_args = list(bound)
        native_args[:2] = [h, h["sha256"]]
        native_args[12] = [{"path": row["path"], "task_id": row["task_id"]}
                           for row in value["payload"]["associations"]]
        manifest, raw = transport.build(value, value["sha256"], *native_args, authorized=True)
        mp, bp = manifest["sha256"], bundle._sha(raw)
        recipient = returned.seal(raw, mp, bp, h["payload"]["intended_reviewer_label"],
                                  item["response_input"], authorized=True)
        prep = returned.prepare_item(recipient, recipient["sha256"], raw, mp, bp,
                                     bound[2], bound[3], bound[4], bound[5], bound[6], bound[7],
                                     authorized=True)
        prepared_items.append(returned.project_item(prep, prep["sha256"], "item", authorized=True))
        rows.append(returned.project_item(prep, prep["sha256"], "roster-entry", authorized=True))
    assert prepared_items == items
    assert rows == roster(items)
    p = batch.capture(*frozen(bound, prepared_items), authorized=True)["payload"]
    assert p["response_count"] == 2
    assert p["distinct_local_inspection_count"] == 1
    assert p["proposed_event_count"] == 2
    assert p["ordinary_batch_proposal"]["payload"]["proposed_events"][1]["payload"]["note"] == items[1]["response_input"][0]["note"]
    assert p["closed_task_count"] == 0
    assert git(bound[-1][-1][0], "status", "--porcelain") == ""


@pytest.mark.parametrize("kind", ["return_pin", "manifest_pin", "byte_pin", "authorization",
                                  "response_input_pin", "response_pin", "reviewer",
                                  "observation_count", "handoff_pin", "journal_pin",
                                  "authority", "closure", "limitations", "extra_field"])
def test_invalid_return_is_rejected_before_original_transport_read(retained, monkeypatch, kind):
    _, _, inputs = retained
    args = list(inputs[:5])
    kwargs = {"authorized": True}
    if kind in ("return_pin", "manifest_pin", "byte_pin"):
        args[{"return_pin": 1, "manifest_pin": 3, "byte_pin": 4}[kind]] = "f"*64
    elif kind == "authorization":
        kwargs["authorized"] = False
    else:
        def edit(p):
            if kind == "response_input_pin":
                p["response_input_sha256"] = "f"*64
            elif kind == "response_pin":
                p["response_sha256"] = "f"*64
            elif kind == "reviewer":
                p["reviewer_label"] = "other"
            elif kind == "observation_count":
                p["observation_count"] += 1
            elif kind == "handoff_pin":
                p["handoff_sha256"] = "f"*64
            elif kind == "journal_pin":
                p["journal_sha256"] = "f"*64
            elif kind == "authority":
                p["return_accepted"] = True
            elif kind == "closure":
                p["closed_task_count"] = 1
            elif kind == "limitations":
                p["limitations"] = []
            else:
                p["unexpected"] = True
        altered = reseal(args[0], edit)
        args[:2] = [altered, altered["sha256"]]
    monkeypatch.setattr(transport, "open_package", lambda *a, **k: pytest.fail("invalid returned response reached transport"))
    with pytest.raises(ValueError):
        returned.verify(*args, **kwargs)


def test_resealed_canonical_response_must_match_explicit_return_input(retained):
    _, _, inputs = retained
    args = list(inputs[:5])

    def edit(p):
        response = reseal(p["canonical_response"], lambda q: q["observations"][0].update(note="Altered after return."))
        p["canonical_response"] = response
        p["response_sha256"] = response["sha256"]

    altered = reseal(args[0], edit)
    args[:2] = [altered, altered["sha256"]]
    with pytest.raises(ValueError, match="does not reproduce"):
        returned.verify(*args, authorized=True)


def test_cross_transport_response_substitution_is_rejected(retained):
    args, _, inputs = retained
    other = item_for(args, reviewer="reviewer-d")
    package2 = package(args, other)
    with pytest.raises(ValueError, match="another transport"):
        returned.verify(*inputs[:2], *package2, authorized=True)


@pytest.mark.parametrize("kind", ["inspection_pin", "receipt_pin", "plan_pin", "inspection", "receipt", "plan"])
def test_prepare_item_refuses_substituted_local_commitments(retained, kind):
    _, _, inputs = retained
    args = list(inputs)
    if kind.endswith("_pin"):
        args[{"inspection_pin": 6, "receipt_pin": 8, "plan_pin": 10}[kind]] = "f"*64
    else:
        index = {"inspection": 5, "receipt": 7, "plan": 9}[kind]
        args[index] = reseal(args[index], lambda p: p.update(closed_task_count=1))
    with pytest.raises(ValueError):
        returned.prepare_item(*args, authorized=True)


@pytest.mark.parametrize("kind", ["pin", "authority", "item", "roster", "roster_digest", "response",
                                  "evidence", "identity", "journal", "format", "authorization"])
def test_retained_preparation_projection_checks_all_inner_links(retained, kind):
    _, _, inputs = retained
    value = returned.prepare_item(*inputs, authorized=True)
    pin = value["sha256"]
    fmt, kwargs = "item", {"authorized": True}
    if kind == "pin":
        pin = "f"*64
    elif kind == "format":
        fmt = "unknown"
    elif kind == "authorization":
        kwargs["authorized"] = False
    else:
        def edit(p):
            if kind == "authority":
                p["original_native_evidence_replayed"] = True
            elif kind == "item":
                p["item_sha256"] = "f"*64
            elif kind == "roster":
                p["roster_entry"]["response_sha256"] = "f"*64
                p["roster_entry_sha256"] = gate.digest(p["roster_entry"])
            elif kind == "roster_digest":
                p["roster_entry_sha256"] = "f"*64
            elif kind == "response":
                item = p["item"]
                response = reseal(item["response"], lambda q: q["observations"][0].update(evidence_references=[]))
                item["response"] = response
                p["item_sha256"] = gate.digest(item)
                p["roster_entry"]["response_sha256"] = response["sha256"]
                p["roster_entry_sha256"] = gate.digest(p["roster_entry"])
            elif kind == "evidence":
                item = p["item"]
                receipt = reseal(item["receipt"], lambda q: q.update(python_version="3.11.12"))
                item["receipt"] = receipt
                p["item_sha256"] = gate.digest(item)
                p["roster_entry"]["local_rerun_sha256"] = receipt["sha256"]
                p["roster_entry_sha256"] = gate.digest(p["roster_entry"])
            elif kind == "identity":
                p["identity"]["run_id"] = 999
            else:
                p["journal_sha256"] = "f"*64
        value = reseal(value, edit)
        pin = value["sha256"]
    with pytest.raises(ValueError):
        returned.project_item(value, pin, fmt, **kwargs)


def test_cli_seal_verify_prepare_and_project(retained, tmp_path, capsys):
    _, item, inputs = retained
    value, pin, raw, mp, bp, local, lp, receipt, rr, plan, pp = inputs
    transport_path = tmp_path / "transport.zip"
    transport_path.write_bytes(raw)
    flags = ["--transport", str(transport_path), "--transport-manifest-sha256", mp,
             "--transport-sha256", bp, "--confirm-private-custody"]
    spec = tmp_path / "response-input.json"
    gate.write_json(spec, item["response_input"])
    out = tmp_path / "returned.json"
    assert returned.main(["seal", *flags, "--reviewer", "reviewer-c", "--response-input", str(spec),
                          "--output", str(out)]) == 0
    assert gate.read_json(out) == value
    assert capsys.readouterr().out.strip() == pin
    flags += ["--returned", str(out), "--returned-sha256", pin]
    checked = tmp_path / "checked.json"
    assert returned.main(["verify", *flags, "--output", str(checked)]) == 0
    assert gate.read_json(checked) == value
    for name, doc, digest in (("inspection", local, lp), ("receipt", receipt, rr), ("rerun-plan", plan, pp)):
        path = tmp_path / (name + ".json")
        gate.write_json(path, doc)
        flags += ["--" + name, str(path), "--" + name + "-sha256", digest]
    prepared_path = tmp_path / "prepared.json"
    assert returned.main(["prepare-item", *flags, "--output", str(prepared_path)]) == 0
    prepared = gate.read_json(prepared_path)
    assert prepared == returned.prepare_item(*inputs, authorized=True)
    prepared_flags = ["--prepared", str(prepared_path), "--prepared-sha256", prepared["sha256"]]
    verified = tmp_path / "prepared-checked.json"
    assert returned.main(["verify-item", *flags, *prepared_flags, "--output", str(verified)]) == 0
    assert gate.read_json(verified) == prepared
    for fmt, expected in (("item", item), ("roster-entry", roster([item])[0])):
        path = tmp_path / (fmt + ".json")
        assert returned.main(["project-item", *prepared_flags, "--format", fmt,
                              "--confirm-private-custody", "--output", str(path)]) == 0
        assert gate.read_json(path) == expected
        assert capsys.readouterr().out.splitlines()[-1] == gate.digest(expected)
    assert returned.main(["prepare-item", *flags, "--output", str(prepared_path)]) == 2
    assert item["response_input"][0]["note"] not in capsys.readouterr().out
