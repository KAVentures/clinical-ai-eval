"""Verify the institutional launcher's optional protected custody boundary."""
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from caeval import hospital_launcher as h
from caeval import oversight_source_projection as projection


@pytest.fixture
def layout(tmp_path):
    root=tmp_path/"launch"
    root.mkdir(mode=0o700)
    h.init_local(root)
    (root/"institution").mkdir(mode=0o700)
    external=tmp_path/"approved-custody"
    external.mkdir(mode=0o700)
    return root, external


@pytest.fixture
def dispatch(monkeypatch):
    seen=[]
    def module(name, package):
        if name==".oversight_source_projection":
            return projection
        assert name==".institution_web"
        return SimpleNamespace(serve=lambda *args, **kw:seen.append((args,kw)))
    monkeypatch.setattr(h.importlib,"import_module",module)
    return seen


def test_default_launch_does_not_import_optional_custody(layout,monkeypatch):
    root, _=layout
    seen=[]
    def module(name,package):
        assert name==".institution_web"
        return SimpleNamespace(serve=lambda *args,**kw:seen.append((args,kw)))
    monkeypatch.setattr(h.importlib,"import_module",module)
    assert h.launch_institution(root,"https://clinical.example",8767)==0
    assert seen==[((str(root/"institution"),"https://clinical.example",8767),{})]


@pytest.mark.skipif(os.name!="posix",reason="POSIX source custody")
def test_explicit_custody_passed_only_to_institution(layout,dispatch):
    root, source=layout
    sentinel=source/"uninspected.json"
    sentinel.write_bytes(b"synthetic deliberately invalid projection")
    assert h.launch_institution(root,"https://clinical.example",8767,
                                protected_source_root=source)==0
    assert dispatch==[((str(root/"institution"),"https://clinical.example",8767),
                       {"protected_source_root":str(source)})]
    assert sentinel.read_bytes()==b"synthetic deliberately invalid projection"


@pytest.mark.skipif(os.name!="posix",reason="POSIX source custody")
@pytest.mark.parametrize("relative",[".","institution","institution/private",
    "workspaces","workspaces/private","staging","comparisons","../"])
def test_all_launcher_storage_overlaps_refused(layout,dispatch,relative):
    root,_=layout
    bad=(root/relative).resolve()
    bad.mkdir(mode=0o700,parents=True,exist_ok=True)
    with pytest.raises(ValueError):
        h.launch_institution(root,"https://clinical.example",8767,
                             protected_source_root=bad)
    assert not dispatch


@pytest.mark.skipif(os.name!="posix",reason="POSIX source custody")
@pytest.mark.parametrize("kind",["missing","file","relative","public","link","linked-parent"])
def test_bad_custody_layout_refused_before_gateway(layout,dispatch,kind):
    root,source=layout
    if kind=="missing":
        bad=source/"missing"
    elif kind=="file":
        bad=source/"object"
        bad.write_bytes(b"fixture")
    elif kind=="relative":
        bad=Path("relative")
    elif kind=="public":
        source.chmod(0o755)
        bad=source
    elif kind=="link":
        bad=source.parent/"linked"
        bad.symlink_to(source,target_is_directory=True)
    else:
        inner=source/"inner"
        inner.mkdir(mode=0o700)
        link=source.parent/"linked"
        link.symlink_to(source,target_is_directory=True)
        bad=link/"inner"
    with pytest.raises(ValueError):
        h.launch_institution(root,"https://clinical.example",8767,
                             protected_source_root=bad)
    assert not dispatch


@pytest.mark.skipif(os.name!="posix",reason="POSIX source custody")
def test_cli_forwards_approved_root_and_rejects_bad_root(layout,dispatch,capsys):
    root,source=layout
    args=["institution","--root",str(root),"--origin","https://clinical.example"]
    assert h.main([*args,"--protected-source-root",str(source)])==0
    assert dispatch[-1][1]=={"protected_source_root":str(source)}
    dispatch.clear()
    assert h.main([*args,"--protected-source-root",str(root/"workspaces")])==2
    assert not dispatch
    assert str(root) not in capsys.readouterr().err


@pytest.mark.parametrize("command",["doctor","init-local","local"])
def test_custody_option_not_available_to_other_profiles(layout,dispatch,command):
    root,source=layout
    with pytest.raises(SystemExit) as exc:
        h.main([command,"--root",str(root),"--protected-source-root",str(source)])
    assert exc.value.code==2
    assert not dispatch


@pytest.mark.parametrize("origin,port",[("http://clinical.example",8767),
    ("https://clinical.example",0),("https://clinical.example",65536),
    ("https://clinical.example",True)])
def test_bad_transport_never_loads_custody_or_gateway(layout,monkeypatch,origin,port):
    root,source=layout
    def forbidden(*args):
        pytest.fail("invalid launch loaded a module")
    monkeypatch.setattr(h.importlib,"import_module",forbidden)
    with pytest.raises(ValueError):
        h.launch_institution(root,origin,port,protected_source_root=source)
