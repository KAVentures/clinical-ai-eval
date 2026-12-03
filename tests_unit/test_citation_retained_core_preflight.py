"""Core bundle preflight: validate pinned native links before sensitive access.

These tests use the actual study builders. Resealed metadata with a new
independent pin is not automatically scientifically valid; the preflight
only checks metadata, not the underlying locked evidence.
"""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_applicability_cli as io
from caeval import citation_retained_study_bundle as bundle
from caeval import citation_retained_study_bundle_cli as cli
from caeval import citation_retained_study_export as detached
from caeval import citation_private_directory as private_dir
from caeval import citation_retained_bundle_investigation_cli as inv_cli
from caeval import citation_retained_bundle_lifecycle_cli as mon_cli
from tests_unit.test_citation_retained_study_bundle_cli import Workspace, stage, attach
from tests_unit.test_citation_retained_study_bundle import prepare, snapshot
from tests_unit.test_citation_retained_bundle_investigation_cli import snapshot_flags
from tests_unit.test_citation_retained_adapter_preflight import flag, replace, prefixed
from tests_unit.test_citation_applicability import d


def forbid_reads(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("raw study inputs accessed before core metadata preflight")
    monkeypatch.setattr(cli,"_pre_inputs",forbidden)
    monkeypatch.setattr(cli,"_reference_inputs",forbidden)


def refuse(module, action, args, tmp_path, capsys):
    tmp_path.chmod(0o700)
    out=tmp_path/"refused.json"
    assert module.main([action,*args,"--out",str(out)])==2
    assert not out.exists()
    output=capsys.readouterr()
    assert str(tmp_path) not in output.out+output.err
    assert "Synthetic" not in output.out+output.err


def reseal(value, mutate):
    p=copy.deepcopy(value["payload"])
    mutate(p)
    return qual.seal(value["schema"],p)


def nested(value, key, mutate):
    def change(p):
        p[key]=reseal(p[key],mutate)
    return reseal(value,change)


def write_control(tmp_path, role, value):
    tmp_path.chmod(0o700)
    path=tmp_path/(role+".json")
    io.write(path,value)
    return str(path)


def changed_control(tmp_path, args, role, value):
    path=write_control(tmp_path,role,value)
    return replace(replace(args,role,path),role+"-pin",value["sha256"])


@pytest.fixture(scope="module",params=["matched","protected"])
def headers(request,tmp_path_factory):
    scope=request.param
    ws=Workspace(tmp_path_factory.mktemp("core-preflight-"+scope))
    common,prepared,refs,sep_pin,direct=stage(ws,scope,selected=["source_lineage"])
    flags,attachment=attach(ws,common,prepared,refs,sep_pin,"current")
    path,result=ws.execute("report",[*common,*flags],"current-result")
    current=[*flags,"--result",path,"--result-pin",result["sha256"]]
    prior_flags,prior_snap=snapshot_flags(ws,common,prepared,dict(refs,evidence=[]),sep_pin,"prior")
    args=[*common,*prefixed(prior_flags,"previous"),*prefixed(current,"current")]
    change_path,change=ws.execute("compare-references",args)
    verify_change=[*args,"--receipt",change_path,"--receipt-pin",change["sha256"]]
    export_dir=ws.path/"detached"
    # Project actual canonical receipts without repeating raw input replay.
    files=detached._project(direct[1],prepared,attachment,result)
    index=detached._index(direct[1],prepared,attachment,result,files)
    private_dir.publish_indexed_directory(export_dir,files,index,cli.MAX_DIRECTORY_BYTES)
    return {"scope":scope,"common":common,"prepared":prepared,"attachment":attachment,
            "result":result,"current":current,"prior":prior_flags,"manifest":direct[1],
            "refs":refs,"separation_pin":sep_pin,"compare":args,"change":change,
            "verify-change":verify_change,"export_dir":str(export_dir),"index":index,"files":files,
            "verify-export":[*common,*current,"--export-dir",str(export_dir),"--index-pin",index["sha256"]],
            "verify":[*common,*flags,"--receipt",path,"--receipt-pin",result["sha256"]],
            "report":[*common,*flags]}


@pytest.mark.parametrize("mutate",[
    lambda p:p["entries"].pop(),
    lambda p:p["entries"].append(copy.deepcopy(p["entries"][0])),
    lambda p:p["entries"][0].update(role="unrecognized"),
    lambda p:p["entries"][0].update(role_bound_sha256="bad"),
    lambda p:p["entries"][0].update(native_schema="wrong/1"),
    lambda p:p["entries"][0].update(canonical_bytes=True),
    lambda p:p.update(aggregate_canonical_input_bytes=1),
    lambda p:p.update(reference_labels_consumed=True),
    lambda p:p.update(prospective_registration_verified=True),
    lambda p:p.update(research_only=False),
])
def test_manifest_native_metadata_checked_before_prepare_reads(headers,tmp_path,monkeypatch,capsys,mutate):
    changed=reseal(headers["manifest"],mutate)
    args=changed_control(tmp_path,headers["common"][:6],"manifest",changed)
    forbid_reads(monkeypatch)
    refuse(cli,"prepare",args,tmp_path,capsys)


@pytest.mark.parametrize("mutate",[
    lambda p:p.update(reference_labels_consumed=True),
    lambda p:p.update(clinical_validation=True),
    lambda p:p.update(actual_provider_execution_verified=True),
    lambda p:p.update(source_lineage=None),
    lambda p:p["lock_receipt"].update(sha256="0"*64),
    lambda p:p["handoff_design"].update(sha256="0"*64),
    lambda p:p["source_lineage"].update(sha256="0"*64),
])
def test_prepared_nested_receipt_integrity_checked_before_raw_reads(headers,tmp_path,monkeypatch,capsys,mutate):
    changed=reseal(headers["prepared"],mutate)
    args=changed_control(tmp_path,headers["common"],"prepared",changed)
    forbid_reads(monkeypatch)
    refuse(cli,"verify-prepared",args,tmp_path,capsys)


@pytest.mark.parametrize("field",["cohort_inventory_sha256","evaluator_design_sha256","retained_design_sha256"])
def test_prepared_lock_native_pin_cannot_drift_from_manifest(headers,tmp_path,monkeypatch,capsys,field):
    # Rehash the nested lock and outer stage. Even a matching external
    # stage pin does not make an unrelated lock consistent with its manifest.
    changed=nested(headers["prepared"],"lock_receipt",lambda p:p.update({field:"0"*64}))
    args=changed_control(tmp_path,headers["common"],"prepared",changed)
    forbid_reads(monkeypatch)
    refuse(cli,"verify-prepared",args,tmp_path,capsys)


def test_prepared_handoff_design_cannot_rebind_study(headers,tmp_path,monkeypatch,capsys):
    changed=nested(headers["prepared"],"handoff_design",lambda p:p.update(study_design_sha256="0"*64))
    args=changed_control(tmp_path,headers["common"],"prepared",changed)
    forbid_reads(monkeypatch)
    refuse(cli,"verify-prepared",args,tmp_path,capsys)


def test_prepared_lineage_cannot_rebind_original_lock(headers,tmp_path,monkeypatch,capsys):
    changed=nested(headers["prepared"],"source_lineage",
                   lambda p:p.update(pre_reference_artifact_lock_sha256="0"*64))
    args=changed_control(tmp_path,headers["common"],"prepared",changed)
    forbid_reads(monkeypatch)
    refuse(cli,"verify-prepared",args,tmp_path,capsys)


@pytest.mark.parametrize("mutate",[
    lambda p:p["entries"].pop(),
    lambda p:p["entries"].append(copy.deepcopy(p["entries"][0])),
    lambda p:p["entries"][0].update(canonical_bytes=0),
    lambda p:p["entries"][0].update(role_bound_sha256="bad"),
    lambda p:p.update(aggregate_canonical_input_bytes=1),
    lambda p:p.update(previous_reference_superseded=True),
    lambda p:p.update(research_only=False),
])
def test_reference_commitment_roster_checked_before_report(headers,tmp_path,monkeypatch,capsys,mutate):
    changed=reseal(headers["attachment"],mutate)
    args=changed_control(tmp_path,headers["report"],"attachment",changed)
    forbid_reads(monkeypatch)
    refuse(cli,"report",args,tmp_path,capsys)


@pytest.mark.parametrize("mutate",[
    lambda p:p.update(clinical_validation=True),
    lambda p:p.update(previous_reference_superseded=True),
    lambda p:p.update(actual_provider_execution_verified=True),
    lambda p:p["handoff"].update(sha256="0"*64),
    lambda p:p["original_report"].update(sha256="0"*64),
    lambda p:p["supplements"].pop("source_lineage"),
    lambda p:p["supplements"]["source_lineage"].update(receipt_sha256="0"*64),
])
def test_result_nested_metadata_checked_before_raw_verification(headers,tmp_path,monkeypatch,capsys,mutate):
    changed=reseal(headers["result"],mutate)
    args=changed_control(tmp_path,headers["verify"],"receipt",changed)
    forbid_reads(monkeypatch)
    refuse(cli,"verify",args,tmp_path,capsys)


@pytest.mark.parametrize("field",["base_report_sha256","handoff_design_sha256",
                                  "pre_reference_artifact_lock_sha256","cohort_inventory_sha256"])
def test_result_native_handoff_cannot_rebind_report(headers,tmp_path,monkeypatch,capsys,field):
    changed=nested(headers["result"],"handoff",lambda p:p.update({field:"0"*64}))
    args=changed_control(tmp_path,headers["verify"],"receipt",changed)
    forbid_reads(monkeypatch)
    refuse(cli,"verify",args,tmp_path,capsys)


def test_resealed_result_with_missing_native_component_record_refused(headers,tmp_path,monkeypatch,capsys):
    changed=nested(headers["result"],"handoff",lambda p:p["components"].pop())
    args=changed_control(tmp_path,headers["verify"],"receipt",changed)
    forbid_reads(monkeypatch)
    refuse(cli,"verify",args,tmp_path,capsys)


@pytest.mark.parametrize("field",["input_manifest_sha256","prepared_sha256",
                                  "previous_result_sha256","current_result_sha256"])
def test_change_receipt_must_associate_both_selected_results(headers,tmp_path,monkeypatch,capsys,field):
    changed=reseal(headers["change"],lambda p:p.update({field:"0"*64}))
    args=changed_control(tmp_path,headers["verify-change"],"receipt",changed)
    forbid_reads(monkeypatch)
    refuse(cli,"verify-change",args,tmp_path,capsys)


@pytest.mark.parametrize("field",["previous_reference_superseded","current_reference_selected_as_truth",
                                  "clinical_validation","deployment_authorized"])
def test_change_receipt_cannot_claim_reference_replacement_or_authority(headers,tmp_path,monkeypatch,capsys,field):
    changed=reseal(headers["change"],lambda p:p.update({field:True}))
    args=changed_control(tmp_path,headers["verify-change"],"receipt",changed)
    forbid_reads(monkeypatch)
    refuse(cli,"verify-change",args,tmp_path,capsys)


def change_audit(headers,tmp_path):
    changed=reseal(headers["attachment"],lambda p:next(
        row for row in p["entries"] if row["role"]=="access").update(role_bound_sha256=d("different access")))
    path=write_control(tmp_path,"attachment",changed)
    result=reseal(headers["result"],lambda p:p.update(reference_attachment_sha256=changed["sha256"]))
    result_path=write_control(tmp_path,"result",result)
    args=replace(replace(headers["compare"],"current-attachment",path),
                 "current-attachment-pin",changed["sha256"])
    return replace(replace(args,"current-result",result_path),"current-result-pin",result["sha256"])


def test_protected_separation_commitments_checked_before_either_snapshot_read(headers,tmp_path,monkeypatch,capsys):
    if headers["scope"]!="protected":
        pytest.skip("protected separation only")
    args=change_audit(headers,tmp_path)
    forbid_reads(monkeypatch)
    refuse(cli,"compare-references",args,tmp_path,capsys)


def test_lifecycle_dependency_comparison_reuses_protected_audit_preflight(headers,tmp_path,monkeypatch,capsys):
    if headers["scope"]!="protected":
        pytest.skip("protected separation only")
    args=change_audit(headers,tmp_path)
    forbid_reads(monkeypatch)
    refuse(mon_cli,"dependencies",args,tmp_path,capsys)


@pytest.mark.parametrize("field",["scope","input_manifest_sha256","prepared_sha256",
                                  "reference_attachment_sha256","study_result_sha256","handoff_sha256"])
def test_export_index_association_refused_before_any_member_read(headers,tmp_path,monkeypatch,capsys,field):
    tmp_path.chmod(0o700)
    wrong=("protected" if headers["scope"]=="matched" else "matched") if field=="scope" else "0"*64
    changed=reseal(headers["index"],lambda p:p.update({field:wrong}))
    directory=tmp_path/"index-only"
    directory.mkdir(mode=0o700)
    io.write(directory/"index.json",changed)
    args=replace(replace(headers["verify-export"],"export-dir",directory),"index-pin",changed["sha256"])
    # The directory intentionally has no member files. The association
    # check must happen inside the descriptor-bound index callback.
    original=cli._index_roles
    checked=[]
    def track(*a,**kw):
        checked.append(1)
        return original(*a,**kw)
    monkeypatch.setattr(cli,"_index_roles",track)
    if private_dir.supported():
        monkeypatch.setattr(private_dir,"_read_members",lambda *a,**kw:pytest.fail("unexpected member read"))
    else:
        monkeypatch.setattr(private_dir,"_read_path",lambda *a,**kw:pytest.fail("unexpected member read"))
    forbid_reads(monkeypatch)
    refuse(cli,"verify-export",args,tmp_path,capsys)
    assert checked==[1]


def test_export_header_compares_exact_projected_native_files(headers,tmp_path,monkeypatch,capsys):
    # The detached inspector has already checked its own transport.
    # A different (even internally consistent) transport cannot be used
    # as a substitute for the selected pinned study result's projection.
    changed=copy.deepcopy(headers["files"])
    changed["original_report"]=reseal(changed["original_report"],lambda p:p.update(unexpected_projection=True))
    monkeypatch.setattr(cli,"_read_export",lambda *a,**kw:(headers["index"],changed))
    forbid_reads(monkeypatch)
    refuse(cli,"verify-export",headers["verify-export"],tmp_path,capsys)


def test_investigation_and_monitor_reuse_core_manifest_preflight(headers,tmp_path,monkeypatch,capsys):
    changed=reseal(headers["manifest"],lambda p:p.update(research_only=False))
    args=changed_control(tmp_path,[*headers["common"],*headers["current"]],"manifest",changed)
    forbid_reads(monkeypatch)
    refuse(inv_cli,"inventory",args,tmp_path,capsys)
    partition=["--partition","qualification"] if headers["scope"]=="protected" else []
    # Roster is reference-free; drop snapshot flags.
    refuse(mon_cli,"roster",[*args[:10],*partition],tmp_path,capsys)


def test_result_status_conflict_refused_by_metadata_preflight(headers,tmp_path,monkeypatch,capsys):
    # This wrapper status is now reconciled against the embedded handoff.
    # A self-consistent hash does not make an inconsistent status valid.
    changed=reseal(headers["result"],lambda p:p.update(all_required_components_replayed=not p["all_required_components_replayed"]))
    args=changed_control(tmp_path,headers["verify"],"receipt",changed)
    calls=[]
    original=cli._pre_inputs
    def track(*a,**kw):
        calls.append("pre")
        return original(*a,**kw)
    monkeypatch.setattr(cli,"_pre_inputs",track)
    refuse(cli,"verify",args,tmp_path,capsys)
    assert calls==[]


@pytest.mark.parametrize("role",["manifest","prepared","attachment","result"])
def test_valid_metadata_headers_preserve_original_envelope(headers,role):
    common=headers["common"]
    current=headers["current"]
    scope=headers["scope"]
    manifest,p=cli._manifest_header(flag(common,"manifest"),flag(common,"manifest-pin"))
    prepared=cli._stage_header(flag(common,"prepared"),flag(common,"prepared-pin"),
                               scope,manifest["sha256"],manifest)
    attachment=cli._attachment_header(flag(current,"attachment"),flag(current,"attachment-pin"),
                                      scope,prepared["sha256"])
    result=cli._result_header(flag(current,"result"),flag(current,"result-pin"),scope,
                              manifest["sha256"],prepared["sha256"],attachment["sha256"],
                              prepared,attachment,manifest)
    actual={"manifest":manifest,"prepared":prepared,"attachment":attachment,"result":result}
    assert actual[role]==headers[role]


@pytest.mark.parametrize("field",["cohort_design_sha256","cohort_inventory_sha256",
                                  "pre_reference_artifact_lock_sha256",
                                  "previous_report_sha256","current_report_sha256"])
def test_native_revision_rehashed_for_other_report_refused(headers,tmp_path,monkeypatch,capsys,field):
    changed=nested(headers["change"],"revision_report",lambda p:p.update({field:"0"*64}))
    args=changed_control(tmp_path,headers["verify-change"],"receipt",changed)
    forbid_reads(monkeypatch)
    refuse(cli,"verify-change",args,tmp_path,capsys)


def test_native_revision_scope_specific_design_pin_cannot_drift(headers,tmp_path,monkeypatch,capsys):
    field="protected_retained_design_sha256" if headers["scope"]=="protected" else "retained_design_sha256"
    changed=nested(headers["change"],"revision_report",lambda p:p.update({field:"0"*64}))
    args=changed_control(tmp_path,headers["verify-change"],"receipt",changed)
    forbid_reads(monkeypatch)
    refuse(cli,"verify-change",args,tmp_path,capsys)


@pytest.mark.parametrize("field",["clinical_validation","previous_reference_superseded",
                                  "current_reference_selected_as_truth"])
def test_native_revision_cannot_claim_reference_replacement_or_authority(headers,tmp_path,monkeypatch,capsys,field):
    changed=nested(headers["change"],"revision_report",lambda p:p.update({field:True}))
    args=changed_control(tmp_path,headers["verify-change"],"receipt",changed)
    forbid_reads(monkeypatch)
    refuse(cli,"verify-change",args,tmp_path,capsys)


def test_native_revision_same_report_flag_must_match_native_pins(headers,tmp_path,monkeypatch,capsys):
    changed=nested(headers["change"],"revision_report",lambda p:p.update(same_report=not p["same_report"]))
    args=changed_control(tmp_path,headers["verify-change"],"receipt",changed)
    forbid_reads(monkeypatch)
    refuse(cli,"verify-change",args,tmp_path,capsys)


@pytest.mark.parametrize("mutation",[
    lambda p:p["entries"][0].update(native_sha256="0"*64),
    lambda p:p["entries"][0].update(role_bound_sha256="0"*64),
    lambda p:p["entries"][0].update(canonical_bytes=1),
    lambda p:p["entries"][0].update(schema="wrong/1"),
    lambda p:p["entries"].reverse(),
    lambda p:p.update(aggregate_canonical_receipt_bytes=1),
    lambda p:p.update(all_required_components_replayed=not p["all_required_components_replayed"]),
    lambda p:p.update(original_bundle_replayed_at_export=False),
])
def test_export_index_must_equal_expected_projection_before_member_reads(headers,tmp_path,monkeypatch,capsys,mutation):
    tmp_path.chmod(0o700)
    changed=reseal(headers["index"],mutation)
    root=tmp_path/"index-only"
    root.mkdir(mode=0o700)
    io.write(root/"index.json",changed)
    args=replace(replace(headers["verify-export"],"export-dir",root),"index-pin",changed["sha256"])
    if private_dir.supported():
        monkeypatch.setattr(private_dir,"_read_members",lambda *a,**kw:pytest.fail("unexpected member read"))
    else:
        monkeypatch.setattr(private_dir,"_read_path",lambda *a,**kw:pytest.fail("unexpected member read"))
    forbid_reads(monkeypatch)
    refuse(cli,"verify-export",args,tmp_path,capsys)


def test_freeze_attachment_refuses_invalid_native_prepared_lock(headers,tmp_path,monkeypatch,capsys):
    changed=reseal(headers["prepared"],lambda p:p["lock_receipt"].update(sha256="0"*64))
    path=write_control(tmp_path,"prepared",changed)
    args=["--prepared",path,"--prepared-pin",changed["sha256"],
          "--reference-dir",flag(headers["current"],"reference-dir")]
    if headers["scope"]=="protected":
        args.extend(("--separation-pin",headers["separation_pin"]))
    forbid_reads(monkeypatch)
    refuse(cli,"freeze-attachment",args,tmp_path,capsys)


def test_reference_commitment_mismatch_is_not_reclassified_as_negative_label(headers,tmp_path,monkeypatch,capsys):
    # Correct shape and pinned metadata, but the committed evidence hash
    # differs from the original directory. It must reach full replay
    # and fail rather than being treated as an absent reference.
    def mutate(p):
        row=next(row for row in p["entries"] if row["role"]=="evidence")
        row["role_bound_sha256"]=d("different evidence")
    changed=reseal(headers["attachment"],mutate)
    args=changed_control(tmp_path,headers["report"],"attachment",changed)
    calls=[]
    original=cli._reference_inputs
    def track(*a,**kw):
        calls.append("reference")
        return original(*a,**kw)
    monkeypatch.setattr(cli,"_reference_inputs",track)
    refuse(cli,"report",args,tmp_path,capsys)
    assert calls==["reference"]


def test_core_change_header_keeps_native_scientific_replay_mandatory(headers,tmp_path,monkeypatch,capsys):
    # A self-consistent envelope can still contain a changed scientific
    # conclusion. Header verification alone cannot attest that result.
    changed=nested(headers["change"],"revision_report",lambda p:p.update(unexpected_scientific_claim=True))
    args=changed_control(tmp_path,headers["verify-change"],"receipt",changed)
    calls=[]
    original=cli._pre_inputs
    def track(*a,**kw):
        calls.append("pre")
        return original(*a,**kw)
    monkeypatch.setattr(cli,"_pre_inputs",track)
    refuse(cli,"verify-change",args,tmp_path,capsys)
    assert calls==["pre"]


def test_exact_detached_index_is_accepted_by_header_reader(headers):
    index,files=cli._read_export(headers["export_dir"],headers["index"]["sha256"],
                                 projected_index=headers["index"])
    assert index==headers["index"]
    assert files==headers["files"]


def test_matching_headers_do_not_replace_native_replay(headers, tmp_path, monkeypatch, capsys):
    calls = []
    original = cli._pre_inputs
    def corrupted(*args, **kwargs):
        calls.append("pre")
        inputs = original(*args, **kwargs)
        return dict(inputs, unexpected_test_role=[])
    monkeypatch.setattr(cli, "_pre_inputs", corrupted)
    refuse(cli, "verify", headers["verify"], tmp_path, capsys)
    assert calls == ["pre"]
