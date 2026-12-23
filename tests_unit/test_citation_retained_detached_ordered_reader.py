"""Detached directory reads fail before unrelated native receipts are opened."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_private_directory as private
from caeval import citation_retained_study_bundle as bundle
from caeval import citation_retained_study_bundle_cli as cli
from caeval import citation_retained_study_export as export
from tests_unit.test_citation_retained_study_export import fixture, reseal_file
from tests_unit.test_citation_indexed_member_validation import read_trace
from tests_unit.test_citation_applicability import d


@pytest.fixture(scope="module", params=["matched", "protected"])
def native(request):
    _, package = fixture(request.param, selected=list(bundle.COMPONENTS))
    return package


@pytest.fixture(scope="module")
def compact():
    _, package = fixture("matched", selected=[])
    return package


@pytest.fixture(params=[False, True], ids=["native-io", "portable-io"])
def platform(request, monkeypatch):
    if request.param:
        monkeypatch.setattr(private, "supported", lambda: False)
        monkeypatch.setattr(private, "publication_supported", lambda: False)


def publish(tmp_path, index, files):
    tmp_path.chmod(0o700)
    path = tmp_path/"detached"
    private.publish_indexed_directory(path, files, index, cli.MAX_DIRECTORY_BYTES)
    return path


def order(files):
    return [r for r in export.MEMBER_ORDER if r in files]


def through(files, role):
    names = order(files)
    return ["index.json", *[r+".json" for r in names[:names.index(role)+1]]]


def test_real_detached_reader_reads_exact_native_roster_once(native, platform, tmp_path, monkeypatch):
    index, files = native["index"], native["files"]
    root = publish(tmp_path, index, files)
    names = read_trace(monkeypatch)
    actual_index, actual_files = cli._read_export(root, index["sha256"])
    assert actual_index == index
    assert actual_files == files
    assert names == ["index.json", *[r+".json" for r in order(files)]]
    assert set(order(files)) == set(files)
    assert export.inspect(actual_index, index["sha256"], actual_files)["detached_integrity_verified"]


@pytest.mark.parametrize("role", export.MEMBER_ORDER)
def test_wrong_member_content_stops_reading_later_native_artifacts(native, platform, tmp_path, monkeypatch, role):
    index = native["index"]
    files = copy.deepcopy(native["files"])
    previous = files[role]
    p = copy.deepcopy(previous["payload"])
    p["unexpected_member_mutation"] = True
    files[role] = qual.seal(previous["schema"], p)
    root = publish(tmp_path, index, files)
    names = read_trace(monkeypatch)
    with pytest.raises(ValueError, match="receipt differs from index"):
        cli._read_export(root, index["sha256"])
    assert names == through(files, role)


@pytest.mark.parametrize("role,field,value", [
    ("pre_reference_lock", "cohort_design_sha256", d("different cohort")),
    ("pre_reference_lock", "evaluator_design_sha256", d("different evaluator")),
    ("handoff_design", "study_design_sha256", d("different study")),
    ("handoff_design", "cohort_design_sha256", d("different cohort")),
    ("source_lineage", "pre_reference_artifact_lock_sha256", d("different lock")),
    ("source_lineage", "cohort_inventory_sha256", d("different inventory")),
    ("reference_attachment", "prepared_sha256", d("different stage")),
    ("original_report", "pre_reference_artifact_lock_sha256", d("different lock")),
    ("original_report", "evaluator_design_sha256", d("different evaluator")),
    ("group_integrity", "cohort_inventory_sha256", d("different inventory")),
    ("group_routing", "pre_reference_artifact_lock_sha256", d("different lock")),
    ("handoff", "base_report_sha256", d("different report")),
])
def test_resealed_member_associations_are_checked_as_read(native, platform, tmp_path, monkeypatch, role, field, value):
    index, files = reseal_file(native, role, lambda p:p.update({field:value}))
    root = publish(tmp_path, index, files)
    names = read_trace(monkeypatch)
    with pytest.raises(ValueError):
        cli._read_export(root, index["sha256"])
    assert names == through(files, role)


def test_manifest_selection_mismatch_refused_before_any_other_member(native, platform, tmp_path, monkeypatch):
    index, files = reseal_file(native, "input_manifest", lambda p:p["spec"].update(selected_components=[]))
    root = publish(tmp_path, index, files)
    names = read_trace(monkeypatch)
    with pytest.raises(ValueError, match="selected component roster"):
        cli._read_export(root, index["sha256"])
    assert names == ["index.json","input_manifest.json"]


def test_native_lock_roster_mismatch_refused_before_reference_access(native, platform, tmp_path, monkeypatch):
    index, files = reseal_file(native, "pre_reference_lock", lambda p:p["cells"].pop(0))
    root = publish(tmp_path, index, files)
    names = read_trace(monkeypatch)
    with pytest.raises(ValueError):
        cli._read_export(root, index["sha256"])
    assert names == ["index.json","input_manifest.json","pre_reference_lock.json"]


def test_wrong_prepared_commitment_refused_before_original_report_access(native, platform, tmp_path, monkeypatch):
    index, files = reseal_file(native, "reference_attachment",
                               lambda p:p.update(prepared_sha256=d("different stage")))
    payload = copy.deepcopy(index["payload"])
    payload["prepared_sha256"] = files["reference_attachment"]["payload"]["prepared_sha256"]
    index = qual.seal(export.INDEX,payload)
    root = publish(tmp_path,index,files)
    names = read_trace(monkeypatch)
    with pytest.raises(ValueError, match="reconstructed prepared pin"):
        cli._read_export(root,index["sha256"])
    assert names == through(files,"reference_attachment")


def test_early_native_checks_do_not_substitute_for_final_inspection(native, platform, tmp_path, monkeypatch):
    index, files = native["index"], native["files"]
    root = publish(tmp_path,index,files)
    names = read_trace(monkeypatch)
    visited = []
    original = export.inspect
    def track(*args):
        visited.append(True)
        return original(*args)
    monkeypatch.setattr(export,"inspect",track)
    cli._read_export(root,index["sha256"])
    assert visited == [True]
    assert names == ["index.json", *[r+".json" for r in order(files)]]


def test_omitted_supplements_do_not_create_phantom_member_reads(compact, platform, tmp_path, monkeypatch):
    index, files = compact["index"], compact["files"]
    root = publish(tmp_path,index,files)
    names = read_trace(monkeypatch)
    cli._read_export(root,index["sha256"])
    assert names == ["index.json", *[r+".json" for r in order(files)]]
    assert not ({"source_lineage.json","group_integrity.json","group_routing.json"} & set(names))


@pytest.mark.parametrize("flag", [
    "actual_provider_execution_verified", "output_frozen_before_reference_access_verified",
    "prospective_registration_verified", "author_identity_authenticated",
    "provider_training_contamination_excluded", "reviewer_blinding_verified",
    "group_independence_verified", "independence_verified", "policy_selected",
    "actual_review_effectiveness_measured", "actual_clinician_time_measured",
    "clinical_outcomes_measured", "population_inference", "source_metadata_independently_verified",
    "publisher_authenticity_verified", "actual_source_retrieval_verified", "actual_retrieval_verified",
    "source_identity_authenticated", "contamination_excluded",
])
def test_rehashed_native_receipt_cannot_claim_unestablished_authority(compact,flag):
    receipt = compact["files"]["original_report"]
    p = dict(receipt["payload"])
    p[flag] = True
    value = qual.seal(receipt["schema"],p)
    with pytest.raises(ValueError, match="claims clinical authority"):
        export._native("original_report",value)


@pytest.mark.parametrize("flag", ["actual_provider_execution_verified","clinical_validation","decision_grade"])
@pytest.mark.parametrize("value", [0,1,None,"false"])
def test_authority_boundary_requires_actual_boolean_false(compact,flag,value):
    receipt = compact["files"]["original_report"]
    p = dict(receipt["payload"])
    p[flag] = value
    changed = qual.seal(receipt["schema"],p)
    with pytest.raises(ValueError,match="claims clinical authority"):
        export._native("original_report",changed)


@pytest.mark.parametrize("mutate", [
    lambda p:p["entries"].reverse(),
    lambda p:p["entries"][0].update(canonical_bytes=0),
    lambda p:p.update(aggregate_canonical_input_bytes=True),
    lambda p:p.update(aggregate_canonical_input_bytes=bundle.MAX_INPUT_BYTES+1),
])
def test_manifest_metadata_budget_and_canonical_order_checked_before_lock_read(compact, platform, tmp_path, monkeypatch, mutate):
    index, files = reseal_file(compact,"input_manifest",mutate)
    root = publish(tmp_path,index,files)
    names = read_trace(monkeypatch)
    with pytest.raises(ValueError):
        cli._read_export(root,index["sha256"])
    assert names == ["index.json","input_manifest.json"]


def test_protected_attachment_requires_original_canonical_role_order(native, platform, tmp_path, monkeypatch):
    if native["index"]["payload"]["scope"] != "protected":
        pytest.skip("protected attachment has multiple roles")
    index, files = reseal_file(native,"reference_attachment",lambda p:p["entries"].reverse())
    root = publish(tmp_path,index,files)
    names = read_trace(monkeypatch)
    with pytest.raises(ValueError, match="attachment role order differs"):
        cli._read_export(root,index["sha256"])
    assert names == through(files,"reference_attachment")


def test_invalid_transport_never_publishes_cli_inspection_receipt(compact, tmp_path, capsys):
    index, files = reseal_file(compact,"pre_reference_lock",lambda p:p.update(cohort_design_sha256=d("different")))
    root = publish(tmp_path,index,files)
    out = tmp_path/"inspection.json"
    assert cli.main(["inspect-export","--export-dir",str(root),"--index-pin",index["sha256"],"--out",str(out)]) == 2
    assert not out.exists()
    output = capsys.readouterr()
    assert not output.out
    assert str(tmp_path) not in output.err
