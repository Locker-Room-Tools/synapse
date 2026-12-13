"""Bound the Git subprocesses in one POSIX review of a trusted, quiet checkout."""

import hashlib
import os
import re
import signal
import subprocess
import tempfile
import time
from concurrent.futures import Future
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from threading import Thread
from typing import IO

MAX_OUTPUT = 4 * 1024 * 1024
MAX_TOTAL = 64 * 1024 * 1024
MAX_SECONDS = 10
MAX_RENAMES = 64
MAX_TRACKED = 50_000
type Attributes = dict[str, dict[str, str]]


def _read_output(stream: IO[bytes], limit: int, timeout: float) -> bytes:
    """Read up to one overflow byte without relying on selectable subprocess pipes."""
    result: Future[bytes] = Future()

    def drain() -> None:
        try:
            output = bytearray()
            while len(output) <= limit:
                chunk = stream.read(min(65536, limit + 1 - len(output)))
                if not chunk:
                    break
                output.extend(chunk)
            result.set_result(bytes(output))
        except (OSError, ValueError) as exc:
            result.set_exception(exc)

    Thread(target=drain, daemon=True, name="review-git-stdout").start()
    return result.result(timeout=timeout)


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
        with tempfile.TemporaryFile() as stdin:
            stdin.write(data)
            stdin.seek(0)
            with subprocess.Popen(
                ["git", "-c", "core.fsmonitor=false", *args],
                cwd=root,
                env=env,
                stdin=stdin,
                stdout=subprocess.PIPE,
                bufsize=0,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            ) as process:
                assert process.stdout is not None
                try:
                    output = _read_output(process.stdout, limit, self._time_left())
                    self.remaining -= len(output)
                    if len(output) > limit:
                        raise ValueError("Git output limit exceeded")
                    status = process.wait(timeout=self._time_left())
                except (TimeoutError, subprocess.TimeoutExpired) as exc:
                    raise ValueError("Git review timed out") from exc
                finally:
                    if process.returncode is None:
                        with suppress(ProcessLookupError, PermissionError):
                            os.killpg(process.pid, signal.SIGKILL)
                        process.kill()
                if status != expected:
                    operation = "hunk comparison" if "--no-index" in args else args[0]
                    raise ValueError(f"Git {operation} failed (exit {status})")
                return output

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

    def hunks(self, pairs: dict[int, tuple[bytes, bytes]]) -> dict[int, bytes | str]:
        """Compare verified streams under synthetic names. Keep failures local to a batch."""
        patches: dict[int, bytes | str] = {}
        batch: dict[int, tuple[bytes, bytes]] = {}

        def flush() -> None:
            try:
                patches.update(self._patches(batch))
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                # No review can pass its final checkout check after a shared limit.
                self._time_left()
                if self.remaining <= 0:
                    raise
                patches.update(dict.fromkeys(batch, str(exc)))
            batch.clear()

        size = 0
        for key, (old, new) in pairs.items():
            if not old or not new or old == new:
                patches[key] = b""
                continue
            # Reserve a line prefix per side and a header per possible separated hunk.
            # Git.run enforces the hard limit even on a single pathological patch.
            a, b = old.count(b"\n") + 1, new.count(b"\n") + 1
            estimate = 512 + len(old) + len(new) + a + b + 128 * (min(a, b) + 1)
            if batch and size + estimate > MAX_OUTPUT:
                flush()
                size = 0
            batch[key] = old, new
            size += estimate
        if batch:
            flush()
        return patches

    def _patches(self, batch: dict[int, tuple[bytes, bytes]]) -> dict[int, bytes]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "old").mkdir()
            (root / "new").mkdir()
            for key, (old, new) in batch.items():
                (root / "old" / str(key)).write_bytes(old)
                (root / "new" / str(key)).write_bytes(new)
            patch = self.run(
                root,
                "-c",
                "core.autocrlf=false",
                "-c",
                f"core.attributesFile={os.devnull}",
                "diff",
                "--no-index",
                "--no-ext-diff",
                "--no-textconv",
                "--no-color",
                "--no-renames",
                "--src-prefix=a/",
                "--dst-prefix=b/",
                "--text",
                "--diff-algorithm=myers",
                "--inter-hunk-context=0",
                "-U0",
                "--",
                "old",
                "new",
                expected=1,
            )
        # Source lines in a zero-context diff always have a +/- prefix.
        parts = re.split(rb"^diff --git ", patch, flags=re.M)
        if parts[0] or len(parts) != len(batch) + 1:
            raise ValueError("unexpected Git patch count")
        result = {}
        for part in parts[1:]:
            header, _, body = part.partition(b"\n")
            match = re.fullmatch(rb"a/old/([0-9]{1,4}) b/new/\1", header)
            if match is None or (key := int(match[1])) not in batch or key in result:
                raise ValueError("Git patch file mismatch")
            # Downstream needs coordinates only. Discard changed text before the next batch.
            headers = bytearray()
            for hunk in re.finditer(rb"^@@[^\n]*", body, re.M):
                headers.extend(hunk[0])
                headers.append(10)
            result[key] = bytes(headers)
        return result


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
