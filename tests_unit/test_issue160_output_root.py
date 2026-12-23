"""Installed data is immutable; default runtime output is caller-owned."""
from pathlib import Path

import pytest

from caeval import util


def configure(monkeypatch, tmp_path, *, installed):
    package=tmp_path/"distribution"/"caeval"
    package.mkdir(parents=True)
    data=package/"_data" if installed else package.parent
    data.mkdir(exist_ok=True)
    (data/"selection_rules.yaml").write_text("synthetic: true")
    caller=tmp_path/"caller"
    caller.mkdir()
    monkeypatch.setattr(util,"__file__",str(package/"util.py"))
    monkeypatch.delenv("CAEVAL_HOME",raising=False)
    monkeypatch.chdir(caller)
    return package,data,caller


def test_installed_output_is_outside_package(monkeypatch,tmp_path):
    package,data,caller=configure(monkeypatch,tmp_path,installed=True)
    assert util.repo_root()==data
    assert util.output_root()==caller/"out"
    assert not (caller/"out").exists()
    assert not (data/"out").exists()


def test_checkout_output_unchanged(monkeypatch,tmp_path):
    _,data,caller=configure(monkeypatch,tmp_path,installed=False)
    assert util.output_root()==data/"out"
    assert not (caller/"out").exists()


def test_explicit_external_data_override_unchanged(monkeypatch,tmp_path):
    _,_,caller=configure(monkeypatch,tmp_path,installed=True)
    override=tmp_path/"override"
    override.mkdir()
    monkeypatch.setenv("CAEVAL_HOME",str(override))
    assert util.output_root()==override/"out"
    assert not (caller/"out").exists()


def test_explicit_override_to_installed_data_still_uses_caller(monkeypatch,tmp_path):
    _,data,caller=configure(monkeypatch,tmp_path,installed=True)
    monkeypatch.setenv("CAEVAL_HOME",str(data))
    assert util.output_root()==caller/"out"


@pytest.mark.parametrize("where",["package","data","symlink"])
def test_installed_destination_inside_package_refused(monkeypatch,tmp_path,where):
    package,data,caller=configure(monkeypatch,tmp_path,installed=True)
    if where=="symlink":
        try:
            (caller/"out").symlink_to(data,target_is_directory=True)
        except (OSError,NotImplementedError):
            pytest.skip("symlink not available")
    else:
        monkeypatch.chdir(package if where=="package" else data)
    with pytest.raises(RuntimeError,match="outside the installed package"):
        util.output_root()


def test_real_cli_plan_writes_outside_bundled_data(monkeypatch,tmp_path):
    from caeval import cli
    data=util.repo_root()
    # Resolve actual read-only rules from the repository, but simulate the
    # installed package layout for the output resolver itself.
    package,_,caller=configure(monkeypatch,tmp_path,installed=True)
    monkeypatch.setattr(cli,"_plan",lambda meta, *_:{"synthetic_fixture":True})
    cli.main(["plan"])
    assert (caller/"out"/"eval_plan.yaml").is_file()
    assert not (package/"_data"/"out").exists()
