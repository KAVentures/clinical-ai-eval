"""Retained source extraction lineage and exact catalog-to-plan matching."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_source_catalog as catalog
from tests_unit.test_citation_applicability import spec,d


def fixture():
    raw=spec()
    documents=[]
    retained=[]
    entries=[]
    for source in raw["pack"]["sources"]:
        ident="doc-"+source["source_id"]
        # Unicode prefix tests code-point offsets instead of UTF-8 byte offsets.
        prefix="Å😀\n"
        text=prefix+source["text"]+"\nSynthetic footer."
        doc=catalog.prepare_document(ident,"1","synthetic_fixture",d(ident),
                                     d("collection "+ident),"2026-01-01",text)
        documents.append(doc)
        retained.append({"document_id":ident,"text":text})
        entries.append(catalog.prepare_source(source["source_id"],source["version"],
                      source["status"],doc,len(prefix),len(prefix)+len(source["text"]),
                      "2025-01-01","2027-01-01",d("extraction "+ident),text))
    c=catalog.freeze({"catalog_id":"fixture-catalog","source_policy_sha256":d("policy"),
                      "catalog_basis_sha256":d("catalog"),"as_of":raw["scope"]["as_of"],
                      "documents":documents,"sources":entries,"research_only":True})
    extraction=catalog.extract(c,c["sha256"],retained,[r["source_id"] for r in entries])
    raw["pack"]["sources"]=extraction["sources"]
    raw["source_metadata"]=extraction["source_metadata"]
    return raw,c,retained,extraction


def match(raw,c,retained):
    p=qual.freeze(raw)
    result=catalog.match(p,p["sha256"],c,c["sha256"],retained,d("policy"))
    assert catalog.verify(p,p["sha256"],c,c["sha256"],retained,d("policy"),
                          result,result["sha256"])==result
    return result["payload"]


def test_exact_utf8_extraction_and_provenance_match():
    raw,c,retained,extraction=fixture()
    assert extraction["sources"]==spec()["pack"]["sources"]
    for row,binding in zip(extraction["source_metadata"],extraction["bindings"]):
        assert row["provenance_sha256"]==binding["sha256"]
        assert binding["payload"]["start"]==3
        assert not binding["payload"]["publisher_authenticity_verified"]
    p=match(raw,c,retained)
    assert p["embedded_source_count"]==2
    assert p["all_embedded_source_bytes_replayed"]
    assert p["all_cited_sources_present_in_plan"]
    assert p["pair_declared_state_counts"]=={"current_declared":2}
    for key in ("catalog_completeness_verified","publisher_authenticity_verified",
                "source_policy_execution_verified","clinical_validation","decision_grade",
                "deployment_authorized"):
        assert not p[key]
    assert b"Synthetic evidence" not in qual.canonical(p)


def test_absent_and_omitted_citations_differ():
    raw,c,retained,_=fixture()
    raw["pack"]["sources"].pop(0)
    raw["source_metadata"].pop(0)
    raw["pack"]["claims"][0]["cited_source_ids"].append("missing-ref")
    p=match(raw,c,retained)
    assert p["cited_source_ids_omitted_from_plan"]==["ref-a"]
    assert p["cited_source_ids_absent_from_catalog"]==["missing-ref"]
    assert p["embedded_source_count"]==1
    assert p["pair_declared_state_counts"]=={"current_declared":1,"missing":2}
    assert not p["all_cited_sources_present_in_plan"]


@pytest.mark.parametrize("mutate",[
    lambda r:r.pop(),
    lambda r:r.append(copy.deepcopy(r[0])),
    lambda r:r[0].update(text=r[0]["text"].replace("Å","A")),
    lambda r:r[0].update(text=r[0]["text"]+" "),
    lambda r:r[0].update(document_id="unknown"),
])
def test_retained_document_inventory_must_match(mutate):
    raw,c,retained,_=fixture()
    mutate(retained)
    with pytest.raises(ValueError):
        match(raw,c,retained)


@pytest.mark.parametrize("mutate",[
    lambda p:p["sources"][0].update(text_sha256=d("fake")),
    lambda p:p["sources"][0].update(start=0),
    lambda p:p["sources"][0].update(end=p["sources"][0]["start"]),
    lambda p:p["sources"][0].update(document_id="unknown"),
    lambda p:p["sources"].append(copy.deepcopy(p["sources"][0])),
    lambda p:p["documents"].append(copy.deepcopy(p["documents"][0])),
    lambda p:p["documents"][0].update(retrieved_on="2026-01-03"),
    lambda p:p["documents"][0].update(codepoint_count=True),
    lambda p:p["documents"][0].update(origin_kind="official_verified"),
    lambda p:p["documents"][0].update(text_sha256=d("fake document")),
    lambda p:p.update(research_only=False),
])
def test_catalog_mutations_fail_validation_or_byte_replay(mutate):
    raw,c,retained,_=fixture()
    payload=copy.deepcopy(c["payload"])
    mutate(payload)
    with pytest.raises(ValueError):
        changed=catalog.freeze(payload)
        match(raw,changed,retained)


@pytest.mark.parametrize("mutate",[
    lambda s:s["source_metadata"][0].update(provenance_sha256=d("different")),
    lambda s:s["source_metadata"][0].update(effective_on="2025-02-01"),
    lambda s:s["source_metadata"][0].update(retrieved_on="2025-12-31"),
    lambda s:s["source_metadata"][0].update(expires_on=None),
    lambda s:s["pack"]["sources"][0].update(status="superseded"),
    lambda s:s["scope"].update(as_of="2026-01-03"),
])
def test_plan_source_and_cutoff_must_match_catalog(mutate):
    raw,c,retained,_=fixture()
    mutate(raw)
    with pytest.raises(ValueError):
        match(raw,c,retained)


def test_policy_pin_and_receipt_replay():
    raw,c,retained,_=fixture()
    p=qual.freeze(raw)
    with pytest.raises(ValueError,match="policy"):
        catalog.match(p,p["sha256"],c,c["sha256"],retained,d("wrong"))
    result=catalog.match(p,p["sha256"],c,c["sha256"],retained,d("policy"))
    payload=copy.deepcopy(result["payload"])
    payload["publisher_authenticity_verified"]=True
    forged=qual.seal(catalog.MATCH,payload)
    with pytest.raises(ValueError,match="does not replay"):
        catalog.verify(p,p["sha256"],c,c["sha256"],retained,d("policy"),
                       forged,forged["sha256"])


@pytest.mark.parametrize("ids",[["missing"],["ref-a","ref-a"]])
def test_unknown_or_duplicate_extraction_refused(ids):
    _,c,retained,_=fixture()
    with pytest.raises(ValueError):
        catalog.extract(c,c["sha256"],retained,ids)


def test_empty_catalog_and_missing_citations():
    raw=spec()
    raw["pack"]["sources"]=[]
    raw["source_metadata"]=[]
    c=catalog.freeze({"catalog_id":"empty","source_policy_sha256":d("policy"),
                      "catalog_basis_sha256":d("empty"),"as_of":raw["scope"]["as_of"],
                      "documents":[],"sources":[],"research_only":True})
    p=match(raw,c,[])
    assert p["catalog_source_count"]==0
    assert p["embedded_source_count"]==0
    assert p["cited_source_ids_absent_from_catalog"]==["ref-a","ref-b"]
    assert not p["all_cited_sources_present_in_plan"]
