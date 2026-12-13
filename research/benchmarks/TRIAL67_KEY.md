# Cycle 67 behavior key

Require every part, allowing equivalent wording. Check locations separately.

## Path tasks

- R1. Pass the property value and writer. Test for ScalarValue and dispatch to VisitScalarValue.
- R2. Supply CalendarSystem.Iso. Use timeProvider.LocalTimeZone.
- R3. Use ISO and year 2000. Return IsoMonthOutOfRange for excess months.
- R4. Check MinDays through MaxDays, then add one to the zero-based day.
- R5. ToLocalDateTime delegates to LocalDateTime.FromDateTime. ToInstant calls Instant.FromDateTimeUtc and requires UTC.
- R6. Reject a time other than midnight. Otherwise advance the date one day.

## Orientation tasks

- R1. Collect non-None help records, write the section if any exist, and raise TypeError for three widths.
- R2. Stop when the reader has no next character. Yield key and value only for a non-None key.
- R3. Feed decoded raw bytes. Keep the final partial chunk buffered and exclude it from the returned batch.
- R4. UndefinedTypeCheck from the checker becomes UnknownType in the validator. Suppress the displayed cause.
- R5. Use bytes of the original request URL as the target and raise RuntimeError for an incompatible origin.
- R6. With no scheme, reject when the authority does not consume all remaining bytes. Map mismatched brackets to InvalidAuthority.
