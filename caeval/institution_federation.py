"""Federation boundary for an approved upstream OIDC/SAML authentication gateway.

The upstream gateway, NOT this module, validates identity-provider signatures,
audience, expiry and the institution's MFA policy. The backend accepts only
gateway-authenticated requests on a protected hop, with a separately provisioned
shared secret. Never expose the backend directly or forward client headers.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import sqlite3
import time
import urllib.parse

from . import institution_access as access, buyer_manual as manual
from . import institution_worker_write as writes, agent_grants

SECRET = re.compile(r"[0-9a-f]{64}")
SUBJECT = re.compile(r"[\x21-\x7e]{1,255}")
MAX_SESSION = 3600


def validate_issuer(issuer):
    try:
        if not isinstance(issuer,str) or len(issuer)>512 or not issuer.isascii() or any(c.isspace() for c in issuer):
            raise ValueError()
        p=urllib.parse.urlsplit(issuer)
        if p.scheme!="https" or not p.hostname or p.username is not None or p.password is not None or p.query or p.fragment:
            raise ValueError()
        if any(c in issuer for c in ("\\",",","#")):
            raise ValueError()
        _=p.port
    except (ValueError,TypeError):
        raise access.AccessDenied("exact approved HTTPS issuer required") from None
    return issuer


def subject_hash(issuer,subject):
    validate_issuer(issuer)
    if not isinstance(subject,str) or not SUBJECT.fullmatch(subject) or "," in subject:
        raise access.AccessDenied("invalid stable upstream subject")
    return hashlib.sha256((issuer+"\0"+subject).encode("ascii")).hexdigest()


def read_secret(path):
    """Use the same bounded credential boundary as the local agent broker."""
    return agent_grants.read_private(path,SECRET)


def provision(directory,user_id,role,issuer,subject):
    """Trusted OS administrator provisions a new SSO-only account.

    No email-based linking, auto-provisioning, group-to-role mapping, or takeover
    of existing local accounts. Roles are assigned only in the local store.
    """
    manual._identifier(user_id)
    key=subject_hash(issuer,subject)
    if role not in ("admin","operator","observer","reviewer"):
        raise access.AccessDenied("explicit institutional role required")
    # Unusable random local password and explicit local login exclusion.
    salt=secrets.token_hex(16)
    digest=access._password(secrets.token_urlsafe(48),salt)
    with access.db(directory) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            expected=(user_id,role,salt,digest,1)
            def verify_user():
                saved=conn.execute("SELECT id,role,salt,password_hash,enabled FROM users WHERE id=?",
                                   (user_id,)).fetchone()
                return saved is not None and tuple(saved)==expected
            writes.one(conn,"INSERT INTO users(id,role,salt,password_hash) VALUES(?,?,?,?)",
                       expected[:4],verify_user,label="federated account creation")
            identity=(issuer,key,user_id)
            def verify_identity():
                saved=conn.execute("SELECT issuer,subject_hash,user_id FROM federated_identities"
                                   " WHERE issuer=? AND subject_hash=?",identity[:2]).fetchone()
                return saved is not None and tuple(saved)==identity
            writes.one(conn,"INSERT INTO federated_identities VALUES(?,?,?)",
                       identity,verify_identity,label="federated identity binding")
        except sqlite3.IntegrityError:
            raise access.AccessDenied("account or upstream subject already assigned") from None
        writes.audit(conn,"local-admin","federated-account-created",user_id)
    return {"user_id":user_id,"role":role,"login":"federated_only"}


class GatewayIdentity:
    def __init__(self,issuer,secret):
        self.issuer=validate_issuer(issuer)
        if not isinstance(secret,str) or not SECRET.fullmatch(secret):
            raise access.AccessDenied("invalid gateway authentication secret")
        self._secret=secret

    def principal(self,env):
        supplied=env.get("HTTP_X_CAEVAL_GATEWAY_SECRET","")
        issuer=env.get("HTTP_X_CAEVAL_ISSUER","")
        subject=env.get("HTTP_X_CAEVAL_SUBJECT","")
        if (not isinstance(supplied,str) or not SECRET.fullmatch(supplied)
                or not hmac.compare_digest(supplied,self._secret)
                or issuer!=self.issuer
                or env.get("HTTP_X_CAEVAL_ASSURANCE")!="institutional-mfa"):
            raise access.AccessDenied("approved gateway authentication required")
        return subject_hash(issuer,subject)

    def _account(self,conn,key):
        row=conn.execute("""SELECT u.id AS user_id,u.role FROM federated_identities f
             JOIN users u ON u.id=f.user_id
             WHERE f.issuer=? AND f.subject_hash=? AND u.enabled=1 AND u.role!='vendor'""",
             (self.issuer,key)).fetchone()
        if not row:
            raise access.AccessDenied("federated account not provisioned or disabled")
        return dict(row)

    def login(self,directory,env,previous=""):
        key=self.principal(env)
        now=int(time.time())
        token=secrets.token_urlsafe(32)
        digest=access._digest(token)
        with access.db(directory) as conn:
            conn.execute("BEGIN IMMEDIATE")
            actor=self._account(conn,key)
            access._delete_sessions(conn,"expires<=?",(now,))
            # Rotate only an earlier session belonging to this same principal.
            if isinstance(previous,str) and len(previous)==43 and previous.isascii():
                prior=access._digest(previous)
                if conn.execute("SELECT 1 FROM federated_sessions WHERE digest=? AND issuer=? AND subject_hash=?",
                                (prior,self.issuer,key)).fetchone():
                    access._delete_sessions(conn,"digest=?",(prior,))
            expected=(digest,actor["user_id"],secrets.token_urlsafe(32),now+MAX_SESSION)
            def verify_session():
                saved=conn.execute("SELECT digest,user_id,csrf,expires FROM sessions WHERE digest=?",
                                   (digest,)).fetchone()
                return saved is not None and tuple(saved)==expected
            writes.one(conn,"INSERT INTO sessions VALUES(?,?,?,?)",expected,verify_session,
                       label="federated session creation")
            identity=(digest,self.issuer,key)
            def verify_binding():
                saved=conn.execute("SELECT digest,issuer,subject_hash FROM federated_sessions WHERE digest=?",
                                   (digest,)).fetchone()
                return saved is not None and tuple(saved)==identity
            writes.one(conn,"INSERT INTO federated_sessions VALUES(?,?,?)",identity,verify_binding,
                       label="federated session binding")
            writes.audit(conn,actor["user_id"],"federated-login","")
        return token

    def _session(self,conn,key,token):
        if not isinstance(token,str) or len(token)!=43 or not token.isascii():
            raise access.AccessDenied("authentication required")
        actor=self._account(conn,key)
        row=conn.execute("""SELECT s.csrf FROM sessions s JOIN federated_sessions f
          ON s.digest=f.digest WHERE s.digest=? AND s.expires>? AND s.user_id=?
          AND f.issuer=? AND f.subject_hash=?""",
          (access._digest(token),int(time.time()),actor["user_id"],self.issuer,key)).fetchone()
        if not row:
            raise access.AccessDenied("authentication required")
        return {**actor,"csrf":row["csrf"]}

    def session(self,directory,env,token):
        key=self.principal(env)
        with access.db(directory) as conn:
            conn.execute("BEGIN")
            return self._session(conn,key,token)

    def logout(self,directory,env,token):
        key=self.principal(env)
        with access.db(directory) as conn:
            conn.execute("BEGIN IMMEDIATE")
            actor=self._session(conn,key,token)
            access._delete_sessions(conn,"digest=?",(access._digest(token),))
            writes.audit(conn,actor["user_id"],"federated-logout","")
