# Protected physician probability audit (experimental)

Issue #160 §5 and §4: risk-targeted discovery must not replace a probability
sample of apparently safe or low-priority cases. This standalone local research
workflow freezes a finite eligible frame, draws a stratified audit first,
allocates a separate discovery queue, exports opaque reviewer packets and
reports conservative finite-population bounds with missing labels retained.
It does not replace the canonical clinical claim engine, institutional reviewer
inbox, prospective research protocol or existing physician validation study.

## Prerequisites and authority boundary

Obtain approved protocol, endpoint/severity definition, reference procedure,
patient/encounter grouping, sampling frame, permissible data access and ethics
or governance determination. The frame must include all eligible units, not
just cases that returned successfully or were flagged by an evaluator.
Deduplication and patient grouping must be done upstream. A source digest
is not proof of independent encounters, accurate records or anonymization.
Use non-identifying opaque IDs and a separately protected source vault;
hashes and identifiers can still be sensitive. No clinical text, patient
data, reviewer names, credentials or URLs should be entered.

This module is a trusted local operator workflow, not an authenticated
multi-user service. The operator must segregate packet delivery and submission,
verify reviewer identity and qualifications, ensure independent initial review,
enforce case blinding and validate adjudication. There is no electronic
signature, append-only store, PHI authorization, encryption at rest or
automated deployment approval. The existing institutional services retain
these responsibilities. The packet omits queue and score, but external
case material and selection membership can leak information. Third reviewers
necessarily know they are reviewing a dispute.

## Sequence

1. An independent custodian generates 32 random bytes using the institution's
   approved cryptographic generator, stores a private JSON object containing
   seed_hex (64 lowercase hexadecimal characters), and exports its commitment.
2. Lock the eligible frame, per-stratum positive sample counts, endpoint
   identity, scope digest, reviewer roster, budget, alpha and unacceptable
   finite-frame rate ceiling. Independently record the resulting plan SHA-256
   before revealing the seed. Neither a hash nor a commit/reveal mechanism
   can establish that the custodian did not inspect or manipulate the frame or
   seed. Never try multiple seeds or redesign the sample after seeing labels.
3. Draw once. The seed is revealed inside the draw receipt for independent
   replay. Record the draw digest separately. Do not send plan or receipt to
   blinded reviewers: they contain priority and audit membership.
4. Send only each primary reviewer's packet and separately approved source
   material. Collect independent submissions without showing prior verdicts.
   Generate a third-review packet only for completed disputes. Missing
   primary reviews remain unresolved; the third reviewer cannot replace them.
5. Analyze the prespecified fixed audit, including unresolved labels.
   Independently replay the result before further interpretation. Do not use
   discovery as probability evidence, or relabel an inconclusive result as
   safe. The arithmetic comparison against the ceiling is not deployment
   authority.

## Input schema

Plan specification fields:

| Field | Meaning |
|---|---|
| study_id | opaque protocol identifier |
| scope_sha256 | externally retained SHA-256 of exact endpoint/system/population protocol |
| endpoint_id | one prespecified binary harm endpoint |
| frame | array of up to 10,000 independent eligible-unit references |
| strata | array of 1–50 stratum IDs and positive sample sizes |
| discovery_budget | count of extra non-audit units |
| seed_commitment | SHA-256 commitment generated before seed reveal |
| alpha_basis_points | total one-sided error probability, 1–2500 |
| ceiling_basis_points | finite-frame comparison ceiling, 0–10,000 |
| primary_reviewers | two distinct opaque reviewer IDs |
| adjudicator | a third distinct opaque reviewer ID |

Every frame row contains unit_id, source_sha256, stratum_id, priority
(integer 0–10,000, higher first) and estimated_review_seconds (1–86,400).
Stratum rows contain stratum_id and sample_size. Duplicate source digests
and unit IDs are refused, unknown fields rejected, and every stratum must
have a strictly positive audit allocation. IDs are ASCII tokens of at most
96 characters; digests are lowercase SHA-256 hex. The priority is a frozen
planning input, not a validated risk prediction or review verdict. Priorities
must be based on information available before the independent reference labels.

Each review row contains reviewer_id, unit_id, source_sha256, draw_sha256,
label (event, non_event, or indeterminate), and duration_seconds (self-reported
integer 1–86,400). Multiple submissions by the same reviewer for the same
unit are rejected. Corrections require an externally governed replacement
review dataset and new report; preserve prior datasets and receipts.
An absent primary label or unresolved adjudication remains indeterminate.
A concordant definite pair is used; otherwise the distinct third reviewer
may resolve the dispute. Consensus is not ground truth and common-mode
reference errors are outside the statistical guarantee.

## Offline CLI

All input files are JSON; output files must not already exist. Digests printed
by freeze/draw/analyze must be independently retained and supplied rather
than trusting a digest extracted from an untrusted replacement envelope.

    python -m caeval.oversight_audit_cli commit-seed --seed seed.json --output commitment.json
    python -m caeval.oversight_audit_cli freeze --spec spec.json --output plan.json
    python -m caeval.oversight_audit_cli draw --plan plan.json --plan-sha256 PLAN --seed seed.json --output draw.json
    python -m caeval.oversight_audit_cli packet --plan plan.json --plan-sha256 PLAN --draw draw.json --draw-sha256 DRAW --reviewer READER_A --output packet-a.json
    python -m caeval.oversight_audit_cli packet --plan plan.json --plan-sha256 PLAN --draw draw.json --draw-sha256 DRAW --reviewer READER_C --reviews primary-reviews.json --output packet-c.json
    python -m caeval.oversight_audit_cli analyze --plan plan.json --plan-sha256 PLAN --draw draw.json --draw-sha256 DRAW --reviews all-reviews.json --output report.json
    python -m caeval.oversight_audit_cli verify --plan plan.json --plan-sha256 PLAN --draw draw.json --draw-sha256 DRAW --reviews all-reviews.json --report report.json --report-sha256 REPORT

PLAN, DRAW and REPORT are the independently pinned 64-character digests.
Use private local directories and approved transfer, retention and backup
procedures. Exclusive output prevents overwrites, not crashes or hostile
directory manipulation. The CLI has no network operations. Input limits are
32 MiB and the research frame is intentionally bounded to 10,000 units.

## Statistical interpretation

Within each stratum, draw n of N units using a versioned HMAC-based
Fisher–Yates permutation with rejection sampling. Under an ideal-PRF and
independently generated seed assumption, each size-n subset is equiprobable
and first-order inclusion probability is n/N. Store the exact ratio. The
replay algorithm establishes reproducibility, not proof of independent
entropy. The separate discovery queue selects the highest frozen priorities
among the remaining units; it is not representative and is not included in
the probability estimator or bound.

For fixed stratum event count K, X has a hypergeometric distribution.
Invert the exact one-sided lower-tail test at alpha/H where H is the number
of strata: retain K when P_K(X <= observed) > alpha/H. All comparisons are
integer arithmetic; the resulting maximum compatible K is an upper
confidence bound. The sum of stratum upper counts divided by total frame
size is a simultaneous conservative bound by Bonferroni. No independent
stratum-confidence-event assumption is needed. There is no extension to
future encounters, outcome measurement error, adaptive stopping, clinical
transport, rare-event prevalence outside the frame or clustering within an
incorrectly specified frame.

Unknown sampled labels are treated as events for the conservative upper bound
and as non-events for the optimistic sensitivity analysis. The latter is not
a valid risk bound when unknown labels may be events. Weighted point estimate
is suppressed unless every sampled label is resolved. Discovery and audit
known outcomes also provide a purely logical finite-frame interval; that
interval is not a confidence interval. Reported times are self-reported
submission times and omit review overhead and unrecorded work.

Budget alternatives can be compared without labels using compare-budgets:
a policies JSON array contains policy_id, strata, and discovery_budget for
each fixed alternative. The comparison reports assignment counts and
estimated primary-review workload only. It does not evaluate safety,
optimize an adaptive policy or justify post hoc policy selection.

## Integration and limits

Standalone Python API and module CLI only. This branch intentionally avoids
changes to shared scoring, package entrypoints, main CLI, institutional
database, browser, agents, and pending PRs. Before product integration,
connect approved native source identities and protocol records; implement
authorized persistent reviewer assignment and submission, audit history,
role enforcement, protected packet distribution, source verification,
preregistered external validation and actual time measurement. Existing
review protocols and separately locked physician studies must not be changed
implicitly.

Tests in test_oversight_finite_population.py enumerate all subsets of small
frames, verify confidence coverage exactly and cover numerical limits.
Other tests exercise reproducible draw, queue separation, reference disputes,
unknown labels, tampering, privacy of packet fields and offline CLI replay.
All are synthetic software tests, not clinical or institutional validation.
