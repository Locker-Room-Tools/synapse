# Cycle 75 behavior key

Require every requested part. Accept equivalent wording. Ignore citations.

- R1. Pass three None arguments. Replace the unwound stack with a fresh ExitStack. Raise Exit with the code.
- R2. First Set replaces defaults and marks changed. Append extends the existing slice and leaves changed alone.
- R3. A PropertyEnricher wraps the property. The bookmark holds the prior stack from before the push.
- R4. encode, encode_string and encode_slice respectively. The slice helper returns Result<usize, EncodeSliceError>.
- R5. Raise RuntimeError on type mismatch. Check is_closed and set it true before shutting down the stream.
- R6. 36 bytes. Invalid text returns the bytes for null, invalid binary returns a nil byte slice. Both have nil error.
- R7. Construction accepts both 0x80 and tab. Conversion rejects 0x80 and accepts tab.
- R8. NanosecondsPerSecond. The upper bound is (MaxDays + 1) times SecondsPerDay minus one. The double overload calls FromNanoseconds.
- R9. The nullable overload adds a struct constraint. Both equality and a null comparison target fail validation.
- R10. Add one to the zero-based day. Minus one nanosecond gives day minus one and NanosecondsPerDay minus one (86,399,999,999,999).
