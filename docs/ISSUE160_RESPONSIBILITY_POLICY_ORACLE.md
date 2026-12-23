# Finite responsibility-policy and execution timing acceptance

Additional test-only acceptance for issue #160. The existing frozen
responsibility contract is a synthetic rehearsal, not operational
access control or institutional authorization. The suite does not call
external tools or clinical systems.

- A decision table covers all five profiles, both resolved and unresolved
  component identities, four action identifiers, and combinations of
  identity mismatch, expiry, monitor staleness, information gaps,
  reviewer availability and review outcomes. Each configuration
  has 384 traces, for 3,840 total joint-policy scenarios.
- An independent timing model exercises 540 combined cases at exact
  proposal, review, freshness, action-delay and contract-expiry
  boundaries. It checks all observed violations rather than treating
  a single reported failure as sufficient.
- Escalation acknowledgement is independently checked at the exact
  deadline; a timely acknowledgement does not establish a clinical
  resolution or known outcome.
- All eleven evidence domains cycle through five reported states.
  Even all domains with submitted source cannot imply evidence
  acceptance, clinical validation or authorization.

The test checks stable independent-unit and variant counts, exact
report replay and input-order invariance. These cases are correlated
synthetic variants, not independent patients, external evidence, a
statistical estimate of clinical risk or a proof of safety.
