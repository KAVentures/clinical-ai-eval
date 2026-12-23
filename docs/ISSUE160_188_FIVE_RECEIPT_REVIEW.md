# Exact #188 partial receipt and full-suite progress

## Observed completed partial replay

Dedicated run 47429844736 completed all three jobs successfully.
Native receipt job 145388306967 replayed the exact candidate
checkout and verified the three application archive byte commitments
(1,133,190 bytes in aggregate), both application source receipt
associations, six release identity claims, and no selected receipt
review blockers. Its minimized summary and report digest are retained
in [the partial log observation](issue160/retained-partial-receipt-188-47429844736.json).
One provider scope blocker remains. The full workflow was not observed
successful at the time of this replay. The temporary raw archive
collection and original full report were not retained durably by this
job; the saved summary is not a canonical native report.

## Subsequent five-archive selection

The exact #188 CI run 47424311256 completed the 3.11 and 3.12 full
Python suites successfully. Each reported 13,545 passed, 75 skipped,
seven warnings, and 148 passing subtests. The 3.9 suite was still
in progress when the provider listing was captured. These are separate
interpreter execution observations, not 27,090 distinct tests.
The two pytest receipt archives are present with provider IDs
15899442490 and 15903125968. The original three archive selections
remain unchanged. The new frozen selection includes these five
artifacts and explicitly leaves pytest-3.9.zip unselected.

The native workflow now replays the five-archive scope, using the
same exact checkout, independently retained source audit commitment,
original CI attempt and existing canonical partial receipt verifier.
It must reproduce both selected pytest source associations, both
application associations and the selected byte commitments. The later
appearance of a third pytest archive does not expand the frozen
selection. A separate complete six-archive review is required once
the third exact artifact becomes available.

The retained full-suite log projection does not authenticate execution
or substitute for archive validation. Provider scope blockers and
independent release, semantic, clinical and governance approvals
remain separate. No #188 or main-branch source changes were made.

## Worklist defect

Both focused interpreters and the native job in run 47434639305
failed when the worklist passed Python sets into a canonical JSON
comparison. Canonical serialization correctly refuses sets. The
two roster membership comparisons now use exact set equality
through the standard guard, retaining strict missing/extra reference
detection without changing the JSON serialization contract. The
previous focused pass for the receipt verifier and the earlier
successful #188 source dossier remain separate observations.
