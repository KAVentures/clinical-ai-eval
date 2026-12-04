"""One-shot private local federation coordinator journal.

Reuses the original shadow journal's private-file and transactional
SQLite boundary. Receipts contain aggregate metadata, never case rows.
Site keys are verified in memory and never persisted. The coordinator
does not release interim numeric reports; finalization commits a single
aggregate and terminal independent head. This cannot prevent another
copy of the database, a privileged administrator, or an external
recipient from disclosing or differencing data. The approved directory,
external checkpoint custody, key governance and recipient controls remain
essential. No new clinical or operational authority is established.
"""
from pathlib import Path
import json

from . import oversight_audit as audit
from . import oversight_shadow_federation as federation
from . import oversight_shadow_store as private
from . import oversight_replay_io as io

SCHEMA_VERSION=1
EVENT="protected-shadow-federation-coordinator-event/1"
CHECKPOINT="protected-shadow-federation-coordinator-checkpoint/1"
EXPORT="protected-shadow-federation-coordinator-export/1"
GENESIS_DOMAIN="protected-shadow-federation-coordinator-genesis/1"
TABLES={"federation_meta","federation_events"}
MAX_EVENT_BYTES=federation.MAX_BYTES
MAX_JOURNAL_BYTES=4*federation.MAX_BYTES
MAX_EVENTS=federation.MAX_SITES+1


def genesis(expected_plan):
    return audit._hash(GENESIS_DOMAIN,{"plan_sha256":audit._digest(expected_plan)})


def _decode(raw):
    audit._require(isinstance(raw,str) and len(raw)<=MAX_EVENT_BYTES,
                   "invalid stored federation event")
    def pairs(items):
        result={}
        for k,v in items:
            audit._require(k not in result,"duplicate stored federation field")
            result[k]=v
        return result
    def constant(_):
        raise audit.AuditError("nonfinite stored federation value")
    try:
        value=json.loads(raw,object_pairs_hook=pairs,parse_constant=constant)
    except (ValueError,RecursionError) as exc:
        raise audit.AuditError("invalid stored federation event encoding") from exc
    audit._require(audit._canonical(value).decode("ascii")==raw,
                   "stored federation event is noncanonical")
    return value


def _encode(value):
    raw=audit._canonical(value).decode("ascii")
    audit._require(len(raw)<=MAX_EVENT_BYTES,"federation event exceeds byte limit")
    return raw


def _event(index,previous,plan,kind,data):
    audit._require(kind in ("admit","finalize"),"unknown federation journal event")
    return audit._seal(EVENT,{
        "sequence":audit._integer(index,1,MAX_EVENTS),
        "previous_sha256":audit._digest(previous),"plan_sha256":audit._digest(plan),
        "kind":kind,"data":data})


class _State:
    def __init__(self,plan,expected):
        self.plan=plan
        self.p=federation.verify_plan(plan,expected)
        self.expected=expected
        self.sites=federation._sites(self.p)
        self.head=genesis(expected)
        self.receipts={}
        self.pins={}
        self.final=None
        self.count=0

    def _apply_admit(self,data):
        audit._fields(data,("site","receipt","receipt_sha256"),
                      "invalid federation admission")
        site=audit._token(data["site"])
        audit._require(site in self.sites and site not in self.receipts,
                       "unknown or already admitted federation site")
        # No keys are stored in the journal. During admission the full
        # shared-key MAC is verified. During subsequent structural replay
        # use the independently pinned event head and validate everything
        # except the secret-dependent MAC. Finalization and full export
        # require all keys and recompute original receipt verification.
        outer=audit._open(data["receipt"],federation.RECEIPT,data["receipt_sha256"])
        federation.validate_receipt_body(self.p,self.expected,site,outer)
        self.receipts[site]=data["receipt"]
        self.pins[site]=data["receipt_sha256"]

    def _apply_final(self,data):
        audit._fields(data,("independent_pins","report","report_sha256"),
                      "invalid federation finalization")
        pins=data["independent_pins"]
        audit._fields(pins,self.sites,"complete final federation pin inventory required")
        audit._require(pins=={s:self.pins.get(s) for s in self.sites},
                       "final pin inventory differs from admitted receipts")
        audit._open(data["report"],federation.REPORT,data["report_sha256"])
        # Exact projection can be rebuilt without shared secrets from
        # previously structurally verified envelopes. This checks stored
        # integrity, not historical site authentication. Reauthentication
        # is performed on full export.
        rebuilt=federation._project_verified(self.p,self.expected,
                        {s:self.receipts[s]["payload"]["body"] for s in self.receipts},
                        pins)
        audit._require(audit._canonical(rebuilt)==audit._canonical(data["report"]),
                       "stored federation final report differs from admissions")
        self.final=data

    def apply(self,event):
        audit._require(self.final is None,"federation journal already finalized")
        p=audit._open(event,EVENT,event["sha256"])
        audit._fields(p,("sequence","previous_sha256","plan_sha256","kind","data"),
                      "invalid federation event")
        rebuilt=_event(self.count+1,self.head,self.expected,p["kind"],p["data"])
        audit._require(audit._canonical(rebuilt)==audit._canonical(event),
                       "federation event chain mismatch")
        if p["kind"]=="admit":
            self._apply_admit(p["data"])
        else:
            self._apply_final(p["data"])
        self.count+=1
        self.head=event["sha256"]

    def checkpoint(self):
        return audit._seal(CHECKPOINT,{
            "plan_sha256":self.expected,"head_sha256":self.head,"event_count":self.count,
            "phase":"finalized" if self.final else "collecting",
            "site_count":len(self.sites),"admitted_site_count":len(self.receipts),
            "admitted_site_receipt_pins":{s:self.pins.get(s) for s in sorted(self.sites)},
            "final_report_sha256":self.final["report_sha256"] if self.final else None,
            "numeric_site_results_included":False,"site_keys_stored":False,
            "external_checkpoint_updated":False,"clinical_validation":False,
            "decision_grade":False,"deployment_authorized":False})


def _schema(conn):
    actual=set(conn.execute("SELECT type,name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"))
    audit._require(actual=={("table",x) for x in TABLES},"unexpected federation journal schema")
    for table,expected in {
        "federation_meta":("singleton","schema_version","plan_sha256","head_sha256",
                           "event_count","total_bytes"),
        "federation_events":("sequence","event_sha256","payload"),
    }.items():
        audit._require(tuple(row[1] for row in conn.execute("PRAGMA table_info("+table+")"))==expected,
                       "unexpected federation journal columns")


def _create(conn):
    conn.execute("CREATE TABLE federation_meta(singleton INTEGER PRIMARY KEY CHECK(singleton=1), "
        "schema_version INTEGER NOT NULL, plan_sha256 TEXT NOT NULL, head_sha256 TEXT NOT NULL, "
        "event_count INTEGER NOT NULL CHECK(event_count>=0), total_bytes INTEGER NOT NULL CHECK(total_bytes>=0))")
    conn.execute("CREATE TABLE federation_events(sequence INTEGER PRIMARY KEY CHECK(sequence>0), "
        "event_sha256 TEXT NOT NULL UNIQUE, payload TEXT NOT NULL)")


def initialize(path,plan,expected_plan):
    """Exclusive private journal creation; no implicit adoption or overwrite."""
    return _initialize_state(path,_State(plan,expected_plan))


def _initialize_state(path,state):
    p=private._path(path,create=True)
    try:
        with private._connect(p,write=True) as conn:
            _create(conn)
            conn.execute("INSERT INTO federation_meta VALUES(1,?,?,?,?,?)",
                         (SCHEMA_VERSION,state.expected,state.head,0,0))
    except BaseException:
        p.unlink(missing_ok=True)
        raise
    return state.checkpoint()


def _load(conn,plan,expected_plan,expected_head):
    return _load_state(conn,_State(plan,expected_plan),expected_head)


def _load_state(conn,state,expected_head):
    head=audit._digest(expected_head)
    _schema(conn)
    rows=conn.execute("SELECT * FROM federation_meta LIMIT 2").fetchall()
    audit._require(len(rows)==1,"missing federation journal metadata")
    singleton,version,pin,stored_head,count,total=rows[0]
    audit._require(singleton==1 and version==SCHEMA_VERSION and pin==state.expected and stored_head==head,
                   "federation journal plan or independent head mismatch")
    audit._integer(count,0,MAX_EVENTS)
    audit._integer(total,0,MAX_JOURNAL_BYTES)
    used=0
    events=[]
    for seq,digest,raw in conn.execute(
            "SELECT sequence,event_sha256,payload FROM federation_events ORDER BY sequence LIMIT ?",
            (MAX_EVENTS+1,)):
        audit._require(seq==len(events)+1 and seq<=MAX_EVENTS,"invalid federation sequence")
        used+=len(raw) if isinstance(raw,str) else MAX_JOURNAL_BYTES+1
        audit._require(used<=total,"federation journal byte inventory mismatch")
        env=_decode(raw)
        audit._open(env,EVENT,digest)
        state.apply(env)
        events.append(env)
    audit._require(state.head==head and len(events)==count and used==total,
                   "federation journal differs from independent checkpoint")
    return state,events,used


def _append(conn,state,used,kind,data):
    old=state.head
    env=_event(state.count+1,old,state.expected,kind,data)
    raw=_encode(env)
    audit._require(used+len(raw)<=MAX_JOURNAL_BYTES,"federation journal capacity exceeded")
    state.apply(env)
    conn.execute("INSERT INTO federation_events VALUES(?,?,?)",
                 (state.count,env["sha256"],raw))
    changed=conn.execute("UPDATE federation_meta SET head_sha256=?,event_count=?,total_bytes=? "
                         "WHERE singleton=1 AND head_sha256=? AND event_count=?",
                         (state.head,state.count,used+len(raw),old,state.count-1))
    audit._require(changed.rowcount==1,"federation journal head update conflict")
    return state.checkpoint()


def admit(path,plan,expected_plan,expected_head,site,receipt,expected_receipt,key_hex,*,confirmed=False):
    """Authenticate and commit one site receipt, never replace a receipt."""
    audit._require(confirmed is True,"explicit federation receipt admission required")
    with private._connect(path,write=True) as conn:
        state,_,used=_load(conn,plan,expected_plan,expected_head)
        audit._require(state.final is None,"federation journal already finalized")
        audit._require(audit._token(site) in state.sites and site not in state.receipts,
                       "unknown or already admitted federation site")
        federation._verify_receipt(state.p,expected_plan,site,receipt,expected_receipt,key_hex)
        return _append(conn,state,used,"admit",{
            "site":site,"receipt":receipt,"receipt_sha256":expected_receipt})


def status(path,plan,expected_plan,expected_head):
    """Return no interim numeric counts or original receipt material."""
    with private._connect(path) as conn:
        state,_,_=_load(conn,plan,expected_plan,expected_head)
        return state.checkpoint()


def finalize(path,plan,expected_plan,expected_head,independent_pins,keys,*,confirmed=False):
    """Freeze once with a complete externally retained received/missing roster.

    Explicit null is necessary for every site not admitted. No admission
    after finalization is allowed; a later independently approved protocol
    must govern any new release. Site keys and the external checkpoint
    must not be derived from the untrusted database being checked.
    """
    audit._require(confirmed is True,"explicit terminal federation release required")
    with private._connect(path,write=True) as conn:
        state,_,used=_load(conn,plan,expected_plan,expected_head)
        audit._require(state.final is None,"federation journal already finalized")
        result=federation.aggregate(plan,expected_plan,state.receipts,independent_pins,keys)
        checkpoint=_append(conn,state,used,"finalize",{
            "independent_pins":independent_pins,"report":result,"report_sha256":result["sha256"]})
        return audit._seal(EXPORT,{"checkpoint":checkpoint,"report":result,
            "site_keys_stored":False,"publication_safe":False,"clinical_validation":False,
            "decision_grade":False,"deployment_authorized":False})


def export(path,plan,expected_plan,expected_head,independent_pins,keys):
    """Reauthenticate exact final data only; never export a collecting report."""
    with private._connect(path) as conn:
        state,_,_=_load(conn,plan,expected_plan,expected_head)
        audit._require(state.final is not None,"federation journal not finalized")
        audit._require(independent_pins==state.final["independent_pins"],
                       "independent pin roster differs from finalization")
        result=federation.aggregate(plan,expected_plan,state.receipts,independent_pins,keys)
        audit._require(audit._canonical(result)==audit._canonical(state.final["report"]),
                       "final report does not reauthenticate")
        return audit._seal(EXPORT,{"checkpoint":state.checkpoint(),"report":result,
            "site_keys_stored":False,"publication_safe":False,"clinical_validation":False,
            "decision_grade":False,"deployment_authorized":False})


def backup(path,plan,expected_plan,expected_head,independent_pins,keys):
    """Restricted portable recovery package after terminal finalization.

    This contains admitted aggregate receipts (not episode material),
    a full coordinator history and the final report. It must not be
    distributed as the committee-facing report. Keys are not included.
    """
    with private._connect(path) as conn:
        state,events,_=_load(conn,plan,expected_plan,expected_head)
        audit._require(state.final is not None,"only finalized federation can be backed up")
        audit._require(independent_pins==state.final["independent_pins"],
                       "independent pin roster differs from finalization")
        expected=federation.aggregate(plan,expected_plan,state.receipts,independent_pins,keys)
        audit._require(audit._canonical(expected)==audit._canonical(state.final["report"]),
                       "federation backup failed reauthentication")
        return audit._seal("protected-shadow-federation-recovery/1",{
            "plan_sha256":expected_plan,"checkpoint":state.checkpoint(),"events":events,
            "site_keys_included":False,"publication_safe":False,
            "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})


def verify_backup(plan,expected_plan,expected_head,independent_pins,keys,package,expected_package):
    """Pure recovery verification under separately retained package and head pins."""
    audit._require(len(audit._canonical(package))<=MAX_JOURNAL_BYTES,
                   "federation recovery package exceeds byte limit")
    p=audit._open(package,"protected-shadow-federation-recovery/1",expected_package)
    audit._fields(p,("plan_sha256","checkpoint","events","site_keys_included",
                     "publication_safe","clinical_validation","decision_grade","deployment_authorized"),
                  "invalid federation recovery fields")
    state=_State(plan,expected_plan)
    audit._require(p["plan_sha256"]==expected_plan,"federation recovery plan mismatch")
    total=0
    for event in audit._array(p["events"],MAX_EVENTS,1):
        total+=len(_encode(event))
        audit._require(total<=MAX_JOURNAL_BYTES,"federation recovery events exceed byte limit")
        state.apply(event)
    audit._require(state.head==audit._digest(expected_head) and state.final is not None,
                   "federation recovery head or phase mismatch")
    audit._require(audit._canonical(state.checkpoint())==audit._canonical(p["checkpoint"]),
                   "federation recovery checkpoint does not reproduce")
    audit._require(independent_pins==state.final["independent_pins"],
                   "federation recovery receipt roster mismatch")
    result=federation.aggregate(plan,expected_plan,state.receipts,independent_pins,keys)
    audit._require(audit._canonical(result)==audit._canonical(state.final["report"]),
                   "federation recovery final report differs")
    for k in ("site_keys_included","publication_safe","clinical_validation","decision_grade","deployment_authorized"):
        audit._require(p[k] is False,"federation recovery contains unsupported claim")
    return state


def restore_new(path,plan,expected_plan,expected_head,independent_pins,keys,package,expected_package):
    """Restore a verified terminal journal to a NEW approved private path."""
    state=verify_backup(plan,expected_plan,expected_head,independent_pins,keys,package,expected_package)
    _restore_state(path,state,package["payload"]["events"],lambda: _State(plan,expected_plan))
    return export(path,plan,expected_plan,expected_head,independent_pins,keys)


def _restore_state(path,state,events,new_state):
    p=private._path(path,create=True)
    try:
        with private._connect(p,write=True) as conn:
            _create(conn)
            rows=[(i,event["sha256"],_encode(event)) for i,event in
                  enumerate(events,1)]
            conn.execute("INSERT INTO federation_meta VALUES(1,?,?,?,?,?)",
                         (SCHEMA_VERSION,state.expected,state.head,state.count,sum(len(r[2]) for r in rows)))
            conn.executemany("INSERT INTO federation_events VALUES(?,?,?)",rows)
            _load_state(conn,new_state(),state.head)
    except BaseException:
        p.unlink(missing_ok=True)
        raise


def publish_site_once(directory,plan,expected_plan,site,snapshot,expected_snapshot,
                      locked,expected_protocol,package,expected_package,expected_head,key_hex,*,confirmed=False):
    """Exclusive publication to one deterministic filename per plan and site.

    Only an approved trusted private directory constitutes the local
    release boundary. This does not prevent independent copies or release
    by a privileged operator elsewhere. A failed post-publication receipt
    must be reconciled via the original digest and local verification,
    never by overwriting the existing output.
    """
    receipt=federation.prepare(plan,expected_plan,site,snapshot,expected_snapshot,
                locked,expected_protocol,package,expected_package,expected_head,key_hex,
                confirmed=confirmed)
    name=audit._hash("protected-shadow-federation-site-file/1",{
        "plan_sha256":expected_plan,"site":site})+".json"
    path=Path(directory)/name
    io.write(path,receipt)
    return audit._seal("protected-shadow-federation-site-publication/1",{
        "plan_sha256":expected_plan,"site":site,"receipt_sha256":receipt["sha256"],
        "receipt_filename":name,"external_checkpoint_updated":False,
        "public_release":False,"clinical_validation":False,"decision_grade":False,
        "deployment_authorized":False})
