"""Regression checks for cross-revision build comparisons."""

from pathlib import Path
from typing import Any

import pytest

from research.engine import cold_pair


def test_pair_orders_and_medians_of_whole_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base, candidate, left, right = (tmp_path / name for name in ("old", "new", "left", "right"))
    for path in (base, candidate, left, right):
        path.mkdir()
    order: list[tuple[Path, Path]] = []

    def build(src: Path, root: Path) -> dict[str, Any]:
        pair = len(order) // 4
        order.append((src, root))
        slow = pair == (0 if root == left else 1)
        cpu = (10 if slow else 2) * (2 if src == base else 1)
        return dict(
            inputs="a",
            files=2,
            graph=root.name,
            repo_map="map",
            search="search",
            cpu=cpu,
            wall=cpu + 1,
        )

    monkeypatch.setattr(cold_pair, "build", build)
    *rows, summary = cold_pair.compare(base, candidate, [left, right])
    assert len(rows) == 16
    assert [src for src, root in order if root == left] == [
        base,
        candidate,
        candidate,
        base,
        candidate,
        base,
        base,
        candidate,
    ]
    assert summary == {
        "files": 4,
        "median_cpu_s": {"base": 16, "candidate": 8},
        "median_wall_s": {"base": 18, "candidate": 10},
    }


@pytest.mark.parametrize("key", ["inputs", "graph", "files", "repo_map", "search"])
def test_pair_detects_drift_between_rounds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, key: str
) -> None:
    old = tmp_path / "old"
    old.mkdir()
    count = 0

    def build(src: Path, root: Path) -> dict[str, Any]:
        nonlocal count
        count += 1
        row: dict[str, Any] = dict(
            inputs="a", files=1, graph="g", repo_map="map", search="s", cpu=1, wall=1
        )
        if count > 2:
            row[key] = 2
        return row

    monkeypatch.setattr(cold_pair, "build", build)
    with pytest.raises(ValueError, match=f"differs in {key}"):
        list(cold_pair.compare(old, tmp_path, [tmp_path]))


def test_pair_rejects_an_unexpected_runtime(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("subprocess.check_output", lambda *a, **kw: b'{"source":"other"}')
    with pytest.raises(ValueError, match="imported"):
        cold_pair.build(tmp_path, tmp_path)


def test_cross_version_keeps_inputs_fixed_and_checks_each_arm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = tmp_path / "old"
    old.mkdir()
    calls = 0
    drift = ""

    def build(src: Path, root: Path) -> dict[str, Any]:
        nonlocal calls
        calls += 1
        row: dict[str, Any] = dict(
            inputs="same", files=3, graph=src.name, repo_map="map", search="s", cpu=1, wall=1
        )
        if calls == 3 and drift:
            row[drift] = "changed"
        return row

    monkeypatch.setattr(cold_pair, "build", build)
    with pytest.raises(ValueError, match="differs in graph"):
        list(cold_pair.compare(old, tmp_path, [tmp_path]))
    *_, summary = cold_pair.compare(old, tmp_path, [tmp_path], cross_version=True)
    assert summary["files"] == 3
    for drift in ("graph", "repo_map", "search", "inputs"):
        calls = 0
        with pytest.raises(ValueError, match=f"differs in {drift}"):
            list(cold_pair.compare(old, tmp_path, [tmp_path], cross_version=True))


def test_warmup_checks_pair_zero_but_excludes_it_from_timings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = tmp_path / "old"
    old.mkdir()
    times = iter((1, 200, 8, 4, 6, 8, 5, 10, 4, 5))

    def build(src: Path, root: Path) -> dict[str, Any]:
        cpu = next(times)
        return dict(inputs="a", files=1, graph="g", repo_map="m", search="s", cpu=cpu, wall=1)

    monkeypatch.setattr(cold_pair, "build", build)
    *rows, summary = cold_pair.compare(old, tmp_path, [tmp_path], warmup=True)
    assert [row["pair"] for row in rows] == [0, 0, 1, 1, 2, 2, 3, 3, 4, 4]
    assert summary["median_cpu_s"] == {"base": 8, "candidate": 5}
    assert summary["paired_cpu_pct"] == [-50, -25, -50, 25]
    assert summary["median_paired_cpu_pct"] == -37.5
    assert summary["median_paired_wall_pct"] == 0
