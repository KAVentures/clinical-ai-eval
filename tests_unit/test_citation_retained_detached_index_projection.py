"""Canonical detached index reconstruction and complete supplement links."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_private_directory as private
from caeval import citation_retained_study_export as export
from caeval import citation_retained_study_bundle_cli as cli
from caeval import citation_retained_study_bundle as bundle
from tests_unit.test_citation_retained_study_export import fixture, reseal_file
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_indexed_member_validation import read_trace


@pytest.fixture(scope="module",params=[
    ("matched",[]),("matched",["source_lineage"]),("matched",list(bundle.COMPONENTS)),
    ("protected",[]),("protected",["source_lineage"]),("protected",list(bundle.COMPONENTS)),
],ids=["matched-none","matched-lineage","matched-all","protected-none","protected-lineage","protected-all"])
def actual(request):
    scope,components=request.param
    return fixture(scope,selected=components)


@pytest.fixture(scope="module",params=["matched","protected"])
def all_components(request):
    return fixture(request.param,selected=list(bundle.COMPONENTS))[1]


def test_index_native_assembly_is_exact_with_verified_entry_commitments(actual):
    args,package=actual
    index=package["index"]
    files=package["files"]
    payload,entries=export._index_header(index,index["sha256"])
    rebuilt=export._assemble_index(args[1],args[3],args[6],args[-2],files,
                                   list(entries.values()),payload["aggregate_canonical_receipt_bytes"])
    assert rebuilt==index
    assert qual.canonical(rebuilt)==qual.canonical(index)


def test_native_index_reconstruction_does_not_repeat_member_hashing(actual,monkeypatch):
    args,package=actual
    index=package["index"]
    files=package["files"]
    calls=[]
    original=export._native
    def track(role,value):
        calls.append(role)
        return original(role,value)
    monkeypatch.setattr(export,"_native",track)
    result=export.inspect(index,index["sha256"],files)
    assert result["detached_integrity_verified"]
    assert calls==sorted(files)


@pytest.mark.parametrize("mutate",[
    lambda p:p["limitations"].append("Additional synthetic statement."),
    lambda p:p["limitations"].reverse(),
    lambda p:p["limitations"].__setitem__(0,"Different claim about prior replay."),
    lambda p:p["limitations"].pop(),
])
def test_valid_but_noncanonical_index_limitation_metadata_is_refused(actual,mutate):
    _,package=actual
    p=copy.deepcopy(package["index"]["payload"])
    mutate(p)
    changed=qual.seal(export.INDEX,p)
    export._index_header(changed,changed["sha256"])
    with pytest.raises(ValueError,match="canonical native projection"):
        export.inspect(changed,changed["sha256"],package["files"])


def test_exact_reconstructed_index_is_independent_of_mapping_iteration_order(actual):
    _,package=actual
    index=package["index"]
    files=dict(reversed(list(package["files"].items())))
    assert export.inspect(index,index["sha256"],files)==export.inspect(
        index,index["sha256"],package["files"])


def links(package,role,mutate=None):
    files=package["files"]
    scope=package["index"]["payload"]["scope"]
    pins=export._manifest_pins(files["input_manifest"],scope)
    payload=copy.deepcopy(files[role]["payload"])
    if mutate:
        mutate(payload)
    export._supplement_links(scope,role,payload,pins,files["pre_reference_lock"],
                             None if role=="source_lineage" else files["original_report"])


@pytest.mark.parametrize("role",bundle.COMPONENTS)
def test_complete_native_supplement_pin_rosters_are_accepted(all_components,role):
    links(all_components,role)


@pytest.mark.parametrize("role",bundle.COMPONENTS)
@pytest.mark.parametrize("field",["cohort_design_sha256","cohort_inventory_sha256",
                                  "pre_reference_artifact_lock_sha256"])
def test_supplement_cannot_rebind_existing_common_native_commitments(all_components,role,field):
    with pytest.raises(ValueError,match="component"):
        links(all_components,role,lambda p:p.update({field:d("other commitment")}))


@pytest.mark.parametrize("role",bundle.COMPONENTS)
def test_matched_supplement_retained_design_association_is_checked(all_components,role):
    if all_components["index"]["payload"]["scope"]!="matched":
        pytest.skip("matched supplement")
    with pytest.raises(ValueError,match="retained design pin"):
        links(all_components,role,lambda p:p.update(retained_design_sha256=d("different design")))


@pytest.mark.parametrize("role",bundle.COMPONENTS)
@pytest.mark.parametrize("field",["split_design_sha256","protected_retained_design_sha256"])
def test_protected_supplement_all_design_associations_are_checked(all_components,role,field):
    if all_components["index"]["payload"]["scope"]!="protected":
        pytest.skip("protected supplement")
    with pytest.raises(ValueError,match="design pin"):
        links(all_components,role,lambda p:p.update({field:d("different design")}))


@pytest.mark.parametrize("role",bundle.COMPONENTS)
def test_protected_excluded_cell_roster_must_match_pre_reference_lock(all_components,role):
    if all_components["index"]["payload"]["scope"]!="protected":
        pytest.skip("protected supplement")
    with pytest.raises(ValueError,match="excluded roster"):
        links(all_components,role,lambda p:p["nonprotected_cells_excluded"].update(development=999))


@pytest.mark.parametrize("role",["group_integrity","group_routing"])
def test_protected_reference_dependent_supplement_must_match_separation_pin(all_components,role):
    if all_components["index"]["payload"]["scope"]!="protected":
        pytest.skip("protected supplement")
    with pytest.raises(ValueError,match="separation report association"):
        links(all_components,role,lambda p:p.update(separation_report_sha256=d("different separation")))


@pytest.mark.parametrize("role",["group_integrity","group_routing"])
@pytest.mark.parametrize("field",["declared_split_metadata_checks_clear",
                                  "diagnostic_only_due_to_detected_or_unknown_split_metadata"])
def test_protected_reference_dependent_supplement_cannot_change_separation_diagnostic(all_components,role,field):
    if all_components["index"]["payload"]["scope"]!="protected":
        pytest.skip("protected supplement")
    with pytest.raises(ValueError,match="separation diagnostic"):
        links(all_components,role,lambda p:p.update({field:not p[field]}))


def test_matched_group_count_reconciles_with_fixed_lock_cells(all_components):
    if all_components["index"]["payload"]["scope"]!="matched":
        pytest.skip("matched supplement")
    with pytest.raises(ValueError,match="declared group denominator"):
        links(all_components,"group_routing",lambda p:p.update(declared_group_count=p["declared_group_count"]+1))


def test_protected_lineage_denominator_matches_locked_protected_cells(all_components):
    if all_components["index"]["payload"]["scope"]!="protected":
        pytest.skip("protected supplement")
    with pytest.raises(ValueError,match="protected response denominator"):
        links(all_components,"source_lineage",
              lambda p:p.update(protected_planned_response_count=p["protected_planned_response_count"]+1))


def test_reference_free_lineage_does_not_require_reference_report(all_components):
    # The helper deliberately has no base-report dependency when
    # verifying source lineage, even in a protected study.
    links(all_components,"source_lineage")


def test_lineage_design_substitution_is_rejected_before_reference_attachment_read(all_components,tmp_path,monkeypatch):
    scope=all_components["index"]["payload"]["scope"]
    field="retained_design_sha256" if scope=="matched" else "protected_retained_design_sha256"
    index,files=reseal_file(all_components,"source_lineage",lambda p:p.update({field:d("different design")}))
    tmp_path.chmod(0o700)
    path=tmp_path/"transport"
    private.publish_indexed_directory(path,files,index,cli.MAX_DIRECTORY_BYTES)
    trace=read_trace(monkeypatch)
    with pytest.raises(ValueError,match="design pin"):
        cli._read_export(path,index["sha256"])
    assert trace[-1]=="source_lineage.json"
    assert "reference_attachment.json" not in trace


def test_resealed_canonical_index_drift_never_produces_inspection_receipt(actual,tmp_path,capsys):
    _,package=actual
    p=copy.deepcopy(package["index"]["payload"])
    p["limitations"].append("Unrelated operator statement.")
    changed=qual.seal(export.INDEX,p)
    tmp_path.chmod(0o700)
    root=tmp_path/"transport"
    private.publish_indexed_directory(root,package["files"],changed,cli.MAX_DIRECTORY_BYTES)
    out=tmp_path/"inspection.json"
    assert cli.main(["inspect-export","--export-dir",str(root),"--index-pin",changed["sha256"],
                     "--out",str(out)])==2
    assert not out.exists()
    output=capsys.readouterr()
    assert not output.out
    assert str(tmp_path) not in output.err
