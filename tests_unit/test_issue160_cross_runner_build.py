"""Pinned cross-runner build comparison using actual Git and fixture wheel bytes."""
import copy
import hashlib
import shutil

import pytest

from tools import issue160_build_toolchain_lock as toolchain
from tools import issue160_cross_runner_build as review
from tools import issue160_controlled_application_build as controlled
from tools import issue160_integration_gate as gate
from tests_unit.test_issue160_combined_candidate_evidence import prepared
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_fresh_release_rehearsal import historical_spec
from tests_unit.test_issue160_build_toolchain_lock import install
from tests_unit.test_issue160_dependency_payload import make_wheel
from tests_unit.test_issue160_controlled_application_build import environment, rewrite_metadata


@pytest.fixture
def ready(prepared, tmp_path):
    root = prepared[0]
    spec, _, _ = historical_spec(prepared)
    identity = spec["ci_plan"]["identity"]
    epoch = int(git(root, "show", "-s", "--format=%ct", identity["checkout_sha"]))
    wheelhouse = tmp_path / "build-tools"
    wheelhouse.mkdir()
    versions = {name: "1.0" for name in sorted(toolchain.REQUIRED)}
    for name in versions:
        make_wheel(wheelhouse, name, {name + "/__init__.py": b"# must not import\n"})
    t = {"schema": toolchain.SPEC, "versions": versions}
    lock = toolchain.freeze(wheelhouse, t, gate.digest(t), authorized=True)
    lp = lock["sha256"]
    installed = tmp_path / "tool-install"
    site = install(wheelhouse, lock, installed)
    before = toolchain.observe(wheelhouse, lock, lp, installed, authorized=True)
    env = environment(epoch)
    target = lock["payload"]["target"]
    for key in ("python_version", "implementation", "platform", "soabi"):
        env[key] = target[key] or "none"
    env = controlled.normalize_environment(env)
    plan = review.freeze(spec, gate.digest(spec), lock, lp, epoch, 123, 1)
    original = root.parent / "clinical_ai_eval-0.22.1-py3-none-any.whl"
    a, b = tmp_path / "first", tmp_path / "second"
    a.mkdir()
    b.mkdir()
    paths = (a / original.name, b / original.name)
    for path in paths:
        shutil.copyfile(original, path)
    return root, plan, plan["sha256"], lock, lp, wheelhouse, installed, before, env, paths, site


def capture(args, side, *, wheel=None, before=None, after_env=None, run_id=123, attempt=1):
    root, plan, pp, lock, lp, wheelhouse, installed, observed, env, paths, _ = args
    before = observed if before is None else before
    path = paths[review.SIDES.index(side)] if wheel is None else wheel
    return review.capture(root, plan, pp, lock, lp, side, run_id, attempt, wheelhouse, installed,
                          before, before["sha256"], env, env if after_env is None else after_env,
                          path, hashlib.sha256(path.read_bytes()).hexdigest(), authorized=True)


def compare(args, first, second):
    _, plan, pp, lock, lp, *_ = args
    return review.compare(plan, pp, lock, lp, first, first["sha256"], second, second["sha256"], authorized=True)


def test_native_runner_capture_and_exact_cross_job_comparison(ready):
    first, second = (capture(ready, side) for side in review.SIDES)
    assert first["sha256"] != second["sha256"]
    result = compare(ready, first, second)
    p = result["payload"]
    assert p["selected_cross_runner_reproduction_observed"]
    assert p["differences"] == []
    assert p["application_archive_commitments_exact"]
    assert p["logical_member_commitments_exact"] and p["selected_zip_metadata_commitments_exact"]
    assert p["selected_toolchain_boundary_observations_exact"]
    assert p["both_selected_source_observations_positive"]
    assert all(not p[key] for key in review.FLAGS)
    assert p["closed_requirement_count"] == 0
    assert compare(ready, first, second) == result


def test_container_change_not_misclassified_as_original_byte_match(ready):
    first = capture(ready, "first")
    rewrite_metadata(ready[-2][1])
    second = capture(ready, "second")
    p = compare(ready, first, second)["payload"]
    assert not p["selected_cross_runner_reproduction_observed"]
    assert p["differences"] == ["application_wheel"]
    assert not p["application_archive_commitments_exact"]
    assert p["logical_member_commitments_exact"]
    assert not p["selected_zip_metadata_commitments_exact"]
    assert p["both_selected_source_observations_positive"]


@pytest.mark.parametrize("kind", ["run", "attempt", "environment", "before_claim", "changed_installed", "changed_wheel"])
def test_scope_and_boundary_change_refused(ready, kind):
    kwargs = {}
    if kind == "run":
        kwargs["run_id"] = 124
    elif kind == "attempt":
        kwargs["attempt"] = 2
    elif kind == "environment":
        env = copy.deepcopy(ready[8])
        env["distributions"][0]["version"] = "2.0"
        kwargs["after_env"] = env
    elif kind == "before_claim":
        p = dict(ready[7]["payload"], publisher_authenticity_verified=True)
        kwargs["before"] = gate.seal(toolchain.REPORT, p)
    elif kind == "changed_installed":
        (ready[-1] / "build/__init__.py").write_bytes(b"tamper")
    else:
        path = next(ready[5].glob("*.whl"))
        with path.open("ab") as f:
            f.write(b"tamper")
    with pytest.raises(ValueError):
        capture(ready, "first", **kwargs)


@pytest.mark.parametrize("kind", ["side", "plan", "source", "authority", "tool_count", "bytecode_count",
                                 "archive_contradiction", "source_count"])
def test_resealed_inconsistent_runner_report_refused(ready, kind):
    first, second = (capture(ready, side) for side in review.SIDES)
    p = copy.deepcopy(second["payload"])
    if kind == "side":
        p["side"] = "first"
    elif kind == "plan":
        p["plan_sha256"] = "f"*64
    elif kind == "source":
        p["source_tree_sha256"] = "f"*64
    elif kind == "authority":
        p["merge_authorized"] = True
    elif kind == "tool_count":
        p["build_toolchain_boundary"]["wheel_count"] += 1
    elif kind == "bytecode_count":
        p["build_toolchain_boundary"]["unverified_bytecode_count"] += 1
    elif kind == "archive_contradiction":
        p["application_wheel"]["logical_member_roster_sha256"] = "f"*64
    else:
        p["application_wheel"]["selected_source_state_counts"]["changed_wheel_file"] = 1
    forged = gate.seal(review.RUNNER, p)
    with pytest.raises(ValueError):
        compare(ready, first, forged)


def test_identical_runner_cannot_supply_both_observations(ready):
    first = capture(ready, "first")
    with pytest.raises(ValueError, match="distinct runner"):
        compare(ready, first, first)


def test_cli_capture_and_comparison(ready, tmp_path, capsys):
    root, plan, pp, lock, lp, wheelhouse, installed, before, env, paths, _ = ready
    docs = {}
    for name, value in (("plan", plan), ("lock", lock), ("before", before), ("env", env)):
        path = tmp_path / (name + ".json")
        gate.write_json(path, value)
        docs[name] = str(path)
    common = ["--confirm-private-custody", "--plan", docs["plan"], "--plan-sha256", pp,
              "--lock", docs["lock"], "--lock-sha256", lp]
    pins = {}
    for side, wheel in zip(review.SIDES, paths):
        output = tmp_path / (side + ".json")
        assert review.main(["capture", *common, "--repository", str(root), "--side", side,
                           "--run-id", "123", "--run-attempt", "1", "--wheelhouse", str(wheelhouse),
                           "--installed", str(installed), "--before-tool-report", docs["before"],
                           "--before-tool-sha256", before["sha256"], "--before-environment", docs["env"],
                           "--after-environment", docs["env"], "--wheel", str(wheel),
                           "--wheel-sha256", hashlib.sha256(wheel.read_bytes()).hexdigest(),
                           "--output", str(output)]) == 0
        pins[side] = capsys.readouterr().out.strip()
        docs[side] = str(output)
    result = tmp_path / "comparison.json"
    args = ["compare", *common, "--first", docs["first"], "--first-sha256", pins["first"],
            "--second", docs["second"], "--second-sha256", pins["second"], "--output", str(result)]
    assert review.main(args) == 0
    assert gate.read_json(result)["payload"]["selected_cross_runner_reproduction_observed"]
    assert review.main(args) == 2
