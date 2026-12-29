"""Exercise NTFS access and saved grants in a disposable tree."""

import os
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import win32security as security

from synapse.core.trust import SESSION_GRANT, is_trusted, persistent_trust, trusted_roots
from synapse.core.trust_windows import OWNERS, PROFILE, _walk


def identity(path: Path) -> bytes:
    with ExitStack() as held:
        return _walk(path, held).partition(b"\n")[0]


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


def approvals(parent: Path) -> None:
    data = parent / "data"
    os.environ["SYNAPSE_DATA_DIR"] = str(data)
    root = parent / "Trusted Project"
    root.mkdir()
    sibling = parent / "Adjacent"
    sibling.mkdir()

    def cli(*args: str, ok: bool = True) -> None:
        result = subprocess.run([sys.executable, "-I", "-m", "synapse", "trust", *args], cwd=root)
        assert result.returncode == (0 if ok else 2), args

    cli("status", ".")
    cli("revoke", ".")
    assert not trusted_roots() and not data.exists()
    data.mkdir()
    (data / ".git").touch()
    cli(".", ok=False)
    assert not (data / "trust-windows").exists()
    (data / ".git").unlink()
    cli(".")
    cli(str(root))
    assert persistent_trust(root) and trusted_roots() == {root}
    child = root / "child"
    child.mkdir()
    assert not is_trusted(child)
    cli(str(parent / root.name.lower()), ok=False)
    assert not is_trusted(sibling) and not is_trusted(parent / root.name.lower())
    os.environ[SESSION_GRANT] = str(sibling)
    assert not is_trusted(root) and trusted_roots() == {sibling}
    os.environ[SESSION_GRANT] = ""
    assert not is_trusted(root) and not trusted_roots()
    del os.environ[SESSION_GRANT]
    root.rename(parent / "Old")
    root.mkdir()
    assert not is_trusted(root) and not trusted_roots()
    cli(".", ok=False)
    cli("revoke", ".")
    cli(".")
    assert trusted_roots() == {root}
    cli("revoke", ".")
    cli("revoke", ".")
    assert not persistent_trust(root) and not trusted_roots()
    cli(".")
    (file,) = (data / "trust-windows").iterdir()
    link = parent / "link"
    os.link(file, link)
    assert not is_trusted(root) and not trusted_roots()
    cli("revoke", ".", ok=False)
    link.unlink()
    assert is_trusted(root)
    subprocess.run(["icacls", file, "/grant", "*S-1-1-0:(R)"], check=True)
    assert not is_trusted(root) and not trusted_roots()
    cli("revoke", ".", ok=False)
    print("Saved grant controls passed")


if __name__ == "__main__":
    assert not security.CheckTokenMembership(None, OWNERS[2]), "Expected a standard account"
    with TemporaryDirectory(dir=PROFILE) as temporary:
        probe(Path(temporary))
        approvals(Path(temporary))
