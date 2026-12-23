# Portable committee dossier acceptance across protected study withdrawal

This extends the existing source-bound two-candidate lifecycle regression
rather than adding another production pathway. The original source-locked
study, separate competitor, committee publication, scope-specific
withdrawal and restored workspace are the same synthetic fixtures.

The observer and administrator explicitly export metadata-only committee
dossiers. The recipient independently verifies exact expected export pins,
including the original current export, a later historical view of the same
snapshot, and the new current snapshot. The protected research projection
is verified as metadata only. No raw study data, reviewer labels, source
bytes, private association/event commitments, credentials or independent
clinical findings are embedded. The historical export remains verifiable
as the original historical observation, not as evidence of present state.

Fourteen structural attacks re-seal both the nested snapshot and the
outer dossier: invalid release state, absent or foreign projection,
altered denominator, duplicate identities, new private fields, forged
clinical/operational authority and inconsistent inactive states. An
otherwise structurally valid but differently sealed minimized snapshot
is explicitly distinguished from the independently pinned original;
structural verification alone is not source authenticity.

A fresh administrative deferral is included only in the current export.
A forged purchase approval is rejected. After stopped backup/restore,
the exact historical and current portable exports reproduce, while
the original export remains available separately with its original pin.

The tests do not establish clinical validity, actual human authorization,
signature authenticity, completeness of hidden evidence, or real care
readiness. The original candidate and previous clinical protocol remain
unchanged.

Run:

    python -m pytest -q tests_unit/test_issue160_linked_study_candidate_lifecycle.py
