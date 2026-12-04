"""Detached native evidence export and transport-integrity regression tests."""
import copy
import os

import pytest

from caeval import citation_applicability as qual
from caeval import citation_applicability_cli as io
from caeval import citation_retained_study_export as export
from caeval import citation_retained_study_bundle_cli as cli
from tests_unit.test_citation_retained_study_bundle import prepare, analyze
from tests_unit.test_citation_retained_study_bundle_cli import Workspace, stage, attach


def fixture(scope="matched",selected=None):
    common,refs,pin,_=prepare(scope,selected=selected)
    result,attachment=analyze(common,refs,pin)
    args=(*common,refs,attachment,attachment["sha256"],result,result["sha256"])
    return args,export.export(*args)


@pytest.mark.parametrize("scope",["matched","protected"])
def test_detached_receipts_preserve_exact_native_artifacts(scope):
    args,package=fixture(scope)
    index,files=package["index"],package["files"]
    stage=args[3]["payload"]
    result=args[-2]["payload"]
    assert files["input_manifest"]==args[1]
    assert files["pre_reference_lock"]==stage["lock_receipt"]
    assert files["handoff_design"]==stage["handoff_design"]
    assert files["reference_attachment"]==args[6]
    assert files["original_report"]==result["original_report"]
    assert files["handoff"]==result["handoff"]
    for name,row in result["supplements"].items():
        assert files[name]==row["receipt"]
    assert set(files)==set(export.BASE_ROLES)|set(export.SUPPLEMENT_ROLES.values())
    assert export.verify(*args,index,index["sha256"],files)==index
    p=index["payload"]
    assert p["scope"]==scope
    assert p["aggregate_canonical_receipt_bytes"]==sum(len(qual.canonical(v)) for v in files.values())
    for row in p["entries"]:
        value=files[row["role"]]
        assert row["schema"]==value["schema"]
        assert row["native_sha256"]==value["sha256"]
        assert row["role_bound_sha256"]==qual.hash_value(export.FILE_DIGEST,[row["role"],value])
    assert not p["raw_inputs_included"]
    assert not p["anonymization_established"]
    assert not p["clinical_validation"]
    assert not p["deployment_authorized"]
    for value in files.values():
        assert b"Synthetic action" not in qual.canonical(value)


@pytest.mark.parametrize("selected",[[],["source_lineage"],["group_integrity","group_routing"]])
def test_export_preserves_partial_component_selection(selected):
    args,package=fixture(selected=selected)
    p=package["index"]["payload"]
    assert set(package["files"])==set(export.BASE_ROLES)|set(selected)
    assert set(p["missing_required_components"])==set(export.SUPPLEMENT_ROLES)-set(selected)
    assert not p["all_required_components_replayed"]
    assert export.verify(*args,package["index"],package["index"]["sha256"],package["files"])==package["index"]


def test_transport_integrity_is_not_original_study_replay():
    args,package=fixture()
    index,files=package["index"],package["files"]
    p=export.inspect(index,index["sha256"],files)
    assert p["detached_integrity_verified"]
    assert not p["original_bundle_independently_replayed"]
    assert not p["author_identity_authenticated"]
    assert not p["clinical_validation"]
    assert not p["deployment_authorized"]


def test_missing_or_unexpected_detached_receipts_refused():
    args,package=fixture()
    index,files=package["index"],package["files"]
    for changed in (dict(files,unexpected=files["handoff"]),
                    {k:v for k,v in files.items() if k!="original_report"}):
        with pytest.raises(ValueError,match="roster differs"):
            export.inspect(index,index["sha256"],changed)


def test_native_receipt_resealed_with_changed_payload_still_refused():
    args,package=fixture()
    files=copy.deepcopy(package["files"])
    receipt=files["original_report"]
    payload=copy.deepcopy(receipt["payload"])
    payload["clinical_validation"]=True
    files["original_report"]=qual.seal(receipt["schema"],payload)
    index=package["index"]
    with pytest.raises(ValueError):
        export.inspect(index,index["sha256"],files)


def test_swapping_native_receipts_does_not_match_role_bound_digest():
    args,package=fixture()
    files=copy.deepcopy(package["files"])
    files["original_report"],files["handoff"]=files["handoff"],files["original_report"]
    index=package["index"]
    with pytest.raises(ValueError,match="differs from index"):
        export.inspect(index,index["sha256"],files)


def test_wrong_index_pin_refused():
    args,package=fixture()
    with pytest.raises(ValueError):
        export.inspect(package["index"],"0"*64,package["files"])


def test_resealed_index_cannot_assert_anonymization_or_clinical_authority():
    args,package=fixture()
    for flag in ("anonymization_established","clinical_validation","deployment_authorized"):
        payload=copy.deepcopy(package["index"]["payload"])
        payload[flag]=True
        forged=qual.seal(export.INDEX,payload)
        with pytest.raises(ValueError):
            export.inspect(forged,forged["sha256"],package["files"])


def test_resealed_index_with_wrong_native_association_refused():
    args,package=fixture()
    payload=copy.deepcopy(package["index"]["payload"])
    payload["handoff_sha256"]="0"*64
    changed=qual.seal(export.INDEX,payload)
    with pytest.raises(ValueError,match="native association"):
        export.inspect(changed,changed["sha256"],package["files"])


def test_transport_inspection_reconstructs_result_bundle_pin_without_original_replay():
    args,package=fixture()
    payload=copy.deepcopy(package["index"]["payload"])
    payload["study_result_sha256"]="0"*64
    forged=qual.seal(export.INDEX,payload)
    with pytest.raises(ValueError,match="reconstructed study result pin differs"):
        export.inspect(forged,forged["sha256"],package["files"])
    with pytest.raises(ValueError,match="reconstructed study result pin differs"):
        export.verify(*args,forged,forged["sha256"],package["files"])


def test_export_requires_original_independent_result_pin():
    args,package=fixture()
    with pytest.raises(ValueError):
        export.export(*args[:-1],"0"*64)


def test_aggregate_export_budget_refuses_excess_without_truncating(monkeypatch):
    args,package=fixture(selected=[])
    total=package["index"]["payload"]["aggregate_canonical_receipt_bytes"]
    monkeypatch.setattr(export,"MAX_EXPORT_BYTES",total)
    assert export.export(*args)==package
    monkeypatch.setattr(export,"MAX_EXPORT_BYTES",total-1)
    with pytest.raises(ValueError,match="aggregate detached"):
        export.export(*args)


@pytest.mark.parametrize("scope",["matched","protected"])
def test_export_cli_exact_native_receipts_and_full_verification(tmp_path,scope,capsys):
    ws=Workspace(tmp_path)
    common,prepared,refs,sep_pin,direct=stage(ws,scope)
    flags,attachment=attach(ws,common,prepared,refs,sep_pin)
    args=[*common,*flags]
    path,result=ws.execute("report",args)
    flags=[*args,"--result",path,"--result-pin",result["sha256"]]
    root=tmp_path/"detached"
    assert cli.main(["export",*flags,"--out-dir",str(root)])==0
    expected=export.export(*direct,refs,attachment,attachment["sha256"],result,result["sha256"])
    index=io.read(root/"index.json")
    assert index==expected["index"]
    assert set(p.name for p in root.iterdir())=={role+".json" for role in expected["files"]}|{"index.json"}
    for role,value in expected["files"].items():
        assert io.read(root/(role+".json"))==value
    assert cli.main(["export",*flags,"--out-dir",str(root)])==2
    _,transport=ws.execute("inspect-export",["--export-dir",root,"--index-pin",index["sha256"]])
    assert transport["payload"]["detached_integrity_verified"]
    assert not transport["payload"]["original_bundle_independently_replayed"]
    _,verified=ws.execute("verify-export",[*flags,"--export-dir",root,"--index-pin",index["sha256"]])
    assert verified==index
    captured=capsys.readouterr()
    assert "Synthetic" not in captured.out+captured.err
    assert str(tmp_path) not in captured.out+captured.err


def test_failed_export_has_no_completion_index(tmp_path,monkeypatch):
    monkeypatch.setattr(cli.private_dir,"publication_supported",lambda:False)
    ws=Workspace(tmp_path)
    args,package=fixture(selected=[])
    original=io.write
    root=tmp_path/"partial"
    def fail(path,value):
        if path.name=="original_report.json":
            raise OSError("synthetic failure")
        return original(path,value)
    monkeypatch.setattr(cli.io,"write",fail)
    with pytest.raises(OSError):
        cli._publish_export(root,package)
    assert root.is_dir()
    assert not (root/"index.json").exists()
    with pytest.raises(OSError):
        cli._read_export(root,package["index"]["sha256"])
    with pytest.raises(FileExistsError):
        cli._publish_export(root,package)


def test_export_directory_rejects_unexpected_extra_file(tmp_path):
    ws=Workspace(tmp_path)
    args,package=fixture(selected=[])
    root=tmp_path/"detached"
    index=cli._publish_export(root,package)
    io.write(root/"extra.json",{})
    with pytest.raises(ValueError,match="unexpected study input file"):
        cli._read_export(root,index["sha256"])


@pytest.mark.skipif(os.name!="posix",reason="POSIX permission bits")
def test_export_cannot_publish_into_nonprivate_parent(tmp_path):
    ws=Workspace(tmp_path)
    args,package=fixture(selected=[])
    parent=tmp_path/"shared"
    parent.mkdir(mode=0o755)
    with pytest.raises(ValueError,match="input directory must be private"):
        cli._publish_export(parent/"detached",package)
    assert not (parent/"detached").exists()


def test_detached_index_pin_checked_before_receipt_reads(tmp_path,monkeypatch):
    ws=Workspace(tmp_path)
    args,package=fixture(selected=[])
    root=tmp_path/"detached"
    cli._publish_export(root,package)
    monkeypatch.setattr(cli,"read_directory",lambda *a:pytest.fail("unexpected receipt read"))
    with pytest.raises(ValueError):
        cli._read_export(root,"0"*64)


def reseal_file(package,role,mutate=None,schema=None):
    """Model an internally rehashed transport, not merely a corrupt file."""
    files=copy.deepcopy(package["files"])
    previous=files[role]
    payload=copy.deepcopy(previous["payload"])
    if mutate is not None:
        mutate(payload)
    changed=qual.seal(previous["schema"] if schema is None else schema,payload)
    files[role]=changed
    index_payload=copy.deepcopy(package["index"]["payload"])
    entries=index_payload["entries"]
    for i,row in enumerate(entries):
        if row["role"]==role:
            entries[i]=export._native(role,changed)
            break
    index_payload["aggregate_canonical_receipt_bytes"]=sum(row["canonical_bytes"] for row in entries)
    for name,key in (("input_manifest","input_manifest_sha256"),
                     ("reference_attachment","reference_attachment_sha256"),
                     ("handoff","handoff_sha256")):
        if role==name:
            index_payload[key]=changed["sha256"]
    return qual.seal(export.INDEX,index_payload),files


def test_native_schema_mismatch_detected_even_after_rehashing_transport():
    _,package=fixture(selected=[])
    index,files=reseal_file(package,"original_report",schema="different-schema/1")
    # Index integrity alone is not sufficient. The receipt must also
    # occupy the correct native role in the existing handoff.
    with pytest.raises(ValueError):
        export.inspect(index,index["sha256"],files)


@pytest.mark.parametrize("role,field",[
    ("pre_reference_lock","cohort_design_sha256"),
    ("pre_reference_lock","cohort_inventory_sha256"),
    ("pre_reference_lock","evaluator_design_sha256"),
    ("pre_reference_lock","retained_design_sha256"),
    ("handoff_design","study_design_sha256"),
    ("handoff_design","cohort_design_sha256"),
    ("original_report","pre_reference_artifact_lock_sha256"),
    ("original_report","cohort_inventory_sha256"),
    ("handoff","cohort_design_sha256"),
    ("handoff","cohort_inventory_sha256"),
    ("reference_attachment","prepared_sha256"),
])
def test_native_cross_receipt_links_refuse_rehashed_conflicts(role,field):
    _,package=fixture(selected=[])
    index,files=reseal_file(package,role,lambda p:p.update({field:"0"*64}))
    with pytest.raises(ValueError):
        export.inspect(index,index["sha256"],files)


def test_manifest_native_pin_roster_refuses_duplicate_roles():
    _,package=fixture(selected=[])
    def mutate(p):
        p["entries"][0]["role"]=p["entries"][1]["role"]
    index,files=reseal_file(package,"input_manifest",mutate)
    with pytest.raises(ValueError,match="invalid detached manifest role"):
        export.inspect(index,index["sha256"],files)


def test_manifest_refuses_native_pin_on_array_input():
    _,package=fixture(selected=[])
    def mutate(p):
        row=next(row for row in p["entries"] if row["role"]=="plans")
        row["native_sha256"]="0"*64
    index,files=reseal_file(package,"input_manifest",mutate)
    with pytest.raises(ValueError,match="array input"):
        export.inspect(index,index["sha256"],files)


def test_manifest_canonical_byte_total_must_match_declared_entries():
    _,package=fixture(selected=[])
    index,files=reseal_file(package,"input_manifest",
                            lambda p:p.update(aggregate_canonical_input_bytes=1))
    with pytest.raises(ValueError,match="manifest byte count"):
        export.inspect(index,index["sha256"],files)


def test_resealed_index_cannot_disagree_with_detached_attachment_prepared_pin():
    _,package=fixture(selected=[])
    payload=copy.deepcopy(package["index"]["payload"])
    payload["prepared_sha256"]="0"*64
    index=qual.seal(export.INDEX,payload)
    with pytest.raises(ValueError,match="prepared pin differs"):
        export.inspect(index,index["sha256"],package["files"])


def test_protected_native_separation_association_remains_visible():
    _,package=fixture("protected",selected=[])
    index,files=reseal_file(package,"reference_attachment",
                            lambda p:p.update(separation_receipt_sha256="0"*64))
    with pytest.raises(ValueError,match="separation report association"):
        export.inspect(index,index["sha256"],files)


def test_protected_native_excluded_roster_must_match_lock_and_original():
    _,package=fixture("protected",selected=[])
    index,files=reseal_file(package,"handoff",
                            lambda p:p.update(nonprotected_cells_excluded={"development":0}))
    with pytest.raises(ValueError,match="excluded roster"):
        export.inspect(index,index["sha256"],files)


def test_protected_native_diagnostic_flag_cannot_drift():
    _,package=fixture("protected",selected=[])
    index,files=reseal_file(package,"handoff",
                            lambda p:p.update(declared_split_metadata_checks_clear=False))
    with pytest.raises(ValueError,match="separation diagnostic"):
        export.inspect(index,index["sha256"],files)


def test_detached_selected_components_cannot_disappear_in_resealed_manifest():
    _,package=fixture(selected=["source_lineage"])
    index,files=reseal_file(package,"input_manifest",
                            lambda p:p["spec"].update(selected_components=[]))
    with pytest.raises(ValueError,match="selected component roster"):
        export.inspect(index,index["sha256"],files)


def test_handoff_component_pin_associations_rechecked_after_rehash():
    _,package=fixture(selected=["source_lineage"])
    def mutate(p):
        row=next(r for r in p["components"] if r["component"]=="source_lineage")
        row["receipt_sha256"]="0"*64
    index,files=reseal_file(package,"handoff",mutate)
    with pytest.raises(ValueError,match="component pin"):
        export.inspect(index,index["sha256"],files)


def test_handoff_required_components_cannot_be_changed_by_transport():
    _,package=fixture(selected=[])
    def mutate(p):
        p["components"][0]["required"]=False
    index,files=reseal_file(package,"handoff",mutate)
    with pytest.raises(ValueError,match="component requirement"):
        export.inspect(index,index["sha256"],files)


def test_handoff_missing_component_does_not_claim_replay():
    _,package=fixture(selected=[])
    def mutate(p):
        p["components"][0].update(status="replayed",receipt_sha256="0"*64)
    index,files=reseal_file(package,"handoff",mutate)
    with pytest.raises(ValueError,match="omitted component status"):
        export.inspect(index,index["sha256"],files)


def test_handoff_all_supported_flag_is_distinct_from_required_flag():
    _,package=fixture(selected=[])
    index,files=reseal_file(package,"handoff",lambda p:p.update(all_supported_components_replayed=True))
    with pytest.raises(ValueError,match="handoff completeness"):
        export.inspect(index,index["sha256"],files)


def test_inspection_reports_association_checks_but_not_original_replay():
    _,package=fixture(selected=[])
    p=export.inspect(package["index"],package["index"]["sha256"],package["files"])
    assert p["native_cross_receipt_associations_checked"]
    assert p["detached_integrity_verified"]
    assert not p["original_bundle_independently_replayed"]


@pytest.fixture(scope="module",params=["matched","protected"])
def detached_package(request):
    return fixture(request.param,selected=[])[1]


def test_detached_lock_and_report_denominators_reconcile(detached_package):
    index,files=detached_package["index"],detached_package["files"]
    scope=index["payload"]["scope"]
    export._lock_report_denominators(scope,files["pre_reference_lock"]["payload"],
                                     files["original_report"]["payload"])
    export._handoff_projection(files,scope)
    assert export.inspect(index,index["sha256"],files)["detached_integrity_verified"]


@pytest.mark.parametrize("mutate",[
    lambda p:p["entries"].append(copy.deepcopy(p["entries"][0])),
    lambda p:p["entries"].pop(),
    lambda p:p["entries"][0].update(role="unexpected"),
    lambda p:p["entries"][0].update(native_schema="invented/1"),
    lambda p:p["entries"][0].update(role_bound_sha256="bad"),
    lambda p:p["entries"][0].update(canonical_bytes=True),
    lambda p:p.update(aggregate_canonical_input_bytes=1),
    lambda p:p.update(research_only=False),
    lambda p:p.update(previous_reference_superseded=True),
])
def test_detached_attachment_metadata_rejects_resealed_conflicts(detached_package,mutate):
    index,files=reseal_file(detached_package,"reference_attachment",mutate)
    with pytest.raises(ValueError):
        export.inspect(index,index["sha256"],files)


def native_view(package):
    base=package["files"]["original_report"]["payload"]
    if package["index"]["payload"]["scope"]=="protected":
        return next(v for v in base["by_partition"] if v["children"])
    return base


def mutated_report(package,mutate):
    payload=copy.deepcopy(package["files"]["original_report"]["payload"])
    if package["index"]["payload"]["scope"]=="protected":
        view=next(v for v in payload["by_partition"] if v["children"])
    else:
        view=payload
    mutate(view)
    return payload


@pytest.mark.parametrize("mutation",[
    lambda v:v["children"].append(copy.deepcopy(v["children"][0])),
    lambda v:v["children"].pop(),
    lambda v:v["children"][0].update(unit_id="invented"),
    lambda v:v["overall"].update(planned_response_count=999),
    lambda v:v["overall"].update(known_task_roster_response_count=999),
    lambda v:v["overall"]["planned_task_counts_on_known_rosters"].update(source=999),
    lambda v:v["overall"]["reference_status_counts"].update(task_roster_unknown=999),
    lambda v:v["by_arm"].append(copy.deepcopy(v["by_arm"][0])),
    lambda v:v["by_arm"][0]["reference_status_counts"].update(task_roster_unknown=999),
    lambda v:v["children"][0].update(reference_status="invented"),
    lambda v:v["children"][0].update(planned_task_counts={"coverage":999,"source":0}),
])
def test_detached_report_structural_denominator_drift_refused(detached_package,mutation):
    scope=detached_package["index"]["payload"]["scope"]
    lock=detached_package["files"]["pre_reference_lock"]["payload"]
    changed=mutated_report(detached_package,mutation)
    # This directly exercises count reconciliation, even when a caller
    # could also rehash all cross-receipt links in the transport.
    with pytest.raises(ValueError):
        export._lock_report_denominators(scope,lock,changed)


def test_detached_reference_status_requires_correct_pin_presence(detached_package):
    scope=detached_package["index"]["payload"]["scope"]
    lock=detached_package["files"]["pre_reference_lock"]["payload"]
    def change(view):
        known=next(r for r in view["children"] if r["planned_task_counts"] is not None)
        known["comparison_report_sha256"]=None
    with pytest.raises(ValueError):
        export._lock_report_denominators(scope,lock,mutated_report(detached_package,change))


def test_detached_unknown_task_roster_cannot_claim_reference_report(detached_package):
    scope=detached_package["index"]["payload"]["scope"]
    lock=detached_package["files"]["pre_reference_lock"]["payload"]
    def change(view):
        row=next(r for r in view["children"] if r["planned_task_counts"] is None)
        row["reference_report_sha256"]="0"*64
    with pytest.raises(ValueError):
        export._lock_report_denominators(scope,lock,mutated_report(detached_package,change))


def test_detached_attachment_non_envelope_cannot_claim_native_pin(detached_package):
    def mutate(p):
        row=next(r for r in p["entries"] if r["role"]=="evidence")
        row["native_sha256"]="0"*64
    index,files=reseal_file(detached_package,"reference_attachment",mutate)
    with pytest.raises(ValueError,match="non-envelope reference input"):
        export.inspect(index,index["sha256"],files)


def test_detached_handoff_view_must_reproduce_existing_native_projection(detached_package):
    def mutate(p):
        p["views"][0]["known_task_counts"]["source"]+=1
    index,files=reseal_file(detached_package,"handoff",mutate)
    with pytest.raises(ValueError,match="metadata projection differs"):
        export.inspect(index,index["sha256"],files)


def test_detached_handoff_cannot_invent_checked_component_denominator(detached_package):
    def mutate(p):
        p["views"][0]["cross_component_citation_denominators_checked"]=True
    index,files=reseal_file(detached_package,"handoff",mutate)
    with pytest.raises(ValueError,match="metadata projection differs"):
        export.inspect(index,index["sha256"],files)


def test_detached_projection_remains_transport_only(detached_package):
    index,files=detached_package["index"],detached_package["files"]
    value=export.inspect(index,index["sha256"],files)
    assert value["native_cross_receipt_associations_checked"]
    assert not value["original_bundle_independently_replayed"]
    assert not value["clinical_validation"]
    assert not value["deployment_authorized"]
