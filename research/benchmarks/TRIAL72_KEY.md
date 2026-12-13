# Cycle 72 behavior key

Require every requested part. Accept equivalent wording. Ignore citations.

- R1. Pass three None arguments. Replace the unwound stack with a fresh ExitStack. Raise Exit with the code.
- R2. First Set replaces defaults and marks changed. Append extends the existing slice and leaves changed alone.
- R3. A PropertyEnricher wraps the property. The bookmark holds the prior stack from before the push.
- R4. encode, encode_string and encode_slice respectively. The slice helper returns Result<usize, EncodeSliceError>.
- R5. Raise RuntimeError on type mismatch. Check is_closed and set it true before shutting down the stream.
- R6. 36 bytes. Invalid text returns the bytes for null, invalid binary returns a nil byte slice. Both have nil error.
- R7. Only double checks explicitly. Long splits days and ticks within the day and multiplies that remainder by NanosecondsPerTick. Double scales the entire value by NanosecondsPerTick.
- R8. Apply the known original mode to the temporary file before replacement. Unlink the temporary file and re-raise the exception on failure.
