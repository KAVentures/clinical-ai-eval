"""Canonical serialization compatibility and resource-budget regression tests."""
import copy
import hashlib
import itertools
import json

import pytest

from caeval import citation_applicability as qual
from tests_unit.test_citation_applicability import spec,plan,d,rows_for


@pytest.mark.parametrize("value",[
    None,True,False,0,1,-1,1.25,-0.0,1e-20,
    "", "åÄ😀\r\n\t\x00",{"z":"last","a":"first"},
    {"nested":[{"b":2,"a":1},None,True,("tuple","preserved")]},
    [[],{},[1,2,3],{"unicode":"你好"}],
    {"\u00e5":"é","a":"e\u0301"},
])
def test_existing_canonical_encoding_remains_byte_identical(value):
    expected=json.dumps(value,ensure_ascii=True,sort_keys=True,
                        separators=(",",":"),allow_nan=False).encode("ascii")
    assert qual.canonical(value)==expected
    schema="synthetic-schema/1"
    assert qual.hash_value(schema,value)==hashlib.sha256(
        schema.encode("ascii")+b"\x00"+expected).hexdigest()


def test_exhaustive_nested_small_json_byte_compatibility():
    atoms=[None,True,False,0,-1,1.5,"","å","😀","\n"]
    for a,b,c in itertools.product(atoms,repeat=3):
        value={"z":[a,{"x":b}],"a":(c,a)}
        expected=json.dumps(value,ensure_ascii=True,sort_keys=True,
                            separators=(",",":"),allow_nan=False).encode("ascii")
        assert qual.canonical(value)==expected


@pytest.mark.parametrize("value",[float("nan"),float("inf"),float("-inf"),{1:"a","x":"b"},object()])
def test_malformed_canonical_values_fail_closed(value):
    with pytest.raises(qual.QualificationError):
        qual.canonical(value)


def test_cyclic_payload_refused():
    value=[]
    value.append(value)
    with pytest.raises(qual.QualificationError):
        qual.canonical(value)
    with pytest.raises(qual.QualificationError):
        qual.seal("synthetic-schema/1",value)


def test_exact_ascii_byte_budget(monkeypatch):
    value={"x":"😀å\n"}
    expected=json.dumps(value,ensure_ascii=True,sort_keys=True,
                        separators=(",",":"),allow_nan=False).encode("ascii")
    monkeypatch.setattr(qual,"MAX_JSON",len(expected))
    assert qual.canonical(value)==expected
    monkeypatch.setattr(qual,"MAX_JSON",len(expected)-1)
    with pytest.raises(qual.QualificationError,match="exceeds limit"):
        qual.canonical(value)


def test_repeated_source_packet_cannot_overrun_json_budget(monkeypatch):
    s=spec()
    source={"source_id":"shared","version":"1","status":"current","text":"Evidence. "*1000}
    s["pack"]["sources"]=[source]
    meta=copy.deepcopy(s["source_metadata"][0])
    meta.update(source_id="shared",source_version="1",text_sha256=d(source["text"]))
    s["source_metadata"]=[meta]
    parts=["Synthetic claim "+str(i)+". " for i in range(20)]
    s["response"]="".join(parts)
    s["segments"]=[]
    s["pack"]["claims"]=[]
    start=0
    for i,part in enumerate(parts):
        ident="claim-"+str(i)
        end=start+len(part)
        s["segments"].append({"segment_id":"seg-"+str(i),"start":start,"end":end,
                              "claims":[{"claim_id":ident,"start":start,"end":end-1}]})
        s["pack"]["claims"].append({"claim_id":ident,"text":part[:-1],"cited_source_ids":["shared"]})
        start=end
    p=qual.freeze(s)
    normal=qual.packet(p,p["sha256"],"s-one")
    plan_size=len(qual.canonical(p["payload"]))
    packet_size=len(qual.canonical(normal["payload"]))
    assert packet_size>plan_size*2
    monkeypatch.setattr(qual,"MAX_JSON",plan_size*2)
    assert qual.packet(p,p["sha256"],"c-one")["payload"]["role"]=="coverage"
    with pytest.raises(qual.QualificationError,match="exceeds limit"):
        qual.packet(p,p["sha256"],"s-one")


@pytest.mark.parametrize("value",[[],{},None,True,1])
def test_malformed_source_status_has_uniform_error(value):
    s=spec()
    s["pack"]["sources"][0]["status"]=value
    with pytest.raises(qual.QualificationError):
        qual.freeze(s)


@pytest.mark.parametrize("value",[[],{},None,True,1])
@pytest.mark.parametrize("role,field",[("coverage","verdict"),("source","semantic"),("source","axis")])
def test_malformed_review_labels_have_uniform_error(value,role,field):
    p=plan()
    reviewer="c-one" if role=="coverage" else "s-one"
    packet,rows=rows_for(p,reviewer)
    if field=="axis":
        rows[0]["axes"]["timing"]["verdict"]=value
    else:
        rows[0][field]=value
    with pytest.raises(qual.QualificationError):
        qual.submit(p,p["sha256"],reviewer,packet["sha256"],rows)
