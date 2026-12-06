"""Offline, bounded, verifiable backup and new-workspace recovery.

Trusted IT must stop all services and workers first and supply approved encrypted
storage. This is a file-integrity checkpoint, not clinical evidence validation,
a digital signature, or a live distributed snapshot.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import sqlite3
import stat
from pathlib import Path, PurePosixPath

from . import buyer_agent as buyer, buyer_plan

MAX_FILES=20000
MAX_TOTAL=20*1024**3
MAX_MANIFEST=16*1024**2
MANIFEST="backup-manifest.json"
SCHEMA="caeval-workspace-backup/1"
TRANSIENT_PREFIXES=(".staging-", ".analysis-", ".upload-", ".buyer-",
                    ".caeval-reverify-", ".ingest-", ".comparison-", "questionnaire-")
SQLITE_SIDECARS=("-wal","-shm","-journal")


def _path(value):
    p=Path(value).expanduser()
    if p.is_symlink():
        raise buyer.BuyerError("linked workspace or backup root refused")
    return p.resolve()


def _relative(value):
    if (not isinstance(value,str) or not value or len(value)>2048
            or "\\" in value or ":" in value or any(ord(c)<32 for c in value)):
        raise buyer.BuyerError("invalid backup relative path")
    p=PurePosixPath(value)
    if p.is_absolute() or any(x in ("",".","..") for x in value.split("/")):
        raise buyer.BuyerError("invalid backup relative path")
    return p


def _inside(root,p):
    try:
        return p.relative_to(root)
    except ValueError:
        return None


def _inventory(root):
    if root.is_symlink() or not root.is_dir():
        raise buyer.BuyerError("workspace directory required")
    files={}
    dirs=[]
    total=0
    def failed_walk(exc):
        # os.walk otherwise silently skips unreadable subdirectories.
        raise buyer.BuyerError("workspace directory could not be enumerated") from exc
    for here,folders,names in os.walk(root,followlinks=False,onerror=failed_walk):
        base=Path(here)
        for name in folders+names:
            p=base/name
            rel=p.relative_to(root).as_posix()
            _relative(rel)
            if (name.startswith(TRANSIENT_PREFIXES) and name!=".buyer-write.sqlite3"
                    or name.endswith(SQLITE_SIDECARS)):
                raise buyer.BuyerError("transient data or SQLite sidecar present; stop services and investigate")
            info=p.lstat()
            if stat.S_ISLNK(info.st_mode):
                raise buyer.BuyerError("linked workspace entries refused")
            if stat.S_ISDIR(info.st_mode):
                dirs.append(rel)
            elif stat.S_ISREG(info.st_mode):
                if info.st_nlink!=1:
                    raise buyer.BuyerError("hard-linked workspace entries refused")
                total+=info.st_size
                files[rel]=(info.st_size,info.st_mtime_ns,info.st_ino)
            else:
                raise buyer.BuyerError("special workspace entries refused")
            if len(files)+len(dirs)>MAX_FILES or total>MAX_TOTAL:
                raise buyer.BuyerError("workspace exceeds backup limits")
    return sorted(dirs),files


def _open_stream(path, flags, mode, permissions=0o600):
    """Transfer descriptor ownership only after stream construction succeeds."""
    fd=os.open(str(path),flags,permissions)
    try:
        return os.fdopen(fd,mode)
    except BaseException:
        os.close(fd)
        raise


def _source_identity(info):
    return (info.st_dev,info.st_ino,info.st_mode,info.st_nlink,
            info.st_size,info.st_mtime_ns,info.st_ctime_ns)


def _read_file(source, expected, target=None):
    """Hash a bounded, single-link file and optionally copy it exclusively.

    Callers own the enclosing private staging directory and cleanup.
    This is not a sandbox against a hostile filesystem administrator.
    """
    if source.is_symlink():
        raise buyer.BuyerError("linked source file refused")
    flags=(os.O_RDONLY|getattr(os,"O_BINARY",0)|getattr(os,"O_NOFOLLOW",0)
           |getattr(os,"O_NONBLOCK",0))
    digest=hashlib.sha256()
    total=0
    out=None
    try:
        with _open_stream(source,flags,"rb") as inp:
            before=os.fstat(inp.fileno())
            if (not stat.S_ISREG(before.st_mode) or before.st_nlink!=1
                    or (before.st_size,before.st_mtime_ns,before.st_ino)!=expected):
                raise buyer.BuyerError("source changed during backup")
            if target is not None:
                out=_open_stream(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL
                                 |getattr(os,"O_BINARY",0),"wb")
            for block in iter(lambda: inp.read(1024*1024),b""):
                total+=len(block)
                if total>expected[0]:
                    raise buyer.BuyerError("source grew during backup")
                digest.update(block)
                if out is not None and out.write(block)!=len(block):
                    raise buyer.BuyerError("incomplete backup file write")
            if out is not None:
                out.flush()
                if os.fstat(out.fileno()).st_size!=total:
                    raise buyer.BuyerError("backup destination size differs")
                os.fsync(out.fileno())
            after=os.fstat(inp.fileno())
            if (total!=expected[0]
                    or _source_identity(after)!=_source_identity(before)):
                raise buyer.BuyerError("source changed during backup")
            # A replaced name must not be silently accepted just because
            # the already opened descriptor still refers to intact bytes.
            current=source.lstat()
            if _source_identity(current)!=_source_identity(after):
                raise buyer.BuyerError("source changed during backup")
    finally:
        if out is not None:
            out.close()
    return {"bytes":total,"sha256":digest.hexdigest()}


def _sqlite_check(root):
    """Read-only integrity and active-work checks. Return protected checkpoint if present."""
    checkpoint=None
    for rel,table,column in (("institution/access.sqlite3",None,None),
                             ("evaluation-jobs/jobs.sqlite3","jobs","status"),
                             ("candidate-collections/collections.sqlite3","collections","state")):
        p=root/rel
        if not p.exists():
            continue
        if p.is_symlink() or not p.is_file():
            raise buyer.BuyerError("invalid workspace database")
        try:
            conn=sqlite3.connect(p.as_uri()+"?mode=ro",uri=True,timeout=1)
        except sqlite3.Error as exc:
            raise buyer.BuyerError("workspace database could not be opened read-only") from exc
        try:
            if conn.execute("PRAGMA quick_check").fetchall()!=[("ok",)]:
                raise buyer.BuyerError("workspace database failed integrity check")
            if rel=="institution/access.sqlite3":
                from . import oversight_native_inventory_checkpoint as protected
                try:
                    conn.execute("PRAGMA query_only=ON")
                    conn.execute("BEGIN")
                    checkpoint=protected.inspect_connection(conn)
                except ValueError as exc:
                    raise buyer.BuyerError("protected research metadata integrity failure") from exc
                for name,column in (("conversation_jobs","status"),("monitoring_occurrences","state"),("research_collections","state")):
                    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone():
                        if conn.execute("SELECT count(*) FROM "+name+" WHERE "+column+"='running'").fetchone()[0]:
                            raise buyer.BuyerError("running institutional work; investigate before checkpoint")
            if table is not None:
                # Fixed identifiers above, never user-controlled SQL.
                if conn.execute("SELECT count(*) FROM "+table+" WHERE "+column+"='running'").fetchone()[0]:
                    raise buyer.BuyerError("running jobs present; investigate before checkpoint")
        except sqlite3.Error as exc:
            raise buyer.BuyerError("workspace database could not be verified") from exc
        finally:
            conn.close()
    return checkpoint


def _procurement_paths(root,source_root):
    """Verify procurement package locations are self-contained and relocatable."""
    path=root/"assessment"/"procurement.json"
    if not path.exists():
        return None
    from . import procurement_workflow as pw
    data=pw.load(root/"assessment")
    changed=False
    for results in data["results"].values():
        for item in results.values():
            if item.get("ingestion")!="verified_package":
                continue
            package=item.get("package")
            if not isinstance(package,dict) or not isinstance(package.get("workspace"),str):
                raise buyer.BuyerError("verified procurement package has no location")
            value=Path(package["workspace"])
            if value.is_absolute():
                rel=_inside(source_root,value)
                if rel is None:
                    raise buyer.BuyerError("external procurement package; stage locally before backup")
                rel=rel.as_posix()
            else:
                rel=value.as_posix()
            _relative(rel)
            actual=root/rel
            if not actual.is_dir() or actual.is_symlink() or _inside(root,actual.resolve()) is None:
                raise buyer.BuyerError("procurement package missing from backup workspace")
            if package["workspace"]!=rel:
                package["workspace"]=rel
                changed=True
    return data if changed else None


def _backup_pin(value):
    if (not isinstance(value,str) or len(value)!=64
            or any(c not in "0123456789abcdef" for c in value)):
        raise buyer.BuyerError("invalid independently retained backup ID")
    return value


def _manifest_bytes(path):
    """Read one bounded, regular, single-link manifest without following links."""
    try:
        initial=path.lstat()
    except FileNotFoundError:
        raise buyer.BuyerError("missing or oversized backup manifest") from None
    if (not stat.S_ISREG(initial.st_mode) or initial.st_nlink!=1
            or initial.st_size>MAX_MANIFEST):
        raise buyer.BuyerError("missing or oversized backup manifest")
    flags=(os.O_RDONLY|getattr(os,"O_BINARY",0)|getattr(os,"O_NOFOLLOW",0)
           |getattr(os,"O_NONBLOCK",0))
    with _open_stream(path,flags,"rb") as stream:
        before=os.fstat(stream.fileno())
        if _source_identity(before)!=_source_identity(initial):
            raise buyer.BuyerError("backup manifest changed during read")
        raw=stream.read(MAX_MANIFEST+1)
        if len(raw)>MAX_MANIFEST:
            raise buyer.BuyerError("backup manifest exceeds limit")
        after=os.fstat(stream.fileno())
        if (len(raw)!=initial.st_size
                or _source_identity(after)!=_source_identity(initial)
                or _source_identity(path.lstat())!=_source_identity(initial)):
            raise buyer.BuyerError("backup manifest changed during read")
    return raw


def _manifest(path,expected_backup_id=None):
    if expected_backup_id is not None:
        _backup_pin(expected_backup_id)
    raw=_manifest_bytes(path/MANIFEST)
    def unique(pairs):
        obj={}
        for k,v in pairs:
            if k in obj:
                raise buyer.BuyerError("duplicate backup manifest field")
            obj[k]=v
        return obj
    def invalid_constant(value):
        raise buyer.BuyerError("nonfinite backup manifest value refused")
    def finite_float(value):
        number=float(value)
        if not math.isfinite(number):
            invalid_constant(value)
        return number
    try:
        doc=json.loads(raw.decode("utf-8"),object_pairs_hook=unique,
                       parse_constant=invalid_constant,parse_float=finite_float)
    except (ValueError,TypeError,RecursionError) as exc:
        raise buyer.BuyerError("invalid backup manifest encoding or structure") from exc
    if not isinstance(doc,dict) or set(doc)!={"schema","source_root","directories","files","backup_id"} or doc["schema"]!=SCHEMA:
        raise buyer.BuyerError("unsupported backup manifest")
    _backup_pin(doc["backup_id"])
    if expected_backup_id is not None and doc["backup_id"]!=expected_backup_id:
        raise buyer.BuyerError("backup differs from independently retained ID")
    if not isinstance(doc["source_root"],str) or not Path(doc["source_root"]).is_absolute():
        raise buyer.BuyerError("invalid backup origin")
    if not isinstance(doc["directories"],list) or not isinstance(doc["files"],dict):
        raise buyer.BuyerError("invalid backup inventory")
    if len(doc["directories"])+len(doc["files"])>MAX_FILES:
        raise buyer.BuyerError("backup inventory limit exceeded")
    total=0
    for name in doc["directories"]:
        _relative(name)
    if len(set(doc["directories"]))!=len(doc["directories"]):
        raise buyer.BuyerError("duplicate backup directory")
    directories=set(doc["directories"])
    files=set(doc["files"])
    if directories & files:
        raise buyer.BuyerError("backup file and directory overlap")
    for name in directories | files:
        # Every non-root ancestor must be declared as a directory; no
        # implicit filesystem structure or file/directory prefix conflicts.
        path=_relative(name)
        for parent in path.parents:
            if parent!=PurePosixPath(".") and parent.as_posix() not in directories:
                raise buyer.BuyerError("backup manifest directory ancestry incomplete")
    for name,entry in doc["files"].items():
        _relative(name)
        if (not isinstance(entry,dict) or set(entry)!={"bytes","sha256"}
                or type(entry["bytes"]) is not int or entry["bytes"]<0
                or not isinstance(entry["sha256"],str) or len(entry["sha256"])!=64
                or any(c not in "0123456789abcdef" for c in entry["sha256"])):
            raise buyer.BuyerError("invalid backup file digest")
        total+=entry["bytes"]
    if total>MAX_TOTAL:
        raise buyer.BuyerError("backup size limit exceeded")
    try:
        actual_id=buyer_plan._digest({k:v for k,v in doc.items() if k!="backup_id"})
    except (ValueError,TypeError,RecursionError) as exc:
        raise buyer.BuyerError("backup manifest cannot be canonically encoded") from exc
    if actual_id!=doc["backup_id"]:
        raise buyer.BuyerError("backup manifest fingerprint mismatch")
    return doc


def _verify_workspace_bytes(workspace,doc):
    """Match the exact declared roster and byte commitments before use."""
    dirs,files=_inventory(workspace)
    if dirs!=doc["directories"] or set(files)!=set(doc["files"]):
        raise buyer.BuyerError("backup inventory changed")
    for rel,info in files.items():
        if _read_file(workspace/rel,info)!=doc["files"][rel]:
            raise buyer.BuyerError("backup file changed")
    if _inventory(workspace)!=(dirs,files):
        raise buyer.BuyerError("backup inventory changed during verification")
    return dirs,files


def check(backup,*,expected_backup_id=None):
    """Check exact bytes and optionally require an independently retained ID."""
    root=_path(backup)
    doc=_manifest(root,expected_backup_id)
    if {p.name for p in root.iterdir()}!={MANIFEST,"workspace"}:
        raise buyer.BuyerError("unexpected backup root inventory")
    workspace=root/"workspace"
    dirs,files=_verify_workspace_bytes(workspace,doc)
    buyer.load(workspace)
    _sqlite_check(workspace)
    _procurement_paths(workspace,Path(doc["source_root"]))
    if (_inventory(workspace)!=(dirs,files)
            or _manifest(root,doc["backup_id"])!=doc
            or {p.name for p in root.iterdir()}!={MANIFEST,"workspace"}):
        raise buyer.BuyerError("backup changed during verification")
    return {"backup_id":doc["backup_id"],"files":len(files),
            "bytes":sum(i[0] for i in files.values()),"integrity":"verified",
            "clinical_validity":"not_established"}


def _directory_identity(path):
    info=path.lstat()
    if not stat.S_ISDIR(info.st_mode):
        raise buyer.BuyerError("backup destination directory changed")
    return info.st_dev,info.st_ino


def _require_directory(path,identity):
    if _directory_identity(path)!=identity:
        raise buyer.BuyerError("backup destination directory changed")


def _cleanup_owned(path,identity):
    # Never recursively delete a replacement directory created by another
    # process. Stopped-service recovery still requires a trusted parent.
    try:
        if _directory_identity(path)==identity:
            shutil.rmtree(path)
    except FileNotFoundError:
        pass
    except buyer.BuyerError:
        pass


def _sync_directory(path):
    if os.name=="posix":
        fd=os.open(str(path),os.O_RDONLY|getattr(os,"O_DIRECTORY",0)|getattr(os,"O_NOFOLLOW",0))
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _publish_restore(stage,dest,identity):
    """Move verified state into the reserved destination, root marker last."""
    stage_identity=_directory_identity(stage)
    dirs,files=_inventory(stage)
    entries={rel:_read_file(stage/rel,info) for rel,info in files.items()}
    snapshot={"directories":dirs,"files":entries}
    _verify_workspace_bytes(stage,snapshot)
    if buyer.STATE_FILE not in files:
        raise buyer.BuyerError("restore state marker missing")
    children={p.name for p in stage.iterdir()}
    moved=set()
    for name in sorted(children-{buyer.STATE_FILE}):
        _require_directory(dest,identity)
        _require_directory(stage,stage_identity)
        if {p.name for p in dest.iterdir()}!=moved|{stage.name}:
            raise buyer.BuyerError("restore destination inventory changed")
        (stage/name).rename(dest/name)
        moved.add(name)
    # Verify all already-moved bytes before exposing the buyer root marker.
    _require_directory(dest,identity)
    _require_directory(stage,stage_identity)
    if ({p.name for p in dest.iterdir()}!=moved|{stage.name}
            or {p.name for p in stage.iterdir()}!={buyer.STATE_FILE}):
        raise buyer.BuyerError("restore publication inventory changed")
    # The complete pre-marker tree must match, including nested directory
    # membership, not merely the top-level names and known file contents.
    staged_marker=stage.name+"/"+buyer.STATE_FILE
    premarker={"directories":sorted([*dirs,stage.name]),
               "files":{(staged_marker if rel==buyer.STATE_FILE else rel):entry
                        for rel,entry in entries.items()}}
    _verify_workspace_bytes(dest,premarker)
    _require_directory(dest,identity)
    _require_directory(stage,stage_identity)
    for rel in sorted(dirs,key=lambda name:name.count("/"),reverse=True):
        _sync_directory(dest/rel)
    _sync_directory(stage)
    _sync_directory(dest)
    (stage/buyer.STATE_FILE).rename(dest/buyer.STATE_FILE)
    stage.rmdir()
    _require_directory(dest,identity)
    _verify_workspace_bytes(dest,snapshot)
    _sync_directory(dest)
    _sync_directory(dest.parent)


def create(directory,output,*,services_stopped=False):
    if services_stopped is not True:
        raise buyer.BuyerError("explicit confirmation of stopped services and workers required")
    root,dest=_path(directory),_path(output)
    buyer.load(root)
    if _inside(root,dest) is not None or _inside(dest,root) is not None:
        raise buyer.BuyerError("backup destination must be outside workspace")
    dirs,files=_inventory(root)
    original_protected_checkpoint=_sqlite_check(root)
    _procurement_paths(root,root)
    dest.mkdir(mode=0o700)  # exclusive; never overwrite prior backup
    identity=_directory_identity(dest)
    try:
        workspace=dest/"workspace"
        workspace.mkdir(mode=0o700)
        for rel in dirs:
            (workspace/rel).mkdir(mode=0o700,parents=True,exist_ok=True)
        entries={rel:_read_file(root/rel,info,workspace/rel) for rel,info in sorted(files.items())}
        if _inventory(root)!=(dirs,files):
            raise buyer.BuyerError("workspace inventory changed during checkpoint")
        for rel,info in files.items():
            if _read_file(root/rel,info)!=entries[rel]:
                raise buyer.BuyerError("workspace content changed during checkpoint")
        if _sqlite_check(root)!=original_protected_checkpoint:
            raise buyer.BuyerError("protected metadata checkpoint changed during backup")
        if _inventory(root)!=(dirs,files):
            raise buyer.BuyerError("workspace inventory changed during checkpoint")
        doc={"schema":SCHEMA,"source_root":str(root),"directories":dirs,"files":entries}
        doc["backup_id"]=buyer_plan._digest(doc)
        # Independently read back the copy before publishing the manifest.
        _verify_workspace_bytes(workspace,doc)
        if _sqlite_check(workspace)!=original_protected_checkpoint:
            raise buyer.BuyerError("copied protected metadata checkpoint differs")
        # The manifest is published last. Incomplete backups cannot verify.
        _require_directory(dest,identity)
        buyer._write_json(dest/MANIFEST,doc,create=True)
        result=check(dest,expected_backup_id=doc["backup_id"])
        _require_directory(dest,identity)
        _sync_directory(dest)
        _sync_directory(dest.parent)
        return result
    except BaseException:
        _cleanup_owned(dest,identity)
        raise


# Fixed predicates for the authority that restore already promises to revoke.
# No private credentials or tokens need to cross the SQLite boundary.
_RESTORE_AUTHORITY_CHECKS=(
    ("sessions","1","restored sessions remain"),
    ("federated_sessions","1","restored federated sessions remain"),
    ("agent_grants","typeof(revoked)!='integer' OR revoked IS NOT 1",
     "restored agent grants remain active"),
    ("evaluator_service_grants","typeof(revoked)!='integer' OR revoked IS NOT 1",
     "restored evaluator service grants remain active"),
    ("lifecycle_ingestion_grants","typeof(revoked_seq)!='integer' OR revoked_seq<=0",
     "restored monitoring ingestion grants remain active"),
    ("monitoring_schedules","typeof(enabled)!='integer' OR enabled IS NOT 0",
     "restored monitoring schedules remain enabled"),
    ("research_collections","state IN ('queued','running')",
     "restored research collections remain active"),
)


def _verify_restored_authority(conn,tables,queued_studies):
    """Fail closed before publication if any promised revocation failed."""
    for table,predicate,message in _RESTORE_AUTHORITY_CHECKS:
        if table in tables and conn.execute(
                "SELECT 1 FROM "+table+" WHERE "+predicate+" LIMIT 1").fetchone():
            raise buyer.BuyerError(message)
    for study in queued_studies:
        row=conn.execute("SELECT state FROM research_studies WHERE id=?",(study,)).fetchone()
        if row is None or row[0]!="collection_cancelled":
            raise buyer.BuyerError("restored research collection study was not cancelled")
    if conn.execute("PRAGMA foreign_key_check").fetchone():
        raise buyer.BuyerError("restored access store has foreign key integrity failures")


def _restore_audit(conn,access,action,object_id):
    """Require each newly appended audit entry to bind the intended action."""
    previous=conn.execute("SELECT coalesce(max(seq),0) FROM audit").fetchone()[0]
    access._audit(conn,"local-admin",action,object_id)
    row=conn.execute("SELECT seq,actor,action,object_id,outcome FROM audit"
                     " WHERE seq=last_insert_rowid()").fetchone()
    if (row is None or row[0]<=previous
            or tuple(row)[1:]!=("local-admin",action,object_id,"ok")):
        raise buyer.BuyerError("restore audit append differs from intended operation")


def _restore_write_roster(conn,tables):
    """Count original rows affected by the fixed restore operations.

    All counts are taken before any revocation. Including foreign-key
    session cascades and explicit grant/audit writes lets restore detect
    extra trigger side effects without reading bearer tokens or payloads.
    """
    queries={
        "sessions":("sessions","SELECT count(*) FROM sessions"),
        "federated_sessions":("federated_sessions","SELECT count(*) FROM federated_sessions"),
        "agent_grants":("agent_grants","SELECT count(*) FROM agent_grants"),
        "evaluator_service_grants":("evaluator_service_grants","SELECT count(*) FROM evaluator_service_grants"),
        "evaluator_active":("evaluator_service_grants","SELECT count(*) FROM evaluator_service_grants WHERE revoked=0"),
        "ingestion_active":("lifecycle_ingestion_grants","SELECT count(*) FROM lifecycle_ingestion_grants WHERE revoked_seq IS NULL"),
        "monitoring_schedules":("monitoring_schedules","SELECT count(*) FROM monitoring_schedules"),
        "queued_collections":("research_collections","SELECT count(*) FROM research_collections WHERE state='queued'"),
    }
    return {name:conn.execute(query).fetchone()[0] if table in tables else 0
            for name,(table,query) in queries.items()}


def _restore_change(conn,sql,expected,message):
    if conn.execute(sql).rowcount!=expected:
        raise buyer.BuyerError(message)


def _restore_access_authority(conn,access,backup_id):
    """Perform and verify the stopped-workspace authority transition."""
    # Reserve the write transaction before capturing the original roster.
    # This database lives in the unpublished private restore staging root.
    conn.execute("BEGIN IMMEDIATE")
    names=tuple(table for table,_,_ in _RESTORE_AUTHORITY_CHECKS)+("research_studies",)
    tables={r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name IN ("+
        ",".join("?" for _ in names)+")",names)}
    queued_studies=[]
    if "research_collections" in tables:
        queued_studies=[r[0] for r in conn.execute(
            "SELECT DISTINCT study FROM research_collections WHERE state='queued' ORDER BY study")]
    roster=_restore_write_roster(conn,tables)
    initial_changes=conn.total_changes
    expected_writes=(roster["sessions"]+roster["federated_sessions"]
                     +roster["agent_grants"]+roster["evaluator_service_grants"]
                     +roster["evaluator_active"]+2*roster["ingestion_active"]
                     +roster["monitoring_schedules"]+len(queued_studies)
                     +roster["queued_collections"]+1)
    _restore_change(conn,"DELETE FROM sessions",roster["sessions"],
                    "restored sessions remain or session inventory changed")
    # Restore is a new trust boundary: preserve history, not live grants.
    if "agent_grants" in tables:
        _restore_change(conn,"UPDATE agent_grants SET revoked=1",roster["agent_grants"],
                        "restored agent grants remain active or inventory changed")
    if "evaluator_service_grants" in tables:
        grants=conn.execute("SELECT id FROM evaluator_service_grants WHERE revoked=0").fetchall()
        if len(grants)!=roster["evaluator_active"]:
            raise buyer.BuyerError("restored evaluator service grant inventory changed")
        _restore_change(conn,"UPDATE evaluator_service_grants SET revoked=1",
                        roster["evaluator_service_grants"],
                        "restored evaluator service grants remain active or inventory changed")
        for grant in grants:
            _restore_audit(conn,access,"evaluator-service-grant-revoked",grant["id"])
    from . import monitor_ingestion
    if monitor_ingestion.revoke_restored_grants(conn)!=roster["ingestion_active"]:
        raise buyer.BuyerError("restored monitoring ingestion grant inventory changed")
    if "monitoring_schedules" in tables:
        _restore_change(conn,"UPDATE monitoring_schedules SET enabled=0",
                        roster["monitoring_schedules"],
                        "restored monitoring schedules remain enabled or inventory changed")
    if "research_collections" in tables:
        _restore_change(conn,"UPDATE research_studies SET state='collection_cancelled' WHERE id IN (SELECT study FROM research_collections WHERE state='queued')",
                        len(queued_studies),"restored research collection study was not cancelled")
        _restore_change(conn,"UPDATE research_collections SET state='cancelled' WHERE state='queued'",
                        roster["queued_collections"],"restored research collections remain active")
    _restore_audit(conn,access,"workspace-restored",backup_id)
    _verify_restored_authority(conn,tables,queued_studies)
    if conn.total_changes-initial_changes!=expected_writes:
        raise buyer.BuyerError("unexpected database writes during restore; publication refused")


def restore(backup,destination,*,services_stopped=False,expected_backup_id=None):
    if services_stopped is not True:
        raise buyer.BuyerError("explicit confirmation of stopped services and workers required")
    root,dest=_path(backup),_path(destination)
    if _inside(root,dest) is not None or _inside(dest,root) is not None:
        raise buyer.BuyerError("restore destination must be outside backup")
    result=check(root,expected_backup_id=expected_backup_id)
    doc=_manifest(root,result["backup_id"])
    if doc["backup_id"]!=result["backup_id"]:
        raise buyer.BuyerError("backup changed before restore")
    source=root/"workspace"
    dirs,files=_inventory(source)
    original_protected_checkpoint=_sqlite_check(source)
    dest.mkdir(mode=0o700)  # exclusive; never overwrite an existing workspace
    identity=_directory_identity(dest)
    try:
        stage=dest/".restore-staging"
        stage.mkdir(mode=0o700)
        for rel in dirs:
            (stage/rel).mkdir(mode=0o700,parents=True,exist_ok=True)
        for rel,info in sorted(files.items()):
            if _read_file(source/rel,info,stage/rel)!=doc["files"][rel]:
                raise buyer.BuyerError("backup changed during restore")
        if check(root,expected_backup_id=doc["backup_id"])["backup_id"]!=doc["backup_id"]:
            raise buyer.BuyerError("backup changed during restore")
        # Verify the actual copied bytes, not just the input stream's hash,
        # before any relocation, revocation or authorized state mutation.
        _verify_workspace_bytes(stage,doc)
        if _sqlite_check(stage)!=original_protected_checkpoint:
            raise buyer.BuyerError("copied protected metadata checkpoint changed during restore")
        relocation=_procurement_paths(stage,Path(doc["source_root"]))
        if relocation is not None:
            from . import procurement_workflow as pw
            pw.save(stage/"assessment",relocation)
        db=stage/"institution"/"access.sqlite3"
        if db.is_file():
            from . import institution_access as access
            with access.db(stage) as conn:
                _restore_access_authority(conn,access,doc["backup_id"])
        if _sqlite_check(stage)!=original_protected_checkpoint:
            raise buyer.BuyerError("protected metadata checkpoint changed during restore")
        buyer.load(stage)
        # Publish the root state file last, only after relocation and session
        # revocation have completed. Partial destinations cannot be opened.
        _publish_restore(stage,dest,identity)
        return {"backup_id":doc["backup_id"],"restored":True,
                "sessions_revoked":True,"agent_grants_revoked":True,"evaluator_service_grants_revoked":True,
                "monitoring_ingestion_grants_revoked":True,"monitoring_schedules_disabled":True,"decision_grade":False,
                "clinical_validity":"not_established"}
    except BaseException:
        _cleanup_owned(dest,identity)
        raise
