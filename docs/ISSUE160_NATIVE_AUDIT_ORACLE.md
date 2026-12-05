# Native protected audit with exact reference-accounting oracle

This test-only increment joins actual institutional account creation,
protected audit ledger, two frozen evaluator screening rosters, the
probability audit and discovery draw, primary review and adjudication,
finalization and offline dossier replay. It is an additional synthetic
acceptance component of the original issue #160 section 13. It does
not attach these fictional audit scopes to real buyer or clinical
records, assert evaluator qualification, or change the #188 candidate.

Five separately frozen synthetic studies in one disposable workspace
cover a complete zero-event audit, resolved disagreement, three
different unresolved reference states, harm found only through
risk-prioritized discovery, and a complete census. Two strata with
different populations and sampling fractions make weighted inference
and unknown propagation observable.

The independent arithmetic oracle enumerates each possible finite
population event count and directly evaluates the hypergeometric lower
tail with integer binomial coefficients. It checks all reported
stratum and aggregate bounds, the optimistic sensitivity analysis,
weighted estimates, missing-label handling and logical ranges against
the known synthetic reference schedule. It does not duplicate the
production binary-search inversion. The draw itself is canonical
production sampling; the test does not infer randomization or
population representativeness from deterministic fixtures.

The actual native reviewer packets are checked against the exact
frozen draw roster, and wrong-reviewer/previous-study packet
commitments are refused. The second primary packet remains valid
after independent first-primary submission; adjudication opens only
for completed disputed or indeterminate primary pairs. Missing
primary labels, missing adjudication and indeterminate adjudication
remain distinct unresolved states at finalization.

Both pre-draw evaluator rosters are separately reconciled against
observed per-stratum/category population, sampled labels, unknowns
and discovery labels. Screening outputs do not become reference
labels and discovered harms do not enter probability inference.
Workload records distinguish submitted review duration from total
clinical workload and retain planned overhead limitations.

The original ledger's exact dossier verifier is invoked using the
external head and report commitments. Re-sealing an invented
clinical-validation flag and substituting a previous study head
must fail. The restricted observer access test verifies that
administrative access to evidence does not imply authority to read
the native study dossier.

Run locally in an appropriate disposable environment:

    python -m pytest -q tests_unit/test_issue160_native_audit_oracle.py

The dedicated handoff workflow executes this test on Python 3.9 and
3.12. This is native software acceptance under synthetic labels only.
Actual clinical reference qualification, independence, sampling
validity, clinical outcome evidence, privacy and security assessment,
and institutional approval are separate. A single fully composed
end-to-end two-candidate workflow with protected clinical-reference
fixture, audit, risk, responsibility, signed committee, incident
delivery, retest and joined portable replay is still outstanding.

## Prior corrected lifecycle verification

The previous #189 head 689778b125b3c383dc97c631e9a077ef18aede71
completed dedicated handoff run 47501318995 successfully. Both
focused interpreters reported 76 passed. Native replay reproduced all
98 requirement routes and report
cb18ca0d1fd2e6a934c1cf35e54a882928ea4791710aa7ca2382379a44899edc.
The previously corrected browser-detail route test is included in
those results. The full #189 suite was still running when observed;
these results are not transferred to a later head.
