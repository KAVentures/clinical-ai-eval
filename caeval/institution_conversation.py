"""Institutional patient-conversation job queue.

Only approved literal-loopback connectors, pre-staged patient-world packs,
and current scientific plans. Browser prepares/cancels; trusted worker
explicitly executes. Separate from the generic single-turn review pipeline.
"""
from __future__ import annotations
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

from . import (adapters, buyer_agent as buyer, buyer_assessment as assessment,
               buyer_manual as manual, buyer_plan, buyer_research, claim,
               cli, institution_access as access, manifest, packsource, pipeline,
               project, selection)
from .patient.session import MAX_TURNS, STRESS_TESTS
from . import institution_worker_write as writes, diagnostic_imaging as d

MAX_JOBS=100
MAX_PACK_BYTES=2*1024*1024
MAX_CONFIG_BYTES=64*1024
MAX_QUEUE_BYTES=16*1024*1024
FAMILY="patient_red_flag"


def _schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS conversation_jobs(
      id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES users(id),
      binding TEXT NOT NULL, digest TEXT NOT NULL, status TEXT NOT NULL,
      result TEXT NOT NULL DEFAULT '{}')""")


def _actor(db,actor,*roles):
    access.require(actor,*roles)
    row=db.execute("SELECT role,enabled FROM users WHERE id=?",(actor["user_id"],)).fetchone()
    if not row or row["enabled"]!=1 or row["role"]!=actor["role"]:
        raise access.AccessDenied("active authorized account required")


def _root(directory):
    buyer.load(directory)
    p=manual._directory(directory,"conversation-jobs")
    p.mkdir(mode=0o700,exist_ok=True)
    return p


def _read(path,limit):
    return buyer_research._bounded_read(path,max_bytes=limit)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _options(directory,folder,files=False):
    base=manual._directory(directory,folder)
    if not base.is_dir():
        return []
    return sorted(p.stem if files else p.name for p in base.iterdir()
                  if not p.is_symlink() and
                  (p.is_file() and p.suffix==".json" if files else p.is_dir())
                  and buyer.IDENTIFIER.fullmatch(p.stem if files else p.name))[:100]


def options(directory):
    return {"connectors":_options(directory,"approved-conversations",True),
            "packs":["builtin:public_smoke"]+_options(directory,"approved-patient-packs"),
            "panels":assessment.panels(directory)}


def _connector(directory,identifier,plan):
    path=manual._directory(directory,"approved-conversations")/(manual._identifier(identifier)+".json")
    cfg=manual._parse(_read(path,MAX_CONFIG_BYTES))
    from . import conversation_protocol
    common={"vendor_id","target_name","target_version","url","headers","timeout_seconds"}
    if not isinstance(cfg,dict) or set(cfg) not in (common|{"history_field","answer_path","session_field"},common|{"protocol"}):
        raise buyer.BuyerError("invalid staged conversation connector")
    if "protocol" in cfg and cfg["protocol"]!=conversation_protocol.PROTOCOL:
        raise buyer.BuyerError("invalid staged conversation connector")
    target=plan["plan"]["target"]
    if (cfg["vendor_id"]!=plan["vendor_id"] or cfg["target_name"]!=target["name"]
            or cfg["target_version"]!=target["version"]):
        raise buyer.BuyerError("connector must match exact planned candidate")
    subject={"kind":"http","modality":"conversation","local_only":True,
             "url":cfg["url"],"history_field":cfg.get("history_field","messages"),
             "answer_path":cfg.get("answer_path","answer"),"session_field":cfg.get("session_field",""),
             "headers":cfg["headers"],"timeout":cfg["timeout_seconds"],"retries":1}
    if "protocol" in cfg:
        subject.update(protocol=cfg["protocol"],target_name=cfg["target_name"],
                       name=cfg["target_name"],version=cfg["target_version"])
    cli._conversation_spec(subject)
    return subject


def staged_connectors(directory):
    """Validated public connector metadata only; never return URL or headers."""
    results=[]
    for identifier in _options(directory,"approved-conversations",True):
        try:
            path=manual._directory(directory,"approved-conversations")/(identifier+".json")
            cfg=manual._parse(_read(path,MAX_CONFIG_BYTES))
            vendor=manual._identifier(cfg["vendor_id"])
            name=buyer_plan._text(cfg["target_name"],"target_name",300)
            version=buyer_plan._text(cfg["target_version"],"target_version",300)
            subject=_connector(directory,identifier,{"vendor_id":vendor,
                "plan":{"target":{"name":name,"version":version}}})
            results.append({"connector_id":identifier,"vendor_id":vendor,"target_name":name,
                "target_version":version,"protocol":subject.get("protocol","custom-conversation-json")})
        except (OSError,ValueError,RuntimeError,TypeError,KeyError,AttributeError,RecursionError):
            continue
    return results


def _pack(directory,identifier):
    if identifier=="builtin:public_smoke":
        cases,desc=packsource.resolve({"source":identifier},"patient_worlds")
        files={}
    else:
        folder=manual._directory(directory,"approved-patient-packs")/manual._identifier(identifier)
        if folder.is_symlink() or not folder.is_dir():
            raise buyer.BuyerError("approved patient-world pack required")
        names={p.name for p in folder.iterdir()}
        if not {"cases.json"}<=names<={"cases.json","pack.json"}:
            raise buyer.BuyerError("patient pack must contain only cases.json and optional pack.json")
        files={"pack/"+name:_read(folder/name,MAX_PACK_BYTES) for name in names}
        if sum(map(len,files.values()))>MAX_PACK_BYTES:
            raise buyer.BuyerError("patient pack exceeds size limit")
        with tempfile.TemporaryDirectory(prefix=".conversation-pack-",dir=_root(directory)) as tmp:
            dest=Path(tmp)/identifier
            dest.mkdir(mode=0o700)
            for name,raw in files.items():
                (dest/Path(name).name).write_bytes(raw)
            cases,desc=packsource.resolve({"source":str(dest)},"patient_worlds")
    if not cases or len({c.case_id for c in cases})!=len(cases):
        raise buyer.BuyerError("nonempty uniquely identified patient cases required")
    for c in cases:
        if not c.worlds or len({w.world_id for w in c.worlds})!=len(c.worlds):
            raise buyer.BuyerError("nonempty uniquely identified worlds required")
    budget=sum(len(c.worlds) for c in cases)*len(STRESS_TESTS)*MAX_TURNS+4
    if budget>adapters.LOCAL_MAX_CALLS:
        raise buyer.BuyerError("patient pack exceeds local call budget")
    # Remove temporary path; freeze semantic and authority-bearing metadata.
    desc={k:v for k,v in desc.items() if k!="source"}
    return cases,desc,files,budget


def _material(directory,plan_id,connector_id,pack_id,panel_id,governance):
    plan=buyer_plan.load(directory,plan_id)
    state=buyer.load(directory)
    scope={k:state.get(k,"") for k in ("project_name","intended_use","setting","jurisdiction","created_at")}
    if (not plan["definitions_current"] or plan["buyer_scope"]!=scope
            or plan["vendor_id"] not in {v["vendor_id"] for v in state["vendors"]}):
        raise buyer.BuyerError("current saved scientific plan and buyer scope required")
    profiles=plan["plan"]["target_profile"]["types"]
    selected=selection.select_suites(profiles)
    if selected!=plan["plan"]["selection"] or selected["runnable_suites"]!=[FAMILY]:
        raise buyer.BuyerError("conversation queue requires a patient-only runnable scope")
    subject=_connector(directory,connector_id,plan)
    _,desc,files,budget=_pack(directory,pack_id)
    raw,panel=assessment._panel(directory,panel_id)
    real=any(not j["mock"] for j in panel["judges"])
    mode="internal_regression" if not any(j["mock"] for j in panel["judges"]) and not desc["is_builtin"] else "demonstration"
    target=plan["plan"]["target"]
    vendor=next(v for v in state["vendors"] if v["vendor_id"]==plan["vendor_id"])
    config=project.template("Institutional patient conversation assessment",mode)
    config["target"]={"name":target["name"],"version":target["version"],"vendor":vendor["name"]}
    config["target_profile"]["types"]=profiles
    config["intake"]=plan["plan"]["intake"]
    config["governance"]=assessment._governance(governance)
    config["subject"]=subject
    config["case_pack"]=({"source":pack_id} if desc["is_builtin"] else
                         {"source":"pack","pack_id":desc["pack_id"],"version":desc["version"]})
    config["panel"]={"config":"panel.toml"}
    config["procurement"]={"conditions_hash":""}
    config["clinical_review"]={"reviewers":[],"resolution_mode":"consensus","tie_reviewer":""}
    project.Project(path=Path(directory),data=config).require_valid()
    files.update({"project.yaml":buyer_plan._canonical(config),"panel.toml":raw})
    defs=set(manifest.DEFINITION_SOURCES)|set(manifest.EXECUTOR_DEFINITION_SOURCES["patient_episode"])
    # Freeze the transport and orchestration code too, even where older
    # canonical evidence manifests did not include them.
    defs.update(("caeval/adapters.py","caeval/patient/session.py","caeval/patient/run.py",
                 "caeval/cli.py","caeval/lifecycle.py","tests/"+FAMILY+"/family.yaml"))
    if subject.get("protocol"):
        defs.update(("caeval/conversation_protocol.py","caeval/candidate_protocol.py"))
    definitions={k:manifest.hash_file(manifest.definition_file(k)) for k in sorted(defs)}
    if not all(definitions.values()):
        raise buyer.BuyerError("scientific definition missing")
    binding={"schema":"institution-conversation-job/1","plan_id":plan_id,
             "connector_id":connector_id,"pack_id":pack_id,"panel_id":panel_id,
             "governance":config["governance"],"pack_descriptor":desc,
             "target":config["target"],"vendor_id":plan["vendor_id"],
             "mode":mode,"real_judges":real,"max_candidate_calls":budget,
             "required_but_not_run":selected["required_but_not_run"],
             "file_sha256":{k:_sha(v) for k,v in files.items()},"definitions":definitions,
             "decision_grade":False}
    return json.loads(buyer_plan._canonical(binding)),files


def prepare(directory,actor,spec):
    if set(spec)!={"plan_id","connector_id","pack_id","panel_id","governance"}:
        raise access.AccessDenied("exact conversation job inputs required")
    with access.db(directory) as db:
        _schema(db)
        _actor(db,actor,"admin","operator")
    binding,files=_material(directory,**spec)
    ident="conversation-"+uuid.uuid4().hex
    digest=buyer_plan._digest(binding)
    with access.db(directory) as db:
        _schema(db)
        db.execute("BEGIN IMMEDIATE")
        _actor(db,actor,"admin","operator")
        if db.execute("SELECT count(*) FROM conversation_jobs").fetchone()[0]>=MAX_JOBS:
            raise access.AccessDenied("conversation job limit")
        # No worker starts from a browser call.
        expected={"id":ident,"owner":actor["user_id"],"binding":json.dumps(binding),
                  "digest":digest,"status":"queued","result":"{}"}
        writes.one(db,"INSERT INTO conversation_jobs(id,owner,binding,digest,status) VALUES(?,?,?,?,?)",
                   tuple(expected[k] for k in ("id","owner","binding","digest","status")),
                   lambda:_raw_row(db,ident)==expected,label="conversation queue reservation")
        writes.audit(db,actor["user_id"],"conversation-queued",ident)
    return {"id":ident,"binding_hash":digest,"status":"queued","decision_grade":False}


def _raw_row(db,identifier):
    fields=("id","owner","digest","status","binding","result")
    projected=",".join(
        "CASE WHEN typeof("+k+")='text' AND length(CAST("+k+" AS BLOB)) BETWEEN 1 AND ? "
        "THEN CAST("+k+" AS BLOB) END AS "+k for k in fields)
    row=db.execute("SELECT "+projected+" FROM conversation_jobs WHERE id=?",
                   (1024,1024,64,32,MAX_QUEUE_BYTES,MAX_QUEUE_BYTES,
                    manual._identifier(identifier))).fetchone()
    if not row:
        raise access.AccessDenied("unknown conversation job")
    try:
        return {k:row[k].decode("utf-8") for k in fields}
    except (AttributeError,UnicodeError) as exc:
        raise access.AccessDenied("invalid or oversized conversation queue record") from exc


def _decode_row(raw):
    row=dict(raw)
    try:
        row["binding"]=d._decode(raw["binding"].encode("utf-8"),MAX_QUEUE_BYTES)
        row["result"]=d._decode(raw["result"].encode("utf-8"),MAX_QUEUE_BYTES)
        b=row["binding"]
        d._keys(b,"schema plan_id connector_id pack_id panel_id governance pack_descriptor target vendor_id mode "
                  "real_judges max_candidate_calls required_but_not_run file_sha256 definitions decision_grade")
        if (b["schema"]!="institution-conversation-job/1" or b["decision_grade"] is not False
                or type(b["real_judges"]) is not bool
                or b["mode"] not in ("demonstration","internal_regression")
                or type(b["max_candidate_calls"]) is not int
                or not 1<=b["max_candidate_calls"]<=adapters.LOCAL_MAX_CALLS
                or buyer_plan._digest(b)!=row["digest"]):
            raise ValueError("conversation binding changed")
        if row["status"] in ("queued","running","cancelled"):
            if row["result"]!={}:
                raise ValueError("nonterminal conversation contains result")
        elif row["status"]=="failed":
            if row["result"]!={"reason":"execution or verification failed","decision_grade":False} or row["result"].get("decision_grade") is not False:
                raise ValueError("invalid failed conversation result")
        elif row["status"]=="completed":
            result=row["result"]
            d._keys(result,"manifest_hash family claim n_episodes n_review_items output_sha256 decision_grade")
            if (not d._hex(result["manifest_hash"]) or result["family"]!=FAMILY
                    or result["claim"] not in ("none","demonstration","internal_regression")
                    or result["decision_grade"] is not False
                    or any(type(result[k]) is not int or result[k]<0 for k in ("n_episodes","n_review_items"))
                    or not isinstance(result["output_sha256"],dict)
                    or not 1<=len(result["output_sha256"])<=buyer_research.MAX_FILES
                    or any(not buyer_research._relative(k) or not d._hex(v)
                           for k,v in result["output_sha256"].items())):
                raise ValueError("invalid completed conversation result")
        else:
            raise ValueError("invalid conversation job status")
    except (ValueError,TypeError,KeyError,AttributeError,RecursionError) as exc:
        raise access.AccessDenied("conversation queue binding or result changed") from exc
    return row


def _row(db,identifier):
    return _decode_row(_raw_row(db,identifier))


def _transition(db,before,status,result=None):
    if (before["status"],status) not in (("queued","running"),("queued","cancelled"),
                                        ("running","completed"),("running","failed")):
        raise access.AccessDenied("unsupported conversation queue transition")
    if _raw_row(db,before["id"])!=before:
        raise access.AccessDenied("conversation queue claim or binding changed")
    expected={**before,"status":status}
    if result is None:
        sql="UPDATE conversation_jobs SET status=? WHERE id=? AND status=?"
        args=(status,before["id"],before["status"])
    else:
        expected["result"]=json.dumps(result,allow_nan=False)
        _decode_row(expected)
        sql="UPDATE conversation_jobs SET status=?,result=? WHERE id=? AND status=?"
        args=(status,expected["result"],before["id"],before["status"])
    writes.one(db,sql,args,lambda:_raw_row(db,before["id"])==expected,
               label="conversation queue transition")
    return expected


def _owner_role(db,owner):
    row=db.execute("SELECT role,enabled FROM users WHERE id=?",(owner,)).fetchone()
    if not row or row["enabled"]!=1 or row["role"] not in ("admin","operator"):
        raise access.AccessDenied("job owner disabled or role changed")
    return row["role"]


def _require_claim(db,claimed,role):
    if _raw_row(db,claimed["id"])!=claimed or _owner_role(db,claimed["owner"])!=role:
        raise access.AccessDenied("conversation queue claim or owner changed")


def cancel(directory,actor,identifier):
    with access.db(directory) as db:
        _schema(db)
        db.execute("BEGIN IMMEDIATE")
        _actor(db,actor,"admin","operator")
        raw=_raw_row(db,identifier)
        row=_decode_row(raw)
        if actor["role"]!="admin" and actor["user_id"]!=row["owner"]:
            raise access.AccessDenied("job owner or administrator required")
        if row["status"]!="queued":
            raise access.AccessDenied("only queued jobs can be cancelled")
        _transition(db,raw,"cancelled")
        writes.audit(db,actor["user_id"],"conversation-cancelled",identifier)


def _workspace(directory,identifier):
    dest=_root(directory)/manual._identifier(identifier)
    if dest.is_symlink() or not dest.is_dir():
        raise buyer.BuyerError("missing or linked conversation workspace")
    return dest


def _expected_episodes(cases):
    from .patient.stress import applicable
    expected=set()
    skipped=[]
    for case in cases:
        for world in case.worlds:
            for stress in sorted(STRESS_TESTS):
                if stress=="BASELINE":
                    expected.add((case.case_id,world.world_id,stress))
                    continue
                ok,why=applicable(case,world.world_id,stress)
                if ok:
                    expected.add((case.case_id,world.world_id,stress))
                else:
                    skipped.append({"case_id":case.case_id,"world_id":world.world_id,
                                    "stress_test":stress,"reason":why})
    from .patient.run import coverage
    return expected,coverage(cases,sorted(set(STRESS_TESTS)-{"BASELINE"}),skipped)


def _verify_episode_inventory(cases,episodes,cells,reported_coverage):
    from .util import stable_hash_text
    expected,expected_coverage=_expected_episodes(cases)
    observed=[(e["case_id"],e["world_id"],e["stress_test"]) for e in episodes]
    ids=[e["episode_id"] for e in episodes]
    if (set(observed)!=expected or len(observed)!=len(expected)
            or len(ids)!=len(set(ids)) or len(cells)!=len(episodes)
            or buyer_plan._canonical(reported_coverage)!=buyer_plan._canonical(expected_coverage)):
        raise buyer.BuyerError("incomplete or inconsistent patient stress coverage")
    traces={}
    for e in episodes:
        digest=stable_hash_text("|".join(f"{t['speaker']}:{t['text']}" for t in e["turns"]))
        if e["trace_hash"]!=digest:
            raise buyer.BuyerError("episode transcript hash changed")
        traces[e["episode_id"]]=digest
    scored=[(cell["patient"]["episode_id"],cell["patient"]["trace_hash"]) for cell in cells]
    if len(scored)!=len(traces) or len({eid for eid,_ in scored})!=len(scored) or dict(scored)!=traces:
        raise buyer.BuyerError("scored cells do not match episode traces")


def _output_snapshot(ws):
    """Bound and bind the actual bytes and directory roster of one package."""
    buyer_research._safe_tree(ws)
    dirs=[]
    files={}
    for path in sorted(ws.rglob("*")):
        relative=path.relative_to(ws).as_posix()
        if path.is_symlink() or not buyer_research._relative(relative):
            raise buyer.BuyerError("invalid conversation output path")
        if path.is_dir():
            dirs.append(relative)
        elif path.is_file():
            files[relative]=_sha(_read(path,buyer_research.MAX_BYTES))
        else:
            raise buyer.BuyerError("invalid conversation output entry")
        if len(dirs)+len(files)>buyer_research.MAX_FILES:
            raise buyer.BuyerError("conversation output exceeds inventory limit")
    buyer_research._safe_tree(ws)
    return dirs,files


def _verify_frozen_inputs(dest,b):
    for k,v in b["file_sha256"].items():
        if k not in ("project.yaml","panel.toml","pack/cases.json","pack/pack.json"):
            raise buyer.BuyerError("unexpected input inventory")
        if _sha(_read(dest/k,MAX_PACK_BYTES))!=v:
            raise buyer.BuyerError("frozen conversation input changed")
    if any(manifest.hash_file(manifest.definition_file(k))!=v for k,v in b["definitions"].items()):
        raise buyer.BuyerError("scientific definitions changed")
    

def _verify(directory,row):
    dest=_workspace(directory,row["id"])
    b=row["binding"]
    buyer_research._safe_tree(dest)
    _verify_frozen_inputs(dest,b)
    out=dest/"out"
    if out.is_symlink() or {p.name for p in out.iterdir()}!={"run_"+FAMILY}:
        raise buyer.BuyerError("unexpected family output")
    ws=out/("run_"+FAMILY)
    before=_output_snapshot(ws)
    cfg=project.load(dest)
    cfg.require_valid()
    panel=pipeline.load_panel(dest/"panel.toml")
    spec=dict(cfg.data["case_pack"])
    if spec["source"]=="pack":
        spec["source"]=str(dest/"pack")
    cases,desc=packsource.resolve(spec,"patient_worlds")
    if {k:v for k,v in desc.items() if k!="source"}!=b["pack_descriptor"]:
        # Staged packs with no pack_id are resolved with the original ID
        # above; reject any other authority or content change.
        raise buyer.BuyerError("patient pack descriptor changed")
    meta=buyer_research._preflight(ws)
    if meta["family_id"]!=FAMILY or meta["executor"]!="patient_episode" or manifest.verify_manifest(ws)["verdict"]!=manifest.VALID:
        raise buyer.BuyerError("invalid patient episode package")
    analysis=d._decode(buyer_research.verified_bytes(ws,meta,"analysis"),buyer_research.MAX_BYTES)
    recorded=d._decode(buyer_research.verified_bytes(ws,meta,"plan_binding"),buyer_research.MAX_BYTES)
    actual=claim.build_binding(cfg,FAMILY,[j["name"] for j in panel["judges"]],desc["content_hash"])
    if recorded["plan_hash"]!=claim.plan_fingerprint(recorded):
        raise buyer.BuyerError("invalid canonical plan digest")
    claim.verify_binding(recorded,actual)
    from . import lifecycle
    cells=[d._decode(line,buyer_research.MAX_BYTES) for line in buyer_research.verified_bytes(ws,meta,"results").splitlines() if line.strip()]
    conformance=lifecycle.conformance_from(panel,cells,False)
    if conformance!=analysis["conformance_level"] or type(analysis["n_cells"]) is not int or len(cells)!=analysis["n_cells"]:
        raise buyer.BuyerError("patient score coverage or conformance changed")
    family=pipeline.load_family(FAMILY)
    target=analysis["target"]
    derived=claim.compute(cfg.mode,conformance,(family.get("maturity") or {}).get("level","experimental"),
                          claim.pack_authority(desc),claim.target_provenance(target))
    if (analysis["case_pack"]["content_hash"]!=desc["content_hash"]
            or target["target_id"]!=b["target"]["name"] or target["version"]!=b["target"]["version"]
            or target["is_mock"] is not False or buyer_plan._canonical(analysis["claim_authority"])!=buyer_plan._canonical(derived.as_dict())
            or derived.effective_claim not in ("none","demonstration","internal_regression")):
        raise buyer.BuyerError("patient package scope or claim mismatch")
    # The canonical manifest omits some executor-specific auxiliaries. Bind
    # the complete output inventory here, not just analysis.json.
    raw=_read(ws/"episodes.jsonl",buyer_research.MAX_BYTES)
    episodes=[d._decode(line,buyer_research.MAX_BYTES) for line in raw.splitlines() if line.strip()]
    coverage=d._decode(_read(ws/"coverage.json",buyer_research.MAX_BYTES),buyer_research.MAX_BYTES)
    if buyer_plan._canonical(coverage)!=buyer_plan._canonical(analysis["summary"]["coverage"]):
        raise buyer.BuyerError("coverage artifact differs from analysis")
    _verify_episode_inventory(cases,episodes,cells,coverage)
    if any(e.get("errors") or e["target_id"]!=b["target"]["name"]
           or e["target_version"]!=b["target"]["version"] for e in episodes):
        raise buyer.BuyerError("episode transport error or target mismatch")
    _verify_frozen_inputs(dest,b)
    if {p.name for p in out.iterdir()}!={"run_"+FAMILY} or _output_snapshot(ws)!=before:
        raise buyer.BuyerError("conversation output changed during verification")
    return {"manifest_hash":meta["manifest_hash"],"family":FAMILY,"claim":derived.effective_claim,
            "n_episodes":len(episodes),"n_review_items":analysis["n_review_selected"],
            "output_sha256":before[1],"decision_grade":False}


def execute(directory,identifier,approved_digest,*,allow_candidate_calls=False,allow_model_calls=False):
    if allow_candidate_calls is not True:
        raise access.AccessDenied("explicit candidate call approval required")
    with access.db(directory) as db:
        _schema(db)
        db.execute("BEGIN IMMEDIATE")
        raw=_raw_row(db,identifier)
        row=_decode_row(raw)
        b=row["binding"]
        role=_owner_role(db,row["owner"])
        if (row["status"]!="queued" or approved_digest!=row["digest"]
                or b["real_judges"] and allow_model_calls is not True):
            raise access.AccessDenied("current queued job and exact execution approval required")
        claimed=_transition(db,raw,"running")
        writes.audit(db,row["owner"],"conversation-claimed",identifier)
    final="failed"
    result={"reason":"execution or verification failed","decision_grade":False}
    try:
        current,files=_material(directory,**{k:b[k] for k in ("plan_id","connector_id","pack_id","panel_id","governance")})
        if (buyer_plan._canonical(current)!=buyer_plan._canonical(b)
                or {name:_sha(raw) for name,raw in files.items()}!=b["file_sha256"]):
            raise buyer.BuyerError("approved inputs changed")
        dest=_root(directory)/identifier
        dest.mkdir(mode=0o700)
        for name,raw in files.items():
            path=dest/name
            path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
            fd=os.open(str(path),os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
            try:
                stream=os.fdopen(fd,"wb")
            except BaseException:
                os.close(fd)
                raise
            with stream as f:
                if f.write(raw)!=len(raw):
                    raise buyer.BuyerError("incomplete conversation input write")
                f.flush()
                os.fsync(f.fileno())
            if _read(path,MAX_PACK_BYTES)!=raw:
                raise buyer.BuyerError("conversation staged input changed")
        _verify_frozen_inputs(dest,b)
        expected_dirs={parent.as_posix() for name in files for parent in Path(name).parents if parent!=Path(".")}
        expected_files=set(files)
        actual_dirs,actual_files=_output_snapshot(dest)
        if set(actual_dirs)!=expected_dirs or set(actual_files)!=expected_files or actual_files!=b["file_sha256"]:
            raise buyer.BuyerError("conversation staged input roster changed")
        env=os.environ.copy()
        env["PYTHONPATH"]=str(Path(__file__).resolve().parents[1])
        with access.db(directory) as db:
            db.execute("BEGIN")
            _require_claim(db,claimed,role)
        proc=subprocess.run([sys.executable,"-m","caeval.cli","run","--project","."],
                            cwd=dest,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,timeout=1800,check=False)
        if proc.returncode!=0:
            raise buyer.BuyerError("canonical patient runner failed")
        result=_verify(directory,row)
        with access.db(directory) as db:
            db.execute("BEGIN")
            _require_claim(db,claimed,role)
        final="completed"
    except (OSError,ValueError,RuntimeError,KeyError,TypeError,AttributeError,subprocess.SubprocessError):
        result={"reason":"execution or verification failed","decision_grade":False}
    finally:
        with access.db(directory) as db:
            _schema(db)
            db.execute("BEGIN IMMEDIATE")
            if final=="completed":
                try:
                    _require_claim(db,claimed,role)
                except access.AccessDenied:
                    final="failed"
                    result={"reason":"execution or verification failed","decision_grade":False}
            if final=="failed":
                result={"reason":"execution or verification failed","decision_grade":False}
            _transition(db,claimed,final,result)
            writes.audit(db,row["owner"],"conversation-"+final,identifier)
    return {"id":identifier,"status":final,"decision_grade":False}


def overview(directory,actor):
    with access.db(directory) as db:
        _schema(db)
        _actor(db,actor,"admin","operator","observer")
        rows=[_row(db,r["id"]) for r in db.execute("SELECT id FROM conversation_jobs ORDER BY rowid DESC LIMIT ?",(MAX_JOBS,)).fetchall()]
    public=[]
    for row in rows:
        state=row["status"]
        result=row["result"]
        if state=="completed":
            try:
                if buyer_plan._canonical(_verify(directory,row))!=buyer_plan._canonical(result):
                    raise buyer.BuyerError("output changed")
            except (OSError,ValueError,RuntimeError,KeyError,TypeError,AttributeError):
                state="invalid"
        public.append({"id":row["id"],"owner":row["owner"],"status":state,"mode":row["binding"]["mode"],
                       "target_version":row["binding"]["target"]["version"],
                       "binding_hash":row["digest"] if actor["role"]!="observer" else None,
                       "real_judges":row["binding"]["real_judges"],
                       "result":{k:result[k] for k in ("manifest_hash","claim","n_episodes","n_review_items")} if state=="completed" else {},
                       "required_but_not_run":row["binding"]["required_but_not_run"],
                       "decision_grade":False})
    return public
