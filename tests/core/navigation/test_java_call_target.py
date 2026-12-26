"""Fixed Java call lookup requires a published generation and an owned indexed use."""

import json
import os
import subprocess
from dataclasses import replace
from pathlib import Path
from time import monotonic, sleep
from unittest.mock import Mock, patch

import pytest

from synapse.core.index import ReadProjections, SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import inspect_java_call_target
from synapse.core.semantics import Evidence, Location, Snapshot
from synapse.core.watch import SemanticWorkspace, javac_workspace
from synapse.core.workspace import db_file_path

APP = """class App {
    int run(byte b, Byte box) { /* 📦 */ return Fees.pick(b) + Fees.pick(box); }
    int other() { return 0; }
}
""".encode()
FEES = b"""class Fees {
    static int pick(Byte n) { return 2; }
    static int pick(int n) {
        // one
        // two
        // three
        // four
        return 1;
    }
}
"""
COLUMN = APP.splitlines()[1].index(b"pick") + 1


def project(root: Path, fees: bytes = FEES) -> tuple[SymbolIndex, str]:
    (root / "App.java").write_bytes(APP)
    (root / "Fees.java").write_bytes(fees)
    assert not index_workspace(root).failed_files
    index = SymbolIndex(db_file_path(root), read_only=True)
    with index.read_session() as reads:
        (caller,) = [
            symbol_handle(s.id) for s in reads.list_symbols_for_file("App.java") if s.name == "run"
        ]
    return index, caller


def published(root: Path, fees: bytes = FEES) -> tuple[Mock, Snapshot, Evidence]:
    snap = Snapshot.capture(
        root,
        {"App.java": APP, "Fees.java": fees},
        provider="javac",
        version="25",
        build="test",
        generation="one",
    )
    start = APP.index(b"pick")
    owner = APP.index(b"run")
    dest = fees.index(b"pick(int")
    fact = Evidence(
        snap,
        Location("App.java", start, start + 4, ()),
        "call",
        "pick",
        (Location("Fees.java", dest, dest + 4, ()),),
        Location("App.java", owner, owner + 3, ()),
    )
    host = Mock(spec=SemanticWorkspace, root=root)
    host.current.return_value = snap
    host.at.return_value = (fact,)
    return host, snap, fact


def test_point_validation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path.resolve()
    index, caller = project(root)
    host, snap, fact = published(root)

    def read() -> str:
        return inspect_java_call_target(index, host, snap, caller, 2, COLUMN)

    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root.parent))
    assert json.loads(read()) == {"gap": "untrusted"}
    host.current.assert_not_called()
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    with index.read_session() as reads:
        (dest,) = [
            symbol_handle(s.id)
            for s in reads.list_symbols_for_file("Fees.java")
            if s.start_line == 3
        ]
    assert json.loads(read()) == dict(
        h=dest,
        file="Fees.java",
        line=3,
        source=b"\n".join(FEES.splitlines()[2:7]).decode(),
        truncated=True,
    )
    host.at.assert_called_once_with("App.java", fact.site.start)
    for line, col in ((0, COLUMN), (3, COLUMN), (2, 0), (2, -1), (2, 999), (2, 1)):
        assert set(json.loads(inspect_java_call_target(index, host, snap, caller, line, col))) == {
            "gap"
        }
    host.at.assert_called_once()
    for facts, reason in [
        ((), "no-evidence"),
        ((fact, fact), "ambiguous"),
        ((replace(fact, targets=fact.targets * 2),), "ambiguous"),
        ((replace(fact, role="declaration"),), "unsupported-site"),
        ((replace(fact, site=replace(fact.site, start=fact.site.start + 1)),), "unsupported-site"),
        ((replace(fact, snapshot=replace(snap, generation="old")),), "stale"),
    ]:
        host.at.return_value = facts
        assert json.loads(read()) == {"gap": reason}
    host.at.return_value = (fact,)
    with patch.object(ReadProjections, "reference_at", return_value=None):
        assert json.loads(read()) == {"gap": "unindexed-site"}
    for invalid in (replace(snap, root=root.parent), replace(snap, provider="other")):
        host.current.return_value = invalid
        assert json.loads(inspect_java_call_target(index, host, invalid, caller, 2, COLUMN)) == {
            "gap": "stale"
        }
    host.current.side_effect = [snap, None]
    assert json.loads(read()) == {"gap": "stale"}


def test_wrong_indexed_owner_and_changed_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path.resolve()
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    index, caller = project(root)
    host, snap, _ = published(root)

    def read() -> str:
        return inspect_java_call_target(index, host, snap, caller, 2, COLUMN)

    with index.read_session() as reads:
        (other,) = [
            symbol_handle(s.id)
            for s in reads.list_symbols_for_file("App.java")
            if s.name == "other"
        ]
        row = reads.reference_at("App.java", 2, COLUMN)
        assert row
    assert json.loads(inspect_java_call_target(index, host, snap, other, 2, COLUMN)) == {
        "gap": "outside-caller"
    }
    with patch.object(
        ReadProjections, "reference_at", return_value=replace(row, from_symbol_id="another")
    ):
        assert json.loads(read()) == {"gap": "owner-conflict"}
    for file, raw in (("App.java", APP), ("Fees.java", FEES)):
        (root / file).write_bytes(raw + b" ")
        assert json.loads(read()) == {"gap": "stale"}
        (root / file).write_bytes(raw)
    host, snap, _ = published(root, FEES + b" ")
    (root / "Fees.java").write_bytes(FEES + b" ")
    assert json.loads(read()) == {"gap": "stale"}


def test_limit_is_encoded_bytes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path.resolve()
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    fees = FEES.replace(b"// one", b"// " + "📦".encode() * 260)
    index, caller = project(root, fees)
    host, snap, _ = published(root, fees)
    assert json.loads(inspect_java_call_target(index, host, snap, caller, 2, COLUMN)) == {
        "gap": "budget"
    }


def ready(host: SemanticWorkspace) -> Snapshot:
    deadline = monotonic() + 15
    while not (snap := host.current()):
        assert not host.error and monotonic() < deadline, host.error
        sleep(0.01)
    return snap


@pytest.mark.skipif(not os.getenv("SYNAPSE_TEST_JDK_BIN"), reason="requires an explicit JDK")
def test_live_overloads_and_restored_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    work = tmp_path.resolve()
    root = work / "project"
    root.mkdir()
    jdk = Path(os.environ["SYNAPSE_TEST_JDK_BIN"]).resolve(strict=True)
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    index, caller = project(root)
    helper = Path(__file__).resolve().parents[3] / "backends/java/SynapseJavac.java"
    subprocess.run(
        [jdk / "javac", "-proc:none", "-d", work, helper],
        cwd=work,
        env={"HOME": str(work), "PATH": str(jdk)},
        check=True,
        timeout=30,
    )
    host = javac_workspace(
        root,
        java=jdk / "java",
        helper=work / "SynapseJavac.class",
        sources=("App.java", "Fees.java"),
    )

    def read(snap: Snapshot, col: int = COLUMN) -> str:
        return inspect_java_call_target(index, host, snap, caller, 2, col)

    with host.watch(events=False):
        snap = ready(host)
        batch = host.calls()
        assert batch and len(batch.outgoing) == 2
        with patch("synapse.core.semantics.java.run_helper") as run:
            first = read(snap)
            second = read(snap, APP.splitlines()[1].rindex(b"pick") + 1)
            assert json.loads(first)["line"] == 3
            assert json.loads(second)["line"] == 2
            assert json.loads(read(snap, COLUMN + 1)) == {"gap": "no-evidence"}
            assert host.calls() == batch
            run.assert_not_called()
        target = root / "Fees.java"
        target.write_bytes(FEES.replace(b"return 1", b"return 9"))
        assert json.loads(read(snap)) == {"gap": "stale"}
        changed = ready(host)
        assert changed != snap and json.loads(read(changed)) == {"gap": "stale"}
        target.write_bytes(FEES)
        restored = ready(host)
        assert restored not in (snap, changed)
        assert json.loads(read(snap)) == {"gap": "stale"}
        assert read(restored) == first
        monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE")
        assert json.loads(read(restored)) == {"gap": "untrusted"}
