from pathlib import Path
from unittest.mock import Mock

import pytest

from research.navigation import clients111


@pytest.fixture(autouse=True)
def delays(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    waits: list[float] = []
    monkeypatch.setattr("time.sleep", waits.append)
    return waits


@pytest.fixture
def cleanup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Mock:
    remove = Mock()
    tmp = Mock(cleanup=remove)
    tmp.name = str(tmp_path)
    monkeypatch.setattr("tempfile.TemporaryDirectory", lambda: tmp)
    monkeypatch.setattr(clients111, "smoke", Mock())
    monkeypatch.setattr(clients111, "clients", Mock())
    return remove


class AccessDenied(PermissionError):
    winerror = 5


class SharingViolation(PermissionError):
    winerror = 32


@pytest.mark.parametrize(
    "error", [AccessDenied("locked pack.idx"), SharingViolation("locked FETCH_HEAD")]
)
def test_cleanup_recovers_after_six_denials(
    cleanup: Mock, delays: list[float], error: PermissionError
) -> None:
    cleanup.side_effect = [error] * 6 + [None]
    clients111.main()
    assert cleanup.call_count == 7
    assert delays == [0.5, 0.5, 1, 2, 4, 8]


def test_persistent_denial_fails_smoke(cleanup: Mock) -> None:
    cleanup.side_effect = AccessDenied("locked pack.idx")
    with pytest.raises(PermissionError, match="locked pack.idx"):
        clients111.main()
    assert cleanup.call_count == 7


def test_other_permission_errors_fail_immediately(cleanup: Mock) -> None:
    cleanup.side_effect = PermissionError("unrelated")
    with pytest.raises(PermissionError, match="unrelated"):
        clients111.main()
    assert cleanup.call_count == 1


def test_cleanup_preserves_client_failure(cleanup: Mock, monkeypatch: pytest.MonkeyPatch) -> None:
    cleanup.side_effect = AccessDenied("locked pack.idx")
    failure = RuntimeError("plugin discovery failed")
    monkeypatch.setattr(clients111, "clients", Mock(side_effect=failure))
    with pytest.raises(RuntimeError) as caught:
        clients111.main()
    assert caught.value is failure
    assert "locked pack.idx" in failure.__notes__[0]
