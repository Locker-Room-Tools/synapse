# Cycle 78 behavior key

Require every requested part. Accept equivalent wording, expressions or values. Ignore sites.

- R1. MaxDays is (1 << 24) - 1 or 16777215. MinDays is ~MaxDays or -16777216. Last second is (MaxDays + 1) times SecondsPerDay minus one.
- R2. A variable initialized with the four bytes of null, both errors nil.
- R3. StartOfTime then EndOfTime. Neither branch uses the date formatter.
- R4. SourceContext, source.FullName and the current logger itself on null.
- R5. The literal is default. OrdinalIgnoreCase comparison. Rules without sets are accepted.
- R6. NonNegativeTicksToDays, subtract 719162 days.
- R7. Keep the existing list. Return the strategy itself.
- R8. Duration.FromSeconds receives seconds, then Instant.FromTrustedDuration wraps the result.
- R9. Pass three None arguments. Replace the unwound stack with a fresh ExitStack. Raise Exit with the code.
- R10. encode, encode_string and encode_slice respectively. The slice helper returns Result<usize, EncodeSliceError>.
