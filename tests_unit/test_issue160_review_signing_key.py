"""Run packet signing keys: exclusive creation and safe verification."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from caeval import review_packets as packets


class SigningKeyTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.path=self.root/packets.SECRET_FILE
        self.rows=[{"cell_id":"case-1"}]

    def issue(self):
        return packets.issue_packet(self.root,"run","manifest","reviewer",
                                    "blinded_adjudicator",self.rows,synthetic=True)

    def verify(self,packet):
        return packets.verify_packet(self.root,packet,"run","manifest",["case-1"],"reviewer")

    def test_existing_signing_key_is_reused_and_never_replaced(self):
        self.assertIsNone(packets.read_run_secret(self.root))
        first=self.issue()
        key=self.path.read_bytes()
        self.assertEqual(len(key),64)
        self.assertEqual(self.verify(first),[])
        self.assertEqual(self.verify(self.issue()),[])
        self.assertEqual(self.path.read_bytes(),key)
        if os.name=="posix":
            self.assertEqual(self.path.stat().st_mode&0o077,0)

    def test_concurrent_publication_reuses_winner(self):
        winner=b"1"*64
        def win(path,raw,*,prefix):
            path.write_bytes(winner)
            raise FileExistsError("another issuer won")
        with patch.object(packets,"publish_bytes",side_effect=win):
            first=self.issue()
        self.assertEqual(self.path.read_bytes(),winner)
        self.assertEqual(self.verify(first),[])

    def test_failed_publication_never_issues_packet(self):
        with patch.object(packets,"publish_bytes",side_effect=OSError("disk fault")):
            with self.assertRaises(OSError):
                self.issue()
        self.assertFalse(self.path.exists())

    def test_missing_and_invalid_key_verification_never_mints_replacement(self):
        first=self.issue()
        self.path.unlink()
        self.assertTrue(self.verify(first))
        self.assertFalse(self.path.exists())
        for raw in (b"",b"x"*(packets.MAX_SECRET_BYTES+1)):
            self.path.write_bytes(raw)
            self.assertTrue(self.verify(first))
            with self.assertRaises(packets.PacketError):
                self.issue()
            self.assertEqual(self.path.read_bytes(),raw)

    def test_key_symlink_and_hardlink_refused(self):
        first=self.issue()
        link=self.root/"linked"
        try:
            os.link(self.path,link)
        except (OSError,NotImplementedError):
            self.skipTest("hard links unavailable")
        self.assertTrue(self.verify(first))
        link.unlink()
        self.assertEqual(self.verify(first),[])
        self.path.rename(link)
        try:
            self.path.symlink_to(link)
        except (OSError,NotImplementedError):
            self.skipTest("symlinks unavailable")
        self.assertTrue(self.verify(first))
        with self.assertRaises(packets.PacketError):
            self.issue()

    @unittest.skipUnless(os.name=="posix" and hasattr(os,"mkfifo"),"POSIX FIFO required")
    def test_fifo_replacement_at_open_does_not_block(self):
        first=self.issue()
        original=os.open
        def replace(path,flags,*args):
            self.path.unlink()
            os.mkfifo(self.path,0o600)
            self.assertTrue(flags&os.O_NONBLOCK)
            return original(path,flags,*args)
        with patch.object(packets.os,"open",side_effect=replace):
            self.assertTrue(self.verify(first))

    def test_signed_field_types_and_unsigned_extensions_refused(self):
        first=self.issue()
        key=self.path.read_bytes()
        for changes in ({"synthetic":1},{"synthetic":"true"},{"reviewer_id":1},
                        {"clinical_credentials_verified":True}):
            with self.subTest(changes=changes):
                changed={**first,**changes}
                changed["signature"]=packets._sign(key,changed)
                self.assertTrue(self.verify(changed))
        self.assertEqual(self.verify(first),[])


if __name__=="__main__":
    unittest.main()
