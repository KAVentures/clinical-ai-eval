# Supplemental source packets and reviewer observations (issue 160)

The supplemental inventory contains exact historical path/entry
contexts, static observations and review reasons. This companion
workflow supports actual operator inspection rather than treating
static features as approval.

## Private selection

Create a JSON selection document using context IDs from the exact
pinned inventory:

```json
{
  "selections": [
    {"review_context_id": "<exact old ID>", "reason": "inspect original revision"},
    {"review_context_id": "<exact new ID>", "reason": "inspect final revision"}
  ],
  "comparisons": [
    {
      "from_context_id": "<exact old ID>",
      "to_context_id": "<exact new ID>",
      "reason": "review the changed document"
    }
  ]
}
```

All IDs must be actual SHA-256 commitments from the inventory.
No automatic risk ranking or review assignment is computed.
An ordered comparison requires two different explicitly selected
contexts at the same path. Omitting a context does not close it.

Freeze the selection with:

```sh
python -m tools.issue160_supplement_review_packet freeze \
  --inventory /private/inventory.json --inventory-sha256 "$INVENTORY_PIN" \
  --selection /private/selection.json --confirm-private-custody \
  --output /private/packet-plan.json
```

Capture the packet on the same trusted complete native repositories
and historical plan and report used by the inventory:

```sh
python -m tools.issue160_supplement_review_packet capture \
  --inventory /private/inventory.json --inventory-sha256 "$INVENTORY_PIN" \
  --packet-plan /private/packet-plan.json --packet-plan-sha256 "$PACKET_PLAN_PIN" \
  --baseline-repository /private/baseline --supplement-repository /private/supplements \
  --history-plan /private/plan.json --history-plan-sha256 "$PLAN_PIN" \
  --history /private/history.json --history-sha256 "$HISTORY_PIN" \
  --confirm-private-custody --output /private/packet.json
```

The packet contains bounded raw text lines and explicitly selected
pairwise diffs. The inventory is natively replayed before source
previews are read. Unavailable previews, omitted contexts and
unresolved obligations remain explicit. Do not copy the packet
or its raw source to CI logs, public PRs, or unapproved systems.
The verify action uses the same inputs and the prior packet and
pin, writing a fresh output.

## Self-declared reviewer notes

A separate append-only journal records observations, follow-up
requests, disagreements and withdrawals. It does not record
automated clearance. The notes plan binds the exact packet and
each selected context digest. The initialize, append and verify
actions replay the packet and inventory on native source before
recording or verifying notes.

```sh
python -m tools.issue160_supplement_review_notes freeze \
  --packet /private/packet.json --packet-sha256 "$PACKET_PIN" \
  --confirm-private-custody --output /private/notes-plan.json
```

The subsequent actions require the same packet inputs plus
`--notes-plan /private/notes-plan.json --notes-plan-sha256 "$NOTES_PLAN_PIN"`.
Use initialize to create an empty journal. Append requires
`--journal`, `--journal-sha256`, and an explicit `--response` JSON
file, plus a new output path. Each response has exactly these
fields:

```json
{
  "review_context_id": "<exact selected context ID>",
  "reviewer_label": "reviewer-a",
  "action": "followup_requested",
  "note": "Verify this claim against independent evidence.",
  "evidence": [],
  "withdraw_event_sha256": null
}
```

The reviewer label is pseudonymous and not authenticated.
Evidence entries have a supported kind and exact SHA-256 digest;
their validity is not verified by this tool. Withdrawal requires
the exact earlier active nonwithdrawal note hash, same selected
context and same self-declared reviewer label. The withdrawn
event stays in the chain. Retain every journal pin separately.
A changed packet requires a fresh journal, not automatic migration.

Do not enter patient data, secrets, or private source in notes.
The tools do not guarantee detection of sensitive content. Notes
are not clinical evidence, security certification, review closure,
or authorization to deploy, merge or supersede a dependency.
