"""Retained intake header validation stops source replay at first mismatch.

These are deliberately early gate tests. A forged yet self-consistent
index header with a new pin is not evidence that the underlying
transports match; the actual native derivation must reproduce every
member commitment. No successful receipt is emitted on a mismatch.
"""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_private_directory as private
from caeval import citation_retained_detached_history as history
from caeval import citation_retained_detached_workflow_intake as intake
from caeval import citation_retained_detached_workflow_intake_cli as cli
from caeval import citation_retained_study_bundle_cli as native
from caeval import citation_retained_study_export as export
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_retained_detached_workflow import native_history, reseal
from tests_unit.test_citation_retained_detached_workflow_intake import prepared_intake
from tests_unit.test_citation_retained_detached_workflow_intake_cli import prepared, put


def inputs(prepared_intake):
    fixture, index, files = prepared_intake
    spec, snapshots, computation, changes = fixture
    return spec, snapshots, computation, changes, index, files


def alter_entry(index, role, field, value):
    def edit(p):
        row = next(r for r in p["entries"] if r["role"] == role)
        row[field] = value
    return reseal(index, edit)


def replay(prepared_intake, expected, pin=None):
    spec, snapshots, computation, changes, original, files = inputs(prepared_intake)
    return intake.replay(spec, spec["sha256"], snapshots, expected["sha256"] if pin is None else pin,
                         joint_spec=computation, native_changes=changes, retained_index=expected)


def test_retained_header_replay_matches_digest_only_replay(prepared_intake):
    spec, snapshots, computation, changes, index, _ = inputs(prepared_intake)
    original = intake.replay(spec, spec["sha256"], snapshots, index["sha256"],
                             joint_spec=computation, native_changes=changes)
    assert replay(prepared_intake, index) == original


def test_wrong_retained_header_pin_refused_before_any_native_source_read(prepared_intake, monkeypatch):
    _, _, _, _, index, _ = inputs(prepared_intake)
    monkeypatch.setattr(export, "inspect", lambda *a: pytest.fail("native source read"))
    with pytest.raises(ValueError):
        replay(prepared_intake, index, d("wrong expected index"))


@pytest.mark.parametrize("role,field", [
    ("snapshot_01", "native_sha256"),
    ("snapshot_04", "native_sha256"),
    ("source_spec", "native_sha256"),
    ("native_change_01", "native_sha256"),
    ("joint_spec", "native_sha256"),
])
def test_retained_index_cannot_change_independently_supplied_commitment(prepared_intake, monkeypatch, role, field):
    _, _, _, _, index, _ = inputs(prepared_intake)
    bad = alter_entry(index, role, field, d("different source commitment"))
    monkeypatch.setattr(export, "inspect", lambda *a: pytest.fail("native source read"))
    with pytest.raises(ValueError, match="retained commitment"):
        replay(prepared_intake, bad)


def test_retained_joint_spec_role_bound_commitment_checked_before_source_reads(prepared_intake, monkeypatch):
    _, _, _, _, index, _ = inputs(prepared_intake)
    bad = alter_entry(index, "joint_spec", "role_bound_sha256", d("different role commitment"))
    monkeypatch.setattr(export, "inspect", lambda *a: pytest.fail("native source read"))
    with pytest.raises(ValueError, match="authenticated index"):
        replay(prepared_intake, bad)


def test_retained_source_spec_role_bound_commitment_checked_before_source_reads(prepared_intake, monkeypatch):
    _, _, _, _, index, _ = inputs(prepared_intake)
    bad = alter_entry(index, "source_spec", "role_bound_sha256", d("different role commitment"))
    monkeypatch.setattr(export, "inspect", lambda *a: pytest.fail("native source read"))
    with pytest.raises(ValueError, match="authenticated index"):
        replay(prepared_intake, bad)


@pytest.mark.parametrize("position", [1, 2, 3])
def test_wrong_retained_sensitivity_commitment_stops_before_later_native_sources(prepared_intake, position):
    spec, snapshots, computation, changes, index, _ = inputs(prepared_intake)
    role = intake._role("sensitivity", position)
    bad = alter_entry(index, role, "native_sha256", d("wrong derived sensitivity"))
    _, original = history._memory_loader(snapshots)
    calls = []
    def load(i, pin, check):
        calls.append(i)
        return original(i, pin, check)
    with pytest.raises(ValueError):
        intake._derive(spec, spec["sha256"], load, computation,
                       lambda *a: pytest.fail("optional change read"),
                       retained_index=bad, retained_pin=bad["sha256"])
    assert calls == list(range(position + 1))


@pytest.mark.parametrize("position", [1, 2, 3, 4])
def test_wrong_snapshot_role_binding_stops_at_that_occurrence(prepared_intake, position):
    spec, snapshots, computation, changes, index, _ = inputs(prepared_intake)
    role = intake._role("snapshot", position)
    bad = alter_entry(index, role, "role_bound_sha256", d("wrong role binding"))
    _, original = history._memory_loader(snapshots)
    calls = []
    def load(i, pin, check):
        calls.append(i)
        return original(i, pin, check)
    with pytest.raises(ValueError, match="authenticated index"):
        intake._derive(spec, spec["sha256"], load, computation,
                       lambda *a: pytest.fail("optional change read"),
                       retained_index=bad, retained_pin=bad["sha256"])
    assert calls == list(range(position))


def test_wrong_retained_history_receipt_refused_before_optional_change_reads(prepared_intake):
    spec, snapshots, computation, changes, index, _ = inputs(prepared_intake)
    bad = alter_entry(index, "history", "native_sha256", d("wrong history"))
    _, loader = history._memory_loader(snapshots)
    with pytest.raises(ValueError):
        intake._derive(spec, spec["sha256"], loader, computation,
                       lambda *a: pytest.fail("optional change read"),
                       retained_index=bad, retained_pin=bad["sha256"])


def test_wrong_retained_native_change_role_binding_stops_before_later_optional_read(prepared_intake):
    spec, snapshots, computation, changes, index, _ = inputs(prepared_intake)
    bad = alter_entry(index, "native_change_01", "role_bound_sha256", d("wrong optional binding"))
    _, loader = history._memory_loader(snapshots)
    calls = []
    def change(i, pin):
        calls.append(i)
        return changes[i]
    with pytest.raises(ValueError, match="authenticated index"):
        intake._derive(spec, spec["sha256"], loader, computation, change,
                       retained_index=bad, retained_pin=bad["sha256"])
    assert calls == [0]


def test_wrong_retained_plan_commitment_cannot_claim_successful_replay(prepared_intake):
    _, _, _, _, index, _ = inputs(prepared_intake)
    bad = alter_entry(index, "plan", "role_bound_sha256", d("wrong plan role binding"))
    with pytest.raises(ValueError, match="authenticated index"):
        replay(prepared_intake, bad)


def test_wrong_retained_report_commitment_cannot_claim_successful_replay(prepared_intake):
    _, _, _, _, index, _ = inputs(prepared_intake)
    bad = alter_entry(index, "report", "role_bound_sha256", d("wrong report role binding"))
    with pytest.raises(ValueError, match="authenticated index"):
        replay(prepared_intake, bad)


def test_retained_index_requires_pin_pair(prepared_intake, monkeypatch):
    spec, snapshots, computation, changes, index, _ = inputs(prepared_intake)
    monkeypatch.setattr(export, "inspect", lambda *a: pytest.fail("native source read"))
    with pytest.raises(ValueError, match="header and pin"):
        intake.derive(spec, spec["sha256"], snapshots, joint_spec=computation, native_changes=changes,
                      retained_index=index)
    with pytest.raises(ValueError, match="header and pin"):
        intake.derive(spec, spec["sha256"], snapshots, joint_spec=computation, native_changes=changes,
                      retained_pin=index["sha256"])


def test_cli_source_replay_accepts_independent_retained_index_header(prepared, tmp_path):
    p = prepared
    out = tmp_path / "source-replay-with-header.json"
    assert cli.main(["replay-source", *p["source"], *p["transport"],
                     "--retained-intake-index", str(p["directory"] / "index.json"),
                     "--intake-index-pin", p["expected"]["sha256"], "--out", str(out)]) == 0
    receipt = private.read_private_file(out)["payload"]
    assert receipt["intake_derivation_reproduced"]
    assert receipt["intake_index_sha256"] == p["expected"]["sha256"]
    assert receipt["source_transports_independently_inspected_in_this_operation"]
    assert not receipt["original_scientific_replay_established"]


def test_cli_wrong_header_pin_refused_before_source_directory_read(prepared, tmp_path, monkeypatch):
    p = prepared
    monkeypatch.setattr(native, "_read_export", lambda *a, **kw: pytest.fail("source directory opened"))
    out = tmp_path / "refused.json"
    assert cli.main(["replay-source", *p["source"], *p["transport"],
                     "--retained-intake-index", str(p["directory"] / "index.json"),
                     "--intake-index-pin", d("wrong pin"), "--out", str(out)]) == 2
    assert not out.exists()


def test_cli_derived_member_mismatch_stops_subsequent_source_directory_reads(prepared, tmp_path, monkeypatch):
    p = prepared
    bad = alter_entry(p["expected"], "sensitivity_01", "native_sha256", d("wrong derived commitment"))
    path = put(tmp_path, "wrong-derived-index.json", bad)
    original = native._read_export
    reads = []
    def track(path, pin, **kwargs):
        reads.append(path)
        return original(path, pin, **kwargs)
    monkeypatch.setattr(native, "_read_export", track)
    out = tmp_path / "refused.json"
    assert cli.main(["replay-source", *p["source"], *p["transport"],
                     "--retained-intake-index", str(path),
                     "--intake-index-pin", bad["sha256"], "--out", str(out)]) == 2
    assert reads == [p["first"], p["second"]]
    assert not out.exists()


@pytest.mark.parametrize("position", [1, 2, 3, 4])
def test_retained_snapshot_role_commitment_is_checked_before_transport_members(prepared_intake, monkeypatch, position):
    spec, snapshots, computation, changes, index, _ = inputs(prepared_intake)
    bad = alter_entry(index, intake._role("snapshot", position), "role_bound_sha256", d("wrong role binding"))
    calls = []
    original = export.inspect
    def track(index, pin, files):
        calls.append(pin)
        return original(index, pin, files)
    monkeypatch.setattr(export, "inspect", track)
    with pytest.raises(ValueError, match="authenticated index"):
        replay(prepared_intake, bad)
    assert calls == [snapshot[1] for snapshot in snapshots[:position - 1]]


def test_cli_retained_header_refuses_first_snapshot_before_member_reader(prepared, tmp_path, monkeypatch):
    p = prepared
    bad = alter_entry(p["expected"], "snapshot_01", "role_bound_sha256", d("wrong role binding"))
    path = put(tmp_path, "wrong-snapshot-binding.json", bad)
    # The source spec and retained intake index themselves are private
    # single-file reads. The native indexed reader must fail in its
    # roster callback before attempting any source transport members.
    if private.supported():
        monkeypatch.setattr(private, "_read_members", lambda *a, **kw: pytest.fail("native members opened"))
    else:
        monkeypatch.setattr(private, "_read_path", lambda *a, **kw: pytest.fail("native members opened"))
    out = tmp_path / "refused.json"
    assert cli.main(["replay-source", *p["source"], *p["transport"],
                     "--retained-intake-index", str(path),
                     "--intake-index-pin", bad["sha256"], "--out", str(out)]) == 2
    assert not out.exists()


def test_retained_header_wrong_source_spec_association_refused_before_any_source_read(prepared_intake, monkeypatch):
    _, _, _, _, index, _ = inputs(prepared_intake)
    bad = reseal(index, lambda p: p.update(source_spec_sha256=d("different source specification")))
    monkeypatch.setattr(export, "inspect", lambda *a: pytest.fail("source transport opened"))
    with pytest.raises(ValueError, match="different source spec"):
        replay(prepared_intake, bad)


def test_retained_header_byte_denominator_mismatch_refused_before_source_read(prepared_intake, monkeypatch):
    _, _, _, _, index, _ = inputs(prepared_intake)
    bad = reseal(index, lambda p: p.update(
        aggregate_canonical_member_bytes=p["aggregate_canonical_member_bytes"] + 1))
    monkeypatch.setattr(export, "inspect", lambda *a: pytest.fail("source transport opened"))
    with pytest.raises(ValueError, match="byte denominator"):
        replay(prepared_intake, bad)


def test_retained_header_cannot_claim_original_scientific_replay(prepared_intake, monkeypatch):
    _, _, _, _, index, _ = inputs(prepared_intake)
    bad = reseal(index, lambda p: p.update(original_scientific_replay_established=True))
    monkeypatch.setattr(export, "inspect", lambda *a: pytest.fail("source transport opened"))
    with pytest.raises(ValueError, match="unestablished authority"):
        replay(prepared_intake, bad)
