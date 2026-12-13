# Cycle 74 overload behavior key

Require every requested part. Accept equivalent wording. Ignore citations.

- R1. NanosecondsPerSecond. The upper bound is (MaxDays + 1) times SecondsPerDay minus one. The double overload calls FromNanoseconds.
- R2. The nullable overload adds a struct constraint. Both equality and a null comparison target fail validation.
- R3. Push in input order. The last pushed element is enumerated first. One bookmark per array call.
- R4. Add one to the zero-based day. Minus one nanosecond gives day minus one and NanosecondsPerDay minus one (86,399,999,999,999).
- R5. Null value and null regex both pass. Non-null mismatch fails.
- R6. ArgumentOutOfRangeException. Zero accepted. Negative one and exactly a day rejected.
