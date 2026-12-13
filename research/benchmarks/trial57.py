"""Frozen external tasks for the four-arm trial. No checkout or network access."""

from hashlib import sha256
from pathlib import Path

QUESTIONS = {
    "ts_cancel": (
        "A createCancelablePromise callback ignores cancellation. The caller cancels "
        "while it is pending and the callback later fulfills with an object having "
        "dispose(). Trace cancellation through the token to the wrapper. What does "
        "the caller observe and what changes if dispose takes one required argument?"
    ),
    "go_group": (
        "A runnable command has two flags marked required together, neither separately "
        "required. Only one was supplied. Parsing and argument checks pass and PreRunE "
        "succeeds without changing flags. Trace group validation and explain which of "
        "PreRunE, RunE, PostRunE and an OnFinalize callback execute. What if neither "
        "flag was supplied and all hooks succeed?"
    ),
    "cs_timeout": (
        "Trace synchronous ExecuteImpl for a single non-batch command to provider setup. "
        "With a global timeout of 30 and an explicit timeout of 0, what gets assigned? "
        "What if the explicit timeout is omitted? If ExecuteNonQuery throws after opening "
        "a closed connection, account for completion and cleanup. Contrast an initially "
        "open connection. Assume cleanup succeeds."
    ),
    "rs_slice": (
        "Review the claim that STANDARD.decode_slice on valid input leaves output "
        "untouched on a short buffer. Trace decoding of QUJD into a fresh two-byte "
        "slice. Which check fails, what bytes remain and how does the unchecked "
        "variant change the outcome?"
    ),
}

# Input directory, relative file selection, grammar, SHA-256 over sorted paths and hashes.
SOURCES = {
    "ts_cancel": (
        "vscode",
        "src/vs/base/common/**/*.ts",
        "typescript",
        "8084ec0adbc051ea0fe183a4883b0fb1ded49182d359b5a3edcf81304c5129a6",
    ),
    "go_group": (
        "cobra",
        "*.go",
        "go",
        "f9deddd16ba982c4bd6c551add7a5ab89d97c0348697d9c8abe912169d1dab79",
    ),
    "cs_timeout": (
        "dapper",
        "Dapper/**/*.cs",
        "csharp",
        "262b6cec0a4e6f982570f97ef9e2eea41dd02a63ab920e948905d1b2bd68256d",
    ),
    "rs_slice": (
        "base64",
        "src/**/*.rs",
        "rust",
        "0e7a298ec20e330e7116817be73d15d6bc08cb81e7c1c24b20f5e350961a828f",
    ),
}


def freeze(inputs: Path, dest: Path) -> None:
    for task, (name, pattern, _, expected) in SOURCES.items():
        root = inputs / name
        digest = sha256()
        for path in sorted(root.glob(pattern)):
            if path.resolve() != path.absolute() or not path.is_file():
                raise ValueError(f"Expected regular source file: {path}")
            relative = path.relative_to(root)
            data = path.read_bytes()
            digest.update(relative.as_posix().encode() + b"\0")
            digest.update(sha256(data).digest())
            target = dest / task / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        if digest.hexdigest() != expected:
            raise ValueError(f"Missing or changed trial input: {name}")
