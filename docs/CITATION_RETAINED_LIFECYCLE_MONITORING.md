# Retained cohort lifecycle monitoring and handoff dependencies

Issue #160 §§2–3 and lifecycle assurance. The existing retained cohort
handoff consolidates the exact response collection, pre-reference
evaluator artifact lock, independently replayed physician references
and optional diagnostic receipts. The existing evaluator version
monitor compares declared configuration commitments over time. This
adapter connects those two workflows without adding a new clinical
risk ledger, persistence layer, release authority or provider client.

## Evidence scope

A monitoring baseline applies to one exact independently replayed
research handoff. The handoff can be incomplete or contain unfavorable
findings; successful replay is not clinical qualification. A clear
monitoring observation does not resolve any previous evidence gap.

For matched studies, the scope is the original cohort. For protected
studies, explicitly choose qualification or external. An empty
protected partition cannot establish a monitoring baseline. The
original protected handoff, split design and separation audit must
independently replay. The monitor does not decode development
artifacts or pool qualification and external evidence.

The monitoring roster contains one entry for every frozen target arm
and evaluator, with a domain-separated digest of their identifiers.
The scope digest commits to the selected partition, original cutoff,
declared unit and group identities, and frozen clinical scope metadata.
It is not a verified patient or population identity. Reordering the
unit inventory does not change this digest.

The following original monitor fields are bound to the existing
study design:

| Monitor field | Frozen study commitment |
| --- | --- |
| evaluator_identity_sha256 | Declared evaluator identity |
| target_identity_sha256 | Declared target arm identity |
| policy_sha256 | Declared evaluator policy commitment, not routing-policy selection |
| source_policy_sha256 | Original cohort source policy |
| scope_sha256 | Domain-separated scope commitment for the selected study view |
| reference_protocol_sha256 | Original declared reference-basis commitment |

The last field is a binding to the original reference basis, not
verification of a protocol document or actual reviewer independence.

The remaining fields must be provided explicitly by the operator:

- prompt_sha256
- configuration_sha256
- source_snapshot_sha256
- decoder_sha256
- tool_contract_sha256

These fields are declared commitments, not values obtained from a
provider. The configuration-basis digest already in the original
evaluator design is not silently relabeled as the actual runtime
configuration. The original presentation specification is separately
committed as a roster field. No hash proves actual prompt delivery,
model weights, source retrieval, provider behavior or tool execution.

## Prepare a monitor roster

Use the existing offline module:

    python -m caeval.citation_evaluator_cohort_retained_cli

The monitor-roster command takes the original cohort design and pin,
evaluator design and pin, and retained design and pin. It produces
a metadata-only roster receipt, with bound and operator-declared
field names and the original evaluator dependencies of each routing
policy.

Protected-monitor-roster additionally takes the original split and
pin, original protected routing policy and pin, retained design and
pin, protected design and pin, and --partition qualification or
--partition external. The generated scope commitment differs across
partitions. A roster for an empty partition is useful for inventory
inspection but cannot become a monitor baseline.

Retain the exact independently generated entry IDs. The monitor spec
contains exactly:

    monitor_id
    protocol_sha256
    baseline_on
    entries
    research_only

The entries array must contain every roster entry exactly once.
Each entry contains entry_id, declared_commitments, basis_sha256,
and max_observation_age_days. Declared commitments contain exactly
the five operator-declared fields above. Age is an integer from
zero through 365 days. The declared baseline date cannot precede
the original study cutoff (or protected separation assessment date).

The protocol and basis digests refer to independently retained
operator documentation. They do not authenticate the actor or
establish actual prospective registration. No observations are
performed by this CLI.

## Freeze the monitor against an exact replayed handoff

The monitor-freeze command takes the original handoff-report inputs,
including all independently retained pins, the original handoff
receipt and pin, and --spec. In addition to the handoff-report
arguments, supply:

    --handoff-receipt
    --handoff-receipt-pin
    --spec
    --out

The original handoff is independently reconstructed before the
monitor design is created. The original version-monitor baseline
is embedded as its canonical envelope, with the original field
named qualification_report_sha256 bound to the research handoff
digest. That historical field name does not assert clinical
qualification. The new design also contains the exact original
entry roster and separates bound from operator-declared fields.

Protected-monitor-freeze uses the same protected handoff-report
inputs plus --partition. The selected partition must be nonempty.

Use monitor-baseline or protected-monitor-baseline to extract the
original canonical version-monitor baseline. Those commands require
the original handoff inputs and independent monitor-design and
monitor-pin, and independently replay the monitor design before
returning the original baseline.

To seal a declared observation using the existing canonical monitor:

    python -m caeval.citation_research_controls_cli monitor-observe

Supply --baseline, --baseline-pin, --observation, and --out.
The original observation contract requires entry_id, observed_on,
state, commitments, basis_sha256 and unavailable_reason. Available
observations provide all eleven fields; unavailable observations
provide no commitments and a canonical documented reason. The
observation date cannot precede the baseline date.

Retain the observation and its independent pin. A self-generated
pin without external custody does not prove authenticity.

## Monitoring impact and declared dependency review

Monitor-report takes the original monitor-freeze inputs except the
spec, plus:

    --monitor-design
    --monitor-pin
    --observations
    --monitor-as-of
    --out

The observations file is the original canonical array of observation
and observation_sha256 pairs. Monitor-verify additionally takes
--receipt and --receipt-pin. Protected commands use the original
protected handoff arguments and the exact selected partition.

The original monitor's per-entry observation states, historical
changes, unavailable observations and stale intervals are retained.
The impact projection classifies entries into three states:

1. Declared change detected: at least one exact commitment differs
   from the baseline in the supplied history. Later restoration of
   the original declaration does not erase the detected change.
2. Unresolved observation gap: no detected declared change, but
   the original monitor detects missing, unavailable or stale
   observations or historical gaps.
3. No detected declared change or gap: only the supplied declared
   observation inventory has passed the original metadata checks.

A declared change takes precedence as the summary state, but an
observation gap remains separately visible. No state establishes
actual model identity or observed clinical deterioration.

For each arm, the impact report uses the frozen routing policy
dependency roster to identify policies depending on an affected
evaluator. It retains the original response and known task counts
from the handoff; these are historical evidence denominators, not
a number of newly exposed patients. Review-all has no evaluator
dependency and does not inherit evaluator-dependent review flags.
Its own policy is not monitored or independently qualified by
this adapter.

The source of the review flag is an exact declared dependency
change or observation gap, not an automatic clinical stop or
deployment decision. The earlier metrics remain historical.
The report does not rebind the handoff or extend qualification.

## Append-only observation checkpoint history

The original monitor retains changed declarations within the
supplied observation array. However, an operator could submit a
different, smaller array in a later invocation. The history
adapter prevents that form of history replacement relative to
the independently retained prior snapshot.

Each history snapshot has as_of, observations, receipt and
receipt_sha256. The receipt is the original cohort monitor
impact report for that cutoff, independently retained before
the next checkpoint. The adapter replays each report with the
original handoff and monitor design, verifies the observation
inventory, and checks that every previous entry/date receipt
remains present with exactly the same digest.

Cutoffs cannot move backwards. New observations cannot be
inserted at or before a previously closed cutoff. If evidence
arrives late or an old observation is wrong, retain the original
history and handle the correction through separate governed
review rather than retroactively rewriting the checkpoint.
Equal-cutoff snapshots are permitted only without new observation
keys. No actual chronological ordering is established by dates
declared inside artifacts.

Monitor-history and protected-monitor-history use the original
monitor-report inputs except observations and monitor-as-of.
Provide --snapshots and optionally --expected-prior, the
independently retained checkpoint digest immediately preceding
the final checkpoint. Monitor-history-verify adds receipt and
receipt-pin, and must use the same expected-prior value.

Each checkpoint binds the prior checkpoint digest, original
handoff, monitor design, report digest, cutoff and exact
observation inventory digest. The final history exposes all
checkpoint digests, newly supplied observation commitments and
per-entry and per-policy status transitions. It separately
retains entries with a declared change or observation gap at
any checkpoint. A later clear observation does not erase the
historical gap record.

The history is bounded at 24 snapshots; the original observation
limit remains in force. It is an offline consistency check,
not a durable external audit service. Without an independently
retained prior checkpoint an attacker could rewrite a complete
self-contained history and recalculate its hashes. Even an
anchored history cannot establish that the real observation
inventory was complete or actual observation dates accurate.

## Historical physician-reference dependency reconciliation

The existing retained reference revision workflow compares two
reference snapshots on the same frozen response plans and
evaluator attempts. The handoff-dependency projection independently
replays both consolidated handoffs as well as that original
reference-revision calculation.

Prepare previous and current files containing:

    evidence
    base_report
    base_report_sha256
    supplements
    handoff
    handoff_sha256

Both snapshots must use the same collection, evaluator artifact
lock, retained handoff design and (for protected studies) separation
assessment. The handoff-dependency command takes the original
verify-lock inputs plus handoff-design, handoff-pin, previous and
current. Verify-handoff-dependency adds the resulting receipt
and receipt-pin. Protected variants additionally take the exact
original separation audit arguments.

The group routing and group integrity receipts bind their original
base report. When that report changes, their prior digests cannot
be substituted for the current receipts, even if the binary
reference labels happen to be unchanged. The source lineage
receipt is reference-free; if both snapshots supply it, the
exact receipt must remain unchanged on the same artifact lock.

Missing components are still missing. A reusable prior receipt
is not automatically supplied, and a required missing diagnostic
does not count as successful replay. The dependency report records
changed commitments, missing replays, reference attachment
transitions, per-arm known task counts and exact changed/reversed
binary label counts. The earlier handoff remains independently
replayable against its earlier evidence.

A revised reference or handoff does not automatically rebind a
monitor baseline, invalidate an institutional claim, change a
routing policy, or select either reference as truth. Those are
separate governed actions outside this research projection.

## Verification and release

Synthetic tests cover exact monitor roster and field bindings,
empty and protected scopes, all original monitor fields, policy
dependency changes, stale and missing observations, historical
restoration, omission and substitution of observations, retroactive
insertion, independent checkpoint anchoring, revised handoff
dependencies, missing components, scope substitution and private
CLI publication.

The copied committed history-extension and policy dependency
kernels were executed locally using minimal validation/date
shims. All 2,187 inventory extension scenarios and 4,096
dependency assignments matched independent set predicates.
These isolated checks are not execution of the complete modules.

The preceding branch head 117e7d76 passed its Python 3.11 suite
(3,313 tests passed, 2 skipped, 148 subtests passed) and fixtures,
capabilities, wheel and smoke jobs. The other Python jobs were
cancelled after the branch advanced concurrently. The new
changes require their own integration CI. Local checkout remains
blocked by DNS resolution.

All artifacts are restricted research metadata. Digest commitments,
rare counts, declared scope and evidence associations can reveal
sensitive information. They are not anonymization certificates.
No clinical validation, actual provider identity, independently
verified chronology, patient outcomes or deployment authority is
established by these workflows.
