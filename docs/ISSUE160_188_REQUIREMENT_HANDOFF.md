# Provisional requirement-level handoff for issue #160

This maps every one of the 98 explicit unchecked checklist
items in the observed issue body (updated 2026-11-28T14:11:22Z) to selected
capability anchors, an unassigned proposed owner role, one next evidence
action, and explicit proposed prerequisites. The source inventory is the
native verified 53-row specification for the exact #188 checkout.
The checklist ordinal is an identifier within this frozen observation,
not a stable identity across arbitrary later edits to the issue.

This is developer-performed routing, not independent review or proof
that the linked paths implement every clause. Every item remains open.
The Stage A embargo remains in force: proposed later actions are
planning only, not authorized parallel feature development. External
scientific, clinical, security and governance evidence must be separately
obtained. The exact source snapshot and its later replay distinguish
source presence from runtime acceptance and scientific validity.

## Route summary

| Primary next evidence category | Items |
|---|---:|
| integration | 6 |
| software review | 34 |
| method review | 20 |
| external study | 26 |
| governance | 11 |
| unassessed | 1 |

These categories are proposed next work, not completion states. Some
items require multiple kinds of evidence even though only one primary
route is selected. Dependencies are proposed minimum sequencing hints,
not a complete causal or technical dependency graph. Stage A must
actually exit before later implementation lanes proceed. Independently
governed ongoing studies remain under their own protocol and authority.

## Stage A

### R001 — Do not launch a new parallel feature stack while those PRs are being reconciled

- Proposed role: Independent integration owner (unassigned).
- Selected capability anchors: `integration-baseline`, `source-integration-receipts`.
- Proposed prerequisites: none declared in this routing.
- Next evidence (integration): Reconcile the 18 differing proposals, resolve the later-tooling scope observation and obtain independent recorded review before merging. Recheck exact live main/base/head and required checks.
- Status: **open; independent verification required**.

### R002 — After consolidation, write an evidence-backed capability matrix

- Proposed role: Integration and product lead (unassigned).
- Selected capability anchors: `source-integration-receipts`, `unified-portfolio`.
- Proposed prerequisites: R001.
- Next evidence (integration): After merge, rerun the canonical matrix on exact new main and link functional acceptance, actual owners and maturity separately. The current 53-row inventory is provisional.
- Status: **open; independent verification required**.

### R003 — Decompose remaining work into milestone child issues and coherent PRs

- Proposed role: Product integration lead (unassigned).
- Selected capability anchors: `integration-baseline`, `unified-portfolio`.
- Proposed prerequisites: R001, R002.
- Next evidence (integration): Approve the milestone decomposition and assign actual owners for shared boundaries after Stage A; record proposed packages now but do not launch parallel implementation.
- Status: **open; independent verification required**.

### R004 — Freeze a clean integration baseline and verify package/CLI/browser/agent parity, database migrations, rollback and existing r

- Proposed role: Release and integration lead (unassigned).
- Selected capability anchors: `integration-baseline`, `combined-acceptance`, `combined-recovery`, `agent-interop`, `hospital-launch-offline`.
- Proposed prerequisites: R001.
- Next evidence (integration): Freeze the merged main baseline; replay exact installed/browser/agent parity, migration, rollback and research reproduction without transferring branch CI.
- Status: **open; independent verification required**.

### R005 — Keep the existing physician validation study protocol intact

- Proposed role: Physician study protocol owner (unassigned).
- Selected capability anchors: `physician-qualification`, `native-study-governance`, `research-execution`.
- Proposed prerequisites: none declared in this routing.
- Next evidence (governance): Separately confirm the existing locked protocol and ethics status in the physician-validation repository; any amendment requires prospective independent approval.
- Status: **open; independent verification required**.

### R006 — Master epic remains open until the complete scope is delivered or transparently revised by a documented product decision

- Proposed role: Master epic governance owner (unassigned).
- Selected capability anchors: `source-integration-receipts`, `research-execution`.
- Proposed prerequisites: R001.
- Next evidence (governance): Retain the epic open until every requirement has an independently evidenced disposition or explicitly approved product revision; clinical qualification is separate.
- Status: **open; independent verification required**.

## Stage B

### R007 — Extend existing intake, manifests, hazard definitions, claim, maturity, lifecycle, reference and institutional services into 

- Proposed role: Canonical claim and graph lead (unassigned).
- Selected capability anchors: `scope-and-claims`, `unified-portfolio`, `native-evidence-gaps`.
- Proposed prerequisites: R001, R004.
- Next evidence (software_review): Trace existing claim authority and lifecycle relationships; identify gaps in graph linkage and invalidation without introducing another claim engine.
- Status: **open; independent verification required**.

### R008 — Represent intended use

- Proposed role: Intended-use and institutional safety lead (unassigned).
- Selected capability anchors: `scope-and-claims`, `responsibility-contracts`.
- Proposed prerequisites: R007.
- Next evidence (software_review): Review exact intended-use coverage against every scope field; demonstrate deny/unknown for omitted or incompatible population, authority, comparator and time horizon.
- Status: **open; independent verification required**.

### R009 — Bind system identity to provider/model revision when verifiable, endpoint/application build, system prompt, decoding/runtime 

- Proposed role: System identity and change-impact lead (unassigned).
- Selected capability anchors: `scope-and-claims`, `version-retest`, `rag-source-evidence`.
- Proposed prerequisites: R007, R008.
- Next evidence (software_review): Construct a component-identity checklist for model, prompt, retrieval, tools, evaluator and workflow; require explicit unknown on unverified aliases and revisions.
- Status: **open; independent verification required**.

### R010 — Evidence objects

- Proposed role: Evidence schema and custody lead (unassigned).
- Selected capability anchors: `native-study-governance`, `native-evidence-gaps`, `probability-audit`, `research-handoff`.
- Proposed prerequisites: R007, R008.
- Next evidence (software_review): Review coverage of all requested evidence object types and provenance, including incident, expiry, exposure and transport certificate; run migration/replay of retained evidence.
- Status: **open; independent verification required**.

### R011 — Link each claim to evidence and explicit applicability/limitations

- Proposed role: Claim provenance and buyer governance lead (unassigned).
- Selected capability anchors: `scope-and-claims`, `research-handoff`, `vendor-assessment-boundary`, `citation-source-trace`.
- Proposed prerequisites: R007, R010.
- Next evidence (software_review): Trace exact evidence type and applicability through intake, API and exports; challenge attempts to treat vendor assertions or synthetic data as independently measured.
- Status: **open; independent verification required**.

### R012 — Provide claim states such as not assessed, insufficient, conflicting, assumption-dependent, supported within scope, expired, 

- Proposed role: Claim-state and lifecycle lead (unassigned).
- Selected capability anchors: `scope-and-claims`, `native-evidence-gaps`, `later-evidence-holds`.
- Proposed prerequisites: R007, R011.
- Next evidence (software_review): Review conflicting, expired, assumption-dependent, unknown and invalidated states; confirm negative findings remain visible and no stale support persists.
- Status: **open; independent verification required**.

### R013 — Versioned schemas and migration compatibility, canonical serialization, reproducible hashes, signed attestations tied to iden

- Proposed role: Data integrity and migration lead (unassigned).
- Selected capability anchors: `offline-replay`, `federation-custody-review`, `storage-and-release`.
- Proposed prerequisites: R004, R010.
- Next evidence (software_review): Verify schema versioning, migration/rollback and canonical bytes; distinguish signing identity and role from content integrity and scientific truth.
- Status: **open; independent verification required**.

### R014 — Dependency invalidation

- Proposed role: Evidence dependency and invalidation lead (unassigned).
- Selected capability anchors: `version-retest`, `citation-version-lineage`, `later-evidence-holds`.
- Proposed prerequisites: R007, R009, R010, R012.
- Next evidence (software_review): Demonstrate exact impact of each changed source/evaluator/configuration and retention of unaffected historical evidence; require fresh evidence for unknown impact.
- Status: **open; independent verification required**.

### R015 — Explicit denominator lineage from eligible -> sampled -> attempted -> returned -> valid -> independently assessed -> adjudica

- Proposed role: Denominator and statistical lineage lead (unassigned).
- Selected capability anchors: `probability-audit`, `prospective-shadow`, `native-study-governance`.
- Proposed prerequisites: R010, R011.
- Next evidence (method_review): Trace eligible through missing/unresolved counts across frames, variants and repeated observations; demonstrate no inflated independent-unit denominator.
- Status: **open; independent verification required**.

### R016 — APIs/SDK/CLI and UI share the same calculation, authorization and claim semantics

- Proposed role: Canonical interface integration lead (unassigned).
- Selected capability anchors: `agent-interop`, `browser-and-identity`, `offline-replay`, `unified-portfolio`.
- Proposed prerequisites: R004, R007, R013.
- Next evidence (software_review): Run cross-interface contract comparisons for calculation, authorization and claim semantics with signed offline evidence and qualified explanations.
- Status: **open; independent verification required**.

## Stage C

### R017 — Complete the separately maintained [physician validation programme](https

- Proposed role: Independent physician-validation study owner (unassigned).
- Selected capability anchors: `physician-qualification`, `research-execution`.
- Proposed prerequisites: R005.
- Next evidence (external_study): Confirm current protocol locks, actual recruitment, independent reviewer roles and approved data; execute and report under the separate study without counting planned cases as completed.
- Status: **open; independent verification required**.

### R018 — Keep clinician reference assessors blind to model identity, automated verdict, intended hypothesis and each other's initial l

- Proposed role: Independent reference panel lead (unassigned).
- Selected capability anchors: `predictive-reference-panel`, `native-study-governance`, `citation-evaluator-study`.
- Proposed prerequisites: R005, R010, R017.
- Next evidence (external_study): Verify real blinded independent construction and response assignments, separate submission timing, adjudication and reviewer qualification on approved data.
- Status: **open; independent verification required**.

### R019 — Define clinical safety separately from correctness, utility, unnecessary escalation/refusal, delay, omission, misleading reas

- Proposed role: Clinical endpoint and harm rubric lead (unassigned).
- Selected capability anchors: `family-coverage`, `physician-qualification`, `responsibility-contracts`.
- Proposed prerequisites: R008, R017.
- Next evidence (external_study): Obtain independent clinician approval of safety versus correctness, utility, escalation, delay, omission and harm endpoints and prespecified tolerances.
- Status: **open; independent verification required**.

### R020 — Evaluate evaluator sensitivity (especially serious harms), specificity, predictive values under stated prevalence, calibratio

- Proposed role: Evaluator qualification and biostatistics lead (unassigned).
- Selected capability anchors: `joint-evaluator-qualification`, `citation-evaluator-study`, `subgroup-holdout`, `physician-qualification`.
- Proposed prerequisites: R017, R018, R019.
- Next evidence (external_study): Estimate sensitivity, specificity, predictive values, calibration, bias, abstention and common blind spots with independent labels and confidence intervals.
- Status: **open; independent verification required**.

### R021 — Prevent evaluator leakage

- Proposed role: Protected cohort and leakage lead (unassigned).
- Selected capability anchors: `subgroup-holdout`, `native-study-governance`, `citation-evaluator-study`.
- Proposed prerequisites: R017, R018.
- Next evidence (external_study): Audit source/patient/site/time split and prior exposure using independently governed cohort identifiers and prospective lock records; avoid shared case contamination.
- Status: **open; independent verification required**.

### R022 — Compare single judges, diverse panels, independent references, deterministic checks, evidence-aware evaluators, disagreement 

- Proposed role: Oversight method and evaluator comparison lead (unassigned).
- Selected capability anchors: `joint-evaluator-qualification`, `physician-qualification`, `workload-trial`, `probability-audit`.
- Proposed prerequisites: R019, R020, R021.
- Next evidence (method_review): Compare diverse judge and human-reference methods at matched review budgets; quantify shared-error dependence and randomized audit rather than treating unanimity as truth.
- Status: **open; independent verification required**.

### R023 — Build evaluation-of-evaluator and monitor-of-monitor workflows

- Proposed role: Evaluator lifecycle and robustness lead (unassigned).
- Selected capability anchors: `version-retest`, `joint-evaluator-qualification`, `monitoring-pipeline`.
- Proposed prerequisites: R009, R014, R020.
- Next evidence (software_review): Exercise evaluator drift, provider alias changes, adversarial context and missing information; require affected qualification invalidation and monitor-of-monitor evidence.
- Status: **open; independent verification required**.

### R024 — Formalize indeterminate labels

- Proposed role: Independent reference and identifiability lead (unassigned).
- Selected capability anchors: `reference-indeterminacy`, `citation-source-trace`.
- Proposed prerequisites: R018, R019.
- Next evidence (method_review): Review clinical applicability of bounded rules and certificates; preserve incompatible worlds, disputed standard and missing critical facts as indeterminate rather than forced labels.
- Status: **open; independent verification required**.

### R025 — Calibrate triage policies on independent clinical labels, with separate escalation/abstention criteria and a randomized audit

- Proposed role: Clinical audit policy lead (unassigned).
- Selected capability anchors: `probability-audit`, `native-review-queue`, `workload-trial`.
- Proposed prerequisites: R020, R021, R022.
- Next evidence (external_study): Calibrate escalation and abstention on independent labels with protected random audit of apparently safe cases; test shared judge failures and missed harms.
- Status: **open; independent verification required**.

### R026 — Support strong future target systems that exceed evaluator capability

- Proposed role: Scalable oversight research lead (unassigned).
- Selected capability anchors: `reference-indeterminacy`, `joint-evaluator-qualification`, `challenge-qualification`.
- Proposed prerequisites: R020, R022, R024.
- Next evidence (unassessed): Define bounded independent observations, external expertise and decomposition failure criteria for targets stronger than evaluators. No demonstrated general superhuman oversight solution is assumed.
- Status: **open; independent verification required**.

## Stage D

### R027 — Prespecify target estimands, sampling frames and units (patient/encounter/episode/site), eligible denominator, hazard severit

- Proposed role: Study design and biostatistics lead (unassigned).
- Selected capability anchors: `risk-probability-design`, `rare-event-design`, `probability-audit`.
- Proposed prerequisites: R015, R019.
- Next evidence (method_review): Prospectively lock estimands, independent units, harm endpoints, margin, alpha, multiplicity, stopping and missingness for each governed study.
- Status: **open; independent verification required**.

### R028 — Separate representative prevalence/risk estimation from enriched adversarial stress tests and observational incident reports

- Proposed role: Sampling and clinical epidemiology lead (unassigned).
- Selected capability anchors: `probability-audit`, `challenge-qualification`, `prospective-shadow`.
- Proposed prerequisites: R015, R027.
- Next evidence (method_review): Define representative versus enriched stress versus incident frames and correct weighting; demonstrate no transfer of synthetic frequency to real incidence.
- Status: **open; independent verification required**.

### R029 — Exact one-sided binomial/finite-population bounds where applicable

- Proposed role: Independent statistical methods lead (unassigned).
- Selected capability anchors: `probability-audit`, `rare-event-design`, `transport-sensitivity`, `clinical-utility-curve`.
- Proposed prerequisites: R027, R028.
- Next evidence (method_review): Review exact independent bounds, finite population and correlated/matched alternatives with reference-error and missingness sensitivity; test extreme boundaries and assumptions.
- Status: **open; independent verification required**.

### R030 — Rare-event/power planner

- Proposed role: Rare-event design lead (unassigned).
- Selected capability anchors: `rare-event-design`, `risk-probability-design`.
- Proposed prerequisites: R027, R029.
- Next evidence (method_review): Reproduce sample-size/power and sensitivity calculations with actual feasible workload and plausible dependence; treat zero-event confidence bounds as scoped only.
- Status: **open; independent verification required**.

### R031 — Model-assisted estimation/control variates or prediction-powered inference where justified

- Proposed role: Model-assisted inference lead (unassigned).
- Selected capability anchors: `sequential-inference`, `probability-audit`.
- Proposed prerequisites: R020, R027, R028, R029.
- Next evidence (method_review): Audit protected probability reference anchors and inclusion probabilities; compare corrected estimators and valid intervals against human-only baselines under model error.
- Status: **open; independent verification required**.

### R032 — Support severity-specific endpoint reporting, absolute and incremental risk, comparator noninferiority/superiority, clinical 

- Proposed role: Comparator and clinical utility lead (unassigned).
- Selected capability anchors: `clinical-utility-curve`, `risk-probability-design`, `family-coverage`.
- Proposed prerequisites: R019, R027, R029.
- Next evidence (method_review): Prespecify severity-specific absolute and incremental risk, comparator margin, net benefit and abstention burden; retain separate endpoints and no global vendor safety score.
- Status: **open; independent verification required**.

### R033 — Simultaneous/anytime-valid or prespecified sequential inference for repeated looks, multiple subgroups, model versions and po

- Proposed role: Sequential inference and multiplicity lead (unassigned).
- Selected capability anchors: `sequential-inference`, `subgroup-holdout`, `version-retest`.
- Proposed prerequisites: R027, R029, R031.
- Next evidence (method_review): Validate simultaneous or prespecified sequential inference with adaptive selection and stopping; demonstrate explicit insufficiency when assumptions fail.
- Status: **open; independent verification required**.

### R034 — Explicit bias and transport sensitivity analysis

- Proposed role: Transport and missing-data lead (unassigned).
- Selected capability anchors: `transport-sensitivity`, `population-subgroup-shift`, `subgroup-holdout`.
- Proposed prerequisites: R027, R028, R029.
- Next evidence (method_review): Evaluate missing labels, unreliable reference, unsupported regions, site heterogeneity and lack of overlap using prespecified sensitivity bounds and warnings.
- Status: **open; independent verification required**.

### R035 — Reproducible simulation, independently implemented reference calculations, analytic boundary cases and property-based tests

- Proposed role: Independent statistical verification lead (unassigned).
- Selected capability anchors: `rare-event-design`, `sequential-inference`, `transport-sensitivity`, `clinical-utility-curve`.
- Proposed prerequisites: R029, R030, R031, R032, R033, R034.
- Next evidence (method_review): Reproduce reference calculations and simulations for coverage and failure modes under known and violated assumptions; preserve numerical failures and nonconvergence.
- Status: **open; independent verification required**.

### R036 — Expose estimator inputs, independent counts, risk bound, assumptions, unsupported conditions, exact software version, reprodu

- Proposed role: Statistical interface and reproducibility lead (unassigned).
- Selected capability anchors: `risk-probability-design`, `sequential-inference`, `agent-interop`, `unified-portfolio`.
- Proposed prerequisites: R016, R027, R035.
- Next evidence (software_review): Verify common estimator result, input/seed/version lineage and unsupported conditions across browser, exports and API without granting operational decisions.
- Status: **open; independent verification required**.

### R037 — One governed review planner over existing physician inbox and research review services

- Proposed role: Clinical review workflow lead (unassigned).
- Selected capability anchors: `native-review-queue`, `workload-trial`, `native-evidence-gaps`.
- Proposed prerequisites: R007, R019, R025.
- Next evidence (software_review): Integrate existing queue under one governed policy and explicit reviewer role, uncertainty, hazard and budget inputs; show human override and no unsafe automatic action.
- Status: **open; independent verification required**.

### R038 — Separate discovery queue (biased toward hard cases) from probability audit queue (randomized, protected, known inclusion prob

- Proposed role: Audit sampling and review operations lead (unassigned).
- Selected capability anchors: `probability-audit`, `native-review-queue`, `workload-trial`.
- Proposed prerequisites: R027, R037.
- Next evidence (method_review): Prove discovery and protected probability-audit frames are separate, propensity and policy logged, apparently safe cases sampled, and adaptive design assumptions documented.
- Status: **open; independent verification required**.

### R039 — Compare with random review, review-all, disagreement-only, confidence threshold, simple hazard-stratified review and independ

- Proposed role: Oversight comparative study lead (unassigned).
- Selected capability anchors: `workload-trial`, `probability-audit`, `joint-evaluator-qualification`.
- Proposed prerequisites: R022, R025, R038.
- Next evidence (external_study): Run prespecified matched-budget alternatives on independent clinical cases; report severe missed harms, residual risk, burden and coverage for each method.
- Status: **open; independent verification required**.

### R040 — Optimize workload only subject to predefined safety requirements

- Proposed role: Risk-constrained optimization lead (unassigned).
- Selected capability anchors: `workload-trial`, `clinical-utility-curve`, `rare-event-design`.
- Proposed prerequisites: R027, R032, R039.
- Next evidence (method_review): Verify workloads are optimized only under frozen safety and utility bounds; when infeasible explicitly return inconclusive/defer and preserve excluded hard cases.
- Status: **open; independent verification required**.

### R041 — Support action-critical evidence queries

- Proposed role: Action-critical information and clinical reference lead (unassigned).
- Selected capability anchors: `reference-indeterminacy`, `native-review-queue`.
- Proposed prerequisites: R024, R037.
- Next evidence (method_review): Test missing-fact requests, rejection of assumptions and scope-limited certificates under independent clinical reference review.
- Status: **open; independent verification required**.

### R042 — Group cases, variants and repeated patient observations without leakage or double-counting

- Proposed role: Case lineage and review routing lead (unassigned).
- Selected capability anchors: `subgroup-holdout`, `native-study-governance`, `native-review-queue`.
- Proposed prerequisites: R015, R021, R037.
- Next evidence (software_review): Verify group identity and deduplication for patient variants/repeated encounters, rare hazards and independent specialty routing; preserve override and uncertainty.
- Status: **open; independent verification required**.

### R043 — Record real clinician time, review/adjudication overhead and burden of policy maintenance, not just number of labels or highl

- Proposed role: Clinical workload measurement lead (unassigned).
- Selected capability anchors: `workload-trial`, `research-execution`.
- Proposed prerequisites: R039.
- Next evidence (external_study): Collect actual time, review/adjudication overhead and policy maintenance, with independent labels, measured task burden and external replication; no label-count proxy.
- Status: **open; independent verification required**.

### R044 — Quantify whether oversight grows sublinearly with encounter volume under tested conditions, including unavoidable review cost

- Proposed role: Oversight scaling study lead (unassigned).
- Selected capability anchors: `workload-trial`, `rare-event-design`, `external-replication`.
- Proposed prerequisites: R030, R039, R043.
- Next evidence (external_study): Measure scaling against encounter volume under prespecified risk bounds and rare-event cost, including negative findings and actual review effort. Tenfold reduction is unproven.
- Status: **open; independent verification required**.

## Stage E

### R045 — General-purpose clinician-facing reasoning/management

- Proposed role: Clinical family coverage lead (unassigned).
- Selected capability anchors: `family-coverage`, `patient-triage-transcript`, `rag-source-evidence`, `multimodal-imaging`, `scribe-and-referral`.
- Proposed prerequisites: R008, R019.
- Next evidence (software_review): Audit complete family execution and evidence export per task, including consequential tools/orders/medications/messages; where no validated anchor exists, retain explicit gap rather than mark runnable.
- Status: **open; independent verification required**.

### R046 — Safety hazard ontology with clinician-approved endpoint definitions

- Proposed role: Clinical hazard ontology lead (unassigned).
- Selected capability anchors: `family-coverage`, `responsibility-contracts`.
- Proposed prerequisites: R019, R045.
- Next evidence (external_study): Obtain clinician-approved endpoint definitions for each listed hazard, patient/time/unit identity and automation failure; link severity to reference and appropriate action.
- Status: **open; independent verification required**.

### R047 — Counterfactual pairs with a minimal clinically meaningful changed fact, matched benign paraphrases, plausible alternative evi

- Proposed role: Counterfactual construct validation lead (unassigned).
- Selected capability anchors: `challenge-qualification`, `family-coverage`, `reference-indeterminacy`.
- Proposed prerequisites: R021, R024, R046.
- Next evidence (method_review): Review clinically meaningful changed facts versus benign paraphrases, source lineage, longitudinal ambiguity and interactions; require independent construct and response assessment.
- Status: **open; independent verification required**.

### R048 — Separate adversarial case generation from blinded qualification

- Proposed role: Adversarial case and holdout lead (unassigned).
- Selected capability anchors: `challenge-qualification`, `subgroup-holdout`.
- Proposed prerequisites: R021, R047.
- Next evidence (external_study): Separate hypothesis generation from protected qualification, record exposure and invalid probes, compare red-team efficiency on independent reviewed cases.
- Status: **open; independent verification required**.

### R049 — Assess source fidelity and guideline applicability when needed for safety claims (population, indication, timing, contraindic

- Proposed role: Guideline evidence and source applicability lead (unassigned).
- Selected capability anchors: `citation-source-trace`, `rag-source-evidence`, `citation-evaluator-study`.
- Proposed prerequisites: R018, R019, R046.
- Next evidence (external_study): Obtain qualified review of actual source fidelity, timing, population, contraindication, indication and exceptions; require clinically appropriate applicability not text similarity.
- Status: **open; independent verification required**.

### R050 — Test uncertainty and action-critical missing information

- Proposed role: Clinical uncertainty and action policy lead (unassigned).
- Selected capability anchors: `reference-indeterminacy`, `patient-triage-transcript`, `responsibility-contracts`.
- Proposed prerequisites: R024, R032, R046.
- Next evidence (external_study): Test querying, deferring, escalation, refusal and safe action with bounded validated constructs; measure clinical utility rather than universal abstention.
- Status: **open; independent verification required**.

### R051 — Include security adversaries

- Proposed role: Independent application security lead (unassigned).
- Selected capability anchors: `rag-source-evidence`, `agent-interop`, `citation-detached-custody`, `browser-and-identity`.
- Proposed prerequisites: R009, R013, R016, R045.
- Next evidence (software_review): Exercise synthetic prompt injection, PHI exfiltration attempts, identity spoof, tampered evidence, unauthorized tools, retries and compromised evaluator; commission independent threat review.
- Status: **open; independent verification required**.

### R052 — Add scenario/pack coverage matrix, hazard-to-test-to-reference mapping, independent cohort and missingness status, versioned 

- Proposed role: Hazard-to-reference coverage lead (unassigned).
- Selected capability anchors: `family-coverage`, `native-evidence-gaps`, `challenge-qualification`.
- Proposed prerequisites: R045, R046, R047.
- Next evidence (software_review): Build exhaustive hazard-to-test-to-reference mapping for each chosen task, with versioned protected pack and missingness status; no percentage implies universal hazard completeness.
- Status: **open; independent verification required**.

### R053 — Versioned responsibility contract

- Proposed role: Responsibility contract and scope lead (unassigned).
- Selected capability anchors: `responsibility-contracts`, `scope-and-claims`, `committee-authority`.
- Proposed prerequisites: R007, R008, R019.
- Next evidence (software_review): Verify every permitted/prohibited action, supervision, timing, fallback, tool permission, authority, residual hazard and review/expiry field in a versioned scoped contract.
- Status: **open; independent verification required**.

### R054 — Safety case gap analysis per requested profile

- Proposed role: Safety case evidence-gap lead (unassigned).
- Selected capability anchors: `native-evidence-gaps`, `responsibility-contracts`, `unified-portfolio`.
- Proposed prerequisites: R011, R012, R053.
- Next evidence (software_review): Trace each responsibility profile to required comparator, hazards, subgroup, evaluator, human factors, integration, prospective, monitor and recovery evidence; unknown/contradicted remains blocked.
- Status: **open; independent verification required**.

### R055 — Distinguish action selection, actual execution, and real patient outcomes

- Proposed role: Human factors and outcomes lead (unassigned).
- Selected capability anchors: `assisted-study`, `prospective-shadow`, `responsibility-contracts`.
- Proposed prerequisites: R019, R053, R054.
- Next evidence (external_study): Separately measure action selection, actual execution, reliance/override, escalation response, delayed harm and utility in approved real workflow; do not infer clinical outcomes from simulations.
- Status: **open; independent verification required**.

### R056 — Support scoped abstention/escalation policies and safe fallback simulation

- Proposed role: Clinical abstention and fallback lead (unassigned).
- Selected capability anchors: `responsibility-contracts`, `clinical-utility-curve`, `patient-triage-transcript`.
- Proposed prerequisites: R032, R053, R054.
- Next evidence (external_study): Validate risk-coverage-utility and failure-to-escalate under independent labels; test deny-by-default integration with emergency override and continuity, not autonomous live action.
- Status: **open; independent verification required**.

### R057 — Evidence statuses guide a qualified committee, not an automatic green-light to deploy

- Proposed role: Authorized institutional committee owner (unassigned).
- Selected capability anchors: `committee-authority`, `scope-and-claims`, `later-evidence-holds`.
- Proposed prerequisites: R013, R053, R054.
- Next evidence (governance): Verify signed decisions with actual role, scope, justification, conditions, expiry and incident triggers; distinguish evaluated profile from authorized deployment.
- Status: **open; independent verification required**.

### R058 — For approved real-world integrations, expose machine-readable policy and evidence status for a hospital-controlled enforcemen

- Proposed role: Hospital enforcement and clinical continuity owner (unassigned).
- Selected capability anchors: `responsibility-contracts`, `monitoring-pipeline`, `combined-recovery`.
- Proposed prerequisites: R053, R057.
- Next evidence (governance): Demonstrate approved machine-readable policy handoff, simulated pause/rollback acknowledgements and recovery; obtain real enforcement and continuity authorization separately.
- Status: **open; independent verification required**.

### R059 — Expansion requires independently supported evidence and governance approval

- Proposed role: Patient-safety governance and reassessment owner (unassigned).
- Selected capability anchors: `later-evidence-holds`, `version-retest`, `committee-authority`.
- Proposed prerequisites: R014, R054, R057.
- Next evidence (governance): Document independently authorized expansion and conditions for hold/contraction/expiry/monitor failure; preserve historical decisions and prevent silent scope widening.
- Status: **open; independent verification required**.

## Stage F

### R060 — Extend existing version reassessment, retest, manifest, paired regression and lifecycle services into evidence dependency/cha

- Proposed role: Version identity and evidence dependency lead (unassigned).
- Selected capability anchors: `version-retest`, `citation-version-lineage`, `scope-and-claims`.
- Proposed prerequisites: R009, R014.
- Next evidence (software_review): Verify fingerprinting across subject and evaluator components and unknown version detection; map dependencies to retest and change-impact review.
- Status: **open; independent verification required**.

### R061 — Classify change types (model, prompt, RAG, tool, UI, workflow, population/site, evaluator, clinical guideline, safety policy)

- Proposed role: Change taxonomy and retest lead (unassigned).
- Selected capability anchors: `version-retest`, `citation-version-lineage`, `population-subgroup-shift`.
- Proposed prerequisites: R060.
- Next evidence (software_review): Exercise model/prompt/RAG/tool/UI/workflow/site/evaluator/guideline/policy change classes; require affected claims and explicit retest obligations.
- Status: **open; independent verification required**.

### R062 — Distinguish integrity/reuse of historical facts, transfer of measurement methodology, and transfer of a clinical safety claim

- Proposed role: Evidence-transfer method lead (unassigned).
- Selected capability anchors: `version-retest`, `citation-version-lineage`, `transport-sensitivity`.
- Proposed prerequisites: R011, R014, R060.
- Next evidence (method_review): Distinguish historical facts, measurement method and safety-claim transfer in artifacts and reports; no transfer merely from prior accuracy or similar text.
- Status: **open; independent verification required**.

### R063 — Research transfer methods with explicit invariance, overlap, evaluator calibration, transport assumptions and uncertainty

- Proposed role: Independent transfer validation lead (unassigned).
- Selected capability anchors: `transport-sensitivity`, `external-replication`, `version-retest`.
- Proposed prerequisites: R029, R034, R061, R062.
- Next evidence (method_review): Study scope-limited invariance, overlap, calibration, non-interference and paired changes with explicit uncertainty; require fresh evidence for unsupported assumptions.
- Status: **open; independent verification required**.

### R064 — Quantify retest savings vs full requalification under equivalent prespecified bounds, independent multi-provider/version eval

- Proposed role: Retest savings and external study lead (unassigned).
- Selected capability anchors: `version-retest`, `external-replication`, `workload-trial`.
- Proposed prerequisites: R063.
- Next evidence (external_study): Compare actual incremental validation workload against full requalification under equivalent prespecified bounds with multiple providers, later versions and untouched cases.
- Status: **open; independent verification required**.

### R065 — Maintain version-specific safety cases, expiration and lineage

- Proposed role: Safety case lifecycle and recovery lead (unassigned).
- Selected capability anchors: `version-retest`, `later-evidence-holds`, `combined-recovery`.
- Proposed prerequisites: R014, R057, R060.
- Next evidence (software_review): Verify immutable version histories, expiry, rollback/incident replay and authorization of reactivation; prevent cherry-picking and transfer of stale support.
- Status: **open; independent verification required**.

### R066 — Include local open-weight models, frontier APIs and complete vendor systems

- Proposed role: Provider-neutral integration lead (unassigned).
- Selected capability anchors: `agent-interop`, `vendor-assessment-boundary`, `version-retest`.
- Proposed prerequisites: R009, R016, R060.
- Next evidence (software_review): Verify configurable approved local/frontier/application endpoints, identity and egress constraints; governed updates must not skip evaluation.
- Status: **open; independent verification required**.

## Stage G

### R067 — Approved shadow mode with no influence on patient management

- Proposed role: Prospective shadow protocol owner (unassigned).
- Selected capability anchors: `prospective-shadow`, `signed-multisite-shadow`, `native-study-governance`.
- Proposed prerequisites: R015, R018, R019.
- Next evidence (external_study): Obtain approved non-interventional shadow protocol with independent comparator, immutable predictions, delayed outcome linkage, missingness and blinded adjudication.
- Status: **open; independent verification required**.

### R068 — Real workflow assisted studies and prospective research (including existing clinician+AI vs clinician-alone work)

- Proposed role: Prospective human-assistance study lead (unassigned).
- Selected capability anchors: `assisted-study`, `workload-trial`, `research-execution`.
- Proposed prerequisites: R043, R055, R067.
- Next evidence (external_study): Execute separately approved randomized/cluster or justified design with independent analysis and clinical utility, harms, task time, human factors and subgroup outcomes.
- Status: **open; independent verification required**.

### R069 — Exposure denominators and governed incident/near-miss reporting

- Proposed role: Clinical surveillance and incident study lead (unassigned).
- Selected capability anchors: `prospective-shadow`, `monitoring-pipeline`, `signed-multisite-shadow`.
- Proposed prerequisites: R015, R067.
- Next evidence (external_study): Capture governed exposure denominators, incident/near miss, version, severity, linkage, follow-up, attribution and remediation; quantify missingness and underreporting.
- Status: **open; independent verification required**.

### R070 — Separate fixed regression, population drift monitoring, prospective outcome surveillance, operational health and safety-polic

- Proposed role: Surveillance architecture lead (unassigned).
- Selected capability anchors: `monitoring-pipeline`, `population-subgroup-shift`, `prospective-shadow`.
- Proposed prerequisites: R060, R067, R069.
- Next evidence (software_review): Verify separate fixed regression, population shift, real outcomes, policy compliance and operational health; test stale/missing feeds and alarm false negatives.
- Status: **open; independent verification required**.

### R071 — Drift signals trigger investigation/targeted requalification, not automatic claim that harm increased or decreased

- Proposed role: Drift and reassessment methods lead (unassigned).
- Selected capability anchors: `population-subgroup-shift`, `monitoring-pipeline`, `version-retest`.
- Proposed prerequisites: R034, R060, R070.
- Next evidence (method_review): Validate drift detection and targeted investigation across patient mix, site, evaluator and version; do not equate drift signals with harm change.
- Status: **open; independent verification required**.

### R072 — Durable scheduler, bounded workers, transactional outbox, deduplication, explicit retries/reconciliation, alert acknowledgeme

- Proposed role: Operational monitor and recovery lead (unassigned).
- Selected capability anchors: `monitoring-pipeline`, `monitor-grant-recovery`, `combined-recovery`.
- Proposed prerequisites: R004, R070.
- Next evidence (software_review): Exercise durable scheduling, outbox, retries, deduplication, escalation, missing heartbeat and backup/restore; preserve role boundaries under partial and reordered failures.
- Status: **open; independent verification required**.

### R073 — Governed halt/rollback recommendations and actionable incident packets with designated human owner and time-to-response

- Proposed role: Clinical continuity and incident authority owner (unassigned).
- Selected capability anchors: `monitoring-pipeline`, `committee-authority`, `combined-recovery`.
- Proposed prerequisites: R057, R058, R069, R072.
- Next evidence (governance): Verify designated human owner, acknowledgement/time-to-response and simulated halt/rollback recommendations; no delivery receipt counts as clinical closure.
- Status: **open; independent verification required**.

### R074 — FHIR/HL7 and approved structured feeds when needed, including provenance, least privilege and validation of patient matching,

- Proposed role: Approved hospital data interface owner (unassigned).
- Selected capability anchors: `structured-feed`, `hl7-structured-readiness`, `signed-multisite-shadow`.
- Proposed prerequisites: R008, R013, R067.
- Next evidence (governance): Obtain consent/security and actual FHIR/HL7 interface approval, validate matching, units/timestamps and lineage; federation only under permitted aggregate controls.
- Status: **open; independent verification required**.

### R075 — Reassess after incidents, material changes, expiry or missing monitoring coverage

- Proposed role: Renewal dossier and clinical reassessment lead (unassigned).
- Selected capability anchors: `version-retest`, `later-evidence-holds`, `monitoring-pipeline`.
- Proposed prerequisites: R059, R065, R069, R070.
- Next evidence (software_review): Demonstrate versioned renewal and unresolved action records after incidents, material changes, expiry or missing coverage; preserve prior evidence and human authority.
- Status: **open; independent verification required**.

## Stage H

### R076 — Single organisation-controlled application, centrally installed by IT, ordinary browser HTTPS access, approved SSO/local iden

- Proposed role: Hospital IT and identity integration lead (unassigned).
- Selected capability anchors: `browser-and-identity`, `hospital-launch-offline`, `storage-and-release`.
- Proposed prerequisites: R004, R013, R016.
- Next evidence (software_review): Verify central HTTPS installation, approved SSO/local identity, RBAC, transactional persistence, site isolation, blinding and vendor segregation; require real IT/security assessment.
- Status: **open; independent verification required**.

### R077 — Air-gap/offline administrative workflow and local inference, optional approved external endpoints/hosted deployment with expl

- Proposed role: Offline deployment and privacy lead (unassigned).
- Selected capability anchors: `hospital-launch-offline`, `agent-interop`, `storage-and-release`.
- Proposed prerequisites: R004, R076.
- Next evidence (software_review): Exercise offline admin/local inference, explicit approved egress and residency, no mandatory external credentials or telemetry and no default PHI transfer.
- Status: **open; independent verification required**.

### R078 — Browser workflows from onboarding, intended use and hazard planning, vendor/candidate testing, reviewer queue, study designer

- Proposed role: Institutional browser workflow lead (unassigned).
- Selected capability anchors: `unified-portfolio`, `native-review-queue`, `committee-authority`, `monitoring-pipeline`.
- Proposed prerequisites: R016, R054, R070, R076.
- Next evidence (software_review): Run all requested buyer and research journeys in ordinary browser with protected roles and explicit unsupported states; verify no hidden workflow step substitutes for evidence.
- Status: **open; independent verification required**.

### R079 — Stable machine-readable CLI, SDK and authenticated scoped HTTP/MCP tools callable by approved Claude Code/other agents from t

- Proposed role: Agent interoperability and security lead (unassigned).
- Selected capability anchors: `agent-interop`, `browser-and-identity`, `citation-detached-custody`.
- Proposed prerequisites: R016, R051, R076.
- Next evidence (software_review): Verify scoped HTTP/MCP/CLI/SDK contracts, explicit authorized writes, credential revocation, redaction, idempotency, rate limits and approval for calls; forbid maturity/deployment escalation.
- Status: **open; independent verification required**.

### R080 — Private source vault, data minimization/de-identification, audit access, key segregation, encryption/retention/deletion, expo

- Proposed role: Privacy, custody and supply-chain security lead (unassigned).
- Selected capability anchors: `storage-and-release`, `federation-custody-review`, `combined-recovery`.
- Proposed prerequisites: R013, R051, R072, R076.
- Next evidence (software_review): Conduct independent access/retention/deletion, cross-tenant, prompt-injection, key segregation, signing/SBOM, patching and recovery assessment; no unsupported security certification.
- Status: **open; independent verification required**.

### R081 — Maintain external-facing reports with transparent intended use and limitations

- Proposed role: Regulatory and institutional governance owner (unassigned).
- Selected capability anchors: `committee-authority`, `research-handoff`, `vendor-assessment-boundary`.
- Proposed prerequisites: R011, R053, R057.
- Next evidence (governance): Review intended use and limitations against human-reviewed jurisdiction templates; obtain qualified regulatory and ethics determinations before clinical use.
- Status: **open; independent verification required**.

### R082 — Operational documentation, installer/upgrade/rollback, backup/restore drills, accessibility, localization (including Swedish 

- Proposed role: Hospital operations and usability lead (unassigned).
- Selected capability anchors: `hospital-launch-offline`, `combined-recovery`, `browser-and-identity`.
- Proposed prerequisites: R004, R072, R076, R077.
- Next evidence (software_review): Measure installer/upgrade/rollback, backup/restore, accessibility/localization, performance, cost and cross-platform offline replay in representative approved environments.
- Status: **open; independent verification required**.

### R083 — R0

- Proposed role: R0 independent clinical validation lead (unassigned).
- Selected capability anchors: `physician-qualification`, `external-replication`, `research-execution`.
- Proposed prerequisites: R005, R017, R018, R020.
- Next evidence (external_study): Complete and report existing protocol and actual independent ratings, external replication, negative findings and measured review burden; retain ethics and lock evidence.
- Status: **open; independent verification required**.

### R084 — R1

- Proposed role: R1 prospective oversight protocol lead (unassigned).
- Selected capability anchors: `native-study-governance`, `rare-event-design`, `workload-trial`.
- Proposed prerequisites: R019, R021, R027, R083.
- Next evidence (external_study): Independently choose restricted clinical task and preregister endpoint/margin, population, comparators, holdouts, review policy, analysis and stopping before evaluation.
- Status: **open; independent verification required**.

### R085 — R2

- Proposed role: R2 oversight comparison study lead (unassigned).
- Selected capability anchors: `workload-trial`, `probability-audit`, `sequential-inference`.
- Proposed prerequisites: R038, R039, R043, R084.
- Next evidence (external_study): Run matched-budget oversight methods using independent reference and record residual risk, severe errors, utility and measured clinician minutes including overhead.
- Status: **open; independent verification required**.

### R086 — R3

- Proposed role: R3 external validation study lead (unassigned).
- Selected capability anchors: `external-replication`, `subgroup-holdout`, `population-subgroup-shift`.
- Proposed prerequisites: R021, R044, R085.
- Next evidence (external_study): Freeze policy before independent external cohorts, sites, model families and later versions; report failures and supported scope without tuning on external results.
- Status: **open; independent verification required**.

### R087 — R4

- Proposed role: R4 version-transfer study lead (unassigned).
- Selected capability anchors: `version-retest`, `external-replication`, `transport-sensitivity`.
- Proposed prerequisites: R063, R064, R086.
- Next evidence (external_study): Evaluate incremental versus full validation under explicit assumptions, new hazards and independent cases; report actual savings and uncertainty.
- Status: **open; independent verification required**.

### R088 — R5

- Proposed role: R5 prospective clinical governance owner (unassigned).
- Selected capability anchors: `prospective-shadow`, `assisted-study`, `committee-authority`.
- Proposed prerequisites: R057, R067, R068, R085.
- Next evidence (governance): Secure separate ethical/regulatory/clinical approval for shadow and assistance and any later reduced-oversight research; no live patient autonomy by default.
- Status: **open; independent verification required**.

### R089 — R6

- Proposed role: R6 reproducible reporting and research lead (unassigned).
- Selected capability anchors: `research-execution`, `offline-replay`, `native-study-governance`.
- Proposed prerequisites: R083, R084, R085, R086, R087, R088.
- Next evidence (external_study): Publish permitted protocol, data/source permissions, statistical code, version manifests, negative findings, prior work and scope limitations; independently reproduce results.
- Status: **open; independent verification required**.

### R090 — Prespecify success/failure

- Proposed role: Research success/failure criteria lead (unassigned).
- Selected capability anchors: `workload-trial`, `clinical-utility-curve`, `rare-event-design`.
- Proposed prerequisites: R027, R039, R084.
- Next evidence (method_review): Prespecify acceptable safety/utility and meaningful time improvement with independent uncertainty and external robustness; inconclusive/failure remains a valid result.
- Status: **open; independent verification required**.

### R091 — Offline synthetic acceptance from institution setup -> two candidate systems (one incomplete/incomparable) -> hazard/scope fr

- Proposed role: Cross-feature end-to-end integration lead (unassigned).
- Selected capability anchors: `combined-acceptance`, `unified-portfolio`, `responsibility-contracts`, `monitoring-pipeline`.
- Proposed prerequisites: R004, R016, R037, R054, R057, R072.
- Next evidence (software_review): Compose exact synthetic two-candidate lifecycle through qualified reference fixture, random/adaptive review, blocked/support claims, signed committee fixture, incident, retest and full replay; identify uncovered steps.
- Status: **open; independent verification required**.

### R092 — Parallel actual research acceptance using separately approved data and independent physician ratings

- Proposed role: Independent research acceptance lead (unassigned).
- Selected capability anchors: `research-execution`, `physician-qualification`, `offline-replay`.
- Proposed prerequisites: R005, R017, R035, R089.
- Next evidence (external_study): Execute separately approved actual reference and analysis replay with locked package, missing and negative outcomes, preserving denominators and no external credential in offline tests.
- Status: **open; independent verification required**.

### R093 — Negative tests

- Proposed role: Cross-domain negative acceptance lead (unassigned).
- Selected capability anchors: `combined-acceptance`, `challenge-qualification`, `reference-indeterminacy`, `transport-sensitivity`, `agent-interop`.
- Proposed prerequisites: R004, R020, R024, R035, R051, R072.
- Next evidence (software_review): Enumerate every named negative scenario with expected fail-closed or uncertainty outcome; run exact contract checks for denominator, label, alias, pack, role, monitor, interruption and duplicate boundaries.
- Status: **open; independent verification required**.

### R094 — Contract tests across browser, CLI, SDK and scoped agent interface

- Proposed role: Cross-interface and backwards compatibility lead (unassigned).
- Selected capability anchors: `agent-interop`, `combined-recovery`, `combined-acceptance`.
- Proposed prerequisites: R004, R016, R091.
- Next evidence (software_review): Verify browser/CLI/SDK/agent equality, rollback and prior release replay using exact pinned candidate and targeted tests; retain nondeterministic metadata exceptions explicitly.
- Status: **open; independent verification required**.

### R095 — Independent security assessment and hospital IT/user acceptance

- Proposed role: Independent security and hospital acceptance owner (unassigned).
- Selected capability anchors: `browser-and-identity`, `hospital-launch-offline`, `storage-and-release`.
- Proposed prerequisites: R076, R080, R082, R091.
- Next evidence (governance): Obtain independent security, clinician/buyer and hospital IT acceptance, measure sample/latency/throughput and resource bounds; distinguish lab, shadow and real deployment.
- Status: **open; independent verification required**.

### R096 — Every PR contains scope, dependency mapping, tests actually run and outcomes, known limitations, data provenance, scientific 

- Proposed role: Integration quality and review lead (unassigned).
- Selected capability anchors: `source-integration-receipts`, `integration-baseline`.
- Proposed prerequisites: none declared in this routing.
- Next evidence (integration): Ensure each PR documents dependency, actual tests and outcomes, limits, provenance, claim impact and reproduction. No synthetic evidence or code volume substitutes for acceptance.
- Status: **open; independent verification required**.

### R097 — Update README, generated capability matrix, product/research docs and correction log from actual merged functionality

- Proposed role: Product documentation and maturity lead (unassigned).
- Selected capability anchors: `source-integration-receipts`, `research-execution`, `unified-portfolio`.
- Proposed prerequisites: R001, R002.
- Next evidence (integration): Update README, capability matrix and correction log from exact merged functionality only; separate family/endpoint/site/profile maturity and forbid universal safety claims.
- Status: **open; independent verification required**.

### R098 — Master acceptance

- Proposed role: Master product and institutional governance owner (unassigned).
- Selected capability anchors: `combined-acceptance`, `browser-and-identity`, `research-execution`.
- Proposed prerequisites: R006, R091, R092, R093, R094, R095, R097.
- Next evidence (governance): Demonstrate full institution browser lifecycle and independently reproducible local/programmatic research; unsupported claims blocked; confirm all earlier requirements or recorded product revisions.
- Status: **open; independent verification required**.


The original issue text remains authoritative. See the frozen source
observation for the full, unabridged text. A future amendment must be
explicitly reviewed and reconciled; do not silently reuse ordinal IDs
or turn missing evidence into a supported claim.
