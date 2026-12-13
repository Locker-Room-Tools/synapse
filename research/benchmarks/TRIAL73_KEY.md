# Cycle 73 behavior key

Require every requested part. Accept equivalent wording. Ignore citations.

- R1. EnricherStack.Empty initializes the absent stack. The bookmark holds the pre-push state.
- R2. The double value in nanoseconds within inclusive long bounds goes to long. Other valid values use BigInteger. The BigInteger range failure throws ArgumentOutOfRangeException.
- R3. Success is 200–299, error 400–599. 302 is outside is_error but raises HTTPStatusError.
- R4. Both return Nil and the read error. The pool refills when the position reaches randPoolSize. Position does not advance on failure.
- R5. Display prefixes the underlying message with "DecodeError: " and source returns the inner error. OutputSliceTooSmall displays "Output slice too small" with no source.
- R6. Explicit kwargs win. The current context is parent. The child stores kwargs in its params for subsequent forwarding.
