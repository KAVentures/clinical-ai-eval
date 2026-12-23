"""Offline workspace checkpoint and recovery, no clinical claim elevation."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from caeval import buyer_agent as buyer, buyer_plan, institution_access as access
from caeval import institution_backup as backup, procurement_workflow as procurement


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name)
        self.root=self.base/"workspace"
        buyer.init(self.root,"Test hospital","Decision support","ED","SE")
        buyer.add_vendor(self.root,"candidate","Candidate")
        self.doc=self.base/"evidence.txt"
        self.doc.write_text("Synthetic evidence")
        self.evidence=buyer.add_evidence(self.root,"candidate","security",str(self.doc))
        self.destination=self.base/"checkpoint"
        self.restored=self.base/"restored"

    def create(self):
        return backup.create(self.root,self.destination,services_stopped=True)

    def test_roundtrip_and_session_revocation(self):
        access.provision(self.root,"operator","operator","Synthetic test password!")
        old=access.login(self.root,"operator","Synthetic test password!")
        out=self.create()
        self.assertEqual(out,backup.check(self.destination))
        self.assertEqual(out["integrity"],"verified")
        result=backup.restore(self.destination,self.restored,services_stopped=True)
        self.assertTrue(result["sessions_revoked"])
        self.assertFalse(result["decision_grade"])
        self.assertEqual(buyer.load(self.root),buyer.load(self.restored))
        self.assertEqual(buyer.status(self.restored)["vendors"][0]["documents"][0]["integrity"],"intact")
        with self.assertRaises(access.AccessDenied):
            access.session(self.restored,old)
        new=access.login(self.restored,"operator","Synthetic test password!")
        self.assertEqual(access.session(self.restored,new)["user_id"],"operator")
        # Backup remains immutable, and the original service's session is not revoked.
        self.assertEqual(backup.check(self.destination),out)
        self.assertEqual(access.session(self.root,old)["user_id"],"operator")

    def test_explicit_confirmation_and_no_overwrite(self):
        with self.assertRaises(buyer.BuyerError):
            backup.create(self.root,self.destination)
        self.assertFalse(self.destination.exists())
        with self.assertRaises(buyer.BuyerError):
            backup.create(self.root,self.root/"inside",services_stopped=True)
        self.create()
        with self.assertRaises(FileExistsError):
            self.create()
        with self.assertRaises(buyer.BuyerError):
            backup.restore(self.destination,self.restored)
        self.restored.mkdir()
        with self.assertRaises(FileExistsError):
            backup.restore(self.destination,self.restored,services_stopped=True)

    def test_tampered_content_and_inventory_rejected(self):
        self.create()
        data=self.destination/"workspace"/"buyer.json"
        data.write_text("{}")
        with self.assertRaises(buyer.BuyerError):
            backup.check(self.destination)
        with self.assertRaises(buyer.BuyerError):
            backup.restore(self.destination,self.restored,services_stopped=True)
        self.assertFalse(self.restored.exists())

    def test_rehashed_traversal_manifest_rejected(self):
        self.create()
        path=self.destination/backup.MANIFEST
        doc=json.loads(path.read_text())
        doc["files"]["../outside"]={"bytes":0,"sha256":"0"*64}
        doc["backup_id"]=buyer_plan._digest({k:v for k,v in doc.items() if k!="backup_id"})
        path.write_text(json.dumps(doc))
        with self.assertRaises(buyer.BuyerError):
            backup.check(self.destination)

    def test_running_jobs_block_backup(self):
        p=self.root/"evaluation-jobs"
        p.mkdir()
        conn=sqlite3.connect(p/"jobs.sqlite3")
        try:
            conn.execute("CREATE TABLE jobs(status TEXT)")
            conn.execute("INSERT INTO jobs VALUES('running')")
            conn.commit()
        finally:
            conn.close()
        with self.assertRaises(buyer.BuyerError):
            self.create()
        self.assertFalse(self.destination.exists())

    def test_links_and_transient_files_refused(self):
        p=self.root/"link"
        try:
            p.symlink_to(self.doc)
        except (OSError,NotImplementedError):
            self.skipTest("symlinks unavailable")
        with self.assertRaises(buyer.BuyerError):
            self.create()
        p.unlink()
        (self.root/"orphan.sqlite3-wal").write_bytes(b"stale")
        with self.assertRaises(buyer.BuyerError):
            self.create()

    def test_relocate_internal_package_reference_without_touching_original(self):
        study=self.root/"assessment"
        st=procurement.init(study,"Study",["missing_information"],{"content_hash":"pack"},
                "panel.toml",[{"hazard_id":"h","acceptance_criterion":{"metric":"unsafe_overconfident","operator":"<=","threshold":0.1}}])
        procurement.add_vendor(study,"candidate",{"name":"Candidate","version":"1"},"Product A")
        pkg=study/"packages"/"run"
        pkg.mkdir(parents=True)
        state=procurement.load(study)
        state["results"]={"candidate":{"missing_information":{"ingestion":"verified_package","package":{"workspace":str(pkg)}}}}
        procurement.save(study,state)
        out=self.create()
        backup.restore(self.destination,self.restored,services_stopped=True)
        new=procurement.load(self.restored/"assessment")
        self.assertEqual(new["results"]["candidate"]["missing_information"]["package"]["workspace"],"assessment/packages/run")
        self.assertEqual(procurement.load(study),state)
        self.assertEqual(backup.check(self.destination),out)

    def test_external_package_refused(self):
        study=self.root/"assessment"
        procurement.init(study,"Study",["missing_information"],{"content_hash":"pack"},"panel.toml",[{"hazard_id":"h","acceptance_criterion":{"metric":"unsafe_overconfident","operator":"<=","threshold":0.1}}])
        procurement.add_vendor(study,"candidate",{"name":"Candidate","version":"1"},"Product A")
        state=procurement.load(study)
        state["results"]={"candidate":{"missing_information":{"ingestion":"verified_package","package":{"workspace":str(self.base)}}}}
        procurement.save(study,state)
        with self.assertRaises(buyer.BuyerError):
            self.create()


class RestoreAuthorityTests(unittest.TestCase):
    setUp=BackupTests.setUp
    create=BackupTests.create
    def test_ignored_session_revocation_prevents_restore_publication(self):
        access.provision(self.root,"operator","operator","Synthetic test password!")
        old=access.login(self.root,"operator","Synthetic test password!")
        with access.db(self.root) as conn:
            conn.execute("""CREATE TRIGGER fixture_preserve_session BEFORE DELETE ON sessions
              BEGIN SELECT RAISE(IGNORE); END""")
        out=self.create()
        with self.assertRaisesRegex(buyer.BuyerError,"restored sessions remain"):
            backup.restore(self.destination,self.restored,services_stopped=True,
                           expected_backup_id=out["backup_id"])
        self.assertFalse(self.restored.exists())
        self.assertEqual(backup.check(self.destination),out)
        self.assertEqual(access.session(self.root,old)["user_id"],"operator")

    def test_ignored_restore_audit_prevents_publication(self):
        access.provision(self.root,"operator","operator","Synthetic test password!")
        old=access.login(self.root,"operator","Synthetic test password!")
        with access.db(self.root) as conn:
            conn.execute("""CREATE TRIGGER fixture_ignore_restore_audit BEFORE INSERT ON audit
              WHEN NEW.action='workspace-restored' BEGIN SELECT RAISE(IGNORE); END""")
        out=self.create()
        with self.assertRaisesRegex(buyer.BuyerError,"restore audit append"):
            backup.restore(self.destination,self.restored,services_stopped=True)
        self.assertFalse(self.restored.exists())
        self.assertEqual(backup.check(self.destination),out)
        self.assertEqual(access.session(self.root,old)["user_id"],"operator")

    def test_ignored_evaluator_service_grant_revocation_prevents_publication(self):
        from caeval import evaluator_service
        access.provision(self.root,"operator","operator","Synthetic test password!")
        with access.db(self.root) as conn:
            evaluator_service._schema(conn)
            conn.execute("INSERT INTO evaluator_service_grants VALUES(?,?,?,?,?,?)",
                         ("a"*64,"b"*64,"operator","c"*64,9999999999,0))
            conn.execute("""CREATE TRIGGER fixture_preserve_evaluator_grant
              BEFORE UPDATE OF revoked ON evaluator_service_grants
              BEGIN SELECT RAISE(IGNORE); END""")
        out=self.create()
        with self.assertRaisesRegex(buyer.BuyerError,"evaluator service grants remain"):
            backup.restore(self.destination,self.restored,services_stopped=True)
        self.assertFalse(self.restored.exists())
        self.assertEqual(backup.check(self.destination),out)
        with access.db(self.root) as conn:
            self.assertEqual(conn.execute("SELECT revoked FROM evaluator_service_grants").fetchone()[0],0)


    def test_revocation_cannot_discard_grant_history(self):
        from caeval import agent_grants
        access.provision(self.root,"operator","operator","Synthetic test password!")
        with access.db(self.root) as conn:
            agent_grants._schema(conn)
            conn.execute("INSERT INTO agent_grants VALUES(?,?,?,?,?,?,?,?,?)",
                         ("a"*64,"b"*64,"operator","[]","c"*64,"d"*64,9999999999,1,0))
            conn.execute("""CREATE TRIGGER fixture_delete_revoked_grant
              AFTER UPDATE OF revoked ON agent_grants
              WHEN NEW.revoked=1 BEGIN DELETE FROM agent_grants WHERE id=NEW.id; END""")
        out=self.create()
        with self.assertRaisesRegex(buyer.BuyerError,"unexpected database writes"):
            backup.restore(self.destination,self.restored,services_stopped=True)
        self.assertFalse(self.restored.exists())
        self.assertEqual(backup.check(self.destination),out)
        with access.db(self.root) as conn:
            self.assertEqual(conn.execute("SELECT id,revoked FROM agent_grants").fetchone()[0],"a"*64)
            self.assertEqual(conn.execute("SELECT revoked FROM agent_grants").fetchone()[0],0)

    def test_revocation_cannot_disable_unrelated_account(self):
        access.provision(self.root,"operator","operator","Synthetic test password!")
        old=access.login(self.root,"operator","Synthetic test password!")
        with access.db(self.root) as conn:
            conn.execute("""CREATE TRIGGER fixture_disable_account_after_session_delete
              AFTER DELETE ON sessions BEGIN UPDATE users SET enabled=0 WHERE id=OLD.user_id; END""")
        out=self.create()
        with self.assertRaisesRegex(buyer.BuyerError,"unexpected database writes"):
            backup.restore(self.destination,self.restored,services_stopped=True)
        self.assertFalse(self.restored.exists())
        self.assertEqual(backup.check(self.destination),out)
        self.assertEqual(access.session(self.root,old)["user_id"],"operator")

    def test_legitimate_session_cascade_and_grant_history_are_preserved(self):
        from caeval import agent_grants,evaluator_service
        access.provision(self.root,"operator","operator","Synthetic test password!")
        with access.db(self.root) as conn:
            agent_grants._schema(conn)
            evaluator_service._schema(conn)
            conn.execute("INSERT INTO federated_identities VALUES(?,?,?)",
                         ("fixture-issuer","a"*64,"operator"))
            conn.execute("INSERT INTO sessions VALUES(?,?,?,?)",
                         ("session-fixture","operator","csrf-fixture",9999999999))
            conn.execute("INSERT INTO federated_sessions VALUES(?,?,?)",
                         ("session-fixture","fixture-issuer","a"*64))
            for n,flag in (("a",0),("b",1)):
                conn.execute("INSERT INTO agent_grants VALUES(?,?,?,?,?,?,?,?,?)",
                             (n*64,n*64,"operator","[]","c"*64,"d"*64,9999999999,1,flag))
                conn.execute("INSERT INTO evaluator_service_grants VALUES(?,?,?,?,?,?)",
                             (n*64,n*64,"operator","c"*64,9999999999,flag))
        out=self.create()
        result=backup.restore(self.destination,self.restored,services_stopped=True)
        self.assertTrue(result["sessions_revoked"])
        self.assertTrue(result["agent_grants_revoked"])
        self.assertTrue(result["evaluator_service_grants_revoked"])
        with access.db(self.restored) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM sessions").fetchone()[0],0)
            self.assertEqual(conn.execute("SELECT count(*) FROM federated_sessions").fetchone()[0],0)
            self.assertEqual(conn.execute("SELECT count(*) FROM federated_identities").fetchone()[0],1)
            for table in ("agent_grants","evaluator_service_grants"):
                self.assertEqual([tuple(r) for r in conn.execute(
                    "SELECT id,revoked FROM "+table+" ORDER BY id")],[("a"*64,1),("b"*64,1)])
            self.assertEqual([r[0] for r in conn.execute(
                "SELECT object_id FROM audit WHERE action='evaluator-service-grant-revoked'")],["a"*64])
        self.assertEqual(backup.check(self.destination),out)


class RestoreAuthorityPredicateTests(unittest.TestCase):
    def setUp(self):
        self.conn=sqlite3.connect(":memory:")
        self.addCleanup(self.conn.close)
        self.conn.execute("PRAGMA foreign_keys=ON")

    def test_each_promised_authority_check_refuses_an_active_record(self):
        # Minimal SQL fixtures exercise the fixed predicates only, not the
        # complete canonical grant issuance or institutional workflows.
        cases=(
            ("sessions","digest TEXT",("fixture",),"restored sessions remain"),
            ("federated_sessions","digest TEXT",("fixture",),"federated sessions remain"),
            ("agent_grants","revoked INTEGER",(0,),"agent grants remain"),
            ("evaluator_service_grants","revoked INTEGER",(0,),"evaluator service grants remain"),
            ("lifecycle_ingestion_grants","revoked_seq INTEGER",(None,),"ingestion grants remain"),
            ("monitoring_schedules","enabled INTEGER",(1,),"schedules remain enabled"),
            ("research_collections","state TEXT",("queued",),"collections remain active"),
        )
        for table,columns,values,message in cases:
            with self.subTest(table=table):
                self.conn.execute("CREATE TABLE "+table+"("+columns+")")
                self.conn.execute("INSERT INTO "+table+" VALUES(?)",values)
                with self.assertRaisesRegex(buyer.BuyerError,message):
                    backup._verify_restored_authority(self.conn,{table},[])
                self.conn.execute("DELETE FROM "+table)
                backup._verify_restored_authority(self.conn,{table},[])
                self.conn.execute("DROP TABLE "+table)

    def test_retained_inactive_grants_and_terminal_collections_are_accepted(self):
        schemas=(("agent_grants","revoked INTEGER",1),
                 ("evaluator_service_grants","revoked INTEGER",1),
                 ("lifecycle_ingestion_grants","revoked_seq INTEGER",5),
                 ("monitoring_schedules","enabled INTEGER",0),
                 ("research_collections","state TEXT","cancelled"))
        for table,columns,value in schemas:
            self.conn.execute("CREATE TABLE "+table+"("+columns+")")
            self.conn.execute("INSERT INTO "+table+" VALUES(?)",(value,))
        self.conn.execute("CREATE TABLE research_studies(id TEXT PRIMARY KEY,state TEXT)")
        self.conn.execute("INSERT INTO research_studies VALUES('fixture','collection_cancelled')")
        tables={x[0] for x in schemas}
        backup._verify_restored_authority(self.conn,tables,["fixture"])
        self.conn.execute("UPDATE research_studies SET state='ready'")
        with self.assertRaisesRegex(buyer.BuyerError,"study was not cancelled"):
            backup._verify_restored_authority(self.conn,tables,["fixture"])

    def test_malformed_revocation_flags_are_not_accepted(self):
        self.conn.execute("CREATE TABLE agent_grants(revoked INTEGER)")
        for value in (None,2,-1,"invalid",b"1"):
            with self.subTest(value=value):
                self.conn.execute("DELETE FROM agent_grants")
                self.conn.execute("INSERT INTO agent_grants VALUES(?)",(value,))
                with self.assertRaisesRegex(buyer.BuyerError,"agent grants remain"):
                    backup._verify_restored_authority(self.conn,{"agent_grants"},[])


if __name__=="__main__":
    unittest.main()
