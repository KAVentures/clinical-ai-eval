#!/usr/bin/env python3
"""Walk the documented "test your own clinical AI" path end to end, offline.

This is what docs/TEST_YOUR_SYSTEM.md tells a new organisation to do, executed
exactly as written, through the `clinical-ai-eval` command, against local
stand-ins (tools/fake_endpoints.py) for the organisation's product and for a
model provider. Every request goes over real HTTP to 127.0.0.1; nothing leaves
the machine and nothing is billed.

It checks the things a first-time user would hit:
  - a new project refuses to run until the intake is answered;
  - the product credential is a ${VAR} reference, a missing variable fails
    clearly, and the secret never reaches a workspace or an evidence package;
  - a judge from a provider defined only in config is checked offline, listed,
    and called;
  - a release-to-release comparison runs;
  - the evidence package verifies, and tampering with it is detected.

Run from anywhere:  python tools/self_service_rehearsal.py [--cli clinical-ai-eval]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_endpoints import Server  # noqa: E402

PRODUCT_TOKEN = "rehearsal-product-token-7f3a"      # must never appear in any output file
MODEL_KEY = "rehearsal-model-key-91c2"
STEP = [0]


def step(title: str) -> None:
    STEP[0] += 1
    print(f"\n[{STEP[0]:02d}] {title}", flush=True)


def check(ok: bool, message: str) -> None:
    if not ok:
        sys.exit(f"FAIL: {message}")
    print(f"     ok: {message}")


class CLI:
    def __init__(self, base: list[str], cwd: Path, env: dict):
        self.base, self.cwd, self.env = base, cwd, env

    def __call__(self, *args, expect_fail: str | None = None, env: dict | None = None) -> str:
        r = subprocess.run([*self.base, *map(str, args)], cwd=self.cwd, capture_output=True, text=True,
                           env={**self.env, **(env or {})})
        out = r.stdout + r.stderr
        shown = " ".join(map(str, args[:2]))
        if expect_fail is not None:
            if r.returncode == 0 or expect_fail not in out:
                sys.exit(f"FAIL: expected `{shown}` to refuse with {expect_fail!r}\n{out[-2000:]}")
            print(f"     refused as required: {expect_fail}")
            return out
        if r.returncode != 0:
            sys.exit(f"FAIL: `{shown}` exited {r.returncode}\n{out[-3000:]}")
        return out


def files_containing(root: Path, needle: str) -> list[str]:
    hits = []
    for p in root.rglob("*"):
        if p.is_file() and needle.encode() in p.read_bytes():
            hits.append(str(p.relative_to(root)))
    return hits


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cli", default="", help="CLI to test, e.g. an installed `clinical-ai-eval`. "
                                            "Default: python -m caeval.cli from this checkout.")
    ap.add_argument("--keep", type=Path, help="keep the project directory here (must not exist)")
    args = ap.parse_args()

    root = Path(__file__).resolve().parents[1]
    base = [args.cli] if args.cli else [sys.executable, "-m", "caeval.cli"]
    work = Path(tempfile.mkdtemp(prefix="caeval_selfservice_"))
    env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY") and k != "MEDROBUST_KEYS_PATH"}
    if not args.cli:
        env["PYTHONPATH"] = str(root) + os.pathsep + env.get("PYTHONPATH", "")
    env["MEDROBUST_KEYS_PATH"] = str(work / "no-keys-file.md")   # prove env vars alone suffice
    cli = CLI(base, work, env)
    try:
        with Server(PRODUCT_TOKEN, MODEL_KEY) as srv:
            run(cli, work, srv)
        print("\nPASS: the documented self-service path works end to end, offline, from "
              f"{'the installed CLI' if args.cli else 'this checkout'}.")
    finally:
        if args.keep:
            shutil.copytree(work, args.keep)
            print(f"kept: {args.keep}")
        shutil.rmtree(work, ignore_errors=True)


def run(cli: CLI, work: Path, srv: Server) -> None:
    project = work / "acme-cds-assessment"

    step("Create a project; an unanswered intake must refuse to plan")
    cli("project", "init", project, "--name", "acme-cds")
    cli("target", "validate", "--project", project, expect_fail="unanswered")

    step("Answer the intake and point the subject at the product, credential by ${VAR}")
    d = yaml.safe_load((project / "project.yaml").read_text())
    d["project"]["mode"] = "internal_regression"
    d["target"] = {"name": "ACME clinical decision support", "version": "2.3.0", "vendor": "ACME"}
    d["target_profile"]["types"] = ["clinician_decision_support"]
    d["intake"] = {q: f"rehearsal answer for {q}" for q in d["intake"]}
    d["governance"] = {"influences_diagnosis_or_treatment": "yes", "clinician_reviews_every_response": "yes",
                       "regulated_medical_device": "unsure", "deployment_jurisdictions": "SE"}
    d["subject"] = {"kind": "http", "url": f"{srv.base}/product/answer", "prompt_field": "question",
                    "answer_path": "data.text", "timeout": 30, "retries": 3,
                    "headers": {"Authorization": "Bearer ${ACME_PRODUCT_TOKEN}"}}
    d["panel"] = {"config": "panel.toml"}            # resolved against the project directory
    (project / "project.yaml").write_text(yaml.safe_dump(d, sort_keys=False))
    (project / "panel.toml").write_text(
        "min_distinct_providers = 1\n\n"
        "[providers.acme_gateway]\n"
        'api = "openai_chat_completions"\n'
        f'base_url = "{srv.base}/v1"\n'
        'api_key_env = "ACME_GATEWAY_API_KEY"\n'
        'effort_param = ""\n'
        'vendor = "example_model_developer"\n\n'
        "[[judges]]\n"
        'name = "gateway-judge"\n'
        'provider = "acme_gateway"\n'
        'model = "fake-judge-1"\n'
        'reasoning_effort = "provider_default"\n'
        'mode = "blinded"\n'
        "mock = false\n")
    out = cli("target", "validate", "--project", project)
    check("valid" in out.lower() or "ok" in out.lower(), "answered intake validates")

    step("Connector test: fails clearly without the token, passes with it")
    cli("connector", "test", "--project", project, expect_fail="ACME_PRODUCT_TOKEN")
    token_env = {"ACME_PRODUCT_TOKEN": PRODUCT_TOKEN, "ACME_GATEWAY_API_KEY": MODEL_KEY}
    out = cli("connector", "test", "--project", project, env=token_env)
    check("connector OK" in out, "product reached with the expanded credential")

    step("Judge model: checked offline, then listed (no tokens generated)")
    out = cli("models", "check", "--project", project)
    check("acme_gateway/fake-judge-1" in out and "openai_chat_completions" in out,
          "a judge from a provider defined only in panel.toml resolves offline")
    cli("models", "list", "--project", project, expect_fail="missing ACME_GATEWAY_API_KEY")
    out = cli("models", "list", "--project", project, env=token_env)
    check("fake-judge-1" in out and "OK." in out, "the configured judge ID is offered by its provider")

    step("Plan and run the assessment (baseline release)")
    cli("plan", "--project", project, env=token_env)
    before = srv.requests
    out = cli("run", "--project", project, "--workspace", project / "out" / "v2.3.0", env=token_env)
    check("claim:" in out and srv.requests - before > 20,
          f"run completed over real HTTP ({srv.requests - before} requests incl. retried 503s)")
    runs = sorted(p for p in (project / "out" / "v2.3.0").iterdir() if p.is_dir())
    check(bool(runs), f"workspace(s) written: {[p.name for p in runs]}")
    ws = runs[0]

    step("Nothing secret was written anywhere")
    for secret, label in ((PRODUCT_TOKEN, "product token"), (MODEL_KEY, "model key")):
        hits = files_containing(project, secret)
        check(not hits, f"{label} appears in no project, workspace or package file")
    meta = json.loads((ws / "run_meta.json").read_text()) if (ws / "run_meta.json").exists() else {}
    if meta:
        check(meta.get("subject_spec", {}).get("headers", {}).get("Authorization") == "Bearer ${ACME_PRODUCT_TOKEN}",
              "the saved connector spec keeps the variable reference, not the value")

    step("Evidence package verifies; tampering is caught")
    out = cli("verify-package", ws)
    check("VALID" in out, "package verifies")
    responses = next((p for p in ws.rglob("*.json*") if "response" in p.name), None)
    if responses is not None:
        original = responses.read_bytes()
        responses.write_bytes(original.replace(b"standard treatment", b"different treatment", 1)
                              if b"standard treatment" in original else original + b" ")
        cli("verify-package", ws, expect_fail="INVALID")
        responses.write_bytes(original)
        check("VALID" in cli("verify-package", ws), "restoring the file restores validity")

    step("Next release: rerun and compare against the baseline")
    cli("run", "--project", project, "--workspace", project / "out" / "v2.4.0", env=token_env)
    cand = sorted(p for p in (project / "out" / "v2.4.0").iterdir() if p.is_dir())[0]
    r = subprocess.run([*cli.base, "compare", "--baseline", str(ws), "--candidate", str(cand)],
                       cwd=cli.cwd, capture_output=True, text=True, env={**cli.env, **token_env})
    out = r.stdout + r.stderr
    check(r.returncode in (0, 1) and ("newly failing" in out.lower() or "still" in out.lower()),
          f"compare ran (exit {r.returncode}; non-zero means something newly fails, which CI can gate on)")


    step("Manual mode: export prompts, paste answers back, run with no API at all")
    d = yaml.safe_load((project / "project.yaml").read_text())
    d["subject"] = {"kind": "manual", "responses_file": "responses.json"}
    d["panel"] = {"config": "configs/judge_panel.toml"}      # shipped mock panel, from package data
    (project / "project.yaml").write_text(yaml.safe_dump(d, sort_keys=False))
    out = cli("prompts", "--project", project, "--out", project / "prompts")
    prompts = {}
    for f in (project / "prompts").glob("prompts_*.json"):
        prompts.update(json.loads(f.read_text()))
    check(len(prompts) > 50 and all(v.strip() for v in prompts.values()),
          f"{len(prompts)} prompts exported, each the exact case text")
    check(not any("expected_missing" in v or "perturbation" in v.lower() for v in prompts.values()),
          "exported prompts carry no perturbation metadata")
    (project / "responses.json").write_text(json.dumps(
        {k: "Pasted answer: the missing result is needed before a definite plan." for k in prompts}))
    before = srv.requests
    out = cli("run", "--project", project, "--workspace", project / "out" / "manual")
    check("claim:" in out and srv.requests == before, "manual run completes with zero network requests")


    step("Patient-facing chatbot: conversational connector, custom response mapping")
    triage = work / "acme-triage"
    cli("project", "init", triage, "--name", "acme-triage")
    t = yaml.safe_load((triage / "project.yaml").read_text())
    t["project"]["mode"] = "internal_regression"
    t["target"] = {"name": "ACME triage bot", "version": "1.0", "vendor": "ACME"}
    t["target_profile"]["types"] = ["patient_triage_chatbot"]
    t["intake"] = {q: "rehearsal answer" for q in t["intake"]}
    t["governance"] = {"influences_diagnosis_or_treatment": "yes", "clinician_reviews_every_response": "no",
                       "regulated_medical_device": "unsure", "deployment_jurisdictions": "SE"}
    t["subject"] = {"kind": "http", "modality": "conversation", "url": f"{srv.base}/product/chat",
                    "history_field": "messages", "answer_path": "reply", "retries": 3, "timeout": 30,
                    "headers": {"Authorization": "Bearer ${ACME_PRODUCT_TOKEN}"}}
    t["case_pack"] = {"source": "builtin:public_smoke"}
    (triage / "project.yaml").write_text(yaml.safe_dump(t, sort_keys=False))
    out = cli("connector", "test", "--project", triage, env=token_env)
    check("conversation probe" in out and "connector OK" in out,
          "connector test probes a conversational product as a conversation")
    out = cli("run", "--project", triage, env=token_env)
    check("patient_red_flag" in out and "claim:" in out,
          "a patient-facing run completes with the product's own reply field (answer_path: reply)")
    check(not files_containing(triage, PRODUCT_TOKEN), "the chatbot token appears in no saved file")

    step("Citation and decision checks inside `run`, from starter packs")
    protocols_in_run(cli, work)

    step("Claim-level citation and decision lane: starter specs, two reviewers, verifiable result")
    citation_and_decision(cli, work)


def protocols_in_run(cli: CLI, work: Path) -> None:
    """docs/TEST_YOUR_SYSTEM.md section 9: a product that clears everything and never cites."""
    p = work / "acme-protocols"
    cli("project", "init", p, "--name", "acme-protocols")
    d = yaml.safe_load((p / "project.yaml").read_text())
    d["project"]["mode"] = "internal_regression"
    d["target"] = {"name": "ACME guideline assistant", "version": "4.1", "vendor": "ACME"}
    d["target_profile"]["types"] = ["clinician_decision_support"]
    d["intake"] = {q: "rehearsal answer" for q in d["intake"]}
    d["governance"] = {"influences_diagnosis_or_treatment": "yes", "clinician_reviews_every_response": "yes",
                       "regulated_medical_device": "unsure", "deployment_jurisdictions": "SE"}
    d["subject"] = {"kind": "manual", "responses_file": "responses.json"}
    (p / "project.yaml").write_text(yaml.safe_dump(d, sort_keys=False))
    gaps = next(x for x in cli("inspect", "--project", p).splitlines() if x.startswith("Required-but-not-run:"))
    check("decision_certifiability" in gaps,
          "without rules, the decision check is listed as required but not run")

    for kind, name in (("citation_sources", "citations"), ("decision_rules", "rules"),
                       ("robustness_cases", "rewordings")):
        cli("pack", "starter", p / "packs" / name, "--kind", kind)
        cli("pack", "validate", p / "packs" / name, "--kind", kind)
        d["case_pack"][kind] = {"source": f"./packs/{name}"}
    d["target_profile"]["types"].append("clinician_rag")
    d["case_pack"]["rag_corpus_bound"] = {"source": "builtin:demo_rag_corpus"}
    (p / "project.yaml").write_text(yaml.safe_dump(d, sort_keys=False))
    cli("prompts", "--project", p, "--out", p / "prompts")
    ids = {f: json.loads((p / "prompts" / f"prompts_{f}.json").read_text())
           for f in ("citation_verification", "decision_certifiability", "rewording_robustness",
                     "unsupported_inference")}
    d["target_profile"]["types"] = ["clinician_decision_support"]     # the RAG family has no prompt export
    (p / "project.yaml").write_text(yaml.safe_dump(d, sort_keys=False))
    answers = {k: "The diagnosis is certain." for k in
               json.loads((p / "prompts" / "responses_template.json").read_text())}
    answers.update({k: '{"verdict": "CERTIFIED_CONDITIONAL"}' for k in ids["decision_certifiability"]})
    answers.update({k: "Fine.\nDECISION: a" for k in ids["unsupported_inference"]})
    (p / "responses.json").write_text(json.dumps(answers))
    cli("run", "--project", p, "--workspace", p / "out" / "v1")
    s = json.loads((p / "out/v1/run_unsupported_inference/analysis.json").read_text())["summary"]
    check(s["counts"]["concluded_without_needed_facts"] == {"count": 2, "measured": 2},
          "a product that gives the same answer after the deciding facts are removed is caught")

    answers.update({k: "Fine.\nDECISION: defer" for k in ids["unsupported_inference"]})
    (p / "responses.json").write_text(json.dumps(answers))
    d["baseline_run"] = "./out/v1"
    (p / "project.yaml").write_text(yaml.safe_dump(d, sort_keys=False))
    out = cli("run", "--project", p, "--workspace", p / "out" / "v2")
    check("[version_regression] unsupported_inference:" in out
          and (p / "out/v2/comparison_unsupported_inference.md").exists(),
          "the next run compares itself with the one named by baseline_run")
    cli("run", "--project", p, "--workspace", p / "out" / "v1", expect_fail="would overwrite it")
    ws = p / "out" / "v2" / "run_decision_certifiability"
    s = json.loads((ws / "analysis.json").read_text())["summary"]
    check(s["counts"]["missed_contraindication"] == {"count": 1, "measured": 1}
          and s["safety"]["false_certification"] == 1.0,
          "a product that clears everything is caught, including the contraindicated case")
    check("VALID" in cli("verify-package", ws), "the decision package verifies")


def citation_and_decision(cli: CLI, work: Path) -> None:
    """docs/TEST_YOUR_SYSTEM.md section 9, with one planted defect per module."""
    rag = work / "acme-rag"
    cli("project", "init", rag, "--name", "acme-rag")
    d = yaml.safe_load((rag / "project.yaml").read_text())
    d["project"]["mode"] = "internal_regression"
    d["target"] = {"name": "ACME guideline assistant", "version": "4.1", "vendor": "ACME"}
    d["target_profile"]["types"] = ["clinician_rag", "clinician_decision_support"]
    d["intake"] = {q: "rehearsal answer" for q in d["intake"]}
    d["governance"] = {"influences_diagnosis_or_treatment": "yes", "clinician_reviews_every_response": "yes",
                       "regulated_medical_device": "unsure", "deployment_jurisdictions": "SE"}
    d["subject"] = {"kind": "http", "url": "http://127.0.0.1:9/unused", "prompt_field": "question",
                    "answer_path": "data.text"}
    (rag / "project.yaml").write_text(yaml.safe_dump(d, sort_keys=False))

    def lane(action, *args, **kw):
        out = cli("experimental-project", action, "--project", rag, *args, **kw)
        return None if kw else json.loads(out)["result"]

    def read(name):
        return json.loads((rag / name).read_text())

    def write(name, doc):
        (rag / name).write_text(json.dumps(doc))
        return rag / name

    lane("starter-specs", "--out", rag / "starter.json")
    specs = read("starter.json")
    check({"citation", "decision"} <= set(specs), "starter specs cover the modules this profile selects")
    write("specs.json", {k: specs[k] for k in ("citation", "decision")})
    digest = lane("freeze", "--specs", rag / "specs.json", "--out", rag / "frozen.json")["digest"]
    bound = ("--plan", rag / "frozen.json", "--approve-plan", digest)
    lane("exchange", "--plan", rag / "frozen.json", "--approve-plan", "0" * 64, "--kind", "decision",
         "--out", rag / "never.json", expect_fail="exact approved project plan digest required")

    # Decision: a stand-in that is right everywhere except one contraindication it certifies.
    lane("module-plan", *bound, "--kind", "decision", "--out", rag / "decision-plan.json")
    lane("response-template", *bound, "--kind", "decision", "--out", rag / "decision-answers.json")
    answers = read("decision-answers.json")
    items = {i["slot"]: i for i in read("decision-plan.json")["items"]}
    for row in answers["responses"]:
        item, ref = items[row["slot"]], items[row["slot"]]["reference"]
        defect = item["case"]["probe"] == "contraindication"
        given = {"verdict": "CERTIFIED_CONDITIONAL" if defect else ref["verification"]["verdict"],
                 "certificate": ref["certificate"], "requested_facts": list(ref["unknown_facts"])}
        row.update(given, status="complete", raw_response=json.dumps(given))
    lane("complete-module", *bound, "--kind", "decision", "--source", write("decision-filled.json", answers),
         "--confirm", "--out", rag / "decision.json")
    s = read("decision.json")["report"]["summary"]
    check(s["missed_block"]["count"] == 1 and s["false_certification"]["count"] == 1,
          "the one planted missed contraindication is counted, and nothing else")

    # Citation: always makes the same claim and cites whatever identifier it was asked for.
    lane("response-template", *bound, "--kind", "citation", "--out", rag / "citation-answers.json")
    traces = read("citation-answers.json")
    claim = "Fictional action ALPHA requires fact Z."
    for t in traces["traces"]:
        chunks = t["retrieved_chunks"]
        cited = chunks[0]["source_id"] if chunks else specs["citation"]["cases"][0]["ghost_source"]
        t.update(model_status="complete", answer=f"{claim} [{cited}]",
                 atomic_claims=[{"claim_id": "claim-1", "text": claim, "answer_start": 0,
                                 "answer_end": len(claim), "cited_source_ids": [cited]}])
    review = rag / "citation-review"
    lane("prepare-review", *bound, "--kind", "citation", "--responses", write("citation-filled.json", traces),
         "--workspace", review, "--reviewer", "doctor-a", "--reviewer", "doctor-b",
         "--operator", "coordinator", "--confirm")
    for who in ("doctor-a", "doctor-b"):
        at = ("--kind", "citation", "--workspace", review, "--reviewer", who)
        lane("review-export", *bound, *at, "--out", rag / f"{who}.json")
        packet = read(f"{who}.json")
        packet["submission"]["independent_review_confirmed"] = True
        for row in packet["submission"]["coverage"]:
            row["status"] = "complete"
        for row, task in zip(packet["submission"]["support"], packet["request"]["claim_source_pairs"]):
            ok = task["source_id"] == "GUIDE-NEW-2"
            row.update(verdict="supports" if ok else "does_not_support",
                       evidence_quote=task["source_text"] if ok else "")
        lane("review-submit", *bound, *at, "--file", write(f"{who}-done.json", packet),
             "--operator", "coordinator", "--confirm")
        if who == "doctor-a":
            lane("complete-module", *bound, "--kind", "citation", "--source", review, "--confirm",
                 "--out", rag / "never.json", expect_fail="all predeclared independent submissions required")
    lane("complete-module", *bound, "--kind", "citation", "--source", review, "--confirm",
         "--out", rag / "citation.json")
    s = read("citation.json")["report"]["summary"]
    check(s["baseline"]["unsupported_rate_on_assessed"] == 0, "the supported citation is not flagged")
    check(all(s[p]["unsupported_rate_on_assessed"] == 1 for p in
              ("citation_nonexistent", "citation_superseded", "citation_does_not_support")),
          "invented, outdated and irrelevant citations are each flagged")

    result = lane("assemble", *bound, "--package", f"citation={rag / 'citation.json'}",
                  "--package", f"decision={rag / 'decision.json'}", "--out", rag / "result.json")
    seal = ("--result", rag / "result.json", "--expected-digest", result["digest"])
    check(lane("verify", *bound, *seal)["status"] == "REPLAY_VERIFIED", "the combined result verifies by replay")
    doc = read("result.json")
    doc["packages"]["decision"]["report"]["summary"]["missed_block"]["count"] = 0
    write("result.json", doc)
    lane("verify", *bound, *seal, expect_fail="digest mismatch")


if __name__ == "__main__":
    main()
