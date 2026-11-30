# Protected prospective shadow research (experimental)

This is the issue #160 section 9 research extension to the protected
physician audit, matched-target comparison and responsibility work.
It is NOT a deployed monitor, clinical decision tool, clinical records
store, or alternative to the existing native lifecycle monitoring,
ingestion, scheduler, incident, reassessment or institutional authority
services. It complements the existing prospective-research holdout
workflow with a separate episode-level prospective chronology.

A real shadow study requires externally approved ethics, clinical and
institutional governance, legal basis, independently defined endpoints,
site-specific eligibility, privacy and clinical continuity procedures.
Actual model outputs must not influence patient management under the
approved shadow protocol. The software accepts only opaque commitments
and attestations; it cannot establish that these conditions hold.
Use synthetic fixtures until the external approvals and source
integration have been independently established.

## 1. Freeze a study and source-of-truth roster protocol

The component identity snapshot described in
PROTECTED_CHANGE_AND_RESPONSIBILITY.md must have no unknown or
declared identity roles. This checks only the supplied inventory;
it does not attest the actual running model. All dates are canonical
UTC seconds, for example 2026-01-02T00:00:00Z.

The study specification includes:

- study_id, mode (synthetic_rehearsal or approved_shadow_research),
  scope_sha256 matching the component snapshot, endpoint_id,
  endpoint_definition_sha256 and reference_protocol_sha256.
- governance_sha256, noninterference_protocol_sha256,
  linkage_protocol_sha256 and independent_unit_protocol_sha256.
- start_at, window_days, windows, outcome_horizon_seconds,
  outcome_grace_seconds, prediction_deadline_seconds,
  feed_grace_seconds. All windows are consecutive fixed calendar
  intervals with exclusive end. The prediction deadline precedes
  the endpoint horizon.
- prediction_projection_mode (opaque or binary_screen) and
  prediction_projection_protocol_sha256. In binary_screen mode the
  approved projection defines flag, clear and abstain and, if used,
  the meaning of the probability score. It must not be changed after
  seeing outcomes. Opaque mode accepts only output commitments.
- sites: complete site roster, each with site_id, site_scope_sha256,
  population_sha256, governance_sha256, roster_protocol_sha256,
  feed_protocol_sha256, actors and window_expected_exposures.
- shadow_no_influence_attested=true. This records an attestation,
  not proof that care was unaffected.

Each site's actor object contains exactly exposure_custodian,
prediction_custodian, outcome_custodian, primary_a, primary_b,
adjudicator and feed_reconciler. All actor IDs are disjoint within
and across sites. The IDs are not authentication or actual proof
of independence. Integrate with native institutional access and
identity rather than treating an opaque ID as a credential.

Each site has one quota entry per planned window. Null denotes an
unfixed descriptive exposure count. A positive integer fixes the
expected study exposure count prospectively. It is not a forecast
or permission to truncate a later unfavorable roster. The signal
module requires fixed quotas; actual source discrepancies block it.

All source artifacts and pseudonymization keys stay in the
approved local vault. Use a governed keyed common episode and
patient-group commitment protocol, with appropriate distinct
domains and keys. Do not send raw patient IDs, clinical source
text, filenames, authentication secrets or identifiers that can
be guessed from small unkeyed hash spaces. Cross-site patient
group matching requires an approved shared pseudonymization
process; this software does not establish that one was used.

    python -m caeval.oversight_shadow_cli freeze --snapshot snapshot.json --snapshot-sha256 SNAPSHOT --spec shadow-spec.json --output protocol.json

Retain every printed digest in separately controlled custody.
A SHA-256 envelope is an integrity commitment, not a signature
or trusted timestamp.

## 2. Append-only chronology

Start with an empty event list and an independently retained
64-zero-character head. Every raw event contains kind, site_id,
actor_id, recorded_at and data. A sealed event binds the exact
protocol, sequence and parent digest. The ledger rejects duplicate
events, wrong roles, missing exposure, cross-site access, backwards
chronology and wrong source binding. An event must be appended to
the correct pinned prefix. Do not submit a retrospective file
as if it had been committed prospectively.

### Exposure

The exposure custodian records episode_key, patient_group_key,
exposure_source_sha256, exposed_at, eligibility_sha256 and
observed_snapshot_sha256. The actual occurrence precedes or
equals its recorded timestamp and must fall in the locked study
accrual period. Duplicate episodes and exposure source digests
are rejected. Repeated patient groups remain in the denominator
as repeated episodes, not additional independent patients.
An observed target version mismatch is retained as a gap.

### Prediction

The prediction custodian supplies episode_key, status (available,
failed, withheld), predicted_at, output_sha256, provenance_sha256,
observed_snapshot_sha256, screen_category, risk_score_bp and
not_delivered_to_care_team_attested (explicit boolean).

An available prediction binds a complete output digest. A failed
or withheld prediction has null output digest. Under binary_screen
mode an available prediction has screen_category flag, clear or
abstain; an optional integer probability score is in 0–10,000
basis points. All other predictions have null category and score.
A failure is not a negative prediction. Opaque mode never permits
a screening projection. The projection is an attestation, not
independent verification of the full output.

Prediction occurrence and commitment chronology are assessed
separately. A late commitment, mismatched snapshot, non-delivery
gap, known outcome-source availability before commitment or
endpoint event before commitment blocks its prospective projection.
A prediction cannot be appended after an outcome source or reference
has already entered the ledger. Do not backfill predictions after
outcome access. Clinical noninterference is an external requirement.

### Delayed outcome source acquisition

The outcome custodian records episode_key, status, linkage,
source_sha256, linkage_basis_sha256, observed_through,
source_available_at, prior_source_event_sha256. Status is
complete_horizon, event_observed, partial or unavailable.
Linkage is verified_by_custodian, ambiguous or unlinked.

A complete-horizon source must cover the entire declared follow-up
period. Unavailable sources have null source and observation time
and cannot assert verified linkage. An incomplete acquisition
can be extended before any reader receives the source, binding the
previous source event digest and retaining its history. Later
observed-through times cannot shrink. Completed or reviewed sources
cannot be silently replaced; investigate corrections using an
independently governed successor protocol and preserve earlier
records. A partial source is not proof of no event.

### Reference and adjudication

Each primary review and adjudication binds episode_key,
outcome_source_event_sha256, label, reference_basis_sha256,
endpoint_event_at and blinded_attested (explicit boolean).
Labels are event, non_event and indeterminate.

Event timestamps must fall inside the declared endpoint horizon
and the actual observed source interval. A non-event label requires
complete follow-up. An ambiguous/unlinked/unavailable outcome
cannot be reviewed as the episode's reference. Two distinct
primary reviews are mandatory. A disagreement or indeterminate
pair may be sent to a third distinct adjudicator. Missing primary
reviews cannot be substituted by a third reader. A known failure
of blinding leaves the reference unresolved. Agreement establishes
only the declared resolution; actual accuracy and reviewer
independence remain unverified.

### Source feed reconciliation

At window closure the independent feed reconciler supplies
window_index, state (complete_attested, partial, unavailable),
source_expected_exposures, source_sha256,
prior_reconciliation_sha256 and roster_basis_sha256.

A complete feed attestation needs the actual eligible source
roster and count, independently produced from source-of-truth
enumeration rather than the received study ledger. Compute the
commitment from the expected opaque episode keys:

    python -m caeval.oversight_shadow_cli roster-commitment --protocol-sha256 PROTOCOL --site SITE --window 0 --episode-keys expected-keys.json --output roster.json

The as-of report checks both the exact roster commitment and count.
Count agreement alone is insufficient. A correction must bind the
prior reconciliation digest and preserves history. The software
cannot verify the actual underlying source enumeration.

### Noninterference and identity concerns

An assigned site actor may append a noninterference_concern or
identity_concern event. Data contains episode_key (null for a
window-wide concern), window_index, category and basis_sha256.
Categories include possible/confirmed influence, blinding
uncertainty, unexpected output delivery, version or scope mismatch,
and unverifiable runtime identity. Concerns cannot be withdrawn
through this ledger. Independent investigation and governance
are required; no clinical pause or rollback is performed.

### Pure append and as-of checkpoint

    python -m caeval.oversight_shadow_cli append --snapshot snapshot.json --snapshot-sha256 SNAPSHOT --protocol protocol.json --protocol-sha256 PROTOCOL --events events.json --expected-head HEAD --event raw-event.json --output next-event.json

The caller persists the sealed event and advances the independent
head atomically. For repeated operations use the journal described
below rather than manually rewriting large arrays. The checkpoint
command verifies the same inputs without the event argument.
To reproduce an earlier analysis provide only its independently
retained ledger prefix and head. A later event is not eligible
at an earlier as-of timestamp.

## 3. Restricted local transactional journal

The separate SQLite journal is local research storage, not a
second native institutional monitor. Use an approved trusted
private directory and independently enforce encryption, access,
backup, retention and deletion. The database, sidecars and exports
contain restricted pseudonymous commitments. Files are created
exclusively with private permissions; pre-existing symlinks,
hardlinks and nonprivate POSIX files are rejected. The directory
must not be subject to concurrent unauthorized modification.
The filesystem checks are not a complete security boundary.

    python -m caeval.oversight_shadow_store_cli initialize --snapshot snapshot.json --snapshot-sha256 SNAPSHOT --protocol protocol.json --protocol-sha256 PROTOCOL --journal shadow.sqlite --output init.json

    python -m caeval.oversight_shadow_store_cli append-batch --snapshot snapshot.json --snapshot-sha256 SNAPSHOT --protocol protocol.json --protocol-sha256 PROTOCOL --journal shadow.sqlite --expected-head HEAD --batch raw-events.json --output batch-receipt.json

Each bounded batch obtains a SQLite write transaction, replays all
previous events against the externally pinned head, validates every
new event and commits both events and metadata together. A stale
writer fails after the transaction lock is acquired. An invalid
event at the end of a batch rolls back the entire batch.
The current limit is 500 new events per transaction, 120,000
events total and 64 MiB of canonical stored event payload.
Every read and write fully replays prior history; no production
throughput or availability claim is made.

The journal does NOT advance the independent external checkpoint.
After successful commit retain the new head in separately governed
custody. If commit succeeds but receipt output fails, do not
retry the write with an assumed head or silently adopt the
database's self-reported state. Use an approved independent
reconciliation and recovery process.

    python -m caeval.oversight_shadow_store_cli export --snapshot snapshot.json --snapshot-sha256 SNAPSHOT --protocol protocol.json --protocol-sha256 PROTOCOL --journal shadow.sqlite --expected-head HEAD --output export.json

The export contains every event, checkpoint and original identity.
It is a restricted custodian artifact, not a publication export.
Verify using verify-export with package and package-sha256 in
place of journal and output. Restore-new verifies the same
package and creates a new exclusive journal path. Never silently
replace an original or permit two writable authoritative copies.
The operator is responsible for a single authoritative head and
recovery continuity. Test recovery on synthetic data first.

## 4. Blinded outcome review packets

Generate a distinct private 256-bit reviewer assignment key and
retain only its commitment in the frozen review plan. The
private key file contains key_hex; store it in approved secret
custody and never give it to reviewers or commit it to source
control.

    python -m caeval.oversight_shadow_review_cli commit-key --key private-key.json --output key-commitment.json

The review specification contains review_protocol_sha256,
private_key_commitment and packet_size (1–500). Freeze it with
the snapshot and protocol inputs. The packet command requires
the exact ledger prefix, expected head, pinned review plan,
private key, site and reviewer. The HMAC-derived assignment
identifier and source commitment are reviewer-specific and
source-revision-specific. The packet omits underlying episode,
patient group, prediction and outcome source identity. The
ordering is keyed but is not a probability sample.

The resolve-packet command returns restricted source
resolution for the custodian only; never share this mapping
with the reader. Actual source content must be independently
blinded, including removal of prediction metadata. The
prepare-submission command accepts rows with assignment_id,
source_commitment, label, reference_basis_sha256,
endpoint_event_at, blinded_attested and a custodian-supplied
recorded-at timestamp. It recomputes the original packet,
validates all resulting raw events and returns a proposed head.
It does not persist the events. Append the complete batch with
the original packet head; if any other event has advanced the
head, do not silently rebind stale assignments. A later
institutional integration must implement authenticated,
concurrent review delivery and custody.

## 5. As-of follow-up and denominator report

    python -m caeval.oversight_shadow_cli report --snapshot snapshot.json --snapshot-sha256 SNAPSHOT --protocol protocol.json --protocol-sha256 PROTOCOL --events events.json --expected-head HEAD --as-of 2026-01-03T02:00:00Z --output shadow-report.json

This reports every planned site-window, including future,
empty and unavailable windows, and every registered episode.
Separate accrued exposure, mature horizon, pending follow-up,
overdue unresolved references, late labels, source linkage,
prediction commitment gaps and reported concerns.

For a registered denominator N, with K known events and U
unresolved references, the logical event-rate range is
[K/N,(K+U)/N]. This is a finite registered-frame identification
range, not a statistical confidence interval. It assumes
the supplied determinate labels are correct. A missing feed
can make the actual eligible denominator unknown, so no
full-frame rate is presented without count AND roster
agreement and elapsed horizons. A zero denominator has no
rate. A matching feed remains an attestation.

The restricted report contains opaque episode and group keys.
Never publish it or assume pseudonymization alone makes the
source safe for external transfer. No patient outcome is
causally attributed to AI prediction. The verify-report
command replays the original inputs, not merely a report hash.

## 6. Prespecified fixed-cutoff outcome signals

The optional statistical signal plan includes signal_family_id,
signal_protocol_sha256, family_alpha_bp and tests. Every
site-window with a fixed exposure quota has exactly one test.
Each test includes site_id, window_index, null_risk_bp, alpha_bp,
analysis_delay_seconds and conditional_risk_assumption_sha256.
The per-test allocations sum to at most the family budget.
The exact rational calculation supports N up to 1000 per test.
The cutoff is the later of feed deadline and all outcome
grace periods, plus the prospectively fixed delay.

At each cutoff, independently retain the ledger head, test ID,
fixed cutoff and custody basis digest. Supply those checkpoint
records to signal-report. A missing or mismatched cutoff pin
blocks that test. Later references are not used to recalculate
its fixed outcome. No unregistered repeated looks are allowed.

A test also requires matching complete source count and roster,
exact planned exposure count, elapsed grace period, no observed
repeated patient group, no prediction-integrity gaps and no
noninterference, identity or reference blinding concerns.
Those checks cannot establish the statistical assumptions.

For fixed prospectively specified N, the null is that each
ordered binary endpoint indicator has conditional event
probability at most p0, given prior history. Independent
Bernoulli events with probability <= p0 are one sufficient
special case; distinct pseudonyms do not prove this.
Under this null the true event count is stochastically
dominated by Binomial(N,p0), by sequential uniform coupling
or induction. Correctly identified events with missing
references counted as zero for this particular upper-tail
test are pathwise no larger than the true event count.
Hence the exact upper-tail p-value is conservative under
the assumptions. Bonferroni across the prespecified tests
controls familywise type-I error, without requiring test
independence.

The null and chronology assumptions, correct event labels,
enrollment process and independence of protocol design
must be independently established. The signal is not a
verified increase in harm, operational alert delivery, a
causal effect, or a clinical release gate. In particular,
a missing signal is NOT evidence of safety. Missing
references remain unknown in every risk-estimation report.

## 7. Prospective screening performance

For binary_screen studies, a separate performance analysis
replays the exact as-of source report. Its primary view
includes every mature registered episode, regardless of
prediction or reference availability. A separate view
contains all registered episodes including pending horizons.

    python -m caeval.oversight_shadow_performance_cli analyze --snapshot snapshot.json --snapshot-sha256 SNAPSHOT --protocol protocol.json --protocol-sha256 PROTOCOL --events events.json --expected-head HEAD --as-of 2026-01-03T02:00:00Z --output performance.json

Every episode has a possible binary reference and possible
screen category (flag, clear, abstain or unavailable).
A compromised/uncommitted projection remains unresolved
rather than treated as a correct clear. A committed failed
or withheld output is an unavailable output, not abstention.
For each joint indicator the minimum and maximum across
possible episode completions are summed, preserving the
full denominator.

Conditional fractions use sharp logical extrema among
completions with nonzero denominator. Classify each
episode completion as numerator+denominator, denominator
only or outside denominator. To minimize the fraction,
include all possible denominator-only cells and unavoidable
numerator cells. To maximize, include all possible numerator
cells and unavoidable denominator-only cells. Report whether
a zero denominator remains possible and omit undefined
fractions. Bounds are marginal; different metrics need not
attain all their extrema simultaneously.

Report missed events among clears, events abstained,
unavailable output, false flags, positive and negative
predictive values, and decisive sensitivity/specificity
with all relevant denominators. Complete-case metrics
are labeled selection-sensitive. Do not mistake selective
accuracy for coverage or safe deferral.

For valid committed probability scores, report Brier
losses for complete score/reference pairs and possible
loss ranges for unresolved binary labels. For a known
score q and unknown y, squared loss is either q^2 or
(1-q)^2. A missing score has no observed Brier loss;
a hypothetical arbitrary completion gives [0,1] only
for missing-score sensitivity, not a real imputed loss.
Fixed reliability bins show observed score counts and
logical reference-rate ranges, with missing scores
reported separately. No calibration conclusion follows.

Site-window views are descriptive and not standardized
for different populations. Neither model prediction
quality, reference event rates nor a statistical signal
can establish the causal effect of an intervention that
was not delivered. The native independent assisted-trial
research is a separate study design.

## 8. Validation and integration requirements

Before any real shadow research, integrate external
approval, authenticated institutional custody, approved
FHIR or other clinical feed processing, verified source
roster and patient linkage, actual noninterference,
independent references, blinded source delivery,
privacy and retention, source correction and incident
response. This module does not operate a live monitor,
replace the native scheduler, perform real patient
actions, send alerts or authorize deployment. Clinical
event definitions, prediction projections and statistical
nulls require qualified review and separately frozen
protocols. Test all workflows on synthetic data and
require full integration CI before adopting them.
