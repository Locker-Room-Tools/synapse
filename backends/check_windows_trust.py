"""Probe local NTFS directory identity and access in a disposable tree. Never grant trust."""

import subprocess
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import ntsecuritycon as access
import win32api
import win32con as flags
import win32file
import win32profile
import win32security as security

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
    security.LookupAccountName(None, r"NT SERVICE\TrustedInstaller")[0],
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


def identity(path: Path) -> tuple[int, int, int]:
    if not path.is_absolute() or len(path.drive) != 2 or win32file.GetDriveType(path.anchor) != 3:
        raise ValueError("fixed drive")
    _, _, _, capabilities, filesystem = win32api.GetVolumeInformation(path.anchor)
    if filesystem != "NTFS" or not capabilities & flags.FILE_PERSISTENT_ACLS:
        raise ValueError("NTFS permissions")
    with ExitStack() as held:
        for directory in (*reversed(path.parents), path):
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
            attrs, _, _, _, volume, _, _, _, high, low = win32file.GetFileInformationByHandle(
                handle
            )
            if (
                attrs & flags.FILE_ATTRIBUTE_REPARSE_POINT
                or not attrs & flags.FILE_ATTRIBUTE_DIRECTORY
            ):
                raise ValueError("reparse or non-directory")
            if win32file.GetFinalPathNameByHandle(handle, 0) != "\\\\?\\" + str(directory):
                raise ValueError("alternate spelling")
            descriptor = security.GetSecurityInfo(
                handle,
                security.SE_FILE_OBJECT,
                security.OWNER_SECURITY_INFORMATION | security.DACL_SECURITY_INFORMATION,
            )
            owner = descriptor.GetSecurityDescriptorOwner()
            if owner not in OWNERS or (directory == path and owner != USER):
                raise ValueError(f"untrusted owner of {directory}")
            acl = descriptor.GetSecurityDescriptorDacl()
            if acl is None:
                raise ValueError("null DACL")
            forbidden = REPLACE
            if directory == path:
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
                if sid not in OWNERS and mask & forbidden:
                    principal = security.ConvertSidToStringSid(sid)
                    raise ValueError(
                        f"untrusted write on {directory} by {principal}, mask {mask:#x}"
                    )
        if not (high or low):
            raise ValueError("missing file ID")
        return volume, high, low


def reject(path: Path, reason: str) -> None:
    try:
        identity(path)
    except ValueError as error:
        if str(error).startswith(reason):
            return
        raise
    raise AssertionError(f"Accepted {path}")


def probe(parent: Path) -> None:
    root = parent / "Sample project"
    root.mkdir()
    original = identity(root)
    assert original == identity(root)
    reject(parent / root.name.lower(), "alternate spelling")
    sibling = root.rename(parent / "Sibling")
    root.mkdir()
    assert original == identity(sibling) != identity(root)
    alias = parent / "Junction"
    subprocess.run(
        ["cmd.exe", "/d", "/c", "mklink", "/J", alias.name, sibling.name], cwd=parent, check=True
    )
    try:
        reject(alias, "reparse")
        (sibling / "Child").mkdir()
        reject(alias / "Child", "reparse")
    finally:
        alias.rmdir()
    subprocess.run(["icacls", root, "/grant", "*S-1-1-0:(M)"], check=True)
    reject(root, f"untrusted write on {root} by S-1-1-0,")
    assert original == identity(sibling)
    print("NTFS directory controls passed")


if __name__ == "__main__":
    assert not security.CheckTokenMembership(None, OWNERS[2]), "Expected a standard account"
    with TemporaryDirectory(dir=PROFILE) as temporary:
        probe(Path(temporary))
