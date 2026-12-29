"""Windows saved approvals on local NTFS. Open and retain every checked ancestor."""

# mypy: disable-error-code="import-not-found,import-untyped"
import hashlib
import os
import re
from contextlib import ExitStack, suppress
from pathlib import Path
from typing import Any

import ntsecuritycon as access
import pywintypes
import win32api
import win32con as flags
import win32file
import win32profile
import win32security as security

from synapse.core.workspace import DATA_ROOT_ENV_VAR

token = security.OpenProcessToken(win32api.GetCurrentProcess(), flags.TOKEN_QUERY)
try:
    PROFILE = Path(win32profile.GetUserProfileDirectory(token))
    USER = security.GetTokenInformation(token, security.TokenUser)[0]
finally:
    token.Close()
OWNER_RIGHTS = security.ConvertStringSidToSid("S-1-3-4")
OWNERS = (
    USER,
    security.ConvertStringSidToSid("S-1-5-18"),
    security.ConvertStringSidToSid("S-1-5-32-544"),
    security.ConvertStringSidToSid(
        "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464"
    ),
)
REPLACE = (
    flags.DELETE
    | flags.WRITE_DAC
    | flags.WRITE_OWNER
    | flags.GENERIC_ALL
    | flags.GENERIC_WRITE
    | access.FILE_DELETE_CHILD
    | access.FILE_WRITE_ATTRIBUTES
    | access.FILE_WRITE_EA
)


def _check_acl(handle: Any, directory: Path, *, owned: bool, private: bool) -> None:
    descriptor = security.GetSecurityInfo(
        handle,
        security.SE_FILE_OBJECT,
        security.OWNER_SECURITY_INFORMATION | security.DACL_SECURITY_INFORMATION,
    )
    owner = descriptor.GetSecurityDescriptorOwner()
    if owner not in OWNERS or (owned and owner != USER):
        raise ValueError(f"untrusted owner of {directory}")
    acl = descriptor.GetSecurityDescriptorDacl()
    if acl is None:
        raise ValueError("null DACL")
    forbidden = REPLACE
    if owned:
        forbidden |= access.FILE_ADD_FILE | access.FILE_ADD_SUBDIRECTORY
    for index in range(acl.GetAceCount()):
        (kind, inheritance), mask, sid = acl.GetAce(index)
        if inheritance & flags.INHERIT_ONLY_ACE or kind == security.ACCESS_DENIED_ACE_TYPE:
            continue
        if kind != security.ACCESS_ALLOWED_ACE_TYPE:
            raise ValueError("unsupported ACE")
        # OWNER RIGHTS applies to the owner already verified on this handle.
        if sid == OWNER_RIGHTS:
            sid = owner
        if sid not in OWNERS and (private or mask & forbidden):
            principal = security.ConvertSidToStringSid(sid)
            raise ValueError(f"untrusted write on {directory} by {principal}, mask {mask:#x}")


def _private() -> Any:
    attributes = pywintypes.SECURITY_ATTRIBUTES()
    sid = security.ConvertSidToStringSid(USER)
    attributes.SECURITY_DESCRIPTOR = security.ConvertStringSecurityDescriptorToSecurityDescriptor(
        f"O:{sid}D:P(A;;FA;;;{sid})", security.SDDL_REVISION_1
    )
    return attributes


def _validate(path: Path) -> None:
    if (
        not path.is_absolute()
        or not re.fullmatch("[A-Z]:", path.drive)
        or not str(path).isprintable()
        or not path.name
        or any(
            p.endswith((" ", "."))
            or ":" in p
            or re.fullmatch(r"(?i)(con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(\..*)?", p)
            for p in path.parts[1:]
        )
        or win32file.GetDriveType(path.anchor) != 3
        or not re.fullmatch(
            r"\\Device\\HarddiskVolume[0-9]+", win32file.QueryDosDevice(path.drive).split("\0")[0]
        )
    ):
        raise ValueError("Expected an exact local directory.")
    _, _, _, capabilities, filesystem = win32api.GetVolumeInformation(path.anchor)
    if filesystem != "NTFS" or not capabilities & flags.FILE_PERSISTENT_ACLS:
        raise ValueError("Expected NTFS permissions.")


def _walk(path: Path, held: ExitStack, *, store: bool = False, create: bool = False) -> bytes:
    _validate(path)
    for directory in (*reversed(path.parents), path):
        if create and directory != Path(path.anchor) and not os.path.lexists(directory):
            try:
                win32file.CreateDirectory(str(directory), _private() if directory == path else None)
            except pywintypes.error as exc:
                if exc.winerror != 183:
                    raise
        handle = win32file.CreateFile(
            str(directory),
            flags.READ_CONTROL | access.FILE_READ_ATTRIBUTES,
            flags.FILE_SHARE_READ | flags.FILE_SHARE_WRITE,
            None,
            flags.OPEN_EXISTING,
            flags.FILE_FLAG_BACKUP_SEMANTICS | win32file.FILE_FLAG_OPEN_REPARSE_POINT,
            None,
        )
        held.callback(handle.Close)
        attrs, birth, _, _, volume, _, _, _, high, low = win32file.GetFileInformationByHandle(
            handle
        )
        if attrs & flags.FILE_ATTRIBUTE_REPARSE_POINT or not attrs & flags.FILE_ATTRIBUTE_DIRECTORY:
            raise ValueError("reparse or non-directory")
        if win32file.GetFinalPathNameByHandle(handle, 0) != "\\\\?\\" + str(directory):
            raise ValueError("alternate spelling")
        _check_acl(handle, directory, owned=directory == path, private=store and directory == path)
        if store:
            with suppress(FileNotFoundError):
                (directory / ".git").lstat()
                raise ValueError("Keep Synapse trust storage outside repositories.")
    if not (high or low):
        raise ValueError("Missing file ID.")
    guid = win32file.GetVolumeNameForVolumeMountPoint(path.anchor)
    return f"win-v1 {guid} {volume} {high} {low} {birth.isoformat()}\n".encode() + os.fsencode(path)


def _store() -> Path:
    override = os.getenv(DATA_ROOT_ENV_VAR)
    data = (
        Path(override).expanduser()
        if override
        else Path(os.environ.get("LOCALAPPDATA", str(PROFILE / "AppData/Local"))) / "synapse"
    )
    if not data.name:
        raise ValueError("Expected a private data directory.")
    return data / "trust-windows"


def _record(path: Path, store: Path, held: ExitStack) -> bytes:
    if (
        PROFILE.is_relative_to(path)
        or store.parent.is_relative_to(path)
        or path.is_relative_to(store.parent)
    ):
        raise ValueError("Choose a workspace outside Synapse storage.")
    record = _walk(path, held)
    if len(record) > 8192:
        raise ValueError("Workspace path is too long.")
    return record


def _key(path: Path) -> str:
    return hashlib.sha256(os.fsencode(path)).hexdigest()


def _read(file: Path, *, revoke: bool = False) -> bytes:
    handle = win32file.CreateFile(
        str(file),
        flags.GENERIC_READ | (flags.DELETE if revoke else 0),
        flags.FILE_SHARE_READ,
        None,
        flags.OPEN_EXISTING,
        win32file.FILE_FLAG_OPEN_REPARSE_POINT,
        None,
    )
    try:
        attrs, _, _, _, _, high, size, links, _, _ = win32file.GetFileInformationByHandle(handle)
        if (
            attrs & (flags.FILE_ATTRIBUTE_REPARSE_POINT | flags.FILE_ATTRIBUTE_DIRECTORY)
            or high
            or size > 8192
            or links != 1
            or win32file.GetFinalPathNameByHandle(handle, 0) != "\\\\?\\" + str(file)
        ):
            raise ValueError("Unsafe workspace trust record.")
        _check_acl(handle, file, owned=True, private=True)
        if revoke:
            win32file.SetFileInformationByHandle(handle, win32file.FileDispositionInfo, True)
            return b""
        return bytes(win32file.ReadFile(handle, 8193)[1])
    finally:
        handle.Close()


def saved(root: Path, *, revoke: bool | None = None) -> bool:
    with ExitStack() as held:
        store = _store()
        record = _record(root, store, held)
        file = store / _key(root)
        try:
            _walk(store, held, store=True, create=revoke is False)
            if revoke is False:
                try:
                    handle = win32file.CreateFile(
                        str(file),
                        flags.GENERIC_WRITE,
                        0,
                        _private(),
                        flags.CREATE_NEW,
                        flags.FILE_ATTRIBUTE_NORMAL,
                        None,
                    )
                except pywintypes.error as exc:
                    if exc.winerror != 80:
                        raise
                else:
                    try:
                        win32file.WriteFile(handle, record)
                    finally:
                        handle.Close()
            current = _read(file, revoke=bool(revoke))
        except pywintypes.error as exc:
            if revoke is not False and exc.winerror in (2, 3):
                return False
            raise
        if revoke is False and current != record:
            raise ValueError("Revoke the previous grant before replacing it.")
        return current == record


def roots() -> frozenset[Path]:
    result = set()
    with ExitStack() as held:
        store = _store()
        _walk(store, held, store=True)
        for file in store.iterdir():
            if not re.fullmatch("[0-9a-f]{64}", file.name):
                continue
            with suppress(OSError, ValueError, pywintypes.error), ExitStack() as handles:
                record = _read(file)
                path = Path(os.fsdecode(record.partition(b"\n")[2]))
                if _key(path) == file.name and _record(path, store, handles) == record:
                    result.add(path)
    return frozenset(result)
