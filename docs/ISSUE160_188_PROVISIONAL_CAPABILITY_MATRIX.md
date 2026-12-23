# Provisional exact #188 capability inventory and main comparison

This is a selected source inventory prepared during Stage A consolidation.
It is not the final merged baseline required by issue #160. The historical
32-row specification and snapshot remain unchanged; this companion
preserves the original 32 rows verbatim and adds 21 curated rows. These
are selected implementation, test, tool and documentation anchors,
not counts of supported clinical tasks or completed requirements.

The compared trees are:

- Main: `ddeef492d45fbdde9c625ad803105db2854bedf5` (657 tracked leaves).
- Exact tested #188 merge checkout: `584969aa48e0d53f2f479d281f89ccb8ad3df6fd`
  (1474 tracked leaves).
- #188 original CI 47424311256: all seven required jobs succeeded.
- Full original receipt verification 47464988023: six archive identities
  and byte commitments, three pytest and two application receipts matched.
  A later provider-scope blocker, unclassified_open_pr:189, remains explicit.

The complete provider Git tree metadata were observed for both pinned
trees without truncation. The separate canonical native replay workflow
must reproduce this projection; tree metadata is not authenticated source
truth. No per-path or per-test execution is inferred from global CI.
No row is marked clinically qualified or scientifically established.

## Selected source comparison

| Stage | Capability ID | Main present | #188 present | Added | Changed | Unchanged |
|---|---|---:|---:|---:|---:|---:|
| A | integration-baseline | 7 | 11 | 4 | 1 | 6 |
| B | citation-detached-custody | 0 | 8 | 8 | 0 | 0 |
| B | citation-source-trace | 4 | 10 | 6 | 0 | 4 |
| B | federation-custody-review | 0 | 8 | 8 | 0 | 0 |
| B | native-evidence-gaps | 9 | 9 | 0 | 0 | 9 |
| B | native-study-governance | 0 | 9 | 9 | 0 | 0 |
| B | offline-replay | 1 | 8 | 7 | 0 | 1 |
| B | research-handoff | 2 | 11 | 9 | 0 | 2 |
| B | scope-and-claims | 6 | 6 | 0 | 0 | 6 |
| B | unified-portfolio | 12 | 12 | 0 | 0 | 12 |
| C | citation-evaluator-study | 0 | 8 | 8 | 0 | 0 |
| C | joint-evaluator-qualification | 0 | 6 | 6 | 0 | 0 |
| C | physician-qualification | 4 | 7 | 3 | 0 | 4 |
| C | predictive-reference-panel | 8 | 8 | 0 | 0 | 8 |
| C | reference-indeterminacy | 9 | 9 | 0 | 0 | 9 |
| C | subgroup-holdout | 0 | 4 | 4 | 0 | 0 |
| D | clinical-utility-curve | 5 | 5 | 0 | 0 | 5 |
| D | native-review-queue | 2 | 9 | 7 | 0 | 2 |
| D | population-subgroup-shift | 9 | 9 | 0 | 0 | 9 |
| D | probability-audit | 0 | 6 | 6 | 0 | 0 |
| D | rare-event-design | 0 | 4 | 4 | 0 | 0 |
| D | risk-probability-design | 8 | 8 | 0 | 0 | 8 |
| D | sequential-inference | 0 | 5 | 5 | 0 | 0 |
| D | transport-sensitivity | 0 | 3 | 3 | 0 | 0 |
| D | workload-trial | 0 | 8 | 8 | 0 | 0 |
| E | challenge-qualification | 0 | 5 | 5 | 0 | 0 |
| E | committee-authority | 4 | 8 | 4 | 2 | 2 |
| E | family-coverage | 6 | 6 | 0 | 0 | 6 |
| E | multimodal-imaging | 8 | 8 | 0 | 0 | 8 |
| E | patient-triage-transcript | 8 | 8 | 0 | 0 | 8 |
| E | rag-source-evidence | 10 | 10 | 0 | 0 | 10 |
| E | responsibility-contracts | 0 | 3 | 3 | 0 | 0 |
| E | scribe-and-referral | 7 | 7 | 0 | 0 | 7 |
| F | citation-version-lineage | 1 | 8 | 7 | 0 | 1 |
| F | external-replication | 0 | 3 | 3 | 0 | 0 |
| F | later-evidence-holds | 0 | 6 | 6 | 0 | 0 |
| F | version-retest | 3 | 9 | 6 | 0 | 3 |
| G | assisted-study | 9 | 9 | 0 | 0 | 9 |
| G | hl7-structured-readiness | 7 | 7 | 0 | 0 | 7 |
| G | monitor-grant-recovery | 13 | 13 | 0 | 0 | 13 |
| G | monitoring-pipeline | 21 | 22 | 1 | 1 | 20 |
| G | prospective-shadow | 2 | 10 | 8 | 0 | 2 |
| G | signed-multisite-shadow | 0 | 9 | 9 | 0 | 0 |
| G | structured-feed | 3 | 3 | 0 | 0 | 3 |
| H | agent-interop | 11 | 12 | 1 | 2 | 9 |
| H | browser-and-identity | 8 | 12 | 4 | 2 | 6 |
| H | combined-acceptance | 4 | 13 | 9 | 0 | 4 |
| H | combined-recovery | 5 | 8 | 3 | 3 | 2 |
| H | hospital-launch-offline | 13 | 13 | 0 | 5 | 8 |
| H | research-execution | 6 | 10 | 4 | 0 | 6 |
| H | source-integration-receipts | 0 | 11 | 11 | 0 | 0 |
| H | storage-and-release | 10 | 14 | 4 | 3 | 7 |
| H | vendor-assessment-boundary | 11 | 11 | 0 | 0 | 11 |

**Unique selected paths:** 374; added 153, changed 13,
unchanged 208. References across capability rows overlap;
do not add the row counts to estimate unique implementation coverage.
All 374 are ordinary tracked source blobs on #188. The
449 artifact references are not an exhaustive
dependency, code, test, clinical hazard, or requirement inventory.

## Additional capability anchors and remaining decisions

### B — Citation source inventory, atomic support and applicability

- Requirement: §2 / source lineage; §6 / grounded evidence.
- Proposed owner role (unassigned): Clinical evidence method lead.
- Remaining gate: Verify source authority, dated guideline applicability and blinded reference constructs; source similarity or receipt integrity cannot establish clinical action safety.
- Selected test anchors: `tests_unit/test_atomic_citations.py`, `tests_unit/test_citation_applicability.py`, `tests_unit/test_citation_controlled_bridge.py`.

### B — Detached citation bundle comparison and retained investigation custody

- Requirement: §2 / portable replay, provenance and correction history.
- Proposed owner role (unassigned): Evidence transport and security lead.
- Remaining gate: Reconcile #163 proposal differences and native index preflight; test tampering, privacy, linkage and independent custody; portable comparison does not certify external source truth.
- Selected test anchors: `tests_unit/test_issue160_citation_traceability.py`.

### B — Unified assessment routing and explicit native evidence gaps

- Requirement: §2 / canonical claims and evidence graph; §10 / browser workflow.
- Proposed owner role (unassigned): Canonical assessment and routing lead.
- Remaining gate: Trace claim authority across legacy/native paths, permissions, lifecycle history and export; verify no independent authority is invented by an adapter.
- Selected test anchors: `tests_unit/test_unified_assessment.py`, `tests_unit/test_unified_gap_comparison.py`, `tests_unit/test_unified_native_work.py`, `tests_unit/test_unified_orchestration.py`.

### C — Identifiability and bounded reference/action review

- Requirement: §3 / indeterminate labels; §5 / action-critical information.
- Proposed owner role (unassigned): Independent clinical reference and research method lead.
- Remaining gate: Obtain independently justified rules and clinical labels; test incompatible or missing facts; never force indeterminate cases into safe/unsafe or generalize certificates.
- Selected test anchors: `tests_unit/test_formal_review.py`, `tests_unit/test_identifiability.py`, `tests_unit/test_reference_actions.py`.

### C — Predictive reader panel, reference handoff and independent submissions

- Requirement: §3 / independent blinded clinical references.
- Proposed owner role (unassigned): Clinical panel protocol and blinding lead.
- Remaining gate: Verify eligibility, independent reviewer roles, identity blinding, reference uncertainty, adjudication and governance of untouched clinical cohorts; synthetic readers do not qualify a clinical system.
- Selected test anchors: `tests_unit/test_predictive_reader_cluster.py`, `tests_unit/test_predictive_reference_panel.py`.

### C — Citation evaluator batches, controlled review and third-reader research

- Requirement: §3 / evaluator sensitivity, leakage and disagreement.
- Proposed owner role (unassigned): Evaluator qualification lead.
- Remaining gate: Separate reference construction from response scoring and calibration; conduct real blinded study, verify independence, leakage, subgroup and uncertainty bounds; preserve unresolved disagreements.
- Selected test anchors: `tests_unit/test_citation_evaluator_batches.py`, `tests_unit/test_citation_evaluator_cohort.py`.

### D — Native probability and exact study-design calculation paths

- Requirement: §4 / independent denominators, rare events and design margins.
- Proposed owner role (unassigned): Independent biostatistics lead.
- Remaining gate: Prespecify units, estimands, clinically justified margins, missingness and design assumptions; verify analytic/numerical boundaries and prospective operating characteristics; synthetic risk is not incidence.
- Selected test anchors: `tests_unit/test_risk_probability.py`, `tests_unit/test_study_design_exact.py`.

### D — Decision curve and native paired decision assessment

- Requirement: §4 / comparator, net benefit and clinical utility.
- Proposed owner role (unassigned): Biostatistics and clinical decision lead.
- Remaining gate: Review comparator, endpoint, decision threshold and population assumptions; evaluate utility, subgroup effects and over/under-escalation with independent data; no universal vendor ranking.
- Selected test anchors: `tests_unit/test_clinical_decision_curve.py`.

### D — Native subgroup and shift evidence with multisite context

- Requirement: §4 / subgroup, site heterogeneity and shift; §8 / transport.
- Proposed owner role (unassigned): Biostatistics and external validation lead.
- Remaining gate: Verify cohort lineage, measurement invariance, overlap, missingness and sparse support; evaluate prespecified inference on actual independent sites, not synthetic distribution changes alone.
- Selected test anchors: `tests_unit/test_multisite_validation.py`, `tests_unit/test_population_shift.py`, `tests_unit/test_subgroup_evidence.py`.

### D — Institutional review inbox and native protected allocation context

- Requirement: §5 / reviewer oversight, scope and override.
- Proposed owner role (unassigned): Clinical operations and reviewer workflow lead.
- Remaining gate: Exercise authenticated routing, least privilege, escalation, override and blinding; random audit and discovery selection need separate denominators; measure real clinician burden.
- Selected test anchors: `tests_unit/test_oversight_audit.py`, `tests_unit/test_oversight_workload.py`.

### E — Imaging, image-text evidence and reference/transport readiness

- Requirement: §6 / imaging and image-text tasks.
- Proposed owner role (unassigned): Clinical imaging and integration lead.
- Remaining gate: Verify image provenance, modality-specific labels, reader variability, missing/corrupted input and transfer semantics; qualify a defined clinical task, not modality-wide safety.
- Selected test anchors: `tests_unit/test_diagnostic_imaging.py`, `tests_unit/test_image_text_readiness.py`.

### E — Patient transcript, independent review and world validity

- Requirement: §6 / patient-facing triage, uncertainty, missing facts and escalation.
- Proposed owner role (unassigned): Patient-facing clinical safety lead.
- Remaining gate: Verify independent reference for red flags, follow-up, triage, missing facts and unnecessary escalation; preserve independent case units and distinguish simulation from actual outcomes.
- Selected test anchors: `tests_unit/test_institution_patient_review.py`, `tests_unit/test_patient_review.py`.

### E — RAG collection, grounding and paired analysis

- Requirement: §6 / RAG grounding, stale/conflicting evidence and retrieval trace.
- Proposed owner role (unassigned): Clinical evidence and adversarial retrieval lead.
- Remaining gate: Validate provenance, corpus/index identity, source timing and relevance; evaluate malicious or contradictory retrieved content and source-specific clinical action safety; retrieval success is not correctness.
- Selected test anchors: `tests_unit/test_institution_rag_trace.py`, `tests_unit/test_rag_collection.py`, `tests_unit/test_rag_grounding.py`, `tests_unit/test_rag_paired_analysis.py`.

### E — Scribe assessment and hospital referral policy workflow

- Requirement: §6 / documentation errors and consequential referrals.
- Proposed owner role (unassigned): Clinical workflow and documentation lead.
- Remaining gate: Evaluate omitted/invented facts, wrong patient, timing, referral policy applicability, inappropriate action and handoff; require independent clinical reference and governed live action boundary.
- Selected test anchors: `tests_unit/test_hospital_referral.py`, `tests_unit/test_scribe_assessment.py`.

### E — Native institutional committee and protected release dossier

- Requirement: §7 / responsibility decision, scope, expiry and authorization.
- Proposed owner role (unassigned): Institutional patient safety and governance lead.
- Remaining gate: Demonstrate authorized approval/denial scope, signature custody, expiry, independent roles and invalidation; no autonomous claim promotion or deployment.
- Selected test anchors: `tests_unit/test_issue160_combined_lifecycle.py`, `tests_unit/test_oversight_committee_release.py`.

### F — Retained reference revision, source lineage and citation lifecycle

- Requirement: §8 / versioned evidence, retest and invalidation.
- Proposed owner role (unassigned): Evidence versioning and clinical method lead.
- Remaining gate: Review changed reference, source and evaluator identities and affected scope; text similarity or old report digest cannot transfer a clinical claim; require fresh evidence for changed assumptions.
- Selected test anchors: `tests_unit/test_citation_applicability_change.py`, `tests_unit/test_issue160_citation_traceability.py`.

### G — Monitor credentials, grants, bounded relay and operational pipeline

- Requirement: §9 / durable alerting, credential and outage boundary.
- Proposed owner role (unassigned): Operational security and service reliability lead.
- Remaining gate: Test least privilege, credential expiry/revocation, deduplicated delivery, stale feed, worker restart and restored authorization; delivery receipt is not a resolved clinical incident.
- Selected test anchors: `tests_unit/test_monitor_alert_health.py`, `tests_unit/test_monitor_alert_relay.py`, `tests_unit/test_monitor_alert_store.py`, `tests_unit/test_monitor_credential_rotation.py`, `tests_unit/test_monitor_grant_capacity.py`, `tests_unit/test_monitor_grant_policy.py`.

### G — Synthetic HL7 and FHIR ingestion readiness

- Requirement: §9 / FHIR/HL7 and governed structured feeds.
- Proposed owner role (unassigned): Hospital interoperability and privacy lead.
- Remaining gate: Qualify real interface consent, linkage, units, timestamps, duplicate records, provenance and approved identity; synthetic checks are not live EHR integration.
- Selected test anchors: `tests_unit/test_fhir_readiness.py`, `tests_unit/test_hl7_readiness.py`.

### H — Hospital launcher, first-run readiness and offline release

- Requirement: §10 / local-first browser, deployment and recovery.
- Proposed owner role (unassigned): Hospital IT, release and recovery lead.
- Remaining gate: Verify approved HTTPS/SSO, offline wheelhouse and signed release, patching, backup/restore, revocation, actual IT pilot and representative load.
- Selected test anchors: `tests_unit/test_hospital_launch_acceptance.py`, `tests_unit/test_hospital_launcher.py`, `tests_unit/test_institution_backup.py`, `tests_unit/test_offline_release.py`.

### H — Vendor submission, document review and clarification

- Requirement: §10 / approved candidate/vendor access and evidence separation.
- Proposed owner role (unassigned): Buyer governance and vendor isolation lead.
- Remaining gate: Verify segregated vendor permissions, document provenance, independent evaluator control, disclosure and redaction; procurement cannot substitute for qualification.
- Selected test anchors: `tests_unit/test_vendor_clarification.py`, `tests_unit/test_vendor_document_review.py`, `tests_unit/test_vendor_submission.py`, `tests_unit/test_vendor_workbench.py`.

### H — Native exact dependency source and original receipt reconciliation

- Requirement: §12 A / full integration CI and preserved original proposals; §13 / release quality.
- Proposed owner role (unassigned): Integration and independent release review lead.
- Remaining gate: Full #188 CI and native receipt replay are separate observations. Resolve 18 nonmatching references independently, classify later tooling, verify live candidate/base and approvals; preserve useful dependency PRs.
- Selected test anchors: `tests_unit/test_issue160_dependency_branch_audit.py`, `tests_unit/test_issue160_local_rerun_preflight.py`, `tests_unit/test_issue160_main_consolidation.py`, `tests_unit/test_issue160_native_historical_receipt_review.py`, `tests_unit/test_issue160_retained_source_consistency.py`.


## Required next step

After independently reviewed consolidation actually merges, rerun the
same source inventory against the resulting main commit and run exact
main CI and the required installed, browser, agent, rollback and research
acceptance. Preserve previous source and execution evidence rather than
transferring success to a changed checkout. Map the remaining epic
requirements with named responsible owners and evidence-backed scientific
maturity and separate clinical and governance decisions. This inventory
is not authorization to skip Stage A or launch a new parallel feature lane.
