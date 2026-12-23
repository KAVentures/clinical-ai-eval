"""Direct SQLite fault tests for shared native evidence storage."""
import json
import sqlite3
import unittest
from unittest.mock import patch

from caeval import institution_native_storage as native, institution_access as access


class NativeLedgerTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory=sqlite3.Row
        self.db.executescript("""CREATE TABLE audit(seq INTEGER PRIMARY KEY AUTOINCREMENT,
            actor TEXT,action TEXT,object_id TEXT,outcome TEXT);
            CREATE TABLE evidence(id TEXT PRIMARY KEY,payload TEXT NOT NULL,digest TEXT NOT NULL,
            actor TEXT NOT NULL,audit_seq INTEGER NOT NULL UNIQUE);
            CREATE TABLE unrelated(id INTEGER PRIMARY KEY,flag INTEGER);
            INSERT INTO unrelated VALUES(1,0);""")
        self.ledger=native.Ledger({"evidence":("id","payload","digest","actor","audit_seq")},"fixture")

    def commit(self,ident="a",raw='{"decision_grade":false}'):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            seq=native.writes.audit(self.db,"admin","event",ident+":digest",
                append=lambda:self.db.execute("INSERT INTO audit(actor,action,object_id,outcome) VALUES(?,?,?,?)",
                                               ("admin","event",ident+":digest","ok")))
            self.ledger.insert(self.db,"evidence",(ident,raw,"digest","admin",seq))

    def test_exact_record_and_audit_round_trip(self):
        self.commit()
        self.ledger.inventory(self.db,"evidence","event",("id","digest"),1)
        row=self.ledger.single(self.db,"evidence","a")
        self.assertEqual(self.ledger.payload(row["payload"]),{"decision_grade":False})
        self.assertEqual(row["actor"],"admin")
        self.assertIsNone(self.ledger.single(self.db,"evidence","missing"))
        for invalid in (None,"",False,b"a","x"*(native.MAX_METADATA_BYTES+1)):
            with self.subTest(invalid=invalid):
                with self.assertRaises(access.AccessDenied):
                    self.ledger.single(self.db,"evidence",invalid)
        self.assertEqual(len(self.ledger.rows(self.db,"evidence",1)),1)

    def test_ignored_insert_mutated_row_and_unrelated_mutation_roll_back(self):
        for clause in (
            "BEFORE INSERT ON evidence BEGIN SELECT RAISE(IGNORE);",
            "AFTER INSERT ON evidence BEGIN UPDATE evidence SET actor='changed' WHERE id=NEW.id;",
            "AFTER INSERT ON evidence BEGIN UPDATE unrelated SET flag=1;",
            "BEFORE INSERT ON audit BEGIN SELECT RAISE(IGNORE);",
        ):
            with self.subTest(clause=clause):
                self.db.execute("CREATE TRIGGER fault "+clause+" END")
                with self.assertRaises(access.AccessDenied):
                    self.commit()
                self.assertEqual(self.db.execute("SELECT count(*) FROM evidence").fetchone()[0],0)
                self.assertEqual(self.db.execute("SELECT count(*) FROM audit").fetchone()[0],0)
                self.assertEqual(self.db.execute("SELECT flag FROM unrelated").fetchone()[0],0)
                self.db.execute("DROP TRIGGER fault")
        self.commit()

    def test_payload_types_bounds_duplicate_keys_and_nonfinite_refused(self):
        self.commit()
        for raw in (b"\xff",'[]','{"a":1,"a":1}','{"a":1e999}',"x"*65):
            with self.subTest(raw=raw):
                with self.db:
                    self.db.execute("UPDATE evidence SET payload=?",(raw,))
                with patch.object(native.d,"MAX_FILE",64):
                    row=self.ledger.single(self.db,"evidence","a")
                    with self.assertRaises(access.AccessDenied):
                        self.ledger.payload(row["payload"])
        with self.db:
            self.db.execute("UPDATE evidence SET payload=?",(json.dumps({"valid":True}),))
        self.assertEqual(self.ledger.payload(self.ledger.single(self.db,"evidence","a")["payload"]),{"valid":True})

    def test_metadata_projection_never_returns_unbounded_or_blob_actor(self):
        self.commit()
        for actor in (b"admin","x"*(native.MAX_METADATA_BYTES+1),""):
            with self.subTest(actor=actor):
                with self.db:
                    self.db.execute("UPDATE evidence SET actor=?",(actor,))
                with self.assertRaises(access.AccessDenied):
                    self.ledger.single(self.db,"evidence","a")
                with self.assertRaises(access.AccessDenied):
                    self.ledger.inventory(self.db,"evidence","event",("id","digest"),1)

    def test_row_and_aggregate_limits_and_inventories(self):
        self.commit("a")
        self.commit("b")
        with self.assertRaises(access.AccessDenied):
            self.ledger.rows(self.db,"evidence",1)
        with self.assertRaises(access.AccessDenied):
            self.ledger.inventory(self.db,"evidence","event",("id","digest"),1)
        with patch.object(native,"MAX_SNAPSHOT_BYTES",30):
            with self.assertRaisesRegex(access.AccessDenied,"aggregate payload"):
                self.ledger.rows(self.db,"evidence",2)
        self.ledger.inventory(self.db,"evidence","event",("id","digest"),2)
        with self.db:
            self.db.execute("DELETE FROM audit WHERE seq=1")
        with self.assertRaises(access.AccessDenied):
            self.ledger.inventory(self.db,"evidence","event",("id","digest"),2)

    def test_secondary_lookup_cannot_become_whole_inventory_scan(self):
        self.commit("a")
        self.commit("b")
        self.assertEqual(self.ledger.single(self.db,"evidence","a",secondary=("actor","admin"))["id"],"a")
        self.assertIsNone(self.ledger.single(self.db,"evidence","a",secondary=("actor","other")))
        for invalid in (("payload","{}"),("audit_seq","1"),("id","a"),("actor",None),
                        ("actor",""),("actor) OR 1=1 --","admin")):
            with self.subTest(invalid=invalid):
                with self.assertRaises(access.AccessDenied):
                    self.ledger.single(self.db,"evidence","a",secondary=invalid)
        with self.assertRaises(access.AccessDenied):
            self.ledger.rows(self.db,"evidence",2,secondary=("actor","admin"))

    def test_unknown_table_projection_and_nontransactional_write_refused(self):
        with self.assertRaises(access.AccessDenied):
            self.ledger.rows(self.db,"unrelated",1)
        with self.assertRaises(access.AccessDenied):
            self.ledger.inventory(self.db,"evidence","event",("payload",),1)
        with self.assertRaises(access.AccessDenied):
            self.ledger.insert(self.db,"evidence",("a","{}","digest","admin",1))
        self.assertEqual(self.db.execute("SELECT count(*) FROM evidence").fetchone()[0],0)


if __name__=="__main__":
    unittest.main()
