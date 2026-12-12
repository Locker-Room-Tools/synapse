"""Each test module belongs to exactly one Windows workflow shard."""

from collections import Counter
from pathlib import Path

from ruamel.yaml import YAML


def test_windows_shards_cover_all_test_modules() -> None:
    root = Path(__file__).resolve().parents[1]
    workflow = YAML(typ="safe").load(root / ".github/workflows/ci.yml")
    shards = workflow["jobs"]["windows-test"]["strategy"]["matrix"]["include"]
    modules = {path.relative_to(root) for path in (root / "tests").rglob("test_*.py")}
    coverage: Counter[Path] = Counter()
    for shard in shards:
        args = shard["tests"].split()
        included = [Path(arg) for arg in args if not arg.startswith("--")]
        ignored = [Path(arg.removeprefix("--ignore=")) for arg in args if arg.startswith("--")]
        assert all(arg.startswith("--ignore=") for arg in args if arg.startswith("--"))
        coverage.update(
            module
            for module in modules
            if any(module.is_relative_to(path) for path in included)
            and not any(module.is_relative_to(path) for path in ignored)
        )
    assert coverage == Counter(modules)
