# Two-candidate synthetic native lifecycle regression

This is additional test-only work for issue #160 section 13. It does
not introduce new production functionality, change the #188 candidate,
or constitute the full offline master acceptance scenario.

The new disposable-workspace integration tests combine actual existing
buyer-plan, institutional programme, FHIR and imaging source, committee,
monitor and native version successor services. They cover:

- two distinct synthetic candidate systems at the same version string;
- one incomplete evidence roster and a partly sealed imaging study;
- explicit source associations, wrong-vendor denial and separate
  source presence versus clinical/canonical requirement status;
- native browser role boundaries and stale export rejection;
- two monitor identities, idempotent aggregate retry, wrong-scope
  denial, synthetic version incident, separate acknowledgement
  authorization and unchanged monitoring for the other candidate;
- approved native version reassessment of only one candidate,
  no implicit carryover of either source association, a fresh explicit
  retest association for the changed candidate and explicit re-linking
  of the unchanged candidate's still-exact source;
- separate administrative version comparison with no performance
  comparison or deployment authorization;
- exact historical export replay and explicit current source loss after
  synthetic database tampering.

Run:

    python -m pytest -q tests_unit/test_issue160_two_candidate_lifecycle.py

The focused handoff workflow executes this test module in both Python
3.9 and 3.12. Results should be reported only after those jobs complete.

Still missing from this single scenario are a joined qualified-reference
fixture, protected randomized/adaptive physician review, independent
mock adjudication, risk-bound and profile decisions, a signed committee
fixture, the full delivery/acknowledgement chain, and joined portable
replay of all constituent evidence. Related components have separate
existing tests; that is not evidence that the full sequence is composed.
Actual clinical research, representative site outcomes and independent
review remain outside this synthetic software test.
