# Cycle 66 behavior key

Require each part. Allow equivalent wording. Check locations separately.

## Path tasks

- R1. Pass the property value and output writer. The visitor checks for
  ScalarValue and dispatches to VisitScalarValue.
- R2. The time provider's local time zone. Convert its base UTC offset.
- R3. Require UTC. Add the DateTime ticks to BclEpoch.
- R4. Use the ISO calendar and year 2000. Return IsoMonthOutOfRange.
- R5. Check the day count against MinDays and MaxDays. Add one to the
  zero-based day before passing it on.
- R6. Reject a time other than midnight. Otherwise advance the date one day.

## Orientation tasks

Use [cycle 63](TRIAL63_KEY.md) R1–R6, then the
[cycle 64 lookup key](TRIAL64_KEY.md#lookup-tasks) R2–R4 as R7–R9.
