# Cycle 71 behavior key

Require every requested part. Ignore file names and citations.

- R1. Stop when there is no parent. Return a leading space plus the string reason, otherwise an empty string.
- R2. Comma plus space. ASCII by default. Bytes are returned unchanged.
- R3. StringSink. decoded_len and padding_offset. The latter is the position of the first padding byte if present.
- R4. Warn on mapping.error. Still yield the mapping. Skip keys that are None.
- R5. Return the original option unchanged. With a normalizer keep the prefix and normalize the remainder.
- R6. _trust_env. Compare scheme, host and effective port. HTTP defaults to 80 and HTTPS to 443.
- R7. FromBytes returns the error, MustParse panics. The listed package is uuid.
- R8. Compare FloorDays to MinDays and MaxDays. Throw OverflowException outside those inclusive bounds.
