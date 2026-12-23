# Citation research separation, screening-policy and release monitoring

Issue #160 §§3–5. These controls reuse the canonical frozen citation
cohort, reference reports and evaluator comparison roster. They are
exploratory research functions, not institutional qualification, evidence
that a model is clinically safe, or authorization to deploy a routing rule.

## Declared split and access audit

Use `python -m caeval.citation_research_controls_cli`. Every command
requires an existing private output directory and `--out`; raw artifacts
and even opaque linkage commitments must remain in approved custody.

- `split-freeze --cohort-design cohort.json --cohort-pin PIN --spec spec.json`
  freezes the complete original unit roster, declared construction,
  development, calibration, qualification or external partition per unit,
  partition-lock and qualification-start dates, five lineage dimensions,
  and a distinct declared actor/role roster.
- Each lineage dimension contains status (declared_complete, unknown,
  not_applicable), a list of opaque commitments, and a basis digest.
  Patient, encounter, source-document, source-family and case-template
  lineage are kept separate. The original cohort grouping and exact
  input commitments are checked too.
- `split-report` takes the original cohort arguments, split `--design`
  and `--design-pin`, `--access` (complete supplied access entry array),
  `--attestations` (per-actor metadata attestations), and `--as-of`.
  Attestations bind entry count and the exact per-actor inventory digest
  computed with the public `access_inventory_sha256` helper.
- `split-verify` adds `--receipt` and `--receipt-pin` and replays all
  original inputs.

A detected protected cross-partition lineage overlap, forbidden role or
purpose, or protected access before the locked start is a diagnostic
violation. Unknown lineage, missing or stale actor attestations are
incomplete evidence, not clean evidence. Exact shared public reference
lineage is conservatively flagged too; a separately governed protocol
would be necessary to justify exceptions. The report never establishes
that a provider's training data is uncontaminated, that an access log is
complete, or that clinical reviewers were actually blind.

## Prespecified screening policy study

The same CLI exposes `policy-freeze`, `policy-report` and
`policy-verify`. Freeze takes the original `--plan` and `--plan-pin`,
`--comparison` evaluator design and `--comparison-pin`, and `--spec`.
The spec declares the protocol and lock basis plus a fixed roster of
up to sixteen policy candidates, each with rule, selected evaluator
identities, missing-output route, optional quorum, and basis digest.

Supported baselines:

| Rule | Disposition when all required outputs are available |
| --- | --- |
| review_all | Review every eligible task |
| single_evaluator | Review a flag; no review for clear |
| any_flag | Review if any evaluator flags |
| disagreement | Review disagreement between flag and clear |
| quorum_flag | Review if the prespecified flag quorum is met |

For an unavailable or abstained prediction, dependent policies must
route review or defer; they cannot bypass review. The any-flag baseline
honors a known flag even with another missing output. These are research
routing dispositions; no_review is never permission to act clinically.

Report adds policy `--design` and `--design-pin`, `--outputs`,
original `--submissions`, `--reference` and `--reference-pin`.
Every canonical evaluator output and primary review report is replayed.
All candidates are compared, without selecting a winner. Separate
coverage and semantic citation task denominators are retained. The
reports include review, defer, no-review counts, known adverse findings
in each route and exact logical ranges over unknown references. Matched
policy contrasts preserve cancellation of unknown labels when both
policies route identically. These quantities measure opportunities for
review, not actual clinician time, repaired mistakes, patient outcomes,
or statistical evidence of equivalent clinical safety.

## Protected matched cohort integration

Use `python -m caeval.citation_protected_policy_cohort_cli`.

Freeze binds the canonical cohort design and pin, split design and pin,
common evaluator cohort design and pin, and policy spec. Child-design
adds the protected study design and pin, canonical collection inventory
and pin, unit, arm and child plan. Development and calibration child
design requests are rejected.

Report takes both original and derived designs, original collection
inventory, complete supplied cohort evidence, evaluator outputs-by-cell,
access records, attestations, audit cutoff and exact independently pinned
separation receipt. Use verify with the same original artifacts plus
the protected policy report and its pin.

Only qualification and external cells enter protected metrics, and
these partitions are reported separately for each target arm. Other
cells are counted as excluded. A missing child response has an unknown
task denominator, not zero adverse findings. An available replayable
child with no evaluator outputs has unavailable evaluator predictions.
The report is explicitly diagnostic when declared split metadata is
unknown or violated. Even a clear declared split never promotes the
study to a clinical qualification. Pooling is bounded to 4,000 tasks
per domain per partition/arm and uses exact count-based metric replay.

## Version and configuration monitor

The research controls CLI exposes `monitor-freeze`, `monitor-observe`,
`monitor-report` and `monitor-verify`.

Freeze takes a spec containing an opaque qualification-report commitment,
baseline date, protocol, and exact declared configuration entries. Each
entry pins evaluator and target identity, prompt, routing policy,
execution configuration, source policy, source snapshot, scope, decoder,
tool contract and reference protocol, as well as a maximum observation age.

Observe takes baseline and pin plus one declared observation containing
entry ID, date, available commitments or explicit unavailable reason, and
basis digest. Report takes the baseline, observation envelope array and
assessment cutoff. The report retains historical detected changes,
unavailable observations, stale intervals and the current observation
status. A later matching observation does not erase historical change
or gaps. A changed baseline requires a separately governed requalification
rather than an extension of the original qualification.

Dates are day-granularity declarations, not trusted timestamps. Freshness
checks do not establish continuous actual provider behavior, and the
baseline qualification commitment is not itself a replay of clinical
evidence. The monitor cannot authenticate model aliases or provider
weights. No external scheduled service, deployment gate, or automatic
clinical decision is implemented by this module.

## Scientific and integration boundaries

Committed synthetic tests cover exact cross-partition collisions,
unknown lineage, incomplete access inventory, access-purpose violations,
all routing dispositions, exact missing-label ranges, historical release
changes, stale observations, protected-only metrics and replay tampering.
Full repository CI and independent clinical studies remain required.
The local environment could not resolve github.com during Git checkout.
No successful full test-suite execution or clinical validation is claimed.


The extracted routing and mathematical kernels were executed locally using
the copied committed function bodies and a minimal validation shim:
83,720 routing patterns, 7,381 reference/route rosters through four tasks,
and 20,440 paired reference/route rosters through three tasks. All passed
independent enumeration checks. Equivalent exhaustive tests are committed
against the real module interfaces. This extracted-kernel result is not
execution of the complete repository or its committed pytest suites.
