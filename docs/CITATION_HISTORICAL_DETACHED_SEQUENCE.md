# Historical detached reference sequence

Refs #160 §§2, 8. The native detached pair inspection is now composable
across a bounded declared history. This does not replace the original
retained study or scientific revision replay.

The module accepts one to twelve ordered detached exports, each with
an independently retained index pin. Every supplied export is inspected,
including repeated exports. Adjacent pairs use the native comparison
engine. Global commitment checks additionally catch inconsistent
nonadjacent recurrences of an attachment, result, or cell-specific
reference projection. No individual reference transition is inferred.
Protected qualification and external partitions remain separate in the
native comparisons; the history's total commitment count is operational
metadata, not a pooled clinical endpoint or denominator.

## Offline use

Keep all files and parent directories private. Replace example variables
with independently retained values, not hashes copied from an untrusted
export at verification time.

```sh
python -m caeval.citation_retained_detached_history_cli inspect \
  --snapshot "$FIRST_EXPORT" "$FIRST_INDEX_PIN" \
  --snapshot "$SECOND_EXPORT" "$SECOND_INDEX_PIN" \
  --out "$PRIVATE_HISTORY"
```

To extend a history, supply the whole ordered prefix again and append
the next export. Retain the previous checkpoint digest separately.

```sh
python -m caeval.citation_retained_detached_history_cli inspect \
  --snapshot "$FIRST_EXPORT" "$FIRST_INDEX_PIN" \
  --snapshot "$SECOND_EXPORT" "$SECOND_INDEX_PIN" \
  --snapshot "$THIRD_EXPORT" "$THIRD_INDEX_PIN" \
  --anchor-position 2 --anchor-pin "$SECOND_CHECKPOINT_PIN" \
  --out "$PRIVATE_EXTENDED_HISTORY"
```

Use the same snapshot arguments and anchor, if any, with `verify`,
`--receipt` and an independent `--receipt-pin` to reproduce a history.
Verification rejects a mismatched declared index sequence or authority
claims before reading transport directories. A mismatched checkpoint
stops processing before the next snapshot. Output is exclusive.

The CLI streams transports using the existing private directory reader.
There is an aggregate 192 MiB canonical transport budget and a
100,000 distinct cell/reference commitment limit. Exceeding either limit
refuses the whole operation rather than dropping records. These are
software resource limits, not scientific sample-size recommendations.
Physical directory limits and per-artifact limits also remain in force.

A hash chain is not a trusted timestamp, signature, authenticated
reviewer identity, proof of history completeness, or evidence that the
latest reference is correct. The caller must independently retain the
anchor; an unanchored sequence can be rewritten and resealed. An
identical repeated snapshot creates a different checkpoint position,
not a new independent encounter. Digests and counts remain restricted
research metadata. Original evidence custody, full native scientific
replay and independent clinical qualification are still required.
