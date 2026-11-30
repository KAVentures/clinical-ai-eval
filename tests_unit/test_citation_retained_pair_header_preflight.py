"""Pinned pair-header constraints before reference-dependent member reads."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_private_directory as private
from caeval import citation_retained_detached_pair as pair
from caeval import citation_retained_study_bundle_cli as cli
from caeval import citation_retained_study_export as export
from tests_unit.test_citation_retained_detached_pair import native_exports, publish
from tests_unit.test_citation_applicability import d


@pytest.fixture(scope="module", params=["matched", "protected"])
def historical(request):
    return native_exports(request.param)


def mutate(index, modify):
    payload = copy.deepcopy(index["payload"])
    modify(payload)
    return qual.seal(export.INDEX, payload)


def entry(payload, role):
    return next(row for row in payload["entries"] if row["role"] == role)


def preflight(a, b):
    return pair.preflight_indexes(a, a["sha256"], b, b["sha256"])


def test_native_reference_revisions_have_compatible_index_commitments(historical):
    a, b = [item[0] for item in historical]
    assert preflight(a, b) == a["payload"]["scope"]
    assert preflight(b, a) == b["payload"]["scope"]
    assert preflight(a, a) == a["payload"]["scope"]


@pytest.mark.parametrize("role", ["pre_reference_lock", "handoff_design", "source_lineage"])
@pytest.mark.parametrize("field", ["native_sha256", "role_bound_sha256"])
def test_changed_frozen_commitment_rejected(historical, role, field):
    a, b = [item[0] for item in historical]
    changed = mutate(b, lambda p: entry(p, role).__setitem__(field, d("other commitment")))
    export._index_header(changed, changed["sha256"])
    with pytest.raises(ValueError, match="frozen native commitment"):
        preflight(a, changed)


@pytest.mark.parametrize("role", ["pre_reference_lock", "handoff_design", "source_lineage"])
def test_changed_frozen_byte_count_rejected(historical, role):
    a, b = [item[0] for item in historical]
    def change(p):
        entry(p, role)["canonical_bytes"] += 1
        p["aggregate_canonical_receipt_bytes"] += 1
    changed = mutate(b, change)
    export._index_header(changed, changed["sha256"])
    with pytest.raises(ValueError, match="frozen native commitment"):
        preflight(a, changed)


def test_source_lineage_omission_cannot_change_frozen_selection(historical):
    a, b = [item[0] for item in historical]
    def change(p):
        row = entry(p, "source_lineage")
        p["entries"].remove(row)
        p["aggregate_canonical_receipt_bytes"] -= row["canonical_bytes"]
    changed = mutate(b, change)
    export._index_header(changed, changed["sha256"])
    with pytest.raises(ValueError, match="component rosters differ"):
        preflight(a, changed)


def test_same_result_cannot_bind_different_reference_attachment(historical):
    a, b = [item[0] for item in historical]
    changed = mutate(b, lambda p: p.__setitem__("study_result_sha256", a["payload"]["study_result_sha256"]))
    with pytest.raises(ValueError, match="attachment and result commitments disagree"):
        preflight(a, changed)


def test_same_reference_attachment_cannot_claim_different_result(historical):
    a = historical[0][0]
    changed = mutate(a, lambda p: p.__setitem__("study_result_sha256", d("new result")))
    with pytest.raises(ValueError, match="attachment and result commitments disagree"):
        preflight(a, changed)


def test_same_attachment_requires_same_reference_dependent_member_commitment(historical):
    a = historical[0][0]
    changed = mutate(a, lambda p: entry(p, "original_report").__setitem__("role_bound_sha256", d("other report")))
    with pytest.raises(ValueError, match="different member commitment"):
        preflight(a, changed)


def test_independent_pins_checked_before_historical_composition(historical):
    a, b = [item[0] for item in historical]
    with pytest.raises(ValueError):
        pair.preflight_indexes(a, d("bad index"), b, b["sha256"])
    with pytest.raises(ValueError):
        pair.preflight_indexes(a, a["sha256"], b, d("bad index"))


def test_preflight_does_not_replace_complete_transport_inspection(historical, monkeypatch):
    a, b = historical
    calls = []
    original = export.inspect
    def track(index, pin, files):
        calls.append(pin)
        return original(index, pin, files)
    monkeypatch.setattr(export, "inspect", track)
    result = pair.inspect(*a, *b)
    assert calls == [a[1], b[1]]
    assert result["payload"]["both_detached_transports_inspected"]
    assert not result["payload"]["original_bundles_independently_replayed"]


def test_in_memory_bad_header_refused_before_any_member_verification(historical, monkeypatch):
    a, b = historical
    changed = mutate(b[0], lambda p: entry(p, "pre_reference_lock").__setitem__("role_bound_sha256", d("other lock")))
    monkeypatch.setattr(export, "inspect", lambda *args: pytest.fail("unexpected member inspection"))
    with pytest.raises(ValueError, match="frozen native commitment"):
        pair.inspect(*a, changed, changed["sha256"], b[2])


def test_cli_checks_second_index_before_opening_its_members(historical, tmp_path, monkeypatch):
    tmp_path.chmod(0o700)
    a, b = historical
    args = publish(tmp_path, "previous", a)
    changed = mutate(b[0], lambda p: entry(p, "pre_reference_lock").__setitem__("role_bound_sha256", d("other lock")))
    root = tmp_path / "current"
    root.mkdir(mode=0o700)
    private.write_private_file(root / "index.json", changed)
    args.extend(("--current-export-dir", str(root), "--current-index-pin", changed["sha256"]))
    seen = []
    original = private.read_indexed_directory
    def track(path, callback, limit, **kwargs):
        if str(path) != str(root):
            return original(path, callback, limit, **kwargs)
        def checked(index):
            seen.append("index")
            return callback(index)
        def unexpected(*unused):
            pytest.fail("unexpected current member content")
        kwargs["validate_member"] = unexpected
        return original(path, checked, limit, **kwargs)
    monkeypatch.setattr(private, "read_indexed_directory", track)
    out = tmp_path / "refused.json"
    assert cli.main(["inspect-export-pair", *args, "--out", str(out)]) == 2
    assert seen == ["index"]
    assert not out.exists()
