# Issue #160 — actual CI failure remediation

Run 46323026975 at PR head 8623f0fcca273a963ea03924c11f43f90aea6fdd
completed with six identical unit failures on Python 3.9, 3.11 and
3.12. Capabilities, smoke, and fixtures passed. All seven installed
acceptance stages passed. The retained payload artifact 15337829647
showed exact source-to-wheel agreement for both profiles and exact
signing-profile installed application and stable dependency agreement.
The core profile had an unexpected installed file:
caeval/_data/out/eval_plan.yaml. Core dependency comparison was skipped
by shell error handling and signing receipt reconciliation subsequently
failed on the absent core dependency receipt.

This change addresses the actual causes without weakening the evidence
gate: installed CLI defaults write to the caller's out directory,
while checkout defaults and explicit external CAEVAL_HOME overrides
retain their existing layout. Both payload commands execute and retain
available receipts even if one returns an adverse status. The combined
receipt check is still required when both profiles pass.

Mutable test workspaces are now function-scoped so prior custody
registrations, holds and acknowledgements do not contaminate later
global inventory assertions. The independent replay test removes its
deliberate nested-directory adversary before its clean replay. The
capped-cost test specifies a valid minimum savings threshold below
its deliberately small cap; the production protocol is unchanged.

This is remediation, not confirmation of successful CI. Run the
entire unchanged matrix and installed wheel acceptance at the new
head before making a consolidation decision.
