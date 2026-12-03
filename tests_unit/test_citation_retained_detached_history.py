"""Historical detached revisions use native transports and fixed-prefix anchors."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_private_directory as private
from caeval import citation_retained_detached_history as history
from caeval import citation_retained_detached_history_cli as cli
from caeval import citation_retained_detached_pair as pair
from caeval import citation_retained_study_bundle_cli as native
from caeval import citation_retained_study_export as export
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_retained_detached_pair import native_exports


@pytest.fixture(scope="module", params=["matched", "protected"])
def historical(request):
    return native_exports(request.param, selected=["source_lineage", "group_integrity", "group_routing"])


def anchor(receipt, position=None):
    pins = receipt["payload"]["checkpoint_sha256s"]
    if position is None:
        position = len(pins)
    return {"position": position, "checkpoint_sha256": pins[position - 1]}


def reseal(receipt, **changes):
    p = copy.deepcopy(receipt["payload"])
    p.update(changes)
    return qual.seal(receipt["schema"], p)


def test_native_history_replays_both_scopes(historical):
    a, b = historical
    result = history.inspect([a, b, a])
    p = result["payload"]
    assert history.verify([a, b, a], result, result["sha256"]) == result
    assert p["snapshot_count"] == 3
    assert p["index_sha256s"] == [a[1], b[1], a[1]]
    assert p["distinct_index_count"] == 2
    assert p["distinct_reference_attachment_count"] == 2
    assert p["revisited_reference_attachment_count"] == 1
    assert p["native_adjacent_pair_inspection_count"] == 2
    assert p["all_supplied_detached_transports_inspected"]
    assert p["fixed_native_receipts_and_aggregate_margins_preserved"]
    assert p["revisited_reference_projections_consistent"]
    assert all(p[flag] is False for flag in history.FALSE_FLAGS)
    assert p["cell_reference_commitment_observations"] == (
        p["distinct_cell_reference_commitments"] +
        p["revisited_cell_reference_commitment_observations"])
    assert p["revisited_cell_reference_commitment_observations"] > 0
    assert p["latest_checkpoint_sha256"] == p["checkpoint_sha256s"][-1]
    assert p["classification"] == "restricted_research_metadata"


def test_checkpoint_chain_and_native_pair_receipts(historical):
    a, b = historical
    result = history.inspect([a, b, a])["payload"]
    previous = None
    for position, (receipt, snapshot) in enumerate(zip(result["checkpoints"], [a, b, a]), 1):
        p = qual.open_envelope(receipt, history.CHECKPOINT, result["checkpoint_sha256s"][position - 1])
        assert p["position"] == position
        assert p["previous_checkpoint_sha256"] == previous
        assert p["index_sha256"] == snapshot[1]
        previous = receipt["sha256"]
    assert result["checkpoints"][0]["payload"]["native_pair_inspection_sha256"] is None
    assert result["checkpoints"][1]["payload"]["native_pair_inspection_sha256"] == pair.inspect(*a, *b)["sha256"]
    assert result["checkpoints"][2]["payload"]["native_pair_inspection_sha256"] == pair.inspect(*b, *a)["sha256"]


def test_identical_snapshots_are_not_new_reference_evidence(historical):
    a = historical[0]
    p = history.inspect([a, a, a])["payload"]
    assert p["distinct_index_count"] == p["distinct_reference_attachment_count"] == 1
    assert p["revisited_reference_attachment_count"] == 2
    assert p["revisited_cell_reference_commitment_observations"] == 2 * p["distinct_cell_reference_commitments"]
    assert len(set(p["checkpoint_sha256s"])) == 3
    assert not p["history_completeness_independently_verified"]


def test_single_snapshot_produces_anchor_without_pair_claim(historical):
    result = history.inspect([historical[0]])
    p = result["payload"]
    assert p["snapshot_count"] == 1
    assert p["native_adjacent_pair_inspection_count"] == 0
    assert not p["anchor_pin_matched"]
    assert not p["chronological_order_independently_verified"]


def test_external_prefix_anchor_preserved_on_extension(historical):
    a, b = historical
    old = history.inspect([a, b])
    retained = anchor(old)
    new = history.inspect([a, b, a], anchor=retained)
    p = new["payload"]
    assert p["checkpoint_sha256s"][:2] == old["payload"]["checkpoint_sha256s"]
    assert p["expected_anchor"] == retained
    assert p["anchor_pin_matched"]
    assert history.verify([a, b, a], new, new["sha256"], anchor=retained) == new
    with pytest.raises(ValueError, match="anchor differs"):
        history.verify([a, b, a], new, new["sha256"])


def test_changed_prefix_rejected_before_suffix_read(historical, monkeypatch):
    a, b = historical
    retained = anchor(history.inspect([a, b]))
    calls = []
    original = export.inspect
    def track(index, pin, files):
        calls.append(pin)
        return original(index, pin, files)
    monkeypatch.setattr(export, "inspect", track)
    with pytest.raises(ValueError, match="independently retained checkpoint"):
        history.inspect([b, a, b], anchor=retained)
    assert calls == [b[1], a[1]]


def test_reordered_suffix_without_anchor_is_only_a_different_declared_sequence(historical):
    a, b = historical
    forward = history.inspect([a, b])
    reverse = history.inspect([b, a])
    assert forward["sha256"] != reverse["sha256"]
    assert not reverse["payload"]["chronological_order_independently_verified"]


@pytest.mark.parametrize("bad", [
    {"position": True, "checkpoint_sha256": "0"*64},
    {"position": 0, "checkpoint_sha256": "0"*64},
    {"position": 2, "checkpoint_sha256": "0"*64},
    {"position": 1, "checkpoint_sha256": "bad"},
    {"position": 1, "checkpoint_sha256": "0"*64, "extra": False},
])
def test_bad_anchor_refused_before_any_native_inspection(historical, monkeypatch, bad):
    monkeypatch.setattr(export, "inspect", lambda *args: pytest.fail("unexpected native inspection"))
    with pytest.raises(ValueError):
        history.inspect([historical[0]], anchor=bad)


def test_empty_or_overlong_history_refused_before_inspection(historical, monkeypatch):
    monkeypatch.setattr(export, "inspect", lambda *args: pytest.fail("unexpected native inspection"))
    for rows in ([], [historical[0]] * (history.MAX_SNAPSHOTS + 1)):
        with pytest.raises(ValueError):
            history.inspect(rows)


def test_all_pin_syntax_validated_before_first_snapshot(historical, monkeypatch):
    a, b = historical
    monkeypatch.setattr(export, "inspect", lambda *args: pytest.fail("unexpected native inspection"))
    with pytest.raises(ValueError):
        history.inspect([a, (b[0], "invalid", b[2])])


def test_wrong_second_independent_pin_rejected_before_its_members(historical, monkeypatch):
    a, b = historical
    calls = []
    original = export.inspect
    def track(index, pin, files):
        calls.append(pin)
        return original(index, pin, files)
    monkeypatch.setattr(export, "inspect", track)
    with pytest.raises(ValueError):
        history.inspect([a, (b[0], d("bad independent pin"), b[2])])
    assert calls == [a[1]]


def test_aggregate_byte_budget_refused_before_next_native_inspection(historical, monkeypatch):
    a, b = historical
    size = a[0]["payload"]["aggregate_canonical_receipt_bytes"] + len(qual.canonical(a[0]))
    monkeypatch.setattr(history, "MAX_HISTORY_BYTES", size)
    calls = []
    original = export.inspect
    def track(index, pin, files):
        calls.append(pin)
        return original(index, pin, files)
    monkeypatch.setattr(export, "inspect", track)
    with pytest.raises(ValueError, match="transport budget"):
        history.inspect([a, b])
    assert calls == [a[1]]


def test_reference_commitment_budget_refuses_instead_of_truncating(historical, monkeypatch):
    monkeypatch.setattr(history, "MAX_REFERENCE_COMMITMENTS", 0)
    with pytest.raises(ValueError, match="reference commitment budget"):
        history.inspect([historical[0]])


def test_every_snapshot_inspected_once_and_each_adjacent_pair_compared(historical, monkeypatch):
    a, b = historical
    reads, pairs = [], []
    original, compare = export.inspect, pair._inspect_verified
    def track(index, pin, files):
        reads.append(pin)
        return original(index, pin, files)
    def track_pair(left, lf, right, rf):
        pairs.append((left["sha256"], right["sha256"]))
        return compare(left, lf, right, rf)
    monkeypatch.setattr(export, "inspect", track)
    monkeypatch.setattr(pair, "_inspect_verified", track_pair)
    history.inspect([a, b, a])
    assert reads == [a[1], b[1], a[1]]
    assert pairs == [(a[1], b[1]), (b[1], a[1])]


def test_revisited_attachment_cannot_change_after_intervening_snapshot(historical):
    a, b = [item[0]["payload"] for item in historical]
    attachments = {a["reference_attachment_sha256"]: history._attachment_signature(a),
                   b["reference_attachment_sha256"]: history._attachment_signature(b)}
    results = {p["study_result_sha256"]: p["reference_attachment_sha256"] for p in (a, b)}
    assert history._check_revisited_attachment(a, attachments, results)
    altered = copy.deepcopy(a)
    altered["study_result_sha256"] = d("another result")
    with pytest.raises(ValueError, match="revisited detached attachment"):
        history._check_revisited_attachment(altered, attachments, results)
    altered = copy.deepcopy(a)
    altered["reference_attachment_sha256"] = d("new attachment")
    with pytest.raises(ValueError, match="result binds different"):
        history._check_revisited_attachment(altered, attachments, results)


def test_revisited_attachment_role_bound_commitment_must_match(historical):
    p = historical[0][0]["payload"]
    attachments = {p["reference_attachment_sha256"]: history._attachment_signature(p)}
    altered = copy.deepcopy(p)
    altered["entries"][0]["role_bound_sha256"] = d("altered")
    with pytest.raises(ValueError, match="member commitments"):
        history._check_revisited_attachment(altered, attachments, {})


def test_nonadjacent_reference_projection_conflict_detected(historical):
    a, b = historical
    scope = a[0]["payload"]["scope"]
    remembered = {}
    history._remember_references(scope, a[2], remembered)
    history._remember_references(scope, b[2], remembered)
    altered = copy.deepcopy(a[2])
    views = pair._view_index(scope, altered["original_report"]["payload"])
    row = next(r for v in views.values() for r in v["children"] if r["planned_task_counts"] is not None)
    row["comparison_report_sha256"] = d("altered comparison")
    with pytest.raises(ValueError, match="revisited detached cell reference"):
        history._remember_references(scope, altered, remembered)


def test_nonadjacent_integrity_projection_conflict_detected(historical):
    a, b = historical
    scope = a[0]["payload"]["scope"]
    remembered = {}
    history._remember_references(scope, a[2], remembered)
    history._remember_references(scope, b[2], remembered)
    altered = copy.deepcopy(a[2])
    views = pair._view_index(scope, altered["group_integrity"]["payload"])
    row = next(r for v in views.values() for r in v["cells"] if r["reference_counts"] is not None)
    row["reference_counts"]["missing_reviewer_count"] += 1
    with pytest.raises(ValueError, match="revisited detached cell reference"):
        history._remember_references(scope, altered, remembered)


def test_reference_keys_are_scoped_by_partition_and_response_cell():
    row = {"unit_id": "u", "arm_id": "a", "reference_status": "reference_not_supplied",
           "reference_report_sha256": None}
    key = history._reference_key("qualification", row)
    assert key != history._reference_key("external", row)
    assert key != history._reference_key("qualification", dict(row, arm_id="b"))
    assert key != history._reference_key("qualification", dict(row, unit_id="v"))
    assert key != history._reference_key("qualification", dict(row, reference_status="task_roster_unknown"))


@pytest.mark.parametrize("flag", history.FALSE_FLAGS)
def test_resealed_unestablished_authority_rejected_before_inspection(historical, monkeypatch, flag):
    a, b = historical
    result = history.inspect([a, b])
    altered = reseal(result, **{flag: True})
    monkeypatch.setattr(export, "inspect", lambda *args: pytest.fail("unexpected native inspection"))
    with pytest.raises(ValueError, match="unestablished authority"):
        history.verify([a, b], altered, altered["sha256"])


def test_wrong_receipt_index_order_refused_before_inspection(historical, monkeypatch):
    a, b = historical
    result = history.inspect([a, b])
    monkeypatch.setattr(export, "inspect", lambda *args: pytest.fail("unexpected native inspection"))
    with pytest.raises(ValueError, match="different index sequence"):
        history.verify([b, a], result, result["sha256"])


def test_resealed_checkpoint_conflict_rejected_during_replay(historical, monkeypatch):
    a, b = historical
    result = history.inspect([a, b])
    pins = list(result["payload"]["checkpoint_sha256s"])
    pins[0] = d("altered checkpoint")
    altered = reseal(result, checkpoint_sha256s=pins)
    calls = []
    original = export.inspect
    def track(index, pin, files):
        calls.append(pin)
        return original(index, pin, files)
    monkeypatch.setattr(export, "inspect", track)
    with pytest.raises(ValueError, match="checkpoint does not replay"):
        history.verify([a, b], altered, altered["sha256"])
    assert calls == [a[1]]


def test_resealed_count_change_rejected_even_when_checkpoints_match(historical):
    result = history.inspect(list(historical))
    altered = reseal(result, distinct_index_count=99)
    with pytest.raises(ValueError, match="receipt does not replay"):
        history.verify(list(historical), altered, altered["sha256"])


def publish(root, name, snapshot):
    index, pin, files = snapshot
    path = root / name
    private.publish_indexed_directory(path, files, index, native.MAX_DIRECTORY_BYTES)
    return ["--snapshot", str(path), pin]


def test_cli_history_and_replay_without_raw_evidence(historical, tmp_path, monkeypatch, capsys):
    tmp_path.chmod(0o700)
    a, b = historical
    args = [*publish(tmp_path, "first", a), *publish(tmp_path, "second", b)]
    monkeypatch.setattr(native, "_pre_inputs", lambda *args: pytest.fail("raw study read"))
    monkeypatch.setattr(native, "_reference_inputs", lambda *args: pytest.fail("raw reference read"))
    out = tmp_path / "history.json"
    assert cli.main(["inspect", *args, "--out", str(out)]) == 0
    receipt = private.read_private_file(out)
    assert receipt == history.inspect([a, b])
    checked = tmp_path / "verified.json"
    assert cli.main(["verify", *args, "--receipt", str(out), "--receipt-pin", receipt["sha256"],
                     "--out", str(checked)]) == 0
    assert private.read_private_file(checked) == receipt
    output = capsys.readouterr()
    assert str(tmp_path) not in output.out + output.err
    assert "Synthetic" not in output.out + output.err


def test_cli_bad_anchor_rejected_before_transport_open(historical, tmp_path, monkeypatch):
    tmp_path.chmod(0o700)
    monkeypatch.setattr(native, "_read_export", lambda *args, **kw: pytest.fail("unexpected transport open"))
    out = tmp_path / "refused.json"
    assert cli.main(["inspect", "--snapshot", "unused", historical[0][1],
                     "--anchor-position", "1", "--out", str(out)]) == 2
    assert not out.exists()


def test_cli_invalid_verification_receipt_before_transport_open(historical, tmp_path, monkeypatch):
    tmp_path.chmod(0o700)
    result = history.inspect(list(historical))
    altered = reseal(result, clinical_validation=True)
    receipt = tmp_path / "receipt.json"
    private.write_private_file(receipt, altered)
    monkeypatch.setattr(native, "_read_export", lambda *args, **kw: pytest.fail("unexpected transport open"))
    out = tmp_path / "refused.json"
    assert cli.main(["verify", "--snapshot", "first", historical[0][1],
                     "--snapshot", "second", historical[1][1],
                     "--receipt", str(receipt), "--receipt-pin", altered["sha256"],
                     "--out", str(out)]) == 2
    assert not out.exists()


def test_cli_second_header_budget_checked_before_members(historical, tmp_path, monkeypatch):
    tmp_path.chmod(0o700)
    a, b = historical
    args = [*publish(tmp_path, "first", a), *publish(tmp_path, "second", b)]
    size = a[0]["payload"]["aggregate_canonical_receipt_bytes"] + len(qual.canonical(a[0]))
    monkeypatch.setattr(history, "MAX_HISTORY_BYTES", size)
    calls = []
    original = private.read_indexed_directory
    def track(path, callback, limit, **kwargs):
        if str(path) != str(tmp_path / "second"):
            return original(path, callback, limit, **kwargs)
        def header(index):
            calls.append("index")
            return callback(index)
        kwargs["validate_member"] = lambda *args: pytest.fail("unexpected second member read")
        return original(path, header, limit, **kwargs)
    monkeypatch.setattr(private, "read_indexed_directory", track)
    out = tmp_path / "refused.json"
    assert cli.main(["inspect", *args, "--out", str(out)]) == 2
    assert calls == ["index"]
    assert not out.exists()
