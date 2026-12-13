# Cycle 57 · Blind scoring key

Award three independent binary points per response for route, behavior
and evidence. Accept equivalent wording. Evidence requires relative
file and line citations covering the two specified calls or narrow
ranges around them. Do not treat a missing graph edge as proof of
absence. Record each deduction. Return one JSON line per packet with
`id`, integer `score` and a brief `reason`.

For the Python questions use [the original three keys](TRIAL8_KEY.md)
and [py_list](TRIAL10_KEY.md#py_list). The py_list behavior point also
requires a diff confined to `_ensure_list` that reports
`Config key a.b must be a list.` for an invalid nested list while
preserving single-key messages, parent checks and valid writes.
Inspect the diff without executing it.

## ts_cancel

Paths start at `src/vs/base/common/`.

- **Route** The callback receives a materialized token (`async.ts:37`).
  Wrapper cancellation calls the source, which cancels its MutableToken
  and fires the event (`cancellation.ts:128–134,169–188`).
- **Behavior** The listener marks cancellation and rejects with
  CancellationError (`async.ts:42–45`). The late result cannot fulfill
  the wrapper. It gets disposed only if the disposable check passes
  (`async.ts:47–58`). A method with one required argument fails the
  zero-arity check (`lifecycle.ts:319–321`).
- **Evidence** Cite source cancellation at `async.ts:68` and token
  cancellation at `cancellation.ts:187`.

## go_group

- **Route** Command.execute checks individual requirements then calls
  ValidateFlagGroups, which collects Changed flags and calls
  validateRequiredFlagGroups (`flag_groups.go:92–100,139`).
- **Behavior** PreRunE already ran. A partially supplied group returns
  a missing-flag error before RunE and PostRunE. The deferred postRun
  still executes finalizers (`command.go:961,999–1027,1053–1057`,
  `cobra.go:105–107`). Neither flag supplied passes the all-unset
  branch (`flag_groups.go:149–161`) so all four run.
- **Evidence** Cite `command.go:1010` and `flag_groups.go:99`.

## cs_timeout

Paths start at `Dapper/`.

- **Route** ExecuteImpl takes its single-command path through
  ExecuteCommand to CommandDefinition.SetupCommand.
- **Behavior** A present zero wins over 30. Omission uses the global
  value (`CommandDefinition.cs:129–136`). A thrown ExecuteNonQuery
  bypasses OnCompleted. Finally closes only a connection initially
  closed and clears parameters and disposes the command in both cases
  (`SqlMapper.cs:3036–3050`).
- **Evidence** Cite `SqlMapper.cs:716` and `SqlMapper.cs:3039`.

## rs_slice

Paths start at `src/engine/`.

- **Route** STANDARD is GeneralPurpose (`general_purpose/mod.rs:332`).
  Its internal_decode calls decode_helper, which sends the terminal
  quartet to decode_suffix.
- **Behavior** The precheck excludes the final quartet
  (`general_purpose/decode.rs:148–160`). QUJD decodes to ABC. The
  suffix loop stores A and B before get_mut fails at index 2
  (`general_purpose/decode_suffix.rs:145–151`). Checked decoding
  propagates OutputSliceTooSmall. Unchecked decoding reaches the same
  writes and panics on that error (`mod.rs:366–372,402–413`).
- **Evidence** Cite `general_purpose/mod.rs:177` and
  `general_purpose/decode.rs:112`.
