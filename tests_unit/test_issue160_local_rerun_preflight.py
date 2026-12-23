"""Metadata-only batch preflight must not claim native replay or propose notes."""
import copy
from pathlib import Path

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_local_rerun_batch as batch
from tools import issue160_local_rerun_batch_directory as assembly
from tools import issue160_local_rerun_handoff as supplement
from tools import issue160_local_rerun_inspection as inspect
from tools import issue160_multi_dependency_content as content
from tools import issue160_native_changed_test_evidence as changed
from tools import issue160_native_source_reconciliation_view as view
from tools import issue160_private_combined_replay as bundle
from tools import issue160_private_review_batch as ordinary
from tools import issue160_private_review_handoff as handoff
from tools import issue160_private_review_snapshot as snapshot
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_native_changed_test_evidence import CHANGED, ready
from tests_unit.test_issue160_local_rerun_handoff import bound, build, response_rows
from tests_unit.test_issue160_local_rerun_batch import item_for, roster, frozen, ready_batch
from tests_unit.test_issue160_local_rerun_batch_directory import prepared_batch
from tests_unit.test_issue160_local_rerun_acceptance import published
from tests_unit.test_issue160_private_review_notes import event_chain


def capture(inputs, **kwargs):
    return batch.preflight(*inputs[:-1], authorized=True, **kwargs)


def freeze_items(args, items):
    return frozen(args, items)


def forbid_replay(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("metadata-only preflight attempted native replay or journal publication")
    monkeypatch.setattr(changed, "verify", unexpected)
    monkeypatch.setattr(inspect, "verify", unexpected)
    monkeypatch.setattr(ordinary, "capture", unexpected)
    monkeypatch.setattr(snapshot, "from_batch", unexpected)
    monkeypatch.setattr(gate, "Git", unexpected)


def test_preflight_has_exact_input_commitments_without_replay(ready_batch, monkeypatch):
    forbid_replay(monkeypatch)
    plan, plan_pin, journal, jp, report, rp, items, archives, native = ready_batch
    value = capture(ready_batch)
    p = value["payload"]
    assert value["schema"] == batch.PREFLIGHT
    assert p["local_batch_plan_sha256"] == plan_pin
    assert p["ordinary_batch_plan_sha256"] == plan["payload"]["ordinary_batch_plan_sha256"]
    assert p["journal_sha256"] == jp
    assert p["changed_test_report_sha256"] == rp
    assert p["native_provider_review_sha256"] == report["payload"]["native_provider_review_sha256"]
    assert p["candidate_tree_sha256"] == report["payload"]["candidate_tree_sha256"]
    assert p["identity"] == report["payload"]["identity"]
    assert p["resolution_sha256"] is None
    assert p["prior_event_count"] == 0
    assert p["prior_head_sha256"] is None
    assert p["response_count"] == p["observation_count"] == 2
    assert p["prospective_event_count_if_native_replay_succeeds"] == 2
    assert p["distinct_local_inspection_count"] == 1
    assert p["selected_association_reference_count"] == 2
    assert p["distinct_selected_association_count"] == p["distinct_cited_association_count"] == 1
    assert p["distinct_uncited_association_count"] == 0
    assert p["observation_association_reference_count"] == 2
    assert p["distinct_selected_path_count"] == p["distinct_cited_path_count"] == 1
    assert p["distinct_selected_task_count"] == p["distinct_cited_task_count"] == 1
    assert p["total_item_canonical_size_bytes"] == sum(len(gate.canonical(item)) for item in items)
    for index, (row, item, declared) in enumerate(zip(p["ordered_response_rows"], items, roster(items)), 1):
        assert row["response_ordinal"] == index
        assert all(row[key] == declared[key] for key in batch.PIN_FIELDS)
        assert row["selected_association_ids"] == row["cited_association_ids"]
        assert row["uncited_association_ids"] == []
        assert row["item_canonical_size_bytes"] == len(gate.canonical(item))
        assert row["selected_paths"] == row["cited_paths"] == [CHANGED]
        assert row["observations"][0]["observation_ordinal"] == 1
        assert row["observations"][0]["action"] == "observation"
        assert not row["observations"][0]["task_closed"]
        assert item["response_input"][0]["note"] not in str(value)
        assert item["response"]["payload"]["reviewer_label"] not in str(value)
    group = p["inspection_rows"][0]
    assert group["inspection_sha256"] == items[0]["inspection"]["sha256"]
    assert group["local_rerun_sha256"] == items[0]["receipt"]["sha256"]
    assert group["rerun_plan_sha256"] == items[0]["rerun_plan"]["sha256"]
    assert group["response_ordinals"] == [1, 2]
    assert group["response_reference_count"] == 2
    assert group["distinct_selected_association_count"] == 1
    assert not group["native_source_commitments_replayed"]
    assert not group["test_execution_reproduced"]
    assert all(p[key] is False for key in batch.PREFLIGHT_FLAGS)
    assert p["retained_input_bindings_checked"] and p["native_replay_required"]
    assert p["closed_task_count"] == p["closed_requirement_count"] == 0
    assert capture(ready_batch) == value
    assert batch.verify_preflight(value, value["sha256"], *ready_batch[:-1], authorized=True) == value


def test_preflight_distinguishes_selected_but_uncited_associations(bound):
    h = bound[0]
    value = supplement._project(h, h["sha256"], bound[2], bound[3], bound[8], bound[9], bound[12])
    assert len(value["payload"]["associations"]) > 1
    response_input = response_rows(value)
    response = supplement.seal_response(value, value["sha256"], h, h["sha256"], "reviewer-c",
                                        response_input, authorized=True)
    item = item_for(bound)
    item.update(handoff=h, supplement=value, response=response, response_input=response_input)
    p = capture(freeze_items(bound, [item]))["payload"]
    row = p["ordered_response_rows"][0]
    assert p["distinct_selected_association_count"] == len(bound[12])
    assert p["distinct_cited_association_count"] == 1
    assert p["distinct_uncited_association_count"] == len(bound[12]) - 1
    assert row["cited_association_ids"] == response_input[0]["association_ids"]
    assert set(row["uncited_association_ids"]) == set(row["selected_association_ids"]) - set(row["cited_association_ids"])
    assert p["distinct_selected_task_count"] > p["distinct_cited_task_count"]
    assert p["observation_count"] == 1


def test_preflight_distinct_inspections_are_not_collapsed_by_path(bound):
    other = list(bound)
    receipt = reseal(other[4], lambda p: p.update(python_version="3.11.12"))
    other[4:6] = [receipt, receipt["sha256"]]
    local = inspect.inspect(other[-1][-1][0], receipt, receipt["sha256"], other[6], other[7],
                            other[8], other[9], authorized=True)
    other[2:4] = [local, local["sha256"]]
    items = [item_for(bound), item_for(other, reviewer="reviewer-d")]
    p = capture(freeze_items(bound, items))["payload"]
    assert p["distinct_local_inspection_count"] == p["distinct_selected_association_count"] == 2
    assert p["distinct_cited_path_count"] == 1
    assert [row["response_ordinals"] for row in p["inspection_rows"]] == [[1], [2]]
    assert [row["local_python_version"] for row in p["inspection_rows"]] == ["3.12.4", "3.11.12"]


def test_preflight_order_and_prior_event_denominators(ready, monkeypatch):
    native, _ = ready
    original = event_chain(native[2])[:1]
    args = build(ready, monkeypatch, events=original)
    items = [item_for(args), item_for(args, reviewer="reviewer-d")]
    a = capture(freeze_items(args, items))
    b = capture(freeze_items(args, list(reversed(items))))
    assert a["sha256"] != b["sha256"]
    p = a["payload"]
    assert p["prior_event_count"] == 1
    assert p["prior_head_sha256"] == original[0]["sha256"]
    assert p["prospective_event_count_if_native_replay_succeeds"] == 3
    assert not p["response_order_authenticated"]
    assert not p["journal_replayed"]
    assert original[0]["payload"]["note"] not in str(a)
    assert b["payload"]["ordered_response_rows"][0]["response_sha256"] == items[1]["response"]["sha256"]


def test_archive_byte_pins_are_explicit_but_contents_are_unverified(ready_batch, monkeypatch):
    forbid_replay(monkeypatch)
    args = list(ready_batch)
    args[7] = {"3.12": b"not an archive"}
    value = capture(args)
    p = value["payload"]
    rows = {row["python_version"]: row for row in p["archive_rows"]}
    assert list(rows) == ["3.9", "3.11", "3.12"]
    assert p["supplied_archive_count"] == 1
    assert p["total_supplied_archive_bytes"] == len(b"not an archive")
    assert rows["3.12"]["archive_sha256"] == bundle._sha(b"not an archive")
    assert rows["3.12"]["archive_size_bytes"] == len(b"not an archive")
    assert rows["3.12"]["archive_supplied"]
    assert rows["3.9"]["archive_sha256"] is None
    assert rows["3.9"]["archive_size_bytes"] is None
    assert not rows["3.9"]["archive_supplied"]
    assert rows["3.9"]["retained_receipt_sha256"] is not None
    assert all(not row["archive_contents_verified"] for row in rows.values())
    args[7] = {"3.12": b"different archive bytes"}
    with pytest.raises(ValueError, match="does not reproduce"):
        batch.verify_preflight(value, value["sha256"], *args[:-1], authorized=True)


@pytest.mark.parametrize("kind", ["unknown_environment", "empty", "wrong_type", "oversize", "total"])
def test_invalid_archive_byte_roster_fails_before_response_processing(ready_batch, monkeypatch, kind):
    args = list(ready_batch)
    if kind == "unknown_environment":
        args[7] = {"3.13": b"data"}
    elif kind == "empty":
        args[7] = {"3.12": b""}
    elif kind == "wrong_type":
        args[7] = {"3.12": "data"}
    elif kind == "oversize":
        monkeypatch.setattr(batch.tested, "MAX_ARCHIVE_BYTES", 1)
    else:
        monkeypatch.setattr(batch.tested, "MAX_TOTAL_ARCHIVE_BYTES", 1)
    monkeypatch.setattr(batch, "_item", lambda *a, **k: pytest.fail("invalid archives reached items"))
    with pytest.raises(ValueError):
        capture(args)


@pytest.mark.parametrize("kind", ["missing", "extra", "reordered", "tampered", "pin", "authorization"])
def test_bad_preflight_inputs_fail_without_native_replay(ready_batch, monkeypatch, kind):
    forbid_replay(monkeypatch)
    args = list(ready_batch)
    kwargs = {"authorized": True}
    if kind == "missing":
        args[6] = args[6][:1]
    elif kind == "extra":
        args[6] = args[6] + args[6][:1]
    elif kind == "reordered":
        args[6] = list(reversed(args[6]))
    elif kind == "tampered":
        args[6] = copy.deepcopy(args[6])
        args[6][1]["response_input"][0]["note"] = "modified"
    elif kind == "pin":
        args[1] = "f"*64
    else:
        kwargs["authorized"] = False
    with pytest.raises(ValueError):
        batch.preflight(*args[:-1], **kwargs)


@pytest.mark.parametrize("kind", ["missing", "unpaired", "wrong_pin", "wrong_schema", "unexpected"])
def test_exact_resolution_commitment_checked_before_replay(ready_batch, monkeypatch, kind):
    forbid_replay(monkeypatch)
    report = ready_batch[4]
    resolution = gate.seal(content.RESOLUTIONS, {"synthetic": True})
    pin = resolution["sha256"]
    altered_report = reseal(report, lambda p: p.update(resolutions_sha256=pin))
    args = {"resolutions": resolution, "resolutions_pin": pin}
    if kind == "missing":
        args = {"resolutions": None, "resolutions_pin": None}
    elif kind == "unpaired":
        args["resolutions"] = None
    elif kind == "wrong_pin":
        args["resolutions_pin"] = "f"*64
    elif kind == "wrong_schema":
        resolution = gate.seal("other/1", {"synthetic": True})
        args = {"resolutions": resolution, "resolutions_pin": resolution["sha256"]}
        altered_report = reseal(report, lambda p: p.update(resolutions_sha256=resolution["sha256"]))
    else:
        altered_report = report
    with pytest.raises(ValueError):
        batch._resolution_scope(altered_report, **args)


def test_resolution_metadata_only_check_accepts_exact_envelope(ready_batch):
    resolution = gate.seal(content.RESOLUTIONS, {"synthetic": True})
    altered = reseal(ready_batch[4], lambda p: p.update(resolutions_sha256=resolution["sha256"]))
    assert batch._resolution_scope(altered, resolution, resolution["sha256"]) is None


@pytest.mark.parametrize("kind", ["authority", "selected_count", "archive_digest", "response_order", "pin"])
def test_preflight_verification_rejects_resealed_authority_and_accounting(ready_batch, kind):
    value = capture(ready_batch)
    pin = value["sha256"]
    if kind == "pin":
        pin = "f"*64
    else:
        def edit(p):
            if kind == "authority":
                p["canonical_batch_proposal_created"] = True
            elif kind == "selected_count":
                p["distinct_selected_association_count"] += 1
            elif kind == "archive_digest":
                p["archive_rows"][0]["archive_sha256"] = "f"*64
            else:
                p["ordered_response_rows"].reverse()
        value = reseal(value, edit)
        pin = value["sha256"]
    with pytest.raises(ValueError):
        batch.verify_preflight(value, pin, *ready_batch[:-1], authorized=True)


def metadata_flags(published):
    values = published.flags
    names = ("journal", "journal-sha256", "changed-test-report", "changed-test-report-sha256", "archives")
    result = ["--confirm-private-custody"]
    for name in names:
        key = "--" + name
        result += [key, values[values.index(key) + 1]]
    return result


def test_cli_preflight_without_repository_or_native_inputs(published, tmp_path, monkeypatch, capsys):
    forbid_replay(monkeypatch)
    monkeypatch.setattr(view, "cli_inputs", lambda *a: pytest.fail("metadata command loaded native inputs"))
    flags = metadata_flags(published)
    direct, loose = tmp_path / "direct.json", tmp_path / "loose.json"
    assert batch.main(["preflight", *flags, *published.directory_flags, "--output", str(direct)]) == 0
    value = gate.read_json(direct)
    assert capsys.readouterr().out.strip() == value["sha256"]
    assert batch.main(["preflight", *flags, *published.loose_flags, "--output", str(loose)]) == 0
    assert gate.read_json(loose) == value
    verified = tmp_path / "verified.json"
    assert batch.main(["verify-preflight", *flags, *published.directory_flags, "--preflight", str(direct),
                       "--preflight-sha256", value["sha256"], "--output", str(verified)]) == 0
    assert gate.read_json(verified) == value
    assert batch.main(["preflight", *flags, *published.directory_flags, "--output", str(direct)]) == 2
    assert batch.main(["preflight", *flags, *published.directory_flags,
                       "--output", str(published.root / "forbidden.json")]) == 2
    assert not list(published.events.iterdir())


def test_preflight_and_native_capture_use_same_validated_roster(ready_batch):
    pre = capture(ready_batch)["payload"]
    proposal = batch.capture(*ready_batch, authorized=True)["payload"]
    assert pre["observation_count"] == proposal["proposed_event_count"]
    for key in ("response_count", "distinct_local_inspection_count", "selected_association_reference_count",
                "distinct_selected_association_count", "distinct_selected_path_count", "distinct_selected_task_count"):
        assert pre[key] == proposal[key]
    assert not pre["original_native_report_reproduced"]
    assert proposal["original_native_report_reproduced"]
    assert not pre["retained_local_inspections_reproduced"]
    assert proposal["retained_local_inspections_reproduced"]



def test_reviewed_preflight_guard_preserves_canonical_native_proposal(ready_batch, monkeypatch):
    pre = capture(ready_batch)
    original = batch.capture(*ready_batch, authorized=True)
    checked = []
    native = batch._preflight

    def counted(*args, **kwargs):
        checked.append(1)
        return native(*args, **kwargs)

    monkeypatch.setattr(batch, "_preflight", counted)
    guarded = batch.capture(*ready_batch, expected_preflight=pre, expected_preflight_pin=pre["sha256"],
                            authorized=True)
    assert guarded == original
    assert checked == [1]


@pytest.mark.parametrize("kind", ["missing_pin", "missing_document", "wrong_pin", "wrong_schema", "authority",
                                  "closed_count", "changed_archive", "changed_order", "changed_accounting"])
def test_reviewed_preflight_guard_refuses_changed_inputs_before_native_replay(ready_batch, monkeypatch, kind):
    pre = capture(ready_batch)
    args = list(ready_batch)
    expected, pin = pre, pre["sha256"]
    if kind == "missing_pin":
        pin = None
    elif kind == "missing_document":
        expected = None
    elif kind == "wrong_pin":
        pin = "f"*64
    elif kind == "wrong_schema":
        expected = gate.seal("other/1", pre["payload"])
        pin = expected["sha256"]
    elif kind == "authority":
        expected = reseal(pre, lambda p: p.update(original_native_report_reproduced=True))
        pin = expected["sha256"]
    elif kind == "closed_count":
        expected = reseal(pre, lambda p: p.update(closed_task_count=1))
        pin = expected["sha256"]
    elif kind == "changed_archive":
        args[7] = dict(args[7], **{"3.12": b"changed archive"})
    elif kind == "changed_order":
        args[6] = list(reversed(args[6]))
        args[0] = batch.freeze(*args[2:6], roster(args[6]), authorized=True)
        args[1] = args[0]["sha256"]
    else:
        expected = reseal(pre, lambda p: p.update(observation_count=999))
        pin = expected["sha256"]
    forbid_replay(monkeypatch)
    with pytest.raises(ValueError):
        batch.capture(*args, expected_preflight=expected, expected_preflight_pin=pin, authorized=True)


def test_native_capture_guard_does_not_skip_native_verification(ready_batch, monkeypatch):
    pre = capture(ready_batch)
    def failed(*args, **kwargs):
        raise ValueError("synthetic original native report failed")
    monkeypatch.setattr(changed, "verify", failed)
    with pytest.raises(ValueError, match="native report failed"):
        batch.capture(*ready_batch, expected_preflight=pre, expected_preflight_pin=pre["sha256"], authorized=True)


def test_guarded_cli_proposal_and_snapshot_match_unguarded_contract(published, tmp_path):
    flags = metadata_flags(published)
    preflight_path = tmp_path / "preflight.json"
    assert batch.main(["preflight", *flags, *published.directory_flags, "--output", str(preflight_path)]) == 0
    pre = gate.read_json(preflight_path)
    guarded = ["--expected-preflight", str(preflight_path), "--expected-preflight-sha256", pre["sha256"]]
    native = [*published.flags, *published.directory_flags, *guarded]
    proposal = tmp_path / "proposal.json"
    assert batch.main(["capture", *native, "--output", str(proposal)]) == 0
    value = gate.read_json(proposal)
    assert value == batch.capture(published.plan, published.plan["sha256"], *published.common,
                                  published.items, *published.native, authorized=True)
    checked = tmp_path / "checked.json"
    args = [*native, "--proposal", str(proposal), "--proposal-sha256", value["sha256"]]
    assert batch.main(["verify", *args, "--output", str(checked)]) == 0
    assert gate.read_json(checked) == value
    receipt = tmp_path / "receipt.json"
    candidate = tmp_path / "candidate"
    args += ["--candidate-directory", str(candidate)]
    assert batch.main(["prepare-snapshot", *args, "--output", str(receipt)]) == 0
    snap = gate.read_json(receipt)
    verified = tmp_path / "verified.json"
    assert batch.main(["verify-snapshot", *args, "--snapshot", str(receipt),
                       "--snapshot-sha256", snap["sha256"], "--output", str(verified)]) == 0
    assert gate.read_json(verified) == snap
    assert not list(published.events.iterdir())


def test_guarded_cli_wrong_pin_refused_before_loading_native_inputs(published, tmp_path, monkeypatch):
    flags = metadata_flags(published)
    preflight_path = tmp_path / "preflight.json"
    assert batch.main(["preflight", *flags, *published.directory_flags, "--output", str(preflight_path)]) == 0
    monkeypatch.setattr(view, "cli_inputs", lambda *a: pytest.fail("wrong preflight loaded native inputs"))
    output = tmp_path / "refused.json"
    assert batch.main(["capture", *published.flags, *published.directory_flags,
                       "--expected-preflight", str(preflight_path), "--expected-preflight-sha256", "f"*64,
                       "--output", str(output)]) == 2
    assert not output.exists()


def test_unmodified_module_can_preflight_synthetic_metadata(published, tmp_path):
    import subprocess
    import sys

    root = Path(batch.__file__).resolve().parents[1]
    out = tmp_path / "module-preflight.json"
    command = [sys.executable, "-m", "tools.issue160_local_rerun_batch", "preflight",
               *metadata_flags(published), *published.directory_flags, "--output", str(out)]
    result = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0
    value = gate.read_json(out)
    assert result.stdout.strip() == value["sha256"]
    assert not result.stderr.strip()
    assert value["payload"]["native_replay_required"]
    assert not value["payload"]["original_native_report_reproduced"]
    assert not value["payload"]["canonical_batch_proposal_created"]
    assert value["payload"]["response_count"] == 2
