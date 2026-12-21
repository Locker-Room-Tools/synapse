# 0.9 cycle 8 · Behavior key

Judge behavioral facts only. Allow concise equivalent wording and implicit
consequences. Fail contradictions or missing requested behavior. Locations
are checked separately. Do not penalize omission of unrelated details.

- R1. MD5 version 3 and SHA-1 version 5. NewHash writes the namespace
  bytes before the data. The version occupies the high nibble of byte
  index 6 (the seventh byte).
- R2. Explicit False is returned unchanged. With no preference use the
  active context's color. An empty stack gives None because lookup is
  silent and the missing stack or empty stack exception is handled.
- R3. countConv uses strconv.Atoi. Its error propagates through
  getFlagType without success conversion. GetCount returns zero and
  that error. No need to state intermediate nil values.
- R4. ConditionalSink forwards to _wrapped when the condition on the
  event is true. RestrictedSink forwards to _sink when the level is
  at least the switch minimum, including equality.
- R5. Bytes pass through unchanged. Strings use the supplied encoding
  or ASCII by default. An integer header value raises TypeError.
- R6. Reduce to the basename first, decode bytes using the filesystem
  encoding with replacement. This path skips the string surrogateescape
  branch.
- R7. Both methods belong to ClickException. The peer is __str__.
  Initialization stores resolve_color_default() as show_color, later
  passed as the color argument of echo by show.
- R8. Text assigns the parsed ID only after successful parsing. Binary
  copies only exactly 16 bytes. Neither a parse error nor a 15-byte
  input modifies the receiver.
