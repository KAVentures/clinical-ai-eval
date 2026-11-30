"""Native controlled citation provenance uses the existing exact artifact contracts."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_source_catalog as catalog
from caeval import citation_retained_execution as retained
from caeval import citation_controlled_provenance as provenance
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_controlled_bridge import study, collect, child
from tests_unit.test_citation_retained_execution import policy, input_artifact, execution, binding


def fixture(study, failed=False):
    p, traces, spec = study
    if failed:
        traces["traces"][1].update(model_status="timeout",answer="",atomic_claims=[])
    z = policy()
    docs, entries, texts = [], [], []
    for source in p["spec"]["sources"]:
        name = "doc-"+source["source_id"]
        prefix = "Fictional header. Å😀\n"
        text = prefix+source["text"]+"\nFictional footer."
        doc = catalog.prepare_document(name,source["version"],"synthetic_fixture",d(name),
                                       d("acquisition"+name),"2026-01-01",text)
        docs.append(doc)
        texts.append({"document_id":name,"text":text})
        entries.append(catalog.prepare_source(source["source_id"],source["version"],
                      source["status"],doc,len(prefix),len(prefix)+len(source["text"]),
                      "2025-01-01","2027-01-01",d("span"+name),text))
    cat = catalog.freeze({
        "catalog_id":"native-source-catalog","source_policy_sha256":z["sha256"],
        "catalog_basis_sha256":d("catalog"),"as_of":spec["as_of"],
        "documents":docs,"sources":entries,"research_only":True,
    })
    extracted = catalog.extract(cat,cat["sha256"],texts,[row["source_id"] for row in entries])
    spec["source_metadata"] = extracted["source_metadata"]
    args = collect(p,traces,spec)
    source_proof = {"catalog":cat,"catalog_sha256":cat["sha256"],"documents":texts}
    proofs=[]
    query_map={q["query_id"]:q for q in p["queries"]}
    for trace in traces["traces"]:
        if trace["model_status"]!="complete":
            continue
        qid=trace["query_id"]
        plan=child(args,qid)
        i=input_artifact(plan,query_map[qid]["query"])
        e=execution(plan,i,z,qid)
        b=binding(plan,i,z,e)
        proofs.append({"query_id":qid,"input":i,"input_sha256":i["sha256"],"execution":e,
                       "execution_sha256":e["sha256"],"binding":b,"binding_sha256":b["sha256"]})
    return (*args,z,z["sha256"],source_proof,proofs)


def run(args):
    receipt=provenance.report(*args)
    assert provenance.verify(*args,receipt,receipt["sha256"])==receipt
    return receipt["payload"]


def test_native_exact_source_and_execution_replay(study):
    args=fixture(study)
    p=run(args)
    assert p["source_catalog_replayed"]
    assert p["controlled_source_catalog_receipt"]["payload"]["controlled_source_count"]==3
    assert p["proof_status_counts"]=={
        "response_unavailable":0,"retained_execution_not_supplied":0,"replayed":4}
    assert p["all_completed_response_artifacts_replayed"]
    assert p["all_planned_response_artifacts_replayed"]
    assert sum(r["cited_sources_not_returned_count"] for r in p["queries"])==1
    for field in ("publisher_authenticity_verified","actual_provider_execution_verified",
                  "actual_input_delivery_verified","actual_retrieval_execution_verified",
                  "actual_source_policy_execution_verified","clinical_validation",
                  "canonical_requirements_satisfied","decision_grade","deployment_authorized"):
        assert not p[field]
    assert b"Fictional" not in qual.canonical(p)


def test_failed_response_and_missing_retained_proof_separate(study):
    args=list(fixture(study,failed=True))
    args[-1].pop()
    p=run(args)
    assert p["proof_status_counts"]=={
        "response_unavailable":1,"retained_execution_not_supplied":1,"replayed":2}
    assert not p["all_completed_response_artifacts_replayed"]
    assert not p["all_planned_response_artifacts_replayed"]
    for row in p["queries"]:
        if row["proof_status"]!="replayed":
            assert row["execution_sha256"] is None
            assert row["cited_sources_not_returned_count"] is None


def test_all_completed_replayed_does_not_hide_failed_native_response(study):
    p=run(fixture(study,failed=True))
    assert p["all_completed_response_artifacts_replayed"]
    assert not p["all_planned_response_artifacts_replayed"]


def test_missing_source_catalog_receipt_explicit(study):
    args=list(fixture(study))
    args[-2]=None
    p=run(args)
    assert not p["source_catalog_replayed"]
    assert p["controlled_source_catalog_receipt"] is None
    assert p["all_planned_response_artifacts_replayed"]


def test_mutated_retained_source_bytes_rejected(study):
    args=list(fixture(study))
    args[-2]["documents"][0]["text"]+=" "
    with pytest.raises(ValueError):
        run(args)


def test_wrong_policy_pin_rejected(study):
    args=list(fixture(study))
    args[9]=d("wrong policy")
    with pytest.raises(ValueError):
        run(args)


def test_exact_input_binding_requires_native_prompt_not_only_scope(study):
    args=list(fixture(study))
    row=args[-1][0]
    plan=child(args[:8],row["query_id"])
    i=input_artifact(plan,"Different prompt with same declared clinical scope.")
    e=execution(plan,i,args[8],row["query_id"])
    b=binding(plan,i,args[8],e)
    row.update(input=i,input_sha256=i["sha256"],execution=e,execution_sha256=e["sha256"],
               binding=b,binding_sha256=b["sha256"])
    with pytest.raises(ValueError,match="exact native controlled prompt"):
        run(args)


def test_execution_id_reused_under_new_digest_rejected(study):
    args=list(fixture(study))
    first,second=args[-1][:2]
    plan=child(args[:8],second["query_id"])
    e=execution(plan,second["input"],args[8],first["execution"]["payload"]["execution_id"])
    b=binding(plan,second["input"],args[8],e)
    second.update(execution=e,execution_sha256=e["sha256"],binding=b,binding_sha256=b["sha256"])
    with pytest.raises(ValueError,match="execution reused"):
        run(args)


def test_wrong_query_proof_rejected(study):
    args=list(fixture(study))
    args[-1][0]["query_id"]="unknown"
    with pytest.raises(ValueError,match="no completed"):
        run(args)


def test_resealed_provenance_receipt_cannot_claim_authenticity(study):
    args=fixture(study)
    result=provenance.report(*args)
    p=copy.deepcopy(result["payload"])
    p["publisher_authenticity_verified"]=True
    changed=qual.seal(provenance.SCHEMA,p)
    with pytest.raises(ValueError,match="does not replay"):
        provenance.verify(*args,changed,changed["sha256"])


def test_retained_provenance_cli_replays_exact_native_prompt_and_catalog(study,tmp_path,capsys):
    from caeval import citation_applicability_cli as io
    from caeval import citation_controlled_bridge_cli as cli
    tmp_path.chmod(0o700)
    (native,np,design,dp,traces,tp,inventory,ip,z,zp,source,proofs)=fixture(study,failed=True)
    def put(name,value):
        path=tmp_path/name
        io.write(path,value)
        return str(path)
    args=["--native-plan",put("native.json",native),"--native-pin",np,
          "--design",put("design.json",design),"--design-pin",dp,
          "--tracepack",put("traces.json",traces),"--trace-pin",tp,
          "--inventory",put("inventory.json",inventory),"--inventory-pin",ip,
          "--policy",put("policy.json",z),"--policy-pin",zp,
          "--source-proof",put("source.json",source),
          "--execution-proofs",put("execution-proofs.json",proofs)]
    dest=str(tmp_path/"report.json")
    assert cli.main(["provenance-report",*args,"--out",dest])==0
    receipt=io.read(dest)
    assert receipt["payload"]["source_catalog_replayed"]
    assert receipt["payload"]["proof_status_counts"]["response_unavailable"]==1
    verified=str(tmp_path/"verified.json")
    assert cli.main(["provenance-verify",*args,"--receipt",dest,"--receipt-pin",
                     receipt["sha256"],"--out",verified])==0
    assert io.read(verified)==receipt
    captured=capsys.readouterr()
    assert "Fictional" not in captured.out+captured.err
    assert str(tmp_path) not in captured.out+captured.err
