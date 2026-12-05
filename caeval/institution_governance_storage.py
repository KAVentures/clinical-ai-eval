"""Fixed governance native ledger contracts."""
from . import institution_native_storage as native

TABLES={
    "matched_version_regressions":("id","kind","baseline","successor","payload","actor","audit_seq"),
    "hospital_referral_policies":("id","programme","vendor","payload","digest","actor","audit_seq"),
    "hospital_referral_snapshots":("policy","payload","digest","actor","audit_seq"),
    "hospital_referral_ratings":("policy","gate","payload","digest","actor","audit_seq"),
    "hospital_referral_decisions":("policy","payload","digest","actor","audit_seq"),
}

_LEDGER=native.Ledger(TABLES,"governance")
audit=native.unified_audit
insert=_LEDGER.insert
payload=_LEDGER.payload
inventory=_LEDGER.inventory
rows=_LEDGER.rows
single=_LEDGER.single
