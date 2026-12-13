# Cycle 63 behavioral key

Grade each fact independently. Require all listed parts, allowing equivalent
phrasing. Ignore locations, which are checked separately.

- R1. A new node with full path "/" becomes the root, appended with the
  method to the engine's tree list.
- R2. Reject non-ASCII input. Try IMF-fixdate, RFC 850, then asctime.
- R3. Constrain values using the descriptor and curry before hashing.
  Return nil and the hash error to the caller.
- R4. Count consecutive leading ASCII bytes. Retain the original input in
  the returned error.
- R5. Missing flags produce a not-exist error. Wrong types produce a
  mismatch error. Both give the caller an empty string.
- R6. An empty relative path leaves the base unchanged. Preserve a final
  slash, adding one only if the joined path lost it.
