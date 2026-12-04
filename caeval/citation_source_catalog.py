"""Pinned source-document and extraction lineage for citation qualification.

This verifies exact retained UTF-8 bytes and caller-declared source versions.
It does not establish that the retained bytes came from a publisher, that
the publisher is authoritative, or that a citation applies clinically.
External collection, permissions and source authenticity require governance.
"""
from __future__ import annotations

import hashlib
from collections import Counter

from . import citation_applicability as qual

CATALOG = "citation-source-catalog/1"
BINDING = "citation-source-extraction-binding/1"
MATCH = "citation-plan-source-catalog-match/1"
MAX_DOCUMENTS = 100
MAX_DOCUMENT_TEXT = 2_000_000
MAX_CORPUS_TEXT = 12_000_000
ORIGINS = frozenset(("publisher_snapshot","institutional_document","licensed_reference",
                     "synthetic_fixture","other_declared"))


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _index(rows, fields, key, limit, minimum=0):
    out={}
    for row in qual.array(rows,limit,minimum):
        qual.fields(row,fields)
        ident=qual.token(row[key])
        qual.require(ident not in out,"duplicate source inventory identifier")
        out[ident]=row
    return out


def _documents(rows):
    by_id=_index(rows,("document_id","document_version","origin_kind","origin_basis_sha256",
                       "acquisition_basis_sha256","retrieved_on","text_sha256","codepoint_count"),
                 "document_id",MAX_DOCUMENTS)
    for row in by_id.values():
        qual.string(row["document_version"],256)
        qual.require(row["origin_kind"] in ORIGINS,"unknown source origin")
        for field in ("origin_basis_sha256","acquisition_basis_sha256","text_sha256"):
            qual.digest(row[field])
        qual._day(row["retrieved_on"])
        qual.integer(row["codepoint_count"],1,MAX_DOCUMENT_TEXT)
    qual.require(sum(r["codepoint_count"] for r in by_id.values())<=MAX_CORPUS_TEXT,
                 "source corpus exceeds text limit")
    return by_id


def _entries(rows,documents):
    by_id=_index(rows,("source_id","source_version","status","document_id","start","end",
                       "text_sha256","effective_on","expires_on","extraction_basis_sha256"),
                 "source_id",qual.MAX_SOURCES)
    for row in by_id.values():
        qual.string(row["source_version"],256)
        qual.require(row["status"] in ("current","superseded"),"invalid source status")
        doc=documents.get(qual.token(row["document_id"]))
        qual.require(doc is not None,"source document not in catalog")
        start=qual.integer(row["start"],0,doc["codepoint_count"])
        end=qual.integer(row["end"],0,doc["codepoint_count"])
        qual.require(start<end and end-start<=qual.MAX_TEXT,"invalid source extraction span")
        qual.digest(row["text_sha256"])
        qual.digest(row["extraction_basis_sha256"])
        effective=qual._day(row["effective_on"])
        if row["expires_on"] is not None:
            qual.require(qual._day(row["expires_on"])>effective,"invalid source validity interval")
    return by_id


def _catalog(spec):
    qual.fields(spec,("catalog_id","source_policy_sha256","catalog_basis_sha256",
                       "as_of","documents","sources","research_only"))
    qual.require(spec["research_only"] is True,"research-only source catalog required")
    qual.token(spec["catalog_id"])
    qual.digest(spec["source_policy_sha256"])
    qual.digest(spec["catalog_basis_sha256"])
    cutoff=qual._day(spec["as_of"])
    documents=_documents(spec["documents"])
    for row in documents.values():
        qual.require(qual._day(row["retrieved_on"])<=cutoff,"future source acquisition")
    return documents,_entries(spec["sources"],documents)


def freeze(spec):
    """Freeze a declared catalog inventory, without raw document text."""
    _catalog(spec)
    return qual.seal(CATALOG,spec)


def _open(catalog,pin):
    p=qual.open_envelope(catalog,CATALOG,pin)
    docs,sources=_catalog(p)
    return p,docs,sources


def prepare_document(document_id,document_version,origin_kind,origin_basis_sha256,
                     acquisition_basis_sha256,retrieved_on,text):
    """Create one metadata row from exactly retained decoded UTF-8 text.

    The caller must retain the original source bytes and acquisition proof
    separately; this format intentionally supports only exact UTF-8 text.
    """
    qual.string(text,MAX_DOCUMENT_TEXT)
    row={"document_id":document_id,"document_version":document_version,
         "origin_kind":origin_kind,"origin_basis_sha256":origin_basis_sha256,
         "acquisition_basis_sha256":acquisition_basis_sha256,"retrieved_on":retrieved_on,
         "text_sha256":_sha(text),"codepoint_count":len(text)}
    _documents([row])
    return row


def prepare_source(source_id,source_version,status,document,start,end,
                   effective_on,expires_on,extraction_basis_sha256,text):
    """Create one source entry from a verified document slice."""
    doc=_documents([document])[document["document_id"]]
    _verify_document(doc,text)
    part=qual._span(start,end,text)
    qual.string(part)
    row={"source_id":source_id,"source_version":source_version,"status":status,
         "document_id":doc["document_id"],"start":start,"end":end,"text_sha256":_sha(part),
         "effective_on":effective_on,"expires_on":expires_on,
         "extraction_basis_sha256":extraction_basis_sha256}
    _entries([row],{doc["document_id"]:doc})
    return row


def _verify_document(doc,text):
    qual.string(text,MAX_DOCUMENT_TEXT)
    qual.require(len(text)==doc["codepoint_count"] and _sha(text)==doc["text_sha256"],
                 "retained source document differs from frozen bytes")


def _text_inventory(rows,docs):
    texts=_index(rows,("document_id","text"),"document_id",MAX_DOCUMENTS)
    qual.require(set(texts)==set(docs),"retained documents differ from catalog roster")
    total=0
    for ident,row in texts.items():
        _verify_document(docs[ident],row["text"])
        total+=len(row["text"])
    qual.require(total<=MAX_CORPUS_TEXT,"retained source text exceeds corpus limit")
    return {ident:row["text"] for ident,row in texts.items()}


def _binding(catalog_pin,source,doc):
    return qual.seal(BINDING,{
        "catalog_sha256":catalog_pin,"source_id":source["source_id"],
        "source_version":source["source_version"],"source_status":source["status"],
        "source_text_sha256":source["text_sha256"],"effective_on":source["effective_on"],
        "expires_on":source["expires_on"],"document_id":doc["document_id"],
        "document_version":doc["document_version"],"document_text_sha256":doc["text_sha256"],
        "retrieved_on":doc["retrieved_on"],"origin_kind":doc["origin_kind"],
        "origin_basis_sha256":doc["origin_basis_sha256"],
        "acquisition_basis_sha256":doc["acquisition_basis_sha256"],
        "extraction_basis_sha256":source["extraction_basis_sha256"],
        "start":source["start"],"end":source["end"],
        "publisher_authenticity_verified":False,
    })


def _verified_rows(catalog,pin,retained):
    p,docs,sources=_open(catalog,pin)
    texts=_text_inventory(retained,docs)
    rows={}
    for sid,source in sources.items():
        doc=docs[source["document_id"]]
        text=qual._span(source["start"],source["end"],texts[doc["document_id"]])
        qual.string(text)
        qual.require(_sha(text)==source["text_sha256"],"source extraction bytes changed")
        binding=_binding(pin,source,doc)
        rows[sid]={
            "source":{"source_id":sid,"version":source["source_version"],
                      "status":source["status"],"text":text},
            "metadata":{"source_id":sid,"source_version":source["source_version"],
                        "text_sha256":source["text_sha256"],"provenance_sha256":binding["sha256"],
                        "effective_on":source["effective_on"],"expires_on":source["expires_on"],
                        "retrieved_on":doc["retrieved_on"]},
            "binding":binding,
        }
    return p,rows


def extract(catalog,pin,retained,source_ids):
    """Generate exact canonical atomic source and metadata rows for a subset.

    Missing references are represented in claim citation rosters; do not
    create a fake source row for an unavailable citation.
    """
    _,rows=_verified_rows(catalog,pin,retained)
    ids=[qual.token(x) for x in qual.array(source_ids,qual.MAX_SOURCES)]
    qual.require(len(set(ids))==len(ids) and set(ids)<=set(rows),
                 "unknown or duplicate catalog source")
    return {"sources":[rows[sid]["source"] for sid in ids],
            "source_metadata":[rows[sid]["metadata"] for sid in ids],
            "bindings":[rows[sid]["binding"] for sid in ids]}


def match(plan,plan_pin,catalog,catalog_pin,retained,expected_source_policy):
    """Replay source extraction for every source embedded in a frozen plan.

    An omitted catalog source does not become evidence of absent clinical
    information. If a cited source is present in the catalog but omitted
    from the plan, that inconsistency is reported rather than silently fixed.
    """
    p=qual._plan(plan,plan_pin)
    c,rows=_verified_rows(catalog,catalog_pin,retained)
    qual.require(c["source_policy_sha256"]==qual.digest(expected_source_policy),
                 "source policy differs from expected commitment")
    qual.require(c["as_of"]==p["scope"]["as_of"],"catalog cutoff differs from plan")
    plan_sources={row["source_id"]:row for row in p["pack"]["sources"]}
    plan_meta={row["source_id"]:row for row in p["source_metadata"]}
    for sid,row in plan_sources.items():
        qual.require(sid in rows,"plan source not registered in frozen catalog")
        expected=rows[sid]
        qual.require(qual.canonical(row)==qual.canonical(expected["source"]) and
                     qual.canonical(plan_meta[sid])==qual.canonical(expected["metadata"]),
                     "plan source or provenance differs from exact extraction")
    citations={sid for claim in p["pack"]["claims"] for sid in claim["cited_source_ids"]}
    omitted=sorted((citations & set(rows))-set(plan_sources))
    absent=sorted(citations-set(rows))
    states=Counter(state for _,_,_,_,state in qual._pairs(p))
    return qual.seal(MATCH,{
        "plan_sha256":plan_pin,"catalog_sha256":catalog_pin,
        "source_policy_sha256":expected_source_policy,
        "catalog_document_count":len(c["documents"]),"catalog_source_count":len(rows),
        "embedded_source_count":len(plan_sources),
        "embedded_source_binding_sha256s":sorted(rows[sid]["binding"]["sha256"] for sid in plan_sources),
        "cited_source_ids_absent_from_catalog":absent,
        "cited_source_ids_omitted_from_plan":omitted,
        "pair_declared_state_counts":dict(sorted(states.items())),
        "all_embedded_source_bytes_replayed":True,
        "all_cited_sources_present_in_plan":not omitted and not absent,
        "catalog_completeness_verified":False,"publisher_authenticity_verified":False,
        "source_policy_execution_verified":False,"clinical_validation":False,
        "decision_grade":False,"deployment_authorized":False,
        "limitations":[
            "Exact source extraction does not establish publisher authenticity or medical truth.",
            "The catalog is a declared inventory, not proof of complete retrieval.",
            "Source policy commitment is not proof that an application executed that policy.",
        ],
    })


def verify(plan,plan_pin,catalog,catalog_pin,retained,expected_source_policy,receipt,receipt_pin):
    qual.open_envelope(receipt,MATCH,receipt_pin)
    rebuilt=match(plan,plan_pin,catalog,catalog_pin,retained,expected_source_policy)
    qual.require(qual.canonical(rebuilt)==qual.canonical(receipt),"source catalog match does not replay")
    return rebuilt
