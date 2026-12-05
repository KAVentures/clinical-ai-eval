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
