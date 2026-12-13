"""Bound the Git subprocesses in one POSIX review of a trusted, quiet checkout."""

import hashlib
import os
import re
import selectors
import signal
import subprocess
import tempfile
import time
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path

MAX_OUTPUT = 4 * 1024 * 1024
MAX_TOTAL = 64 * 1024 * 1024
MAX_SECONDS = 10
MAX_RENAMES = 64
MAX_TRACKED = 50_000
type Attributes = dict[str, dict[str, str]]


@dataclass(slots=True)
class Git:
    deadline: float = field(default_factory=lambda: time.monotonic() + MAX_SECONDS)
    remaining: int = field(default_factory=lambda: MAX_TOTAL)

    def _time_left(self) -> float:
        seconds = self.deadline - time.monotonic()
        if seconds <= 0:
            raise ValueError("Git review timed out")
        return seconds

    def run(self, root: Path, *args: str, data: bytes = b"", expected: int = 0) -> bytes:
        if os.name != "posix":
            raise ValueError("Bounded Git review requires POSIX")
        self._time_left()
        limit = min(MAX_OUTPUT, self.remaining)
        if limit <= 0:
            raise ValueError("Git output limit exceeded")
        env = {
            **os.environ,
            "GIT_NO_LAZY_FETCH": "1",
            "GIT_OPTIONAL_LOCKS": "0",
            "GIT_TERMINAL_PROMPT": "0",
        }
        if "--no-index" in args:
            env["GIT_ATTR_NOSYSTEM"] = "1"
        with tempfile.TemporaryFile() as stdin, selectors.DefaultSelector() as selector:
            stdin.write(data)
            stdin.seek(0)
            with subprocess.Popen(
                ["git", "-c", "core.fsmonitor=false", *args],
                cwd=root,
                env=env,
                stdin=stdin,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            ) as process:
                assert process.stdout is not None
                output = bytearray()
                try:
                    selector.register(process.stdout, selectors.EVENT_READ)
                    while selector.select(self._time_left()):
                        chunk = os.read(
                            process.stdout.fileno(), min(65536, limit + 1 - len(output))
                        )
                        if not chunk:
                            break
                        self.remaining -= len(chunk)
                        output.extend(chunk)
                        if len(output) > limit:
                            raise ValueError("Git output limit exceeded")
                    else:
                        raise ValueError("Git review timed out")
                    status = process.wait(timeout=self._time_left())
                except subprocess.TimeoutExpired as exc:
                    raise ValueError("Git review timed out") from exc
                finally:
                    if process.returncode is None:
                        with suppress(ProcessLookupError, PermissionError):
                            os.killpg(process.pid, signal.SIGKILL)
                        process.kill()
                if status != expected:
                    operation = "hunk comparison" if "--no-index" in args else args[0]
                    raise ValueError(f"Git {operation} failed (exit {status})")
                return bytes(output)

    def attributes(self, root: Path, paths: bytes, *names: str) -> Attributes:
        if not paths:
            return {}
        raw = self.run(root, "check-attr", "-z", "--stdin", *names, data=paths)
        fields = iter(raw.decode().split("\0")[:-1])
        values: Attributes = {}
        for path, attr, value in zip(fields, fields, fields, strict=True):
            if value != "unspecified":
                values.setdefault(path, {})[attr] = value
        return values

    def check_filters(self, root: Path) -> tuple[set[str], str]:
        # Even --name-status can invoke a clean driver on a tracked working file.
        staged = self.run(root, "ls-files", "--stage", "-z")
        if staged.count(b"\0") > MAX_TRACKED:
            raise ValueError("Git tracked path limit exceeded")
        conflicts = set()
        tracked = bytearray()
        for row in staged.split(b"\0")[:-1]:
            header, name = row.split(b"\t", 1)
            if not header.endswith(b" 0"):
                conflicts.add(name.decode())
            tracked.extend(name + b"\0")
        attrs = self.attributes(root, bytes(tracked), "filter")
        if any(row["filter"] != "unset" for row in attrs.values()):
            raise ValueError("Git filter on tracked path, checkout review unavailable")

        return conflicts, hashlib.sha256(staged).hexdigest()

    def blobs(self, root: Path, commit: str, paths: list[str], max_bytes: int) -> dict[str, bytes]:
        """Resolve sizes first, then pack complete blob records under the command cap."""
        if not paths:
            return {}
        requests = b"".join(f"{commit}:{path}\0".encode() for path in paths)
        headers = self.run(root, "cat-file", "--batch-check", "-z", data=requests).splitlines()
        batches: list[dict[bytes, int]] = [{}]
        size = 0
        by_path = {}
        for path, header in zip(paths, headers, strict=True):
            match = re.fullmatch(rb"([0-9a-f]{40}|[0-9a-f]{64}) blob ([0-9]+)", header)
            if match is None:
                raise ValueError("Git batch did not return a blob")
            length = int(match[2])
            if length > max_bytes:
                continue
            by_path[path] = header
            if header in batches[-1]:
                continue
            record = len(header) + length + 2
            if size + record > MAX_OUTPUT:
                batches.append({})
                size = 0
            batches[-1][header] = length
            size += record

        contents = {}
        for batch in batches:
            if not batch:
                continue
            ids = b"".join(header.split()[0] + b"\n" for header in batch)
            raw = self.run(root, "cat-file", "--batch", data=ids)
            pos = 0
            for header, length in batch.items():
                start = pos + len(header) + 1
                end = start + length
                if raw[pos:start] != header + b"\n" or raw[end : end + 1] != b"\n":
                    raise ValueError("Git batch blob mismatch")
                contents[header] = raw[start:end]
                pos = end + 1
            if pos != len(raw):
                raise ValueError("unexpected Git batch output")
        return {path: contents[header] for path, header in by_path.items()}


def comparison_bytes(new: bytes, attrs: dict[str, str], autocrlf: str) -> bytes:
    """Preserve raw source and positions. Only fold explicit text CRLF for hunk matching."""
    if any(
        attrs.get(key, "unset") != "unset" for key in ("filter", "working-tree-encoding", "ident")
    ):
        raise ValueError("unsupported Git checkout transform")
    if attrs.get("diff", "set") != "set" or "crlf" in attrs or b"\0" in new:
        raise ValueError("unsupported Git diff attributes or binary data")
    if b"\r\n" not in new or attrs.get("text") == "unset":
        return new
    if attrs.get("text") == "set" or ("text" not in attrs and attrs.get("eol") in ("crlf", "lf")):
        return new.replace(b"\r\n", b"\n")
    if "text" in attrs or autocrlf.lower() not in ("false", "no", "off", "0"):
        raise ValueError("ambiguous Git line ending conversion")
    return new
