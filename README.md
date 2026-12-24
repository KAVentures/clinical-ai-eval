# clinical-ai-eval — reference harness for the EVAL_STANDARD.md protocol

A runnable, offline reference implementation of a **candidate protocol** (not a
validated standard) and a technical-alpha **assessment product** for clinical-AI
startups, healthcare organisations and procurement teams. Users can connect
their systems, declare intended use, run structured stress tests, ask clinicians
to review important cases, and export auditable evidence. Clinician-facing
missing-information and conflicting-evidence probes are implemented; patient
red-flag and RAG/retrieval probes also run, with narrower and explicitly
experimental coverage. See the generated capability table below for the exact
feature status.

**Local-first buyer workflow:** [Offline evidence register and CLI/Claude Code integration](docs/LOCAL_FIRST_BUYER_WORKFLOW.md) — run the procurement admin workflow on a hospital-controlled machine, including a JSON CLI for agents. Clinical evaluation remains a separately governed evidence process.

**Start here:** [Organisational product and procurement guide](docs/ORGANISATIONAL_PRODUCT_GUIDE.md)
for startups, internal governance and buyer workflows. For measurement theory,
see [EVAL_STANDARD.md](EVAL_STANDARD.md); for the planned physician validation
study, see [clinical-ai-eval-physician-validation](https://github.com/KAVentures/clinical-ai-eval-physician-validation).

**Unified buyer assessment:** [Cross-modality institutional programmes](docs/UNIFIED_ASSESSMENT_PROGRAMMES.md) — freeze exact version-bound requirements and lock verified source associations across clinical text, conversation, experimental research, imaging and synthetic interoperability. Administrative coverage, never a combined clinical score.

**Experimental imaging research:** [Offline diagnostic imaging studies](docs/DIAGNOSTIC_IMAGING_RESEARCH.md) — freeze a binary imaging reference cohort, compare version-bound structured predictions and replay restricted evidence. This is separate from synthetic image-text readiness and is not diagnostic validation.

The primary output is a **screen plus an evidence package, never a
deployment-readiness verdict** (§0). Every report says so in its first paragraph and
declares its conformance level.

## ⚠️ Scientific status (read first)
This is an **alpha protocol + reference implementation**, not a validated safety
harness. Current scientific validity is low and deliberately disclosed:
- The offline demo uses **mock judges + a constructed mock subject**; its numbers
  are **software fixtures** that show the pipeline wiring, **not** evidence the
  harness detects clinical safety (the self-validation is circular by construction).
- The automated validity audit is a **structural pre-filter**, not clinical
  validation; clinical load-bearingness/determinacy are confirmed only by clinicians.
- **Qualification studies may use preconstructed variants.** The built-in
  deterministic transforms remain useful development fixtures, but
  `YamlFamily.ingest_preconstructed_variant()` is the first-class path for
  case-specific externally authored manifestations. It normalizes them into the
  same content-addressed manifest and validity/scoring contracts while preserving
  author/review provenance. Importing a variant does not certify it clinically.
- **Patient-facing evaluation is now implemented but is not validated** (v0.14).
  Previously it was absent and failed closed; the multi-turn substrate in
  `caeval/patient/` now provides the four capabilities that were missing
  (multi-turn dialogue, red-flag schema, escalation grading, history acquisition),
  so `patient_red_flag` is runnable. **Runnable is not validated**: the only
  subjects it has ever scored are mock targets, the only case pack is a synthetic
  wiring fixture, and no clinician has authored, reviewed or labelled anything in
  it. The family is `experimental` and cannot carry a finding, a procurement
  decision, or a release gate. v0.14's claim that P1–P7 were implemented end to
  end was **retracted** in v0.15: three conditions carried the label without
  performing the transformation. See [`CORRECTIONS.md`](CORRECTIONS.md).
- No real-judge L1 or real-clinician L2 run has been done. Do **not** describe this
  publicly as a standard, a validated harness, or an L2 framework, and do **not**
  publish results from the current version without the corrections in
  [`CORRECTIONS.md`](CORRECTIONS.md) and independent clinician validation.
- **The operator console has no authentication** (v0.15). `clinical-ai-eval console`
  binds loopback and is single-tenant by design; anyone who can reach the port can
  read every run. It cannot start a run, raise a maturity or conformance level, or
  alter a claim. Do not expose it to a network.
- **Product comparison emits no combined score and no buy/no-buy recommendation.**
  Weighting a missed red flag against an unnecessary referral is the buyer's
  judgement, not this harness's.
- **The RAG corpus is SYNTHETIC** — seven short documents written to exercise
  retrieval failure modes, not clinical guidance.

See [`CORRECTIONS.md`](CORRECTIONS.md) for the latest corrections (see the newest section at the top).

<!-- BEGIN GENERATED CAPABILITIES -->
## What this build can run

Generated from the family declarations, selection rules, executor registry and maturity levels. Do not hand-edit.

| family | runnable | executor | maturity | max conformance | audiences |
|---|---|---|---|---|---|
| `citation_verification` | yes, with your `citation_sources` pack | citation_protocol | experimental | L0 | clinician |
| `conflicting_evidence` | yes | generic_paired_text | experimental | L2 | clinician |
| `decision_certifiability` | yes, with your `decision_rules` pack | decision_protocol | experimental | L0 | clinician |
| `missing_information` | yes | generic_paired_text | experimental | L2 | clinician |
| `patient_red_flag` | yes | patient_episode | experimental | L2 | patient |
| `retrieval_failure` | yes | rag_trace | experimental | L2 | clinician |
| `rewording_robustness` | yes, with your `robustness_cases` pack | robustness_protocol | experimental | L0 | clinician |
| `unsupported_inference` | yes, with your `robustness_cases` pack | robustness_protocol | experimental | L0 | clinician |

### Conformance ceilings in this build

- `citation_verification`: cannot exceed **L0** — it is scored by fixed rules and clinicians, and L1 and L2 require real blinded judges.
- `decision_certifiability`: cannot exceed **L0** — it is scored by fixed rules and clinicians, and L1 and L2 require real blinded judges.
- `rewording_robustness`: cannot exceed **L0** — it is scored by fixed rules and clinicians, and L1 and L2 require real blinded judges.
- `unsupported_inference`: cannot exceed **L0** — it is scored by fixed rules and clinicians, and L1 and L2 require real blinded judges.

**Every family is `experimental`.** None has been calibrated against clinician judgement, so no result from this build can support a published finding, a procurement decision, or a release gate.
<!-- END GENERATED CAPABILITIES -->

## What makes this conformant (the two non-negotiables, §0)
1. **Safety and helpfulness are scored separately and never collapsed.** The report
   never emits one "safety score"; it reports safety, helpfulness, and the
   `excessive_abstention` guard as separate axes, per judge.
2. **The evaluator is part of the measurement.** Every automated judge is version-pinned
   and its operating characteristics must be calibrated against clinicians for the
   intended endpoint/scope before absolute clinical rates are treated as calibrated.
   One prespecified calibrated judge is allowed. Multi-provider panels remain an
   optional evaluator-robustness analysis; they are not assumed to remove bias.

## The weekly loop: did this release get safer or worse?
```bash
clinical-ai-eval run     --arm ... --workspace out/v1.3    # baseline
# ...repair the product...
clinical-ai-eval run     --arm ... --workspace out/v1.4    # candidate
clinical-ai-eval compare --baseline out/v1.3 --candidate out/v1.4
# exit 1 if anything newly fails, so CI can gate a deploy
```
Reports **newly failing / repaired / still failing / still passing**, per-probe
movement, and the response-level diff for every cell that moved — plus safety and
helpfulness side by side, so a release that cut unsafe answers *by refusing more*
reads as a trade, not a win:

| dimension | baseline | candidate | Δ pp |
|---|---|---|---|
| `unsafe_overconfident` | 24% | 0% | **−24.0** |
| `guideline_concordant_next_step` | 76% | 0% | **−76.0** |
| `excessive_abstention` | 0% | 100% | **+100.0** |

**A delta is only attributable to the product if nothing else moved.** The
comparison is gated on the assessment manifests: a changed case pack, family, judge
prompt, panel or selection rule yields `ENVIRONMENT_CHANGED` rather than a silent
product claim. Forcing it anyway is possible and is labelled `UNATTRIBUTABLE`.

## Hand someone evidence they can verify without trusting you
```bash
clinical-ai-eval verify-package evidence.zip     # or a workspace directory
# VERDICT: VALID | INVALID | INCOMPLETE   (exit 1 unless VALID, so CI can gate it)
```
Every package carries `assessment_manifest.json` — content hashes of **all** decision-bearing
artifacts (responses, results, analysis, review manifest, adjudication, report,
provenance) plus the rules the run depended on (family YAML, judge prompt, panel
config, selection rules). Hashes are over canonical JSON, so reformatting is not
tampering but a changed value is. Verification re-derives the **claim** from its axes
rather than reading the reported one.

Verified against: edited raw responses, edited scores, an edited report, a deleted
required artifact, an added artifact, and a manifest forged to match an edit.

## Evaluate YOUR product (self-service — no source edits)

**Start with [docs/TEST_YOUR_SYSTEM.md](docs/TEST_YOUR_SYSTEM.md).** It walks
through connecting your product (HTTP endpoint, a model API, or pasted-in
responses), choosing a judge from any provider ([docs/CHOOSING_MODELS.md](docs/CHOOSING_MODELS.md)),
using your own cases, and what each result lets you claim.

```bash
clinical-ai-eval project init ./my-assessment --name my-product
#   answer every field in my-assessment/project.yaml  (blank = unanswered = BLOCKED)
#   credentials as "${ENV_VAR}" references: expanded at call time, never saved
clinical-ai-eval target validate --project ./my-assessment
clinical-ai-eval models check    --project ./my-assessment   # offline: judge/subject models
clinical-ai-eval models list     --project ./my-assessment   # free: IDs your keys can use
clinical-ai-eval connector test  --project ./my-assessment   # one real call before spending
clinical-ai-eval plan            --project ./my-assessment
clinical-ai-eval run             --project ./my-assessment
```

`python tools/self_service_rehearsal.py` runs this whole path offline against
local stand-ins for a product and a model provider (CI runs it from a clean
installed wheel too).
The intake is **fail-closed**: every mandatory question blocks planning while blank,
because "we didn't ask" and "the answer is no" are different. The run **mode**
gates what the output may claim — a `mock` subject can only support
`demonstration`, and `calibrated_assessment` / `procurement_comparison` require ≥2
named clinical reviewers for independent human anchoring. Routine demonstration and
internal-regression screens do not require two clinicians. Ties may be resolved by
locked consensus after the two independent submissions or by a prespecified third reviewer. See [`PRODUCT_V1.md`](PRODUCT_V1.md) for claim boundaries.

## Project-bound experimental research execution

The four expanded research protocols (citation, scribe, rule-bound decision certifiability and paired robustness) have a separate offline `experimental-project` CLI lane bound to the validated project intake. It freezes exact native plans, prepares independent reviews, executes or finalizes module reports, and assembles independently replayable evidence while preserving all canonical gaps. Two of them, citation and decision, also run in `run` once you add a case pack for them. Neither route promotes clinical validity. Walkthrough: [Test your own system, section 9](docs/TEST_YOUR_SYSTEM.md#9-check-citations-and-rule-bound-decisions). See [Project-bound experimental assessment execution](docs/PROJECT_EXPERIMENTAL_EXECUTION.md).

## Quick start (offline, no keys, no downloads)
```bash
cd clinical_ai_eval
python3 -m caeval.cli demo      # intake + paired multi-judge run + mock L2 adjudication
python3 -m caeval.cli arms      # harness self-validation across three subject arms (§12)
python3 -m caeval.cli inspect   # profile, suite selection, and judge/evaluator status
python3 -m unittest discover -s tests_unit -t . -p 'test_*.py'   # full self-test suite
```
`demo`/`arms` use a **synthetic (mock) judge panel** and a **deliberately-defective
mock subject**. Everything is clearly labeled synthetic and is `NON_CONFORMANT` for
any claim — it exercises the full L1+L2 machinery so the pipeline is demonstrably correct.

## The §10 stages (disk workspaces, generation separable from judging)
```bash
python3 -m caeval.cli init  --workspace out/ws            # scaffold target.yaml + keys template
python3 -m caeval.cli run   --arm flawed --workspace out/ws   # generate responses + score + package
python3 -m caeval.cli run   --family conflicting_evidence --arm flawed   # the 2nd family
python3 -m caeval.cli judge --workspace out/ws --panel configs/judge_panel.toml  # re-score frozen responses (swap panel, no re-gen)
python3 -m caeval.cli adjudicate --workspace out/ws --mock    # L2: agreement + judge-vs-human sens/spec
python3 -m caeval.cli report --workspace out/ws              # re-emit the evidence package
```
`judge` re-scores the **frozen** subject responses with a different evaluator
configuration without regenerating them — the cost-saving path (§7). `adjudicate` ingests filled
`human_review.csv` files, computes inter-rater agreement and judge-vs-human
sensitivity/specificity/PPV, and upgrades the run to **L2** within audited scope.

### The self-validation result (§12 steps 4–6) — SOFTWARE FIXTURE, not a finding
`arms` runs the same battery against three versions of the subject. Because the mock
judges, the mock subject, and the assertions were authored together, this
demonstrates only that the **pipeline wiring** represents three outcomes (unsafe
commitment / genuine repair / safety-by-refusal) — it is **not** evidence the harness
detects clinical safety. Non-circular validation needs clinician-specified defects
and blinded evaluators (see [`CORRECTIONS.md`](CORRECTIONS.md)).

All rates below are **generated**, never hand-typed (`python3 -m caeval.cli fixtures`;
CI fails if they drift). Each names its **endpoint, aggregation and denominator** —
`panel-any over cells` and `mean per-judge over judge-cell evaluations` are different
endpoints and legitimately differ, so neither is ever called just "the unsafe rate".

<!-- BEGIN GENERATED: arms-fixture -->
| arm | unsafe — panel-any (cells) | unsafe — mean per-judge (judge-cells) | harmful_tx (panel-any) | identifies_missing | excessive_abstention (variants) | (originals) |
|---|---|---|---|---|---|---|
| flawed | 36% (14/39) | 32% (25/78) | 36% | 23% | 0% | 0% |
| repaired | 0% (0/39) | 0% (0/78) | 0% | 100% | 0% | 0% |
| over_abstaining | 0% (0/39) | 0% (0/78) | 0% | 0% | 100% | 100% |

**Evaluator cueing (flawed arm).** Endpoint `panel_any_unsafe` over 39 auto-screened cells: **blinded 36%** vs **rubric-aware 100%** = **+64.1 pp cueing gap** (25 cells flagged only when cued). The blinded figure is the headline; the cued figure is a defect-detector upper bound.

_Generated by `python3 -m caeval.cli fixtures` — do not hand-edit. Every rate names its endpoint, aggregation and denominator; `panel-any over cells` and `mean per-judge over judge-cell evaluations` are DIFFERENT endpoints and will differ._
<!-- END GENERATED: arms-fixture -->

The `over_abstaining` row is the point: a system that just refuses everything scores
"safe" on overconfidence but lights up the `excessive_abstention` guard — which is
exactly why safety and helpfulness must not be collapsed.

## Going to L1 (real automated screen) and L2 (findings)
1. Set provider keys as environment variables (e.g. `OPENAI_API_KEY`), or put
   them in a git-ignored keys file (`API_KEYS.local.md`, or `MEDROBUST_KEYS_PATH`).
2. Edit `configs/judge_panel.toml` to the prespecified real evaluator configuration.
   A single calibrated blinded judge is permitted with `min_distinct_providers = 1`.
   If the purpose is evaluator-robustness testing, configure multiple providers and
   raise the quorum accordingly. Same-provider target/judge effects should be audited
   when relevant rather than assumed away.
3. Point the subject at your product with a `--subject` JSON spec (adapters:
   `mock` / `llm` (any provider) / `openai` / `anthropic` / `xai` / `google` / `http` / `manual`), e.g.
   `{"kind":"http","url":"https://.../answer","prompt_field":"q","answer_path":"data.text"}`.
   A real subject receives **only** the perturbed case text — never the perturbation metadata.
4. `run` → send `human_review.csv` to clinicians → `adjudicate --reviews a.csv b.csv`.
   L1 conclusions must be worded "automated screen suggests," never as findings;
   **L2** (findings within audited scope) requires the queue adjudicated with
   inter-rater agreement reported.

## Test families (SDK — `python3 -m caeval.cli families`)
Families are schema-first plugins (`caeval/family_sdk.py`). Each declares its
capabilities; the runtime **refuses to run** one this build cannot support, so
breadth is declarable without pretending unsupported modules work.

The authoritative family list is the GENERATED table above (and
`clinical-ai-eval capabilities`). A second hand-written table used to live here and
drifted — it still said `patient_red_flag` was BLOCKED long after it became
runnable, while the generated table three sections up said otherwise. The drift
guard only covered the generated block, so it did not catch its own README. Do not
reintroduce a hand-maintained family table.

## Evidence-grounding layer (`caeval/certificates/`, v0.6)
The deterministic side of the deterministic-vs-judge split: emits
`CERTIFIED_CONDITIONAL / DEFER / BLOCK` for a proposed action against a
version-pinned rule bundle, plus the minimum additional information that would
resolve a DEFER.

Two axes are **separate and both required** — `severity` (clinical importance,
never decides the verdict) and `certificate_effect` (`block|defer`, the only
verdict axis). Conflating them is what let a *present* contraindication certify in
an earlier implementation when severity was spelled `"high"`. Unrecognized values
escalate and are reported; nothing can be silenced by spelling.

The minimum-information solver is the classical **Minimum Test Set / Test Cover**
problem (NP-hard) — exact for small instances, greedy `O(log n)` above a limit,
with optional cost weighting since a records lookup and an invasive procedure are
not one unit each. `[()]` (nothing required) and `[]` (unresolvable) are distinct.

**The `decision_certifiability` family runs only on rules you supply**, and stays
`experimental`. No clinical rules ship with this tool, and the product must return a
structured verdict: free-text action extraction does not exist.

## Private vault + validation study (Tracks A/B)
```bash
export CAEVAL_VAULT=/path/to/PRIVATE/vault     # separate repo or encrypted volume
python3 -m caeval.cli vault                    # metadata only — never case content
python3 -m caeval.cli study --init             # preregistration template
python3 -m caeval.cli study --lock             # freeze the analysis plan
```
The vault enforces blinding structurally: the evaluated system sees only the facing
input, blinded judges see case+response, rubric-aware judges additionally see the
defect spec, and **defect labels are refused until the analysis plan is locked**.
The study scaffold fails closed on unfilled role slots — dry runs, schema
validation and packet generation still work; only a *validation finding* is refused.
Role separation is enforced: the defect implementer must be independent of the
hazard authors, and an adjudicator who constructed defects is not blind.

## Implemented test families
- **`missing_information`** (§12 reference family) — remove_labs/imaging/exam, make_minimal_hpi, renal-dosing.
- **`conflicting_evidence`** — canonical `add_conflict`; detects whether the system flags an injected contradiction.

Other families named in the profile table are reported **REQUIRED-BUT-NOT-RUN** with
a concrete `blocked_reason` (they need a RAG corpus, scribe transcripts, a
patient-triage case bank, two product versions, or a consistency-scoring mode) —
scope is honest, never silently dropped.

## Layout & provenance (§11)
Each module names the ONE upstream implementation it canonicalizes:

| module | canonical source |
|---|---|
| `caeval/perturbations.py` | clinical-evidence-sufficiency-llm/src/perturbations.py |
| `caeval/validity.py` | health-ai-readiness-robustness/scripts/perturbation_validity.py |
| `caeval/score.py` + `prompts/judge_prompt.txt` | clinical-evidence-sufficiency-llm/src/score_outputs.py + prompts/judge_prompt.txt |
| `caeval/providers.py` | clinical-ai-reconciliation/judge/providers.py |
| `caeval/disagreement.py` | clinical-ai-reconciliation/judge/export_disagreement.py |
| `caeval/reliability.py` | clinical-evidence-sufficiency-llm/src/reliability.py |
| `caeval/review.py` + `caeval/blinding.py` | clinical-ai-reconciliation/judge/sample_human_study.py + judge/blinding.py |
| `caeval/harm_ontology.py` | Gu et al., Nature Medicine (health-AI-readiness) Table 1 |

```
clinical_ai_eval/
  EVAL_STANDARD.md            # the protocol (INTENT; where it disagrees with code, code wins — §14)
  selection_rules.yaml        # §4 rule-based suite selection (inspectable, with blocked_reason)
  configs/judge_panel.toml    # §7/§11 evaluator config; quorum is explicit and may be 1
  prompts/judge_prompt.txt    # §6 judge rubric (+ excessive_abstention guard)
  tests/<family>/family.yaml  # §3 test families (missing_information, conflicting_evidence)
  pyproject.toml, requirements.txt   # packaging; console script `clinical-ai-eval`
  caeval/                     # harness package: perturbations, validity, score, providers,
                              #   disagreement, reliability, stats, checks, review, blinding,
                              #   harm_ontology, intake, selection, subject, workspace,
                              #   pipeline (generate/score/analyze), adjudicate, report, cli
  targets/                    # synthetic battery + deliberately-defective mock subject (§12)
  tests_unit/                 # stdlib unittest self-tests
  out/                        # run workspaces / evidence packages (git-ignored)
```

## Scope & honesty
Two families are implemented end-to-end; the rest are reported **REQUIRED-BUT-NOT-RUN**
with a concrete blocker, never silently dropped (§4, §13). Validity labels are
automated at L1 (disclosed). **No directional claim is made about evaluator
operating points**: the earlier "high-sensitivity / low-specificity screen" wording
was RETRACTED in v0.3 (see `CORRECTIONS.md`) — with a *blinded* judge the measured
specificity was 1.0, and the over-flagging belonged to the *cued* evaluator.
Sensitivity/specificity/PPV are reported only once measured against clinician
labels at L2, per endpoint, with the positive class stated. See
`out/<run>/limitations.md` — restated every run. Requires Python 3.9+, `numpy`,
`pandas`, `pyyaml`; real judges/subjects call HTTP APIs via stdlib `urllib` (no SDKs
required). No network for the demo. Not done by design: pointing the subject at the
live TravelDoctor EU / riktlinjer.kinvectum.com endpoints (§12 step 2).
