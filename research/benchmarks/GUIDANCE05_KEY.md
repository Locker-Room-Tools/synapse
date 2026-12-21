# 0.9 cycle 5 · Behavior key

Judge behavioral facts only. Allow concise equivalent wording and implicit
consequences. Fail contradictions or missing requested behavior. Locations
are checked separately. Do not penalize omission of unrelated details.

- R1. On EPIPE wrap both stdout and stderr, then exit 1. The wrapper's
  flush swallows EPIPE only and lets other OS errors propagate.
- R2. The nonempty optional default wins without consuming an argument.
  Otherwise take and consume the next argument if present. With neither,
  report ValueRequiredError and return without calling the callback.
  A callback error goes through f.fail(err). The named err remains the
  callback error if control returns. No need to speculate about f.fail.
- R3. Nonempty parsed user info or host, or a parsed port other than None,
  gives authority. Normalize after validation if scheme or authority
  is present. With authority a nonempty path without a leading slash
  raises InvalidURL.
- R4. With a non-null switch use LevelAlias.Minimum, otherwise _minimumLevel.
  Forward _levelSwitch itself and the synchronous Dispose delegate.
- R5. Re-raise if raise_app_exceptions is true. Otherwise signal completion,
  retain an existing status, default missing status to 500 and missing
  headers to an empty mapping.
- R6. Pass rander to NewRandomFromReader. On read failure return Nil
  and the error before setting version bits.
