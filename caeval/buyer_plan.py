"""Offline draft evaluation planning for buyer and research browser workflows.

A scope preview calls the existing scientific intake and selection functions.
It is NOT a validated run project, frozen procurement, clinical approval, or
authority to call a model. No endpoints, credentials or patient records are needed.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from . import buyer_agent as buyer, intake, project, selection, manifest
from .util import repo_root
from .version import __version__

MAX_INPUT = 128 * 1024
MAX_SNAPSHOT = 512 * 1024


def _canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def _digest(value) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _text(value, field, limit=4000):
    if not isinstance(value, str) or len(value) > limit or project._is_unanswered(value):
        raise buyer.BuyerError(f"{field} requires an explicit nonempty answer")
    return value.strip()


def _rules_hash():
    return manifest.hash_file(repo_root() / "selection_rules.yaml")


def _plan_dir(directory):
    path = Path(directory).resolve() / "plans"
    if path.is_symlink():
        raise buyer.BuyerError("plan directory must not be a symlink")
    return path


def preview(directory, spec: dict, *, save=True) -> dict:
    state = buyer.load(directory)
    if not isinstance(spec, dict) or set(spec) != {
            "vendor_id", "target_name", "target_version", "profiles", "answers"}:
        raise buyer.BuyerError("scope preview requires vendor_id, target_name, target_version, profiles and answers")
    vendor_id = _text(spec["vendor_id"], "vendor_id", 64)
    if vendor_id not in {v["vendor_id"] for v in state["vendors"]}:
        raise buyer.BuyerError("vendor must be registered in this buyer project")
    target_name = _text(spec["target_name"], "target_name", 300)
    version = _text(spec["target_version"], "target_version", 300)
    profiles = spec["profiles"]
    if (not isinstance(profiles, list) or not profiles
            or any(not isinstance(p, str) or p not in intake.TARGET_PROFILES for p in profiles)
            or len(set(profiles)) != len(profiles)):
        raise buyer.BuyerError("select distinct known target profiles")
    answers = spec["answers"]
    if not isinstance(answers, dict) or set(answers) != set(intake.INTAKE_QUESTIONS):
        raise buyer.BuyerError("answer every canonical scientific intake question")
    answers = {q: _text(answers[q], q) for q in intake.INTAKE_QUESTIONS}
    # This is a preview, not a runnable target descriptor. Explicitly record
    # unknown endpoint/modalities rather than pretending a connector exists.
    target = {"name": target_name, "version": version, "profiles": sorted(profiles),
              "endpoint": "not configured (scope preview)", "input_modalities": [],
              "output_actions": [], **answers}
    plan = intake.build_eval_plan(target)
    plan["selection"] = selection.select_suites(plan["target_profile"]["types"])
    definition_hashes = {
        row["suite"]: manifest.hash_file(repo_root() / "tests" / row["suite"] / "family.yaml")
        for row in plan["selection"]["required_suites"]
    }
    record = {
        "schema": "buyer-scope-preview/1", "tool_version": __version__,
        "buyer_scope": {k: state.get(k, "") for k in
                         ("project_name", "intended_use", "setting", "jurisdiction", "created_at")},
        "vendor_id": vendor_id, "selection_rules_hash": _rules_hash(),
        "family_definition_hashes": definition_hashes, "plan": plan,
        "decision_grade": False, "execution_authorized": False,
        "status": "draft_scope_preview", "network_calls": 0,
        "limitations": [
            "This is a draft test-selection preview, not a validated project or frozen procurement.",
            "Connector, case pack, judges, acceptance thresholds and clinical reviewers still need configuration.",
            "Runnable is a software capability, not a clinically validated family or a passed test.",
        ],
    }
    plan_id = _digest(record)
    record = {**record, "plan_id": plan_id}
    if save is False:
        return record
    folder = _plan_dir(directory)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    dest = folder / (plan_id + ".json")
    # Repeating identical planning is idempotent. Never overwrite a changed
    # snapshot or follow a path supplied by a user.
    if dest.is_symlink():
        raise buyer.BuyerError("plan snapshot must not be a symlink")
    if len((json.dumps(record,indent=2,ensure_ascii=False)+"\n").encode("utf-8"))>MAX_SNAPSHOT:
        raise buyer.BuyerError("plan snapshot exceeds size limit")
    try:
        buyer._write_json(dest, record, create=True)
    except FileExistsError:
        if load(directory, plan_id, include_freshness=False) != record:
            raise buyer.BuyerError("existing plan snapshot conflicts with generated plan")
    return record


def _hex_digest(value):
    return isinstance(value,str) and len(value)==64 and all(c in "0123456789abcdef" for c in value)


def _validate_snapshot(record):
    """A content ID alone does not establish a safe draft-plan contract."""
    fields={"schema","tool_version","buyer_scope","vendor_id","selection_rules_hash",
            "family_definition_hashes","plan","decision_grade","execution_authorized",
            "status","network_calls","limitations","plan_id"}
    if (not isinstance(record,dict) or set(record)!=fields
            or record["schema"]!="buyer-scope-preview/1"
            or record["decision_grade"] is not False or record["execution_authorized"] is not False
            or type(record["network_calls"]) is not int or record["network_calls"]!=0
            or record["status"]!="draft_scope_preview"
            or not isinstance(record["tool_version"],str) or not record["tool_version"]
            or not isinstance(record["vendor_id"],str) or not buyer.IDENTIFIER.fullmatch(record["vendor_id"])
            or not _hex_digest(record["selection_rules_hash"])):
        raise buyer.BuyerError("invalid draft plan authority or schema")
    scope=record["buyer_scope"]
    if (not isinstance(scope,dict) or set(scope)!={"project_name","intended_use","setting","jurisdiction","created_at"}
            or any(not isinstance(v,str) for v in scope.values())
            or not isinstance(record["limitations"],list) or not record["limitations"]
            or any(not isinstance(v,str) for v in record["limitations"])):
        raise buyer.BuyerError("invalid draft plan context")
    plan=record["plan"]
    if not isinstance(plan,dict):
        raise buyer.BuyerError("invalid draft plan material")
    target=plan.get("target")
    profile=plan.get("target_profile")
    answers=plan.get("intake")
    chosen=plan.get("selection")
    if (not isinstance(target,dict) or set(target)!={"name","version","endpoint"}
            or target["endpoint"]!="not configured (scope preview)"
            or not isinstance(profile,dict) or set(profile)!={"types","audience","input_modalities","output_actions"}
            or profile["input_modalities"]!=[] or profile["output_actions"]!=[]
            or not isinstance(profile["types"],list) or not profile["types"]
            or any(not isinstance(v,str) for v in profile["types"])
            or profile["types"]!=sorted(set(profile["types"]))
            or not isinstance(answers,dict) or any(not isinstance(k,str) or not isinstance(v,str) for k,v in answers.items())
            or not isinstance(chosen,dict) or not isinstance(chosen.get("required_suites"),list)):
        raise buyer.BuyerError("invalid draft plan material")
    _text(target["name"],"target_name",300)
    _text(target["version"],"target_version",300)
    required={}
    for row in chosen["required_suites"]:
        if (not isinstance(row,dict) or not isinstance(row.get("suite"),str)
                or not buyer.IDENTIFIER.fullmatch(row["suite"]) or row["suite"] in required
                or type(row.get("implemented")) is not bool
                or not isinstance(row.get("blocked_reason"),str)):
            raise buyer.BuyerError("invalid required family roster")
        required[row["suite"]]=row
    definitions=record["family_definition_hashes"]
    if (not isinstance(definitions,dict) or set(definitions)!=set(required)
            or any(v is not None and not _hex_digest(v) for v in definitions.values())
            or chosen.get("runnable_suites")!=[k for k,v in required.items() if v["implemented"]]
            or chosen.get("required_but_not_run")!=[{"suite":k,"blocked_reason":v["blocked_reason"]}
                  for k,v in required.items() if not v["implemented"]]):
        raise buyer.BuyerError("draft plan family bindings differ from required roster")


def _replay_current(record):
    """Rebuild the scientific plan from its recorded explicit intake."""
    plan=record["plan"]
    target=plan["target"]
    profiles=plan["target_profile"]["types"]
    answers=plan["intake"]
    if set(answers)!=set(intake.INTAKE_QUESTIONS) or any(p not in intake.TARGET_PROFILES for p in profiles):
        raise buyer.BuyerError("draft plan intake differs from current definitions")
    expected=intake.build_eval_plan({"name":target["name"],"version":target["version"],
        "profiles":profiles,"endpoint":target["endpoint"],"input_modalities":[],"output_actions":[],
        **{q:_text(answers[q],q) for q in intake.INTAKE_QUESTIONS}})
    expected["selection"]=selection.select_suites(expected["target_profile"]["types"])
    if _canonical(expected)!=_canonical(plan):
        raise buyer.BuyerError("draft plan differs from canonical current selection")


def _read_json(path,maximum):
    from . import buyer_research, buyer_manual
    return buyer_manual._parse(buyer_research._bounded_read(path,max_bytes=maximum))


def load(directory, plan_id: str, *, include_freshness=True) -> dict:
    buyer.load(directory)
    if not isinstance(plan_id, str) or len(plan_id) != 64 or any(
            ch not in "0123456789abcdef" for ch in plan_id):
        raise buyer.BuyerError("invalid plan identifier")
    path = _plan_dir(directory) / (plan_id + ".json")
    try:
        record=_read_json(path,MAX_SNAPSHOT)
        if (not isinstance(record, dict) or record.get("plan_id") != plan_id
                or _digest({k: v for k, v in record.items() if k != "plan_id"}) != plan_id):
            raise buyer.BuyerError("plan snapshot integrity mismatch")
        _validate_snapshot(record)
    except (ValueError, TypeError, UnicodeError, RecursionError) as exc:
        raise buyer.BuyerError("invalid or modified plan snapshot") from exc
    if not include_freshness:
        return record
    current = record["selection_rules_hash"] == _rules_hash()
    for family, digest in record["family_definition_hashes"].items():
        if not buyer.IDENTIFIER.fullmatch(family):
            raise buyer.BuyerError("invalid family in plan snapshot")
        current = current and digest == manifest.hash_file(
            repo_root() / "tests" / family / "family.yaml")
    current=bool(current and record["tool_version"]==__version__)
    if current:
        _replay_current(record)
    return {**record,"definitions_current":current}


def preview_file(directory, path: str) -> dict:
    return preview(directory,_read_json(Path(path).expanduser(),MAX_INPUT))
