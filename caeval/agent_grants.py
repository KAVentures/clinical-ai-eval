"""Trusted institutional live aggregate agent grants.

The broker owns workspace access. An agent receives only a bounded, expiring
bearer credential and a local socket; it does not need filesystem access to
the workspace. No clinical text or assessment execution is exposed.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import stat
import time
from pathlib import Path

from . import agent_mcp, agent_snapshot, buyer_plan
from . import institution_access as access, buyer_manual as manual
from . import institution_worker_write as writes

MAX_TTL=86400
MAX_CALLS=200
MAX_GRANTS=200
TOKEN=re.compile(r"[A-Za-z0-9_-]{43}")
TOOLS=tuple(agent_mcp.TOOLS)


def _schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS agent_grants(
      id TEXT PRIMARY KEY, token_hash TEXT NOT NULL UNIQUE,
      owner TEXT NOT NULL REFERENCES users(id), scopes TEXT NOT NULL,
      workspace_hash TEXT NOT NULL, generation_hash TEXT NOT NULL,
      expires INTEGER NOT NULL, remaining INTEGER NOT NULL,
      revoked INTEGER NOT NULL DEFAULT 0)""")


def _hash(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _workspace(directory):
    return _hash(str(Path(directory).resolve()))


def _generation(value):
    if not isinstance(value,str) or not re.fullmatch(r"[0-9a-f]{64}",value):
        raise access.AccessDenied("invalid broker generation")
    return _hash(value)


def _scopes(values):
    if (not isinstance(values,(list,tuple)) or not values
            or any(not isinstance(v,str) or v not in TOOLS for v in values)
            or len(set(values))!=len(values)):
        raise access.AccessDenied("explicit unique supported scopes required")
    return sorted(values)


def _owner(conn,owner):
    row=conn.execute("SELECT role,enabled FROM users WHERE id=?",(owner,)).fetchone()
    if not row or not row["enabled"] or row["role"] not in ("admin","operator","observer"):
        raise access.AccessDenied("active institutional metadata account required")


def issue(directory,owner,scopes,ttl,calls,generation,*,confirmed=False):
    """Trusted IT only. The caller must explicitly approve agent data handling."""
    if confirmed is not True:
        raise access.AccessDenied("explicit metadata-sharing approval required")
    manual._identifier(owner)
    scopes=_scopes(scopes)
    if type(ttl) is not int or not 1<=ttl<=MAX_TTL or type(calls) is not int or not 1<=calls<=MAX_CALLS:
        raise access.AccessDenied("grant duration or call budget outside limits")
    epoch=_generation(generation)
    now=int(time.time())
    identifier="grant-"+secrets.token_hex(16)
    token=secrets.token_urlsafe(32)
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        _owner(conn,owner)
        if agent_mcp.PROTECTED_LIVE_TOOL in scopes:
            from . import oversight_agent_metadata
            oversight_agent_metadata.role(conn,owner)
        if conn.execute("SELECT count(*) FROM agent_grants WHERE revoked=0 AND expires>?",(now,)).fetchone()[0]>=MAX_GRANTS:
            raise access.AccessDenied("active grant limit")
        expected={"id":identifier,"token_hash":_hash(token),"owner":owner,
                  "scopes":json.dumps(scopes),"workspace_hash":_workspace(directory),
                  "generation_hash":epoch,"expires":now+ttl,"remaining":calls,"revoked":0}
        def verify():
            saved=conn.execute("SELECT * FROM agent_grants WHERE id=?",(identifier,)).fetchone()
            return saved is not None and dict(saved)==expected
        writes.one(conn,"INSERT INTO agent_grants VALUES(?,?,?,?,?,?,?,?,0)",
                   tuple(expected[k] for k in ("id","token_hash","owner","scopes",
                         "workspace_hash","generation_hash","expires","remaining")),
                   verify,label="agent grant issuance")
        writes.audit(conn,owner,"agent-grant-issued",identifier)
    return {"grant_id":identifier,"token":token,"expires":now+ttl,"scopes":scopes,"remaining":calls}


def revoke(directory,identifier):
    manual._identifier(identifier)
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        before=conn.execute("SELECT * FROM agent_grants WHERE id=?",(identifier,)).fetchone()
        if before is None:
            raise access.AccessDenied("unknown grant")
        expected={**dict(before),"revoked":1}
        def verify():
            saved=conn.execute("SELECT * FROM agent_grants WHERE id=?",(identifier,)).fetchone()
            return saved is not None and dict(saved)==expected
        writes.one(conn,"UPDATE agent_grants SET revoked=1 WHERE id=?",(identifier,),
                   verify,label="agent grant revocation")
        writes.audit(conn,"local-admin","agent-grant-revoked",identifier)


def inventory(directory):
    with access.db(directory) as conn:
        _schema(conn)
        rows=[dict(r) for r in conn.execute("""SELECT id,owner,scopes,expires,remaining,revoked
                FROM agent_grants ORDER BY expires DESC LIMIT 500""")]
    for row in rows:
        row["scopes"]=json.loads(row["scopes"])
    return rows


def _grant(conn,directory,token,generation):
    if not isinstance(token,str) or not TOKEN.fullmatch(token):
        raise access.AccessDenied("agent grant denied")
    row=conn.execute("SELECT * FROM agent_grants WHERE token_hash=?",(_hash(token),)).fetchone()
    if (not row or type(row["revoked"]) is not int or row["revoked"]!=0
            or type(row["expires"]) is not int or row["expires"]<=int(time.time())
            or type(row["remaining"]) is not int or not 0<=row["remaining"]<=MAX_CALLS
            or row["workspace_hash"]!=_workspace(directory)
            or row["generation_hash"]!=_generation(generation)
            or conn.execute("SELECT 1 FROM audit WHERE action='agent-grant-revoked'"
                            " AND object_id=? AND outcome='ok' LIMIT 1",(row["id"],)).fetchone()):
        raise access.AccessDenied("agent grant denied")
    _owner(conn,row["owner"])
    scopes=_scopes(json.loads(row["scopes"]))
    if agent_mcp.PROTECTED_LIVE_TOOL in scopes:
        from . import oversight_agent_metadata
        oversight_agent_metadata.role(conn,row["owner"])
    return row,scopes


def permitted(directory,token,generation):
    with access.db(directory) as conn:
        _schema(conn)
        row,scopes=_grant(conn,directory,token,generation)
        if row["remaining"]<=0:
            raise access.AccessDenied("agent grant exhausted")
    return scopes


def query(directory,token,generation,tool):
    if not isinstance(tool,str) or tool not in TOOLS:
        raise access.AccessDenied("unsupported agent tool")
    # Reserve a call transactionally before doing potentially expensive work.
    # Failure consumes a call as well. No concurrent overspending.
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        row,scopes=_grant(conn,directory,token,generation)
        if tool not in scopes or row["remaining"]<=0:
            raise access.AccessDenied("agent tool not granted or budget exhausted")
        identifier=row["id"]
        owner=row["owner"]
        expected={**dict(row),"remaining":row["remaining"]-1}
        def verify():
            saved=conn.execute("SELECT * FROM agent_grants WHERE id=?",(identifier,)).fetchone()
            return saved is not None and dict(saved)==expected
        writes.one(conn,"UPDATE agent_grants SET remaining=remaining-1 WHERE id=? AND remaining=?",
                   (identifier,row["remaining"]),verify,label="agent call reservation")
        writes.audit(conn,owner,"agent-read-requested:"+tool,identifier)
        # Other legitimate reservations can reduce the remaining count while
        # this call computes. The fixed grant identity must not change.
        authority={k:v for k,v in expected.items() if k!="remaining"}
    try:
        if tool == agent_mcp.PROTECTED_LIVE_TOOL:
            from . import oversight_agent_metadata
            data=oversight_agent_metadata.validate(oversight_agent_metadata.aggregate(directory,owner))
            if len(buyer_plan._canonical(data))>agent_snapshot.MAX_BYTES:
                raise access.AccessDenied("protected aggregate exceeds limit")
        else:
            envelope=agent_snapshot.build(directory)
            agent_snapshot._validate(envelope["payload"])
            if buyer_plan._digest(envelope["payload"])!=envelope["digest"]:
                raise access.AccessDenied("invalid summary digest")
            if len(buyer_plan._canonical(envelope))>agent_snapshot.MAX_BYTES:
                raise access.AccessDenied("summary too large")
            key=agent_mcp.TOOLS[tool][1]
            data=envelope["payload"][key]
        result={"live":True,"decision_grade":False,"scope":"aggregate_live_read_only",
                "data":data}
        # Digest only the permitted view, not other scopes. Not a signature.
        result["view_digest"]=buyer_plan._digest(result)
        with access.db(directory) as conn:
            _schema(conn)
            conn.execute("BEGIN IMMEDIATE")
            row,scopes=_grant(conn,directory,token,generation)
            if ({k:v for k,v in dict(row).items() if k!="remaining"}!=authority
                    or row["remaining"]>expected["remaining"] or tool not in scopes):
                raise access.AccessDenied("agent grant changed during computation")
            if tool == agent_mcp.PROTECTED_LIVE_TOOL:
                current_role=oversight_agent_metadata.role(conn,owner)
                if data["visibility"] != ("workspace_associations" if current_role=="admin" else "own_associations"):
                    raise access.AccessDenied("protected metadata role changed during read")
            writes.audit(conn,owner,"agent-read-returned:"+tool,identifier)
        return result
    except (OSError,ValueError,RuntimeError,KeyError,TypeError):
        access.event(directory,owner,"agent-read-denied:"+tool,identifier,"denied")
        raise access.AccessDenied("agent metadata unavailable or grant denied") from None


MAX_CREDENTIAL_BYTES=128


def _credential_identity(info):
    return (info.st_dev,info.st_ino,info.st_mode,info.st_nlink,
            info.st_size,info.st_mtime_ns,info.st_ctime_ns)


def _private_regular(info):
    return (stat.S_ISREG(info.st_mode) and info.st_nlink==1
            and (os.name!="posix" or (info.st_uid==os.geteuid() and not info.st_mode&0o077)))


def read_private(path,pattern):
    """Read an entire bounded, unchanged owner-only credential file.

    Nonblocking open prevents a substituted FIFO from hanging the broker.
    This remains a trusted local filesystem boundary, not a sandbox against
    an administrator who can replace ancestor directories.
    """
    p=Path(path)
    try:
        initial=p.lstat()
        if not _private_regular(initial) or not 1<=initial.st_size<=MAX_CREDENTIAL_BYTES:
            raise access.AccessDenied("private credential file required")
        fd=os.open(str(p),os.O_RDONLY|getattr(os,"O_NOFOLLOW",0)
                   |getattr(os,"O_NONBLOCK",0)|getattr(os,"O_BINARY",0))
        try:
            stream=os.fdopen(fd,"rb")
        except BaseException:
            os.close(fd)
            raise
        with stream:
            before=os.fstat(stream.fileno())
            if _credential_identity(before)!=_credential_identity(initial):
                raise access.AccessDenied("credential file changed during open")
            raw=stream.read(MAX_CREDENTIAL_BYTES+1)
            after=os.fstat(stream.fileno())
            if (len(raw)!=initial.st_size or len(raw)>MAX_CREDENTIAL_BYTES
                    or _credential_identity(after)!=_credential_identity(initial)
                    or _credential_identity(p.lstat())!=_credential_identity(initial)):
                raise access.AccessDenied("credential file changed during read")
        value=raw.decode("ascii").strip()
        if not pattern.fullmatch(value):
            raise access.AccessDenied("invalid credential file")
        return value
    except (OSError,UnicodeError) as exc:
        raise access.AccessDenied("private credential file unavailable or invalid") from exc


def outside_workspace(directory,path):
    try:
        Path(path).resolve().relative_to(Path(directory).resolve())
    except ValueError:
        return
    raise access.AccessDenied("credentials and socket must be outside workspace")


def write_private(path,value):
    """Create an exclusive private credential and remove incomplete output."""
    if not isinstance(value,str):
        raise access.AccessDenied("invalid credential value")
    try:
        raw=(value+"\n").encode("ascii")
    except UnicodeError as exc:
        raise access.AccessDenied("invalid credential value") from exc
    if (not 1<len(raw)<=MAX_CREDENTIAL_BYTES
            or any(b<33 or b>126 for b in raw[:-1])):
        raise access.AccessDenied("invalid credential value")
    p=Path(path)
    fd=os.open(str(p),os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,"O_BINARY",0),0o600)
    created=os.fstat(fd)
    try:
        try:
            stream=os.fdopen(fd,"wb")
        except BaseException:
            os.close(fd)
            raise
        with stream:
            if not _private_regular(os.fstat(stream.fileno())):
                raise access.AccessDenied("private credential file required")
            if stream.write(raw)!=len(raw):
                raise access.AccessDenied("incomplete credential file write")
            stream.flush()
            if os.fstat(stream.fileno()).st_size!=len(raw):
                raise access.AccessDenied("incomplete credential file write")
            os.fsync(stream.fileno())
            if _credential_identity(p.lstat())!=_credential_identity(os.fstat(stream.fileno())):
                raise access.AccessDenied("credential file changed during write")
    except BaseException:
        # Never unlink a replacement belonging to another process.
        try:
            current=p.lstat()
            if (current.st_dev,current.st_ino)==(created.st_dev,created.st_ino):
                p.unlink()
        except FileNotFoundError:
            pass
        raise
