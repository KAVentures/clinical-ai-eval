"""Independent backup pinning and fail-closed native recovery tests."""
import json
import os

import pytest

from caeval import buyer_agent as buyer, buyer_plan
from caeval import institution_backup as backup
from caeval import institution_access as access


@pytest.fixture
def prepared(tmp_path):
    root=tmp_path/"workspace"
    buyer.init(root,"Synthetic hospital","Review","ED","SE")
    buyer.add_vendor(root,"candidate","Candidate")
    access.provision(root,"operator","operator","Synthetic test password!")
    dest=tmp_path/"backup"
    report=backup.create(root,dest,services_stopped=True)
    return root,dest,report,tmp_path/"restored"


def reseal(path, mutate):
    manifest=path/backup.MANIFEST
    doc=json.loads(manifest.read_text())
    mutate(doc)
    doc["backup_id"]=buyer_plan._digest({k:v for k,v in doc.items() if k!="backup_id"})
    manifest.write_text(json.dumps(doc))
    return doc["backup_id"]


def test_pinned_check_and_restore_preserve_native_checkpoint(prepared):
    root,dest,report,restored=prepared
    pin=report["backup_id"]
    assert backup.check(dest,expected_backup_id=pin)==report
    before=backup._sqlite_check(root)
    assert before is not None
    outcome=backup.restore(dest,restored,services_stopped=True,expected_backup_id=pin)
    assert outcome["backup_id"]==pin
    assert backup._sqlite_check(restored)==before
    assert backup.check(dest,expected_backup_id=pin)==report


@pytest.mark.parametrize("bad",["0"*64,"F"*64,"f"*63,"f"*65,"",1,True,{},[]])
def test_wrong_or_invalid_pin_never_publishes_restore(prepared,bad):
    _,dest,_,restored=prepared
    with pytest.raises(buyer.BuyerError):
        backup.check(dest,expected_backup_id=bad)
    with pytest.raises(buyer.BuyerError):
        backup.restore(dest,restored,services_stopped=True,expected_backup_id=bad)
    assert not restored.exists()


def test_resealed_manifest_cannot_replace_independent_pin(prepared,tmp_path):
    _,dest,report,restored=prepared
    new_id=reseal(dest,lambda d:d.update(source_root=str(tmp_path/"alternate")))
    assert new_id!=report["backup_id"]
    assert backup.check(dest)["backup_id"]==new_id
    with pytest.raises(buyer.BuyerError):
        backup.check(dest,expected_backup_id=report["backup_id"])
    with pytest.raises(buyer.BuyerError):
        backup.restore(dest,restored,services_stopped=True,
                       expected_backup_id=report["backup_id"])
    assert not restored.exists()


@pytest.mark.parametrize("value",[{},[],1,True,None,"../outside","a//b"])
def test_malformed_directory_entries_raise_buyer_error(prepared,value):
    _,dest,_,_=prepared
    reseal(dest,lambda d:d["directories"].append(value))
    with pytest.raises(buyer.BuyerError):
        backup.check(dest)


@pytest.mark.parametrize("kind",["overlap","missing-parent","file-parent","duplicate"])
def test_malformed_directory_ancestry_refused(prepared,kind):
    _,dest,_,_=prepared
    def mutate(doc):
        if kind=="overlap":
            doc["directories"].append(next(iter(doc["files"])))
        elif kind=="missing-parent":
            doc["directories"].append("absent-parent/child")
        elif kind=="file-parent":
            doc["directories"].append(next(iter(doc["files"]))+"/child")
        else:
            doc["directories"].extend(["duplicate","duplicate"])
    reseal(dest,mutate)
    with pytest.raises(buyer.BuyerError):
        backup.check(dest)


@pytest.mark.parametrize("raw",[b"{",b"\xff",b'{"schema":NaN}',b'{"schema":Infinity}',
    b'{"schema":1,"schema":2}',b"[]" ])
def test_malformed_manifest_normalized_to_buyer_error(prepared,raw):
    _,dest,_,_=prepared
    (dest/backup.MANIFEST).write_bytes(raw)
    with pytest.raises(buyer.BuyerError):
        backup.check(dest)


def test_incomplete_filesystem_walk_cannot_look_empty(tmp_path,monkeypatch):
    def interrupted(root,*,followlinks,onerror):
        assert not followlinks
        onerror(PermissionError("synthetic inaccessible directory"))
        yield root,[],[]
    monkeypatch.setattr(backup.os,"walk",interrupted)
    with pytest.raises(buyer.BuyerError,match="enumerated"):
        backup._inventory(tmp_path)


def test_changed_protected_checkpoint_never_publishes_restore(prepared,monkeypatch):
    _,dest,report,restored=prepared
    original=backup._sqlite_check
    def altered(root):
        checkpoint=original(root)
        if root.name==".restore-staging":
            return {"synthetic":"changed"}
        return checkpoint
    monkeypatch.setattr(backup,"_sqlite_check",altered)
    with pytest.raises(buyer.BuyerError,match="checkpoint changed"):
        backup.restore(dest,restored,services_stopped=True,expected_backup_id=report["backup_id"])
    assert not restored.exists()
    assert backup.check(dest,expected_backup_id=report["backup_id"])==report


def test_late_protected_checkpoint_change_also_refuses_restore(prepared,monkeypatch):
    _,dest,report,restored=prepared
    original=backup._sqlite_check
    calls=[]
    def altered(root):
        checkpoint=original(root)
        if root.name==".restore-staging":
            calls.append(root)
            if len(calls)>=2:
                return {"synthetic":"changed"}
        return checkpoint
    monkeypatch.setattr(backup,"_sqlite_check",altered)
    with pytest.raises(buyer.BuyerError,match="checkpoint changed"):
        backup.restore(dest,restored,services_stopped=True,expected_backup_id=report["backup_id"])
    assert len(calls)>=2
    assert not restored.exists()
    assert backup.check(dest,expected_backup_id=report["backup_id"])==report


def test_create_checks_its_own_original_manifest_id(tmp_path,monkeypatch):
    root=tmp_path/"workspace"
    buyer.init(root,"Synthetic hospital","Review","ED","SE")
    dest=tmp_path/"backup"
    original=backup.check
    def changed(path,*,expected_backup_id=None):
        assert expected_backup_id is not None
        reseal(path,lambda d:d.update(source_root=str(tmp_path/"alternate")))
        return original(path,expected_backup_id=expected_backup_id)
    monkeypatch.setattr(backup,"check",changed)
    with pytest.raises(buyer.BuyerError):
        backup.create(root,dest,services_stopped=True)
    assert not dest.exists()


def test_noncanonical_unicode_manifest_refused(prepared):
    _,dest,_,_=prepared
    path=dest/backup.MANIFEST
    doc=json.loads(path.read_text())
    doc["source_root"]="/synthetic/\ud800"
    path.write_text(json.dumps(doc))
    with pytest.raises(buyer.BuyerError,match="canonically"):
        backup.check(dest)


def test_cli_pinned_recovery_and_misplaced_option(prepared,capsys):
    from caeval import cli
    root,dest,report,restored=prepared
    pin=report["backup_id"]
    assert cli.main(["institution","backup-check",str(dest),
                     "--expected-backup-id",pin]) is None
    assert json.loads(capsys.readouterr().out)["result"]==report
    with pytest.raises(SystemExit) as exc:
        cli.main(["institution","backup-check",str(dest),
                  "--expected-backup-id","0"*64])
    assert exc.value.code==1
    assert not json.loads(capsys.readouterr().out)["ok"]
    with pytest.raises(SystemExit) as exc:
        cli.main(["institution","backup-create",str(root),"--destination",
                  str(restored),"--confirm-services-stopped","--expected-backup-id",pin])
    assert exc.value.code==1
    assert not restored.exists()
    assert not json.loads(capsys.readouterr().out)["ok"]
    cli.main(["institution","backup-restore",str(dest),"--destination",
              str(restored),"--confirm-services-stopped","--expected-backup-id",pin])
    assert json.loads(capsys.readouterr().out)["result"]["backup_id"]==pin
