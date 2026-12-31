"""Host approval of one exact workspace directory, independent of repository config."""

import hashlib
import json
import os
import stat
import sys
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path

from synapse.core.workspace import DATA_ROOT_ENV_VAR, data_root

SESSION_GRANT = "SYNAPSE_TRUSTED_WORKSPACE"
_LIMIT = 8192


def workspace_argument(path: str | Path) -> Path:
    """Preserve the shell's logical cwd so 'trust .' cannot hide a symlink."""
    candidate = Path(path).expanduser()
    if not candidate.is_absolute() and (pwd := os.getenv("PWD")):
        logical = Path(pwd)
        with suppress(OSError, ValueError):
            if logical.is_absolute() and logical.samefile("."):
                return logical / candidate
    return candidate.absolute()


def _profile() -> Path:
    if os.name != "posix":
        raise ValueError("Persistent trust needs POSIX file permissions.")
    override = os.getenv(DATA_ROOT_ENV_VAR)
    profile = Path(override).expanduser() if override else data_root()
    if not profile.is_absolute() or profile.resolve() != profile or profile == profile.parent:
        raise ValueError("Use an absolute, unlinked Synapse data directory.")
    return profile


def _record(root: Path) -> bytes:
    profile = _profile()
    if (
        not root.is_absolute()
        or not str(root).isprintable()
        or root.resolve(strict=True) != root
        or Path.home().is_relative_to(root)
        or profile.is_relative_to(root)
        or root.is_relative_to(profile)
    ):
        raise ValueError("Choose an exact, unlinked workspace outside Synapse storage.")
    info = root.lstat()
    if (
        not stat.S_ISDIR(info.st_mode)
        or not info.st_ino
        or info.st_uid != os.geteuid()
        or info.st_mode & 0o022
    ):
        raise ValueError("Expected an owned directory without group or public write access.")
    birth = getattr(info, "st_birthtime_ns", 0)
    identity = f"synapse-trust-v1 {info.st_dev} {info.st_ino} {birth}\n"
    return identity.encode() + os.fsencode(root)


def _key(root: Path) -> str:
    return hashlib.sha256(os.fsencode(root)).hexdigest()


@contextmanager
def _store(*, create: bool = False) -> Iterator[int]:
    directory = _profile() / "trust"
    flags = os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open("/", flags)
    try:
        for part in directory.parts[1:]:
            if create:
                with suppress(FileExistsError):
                    os.mkdir(part, 0o700, dir_fd=fd)
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
            info = os.fstat(fd)
            if info.st_uid not in (0, os.geteuid()) or (
                info.st_mode & 0o022 and not info.st_mode & stat.S_ISVTX
            ):
                raise ValueError("Unsafe parent of the trust directory.")
            with suppress(FileNotFoundError):
                os.stat(".git", dir_fd=fd, follow_symlinks=False)
                raise ValueError("Keep Synapse trust storage outside repositories.")
        if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise ValueError("Expected a private trust directory (0700).")
        yield fd
    finally:
        os.close(fd)


def _read(fd: int, name: str) -> bytes:
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(name, flags, dir_fd=fd), "rb") as stream:
        info = os.fstat(stream.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != 0o600
            or info.st_size > _LIMIT
        ):
            raise ValueError("Unsafe workspace trust record.")
        return stream.read(_LIMIT + 1)


@contextmanager
def _windows_errors() -> Iterator[None]:
    import pywintypes  # type: ignore[import-untyped]

    try:
        yield
    except pywintypes.error as exc:
        raise OSError(str(exc)) from exc


def persistent_trust(root: Path) -> bool:
    """Check only the saved grant. Status and server lookups never create storage."""
    if sys.platform == "win32":
        with _windows_errors():
            from synapse.core.trust_windows import saved

            return saved(root)
    expected = _record(root)
    try:
        with _store() as fd:
            return _read(fd, _key(root)) == expected
    except FileNotFoundError:
        return False


def is_trusted(root: Path) -> bool:
    """An explicit session grant always restricts the server to that root."""
    grant = os.getenv(SESSION_GRANT)
    if grant is not None:
        with suppress(OSError, RuntimeError, ValueError):
            return (
                grant == str(root)
                and root.is_absolute()
                and root.resolve(strict=True) == root
                and root.is_dir()
            )
        return False
    with suppress(OSError, RuntimeError, ValueError):
        return persistent_trust(root)
    return False


def trusted_roots() -> frozenset[Path]:
    """Snapshot eligible roots for a plugin launched outside any workspace."""
    grant = os.getenv(SESSION_GRANT)
    roots: set[Path] = set()
    with suppress(OSError, RuntimeError, ValueError):
        if grant is not None:
            root = Path(grant)
            if is_trusted(root):
                roots.add(root)
        elif sys.platform == "win32":
            with _windows_errors():
                from synapse.core.trust_windows import roots as windows_roots

                return windows_roots()
        else:
            with _store() as fd:
                for name in os.listdir(fd):
                    if len(name) != 64:
                        continue
                    with suppress(OSError, RuntimeError, ValueError):
                        record = _read(fd, name)
                        root = Path(os.fsdecode(record.partition(b"\n")[2]))
                        if _key(root) == name and _record(root) == record:
                            roots.add(root)
    return frozenset(roots)


def set_workspace_trust(root: Path, *, revoke: bool) -> None:
    """Only the explicit host CLI may call this. Never overwrite an existing record."""
    if sys.platform == "win32":
        with _windows_errors():
            from synapse.core.trust_windows import saved

            saved(root, revoke=revoke)
            return
    record = _record(root)
    name = _key(root)
    try:
        with _store(create=not revoke) as fd:
            if revoke:
                _read(fd, name)
                os.unlink(name, dir_fd=fd)
                # A damaged selection must never block revocation of the grant.
                with suppress(OSError):
                    os.unlink("jvm-" + name, dir_fd=fd)
            else:
                try:
                    output = os.open(name, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=fd)
                except FileExistsError:
                    if _read(fd, name) != record:
                        raise ValueError("Revoke the previous grant before replacing it.") from None
                else:
                    with os.fdopen(output, "wb") as stream:
                        stream.write(record)
    except FileNotFoundError:
        if not revoke:
            raise


def _grant_stamp(fd: int, key: str) -> bytes:
    info = os.stat(key, dir_fd=fd, follow_symlinks=False)
    return f"jvm-v1 {info.st_ino} {info.st_ctime_ns}\n".encode()


def saved_jvm(root: Path) -> tuple[str, ...] | None:
    """Read host-only approvals bound to the same persistent grant."""
    if os.name != "posix":
        return None
    with suppress(FileNotFoundError), _store() as fd:
        key = _key(root)
        raw = _read(fd, "jvm-" + key)
        if _read(fd, key) != _record(root):
            return None
        if not raw.startswith(_grant_stamp(fd, key)):
            return None
        values = json.loads(raw.split(b"\n", 1)[1])
        if (
            not isinstance(values, list)
            or len(values) < 5
            or not all(isinstance(v, str) for v in values)
        ):
            raise ValueError("Invalid JVM approval.")
        return tuple(values)
    return None


def set_jvm(root: Path, selection: tuple[str, ...] | None) -> None:
    """Replace the complete selection only after validating the exact saved root."""
    if os.name != "posix" or not persistent_trust(root) or not is_trusted(root):
        raise ValueError("Use synapse trust DIR first. Saved JVM sources require POSIX.")
    with _store() as fd:
        name = "jvm-" + _key(root)
        if selection is None:
            with suppress(FileNotFoundError):
                os.unlink(name, dir_fd=fd)
            return
        raw = _grant_stamp(fd, _key(root)) + json.dumps(selection).encode()
        if len(raw) > _LIMIT:
            raise ValueError("Source list too large. Use explicit synapse serve flags.")
        tmp = name + "." + os.urandom(8).hex()
        out = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=fd)
        try:
            with os.fdopen(out, "wb") as stream:
                stream.write(raw)
            os.replace(tmp, name, src_dir_fd=fd, dst_dir_fd=fd)
        finally:
            with suppress(FileNotFoundError):
                os.unlink(tmp, dir_fd=fd)
