"""Retention maintenance: explicit policy, holds, protected evidence and tombstones."""
import json
import time
import unittest
from unittest.mock import patch

from caeval import (institution_retention as retention, institution_access as access,
                    institution_fhir as fhir, institution_committee as committee,
                    fhir_readiness)
from tests_unit import test_fhir_readiness as fixtures


class RetentionTests(unittest.TestCase):
    setUp=fixtures.FhirBrowserTests.setUp
    request=fixtures.FhirBrowserTests.request
    post=fixtures.FhirBrowserTests.post
    fixture=fixtures.FhirBrowserTests.fixture

    def spec(self,**changes):
        return {"expired_session_grace_days":0,"failure_retention_days":1,
                "synthetic_fhir_retention_days":1,"hold_all":False,
                "synthetic_holds":[],"rationale":"Synthetic institutional policy",**changes}

    def approve(self,**changes):
        data=retention.view(self.root,self.actors["admin"])
        previous=data["current"]["id"] if data["current"] else None
        return retention.approve(self.root,self.actors["admin"],self.spec(**changes),previous,confirmed=True)

    def record(self,mode="exact"):
        doc=fixtures.exact(self.plan) if mode=="exact" else fhir_readiness.template(self.plan)
        ident=fhir.submit(self.root,self.actors["operator"],self.pid,doc,confirmed=True)
        with access.db(self.root) as conn:
            conn.execute("UPDATE audit SET at=? WHERE action=? AND object_id=?",
                         (int(time.time())-3*86400,fhir.EVENT,ident))
        return ident,doc

    def preview(self):
        return retention.preview(self.root,services_stopped=True)

    def apply(self,doc):
        return retention.apply(self.root,doc["as_of"],doc["digest"],services_stopped=True,confirmed=True)

    def test_browser_admin_policy_and_stale_revision(self):
        self.fixture()
        fields={"previous":"","expired_session_grace_days":"0","failure_retention_days":"1",
                "synthetic_fhir_retention_days":"","rationale":"Fixture policy","confirm":"yes"}
        self.assertEqual(self.request("operator","/retention")["status"],"403 Forbidden")
        self.assertEqual(self.request("admin","/retention")["status"],"200 OK")
        self.assertEqual(self.request("admin","/retention-policy","POST",fields)["status"],"403 Forbidden")
        self.assertEqual(self.post("operator","/retention-policy",fields)["status"],"403 Forbidden")
        self.assertEqual(self.post("admin","/retention-policy",fields)["status"],"303 See Other")
        self.assertEqual(self.post("admin","/retention-policy",fields)["status"],"403 Forbidden")
        self.assertIsNone(retention.view(self.root,self.actors["admin"])["current"]["policy"]["synthetic_fhir_retention_days"])

    def test_expired_records_only_and_tombstone(self):
        self.fixture()
        ident,doc=self.record()
        self.approve()
        now=int(time.time())
        with access.db(self.root) as conn:
            conn.execute("INSERT INTO sessions VALUES(?,?,?,?)",("expired","admin","fixture",now-100))
            conn.execute("INSERT INTO failures VALUES(?,?)",("old",now-3*86400))
            conn.execute("INSERT INTO failures VALUES(?,?)",("recent",now))
        preview=self.preview()
        self.assertEqual(preview["expired_sessions"],1)
        self.assertEqual(preview["obsolete_login_failures"],1)
        self.assertEqual([r["id"] for r in preview["synthetic_rehearsals_to_delete"]],[ident])
        with self.assertRaises(access.AccessDenied):
            retention.apply(self.root,preview["as_of"],"0"*64,services_stopped=True,confirmed=True)
        with self.assertRaises(access.AccessDenied):
            retention.apply(self.root,preview["as_of"],preview["digest"],services_stopped=True)
        result=self.apply(preview)
        self.assertEqual(result["synthetic_rehearsals_removed"],[ident])
        with access.db(self.root) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM sessions WHERE digest='expired'").fetchone()[0],0)
            self.assertEqual(conn.execute("SELECT count(*) FROM failures WHERE user_key='recent'").fetchone()[0],1)
            self.assertEqual(conn.execute("SELECT count(*) FROM synthetic_fhir_reports").fetchone()[0],0)
        self.assertEqual(access.session(self.root,self.tokens["admin"])["user_id"],"admin")
        rows=fhir.inventory(self.root,self.actors["observer"])
        self.assertEqual(rows[0]["state"],"deleted_under_retention_policy")
        self.assertNotIn("package",rows[0])
        for uid in ("operator","other"):
            with self.assertRaises(access.AccessDenied):
                fhir.submit(self.root,self.actors[uid],self.pid,doc,confirmed=True)

    def test_hold_and_snapshot_protection(self):
        self.fixture()
        held,_=self.record()
        self.approve(synthetic_holds=[held])
        self.assertEqual(self.preview()["held_rehearsals"],[held])
        self.approve(hold_all=True)
        self.assertTrue(self.preview()["hold_all"])
        self.assertFalse(self.preview()["synthetic_rehearsals_to_delete"])
        self.approve()
        committee.freeze(self.root,self.actors["admin"])
        doc=self.preview()
        self.assertEqual(doc["protected_rehearsals"],[held])
        self.assertFalse(doc["synthetic_rehearsals_to_delete"])
        self.apply(doc)
        self.assertEqual(fhir.detail(self.root,self.actors["admin"],held)["id"],held)

    def test_missing_audited_snapshot_blocks_maintenance(self):
        self.fixture()
        self.record()
        self.approve()
        committee.freeze(self.root,self.actors["admin"])
        with access.db(self.root) as conn:
            conn.execute("DELETE FROM committee_snapshots")
        with self.assertRaises(access.AccessDenied):
            self.preview()

    def test_export_protection_and_policy_drift(self):
        self.fixture()
        ident,_=self.record()
        self.approve()
        old=self.preview()
        access.event(self.root,"admin","synthetic-fhir-evidence-exported",ident)
        with self.assertRaises(access.AccessDenied):
            self.apply(old)
        self.assertEqual(self.preview()["protected_rehearsals"],[ident])
        old=self.preview()
        self.approve(hold_all=True)
        with self.assertRaises(access.AccessDenied):
            self.apply(old)
        with self.assertRaises(access.AccessDenied):
            retention.preview(self.root)


class TransactionalRetentionTests(unittest.TestCase):
    setUp=RetentionTests.setUp
    fixture=RetentionTests.fixture
    spec=RetentionTests.spec
    approve=RetentionTests.approve
    record=RetentionTests.record
    preview=RetentionTests.preview
    apply=RetentionTests.apply
    request=RetentionTests.request
    post=RetentionTests.post

    def test_native_audit_side_effect_rolls_back_all_maintenance(self):
        self.fixture()
        ident,_=self.record()
        self.approve()
        now=int(time.time())
        with access.db(self.root) as conn:
            conn.execute("INSERT INTO sessions VALUES(?,?,?,?)",("expired","admin","fixture",now-100))
            conn.execute("INSERT INTO failures VALUES(?,?)",("old",now-3*86400))
            conn.execute("""CREATE TRIGGER fixture_corrupt_native AFTER DELETE ON failures
              BEGIN INSERT INTO audit(at,actor,action,object_id,outcome)
              VALUES(1,'local-admin','protected-native-audit-freeze',
                     'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa','ok'); END""")
        doc=self.preview()
        with self.assertRaises(access.AccessDenied):
            self.apply(doc)
        with access.db(self.root) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM sessions WHERE digest='expired'").fetchone()[0],1)
            self.assertEqual(conn.execute("SELECT count(*) FROM failures WHERE user_key='old'").fetchone()[0],1)
            self.assertEqual(conn.execute("SELECT count(*) FROM synthetic_fhir_reports WHERE id=?",(ident,)).fetchone()[0],1)
            self.assertEqual(conn.execute("SELECT count(*) FROM synthetic_fhir_retention_tombstones").fetchone()[0],0)
            self.assertEqual(conn.execute("SELECT count(*) FROM audit WHERE action='retention-maintenance-applied'").fetchone()[0],0)
            self.assertEqual(conn.execute("SELECT count(*) FROM audit WHERE action='protected-native-audit-freeze'").fetchone()[0],0)
            conn.execute("DROP TRIGGER fixture_corrupt_native")
        self.assertEqual(self.apply(doc)["synthetic_rehearsals_removed"],[ident])

    def test_ignored_authentication_delete_cannot_report_success(self):
        self.fixture()
        self.approve()
        now=int(time.time())
        with access.db(self.root) as conn:
            conn.execute("INSERT INTO sessions VALUES(?,?,?,?)",("expired","admin","fixture",now-100))
            conn.execute("INSERT INTO failures VALUES(?,?)",("old",now-3*86400))
            conn.execute("""CREATE TRIGGER fixture_ignore_failure BEFORE DELETE ON failures
              BEGIN SELECT RAISE(IGNORE); END""")
        doc=self.preview()
        with self.assertRaisesRegex(access.AccessDenied,"obsolete login failure changed"):
            self.apply(doc)
        with access.db(self.root) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM sessions WHERE digest='expired'").fetchone()[0],1)
            self.assertEqual(conn.execute("SELECT count(*) FROM failures WHERE user_key='old'").fetchone()[0],1)
            conn.execute("DROP TRIGGER fixture_ignore_failure")
        self.assertEqual(self.apply(doc)["obsolete_login_failures_removed"],1)

    def test_new_export_reference_during_maintenance_is_rolled_back(self):
        self.fixture()
        ident,_=self.record()
        self.approve(synthetic_fhir_retention_days=None)
        now=int(time.time())
        with access.db(self.root) as conn:
            conn.execute("INSERT INTO failures VALUES(?,?)",("old",now-3*86400))
            conn.execute("""CREATE TRIGGER fixture_add_reference AFTER DELETE ON failures
              BEGIN INSERT INTO audit(at,actor,action,object_id,outcome)
              SELECT 1,'local-admin','synthetic-fhir-evidence-exported',id,'ok'
              FROM synthetic_fhir_reports; END""")
        doc=self.preview()
        with self.assertRaisesRegex(access.AccessDenied,"protected evidence changed"):
            self.apply(doc)
        with access.db(self.root) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM failures WHERE user_key='old'").fetchone()[0],1)
            self.assertEqual(conn.execute("SELECT count(*) FROM audit WHERE action='synthetic-fhir-evidence-exported' AND object_id=?",(ident,)).fetchone()[0],0)
            self.assertEqual(conn.execute("SELECT count(*) FROM synthetic_fhir_reports WHERE id=?",(ident,)).fetchone()[0],1)


class PolicyStorageTests(unittest.TestCase):
    setUp=RetentionTests.setUp
    fixture=RetentionTests.fixture
    spec=RetentionTests.spec
    approve=RetentionTests.approve
    preview=RetentionTests.preview
    request=RetentionTests.request
    post=RetentionTests.post

    def test_policy_replay_preserves_canonical_history_and_rejects_duplicate_keys(self):
        self.fixture()
        self.approve(rationale="Fictional ü policy")
        with access.db(self.root) as conn:
            original=conn.execute("SELECT payload FROM retention_policies").fetchone()[0]
            self.assertEqual(len(retention._policies(conn)),1)
            duplicate=original.replace('"hold_all":false','"hold_all":false,"hold_all":false')
            self.assertNotEqual(original,duplicate)
            self.assertEqual(json.loads(original),json.loads(duplicate))
            conn.execute("UPDATE retention_policies SET payload=?",(duplicate,))
        with self.assertRaises(access.AccessDenied):
            self.preview()
        with access.db(self.root) as conn:
            conn.execute("UPDATE retention_policies SET payload=?",(original,))
        self.assertEqual(len(retention.view(self.root,self.actors["admin"])["history"]),1)

    def test_invalid_storage_affinities_and_encoding_fail_closed(self):
        self.fixture()
        self.approve()
        with access.db(self.root) as conn:
            original=conn.execute("SELECT payload FROM retention_policies").fetchone()[0]
            for expression in ("X'FF'", "CAST(X'FF' AS TEXT)", "''", "'{'",
                               "CAST(zeroblob(40000) AS TEXT)"):
                conn.execute("UPDATE retention_policies SET payload="+expression)
                with self.assertRaises(access.AccessDenied):
                    retention._policies(conn)
            conn.execute("UPDATE retention_policies SET payload=?",(original,))
            self.assertEqual(len(retention._policies(conn)),1)

    def test_policy_replay_bounds_roster_before_decoding(self):
        self.fixture()
        self.approve()
        with access.db(self.root) as conn:
            for n in range(3):
                conn.execute("INSERT INTO retention_policies VALUES(?,?,?)",
                             ("x"+str(n),"bad",1000+n))
            with patch.object(retention,"MAX_POLICIES",2), patch.object(
                    retention,"_policy_record",side_effect=AssertionError("unexpected decode")):
                with self.assertRaisesRegex(access.AccessDenied,"inventory differs"):
                    retention._policies(conn)

    def test_new_policy_over_byte_limit_does_not_append_audit(self):
        self.fixture()
        with patch.object(retention,"MAX_POLICY_BYTES",10):
            with self.assertRaisesRegex(access.AccessDenied,"storage limit"):
                self.approve()
        with access.db(self.root) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM retention_policies").fetchone()[0],0)
            self.assertEqual(conn.execute("SELECT count(*) FROM audit WHERE action=?",
                                          (retention.EVENT,)).fetchone()[0],0)


class TombstoneIntegrityTests(unittest.TestCase):
    setUp=RetentionTests.setUp
    fixture=RetentionTests.fixture
    spec=RetentionTests.spec
    approve=RetentionTests.approve
    record=RetentionTests.record
    preview=RetentionTests.preview
    apply=RetentionTests.apply
    request=RetentionTests.request
    post=RetentionTests.post

    def deleted_fixture(self):
        self.fixture()
        ident,_=self.record()
        policy=self.approve()
        doc=self.preview()
        self.assertEqual(self.apply(doc)["synthetic_rehearsals_removed"],[ident])
        return ident,policy

    def test_old_deletion_is_replayed_against_historical_not_current_policy(self):
        ident,policy=self.deleted_fixture()
        later=self.approve(hold_all=True)
        self.assertNotEqual(policy,later)
        with access.db(self.root) as conn:
            rows=retention._tombstone_rows(conn)
            self.assertEqual(rows[0][:2],(ident,policy))
            self.assertEqual(retention.tombstones(conn)[0]["id"],ident)
            conn.execute("UPDATE synthetic_fhir_retention_tombstones SET policy_id=?",(later,))
            with self.assertRaisesRegex(access.AccessDenied,"historical approval"):
                retention.tombstones(conn)

    def test_malformed_tombstone_identifiers_and_integer_storage_refused(self):
        self.deleted_fixture()
        with access.db(self.root) as conn:
            original=retention._tombstone_rows(conn)[0]
            for field,value in (("plan_id","x"*65),("report_digest","g"*64),
                                ("policy_id",b"\xff"*64),("deleted_at","invalid"),
                                ("deleted_at",-1),("audit_seq","invalid")):
                conn.execute("SAVEPOINT mutate")
                try:
                    conn.execute("UPDATE synthetic_fhir_retention_tombstones SET "+field+"=?",(value,))
                    with self.assertRaises(access.AccessDenied):
                        retention.tombstones(conn)
                finally:
                    conn.execute("ROLLBACK TO mutate")
                    conn.execute("RELEASE mutate")
                self.assertEqual(retention._tombstone_rows(conn),[original])

    def test_deletion_audit_actor_or_original_event_tampering_refused(self):
        ident,_=self.deleted_fixture()
        with access.db(self.root) as conn:
            conn.execute("SAVEPOINT mutate")
            conn.execute("UPDATE audit SET actor='admin' WHERE action='synthetic-fhir-retention-deleted'")
            with self.assertRaisesRegex(access.AccessDenied,"ledger integrity mismatch"):
                retention.tombstones(conn)
            conn.execute("ROLLBACK TO mutate")
            conn.execute("RELEASE mutate")
            conn.execute("DELETE FROM audit WHERE action=? AND object_id=?",(fhir.EVENT,ident))
            with self.assertRaisesRegex(access.AccessDenied,"preceding original"):
                retention.tombstones(conn)

    def test_old_tombstone_digest_side_effect_rolls_back_authentication_deletion(self):
        ident,_=self.deleted_fixture()
        now=int(time.time())
        with access.db(self.root) as conn:
            original=retention._tombstone_rows(conn)[0]
            conn.execute("INSERT INTO failures VALUES(?,?)",("old",now-3*86400))
            conn.execute("""CREATE TRIGGER fixture_alter_old_tombstone AFTER DELETE ON failures
              BEGIN UPDATE synthetic_fhir_retention_tombstones SET report_digest=
                'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb'; END""")
        doc=self.preview()
        with self.assertRaisesRegex(access.AccessDenied,"protected evidence changed"):
            self.apply(doc)
        with access.db(self.root) as conn:
            self.assertEqual(retention._tombstone_rows(conn),[original])
            self.assertEqual(conn.execute("SELECT count(*) FROM failures WHERE user_key='old'").fetchone()[0],1)
            conn.execute("DROP TRIGGER fixture_alter_old_tombstone")
        self.assertEqual(self.apply(doc)["obsolete_login_failures_removed"],1)

    def test_new_tombstone_digest_side_effect_rolls_back_synthetic_deletion(self):
        self.fixture()
        ident,_=self.record()
        self.approve()
        with access.db(self.root) as conn:
            conn.execute("""CREATE TRIGGER fixture_alter_new_tombstone
              AFTER INSERT ON synthetic_fhir_retention_tombstones
              BEGIN UPDATE synthetic_fhir_retention_tombstones SET report_digest=
                'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb'
                WHERE id=NEW.id; END""")
        doc=self.preview()
        with self.assertRaisesRegex(access.AccessDenied,"protected evidence changed"):
            self.apply(doc)
        with access.db(self.root) as conn:
            self.assertEqual(retention.tombstones(conn),[])
            self.assertEqual(conn.execute("SELECT count(*) FROM synthetic_fhir_reports WHERE id=?",(ident,)).fetchone()[0],1)
            conn.execute("DROP TRIGGER fixture_alter_new_tombstone")
        self.assertEqual(self.apply(doc)["synthetic_rehearsals_removed"],[ident])


class MaintenanceWriteBoundaryTests(unittest.TestCase):
    setUp=RetentionTests.setUp
    fixture=RetentionTests.fixture
    spec=RetentionTests.spec
    approve=RetentionTests.approve
    record=RetentionTests.record
    preview=RetentionTests.preview
    apply=RetentionTests.apply
    request=RetentionTests.request
    post=RetentionTests.post

    def seed_auth(self):
        self.fixture()
        self.approve(synthetic_fhir_retention_days=None)
        now=int(time.time())
        with access.db(self.root) as conn:
            conn.execute("INSERT INTO sessions VALUES(?,?,?,?)",("expired","admin","fixture",now-100))
            conn.execute("INSERT INTO failures VALUES(?,?)",("old",now-3*86400))
            conn.execute("INSERT INTO failures VALUES(?,?)",("recent",now))
        return self.preview()

    def test_exact_native_federated_session_cascade_is_allowed(self):
        self.seed_auth()
        now=int(time.time())
        with access.db(self.root) as conn:
            conn.execute("INSERT INTO federated_identities VALUES(?,?,?)",
                         ("fixture-issuer","a"*64,"other"))
            conn.execute("INSERT INTO sessions VALUES(?,?,?,?)",
                         ("federated-expired","other","fixture",now-100))
            conn.execute("INSERT INTO sessions VALUES(?,?,?,?)",
                         ("federated-active","other","fixture",now+1000))
            conn.executemany("INSERT INTO federated_sessions VALUES(?,?,?)",
                             [(digest,"fixture-issuer","a"*64) for digest in
                              ("federated-expired","federated-active")])
        doc=self.preview()
        self.assertEqual(doc["expired_sessions"],2)
        result=self.apply(doc)
        self.assertEqual(result["expired_sessions_removed"],2)
        self.assertEqual(result["obsolete_login_failures_removed"],1)
        with access.db(self.root) as conn:
            self.assertEqual([r[0] for r in conn.execute(
                "SELECT digest FROM federated_sessions")],["federated-active"])
            self.assertEqual(conn.execute("SELECT count(*) FROM federated_identities").fetchone()[0],1)
            self.assertEqual(conn.execute("SELECT count(*) FROM sessions WHERE digest='federated-active'").fetchone()[0],1)

    def test_unrelated_authentication_write_is_refused_and_rolled_back(self):
        doc=self.seed_auth()
        with access.db(self.root) as conn:
            conn.execute("""CREATE TRIGGER fixture_delete_recent AFTER DELETE ON failures
              WHEN OLD.user_key='old' BEGIN DELETE FROM failures WHERE user_key='recent'; END""")
        with self.assertRaisesRegex(access.AccessDenied,"unexpected database writes"):
            self.apply(doc)
        with access.db(self.root) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM sessions WHERE digest='expired'").fetchone()[0],1)
            self.assertEqual(conn.execute("SELECT count(*) FROM failures WHERE user_key IN ('recent','old')").fetchone()[0],2)
            conn.execute("DROP TRIGGER fixture_delete_recent")
        self.assertEqual(self.apply(doc)["obsolete_login_failures_removed"],1)

    def test_unrelated_account_mutation_is_refused_and_rolled_back(self):
        doc=self.seed_auth()
        with access.db(self.root) as conn:
            conn.execute("""CREATE TRIGGER fixture_disable_account AFTER DELETE ON failures
              BEGIN UPDATE users SET enabled=0 WHERE id='other'; END""")
        with self.assertRaisesRegex(access.AccessDenied,"unexpected database writes"):
            self.apply(doc)
        with access.db(self.root) as conn:
            self.assertEqual(conn.execute("SELECT enabled FROM users WHERE id='other'").fetchone()[0],1)
            self.assertEqual(conn.execute("SELECT count(*) FROM failures WHERE user_key='old'").fetchone()[0],1)

    def test_ignored_maintenance_audit_append_refuses_success(self):
        doc=self.seed_auth()
        with access.db(self.root) as conn:
            conn.execute("""CREATE TRIGGER fixture_ignore_audit BEFORE INSERT ON audit
              WHEN NEW.action='retention-maintenance-applied'
              BEGIN SELECT RAISE(IGNORE); END""")
        with self.assertRaisesRegex(access.AccessDenied,"audit append differs"):
            self.apply(doc)
        with access.db(self.root) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM sessions WHERE digest='expired'").fetchone()[0],1)
            self.assertEqual(conn.execute("SELECT count(*) FROM failures WHERE user_key='old'").fetchone()[0],1)
            conn.execute("DROP TRIGGER fixture_ignore_audit")
        self.assertEqual(self.apply(doc)["expired_sessions_removed"],1)

    def test_noop_maintenance_still_appends_one_audit(self):
        self.fixture()
        self.approve(hold_all=True)
        doc=self.preview()
        with access.db(self.root) as conn:
            before=conn.execute("SELECT count(*) FROM audit").fetchone()[0]
        result=self.apply(doc)
        self.assertEqual(result["expired_sessions_removed"],0)
        self.assertEqual(result["obsolete_login_failures_removed"],0)
        self.assertEqual(result["synthetic_rehearsals_removed"],[])
        with access.db(self.root) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM audit").fetchone()[0],before+1)
            self.assertEqual(conn.execute("SELECT object_id FROM audit WHERE action='retention-maintenance-applied'").fetchone()[0],doc["digest"])


if __name__=="__main__":
    unittest.main()
