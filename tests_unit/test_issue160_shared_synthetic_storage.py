"""Independent SQLite storage cases across all native synthetic modalities."""
from contextlib import closing
import sqlite3

import pytest

from caeval import buyer_plan
from caeval import institution_access as access
from caeval import institution_synthetic_storage as storage


@pytest.fixture(params=list(storage.CONTRACTS))
def ledger(request):
    kind=request.param
    table,event,schema=storage.CONTRACTS[kind]
    with closing(sqlite3.connect(":memory:")) as conn:
        conn.row_factory=sqlite3.Row
        conn.execute("CREATE TABLE "+table+"(id TEXT PRIMARY KEY,plan_id TEXT NOT NULL,"
                     "payload TEXT NOT NULL,audit_seq INTEGER NOT NULL UNIQUE)")
        conn.execute("CREATE TABLE audit(seq INTEGER PRIMARY KEY,actor TEXT,action TEXT,"
                     "object_id TEXT,outcome TEXT)")
        plan_id="a"*64
        material={"schema":schema,"plan_id":plan_id,"vendor_id":"synthetic-vendor",
                  "submitted_by":"operator","package":{"plan":{"target":{"name":"Fixture","version":"1"}}},
                  "decision_grade":False}
        payload=buyer_plan._canonical(material)
        ident=buyer_plan._digest(material)
        conn.execute("INSERT INTO "+table+" VALUES(?,?,?,?)",(ident,plan_id,payload.decode("utf-8"),1))
        conn.execute("INSERT INTO audit VALUES(?,?,?,?,?)",(1,"operator",event,ident,"ok"))
        conn.commit()
        yield conn,kind,table,event,ident,payload,material


def test_exact_projection_and_inventory(ledger):
    conn,kind,table,event,ident,payload,material=ledger
    assert storage.check_inventory(conn,kind,1)==[]
    expected={"id":ident,"plan_id":material["plan_id"],"payload":payload,"audit_seq":1}
    assert storage.row(conn,kind,ident,len(payload))==expected
    assert list(storage.rows(conn,kind,len(payload),1))==[expected]
    assert list(storage.rows(conn,kind,len(payload),1,audit_order=True))==[expected]
    assert storage.row(conn,kind,"f"*64,len(payload)) is None
    assert storage.row(conn,kind,ident,len(payload)-1)["payload"] is None


@pytest.mark.parametrize("expression,expected",[
    ("X'FF'",None),("CAST(X'FF' AS TEXT)",b"\xff"),
    ("CAST(zeroblob(10001) AS TEXT)",None),("''",None)])
def test_bad_storage_never_reaches_modality_verifier(ledger,expression,expected):
    conn,kind,table,event,ident,payload,material=ledger
    conn.execute("UPDATE "+table+" SET payload="+expression)
    row=storage.row(conn,kind,ident,10000)
    assert row["payload"]==expected
    with pytest.raises(access.AccessDenied,match="synthetic report integrity"):
        storage.read(None,conn,kind,row,10000,
                     lambda _: pytest.fail("invalid storage reached modality verifier"))


def test_ambiguous_json_does_not_replay(ledger):
    conn,kind,table,event,ident,payload,material=ledger
    duplicate=payload.replace(b'"decision_grade":false',
                              b'"decision_grade":false,"decision_grade":false')
    assert duplicate!=payload
    conn.execute("UPDATE "+table+" SET payload=?",(duplicate.decode("utf-8"),))
    with pytest.raises(access.AccessDenied,match="synthetic report integrity"):
        storage.read(None,conn,kind,storage.row(conn,kind,ident,10000),10000,
                     lambda _: pytest.fail("ambiguous JSON reached modality verifier"))


def test_exact_original_text_and_bounded_bytes_have_same_read_result(ledger,monkeypatch):
    conn,kind,table,event,ident,payload,material=ledger
    target=material["package"]["plan"]["target"]
    plan={"vendor_id":"synthetic-vendor","plan":{"target":target}}
    monkeypatch.setattr(storage.buyer_plan,"load",lambda *a,**k:plan)
    monkeypatch.setattr(storage.bridge,"_buyer_plan",lambda *a,**k:plan)
    calls=[]

    def verify(package):
        calls.append(package)
        assert package==material["package"]

    old=conn.execute("SELECT * FROM "+table).fetchone()
    bounded=storage.row(conn,kind,ident,10000)
    expected={**material,"id":ident,"scope_current":True}
    assert storage.read(None,conn,kind,old,10000,verify)==expected
    assert storage.read(None,conn,kind,bounded,10000,verify)==expected
    assert calls==[material["package"]]*2


@pytest.mark.parametrize("fault",["duplicate","missing","wrong_seq","malformed_identity","extra_live"])
def test_inventory_refuses_inconsistent_audit_or_live_roster(ledger,fault):
    conn,kind,table,event,ident,payload,material=ledger
    if fault=="duplicate":
        conn.execute("INSERT INTO audit VALUES(?,?,?,?,?)",(2,"operator",event,ident,"ok"))
    elif fault=="missing":
        conn.execute("DELETE FROM audit")
    elif fault=="wrong_seq":
        conn.execute("UPDATE "+table+" SET audit_seq=9")
    elif fault=="malformed_identity":
        conn.execute("UPDATE "+table+" SET id=CAST(X'FF' AS TEXT)")
    else:
        conn.execute("INSERT INTO "+table+" VALUES(?,?,?,?)",
                     ("d"*64,material["plan_id"],payload.decode("utf-8"),2))
    with pytest.raises(access.AccessDenied):
        storage.check_inventory(conn,kind,1)


def test_other_modality_cannot_supply_deletion_authority(ledger):
    conn,kind,table,event,ident,payload,material=ledger
    if kind=="fhir":
        gone="d"*64
        conn.execute("INSERT INTO audit VALUES(?,?,?,?,?)",(2,"operator",event,gone,"ok"))
        assert storage.check_inventory(conn,kind,1,deleted_reader=lambda c:[{"id":gone}])==[{"id":gone}]
        with pytest.raises(access.AccessDenied):
            storage.check_inventory(conn,kind,1,deleted_reader=lambda c:[{"id":gone}]*2)
    else:
        with pytest.raises(access.AccessDenied,match="not supported"):
            storage.check_inventory(conn,kind,1,deleted_reader=lambda c:pytest.fail("unexpected callback"))


def test_storage_selector_cannot_inject_sql(ledger):
    conn,kind,table,event,ident,payload,material=ledger
    for value in (None,[],table,kind+";DROP TABLE audit","unknown"):
        with pytest.raises(access.AccessDenied):
            storage.row(conn,value,ident,10000)
    assert conn.execute("SELECT count(*) FROM audit").fetchone()[0]==1
