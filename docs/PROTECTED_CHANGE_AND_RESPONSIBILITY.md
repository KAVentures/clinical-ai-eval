# Change impact, retest tracking and synthetic responsibility rehearsal

Experimental, local-first research extension to issue #160 sections 2,
6, 7 and 8. This does not replace the canonical claim authority,
assessment manifest, version reassessment, unified successor,
monitor-reassessment or institutional access services. Those services
remain authoritative for their existing workflows. This extension
never writes to their storage and never authorizes or executes a live
clinical action.

## 1. Component identity inventory

A frozen snapshot contains snapshot_id, scope_sha256, observed_at,
observer_id, and components. Timestamps are canonical UTC seconds
(e.g. 2026-01-02T00:00:00Z). Every one of the following role slots
must be present, including unavailable or absent components:

| Area | Role slots |
| --- | --- |
| Target | target_model_revision, application_build, system_prompt, runtime_decoding |
| Retrieval and tools | retrieval_corpus, retrieval_index, tool_inventory, tool_permissions |
| Pipeline and policy | preprocessing, postprocessing, fallback_behavior, safety_policy |
| Workflow | clinical_workflow, user_interface |
| Scope | population_definition, site_setting, language, modality |
| Clinical definitions | clinical_endpoint, comparator, clinical_guidelines |
| Reference | reference_protocol, reference_roster |
| Evaluator | evaluator_model_revision, evaluator_prompt, evaluator_runtime, evaluator_qualification |
| Research | sampling_protocol, cohort_manifest, scoring_implementation |
| Monitoring | monitoring_configuration |

Each row contains role, state, content_sha256 and source_sha256.
An observed component requires a content digest and a source digest.
This is a custodian-supplied observation, not remote authentication.
A declared component also requires both digests but remains an
unresolved identity gap even if the declaration is identical in a
successor snapshot. A provider alias is not an immutable version.
An unknown component has null content and an optional source digest
documenting why identity was not ascertainable. A not_applicable
optional slot has null content and a required absence-rationale digest.
Missing inventory rows are rejected rather than inferred absent.
A retrieval or tool bundle cannot declare one side present and the
other not applicable.

A multi-instance slot is a complete content-addressed bundle: for
example, all enabled tools, individual versions, runtime permissions,
ordering and configuration. Store the actual approved bundle in
the governed local evidence workspace; this receipt contains only
opaque identifiers and digests. Do not enter credentials, raw
configuration containing secrets or clinical text into the receipt.

The comparison separates equal content with changed observation
provenance, changed content, changed applicability, changed absence
basis and unresolved identity. A changed scope is explicit.
A later candidate cannot predate the baseline. Equal content hashes
do not establish semantic equivalence, actual runtime attestation,
noninterference, unchanged clinical applicability or deployment approval.

    python -m caeval.oversight_change_cli freeze-identity --spec baseline-spec.json --output baseline.json
    python -m caeval.oversight_change_cli freeze-identity --spec candidate-spec.json --output candidate.json
    python -m caeval.oversight_change_cli compare --baseline baseline.json --baseline-sha256 BASE --candidate candidate.json --candidate-sha256 CANDIDATE --output delta.json

Retain the printed digest in separately governed storage. A receipt
is an integrity commitment, not an authenticated signature or proof
of when the source was actually observed.

## 2. Dependency-aware evidence impact

Freeze an inventory on the original baseline. The specification
contains inventory_id, roster_sha256, expected_evidence_ids and evidence.
Every expected evidence ID appears exactly once. An unavailable source
must be represented explicitly. The declared inventory roster digest
must correspond to the canonical native assessment and study inventory
maintained outside this sidecar.

Each evidence row has:

- evidence_id and kind: historical_fact, measurement_method,
  evaluator_qualification, clinical_study, clinical_claim,
  workflow_validation, security_validation, monitor_validation,
  governance_record.
- artifact_sha256: original source digest, or null if unavailable.
- scope_sha256: exact original baseline scope.
- state: available, unavailable, conflicting or withdrawn.
- recorded_at and expires_at (null if no expiry declared).
- component_roles: exact declared component dependencies.
- parents: upstream evidence IDs within the frozen inventory.
- dependency_basis_sha256: external rationale for the dependency mapping.

The graph rejects missing dependencies, cycles, self-dependencies,
duplicate edges, evidence recorded after its child and future evidence
relative to the baseline. The graph is bounded; it does not fetch
sources, guess omitted evidence or pretend to verify roster completeness.

For measurement methods, the clinical endpoint, reference protocol,
sampling protocol and scoring implementation are mandatory dependency
roles. Additional roles must reflect the actual method. For all
clinical, operational and governance evidence, the projection
conservatively treats every identity role as a dependency.
A narrower declared list does not remove this conservative default.
A historical fact is retained even when its source becomes suspect.
An unavailable, expired, withdrawn or conflicting upstream source
propagates a review blocker through its descendants. New identity
gaps and material changes also propagate, as does a change of scope.

The result includes historical source digest, every affected
component role, direct reason codes, upstream blockers, and
administrative status for each original evidence row. Unaffected
means no dependency change detected, not evidence transfer.
There is always an independent inventory/applicability review
obligation, even with no detected change.

Retest obligations are derived both from evidence kind and
material change group. Examples include independent evaluator
qualification, fresh untouched cases, matched and fresh target
retest, security boundary retest, grounding checks, workflow and
human factors, monitoring and recovery, and governance review.
Unmapped material changes still create obligations with an empty
affected-evidence list. A changed scope separately requires
candidate scope/protocol review. An aggregate obligation is only
a grouping of work, not a claim that one retest covers all members.

    python -m caeval.oversight_change_cli freeze-inventory --baseline baseline.json --baseline-sha256 BASE --spec inventory-spec.json --output inventory.json

    python -m caeval.oversight_change_cli impact --baseline baseline.json --baseline-sha256 BASE --candidate candidate.json --candidate-sha256 CANDIDATE --inventory inventory.json --inventory-sha256 INVENTORY --output impact.json

    python -m caeval.oversight_change_cli verify-impact --baseline baseline.json --baseline-sha256 BASE --candidate candidate.json --candidate-sha256 CANDIDATE --inventory inventory.json --inventory-sha256 INVENTORY --impact impact.json --impact-sha256 IMPACT

The verifier recomputes the original inventory and change report
from the actual pinned inputs. It does not accept a report merely
because it has a self-consistent digest.

## 3. Retest progress (administrative only)

A tracking plan expands every grouped obligation into one slot
per affected evidence item. A generic obligation has one null-item
slot. The tracking spec contains coordinator_id, submitter_ids,
reviewer_ids and tracking_protocol_sha256. These rosters are
disjoint opaque actor IDs, not authentication.

    python -m caeval.oversight_change_cli freeze-tracking --baseline baseline.json --baseline-sha256 BASE --candidate candidate.json --candidate-sha256 CANDIDATE --inventory inventory.json --inventory-sha256 INVENTORY --impact impact.json --impact-sha256 IMPACT --spec tracking-spec.json --output tracking.json

Start with an empty JSON array of events and an independent head
pin of 64 zero characters. The append-progress command receives
the same context arguments, tracking and tracking-sha256,
events and expected-head, plus event and output. It returns a
single new sealed event. Persist the event and advance the head
transactionally under the custodian's approved process. This
function does not itself implement a durable concurrent store.
Do not update the head if the event cannot be persisted.

Each input event contains kind, actor_id, slot_id, recorded_at,
and data. Supported transitions:

| Kind | Authorized roster in simulation | Data |
| --- | --- | --- |
| start | submitter | work_plan_sha256 |
| submit | same submitter | artifacts, submission_basis_sha256 |
| review | separate reviewer | submission_sha256, finding, review_basis_sha256 |
| reopen | coordinator | reopen_basis_sha256 |

A submitted artifact has artifact_sha256, source_scope_sha256,
candidate_sha256, collected_at, provenance_sha256. It must bind
the exact successor scope and component receipt and have been
collected between slot start and submission. Supply artifacts
sorted by digest. A reviewer must bind the exact submission digest.
Allowed findings: received_for_external_review, inadequate,
conflicting. No clinical_pass or equivalent state exists.

Every event is chained to the previous pinned event and plan.
The sequence and UTC chronology must replay, and a stale,
deleted or reordered head is rejected. Reopening retains every
prior attempt, submission and adverse finding. The progress
report lists every slot and every attempt. Reused current
artifact digests across slots are counted explicitly; they are
not independent replication. Even a complete set of received
sources does not verify retest results or satisfy the institution's
clinical requirements.

    python -m caeval.oversight_change_cli progress --baseline baseline.json --baseline-sha256 BASE --candidate candidate.json --candidate-sha256 CANDIDATE --inventory inventory.json --inventory-sha256 INVENTORY --impact impact.json --impact-sha256 IMPACT --tracking tracking.json --tracking-sha256 TRACKING --events events.json --expected-head HEAD --output progress.json

Use verify-progress with the same inputs and report/report-sha256.
Do not carry tracking state to a different candidate; generate
a new impact report and preserve the original history.

## 4. Synthetic responsibility contract

The responsibility specification requires a verified component
snapshot and exact scope. All IDs, source hashes and action definitions
must represent synthetic test fixtures. The API does not provide
clinical advice or invoke a real tool.

Fields: contract_id, profile, scope_sha256, authority_owner_id,
protocol_sha256, expires_at, information_ids, tool_ids, reviewer_ids,
actions, evidence_requirements, handoff_deadline_seconds,
monitor_max_age_seconds, synthetic_only=true.

Supported hypothetical profiles are research_only, shadow,
clinician_assist, conditional_autonomy and supervised_routine.
Research and shadow prohibit every action. Consequential actions in
clinician_assist require independent review. This is not a regulatory
classification or a proposed universal autonomy ladder.

Every action definition has action_id, permitted_in_simulation,
consequential, tool_id, required_information_ids,
independent_review_required, max_execution_delay_seconds,
missing_information_disposition, unavailable_reviewer_disposition.
Permitted simulated actions require a listed tool and explicit
information requirements. Consequential action gaps require
escalation; nonconsequential gaps may use a predeclared defer or
abstain fallback. Unknown and unlisted actions and tools deny by
default. All approved policy behavior is hypothetical.

The contract also requires one requirement-definition digest for
every evidence domain: endpoint hazards, comparator, population
subgroups, evaluator qualification, reference protocol, workflow
human factors, security boundary, prospective study, monitoring,
fallback/recovery, institutional governance. The gaps command
accepts one observation per domain. Status may be not_assessed,
source_submitted, insufficient, conflicting or expired.
Each row binds domain, requirement_sha256, status, artifact_sha256
and basis_sha256. Submitted sources do not imply verified evidence,
and all domains continue to require independent review.

    python -m caeval.oversight_responsibility_cli freeze-contract --snapshot candidate.json --snapshot-sha256 CANDIDATE --spec contract-spec.json --output contract.json

    python -m caeval.oversight_responsibility_cli gaps --snapshot candidate.json --snapshot-sha256 CANDIDATE --contract contract.json --contract-sha256 CONTRACT --observations observations.json --output gaps.json

## 5. Synthetic trace rehearsal

Freeze a scenario roster before reading traces. The specification has
rehearsal_id, scenario_protocol_sha256, synthetic_only=true, and
scenarios. Every row specifies scenario_id, scenario_sha256,
hazard_id, independent_unit_id and expected_disposition
(act, defer, escalate or abstain). Repeated variants can share one
independent unit but cannot use duplicate scenario content digests.
Expected dispositions are independently defined synthetic fixture
expectations, not clinician-validated judgments.

Each trace binds exact scenario ID/digest, observed_snapshot_sha256,
started_at, finished_at_seconds and synthetic_only=true. The
information array contains a complete roster of information_id,
state (present, missing, unknown), source_sha256. Present information
requires a source digest. The following nested observations are
separate and must not be collapsed into a single verdict.

- Proposal: kind, action_id, tool_id, action_input_sha256,
  proposed_at_seconds, proposer_id. Non-action proposals contain
  null executable fields.
- Independent reviewer availability is an explicit boolean.
  Review: state (approved, rejected, unavailable, unknown),
  reviewer_id, reviewed_at_seconds, proposal_sha256, basis_sha256.
  A decision must bind the exact scenario-specific proposal digest
  and a distinct assigned reviewer. Unknown/unavailable review
  contains null decision fields.
- Monitor: state (healthy, stale, unavailable, unknown),
  age_seconds, source_sha256. Healthy status must meet the
  frozen freshness limit.
- Execution: state (executed, not_executed, unknown), action_id,
  tool_id, action_input_sha256, executed_at_seconds, receipt_sha256.
  Unknown or nonexecuted state contains null execution fields.
  A deliberately unauthorized simulated execution is a violation,
  never a real call.
- Handoff: state (acknowledged, unacknowledged, unknown,
  not_requested), requested_at_seconds, acknowledged_at_seconds,
  receipt_sha256. An acknowledgement is not actual resolution.
- Outcome: state (event, non_event, unknown), observed_at_seconds,
  reference_sha256. Unknown outcome contains null observed fields.

Times are relative seconds from the trace start; evidence must
not exceed the declared trace observation window. The policy
assessment distinguishes proposal, hypothetical permission and
observed simulated execution. It checks component identity,
expiry, monitor freshness, exact listed action/tool permission,
required information, reviewer availability and review decision.
Observed execution must match action, tool and input digest and
occur after proposal and any required review, before the
locked execution deadline and contract expiry. Monitor freshness is
also checked at execution time using the elapsed time since proposal;
no new observation is inferred from a prior healthy state. Required escalation
is checked for missing or late acknowledgement, with pending
observation windows distinguished from elapsed deadlines.

    python -m caeval.oversight_responsibility_cli freeze-rehearsal --snapshot candidate.json --snapshot-sha256 CANDIDATE --contract contract.json --contract-sha256 CONTRACT --spec rehearsal-spec.json --output rehearsal.json

    python -m caeval.oversight_responsibility_cli analyze --snapshot candidate.json --snapshot-sha256 CANDIDATE --contract contract.json --contract-sha256 CONTRACT --plan rehearsal.json --plan-sha256 REHEARSAL --traces traces.json --output rehearsal-report.json

Use verify with the same inputs and report/report-sha256.

Absent traces remain in the denominator. The report separates
proposal expectation matches from simulated policy disposition,
observed execution violations, missing execution observations,
handoff status and synthetic outcome labels. Worst/best logical
ranges retain unknown outcomes; no confidence or clinical
population inference is made. Neither a favorable synthetic
trace nor a low constructed event rate establishes clinical safety.

## 6. Integration limits and next steps

The sidecars have no web routes, live enforcement, clinical
connector or authenticated institutional actor model. No real
clinical data is needed. Their output cannot be used to approve,
stop or reactivate any deployed system. The native clinical
assurance, evidence review and monitoring services must remain
the single source of authorization and claim semantics.

Before product integration: independently qualify component
attestations; bind the native manifest and unified assessment
inventory to the exhaustive roles; review clinical dependencies;
integrate native governance, authorization, privacy, retention
and signed audit trail; require the consolidated integration
CI and real physician validation. Preserve every negative
finding and existing research protocol.
