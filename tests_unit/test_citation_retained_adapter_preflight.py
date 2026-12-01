"""Investigation/lifecycle preflight: refuse wrong metadata before raw study reads.

The fixtures use real native receipts. Each adversarial case modifies only
control metadata or an independently supplied pin. A successful preflight
never certifies the underlying evidence; the canonical adapter still replays.
"""
import copy
from pathlib import Path

import pytest

from caeval import citation_applicability as qual
from caeval import citation_applicability_cli as io
from caeval import citation_retained_study_bundle_cli as files
from caeval import citation_retained_bundle_investigation_cli as inv_cli
from caeval import citation_retained_bundle_lifecycle_cli as mon_cli
from caeval import citation_retained_bundle_investigation as adapter
from caeval import citation_retained_bundle_lifecycle as lifecycle
from caeval import citation_retained_investigation_worklist as work
from tests_unit.test_citation_retained_study_bundle_cli import Workspace, stage
from tests_unit.test_citation_retained_bundle_investigation_cli import snapshot_flags
from tests_unit.test_citation_retained_investigation_inspection import spec as inspection_spec
from tests_unit.test_citation_retained_cohort_monitor import spec as monitor_spec, NEXT, LATER
from tests_unit.test_citation_applicability import d


def flag(args, name):
    return args[args.index("--"+name)+1]


def replace(args, name, value):
    out=list(args)
    out[out.index("--"+name)+1]=str(value)
    return out


def attach(args, name, path, value):
    return [*args,"--"+name,str(path),"--"+name+"-pin",value["sha256"]]


def prefixed(args, prefix):
    return [value if i%2 else "--"+prefix+"-"+value[2:] for i,value in enumerate(args)]


def write_mutation(tmp_path, args, role, mutate):
    tmp_path.chmod(0o700)
    original=io.read(flag(args,role))
    p=copy.deepcopy(original["payload"])
    mutate(p)
    changed=qual.seal(original["schema"],p)
    path=tmp_path/(role+".json")
    io.write(path,changed)
    return replace(replace(args,role,path),role+"-pin",changed["sha256"])


def refuse_reads(monkeypatch):
    def forbidden(*args,**kwargs):
        pytest.fail("raw study directory opened before pinned metadata preflight")
    monkeypatch.setattr(files,"_pre_inputs",forbidden)
    monkeypatch.setattr(files,"_reference_inputs",forbidden)


def refuse(module, action, args, tmp_path, capsys):
    path=tmp_path/"refused.json"
    assert module.main([action,*args,"--out",str(path)])==2
    assert not path.exists()
    output=capsys.readouterr()
    assert str(tmp_path) not in output.out+output.err
    assert "Synthetic" not in output.out+output.err


@pytest.fixture(scope="module",params=["matched","protected"])
def controls(request,tmp_path_factory):
    scope=request.param
    ws=Workspace(tmp_path_factory.mktemp("adapter-preflight-"+scope))
    common,prepared,refs,sep_pin,direct=stage(ws,scope,selected=[])
    flags,snap=snapshot_flags(ws,common,prepared,refs,sep_pin,"current")
    args=[*common,*flags]
    native_args=(*direct,snap)
    inventory=adapter.inventory(*native_args)
    inv_path=ws.put("inventory",inventory)
    inv_args=attach(args,"inventory",inv_path,inventory)
    part=None if scope=="matched" else "qualification"
    views=work._views(inventory["payload"]["native_inventory"])
    ids=sorted(row["finding_id"] for row in views[part]["findings"])[:2]
    assert ids
    selection={"worklist_id":"preflight-work","selection_basis_sha256":d("selection"),
               "partition":part,"finding_ids":ids,"page_size":1,"research_only":True}
    selection_path=ws.put("worklist-spec",selection)
    wl=adapter.worklist(*native_args,inventory,inventory["sha256"],selection)
    wl_path=ws.put("worklist",wl)
    wargs=attach(inv_args,"worklist",wl_path,wl)
    wcall=(*native_args,inventory,inventory["sha256"],wl,wl["sha256"])
    page=adapter.page(*wcall,0)
    page_path=ws.put("page",page)
    inspection=adapter.freeze_inspection(*wcall,inspection_spec(ids))
    inspection_path=ws.put("inspection-design",inspection)
    iargs=attach(wargs,"design",inspection_path,inspection)
    ir=adapter.report_inspection(*wcall,inspection,inspection["sha256"],[])
    ir_path=ws.put("inspection-report",ir)
    record_args=[*iargs,"--records",ws.put("records",[])]
    roster=lifecycle.roster(*direct,partition=part)
    design=lifecycle.freeze(*native_args,monitor_spec(roster),partition=part)
    design_path=ws.put("monitor-design",design)
    margs=attach(args,"design",design_path,design)
    mcall=(*native_args,design,design["sha256"])
    first=lifecycle.report(*mcall,[],NEXT)
    second=lifecycle.report(*mcall,[],LATER)
    first_path=ws.put("first-monitor-report",first)
    checkpoints=[{"observations":[],"as_of":day,"receipt":receipt,"receipt_sha256":receipt["sha256"]}
                 for day,receipt in ((NEXT,first),(LATER,second))]
    hr=lifecycle.history_report(*mcall,checkpoints)
    hr_path=ws.put("history-report",hr)
    history_args=[*margs,"--checkpoints",ws.put("checkpoints",checkpoints)]
    obs_args=[*margs,"--observations",ws.put("observations",[]),"--as-of",NEXT]
    prior_flags,prior_snap=snapshot_flags(ws,common,prepared,dict(refs,evidence=[]),sep_pin,"prior")
    prior_inventory=adapter.inventory(*direct,prior_snap)
    prior_inv_path=ws.put("prior-inventory",prior_inventory)
    comparisons=[*common,*prefixed(attach(prior_flags,"inventory",prior_inv_path,prior_inventory),"previous"),
                 *prefixed(attach(flags,"inventory",inv_path,inventory),"current")]
    comparison=adapter.compare(*direct,prior_snap,snap,prior_inventory,prior_inventory["sha256"],
                               inventory,inventory["sha256"])
    comparison_path=ws.put("comparison",comparison)
    dependency_args=[*common,*prefixed(prior_flags,"previous"),*prefixed(flags,"current")]
    deps=lifecycle.compare_dependencies(*direct,prior_snap,snap)
    deps_path=ws.put("dependencies",deps)
    return {
        "scope":scope,"common":common,"args":args,
        "worklist":[*inv_args,"--spec",selection_path],
        "verify-inventory":attach(args,"receipt",inv_path,inventory),
        "verify-worklist":attach(inv_args,"receipt",wl_path,wl),
        "page":[*wargs,"--page-index","0"],
        "verify-page":attach([*wargs,"--page-index","0"],"receipt",page_path,page),
        "packet":[*iargs,"--page-index","0","--actor-id","one"],
        "report-inspection":record_args,
        "verify-inspection":attach(record_args,"receipt",ir_path,ir),
        "compare":comparisons,
        "verify-change":attach(comparisons,"receipt",comparison_path,comparison),
        "report":obs_args,
        "verify":attach(obs_args,"receipt",first_path,first),
        "history":history_args,
        "verify-history":attach(history_args,"receipt",hr_path,hr),
        "dependencies":dependency_args,
        "verify-dependencies":attach(dependency_args,"receipt",deps_path,deps),
        "native_args":native_args,"inventory":inventory,"worklist_value":wl,
        "inspection_value":inspection,"monitor_value":design,
    }


@pytest.mark.parametrize("action,role",[
    ("inventory","manifest"),("inventory","prepared"),
    ("inventory","attachment"),("inventory","result"),
    ("verify-inventory","receipt"),("worklist","inventory"),
    ("verify-worklist","receipt"),("page","worklist"),
    ("verify-page","receipt"),("packet","design"),
    ("report-inspection","design"),("verify-inspection","receipt"),
    ("compare","previous-result"),("compare","current-result"),
    ("compare","previous-inventory"),("compare","current-inventory"),
    ("verify-change","receipt"),
])
def test_investigation_wrong_independent_pin_precedes_all_raw_reads(controls,monkeypatch,tmp_path,capsys,action,role):
    args=controls["args"] if action=="inventory" else controls[action]
    changed=replace(args,role+"-pin","0"*64)
    refuse_reads(monkeypatch)
    refuse(inv_cli,action,changed,tmp_path,capsys)


@pytest.mark.parametrize("action,role",[
    ("report","manifest"),("report","prepared"),("report","attachment"),
    ("report","result"),("report","design"),("verify","receipt"),
    ("history","design"),("verify-history","receipt"),
    ("dependencies","previous-result"),("dependencies","current-result"),
    ("verify-dependencies","receipt"),
])
def test_lifecycle_wrong_independent_pin_precedes_all_raw_reads(controls,monkeypatch,tmp_path,capsys,action,role):
    changed=replace(controls[action],role+"-pin","0"*64)
    refuse_reads(monkeypatch)
    refuse(mon_cli,action,changed,tmp_path,capsys)


@pytest.mark.parametrize("action,role,field",[
    ("worklist","inventory","prepared_sha256"),
    ("worklist","inventory","study_result_sha256"),
    ("worklist","inventory","reference_attachment_sha256"),
    ("verify-inventory","receipt","input_manifest_sha256"),
    ("page","worklist","bundle_inventory_sha256"),
    ("page","worklist","study_result_sha256"),
    ("packet","design","inventory_sha256"),
    ("packet","design","worklist_sha256"),
    ("verify-page","receipt","worklist_sha256"),
    ("verify-inspection","receipt","inspection_design_sha256"),
    ("verify-change","receipt","previous_result_sha256"),
    ("verify-change","receipt","current_bundle_inventory_sha256"),
])
def test_resealed_investigation_associations_refused(controls,monkeypatch,tmp_path,capsys,action,role,field):
    args=write_mutation(tmp_path,controls[action],role,lambda p:p.update({field:"0"*64}))
    refuse_reads(monkeypatch)
    refuse(inv_cli,action,args,tmp_path,capsys)


@pytest.mark.parametrize("action,role,field",[
    ("report","design","handoff_sha256"),
    ("verify","receipt","monitor_design_sha256"),
    ("verify","receipt","study_result_sha256"),
    ("verify-history","receipt","reference_attachment_sha256"),
    ("verify-history","receipt","prepared_sha256"),
    ("verify-dependencies","receipt","previous_result_sha256"),
    ("verify-dependencies","receipt","current_result_sha256"),
])
def test_resealed_lifecycle_associations_refused(controls,monkeypatch,tmp_path,capsys,action,role,field):
    args=write_mutation(tmp_path,controls[action],role,lambda p:p.update({field:"0"*64}))
    refuse_reads(monkeypatch)
    refuse(mon_cli,action,args,tmp_path,capsys)


def test_native_inventory_from_other_report_refused_even_when_outer_pin_valid(controls,monkeypatch,tmp_path,capsys):
    def mutate(p):
        native=p["native_inventory"]
        n=copy.deepcopy(native["payload"])
        n["base_report_sha256"]="0"*64
        p["native_inventory"]=qual.seal(native["schema"],n)
    args=write_mutation(tmp_path,controls["worklist"],"inventory",mutate)
    refuse_reads(monkeypatch)
    refuse(inv_cli,"worklist",args,tmp_path,capsys)


def test_native_worklist_from_other_inventory_refused_even_when_outer_pin_valid(controls,monkeypatch,tmp_path,capsys):
    def mutate(p):
        native=p["native_worklist"]
        n=copy.deepcopy(native["payload"])
        n["inventory_sha256"]="0"*64
        p["native_worklist"]=qual.seal(native["schema"],n)
    args=write_mutation(tmp_path,controls["page"],"worklist",mutate)
    refuse_reads(monkeypatch)
    refuse(inv_cli,"page",args,tmp_path,capsys)


@pytest.mark.parametrize("action",["verify-inventory","verify-worklist","verify-page","verify-inspection","verify-change"])
def test_claimed_clinical_authority_refused_in_investigation_header(controls,monkeypatch,tmp_path,capsys,action):
    args=write_mutation(tmp_path,controls[action],"receipt",lambda p:p.update(clinical_validation=True))
    refuse_reads(monkeypatch)
    refuse(inv_cli,action,args,tmp_path,capsys)


@pytest.mark.parametrize("action",["verify","verify-history","verify-dependencies"])
def test_claimed_deployment_authority_refused_in_lifecycle_header(controls,monkeypatch,tmp_path,capsys,action):
    args=write_mutation(tmp_path,controls[action],"receipt",lambda p:p.update(deployment_authorized=True))
    refuse_reads(monkeypatch)
    refuse(mon_cli,action,args,tmp_path,capsys)


@pytest.mark.parametrize("page_index",["-1","99999"])
def test_invalid_page_index_refused_before_raw_read(controls,monkeypatch,tmp_path,capsys,page_index):
    args=replace(controls["page"],"page-index",page_index)
    refuse_reads(monkeypatch)
    refuse(inv_cli,"page",args,tmp_path,capsys)


def test_monitor_partition_mismatch_refused(controls,monkeypatch,tmp_path,capsys):
    partition=None if controls["scope"]=="protected" else "qualification"
    args=write_mutation(tmp_path,controls["report"],"design",lambda p:p.update(partition=partition))
    refuse_reads(monkeypatch)
    refuse(mon_cli,"report",args,tmp_path,capsys)


def change_checkpoint(tmp_path,args,mutate):
    tmp_path.chmod(0o700)
    rows=copy.deepcopy(io.read(flag(args,"checkpoints")))
    mutate(rows)
    path=tmp_path/"changed-checkpoints.json"
    io.write(path,rows)
    return replace(args,"checkpoints",path)


@pytest.mark.parametrize("field",["study_result_sha256","reference_attachment_sha256","monitor_design_sha256",
                                  "prepared_sha256","input_manifest_sha256"])
def test_later_checkpoint_mismatched_metadata_refused_before_first_raw_read(controls,monkeypatch,tmp_path,capsys,field):
    def mutate(rows):
        last=rows[-1]
        p=copy.deepcopy(last["receipt"]["payload"])
        p[field]="0"*64
        receipt=qual.seal(lifecycle.MONITOR,p)
        last.update(receipt=receipt,receipt_sha256=receipt["sha256"])
    args=change_checkpoint(tmp_path,controls["history"],mutate)
    refuse_reads(monkeypatch)
    refuse(mon_cli,"history",args,tmp_path,capsys)


def test_native_checkpoint_handoff_pin_checked_before_read(controls,monkeypatch,tmp_path,capsys):
    def mutate(rows):
        last=rows[-1]
        p=copy.deepcopy(last["receipt"]["payload"])
        native=p["native_monitor_report"]
        n=copy.deepcopy(native["payload"])
        n["handoff_sha256"]="0"*64
        p["native_monitor_report"]=qual.seal(native["schema"],n)
        receipt=qual.seal(lifecycle.MONITOR,p)
        last.update(receipt=receipt,receipt_sha256=receipt["sha256"])
    args=change_checkpoint(tmp_path,controls["history"],mutate)
    refuse_reads(monkeypatch)
    refuse(mon_cli,"history",args,tmp_path,capsys)


@pytest.mark.parametrize("mutation",[
    lambda rows:rows[-1].update(receipt_sha256="0"*64),
    lambda rows:rows[-1].update(as_of="invalid date"),
    lambda rows:rows[-1].update(as_of="2020-01-01"),
    lambda rows:rows.clear(),
    lambda rows:rows.extend(copy.deepcopy(rows)*24),
])
def test_malformed_checkpoint_roster_refused_before_raw_read(controls,monkeypatch,tmp_path,capsys,mutation):
    args=change_checkpoint(tmp_path,controls["history"],mutation)
    refuse_reads(monkeypatch)
    refuse(mon_cli,"history",args,tmp_path,capsys)


def test_bad_expected_prior_syntax_refused_before_raw_read(controls,monkeypatch,tmp_path,capsys):
    refuse_reads(monkeypatch)
    refuse(mon_cli,"history",[*controls["history"],"--expected-prior","bad"],tmp_path,capsys)


def test_inconsistent_investigation_count_refused_at_metadata_preflight(controls,monkeypatch,tmp_path,capsys):
    # The current preflight reconciles the wrapper count against the
    # embedded native inventory, so the contradiction is decidable early.
    args=write_mutation(tmp_path,controls["verify-inventory"],"receipt",
                        lambda p:p["views"][0].update(finding_count=999))
    reads=[]
    original=files._pre_inputs
    def track(*a,**kw):
        reads.append("pre")
        return original(*a,**kw)
    monkeypatch.setattr(files,"_pre_inputs",track)
    refuse(inv_cli,"verify-inventory",args,tmp_path,capsys)
    assert reads==[]


def test_inconsistent_monitor_count_refused_at_metadata_preflight(controls,monkeypatch,tmp_path,capsys):
    args=write_mutation(tmp_path,controls["verify"],"receipt",
                        lambda p:p.update(entries_requiring_declared_dependency_review=999))
    reads=[]
    original=files._reference_inputs
    def track(*a,**kw):
        reads.append("reference")
        return original(*a,**kw)
    monkeypatch.setattr(files,"_reference_inputs",track)
    refuse(mon_cli,"verify",args,tmp_path,capsys)
    assert reads==[]


@pytest.mark.parametrize("kind", ["investigation", "monitor"])
def test_consistent_metadata_still_requires_committed_raw_replay(controls, monkeypatch, tmp_path, capsys, kind):
    # Use the original untampered pinned metadata. Simulate a corruption
    # after the actual committed reader returns; full native replay must
    # refuse it rather than trusting the successful metadata preflight.
    if kind == "investigation":
        module, action, args = inv_cli, "verify-inventory", controls["verify-inventory"]
        reader = "_pre_inputs"
    else:
        module, action, args = mon_cli, "verify", controls["verify"]
        reader = "_reference_inputs"
    reads = []
    original = getattr(files, reader)
    def corrupted(*a, **kw):
        reads.append(reader)
        result = original(*a, **kw)
        return dict(result, unexpected_test_role=[])
    monkeypatch.setattr(files, reader, corrupted)
    refuse(module, action, args, tmp_path, capsys)
    assert reads == [reader]
