# Cycle 69 behavior key

Require every requested part. Accept equivalent wording. Ignore citations.

- R1. The initial lookup misses and the context provides a token normalizer. Retry with the normalized command name.
- R2. Both return the parse error. UUID stays unchanged. NullUUID clears Valid and leaves the stored UUID unchanged.
- R3. Construction accepts both 0x80 and tab. Conversion rejects 0x80 and accepts tab.
- R4. Meet the logger minimum and, if present, the level switch minimum. Forward NoPropertyValues or an equivalent empty list.
- R5. 200 through 299 inclusive returns the response itself. A missing request raises RuntimeError before the success test.
- R6. The implicit string is +1. Explicit 5 replaces the count with 5.
- R7. Checked returns OutputSliceTooSmall as an error. Unchecked panics on insufficient space and returns the underlying decode error for malformed data.
- R8. MinMilliseconds through MaxMilliseconds. MillisecondsPerDay and NanosecondsPerMillisecond in that order.
