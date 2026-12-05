# Native monitor delivery and health integration regression

This synthetic acceptance increment joins the actual institutional
monitor ingestion WSGI app, bound local HTTP worker, durable outbox,
real relay WSGI app, relay inbox and external review record, and
durable heartbeat. Both endpoints bind only to ephemeral loopback
ports, with separate owner-only synthetic credentials. No external
network, clinical records or real care system are involved.

Two scoped candidates have distinct native monitoring plans and
independent outboxes, relays and health records. Independently
enumerated expected alert IDs and transitions exercise missing
windows, late reporting, threshold equality, clinical incident
documentation and version reassessment. Transport delivery and relay
review cannot clear a native alert or establish human delivery,
clinical safety or deployment authorization.

Interruption after the real relay commits but before the worker
acknowledges local state retains the exact pending attempt. An outage
or a valid credential for another monitor cannot clear the checkpoint.
Native revocation followed by explicit replacement is tested with
the actual source credential boundary. A sink outage, retry and stale
heartbeat remain separate from clinical incident state.

The final scenario verifies that a documented external version
incident resolution does not authorize new aggregate reports on a
changed system; exact offline source package verification retains the
reassessment requirement. All source data and governance inputs are
synthetic. This is not a full clinical or hospital operations
acceptance, and the original #188 candidate remains unchanged.

Run:

    python -m pytest -q tests_unit/test_issue160_native_monitor_delivery.py

Prior exact head 9ea88791bcb4f73dc3c10abc3b8f33871d5bc00f completed
dedicated handoff run 47532266375 with 159 passing and three skipped
tests on each focused Python interpreter, and exact dossier run
47532266368 with 148 passing and two skipped tests on each interpreter.
The frozen native requirement handoff and source dossier both passed.
Ordinary full CI remained in progress at the last observation.
Those results are not transferred to this new regression head.

## Coherent synthetic chronology and credential rotation

Older focused run 47543671299 (Python 3.12 job 145747366624) reported
three failures after successful ingestion writes. The native monitor
compared real December 2026 audit timestamps against an artificially
frozen January 2020 monitor date. Future audit event refusal is
intentional; production authorization, time and replay rules must not
be changed to pass a synthetic test.

The corrected fixture uses an explicit synthetic UTC clock local to
the institution-access and ingestion modules, starting before account
creation. The monitor date aligns with this clock. HTTP and relay time
and the worker-health fixture remain separate. Advancing a week
reauthenticates expired administrative sessions, verifies expiry of
original grants and issues scoped replacements; it never extends old
grant lifetimes. A new negative test deliberately moves the monitor
date behind a committed audit event while retaining the credential.
It checks source refusal, unchanged checkpoint and relay inbox, and
the genuine transition after correcting the source date. No production
code is changed. The older run reported 166 passing, three failing,
three skipped tests. Corrected-run outcomes remain to be observed.

## Scoped grant lifetime and transactional delivery acceptance

The extended native HTTP regression now commissions a check-only
polling grant and a separate report/incident grant. It verifies
exact monitor/plan/minimum-lifetime preflight, refusal of cross-scope
and overbroad credentials, and that polling does not consume write
usage. Three atomic batches stage a valid first report and then fail
on foreign scope, unfinished window or invalid counts. Their native
event rows, audit receipts and delivery state must remain unchanged.
A subsequent valid retry of the same request identity is allowed
because no failed request was committed.

A separate injected boundary places the receipt audit at the exact
exclusive expiry while the event was staged before it. This must
roll back the entire native transaction. The identical request
committed one second before expiry is verified against actual
persisted event/receipt identities, audit ordering and lifetime.
Exact historical alert acknowledgement remains idempotent after a
late report removes that condition; a new action on the removed
condition is refused. Repeated check-only HTTP reads consume no
write use. The original source grant and receipt remain unchanged
when an expired credential is explicitly replaced and health
recovers. The other candidate's persisted events and delivery state
remain isolated throughout.

The dedicated handoff workflow also registers the concurrent
change/retest dependency oracle, so the complete current focused
acceptance includes that module. These are fictional software
regressions; neither event timestamps nor external action attestations
establish source truth or clinical resolution. The production
monitoring and authorization policy is unchanged.

## Concurrent native transactions and exact alert delivery

Four additional tests exercise the real native SQLite authorization and
receipt transactions using independent connections and simultaneous
barrier-started calls. Six identical concurrent requests must produce
one exact receipt and one committed event pair. Conflicting same-ID
requests have exactly one winning payload; different-grant namespaces
remain separate, and a fresh request ID cannot overwrite immutable
window content. The actual candidate-specific relay receives precisely
the transitions implied by the committed winning records.

A six-way competition for two request slots must retain two distinct
receipts and one shared immutable report, with all excess attempts
refused. At capacity, exact historical retries and authorized reads
remain possible without consuming additional slots. The invalid
multi-event batch versus valid same-ID request race must never leave
a partial incident or receipt regardless of serialization.

Four independent revocation races record the actual ordering of native
grant issuance, event/receipt and revocation audit sequences. Either
legal order is allowed: a complete receipt before revocation, or a
refused submission. No test assumes the operating-system scheduler
will exercise both orders. No committed receipt may occur after its
revocation, all later access using that token must fail, and the
unrelated candidate's grant and event history remain unaffected.

The test harness only classifies native ValueError authorization
failures as refusals; unexpected exceptions and SQLite lock errors
are failures. No production authorization or transaction semantics
are modified. The new tests are synthetic and do not establish
clinical outcomes, operational safety or institutional approval.

## Native partial-corruption refusal through the actual worker

Thirteen targeted single-cell mutations in the disposable SQLite
fixture challenge grant scope/lifetime/capacity, request and receipt
commitments, foreign or overclaiming receipt payloads, event identity,
receipt audit identity/outcome/lifetime, a changed candidate metric
and a future-dated candidate event. Eleven affect the shared structural
inventory; two affect the selected candidate's exact replay. The
test preserves that distinction instead of assuming every fault is
isolated or every readable candidate proves global inventory health.

The actual HTTP poll must refuse rather than emit an empty feed.
The outbox sequence, last acknowledgement, pending state, relay
inbox and sink-call count must remain unchanged, while durable
operational health records the failed cycle. Restoration of each
original cell is followed by exact history and source-feed comparison.
A final valid poll may recover worker health but cannot invent a
delivery transition, attest clinical resolution, or alter the
historical native receipts.

This is single-field consistency testing, not cryptographic
authentication of the SQLite database or proof against an adversary
who can rewrite all related records. It uses no real patient data.
