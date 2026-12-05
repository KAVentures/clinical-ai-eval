"""Fixed RAG native ledger contracts."""
from . import institution_native_storage as native

TABLES={
    "institution_rag_studies":("id","plan_id","payload","actor","audit_seq"),
    "institution_rag_reports":("study","digest","payload","actor","audit_seq"),
    "rag_grounding_studies":("id","payload","digest","actor","audit_seq"),
    "rag_grounding_traces":("study","item","payload","digest","actor","audit_seq"),
    "rag_grounding_reviews":("study","item","payload","digest","actor","audit_seq"),
    "rag_grounding_seals":("study","digest","actor","audit_seq"),
    "rag_grounding_collection_receipts":("study","item","payload","digest","actor","audit_seq"),
    "rag_paired_analysis_plans":("study","payload","digest","actor","audit_seq"),
}

_LEDGER=native.Ledger(TABLES,"RAG")
audit=native.unified_audit
insert=_LEDGER.insert
payload=_LEDGER.payload
inventory=_LEDGER.inventory

def rows(conn,table,value,maximum):
    return _LEDGER.rows(conn,table,maximum,value=value)
