# Cycle 70 behavior key

Require every requested part. Accept equivalent wording. Ignore citations.

- R1. Implicit true. The setter assigns the parsed value before returning the error, even if parsing failed.
- R2. Multiple selects append before the count branch. Counts are 1 and 2.
- R3. Copy a 16-byte slice directly. On error the nullable wrapper clears Valid and returns the error.
- R4. Guard.AgainstNull rejects null before invoking the switch delegate. Both return the logger configuration for chaining.
- R5. Existing keys are skipped when override is false. None values are not written. An empty mapping returns false.
- R6. Padding defaults to enabled. The builder copies the remaining fields using struct update syntax with self.
