# 0.9 cycle 7 · Behavior key

Judge behavioral facts only. Allow concise equivalent wording and implicit
consequences. Fail contradictions or missing requested behavior. Locations
are checked separately. Do not penalize omission of unrelated details.

- R1. Forward typeof(TSource), then Constants.SourceContextPropertyName
  and source.FullName. A null Type returns the same logger.
- R2. Request "bool". The helper constructs a formatted error describing
  the requested and actual types before conversion. GetBool returns false
  with that error. No exact message required.
- R3. Both raise TypeError. The binary opener takes no arguments.
  The text opener gets encoding and errors, defaulting to None and "strict".
- R4. is_redirect is true for both because 300 through 399 qualify.
  has_redirect_location is false for both. 304 is outside the allowed
  list and 302 lacks the header. No need to list all allowed codes.
- R5. Pass rander to NewRandomFromReader. On read failure return Nil
  and the error before setting version bits.
- R6. Reuse existing content. Otherwise store the concatenated bytes from
  iter_bytes and return the cached content. With no chunk size, use the
  cached length (zero here) and step max(chunk_size, 1), hence one and
  no iterations or output for empty content.
