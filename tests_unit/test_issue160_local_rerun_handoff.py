"""Native focused rerun evidence augments the existing canonical handoff."""
import copy

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_local_rerun_handoff as supplement
from tools import issue160_local_rerun_inspection as inspect
from tools import issue160_native_changed_test_evidence as changed
from tools import issue160_private_review_handoff as handoff
from tools import issue160_private_review_notes as notes
from tools import issue160_private_review_snapshot as snapshot
from tests_unit.test_issue160_combined_candidate_evidence import prepared, prepare, reseal
from tests_unit.test_issue160_citation_traceability import graph, git, write, commit
from tests_unit.test_issue160_native_changed_test_evidence import CHANGED, EXTRA, ready, capture, fixture
from tests_unit.test_issue160_changed_test_rerun_plan import select
from tests_unit.test_issue160_local_focused_test_rerun import run, simulated
from tests_unit.test_issue160_private_review_notes import capture_args, event_chain, cli_files, note, task, write_events


def build(ready, monkeypatch, *, events=(), paths=(CHANGED,), values=None):
    native, archives = ready
    original = capture(ready, events)
    plan = select(original, paths)
    note_inputs = capture_args(native, list(events))
    repository = native[0][0]
    simulated(monkeypatch, [("call", "passed", path) for path in paths] if values is None else values)
    receipt = run((repository, plan, plan["sha256"], original, original["sha256"]))
    receipt = reseal(receipt, lambda p: p.update(python_version="3.12.4"))
    local = inspect.inspect(repository, receipt, receipt["sha256"], plan, plan["sha256"],
                            original, original["sha256"], authorized=True)
    journal = notes.capture(*note_inputs, authorized=True)
    all_links = [{"path": row["path"], "task_id": ident}
                 for row in local["payload"]["paths"] for ident in row["review_context_task_ids"]]
    all_tasks = sorted({row["task_id"] for row in all_links})
    h = handoff.capture(journal, journal["sha256"], all_tasks, "reviewer-c", note_inputs, authorized=True)
    return (h, h["sha256"], local, local["sha256"], receipt, receipt["sha256"],
            plan, plan["sha256"], original, original["sha256"], journal, journal["sha256"],
            all_links, archives, note_inputs)


@pytest.fixture
def bound(ready, monkeypatch):
    return build(ready, monkeypatch)


def capture_bound(args):
    return supplement.capture(*args, authorized=True)


def response_rows(value, *, action="observation", previous=None):
    row = value["payload"]["associations"][0]
    return [{
        "task_id": row["task_id"],
        "association_ids": [row["association_id"]],
        "action": action,
        "note": "The local outcome requires independent interpretation.",
        "additional_evidence_references": [],
        "responds_to_event_sha256": previous,
    }]


def response(args, value, rows=None):
    return supplement.seal_response(value, value["sha256"], args[0], args[1], "reviewer-c",
                                    response_rows(value) if rows is None else rows, authorized=True)


def proposal_args(args, value, rows=None):
    rows = response_rows(value) if rows is None else rows
    sealed = response(args, value, rows)
    return (value, value["sha256"], sealed, sealed["sha256"], "reviewer-c", rows, *args)


def test_native_supplement_contains_only_explicit_exact_path_task_pairs(bound):
    args = list(bound)
    args[12] = args[12][:1]
    value = capture_bound(args)
    p = value["payload"]
    assert p["handoff_sha256"] == args[1]
    assert p["inspection_sha256"] == args[3]
    assert p["local_rerun_sha256"] == args[5]
    assert p["rerun_plan_sha256"] == args[7]
    assert p["changed_test_report_sha256"] == args[9]
    assert p["journal_sha256"] == args[11]
    assert p["selection_count"] == p["distinct_selected_path_count"] == p["distinct_selected_task_count"] == 1
    row = p["associations"][0]
    original = args[2]["payload"]["paths"][0]
    assert row["path"] == CHANGED
    assert row["task_id"] == args[12][0]["task_id"]
    assert row["inspection_path_sha256"] == gate.digest(original)
    assert row["association_id"] == supplement._row_id(args[3], gate.digest(original), CHANGED, row["task_id"])
    assert row["comparison_state"] == original["comparison_state"]
    assert row["local_reported_outcome_counts"] == original["local_reported_outcome_counts"]
    assert row["original_ci_reported_outcome_counts"] == original["original_ci_reported_outcome_counts"]
    assert all(p[key] is False for key in supplement.FLAGS)
    assert p["closed_task_count"] == p["closed_requirement_count"] == 0
    assert "Independent follow-up requested" not in str(value)
    assert "event-000001" not in str(value)
    assert supplement.verify(value, value["sha256"], *args, authorized=True) == value
    assert git(args[-1][-1][0], "status", "--porcelain") == ""


def test_order_of_explicit_associations_is_canonical(bound):
    args = list(bound)
    value = capture_bound(args)
    args[12] = list(reversed(args[12]))
    assert capture_bound(args) == value
    p = value["payload"]
    assert p["selection_count"] == len(args[12])
    assert p["distinct_selected_path_count"] == 1
    assert p["distinct_selected_task_count"] == len(args[12])
    assert len({row["association_id"] for row in p["associations"]}) == len(args[12])


def test_standard_response_and_snapshot_preserve_prior_journal(ready, monkeypatch, tmp_path):
    native, _ = ready
    original = event_chain(native[2])
    args = build(ready, monkeypatch, events=original)
    value = capture_bound(args)
    inputs = proposal_args(args, value)
    sealed = inputs[2]
    assert sealed["schema"] == handoff.RESPONSE
    row = sealed["payload"]["observations"][0]
    selected = value["payload"]["associations"][0]
    assert row["task_id"] == selected["task_id"]
    assert row["evidence_references"] == notes._evidence([
        {"kind": "test_observation", "sha256": value["sha256"]},
        {"kind": "test_observation", "sha256": args[3]},
        {"kind": "test_observation", "sha256": selected["association_id"]},
    ])
    proposal = supplement.propose_import(*inputs, authorized=True)
    p = proposal["payload"]
    assert proposal["schema"] == handoff.IMPORT
    assert p["expected_prior_event_count"] == len(original)
    assert p["expected_prior_event_sha256"] == [event["sha256"] for event in original]
    assert p["expected_prior_head_sha256"] == original[-1]["sha256"]
    assert p["proposed_event_count"] == 1
    assert p["proposed_events"][0]["payload"]["evidence_references"] == row["evidence_references"]
    assert p["operator_must_review_before_append"]
    assert not p["journal_mutated"]
    assert supplement.verify_import(proposal, proposal["sha256"], *inputs, authorized=True) == proposal
    receipt, events = supplement.prepare_snapshot(proposal, proposal["sha256"], *inputs, authorized=True)
    assert events[:len(original)] == original
    assert events[len(original):] == p["proposed_events"]
    assert receipt["payload"]["preserved_event_count"] == len(original)
    assert receipt["payload"]["appended_event_count"] == 1
    assert receipt["payload"]["candidate_journal"]["payload"]["closed_task_count"] == 0
    old = tmp_path / "original"
    write_events(old, original)
    old_bytes = {path.name: path.read_bytes() for path in old.iterdir()}
    target = tmp_path / "candidate"
    snapshot.write_candidate(target, receipt, events, old, args[-1][-1][0], authorized=True)
    assert notes._read_events(target, receipt["payload"]["event_sha256"]) == events
    assert {path.name: path.read_bytes() for path in old.iterdir()} == old_bytes


def test_same_task_multiple_path_associations_share_one_note_without_duplicate_evidence(graph, monkeypatch):
    root, *_ = graph
    write(root, EXTRA, "def test_synthetic():\n    assert True\n")
    commit(root, "integration-only test")
    ready = fixture(prepare(graph))
    args = list(build(ready, monkeypatch, paths=(CHANGED, EXTRA)))
    common = set.intersection(*(set(row["review_context_task_ids"]) for row in args[2]["payload"]["paths"]))
    assert common
    selected = sorted(common)[0]
    args[12] = [row for row in args[12] if row["task_id"] == selected]
    value = capture_bound(args)
    assert value["payload"]["distinct_selected_path_count"] == 2
    assert value["payload"]["distinct_selected_task_count"] == 1
    rows = response_rows(value)
    rows[0]["association_ids"] = [row["association_id"] for row in value["payload"]["associations"]]
    rows[0]["additional_evidence_references"] = [{"kind": "reviewer_document", "sha256": "a"*64}]
    sealed = response(args, value, rows)
    evidence = sealed["payload"]["observations"][0]["evidence_references"]
    assert len(evidence) == 5
    assert len({(row["kind"], row["sha256"]) for row in evidence}) == 5
    assert supplement.propose_import(*proposal_args(args, value, rows), authorized=True)["payload"]["proposed_event_count"] == 1


@pytest.mark.parametrize("kind", ["empty", "duplicate", "unknown_path", "unselected_task", "bad_digest",
                                  "wrong_scope", "extra_field", "bad_shape", "limit"])
def test_invalid_path_task_selection_is_rejected_before_native_replay(bound, monkeypatch, kind):
    args = list(bound)
    chosen = copy.deepcopy(args[12])
    if kind == "empty":
        chosen = []
    elif kind == "duplicate":
        chosen.append(chosen[0])
    elif kind == "unknown_path":
        chosen[0]["path"] = "tests_unit/unknown.py"
    elif kind == "unselected_task":
        chosen[0]["task_id"] = "f"*64
    elif kind == "bad_digest":
        chosen[0]["task_id"] = "HEAD"
    elif kind == "wrong_scope":
        chosen[0]["path"] = "../outside.py"
    elif kind == "extra_field":
        chosen[0]["approved"] = True
    elif kind == "bad_shape":
        chosen = "all"
    else:
        monkeypatch.setattr(supplement, "MAX_ASSOCIATIONS", 0)
    args[12] = chosen
    monkeypatch.setattr(inspect, "verify", lambda *a, **k: pytest.fail("invalid selection replayed"))
    with pytest.raises(ValueError):
        capture_bound(args)


@pytest.mark.parametrize("kind", ["handoff", "inspection", "report", "receipt", "plan", "journal"])
def test_independent_pins_checked_before_native_replay(bound, monkeypatch, kind):
    args = list(bound)
    args[{"handoff": 1, "inspection": 3, "receipt": 5, "plan": 7, "report": 9, "journal": 11}[kind]] = "f"*64
    monkeypatch.setattr(inspect, "verify", lambda *a, **k: pytest.fail("wrong pin replayed"))
    with pytest.raises(ValueError):
        capture_bound(args)


def test_resealed_changed_test_report_must_native_replay(bound, monkeypatch):
    args = list(bound)
    original = reseal(args[8], lambda p: p.update(changed_other_test_path_count=999))
    # Re-sealing all digest links is not evidence that the underlying
    # native source and supplemental archives reproduce.
    altered = reseal(args[2], lambda p: p.update(changed_test_report_sha256=original["sha256"]))
    args[2:4] = [altered, altered["sha256"]]
    args[8:10] = [original, original["sha256"]]
    with pytest.raises(ValueError):
        capture_bound(args)


def test_journal_advanced_requires_fresh_changed_test_evidence(ready, monkeypatch):
    args = list(build(ready, monkeypatch))
    original = event_chain(ready[0][2])[:1]
    note_inputs = capture_args(ready[0], original)
    journal = notes.capture(*note_inputs, authorized=True)
    h = handoff.capture(journal, journal["sha256"], args[0]["payload"]["selected_task_ids"],
                        "reviewer-c", note_inputs, authorized=True)
    args[:2] = [h, h["sha256"]]
    args[10:12] = [journal, journal["sha256"]]
    args[-1] = note_inputs
    monkeypatch.setattr(inspect, "verify", lambda *a, **k: pytest.fail("stale journal replayed"))
    with pytest.raises(ValueError, match="journal is stale"):
        capture_bound(args)


def test_inconsistent_retained_inspection_rejected_before_native_replay(bound, monkeypatch):
    args = list(bound)
    altered = reseal(args[2], lambda p: p["paths"][0].update(local_path_state="adverse_outcomes_reported"))
    args[2:4] = [altered, altered["sha256"]]
    monkeypatch.setattr(inspect, "verify", lambda *a, **k: pytest.fail("inconsistent inspection reached native replay"))
    with pytest.raises(ValueError, match="supplement local outcome state differs"):
        capture_bound(args)


def test_native_receipt_replay_not_replaced_by_consistent_retained_inspection(bound):
    args = list(bound)

    def edit(p):
        row = p["paths"][0]
        row["local_reported_outcome_counts"]["passed"] += 1
        row["local_minus_original_outcome_counts"]["passed"] += 1

    altered = reseal(args[2], edit)
    args[2:4] = [altered, altered["sha256"]]
    with pytest.raises(ValueError, match="does not reproduce"):
        capture_bound(args)


@pytest.mark.parametrize("kind", ["unknown", "duplicate", "cross_task", "empty", "withdrawal",
                                  "bad_prior", "extra_field", "extra_evidence", "duplicate_evidence", "label"])
def test_response_validation_preserves_existing_handoff_rules(bound, kind):
    value = capture_bound(bound)
    rows = response_rows(value)
    reviewer = "reviewer-c"
    row = rows[0]
    if kind == "unknown":
        row["association_ids"] = ["f"*64]
    elif kind == "duplicate":
        row["association_ids"] *= 2
    elif kind == "cross_task":
        row["task_id"] = "f"*64
    elif kind == "empty":
        row["association_ids"] = []
    elif kind == "withdrawal":
        row["action"] = "withdrawal"
    elif kind == "bad_prior":
        row.update(action="disagreement", responds_to_event_sha256="f"*64)
    elif kind == "extra_field":
        row["approved"] = True
    elif kind == "extra_evidence":
        row["additional_evidence_references"] = [{"kind": "reviewer_document", "sha256": "%064x" % i}
                                                for i in range(notes.MAX_EVIDENCE_PER_EVENT)]
    elif kind == "duplicate_evidence":
        row["additional_evidence_references"] = [{"kind": "test_observation", "sha256": value["sha256"]}]
    else:
        reviewer = "other-reviewer"
    with pytest.raises(ValueError):
        supplement.seal_response(value, value["sha256"], bound[0], bound[1], reviewer, rows, authorized=True)


def test_disagreement_requires_active_same_task_note(ready, monkeypatch):
    original_args = build(ready, monkeypatch)
    ident = original_args[12][0]["task_id"]
    event = note(ready[0][2], ident)
    args = list(build(ready, monkeypatch, events=[event]))
    args[12] = [row for row in args[12] if row["task_id"] == ident]
    value = capture_bound(args)
    rows = response_rows(value, action="disagreement", previous=event["sha256"])
    p = supplement.propose_import(*proposal_args(args, value, rows), authorized=True)["payload"]
    assert p["proposed_events"][0]["payload"]["responds_to_event_sha256"] == event["sha256"]
    withdrawal = note(ready[0][2], ident, 2, event["sha256"], action="withdrawal", responds_to=event["sha256"])
    args = list(build(ready, monkeypatch, events=[event, withdrawal]))
    args[12] = [row for row in args[12] if row["task_id"] == ident]
    value = capture_bound(args)
    with pytest.raises(ValueError, match="unavailable or cross-task"):
        response(args, value, response_rows(value, action="disagreement", previous=event["sha256"]))


def test_import_refuses_canonical_response_with_removed_binding(bound, monkeypatch):
    value = capture_bound(bound)
    args = list(proposal_args(bound, value))
    forged = reseal(args[2], lambda p: p["observations"][0].update(evidence_references=[]))
    args[2:4] = [forged, forged["sha256"]]
    monkeypatch.setattr(supplement, "verify", lambda *a, **k: pytest.fail("altered response replayed"))
    with pytest.raises(ValueError, match="response does not reproduce"):
        supplement.propose_import(*args, authorized=True)


@pytest.mark.parametrize("kind", ["authority", "order", "count", "association", "row_pin", "task", "closed"])
def test_resealed_supplement_cannot_change_association_or_authority(bound, kind):
    value = capture_bound(bound)

    def edit(p):
        if kind == "authority":
            p["supplement_establishes_approval"] = True
        elif kind == "order":
            p["associations"].reverse()
        elif kind == "count":
            p["distinct_selected_path_count"] += 1
        elif kind == "association":
            p["associations"][0]["association_id"] = "f"*64
        elif kind == "row_pin":
            p["associations"][0]["inspection_path_sha256"] = "f"*64
        elif kind == "task":
            p["associations"][0]["task_id"] = "f"*64
        else:
            p["associations"][0]["task_closed"] = True

    forged = reseal(value, edit)
    with pytest.raises(ValueError):
        supplement.seal_response(forged, forged["sha256"], bound[0], bound[1], "reviewer-c",
                                 response_rows(value), authorized=True)


def test_cli_native_supplement_response_and_import(bound, tmp_path, capsys):
    h, hpin, local, lpin, receipt, rpin, plan, ppin, report, cpin, journal, jpin, selected, archives, note_inputs = bound
    native = (note_inputs[-1], note_inputs[2], note_inputs[0])
    flags, events_dir = cli_files(native, tmp_path, note_inputs[4])
    archive_dir = tmp_path / "archives"
    archive_dir.mkdir()
    for version, raw in archives.items():
        (archive_dir / ("pytest-" + version + ".zip")).write_bytes(raw)
    flags += ["--archives", str(archive_dir)]
    for name, value, pin in (("handoff", h, hpin), ("inspection", local, lpin), ("receipt", receipt, rpin),
                             ("rerun-plan", plan, ppin), ("changed-test-report", report, cpin),
                             ("journal", journal, jpin)):
        path = tmp_path / (name + ".json")
        gate.write_json(path, value)
        flags += ["--" + name, str(path), "--" + name + "-sha256", pin]
    selection = tmp_path / "selection.json"
    gate.write_json(selection, selected)
    flags += ["--selection", str(selection)]
    out = tmp_path / "supplement.json"
    assert supplement.main(["capture", *flags, "--output", str(out)]) == 0
    value = gate.read_json(out)
    assert value == capture_bound(bound)
    assert capsys.readouterr().out.strip() == value["sha256"]
    flags += ["--supplement", str(out), "--supplement-sha256", value["sha256"]]
    verified = tmp_path / "verified.json"
    assert supplement.main(["verify", *flags, "--output", str(verified)]) == 0
    assert gate.read_json(verified) == value
    capsys.readouterr()
    rows = response_rows(value)
    response_input = tmp_path / "response-input.json"
    gate.write_json(response_input, rows)
    response_out = tmp_path / "response.json"
    reviewer_flags = ["--reviewer", "reviewer-c", "--response-input", str(response_input)]
    assert supplement.main(["seal-response", "--handoff", str(tmp_path / "handoff.json"),
                            "--handoff-sha256", hpin, "--supplement", str(out),
                            "--supplement-sha256", value["sha256"], *reviewer_flags,
                            "--confirm-private-custody", "--output", str(response_out)]) == 0
    sealed = gate.read_json(response_out)
    assert sealed == response(bound, value, rows)
    flags += [*reviewer_flags, "--response", str(response_out), "--response-sha256", sealed["sha256"]]
    proposal_out = tmp_path / "proposal.json"
    assert supplement.main(["propose-import", *flags, "--output", str(proposal_out)]) == 0
    proposal = gate.read_json(proposal_out)
    assert proposal == supplement.propose_import(*proposal_args(bound, value, rows), authorized=True)
    checked = tmp_path / "proposal-verified.json"
    assert supplement.main(["verify-import", *flags, "--proposal", str(proposal_out),
                            "--proposal-sha256", proposal["sha256"], "--output", str(checked)]) == 0
    assert gate.read_json(checked) == proposal
    assert supplement.main(["propose-import", *flags, "--output", str(proposal_out)]) == 2
    assert supplement.main(["propose-import", *flags, "--output", str(events_dir / "forbidden.json")]) == 2
    assert supplement.main(["propose-import", *flags, "--output", str(archive_dir / "forbidden.json")]) == 2

    candidate = tmp_path / "candidate"
    snapshot_out = tmp_path / "snapshot.json"
    snapshot_flags = [*flags, "--proposal", str(proposal_out), "--proposal-sha256", proposal["sha256"],
                      "--candidate-directory", str(candidate)]
    assert supplement.main(["prepare-snapshot", *snapshot_flags, "--output", str(snapshot_out)]) == 0
    receipt = gate.read_json(snapshot_out)
    assert notes._read_events(candidate, receipt["payload"]["event_sha256"]) == proposal["payload"]["proposed_events"]
    verified_snapshot = tmp_path / "verified-snapshot.json"
    assert supplement.main(["verify-snapshot", *snapshot_flags, "--snapshot", str(snapshot_out),
                            "--snapshot-sha256", receipt["sha256"], "--output", str(verified_snapshot)]) == 0
    assert gate.read_json(verified_snapshot) == receipt
    assert supplement.main(["prepare-snapshot", *snapshot_flags, "--output", str(tmp_path / "again.json")]) == 2
    assert supplement.main(["verify-snapshot", *snapshot_flags, "--snapshot", str(snapshot_out),
                            "--snapshot-sha256", receipt["sha256"],
                            "--output", str(candidate / "forbidden.json")]) == 2
    assert not list(events_dir.iterdir())



@pytest.mark.parametrize("kind", [
    "python_version", "minor", "original_minor", "original_format", "process_state",
    "process_exit", "local_counts", "original_counts", "local_state", "original_state",
    "delta_count", "delta_type", "incomparable_delta", "job_observation",
])
def test_retained_compact_metadata_must_be_self_consistent_before_response(bound, kind):
    value = capture_bound(bound)

    def edit(p):
        row = p["associations"][0]
        if kind == "python_version":
            p["local_python_version"] = "HEAD"
        elif kind == "minor":
            p["matching_original_python_minor"] = "3.11"
        elif kind == "original_minor":
            row["original_ci_python_version"] = "3.11"
        elif kind == "original_format":
            row["original_ci_report_format"] = "invented"
        elif kind == "process_state":
            p["execution_state_reported"] = "timed_out"
        elif kind == "process_exit":
            p["process_exit_code_reported"] = True
        elif kind == "local_counts":
            row["local_reported_outcome_counts"]["passed"] = -1
        elif kind == "original_counts":
            row["original_ci_reported_outcome_counts"]["failed"] = True
        elif kind == "local_state":
            row["local_path_state"] = "zero_reported_outcomes"
        elif kind == "original_state":
            row["original_ci_path_state"] = "receipt_not_available"
        elif kind == "delta_count":
            row["local_minus_original_outcome_counts"]["passed"] += 1
        elif kind == "delta_type":
            row["local_minus_original_outcome_counts"]["passed"] = "-1"
        elif kind == "incomparable_delta":
            row["original_ci_report_format"] = "legacy_junit_testcase_elements"
            row["comparison_state"] = "different_report_denominators"
        else:
            row["original_ci_job_required_success_observed"] = None

    forged = reseal(value, edit)
    with pytest.raises(ValueError):
        supplement.seal_response(forged, forged["sha256"], bound[0], bound[1], "reviewer-c",
                                 response_rows(value), authorized=True)


def test_legacy_denominators_are_retained_without_delta(prepared, monkeypatch):
    args = build(fixture(prepared, legacy=("3.12",)), monkeypatch)
    value = capture_bound(args)
    row = value["payload"]["associations"][0]
    assert row["comparison_state"] == "different_report_denominators"
    assert row["original_ci_report_format"] == "legacy_junit_testcase_elements"
    assert row["local_minus_original_outcome_counts"] is None
    assert response(args, value)["schema"] == handoff.RESPONSE


def test_unavailable_original_receipt_is_not_zero(prepared, monkeypatch):
    args = build(fixture(prepared, supplied=("3.9", "3.11")), monkeypatch)
    value = capture_bound(args)
    row = value["payload"]["associations"][0]
    assert row["original_ci_reported_outcome_counts"] is None
    assert row["original_ci_report_format"] is None
    assert row["comparison_state"] == "original_path_outcomes_unavailable"
    assert row["local_minus_original_outcome_counts"] is None
    assert response(args, value)["schema"] == handoff.RESPONSE


def test_response_sealing_does_not_claim_native_replay(bound, monkeypatch):
    value = capture_bound(bound)
    monkeypatch.setattr(changed, "verify", lambda *a, **k: pytest.fail("recipient sealing replayed native data"))
    monkeypatch.setattr(inspect, "verify", lambda *a, **k: pytest.fail("recipient sealing replayed local data"))
    sealed = response(bound, value)
    assert not sealed["payload"]["response_author_authenticated"]
    assert not sealed["payload"]["proposal_accepted"]


def test_snapshot_prepare_refuses_modified_response_before_any_snapshot_creation(bound, monkeypatch):
    value = capture_bound(bound)
    args = list(proposal_args(bound, value))
    proposal = supplement.propose_import(*args, authorized=True)
    altered = reseal(args[2], lambda p: p["observations"][0].update(note="Changed after approval."))
    args[2:4] = [altered, altered["sha256"]]
    monkeypatch.setattr(snapshot, "from_handoff", lambda *a, **k: pytest.fail("unverified response reached snapshot"))
    with pytest.raises(ValueError, match="response does not reproduce"):
        supplement.prepare_snapshot(proposal, proposal["sha256"], *args, authorized=True)



@pytest.mark.parametrize("version,minor", [
    ("3.9.0", "3.9"), ("3.11.12", "3.11"), ("3.12.4", "3.12"),
    ("3.13.1", None), ("10.0.1", None),
])
def test_shared_python_version_parser_accepts_literal_dots(version, minor):
    assert inspect._python_minor(version) == minor


@pytest.mark.parametrize("version", ["3x12x4", r"3\.12\.4", "3.12", "3.12.4rc1",
                                      "3.12.4\n", "03.12.4", "", None, 31204])
def test_shared_python_version_parser_refuses_noncanonical_versions(version):
    with pytest.raises(ValueError, match="interpreter version"):
        inspect._python_minor(version)
