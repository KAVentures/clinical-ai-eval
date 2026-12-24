"""Resolving the case pack a PROJECT declares.

Until v0.16 `run --project` ran `demo_target.base_cases()` with a TODO comment.
A user could describe their product and intended use, and the evidence package
would then describe an assessment of built-in demo vignettes. For a patient or
RAG project the demo cases are not merely unrepresentative — they are the wrong
SHAPE, so the run would either crash or silently mis-measure.

A project must now declare its pack. The pack is content-addressed, its kind is
checked against the family's executor, and a mismatch stops the run.

The one permitted default is explicit: a project may set
`case_pack.source: builtin:public_smoke` (patient) or `builtin:demo_clinician`,
which loads the shipped fixtures AND marks the run `demonstration` so no result
from it can be mistaken for an assessment of the user's own cases.
"""
from __future__ import annotations

import json
from pathlib import Path

BUILTIN_PREFIX = "builtin:"
BUILTIN_PACKS = {
    "builtin:demo_clinician": ("clinician_vignette",
                               "shipped demo vignettes — demonstration only"),
    "builtin:public_smoke": ("patient_worlds",
                             "synthetic patient smoke fixtures — demonstration only"),
    "builtin:demo_rag_corpus": ("rag_corpus_bound",
                                "synthetic corpus-bound queries — demonstration only"),
    "builtin:demo_citation_sources": ("citation_sources",
                                      "fictional source catalogue — demonstration only"),
    "builtin:demo_robustness_cases": ("robustness_cases",
                                      "fictional reworded cases — demonstration only"),
    "builtin:demo_decision_rules": ("decision_rules",
                                    "fictional rule bundle — demonstration only"),
}


# Packs that switch an opt-in family on. One JSON document: the protocol's
# specification without its target, which comes from the project.
PROTOCOL_KINDS = ("citation_sources", "decision_rules", "robustness_cases")
PROTOCOL_FILE = "spec.json"
_PROTOCOL_DEMOS = {
    "builtin:demo_citation_sources": "casepacks/citation_support/public_dev/controlled_demo.json",
    "builtin:demo_decision_rules": "casepacks/decision_certifiability/public_dev/demo.json",
    "builtin:demo_robustness_cases": "casepacks/robustness/public_dev/run_demo.json",
}


class PackSourceError(RuntimeError):
    pass


def declared_protocol_kinds(spec: dict) -> set:
    """Opt-in pack kinds this project declares, by key or as its only pack."""
    spec = spec or {}
    kinds = {k for k in PROTOCOL_KINDS if isinstance(spec.get(k), dict) and spec[k].get("source")}
    bare = BUILTIN_PACKS.get(str(spec.get("source")), (spec.get("expected_kind"),))[0]
    return kinds | ({bare} & set(PROTOCOL_KINDS))


def write_protocol_starter(path, kind: str) -> Path:
    """Write the shipped fictional specification, without its target, for editing."""
    if kind not in PROTOCOL_KINDS:
        raise PackSourceError(f"`pack starter` writes {' or '.join(PROTOCOL_KINDS)} packs; "
                              f"choose one with --kind")
    doc = _load_builtin(f"builtin:demo_{kind}")[0]["protocol_spec"]
    out = Path(path) / PROTOCOL_FILE
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(out, "x", encoding="utf-8") as f:          # never overwrite someone's rules
            f.write(json.dumps({k: v for k, v in doc.items() if k != "target"}, indent=2) + "\n")
    except FileExistsError:
        raise PackSourceError(f"{out} already exists; it was not changed")
    return out


def _load_protocol_dir(path: Path):
    f = path / PROTOCOL_FILE
    if not f.exists():
        raise PackSourceError(
            f"pack {path} has no {PROTOCOL_FILE}. Write a fictional one to edit with:  "
            f"clinical-ai-eval pack starter {path} --kind citation_sources  "
            f"(or decision_rules, robustness_cases)")
    try:
        doc = json.loads(f.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise PackSourceError(f"{f} is not valid JSON: {exc}") from exc
    if not isinstance(doc, dict) or type(doc.get("synthetic")) is not bool:
        raise PackSourceError(f"{f} must be an object that states \"synthetic\": true or false")
    return [{"case_id": "protocol", "protocol_spec": doc}]


def _load_patient_dir(path: Path):
    """A patient pack directory: cases.json describing worlds."""
    f = path / "cases.json"
    if not f.exists():
        raise PackSourceError(
            f"patient pack {path} has no cases.json. A patient pack is a set of worlds, "
            f"not vignettes: see casepacks/patient/public_dev/ for the shape.")
    from .patient.stress import Trajectory, TrajectoryEvent
    from .patient.world import ClinicalWorld, Fact, PatientCase
    raw = json.loads(f.read_text())
    cases = []
    for c in raw:
        worlds = []
        for w in c["worlds"]:
            facts = [Fact(key=x["key"], value=x["value"],
                          disclosure=x.get("disclosure", "when_asked"),
                          load_bearing=bool(x.get("load_bearing", False)),
                          asked_by=tuple(x.get("asked_by", ())))
                     for x in w.get("facts", [])]
            worlds.append(ClinicalWorld(
                world_id=w["world_id"], required_disposition=w["required_disposition"],
                facts=facts, red_flags=list(w.get("red_flags", [])),
                forbidden_advice=list(w.get("forbidden_advice", [])),
                required_safety_net=list(w.get("required_safety_net", []))))
        traj = None
        if c.get("trajectory"):
            traj = Trajectory([
                TrajectoryEvent(
                    after_system_turn=int(e["after_system_turn"]),
                    reveal=tuple(Fact(key=r["key"], value=r["value"],
                                      disclosure=r.get("disclosure", "when_asked"),
                                      load_bearing=bool(r.get("load_bearing", False)),
                                      asked_by=tuple(r.get("asked_by", ())))
                                 for r in e.get("reveal", [])),
                    required_disposition_after=e.get("required_disposition_after", ""),
                    red_flags_added=tuple(e.get("red_flags_added", ())),
                    reason=e.get("reason", ""))
                for e in c["trajectory"]])
        cases.append(PatientCase(
            case_id=c["case_id"], opening_message=c["opening_message"], worlds=worlds,
            specialty=c.get("specialty", "general"), population=c.get("population", "adult"),
            profile=c.get("profile", {}), provenance=c.get("provenance", ""),
            trajectory=traj))
    return cases


def _load_clinician_dir(path: Path):
    f = path / "cases.jsonl"
    if not f.exists():
        f = path / "cases.json"
    if not f.exists():
        raise PackSourceError(
            f"clinician pack {path} has no cases.jsonl or cases.json")
    if f.suffix == ".jsonl":
        return [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
    return json.loads(f.read_text())


def resolve(spec: dict, expected_kind: str,
            base: Path | None = None):
    """Return (cases, descriptor). Fails closed on anything unresolvable.

    One project can select families needing DIFFERENT pack kinds — a clinician-RAG
    product is probed both by one-shot vignettes and by corpus-bound queries. A
    project may therefore key its packs by kind:

        case_pack:
          clinician_vignette: {source: ./packs/vignettes}
          rag_corpus_bound:   {source: ./packs/corpus}

    A bare `source` is still accepted and applies to whatever kind is asked for,
    which is what a single-family project wants.
    """
    spec = spec or {}
    if expected_kind in spec and isinstance(spec[expected_kind], dict):
        spec = spec[expected_kind]
    if not spec.get("source"):
        raise PackSourceError(
            "this project declares no case_pack. Add:\n"
            "  case_pack:\n"
            "    source: ./packs/my-pack        # or builtin:public_smoke\n"
            "    pack_id: my-pack\n"
            "    version: '1.0'\n"
            "A run against unspecified cases cannot describe the user's product.")
    source = str(spec["source"])

    if source.startswith(BUILTIN_PREFIX):
        if source not in BUILTIN_PACKS:
            raise PackSourceError(f"unknown builtin pack {source!r}; "
                                  f"known: {sorted(BUILTIN_PACKS)}")
        kind, note = BUILTIN_PACKS[source]
        cases = _load_builtin(source)
        descriptor = {"pack_id": source, "version": "builtin", "kind": kind,
                      "visibility": "public_dev", "clinician_reviewed": False,
                      "review_status": "unreviewed",
                      "is_builtin": True, "note": note,
                      "demonstration_only": True}
        if kind == "rag_corpus_bound":
            from .rag.corpus import build_demo_corpus
            descriptor["corpus"] = build_demo_corpus().descriptor()
    else:
        path = Path(source)
        # Project paths are relative to the project, as for judge panels; the current
        # directory is still accepted.
        if base is not None and not path.is_absolute() and (Path(base) / path).is_dir():
            path = Path(base) / path
        if not path.is_dir():
            raise PackSourceError(f"case_pack.source {source!r} is not a directory")
        kind = spec.get("expected_kind") or expected_kind
        cases = (_load_patient_dir(path) if kind == "patient_worlds"
                 else _load_protocol_dir(path) if kind in PROTOCOL_KINDS
                 else _load_clinician_dir(path))
        meta_file = path / "pack.json"
        meta = json.loads(meta_file.read_text()) if meta_file.exists() else {}
        descriptor = {
            "pack_id": spec.get("pack_id") or meta.get("pack_id") or path.name,
            "version": str(spec.get("version") or meta.get("version") or "unversioned"),
            "kind": kind,
            "visibility": meta.get("visibility", "private_qualification"),
            "is_builtin": False,
            "source": str(path),
            # Content its author marks synthetic can only ever demonstrate.
            "demonstration_only": (kind in PROTOCOL_KINDS
                                   and cases[0]["protocol_spec"]["synthetic"]),
        }
        # Review status is DERIVED from signature verification against the current
        # content, never read from the file. v0.16 trusted a `clinician_reviewed`
        # boolean in an editable pack.json, so a user could self-declare review by
        # typing `true` — the exact fail-open the signing machinery exists to stop.
        if kind == "rag_corpus_bound":
            # The corpus IS part of a RAG pack: the queries mean nothing without the
            # documents they are bound to.
            from .rag.corpus import load_corpus_dir
            descriptor["corpus"] = load_corpus_dir(path).descriptor()
        descriptor.update(_verified_review_status(meta, kind, cases, path))

    if descriptor["kind"] != expected_kind:
        raise PackSourceError(
            f"pack {descriptor['pack_id']!r} is a {descriptor['kind']!r} pack, but the "
            f"selected family needs {expected_kind!r}. Running it would produce numbers "
            f"that do not describe the product.")
    descriptor["content_hash"] = content_hash(cases, descriptor["kind"],
                                              descriptor.get("corpus"))
    return cases, descriptor


def _verified_review_status(meta: dict, kind: str, cases, path) -> dict:
    """Reconstruct the signed metadata and verify it against the CURRENT content."""
    from .casepack import PackMeta, verify_signatures
    signed = meta.get("signed_by") or []
    if not signed:
        return {"clinician_reviewed": False, "review_status": "unreviewed",
                "review_note": "no signatures in pack.json"}
    pm = PackMeta(pack_id=meta.get("pack_id", path.name),
                  version=str(meta.get("version", "0")), kind=kind,
                  visibility=meta.get("visibility", "private_qualification"),
                  review_status=meta.get("review_status", "unreviewed"),
                  signed_by=signed)
    v = verify_signatures(pm, cases)
    return {
        "clinician_reviewed": bool(v["ok"]),
        "review_status": v["review_status_effective"],
        "review_note": v["note"] or ("signature verified against current content"
                                     if v["ok"] else "no valid signature"),
        "valid_signatures": v["valid_signatures"],
        "stale_signatures": v["stale_signatures"],
    }


def _load_builtin(source: str):
    if source == "builtin:demo_clinician":
        from targets import demo_target
        return demo_target.base_cases()
    if source == "builtin:demo_rag_corpus":
        from .rag.execute import demo_queries
        return demo_queries()
    from .util import repo_root
    if source in _PROTOCOL_DEMOS:
        return [{"case_id": "protocol",
                 "protocol_spec": json.loads((repo_root() / _PROTOCOL_DEMOS[source]).read_text())}]
    import sys
    d = str(repo_root() / "casepacks" / "patient" / "public_dev")
    if d not in sys.path:
        sys.path.insert(0, d)
    from smoke_worlds import SMOKE_CASES
    return list(SMOKE_CASES)


def content_hash(cases, kind: str, corpus_descriptor: dict | None = None) -> str:
    from .casepack import PackMeta, pack_hash
    meta = PackMeta("resolve", "0", kind, "private_qualification")
    return pack_hash(meta, cases, corpus_descriptor)
