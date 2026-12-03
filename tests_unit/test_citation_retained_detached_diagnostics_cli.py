"""Private detached diagnostics CLI integration and early refusal paths."""
import pytest

from caeval import citation_applicability as qual
from caeval import citation_private_directory as private
from caeval import citation_retained_detached_history as history
from caeval import citation_retained_detached_history_structure as structure
from caeval import citation_retained_detached_revision_sensitivity as sensitivity
from caeval import citation_retained_detached_diagnostics_cli as cli
from caeval import citation_retained_study_bundle_cli as native
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_retained_detached_pair import native_exports, publish


@pytest.fixture(scope="module")
def prepared():
    a, b = native_exports("matched", selected=["group_integrity"])
    return a, b, history.inspect([a]), history.inspect([a, b]), sensitivity.report(*a, *b)


def put(root, name, value):
    path = root / name
    private.write_private_file(path, value)
    return str(path)


def test_structure_cli_and_verification_are_metadata_only(prepared, tmp_path, monkeypatch, capsys):
    tmp_path.chmod(0o700)
    _, _, _, value, _ = prepared
    metadata = put(tmp_path, "history.json", value)
    monkeypatch.setattr(native, "_read_export", lambda *a, **kw: pytest.fail("unexpected native transport read"))
    out = tmp_path / "inspection.json"
    common = ["--history", metadata, "--history-pin", value["sha256"]]
    assert cli.main(["inspect-structure", *common, "--out", str(out)]) == 0
    result = private.read_private_file(out)
    assert result == structure.inspect(value, value["sha256"])
    checked = tmp_path / "checked.json"
    assert cli.main(["verify-structure", *common, "--receipt", str(out),
                     "--receipt-pin", result["sha256"], "--out", str(checked)]) == 0
    assert private.read_private_file(checked) == result
    output = capsys.readouterr()
    assert str(tmp_path) not in output.out + output.err


def test_prefix_cli_composes_two_retained_history_receipts(prepared, tmp_path):
    tmp_path.chmod(0o700)
    _, _, first, second, _ = prepared
    old = put(tmp_path, "first.json", first)
    new = put(tmp_path, "second.json", second)
    out = tmp_path / "prefix.json"
    assert cli.main(["compare-prefix", "--previous-history", old, "--previous-history-pin", first["sha256"],
                     "--current-history", new, "--current-history-pin", second["sha256"],
                     "--out", str(out)]) == 0
    assert private.read_private_file(out) == structure.prefix_compare(first, first["sha256"], second, second["sha256"])


def test_sensitivity_cli_uses_native_transport_and_exact_replay(prepared, tmp_path, monkeypatch):
    tmp_path.chmod(0o700)
    a, b, _, _, expected = prepared
    args = [*publish(tmp_path, "previous", a), *publish(tmp_path, "current", b)]
    monkeypatch.setattr(native, "_pre_inputs", lambda *a: pytest.fail("raw study read"))
    monkeypatch.setattr(native, "_reference_inputs", lambda *a: pytest.fail("raw reference read"))
    out = tmp_path / "sensitivity.json"
    assert cli.main(["revision-bounds", *args, "--out", str(out)]) == 0
    assert private.read_private_file(out) == expected
    checked = tmp_path / "checked.json"
    assert cli.main(["verify-revision-bounds", *args, "--receipt", str(out),
                     "--receipt-pin", expected["sha256"], "--out", str(checked)]) == 0
    assert private.read_private_file(checked) == expected


def test_wrong_sensitivity_receipt_association_refused_before_transport_reads(prepared, tmp_path, monkeypatch):
    tmp_path.chmod(0o700)
    a, b, _, _, expected = prepared
    altered = qual.seal(sensitivity.SCHEMA, dict(expected["payload"], current_index_sha256=d("other")))
    receipt = put(tmp_path, "bad.json", altered)
    monkeypatch.setattr(native, "_read_export", lambda *a, **kw: pytest.fail("unexpected transport read"))
    out = tmp_path / "refused.json"
    assert cli.main(["verify-revision-bounds", "--previous-export-dir", "unused", "--previous-index-pin", a[1],
                     "--current-export-dir", "unused", "--current-index-pin", b[1],
                     "--receipt", receipt, "--receipt-pin", altered["sha256"], "--out", str(out)]) == 2
    assert not out.exists()


def test_sensitivity_authority_claim_refused_before_transport_reads(prepared, tmp_path, monkeypatch):
    tmp_path.chmod(0o700)
    a, b, _, _, expected = prepared
    altered = qual.seal(sensitivity.SCHEMA, dict(expected["payload"], current_reference_selected_as_truth=True))
    receipt = put(tmp_path, "bad.json", altered)
    monkeypatch.setattr(native, "_read_export", lambda *a, **kw: pytest.fail("unexpected transport read"))
    out = tmp_path / "refused.json"
    assert cli.main(["verify-revision-bounds", "--previous-export-dir", "unused", "--previous-index-pin", a[1],
                     "--current-export-dir", "unused", "--current-index-pin", b[1],
                     "--receipt", receipt, "--receipt-pin", altered["sha256"], "--out", str(out)]) == 2
    assert not out.exists()


def test_existing_output_refused_without_loading_receipt(prepared, tmp_path, monkeypatch):
    tmp_path.chmod(0o700)
    _, _, _, value, _ = prepared
    out = put(tmp_path, "existing.json", value)
    monkeypatch.setattr(private, "read_private_file", lambda *a: pytest.fail("unexpected read"))
    assert cli.main(["inspect-structure", "--history", "unused", "--history-pin", value["sha256"], "--out", out]) == 2


def test_independent_anchor_requires_both_flags(prepared, tmp_path):
    tmp_path.chmod(0o700)
    _, _, _, value, _ = prepared
    path = put(tmp_path, "history.json", value)
    out = tmp_path / "refused.json"
    assert cli.main(["inspect-structure", "--history", path, "--history-pin", value["sha256"],
                     "--checkpoint-position", "1", "--out", str(out)]) == 2
    assert not out.exists()
